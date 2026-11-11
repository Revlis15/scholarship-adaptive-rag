"""V2.2 PDF/DOCX staging integration: synthetic bytes, no corpus admission.

This exercises the real staging loader + ParserService + QA + preview.
The original UPVD RAW remains off GitHub and has separate SHA-verified evidence.
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from reportlab.pdfgen import canvas

from sarag.app.v22_staging import load_v22_staging


def _synthetic_pdf() -> bytes:
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=(595, 842))
    pdf.drawString(60, 760, "Erasmus UPVD study mobility 2026")
    pdf.drawString(60, 735, "Applicants should verify their deadline with the issuer.")
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


def _synthetic_docx() -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = (
        f'<w:document xmlns:w="{ns}"><w:body>'
        "<w:p><w:r><w:t>UPVD mobility 2026</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>6 months</w:t></w:r></w:p>"
        "</w:tc></w:tr></w:tbl>"
        "</w:body></w:document>"
    )
    stream = io.BytesIO()
    with ZipFile(stream, "w") as docx:
        docx.writestr("word/document.xml", body)
    return stream.getvalue()


def _entry(sid: str, payload: bytes, mime: str, parser: str) -> dict[str, str]:
    return {
        "source_id": sid,
        "local_path": f"raw/{sid}.bin",
        "sha256": hashlib.sha256(payload).hexdigest(),
        "mime": mime,
        "parser_key": parser,
        "issuer": "SYNTHETIC UPVD TEST",
        "original_url": "https://example.invalid/upvd",
        "programme_id": "UPVD_SYNTHETIC_2026",
        "cycle_id": "2026_TEST",
    }


def test_pdf_and_docx_run_through_full_non_admitting_staging(tmp_path: Path) -> None:
    pdf, docx = _synthetic_pdf(), _synthetic_docx()
    sources = [
        _entry("V22G-054", pdf, "application/pdf", "v22_pdf_hybrid"),
        _entry(
            "V22G-055",
            docx,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "v22_docx_ooxml",
        ),
    ]
    (tmp_path / "raw").mkdir()
    for source, data in zip(sources, [pdf, docx], strict=True):
        (tmp_path / source["local_path"]).write_bytes(data)
    manifest = tmp_path / "inputs.json"
    manifest.write_text(
        json.dumps({"schema_version": "v22-staging/1", "sources": sources}),
        "utf-8",
    )
    corpus = load_v22_staging(tmp_path, manifest)
    assert len(corpus.entries) == 2
    results = {entry.source_id: corpus.ingest(entry) for entry in corpus.entries}

    pdf_result = results["V22G-054"]
    assert pdf_result.run.raw_sha256 == hashlib.sha256(pdf).hexdigest()
    assert pdf_result.document.blocks
    assert "UPVD" in " ".join(b.text for b in pdf_result.document.blocks)

    docx_result = results["V22G-055"]
    assert docx_result.run.raw_sha256 == hashlib.sha256(docx).hexdigest()
    assert "DOCX_TABLE_STRUCTURE_UNVERIFIED" in {
        f.code for f in docx_result.qa.findings
    }
    assert docx_result.qa.status == "HOLD"
    assert "UPVD" in " ".join(b.text for b in docx_result.document.blocks)
    assert corpus.preview(docx_result, "V22G-055")
    assert not hasattr(corpus, "candidate_manifest")
    assert not hasattr(corpus, "build_corpus_index")
