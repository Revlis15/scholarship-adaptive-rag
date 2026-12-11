"""Opt-in structural view over approved Gold locator envelopes."""

from __future__ import annotations

import re
from typing import Any

from sarag.adapters.parsers.gold_json import GoldJsonImporter
from sarag.contracts.ids import content_id

_HEADING = re.compile(r"h([1-6])\Z")
_HTML_TABLE = re.compile(r"(?P<table>/[^\s]+/table(?:\[\d+\])?)/(?:[^/]+/)*tr(?:\[\d+\])?\Z")
UNKNOWN_SECTION = "section:UNKNOWN"


def _row_group(locator: Any, ordinal: int) -> str:
    if isinstance(locator, dict):
        page, table = locator.get("page"), locator.get("table")
        if type(page) is int and page > 0 and type(table) is int and table >= 0:
            return f"pdf-table:{page}:{table}"
    elif isinstance(locator, str) and (match := _HTML_TABLE.fullmatch(locator)):
        return "html-table:" + match["table"]
    return f"row:UNKNOWN:{ordinal}"


def map_section_paths(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Use explicit heading kinds and proven table ancestry, preserving source envelopes."""
    hierarchy: list[tuple[int, str]] = []
    mapped = []
    for segment in segments:
        anchor = segment["locator"]
        ordinal = anchor["block_ordinal"]
        kind = segment["kind"]
        heading = _HEADING.fullmatch(kind)
        if heading and segment["text"].strip():
            level = int(heading[1])
            while hierarchy and hierarchy[-1][0] >= level:
                hierarchy.pop()
            hierarchy.append((level, f"h{level}:{ordinal}"))
        path = [key for _, key in hierarchy] or [UNKNOWN_SECTION]
        if kind == "tr":
            path.append(_row_group(anchor["locator"], ordinal))
        elif kind == "table":
            path.append(f"table-block:{ordinal}")
        mapped.append({**segment, "section_path": path})
    return mapped


class GoldStructuralJsonImporter(GoldJsonImporter):
    """Distinct signed parser key for section-aware research. Default Gold stays v2."""

    parser_id = "scholarlens-gold-json-structure"
    parser_version = "2"

    @property
    def config_hash(self) -> str:
        return content_id(
            "pipeline_parser_config",
            {"base_gold_config": super().config_hash, "section_mapping": "explicit-level-table-scope-v2"},
        )

    def import_segments(self, data: bytes, document_id: str) -> list[dict[str, Any]]:
        return map_section_paths(super().import_segments(data, document_id))
