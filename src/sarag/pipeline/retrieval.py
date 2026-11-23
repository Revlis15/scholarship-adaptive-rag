"""Configurable retrieval: BM25, dense, hybrid (RRF), optional reranking and query processing.

Search backends are ports: ``LexicalSearch`` and ``DenseSearch``. ``InMemoryLexicalIndex``
is an Okapi BM25 over the same Vietnamese analyzer the contract core uses; ``DenseSearch``
is implemented over pgvector in ``sarag.storage.postgres`` and in memory for tests.
Ties are broken by chunk ID so every ranking is deterministic.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from sarag.domain.retrieval.tokenizer import VietnameseTokenizer
from sarag.pipeline.config import PipelineConfig, RerankConfig
from sarag.pipeline.embedding import TextEmbedder

Ranked = list[tuple[str, float]]  # (chunk_id, score), best first


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    score: float
    rank: int
    legs: dict[str, int] = field(default_factory=dict)  # leg name -> rank in that leg


class LexicalSearch(Protocol):
    def search_lexical(self, query: str, k: int) -> Ranked: ...


class DenseSearch(Protocol):
    def search_dense(self, vector: Sequence[float], k: int) -> Ranked: ...


class Reranker(Protocol):
    def rerank(self, query: str, hits: list[Hit], top_n: int) -> list[Hit]: ...


class QueryProcessor(Protocol):
    """Rewrites a query and labels it; Adaptive Routing will choose a pipeline by the label."""

    def process(self, query: str) -> tuple[str, dict[str, Any]]: ...


class NoReranker:
    def rerank(self, query: str, hits: list[Hit], top_n: int) -> list[Hit]:
        return hits[:top_n]


class PassthroughQuery:
    def process(self, query: str) -> tuple[str, dict[str, Any]]:
        return query.strip(), {"route": "default"}


def make_reranker(config: RerankConfig) -> Reranker:
    if config.provider == "none":
        return NoReranker()
    raise ValueError(f"unknown reranker {config.provider}")  # pragma: no cover


def _order(scores: dict[str, float]) -> Ranked:
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


class InMemoryLexicalIndex:
    """Okapi BM25 (Lucene IDF) over chunk texts."""

    def __init__(self, k1: float = 1.2, b: float = 0.75) -> None:
        self._tokenizer = VietnameseTokenizer()
        self._k1, self._b = k1, b
        self._docs: dict[str, Counter[str]] = {}
        self._lengths: dict[str, int] = {}
        self._df: Counter[str] = Counter()

    def add(self, chunk_id: str, text: str) -> None:
        if chunk_id in self._docs:
            return
        terms = Counter(self._tokenizer.terms(text))
        self._docs[chunk_id] = terms
        self._lengths[chunk_id] = sum(terms.values())
        self._df.update(terms.keys())

    def __len__(self) -> int:
        return len(self._docs)

    def search_lexical(self, query: str, k: int) -> Ranked:
        n = len(self._docs)
        if n == 0:
            return []
        avg = sum(self._lengths.values()) / n or 1.0
        q_terms = set(self._tokenizer.terms(query))
        scores: dict[str, float] = {}
        for term in q_terms:
            df = self._df.get(term, 0)
            if not df:
                continue
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            for cid, terms in self._docs.items():
                tf = terms.get(term, 0)
                if tf:
                    norm = self._k1 * (1 - self._b + self._b * self._lengths[cid] / avg)
                    scores[cid] = scores.get(cid, 0.0) + idf * tf * (self._k1 + 1) / (tf + norm)
        return _order(scores)[:k]


class InMemoryDenseIndex:
    """Exact cosine search over unit vectors (tests and small corpora)."""

    def __init__(self) -> None:
        self._vectors: dict[str, list[float]] = {}

    def add(self, chunk_id: str, vector: Sequence[float]) -> None:
        self._vectors[chunk_id] = list(vector)

    def search_dense(self, vector: Sequence[float], k: int) -> Ranked:
        scores = {
            cid: math.fsum(a * b for a, b in zip(v, vector, strict=True))
            for cid, v in self._vectors.items()
        }
        return _order(scores)[:k]


def rrf(legs: dict[str, Ranked], k: int) -> list[Hit]:
    """Reciprocal Rank Fusion: score(d) = sum over legs of 1 / (k + rank)."""
    scores: dict[str, float] = {}
    ranks: dict[str, dict[str, int]] = {}
    for name, ranked in legs.items():
        for rank, (cid, _) in enumerate(ranked, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
            ranks.setdefault(cid, {})[name] = rank
    return [
        Hit(cid, score, i, ranks[cid]) for i, (cid, score) in enumerate(_order(scores), start=1)
    ]


@dataclass
class RetrievalOutcome:
    query: str
    processed_query: str
    labels: dict[str, Any]
    hits: list[Hit]
    config_hash: str


class Retriever:
    def __init__(
        self,
        config: PipelineConfig,
        *,
        lexical: LexicalSearch | None,
        dense: DenseSearch | None,
        embedder: TextEmbedder | None,
        reranker: Reranker | None = None,
        query_processor: QueryProcessor | None = None,
    ) -> None:
        mode = config.retrieval.mode
        if mode in ("bm25", "hybrid_rrf") and lexical is None:
            raise ValueError(f"retrieval mode {mode} needs a lexical backend")
        if mode in ("dense", "hybrid_rrf") and (dense is None or embedder is None):
            raise ValueError(f"retrieval mode {mode} needs a dense backend and an embedder")
        self.config = config
        self._lexical, self._dense, self._embedder = lexical, dense, embedder
        self._reranker = reranker or make_reranker(config.rerank)
        self._query = query_processor or PassthroughQuery()

    def retrieve(self, query: str) -> RetrievalOutcome:
        r = self.config.retrieval
        processed, labels = self._query.process(query)
        legs: dict[str, Ranked] = {}
        if r.mode in ("bm25", "hybrid_rrf") and self._lexical is not None:
            legs["bm25"] = self._lexical.search_lexical(processed, r.bm25_k)
        if (
            r.mode in ("dense", "hybrid_rrf")
            and self._dense is not None
            and self._embedder is not None
        ):
            legs["dense"] = self._dense.search_dense(
                self._embedder.embed_query(processed), r.dense_k
            )
        if r.mode == "hybrid_rrf":
            hits = rrf(legs, r.rrf_k)
        else:
            [(name, ranked)] = legs.items()
            hits = [Hit(cid, score, i, {name: i}) for i, (cid, score) in enumerate(ranked, start=1)]
        hits = self._reranker.rerank(processed, hits, min(self.config.rerank.top_n, r.top_k))
        return RetrievalOutcome(query, processed, labels, hits[: r.top_k], self.config.config_hash)
