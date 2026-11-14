"""Fail-closed, *non-admitting* local V2.2 RAW staging composition.

This is intentionally separate from the signed HUST V2.1 corpus loader. A manifest
is only a list of audit inputs: it is never a C3 owner approval, allowlist or
candidate release. This module exposes parse/QA and PREVIEW-only chunk grouping.
No indexing API is available here.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import AnyUrl, BaseModel, ConfigDict, model_validator

from sarag.adapters.artifact_store import LocalArtifactStore
from sarag.adapters.parsers.ctsv_json import CtsvScholarshipJsonParserAdapter
from sarag.adapters.parsers.hust_article import (
    CiedArticleHtmlParserAdapter,
    FamiArticleHtmlParserAdapter,
    HustLgdTrack2026PolicyHtmlParserAdapter,
    HustNewsAuditedHtmlParserAdapter,
    SoictArticleHtmlParserAdapter,
    SoictStp2026PolicyHtmlParserAdapter,
    SoonGilYoon2026PolicyHtmlParserAdapter,
)
from sarag.adapters.parsers.pdf_hybrid import HybridPdfParserAdapter
from sarag.adapters.parsers.v22_docx import V22DocxParserAdapter
from sarag.adapters.parsers.v22_ole_doc import V22LegacyWordDocHoldAdapter
from sarag.adapters.parsers.v22_pdf_iccr import V22IccrHraPdfHoldAdapter
from sarag.adapters.parsers.v22_pdf_iccr_catalogue import V22IccrCataloguePdfHoldAdapter
from sarag.adapters.parsers.v22_pdf_partner_annex import V22PartnerAnnexPdfHoldAdapter
from sarag.adapters.parsers.v22_pdf_scanned import V22ScannedPdfHoldAdapter
from sarag.adapters.parsers.v22_seed2 import SemSeed2MirrorParserAdapter
from sarag.adapters.parsers.v22_structures import (
    CttKkhtDetail2026ParserAdapter,
    EhustScholarshipNextDataParserAdapter,
    HustAsPxArticleParserAdapter,
    HustAsPxNestedPhdPolicyParserAdapter,
    HustCttArticleParserAdapter,
    QldtDiscoverNusNextDataParserAdapter,
)
from sarag.adapters.parsers.v22_table_headers import (
    Gamuda2026TableJsonParserAdapter,
    Goertek2027TableJsonParserAdapter,
    RuseMobilityTableHtmlParserAdapter,
)
from sarag.app.corpus import preview_rows
from sarag.contracts.ids import NonEmptyStr, SHA256Hex, SourceId
from sarag.domain.knowledge.assessment import (
    InMemoryQAAssessmentRepository,
    QAAssessmentService,
)
from sarag.domain.knowledge.contacts import mask_for_embedding
from sarag.domain.knowledge.models import QAProfile
from sarag.domain.knowledge.parsing import InMemoryExtractionRepository, ParserService
from sarag.domain.knowledge.pipeline import IngestionPipeline, IngestionResult
from sarag.domain.knowledge.ports import ParserAdapter
from sarag.domain.knowledge.quality import SourceQualityService
from sarag.domain.source.models import (
    CaptureKind,
    RawArtifact,
    RegisteredSource,
    SourceScope,
    SourceType,
    SourceVariant,
)
from sarag.domain.source.registry import InMemorySourceRegistry

STAGING_PROFILE = QAProfile(profile_id="HUST_V22_STAGING_QA", profile_version="1")
V22_STAGING_SCHEMA = "v22-staging/1"
# C2-only outbound guard for international contacts in public-oriented previews.
# The signed V2.1 contact policy and its pinned index fingerprint are unchanged.
_V22_INTERNATIONAL_PHONE = re.compile(
    r"(?<![\w])\+(?:[1-9]\d{0,2})[\s.()\-]*(?:\d[\s.()\-]*){7,12}(?![\w])"
)


def mask_v22_preview_text(text: str) -> str:
    """Mask all emails, Vietnamese phones and international +dial-prefix contacts."""
    return _V22_INTERNATIONAL_PHONE.sub("[PHONE]", mask_for_embedding(text))


ParserKey = Literal[
    "soict_article",
    "hust_news_article",
    "ctsv_scholarship_json",
    "soict_stp_2026_policy",
    "hust_lgd_2026_policy",
    "cied_article",
    "fami_article",
    "soon_gil_yoon_2026_policy",
    "ruse_mobility_table",
    "gamuda_2026_table",
    "goertek_2027_table",
    "aspx_hust_notice",
    "aspx_hust_phd_nested",
    "sem_seed2_mirror",
    "ctt_hust_notice",
    "ctt_kkht_detail",
    "qldt_discovernus_nextdata",
    "ehust_nhatminh_nextdata",
    "v22_pdf_hybrid",
    "v22_pdf_iccr_hold",
    "v22_pdf_iccr_catalogue_hold",
    "v22_pdf_scanned_hold",
    "v22_pdf_partner_annex",
    "v22_docx_ooxml",
    "v22_docx_application_hold",
    "v22_ole_doc_hold",
]


class V22StagingInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: SourceId
    local_path: NonEmptyStr
    sha256: SHA256Hex
    mime: Literal[
        "text/html",
        "application/json",
        "application/pdf",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ]
    parser_key: ParserKey
    issuer: NonEmptyStr
    original_url: AnyUrl
    programme_id: NonEmptyStr
    cycle_id: NonEmptyStr

    @model_validator(mode="after")
    def mime_matches_parser(self) -> V22StagingInput:
        if self.parser_key in {"ctsv_scholarship_json", "gamuda_2026_table", "goertek_2027_table"}:
            expected = "application/json"
        elif self.parser_key in {
            "v22_pdf_hybrid",
            "v22_pdf_iccr_catalogue_hold",
            "v22_pdf_iccr_hold",
            "v22_pdf_scanned_hold",
            "v22_pdf_partner_annex",
        }:
            expected = "application/pdf"
        elif self.parser_key in {"v22_docx_ooxml", "v22_docx_application_hold"}:
            expected = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif self.parser_key == "v22_ole_doc_hold":
            expected = "application/msword"
        else:
            expected = "text/html"
        if self.mime != expected:
            raise ValueError("V2.2 staging parser MIME mismatch")
        special_sources = {
            "soict_stp_2026_policy": frozenset({"V22G-004"}),
            "hust_lgd_2026_policy": frozenset({"HUC-002"}),
            "cied_article": frozenset({"V22G-050"}),
            "fami_article": frozenset({"HUC-019", "HUC-020", "HUC-021"}),
            "soon_gil_yoon_2026_policy": frozenset({"V22G-005"}),
            "ruse_mobility_table": frozenset({"HUC-003"}),
            "gamuda_2026_table": frozenset({"V22J-216"}),
            "goertek_2027_table": frozenset({"V22J-224"}),
            "aspx_hust_notice": frozenset({"V22G-049", "V22G-051", "V22G-052"}),
            "aspx_hust_phd_nested": frozenset({"V22G-053"}),
            "sem_seed2_mirror": frozenset({"V22G-047"}),
            "ctt_hust_notice": frozenset({"HUC-013"}),
            "ctt_kkht_detail": frozenset({"HUC-014", "V22A-001"}),
            "qldt_discovernus_nextdata": frozenset({"HUC-008"}),
            "ehust_nhatminh_nextdata": frozenset({"V22D-4715686178848769"}),
            "v22_pdf_hybrid": frozenset({"V22G-054"}),
            "v22_pdf_iccr_catalogue_hold": frozenset({"HLK-009"}),
            "v22_pdf_iccr_hold": frozenset({"HLK-019", "HLK-022"}),
            "v22_pdf_scanned_hold": frozenset(
                {
                    "V22A-002",
                    "V22A-003",
                    "V22A-004",
                    "V22A-005",
                    "V22A-011",
                    "V22A-024",
                    "V22A-028",
                    "HLK-007",
                }
            ),
            "v22_pdf_partner_annex": frozenset({"HLK-002", "V22A-014", "HLK-004"}),
            "v22_docx_application_hold": frozenset({"HLK-005", "V22A-025"}),
            "v22_docx_ooxml": frozenset({"V22G-055"}),
            "v22_ole_doc_hold": frozenset({"V22A-016"}),
        }
        allowed_ids = special_sources.get(self.parser_key)
        if allowed_ids is not None and self.source_id not in allowed_ids:
            raise ValueError("source-bound article parser used for the wrong source")
        required = {
            "V22G-004": "soict_stp_2026_policy",
            "HUC-002": "hust_lgd_2026_policy",
            "V22G-050": "cied_article",
            "HUC-019": "fami_article",
            "HUC-020": "fami_article",
            "HUC-021": "fami_article",
            "V22G-005": "soon_gil_yoon_2026_policy",
            "HUC-003": "ruse_mobility_table",
            "V22J-216": "gamuda_2026_table",
            "V22J-224": "goertek_2027_table",
            "V22G-049": "aspx_hust_notice",
            "V22G-051": "aspx_hust_notice",
            "V22G-052": "aspx_hust_notice",
            "V22G-053": "aspx_hust_phd_nested",
            "V22G-047": "sem_seed2_mirror",
            "HUC-013": "ctt_hust_notice",
            "HUC-014": "ctt_kkht_detail",
            "V22A-001": "ctt_kkht_detail",
            "HUC-008": "qldt_discovernus_nextdata",
            "V22D-4715686178848769": "ehust_nhatminh_nextdata",
            "V22G-054": "v22_pdf_hybrid",
            "HLK-009": "v22_pdf_iccr_catalogue_hold",
            "HLK-019": "v22_pdf_iccr_hold",
            "HLK-022": "v22_pdf_iccr_hold",
            "V22A-002": "v22_pdf_scanned_hold",
            "V22A-003": "v22_pdf_scanned_hold",
            "V22A-004": "v22_pdf_scanned_hold",
            "V22A-024": "v22_pdf_scanned_hold",
            "V22A-005": "v22_pdf_scanned_hold",
            "V22A-011": "v22_pdf_scanned_hold",
            "V22A-028": "v22_pdf_scanned_hold",
            "HLK-007": "v22_pdf_scanned_hold",
            "HLK-002": "v22_pdf_partner_annex",
            "V22A-014": "v22_pdf_partner_annex",
            "HLK-004": "v22_pdf_partner_annex",
            "HLK-005": "v22_docx_application_hold",
            "V22A-025": "v22_docx_application_hold",
            "V22G-055": "v22_docx_ooxml",
            "V22A-016": "v22_ole_doc_hold",
        }
        if self.source_id in required and self.parser_key != required[self.source_id]:
            raise ValueError("source-specific scholarship policy parser may not be bypassed")
        return self


class V22StagingManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["v22-staging/1"]
    sources: list[V22StagingInput]


class V22StagingIntegrityError(ValueError):
    """Manifest/file/registry mismatch. Nothing may be parsed on this error."""


def _uuid4(kind: str, value: str) -> uuid.UUID:
    prefix = hashlib.sha256(f"{kind}:{value}".encode()).digest()[:16]
    return uuid.UUID(bytes=prefix, version=4)


@dataclass(frozen=True)
class V22StagingEntry:
    source_id: str
    variant_id: uuid.UUID
    parser: ParserAdapter
    raw_sha256: str


@dataclass(frozen=True)
class V22StagingCorpus:
    """Local audit-only composition: this type has no build/index/candidate method."""

    registry: InMemorySourceRegistry
    runs: InMemoryExtractionRepository
    pipeline: IngestionPipeline
    entries: tuple[V22StagingEntry, ...]
    root_sha256: str

    def ingest(self, entry: V22StagingEntry) -> IngestionResult:
        if entry not in self.entries:
            raise V22StagingIntegrityError("source entry not part of staging snapshot")
        return self.pipeline.ingest(
            entry.source_id, entry.variant_id, entry.parser.config_hash, STAGING_PROFILE
        )

    @staticmethod
    def preview(
        result: IngestionResult, source_id: str, max_chars: int = 1200
    ) -> list[dict[str, Any]]:
        """Measured grouping, never PC07 ChunkSet or a deployable index."""

        # Operator-facing QA previews can be exported outside the immutable
        # provenance store. Mask contacts in every string field (including
        # nested table parts and header context), without altering source RAW,
        # parser runs, QA findings or the underlying measurement chunks.
        def safe(value: Any) -> Any:
            if isinstance(value, str):
                return mask_v22_preview_text(value)
            if isinstance(value, list):
                return [safe(item) for item in value]
            if isinstance(value, dict):
                return {key: safe(item) for key, item in value.items()}
            return value

        return [safe(row) for row in preview_rows(result, source_id, max_chars)]


def load_v22_staging(root: Path, manifest_path: Path) -> V22StagingCorpus:
    """Validate every local raw file BEFORE registering/parsing anything.

    Data is git-ignored and is never fetched by the app. The manifest is
    operator-authored QA input, not a publisher or owner-signed admission record.
    """
    root = root.resolve()
    data = json.loads(manifest_path.read_text("utf-8"))
    manifest = V22StagingManifest.model_validate(data)
    if not manifest.sources:
        raise V22StagingIntegrityError("empty staging manifest")
    ids: set[str] = set()
    blobs: list[tuple[V22StagingInput, str, int, str]] = []
    for record in manifest.sources:
        if record.source_id in ids:
            raise V22StagingIntegrityError(f"duplicate source ID: {record.source_id}")
        ids.add(record.source_id)
        file_path = (root / record.local_path).resolve()
        if (
            Path(record.local_path).is_absolute()
            or not file_path.is_relative_to(root)
            or not file_path.is_file()
        ):
            raise V22StagingIntegrityError(f"{record.source_id}: RAW path invalid or missing")
        original = file_path.read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        if digest != record.sha256:
            raise V22StagingIntegrityError(f"{record.source_id}: RAW SHA-256 mismatch")
        rel = file_path.relative_to(root).as_posix()
        blobs.append((record, digest, len(original), rel))

    parser_classes: dict[str, type[ParserAdapter]] = {
        "soict_article": SoictArticleHtmlParserAdapter,
        "hust_news_article": HustNewsAuditedHtmlParserAdapter,
        "ctsv_scholarship_json": CtsvScholarshipJsonParserAdapter,
        "soict_stp_2026_policy": SoictStp2026PolicyHtmlParserAdapter,
        "hust_lgd_2026_policy": HustLgdTrack2026PolicyHtmlParserAdapter,
        "cied_article": CiedArticleHtmlParserAdapter,
        "fami_article": FamiArticleHtmlParserAdapter,
        "soon_gil_yoon_2026_policy": SoonGilYoon2026PolicyHtmlParserAdapter,
        "ruse_mobility_table": RuseMobilityTableHtmlParserAdapter,
        "gamuda_2026_table": Gamuda2026TableJsonParserAdapter,
        "goertek_2027_table": Goertek2027TableJsonParserAdapter,
        "aspx_hust_notice": HustAsPxArticleParserAdapter,
        "aspx_hust_phd_nested": HustAsPxNestedPhdPolicyParserAdapter,
        "sem_seed2_mirror": SemSeed2MirrorParserAdapter,
        "ctt_hust_notice": HustCttArticleParserAdapter,
        "ctt_kkht_detail": CttKkhtDetail2026ParserAdapter,
        "qldt_discovernus_nextdata": QldtDiscoverNusNextDataParserAdapter,
        "ehust_nhatminh_nextdata": EhustScholarshipNextDataParserAdapter,
        "v22_pdf_hybrid": HybridPdfParserAdapter,
        "v22_pdf_iccr_catalogue_hold": V22IccrCataloguePdfHoldAdapter,
        "v22_pdf_iccr_hold": V22IccrHraPdfHoldAdapter,
        "v22_pdf_scanned_hold": V22ScannedPdfHoldAdapter,
        "v22_pdf_partner_annex": V22PartnerAnnexPdfHoldAdapter,
        "v22_docx_ooxml": V22DocxParserAdapter,
        "v22_docx_application_hold": V22DocxParserAdapter,
        "v22_ole_doc_hold": V22LegacyWordDocHoldAdapter,
    }
    sources: list[RegisteredSource] = []
    artifacts: list[RawArtifact] = []
    variants: list[SourceVariant] = []
    scopes: list[SourceScope] = []
    entries: list[V22StagingEntry] = []
    parsers: dict[str, ParserAdapter] = {}
    for record, digest, length, relative in blobs:
        aid = _uuid4("artifact", digest)
        vid = _uuid4("variant", f"{record.source_id}:{digest}")
        sources.append(
            RegisteredSource(
                source_id=record.source_id,
                registry_artifact_id=f"V22-STAGING-{record.source_id}",
                source_type=SourceType.EXTERNAL_PUBLICATION,
                publisher_name=record.issuer,
                canonical_url=record.original_url,
            )
        )
        artifacts.append(
            RawArtifact(
                artifact_id=aid,
                sha256=digest,
                byte_length=length,
                mime=record.mime,
                immutable_ref=f"fixture://{relative}",
                capture_method=CaptureKind.ORIGINAL_HTTP,
            )
        )
        variants.append(
            SourceVariant(
                source_variant_id=vid,
                source_id=record.source_id,
                artifact_id=aid,
                raw_sha256=digest,
                capture_kind=CaptureKind.ORIGINAL_HTTP,
            )
        )
        scopes.append(
            SourceScope(
                scope_id=_uuid4("scope", f"{record.source_id}:{digest}"),
                source_variant_id=vid,
                programme_id=record.programme_id,
                applicant_scope="UNKNOWN",
                cycle_id=record.cycle_id,
            )
        )
        parser = parser_classes[record.parser_key]()
        parsers[parser.config_hash] = parser
        entries.append(V22StagingEntry(record.source_id, vid, parser, digest))

    registry = InMemorySourceRegistry(sources, artifacts, variants, scopes)
    runs = InMemoryExtractionRepository()
    service = ParserService(
        registry, LocalArtifactStore(root), runs, parsers.values(), sleep=lambda _: None
    )
    assessments = QAAssessmentService(
        runs,
        InMemoryQAAssessmentRepository(),
        [STAGING_PROFILE],
        {
            e.variant_id: (STAGING_PROFILE.profile_id, STAGING_PROFILE.profile_version)
            for e in entries
        },
    )
    pipeline = IngestionPipeline(
        registry, service, SourceQualityService([STAGING_PROFILE]), runs, assessments
    )
    digest_lines = sorted(f"{sha}  {rec.source_id}" for rec, sha, _, _ in blobs)
    root_sha256 = hashlib.sha256("\n".join(digest_lines).encode()).hexdigest()
    return V22StagingCorpus(registry, runs, pipeline, tuple(entries), root_sha256)
