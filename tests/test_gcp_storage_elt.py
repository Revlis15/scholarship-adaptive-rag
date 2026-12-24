"""RAG schema, migrations, pgvector search and the ELT job on a real PostgreSQL + pgvector.

Skipped unless ``SARAG_TEST_RAG_ADMIN_URL`` points at a disposable server with the vector
extension available (for example the ``pgvector/pgvector:pg17`` image bound to loopback).
Each test creates and drops its own database. Inputs are the repository's synthetic fixtures.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from elt_allowlist import allowlist_for, approve

ADMIN_URL = os.environ.get("SARAG_TEST_RAG_ADMIN_URL", "")
pytestmark = pytest.mark.skipif(
    not ADMIN_URL, reason="needs SARAG_TEST_RAG_ADMIN_URL (PostgreSQL + pgvector)"
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"


@pytest.fixture
def db_url() -> Iterator[str]:
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    name = f"sl_rag_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" ENCODING UTF8 TEMPLATE template0')
    params = conninfo_to_dict(ADMIN_URL)
    params["dbname"] = name
    try:
        yield make_conninfo(**params)
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _stage(tmp: Path, docs: list[tuple[str, str, str, str]]) -> dict[str, Any]:
    """Copy fixtures under raw/ and write a source manifest; returns the manifest dict."""
    entries = []
    for doc_id, rel, mime, admission in docs:
        src = FIXTURES / rel
        key = f"raw/synthetic/{src.name}"
        (tmp / key).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, tmp / key)
        entries.append(
            {
                "document_id": doc_id,
                "raw_key": key,
                "sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
                "mime": mime,
                "admission": admission,
                "title": doc_id,
            }
        )
    manifest = {"manifest_version": 1, "corpus_label": "synthetic-smoke", "documents": entries}
    path = tmp / "raw/manifests/smoke.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest), "utf-8")
    return manifest


DOCS = [
    ("SYN-PDF-1", "pdf/t06_table_ok.pdf", "application/pdf", "ADMITTED"),
    ("SYN-PDF-2", "pdf/r3_prose_control.pdf", "application/pdf", "ADMITTED"),
    ("SYN-HTML-1", "html/t32_lists_complete.html", "text/html", "ADMITTED"),
    ("SYN-HTML-PENDING", "html/r5_vi_nfc.html", "text/html", "PENDING"),
    ("SYN-BROKEN", "broken/t05_truncated.pdf", "application/pdf", "ADMITTED"),
]


def _run(tmp: Path, url: str, index_id: str = "smoke-idx") -> Any:
    from sarag.adapters.blobstore import LocalBlobStore
    from sarag.jobs.cli import load_pipeline
    from sarag.jobs.elt import run_elt
    from sarag.pipeline.embedding import make_embedder
    from sarag.storage.postgres import RagRepository, connect

    cfg = load_pipeline("smoke-hashing")
    logs: list[dict[str, Any]] = []
    manifest = json.loads((tmp / "raw/manifests/smoke.json").read_text("utf-8"))
    approve(url, manifest, "raw/synthetic/", index_id=index_id)  # F1-A approval authority
    with connect(url) as conn:
        result = run_elt(
            store=LocalBlobStore(tmp),
            repo=RagRepository(conn),
            manifest_key="raw/manifests/smoke.json",
            config=cfg,
            embedder=make_embedder(cfg.embedding, {}),
            index_id=index_id,
            allowlist=allowlist_for(manifest, "raw/synthetic/", index_id=index_id),
            log=lambda sev, msg, **f: logs.append({"severity": sev, "message": msg, **f}),
        )
    return result, logs


def _count(url: str, sql: str, *params: Any) -> int:
    from sarag.storage.postgres import connect

    with connect(url) as conn:
        return int(conn.execute(sql, params).fetchone()[0])


def test_migrations_apply_once_and_refuse_edited_files(db_url: str, tmp_path: Path) -> None:
    from sarag.storage.postgres import MIGRATIONS_DIR, MigrationError, connect, migrate

    names = [
        "0001_rag_foundation.sql",
        "0002_identity_revocation_replay.sql",
        "0003_sealed_content_integrity.sql",
        "0004_index_lifecycle_boundary.sql",
        "0005_seal_approval_authority.sql",
        "0006_seal_binding_verification.sql",
        "0007_exact_object_key.sql",
        "0008_seal_run_binding.sql",
        "0009_llm_spend.sql",
    ]
    assert migrate(db_url, dry_run=True) == names
    assert migrate(db_url) == names
    assert migrate(db_url) == []  # idempotent
    with connect(db_url) as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='rag'"
            )
        }
        assert {
            "documents",
            "chunks",
            "chunk_embeddings",
            "embedding_models",
            "indexes",
            "index_members",
            "ingestion_runs",
            "document_steps",
            "parsed_documents",
            "chunk_sets",
            "experiments",
        } <= tables
        assert conn.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
    edited = tmp_path / "m"
    edited.mkdir()
    shutil.copyfile(MIGRATIONS_DIR / "0001_rag_foundation.sql", edited / "0001_rag_foundation.sql")
    (edited / "0001_rag_foundation.sql").write_text("-- edited\n", "utf-8")
    with pytest.raises(MigrationError):
        migrate(db_url, edited)


def test_elt_indexes_only_admitted_documents_and_keeps_raw(db_url: str, tmp_path: Path) -> None:
    from sarag.storage.postgres import migrate

    migrate(db_url)
    _stage(tmp_path, DOCS)
    raw_before = {p: p.read_bytes() for p in (tmp_path / "raw").rglob("*") if p.is_file()}
    result, logs = _run(tmp_path, db_url)

    # The truncated PDF is a deterministic PARSE_FAILED (a QA outcome, never indexed); the others
    # are indexed and the index is sealed with exactly their member set (C1).
    assert result.status == "SUCCEEDED" and result.index_state == "SEALED"
    assert result.counts["documents:indexed"] == 3
    assert result.counts["documents:excluded"] == 1
    assert result.counts.get("documents:qa_failed", 0) == 1
    members = _count(
        db_url,
        "SELECT count(DISTINCT d.document_id) FROM rag.index_members m"
        " JOIN rag.chunk_sets s USING (chunk_set_id) JOIN rag.documents d USING (document_id)"
        " WHERE m.index_id='smoke-idx'",
    )
    assert members == 3
    assert (
        _count(db_url, "SELECT count(*) FROM rag.chunk_sets WHERE document_id='SYN-HTML-PENDING'")
        == 0
    )
    # SEC9C-04: the PENDING document is never read, parsed or recorded (admission comes first)
    pending_sha = hashlib.sha256((FIXTURES / "html/r5_vi_nfc.html").read_bytes()).hexdigest()
    assert (
        _count(
            db_url,
            "SELECT count(*) FROM rag.parsed_documents WHERE source_sha256 = %s",
            pending_sha,
        )
        == 0
    )
    assert _count(db_url, "SELECT count(*) FROM rag.documents WHERE admission <> 'ADMITTED'") == 0
    assert any(
        e.get("document_id") == "SYN-HTML-PENDING" and e.get("reason") == "DENY_ADMISSION"
        for e in logs
    )
    assert _count(db_url, "SELECT count(*) FROM rag.chunk_embeddings") == _count(
        db_url, "SELECT count(*) FROM rag.chunks"
    )
    assert (
        _count(db_url, "SELECT count(*) FROM rag.chunks WHERE jsonb_array_length(locators) = 0")
        == 0
    )
    # RAW untouched; derived artifacts exist under parsed/ and curated/
    assert {p: p.read_bytes() for p in (tmp_path / "raw").rglob("*") if p.is_file()} == raw_before
    assert list((tmp_path / "parsed").rglob("*.json")) and list(
        (tmp_path / "curated").rglob("*.jsonl")
    )
    # logs are JSON-able, have a severity, and carry no document text
    text = json.dumps(logs, ensure_ascii=False)
    assert all(entry["severity"] in {"INFO", "WARNING", "ERROR"} for entry in logs)
    assert "Erasmus" not in text and "<html" not in text.lower()


def test_elt_rerun_is_idempotent_and_retries_failures(db_url: str, tmp_path: Path) -> None:
    from sarag.storage.postgres import migrate

    migrate(db_url)
    manifest = _stage(tmp_path, DOCS)
    _run(tmp_path, db_url)
    counts = [
        _count(db_url, f"SELECT count(*) FROM rag.{t}")
        for t in ("chunks", "chunk_embeddings", "index_members")
    ]
    second, _ = _run(tmp_path, db_url)
    assert [
        _count(db_url, f"SELECT count(*) FROM rag.{t}")
        for t in ("chunks", "chunk_embeddings", "index_members")
    ] == counts
    assert second.counts.get("parse:REUSED", 0) >= 3 and second.counts.get("embed:DONE", 0) == 0
    assert second.index_state == "REUSED"  # the same approval rebuilt exactly the sealed set
    assert _count(db_url, "SELECT count(*) FROM rag.ingestion_runs") == 2

    # The corpus team fixes the broken document (new bytes, new manifest): that is a new approval,
    # which cannot be appended to the sealed index (C1) but builds a new one.
    from sarag.jobs.admission import AdmissionDenied

    fixed = FIXTURES / "pdf/t36_cross_page_note.pdf"
    broken_entry = next(d for d in manifest["documents"] if d["document_id"] == "SYN-BROKEN")
    (tmp_path / broken_entry["raw_key"]).write_bytes(
        fixed.read_bytes()
    )  # simulate a re-upload in the test store
    broken_entry["sha256"] = hashlib.sha256(fixed.read_bytes()).hexdigest()
    (tmp_path / "raw/manifests/smoke.json").write_text(json.dumps(manifest), "utf-8")
    with pytest.raises(AdmissionDenied, match="DENY_INDEX_BINDING_MISMATCH"):
        _run(tmp_path, db_url)
    third, _ = _run(tmp_path, db_url, index_id="smoke-idx-2")
    assert third.status == "SUCCEEDED" and third.counts["documents:indexed"] == 4


def test_sha_mismatch_fails_the_document_not_the_run(db_url: str, tmp_path: Path) -> None:
    from sarag.storage.postgres import migrate

    migrate(db_url)
    manifest = _stage(tmp_path, DOCS[:2])
    # the approved object drifts after approval (same key, other bytes)
    (tmp_path / manifest["documents"][0]["raw_key"]).write_bytes(b"%PDF-1.4 drifted")
    result, logs = _run(tmp_path, db_url)
    # The other document is processed, but a run with a failed document commits nothing: no
    # partial index can be served (C1/C6). The index stays BUILDING, without members.
    assert result.status == "PARTIAL" and result.index_state is None
    assert result.counts.get("documents:indexed", 0) == 0
    assert result.counts["embed:DONE"] == 1
    assert any(
        e.get("step") == "fetch"
        and e.get("status") == "FAILED"
        and e.get("reason") == "DENY_DIGEST"
        for e in logs
    )
    assert _count(db_url, "SELECT count(*) FROM rag.index_members") == 0
    assert _count(db_url, "SELECT count(*) FROM rag.indexes WHERE state = 'BUILDING'") == 1


def test_database_refuses_non_admitted_index_members(db_url: str, tmp_path: Path) -> None:
    import psycopg

    from sarag.storage.postgres import connect, migrate

    migrate(db_url)
    _stage(tmp_path, DOCS[:1])
    _run(tmp_path, db_url)
    with connect(db_url) as conn:
        conn.execute("UPDATE rag.documents SET admission='PENDING' WHERE document_id='SYN-PDF-1'")
        set_id = conn.execute(
            "SELECT chunk_set_id FROM rag.chunk_sets WHERE document_id='SYN-PDF-1'"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO rag.indexes (index_id, chunking_hash, model_key, binding, binding_sha256)"
            " SELECT 'other', chunking_hash, (SELECT model_key FROM rag.indexes LIMIT 1), '{}',"
            " repeat('0', 64) FROM rag.chunk_sets LIMIT 1"
        )
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO rag.index_members (index_id, chunk_set_id) VALUES ('other', %s)",
                (set_id,),
            )


def test_pg_search_hybrid_and_admission_filter(db_url: str, tmp_path: Path) -> None:
    from sarag.jobs.cli import load_pipeline
    from sarag.pipeline.embedding import make_embedder
    from sarag.pipeline.retrieval import Retriever
    from sarag.storage.postgres import PgIndexSearch, RagRepository, connect, migrate

    migrate(db_url)
    _stage(tmp_path, DOCS[:3])
    _run(tmp_path, db_url)
    cfg = load_pipeline("smoke-hashing")
    with connect(db_url) as conn:
        repo = RagRepository(conn)
        some = conn.execute(
            "SELECT chunk_id, text, document_id FROM rag.chunks ORDER BY chunk_id LIMIT 1"
        ).fetchone()
        query = " ".join(some[1].split()[:8])
        search = PgIndexSearch(conn, "smoke-idx")
        retriever = Retriever(
            cfg, lexical=search, dense=search, embedder=make_embedder(cfg.embedding, {})
        )
        out = retriever.retrieve(query)
        assert out.hits and any(h.chunk_id == some[0] for h in out.hits)
        assert all(repo.chunk(h.chunk_id) is not None for h in out.hits)
        dense = search.search_dense(make_embedder(cfg.embedding, {}).embed_query(query), 5)
        assert dense and all(-1.0001 <= s <= 1.0001 for _, s in dense)
        # the per-model ANN index exists
        assert (
            conn.execute(
                "SELECT count(*) FROM pg_indexes WHERE schemaname='rag' AND indexname LIKE"
                " 'chunk_embeddings_hnsw_%'"
            ).fetchone()[0]
            == 1
        )
        # a document that loses admission disappears from results at once
        conn.execute(
            "UPDATE rag.documents SET admission='REJECTED' WHERE document_id=%s", (some[2],)
        )
        fresh = PgIndexSearch(conn, "smoke-idx")
        assert all(
            repo.chunk(cid).document_id != some[2] for cid, _ in fresh.search_lexical(query, 20)
        )  # type: ignore[union-attr]
        assert all(
            repo.chunk(cid).document_id != some[2]
            for cid, _ in fresh.search_dense(  # type: ignore[union-attr]
                make_embedder(cfg.embedding, {}).embed_query(query), 20
            )
        )


def test_experiment_record_round_trip(db_url: str) -> None:
    from sarag.jobs.cli import load_pipeline
    from sarag.pipeline.experiments import ExperimentRecord
    from sarag.storage.postgres import RagRepository, connect, migrate

    migrate(db_url)
    rec = ExperimentRecord(
        pipeline=load_pipeline("smoke-hashing"),
        golden_ref="gold-rc1@sha256:none",
        notes="schema smoke only",
    )
    with connect(db_url) as conn:
        RagRepository(conn).save_experiment(rec)
        row = conn.execute("SELECT pipeline_config_hash, status FROM rag.experiments").fetchone()
    assert row == (rec.pipeline.config_hash, "PLANNED")
    assert rec.versions()["embedding_model_key"] == rec.pipeline.embedding.model_key


def test_raw_can_live_in_a_separate_read_only_store(db_url: str, tmp_path: Path) -> None:
    from sarag.adapters.blobstore import LocalBlobStore
    from sarag.jobs.cli import load_pipeline
    from sarag.jobs.elt import run_elt
    from sarag.pipeline.embedding import make_embedder
    from sarag.storage.postgres import RagRepository, connect, migrate

    migrate(db_url)
    raw_dir, artifacts = tmp_path / "raw-bucket", tmp_path / "artifact-bucket"
    manifest = _stage(raw_dir, DOCS[:2])
    cfg = load_pipeline("smoke-hashing")
    approve(db_url, manifest, "raw/synthetic/", index_id="two-stores")
    with connect(db_url) as conn:
        result = run_elt(
            store=LocalBlobStore(artifacts),
            raw_store=LocalBlobStore(raw_dir),
            repo=RagRepository(conn),
            manifest_key="raw/manifests/smoke.json",
            config=cfg,
            embedder=make_embedder(cfg.embedding, {}),
            index_id="two-stores",
            allowlist=allowlist_for(manifest, "raw/synthetic/", index_id="two-stores"),
            log=lambda *a, **k: None,
        )
    assert result.status == "SUCCEEDED" and result.counts["documents:indexed"] == 2
    assert not (artifacts / "raw").exists()
    assert (artifacts / "parsed").is_dir() and (artifacts / "curated").is_dir()
    assert sorted(p.name for p in (raw_dir / "raw").rglob("*") if p.is_file()) == sorted(
        ["smoke.json", "t06_table_ok.pdf", "r3_prose_control.pdf"]
    )


def test_revoked_document_never_reaches_context_prompt_or_citation(
    db_url: str, tmp_path: Path
) -> None:
    """SEC9C-07: a source revoked while the API runs (BM25 cache already built) disappears from
    the next answer, from the model prompt and from citations, without a restart or rebuild."""
    from sarag.app.generation import GroundedGenerator
    from sarag.app.pg_rag import PgRag
    from sarag.domain.answer.llm import ExtractiveTestLLM
    from sarag.jobs.cli import load_pipeline
    from sarag.storage.postgres import connect, migrate

    migrate(db_url)
    _stage(tmp_path, DOCS[:3])
    _run(tmp_path, db_url)
    cfg = load_pipeline("smoke-hashing")
    with connect(db_url) as conn:
        chunk_id, text = conn.execute(
            "SELECT chunk_id, text FROM rag.chunks WHERE document_id = 'SYN-HTML-1'"
            " ORDER BY ordinal LIMIT 1"
        ).fetchone()
    query = " ".join(text.split()[:10])
    rag = PgRag(db_url, "smoke-idx", cfg)
    before = rag.ask(query, uuid.uuid4())
    assert "SYN-HTML-1" in {c["anchor"]["source_variant_id"] for c in before["citations"]}

    with connect(db_url) as conn:
        conn.execute(
            "UPDATE rag.documents SET admission = 'REJECTED' WHERE document_id = 'SYN-HTML-1'"
        )
    after = rag.ask(query, uuid.uuid4())
    assert "SYN-HTML-1" not in {c["anchor"]["source_variant_id"] for c in after["citations"]}
    llm = ExtractiveTestLLM()
    out = rag.answer(query, [], GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert all(text not in call.prompt for call in llm.calls)
    assert "SYN-HTML-1" not in {c["anchor"]["source_variant_id"] for c in out["citations"]}
    search = rag._search
    assert search is not None
    # C4: the admission change bumped the policy generation, so the BM25 cache was rebuilt
    # without the chunk; the membership re-check would drop it anyway.
    assert chunk_id not in {cid for cid, _ in search.search_lexical(query, 50)}
    assert search.chunk(chunk_id) is None


def test_index_must_match_the_pipeline_and_be_approved_for_serving(
    db_url: str, tmp_path: Path
) -> None:
    """SEC9C-06: a different chunking/model build is refused; the identity of a sealed index
    cannot be edited afterwards (C1; serving of non-synthetic corpora: test_phase9c_remediation)."""
    import psycopg

    from sarag.app.pg_rag import IndexBindingError, PgRag
    from sarag.jobs.cli import load_pipeline
    from sarag.storage.postgres import connect, migrate

    migrate(db_url)
    _stage(tmp_path, DOCS[:2])
    _run(tmp_path, db_url)
    cfg = load_pipeline("smoke-hashing")
    other = cfg.model_copy(update={"chunking": cfg.chunking.model_copy(update={"size_chars": 500})})
    with pytest.raises(IndexBindingError, match="INDEX_BUILD_MISMATCH"):
        PgRag(db_url, "smoke-idx", other).ask("x", uuid.uuid4())
    with connect(db_url) as conn:
        for sql in (
            "UPDATE rag.indexes SET corpus_label = 'hust-strict' WHERE index_id = 'smoke-idx'",
            "UPDATE rag.indexes SET binding = '{}' WHERE index_id = 'smoke-idx'",
            "UPDATE rag.indexes SET state = 'BUILDING' WHERE index_id = 'smoke-idx'",
            "DELETE FROM rag.index_members WHERE index_id = 'smoke-idx'",
            "DELETE FROM rag.indexes WHERE index_id = 'smoke-idx'",
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute(sql)
    # synthetic by bytes: served without a publication decision
    assert PgRag(db_url, "smoke-idx", cfg).ask("x", uuid.uuid4())["action"] in {
        "ANSWER",
        "ABSTAIN",
    }


def test_no_model_call_once_the_caller_gave_up(db_url: str, tmp_path: Path) -> None:
    """D1/D2-06: retrieval runs; the provider is called only with enough of the caller's time
    left, and for at most that long."""
    from sarag.app.generation import GenerationError, GroundedGenerator
    from sarag.app.pg_rag import PgRag
    from sarag.domain.answer.llm import ExtractiveTestLLM
    from sarag.jobs.cli import load_pipeline
    from sarag.storage.postgres import connect, migrate

    migrate(db_url)
    _stage(tmp_path, DOCS[:3])
    _run(tmp_path, db_url)
    with connect(db_url) as conn:
        (text,) = conn.execute(
            "SELECT text FROM rag.chunks WHERE document_id = 'SYN-HTML-1' ORDER BY ordinal LIMIT 1"
        ).fetchone()
    query = " ".join(text.split()[:10])
    rag = PgRag(db_url, "smoke-idx", load_pipeline("smoke-hashing"))
    llm = ExtractiveTestLLM()
    with pytest.raises(GenerationError) as exc:
        rag.answer(
            query, [], GroundedGenerator(llm), 20_000, uuid.uuid4(), not_after=time.time() - 1
        )
    assert exc.value.code == "DEADLINE_TOO_SHORT" and llm.calls == []
    # D2-06: 10 s before expiry the caller waits ~2 s more (8 s margin): still no call
    with pytest.raises(GenerationError) as exc:
        rag.answer(
            query, [], GroundedGenerator(llm), 20_000, uuid.uuid4(), not_after=time.time() + 10
        )
    assert exc.value.code == "DEADLINE_TOO_SHORT" and llm.calls == []
    # 20 s before expiry the caller waits ~12 s more: one call, bounded by that time
    out = rag.answer(
        query, [], GroundedGenerator(llm), 20_000, uuid.uuid4(), not_after=time.time() + 20
    )
    assert len(llm.calls) == 1 and out["action"] in ("ANSWER", "ABSTAIN")
    assert 10.0 < llm.calls[0].timeout_s <= 12.0
    rag.answer(query, [], GroundedGenerator(llm), 20_000, uuid.uuid4(), not_after=time.time() + 60)
    assert llm.calls[1].timeout_s == 20.0  # the configured generation timeout still caps it
