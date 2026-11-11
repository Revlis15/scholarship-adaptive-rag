"""Synthetic-only checks for source-scoped HUST V2.2 article extraction."""

from __future__ import annotations

from sarag.adapters.parsers.hust_article import (
    CiedArticleHtmlParserAdapter,
    FamiArticleHtmlParserAdapter,
    HustLgdTrack2026PolicyHtmlParserAdapter,
    HustNewsArticleHtmlParserAdapter,
    HustNewsAuditedHtmlParserAdapter,
    SoictArticleHtmlParserAdapter,
    SoictStp2026PolicyHtmlParserAdapter,
    SoonGilYoon2026PolicyHtmlParserAdapter,
)
from sarag.contracts.locators import HtmlChildSpanLocator, HtmlLocator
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
    result = HustLgdTrack2026PolicyHtmlParserAdapter().extract(document, capture_ref="HUC-002")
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


def test_audited_article_repairs_unique_loose_text_ranges_without_parent_citations() -> None:
    source = _html(
        "<main><div class='bodytext'>Prefix unsupported context "
        "<p>Specific verified programme requirement</p>"
        "Suffix unrelated paragraph</div></main>"
    )
    result = HustNewsAuditedHtmlParserAdapter().extract(source, capture_ref="V22G-005")
    assert any(b.text == "Specific verified programme requirement" for b in result.blocks)
    assert not result.findings
    loose = [b for b in result.blocks if "unrelated" in b.text or "Prefix" in b.text]
    assert len(loose) == 2
    assert all(isinstance(b.locator, HtmlChildSpanLocator) for b in loose)
    assert loose[0].locator.child_end <= loose[1].locator.child_start
    exact = [b for b in result.blocks if b.text == "Specific verified programme requirement"]
    assert len(exact) == 1 and type(exact[0].locator) is HtmlLocator


def test_audited_article_with_exact_paragraph_path_passes() -> None:
    source = _html("<div class='bodytext'><p>Only exact policy content</p></div>")
    result = HustNewsAuditedHtmlParserAdapter().extract(source, capture_ref="V22G-002")
    assert result.findings == []
    assert [b.text for b in result.blocks] == ["Only exact policy content"]


def test_cied_and_fami_opt_in_article_root_selectors() -> None:
    source_cied = _html(
        "<main><div class='navigation'>Other opportunities</div>"
        "<div class='entry-content'><h2>SEOULTECH 2027</h2><p>Documented policy</p></div></main>"
    )
    cied = CiedArticleHtmlParserAdapter().extract(source_cied, capture_ref="V22G-050")
    assert cied.findings == []
    assert "SEOULTECH 2027" in " ".join(b.text for b in cied.blocks)
    assert "Other opportunities" not in " ".join(b.text for b in cied.blocks)

    source_fami = _html(
        "<div class='article-content'><h2>FaMI scholarship 2026</h2>"
        "<p>Application conditions documented</p></div>"
        "<aside>Unrelated scholarship 2028</aside>"
    )
    fami = FamiArticleHtmlParserAdapter().extract(source_fami, capture_ref="HUC-019")
    assert fami.findings == []
    assert "FaMI scholarship 2026" in " ".join(b.text for b in fami.blocks)
    assert "Unrelated scholarship" not in " ".join(b.text for b in fami.blocks)


def test_audited_article_missing_or_duplicate_root_fails_closed() -> None:
    for body in (
        "<div class='article-content'><p>Wrong root</p></div>",
        "<div class='bodytext'><p>A</p></div><div class='bodytext'><p>B</p></div>",
    ):
        result = HustNewsAuditedHtmlParserAdapter().extract(_html(body), capture_ref="TEST")
        assert not result.blocks
        assert "HUST_ARTICLE_ROOT_UNVERIFIED" in {f.code for f in result.findings}


def _soon_gil_article(*, contact_heading: str = "Thắc mắc liên hệ") -> bytes:
    return _html(
        "<div class='bodytext'>"
        "<strong>Số lượng:</strong> 7 suất (3 suất 10 triệu đồng)"
        "<br><strong>Điều kiện:</strong>"
        "<ul><li>Vi điện tử và công nghệ nano HUST</li></ul>"
        "<strong>Hồ sơ xét cấp học bổng</strong> trên QLĐT"
        "<strong>Hạn đăng ký 03/11/2026</strong>."
        f"<strong>{contact_heading}</strong>"
        "<p>Email: person@example.invalid - SĐT: 0123456789</p>"
        "</div>"
    )


def test_soon_gil_contact_section_excluded_before_chunk_preview() -> None:
    adapter = SoonGilYoon2026PolicyHtmlParserAdapter()
    result = adapter.extract(_soon_gil_article(), capture_ref="sha256:synthetic")
    assert not result.findings
    policy = " ".join(block.text for block in result.blocks)
    assert "7 suất" in policy and "Vi điện tử" in policy
    assert "03/11/2026" in policy
    assert "0123456789" not in policy
    assert "person@example.invalid" not in policy
    assert "Thắc mắc liên hệ" not in policy


def test_soon_gil_missing_or_reordered_contact_boundary_fails_closed() -> None:
    adapter = SoonGilYoon2026PolicyHtmlParserAdapter()
    for data in (
        _soon_gil_article(contact_heading="Bộ phận hỗ trợ không xác minh"),
        _html(
            "<div class='bodytext'>"
            "<strong>Thắc mắc liên hệ</strong>"
            "<strong>Số lượng:</strong>7 suất"
            "<strong>Điều kiện:</strong>Vi điện tử"
            "<strong>Hạn đăng ký 03/11/2026</strong>"
            "</div>"
        ),
    ):
        result = adapter.extract(data, capture_ref="sha256:synthetic")
        assert result.blocks == []
        assert [finding.code for finding in result.findings] == [
            "HUST_CONTACT_BOUNDARY_UNVERIFIED"
        ]
