"""Source-scoped CoE and special Spring note regression (synthetic)."""

from __future__ import annotations

from sarag.adapters.parsers.v22_pdf_partner_annex import V22PartnerAnnexPdfHoldAdapter
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    GridDimensions,
    TableCellSpec,
    TableContextSpec,
)
from sarag.domain.knowledge.ports import BlockDraft, Extraction


def _box(coords: tuple[float, ...]) -> BBox:
    return BBox(x0=coords[0], top=coords[1], x1=coords[2], bottom=coords[3])


def _fixture(*, changed_date: bool = False, missing_note: bool = False) -> Extraction:
    blocks: list[BlockDraft] = []
    for index, (tb, nb, value, note) in enumerate(
        (
            (
                (57.14, 54.48, 538.90, 317.64),
                (36.31, 319.75, 547.06, 341.56),
                "Student’s CoE* registration deadline",
                "*CoE (Certificate of Eligibility) registration can be completed",
            ),
            (
                (37.60, 366.14, 559.04, 420.12),
                (36.36, 443.24, 548.16, 463.07),
                "Spring (25 Feb 2027 – 1 May 2027)(*)",
                '(*) The program "Introduction to Computational Materials Design" differs.',
            ),
        )
    ):
        if changed_date and index == 1:
            value = "Spring (25 Feb 2027 – 2 May 2027)(*)"
        locator = PdfLocator(page=3, bbox=_box(tb))
        blocks.append(
            BlockDraft(
                kind=BlockKind.TABLE,
                text=value,
                locator=locator,
                table_context=TableContextSpec(
                    table_id=f"p3-t{index}",
                    origin_locator=locator,
                    grid_dimensions=GridDimensions(rows=1, cols=1),
                    cells=[TableCellSpec(row_index=0, col_index=0, text=value)],
                ),
            )
        )
        if not (missing_note and index == 1):
            blocks.append(
                BlockDraft(
                    kind=BlockKind.PARAGRAPH,
                    text=note,
                    locator=PdfLocator(page=3, bbox=_box(nb)),
                )
            )
    return Extraction(blocks=blocks, findings=[])


def test_exact_original_coe_and_special_spring_notes() -> None:
    original = _fixture()
    result = V22PartnerAnnexPdfHoldAdapter._review_osaka_timetable_notes(original)
    notes = [b for b in result.blocks if b.kind is BlockKind.FOOTNOTE]
    assert len(notes) == 2
    assert notes[0].text.startswith("* CoE")
    assert notes[1].text.startswith('* The program "Introduction')
    assert (
        sum(f.code == "V22_OSAKA_SOURCE_SCOPED_TIMETABLE_NOTES_NORMALIZED" for f in result.findings)
        == 1
    )


def test_timetable_date_or_note_drift_preserves_hold() -> None:
    for original in (_fixture(changed_date=True), _fixture(missing_note=True)):
        result = V22PartnerAnnexPdfHoldAdapter._review_osaka_timetable_notes(original)
        assert result == original
