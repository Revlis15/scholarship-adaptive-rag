"""STAGING HTTP API: authentication, authorization and abuse controls (ADR-002 AD2-07/13).

Synthetic fixtures with TEST DOUBLE models; the assertion key below is a test constant.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import _no_sleep
from sarag.app.auth import AssertionVerifier, AuthenticationError, NotInvitedError, sign
from sarag.app.bootstrap import build_container, build_sandbox_rag
from sarag.app.http import ApiSettings, create_app
from sarag.domain.answer.llm import ExtractiveTestLLM
from sarag.domain.retrieval.dense import HashingTestEmbedder

KEY = "test-only-assertion-key-0123456789abcdef"
TESTER = "tester@example.com"
NOW = 1_900_000_000


def _token(sub: str = TESTER, *, key: str = KEY, **override: Any) -> str:
    claims = {
        "iss": "sarag-bff",
        "aud": "sarag-api",
        "sub": sub,
        "iat": NOW,
        "exp": NOW + 60,
        "jti": uuid.uuid4().hex,
        **override,
    }
    return "Bearer " + sign(claims, key.encode())


@pytest.fixture(scope="module")
def rag() -> Any:
    return build_sandbox_rag(
        build_container(sleep=_no_sleep), HashingTestEmbedder(), ExtractiveTestLLM(), [TESTER]
    )


def _client(rag: Any, **settings: Any) -> TestClient:
    api = ApiSettings(
        env="staging",
        demo_enabled=True,
        assertion_key=KEY,
        testers=(TESTER, "second@example.com"),
        **settings,
    )
    return TestClient(create_app(api, rag=rag, clock=lambda: NOW))


def _ask(client: TestClient, body: Any = None, token: str | None = None, **kw: Any) -> Any:
    headers = {"Authorization": token if token is not None else _token()}
    headers.update(kw.pop("headers", {}))
    return client.post(
        "/api/v1/ask",
        json={"query": "thư giới thiệu"} if body is None else body,
        headers=headers,
        **kw,
    )


@pytest.mark.contract("PC01", "AD2-04")
def test_health_is_public_and_reveals_nothing(rag: Any) -> None:
    client = _client(rag)
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"ready": True, "demo_enabled": True, "env": "staging"}
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


@pytest.mark.contract("PC01", "AD2-04")
def test_health_only_mode_has_no_demo_endpoints() -> None:
    client = TestClient(create_app(ApiSettings(env="staging", demo_enabled=False)))
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").json()["demo_enabled"] is False
    assert client.post("/api/v1/ask", json={"query": "x"}).status_code == 404
    with pytest.raises(RuntimeError):  # enabling the demo without key/testers fails closed
        create_app(ApiSettings(env="staging", demo_enabled=True))


@pytest.mark.contract("PC01", "PC18", "SC30", "AD2-07", "M3")
def test_invited_tester_gets_a_labelled_cited_answer(rag: Any) -> None:
    r = _ask(_client(rag))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["labels"] == ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"]
    assert data["action"] == "ANSWER" and data["citations"]
    assert all(c["source_label"] and c["excerpt"] for c in data["citations"])
    assert data["diagnostics"]["llm"]["backend"] == "TEST_DOUBLE"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store" and "X-Trace-Id" in r.headers
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


@pytest.mark.contract("T02", "AD2-07", "AD2-13")
@pytest.mark.parametrize(
    ("token", "status"),
    [
        ("", 401),
        ("Basic abc", 401),
        ("Bearer not.a.jws", 401),
        (_token(key="another-key-0123456789abcdef-0123456789"), 401),  # forged signature
        (_token(iss="someone-else"), 401),
        (_token(aud="other-api"), 401),
        (_token(iat=NOW - 300, exp=NOW - 1), 401),  # expired
        (_token(iat=NOW, exp=NOW + 3600), 401),  # too long-lived
        (_token(iat=NOW + 600, exp=NOW + 660), 401),  # from the future
        (_token(jti="short"), 401),
        (_token(sub="intruder@example.com"), 403),  # verified but not invited
    ],
)
def test_requests_without_a_valid_invited_identity_are_refused(
    rag: Any, token: str, status: int
) -> None:
    r = _ask(_client(rag), token=token)
    assert r.status_code == status
    assert set(r.json()) == {"error"} and "citations" not in r.text


@pytest.mark.contract("AD2-13")
def test_alg_none_and_replayed_assertions_are_refused(rag: Any) -> None:
    import base64
    import json as _json

    def b64(obj: Any) -> str:
        return base64.urlsafe_b64encode(_json.dumps(obj).encode()).rstrip(b"=").decode()

    claims = {
        "iss": "sarag-bff",
        "aud": "sarag-api",
        "sub": TESTER,
        "iat": NOW,
        "exp": NOW + 60,
        "jti": uuid.uuid4().hex,
    }
    unsigned = f"Bearer {b64({'alg': 'none', 'typ': 'JWT'})}.{b64(claims)}."
    client = _client(rag)
    assert _ask(client, token=unsigned).status_code == 401
    token = _token()
    assert _ask(client, token=token).status_code == 200
    assert _ask(client, token=token).status_code == 401  # same jti again


@pytest.mark.contract("PC01", "ER01", "T01", "AD2-13")
@pytest.mark.parametrize(
    "body",
    [
        {"query": ""},
        {"query": "thư", "principal_id": "second@example.com"},  # identity is never a field
        {"query": "thư", "build_id": "0" * 64},
        {"query": "thư", "requested_scope": {"scope_ids": ["x"], "roles": ["ADMIN"]}},
        ["not", "an", "object"],
    ],
)
def test_client_cannot_supply_identity_build_or_scope(rag: Any, body: Any) -> None:
    r = _ask(_client(rag), body=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "INPUT_INVALID"


@pytest.mark.contract("AD2-13")
def test_size_media_type_and_rate_limits(rag: Any) -> None:
    client = _client(rag, rate_per_minute=3, max_body_bytes=512)
    big = {"query": "x" * 2000}
    assert _ask(client, body=big).status_code == 413
    r = client.post(
        "/api/v1/ask",
        content=b"query=thu",
        headers={"Authorization": _token(), "Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 415
    statuses = [_ask(client).status_code for _ in range(3)]
    assert statuses[-1] == 429  # 2 more calls after the two above exhaust 3/minute
    # repeated authentication failures from one client are throttled too
    failing = _client(rag)
    codes = [_ask(failing, token="Bearer x.y.z").status_code for _ in range(31)]
    assert codes[:30] == [401] * 30 and codes[30] == 429


@pytest.mark.contract("PC14", "ER14", "M3")
def test_system_failures_are_redacted_typed_errors(
    rag: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sarag.domain.retrieval.dense import DenseStage

    def down(*_: Any) -> Any:
        raise ConnectionError("internal host detail that must not leak")

    monkeypatch.setattr(DenseStage, "embed_query", down)
    r = _ask(_client(rag))
    assert r.status_code == 503 and r.json()["error"]["code"] == "RETRIEVER_UNAVAILABLE"
    assert "internal host detail" not in r.text

    def boom(*_: Any) -> Any:
        raise RuntimeError("secret stack detail")

    monkeypatch.setattr(DenseStage, "embed_query", boom)
    r = _ask(_client(rag))
    assert r.status_code == 503  # a failing leg stays RETRIEVER_UNAVAILABLE
    assert "secret stack detail" not in r.text


@pytest.mark.contract("AD2-07")
def test_verifier_unit_rules() -> None:
    with pytest.raises(ValueError):
        AssertionVerifier(b"short", [TESTER])
    verifier = AssertionVerifier(KEY.encode(), [" Tester@Example.com "], clock=lambda: NOW)
    assert verifier.verify(_token(sub="TESTER@example.com")).principal_id == TESTER
    with pytest.raises(NotInvitedError):
        verifier.verify(_token(sub="other@example.com"))
    with pytest.raises(AuthenticationError):
        verifier.verify(_token(exp=NOW))  # expiry is exclusive
    assert time.time() > 0


def test_optional_api_settings_keep_defaults_and_validate_overrides() -> None:
    assert (
        ApiSettings.from_env(
            {"SARAG_RAG_BACKEND": "", "SARAG_RAG_PIPELINE": "", "SARAG_RATE_PER_MINUTE": ""}
        )
        == ApiSettings()
    )
    settings = ApiSettings.from_env(
        {
            "SARAG_RAG_BACKEND": "postgres",
            "SARAG_RAG_PIPELINE": "fixture",
            "SARAG_RAG_INDEX_ID": "index",
            "SARAG_RAG_DATABASE_URL": "reader",
            "SARAG_REPLAY_DATABASE_URL": "replay",
            "SARAG_API_ASSERTION_KEY": "synthetic",
            "SARAG_RATE_PER_MINUTE": "17",
        }
    )
    assert settings == ApiSettings.model_validate(
        {
            "rag_backend": "postgres",
            "rag_pipeline": "fixture",
            "rag_index_id": "index",
            "rag_database_url": "reader",
            "replay_database_url": "replay",
            "assertion_key": "synthetic",
            "rate_per_minute": 17,
        }
    )
    for invalid in ("0", "601", "1.0"):
        with pytest.raises(ValueError):
            ApiSettings.from_env({"SARAG_RATE_PER_MINUTE": invalid})
