"""SHA-pinned V2.2 partner PDF guard for embedded, non-policy figures.

This is non-admitting staging only. A false-positive table heuristic over a
reviewed raster illustration can be reclassified only for one exact original
RAW and exact overlay blocks; otherwise all CRITICAL findings are preserved.
The illustration text is *removed*, never quietly promoted as a table.
"""

from __future__ import annotations

import hashlib

from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import Finding, Severity
from sarag.domain.knowledge.ports import Extraction

from .v22_pdf_scanned import V22ScannedPdfHoldAdapter

AOTULE_2027_SHA256 = "832c549dc8d8d6103ddbc242781a40ab4e9aa6950ea15a03068a2a809cd40054"
_AOTULE_FIGURE = BBox(x0=49.22, top=504.87, x1=553.17, bottom=774.73)
_AOTULE_EXPECTED_OVERLAY = frozenset(
    {
        "Engineering schools",
        "- School of Engineering; 5 departments",
        "- School of Material and Chemical Technology; 2 departments",
        "- School of Environment and Society; 4 departments",
    }
)


def _within(inner: BBox, outer: BBox) -> bool:
    return (
        inner.x0 >= outer.x0
        and inner.x1 <= outer.x1
        and inner.top >= outer.top
        and inner.bottom <= outer.bottom
    )


class V22PartnerAnnexPdfHoldAdapter(V22ScannedPdfHoldAdapter):
    parser_id = "v22-pdf-partner-annex-figure-guard"
    parser_version = "1"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        result = super().extract(data, capture_ref=capture_ref)
        if hashlib.sha256(data).hexdigest() != AOTULE_2027_SHA256:
            return result

        # The original p3 figure contains a pasted school hierarchy screenshot
        # with four overlaid OCR-independent PDF text lines. Neither a canonical
        # table nor financial/eligibility claims may be inferred from the image.
        blocks_in_figure = [
            b
            for b in result.blocks
            if isinstance(b.locator, PdfLocator)
            and b.locator.page == 3
            and _within(b.locator.bbox, _AOTULE_FIGURE)
        ]
        spurious = [
            f
            for f in result.findings
            if f.code == "UNVERIFIED_TABLE_STRUCTURE"
            and isinstance(f.locator, PdfLocator)
            and f.locator.page == 3
            and _within(f.locator.bbox, _AOTULE_FIGURE)
        ]
        # Preserve the original HOLD on any source drift, geometry drift,
        # unexpected caption, extra block, or changed table detector. No
        # silence-by-heuristic: the four exact overlay lines are the proof.
        if len(spurious) != 1 or {b.text for b in blocks_in_figure} != _AOTULE_EXPECTED_OVERLAY:
            return result

        excluded_ids = {id(b) for b in blocks_in_figure}
        return Extraction(
            blocks=[b for b in result.blocks if id(b) not in excluded_ids],
            findings=[f for f in result.findings if f is not spurious[0]]
            + [
                Finding(
                    code="V22_PDF_NON_POLICY_ORG_CHART_EXCLUDED",
                    severity=Severity.INFO,
                    message=(
                        "SHA-pinned AOTULE p3 school hierarchy illustration and four "
                        "overlaid labels excluded from canonical text and table citations"
                    ),
                    locator=PdfLocator(page=3, bbox=_AOTULE_FIGURE),
                )
            ],
        )
