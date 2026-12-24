"""PDA-02/05 product mapping v2 and premise checks (sarag.app.product_scope) on a small synthetic
served index with invented programmes. Product QA only; no research data, no Gold/QREL questions,
and no real programme names: the checks read catalogue metadata, not names known to the code."""

from __future__ import annotations

from sarag.app.product_scope import (
    ProductSources,
    countries,
    inherited_programme,
    resolve,
    terms,
)

TEXT = {
    # one notice indexed under a registry ID, listed in the catalogue as X-KES
    "KES-1": "Kestrel Institute KESX exchange Nhật Bản quyền lợi 2027",
    "KES-0": "Kestrel Institute KESX exchange Nhật Bản 2026 điều kiện",
    "WRN-1": "Wren University WRNM master scholarship Đài Loan",
    "LRK-1": "Lark College LRKR research internship Canada",
    "GEN-1": "Đại học Bách khoa Hà Nội university thông báo",
    "GEN-2": "Đại học Bách khoa Hà Nội university học bổng",
    "GEN-3": "Đại học Bách khoa Hà Nội university trao đổi",
    "GEN-4": "Đại học Bách khoa Hà Nội university hồ sơ",
    "GEN-5": "Đại học Bách khoa Hà Nội university lịch",
    "GEN-6": "Đại học Bách khoa Hà Nội university quy định",
}
DOC_TERMS = {d: terms(t) for d, t in TEXT.items()}
INDEX = "ix-premise"
META = {
    "format": "sl-product-source-metadata",
    "version": "2",
    "mapping_version": "sl-product-mapping-v2",
    "index_id": INDEX,
    "programmes": {
        "X-KES": {
            "name": "Kestrel KESX — trao đổi",
            "country": "Nhật Bản",
            "level": "Đại học năm 3–4",
            "type": "exchange",
            "cycles": {"X-KES-26": {"label": "2026"}, "X-KES-27": {"label": "2027"}},
        },
        "X-WRN": {
            "name": "Wren WRNM — thạc sĩ",
            "country": "Đài Loan",
            "level": "Thạc sĩ",
            "type": "degree",
            "cycles": {"X-WRN-27": {"label": "Xuân 2027"}},
        },
        "X-LRK": {
            "name": "Lark LRKR — nghiên cứu",
            "country": "Canada",
            "level": "Chưa xác minh cấp đào tạo",
            "type": "research",
            "cycles": {},
        },
    },
    "sources": {
        "KES-1": {
            "programmes": ["R-KES-REG", "X-KES"],
            "explore_programmes": ["X-KES"],
            "cycles": ["X-KES-27"],
        },
        "KES-0": {"programmes": ["X-KES"], "explore_programmes": ["X-KES"], "cycles": []},
        "WRN-1": {"programmes": ["X-WRN"], "explore_programmes": ["X-WRN"], "cycles": []},
        "LRK-1": {"programmes": ["R-LRK"], "explore_programmes": [], "cycles": []},
        "GEN-1": {"programmes": ["G1"]},
        "GEN-2": {"programmes": ["G2"]},
        "GEN-3": {"programmes": ["G3"]},
        "GEN-4": {"programmes": ["G4"]},
        "GEN-5": {"programmes": ["G5"]},
        "GEN-6": {"programmes": ["G6"]},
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


def kinds(d) -> list[str]:
    return [p["kind"] for p in d.premise]


# --- mapping v2 -------------------------------------------------------------------------------


def test_v2_maps_registry_and_catalogue_ids_to_one_programme() -> None:
    assert SOURCES.subject_programmes_of("KES-1") == ("X-KES",)
    assert SOURCES.programme_docs("X-KES", TEXT) == {"KES-1", "KES-0"}
    assert SOURCES.programme_docs("R-KES-REG", TEXT) == {"KES-1"}
    # unmapped to the catalogue: its registry identity stands
    assert SOURCES.subject_programmes_of("LRK-1") == ("R-LRK",)


def test_v2_cycle_bound_and_shared_sources() -> None:
    d = decide("Quyền lợi là gì?", "X-KES", "X-KES-27")
    assert d.reason is None and d.cycle_filter == "CYCLE" and set(*d.groups) == {"KES-1"}
    # a cycle with no bound source: the programme's sources without a cycle, never another cycle's
    d = decide("Quyền lợi là gì?", "X-KES", "X-KES-26")
    assert d.cycle_filter == "PROGRAMME_FALLBACK" and set(*d.groups) == {"KES-0"}


def test_follow_up_inherits_one_programme_despite_two_ids() -> None:
    hist = [{"role": "assistant", "index": "ref", "sources": ["KES-1", "KES-0"]}]
    assert inherited_programme(hist, "ref", SOURCES) == "X-KES"


def test_v1_metadata_still_loads() -> None:
    v1 = {
        "format": "sl-product-source-metadata",
        "version": "1",
        "index_id": INDEX,
        "sources": {"A": {"programmes": ["P-1"], "cycle": "C-1"}},
    }
    s = ProductSources.from_json(v1, INDEX)
    assert s.cycles_of("A") == ("C-1",) and s.programmes == {}


# --- premise: country ---------------------------------------------------------------------------


def test_named_programme_in_another_country_is_a_conflict() -> None:
    d = decide("Chương trình KESX ở Hàn Quốc có học bổng không?")
    assert d.reason == "PREMISE_CONFLICT" and d.groups is None
    p = d.premise[0]
    assert p["kind"] == "COUNTRY" and p["verified"] == "Nhật Bản" and p["asked"] == ["Hàn Quốc"]
    assert p["programme_id"] == "X-KES" and d.public()["premise"][0]["kind"] == "COUNTRY"


def test_chosen_programme_in_another_country_is_a_conflict() -> None:
    d = decide("Học bổng ở Hàn Quốc có ký túc xá không?", "X-WRN")
    assert d.reason == "PREMISE_CONFLICT" and d.premise[0]["verified"] == "Đài Loan"


def test_correct_or_absent_country_is_no_conflict() -> None:
    assert decide("KESX ở Nhật có ký túc xá không?").reason is None
    assert decide("Chương trình KESX có học bổng không?").reason is None


def test_comparison_across_countries_is_not_a_conflict() -> None:
    d = decide("So sánh KESX với một chương trình ở Đài Loan")
    assert d.reason is None and "COUNTRY" not in kinds(d)


def test_names_of_several_programmes_identify_none() -> None:
    # each country names a different programme: no single subject, so no premise is checked
    d = decide("Học bổng thạc sĩ ở Đài Loan hay Nhật Bản tốt hơn?")
    assert d.reason is None


def test_country_absent_from_the_catalogue_is_a_note() -> None:
    d = decide("Có học bổng nào ở Ấn Độ không?")
    assert d.reason is None and kinds(d) == ["COUNTRY_NOT_IN_CATALOGUE"]
    assert d.premise[0]["asked"] == ["Ấn Độ"]


def test_common_words_are_not_countries() -> None:
    assert countries("Pháp luật về thị thực thế nào?") == ()
    assert countries("Ý kiến của trường ra sao?") == ()
    assert countries("Du học Pháp cần gì?") == ("Pháp",)


# --- premise: programme type, cycle, audience ---------------------------------------------------


def test_degree_premise_for_an_exchange_programme_is_a_conflict() -> None:
    d = decide("KESX cấp bằng thạc sĩ phải không?")
    assert d.reason == "PREMISE_CONFLICT" and kinds(d)[0] == "PROGRAMME_TYPE"
    assert d.premise[0]["verified"] == "exchange" and d.premise[0]["asked"] == "degree"


def test_exchange_premise_for_a_degree_programme_is_a_conflict() -> None:
    d = decide("Chương trình trao đổi này kéo dài mấy tháng?", "X-WRN")
    assert d.reason == "PREMISE_CONFLICT" and kinds(d) == ["PROGRAMME_TYPE"]


def test_cycle_of_another_programme_is_a_conflict() -> None:
    d = decide("Điều kiện là gì?", "X-KES", "X-WRN-27")
    assert d.reason == "PREMISE_CONFLICT" and kinds(d) == ["CYCLE_NOT_IN_PROGRAMME"]


def test_year_without_a_catalogue_cycle_is_a_note_not_a_refusal() -> None:
    d = decide("KESX năm 2024 có học bổng không?")
    assert d.reason is None and kinds(d) == ["CYCLE_YEAR"]
    assert d.premise[0]["verified"] == ["2026", "2027"]
    assert decide("KESX năm 2027 có học bổng không?").premise == ()


def test_year_against_the_chosen_cycle_is_a_note() -> None:
    d = decide("Kỳ 2026 có gì khác?", "X-KES", "X-KES-27")
    assert d.reason is None and kinds(d) == ["CYCLE_YEAR"] and d.premise[0]["verified"] == ["2027"]


def test_audience_outside_the_verified_level_is_a_note() -> None:
    d = decide("Nghiên cứu sinh tiến sĩ có tham gia được không?", "X-KES")
    assert d.reason is None and kinds(d) == ["AUDIENCE"]
    assert decide("Sinh viên năm 3 có tham gia được không?", "X-KES").premise == ()
    # unverified level: nothing is asserted
    assert decide("Thạc sĩ có tham gia được không?", "X-LRK").premise == ()


def test_no_metadata_no_premise_check() -> None:
    d = resolve(
        "Chương trình KESX ở Nhật Bản?",
        programme_id=None,
        cycle_id=None,
        inherited=None,
        doc_terms=DOC_TERMS,
        sources=None,
    )
    assert d.reason is None and d.premise == ()


# --- premise: names in several programmes, registry-only documents -----------------------------


def test_country_attached_to_each_named_programme_is_checked_in_comparisons() -> None:
    d = decide("So sánh KESX ở Nhật Bản và WRNM ở Hàn Quốc")
    assert d.reason == "PREMISE_CONFLICT" and d.premise[0]["programme_id"] == "X-WRN"
    assert d.premise[0]["verified"] == "Đài Loan"
    assert decide("So sánh KESX ở Nhật Bản và WRNM ở Đài Loan").reason is None


def test_shared_country_phrase_after_two_names_binds_to_the_last() -> None:
    d = decide("KESX và WRNM đều ở Nhật Bản đúng không?")
    assert d.reason == "PREMISE_CONFLICT" and [p["programme_id"] for p in d.premise] == ["X-WRN"]


def test_a_country_not_attached_to_a_name_is_not_bound() -> None:
    # "ở Đài Loan" follows "chương trình", not the name KESX: no per-name conflict
    assert decide("So sánh KESX với một chương trình ở Đài Loan").reason != "PREMISE_CONFLICT"


def test_registry_only_documents_do_not_hide_the_catalogue_programme() -> None:
    extra = {f"GEN-X{i}": "Đại học Bách khoa Hà Nội university tin tức" for i in range(6)}
    text = dict(TEXT, **extra, **{"REG-9": "Kestrel KESX danh sách đối tác Nhật Bản"})
    meta = {
        **META,
        "sources": {**META["sources"], "REG-9": {"programmes": ["R-PROV-9"], "cycles": []}},
    }
    s = ProductSources.from_json(meta, INDEX)
    d = resolve(
        "KESX ở Hàn Quốc có học bổng không?",
        programme_id=None,
        cycle_id=None,
        inherited=None,
        doc_terms={k: terms(v) for k, v in text.items()},
        sources=s,
    )
    assert d.reason == "PREMISE_CONFLICT" and d.premise[0]["programme_id"] == "X-KES"


# --- D2-05: several premises in one question ------------------------------------------------


def test_several_false_premises_are_all_reported_with_the_conflict() -> None:
    # named programme (bound-country path): wrong country AND a master's audience
    d = decide("Học bổng thạc sĩ KESX ở Hàn Quốc kéo dài hai năm phải không?")
    assert d.reason == "PREMISE_CONFLICT" and kinds(d) == ["COUNTRY", "AUDIENCE"]
    # chosen programme (check_premise path): wrong country, degree type and audience
    d = decide("Chương trình thạc sĩ lấy bằng ở Hàn Quốc cần gì?", "X-KES")
    assert d.reason == "PREMISE_CONFLICT"
    assert kinds(d) == ["COUNTRY", "PROGRAMME_TYPE", "AUDIENCE"]
    assert [p["kind"] for p in d.public()["premise"]] == kinds(d)


def test_an_institution_with_two_programmes_in_one_country_keeps_its_country_check() -> None:
    """Corpus refresh 24/12/2026: a second programme of the same institution must not switch off the
    "X ở Y" check; two programmes in different countries fix no country."""

    def with_second(country: str):
        meta = {
            **META,
            "programmes": {
                **META["programmes"],
                "X-WRN2": {
                    "name": "Wren WRNP — tiến sĩ",
                    "country": country,
                    "level": "Tiến sĩ",
                    "type": "degree",
                    "cycles": {},
                },
            },
            "sources": {
                **META["sources"],
                "WRN-2": {"programmes": ["X-WRN2"], "explore_programmes": ["X-WRN2"], "cycles": []},
            },
        }
        return resolve(
            "So sánh KESX ở Nhật Bản và Wren ở Hàn Quốc",
            programme_id=None,
            cycle_id=None,
            inherited=None,
            doc_terms={**DOC_TERMS, "WRN-2": terms("Wren University WRNP doctoral scholarship")},
            sources=ProductSources.from_json(meta, INDEX),
        )

    same = with_second("Đài Loan")
    assert same.reason == "PREMISE_CONFLICT" and kinds(same) == ["COUNTRY"]
    assert with_second("Canada").reason != "PREMISE_CONFLICT"


def test_an_institution_with_two_programmes_is_still_another_programme() -> None:
    """Corpus refresh 24/12/2026: asked under a chosen programme, the name of an institution with
    two catalogue programmes is a scope conflict, and a comparison takes both sides. A word shared
    by the notices of two programmes, but not in their names, identifies nothing."""
    second = {
        "name": "Wren WRNP — tiến sĩ",
        "country": "Đài Loan",
        "level": "Tiến sĩ",
        "type": "degree",
        "cycles": {},
    }
    meta = {
        **META,
        "programmes": {**META["programmes"], "X-WRN2": second},
        "sources": {
            **META["sources"],
            "WRN-2": {"programmes": ["X-WRN2"], "explore_programmes": ["X-WRN2"], "cycles": []},
        },
    }
    docs = {
        **DOC_TERMS,
        "WRN-1": terms("Wren University WRNM master scholarship Đài Loan TOEFL"),
        "WRN-2": terms("Wren University WRNP doctoral scholarship TOEFL"),
    }

    def ask(q: str):
        return resolve(
            q,
            programme_id="X-KES",
            cycle_id=None,
            inherited=None,
            doc_terms=docs,
            sources=ProductSources.from_json(meta, INDEX),
        )

    assert ask("Wren yêu cầu gì?").reason == "SCOPE_CONFLICT"
    both = ask("So sánh quyền lợi với Wren")
    assert both.reason is None and both.eligible is not None
    assert {"WRN-1", "WRN-2", "KES-1"} <= both.eligible
    assert ask("TOEFL yêu cầu gì?").reason == "ENTITY_NOT_IN_SCOPE"


def test_a_full_name_repeated_by_an_overview_notice_still_identifies_its_programme() -> None:
    """Corpus refresh 24/12/2026: an overview of the same family repeats the full name of one
    programme ("Fulbright VSR"). The comparison must keep both sides."""
    second = {
        "name": "Wren — tổng quan học bổng",
        "country": "Đài Loan",
        "level": "Thạc sĩ, tiến sĩ",
        "type": None,
        "cycles": {},
    }
    first = {**META["programmes"]["X-WRN"], "name": "Wren WRNM — học bổng thạc sĩ"}
    meta = {
        **META,
        "programmes": {**META["programmes"], "X-WRN": first, "X-WRN2": second},
        "sources": {
            **META["sources"],
            "WRN-2": {"programmes": ["X-WRN2"], "explore_programmes": ["X-WRN2"], "cycles": []},
        },
    }
    text = "Wren WRNM master scholarship Đài Loan"
    docs = {**DOC_TERMS, "WRN-1": terms(text), "WRN-2": terms(text + " overview")}

    def ask(q: str):
        return resolve(
            q,
            programme_id="X-KES",
            cycle_id=None,
            inherited=None,
            doc_terms=docs,
            sources=ProductSources.from_json(meta, INDEX),
        )

    both = ask("So sánh quyền lợi với Wren WRNM")
    assert both.reason is None and both.eligible is not None
    assert {"WRN-1", "WRN-2", "KES-1"} <= both.eligible
    assert ask("Wren WRNM yêu cầu gì?").reason == "SCOPE_CONFLICT"
    assert ask("WRNM yêu cầu gì?").reason == "SCOPE_CONFLICT"
    second["country"] = "Canada"  # no common country: the shared word identifies nothing
    assert ask("WRNM yêu cầu gì?").reason == "ENTITY_NOT_IN_SCOPE"
