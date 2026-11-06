"""Regression from the independent review's counterexamples (CX-001..CX-012). Synthetic only.

Each test states the counterexample and the controls that keep the fix from going too far.
"""

from __future__ import annotations

import base64
import hashlib
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from sarag.adapters.parsers.html_tables import StructuredHtmlParserAdapter
from sarag.adapters.parsers.pdf import _unverified_tables
from sarag.adapters.parsers.pdf_hybrid import (
    _invisible_fills,
    _note_or_table,
    _rows_without_a_rule,
)
from sarag.adapters.parsers.table_detection_v2 import detect_shadow, margin_rail_words
from sarag.app.bootstrap import wire_baseline_retrieval
from sarag.app.corpus import (
    CHUNK_CONFIG,
    GOLD_ZIP,
    build_corpus_index,
    candidate_manifest,
    corpus_build_config,
    load_corpus,
)
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.locators import BBox, HtmlLocator, PdfLocator
from sarag.domain.index.builds import VersionedModelSpec
from sarag.domain.index.chunking import StructureAwareChunker, plan_units
from sarag.domain.index.release import (
    CandidateRelease,
    ReleaseSignature,
    ReleaseStatus,
    SignedReleaseAuthority,
    SignerRole,
    TrustedKey,
    signature_payload,
    verify_release,
)
from sarag.domain.knowledge.contacts import mask_for_embedding, record_for
from sarag.domain.knowledge.footnotes import NoteIndex, NoteLinkStatus, Site, cell_markers
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalBlock,
    CanonicalDocument,
    GridDimensions,
    TableCellSpec,
    TableContextSpec,
    TableGeometry,
)
from sarag.domain.knowledge.ports import BlockDraft
from sarag.domain.knowledge.table_structure import (
    HEADERLESS_CODE,
    INFERRED_HEADER_CODE,
    LayoutType,
    ReviewStatus,
    TableDeclaration,
    apply_declarations,
    normalize_table,
    table_fingerprint,
)

NOW = datetime(2026, 11, 4, tzinfo=UTC)
SHA = "a" * 64


# --- CX-001: one key cannot be both signers -------------------------------------------------


def _public_b64(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def _signed(
    private: Ed25519PrivateKey, key: TrustedKey, release: CandidateRelease
) -> ReleaseSignature:
    payload = signature_payload(release, key.role, key.signer_id, key.key_id, NOW)
    return ReleaseSignature(
        role=key.role,
        signer_id=key.signer_id,
        key_id=key.key_id,
        signature_b64=base64.b64encode(private.sign(payload)).decode(),
        signed_at=NOW,
    )


def _release() -> CandidateRelease:
    return CandidateRelease(
        manifest_id="1" * 64,
        build_config_hash="2" * 64,
        corpus_snapshot="SYNTHETIC",
        corpus_root_sha256="3" * 64,
        policy_version="1",
    )


@pytest.mark.parametrize("spelling", ["same", "newline"])
def test_cx001_two_key_ids_for_one_public_key_are_rejected(spelling: str) -> None:
    private = Ed25519PrivateKey.generate()
    public = _public_b64(private)
    alias = public if spelling == "same" else f"{public}\n"
    owner = TrustedKey(key_id="k1", signer_id="owner", role=SignerRole.OWNER, public_key_b64=public)
    steward = TrustedKey(
        key_id="k2", signer_id="steward", role=SignerRole.STEWARD, public_key_b64=alias
    )
    release = _release()
    verdict = verify_release(
        release,
        [_signed(private, owner, release), _signed(private, steward, release)],
        [owner, steward],
    )
    assert verdict.status is ReleaseStatus.REJECTED


def test_cx001_control_two_real_keys_still_verify() -> None:
    first, second = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    owner = TrustedKey(
        key_id="k1", signer_id="owner", role=SignerRole.OWNER, public_key_b64=_public_b64(first)
    )
    steward = TrustedKey(
        key_id="k2",
        signer_id="steward",
        role=SignerRole.STEWARD,
        public_key_b64=_public_b64(second),
    )
    release = _release()
    verdict = verify_release(
        release,
        [_signed(first, owner, release), _signed(second, steward, release)],
        [owner, steward],
    )
    assert verdict.status is ReleaseStatus.SIGNED


# --- CX-002: a wrapped row without a visible rule is one row --------------------------------


def _rect(x0: float, top: float, x1: float, bottom: float, colour: Any) -> dict[str, Any]:
    return {
        "object_type": "rect",
        "x0": x0,
        "top": top,
        "x1": x1,
        "bottom": bottom,
        "fill": True,
        "stroke": False,
        "non_stroking_color": colour,
    }


def test_cx002_a_fill_is_invisible_only_on_its_own_colour() -> None:
    white_on_page = _rect(0, 0, 10, 10, 1.0)
    panel = _rect(0, 20, 100, 100, (0.8, 0.9, 1.0))
    white_on_panel = _rect(10, 30, 20, 40, (1.0, 1.0, 1.0))
    grey = _rect(0, 200, 100, 300, 0.933)
    grey_on_grey = _rect(10, 210, 90, 220, (0.933,))
    pattern = _rect(0, 400, 10, 410, ["Pattern1"])
    rects = [white_on_page, panel, white_on_panel, grey, grey_on_grey, pattern]
    invisible = _invisible_fills(rects)
    assert id(white_on_page) in invisible and id(grey_on_grey) in invisible
    assert id(white_on_panel) not in invisible, "a white cell on a coloured panel is a real edge"
    assert id(panel) not in invisible and id(pattern) not in invisible


def _sao_tome_draft() -> BlockDraft:
    cells = [
        TableCellSpec(row_index=0, col_index=0, text="Country"),
        TableCellSpec(row_index=0, col_index=1, text="Students"),
        TableCellSpec(row_index=0, col_index=2, text="Staff"),
        TableCellSpec(row_index=1, col_index=0, text="Ruritania and"),
        TableCellSpec(row_index=1, col_index=1, text="2* (1 for Priority"),
        TableCellSpec(row_index=1, col_index=2, rowspan=2, text="2"),
        TableCellSpec(row_index=2, col_index=0, text="Elbonia"),
        TableCellSpec(row_index=2, col_index=1, text="applicants)"),
        TableCellSpec(row_index=3, col_index=0, text="Freedonia"),
        TableCellSpec(row_index=3, col_index=1, text=""),
        TableCellSpec(row_index=3, col_index=2, text=""),
    ]
    locator = PdfLocator(page=6, bbox=BBox(x0=58, top=100, x1=300, bottom=200))
    context = TableContextSpec(
        table_id="t",
        origin_locator=locator,
        grid_dimensions=GridDimensions(rows=4, cols=3),
        cells=cells,
    )
    return BlockDraft(
        kind=BlockKind.TABLE,
        text="",
        locator=locator,
        table_context=context,
        table_geometry=TableGeometry(
            page=6, row_edges=[100, 120, 140, 160, 200], col_edges=[58, 140, 250, 300]
        ),
    )


def test_cx002_wrapped_row_joins_and_keeps_every_value_once() -> None:
    joined = normalize_table(_sao_tome_draft(), 1, 0, continued=frozenset({2}))
    table = joined.table_context
    assert table is not None and table.grid_dimensions.rows == 3
    row = {c.col_index: c for c in table.cells if c.row_index == 1}
    assert row[0].text == "Ruritania and Elbonia"
    assert row[1].text == "2* (1 for Priority applicants)"
    assert row[2].text == "2" and row[2].rowspan == 1
    assert [c.text for c in row[1].col_header_refs] == ["Students"]
    assert [c.text for c in row[2].col_header_refs] == ["Staff"]
    assert joined.text.count("Ruritania and Elbonia") == 1
    assert joined.text.split("\n")[1] == (
        "Ruritania and Elbonia | 2* (1 for Priority applicants) | 2"
    )
    # geometry of the whole visual row, and of its neighbours, is kept
    assert joined.table_geometry is not None
    assert joined.table_geometry.row_edges == [100, 120, 160, 200]


def test_cx002_control_a_visible_rule_keeps_rows_apart() -> None:
    """Without proof of a missing rule, two texts in one column stay two rows."""
    kept = normalize_table(_sao_tome_draft(), 1, 0)
    assert kept.table_context is not None and kept.table_context.grid_dimensions.rows == 4


def test_cx002_rule_detection_uses_visible_edges_only() -> None:
    draft = _sao_tome_draft()
    invisible_line = _rect(60, 139, 130, 141, 1.0)
    visible = [
        _rect(58, 119, 300, 121, (0.1, 0.4, 0.7)),
        _rect(58, 159, 300, 161, (0.1, 0.4, 0.7)),
    ]
    page = SimpleNamespace(rects=[invisible_line, *visible], lines=[])
    assert _rows_without_a_rule(page, draft, 0.0, 0.0) == frozenset({2})
    page = SimpleNamespace(rects=[_rect(58, 139, 300, 141, (0.1, 0.4, 0.7)), *visible], lines=[])
    assert _rows_without_a_rule(page, draft, 0.0, 0.0) == frozenset()


def test_cx002_a_one_row_marker_box_is_a_note_and_a_data_row_is_not() -> None:
    locator = PdfLocator(page=6, bbox=BBox(x0=58, top=559, x1=540, bottom=605))

    def one_row(*texts: str) -> BlockDraft:
        cells = [TableCellSpec(row_index=0, col_index=i, text=t) for i, t in enumerate(texts)]
        context = TableContextSpec(
            table_id="t",
            origin_locator=locator,
            grid_dimensions=GridDimensions(rows=1, cols=len(texts)),
            cells=cells,
        )
        return BlockDraft(kind=BlockKind.TABLE, text="", locator=locator, table_context=context)

    note = _note_or_table(one_row("*", "one of two seats is reserved", ""))
    assert note.kind is BlockKind.FOOTNOTE and note.text == "* one of two seats is reserved"
    assert note.locator == locator
    assert _note_or_table(one_row("Fee", "USD 100", "")).kind is BlockKind.TABLE


def test_cx002_marker_resolves_to_the_note_on_its_own_page() -> None:
    notes = [
        ("*", Site(3, 3), "page 3 note"),
        ("*", Site(40, 6), "page 6 note"),
        ("(1)", Site(5, 3), "one"),
    ]
    tables = [Site(1, 3), Site(38, 6), Site(99, 7)]
    index = NoteIndex(notes, tables)
    assert index.resolve("*", Site(38, 6)).note == "page 6 note"
    assert index.resolve("*", Site(1, 3)).note == "page 3 note"
    assert index.resolve("*", Site(99, 7)).status is NoteLinkStatus.UNRESOLVED
    assert index.resolve("*", Site(99, 7)).note is None
    assert index.resolve("**", Site(1, 3)).status is NoteLinkStatus.UNRESOLVED


# --- CX-003 / CX-004: notes survive and the limit holds ------------------------------------


def _document(blocks: list[CanonicalBlock]) -> CanonicalDocument:
    for ordinal, block in enumerate(blocks):
        object.__setattr__(block, "ordinal", ordinal)
    return CanonicalDocument.model_construct(blocks=blocks)


def _block(kind: BlockKind, text: str, path: str = "/p[1]", **extra: Any) -> CanonicalBlock:
    return CanonicalBlock.model_construct(
        block_id=hashlib.sha256(text.encode()).hexdigest(),
        kind=kind,
        text=text,
        locator=HtmlLocator(element_path=path, capture_ref="x"),
        section_path=None,
        table_context=None,
        table_geometry=None,
        **extra,
    )


def _table_with_note(html_rows: str, note: str) -> list[CanonicalBlock]:
    html = f"<table>{html_rows}</table><p>{note}</p>"
    data = f"<!doctype html><html><body>{html}</body></html>".encode()
    extraction = StructuredHtmlParserAdapter().extract(data, capture_ref="t")
    drafted = next(b for b in extraction.blocks if b.kind is BlockKind.TABLE)
    assert drafted.table_context is not None
    note_locator = HtmlLocator(element_path="/note[1]", capture_ref="x")
    table = _block(BlockKind.TABLE, drafted.text, "/table[1]")
    object.__setattr__(
        table,
        "table_context",
        drafted.table_context.model_copy(update={"footnote_refs": [note_locator]}),
    )
    foot = _block(BlockKind.FOOTNOTE, note, "/note[1]")
    object.__setattr__(foot, "locator", note_locator)
    return [table, foot]


@pytest.mark.parametrize("split", [False, True])
def test_cx003_header_only_table_keeps_its_linked_note(split: bool) -> None:
    blocks = _table_with_note(
        "<tr><th>Only (1)</th><th>Header</th><th>Row</th></tr>",
        "(1) mandatory eligibility exception",
    )
    units = plan_units(_document(blocks), blocks, lambda _: True, 1200, split_oversized=split)
    assert len(units) == 1
    assert "Only (1)" in units[0].text
    assert "(1) mandatory eligibility exception" in units[0].text
    assert blocks[1].locator in units[0].locators
    assert blocks[1] in units[0].blocks


def test_cx003_control_a_note_outside_the_allowlist_still_refuses() -> None:
    blocks = _table_with_note(
        "<tr><th>Only (1)</th><th>Header</th><th>Row</th></tr>", "(1) exception"
    )
    with pytest.raises(ContractError) as refused:
        plan_units(
            _document(blocks),
            blocks[:1],
            lambda loc: loc == blocks[0].locator,
            1200,
            split_oversized=True,
        )
    assert refused.value.code is ErrorCode.CRITICAL_CONTENT_LOSS


def test_cx003_a_note_on_a_header_cell_reaches_the_row_units() -> None:
    """Same loss through another door: the marker sits in a header of a table with data rows."""
    blocks = _table_with_note(
        "<tr><th>Fee (1)</th><th>Amount</th><th>Due</th></tr>"
        "<tr><td>A</td><td>1</td><td>2</td></tr>",
        "(1) waived for exchange students",
    )
    units = plan_units(_document(blocks), blocks, lambda _: True, 1200, split_oversized=True)
    assert any("(1) waived for exchange students" in u.text for u in units)


def test_cx004_long_note_does_not_exceed_the_limit_and_stays_linked() -> None:
    note = "(1) " + " ".join(f"Condition {i} applies to this row." for i in range(55))
    blocks = _table_with_note(
        "<tr><th>Key</th><th>Value</th><th>Other</th></tr>"
        "<tr><td>row (1)</td><td>short</td><td>x</td></tr>",
        note,
    )
    assert len(note) > 1500
    units = plan_units(_document(blocks), blocks, lambda _: True, 600, split_oversized=True)
    assert all(len(u.text) <= 600 for u in units)
    rows = [u for u in units if u.parts and u.parts[0].row_start is not None]
    pieces = [u for u in units if u.parts and u.parts[0].block_id == blocks[1].block_id]
    assert rows and pieces
    assert all("row (1)" in u.text and blocks[1].locator in u.locators for u in rows)
    assert all(u.parts[0].part_count == len(pieces) for u in pieces)  # type: ignore[index]
    rebuilt = [note[u.parts[0].char_start : u.parts[0].char_end] for u in pieces]  # type: ignore[index]
    assert rebuilt == [u.text for u in pieces]
    assert " ".join(rebuilt).split() == note.split()
    assert all(blocks[0] in u.blocks and blocks[0].locator in u.locators for u in pieces)


def test_cx004_short_note_stays_inside_the_row_piece() -> None:
    long_cell = " ".join(f"Clause {i} applies." for i in range(120))
    blocks = _table_with_note(
        "<tr><th>Key</th><th>Value</th><th>Other</th></tr>"
        f"<tr><td>row (1)</td><td>{long_cell}</td><td>x</td></tr>",
        "(1) short note",
    )
    units = plan_units(_document(blocks), blocks, lambda _: True, 600, split_oversized=True)
    assert all(len(u.text) <= 600 for u in units)
    assert not [u for u in units if u.parts and u.parts[0].block_id == blocks[1].block_id]
    assert "(1) short note" in next(u.text for u in units if "row (1)" in u.text)


def test_cx004_a_word_longer_than_the_limit_is_refused_not_silently_exceeded() -> None:
    block = _block(BlockKind.PARAGRAPH, "x" * 700)
    with pytest.raises(ContractError) as refused:
        plan_units(_document([block]), [block], lambda _: True, 600, split_oversized=True)
    assert refused.value.code is ErrorCode.CHUNK_CONFIG_INVALID


# --- CX-005: v2 must not clear a real table (shadow only) -----------------------------------


def _word(text: str, x0: float, top: float, width: float | None = None) -> dict[str, Any]:
    x1 = x0 + (width if width is not None else 6.0 * len(text))
    return {"text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + 10}


def _grid(
    rows: list[list[tuple[str, float]]], first_top: float = 100.0, step: float = 15.0
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    lines, words = [], []
    for index, row in enumerate(rows):
        top = first_top + index * step
        row_words = [_word(text, x, top) for text, x in row]
        words += row_words
        lines.append(
            {
                "text": " ".join(w["text"] for w in row_words),
                "x0": row_words[0]["x0"],
                "x1": row_words[-1]["x1"],
                "top": top,
                "bottom": top + 10,
            }
        )
    return lines, words


def _both(rows: list[list[tuple[str, float]]], **grid: Any) -> tuple[int, int]:
    lines, words = _grid(rows, **grid)
    v1 = _unverified_tables(1, lines, words, set())
    v2 = detect_shadow(1, lines, words, set(), 600.0, 800.0).findings
    return len(v1), len(v2)


def test_cx005_categorical_label_table_stays_flagged() -> None:
    """The reviewer's stress control: A./B./C. at x100, 10/11/12 at x200."""
    rows = [
        [("A.", 100.0), ("10", 200.0)],
        [("B.", 100.0), ("11", 200.0)],
        [("C.", 100.0), ("12", 200.0)],
    ]
    assert _both(rows) == (1, 1)


def test_cx005_numbered_table_stays_flagged() -> None:
    rows = [[("1.", 100.0), ("Fee", 200.0)], [("2.", 100.0), ("Tax", 200.0)]]
    assert _both(rows) == (1, 1)


def test_cx005_controls_lists_are_still_cleared() -> None:
    bullets = [[("•", 100.0), ("First", 200.0)], [("•", 100.0), ("Second", 200.0)]]
    assert _both(bullets) == (1, 0)
    sentence = [
        ("Students", 200.0),
        ("must", 260.0),
        ("send", 300.0),
        ("the", 340.0),
        ("form", 370.0),
    ]
    numbered = [[("1.", 100.0), *sentence], [("2.", 100.0), *sentence]]
    lines, words = _grid(numbered)
    kept = detect_shadow(1, lines, words, set(), 600.0, 800.0)
    assert kept.removed["LIST_MARKER"] == 2


def test_cx005_numbers_or_spaced_rows_at_the_edge_are_not_a_rail() -> None:
    numbers = [_word(str(i + 10), 545.0, 100.0 + i * 15, 10.0) for i in range(12)]
    assert margin_rail_words(numbers, 600, 800) == []
    spaced = [_word("Yes", 545.0, 100.0 + i * 16, 10.0) for i in range(12)]
    assert margin_rail_words(spaced, 600, 800) == [], "table rows have gaps; rotated letters do not"
    rail = [
        {"text": "A", "x0": 18.0, "x1": 25.0, "top": 100.0 + i * 5, "bottom": 104.2 + i * 5}
        for i in range(40)
    ]
    assert len(margin_rail_words(rail, 600, 800)) == 40


def test_cx005_dot_leader_rule_only_takes_contents_lines() -> None:
    contents = [
        {
            "text": f"Chapter {i} ............ {i * 4}",
            "x0": 100.0,
            "x1": 400.0,
            "top": 100.0 + i * 15,
            "bottom": 110.0 + i * 15,
        }
        for i in range(1, 4)
    ]
    heading = {"text": "Contents", "x0": 100.0, "x1": 200.0, "top": 90.0, "bottom": 100.0}
    assert (
        detect_shadow(1, [heading, *contents], [], set(), 600.0, 800.0).removed["DOT_LEADER"] == 3
    )
    cell = {
        "text": "Fee ........ USD total",
        "x0": 100.0,
        "x1": 400.0,
        "top": 100.0,
        "bottom": 110.0,
    }
    assert detect_shadow(1, [cell], [], set(), 600.0, 800.0).removed["DOT_LEADER"] == 0


def test_cx005_production_still_does_not_import_the_shadow_detector() -> None:
    src = Path(__file__).resolve().parents[1] / "src" / "sarag"
    users = [
        p.name
        for p in src.rglob("*.py")
        if "table_detection_v2" in p.read_text("utf-8") and p.name != "table_detection_v2.py"
    ]
    assert users == []


# --- CX-006: a timeline has no header --------------------------------------------------------

TIMELINE = (
    "<table><tr><td rowspan='2'>All</td><td>01/2026</td><td>Open</td></tr>"
    "<tr><td>15/5/2026</td><td>Deadline</td></tr>"
    "<tr><td>Invited</td><td>8/2026</td><td>Interview</td></tr>"
    "<tr><td>Chosen</td><td>11/2026-3/2027</td><td>Apply</td></tr></table>"
)


def _extract(table: str) -> tuple[Any, list[Any]]:
    data = f"<!doctype html><html><body>{table}</body></html>".encode()
    extraction = StructuredHtmlParserAdapter().extract(data, capture_ref="t")
    return next(b for b in extraction.blocks if b.kind is BlockKind.TABLE), extraction.findings


def test_cx006_first_record_is_not_used_as_a_header() -> None:
    block, findings = _extract(TIMELINE)
    context = block.table_context
    assert not any(context.column_header_paths)
    codes = {f.code for f in findings}
    assert HEADERLESS_CODE in codes and INFERRED_HEADER_CODE not in codes
    assert all(not c.col_header_refs for c in context.cells)


@pytest.mark.parametrize(
    "table",
    [
        "<table><tr><td>Item</td><td>2025</td><td>2026</td></tr>"
        "<tr><td>Fee</td><td>10</td><td>20</td></tr><tr><td>Tax</td><td>1</td><td>2</td></tr></table>",
        "<table><tr><td>Item</td><td>01/2026</td><td>02/2026</td></tr>"
        "<tr><td>Fee</td><td>10</td><td>20</td></tr><tr><td>Tax</td><td>1</td><td>2</td></tr></table>",
        "<table><tr><td>Round</td><td>Date</td><td>Note</td></tr>"
        "<tr><td>A</td><td>01/2026</td><td>x</td></tr><tr><td>B</td><td>02/2026</td><td>y</td></tr></table>",
    ],
)
def test_cx006_controls_real_header_rows_stay_inferred(table: str) -> None:
    block, findings = _extract(table)
    assert any(block.table_context.column_header_paths)
    assert INFERRED_HEADER_CODE in {f.code for f in findings}


def test_cx006_records_declaration_reads_each_row_with_its_merged_label() -> None:
    data = f"<!doctype html><html><body>{TIMELINE}</body></html>".encode()
    adapter = StructuredHtmlParserAdapter()
    plain = adapter.extract(data, capture_ref="t")
    table = next(b for b in plain.blocks if b.kind is BlockKind.TABLE)
    assert isinstance(table.locator, HtmlLocator) and table.table_context is not None
    declaration = TableDeclaration(
        source_id="DOC-001",
        source_sha256=hashlib.sha256(data).hexdigest(),
        parser_id=adapter.parser_id,
        parser_version=adapter.parser_version,
        element_path=table.locator.element_path,
        table_fingerprint=table_fingerprint(table.table_context, None),
        header_row_count=0,
        label_column=None,
        layout_type=LayoutType.RECORDS,
        evidence_ref="evidence/x.png",
        evidence_sha256=SHA,
        rationale="synthetic",
        status=ReviewStatus.APPROVED,
        reviewer_id="synthetic-reviewer",
        approved_at=NOW,
    )
    applied = apply_declarations(
        plain,
        [declaration],
        raw_sha256=declaration.source_sha256,
        parser_id=adapter.parser_id,
        parser_version=adapter.parser_version,
    )
    texts = [b.text for b in applied.blocks if b.kind is BlockKind.PARAGRAPH]
    assert texts[:2] == ["All | 01/2026 | Open", "All | 15/5/2026 | Deadline"]
    assert HEADERLESS_CODE not in {f.code for f in applied.findings}


def test_cx006_records_declaration_needs_no_header_and_a_real_reviewer() -> None:
    base: dict[str, Any] = {
        "source_id": "DOC-001",
        "source_sha256": SHA,
        "parser_id": "p",
        "parser_version": "1",
        "element_path": "/table[1]",
        "table_fingerprint": SHA,
        "label_column": None,
        "layout_type": LayoutType.RECORDS,
        "evidence_ref": "e",
        "evidence_sha256": SHA,
        "rationale": "r",
    }
    with pytest.raises(ValueError, match="no header rows"):
        TableDeclaration(**base, header_row_count=1)
    assert TableDeclaration(**base, header_row_count=0).status is ReviewStatus.PROPOSED
    with pytest.raises(ValueError, match="reviewer_id"):
        TableDeclaration(**base, header_row_count=0, status=ReviewStatus.APPROVED)


# --- CX-009: multiplication is not a footnote marker -----------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Phí: 500 EUR/tháng * 04 tháng", []),
        ("Phí: 500 EUR/tháng * 3 tháng", []),
        ("2* (1 for Priority applicants)", ["*"]),
        ("* 3 places remain", ["*"]),
        ("Tuition * 2026", ["*"]),
        ("10 * ", ["*"]),
        ("5*3", ["*"]),
        ("500 EUR/tháng * 04 tháng and 2 more*", ["*"]),
        ("Fee (1) 500 EUR * 2 tháng", ["(1)"]),
        ("Fee (1) * 2 tháng", ["(1)", "*"]),
        ("2 * 1 for Priority Applicants", ["*"]),
        ("2 *\n1 for Priority Applicants", ["*"]),
        ("5 places * 1 reserved", ["*"]),
        ("12 * 2 tháng", ["*"]),
        ("10 (2) * 3 (4)", ["(2)", "(4)", "*"]),
        ("**", ["**"]),
    ],
)
def test_cx009_marker_rule(text: str, expected: list[str]) -> None:
    assert cell_markers(text) == expected


# --- CX-012: masking is enforced where the corpus build is composed ----------------------------


class _Spy:
    """A provider double that records everything sent to the model."""

    def __init__(self) -> None:
        self.seen: list[str] = []
        self.spec = VersionedModelSpec(model_id="spy", revision="1", dimension=2)
        self.backend = "TEST_DOUBLE"

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.seen += texts
        return [[1.0, 0.0] for _ in texts]


CONTACT_PAGE = (
    b"<!doctype html><html><body><p>Applications go to first.last@example.edu before 1 May.</p>"
    b"<p>Questions: international@example.edu or the office.</p></body></html>"
)


def _one_source_dataset(tmp_path: Path, html: bytes) -> Path:
    digest = hashlib.sha256(html).hexdigest()
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "DOC-001__x.html").write_bytes(html)
    (tmp_path / "derived").mkdir()
    meta = {
        "sha256": digest,
        "issuer": "SYNTHETIC",
        "original_url": "https://example.invalid/x",
        "program_id": "P",
        "cycle": "C",
    }
    (tmp_path / "derived" / "source_metadata.json").write_text(
        json.dumps({"DOC-001": meta}), "utf-8"
    )
    record = {"source_id": "DOC-001", "sha256": digest, "local_path": "sources/DOC-001__x.html"}
    (tmp_path / "DATASET_VERSION.json").write_text(json.dumps({"sources": [record]}), "utf-8")
    (tmp_path / GOLD_ZIP).parent.mkdir(parents=True)
    with zipfile.ZipFile(tmp_path / GOLD_ZIP, "w") as package:
        row = {"source_id": "DOC-001", "sha256": digest, "mime": "text/html"}
        package.writestr("corpus_manifest60.jsonl", json.dumps(row))
    return tmp_path


def _signed_authority(corpus: Any, config_hash: str) -> tuple[SignedReleaseAuthority, Any, str]:
    """Synthetic keys in memory, only for this test: nothing here touches real data or keys."""
    results = {e.source_id: corpus.ingest(e) for e in corpus.entries}
    assert all(r.indexable for r in results.values())
    manifest, release = candidate_manifest(corpus, results, build_config_hash=config_hash)
    first, second = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    owner = TrustedKey(
        key_id="k1",
        signer_id="synthetic-owner",
        role=SignerRole.OWNER,
        public_key_b64=_public_b64(first),
    )
    steward = TrustedKey(
        key_id="k2",
        signer_id="synthetic-steward",
        role=SignerRole.STEWARD,
        public_key_b64=_public_b64(second),
    )
    authority = SignedReleaseAuthority(
        [(release, manifest, [_signed(first, owner, release), _signed(second, steward, release)])],
        [owner, steward],
        policy_version=release.policy_version,
        reviewed_at=NOW,
    )
    return authority, manifest, release.release_id


def test_cx012_corpus_build_masks_every_address_before_the_provider(tmp_path: Path) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    config = corpus_build_config(spy)  # type: ignore[arg-type]
    authority, manifest, release_id = _signed_authority(corpus, config.config_hash)

    _, build = build_corpus_index(corpus, spy, authority, manifest, release_id)  # type: ignore[arg-type]

    assert build.status.value == "VALIDATED"
    assert spy.seen, "the provider must have been called"
    assert not any("@" in text for text in spy.seen)
    assert any("[EMAIL]" in text for text in spy.seen)
    assert build.model_versions is not None
    assert build.model_versions.model_id == "spy"
    assert config.index_input_policy is not None
    assert config.index_input_policy.startswith("contacts-v5/all-addresses@sha256:")


def test_cx012_address_broken_by_pdf_text_is_masked_and_a_handle_is_not_an_address() -> None:
    assert mask_for_embedding("write to someone@ example-uni.de. The office") == (
        "write to [EMAIL]. The office"
    )
    assert record_for("Someone@ example-uni.de").domain == "example-uni.de"
    assert mask_for_embedding("at: someone@example-uni. com, or tel") == "at: [EMAIL], or tel"
    assert mask_for_embedding("a@b.edu. The office") == "[EMAIL]. The office"
    assert mask_for_embedding("Study Widgets @ABCU Expo") == ("Study Widgets @ABCU Expo")


def test_cx012_only_the_internal_snapshot_keeps_the_exact_text(tmp_path: Path) -> None:
    """The snapshot is provenance and stays exact. BM25 holds no piece of an address."""
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    config = corpus_build_config(spy)  # type: ignore[arg-type]
    authority, manifest, release_id = _signed_authority(corpus, config.config_hash)
    retrieval, build = build_corpus_index(corpus, spy, authority, manifest, release_id)  # type: ignore[arg-type]

    snapshot, lexical, _dense = retrieval.builder._stages  # type: ignore[attr-defined]
    stored = snapshot.staged(build.build_id)
    chunk_text = " ".join(retrieval.retriever._chunker.get_chunk(c).text for c in stored)  # type: ignore[attr-defined]
    assert "first.last@example.edu" in chunk_text
    terms = {t for doc in lexical._docs[build.build_id].values() for t in doc}
    assert not {"first", "last", "example", "edu"} & terms


def test_cx012_a_release_signed_for_an_unmasked_config_cannot_build(tmp_path: Path) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    unmasked = StructureAwareChunker(corpus.runs, corpus.registry, CHUNK_CONFIG, corpus.assessments)
    plain = wire_baseline_retrieval(unmasked, corpus.runs, corpus.registry, spy)  # type: ignore[arg-type]
    authority, manifest, release_id = _signed_authority(corpus, plain.builder.config_hash)
    with pytest.raises(ContractError) as refused:
        build_corpus_index(corpus, spy, authority, manifest, release_id)  # type: ignore[arg-type]
    assert refused.value.code is ErrorCode.BUILD_CONFIG_INVALID
    assert spy.seen == []
