"""Synthetic-only regression tests for HUST V2.2 parser preflight.

No real student records, private corpus bytes or signed release artifacts.
"""

from __future__ import annotations

import json

import pytest
from pydantic import TypeAdapter, ValidationError

from sarag.adapters.parsers.ctsv_json import CtsvScholarshipJsonParserAdapter
from sarag.adapters.parsers.html_tables import StructuredHtmlParserAdapter
from sarag.contracts.ids import SourceId
from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.models import BlockKind


def _ctsv(content: str | None) -> bytes:
    return json.dumps(
        {
            "ScholarshipInfo": {
                "DocumentId": 265,
                "Title": "Synthetic scholarship 2026",
                "Content": content,
                "Deadline": "2026-11-05 23:55:00",
                "Quantity": 20,
                "TotalPrice": "13000000",
                "CreateMail": "private@example.invalid",
                "ContactPhone": "private-number",
                "StatusApply": 1,
            },
            "privateUser": {"bankAccount": "DO_NOT_EXTRACT"},
        },
        ensure_ascii=False,
    ).encode("utf-8")


def test_structural_html_root_with_sidebar_or_nav_class_is_not_dropped() -> None:
    source = (
        b"<!doctype html><html class='nav-dropdown'>"
        b"<body class='ast-no-sidebar nav-dropdown'>"
        b"<nav>LOGIN MENU</nav><main><article><p>Eligible K70 students</p></article></main>"
        b"<footer>RELATED NEWS</footer></body></html>"
    )
    result = StructuredHtmlParserAdapter().extract(source, capture_ref="fixture")
    assert [b.text for b in result.blocks] == ["Eligible K70 students"]


def test_nested_site_chrome_still_filtered() -> None:
    source = (
        b"<!doctype html><html><body class='ast-no-sidebar'>"
        b"<div class='sidebar'><p>DO NOT INDEX</p></div>"
        b"<main><p>Policy 2.5</p></main></body></html>"
    )
    result = StructuredHtmlParserAdapter().extract(source, capture_ref="fixture")
    assert [b.text for b in result.blocks] == ["Policy 2.5"]


def test_ctsv_json_extracts_public_policy_with_json_path_locators() -> None:
    adapter = CtsvScholarshipJsonParserAdapter()
    data = _ctsv(
        "<h2>Conditions</h2><p>Students K69 and K70</p>"
        "<p>GPA at least 3.2</p><nav>HIDDEN MENU</nav>"
    )
    assert adapter.sniff(data)
    result = adapter.extract(data, capture_ref="raw-ctsv")
    texts = [b.text for b in result.blocks]
    assert "Title: Synthetic scholarship 2026" in texts
    assert "Deadline: 2026-11-05 23:55:00" in texts
    assert "Quantity: 20" in texts
    assert "TotalPrice: 13000000" in texts
    assert "Students K69 and K70" in texts
    assert "GPA at least 3.2" in texts
    joined = " ".join(texts)
    for sensitive in ("private@example.invalid", "private-number", "DO_NOT_EXTRACT", "HIDDEN MENU"):
        assert sensitive not in joined
    assert all(isinstance(b.locator, HtmlLocator) for b in result.blocks)
    assert all(
        b.locator.element_path.startswith("/ScholarshipInfo/")
        for b in result.blocks
        if isinstance(b.locator, HtmlLocator)
    )
    assert next(b for b in result.blocks if b.kind is BlockKind.PARAGRAPH and "K69" in b.text)


def test_ctsv_rejects_missing_content_without_fabricating_text() -> None:
    adapter = CtsvScholarshipJsonParserAdapter()
    result = adapter.extract(_ctsv(""), capture_ref="raw")
    assert result.blocks == []
    assert [finding.code for finding in result.findings] == ["CTSV_POLICY_CONTENT_MISSING"]


def test_ctsv_sniff_disallows_other_json_and_script_only_html_shell() -> None:
    adapter = CtsvScholarshipJsonParserAdapter()
    assert not adapter.sniff(b'{"description":"unrelated"}')
    assert not adapter.sniff(b"<!doctype html><html><body></body></html>")
    assert not adapter.sniff(b'{"ScholarshipInfo":"not an object"}')
    shell = b"<!doctype html><html><body><div id='app'></div><script>secret</script></body></html>"
    assert StructuredHtmlParserAdapter().extract(shell, capture_ref="fixture").blocks == []


@pytest.mark.parametrize(
    "source_id",
    [
        "DOC-001",
        "HUST-042",
        "V21-004",
        "HUC-001",
        "HLK-016",
        "V22G-054",
        "V22A-014",
        "V22J-265",
        "V22S-001",
        "V22D-4715686178848769",
    ],
)
def test_source_id_registry_supports_v22_without_breaking_v21(source_id: str) -> None:
    assert TypeAdapter(SourceId).validate_python(source_id) == source_id


@pytest.mark.parametrize(
    "source_id",
    ["V22-001", "v22G-054", "HUC-1", "V22D-x", "V22G-054 ", "V22S-0000"],
)
def test_source_id_registry_keeps_rejections(source_id: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(SourceId).validate_python(source_id)
