"""Regression from the independent corrective review (IR-01..IR-11). Synthetic only.

Outbound oracles compare against literal strings chosen here, never against the pattern or the
classifier under test. Each group has controls that keep the fix from going too far.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import sys
import types
import zipfile
from pathlib import Path
from typing import Any

import pytest

import test_corrective_pass as tc
from sarag.adapters.llm import OpenAICompatibleLLM
from sarag.adapters.parsers.pdf import _unverified_tables
from sarag.adapters.parsers.table_detection_v2 import detect_shadow
from sarag.app.bootstrap import wire_baseline_retrieval
from sarag.app.corpus import (
    CANDIDATE_POLICY,
    CHUNK_CONFIG,
    CORPUS_INPUT_POLICY,
    build_corpus_index,
    corpus_build_config,
    load_corpus,
)
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.answer.llm import LLMProviderError
from sarag.domain.answer.models import LLMRequest
from sarag.domain.answer.prompt import RESPONSE_SCHEMA, SYSTEM_PROMPT
from sarag.domain.index.builds import BuildRequest, VersionedModelSpec, input_policy_pin
from sarag.domain.index.chunking import StructureAwareChunker, plan_units
from sarag.domain.index.models import BuildMode
from sarag.domain.knowledge import contacts
from sarag.domain.knowledge.contacts import (
    ContactClass,
    ContactMaskingPolicy,
    classify_email,
    mask_for_embedding,
    mask_person_contacts,
    trusted_policy_pin,
)
from sarag.domain.knowledge.footnotes import NoteLinkStatus, cell_markers, table_site
from sarag.domain.knowledge.models import BlockKind, CanonicalBlock, CanonicalDocument
from sarag.domain.knowledge.parsing import link_notes
from sarag.domain.knowledge.quality import _note_findings, note_index
from test_codex_adversarial import CONTACT_PAGE, _one_source_dataset, _signed_authority, _Spy

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
REGRESSION = Path(__file__).with_name("test_local_corpus_regression.py")

# --- IR-06: a fixture that is here but damaged is an error, not a pass ------------------------


def _lab(tmp_path: Path, terms: Any | None) -> Path:
    """A folder laid out like the repository, with a fake Gold package and the given terms."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / REGRESSION.name).write_bytes(REGRESSION.read_bytes())
    gold = tmp_path / "dataset" / "gold_rc1"
    gold.mkdir(parents=True)
    with zipfile.ZipFile(gold / "HUST_V21_Gold_RC1_AIdelegated.zip", "w") as package:
        package.writestr("synthetic.txt", "synthetic")
    review = tmp_path / "dataset" / "review"
    review.mkdir()
    if terms is not None:
        text = terms if isinstance(terms, str) else json.dumps(terms)
        (review / "regression_terms.json").write_text(text, "utf-8")
    return tmp_path


def _load(lab: Path) -> types.ModuleType:
    name = f"regression_lab_{abs(hash(lab))}"
    spec = importlib.util.spec_from_file_location(name, lab / "tests" / REGRESSION.name)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _terms() -> dict[str, str]:
    return {f"t{i:02d}": f"synthetic term {i}" for i in range(1, 60)}


@pytest.mark.parametrize("key", sorted(_terms()))
def test_ir06_each_missing_key_is_named(tmp_path: Path, key: str) -> None:
    terms = _terms()
    del terms[key]
    with pytest.raises(Exception, match=key) as caught:
        _load(_lab(tmp_path, terms))
    assert type(caught.value).__name__ == "FixtureError"


@pytest.mark.parametrize(
    ("terms", "says"),
    [
        (None, "is missing"),
        ("{bad", "not valid JSON"),
        ("[]", "must be an object"),
        ({**_terms(), "t60": "extra"}, "t60"),
        ({**_terms(), "t01": ""}, "t01"),
        ({**_terms(), "t02": 5}, "t02"),
    ],
)
def test_ir06_a_damaged_file_is_an_error(tmp_path: Path, terms: Any, says: str) -> None:
    with pytest.raises(Exception, match=says) as caught:
        _load(_lab(tmp_path, terms))
    assert type(caught.value).__name__ == "FixtureError"


def test_ir06_gold_missing_while_the_dataset_is_here_is_an_error(tmp_path: Path) -> None:
    lab = _lab(tmp_path, _terms())
    (lab / "dataset" / "gold_rc1" / "HUST_V21_Gold_RC1_AIdelegated.zip").unlink()
    with pytest.raises(Exception, match=r"Gold|is missing"):
        _load(lab)


def test_ir06_a_real_absence_of_the_dataset_still_skips(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / REGRESSION.name).write_bytes(REGRESSION.read_bytes())
    module = _load(tmp_path)
    assert module.pytestmark.args[0] is True
    assert module._T("t59") != "t59", "the key itself is never a value"


def test_ir06_a_key_outside_the_schema_never_returns_itself(tmp_path: Path) -> None:
    module = _load(_lab(tmp_path, _terms()))
    with pytest.raises(module.FixtureError):
        module._T("t99")


def test_ir06_healthy_terms_catch_the_known_bad_header(tmp_path: Path) -> None:
    terms = _terms()
    module = _load(_lab(tmp_path, terms))
    block = types.SimpleNamespace(
        kind=BlockKind.TABLE, table_context=types.SimpleNamespace(column_header_paths=[])
    )
    result = types.SimpleNamespace(
        document=types.SimpleNamespace(blocks=[block]),
        qa=types.SimpleNamespace(findings=[types.SimpleNamespace(code="HTML_TABLE_HEADERLESS")]),
        indexable=False,
    )
    row = {"source_id": "HUST-038", "text": f"{terms['t43']} {terms['t59']}"}
    run = {"results": {"HUST-038": result}, "rows": [row]}
    with pytest.raises(AssertionError):
        module.test_timeline_first_record_is_not_a_header(run)
    row["text"] = terms["t43"]
    module.test_timeline_first_record_is_not_a_header(run)


def test_ir06_rc2_rules_cannot_lose_a_case_quietly(tmp_path: Path) -> None:
    sys.path.insert(0, str(SCRIPTS))
    try:
        import build_gate_d_report as gate_d
    finally:
        sys.path.remove(str(SCRIPTS))
    rules = {
        "split_word_repairs": {
            "|".join(k): [] for k in sorted(gate_d.EXPECTED_RC2_CASES) if k[0] != "HQ-039"
        },
        "footer_cuts": {"HQ-039|HUST-039": "synthetic"},
    }
    (tmp_path / "review" / "gold_rc2_proposal").mkdir(parents=True)
    path = tmp_path / gate_d.RULES_FILE
    path.write_text(json.dumps(rules), "utf-8")
    saved = set(gate_d.RC2_CASES)
    try:
        gate_d.RC2_CASES.clear()
        gate_d._load_rules(tmp_path)
        gate_d._check_rules()
        gate_d.RC2_CASES.discard(("HQ-017", "DOC-022"))
        with pytest.raises(ValueError, match="HQ-017"):
            gate_d._check_rules()
    finally:
        gate_d.RC2_CASES.clear()
        gate_d.RC2_CASES.update(saved)


# --- IR-11: checking writes nothing ---------------------------------------------------------


def _sampler() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(
        "sample_detector_fp", SCRIPTS / "sample_detector_fp.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _study(tmp_path: Path, sampler: types.ModuleType) -> Path:
    study = tmp_path / "audit" / "fp_study"
    study.mkdir(parents=True)
    regions = [
        {"issue_id": f"U-{i:03d}", "source_id": f"S{i % 5}", "heuristic": f"H{i % 3}"}
        for i in range(200)
    ]
    (study / "all_regions.json").write_text(json.dumps(regions), "utf-8")
    (study / "sample72.json").write_text(json.dumps(sampler.draw(regions)), "utf-8")
    (study / "ai_annotations.json").write_text(
        json.dumps({"annotations": [], "status": "AI"}), "utf-8"
    )
    (tmp_path / "review").mkdir()
    with (tmp_path / "review" / "detector_v2_human_labels_TEMPLATE.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as handle:
        csv.writer(handle).writerow(["issue_id", "human_label"])
    return study


def _hashes(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


def test_ir11_check_writes_nothing_and_still_reports(tmp_path: Path, capsys: Any) -> None:
    sampler = _sampler()
    _study(tmp_path, sampler)
    before = _hashes(tmp_path)
    assert sampler.main(tmp_path, False) == 0
    assert _hashes(tmp_path) == before
    report = json.loads(capsys.readouterr().out)
    assert report["reproduced_exactly"] and report["size"] == 72


def test_ir11_check_fails_on_a_changed_sample_and_writes_nothing(tmp_path: Path) -> None:
    sampler = _sampler()
    study = _study(tmp_path, sampler)
    stored = json.loads((study / "sample72.json").read_text("utf-8"))
    (study / "sample72.json").write_text(json.dumps(stored[::-1]), "utf-8")
    before = _hashes(tmp_path)
    assert sampler.main(tmp_path, False) == 1
    assert _hashes(tmp_path) == before


def test_ir11_export_only_where_asked(tmp_path: Path) -> None:
    sampler = _sampler()
    _study(tmp_path / "d", sampler) if (tmp_path / "d").mkdir() is None else None
    before = _hashes(tmp_path / "d")
    out = tmp_path / "report.json"
    assert sampler.main(tmp_path / "d", False, out) == 0
    assert json.loads(out.read_text("utf-8"))["reproduced_exactly"]
    assert _hashes(tmp_path / "d") == before


def test_ir11_write_rebuilds_the_same_72(tmp_path: Path) -> None:
    sampler = _sampler()
    study = _study(tmp_path, sampler)
    first = (study / "sample72.json").read_text("utf-8")
    (study / "sample72.json").write_text("[]", "utf-8")
    assert sampler.main(tmp_path, True) == 0
    assert json.loads((study / "sample72.json").read_text("utf-8")) == json.loads(first)


# --- IR-01: a policy is the trusted implementation, not what it says about itself -------------


def _try_build(tmp_path: Path, policy: Any, sign_for: str | None = None) -> tuple[Any, _Spy]:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    signed = sign_for or corpus_build_config(spy).config_hash  # type: ignore[arg-type]
    authority, manifest, release = _signed_authority(corpus, signed)
    chunker = StructureAwareChunker(
        corpus.runs, corpus.registry, CHUNK_CONFIG, corpus.assessments, authority
    )
    retrieval = wire_baseline_retrieval(
        chunker,
        corpus.runs,
        corpus.registry,
        spy,  # type: ignore[arg-type]
        admissions=authority,
        manifest_authority=authority,
        candidate_policies=[CANDIDATE_POLICY],
        input_policy=policy,
    )
    retrieval.builder.put_manifest(manifest)
    request = BuildRequest(
        manifest_id=manifest.manifest_id,
        config_hash=retrieval.builder.config_hash,
        mode=BuildMode.CANDIDATE_BUILD,
        auth_ref=release,
    )
    return lambda: retrieval.builder.build(request), spy


class _SameId:
    policy_id = CORPUS_INPUT_POLICY.policy_id


class _CanaryOnly(_SameId):
    def apply(self, text: str) -> str:
        return "[EMAIL]" if "canary.example.invalid" in text else text


class _BehavesTheSame(_SameId):
    """Even a faithful copy is not the implementation that was reviewed and signed."""

    def apply(self, text: str) -> str:
        return mask_for_embedding(text)


class _Subclass(ContactMaskingPolicy):
    __slots__ = ()

    def apply(self, text: str) -> str:
        return text


@pytest.mark.parametrize("policy", [_CanaryOnly(), _BehavesTheSame(), _Subclass()])
def test_ir01_a_look_alike_cannot_build_and_no_text_leaves(tmp_path: Path, policy: Any) -> None:
    build, spy = _try_build(tmp_path, policy)
    with pytest.raises(ContractError) as refused:
        build()
    assert refused.value.code is ErrorCode.BUILD_CONFIG_INVALID
    assert spy.seen == []


def test_ir01_signing_the_look_alike_config_does_not_help(tmp_path: Path) -> None:
    pin = input_policy_pin(_CanaryOnly())
    assert pin is not None and pin.startswith("untrusted:")
    plain = corpus_build_config(_Spy()).model_copy(  # type: ignore[arg-type]
        update={"index_input_policy": pin}
    )
    build, spy = _try_build(tmp_path, _CanaryOnly(), sign_for=plain.config_hash)
    with pytest.raises(ContractError) as refused:
        build()
    assert refused.value.code is ErrorCode.BUILD_CONFIG_INVALID
    assert spy.seen == []


def test_ir01_an_instance_cannot_carry_its_own_apply() -> None:
    with pytest.raises(AttributeError):
        ContactMaskingPolicy().apply = lambda text: text  # type: ignore[method-assign]


def test_ir01_the_pin_binds_the_rule_not_only_the_name(monkeypatch: pytest.MonkeyPatch) -> None:
    before = trusted_policy_pin(ContactMaskingPolicy())
    assert before is not None and before.startswith(ContactMaskingPolicy.policy_id + "@sha256:")
    import re

    monkeypatch.setattr(contacts, "_DOMAIN", re.compile(r"nothing-matches-this"))
    assert trusted_policy_pin(ContactMaskingPolicy()) != before


def test_ir01_control_the_standard_build_passes_with_masked_text_only(tmp_path: Path) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    config = corpus_build_config(spy)  # type: ignore[arg-type]
    authority, manifest, release = _signed_authority(corpus, config.config_hash)
    _, build = build_corpus_index(corpus, spy, authority, manifest, release)  # type: ignore[arg-type]
    assert build.status.value == "VALIDATED"
    assert config.index_input_policy == trusted_policy_pin(CORPUS_INPUT_POLICY)
    assert spy.seen
    for leaked in ("first.last", "international@"):
        assert not any(leaked in text for text in spy.seen)


# --- IR-02: the whole local part counts -------------------------------------------------------

PERSONAL = {
    # address -> the part of it that must never appear
    "info.é@example.edu": "info.é",
    "info.张@example.edu": "info.张",
    "é.info@example.edu": "é.info",
    "admissions.đ@example.edu": "admissions.đ",
    "info.nguyễn@example.edu": "nguyễn",
    "info.é@example.edu": "info.e",  # the same letter, decomposed
    "іnfo@example.edu": "іnfo",  # the first letter is Cyrillic
    "info!alice@example.edu": "alice",
    "alice!info@example.edu": "alice",
    "alice​.info@example.edu": "alice",
    "info​alice@example.edu": "alice",
    "info1@example.edu": "info1",
    "info..alice@example.edu": "alice",
    "ｉｎｆｏ@example.edu": "ｉｎｆｏ",
}


@pytest.mark.parametrize(("address", "secret"), PERSONAL.items())
def test_ir02_unknown_characters_never_prove_a_role(address: str, secret: str) -> None:
    text = f"Write to {address} today"
    assert secret not in mask_person_contacts(text)
    assert secret not in mask_for_embedding(text)
    assert mask_person_contacts(text) == "Write to [EMAIL] today"


@pytest.mark.parametrize(
    "address",
    [
        "international@example.edu",
        "info@example.edu",
        "ADMISSIONS@example.edu",
        "international.office@example.edu",
        "student-exchange@example.edu",
        "igsesadmissions@example.edu",
    ],
)
def test_ir02_control_role_mailboxes_keep_the_current_contract(address: str) -> None:
    assert classify_email(address) is ContactClass.ROLE
    assert address in mask_person_contacts(f"Write to {address} today")
    assert address not in mask_for_embedding(f"Write to {address} today")


def test_ir02_the_role_list_did_not_grow() -> None:
    for local in ("tuyensinh", "tuyển-sinh", "bursar", "dean"):
        assert classify_email(f"{local}@example.edu") is ContactClass.PERSON_NAMED


@pytest.mark.parametrize(("address", "secret"), PERSONAL.items())
def test_ir02_end_to_end_prompt_answer_citation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, address: str, secret: str
) -> None:
    page = (
        "<!doctype html><html><body>"
        f"<p>Applications office {address} before 1 May.</p></body></html>"
    ).encode()
    monkeypatch.setattr(tc, "CONTACT_PAGE", page)
    service, llm, spy, _ = tc._served(tmp_path)
    answer = service.ask({"query": "Applications office"}, tc.AUTH)
    assert llm.prompts, "the provider double must have been called"
    outbound = [*llm.prompts, *spy.seen, answer.model_dump_json()]
    # json.dumps may escape characters, so compare with the escaped form as well.
    assert not any(secret in x or json.dumps(secret)[1:-1] in x for x in outbound)


# --- IR-03: whitespace around "@" -------------------------------------------------------------


@pytest.mark.parametrize(
    "form",
    [
        "alice @example.edu",
        "alice  @example.edu",
        "alice      @example.edu",
        "alice@  example.edu",
        "alice  @  example.edu",
        "alice\t@example.edu",
        "alice @example.edu",
        "alice　@example.edu",
        "alice​@example.edu",
        "alice \n@example.edu",
        "alice  [at]  example.edu",
        "alice@example.  edu",
    ],
)
def test_ir03_blanks_do_not_hide_an_address(form: str) -> None:
    text = f"Applications office {form} today"
    for masked in (mask_person_contacts(text), mask_for_embedding(text)):
        assert masked == "Applications office [EMAIL] today"


@pytest.mark.parametrize("form", ["alice  @example.edu", "alice @example.edu", "alice​@example.edu"])
def test_ir03_a_query_reaches_neither_dense_nor_llm(tmp_path: Path, form: str) -> None:
    service, llm, spy, _ = tc._served(tmp_path)
    service.ask({"query": f"Applications office {form}"}, tc.AUTH)
    assert llm.prompts and spy.seen
    assert not any("alice" in x for x in [*llm.prompts, *spy.seen])


@pytest.mark.parametrize(
    "text",
    [
        "Room 5  @ the main building",
        "office   hours   at   noon",
        "Price:  10  EUR",
        "a.b.c  d.e",
        "@handle  and  more",
    ],
)
def test_ir03_control_other_text_keeps_its_spacing(text: str) -> None:
    assert mask_person_contacts(text) == text
    assert mask_for_embedding(text) == text


@pytest.mark.parametrize(
    "form",
    [
        "alice@example .edu",
        "alice at example dot edu",
        "alice@localhost",
        "alice@example,edu",
    ],
)
def test_ir03_the_four_stated_limits_are_still_limits(form: str) -> None:
    """No policy yet. Pinned so that the report stays true; change it with an owner decision."""
    assert mask_for_embedding(form) == form
    assert mask_person_contacts(form) == form


# --- IR-04: parser -> QA -> chunk -------------------------------------------------------------


def _through(blocks: list[CanonicalBlock]) -> dict[str, Any]:
    drafts = link_notes(tc._drafts(blocks))
    linked = [
        b.model_copy(update={"table_context": d.table_context})
        for b, d in zip(blocks, drafts, strict=True)
    ]
    table = next(b for b in linked if b.kind is BlockKind.TABLE)
    assert table.table_context is not None
    notes = note_index(linked)
    units = plan_units(
        CanonicalDocument.model_construct(blocks=linked),
        linked,
        lambda _: True,
        1200,
        split_oversized=True,
    )
    return {
        "refs": table.table_context.footnote_refs or [],
        "fm": _note_findings(table.table_context, table, notes),
        "units": [u.text for u in units],
        "table": table,
        "notes": notes,
    }


def _table_unit(result: dict[str, Any], cell: str) -> str:
    return next(u for u in result["units"] if cell in u)


@pytest.mark.parametrize(
    ("blocks", "cell", "wrong"),
    [
        pytest.param(
            [tc._table(1, 1, "1*"), tc._table(2, 2, "2*"), tc._note(3, 2, "* only second")],
            "1*",
            "* only second",
            id="same-first-row-on-two-pages",
        ),
        pytest.param(
            [tc._table(1, 1, "4*"), tc._note(3, 2, "* new section", x0=310, x1=550)],
            "4*",
            "* new section",
            id="sole-next-page-note-other-column",
        ),
        pytest.param(
            [tc._table(1, 1, "4*"), tc._note(3, 2, "* new section")],
            "4*",
            "* new section",
            id="sole-next-page-note-attached-marker",
        ),
        pytest.param(
            [tc._table(1, 1, "Fee (1)"), tc._note(2, 1, "(1) An independent section")],
            "Fee (1)",
            "(1) An independent section",
            id="numbered-paragraph-under-the-table",
        ),
    ],
)
def test_ir04_no_wrong_note_and_qa_says_so(
    blocks: list[CanonicalBlock], cell: str, wrong: str
) -> None:
    result = _through(blocks)
    assert result["refs"] == []
    assert [f.code for f in result["fm"]] == ["UNRESOLVED_FOOTNOTE_MARKER"]
    assert wrong not in _table_unit(result, cell)
    assert any(wrong in u for u in result["units"]), "the note's own text is never lost"


def test_ir04_the_second_of_two_look_alike_tables_keeps_its_own_note() -> None:
    first, second = tc._table(1, 1, "1*"), tc._table(2, 2, "2*")
    note = tc._note(3, 2, "* only second")
    assert tc._link([first, second, note], second).note is note


def test_ir04_a_numbered_list_running_across_the_table_is_not_its_notes() -> None:
    """The shape on DOC-008 p13: (1) above the table, (2) and (3) below, (1)(2) inside a cell."""
    blocks = [
        tc._note(1, 13, "(1) first item of a list"),
        tc._table(2, 13, "Fees (1) and costs (2)"),
        tc._note(3, 13, "(2) second item of a list"),
        tc._note(4, 13, "(3) third item of a list"),
    ]
    table = blocks[1]
    for marker in ("(1)", "(2)"):
        assert tc._link(blocks, table, marker).status is NoteLinkStatus.AMBIGUOUS
    result = _through(blocks)
    assert result["refs"] == []
    assert len(result["fm"]) == 2
    assert "(2) second" not in _table_unit(result, "Fees (1)")


def test_ir04_an_unused_next_number_marks_a_list_even_with_a_stand_alone_marker() -> None:
    blocks = [tc._table(1, 5, "(1)"), tc._note(2, 5, "(1) one"), tc._note(3, 5, "(2) two")]
    assert tc._link(blocks, blocks[0], "(1)").status is NoteLinkStatus.AMBIGUOUS


def _in_section(block: CanonicalBlock, *path: str) -> CanonicalBlock:
    object.__setattr__(block, "section_path", list(path))
    return block


def test_ir04_a_note_in_another_section_is_not_tied_to_the_table() -> None:
    table = _in_section(tc._table(1, 5, "*"), "A")
    note = _in_section(tc._note(2, 5, "* other section"), "B")
    assert tc._link([table, note], table).status is NoteLinkStatus.AMBIGUOUS
    far = _in_section(tc._note(2, 6, "* other section"), "B")
    assert tc._link([table, far], table).status is NoteLinkStatus.UNRESOLVED
    same = _in_section(tc._note(2, 6, "* same section"), "A")
    assert tc._link([table, same], table).note is same


def test_ir04_text_between_two_tables_means_they_are_two_tables() -> None:
    first, second = tc._table(1, 5, "*"), tc._table(3, 6, "*")
    words = tc._note(2, 6, "plain words")
    object.__setattr__(words, "kind", BlockKind.PARAGRAPH)
    note = tc._note(4, 6, "* below the second")
    assert tc._link([first, words, second, note], first).status is NoteLinkStatus.UNRESOLVED
    assert tc._link([first, words, second, note], second).note is note
    page_number = tc._note(2, 5, "12")
    object.__setattr__(page_number, "kind", BlockKind.PARAGRAPH)
    assert tc._link([first, page_number, second, note], first).note is note


def test_ir04_different_extent_means_different_tables() -> None:
    first, second = tc._table(1, 5, "*"), tc._table(2, 6, "*", x0=200, x1=400)
    note = tc._note(3, 6, "* below", x0=200, x1=400)
    assert tc._link([first, second, note], first).status is NoteLinkStatus.UNRESOLVED


@pytest.mark.parametrize(
    "blocks",
    [
        [tc._table(1, 1, "4*"), tc._note(2, 1, "* applies")],
        [tc._table(1, 1, "(1)"), tc._note(2, 1, "(1) applies")],
        [tc._table(1, 1, "*"), tc._note(3, 2, "* carried to the next page")],
        [tc._table(1, 1, "(2)"), tc._note(3, 2, "(2) carried to the next page")],
    ],
)
def test_ir04_controls_real_notes_still_link(blocks: list[CanonicalBlock]) -> None:
    result = _through(blocks)
    assert len(result["refs"]) == 1 and result["fm"] == []
    cell = blocks[0].text.split("\n")[1]
    assert cell in _table_unit(result, blocks[1].text)


def test_ir04_control_a_repeated_table_reaches_the_note_after_its_last_fragment() -> None:
    blocks = [tc._table(1, 1, "(2)"), tc._table(2, 2, "(2)"), tc._note(3, 2, "(2) applies")]
    result = _through(blocks)
    assert len(result["refs"]) == 1 and result["fm"] == []


def test_ir04_known_limit_a_stand_alone_marker_has_the_shape_of_t36() -> None:
    """Conflict with the T36 contract, stated rather than hidden: nothing in the document tells
    this independent note from the T36 fixture. Page fill cannot help, since the T36 long table
    also breaks at about half a page. A person must declare such a case."""
    table, unrelated = tc._table(1, 1, "(2)"), tc._note(3, 2, "(2) of an unrelated section")
    assert tc._link([table, unrelated], table, "(2)").status is NoteLinkStatus.RESOLVED


def test_ir04_chunker_follows_the_recorded_link_only() -> None:
    table, note = tc._table(1, 1, "4*"), tc._note(2, 1, "* applies")
    units = plan_units(
        CanonicalDocument.model_construct(blocks=[table, note]),
        [table, note],
        lambda _: True,
        1200,
        split_oversized=True,
    )
    assert "* applies" not in _table_unit({"units": [u.text for u in units]}, "4*")


# --- IR-05: an asterisk that may be both things -------------------------------------------------


def test_ir05_a_star_note_next_to_a_multiplication_is_held_and_not_attached() -> None:
    result = _through([tc._table(1, 1, "10 EUR * 2 tháng"), tc._note(2, 1, "* a restriction")])
    assert result["refs"] == []
    assert [f.code for f in result["fm"]] == ["UNRESOLVED_FOOTNOTE_MARKER"]
    assert "may be a multiplication or a note" in result["fm"][0].message
    assert "* a restriction" not in _table_unit(result, "10 EUR * 2 tháng")
    assert any(u.startswith("* a restriction") for u in result["units"])


@pytest.mark.parametrize(
    "extra",
    [
        [],
        [tc._note(2, 1, "(1) a note with another marker")],
        [tc._note(2, 3, "* two pages on")],
        [tc._note(0, 1, "* above the table")],
    ],
    ids=["no-note", "other-marker", "other-page", "before-the-table"],
)
def test_ir05_control_a_plain_multiplication_stays_clean(extra: list[CanonicalBlock]) -> None:
    table = tc._table(1, 1, "500 EUR/tháng * 04 tháng")
    blocks = sorted([table, *extra], key=lambda b: b.ordinal)
    result = _through(blocks)
    assert result["refs"] == [] and result["fm"] == []
    assert cell_markers("500 EUR/tháng * 04 tháng") == []


def test_ir05_control_a_real_marker_in_the_same_cell_explains_the_note() -> None:
    result = _through(
        [tc._table(1, 1, "500 EUR/tháng * 2 tháng*"), tc._note(2, 1, "* the real note")]
    )
    assert len(result["refs"]) == 1 and result["fm"] == []
    assert "* the real note" in _table_unit(result, "2 tháng*")


def test_ir05_control_fee_marker_and_star_each_link_their_note() -> None:
    result = _through(
        [
            tc._table(1, 1, "Fee (1) * 2 tháng"),
            tc._note(2, 1, "(1) one restriction"),
            tc._note(3, 1, "* another restriction"),
        ]
    )
    assert len(result["refs"]) == 2 and result["fm"] == []
    unit = _table_unit(result, "Fee (1)")
    assert "(1) one restriction" in unit and "* another restriction" in unit


# --- IR-07: everything the adapter sends ------------------------------------------------------


def _adapter(sent: list[Any]) -> OpenAICompatibleLLM:
    def transport(request: Any, timeout: float) -> bytes:
        sent.append(json.loads(request.data))
        return json.dumps(
            {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {}}
        ).encode()

    return OpenAICompatibleLLM(
        base_url="https://llm.example.invalid/v1",
        model_id="m",
        model_version="1",
        api_key=None,
        transport=transport,
    )


def _request(system: str, prompt: str, schema: dict[str, object]) -> LLMRequest:
    return LLMRequest(
        system=system,
        prompt=prompt,
        max_output_tokens=10,
        temperature=0.0,
        timeout_s=1.0,
        json_schema=schema,
    )


def test_ir07_every_text_field_is_masked_before_send() -> None:
    sent: list[Any] = []
    schema = {
        "type": "object",
        "description": "Ask carol@example.edu",
        "$comment": "or dave@example.edu",
        "properties": {
            "answer": {
                "type": "string",
                "title": "from erin@example.edu",
                "description": "see frank@example.edu",
            },
            "title": {"type": "string"},
            "list": {"type": "array", "items": {"description": "grace@example.edu"}},
        },
        "allOf": [{"description": "heidi@example.edu"}],
        "required": ["answer", "title"],
    }
    _adapter(sent).generate(
        _request("Contact alice@example.edu", "Contact bob@example.edu", schema)
    )
    body = json.dumps(sent[0])
    for name in ("alice", "bob", "carol", "dave", "erin", "frank", "grace", "heidi"):
        assert name not in body
    sent_schema = sent[0]["response_format"]["json_schema"]["schema"]
    assert sent_schema["required"] == ["answer", "title"]
    assert set(sent_schema["properties"]) == {"answer", "title", "list"}
    assert sent_schema["properties"]["title"] == {"type": "string"}


@pytest.mark.parametrize(
    "schema",
    [
        {"enum": ["alice@example.edu"]},
        {"const": "alice@example.edu"},
        {"default": "alice@example.edu"},
        {"examples": ["alice@example.edu"]},
        {"pattern": "alice@example.edu"},
        {"properties": {"alice@example.edu": {"type": "string"}}},
        {"properties": {"description": {"const": "alice@example.edu"}}},
        {"properties": {"title": "alice@example.edu"}},
    ],
)
def test_ir07_a_value_that_shapes_validation_refuses_the_request(
    schema: dict[str, object],
) -> None:
    sent: list[Any] = []
    with pytest.raises(LLMProviderError) as refused:
        _adapter(sent).generate(_request("s", "p", schema))
    assert sent == [], "nothing is sent"
    assert "alice" not in str(refused.value)


def test_ir07_control_the_baseline_request_is_sent_unchanged() -> None:
    sent: list[Any] = []
    _adapter(sent).generate(_request(SYSTEM_PROMPT, "Hello", RESPONSE_SCHEMA))
    assert sent[0]["messages"][0]["content"] == SYSTEM_PROMPT
    assert sent[0]["response_format"]["json_schema"]["schema"] == json.loads(
        json.dumps(RESPONSE_SCHEMA)
    )


def test_ir07_control_a_role_mailbox_follows_the_outbound_policy_in_every_field() -> None:
    sent: list[Any] = []
    role = "international@example.edu"
    _adapter(sent).generate(_request(f"Ask {role}", f"Ask {role}", {"description": f"Ask {role}"}))
    assert json.dumps(sent[0]).count(role) == 3


# --- IR-08: contents needs more than dot leaders and rising numbers (SHADOW) -------------------


def _dotted(rows: list[tuple[str, int]], heading: str | None = None) -> tuple[Any, Any]:
    from test_codex_adversarial import _word

    lines, words = [], []
    for index, (name, value) in enumerate(rows):
        top = 100.0 + index * 15
        cells = [
            _word(name, 100.0, top),
            _word("............", 200.0, top),
            _word(str(value), 400.0, top),
        ]
        words += cells
        lines.append(
            {
                "text": f"{name} ............ {value}",
                "x0": 100.0,
                "x1": cells[-1]["x1"],
                "top": top,
                "bottom": top + 10,
            }
        )
    if heading is not None:
        lines.insert(0, {"text": heading, "x0": 100.0, "x1": 300.0, "top": 60.0, "bottom": 70.0})
    return lines, words


def _v1_v2(lines: Any, words: Any) -> tuple[int, int, int]:
    v1 = _unverified_tables(1, lines, words, set())
    v2 = detect_shadow(1, lines, words, set(), 600.0, 800.0)
    return len(v1), len(v2.findings), v2.removed["DOT_LEADER"]


@pytest.mark.parametrize(
    "rows",
    [
        [("Basic", 100), ("Plus", 200), ("Premium", 300)],
        [("Basic", 5), ("Plus", 10), ("Premium", 15)],
        [("Basic", 120), ("Plus", 121), ("Premium", 130)],
        [("Basic", 1), ("Plus", 2), ("Premium", 3), ("Gold", 4)],
    ],
    ids=["round", "small", "uneven", "looks-like-pages"],
)
@pytest.mark.parametrize("heading", [None, "Price list", "Contents of each package"])
def test_ir08_a_rising_price_list_stays_flagged(
    rows: list[tuple[str, int]], heading: str | None
) -> None:
    lines, words = _dotted(rows, heading)
    assert _v1_v2(lines, words)[1:] == (1, 0)


@pytest.mark.parametrize("heading", ["Contents", "TABLE OF CONTENTS", "Mục lục", "Contents:"])
def test_ir08_control_a_real_contents_page_is_still_cleared(heading: str) -> None:
    lines, words = _dotted([("Intro", 1), ("Fees", 4), ("Annex", 9)], heading)
    assert _v1_v2(lines, words)[1:] == (0, 3)


def test_ir08_control_falling_numbers_under_a_contents_heading_stay_flagged() -> None:
    lines, words = _dotted([("Intro", 9), ("Fees", 4), ("Annex", 1)], "Contents")
    assert _v1_v2(lines, words)[1:] == (1, 0)


# --- IR-09: the wired model is fixed for a build ----------------------------------------------


def test_ir09_a_model_changed_after_the_first_check_is_caught_before_any_text(
    tmp_path: Path,
) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    authority, manifest, release = _signed_authority(corpus, corpus_build_config(spy).config_hash)  # type: ignore[arg-type]
    chunker = StructureAwareChunker(
        corpus.runs, corpus.registry, CHUNK_CONFIG, corpus.assessments, authority
    )
    retrieval = wire_baseline_retrieval(
        chunker,
        corpus.runs,
        corpus.registry,
        spy,  # type: ignore[arg-type]
        admissions=authority,
        manifest_authority=authority,
        candidate_policies=[CANDIDATE_POLICY],
        input_policy=CORPUS_INPUT_POLICY,
    )
    builder = retrieval.builder
    builder.put_manifest(manifest)
    derive = builder._derive_members

    def change_then_derive(*args: Any) -> Any:
        spy.spec = VersionedModelSpec(model_id="changed", revision="2", dimension=2)
        return derive(*args)

    builder._derive_members = change_then_derive  # type: ignore[method-assign]
    with pytest.raises(ContractError) as refused:
        builder.build(
            BuildRequest(
                manifest_id=manifest.manifest_id,
                config_hash=builder.config_hash,
                mode=BuildMode.CANDIDATE_BUILD,
                auth_ref=release,
            )
        )
    assert refused.value.code is ErrorCode.INDEX_BUILD_FAILED
    assert (refused.value.details or {}).get("cause") == ErrorCode.BUILD_CONFIG_INVALID.value
    assert spy.seen == []


def test_clean_hash_and_table_site_keep_their_shape() -> None:
    """Everything that reads a table goes through the same index (IR-04)."""
    site = table_site(1, tc._locator(1, 10.0), "A | B\n(1) | 2*")
    assert site.alone == {"(1)"} and site.markers == {"(1)", "*"}
    assert site.first_row == "A | B"
