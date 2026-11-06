"""Word draws a cell margin as a thin ruled cell: it must not become a table column.

The fixtures draw the shape measured on real two-column tables, with invented text. Each grid
column here is a real cell rectangle, so pdfplumber sees the same edges as in an exported table.
"""

from __future__ import annotations

import collections
import io
import uuid

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from sarag.adapters.parsers.pdf_hybrid import (
    COLUMNS_AMBIGUOUS_CODE,
    COLUMNS_CLOSED_CODE,
    PADDING_COLUMN_MAX_WIDTH,
    PARSER_VERSION,
    ROWS_JOINED_CODE,
    HybridPdfParserAdapter,
)
from sarag.contracts.locators import PdfLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalBlock,
    CanonicalDocument,
    GridDimensions,
    HeaderRef,
    TableCellSpec,
    TableContextSpec,
)
from sarag.domain.knowledge.parsing import parser_run_identity
from sarag.domain.knowledge.ports import BlockDraft, Extraction
from sarag.domain.knowledge.table_structure import padding_columns
from sarag.research.exploratory import fixed_size_chunks, structure_chunks

Cell = tuple[float, float, str]
ROW_HEIGHT = 24.0
TOP = 760.0
RELATIONS = [
    ("Alpha form deadline", "11 March 2031"),
    ("Beta nomination deadline", "22 April 2031"),
    ("Gamma portal deadline", "30 May 2031"),
]
HEADER: list[Cell] = [
    (50, 55.4, ""),
    (55.4, 230, "Event"),
    (230, 235.7, ""),
    (235.7, 241.9, ""),
    (241.9, 540, "Date"),
    (540, 545.8, ""),
]


def _pdf(rows: list[list[Cell]]) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4)
    page.setFont("Helvetica", 9)
    for index, row in enumerate(rows):
        top = TOP - index * ROW_HEIGHT
        for x0, x1, text in row:
            page.rect(x0, top - ROW_HEIGHT, x1 - x0, ROW_HEIGHT, stroke=1, fill=0)
            if text:
                page.drawString(x0 + 1, top - 15, text)
    page.showPage()
    page.save()
    return buffer.getvalue()


def _timetable() -> list[list[Cell]]:
    body = [[(50.0, 235.7, event), (235.7, 545.8, date)] for event, date in RELATIONS]
    return [HEADER, *body]


def _extract(rows: list[list[Cell]]) -> Extraction:
    return HybridPdfParserAdapter().extract(_pdf(rows), capture_ref="t")


def _table(extraction: Extraction) -> BlockDraft:
    [block] = [b for b in extraction.blocks if b.kind is BlockKind.TABLE]
    return block


def _document(extraction: Extraction) -> CanonicalDocument:
    run = "0" * 64
    blocks = [
        CanonicalBlock(
            block_id=f"{index:064x}",
            parser_run_id=run,
            kind=draft.kind,
            text=draft.text,
            locator=draft.locator,
            ordinal=index,
            table_context=draft.table_context,
            table_geometry=draft.table_geometry,
            merged_cells=draft.merged_cells,
            header_lineage=draft.header_lineage,
        )
        for index, draft in enumerate(extraction.blocks)
    ]
    return CanonicalDocument(
        parser_run_id=run,
        blocks=blocks,
        locators=[b.locator for b in blocks],
        warnings=[],
        clean_sha256=run,
    )


def _grid(block: BlockDraft) -> dict[tuple[int, int], str]:
    assert block.table_context is not None
    return {(c.row_index, c.col_index): c.text or "" for c in block.table_context.cells}


def test_two_column_table_has_two_columns_and_each_relation_in_one_row() -> None:
    extraction = _extract(_timetable())
    block = _table(extraction)
    table = block.table_context
    assert table is not None
    assert (table.grid_dimensions.rows, table.grid_dimensions.cols) == (4, 2)
    assert _grid(block) == {
        (0, 0): "Event",
        (0, 1): "Date",
        **{(r, 0): RELATIONS[r - 1][0] for r in (1, 2, 3)},
        **{(r, 1): RELATIONS[r - 1][1] for r in (1, 2, 3)},
    }
    assert all(c.rowspan == 1 and c.colspan == 1 for c in table.cells)
    assert table.merged_ranges == [] and block.merged_cells == []


def test_each_value_is_tied_to_its_column_header_and_its_event() -> None:
    table = _table(_extract(_timetable())).table_context
    assert table is not None
    values = [c for c in table.cells if c.row_index > 0 and c.col_index == 1]
    assert [
        (c.text, [h.text for h in c.col_header_refs], [h.text for h in c.row_header_refs])
        for c in values
    ] == [(date, ["Date"], [event]) for event, date in RELATIONS]
    labels = [c for c in table.cells if c.row_index > 0 and c.col_index == 0]
    assert all([h.text for h in c.col_header_refs] == ["Event"] for c in labels)


def test_no_cell_text_is_repeated_or_lost_and_rows_keep_their_order() -> None:
    block = _table(_extract(_timetable()))
    drawn = ["Event | Date", *[f"{event} | {date}" for event, date in RELATIONS]]
    assert block.text.split("\n") == drawn
    expected = collections.Counter(" ".join(drawn).replace("|", " ").split())
    assert collections.Counter(block.text.replace("|", " ").split()) == expected
    assert block.text.index(RELATIONS[0][1]) < block.text.index(RELATIONS[1][1])
    assert block.text.index(RELATIONS[1][1]) < block.text.index(RELATIONS[2][1])


def test_geometry_still_locates_every_cell_inside_the_table_and_the_change_is_recorded() -> None:
    extraction = _extract(_timetable())
    block = _table(extraction)
    table, geometry = block.table_context, block.table_geometry
    assert table is not None and geometry is not None
    assert isinstance(block.locator, PdfLocator)
    assert len(geometry.col_edges) == table.grid_dimensions.cols + 1
    assert geometry.col_edges == sorted(geometry.col_edges)
    assert (geometry.col_edges[0], geometry.col_edges[-1]) == (
        block.locator.bbox.x0,
        block.locator.bbox.x1,
    )
    # The boundary lies on the margin between the two columns, so no text is cut.
    assert geometry.col_edges[1] == pytest.approx(235.7)
    [note] = [f for f in extraction.findings if f.code == COLUMNS_CLOSED_CODE]
    assert note.severity.value == "INFO" and "[0, 2, 3, 5]" in note.message
    assert note.locator == block.locator


def test_fixed_chunk_reads_as_the_table_and_holds_every_relation_once() -> None:
    document = _document(_extract(_timetable()))
    variant, scope = uuid.uuid4(), uuid.uuid4()
    [chunk] = fixed_size_chunks(document.blocks, "SRC001", variant, scope)
    for event, date in RELATIONS:
        assert chunk.text.count(f"{event} | {date}") == 1
        assert chunk.text.count(date) == 1


def test_structure_chunks_keep_one_relation_per_row_under_the_real_header() -> None:
    document = _document(_extract(_timetable()))
    chunks = structure_chunks(document, "SRC001", uuid.uuid4(), uuid.uuid4(), 1200)
    rows = [c for c in chunks if " | " in c.text and "2031" in c.text]
    assert len(rows) == len(RELATIONS)
    for chunk, (event, date) in zip(rows, RELATIONS, strict=True):
        assert chunk.text.split("\n") == ["Event | Date", f"{event} | {date}"]


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param(
            [
                [(50, 300, "Name"), (300, 306, ""), (306, 500, "Value")],
                [(50, 306, "first"), (306, 500, "one")],
            ],
            id="one_crossed_strip_without_paired_margin_evidence",
        ),
        pytest.param(
            [
                [(50, 306, "Merged title"), (306, 500, "Value")],
                [(50, 300, "first"), (300, 306, ""), (306, 500, "one")],
            ],
            id="merged_title_does_not_erase_separate_blank_body_column",
        ),
        pytest.param(
            [
                [(50, 56, "n"), (56, 300, "Name"), (300, 500, "Value")],
                [(50, 56, "1"), (56, 300, "first"), (300, 500, "one")],
            ],
            id="thin_column_with_its_own_text",
        ),
        pytest.param(
            [
                [(50, 300, "Name"), (300, 306, ""), (306, 500, "Value")],
                [(50, 300, "first"), (300, 306, ""), (306, 500, "one")],
            ],
            id="thin_blank_column_no_text_crosses",
        ),
        pytest.param(
            [
                [(50, 100, ""), (100, 300, "Name"), (300, 500, "Value")],
                [(50, 300, "first"), (300, 500, "one")],
            ],
            id="wide_blank_column_is_a_real_empty_column",
        ),
        pytest.param(
            [
                [(50, 56, ""), (56, 300, "Only"), (300, 306, "")],
                [(50, 306, "whole row")],
            ],
            id="closing_would_leave_one_column",
        ),
    ],
)
def test_other_tables_keep_their_columns(rows: list[list[Cell]]) -> None:
    extraction = _extract(rows)
    table = _table(extraction).table_context
    assert table is not None
    assert table.grid_dimensions.cols == 3
    assert not [f for f in extraction.findings if f.code == COLUMNS_CLOSED_CODE]


def test_ordinary_ruled_table_is_byte_identical_to_the_grid_it_draws() -> None:
    rows: list[list[Cell]] = [
        [(50, 200, "Name"), (200, 350, "Value"), (350, 500, "Note")],
        [(50, 200, "first"), (200, 350, "one"), (350, 500, "alpha")],
        [(50, 200, "second"), (200, 350, ""), (350, 500, "beta")],
    ]
    block = _table(_extract(rows))
    assert block.text.split("\n") == [
        "Name | Value | Note",
        "first | one | alpha",
        "second |  | beta",
    ]


def test_conflicting_body_boundaries_keep_the_grid_and_warn_instead_of_guessing() -> None:
    rows = _timetable()
    rows.append([(50, 241.9, "Different left extent"), (241.9, 545.8, "another value")])
    extraction = _extract(rows)
    table = _table(extraction).table_context
    assert table is not None and table.grid_dimensions.cols == 6
    assert not [f for f in extraction.findings if f.code == COLUMNS_CLOSED_CODE]
    [finding] = [f for f in extraction.findings if f.code == COLUMNS_AMBIGUOUS_CODE]
    assert finding.severity.value == "WARN"


def test_wrapped_header_rows_still_join_before_the_margins_close() -> None:
    """A thin column's rowspan is what ties two wrapped lines into one row, so it goes last."""
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4)
    page.setFont("Helvetica", 9)
    top, line = TOP, 14.0
    bottom = top - 2 * line
    # One visual title row: a ruled box, thin margins, and one invisible white fill per text line.
    page.rect(50, bottom, 495, 2 * line, stroke=1, fill=0)
    page.rect(50, bottom, 6, 2 * line, stroke=1, fill=0)
    page.rect(539, bottom, 6, 2 * line, stroke=1, fill=0)
    page.setFillColorRGB(1, 1, 1)
    page.rect(56, top - line, 483, line, stroke=0, fill=1)
    page.rect(56, bottom, 483, line, stroke=0, fill=1)
    page.setFillColorRGB(0, 0, 0)
    page.drawString(60, top - 10, "Programme title first line")
    page.drawString(60, bottom + 4, "second line")
    page.rect(50, bottom - ROW_HEIGHT, 150, ROW_HEIGHT, stroke=1, fill=0)
    page.rect(200, bottom - ROW_HEIGHT, 345, ROW_HEIGHT, stroke=1, fill=0)
    page.drawString(52, bottom - 15, "Degree")
    page.drawString(202, bottom - 15, "Master")
    page.showPage()
    page.save()

    extraction = HybridPdfParserAdapter().extract(buffer.getvalue(), capture_ref="t")
    block = _table(extraction)
    table = block.table_context
    assert table is not None
    assert table.grid_dimensions.rows == 2
    assert block.text.split("\n")[0].count("Programme title first line second line") >= 1
    assert block.text.split("\n")[1] == "Degree | Master"
    codes = {f.code for f in extraction.findings}
    assert {ROWS_JOINED_CODE, COLUMNS_CLOSED_CODE} <= codes


def test_padding_columns_rule_on_a_grid() -> None:
    def table(cells: list[TableCellSpec], cols: int) -> TableContextSpec:
        return TableContextSpec(
            table_id="t",
            origin_locator=PdfLocator.model_validate(
                {"page": 1, "bbox": {"x0": 0, "top": 0, "x1": 100, "bottom": 10}}
            ),
            grid_dimensions=GridDimensions(rows=2, cols=cols),
            cells=cells,
        )

    edges = [0.0, PADDING_COLUMN_MAX_WIDTH, 50.0, 92.0, 100.0]
    crossed = table(
        [
            TableCellSpec(row_index=0, col_index=0, text=""),
            TableCellSpec(row_index=0, col_index=1, colspan=2, text="a"),
            TableCellSpec(row_index=0, col_index=3, text=""),
            TableCellSpec(row_index=1, col_index=0, colspan=2, text="c"),
            TableCellSpec(row_index=1, col_index=2, colspan=2, text="d"),
        ],
        4,
    )
    crossed = crossed.model_copy(
        update={"column_header_paths": [[HeaderRef(row_index=0, col_index=1, text="a")]]}
    )
    assert padding_columns(crossed, edges, PADDING_COLUMN_MAX_WIDTH) == {0, 3}
    # Just over the limit it is a column, even blank and crossed.
    wider = [0.0, PADDING_COLUMN_MAX_WIDTH + 0.01, 50.0, 92.0, 100.0]
    assert padding_columns(crossed, wider, PADDING_COLUMN_MAX_WIDTH) == set()


def test_the_closed_grid_has_its_own_lineage() -> None:
    """Same bytes, older parser version: the run identity, and so every block ID, must differ."""

    class Older(HybridPdfParserAdapter):
        parser_version = "3"

    assert PARSER_VERSION == "5"
    variant, raw = uuid.uuid4(), "a" * 64
    current = parser_run_identity(variant, raw, HybridPdfParserAdapter())
    assert current != parser_run_identity(variant, raw, Older())
