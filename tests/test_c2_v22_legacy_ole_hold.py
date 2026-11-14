"""V2.2 legacy .doc source only: complete staging HOLD, never fabricated DOCX locators."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from sarag.adapters.parsers.v22_ole_doc import OLE_CFB_MAGIC, V22LegacyWordDocHoldAdapter
from sarag.app.v22_staging import V22StagingInput, V22StagingIntegrityError, load_v22_staging


def _payload() -> bytes:
    # Synthetic CFB-signature bytes; NO actual applicant/source document in CI.
    return OLE_CFB_MAGIC + bytes(512)


def _source(payload: bytes) -> dict[str, str]:
    return {
        "source_id": "V22A-016",
        "local_path": "raw/V22A-016.doc",
        "sha256": hashlib.sha256(payload).hexdigest(),
        "mime": "application/msword",
        "parser_key": "v22_ole_doc_hold",
        "issuer": "SYNTHETIC RUSE ORIGINAL OLE",
        "original_url": "https://example.invalid/ruse",
        "programme_id": "RUSE_SYNTHETIC",
        "cycle_id": "TEST_2026",
    }


def test_legacy_doc_and_ooxml_signatures_are_not_confused() -> None:
    adapter = V22LegacyWordDocHoldAdapter()
    assert adapter.sniff(_payload())
    assert not adapter.sniff(bytes.fromhex("504b0304") + b"fake DOCX")
    assert adapter.mimes == frozenset({"application/msword"})
    ext = adapter.extract(_payload(), capture_ref="sha256:synthetic")
    assert ext.blocks == []
    assert [finding.code for finding in ext.findings] == [
        "LEGACY_OLE_DOC_ORIGINAL_TABLE_LOCATOR_UNVERIFIED"
    ]
    assert ext.findings[0].locator is None
    assert ext.findings[0].severity == "CRITICAL"


def test_ole_original_flows_through_staging_parser_service_as_hold(tmp_path: Path) -> None:
    payload = _payload()
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "V22A-016.doc").write_bytes(payload)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"schema_version": "v22-staging/1", "sources": [_source(payload)]}),
        "utf8",
    )
    corpus = load_v22_staging(tmp_path, manifest)
    assert len(corpus.entries) == 1
    result = corpus.ingest(corpus.entries[0])
    assert result.run.raw_sha256 == hashlib.sha256(payload).hexdigest()
    assert result.run.parser_id == "v22-legacy-word-ole-hold"
    assert not result.document.blocks
    assert result.qa.status == "HOLD"
    assert "LEGACY_OLE_DOC_ORIGINAL_TABLE_LOCATOR_UNVERIFIED" in {
        finding.code for finding in result.qa.findings
    }
    assert not hasattr(corpus, "build_corpus_index")
    assert not hasattr(corpus, "candidate_manifest")


def test_legacy_doc_parser_is_bound_to_exact_ruse_source_and_mime() -> None:
    source = _source(_payload())
    source["source_id"] = "V22A-017"
    with pytest.raises(ValueError, match="source-bound article parser"):
        V22StagingInput.model_validate(source)

    source = _source(_payload())
    source["parser_key"] = "v22_docx_ooxml"
    source["mime"] = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    with pytest.raises(ValueError, match="source-bound article parser"):
        V22StagingInput.model_validate(source)

    source = _source(_payload())
    source["mime"] = "application/pdf"
    with pytest.raises(ValueError, match="MIME mismatch"):
        V22StagingInput.model_validate(source)


def test_legacy_doc_original_checksum_failure_blocks_staging(tmp_path: Path) -> None:
    payload = _payload()
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "V22A-016.doc").write_bytes(payload + b"tampered")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"schema_version": "v22-staging/1", "sources": [_source(payload)]}),
        "utf8",
    )
    with pytest.raises(V22StagingIntegrityError, match="SHA-256 mismatch"):
        load_v22_staging(tmp_path, manifest)
