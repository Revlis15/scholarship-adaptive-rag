"""V2.2-only PDF raster page guard; does not change signed V2.1 PDF parser v5.

A scanned page has original physical-page provenance but no verified textual
or cell-level locator. This adapter emits an unadjudicable CRITICAL omission
even if adjacent text pages contribute enough blocks to pass a document-wide
min-content threshold. It NEVER performs OCR or fabricates source text.
"""

from __future__ import annotations

from typing import Any

from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft

from .pdf_hybrid import HybridPdfParserAdapter


class V22ScannedPdfHoldAdapter(HybridPdfParserAdapter):
    parser_id = "v22-pdf-scanned-page-hold"
    parser_version = "1"

    def _page(
        self,
        page: Any,
        fpage: Any,
        page_no: int,
        findings: list[Finding],
        loose: list[tuple[int, list[dict[str, Any]], list[dict[str, Any]]]],
    ) -> list[BlockDraft]:
        drafts = super()._page(page, fpage, page_no, findings, loose)
        width, height = float(page.width), float(page.height)
        if not any((ch.get("text") or "").strip() for ch in page.chars) and page.images:
            findings.append(
                Finding(
                    code="PDF_IMAGE_ONLY_PAGE_UNVERIFIED",
                    severity=Severity.CRITICAL,
                    message="Image-only page has no verified text or cell-level evidence locator",
                    locator=PdfLocator(
                        page=page_no, bbox=BBox(x0=0, top=0, x1=width, bottom=height)
                    ),
                )
            )
        return drafts
