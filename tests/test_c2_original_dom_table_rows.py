"""C2: original DOM table-row locators; V2.1 parser unchanged."""

from __future__ import annotations

import hashlib

from sarag.adapters.parsers.html_tables import StructuredHtmlParserAdapter
from sarag.adapters.parsers.hust_article import HustNewsAuditedHtmlParserAdapter
from sarag.contracts.locators import HtmlChildSpanLocator
from sarag.domain.knowledge.models import BlockKind


def test_v22_audited_parser_cites_original_tbody_rows_not_synthetic_tr() -> None:
    raw = (
        b"<!doctype html><html><body><div class='bodytext'><p>Exchange information</p>"
        b"<table><tbody><tr><td>Term</td><td>Summer 2026</td></tr>"
        b"<tr><td>Tuition</td><td>Waived</td></tr></tbody></table>"
        b"</div></body></html>"
    )
    ref = "sha256:" + hashlib.sha256(raw).hexdigest()
    v22 = HustNewsAuditedHtmlParserAdapter().extract(raw, capture_ref=ref)
    rows = [
        block
        for block in v22.blocks
        if block.kind is BlockKind.PARAGRAPH and "tbody" in block.locator.element_path
    ]
    assert len(rows) == 2
    assert rows[0].text == "Term Summer 2026"
    assert rows[1].text == "Tuition Waived"
    assert rows[0].locator.element_path.endswith("/table[1]/tbody[1]/tr[1]")
    assert rows[1].locator.element_path.endswith("/table[1]/tbody[1]/tr[2]")
    assert not v22.findings

    # The legacy V2.1 parser still emits its old synthetic locator/pipe text.
    legacy = StructuredHtmlParserAdapter().extract(raw, capture_ref=ref)
    assert any("/table[1]/tr[1]" in b.locator.element_path for b in legacy.blocks)
    assert any(" | " in b.text for b in legacy.blocks if b.kind is BlockKind.PARAGRAPH)


def test_identical_section_labels_cite_distinct_verified_dom_spans() -> None:
    # Same heading for two distinct programmes; each original child span remains unique.
    raw = (
        b"<html><body><div class='bodytext'>"
        b"<ul><li>Track one</li></ul><span>Required documents:</span>"
        b"<ul><li>CV for track one</li></ul>"
        b"<ul><li>Track two</li></ul><span>Required documents:</span>"
        b"<ul><li>CV for track two</li></ul>"
        b"</div></body></html>"
    )
    ref = "sha256:" + hashlib.sha256(raw).hexdigest()
    result = HustNewsAuditedHtmlParserAdapter().extract(raw, capture_ref=ref)
    labels = [block for block in result.blocks if block.text == "Required documents:"]
    assert len(labels) == 2
    assert not result.findings
    assert all(isinstance(block.locator, HtmlChildSpanLocator) for block in labels)
    assert labels[0].locator.child_start < labels[1].locator.child_start
    assert labels[0].locator.text_sha256 == labels[1].locator.text_sha256
    assert labels[0].locator.capture_ref == labels[1].locator.capture_ref == ref
