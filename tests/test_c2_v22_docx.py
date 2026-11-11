"""C2 DOCX conservative OOXML parser, no hidden fields or invented pagination."""

from __future__ import annotations

import io
from zipfile import ZipFile

from sarag.adapters.parsers.v22_docx import V22DocxParserAdapter
from sarag.contracts.locators import DocxLocator
from sarag.domain.knowledge.models import BlockKind


def _docx(body: str) -> bytes:
    doc = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>" + body + "</w:body></w:document>"
    )
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", doc)
        archive.writestr("docProps/core.xml", "SECRET_PRIVATE")
    return stream.getvalue()


def test_docx_typed_original_body_position_and_no_core_metadata_leak() -> None:
    raw = _docx(
        "<w:p><w:r><w:t>Deadline 19/04/2025</w:t></w:r></w:p>"
        "<w:p><w:pPr><w:pStyle w:val='Heading1'/></w:pPr>"
        "<w:r><w:t>Scholarship</w:t></w:r></w:p>"
    )
    parser = V22DocxParserAdapter()
    assert parser.sniff(raw)
    result = parser.extract(raw, capture_ref="sha256:original")
    assert [b.text for b in result.blocks] == ["Deadline 19/04/2025", "Scholarship"]
    assert [b.locator for b in result.blocks] == [
        DocxLocator(body_block_index=1),
        DocxLocator(body_block_index=2),
    ]
    assert result.blocks[1].kind is BlockKind.HEADING
    assert "SECRET_PRIVATE" not in " ".join(b.text for b in result.blocks)
    assert not result.findings


def test_docx_table_is_critical_hold_not_silently_flattened() -> None:
    raw = _docx(
        "<w:p><w:r><w:t>Programme 2026</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>€900</w:t></w:r></w:p>"
        "</w:tc></w:tr></w:tbl>"
    )
    result = V22DocxParserAdapter().extract(raw, capture_ref="sha256:raw")
    assert [b.text for b in result.blocks] == ["Programme 2026"]
    assert "DOCX_TABLE_STRUCTURE_UNVERIFIED" in {f.code for f in result.findings}
    assert any(f.severity.value == "CRITICAL" for f in result.findings)


def test_docx_rejects_invalid_package_or_unresolved_track_changes() -> None:
    assert not V22DocxParserAdapter().sniff(b"invalid")
    broken = V22DocxParserAdapter().extract(b"invalid", capture_ref="raw")
    assert not broken.blocks and broken.findings[0].severity.value == "CRITICAL"
    tracked = _docx("<w:p><w:ins><w:r><w:t>Changed deadline</w:t></w:r></w:ins></w:p>")
    result = V22DocxParserAdapter().extract(tracked, capture_ref="raw")
    assert not result.blocks
    assert "DOCX_TRACKED_CHANGES_UNVERIFIED" in {f.code for f in result.findings}
