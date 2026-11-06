"""PC06 SourceQuality.assess: deterministic technical checks; never a source approval."""

from __future__ import annotations

from collections.abc import Iterable

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.knowledge.footnotes import (
    NoteIndex,
    NoteLinkStatus,
    cell_markers,
    index_blocks,
    table_site,
)
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalBlock,
    CanonicalDocument,
    Finding,
    ParseQA,
    QAProfile,
    Severity,
    TableContextSpec,
)
from sarag.domain.source.models import SourceScope, SourceVariant


def _critical(code: str, message: str, block: CanonicalBlock) -> Finding:
    return Finding(code=code, severity=Severity.CRITICAL, message=message, locator=block.locator)


def _grid_findings(table: TableContextSpec, block: CanonicalBlock) -> list[Finding]:
    rows, cols = table.grid_dimensions.rows, table.grid_dimensions.cols
    covered = [[0] * cols for _ in range(rows)]
    for cell in table.cells:
        for r in range(cell.row_index, cell.row_index + cell.rowspan):
            for c in range(cell.col_index, cell.col_index + cell.colspan):
                if r >= rows or c >= cols:
                    return [_critical("TABLE_GRID_INCONSISTENT", "cell outside grid", block)]
                covered[r][c] += 1
    if any(n != 1 for row in covered for n in row):
        return [_critical("TABLE_GRID_INCONSISTENT", "grid slots not covered exactly once", block)]
    return []


def _header_findings(table: TableContextSpec, block: CanonicalBlock) -> list[Finding]:
    findings: list[Finding] = []
    header_rows = {r.row_index for path in table.column_header_paths or [] for r in path}
    header_cols = {r.col_index for path in table.row_header_paths or [] for r in path}
    for cell in table.cells:
        if cell.row_index in header_rows or cell.col_index in header_cols:
            continue
        where = f"cell r{cell.row_index}c{cell.col_index}"
        if not any(h.text.strip() for h in cell.col_header_refs):
            findings.append(
                _critical("TABLE_CELL_WITHOUT_HEADER", f"{where} has no column header", block)
            )
        if table.row_header_paths is not None and not any(
            h.text.strip() for h in cell.row_header_refs
        ):
            findings.append(
                _critical("ROW_GROUP_LABEL_MISSING", f"{where} has no row-group label", block)
            )
    return findings


def note_index(blocks: list[CanonicalBlock]) -> NoteIndex[CanonicalBlock]:
    return index_blocks(((b.ordinal, b) for b in blocks), lambda _, block: block)


def _note_findings(
    table: TableContextSpec,
    block: CanonicalBlock,
    notes: NoteIndex[CanonicalBlock],
) -> list[Finding]:
    findings: list[Finding] = []
    refs = table.footnote_refs or []
    site = table_site(block.ordinal, block.locator, block.text)
    for cell in table.cells:
        conflict = notes.multiplication_conflict(cell.text or "", site)
        if conflict is not None:
            findings.append(
                _critical(
                    "UNRESOLVED_FOOTNOTE_MARKER",
                    f"marker * in cell r{cell.row_index}c{cell.col_index} "
                    f"may be a multiplication or a note ({conflict.evidence()})",
                    block,
                )
            )
        for marker in cell_markers(cell.text or ""):
            link = notes.resolve(marker, site)
            if (
                link.status is not NoteLinkStatus.RESOLVED
                or link.note is None
                or link.note.locator not in refs
            ):
                findings.append(
                    _critical(
                        "UNRESOLVED_FOOTNOTE_MARKER",
                        f"marker {marker} in cell r{cell.row_index}c{cell.col_index} "
                        "has no linked note/exception"
                        + (f" ({link.evidence()})" if link.candidates else ""),
                        block,
                    )
                )
    return findings


class SourceQualityService:
    def __init__(self, profiles: Iterable[QAProfile]) -> None:
        self._profiles = {(p.profile_id, p.profile_version): p for p in profiles}

    def assess(
        self,
        document: CanonicalDocument,
        variant: SourceVariant,
        scope: SourceScope,
        profile: QAProfile,
    ) -> ParseQA:
        if self._profiles.get((profile.profile_id, profile.profile_version)) != profile:
            raise ContractError(
                ErrorCode.QA_PROFILE_UNKNOWN,
                "QA profile is not registered",
                {"profile_id": profile.profile_id, "profile_version": profile.profile_version},
            )
        if scope.source_variant_id != variant.source_variant_id:
            raise ContractError(
                ErrorCode.INPUT_INVALID,
                "scope does not belong to the assessed variant",
                {"scope_id": str(scope.scope_id)},
            )

        findings = list(document.warnings)
        blocks = document.blocks
        if sum(1 for b in blocks if b.text.strip()) < profile.min_blocks:
            findings.append(
                Finding(
                    code="INSUFFICIENT_CONTENT",
                    severity=Severity.CRITICAL,
                    message=f"fewer than {profile.min_blocks} text-bearing blocks",
                )
            )

        notes = note_index(blocks)

        for b in blocks:
            if b.kind is BlockKind.TABLE:
                if b.table_context is None:
                    findings.append(
                        _critical("TABLE_CONTEXT_MISSING", "table flattened without context", b)
                    )
                    continue
                findings += _grid_findings(b.table_context, b)
                if profile.require_table_header_lineage:
                    findings += _header_findings(b.table_context, b)
                if profile.require_footnote_resolution:
                    findings += _note_findings(b.table_context, b, notes)
            if b.kind is BlockKind.LIST and not b.text.strip():
                findings.append(_critical("EMPTY_LIST", "list block without items", b))

        if profile.expected_list_count is not None:
            lists = sum(1 for b in blocks if b.kind is BlockKind.LIST and b.text.strip())
            if lists < profile.expected_list_count:
                findings.append(
                    Finding(
                        code="LIST_COUNT_BELOW_CAPTURE",
                        severity=Severity.CRITICAL,
                        message=f"{lists} lists extracted, capture expects "
                        f"{profile.expected_list_count}",
                    )
                )

        if profile.expected_table_count is not None:
            tables = sum(1 for b in blocks if b.kind is BlockKind.TABLE)
            if tables < profile.expected_table_count:
                findings.append(
                    Finding(
                        code="TABLE_COUNT_BELOW_CAPTURE",
                        severity=Severity.CRITICAL,
                        message=f"{tables} tables extracted, capture expects "
                        f"{profile.expected_table_count}",
                    )
                )

        critical = [f for f in findings if f.severity is Severity.CRITICAL]
        if critical:
            status = "HOLD"
        elif any(f.severity is Severity.WARN for f in findings):
            status = "WARN"
        else:
            status = "PASS"
        return ParseQA(
            status=status,
            findings=findings,
            critical_omissions=[f"{f.code}: {f.message}" for f in critical],
        )
