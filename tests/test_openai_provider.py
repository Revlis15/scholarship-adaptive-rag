"""OpenAI as the default provider: request/response contract, the USD ledger, and the one fallback.

No network and no real key: transports are stubs. The ledger tests need the disposable PostgreSQL of
``SARAG_TEST_RAG_ADMIN_URL``.
"""

from __future__ import annotations

import io
import json
import threading
import urllib.error
import urllib.request
import uuid
from typing import Any

import pytest

from sarag.adapters.llm import OPENAI_PRICES, OpenAIResponsesLLM, configured_generation_provider
from sarag.app.generation import GenerationError, GroundedGenerator, configured_generator
from sarag.app.llm_budget import (
    NANO,
    FallbackLLM,
    LedgerUnavailable,
    PgSpendLedger,
    SpendCapReached,
    SpendCaps,
)
from sarag.domain.answer.llm import LLMProviderError, LLMQuotaError, LLMTimeoutError
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec
from sarag.domain.answer.prompt import RESPONSE_SCHEMA
from test_gcp_storage_elt import ADMIN_URL, db_url  # noqa: F401

needs_db = pytest.mark.skipif(not ADMIN_URL, reason="needs SARAG_TEST_RAG_ADMIN_URL")
PRICE = OPENAI_PRICES["gpt-6-luna"]
KEY = "sk-synthetic-not-a-key"
GOOD = json.dumps({"answer": "Hạn nộp là 1/3 [E1].", "citations": ["E1"], "insufficient": False})


def _req(timeout_s: float = 25.0, prompt: str = "câu hỏi") -> LLMRequest:
    return LLMRequest(
        system="s",
        prompt=prompt,
        max_output_tokens=1024,
        temperature=0.2,
        timeout_s=timeout_s,
        json_schema=RESPONSE_SCHEMA,
    )


def _payload(text: str = GOOD, **over: Any) -> dict[str, Any]:
    return {
        "model": "gpt-6-luna",
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": "output_text", "text": text}]},
        ],
        "usage": {
            "input_tokens": 1000,
            "input_tokens_details": {"cached_tokens": 200, "cache_write_tokens": 100},
            "output_tokens": 60,
            "output_tokens_details": {"reasoning_tokens": 10},
        },
        **over,
    }


def _llm(
    reply: dict[str, Any] | BaseException, seen: list[Any] | None = None
) -> OpenAIResponsesLLM:
    def transport(request: urllib.request.Request, timeout: float) -> bytes:
        if seen is not None:
            seen.append((request, timeout))
        if isinstance(reply, BaseException):
            raise reply
        return json.dumps(reply).encode()

    return OpenAIResponsesLLM(model_id="gpt-6-luna", api_key=KEY, transport=transport)


def _http(code: int) -> urllib.error.HTTPError:
    body = io.BytesIO(json.dumps({"error": {"code": "insufficient_quota"}}).encode())
    return urllib.error.HTTPError(OpenAIResponsesLLM.URL, code, "x", {}, body)  # type: ignore[arg-type]


# ---- request and response --------------------------------------------------------------------
def test_request_is_stateless_standard_tier_and_carries_no_identity() -> None:
    seen: list[Any] = []
    _llm(_payload(), seen).generate(_req())
    request, timeout = seen[0]
    assert request.full_url == "https://api.openai.com/v1/responses" and timeout == 25.0
    body = json.loads(request.data)
    assert set(body) == {
        "model",
        "instructions",
        "input",
        "reasoning",
        "max_output_tokens",
        "service_tier",
        "store",
        "text",
    }  # no tools, user, metadata, safety identifier or conversation
    assert body["store"] is False and body["service_tier"] == "default"
    assert body["reasoning"] == {"effort": "none"} and body["max_output_tokens"] == 1024
    fmt = body["text"]["format"]
    assert fmt["strict"] is True and fmt["schema"] == RESPONSE_SCHEMA
    assert KEY not in request.data.decode() and KEY not in request.full_url


def test_response_usage_is_parsed_and_priced_once() -> None:
    r = _llm(_payload()).generate(_req())
    assert r.text == GOOD and r.provider == "openai" and r.model_id == "gpt-6-luna"
    assert (r.input_tokens, r.cached_input_tokens, r.cache_write_tokens) == (1000, 200, 100)
    assert (r.output_tokens, r.reasoning_tokens) == (60, 10)
    # reasoning tokens are part of output_tokens: never added a second time
    assert PRICE.nanousd(r) == 700 * 100 + 200 * 10 + 100 * 125 + 60 * 500
    assert PRICE.nanousd(r) <= PRICE.worst_case_nanousd(_req(prompt="x" * 1000))  # type: ignore[operator]


@pytest.mark.parametrize("reason", ["max_output_tokens", "content_filter"])
def test_incomplete_response_is_never_shown(reason: str) -> None:
    r = _llm(_payload(status="incomplete", incomplete_details={"reason": reason})).generate(_req())
    assert r.text == "" and r.finish_reason == reason and r.output_tokens == 60


def test_refusal_is_an_abstention_not_a_failure() -> None:
    out = [{"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}]
    r = _llm(_payload(output=out)).generate(_req())
    assert json.loads(r.text) == {"answer": None, "citations": [], "insufficient": True}


@pytest.mark.parametrize("bad", [{}, {"status": "completed"}, {"status": "completed", "output": 3}])
def test_unexpected_payload_is_a_provider_error(bad: dict[str, Any]) -> None:
    with pytest.raises(LLMProviderError):
        _llm(bad).generate(_req())


@pytest.mark.parametrize(
    ("raised", "kind", "billed"),
    [
        (_http(429), LLMQuotaError, False),
        (_http(401), LLMProviderError, False),
        (_http(503), LLMProviderError, True),
        (ConnectionResetError(), LLMProviderError, True),
        (TimeoutError(), LLMTimeoutError, None),
    ],
)
def test_failures_are_mapped_without_leaking_the_key(
    raised: BaseException, kind: type[Exception], billed: bool | None
) -> None:
    with pytest.raises(kind) as e:
        _llm(raised).generate(_req())
    assert KEY not in repr(e.value)
    if billed is not None:
        assert e.value.maybe_billed is billed  # type: ignore[attr-defined]


def test_only_a_priced_model_and_effort_can_be_configured() -> None:
    env = {"SARAG_GENERATION_PROVIDER": "openai", "OPENAI_ENABLED": "true", "OPENAI_API_KEY": KEY}
    for model in ("gpt-6.2-sol", "gpt-6.1-terra", "gpt-6.3-astra"):
        with pytest.raises(ValueError, match="price"):
            configured_generation_provider({**env, "OPENAI_MODEL": model})
    with pytest.raises(ValueError, match="EFFORT"):
        configured_generation_provider(
            {**env, "OPENAI_MODEL": "gpt-6-luna", "OPENAI_REASONING_EFFORT": "high"}
        )


# ---- fallback policy (in-memory ledger) ------------------------------------------------------
class MemoryLedger:
    def __init__(self, fail: Exception | None = None) -> None:
        self.fail, self.reserved, self.settled = fail, [], []  # type: ignore[var-annotated]

    def reserve(self, provider: str, model: str, nanousd: int) -> uuid.UUID:
        if self.fail:
            raise self.fail
        self.reserved.append(nanousd)
        return uuid.uuid4()

    def settle(self, call_id: Any, nanousd: int | None, outcome: str, usage: Any) -> None:
        self.settled.append((nanousd, outcome))


class Free:
    spec = LLMSpec(provider="gemini", model_id="g", model_version="g", backend="REMOTE_PROVIDER")

    def __init__(self) -> None:
        self.calls: list[LLMRequest] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        return LLMResponse(
            text=GOOD, model_id="g", input_tokens=5, output_tokens=5, provider="gemini"
        )


@pytest.mark.parametrize(
    ("reply", "ledger_error", "reason", "paid_calls", "charged", "incomplete"),
    [
        (_http(429), None, "QUOTA", 1, 0, False),
        (_http(503), None, "PROVIDER_ERROR", 1, None, True),
        (_http(401), None, "PROVIDER_ERROR", 1, 0, False),
        (TimeoutError(), None, "TIMEOUT", 1, None, True),
        (_payload(), SpendCapReached(), "SPEND_CAP", 0, "-", False),
        (_payload(), LedgerUnavailable(), "LEDGER_UNAVAILABLE", 0, "-", False),
    ],
)
def test_unavailable_paid_provider_falls_back_exactly_once(
    reply: Any, ledger_error: Any, reason: str, paid_calls: int, charged: Any, incomplete: bool
) -> None:
    seen: list[Any] = []
    free, ledger = Free(), MemoryLedger(ledger_error)
    r = FallbackLLM(_llm(reply, seen), free, ledger, PRICE).generate(_req())
    assert (r.provider, r.fallback_reason, r.usage_incomplete) == ("gemini", reason, incomplete)
    assert len(seen) == paid_calls and len(free.calls) == 1
    assert ledger.settled == ([] if charged == "-" else [(charged, reason)])
    if paid_calls:
        assert seen[0][1] == 17.0  # leaves the fallback its share of the deadline


@pytest.mark.parametrize(
    "reply",
    [
        _payload(),
        _payload("not json"),
        _payload(json.dumps({"answer": "x [E9]", "citations": ["E9"], "insufficient": False})),
        _payload(status="incomplete", incomplete_details={"reason": "max_output_tokens"}),
        _payload(output=[{"type": "message", "content": [{"type": "refusal", "refusal": "n"}]}]),
    ],
)
def test_what_the_paid_model_answered_never_goes_to_the_second_provider(reply: Any) -> None:
    free, ledger = Free(), MemoryLedger()
    r = FallbackLLM(_llm(reply), free, ledger, PRICE).generate(_req())
    assert r.provider == "openai" and free.calls == []
    assert ledger.settled == [(PRICE.nanousd(r), "SUCCESS")]


def test_without_a_fallback_or_time_the_failure_is_reported() -> None:
    with pytest.raises(LLMQuotaError):
        FallbackLLM(_llm(_http(429)), None, MemoryLedger(), PRICE).generate(_req())
    free = Free()
    ticks = iter([0.0, 23.0])
    chain = FallbackLLM(
        _llm(TimeoutError()), free, MemoryLedger(), PRICE, clock=lambda: next(ticks)
    )
    with pytest.raises(LLMTimeoutError):
        chain.generate(_req())
    assert free.calls == []


# ---- configuration and mode authorisation ----------------------------------------------------
ENV = {
    "SARAG_GENERATION_PROVIDER": "openai",
    "OPENAI_ENABLED": "true",
    "OPENAI_MODEL": "gpt-6-luna",
    "OPENAI_API_KEY": KEY,
    "OPENAI_DAILY_USD_CAP": "0.05",
    "OPENAI_TOTAL_USD_CAP": "1.50",
    "SARAG_GENERATION_FALLBACK_PROVIDER": "gemini",
    "GEMINI_FREE_TIER_VERIFIED": "1",
    "GEMINI_MODEL": "gemini-3.5-flash-lite",
    "GEMINI_API_KEY": "synthetic",
    "SARAG_REPLAY_DATABASE_URL": "postgresql://unused",
    "SARAG_GENERATION_MAX_OUTPUT_TOKENS": "1024",
    "SARAG_GENERATION_TIMEOUT_S": "25",
}


def test_a_web_that_signs_gemini_never_reaches_openai() -> None:
    gen = configured_generator(ENV)
    assert gen is not None and gen.mode == "openai" and gen.max_output_tokens == 1024
    assert isinstance(gen.llm, FallbackLLM) and gen.for_mode("openai") is gen
    old = gen.for_mode("gemini")
    assert old is not None and old.llm is gen.llm.fallback and old.spec["provider"] == "gemini"
    assert gen.for_mode("test-double") is None and gen.for_mode(None) is None


@pytest.mark.parametrize(
    "change",
    [
        {"OPENAI_DAILY_USD_CAP": ""},
        {"OPENAI_TOTAL_USD_CAP": "0.01"},
        {"OPENAI_DAILY_USD_CAP": "nan"},
        {"SARAG_REPLAY_DATABASE_URL": ""},
        {"SARAG_GENERATION_FALLBACK_PROVIDER": "openai"},
        {"GEMINI_FREE_TIER_VERIFIED": "0"},
    ],
)
def test_paid_generation_does_not_start_without_its_guards(change: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        configured_generator({**ENV, **change})


def test_generator_reports_who_answered_and_hides_nothing_from_the_bff_budget() -> None:
    from types import SimpleNamespace

    from sarag.app.generation import public_usage

    evidence = SimpleNamespace(label="E1")
    pack = SimpleNamespace(evidence=[evidence])

    def run(reply: Any) -> Any:
        chain = FallbackLLM(_llm(reply), Free(), MemoryLedger(), PRICE)
        gen = GroundedGenerator(chain, mode="openai", max_output_tokens=1024, timeout_s=25)
        with pytest.MonkeyPatch.context() as m:
            m.setattr("sarag.app.generation.render", lambda *a: "prompt")
            return gen.generate("q", [], pack, 8000)  # type: ignore[arg-type]

    g = run(_payload())
    assert g.served_by == {"provider": "openai", "model_id": "gpt-6-luna"}
    assert g.answer and g.cited == [evidence]
    g = run(TimeoutError())
    assert g.served_by["fallback_reason"] == "TIMEOUT"
    assert public_usage(g)["source"] == "unknown"  # the BFF then charges its whole reservation
    with pytest.raises(GenerationError, match="OUTPUT_SCHEMA_INVALID"):
        run(_payload("not json"))


# ---- durable ledger --------------------------------------------------------------------------
@pytest.fixture
def ledger_url(db_url: str) -> str:  # noqa: F811
    from sarag.storage.postgres import migrate

    migrate(db_url)
    return db_url


def _spent(url: str) -> int:
    from sarag.storage.postgres import connect

    with connect(url) as conn:
        row = conn.execute(
            "SELECT coalesce(sum(coalesce(charged_nanousd, reserved_nanousd)), 0)"
            " FROM replay.llm_spend"
        ).fetchone()
        return int(row[0])


@needs_db
def test_concurrent_reservations_never_pass_the_cap(ledger_url: str) -> None:
    caps = SpendCaps(daily_nanousd=1000, total_nanousd=5000)
    outcomes: list[str] = []

    def instance() -> None:  # one ledger (own connection) per API instance
        ledger = PgSpendLedger(ledger_url, caps)
        for _ in range(3):
            try:
                ledger.reserve("openai", "gpt-6-luna", 150)
                outcomes.append("ok")
            except SpendCapReached:
                outcomes.append("cap")

    threads = [threading.Thread(target=instance) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("ok") == 6 and len(outcomes) == 18 and _spent(ledger_url) == 900


@needs_db
def test_total_cap_holds_across_days_and_settlement_is_once(ledger_url: str) -> None:
    from sarag.storage.postgres import connect

    ledger = PgSpendLedger(ledger_url, SpendCaps(daily_nanousd=1000, total_nanousd=1500))
    first = ledger.reserve("openai", "gpt-6-luna", 900)
    usage = _llm(_payload()).generate(_req())
    ledger.settle(first, 400, "SUCCESS", usage)
    ledger.settle(first, 0, "SUCCESS", usage)  # a repeated settlement changes nothing
    assert _spent(ledger_url) == 400
    with connect(ledger_url) as conn:
        assert conn.execute(
            "SELECT input_tokens, output_tokens, reasoning_tokens FROM replay.llm_spend"
        ).fetchone() == (1000, 60, 10)
        conn.execute("UPDATE replay.llm_spend SET day = day - 1")
    lost = ledger.reserve("openai", "gpt-6-luna", 1000)  # a new day, the daily cap is free again
    ledger.settle(lost, None, "TIMEOUT", None)  # unknown cost: stays fully charged
    assert _spent(ledger_url) == 1400
    with pytest.raises(SpendCapReached):  # the day is used up, although the total is not
        ledger.reserve("openai", "gpt-6-luna", 100)
    with connect(ledger_url) as conn:
        conn.execute("UPDATE replay.llm_spend SET day = day - 1")  # next day: only the total binds
    with pytest.raises(SpendCapReached):
        ledger.reserve("openai", "gpt-6-luna", 101)
    ledger.reserve("openai", "gpt-6-luna", 100)


@needs_db
def test_unreachable_ledger_means_no_paid_call(ledger_url: str) -> None:
    from sarag.storage.postgres import connect

    ledger = PgSpendLedger(ledger_url, SpendCaps.usd(0.05, 1.5))
    ledger.reserve("openai", "gpt-6-luna", 1)
    ledger._conn.close()
    ledger.reserve("openai", "gpt-6-luna", 1)  # a closed connection is reopened
    with connect(ledger_url) as conn:
        conn.execute("DROP TABLE replay.llm_spend")
    with pytest.raises(LedgerUnavailable):
        ledger.reserve("openai", "gpt-6-luna", 1)


@needs_db
def test_api_role_can_account_but_not_erase_spending(ledger_url: str) -> None:
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from sarag.storage.postgres import connect

    role = f"r_{uuid.uuid4().hex[:8]}"
    with connect(ledger_url) as conn:
        conn.execute(f"CREATE ROLE {role} LOGIN PASSWORD 'synthetic'")
        conn.execute(f"GRANT USAGE ON SCHEMA replay TO {role}")
        conn.execute(f"GRANT SELECT, INSERT, UPDATE ON replay.llm_spend TO {role}")
    url = make_conninfo(**{**conninfo_to_dict(ledger_url), "user": role, "password": "synthetic"})
    try:
        ledger = PgSpendLedger(url, SpendCaps.usd(0.05, 1.5))
        ledger.settle(ledger.reserve("openai", "gpt-6-luna", 10), 5, "SUCCESS", None)
        ledger._drop()
        with psycopg.connect(url) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM replay.llm_spend")
    finally:
        with connect(ledger_url) as conn:
            conn.execute(f"DROP OWNED BY {role}")
            conn.execute(f"DROP ROLE {role}")


def test_caps_are_the_approved_ones() -> None:
    caps = SpendCaps.usd(0.05, 1.50)
    assert (caps.daily_nanousd, caps.total_nanousd) == (NANO // 20, NANO * 3 // 2)
    # The largest prompt the product sends stays far below the daily cap.
    assert PRICE.worst_case_nanousd(_req(prompt="ế" * 12000)) < NANO // 100
