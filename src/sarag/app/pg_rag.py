"""Phase 7C/8: answers from an index built by the ELT job (PostgreSQL + pgvector).

retrieval (BM25 + dense, RRF; ``sarag.pipeline``) -> context (``assemble_context``) ->
``ask``: extractive TEST_DOUBLE answer (no model call) | ``answer``: one grounded LLMPort call
(``sarag.app.generation``) -> citations with the source locators. Only ADMITTED documents of
the configured index are searchable (``PgIndexSearch``). The response has the shape of the M3
answer (``http._public``), so the BFF and the web client need no change.

Used only when ``SARAG_RAG_BACKEND=postgres`` (synthetic dev profile); the connection uses a
read-only role. No question text, document text or identity is logged here.

Index identity (SEC9C-06, C1): only a SEALED index is served, built with this pipeline's chunking
and embedding model, whose member set still has the sealed digest and whose ELT approval is not
revoked. It is served without a publication decision only when its binding says synthetic and every
member document is a tracked synthetic fixture (``sarag.jobs.synthetic_registry``, by bytes, not by
name). Any other index needs ``SARAG_RAG_PUBLICATION_APPROVED_INDEX=<index_id>@<identity>``, the
owner's publication decision for exactly this binding and member set (``index_identity``).

Revocation while serving (SEC9C-07, C4). Decision points, each one statement on the database:

* **per request**: the policy generation, index state and approval revocation are read first; a
  changed generation rebuilds the BM25 cache, titles (scoped to the index) and term statistics;
* **context**: the ranked hits are hydrated in one batch through membership + admission;
* **dispatch** (before the one model call): the whole evidence pack and every history dependency
  are re-validated in one statement; revoked evidence is removed, a history turn with a revoked
  dependency is left out, and without evidence there is no model call (ABSTAIN);
* **response** (after the model call, before any answer or citation leaves the API): **every**
  evidence item that was dispatched and every history dependency is re-validated, not only the
  citations the model chose (F2); if any of it was revoked meanwhile, the whole answer and its
  citations are suppressed (ABSTAIN, ``SOURCE_REVOKED``) and the usage is still reported for
  settlement. The answer carries server-side ``provenance`` (index and every document the model
  received), which the BFF stores and re-checks before a stored answer is shown or reused.

A revocation committed after the dispatch read cannot recall what the provider already received;
it only stops the answer from being shown. No database lock is held across the provider call.
History: an assistant turn is sent to the model only with server-verified ``sources`` (the stored
provenance of an account's RAG answer, always bound to this index's ``index_ref``, an empty set
included; ``[]`` without an index only for a direct-provider answer) whose documents are all
admitted at the dispatch decision, the same statement that authorises the evidence. An
assistant turn without them (guest history from the browser, a stored answer without provenance
or from another index) is left out with its question: unverified text is not evidence.
Limits: ``sarag.app.history_contract``.
"""

from __future__ import annotations

import math
import re
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from sarag.app.citation_support import best_excerpt, bind_markers, supported_facts
from sarag.app.generation import GroundedGenerator, public_usage
from sarag.app.history_contract import MAX_DEPENDENCIES
from sarag.app.product_scope import (
    ProductSources,
    ScopeDecision,
    inherited_programme,
    interleave,
    resolve,
    terms,
)
from sarag.jobs.synthetic_registry import all_synthetic
from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.context import ContextPack, Evidence, assemble_context_batch
from sarag.pipeline.embedding import LocalModelEmbedder, make_embedder
from sarag.pipeline.retrieval import Retriever
from sarag.storage.postgres import PgIndexSearch, index_identity

# The product scope decision of the ``answer`` call running in this thread (PFR-01/02). A context
# variable, not an argument, so ``_retrieve(query)`` keeps one signature for every caller.
_SCOPE: ContextVar[ScopeDecision | None] = ContextVar("sl_product_scope", default=None)


class IndexBindingError(RuntimeError):
    """The configured index cannot be served (identity, approval or publication). ``str()`` is a
    stable code."""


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
# D2-06: the BFF stops waiting 55 s after its dispatch and signs the 60 s assertion up to ~3 s
# later, so it gives up 5 to ~8 s before the assertion expires.
CALLER_MARGIN_S = 8.0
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


def warm_embedder(embedder: object) -> bool:
    """Loads a local query encoder with one throw-away query (no network, no cost). Returns
    whether it did; any other embedder is left alone."""
    if not isinstance(embedder, LocalModelEmbedder):
        return False
    embedder.embed_query("warm-up")
    return True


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
        sources: ProductSources | None = None,
    ) -> None:
        if pipeline.embedding.provider not in ("hashing_test", "sentence_transformers"):
            raise ValueError("the synthetic RAG backend uses a local or test embedder only")
        if pipeline.context.max_chunks > MAX_DEPENDENCIES:
            raise ValueError("the context may hold more documents than an answer may depend on")
        # F2: documents one answer may depend on (its evidence plus inherited history).
        self.max_dependencies = MAX_DEPENDENCIES
        # ``<index_id>@<identity>`` of the opened index, set by ``_verify`` (F2 binding).
        self.index_ref: str | None = None
        # Whether the opened index is the tracked synthetic corpus (answer labels); fail-safe True.
        self.synthetic = True
        self._url, self.index_id, self.pipeline = url, index_id, pipeline
        self._connect = connect
        self._approved_index = publication_approved_index
        self._embedder = make_embedder(pipeline.embedding, env or {})
        self._clock = clock
        self._lock = threading.Lock()
        self._conn: Any = None
        self._search: PgIndexSearch | None = None
        self._titles: dict[str, str] = {}
        # Product layer (PFR-01/02/03): source metadata of this index, words per served document,
        # the document of each member chunk. Never part of the research pipeline.
        self._sources = sources if sources is not None and sources.index_id == index_id else None
        self._doc_terms: dict[str, frozenset[str]] = {}
        self._chunk_doc: dict[str, str] = {}
        self._df: dict[str, int] = {}
        self._n_chunks = 0
        self._generation = 0
        self.build_id = f"{index_id}:{pipeline.config_hash}"

    def _open(self) -> tuple[Any, PgIndexSearch]:
        if self._conn is None or self._conn.closed:
            if self._connect is None:
                from sarag.storage.postgres import connect

                self._conn = connect(self._url)
            else:
                self._conn = self._connect(self._url)
            try:
                self._conn.autocommit = True
                search = PgIndexSearch(self._conn, self.index_id)
                generation = self._verify(search)
                self._load(search)
            except Exception:
                # A transient failure must not leave a reusable, half-loaded reader.
                failed = self._conn
                self._conn, self._search = None, None
                failed.close()
                raise
            self._generation = generation
            self._search = search
        if self._search is None:
            raise AssertionError()
        return self._conn, self._search

    def _verify(self, search: PgIndexSearch) -> int:
        """C1: the identity checks of a newly opened index; returns the policy generation."""
        if search.state == "LEGACY":
            raise IndexBindingError("INDEX_PROVENANCE_MISSING")
        if search.state != "SEALED":
            raise IndexBindingError("INDEX_NOT_SEALED")
        if (
            search.chunking_hash != self.pipeline.chunking.config_hash
            or search.model_key != self.pipeline.embedding.model_key
        ):
            raise IndexBindingError("INDEX_BUILD_MISMATCH")
        if search.members_digest_now() != search.member_digest:
            raise IndexBindingError("INDEX_MEMBERS_CHANGED")
        # F1: the content sealed with the index (recorded by the seal, kept immutable by the
        # database). An index sealed before that check existed has no digest and is held.
        if search.content_digest is None:
            raise IndexBindingError("INDEX_INTEGRITY_UNPROVEN")
        if search.content_digest_now() != search.content_digest:
            raise IndexBindingError("INDEX_CONTENT_CHANGED")
        generation = self._check_policy(search)
        synthetic = search.binding.get("corpus_class") == "synthetic" and all_synthetic(
            search.member_document_digests()
        )
        identity = index_identity(search.binding_sha256 or "", search.member_digest or "")
        if not synthetic and self._approved_index != f"{self.index_id}@{identity}":
            raise IndexBindingError("INDEX_NOT_APPROVED_FOR_SERVING")
        self.index_ref = f"{self.index_id}@{identity}"
        self.synthetic = synthetic
        return generation

    def _check_policy(self, search: PgIndexSearch) -> int:
        generation, state, floor, revoked = search.policy()
        if state != "SEALED":
            raise IndexBindingError("INDEX_NOT_SEALED")
        if revoked or int(search.binding.get("approval_epoch", 0)) < floor:
            raise IndexBindingError("INDEX_APPROVAL_REVOKED")
        return generation

    def _load(self, search: PgIndexSearch) -> None:
        """Caches of one policy generation: titles (this index only), term statistics, BM25."""
        search.reset_cache()
        self._titles = search.titles()
        rows = search.member_document_texts()
        df: dict[str, int] = {}
        doc_words: dict[str, set[str]] = {}
        for _, doc, text in rows:
            for w in set(words(text)):
                df[w] = df.get(w, 0) + 1
            doc_words.setdefault(doc, set()).update(terms(text))
        self._df, self._n_chunks = df, len(rows)
        self._doc_terms = {d: frozenset(ws) for d, ws in doc_words.items()}
        self._chunk_doc = {cid: doc for cid, doc, _ in rows}

    def _current(self) -> PgIndexSearch:
        """Per request (lock held): the open index, its policy re-read, caches current."""
        _, search = self._open()
        try:
            generation = self._check_policy(search)
        except IndexBindingError:
            self._conn.close()
            self._conn, self._search = None, None
            raise
        if generation != self._generation:
            self._load(search)
            self._generation = generation
        return search

    def _authorize(
        self, chunk_ids: Sequence[str], documents: Sequence[str]
    ) -> tuple[set[str], set[str]]:
        """A dispatch or response decision point (C4/F2): evidence chunks and history documents
        in one statement under one policy read; the lock is held only for it."""
        with self._lock:
            _, search = self._open()
            return search.authorize(chunk_ids, documents)

    def _still_valid(self, chunk_ids: Sequence[str]) -> set[str]:
        return self._authorize(chunk_ids, [])[0]

    def warm(self) -> None:
        """Opens the connection and loads titles and term statistics ahead of the first question
        (Phase 9: moves ~1 s of first-request latency to instance start-up). A local query
        encoder (product: BGE-M3 on CPU) is loaded here as well, so the first question after a
        cold start does not wait for the model; a remote embedder is never called here."""
        with self._lock:
            self._open()
            warm_embedder(self._embedder)

    def meta(self) -> dict[str, Any]:
        return {
            "backend": "postgres",
            "index_id": self.index_id,
            "pipeline_id": self.pipeline.pipeline_id,
            "embedding_model": self.pipeline.embedding.model_id,
            "llm": {"model_id": "extractive-test-double", "backend": "TEST_DOUBLE"},
        }

    def _decide(
        self,
        query: str,
        scope: Mapping[str, str | None] | None,
        history: Sequence[Mapping[str, Any]],
    ) -> ScopeDecision:
        """Product evidence eligibility for one question, on the current index caches."""
        scope = scope or {}
        with self._lock:
            self._current()
            return resolve(
                query,
                programme_id=scope.get("programme_id"),
                cycle_id=scope.get("cycle_id"),
                inherited=inherited_programme(history, self.index_ref, self._sources),
                doc_terms=self._doc_terms,
                sources=self._sources,
            )

    def _retrieve(
        self, query: str
    ) -> tuple[Any, ContextPack, dict[str, str], dict[str, float], dict[str, Any]]:
        decision = _SCOPE.get()
        with self._lock:
            t0 = self._clock()
            search = self._current()
            dense: Any = search
            if decision is not None and decision.groups is not None:
                dense = _Scoped(search, decision.groups, self._chunk_doc)
            retriever = Retriever(
                self.pipeline, lexical=dense, dense=dense, embedder=self._embedder
            )
            outcome = retriever.retrieve(query)
            t1 = self._clock()
            # Membership and admission re-checked for every hit in one batch, now (not from the
            # BM25 cache), in rank order (OPT-01).
            pack = assemble_context_batch(outcome.hits, search.hydrate, self.pipeline.context)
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
        cited_ids = [e.chunk_id for e in cited]
        if cited_ids and not set(cited_ids) <= self._still_valid(cited_ids):
            diagnostics["revoked_before_response"] = True  # C4: response decision point
            return self._result(trace_id, None, [], "SOURCE_REVOKED", titles, diagnostics)
        return self._result(trace_id, answer, cited, "NO_EVIDENCE", titles, diagnostics)

    def answer(
        self,
        query: str,
        history: Sequence[Mapping[str, str]],
        generator: GroundedGenerator,
        budget_tokens: int,
        trace_id: uuid.UUID,
        scope: Mapping[str, str | None] | None = None,
        *,
        not_after: float | None = None,
    ) -> dict[str, Any]:
        """``/api/v1/answer``: retrieval -> context -> one LLMPort call -> checked citations, plus
        the usage the BFF settles its reservation with. No evidence: ABSTAIN, no model call.
        ``not_after`` (epoch seconds, the assertion's expiry): the caller stops waiting
        ``CALLER_MARGIN_S`` before it, so the model call is bounded by what is left, and not made
        at all when too little is left (``DEADLINE_TOO_SHORT``)."""
        decision = self._decide(query, scope, history)
        public_scope = decision.public()
        if decision.reason is not None:
            # Ineligible before retrieval (PFR-02): no evidence, no model call.
            with self._lock:
                titles = dict(self._titles)
            out = self._result(trace_id, None, [], decision.reason, titles, {"hits": 0})
            return {
                **out,
                "scope": public_scope,
                "usage": {"input_tokens": 0, "output_tokens": 0, "source": "none"},
                "provenance": self._provenance([]),
            }
        token = _SCOPE.set(decision)
        try:
            _, full, titles, _, diagnostics = self._retrieve(query)
        finally:
            _SCOPE.reset(token)
        # Only evidence that can be cited (it has a source locator) is shown to the model.
        candidates = [e for e in full.evidence if e.locators]
        diagnostics["generation"] = generator.spec
        # Dispatch decision point (C4/F2), right before the model call: the whole pack AND every
        # document the offered history depends on, in one statement (one policy read). There is
        # no earlier, separate history read whose result could be stale here.
        named = sorted(
            {
                d
                for h in history
                if h.get("role") == "assistant" and h.get("index") == self.index_ref
                for d in (h.get("sources") or ())
            }
        )
        valid, valid_docs = (
            self._authorize([e.chunk_id for e in candidates], named)
            if candidates
            else (set(), set())
        )
        kept = [e for e in candidates if e.chunk_id in valid]
        pack = ContextPack(kept, full.tokens, full.dropped)
        revoked = len(candidates) - len(pack.evidence)
        if revoked:
            diagnostics["revoked_before_dispatch"] = revoked
        if not pack.evidence:
            diagnostics["generation_ms"] = 0.0
            reason = "SOURCE_REVOKED" if revoked else "NO_EVIDENCE"
            out = self._result(trace_id, None, [], reason, titles, diagnostics)
            return {
                **out,
                "scope": public_scope,
                "usage": {"input_tokens": 0, "output_tokens": 0, "source": "none"},
                "provenance": self._provenance([]),
            }
        # F2: what the model receives, recorded on the server, independent of what it will cite:
        # the evidence documents plus the complete dependency sets of the history turns kept.
        pack_docs = {e.document_id for e in pack.evidence}
        turns, history_docs, left_out = self._fit_history(
            history, valid_docs, pack_docs, decision.history_scope
        )
        if left_out:
            diagnostics["history_left_out"] = left_out
        dispatched = [e.chunk_id for e in pack.evidence]
        provenance = self._provenance(sorted(pack_docs | history_docs))
        # D2-06: the model gets only the time the caller still waits (it stops waiting
        # CALLER_MARGIN_S before the assertion expires); too little left: no call at all.
        extra: dict[str, float] = {}
        if not_after is not None:
            extra["deadline_s"] = not_after - CALLER_MARGIN_S - time.time()
        t2 = self._clock()
        # GenerationError propagates
        g = generator.generate(query, turns, pack, budget_tokens, **extra)
        diagnostics["generation_ms"] = round((self._clock() - t2) * 1000, 1)
        diagnostics["prompt_sha256"] = g.prompt_sha256
        diagnostics["generation"] = {**generator.spec, **g.served_by}
        # Response decision point (F2): every dispatched item and every history dependency must
        # still be allowed, cited or not, or nothing of the answer leaves the API. The provider
        # already received it (not recallable); the usage is still reported for settlement.
        if not self._still_allowed(dispatched, history_docs):
            diagnostics["revoked_before_response"] = True
            out = self._result(trace_id, None, [], "SOURCE_REVOKED", titles, diagnostics)
            return {
                **out,
                "scope": public_scope,
                "usage": public_usage(g),
                "provenance": provenance,
            }
        out = self._result(
            trace_id, g.answer, g.cited, g.reason or "NO_EVIDENCE", titles, diagnostics
        )
        return {**out, "scope": public_scope, "usage": public_usage(g), "provenance": provenance}

    def _provenance(self, documents: list[str]) -> dict[str, Any]:
        return {"index_id": self.index_id, "index_ref": self.index_ref, "documents": documents}

    def _still_allowed(self, chunk_ids: Sequence[str], documents: set[str]) -> bool:
        """Response decision point: one statement; every chunk and every history document."""
        chunks, docs = self._authorize(chunk_ids, sorted(documents))
        return set(chunk_ids) <= chunks and documents <= docs

    def admitted_documents(self, index_ref: str, documents: Sequence[str]) -> list[str]:
        """F2: which stored-answer dependencies are still admitted (BFF history check), under the
        same decision as dispatch: index SEALED, approval not revoked, document admitted. They
        were recorded under ``index_ref``; another index or member set confirms none of them.
        The index identity and policy are re-checked first, like any request."""
        with self._lock:
            search = self._current()
            if index_ref != self.index_ref or not documents:
                return []
            return sorted(search.authorize([], list(documents))[1])

    def denied_now(
        self, allowlist_id: str, approval_epoch: int, documents: Sequence[str]
    ) -> tuple[bool, set[str]]:
        """What the policy in force denies about an answer of an earlier index
        (``sarag.app.history_indexes``); the served index is re-checked first, like any request."""
        with self._lock:
            return self._current().denials(allowlist_id, approval_epoch, documents)

    def _fit_history(
        self,
        history: Sequence[Mapping[str, Any]],
        valid_docs: set[str],
        pack_docs: set[str],
        eligible: frozenset[str] | None = None,
    ) -> tuple[list[dict[str, str]], set[str], int]:
        """The prompt history and the documents it adds to the answer's dependencies (F2).

        A user turn is the user's own text. An assistant turn is used only with its complete,
        server-recorded dependency set (``sources``, possibly empty), bound to this index
        (``index`` = ``index_ref``) and entirely admitted at the dispatch decision
        (``valid_docs``); or, for a direct-provider answer, ``sources = []`` without ``index``.
        Otherwise (guest history, no provenance, another index, a revoked
        source) it is left out together with the question it answered. Walking from the newest
        turn, the first assistant turn whose dependencies would take the answer past
        ``max_dependencies`` ends the history: it and everything older are left out whole; a
        dependency set is never cut. Returns (turns, history dependencies, turns left out)."""
        keep = [True] * len(history)
        deps: set[str] = set()
        ended = False
        for i in range(len(history) - 1, -1, -1):
            h = history[i]
            if ended:
                keep[i] = False
                continue
            if h.get("role") != "assistant":
                continue
            sources = h.get("sources")
            index = h.get("index")
            # F2-C: an answer of a direct provider (classified by the BFF) is ``[]`` without an
            # index; a RAG answer always carries its index, also with an empty dependency set,
            # and is used only under this index.
            usable = sources is not None and (
                (index is None and not sources)
                or (index == self.index_ref and set(sources) <= valid_docs)
            )
            # Product scope (PFR-01 F): an earlier answer about documents outside this question's
            # eligible set (another programme) is not carried into the prompt.
            if usable and eligible is not None and sources and not set(sources) & eligible:
                usable = False
            if usable and len(pack_docs | deps | set(sources or ())) > self.max_dependencies:
                ended, usable = True, False
            if not usable:
                keep[i] = False
                if i > 0 and history[i - 1].get("role") == "user":
                    keep[i - 1] = False
                continue
            deps |= set(sources or ())
        turns = [
            {"role": str(h["role"]), "content": str(h["content"])}
            for h, k in zip(history, keep, strict=True)
            if k
        ]
        return turns, deps, keep.count(False)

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
        # D2 UAT-2: markers only where the cited text states the sentence's facts verbatim, and an
        # excerpt cut from the cited text where it supports the answer (not its first 300 chars).
        answer, bound = bind_markers(
            answer or "",
            [(e.label, e.text) for e in cited],
            {e.label: self._doc_terms.get(e.document_id, frozenset()) for e in cited},
        )
        if bound:
            diagnostics["citations_bound_by_server"] = sum(bound.values())
        citations = []
        for e in cited:
            locator = e.locators[0]
            citations.append(
                {
                    "label": e.label,
                    "excerpt": best_excerpt(e.text, answer),
                    "support": {
                        "facts": supported_facts(e.text, answer),
                        "bound_by_server": e.label in bound,
                    },
                    "source_label": titles.get(e.document_id, e.document_id),
                    # PFR-03: public source facts; the official link only where verified.
                    "source": (
                        self._sources.public_source(e.document_id) if self._sources else None
                    ),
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


class _Scoped:
    """The served index seen through one product scope decision: dense search per group of
    eligible documents, interleaved by rank; lexical hits filtered to the eligible documents."""

    def __init__(
        self, search: PgIndexSearch, groups: Sequence[frozenset[str]], chunk_doc: Mapping[str, str]
    ) -> None:
        self._search, self._groups, self._chunk_doc = search, list(groups), chunk_doc
        self._eligible = frozenset().union(*groups)

    def search_dense(self, vector: Sequence[float], k: int) -> list[tuple[str, float]]:
        lists = [self._search.search_dense(vector, k, documents=sorted(g)) for g in self._groups]
        return interleave(lists, k)

    def search_lexical(self, query: str, k: int) -> list[tuple[str, float]]:
        hits = self._search.search_lexical(query, max(k, len(self._chunk_doc)))
        return [h for h in hits if self._chunk_doc.get(h[0]) in self._eligible][:k]
