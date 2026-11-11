"""C2 regression for source-bound CTT 2026.1 detail notices (synthetic only).

No original publisher RAW, personal contacts, or final admission in these fixtures.
"""

from __future__ import annotations

import hashlib

import pytest
from pydantic import ValidationError

from sarag.adapters.parsers.v22_structures import CttKkhtDetail2026ParserAdapter
from sarag.app.v22_staging import V22StagingInput
from sarag.contracts.locators import HtmlChildSpanLocator, HtmlLocator


TITLE_RESULT = (
    "[Ban CTSV-Ban ĐT] Thông báo về kết quả đánh giá điều kiện "
    "được xét học bổng kỳ 2026.1"
)
TITLE_AMENDMENT = (
    "Thông báo về việc điều chỉnh thời gian công bố kết quả xét cấp "
    "học bổng khuyến khích học tập học kỳ 2026.1"
)


def _parse(markup: str):
    data = markup.encode("utf-8")
    return CttKkhtDetail2026ParserAdapter().extract(
        data, capture_ref="sha256:" + hashlib.sha256(data).hexdigest()
    )


def _manifest(source_id: str, parser_key: str) -> V22StagingInput:
    return V22StagingInput(
        source_id=source_id,
        local_path="original.html",
        sha256="0" * 64,
        mime="text/html",
        parser_key=parser_key,
        issuer="HUST",
        original_url="https://ctt.hust.edu.vn/",
        programme_id="KKHT-2026-1",
        cycle_id="2026.1",
    )


def test_ctt_kkht_result_notice_direct_child_spans_exclude_chrome() -> None:
    raw = (
        "<html><body><nav>UNRELATED_NAV</nav>"
        "<div class='col-md-9 col-xs-12'><h3>" + TITLE_RESULT + "</h3>"
        "<span><span style='font-size:16px;'>"
        "Result is only preliminary<br/>Deadline for questions 01/11/2026"
        "<br/>Final award will be announced separately"
        "</span></span><div>Student Affairs Department</div>"
        "<br/><br/></div><footer>UNRELATED_FOOTER</footer></body></html>"
    )
    result = _parse(raw)
    assert not result.findings
    assert [b.text for b in result.blocks[1:]] == [
        "Result is only preliminary",
        "Deadline for questions 01/11/2026",
        "Final award will be announced separately",
        "Student Affairs Department",
    ]
    assert all(isinstance(b.locator, HtmlChildSpanLocator) for b in result.blocks[1:4])
    assert all(isinstance(b.locator, HtmlLocator) for b in (result.blocks[0], result.blocks[4]))
    assert "UNRELATED_" not in " ".join(b.text for b in result.blocks)


def test_ctt_kkht_amendment_each_paragraph_has_original_locator() -> None:
    raw = (
        "<html><body><div class='col-md-9 col-xs-12'><h3>"
        + TITLE_AMENDMENT
        + "</h3><div><span>Publication has been postponed</span></div>"
        "<div>&nbsp;</div><div><span>Revised results will be announced later</span></div>"
        "<div><span>Please monitor HUST channels</span></div>"
        "</div><aside>UNRELATED_OTHER_CALL</aside></body></html>"
    )
    result = _parse(raw)
    assert not result.findings
    assert [b.text for b in result.blocks[1:]] == [
        "Publication has been postponed",
        "Revised results will be announced later",
        "Please monitor HUST channels",
    ]
    assert all(isinstance(b.locator, HtmlLocator) for b in result.blocks)
    assert "UNRELATED_OTHER_CALL" not in " ".join(b.text for b in result.blocks)


def test_ctt_kkht_index_never_pretends_to_be_detail_article() -> None:
    raw = (
        "<html><body><div class='col-md-9 col-xs-12'>"
        "<h3>" + TITLE_AMENDMENT + "</h3>"
        "<li class='serviceContent'><a>Other scholarship</a></li>"
        "<div>Publication has been postponed</div>"
        "</div></body></html>"
    )
    result = _parse(raw)
    assert not result.blocks
    assert {f.code for f in result.findings} == {"CTT_KKHT_LISTING_NOT_ARTICLE"}


def test_ctt_kkht_unknown_cycle_and_unanchored_text_fail_closed() -> None:
    wrong = _parse(
        "<html><body><div class='col-md-9 col-xs-12'>"
        "<h3>Học bổng khác 2025.2</h3>"
        "<div>Other eligible students</div></div></body></html>"
    )
    assert not wrong.blocks
    assert {f.code for f in wrong.findings} == {"CTT_KKHT_EDITION_UNVERIFIED"}
    loose = _parse(
        "<html><body><div class='col-md-9 col-xs-12'>"
        "<h3>" + TITLE_AMENDMENT + "</h3>UNANCHORED_POLICY"
        "<div>Body item</div><div>Second item</div>"
        "</div></body></html>"
    )
    assert not loose.blocks
    assert {f.code for f in loose.findings} == {"CTT_KKHT_LOOSE_TEXT_UNVERIFIED"}


def test_ctt_kkht_parser_is_bound_only_to_two_verified_source_ids() -> None:
    assert _manifest("HUC-014", "ctt_kkht_detail").parser_key == "ctt_kkht_detail"
    assert _manifest("V22A-001", "ctt_kkht_detail").parser_key == "ctt_kkht_detail"
    with pytest.raises(ValidationError):
        _manifest("V22G-023", "ctt_kkht_detail")
    with pytest.raises(ValidationError):
        _manifest("HUC-014", "hust_news_article")
