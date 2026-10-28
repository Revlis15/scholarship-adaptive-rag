"""SC34 QAAssessment: append-only, versioned QA disposition separate from extraction (D1, O6).

Indexability is derived: extraction EXTRACTED and the effective assessment allows indexing.
The "effective" assessment is the highest revision of the run's latest-assessed profile.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import content_id, new_uuid4
from sarag.domain.knowledge.models import (
    NOT_READY_STATES,
    AssessorKind,
    ExtractionState,
    ParseQA,
    PermittedExclusion,
    QAAssessment,
    QAProfile,
)
from sarag.domain.knowledge.ports import ExtractionRepository, QAAssessmentRepository


class InMemoryQAAssessmentRepository:
    def __init__(self) -> None:
        self._items: list[QAAssessment] = []
        self._by_key: dict[str, QAAssessment] = {}

    def append(self, assessment: QAAssessment) -> None:
        history = self.history(
            assessment.parser_run_id, assessment.qa_profile_id, assessment.qa_profile_version
        )
        expected = len(history) + 1
        if assessment.assessment_revision != expected:
            raise ContractError(
                ErrorCode.INPUT_INVALID,
                "assessment_revision must be strictly sequential",
                {"expected": expected, "got": assessment.assessment_revision},
            )
        self._items.append(assessment)
        self._by_key[assessment.submission_key] = assessment

    def by_submission_key(self, submission_key: str) -> QAAssessment | None:
        return self._by_key.get(submission_key)

    def history(
        self, parser_run_id: str, profile_id: str, profile_version: str
    ) -> list[QAAssessment]:
        return [
            a
            for a in self._items
            if (a.parser_run_id, a.qa_profile_id, a.qa_profile_version)
            == (parser_run_id, profile_id, profile_version)
        ]

    def latest_for_run(self, parser_run_id: str) -> QAAssessment | None:
        items = [a for a in self._items if a.parser_run_id == parser_run_id]
        return items[-1] if items else None


def _submission_key(parser_run_id: str, profile: QAProfile, fields: dict[str, Any]) -> str:
    return content_id(
        "qa_submission",
        {
            "parser_run_id": parser_run_id,
            "qa_profile_id": profile.profile_id,
            "qa_profile_version": profile.profile_version,
            **fields,
        },
    )


class QAAssessmentService:
    def __init__(self, runs: ExtractionRepository, assessments: QAAssessmentRepository) -> None:
        self._runs = runs
        self._assessments = assessments
        self._lock = threading.Lock()

    def record(
        self,
        parser_run_id: str,
        profile: QAProfile,
        qa: ParseQA,
        *,
        assessor_kind: AssessorKind = AssessorKind.AUTOMATED,
        permitted_exclusions: list[PermittedExclusion] | None = None,
        reviewer_ref: str | None = None,
        evidence_ref: str | None = None,
        evidence_sha256: str | None = None,
    ) -> QAAssessment:
        run = self._runs.get(parser_run_id)
        if run.extraction_state is ExtractionState.FAILED:
            raise ContractError(ErrorCode.PARSE_FAILED, "extraction failed; nothing to assess")
        if run.extraction_state in NOT_READY_STATES:
            raise ContractError(
                ErrorCode.EXTRACTION_NOT_READY,
                "only an EXTRACTED extraction can be assessed",
                {"extraction_state": run.extraction_state.value},
            )
        if permitted_exclusions is None:
            permitted_exclusions = [
                e for e in profile.permitted_exclusions if any(e.covers(f) for f in qa.findings)
            ]
        fields = {
            "status": qa.status,
            "findings": [f.model_dump(mode="json") for f in qa.findings],
            "permitted_exclusions": [e.model_dump(mode="json") for e in permitted_exclusions],
            "assessor_kind": assessor_kind.value,
            "reviewer_ref": reviewer_ref,
            "evidence_sha256": evidence_sha256,
        }
        key = _submission_key(run.parser_run_id, profile, fields)
        with self._lock:
            existing = self._assessments.by_submission_key(key)
            if existing is not None:
                return existing
            history = self._assessments.history(
                run.parser_run_id, profile.profile_id, profile.profile_version
            )
            try:
                assessment = QAAssessment(
                    qa_assessment_id=new_uuid4(),
                    parser_run_id=run.parser_run_id,
                    qa_profile_id=profile.profile_id,
                    qa_profile_version=profile.profile_version,
                    assessment_revision=len(history) + 1,
                    submission_key=key,
                    status=qa.status,
                    findings=qa.findings,
                    critical_omissions=qa.critical_omissions,
                    assessor_kind=assessor_kind,
                    assessed_at=datetime.now(UTC),
                    permitted_exclusions=permitted_exclusions or None,
                    reviewer_ref=reviewer_ref,
                    supersedes_qa_assessment_id=history[-1].qa_assessment_id if history else None,
                    evidence_ref=evidence_ref,
                    evidence_sha256=evidence_sha256,
                )
            except ValidationError as exc:
                raise ContractError(
                    ErrorCode.INPUT_INVALID, "invalid QA assessment", {"errors": exc.error_count()}
                ) from None
            self._assessments.append(assessment)
            return assessment

    def effective(self, parser_run_id: str) -> QAAssessment | None:
        return self._assessments.latest_for_run(parser_run_id)
