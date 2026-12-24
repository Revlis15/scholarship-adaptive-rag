"""PFR-01/02/03 product scope (sarag.app.product_scope): functional cases on a small synthetic
served index. Product QA only; no research data, no Gold/QREL questions."""

from __future__ import annotations

import pytest

from sarag.app.pg_rag import PgRag, _Scoped
from sarag.app.product_scope import (
    ProductSources,
    entities,
    fold,
    inherited_programme,
    interleave,
    resolve,
    terms,
)
from sarag.jobs.cli import load_pipeline

# Served documents: two Osaka (two cycles), Porto, Trento, NCKU, plus generic HUST notices so that
# words such as "Hà Nội" or "university" are in more than a quarter of the documents.
TEXT = {
    "OSA-26": "Osaka University OUICP-S 2026 điều kiện GPA Nhật Bản",
    "OSA-27": "Osaka University OUICP-S 2027 quyền lợi Nhật Bản",
    "POR-1": "University of Porto ký túc xá 300 EUR Bồ Đào Nha IELTS",
    "TRE-1": "University of Trento Erasmus học bổng Italy IELTS",
    "NCKU-1": "National Cheng Kung University NCKU Đài Loan TOEFL",
    "GEN-1": "Đại học Bách khoa Hà Nội university thông báo",
    "GEN-2": "Đại học Bách khoa Hà Nội university học bổng",
    "GEN-3": "Đại học Bách khoa Hà Nội university trao đổi",
}
DOC_TERMS = {d: terms(t) for d, t in TEXT.items()}
INDEX = "ix-product"
META = {
    "format": "sl-product-source-metadata",
    "version": "1",
    "index_id": INDEX,
    "sources": {
        "OSA-26": {"programmes": ["P-OSAKA"], "cycle": "C-OSA-26"},
        "OSA-27": {
            "programmes": ["P-OSAKA"],
            "cycle": "C-OSA-27",
            "url": "https://example.edu/osaka-2027",
            "url_kind": "DIRECT",
            "verification": "VERIFIED_SOURCE_WITH_VERSION_LIMITATION",
            "published": "2026-10-20",
        },
        "POR-1": {"programmes": ["P-PORTO"]},
        "TRE-1": {"programmes": ["P-TRENTO"]},
        "NCKU-1": {"programmes": ["P-NCKU"]},
        "GEN-1": {"programmes": ["P-GEN1"]},
        "GEN-2": {"programmes": ["P-GEN2"]},
        "GEN-3": {"programmes": ["P-GEN3"]},
    },
}
SOURCES = ProductSources.from_json(META, INDEX)


def decide(q: str, programme: str | None = None, cycle: str | None = None, inherited=None):
    return resolve(
        q,
        programme_id=programme,
        cycle_id=cycle,
        inherited=inherited,
        doc_terms=DOC_TERMS,
        sources=SOURCES,
    )


def eligible(d) -> set[str]:
    return set().union(*d.groups) if d.groups else set()


def test_fold_removes_vietnamese_diacritics() -> None:
    assert fold("Đại học Bách khoa") == "dai hoc bach khoa"


def test_general_question_searches_every_served_document() -> None:
    d = decide("Có những học bổng trao đổi nào?")
    assert d.reason is None and d.groups is None and d.applied == "NONE"


def test_programme_scope_limits_evidence_to_its_documents() -> None:
    d = decide("Điều kiện tham gia là gì?", "P-OSAKA")
    assert d.applied == "PROGRAMME" and eligible(d) == {"OSA-26", "OSA-27"}


def test_cycle_scope_uses_only_documents_bound_to_that_cycle() -> None:
    d = decide("Quyền lợi là gì?", "P-OSAKA", "C-OSA-27")
    assert d.cycle_filter == "CYCLE" and eligible(d) == {"OSA-27"}


def test_cycle_without_bound_documents_never_uses_another_cycle() -> None:
    meta = {**META, "sources": {**META["sources"], "OSA-X": {"programmes": ["P-OSAKA"]}}}
    terms_x = {**DOC_TERMS, "OSA-X": terms("Osaka chung")}
    d = resolve(
        "Quyền lợi?",
        programme_id="P-OSAKA",
        cycle_id="C-OSA-28",
        inherited=None,
        doc_terms=terms_x,
        sources=ProductSources.from_json(meta, INDEX),
    )
    # Unbound programme documents only (stated as a fallback), never the 2026/2027 documents.
    assert d.cycle_filter == "PROGRAMME_FALLBACK" and eligible(d) == {"OSA-X"}


def test_cycle_with_nothing_left_abstains() -> None:
    d = decide("Quyền lợi?", "P-OSAKA", "C-OSA-99")
    assert d.reason == "SCOPE_NO_SOURCES"


def test_programme_without_chat_documents_abstains() -> None:
    assert decide("Điều kiện?", "P-NOT-INDEXED").reason == "SCOPE_NO_SOURCES"


def test_unknown_name_abstains_before_retrieval() -> None:
    d = decide("Học bổng của Harvard yêu cầu gì?")
    assert d.reason == "ENTITY_NOT_FOUND" and d.not_found == ("harvard",)


@pytest.mark.parametrize(
    "q",
    [
        "Hello, chương trình nào có học bổng?",  # an English opener is not a name
        "Hạn nộp là khi nào?",  # a Vietnamese sentence-initial word is not a name
        "Chương trình ở Hà Nội có gì?",  # a generic name (most documents) restricts nothing
    ],
)
def test_ordinary_words_are_not_taken_as_names(q: str) -> None:
    d = decide(q)
    assert d.reason is None and d.groups is None


def test_trento_question_never_uses_porto_evidence() -> None:
    """Trento -> Porto regression: the named university restricts eligible evidence."""
    d = decide("Ký túc xá ở Đại học Trento giá bao nhiêu mỗi tháng?")
    assert d.reason is None and eligible(d) == {"TRE-1"}
    assert "POR-1" not in eligible(d)


def test_name_at_sentence_start_is_still_a_name() -> None:
    assert eligible(decide("Trento có học bổng không?")) == {"TRE-1"}


def test_other_programme_under_a_chosen_programme_asks_to_clarify() -> None:
    d = decide("NCKU yêu cầu TOEFL bao nhiêu?", "P-OSAKA")
    assert d.reason == "SCOPE_CONFLICT" and "ncku" in d.entities


def test_comparison_keeps_both_programmes_eligible() -> None:
    d = decide("So sánh với NCKU", "P-OSAKA")
    assert d.reason is None and d.comparison and d.applied == "PROGRAMME+COMPARISON"
    assert eligible(d) == {"OSA-26", "OSA-27", "NCKU-1"}
    both = decide("Osaka và NCKU khác gì?", "P-OSAKA")
    assert eligible(both) == {"OSA-26", "OSA-27", "NCKU-1"}


def test_a_shared_word_does_not_turn_another_university_into_a_comparison() -> None:
    """Deploy gate 24/12/2026 (B02): "GPA" is a word of the chosen programme's document and of
    others, not its name. Asking another university's GPA under it stays a scope conflict."""
    text = {**DOC_TERMS, "TRE-1": terms(TEXT["TRE-1"] + " GPA")}

    def ask(q: str):
        return resolve(
            q,
            programme_id="P-OSAKA",
            cycle_id=None,
            inherited=None,
            doc_terms=text,
            sources=SOURCES,
        )

    assert ask("NCKU yêu cầu GPA bao nhiêu?").reason == "SCOPE_CONFLICT"
    assert ask("GPA tối thiểu là bao nhiêu?").reason is None
    both = ask("So sánh GPA với NCKU")
    assert both.reason is None and "NCKU-1" in eligible(both)
    named = ask("Osaka và NCKU yêu cầu GPA bao nhiêu?")
    assert named.reason is None and "NCKU-1" in eligible(named)


def test_unscoped_comparison_retrieves_each_side() -> None:
    d = decide("So sánh Trento và Porto")
    assert d.groups is not None and len(d.groups) == 2
    assert eligible(d) == {"TRE-1", "POR-1"}


def test_topic_term_missing_from_chosen_programme_abstains() -> None:
    d = decide("Có cần IELTS không?", "P-OSAKA")
    assert d.reason == "ENTITY_NOT_IN_SCOPE"


def test_follow_up_inherits_the_programme_of_the_previous_verified_answer() -> None:
    ref = f"{INDEX}@{'a' * 64}"
    hist = [
        {"role": "user", "content": "Osaka?"},
        {"role": "assistant", "content": "...", "sources": ["OSA-27"], "index": ref},
    ]
    prog = inherited_programme(hist, ref, SOURCES)
    assert prog == "P-OSAKA"
    d = decide("Còn quyền lợi thì sao?", inherited=prog)
    assert d.applied == "INHERITED" and eligible(d) == {"OSA-26", "OSA-27"}
    # A follow-up that names another programme switches to it, it does not inherit.
    assert eligible(decide("Vậy còn NCKU?", inherited=prog)) == {"NCKU-1"}
    # Another index, or an answer that used two programmes: nothing is inherited.
    assert inherited_programme(hist, f"other@{'b' * 64}", SOURCES) is None
    two = [{"role": "assistant", "content": "x", "sources": ["OSA-27", "POR-1"], "index": ref}]
    assert inherited_programme(two, ref, SOURCES) is None


def test_scope_without_metadata_is_reported_not_applied() -> None:
    d = resolve(
        "Điều kiện?",
        programme_id="P-OSAKA",
        cycle_id=None,
        inherited=None,
        doc_terms=DOC_TERMS,
        sources=None,
    )
    assert d.applied == "UNAVAILABLE" and d.groups is None


def test_entities_split_two_names_side_by_side() -> None:
    names = entities("Trento Porto", DOC_TERMS)
    assert {n.text for n in names} == {"trento", "porto"}


def test_interleave_keeps_each_groups_best_hits() -> None:
    a = [("a1", 0.9), ("a2", 0.8), ("a3", 0.7)]
    b = [("b1", 0.5), ("a1", 0.4)]
    assert interleave([a, b], 4) == [("a1", 0.9), ("b1", 0.5), ("a2", 0.8), ("a3", 0.7)]


def test_metadata_for_another_index_is_refused() -> None:
    with pytest.raises(ValueError, match="INDEX_MISMATCH"):
        ProductSources.from_json(META, "another-index")
    with pytest.raises(ValueError, match="FORMAT"):
        ProductSources.from_json({**META, "format": "x"}, INDEX)


def test_public_source_shows_only_verified_https_links() -> None:
    meta = {
        **META,
        "sources": {
            "A": {
                "programmes": ["P1"],
                "url": "http://x.edu/a",
                "url_kind": "DIRECT",
                "verification": "VERIFIED_EXACT_DOCUMENT",
            },
            "B": {
                "programmes": ["P1"],
                "url": "https://x.edu/b",
                "url_kind": "DIRECT",
                "verification": "AMBIGUOUS_MAPPING",
            },
            "C": {
                "programmes": ["P1"],
                "url": "https://x.edu/c",
                "url_kind": "DIRECT",
                "verification": "VERIFIED_EXACT_DOCUMENT",
                "published": "2026-01-02",
            },
            "D": {"programmes": ["bad id"], "cycle": "../x"},
        },
    }
    s = ProductSources.from_json(meta, INDEX)
    assert s.public_source("A")["url"] is None  # not https
    assert s.public_source("B")["url"] is None  # not verified
    c = s.public_source("C")
    assert c == {
        "published": "2026-01-02",
        "url": "https://x.edu/c",
        "url_kind": "DIRECT",
        "host": "x.edu",
        "version_note": False,
    }
    assert s.programmes_of("D") == () and s.cycles_of("D") == ()
    assert s.public_source("unknown") is None
    assert SOURCES.public_source("OSA-27")["version_note"] is True


class _Search:
    def __init__(self) -> None:
        self.calls: list[list[str] | None] = []

    def search_dense(self, vector, k, documents=None):
        self.calls.append(documents)
        return [(f"{d}#0", 1.0) for d in (documents or [])][:k]

    def search_lexical(self, query, k):
        return [("TRE-1#0", 2.0), ("POR-1#0", 1.0)][:k]


def test_scoped_search_passes_each_group_to_the_index() -> None:
    s = _Search()
    scoped = _Scoped(
        s, [frozenset({"TRE-1"}), frozenset({"POR-1"})], {"TRE-1#0": "TRE-1", "POR-1#0": "POR-1"}
    )
    assert scoped.search_dense([0.0], 5) == [("TRE-1#0", 1.0), ("POR-1#0", 1.0)]
    assert s.calls == [["TRE-1"], ["POR-1"]]
    only_trento = _Scoped(s, [frozenset({"TRE-1"})], {"TRE-1#0": "TRE-1", "POR-1#0": "POR-1"})
    assert only_trento.search_lexical("q", 5) == [("TRE-1#0", 2.0)]


def test_history_about_another_programme_is_left_out_under_a_scope() -> None:
    rag = PgRag("unused", INDEX, load_pipeline("smoke-hashing"))
    rag.index_ref = f"{INDEX}@{'a' * 64}"
    hist = [
        {"role": "user", "content": "Porto?"},
        {"role": "assistant", "content": "p", "sources": ["POR-1"], "index": rag.index_ref},
        {"role": "user", "content": "Osaka?"},
        {"role": "assistant", "content": "o", "sources": ["OSA-27"], "index": rag.index_ref},
    ]
    valid = {"POR-1", "OSA-27"}
    turns, deps, left = rag._fit_history(hist, valid, set(), frozenset({"OSA-26", "OSA-27"}))
    assert [t["content"] for t in turns] == ["Osaka?", "o"] and deps == {"OSA-27"} and left == 2
    # No scope: both kept (unchanged F2 behaviour).
    turns, deps, left = rag._fit_history(hist, valid, set(), None)
    assert len(turns) == 4 and left == 0
