"""V32-12 text normalization and the N-E2 semantic clean-content hash.

NFC is applied after the raw SHA/magic checks and before any derived hash. Its settings
are pinned in every adapter's ``parser_config_hash`` (and therefore in ``parser_run_id``);
``schema_version`` is not bumped for normalization changes.

``clean_sha256`` covers normalized content and structure only. Raw-bound provenance
(locators, ``capture_ref``, table geometry, table ids derived from page numbers) is
excluded: it lives in ``parser_run_id`` and in each block's typed locator instead.
"""

from __future__ import annotations

import unicodedata
from typing import Any

from sarag.contracts.ids import content_id
from sarag.domain.knowledge.footnotes import (
    NoteIndex,
    Site,
    cell_markers,
    index_blocks,
    table_site,
)
from sarag.domain.knowledge.models import CanonicalBlock, TableContextSpec
from sarag.domain.knowledge.ports import BlockDraft

TEXT_NORMALIZATION: dict[str, str] = {
    "form": "NFC",
    "normalizer_version": "1",
    "unicode_version": unicodedata.unidata_version,
}


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _nfc_tree(value: Any) -> Any:
    if isinstance(value, str):
        return nfc(value)
    if isinstance(value, list):
        return [_nfc_tree(v) for v in value]
    if isinstance(value, dict):
        return {k: _nfc_tree(v) for k, v in value.items()}
    return value


def normalize_draft(draft: BlockDraft) -> BlockDraft:
    """NFC every string of an adapter draft (text, cells, headers, section path)."""
    return BlockDraft.model_validate(_nfc_tree(draft.model_dump(mode="json", exclude_none=True)))


def _table_semantics(table: TableContextSpec, site: Site, notes: NoteIndex[int]) -> dict[str, Any]:
    def texts(paths: list[list[Any]] | None) -> list[list[str]] | None:
        return None if paths is None else [[h.text for h in path] for path in paths]

    markers = sorted({m for c in table.cells for m in cell_markers(c.text or "")})
    return {
        "grid": [table.grid_dimensions.rows, table.grid_dimensions.cols],
        "cells": [
            {
                "rc": [c.row_index, c.col_index, c.rowspan, c.colspan],
                "text": c.text,
                "col_headers": [h.text for h in c.col_header_refs],
                "row_headers": [h.text for h in c.row_header_refs],
            }
            for c in table.cells
        ],
        "column_header_paths": texts(table.column_header_paths),
        "row_header_paths": texts(table.row_header_paths),
        "merged": [
            [m.first_row, m.first_col, m.last_row, m.last_col] for m in table.merged_ranges or []
        ],
        # Note/exception linkage by marker -> ordinal of the note block (not its locator).
        "note_links": {m: notes.resolve(m, site).note for m in markers},
    }


def clean_content_hash(blocks: list[CanonicalBlock]) -> str:
    notes: NoteIndex[int] = index_blocks(((b.ordinal, b) for b in blocks), lambda p, _: p)
    payload = [
        {
            "kind": b.kind.value,
            "text": b.text,
            "section_path": b.section_path,
            "table": None
            if b.table_context is None
            else _table_semantics(b.table_context, table_site(b.ordinal, b.locator, b.text), notes),
        }
        for b in blocks
    ]
    return content_id("clean_document", payload)
