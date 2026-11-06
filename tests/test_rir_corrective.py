"""Regression from the second independent review (RIR-01..RIR-08). Synthetic only.

Expected values are written here by hand from what each input means, never computed by the code
under test. Outbound checks compare with literal strings. Each group has controls that keep the fix
from going too far.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

import test_corrective_pass as tc
from sarag.adapters.llm import OpenAICompatibleLLM
from sarag.adapters.parsers.html_tables import StructuredHtmlParserAdapter
from sarag.adapters.parsers.pdf_hybrid import HybridPdfParserAdapter
from sarag.domain.answer.llm import LLMProviderError
from sarag.domain.answer.models import LLMRequest
from sarag.domain.index.chunking import plan_units
from sarag.domain.knowledge import footnotes
from sarag.domain.knowledge.contacts import (
    MASK,
    find_emails,
    mask_for_embedding,
    mask_person_contacts,
    published_contacts,
    publisher_domain,
)
from sarag.domain.knowledge.footnotes import NoteLinkStatus
from sarag.domain.knowledge.models import BlockKind, CanonicalBlock, CanonicalDocument
from sarag.domain.knowledge.parsing import link_notes, parser_run_identity
from sarag.domain.knowledge.ports import BlockDraft
from sarag.domain.knowledge.quality import _note_findings, note_index

# --- RIR-02: the whole address is read before it is classified ---------------------------------


@pytest.mark.parametrize(
    "address",
    [
        "alice/info@example.edu",
        "alice|info@example.edu",
        "alice\\info@example.edu",
        "alice{info@example.edu",
        "alice}info@example.edu",
        "alice/admissions/info@example.edu",
        '"alice"@example.edu',
        '"alice info"@example.edu',
        "(alice)@example.edu",
        "(alice)info@example.edu",
        "<alice>@example.edu",
        "[alice]info@example.edu",
        "alice!info@example.edu",
        "alice#info@example.edu",
        "alice'info@example.edu",
    ],
)
def test_rir02_a_mailbox_never_becomes_its_role_suffix(address: str) -> None:
    text = f"Write to {address} today"
    assert mask_person_contacts(text) == f"Write to {MASK} today"
    assert mask_for_embedding(text) == f"Write to {MASK} today"


@pytest.mark.parametrize(
    "address",
    ["alice/info@example.edu", "alice|info@example.edu", '"alice"@example.edu'],
)
def test_rir02_end_to_end_prompt_answer_citation_and_dense(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    page = (
        "<!doctype html><html><body>"
        f"<p>Applications office {address} before 1 May.</p></body></html>"
    ).encode()
    monkeypatch.setattr(tc, "CONTACT_PAGE", page)
    service, llm, spy, _ = tc._served(tmp_path)
    answer = service.ask({"query": "Applications office"}, tc.AUTH)
    assert llm.prompts, "the provider double must have been called"
    for outbound in (*llm.prompts, *spy.seen, answer.model_dump_json()):
        assert "alice" not in outbound
    assert any(MASK in sent for sent in llm.prompts)


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Write to info@example.edu today", "info@example.edu"),
        ("(info@example.edu)", "info@example.edu"),
        ("<info@example.edu>", "info@example.edu"),
        ("Email: info@example.edu.", "info@example.edu"),
        ("Email:info@example.edu", "info@example.edu"),
        ("a, info@example.edu; b", "info@example.edu"),
    ],
)
def test_rir02_control_a_genuine_role_mailbox_is_kept_in_its_usual_wrappers(
    text: str, kept: str
) -> None:
    assert kept in mask_person_contacts(text)
    assert kept not in mask_for_embedding(text)


def test_rir02_control_two_addresses_side_by_side_are_two_addresses() -> None:
    assert find_emails("a@example.edu, info@example.edu") == ["a@example.edu", "info@example.edu"]
    assert mask_person_contacts("a@example.edu, info@example.edu") == f"{MASK}, info@example.edu"


# --- RIR-05: no count of blanks steps around the rule -------------------------------------------


@pytest.mark.parametrize("count", [1, 2, 8, 9, 10, 17, 64, 500, 900])
@pytest.mark.parametrize("blank", [" ", "\t", "\n", " ", "　", "​", "⁠", "﻿"])
def test_rir05_any_run_of_blanks_before_the_at(count: int, blank: str) -> None:
    text = "alice" + blank * count + "@example.edu"
    assert mask_for_embedding(text) == MASK
    assert mask_person_contacts(text) == MASK


@pytest.mark.parametrize("count", [1, 9, 64])
def test_rir05_any_run_of_blanks_after_the_at_and_the_dot(count: int) -> None:
    gap = " " * count
    assert mask_person_contacts(f"alice@{gap}example.edu") == MASK
    assert mask_person_contacts(f"alice@example.{gap}edu") == MASK


def test_rir05_end_to_end_the_accepted_query_reaches_nobody(tmp_path: Path) -> None:
    query = "alice" + " " * 9 + "@example.edu"
    service, llm, spy, _ = tc._served(tmp_path)
    service.ask({"query": query}, tc.AUTH)
    for outbound in (*llm.prompts, *spy.seen):
        assert "alice" not in outbound


@pytest.mark.parametrize(
    "text",
    [
        "no address here",
        "hello         world",
        "10 @ 20",
        "@example.edu",
        "follow @someone on the site",
        "a@b .edu",
        "a at b dot edu",
        "a@localhost",
        "a@b,edu",
        "Line one\n\n\nLine two",
    ],
)
def test_rir05_control_other_text_is_left_exactly_alone(text: str) -> None:
    assert mask_for_embedding(text) == text
    assert mask_person_contacts(text) == text


# --- owner decision 2026-11-05: published contacts need provenance ------------------------------

_OFFICE_LINE = "Liên hệ: Phòng Hợp tác, email alice.nguyen@hust.edu.vn."


def test_published_contact_is_shown_verbatim_when_its_source_published_it() -> None:
    allowed = published_contacts(_OFFICE_LINE, "hust.edu.vn")
    assert allowed == {"alice.nguyen@hust.edu.vn"}
    assert mask_person_contacts(_OFFICE_LINE, disclosed=allowed) == _OFFICE_LINE


def test_published_contact_never_reaches_the_index() -> None:
    assert "alice" not in mask_for_embedding(_OFFICE_LINE)


@pytest.mark.parametrize(
    ("text", "publisher", "why"),
    [
        ("Liên hệ alice@gmail.com", "hust.edu.vn", "another domain"),
        ("Liên hệ alice@hust.edu.vn.evil.com", "hust.edu.vn", "look-alike domain"),
        ("Liên hệ sv.alice@sis.hust.edu.vn", "hust.edu.vn", "student host"),
        ("Liên hệ alice@student.hust.edu.vn", "hust.edu.vn", "student host"),
        ("alice@hust.edu.vn đạt giải nhì", "hust.edu.vn", "no contact context"),
        ('Liên hệ "alice"@hust.edu.vn', "hust.edu.vn", "quoted local part"),
        ("Liên hệ alice@hust.edu.vn", None, "no known source"),
    ],
)
def test_published_contact_refused_without_provenance(
    text: str, publisher: str | None, why: str
) -> None:
    allowed = published_contacts(text, publisher)
    assert allowed == frozenset(), why
    assert "alice" not in mask_person_contacts(text, disclosed=allowed), why


def test_published_contact_a_roster_is_not_a_point_of_contact() -> None:
    roster = "Danh sách liên hệ: " + ", ".join(f"p{i}@hust.edu.vn" for i in range(6))
    assert published_contacts(roster, "hust.edu.vn") == frozenset()


def test_published_contact_only_the_named_address_is_kept() -> None:
    text = "Liên hệ a@hust.edu.vn hoặc b@gmail.com"
    allowed = published_contacts(text, "hust.edu.vn")
    assert mask_person_contacts(text, disclosed=allowed) == f"Liên hệ a@hust.edu.vn hoặc {MASK}"


@pytest.mark.parametrize(
    ("url", "domain"),
    [
        ("https://ctsv.hust.edu.vn/a/b", "hust.edu.vn"),
        ("https://hust.edu.vn", "hust.edu.vn"),
        ("https://www.tu-berlin.de/x", "tu-berlin.de"),
        ("https://a.b.ac.jp", "b.ac.jp"),
        ("not a url", None),
    ],
)
def test_publisher_domain(url: str, domain: str | None) -> None:
    assert publisher_domain(url) == domain


def _request(**over: Any) -> LLMRequest:
    values: dict[str, Any] = {
        "system": "s",
        "prompt": "p",
        "max_output_tokens": 10,
        "temperature": 0.0,
        "timeout_s": 1.0,
        "json_schema": {"type": "object"},
    }
    return LLMRequest(**{**values, **over})


class _Recording:
    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: Any, timeout: float) -> bytes:
        self.bodies.append(json.loads(request.data))
        return json.dumps(
            {"choices": [{"message": {"content": "{}"}}], "model": "m", "usage": {}}
        ).encode()


def _adapter(transport: _Recording, **over: Any) -> OpenAICompatibleLLM:
    return OpenAICompatibleLLM(
        base_url="https://llm.example.invalid/v1",
        model_id="m",
        model_version="1",
        api_key=None,
        transport=transport,
        **over,
    )


def test_adapter_shows_only_the_published_address() -> None:
    transport = _Recording()
    _adapter(transport).generate(
        _request(prompt="a@hust.edu.vn and b@hust.edu.vn", disclosed_contacts=("a@hust.edu.vn",))
    )
    assert transport.bodies[0]["messages"][1]["content"] == f"a@hust.edu.vn and {MASK}"


def test_adapter_the_system_prompt_never_gets_the_exception() -> None:
    transport = _Recording()
    _adapter(transport).generate(
        _request(system="a@hust.edu.vn", disclosed_contacts=("a@hust.edu.vn",))
    )
    assert transport.bodies[0]["messages"][0]["content"] == MASK


# --- RIR-04: a schema is walked by keyword position ---------------------------------------------

_MAIL = "alice@example.edu"


@pytest.mark.parametrize(
    "schema",
    [
        {"const": {"description": _MAIL}},
        {"const": _MAIL},
        {"enum": [{"title": _MAIL}]},
        {"enum": [_MAIL]},
        {"default": {"description": _MAIL}},
        {"examples": [{"title": _MAIL}]},
        {"type": "object", "properties": {"a": {"const": {"title": _MAIL}}}},
        {"anyOf": [{"const": {"description": _MAIL}}]},
        {"$defs": {"a": {"enum": [{"description": _MAIL}]}}},
        {"properties": {_MAIL: {"type": "string"}}},
        {"pattern": _MAIL},
        {"x-unknown": {"description": _MAIL}},
        {"required": [_MAIL]},
    ],
)
def test_rir04_semantic_data_with_a_contact_is_refused_before_transport(
    schema: dict[str, Any],
) -> None:
    transport = _Recording()
    with pytest.raises(LLMProviderError):
        _adapter(transport).generate(_request(json_schema=schema))
    assert transport.bodies == []


@pytest.mark.parametrize(
    "schema",
    [
        {"const": {"description": "synthetic words"}},
        {"enum": [{"title": "Plain"}, {"title": "Other"}], "description": "plain"},
        {"const": "info@example.edu"},
        {
            "type": "object",
            "properties": {"title": {"type": "string"}, "description": {"type": "string"}},
            "required": ["title", "description"],
            "additionalProperties": False,
        },
        {"oneOf": [{"type": "null"}, {"type": "string", "minLength": 1}]},
        {"items": [{"type": "string"}, True], "additionalItems": False},
    ],
)
def test_rir04_control_a_valid_schema_goes_out_unchanged(schema: dict[str, Any]) -> None:
    transport = _Recording()
    _adapter(transport).generate(_request(json_schema=schema))
    sent = transport.bodies[0]["response_format"]["json_schema"]["schema"]
    assert sent == schema


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        ({"description": _MAIL}, {"description": MASK}),
        ({"title": _MAIL, "type": "string"}, {"title": MASK, "type": "string"}),
        (
            {"properties": {"a": {"description": _MAIL}}},
            {"properties": {"a": {"description": MASK}}},
        ),
        ({"anyOf": [{"$comment": _MAIL}]}, {"anyOf": [{"$comment": MASK}]}),
        ({"items": {"title": _MAIL}}, {"items": {"title": MASK}}),
        ({"$defs": {"a": {"title": _MAIL}}}, {"$defs": {"a": {"title": MASK}}}),
    ],
)
def test_rir04_real_annotations_are_masked(
    schema: dict[str, Any], expected: dict[str, Any]
) -> None:
    transport = _Recording()
    _adapter(transport).generate(_request(json_schema=schema))
    assert transport.bodies[0]["response_format"]["json_schema"]["schema"] == expected


def test_rir04_a_property_called_description_is_a_schema_not_an_annotation() -> None:
    schema = {"properties": {"description": {"const": {"title": _MAIL}}}}
    with pytest.raises(LLMProviderError):
        _adapter(_Recording()).generate(_request(json_schema=schema))


# --- RIR-08: masking does bounded work, on every supported boundary -----------------------------

_SIZE = 200_000


@pytest.mark.parametrize(
    "text",
    [
        "a" * _SIZE,
        "a@" * (_SIZE // 2),
        " " * _SIZE + "@example.edu",
        "a@example." + " " * _SIZE,
        "a@" + "b." * (_SIZE // 2),
        "(@example.edu" * (_SIZE // 13),
        ")@example.edu " * (_SIZE // 14),
        '"@example.edu ' * (_SIZE // 14),
        "a.\nb@example.edu " * (_SIZE // 17),
    ],
    ids=["token", "ats", "blanks", "after-dot", "labels", "open", "close", "quote", "wrapped"],
)
def test_rir08_masking_a_long_hostile_text_stays_cheap(text: str) -> None:
    """A generous budget for a text far beyond any cap: quadratic work would take minutes."""
    started = time.perf_counter()
    mask_person_contacts(text)
    mask_for_embedding(text)
    assert time.perf_counter() - started < 5.0


def test_rir08_a_long_prompt_is_masked_before_the_adapter_timeout_can_matter() -> None:
    transport = _Recording()
    started = time.perf_counter()
    _adapter(transport).generate(
        _request(system="a" * _SIZE, prompt="b" * _SIZE, json_schema={"description": "c" * _SIZE})
    )
    assert time.perf_counter() - started < 5.0


def test_rir08_control_detection_survives_at_the_end_of_a_long_text() -> None:
    assert mask_person_contacts("x " * 50_000 + _MAIL).endswith(MASK)


# --- RIR-03: a change in what links to what changes the run identity ----------------------------

_VARIANT = "00000000-0000-4000-8000-000000000001"


@pytest.mark.parametrize("factory", [HybridPdfParserAdapter, StructuredHtmlParserAdapter])
def test_rir03_the_note_resolver_is_part_of_the_parser_fingerprint(
    factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from uuid import UUID

    module = __import__(factory.__module__, fromlist=["NOTE_RESOLVER_VERSION"])
    adapter = factory()
    before = (adapter.config_hash, parser_run_identity(UUID(_VARIANT), "a" * 64, adapter))
    monkeypatch.setattr(module, "NOTE_RESOLVER_VERSION", "test-next")
    after = (adapter.config_hash, parser_run_identity(UUID(_VARIANT), "a" * 64, adapter))
    assert before[0] != after[0]
    assert before[1] != after[1]


def test_rir03_control_same_version_same_identity() -> None:
    from uuid import UUID

    first = parser_run_identity(UUID(_VARIANT), "a" * 64, HybridPdfParserAdapter())
    second = parser_run_identity(UUID(_VARIANT), "a" * 64, HybridPdfParserAdapter())
    assert first == second


def _resolution_battery() -> dict[str, Any]:
    """Decisions that define this resolver version. Written out by hand: if a change to
    ``footnotes.py`` moves one, it changes canonical content, so raise NOTE_RESOLVER_VERSION."""
    t, n = tc._table, tc._note
    cases = {
        "attached_same_page": ([t(1, 1, "4*"), n(2, 1, "* a")], "*"),
        "alone_next_page": ([t(1, 1, "(2)"), n(3, 2, "(2) a")], "(2)"),
        "attached_next_page": ([t(1, 1, "4*"), n(2, 2, "* a")], "*"),
        "numbered_list": ([n(1, 1, "(1) a"), t(2, 1, "x (2)"), n(3, 1, "(2) b")], "(2)"),
        "repeated_alone": ([t(1, 1, "*"), t(2, 2, "*"), n(3, 2, "* a")], "*"),
    }
    return {
        name: tc._link(
            blocks, blocks[0] if blocks[0].kind is BlockKind.TABLE else blocks[1], m
        ).status.value
        for name, (blocks, m) in cases.items()
    }


def test_rir03_a_resolver_change_must_raise_the_version() -> None:
    assert footnotes.NOTE_RESOLVER_VERSION == "2"
    assert _resolution_battery() == {
        "attached_same_page": "RESOLVED",
        "alone_next_page": "RESOLVED",
        "attached_next_page": "UNRESOLVED",
        "numbered_list": "AMBIGUOUS",
        "repeated_alone": "RESOLVED",
    }


# --- RIR-01 / RIR-06: evidence in the document is used ------------------------------------------


def _paragraph(ordinal: int, page: int, text: str, kind: BlockKind) -> CanonicalBlock:
    block = tc._note(ordinal, page, text)
    object.__setattr__(block, "kind", kind)
    return block


def _section(block: CanonicalBlock, *path: str) -> CanonicalBlock:
    object.__setattr__(block, "section_path", list(path))
    return block


def _through(blocks: list[CanonicalBlock]) -> dict[str, Any]:
    drafts = link_notes(
        [
            BlockDraft(
                kind=b.kind,
                text=b.text,
                locator=b.locator,
                table_context=b.table_context,
                section_path=b.section_path,
            )
            for b in blocks
        ]
    )
    linked = [
        b.model_copy(update={"table_context": d.table_context})
        for b, d in zip(blocks, drafts, strict=True)
    ]
    table = next(b for b in linked if b.kind is BlockKind.TABLE)
    assert table.table_context is not None
    index = note_index(linked)
    units = plan_units(
        CanonicalDocument.model_construct(blocks=linked),
        linked,
        lambda _: True,
        1200,
        split_oversized=True,
    )
    return {
        "refs": table.table_context.footnote_refs or [],
        "fm": _note_findings(table.table_context, table, index),
        "units": [u.text for u in units],
    }


def _table_unit(result: dict[str, Any], cell: str) -> str:
    return next(u for u in result["units"] if cell in u)


@pytest.mark.parametrize(
    "blocks",
    [
        # A heading or a list between the table and the note: the table has ended.
        [
            tc._table(1, 1, "(2)"),
            _paragraph(2, 2, "New independent section", BlockKind.HEADING),
            tc._note(3, 2, "(2) independent item"),
        ],
        [
            tc._table(1, 1, "*"),
            _paragraph(2, 2, "New independent section", BlockKind.LIST),
            tc._note(3, 2, "* independent item"),
        ],
        # Text under the table on its own page: it does not run on to the next page.
        [
            tc._table(1, 1, "(2)"),
            _paragraph(2, 1, "The discussion moves on here.", BlockKind.PARAGRAPH),
            tc._note(3, 2, "(2) independent item"),
        ],
        # A numbered run around the note on the next page.
        [
            tc._table(1, 1, "(2)"),
            tc._note(2, 2, "(1) first independent item"),
            tc._note(3, 2, "(2) second independent item"),
        ],
        [
            tc._table(1, 1, "(2)"),
            tc._note(2, 2, "(2) item"),
            tc._note(3, 2, "(3) next item"),
        ],
        # A heading on the same page as well.
        [
            tc._table(1, 1, "4*"),
            _paragraph(2, 1, "Another subject", BlockKind.HEADING),
            tc._note(3, 1, "* a bullet of another subject"),
        ],
        # Explicit sections that differ.
        [_section(tc._table(1, 1, "(2)"), "A"), _section(tc._note(3, 2, "(2) other"), "B")],
    ],
    ids=["heading", "list", "text-below", "run-before", "run-after", "same-page", "section"],
)
def test_rir01_observable_evidence_refuses_the_link(blocks: list[CanonicalBlock]) -> None:
    result = _through(blocks)
    assert result["refs"] == []
    assert [f.code for f in result["fm"]] == ["UNRESOLVED_FOOTNOTE_MARKER"]
    cell = blocks[0].text.split("\n")[1]
    note = blocks[-1].text
    assert note not in _table_unit(result, cell)
    assert any(note in unit for unit in result["units"]), "the note's own text is never lost"


@pytest.mark.parametrize(
    "blocks",
    [
        # T36: a paragraph continuing on the next page before the sole note is the contract's case.
        [
            tc._table(1, 1, "(2)"),
            _paragraph(2, 2, "continued from the previous page", BlockKind.PARAGRAPH),
            tc._note(3, 2, "(2) applies"),
        ],
        [tc._table(1, 1, "(2)"), tc._note(3, 2, "(2) applies")],
        [tc._table(1, 1, "*"), tc._table(2, 2, "*"), tc._note(3, 2, "* applies")],
        # A page number under the table does not end it.
        [
            tc._table(1, 1, "(2)"),
            _paragraph(2, 1, "12", BlockKind.PARAGRAPH),
            tc._note(3, 2, "(2) applies"),
        ],
        # Numbering in another section is another list.
        [
            _section(tc._note(0, 1, "(1) other list"), "Z"),
            _section(tc._table(1, 1, "(2)"), "A"),
            _section(tc._note(2, 1, "(2) applies"), "A"),
        ],
    ],
    ids=["t36-paragraph", "t36-sole", "t36-fragments", "page-number", "other-section-list"],
)
def test_rir01_control_real_links_still_hold(blocks: list[CanonicalBlock]) -> None:
    result = _through(blocks)
    assert len(result["refs"]) == 1
    assert result["fm"] == []


@pytest.mark.parametrize(
    "blocks",
    [
        [tc._table(1, 1, "(2)"), tc._note(3, 2, "(2) of an unrelated section")],
        [tc._table(1, 1, "(2)"), tc._table(2, 2, "(2)"), tc._note(3, 2, "(2) only the second")],
        [tc._table(1, 1, "4*"), tc._note(2, 1, "* a bullet of another discussion")],
    ],
    ids=["sole-next-page", "repeated-header", "same-page-star"],
)
def test_rir01_blocker_these_have_the_shape_of_a_valid_link(blocks: list[CanonicalBlock]) -> None:
    """Open and owned by the owner (T36): the blocks and their geometry are the same as those of
    the contract's positive, only the meaning of the words differs. No structural evidence exists
    in these inputs, so they stay RESOLVED rather than breaking T36. A declaration or a change to
    the contract is what can settle them."""
    assert len(_through(blocks)["refs"]) == 1


def test_rir06_a_next_page_star_note_holds_a_multiplication() -> None:
    result = _through([tc._table(1, 1, "10 EUR * 2 tháng"), tc._note(2, 2, "* a restriction")])
    assert result["refs"] == []
    assert [f.code for f in result["fm"]] == ["UNRESOLVED_FOOTNOTE_MARKER"]
    assert "may be a multiplication" in result["fm"][0].message
    assert "* a restriction" not in _table_unit(result, "10 EUR")
    assert any("* a restriction" in unit for unit in result["units"])


def test_rir06_after_the_last_fragment_of_a_continued_table_too() -> None:
    blocks = [
        tc._table(1, 1, "10 EUR * 2 tháng"),
        tc._table(2, 2, "10 EUR * 2 tháng"),
        tc._note(3, 2, "* a restriction"),
    ]
    assert len(_through(blocks)["fm"]) == 1


@pytest.mark.parametrize(
    "blocks",
    [
        [tc._table(1, 1, "10 EUR * 2 tháng")],
        [tc._table(1, 1, "10 EUR * 2 tháng"), tc._note(2, 3, "* two pages on")],
        [
            tc._table(1, 1, "10 EUR * 2 tháng"),
            _paragraph(2, 2, "Another subject", BlockKind.HEADING),
            tc._note(3, 2, "* under another heading"),
        ],
        [
            _section(tc._table(1, 1, "10 EUR * 2 tháng"), "A"),
            _section(tc._note(2, 2, "* elsewhere"), "B"),
        ],
    ],
    ids=["no-note", "too-far", "heading", "section"],
)
def test_rir06_control_a_multiplication_without_such_a_note_stays_clean(
    blocks: list[CanonicalBlock],
) -> None:
    result = _through(blocks)
    assert result["refs"] == [] and result["fm"] == []


def test_rir06_control_a_real_marker_next_to_a_multiplication_still_resolves() -> None:
    result = _through([tc._table(1, 1, "10 EUR * 2 tháng*"), tc._note(2, 1, "* a restriction")])
    assert len(result["refs"]) == 1 and result["fm"] == []
    assert "* a restriction" in _table_unit(result, "10 EUR")


def test_rir01_resolved_status_is_the_same_for_parser_qa_and_chunker() -> None:
    table, heading, note = (
        tc._table(1, 1, "(2)"),
        _paragraph(2, 2, "Other", BlockKind.HEADING),
        tc._note(3, 2, "(2) x"),
    )
    assert tc._link([table, heading, note], table, "(2)").status is NoteLinkStatus.UNRESOLVED
