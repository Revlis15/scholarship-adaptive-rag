"""Synthetic guards for reviewer-only ICCR catalogue extraction; no private RAW."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from sarag.adapters.parsers.v22_pdf_iccr_catalogue import V22IccrCataloguePdfHoldAdapter
from sarag.app.v22_staging import V22StagingInput
from sarag.domain.knowledge.models import Severity


def _input(source: str, parser: str) -> V22StagingInput:
    return V22StagingInput(
        source_id=source,
        local_path="synthetic.pdf",
        sha256="0" * 64,
        mime="application/pdf",
        parser_key=parser,
        issuer="Synthetic",  # type: ignore[arg-type]
        original_url="https://example.invalid/catalogue",  # type: ignore[arg-type]
        programme_id="synthetic",
        cycle_id="2026-27",
    )


def test_unknown_sha_emits_no_claims() -> None:
    result = V22IccrCataloguePdfHoldAdapter().extract(b"%PDF-synthetic", capture_ref="test")
    assert not result.blocks
    assert result.findings[0].code == "ICCR_CATALOGUE_SOURCE_EDITION_UNVERIFIED"
    assert result.findings[0].severity is Severity.CRITICAL


def test_catalogue_source_binding_cannot_be_bypassed() -> None:
    _input("HLK-009", "v22_pdf_iccr_catalogue_hold")
    with pytest.raises(ValidationError):
        _input("HLK-009", "v22_pdf_hybrid")
    with pytest.raises(ValidationError):
        _input("HLK-019", "v22_pdf_iccr_catalogue_hold")


def _char(text: str, left: float, right: float) -> dict[str, object]:
    return {
        "text": text,
        "x0": left,
        "x1": right,
        "top": 2.0,
        "bottom": 7.0,
        "doctop": 2.0,
        "upright": True,
        "height": 5.0,
        "width": right - left,
    }


def test_original_blank_is_not_filled_and_border_glyph_is_held() -> None:
    # A row on a continuation page: no synthetic header inserted at row zero.
    page = SimpleNamespace(chars=[_char("2", 1, 3), _char("6", 3, 5), _char("X", 19, 21)])
    block, findings, following = V22IccrCataloguePdfHoldAdapter._page(
        page,
        2,
        list(range(0, 101, 10)),
        [0, 10],
        26,
    )
    assert following == 27
    assert block.table_context is not None
    assert block.table_context.grid_dimensions.rows == 1
    assert block.table_context.cells[0].text == "26"
    assert block.table_context.cells[7].text == ""
    assert block.table_context.column_header_paths is None
    assert not any(c.col_header_refs for c in block.table_context.cells)
    codes = {f.code for f in findings}
    assert "ICCR_CATALOGUE_BORDER_GLYPH_UNVERIFIED" in codes
    assert "ICCR_CATALOGUE_ELIGIBILITY_NOT_STATED" in codes
    assert "ICCR_CATALOGUE_SERIAL_DRIFT" not in codes
    assert block.table_geometry is not None
    assert block.table_geometry.cell_bbox(0, 7).x0 == 70


def test_serial_drift_and_unassigned_glyph_remain_critical() -> None:
    page = SimpleNamespace(chars=[_char("9", 1, 3), _char("X", 110, 112)])
    _, findings, _ = V22IccrCataloguePdfHoldAdapter._page(
        page,
        2,
        list(range(0, 101, 10)),
        [0, 10],
        26,
    )
    critical = {f.code for f in findings if f.severity is Severity.CRITICAL}
    assert {"ICCR_CATALOGUE_SERIAL_DRIFT", "ICCR_CATALOGUE_OUTSIDE_GRID_TEXT"} <= critical
