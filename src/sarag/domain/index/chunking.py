"""PC07 ChunkerPort: structure-aware, allowlist-bounded, deterministic chunk identities.

Invariants: blocks are never split; a table chunk is one row group with its full header
path and every note/exception its cells reference; chunks never mix sections.
"""

from __future__ import annotations

import re
from collections.abc import Callable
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
    ChunkPart,
    ChunkRequest,
    ChunkSet,
    ChunkStrategy,
    chunk_identity,
)
from sarag.domain.knowledge.assessment import QAAssessmentService
from sarag.domain.knowledge.footnotes import (
    NoteIndex,
    cell_markers,
    index_blocks,
    note_marker,
)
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
        parts: list[ChunkPart] | None = None,
    ) -> None:
        self.text = text
        self.locators = locators
        self.blocks = blocks
        self.header_context = header_context
        self.parts = parts
        self.rows: list[int] = []
        self.row_lines: list[str] = []
        self.notes: list[str] = []


def _table_units(block: CanonicalBlock, notes: NoteIndex[CanonicalBlock]) -> list[_Unit]:
    table = block.table_context
    assert table is not None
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
    if not header_line.strip(" |"):
        header_line = ""
    header_markers = set(cell_markers(header_line))
    recorded = table.footnote_refs or []

    groups: list[list[int]] = []
    for r in range(rows):
        if r in header_rows:
            continue
        anchor = slot.get((r, header_cols[0])) if header_cols else None
        if anchor is not None and anchor.row_index != r and groups and r - 1 in groups[-1]:
            groups[-1].append(r)
        else:
            groups.append([r])

    if not groups:
        # Every row is a header row. Without this the table's text would silently vanish.
        groups = [list(range(rows))]
        header_line = ""
        header_markers = set()
    units: list[_Unit] = []
    geometry = block.table_geometry
    for group in groups:
        lines = [
            " | ".join((slot[(r, c)].text or "") if (r, c) in slot else "" for c in range(cols))
            for r in group
        ]
        markers = sorted(
            header_markers | {m for r in group for c in range(cols) for m in _markers(slot, r, c)}
        )
        # The link the parser recorded and QA checked; the chunker does not decide on its own.
        used_notes = [n for m in markers for n in notes.with_marker(m) if n.locator in recorded]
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
            [*([header_line] if header_line else []), *lines, *[n.text for n in used_notes]]
        )
        unit = _Unit(
            text=text,
            locators=[group_loc, *[n.locator for n in used_notes]],
            blocks=[block, *used_notes],
            header_context=header_line or None,
        )
        unit.rows, unit.row_lines, unit.notes = group, lines, [n.text for n in used_notes]
        units.append(unit)
    return units


_SENTENCE_END = re.compile(r"[.;:!?](?=\s)")
_MIN_ROW_BUDGET = 200
_TINY_UNIT_CHARS = 200
_SHORT_SIBLING_CHARS = 120


def split_points(text: str, limit: int) -> list[tuple[int, int]]:
    """Offsets of consecutive pieces of at most ``limit`` chars, cut at a line break, else a
    sentence end, else a space; a single word longer than the limit is kept whole. Whitespace
    between pieces is the only text not covered."""
    pieces: list[tuple[int, int]] = []
    start = 0
    size = len(text)
    while start < size:
        while start < size and text[start].isspace():
            start += 1
        if start >= size:
            break
        if size - start <= limit:
            end = size
        else:
            window = text[start : start + limit + 1]
            floor = limit // 3
            cut = window.rfind("\n")
            if cut <= floor:
                ends = [m.end() for m in _SENTENCE_END.finditer(window) if m.end() > floor]
                cut = ends[-1] if ends else -1
            if cut <= floor:
                cut = max(window.rfind(" "), window.rfind("\t"))
            if cut <= 0:
                following = re.search(r"\s", text[start + limit :])
                cut = limit + following.start() if following else size - start
            end = start + cut
        stripped_end = end
        while stripped_end > start and text[stripped_end - 1].isspace():
            stripped_end -= 1
        pieces.append((start, stripped_end))
        start = end
    return pieces


def _section_label(block: CanonicalBlock) -> str | None:
    return " > ".join(block.section_path) if block.section_path else None


def _split_text_block(block: CanonicalBlock, max_chars: int) -> list[_Unit]:
    points = split_points(block.text, max_chars)
    return [
        _Unit(
            text=block.text[a:b],
            locators=[block.locator],
            blocks=[block],
            header_context=_section_label(block),
            parts=[
                ChunkPart(
                    block_id=block.block_id,
                    part_no=i,
                    part_count=len(points),
                    char_start=a,
                    char_end=b,
                )
            ],
        )
        for i, (a, b) in enumerate(points, start=1)
    ]


def _notes_for(lines: list[str], notes: list[str], header: str | None) -> list[str]:
    """Notes referenced by this piece's cells or its header; other pieces do not need them."""
    markers = set(cell_markers(" ".join([*lines, header or ""])))
    return [n for n in notes if note_marker(n) in markers]


def _split_table_unit(unit: _Unit, max_chars: int, emitted_notes: set[str]) -> list[_Unit]:
    """Every piece keeps the full header path and every referenced note (PC07 invariant).

    A note too long to travel with the rows gets its own pieces, once per table: they name the
    note block and the table, and each row piece keeps the marker and the note's locator.
    """
    table = unit.blocks[0]

    def part(first: int, last: int, a: int | None = None, b: int | None = None) -> ChunkPart:
        return ChunkPart(
            block_id=table.block_id, row_start=first, row_end=last, char_start=a, char_end=b
        )

    if len(unit.text) <= max_chars:
        unit.parts = [part(unit.rows[0], unit.rows[-1])]
        return [unit]
    # A header too long to repeat stays in ``header_context`` on every piece, not in the text.
    long_header = len(unit.header_context or "") > max_chars // 2
    header = [unit.header_context] if unit.header_context and not long_header else []
    room = max_chars - sum(len(x) + 1 for x in header)
    allowance = room - min(_MIN_ROW_BUDGET, room // 2)
    inline: list[str] = []
    detached: list[CanonicalBlock] = []
    for note_block, note_text in zip(unit.blocks[1:], unit.notes, strict=True):
        if len(note_text) + 1 <= allowance:
            inline.append(note_text)
            allowance -= len(note_text) + 1
        else:
            detached.append(note_block)
    overhead = sum(len(x) + 1 for x in [*header, *inline])
    budget = max(max_chars - overhead, 1)
    groups: list[tuple[list[str], ChunkPart]] = []
    held: list[str] = []
    held_rows: list[int] = []

    def close() -> None:
        if held:
            groups.append((list(held), part(held_rows[0], held_rows[-1])))
            held.clear()
            held_rows.clear()

    for row, line in zip(unit.rows, unit.row_lines, strict=True):
        if len(line) > budget:
            close()
            for a, b in split_points(line, budget):
                groups.append(([line[a:b]], part(row, row, a, b)))
            continue
        if held and sum(len(x) + 1 for x in held) + len(line) > budget:
            close()
        held.append(line)
        held_rows.append(row)
    close()
    pieces = [
        _Unit(
            text="\n".join([*header, *lines, *_notes_for(lines, inline, unit.header_context)]),
            locators=unit.locators,
            blocks=unit.blocks,
            header_context=unit.header_context,
            parts=[p.model_copy(update={"part_no": i, "part_count": len(groups)})],
        )
        for i, (lines, p) in enumerate(groups, start=1)
    ]
    for note_block in detached:
        if note_block.block_id in emitted_notes:
            continue
        emitted_notes.add(note_block.block_id)
        points = split_points(note_block.text, max_chars)
        pieces += [
            _Unit(
                text=note_block.text[a:b],
                locators=[note_block.locator, *unit.locators[:1]],
                blocks=[note_block, table],
                header_context=unit.header_context,
                parts=[
                    ChunkPart(
                        block_id=note_block.block_id,
                        part_no=i,
                        part_count=len(points),
                        char_start=a,
                        char_end=b,
                    )
                ],
            )
            for i, (a, b) in enumerate(points, start=1)
        ]
    return pieces


def _markers(slot: dict[tuple[int, int], TableCellSpec], r: int, c: int) -> list[str]:
    cell = slot.get((r, c))
    return cell_markers(cell.text or "") if cell is not None else []


def chunkset_identity(
    run: ParserRun, config_hash: str, spans: list[TypedLocator], excluded: list[TypedLocator]
) -> str:
    return content_id(
        "chunkset",
        {
            "parser_run_id": run.parser_run_id,
            "clean_sha256": run.clean_sha256,
            "chunk_config_hash": config_hash,
            "allowlisted_spans": canonical_locator_set(spans),
            "excluded_from_index": canonical_locator_set(excluded),
        },
    )


def plan_units(
    document: CanonicalDocument,
    blocks: list[CanonicalBlock],
    allowed: Callable[[TypedLocator], bool],
    max_chars: int,
    *,
    split_oversized: bool = False,
) -> list[_Unit]:
    """Group blocks into chunk units; blocks are never split (no gate or ID logic here)."""
    notes: NoteIndex[CanonicalBlock] = index_blocks(
        ((b.ordinal, b) for b in document.blocks),
        lambda _, block: block,
        lambda block: allowed(block.locator),
    )
    note_blocks = [
        b for b in document.blocks if b.kind is BlockKind.FOOTNOTE and allowed(b.locator)
    ]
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
                for n in note_blocks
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
                    header_context=_section_label(pending[0]) if split_oversized else None,
                    parts=[
                        ChunkPart(block_id=p.block_id, char_start=0, char_end=len(p.text))
                        for p in pending
                    ]
                    if split_oversized
                    else None,
                )
            )
            pending.clear()

    for b in blocks:
        if b.block_id in consumed:
            continue
        if b.kind is BlockKind.TABLE and b.table_context is not None:
            flush()
            table_units = _table_units(b, notes)
            if split_oversized:
                emitted: set[str] = set()
                table_units = [
                    p for u in table_units for p in _split_table_unit(u, max_chars, emitted)
                ]
            units.extend(table_units)
            continue
        if split_oversized and len(b.text) > max_chars:
            flush()
            units.extend(_split_text_block(b, max_chars))
            continue
        size = sum(len(p.text) + 1 for p in pending) + len(b.text)
        section_change = bool(pending) and pending[-1].section_path != b.section_path
        # A heading or a one-line section alone is too small to retrieve or to hold evidence.
        tiny = split_oversized and size - len(b.text) < _TINY_UNIT_CHARS
        siblings = (
            split_oversized
            and section_change
            and len(pending[-1].text) < _SHORT_SIBLING_CHARS
            and len(b.text) < _SHORT_SIBLING_CHARS
            and (pending[-1].section_path or [])[:-1] == (b.section_path or [])[:-1]
        )
        if pending and (size > max_chars or (section_change and not tiny and not siblings)):
            flush()
        pending.append(b)
    flush()
    if split_oversized:
        # split_points keeps a single word whole. Refuse rather than exceed the budget silently.
        for unit in units:
            if len(unit.text) > max_chars:
                raise ContractError(
                    ErrorCode.CHUNK_CONFIG_INVALID,
                    "a unit cannot fit the chunk limit without breaking a word",
                    {"chars": len(unit.text), "max_chars": max_chars},
                )
    return units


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

        units = plan_units(
            document,
            blocks,
            allowed,
            self._config.max_chars,
            split_oversized=self._config.strategy is ChunkStrategy.STRUCTURE_AWARE_SPLIT,
        )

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
        chunkset_id = chunkset_identity(run, self._config.config_hash, spans, excluded)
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
                parts=unit.parts,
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
