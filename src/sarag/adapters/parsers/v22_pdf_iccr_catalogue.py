"""Exact-source ICCR catalogue cell extraction for non-admitting C2 review.

Character centres assign candidate text to the original ruled cells. Border
glyphs remain CRITICAL, not silently corrected. Continuation-page column header
lineage is not represented by the current contract and stays explicitly HOLD.
"""

from __future__ import annotations

import bisect
import hashlib
import io
from typing import Any

import pdfplumber
from pdfplumber.utils.text import extract_text

from sarag.contracts.ids import content_id
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    Finding,
    GridDimensions,
    Severity,
    TableCellSpec,
    TableContextSpec,
    TableGeometry,
)
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import BlockDraft, Extraction

CATALOGUE_SHA = "091a8799fe837e135861116a2bad0b0cafbaaf8b1eb565fcc811f6000f1c0d0b"
BORDER_TOLERANCE = 0.5


def _box(values: list[float]) -> BBox:
    return BBox(x0=values[0], top=values[1], x1=values[2], bottom=values[3])


class V22IccrCataloguePdfHoldAdapter:
    parser_id = "v22-iccr-catalogue-original-cells-hold"
    parser_version = "1"
    mimes = frozenset({"application/pdf"})

    @property
    def config_hash(self) -> str:
        return content_id(
            "parser_config",
            {
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
                "source_sha": CATALOGUE_SHA,
                "pdfplumber": pdfplumber.__version__,
                "border_tolerance": BORDER_TOLERANCE,
                "text_normalization": TEXT_NORMALIZATION,
            },
        )

    def sniff(self, data: bytes) -> bool:
        return data.startswith(b"%PDF-")

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        if hashlib.sha256(data).hexdigest() != CATALOGUE_SHA:
            return self._hold("ICCR_CATALOGUE_SOURCE_EDITION_UNVERIFIED")
        blocks: list[BlockDraft] = []
        findings: list[Finding] = []
        serial = 1
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) != 100:
                return self._hold("ICCR_CATALOGUE_PAGE_COUNT_DRIFT")
            for page_no, page in enumerate(pdf.pages, 1):
                # Original narrow rectangle rulings, not heuristic table joins.
                # Link underlines are short and are excluded from horizontal edges.
                xs = sorted(
                    {
                        round(r["x0"], 2)
                        for r in page.rects
                        if r["height"] > 200 and r["width"] <= 0.5
                    }
                )
                ys = sorted(
                    {
                        round(r["top"], 2)
                        for r in page.rects
                        if r["width"] > 700 and r["height"] <= 0.5
                    }
                )
                if len(xs) != 11 or len(ys) < 2:
                    return self._hold("ICCR_CATALOGUE_GRID_DRIFT")
                block, issues, serial = self._page(page, page_no, xs, ys, serial)
                blocks.append(block)
                findings.extend(issues)
        if serial != 1952:
            return self._hold("ICCR_CATALOGUE_SERIAL_COUNT_DRIFT")
        findings.append(
            Finding(
                code="ICCR_CATALOGUE_CROSS_PAGE_HEADER_LINEAGE_UNVERIFIED",
                severity=Severity.CRITICAL,
                message="Continuation header lineage unverified; no invented headers.",
            )
        )
        return Extraction(blocks=blocks, findings=findings)

    @staticmethod
    def _hold(code: str) -> Extraction:
        return Extraction(
            blocks=[],
            findings=[
                Finding(
                    code=code,
                    severity=Severity.CRITICAL,
                    message="Source-bound catalogue verification failed; no content emitted.",
                )
            ],
        )

    @staticmethod
    def _page(
        page: Any,
        page_no: int,
        xs: list[float],
        ys: list[float],
        serial: int,
    ) -> tuple[BlockDraft, list[Finding], int]:
        groups: dict[tuple[int, int], list[dict[str, Any]]] = {}
        findings: list[Finding] = []
        rows = len(ys) - 1
        for char in page.chars:
            x = (char["x0"] + char["x1"]) / 2
            y = (char["top"] + char["bottom"]) / 2
            col = bisect.bisect_right(xs, x) - 1
            row = bisect.bisect_right(ys, y) - 1
            if not (0 <= row < rows and 0 <= col < 10):
                if str(char["text"]).strip():
                    findings.append(
                        Finding(
                            code="ICCR_CATALOGUE_OUTSIDE_GRID_TEXT",
                            severity=Severity.CRITICAL,
                            message=f"Unassigned original glyph on page {page_no}",
                        )
                    )
                continue
            groups.setdefault((row, col), []).append(char)
            if str(char["text"]).strip() and (
                char["x0"] < xs[col] - BORDER_TOLERANCE
                or char["x1"] > xs[col + 1] + BORDER_TOLERANCE
            ):
                findings.append(
                    Finding(
                        code="ICCR_CATALOGUE_BORDER_GLYPH_UNVERIFIED",
                        severity=Severity.CRITICAL,
                        message=f"Border attribution: page {page_no}, row {row}, col {col}",
                        locator=PdfLocator(
                            page=page_no,
                            bbox=_box(
                                [
                                    xs[col],
                                    ys[row],
                                    xs[col + 1],
                                    ys[row + 1],
                                ]
                            ),
                        ),
                    )
                )
        cells: list[TableCellSpec] = []
        texts: list[str] = []
        for row in range(rows):
            row_text: list[str] = []
            for col in range(10):
                chars = groups.get((row, col), [])
                value = extract_text(chars, x_tolerance=1, y_tolerance=2) if chars else ""
                value = " ".join(value.split())
                cells.append(TableCellSpec(row_index=row, col_index=col, text=value))
                row_text.append(value)
            texts.append(" | ".join(row_text))
            if page_no == 1 and row == 0:
                continue
            if row_text[0] != str(serial):
                findings.append(
                    Finding(
                        code="ICCR_CATALOGUE_SERIAL_DRIFT",
                        severity=Severity.CRITICAL,
                        message=f"Expected serial {serial} on page {page_no}, row {row}",
                    )
                )
            if not row_text[7]:
                findings.append(
                    Finding(
                        code="ICCR_CATALOGUE_ELIGIBILITY_NOT_STATED",
                        severity=Severity.INFO,
                        message=f"Empty source eligibility at serial {serial}; no imputation.",
                        locator=PdfLocator(
                            page=page_no, bbox=_box([xs[7], ys[row], xs[8], ys[row + 1]])
                        ),
                    )
                )
            serial += 1
        origin = PdfLocator(page=page_no, bbox=_box([xs[0], ys[0], xs[-1], ys[-1]]))
        return (
            BlockDraft(
                kind=BlockKind.TABLE,
                text="\n".join(texts),
                locator=origin,
                table_context=TableContextSpec(
                    table_id=f"p{page_no}-catalogue",
                    origin_locator=origin,
                    grid_dimensions=GridDimensions(rows=rows, cols=10),
                    cells=cells,
                    page_bbox=origin.bbox,
                ),
                table_geometry=TableGeometry(page=page_no, row_edges=ys, col_edges=xs),
            ),
            findings,
            serial,
        )
