"""Note/exception marker convention shared by parsers, QA and the chunker.

A table cell references a note with ``(n)`` or ``*``; the note block starts with the same marker.

An asterisk reads as multiplication only with evidence on both sides: an amount with its currency
before it ("500 EUR/tháng * 04 tháng") and a count with its time unit after it. Anything else stays
a marker. Text alone cannot settle it when a ``*`` note also follows the table: that case is
reported as a conflict (``NoteIndex.multiplication_conflict``) and QA holds the table.

A marker links to a note only when the link can be checked. Sharing a marker is not evidence.

- Same page: the note is the only one with this marker after the table and before the next table,
  it overlaps the table's columns and it is in the same section. A ``(n)`` paragraph may also be
  numbered text, so it needs more: it must not be part of a numbered run on that page, and either
  the marker stands alone in its cell (a notes column) or another marker of this table has its note
  right next to this one.
- Another page: the note after the last fragment of a table that continues on the next page, or the
  document's sole note with that marker on the very next page. Fragments repeat the first row and
  the same horizontal extent, in one section, with nothing between them. Anything observable that
  says otherwise refuses the link: text under the table on its own page, a heading or a list before
  the note, a numbered run around the note, another section.
  A marker standing alone in its cell may do this without more (T36). A marker attached to a value
  also needs both sides to carry the same explicit section: "only note on the next page" is no
  evidence for such a marker.

Everything else is UNRESOLVED or AMBIGUOUS: the text stays where it is, nothing is attached, and QA
holds the table.

Known limit, an owner decision (T36): a stand-alone marker with no section information has the same
shape whether the note belongs to it or not. See RIR_CORRECTIVE_PASS_REPORT.md.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sarag.domain.knowledge.models import BlockKind

# Part of the parser fingerprint: a change in what links to what changes canonical content, so it
# must change ``parser_run_id`` (V32-02/05, RIR-03). Raise it with any change to resolution here.
NOTE_RESOLVER_VERSION = "2"
_CURRENCY = r"(?:EUR|USD|VND|VNĐ|JPY|GBP|CHF|TWD|KRW|€|\$)"
_COUNT_UNIT = r"(?:tháng|năm|tuần|ngày|kỳ|học kỳ|months?|years?|weeks?|days?|semesters?|terms?)"
_MULTIPLICATION = re.compile(
    rf"(?<=\d)(\s?{_CURRENCY}(?:/\w+)?)\s\*\s(?=\d+\s{_COUNT_UNIT}(?:\W|$))", re.IGNORECASE
)
_CELL_MARKER = re.compile(r"\(\d+\)|\*+")
_NOTE_START = re.compile(r"^\s*(\(\d+\)|\*+)\s+\S")
_NUMBERED = re.compile(r"\((\d+)\)")
_CELL_BREAK = re.compile(r"\n| \| ")
_SAME_EDGE_PT = 2.0


def cell_markers(text: str) -> list[str]:
    return sorted(set(_CELL_MARKER.findall(_MULTIPLICATION.sub(r"\1 ", text))))


def note_marker(text: str) -> str | None:
    match = _NOTE_START.match(text)
    return match.group(1) if match else None


class NoteLinkStatus(StrEnum):
    RESOLVED = "RESOLVED"
    UNRESOLVED = "UNRESOLVED"  # no note on the table's page has this marker
    AMBIGUOUS = "AMBIGUOUS"  # a note exists, but nothing shows it belongs to this table


@dataclass(frozen=True)
class Site:
    """Where a block sits: its position in document order, its page and its horizontal extent."""

    position: int
    page: int | None
    x0: float | None = None
    x1: float | None = None
    first_row: str | None = None  # tables only: a fragment on the next page repeats it
    section: tuple[str, ...] | None = None
    markers: frozenset[str] = frozenset()  # tables only: every marker in its cells
    alone: frozenset[str] = frozenset()  # tables only: markers that are the whole text of a cell


def _section(path: Iterable[str] | None) -> tuple[str, ...] | None:
    return tuple(path) if path else None


def site_of(position: int, locator: Any, section: Iterable[str] | None = None) -> Site:
    bbox = getattr(locator, "bbox", None)
    return Site(
        position,
        getattr(locator, "page", None),
        getattr(bbox, "x0", None),
        getattr(bbox, "x1", None),
        section=_section(section),
    )


def table_site(
    position: int, locator: Any, text: str, section: Iterable[str] | None = None
) -> Site:
    bbox = getattr(locator, "bbox", None)
    cells = [piece.strip() for piece in _CELL_BREAK.split(text)]
    return Site(
        position,
        getattr(locator, "page", None),
        getattr(bbox, "x0", None),
        getattr(bbox, "x1", None),
        first_row=text.split("\n", 1)[0].strip() or None,
        section=_section(section),
        markers=frozenset(m for cell in cells for m in cell_markers(cell)),
        alone=frozenset(cell for cell in cells if _CELL_MARKER.fullmatch(cell)),
    )


def _same_column(a: Site, b: Site) -> bool:
    if a.x0 is None or a.x1 is None or b.x0 is None or b.x1 is None:
        return True
    return a.x0 < b.x1 and b.x0 < a.x1


def _same_extent(a: Site, b: Site) -> bool:
    if a.x0 is None or a.x1 is None or b.x0 is None or b.x1 is None:
        return False
    return abs(a.x0 - b.x0) <= _SAME_EDGE_PT and abs(a.x1 - b.x1) <= _SAME_EDGE_PT


@dataclass(frozen=True)
class NoteResolution[T]:
    marker: str
    status: NoteLinkStatus
    note: T | None
    candidates: tuple[Site, ...]
    reason: str

    def evidence(self) -> str:
        where = ", ".join(f"p{c.page}#{c.position}" for c in self.candidates) or "none"
        return f"{self.status.value}: {self.reason}; candidates {where}"


class NoteIndex[T]:
    """Every note of a document with every table position, so a link can be checked. ``others``
    holds the positions of the remaining text blocks: a table with text after it does not simply
    run on to the next page. ``barriers`` are the headings and lists among them, and ``pages``
    says where each of the others is."""

    def __init__(
        self,
        notes: Iterable[tuple[str, Site, T]],
        tables: Iterable[Site],
        others: Iterable[int] = (),
        barriers: Iterable[int] = (),
        pages: Mapping[int, int | None] | None = None,
    ) -> None:
        self._notes = list(notes)
        self._tables = sorted(tables, key=lambda t: t.position)
        self._by_position = {t.position: t for t in self._tables}
        self._others = frozenset(others)
        self._barriers = frozenset(barriers)
        self._pages = dict(pages or {})

    def with_marker(self, marker: str) -> list[T]:
        return [n[2] for n in self._notes if n[0] == marker]

    def _carried_over(
        self, same: list[tuple[str, Site, T]], table: Site
    ) -> tuple[str, Site, T] | None:
        if len(same) != 1 or table.page is None:
            return None
        note = same[0]
        if (
            note[1].page != table.page + 1
            or note[1].position <= table.position
            or note[1].section != table.section
            or not _same_column(table, note[1])
        ):
            return None
        between = any(table.position < t.position < note[1].position for t in self._tables)
        if between or self._closed_before(table, note[1]):
            return None
        return note

    def _closed_before(self, table: Site, note: Site) -> bool:
        """Something that can be read in the document says the table ended before this note."""
        if any(table.position < p < note.position for p in self._barriers):
            return True
        if any(
            p > table.position and self._pages.get(p) == table.page and p != note.position
            for p in self._others
        ):
            return True  # text under the table on its own page: it does not run on
        found = _NUMBERED.fullmatch(self._marker_at(note))
        return found is not None and self._run_on_page(int(found.group(1)), note, table)

    def _marker_at(self, site: Site) -> str:
        return next((n[0] for n in self._notes if n[1].position == site.position), "")

    def _run_on_page(self, number: int, note: Site, table: Site) -> bool:
        """The note has neighbours that number it, and the table does not use them."""
        for marker, site, _ in self._notes:
            found = _NUMBERED.fullmatch(marker)
            if (
                found is None
                or site.page != note.page
                or site.section != note.section
                or marker in table.markers
            ):
                continue
            other = int(found.group(1))
            if (other < number and site.position < note.position) or (
                other == number + 1 and site.position > note.position
            ):
                return True
        return False

    def _continues(self, current: Site, following: Site) -> bool:
        return (
            current.page is not None
            and following.page == current.page + 1
            and following.first_row is not None
            and following.first_row == current.first_row
            and following.section == current.section
            and _same_extent(current, following)
            and not any(current.position < p < following.position for p in self._others)
        )

    def _last_fragment(self, table: Site) -> Site:
        """The last page of a table repeated on consecutive pages (T36)."""
        current = table
        for following in self._tables:
            if following.position <= current.position:
                continue
            if not self._continues(current, following):
                break
            current = following
        return current

    def _in_numbered_run(self, number: int, table: Site, origin: Site) -> bool:
        """(1) above the table, or a (n+1) below it that the table never uses: numbered text."""
        # Numbering in another section is another list (RIR-01).
        page = [
            n for n in self._notes if n[1].page == table.page and n[1].section == origin.section
        ]
        for marker, site, _ in page:
            found = _NUMBERED.fullmatch(marker)
            if found is None:
                continue
            other = int(found.group(1))
            if other < number and site.position < origin.position:
                return True
            if (
                other == number + 1
                and site.position > table.position
                and marker not in origin.markers | table.markers
            ):
                return True
        return False

    def _has_neighbouring_note(self, marker: str, note: Site, table: Site, origin: Site) -> bool:
        used = (origin.markers | table.markers) - {marker}
        return any(
            n[0] in used and n[1].page == note.page and abs(n[1].position - note.position) == 1
            for n in self._notes
        )

    def _doubt_about_numbered(
        self, marker: str, note: Site, table: Site, origin: Site
    ) -> str | None:
        found = _NUMBERED.fullmatch(marker)
        if found is None:
            return None
        if self._in_numbered_run(int(found.group(1)), table, origin):
            return "the note is part of a numbered run on this page"
        if marker in origin.alone | table.alone or self._has_neighbouring_note(
            marker, note, table, origin
        ):
            return None
        return "a numbered paragraph, with nothing else tying it to this table"

    def resolve(self, marker: str, table: Site) -> NoteResolution[T]:
        origin = self._by_position.get(table.position, table)
        table = origin
        same = [n for n in self._notes if n[0] == marker]
        everywhere = tuple(n[1] for n in same)
        if not same:
            return NoteResolution(
                marker, NoteLinkStatus.UNRESOLVED, None, (), "no note has this marker"
            )
        # Positions alone are too weak for an attached marker: it needs an explicit section too.
        cross_page = marker in origin.alone or origin.section is not None
        if cross_page and not [n for n in same if n[1].page == table.page]:
            table = self._last_fragment(table)
        on_page = [n for n in same if n[1].page == table.page]
        if not on_page:
            carried = self._carried_over(same, table) if cross_page else None
            if carried is not None:
                return NoteResolution(
                    marker,
                    NoteLinkStatus.RESOLVED,
                    carried[2],
                    (carried[1],),
                    "the sole note with this marker follows on the next page",
                )
            return NoteResolution(
                marker,
                NoteLinkStatus.UNRESOLVED,
                None,
                everywhere,
                "no note with this marker can be tied to this page",
            )
        following = [
            t.position for t in self._tables if t.page == table.page and t.position > table.position
        ]
        limit = min(following) if following else None
        region = [
            n
            for n in on_page
            if n[1].position > table.position and (limit is None or n[1].position < limit)
        ]
        here = tuple(n[1] for n in on_page)
        if len(region) > 1:
            return NoteResolution(
                marker, NoteLinkStatus.AMBIGUOUS, None, here, "several notes follow this table"
            )
        if not region:
            return NoteResolution(
                marker,
                NoteLinkStatus.AMBIGUOUS,
                None,
                here,
                "the note is before this table or beyond another table",
            )
        note = region[0][1]
        doubt = None if _same_column(table, note) else "the note is in another column"
        if doubt is None and any(table.position < p < note.position for p in self._barriers):
            doubt = "a heading or a list separates the note from this table"
        if doubt is None and note.section != table.section:
            doubt = "the note is in another section"
        if doubt is None:
            doubt = self._doubt_about_numbered(marker, note, table, origin)
        if doubt is not None:
            return NoteResolution(marker, NoteLinkStatus.AMBIGUOUS, None, here, doubt)
        return NoteResolution(
            marker,
            NoteLinkStatus.RESOLVED,
            region[0][2],
            (note,),
            "the note follows this table",
        )

    def multiplication_conflict(self, cell_text: str, table: Site) -> NoteResolution[T] | None:
        """IR-05: the cell reads as a multiplication, yet a ``*`` note follows the table. The text
        cannot tell which it is, so neither reading is taken. A cell with its own real marker has
        already explained the note."""
        if _MULTIPLICATION.search(cell_text) is None or "*" in cell_markers(cell_text):
            return None
        origin = self._by_position.get(table.position, table)
        link = self.resolve("*", origin)
        follows = [
            c for c in link.candidates if c.page == origin.page and c.position > origin.position
        ]
        if not follows or link.status is NoteLinkStatus.UNRESOLVED:
            # RIR-06: the same doubt when the note would be carried over to the next page.
            same = [n for n in self._notes if n[0] == "*"]
            last = self._last_fragment(origin)
            carried = self._carried_over(same, last)
            follows = [carried[1]] if carried is not None else []
            if last is not origin and not follows:
                follows = [
                    n[1]
                    for n in same
                    if n[1].page == last.page
                    and n[1].position > last.position
                    and n[1].section == last.section
                    and not any(last.position < p < n[1].position for p in self._barriers)
                ]
        if not follows:
            return None
        return NoteResolution(
            "*",
            NoteLinkStatus.AMBIGUOUS,
            None,
            tuple(follows),
            "this reads as a multiplication, but a note with this marker follows the table",
        )


def index_blocks[T](
    blocks: Iterable[tuple[int, Any]],
    payload: Callable[[int, Any], T],
    note_allowed: Callable[[Any], bool] | None = None,
) -> NoteIndex[T]:
    """The one way to build the index, so the parser, QA and the chunker read a document alike.
    ``blocks`` pairs each block or draft with its position in document order."""
    notes: list[tuple[str, Site, T]] = []
    tables: list[Site] = []
    others: list[int] = []
    barriers: list[int] = []
    pages: dict[int, int | None] = {}
    for position, block in blocks:
        if block.kind is BlockKind.TABLE:
            tables.append(table_site(position, block.locator, block.text, block.section_path))
            continue
        # A page number at the foot of a page does not separate two fragments of a table.
        if not block.text.strip().isdigit():
            others.append(position)
            pages[position] = getattr(block.locator, "page", None)
            if block.kind in (BlockKind.HEADING, BlockKind.LIST):
                barriers.append(position)
        if block.kind is BlockKind.FOOTNOTE and (note_allowed is None or note_allowed(block)):
            marker = note_marker(block.text)
            if marker is not None:
                site = site_of(position, block.locator, block.section_path)
                notes.append((marker, site, payload(position, block)))
    return NoteIndex(notes, tables, others, barriers, pages)
