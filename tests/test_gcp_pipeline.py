"""GCP foundation: pipeline config, chunkers, embedding providers, retrieval, context, blob stores.

No network, no database, no real model: the Gemini provider runs against a recorded fake
transport, GCS against a fake client.
"""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from sarag.adapters.blobstore import BlobConflict, GcsBlobStore, LocalBlobStore, open_store
from sarag.app.http import ApiSettings, create_app
from sarag.jobs.cli import PROFILES, load_pipeline
from sarag.pipeline.chunkers import (
    FixedSizeChunker,
    RecursiveChunker,
    SectionAwareChunker,
    Segment,
    make_chunker,
)
from sarag.pipeline.config import ChunkingConfig, EmbeddingConfig, PipelineConfig
from sarag.pipeline.context import assemble_context, build_prompt, grounding_report
from sarag.pipeline.embedding import EmbeddingError, GeminiEmbedder, HashingEmbedder, make_embedder
from sarag.pipeline.retrieval import (
    Hit,
    InMemoryDenseIndex,
    InMemoryLexicalIndex,
    Retriever,
    rrf,
)

LOC = [
    {"kind": "pdf", "page": i + 1, "bbox": {"x0": 0, "top": 0, "x1": 1, "bottom": 1}}
    for i in range(6)
]
SEGMENTS = [
    Segment(
        "Học bổng Erasmus+ dành cho sinh viên năm ba. " * 6, LOC[0], "paragraph", ("Điều kiện",)
    ),
    Segment(
        "Hạn nộp hồ sơ là ngày 15/03/2027 tại phòng Hợp tác đối ngoại.",
        LOC[1],
        "paragraph",
        ("Hạn nộp",),
    ),
    Segment(
        "| Mức | Giá trị |\n| Sinh hoạt phí | 850 EUR/tháng |", LOC[2], "table", ("Quyền lợi",)
    ),
    Segment("Sinh viên cần IELTS 6.0 hoặc tương đương. " * 4, LOC[3], "paragraph", ("Điều kiện",)),
]


# ---- config ----------------------------------------------------------------------------------
def test_config_hash_is_stable_and_section_hashes_isolate_changes() -> None:
    a = PipelineConfig(pipeline_id="p")
    b = PipelineConfig(pipeline_id="p")
    assert a.config_hash == b.config_hash
    c = a.model_copy(update={"rerank": a.rerank.model_copy(update={"top_n": 5})})
    assert c.config_hash != a.config_hash
    # a reranker change does not invalidate chunks or vectors
    assert c.chunking.config_hash == a.chunking.config_hash
    assert c.embedding.model_key == a.embedding.model_key
    # batch size changes throughput, not vectors
    d = EmbeddingConfig(batch_size=3)
    assert d.model_key == EmbeddingConfig().model_key
    assert EmbeddingConfig(dimension=32).model_key != EmbeddingConfig().model_key


def test_config_rejects_unknown_fields_and_bad_overlap() -> None:
    with pytest.raises(ValueError):
        PipelineConfig.model_validate({"pipeline_id": "p", "vector_db": "other"})
    with pytest.raises(ValueError):
        ChunkingConfig(size_chars=100, overlap_chars=100)


def test_shipped_profiles_load() -> None:
    names = sorted(p.stem for p in PROFILES.glob("*.json"))
    assert "smoke-hashing" in names
    for name in names:
        cfg = load_pipeline(name)
        assert cfg.pipeline_id == name
    gemini = load_pipeline("gemini-001-768-recursive").embedding
    assert (gemini.provider, gemini.dimension, gemini.document_task_type) == (
        "gemini",
        768,
        "RETRIEVAL_DOCUMENT",
    )


# ---- chunkers --------------------------------------------------------------------------------
@pytest.mark.parametrize("strategy", ["fixed_size", "recursive", "section_aware"])
def test_chunkers_are_deterministic_bounded_and_keep_locators(strategy: str) -> None:
    cfg = ChunkingConfig(strategy=strategy, size_chars=200, overlap_chars=40)  # type: ignore[arg-type]
    chunker = make_chunker(cfg)
    first = chunker.chunk("DOC-1", "pk", SEGMENTS)
    again = chunker.chunk("DOC-1", "pk", SEGMENTS)
    assert [c.chunk_id for c in first] == [c.chunk_id for c in again]
    assert len({c.chunk_id for c in first}) == len(first) > 1
    assert [c.ordinal for c in first] == list(range(len(first)))
    for c in first:
        assert len(c.text) <= cfg.size_chars + 2  # separators may trail by a char or two
        assert c.locators and all(loc in LOC for loc in c.locators)
        assert c.chunking_hash == cfg.config_hash
    # every source segment is cited by at least one chunk
    assert {json.dumps(loc, sort_keys=True) for c in first for loc in c.locators} == {
        json.dumps(s.locator, sort_keys=True) for s in SEGMENTS
    }
    # a different config gives different chunk IDs (no silent reuse across experiments)
    other = make_chunker(cfg.model_copy(update={"size_chars": 300})).chunk("DOC-1", "pk", SEGMENTS)
    assert {c.chunk_id for c in other}.isdisjoint({c.chunk_id for c in first})


def test_fixed_size_windows_overlap() -> None:
    chunks = FixedSizeChunker(
        ChunkingConfig(strategy="fixed_size", size_chars=100, overlap_chars=30)
    ).chunk("D", "pk", SEGMENTS)
    assert chunks[0].text[-30:].strip() in chunks[1].text


def test_section_aware_never_crosses_sections_and_keeps_tables_whole() -> None:
    chunks = SectionAwareChunker(
        ChunkingConfig(strategy="section_aware", size_chars=200, overlap_chars=0)
    ).chunk("D", "pk", SEGMENTS)
    table = [c for c in chunks if "Sinh hoạt phí" in c.text]
    assert len(table) == 1 and table[0].locators == [LOC[2]] and "| Mức |" in table[0].text
    for c in chunks:
        assert len({json.dumps(loc) for loc in c.locators}) >= 1
        pages = {loc["page"] for loc in c.locators}
        assert not ({1, 2} <= pages)  # "Điều kiện" and "Hạn nộp" never share a chunk


def test_chunker_strategy_must_match() -> None:
    with pytest.raises(ValueError):
        RecursiveChunker(ChunkingConfig(strategy="fixed_size"))


# ---- embedding -------------------------------------------------------------------------------
class FakeGemini:
    def __init__(self, dimension: int, fail: Exception | None = None) -> None:
        self.dimension, self.fail, self.calls = dimension, fail, []  # type: list[dict[str, Any]]

    def __call__(self, request: urllib.request.Request, timeout: float) -> bytes:
        if self.fail:
            raise self.fail
        body = json.loads(request.data)  # type: ignore[arg-type]
        self.calls.append(
            {"url": request.full_url, "headers": dict(request.header_items()), "body": body}
        )
        vectors = [
            {"values": [float(i + 1)] * self.dimension} for i, _ in enumerate(body["requests"])
        ]
        return json.dumps({"embeddings": vectors}).encode()


def test_gemini_embedder_request_shape_batches_and_normalises() -> None:
    cfg = EmbeddingConfig(
        provider="gemini",
        model_id="gemini-embedding-001",
        dimension=8,
        batch_size=2,
        document_task_type="RETRIEVAL_DOCUMENT",
        query_task_type="RETRIEVAL_QUERY",
    )
    fake = FakeGemini(8)
    emb = GeminiEmbedder(cfg, "test-key-not-real", transport=fake)
    vectors = emb.embed_documents(["a", "b", "c"])
    assert len(vectors) == 3 and len(fake.calls) == 2  # batched by 2
    assert all(math.isclose(math.fsum(x * x for x in v), 1.0) for v in vectors)
    call = fake.calls[0]
    assert call["url"].endswith("/models/gemini-embedding-001:batchEmbedContents")
    assert {k.lower(): v for k, v in call["headers"].items()}[
        "x-goog-api-key"
    ] == "test-key-not-real"
    item = call["body"]["requests"][0]
    assert item["taskType"] == "RETRIEVAL_DOCUMENT" and item["outputDimensionality"] == 8
    emb.embed_query("q")
    assert fake.calls[-1]["body"]["requests"][0]["taskType"] == "RETRIEVAL_QUERY"


def test_gemini_embedding_2_style_uses_prefixes_not_task_types() -> None:
    cfg = EmbeddingConfig(
        provider="gemini",
        model_id="gemini-embedding-2",
        dimension=4,
        query_prefix="task: search result | query: ",
        passage_prefix="title: none | text: ",
    )
    fake = FakeGemini(4)
    GeminiEmbedder(cfg, "k", transport=fake).embed_query("học bổng")
    item = fake.calls[0]["body"]["requests"][0]
    assert "taskType" not in item and item["content"]["parts"][0]["text"].startswith(
        "task: search result"
    )


def test_gemini_errors_never_leak_key_or_text() -> None:
    cfg = EmbeddingConfig(provider="gemini", model_id="m", dimension=4)
    err = urllib.error.HTTPError("https://x", 429, "quota", {}, None)  # type: ignore[arg-type]
    with pytest.raises(EmbeddingError) as info:
        GeminiEmbedder(cfg, "secret-key-123", transport=FakeGemini(4, err)).embed_documents(
            ["bí mật"]
        )
    assert "secret-key-123" not in str(info.value) and "bí mật" not in str(info.value)
    with pytest.raises(EmbeddingError):  # wrong dimension from the provider
        GeminiEmbedder(
            cfg.model_copy(update={"dimension": 5}), "k", transport=FakeGemini(4)
        ).embed_query("x")
    with pytest.raises(EmbeddingError):
        make_embedder(cfg, {})  # no key configured


def test_hashing_embedder_is_the_default_test_double() -> None:
    emb = make_embedder(EmbeddingConfig(), {})
    assert isinstance(emb, HashingEmbedder)
    assert len(emb.embed_query("học bổng")) == 64


# ---- retrieval -------------------------------------------------------------------------------
def _corpus() -> tuple[InMemoryLexicalIndex, InMemoryDenseIndex, HashingEmbedder, dict[str, str]]:
    texts = {
        "c1": "Học bổng Erasmus+ tại Ý cho sinh viên năm ba",
        "c2": "Hạn nộp hồ sơ học bổng Nhật Bản MEXT",
        "c3": "Quy định chung về trao đổi sinh viên",
        "c4": "Sinh hoạt phí 850 EUR mỗi tháng",
    }
    emb = HashingEmbedder(EmbeddingConfig())
    lex, dense = InMemoryLexicalIndex(), InMemoryDenseIndex()
    for cid, vec in zip(texts, emb.embed_documents(list(texts.values())), strict=True):
        lex.add(cid, texts[cid])
        dense.add(cid, vec)
    return lex, dense, emb, texts


def test_bm25_ranks_matching_chunk_first_and_is_deterministic() -> None:
    lex, *_ = _corpus()
    ranked = lex.search_lexical("học bổng Nhật Bản", 3)
    assert ranked[0][0] == "c2"
    assert ranked == lex.search_lexical("học bổng Nhật Bản", 3)


def test_rrf_fuses_and_breaks_ties_by_id() -> None:
    hits = rrf({"bm25": [("b", 9.0), ("a", 8.0)], "dense": [("a", 0.9), ("b", 0.8)]}, k=60)
    assert [h.chunk_id for h in hits] == ["a", "b"]  # equal scores: chunk ID order
    assert hits[0].legs == {"bm25": 2, "dense": 1}


@pytest.mark.parametrize("mode", ["bm25", "dense", "hybrid_rrf"])
def test_retriever_modes(mode: str) -> None:
    lex, dense, emb, _ = _corpus()
    cfg = PipelineConfig(pipeline_id="t", retrieval={"mode": mode, "top_k": 2})  # type: ignore[arg-type]
    out = Retriever(cfg, lexical=lex, dense=dense, embedder=emb).retrieve("  sinh hoạt phí EUR ")
    assert out.processed_query == "sinh hoạt phí EUR"
    assert len(out.hits) <= 2 and out.hits[0].chunk_id == "c4"
    assert out.config_hash == cfg.config_hash


def test_retriever_refuses_missing_backend() -> None:
    with pytest.raises(ValueError):
        Retriever(PipelineConfig(pipeline_id="t"), lexical=None, dense=None, embedder=None)


# ---- context / grounding ---------------------------------------------------------------------
def test_context_budget_dedupe_and_provenance() -> None:
    chunks = RecursiveChunker(ChunkingConfig(size_chars=120, overlap_chars=0)).chunk(
        "D", "pk", SEGMENTS
    )
    dup = chunks[0].__class__(**{**chunks[0].__dict__, "chunk_id": "dup"})
    lookup = {c.chunk_id: c for c in [*chunks, dup]}.get
    hits = [
        Hit(chunks[0].chunk_id, 1, 1),
        Hit("dup", 0.9, 2),
        Hit("missing", 0.8, 3),
        *[Hit(c.chunk_id, 0.5, i + 4) for i, c in enumerate(chunks[1:])],
    ]
    pack = assemble_context(
        hits, lookup, PipelineConfig(pipeline_id="t", context={"token_budget": 30}).context
    )  # type: ignore[arg-type]
    assert pack.tokens <= 30 and "dup" in pack.dropped and "missing" in pack.dropped
    assert pack.evidence[0].label == "E1" and pack.evidence[0].locators == chunks[0].locators
    system, prompt = build_prompt("Hạn nộp?", pack, "grounded-v1")
    assert (
        '<evidence id="E1">' in prompt and "<question>\nHạn nộp?\n</question>" in prompt and system
    )
    assert grounding_report("Theo [E1].", pack)["grounded"] is True
    assert grounding_report("Theo [E9].", pack) == {
        "cited": ["E9"],
        "unknown": ["E9"],
        "grounded": False,
    }
    assert grounding_report("Không có trích dẫn.", pack)["grounded"] is False


# ---- blob stores -----------------------------------------------------------------------------
def test_local_store_is_write_once_and_raw_is_read_only(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    assert store.write_once("parsed/a.json", b"1", "application/json") is True
    assert store.write_once("parsed/a.json", b"1", "application/json") is False
    with pytest.raises(BlobConflict):
        store.write_once("parsed/a.json", b"2", "application/json")
    with pytest.raises(PermissionError):
        store.write_once("raw/x.pdf", b"x", "application/pdf")
    for bad in ("../x", "/abs", "a/../../b", "a\\b"):
        with pytest.raises(ValueError):
            store.write_once(bad, b"x", "text/plain")
    assert isinstance(open_store(str(tmp_path)), LocalBlobStore)
    with pytest.raises(ValueError):
        open_store("gs://bucket/with/prefix")


class _FakeBlob:
    def __init__(self, bucket: _FakeBucket, key: str) -> None:
        self.bucket, self.key = bucket, key

    def upload_from_string(self, data: bytes, content_type: str, if_generation_match: int) -> None:
        from google.api_core.exceptions import PreconditionFailed

        assert if_generation_match == 0
        if self.key in self.bucket.objects:
            raise PreconditionFailed("exists")
        self.bucket.objects[self.key] = data

    def download_as_bytes(self) -> bytes:
        return self.bucket.objects[self.key]

    def exists(self) -> bool:
        return self.key in self.bucket.objects


class _FakeBucket:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def blob(self, key: str) -> _FakeBlob:
        return _FakeBlob(self, key)


class _FakeClient:
    def __init__(self) -> None:
        self.b = _FakeBucket()

    def bucket(self, name: str) -> _FakeBucket:
        return self.b


def test_gcs_store_uses_create_only_precondition() -> None:
    pytest.importorskip("google.cloud.storage")
    store = GcsBlobStore("bkt", client=_FakeClient())
    assert store.uri("parsed/x") == "gs://bkt/parsed/x"
    assert store.write_once("parsed/x", b"1", "application/json") is True
    assert store.write_once("parsed/x", b"1", "application/json") is False
    with pytest.raises(BlobConflict):
        store.write_once("parsed/x", b"2", "application/json")
    with pytest.raises(PermissionError):
        store.write_once("raw/x", b"1", "application/pdf")


# ---- FastAPI health on Cloud Run-safe paths --------------------------------------------------
def test_api_health_paths_for_cloud_run() -> None:
    from fastapi.testclient import TestClient

    client = TestClient(create_app(ApiSettings(env="gcp-dev")))
    for path in ("/health", "/healthz"):
        r = client.get(path)
        assert r.status_code == 200 and r.json() == {"status": "ok"}
        assert r.headers["cache-control"] == "no-store"
    r = client.get("/ready")
    assert r.status_code == 200 and r.json() == {
        "ready": True,
        "demo_enabled": False,
        "env": "gcp-dev",
    }
    assert client.post("/api/v1/ask", json={"query": "x"}).status_code == 404  # health-only service
