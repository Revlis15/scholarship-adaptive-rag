"""Source-scoped PDF scan fail-closed tests on generated, not applicant, bytes."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from sarag.adapters.parsers.pdf_hybrid import HybridPdfParserAdapter
from sarag.adapters.parsers.v22_pdf_scanned import V22ScannedPdfHoldAdapter
from sarag.app.v22_staging import load_v22_staging
from sarag.domain.knowledge.models import Severity


def _scan(*, mixed: bool = False) -> bytes:
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=(595, 842))
    raster = ImageReader(Image.new("RGB", (75, 100), color="white"))
    pdf.drawImage(raster, 20, 40, width=555, height=760)
    if mixed:
        pdf.showPage()
        pdf.drawString(40, 700, "Separate text page which must not validate the scan")
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


def test_image_only_pdf_reports_a_critical_original_page_locator() -> None:
    extracted = V22ScannedPdfHoldAdapter().extract(_scan(), capture_ref="test://scan")
    findings = [f for f in extracted.findings if f.code == "PDF_IMAGE_ONLY_PAGE_UNVERIFIED"]
    assert len(findings) == 1
    assert findings[0].severity == Severity.CRITICAL
    assert findings[0].locator is not None
    assert findings[0].locator.kind == "pdf"
    assert findings[0].locator.page == 1
    assert extracted.blocks == []  # no fake OCR/citations


def test_mixed_text_and_scanned_pdf_cannot_pass_by_document_level_text() -> None:
    extracted = V22ScannedPdfHoldAdapter().extract(_scan(mixed=True), capture_ref="test://mixed")
    assert extracted.blocks, "Second page provides genuine text but not first-page content"
    critical = [f for f in extracted.findings if f.code == "PDF_IMAGE_ONLY_PAGE_UNVERIFIED"]
    assert len(critical) == 1
    assert critical[0].locator.page == 1


def test_signed_pdf_v5_remains_unchanged_and_config_is_source_specific() -> None:
    baseline = HybridPdfParserAdapter()
    scoped = V22ScannedPdfHoldAdapter()
    assert baseline.parser_version == "5"
    assert baseline.config_hash != scoped.config_hash
    baseline_codes = {f.code for f in baseline.extract(_scan(), capture_ref="test://old").findings}
    assert "PDF_IMAGE_ONLY_PAGE_UNVERIFIED" not in baseline_codes


def test_source_pinned_seoultech_scan_remains_hold_in_full_staging(tmp_path: Path) -> None:
    payload = _scan()
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "V22A-003.pdf").write_bytes(payload)
    manifest = {
        "schema_version": "v22-staging/1",
        "sources": [
            {
                "source_id": "V22A-003",
                "local_path": "raw/V22A-003.pdf",
                "sha256": hashlib.sha256(payload).hexdigest(),
                "mime": "application/pdf",
                "parser_key": "v22_pdf_scanned_hold",
                "issuer": "SYNTHETIC SEOULTECH",
                "original_url": "https://example.invalid/scan",
                "programme_id": "SEOULTECH_SYNTHETIC",
                "cycle_id": "TEST_2027",
            }
        ],
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), "utf8")
    corpus = load_v22_staging(tmp_path, tmp_path / "manifest.json")
    result = corpus.ingest(corpus.entries[0])
    codes = {f.code for f in result.qa.findings}
    assert "PDF_IMAGE_ONLY_PAGE_UNVERIFIED" in codes
    assert result.qa.status == "HOLD"
    assert not result.document.blocks
    assert not hasattr(corpus, "build_corpus_index")
    assert not hasattr(corpus, "candidate_manifest")


def test_iccr_mixed_scan_pdf_staging_cannot_silently_pass(
    tmp_path: Path,
) -> None:
    """V22A-024: scanned Embassy poster followed by searchable catalogue text."""
    payload = _scan(mixed=True)
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "V22A-024.pdf").write_bytes(payload)
    source = {
        "source_id": "V22A-024",
        "local_path": "raw/V22A-024.pdf",
        "sha256": hashlib.sha256(payload).hexdigest(),
        "mime": "application/pdf",
        "parser_key": "v22_pdf_scanned_hold",
        "issuer": "SYNTHETIC ICCR HANOI POSTER",
        "original_url": "https://example.invalid/iccr",
        "programme_id": "ICCR_2026_SYNTHETIC",
        "cycle_id": "TEST_2026",
    }
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"schema_version": "v22-staging/1", "sources": [source]}),
        "utf8",
    )
    corpus = load_v22_staging(tmp_path, manifest)
    result = corpus.ingest(corpus.entries[0])
    assert result.document.blocks, "Searchable second page must survive extraction"
    page_holds = [f for f in result.qa.findings if f.code == "PDF_IMAGE_ONLY_PAGE_UNVERIFIED"]
    assert len(page_holds) == 1
    assert page_holds[0].locator is not None
    assert page_holds[0].locator.page == 1
    assert result.qa.status == "HOLD"
    assert not hasattr(corpus, "build_corpus_index")

    # Source-bound adapter cannot be bypassed through the general PDF parser.
    source["parser_key"] = "v22_pdf_hybrid"
    manifest.write_text(
        json.dumps({"schema_version": "v22-staging/1", "sources": [source]}),
        "utf8",
    )
    with pytest.raises(ValueError, match="source-bound article parser"):
        load_v22_staging(tmp_path, manifest)


def _vector_only() -> bytes:
    """A PDF page with drawn vector art but zero PDF text and image objects."""
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=(595, 842))
    pdf.setStrokeColorRGB(0.1, 0.2, 0.5)
    for n in range(12):
        pdf.circle(75 + n * 30, 400, 10, fill=0, stroke=1)
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


def _full_page_raster_with_overlay() -> bytes:
    """Full-page artwork and short printable overlay; text layer is incomplete."""
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=(595, 842))
    art = ImageReader(Image.new("RGB", (120, 180), color="white"))
    pdf.drawImage(art, 0, 0, width=595, height=842)
    pdf.drawString(60, 750, "Admissions 2026")
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


def test_vector_only_and_sparse_overlay_pages_fail_closed() -> None:
    adapter = V22ScannedPdfHoldAdapter()
    vectors = adapter.extract(_vector_only(), capture_ref="test://vector")
    code = "PDF_NO_GLYPHS_NO_RASTER_UNVERIFIED"
    holds = [f for f in vectors.findings if f.code == code]
    assert len(holds) == 1
    assert holds[0].severity == Severity.CRITICAL
    assert holds[0].locator is not None
    assert holds[0].locator.page == 1

    overlaid = adapter.extract(_full_page_raster_with_overlay(), capture_ref="test://overlay")
    code = "PDF_DOMINANT_RASTER_SPARSE_TEXT_UNVERIFIED"
    holds = [f for f in overlaid.findings if f.code == code]
    assert len(holds) == 1
    assert holds[0].severity == Severity.CRITICAL
    assert holds[0].locator is not None
    assert holds[0].locator.page == 1


@pytest.mark.parametrize(
    ("source_id", "family", "required_code"),
    [
        ("HLK-007", "vector", "PDF_NO_GLYPHS_NO_RASTER_UNVERIFIED"),
        ("V22A-005", "overlay", "PDF_DOMINANT_RASTER_SPARSE_TEXT_UNVERIFIED"),
        ("V22A-011", "scan", "PDF_IMAGE_ONLY_PAGE_UNVERIFIED"),
        ("V22A-028", "scan", "PDF_IMAGE_ONLY_PAGE_UNVERIFIED"),
    ],
)
def test_new_source_ids_are_scoped_to_fail_closed_staging(
    tmp_path: Path,
    source_id: str,
    family: str,
    required_code: str,
) -> None:
    payload = (
        _vector_only()
        if family == "vector"
        else _full_page_raster_with_overlay()
        if family == "overlay"
        else _scan()
    )
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / f"{source_id}.pdf").write_bytes(payload)
    source = {
        "source_id": source_id,
        "local_path": f"raw/{source_id}.pdf",
        "sha256": hashlib.sha256(payload).hexdigest(),
        "mime": "application/pdf",
        "parser_key": "v22_pdf_scanned_hold",
        "issuer": "SYNTHETIC SOURCE-PINNED PDF QA",
        "original_url": "https://example.invalid/probe",
        "programme_id": "NO_ADMISSION_SYNTHETIC",
        "cycle_id": "TEST_ONLY",
    }
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"schema_version": "v22-staging/1", "sources": [source]}),
        "utf8",
    )
    corpus = load_v22_staging(tmp_path, manifest)
    result = corpus.ingest(corpus.entries[0])
    assert result.qa.status == "HOLD"
    assert required_code in {f.code for f in result.qa.findings}
    assert not hasattr(corpus, "candidate_manifest")

    source["parser_key"] = "v22_pdf_hybrid"
    manifest.write_text(
        json.dumps({"schema_version": "v22-staging/1", "sources": [source]}),
        "utf8",
    )
    with pytest.raises(ValueError, match="source-bound article parser"):
        load_v22_staging(tmp_path, manifest)
