"""A durable record of every outbound request, so a stopped run can resume without paying twice.

Owner rule (2026-11-05): STARTED is on disk before a request leaves, and the result right after it.
A request with no recorded result may have been billed: it is UNKNOWN_BILLING, it counts against the
budget at its reserved size, and it is never sent again. Resume skips only cases confirmed complete
and starts only cases no request of which has left the machine.

The budget stops at whichever limit comes first, checked before sending. A request whose price or
size cannot be estimated is not sent.
"""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sarag.domain.answer.llm import LLMPort, LLMProviderError, LLMTimeoutError
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec

STARTED = "STARTED"
COMPLETED = "COMPLETED"
UNKNOWN_BILLING = "UNKNOWN_BILLING"
CASE_DONE = "CASE_DONE"
CASE_BLOCKED = "CASE_BLOCKED"
BUDGET_STOP = "BUDGET_STOP"
# Bytes per token, on the low side so that the estimate errs high (Vietnamese is about 3 or more).
_BYTES_PER_TOKEN = 2
_REQUEST_OVERHEAD_TOKENS = 20


class BudgetStop(LLMProviderError):
    """A limit would be crossed. Nothing was sent. Not a provider fault: the run ends here."""


class LedgerConfigMismatch(RuntimeError):
    """A resume with another configuration would mix two experiments in one record."""


@dataclass(frozen=True)
class Price:
    """USD per million tokens, and where the figure came from."""

    input_per_million: float
    output_per_million: float
    source: str

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (
            input_tokens * self.input_per_million + output_tokens * self.output_per_million
        ) / 1_000_000


@dataclass(frozen=True)
class Limits:
    max_requests: int
    max_tokens: int
    max_usd: float


def estimate_input_tokens(request: LLMRequest) -> int:
    size = len(request.system.encode()) + len(request.prompt.encode())
    size += len(json.dumps(request.json_schema).encode())
    return math.ceil(size / _BYTES_PER_TOKEN) + _REQUEST_OVERHEAD_TOKENS


class RequestLedger:
    def __init__(
        self, path: Path, *, run_id: str, model: str, config_hash: str, limits: Limits, price: Price
    ) -> None:
        self.path = path
        self.run_id = run_id
        self.model = model
        self.config_hash = config_hash
        self.limits = limits
        self.price = price
        self.entries: list[dict[str, Any]] = []
        self._context = ("", "", "")
        if path.exists():
            with path.open(encoding="utf-8") as handle:
                self.entries = [json.loads(line) for line in handle if line.strip()]
        for entry in self.entries:
            if entry["run_id"] != run_id or entry["config_hash"] != config_hash:
                raise LedgerConfigMismatch("this ledger belongs to another run or configuration")
        self._settle_in_flight()

    # --- the file ---------------------------------------------------------------------------

    def _write(self, status: str, **fields: Any) -> dict[str, Any]:
        entry = {
            "run_id": self.run_id,
            "model": self.model,
            "config_hash": self.config_hash,
            "status": status,
            "timestamp": datetime.now(UTC).isoformat(),
            **fields,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.entries.append(entry)
        return entry

    def _settle_in_flight(self) -> None:
        """A STARTED with no result is what a dead process leaves. Say so, once."""
        closed = {
            e["request_id"] for e in self.entries if e["status"] in (COMPLETED, UNKNOWN_BILLING)
        }
        for entry in [e for e in self.entries if e["status"] == STARTED]:
            if entry["request_id"] not in closed:
                self._close_unknown(entry, "the process ended while this request was in flight")

    def _close_unknown(self, started: dict[str, Any], reason: str) -> None:
        self._write(
            UNKNOWN_BILLING,
            request_id=started["request_id"],
            experiment_id=started["experiment_id"],
            case_id=started["case_id"],
            purpose=started["purpose"],
            reserved_tokens=started["reserved_tokens"],
            reserved_usd=started["reserved_usd"],
            reason=reason,
        )

    # --- what has been spent ------------------------------------------------------------------

    def _with(self, status: str) -> list[dict[str, Any]]:
        return [e for e in self.entries if e["status"] == status]

    def usage(self) -> dict[str, Any]:
        completed, unknown = self._with(COMPLETED), self._with(UNKNOWN_BILLING)
        input_tokens = sum(e["input_tokens"] for e in completed)
        output_tokens = sum(e["output_tokens"] for e in completed)
        cost = sum(e["cost_usd"] for e in completed)
        reserved_tokens = sum(e["reserved_tokens"] for e in unknown)
        reserved_usd = sum(e["reserved_usd"] for e in unknown)
        return {
            "requests_sent": len(self._with(STARTED)),
            "requests_completed": len(completed),
            "requests_unknown_billing": len(unknown),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "reserved_tokens_unknown": reserved_tokens,
            "tokens_counted_against_limit": input_tokens + output_tokens + reserved_tokens,
            "cost_usd_estimated": round(cost, 6),
            "reserved_usd_unknown": round(reserved_usd, 6),
            "usd_counted_against_limit": round(cost + reserved_usd, 6),
            "limits": {
                "max_requests": self.limits.max_requests,
                "max_tokens": self.limits.max_tokens,
                "max_usd": self.limits.max_usd,
            },
            "price": {
                "input_per_million": self.price.input_per_million,
                "output_per_million": self.price.output_per_million,
                "source": self.price.source,
            },
            "budget_stops": len(self._with(BUDGET_STOP)),
        }

    def authorize(self, request: LLMRequest) -> tuple[int, float]:
        """What this request could use at most, or BudgetStop if that crosses a limit."""
        estimate_in = estimate_input_tokens(request)
        reserved = estimate_in + request.max_output_tokens
        reserved_usd = self.price.cost(estimate_in, request.max_output_tokens)
        used = self.usage()
        why = None
        if used["requests_sent"] + 1 > self.limits.max_requests:
            why = "max_requests"
        elif used["tokens_counted_against_limit"] + reserved > self.limits.max_tokens:
            why = "max_tokens"
        elif used["usd_counted_against_limit"] + reserved_usd > self.limits.max_usd:
            why = "max_usd"
        if why is not None:
            experiment, case, purpose = self._context
            self._write(
                BUDGET_STOP, limit=why, experiment_id=experiment, case_id=case, purpose=purpose
            )
            raise BudgetStop(f"the {why} limit would be crossed; nothing was sent")
        return reserved, reserved_usd

    # --- cases --------------------------------------------------------------------------------

    def set_context(self, experiment_id: str, case_id: str, purpose: str) -> None:
        self._context = (experiment_id, case_id, purpose)

    def case_state(self, experiment_id: str, case_id: str) -> str:
        """DONE, BLOCKED (a request left and the case was not confirmed), or NEW."""
        mine = [
            e
            for e in self.entries
            if e.get("experiment_id") == experiment_id and e.get("case_id") == case_id
        ]
        if any(e["status"] == CASE_DONE for e in mine):
            return "DONE"
        return "BLOCKED" if any(e["status"] == STARTED for e in mine) else "NEW"

    def mark_case_done(self, experiment_id: str, case_id: str, **fields: Any) -> None:
        self._write(CASE_DONE, experiment_id=experiment_id, case_id=case_id, **fields)

    def mark_case_blocked(self, experiment_id: str, case_id: str) -> None:
        self._write(CASE_BLOCKED, experiment_id=experiment_id, case_id=case_id)

    # --- one request --------------------------------------------------------------------------

    def send(
        self,
        request: LLMRequest,
        generate: Callable[[LLMRequest], LLMResponse],
        payload_sha256: str,
    ) -> LLMResponse:
        reserved, reserved_usd = self.authorize(request)
        experiment, case, purpose = self._context
        count = len(self._with(STARTED)) + 1
        request_id = f"{self.run_id}:{count:04d}"
        started = self._write(
            STARTED,
            request_id=request_id,
            experiment_id=experiment,
            case_id=case,
            purpose=purpose,
            payload_sha256=payload_sha256,
            reserved_tokens=reserved,
            reserved_usd=round(reserved_usd, 6),
        )
        began = time.perf_counter()
        try:
            response = generate(request)
        except LLMTimeoutError:
            self._close_unknown(started, "timed out: the provider may have processed it")
            raise
        except LLMProviderError as exc:
            self._close_unknown(started, f"provider failure: {type(exc).__name__}")
            raise
        latency_ms = round((time.perf_counter() - began) * 1000, 1)
        input_tokens, output_tokens = response.input_tokens, response.output_tokens
        if input_tokens is None or output_tokens is None:
            # No usage in the response: keep the reservation rather than record a zero.
            self._close_unknown(started, "the response carried no usage")
            return response
        self._write(
            COMPLETED,
            request_id=request_id,
            experiment_id=experiment,
            case_id=case,
            purpose=purpose,
            served_model=response.model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=round(self.price.cost(input_tokens, output_tokens), 6),
            latency_ms=latency_ms,
        )
        return response


class LedgeredLLM:
    """An LLMPort that goes through the ledger. Wrap it in ``GuardedLLM``, so that what the ledger
    records and what leaves is the final, redacted payload."""

    def __init__(self, inner: LLMPort, ledger: RequestLedger) -> None:
        self._inner = inner
        self._ledger = ledger

    @property
    def spec(self) -> LLMSpec:
        return self._inner.spec

    def generate(self, request: LLMRequest) -> LLMResponse:
        import hashlib

        payload = json.dumps([request.system, request.prompt], ensure_ascii=False).encode("utf-8")
        return self._ledger.send(request, self._inner.generate, hashlib.sha256(payload).hexdigest())


def run_cases(
    ledger: RequestLedger,
    experiment_id: str,
    case_ids: Iterable[str],
    work: Callable[[str], dict[str, Any]],
    persist: Callable[[dict[str, Any]], None],
) -> dict[str, list[str]]:
    """Each case at most once; persist before marking done; stop at a limit."""
    outcome: dict[str, list[str]] = {
        "ran": [],
        "already_done": [],
        "blocked": [],
        "not_started": [],
    }
    pending = list(case_ids)
    while pending:
        case_id = pending.pop(0)
        state = ledger.case_state(experiment_id, case_id)
        if state == "DONE":
            outcome["already_done"].append(case_id)
            continue
        if state == "BLOCKED":
            outcome["blocked"].append(case_id)
            ledger.mark_case_blocked(experiment_id, case_id)
            continue
        ledger.set_context(experiment_id, case_id, "generate")
        try:
            row = work(case_id)
        except BudgetStop:
            outcome["not_started"] += [case_id, *pending]
            break
        persist(row)
        ledger.mark_case_done(experiment_id, case_id, action=row.get("action"))
        outcome["ran"].append(case_id)
    return outcome


def durable_append(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
