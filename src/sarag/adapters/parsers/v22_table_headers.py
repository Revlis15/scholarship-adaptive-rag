"""Source-bound technical header proofs for three C2 V2.2 RAW layouts.

These are not TableDeclaration approvals and confer no C1/C3 source admission.
An inferred-header WARN is removed only when its *exact original table* has
the reviewed semantic row layout. Every unrelated finding is retained.
Publisher drift (including a single changed column) returns WARN/HOLD.
"""

from __future__ import annotations

import json
from collections.abc import Iterable

from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.ports import Extraction

from .ctsv_json import CtsvScholarshipJsonParserAdapter
from .html import _Node, _text, _TreeBuilder
from .html_tables import _rows
from .hust_article import HustNewsAuditedHtmlParserAdapter, _original_path


def _all_tables(node: _Node) -> Iterable[_Node]:
    for child in node.children:
        if isinstance(child, _Node):
            if child.tag == "table":
                yield child
            yield from _all_tables(child)


def _clean(value: str) -> str:
    return " ".join(value.split())


def _row_cells(node: _Node) -> list[_Node]:
    return [
        child
        for child in node.children
        if isinstance(child, _Node) and child.tag in {"td", "th"}
    ]


def _has_bold(node: _Node) -> bool:
    return any(
        isinstance(child, _Node)
        and (child.tag in {"strong", "b"} or _has_bold(child))
        for child in node.children
    )


def _header_proof(
    extraction: Extraction,
    html: str,
    *,
    capture_ref: str,
    headers: tuple[str, ...],
    row_labels: tuple[str, ...] = (),
    bold_columns: tuple[int, ...] = (),
    locator_prefix: str = "",
) -> Extraction:
    tree = _TreeBuilder()
    tree.feed(html)
    tree.close()
    matches: list[str] = []
    for table in _all_tables(tree.root):
        rows = _rows(table)
        if len(rows) < 2:
            continue
        cells = [_row_cells(row) for row in rows]
        if any(len(row) != len(headers) for row in cells):
            continue
        if any(
            c.attrs.get("rowspan", "1") != "1" or c.attrs.get("colspan", "1") != "1"
            for row in cells
            for c in row
        ):
            continue
        labels = tuple(_clean(_text(c, "", capture_ref, [])) for c in cells[0])
        if labels != headers:
            continue
        if row_labels and tuple(
            _clean(_text(row[0], "", capture_ref, [])) for row in cells[1:]
        ) != row_labels:
            continue
        if not all(_has_bold(cells[0][col]) for col in bold_columns):
            continue
        matches.append(locator_prefix + _original_path(table))
    if len(matches) != 1:
        return extraction
    source_path = matches[0]
    flagged = [
        finding
        for finding in extraction.findings
        if finding.code == "HTML_TABLE_HEADER_INFERRED"
        and isinstance(finding.locator, HtmlLocator)
        and finding.locator.capture_ref == capture_ref
        and finding.locator.element_path == source_path
    ]
    # One and only one inferred finding at this original-source table.
    if len(flagged) != 1:
        return extraction
    return extraction.model_copy(
        update={
            "findings": [finding for finding in extraction.findings if finding is not flagged[0]]
        }
    )


class RuseMobilityTableHtmlParserAdapter(HustNewsAuditedHtmlParserAdapter):
    """Ruse's four actual column labels are plain TD, not HTML TH."""

    parser_id = "hust-ruse-ka1-2026-header-proved-html"
    parser_version = "1"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        result = super().extract(data, capture_ref=capture_ref)
        return _header_proof(
            result,
            data.decode("utf-8-sig"),
            capture_ref=capture_ref,
            headers=("Mobility", "Period", "Scholarship", "Number"),
        )


class _CtsvHeaderProvedParser(CtsvScholarshipJsonParserAdapter):
    expected_headers: tuple[str, ...]
    expected_row_labels: tuple[str, ...] = ()
    header_bold_columns: tuple[int, ...] = ()

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        result = super().extract(data, capture_ref=capture_ref)
        record = json.loads(data.decode("utf-8-sig"))
        content = record["ScholarshipInfo"]["Content"]
        if not isinstance(content, str):
            return result
        # Same structural wrapper as the CTSV JSON adapter: no invented DOM.
        html = "<!doctype html><html><body><article>" + content + "</article></body></html>"
        return _header_proof(
            result,
            html,
            capture_ref=capture_ref,
            headers=self.expected_headers,
            row_labels=self.expected_row_labels,
            bold_columns=self.header_bold_columns,
            locator_prefix="/ScholarshipInfo/Content",
        )


class Gamuda2026TableJsonParserAdapter(_CtsvHeaderProvedParser):
    parser_id = "hust-ctsv-gamuda-2026-header-proved-json"
    parser_version = "1"
    expected_headers = ("Vòng", "Nội dung xét tuyển", "Thời gian dự kiến")
    expected_row_labels = ("Vòng 1", "Vòng 2", "Vòng 3", "Vòng 4", "Vòng 5")
    header_bold_columns = (0, 1, 2)


class Goertek2027TableJsonParserAdapter(_CtsvHeaderProvedParser):
    parser_id = "hust-ctsv-goertek-2027-header-proved-json"
    parser_version = "1"
    expected_headers = (
        "Thời gian",
        "Tháng 05 /2026~Tháng 1/2027",
        "Tháng 2~Tháng 6/2027",
    )
    expected_row_labels = ("Nội dung đào tạo", "Địa điểm", "Chế độ phúc lợi")
    header_bold_columns = (1, 2)
