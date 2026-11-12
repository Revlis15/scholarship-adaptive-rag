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

OSAKA_OUICP_SHA256 = "fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3"
_OSAKA_BULLET_BOUNDS = BBox(x0=35.5, top=99.0, x1=560.5, bottom=199.0)
_OSAKA_BULLET_HASHES = frozenset(
    {
        "c1d17b73c636e6d631b09df6c90b0ca22f32ba60f559287a7c8fb919e03f1608",
        "1e015a2472adfa7e7a3b639301b088f7c2438b0e39c3f54902c307416f8b8208",
        "d23c583a1745ee5d2c8c3d193afbb12fd8280f1f237d99724b9c44e33bfdc6a3",
        "1791336485f8b10861cf8e6430b54f3642dd022b4a9a8b75d4da5639b23bbd21",
    }
)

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
    parser_version = "2"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        result = super().extract(data, capture_ref=capture_ref)
        digest = hashlib.sha256(data).hexdigest()
        if digest == OSAKA_OUICP_SHA256:
            return self._review_osaka_bullets(result)
        if digest != AOTULE_2027_SHA256:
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

    @staticmethod
    def _review_osaka_bullets(result: Extraction) -> Extraction:
        """Reclassify *only* original two aligned bullet runs, not actual tables.

        The text remains canonical paragraphs. Other tables and all unresolved
        footnote markers retain their original CRITICAL severity.
        """
        bullets = [
            b
            for b in result.blocks
            if isinstance(b.locator, PdfLocator)
            and b.locator.page == 2
            and _within(b.locator.bbox, _OSAKA_BULLET_BOUNDS)
        ]
        candidate_findings = [
            f
            for f in result.findings
            if f.code == "UNVERIFIED_TABLE_STRUCTURE"
            and isinstance(f.locator, PdfLocator)
            and f.locator.page == 2
            and _within(f.locator.bbox, _OSAKA_BULLET_BOUNDS)
        ]
        actual_hashes = {hashlib.sha256(b.text.encode("utf-8")).hexdigest() for b in bullets}
        if (
            len(bullets) != 4
            or actual_hashes != _OSAKA_BULLET_HASHES
            or len(candidate_findings) != 2
        ):
            return result
        return Extraction(
            blocks=result.blocks,
            findings=[
                f.model_copy(
                    update={
                        "code": "V22_PDF_ALIGNED_BULLET_LIST_NOT_TABLE",
                        "severity": Severity.INFO,
                        "message": (
                            "SHA-pinned Osaka p2 four original bullet paragraphs; "
                            "no row/column relation, other table and note findings unchanged"
                        ),
                    }
                )
                if any(f is target for target in candidate_findings)
                else f
                for f in result.findings
            ],
        )
