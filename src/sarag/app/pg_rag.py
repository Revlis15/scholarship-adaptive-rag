"""Phase 7C: answers from an index built by the ELT job (PostgreSQL + pgvector).

retrieval (BM25 + dense, RRF; ``sarag.pipeline``) -> context (``assemble_context``) ->
extractive TEST_DOUBLE answer -> citations with the source locators. Only ADMITTED documents of
the configured index are searchable (``PgIndexSearch``). The response has the shape of the M3
answer (``http._public``), so the BFF and the web client need no change.

Used only when ``SARAG_RAG_BACKEND=postgres`` (synthetic dev profile); the connection uses a
read-only role. No question text, document text or identity is logged here.
"""

from __future__ import annotations

import math
import re
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.context import ContextPack, Evidence, assemble_context
from sarag.pipeline.embedding import make_embedder
from sarag.pipeline.retrieval import Retriever
from sarag.storage.postgres import PgIndexSearch, RagRepository

# Words that carry no topic on their own. The deterministic test-double relevance gate weights the
# remaining question words by IDF over the index: the best evidence must cover at least half of the
# question's weight, and a further item is cited only when it covers question words not covered yet
# (multi-source answers). A word absent from the index weighs most, so a question about something
# that is not indexed (an unpublished source, an unknown programme) is not answered.
STOPWORDS = frozenset(
    [
        "là",
        "gì",
        "của",
        "và",
        "có",
        "các",
        "cho",
        "những",
        "được",
        "về",
        "với",
        "trong",
        "theo",
        "khi",
        "nào",
        "bao",
        "nhiêu",
        "thì",
        "này",
        "đó",
        "một",
        "như",
        "thế",
        "làm",
        "sao",
        "không",
        "hay",
        "hoặc",
        "nếu",
        "tôi",
        "em",
        "mình",
        "bạn",
        "cần",
        "phải",
        "ở",
        "tại",
        "từ",
        "đến",
        "do",
        "để",
        "ra",
        "vào",
        "the",
        "a",
        "an",
        "of",
        "and",
        "or",
        "to",
        "for",
        "in",
        "on",
        "is",
        "are",
        "what",
        "when",
        "how",
        "which",
    ]
)
_WORD = re.compile(r"\w+", re.UNICODE)
_SENTENCE = re.compile(r"(?<=[.!?;:])\s+|\n+")
MIN_OVERLAP = 0.5
MIN_EXTRA = 0.2
MAX_CITED = 3


def words(text: str) -> list[str]:
    norm = unicodedata.normalize("NFC", text).lower()
    return [w for w in _WORD.findall(norm) if len(w) > 1 and w not in STOPWORDS]


def weights(query_words: set[str], df: Mapping[str, int], n_chunks: int) -> dict[str, float]:
    return {w: math.log((n_chunks + 1) / (df.get(w, 0) + 0.5)) for w in query_words}


def covered(weight: Mapping[str, float], text: str) -> set[str]:
    return set(weight) & set(words(text))


def share(weight: Mapping[str, float], hit: set[str]) -> float:
    total = sum(weight.values())
    return sum(weight[w] for w in hit) / total if total > 0 else 0.0


class PgRag:
    """One read-only connection (psycopg is thread-safe; calls are serialised by a lock)."""

    def __init__(
        self,
        url: str,
        index_id: str,
        pipeline: PipelineConfig,
        *,
        connect: Callable[[str], Any] | None = None,
        env: Mapping[str, str] | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        if pipeline.embedding.provider not in ("hashing_test", "sentence_transformers"):
            raise ValueError("the synthetic RAG backend uses a local or test embedder only")
        self._url, self.index_id, self.pipeline = url, index_id, pipeline
        self._connect = connect
        self._embedder = make_embedder(pipeline.embedding, env or {})
        self._clock = clock
        self._lock = threading.Lock()
        self._conn: Any = None
        self._search: PgIndexSearch | None = None
        self._titles: dict[str, str] = {}
        self._df: dict[str, int] = {}
        self._n_chunks = 0
        self.build_id = f"{index_id}:{pipeline.config_hash}"

    def _open(self) -> tuple[Any, PgIndexSearch]:
        if self._conn is None or self._conn.closed:
            if self._connect is None:
                from sarag.storage.postgres import connect

                self._conn = connect(self._url)
            else:
                self._conn = self._connect(self._url)
            self._conn.autocommit = True
            self._search = PgIndexSearch(self._conn, self.index_id)
            self._titles = {
                r[0]: r[1] or r[0]
                for r in self._conn.execute(
                    "SELECT document_id, title FROM rag.documents WHERE admission = 'ADMITTED'"
                ).fetchall()
            }
            texts = [
                r[0]
                for r in self._conn.execute(
                    "SELECT c.text" + PgIndexSearch._MEMBERS, (self.index_id,)
                ).fetchall()
            ]
            df: dict[str, int] = {}
            for text in texts:
                for w in set(words(text)):
                    df[w] = df.get(w, 0) + 1
            self._df, self._n_chunks = df, len(texts)
        assert self._search is not None
        return self._conn, self._search

    def meta(self) -> dict[str, Any]:
        return {
            "backend": "postgres",
            "index_id": self.index_id,
            "pipeline_id": self.pipeline.pipeline_id,
            "embedding_model": self.pipeline.embedding.model_id,
            "llm": {"model_id": "extractive-test-double", "backend": "TEST_DOUBLE"},
        }

    def ask(self, query: str, trace_id: uuid.UUID) -> dict[str, Any]:
        with self._lock:
            t0 = self._clock()
            conn, search = self._open()
            retriever = Retriever(
                self.pipeline, lexical=search, dense=search, embedder=self._embedder
            )
            outcome = retriever.retrieve(query)
            t1 = self._clock()
            pack = assemble_context(outcome.hits, RagRepository(conn).chunk, self.pipeline.context)
            titles = dict(self._titles)
            weight = weights(set(words(query)), self._df, self._n_chunks)
        t2 = self._clock()
        answer, cited = _extract(weight, pack)
        t3 = self._clock()
        diagnostics = {
            "retrieval_ms": round((t1 - t0) * 1000, 1),
            "context_ms": round((t2 - t1) * 1000, 1),
            "generation_ms": round((t3 - t2) * 1000, 1),
            "hits": len(outcome.hits),
            "context_items": len(pack.evidence),
            "legs": sorted({leg for h in outcome.hits for leg in h.legs}),
            "pipeline_config": self.pipeline.config_hash,
        }
        base = {"trace_id": str(trace_id), "build_id": self.build_id, "diagnostics": diagnostics}
        if not cited:
            return {
                "action": "ABSTAIN",
                "answer": None,
                "reason_code": "NO_EVIDENCE",
                "citations": [],
                **base,
            }
        issued = datetime.now(UTC).isoformat()
        citations = []
        for e in cited:
            locator = e.locators[0]
            citations.append(
                {
                    "label": e.label,
                    "excerpt": e.text[:300],
                    "source_label": titles.get(e.document_id, e.document_id),
                    "span_refs": list(e.locators),  # every element the chunk spans
                    "anchor": {
                        "citation_id": str(uuid.uuid4()),
                        "request_trace_id": str(trace_id),
                        "build_id": self.build_id,
                        "chunk_id": e.chunk_id,
                        "source_variant_id": e.document_id,
                        "issued_at": issued,
                        "scope_id": None,
                        "locator": locator,
                    },
                }
            )
        return {
            "action": "ANSWER",
            "answer": answer,
            "reason_code": None,
            "citations": citations,
            **base,
        }


def _extract(weight: Mapping[str, float], pack: ContextPack) -> tuple[str | None, list[Evidence]]:
    """The test-double generator: the best-matching sentence of each cited evidence item, each
    followed by its label. Evidence that fails the relevance gate is never cited."""
    scored = [(e, covered(weight, e.text)) for e in pack.evidence if e.locators]
    if not weight or not scored:
        return None, []
    best, best_hit = max(scored, key=lambda item: share(weight, item[1]))
    if share(weight, best_hit) < MIN_OVERLAP:
        return None, []
    chosen, seen = [best], set(best_hit)
    for e, hit in scored:
        if len(chosen) >= MAX_CITED:
            break
        if e is best or share(weight, hit) < MIN_EXTRA:
            continue
        if share(weight, hit - seen) > 0:
            chosen.append(e)
            seen |= hit
    chosen.sort(key=lambda e: int(e.label[1:]))
    lines = []
    for e in chosen:
        sentences = [x.strip() for x in _SENTENCE.split(e.text) if x.strip()]
        top = max(sentences, key=lambda x: (share(weight, covered(weight, x)), -len(x)))
        lines.append(f"- {top} [{e.label}]")
    return "Theo các tài liệu tổng hợp đã lập chỉ mục:\n" + "\n".join(lines), chosen
