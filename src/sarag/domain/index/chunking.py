"""PC07 ChunkerPort: structure-aware, allowlist-bounded, deterministic chunk identities.

Invariants: blocks are never split; a table chunk is one row group with its full header
path and every note/exception its cells reference; chunks never mix sections.
"""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import ValidationError

from sarag.contracts.errors import ContractError, ErrorCode, ImmutablePayloadConflict
from sarag.contracts.ids import canonical_json, content_id, sha256_hex
from sarag.contracts.locators import (
    BBox,
    PdfLocator,
    TypedLocator,
    canonical_locator_set,
    locator_within,
    locators_overlap,
)
from sarag.domain.admission.models import AdmissionPort, DenyAllAdmission
from sarag.domain.index.models import (
    BuildMode,
    Chunk,
    ChunkConfig,
    ChunkRequest,
    ChunkSet,
    chunk_identity,
)
from sarag.domain.knowledge.assessment import QAAssessmentService
from sarag.domain.knowledge.footnotes import cell_markers, note_marker
from sarag.domain.knowledge.models import (
    NOT_READY_STATES,
    PARSER_REMOVED_FINDINGS,
    BlockKind,
    CanonicalBlock,
    CanonicalDocument,
    ExtractionState,
    ParserRun,
    TableCellSpec,
)
from sarag.domain.knowledge.ports import ExtractionRepository
from sarag.domain.source.models import SourceType
from sarag.domain.source.ports import SourceRegistryPort


class ChunkerPort(Protocol):
    def chunk(self, request: ChunkRequest) -> ChunkSet: ...


class _Unit:
    def __init__(
        self,
        text: str,
        locators: list[TypedLocator],
        blocks: list[CanonicalBlock],
        header_context: str | None = None,
    ) -> None:
        self.text = text
        self.locators = locators
        self.blocks = blocks
        self.header_context = header_context


def _table_units(block: CanonicalBlock, notes: dict[str, CanonicalBlock]) -> list[_Unit]:
    table = block.table_context
    if table is None:
        raise AssertionError()
    rows, cols = table.grid_dimensions.rows, table.grid_dimensions.cols
    slot: dict[tuple[int, int], TableCellSpec] = {}
    for cell in table.cells:
        for r in range(cell.row_index, cell.row_index + cell.rowspan):
            for c in range(cell.col_index, cell.col_index + cell.colspan):
                slot[(r, c)] = cell

    header_rows = {h.row_index for path in table.column_header_paths or [] for h in path}
    header_cols = sorted({h.col_index for path in table.row_header_paths or [] for h in path})
    header_line = " | ".join(
        " / ".join(dict.fromkeys(h.text for h in path if h.text.strip()))
        for path in (table.column_header_paths or [])
    )

    groups: list[list[int]] = []
    for r in range(rows):
        if r in header_rows:
            continue
        anchor = slot.get((r, header_cols[0])) if header_cols else None
        if anchor is not None and anchor.row_index != r and groups and r - 1 in groups[-1]:
            groups[-1].append(r)
        else:
            groups.append([r])

    units: list[_Unit] = []
    geometry = block.table_geometry
    for group in groups:
        lines = [
            " | ".join((slot[(r, c)].text or "") if (r, c) in slot else "" for c in range(cols))
            for r in group
        ]
        markers = sorted({m for r in group for c in range(cols) for m in _markers(slot, r, c)})
        used_notes = [notes[m] for m in markers if m in notes]
        if geometry is not None:
            cells = {id(slot[(r, c)]): slot[(r, c)] for r in group for c in range(cols)}
            boxes = [
                geometry.cell_bbox(x.row_index, x.col_index, x.rowspan, x.colspan)
                for x in cells.values()
            ]
            group_loc: TypedLocator = PdfLocator(page=geometry.page, bbox=BBox.union(boxes))
        else:
            group_loc = block.locator
        text = "\n".join(
            [header_line, *lines, *[n.text for n in used_notes]] if header_line else lines
        )
        units.append(
            _Unit(
                text=text,
                locators=[group_loc, *[n.locator for n in used_notes]],
                blocks=[block, *used_notes],
                header_context=header_line or None,
            )
        )
    return units


def _markers(slot: dict[tuple[int, int], TableCellSpec], r: int, c: int) -> list[str]:
    cell = slot.get((r, c))
    return cell_markers(cell.text or "") if cell is not None else []


class StructureAwareChunker:
    """PC07 with the V3.2 server-side gates (V32-09, V32-11); every rejection emits 0 chunks.

    Gate order: config -> run -> build mode / admission / scope -> extraction state -> QA.
    """

    def __init__(
        self,
        runs: ExtractionRepository,
        registry: SourceRegistryPort,
        config: ChunkConfig,
        assessments: QAAssessmentService,
        admissions: AdmissionPort | None = None,
    ) -> None:
        self._runs = runs
        self._registry = registry
        self._config = config
        self._assessments = assessments
        self._admissions = admissions or DenyAllAdmission()
        self._chunks: dict[str, Chunk] = {}
        self._chunksets: dict[str, ChunkSet] = {}

    @property
    def config_hash(self) -> str:
        return self._config.config_hash

    def get_chunk(self, chunk_id: str) -> Chunk:
        # SC09 lists are mutable inside the frozen model: never hand out the stored object.
        return self._chunks[chunk_id].model_copy(deep=True)

    def _put(self, store: dict[str, Any], key: str, record: Any, kind: str) -> None:
        # r3.2: identity implies content by construction; a chunk whose fields do not hash
        # to its chunk_id is an integrity failure, like a same-ID/different-payload write.
        if isinstance(record, Chunk) and chunk_identity(record) != key:
            raise ImmutablePayloadConflict(kind, key)
        existing = store.get(key)
        if existing is not None and existing.model_dump(mode="json") != record.model_dump(
            mode="json"
        ):
            raise ImmutablePayloadConflict(kind, key)
        store.setdefault(key, record)

    def _resolve_spans(self, run: ParserRun, request: ChunkRequest) -> list[TypedLocator]:
        variant = self._registry.find_variant(run.source_variant_id)
        if variant is None:
            raise ContractError(ErrorCode.INPUT_INVALID, "extraction variant is not registered")
        if request.build_mode is BuildMode.SANDBOX_DEV:
            source = self._registry.get_source(variant.source_id)
            if source.source_type is not SourceType.SYNTHETIC_FIXTURE:
                raise ContractError(
                    ErrorCode.BUILD_MODE_DENIED,
                    "SANDBOX_DEV is limited to synthetic fixture sources",
                    {"source_id": variant.source_id},
                )
            if not request.allowlisted_spans:
                raise ContractError(ErrorCode.SCOPE_DISALLOWED, "empty span allowlist")
            return list(request.allowlisted_spans)
        # CANDIDATE_BUILD: the allowlist comes only from a signed, server-resolved admission.
        if request.allowlisted_spans is not None:
            raise ContractError(
                ErrorCode.INPUT_INVALID, "CANDIDATE_BUILD does not accept caller allowlists"
            )
        if request.admission_ref is None:
            raise ContractError(ErrorCode.ADMISSION_UNSIGNED, "admission_ref is required")
        decision = self._admissions.resolve(request.admission_ref)
        if (
            decision is None
            or not decision.is_signed_approval
            or decision.source_variant_id != run.source_variant_id
        ):
            raise ContractError(
                ErrorCode.ADMISSION_UNSIGNED, "no signed admission for this source variant"
            )
        variant_scopes = {s.scope_id for s in self._registry.scopes_for(variant.source_variant_id)}
        approved = set(decision.approved_scopes or [])
        if not decision.allowlisted_spans or not variant_scopes <= approved:
            raise ContractError(
                ErrorCode.SCOPE_DISALLOWED, "request exceeds the scope of the signed admission"
            )
        return list(decision.allowlisted_spans)

    def _indexable_document(
        self, run: ParserRun
    ) -> tuple[CanonicalDocument, list[tuple[TypedLocator, bool]]]:
        """The document plus the locators its effective assessment excludes from the index,
        each flagged True when the parser already removed that content from clean text."""
        if run.extraction_state is ExtractionState.FAILED:
            raise ContractError(
                ErrorCode.PARSE_FAILED, "extraction failed", {"parser_run_id": run.parser_run_id}
            )
        if run.extraction_state in NOT_READY_STATES:
            raise ContractError(
                ErrorCode.EXTRACTION_NOT_READY,
                "extraction is not EXTRACTED",
                {"extraction_state": run.extraction_state.value},
            )
        effective = self._assessments.effective(run.parser_run_id)
        if effective is None or not effective.allows_indexing:
            raise ContractError(
                ErrorCode.QUALITY_HOLD,
                "no effective QA assessment allows indexing",
                {
                    "assessment_revision": effective.assessment_revision if effective else None,
                    "critical_omissions": effective.critical_omissions if effective else [],
                },
            )
        document = self._runs.document(run.parser_run_id)
        if document is None:
            raise ImmutablePayloadConflict("canonical_document", run.parser_run_id)
        excluded: list[tuple[TypedLocator, bool]] = []
        for exclusion in effective.permitted_exclusions or []:
            if not exclusion.excluded_from_index:
                continue
            for finding in effective.findings:
                if not exclusion.covers(finding):
                    continue
                if finding.locator is None:  # cannot be located, so cannot be kept out
                    raise ContractError(
                        ErrorCode.QUALITY_HOLD,
                        "an excluded_from_index finding has no locator",
                        {"finding_code": finding.code},
                    )
                # Only the extraction's own removal findings vouch that the content is
                # already absent from the containing block's text (review B3).
                removed = finding.code in PARSER_REMOVED_FINDINGS and finding in document.warnings
                excluded.append((finding.locator, removed))
        return document, excluded

    def chunk(self, request: ChunkRequest | dict[str, Any]) -> ChunkSet:
        if not isinstance(request, ChunkRequest):
            try:
                request = ChunkRequest.model_validate(request)
            except ValidationError as exc:
                raise ContractError(
                    ErrorCode.INPUT_INVALID, "malformed ChunkRequest", {"errors": exc.error_count()}
                ) from None
        if request.config_hash != self._config.config_hash:
            raise ContractError(
                ErrorCode.CHUNK_CONFIG_INVALID,
                "config_hash does not match the chunker configuration",
                {"expected": self._config.config_hash, "got": request.config_hash},
            )
        run = self._runs.get(request.parser_run_id)
        spans = self._resolve_spans(run, request)
        document, exclusions = self._indexable_document(run)
        excluded = [loc for loc, _ in exclusions]

        def allowed(loc: TypedLocator) -> bool:
            # V32-07: permitted exclusions marked excluded_from_index never reach a chunk.
            return any(locator_within(loc, span) for span in spans) and not any(
                locator_within(loc, x) for x in excluded
            )

        blocks = [b for b in document.blocks if allowed(b.locator)]
        if not blocks:
            raise ContractError(ErrorCode.SCOPE_DISALLOWED, "no block inside the allowlist")
        # Blocks are never split: an exclusion covering only part of a block cannot be removed
        # exactly, so the run is held rather than indexing the excluded part (review B3).
        for b in blocks:
            for x, removed in exclusions:
                if not removed and locators_overlap(b.locator, x):
                    raise ContractError(
                        ErrorCode.QUALITY_HOLD,
                        "an excluded_from_index locator covers only part of a block",
                        {"block_id": b.block_id},
                    )

        notes = {
            m: b
            for b in reversed(document.blocks)
            if b.kind is BlockKind.FOOTNOTE
            and allowed(b.locator)
            and (m := note_marker(b.text)) is not None
        }
        consumed: set[str] = set()
        for b in blocks:
            if b.kind is BlockKind.TABLE and b.table_context is not None:
                for ref in b.table_context.footnote_refs or []:
                    if not allowed(ref):
                        raise ContractError(
                            ErrorCode.CRITICAL_CONTENT_LOSS,
                            "table note/exception lies outside the allowlist",
                            {"table_block": b.block_id},
                        )
                consumed |= {
                    n.block_id
                    for n in notes.values()
                    if n.locator in (b.table_context.footnote_refs or [])
                }

        units: list[_Unit] = []
        pending: list[CanonicalBlock] = []

        def flush() -> None:
            if pending:
                units.append(
                    _Unit(
                        text="\n".join(p.text for p in pending),
                        locators=[p.locator for p in pending],
                        blocks=list(pending),
                    )
                )
                pending.clear()

        for b in blocks:
            if b.block_id in consumed:
                continue
            if b.kind is BlockKind.TABLE and b.table_context is not None:
                flush()
                units.extend(_table_units(b, notes))
                continue
            size = sum(len(p.text) + 1 for p in pending) + len(b.text)
            if pending and (
                size > self._config.max_chars or pending[-1].section_path != b.section_path
            ):
                flush()
            pending.append(b)
        flush()

        return self._materialise(run, spans, excluded, units)

    def _materialise(
        self,
        run: ParserRun,
        spans: list[TypedLocator],
        excluded: list[TypedLocator],
        units: list[_Unit],
    ) -> ChunkSet:
        # V32-04b (r3.2): parser_run_id binds variant/raw/parser lineage; the resolved spans
        # and the applied exclusions are canonical sets (E5); [] is hashed, never omitted.
        # Nothing derived from chunks enters chunkset_id, so there is no ID cycle.
        chunkset_id = content_id(
            "chunkset",
            {
                "parser_run_id": run.parser_run_id,
                "clean_sha256": run.clean_sha256,
                "chunk_config_hash": self._config.config_hash,
                "allowlisted_spans": canonical_locator_set(spans),
                "excluded_from_index": canonical_locator_set(excluded),
            },
        )
        chunks: list[Chunk] = []
        for ordinal, unit in enumerate(units):
            draft = Chunk(
                chunk_id="0" * 64,  # placeholder; V32-04c hashes every other field
                chunkset_id=chunkset_id,
                source_variant_id=run.source_variant_id,
                text=unit.text,
                locator_refs=unit.locators,
                ordinal=ordinal,
                block_ids=[b.block_id for b in unit.blocks],
                text_sha256=sha256_hex(unit.text.encode("utf-8")),
                header_context=unit.header_context,
            )
            chunks.append(draft.model_copy(update={"chunk_id": chunk_identity(draft)}))
        ordered = [c.chunk_id for c in chunks]
        chunkset = ChunkSet(
            chunkset_id=chunkset_id,
            parser_run_id=run.parser_run_id,
            chunk_config_hash=self._config.config_hash,
            strategy=self._config.strategy,
            set_hash=sha256_hex(canonical_json(ordered)),
            ordered_chunk_ids=ordered,
        )
        for c in chunks:
            self._put(self._chunks, c.chunk_id, c, "chunk")
        self._put(self._chunksets, chunkset.chunkset_id, chunkset, "chunkset")
        return chunkset.model_copy(deep=True)
