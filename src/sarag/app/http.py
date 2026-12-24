"""STAGING HTTP API (ADR-002 AD2-04): FastAPI over the M3 baseline, synthetic data only.

* ``GET /healthz`` and ``GET /readyz`` are public and reveal nothing internal.
* ``POST /api/v1/answer`` (Phase 8, postgres backend with ``SARAG_GENERATION_PROVIDER``) is the
  unified chat path: retrieval -> context -> one LLMPort call -> checked citations. It needs the
  dispatch claims of a BFF budget reservation, so generation never runs outside V12-SEC-02. The
  body must match the signed digest and the reservation is consumed once in the shared replay
  store (``SARAG_REPLAY_DATABASE_URL``, C2) before retrieval; without that store there is no
  generation endpoint.
* ``GET /api/v1/meta`` and ``POST /api/v1/ask`` need a BFF assertion (``auth.py``); the
  principal is the verified assertion subject, never a request field. They exist only
  when ``SARAG_DEMO_ENABLED=true``; otherwise the service is health-only (STAGING-02).
* The demo always runs the TEST DOUBLE embedder and LLM over the synthetic fixtures and
  says so in every answer (``labels``). No upload, scope, build or model selection exists.
* Request bodies are capped, each principal is rate limited, repeated authentication
  failures from one client are throttled, errors are redacted envelopes, responses carry
  restrictive security headers, there is no CORS (only the BFF calls the API) and no
  OpenAPI/docs endpoint.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Annotated, Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from starlette.concurrency import run_in_threadpool

from sarag.app.auth import AssertionVerifier, AuthenticationError, Dispatch, NotInvitedError
from sarag.app.bootstrap import SandboxRAG, build_container, build_sandbox_rag
from sarag.app.errors import IncidentLog
from sarag.app.generation import GenerationError, GroundedGenerator, configured_generator
from sarag.app.history_contract import (
    DOCUMENT_ID,
    HISTORY_MESSAGE_CHARS,
    HISTORY_MESSAGES,
    INDEX_REF,
    MAX_DEPENDENCIES,
    PROVENANCE_BATCH,
    REQUEST_BODY_BYTES,
)
from sarag.app.history_indexes import HistoryIndexes, configured_history
from sarag.app.pg_rag import PgRag
from sarag.app.product_scope import ProductSources
from sarag.app.replay import PgReplayStore, ReplayStore, ReplayUnavailable
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.answer.llm import ExtractiveTestLLM
from sarag.domain.answer.models import AskRequest, AuthContext, GroundedAnswer
from sarag.domain.retrieval.dense import HashingTestEmbedder

LABELS = ("STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK")
# /api/v1/answer with a real provider: the answer is model-generated over the synthetic index.
LIVE_LABELS = ("STAGING", "SYNTHETIC_ONLY", "LIVE_LLM", "NON_BENCHMARK")
GENERATION_STATUS = {
    "BUDGET_TOO_SMALL": 422,
    "UPSTREAM_TIMEOUT": 504,
    "DEADLINE_TOO_SHORT": 504,  # D2-06: too little time left, no model call
    "UPSTREAM_QUOTA_EXHAUSTED": 429,
    "MODEL_PROVIDER_ERROR": 503,
    "OUTPUT_SCHEMA_INVALID": 502,
}
log = logging.getLogger("sarag.http")

# Public HTTP status per error code; anything unlisted is a 500 INTERNAL_ERROR.
STATUS: dict[ErrorCode, int] = {
    ErrorCode.INPUT_INVALID: 422,
    ErrorCode.AUTH_DENIED: 403,
    ErrorCode.SCOPE_DISALLOWED: 403,
    ErrorCode.BUILD_NOT_AVAILABLE: 503,
    ErrorCode.INDEX_STALE: 409,
    ErrorCode.RETRIEVER_UNAVAILABLE: 503,
    ErrorCode.VECTOR_VERSION_MISMATCH: 503,
    ErrorCode.UPSTREAM_TIMEOUT: 504,
    ErrorCode.MODEL_PROVIDER_ERROR: 503,
    ErrorCode.OUTPUT_SCHEMA_INVALID: 502,
}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "()",
}


class ApiSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    env: str = "local"
    demo_enabled: bool = False
    assertion_key: SecretStr | None = None
    testers: tuple[str, ...] = ()
    rate_per_minute: int = Field(12, ge=1, le=600)
    auth_failures_per_minute: int = Field(30, ge=1, le=600)
    max_body_bytes: int = Field(4096, ge=256, le=65536)
    git_commit: str | None = None
    # Phase 7C: "postgres" answers from an ELT-built index (synthetic dev profile only).
    rag_backend: str = Field("fixtures", pattern=r"^(fixtures|postgres)$")
    rag_database_url: SecretStr | None = None
    rag_index_id: str | None = None
    rag_pipeline: str = "smoke-hashing"
    # C2: the shared, durable consumption of dispatched reservations (a minimal role's URL).
    replay_database_url: SecretStr | None = None

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> ApiSettings:
        env = os.environ if environ is None else environ
        testers = tuple(t for t in env.get("SARAG_TESTERS", "").split(",") if t.strip())
        values: dict[str, Any] = {
            "env": env.get("SARAG_ENV", "local"),
            "demo_enabled": env.get("SARAG_DEMO_ENABLED", "false").lower() == "true",
            "testers": testers,
            "git_commit": env.get("RENDER_GIT_COMMIT") or env.get("SARAG_GIT_COMMIT"),
        }
        # Empty optional variables keep the model defaults.
        for name, field in (
            ("SARAG_RAG_BACKEND", "rag_backend"),
            ("SARAG_RAG_DATABASE_URL", "rag_database_url"),
            ("SARAG_RAG_INDEX_ID", "rag_index_id"),
            ("SARAG_RAG_PIPELINE", "rag_pipeline"),
            ("SARAG_REPLAY_DATABASE_URL", "replay_database_url"),
            ("SARAG_API_ASSERTION_KEY", "assertion_key"),
        ):
            if value := env.get(name):
                values[field] = value
        if rate := env.get("SARAG_RATE_PER_MINUTE"):
            values["rate_per_minute"] = int(rate)
        return cls.model_validate(values)


class _Window:
    """Sliding one-minute counters (in memory; one Render instance)."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, now: float) -> bool:
        hits = self._hits[key]
        while hits and hits[0] <= now - 60:
            hits.popleft()
        if len(hits) >= self._limit:
            return False
        hits.append(now)
        return True


def _error(status: int, code: ErrorCode | str, trace_id: uuid.UUID, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": str(code), "message": message, "trace_id": str(trace_id)}},
    )


def create_app(
    api: ApiSettings | None = None,
    *,
    rag: SandboxRAG | None = None,
    pg: PgRag | None = None,
    generator: GroundedGenerator | None = None,
    replay: ReplayStore | None = None,
    clock: Callable[[], float] = time.time,
    readiness: Readiness | None = None,
    history: HistoryIndexes | None = None,
) -> FastAPI:
    api = api or ApiSettings.from_env()
    if generator is None and api.demo_enabled and api.rag_backend == "postgres":
        generator = configured_generator()
    app = FastAPI(title="sarag-api", docs_url=None, redoc_url=None, openapi_url=None)
    incidents = IncidentLog()
    verifier: AssertionVerifier | None = None
    if api.demo_enabled:
        if api.assertion_key is None or not api.testers:
            raise RuntimeError("the demo needs SARAG_API_ASSERTION_KEY and SARAG_TESTERS")
        verifier = AssertionVerifier(
            api.assertion_key.get_secret_value().encode("utf-8"), api.testers, clock=clock
        )
        if api.rag_backend == "postgres" and pg is None:
            if api.rag_database_url is None or not api.rag_index_id:
                raise RuntimeError(
                    "the postgres backend needs SARAG_RAG_DATABASE_URL and SARAG_RAG_INDEX_ID"
                )
            from sarag.jobs.cli import load_pipeline

            # PFR-01/03: product source metadata of the served index (programme/cycle scope,
            # verified source links). Configured but unreadable or for another index: no start.
            sources_path = os.environ.get("SARAG_PRODUCT_SOURCES")
            product_sources = (
                ProductSources.load(sources_path, api.rag_index_id) if sources_path else None
            )
            pg = PgRag(
                api.rag_database_url.get_secret_value(),
                api.rag_index_id,
                load_pipeline(api.rag_pipeline),
                publication_approved_index=os.environ.get("SARAG_RAG_PUBLICATION_APPROVED_INDEX"),
                sources=product_sources,
            )
            # F2 across a cutover: earlier indexes, only to confirm the answers stored under them.
            history = configured_history(
                os.environ,
                pg,
                api.rag_database_url.get_secret_value(),
                os.environ.get("SARAG_RAG_PUBLICATION_APPROVED_INDEX"),
            )
            if os.environ.get("SARAG_RAG_PRELOAD", "1") == "1":
                readiness = _preload(pg, history=history)
        if rag is None and pg is None:
            principals = [t.strip().lower() for t in api.testers]
            rag = build_sandbox_rag(
                build_container(), HashingTestEmbedder(), ExtractiveTestLLM(), principals
            )
    per_principal = _Window(api.rate_per_minute)
    auth_failures = _Window(api.auth_failures_per_minute)

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        trace_id = uuid.uuid4()
        request.state.trace_id = trace_id
        started = time.perf_counter()
        length = request.headers.get("content-length")
        cap = REQUEST_BODY_BYTES if request.url.path in CONTRACT_PATHS else api.max_body_bytes
        if length is not None and (not length.isdigit() or int(length) > cap):
            response: Response = _error(413, "PAYLOAD_TOO_LARGE", trace_id, "request too large")
        else:
            response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        response.headers["X-Trace-Id"] = str(trace_id)
        log.info(  # no query text, identity or token in logs
            "trace=%s path=%s status=%s ms=%.1f",
            trace_id,
            request.url.path,
            response.status_code,
            (time.perf_counter() - started) * 1000,
        )
        return response

    # Cloud Run reserves some URL paths ending in "z" at its front end, so /health and /ready
    # are the probe/smoke paths there; /healthz and /readyz stay for Render and local runs.
    @app.get("/healthz")
    @app.get("/health")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    # D1: with a start-up preload, ready only once the index is open and the query encoder is
    # loaded (the Cloud Run startup probe: no traffic, and full CPU, until then); never ready
    # after the preload failed, so the instance is replaced instead of serving cold.
    @app.get("/readyz", response_model=None)
    @app.get("/ready", response_model=None)
    def readyz() -> dict[str, Any] | JSONResponse:
        if readiness is not None and readiness.state != "ready":
            return JSONResponse(
                status_code=503, content={"ready": False, "state": readiness.state, "env": api.env}
            )
        return {"ready": True, "demo_enabled": rag is not None or pg is not None, "env": api.env}

    if verifier is None or (rag is None and pg is None):
        return app  # health-only service

    demo, check, store = rag, verifier, pg

    def authenticate_dispatch(
        request: Request,
    ) -> tuple[AuthContext, Dispatch | None] | JSONResponse:
        trace_id: uuid.UUID = request.state.trace_id
        client = request.client.host if request.client else "unknown"
        try:
            auth, dispatch = check.verify_claims(request.headers.get("authorization"))
        except AuthenticationError:
            if not auth_failures.allow(client, clock()):
                return _error(429, "RATE_LIMITED", trace_id, "too many requests")
            return _error(401, "UNAUTHENTICATED", trace_id, "authentication required")
        except NotInvitedError:
            return _error(403, ErrorCode.AUTH_DENIED, trace_id, "not an invited tester")
        if not per_principal.allow(auth.principal_id, clock()):
            return _error(429, "RATE_LIMITED", trace_id, "too many requests")
        return auth, dispatch

    def authenticate(request: Request) -> AuthContext | JSONResponse:
        result = authenticate_dispatch(request)
        return result if isinstance(result, JSONResponse) else result[0]

    async def json_body(request: Request, limit: int | None = None) -> bytes | JSONResponse:
        trace_id: uuid.UUID = request.state.trace_id
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return _error(415, "UNSUPPORTED_MEDIA_TYPE", trace_id, "JSON required")
        # SEC9C-12: read at most max_body_bytes + 1, also without a Content-Length (chunked).
        body = bytearray()
        async for part in request.stream():
            body += part
            if len(body) > (limit or api.max_body_bytes):
                return _error(413, "PAYLOAD_TOO_LARGE", trace_id, "request too large")
        return bytes(body)

    @app.get("/api/v1/meta")
    def meta(request: Request) -> Any:
        auth = authenticate(request)
        if isinstance(auth, JSONResponse):
            return auth
        if store is not None:
            return {
                "labels": list(LABELS),
                "build_id": store.build_id,
                **store.meta(),
                "git_commit": api.git_commit,
            }
        if demo is None:
            raise AssertionError()
        llm = demo.service.llm_spec
        retriever = demo.retrieval.retriever.config
        return {
            "labels": list(LABELS),
            "build_id": demo.build_id,
            "retrieval_profile": retriever.profile_id,
            "embedding_model": retriever.model.model_id,
            "llm": {"model_id": llm.model_id, "backend": llm.backend},
            "fixtures": sorted(demo.fixture_names.values()),
            "git_commit": api.git_commit,
        }

    @app.post("/api/v1/ask")
    async def ask(request: Request) -> Any:
        trace_id: uuid.UUID = request.state.trace_id
        auth = authenticate(request)
        if isinstance(auth, JSONResponse):
            return auth
        body = await json_body(request)
        if isinstance(body, JSONResponse):
            return body
        try:
            ask_request = AskRequest.model_validate(json.loads(body))
        except ValueError:
            return _error(422, ErrorCode.INPUT_INVALID, trace_id, "invalid question")
        if store is not None:
            try:
                result = await run_in_threadpool(store.ask, ask_request.query, trace_id)
            except Exception as exc:  # database faults etc.: private incident, redacted answer
                incidents.record(trace_id, exc)
                return _error(
                    503, ErrorCode.RETRIEVER_UNAVAILABLE, trace_id, "retrieval unavailable"
                )
            return {"labels": list(LABELS), **result}
        if demo is None:
            raise AssertionError()
        try:
            answer = await run_in_threadpool(demo.service.ask, ask_request, auth)
        except ContractError as exc:
            status = STATUS.get(exc.code)
            if status is None:
                incidents.record(trace_id, exc)
                return _error(500, ErrorCode.INTERNAL_ERROR, trace_id, "internal error")
            return _error(status, exc.code, trace_id, exc.message)
        except Exception as exc:  # integrity faults etc.: private incident, redacted answer
            incidents.record(trace_id, exc)
            return _error(500, ErrorCode.INTERNAL_ERROR, trace_id, "internal error")
        return _public(answer, demo)

    if store is not None:
        provenance_store = store

        @app.post("/api/v1/provenance")
        async def provenance(request: Request) -> Any:
            """F2: which documents a stored answer depended on are still admitted in this index,
            so the BFF can withhold a stored answer whose sources were revoked. Document IDs in,
            the admitted subset out; no text."""
            trace_id: uuid.UUID = request.state.trace_id
            auth = authenticate(request)
            if isinstance(auth, JSONResponse):
                return auth
            body = await json_body(request, REQUEST_BODY_BYTES)
            if isinstance(body, JSONResponse):
                return body
            try:
                req = ProvenanceRequest.model_validate(json.loads(body))
            except ValueError:
                return _error(422, ErrorCode.INPUT_INVALID, trace_id, "invalid request")
            earlier = history is not None and req.index in history
            source = history if history is not None and earlier else provenance_store
            try:
                admitted = await run_in_threadpool(
                    source.admitted_documents, req.index, list(req.documents)
                )
            except Exception as exc:  # identity, policy or database: fail closed, redacted
                incidents.record(trace_id, exc)
                return _error(503, ErrorCode.RETRIEVER_UNAVAILABLE, trace_id, "unavailable")
            # The BFF accepts the answer only for the index reference it stored (F2 binding).
            index_ref = req.index if earlier else provenance_store.index_ref
            return {"index_ref": index_ref, "admitted": admitted}

    if store is None or generator is None:
        return app  # no generation endpoint
    if replay is None:
        if api.replay_database_url is None:
            # C2: a reservation consumed only in this process could be replayed on another
            # instance or after a restart. No shared store, no generation.
            raise RuntimeError("the generation endpoint needs SARAG_REPLAY_DATABASE_URL")
        replay = PgReplayStore(api.replay_database_url.get_secret_value())
    pgrag, gen, consumed = store, generator, replay

    @app.post("/api/v1/answer")
    async def answer(request: Request) -> Any:
        """The unified chat path. Only inside a BFF dispatch: the assertion must carry the budget
        reservation (``rid``, ``tok``) the BFF moved to DISPATCHED, so no model call happens
        outside V12-SEC-02. The BFF settles that reservation from ``usage``; nothing is counted
        here a second time."""
        trace_id: uuid.UUID = request.state.trace_id
        authed = authenticate_dispatch(request)
        if isinstance(authed, JSONResponse):
            return authed
        auth, dispatch = authed
        if dispatch is None:
            return _error(
                403, "DISPATCH_REQUIRED", trace_id, "generation needs a dispatched reservation"
            )
        # F-02: the BFF authorises one generation mode (the one its privacy text describes). A
        # different or missing mode is refused here, before retrieval and before any model call.
        chosen = gen.for_mode(dispatch.generation)
        if chosen is None:
            log.warning(
                "trace=%s generation mode mismatch: authorised=%s configured=%s",
                trace_id,
                dispatch.generation,
                gen.mode,
            )
            return _error(
                409, "GENERATION_MODE_MISMATCH", trace_id, "generation mode not authorised"
            )
        body = await json_body(request, REQUEST_BODY_BYTES)
        if isinstance(body, JSONResponse):
            return body
        # C2: the signed digest binds the assertion to exactly this question and history.
        if hashlib.sha256(body).hexdigest() != dispatch.body_sha256:
            return _error(
                409, "DISPATCH_PAYLOAD_MISMATCH", trace_id, "request does not match the dispatch"
            )
        try:
            req = AnswerRequest.model_validate(json.loads(body))
        except ValueError:
            return _error(422, ErrorCode.INPUT_INVALID, trace_id, "invalid question")
        # C2: consume the reservation once, for all instances, before retrieval and generation.
        try:
            first = await run_in_threadpool(
                lambda: consumed.consume(
                    jti=dispatch.jti,
                    rid=dispatch.reservation_id,
                    principal=auth.principal_id,
                    body_sha256=dispatch.body_sha256,
                    generation=dispatch.generation,
                    expires_at=dispatch.expires_at,
                )
            )
        except ReplayUnavailable:
            return _error(503, "REPLAY_STORE_UNAVAILABLE", trace_id, "generation unavailable")
        if not first:
            log.warning("trace=%s dispatch replayed", trace_id)
            return _error(409, "DISPATCH_REPLAYED", trace_id, "dispatch already used")
        history = [h.model_dump(exclude_none=True) for h in req.history]
        scope = req.scope.model_dump() if req.scope is not None else None
        log.info(
            "trace=%s dispatch=%s tokens=%s", trace_id, dispatch.reservation_id, dispatch.tokens
        )
        try:
            # The model call is bounded by the time the BFF still waits (its provider deadline is
            # shorter than the assertion lifetime); none when too little is left (D2-06).
            result = await run_in_threadpool(
                lambda: pgrag.answer(
                    req.query,
                    history,
                    chosen,
                    dispatch.tokens,
                    trace_id,
                    scope,
                    not_after=float(dispatch.expires_at),
                )
            )
        except GenerationError as exc:
            status = GENERATION_STATUS.get(exc.code, 502)
            return _error(status, exc.code, trace_id, "generation failed")
        except Exception as exc:  # database faults etc.: private incident, redacted answer
            incidents.record(trace_id, exc)
            return _error(503, ErrorCode.RETRIEVER_UNAVAILABLE, trace_id, "retrieval unavailable")
        # D2-07: the stage timings of one answer (numbers and codes only, no text), so retrieval
        # and model time can be told apart in the logs (cold-start measurements).
        diag = result.get("diagnostics") or {}
        log.info(
            "trace=%s timings retrieval_ms=%s context_ms=%s generation_ms=%s action=%s reason=%s"
            " model=%s fallback=%s",
            trace_id,
            diag.get("retrieval_ms"),
            diag.get("context_ms"),
            diag.get("generation_ms"),
            result.get("action"),
            result.get("reason_code"),
            (diag.get("generation") or {}).get("model_id"),
            (diag.get("generation") or {}).get("fallback_reason"),
        )
        labels = list(LABELS) if chosen.llm.spec.backend == "TEST_DOUBLE" else list(LIVE_LABELS)
        if getattr(pgrag, "synthetic", True) is False:  # a published (owner-approved) index
            labels.remove("SYNTHETIC_ONLY")
        return {"labels": labels, **result}

    return app


DocumentId = Annotated[str, StringConstraints(pattern=DOCUMENT_ID)]
IndexRef = Annotated[str, StringConstraints(pattern=INDEX_REF)]
# The paths whose bodies follow the history contract (sarag.app.history_contract).
CONTRACT_PATHS = frozenset({"/api/v1/answer", "/api/v1/provenance"})


class HistoryTurn(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    role: str = Field(pattern=r"^(user|assistant)$")
    content: str = Field(min_length=1, max_length=HISTORY_MESSAGE_CHARS)
    # F2: the complete dependency set the server recorded with an earlier assistant answer (an
    # account's stored thread) and the index it was recorded under, also for an empty set. A RAG
    # turn is left out of the prompt unless it is bound to this index and all of it is admitted;
    # [] without an index is a direct-provider answer (classified by the BFF).
    sources: tuple[DocumentId, ...] | None = Field(default=None, max_length=MAX_DEPENDENCIES)
    index: IndexRef | None = None


class ProvenanceRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    index: IndexRef
    documents: tuple[DocumentId, ...] = Field(max_length=PROVENANCE_BATCH)


ScopeId = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{1,31}$")]


class AnswerScope(BaseModel):
    """PFR-01: the programme (and cycle) the learner chose, validated by the BFF against the
    approved publication. The API limits evidence to that programme's documents."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    programme_id: ScopeId
    cycle_id: ScopeId | None = None


class AnswerRequest(BaseModel):
    """The BFF's chat call: the question and the newest history turns that fit the contract."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str = Field(min_length=1, max_length=1000)
    history: tuple[HistoryTurn, ...] = Field(default=(), max_length=HISTORY_MESSAGES)
    scope: AnswerScope | None = None


PREFETCH_WORKERS = 16
PREFETCH_SEGMENT = 64 << 20


def _prefetch(roots: Sequence[str], workers: int = PREFETCH_WORKERS) -> threading.Event:
    """Reads every file under ``roots`` once, in parallel daemon threads, in the given order (the
    libraries first, then the model weights in 64 MiB segments). Cloud Run reads image files on
    first access; the imports and the model load did that one file at a time, which made a cold
    start I/O-bound. Only timing changes: unreadable files are skipped, nothing is kept, and the
    preload does not wait for it. Returns an event set when every segment was read."""
    tasks: queue.SimpleQueue[tuple[str, int] | None] = queue.SimpleQueue()
    count = 0
    for root in roots:
        paths = (
            [root]
            if os.path.isfile(root)
            else sorted(os.path.join(d, f) for d, _, files in os.walk(root) for f in files)
        )
        for path in paths:
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            for offset in range(0, max(size, 1), PREFETCH_SEGMENT):
                tasks.put((path, offset))
                count += 1
    done = threading.Event()
    left = [count]
    lock = threading.Lock()

    def worker() -> None:
        while (task := tasks.get()) is not None:
            path, offset = task
            try:
                with open(path, "rb") as fh:
                    fh.seek(offset)
                    end = offset + PREFETCH_SEGMENT
                    while fh.tell() < end and fh.read(min(1 << 20, end - fh.tell())):
                        pass
            except OSError:
                pass
            with lock:
                left[0] -= 1
                if left[0] == 0:
                    done.set()

    if count == 0:
        done.set()
        return done
    for _ in range(workers):
        tasks.put(None)
        threading.Thread(target=worker, name="rag-prefetch", daemon=True).start()
    return done


class Readiness:
    """Start-up state of the served index and query encoder: loading, ready or failed."""

    def __init__(self) -> None:
        self.state = "loading"
        self.attempts = 0
        self.seconds: float | None = None


PRELOAD_ATTEMPTS = 4
PRELOAD_RETRY_S = 2.0  # doubled after each failed attempt: 2 + 4 + 8 s


def _preload(
    pg: PgRag,
    *,
    history: HistoryIndexes | None = None,
    attempts: int = PRELOAD_ATTEMPTS,
    retry_s: float = PRELOAD_RETRY_S,
    sleep: Callable[[float], None] = time.sleep,
) -> Readiness:
    """Loads the index and the query encoder once, in the background, while the server already
    answers /health; /ready reports the result. A transient failure (database not reachable yet)
    is retried; after the last attempt the state stays ``failed`` (no false readiness)."""
    readiness = Readiness()

    def run() -> None:
        started = time.perf_counter()
        _prefetch([p for p in os.environ.get("SARAG_PRELOAD_PREFETCH", "").split(os.pathsep) if p])
        for attempt in range(1, attempts + 1):
            readiness.attempts = attempt
            try:
                pg.warm()
            except Exception as exc:  # no message: it may name the database or the index
                log.warning("rag preload attempt %d failed: %s", attempt, type(exc).__name__)
                if attempt < attempts:
                    sleep(retry_s * 2 ** (attempt - 1))
                continue
            # Before "ready" (full CPU); a failure only leaves those stored answers withheld.
            for ref in history.warm() if history is not None else []:
                log.warning("history index not available: %s", ref.split("@")[0])
            readiness.seconds = round(time.perf_counter() - started, 1)
            readiness.state = "ready"
            log.info("rag preload ready in %.1f s (attempt %d)", readiness.seconds, attempt)
            return
        readiness.state = "failed"
        log.error("rag preload failed after %d attempts; the instance stays not ready", attempts)

    threading.Thread(target=run, name="rag-preload", daemon=True).start()
    return readiness


def _public(answer: GroundedAnswer, rag: SandboxRAG) -> dict[str, Any]:
    data = answer.model_dump(mode="json")
    for citation in data["citations"]:
        citation["source_label"] = rag.fixture_names.get(
            citation["anchor"]["source_variant_id"], "synthetic fixture"
        )
    return {"labels": list(LABELS), **data}


def main() -> None:  # pragma: no cover - process entry point for Render / local runs
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(create_app(), host="0.0.0.0", port=port, proxy_headers=True)
