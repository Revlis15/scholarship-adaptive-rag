"""Synthetic-only V2.2 staging integration tests.

The staging code runs actual ParserService -> QA -> structure-aware PREVIEW, never
the PC07 admitted ChunkSet, a candidate release or BM25/Dense builders.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from sarag.app.v22_staging import V22StagingIntegrityError, load_v22_staging


def _entry(
    source_id: str,
    payload: bytes,
    filename: str,
    parser: str,
    mime: str,
    *,
    cycle: str,
) -> tuple[dict, bytes]:
    return (
        {
            "source_id": source_id,
            "local_path": filename,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "mime": mime,
            "parser_key": parser,
            "issuer": "HUST PUBLIC TEST ONLY",
            "original_url": f"https://example.invalid/{source_id}",
            "programme_id": source_id,
            "cycle_id": cycle,
        },
        payload,
    )


def _staging(tmp_path: Path) -> tuple[Path, Path]:
    soict = (
        "<!doctype html><html><body class='nav-dropdown'><main>"
        "<div class='entry-content'><p>Samsung STP prioritizes IT3680</p>"
        "<h2>Thông tin học bổng thạc sĩ Samsung STP</h2>"
        "<ul><li>Maximum 6.000 USD</li><li>Deadline 18/10/2026</li></ul>"
        "<p>HR contact staff@example.invalid</p></div>"
        "<aside><p>Other scholarship 2028</p></aside></main></body></html>"
    ).encode()
    hust = (
        "<!doctype html><html><body><div class='bodytext'>"
        "<p>Company visit registration 13 November 2026</p>"
        "<div><span>ĐẶC BIỆT: CƠ HỘI HỌC BỔNG LGD TRACK 2026</span>"
        "<span>50 triệu đồng/sinh viên, tốt nghiệp năm 2027</span></div>"
        "</div><div class='related'>Unrelated 2029 scholarship</div></body></html>"
    ).encode()
    ctsv = json.dumps(
        {
            "RespCode": 0,
            "ScholarshipInfo": {
                "Title": "Nhat Minh 2026",
                "Content": "<p>GPA 2025.1 and 2025.2 >= 2.5</p>",
                "Deadline": "2026-11-06 23:55:00",
                "Quantity": 10,
                "CreateMail": "private@example.invalid",
            },
        }
    ).encode()
    members = [
        _entry(
            "V22G-004",
            soict,
            "raw/stp.html",
            "soict_stp_2026_policy",
            "text/html",
            cycle="STP_MASTER_SECOND_2026",
        ),
        _entry(
            "HUC-002",
            hust,
            "raw/lgd.html",
            "hust_lgd_2026_policy",
            "text/html",
            cycle="LGD_TRACK_2026",
        ),
        _entry(
            "V22J-266",
            ctsv,
            "raw/ctsv.json",
            "ctsv_scholarship_json",
            "application/json",
            cycle="NHAT_MINH_2026",
        ),
    ]
    (tmp_path / "raw").mkdir(parents=True)
    for record, payload in members:
        (tmp_path / record["local_path"]).write_bytes(payload)
    manifest = tmp_path / "staging.json"
    manifest.write_text(
        json.dumps({"schema_version": "v22-staging/1", "sources": [x[0] for x in members]}),
        "utf-8",
    )
    return tmp_path, manifest


def test_three_publisher_adapter_types_run_through_real_parser_service(tmp_path: Path) -> None:
    root, manifest = _staging(tmp_path)
    corpus = load_v22_staging(root, manifest)
    assert len(corpus.entries) == 3
    assert corpus.registry.source_count == 3
    texts: dict[str, str] = {}
    for entry in corpus.entries:
        result = corpus.ingest(entry)
        assert result.run.raw_sha256 == entry.raw_sha256
        assert result.document.blocks
        assert result.run.parser_id == entry.parser.parser_id
        assert result.run.config_hash == entry.parser.config_hash
        texts[entry.source_id] = " ".join(block.text for block in result.document.blocks)
        preview = corpus.preview(result, entry.source_id)
        assert preview
        assert all(p["chunk_id"].startswith("PREVIEW-") for p in preview)
        assert all(p["source_id"] == entry.source_id for p in preview)
    assert "6.000 USD" in texts["V22G-004"]
    assert "Other scholarship 2028" not in texts["V22G-004"]
    assert "staff@example.invalid" not in texts["V22G-004"]
    assert "13 November 2026" not in texts["HUC-002"]
    assert "50 triệu" in texts["HUC-002"]
    assert "Unrelated 2029" not in texts["HUC-002"]
    assert "GPA 2025.1" in texts["V22J-266"]
    assert "private@example.invalid" not in texts["V22J-266"]
    assert not hasattr(corpus, "build_corpus_index")
    assert not hasattr(corpus, "candidate_manifest")


def test_sha_mismatch_aborts_before_parse(tmp_path: Path) -> None:
    root, manifest = _staging(tmp_path)
    (root / "raw/stp.html").write_bytes(b"<p>TAMPERED</p>")
    with pytest.raises(V22StagingIntegrityError, match="SHA-256 mismatch"):
        load_v22_staging(root, manifest)


@pytest.mark.parametrize("bad_path", ["../outside.html", "/etc/passwd", "raw/nonexistent.html"])
def test_missing_or_unsafe_path_aborts(tmp_path: Path, bad_path: str) -> None:
    root, manifest = _staging(tmp_path)
    raw = json.loads(manifest.read_text("utf-8"))
    raw["sources"][0]["local_path"] = bad_path
    manifest.write_text(json.dumps(raw), "utf-8")
    with pytest.raises(V22StagingIntegrityError, match="RAW path invalid"):
        load_v22_staging(root, manifest)


def test_duplicate_source_ids_and_mime_rejected(tmp_path: Path) -> None:
    root, manifest = _staging(tmp_path)
    raw = json.loads(manifest.read_text("utf-8"))
    raw["sources"].append(raw["sources"][0])
    manifest.write_text(json.dumps(raw), "utf-8")
    with pytest.raises(V22StagingIntegrityError, match="duplicate source ID"):
        load_v22_staging(root, manifest)
    raw["sources"].pop()
    raw["sources"][0]["mime"] = "application/json"
    manifest.write_text(json.dumps(raw), "utf-8")
    with pytest.raises(ValidationError, match="parser MIME mismatch"):
        load_v22_staging(root, manifest)


def test_manifest_order_does_not_change_root_sha(tmp_path: Path) -> None:
    root, manifest = _staging(tmp_path)
    first = load_v22_staging(root, manifest)
    raw = json.loads(manifest.read_text("utf-8"))
    raw["sources"].reverse()
    manifest.write_text(json.dumps(raw), "utf-8")
    second = load_v22_staging(root, manifest)
    assert first.root_sha256 == second.root_sha256


def test_root_not_verified_yields_hold_not_fallback_to_unrelated_content(tmp_path: Path) -> None:
    root, manifest = _staging(tmp_path)
    raw = json.loads(manifest.read_text("utf-8"))
    unrelated = b"<!doctype html><html><body><main>Other news</main></body></html>"
    raw["sources"][0]["sha256"] = hashlib.sha256(unrelated).hexdigest()
    (root / "raw/stp.html").write_bytes(unrelated)
    manifest.write_text(json.dumps(raw), "utf-8")
    corpus = load_v22_staging(root, manifest)
    result = corpus.ingest(corpus.entries[0])
    assert result.qa.status == "HOLD"
    assert not result.document.blocks
    assert "HUST_ARTICLE_ROOT_UNVERIFIED" in {f.code for f in result.qa.findings}


@pytest.mark.parametrize(
    ("source_id", "wrong_parser"),
    [
        ("V22G-004", "soict_article"),
        ("V22G-004", "hust_news_article"),
        ("HUC-002", "hust_news_article"),
        ("HUC-002", "soict_article"),
    ],
)
def test_exact_scholarship_policy_parser_cannot_be_bypassed(
    tmp_path: Path, source_id: str, wrong_parser: str
) -> None:
    root, manifest = _staging(tmp_path)
    raw = json.loads(manifest.read_text("utf-8"))
    record = next(x for x in raw["sources"] if x["source_id"] == source_id)
    record["parser_key"] = wrong_parser
    manifest.write_text(json.dumps(raw), "utf-8")
    with pytest.raises(ValidationError, match="may not be bypassed"):
        load_v22_staging(root, manifest)


@pytest.mark.parametrize(
    ("source_id", "parser"),
    [
        ("HUC-019", "cied_article"),
        ("HUC-020", "hust_lgd_2026_policy"),
        ("V22G-050", "fami_article"),
    ],
)
def test_article_parser_source_binding_blocks_wrong_issuer(
    tmp_path: Path, source_id: str, parser: str
) -> None:
    root, manifest = _staging(tmp_path)
    raw = json.loads(manifest.read_text("utf-8"))
    record = raw["sources"][2]
    record["source_id"] = source_id
    record["parser_key"] = parser
    record["mime"] = "text/html"  # reach source-binding validation, not the MIME guard
    manifest.write_text(json.dumps(raw), "utf-8")
    with pytest.raises(ValidationError, match="source-bound article parser"):
        load_v22_staging(root, manifest)


@pytest.mark.parametrize(
    ("source_id", "wrong_parser"),
    [
        ("V22G-050", "soict_article"),
        ("HUC-019", "hust_news_article"),
        ("HUC-020", "hust_news_article"),
        ("HUC-021", "hust_news_article"),
    ],
)
def test_audited_publisher_policy_cannot_be_bypassed(
    tmp_path: Path, source_id: str, wrong_parser: str
) -> None:
    root, manifest = _staging(tmp_path)
    raw = json.loads(manifest.read_text("utf-8"))
    record = raw["sources"][2]
    record["source_id"] = source_id
    record["mime"] = "text/html"
    record["parser_key"] = wrong_parser
    manifest.write_text(json.dumps(raw), "utf-8")
    with pytest.raises(ValidationError, match="may not be bypassed"):
        load_v22_staging(root, manifest)


def _add_synthetic_soon_gil(tmp_path: Path) -> tuple[Path, Path]:
    root, manifest = _staging(tmp_path)
    payload = (
        "<!doctype html><html><body><div class='bodytext'>"
        "<strong>Số lượng:</strong> 7 suất (3 suất 10 triệu đồng)"
        "<strong>Điều kiện:</strong><ul><li>Vi điện tử HUST</li></ul>"
        "<strong>Hồ sơ:</strong> trên QLĐT"
        "<strong>Hạn đăng ký 03/11/2026</strong>."
        "<strong>Thắc mắc liên hệ</strong>"
        "<p>Email: staff@example.invalid, SĐT: 0123456789</p>"
        "</div></body></html>"
    ).encode()
    record, _ = _entry(
        "V22G-005",
        payload,
        "raw/soon_gil.html",
        "soon_gil_yoon_2026_policy",
        "text/html",
        cycle="SOON_GIL_YOON_2026",
    )
    (root / record["local_path"]).write_bytes(payload)
    data = json.loads(manifest.read_text("utf-8"))
    data["sources"].append(record)
    manifest.write_text(json.dumps(data), "utf-8")
    return root, manifest


def test_soon_gil_private_staff_contacts_never_reach_staging_preview(tmp_path: Path) -> None:
    root, manifest = _add_synthetic_soon_gil(tmp_path)
    corpus = load_v22_staging(root, manifest)
    entry = next(e for e in corpus.entries if e.source_id == "V22G-005")
    result = corpus.ingest(entry)
    assert result.qa.status == "PASS"
    content = " ".join(b.text for b in result.document.blocks)
    assert "Vi điện tử" in content
    assert "7 suất" in content and "03/11/2026" in content
    assert "0123456789" not in content
    assert "staff@example.invalid" not in content
    assert not any(f.severity.value == "CRITICAL" for f in result.qa.findings)
    assert "0123456789" not in " ".join(p["text"] for p in corpus.preview(result, entry.source_id))


def test_soon_gil_can_not_bypass_source_specific_privacy_parser(tmp_path: Path) -> None:
    root, manifest = _add_synthetic_soon_gil(tmp_path)
    data = json.loads(manifest.read_text("utf-8"))
    record = next(x for x in data["sources"] if x["source_id"] == "V22G-005")
    record["parser_key"] = "hust_news_article"
    manifest.write_text(json.dumps(data), "utf-8")
    with pytest.raises(ValidationError, match="may not be bypassed"):
        load_v22_staging(root, manifest)
