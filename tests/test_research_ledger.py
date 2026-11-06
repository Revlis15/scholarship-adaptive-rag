"""The request ledger: durable, resumable, no duplicate call, stops at the first limit.
Fake provider.

The interruption is real: a child process dies with ``os._exit`` while a request is in flight.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from sarag.domain.answer.llm import LLMProviderError, LLMTimeoutError
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec
from sarag.research.ledger import (
    BudgetStop,
    LedgerConfigMismatch,
    LedgeredLLM,
    Limits,
    Price,
    RequestLedger,
    estimate_input_tokens,
    run_cases,
)
from sarag.research.outbound import GuardedLLM

PRICE = Price(1.0, 2.0, "test")
LIMITS = Limits(max_requests=30, max_tokens=100_000, max_usd=5.0)


def _ledger(path: Path, limits: Limits = LIMITS, *, config: str = "c1") -> RequestLedger:
    return RequestLedger(
        path, run_id="r1", model="fake", config_hash=config, limits=limits, price=PRICE
    )


def _request(prompt: str = "p") -> LLMRequest:
    return LLMRequest(
        system="s",
        prompt=prompt,
        max_output_tokens=10,
        temperature=0.0,
        timeout_s=1.0,
        json_schema={"type": "object"},
    )


class _Fake:
    def __init__(self, *, usage: tuple[int, int] | None = (100, 10), fail: Exception | None = None):
        self.calls = 0
        self.usage = usage
        self.fail = fail

    @property
    def spec(self) -> LLMSpec:
        return LLMSpec(provider="fake", model_id="fake", model_version="1", backend="TEST_DOUBLE")

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self.fail is not None:
            raise self.fail
        usage = self.usage or (None, None)
        return LLMResponse(
            text="{}", model_id="fake-1", input_tokens=usage[0], output_tokens=usage[1]
        )


def _statuses(ledger: RequestLedger) -> list[str]:
    return [e["status"] for e in ledger.entries]


def _read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def test_started_is_on_disk_before_the_request_leaves(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    ledger = _ledger(path)
    ledger.set_context("E0", "HQ-1", "generate")
    seen: list[list[str]] = []

    def generate(_: LLMRequest) -> LLMResponse:
        seen.append([e["status"] for e in _read(path)])
        return LLMResponse(text="{}", model_id="served", input_tokens=5, output_tokens=2)

    ledger.send(_request(), generate, "a" * 64)
    assert seen == [["STARTED"]]
    assert [e["status"] for e in _read(path)] == ["STARTED", "COMPLETED"]


def test_each_entry_names_run_case_experiment_model_config_and_state(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    ledger = _ledger(path)
    ledger.set_context("E2", "HQ-7", "judge")
    ledger.send(_request(), _Fake().generate, "a" * 64)
    for entry in _read(path):
        assert (entry["run_id"], entry["experiment_id"], entry["case_id"]) == ("r1", "E2", "HQ-7")
        assert (entry["model"], entry["config_hash"]) == ("fake", "c1")
    done = _read(path)[1]
    assert done["served_model"] == "fake-1"
    assert (done["input_tokens"], done["output_tokens"]) == (100, 10)
    # 100 tokens at 1 USD/M + 10 at 2 USD/M = 0.00012.
    assert done["cost_usd"] == pytest.approx(0.00012)
    assert done["latency_ms"] >= 0


def test_the_ledger_holds_no_prompt_text(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    ledger = _ledger(path)
    ledger.send(_request("unique-question-text"), _Fake().generate, "a" * 64)
    assert "unique-question-text" not in path.read_text("utf-8")


# --- a real interruption ----------------------------------------------------------------------

_CHILD = textwrap.dedent(
    """
    import os, sys
    from pathlib import Path
    from sarag.domain.answer.models import LLMRequest, LLMResponse
    from sarag.research.ledger import Limits, Price, RequestLedger, run_cases, durable_append

    path, die_on = Path(sys.argv[1]), sys.argv[2]
    ledger = RequestLedger(path / "ledger.jsonl", run_id="r1", model="fake", config_hash="c1",
                           limits=Limits(30, 100000, 5.0), price=Price(1.0, 2.0, "test"))
    request = LLMRequest(system="s", prompt="p", max_output_tokens=10, temperature=0.0,
                         timeout_s=1.0, json_schema={"type": "object"})

    def provider(_):
        with (path / "sent.txt").open("a") as handle:
            handle.write(ledger._context[1] + "\\n")
        if ledger._context[1] == die_on:
            os._exit(9)  # the process dies with the request in flight
        return LLMResponse(text="{}", model_id="f", input_tokens=10, output_tokens=2)

    def work(case):
        ledger.send(request, provider, "a" * 64)
        return {"case_id": case, "action": "ANSWER"}

    run_cases(ledger, "E0", ["HQ-1", "HQ-2", "HQ-3", "HQ-4"], work,
              lambda row: durable_append(path / "answers.jsonl", row))
    """
)


def _child(tmp_path: Path, die_on: str) -> int:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    return subprocess.run(
        [sys.executable, "-c", _CHILD, str(tmp_path), die_on], env=env, check=False
    ).returncode


def test_a_process_killed_mid_request_is_unknown_and_never_resent(tmp_path: Path) -> None:
    assert _child(tmp_path, "HQ-2") == 9
    sent = (tmp_path / "sent.txt").read_text().split()
    assert sent == ["HQ-1", "HQ-2"]
    raw = _read(tmp_path / "ledger.jsonl")
    assert [e["status"] for e in raw] == ["STARTED", "COMPLETED", "CASE_DONE", "STARTED"]

    assert _child(tmp_path, "none") == 0  # resume
    assert (tmp_path / "sent.txt").read_text().split() == ["HQ-1", "HQ-2", "HQ-3", "HQ-4"]
    answers = [r["case_id"] for r in _read(tmp_path / "answers.jsonl")]
    assert answers == ["HQ-1", "HQ-3", "HQ-4"]

    ledger = _ledger(tmp_path / "ledger.jsonl")
    assert ledger.case_state("E0", "HQ-1") == "DONE"
    assert ledger.case_state("E0", "HQ-2") == "BLOCKED"
    usage = ledger.usage()
    assert usage["requests_sent"] == 4
    assert usage["requests_completed"] == 3
    assert usage["requests_unknown_billing"] == 1
    assert usage["reserved_tokens_unknown"] > 0


def test_settling_an_interrupted_request_happens_once(tmp_path: Path) -> None:
    _child(tmp_path, "HQ-1")
    _ledger(tmp_path / "ledger.jsonl")
    _ledger(tmp_path / "ledger.jsonl")
    statuses = [e["status"] for e in _read(tmp_path / "ledger.jsonl")]
    assert statuses.count("UNKNOWN_BILLING") == 1


def test_a_third_run_after_all_done_sends_nothing(tmp_path: Path) -> None:
    _child(tmp_path, "none")
    before = (tmp_path / "sent.txt").read_text()
    _child(tmp_path, "none")
    assert (tmp_path / "sent.txt").read_text() == before


def test_a_result_is_durable_before_the_case_is_done(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "ledger.jsonl")
    fake = _Fake()

    def work(case: str) -> dict[str, Any]:
        ledger.send(_request(), fake.generate, "a" * 64)
        return {"case_id": case}

    def persist(_: dict[str, Any]) -> None:
        raise OSError("the disk failed")

    with pytest.raises(OSError):
        run_cases(ledger, "E0", ["HQ-1"], work, persist)
    assert "CASE_DONE" not in _statuses(ledger)
    assert _ledger(tmp_path / "ledger.jsonl").case_state("E0", "HQ-1") == "BLOCKED"


def test_a_resume_under_another_configuration_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "ledger.jsonl"
    _ledger(path).send(_request(), _Fake().generate, "a" * 64)
    with pytest.raises(LedgerConfigMismatch):
        _ledger(path, config="c2")


# --- limits ---------------------------------------------------------------------------------


def test_the_request_limit_stops_before_sending(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "l.jsonl", Limits(2, 100_000, 5.0))
    fake = _Fake()
    ledger.send(_request(), fake.generate, "a" * 64)
    ledger.send(_request(), fake.generate, "a" * 64)
    with pytest.raises(BudgetStop, match="max_requests"):
        ledger.send(_request(), fake.generate, "a" * 64)
    assert fake.calls == 2 and ledger.usage()["requests_sent"] == 2


def test_the_token_limit_counts_the_worst_case_of_the_next_request(tmp_path: Path) -> None:
    request = _request()
    reserve = estimate_input_tokens(request) + request.max_output_tokens
    ledger = _ledger(tmp_path / "l.jsonl", Limits(30, 110 + reserve - 1, 5.0))
    fake = _Fake()  # 110 tokens used per call
    ledger.send(request, fake.generate, "a" * 64)
    with pytest.raises(BudgetStop, match="max_tokens"):
        ledger.send(request, fake.generate, "a" * 64)
    assert fake.calls == 1


def test_the_cost_limit_stops_first_when_it_is_the_tightest(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "l.jsonl", Limits(30, 100_000, 0.00001))
    fake = _Fake()
    with pytest.raises(BudgetStop, match="max_usd"):
        ledger.send(_request("x" * 1000), fake.generate, "a" * 64)
    assert fake.calls == 0


def test_a_stop_ends_the_run_and_names_the_cases_not_started(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "l.jsonl", Limits(1, 100_000, 5.0))
    fake = _Fake()
    rows: list[dict[str, Any]] = []

    def work(case: str) -> dict[str, Any]:
        ledger.send(_request(), fake.generate, "a" * 64)
        return {"case_id": case}

    outcome = run_cases(ledger, "E0", ["A", "B", "C"], work, rows.append)
    assert outcome["ran"] == ["A"] and outcome["not_started"] == ["B", "C"]
    assert fake.calls == 1
    assert "BUDGET_STOP" in _statuses(ledger)


@pytest.mark.parametrize(
    "fault", [LLMTimeoutError("t"), LLMProviderError("p")], ids=["timeout", "provider"]
)
def test_a_failed_request_may_have_been_billed(tmp_path: Path, fault: Exception) -> None:
    ledger = _ledger(tmp_path / "l.jsonl")
    with pytest.raises(type(fault)):
        ledger.send(_request(), _Fake(fail=fault).generate, "a" * 64)
    usage = ledger.usage()
    assert usage["requests_unknown_billing"] == 1 and usage["cost_usd_estimated"] == 0
    assert usage["usd_counted_against_limit"] > 0  # not reported as zero


def test_a_response_without_usage_keeps_its_reservation(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "l.jsonl")
    ledger.send(_request(), _Fake(usage=None).generate, "a" * 64)
    usage = ledger.usage()
    assert usage["requests_unknown_billing"] == 1 and usage["tokens_counted_against_limit"] > 0


def test_the_guard_sits_in_front_so_the_ledger_digests_the_final_payload(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "l.jsonl")
    fake = _Fake()
    guard = GuardedLLM(LedgeredLLM(fake, ledger), max_calls=9, max_tokens=99_999)
    with pytest.raises(LLMProviderError):
        guard.generate(_request("alice@example.edu"))
    assert fake.calls == 0 and ledger.usage()["requests_sent"] == 0  # refused before the ledger
    guard.generate(_request("gọi 0912345678"))
    assert fake.calls == 1 and ledger.usage()["requests_sent"] == 1


def test_transport_requests_equal_ledger_requests_no_hidden_retry() -> None:
    from sarag.research.providers import build_llm

    class _Wire:
        calls = 0

        def __call__(self, request: Any, timeout: float) -> bytes:
            self.calls += 1
            raise __import__("urllib.error").error.HTTPError(
                request.full_url,
                429,
                "x",
                None,
                __import__("io").BytesIO(),  # type: ignore[arg-type]
            )

    wire = _Wire()
    llm = build_llm("openai", "m", environ={"OPENAI_API_KEY": "k"}, transport=wire, attempts=1)
    with pytest.raises(LLMProviderError):
        llm.generate(_request())
    assert wire.calls == 1
