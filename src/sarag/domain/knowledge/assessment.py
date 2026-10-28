"""SC34 QAAssessment: append-only, versioned QA disposition separate from extraction (D1, O6).

Indexability is derived: extraction EXTRACTED and the effective assessment allows indexing.
The "effective" assessment is the highest revision for (run, active profile id, version)
(V32-07). The active profile of a run is bound server-side to its source variant; an
assessment under any other profile is kept in history but never decides indexability.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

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
    Severity,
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


_PERMISSIVENESS = {"HOLD": 0, "WARN": 1, "PASS": 2}


def _implied_status(qa: ParseQA) -> str:
    if any(f.severity is Severity.CRITICAL for f in qa.findings):
        return "HOLD"
    if any(f.severity is Severity.WARN for f in qa.findings):
        return "WARN"
    return "PASS"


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
    """Gates (review B2): only registered profiles; AUTOMATED records take exclusions from the
    profile only and may not be more permissive than their findings; a HOLD is lifted only by
    HUMAN_REVIEW with evidence (V32-05)."""

    def __init__(
        self,
        runs: ExtractionRepository,
        assessments: QAAssessmentRepository,
        profiles: Iterable[QAProfile],
        active_profiles: Mapping[UUID, tuple[str, str]],
    ) -> None:
        self._runs = runs
        self._assessments = assessments
        self._profiles = {(p.profile_id, p.profile_version): p for p in profiles}
        self._active = dict(active_profiles)
        for variant_id, key in self._active.items():
            if key not in self._profiles:
                raise ValueError(f"active QA profile {key} of {variant_id} is not registered")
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
        if self._profiles.get((profile.profile_id, profile.profile_version)) != profile:
            raise ContractError(
                ErrorCode.QA_PROFILE_UNKNOWN,
                "QA profile is not registered",
                {"profile_id": profile.profile_id, "profile_version": profile.profile_version},
            )
        run = self._runs.get(parser_run_id)
        if run.extraction_state is ExtractionState.FAILED:
            raise ContractError(ErrorCode.PARSE_FAILED, "extraction failed; nothing to assess")
        if run.extraction_state in NOT_READY_STATES:
            raise ContractError(
                ErrorCode.EXTRACTION_NOT_READY,
                "only an EXTRACTED extraction can be assessed",
                {"extraction_state": run.extraction_state.value},
            )
        automated = assessor_kind is AssessorKind.AUTOMATED
        if automated:
            if permitted_exclusions is not None and any(
                e not in profile.permitted_exclusions for e in permitted_exclusions
            ):
                raise ContractError(
                    ErrorCode.INPUT_INVALID,
                    "an AUTOMATED assessment may only apply the profile's permitted exclusions",
                )
            if _PERMISSIVENESS[qa.status] > _PERMISSIVENESS[_implied_status(qa)]:
                raise ContractError(
                    ErrorCode.INPUT_INVALID,
                    "AUTOMATED status is more permissive than its findings",
                    {"status": qa.status, "implied": _implied_status(qa)},
                )
            permitted_exclusions = None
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
            if automated and history and history[-1].status == "HOLD" and qa.status != "HOLD":
                raise ContractError(
                    ErrorCode.INPUT_INVALID,
                    "a HOLD is lifted only by a HUMAN_REVIEW assessment with evidence",
                    {"assessment_revision": history[-1].assessment_revision},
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
        """Highest revision under the run's active profile; None (= HOLD) when unbound."""
        run = self._runs.get(parser_run_id)
        active = self._active.get(run.source_variant_id)
        if active is None:
            return None
        history = self._assessments.history(run.parser_run_id, *active)
        return history[-1] if history else None
