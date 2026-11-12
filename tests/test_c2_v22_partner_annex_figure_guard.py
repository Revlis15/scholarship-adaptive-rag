"""Guard the 2027 AOTULE diagram exclusion without committing original RAW."""

from __future__ import annotations

import hashlib

import pytest

from sarag.adapters.parsers import v22_pdf_partner_annex as guarded
from sarag.adapters.parsers.v22_pdf_scanned import V22ScannedPdfHoldAdapter
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft, Extraction

_RAW = b"SYNTHETIC-PDF-SOURCE-RAW-NOT-THE-ARCHIVED-ORIGINAL"


def _block(text: str, box: BBox, page: int = 3) -> BlockDraft:
    return BlockDraft(
        kind=BlockKind.PARAGRAPH,
        text=text,
        locator=PdfLocator(page=page, bbox=box),
    )


def _fixture(extra: str | None = None) -> Extraction:
    expected = sorted(guarded._AOTULE_EXPECTED_OVERLAY)
    locs = [
        BBox(x0=172.12, top=516.05, x1=261.33, bottom=525.51),
        BBox(x0=190.16, top=531.63, x1=359.55, bottom=540.2),
        BBox(x0=190.16, top=546.15, x1=452.08, bottom=554.72),
        BBox(x0=190.16, top=560.91, x1=413.17, bottom=569.48),
    ]
    blocks = [_block(text, box) for text, box in zip(expected, locs, strict=True)]
    if extra:
        blocks.append(_block(extra, BBox(x0=192, top=575, x1=305, bottom=584)))
    blocks.append(_block("Outside original illustration", BBox(x0=50, top=100, x1=280, bottom=120)))
    findings = [
        Finding(
            code="UNVERIFIED_TABLE_STRUCTURE",
            severity=Severity.CRITICAL,
            message="aligned apparent columns in illustration",
            locator=PdfLocator(
                page=3,
                bbox=BBox(x0=189.36, top=531.59, x1=452.48, bottom=571.34),
            ),
        ),
        Finding(
            code="UNVERIFIED_TABLE_STRUCTURE",
            severity=Severity.CRITICAL,
            message="unrelated genuine unverified table",
            locator=PdfLocator(
                page=2,
                bbox=BBox(x0=30, top=70, x1=450, bottom=120),
            ),
        ),
    ]
    return Extraction(blocks=blocks, findings=findings)


def _mock_parent(monkeypatch: pytest.MonkeyPatch, fixture: Extraction) -> None:
    def fake_extract(
        self: V22ScannedPdfHoldAdapter, data: bytes, *, capture_ref: str
    ) -> Extraction:
        return fixture

    monkeypatch.setattr(V22ScannedPdfHoldAdapter, "extract", fake_extract)


def test_original_sha_and_four_exact_overlays_exclude_only_figure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_parent(monkeypatch, _fixture())
    monkeypatch.setattr(guarded, "AOTULE_2027_SHA256", hashlib.sha256(_RAW).hexdigest())
    result = guarded.V22PartnerAnnexPdfHoldAdapter().extract(_RAW, capture_ref="test")
    assert [b.text for b in result.blocks] == ["Outside original illustration"]
    assert {f.code for f in result.findings} == {
        "V22_PDF_NON_POLICY_ORG_CHART_EXCLUDED",
        "UNVERIFIED_TABLE_STRUCTURE",
    }
    still_critical = next(f for f in result.findings if f.code == "UNVERIFIED_TABLE_STRUCTURE")
    assert still_critical.locator.page == 2


def test_digest_mismatch_keeps_all_blocks_and_critical_findings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture()
    _mock_parent(monkeypatch, fixture)
    result = guarded.V22PartnerAnnexPdfHoldAdapter().extract(_RAW, capture_ref="test")
    assert result == fixture


def test_unexpected_fifth_overlay_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    fixture = _fixture(extra="unexpected extra figure text")
    _mock_parent(monkeypatch, fixture)
    monkeypatch.setattr(guarded, "AOTULE_2027_SHA256", hashlib.sha256(_RAW).hexdigest())
    result = guarded.V22PartnerAnnexPdfHoldAdapter().extract(_RAW, capture_ref="test")
    assert result == fixture


def test_changed_overlay_text_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    fixture = _fixture()
    fixture = fixture.model_copy(
        update={
            "blocks": [
                fixture.blocks[0].model_copy(update={"text": "changed organization diagram"}),
                *fixture.blocks[1:],
            ]
        }
    )
    _mock_parent(monkeypatch, fixture)
    monkeypatch.setattr(guarded, "AOTULE_2027_SHA256", hashlib.sha256(_RAW).hexdigest())
    assert guarded.V22PartnerAnnexPdfHoldAdapter().extract(_RAW, capture_ref="test") == fixture
