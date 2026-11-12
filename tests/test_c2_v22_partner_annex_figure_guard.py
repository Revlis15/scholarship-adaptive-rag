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


def _osaka_fixture(extra: str | None = None) -> Extraction:
    boxes = [
        BBox(x0=36.72, top=100.62, x1=533.59, bottom=110.44),
        BBox(x0=36.72, top=121.5, x1=559.57, bottom=143.8),
        BBox(x0=36.72, top=154.74, x1=340.66, bottom=164.56),
        BBox(x0=36.72, top=175.62, x1=559.16, bottom=197.92),
    ]
    blocks = [
        _block(f"SYNTHETIC bullet {i}", box, page=2)
        for i, box in enumerate(boxes, start=1)
    ]
    if extra is not None:
        blocks.append(_block(extra, BBox(x0=100, top=125, x1=200, bottom=140), page=2))
    return Extraction(
        blocks=blocks,
        findings=[
            Finding(
                code="UNVERIFIED_TABLE_STRUCTURE",
                severity=Severity.CRITICAL,
                message="first aligned bullet pair",
                locator=PdfLocator(
                    page=2, bbox=BBox(x0=36, top=100.49, x1=559.93, bottom=131.34)
                ),
            ),
            Finding(
                code="UNVERIFIED_TABLE_STRUCTURE",
                severity=Severity.CRITICAL,
                message="second aligned bullet pair",
                locator=PdfLocator(
                    page=2, bbox=BBox(x0=36, top=154.61, x1=559.86, bottom=185.46)
                ),
            ),
            Finding(
                code="UNRESOLVED_FOOTNOTE_MARKER",
                severity=Severity.CRITICAL,
                message="real unresolved note on another page",
                locator=PdfLocator(page=7, bbox=BBox(x0=35, top=90, x1=550, bottom=380)),
            ),
        ],
    )


def test_osaka_verified_bullets_preserve_other_critical_findings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _osaka_fixture()
    _mock_parent(monkeypatch, fixture)
    monkeypatch.setattr(guarded, "OSAKA_OUICP_SHA256", hashlib.sha256(_RAW).hexdigest())
    monkeypatch.setattr(
        guarded,
        "_OSAKA_BULLET_HASHES",
        frozenset(hashlib.sha256(b.text.encode()).hexdigest() for b in fixture.blocks),
    )
    result = guarded.V22PartnerAnnexPdfHoldAdapter().extract(_RAW, capture_ref="test")
    assert result.blocks == fixture.blocks
    assert [f.code for f in result.findings] == [
        "V22_PDF_ALIGNED_BULLET_LIST_NOT_TABLE",
        "V22_PDF_ALIGNED_BULLET_LIST_NOT_TABLE",
        "UNRESOLVED_FOOTNOTE_MARKER",
    ]
    assert [f.severity for f in result.findings] == [
        Severity.INFO,
        Severity.INFO,
        Severity.CRITICAL,
    ]


def test_osaka_extra_bullet_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    fixture = _osaka_fixture(extra="new unexpected text")
    _mock_parent(monkeypatch, fixture)
    monkeypatch.setattr(guarded, "OSAKA_OUICP_SHA256", hashlib.sha256(_RAW).hexdigest())
    monkeypatch.setattr(
        guarded,
        "_OSAKA_BULLET_HASHES",
        frozenset(hashlib.sha256(b.text.encode()).hexdigest() for b in fixture.blocks[:4]),
    )
    assert guarded.V22PartnerAnnexPdfHoldAdapter().extract(_RAW, capture_ref="test") == fixture
