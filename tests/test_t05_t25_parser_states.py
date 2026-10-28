"""T05 (unsupported/corrupted input) and T25 (ST01 transitions, V3.2 extraction lifecycle).

V3.2 r3.1 changes the expected behaviour vs M1: HOLD is a QA outcome (SC34), not a parser
state; the V3.1 PARSED/HOLD labels are a derived view (contract §3.3), asserted below.
"""

from __future__ import annotations

import pytest

from conftest import case_of, ingest
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode, IllegalTransitionError
from sarag.contracts.ids import new_uuid4
from sarag.domain.knowledge.models import (
    AssessorKind,
    AttemptState,
    ExtractionState,
    LegacyStatus,
    ParserRun,
    QAAssessment,
    legacy_status,
)


@pytest.mark.contract("T05", "PC05", "T-N7-b", "T-R7-b")
@pytest.mark.evidence("T05")
@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("t05_truncated", ErrorCode.PARSE_FAILED),
        ("t05_archive", ErrorCode.PARSER_UNSUPPORTED),
        ("t05_html_declared_pdf", ErrorCode.PARSER_UNSUPPORTED),
    ],
)
def test_broken_inputs_fail_typed_without_extracted_run(
    container: Container, case: str, code: ErrorCode
) -> None:
    with pytest.raises(ContractError) as exc:
        ingest(container, case)
    assert exc.value.code is code
    variant_id = case_of(container, case).variant_id
    runs = [r for r in container.runs.all() if str(r.source_variant_id) == variant_id]
    assert all(r.extraction_state is not ExtractionState.EXTRACTED for r in runs)
    if code is ErrorCode.PARSE_FAILED:
        [run] = runs
        assert run.extraction_state is ExtractionState.FAILED
        assert container.runs.document(run.parser_run_id) is None
        attempts = container.runs.attempts(run.parser_run_id)
        assert [a.attempt_state for a in attempts] == [AttemptState.FAILED_DETERMINISTIC]
    else:
        assert runs == []  # rejected before any extraction is created (0 attempts)


@pytest.mark.contract("T05", "PC05", "T-R7-b")
def test_failed_parse_is_not_silently_retried(container: Container) -> None:
    for _ in range(2):
        with pytest.raises(ContractError) as exc:
            ingest(container, "t05_truncated")
        assert exc.value.code is ErrorCode.PARSE_FAILED
    [run] = container.runs.all()
    assert len(container.runs.attempts(run.parser_run_id)) == 1


def _run(state: ExtractionState) -> ParserRun:
    return ParserRun(
        parser_run_id="a" * 64,
        source_variant_id=new_uuid4(),
        artifact_id=new_uuid4(),
        raw_sha256="b" * 64,
        parser_id="p",
        parser_version="1",
        config_hash="c" * 64,
        request_digest="d" * 64,
        extraction_state=state,
    )


@pytest.mark.contract("T25", "ST01", "T-D1-a")
@pytest.mark.evidence("T25")
def test_extraction_transitions_only_follow_st01_v32() -> None:
    allowed = {
        (ExtractionState.QUEUED, ExtractionState.RUNNING),
        (ExtractionState.RUNNING, ExtractionState.EXTRACTED),
        (ExtractionState.RUNNING, ExtractionState.FAILED),
        (ExtractionState.RUNNING, ExtractionState.RETRY_EXHAUSTED),
        (ExtractionState.RETRY_EXHAUSTED, ExtractionState.QUEUED),
    }
    for source in ExtractionState:
        for target in ExtractionState:
            if (source, target) in allowed:
                assert _run(source).transition(target).extraction_state is target
            else:
                with pytest.raises(IllegalTransitionError):
                    _run(source).transition(target)
    assert "HOLD" not in {s.value for s in ExtractionState}  # no HOLD->PARSED edge anywhere


def _assessment(status: str, **extra: object) -> QAAssessment:
    from datetime import UTC, datetime

    return QAAssessment.model_validate(
        {
            "qa_assessment_id": str(new_uuid4()),
            "parser_run_id": "a" * 64,
            "qa_profile_id": "P",
            "qa_profile_version": "1",
            "assessment_revision": 1,
            "submission_key": "e" * 64,
            "status": status,
            "findings": [],
            "critical_omissions": [],
            "assessor_kind": AssessorKind.AUTOMATED,
            "assessed_at": datetime.now(UTC),
            **extra,
        }
    )


@pytest.mark.contract("T25", "ST01")
def test_v31_status_is_a_derived_compatibility_view() -> None:
    """Contract §3.3 mapping of ST01 V3.1 labels onto V3.2 extraction + SC34."""
    extracted = _run(ExtractionState.EXTRACTED)
    assert legacy_status(extracted, _assessment("PASS")) is LegacyStatus.PARSED
    assert legacy_status(extracted, _assessment("HOLD")) is LegacyStatus.HOLD
    assert legacy_status(extracted, _assessment("WARN")) is LegacyStatus.HOLD  # no exclusions
    assert legacy_status(extracted, None) is LegacyStatus.HOLD
    assert legacy_status(_run(ExtractionState.FAILED), None) is LegacyStatus.FAILED
    assert legacy_status(_run(ExtractionState.RETRY_EXHAUSTED), None) is LegacyStatus.FAILED
    assert legacy_status(_run(ExtractionState.RUNNING), None) is LegacyStatus.RUNNING
    assert legacy_status(_run(ExtractionState.QUEUED), None) is LegacyStatus.QUEUED


@pytest.mark.contract("T25", "T06", "ST01")
def test_missing_table_note_is_extracted_then_held_by_qa(container: Container) -> None:
    result = ingest(container, "t06_table_missing_note")
    assert result.run.extraction_state is ExtractionState.EXTRACTED
    assert result.assessment.status == "HOLD" and result.status is LegacyStatus.HOLD
    assert not result.indexable
    assert any("UNRESOLVED_FOOTNOTE_MARKER" in o for o in result.assessment.critical_omissions)
