"""CLI-first smoke (DF14 / E00 SANDBOX, NON_BENCHMARK)."""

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
    assert len(report["results"]) == 10


def test_verify_fixtures_and_registry(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["verify-fixtures"]) == 0
    assert json.loads(capsys.readouterr().out) == {"fixtures_ok": True, "problems": []}
    assert main(["registry"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["approved_sources"] == 0 and summary["source_count"] == 4


def test_ingest_unknown_case_is_a_usage_error() -> None:
    with pytest.raises(SystemExit):
        main(["ingest", "no-such-case"])
