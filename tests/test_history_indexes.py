"""Stored answers across a corpus cutover (``sarag.app.history_indexes``): an earlier index confirms
the sources of its own answers, under its policy AND the policy in force, and does nothing else.

The served index and the earlier one are in two databases, as in production. PostgreSQL + pgvector
only (skipped without ``SARAG_TEST_RAG_ADMIN_URL``), except the configuration tests. Synthetic
fixtures, no network."""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import test_phase9c_focused as f2
from sarag.app.generation import GroundedGenerator
from sarag.app.history_indexes import HistoryIndex, HistoryIndexes, configured_history
from sarag.app.http import ApiSettings, _preload, create_app
from sarag.app.replay import InMemoryReplayStore
from sarag.domain.answer.llm import ExtractiveTestLLM
from test_phase7_synthetic import synth_db  # noqa: F401  (fixture)

needs_db = pytest.mark.skipif(not f2.ADMIN_URL, reason="needs SARAG_TEST_RAG_ADMIN_URL")
A, B = "SYN-DOC-AURORA-CALL", "SYN-DOC-LANTERN-CALL"
REF = "sl-old@" + "a" * 64


@pytest.fixture
def two(synth_db: dict[str, str], tmp_path: Path) -> Iterator[dict[str, Any]]:  # noqa: F811
    """old: database of the earlier snapshot (index ``ix``); new: another database, serving
    ``ix2``."""
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from sarag.app.pg_rag import PgRag

    old = f2._roles(synth_db)
    assert f2._elt(old, tmp_path, "ix").index_state == "SEALED"
    name = old["name"] + "_new"
    with psycopg.connect(f2.ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}" OWNER sl_migrator TEMPLATE "{old["name"]}"')
    try:
        new = {
            k: make_conninfo(**{**conninfo_to_dict(v), "dbname": name})
            for k, v in old.items()
            if k not in ("name", "suffix")
        }
        assert f2._elt(new, tmp_path, "ix2").index_state == "SEALED"
        before = PgRag(old["reader"], "ix", f2.CFG)
        before.warm()
        served = PgRag(new["reader"], "ix2", f2.CFG)
        served.warm()
        assert before.index_ref and served.index_ref and before.index_ref != served.index_ref
        yield {"old": old, "new": new, "ref": before.index_ref, "served": served, "before": before}
    finally:
        with psycopg.connect(f2.ADMIN_URL, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _history(two: dict[str, Any], ref: str | None = None, **kw: Any) -> HistoryIndexes:
    index_id, identity = (ref or two["ref"]).split("@")
    index = HistoryIndex(two["old"]["reader"], index_id, identity, **kw)
    return HistoryIndexes([index], two["served"])


def _client(two: dict[str, Any], history: HistoryIndexes | None) -> TestClient:
    api = ApiSettings(
        demo_enabled=True,
        assertion_key=f2.KEY.decode(),
        testers=(f2.TESTER,),
        rag_backend="postgres",
    )
    return TestClient(
        create_app(
            api,
            pg=two["served"],
            generator=GroundedGenerator(ExtractiveTestLLM()),
            replay=InMemoryReplayStore(),
            history=history,
        )
    )


def _check(c: TestClient, index: str, docs: list[str]) -> Any:
    return c.post(
        "/api/v1/provenance",
        json={"index": index, "documents": docs},
        headers={"Authorization": f2._token()},
    )


def _revoke(url: str, kind: str, value: str) -> None:
    from sarag.storage.postgres import connect

    with connect(url) as conn:
        conn.execute(
            "INSERT INTO rag.approval_revocations (kind, value) VALUES (%s, %s)", (kind, value)
        )


@needs_db
def test_an_earlier_answer_is_confirmed_for_its_own_index_only(two: dict[str, Any]) -> None:
    c, ref, served = _client(two, _history(two)), two["ref"], two["served"].index_ref
    # What the previous API answered for the same request, the new one answers now.
    assert two["before"].admitted_documents(ref, [A, B]) == [A, B]
    r = _check(c, ref, [B, A, "NOT-IN-INDEX"])
    assert r.status_code == 200 and r.json() == {"index_ref": ref, "admitted": [A, B]}
    assert _check(c, ref, []).json() == {"index_ref": ref, "admitted": []}  # an abstention
    assert _check(c, served, [A]).json() == {"index_ref": served, "admitted": [A]}
    # Same name with another identity, or an index nobody configured: nothing is confirmed.
    for foreign in ("ix@" + "0" * 64, "never-served@" + "0" * 64):
        assert _check(c, foreign, [A]).json() == {"index_ref": served, "admitted": []}
    # Without configuration: the behaviour before (withheld by the BFF).
    assert _check(_client(two, None), ref, [A]).json() == {"index_ref": served, "admitted": []}
    body = {"index": ref, "documents": [A]}
    assert c.post("/api/v1/provenance", json=body).status_code == 401


@needs_db
@pytest.mark.parametrize("where", ["old", "new"])
def test_a_source_revoked_in_either_database_is_not_confirmed(
    two: dict[str, Any], where: str
) -> None:
    c = _client(two, _history(two))
    assert _check(c, two["ref"], [A, B]).json()["admitted"] == [A, B]
    f2._admission(two[where]["admin"], [B], "REJECTED")  # while the API is running
    assert _check(c, two["ref"], [A, B]).json()["admitted"] == [A]


@needs_db
@pytest.mark.parametrize("where", ["old", "new"])
@pytest.mark.parametrize("kind", ["EPOCH_FLOOR", "ALLOWLIST"])
def test_a_revoked_approval_fails_closed(two: dict[str, Any], where: str, kind: str) -> None:
    from sarag.storage.postgres import PgIndexSearch, connect

    c = _client(two, _history(two))
    assert _check(c, two["ref"], [A]).status_code == 200
    with connect(two["old"]["reader"]) as conn:
        allowlist = str(PgIndexSearch(conn, "ix").binding["allowlist_id"])
    _revoke(two[where]["admin"], kind, "99" if kind == "EPOCH_FLOOR" else allowlist)
    r = _check(c, two["ref"], [A])
    assert r.status_code == 503 and "admitted" not in r.text


@needs_db
def test_the_earlier_index_takes_no_part_in_a_new_answer(two: dict[str, Any]) -> None:
    """No connection to it for a question; its answers do not enter the prompt; no search here."""
    opened: list[str] = []

    def connect(url: str) -> Any:
        from sarag.storage.postgres import connect as real

        opened.append(url)
        return real(url)

    history = _history(two, connect=connect)
    c = _client(two, history)
    llm = f2.ScriptedLLM()
    turns = [
        {"role": "user", "content": "Q-OLD"},
        f2._turn(two["before"], "OLD-INDEX-CANARY", [A, B]),
    ]
    out = two["served"].answer(f2.Q_ONE, turns, GroundedGenerator(llm), 20_000, uuid.uuid4())
    assert out["provenance"]["index_ref"] == two["served"].index_ref
    assert "OLD-INDEX-CANARY" not in llm.calls[0].prompt and "Q-OLD" not in llm.calls[0].prompt
    r = f2._answer(c, {"query": f2.Q_ONE, "history": []})
    assert r.status_code == 200
    assert r.json()["provenance"]["index_ref"] == two["served"].index_ref
    assert opened == []
    assert _check(c, two["ref"], [A]).json()["admitted"] == [A] and len(opened) == 1
    public = {n for t in (HistoryIndex, HistoryIndexes) for n in vars(t) if n[0] != "_"}
    assert public == {"warm", "admitted", "admitted_documents"}


@needs_db
def test_an_unusable_earlier_index_never_stops_the_service(two: dict[str, Any]) -> None:
    def down(_: str) -> Any:
        raise OSError("connection refused")

    for history in (_history(two, connect=down), _history(two, "ix@" + "0" * 64)):
        ref = next(iter(history._by_ref))
        readiness = _preload(two["served"], history=history)
        for _ in range(200):
            if readiness.state != "loading":
                break
            time.sleep(0.05)
        assert readiness.state == "ready"
        c = _client(two, history)
        assert _check(c, ref, [A]).status_code == 503
        assert f2._answer(c, {"query": f2.Q_ONE, "history": []}).status_code == 200


@needs_db
def test_the_earlier_connection_is_read_only_and_reopens(two: dict[str, Any]) -> None:
    import psycopg

    conns: list[Any] = []

    def connect(_: str) -> Any:
        from sarag.storage.postgres import connect as real

        conns.append(real(two["old"]["admin"]))  # even a wrong, powerful role cannot write
        return conns[-1]

    history = _history(two, connect=connect)
    assert history.admitted_documents(two["ref"], [A]) == [A]
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conns[0].execute("UPDATE rag.documents SET admission = 'REJECTED'")
    conns[0].close()
    assert history.admitted_documents(two["ref"], [A]) == [A] and len(conns) == 2


class _Policy:
    index_ref = "sl-now@" + "b" * 64

    def denied_now(self, allowlist_id: str, approval_epoch: int, documents: Any) -> Any:
        raise AssertionError()


def _configured(raw: str, **env: str) -> HistoryIndexes | None:
    env = {"SARAG_RAG_HISTORY_INDEXES": raw, **env}
    return configured_history(env, _Policy(), "postgresql://now", _Policy.index_ref)


def test_configuration_is_a_list_of_snapshots() -> None:
    assert _configured("") is None
    second = "sl-older@" + "c" * 64
    got = _configured(
        f"{REF}=SARAG_RAG_HISTORY_DATABASE_URL_A, {second}",
        **{"SARAG_RAG_HISTORY_DATABASE_URL_A": "postgresql://old"},
    )
    assert got is not None and REF in got and second in got
    assert [i._url for i in got._by_ref.values()] == ["postgresql://old", "postgresql://now"]


@pytest.mark.parametrize(
    "raw",
    [
        "sl-old",
        "sl-old@abc",
        REF + ",",
        f"{REF},{REF}",
        _Policy.index_ref,
        REF + "=SARAG_RAG_HISTORY_DATABASE_URL_MISSING",
        REF + "=SARAG_REPLAY_DATABASE_URL",
    ],
)
def test_a_wrong_configuration_does_not_start(raw: str) -> None:
    with pytest.raises(RuntimeError, match="SARAG_RAG_HISTORY_INDEXES") as error:
        _configured(raw, SARAG_REPLAY_DATABASE_URL="postgresql://secret")
    assert "postgresql" not in str(error.value)
