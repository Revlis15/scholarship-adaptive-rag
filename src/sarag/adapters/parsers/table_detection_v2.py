"""Detector v2, SHADOW ONLY (D672, ADR-004). Production QA does not import this module.

It runs the unchanged R3 detector on cleaned inputs and reports what it would flag, so both
detectors can be compared on the same pages. Three narrow rules, each measured by its own count:

- MARGIN_RAIL: a stack of tiny words forming a tall, narrow column at the outer edge of the page
  (a rotated running title). This is detected per page from the text itself; it is not a fixed
  crop, so a real table that reaches the margin keeps its words.
- LIST_MARKER: a bullet, or a number or letter followed by a sentence, is not a table column. A
  short value after "A." or "1." may be a real label column, so that line keeps its marker.
- DOT_LEADER: a table of contents is not a table. Leaders and rising numbers are not enough, since a
  price list has them too: the page must also carry its own contents heading. A contents page with
  no heading stays flagged, which is the safe direction for a rule that only removes findings.

Each rule must leave a real table flagged: see the controls in tests/test_codex_adversarial.py.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from sarag.adapters.parsers.pdf import _unverified_tables
from sarag.domain.knowledge.models import Finding

DETECTOR_ID = "r3-cleaned-inputs-v2-shadow"
_RAIL_WORD_CHARS = 3
_RAIL_MIN_WORDS = 8
_RAIL_MIN_HEIGHT_SHARE = 0.2
_RAIL_MAX_GAP_SHARE = 0.4  # letters of one rotated line nearly touch; table rows do not
_EDGE_SHARE = 0.12
_BULLET = re.compile(r"^[•\-–●▪■✓✔]$")
_ENUMERATOR = re.compile(r"^\(?[0-9a-zA-Z]{1,3}[.)]$")
_SENTENCE_WORDS = 5
_LEADER = re.compile(r"\.{5,}\s*(\d{1,3}|[ivxlc]{1,6})\s*$", re.IGNORECASE)
_CONTENTS_MIN_LINES = 3
_CONTENTS_HEADINGS = frozenset({"contents", "table of contents", "mục lục", "목차", "目次", "目录"})


@dataclass
class ShadowResult:
    findings: list[Finding]
    removed: dict[str, int] = field(default_factory=dict)


def margin_rail_words(
    words: list[dict[str, Any]], page_width: float, page_height: float
) -> list[dict[str, Any]]:
    """Words of a rotated running title: a tall stack of tiny words sharing one narrow x band
    at the outer edge. A word elsewhere on the same line, or in the band but longer, stays."""
    bands: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for word in words:
        at_edge = word["x1"] <= page_width * _EDGE_SHARE or word["x0"] >= page_width * (
            1 - _EDGE_SHARE
        )
        if at_edge and len(word["text"]) <= _RAIL_WORD_CHARS:
            bands.setdefault((round(word["x0"] / 2), round(word["x1"] / 2)), []).append(word)
    rail: list[dict[str, Any]] = []
    for stack in bands.values():
        height = max(w["bottom"] for w in stack) - min(w["top"] for w in stack)
        if len(stack) < _RAIL_MIN_WORDS or height < page_height * _RAIL_MIN_HEIGHT_SHARE:
            continue
        if any(any(ch.isdigit() for ch in w["text"]) for w in stack):
            continue  # a column of numbers at the edge is table data
        ordered = sorted(stack, key=lambda w: w["top"])
        heights = sorted(w["bottom"] - w["top"] for w in ordered)
        gaps = sorted(b["top"] - a["bottom"] for a, b in pairwise(ordered))
        if gaps[len(gaps) // 2] <= heights[len(heights) // 2] * _RAIL_MAX_GAP_SHARE:
            rail += stack
    return rail


def _is_contents_heading(text: str) -> bool:
    return unicodedata.normalize("NFC", text).strip(" :.\t").casefold() in _CONTENTS_HEADINGS


def _contents_lines(lines: list[dict[str, Any]]) -> set[int]:
    leaders = [(line, m.group(1)) for line in lines if (m := _LEADER.search(line["text"]))]
    if len(leaders) < _CONTENTS_MIN_LINES:
        return set()
    numbers = [int(value) for _, value in leaders if value.isdigit()]
    if any(a > b for a, b in pairwise(numbers)):
        return set()
    if not any(_is_contents_heading(line["text"]) for line in lines):
        return set()
    return {id(line) for line, _ in leaders}


def _line_words(line: dict[str, Any], words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mid = (line["top"] + line["bottom"]) / 2
    return sorted((w for w in words if w["top"] <= mid <= w["bottom"]), key=lambda w: w["x0"])


def detect_shadow(
    page_no: int,
    lines: list[dict[str, Any]],
    words: list[dict[str, Any]],
    notes: set[str],
    page_width: float,
    page_height: float,
) -> ShadowResult:
    rail = margin_rail_words(words, page_width, page_height)
    rail_ids = {id(w) for w in rail}
    kept_words = [w for w in words if id(w) not in rail_ids]
    removed = {"MARGIN_RAIL": len(rail), "LIST_MARKER": 0, "DOT_LEADER": 0}

    contents = _contents_lines(lines)
    kept_lines = []
    for line in lines:
        if id(line) in contents:
            removed["DOT_LEADER"] += 1
            continue
        if _line_words(line, kept_words):
            kept_lines.append(line)
    marker_ids = set()
    for line in kept_lines:
        in_line = _line_words(line, kept_words)
        if in_line and (
            _BULLET.match(in_line[0]["text"])
            or (_ENUMERATOR.match(in_line[0]["text"]) and len(in_line) > _SENTENCE_WORDS)
        ):
            marker_ids.add(id(in_line[0]))
            removed["LIST_MARKER"] += 1
    final_words = [w for w in kept_words if id(w) not in marker_ids]
    return ShadowResult(_unverified_tables(page_no, kept_lines, final_words, notes), removed)
