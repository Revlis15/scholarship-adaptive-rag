"""C2: public contacts must be masked in outbound text, never mutated in RAW."""

from __future__ import annotations

import re
import json
import hashlib
from pathlib import Path

import pytest

from sarag.app.v22_staging import load_v22_staging
from sarag.domain.knowledge.contacts import (
    PHONE_MASK,
    mask_for_embedding,
    mask_person_contacts,
    mask_phone_contacts,
)


@pytest.mark.parametrize("source_id", ["HUC-001", "HUC-005", "HUC-010"])
def test_pinned_hust_raw_outbound_contacts_are_masked(source_id: str) -> None:
    root = Path("/mnt/data/V22_C2_BATCH3_2026-11-11")
    if not (root / "staging_inputs.json").exists():
        pytest.skip("private RAW fixture absent; synthetic controls still run in CI")
    corpus = load_v22_staging(root, root / "staging_inputs.json")
    entry = next(item for item in corpus.entries if item.source_id == source_id)
    result = corpus.ingest(entry)
    assert result.qa.status == "PASS"
    text = " ".join(block.text for block in result.document.blocks)
    for masked in (mask_for_embedding(text), mask_person_contacts(text)):
        assert PHONE_MASK in masked
        assert not re.search(r"(?<!\d)0[235789](?:[\s.\-]?\d){8,10}(?!\d)", masked)


@pytest.mark.parametrize(
    ("input_text", "expected"),
    [
        ("Liên hệ: 0912 345 678", "Liên hệ: [PHONE]"),
        ("Tel: 024 1234 5678", "Tel: [PHONE]"),
        ("Phone +84 912 345 678", "Phone [PHONE]"),
        ("Hạn 03/11/2026 và 10.000.000 VNĐ", "Hạn 03/11/2026 và 10.000.000 VNĐ"),
        ("03.000.000.000 đồng", "03.000.000.000 đồng"),
        ("0800 123 456", "[PHONE]"),
    ],
)
def test_phone_outbound_mask_controls(input_text: str, expected: str) -> None:
    assert mask_phone_contacts(input_text) == expected
    assert mask_for_embedding(input_text) == expected
    assert mask_person_contacts(input_text) == expected


def test_v22_staging_preview_masks_every_nested_realistic_contact(tmp_path: Path) -> None:
    """The staging preview is an outbound/export boundary, not protected RAW."""
    html = (
        "<!doctype html><html><body><div class='bodytext'>"
        "<p>Student exchange eligibility: 2027</p>"
        "<p>Liên hệ: 0912 345 678 và person@example.edu</p>"
        "</div></body></html>"
    ).encode()
    root = tmp_path / "raw"
    root.mkdir()
    (root / "source.html").write_bytes(html)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "v22-staging/1",
                "sources": [
                    {
                        "source_id": "HUC-001",
                        "local_path": "raw/source.html",
                        "sha256": hashlib.sha256(html).hexdigest(),
                        "mime": "text/html",
                        "parser_key": "hust_news_article",
                        "issuer": "HUST SYNTHETIC",
                        "original_url": "https://example.invalid/article",
                        "programme_id": "AOTULE_TEST",
                        "cycle_id": "2027_TEST",
                    }
                ],
            }
        ),
        "utf-8",
    )
    corpus = load_v22_staging(tmp_path, manifest)
    ingested = corpus.ingest(corpus.entries[0])
    original = " ".join(b.text for b in ingested.document.blocks)
    assert "0912 345 678" in original  # internal provenance remains immutable
    preview = corpus.preview(ingested, "HUC-001")
    exported = json.dumps(preview, ensure_ascii=False)
    assert "0912 345 678" not in exported
    assert "person@example.edu" not in exported
    assert PHONE_MASK in exported
    assert "[EMAIL]" in exported
    assert "Student exchange eligibility" in exported
