"""The paid provider's hard spending cap, and the one fallback to the free provider.

``PgSpendLedger`` keeps ``replay.llm_spend`` (migration 0009), shared by every API instance and
revision. Before a paid call the worst-case cost is reserved under one advisory lock, only if the
day's and the lifetime's total stay within their caps; afterwards the reservation is replaced by the
cost of the reported usage. An outcome that may have been billed without reported usage keeps the
full reservation. If the ledger cannot be reached there is no paid call.

``FallbackLLM`` is an ``LLMPort``: at most one call to the paid provider and, only when that call
was not allowed or did not produce a response, at most one to the free provider. What the paid model
answered is final: a refusal, an unusable output or a rejected citation is judged by the generator
like any other answer and never sent to the second provider.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from sarag.adapters.llm import ModelPrice
from sarag.domain.answer.llm import (
    LLMPort,
    LLMProviderError,
    LLMQuotaError,
    LLMTimeoutError,
)
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec

log = logging.getLogger("sarag.llm")

NANO = 1_000_000_000
_LOCK_KEY = 7_026_122_401  # serialises reservations (transaction-scoped)
# Left for the fallback when the paid call runs into its timeout.
FALLBACK_SHARE_S = 8.0
MIN_CALL_S = 3.0


class SpendCapReached(Exception):
    """This call could exceed a cap; nothing was reserved."""


class LedgerUnavailable(Exception):
    """The reservation could not be recorded; no paid call may be made."""


class SpendLedger(Protocol):
    def reserve(self, provider: str, model: str, nanousd: int) -> uuid.UUID: ...

    def settle(
        self, call_id: uuid.UUID, nanousd: int | None, outcome: str, usage: LLMResponse | None
    ) -> None:
        """``nanousd=None``: the cost is unknown, the full reservation stays charged."""
        ...


@dataclass(frozen=True)
class SpendCaps:
    daily_nanousd: int
    total_nanousd: int

    @classmethod
    def usd(cls, daily: float, total: float) -> SpendCaps:
        if not 0 < daily <= total <= 100:
            raise ValueError("spending caps out of range")
        return cls(round(daily * NANO), round(total * NANO))


class PgSpendLedger:
    """One connection, serialised by a lock; reopened after a failure."""

    def __init__(
        self, url: str, caps: SpendCaps, *, connect: Callable[[str], Any] | None = None
    ) -> None:
        self._url, self.caps, self._connect = url, caps, connect
        self._conn: Any = None
        self._lock = threading.Lock()

    def _open(self) -> Any:
        if self._conn is None or self._conn.closed:
            if self._connect is not None:
                self._conn = self._connect(self._url)
            else:
                from sarag.storage.postgres import connect

                self._conn = connect(self._url)
            self._conn.autocommit = True
        return self._conn

    def _drop(self) -> None:
        conn, self._conn = self._conn, None
        try:
            if conn is not None:
                conn.close()
        except Exception:
            log.debug("closing the spend ledger connection failed")

    def reserve(self, provider: str, model: str, nanousd: int) -> uuid.UUID:
        call_id = uuid.uuid4()
        with self._lock:
            try:
                conn = self._open()
                with conn.transaction():
                    # The next statement takes its snapshot after the lock is held, so it sees every
                    # reservation committed before; two callers can never pass the check together.
                    conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
                    row = conn.execute(
                        "INSERT INTO replay.llm_spend"
                        " (call_id, provider, model, day, reserved_nanousd)"
                        " SELECT %(id)s, %(provider)s, %(model)s, (now() AT TIME ZONE 'UTC')::date,"
                        "        %(n)s"
                        "   FROM (SELECT coalesce(sum(coalesce(charged_nanousd, reserved_nanousd))"
                        "           FILTER (WHERE day = (now() AT TIME ZONE 'UTC')::date), 0) AS d,"
                        "         coalesce(sum(coalesce(charged_nanousd, reserved_nanousd)), 0)"
                        "         AS t"
                        "         FROM replay.llm_spend WHERE provider = %(provider)s) s"
                        "  WHERE s.d + %(n)s <= %(daily)s AND s.t + %(n)s <= %(total)s"
                        " RETURNING call_id",
                        {
                            "id": call_id,
                            "provider": provider,
                            "model": model,
                            "n": nanousd,
                            "daily": self.caps.daily_nanousd,
                            "total": self.caps.total_nanousd,
                        },
                    ).fetchone()
            except Exception:
                self._drop()
                raise LedgerUnavailable() from None
        if row is None:
            raise SpendCapReached()
        return call_id

    def settle(
        self, call_id: uuid.UUID, nanousd: int | None, outcome: str, usage: LLMResponse | None
    ) -> None:
        with self._lock:
            try:
                self._open().execute(
                    "UPDATE replay.llm_spend SET"
                    " charged_nanousd = coalesce(%s::bigint, reserved_nanousd), input_tokens = %s,"
                    " cached_tokens = %s, output_tokens = %s, reasoning_tokens = %s, outcome = %s,"
                    " settled_at = now() WHERE call_id = %s AND settled_at IS NULL",
                    (
                        nanousd,
                        usage.input_tokens if usage else None,
                        usage.cached_input_tokens if usage else None,
                        usage.output_tokens if usage else None,
                        usage.reasoning_tokens if usage else None,
                        outcome,
                        call_id,
                    ),
                )
            except Exception:
                self._drop()
                # The row keeps its full reservation: counted as spent, never as free.
                log.warning("paid call %s not settled; its full reservation stays charged", call_id)


class FallbackLLM:
    def __init__(
        self,
        primary: LLMPort,
        fallback: LLMPort | None,
        ledger: SpendLedger,
        price: ModelPrice,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.primary, self.fallback = primary, fallback
        self._ledger, self._price, self._clock = ledger, price, clock

    @property
    def spec(self) -> LLMSpec:
        return self.primary.spec

    def generate(self, request: LLMRequest) -> LLMResponse:
        started = self._clock()
        unaccounted = False
        spec = self.primary.spec
        failure: LLMProviderError | LLMTimeoutError
        try:
            call_id = self._ledger.reserve(
                spec.provider, spec.model_id, self._price.worst_case_nanousd(request)
            )
        except SpendCapReached:
            reason, failure = "SPEND_CAP", LLMQuotaError("spending cap reached")
        except LedgerUnavailable:
            reason, failure = "LEDGER_UNAVAILABLE", LLMProviderError("spend ledger unavailable")
        else:
            total = request.timeout_s
            share = total - FALLBACK_SHARE_S if self.fallback is not None else total
            timeout = share if share >= MIN_CALL_S else total
            try:
                response = self.primary.generate(request.model_copy(update={"timeout_s": timeout}))
            except LLMTimeoutError as exc:
                reason, failure, unaccounted = "TIMEOUT", exc, True
            except LLMQuotaError as exc:
                reason, failure = "QUOTA", exc
            except LLMProviderError as exc:
                reason, failure, unaccounted = "PROVIDER_ERROR", exc, exc.maybe_billed
            except BaseException:
                self._ledger.settle(call_id, None, "INTERNAL_ERROR", None)
                raise
            else:
                self._ledger.settle(call_id, self._price.nanousd(response), "SUCCESS", response)
                return response
            self._ledger.settle(call_id, None if unaccounted else 0, reason, None)
        left = request.timeout_s - (self._clock() - started)
        if self.fallback is None or left < MIN_CALL_S:
            log.warning("paid provider not used: reason=%s fallback=none", reason)
            raise failure
        log.warning(
            "paid provider not used: reason=%s fallback=%s", reason, self.fallback.spec.provider
        )
        answer = self.fallback.generate(request.model_copy(update={"timeout_s": left}))
        # Tokens of an attempt with an unknown outcome are not in this usage; the BFF then charges
        # its whole reservation.
        return answer.model_copy(
            update={"fallback_reason": reason, "usage_incomplete": unaccounted}
        )
