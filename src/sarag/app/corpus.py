"""Local composition for the real corpus (ADR-003): dataset/ -> registry -> parse -> QA.

Reads the git-ignored ``dataset/`` directory only; nothing here runs in staging or CI against
real data. Every byte is checked against the Gold package's corpus manifest before use and any
mismatch stops the run. Admission stays deny-all unless a release signed by a real owner and a
real steward is given, so this module cannot create a candidate index on its own.

Index stages run ``ContactMaskingPolicy`` before any text reaches BM25 or the embedding model
(D675), and the builder refuses a candidate build without it or under a configuration the release
did
not sign. The internal chunk snapshot keeps the exact text; see
docs/review/PRIVACY_END_TO_END_AUDIT.md.
"""

from __future__ import annotations

import hashlib
import json
import uuid
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict

from sarag.adapters.artifact_store import LocalArtifactStore
from sarag.adapters.parsers.html_tables import StructuredHtmlParserAdapter
from sarag.adapters.parsers.pdf_hybrid import HybridPdfParserAdapter
from sarag.app.bootstrap import (
    BaselineRetrieval,
    baseline_build_config,
    wire_baseline_retrieval,
)
from sarag.contracts.ids import NonEmptyStr, SHA256Hex, SourceId
from sarag.contracts.locators import PdfLocator, TypedLocator
from sarag.domain.index.builds import (
    ApprovedSourceManifest,
    ApprovedVariantEntry,
    BuildConfig,
    BuildRequest,
    IndexBuild,
    ManifestPolicy,
)
from sarag.domain.index.chunking import StructureAwareChunker, chunkset_identity, plan_units
from sarag.domain.index.models import BuildMode, ChunkConfig, ChunkStrategy
from sarag.domain.index.release import CandidateRelease, SignedReleaseAuthority
from sarag.domain.knowledge.assessment import (
    InMemoryQAAssessmentRepository,
    InMemoryQAReviewAuthority,
    QAAssessmentService,
)
from sarag.domain.knowledge.contacts import ContactMaskingPolicy
from sarag.domain.knowledge.models import (
    AssessorKind,
    CanonicalBlock,
    ParseQA,
    PermittedExclusion,
    QAProfile,
    Severity,
    TableContextSpec,
)
from sarag.domain.knowledge.parsing import InMemoryExtractionRepository, ParserService
from sarag.domain.knowledge.pipeline import IngestionPipeline, IngestionResult
from sarag.domain.knowledge.ports import ParserAdapter
from sarag.domain.knowledge.quality import SourceQualityService
from sarag.domain.knowledge.table_structure import ReviewStatus, TableDeclaration
from sarag.domain.retrieval.dense import EmbeddingPort
from sarag.domain.source.models import (
    CaptureKind,
    RawArtifact,
    RegisteredSource,
    SourceScope,
    SourceType,
    SourceVariant,
)
from sarag.domain.source.registry import InMemorySourceRegistry

GOLD_ZIP = "gold_rc1/HUST_V21_Gold_RC1_AIdelegated.zip"
QA_PROFILE = QAProfile(profile_id="HUST_V21_QA", profile_version="1")
CHUNK_CONFIG = ChunkConfig(strategy=ChunkStrategy.STRUCTURE_AWARE_SPLIT)
CANDIDATE_POLICY = ManifestPolicy(
    policy_id="HUST_V21_CANDIDATE", policy_version="1", build_mode=BuildMode.CANDIDATE_BUILD
)
CANDIDATE_ROLE = "ADMITTED_OFFICIAL_SOURCE"
CORPUS_INPUT_POLICY = ContactMaskingPolicy()
# D669: the only sources whose signature overlay is read, and only for three whitelisted fields.
DECISION_METADATA_SOURCES = frozenset({"DOC-026", "HUST-042"})
REVIEW_DIR = "review"
DECLARATIONS_FILE = "table_declarations.json"
ADJUDICATIONS_FILE = "qa_adjudications.json"


class QAAdjudication(BaseModel):
    """A real reviewer's decision on one UNVERIFIED_TABLE_STRUCTURE finding (D666)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: SourceId
    source_sha256: SHA256Hex
    finding_code: NonEmptyStr
    locator: TypedLocator
    reason: NonEmptyStr
    evidence_ref: NonEmptyStr
    evidence_sha256: SHA256Hex
    reviewer_id: NonEmptyStr
    reviewed_at: AwareDatetime


@dataclass(frozen=True)
class ReviewInputs:
    """Reviewed inputs that passed validation, plus every entry that was refused and why."""

    declarations: dict[str, list[TableDeclaration]]
    adjudications: dict[str, list[QAAdjudication]]
    refused: list[str]
    evidence: dict[str, str]


def load_review(dataset: Path, reviewers: Iterable[str] = ()) -> ReviewInputs:
    """Read dataset/review. An approval counts only with an authorized reviewer and evidence
    whose digest matches a file on disk; ``reviewers`` is operator configuration, empty by
    default, so nothing is approved unless a person was explicitly authorized."""
    allowed = frozenset(reviewers)
    root = dataset / REVIEW_DIR
    refused: list[str] = []
    evidence: dict[str, str] = {}

    def evidence_ok(ref: str, digest: str) -> bool:
        path = (root / ref).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            return False
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            return False
        evidence[ref] = digest
        return True

    def rows(name: str) -> list[dict[str, Any]]:
        path = root / name
        return json.loads(path.read_text("utf-8")) if path.is_file() else []

    declarations: dict[str, list[TableDeclaration]] = {}
    for raw in rows(DECLARATIONS_FILE):
        d = TableDeclaration.model_validate(raw)
        if d.status is not ReviewStatus.APPROVED:
            continue
        if d.reviewer_id not in allowed:
            refused.append(f"{d.source_id}: declaration reviewer is not authorized")
        elif not evidence_ok(d.evidence_ref, d.evidence_sha256):
            refused.append(f"{d.source_id}: declaration evidence missing or digest differs")
        else:
            declarations.setdefault(d.source_id, []).append(d)
    adjudications: dict[str, list[QAAdjudication]] = {}
    for raw in rows(ADJUDICATIONS_FILE):
        a = QAAdjudication.model_validate(raw)
        if a.reviewer_id not in allowed:
            refused.append(f"{a.source_id}: adjudication reviewer is not authorized")
        elif not evidence_ok(a.evidence_ref, a.evidence_sha256):
            refused.append(f"{a.source_id}: adjudication evidence missing or digest differs")
        else:
            adjudications.setdefault(a.source_id, []).append(a)
    return ReviewInputs(declarations, adjudications, refused, evidence)


class CorpusIntegrityError(Exception):
    """Local corpus bytes or metadata disagree with the manifest: stop, never continue."""


def _uuid4(kind: str, value: str) -> uuid.UUID:
    """Deterministic ID in UUID4 form, so identical bytes give identical derived IDs."""
    digest = hashlib.sha256(f"{kind}:{value}".encode()).digest()[:16]
    return uuid.UUID(bytes=digest, version=4)


@dataclass(frozen=True)
class CorpusEntry:
    source_id: str
    variant_id: uuid.UUID
    parser: ParserAdapter


@dataclass(frozen=True)
class Corpus:
    dataset: Path
    runs: InMemoryExtractionRepository
    pipeline: IngestionPipeline
    entries: list[CorpusEntry]
    registry: InMemorySourceRegistry
    assessments: QAAssessmentService
    review: ReviewInputs
    root_sha256: str

    def ingest(self, entry: CorpusEntry) -> IngestionResult:
        result = self.pipeline.ingest(
            entry.source_id, entry.variant_id, entry.parser.config_hash, QA_PROFILE
        )
        return self._apply_adjudications(entry, result)

    def _apply_adjudications(self, entry: CorpusEntry, result: IngestionResult) -> IngestionResult:
        """Lift a HOLD only when a real reviewer adjudicated every CRITICAL by exact locator.

        A partial review changes nothing. Only the codes the QA service lets a person adjudicate
        can pass; the service re-checks reviewer, evidence digest and locators itself."""
        decisions = [
            a
            for a in self.review.adjudications.get(entry.source_id, [])
            if a.source_sha256 == result.run.raw_sha256
        ]
        critical = [f for f in result.qa.findings if f.severity is Severity.CRITICAL]
        if not decisions or not critical:
            return result
        covered = {(a.finding_code, a.locator.model_dump_json()) for a in decisions}
        if any(
            f.locator is None or (f.code, f.locator.model_dump_json()) not in covered
            for f in critical
        ):
            return result
        first = decisions[0]
        exclusions = [
            PermittedExclusion(
                finding_code=a.finding_code,
                locator=a.locator,
                reason=a.reason,
                excluded_from_index=False,
            )
            for a in decisions
        ]
        has_warn = any(f.severity is Severity.WARN for f in result.qa.findings)
        reviewed = ParseQA(
            status="WARN" if has_warn else "PASS",
            findings=result.qa.findings,
            critical_omissions=[],
        )
        assessment = self.assessments.record(
            result.run.parser_run_id,
            QA_PROFILE,
            reviewed,
            assessor_kind=AssessorKind.HUMAN_REVIEW,
            permitted_exclusions=exclusions,
            reviewer_ref=first.reviewer_id,
            evidence_ref=first.evidence_ref,
            evidence_sha256=first.evidence_sha256,
        )
        return result.model_copy(
            update={
                "qa": reviewed,
                "assessment": assessment,
                "effective": self.assessments.effective(result.run.parser_run_id),
            }
        )


def _manifest(dataset: Path) -> dict[str, dict[str, Any]]:
    with zipfile.ZipFile(dataset / GOLD_ZIP) as package:
        lines = package.read("corpus_manifest60.jsonl").decode("utf-8").splitlines()
    return {r["source_id"]: r for r in map(json.loads, lines)}


def load_corpus(dataset: Path, *, reviewers: Iterable[str] = ()) -> Corpus:
    """Build the registry from local files; raises CorpusIntegrityError on any mismatch."""
    review = load_review(dataset, reviewers)
    version = json.loads((dataset / "DATASET_VERSION.json").read_text("utf-8"))
    metadata = json.loads((dataset / "derived" / "source_metadata.json").read_text("utf-8"))
    manifest = _manifest(dataset)
    records = {s["source_id"]: s for s in version["sources"]}
    if set(records) != set(manifest) or set(metadata) != set(manifest):
        raise CorpusIntegrityError("source lists differ between version, metadata and manifest")

    adapters: dict[str, ParserAdapter] = {}
    digests: list[str] = []
    sources, artifacts, variants, scopes, entries = [], [], [], [], []
    for source_id in sorted(manifest):
        record, meta = records[source_id], metadata[source_id]
        path = dataset / record["local_path"]
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if not digest == manifest[source_id]["sha256"] == record["sha256"] == meta["sha256"]:
            raise CorpusIntegrityError(f"{source_id}: SHA-256 differs from the manifest")
        artifact_id = _uuid4("artifact", digest)
        variant_id = _uuid4("variant", f"{source_id}:{digest}")
        sources.append(
            RegisteredSource(
                source_id=source_id,
                registry_artifact_id=f"V21-REG-{source_id}",
                source_type=SourceType.EXTERNAL_PUBLICATION,
                publisher_name=meta["issuer"],
                canonical_url=meta["original_url"],
            )
        )
        artifacts.append(
            RawArtifact(
                artifact_id=artifact_id,
                sha256=digest,
                byte_length=len(data),
                mime=manifest[source_id]["mime"],
                immutable_ref=f"fixture://{Path(record['local_path']).as_posix()}",
                capture_method=CaptureKind.ORIGINAL_HTTP,
            )
        )
        variants.append(
            SourceVariant(
                source_variant_id=variant_id,
                source_id=source_id,
                artifact_id=artifact_id,
                raw_sha256=digest,
                capture_kind=CaptureKind.ORIGINAL_HTTP,
            )
        )
        scopes.append(
            SourceScope(
                scope_id=_uuid4("scope", f"{source_id}:{digest}"),
                source_variant_id=variant_id,
                programme_id=meta["program_id"],
                applicant_scope="UNKNOWN",
                cycle_id=meta["cycle"],
            )
        )
        declared = review.declarations.get(source_id, [])
        parser: ParserAdapter
        if manifest[source_id]["mime"] == "application/pdf":
            parser = HybridPdfParserAdapter(
                declarations=declared,
                decision_metadata=source_id in DECISION_METADATA_SOURCES,
            )
        else:
            parser = StructuredHtmlParserAdapter(declarations=declared)
        adapters[parser.config_hash] = parser
        digests.append(f"{digest}  {source_id}")
        entries.append(CorpusEntry(source_id, variant_id, parser))

    registry = InMemorySourceRegistry(sources, artifacts, variants, scopes)
    runs = InMemoryExtractionRepository()
    parser_service = ParserService(
        registry, LocalArtifactStore(dataset), runs, adapters.values(), sleep=lambda _: None
    )
    profile_key = (QA_PROFILE.profile_id, QA_PROFILE.profile_version)
    assessments = QAAssessmentService(
        runs,
        InMemoryQAAssessmentRepository(),
        [QA_PROFILE],
        {e.variant_id: profile_key for e in entries},
        InMemoryQAReviewAuthority(reviewers, review.evidence),
    )
    pipeline = IngestionPipeline(
        registry, parser_service, SourceQualityService([QA_PROFILE]), runs, assessments
    )
    root = hashlib.sha256("\n".join(sorted(digests)).encode()).hexdigest()
    return Corpus(dataset, runs, pipeline, entries, registry, assessments, review, root)


def candidate_manifest(
    corpus: Corpus, results: dict[str, IngestionResult], *, build_config_hash: str
) -> tuple[ApprovedSourceManifest, CandidateRelease]:
    """Manifest over indexable sources and its unsigned release. Every source not indexable is
    an open blocker, so this release cannot verify as SIGNED while Gate C is open (D668)."""
    entries = []
    blockers = []
    for entry in corpus.entries:
        result = results[entry.source_id]
        if not result.indexable:
            blockers.append(f"{entry.source_id}: QA {result.qa.status}")
            continue
        spans = list(result.document.locators)
        entries.append(
            ApprovedVariantEntry(
                source_variant_id=entry.variant_id,
                raw_sha256=result.run.raw_sha256,
                clean_sha256=result.run.clean_sha256,
                parser_run_id=result.run.parser_run_id,
                chunkset_id=chunkset_identity(result.run, CHUNK_CONFIG.config_hash, spans, []),
                role=CANDIDATE_ROLE,
                allowlisted_spans=tuple(spans),
                scope_ids=tuple(s.scope_id for s in corpus.registry.scopes_for(entry.variant_id)),
                admission_ref=_uuid4("admission", f"{entry.source_id}:{result.run.raw_sha256}"),
            )
        )
    if not entries:
        raise ValueError("no indexable source: nothing to put in a candidate manifest")
    manifest = ApprovedSourceManifest.create(
        CANDIDATE_POLICY, entries, snapshot_name="HUST_CORPUS_V2.1"
    )
    release = CandidateRelease(
        manifest_id=manifest.manifest_id,
        build_config_hash=build_config_hash,
        corpus_snapshot="HUST_CORPUS_V2.1",
        corpus_root_sha256=corpus.root_sha256,
        policy_version=CANDIDATE_POLICY.policy_version,
        blockers=tuple(blockers),
    )
    return manifest, release


def _grid_complete(table: TableContextSpec) -> bool:
    covered = {
        (r, c)
        for cell in table.cells
        for r in range(cell.row_index, cell.row_index + cell.rowspan)
        for c in range(cell.col_index, cell.col_index + cell.colspan)
    }
    dims = table.grid_dimensions
    return all((r, c) in covered for r in range(dims.rows) for c in range(dims.cols))


def preview_rows(result: IngestionResult, source_id: str, max_chars: int) -> list[dict[str, Any]]:
    """MEASUREMENT ONLY, not a ChunkSet: what the chunker would group, including HOLD documents.

    It runs no admission or QA gate, assigns no chunk_id and feeds no index. The rows exist so
    evidence preservation can be measured before a signed candidate build is possible.
    """
    document = result.document

    def measurable(block: CanonicalBlock) -> CanonicalBlock:
        # A table with an inconsistent grid cannot be split into row groups (QA holds it, so
        # the real chunker never sees it). The preview keeps its text as one unit.
        table = block.table_context
        if table is None or not _grid_complete(table):
            return block.model_copy(update={"table_context": None})
        return block

    units = plan_units(
        document,
        [measurable(b) for b in document.blocks],
        lambda _: True,
        max_chars,
        split_oversized=True,
    )
    rows = []
    for ordinal, unit in enumerate(units):
        page = next((loc.page for loc in unit.locators if isinstance(loc, PdfLocator)), None)
        rows.append(
            {
                "chunk_id": f"PREVIEW-{source_id}-{ordinal:04d}",
                "source_id": source_id,
                "text": unit.text,
                "page_number": page,
                "qa_status": result.qa.status,
                "header_context": unit.header_context,
                "parts": [p.model_dump(mode="json", exclude_none=True) for p in unit.parts or []],
            }
        )
    return rows


def corpus_build_config(embedder: EmbeddingPort) -> BuildConfig:
    """The config a release must sign. It names the index input policy."""
    return baseline_build_config(CHUNK_CONFIG.config_hash, embedder, CORPUS_INPUT_POLICY)


def build_corpus_index(
    corpus: Corpus,
    embedder: EmbeddingPort,
    authority: SignedReleaseAuthority,
    manifest: ApprovedSourceManifest,
    release_id: str,
) -> tuple[BaselineRetrieval, IndexBuild]:
    """The corpus build. The stages run the input policy themselves, and the builder refuses any
    configuration the release did not sign, however the build is composed (N1)."""
    chunker = StructureAwareChunker(
        corpus.runs, corpus.registry, CHUNK_CONFIG, corpus.assessments, authority
    )
    retrieval = wire_baseline_retrieval(
        chunker,
        corpus.runs,
        corpus.registry,
        embedder,
        admissions=authority,
        manifest_authority=authority,
        candidate_policies=[CANDIDATE_POLICY],
        input_policy=CORPUS_INPUT_POLICY,
    )
    retrieval.builder.put_manifest(manifest)
    build, _ = retrieval.builder.build(
        BuildRequest(
            manifest_id=manifest.manifest_id,
            config_hash=retrieval.builder.config_hash,
            mode=BuildMode.CANDIDATE_BUILD,
            auth_ref=release_id,
        )
    )
    return retrieval, build
