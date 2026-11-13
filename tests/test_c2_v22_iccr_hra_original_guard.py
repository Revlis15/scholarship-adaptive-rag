"""Synthetic-only regression for two SHA-bound ICCR 2026/27 PDFs.

No original ICCR bytes are packaged with this test or committed to the repo.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from reportlab.pdfgen import canvas

from sarag.adapters.parsers.v22_pdf_iccr import (
    _FOOTNOTE,
    V22IccrHraPdfHoldAdapter,
)
from sarag.app.v22_staging import load_v22_staging
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    GridDimensions,
    HeaderRef,
    TableCellSpec,
    TableContextSpec,
    TableGeometry,
)
from sarag.domain.knowledge.parsing import link_notes
from sarag.domain.knowledge.ports import BlockDraft, Extraction


def _pdf() -> bytes:
    buf = io.BytesIO()
    p = canvas.Canvas(buf, pagesize=(595, 842))
    p.drawString(55, 720, "SYNTHETIC ICCR-like source with a new unapproved raw hash")
    p.showPage()
    p.save()
    return buf.getvalue()


def _load(tmp_path: Path, source_id: str, parser_key: str = "v22_pdf_iccr_hold"):
    data = _pdf()
    (tmp_path / "original.pdf").write_bytes(data)
    manifest = {
        "schema_version": "v22-staging/1",
        "sources": [
            {
                "source_id": source_id,
                "local_path": "original.pdf",
                "sha256": hashlib.sha256(data).hexdigest(),
                "mime": "application/pdf",
                "parser_key": parser_key,
                "issuer": "Synthetic ICCR 2026-27",
                "original_url": "https://example.invalid/synthetic-iccr",
                "programme_id": "ICCR_TEST",
                "cycle_id": "2026_27",
            }
        ],
    }
    f = tmp_path / "manifest.json"
    f.write_text(json.dumps(manifest), encoding="utf-8")
    return load_v22_staging(tmp_path, f)


def test_iccr_source_parser_never_approves_unrecognized_original_sha(tmp_path: Path) -> None:
    stage = _load(tmp_path, "HLK-019")
    result = stage.ingest(stage.entries[0])
    assert result.qa.status == "HOLD"
    assert "ICCR_SOURCE_EDITION_UNVERIFIED" in {f.code for f in result.qa.findings}
    assert all(b.locator.kind == "pdf" for b in result.document.blocks)
    assert not hasattr(stage, "candidate_manifest")
    assert not hasattr(stage, "build_corpus_index")


@pytest.mark.parametrize("source_id", ["HLK-019", "HLK-022"])
def test_iccr_pdfs_cannot_bypass_source_bound_parser(
    tmp_path: Path, source_id: str
) -> None:
    with pytest.raises(ValidationError, match="source-bound article parser"):
        _load(tmp_path, source_id, parser_key="v22_pdf_hybrid")


def test_wrong_source_cannot_select_iccr_hra_parser(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="source-bound article parser"):
        _load(tmp_path, "V22G-054")


def _synthetic_grid(page: int, shape: tuple[float, float, float, float]) -> Extraction:
    cells = [
        TableCellSpec(row_index=0, col_index=0, rowspan=2, text="Level of Course"),
        TableCellSpec(row_index=0, col_index=1, rowspan=2, text="Monthly Stipend"),
        TableCellSpec(row_index=0, col_index=2, colspan=2, text="Monthly House Rent Allowance"),
        TableCellSpec(row_index=0, col_index=4, rowspan=2, text="Annual Contingent Allowance"),
        TableCellSpec(row_index=0, col_index=5, rowspan=2, text="One time thesis allowance"),
        TableCellSpec(row_index=1, col_index=2, text="Grade I Cities"),
        TableCellSpec(row_index=1, col_index=3, text="Other Cities"),
    ]
    city_headers = (
        (2, "INR 6500", "Grade I Cities"),
        (3, "INR 5500", "Other Cities"),
    )
    for col, text, city in city_headers:
        cells.append(
            TableCellSpec(
                row_index=2,
                col_index=col,
                rowspan=3,
                text=text,
                col_header_refs=[
                    HeaderRef(row_index=0, col_index=2, text="Monthly House Rent Allowance"),
                    HeaderRef(row_index=1, col_index=col, text=city),
                ],
                row_header_refs=[
                    HeaderRef(row_index=r, col_index=0, text=level)
                    for r, level in ((2, "UG"), (3, "PG"), (4, "Ph.D."))
                ],
            )
        )
    for r, level, stipend, contingency, thesis in (
        (2, "UG", "INR 18000", "INR 5000", "*INR 7000"),
        (3, "PG", "INR 20000", "INR 7000", "*INR 7000"),
        (4, "Ph.D.", "INR 22000", "INR 12500", "INR10000"),
    ):
        for col, text in ((0, level), (1, stipend), (4, contingency), (5, thesis)):
            cells.append(TableCellSpec(row_index=r, col_index=col, text=text))
    cells.sort(key=lambda c: (c.row_index, c.col_index))
    bbox = BBox(x0=shape[0], top=shape[1], x1=shape[2], bottom=shape[3])
    locator = PdfLocator(page=page, bbox=bbox)
    table = BlockDraft(
        kind=BlockKind.TABLE,
        text="synthetic ICCR table with * credits",
        locator=locator,
        table_context=TableContextSpec(
            table_id="source-locked-synthetic",
            origin_locator=locator,
            grid_dimensions=GridDimensions(rows=5, cols=6),
            cells=cells,
        ),
        table_geometry=TableGeometry(
            page=page,
            row_edges=[
                shape[1], shape[1] + 10, shape[1] + 30,
                shape[1] + 50, shape[1] + 60, shape[3],
            ],
            col_edges=[shape[0], 129, 209, 285, 362, 453, shape[2]],
        ),
    )
    note = BlockDraft(
        kind=BlockKind.PARAGRAPH,
        text=_FOOTNOTE,
        locator=PdfLocator(
            page=page,
            bbox=BBox(x0=shape[0], top=shape[3] + 17, x1=shape[2], bottom=shape[3] + 30),
        ),
    )
    return Extraction(blocks=[table, note], findings=[])


def test_real_shape_normalization_links_exact_footnote_without_guessing() -> None:
    shape = (66.60, 216.24, 545.40, 347.40)
    result = V22IccrHraPdfHoldAdapter._source_note(_synthetic_grid(15, shape), 15, shape)
    assert result.blocks[1].kind == BlockKind.FOOTNOTE
    assert result.blocks[1].text == "* " + _FOOTNOTE[1:]
    linked = link_notes(result.blocks)
    assert linked[0].table_context is not None
    assert linked[0].table_context.footnote_refs == [result.blocks[1].locator]
    assert "ICCR_SOURCE_PINNED_FOOTNOTE_SPACING" in {f.code for f in result.findings}


def test_source_geometry_drift_is_hard_hold_without_note_rewrite() -> None:
    shape = (66.60, 216.24, 545.40, 347.40)
    wrong = V22IccrHraPdfHoldAdapter._source_note(
        _synthetic_grid(15, shape), 15, (66.60, 216.24, 545.40, 355.40)
    )
    assert wrong.blocks[1].kind == BlockKind.PARAGRAPH
    assert "ICCR_HRA_FOOTNOTE_STRUCTURE_UNVERIFIED" in {f.code for f in wrong.findings}
