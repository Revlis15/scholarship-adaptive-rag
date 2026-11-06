"""PDF parser adapter (pdfplumber): ruled tables with merged-cell geometry + text lines.

Locators keep the physical 1-based page and a bbox in PDF points (top-left origin).
"""

from __future__ import annotations

import io
import itertools
from typing import Any

import pdfplumber
from pydantic import BaseModel, ConfigDict, NonNegativeInt

from sarag.contracts.ids import content_id
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.footnotes import cell_markers, note_marker
from sarag.domain.knowledge.models import (
    BlockKind,
    CellRange,
    Finding,
    GridDimensions,
    HeaderRef,
    Severity,
    TableCellSpec,
    TableContextSpec,
    TableGeometry,
)
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import BlockDraft, Extraction

PARSER_ID = "pdfplumber-structured"
# 2: NFC-normalized output and the R3 unverified-table finding (V3.2 r3.1).
PARSER_VERSION = "2"
_EDGE_TOLERANCE = 1.0
# R3: a gap of >= 0.9 line height separates cells (measured: word gaps ~0.28 h, synthetic
# unruled-table column gaps 1.2-5 h); cell starts align within 2 pt.
_COLUMN_GAP = 0.9
_ALIGN_TOLERANCE = 2.0


class PdfParserConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    table_header_rows: NonNegativeInt = 1
    row_header_cols: NonNegativeInt = 1


def _r(value: float) -> float:
    return round(float(value), 2)


def _edges(values: list[float], tolerance: float = _EDGE_TOLERANCE) -> list[float]:
    edges: list[float] = []
    for v in sorted(values):
        if not edges or v - edges[-1] > tolerance:
            edges.append(_r(v))
    return edges


def _index(edges: list[float], value: float) -> int:
    return min(range(len(edges)), key=lambda i: abs(edges[i] - value))


def _bbox(x0: float, top: float, x1: float, bottom: float) -> BBox:
    return BBox(x0=_r(x0), top=_r(top), x1=_r(x1), bottom=_r(bottom))


def _paragraphs(lines: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Join wrapped lines so a note/exception is never split from its continuation.

    A line continues the previous one when the vertical gap is under half a line height
    and it does not itself start a new note marker.
    """
    paras: list[list[dict[str, Any]]] = []
    for line in sorted(lines, key=lambda ln: (ln["top"], ln["x0"])):
        if not line["text"].strip():
            continue
        if paras:
            prev = paras[-1][-1]
            gap = line["top"] - prev["bottom"]
            height = prev["bottom"] - prev["top"]
            if gap <= 0.5 * height and note_marker(line["text"]) is None:
                paras[-1].append(line)
                continue
        paras.append([line])
    return paras


def _line_words(line: dict[str, Any], words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mid = (line["top"] + line["bottom"]) / 2
    inside = [w for w in words if w["top"] <= mid <= w["bottom"]]
    return sorted(inside, key=lambda w: w["x0"])


def _column_starts(line: dict[str, Any], words: list[dict[str, Any]]) -> list[float] | None:
    """Start x of each cell when the line has at least one column-sized gap, else None."""
    height = line["bottom"] - line["top"]
    ws = _line_words(line, words)
    if len(ws) < 2:
        return None
    starts = [ws[0]["x0"]]
    for prev, cur in itertools.pairwise(ws):
        if cur["x0"] - prev["x1"] >= _COLUMN_GAP * height:
            starts.append(cur["x0"])
    return starts if len(starts) >= 2 else None


def _shared(a: list[float], b: list[float]) -> int:
    return sum(1 for x in a if any(abs(x - y) <= _ALIGN_TOLERANCE for y in b))


def _unverified_tables(
    page_no: int, lines: list[dict[str, Any]], words: list[dict[str, Any]], notes: set[str]
) -> list[Finding]:
    """R3 fail-closed heuristic for table-like text outside a ruled grid (D4).

    Signals: (a) two or more vertically adjacent lines with column-sized gaps whose cell
    starts align in at least two columns; (b) a single column-gapped line carrying a note
    marker that resolves to a real note. False positives are accepted (QA HOLD for manual
    review); zero false negatives is not claimed.
    """
    findings: list[Finding] = []
    ordered = sorted(lines, key=lambda ln: (ln["top"], ln["x0"]))
    tabular = [(ln, _column_starts(ln, words)) for ln in ordered]

    def flag(region: list[dict[str, Any]], reason: str) -> None:
        box = BBox.union([_bbox(r["x0"], r["top"], r["x1"], r["bottom"]) for r in region])
        findings.append(
            Finding(
                code="UNVERIFIED_TABLE_STRUCTURE",
                severity=Severity.CRITICAL,
                message=f"table-like text without verified row/header/exception structure: "
                f"{reason}",
                locator=PdfLocator(page=page_no, bbox=box),
            )
        )

    run: list[tuple[dict[str, Any], list[float]]] = []

    def close_run() -> None:
        if len(run) >= 2:
            flag([r[0] for r in run], f"{len(run)} lines with aligned columns")
        elif len(run) == 1:
            line = run[0][0]
            if set(cell_markers(line["text"])) & notes:
                flag([line], "column-gapped line references a note/exception marker")
        run.clear()

    for line, starts in tabular:
        if starts is None:
            close_run()
            continue
        if run:
            prev_line, prev_starts = run[-1]
            adjacent = line["top"] - prev_line["bottom"] <= 1.5 * (line["bottom"] - line["top"])
            if not adjacent or _shared(starts, prev_starts) < 2:
                close_run()
        run.append((line, starts))
    close_run()
    return findings


class PdfParserAdapter:
    parser_id = PARSER_ID
    parser_version = PARSER_VERSION
    mimes = frozenset({"application/pdf"})

    _edge_tolerance = _EDGE_TOLERANCE

    def __init__(self, config: PdfParserConfig | None = None) -> None:
        self.config = config or PdfParserConfig()

    def _ignorable_sliver(self, page: Any, box: tuple[float, float, float, float]) -> bool:
        return False

    @property
    def config_hash(self) -> str:
        return content_id(
            "parser_config",
            {
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
                "options": self.config.model_dump(mode="json"),
                "text_normalization": TEXT_NORMALIZATION,
            },
        )

    def sniff(self, data: bytes) -> bool:
        return data.startswith(b"%PDF-")

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        drafts: list[tuple[int, float, float, BlockDraft]] = []
        findings: list[Finding] = []
        loose: list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]] = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page_no, page in enumerate(pdf.pages, start=1):
                tables = page.find_tables(
                    {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
                )
                table_boxes = [t.bbox for t in tables]
                for t_index, table in enumerate(tables):
                    draft, table_findings = self._table(page, page_no, t_index, table)
                    findings += table_findings
                    drafts.append((page_no, table.bbox[1], table.bbox[0], draft))

                def outside(obj: dict[str, Any], boxes: list[Any] = table_boxes) -> bool:
                    cx = (obj["x0"] + obj["x1"]) / 2
                    cy = (obj["top"] + obj["bottom"]) / 2
                    return not any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)

                outside_page = page.filter(outside)
                lines = outside_page.extract_text_lines()
                loose.append((page_no, lines, outside_page.extract_words()))
                for para in _paragraphs(lines):
                    text = " ".join(p["text"].strip() for p in para)
                    kind = BlockKind.FOOTNOTE if note_marker(text) else BlockKind.PARAGRAPH
                    loc = PdfLocator(
                        page=page_no,
                        bbox=BBox.union(
                            [_bbox(p["x0"], p["top"], p["x1"], p["bottom"]) for p in para]
                        ),
                    )
                    draft = BlockDraft(kind=kind, text=text, locator=loc)
                    drafts.append((page_no, para[0]["top"], para[0]["x0"], draft))
        notes = {
            m
            for _, _, _, d in drafts
            if d.kind is BlockKind.FOOTNOTE and (m := note_marker(d.text)) is not None
        }
        for page_no, lines, words in loose:
            findings += _unverified_tables(page_no, lines, words, notes)
        drafts.sort(key=lambda d: (d[0], round(d[1], 1), d[2]))
        return Extraction(blocks=[d[3] for d in drafts], findings=findings)

    def _table(
        self, page: Any, page_no: int, t_index: int, table: Any
    ) -> tuple[BlockDraft, list[Finding]]:
        findings: list[Finding] = []
        raw_cells = [tuple(c) for c in table.cells]
        col_edges = _edges([v for c in raw_cells for v in (c[0], c[2])], self._edge_tolerance)
        row_edges = _edges([v for c in raw_cells for v in (c[1], c[3])], self._edge_tolerance)
        n_rows, n_cols = len(row_edges) - 1, len(col_edges) - 1
        origin = PdfLocator(page=page_no, bbox=_bbox(*table.bbox))

        cells: list[TableCellSpec] = []
        merged: list[CellRange] = []
        for x0, top, x1, bottom in raw_cells:
            r0, r1 = _index(row_edges, top), _index(row_edges, bottom)
            c0, c1 = _index(col_edges, x0), _index(col_edges, x1)
            if r1 <= r0 or c1 <= c0:
                if self._ignorable_sliver(page, (x0, top, x1, bottom)):
                    continue
                findings.append(
                    Finding(
                        code="TABLE_GRID_INCONSISTENT",
                        severity=Severity.CRITICAL,
                        message="degenerate table cell geometry",
                        locator=origin,
                    )
                )
                continue
            inner = page.within_bbox((x0, top, x1, bottom))
            text = " ".join((inner.extract_text() or "").split())
            cells.append(
                TableCellSpec(
                    row_index=r0, col_index=c0, rowspan=r1 - r0, colspan=c1 - c0, text=text
                )
            )
            if r1 - r0 > 1 or c1 - c0 > 1:
                merged.append(
                    CellRange(first_row=r0, first_col=c0, last_row=r1 - 1, last_col=c1 - 1)
                )
        cells.sort(key=lambda c: (c.row_index, c.col_index))

        slot = {
            (r, c): cell
            for cell in cells
            for r in range(cell.row_index, cell.row_index + cell.rowspan)
            for c in range(cell.col_index, cell.col_index + cell.colspan)
        }

        def ref(cell: TableCellSpec) -> HeaderRef:
            return HeaderRef(
                row_index=cell.row_index, col_index=cell.col_index, text=cell.text or ""
            )

        hr = min(self.config.table_header_rows, n_rows)
        hc = min(self.config.row_header_cols, n_cols)
        col_paths = [
            list({id(s): ref(s) for r in range(hr) if (s := slot.get((r, c)))}.values())
            for c in range(n_cols)
        ]
        row_paths = [
            list({id(s): ref(s) for c in range(hc) if (s := slot.get((r, c)))}.values())
            if r >= hr
            else []
            for r in range(n_rows)
        ]

        def dedupe(refs: list[HeaderRef]) -> list[HeaderRef]:
            return list({(h.row_index, h.col_index): h for h in refs}.values())

        enriched = []
        for cell in cells:
            if cell.row_index < hr:
                enriched.append(cell)
                continue
            cols = range(cell.col_index, cell.col_index + cell.colspan)
            rows = range(cell.row_index, cell.row_index + cell.rowspan)
            enriched.append(
                cell.model_copy(
                    update={
                        "col_header_refs": dedupe([h for c in cols for h in col_paths[c]]),
                        "row_header_refs": []
                        if cell.col_index < hc
                        else dedupe([h for r in rows for h in row_paths[r]]),
                    }
                )
            )

        context = TableContextSpec(
            table_id=f"p{page_no}-t{t_index}",
            origin_locator=origin,
            grid_dimensions=GridDimensions(rows=max(n_rows, 1), cols=max(n_cols, 1)),
            cells=enriched,
            column_header_paths=col_paths if hr else None,
            row_header_paths=row_paths if hc else None,
            merged_ranges=merged,
            page_bbox=origin.bbox,
        )
        lines = [
            " | ".join((slot[(r, c)].text or "") if (r, c) in slot else "" for c in range(n_cols))
            for r in range(n_rows)
        ]
        draft = BlockDraft(
            kind=BlockKind.TABLE,
            text="\n".join(lines),
            locator=origin,
            table_context=context,
            table_geometry=TableGeometry(page=page_no, row_edges=row_edges, col_edges=col_edges),
            merged_cells=merged,
            header_lineage=[h for path in col_paths for h in path],
        )
        return draft, findings
