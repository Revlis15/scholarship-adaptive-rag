"""PC03 SourceRegistry port and the raw artifact storage port."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sarag.domain.source.models import RawArtifact, RegisteredSource, SourceScope, SourceVariant


class SourceRegistryPort(Protocol):
    def get_variant(self, source_id: str, variant_id: UUID) -> SourceVariant:
        """PC03. Raises SOURCE_NOT_FOUND / VARIANT_NOT_FOUND / HASH_MISMATCH."""
        ...

    def get_source(self, source_id: str) -> RegisteredSource: ...

    def get_artifact(self, artifact_id: UUID) -> RawArtifact: ...

    def find_variant(self, variant_id: UUID) -> SourceVariant | None: ...

    def find_artifact(self, artifact_id: UUID) -> RawArtifact | None: ...

    def scopes_for(self, variant_id: UUID) -> list[SourceScope]: ...


class ArtifactStorePort(Protocol):
    """Immutable raw bytes (local adapter now; Neon Object Storage adapter later)."""

    def read(self, immutable_ref: str) -> bytes: ...

    def put(self, data: bytes) -> str:
        """Store bytes content-addressed and return their immutable_ref."""
        ...
