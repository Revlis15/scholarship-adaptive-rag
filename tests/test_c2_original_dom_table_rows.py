"""C2: original DOM table-row locators; V2.1 parser unchanged."""
from __future__ import annotations

import hashlib

from sarag.adapters.parsers.html_tables import StructuredHtmlParserAdapter
from sarag.adapters.parsers.hust_article import HustNewsAuditedHtmlParserAdapter
from sarag.domain.knowledge.models import BlockKind


def test_v22_audited_parser_cites_original_tbody_rows_not_synthetic_tr() -> None:
    raw = (
        "<!doctype html><html><body><div class='bodytext'><p>Exchange information</p>"
        "<table><tbody><tr><td>Term</td><td>Summer 2026</td></tr>"
        "<tr><td>Tuition</td><td>Waived</td></tr></tbody></table>"
        "</div></body></html>"
    ).encode()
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
