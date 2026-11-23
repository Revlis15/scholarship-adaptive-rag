"""PipelineConfig: one immutable, hashable description of a RAG pipeline variant.

The hash of each section is stored with the data it produced (chunks carry the chunking
hash, vectors the embedding model key), so experiments that differ only in, say, the
reranker reuse the same chunks and vectors instead of recomputing them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from sarag.contracts.ids import content_id
from sarag.domain.index.builds import VersionedModelSpec

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class ChunkingConfig(BaseModel):
    model_config = _FROZEN

    strategy: Literal["fixed_size", "recursive", "section_aware"] = "recursive"
    size_chars: PositiveInt = 1200
    overlap_chars: int = Field(150, ge=0)
    # Recursive / section-aware split points, coarsest first.
    separators: tuple[str, ...] = ("\n\n", "\n", ". ", " ")

    @model_validator(mode="after")
    def _overlap_smaller(self) -> ChunkingConfig:
        if self.overlap_chars >= self.size_chars:
            raise ValueError("overlap_chars must be smaller than size_chars")
        return self

    @property
    def config_hash(self) -> str:
        return content_id("pipeline_chunking", self.model_dump(mode="json"))


class EmbeddingConfig(BaseModel):
    """Which model turns text into vectors. Nothing in the schema is tied to one model:
    vectors are stored per ``model_key`` (this section's hash)."""

    model_config = _FROZEN

    provider: Literal["hashing_test", "gemini", "sentence_transformers"] = "hashing_test"
    model_id: str = "hashing-test"
    revision: str = "1"
    dimension: PositiveInt = 64
    # gemini-embedding-001 takes a task type; gemini-embedding-2 takes instructions in the
    # text instead (query_prefix / passage_prefix). Leave None when the model has no task type.
    document_task_type: str | None = None
    query_task_type: str | None = None
    query_prefix: str = ""
    passage_prefix: str = ""
    max_seq_length: PositiveInt | None = None
    batch_size: PositiveInt = Field(16, le=250)

    @property
    def model_key(self) -> str:
        return content_id(
            "pipeline_embedding", self.model_dump(mode="json", exclude={"batch_size"})
        )

    def spec(self) -> VersionedModelSpec:
        return VersionedModelSpec(
            model_id=self.model_id,
            revision=self.revision,
            dimension=self.dimension,
            query_prefix=self.query_prefix,
            passage_prefix=self.passage_prefix,
            max_seq_length=self.max_seq_length,
        )


class RetrievalSettings(BaseModel):
    model_config = _FROZEN

    mode: Literal["bm25", "dense", "hybrid_rrf"] = "hybrid_rrf"
    bm25_k: PositiveInt = Field(50, le=1000)
    dense_k: PositiveInt = Field(50, le=1000)
    top_k: PositiveInt = Field(10, le=100)
    rrf_k: PositiveInt = 60
    bm25_k1: float = Field(1.2, ge=0)
    bm25_b: float = Field(0.75, ge=0, le=1)


class RerankConfig(BaseModel):
    model_config = _FROZEN

    provider: Literal["none"] = "none"  # a cross-encoder / LLM reranker is a later provider
    top_n: PositiveInt = 10


class QueryConfig(BaseModel):
    model_config = _FROZEN

    rewriter: Literal["none"] = "none"
    classifier: Literal["none"] = "none"  # the Adaptive Routing classifier plugs in here


class ContextConfig(BaseModel):
    model_config = _FROZEN

    token_budget: PositiveInt = 3000
    max_chunks: PositiveInt = Field(8, le=50)
    dedupe: bool = True


class GenerationConfig(BaseModel):
    model_config = _FROZEN

    provider: Literal["none", "extractive_test", "openai_compatible", "gemini"] = "none"
    model_id: str | None = None
    prompt_version: str = "grounded-v1"
    temperature: float = Field(0.0, ge=0, le=2)
    max_output_tokens: PositiveInt = 800


class PipelineConfig(BaseModel):
    model_config = _FROZEN

    pipeline_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    version: str = "1"
    chunking: ChunkingConfig = ChunkingConfig()
    embedding: EmbeddingConfig = EmbeddingConfig()
    retrieval: RetrievalSettings = RetrievalSettings()
    rerank: RerankConfig = RerankConfig()
    query: QueryConfig = QueryConfig()
    context: ContextConfig = ContextConfig()
    generation: GenerationConfig = GenerationConfig()

    @property
    def config_hash(self) -> str:
        return content_id("pipeline_config", self.model_dump(mode="json"))

    @classmethod
    def load(cls, path: Path) -> PipelineConfig:
        return cls.model_validate(json.loads(path.read_text("utf-8")))
