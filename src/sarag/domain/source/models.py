"""SC01 RegisteredSource, SC02 RawArtifact, SC03 SourceVariant, SC04 SourceScope.

Registration is not approval (SC01): nothing here carries an admission/role decision.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Self

from pydantic import (
    AnyUrl,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    StringConstraints,
    model_validator,
)

from sarag.contracts.ids import UUID4, NonEmptyStr, SHA256Hex, SourceId

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class SourceType(StrEnum):
    # V3.1 names the type but not its values; M0-M1 only registers synthetic fixtures.
    SYNTHETIC_FIXTURE = "SYNTHETIC_FIXTURE"
    # Reserved so PC07 can deny SANDBOX_DEV on non-synthetic sources (V32-11); no such
    # source is registered in M1 (tests construct one in memory only).
    EXTERNAL_PUBLICATION = "EXTERNAL_PUBLICATION"


class CaptureKind(StrEnum):
    # SC03: "supplemental DOM != original HTTP"; T04: legacy archive recovery.
    ORIGINAL_HTTP = "ORIGINAL_HTTP"
    SUPPLEMENTAL_DOM = "SUPPLEMENTAL_DOM"
    ARCHIVE_RECOVERY = "ARCHIVE_RECOVERY"
    SYNTHETIC_GENERATED = "SYNTHETIC_GENERATED"


class RegisteredSource(BaseModel):
    """SC01."""

    model_config = _FROZEN

    source_id: SourceId
    registry_artifact_id: NonEmptyStr
    source_type: SourceType
    publisher_name: NonEmptyStr
    legacy_role: str | None = None
    canonical_url: AnyUrl | None = None
    aliases: list[NonEmptyStr] = Field(default_factory=list)


class RawArtifact(BaseModel):
    """SC02. Content-addressed by verified SHA-256; bytes are immutable."""

    model_config = _FROZEN

    artifact_id: UUID4
    sha256: SHA256Hex
    byte_length: NonNegativeInt
    mime: NonEmptyStr
    immutable_ref: NonEmptyStr
    capture_method: CaptureKind | None = None
    acquired_at: AwareDatetime | None = None


class SourceVariant(BaseModel):
    """SC03. N:1 RegisteredSource and N:1 RawArtifact."""

    model_config = _FROZEN

    source_variant_id: UUID4
    source_id: SourceId
    artifact_id: UUID4
    raw_sha256: SHA256Hex
    capture_kind: CaptureKind
    issuer_url: AnyUrl | None = None
    observed_at: AwareDatetime | None = None
    parent_variant_id: UUID4 | None = None
    provenance_note: str | None = None


CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]


class SourceScope(BaseModel):
    """SC04. Unknown/None means UNKNOWN, never a wildcard."""

    model_config = _FROZEN

    scope_id: UUID4
    source_variant_id: UUID4
    programme_id: NonEmptyStr
    applicant_scope: NonEmptyStr
    cycle_id: str | None = None
    degree: str | None = None
    country: CountryCode | None = None
    route: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    authority_tier: str | None = None

    @model_validator(mode="after")
    def _interval(self) -> Self:
        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_from > self.effective_to
        ):
            raise ValueError("effective_from must not be after effective_to")
        return self
