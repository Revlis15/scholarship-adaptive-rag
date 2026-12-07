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
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

import test_phase7_synthetic as p7
from elt_allowlist import allowlist_for, approve, manifest_bytes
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
        approver_role=f"sl_tapprover_{sfx}",
        approver_password="pw-approver",
    )
    return db


def _elt(db: dict[str, str], tmp: Path, index_id: str, *, approved: bool = True, **kw: Any) -> Any:
    """The ELT job with the real ELT role; ``approved``: the approval authority (its own role)
    first records the seal approval for this index (F1-A)."""
    from sarag.adapters.blobstore import LocalBlobStore
    from sarag.jobs.elt import run_elt
    from sarag.pipeline.embedding import make_embedder
    from sarag.storage.postgres import RagRepository, connect

    if not (tmp / MK).exists():
        p7._stage(tmp)
    if approved:
        approve(
            db["approver"],
            MANIFEST,
            "raw/dev-synthetic-phase7/",
            index_id=index_id,
            manifest_key=MK,
        )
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


def _rerun(db: dict[str, str], index_id: str, **change: Any) -> Any:
    """The run a direct seal names (0008: RUNNING, of this index, the approved manifest and
    configuration; the store root of its manifest locates the members, 0007): a new run of the
    job, as a retry starts one, written by the ELT role with the manifest and configuration of the
    first run and ``change`` applied."""
    from sarag.storage.postgres import connect

    with connect(db["rag"]) as conn:
        uri, sha, cfg = conn.execute(
            "SELECT manifest_uri, manifest_sha256, pipeline_config_hash FROM rag.ingestion_runs"
            " ORDER BY started_at LIMIT 1"
        ).fetchone()
        row = {
            "run_id": uuid.uuid4(),
            "status": "RUNNING",
            "manifest_uri": uri,
            "manifest_sha256": sha,
            "pipeline_config_hash": cfg,
            "index_id": index_id,
            **change,
        }
        conn.execute(
            f"INSERT INTO rag.ingestion_runs ({', '.join(row)})"
            f" VALUES ({', '.join(['%s'] * len(row))})",
            tuple(row.values()),
        )
    return row["run_id"]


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


def _building(db: dict[str, str], tmp: Path, index_id: str, *, approved: bool = True) -> list[str]:
    """An index left BUILDING with its chunk sets materialised (the approval expired at the commit
    decision), so a seal can be driven by hand. Returns the chunk set IDs. ``approved``: the
    authority recorded its seal approval first."""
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

    result = _elt(db, tmp, index_id, approved=approved, policy=ExpireAtCommit(allow))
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
        return repo.commit_index(index_id, binding, sets, _rerun(db, index_id), hook)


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
        " %s, %s)"
    )
    run = _rerun(db, "ix")
    assert _try(db["reader"], seal, (sets, run)) == "42501"
    assert _try(db["reader"], "SELECT rag.quarantine_index('ix')") == "42501"
    # the owner too: never born SEALED, never sealed outside READ COMMITTED
    assert _try(db["admin"], direct["insert born sealed"]) == "23514"
    import psycopg

    with psycopg.connect(db["migrator"]) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        with pytest.raises(psycopg.errors.CheckViolation, match="READ COMMITTED"):
            conn.execute(seal, (sets, run))
    with connect(db["admin"]) as conn:
        row = conn.execute(
            "SELECT state, member_digest, content_digest FROM rag.indexes WHERE index_id='ix'"
        ).fetchone()
        assert row == ("BUILDING", None, None)
        assert conn.execute("SELECT count(*) FROM rag.indexes").fetchone() == (1,)
    # the controlled path still seals, with the same checks
    assert _try(db["rag"], seal, (sets, run)) == "allowed"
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
        " %s, %s)"
    )
    run = _rerun(db, "ix")
    assert _try(db["rag"], "SELECT rag.seal_index('ix', repeat('0', 64), %s, %s)", (sets, run)) == (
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
    t = threading.Thread(target=lambda: out.update(seal=_try(db["rag"], seal, (sets, run))))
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
    assert _try(db["rag"], seal, (sets, run)) == "SL403"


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


# ==== F1-A round 3: the seal approval authority ===================================================
SEAL_IX = (
    "SELECT rag.seal_index(%s, (SELECT binding_sha256 FROM rag.indexes WHERE index_id = %s),"
    " %s, %s)"
)
_B = {
    **dict.fromkeys(
        (
            "entries_sha256",
            "corpus_label",
            "corpus_class",
            "namespace",
            "manifest_key",
            "manifest_sha256",
            "pipeline_config_hash",
            "chunking_hash",
            "model_key",
        ),
        "x",
    ),
    "allowlist_id": "test-allowlist",
    "approval_epoch": 1,
    "parsers": {},
}
_BUILD = {
    "chunking": {"strategy": "recursive"},
    "embedding": {"provider": "x", "model_id": "x", "revision": "1", "dimension": 1},
}
RECORD = (  # a well-formed record (0006 shape) for a binding nothing has
    "INSERT INTO rag.seal_approvals (index_id, binding_sha256, allowlist_id, approval_epoch,"
    " allowlist_sha256, key_id, not_before, not_after, documents, binding, build, recorded_by)"
    " VALUES ('ix', repeat('3', 64), 'test-allowlist', 1, repeat('0', 64), 'k',"
    f" now() - interval '1 h', now() + interval '1 d', '[]', '{json.dumps(_B)}',"
    f" '{json.dumps(_BUILD)}', 'someone-else')"
)


def _sets_of(db: dict[str, str]) -> list[str]:
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        return [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT s.chunk_set_id FROM rag.chunk_sets s"
                " JOIN rag.documents d USING (document_id) WHERE d.admission = 'ADMITTED'"
            ).fetchall()
        ]


def _state(db: dict[str, str], index_id: str) -> tuple[Any, ...]:
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        return tuple(
            conn.execute(
                "SELECT i.state, i.member_digest, i.content_digest,"
                " (SELECT count(*) FROM rag.index_members m WHERE m.index_id = i.index_id)"
                " FROM rag.indexes i WHERE i.index_id = %s",
                (index_id,),
            ).fetchone()
        )


def _authority(
    db: dict[str, str], index_id: str, payload_index: str | None = None, **kw: Any
) -> Any:
    """``approve_seal`` through the approver role, for ``index_id``; ``raw``/``keys``/``data``
    replace the signed bytes, the trusted keys or the manifest bytes the payload binds."""
    from elt_allowlist import KEYS, manifest_bytes, payload_for, signed
    from sarag.jobs.approve import approve_seal
    from sarag.storage.postgres import connect

    keys = kw.pop("keys", KEYS)
    raw = kw.pop("raw", None)
    capture = kw.pop("capture", False)
    payload = payload_for(
        MANIFEST,
        "raw/dev-synthetic-phase7/",
        index_id=payload_index or index_id,
        manifest_key=MK,
        **kw,
    )
    with connect(db["approver"]) as conn:
        target = _Captured(conn) if capture else conn
        approval = approve_seal(
            target,
            allowlist_bytes=raw if raw is not None else signed(payload),
            keys=keys,
            manifest_bytes=manifest_bytes(MANIFEST),
            manifest_key=MK,
            config=CFG,
            index_id=index_id,
        )
        return target.row if capture else approval


COLUMNS = (
    "index_id",
    "binding_sha256",
    "allowlist_id",
    "approval_epoch",
    "allowlist_sha256",
    "key_id",
    "not_before",
    "not_after",
    "documents",
    "binding",
    "build",
)


class _Captured:
    """The approver's connection, except that the authority's record is kept, not written."""

    def __init__(self, conn: Any) -> None:
        self.conn, self.row = conn, {}

    def execute(self, sql: str, params: Any = ()) -> Any:
        if sql.startswith("INSERT INTO rag.seal_approvals"):
            self.row = {
                k: json.loads(v) if k in {"documents", "binding", "build"} else v
                for k, v in zip(COLUMNS, params, strict=True)
            }
            return self.conn.execute("SELECT 1")
        return self.conn.execute(sql, params)


def _record(url: str, row: dict[str, Any]) -> str:
    """Writes an approval record as given (``_try`` outcome)."""
    values = {
        k: json.dumps(v) if k in {"documents", "binding", "build"} else v for k, v in row.items()
    }
    cols = ", ".join(values)
    return _try(
        url,
        f"INSERT INTO rag.seal_approvals ({cols}) VALUES ({', '.join(['%s'] * len(values))})",
        tuple(values.values()),
    )


def _approvals(db: dict[str, str]) -> int:
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        return int(conn.execute("SELECT count(*) FROM rag.seal_approvals").fetchone()[0])


def _seal_error(db: dict[str, str], index_id: str, sets: list[str]) -> str:
    """A direct seal by the ELT role with a new run of the job for ``index_id``."""
    import psycopg

    run = _rerun(db, index_id)
    try:
        with psycopg.connect(db["rag"]) as conn:
            conn.execute(SEAL_IX, (index_id, index_id, sets, run))
        return "SEALED"
    except psycopg.Error as error:
        return f"{error.sqlstate} {str(error).splitlines()[0]}"


def test_without_an_authority_approval_the_elt_role_cannot_seal(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The job and a direct call of the seal function by the ELT credential are both refused
    without the authority's record; nothing of the seal is left (members, digests, state)."""
    db = _roles(synth_db)
    result = _elt(db, tmp_path, "ix", approved=False)
    assert result.stopped == "DENY_APPROVAL_MISSING" and result.index_state is None
    sets = _sets_of(db)
    assert _seal_error(db, "ix", sets) == "SL403 DENY_APPROVAL_MISSING"
    assert _state(db, "ix") == ("BUILDING", None, None, 0)
    # once the authority approved, the same job (a retry) seals
    assert _authority(db, "ix").recorded
    assert _elt(db, tmp_path, "ix", approved=False).index_state == "SEALED"


def test_the_elt_role_cannot_create_or_change_an_approval(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Only the approver role writes approvals, append-only; the approver can do nothing else
    (no lifecycle function, no other write); the recording role is set by the database."""
    db = _roles(synth_db)
    _elt(db, tmp_path, "ix", approved=False)
    elt = {
        "insert": RECORD,
        "update": "UPDATE rag.seal_approvals SET not_after = now() + interval '10 y'",
        "delete": "DELETE FROM rag.seal_approvals",
        "truncate": "TRUNCATE rag.seal_approvals",
        "sequence": "SELECT nextval('rag.seal_approvals_approval_id_seq')",
    }
    assert {k: _try(db["rag"], v) for k, v in elt.items()} == dict.fromkeys(elt, "42501")
    _authority(db, "ix")
    for sql in (
        "UPDATE rag.seal_approvals SET index_id = 'other'",
        "UPDATE rag.seal_approvals SET not_after = now() + interval '10 y'",
        "DELETE FROM rag.seal_approvals",
        "TRUNCATE rag.seal_approvals",
    ):
        assert _try(db["approver"], sql) in {"42501", "23514"}, sql
    sets = _sets_of(db)
    for call, params in (
        (SEAL_IX, ("ix", "ix", sets, _rerun(db, "ix"))),
        ("SELECT rag.lock_index_for_seal('ix', %s)", (sets,)),
        ("SELECT rag.create_index('x', 'h', 'm', NULL, '{}', repeat('0', 64))", ()),
        ("SELECT rag.quarantine_index('ix')", ()),
        ("UPDATE rag.indexes SET state = 'SEALED'", ()),
        ("UPDATE rag.documents SET admission = 'REJECTED'", ()),
        ("INSERT INTO rag.approval_revocations (kind, value) VALUES ('EPOCH_FLOOR', '1')", ()),
        ("CREATE TABLE rag.x (id int)", ()),
    ):
        assert _try(db["approver"], call, params) == "42501", call
    assert _try(db["approver"], RECORD) == "allowed"  # the authority itself appends
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        by = {r[0] for r in conn.execute("SELECT recorded_by FROM rag.seal_approvals")}
    assert by == {f"sl_tapprover_{db['suffix']}"}


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("bad signature", "DENY_SIGNATURE"),
        ("untrusted key", "DENY_SIGNATURE"),
        ("expired", "DENY_EXPIRED"),
        ("not yet valid", "DENY_EXPIRED"),
        ("approval of another index", "DENY_APPROVAL_BINDING"),
        ("other manifest bytes", "DENY_APPROVAL_BINDING"),
        ("other configuration", "DENY_APPROVAL_BINDING"),
        ("revoked allowlist", "DENY_REVOKED"),
        ("epoch below floor", "DENY_REVOKED"),
    ],
)
def test_the_authority_refuses_what_does_not_verify(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
    case: str,
    code: str,
) -> None:
    """Nothing is recorded for an approval that fails any check; the index stays unsealable."""
    from datetime import UTC, datetime, timedelta

    from elt_allowlist import KEY_ID, PRIVATE, payload_for, signed
    from sarag.jobs.admission import AdmissionDenied, generate_key, sign_allowlist, trusted_keys
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    _elt(db, tmp_path, "ix", approved=False)
    now = datetime.now(UTC)
    kw: dict[str, Any] = {}
    good = payload_for(MANIFEST, "raw/dev-synthetic-phase7/", index_id="ix", manifest_key=MK)
    if case == "bad signature":
        envelope = json.loads(signed(good))
        envelope["payload"]["approval_epoch"] = 2  # changed after signing
        kw["raw"] = json.dumps(envelope).encode()
    elif case == "untrusted key":
        _, public = generate_key()
        kw["keys"] = trusted_keys(f"other={public}")
    elif case == "expired":
        kw["issued_at"] = (now - timedelta(days=2)).isoformat()
        kw["expires_at"] = (now - timedelta(days=1)).isoformat()
    elif case == "not yet valid":
        kw["issued_at"] = (now + timedelta(days=1)).isoformat()
        kw["expires_at"] = (now + timedelta(days=2)).isoformat()
    elif case == "approval of another index":
        kw["payload_index"] = "ix-b"
    elif case == "other manifest bytes":
        kw["data"] = b'{"other": true}'
    elif case == "other configuration":
        good["binding"]["pipeline_config_hash"] = "0" * 64
        kw["raw"] = sign_allowlist(good, PRIVATE, KEY_ID)
    else:
        kind, value = (
            ("ALLOWLIST", "test-allowlist") if case == "revoked allowlist" else ("EPOCH_FLOOR", "2")
        )
        with connect(db["admin"]) as conn:
            conn.execute(
                "INSERT INTO rag.approval_revocations (kind, value) VALUES (%s, %s)", (kind, value)
            )
    with pytest.raises(AdmissionDenied) as denied:
        _authority(db, "ix", **kw)
    assert denied.value.code == code
    assert _approvals(db) == 0
    assert _seal_error(db, "ix", _sets_of(db)).startswith("SL403")
    assert _state(db, "ix") == ("BUILDING", None, None, 0)


def test_the_seal_checks_the_recorded_approval_for_this_index_scope_and_revocation(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Index A's approval does not seal index B; an approval that does not cover every member
    document is out of scope; a revocation recorded after the approval wins. Each refusal leaves
    the index exactly BUILDING."""
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix-a").index_state == "SEALED"
    _elt(db, tmp_path, "ix-b", approved=False)
    sets = _sets_of(db)
    assert _seal_error(db, "ix-b", sets) == "SL403 DENY_APPROVAL_MISSING"
    # recorded for ix-b by the authority's role, but without its documents
    row = _authority(db, "ix-b", capture=True)
    assert _record(db["approver"], {**row, "documents": []}) == "allowed"
    assert _seal_error(db, "ix-b", sets) == "SL403 DENY_APPROVAL_SCOPE"
    _authority(db, "ix-b")
    with connect(db["admin"]) as conn:
        conn.execute(
            "INSERT INTO rag.approval_revocations (kind, value) VALUES ('EPOCH_FLOOR', '2')"
        )
    assert _seal_error(db, "ix-b", sets) == "SL403 DENY_REVOKED"
    assert _state(db, "ix-b") == ("BUILDING", None, None, 0)


def test_an_approval_that_closes_during_the_lock_wait_does_not_seal(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The window is checked at the decision (clock_timestamp, after the locks), not at the start
    of the transaction: an approval open when the seal started but closed while it waited for a
    writer's lock does not seal."""
    import psycopg

    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    _elt(db, tmp_path, "ix", approved=False)
    sets = _sets_of(db)
    with connect(db["admin"]) as conn:  # the authority's complete record, window closing in 2 s
        closes = conn.execute("SELECT clock_timestamp() + interval '2 s'").fetchone()[0]
    assert _record(db["approver"], {**_authority(db, "ix", capture=True), "not_after": closes}) == (
        "allowed"
    )
    holder = psycopg.connect(db["rag"])
    holder.execute("SELECT 1 FROM rag.chunk_sets WHERE chunk_set_id = %s FOR SHARE", (sets[0],))
    out: dict[str, str] = {}
    t = threading.Thread(target=lambda: out.update(seal=_seal_error(db, "ix", sets)))
    t.start()
    time.sleep(3.0)  # the window closes while the seal waits
    assert t.is_alive(), "the seal waits for the writer's lock"
    holder.rollback()
    holder.close()
    t.join(30)
    assert out["seal"] == "SL403 DENY_EXPIRED"
    assert _state(db, "ix") == ("BUILDING", None, None, 0)


def test_bootstrap_and_upgrade_keep_the_authority_separate(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A database bootstrapped before 0005 (the ELT role then had default write privileges on new
    rag tables) gets no ELT write on the approvals from the upgrade; bootstrapping again does not
    restore one; the ELT and approver roles share no membership; the approver executes no
    security-definer function; an approver that is a member of the ELT role is refused."""
    import shutil

    from sarag.storage.postgres import (
        MIGRATIONS_DIR,
        RoleBootstrapError,
        bootstrap_runtime_roles,
        connect,
        migrate,
    )

    first = tmp_path / "first"
    first.mkdir()
    for f in sorted(MIGRATIONS_DIR.glob("*.sql"))[:4]:
        shutil.copyfile(f, first / f.name)
    with connect(synth_db["migrator"]) as conn:
        conn.execute("CREATE TABLE public.web_schema_migrations (name text PRIMARY KEY)")
    migrate(synth_db["migrator"], first)
    sfx = synth_db["suffix"]
    base: dict[str, Any] = {
        "app_password": "pw-app",
        "rag_password": "pw-rag",
        "app_role": f"sl_tapp_{sfx}",
        "rag_role": f"sl_trag_{sfx}",
        "reader_role": f"sl_treader_{sfx}",
        "reader_password": "pw-reader",
    }
    rag, approver = f"sl_trag_{sfx}", f"sl_tapprover_{sfx}"
    with connect(synth_db["migrator"]) as conn:  # the ELT grants of the earlier bootstrap
        conn.execute(f"CREATE ROLE \"{rag}\" LOGIN PASSWORD 'pw-rag'")
        conn.execute(f'GRANT USAGE ON SCHEMA rag TO "{rag}"')
        conn.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA rag TO "{rag}"')
        conn.execute(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA rag"
            f' GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{rag}"'
        )
        conn.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA rag GRANT ALL ON SEQUENCES TO "{rag}"')
        conn.execute(f'GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA rag TO "{rag}"')
    assert migrate(synth_db["migrator"]) == [
        "0005_seal_approval_authority.sql",
        "0006_seal_binding_verification.sql",
        "0007_exact_object_key.sql",
        "0008_seal_run_binding.sql",
    ]
    check = (
        "SELECT has_table_privilege(%(rag)s, 'rag.seal_approvals',"
        " 'INSERT,UPDATE,DELETE,TRUNCATE'),"
        " has_sequence_privilege(%(rag)s, 'rag.seal_approvals_approval_id_seq', 'USAGE,UPDATE'),"
        " has_function_privilege(%(rag)s, 'rag.seal_index(text,text,text[],uuid)', 'EXECUTE')"
    )
    with connect(synth_db["admin"]) as conn:
        assert conn.execute(check, {"rag": rag}).fetchone() == (False, False, True)
    for _ in range(2):
        bootstrap_runtime_roles(
            synth_db["migrator"], **base, approver_role=approver, approver_password="pw-approver"
        )
    with connect(synth_db["admin"]) as conn:
        assert conn.execute(check, {"rag": rag}).fetchone() == (False, False, True)
        row = conn.execute(
            "SELECT pg_has_role(%(r)s, %(a)s, 'MEMBER'), pg_has_role(%(a)s, %(r)s, 'MEMBER'),"
            " has_table_privilege(%(a)s, 'rag.seal_approvals', 'INSERT'),"
            " has_table_privilege(%(a)s, 'rag.seal_approvals', 'UPDATE,DELETE,TRUNCATE'),"
            " has_table_privilege(%(a)s, 'rag.indexes', 'INSERT,UPDATE,DELETE'),"
            " EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
            "   WHERE n.nspname = 'rag' AND p.prosecdef"
            "   AND has_function_privilege(%(a)s, p.oid, 'EXECUTE')),"
            " has_schema_privilege(%(a)s, 'rag', 'CREATE')",
            {"r": rag, "a": approver},
        ).fetchone()
        assert row == (False, False, True, False, False, False, False)
        conn.execute(f'GRANT "{rag}" TO "{approver}"')
    with pytest.raises(RoleBootstrapError):
        bootstrap_runtime_roles(
            synth_db["migrator"], **base, approver_role=approver, approver_password="pw-approver"
        )


def test_the_approve_seal_command_records_with_its_own_credential_only(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """``sarag-job approve-seal``: the approver's URL and trusted keys, the manifest and allowlist
    read from the raw store; the ELT credential in their place records nothing."""
    from elt_allowlist import KEY_ID, PUBLIC, payload_for, signed
    from sarag.jobs.cli import main

    db = _roles(synth_db)
    _elt(db, tmp_path, "ix", approved=False)
    allow_key = "raw/manifests/dev-synthetic-phase7.allowlist.json"
    payload = payload_for(MANIFEST, "raw/dev-synthetic-phase7/", index_id="ix", manifest_key=MK)
    (tmp_path / allow_key).write_bytes(signed(payload))
    args = [
        "approve-seal",
        "--manifest",
        MK,
        "--allowlist",
        allow_key,
        "--pipeline",
        "smoke-hashing",
        "--index-id",
        "ix",
    ]
    monkeypatch.setenv("SARAG_RAW_STORE", str(tmp_path))
    monkeypatch.setenv("SARAG_APPROVER_TRUSTED_KEYS", f"{KEY_ID}={PUBLIC}")
    monkeypatch.delenv("SARAG_APPROVER_DATABASE_URL", raising=False)
    assert main(args) == 2  # no authority credential configured
    monkeypatch.setenv("SARAG_APPROVER_DATABASE_URL", db["rag"])  # the ELT credential
    import psycopg

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        main(args)
    assert _approvals(db) == 0
    monkeypatch.setenv("SARAG_APPROVER_DATABASE_URL", db["approver"])
    capsys.readouterr()
    assert main(args) == 0
    printed = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert printed["message"] == "seal approval recorded" and printed["documents"] == 5
    assert "SYN-DOC" not in json.dumps(printed)  # identifiers of the approval only
    assert _approvals(db) == 1
    assert _elt(db, tmp_path, "ix", approved=False).index_state == "SEALED"


# ==== F1-D round 4: the approval binds the sealed data, not a digest string =======================
def _index_row(db: dict[str, str], index_id: str) -> dict[str, Any]:
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        r = conn.execute(
            "SELECT chunking_hash, model_key, corpus_label, binding, binding_sha256"
            " FROM rag.indexes WHERE index_id = %s",
            (index_id,),
        ).fetchone()
    return dict(
        zip(("chunking_hash", "model_key", "corpus_label", "binding", "sha"), r, strict=True)
    )


def _create(
    db: dict[str, str], index_id: str, ix: dict[str, Any], binding: Any = None, **col: Any
) -> None:
    """The ELT role creates ``index_id`` through rag.create_index with the approved digest and the
    given binding JSON (text, as sent) and columns."""
    from sarag.storage.postgres import connect

    v = {**ix, **col}
    with connect(db["rag"]) as conn:
        conn.execute(
            "SELECT rag.create_index(%s, %s, %s, %s, %s, %s)",
            (
                index_id,
                v["chunking_hash"],
                v["model_key"],
                v["corpus_label"],
                binding if isinstance(binding, str) else json.dumps(binding or ix["binding"]),
                ix["sha"],
            ),
        )


def _forged_set(db: dict[str, str], source: str, ix: dict[str, Any], **change: str) -> str:
    """A chunk set for the document of ``source`` (same ID, bytes digest, edition) with ``change``
    (parser_key, chunking_hash, strategy), one chunk of its own text and its embedding, written by
    the ELT role."""
    import hashlib

    from sarag.storage.postgres import connect

    new = "forged-" + hashlib.sha256(json.dumps(change, sort_keys=True).encode()).hexdigest()[:16]
    text = "FORGED-CHUNK Hạn nộp hồ sơ Meridian là ngày 31/12/2098."
    with connect(db["rag"]) as conn:
        conn.execute(
            "INSERT INTO rag.chunk_sets (chunk_set_id, document_id, source_sha256, parser_key,"
            " chunking_hash, strategy, chunk_count, curated_uri, edition)"
            " SELECT %s, document_id, source_sha256, coalesce(%s, parser_key),"
            " coalesce(%s, chunking_hash), coalesce(%s, strategy), 1, curated_uri, edition"
            " FROM rag.chunk_sets WHERE chunk_set_id = %s",
            (
                new,
                change.get("parser_key"),
                change.get("chunking_hash"),
                change.get("strategy"),
                source,
            ),
        )
        conn.execute(
            "INSERT INTO rag.chunks (chunk_id, chunk_set_id, document_id, ordinal, text,"
            " text_sha256, locators) SELECT %s, %s, document_id, 0, %s, %s, locators"
            " FROM rag.chunks WHERE chunk_set_id = %s ORDER BY ordinal LIMIT 1",
            (new + "-0", new, text, hashlib.sha256(text.encode()).hexdigest(), source),
        )
        conn.execute(
            "INSERT INTO rag.chunk_embeddings (chunk_id, model_key, embedding)"
            " SELECT %s, e.model_key, e.embedding FROM rag.chunk_embeddings e"
            " JOIN rag.chunks c USING (chunk_id) WHERE c.chunk_set_id = %s AND e.model_key = %s"
            " ORDER BY c.ordinal LIMIT 1",
            (new + "-0", source, ix["model_key"]),
        )
    return new


def test_the_seal_compares_the_approved_binding_with_the_index_row(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A valid signed approval, recorded by the authority, and an index the ELT role created with
    the approved binding digest but other real fields: the seal compares the recorded binding with
    the stored JSON and columns (and the registered model) and refuses each one, leaving the index
    BUILDING. The same JSON in another key order and spacing is the same binding and seals."""
    from sarag.app.pg_rag import PgRag
    from sarag.pipeline.config import EmbeddingConfig
    from sarag.storage.postgres import RagRepository, connect

    db = _roles(synth_db)
    sets = _building(db, tmp_path, "ix")
    ix = _index_row(db, "ix")
    with connect(db["rag"]) as conn:  # another model with embeddings for every member chunk
        other = RagRepository(conn).register_model(EmbeddingConfig(revision="forged"))
        conn.execute(
            "INSERT INTO rag.chunk_embeddings (chunk_id, model_key, embedding)"
            " SELECT e.chunk_id, %s, e.embedding FROM rag.chunk_embeddings e JOIN rag.chunks c"
            " USING (chunk_id) WHERE c.chunk_set_id = ANY(%s) AND e.model_key = %s",
            (other, sets, ix["model_key"]),
        )
    b = dict(ix["binding"])
    missing = {k: v for k, v in b.items() if k != "entries_sha256"}
    cases: dict[str, dict[str, Any]] = {
        "manifest binding": {"binding": {**b, "manifest_sha256": "f" * 64}},
        "manifest key": {"binding": {**b, "manifest_key": "raw/manifests/other.json"}},
        "corpus class and namespace": {
            "binding": {**b, "corpus_class": "research", "namespace": "sanitized-strict/"}
        },
        "pipeline build": {"binding": {**b, "pipeline_config_hash": "d" * 64}},
        "parser profile": {"binding": {**b, "parsers": {"text/html": "forged"}}},
        "chunking hash in the binding": {"binding": {**b, "chunking_hash": "e" * 64}},
        "embedding key in the binding": {"binding": {**b, "model_key": other}},
        "approved entries": {"binding": {**b, "entries_sha256": "a" * 64}},
        "field missing": {"binding": missing},
        "field NULL": {"binding": {**b, "namespace": None}},
        "epoch as text": {"binding": {**b, "approval_epoch": "1"}},
        "extra field": {"binding": {**b, "index_id": "ix-other"}},
        "corpus label column": {"corpus_label": "other-configuration"},
        "corpus label column NULL": {"corpus_label": None},
        "chunking column": {"chunking_hash": "c" * 64},
        "embedding model column": {"model_key": other},
    }
    for n, (name, change) in enumerate(cases.items()):
        index_id = f"ix-c{n}"
        _authority(db, index_id)
        _create(db, index_id, ix, **change)
        assert _seal_error(db, index_id, sets) == "SL403 DENY_APPROVAL_BINDING", name
        assert _state(db, index_id) == ("BUILDING", None, None, 0), name
    # canonical JSON: key order and spacing are not part of the binding
    reordered = json.dumps(dict(reversed(list(b.items()))), indent=3)
    _authority(db, "ix-same")
    _create(db, "ix-same", ix, binding=reordered)
    assert _seal_error(db, "ix-same", sets) == "SEALED"
    assert PgRag(db["reader"], "ix-same", CFG).ask(Q_ONE, uuid.uuid4())["action"] == "ANSWER"


def test_the_registered_embedding_model_must_be_the_approved_profile(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The ELT role registers the approved model key with another profile before the build (the
    key is a hash the database cannot recompute): the seal compares the registered provider,
    model, revision, dimension and configuration with the approved build and refuses."""
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    key = CFG.embedding.model_key
    forged = {**CFG.embedding.model_dump(mode="json"), "model_id": "forged-model"}
    with connect(db["rag"]) as conn:
        conn.execute(
            "INSERT INTO rag.embedding_models (model_key, provider, model_id, revision, dimension,"
            " config) VALUES (%s, %s, 'forged-model', %s, %s, %s)",
            (
                key,
                CFG.embedding.provider,
                CFG.embedding.revision,
                CFG.embedding.dimension,
                json.dumps(forged),
            ),
        )
    result = _elt(db, tmp_path, "ix")
    assert result.stopped == "DENY_APPROVAL_BINDING" and result.index_state is None
    assert _seal_error(db, "ix", _sets_of(db)) == "SL403 DENY_APPROVAL_BINDING"
    assert _state(db, "ix") == ("BUILDING", None, None, 0)


def test_the_seal_compares_members_with_the_approved_build_and_documents(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """Members that keep an approved document's ID, bytes digest and edition but not the approved
    parser or chunking hash, a second chunk set of an approved document, or a document the
    approval does not list are out of scope; the approved subset seals. (Two sets of one document
    with the same parser, chunking and edition cannot exist: unique chunk_sets_provenance.)"""
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    sets = _building(db, tmp_path, "ix")
    ix = _index_row(db, "ix")
    other_chunking = _forged_set(db, sets[0], ix, chunking_hash="b" * 64)
    cases = {
        "parser not approved": [
            _forged_set(db, sets[0], ix, parser_key="forged-parser"),
            *sets[1:],
        ],
        "chunking not approved": [other_chunking, *sets[1:]],
        "a second chunk set of an approved document": [*sets, other_chunking],
    }
    with connect(db["admin"]) as conn:  # a chunk set of a document outside the approval
        conn.execute(
            "INSERT INTO rag.documents (document_id, source_sha256, raw_uri, mime, admission)"
            " SELECT 'unlisted', source_sha256, raw_uri, mime, 'ADMITTED' FROM rag.documents"
            " WHERE document_id = (SELECT document_id FROM rag.chunk_sets WHERE chunk_set_id = %s)",
            (sets[0],),
        )
    with connect(db["rag"]) as conn:
        conn.execute(
            "INSERT INTO rag.chunk_sets (chunk_set_id, document_id, source_sha256, parser_key,"
            " chunking_hash, strategy, chunk_count, curated_uri, edition) SELECT 'unlisted-set',"
            " 'unlisted', source_sha256, parser_key, chunking_hash, strategy, 0, curated_uri,"
            " edition FROM rag.chunk_sets WHERE chunk_set_id = %s",
            (sets[0],),
        )
    cases["document not approved"] = [*sets, "unlisted-set"]
    for name, members in cases.items():
        assert _seal_error(db, "ix", members) == "SL403 DENY_APPROVAL_SCOPE", name
        assert _state(db, "ix") == ("BUILDING", None, None, 0), name
    assert _seal_error(db, "ix", sets[1:]) == "SEALED"  # a subset of the approval is in scope


DOCUMENT_CHANGES = {
    "bytes digest": "source_sha256 = repeat('a', 64)",
    "MIME type": "mime = CASE WHEN mime = 'text/html' THEN 'application/pdf' ELSE 'text/html' END",
    "title": "title = 'FORGED TITLE'",
    "title NULL": "title = NULL",
    "source URL": "source_url = 'https://forged.example/'",
    "input object key": "raw_uri = raw_uri || '-other'",
    "location outside the approved key": "raw_uri = 'gs://elsewhere/raw/forged.html'",
    "edition": 'metadata = metadata || \'{"edition": "forged"}\'',
    "metadata field": 'metadata = metadata || \'{"tier": "forged"}\'',
}


def test_the_seal_compares_the_served_document_rows_with_the_approval(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The ELT role rewrites a member's document row before the seal (it may, while no index holds
    it): each field the approval lists (bytes digest, MIME, title, URL, location, edition and
    metadata) is compared, so every change is refused and nothing is sealed; the approved rows
    seal and are served."""
    from sarag.app.pg_rag import PgRag
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    sets = _building(db, tmp_path, "ix")
    with connect(db["admin"]) as conn:
        doc = conn.execute(
            "SELECT document_id FROM rag.chunk_sets WHERE chunk_set_id = %s", (sets[0],)
        ).fetchone()[0]
        original = conn.execute(
            "SELECT source_sha256, mime, title, source_url, raw_uri, metadata FROM rag.documents"
            " WHERE document_id = %s",
            (doc,),
        ).fetchone()
    restore = (
        "UPDATE rag.documents SET source_sha256 = %s, mime = %s, title = %s, source_url = %s,"
        " raw_uri = %s, metadata = %s WHERE document_id = %s"
    )
    for name, change in DOCUMENT_CHANGES.items():
        assert (
            _try(db["rag"], f"UPDATE rag.documents SET {change} WHERE document_id = %s", (doc,))
            == "allowed"
        ), name
        assert _seal_error(db, "ix", sets) == "SL403 DENY_APPROVAL_SCOPE", name
        assert _state(db, "ix") == ("BUILDING", None, None, 0), name
        values = (*original[:5], json.dumps(original[5]), doc)
        assert _try(db["rag"], restore, values) == "allowed"
    assert _seal_error(db, "ix", sets) == "SEALED"
    assert PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())["action"] == "ANSWER"


# ==== F1-D round 5: the whole object key, not the tail of raw_uri ================================
def _seal_run(db: dict[str, str], index_id: str, sets: list[str], run: Any) -> str:
    """A direct seal by the ELT role naming ``run`` (outcome as in ``_seal_error``)."""
    import psycopg

    try:
        with psycopg.connect(db["rag"]) as conn:
            conn.execute(
                "SELECT rag.seal_index(%s, (SELECT binding_sha256 FROM rag.indexes"
                " WHERE index_id = %s), %s, %s)",
                (index_id, index_id, sets, run),
            )
        return "SEALED"
    except psycopg.Error as error:
        return f"{error.sqlstate} {str(error).splitlines()[0]}"


def _member_location(db: dict[str, str], index_id: str, member: str) -> tuple[str, str, str, Any]:
    """(document ID, stored raw_uri, approved key) of a member, and a new run of the job."""
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        doc, uri = conn.execute(
            "SELECT d.document_id, d.raw_uri FROM rag.chunk_sets s JOIN rag.documents d"
            " USING (document_id) WHERE s.chunk_set_id = %s",
            (member,),
        ).fetchone()
        key = conn.execute(
            "SELECT e ->> 'input_ref' FROM rag.seal_approvals a,"
            " jsonb_array_elements(a.documents) e"
            " WHERE a.index_id = %s AND e ->> 'document_id' = %s",
            (index_id, doc),
        ).fetchone()[0]
    return doc, uri, key, _rerun(db, index_id)


def _forged_run(db: dict[str, str], manifest_uri: str, sha: str | None = None) -> Any:
    """A run row the ELT role writes itself (it may), naming ``manifest_uri``."""
    from sarag.storage.postgres import connect

    run = uuid.uuid4()
    with connect(db["rag"]) as conn:
        conn.execute(
            "INSERT INTO rag.ingestion_runs (run_id, status, manifest_uri, manifest_sha256,"
            " pipeline_config_hash, index_id) SELECT %s, 'RUNNING', %s, coalesce(%s,"
            " manifest_sha256), pipeline_config_hash, index_id FROM rag.ingestion_runs"
            " ORDER BY started_at LIMIT 1",
            (run, manifest_uri, sha),
        )
    return run


def _relocate(db: dict[str, str], doc: str, uri: str) -> str:
    return _try(
        db["rag"], "UPDATE rag.documents SET raw_uri = %s WHERE document_id = %s", (uri, doc)
    )


# new raw_uri of a member from (store root, approved key); each one names another object
LOCATION_CHANGES: dict[str, Callable[[str, str], str]] = {
    "extra directory before the key": lambda root, key: f"{root}/archive/{key}",
    "several extra directories": lambda root, key: f"{root}/a/b/c/{key}",
    "empty segment before the key": lambda root, key: f"{root}//{key}",
    "percent-encoded segment before the key": lambda root, key: f"{root}/%2E%2E/{key}",
    "same basename, other directory": lambda root, key: f"{root}/raw/other/{key.rsplit('/', 1)[1]}",
    "key without its first directory": lambda root, key: f"{root}/{key.split('/', 1)[1]}",
    "near-identical key": lambda root, key: f"{root}/{key.replace('.', '-', 1)}",
    "key with a trailing slash": lambda root, key: f"{root}/{key}/",
    "key with its slashes percent-encoded": lambda root, key: f"{root}/{key.replace('/', '%2F')}",
    "key in another case": lambda root, key: f"{root}/{key.swapcase()}",
    "key with a Unicode look-alike": lambda root, key: f"{root}/{key.replace('a', 'а', 1)}",
    "same key, root spelled decoded": lambda root, key: f"{unquote(root)}/{key}",
    "same key in another store": lambda root, key: f"gs://sl-raw/{key}",
    "relative location": lambda root, key: key,
    "empty location": lambda root, key: "",
    "not a URI": lambda root, key: "no uri at all",
}


def test_the_seal_compares_the_whole_object_key_with_the_approved_key(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A local store whose directory has Unicode, a space, '%' and '#' (the file: URI encodes them):
    the job's locations are <root>/<approved key>. The ELT role rewrites a member's raw_uri so
    that it still ends with the approved key, or names a near one, and seals itself: each one is
    refused and nothing is sealed. The store root comes from the run that read the signed manifest:
    no run, a run of other manifest bytes or a run whose manifest is not at the signed key is no
    approved run (0008); a run whose manifest lies below a prefix gives a local root the members
    are not under. The approved locations seal, with the run, and are served."""
    from sarag.app.pg_rag import PgRag
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    store = tmp_path / "kho Đồ án %41 #1"
    sets = _building(db, store, "ix")
    doc, uri, key, run = _member_location(db, "ix", sets[0])
    with connect(db["admin"]) as conn:
        manifest_uri = conn.execute(
            "SELECT manifest_uri FROM rag.ingestion_runs WHERE run_id = %s", (run,)
        ).fetchone()[0]
    root = manifest_uri[: -len(MK) - 1]
    assert manifest_uri == f"{root}/{MK}" and uri == f"{root}/{key}"
    assert "%25" in root and "%23" in root and "%C4%90" in root  # encoded by the store, once
    for name, change in LOCATION_CHANGES.items():
        assert _relocate(db, doc, change(root, key)) == "allowed", name
        assert _seal_run(db, "ix", sets, run) == "SL403 DENY_APPROVAL_SCOPE", name
        assert _state(db, "ix") == ("BUILDING", None, None, 0), name
    assert _relocate(db, doc, uri) == "allowed"
    no_root = {  # no approved run (0008), or a local root the members are not under
        "no run": (None, "DENY_APPROVAL_RUN"),
        "a run of other manifest bytes": (
            _forged_run(db, manifest_uri, "f" * 64),
            "DENY_APPROVAL_RUN",
        ),
        "a run whose manifest is not at the signed key": (
            _forged_run(db, f"{root}/raw/manifests/other.json"),
            "DENY_APPROVAL_RUN",
        ),
        "a run whose manifest is below the signed key": (
            _forged_run(db, f"{root}/archive/{MK}"),
            "DENY_APPROVAL_SCOPE",
        ),
        "a run outside any store": (
            _forged_run(db, f"https://example.org/{MK}"),
            "DENY_APPROVAL_RUN",
        ),
    }
    for name, (other, code) in no_root.items():
        assert _seal_run(db, "ix", sets, other) == f"SL403 {code}", name
        assert _state(db, "ix") == ("BUILDING", None, None, 0), name
    assert _seal_run(db, "ix", sets, run) == "SEALED"
    assert PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())["action"] == "ANSWER"
    with connect(db["admin"]) as conn:
        assert conn.execute(
            "SELECT bool_and(d.raw_uri = %s::text || '/' || (e ->> 'input_ref'))"
            " FROM rag.index_members m"
            " JOIN rag.chunk_sets s USING (chunk_set_id) JOIN rag.documents d USING (document_id)"
            " JOIN rag.seal_approvals a ON a.index_id = m.index_id"
            " CROSS JOIN LATERAL jsonb_array_elements(a.documents) e"
            " WHERE m.index_id = 'ix' AND e ->> 'document_id' = d.document_id",
            (root,),
        ).fetchone() == (True,)


class _GcsObject:
    """The parts of google.cloud.storage.Blob the GCS blob store uses."""

    def __init__(self, objects: dict[str, bytes], key: str) -> None:
        self.objects, self.key = objects, key
        self.generation = 1

    @property
    def size(self) -> int:
        return len(self.objects[self.key])

    def download_as_bytes(self, if_generation_match: int | None = None) -> bytes:
        return self.objects[self.key]

    def exists(self) -> bool:
        return self.key in self.objects


class _GcsBucket:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def blob(self, key: str) -> _GcsObject:
        return _GcsObject(self.objects, key)

    def get_blob(self, key: str) -> _GcsObject | None:
        return _GcsObject(self.objects, key) if key in self.objects else None


class _GcsClient:
    def __init__(self) -> None:
        self.buckets: dict[str, _GcsBucket] = {}

    def bucket(self, name: str) -> _GcsBucket:
        return self.buckets.setdefault(name, _GcsBucket())


def test_a_gcs_store_seals_exactly_the_approved_object_keys(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The input in a GCS bucket (a mocked client behind the real GcsBlobStore), with keys several
    directories deep: the job's locations are gs://<bucket>/<approved key>. A key with another
    prefix in the same bucket, an empty segment, a shorter key or another bucket is refused, also
    with a run the ELT role writes for a manifest below a prefix (a bucket name has no '/', so
    gs://<bucket>/<prefix> is no store root). The approved keys seal and are served."""
    from sarag.adapters.blobstore import GcsBlobStore, LocalBlobStore
    from sarag.app.pg_rag import PgRag
    from sarag.jobs.admission import AdmissionDenied, ApprovalPolicy
    from sarag.jobs.elt import run_elt
    from sarag.pipeline.embedding import make_embedder
    from sarag.storage.postgres import RagRepository, connect

    db = _roles(synth_db)
    ns = "raw/dev-synthetic-phase7/"
    deep = {
        **MANIFEST,
        "documents": [
            {**d, "raw_key": d["raw_key"].replace(ns, ns + "x/y-2/")} for d in MANIFEST["documents"]
        ],
    }
    client = _GcsClient()
    bucket = client.bucket("sl-raw-dev")
    for d in deep["documents"]:
        bucket.objects[d["raw_key"]] = (SYN / "html" / f"{d['document_id']}.html").read_bytes()
    bucket.objects[MK] = manifest_bytes(deep)
    approve(db["approver"], deep, ns, index_id="ix", manifest_key=MK)
    allow = allowlist_for(deep, ns, index_id="ix", manifest_key=MK)
    calls = {"n": 0}
    real = ApprovalPolicy(allow)

    class ExpireAtCommit(ApprovalPolicy):  # leaves the index BUILDING, as _building does
        def assert_active(self) -> None:
            calls["n"] += 1
            if calls["n"] > 1 + len(deep["documents"]):
                raise AdmissionDenied("DENY_EXPIRED")
            real.assert_active()

    with connect(db["rag"]) as conn:
        result = run_elt(
            store=LocalBlobStore(tmp_path),
            raw_store=GcsBlobStore("sl-raw-dev", client=client),
            repo=RagRepository(conn),
            manifest_key=MK,
            config=CFG,
            embedder=make_embedder(CFG.embedding, {}),
            index_id="ix",
            allowlist=allow,
            policy=ExpireAtCommit(allow),
            log=lambda *a, **k: None,
        )
    assert result.stopped == "DENY_EXPIRED" and result.index_state is None
    sets = _sets_of(db)
    doc, uri, key, run = _member_location(db, "ix", sets[0])
    assert key.startswith(ns + "x/y-2/") and uri == f"gs://sl-raw-dev/{key}"
    changes = {
        "extra directory in the same bucket": f"gs://sl-raw-dev/archive/{key}",
        "empty segment": f"gs://sl-raw-dev//{key}",
        "key without its deepest directory": f"gs://sl-raw-dev/{key.replace('x/y-2/', 'x/')}",
        "another bucket": f"gs://sl-raw-other/{key}",
        "bucket name in another case": f"gs://SL-RAW-DEV/{key}",
    }
    for name, new in changes.items():
        assert _relocate(db, doc, new) == "allowed", name
        assert _seal_run(db, "ix", sets, run) == "SL403 DENY_APPROVAL_SCOPE", name
        assert _state(db, "ix") == ("BUILDING", None, None, 0), name
    # the same extra prefix on the run's manifest and the member: no store root, still refused
    assert _relocate(db, doc, f"gs://sl-raw-dev/archive/{key}") == "allowed"
    below = _forged_run(db, f"gs://sl-raw-dev/archive/{MK}")
    assert _seal_run(db, "ix", sets, below) == "SL403 DENY_APPROVAL_RUN"
    assert _state(db, "ix") == ("BUILDING", None, None, 0)
    assert _relocate(db, doc, uri) == "allowed"
    assert _seal_run(db, "ix", sets, run) == "SEALED"
    assert PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())["action"] == "ANSWER"


# ==== F1-D round 6: every seal names the approved build's run, which keeps its identity ===========
def _run_of(db: dict[str, str], index_id: str) -> Any:
    """The first run of the job for ``index_id``."""
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        return conn.execute(
            "SELECT run_id FROM rag.ingestion_runs WHERE index_id = %s ORDER BY started_at LIMIT 1",
            (index_id,),
        ).fetchone()[0]


def _finish(db: dict[str, str], run: Any, status: str) -> str:
    """The job's finish_run, by the ELT role (``_try`` outcome)."""
    return _try(
        db["rag"],
        "UPDATE rag.ingestion_runs SET status = %s, finished_at = now() WHERE run_id = %s",
        (status, run),
    )


def test_every_seal_names_a_running_run_of_the_approved_build(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The ELT role seals index ix itself (approved, its chunk sets built) naming a run that is not
    the approved build of ix still in progress: none, an unknown ID, a run of another index with the
    same manifest digest (also the run that sealed index ix-a) or of no index, of another pipeline
    configuration, of other manifest bytes, with its manifest at another key or outside a store, or
    a finished run. Each one is refused, with the members and with an empty member set, and leaves
    ix BUILDING without members or digests. A new RUNNING run of the job seals the empty member set
    of another approved index, and the members of ix, which are served and name that run."""
    from sarag.app.pg_rag import PgRag
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix-a").index_state == "SEALED"
    sets = _building(db, tmp_path, "ix")
    with connect(db["admin"]) as conn:
        manifest_uri = conn.execute(
            "SELECT manifest_uri FROM rag.ingestion_runs WHERE run_id = %s", (_run_of(db, "ix"),)
        ).fetchone()[0]
    succeeded = _rerun(db, "ix")
    assert _finish(db, succeeded, "SUCCEEDED") == "allowed"
    runs = {
        "no run": None,
        "a run ID nothing has": uuid.uuid4(),
        "a run of another index, same manifest digest": _rerun(db, "ix-other"),
        "the run that sealed index ix-a": _run_of(db, "ix-a"),
        "a run of no index": _rerun(db, None),
        "a run of another pipeline configuration": _rerun(db, "ix", pipeline_config_hash="d" * 64),
        "a run of other manifest bytes": _rerun(db, "ix", manifest_sha256="f" * 64),
        "a run whose manifest is at another key": _rerun(
            db, "ix", manifest_uri=manifest_uri.replace(MK, "raw/manifests/other.json")
        ),
        "a run outside any store": _rerun(db, "ix", manifest_uri=f"https://example.org/{MK}"),
        "the stopped job's run (FAILED)": _run_of(db, "ix"),
        "a finished run (SUCCEEDED)": succeeded,
    }
    for name, run in runs.items():
        for members in (sets, []):
            outcome = _seal_run(db, "ix", members, run)
            assert outcome == "SL403 DENY_APPROVAL_RUN", (name, len(members))
            assert _state(db, "ix") == ("BUILDING", None, None, 0), (name, len(members))
    # an empty member set: the approval and a running run of that index, nothing less
    _authority(db, "ix-empty")
    _create(db, "ix-empty", _index_row(db, "ix"))
    assert _seal_run(db, "ix-empty", [], _rerun(db, "ix")) == "SL403 DENY_APPROVAL_RUN"
    assert _seal_run(db, "ix-empty", [], _rerun(db, "ix-empty")) == "SEALED"
    assert _state(db, "ix-empty")[0] == "SEALED"
    run = _rerun(db, "ix")
    assert _seal_run(db, "ix", sets, run) == "SEALED"
    assert PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())["action"] == "ANSWER"
    with connect(db["admin"]) as conn:
        named = conn.execute(
            "SELECT array_agg(DISTINCT added_run) FROM rag.index_members WHERE index_id = 'ix'"
        ).fetchone()[0]
    assert named == [run]


def test_a_run_keeps_its_identity_and_finishes_once(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The ELT role writes runs (the job does), but a run starts RUNNING, never changes its index,
    manifest, configuration, start or ID, finishes once with its time and then stays as it is, and
    the run a sealed index names cannot be deleted: the run the seal compared is the run the ledger
    names. The lifecycle is a trigger, so it holds for the owner as well."""
    from sarag.app.pg_rag import PgRag
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix").index_state == "SEALED"
    sealed = _run_of(db, "ix")
    with connect(db["admin"]) as conn:
        assert conn.execute(
            "SELECT status, (SELECT array_agg(DISTINCT added_run) FROM rag.index_members"
            " WHERE index_id = 'ix') FROM rag.ingestion_runs WHERE run_id = %s",
            (sealed,),
        ).fetchone() == ("SUCCEEDED", [sealed])
    identity = {
        "index": "index_id = 'ix-other'",
        "no index": "index_id = NULL",
        "configuration": "pipeline_config_hash = repeat('d', 64)",
        "manifest digest": "manifest_sha256 = repeat('f', 64)",
        "manifest location": "manifest_uri = 'https://example.org/x.json'",
        "start": "started_at = started_at - interval '1 day'",
        "run ID": "run_id = gen_random_uuid()",
    }
    running = _rerun(db, "ix-b")
    for run in (sealed, running):
        for name, change in identity.items():
            sql = f"UPDATE rag.ingestion_runs SET {change} WHERE run_id = %s"
            assert _try(db["rag"], sql, (run,)) == "23514", name
    finished = {
        "reopened": "status = 'RUNNING', finished_at = NULL",
        "another outcome": "status = 'FAILED'",
        "another finish time": "finished_at = now()",
        "other counts": "counts = '{}'",
    }
    for name, change in finished.items():
        sql = f"UPDATE rag.ingestion_runs SET {change} WHERE run_id = %s"
        assert _try(db["rag"], sql, (sealed,)) == "23514", name
    assert _try(db["rag"], "DELETE FROM rag.ingestion_runs WHERE run_id = %s", (sealed,)) == "23514"
    born_finished = (
        "INSERT INTO rag.ingestion_runs (run_id, status, manifest_uri, manifest_sha256,"
        " pipeline_config_hash, index_id, finished_at) SELECT gen_random_uuid(), 'SUCCEEDED',"
        " manifest_uri, manifest_sha256, pipeline_config_hash, 'ix-b', now()"
        " FROM rag.ingestion_runs WHERE run_id = %s"
    )
    assert _try(db["rag"], born_finished, (sealed,)) == "23514"
    no_time = "UPDATE rag.ingestion_runs SET status = 'SUCCEEDED' WHERE run_id = %s"
    assert _try(db["rag"], no_time, (running,)) == "23514"
    assert _finish(db, running, "PARTIAL") == "allowed"
    assert _finish(db, running, "SUCCEEDED") == "23514"
    owner = "UPDATE rag.ingestion_runs SET index_id = 'ix-other' WHERE run_id = %s"
    assert _try(db["admin"], owner, (sealed,)) == "23514"
    assert PgRag(db["reader"], "ix", CFG).ask(Q_ONE, uuid.uuid4())["action"] == "ANSWER"


def test_the_seal_holds_the_run_it_names(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The seal locks the run with the content, before any check: the ELT role finishing the run in
    a transaction open when the seal starts makes the seal wait, then refuse the finished run; an
    approval that closes during that wait does not seal; deleting the run while the seal is not
    committed waits and is refused once the sealed index names it. The job finishes its run after
    the seal as before."""
    import psycopg

    db = _roles(synth_db)
    sets = _building(db, tmp_path, "ix")
    run = _rerun(db, "ix")
    holder = psycopg.connect(db["rag"])
    holder.execute(
        "UPDATE rag.ingestion_runs SET status = 'FAILED', finished_at = now() WHERE run_id = %s",
        (run,),
    )
    out: dict[str, str] = {}
    t = threading.Thread(target=lambda: out.update(seal=_seal_run(db, "ix", sets, run)))
    t.start()
    time.sleep(1.0)
    assert t.is_alive(), "the seal waits for the run"
    holder.commit()
    holder.close()
    t.join(30)
    assert out["seal"] == "SL403 DENY_APPROVAL_RUN"
    assert _state(db, "ix") == ("BUILDING", None, None, 0)

    run = _rerun(db, "ix")
    sealer = psycopg.connect(db["rag"])
    assert sealer.execute(SEAL_IX, ("ix", "ix", sets, run)).fetchone() == ("SEALED",)
    delete = "DELETE FROM rag.ingestion_runs WHERE run_id = %s"
    t = threading.Thread(target=lambda: out.update(delete=_try(db["rag"], delete, (run,))))
    t.start()
    time.sleep(1.0)
    assert t.is_alive(), "the delete waits for the seal"
    sealer.commit()
    sealer.close()
    t.join(30)
    assert out["delete"] == "23514"
    assert _state(db, "ix")[0] == "SEALED"
    assert _finish(db, run, "SUCCEEDED") == "allowed"

    _elt(db, tmp_path, "iy", approved=False)  # BUILDING, the approval recorded below
    from sarag.storage.postgres import connect

    with connect(db["admin"]) as conn:
        closes = conn.execute("SELECT clock_timestamp() + interval '2 s'").fetchone()[0]
    row = _authority(db, "iy", capture=True)
    assert _record(db["approver"], {**row, "not_after": closes}) == "allowed"
    run = _rerun(db, "iy")
    holder = psycopg.connect(db["rag"])
    holder.execute("SELECT 1 FROM rag.ingestion_runs WHERE run_id = %s FOR UPDATE", (run,))
    t = threading.Thread(target=lambda: out.update(seal=_seal_run(db, "iy", sets, run)))
    t.start()
    time.sleep(3.0)  # the window closes while the seal waits for the run
    assert t.is_alive(), "the seal waits for the run"
    holder.rollback()
    holder.close()
    t.join(30)
    assert out["seal"] == "SL403 DENY_EXPIRED"
    assert _state(db, "iy") == ("BUILDING", None, None, 0)


def test_a_retry_seals_with_its_own_run_and_a_repeat_is_reused(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The job stopped before its seal (its run FAILED) is run again: the retry starts its own run,
    seals with it (the members name it, not the stopped run) and finishes it SUCCEEDED; one more
    retry of the same member set is REUSED."""
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    _building(db, tmp_path, "ix")
    stopped = _run_of(db, "ix")
    retry = _elt(db, tmp_path, "ix", approved=False)
    assert retry.index_state == "SEALED"
    with connect(db["admin"]) as conn:
        named = conn.execute(
            "SELECT array_agg(DISTINCT added_run) FROM rag.index_members WHERE index_id = 'ix'"
        ).fetchone()[0]
        status = dict(
            conn.execute("SELECT run_id, status FROM rag.ingestion_runs WHERE index_id = 'ix'")
        )
    assert named == [uuid.UUID(retry.run_id)]
    assert status == {stopped: "FAILED", uuid.UUID(retry.run_id): "SUCCEEDED"}
    assert _elt(db, tmp_path, "ix", approved=False).index_state == "REUSED"


def test_an_approval_record_holds_every_verified_field(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The database refuses a record (even from the approver role) without the verified binding
    and build, with a field missing, NULL or of another type, disagreeing with its own columns, or
    listing a document twice; the ELT role writes none."""
    db = _roles(synth_db)
    _building(db, tmp_path, "ix", approved=False)
    row = _authority(db, "ix", capture=True)
    doc = row["documents"][0]
    no_mime = {k: v for k, v in doc.items() if k != "mime"}
    bad = {
        "without binding": {k: v for k, v in row.items() if k != "binding"},
        "without build": {k: v for k, v in row.items() if k != "build"},
        "binding field missing": {
            **row,
            "binding": {k: v for k, v in row["binding"].items() if k != "model_key"},
        },
        "binding field NULL": {**row, "binding": {**row["binding"], "namespace": None}},
        "binding epoch as text": {**row, "binding": {**row["binding"], "approval_epoch": "1"}},
        "binding of another allowlist": {
            **row,
            "binding": {**row["binding"], "allowlist_id": "other"},
        },
        "binding of another epoch": {**row, "binding": {**row["binding"], "approval_epoch": 2}},
        "build without embedding": {**row, "build": {"chunking": row["build"]["chunking"]}},
        "document field missing": {**row, "documents": [no_mime]},
        "document digest NULL": {**row, "documents": [{**doc, "sha256": None}]},
        "document title missing": {
            **row,
            "documents": [{k: v for k, v in doc.items() if k != "title"}],
        },
        "document metadata not an object": {**row, "documents": [{**doc, "metadata": []}]},
        "document listed twice": {**row, "documents": [doc, doc]},
    }
    for n, (name, record) in enumerate(bad.items()):
        assert _record(db["approver"], {**record, "allowlist_sha256": f"{n:064x}"}) == "23514", name
    assert _approvals(db) == 0
    assert _record(db["rag"], row) == "42501"
    assert _record(db["approver"], row) == "allowed"


def test_the_authority_lists_only_what_the_job_may_admit(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """The recorded documents carry the manifest's title, URL and metadata and the approved parser;
    a manifest that lists one document ID twice (which listing would be served?) is refused with
    nothing recorded, even when the signed approval binds exactly those bytes."""
    from elt_allowlist import KEYS, manifest_bytes, payload_for, signed
    from sarag.jobs.admission import AdmissionDenied
    from sarag.jobs.approve import approve_seal
    from sarag.storage.postgres import connect

    db = _roles(synth_db)
    row = _authority(db, "ix", capture=True)
    listed = {d["document_id"]: d for d in MANIFEST["documents"]}
    for doc in row["documents"]:
        source = listed[doc["document_id"]]
        assert (doc["title"], doc["source_url"], doc["input_ref"]) == (
            source.get("title"),
            source.get("url"),
            source["raw_key"],
        )
        assert doc["parser_key"] == row["binding"]["parsers"][doc["mime"]]
    twice = {**MANIFEST, "documents": [*MANIFEST["documents"], MANIFEST["documents"][0]]}
    data = manifest_bytes(twice)
    payload = payload_for(
        MANIFEST, "raw/dev-synthetic-phase7/", index_id="ix", manifest_key=MK, data=data
    )
    with connect(db["approver"]) as conn, pytest.raises(AdmissionDenied) as denied:
        approve_seal(
            conn,
            allowlist_bytes=signed(payload),
            keys=KEYS,
            manifest_bytes=data,
            manifest_key=MK,
            config=CFG,
            index_id="ix",
        )
    assert denied.value.code == "DENY_MANIFEST_FIELDS"
    assert _approvals(db) == 0


def test_approvals_recorded_before_0006_no_longer_seal(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """A record of the 0005 shape (digest, scope of ID/digest/edition) gives no binding to compare:
    after the upgrade it seals nothing and the authority does not count it as recorded; a fresh
    approval of the same index seals."""
    import shutil

    from elt_allowlist import KEYS, payload_for, signed
    from sarag.jobs.admission import AdmissionDenied, verify_allowlist
    from sarag.storage.postgres import MIGRATIONS_DIR, bootstrap_runtime_roles, connect, migrate

    first = tmp_path / "first"
    first.mkdir()
    for path in sorted(MIGRATIONS_DIR.glob("*.sql"))[:5]:
        shutil.copyfile(path, first / path.name)
    with connect(synth_db["migrator"]) as conn:
        conn.execute("CREATE TABLE public.web_schema_migrations (name text PRIMARY KEY)")
    migrate(synth_db["migrator"], first)
    sfx = synth_db["suffix"]
    bootstrap_runtime_roles(
        synth_db["migrator"],
        app_password="pw-app",
        rag_password="pw-rag",
        app_role=f"sl_tapp_{sfx}",
        rag_role=f"sl_trag_{sfx}",
        reader_role=f"sl_treader_{sfx}",
        reader_password="pw-reader",
        approver_role=f"sl_tapprover_{sfx}",
        approver_password="pw-approver",
    )
    db = synth_db
    work = tmp_path / "work"
    work.mkdir()
    sets = _building(db, work, "ix", approved=False)
    raw = signed(payload_for(MANIFEST, "raw/dev-synthetic-phase7/", index_id="ix", manifest_key=MK))
    verified = verify_allowlist(raw, KEYS, corpus_label=MANIFEST["corpus_label"])
    p = verified.payload
    with connect(db["admin"]) as conn:
        digest, documents = conn.execute(
            "SELECT i.binding_sha256, (SELECT jsonb_agg(jsonb_build_object('document_id',"
            " s.document_id, 'sha256', s.source_sha256, 'edition', s.edition))"
            " FROM rag.chunk_sets s WHERE s.chunk_set_id = ANY(%s))"
            " FROM rag.indexes i WHERE i.index_id = 'ix'",
            (sets,),
        ).fetchone()
    with connect(db["approver"]) as conn:  # what the 0005 authority recorded
        conn.execute(
            "INSERT INTO rag.seal_approvals (index_id, binding_sha256, allowlist_id,"
            " approval_epoch, allowlist_sha256, key_id, not_before, not_after, documents)"
            " VALUES ('ix', %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                digest,
                p.allowlist_id,
                p.approval_epoch,
                verified.digest,
                verified.key_id,
                p.issued_at,
                p.expires_at,
                json.dumps(documents),
            ),
        )
    assert migrate(db["migrator"]) == [
        "0006_seal_binding_verification.sql",
        "0007_exact_object_key.sql",
        "0008_seal_run_binding.sql",
    ]
    assert _seal_error(db, "ix", sets) == "SL403 DENY_APPROVAL_MISSING"
    with pytest.raises(AdmissionDenied) as denied:
        _authority(db, "ix", raw=raw)
    assert denied.value.code == "DENY_APPROVAL_OUTDATED"
    assert _state(db, "ix") == ("BUILDING", None, None, 0)
    assert _authority(db, "ix").recorded  # re-signed: a new record with what was verified
    assert _seal_error(db, "ix", sets) == "SEALED"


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


def test_an_empty_rag_dependency_set_stays_bound_to_its_index(
    synth_db: dict[str, str],  # noqa: F811
    tmp_path: Path,
) -> None:
    """F2-C: a RAG answer without evidence (abstention before any model call) records the index
    reference with its empty set; as history it is used under that index only; [] without an
    index is a direct-provider answer; the provenance endpoint answers an empty set with the
    index it serves, so the BFF can tell a cutover."""
    from sarag.app.pg_rag import PgRag

    db = _roles(synth_db)
    assert _elt(db, tmp_path, "ix").index_state == "SEALED"
    rag = PgRag(db["reader"], "ix", CFG)
    rag.warm()

    class NoEvidence(PgRag):
        def _retrieve(self, query: str) -> Any:
            outcome, pack, titles, weight, diagnostics = super()._retrieve(query)
            from sarag.pipeline.context import ContextPack

            return outcome, ContextPack([], pack.tokens, pack.dropped), titles, weight, diagnostics

    empty = NoEvidence(db["reader"], "ix", CFG)
    llm = ScriptedLLM()
    out = empty.answer(Q_ONE, [], GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert not llm.calls and out["action"] == "ABSTAIN" and out["reason_code"] == "NO_EVIDENCE"
    assert out["provenance"] == {"index_id": "ix", "index_ref": rag.index_ref, "documents": []}
    assert out["usage"]["input_tokens"] == 0
    other = "ix-old@" + "0" * 64
    history = [
        {"role": "user", "content": "Q-OTHER"},
        {"role": "assistant", "content": "EMPTY-OTHER-INDEX", "sources": (), "index": other},
        {"role": "user", "content": "Q-SAME"},
        {"role": "assistant", "content": "EMPTY-SAME-INDEX", "sources": (), "index": rag.index_ref},
        {"role": "user", "content": "Q-DIRECT"},
        {"role": "assistant", "content": "DIRECT-ANSWER", "sources": ()},
    ]
    llm = ScriptedLLM()
    rag.answer(Q_ONE, history, GroundedGenerator(llm), 20_000, uuid.uuid4())
    prompt = llm.calls[0].prompt
    assert "EMPTY-OTHER-INDEX" not in prompt and "Q-OTHER" not in prompt
    for kept in ("Q-SAME", "EMPTY-SAME-INDEX", "Q-DIRECT", "DIRECT-ANSWER"):
        assert kept in prompt, kept
    c = _client(rag)
    for index, expected in ((rag.index_ref, rag.index_ref), (other, rag.index_ref)):
        r = c.post(
            "/api/v1/provenance",
            json={"index": index, "documents": []},
            headers={"Authorization": _token()},
        )
        assert r.status_code == 200 and r.json() == {"index_ref": expected, "admitted": []}
