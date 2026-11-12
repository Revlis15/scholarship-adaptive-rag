"""Synthetic source-bound reviewer manifest tests; no real Ruse RAW in CI."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
mod = importlib.import_module("v22_ruse_conversion_cell_evidence")


def _source_summary() -> dict[str, object]:
    return {
        "original_sha256": mod.SOURCE_SHA256,
        "converted_pages": mod.EXPECTED_PAGES,
        "conversion_sha256": "a" * 64,
        "cross_page_title_continuations": [],
    }


def _fake_page(codes: list[str], *, missing_cell: bool = False) -> SimpleNamespace:
    texts = [[code, "SYNTHETIC TEACHER", "5", "SYNTHETIC PERSON", "YES", "YES"] for code in codes]
    geometry = [
        SimpleNamespace(
            cells=[
                (
                    None
                    if missing_cell and i == 0 and j == 0
                    else (10.0 + j * 20, 50.0, 30.0 + j * 20, 80.0)
                )
                for j in range(6)
            ]
        )
        for i, _ in enumerate(codes)
    ]
    table = SimpleNamespace(extract=lambda: texts, rows=geometry)
    return SimpleNamespace(width=595.0, height=842.0, find_tables=lambda **kwargs: [table])


def _mock_source(monkeypatch: pytest.MonkeyPatch, pages: list[SimpleNamespace]) -> None:
    monkeypatch.setattr(mod, "audit", lambda *_: _source_summary())
    context = MagicMock()
    context.__enter__.return_value = SimpleNamespace(pages=pages)
    monkeypatch.setattr(mod.pdfplumber, "open", lambda *_: context)


def test_review_only_manifest_contains_804_digests_and_never_raw_cell_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    codes = [f"S{i:05d}" for i in range(134)]
    pages = [
        _fake_page(codes[:30]),
        _fake_page(codes[30:60]),
        _fake_page(codes[60:90]),
        _fake_page(codes[90:120]),
        _fake_page(codes[120:]),
    ]
    _mock_source(monkeypatch, pages)
    manifest = mod.cell_manifest(
            Path("unused.doc"), Path("unused.pdf"), expected_conversion_sha256="a" * 64
        )
    payload = json.dumps(manifest)
    assert manifest["rows_with_six_cell_boxes"] == 134
    assert manifest["cells_with_text_hash_and_bbox"] == 804
    assert manifest["original_ole_cell_locator"] == "NOT_VERIFIED"
    assert manifest["public_citation_eligible"] is False
    assert "SYNTHETIC TEACHER" not in payload
    assert "SYNTHETIC PERSON" not in payload


def test_missing_conversion_cell_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    codes = [f"S{i:05d}" for i in range(134)]
    pages = [
        _fake_page(codes[:30], missing_cell=True),
        _fake_page(codes[30:60]),
        _fake_page(codes[60:90]),
        _fake_page(codes[90:120]),
        _fake_page(codes[120:]),
    ]
    _mock_source(monkeypatch, pages)
    with pytest.raises(mod.RuseSourceHold, match="missing conversion cell"):
        mod.cell_manifest(
            Path("unused.doc"), Path("unused.pdf"), expected_conversion_sha256="a" * 64
        )


def test_duplicate_course_code_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    codes = [f"S{i:05d}" for i in range(133)] + ["S00000"]
    pages = [
        _fake_page(codes[:30]),
        _fake_page(codes[30:60]),
        _fake_page(codes[60:90]),
        _fake_page(codes[90:120]),
        _fake_page(codes[120:]),
    ]
    _mock_source(monkeypatch, pages)
    with pytest.raises(mod.RuseSourceHold, match="incomplete or duplicated"):
        mod.cell_manifest(
            Path("unused.doc"), Path("unused.pdf"), expected_conversion_sha256="a" * 64
        )


def test_conversion_hash_drift_blocks_reviewer_cell_manifest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_source(monkeypatch, [])
    with pytest.raises(mod.RuseSourceHold, match="converted PDF SHA-256 mismatch"):
        mod.cell_manifest(
            Path("unused.doc"), Path("unused.pdf"), expected_conversion_sha256="b" * 64
        )
