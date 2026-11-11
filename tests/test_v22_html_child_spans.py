"""Additive V2.2 child-span contract: exact DOM runs, legacy IDs unchanged."""

from __future__ import annotations

import hashlib

import pytest
from pydantic import TypeAdapter, ValidationError

from sarag.adapters.parsers.hust_article import HustNewsAuditedHtmlParserAdapter
from sarag.contracts.locators import (
    HtmlChildSpanLocator,
    HtmlLocator,
    TypedLocator,
    locator_within,
    locators_overlap,
)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _loc(start: int, end: int, text: str = "abc") -> HtmlChildSpanLocator:
    return HtmlChildSpanLocator(
        element_path="/html[1]/body[1]/div[1]",
        capture_ref="sha256:" + "f" * 64,
        child_start=start,
        child_end=end,
        text_sha256=_sha(text),
    )


def test_legacy_html_locator_json_is_byte_stable() -> None:
    legacy = HtmlLocator(element_path="/html[1]/body[1]/p[1]", capture_ref="SHA")
    assert legacy.model_dump(mode="json") == {
        "kind": "html", "element_path": "/html[1]/body[1]/p[1]", "capture_ref": "SHA"
    }
    assert TypeAdapter(TypedLocator).validate_python(
        legacy.model_dump(mode="json")
    ) == legacy


def test_additive_span_json_and_validation() -> None:
    span = _loc(2, 5)
    as_json = span.model_dump(mode="json")
    assert as_json["kind"] == "html_child_span"
    assert as_json["child_start"] == 2 and as_json["child_end"] == 5
    assert TypeAdapter(TypedLocator).validate_python(as_json) == span
    for start, end in ((2, 2), (4, 1), (-1, 3)):
        with pytest.raises(ValidationError):
            _loc(start, end)


def test_span_scope_and_overlap_are_conservative() -> None:
    first, adjacent, overlap = _loc(0, 2), _loc(2, 3), _loc(1, 3)
    parent = HtmlLocator(element_path="/html[1]/body[1]/div[1]", capture_ref=first.capture_ref)
    assert locator_within(first, parent)
    assert not locator_within(parent, first)
    assert locators_overlap(first, parent)
    assert not locators_overlap(first, adjacent)
    assert locators_overlap(first, overlap)
    assert not locator_within(first, overlap)
    assert locator_within(_loc(1, 2), overlap)
    assert not locators_overlap(
        first, HtmlLocator(element_path=parent.element_path, capture_ref="different")
    )


def test_repair_mixed_inline_and_plaintext_child_run_from_source() -> None:
    source = (
        "<!doctype html><html><body><div class='bodytext'>"
        "Học bổng <strong>07 suất</strong> gồm 3 suất 10 triệu."
        "<p>Điều kiện xét riêng</p>"
        "Hạn <span>03/11/2026</span> theo QLĐT."
        "</div></body></html>"
    ).encode()
    parsed = HustNewsAuditedHtmlParserAdapter().extract(source, capture_ref="sha256:test")
    assert not parsed.findings
    loose = [block for block in parsed.blocks if "Học bổng" in block.text or "QLĐT" in block.text]
    assert len(loose) == 2
    assert all(isinstance(block.locator, HtmlChildSpanLocator) for block in loose)
    assert [b.locator.child_start for b in loose] == [0, 4]
    assert loose[0].locator.text_sha256 == _sha("Học bổng 07 suất gồm 3 suất 10 triệu.")


def test_identical_duplicate_child_runs_stay_critical_hold() -> None:
    source = (
        "<!doctype html><html><body><div class='bodytext'>"
        "Thông tin giống nhau<p>Quy định khác</p>Thông tin giống nhau"
        "</div></body></html>"
    ).encode()
    extracted = HustNewsAuditedHtmlParserAdapter().extract(source, capture_ref="sha256:test")
    findings = [f for f in extracted.findings if f.code == "HTML_LOCATOR_SCOPE_OVERBROAD"]
    assert len(findings) == 2
    assert not any(isinstance(b.locator, HtmlChildSpanLocator) for b in extracted.blocks)


def test_existing_exact_paragraph_locator_does_not_change() -> None:
    original = (
        "<!doctype html><html><body><div class='bodytext'>"
        "<p>Một chính sách đủ rõ</p></div></body></html>"
    ).encode()
    extracted = HustNewsAuditedHtmlParserAdapter().extract(
        original, capture_ref="sha256:original"
    )
    assert extracted.findings == []
    assert len(extracted.blocks) == 1
    assert type(extracted.blocks[0].locator) is HtmlLocator


def test_entity_and_unicode_nfc_match_without_fuzzy_substrings() -> None:
    original = (
        "<!doctype html><html><body><div class='bodytext'>"
        "Học&nbsp;bổng <strong>30&nbsp;triệu</strong>"
        "<p>Nhóm khác</p>"
        "</div></body></html>"
    ).encode()
    extracted = HustNewsAuditedHtmlParserAdapter().extract(
        original, capture_ref="sha256:nfc"
    )
    assert not extracted.findings
    assert isinstance(extracted.blocks[0].locator, HtmlChildSpanLocator)
