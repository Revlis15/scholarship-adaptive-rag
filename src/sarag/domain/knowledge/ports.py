"""PC05 ParserPort, PC06 SourceQuality port and the parser adapter SPI."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from sarag.contracts.locators import TypedLocator
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalDocument,
    CellRange,
    Finding,
    HeaderRef,
    ParseQA,
    ParseRequest,
    ParserRun,
    QAProfile,
    TableContextSpec,
    TableGeometry,
)
from sarag.domain.source.models import SourceScope, SourceVariant


class BlockDraft(BaseModel):
    """Adapter output before the service assigns run-scoped IDs and ordinals."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: BlockKind
    text: str
    locator: TypedLocator
    section_path: list[str] | None = None
    table_context: TableContextSpec | None = None
    table_geometry: TableGeometry | None = None
    merged_cells: list[CellRange] | None = None
    header_lineage: list[HeaderRef] | None = None


class Extraction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    blocks: list[BlockDraft]
    findings: list[Finding] = Field(default_factory=list)


class ParserAdapter(Protocol):
    parser_id: str
    parser_version: str
    mimes: frozenset[str]

    @property
    def config_hash(self) -> str: ...

    def sniff(self, data: bytes) -> bool:
        """True when the magic bytes agree with this adapter's MIME types."""
        ...

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        """Raise any exception on corrupt input; the service maps it to PARSE_FAILED."""
        ...


class ParserPort(Protocol):
    def parse(self, request: ParseRequest) -> CanonicalDocument: ...


class SourceQualityPort(Protocol):
    def assess(
        self,
        document: CanonicalDocument,
        variant: SourceVariant,
        scope: SourceScope,
        profile: QAProfile,
    ) -> ParseQA: ...


class ParserRunRepository(Protocol):
    def find(self, variant_id: UUID, artifact_id: UUID, config_hash: str) -> ParserRun | None: ...

    def get(self, parser_run_id: UUID) -> ParserRun: ...

    def save(self, run: ParserRun, document: CanonicalDocument | None = None) -> None: ...

    def document(self, parser_run_id: UUID) -> CanonicalDocument | None: ...
