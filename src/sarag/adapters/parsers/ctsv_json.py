"""Conservative source-only parser for public HUST CTSV ScholarshipInfo JSON.

The original JSON bytes are the source artifact. Only the scholarship title, deadline,
quantity, value and public Content HTML are extracted. Operational metadata (CreateMail,
application counters, account IDs and private form data) is deliberately never emitted.

This adapter is for C2 staging only: it does not grant corpus admission or bypass C3.
"""

from __future__ import annotations

import json
from typing import Any

from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft, Extraction

from .html_tables import StructuredHtmlParserAdapter


class CtsvScholarshipJsonParserAdapter(StructuredHtmlParserAdapter):
    parser_id = "hust-ctsv-scholarship-json"
    parser_version = "1"
    mimes = frozenset({"application/json"})

    def sniff(self, data: bytes) -> bool:
        try:
            wrapper = json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            return False
        return (
            isinstance(wrapper, dict)
            and isinstance(wrapper.get("ScholarshipInfo"), dict)
            and "Content" in wrapper["ScholarshipInfo"]
        )

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        wrapper: Any = json.loads(data.decode("utf-8-sig"))
        if not isinstance(wrapper, dict) or not isinstance(wrapper.get("ScholarshipInfo"), dict):
            raise ValueError("expected CTSV ScholarshipInfo object")

        scholarship = wrapper["ScholarshipInfo"]
        raw_content = scholarship.get("Content")
        if not isinstance(raw_content, str) or not raw_content.strip():
            return Extraction(
                blocks=[],
                findings=[
                    Finding(
                        code="CTSV_POLICY_CONTENT_MISSING",
                        severity=Severity.CRITICAL,
                        message="ScholarshipInfo.Content is absent or empty; no policy may be indexed",
                        locator=HtmlLocator(
                            element_path="/ScholarshipInfo/Content", capture_ref=capture_ref
                        ),
                    )
                ],
            )

        # A verified document ID is not itself a publication date or a scholarship result.
        # Explicitly allowlist public policy fields; never extract every JSON key.
        blocks: list[BlockDraft] = []
        for key, kind in (
            ("Title", BlockKind.HEADING),
            ("Deadline", BlockKind.PARAGRAPH),
            ("Quantity", BlockKind.PARAGRAPH),
            ("TotalPrice", BlockKind.PARAGRAPH),
        ):
            value = scholarship.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                continue
            text = str(value).strip()
            if not text:
                continue
            blocks.append(
                BlockDraft(
                    kind=kind,
                    text=f"{key}: {text}",
                    locator=HtmlLocator(
                        element_path=f"/ScholarshipInfo/{key}", capture_ref=capture_ref
                    ),
                )
            )

        # Wrap fragments with a structural article; never synthesize an HTML source SHA.
        # The adapter's outer parser_run retains the ORIGINAL JSON byte SHA.
        html = ("<!doctype html><html><body><article>" + raw_content + "</article></body></html>")
        extracted = super().extract(html.encode("utf-8"), capture_ref=capture_ref)
        for block in extracted.blocks:
            locator = block.locator
            if not isinstance(locator, HtmlLocator):
                raise ValueError("unexpected non-HTML locator in CTSV content")
            blocks.append(
                block.model_copy(
                    update={
                        "locator": HtmlLocator(
                            element_path="/ScholarshipInfo/Content" + locator.element_path,
                            capture_ref=capture_ref,
                        )
                    }
                )
            )
        findings = []
        for finding in extracted.findings:
            loc = finding.locator
            if isinstance(loc, HtmlLocator):
                finding = finding.model_copy(
                    update={
                        "locator": HtmlLocator(
                            element_path="/ScholarshipInfo/Content" + loc.element_path,
                            capture_ref=capture_ref,
                        )
                    }
                )
            findings.append(finding)
        return Extraction(blocks=blocks, findings=findings)
