"""SC08 ChunkSet, SC09 Chunk, PC07 ChunkRequest, SC12 BuildMode."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt

from sarag.contracts.ids import UUID4, NonEmptyStr, SHA256Hex, content_id
from sarag.contracts.locators import TypedLocator

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class BuildMode(StrEnum):
    """SC12: OFFICIAL_EVAL is an eligibility over a published build, never a build mode."""

    SANDBOX_DEV = "SANDBOX_DEV"
    CANDIDATE_BUILD = "CANDIDATE_BUILD"


class ChunkStrategy(StrEnum):
    # P07 also plans FIXED_SIZE for the E0 baseline; deferred until an experiment needs it.
    STRUCTURE_AWARE = "STRUCTURE_AWARE"


class ChunkConfig(BaseModel):
    model_config = _FROZEN

    strategy: ChunkStrategy = ChunkStrategy.STRUCTURE_AWARE
    max_chars: PositiveInt = 1200

    @property
    def config_hash(self) -> str:
        return content_id("chunk_config", self.model_dump(mode="json"))


class ChunkRequest(BaseModel):
    """PC07 input (V32-11). CANDIDATE_BUILD spans come only from the resolved admission."""

    model_config = _FROZEN

    parser_run_id: SHA256Hex
    config_hash: SHA256Hex
    build_mode: BuildMode
    admission_ref: NonEmptyStr | None = None
    allowlisted_spans: list[TypedLocator] | None = None


class Chunk(BaseModel):
    """SC09."""

    model_config = _FROZEN

    chunk_id: SHA256Hex
    chunkset_id: SHA256Hex
    source_variant_id: UUID4
    text: str
    locator_refs: list[TypedLocator] = Field(min_length=1)
    ordinal: NonNegativeInt
    block_ids: list[SHA256Hex] | None = None
    text_sha256: SHA256Hex | None = None
    header_context: str | None = None
    scope_ids: list[UUID4] | None = None


def chunk_identity(chunk: Chunk) -> str:
    """V32-04c (r3.2): E1 over every SC09 field except ``chunk_id`` itself, including
    ``chunkset_id``; unset optional fields are hashed as explicit nulls (E3)."""
    return content_id("chunk", chunk.model_dump(mode="json", exclude={"chunk_id"}))


class ChunkSet(BaseModel):
    """SC08 (PC07 output exposes chunkset_id, chunk_ids, set_hash)."""

    model_config = _FROZEN

    chunkset_id: SHA256Hex
    parser_run_id: SHA256Hex
    chunk_config_hash: SHA256Hex
    strategy: ChunkStrategy
    set_hash: SHA256Hex
    ordered_chunk_ids: list[SHA256Hex] | None = None

    @property
    def chunk_ids(self) -> list[str]:
        return list(self.ordered_chunk_ids or [])
