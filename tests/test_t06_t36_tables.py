"""T06 (merged 6-group table + exception note) and T36 (merged headers, cross-page note)."""

from __future__ import annotations

import pytest

from conftest import ingest
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.locators import PdfLocator, TypedLocator
from sarag.domain.index.models import BuildMode, Chunk, ChunkRequest
from sarag.domain.knowledge.models import BlockKind, CanonicalBlock, LegacyStatus, TableContextSpec


def _table(blocks: list[CanonicalBlock]) -> tuple[CanonicalBlock, TableContextSpec]:
    [block] = [b for b in blocks if b.kind is BlockKind.TABLE]
    assert block.table_context is not None
    return block, block.table_context


def _cell_map(t: TableContextSpec) -> dict[tuple[int, int], tuple[str, list[str], list[str]]]:
    return {
        (c.row_index, c.col_index): (
            c.text or "",
            [h.text for h in c.col_header_refs],
            [h.text for h in c.row_header_refs],
        )
        for c in t.cells
    }


def _chunks(c: Container, run_id: str, spans: list[TypedLocator]) -> list[Chunk]:
    cs = c.chunker.chunk(
        ChunkRequest(
            parser_run_id=run_id,
            config_hash=c.chunker.config_hash,
            allowlisted_spans=spans,
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )
    return [c.chunker.get_chunk(i) for i in cs.chunk_ids]


@pytest.mark.contract("T06", "PC05", "PC06", "SC31")
def test_merged_table_cells_map_to_headers_and_groups(container: Container) -> None:
    result = ingest(container, "t06_table_ok")
    assert result.qa.status == "PASS" and result.status is LegacyStatus.PARSED
    block, t = _table(result.document.blocks)
    assert (t.grid_dimensions.rows, t.grid_dimensions.cols) == (9, 4)
    assert [(m.first_row, m.first_col, m.last_row, m.last_col) for m in t.merged_ranges or []] == [
        (1, 0, 2, 0),
        (4, 0, 5, 0),
    ]
    cells = _cell_map(t)
    assert cells[(1, 0)] == ("Undergraduate (domestic)", ["Applicant group"], [])
    assert cells[(2, 2)] == ("IELTS 6.0", ["Minimum"], ["Undergraduate (domestic)"])
    assert cells[(2, 3)] == ("(1)", ["Notes"], ["Undergraduate (domestic)"])
    assert cells[(5, 1)] == ("Publications", ["Criterion"], ["Master (research)"])
    assert cells[(5, 3)] == ("*", ["Notes"], ["Master (research)"])
    assert cells[(3, 3)] == ("", ["Notes"], ["Undergraduate (intl)"])  # empty cell retained
    assert (2, 0) not in cells  # slot covered by the merged group label
    # Six applicant groups with labels, geometry recoverable inside the table bbox.
    labels = [cells[k][0] for k in sorted(cells) if k[1] == 0 and k[0] > 0]
    assert len(labels) == 6
    geom = block.table_geometry
    assert geom is not None and isinstance(block.locator, PdfLocator)
    merged_box = geom.cell_bbox(1, 0, rowspan=2)
    assert block.locator.bbox.contains(merged_box)
    assert merged_box.bottom - merged_box.top == pytest.approx(
        2 * (geom.cell_bbox(3, 0).bottom - geom.cell_bbox(3, 0).top)
    )
    notes = [b for b in result.document.blocks if b.kind is BlockKind.FOOTNOTE]
    assert [n.locator for n in notes] == t.footnote_refs


@pytest.mark.contract("T06", "PC07")
def test_table_chunks_keep_header_group_and_exception(container: Container) -> None:
    result = ingest(container, "t06_table_ok")
    chunks = _chunks(container, result.run.parser_run_id, result.document.locators)
    tables = [ch for ch in chunks if ch.header_context]
    assert len(tables) == 6  # one chunk per applicant group
    research = next(ch for ch in tables if "Master (research)" in ch.text)
    assert "Applicant group | Criterion | Minimum | Notes" in research.text
    assert "Publications | 1 | *" in research.text
    assert "* Exception: publications under review" in research.text
    assert len(research.locator_refs) == 2
    for ch in tables:
        assert ch.text.startswith("Applicant group | Criterion")


@pytest.mark.contract("T06", "PC06", "T-R2-b")
@pytest.mark.parametrize(
    ("case", "finding"),
    [
        ("t06_table_missing_note", "UNRESOLVED_FOOTNOTE_MARKER"),
        ("t06_table_missing_header", "TABLE_CELL_WITHOUT_HEADER"),
    ],
)
def test_incomplete_table_is_held_and_never_chunked(
    container: Container, case: str, finding: str
) -> None:
    result = ingest(container, case)
    assert result.qa.status == "HOLD"
    assert any(o.startswith(finding) for o in result.qa.critical_omissions)
    with pytest.raises(ContractError) as exc:
        _chunks(container, result.run.parser_run_id, result.document.locators)
    # V3.2 V32-09 / D2 (was CRITICAL_CONTENT_LOSS in M1, finding R2): QA HOLD -> QUALITY_HOLD,
    # with the material loss recorded as a CRITICAL finding of the assessment.
    assert exc.value.code is ErrorCode.QUALITY_HOLD
    assert exc.value.details is not None and exc.value.details["critical_omissions"]


@pytest.mark.contract("T36", "SC31", "PC05")
def test_multilevel_headers_and_cross_page_exception(container: Container) -> None:
    result = ingest(container, "t36_cross_page_note")
    assert result.qa.status == "PASS"
    block, t = _table(result.document.blocks)
    assert [[h.text for h in p] for p in t.column_header_paths or []] == [
        ["Group"],
        ["Requirement", "Minimum"],
        ["Requirement", "Evidence"],
        ["Notes"],
    ]
    cells = _cell_map(t)
    assert cells[(0, 1)][0] == "Requirement"
    assert next(c for c in t.cells if (c.row_index, c.col_index) == (0, 1)).colspan == 2
    assert cells[(2, 0)] == ("Bachelor", ["Group"], [])
    assert next(c for c in t.cells if (c.row_index, c.col_index) == (2, 0)).rowspan == 3
    assert cells[(4, 1)] == ("", ["Requirement", "Minimum"], ["Bachelor"])
    assert cells[(3, 3)] == ("(2)", ["Notes"], ["Bachelor"])
    assert isinstance(block.locator, PdfLocator) and block.locator.page == 1
    [note_ref] = t.footnote_refs or []
    assert isinstance(note_ref, PdfLocator) and note_ref.page == 2


@pytest.mark.contract("T36", "PC07")
def test_cross_page_exception_travels_with_each_row_group(container: Container) -> None:
    result = ingest(container, "t36_cross_page_note")
    chunks = _chunks(container, result.run.parser_run_id, result.document.locators)
    full_note = (
        "(2) Exception: applicants who completed a degree taught in English may submit a "
        "medium-of-instruction letter instead."
    )
    groups = [ch for ch in chunks if ch.header_context]
    assert len(groups) == 2
    for ch in groups:
        assert ch.text.splitlines()[0] == (
            "Group | Requirement / Minimum | Requirement / Evidence | Notes"
        )
        assert full_note in ch.text
        pages = [loc.page for loc in ch.locator_refs]
        assert pages == [1, 2]
    bachelor = next(ch for ch in groups if "Bachelor" in ch.text)
    assert "Bachelor |  | Passport copy | " in bachelor.text
