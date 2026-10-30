"""PC05 ParserPort, PC06 SourceQuality port, repositories and the parser adapter SPI."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from sarag.contracts.locators import TypedLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalDocument,
    CellRange,
    Finding,
    HeaderRef,
    ParseQA,
    ParserAttempt,
    ParseRequest,
    ParserRun,
    QAAssessment,
    QAProfile,
    TableContextSpec,
    TableGeometry,
)
from sarag.domain.source.models import SourceScope, SourceVariant


class BlockDraft(BaseModel):
    """Adapter output before the service normalizes it and assigns IDs and ordinals."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: BlockKind
    text: str
    locator: TypedLocator
    section_path: list[str] | None = None
    table_context: TableContextSpec | None = None
    table_geometry: TableGeometry | None = None
    merged_cells: list[CellRange] | None = None
    header_lineage: list[HeaderRef] | None = None


class Extraction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    blocks: list[BlockDraft]
    findings: list[Finding] = Field(default_factory=list)


class TransientExtractionError(Exception):
    """Raised by an adapter for a retryable infrastructure fault (I/O, provider, timeout).

    Any other exception from ``extract`` is a deterministic PARSE_FAILED (V32-03).
    """


class ParserAdapter(Protocol):
    parser_id: str
    parser_version: str
    mimes: frozenset[str]

    @property
    def config_hash(self) -> str:
        """Must cover every option that changes output, including TEXT_NORMALIZATION."""
        ...

    def sniff(self, data: bytes) -> bool:
        """True when the magic bytes agree with this adapter's MIME types."""
        ...

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction: ...


class ParserPort(Protocol):
    def parse(self, request: ParseRequest) -> CanonicalDocument: ...


class SourceQualityPort(Protocol):
    def assess(
        self,
        document: CanonicalDocument,
        variant: SourceVariant,
        scope: SourceScope,
        profile: QAProfile,
    ) -> ParseQA: ...


class ExtractionRepository(Protocol):
    """Logical extractions (SC06), immutable documents and append-only attempts (SC33).

    Writing an existing immutable ID with a different payload raises
    ``ImmutablePayloadConflict``; it never overwrites.
    """

    def find(self, parser_run_id: str) -> ParserRun | None: ...

    def get(self, parser_run_id: str) -> ParserRun:
        """Raises INPUT_INVALID for an unknown ``parser_run_id``."""
        ...

    def create(self, run: ParserRun) -> None: ...

    def update_state(self, run: ParserRun) -> None: ...

    def put_document(self, document: CanonicalDocument) -> None: ...

    def document(self, parser_run_id: str) -> CanonicalDocument | None: ...

    def append_attempt(self, attempt: ParserAttempt) -> None: ...

    def attempts(self, parser_run_id: str) -> list[ParserAttempt]: ...


class QAAssessmentRepository(Protocol):
    def append(self, assessment: QAAssessment) -> None:
        """Rejects a non-sequential revision (strictly monotonic per run and profile)."""
        ...

    def by_submission_key(self, submission_key: str) -> QAAssessment | None: ...

    def history(
        self, parser_run_id: str, profile_id: str, profile_version: str
    ) -> list[QAAssessment]: ...


class QAReviewAuthorityPort(Protocol):
    """Server-side HUMAN_REVIEW authority (review B3/RB2): who may review, and the stored
    digest of each review evidence object. Never caller-declared."""

    def may_review(self, reviewer_ref: str) -> bool: ...

    def evidence_sha256(self, evidence_ref: str) -> str | None: ...


class RequeueAuthorizationPort(Protocol):
    """Server-side permission check for supervised requeue (O-12)."""

    def may_requeue(self, operator_id: str) -> bool: ...
