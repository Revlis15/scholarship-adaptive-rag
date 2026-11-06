"""PC13 dense leg: a pinned embedding port and an exact cosine index per build.

Vectors are L2-normalized by the domain (the ``normalization`` pin), so cosine similarity
is the dot product, summed exactly with ``math.fsum``. Search is exhaustive over the
authorized members of one build: no approximate index, no cross-build cache. The model pin
(ID, immutable revision, dimension, normalization, text prefixes) is checked at staging
and on every query; any difference is VECTOR_VERSION_MISMATCH (ER14).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import content_id
from sarag.domain.index.builder import StageReport
from sarag.domain.index.builds import (
    DENSE_STAGE,
    IndexedChunkRef,
    IndexInputPolicy,
    StageSpec,
    VersionedModelSpec,
    chunk_ids_sha256,
    input_policy_pin,
)
from sarag.domain.index.models import Chunk
from sarag.domain.retrieval.lexical import rank_key
from sarag.domain.retrieval.models import (
    DenseBackend,
    RankedCandidate,
    RetrievalPlan,
    ScoreKind,
)
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer


class EmbeddingPort(Protocol):
    """Embeds texts exactly as given (the domain adds the pinned prefixes)."""

    @property
    def spec(self) -> VersionedModelSpec: ...

    @property
    def backend(self) -> DenseBackend:
        """TEST_DOUBLE vectors carry no semantic claim; LOCAL_MODEL is a real model."""
        ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def unit_vector(vector: Sequence[float], spec: VersionedModelSpec) -> tuple[float, ...]:
    if len(vector) != spec.dimension:
        raise ContractError(
            ErrorCode.VECTOR_VERSION_MISMATCH,
            "embedding dimension differs from the pinned model",
            {"expected": spec.dimension, "got": len(vector)},
        )
    values = [float(v) for v in vector]
    if not all(math.isfinite(v) for v in values):
        raise ValueError("embedding contains a non-finite value")
    norm = math.sqrt(math.fsum(v * v for v in values))
    if norm == 0.0:
        raise ValueError("embedding has zero norm")
    return tuple(v / norm for v in values)


class DenseStage:
    """IndexStage + PC13 ``DenseRetriever``; one exact vector index per build."""

    spec = StageSpec(name=DENSE_STAGE, version="1")

    def __init__(
        self, embedder: EmbeddingPort, input_policy: IndexInputPolicy | None = None
    ) -> None:
        self._embedder = embedder
        self._input_policy = input_policy
        self._indexes: dict[str, tuple[VersionedModelSpec, dict[str, tuple[float, ...]]]] = {}

    @property
    def embedder(self) -> EmbeddingPort:
        return self._embedder

    @property
    def input_policy(self) -> IndexInputPolicy | None:
        return self._input_policy

    def effective_pins(self) -> dict[str, Any]:
        """What this stage really runs with, read from the wired objects (N1)."""
        return {
            "model_versions": self._embedder.spec,
            "index_input_policy": input_policy_pin(self._input_policy),
        }

    def _clean(self, text: str) -> str:
        return self._input_policy.apply(text) if self._input_policy else text

    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> StageReport:
        model = self._embedder.spec
        # The policy runs here, not in an embedder wrapper: a provider never sees the raw text.
        raw = self._embedder.embed([self._clean(model.passage_prefix + c.text) for c in chunks])
        if len(raw) != len(chunks):
            raise ValueError("the embedder returned a different number of vectors")
        # unit_vector builds new tuples: the embedder's (mutable) lists are never kept.
        vectors = {c.chunk_id: unit_vector(v, model) for c, v in zip(chunks, raw, strict=True)}
        self._indexes[build_id] = (model, vectors)
        return StageReport(
            name=self.spec.name,
            version=self.spec.version,
            entry_count=len(vectors),
            chunk_ids_sha256=chunk_ids_sha256(list(vectors)),
            model=model,
            payload_sha256=self._payload_sha256(build_id),
        )

    def discard(self, build_id: str) -> None:
        self._indexes.pop(build_id, None)

    def payload_sha256(self, build_id: str) -> str | None:
        """Digest of the model pin and vectors now held for the build (see Bm25Stage)."""
        return self._payload_sha256(build_id) if build_id in self._indexes else None

    def _payload_sha256(self, build_id: str) -> str:
        model, vectors = self._indexes[build_id]
        return content_id(
            "dense_index_payload",
            {
                "model": model.model_dump(mode="json"),
                "vectors": [[cid, list(vectors[cid])] for cid in sorted(vectors)],
            },
        )

    def chunk_ids(self, build_id: str) -> frozenset[str] | None:
        index = self._indexes.get(build_id)
        return frozenset(index[1]) if index is not None else None

    def model(self, build_id: str) -> VersionedModelSpec | None:
        index = self._indexes.get(build_id)
        return index[0] if index is not None else None

    def embed_query(self, query: str, model: VersionedModelSpec) -> tuple[float, ...]:
        if self._embedder.spec != model:
            raise ContractError(
                ErrorCode.VECTOR_VERSION_MISMATCH, "query embedder differs from the pinned model"
            )
        try:
            (raw,) = self._embedder.embed([self._clean(model.query_prefix + query)])
        except Exception as exc:  # provider down / broken: a system failure, never a gap
            raise ContractError(
                ErrorCode.RETRIEVER_UNAVAILABLE,
                "query embedding failed",
                {"leg": "dense", "error": type(exc).__name__},
            ) from None
        try:
            return unit_vector(raw, model)
        except ValueError as exc:
            raise ContractError(
                ErrorCode.RETRIEVER_UNAVAILABLE, "query embedding is unusable", {"leg": "dense"}
            ) from exc

    def search(
        self,
        plan: RetrievalPlan,
        query_vector: Sequence[float],
        model: VersionedModelSpec,
        authorized: Mapping[str, IndexedChunkRef],
    ) -> list[RankedCandidate]:
        index = self._indexes.get(plan.build_id)
        if index is None:
            raise ContractError(
                ErrorCode.INDEX_STALE, "no vector index for this build", {"stage": "dense"}
            )
        index_model, vectors = index
        if index_model != model or len(query_vector) != index_model.dimension:
            raise ContractError(
                ErrorCode.VECTOR_VERSION_MISMATCH,
                "query model/dimension differs from the build's vector index",
                {"build_id": plan.build_id},
            )
        scores = {
            cid: math.fsum(a * b for a, b in zip(vectors[cid], query_vector, strict=True))
            for cid in sorted(authorized)
            if cid in vectors
        }
        ranked = sorted(scores, key=lambda cid: rank_key(cid, scores[cid]))[: plan.dense_k]
        return [
            RankedCandidate(
                build_id=plan.build_id,
                chunk_id=cid,
                source_variant_id=authorized[cid].source_variant_id,
                score_kind=ScoreKind.DENSE,
                score=scores[cid],
                rank=rank,
                pass_no=plan.pass_no,
                scope_ids=authorized[cid].allowed_scope_ids,
            )
            for rank, cid in enumerate(ranked, start=1)
        ]


class HashingTestEmbedder:
    """TEST DOUBLE, not a model: signed feature hashing of the BM25 analyzer's terms.

    Deterministic on every OS and needs no download, so CI can exercise the dense leg,
    pins and failure paths. Its vectors only reflect shared terms; they carry no semantic
    similarity, and results with it are never evidence that dense retrieval works.
    """

    backend: DenseBackend = "TEST_DOUBLE"

    def __init__(self, dimension: int = 64, revision: str = "1") -> None:
        self._tokenizer = VietnameseTokenizer()
        self._spec = VersionedModelSpec(
            model_id="sarag-test-hashing-embedder", revision=revision, dimension=dimension
        )

    @property
    def spec(self) -> VersionedModelSpec:
        return self._spec

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vector = [0.0] * self._spec.dimension
            for term in self._tokenizer.terms(text):
                digest = hashlib.sha256(term.encode("utf-8")).digest()
                slot = int.from_bytes(digest[:4], "big") % self._spec.dimension
                vector[slot] += 1.0 if digest[4] & 1 else -1.0
            out.append(vector)
        return out
