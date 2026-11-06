"""Per-table structure declarations (D665, D667, ADR-003).

The default parser assumption (one header row, first column as label) is wrong for forms and
layout tables. A declaration states the real structure of ONE table: it is bound to the source
bytes, the parser version and a fingerprint of the parsed grid, and it only counts once a real
reviewer approved it. A declaration never changes a QA rule: the table is parsed again with the
declared structure and QA runs on the result as usual, so a wrong declaration still fails.

If the source or the table changed, the declaration no longer matches: it is not applied and
the source gets the CRITICAL finding ``TABLE_DECLARATION_STALE`` until it is reviewed again.
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Iterable
from enum import StrEnum
from itertools import pairwise
from typing import Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    NonNegativeInt,
    PositiveInt,
    model_validator,
)

from sarag.contracts.ids import NonEmptyStr, SHA256Hex, SourceId, canonical_json, content_id
from sarag.contracts.locators import BBox, HtmlLocator, PdfLocator, TypedLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    CellRange,
    Finding,
    GridDimensions,
    HeaderRef,
    Severity,
    TableCellSpec,
    TableContextSpec,
)
from sarag.domain.knowledge.ports import BlockDraft, Extraction

STALE_CODE = "TABLE_DECLARATION_STALE"
INFERRED_HEADER_CODE = "HTML_TABLE_HEADER_INFERRED"
HEADERLESS_CODE = "HTML_TABLE_HEADERLESS"


class LayoutType(StrEnum):
    DATA_TABLE = "DATA_TABLE"  # real rows and columns: header lineage is required and checked
    GRID = "GRID"  # layout grid: no row/column relation, each row is read as text
    FORM = "FORM"  # form: label/value rows, each row is read as text
    # No header at all; each row is a whole record, so a merged label repeats on every row it spans.
    RECORDS = "RECORDS"


class ReviewStatus(StrEnum):
    PROPOSED = "PROPOSED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class TableDeclaration(BaseModel):
    """One reviewed statement about one table. ``label_column`` None means NONE."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: SourceId
    source_sha256: SHA256Hex
    parser_id: NonEmptyStr
    parser_version: NonEmptyStr
    page: PositiveInt | None = None
    element_path: NonEmptyStr | None = None
    table_fingerprint: SHA256Hex
    header_row_count: NonNegativeInt
    label_column: NonNegativeInt | None
    layout_type: LayoutType
    evidence_ref: NonEmptyStr
    evidence_sha256: SHA256Hex
    rationale: NonEmptyStr
    status: ReviewStatus = ReviewStatus.PROPOSED
    reviewer_id: NonEmptyStr | None = None
    approved_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.page is None) == (self.element_path is None):
            raise ValueError("a declaration names exactly one of page or element_path")
        if self.layout_type is LayoutType.DATA_TABLE and self.header_row_count < 1:
            raise ValueError("a DATA_TABLE has at least one header row")
        if self.layout_type is not LayoutType.DATA_TABLE and (
            self.header_row_count != 0 or self.label_column is not None
        ):
            raise ValueError("FORM, GRID and RECORDS declare no header rows and no label column")
        approved = self.status is ReviewStatus.APPROVED
        if approved != bool(self.reviewer_id and self.approved_at):
            raise ValueError("reviewer_id and approved_at are set exactly when APPROVED")
        return self


def table_fingerprint(table: TableContextSpec, page: int | None) -> str:
    """Hash of the parsed grid, independent of any declared header (it must not move when the
    declaration is applied) and of whitespace noise."""
    return content_id(
        "table_fingerprint",
        {
            "page": page,
            "rows": table.grid_dimensions.rows,
            "cols": table.grid_dimensions.cols,
            "cells": sorted(
                [
                    c.row_index,
                    c.col_index,
                    c.rowspan,
                    c.colspan,
                    " ".join(unicodedata.normalize("NFC", c.text or "").split()),
                ]
                for c in table.cells
            ),
        },
    )


def declarations_digest(declarations: Iterable[TableDeclaration]) -> str:
    items = sorted(d.model_dump(mode="json") for d in declarations)  # type: ignore[type-var]
    return hashlib.sha256(canonical_json(items)).hexdigest()


def _ref(cell: TableCellSpec) -> HeaderRef:
    return HeaderRef(row_index=cell.row_index, col_index=cell.col_index, text=cell.text or "")


def _dedupe(refs: list[HeaderRef]) -> list[HeaderRef]:
    return list({(h.row_index, h.col_index): h for h in refs}.values())


def with_header_structure(draft: BlockDraft, header_rows: int, label: int | None) -> BlockDraft:
    table = draft.table_context
    assert table is not None
    rows, cols = table.grid_dimensions.rows, table.grid_dimensions.cols
    slot: dict[tuple[int, int], TableCellSpec] = {
        (r, c): cell
        for cell in table.cells
        for r in range(cell.row_index, cell.row_index + cell.rowspan)
        for c in range(cell.col_index, cell.col_index + cell.colspan)
    }
    header_rows = min(header_rows, rows)
    col_paths = [
        list({id(s): _ref(s) for r in range(header_rows) if (s := slot.get((r, c)))}.values())
        for c in range(cols)
    ]
    row_paths = (
        None
        if label is None
        else [
            [_ref(s)] if r >= header_rows and (s := slot.get((r, label))) else []
            for r in range(rows)
        ]
    )
    cells = []
    for cell in table.cells:
        if cell.row_index < header_rows:
            cells.append(cell.model_copy(update={"col_header_refs": [], "row_header_refs": []}))
            continue
        span_rows = range(cell.row_index, cell.row_index + cell.rowspan)
        span_cols = range(cell.col_index, cell.col_index + cell.colspan)
        in_label = label is not None and label in span_cols
        cells.append(
            cell.model_copy(
                update={
                    "col_header_refs": _dedupe([h for c in span_cols for h in col_paths[c]]),
                    "row_header_refs": []
                    if row_paths is None or in_label
                    else _dedupe([h for r in span_rows for h in row_paths[r]]),
                }
            )
        )
    context = table.model_copy(
        update={"cells": cells, "column_header_paths": col_paths, "row_header_paths": row_paths}
    )
    return draft.model_copy(
        update={"table_context": context, "header_lineage": [h for p in col_paths for h in p]}
    )


def padding_columns(table: TableContextSpec, col_edges: list[float], max_width: float) -> set[int]:
    """Grid columns that exist only because a neighbouring row draws a cell margin.

    Require narrow, text-free strips crossed by merged text and paired margins around a text
    cell. A separate body cell keeps its column, even when empty. Every text cell keeps a real
    column. Remaining boundary ambiguity is handled without rewriting the grid below.
    """
    cols = table.grid_dimensions.cols
    narrow = {c for c in range(cols) if col_edges[c + 1] - col_edges[c] <= max_width}
    texts = [c for c in table.cells if (c.text or "").strip()]
    for cell in texts:
        spanned = set(range(cell.col_index, cell.col_index + cell.colspan))
        if spanned <= narrow:
            narrow -= spanned
    # A separately ruled empty body cell is evidence for a real column, even if a
    # merged title crosses it. Header margins alone are not data columns.
    header_rows = {h.row_index for path in table.column_header_paths or [] for h in path}
    for cell in table.cells:
        if cell.colspan == 1 and cell.row_index not in header_rows:
            narrow.discard(cell.col_index)
    padding = {c for c in narrow if any(x.col_index <= c < x.col_index + x.colspan for x in texts)}
    # A lone blank strip is not enough to identify cell padding. Require the
    # measured margin pattern on BOTH sides of at least one text-bearing cell.
    # This also retains a real blank column beside a merged row label.
    if not any(
        cell.col_index - 1 in padding and cell.col_index + cell.colspan in padding for cell in texts
    ):
        return set()
    return padding if cols - len(padding) >= 2 else set()


def without_padding_columns(draft: BlockDraft, padding: set[int], label: int | None) -> BlockDraft:
    """Close the given columns: a merged cell keeps only its real columns, so each logical cell
    fills one slot. Blank cells wholly inside are gone; every word of every cell is kept."""
    table, geometry = draft.table_context, draft.table_geometry
    assert table is not None and geometry is not None
    cols, rows = table.grid_dimensions.cols, table.grid_dimensions.rows
    kept = [c for c in range(cols) if c not in padding]
    new_col = {c: i for i, c in enumerate(kept)}
    # Keep the boundaries of the original text-bearing cells, not the start of
    # the next wide strip. Moving that boundary would enlarge a neighbour's
    # locator into another logical cell. Conflicting/underdetermined geometry
    # stays unchanged and is reported by the adapter.
    col_edges = geometry.col_edges
    edges = [col_edges[0]]
    for left, right in pairwise(kept):
        low, high = left + 1, right
        for cell in table.cells:
            if not (cell.text or "").strip():
                continue
            start, end = cell.col_index, cell.col_index + cell.colspan
            if start <= left < end <= right:
                low = max(low, end)
            if left < start <= right < end:
                high = min(high, start)
        if low != high:
            return draft
        edges.append(col_edges[low])
    edges.append(col_edges[-1])
    cells = []
    for cell in table.cells:
        real = [c for c in range(cell.col_index, cell.col_index + cell.colspan) if c in new_col]
        if real:
            update = {"col_index": new_col[real[0]], "colspan": len(real)}
            cells.append(cell.model_copy(update=update))
    cells.sort(key=lambda c: (c.row_index, c.col_index))
    merged = [
        CellRange(
            first_row=c.row_index,
            first_col=c.col_index,
            last_row=c.row_index + c.rowspan - 1,
            last_col=c.col_index + c.colspan - 1,
        )
        for c in cells
        if c.rowspan > 1 or c.colspan > 1
    ]
    grid = {
        (y, x): c
        for c in cells
        for y in range(c.row_index, c.row_index + c.rowspan)
        for x in range(c.col_index, c.col_index + c.colspan)
    }
    # Do not silently replace an inconsistent input with a plausible grid.
    occupied = sum(c.rowspan * c.colspan for c in cells)
    if occupied != len(grid) or len(grid) != rows * len(kept):
        return draft
    if sorted((c.text or "") for c in table.cells if (c.text or "").strip()) != sorted(
        (c.text or "") for c in cells if (c.text or "").strip()
    ):
        return draft
    rebuilt = draft.model_copy(
        update={
            "text": "\n".join(
                " | ".join(
                    (grid[(y, x)].text or "") if (y, x) in grid else "" for x in range(len(kept))
                )
                for y in range(rows)
            ),
            "table_context": table.model_copy(
                update={
                    "cells": cells,
                    "grid_dimensions": GridDimensions(rows=rows, cols=len(kept)),
                    "merged_ranges": merged,
                }
            ),
            "table_geometry": geometry.model_copy(update={"col_edges": edges}),
            "merged_cells": merged,
        }
    )
    header_rows = {h.row_index for path in table.column_header_paths or [] for h in path}
    return with_header_structure(rebuilt, max(header_rows, default=-1) + 1, label)


def _fragment_groups(table: TableContextSpec, continued: frozenset[int]) -> list[list[int]]:
    """Groups of adjacent grid rows that are one visual row.

    Some exported tables draw extra lines, so one row becomes several grid rows tied together by
    merged cells. Two rows join only when a merged cell really spans both and no column would
    hold two different texts, so values never move to another row. Rows with no text at all and
    no merged cell reaching them are dropped later: they carry nothing.

    A row in ``continued`` has no visible rule above it (the adapter checked the page). With a
    merged cell also spanning both rows, two texts in one column are one wrapped cell.
    """
    rows, cols = table.grid_dimensions.rows, table.grid_dimensions.cols
    slot: dict[tuple[int, int], TableCellSpec] = {
        (r, c): cell
        for cell in table.cells
        for r in range(cell.row_index, cell.row_index + cell.rowspan)
        for c in range(cell.col_index, cell.col_index + cell.colspan)
    }
    groups: list[list[int]] = [[0]] if rows else []
    for r in range(1, rows):
        shared = False
        conflict = False
        current = groups[-1]
        for c in range(cols):
            below = slot.get((r, c))
            above = [slot[(y, c)] for y in current if (y, c) in slot]
            if below is not None and any(a is below for a in above):
                shared = True
            elif (below is not None and (below.text or "").strip()) and any(
                (a.text or "").strip() for a in above
            ):
                conflict = True
        if shared and (not conflict or r in continued):
            current.append(r)
        else:
            groups.append([r])
    return groups


def normalize_table(
    draft: BlockDraft,
    header_rows: int,
    label: int | None,
    *,
    continued: frozenset[int] = frozenset(),
) -> BlockDraft:
    """Join fragment rows and drop empty rows; every word of every cell is kept (asserted)."""
    table = draft.table_context
    assert table is not None
    groups = _fragment_groups(table, continued)
    blank = [
        g
        for g in groups
        if not any(
            (c.text or "").strip()
            for c in table.cells
            if c.row_index in g or (c.row_index < g[0] < c.row_index + c.rowspan)
        )
    ]
    kept = [g for g in groups if g not in blank]
    if not kept or (len(kept) == table.grid_dimensions.rows):
        return draft
    new_row = {r: i for i, g in enumerate(kept) for r in g}
    # A dropped empty row hands its index to the next kept row, for spans that cross it.
    last = len(kept) - 1
    for r in range(table.grid_dimensions.rows):
        if r not in new_row:
            later = [new_row[y] for y in range(r + 1, table.grid_dimensions.rows) if y in new_row]
            new_row[r] = later[0] if later else last
    cells: dict[tuple[int, int], TableCellSpec] = {}
    for cell in sorted(table.cells, key=lambda c: (c.row_index, c.col_index)):
        first = new_row[cell.row_index]
        final = new_row[cell.row_index + cell.rowspan - 1]
        in_blank = any(cell.row_index in g for g in blank)
        if in_blank and not (cell.text or "").strip() and cell.rowspan == 1:
            continue
        key = (first, cell.col_index)
        previous = cells.get(key)
        if previous is not None and (previous.text or "").strip():
            if cell.row_index in continued and (cell.text or "").strip():
                wrapped = f"{previous.text} {cell.text}"
                cells[key] = previous.model_copy(update={"text": wrapped})
            continue
        cells[key] = cell.model_copy(
            update={
                "row_index": first,
                "rowspan": max(final - first + 1, previous.rowspan if previous else 1),
                "col_header_refs": [],
                "row_header_refs": [],
            }
        )
    before = sorted(w for c in table.cells for w in (c.text or "").split())
    after = sorted(w for c in cells.values() for w in (c.text or "").split())
    if before != after:  # never trade text for a tidier grid
        return draft
    occupied: set[tuple[int, int]] = set()
    placed: dict[tuple[int, int], TableCellSpec] = {}
    # Text first: two texts on one slot abort (QA keeps flagging that grid). An empty cell only
    # takes slots that are still free; a leftover slot gets an empty cell of its own.
    for c in sorted(cells.values(), key=lambda c: not (c.text or "").strip()):
        slots = {
            (y, x)
            for y in range(c.row_index, c.row_index + c.rowspan)
            for x in range(c.col_index, c.col_index + c.colspan)
        }
        if slots & occupied:
            if (c.text or "").strip():
                return draft
            continue
        occupied |= slots
        placed[(c.row_index, c.col_index)] = c
    cells = placed
    for y in range(len(kept)):
        for x in range(table.grid_dimensions.cols):
            if (y, x) not in occupied:
                cells[(y, x)] = TableCellSpec(row_index=y, col_index=x, text="")
    new_cells = sorted(cells.values(), key=lambda c: (c.row_index, c.col_index))
    merged = [
        CellRange(
            first_row=c.row_index,
            first_col=c.col_index,
            last_row=c.row_index + c.rowspan - 1,
            last_col=c.col_index + c.colspan - 1,
        )
        for c in new_cells
        if c.rowspan > 1 or c.colspan > 1
    ]
    context = table.model_copy(
        update={
            "cells": new_cells,
            "grid_dimensions": GridDimensions(rows=len(kept), cols=table.grid_dimensions.cols),
            "merged_ranges": merged,
        }
    )
    geometry = draft.table_geometry
    if geometry is not None:
        edges = [geometry.row_edges[g[0]] for g in kept] + [geometry.row_edges[kept[-1][-1] + 1]]
        geometry = geometry.model_copy(update={"row_edges": edges})
    grid = {
        (y, x): c
        for c in new_cells
        for y in range(c.row_index, c.row_index + c.rowspan)
        for x in range(c.col_index, c.col_index + c.colspan)
    }
    text = "\n".join(
        " | ".join(
            (grid[(y, x)].text or "") if (y, x) in grid else ""
            for x in range(table.grid_dimensions.cols)
        )
        for y in range(len(kept))
    )
    mapped_header = sum(1 for g in kept if g[0] < header_rows) if header_rows else 0
    rebuilt = draft.model_copy(
        update={
            "text": text,
            "table_context": context,
            "table_geometry": geometry,
            "merged_cells": merged,
        }
    )
    return with_header_structure(rebuilt, mapped_header, label)


def _row_locator(draft: BlockDraft, row: int) -> TypedLocator:
    if isinstance(draft.locator, HtmlLocator):
        return HtmlLocator(
            element_path=f"{draft.locator.element_path}/tr[{row + 1}]",
            capture_ref=draft.locator.capture_ref,
        )
    geometry = draft.table_geometry
    if geometry is None or not isinstance(draft.locator, PdfLocator):
        return draft.locator
    box = draft.locator.bbox
    top, bottom = geometry.row_edges[row], geometry.row_edges[row + 1]
    return PdfLocator(
        page=draft.locator.page, bbox=BBox(x0=box.x0, top=top, x1=box.x1, bottom=bottom)
    )


def _as_text_rows(draft: BlockDraft, *, repeat_merged: bool = False) -> list[BlockDraft]:
    """FORM/GRID: one paragraph per row; a merged cell's text stays on its anchor row.
    RECORDS: a label merged over several rows is part of each of those records."""
    table = draft.table_context
    assert table is not None
    rows: dict[int, list[TableCellSpec]] = {}
    for cell in table.cells:
        spanned = range(cell.row_index, cell.row_index + (cell.rowspan if repeat_merged else 1))
        for row in spanned:
            rows.setdefault(row, []).append(cell)
    out = []
    for row in sorted(rows):
        parts = [c.text for c in sorted(rows[row], key=lambda c: c.col_index) if c.text]
        if parts:
            out.append(
                BlockDraft(
                    kind=BlockKind.PARAGRAPH,
                    text=" | ".join(parts),
                    locator=_row_locator(draft, row),
                    section_path=draft.section_path,
                )
            )
    return out


def apply_declarations(
    extraction: Extraction,
    declarations: Iterable[TableDeclaration],
    *,
    raw_sha256: str,
    parser_id: str,
    parser_version: str,
) -> Extraction:
    """Re-express declared tables and report every declaration that no longer matches."""
    pending = list(declarations)
    findings = list(extraction.findings)
    stale: list[tuple[TableDeclaration, str]] = []
    usable: dict[tuple[int | None, str | None, str], TableDeclaration] = {}
    for d in pending:
        if d.source_sha256 != raw_sha256:
            stale.append((d, "source bytes changed"))
        elif (d.parser_id, d.parser_version) != (parser_id, parser_version):
            stale.append((d, "parser version changed"))
        elif d.status is ReviewStatus.APPROVED:
            usable[(d.page, d.element_path, d.table_fingerprint)] = d
    used: set[tuple[int | None, str | None, str]] = set()
    blocks: list[BlockDraft] = []
    for draft in extraction.blocks:
        table = draft.table_context
        if draft.kind is not BlockKind.TABLE or table is None:
            blocks.append(draft)
            continue
        locator = draft.locator
        page = locator.page if isinstance(locator, PdfLocator) else None
        path = locator.element_path if isinstance(locator, HtmlLocator) else None
        key = (page, path, table_fingerprint(table, page))
        declaration = usable.get(key)
        if declaration is None:
            blocks.append(draft)
            continue
        used.add(key)
        # The reviewer has decided the header, so the inference warning is answered.
        findings = [
            f
            for f in findings
            if not (f.code in (INFERRED_HEADER_CODE, HEADERLESS_CODE) and f.locator == locator)
        ]
        if declaration.layout_type is LayoutType.DATA_TABLE:
            blocks.append(
                with_header_structure(draft, declaration.header_row_count, declaration.label_column)
            )
        else:
            blocks.extend(
                _as_text_rows(draft, repeat_merged=declaration.layout_type is LayoutType.RECORDS)
            )
    stale += [(d, "table fingerprint not found") for k, d in usable.items() if k not in used]
    for declaration, reason in stale:
        locator_out: TypedLocator | None = (
            HtmlLocator(element_path=declaration.element_path, capture_ref=f"sha256:{raw_sha256}")
            if declaration.element_path
            else None
        )
        findings.append(
            Finding(
                code=STALE_CODE,
                severity=Severity.CRITICAL,
                message=f"table declaration no longer applies: {reason}"
                + (f" (page {declaration.page})" if declaration.page else ""),
                locator=locator_out,
            )
        )
    return Extraction(blocks=blocks, findings=findings)
