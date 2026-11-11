"""Synthetic-only source-bound ASPX nested body regression, no publisher RAW."""

from __future__ import annotations

import hashlib

import pytest
from pydantic import ValidationError

from sarag.adapters.parsers.v22_structures import HustAsPxNestedPhdPolicyParserAdapter
from sarag.app.v22_staging import V22StagingInput
from sarag.contracts.locators import HtmlLocator


_TITLE = "Hà Nội ban hành chính sách hỗ trợ tài chính cho nghiên cứu sinh"


def _source() -> str:
    paragraphs = "".join(f"<p>Policy paragraph {i}</p>" for i in range(1, 7))
    return (
        "<html><body><nav>PRIVATE_NAV</nav>"
        f"<span id='MainContent_ctl00_ctl00_lblName'>{_TITLE}</span>"
        "<span id='MainContent_ctl00_ctl00_lblPageContent'>"
        f"<p></p><p>{paragraphs}<ol><li>Official document A</li>"
        "<li>Official document B</li></ol></p></span>"
        "<footer>UNRELATED_FOOTER</footer></body></html>"
    )


def _extract(markup: str):
    raw = markup.encode("utf-8")
    return HustAsPxNestedPhdPolicyParserAdapter().extract(
        raw, capture_ref="sha256:" + hashlib.sha256(raw).hexdigest()
    )


def test_nested_aspx_keeps_eight_claims_and_exact_original_paths() -> None:
    result = _extract(_source())
    assert not result.findings
    assert len(result.blocks) == 9
    assert [b.text for b in result.blocks[1:]] == [
        *(f"Policy paragraph {i}" for i in range(1, 7)),
        "Official document A",
        "Official document B",
    ]
    assert all(isinstance(b.locator, HtmlLocator) for b in result.blocks)
    assert len({b.locator.element_path for b in result.blocks}) == 9
    assert "UNRELATED_FOOTER" not in " ".join(b.text for b in result.blocks)
    assert "PRIVATE_NAV" not in " ".join(b.text for b in result.blocks)


def test_nested_aspx_bad_title_extra_body_and_table_fail_closed() -> None:
    wrong = _source().replace(_TITLE, "Other scholarship")
    assert {f.code for f in _extract(wrong).findings} == {"ASPX_PHD_ISSUE_UNVERIFIED"}

    extra = _source().replace("<ol>", "Unlocated deadline <ol>")
    assert not _extract(extra).blocks
    assert {f.code for f in _extract(extra).findings} == {"ASPX_PHD_LOOSE_TEXT_UNVERIFIED"}

    unexpected = _source().replace(
        "<p>Policy paragraph 3</p>", "<table><tr><td>Unknown award</td></tr></table>"
    )
    assert not _extract(unexpected).blocks
    assert {f.code for f in _extract(unexpected).findings} == {
        "ASPX_PHD_CHILD_SHAPE_UNVERIFIED"
    }


def test_nested_aspx_parser_source_id_and_no_bypass_guards() -> None:
    record = {
        "source_id": "V22G-053",
        "local_path": "raw/phd.html",
        "sha256": "0" * 64,
        "mime": "text/html",
        "parser_key": "aspx_hust_phd_nested",
        "issuer": "HUST",
        "original_url": "https://example.invalid/phd",
        "programme_id": "HANOI-PHD-SUPPORT-2026",
        "cycle_id": "2026",
    }
    assert V22StagingInput.model_validate(record).parser_key == "aspx_hust_phd_nested"
    with pytest.raises(ValidationError):
        V22StagingInput.model_validate({**record, "source_id": "V22G-052"})
    with pytest.raises(ValidationError):
        V22StagingInput.model_validate({**record, "parser_key": "aspx_hust_notice"})
    with pytest.raises(ValidationError):
        V22StagingInput.model_validate({**record, "parser_key": "hust_news_article"})
