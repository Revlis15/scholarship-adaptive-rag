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
from sarag.contracts.errors import ContractError
from sarag.domain.admission.models import AdmissionPort, DenyAllAdmission
from sarag.domain.answer.llm import LLMPort
from sarag.domain.answer.service import BaselineAnswerService
from sarag.domain.index.builder import (
    ChunkSnapshotStage,
    IndexBuilder,
    ManifestAuthorityPort,
    default_build_config,
)
from sarag.domain.index.builds import (
    SANDBOX_ROLE,
    BuildConfig,
    BuildRequest,
    IndexInputPolicy,
    ManifestPolicy,
    SandboxEntryRequest,
    input_policy_pin,
)
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import BuildMode, ChunkConfig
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
from sarag.domain.retrieval.access import RetrievalAccessPort, StaticRetrievalAccess
from sarag.domain.retrieval.dense import DenseStage, EmbeddingPort
from sarag.domain.retrieval.lexical import Bm25Stage
from sarag.domain.retrieval.models import ScopeFilter, baseline_retrieval_config
from sarag.domain.retrieval.service import BaselineHybridRetriever
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer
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


def sandbox_entries(c: Container) -> tuple[list[SandboxEntryRequest], dict[str, str]]:
    """Sandbox manifest entries for every indexable synthetic fixture, and variant -> case."""
    names: dict[str, str] = {}
    entries = []
    for case in c.cases:
        try:
            ingested = c.pipeline.ingest(
                case.source_id,
                UUID(case.variant_id),
                c.parser_profiles[case.parser_profile].config_hash,
                c.qa_profiles[case.qa_profile],
            )
        except ContractError:
            continue
        if ingested.indexable:
            names[str(ingested.run.source_variant_id)] = case.name
            entries.append(
                SandboxEntryRequest(
                    parser_run_id=ingested.run.parser_run_id,
                    allowlisted_spans=ingested.document.locators,
                )
            )
    return entries, names


@dataclass(frozen=True)
class BaselineRetrieval:
    """M2B: an IndexBuilder with chunk_snapshot + bm25 + dense stages and its retriever."""

    builder: IndexBuilder
    retriever: BaselineHybridRetriever


def build_baseline_retrieval(
    c: Container,
    embedder: EmbeddingPort,
    access: RetrievalAccessPort | None = None,
    *,
    clock: Callable[[], float] = time.perf_counter,
) -> BaselineRetrieval:
    """The fixed BM25 + dense + RRF baseline. The embedder is always passed explicitly (no
    silent fake); retrieval access is deny-all unless server-side grants are given."""
    return wire_baseline_retrieval(c.chunker, c.runs, c.registry, embedder, access, clock=clock)


def baseline_build_config(
    chunk_config_hash: str, embedder: EmbeddingPort, input_policy: IndexInputPolicy | None = None
) -> BuildConfig:
    tokenizer = VietnameseTokenizer()
    return BuildConfig(
        chunk_config_hash=chunk_config_hash,
        stages=[ChunkSnapshotStage.spec, Bm25Stage(tokenizer).spec, DenseStage(embedder).spec],
        tokenizer_id=tokenizer.tokenizer_id,
        model_versions=embedder.spec,
        index_input_policy=input_policy_pin(input_policy),
    )


def wire_baseline_retrieval(
    chunker: StructureAwareChunker,
    runs: InMemoryExtractionRepository,
    registry: InMemorySourceRegistry,
    embedder: EmbeddingPort,
    access: RetrievalAccessPort | None = None,
    *,
    clock: Callable[[], float] = time.perf_counter,
    admissions: AdmissionPort | None = None,
    manifest_authority: ManifestAuthorityPort | None = None,
    candidate_policies: Iterable[ManifestPolicy] = (),
    input_policy: IndexInputPolicy | None = None,
) -> BaselineRetrieval:
    tokenizer = VietnameseTokenizer()
    lexical = Bm25Stage(tokenizer, input_policy)
    dense = DenseStage(embedder, input_policy)
    config = baseline_build_config(chunker.config_hash, embedder, input_policy)
    builder = IndexBuilder(
        chunker,
        runs,
        registry,
        config,
        [ChunkSnapshotStage(), lexical, dense],
        admissions=admissions,
        manifest_authority=manifest_authority,
        candidate_policies=candidate_policies,
    )
    retriever = BaselineHybridRetriever(
        builder,
        chunker,
        tokenizer,
        lexical,
        dense,
        baseline_retrieval_config(config),
        access=access,
        clock=clock,
    )
    return BaselineRetrieval(builder=builder, retriever=retriever)


@dataclass(frozen=True)
class SandboxRAG:
    """M3: a VALIDATED SANDBOX_DEV build over the synthetic fixtures and its answer service."""

    container: Container
    retrieval: BaselineRetrieval
    build_id: str
    service: BaselineAnswerService
    fixture_names: dict[str, str]


def build_sandbox_rag(
    c: Container,
    embedder: EmbeddingPort,
    llm: LLMPort,
    principals: Iterable[str],
) -> SandboxRAG:
    """Index every indexable synthetic fixture and serve it to the given principals.

    Each principal is granted the registry scopes of the indexed fixtures with the sandbox
    role; the grant is server-side configuration, never request input. The embedder and LLM
    are passed explicitly (no silent test double)."""
    entries, names = sandbox_entries(c)
    scopes = [s.scope_id for v in names for s in c.registry.scopes_for(UUID(v))]
    grant = ScopeFilter(scope_ids=scopes, roles=[SANDBOX_ROLE])
    access = StaticRetrievalAccess({p: grant for p in principals})
    retrieval = build_baseline_retrieval(c, embedder, access)
    manifest = retrieval.builder.create_sandbox_manifest(
        entries, snapshot_name="synthetic-fixtures"
    )
    build, _ = retrieval.builder.build(
        BuildRequest(
            mode=BuildMode.SANDBOX_DEV,
            manifest_id=manifest.manifest_id,
            config_hash=retrieval.builder.config_hash,
        )
    )
    build_id = build.build_id
    service = BaselineAnswerService(retrieval.retriever, lambda: build_id, llm)
    return SandboxRAG(
        container=c, retrieval=retrieval, build_id=build_id, service=service, fixture_names=names
    )
