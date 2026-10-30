"""Composition root: wires adapters to domain services from Settings."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from sarag.adapters.artifact_store import LocalArtifactStore
from sarag.adapters.parsers.html import HtmlParserAdapter
from sarag.adapters.parsers.pdf import PdfParserAdapter, PdfParserConfig
from sarag.app.errors import IncidentLog
from sarag.app.settings import Settings
from sarag.domain.admission.models import AdmissionPort, DenyAllAdmission
from sarag.domain.index.builder import ChunkSnapshotStage, IndexBuilder, default_build_config
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import ChunkConfig
from sarag.domain.knowledge.assessment import (
    InMemoryQAAssessmentRepository,
    InMemoryQAReviewAuthority,
    QAAssessmentService,
)
from sarag.domain.knowledge.models import QAProfile
from sarag.domain.knowledge.parsing import (
    AllowListRequeueAuthorization,
    InMemoryExtractionRepository,
    ParserService,
    RetryPolicy,
)
from sarag.domain.knowledge.pipeline import IngestionPipeline
from sarag.domain.knowledge.ports import ParserAdapter
from sarag.domain.knowledge.quality import SourceQualityService
from sarag.domain.source.models import RawArtifact, RegisteredSource, SourceScope, SourceVariant
from sarag.domain.source.registry import InMemorySourceRegistry


class FixtureCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    source_id: str
    variant_id: str
    parser_profile: str
    qa_profile: str
    expected: str


@dataclass(frozen=True)
class Container:
    settings: Settings
    registry: InMemorySourceRegistry
    store: LocalArtifactStore
    runs: InMemoryExtractionRepository
    parser: ParserService
    quality: SourceQualityService
    assessments: QAAssessmentService
    pipeline: IngestionPipeline
    chunker: StructureAwareChunker
    index_builder: IndexBuilder
    parser_profiles: dict[str, ParserAdapter]
    qa_profiles: dict[str, QAProfile]
    cases: list[FixtureCase]
    registry_version: str
    incidents: IncidentLog = field(default_factory=IncidentLog)


def _adapter(spec: dict[str, Any]) -> ParserAdapter:
    options = {k: v for k, v in spec.items() if k != "kind"}
    if spec["kind"] == "pdf":
        return PdfParserAdapter(PdfParserConfig(**options))
    if spec["kind"] == "html":
        return HtmlParserAdapter()
    raise ValueError(f"unknown parser kind {spec['kind']}")


def load_registry_document(fixtures_dir: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((fixtures_dir / "registry.json").read_text("utf-8"))
    return data


def build_container(
    settings: Settings | None = None,
    chunk_config: ChunkConfig | None = None,
    *,
    admissions: AdmissionPort | None = None,
    requeue_operators: Iterable[str] = (),
    qa_reviewers: Iterable[str] = (),
    review_evidence: Mapping[str, str] | None = None,
    retry: RetryPolicy | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Container:
    settings = settings or Settings.from_env()
    doc = load_registry_document(settings.fixtures_dir)
    registry = InMemorySourceRegistry(
        sources=[RegisteredSource.model_validate(s) for s in doc["sources"]],
        artifacts=[RawArtifact.model_validate(a) for a in doc["artifacts"]],
        variants=[SourceVariant.model_validate(v) for v in doc["variants"]],
        scopes=[SourceScope.model_validate(s) for s in doc["scopes"]],
    )
    store = LocalArtifactStore(settings.fixtures_dir, settings.artifact_store_dir)
    profiles = {name: _adapter(spec) for name, spec in doc["parser_profiles"].items()}
    qa_profiles = {p["profile_id"]: QAProfile.model_validate(p) for p in doc["qa_profiles"]}
    runs = InMemoryExtractionRepository()
    parser = ParserService(
        registry,
        store,
        runs,
        profiles.values(),
        retry=retry,
        sleep=sleep,
        requeue_auth=AllowListRequeueAuthorization(requeue_operators),
    )
    quality = SourceQualityService(qa_profiles.values())
    # Server-side binding variant -> active QA profile (V32-07 "active QA profile", review B2).
    active: dict[UUID, tuple[str, str]] = {}
    for b in doc["qa_profile_bindings"]:
        variant_id = UUID(b["source_variant_id"])
        if variant_id in active:
            raise ValueError(f"variant {variant_id} has more than one active QA profile")
        active[variant_id] = (b["qa_profile_id"], b["qa_profile_version"])
    assessments = QAAssessmentService(
        runs,
        InMemoryQAAssessmentRepository(),
        qa_profiles.values(),
        active,
        InMemoryQAReviewAuthority(qa_reviewers, review_evidence),
    )
    admissions = admissions or DenyAllAdmission()
    chunker = StructureAwareChunker(
        runs, registry, chunk_config or ChunkConfig(), assessments, admissions
    )
    return Container(
        settings=settings,
        registry=registry,
        store=store,
        runs=runs,
        parser=parser,
        quality=quality,
        assessments=assessments,
        pipeline=IngestionPipeline(registry, parser, quality, runs, assessments),
        chunker=chunker,
        # PC08 (M2A): SANDBOX_DEV only in practice; CANDIDATE_BUILD meets a deny-all manifest
        # authority and no candidate policy, so it is always ADMISSION_UNSIGNED here.
        index_builder=IndexBuilder(
            chunker,
            runs,
            registry,
            default_build_config(chunker.config_hash),
            [ChunkSnapshotStage()],
            admissions=admissions,
        ),
        parser_profiles=profiles,
        qa_profiles=qa_profiles,
        cases=[FixtureCase.model_validate(c) for c in doc["cases"]],
        registry_version=doc["registry_version"],
    )
