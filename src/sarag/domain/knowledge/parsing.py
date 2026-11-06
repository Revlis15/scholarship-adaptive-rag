"""PC05 ParserService (V3.2 r3.1): deterministic extraction identity, NFC, idempotency by
``request_digest``, bounded transient retry per execution batch and supervised requeue.

Order of checks for ``parse``: unknown config -> CONFIG_MISMATCH; malformed/unknown input
-> INPUT_INVALID; existing logical extraction (replay / IDEMPOTENCY_CONFLICT /
EXTRACTION_NOT_READY / PARSE_FAILED); raw SHA vs SC02 and stored bytes -> HASH_MISMATCH;
MIME/magic -> PARSER_UNSUPPORTED. Pre-run rejections create no extraction (0 attempts).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import TypeAdapter, ValidationError

from sarag.contracts.errors import ContractError, ErrorCode, ImmutablePayloadConflict
from sarag.contracts.ids import content_id, new_uuid4, sha256_hex
from sarag.domain.knowledge.footnotes import (
    NoteIndex,
    NoteLinkStatus,
    cell_markers,
    index_blocks,
    table_site,
)
from sarag.domain.knowledge.models import (
    NOT_READY_STATES,
    AttemptState,
    BatchState,
    BlockKind,
    CanonicalBlock,
    CanonicalDocument,
    ErrorClass,
    ExtractionState,
    ParserAttempt,
    ParseRequest,
    ParserRun,
    RequeueRef,
)
from sarag.domain.knowledge.normalization import clean_content_hash, normalize_draft
from sarag.domain.knowledge.ports import (
    BlockDraft,
    ExtractionRepository,
    ParserAdapter,
    RequeueAuthorizationPort,
    TransientExtractionError,
)
from sarag.domain.source.ports import ArtifactStorePort, SourceRegistryPort


def _same(a: Any, b: Any) -> bool:
    return bool(a.model_dump(mode="json") == b.model_dump(mode="json"))


class InMemoryExtractionRepository:
    def __init__(self) -> None:
        self._runs: dict[str, ParserRun] = {}
        self._docs: dict[str, CanonicalDocument] = {}
        self._attempts: dict[str, list[ParserAttempt]] = {}

    def find(self, parser_run_id: str) -> ParserRun | None:
        return self._runs.get(parser_run_id)

    def get(self, parser_run_id: str) -> ParserRun:
        run = self._runs.get(str(parser_run_id))
        if run is None:
            raise ContractError(
                ErrorCode.INPUT_INVALID, "unknown parser_run_id", {"parser_run_id": parser_run_id}
            )
        return run

    def create(self, run: ParserRun) -> None:
        if run.parser_run_id in self._runs:
            raise ImmutablePayloadConflict("parser_run", run.parser_run_id)
        self._runs[run.parser_run_id] = run

    def update_state(self, run: ParserRun) -> None:
        old = self._runs[run.parser_run_id]
        identity = {"extraction_state", "clean_sha256", "warnings"}
        if old.model_dump(exclude=identity) != run.model_dump(exclude=identity):
            raise ImmutablePayloadConflict("parser_run", run.parser_run_id)
        if old.clean_sha256 is not None and old.clean_sha256 != run.clean_sha256:
            raise ImmutablePayloadConflict("parser_run", run.parser_run_id)
        self._runs[run.parser_run_id] = run

    def put_document(self, document: CanonicalDocument) -> None:
        existing = self._docs.get(document.parser_run_id)
        if existing is not None:
            if not _same(existing, document):
                raise ImmutablePayloadConflict("canonical_document", document.parser_run_id)
            return
        self._docs[document.parser_run_id] = document

    def document(self, parser_run_id: str) -> CanonicalDocument | None:
        return self._docs.get(str(parser_run_id))

    def append_attempt(self, attempt: ParserAttempt) -> None:
        self._attempts.setdefault(attempt.parser_run_id, []).append(attempt)

    def attempts(self, parser_run_id: str) -> list[ParserAttempt]:
        return list(self._attempts.get(parser_run_id, []))

    def all(self) -> list[ParserRun]:
        return list(self._runs.values())


class AllowListRequeueAuthorization:
    """Server-side operator allowlist (configuration, never caller-declared)."""

    def __init__(self, operator_ids: Iterable[str] = ()) -> None:
        self._operators = frozenset(operator_ids)

    def may_requeue(self, operator_id: str) -> bool:
        return operator_id in self._operators


@dataclass(frozen=True)
class RetryPolicy:
    """Runtime policy (not part of parser_config_hash): bounded exponential backoff."""

    max_attempts: int = 3
    base_delay_s: float = 0.5
    max_delay_s: float = 4.0

    def delay(self, failed_attempt_no: int) -> float:
        return float(min(self.max_delay_s, self.base_delay_s * 2 ** (failed_attempt_no - 1)))


def link_notes(drafts: list[BlockDraft]) -> list[BlockDraft]:
    """Attach the locators of note blocks whose marker appears in a table's cells."""
    notes: NoteIndex[BlockDraft] = index_blocks(enumerate(drafts), lambda _, draft: draft)
    linked: list[BlockDraft] = []
    for index, draft in enumerate(drafts):
        table = draft.table_context
        if draft.kind is BlockKind.TABLE and table is not None:
            markers = sorted({m for c in table.cells for m in cell_markers(c.text or "")})
            site = table_site(index, draft.locator, draft.text, draft.section_path)
            refs = [
                link.note.locator
                for m in markers
                if (link := notes.resolve(m, site)).status is NoteLinkStatus.RESOLVED
                and link.note is not None
            ]
            draft = draft.model_copy(
                update={"table_context": table.model_copy(update={"footnote_refs": refs})}
            )
        linked.append(draft)
    return linked


def parser_run_identity(source_variant_id: UUID, raw_sha256: str, adapter: ParserAdapter) -> str:
    """V32-02: SHA-256 of the canonical lineage; normalization lives in the config hash."""
    return content_id(
        "parser_run",
        {
            "source_variant_id": str(source_variant_id),
            "raw_sha256": raw_sha256,
            "parser_id": adapter.parser_id,
            "parser_version": adapter.parser_version,
            "parser_config_hash": adapter.config_hash,
        },
    )


def request_digest(request: ParseRequest) -> str:
    """V32-06: semantic request fields only (no trace, attempt or time)."""
    return content_id("parse_request", request.model_dump(mode="json"))


def block_identity(parser_run_id: str, ordinal: int, draft: BlockDraft) -> str:
    """V32-04 field list: run, ordinal, kind, NFC text, locator, table context/geometry."""
    payload = draft.model_dump(
        mode="json", include={"kind", "text", "locator", "table_context", "table_geometry"}
    )
    return content_id(
        "canonical_block", {"parser_run_id": parser_run_id, "ordinal": ordinal, **payload}
    )


def _not_ready(run: ParserRun) -> ContractError:
    next_action = (
        "OPERATOR_REQUEUE_REQUIRED"
        if run.extraction_state is ExtractionState.RETRY_EXHAUSTED
        else "WAIT"
    )
    return ContractError(
        ErrorCode.EXTRACTION_NOT_READY,
        "extraction exists but is not EXTRACTED",
        {"extraction_state": run.extraction_state.value, "next_action": next_action},
    )


class ParserService:
    def __init__(
        self,
        registry: SourceRegistryPort,
        store: ArtifactStorePort,
        runs: ExtractionRepository,
        adapters: Iterable[ParserAdapter],
        *,
        retry: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        requeue_auth: RequeueAuthorizationPort | None = None,
    ) -> None:
        self._registry = registry
        self._store = store
        self._runs = runs
        self._adapters = {a.config_hash: a for a in adapters}
        self._retry = retry or RetryPolicy()
        self._sleep = sleep
        self._requeue_auth = requeue_auth or AllowListRequeueAuthorization()
        self._lock = threading.Lock()
        self._run_locks: dict[str, threading.Lock] = {}

    def adapter_for(self, config_hash: str) -> ParserAdapter | None:
        return self._adapters.get(config_hash)

    def _run_lock(self, parser_run_id: str) -> threading.Lock:
        with self._lock:
            return self._run_locks.setdefault(parser_run_id, threading.Lock())

    # PC05 ---------------------------------------------------------------------------
    def parse(self, request: ParseRequest | dict[str, Any]) -> CanonicalDocument:
        request = self._validated(request)
        adapter = self._adapters.get(request.parser_config_hash)
        if adapter is None:
            raise ContractError(
                ErrorCode.CONFIG_MISMATCH,
                "parser_config_hash is not registered",
                {"parser_config_hash": request.parser_config_hash},
            )
        variant = self._registry.find_variant(request.source_variant_id)
        artifact = self._registry.find_artifact(request.artifact_id)
        if variant is None or artifact is None or variant.artifact_id != request.artifact_id:
            raise ContractError(
                ErrorCode.INPUT_INVALID,
                "source_variant_id/artifact_id unknown or not bound to each other",
                {"source_variant_id": str(request.source_variant_id)},
            )
        if variant.raw_sha256 != artifact.sha256:
            raise ContractError(
                ErrorCode.HASH_MISMATCH,
                "variant raw_sha256 differs from its SC02 artifact",
                {"variant": variant.raw_sha256, "artifact": artifact.sha256},
            )
        run_id = parser_run_identity(request.source_variant_id, request.sha256, adapter)
        digest = request_digest(request)
        with self._run_lock(run_id):
            existing = self._runs.find(run_id)
            if existing is not None:
                return self._replay(existing, digest)
            data = self._verified_bytes(request, artifact.sha256, artifact.immutable_ref)
            if request.mime not in adapter.mimes or artifact.mime != request.mime:
                raise ContractError(
                    ErrorCode.PARSER_UNSUPPORTED,
                    "parser does not support this MIME type",
                    {"mime": request.mime},
                )
            if not adapter.sniff(data):
                raise ContractError(
                    ErrorCode.PARSER_UNSUPPORTED,
                    "magic bytes do not match the declared MIME type",
                    {"mime": request.mime},
                )
            run = ParserRun(
                parser_run_id=run_id,
                source_variant_id=request.source_variant_id,
                artifact_id=request.artifact_id,
                raw_sha256=request.sha256,
                parser_id=adapter.parser_id,
                parser_version=adapter.parser_version,
                config_hash=adapter.config_hash,
                request_digest=digest,
                extraction_state=ExtractionState.QUEUED,
            )
            self._runs.create(run)
            return self._execute_batch(run, adapter, data, batch_no=1, requeue_ref=None)

    @staticmethod
    def _validated(request: ParseRequest | dict[str, Any]) -> ParseRequest:
        if isinstance(request, ParseRequest):
            return request
        try:
            return ParseRequest.model_validate(request)
        except ValidationError as exc:
            raise ContractError(
                ErrorCode.INPUT_INVALID, "malformed ParseRequest", {"errors": exc.error_count()}
            ) from None

    def _verified_bytes(self, request: ParseRequest, artifact_sha: str, ref: str) -> bytes:
        if artifact_sha != request.sha256:
            raise ContractError(
                ErrorCode.HASH_MISMATCH,
                "request sha256 differs from the immutable artifact (SC02)",
                {"request": request.sha256, "artifact": artifact_sha},
            )
        data = self._store.read(ref)
        actual = sha256_hex(data)
        if actual != request.sha256:
            raise ContractError(
                ErrorCode.HASH_MISMATCH,
                "stored bytes do not match the registered SHA-256",
                {"expected": request.sha256, "actual": actual},
            )
        return data

    def _replay(self, run: ParserRun, digest: str) -> CanonicalDocument:
        if run.request_digest != digest:
            raise ContractError(
                ErrorCode.IDEMPOTENCY_CONFLICT,
                "same parser_run_id with a different request_digest",
                {"parser_run_id": run.parser_run_id},
            )
        if run.extraction_state is ExtractionState.FAILED:
            raise ContractError(
                ErrorCode.PARSE_FAILED,
                "extraction previously failed deterministically for identical input",
                {"parser_run_id": run.parser_run_id},
            )
        if run.extraction_state in NOT_READY_STATES:
            raise _not_ready(run)
        document = self._runs.document(run.parser_run_id)
        if document is None:
            raise ImmutablePayloadConflict("canonical_document", run.parser_run_id)
        return document

    # Worker: one execution batch (SC33) -----------------------------------------------
    def _execute_batch(
        self,
        run: ParserRun,
        adapter: ParserAdapter,
        data: bytes,
        *,
        batch_no: int,
        requeue_ref: str | None,
    ) -> CanonicalDocument:
        batch_id = new_uuid4()
        run = run.transition(ExtractionState.RUNNING)
        self._runs.update_state(run)

        def record(attempt_no: int, started: datetime, **fields: Any) -> None:
            self._runs.append_attempt(
                ParserAttempt(
                    execution_attempt_id=new_uuid4(),
                    execution_batch_id=batch_id,
                    batch_no=batch_no,
                    parser_run_id=run.parser_run_id,
                    attempt_no=attempt_no,
                    started_at=started,
                    finished_at=datetime.now(UTC),
                    requeue_ref=requeue_ref,
                    **fields,
                )
            )

        for attempt_no in range(1, self._retry.max_attempts + 1):
            started = datetime.now(UTC)
            try:
                extraction = adapter.extract(data, capture_ref=f"sha256:{run.raw_sha256}")
            except TransientExtractionError:
                last = attempt_no == self._retry.max_attempts
                record(
                    attempt_no,
                    started,
                    attempt_state=AttemptState.FAILED_TRANSIENT,
                    batch_state=BatchState.FAILED if last else BatchState.RUNNING,
                    error_class=ErrorClass.TRANSIENT,
                )
                if last:
                    run = run.transition(ExtractionState.RETRY_EXHAUSTED)
                    self._runs.update_state(run)
                    raise _not_ready(run) from None
                self._sleep(self._retry.delay(attempt_no))
                continue
            except Exception as exc:
                record(
                    attempt_no,
                    started,
                    attempt_state=AttemptState.FAILED_DETERMINISTIC,
                    batch_state=BatchState.FAILED,
                    error_code=ErrorCode.PARSE_FAILED,
                    error_class=ErrorClass.DETERMINISTIC,
                )
                self._runs.update_state(run.transition(ExtractionState.FAILED))
                raise ContractError(
                    ErrorCode.PARSE_FAILED, "parser adapter failed", {"error": type(exc).__name__}
                ) from exc
            document = self._document(run, extraction.blocks, extraction.findings)
            self._runs.put_document(document)
            run = run.transition(
                ExtractionState.EXTRACTED,
                clean_sha256=document.clean_sha256,
                warnings=list(extraction.findings),
            )
            self._runs.update_state(run)
            record(
                attempt_no,
                started,
                attempt_state=AttemptState.SUCCEEDED,
                batch_state=BatchState.SUCCEEDED,
            )
            return document
        raise AssertionError("unreachable: retry loop always returns or raises")

    @staticmethod
    def _document(run: ParserRun, drafts: list[BlockDraft], warnings: Any) -> CanonicalDocument:
        normalized = link_notes([normalize_draft(d) for d in drafts])
        blocks = [
            CanonicalBlock(
                block_id=block_identity(run.parser_run_id, i, d),
                parser_run_id=run.parser_run_id,
                ordinal=i,
                **d.model_dump(exclude_none=True),
            )
            for i, d in enumerate(normalized)
        ]
        return CanonicalDocument(
            parser_run_id=run.parser_run_id,
            blocks=blocks,
            locators=[b.locator for b in blocks],
            warnings=list(warnings),
            clean_sha256=clean_content_hash(blocks),
        )

    # Supervised requeue (O5, O-12) ----------------------------------------------------
    def requeue(
        self, parser_run_id: str, requeue_ref: str, *, operator_id: str
    ) -> CanonicalDocument:
        if not self._requeue_auth.may_requeue(operator_id):
            raise ContractError(ErrorCode.AUTH_DENIED, "operator is not authorized to requeue")
        try:
            ref: str = _REQUEUE_REF.validate_python(requeue_ref)
        except ValidationError:
            raise ContractError(
                ErrorCode.INPUT_INVALID, "missing or malformed requeue_ref"
            ) from None
        run = self._runs.get(parser_run_id)
        with self._run_lock(run.parser_run_id):
            run = self._runs.get(parser_run_id)
            if run.extraction_state is not ExtractionState.RETRY_EXHAUSTED:
                raise ContractError(
                    ErrorCode.INPUT_INVALID,
                    "requeue is only allowed from RETRY_EXHAUSTED",
                    {"extraction_state": run.extraction_state.value},
                )
            adapter = self._adapters.get(run.config_hash)
            if adapter is None:
                raise ContractError(ErrorCode.CONFIG_MISMATCH, "parser config no longer registered")
            artifact = self._registry.get_artifact(run.artifact_id)
            data = self._store.read(artifact.immutable_ref)
            if sha256_hex(data) != run.raw_sha256:
                raise ContractError(ErrorCode.HASH_MISMATCH, "stored bytes changed since intake")
            batch_no = max(a.batch_no for a in self._runs.attempts(run.parser_run_id)) + 1
            run = run.transition(ExtractionState.QUEUED)
            self._runs.update_state(run)
            return self._execute_batch(run, adapter, data, batch_no=batch_no, requeue_ref=ref)


_REQUEUE_REF: TypeAdapter[str] = TypeAdapter(RequeueRef)

__all__ = [
    "AllowListRequeueAuthorization",
    "InMemoryExtractionRepository",
    "ParserService",
    "RetryPolicy",
    "link_notes",
    "parser_run_identity",
    "request_digest",
]
