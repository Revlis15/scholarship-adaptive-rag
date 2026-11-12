"""Hybrid PDF adapter (ADR-003): pypdfium2 for body text, pdfplumber for ruled tables.

Body text keeps PDFium's reading order and per-line boxes. Ruled tables and the R3
unverified-table detector run on pdfplumber exactly as in ``PdfParserAdapter``, so a finding
is never lost by changing the text engine. A one-column ruled "table" is a text box, not a
table: it has no row/column relation to keep, so its text stays in the body flow.

pdfplumber reports some geometry outside the page box (negative top, x1 beyond the media
box). Locators require on-page boxes, so geometry is clipped; when text itself lies outside
the page, a WARN records it instead of hiding it.
"""

from __future__ import annotations

import ctypes
import hashlib
import io
import re
from collections.abc import Iterable
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pdfplumber
import pypdfium2  # type: ignore[import-untyped]
import pypdfium2.raw as pdfium_c  # type: ignore[import-untyped]

from sarag.contracts.ids import content_id
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.footnotes import NOTE_RESOLVER_VERSION, note_marker
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import BlockDraft, Extraction
from sarag.domain.knowledge.table_structure import (
    TableDeclaration,
    apply_declarations,
    declarations_digest,
    normalize_table,
    padding_columns,
    without_padding_columns,
)

from .pdf import PdfParserAdapter, PdfParserConfig, _bbox, _unverified_tables

PARSER_ID = "pdfium-text+pdfplumber-tables"
# 4 introduced margin closing; 5 preserves body-cell boundaries and refuses ambiguous grids.
PARSER_VERSION = "5"
EDGE_TOLERANCE = 5.0  # measured on the corpus: 1-3 pt leaves Table A of V21-004 with 9 columns
# Word cell margins (5.4 and 7.2 pt). Measured on the corpus: blank columns crossed by merged text
# reach 7.55 pt, then jump to 9.58 pt. Blank alone is not enough: see padding_columns.
PADDING_COLUMN_MAX_WIDTH = 8.0
_LINE_STRATEGY = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}


DECISION_METADATA_CODE = "DECISION_METADATA_FROM_SIGNATURE_OVERLAY"
ROWS_JOINED_CODE = "TABLE_ROWS_JOINED"
COLUMNS_CLOSED_CODE = "TABLE_PADDING_COLUMNS_CLOSED"
COLUMNS_AMBIGUOUS_CODE = "TABLE_PADDING_COLUMNS_AMBIGUOUS"
_FOOTER_ZONE = 0.9
# D669 whitelist: only digits that the signature overlay places in the blanks of the printed
# header line "Số: ___/QĐ-... ngày __ tháng __ năm ____" are read. Every other overlay glyph
# (names, e-mail, signer identifiers, the signature block) is discarded before any text exists.
_HEADER_LINE = re.compile(
    r"Số:/(?P<suffix>QĐ-[A-ZĐ]+?)(?=[A-ZĐ][^A-ZĐ-]).*ngày(?P<blank1>)tháng(?P<blank2>)năm(?P<year>\d{4})$"
)
_DOCUMENT_TYPE = "QUYẾT ĐỊNH"
SIGNER_NAME_REMOVED_CODE = "SIGNER_NAME_REMOVED"
_SIGNER_NAME = re.compile(r"(?:PGS|GS)\.?\s*TS\.?\s+[^\n]*$")


@dataclass(frozen=True)
class Glyph:
    char: str
    x0: float
    top: float
    x1: float
    bottom: float


@dataclass(frozen=True)
class DecisionFields:
    decision_number: str
    decision_date: str
    document_type: str
    locator: PdfLocator

    @property
    def text(self) -> str:
        return (
            f"Số quyết định: {self.decision_number}. Ngày quyết định: {self.decision_date}. "
            f"Loại văn bản: {self.document_type}."
        )


def _without_signer_names(extraction: Extraction) -> Extraction:
    """Decision documents print the signer under the seal. D669: that name is not indexed."""
    blocks = []
    findings = list(extraction.findings)
    for block in extraction.blocks:
        if block.kind is BlockKind.TABLE or _SIGNER_NAME.search(block.text) is None:
            blocks.append(block)
            continue
        text = _SIGNER_NAME.sub("", block.text).strip()
        findings.append(
            Finding(
                code=SIGNER_NAME_REMOVED_CODE,
                severity=Severity.INFO,
                message="printed signer name removed from clean content",
                locator=block.locator,
            )
        )
        if text:
            blocks.append(block.model_copy(update={"text": text}))
    return Extraction(blocks=blocks, findings=findings)


def _glyphs(page: Any) -> list[Glyph]:
    height = float(page.get_height())
    textpage = page.get_textpage()
    left, right, bottom, top = (
        ctypes.c_double(),
        ctypes.c_double(),
        ctypes.c_double(),
        ctypes.c_double(),
    )
    out: list[Glyph] = []
    try:
        raw = textpage.raw
        for i in range(pdfium_c.FPDFText_CountChars(raw)):
            code = pdfium_c.FPDFText_GetUnicode(raw, i)
            char = chr(code) if code else ""
            if char.strip() and pdfium_c.FPDFText_GetCharBox(
                raw,
                i,
                ctypes.byref(left),
                ctypes.byref(right),
                ctypes.byref(bottom),
                ctypes.byref(top),
            ):
                out.append(
                    Glyph(char, left.value, height - top.value, right.value, height - bottom.value)
                )
    finally:
        textpage.close()
    return out


def _lines(glyphs: list[Glyph]) -> list[list[Glyph]]:
    lines: list[list[Glyph]] = []
    for glyph in sorted(glyphs, key=lambda g: (g.top + g.bottom) / 2):
        mid = (glyph.top + glyph.bottom) / 2
        if lines and min(g.top for g in lines[-1]) <= mid <= max(g.bottom for g in lines[-1]):
            lines[-1].append(glyph)
        else:
            lines.append([glyph])
    return [sorted(line, key=lambda g: g.x0) for line in lines]


def decision_from_glyphs(base: list[Glyph], flattened: list[Glyph]) -> DecisionFields | None:
    """Combine the printed header line with overlay digits that fall inside its three blanks.

    Returns None unless the printed line has all three blanks empty and every blank gets digits.
    """
    lines = _lines(base)
    if not any("".join(g.char for g in line) == _DOCUMENT_TYPE.replace(" ", "") for line in lines):
        return None
    for line in lines:
        text = "".join(g.char for g in line)
        match = _HEADER_LINE.search(text)
        if match is not None:
            break
    else:
        return None
    start = match.start()
    slash = line[start + len("Số:")]
    day_end = line[match.end("blank1") - 1].x1
    month_start = line[match.end("blank1")].x0
    month_end = line[match.end("blank2") - 1].x1
    year_word_start = line[match.end("blank2")].x0
    top = min(g.top for g in line)
    bottom = max(g.bottom for g in line)
    printed = {(g.char, round(g.x0, 1), round(g.top, 1)) for g in base}
    overlay = [
        g
        for g in flattened
        if g.char.isascii()
        and g.char.isdigit()
        and (g.char, round(g.x0, 1), round(g.top, 1)) not in printed
        and top <= (g.top + g.bottom) / 2 <= bottom
    ]
    label_end = line[start + len("Số:") - 1].x1

    def digits(low: float, high: float) -> list[Glyph]:
        return sorted((g for g in overlay if low <= (g.x0 + g.x1) / 2 <= high), key=lambda g: g.x0)

    number = digits(label_end, slash.x0 + 0.5)
    day = digits(day_end, month_start)
    month = digits(month_end, year_word_start)
    if not (number and day and month) or len(number) > 6:
        return None
    day_no, month_no = int("".join(g.char for g in day)), int("".join(g.char for g in month))
    if not (1 <= day_no <= 31 and 1 <= month_no <= 12):
        return None
    used = [*number, *day, *month]
    return DecisionFields(
        decision_number=f"{''.join(g.char for g in number)}/{match.group('suffix')}",
        decision_date=f"{day_no:02d}/{month_no:02d}/{match.group('year')}",
        document_type=_DOCUMENT_TYPE,
        locator=PdfLocator(
            page=1,
            bbox=BBox.union([_bbox(g.x0, g.top, g.x1, g.bottom) for g in used]),
        ),
    )


def read_decision_fields(data: bytes) -> DecisionFields | None:
    """Page 1 before and after flattening its overlays (in memory; the source is not changed)."""
    document = pypdfium2.PdfDocument(data)
    try:
        page = document[0]
        base = _glyphs(page)
        page.close()
        document.init_forms()
        page = document[0]
        flattened = pdfium_c.FPDFPage_Flatten(page.raw, pdfium_c.FLAT_NORMALDISPLAY)
        page.close()
        if flattened != pdfium_c.FLATTEN_SUCCESS:
            return None
        page = document[0]
        after = _glyphs(page)
        page.close()
    finally:
        document.close()
    return decision_from_glyphs(base, after)


def _colour(obj: dict[str, Any]) -> tuple[float, ...] | None:
    value = obj.get("non_stroking_color")
    if value is None:
        return None
    parts = value if isinstance(value, (list, tuple)) else (value,)
    if not all(isinstance(v, (int, float)) for v in parts):  # a pattern fill: colour unknown
        return None
    numbers = tuple(round(float(v), 3) for v in parts)
    return numbers[:1] if len(set(numbers)) == 1 else numbers


def _invisible_fills(rects: list[dict[str, Any]]) -> set[int]:
    """Fills painted in the colour already beneath them draw nothing, so their edges are no rule.

    Word puts one behind each text line of a cell, which cuts one visual row into two grid rows.
    A white cell on a blue panel is visible, so colour alone decides nothing: only the rectangle
    underneath does, in drawing order, with the white page as the default.
    """
    invisible: set[int] = set()
    for index, rect in enumerate(rects):
        if rect.get("stroke") or not rect.get("fill"):
            continue
        beneath: tuple[float, ...] = (1.0,)
        for lower in reversed(rects[:index]):
            if (
                lower.get("fill")
                and lower["x0"] - 0.5 <= rect["x0"]
                and lower["x1"] + 0.5 >= rect["x1"]
                and lower["top"] - 0.5 <= rect["top"]
                and lower["bottom"] + 0.5 >= rect["bottom"]
            ):
                beneath = _colour(lower) or (0.0,)
                break
        if _colour(rect) == beneath:
            invisible.add(id(rect))
    return invisible


def _clip(box: tuple[float, float, float, float], w: float, h: float) -> tuple[float, ...] | None:
    x0, top, x1, bottom = max(box[0], 0.0), max(box[1], 0.0), min(box[2], w), min(box[3], h)
    return (x0, top, x1, bottom) if x0 < x1 and top < bottom else None


def _inside(cx: float, cy: float, boxes: list[tuple[float, ...]]) -> bool:
    return any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)


def _pdfium_lines(page: Any, skip: list[tuple[float, ...]]) -> list[dict[str, Any]]:
    """Lines in PDFium order: {text, x0, top, x1, bottom}, top-left origin, clipped to the page.

    Characters inside ``skip`` (ruled tables) are dropped; they belong to the table block.
    """
    width, height = float(page.get_width()), float(page.get_height())
    textpage = page.get_textpage()
    left, right, bottom, top = (
        ctypes.c_double(),
        ctypes.c_double(),
        ctypes.c_double(),
        (ctypes.c_double()),
    )
    lines: list[dict[str, Any]] = []
    chars: list[str] = []
    boxes: list[tuple[float, float, float, float]] = []

    def close() -> None:
        text = "".join(chars).strip()
        if text and boxes:
            lines.append(
                {
                    "text": text,
                    "x0": min(b[0] for b in boxes),
                    "top": min(b[1] for b in boxes),
                    "x1": max(b[2] for b in boxes),
                    "bottom": max(b[3] for b in boxes),
                }
            )
        chars.clear()
        boxes.clear()

    try:
        raw = textpage.raw
        for i in range(pdfium_c.FPDFText_CountChars(raw)):
            code = pdfium_c.FPDFText_GetUnicode(raw, i)
            char = chr(code) if code else ""
            if char in ("\r", "\n"):
                close()
                continue
            if char.isspace() or pdfium_c.FPDFText_IsGenerated(raw, i) == 1:
                if char:
                    chars.append(" ")
                continue
            if not pdfium_c.FPDFText_GetCharBox(
                raw,
                i,
                ctypes.byref(left),
                ctypes.byref(right),
                ctypes.byref(bottom),
                ctypes.byref(top),
            ):
                continue
            box = (left.value, height - top.value, right.value, height - bottom.value)
            if _inside((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, skip):
                close()
                continue
            clipped = _clip(box, width, height)
            if clipped is None:  # empty glyph box or fully off-page: position unknown
                chars.append(char)
                continue
            chars.append(char)
            boxes.append(clipped)  # type: ignore[arg-type]
        close()
    finally:
        textpage.close()
    return lines


def _paragraphs_in_order(lines: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Join wrapped lines without re-sorting, so multi-column reading order survives.

    Same rule as the pdfplumber adapter (gap under half a line height, no new note marker),
    plus horizontal overlap so a jump to the next column starts a new paragraph.
    """
    paras: list[list[dict[str, Any]]] = []
    for line in lines:
        if paras:
            prev = paras[-1][-1]
            gap = line["top"] - prev["bottom"]
            height = prev["bottom"] - prev["top"]
            overlaps = line["x0"] < prev["x1"] and prev["x0"] < line["x1"]
            if -height <= gap <= 0.5 * height and overlaps and note_marker(line["text"]) is None:
                paras[-1].append(line)
                continue
        paras.append([line])
    return paras


class HybridPdfParserAdapter(PdfParserAdapter):
    parser_id = PARSER_ID
    parser_version = PARSER_VERSION
    # Word-exported tables draw each cell's own lines, a few points apart. Treating those as
    # separate grid lines invents empty rows and columns and detaches values from their header.
    _edge_tolerance = EDGE_TOLERANCE

    def _ignorable_sliver(self, page: Any, box: tuple[float, float, float, float]) -> bool:
        """A cell thinner than the tolerance disappears only when it holds no text."""
        return not (page.within_bbox(box).extract_text() or "").strip()

    def __init__(
        self,
        config: PdfParserConfig | None = None,
        *,
        declarations: Iterable[TableDeclaration] = (),
        decision_metadata: bool = False,
    ) -> None:
        super().__init__(config)
        self._declarations = tuple(declarations)
        self._decision_metadata = decision_metadata

    @property
    def config_hash(self) -> str:
        options: dict[str, Any] = self.config.model_dump(mode="json")
        if self._declarations:
            options["declarations"] = declarations_digest(self._declarations)
        if self._decision_metadata:
            options["decision_metadata"] = True
        return content_id(
            "parser_config",
            {
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
                "options": options,
                "note_resolver": NOTE_RESOLVER_VERSION,
                "text_normalization": TEXT_NORMALIZATION,
            },
        )

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        extraction = apply_declarations(
            self._extract(data),
            self._declarations,
            raw_sha256=hashlib.sha256(data).hexdigest(),
            parser_id=self.parser_id,
            parser_version=self.parser_version,
        )
        if not self._decision_metadata:
            return extraction
        extraction = _without_signer_names(extraction)
        fields = read_decision_fields(data)
        if fields is None:
            return extraction
        block = BlockDraft(kind=BlockKind.PARAGRAPH, text=fields.text, locator=fields.locator)
        note = Finding(
            code=DECISION_METADATA_CODE,
            severity=Severity.INFO,
            message="decision number/date recovered from a visible signature overlay",
            locator=fields.locator,
        )
        return Extraction(blocks=[block, *extraction.blocks], findings=[*extraction.findings, note])

    def detector_inputs(
        self, data: bytes
    ) -> tuple[list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]], set[str]]:
        """Exactly what production gives the R3 detector, for the shadow comparison (ADR-004)."""
        loose: list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]] = []
        extraction = self._extract(data, loose)
        notes = {
            m
            for d in extraction.blocks
            if d.kind is BlockKind.FOOTNOTE and (m := note_marker(d.text)) is not None
        }
        return loose, notes

    def _extract(
        self,
        data: bytes,
        capture: list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]] | None = None,
    ) -> Extraction:
        pages: list[list[BlockDraft]] = []
        findings: list[Finding] = []
        loose: list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]] = []
        document = pypdfium2.PdfDocument(data)
        try:
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                if len(pdf.pages) != len(document):
                    raise ValueError("PDF engines disagree on the page count")
                for page_no, page in enumerate(pdf.pages, start=1):
                    fpage = document[page_no - 1]
                    try:
                        drafts = self._page(page, fpage, page_no, findings, loose)
                    finally:
                        fpage.close()
                    pages.append(drafts)
        finally:
            document.close()
        notes = {
            m
            for drafts in pages
            for d in drafts
            if d.kind is BlockKind.FOOTNOTE and (m := note_marker(d.text)) is not None
        }
        if capture is not None:
            capture.extend(loose)
        for page_no, lines, words in loose:
            findings += _unverified_tables(page_no, lines, words, notes)
        return Extraction(blocks=[d for drafts in pages for d in drafts], findings=findings)

    def _page(
        self,
        page: Any,
        fpage: Any,
        page_no: int,
        findings: list[Finding],
        loose: list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]],
    ) -> list[BlockDraft]:
        width, height = float(page.width), float(page.height)
        offset_x, offset_top = float(page.bbox[0]), float(page.bbox[1])
        tables: list[tuple[Any, tuple[float, ...]]] = []
        for table in page.find_tables(_LINE_STRATEGY):
            if len({round(c[0], 1) for c in table.cells}) < 2:
                continue  # one column: a text box, kept in the body flow
            cells = [
                c
                for c in (
                    _clip(
                        tuple(x - o for x, o in zip(cell, (offset_x, offset_top) * 2, strict=True)),
                        width,
                        height,
                    )
                    for cell in table.cells
                )
                if c is not None
            ]
            if not cells:
                continue
            bbox = (
                min(c[0] for c in cells),
                min(c[1] for c in cells),
                max(c[2] for c in cells),
                max(c[3] for c in cells),
            )
            tables.append((SimpleNamespace(cells=cells, bbox=bbox), bbox))

        # Only real cells are skipped: text in a table's box but outside every cell is kept.
        boxes = [tuple(c) for table, _ in tables for c in table.cells]
        table_drafts: list[tuple[float, float, BlockDraft]] = []
        cropped = page.crop(
            (offset_x, offset_top, offset_x + width, offset_top + height), strict=False
        )
        for t_index, (table, table_box) in enumerate(tables):
            draft, table_findings = self._table(
                _Cropped(cropped, offset_x, offset_top), page_no, t_index, table
            )
            before = draft.table_geometry
            draft = normalize_table(
                draft,
                self.config.table_header_rows,
                0 if self.config.row_header_cols else None,
                continued=_rows_without_a_rule(page, draft, offset_x, offset_top),
            )
            after = draft.table_geometry
            if before is not None and after is not None:
                removed = sorted(set(before.row_edges) - set(after.row_edges))
                if removed:  # the source geometry of a join stays on record
                    findings.append(
                        Finding(
                            code=ROWS_JOINED_CODE,
                            severity=Severity.INFO,
                            message=f"grid rows joined; row edges removed at y={removed}",
                            locator=draft.locator,
                        )
                    )
            findings += table_findings
            # After the row join: a thin column's rowspan is evidence for joining wrapped rows.
            padding = (
                padding_columns(
                    draft.table_context, draft.table_geometry.col_edges, PADDING_COLUMN_MAX_WIDTH
                )
                if draft.table_context is not None and draft.table_geometry is not None
                else set()
            )
            if padding and draft.table_geometry is not None:
                closed = without_padding_columns(
                    draft, padding, 0 if self.config.row_header_cols else None
                )
                findings.append(
                    Finding(
                        code=COLUMNS_CLOSED_CODE if closed is not draft else COLUMNS_AMBIGUOUS_CODE,
                        severity=Severity.INFO if closed is not draft else Severity.WARN,
                        message=(
                            f"padding columns {sorted(padding)} closed; "
                            f"col_edges were {draft.table_geometry.col_edges}"
                            if closed is not draft
                            else "possible margin columns retained: ambiguous boundaries or grid"
                        ),
                        locator=draft.locator,
                    )
                )
                draft = closed
            table_drafts.append((table_box[1], table_box[0], _note_or_table(draft)))

        lines = _pdfium_lines(fpage, boxes)
        drafts: list[BlockDraft] = []
        remaining = sorted(table_drafts, key=lambda t: (t[0], t[1]))
        paragraphs = _paragraphs_in_order(lines)
        # PDFium may list the page-number line first. It sits at the foot of the page, so it reads
        # last: it must not pull tables ahead of the heading and the sentence that introduce them.
        leading_footer = 0
        for para in paragraphs:
            if para[0]["top"] < height * _FOOTER_ZONE:
                break
            leading_footer += 1

        def paragraph_draft(para: list[dict[str, Any]]) -> BlockDraft:
            text = " ".join(p["text"] for p in para)
            kind = BlockKind.FOOTNOTE if note_marker(text) else BlockKind.PARAGRAPH
            loc = PdfLocator(
                page=page_no,
                bbox=BBox.union([_bbox(p["x0"], p["top"], p["x1"], p["bottom"]) for p in para]),
            )
            return BlockDraft(kind=kind, text=text, locator=loc)

        for para in paragraphs[leading_footer:]:
            top = para[0]["top"]
            while remaining and remaining[0][0] <= top:
                drafts.append(remaining.pop(0)[2])
            drafts.append(paragraph_draft(para))
        drafts.extend(t[2] for t in remaining)
        drafts.extend(paragraph_draft(para) for para in paragraphs[:leading_footer])

        # R3 detector inputs stay the pdfplumber lines/words outside the ruled tables.
        def outside(obj: dict[str, Any]) -> bool:
            cx = (obj["x0"] + obj["x1"]) / 2 - offset_x
            cy = (obj["top"] + obj["bottom"]) / 2 - offset_top
            return not _inside(cx, cy, boxes)

        off_page = [
            c
            for c in page.chars
            if c["text"].strip()
            and _clip(
                (
                    c["x0"] - offset_x,
                    c["top"] - offset_top,
                    c["x1"] - offset_x,
                    c["bottom"] - offset_top,
                ),
                width,
                height,
            )
            is None
        ]
        if off_page:
            findings.append(
                Finding(
                    code="TEXT_OUTSIDE_PAGE",
                    severity=Severity.WARN,
                    message=f"{len(off_page)} characters lie entirely outside the page box",
                    locator=PdfLocator(
                        page=page_no, bbox=BBox(x0=0, top=0, x1=width, bottom=height)
                    ),
                )
            )
        filtered = page.filter(outside)
        loose.append(
            (
                page_no,
                [
                    _on_page(ln, width, height, offset_x, offset_top)
                    for ln in filtered.extract_text_lines()
                ],
                [
                    _on_page(w, width, height, offset_x, offset_top)
                    for w in filtered.extract_words()
                ],
            )
        )
        # Fail closed for full-page scans even inside otherwise text-bearing PDFs.
        # Without this finding a mixed PDF can leak incomplete claims because
        # the normal min_blocks gate only checks the whole document.
        # This is an original-page locator, not OCR or evidence that image text
        # has been extracted. Never quietly treat a scanned page as blank.
        if not any((char.get("text") or "").strip() for char in page.chars) and page.images:
            findings.append(
                Finding(
                    code="PDF_IMAGE_ONLY_PAGE_UNVERIFIED",
                    severity=Severity.CRITICAL,
                    message="Full-page raster content has no verified text or cell-level locator",
                    locator=PdfLocator(
                        page=page_no, bbox=BBox(x0=0, top=0, x1=width, bottom=height)
                    ),
                )
            )
        return drafts


def _rows_without_a_rule(
    page: Any, draft: BlockDraft, offset_x: float, offset_top: float
) -> frozenset[int]:
    """Grid rows whose top edge nothing visible draws: only invisible fills put an edge there."""
    geometry = draft.table_geometry
    if geometry is None:
        return frozenset()
    left, right = geometry.col_edges[0], geometry.col_edges[-1]
    rects = list(page.rects)
    invisible = _invisible_fills(rects)
    drawn = [
        obj
        for obj in (*rects, *page.lines)
        if id(obj) not in invisible and obj["x0"] - offset_x < right and obj["x1"] - offset_x > left
    ]
    edges = [v - offset_top for obj in drawn for v in (obj["top"], obj["bottom"])]
    return frozenset(
        row
        for row, y in enumerate(geometry.row_edges[:-1])
        if row > 0 and not any(abs(y - edge) <= EDGE_TOLERANCE for edge in edges)
    )


def _note_or_table(draft: BlockDraft) -> BlockDraft:
    """A one-row ruled box holding a bare marker and its text is a note, not a data table."""
    table = draft.table_context
    if table is None or table.grid_dimensions.rows != 1:
        return draft
    texts = [(c.text or "").strip() for c in sorted(table.cells, key=lambda c: c.col_index)]
    texts = [t for t in texts if t]
    if len(texts) < 2 or note_marker(f"{texts[0]} x") != texts[0] or " " in texts[0]:
        return draft
    return BlockDraft(kind=BlockKind.FOOTNOTE, text=" ".join(texts), locator=draft.locator)


class _Cropped:
    """Hand ``PdfParserAdapter._table`` a page whose cell crops use page-relative boxes."""

    def __init__(self, page: Any, offset_x: float, offset_top: float) -> None:
        self._page = page
        self._offset = (offset_x, offset_top) * 2

    def within_bbox(self, box: tuple[float, float, float, float]) -> Any:
        # A character belongs to the cell holding its centre, as in the body-text filter.
        # pdfplumber's within_bbox drops glyphs that merely touch a cell edge (content loss).
        x0, top, x1, bottom = (v + o for v, o in zip(box, self._offset, strict=True))

        def centred(obj: dict[str, Any]) -> bool:
            return (
                obj.get("object_type") == "char"
                and x0 <= (obj["x0"] + obj["x1"]) / 2 <= x1
                and top <= (obj["top"] + obj["bottom"]) / 2 <= bottom
            )

        return self._page.filter(centred)


def _on_page(
    line: dict[str, Any], width: float, height: float, offset_x: float, offset_top: float
) -> dict[str, Any]:
    box = _clip(
        (
            line["x0"] - offset_x,
            line["top"] - offset_top,
            line["x1"] - offset_x,
            line["bottom"] - offset_top,
        ),
        width,
        height,
    )
    x0, top, x1, bottom = box if box is not None else (0.0, 0.0, 0.0, 0.0)
    return {**line, "x0": x0, "top": top, "x1": x1, "bottom": bottom}
