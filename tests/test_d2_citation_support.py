"""D2 UAT-2 (19/12/2026): citations show the evidence for the answer's facts.

Owner UAT-2: the Porto answer stated a deadline, but the source panel showed the first 300
characters of the cited chunk (page metadata), and neither answer carried an inline marker (the
model listed its sources only in the ``citations`` array). Texts below are synthetic, shaped like
the product chunks (HTML blocks joined by newlines, a PDF page, a list number glued to a year).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from sarag.app.citation_support import (
    _names,
    best_excerpt,
    bind_markers,
    facts,
    supported_facts,
)
from sarag.app.pg_rag import PgRag
from sarag.pipeline.context import Evidence

HTML_CHUNK = "\n".join(
    [
        "4507026967232513",
        "Trao đổi sinh viên tại Đại học Porto [MOBILE99]",
        "1769158800000",
        "1771606500000",
        "Ngày bắt đầu đăng ký",
        "01/09/2026",
        "Ngày kết thúc đăng ký",
        "31/07/2027",
        "3. Thời gian thực hiện trao đổi: trong năm học 2026-2027.",
        "5. Hồ sơ đăng ký bao gồm bảng điểm.6. Thông tin khác: ít nhất 20 tín chỉ."
        "7. Hạn nộp hồ sơ: Ngày 20/2/20268. [REDACTED_LABELLED_PERSON_DATA]",
    ]
)
PDF_CHUNK = (
    "Important | Documents should be presented in English.\n\n11\n\n## Trang 12\n\n"
    "III- Deadlines for Application Submission\n\n"
    "1st Call:  11/03/2026 – 10/04/2026 (Students + Staff)\n\n"
    "2nd Call:  01/10/2026 – 31/10/2026 (Students)\n\n"
    "In the case of students, the beginning of the mobilities will be February 2027."
)


def test_facts_are_dates_and_amounts_never_machine_numbers_or_years() -> None:
    assert facts("Hạn nộp ngày 20/2/2026, trợ cấp 850 EUR, vé 1.735 EUR, năm 2026.") == {
        "2026-02-20",
        "850",
        "1735",
    }
    assert facts("1771606500000 4507026967232513") == set()
    assert facts("từ 11/03 đến 10/04/2026") == {"2026-03-11", "2026-04-10"}
    assert facts("ngày 30 tháng 10 năm 2026") == {"2026-10-30"}
    assert facts("Hạn 31/02/2026") == set()  # impossible date
    # a list number glued to the year by sanitising ("20/2/2026" + "8.") is still the date
    assert facts("Hạn nộp hồ sơ: Ngày 20/2/20268. Liên hệ") == {"2026-02-20"}


def test_excerpt_is_the_supporting_sentence_not_the_chunk_head() -> None:
    answer = "Hạn nộp hồ sơ là ngày 20/2/2026."
    assert not supported_facts(HTML_CHUNK[:300], answer)  # the old excerpt proved nothing
    ex = best_excerpt(HTML_CHUNK, answer)
    assert "Hạn nộp hồ sơ: Ngày 20/2/2026" in ex
    assert ex.startswith("…")  # text before it was left out, and says so
    assert "1771606500000" not in ex and len(ex) <= 361
    assert ex.replace("…", "") in HTML_CHUNK  # verbatim: nothing added
    assert supported_facts(HTML_CHUNK, answer) == ["2026-02-20"]
    window = best_excerpt(PDF_CHUNK, "Mở từ 11/03/2026 đến 10/04/2026.")
    assert "1st Call:  11/03/2026 – 10/04/2026" in window
    # page furniture (a page number, a "## Trang" heading) is not pulled in around the fact
    assert "## Trang" not in window and "\n11\n" not in window


def test_excerpt_without_facts_falls_back_to_readable_words() -> None:
    ex = best_excerpt(HTML_CHUNK, "Hồ sơ gồm bảng điểm.")
    assert "bảng điểm" in ex
    assert best_excerpt("", "x") == ""


def test_markers_only_where_the_cited_text_states_the_sentence_facts() -> None:
    cited = [("E1", HTML_CHUNK), ("E4", PDF_CHUNK)]
    text, bound = bind_markers("Hạn nộp hồ sơ cho Đại học Porto là ngày 20/2/2026.", cited)
    assert text == "Hạn nộp hồ sơ cho Đại học Porto là ngày 20/2/2026 [E1]." and bound == {"E1": 1}
    text, bound = bind_markers("Nhận hồ sơ từ ngày 11/03/2026 đến ngày 10/04/2026.", cited)
    assert text.endswith("10/04/2026 [E4].") and bound == {"E4": 1}
    # a date no cited text states, or a sentence without a checkable fact: no marker
    for unbound in ("Hạn nộp là 15/03/2026.", "Chương trình dành cho sinh viên."):
        assert bind_markers(unbound, cited) == (unbound, {})
    # a fact only partly covered by one source is not bound to it
    assert bind_markers("Hạn 20/2/2026 và 10/04/2026.", cited)[1] == {}
    # the model's own markers are kept as they are
    own = "Hạn nộp 20/2/2026 [E4]."
    assert bind_markers(own, cited) == (own, {})


def _rag() -> Any:
    return SimpleNamespace(build_id="b1", _sources=None, _doc_terms={})


def _ev(label: str, text: str) -> Evidence:
    loc = {"kind": "pdf", "page": 12}
    return Evidence(label, f"c-{label}", f"DOC-{label}", text, [loc], False)


def test_api_result_carries_bound_markers_supporting_excerpts_and_support() -> None:
    import uuid

    cited = [_ev("E1", HTML_CHUNK), _ev("E2", PDF_CHUNK)]
    diagnostics: dict[str, Any] = {}
    out = PgRag._result(
        _rag(), uuid.uuid4(), "Hạn nộp là ngày 20/2/2026.", cited, "x", {}, diagnostics
    )
    assert out["action"] == "ANSWER"
    assert out["answer"] == "Hạn nộp là ngày 20/2/2026 [E1]."
    one, two = out["citations"]
    assert "Ngày 20/2/2026" in one["excerpt"]
    assert one["support"] == {"facts": ["2026-02-20"], "bound_by_server": True}
    assert two["support"] == {"facts": [], "bound_by_server": False}
    assert diagnostics["citations_bound_by_server"] == 1
    # an answer the model marked itself is unchanged and nothing is flagged as bound
    marked = PgRag._result(_rag(), uuid.uuid4(), "Hạn 20/2/2026 [E2].", cited, "x", {}, {})
    assert marked["answer"] == "Hạn 20/2/2026 [E2]."
    assert [c["support"]["bound_by_server"] for c in marked["citations"]] == [False, False]


# Final UAT (A1): a matching date or number is not a matching claim. Negative controls.
def _unbound(sentence: str, chunk: str) -> None:
    assert bind_markers(sentence, [("E1", chunk)]) == (sentence, {}), sentence


def _bound(sentence: str, chunk: str) -> None:
    assert bind_markers(sentence, [("E1", chunk)])[1] == {"E1": 1}, sentence


def test_same_date_other_kind_of_milestone_is_not_bound() -> None:
    # the page lists 01/09/2026 under "Ngày bắt đầu đăng ký": an opening, not a deadline
    _unbound("Hạn nộp hồ sơ là ngày 01/09/2026.", HTML_CHUNK)
    _bound("Ngày bắt đầu đăng ký là 01/09/2026.", HTML_CHUNK)
    programme = "Thời gian thực hiện trao đổi: 01/09/2026 – 31/01/2027. Hạn nộp hồ sơ: 15/05/2026."
    _unbound("Hạn nộp hồ sơ là ngày 01/09/2026.", programme)
    _unbound("Hạn nộp hồ sơ là ngày 31/01/2027.", programme)
    _bound("Hạn nộp hồ sơ là ngày 15/05/2026.", programme)
    # an opening date of a window is not its deadline, and the reverse
    _unbound("Hạn nộp hồ sơ là ngày 11/03/2026.", PDF_CHUNK)
    _unbound("Bắt đầu nhận hồ sơ từ ngày 10/04/2026.", PDF_CHUNK)
    # a publication date is never a deadline
    _unbound("Hạn nộp hồ sơ là 05/01/2026.", "Thông báo ban hành ngày 05/01/2026 về chương trình.")


def test_same_number_with_another_meaning_is_not_bound() -> None:
    chunk = "Sinh hoạt phí: 850 EUR/tháng. Phí đi lại: 1.200 EUR một lượt."
    _bound("Sinh hoạt phí là 850 EUR mỗi tháng.", chunk)
    _unbound("Phí đi lại là 850 EUR.", chunk)
    _unbound("Sinh hoạt phí là 1.200 EUR mỗi tháng.", chunk)


def test_other_programme_or_call_is_not_bound() -> None:
    # the Porto page does not support a Minho claim with the same date
    _unbound("Hạn nộp hồ sơ cho University of Minho là ngày 20/2/2026.", HTML_CHUNK)
    _bound("Hạn nộp hồ sơ cho University of Porto là ngày 20/2/2026.", HTML_CHUNK)
    # the dates of the 1st call do not support a 2nd-call claim, and the reverse
    _bound("Đợt 1 (1st Call) nhận hồ sơ từ ngày 11/03/2026 đến ngày 10/04/2026.", PDF_CHUNK)
    _unbound("Đợt 2 (2nd Call) nhận hồ sơ từ ngày 11/03/2026 đến ngày 10/04/2026.", PDF_CHUNK)
    _bound("Đợt 2 nhận hồ sơ từ ngày 01/10/2026 đến ngày 31/10/2026.", PDF_CHUNK)
    # a call named in the claim but not stated near the date in the source: not bound
    _unbound(
        "Đợt 3 nhận hồ sơ từ ngày 15/05/2026 đến ngày 20/05/2026.",
        "Nhận hồ sơ từ ngày 15/05/2026 đến ngày 20/05/2026.",
    )


def test_claims_without_dates_or_numbers_are_never_auto_bound() -> None:
    for claim in (
        "Chương trình dành cho sinh viên năm 3.",
        "Ứng viên cần nộp bảng điểm và thư giới thiệu.",
        "Đại học Porto nằm ở Bồ Đào Nha.",
    ):
        _unbound(claim, HTML_CHUNK + "\n" + claim)  # even when the source repeats it verbatim
    # in a mixed answer only the checkable, supported sentence is marked
    text, bound = bind_markers(
        "Hạn nộp hồ sơ là ngày 20/2/2026. Hồ sơ gồm bảng điểm.", [("E1", HTML_CHUNK)]
    )
    assert text == "Hạn nộp hồ sơ là ngày 20/2/2026 [E1]. Hồ sơ gồm bảng điểm." and bound == {
        "E1": 1
    }


def test_names_may_come_from_elsewhere_in_the_cited_document_only() -> None:
    # the deadline table of a guide does not repeat the university's name; the guide does
    table = "III- Deadlines for Application Submission\n\n1st Call:  11/03/2026 – 10/04/2026"
    claim = (
        "Thời gian nhận hồ sơ (1st Call) cho University of Minho"
        " là từ ngày 11/03/2026 đến ngày 10/04/2026."
    )
    assert bind_markers(claim, [("E1", table)])[1] == {}
    assert bind_markers(claim, [("E1", table)], {"E1": frozenset({"uminho", "minho", "braga"})})[
        1
    ] == {"E1": 1}
    # another university's document does not lend its name
    assert bind_markers(claim, [("E1", table)], {"E1": frozenset({"porto", "lisboa"})})[1] == {}
    # "University", "Call", "Guide" are not names: only Minho is
    assert _names(claim) == {"minho"}
    assert _names("Hạn nộp cho University theo Application Guide (2nd Call).") == set()
