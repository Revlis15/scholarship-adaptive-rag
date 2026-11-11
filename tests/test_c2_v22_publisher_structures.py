"""Synthetic source-scoped structure QA, no real RAW in GitHub CI."""

from __future__ import annotations

import hashlib
import json

from sarag.adapters.parsers.v22_structures import (
    CttKkhtDetail2026ParserAdapter,
    EhustScholarshipNextDataParserAdapter,
    HustAsPxArticleParserAdapter,
    HustCttArticleParserAdapter,
    QldtDiscoverNusNextDataParserAdapter,
)
from sarag.contracts.locators import HtmlChildSpanLocator


def _run(parser, html: str):
    raw = html.encode("utf-8")
    return parser.extract(raw, capture_ref="sha256:" + hashlib.sha256(raw).hexdigest())


def _next_data(key: str, value: dict, other: str = "SECRET_PRIVATE") -> str:
    payload = json.dumps(
        {
            "props": {
                "pageProps": {
                    key: value,
                    "exchanges": [{"name": "UNRELATED-PRIVATE"}],
                    "initialState": {"privateUser": other},
                }
            }
        },
        ensure_ascii=False,
    )
    return '<script id="__NEXT_DATA__" type="application/json">' + payload + "</script>"


def test_aspx_exact_article_excludes_related_news_and_sidebar() -> None:
    raw = (
        "<html><body><nav>PRIVATE_NAV</nav><table id='tblShow'><tr><td>"
        "<span id='MainContent_ctl00_ctl00_lblName'>Scholarship 2026</span>"
        "</td></tr><tr><td>"
        "<span id='MainContent_ctl00_ctl00_lblPageContent'>"
        "<p>Applicant conditions 2026</p><p>Deadline 01/10/2026</p>"
        "</span></td></tr><tr><td><p>UNRELATED_ATTACHMENT</p></td></tr></table>"
        "<table id='MainContent_ctl00_ctl00_ListRelationNews_MyList'>"
        "<tr><td>UNRELATED_NEWS</td></tr></table></body></html>"
    )
    result = _run(HustAsPxArticleParserAdapter(), raw)
    text = " ".join(b.text for b in result.blocks)
    assert "Applicant conditions 2026" in text
    assert "Scholarship 2026" in text
    assert "UNRELATED_" not in text and "PRIVATE_NAV" not in text
    assert not result.findings
    assert all(b.locator.element_path.startswith("/") for b in result.blocks)


def test_aspx_missing_or_ambiguous_article_root_holds() -> None:
    result = _run(HustAsPxArticleParserAdapter(), "<html><body><p>Scholarship</p></body></html>")
    assert not result.blocks
    assert result.findings[0].severity.value == "CRITICAL"


def test_ctt_article_has_exact_source_child_spans_without_unrelated_content() -> None:
    raw = (
        "<html><body><nav>OUTSIDE_ARTICLE</nav><div class='col-md-9 col-xs-12'>"
        "<h3>Học bổng Trần Đại Nghĩa học kỳ I năm học 2026-2027</h3>"
        "<div style='text-align: justify;'><span><span>"
        "<strong>Điều kiện</strong><br/>K71 applies<br/>Hạn 09/10/2026"
        "</span></span></div></div><footer>UNRELATED_NEWS</footer></body></html>"
    )
    result = _run(HustCttArticleParserAdapter(), raw)
    text = " ".join(b.text for b in result.blocks)
    assert "Trần Đại Nghĩa" in text and "09/10/2026" in text
    assert "OUTSIDE_ARTICLE" not in text and "UNRELATED_NEWS" not in text
    assert result.findings == []
    assert [b.text for b in result.blocks[1:]] == ["Điều kiện", "K71 applies", "Hạn 09/10/2026"]
    assert all(isinstance(b.locator, HtmlChildSpanLocator) for b in result.blocks[1:])
    assert all(b.locator.child_end > b.locator.child_start for b in result.blocks[1:])


def test_nus_nextdata_binds_exact_selected_exchange_not_sidebar_exchanges() -> None:
    source = (
        "<html><body><div class='scholarship-info-detail_content-main'>"
        "<p>NUS Singapore: student exchange details</p></div>"
        "<aside>UNRELATED-PRIVATE</aside>"
        + _next_data(
            "exchange",
            {
                "name": "DiscoverNUS Semester 2 AY2026-27 (Jan–May 2027)",
                "contactIds": [9988],
                "content": "",
            },
        )
        + "</body></html>"
    )
    result = _run(QldtDiscoverNusNextDataParserAdapter(), source)
    text = " ".join(b.text for b in result.blocks)
    assert "NUS Singapore" in text and "UNRELATED" not in text
    assert not result.findings


def test_nextdata_wrong_or_missing_target_fails_closed() -> None:
    raw = "<html><body>" + _next_data("exchange", {"name": "Other exchange"}) + "</body></html>"
    result = _run(QldtDiscoverNusNextDataParserAdapter(), raw)
    assert not result.blocks
    assert "QLDT_NEXTDATA_TARGET_UNVERIFIED" in {f.code for f in result.findings}


def test_ehust_nextdata_extracts_selected_policy_without_personal_state() -> None:
    raw = (
        "<html><body>"
        + _next_data(
            "currentScholarship",
            {
                "name": "Học bổng Nhật Minh năm 2026",
                "description": "<p>Eligibility for HUST K70</p><p>Deadline 06/11/2026</p>",
                "userId": 999,
                "userName": "SECRET_PRIVATE",
                "registerNum": 88,
            },
        )
        + "</body></html>"
    )
    result = _run(EhustScholarshipNextDataParserAdapter(), raw)
    text = " ".join(b.text for b in result.blocks)
    assert "HUST K70" in text and "Nhật Minh" in text
    assert "SECRET_PRIVATE" not in text and "UNRELATED-PRIVATE" not in text
    assert not result.findings
    assert all(
        b.locator.element_path.startswith("/__NEXT_DATA__/props/pageProps/currentScholarship/")
        for b in result.blocks
    )


def test_ehust_nextdata_rejects_other_programme_even_if_html_contains_policy() -> None:
    raw = (
        "<html><body>"
        + _next_data(
            "currentScholarship",
            {
                "name": "Other scholarship",
                "description": "<p>Eligibility for HUST K70</p>",
            },
        )
        + "</body></html>"
    )
    result = _run(EhustScholarshipNextDataParserAdapter(), raw)
    assert not result.blocks
    assert result.findings[0].severity.value == "CRITICAL"


def test_nus_original_shape_empty_ssr_body_must_not_promote_other_card() -> None:
    # Reproduces the original-source structure, not private RAW bytes.
    # NextData describes the correct edition, but its selected content is empty;
    # the only table lives inside an unrelated exchange recommendation card.
    source = (
        "<html><body><div class='scholarship-info-detail_content-main'></div>"
        "<a><div class='other-scholarship-card'><table>"
        "<tr><th>Loại học bổng</th><th>Trợ cấp</th></tr>"
        "<tr><td>Other exchange</td><td>850 EUR</td></tr>"
        "</table></div></a>"
        + _next_data(
            "exchange",
            {
                "name": "DiscoverNUS Semester 2 AY2026-27 (Jan–May 2027)",
                "content": "",
                "info": "",
            },
        )
        + "</body></html>"
    )
    result = _run(QldtDiscoverNusNextDataParserAdapter(), source)
    assert result.blocks == []
    assert {f.code for f in result.findings} == {"QLDT_SELECTED_POLICY_EMPTY"}
    assert all(f.severity.value == "CRITICAL" for f in result.findings)


def test_ctt_unverified_extra_body_text_holds_instead_of_misciting() -> None:
    raw = (
        "<html><body><h3>Học bổng Trần Đại Nghĩa học kỳ I năm học 2026-2027</h3>"
        "<div style='text-align: justify;'><span><span>"
        "<strong>Eligibility</strong><br/>K71 applies<br/>Deadline 09/10/2026"
        "</span></span><p>Additional eligibility not in the selected span</p>"
        "</div></body></html>"
    )
    result = _run(HustCttArticleParserAdapter(), raw)
    assert result.blocks == []
    assert {f.code for f in result.findings} == {"CTT_CHILDSPAN_BODY_MISMATCH"}


def test_ctt_ambiguous_line_broken_span_fails_closed() -> None:
    raw = (
        "<html><body><h3>Học bổng Trần Đại Nghĩa học kỳ I năm học 2026-2027</h3>"
        "<div style='text-align: justify;'>"
        "<span>A<br/>B<br/>C</span><span>D<br/>E<br/>F</span>"
        "</div></body></html>"
    )
    result = _run(HustCttArticleParserAdapter(), raw)
    assert result.blocks == []
    assert {f.code for f in result.findings} == {"CTT_CHILDSPAN_ROOT_UNVERIFIED"}


def test_ctt_kkht_detail_original_child_lines_not_unrelated_chrome() -> None:
    title = (
        "[Ban CTSV-Ban ĐT] Thông báo về kết quả đánh giá điều kiện "
        "được xét học bổng kỳ 2026.1"
    )
    source = (
        "<html><body><nav>UNRELATED_NAV</nav>"
        "<div class='col-md-9 col-xs-12'><h3>" + title + "</h3>"
        "<span><span style='font-size:16px;'>"
        "Preliminary conditions<br/>Questions deadline 01/11/2026"
        "<br/>Award decision will be published later"
        "</span></span><div>Student Affairs Department</div>"
        "<br/><br/></div><footer>UNRELATED_FOOTER</footer></body></html>"
    )
    result = _run(CttKkhtDetail2026ParserAdapter(), source)
    assert not result.findings
    assert [b.text for b in result.blocks[1:]] == [
        "Preliminary conditions",
        "Questions deadline 01/11/2026",
        "Award decision will be published later",
        "Student Affairs Department",
    ]
    assert all(isinstance(b.locator, HtmlChildSpanLocator) for b in result.blocks[1:4])
    assert "UNRELATED_" not in " ".join(b.text for b in result.blocks)


def test_ctt_kkht_detail_amendment_individual_paragraphs() -> None:
    title = (
        "Thông báo về việc điều chỉnh thời gian công bố kết quả xét cấp "
        "học bổng khuyến khích học tập học kỳ 2026.1"
    )
    source = (
        "<html><body><div class='col-md-9 col-xs-12'>"
        "<h3>" + title + "</h3>"
        "<div><span>Publication postponed</span></div>"
        "<div>&nbsp;</div><div><span>New date to be announced</span></div>"
        "<div><span>Check official HUST channels</span></div></div>"
        "<aside>UNRELATED_NOTICE</aside></body></html>"
    )
    result = _run(CttKkhtDetail2026ParserAdapter(), source)
    assert not result.findings
    assert [b.text for b in result.blocks[1:]] == [
        "Publication postponed",
        "New date to be announced",
        "Check official HUST channels",
    ]
    assert "UNRELATED_NOTICE" not in " ".join(b.text for b in result.blocks)


def test_ctt_kkht_listing_and_unknown_cycle_fail_closed() -> None:
    title = (
        "Thông báo về việc điều chỉnh thời gian công bố kết quả xét cấp "
        "học bổng khuyến khích học tập học kỳ 2026.1"
    )
    listing = _run(
        CttKkhtDetail2026ParserAdapter(),
        "<html><body><div class='col-md-9 col-xs-12'>"
        "<h3>" + title + "</h3>"
        "<li class='serviceContent'>Different programme card</li>"
        "<div>Notice body</div></div></body></html>",
    )
    assert not listing.blocks
    assert {f.code for f in listing.findings} == {"CTT_KKHT_LISTING_NOT_ARTICLE"}
    wrong = _run(
        CttKkhtDetail2026ParserAdapter(),
        "<html><body><div class='col-md-9 col-xs-12'>"
        "<h3>Unrelated programme 2025</h3><div>Policy paragraph</div>"
        "</div></body></html>",
    )
    assert not wrong.blocks
    assert {f.code for f in wrong.findings} == {"CTT_KKHT_EDITION_UNVERIFIED"}
