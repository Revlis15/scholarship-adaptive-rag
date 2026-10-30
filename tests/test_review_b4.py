"""PR #2 review D565 (HEAD 3cfe51a) B4: a HUMAN_REVIEW PASS must not make uncovered WARN
findings indexable (V32-07: WARN without a permitted exclusion is treated as HOLD).

Written before the fix; isolated from the B3 tests.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from conftest import EVIDENCE, REVIEWER, ingest
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import new_uuid4
from sarag.domain.index.models import BuildMode, ChunkRequest
from sarag.domain.knowledge.models import (
    AssessorKind,
    BlockKind,
    Finding,
    ParseQA,
    PermittedExclusion,
    QAAssessment,
    Severity,
)
from sarag.domain.knowledge.pipeline import IngestionResult

REF = "evidence://synthetic/review-4"


def _review(
    c: Container, result: IngestionResult, qa: ParseQA, exclusions: list[PermittedExclusion]
) -> QAAssessment:
    return c.assessments.record(
        result.run.parser_run_id,
        c.qa_profiles["SYN_HTML_LISTS_V1"],  # the active profile of t32_lists_complete
        qa,
        assessor_kind=AssessorKind.HUMAN_REVIEW,
        permitted_exclusions=exclusions,
        reviewer_ref=REVIEWER,
        evidence_ref=REF,
        evidence_sha256=EVIDENCE[REF],
    )


def _held(c: Container, result: IngestionResult) -> None:
    with pytest.raises(ContractError) as exc:
        c.chunker.chunk(
            ChunkRequest(
                parser_run_id=result.run.parser_run_id,
                config_hash=c.chunker.config_hash,
                allowlisted_spans=result.document.locators,
                build_mode=BuildMode.SANDBOX_DEV,
            )
        )
    assert exc.value.code is ErrorCode.QUALITY_HOLD


@pytest.mark.contract("REVIEW-B4", "V32-07", "RB2")
def test_human_pass_with_uncovered_parser_warn_is_rejected(reviewed: Container) -> None:
    result = ingest(reviewed, "t32_lists_complete")
    assert any(f.severity is Severity.WARN for f in result.qa.findings)
    qa = ParseQA(status="PASS", findings=result.qa.findings, critical_omissions=[])
    with pytest.raises(ContractError) as exc:
        _review(reviewed, result, qa, exclusions=[])  # WARN left without any exclusion
    assert exc.value.code is ErrorCode.INPUT_INVALID
    assert reviewed.assessments.effective(result.run.parser_run_id) == result.assessment


@pytest.mark.contract("REVIEW-B4", "V32-07", "RB2")
def test_human_pass_with_an_added_uncovered_warn_is_rejected(reviewed: Container) -> None:
    result = ingest(reviewed, "t32_lists_complete")
    lists = [b for b in result.document.blocks if b.kind is BlockKind.LIST]
    added = Finding(
        code="REVIEWER_NOTED",
        severity=Severity.WARN,
        message="reviewer noted a problem but did not document an exclusion",
        locator=lists[0].locator,
    )
    profile = reviewed.qa_profiles["SYN_HTML_LISTS_V1"]
    qa = ParseQA(status="PASS", findings=[*result.qa.findings, added], critical_omissions=[])
    with pytest.raises(ContractError) as exc:
        _review(reviewed, result, qa, exclusions=list(profile.permitted_exclusions))
    assert exc.value.code is ErrorCode.INPUT_INVALID


@pytest.mark.contract("REVIEW-B4", "V32-07")
def test_stored_pass_with_uncovered_warn_never_allows_indexing() -> None:
    warn = Finding(code="SOME_WARN", severity=Severity.WARN, message="x")
    stored = QAAssessment(
        qa_assessment_id=new_uuid4(),
        parser_run_id="a" * 64,
        qa_profile_id="P",
        qa_profile_version="1",
        assessment_revision=2,
        submission_key="b" * 64,
        status="PASS",
        findings=[warn],
        critical_omissions=[],
        assessor_kind=AssessorKind.HUMAN_REVIEW,
        assessed_at=datetime.now(UTC),
        reviewer_ref=REVIEWER,
        evidence_ref=REF,
        evidence_sha256=EVIDENCE[REF],
    )
    assert not stored.allows_indexing
    covered = stored.model_copy(
        update={
            "permitted_exclusions": [
                PermittedExclusion(finding_code="SOME_WARN", reason="ok", excluded_from_index=False)
            ]
        }
    )
    assert covered.allows_indexing  # control: a documented exclusion makes it indexable


@pytest.mark.contract("REVIEW-B4", "V32-07", "PC07")
def test_uncovered_warn_pass_cannot_reach_chunks(reviewed: Container) -> None:
    """Read-time gate: even if such a record reached the store (e.g. legacy data), PC07 holds."""
    result = ingest(reviewed, "t32_lists_complete")
    stored = result.assessment.model_copy(
        update={
            "qa_assessment_id": new_uuid4(),
            "assessment_revision": 2,
            "submission_key": "c" * 64,
            "status": "PASS",
            "permitted_exclusions": None,  # the parser WARN is left uncovered
            "assessor_kind": AssessorKind.HUMAN_REVIEW,
            "reviewer_ref": REVIEWER,
            "evidence_ref": REF,
            "evidence_sha256": EVIDENCE[REF],
            "supersedes_qa_assessment_id": result.assessment.qa_assessment_id,
        }
    )
    reviewed.assessments._assessments.append(stored)  # type: ignore[attr-defined]
    assert reviewed.assessments.effective(result.run.parser_run_id) == stored
    _held(reviewed, result)
