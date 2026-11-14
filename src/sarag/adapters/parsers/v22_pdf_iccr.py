"""Source-bound, non-admitting ICCR HRA table/footnote C2 extraction.

The two original AY2026-27 PDFs have identical 5x6 allowance grids with a
second header row (Grade I / Other Cities). Both also print an unspaced
"*only applicable" footnote below the table. Generic one-header parsing loses
the city header and the generic note resolver does not recognize that marker.

Only the two byte-exact audited sources may receive the small normalization.
Everything else is parsed but explicitly held as an unknown source edition.
This does not resolve the issuer's *contradictory HRA deduction policy*.
"""

from __future__ import annotations

import hashlib

from sarag.contracts.locators import PdfLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.ports import Extraction

from .pdf import PdfParserConfig
from .pdf_hybrid import HybridPdfParserAdapter

# Existing source-manifest original-byte hashes. Never an unverified web download.
ICCR_HRA_PDFS = {
    "d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2": (
        15,
        (66.60, 216.24, 545.40, 347.40),
    ),
    "fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a": (
        9,
        (79.03, 104.03, 528.98, 212.83),
    ),
}
_FOOTNOTE = (
    "*only applicable to students in those courses where Project Report "
    "is to be submitted as per the prescribed course requirement."
)


# All 27 original PDF pages were inspected as raster images; the 39 below are
# section titles followed by lettered paragraphs or numbered application lists.
# Exact source SHA + page + PDF point bbox + detector message must ALL match.
# They contain no ruled-table intersection. No general heuristic suppression.
_REVIEWED_LIST_REGIONS: dict[str, frozenset[tuple[int, float, float, float, float, str]]] = {
    "d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2": frozenset(
        {
            (1, 72, 121.05, 539.4, 160.39, "2 lines with aligned columns"),
            (1, 72, 466.05, 539.47, 505.39, "2 lines with aligned columns"),
            (2, 72, 184.05, 539.3, 223.39, "2 lines with aligned columns"),
            (3, 72, 225.45, 539.3, 264.79, "2 lines with aligned columns"),
            (3, 72, 625.41, 539.35, 664.99, "2 lines with aligned columns"),
            (4, 72, 570.45, 539.4, 609.79, "2 lines with aligned columns"),
            (5, 72, 101.25, 539.42, 140.59, "2 lines with aligned columns"),
            (5, 72, 460.05, 539.33, 499.39, "2 lines with aligned columns"),
            (6, 72, 170.25, 539.5, 209.59, "2 lines with aligned columns"),
            (8, 72, 473.85, 539.4, 499.63, "2 lines with aligned columns"),
            (8, 72, 611.85, 529.27, 706.63, "7 lines with aligned columns"),
            (9, 72, 197.85, 539.33, 264.79, "3 lines with aligned columns"),
            (10, 72, 101.25, 539.4, 140.59, "2 lines with aligned columns"),
            (10, 72, 253.05, 539.64, 292.39, "2 lines with aligned columns"),
            (10, 72, 611.85, 539.28, 651.19, "2 lines with aligned columns"),
            (11, 72, 156.21, 539.42, 223.39, "3 lines with aligned columns"),
            (12, 72, 349.65, 539.32, 388.99, "2 lines with aligned columns"),
            (13, 72, 349.65, 539.61, 388.99, "2 lines with aligned columns"),
            (14, 72, 156.45, 539.3, 195.79, "2 lines with aligned columns"),
            (14, 72, 404.85, 539.29, 444.19, "2 lines with aligned columns"),
            (14, 72, 639.21, 539.39, 678.79, "2 lines with aligned columns"),
            (15, 72, 101.01, 539.47, 140.59, "2 lines with aligned columns"),
            (15, 72, 404.49, 539.41, 443.83, "2 lines with aligned columns"),
            (15, 72, 528.45, 539.32, 568.03, "2 lines with aligned columns"),
            (17, 72, 184.05, 539.54, 223.39, "2 lines with aligned columns"),
        }
    ),
    "fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a": frozenset(
        {
            (1, 72.03, 145.14, 523.35, 184.89, "2 lines with aligned columns"),
            (2, 72.03, 115.37, 523.05, 154.89, "2 lines with aligned columns"),
            (3, 72.03, 156.64, 522.95, 196.39, "2 lines with aligned columns"),
            (4, 72.03, 73.87, 523.11, 113.37, "2 lines with aligned columns"),
            (4, 72.03, 639.79, 522.78, 679.29, "2 lines with aligned columns"),
            (5, 72.03, 427.21, 523.09, 466.71, "2 lines with aligned columns"),
            (7, 72.03, 142.89, 523.05, 182.39, "2 lines with aligned columns"),
            (7, 72.03, 391.21, 522.91, 430.96, "2 lines with aligned columns"),
            (7, 72.03, 515.49, 522.91, 555.24, "2 lines with aligned columns"),
            (7, 72.03, 667.29, 522.95, 707.04, "2 lines with aligned columns"),
            (8, 72.03, 115.37, 522.84, 154.89, "2 lines with aligned columns"),
            (8, 72.03, 432.71, 522.73, 472.24, "2 lines with aligned columns"),
            (9, 72.03, 276.42, 522.83, 315.94, "2 lines with aligned columns"),
            (10, 72.03, 253.42, 522.82, 292.92, "2 lines with aligned columns"),
        }
    ),
}


def _near(bbox: object, shape: tuple[float, float, float, float]) -> bool:
    return all(
        abs(float(getattr(bbox, key)) - target) <= 1.5
        for key, target in zip(("x0", "top", "x1", "bottom"), shape, strict=True)
    )


class V22IccrHraPdfHoldAdapter(HybridPdfParserAdapter):
    parser_id = "v22-iccr-hra-source-bound-pdf-hold"
    parser_version = "2"

    def __init__(self) -> None:
        # Header row 0 is a merged level/allowance title; row 1 names the two cities.
        super().__init__(PdfParserConfig(table_header_rows=2, row_header_cols=1))

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        raw = super().extract(data, capture_ref=capture_ref)
        condition = ICCR_HRA_PDFS.get(hashlib.sha256(data).hexdigest())
        if condition is None:
            return self._hold(raw, "ICCR_SOURCE_EDITION_UNVERIFIED", "unrecognized ICCR RAW hash")
        page, bbox = condition
        annotated = self._source_note(raw, page, bbox)
        return self._review_original_list_regions(annotated, hashlib.sha256(data).hexdigest())

    @staticmethod
    def _review_original_list_regions(raw: Extraction, sha256: str) -> Extraction:
        """Retain exact 39 source-reviewed false table detector regions as INFO.

        These are heading+lettered paragraphs or enumerated application documents,
        not grid tables. Fails closed: mismatch ANY region, message or count and ALL
        original CRITICAL findings remain. Other findings remain untouched.
        """
        expected = _REVIEWED_LIST_REGIONS.get(sha256)
        if expected is None:
            return raw
        candidates = [f for f in raw.findings if f.code == "UNVERIFIED_TABLE_STRUCTURE"]
        actual = [
            (
                f.locator.page,
                f.locator.bbox.x0,
                f.locator.bbox.top,
                f.locator.bbox.x1,
                f.locator.bbox.bottom,
                f.message.removeprefix(
                    "table-like text without verified row/header/exception structure: "
                ),
            )
            for f in candidates
            if isinstance(f.locator, PdfLocator)
        ]
        if (
            len(candidates) != len(expected)
            or len(actual) != len(expected)
            or set(actual) != expected
        ):
            return raw
        # A future detector may find actual table overlapping a reviewed list.
        # Even if old warning geometry is unchanged, a new table remains a HOLD.
        for f in candidates:
            if not isinstance(f.locator, PdfLocator):
                return raw
            b = f.locator.bbox
            for block in raw.blocks:
                if (
                    block.kind is BlockKind.TABLE
                    and isinstance(block.locator, PdfLocator)
                    and block.locator.page == f.locator.page
                ):
                    t = block.locator.bbox
                    if min(b.x1, t.x1) > max(b.x0, t.x0) and min(b.bottom, t.bottom) > max(
                        b.top, t.top
                    ):
                        return raw
        return Extraction(
            blocks=raw.blocks,
            findings=[
                f.model_copy(
                    update={
                        "code": "ICCR_REVIEWED_SECTION_LIST_NOT_TABLE",
                        "severity": Severity.INFO,
                        "message": (
                            "Original SHA/page/bbox verified visually as section "
                            "heading or numbered list; " + f.message
                        ),
                    }
                )
                if f.code == "UNVERIFIED_TABLE_STRUCTURE"
                else f
                for f in raw.findings
            ],
        )

    @staticmethod
    def _hold(raw: Extraction, code: str, message: str) -> Extraction:
        return Extraction(
            blocks=raw.blocks,
            findings=[
                *raw.findings,
                Finding(code=code, severity=Severity.CRITICAL, message=message),
            ],
        )

    @classmethod
    def _source_note(
        cls, raw: Extraction, page: int, bbox: tuple[float, float, float, float]
    ) -> Extraction:
        tables = [
            b
            for b in raw.blocks
            if b.kind is BlockKind.TABLE
            and isinstance(b.locator, PdfLocator)
            and b.locator.page == page
            and _near(b.locator.bbox, bbox)
        ]
        notes = [
            (i, b)
            for i, b in enumerate(raw.blocks)
            if b.kind is BlockKind.PARAGRAPH
            and isinstance(b.locator, PdfLocator)
            and b.locator.page == page
            and b.text.strip() == _FOOTNOTE
        ]
        if len(tables) != 1 or len(notes) != 1:
            return cls._hold(
                raw, "ICCR_HRA_FOOTNOTE_STRUCTURE_UNVERIFIED", "table/note source geometry drift"
            )
        table = tables[0]
        context = table.table_context
        index, note = notes[0]
        if (
            context is None
            or not isinstance(note.locator, PdfLocator)
            or not isinstance(table.locator, PdfLocator)
        ):
            return cls._hold(
                raw, "ICCR_HRA_FOOTNOTE_STRUCTURE_UNVERIFIED", "missing typed grid or note"
            )
        shape_ok = context.grid_dimensions.rows == 5 and context.grid_dimensions.cols == 6
        cells = {(c.row_index, c.col_index): c for c in context.cells}
        anchors_ok = all(
            (c := cells.get((2, col))) is not None
            and c.text == amount
            and c.rowspan == 3
            and c.colspan == 1
            for col, amount in ((2, "INR 6500"), (3, "INR 5500"))
        )
        marked_cells_ok = (
            sum((c.text or "").strip() == "*INR 7000" for c in context.cells) == 2
        )
        note_follows = 0 < note.locator.bbox.top - table.locator.bbox.bottom < 30
        header_ok = all(
            (c := cells.get((2, col))) is not None
            and "Monthly House Rent Allowance" in [h.text for h in c.col_header_refs]
            and city in [h.text for h in c.col_header_refs]
            for col, city in ((2, "Grade I Cities"), (3, "Other Cities"))
        )
        if not (shape_ok and anchors_ok and marked_cells_ok and note_follows and header_ok):
            return cls._hold(
                raw,
                "ICCR_HRA_FOOTNOTE_STRUCTURE_UNVERIFIED",
                "ICCR allowance grid, city headers or note markers differ from reviewed original",
            )
        adjusted = list(raw.blocks)
        adjusted[index] = note.model_copy(
            update={"kind": BlockKind.FOOTNOTE, "text": "* " + _FOOTNOTE[1:]}
        )
        return Extraction(
            blocks=adjusted,
            findings=[
                *raw.findings,
                Finding(
                    code="ICCR_SOURCE_PINNED_FOOTNOTE_SPACING",
                    severity=Severity.INFO,
                    message="SHA/geometry-verified unspaced star note normalized in ICCR HRA table",
                    locator=note.locator,
                ),
            ],
        )
