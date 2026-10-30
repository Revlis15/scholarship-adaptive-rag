"""Public error boundary (DF12, V32-08, O2).

Typed ``ContractError``s keep their own code. Anything else - including the internal
``ImmutablePayloadConflict`` and ``IllegalTransitionError`` - is recorded as a private
incident under the ``trace_id`` and answered with a redacted ER25 INTERNAL_ERROR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sarag.contracts.errors import (
    ContractError,
    ErrorCode,
    ErrorEnvelope,
    ImmutablePayloadConflict,
)


@dataclass
class IncidentLog:
    """Private diagnostics; never part of a public envelope."""

    records: list[dict[str, Any]] = field(default_factory=list)

    def record(self, trace_id: UUID, exc: BaseException) -> None:
        entry: dict[str, Any] = {
            "trace_id": str(trace_id),
            "diagnostic": getattr(exc, "diagnostic", "UNEXPECTED_EXCEPTION"),
            "exception": type(exc).__name__,
            "detail": str(exc),
        }
        if isinstance(exc, ImmutablePayloadConflict):
            entry.update(record_kind=exc.record_kind, record_id=exc.record_id)
        self.records.append(entry)


def public_envelope(exc: BaseException, trace_id: UUID, incidents: IncidentLog) -> ErrorEnvelope:
    if isinstance(exc, ContractError) and exc.code is not ErrorCode.INTERNAL_ERROR:
        return exc.envelope(trace_id)
    incidents.record(trace_id, exc)
    return ErrorEnvelope(code=ErrorCode.INTERNAL_ERROR, message="internal error", trace_id=trace_id)
