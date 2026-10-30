"""SC05 AdmissionDecision and the server-side admission lookup used by PC07 (V32-11).

PC04 (signing workflow) is out of M1 scope; M1 ships a deny-all resolver plus an
in-memory registry used only by synthetic tests.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum
from typing import Protocol

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator

from sarag.contracts.ids import UUID4, NonEmptyStr
from sarag.contracts.locators import TypedLocator
from sarag.domain.knowledge.models import canonical_variant_field


class ApprovalState(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class AdmissionDecision(BaseModel):
    """SC05. APPROVED counts only with both real signer references (else PENDING)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    approval_id: UUID4
    source_variant_id: UUID4
    policy_version: NonEmptyStr
    decision: ApprovalState
    role: NonEmptyStr
    approved_scopes: list[UUID4] | None = None
    allowlisted_spans: list[TypedLocator] | None = None
    owner_signer_id: NonEmptyStr | None = None
    steward_signer_id: NonEmptyStr | None = None
    reviewed_at: AwareDatetime | None = None

    _variant_alias = model_validator(mode="before")(canonical_variant_field)

    @property
    def is_signed_approval(self) -> bool:
        return (
            self.decision is ApprovalState.APPROVED
            and bool(self.owner_signer_id)
            and bool(self.steward_signer_id)
        )


class AdmissionPort(Protocol):
    def resolve(self, admission_ref: str) -> AdmissionDecision | None:
        """Server-side lookup; ``None`` when the reference is unknown."""
        ...


class DenyAllAdmission:
    """M1 default: no admission exists, so every CANDIDATE_BUILD is ADMISSION_UNSIGNED."""

    def resolve(self, admission_ref: str) -> AdmissionDecision | None:
        return None


class InMemoryAdmissionRegistry:
    def __init__(self, decisions: Iterable[AdmissionDecision] = ()) -> None:
        self._by_ref = {str(d.approval_id): d for d in decisions}

    def resolve(self, admission_ref: str) -> AdmissionDecision | None:
        return self._by_ref.get(admission_ref)
