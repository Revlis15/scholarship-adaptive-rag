"""PC05 ParserPort implementation: hash gate, MIME/magic gate, typed blocks, ST01 states."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import content_id, new_uuid4, sha256_hex
from sarag.domain.knowledge.footnotes import cell_markers, note_marker
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalBlock,
    CanonicalDocument,
    Finding,
    ParseRequest,
    ParserRun,
    ParserState,
    Severity,
)
from sarag.domain.knowledge.ports import BlockDraft, ParserAdapter, ParserRunRepository
from sarag.domain.source.ports import ArtifactStorePort, SourceRegistryPort


class InMemoryParserRunRepository:
    def __init__(self) -> None:
        self._runs: dict[Any, ParserRun] = {}
        self._docs: dict[Any, CanonicalDocument] = {}
        self._keys: dict[tuple[Any, Any, str], Any] = {}

    def find(self, variant_id: Any, artifact_id: Any, config_hash: str) -> ParserRun | None:
        run_id = self._keys.get((variant_id, artifact_id, config_hash))
        return None if run_id is None else self._runs[run_id]

    def get(self, parser_run_id: Any) -> ParserRun:
        try:
            return self._runs[parser_run_id]
        except KeyError:
            raise ContractError(
                ErrorCode.INPUT_INVALID,
                "unknown parser_run_id",
                {"parser_run_id": str(parser_run_id)},
            ) from None

    def save(self, run: ParserRun, document: CanonicalDocument | None = None) -> None:
        self._runs[run.parser_run_id] = run
        self._keys.setdefault((run.variant_id, run.artifact_id, run.config_hash), run.parser_run_id)
        if document is not None:
            self._docs[run.parser_run_id] = document

    def document(self, parser_run_id: Any) -> CanonicalDocument | None:
        return self._docs.get(parser_run_id)

    def all(self) -> list[ParserRun]:
        return list(self._runs.values())


def _block_payload(draft: BlockDraft) -> dict[str, Any]:
    return draft.model_dump(mode="json", exclude_none=True)


def link_notes(drafts: list[BlockDraft]) -> list[BlockDraft]:
    """Attach the locators of note blocks whose marker appears in a table's cells."""
    notes: dict[str, BlockDraft] = {}
    for draft in drafts:
        if draft.kind is BlockKind.FOOTNOTE:
            marker = note_marker(draft.text)
            if marker is not None:
                notes.setdefault(marker, draft)
    linked: list[BlockDraft] = []
    for draft in drafts:
        table = draft.table_context
        if draft.kind is BlockKind.TABLE and table is not None:
            markers = sorted({m for c in table.cells for m in cell_markers(c.text or "")})
            refs = [notes[m].locator for m in markers if m in notes]
            draft = draft.model_copy(
                update={"table_context": table.model_copy(update={"footnote_refs": refs})}
            )
        linked.append(draft)
    return linked


class ParserService:
    """Idempotent by (variant, content-addressed artifact, parser_config_hash).

    The run is left RUNNING: the ingestion pipeline finalises PARSED/HOLD after PC06 QA,
    because ST01 only allows RUNNING -> PARSED|FAILED|HOLD.
    """

    def __init__(
        self,
        registry: SourceRegistryPort,
        store: ArtifactStorePort,
        runs: ParserRunRepository,
        adapters: Iterable[ParserAdapter],
    ) -> None:
        self._registry = registry
        self._store = store
        self._runs = runs
        self._adapters = {a.config_hash: a for a in adapters}

    def adapter_for(self, config_hash: str) -> ParserAdapter | None:
        return self._adapters.get(config_hash)

    def parse(self, request: ParseRequest) -> CanonicalDocument:
        artifact = self._registry.get_artifact(request.artifact_id)
        if artifact.sha256 != request.sha256:
            raise ContractError(
                ErrorCode.HASH_MISMATCH,
                "request sha256 differs from the immutable artifact",
                {"request": request.sha256, "artifact": artifact.sha256},
            )
        adapter = self._adapters.get(request.parser_config_hash)
        if adapter is None or request.mime not in adapter.mimes or artifact.mime != request.mime:
            raise ContractError(
                ErrorCode.PARSER_UNSUPPORTED,
                "no parser configured for this MIME type and parser_config_hash",
                {"mime": request.mime, "parser_config_hash": request.parser_config_hash},
            )

        existing = self._runs.find(
            request.variant_id, request.artifact_id, request.parser_config_hash
        )
        if existing is not None:
            return self._replay(existing)

        data = self._store.read(artifact.immutable_ref)
        actual = sha256_hex(data)
        if actual != request.sha256:
            raise ContractError(
                ErrorCode.HASH_MISMATCH,
                "stored bytes do not match the registered SHA-256",
                {"expected": request.sha256, "actual": actual},
            )
        if not adapter.sniff(data):
            raise ContractError(
                ErrorCode.PARSER_UNSUPPORTED,
                "magic bytes do not match the declared MIME type",
                {"mime": request.mime},
            )

        run = ParserRun(
            parser_run_id=new_uuid4(),
            variant_id=request.variant_id,
            artifact_id=request.artifact_id,
            parser_id=adapter.parser_id,
            parser_version=adapter.parser_version,
            config_hash=adapter.config_hash,
            status=ParserState.QUEUED,
        ).transition(ParserState.RUNNING)
        self._runs.save(run)

        try:
            extraction = adapter.extract(data, capture_ref=f"sha256:{actual}")
        except Exception as exc:
            failed = run.transition(
                ParserState.FAILED,
                warnings=[
                    Finding(code="PARSE_FAILED", severity=Severity.CRITICAL, message=repr(exc))
                ],
            )
            self._runs.save(failed)
            raise ContractError(
                ErrorCode.PARSE_FAILED, "parser adapter failed", {"error": type(exc).__name__}
            ) from exc

        drafts = link_notes(extraction.blocks)
        if not drafts or not any(d.text.strip() for d in drafts):
            held = run.transition(
                ParserState.HOLD,
                warnings=[
                    *extraction.findings,
                    Finding(
                        code="NO_EXTRACTABLE_CONTENT",
                        severity=Severity.CRITICAL,
                        message="no text-bearing block extracted",
                    ),
                ],
            )
            self._runs.save(held)
            raise ContractError(
                ErrorCode.CRITICAL_CONTENT_LOSS,
                "no extractable content; run held",
                {"parser_run_id": str(run.parser_run_id)},
            )

        blocks = [
            CanonicalBlock(
                block_id=content_id(
                    "canonical_block",
                    {"parser_run_id": str(run.parser_run_id), "ordinal": i, **_block_payload(d)},
                ),
                parser_run_id=run.parser_run_id,
                ordinal=i,
                **d.model_dump(exclude_none=True),
            )
            for i, d in enumerate(drafts)
        ]
        clean_sha = content_id("clean_document", [_block_payload(d) for d in drafts])
        document = CanonicalDocument(
            parser_run_id=run.parser_run_id,
            blocks=blocks,
            locators=[b.locator for b in blocks],
            warnings=list(extraction.findings),
            clean_sha256=clean_sha,
        )
        run = run.model_copy(
            update={
                "clean_sha256": clean_sha,
                "warnings": list(extraction.findings),
                "normalized_at": datetime.now(UTC),
            }
        )
        self._runs.save(run, document)
        return document

    def _replay(self, run: ParserRun) -> CanonicalDocument:
        document = self._runs.document(run.parser_run_id)
        if run.status is ParserState.FAILED:
            raise ContractError(
                ErrorCode.PARSE_FAILED,
                "parser run previously failed for identical input",
                {"parser_run_id": str(run.parser_run_id)},
            )
        if document is None:
            raise ContractError(
                ErrorCode.CRITICAL_CONTENT_LOSS,
                "parser run previously held without content",
                {"parser_run_id": str(run.parser_run_id)},
            )
        return document
