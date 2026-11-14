"""HTML adapter with structured tables (ADR-003). ``HtmlParserAdapter`` stays as it was.

Every table becomes either a TABLE block with its full grid (rowspan/colspan kept), or, for a
headerless two-column table, one ``key | value`` paragraph per row. Such a table has no header
row to attach, and inventing one would put a wrong column label on every value.

Header rows: ``<th>`` rows when the table has them; otherwise the first row, as the PDF adapter
assumes (``table_header_rows``). The inference is reported as WARN ``HTML_TABLE_HEADER_INFERRED``
because it is a heuristic: QA decides whether it is acceptable, the parser does not. A table
with an inconsistent grid keeps its slots as parsed so QA raises ``TABLE_GRID_INCONSISTENT``.

A first row that is plainly a record (a date in a column of dates, as in a timeline) is not used
as a header: that would label every later row with the first record's values. The table is
reported as headerless, so QA holds it until a person declares its structure.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

from sarag.contracts.ids import content_id
from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.footnotes import NOTE_RESOLVER_VERSION
from sarag.domain.knowledge.models import (
    BlockKind,
    CellRange,
    Finding,
    GridDimensions,
    HeaderRef,
    Severity,
    TableCellSpec,
    TableContextSpec,
)
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import BlockDraft, Extraction
from sarag.domain.knowledge.table_structure import (
    HEADERLESS_CODE,
    TableDeclaration,
    apply_declarations,
    declarations_digest,
    normalize_table,
)

from .html import HtmlParserAdapter, _injected, _Node, _removed, _text

PARSER_ID = "stdlib-html-structured-tables"
PARSER_VERSION = "3"  # root-tag chrome guard; extraction semantics changed

# Menu/footer filter, a testable rule (D-Gate C): site chrome is recognised by semantic tags,
# ARIA roles, or an exact class/id token. Content inside <main> or <article> is never removed,
# except an explicit <nav>. Tokens are whole words, so "menu" does not match "menus-of-study".
_CHROME_TAGS = {"nav", "footer", "aside"}
_CHROME_ROLES = {"navigation", "banner", "contentinfo", "search"}
_CHROME_TOKENS = {
    "menu",
    "navbar",
    "navigation",
    "nav",
    "breadcrumb",
    "breadcrumbs",
    "footer",
    "sidebar",
    "pswp",
    "modal",
}
_CONTENT_TAGS = {"main", "article"}
_TOKEN = re.compile(r"[a-z0-9]+")
# 01/2026, 15/5/2026, 11/2026-3/2027, 4-5/2027: a date needs a separator, so a column titled
# "2026" stays a header.
_DATE_CELL = re.compile(r"\d{1,4}(?:[/.\-]\d{1,4})+(?:\s*[-–]\s*\d{1,4}(?:[/.\-]\d{1,4})*)?")


def is_boilerplate(tag: str, attrs: dict[str, str], ancestors: tuple[str, ...]) -> bool:
    # Site themes may set `ast-no-sidebar` / `nav-dropdown` on <body> or <html>.
    # Neither structural root is site chrome: dropping either loses all source claims.
    if tag in {"html", "body"}:
        return False
    if tag == "nav":
        return True
    if _CONTENT_TAGS & set(ancestors) or tag in _CONTENT_TAGS:
        return False
    if tag in _CHROME_TAGS or tag == "header":
        return True
    if attrs.get("role", "").lower() in _CHROME_ROLES:
        return True
    words = f"{attrs.get('class', '')} {attrs.get('id', '')}".lower()
    return bool(_CHROME_TOKENS & set(_TOKEN.findall(words)))


def _rows(node: _Node, out: list[_Node] | None = None) -> list[_Node]:
    rows = [] if out is None else out
    for child in node.children:
        if isinstance(child, _Node):
            if child.tag == "tr":
                rows.append(child)
            elif child.tag in {"thead", "tbody", "tfoot"}:
                _rows(child, rows)
    return rows


def _first_row_is_record(cells: list[TableCellSpec], n_rows: int) -> bool:
    """True when a first-row cell is a date and most cells below it in that column are dates."""

    def is_date(cell: TableCellSpec) -> bool:
        return bool(_DATE_CELL.fullmatch((cell.text or "").strip()))

    for first in (c for c in cells if c.row_index == 0 and is_date(c)):
        below = [c for c in cells if c.col_index == first.col_index and c.row_index > 0]
        if n_rows > 2 and below and sum(map(is_date, below)) * 2 >= len(below):
            return True
    return False


def _span(cell: _Node, name: str) -> int:
    value = cell.attrs.get(name, "1").strip()
    return max(int(value), 1) if value.isdigit() else 1


class StructuredHtmlParserAdapter(HtmlParserAdapter):
    parser_id = PARSER_ID
    parser_version = PARSER_VERSION

    def __init__(self, declarations: Iterable[TableDeclaration] = ()) -> None:
        self._declarations = tuple(declarations)

    @property
    def config_hash(self) -> str:
        return content_id(
            "parser_config",
            {
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
                "options": {"declarations": declarations_digest(self._declarations)}
                if self._declarations
                else {},
                "note_resolver": NOTE_RESOLVER_VERSION,
                "text_normalization": TEXT_NORMALIZATION,
            },
        )

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        return apply_declarations(
            super().extract(data, capture_ref=capture_ref),
            self._declarations,
            raw_sha256=hashlib.sha256(data).hexdigest(),
            parser_id=self.parser_id,
            parser_version=self.parser_version,
        )

    def _is_boilerplate(self, node: _Node, ancestors: tuple[str, ...]) -> bool:
        return is_boilerplate(node.tag, node.attrs, ancestors)

    def _list_handled(
        self,
        node: _Node,
        path: str,
        sections: list[str],
        capture_ref: str,
        blocks: list[BlockDraft],
        findings: list[Finding],
    ) -> bool:
        """A blank list carries nothing to lose. A list whose text sits outside direct <li>
        children (<ul><ul>..., <ul><dl>...) is walked as a container, so the text is kept. A
        list that yields no text either way still reaches QA as EMPTY_LIST."""
        if not _text(node, path, capture_ref, []):
            return True
        stray = any(
            isinstance(c, _Node) and c.tag != "li" and _text(c, path, capture_ref, [])
            for c in node.children
        )
        if stray:
            self._walk(node, path, sections, capture_ref, blocks, findings)
        return stray

    def _table(
        self,
        node: _Node,
        path: str,
        sections: list[str],
        capture_ref: str,
        blocks: list[BlockDraft],
        findings: list[Finding],
    ) -> None:
        cells: list[TableCellSpec] = []
        is_th: dict[tuple[int, int], bool] = {}
        taken: set[tuple[int, int]] = set()
        row_nodes = _rows(node)
        for r, row in enumerate(row_nodes):
            c = 0
            counts: dict[str, int] = {}
            for child in row.children:
                if not isinstance(child, _Node) or child.tag not in {"td", "th"}:
                    continue
                counts[child.tag] = counts.get(child.tag, 0) + 1
                cell_path = f"{path}/tr[{r + 1}]/{child.tag}[{counts[child.tag]}]"
                if _injected(child):
                    findings.append(_removed(cell_path, capture_ref))
                    continue
                while (r, c) in taken:
                    c += 1
                rowspan, colspan = _span(child, "rowspan"), _span(child, "colspan")
                text = _text(child, cell_path, capture_ref, findings)
                cells.append(
                    TableCellSpec(
                        row_index=r, col_index=c, rowspan=rowspan, colspan=colspan, text=text
                    )
                )
                is_th[(r, c)] = child.tag == "th"
                taken |= {(y, x) for y in range(r, r + rowspan) for x in range(c, c + colspan)}
                c += colspan
        if not cells:
            return
        n_rows = max(c.row_index + c.rowspan for c in cells)
        n_cols = max(c.col_index + c.colspan for c in cells)
        has_th = any(is_th.values())

        if n_cols <= 2 and not has_th:
            for r in range(n_rows):
                parts = [c.text or "" for c in cells if c.row_index == r]
                self._emit(
                    BlockKind.PARAGRAPH,
                    " | ".join(p for p in parts if p),
                    f"{path}/tr[{r + 1}]",
                    sections,
                    capture_ref,
                    blocks,
                )
            return

        locator = HtmlLocator(element_path=path, capture_ref=capture_ref)
        if has_th:
            header_rows = 0
            while header_rows < n_rows and any(
                is_th.get((header_rows, c.col_index), False)
                for c in cells
                if c.row_index == header_rows
            ):
                header_rows += 1
        elif _first_row_is_record(cells, n_rows):
            header_rows = 0
            findings.append(
                Finding(
                    code=HEADERLESS_CODE,
                    severity=Severity.WARN,
                    message="table has no header: the first row is a record, not column names",
                    locator=locator,
                )
            )
        else:
            header_rows = 1
            findings.append(
                Finding(
                    code="HTML_TABLE_HEADER_INFERRED",
                    severity=Severity.WARN,
                    message="table has no <th>: the first row is assumed to be the header",
                    locator=locator,
                )
            )

        slot = {
            (y, x): cell
            for cell in cells
            for y in range(cell.row_index, cell.row_index + cell.rowspan)
            for x in range(cell.col_index, cell.col_index + cell.colspan)
        }

        def ref(cell: TableCellSpec) -> HeaderRef:
            return HeaderRef(
                row_index=cell.row_index, col_index=cell.col_index, text=cell.text or ""
            )

        col_paths = [
            list({id(s): ref(s) for y in range(header_rows) if (s := slot.get((y, x)))}.values())
            for x in range(n_cols)
        ]
        row_paths = [
            ([ref(s)] if y >= header_rows and (s := slot.get((y, 0))) else [])
            for y in range(n_rows)
        ]

        def dedupe(refs: list[HeaderRef]) -> list[HeaderRef]:
            return list({(h.row_index, h.col_index): h for h in refs}.values())

        enriched = []
        for cell in sorted(cells, key=lambda c: (c.row_index, c.col_index)):
            if cell.row_index < header_rows:
                enriched.append(cell)
                continue
            xs = range(cell.col_index, cell.col_index + cell.colspan)
            ys = range(cell.row_index, cell.row_index + cell.rowspan)
            enriched.append(
                cell.model_copy(
                    update={
                        "col_header_refs": dedupe([h for x in xs for h in col_paths[x]]),
                        "row_header_refs": []
                        if cell.col_index == 0
                        else dedupe([h for y in ys for h in row_paths[y]]),
                    }
                )
            )
        merged = [
            CellRange(
                first_row=c.row_index,
                first_col=c.col_index,
                last_row=c.row_index + c.rowspan - 1,
                last_col=c.col_index + c.colspan - 1,
            )
            for c in enriched
            if c.rowspan > 1 or c.colspan > 1
        ]
        context = TableContextSpec(
            table_id=path,
            origin_locator=locator,
            grid_dimensions=GridDimensions(rows=n_rows, cols=n_cols),
            cells=enriched,
            column_header_paths=col_paths,
            row_header_paths=row_paths,
            merged_ranges=merged,
        )
        lines = [
            " | ".join((slot[(y, x)].text or "") if (y, x) in slot else "" for x in range(n_cols))
            for y in range(n_rows)
        ]
        blocks.append(
            normalize_table(
                BlockDraft(
                    kind=BlockKind.TABLE,
                    text="\n".join(lines),
                    locator=locator,
                    section_path=list(sections) or None,
                    table_context=context,
                    merged_cells=merged,
                    header_lineage=[h for p in col_paths for h in p],
                ),
                header_rows,
                0,
            )
        )
