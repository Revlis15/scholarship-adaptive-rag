from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from uuid import UUID

import pytest

from contract_catalog import T_IDS
from sarag.app.bootstrap import Container, build_container
from sarag.domain.knowledge.pipeline import IngestionResult

REPORT_DIR = Path(__file__).resolve().parents[1] / "reports"
_outcomes: dict[str, list[tuple[str, str]]] = defaultdict(list)


@pytest.fixture
def container() -> Container:
    return build_container()


def ingest(c: Container, case_name: str) -> IngestionResult:
    case = next(k for k in c.cases if k.name == case_name)
    return c.pipeline.ingest(
        case.source_id,
        UUID(case.variant_id),
        c.parser_profiles[case.parser_profile].config_hash,
        c.qa_profiles[case.qa_profile],
    )


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        ids = getattr(report, "contract_ids", ())
        for contract_id in ids:
            _outcomes[contract_id].append((report.nodeid, report.outcome))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]):  # type: ignore[no-untyped-def]
    outcome = yield
    report = outcome.get_result()
    report.contract_ids = tuple(arg for mark in item.iter_markers("contract") for arg in mark.args)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if not _outcomes and session.testscollected == 0:
        return
    rows = []
    for contract_id in [*T_IDS, *sorted(k for k in _outcomes if k not in T_IDS)]:
        tests = _outcomes.get(contract_id, [])
        if not tests:
            status = "NOT_RUN"
        elif all(o == "passed" for _, o in tests):
            status = "PASS"
        elif any(o == "failed" for _, o in tests):
            status = "FAIL"
        else:
            status = "NOT_RUN"
        rows.append(
            {
                "id": contract_id,
                "title": T_IDS.get(contract_id, ""),
                "status": status,
                "tests": [{"nodeid": n, "outcome": o} for n, o in tests],
            }
        )
    REPORT_DIR.mkdir(exist_ok=True)
    (REPORT_DIR / "contract_results.json").write_text(
        json.dumps({"data": "SYNTHETIC_ONLY", "results": rows}, indent=2), encoding="utf-8"
    )
    lines = [
        "# V3.1 contract test results (synthetic only)",
        "",
        "| ID | Status | Tests | Title |",
        "|---|---|---|---|",
    ]
    lines += [f"| {r['id']} | {r['status']} | {len(r['tests'])} | {r['title']} |" for r in rows]
    counts = {
        s: sum(1 for r in rows if r["id"] in T_IDS and r["status"] == s)
        for s in ("PASS", "FAIL", "NOT_RUN")
    }
    lines += ["", f"T-ID summary: {counts}"]
    (REPORT_DIR / "contract_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
