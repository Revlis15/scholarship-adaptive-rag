"""Public error codes (V3.1 ER01-ER24 + V3.2 ER25/ER26) and the DF12 typed error envelope."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

from sarag.contracts.ids import UUID4


class ErrorCode(StrEnum):
    # ER01 INPUT
    INPUT_INVALID = "INPUT_INVALID"
    # ER02 AUTH
    AUTH_DENIED = "AUTH_DENIED"
    # ER03 SOURCE
    SOURCE_NOT_FOUND = "SOURCE_NOT_FOUND"
    VARIANT_NOT_FOUND = "VARIANT_NOT_FOUND"
    # ER04 INTEGRITY
    HASH_MISMATCH = "HASH_MISMATCH"
    # ER05 INGEST
    PARSER_UNSUPPORTED = "PARSER_UNSUPPORTED"
    PARSE_FAILED = "PARSE_FAILED"
    # ER06 INGEST_QA
    CRITICAL_CONTENT_LOSS = "CRITICAL_CONTENT_LOSS"
    QUALITY_HOLD = "QUALITY_HOLD"
    QA_PROFILE_UNKNOWN = "QA_PROFILE_UNKNOWN"
    # ER07 ADMISSION
    ADMISSION_UNSIGNED = "ADMISSION_UNSIGNED"
    POLICY_VERSION_MISMATCH = "POLICY_VERSION_MISMATCH"
    # ER08 SCOPE
    SCOPE_DISALLOWED = "SCOPE_DISALLOWED"
    # ER09 CONFIG
    CONFIG_MISMATCH = "CONFIG_MISMATCH"
    BUILD_CONFIG_INVALID = "BUILD_CONFIG_INVALID"
    CHUNK_CONFIG_INVALID = "CHUNK_CONFIG_INVALID"
    # ER10 BUILD
    BUILD_NOT_AVAILABLE = "BUILD_NOT_AVAILABLE"
    BUILD_MODE_DENIED = "BUILD_MODE_DENIED"
    # ER11 BUILD
    INDEX_BUILD_FAILED = "INDEX_BUILD_FAILED"
    BUILD_NOT_VALIDATED = "BUILD_NOT_VALIDATED"
    # ER12 BUILD
    POSTBUILD_CHECK_FAILED = "POSTBUILD_CHECK_FAILED"
    # ER13 INDEX
    INDEX_STALE = "INDEX_STALE"
    BUILD_RETIRED = "BUILD_RETIRED"
    # ER14 RETRIEVAL
    RETRIEVER_UNAVAILABLE = "RETRIEVER_UNAVAILABLE"
    VECTOR_VERSION_MISMATCH = "VECTOR_VERSION_MISMATCH"
    # ER15 EVIDENCE
    EVIDENCE_PROVENANCE_INVALID = "EVIDENCE_PROVENANCE_INVALID"
    CANDIDATE_BUILD_MISMATCH = "CANDIDATE_BUILD_MISMATCH"
    # ER16 CONFLICT
    CLAIM_SCOPE_UNDETERMINED = "CLAIM_SCOPE_UNDETERMINED"
    CONFLICT_POLICY_UNAVAILABLE = "CONFLICT_POLICY_UNAVAILABLE"
    # ER17 TRUST
    TRUST_GATE_FAILED = "TRUST_GATE_FAILED"
    VERIFICATION_INSUFFICIENT = "VERIFICATION_INSUFFICIENT"
    # ER18 CITATION
    INVALID_CITATION = "INVALID_CITATION"
    CITATION_NOT_FOUND = "CITATION_NOT_FOUND"
    # ER19 MODEL
    MODEL_PROVIDER_ERROR = "MODEL_PROVIDER_ERROR"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
    OUTPUT_SCHEMA_INVALID = "OUTPUT_SCHEMA_INVALID"
    # ER20 GAP
    GAP_INELIGIBLE = "GAP_INELIGIBLE"
    # ER21 EVAL
    GOLD_NOT_ADJUDICATED = "GOLD_NOT_ADJUDICATED"
    QREL_BUILD_MISMATCH = "QREL_BUILD_MISMATCH"
    # ER22 EVAL
    EVAL_LEAKAGE_RISK = "EVAL_LEAKAGE_RISK"
    BUILD_NOT_EVAL_ELIGIBLE = "BUILD_NOT_EVAL_ELIGIBLE"
    # ER23 AUDIT
    AUDIT_WRITE_FAILED = "AUDIT_WRITE_FAILED"
    TELEMETRY_REDACTION_FAILED = "TELEMETRY_REDACTION_FAILED"
    # ER24 IDEMPOTENCY (V3.2: also PC05, only for a different request_digest)
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    # ER25 INTERNAL (V3.2 V32-08): unexpected faults only, always redacted
    INTERNAL_ERROR = "INTERNAL_ERROR"
    # ER26 EXTRACTION (V3.2 O-11): extraction exists but is not EXTRACTED yet
    EXTRACTION_NOT_READY = "EXTRACTION_NOT_READY"


V31_ERROR_CODES = frozenset(ErrorCode) - {ErrorCode.INTERNAL_ERROR, ErrorCode.EXTRACTION_NOT_READY}


class ContractError(Exception):
    """A typed failure carrying one public ER code."""

    def __init__(self, code: ErrorCode, message: str, details: dict[str, Any] | None = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.details = details

    def envelope(self, trace_id: UUID4) -> ErrorEnvelope:
        return ErrorEnvelope(
            code=self.code, message=self.message, trace_id=trace_id, details=self.details
        )


class IllegalTransitionError(Exception):
    """Internal typed error for a lifecycle transition not allowed by ST01-ST06.

    Not a public ER code: a programming error surfaced as redacted ER25 (V32-08).
    """

    def __init__(self, machine: str, current: str, requested: str):
        super().__init__(f"{machine}: illegal transition {current} -> {requested}")
        self.machine = machine
        self.current = current
        self.requested = requested


class ImmutablePayloadConflict(Exception):
    """Internal integrity failure (V32-04, O2): an existing immutable ID with another payload.

    Never a public code: the boundary records a private incident with diagnostic
    ``IMMUTABLE_PAYLOAD_CONFLICT`` and answers with a redacted ER25 INTERNAL_ERROR.
    """

    diagnostic = "IMMUTABLE_PAYLOAD_CONFLICT"

    def __init__(self, record_kind: str, record_id: str):
        super().__init__(f"{self.diagnostic}: {record_kind} {record_id}")
        self.record_kind = record_kind
        self.record_id = record_id


class ErrorEnvelope(BaseModel):
    """DF12 ErrorEnvelope{code,message,trace_id,details?}."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: ErrorCode
    message: str
    trace_id: UUID4
    details: dict[str, Any] | None = None
