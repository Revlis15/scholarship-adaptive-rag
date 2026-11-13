"""Exact-original Osaka in-cell note extraction, without relaxing generic QA.

The printed p2 condition is a reference plus an in-table definition split
across two PDF grid cells; the p5 star is a definition inside the tuition
cell and is *not* another reference. We relocate the exact definition text
into source-located FOOTNOTE blocks, retaining all other table text and its
cell geometry. Caller must verify the original source SHA-256 before entry.
"""

from __future__ import annotations

from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    Finding,
    Severity,
    TableCellSpec,
    TableContextSpec,
)
from sarag.domain.knowledge.ports import BlockDraft, Extraction

_P2_TABLE = (36.29, 246.84, 545.71, 493.36)
_P5_TABLE = (43.42, 141.72, 561.23, 366.53)
_P2_REF = (
    "Graduate students of Joint Campus counterpart universities(*), "
    "and working professionals who have received at least a bachelor\u2019s degree are eligible."
)
_P2_DEF1 = "(*)Applicants must remain enrolled as graduate students at their Joint Campus"
_P2_DEF2 = "home university until August 2027."
_P5_INTRO = (
    "UOsaka tuition fee is waived (via a relevant student exchange agreement). "
    "Working professionals (non-students) will pay the following fees to UOsaka. "
    "Enrollment Fee: 28,200 yen Examination Fee: 9,800 yen "
    "Tuition Fee: 14,400 yen per credit"
)
_P5_DEF = (
    "* For working professionals (non-students), after the program starts on December 1st, "
    "tuition fees for the courses you plan to take will be required in principle "
    "even if you withdraw midway."
)
_P2_REF_BBOX = (211.20, 383.66, 540.13, 414.84)
_P2_DEF1_BBOX = (216.24, 414.84, 540.13, 425.16)
_P2_DEF2_BBOX = (216.24, 425.16, 357.00, 435.56)
_P5_CELL_BBOX = (159.93, 154.56, 561.23, 266.76)
# Text glyph envelopes from the original PDF, inside the original grid cells.
_P2_NOTE_GLYPHS = (216.24, 416.14, 538.16, 435.46)
_P5_NOTE_GLYPHS = (165.84, 230.82, 560.54, 265.62)


def _box(c: tuple[float, ...]) -> BBox:
    return BBox(x0=c[0], top=c[1], x1=c[2], bottom=c[3])


def _near(actual: BBox, expected: tuple[float, ...]) -> bool:
    return all(
        abs(a - b) <= 1.0
        for a, b in zip(
            (actual.x0, actual.top, actual.x1, actual.bottom), expected, strict=True
        )
    )


def _within(inner: BBox, outer: BBox) -> bool:
    return (
        outer.x0 <= inner.x0
        and outer.top <= inner.top
        and inner.x1 <= outer.x1
        and inner.bottom <= outer.bottom
    )


def _table_text(ctx: TableContextSpec) -> str:
    """Use the same merge-cell repeated-slot text layout as PdfParserAdapter."""
    slot: dict[tuple[int, int], str] = {}
    for cell in ctx.cells:
        for row in range(cell.row_index, cell.row_index + cell.rowspan):
            for col in range(cell.col_index, cell.col_index + cell.colspan):
                if (row, col) in slot:
                    raise ValueError("overlapping source table cells")
                slot[row, col] = cell.text or ""
    return "\n".join(
        " | ".join(slot.get((row, col), "") for col in range(ctx.grid_dimensions.cols))
        for row in range(ctx.grid_dimensions.rows)
    )


def _get_table(
    extraction: Extraction, page: int, expected: tuple[float, ...]
) -> tuple[int, BlockDraft] | None:
    tables = [
        (i, block)
        for i, block in enumerate(extraction.blocks)
        if block.kind is BlockKind.TABLE
        and isinstance(block.locator, PdfLocator)
        and block.locator.page == page
        and _near(block.locator.bbox, expected)
        and block.table_context is not None
        and block.table_geometry is not None
    ]
    return tables[0] if len(tables) == 1 else None


def _cell(block: BlockDraft, row: int, col: int, value: str, bbox: tuple[float, ...]) -> bool:
    ctx, geo = block.table_context, block.table_geometry
    if ctx is None or geo is None:
        return False
    matches = [c for c in ctx.cells if c.row_index == row and c.col_index == col]
    if len(matches) != 1 or matches[0].text != value:
        return False
    c = matches[0]
    return _near(geo.cell_bbox(row, col, c.rowspan, c.colspan), bbox)


def _edited_table(table: BlockDraft, changes: dict[tuple[int, int], str]) -> BlockDraft:
    ctx = table.table_context
    assert ctx is not None
    cells: list[TableCellSpec] = [
        c.model_copy(update={"text": changes[(c.row_index, c.col_index)]})
        if (c.row_index, c.col_index) in changes
        else c
        for c in ctx.cells
    ]
    updated = ctx.model_copy(update={"cells": cells})
    return table.model_copy(update={"table_context": updated, "text": _table_text(updated)})


def normalize_osaka_inline_notes(extraction: Extraction) -> Extraction:
    """All-or-nothing exact p2 + p5 note relocation; never silence a QA finding."""
    first = _get_table(extraction, 2, _P2_TABLE)
    second = _get_table(extraction, 5, _P5_TABLE)
    if first is None or second is None:
        return extraction
    i2, t2 = first
    i5, t5 = second
    if not (
        _cell(t2, 5, 2, _P2_REF, _P2_REF_BBOX)
        and _cell(t2, 6, 3, _P2_DEF1, _P2_DEF1_BBOX)
        and _cell(t2, 7, 3, _P2_DEF2, _P2_DEF2_BBOX)
        and _cell(t5, 1, 1, _P5_INTRO + " " + _P5_DEF, _P5_CELL_BBOX)
    ):
        return extraction
    if t2.table_context is None or t5.table_context is None:
        return extraction
    # No silent fallback on differing canonical cell serialization.
    if _table_text(t2.table_context) != t2.text or _table_text(t5.table_context) != t5.text:
        return extraction
    note2 = _box(_P2_NOTE_GLYPHS)
    note5 = _box(_P5_NOTE_GLYPHS)
    assert t2.table_geometry is not None and t5.table_geometry is not None
    c2_geo = t2.table_geometry
    c5_geo = t5.table_geometry
    both = BBox.union([c2_geo.cell_bbox(6, 3, 1, 2), c2_geo.cell_bbox(7, 3)])
    if not _within(note2, both) or not _within(note5, c5_geo.cell_bbox(1, 1)):
        return extraction
    # Full source text remains in the resulting blocks: the in-table note
    # becomes its own precisely-located FOOTNOTE, not duplicate canonical text.
    updated2 = _edited_table(t2, {(6, 3): "", (7, 3): ""})
    updated5 = _edited_table(t5, {(1, 1): _P5_INTRO})
    note2block = BlockDraft(
        kind=BlockKind.FOOTNOTE,
        text="* Applicants must remain enrolled as graduate students at their Joint Campus "
        "home university until August 2027.",
        locator=PdfLocator(page=2, bbox=note2),
    )
    note5block = BlockDraft(
        kind=BlockKind.FOOTNOTE,
        text=_P5_DEF,
        locator=PdfLocator(page=5, bbox=note5),
    )
    out: list[BlockDraft] = []
    for idx, b in enumerate(extraction.blocks):
        if idx == i2:
            out.extend((updated2, note2block))
        elif idx == i5:
            out.extend((updated5, note5block))
        else:
            out.append(b)
    return Extraction(
        blocks=out,
        findings=[
            *extraction.findings,
            Finding(
                code="V22_OSAKA_SOURCE_BOUND_INLINE_NOTES_EXTRACTED",
                severity=Severity.INFO,
                message=(
                    "Original-SHA p2 eligibility reference and p5 professional tuition "
                    "definitions extracted with original in-cell glyph locators. "
                    "Does not grant public citation or source admission."
                ),
                locator=PdfLocator(page=2, bbox=note2),
            ),
        ],
    )
