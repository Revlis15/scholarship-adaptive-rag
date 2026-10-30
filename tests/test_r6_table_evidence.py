"""R6: full T06/T36 evidence against generator-recorded expectations (tab-70 evidence column).

Expected files come from the fixture generator's own row data and the layout reportlab
actually drew (``fixtures/synthetic/expected/*.json``), not from the parser under test.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from conftest import ingest
from sarag.app.bootstrap import Container
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.index.models import BuildMode, ChunkRequest
from sarag.domain.knowledge.footnotes import cell_markers, note_marker
from sarag.domain.knowledge.models import BlockKind, CanonicalBlock

EXPECTED = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic" / "expected"
TOLERANCE = 0.5


def _expected(case: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXPECTED / f"{case}.json").read_text("utf-8"))
    return data


def _close(actual: BBox, expected: list[float], tol: float = TOLERANCE) -> bool:
    values = (actual.x0, actual.top, actual.x1, actual.bottom)
    return all(abs(a - e) <= tol for a, e in zip(values, expected, strict=True))


def _cell_map(block: CanonicalBlock) -> list[dict[str, Any]]:
    table, geom = block.table_context, block.table_geometry
    assert table is not None and geom is not None
    return [
        {
            "row": c.row_index,
            "col": c.col_index,
            "rowspan": c.rowspan,
            "colspan": c.colspan,
            "text": c.text or "",
            "col_headers": [h.text for h in c.col_header_refs],
            "row_headers": [h.text for h in c.row_header_refs],
            "bbox": geom.cell_bbox(c.row_index, c.col_index, c.rowspan, c.colspan),
        }
        for c in table.cells
    ]


def _assert_table(block: CanonicalBlock, expected: dict[str, Any]) -> None:
    assert isinstance(block.locator, PdfLocator) and block.locator.page == expected["page"]
    assert _close(block.locator.bbox, expected["bbox"])
    table = block.table_context
    assert table is not None
    assert [table.grid_dimensions.rows, table.grid_dimensions.cols] == expected["grid"]
    actual = _cell_map(block)
    assert len(actual) == len(expected["cells"])
    for got, want in zip(actual, expected["cells"], strict=True):
        where = f"p{expected['page']} r{want['row']}c{want['col']}"
        for key in ("row", "col", "rowspan", "colspan", "text", "col_headers", "row_headers"):
            assert got[key] == want[key], f"{where} {key}: {got[key]!r} != {want[key]!r}"
        assert _close(got["bbox"], want["bbox"]), f"{where} bbox {got['bbox']} vs {want['bbox']}"


def _assert_notes(blocks: list[CanonicalBlock], expected: dict[str, Any]) -> None:
    notes = [b for b in blocks if b.kind is BlockKind.FOOTNOTE]
    assert [n.text for n in notes] == [n["text"] for n in expected["notes"]]
    for note, want in zip(notes, expected["notes"], strict=True):
        assert isinstance(note.locator, PdfLocator) and note.locator.page == want["page"]
        frame = BBox(**dict(zip(("x0", "top", "x1", "bottom"), want["frame_bbox"], strict=True)))
        assert frame.contains(note.locator.bbox, tolerance=1.0)
    tables = [b for b in blocks if b.kind is BlockKind.TABLE]
    by_marker = {note_marker(n.text): n for n in notes}
    for t in tables:
        assert t.table_context is not None
        markers = sorted({m for c in t.table_context.cells for m in cell_markers(c.text or "")})
        assert t.table_context.footnote_refs == [by_marker[m].locator for m in markers]


@pytest.mark.contract("T06", "PC05", "SC31", "T-R6-a")
@pytest.mark.evidence("T06")
def test_t06_cells_headers_groups_and_geometry_match_expected(container: Container) -> None:
    expected = _expected("t06_table_ok")
    result = ingest(container, "t06_table_ok")
    assert result.indexable
    [table] = [b for b in result.document.blocks if b.kind is BlockKind.TABLE]
    [want] = expected["tables"]
    _assert_table(table, want)
    _assert_notes(result.document.blocks, expected)
    empty = [c for c in want["cells"] if c["text"] == "" and c["row"] > 0]
    assert empty, "fixture must exercise empty-cell semantics"


@pytest.mark.contract("T36", "SC31", "PC05", "PC07", "T-R6-a", "T-R6-b")
@pytest.mark.evidence("T36")
def test_t36_multipage_table_matches_expected_and_chunks_keep_qualifiers(
    container: Container,
) -> None:
    expected = _expected("t36_long_table")
    assert expected["total_rows"] == 31
    result = ingest(container, "t36_long_table")
    assert result.indexable
    tables = [b for b in result.document.blocks if b.kind is BlockKind.TABLE]
    assert [t.locator.page for t in tables] == [1, 2]  # type: ignore[union-attr]
    for block, want in zip(tables, expected["tables"], strict=True):
        _assert_table(block, want)
    _assert_notes(result.document.blocks, expected)

    chunkset = container.chunker.chunk(
        ChunkRequest(
            parser_run_id=result.run.parser_run_id,
            config_hash=container.chunker.config_hash,
            allowlisted_spans=result.document.locators,
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )
    chunks = [container.chunker.get_chunk(i) for i in chunkset.chunk_ids]
    groups = [c for c in chunks if c.header_context]
    assert len(groups) == 9  # one chunk per row group across both pages
    notes = {note_marker(n["text"]): n["text"] for n in expected["notes"]}
    for chunk in groups:
        assert chunk.text.splitlines()[0] == (
            "Group | Requirement / Minimum | Requirement / Evidence | Notes"
        )
        for marker in {m for line in chunk.text.splitlines()[1:] for m in cell_markers(line)}:
            if marker in notes:
                assert notes[marker] in chunk.text
                assert 2 in [loc.page for loc in chunk.locator_refs]  # type: ignore[union-attr]
    online = next(c for c in groups if "Online" in c.text)
    assert "Online |  | Device check | " in online.text  # blank cell kept, not shifted
