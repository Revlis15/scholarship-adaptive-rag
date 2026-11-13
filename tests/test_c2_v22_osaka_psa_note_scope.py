"""Fail-closed regression for the six SHA-pinned Osaka PSA note paragraphs.

Pure synthetic fixtures: no original PDF is committed, no admission is granted.
"""
from __future__ import annotations

import hashlib

import pytest

from sarag.adapters.parsers import v22_pdf_partner_annex as guarded
from sarag.adapters.parsers.v22_pdf_scanned import V22ScannedPdfHoldAdapter
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    GridDimensions,
    TableCellSpec,
    TableContextSpec,
)
from sarag.domain.knowledge.ports import BlockDraft, Extraction

RAW = b"SYNTHETIC-OSAKA-NOTE-REGRESSION-NOT-REAL-PDF"
ROWS = (
    (6, (35.89, 120.76, 560.14, 474.96), "two or three", 3),
    (7, (36.61, 55.96, 559.43, 437.76), "two or three", 4),
    (8, (41.65, 93.48, 553.70, 369.72), "two or three", 3),
    (8, (36.61, 464.20, 559.42, 699.60), "two", 2),
    (9, (36.61, 80.44, 559.43, 394.08), "two or three", 3),
    (10, (36.25, 69.48, 559.67, 426.24), "two or three", 9),
)


def _fixture(
    *,
    missing_note: bool = False,
    swapped_page8_scopes: bool = False,
    wrong_credit_count: bool = False,
) -> Extraction:
    blocks: list[BlockDraft] = []
    for idx, (page, coords, quantity, ncredits) in enumerate(ROWS):
        box = BBox(x0=coords[0], top=coords[1], x1=coords[2], bottom=coords[3])
        credits = ncredits + (1 if wrong_credit_count and idx == 2 else 0)
        context = TableContextSpec(
            table_id=f"p{page}-t{idx}",
            origin_locator=PdfLocator(page=page, bbox=box),
            grid_dimensions=GridDimensions(rows=credits, cols=1),
            cells=[
                TableCellSpec(row_index=row, col_index=0, text="1*")
                for row in range(credits)
            ],
        )
        blocks.append(
            BlockDraft(
                kind=BlockKind.TABLE,
                text="\n".join("1*" for _ in range(credits)),
                locator=PdfLocator(page=page, bbox=box),
                table_context=context,
            )
        )
        if missing_note and idx == 3:
            continue
        actual = quantity
        if swapped_page8_scopes and idx in (2, 3):
            actual = "two" if idx == 2 else "two or three"
        blocks.append(
            BlockDraft(
                kind=BlockKind.PARAGRAPH,
                text=f"*Participants have to choose {actual} PSA courses.",
                locator=PdfLocator(
                    page=page,
                    bbox=BBox(
                        x0=coords[0],
                        top=coords[3] + 1.75,
                        x1=coords[2],
                        bottom=coords[3] + 12,
                    ),
                ),
            )
        )
    return Extraction(blocks=blocks, findings=[])


def _run(monkeypatch: pytest.MonkeyPatch, extraction: Extraction, raw: bytes = RAW) -> Extraction:
    monkeypatch.setattr(
        V22ScannedPdfHoldAdapter,
        "extract",
        lambda self, data, *, capture_ref: extraction,
    )
    monkeypatch.setattr(guarded, "OSAKA_OUICP_SHA256", hashlib.sha256(RAW).hexdigest())
    return guarded.V22PartnerAnnexPdfHoldAdapter().extract(raw, capture_ref="synthetic")


def test_source_scoped_six_notes_are_real_footnotes(monkeypatch: pytest.MonkeyPatch) -> None:
    original = _fixture()
    parsed = _run(monkeypatch, original)
    assert sum(b.kind is BlockKind.FOOTNOTE for b in parsed.blocks) == 6
    assert sum(b.kind is BlockKind.TABLE for b in parsed.blocks) == 6
    assert [b.text for b in parsed.blocks if b.kind is BlockKind.FOOTNOTE] == [
        f"* Participants have to choose {quantity} PSA courses."
        for _, _, quantity, _ in ROWS
    ]
    assert sum(
        f.code == "V22_OSAKA_SIX_SOURCE_SCOPED_PSA_NOTES_NORMALIZED"
        for f in parsed.findings
    ) == 1


@pytest.mark.parametrize(
    "change",
    ["wrong_sha", "missing_note", "wrong_credit_count", "swapped_page8_scopes"],
)
def test_no_silent_partial_normalization(monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    original = _fixture(
        missing_note=change == "missing_note",
        wrong_credit_count=change == "wrong_credit_count",
        swapped_page8_scopes=change == "swapped_page8_scopes",
    )
    out = _run(
        monkeypatch,
        original,
        raw=b"CHANGED-SOURCE-BYTES" if change == "wrong_sha" else RAW,
    )
    assert out == original
    assert all(b.kind is not BlockKind.FOOTNOTE for b in out.blocks)
    assert not any(
        f.code == "V22_OSAKA_SIX_SOURCE_SCOPED_PSA_NOTES_NORMALIZED"
        for f in out.findings
    )
