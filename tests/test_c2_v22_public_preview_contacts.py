"""V2.2 public-oriented preview cannot reveal international contact numbers."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

from reportlab.pdfgen import canvas

from sarag.app.v22_staging import load_v22_staging, mask_v22_preview_text


def test_outbound_international_phone_is_masked_without_erasing_award_terms() -> None:
    sample = (
        "Contact +82-42-865-2426 or +1 (212) 555-0100; "
        "admission@example.org; 2026-2027 cycle; stipend 2000 USD."
    )
    masked = mask_v22_preview_text(sample)
    assert "+82-42-865-2426" not in masked
    assert "+1 (212) 555-0100" not in masked
    assert "admission@example.org" not in masked
    assert masked.count("[PHONE]") == 2
    assert "2026-2027 cycle" in masked
    assert "2000 USD" in masked


def test_source_pinned_pdf_preview_recursively_masks_international_contacts(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    doc = canvas.Canvas(buffer)
    doc.drawString(80, 700, "Scholarship inquiries: +82-42-865-2426")
    doc.drawString(80, 680, "Scholarship applications 2026-2027")
    doc.showPage()
    doc.save()
    payload = buffer.getvalue()
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "V22A-005.pdf").write_bytes(payload)
    source = {
        "source_id": "V22A-005",
        "local_path": "raw/V22A-005.pdf",
        "sha256": hashlib.sha256(payload).hexdigest(),
        "mime": "application/pdf",
        "parser_key": "v22_pdf_scanned_hold",
        "issuer": "SYNTHETIC source-pinned PDF",
        "original_url": "https://example.invalid/preview",
        "programme_id": "NO_ADMISSION_TEST",
        "cycle_id": "TEST_2026",
    }
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"schema_version": "v22-staging/1", "sources": [source]}))
    corpus = load_v22_staging(tmp_path, manifest)
    result = corpus.ingest(corpus.entries[0])
    preview = json.dumps(corpus.preview(result, "V22A-005"))
    assert "+82-42-865-2426" not in preview
    assert "2026-2027" in preview
    assert "[PHONE]" in preview
