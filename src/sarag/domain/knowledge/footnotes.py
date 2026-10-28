"""Note/exception marker convention shared by parsers, QA and the chunker.

A table cell references a note with ``(n)`` or ``*``; the note block starts with the same marker.
"""

from __future__ import annotations

import re

_CELL_MARKER = re.compile(r"\(\d+\)|\*+")
_NOTE_START = re.compile(r"^\s*(\(\d+\)|\*+)\s+\S")


def cell_markers(text: str) -> list[str]:
    return sorted(set(_CELL_MARKER.findall(text)))


def note_marker(text: str) -> str | None:
    match = _NOTE_START.match(text)
    return match.group(1) if match else None
