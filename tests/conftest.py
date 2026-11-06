from __future__ import annotations

import json
import os
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from contract_catalog import T_IDS
from sarag.app.bootstrap import Container, build_container
from sarag.domain.knowledge.parsing import (
    AllowListRequeueAuthorization,
    InMemoryExtractionRepository,
    ParserService,
    RetryPolicy,
)
from sarag.domain.knowledge.pipeline import IngestionResult
from sarag.domain.knowledge.ports import ParserAdapter
from sarag.domain.source.ports import SourceRegistryPort

# Writing a report is a request, never a side effect of running the tests (IR-11).
_REPORT_DIR = os.environ.get("SARAG_REPORT_DIR")
REPORT_DIR = Path(_REPORT_DIR) if _REPORT_DIR else None
_outcomes: dict[str, list[tuple[str, str]]] = defaultdict(list)
_evidence: dict[str, list[tuple[str, str]]] = defaultdict(list)


def _no_sleep(_: float) -> None:
    return None


@pytest.fixture
def container() -> Container:
    return build_container(sleep=_no_sleep)


REVIEWER = "reviewer-synthetic-A"
# Server-side review evidence registry: evidence_ref -> stored SHA-256 (synthetic digests).
EVIDENCE = {f"evidence://synthetic/review-{n}": str(n) * 64 for n in range(1, 6)}


@pytest.fixture
def reviewed() -> Container:
    """Container whose review authority knows one reviewer and five evidence refs (RB2)."""
    return build_container(sleep=_no_sleep, qa_reviewers=[REVIEWER], review_evidence=EVIDENCE)


def ingest(c: Container, case_name: str) -> IngestionResult:
    case = next(k for k in c.cases if k.name == case_name)
    return c.pipeline.ingest(
        case.source_id,
        UUID(case.variant_id),
        c.parser_profiles[case.parser_profile].config_hash,
        c.qa_profiles[case.qa_profile],
    )


def case_of(c: Container, name: str) -> Any:
    return next(k for k in c.cases if k.name == name)


def make_parser(
    c: Container,
    adapters: Iterable[ParserAdapter],
    *,
    max_attempts: int = 3,
    delays: list[float] | None = None,
    operators: Iterable[str] = (),
    registry: SourceRegistryPort | None = None,
) -> tuple[ParserService, InMemoryExtractionRepository]:
    runs = InMemoryExtractionRepository()
    sink = delays if delays is not None else []
    parser = ParserService(
        registry or c.registry,
        c.store,
        runs,
        adapters,
        retry=RetryPolicy(max_attempts=max_attempts),
        sleep=sink.append,
        requeue_auth=AllowListRequeueAuthorization(operators),
    )
    return parser, runs


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        for contract_id in getattr(report, "contract_ids", ()):
            _outcomes[contract_id].append((report.nodeid, report.outcome))
        for contract_id in getattr(report, "evidence_ids", ()):
            _evidence[contract_id].append((report.nodeid, report.outcome))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]):  # type: ignore[no-untyped-def]
    outcome = yield
    report = outcome.get_result()
    report.contract_ids = tuple(arg for mark in item.iter_markers("contract") for arg in mark.args)
    report.evidence_ids = tuple(arg for mark in item.iter_markers("evidence") for arg in mark.args)


def _status(tests: list[tuple[str, str]]) -> str:
    if not tests:
        return "NOT_RUN"
    if all(o == "passed" for _, o in tests):
        return "PASS"
    if any(o == "failed" for _, o in tests):
        return "FAIL"
    return "NOT_RUN"


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if not _outcomes and session.testscollected == 0:
        return
    rows = []
    for contract_id in [*T_IDS, *sorted(k for k in _outcomes if k not in T_IDS)]:
        tests = _outcomes.get(contract_id, [])
        status = _status(tests)
        evidence_tests = _evidence.get(contract_id, [])
        if status != "PASS":
            evidence = "-"
        elif evidence_tests and _status(evidence_tests) == "PASS":
            evidence = "FULL"
        else:
            evidence = "PARTIAL"
        rows.append(
            {
                "id": contract_id,
                "title": T_IDS.get(contract_id, ""),
                "status": status,
                "evidence": evidence if contract_id in T_IDS else "-",
                "tests": [{"nodeid": n, "outcome": o} for n, o in tests],
            }
        )
    if REPORT_DIR is None:
        return
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "contract_results.json").write_text(
        json.dumps({"data": "SYNTHETIC_ONLY", "results": rows}, indent=2), encoding="utf-8"
    )
    lines = [
        "# Contract test results (synthetic only)",
        "",
        "Status = pytest assertions for tests linked to the ID. Evidence = FULL only when a",
        "test marked as meeting the tab-70 evidence requirement passed; otherwise PARTIAL.",
        "",
        "| ID | Status | Evidence | Tests | Title |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['id']} | {r['status']} | {r['evidence']} | {len(r['tests'])} | {r['title']} |"
        for r in rows
    ]
    counts = {
        s: sum(1 for r in rows if r["id"] in T_IDS and r["status"] == s)
        for s in ("PASS", "FAIL", "NOT_RUN")
    }
    evidence = {
        e: sum(1 for r in rows if r["id"] in T_IDS and r["evidence"] == e)
        for e in ("FULL", "PARTIAL")
    }
    lines += ["", f"T-ID summary: {counts}", f"T-ID evidence: {evidence}"]
    (REPORT_DIR / "contract_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
