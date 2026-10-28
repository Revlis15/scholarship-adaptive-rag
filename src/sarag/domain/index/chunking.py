"""PC07 ChunkerPort: structure-aware, allowlist-bounded, deterministic chunk identities.

Invariants: blocks are never split; a table chunk is one row group with its full header
path and every note/exception its cells reference; chunks never mix sections.
"""

from __future__ import annotations

from typing import Any, Protocol

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import canonical_json, content_id, sha256_hex
from sarag.contracts.locators import BBox, PdfLocator, TypedLocator, locator_within
from sarag.domain.index.models import Chunk, ChunkConfig, ChunkRequest, ChunkSet
from sarag.domain.knowledge.footnotes import cell_markers, note_marker
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalBlock,
    ParserRun,
    ParserState,
    TableCellSpec,
)
from sarag.domain.knowledge.ports import ParserRunRepository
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


def _locator_json(locators: list[TypedLocator]) -> list[Any]:
    return [loc.model_dump(mode="json") for loc in locators]


def _table_units(block: CanonicalBlock, notes: dict[str, CanonicalBlock]) -> list[_Unit]:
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
    def __init__(
        self, runs: ParserRunRepository, registry: SourceRegistryPort, config: ChunkConfig
    ) -> None:
        self._runs = runs
        self._registry = registry
        self._config = config
        self._chunks: dict[str, Chunk] = {}

    @property
    def config_hash(self) -> str:
        return self._config.config_hash

    def get_chunk(self, chunk_id: str) -> Chunk:
        return self._chunks[chunk_id]

    def chunk(self, request: ChunkRequest) -> ChunkSet:
        if request.config_hash != self._config.config_hash:
            raise ContractError(
                ErrorCode.CHUNK_CONFIG_INVALID,
                "config_hash does not match the chunker configuration",
                {"expected": self._config.config_hash, "got": request.config_hash},
            )
        run = self._runs.get(request.parser_run_id)
        document = self._runs.document(run.parser_run_id)
        if run.status is not ParserState.PARSED or document is None:
            raise ContractError(
                ErrorCode.CRITICAL_CONTENT_LOSS,
                "only PARSED runs that passed QA may be chunked",
                {"parser_run_id": str(run.parser_run_id), "status": run.status},
            )
        if not request.allowlisted_spans:
            raise ContractError(ErrorCode.SCOPE_DISALLOWED, "empty span allowlist")

        def allowed(loc: TypedLocator) -> bool:
            return any(locator_within(loc, span) for span in request.allowlisted_spans)

        blocks = [b for b in document.blocks if allowed(b.locator)]
        if not blocks:
            raise ContractError(ErrorCode.SCOPE_DISALLOWED, "no block inside the allowlist")

        notes = {
            m: b
            for b in reversed(document.blocks)
            if b.kind is BlockKind.FOOTNOTE and (m := note_marker(b.text)) is not None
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

        return self._materialise(run, request, units)

    def _materialise(self, run: ParserRun, request: ChunkRequest, units: list[_Unit]) -> ChunkSet:
        raw_sha = self._registry.get_artifact(run.artifact_id).sha256
        lineage = {
            "source_variant_id": str(run.variant_id),
            "raw_sha256": raw_sha,
            "parser_id": run.parser_id,
            "parser_version": run.parser_version,
            "parser_config_hash": run.config_hash,
            "clean_sha256": run.clean_sha256,
            "chunk_config_hash": self._config.config_hash,
        }
        chunkset_id = content_id(
            "chunkset",
            {**lineage, "allowlisted_spans": _locator_json(request.allowlisted_spans)},
        )
        chunks: list[Chunk] = []
        for ordinal, unit in enumerate(units):
            chunk_id = content_id(
                "chunk",
                {
                    **lineage,
                    "ordinal": ordinal,
                    "locator_refs": _locator_json(unit.locators),
                    "header_context": unit.header_context,
                    "text": unit.text,
                },
            )
            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    chunkset_id=chunkset_id,
                    source_variant_id=run.variant_id,
                    text=unit.text,
                    locator_refs=unit.locators,
                    ordinal=ordinal,
                    block_ids=[b.block_id for b in unit.blocks],
                    text_sha256=sha256_hex(unit.text.encode("utf-8")),
                    header_context=unit.header_context,
                )
            )
        ordered = [c.chunk_id for c in chunks]
        for c in chunks:
            self._chunks[c.chunk_id] = c
        return ChunkSet(
            chunkset_id=chunkset_id,
            parser_run_id=run.parser_run_id,
            chunk_config_hash=self._config.config_hash,
            strategy=self._config.strategy,
            set_hash=sha256_hex(canonical_json(ordered)),
            ordered_chunk_ids=ordered,
        )
