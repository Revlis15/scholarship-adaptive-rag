"""SC06 ParserRun, SC07 CanonicalBlock, SC31 TableContextSpec, PC05/PC06 DTOs, ST01."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt

from sarag.contracts.errors import IllegalTransitionError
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
    """SC07."""

    model_config = _FROZEN

    block_id: SHA256Hex
    parser_run_id: UUID4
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


class ParserState(StrEnum):
    """ST01: QUEUED -> RUNNING -> PARSED | FAILED | HOLD."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    PARSED = "PARSED"
    FAILED = "FAILED"
    HOLD = "HOLD"


PARSER_TRANSITIONS: dict[ParserState, frozenset[ParserState]] = {
    ParserState.QUEUED: frozenset({ParserState.RUNNING}),
    ParserState.RUNNING: frozenset({ParserState.PARSED, ParserState.FAILED, ParserState.HOLD}),
    # Terminal: remediation is a new ParserRun, never an in-place status change.
    ParserState.PARSED: frozenset(),
    ParserState.FAILED: frozenset(),
    ParserState.HOLD: frozenset(),
}


class ParserRun(BaseModel):
    """SC06."""

    model_config = _FROZEN

    parser_run_id: UUID4
    variant_id: UUID4
    artifact_id: UUID4
    parser_id: NonEmptyStr
    parser_version: NonEmptyStr
    config_hash: SHA256Hex
    status: ParserState
    clean_sha256: SHA256Hex | None = None
    warnings: list[Finding] | None = None
    normalized_at: AwareDatetime | None = None

    def transition(
        self, new_status: ParserState, *, critical_findings: int = 0, **changes: object
    ) -> ParserRun:
        if new_status not in PARSER_TRANSITIONS[self.status]:
            raise IllegalTransitionError("ParserRun", self.status, new_status)
        if new_status is ParserState.PARSED and critical_findings > 0:
            # ST01: critical loss -> HOLD; PARSED is never forced past an omission.
            raise IllegalTransitionError("ParserRun", self.status, new_status)
        return self.model_copy(update={"status": new_status, **changes})


class ParseRequest(BaseModel):
    """PC05 input."""

    model_config = _FROZEN

    variant_id: UUID4
    artifact_id: UUID4
    sha256: SHA256Hex
    mime: NonEmptyStr
    parser_config_hash: SHA256Hex


class CanonicalDocument(BaseModel):
    """PC05 output."""

    model_config = _FROZEN

    parser_run_id: UUID4
    blocks: list[CanonicalBlock]
    locators: list[TypedLocator]
    warnings: list[Finding]
    clean_sha256: SHA256Hex


class QAProfile(BaseModel):
    """PC06 QAProfile: deterministic technical checks only (never source approval)."""

    model_config = _FROZEN

    profile_id: NonEmptyStr
    profile_version: NonEmptyStr
    min_blocks: PositiveInt = 1
    require_table_header_lineage: bool = True
    require_footnote_resolution: bool = True
    expected_list_count: NonNegativeInt | None = None


class ParseQA(BaseModel):
    """PC06 output. Technical QA status never equals human source approval."""

    model_config = _FROZEN

    status: Literal["PASS", "WARN", "HOLD"]
    findings: list[Finding]
    critical_omissions: list[str]
