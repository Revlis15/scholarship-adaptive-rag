"""V3.2 r3.1: SC06 ParserRun (logical extraction), SC07 CanonicalBlock, SC31 TableContextSpec,
SC33 ParserAttempt, SC34 QAAssessment, PC05/PC06 DTOs and ST01 (V3.2 extraction lifecycle)."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
    model_validator,
)

from sarag.contracts.errors import ErrorCode, IllegalTransitionError
from sarag.contracts.ids import UUID4, NonEmptyStr, SHA256Hex
from sarag.contracts.locators import BBox, TypedLocator

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class BlockKind(StrEnum):
    # V3.1 names BlockKind without values; these are the M1 adapter vocabulary.
    HEADING = "HEADING"
    PARAGRAPH = "PARAGRAPH"
    LIST = "LIST"
    TABLE = "TABLE"
    FOOTNOTE = "FOOTNOTE"


class Severity(StrEnum):
    INFO = "INFO"
    WARN = "WARN"
    CRITICAL = "CRITICAL"


class Finding(BaseModel):
    model_config = _FROZEN

    code: NonEmptyStr
    severity: Severity
    message: str
    locator: TypedLocator | None = None


class HeaderRef(BaseModel):
    """Reference to a header cell by grid position (row/col are 0-based)."""

    model_config = _FROZEN

    row_index: NonNegativeInt
    col_index: NonNegativeInt
    text: str


class CellRange(BaseModel):
    """Inclusive, 0-based grid range of a merged cell."""

    model_config = _FROZEN

    first_row: NonNegativeInt
    first_col: NonNegativeInt
    last_row: NonNegativeInt
    last_col: NonNegativeInt


class GridDimensions(BaseModel):
    model_config = _FROZEN

    rows: PositiveInt
    cols: PositiveInt


class TableCellSpec(BaseModel):
    """SC31 cell: anchor slot of a (possibly merged) cell.

    ``text`` is "" for a genuinely empty cell; slots covered by a merge are not emitted.
    """

    model_config = _FROZEN

    row_index: NonNegativeInt
    col_index: NonNegativeInt
    rowspan: PositiveInt = 1
    colspan: PositiveInt = 1
    text: str | None = None
    row_header_refs: list[HeaderRef] = Field(default_factory=list)
    col_header_refs: list[HeaderRef] = Field(default_factory=list)


class TableContextSpec(BaseModel):
    """SC31."""

    model_config = _FROZEN

    table_id: NonEmptyStr
    origin_locator: TypedLocator
    grid_dimensions: GridDimensions
    cells: list[TableCellSpec]
    column_header_paths: list[list[HeaderRef]] | None = None
    row_header_paths: list[list[HeaderRef]] | None = None
    merged_ranges: list[CellRange] | None = None
    footnote_refs: list[TypedLocator] | None = None
    page_bbox: BBox | None = None


class TableGeometry(BaseModel):
    """Physical grid edges (PDF points) so each cell's original bbox is recoverable."""

    model_config = _FROZEN

    page: PositiveInt
    row_edges: list[float]
    col_edges: list[float]

    def cell_bbox(self, row: int, col: int, rowspan: int = 1, colspan: int = 1) -> BBox:
        return BBox(
            x0=self.col_edges[col],
            top=self.row_edges[row],
            x1=self.col_edges[col + colspan],
            bottom=self.row_edges[row + rowspan],
        )


class CanonicalBlock(BaseModel):
    """SC07. ``block_id`` is stable across rebuilds (V32-04)."""

    model_config = _FROZEN

    block_id: SHA256Hex
    parser_run_id: SHA256Hex
    kind: BlockKind
    text: str
    locator: TypedLocator
    ordinal: NonNegativeInt
    section_path: list[str] | None = None
    table_context: TableContextSpec | None = None
    table_geometry: TableGeometry | None = None
    merged_cells: list[CellRange] | None = None
    header_lineage: list[HeaderRef] | None = None
    generated: bool | None = None


def canonical_variant_field(data: Any) -> Any:
    """V32-01: ``variant_id`` is a read alias of ``source_variant_id``; never a second ID."""
    if isinstance(data, dict) and "variant_id" in data:
        data = dict(data)
        legacy = data.pop("variant_id")
        if "source_variant_id" in data and str(data["source_variant_id"]) != str(legacy):
            raise ValueError("variant_id and source_variant_id carry different values")
        data.setdefault("source_variant_id", legacy)
    return data


class ExtractionState(StrEnum):
    """ST01 (V3.2): extraction lifecycle, separate from QA disposition (D1)."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    EXTRACTED = "EXTRACTED"
    FAILED = "FAILED"
    RETRY_EXHAUSTED = "RETRY_EXHAUSTED"


EXTRACTION_TRANSITIONS: dict[ExtractionState, frozenset[ExtractionState]] = {
    ExtractionState.QUEUED: frozenset({ExtractionState.RUNNING}),
    ExtractionState.RUNNING: frozenset(
        {ExtractionState.EXTRACTED, ExtractionState.FAILED, ExtractionState.RETRY_EXHAUSTED}
    ),
    # Only an authorized supervised requeue takes this edge (V32-03, O5).
    ExtractionState.RETRY_EXHAUSTED: frozenset({ExtractionState.QUEUED}),
    ExtractionState.EXTRACTED: frozenset(),
    ExtractionState.FAILED: frozenset(),
}
NOT_READY_STATES = frozenset(
    {ExtractionState.QUEUED, ExtractionState.RUNNING, ExtractionState.RETRY_EXHAUSTED}
)


class ParserRun(BaseModel):
    """SC06 (V3.2): the logical extraction result, identified by a deterministic SHA-256."""

    model_config = _FROZEN

    parser_run_id: SHA256Hex
    source_variant_id: UUID4
    artifact_id: UUID4
    raw_sha256: SHA256Hex
    parser_id: NonEmptyStr
    parser_version: NonEmptyStr
    config_hash: SHA256Hex
    request_digest: SHA256Hex
    extraction_state: ExtractionState
    clean_sha256: SHA256Hex | None = None
    warnings: list[Finding] | None = None

    _variant_alias = model_validator(mode="before")(canonical_variant_field)

    @property
    def variant_id(self) -> UUID4:
        return self.source_variant_id

    def transition(self, new_state: ExtractionState, **changes: object) -> ParserRun:
        if new_state not in EXTRACTION_TRANSITIONS[self.extraction_state]:
            raise IllegalTransitionError("Extraction", self.extraction_state, new_state)
        return self.model_copy(update={"extraction_state": new_state, **changes})


class AttemptState(StrEnum):
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED_TRANSIENT = "FAILED_TRANSIENT"
    FAILED_DETERMINISTIC = "FAILED_DETERMINISTIC"


class BatchState(StrEnum):
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ErrorClass(StrEnum):
    TRANSIENT = "TRANSIENT"
    DETERMINISTIC = "DETERMINISTIC"


RequeueRef = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")]


class ParserAttempt(BaseModel):
    """SC33. Append-only: 1 extraction -> N batches -> N attempts per batch."""

    model_config = _FROZEN

    execution_attempt_id: UUID4
    execution_batch_id: UUID4
    batch_no: PositiveInt
    parser_run_id: SHA256Hex
    attempt_no: PositiveInt
    attempt_state: AttemptState
    batch_state: BatchState
    started_at: AwareDatetime
    finished_at: AwareDatetime | None = None
    error_code: ErrorCode | None = None
    error_class: ErrorClass | None = None
    requeue_ref: RequeueRef | None = None

    @model_validator(mode="after")
    def _requeue_ref_rule(self) -> Self:
        if (self.batch_no > 1) != (self.requeue_ref is not None):
            raise ValueError("requeue_ref is required exactly when batch_no > 1")
        return self


class ParseRequest(BaseModel):
    """PC05 input (``variant_id`` accepted as the legacy alias, V32-01)."""

    model_config = _FROZEN

    source_variant_id: UUID4
    artifact_id: UUID4
    sha256: SHA256Hex
    mime: NonEmptyStr
    parser_config_hash: SHA256Hex

    _variant_alias = model_validator(mode="before")(canonical_variant_field)

    @property
    def variant_id(self) -> UUID4:
        return self.source_variant_id


class CanonicalDocument(BaseModel):
    """PC05 output; returned only for an EXTRACTED extraction. Immutable."""

    model_config = _FROZEN

    parser_run_id: SHA256Hex
    blocks: list[CanonicalBlock]
    locators: list[TypedLocator]
    warnings: list[Finding]
    clean_sha256: SHA256Hex


class PermittedExclusion(BaseModel):
    model_config = _FROZEN

    finding_code: NonEmptyStr
    locator: TypedLocator | None = None
    reason: NonEmptyStr
    excluded_from_index: bool

    def covers(self, finding: Finding) -> bool:
        return self.finding_code == finding.code and (
            self.locator is None or self.locator == finding.locator
        )


class QAProfile(BaseModel):
    """PC06 QAProfile: deterministic technical checks only (never source approval)."""

    model_config = _FROZEN

    profile_id: NonEmptyStr
    profile_version: NonEmptyStr
    min_blocks: PositiveInt = 1
    require_table_header_lineage: bool = True
    require_footnote_resolution: bool = True
    expected_list_count: NonNegativeInt | None = None
    expected_table_count: NonNegativeInt | None = None
    # Versioned policy: WARN findings this profile documents as permitted (V32-07).
    permitted_exclusions: list[PermittedExclusion] = Field(default_factory=list)


# Findings that record content the parser itself already removed from clean text (T32).
PARSER_REMOVED_FINDINGS = frozenset({"INJECTED_CONTENT_REMOVED"})
# CRITICAL findings raised by a heuristic with a measured false-positive rate (R3, D4); only
# these may be adjudicated by HUMAN_REVIEW. Any other CRITICAL is material content loss or a
# structural defect and needs a new extraction (V32-05).
ADJUDICABLE_CRITICAL_FINDINGS = frozenset({"UNVERIFIED_TABLE_STRUCTURE"})


def _adjudicated(finding: Finding, exclusions: list[PermittedExclusion]) -> bool:
    return finding.code in ADJUDICABLE_CRITICAL_FINDINGS and any(
        e.locator is not None and e.covers(finding) for e in exclusions
    )


QAStatus = Literal["PASS", "WARN", "HOLD"]


class ParseQA(BaseModel):
    """PC06 technical result; becomes the payload of an SC34 assessment."""

    model_config = _FROZEN

    status: QAStatus
    findings: list[Finding]
    critical_omissions: list[str]


class AssessorKind(StrEnum):
    AUTOMATED = "AUTOMATED"
    HUMAN_REVIEW = "HUMAN_REVIEW"


class QAAssessment(BaseModel):
    """SC34. Append-only, versioned QA disposition of one extraction (D1, O6)."""

    model_config = _FROZEN

    qa_assessment_id: UUID4
    parser_run_id: SHA256Hex
    qa_profile_id: NonEmptyStr
    qa_profile_version: NonEmptyStr
    assessment_revision: PositiveInt
    submission_key: SHA256Hex
    status: QAStatus
    findings: list[Finding]
    critical_omissions: list[str]
    assessor_kind: AssessorKind
    assessed_at: AwareDatetime
    permitted_exclusions: list[PermittedExclusion] | None = None
    reviewer_ref: NonEmptyStr | None = None
    supersedes_qa_assessment_id: UUID4 | None = None
    evidence_ref: NonEmptyStr | None = None
    evidence_sha256: SHA256Hex | None = None

    @model_validator(mode="after")
    def _human_review_evidence(self) -> Self:
        if self.assessor_kind is AssessorKind.HUMAN_REVIEW and not (
            self.reviewer_ref and self.evidence_ref and self.evidence_sha256
        ):
            raise ValueError("HUMAN_REVIEW requires reviewer_ref, evidence_ref and evidence_sha256")
        return self

    @property
    def allows_indexing(self) -> bool:
        """PASS, or WARN where every WARN finding is covered by a permitted exclusion.

        Never with critical omissions, and never with a CRITICAL finding unless it is an
        adjudicable heuristic covered by an exact-locator adjudication (review B3). A WARN
        finding must be covered by a permitted exclusion whatever the status, so a PASS label
        cannot make an uncovered WARN indexable (review B4)."""
        if self.status == "HOLD" or self.critical_omissions:
            return False
        exclusions = self.permitted_exclusions or []
        if any(
            f.severity is Severity.CRITICAL and not _adjudicated(f, exclusions)
            for f in self.findings
        ):
            return False
        warns = [f for f in self.findings if f.severity is Severity.WARN]
        if not all(any(e.covers(f) for e in exclusions) for f in warns):
            return False
        return self.status == "PASS" or bool(exclusions)


class LegacyStatus(StrEnum):
    """V3.1 ST01 labels kept only as a derived compatibility view (contract §3.3)."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    PARSED = "PARSED"
    HOLD = "HOLD"
    FAILED = "FAILED"


def legacy_status(run: ParserRun, effective: QAAssessment | None) -> LegacyStatus:
    state = run.extraction_state
    if state is ExtractionState.EXTRACTED:
        indexable = effective is not None and effective.allows_indexing
        return LegacyStatus.PARSED if indexable else LegacyStatus.HOLD
    if state in (ExtractionState.FAILED, ExtractionState.RETRY_EXHAUSTED):
        return LegacyStatus.FAILED
    return LegacyStatus(state.value)
