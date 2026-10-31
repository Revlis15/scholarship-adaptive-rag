"""M2B: BM25 + dense + RRF baseline (PC11-PC14, SC15/SC16; T08, T09, T14, T15). Synthetic only.

The hashing embedder is a TEST DOUBLE: it exercises the dense leg, pins and failure paths,
never semantic retrieval quality. No test here reports Recall/MRR/nDCG.
"""

from __future__ import annotations

import json
import math
import unicodedata
from collections.abc import Callable, Sequence
from fractions import Fraction
from types import MappingProxyType
from typing import Any, ClassVar
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from conftest import case_of, ingest
from sarag.adapters.embeddings import SentenceTransformerEmbedder
from sarag.app.bootstrap import BaselineRetrieval, Container, build_baseline_retrieval
from sarag.app.cli import main
from sarag.contracts.errors import ContractError, ErrorCode, ImmutablePayloadConflict
from sarag.contracts.ids import sha256_hex
from sarag.contracts.locators import HtmlLocator
from sarag.domain.index.builder import ChunkSnapshotStage, IndexBuilder, default_build_config
from sarag.domain.index.builds import (
    SANDBOX_ROLE,
    BuildConfig,
    BuildRequest,
    BuildState,
    IndexBuild,
    IndexedChunkRef,
    SandboxEntryRequest,
    VersionedModelSpec,
    build_identity,
)
from sarag.domain.index.models import BuildMode, Chunk
from sarag.domain.retrieval.access import DenyAllRetrievalAccess, StaticRetrievalAccess
from sarag.domain.retrieval.dense import DenseStage, HashingTestEmbedder
from sarag.domain.retrieval.fusion import rrf_fuse
from sarag.domain.retrieval.lexical import Bm25Stage
from sarag.domain.retrieval.models import (
    Bm25Params,
    RankedCandidate,
    RetrievalConfig,
    RetrievalPlan,
    RrfParams,
    ScopeFilter,
    ScoreKind,
    baseline_retrieval_config,
)
from sarag.domain.retrieval.service import BaselineHybridRetriever
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer
from sarag.domain.source.models import SourceScope
from test_m2a_index_build import _exclude_a_list

CASES = ["t06_table_ok", "t32_lists_complete", "t36_long_table", "r5_vi_nfc", "r5_vi_nfd"]
READER = "reader"
VARIANT = UUID("11111111-1111-4111-8111-111111111111")
SCOPE = UUID("22222222-2222-4222-8222-222222222222")
BUILD = "b" * 64
OTHER_BUILD = "e" * 64


def _code(fn: Callable[[], Any]) -> ErrorCode:
    with pytest.raises(ContractError) as exc:
        fn()
    return exc.value.code


# --- unit fixtures: synthetic chunks and plans, no container ---------------------------------


def _chunk(text: str) -> Chunk:
    return Chunk(
        chunk_id=sha256_hex(text.encode("utf-8")),
        chunkset_id="c" * 64,
        source_variant_id=VARIANT,
        text=text,
        locator_refs=[HtmlLocator(element_path=f"/p[{len(text)}]", capture_ref="syn")],
        ordinal=0,
    )


def _ref(chunk: Chunk, build_id: str = BUILD, scope: UUID = SCOPE) -> IndexedChunkRef:
    return IndexedChunkRef(
        build_id=build_id,
        chunk_id=chunk.chunk_id,
        source_variant_id=chunk.source_variant_id,
        index_namespace="sandbox",
        scope_role=SANDBOX_ROLE,
        allowed_scope_ids=(scope,),
        span_refs=tuple(chunk.locator_refs),
    )


def _plan(**overrides: Any) -> RetrievalPlan:
    return RetrievalPlan.model_validate(
        {
            "plan_id": uuid4(),
            "query_id": uuid4(),
            "build_id": BUILD,
            "config_hash": "a" * 64,
            "scope_ceiling": ScopeFilter(scope_ids=[SCOPE], roles=[SANDBOX_ROLE]),
            "pass_no": 1,
            "bm25_k": 10,
            "dense_k": 10,
            "retry_remaining": 0,
            "deadline_ms": 1000,
            **overrides,
        }
    )


# --- tokenizer --------------------------------------------------------------------------------


@pytest.mark.contract("PC12", "B01")
def test_tokenizer_rules_are_pinned_for_vietnamese_and_english() -> None:
    tok = VietnameseTokenizer()
    assert tok.tokenizer_id == "sarag-vi-syllable-bigram@1"
    text = "Học bổng SYN-07: điểm 3,2 và IELTS 6.5"
    assert tok.terms(text) == [
        *["học", "bổng", "syn", "07", "điểm", "3.2", "và", "ielts", "6.5"],
        # bigrams only across whitespace: "SYN-07" and "07: điểm" do not pair
        *["học_bổng", "bổng_syn", "điểm_3.2", "3.2_và", "và_ielts", "ielts_6.5"],
    ]
    # NFD input, upper case and decimal comma give the same terms; diacritics are kept
    nfd = unicodedata.normalize("NFD", "HỌC BỔNG SYN-07: ĐIỂM 3.2 VÀ ielts 6,5")
    assert nfd != unicodedata.normalize("NFC", nfd)
    assert tok.terms(nfd) == tok.terms(text)
    assert "hoc" not in tok.terms(text) and tok.terms("hoc bong") != tok.terms("học bổng")
    assert tok.terms("!!! ... ---") == []
    assert tok.terms(text) == VietnameseTokenizer().terms(text)  # deterministic


# --- BM25 -------------------------------------------------------------------------------------

D1, D2, D3 = _chunk("mèo, mèo, chó"), _chunk("chó, cá"), _chunk("cá")  # lengths 3, 2, 1


def _bm25(params: Bm25Params | None = None, **plan: Any) -> Callable[..., list[RankedCandidate]]:
    stage = Bm25Stage(VietnameseTokenizer())
    report = stage.stage(BUILD, [D1, D2, D3])
    assert (report.entry_count, report.tokenizer_id) == (3, "sarag-vi-syllable-bigram@1")

    def search(query: str, docs: Sequence[Chunk] = (D1, D2, D3)) -> list[RankedCandidate]:
        refs = {d.chunk_id: _ref(d) for d in docs}
        terms = VietnameseTokenizer().terms(query)
        return stage.search(_plan(**plan), terms, refs, params or Bm25Params())

    return search


def _okapi(
    tf: int, dl: float, avgdl: float, n: int, df: int, k1: float = 1.2, b: float = 0.75
) -> float:
    idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
    return idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))


@pytest.mark.contract("PC12", "B01", "B03")
def test_bm25_scores_match_the_okapi_formula() -> None:
    search = _bm25()
    (hit,) = search("mèo")  # only D1 has the term
    assert hit.score_kind is ScoreKind.BM25 and hit.rank == 1 and hit.chunk_id == D1.chunk_id
    assert hit.score == pytest.approx(_okapi(tf=2, dl=3, avgdl=2, n=3, df=1), abs=1e-12)

    ranked = search("chó cá")  # the query bigram chó_cá is in no document
    assert [c.chunk_id for c in ranked] == [D2.chunk_id, D3.chunk_id, D1.chunk_id]
    expected = {
        D2.chunk_id: _okapi(1, 2, 2, 3, 2) + _okapi(1, 2, 2, 3, 2),
        D3.chunk_id: _okapi(1, 1, 2, 3, 2),
        D1.chunk_id: _okapi(1, 3, 2, 3, 2),
    }
    for c in ranked:
        assert c.score == pytest.approx(expected[c.chunk_id], abs=1e-12)
    assert [c.rank for c in ranked] == [1, 2, 3]


@pytest.mark.contract("PC12", "B03")
def test_bm25_idf_saturation_length_and_tie_rules() -> None:
    search = _bm25()
    # rarer term weighs more: "mèo" (df 1) beats one "chó" (df 2) in the same document
    assert _okapi(1, 3, 2, 3, 1) > _okapi(1, 3, 2, 3, 2)
    # length normalization: with b=0.75 the shorter D3 outranks D2 for "cá" ...
    assert [c.chunk_id for c in search("cá")] == [D3.chunk_id, D2.chunk_id]
    # ... with b=0 both score the same and the tie is broken by chunk_id
    flat = _bm25(Bm25Params(b=0))("cá")
    assert flat[0].score == flat[1].score
    assert [c.chunk_id for c in flat] == sorted([D2.chunk_id, D3.chunk_id])
    # term-frequency saturation: tf 2 scores less than twice tf 1
    assert _okapi(2, 3, 2, 3, 1) < 2 * _okapi(1, 3, 2, 3, 1)
    # no matching term -> no candidate (not a zero-score list); top_k truncates
    assert search("khủng long") == []
    assert len(_bm25(bm25_k=1)("chó cá")) == 1


@pytest.mark.contract("PC12", "B03", "B06")
def test_bm25_statistics_cover_only_authorized_chunks() -> None:
    search = _bm25()
    # D3 not authorized: N=2, avgdl=2.5, and df(chó)=2 over the visible documents only
    scores = {c.chunk_id: c.score for c in search("chó", docs=[D1, D2])}
    assert scores[D2.chunk_id] == pytest.approx(_okapi(1, 2, 2.5, 2, 2), abs=1e-12)
    assert scores[D2.chunk_id] != pytest.approx(_okapi(1, 2, 2, 3, 2), abs=1e-6)
    assert search("chó", docs=[]) == []


# --- dense ------------------------------------------------------------------------------------


class _FixedEmbedder:
    backend = "TEST_DOUBLE"

    def __init__(self, vectors: dict[str, list[float]], dimension: int = 3) -> None:
        self.vectors = vectors
        self.spec = VersionedModelSpec(model_id="fixed-test", revision="1", dimension=dimension)
        self.down = False

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if self.down:
            raise TimeoutError("injected provider timeout")
        return [self.vectors[t] for t in texts]


@pytest.mark.contract("PC13", "B02", "B04")
def test_dense_cosine_ranking_and_model_pins() -> None:
    a, b, c, a2 = _chunk("a"), _chunk("b"), _chunk("c"), _chunk("a2")
    embedder = _FixedEmbedder(
        {"a": [1, 0, 0], "b": [1, 1, 0], "c": [0, 0, 1], "a2": [3, 0, 0], "q": [1, 0.1, 0]}
    )
    stage = DenseStage(embedder)
    report = stage.stage(BUILD, [a, b, c, a2])
    assert report.model == embedder.spec and report.entry_count == 4
    query = stage.embed_query("q", embedder.spec)
    ranked = stage.search(
        _plan(), query, embedder.spec, {x.chunk_id: _ref(x) for x in (a, b, c, a2)}
    )
    # a and a2 point the same way (cosine ignores length): exact tie, broken by chunk_id
    assert [r.chunk_id for r in ranked[:2]] == sorted([a.chunk_id, a2.chunk_id])
    assert [r.chunk_id for r in ranked[2:]] == [b.chunk_id, c.chunk_id]
    assert ranked[0].score == pytest.approx(1 / math.sqrt(1.01), abs=1e-12)
    assert ranked[2].score == pytest.approx(1.1 / (math.sqrt(2) * math.sqrt(1.01)), abs=1e-12)
    assert ranked[3].score == 0.0 and all(r.score_kind is ScoreKind.DENSE for r in ranked)

    other = embedder.spec.model_copy(update={"revision": "2"})
    assert (
        _code(lambda: stage.search(_plan(), query, other, {})) is ErrorCode.VECTOR_VERSION_MISMATCH
    )
    assert _code(lambda: stage.search(_plan(), query[:2], embedder.spec, {})) is (
        ErrorCode.VECTOR_VERSION_MISMATCH
    )
    assert _code(lambda: stage.embed_query("q", other)) is ErrorCode.VECTOR_VERSION_MISMATCH
    assert _code(lambda: stage.search(_plan(build_id=OTHER_BUILD), query, embedder.spec, {})) is (
        ErrorCode.INDEX_STALE  # no index for that build: never another build's vectors
    )
    embedder.down = True
    assert _code(lambda: stage.embed_query("q", embedder.spec)) is ErrorCode.RETRIEVER_UNAVAILABLE


@pytest.mark.contract("PC13", "SC12", "T09", "B04")
def test_dense_stage_rejects_wrong_dimension_and_unusable_vectors() -> None:
    wrong = _FixedEmbedder({"x": [1.0, 0.0]})  # pinned 3, returns 2
    assert _code(lambda: DenseStage(wrong).stage(BUILD, [_chunk("x")])) is (
        ErrorCode.VECTOR_VERSION_MISMATCH
    )
    for bad in ([0.0, 0.0, 0.0], [math.nan, 1.0, 0.0]):
        with pytest.raises(ValueError):
            DenseStage(_FixedEmbedder({"x": bad})).stage(BUILD, [_chunk("x")])


# --- RRF --------------------------------------------------------------------------------------


def _leg(kind: ScoreKind, chunks: Sequence[str], build_id: str = BUILD) -> list[RankedCandidate]:
    return [
        RankedCandidate(
            build_id=build_id,
            chunk_id=cid,
            source_variant_id=VARIANT,
            score_kind=kind,
            score=1.0 / rank,
            rank=rank,
            pass_no=1,
        )
        for rank, cid in enumerate(chunks, start=1)
    ]


A, B, C, D, E = ("a" * 64, "b" * 64, "c" * 64, "d" * 64, "9" * 64)


@pytest.mark.contract("PC14", "SC16", "B05", "B07")
def test_rrf_known_ranking_dedup_and_exact_ties() -> None:
    plan = _plan()
    fused = rrf_fuse(
        plan,
        plan.config_hash,
        RrfParams(k=60),
        _leg(ScoreKind.BM25, [A, B, C]),
        _leg(ScoreKind.DENSE, [C, A, D]),
        10,
    )
    expected = {
        A: Fraction(1, 61) + Fraction(1, 62),
        C: Fraction(1, 63) + Fraction(1, 61),
        B: Fraction(1, 62),
        D: Fraction(1, 63),
    }
    assert [i.chunk_id for i in fused.items] == [A, C, B, D]  # deduplicated: 4 items, not 6
    for item in fused.items:
        assert item.score == float(expected[item.chunk_id]) and item.score_kind is ScoreKind.RRF
    assert len(fused.stage_scores) == 6  # raw stage scores kept, never merged into RRF
    # a chunk ranked 1 by one leg only ties a chunk ranked 1 by the other: chunk_id breaks it
    tie = rrf_fuse(
        plan,
        plan.config_hash,
        RrfParams(),
        _leg(ScoreKind.BM25, [D]),
        _leg(ScoreKind.DENSE, [B]),
        10,
    )
    assert [i.chunk_id for i in tie.items] == [B, D] and tie.items[0].score == tie.items[1].score

    # the RRF constant is a pinned parameter: A (rank 1 in one leg) vs B (rank 4 in both):
    # 1/(k+1) > 2/(k+4) only for k < 2, so k changes their fused order
    def order(k: int) -> list[str]:
        fused = rrf_fuse(
            plan,
            plan.config_hash,
            RrfParams(k=k),
            _leg(ScoreKind.BM25, [A, C, D, B]),
            _leg(ScoreKind.DENSE, [C, D, E, B]),
            10,
        )
        return [i.chunk_id for i in fused.items]

    assert order(1).index(A) < order(1).index(B)
    assert order(60).index(B) < order(60).index(A)


@pytest.mark.contract("PC14", "B05")
def test_rrf_with_empty_legs() -> None:
    plan = _plan()
    only_dense = rrf_fuse(plan, plan.config_hash, RrfParams(), [], _leg(ScoreKind.DENSE, [C, A]), 5)
    assert [i.chunk_id for i in only_dense.items] == [C, A]
    assert rrf_fuse(plan, plan.config_hash, RrfParams(), [], [], 5).items == ()


@pytest.mark.contract("T15", "PC14", "ER15", "B05")
@pytest.mark.evidence("T15")
def test_t15_mixed_build_fusion_is_rejected() -> None:
    plan = _plan()
    bm25_a = _leg(ScoreKind.BM25, [A, B])
    dense_b = _leg(ScoreKind.DENSE, [C], build_id=OTHER_BUILD)
    assert _code(lambda: rrf_fuse(plan, plan.config_hash, RrfParams(), bm25_a, dense_b, 5)) is (
        ErrorCode.CANDIDATE_BUILD_MISMATCH
    )
    assert (
        _code(lambda: rrf_fuse(plan, "f" * 64, RrfParams(), bm25_a, [], 5))
        is ErrorCode.CONFIG_MISMATCH
    )
    clash = [
        c.model_copy(update={"source_variant_id": uuid4()}) for c in _leg(ScoreKind.DENSE, [A])
    ]
    assert _code(lambda: rrf_fuse(plan, plan.config_hash, RrfParams(), bm25_a, clash, 5)) is (
        ErrorCode.EVIDENCE_PROVENANCE_INVALID
    )
    with pytest.raises(ValueError):  # malformed leg: duplicate chunk / broken ranks / wrong kind
        rrf_fuse(plan, plan.config_hash, RrfParams(), bm25_a + bm25_a, [], 5)
    with pytest.raises(ValueError):
        rrf_fuse(plan, plan.config_hash, RrfParams(), _leg(ScoreKind.DENSE, [A]), [], 5)


# --- service integration over the synthetic fixtures ---------------------------------------


def _scopes(c: Container, *names: str) -> list[UUID]:
    return [
        s.scope_id for n in names for s in c.registry.scopes_for(UUID(case_of(c, n).variant_id))
    ]


def _retrieval(
    c: Container,
    embedder: Any = None,
    grants: dict[str, ScopeFilter] | None = None,
    **kwargs: Any,
) -> BaselineRetrieval:
    if grants is None:
        grants = {READER: ScopeFilter(scope_ids=_scopes(c, *CASES), roles=[SANDBOX_ROLE])}
    return build_baseline_retrieval(
        c, embedder or HashingTestEmbedder(), StaticRetrievalAccess(grants), **kwargs
    )


def _build(c: Container, builder: IndexBuilder, *names: str) -> IndexBuild:
    entries = []
    for name in names:
        result = ingest(c, name)
        entries.append(
            SandboxEntryRequest(
                parser_run_id=result.run.parser_run_id, allowlisted_spans=result.document.locators
            )
        )
    manifest = builder.create_sandbox_manifest(entries)
    build, _ = builder.build(
        BuildRequest(
            mode=BuildMode.SANDBOX_DEV,
            manifest_id=manifest.manifest_id,
            config_hash=builder.config_hash,
        )
    )
    return build


def _search(
    r: BaselineRetrieval,
    build_id: str,
    query: str = "điểm trung bình tối thiểu",
    principal: str = READER,
    **extra: Any,
) -> Any:
    return r.retriever.search(
        {"query": query, "principal_id": principal, "build_id": build_id, **extra}
    )


@pytest.mark.contract("PC11", "PC12", "PC13", "PC14", "SC15", "SC16", "E00", "B03", "B09")
def test_hybrid_search_returns_ranked_chunks_with_lineage(container: Container) -> None:
    r = _retrieval(container)
    build = _build(container, r.builder, *CASES)
    result = _search(r, build.build_id, top_k=5)
    members = {m.chunk_id: m for m in r.builder.members(build.build_id)}
    assert 0 < len(result.hits) <= 5 and [h.rank for h in result.hits] == list(range(1, 6))
    for hit in result.hits:
        ref = members[hit.chunk_id]  # every hit is exactly a validated membership record
        chunk = container.chunker.get_chunk(hit.chunk_id)
        assert (hit.build_id, hit.source_variant_id, hit.index_namespace, hit.scope_role) == (
            ref.build_id,
            ref.source_variant_id,
            ref.index_namespace,
            ref.scope_role,
        )
        assert hit.allowed_scope_ids == ref.allowed_scope_ids and hit.span_refs == ref.span_refs
        assert (hit.chunkset_id, hit.text, hit.text_sha256) == (
            chunk.chunkset_id,
            chunk.text,
            chunk.text_sha256,
        )
        assert hit.fused.score_kind is ScoreKind.RRF and hit.fused.rank == hit.rank
        assert hit.lexical is not None or hit.dense is not None
    both = [h for h in result.hits if h.lexical and h.dense]
    assert both, "a chunk found by both legs appears once, with both stage ranks"
    assert len({h.chunk_id for h in result.hits}) == len(result.hits)
    d = result.diagnostics
    assert (d.experiment, d.benchmark, d.method, d.dense_backend) == (
        "E00",
        "NON_BENCHMARK",
        "BM25+DENSE+RRF",
        "TEST_DOUBLE",
    )
    assert d.members == len(members) == d.authorized_members
    assert result.plan.pass_no == 1 and result.plan.rerank_k is None
    assert result.plan.config_hash == r.retriever.config.config_hash == d.retrieval_config_hash
    # NFC and NFD copies of one text index to the same terms and vectors: an exact tie
    pair = {UUID(case_of(container, n).variant_id) for n in ("r5_vi_nfc", "r5_vi_nfd")}
    hits = _search(r, build.build_id, "học bổng tổng hợp SYN-07").hits
    nfc, nfd = [h for h in hits if h.source_variant_id in pair]
    assert nfc.lexical and nfd.lexical and nfc.dense and nfd.dense
    assert (nfc.lexical.score, nfc.dense.score) == (nfd.lexical.score, nfd.dense.score)
    assert nfd.rank == nfc.rank + 1 and nfc.chunk_id < nfd.chunk_id  # tie -> chunk_id order


@pytest.mark.contract("PC11", "PC14", "B07")
def test_identical_queries_give_identical_rankings() -> None:
    from conftest import _no_sleep
    from sarag.app.bootstrap import build_container

    digests = []
    for _ in range(2):  # two fresh containers, so no state is shared
        c = build_container(sleep=_no_sleep)
        r = _retrieval(c)
        build = _build(c, r.builder, *reversed(CASES))
        first = _search(r, build.build_id)
        assert _search(r, build.build_id).ranking_digest() == first.ranking_digest()
        assert first.plan.plan_id != _search(r, build.build_id).plan.plan_id  # trace IDs only
        digests.append((build.build_id, first.ranking_digest()))
    assert digests[0] == digests[1]


@pytest.mark.contract("PC12", "PC13", "PC14", "B05")
def test_empty_lexical_leg_and_empty_authorized_set(container: Container) -> None:
    r = _retrieval(
        container,
        grants={
            READER: ScopeFilter(scope_ids=_scopes(container, *CASES), roles=[SANDBOX_ROLE]),
            "other-role": ScopeFilter(scope_ids=_scopes(container, *CASES), roles=["OTHER"]),
        },
    )
    build = _build(container, r.builder, *CASES)
    dense_only = _search(r, build.build_id, "zzzq xxyq")
    assert dense_only.diagnostics.lexical_candidates == 0 and dense_only.hits
    assert all(h.lexical is None and h.dense is not None for h in dense_only.hits)
    nothing = _search(r, build.build_id, principal="other-role")  # no member has that role
    assert nothing.hits == () and nothing.diagnostics.authorized_members == 0


# --- authorization: server-side ceiling, narrowing filters, roles -----------------------------


@pytest.mark.contract("T08", "PC11", "ER08", "B04", "B06")
def test_t08_scope_ceiling_filters_only_narrow(container: Container) -> None:
    t32 = _scopes(container, "t32_lists_complete")
    r = _retrieval(
        container,
        grants={
            READER: ScopeFilter(scope_ids=_scopes(container, *CASES), roles=[SANDBOX_ROLE]),
            "t32-only": ScopeFilter(scope_ids=t32, roles=[SANDBOX_ROLE]),
        },
    )
    build = _build(container, r.builder, *CASES)
    t32_variant = UUID(case_of(container, "t32_lists_complete").variant_id)
    # the best matches for this query live in r5 fixtures; the narrow reader never sees them
    narrow = _search(r, build.build_id, principal="t32-only")
    assert narrow.hits and {h.source_variant_id for h in narrow.hits} == {t32_variant}
    assert narrow.diagnostics.authorized_members < narrow.diagnostics.members
    filtered = _search(r, build.build_id, filters={"scope_ids": t32, "roles": [SANDBOX_ROLE]})
    assert {h.source_variant_id for h in filtered.hits} == {t32_variant}
    widened = {"scope_ids": [*t32, *_scopes(container, "r5_vi_nfc")], "roles": [SANDBOX_ROLE]}
    assert _code(lambda: _search(r, build.build_id, principal="t32-only", filters=widened)) is (
        ErrorCode.SCOPE_DISALLOWED
    )
    other_role = {"scope_ids": t32, "roles": ["ADMIN"]}
    assert _code(lambda: _search(r, build.build_id, principal="t32-only", filters=other_role)) is (
        ErrorCode.SCOPE_DISALLOWED
    )
    with pytest.raises(ValidationError):  # an empty filter is never a wildcard
        ScopeFilter(scope_ids=[], roles=[SANDBOX_ROLE])


@pytest.mark.contract("PC11", "PC12", "ER02", "B06")
def test_unknown_principal_and_default_access_are_denied(container: Container) -> None:
    r = _retrieval(container)
    build = _build(container, r.builder, *CASES)
    assert _code(lambda: _search(r, build.build_id, principal="nobody")) is ErrorCode.AUTH_DENIED
    deny = build_baseline_retrieval(container, HashingTestEmbedder())  # no grants: deny-all
    build2 = _build(container, deny.builder, *CASES)
    assert _code(lambda: _search(deny, build2.build_id)) is ErrorCode.AUTH_DENIED
    assert DenyAllRetrievalAccess().ceiling(READER) is None
    # denied before any build lookup: an unknown build is not revealed to a denied caller
    assert _code(lambda: _search(r, "0" * 64, principal="nobody")) is ErrorCode.AUTH_DENIED
    assert _code(lambda: _search(r, "0" * 64)) is ErrorCode.BUILD_NOT_AVAILABLE


@pytest.mark.contract("PC11", "SC10", "T29", "B06")
def test_member_without_scope_ids_is_never_authorized() -> None:
    scope = ScopeFilter(scope_ids=[SCOPE], roles=[SANDBOX_ROLE])
    ref = _ref(_chunk("x"))
    assert scope.admits(ref)
    assert not scope.admits(ref.model_copy(update={"allowed_scope_ids": None}))
    assert not scope.admits(ref.model_copy(update={"allowed_scope_ids": ()}))
    assert not scope.admits(ref.model_copy(update={"scope_role": "OTHER"}))


# --- build, namespace and index isolation ----------------------------------------------------


def _parts(c: Container, embedder: Any = None) -> tuple[IndexBuilder, Bm25Stage, DenseStage]:
    tokenizer = VietnameseTokenizer()
    lexical, dense = Bm25Stage(tokenizer), DenseStage(embedder or HashingTestEmbedder())
    config = BuildConfig(
        chunk_config_hash=c.chunker.config_hash,
        stages=[ChunkSnapshotStage.spec, lexical.spec, dense.spec],
        tokenizer_id=tokenizer.tokenizer_id,
        model_versions=dense.embedder.spec,
    )
    builder = IndexBuilder(
        c.chunker, c.runs, c.registry, config, [ChunkSnapshotStage(), lexical, dense]
    )
    return builder, lexical, dense


def _retriever(
    c: Container, builder: IndexBuilder, lexical: Bm25Stage, dense: DenseStage, **kw: Any
) -> BaselineHybridRetriever:
    config = kw.pop("config", None) or baseline_retrieval_config(builder.config)
    grants = {READER: ScopeFilter(scope_ids=_scopes(c, *CASES), roles=[SANDBOX_ROLE])}
    return BaselineHybridRetriever(
        builder,
        c.chunker,
        VietnameseTokenizer(),
        lexical,
        dense,
        config,
        access=StaticRetrievalAccess(grants),
        **kw,
    )


def _query(r: BaselineHybridRetriever, build_id: str, query: str = "thư giới thiệu") -> Any:
    return r.search({"query": query, "principal_id": READER, "build_id": build_id})


@pytest.mark.contract("T15", "PC12", "PC13", "SC10", "B05")
def test_builds_are_isolated(container: Container) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build_a = _build(container, builder, "t06_table_ok")
    build_b = _build(container, builder, "t32_lists_complete", "r5_vi_nfc")
    t06 = UUID(case_of(container, "t06_table_ok").variant_id)
    hits = _query(r, build_a.build_id, "thư giới thiệu GPA").hits
    assert hits and {h.source_variant_id for h in hits} == {t06}  # never build B's chunks
    assert {h.build_id for h in hits} == {build_a.build_id}
    assert _query(r, build_b.build_id).hits[0].build_id == build_b.build_id
    # another builder's VALIDATED build (the M2A snapshot builder) is unknown here
    m2a = _build(container, container.index_builder, "t06_table_ok")
    assert m2a.config_hash != builder.config_hash
    assert _code(lambda: _query(r, m2a.build_id)) is ErrorCode.BUILD_NOT_AVAILABLE


@pytest.mark.contract("PC11", "ER10", "B04")
def test_build_outside_the_retriever_namespace_is_denied(container: Container) -> None:
    builder, lexical, dense = _parts(container)
    config = baseline_retrieval_config(builder.config).model_copy(
        update={"index_namespace": "candidate"}
    )
    r = _retriever(container, builder, lexical, dense, config=config)
    build = _build(container, builder, "t32_lists_complete")
    assert _code(lambda: _query(r, build.build_id)) is ErrorCode.BUILD_MODE_DENIED


@pytest.mark.contract("PC12", "PC13", "SC10", "ER13", "B03", "B06")
def test_index_entry_outside_the_validated_membership_fails_closed(container: Container) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    assert _query(r, build.build_id).hits
    model, vectors = dense._indexes[build.build_id]  # type: ignore[attr-defined]  # fault
    intruder = "f" * 64
    vectors[intruder] = next(iter(vectors.values()))  # a vector with no membership record
    assert _code(lambda: _query(r, build.build_id)) is ErrorCode.INDEX_STALE
    del vectors[intruder]
    assert _query(r, build.build_id).hits
    docs = lexical._docs[build.build_id]  # type: ignore[attr-defined]
    removed = docs.pop(sorted(docs)[0])  # a member missing from the lexical index
    assert _code(lambda: _query(r, build.build_id)) is ErrorCode.INDEX_STALE
    docs[sorted(vectors)[0]] = removed
    dense._indexes[build.build_id] = (  # type: ignore[attr-defined]
        model.model_copy(update={"revision": "other"}),
        vectors,
    )
    assert _code(lambda: _query(r, build.build_id)) in {
        ErrorCode.INDEX_STALE,
        ErrorCode.VECTOR_VERSION_MISMATCH,
    }


@pytest.mark.contract("PC12", "PC14", "SC16", "ER15", "B06")
def test_leg_output_is_rechecked_before_fusion(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    builder, lexical, dense = _parts(container)
    grants = {
        READER: ScopeFilter(
            scope_ids=_scopes(container, "t32_lists_complete"), roles=[SANDBOX_ROLE]
        )
    }
    r = BaselineHybridRetriever(
        builder,
        container.chunker,
        VietnameseTokenizer(),
        lexical,
        dense,
        baseline_retrieval_config(builder.config),
        access=StaticRetrievalAccess(grants),
    )
    build = _build(container, builder, "t32_lists_complete", "r5_vi_nfc")
    members = builder.members(build.build_id)
    outside = next(
        m
        for m in members
        if m.source_variant_id != UUID(case_of(container, "t32_lists_complete").variant_id)
    )

    def leaking(candidate: dict[str, Any]) -> Callable[..., list[RankedCandidate]]:
        def search(self: Bm25Stage, plan: RetrievalPlan, *args: Any) -> list[RankedCandidate]:
            return [
                RankedCandidate(
                    score_kind=ScoreKind.BM25, score=99.0, rank=1, pass_no=1, **candidate
                )
            ]

        return search

    base = {
        "build_id": build.build_id,
        "chunk_id": outside.chunk_id,
        "source_variant_id": outside.source_variant_id,
    }
    for candidate, code in [
        (base, ErrorCode.AUTH_DENIED),  # a member, but outside the reader's scope
        ({**base, "chunk_id": "f" * 64}, ErrorCode.EVIDENCE_PROVENANCE_INVALID),  # not a member
        ({**base, "source_variant_id": uuid4()}, ErrorCode.EVIDENCE_PROVENANCE_INVALID),
        ({**base, "build_id": OTHER_BUILD}, ErrorCode.CANDIDATE_BUILD_MISMATCH),
    ]:
        monkeypatch.setattr(Bm25Stage, "search", leaking(candidate))
        assert _code(lambda: _query(r, build.build_id)) is code


# --- freshness: QA, source and stored-record changes after VALIDATED --------------------------


@pytest.mark.contract("T12", "PC12", "ER13", "B06")
def test_qa_revision_makes_the_build_stale_despite_passed_checks(reviewed: Container) -> None:
    builder, lexical, dense = _parts(reviewed)
    r = _retriever(reviewed, builder, lexical, dense)
    build = _build(reviewed, builder, "t32_lists_complete")
    assert all(k.passed for k in builder.run_postbuild_checks(build.build_id))
    assert _query(r, build.build_id).hits
    _exclude_a_list(reviewed, "t32_lists_complete")  # a reviewer now excludes one list
    assert builder.get(build.build_id).status is BuildState.VALIDATED  # state alone says "ok"
    assert all(k.passed for k in builder.get(build.build_id).postbuild_checks or ())  # old PASS
    with pytest.raises(ContractError) as exc:
        _query(r, build.build_id)
    assert exc.value.code is ErrorCode.INDEX_STALE
    assert exc.value.details == {"build_id": build.build_id, "cause": "STALE_CHUNKSET"}


@pytest.mark.contract("PC12", "ER13", "SC04", "B06")
def test_source_scope_change_makes_the_build_stale(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    variant = UUID(case_of(container, "t32_lists_complete").variant_id)
    original = container.registry.scopes_for

    def widened(variant_id: UUID) -> list[SourceScope]:
        scopes = original(variant_id)
        if variant_id != variant:
            return scopes
        return [*scopes, scopes[0].model_copy(update={"scope_id": uuid4(), "cycle_id": "2027"})]

    monkeypatch.setattr(container.registry, "scopes_for", widened)
    with pytest.raises(ContractError) as exc:
        _query(r, build.build_id)
    assert (exc.value.code, exc.value.details["cause"]) == (  # type: ignore[index]
        ErrorCode.INDEX_STALE,
        "SCOPE_DISALLOWED",
    )


@pytest.mark.contract("PC12", "ER13", "ER25", "B06")
def test_changed_extraction_or_tampered_membership_is_never_served(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    stored = builder._members[build.build_id]  # type: ignore[attr-defined]  # fault
    victim = next(iter(stored.values()))
    original_scopes = victim.allowed_scope_ids
    object.__setattr__(victim, "allowed_scope_ids", (uuid4(),))
    with pytest.raises(ContractError) as exc:
        _query(r, build.build_id)
    assert (exc.value.code, exc.value.details["cause"]) == (  # type: ignore[index]
        ErrorCode.INDEX_STALE,
        "UNAUTHORIZED_MEMBER",
    )
    object.__setattr__(victim, "allowed_scope_ids", original_scopes)
    assert _query(r, build.build_id).hits

    # the extraction of a pinned parser run changes under its ID: an integrity fault (ER25)
    run_id = ingest(container, "t32_lists_complete").run.parser_run_id
    document = container.runs.document(run_id)
    assert document is not None
    altered = document.model_copy(
        update={
            "blocks": [
                document.blocks[0].model_copy(update={"text": "đã sửa"}),
                *document.blocks[1:],
            ]
        }
    )
    monkeypatch.setattr(container.runs, "document", lambda _run_id: altered)
    with pytest.raises(ImmutablePayloadConflict):
        _query(r, build.build_id)


# --- configuration pins (T09, PR #3 R08) -------------------------------------------------------


@pytest.mark.contract("T09", "PC12", "PC13", "SC12", "ER14", "B04")
@pytest.mark.evidence("T09")
def test_t09_tokenizer_or_model_change_is_detected_before_search(container: Container) -> None:
    embedder = HashingTestEmbedder()
    builder, lexical, dense = _parts(container, embedder)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    assert _query(r, build.build_id).hits
    # a reader with another build config (other tokenizer/model) never matches this build
    assert _code(lambda: builder.require_current(build.build_id, "f" * 64)) is (
        ErrorCode.CONFIG_MISMATCH
    )
    # the embedding model is upgraded under the same build: refused, not silently mixed
    embedder._spec = embedder.spec.model_copy(update={"revision": "2"})  # type: ignore[attr-defined]
    assert _code(lambda: _query(r, build.build_id)) is ErrorCode.VECTOR_VERSION_MISMATCH
    # wiring a retriever whose pins disagree with the build config fails at startup
    with pytest.raises(ValueError):
        _retriever(container, builder, lexical, dense)
    other = _parts(container, HashingTestEmbedder(dimension=32))[0]
    assert other.config_hash != builder.config_hash  # dimension is part of the build identity
    assert build_identity("a" * 64, other.config_hash, BuildMode.SANDBOX_DEV) != build_identity(
        "a" * 64, builder.config_hash, BuildMode.SANDBOX_DEV
    )


class _NoPinBm25(Bm25Stage):
    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> Any:
        return super().stage(build_id, chunks).model_copy(update={"tokenizer_id": None})


class _NoPinDense(DenseStage):
    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> Any:
        return super().stage(build_id, chunks).model_copy(update={"model": None})


@pytest.mark.contract("T09", "PC08", "SC12", "A06", "B03", "B04")
def test_real_stages_must_report_their_pins(container: Container) -> None:
    tokenizer, embedder = VietnameseTokenizer(), HashingTestEmbedder()
    with pytest.raises(ValidationError):  # a bm25 stage needs a tokenizer pin in the config
        BuildConfig(
            chunk_config_hash=container.chunker.config_hash,
            stages=[Bm25Stage.spec],
            model_versions=embedder.spec,
        )
    with pytest.raises(ValidationError):  # a dense stage needs a model pin
        BuildConfig(
            chunk_config_hash=container.chunker.config_hash,
            stages=[DenseStage.spec],
            tokenizer_id=tokenizer.tokenizer_id,
        )
    for stages, code in [
        ([_NoPinBm25(tokenizer), DenseStage(embedder)], ErrorCode.CONFIG_MISMATCH),
        ([Bm25Stage(tokenizer), _NoPinDense(embedder)], ErrorCode.VECTOR_VERSION_MISMATCH),
    ]:
        config = BuildConfig(
            chunk_config_hash=container.chunker.config_hash,
            stages=[s.spec for s in stages],
            tokenizer_id=tokenizer.tokenizer_id,
            model_versions=embedder.spec,
        )
        builder = IndexBuilder(
            container.chunker, container.runs, container.registry, config, stages
        )
        with pytest.raises(ContractError) as exc:
            _build(container, builder, "t32_lists_complete")
        assert exc.value.code is code
        (build,) = builder.builds()
        assert build.status is BuildState.FAILED
        assert all(s.chunk_ids(build.build_id) is None for s in stages)  # type: ignore[attr-defined]


@pytest.mark.contract("PC13", "SC12", "T09", "B04")
def test_staging_with_a_wrong_dimension_fails_the_build(container: Container) -> None:
    class _Short(HashingTestEmbedder):
        def embed(self, texts: Sequence[str]) -> list[list[float]]:
            return [v[:-1] for v in super().embed(texts)]

    builder, lexical, _ = _parts(container, _Short())
    with pytest.raises(ContractError) as exc:
        _build(container, builder, "t32_lists_complete")
    assert exc.value.code is ErrorCode.VECTOR_VERSION_MISMATCH
    (build,) = builder.builds()
    assert build.status is BuildState.FAILED and lexical.chunk_ids(build.build_id) is None


# --- failures: partial staging, provider outage, deadline -------------------------------------


class _FlakyEmbedder(HashingTestEmbedder):
    def __init__(self) -> None:
        super().__init__()
        self.fail_staging = False
        self.fail_queries = False

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if self.fail_staging or (self.fail_queries and len(texts) == 1):
            raise ConnectionError("injected embedding provider outage")
        return super().embed(texts)


@pytest.mark.contract("T11", "PC08", "ER11", "A05", "B08")
def test_dense_failure_after_bm25_staging_leaves_nothing_servable(container: Container) -> None:
    embedder = _FlakyEmbedder()
    embedder.fail_staging = True
    builder, lexical, dense = _parts(container, embedder)
    r = _retriever(container, builder, lexical, dense)
    with pytest.raises(ContractError) as exc:
        _build(container, builder, "t32_lists_complete")
    assert exc.value.code is ErrorCode.INDEX_BUILD_FAILED
    assert exc.value.details["cause"] == "STAGE_ERROR"  # type: ignore[index]
    build_id = exc.value.details["build_id"]  # type: ignore[index]
    assert lexical.chunk_ids(build_id) is None and dense.chunk_ids(build_id) is None
    assert builder.get(build_id).status is BuildState.FAILED
    assert _code(lambda: _query(r, build_id)) is ErrorCode.BUILD_NOT_AVAILABLE


@pytest.mark.contract("T14", "PC13", "PC14", "ER14", "B08")
@pytest.mark.evidence("T14")
def test_t14_dense_outage_is_a_system_failure_not_a_lexical_answer(container: Container) -> None:
    embedder = _FlakyEmbedder()
    builder, lexical, dense = _parts(container, embedder)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    assert _query(r, build.build_id).hits
    embedder.fail_queries = True  # BM25 still works; the profile has no single-leg fallback
    with pytest.raises(ContractError) as exc:
        _query(r, build.build_id)
    assert exc.value.code is ErrorCode.RETRIEVER_UNAVAILABLE
    assert exc.value.details == {"leg": "dense", "error": "ConnectionError"}
    assert r.config.degraded_policy == "FAIL_CLOSED"


@pytest.mark.contract("T14", "PC12", "PC13", "ER14", "B08")
def test_a_failing_index_backend_fails_the_request(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")

    def down(*_: Any) -> list[RankedCandidate]:
        raise OSError("injected index backend outage")

    for stage, leg in ((Bm25Stage, "bm25"), (DenseStage, "dense")):
        with monkeypatch.context() as m:
            m.setattr(stage, "search", down)
            with pytest.raises(ContractError) as exc:
                _query(r, build.build_id)
        assert exc.value.code is ErrorCode.RETRIEVER_UNAVAILABLE
        assert exc.value.details == {"leg": leg, "error": "OSError"}  # never a 1-leg answer


@pytest.mark.contract("PC14", "PC15", "ER15", "B06")
def test_chunk_changed_after_the_freshness_gate_is_not_served(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    gate = BaselineHybridRetriever._current_members
    real_get = container.chunker.get_chunk

    def gate_then_change(self: BaselineHybridRetriever, build_id: str) -> Any:
        members = gate(self, build_id)  # the gate passes; then the stored chunk changes
        monkeypatch.setattr(
            container.chunker,
            "get_chunk",
            lambda cid: real_get(cid).model_copy(update={"text": "nội dung bị thay"}),
        )
        return members

    monkeypatch.setattr(BaselineHybridRetriever, "_current_members", gate_then_change)
    assert _code(lambda: _query(r, build.build_id)) is ErrorCode.EVIDENCE_PROVENANCE_INVALID


@pytest.mark.contract("PC11", "ER14", "B08")
def test_deadline_exceeded_fails_the_request(container: Container) -> None:
    ticks = iter(range(0, 10_000, 40))  # 40 s per clock read; the plan allows 30 s
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense, clock=lambda: float(next(ticks)))
    build = _build(container, builder, "t32_lists_complete")
    assert _code(lambda: _query(r, build.build_id)) is ErrorCode.RETRIEVER_UNAVAILABLE


# --- request validation and baseline isolation -------------------------------------------------


@pytest.mark.contract("PC11", "ER01")
def test_malformed_requests_are_rejected(container: Container) -> None:
    r = _retrieval(container)
    build = _build(container, r.builder, "t32_lists_complete")
    for request in [
        {"query": "", "principal_id": READER, "build_id": build.build_id},
        {"query": "!!! ---", "principal_id": READER, "build_id": build.build_id},
        {"query": "x" * 2001, "principal_id": READER, "build_id": build.build_id},
        {"query": "học bổng", "principal_id": READER, "build_id": build.build_id, "top_k": 11},
        {"query": "học bổng", "principal_id": READER, "build_id": build.build_id, "mode": "X"},
        {"query": "học bổng", "principal_id": READER, "build_id": "not-a-build"},
    ]:
        assert _code(lambda request=request: r.retriever.search(request)) is ErrorCode.INPUT_INVALID


@pytest.mark.contract("PC11", "PC14", "B02", "B05")
def test_baseline_profile_is_fixed_and_isolated(container: Container) -> None:
    r = _retrieval(container)
    config = r.retriever.config
    assert (config.profile_id, config.profile_version, config.degraded_policy) == (
        "BASELINE_HYBRID_RRF",
        "1",
        "FAIL_CLOSED",
    )
    assert (config.bm25.k1, config.bm25.b, config.rrf.k) == (1.2, 0.75, 60)
    assert (config.bm25_k, config.dense_k, config.top_k) == (50, 50, 10)
    assert config.build_config_hash == r.builder.config_hash
    assert config == baseline_retrieval_config(r.builder.config)  # reproducible from the build
    data = config.model_dump(mode="json")
    for change in (
        {"profile_id": "ADAPTIVE"},
        {"rerank_k": 5},
        {"degraded_policy": "LEXICAL"},
        {"adaptive": True},
    ):
        with pytest.raises(ValidationError):
            RetrievalConfig.model_validate({**data, **change})
    assert RetrievalConfig.model_validate(data).config_hash == config.config_hash


@pytest.mark.contract("PC08", "A06", "A08")
def test_m2a_snapshot_builder_is_unchanged(container: Container) -> None:
    assert container.index_builder.config == default_build_config(container.chunker.config_hash)
    assert [s.name for s in container.index_builder.config.stages] == ["chunk_snapshot"]


@pytest.mark.contract("PC13", "B02")
def test_local_model_adapter_requires_an_immutable_revision() -> None:
    for revision in ("main", "v1.0", "5617a9f"):
        with pytest.raises(ValueError, match="40-hex"):
            SentenceTransformerEmbedder(
                VersionedModelSpec(model_id="BAAI/bge-m3", revision=revision, dimension=1024)
            )


# --- CLI smoke ------------------------------------------------------------------------------


@pytest.mark.contract("E00", "DF14", "PC11", "PC14", "B09")
def test_search_sandbox_smoke_is_deterministic_and_non_benchmark(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["search-sandbox", "--embedder", "test-hashing"]) == 0
    first = capsys.readouterr().out
    assert main(["search-sandbox", "--embedder", "test-hashing"]) == 0
    assert capsys.readouterr().out == first
    report = json.loads(first)
    assert (report["schema"], report["experiment"], report["benchmark"]) == (
        "retrieval-smoke-v1",
        "E00",
        "NON_BENCHMARK",
    )
    assert report["dense_backend"]["kind"] == "TEST_DOUBLE"
    assert report["dense_backend"]["real_model"] is False
    assert all(k["passed"] for k in report["security_checks"])
    assert all(q["hits"] and q["repeatable"] for q in report["cases"])
    assert {r["name"] for r in report["stage_reports"]} == {"chunk_snapshot", "bm25", "dense"}
    for metric in ("recall", "mrr", "ndcg", "precision", "accuracy"):
        assert metric not in first.lower()
    with pytest.raises(SystemExit):  # the embedder is never chosen silently
        main(["search-sandbox"])


# --- PR #5 review: candidate provenance (R03), tokenless BM25 (R04), payload integrity (R05) --


def _forge(
    monkeypatch: pytest.MonkeyPatch,
    stage: type,
    change: Callable[[RankedCandidate], dict[str, Any]],
) -> None:
    """Make one real leg return its genuine first candidate with altered metadata."""
    real = stage.search

    def search(self: Any, plan: RetrievalPlan, *args: Any) -> list[RankedCandidate]:
        out = real(self, plan, *args)
        return [out[0].model_copy(update=change(out[0])), *out[1:]] if out else out

    monkeypatch.setattr(stage, "search", search)


def _provenance_setup(c: Container) -> tuple[BaselineHybridRetriever, IndexBuild]:
    builder, lexical, dense = _parts(c)
    r = _retriever(c, builder, lexical, dense)
    return r, _build(c, builder, "t32_lists_complete", "r5_vi_nfc")


FORGED_LOCATOR = HtmlLocator(element_path="/forged", capture_ref="forged")


@pytest.mark.contract("PC12", "PC13", "PC14", "SC16", "ER15", "B05", "B06")
@pytest.mark.parametrize("stage", [Bm25Stage, DenseStage], ids=["bm25", "dense"])
@pytest.mark.parametrize(
    "forgery",
    ["foreign_scope", "authorized_extra_scope", "dropped_scopes", "locator", "index_ref"],
)
def test_forged_candidate_provenance_is_rejected(
    container: Container, monkeypatch: pytest.MonkeyPatch, stage: type, forgery: str
) -> None:
    r, build = _provenance_setup(container)
    clean = _query(r, build.build_id)
    other = _scopes(container, "r5_vi_nfc")[0]  # a scope the reader IS allowed to see

    def change(c: RankedCandidate) -> dict[str, Any]:
        return {
            "foreign_scope": {"scope_ids": (uuid4(),)},
            "authorized_extra_scope": {
                "scope_ids": tuple(sorted({*(c.scope_ids or ()), other}, key=str))
            },
            "dropped_scopes": {"scope_ids": None},
            "locator": {"span_locator": FORGED_LOCATOR},
            "index_ref": {"index_ref_id": "forged-index-entry"},
        }[forgery]

    _forge(monkeypatch, stage, change)
    with pytest.raises(ContractError) as exc:
        _query(r, build.build_id)
    assert exc.value.code is ErrorCode.EVIDENCE_PROVENANCE_INVALID  # nothing is returned
    assert exc.value.details["score_kind"] == ("BM25" if stage is Bm25Stage else "DENSE")  # type: ignore[index]
    assert clean.hits  # the same query without the forgery is served


@pytest.mark.contract("PC14", "SC16", "ER15", "B05")
def test_legs_disagreeing_on_a_chunks_scopes_are_rejected(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    r, build = _provenance_setup(container)
    _forge(monkeypatch, Bm25Stage, lambda c: {"scope_ids": (uuid4(),)})
    _forge(monkeypatch, DenseStage, lambda c: {"scope_ids": (uuid4(),)})
    assert _code(lambda: _query(r, build.build_id)) is ErrorCode.EVIDENCE_PROVENANCE_INVALID
    plan = _plan()  # fusion itself also refuses a chunk with two different provenances
    bm25 = _leg(ScoreKind.BM25, [A])
    dense = [c.model_copy(update={"scope_ids": (uuid4(),)}) for c in _leg(ScoreKind.DENSE, [A])]
    assert _code(lambda: rrf_fuse(plan, plan.config_hash, RrfParams(), bm25, dense, 5)) is (
        ErrorCode.EVIDENCE_PROVENANCE_INVALID
    )


@pytest.mark.contract("PC14", "SC10", "SC16", "B05", "B09")
def test_returned_provenance_comes_from_membership_and_scores_are_kept(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    r, build = _provenance_setup(container)
    clean = _query(r, build.build_id)
    for hit in clean.hits:
        for candidate in (hit.fused, hit.lexical, hit.dense):
            if candidate is not None:
                assert candidate.scope_ids == hit.allowed_scope_ids
                assert candidate.source_variant_id == hit.source_variant_id
                assert candidate.build_id == hit.build_id
    # a leg that cites a locator the member really has is accepted, ranking unchanged
    _forge(monkeypatch, Bm25Stage, lambda c: {"span_locator": None})
    first = clean.hits[0]
    spans = {h.chunk_id: h.span_refs for h in clean.hits}
    _forge(
        monkeypatch,
        Bm25Stage,
        lambda c: {"span_locator": spans.get(c.chunk_id, (None,))[0]},
    )
    cited = _query(r, build.build_id)
    assert [h.chunk_id for h in cited.hits] == [h.chunk_id for h in clean.hits]
    assert [h.fused.score for h in cited.hits] == [h.fused.score for h in clean.hits]
    top = next(h for h in cited.hits if h.lexical and h.lexical.rank == 1)
    assert top.lexical is not None and top.lexical.span_locator in top.span_refs
    assert first.chunk_id == cited.hits[0].chunk_id


TOKENLESS = (_chunk("!!!"), _chunk("--- ... ///"))


@pytest.mark.contract("PC12", "B03")
def test_bm25_tokenless_corpus_is_an_empty_leg_not_an_outage() -> None:
    stage = Bm25Stage(VietnameseTokenizer())
    stage.stage(BUILD, [*TOKENLESS, D1, D2])
    terms = VietnameseTokenizer().terms

    def search(query: str, docs: Sequence[Chunk]) -> list[RankedCandidate]:
        refs = {d.chunk_id: _ref(d) for d in docs}
        return stage.search(_plan(), terms(query), refs, Bm25Params())

    assert search("mèo chó", TOKENLESS) == []  # all authorized docs tokenless: no division
    assert search("mèo", []) == []  # nothing authorized
    assert search("khủng long", [*TOKENLESS, D1]) == []  # no matching term
    # mixed: tokenless documents count in N and avgdl with length 0, formula unchanged
    (hit,) = search("mèo", [*TOKENLESS, D1, D2])
    assert hit.chunk_id == D1.chunk_id
    assert hit.score == pytest.approx(_okapi(tf=2, dl=3, avgdl=5 / 4, n=4, df=1), abs=1e-12)
    (only,) = search("mèo", [D1])  # ordinary scoring still matches the Okapi formula
    assert only.score == pytest.approx(_okapi(tf=2, dl=3, avgdl=3, n=1, df=1), abs=1e-12)


@pytest.mark.contract("PC12", "PC13", "ER13", "B03", "B06")
@pytest.mark.parametrize(
    "mutation", ["bm25_tf", "bm25_extra_term", "bm25_dropped_term", "dense_coordinate"]
)
def test_same_id_index_payload_mutation_is_detected(container: Container, mutation: str) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    assert _query(r, build.build_id).hits
    docs = lexical._docs[build.build_id]  # type: ignore[attr-defined]  # fault injection
    _, vectors = dense._indexes[build.build_id]  # type: ignore[attr-defined]
    target = sorted(docs)[0]
    with pytest.raises(TypeError):  # committed postings are read-only views
        docs[target]["thư"] = 99  # type: ignore[index]
    tf = dict(docs[target])
    if mutation == "bm25_tf":
        tf[next(iter(tf))] += 5
    elif mutation == "bm25_extra_term":
        tf["học_bổng_giả"] = 1
    elif mutation == "bm25_dropped_term":
        tf.pop(next(iter(tf)))
    if mutation.startswith("bm25"):
        docs[target] = MappingProxyType(tf)  # same chunk ID, different posting
        leg = "bm25"
    else:
        vectors[target] = tuple(-x for x in vectors[target])  # same ID and norm, flipped
        leg = "dense"
    assert lexical.chunk_ids(build.build_id) == frozenset(docs)  # IDs alone look fine
    with pytest.raises(ContractError) as exc:
        _query(r, build.build_id)
    assert exc.value.code is ErrorCode.INDEX_STALE
    assert exc.value.details == {"build_id": build.build_id, "leg": leg}


@pytest.mark.contract("PC13", "T09", "ER13", "ER14", "B04", "B06")
def test_vector_metadata_change_under_the_same_model_id_is_detected(container: Container) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    model, vectors = dense._indexes[build.build_id]  # type: ignore[attr-defined]
    for change in ({"passage_prefix": "passage: "}, {"revision": "2"}):
        dense._indexes[build.build_id] = (model.model_copy(update=change), vectors)  # type: ignore[attr-defined]
        assert _code(lambda: _query(r, build.build_id)) in {
            ErrorCode.VECTOR_VERSION_MISMATCH,
            ErrorCode.INDEX_STALE,
        }
    dense._indexes[build.build_id] = (model, vectors)  # type: ignore[attr-defined]
    assert _query(r, build.build_id).hits


class _LeakyEmbedder(HashingTestEmbedder):
    """Keeps the lists it returned and edits them later, like a buggy shared buffer."""

    def __init__(self) -> None:
        super().__init__()
        self.returned: list[list[float]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out = super().embed(texts)
        self.returned.extend(out)
        return out


@pytest.mark.contract("PC13", "B04", "B06")
def test_caller_held_vectors_and_chunks_cannot_change_the_index(container: Container) -> None:
    embedder = _LeakyEmbedder()
    builder, lexical, dense = _parts(container, embedder)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    before = _query(r, build.build_id).ranking_digest()
    for vector in embedder.returned:
        vector[:] = [0.0] * len(vector)
        vector[0] = 1.0
    assert _query(r, build.build_id).ranking_digest() == before  # stored tuples untouched
    assert dense.payload_sha256(build.build_id) == next(
        s.payload_sha256 for s in builder.stage_reports(build.build_id) if s.name == "dense"
    )


class _UnattestedBm25(Bm25Stage):
    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> Any:
        return super().stage(build_id, chunks).model_copy(update={"payload_sha256": None})


@pytest.mark.contract("PC08", "A05", "B03")
def test_real_stages_must_attest_their_payload(container: Container) -> None:
    tokenizer, embedder = VietnameseTokenizer(), HashingTestEmbedder()
    stages = [_UnattestedBm25(tokenizer), DenseStage(embedder)]
    config = BuildConfig(
        chunk_config_hash=container.chunker.config_hash,
        stages=[s.spec for s in stages],
        tokenizer_id=tokenizer.tokenizer_id,
        model_versions=embedder.spec,
    )
    builder = IndexBuilder(container.chunker, container.runs, container.registry, config, stages)
    with pytest.raises(ContractError) as exc:
        _build(container, builder, "t32_lists_complete")
    assert exc.value.code is ErrorCode.INDEX_BUILD_FAILED
    assert exc.value.details["cause"] == "UNATTESTED_STAGE"  # type: ignore[index]
    # payload digests are deterministic: two fresh builds of the same input agree
    one, two = _parts(container)[0], _parts(container)[0]
    ids = [_build(container, b, "t32_lists_complete").build_id for b in (one, two)]
    assert ids[0] == ids[1]
    assert one.stage_reports(ids[0]) == two.stage_reports(ids[1])


# --- real-model adapter contract (stubbed sentence_transformers; NOT a real-model run) ----

E5_SMALL = VersionedModelSpec(
    model_id="intfloat/multilingual-e5-small",
    revision="614241f622f53c4eeff9890bdc4f31cfecc418b3",
    dimension=384,
    query_prefix="query: ",
    passage_prefix="passage: ",
    max_seq_length=512,
)


class _StubModel:
    """Stands in for sentence_transformers.SentenceTransformer; records how it is called."""

    calls: ClassVar[list[dict[str, Any]]] = []

    def __init__(self, model_id: str, **kwargs: Any) -> None:
        self.init = {"model_id": model_id, **kwargs}
        self.max_seq_length = 128
        self.dimension = 384

    def get_embedding_dimension(self) -> int:
        return self.dimension

    def tokenizer(self, texts: list[str], truncation: bool) -> dict[str, list[list[int]]]:
        return {"input_ids": [[0] * (len(t.split()) + 2) for t in texts]}

    def encode(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        _StubModel.calls.append({"texts": texts, **kwargs})
        return [[1.0] + [0.0] * (self.dimension - 1) for _ in texts]


@pytest.fixture
def stub_st(monkeypatch: pytest.MonkeyPatch) -> type[_StubModel]:
    import sys
    import types

    module = types.ModuleType("sentence_transformers")
    module.SentenceTransformer = _StubModel  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sentence_transformers", module)
    _StubModel.calls = []
    return _StubModel


@pytest.mark.contract("PC13", "B02", "B04")
def test_local_adapter_pins_revision_dimension_length_and_counts_truncation(
    stub_st: type[_StubModel], monkeypatch: pytest.MonkeyPatch
) -> None:
    embedder = SentenceTransformerEmbedder(E5_SMALL)
    model = embedder._model  # type: ignore[attr-defined]
    assert model.init == {
        "model_id": "intfloat/multilingual-e5-small",
        "revision": E5_SMALL.revision,
        "device": "cpu",
        "local_files_only": True,  # no download unless explicitly allowed
    }
    assert model.max_seq_length == 512 and embedder.backend == "LOCAL_MODEL"
    long_text = " ".join(["từ"] * 600)  # 602 tokens with special tokens > 512
    vectors = embedder.embed(["passage: ngắn", long_text])
    assert len(vectors) == 2 and len(vectors[0]) == 384
    assert (embedder.embedded_inputs, embedder.truncated_inputs) == (2, 1)
    assert stub_st.calls[0]["batch_size"] == 1 and stub_st.calls[0]["normalize_embeddings"] is False
    # the domain, not the adapter, adds the pinned prefixes
    dense = DenseStage(embedder)
    dense.stage(BUILD, [_chunk("học bổng")])
    assert stub_st.calls[-1]["texts"] == ["passage: học bổng"]
    dense.embed_query("hạn nộp", E5_SMALL)
    assert stub_st.calls[-1]["texts"] == ["query: hạn nộp"]
    # a loaded model that is not the pinned one is refused
    monkeypatch.setattr(_StubModel, "get_embedding_dimension", lambda self: 768)
    with pytest.raises(ValueError, match="dimension"):
        SentenceTransformerEmbedder(E5_SMALL)
    with pytest.raises(ValueError, match="max_seq_length"):
        SentenceTransformerEmbedder(E5_SMALL.model_copy(update={"max_seq_length": None}))


@pytest.mark.contract("T09", "SC12", "PC13", "B04")
def test_switching_or_reconfiguring_the_embedder_changes_the_build_identity(
    container: Container,
) -> None:
    def config_hash(spec: VersionedModelSpec) -> str:
        return BuildConfig(
            chunk_config_hash=container.chunker.config_hash,
            stages=[ChunkSnapshotStage.spec, Bm25Stage.spec, DenseStage.spec],
            tokenizer_id=VietnameseTokenizer().tokenizer_id,
            model_versions=spec,
        ).config_hash

    variants = [
        HashingTestEmbedder().spec,
        E5_SMALL,
        E5_SMALL.model_copy(update={"revision": "0" * 40}),
        E5_SMALL.model_copy(update={"query_prefix": ""}),
        E5_SMALL.model_copy(update={"passage_prefix": ""}),
        E5_SMALL.model_copy(update={"max_seq_length": 256}),
    ]
    hashes = [config_hash(v) for v in variants]
    assert len(set(hashes)) == len(hashes)  # each pin is part of the build identity


@pytest.mark.contract("PC12", "PC13", "ER13", "B06")
def test_missing_committed_attestation_fails_closed(container: Container) -> None:
    builder, lexical, dense = _parts(container)
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    reports = builder._reports[build.build_id]  # type: ignore[attr-defined]  # fault injection
    for i, report in enumerate(list(reports)):
        if report.name in {"bm25", "dense"}:
            reports[i] = report.model_copy(update={"payload_sha256": None})
            with pytest.raises(ContractError) as exc:
                _query(r, build.build_id)
            assert exc.value.code is ErrorCode.INDEX_STALE
            assert exc.value.details["leg"] == report.name  # type: ignore[index]
            reports[i] = report
    assert _query(r, build.build_id).hits


# --- PR #5 review D603 R09: the committed attestations are owned by the builder ----------


class _ReportKeepingBm25(Bm25Stage):
    """Keeps the report object it handed to the builder, to edit it after VALIDATED."""

    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> Any:
        self.last_report = super().stage(build_id, chunks)
        return self.last_report


def _bm25_digest(builder: IndexBuilder, build_id: str) -> str | None:
    return next(r.payload_sha256 for r in builder.stage_reports(build_id) if r.name == "bm25")


@pytest.mark.contract("PC08", "PC12", "ER13", "A05", "B06")
def test_returned_or_retained_stage_reports_cannot_change_the_trust_anchor(
    container: Container,
) -> None:
    tokenizer = VietnameseTokenizer()
    lexical, dense = _ReportKeepingBm25(tokenizer), DenseStage(HashingTestEmbedder())
    config = BuildConfig(
        chunk_config_hash=container.chunker.config_hash,
        stages=[ChunkSnapshotStage.spec, lexical.spec, dense.spec],
        tokenizer_id=tokenizer.tokenizer_id,
        model_versions=dense.embedder.spec,
    )
    builder = IndexBuilder(
        container.chunker,
        container.runs,
        container.registry,
        config,
        [ChunkSnapshotStage(), lexical, dense],
    )
    r = _retriever(container, builder, lexical, dense)
    build = _build(container, builder, "t32_lists_complete")
    committed = _bm25_digest(builder, build.build_id)
    before = _query(r, build.build_id).ranking_digest()

    # 1. a reader edits a returned report (deliberate frozen-model bypass)
    for report in builder.stage_reports(build.build_id):
        object.__setattr__(report, "payload_sha256", "0" * 64)
    # 2. the stage edits the report object it returned at staging time
    object.__setattr__(lexical.last_report, "payload_sha256", "1" * 64)
    assert _bm25_digest(builder, build.build_id) == committed
    assert _query(r, build.build_id).ranking_digest() == before  # no forced INDEX_STALE

    # 3. forge the anchor to match a tampered index: the tampering is still detected
    docs = lexical._docs[build.build_id]  # type: ignore[attr-defined]  # fault injection
    target = sorted(docs)[0]
    docs[target] = MappingProxyType({**docs[target], "thư": 99})
    forged = lexical.payload_sha256(build.build_id)
    for report in builder.stage_reports(build.build_id):
        if report.name == "bm25":
            object.__setattr__(report, "payload_sha256", forged)
    object.__setattr__(lexical.last_report, "payload_sha256", forged)
    with pytest.raises(ContractError) as exc:
        _query(r, build.build_id)
    assert exc.value.code is ErrorCode.INDEX_STALE
    assert exc.value.details == {"build_id": build.build_id, "leg": "bm25"}
    assert _bm25_digest(builder, build.build_id) == committed
