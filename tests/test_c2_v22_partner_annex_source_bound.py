"""Synthetic source-bound partner-annex C2 staging; no original RAW or admissions."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from pydantic import ValidationError
from reportlab.pdfgen import canvas

from sarag.app.v22_staging import load_v22_staging

PDF_IDS = ("HLK-002", "V22A-014", "HLK-004")
DOCX_IDS = ("HLK-005", "V22A-025")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _pdf() -> bytes:
    stream = io.BytesIO()
    writer = canvas.Canvas(stream, pagesize=(595, 842))
    writer.drawString(40, 730, "SYNTHETIC partner exchange programme 2027")
    writer.drawString(40, 705, "Applicant funding is not guaranteed")
    writer.showPage()
    writer.save()
    return stream.getvalue()


def _docx() -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xml = (
        f'<w:document xmlns:w="{ns}"><w:body>'
        "<w:p><w:r><w:t>SYNTHETIC form</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Applicant</w:t></w:r></w:p>"
        "</w:tc></w:tr></w:tbl></w:body></w:document>"
    )
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return stream.getvalue()


def _load(tmp_path: Path, sid: str, raw: bytes, key: str, mime: str):
    target = tmp_path / "raw"
    target.mkdir(exist_ok=True)
    (target / "annex.bin").write_bytes(raw)
    manifest = {
        "schema_version": "v22-staging/1",
        "sources": [
            {
                "source_id": sid,
                "local_path": "raw/annex.bin",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "mime": mime,
                "parser_key": key,
                "issuer": "SYNTHETIC TEST SOURCE",
                "original_url": "https://example.invalid/partner-annex",
                "programme_id": "TEST_PARTNER",
                "cycle_id": "2027_TEST",
            }
        ],
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return load_v22_staging(tmp_path, path)


@pytest.mark.parametrize("sid", PDF_IDS)
def test_pdf_annex_real_staging_provenance_and_no_admission(tmp_path: Path, sid: str) -> None:
    raw = _pdf()
    stage = _load(tmp_path, sid, raw, "v22_pdf_partner_annex", "application/pdf")
    result = stage.ingest(stage.entries[0])
    assert result.run.raw_sha256 == hashlib.sha256(raw).hexdigest()
    assert result.document.blocks
    assert all(block.locator.kind == "pdf" for block in result.document.blocks)
    assert all(block.locator.page == 1 for block in result.document.blocks)
    assert not hasattr(stage, "build_corpus_index")


@pytest.mark.parametrize("sid", DOCX_IDS)
def test_docx_annex_table_hold_and_no_admission(tmp_path: Path, sid: str) -> None:
    raw = _docx()
    stage = _load(tmp_path, sid, raw, "v22_docx_application_hold", DOCX_MIME)
    result = stage.ingest(stage.entries[0])
    assert result.qa.status == "HOLD"
    assert "DOCX_TABLE_STRUCTURE_UNVERIFIED" in {f.code for f in result.qa.findings}
    assert all(block.locator.kind == "docx" for block in result.document.blocks)
    assert not hasattr(stage, "candidate_manifest")


@pytest.mark.parametrize("sid", PDF_IDS)
def test_pdf_partner_cannot_bypass_source_bound_parser(tmp_path: Path, sid: str) -> None:
    with pytest.raises(ValidationError, match="source-bound article parser"):
        _load(tmp_path, sid, _pdf(), "v22_pdf_hybrid", "application/pdf")


@pytest.mark.parametrize("sid", DOCX_IDS)
def test_docx_partner_cannot_bypass_table_hold(tmp_path: Path, sid: str) -> None:
    with pytest.raises(ValidationError, match="source-bound article parser"):
        _load(tmp_path, sid, _docx(), "v22_docx_ooxml", DOCX_MIME)


@pytest.mark.parametrize(
    "sid,mime",
    [
        ("V22A-015", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("HLK-003", "image/png"),
    ],
)
def test_non_parser_media_must_remain_source_review_only(
    tmp_path: Path, sid: str, mime: str
) -> None:
    with pytest.raises(ValidationError):
        _load(tmp_path, sid, _pdf(), "v22_pdf_partner_annex", mime)
