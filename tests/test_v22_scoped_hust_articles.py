"""Synthetic-only checks for source-scoped HUST V2.2 article extraction."""

from __future__ import annotations

from sarag.adapters.parsers.hust_article import (
    HustLgdTrack2026PolicyHtmlParserAdapter,
    HustNewsArticleHtmlParserAdapter,
    SoictArticleHtmlParserAdapter,
    SoictStp2026PolicyHtmlParserAdapter,
)
from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.models import Severity


def _html(body: str) -> bytes:
    return f"<!doctype html><html><body class='ast-no-sidebar'>{body}</body></html>".encode()


def test_soict_article_includes_policy_but_not_breadcrumbs_related_news() -> None:
    source = _html(
        "<main class='site-main'><div class='breadcrumbs'>C1. Navigation</div>"
        "<article><h1>STP Master 2026</h1><div class='entry-content'>"
        "<p>Scholarship up to 6000 USD</p>"
        "<ul><li>Deadline end 18 October 2026</li></ul>"
        "<p>Internship opportunity for three months</p>"
        "</div></article></main>"
        "<aside><p>Related scholarships are not conditions</p></aside>"
    )
    adapter = SoictArticleHtmlParserAdapter()
    result = adapter.extract(source, capture_ref="V22G-004-synthetic")
    text = " ".join(b.text for b in result.blocks)
    assert "6000 USD" in text and "18 October 2026" in text
    assert "Internship opportunity" in text
    assert "Navigation" not in text and "Related scholarships" not in text
    assert result.findings == []
    locators = [b.locator for b in result.blocks]
    assert all(isinstance(loc, HtmlLocator) for loc in locators)
    assert all("/article[1]/div[1]/" in loc.element_path for loc in locators)


def test_hust_news_article_keeps_visit_and_scholarship_distinct_blocks() -> None:
    source = _html(
        "<div class='news_column'><h1>LGD Track 2026</h1>"
        "<div class='bodytext margin-bottom-lg'>"
        "<p>Visit form closes 13 November 2026</p>"
        "<p>Scholarship 50 million VND</p>"
        "<p>Graduate 2027, semester GPA 2.5, minimum two years employment</p>"
        "</div><div class='related-news'><p>Other scholarship: deadline unknown</p></div>"
        "</div><footer><p>Sidebar</p></footer>"
    )
    a = HustNewsArticleHtmlParserAdapter()
    result = a.extract(source, capture_ref="HUC-002-synthetic")
    assert len(result.blocks) == 3
    assert "13 November" in result.blocks[0].text
    assert "50 million" in result.blocks[1].text
    assert "minimum two years" in result.blocks[2].text
    assert "Other scholarship" not in " ".join(b.text for b in result.blocks)
    assert all(
        isinstance(block.locator, HtmlLocator)
        and block.locator.element_path.startswith("/html[1]/body[1]/")
        for block in result.blocks
    )


def test_missing_verified_article_root_fails_closed() -> None:
    for parser in (SoictArticleHtmlParserAdapter(), HustNewsArticleHtmlParserAdapter()):
        output = parser.extract(_html("<main><p>Unscoped policy</p></main>"), capture_ref="t")
        assert output.blocks == []
        assert len(output.findings) == 1
        assert output.findings[0].code == "HUST_ARTICLE_ROOT_UNVERIFIED"
        assert output.findings[0].severity is Severity.CRITICAL


def test_multiple_verified_article_roots_fail_closed() -> None:
    result = SoictArticleHtmlParserAdapter().extract(
        _html("<div class='entry-content'><p>A</p></div><div class='entry-content'><p>B</p></div>"),
        capture_ref="t",
    )
    assert result.blocks == []
    assert result.findings[0].code == "HUST_ARTICLE_ROOT_UNVERIFIED"


def test_verified_but_empty_root_is_not_indexable() -> None:
    result = HustNewsArticleHtmlParserAdapter().extract(
        _html("<div class='bodytext'><script>secret</script></div>"),
        capture_ref="t",
    )
    assert result.blocks == []
    assert result.findings[0].code == "HUST_ARTICLE_CONTENT_EMPTY"


def test_site_scoping_is_distinguishable_in_parser_fingerprint() -> None:
    assert (
        SoictArticleHtmlParserAdapter().config_hash
        != HustNewsArticleHtmlParserAdapter().config_hash
    )


def test_stp_second_call_adapter_excludes_recruiter_phone_and_email() -> None:
    document = _html(
        "<div class='entry-content'>"
        "<p>Samsung STP ưu tiên IT3680</p>"
        "<h2>Thông tin học bổng thạc sĩ Samsung STP</h2>"
        "<ul><li>Giá trị lên tới 6.000 USD</li>"
        "<li>Hạn nộp hồ sơ 18/10/2026</li></ul>"
        "<h3>LIÊN HỆ HỖ TRỢ</h3>"
        "<p>SĐT: 091 507 8688</p>"
        "<p>Email: staff@company.example</p>"
        "</div>"
    )
    result = SoictStp2026PolicyHtmlParserAdapter().extract(document, capture_ref="V22G-004")
    joined = " ".join(b.text for b in result.blocks)
    assert "IT3680" in joined and "6.000 USD" in joined
    assert "18/10/2026" in joined
    assert "091 507 8688" not in joined
    assert "staff@company.example" not in joined
    assert "LIÊN HỆ HỖ TRỢ" not in joined
    assert result.findings == []


def test_lgd_scholarship_only_adapter_does_not_inherit_visit_deadline() -> None:
    document = _html(
        "<div class='bodytext'>"
        "<div>📌 THÔNG TIN CHƯƠNG TRÌNH</div>"
        "<ul><li>ĐĂNG KÝ THAM GIA TRƯỚC 13/11/2026</li>"
        "<li>Tham quan 19/11/2026</li></ul>"
        "<div><span>🎓 ĐẶC BIỆT: CƠ HỘI HỌC BỔNG LGD TRACK 2026</span>"
        "<span>Học bổng 50 triệu đồng/sinh viên, GPA 2,5, tốt nghiệp năm 2027</span>"
        "<span>Làm việc 02 năm</span></div>"
        "<div>Thông tin tham quan doanh nghiệp</div>"
        "</div>"
    )
    result = HustLgdTrack2026PolicyHtmlParserAdapter().extract(
        document, capture_ref="HUC-002"
    )
    joined = " ".join(b.text for b in result.blocks)
    assert "50 triệu" in joined and "GPA 2,5" in joined
    assert "02 năm" in joined
    assert "13/11/2026" not in joined and "19/11/2026" not in joined
    assert "Thông tin tham quan" not in joined


def test_specialized_policy_adapter_fails_closed_if_publisher_structure_changes() -> None:
    samsung = SoictStp2026PolicyHtmlParserAdapter().extract(
        _html("<div class='entry-content'><p>Samsung STP 2026</p></div>"),
        capture_ref="V22G-004",
    )
    lgd = HustLgdTrack2026PolicyHtmlParserAdapter().extract(
        _html("<div class='bodytext'><p>Học bổng khác</p></div>"),
        capture_ref="HUC-002",
    )
    for result in (samsung, lgd):
        assert result.blocks == []
        assert [f.code for f in result.findings] == ["HUST_POLICY_REGION_UNVERIFIED"]
