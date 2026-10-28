"""Ingestion orchestration: PC03 -> PC05 -> PC06, then ST01 finalisation (PARSED | HOLD)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.knowledge.models import (
    CanonicalDocument,
    ParseQA,
    ParseRequest,
    ParserRun,
    ParserState,
    QAProfile,
    Severity,
)
from sarag.domain.knowledge.ports import ParserPort, ParserRunRepository, SourceQualityPort
from sarag.domain.source.ports import SourceRegistryPort


class IngestionResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run: ParserRun
    document: CanonicalDocument
    qa: ParseQA


class IngestionPipeline:
    def __init__(
        self,
        registry: SourceRegistryPort,
        parser: ParserPort,
        quality: SourceQualityPort,
        runs: ParserRunRepository,
    ) -> None:
        self._registry = registry
        self._parser = parser
        self._quality = quality
        self._runs = runs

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
                {"variant_id": str(variant_id)},
            )
        document = self._parser.parse(
            ParseRequest(
                variant_id=variant.source_variant_id,
                artifact_id=artifact.artifact_id,
                sha256=variant.raw_sha256,
                mime=artifact.mime,
                parser_config_hash=parser_config_hash,
            )
        )
        qa = self._quality.assess(document, variant, scopes[0], profile)
        run = self._runs.get(document.parser_run_id)
        if run.status is ParserState.RUNNING:
            critical = sum(1 for f in qa.findings if f.severity is Severity.CRITICAL)
            target = ParserState.HOLD if qa.status == "HOLD" else ParserState.PARSED
            run = run.transition(target, critical_findings=critical, warnings=qa.findings)
            self._runs.save(run)
        return IngestionResult(run=run, document=document, qa=qa)
