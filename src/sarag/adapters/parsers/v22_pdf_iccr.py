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


def _near(bbox: object, shape: tuple[float, float, float, float]) -> bool:
    return all(
        abs(float(getattr(bbox, key)) - target) <= 1.5
        for key, target in zip(("x0", "top", "x1", "bottom"), shape, strict=True)
    )


class V22IccrHraPdfHoldAdapter(HybridPdfParserAdapter):
    parser_id = "v22-iccr-hra-source-bound-pdf-hold"
    parser_version = "1"

    def __init__(self) -> None:
        # Header row 0 is a merged level/allowance title; row 1 names the two cities.
        super().__init__(PdfParserConfig(table_header_rows=2, row_header_cols=1))

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        raw = super().extract(data, capture_ref=capture_ref)
        condition = ICCR_HRA_PDFS.get(hashlib.sha256(data).hexdigest())
        if condition is None:
            return self._hold(raw, "ICCR_SOURCE_EDITION_UNVERIFIED", "unrecognized ICCR RAW hash")
        page, bbox = condition
        return self._source_note(raw, page, bbox)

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
