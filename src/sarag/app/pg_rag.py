"""Phase 7C/8: answers from an index built by the ELT job (PostgreSQL + pgvector).

retrieval (BM25 + dense, RRF; ``sarag.pipeline``) -> context (``assemble_context``) ->
``ask``: extractive TEST_DOUBLE answer (no model call) | ``answer``: one grounded LLMPort call
(``sarag.app.generation``) -> citations with the source locators. Only ADMITTED documents of
the configured index are searchable (``PgIndexSearch``). The response has the shape of the M3
answer (``http._public``), so the BFF and the web client need no change.

Used only when ``SARAG_RAG_BACKEND=postgres`` (synthetic dev profile); the connection uses a
read-only role. No question text, document text or identity is logged here.

SEC9C-06/07: the index must have been built with this pipeline's chunking and embedding model, and
an index whose corpus is not synthetic is served only when ``SARAG_RAG_PUBLICATION_APPROVED_INDEX``
names it (a separate owner publication decision). Every retrieved chunk is re-read through the
index membership and the document's current admission before it enters the context, so a source
revoked after start-up is never shown, cited or sent to a model.
"""

from __future__ import annotations

import math
import re
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from sarag.app.generation import GroundedGenerator, public_usage
from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.context import ContextPack, Evidence, assemble_context
from sarag.pipeline.embedding import make_embedder
from sarag.pipeline.retrieval import Retriever
from sarag.storage.postgres import PgIndexSearch

SYNTHETIC_CORPUS = re.compile(r"(?:^|-)synthetic(?:-|$)")


class IndexBindingError(RuntimeError):
    """The configured index cannot be served (wrong build or no publication approval)."""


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
        publication_approved_index: str | None = None,
    ) -> None:
        if pipeline.embedding.provider not in ("hashing_test", "sentence_transformers"):
            raise ValueError("the synthetic RAG backend uses a local or test embedder only")
        self._url, self.index_id, self.pipeline = url, index_id, pipeline
        self._connect = connect
        self._approved_index = publication_approved_index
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
            search = PgIndexSearch(self._conn, self.index_id)
            problem = None
            if (
                search.chunking_hash != self.pipeline.chunking.config_hash
                or search.model_key != self.pipeline.embedding.model_key
            ):
                problem = "INDEX_BUILD_MISMATCH"
            elif (
                not SYNTHETIC_CORPUS.search(search.corpus_label or "")
                and self._approved_index != self.index_id
            ):
                problem = "INDEX_NOT_APPROVED_FOR_SERVING"
            if problem:
                self._conn.close()
                self._conn, self._search = None, None
                raise IndexBindingError(problem)
            self._search = search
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

    def warm(self) -> None:
        """Opens the connection and loads titles and term statistics ahead of the first question
        (Phase 9: moves ~1 s of first-request latency to instance start-up)."""
        with self._lock:
            self._open()

    def meta(self) -> dict[str, Any]:
        return {
            "backend": "postgres",
            "index_id": self.index_id,
            "pipeline_id": self.pipeline.pipeline_id,
            "embedding_model": self.pipeline.embedding.model_id,
            "llm": {"model_id": "extractive-test-double", "backend": "TEST_DOUBLE"},
        }

    def _retrieve(
        self, query: str
    ) -> tuple[Any, ContextPack, dict[str, str], dict[str, float], dict[str, Any]]:
        with self._lock:
            t0 = self._clock()
            _, search = self._open()
            retriever = Retriever(
                self.pipeline, lexical=search, dense=search, embedder=self._embedder
            )
            outcome = retriever.retrieve(query)
            t1 = self._clock()
            # Membership and admission re-checked per chunk, now (not from the BM25 cache).
            pack = assemble_context(outcome.hits, search.chunk, self.pipeline.context)
            titles = dict(self._titles)
            weight = weights(set(words(query)), self._df, self._n_chunks)
        t2 = self._clock()
        diagnostics = {
            "retrieval_ms": round((t1 - t0) * 1000, 1),
            "context_ms": round((t2 - t1) * 1000, 1),
            "hits": len(outcome.hits),
            "context_items": len(pack.evidence),
            "legs": sorted({leg for h in outcome.hits for leg in h.legs}),
            "pipeline_config": self.pipeline.config_hash,
        }
        return outcome, pack, titles, weight, diagnostics

    def ask(self, query: str, trace_id: uuid.UUID) -> dict[str, Any]:
        """``/api/v1/ask``: the extractive test double only. No language model is ever called
        here, so this path needs no budget reservation."""
        _, pack, titles, weight, diagnostics = self._retrieve(query)
        t2 = self._clock()
        answer, cited = _extract(weight, pack)
        diagnostics["generation_ms"] = round((self._clock() - t2) * 1000, 1)
        return self._result(trace_id, answer, cited, "NO_EVIDENCE", titles, diagnostics)

    def answer(
        self,
        query: str,
        history: Sequence[Mapping[str, str]],
        generator: GroundedGenerator,
        budget_tokens: int,
        trace_id: uuid.UUID,
    ) -> dict[str, Any]:
        """``/api/v1/answer``: retrieval -> context -> one LLMPort call -> checked citations, plus
        the usage the BFF settles its reservation with. No evidence: ABSTAIN, no model call."""
        _, full, titles, _, diagnostics = self._retrieve(query)
        # Only evidence that can be cited (it has a source locator) is shown to the model.
        pack = ContextPack([e for e in full.evidence if e.locators], full.tokens, full.dropped)
        diagnostics["generation"] = generator.spec
        if not pack.evidence:
            diagnostics["generation_ms"] = 0.0
            out = self._result(trace_id, None, [], "NO_EVIDENCE", titles, diagnostics)
            return {**out, "usage": {"input_tokens": 0, "output_tokens": 0, "source": "none"}}
        t2 = self._clock()
        g = generator.generate(query, history, pack, budget_tokens)  # GenerationError propagates
        diagnostics["generation_ms"] = round((self._clock() - t2) * 1000, 1)
        diagnostics["prompt_sha256"] = g.prompt_sha256
        out = self._result(
            trace_id, g.answer, g.cited, g.reason or "NO_EVIDENCE", titles, diagnostics
        )
        return {**out, "usage": public_usage(g)}

    def _result(
        self,
        trace_id: uuid.UUID,
        answer: str | None,
        cited: list[Evidence],
        reason: str,
        titles: Mapping[str, str],
        diagnostics: dict[str, Any],
    ) -> dict[str, Any]:
        base = {"trace_id": str(trace_id), "build_id": self.build_id, "diagnostics": diagnostics}
        if not cited:
            return {
                "action": "ABSTAIN",
                "answer": None,
                "reason_code": reason,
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
