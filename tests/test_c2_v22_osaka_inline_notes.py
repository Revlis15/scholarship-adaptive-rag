"""Fail-closed Osaka inline-note fixtures; no third-party original PDF in CI."""

from __future__ import annotations

import hashlib

import pytest

from sarag.adapters.parsers import v22_pdf_osaka_inline as source
from sarag.adapters.parsers import v22_pdf_partner_annex as guarded
from sarag.adapters.parsers.v22_pdf_scanned import V22ScannedPdfHoldAdapter
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    GridDimensions,
    TableCellSpec,
    TableContextSpec,
    TableGeometry,
)
from sarag.domain.knowledge.parsing import link_notes
from sarag.domain.knowledge.ports import BlockDraft, Extraction

_RAW = b"synthetic-Osaka-inline-note-qa-not-the-original-PDF"
_R2 = [
    246.84,
    275.88,
    295.32,
    327.12,
    349.08,
    383.66,
    414.84,
    425.16,
    435.56,
    464.70,
    493.36,
]
_C2 = [36.29, 205.80, 211.20, 216.24, 357.00, 540.13, 545.71]
_R5 = [141.72, 154.56, 266.76, 366.53]
_C5 = [43.42, 159.93, 561.23]


def _bbox(coords: tuple[float, ...]) -> BBox:
    return BBox(x0=coords[0], top=coords[1], x1=coords[2], bottom=coords[3])


def _fixture() -> Extraction:
    a = [
        TableCellSpec(row_index=5, col_index=2, colspan=3, text=source._P2_REF),
        TableCellSpec(row_index=6, col_index=3, colspan=2, text=source._P2_DEF1),
        TableCellSpec(row_index=7, col_index=3, text=source._P2_DEF2),
    ]
    b = [
        TableCellSpec(
            row_index=1,
            col_index=1,
            text=source._P5_INTRO + " " + source._P5_DEF,
        ),
    ]
    tables: list[BlockDraft] = []
    for page, coords, cells, rows, cols, redges, cedges in (
        (2, source._P2_TABLE, a, 10, 6, _R2, _C2),
        (5, source._P5_TABLE, b, 3, 2, _R5, _C5),
    ):
        locator = PdfLocator(page=page, bbox=_bbox(coords))
        ctx = TableContextSpec(
            table_id=f"p{page}-t0",
            origin_locator=locator,
            grid_dimensions=GridDimensions(rows=rows, cols=cols),
            cells=cells,
        )
        tables.append(
            BlockDraft(
                kind=BlockKind.TABLE,
                text=source._table_text(ctx),
                locator=locator,
                table_context=ctx,
                table_geometry=TableGeometry(
                    page=page, row_edges=redges, col_edges=cedges
                ),
            )
        )
    return Extraction(blocks=tables, findings=[])


def _run(
    monkeypatch: pytest.MonkeyPatch,
    extraction: Extraction,
    *,
    raw: bytes = _RAW,
) -> Extraction:
    monkeypatch.setattr(
        V22ScannedPdfHoldAdapter,
        "extract",
        lambda self, data, *, capture_ref: extraction,
    )
    monkeypatch.setattr(guarded, "OSAKA_OUICP_SHA256", hashlib.sha256(_RAW).hexdigest())
    return guarded.V22PartnerAnnexPdfHoldAdapter().extract(raw, capture_ref="synthetic")


def test_original_cells_become_typed_source_located_notes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = _fixture()
    out = _run(monkeypatch, original)
    assert len(out.blocks) == 4
    assert [b.kind for b in out.blocks] == [
        BlockKind.TABLE,
        BlockKind.FOOTNOTE,
        BlockKind.TABLE,
        BlockKind.FOOTNOTE,
    ]
    assert out.blocks[1].locator == PdfLocator(page=2, bbox=_bbox(source._P2_NOTE_GLYPHS))
    assert out.blocks[3].locator == PdfLocator(page=5, bbox=_bbox(source._P5_NOTE_GLYPHS))
    assert "August 2027" in out.blocks[1].text
    assert "even if you withdraw midway" in out.blocks[3].text
    ctx2, ctx5 = out.blocks[0].table_context, out.blocks[2].table_context
    assert ctx2 is not None and ctx5 is not None
    assert (
        next(c for c in ctx2.cells if (c.row_index, c.col_index) == (5, 2)).text
        == source._P2_REF
    )
    assert next(c for c in ctx2.cells if (c.row_index, c.col_index) == (6, 3)).text == ""
    assert next(c for c in ctx2.cells if (c.row_index, c.col_index) == (7, 3)).text == ""
    assert (
        next(c for c in ctx5.cells if (c.row_index, c.col_index) == (1, 1)).text
        == source._P5_INTRO
    )
    linked = link_notes(out.blocks)
    assert linked[0].table_context is not None
    assert linked[0].table_context.footnote_refs == [out.blocks[1].locator]
    assert linked[2].table_context is not None
    assert not linked[2].table_context.footnote_refs
    assert len([f for f in out.findings if f.severity.value == "CRITICAL"]) == 0


@pytest.mark.parametrize(
    "change", ["changed_sha", "changed_p2_note", "changed_p5_note", "geometry"]
)
def test_source_or_note_drift_preserves_original_hold(
    monkeypatch: pytest.MonkeyPatch,
    change: str,
) -> None:
    original = _fixture()
    blocks = list(original.blocks)
    if change in ("changed_p2_note", "changed_p5_note"):
        index = 0 if change == "changed_p2_note" else 1
        block = blocks[index]
        ctx = block.table_context
        assert ctx is not None
        cells = list(ctx.cells)
        target = 1 if index == 0 else 0
        cells[target] = cells[target].model_copy(
            update={"text": (cells[target].text or "") + " changed"}
        )
        new_ctx = ctx.model_copy(update={"cells": cells})
        blocks[index] = block.model_copy(
            update={"table_context": new_ctx, "text": source._table_text(new_ctx)}
        )
    elif change == "geometry":
        block = blocks[1]
        geom = block.table_geometry
        assert geom is not None
        blocks[1] = block.model_copy(
            update={
                "table_geometry": geom.model_copy(
                    update={"row_edges": [141.72, 154.56, 268.76, 366.53]}
                )
            }
        )
    fixture = Extraction(blocks=blocks, findings=[])
    raw = b"different-hash" if change == "changed_sha" else _RAW
    assert _run(monkeypatch, fixture, raw=raw) == fixture
