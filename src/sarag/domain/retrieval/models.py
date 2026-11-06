"""M2B retrieval contracts: SC15 RetrievalPlan, SC16 RankedCandidate, PC14 CandidateSet, the
versioned baseline configuration and the typed retrieval result.

V3.1 names ``ScopeFilter`` and ``ScoreKind`` without defining them, and has no retrieval
response schema; the shapes below are the M2B choices recorded in ``docs/CONTRACT_NOTES.md``.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    NonNegativeInt,
    PositiveInt,
    field_validator,
    model_validator,
)

from sarag.contracts.ids import UUID4, NonEmptyStr, SHA256Hex, content_id
from sarag.contracts.locators import TypedLocator
from sarag.domain.index.builds import (
    INDEX_NAMESPACES,
    BuildConfig,
    IndexedChunkRef,
    VersionedModelSpec,
)
from sarag.domain.index.models import BuildMode
from sarag.domain.knowledge.models import canonical_variant_field

_FROZEN = ConfigDict(frozen=True, extra="forbid")

PassNo = Literal[1, 2]  # SC15; the M2B baseline only ever runs pass 1


class ScoreKind(StrEnum):
    """SC16. Scores of different kinds are never compared or merged as probabilities."""

    BM25 = "BM25"
    DENSE = "DENSE"
    RRF = "RRF"
    RERANK = "RERANK"  # reserved; no reranker exists in M2B


class ScopeFilter(BaseModel):
    """SC15 scope ceiling / filter: the scope IDs and source roles a reader may see.

    Both sets are required and non-empty: an empty set is never a wildcard (SC04). A chunk
    passes only if its role is listed and it shares at least one scope ID with the filter,
    so a member without scope IDs (UNKNOWN) never passes.
    """

    model_config = _FROZEN

    scope_ids: tuple[UUID4, ...] = Field(min_length=1)
    roles: tuple[NonEmptyStr, ...] = Field(min_length=1)

    @field_validator("scope_ids", "roles", mode="before")
    @classmethod
    def _canonical_set(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple, set, frozenset)):
            return tuple(sorted({str(v) for v in value}))
        return value

    def narrows(self, ceiling: ScopeFilter) -> bool:
        return set(self.scope_ids) <= set(ceiling.scope_ids) and set(self.roles) <= set(
            ceiling.roles
        )

    def admits(self, ref: IndexedChunkRef) -> bool:
        return ref.scope_role in self.roles and bool(
            set(ref.allowed_scope_ids or ()) & set(self.scope_ids)
        )


class Bm25Params(BaseModel):
    """Okapi BM25 (Lucene IDF form), see ``lexical.py``."""

    model_config = _FROZEN

    k1: FiniteFloat = Field(1.2, ge=0)
    b: FiniteFloat = Field(0.75, ge=0, le=1)


class RrfParams(BaseModel):
    """Reciprocal Rank Fusion: score(d) = sum over legs of 1 / (k + rank_leg(d))."""

    model_config = _FROZEN

    k: PositiveInt = 60


BASELINE_PROFILE = "BASELINE_HYBRID_RRF"


class RetrievalConfig(BaseModel):
    """The pinned, versioned retrieval profile; its hash is the SC15 / PC14 ``config_hash``.

    Only the fixed baseline exists: BM25 + dense + RRF, both legs required, no rerank, no
    adaptive pass, no trust/conflict/gap signal. A later profile is a new ``profile_id``.
    """

    model_config = _FROZEN

    profile_id: Literal["BASELINE_HYBRID_RRF"]
    profile_version: Literal["1"]
    build_config_hash: SHA256Hex
    index_namespace: NonEmptyStr
    tokenizer_id: NonEmptyStr
    model: VersionedModelSpec
    bm25: Bm25Params
    rrf: RrfParams
    bm25_k: PositiveInt = Field(le=1000)
    dense_k: PositiveInt = Field(le=1000)
    top_k: PositiveInt = Field(le=100)
    deadline_ms: PositiveInt
    degraded_policy: Literal["FAIL_CLOSED"]  # a failed leg fails the request (ER14)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.index_namespace not in INDEX_NAMESPACES.values():
            raise ValueError("unknown index namespace")
        if self.top_k > self.bm25_k + self.dense_k:
            raise ValueError("top_k exceeds the fused candidate budget")
        return self

    @property
    def config_hash(self) -> str:
        return content_id("retrieval_config", self.model_dump(mode="json"))


def baseline_retrieval_config(build_config: BuildConfig) -> RetrievalConfig:
    """The fixed M2B baseline over a sandbox build made with ``build_config``."""
    if build_config.tokenizer_id is None or build_config.model_versions is None:
        raise ValueError("the baseline needs a build config with tokenizer and model pins")
    return RetrievalConfig(
        profile_id=BASELINE_PROFILE,
        profile_version="1",
        build_config_hash=build_config.config_hash,
        index_namespace=INDEX_NAMESPACES[BuildMode.SANDBOX_DEV],
        tokenizer_id=build_config.tokenizer_id,
        model=build_config.model_versions,
        bm25=Bm25Params(),
        rrf=RrfParams(),
        bm25_k=50,
        dense_k=50,
        top_k=10,
        deadline_ms=30_000,
        degraded_policy="FAIL_CLOSED",
    )


class RetrievalPlan(BaseModel):
    """SC15: one immutable plan per pass, shared by every search leg of that pass."""

    model_config = _FROZEN

    plan_id: UUID4
    query_id: UUID4
    build_id: SHA256Hex
    config_hash: SHA256Hex
    scope_ceiling: ScopeFilter
    pass_no: PassNo
    bm25_k: PositiveInt
    dense_k: PositiveInt
    rerank_k: PositiveInt | None = None
    filters: ScopeFilter | None = None
    retry_remaining: NonNegativeInt
    deadline_ms: PositiveInt

    @model_validator(mode="after")
    def _filters_only_narrow(self) -> Self:
        if self.filters is not None and not self.filters.narrows(self.scope_ceiling):
            raise ValueError("filters may only narrow the scope ceiling")
        return self

    @property
    def effective_scope(self) -> ScopeFilter:
        return self.filters if self.filters is not None else self.scope_ceiling


class RankedCandidate(BaseModel):
    """SC16. ``source_variant_id`` is canonical; ``variant_id`` is a read alias (V32-01)."""

    model_config = _FROZEN

    build_id: SHA256Hex
    chunk_id: SHA256Hex
    source_variant_id: UUID4
    score_kind: ScoreKind
    score: FiniteFloat
    rank: PositiveInt
    pass_no: PassNo
    span_locator: TypedLocator | None = None
    scope_ids: tuple[UUID4, ...] | None = None
    index_ref_id: NonEmptyStr | None = None

    _variant_alias = model_validator(mode="before")(canonical_variant_field)


class CandidateSet(BaseModel):
    """PC14 output: fused RRF items over one build plus the component stage scores."""

    model_config = _FROZEN

    build_id: SHA256Hex
    items: tuple[RankedCandidate, ...]
    stage_scores: tuple[RankedCandidate, ...]
    evidence_budget: PositiveInt

    @model_validator(mode="after")
    def _one_build_ranked(self) -> Self:
        if any(c.build_id != self.build_id for c in (*self.items, *self.stage_scores)):
            raise ValueError("every candidate must share the CandidateSet build_id")
        if any(c.score_kind is not ScoreKind.RRF for c in self.items):
            raise ValueError("fused items are RRF candidates")
        if [c.rank for c in self.items] != list(range(1, len(self.items) + 1)):
            raise ValueError("fused ranks must be 1..n")
        if len({c.chunk_id for c in self.items}) != len(self.items):
            raise ValueError("fused items are deduplicated by (build_id, chunk_id)")
        return self


DenseBackend = Literal["TEST_DOUBLE", "LOCAL_MODEL"]


class RetrievalHit(BaseModel):
    """One returned chunk with its evidence lineage (SC10 membership) and every rank."""

    model_config = _FROZEN

    rank: PositiveInt
    build_id: SHA256Hex
    chunk_id: SHA256Hex
    chunkset_id: SHA256Hex
    source_variant_id: UUID4
    index_namespace: NonEmptyStr
    scope_role: NonEmptyStr
    allowed_scope_ids: tuple[UUID4, ...]
    span_refs: tuple[TypedLocator, ...]
    text: str
    text_sha256: SHA256Hex | None
    fused: RankedCandidate
    lexical: RankedCandidate | None
    dense: RankedCandidate | None


class RetrievalDiagnostics(BaseModel):
    """E00 sandbox trace. NON_BENCHMARK: counts and pins, never Recall/MRR/nDCG."""

    model_config = _FROZEN

    experiment: Literal["E00", "E0", "E1", "E2"] = "E00"
    benchmark: Literal["NON_BENCHMARK"] = "NON_BENCHMARK"
    method: Literal["BM25+DENSE+RRF", "DENSE_ONLY"] = "BM25+DENSE+RRF"
    profile_id: NonEmptyStr
    retrieval_config_hash: SHA256Hex
    build_config_hash: SHA256Hex
    tokenizer_id: NonEmptyStr
    model: VersionedModelSpec
    dense_backend: DenseBackend
    rrf_k: PositiveInt
    members: NonNegativeInt
    authorized_members: NonNegativeInt
    lexical_candidates: NonNegativeInt
    dense_candidates: NonNegativeInt
    overlap: NonNegativeInt
    fused_candidates: NonNegativeInt
    returned: NonNegativeInt
    # Wall-clock timings: informative only, excluded from ``ranking_digest``.
    elapsed_ms: dict[str, float]


class RetrievalResult(BaseModel):
    model_config = _FROZEN

    plan: RetrievalPlan
    hits: tuple[RetrievalHit, ...]
    diagnostics: RetrievalDiagnostics

    def ranking_digest(self) -> str:
        """Digest of everything deterministic: the build, config, scope and ranked hits
        (trace IDs and timings excluded). Identical queries give identical digests."""
        return content_id(
            "retrieval_ranking",
            {
                "build_id": self.plan.build_id,
                "config_hash": self.plan.config_hash,
                "scope": self.plan.effective_scope.model_dump(mode="json"),
                "hits": [h.model_dump(mode="json") for h in self.hits],
            },
        )
