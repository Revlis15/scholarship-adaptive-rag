"""In-memory SourceRegistry (PC03) over immutable, versioned registry metadata."""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.source.models import RawArtifact, RegisteredSource, SourceScope, SourceVariant


class InMemorySourceRegistry:
    def __init__(
        self,
        sources: Iterable[RegisteredSource],
        artifacts: Iterable[RawArtifact],
        variants: Iterable[SourceVariant],
        scopes: Iterable[SourceScope] = (),
    ) -> None:
        self._sources: dict[str, RegisteredSource] = {}
        self._alias_to_source: dict[str, str] = {}
        for source in sources:
            if source.source_id in self._sources or source.source_id in self._alias_to_source:
                raise ValueError(f"duplicate source id {source.source_id}")
            self._sources[source.source_id] = source
            for alias in source.aliases:
                if alias in self._sources or alias in self._alias_to_source:
                    raise ValueError(f"alias {alias} collides with an existing id")
                self._alias_to_source[alias] = source.source_id
        self._artifacts = {a.artifact_id: a for a in artifacts}
        self._variants = {v.source_variant_id: v for v in variants}
        self._scopes: dict[UUID, list[SourceScope]] = {}
        for scope in scopes:
            self._scopes.setdefault(scope.source_variant_id, []).append(scope)
        for variant in self._variants.values():
            if variant.source_id not in self._sources:
                raise ValueError(f"variant {variant.source_variant_id} has unknown source")
            if variant.artifact_id not in self._artifacts:
                raise ValueError(f"variant {variant.source_variant_id} has unknown artifact")

    @property
    def source_count(self) -> int:
        """Registered sources only; aliases never inflate the count (T03)."""
        return len(self._sources)

    def resolve_source_id(self, source_id_or_alias: str) -> str:
        if source_id_or_alias in self._sources:
            return source_id_or_alias
        if source_id_or_alias in self._alias_to_source:
            return self._alias_to_source[source_id_or_alias]
        raise ContractError(
            ErrorCode.SOURCE_NOT_FOUND,
            "source id is not registered",
            {"source_id": source_id_or_alias},
        )

    def get_source(self, source_id: str) -> RegisteredSource:
        return self._sources[self.resolve_source_id(source_id)]

    def get_variant(self, source_id: str, variant_id: UUID) -> SourceVariant:
        resolved = self.resolve_source_id(source_id)
        variant = self._variants.get(variant_id)
        if variant is None or variant.source_id != resolved:
            raise ContractError(
                ErrorCode.VARIANT_NOT_FOUND,
                "variant does not belong to the registered source",
                {"source_id": resolved, "variant_id": str(variant_id)},
            )
        artifact = self._artifacts[variant.artifact_id]
        if artifact.sha256 != variant.raw_sha256:
            raise ContractError(
                ErrorCode.HASH_MISMATCH,
                "variant raw_sha256 differs from its immutable artifact",
                {"variant_sha256": variant.raw_sha256, "artifact_sha256": artifact.sha256},
            )
        return variant

    def get_artifact(self, artifact_id: UUID) -> RawArtifact:
        try:
            return self._artifacts[artifact_id]
        except KeyError:
            raise ContractError(
                ErrorCode.VARIANT_NOT_FOUND,
                "artifact is not registered",
                {"artifact_id": str(artifact_id)},
            ) from None

    def find_variant(self, variant_id: UUID) -> SourceVariant | None:
        return self._variants.get(variant_id)

    def find_artifact(self, artifact_id: UUID) -> RawArtifact | None:
        return self._artifacts.get(artifact_id)

    def scopes_for(self, variant_id: UUID) -> list[SourceScope]:
        return list(self._scopes.get(variant_id, []))

    def variants(self) -> list[SourceVariant]:
        return list(self._variants.values())
