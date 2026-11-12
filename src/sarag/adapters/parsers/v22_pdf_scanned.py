"""V2.2-only PDF incomplete-page HOLD; signed V2.1 PDF parser v5 unchanged.

An absent PDF text layer does not prove a page is blank: a rendered page
may contain image scans or vector/outlined text. A small text overlay can
also hide a full-page raster. Each such page needs separate source review
before any claim/citation is allowed. No OCR text or locators are fabricated.
"""

from __future__ import annotations

from typing import Any

from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft

from .pdf_hybrid import HybridPdfParserAdapter

# Conservative V2.2 source-bound preflight thresholds, not general OCR heuristics.
DOMINANT_RASTER_PAGE_FRACTION = 0.85


def _max_image_coverage(page: Any, width: float, height: float) -> float:
    """Largest single raster's bounded page area, not a sum of overlaps."""
    if width <= 0 or height <= 0:
        return 0.0
    maximum = 0.0
    for image in page.images:
        x0 = float(image.get("x0", 0))
        x1 = float(image.get("x1", 0))
        top = float(image.get("top", 0))
        bottom = float(image.get("bottom", 0))
        iw = min(max(0.0, x1 - x0), width)
        ih = min(max(0.0, bottom - top), height)
        maximum = max(maximum, iw * ih / (width * height))
    return maximum


class V22ScannedPdfHoldAdapter(HybridPdfParserAdapter):
    parser_id = "v22-pdf-scanned-page-hold"
    parser_version = "4"

    def _page(
        self,
        page: Any,
        fpage: Any,
        page_no: int,
        findings: list[Finding],
        loose: list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]],
    ) -> list[BlockDraft]:
        # Parse the page for detection, but never retain partial claims from a
        # page whose visible contents cannot be verified.
        loose_before = len(loose)
        drafts = super()._page(page, fpage, page_no, findings, loose)
        width, height = float(page.width), float(page.height)
        glyphs = sum(bool((ch.get("text") or "").strip()) for ch in page.chars)
        if glyphs == 0:
            if page.images:
                code = "PDF_IMAGE_ONLY_PAGE_UNVERIFIED"
                message = "Image-only page lacks verified text and cell-level evidence"
            else:
                code = "PDF_NO_GLYPHS_NO_RASTER_UNVERIFIED"
                message = "Vector content or blank page unverified; no text or raster object"
        elif _max_image_coverage(page, width, height) >= DOMINANT_RASTER_PAGE_FRACTION:
            # Even a long selectable text overlay does not validate the image beneath it.
            # Fail closed rather than using a glyph-count threshold as a bypass.
            code = "PDF_DOMINANT_RASTER_SPARSE_TEXT_UNVERIFIED"
            message = "Text overlay over a dominant raster; page content not verified"
        else:
            return drafts

        findings.append(
            Finding(
                code=code,
                severity=Severity.CRITICAL,
                message=message,
                locator=PdfLocator(page=page_no, bbox=BBox(x0=0, top=0, x1=width, bottom=height)),
            )
        )
        del loose[loose_before:]  # unverified page cannot back downstream claims
        return []  # including any sparse text overlay on a full-page raster
