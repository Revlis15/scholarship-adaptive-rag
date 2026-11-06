"""CLI-first smoke (DF14 / E00 SANDBOX, NON_BENCHMARK) and the cross-OS manifest (D5)."""

from __future__ import annotations

import json

import pytest

from sarag.app.cli import main


@pytest.mark.contract("E00", "DF14")
def test_smoke_runs_all_synthetic_cases_as_expected(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["smoke"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "SANDBOX_DEV" and report["non_benchmark"] is True
    assert report["mismatches"] == []
    # 10 M1 cases + 5 M1-fix cases (t36_long_table, r3_unruled_table, r3_prose_control,
    # r5_vi_nfc, r5_vi_nfd) + 1 review-B1 case (b1_nested_injection).
    assert len(report["results"]) == 16


def test_verify_fixtures_and_registry(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["verify-fixtures"]) == 0
    assert json.loads(capsys.readouterr().out) == {"fixtures_ok": True, "problems": []}
    assert main(["registry"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["approved_sources"] == 0 and summary["source_count"] == 4


def test_ingest_unknown_case_is_a_usage_error() -> None:
    with pytest.raises(SystemExit):
        main(["ingest", "no-such-case"])


@pytest.mark.contract("T-R1-b", "D5", "T-RB5-h")
def test_derived_manifest_is_deterministic_and_has_no_run_local_ids(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["manifest"]) == 0
    first = capsys.readouterr().out
    assert main(["manifest"]) == 0
    second = capsys.readouterr().out
    assert first == second
    manifest = json.loads(first)
    # RB-5 (r3.2): chunk/chunkset identities changed, so the manifest schema is v2.
    assert manifest["schema"] == "derived-manifest-v2" and len(manifest["cases"]) == 16
    ok = next(c for c in manifest["cases"] if c["case"] == "t06_table_ok")
    assert {"parser_run_id", "document_sha256", "block_ids", "chunk_payload_sha256"} <= set(ok)
    assert "execution_attempt_id" not in first and "qa_assessment_id" not in first


@pytest.mark.contract("E00", "DF14", "PC08", "A07", "A08")
def test_index_sandbox_builds_a_deterministic_validated_sandbox_index(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["index-sandbox"]) == 0
    first = capsys.readouterr().out
    assert main(["index-sandbox"]) == 0
    assert capsys.readouterr().out == first  # fresh process state, identical build
    report = json.loads(first)
    assert report["schema"] == "derived-index-manifest-v1"
    assert (report["mode"], report["non_benchmark"], report["status"]) == (
        "SANDBOX_DEV",
        True,
        "VALIDATED",
    )
    assert report["idempotent"] is True
    assert all(k["passed"] for k in report["postbuild_checks"])
    # the 9 PARSED fixtures; HOLD and failed extractions never enter the manifest
    assert len(report["cases"]) == 9
    assert {"t06_table_missing_note", "r3_unruled_table", "t05_truncated"}.isdisjoint(
        c["case"] for c in report["cases"]
    )
    (stage,) = report["stage_reports"]
    assert stage["entry_count"] == sum(len(c["chunk_ids"]) for c in report["cases"])
    for word in ("recall", "mrr", "ndcg", "bm25", "gold", "qrel"):
        assert word not in first.lower()
