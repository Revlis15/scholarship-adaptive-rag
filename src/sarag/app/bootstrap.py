"""Composition root: wires adapters to domain services from Settings."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from sarag.adapters.artifact_store import LocalArtifactStore
from sarag.adapters.parsers.html import HtmlParserAdapter
from sarag.adapters.parsers.pdf import PdfParserAdapter, PdfParserConfig
from sarag.app.settings import Settings
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import ChunkConfig
from sarag.domain.knowledge.models import QAProfile
from sarag.domain.knowledge.parsing import InMemoryParserRunRepository, ParserService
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
    runs: InMemoryParserRunRepository
    parser: ParserService
    quality: SourceQualityService
    pipeline: IngestionPipeline
    chunker: StructureAwareChunker
    parser_profiles: dict[str, ParserAdapter]
    qa_profiles: dict[str, QAProfile]
    cases: list[FixtureCase]
    registry_version: str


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
    settings: Settings | None = None, chunk_config: ChunkConfig | None = None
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
    runs = InMemoryParserRunRepository()
    parser = ParserService(registry, store, runs, profiles.values())
    quality = SourceQualityService(qa_profiles.values())
    return Container(
        settings=settings,
        registry=registry,
        store=store,
        runs=runs,
        parser=parser,
        quality=quality,
        pipeline=IngestionPipeline(registry, parser, quality, runs),
        chunker=StructureAwareChunker(runs, registry, chunk_config or ChunkConfig()),
        parser_profiles=profiles,
        qa_profiles=qa_profiles,
        cases=[FixtureCase.model_validate(c) for c in doc["cases"]],
        registry_version=doc["registry_version"],
    )
