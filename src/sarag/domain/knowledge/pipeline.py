"""Ingestion orchestration: PC03 -> PC05 (extraction) -> PC06 (QA) -> SC34 assessment.

Extraction state and QA disposition stay separate (D1). A crash between extraction and QA
is recovered by the next ingest: PC05 replays the EXTRACTED document (no re-extraction)
and only the missing assessment is recorded (submission_key makes replays idempotent).
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.knowledge.assessment import QAAssessmentService
from sarag.domain.knowledge.models import (
    CanonicalDocument,
    LegacyStatus,
    ParseQA,
    ParseRequest,
    ParserRun,
    QAAssessment,
    QAProfile,
    legacy_status,
)
from sarag.domain.knowledge.ports import ExtractionRepository, ParserPort, SourceQualityPort
from sarag.domain.source.ports import SourceRegistryPort


class IngestionResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run: ParserRun
    document: CanonicalDocument
    qa: ParseQA
    assessment: QAAssessment  # the record this ingest wrote (any registered profile)
    effective: QAAssessment | None  # what decides indexability (active profile, V32-07)

    @property
    def status(self) -> LegacyStatus:
        """Derived V3.1 ST01 view (PARSED = indexable, HOLD = extracted but held)."""
        return legacy_status(self.run, self.effective)

    @property
    def indexable(self) -> bool:
        return self.status is LegacyStatus.PARSED


class IngestionPipeline:
    def __init__(
        self,
        registry: SourceRegistryPort,
        parser: ParserPort,
        quality: SourceQualityPort,
        runs: ExtractionRepository,
        assessments: QAAssessmentService,
    ) -> None:
        self._registry = registry
        self._parser = parser
        self._quality = quality
        self._runs = runs
        self._assessments = assessments

    def ingest(
        self, source_id: str, variant_id: UUID, parser_config_hash: str, profile: QAProfile
    ) -> IngestionResult:
        variant = self._registry.get_variant(source_id, variant_id)
        artifact = self._registry.get_artifact(variant.artifact_id)
        scopes = self._registry.scopes_for(variant.source_variant_id)
        if not scopes:
            raise ContractError(
                ErrorCode.INPUT_INVALID,
                "variant has no SourceScope record for QA",
                {"source_variant_id": str(variant_id)},
            )
        document = self._parser.parse(
            ParseRequest(
                source_variant_id=variant.source_variant_id,
                artifact_id=artifact.artifact_id,
                sha256=variant.raw_sha256,
                mime=artifact.mime,
                parser_config_hash=parser_config_hash,
            )
        )
        qa = self._quality.assess(document, variant, scopes[0], profile)
        assessment = self._assessments.record(document.parser_run_id, profile, qa)
        run = self._runs.get(document.parser_run_id)
        return IngestionResult(
            run=run,
            document=document,
            qa=qa,
            assessment=assessment,
            effective=self._assessments.effective(run.parser_run_id),
        )
