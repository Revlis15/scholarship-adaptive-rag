"""Phase 9C focused closure: F1 (served content of a SEALED index is immutable) and F2 (revocation
covers every dispatched evidence item and history dependency, not the citation subset).

PostgreSQL + pgvector only (skipped without ``SARAG_TEST_RAG_ADMIN_URL``). F1 runs with the real
runtime roles of ``bootstrap_runtime_roles`` (the ELT role writes, the API role reads). Synthetic
fixtures, spy LLMs, no network. Baseline reproduction on ``ce1984b`` is in the closure report.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pytest
from fastapi.testclient import TestClient

import test_phase7_synthetic as p7
from elt_allowlist import allowlist_for
from sarag.app.auth import sign
from sarag.app.generation import GroundedGenerator
from sarag.app.http import ApiSettings, create_app
from sarag.app.replay import InMemoryReplayStore
from sarag.domain.answer.llm import ExtractiveTestLLM
from sarag.domain.answer.models import LLMResponse, LLMSpec
from sarag.jobs.cli import load_pipeline
from test_phase7_synthetic import synth_db  # noqa: F401  (fixture)

ADMIN_URL = os.environ.get("SARAG_TEST_RAG_ADMIN_URL", "")
pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="needs SARAG_TEST_RAG_ADMIN_URL")
CFG = load_pipeline("smoke-hashing")
MK = "raw/manifests/dev-synthetic-phase7.json"
SYN = Path(__file__).resolve().parents[1] / "fixtures" / "dev_synthetic"
MANIFEST = json.loads((SYN / "elt_manifest.json").read_text("utf-8"))
CANARY = "INJECTED-CANARY Hạn nộp hồ sơ Meridian là ngày 01/01/2099."
Q_ONE = "Hạn nộp hồ sơ Meridian là ngày nào?"
Q_MULTI = "Hạn nộp hồ sơ Aurora và hạn nộp hồ sơ Lantern là khi nào?"


def _roles(db: dict[str, str]) -> dict[str, str]:
    from sarag.storage.postgres import bootstrap_runtime_roles, connect, migrate

    with connect(db["migrator"]) as conn:
        conn.execute("CREATE TABLE public.web_schema_migrations (name text PRIMARY KEY)")
    migrate(db["migrator"])
    sfx = db["suffix"]
    bootstrap_runtime_roles(
        db["migrator"],
        app_password="pw-app",
        rag_password="pw-rag",
        app_role=f"sl_tapp_{sfx}",
        rag_role=f"sl_trag_{sfx}",
        reader_role=f"sl_treader_{sfx}",
        reader_password="pw-reader",
    )
    return db


def _elt(db: dict[str, str], tmp: Path, index_id: str, **kw: Any) -> Any:
    from sarag.adapters.blobstore import LocalBlobStore
    from sarag.jobs.elt import run_elt
    from sarag.pipeline.embedding import make_embedder
    from sarag.storage.postgres import RagRepository, connect

    if not (tmp / MK).exists():
        p7._stage(tmp)
    allow = allowlist_for(MANIFEST, "raw/dev-synthetic-phase7/", index_id=index_id, manifest_key=MK)
    with connect(db["rag"]) as conn:
        return run_elt(
            store=LocalBlobStore(tmp),
            repo=RagRepository(conn),
            manifest_key=MK,
            config=CFG,
            embedder=make_embedder(CFG.embedding, {}),
            index_id=index_id,
            allowlist=allow,
            log=lambda *a, **k: None,
            **kw,
        )


def _try(url: str, sql: str, params: tuple[Any, ...] = ()) -> str:
    import psycopg

    try:
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(sql, params)
        return "allowed"
    except psycopg.Error as error:
        return error.sqlstate or "error"


# ==== F1 ==========================================================================================
def test_sealed_content_is_immutable_for_the_real_elt_role(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    from sarag.app.pg_rag import PgRag
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix").index_state == "SEALED"
    warm = PgRag(db["reader"], "ix", CFG)
    before = warm.ask(Q_ONE, uuid.uuid4())
    cited = before["citations"][0]["anchor"]["chunk_id"]
    with connect(db["admin"]) as conn:
        doc, cs, model = conn.execute(
            "SELECT c.document_id, c.chunk_set_id, e.model_key FROM rag.chunks c"
            " JOIN rag.chunk_embeddings e USING (chunk_id) WHERE c.chunk_id = %s",
            (cited,),
        ).fetchone()
    loc = '[{"kind":"html","element_path":"/x","capture_ref":"x"}]'
    mutations = {
        "chunk text": ("UPDATE rag.chunks SET text = %s WHERE chunk_id = %s", (CANARY, cited)),
        "chunk locators": ("UPDATE rag.chunks SET locators = %s WHERE chunk_id = %s", (loc, cited)),
        "chunk source locators": (
            "UPDATE rag.chunks SET source_locators = %s WHERE chunk_id = %s",
            (loc, cited),
        ),
        "chunk document": ("UPDATE rag.chunks SET document_id = 'X' WHERE chunk_id = %s", (cited,)),
        "chunk set": (
            "UPDATE rag.chunk_sets SET chunk_count = chunk_count + 1 WHERE chunk_set_id = %s",
            (cs,),
        ),
        "chunk set edition": (
            "UPDATE rag.chunk_sets SET edition = 'other' WHERE chunk_set_id = %s",
            (cs,),
        ),
        "new chunk": (
            "INSERT INTO rag.chunks (chunk_id, chunk_set_id, document_id, ordinal, text,"
            " text_sha256, locators) SELECT 'injected-' || chunk_id, chunk_set_id, document_id,"
            " 999, %s, text_sha256, locators FROM rag.chunks WHERE chunk_id = %s",
            (CANARY, cited),
        ),
        "embedding update": (
            "UPDATE rag.chunk_embeddings SET embedding = embedding WHERE chunk_id = %s",
            (cited,),
        ),
        "embedding delete": ("DELETE FROM rag.chunk_embeddings WHERE chunk_id = %s", (cited,)),
        "chunk delete": ("DELETE FROM rag.chunks WHERE chunk_id = %s", (cited,)),
        "chunk set delete": ("DELETE FROM rag.chunk_sets WHERE chunk_set_id = %s", (cs,)),
        "document title": (
            "UPDATE rag.documents SET title = 'INJECTED' WHERE document_id = %s",
            (doc,),
        ),
        "document url": (
            "UPDATE rag.documents SET source_url = 'https://evil.example' WHERE document_id = %s",
            (doc,),
        ),
        "document digest": (
            "UPDATE rag.documents SET source_sha256 = repeat('0', 64) WHERE document_id = %s",
            (doc,),
        ),
        "model": ("UPDATE rag.embedding_models SET dimension = 8 WHERE model_key = %s", (model,)),
        "member delete": ("DELETE FROM rag.index_members WHERE index_id = 'ix'", ()),
        "truncate chunks": ("TRUNCATE rag.chunks CASCADE", ()),
        "truncate embeddings": ("TRUNCATE rag.chunk_embeddings", ()),
        "disable user triggers": ("ALTER TABLE rag.chunk_embeddings DISABLE TRIGGER USER", ()),
        "disable chunk triggers": ("ALTER TABLE rag.chunks DISABLE TRIGGER USER", ()),
        "create object in rag": ("CREATE TABLE rag.x (id int)", ()),
    }
    outcome = {name: _try(db["rag"], sql, params) for name, (sql, params) in mutations.items()}
    assert all(v != "allowed" for v in outcome.values()), outcome
    # what stays possible: admission is policy (revoke and restore), and quarantine
    assert (
        _try(
            db["rag"], "UPDATE rag.documents SET admission='REJECTED' WHERE document_id=%s", (doc,)
        )
        == "allowed"
    )
    assert (
        _try(
            db["rag"], "UPDATE rag.documents SET admission='ADMITTED' WHERE document_id=%s", (doc,)
        )
        == "allowed"
    )
    # the API role reads only
    assert _try(db["reader"], "UPDATE rag.documents SET admission='REJECTED'") != "allowed"
    after_warm = warm.ask(Q_ONE, uuid.uuid4())
    after_cold = PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())
    for out in (after_warm, after_cold):
        text = json.dumps(out, ensure_ascii=False)
        assert CANARY not in text and "INJECTED" not in text
        assert [c["anchor"]["chunk_id"] for c in out["citations"]] == [cited]
    # F1-A: no direct lifecycle write; quarantine of a BUILDING index goes through its function
    assert (
        _try(db["rag"], "UPDATE rag.indexes SET state='QUARANTINED' WHERE index_id='ix'") == "42501"
    )
    assert _try(db["rag"], "SELECT rag.quarantine_index('ix')") == "allowed"  # SEALED: no-op
    with connect(db["admin"]) as conn:
        assert conn.execute("SELECT state FROM rag.indexes WHERE index_id='ix'").fetchone() == (
            "SEALED",
        )


def test_shared_chunk_sets_and_other_models(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A chunk set held by two indexes stays frozen; another model's embeddings may still be
    added to it (an index for that model), never the held model's."""
    from sarag.pipeline.config import EmbeddingConfig
    from sarag.storage.postgres import RagRepository, connect

    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix-a").index_state == "SEALED"
    assert _elt(db, tmp_path, "ix-b").index_state == "SEALED"
    with connect(db["admin"]) as conn:
        shared = conn.execute(
            "SELECT chunk_set_id FROM rag.index_members GROUP BY chunk_set_id"
            " HAVING count(*) = 2 LIMIT 1"
        ).fetchone()[0]
        chunk = conn.execute(
            "SELECT chunk_id FROM rag.chunks WHERE chunk_set_id = %s LIMIT 1", (shared,)
        ).fetchone()[0]
    assert (
        _try(db["rag"], "UPDATE rag.chunks SET text='x' WHERE chunk_id=%s", (chunk,)) != "allowed"
    )
    other = EmbeddingConfig(provider="hashing_test", model_id="hashing-other", dimension=16)
    with connect(db["rag"]) as conn:
        key = RagRepository(conn).register_model(other)
    vec = "[" + ",".join(["0.1"] * 16) + "]"
    assert (
        _try(
            db["rag"],
            "INSERT INTO rag.chunk_embeddings (chunk_id, model_key, embedding)"
            " VALUES (%s, %s, %s::vector)",
            (chunk, key, vec),
        )
        == "allowed"
    )
    assert (
        _try(
            db["rag"],
            "INSERT INTO rag.chunk_embeddings (chunk_id, model_key, embedding)"
            " SELECT 'injected', model_key, embedding FROM rag.chunk_embeddings LIMIT 1",
        )
        != "allowed"
    )


def _building(db: dict[str, str], tmp: Path, index_id: str) -> list[str]:
    """An index left BUILDING with its chunk sets materialised (the approval expired at the commit
    decision), so a seal can be driven by hand. Returns the chunk set IDs."""
    from sarag.jobs.admission import ApprovalPolicy

    if not (tmp / MK).exists():
        p7._stage(tmp)
    allow = allowlist_for(MANIFEST, "raw/dev-synthetic-phase7/", index_id=index_id, manifest_key=MK)
    calls = {"n": 0}
    real = ApprovalPolicy(allow)

    class ExpireAtCommit(ApprovalPolicy):
        def assert_active(self) -> None:
            calls["n"] += 1
            if calls["n"] > 1 + len(MANIFEST["documents"]):  # start + one per document
                from sarag.jobs.admission import AdmissionDenied

                raise AdmissionDenied("DENY_EXPIRED")
            real.assert_active()

    result = _elt(db, tmp, index_id, policy=ExpireAtCommit(allow))
    assert result.stopped == "DENY_EXPIRED" and result.index_state is None
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        return [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT s.chunk_set_id FROM rag.chunk_sets s"
                " JOIN rag.documents d USING (document_id) WHERE d.admission = 'ADMITTED'"
            ).fetchall()
        ]


def _seal(db: dict[str, str], index_id: str, sets: list[str], hook: Callable[[], None]) -> Any:
    from sarag.storage.postgres import RagRepository, connect

    with connect(db["rag"]) as conn:
        repo = RagRepository(conn)
        binding = conn.execute(
            "SELECT binding_sha256 FROM rag.indexes WHERE index_id = %s", (index_id,)
        ).fetchone()[0]
        run = conn.execute(
            "SELECT run_id FROM rag.ingestion_runs WHERE index_id = %s"
            " ORDER BY started_at DESC LIMIT 1",
            (index_id,),
        ).fetchone()[0]
        return repo.commit_index(index_id, binding, sets, run, hook)


@pytest.mark.parametrize("order", ["writer-first", "seal-first"])
def test_writer_and_seal_are_serialised(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
    order: str,
) -> None:
    """A concurrent content writer (a new chunk in a member set) and the seal: the writer either
    commits first and the seal's content check refuses the changed set, or it waits for the seal
    and is refused because the set is held. Either way the sealed content is what was checked."""
    import psycopg

    db = _roles(synth_db)
    sets = _building(db, tmp_path, "ix")
    target = sets[0]
    insert = (
        "INSERT INTO rag.chunks (chunk_id, chunk_set_id, document_id, ordinal, text, text_sha256,"
        " locators) SELECT 'race-' || chunk_id, chunk_set_id, document_id, 998, text, text_sha256,"
        " locators FROM rag.chunks WHERE chunk_set_id = %s ORDER BY ordinal LIMIT 1"
    )
    errors: dict[str, str] = {}
    if order == "writer-first":
        writer = psycopg.connect(db["rag"])  # a transaction left open while the seal starts
        writer.execute(insert, (target,))

        def seal() -> None:
            try:
                errors["seal"] = str(_seal(db, "ix", sets, lambda: None))
            except Exception as error:
                errors["seal"] = type(error).__name__ + ":" + str(error)[:120]

        t = threading.Thread(target=seal)
        t.start()
        time.sleep(1.0)
        assert t.is_alive(), "the seal must wait for the writer's lock"
        writer.commit()
        writer.close()
        t.join(30)
        assert "cannot be sealed" in errors["seal"] and "chunk count" in errors["seal"]
        assert _try(db["admin"], "SELECT 1") == "allowed"
        from sarag.storage.postgres import connect

        with connect(db["admin"]) as conn:
            assert conn.execute("SELECT state FROM rag.indexes WHERE index_id='ix'").fetchone() == (
                "BUILDING",
            )
    else:
        holding, release = threading.Event(), threading.Event()

        def hold() -> None:
            holding.set()
            release.wait(30)

        def seal() -> None:
            errors["seal"] = str(_seal(db, "ix", sets, hold))

        def write() -> None:
            errors["writer"] = _try(db["rag"], insert, (target,))
            errors["member"] = _try(
                db["rag"],
                "INSERT INTO rag.index_members (index_id, chunk_set_id) VALUES ('ix', %s)",
                (sets[-1],),
            )

        t1 = threading.Thread(target=seal)
        t1.start()
        assert holding.wait(30)
        t2 = threading.Thread(target=write)
        t2.start()
        time.sleep(1.0)
        assert t2.is_alive(), "the writer must wait for the seal's lock"
        release.set()
        t1.join(30)
        t2.join(30)
        assert errors["seal"] == "SEALED"
        assert errors["writer"] == "23514" and errors["member"] == "42501"
        from sarag.app.pg_rag import PgRag

        assert PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())["action"] == "ANSWER"


def test_the_lifecycle_is_written_only_through_its_functions(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """F1-A: the ELT role cannot create, seal, re-state or fill an index by direct SQL (INSERT,
    UPDATE, upsert, DELETE, members); a new row cannot be born SEALED, even for the owner; the API
    role cannot call the lifecycle functions."""
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    sets = _building(db, tmp_path, "ix")
    copy = (
        "SELECT 'other', chunking_hash, model_key, binding, binding_sha256 FROM rag.indexes"
        " WHERE index_id = 'ix'"
    )
    direct = {
        "insert": "INSERT INTO rag.indexes (index_id, chunking_hash, model_key, binding,"
        " binding_sha256) " + copy,
        "insert born sealed": "INSERT INTO rag.indexes (index_id, chunking_hash, model_key,"
        " binding, binding_sha256, state) SELECT 'other', chunking_hash, model_key, binding,"
        " binding_sha256, 'SEALED' FROM rag.indexes WHERE index_id = 'ix'",
        "upsert": "INSERT INTO rag.indexes (index_id, chunking_hash, model_key, binding,"
        " binding_sha256) SELECT index_id, chunking_hash, model_key, binding, binding_sha256"
        " FROM rag.indexes WHERE index_id = 'ix' ON CONFLICT (index_id) DO UPDATE SET"
        " state = 'SEALED', member_digest = rag.member_digest('ix')",
        "seal by update": "UPDATE rag.indexes SET state = 'SEALED',"
        " member_digest = rag.member_digest('ix') WHERE index_id = 'ix'",
        "delete": "DELETE FROM rag.indexes WHERE index_id = 'ix'",
        "truncate": "TRUNCATE rag.indexes CASCADE",
        "member": "INSERT INTO rag.index_members (index_id, chunk_set_id)"
        f" VALUES ('ix', '{sets[0]}')",
    }
    assert {k: _try(db["rag"], v) for k, v in direct.items()} == dict.fromkeys(direct, "42501")
    seal = (
        "SELECT rag.seal_index('ix', (SELECT binding_sha256 FROM rag.indexes WHERE index_id='ix'),"
        " %s, NULL)"
    )
    assert _try(db["reader"], seal, (sets,)) == "42501"
    assert _try(db["reader"], "SELECT rag.quarantine_index('ix')") == "42501"
    # the owner too: never born SEALED, never sealed outside READ COMMITTED
    assert _try(db["admin"], direct["insert born sealed"]) == "23514"
    import psycopg

    with psycopg.connect(db["migrator"]) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        with pytest.raises(psycopg.errors.CheckViolation, match="READ COMMITTED"):
            conn.execute(seal, (sets,))
    with connect(db["admin"]) as conn:
        row = conn.execute(
            "SELECT state, member_digest, content_digest FROM rag.indexes WHERE index_id='ix'"
        ).fetchone()
        assert row == ("BUILDING", None, None)
        assert conn.execute("SELECT count(*) FROM rag.indexes").fetchone() == (1,)
    # the controlled path still seals, with the same checks
    assert _try(db["rag"], seal, (sets,)) == "allowed"
    from sarag.app.pg_rag import PgRag

    assert PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())["action"] == "ANSWER"


def test_a_direct_seal_call_waits_for_a_writer_and_checks_what_committed(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """F1-A: the ELT role calls rag.seal_index by direct SQL (no repository, no job-side check)
    while a writer adds a chunk to a member set: the seal waits for the writer, then refuses the
    changed set. Revoked approval or another binding are refused by the database as well."""
    import psycopg

    db = _roles(synth_db)
    sets = _building(db, tmp_path, "ix")
    seal = (
        "SELECT rag.seal_index('ix', (SELECT binding_sha256 FROM rag.indexes WHERE index_id='ix'),"
        " %s, NULL)"
    )
    assert _try(db["rag"], "SELECT rag.seal_index('ix', repeat('0', 64), %s, NULL)", (sets,)) == (
        "SL409"
    )
    writer = psycopg.connect(db["rag"])
    writer.execute(
        "INSERT INTO rag.chunks (chunk_id, chunk_set_id, document_id, ordinal, text, text_sha256,"
        " locators) SELECT 'race-' || chunk_id, chunk_set_id, document_id, 998, text, text_sha256,"
        " locators FROM rag.chunks WHERE chunk_set_id = %s ORDER BY ordinal LIMIT 1",
        (sets[0],),
    )
    out: dict[str, str] = {}
    t = threading.Thread(target=lambda: out.update(seal=_try(db["rag"], seal, (sets,))))
    t.start()
    time.sleep(1.0)
    assert t.is_alive(), "the direct seal must wait for the writer's lock"
    writer.commit()
    writer.close()
    t.join(30)
    assert out["seal"] == "23514"
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        assert conn.execute("SELECT state FROM rag.indexes WHERE index_id='ix'").fetchone() == (
            "BUILDING",
        )
        conn.execute(
            "INSERT INTO rag.approval_revocations (kind, value) VALUES ('EPOCH_FLOOR', '99')"
        )
    assert _try(db["rag"], seal, (sets,)) == "SL403"


def test_concurrent_seals_of_one_index_seal_once(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Two repository seals at once: one SEALED, the other waits and sees it (REUSED)."""
    db = _roles(synth_db)
    sets = _building(db, tmp_path, "ix")
    holding, release = threading.Event(), threading.Event()
    results: list[str] = []

    def hold() -> None:
        holding.set()
        release.wait(30)

    t1 = threading.Thread(target=lambda: results.append(_seal(db, "ix", sets, hold)))
    t1.start()
    assert holding.wait(30)
    t2 = threading.Thread(target=lambda: results.append(_seal(db, "ix", sets, lambda: None)))
    t2.start()
    time.sleep(1.0)
    assert t2.is_alive()
    release.set()
    t1.join(30)
    t2.join(30)
    assert sorted(results) == ["REUSED", "SEALED"]


def test_cold_reader_refuses_changed_or_unproven_content(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Defence in depth: content changed behind the triggers (a superuser bypass) or an index
    sealed without a content digest (before migration 0003) is not served by a new reader."""
    from sarag.app.pg_rag import IndexBindingError, PgRag
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix").index_state == "SEALED"
    assert _elt(db, tmp_path, "iy").index_state == "SEALED"
    with connect(db["admin"]) as conn:  # superuser: triggers bypassed on purpose
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "UPDATE rag.chunks SET text = %s WHERE chunk_id = (SELECT c.chunk_id FROM rag.chunks c"
            " JOIN rag.index_members m USING (chunk_set_id) WHERE m.index_id='ix' LIMIT 1)",
            (CANARY,),
        )
        conn.execute("UPDATE rag.indexes SET content_digest = NULL WHERE index_id = 'iy'")
    with pytest.raises(IndexBindingError, match="INDEX_CONTENT_CHANGED"):
        PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())
    with pytest.raises(IndexBindingError, match="INDEX_INTEGRITY_UNPROVEN"):
        PgRag(db["reader"], "iy", CFG).ask(Q_ONE, uuid.uuid4())


def test_the_elt_role_owns_no_rag_table(
    synth_db: dict[str, str],  # noqa: F811
) -> None:
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    with connect(db["admin"]) as conn:
        owners = conn.execute(
            "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname = 'rag'"
        ).fetchall()
        create = conn.execute(
            "SELECT has_schema_privilege(%s, 'rag', 'CREATE')", (f"sl_trag_{db['suffix']}",)
        ).fetchone()[0]
    assert owners == [("sl_migrator",)] and create is False


# ==== F2 ==========================================================================================
class _Capture:
    pack_docs: list[str]


def _capturing_rag(url: str, index: str) -> Any:
    from sarag.app.pg_rag import PgRag

    class Capture(PgRag):
        pack_docs: ClassVar[list[str]] = []

        def _retrieve(self, query: str) -> Any:
            out = super()._retrieve(query)
            self.pack_docs = [e.document_id for e in out[1].evidence]
            return out

    return Capture(url, index, CFG)


class ScriptedLLM:
    """Cites E1 only; runs ``during`` while it 'generates' (the provider holds the evidence)."""

    spec = LLMSpec(provider="spy", model_id="spy", model_version="1", backend="TEST_DOUBLE")

    def __init__(self, during: Callable[[Any], None] = lambda r: None) -> None:
        self.calls: list[Any] = []
        self.during = during

    def generate(self, request: Any) -> LLMResponse:
        self.calls.append(request)
        self.during(request)
        body = {"answer": "Theo nguồn [E1].", "citations": ["E1"], "insufficient": False}
        return LLMResponse(text=json.dumps(body), model_id="spy")


def _admission(url: str, docs: list[str] | set[str], value: str) -> None:
    from sarag.storage.postgres import connect

    with connect(url) as conn:
        conn.execute(
            "UPDATE rag.documents SET admission = %s WHERE document_id = ANY(%s)",
            (value, list(docs)),
        )


@pytest.fixture
def served(synth_db: dict[str, str], tmp_path: Path) -> dict[str, str]:  # noqa: F811
    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix").index_state == "SEALED"
    return db


def test_an_uncited_dispatched_source_revoked_during_generation_suppresses_everything(
    served: dict[str, str],
) -> None:
    """The required case: the model receives A and B, cites only A; B is revoked while the model
    works. The whole answer and all citations are withheld; usage is still reported."""
    rag = _capturing_rag(served["reader"], "ix")
    revoked: list[str] = []

    def revoke_uncited(_: Any) -> None:
        first = rag.pack_docs[0]
        others = sorted({d for d in rag.pack_docs if d != first})
        assert others, "the pack must hold more than one source"
        revoked.extend(others)
        _admission(served["admin"], others, "REJECTED")

    llm = ScriptedLLM(revoke_uncited)
    out = rag.answer(Q_MULTI, [], GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert len(llm.calls) == 1
    assert out["action"] == "ABSTAIN" and out["reason_code"] == "SOURCE_REVOKED"
    assert out["answer"] is None and out["citations"] == []
    assert out["usage"]["input_tokens"] > 0  # the BFF still settles what was spent
    assert set(revoked) <= set(out["provenance"]["documents"])  # B was recorded as dispatched
    assert out["provenance"]["index_id"] == "ix"


def test_an_unrelated_revocation_leaves_the_answer(served: dict[str, str]) -> None:
    rag = _capturing_rag(served["reader"], "ix")
    outside = "SYN-DOC-REGULATION"

    def revoke_outside(_: Any) -> None:
        assert outside not in rag.pack_docs
        _admission(served["admin"], [outside], "REJECTED")

    out = rag.answer(
        Q_ONE, [], GroundedGenerator(ScriptedLLM(revoke_outside)), 20_000, uuid.uuid4()
    )
    assert out["action"] == "ANSWER" and out["citations"]
    assert out["provenance"]["documents"] == sorted(set(rag.pack_docs))


def _turn(
    rag: Any, content: str, sources: list[str] | tuple[str, ...], index: str | None = None
) -> dict[str, Any]:
    """A stored account answer as the BFF sends it: complete dependency set + index reference."""
    return {
        "role": "assistant",
        "content": content,
        "sources": tuple(sources),
        "index": index or rag.index_ref,
    }


ADMITTED = [
    "SYN-DOC-AURORA-CALL",
    "SYN-DOC-BOREAL-PARTNER",
    "SYN-DOC-LANTERN-CALL",
    "SYN-DOC-MERIDIAN-GUIDE",
    "SYN-DOC-REGULATION",
]


def test_history_turns_need_bound_admitted_provenance(served: dict[str, str]) -> None:
    """Case 6: valid history is used; legacy (no provenance), guest (browser copy), another index
    and revoked dependencies are left out with the question they answered; [] (no index evidence,
    a direct-provider answer) is used. A dependency revoked during the call withholds the answer."""
    rag = _capturing_rag(served["reader"], "ix")
    rag.warm()
    dep = "SYN-DOC-LANTERN-CALL"
    history = [
        {"role": "user", "content": "Q-VALID"},
        _turn(rag, "HISTORY-DEP-CANARY", [dep]),
        {"role": "user", "content": "Q-LEGACY"},
        {"role": "assistant", "content": "LEGACY-OR-GUEST-CANARY"},
        {"role": "user", "content": "Q-OTHER-INDEX"},
        _turn(rag, "OTHER-INDEX-CANARY", [dep], index="ix-old@" + "0" * 64),
        {"role": "user", "content": "Q-REVOKED"},
        _turn(rag, "REVOKED-CANARY", ["SYN-DOC-LANTERN-OLD"]),
        {"role": "user", "content": "Q-DIRECT"},
        {"role": "assistant", "content": "NO-EVIDENCE-CANARY", "sources": ()},
    ]

    def revoke_dep(_: Any) -> None:
        _admission(served["admin"], [dep], "REJECTED")

    llm = ScriptedLLM(revoke_dep)
    out = rag.answer(Q_ONE, history, GroundedGenerator(llm), 20_000, uuid.uuid4())
    prompt = llm.calls[0].prompt
    for kept in ("Q-VALID", "HISTORY-DEP-CANARY", "Q-DIRECT", "NO-EVIDENCE-CANARY"):
        assert kept in prompt, kept
    for gone in (
        "LEGACY-OR-GUEST-CANARY",
        "Q-LEGACY",
        "OTHER-INDEX-CANARY",
        "Q-OTHER-INDEX",
        "REVOKED-CANARY",
        "Q-REVOKED",
    ):
        assert gone not in prompt, gone
    assert out["diagnostics"]["history_left_out"] == 6
    assert dep in out["provenance"]["documents"]
    assert out["provenance"]["index_ref"] == rag.index_ref
    assert out["action"] == "ABSTAIN" and out["reason_code"] == "SOURCE_REVOKED"  # case 5
    assert out["usage"]["input_tokens"] > 0
    # revoked before the call: the turn is left out and the answer stands
    llm2 = ScriptedLLM()
    out2 = rag.answer(Q_ONE, history, GroundedGenerator(llm2), 20_000, uuid.uuid4())
    assert "HISTORY-DEP-CANARY" not in llm2.calls[0].prompt and out2["action"] == "ANSWER"
    assert dep not in out2["provenance"]["documents"]


def test_a_history_dependency_revoked_before_the_dispatch_decision_never_reaches_the_model(
    served: dict[str, str],
) -> None:
    """Case 4: the BFF read the thread (history read) and the API retrieved the evidence; the
    dependency is revoked just before the dispatch decision statement. That one statement decides
    for evidence and history together, so the turn is left out before the model call."""
    from sarag.app.pg_rag import PgRag

    dep = "SYN-DOC-LANTERN-CALL"
    seen: list[tuple[list[str], list[str]]] = []

    class Barrier(PgRag):
        def _authorize(self, chunks: Any, docs: Any) -> Any:
            seen.append((list(chunks), list(docs)))
            if len(seen) == 1:  # the dispatch decision: revoke right before it runs
                _admission(served["admin"], [dep], "REJECTED")
            return super()._authorize(chunks, docs)

    rag = Barrier(served["reader"], "ix", CFG)
    rag.warm()
    llm = ScriptedLLM()
    history = [{"role": "user", "content": "Q-OLD"}, _turn(rag, "HISTORY-DEP-CANARY", [dep])]
    out = rag.answer(Q_ONE, history, GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert seen[0][0] and seen[0][1] == [dep], "evidence and history in one decision"
    assert "HISTORY-DEP-CANARY" not in llm.calls[0].prompt and "Q-OLD" not in llm.calls[0].prompt
    assert dep not in out["provenance"]["documents"] and out["action"] == "ANSWER"
    assert len(seen) == 2  # dispatch + response: one statement each


def test_dependencies_accumulate_over_follow_ups_and_are_never_cut(served: dict[str, str]) -> None:
    """Case 2: each answer's provenance holds its evidence plus the complete sets it inherited;
    fed back as history, nothing inherited is lost over several follow-ups."""
    rag = _capturing_rag(served["reader"], "ix")
    rag.warm()
    gen = GroundedGenerator(ScriptedLLM())
    first = rag.answer(Q_ONE, [], gen, 20_000, uuid.uuid4())
    p1 = first["provenance"]["documents"]
    h1 = [
        {"role": "user", "content": Q_ONE},
        _turn(rag, "A1", p1, first["provenance"]["index_ref"]),
    ]
    second = rag.answer(Q_MULTI, h1, gen, 20_000, uuid.uuid4())
    p2 = second["provenance"]["documents"]
    h2 = [*h1, {"role": "user", "content": Q_MULTI}, _turn(rag, "A2", p2)]
    third = rag.answer("Quy chế học bổng là gì?", h2, gen, 20_000, uuid.uuid4())
    p3 = third["provenance"]["documents"]
    assert set(p1) <= set(p2) <= set(p3)
    assert set(rag.pack_docs) <= set(p3)
    assert third["action"] == "ANSWER" and "history_left_out" not in third["diagnostics"]


def _all_documents_valid(rag_cls: Any) -> Any:
    """The real retrieval and evidence decision; every named history document treated as admitted
    (the synthetic index has five documents, the limits need more)."""

    class AllValid(rag_cls):
        def _authorize(self, chunks: Any, docs: Any) -> Any:
            valid_chunks, _ = super()._authorize(chunks, [])
            return valid_chunks, set(docs)

    return AllValid


def test_seven_and_more_dependencies_fit_and_the_limit_leaves_out_whole_turns(
    served: dict[str, str],
) -> None:
    """Cases 1 and 3: a follow-up whose history turn depends on 7 documents is used with all 7;
    at the limit the turn is kept; past it the turn is left out whole (with its question), never
    with a part of its dependencies."""
    rag = _all_documents_valid(type(_capturing_rag(served["reader"], "ix")))(
        served["reader"], "ix", CFG
    )
    rag.warm()
    seven = [f"SYN-EXT-{i}" for i in range(7)]
    history = [{"role": "user", "content": "Q-SEVEN"}, _turn(rag, "SEVEN-CANARY", seven)]
    llm = ScriptedLLM()
    out = rag.answer(Q_ONE, history, GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert "SEVEN-CANARY" in llm.calls[0].prompt
    assert set(seven) <= set(out["provenance"]["documents"])
    pack = set(out["provenance"]["documents"]) - set(seven)
    older = [f"SYN-OLD-{i}" for i in range(3)]
    history = [
        {"role": "user", "content": "Q-OLDER"},
        _turn(rag, "OLDER-CANARY", older),
        *history,
    ]
    rag.max_dependencies = len(pack) + 7  # exactly the newest turn: kept, the older one is not
    llm = ScriptedLLM()
    out = rag.answer(Q_ONE, history, GroundedGenerator(llm), 20_000, uuid.uuid4())
    prompt = llm.calls[0].prompt
    assert "SEVEN-CANARY" in prompt and "OLDER-CANARY" not in prompt and "Q-OLDER" not in prompt
    assert len(out["provenance"]["documents"]) == rag.max_dependencies
    assert not set(older) & set(out["provenance"]["documents"])
    rag.max_dependencies = len(pack) + 6  # the newest turn no longer fits: no history at all
    llm = ScriptedLLM()
    out = rag.answer(Q_ONE, history, GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert "SEVEN-CANARY" not in llm.calls[0].prompt and "Q-SEVEN" not in llm.calls[0].prompt
    assert sorted(out["provenance"]["documents"]) == sorted(pack)
    rag.max_dependencies = len(pack) + 10  # both fit
    llm = ScriptedLLM()
    rag.answer(Q_ONE, history, GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert "SEVEN-CANARY" in llm.calls[0].prompt and "OLDER-CANARY" in llm.calls[0].prompt


KEY = b"k" * 40
TESTER = "chat@bff.internal"


def _token(**extra: Any) -> str:
    now = int(time.time())
    claims = {"iss": "sarag-bff", "aud": "sarag-api", "sub": TESTER, "iat": now, "exp": now + 60}
    return "Bearer " + sign({**claims, "jti": uuid.uuid4().hex, **extra}, KEY)


def _client(rag: Any) -> TestClient:
    api = ApiSettings(
        demo_enabled=True, assertion_key=KEY.decode(), testers=(TESTER,), rag_backend="postgres"
    )
    return TestClient(
        create_app(
            api,
            pg=rag,
            generator=GroundedGenerator(ExtractiveTestLLM()),
            replay=InMemoryReplayStore(),
        )
    )


def _answer(c: TestClient, body: dict[str, Any]) -> Any:
    import hashlib

    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    claims = {
        "rid": str(uuid.uuid4()),
        "tok": 20_000,
        "gen": "test-double",
        "bdy": hashlib.sha256(data).hexdigest(),
    }
    headers = {"Authorization": _token(**claims), "Content-Type": "application/json"}
    return c.post("/api/v1/answer", content=data, headers=headers)


def test_the_http_contract_matches_the_limits(served: dict[str, str]) -> None:
    """Cases 1 and 3 through the real request schema and body cap: 7 and 64 dependencies are
    accepted, 65 refused; 6 messages accepted, 7 refused; a body past the byte cap refused; the
    largest provenance batch fits the cap."""
    from sarag.app.history_contract import MAX_DEPENDENCIES, PROVENANCE_BATCH, REQUEST_BODY_BYTES
    from sarag.app.pg_rag import PgRag

    rag = PgRag(served["reader"], "ix", CFG)
    rag.warm()
    c = _client(rag)
    ref = rag.index_ref

    def body(n: int, turns: int = 2) -> dict[str, Any]:
        sources = ADMITTED[:n] if n <= 5 else [f"SYN-EXT-{i}" for i in range(n)]
        pad = [{"role": "user", "content": f"q{i}"} for i in range(turns - 2)]
        last = [
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "a", "sources": sources, "index": ref},
        ]
        return {"query": Q_ONE, "history": pad + last}

    assert _answer(c, body(5)).status_code == 200
    seven = _answer(c, body(7))
    assert seven.status_code == 200, seven.text  # not 422: 7 dependencies are within the contract
    assert seven.json()["diagnostics"]["history_left_out"] == 2  # unknown IDs: left out whole
    assert _answer(c, body(MAX_DEPENDENCIES)).status_code == 200
    assert _answer(c, body(MAX_DEPENDENCIES + 1)).status_code == 422
    assert _answer(c, body(2, turns=6)).status_code == 200
    assert _answer(c, body(2, turns=8)).status_code == 422
    big = {"query": "q", "history": [{"role": "user", "content": "x" * 1500}] * 6}
    assert _answer(c, big).status_code == 200  # 6 full messages fit the byte cap
    huge = json.dumps({"query": "q", "pad": "x" * REQUEST_BODY_BYTES}).encode()
    assert (
        c.post(
            "/api/v1/answer",
            content=huge,
            headers={"Content-Type": "application/json", "Authorization": _token()},
        ).status_code
        == 413
    )
    batch = {"index": "i" * 80 + "@" + "0" * 64, "documents": ["D" * 200] * PROVENANCE_BATCH}
    assert len(json.dumps(batch).encode()) < REQUEST_BODY_BYTES


def test_provenance_endpoint_is_bound_to_the_index_and_its_policy(served: dict[str, str]) -> None:
    """The stored-answer check: authenticated, bounded, the admitted subset under the same policy
    decision as dispatch; another index reference confirms nothing; a revoked approval fails
    closed (503)."""
    from sarag.app.pg_rag import PgRag

    rag = PgRag(served["reader"], "ix", CFG)
    rag.warm()
    c = _client(rag)
    docs = ["SYN-DOC-AURORA-CALL", "SYN-DOC-LANTERN-CALL", "NOT-IN-INDEX"]
    _admission(served["admin"], ["SYN-DOC-LANTERN-CALL"], "REJECTED")
    body = {"index": rag.index_ref, "documents": docs}
    auth = {"Authorization": _token()}
    assert c.post("/api/v1/provenance", json=body).status_code == 401
    r = c.post("/api/v1/provenance", json=body, headers=auth)
    assert r.status_code == 200
    assert r.json() == {"index_ref": rag.index_ref, "admitted": ["SYN-DOC-AURORA-CALL"]}
    other = {"index": "ix@" + "0" * 64, "documents": docs}  # cutover: the old reference
    assert (
        c.post("/api/v1/provenance", json=other, headers={"Authorization": _token()}).json()[
            "admitted"
        ]
        == []
    )
    for bad in (
        {"index": rag.index_ref, "documents": [f"D{i}" for i in range(129)]},
        {"index": rag.index_ref, "documents": ["bad id!"]},
        {"documents": docs},
    ):
        assert (
            c.post("/api/v1/provenance", json=bad, headers={"Authorization": _token()}).status_code
            == 422
        )
    from sarag.storage.postgres import connect

    with connect(served["admin"]) as conn:
        conn.execute(
            "INSERT INTO rag.approval_revocations (kind, value) VALUES ('EPOCH_FLOOR', '99')"
        )
    r = c.post("/api/v1/provenance", json=body, headers={"Authorization": _token()})
    assert r.status_code == 503 and "admitted" not in r.text


def test_cutover_to_another_index_confirms_no_stored_answer(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """F2-B: the same document IDs in another sealed index do not confirm an answer recorded under
    the first one, neither for display nor as prompt history."""
    from sarag.app.pg_rag import PgRag

    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix").index_state == "SEALED"
    assert _elt(db, tmp_path, "ix2").index_state == "SEALED"
    old, new = PgRag(db["reader"], "ix", CFG), PgRag(db["reader"], "ix2", CFG)
    old.warm()
    new.warm()
    assert old.index_ref != new.index_ref
    docs = ["SYN-DOC-AURORA-CALL", "SYN-DOC-LANTERN-CALL"]
    assert old.admitted_documents(old.index_ref or "", docs) == docs
    assert new.admitted_documents(old.index_ref or "", docs) == []
    llm = ScriptedLLM()
    history = [{"role": "user", "content": "Q-OLD"}, _turn(old, "OLD-INDEX-CANARY", docs)]
    new.answer(Q_ONE, history, GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert "OLD-INDEX-CANARY" not in llm.calls[0].prompt
