"""PC12 lexical leg: an explicit Okapi BM25 index per build (no keyword counting).

For a query with distinct terms Q, over the documents D a reader is authorized to see::

    idf(t)     = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))           (Lucene form, > 0)
    score(d)   = sum_{t in Q} idf(t) * tf(t,d) * (k1 + 1)
                              / (tf(t,d) + k1 * (1 - b + b * |d| / avgdl))

N, df and avgdl are computed over the authorized documents only, so a score never
depends on chunks the reader cannot see. ``|d|`` counts every term of ``d`` (unigrams and
bigrams, see ``tokenizer.py``). Documents without a query term score 0 and are not
returned. Ranking is by score rounded to 1e-9 (so last-bit ``log`` differences between C
libraries cannot reorder results), then by ``chunk_id``.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import content_id
from sarag.domain.index.builder import StageReport
from sarag.domain.index.builds import (
    LEXICAL_STAGE,
    IndexedChunkRef,
    IndexInputPolicy,
    StageSpec,
    chunk_ids_sha256,
    input_policy_pin,
)
from sarag.domain.index.models import Chunk
from sarag.domain.retrieval.models import Bm25Params, RankedCandidate, RetrievalPlan, ScoreKind
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer

SCORE_DECIMALS = 9


def rank_key(chunk_id: str, score: float) -> tuple[float, str]:
    return (-round(score, SCORE_DECIMALS), chunk_id)


class Bm25Stage:
    """IndexStage + PC12 ``LexicalRetriever``: per-build term statistics.

    Staged data is only read through ``BaselineHybridRetriever``, which serves a build
    only once the builder reports it VALIDATED and current; a failed build is discarded.
    """

    spec = StageSpec(name=LEXICAL_STAGE, version="1")

    def __init__(
        self, tokenizer: VietnameseTokenizer, input_policy: IndexInputPolicy | None = None
    ) -> None:
        self._tokenizer = tokenizer
        self._input_policy = input_policy
        # Per-document term frequencies are read-only views (PR #5 R05): no caller or later
        # step can edit a committed posting in place.
        self._docs: dict[str, dict[str, Mapping[str, int]]] = {}

    @property
    def tokenizer_id(self) -> str:
        return self._tokenizer.tokenizer_id

    @property
    def input_policy(self) -> IndexInputPolicy | None:
        return self._input_policy

    def effective_pins(self) -> dict[str, Any]:
        """What this stage really runs with, read from the wired objects (N1)."""
        return {
            "tokenizer_id": self.tokenizer_id,
            "index_input_policy": input_policy_pin(self._input_policy),
        }

    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> StageReport:
        clean = self._input_policy.apply if self._input_policy else (lambda text: text)
        docs: dict[str, Mapping[str, int]] = {
            c.chunk_id: MappingProxyType(dict(Counter(self._tokenizer.terms(clean(c.text)))))
            for c in chunks
        }
        self._docs[build_id] = docs
        return StageReport(
            name=self.spec.name,
            version=self.spec.version,
            entry_count=len(docs),
            chunk_ids_sha256=chunk_ids_sha256(list(docs)),
            tokenizer_id=self.tokenizer_id,
            payload_sha256=self._payload_sha256(build_id),
        )

    def discard(self, build_id: str) -> None:
        self._docs.pop(build_id, None)

    def chunk_ids(self, build_id: str) -> frozenset[str] | None:
        docs = self._docs.get(build_id)
        return frozenset(docs) if docs is not None else None

    def payload_sha256(self, build_id: str) -> str | None:
        """Digest of the postings now held for the build; the builder keeps the digest
        reported at staging, and the retriever compares the two on every read."""
        return self._payload_sha256(build_id) if build_id in self._docs else None

    def _payload_sha256(self, build_id: str) -> str:
        docs = self._docs[build_id]
        return content_id(
            "bm25_index_payload",
            {
                "tokenizer_id": self.tokenizer_id,
                "documents": [
                    [cid, sorted([term, tf] for term, tf in docs[cid].items())]
                    for cid in sorted(docs)
                ],
            },
        )

    def search(
        self,
        plan: RetrievalPlan,
        query_terms: Sequence[str],
        authorized: Mapping[str, IndexedChunkRef],
        params: Bm25Params,
    ) -> list[RankedCandidate]:
        index = self._docs.get(plan.build_id)
        if index is None:
            raise ContractError(
                ErrorCode.INDEX_STALE, "no lexical index for this build", {"stage": "bm25"}
            )
        docs = {cid: index[cid] for cid in sorted(authorized) if cid in index}
        if not docs:
            return []
        n = len(docs)
        lengths = {cid: sum(tf.values()) for cid, tf in docs.items()}
        total = sum(lengths.values())
        terms = sorted(set(query_terms))
        df = {t: sum(1 for tf in docs.values() if t in tf) for t in terms}
        idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in terms if df[t]}
        if total == 0 or not idf:  # no searchable postings / no query term: a valid empty leg
            return []
        avgdl = total / n
        k1, b = params.k1, params.b
        scores: dict[str, float] = {}
        for cid, tf in docs.items():
            norm = k1 * (1 - b + b * lengths[cid] / avgdl)
            parts = [idf[t] * tf[t] * (k1 + 1) / (tf[t] + norm) for t in idf if tf.get(t)]
            if parts:
                scores[cid] = math.fsum(parts)
        ranked = sorted(scores, key=lambda cid: rank_key(cid, scores[cid]))[: plan.bm25_k]
        return [
            RankedCandidate(
                build_id=plan.build_id,
                chunk_id=cid,
                source_variant_id=authorized[cid].source_variant_id,
                score_kind=ScoreKind.BM25,
                score=scores[cid],
                rank=rank,
                pass_no=plan.pass_no,
                scope_ids=authorized[cid].allowed_scope_ids,
            )
            for rank, cid in enumerate(ranked, start=1)
        ]
