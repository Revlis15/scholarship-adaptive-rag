"""PR #2 review D561 (HEAD 343466b): B3 partial exclusions, B3/RB2 HUMAN_REVIEW, RB1 binding.

Written before the fix; every negative case must fail closed (no excluded or unadjudicated
content in any chunk).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from conftest import EVIDENCE, REVIEWER, ingest
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import new_uuid4
from sarag.contracts.locators import BBox, HtmlLocator, PdfLocator, TypedLocator
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import BuildMode, Chunk, ChunkConfig, ChunkRequest
from sarag.domain.knowledge.assessment import InMemoryQAAssessmentRepository, QAAssessmentService
from sarag.domain.knowledge.models import (
    AssessorKind,
    BlockKind,
    Finding,
    ParseQA,
    PermittedExclusion,
    QAAssessment,
    QAProfile,
    Severity,
)
from sarag.domain.knowledge.pipeline import IngestionResult


def _chunks(chunker: StructureAwareChunker, run_id: str, spans: list[TypedLocator]) -> list[Chunk]:
    cs = chunker.chunk(
        ChunkRequest(
            parser_run_id=run_id,
            config_hash=chunker.config_hash,
            allowlisted_spans=spans,
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )
    return [chunker.get_chunk(i) for i in cs.chunk_ids]


def _no_leak(chunker: StructureAwareChunker, result: IngestionResult, secret: str) -> None:
    """Fail-closed property: either PC07 holds, or no chunk field carries the excluded text."""
    try:
        chunks = _chunks(chunker, result.run.parser_run_id, list(result.document.locators))
    except ContractError as exc:
        assert exc.code is ErrorCode.QUALITY_HOLD
        return
    for ch in chunks:
        assert secret not in ch.text and secret not in (ch.header_context or "")


# B3_PARTIAL: exclusion locator strictly inside a larger, unsplittable block ------------------
def _exclusion_gate(
    c: Container, result: IngestionResult, finding: Finding
) -> tuple[StructureAwareChunker, QAAssessmentService]:
    """AUTOMATED path: a registered active profile documents the exclusion (no human review).
    The case's own profile exclusions are kept so the run is otherwise indexable."""
    case = next(k for k in c.cases if k.variant_id == str(result.run.source_variant_id))
    profile = QAProfile(
        profile_id="SYN_PARTIAL_EXCLUSION",
        profile_version="1",
        permitted_exclusions=[
            *c.qa_profiles[case.qa_profile].permitted_exclusions,
            PermittedExclusion(
                finding_code=finding.code, reason="synthetic exclusion", excluded_from_index=True
            ),
        ],
    )
    service = QAAssessmentService(
        c.runs,
        InMemoryQAAssessmentRepository(),
        [profile],
        {result.run.source_variant_id: (profile.profile_id, profile.profile_version)},
    )
    findings = [*result.qa.findings, finding]
    status = "WARN" if any(f.severity is Severity.WARN for f in findings) else "PASS"
    service.record(
        result.run.parser_run_id,
        profile,
        ParseQA(status=status, findings=findings, critical_omissions=[]),
    )
    return StructureAwareChunker(c.runs, c.registry, ChunkConfig(), service), service


@pytest.mark.contract("REVIEW-B3", "V32-07", "PC07")
def test_html_exclusion_inside_a_list_block_does_not_leak(container: Container) -> None:
    result = ingest(container, "t32_lists_complete")
    lists = [b for b in result.document.blocks if b.kind is BlockKind.LIST]
    target = lists[1].locator  # "Hồ sơ cần nộp"; li[2] = "Thư giới thiệu"
    assert isinstance(target, HtmlLocator)
    finding = Finding(
        code="SYN_SENSITIVE_SPAN",
        severity=Severity.WARN,
        message="one list item must not be indexed",
        locator=target.model_copy(update={"element_path": target.element_path + "/li[2]"}),
    )
    chunker, _ = _exclusion_gate(container, result, finding)
    _no_leak(chunker, result, "Thư giới thiệu")
    with pytest.raises(ContractError) as exc:  # cannot be removed exactly -> fail closed
        _chunks(chunker, result.run.parser_run_id, list(result.document.locators))
    assert exc.value.code is ErrorCode.QUALITY_HOLD


@pytest.mark.contract("REVIEW-B3", "V32-07", "PC07")
@pytest.mark.parametrize("shape", ["cell_inside_table", "box_straddling_table_edge"])
def test_pdf_sub_bbox_exclusion_does_not_leak(container: Container, shape: str) -> None:
    result = ingest(container, "t06_table_ok")
    [table] = [b for b in result.document.blocks if b.kind is BlockKind.TABLE]
    assert table.table_geometry is not None and table.table_context is not None
    cell = next(x for x in table.table_context.cells if x.row_index == 2 and x.col_index == 1)
    box = table.table_geometry.cell_bbox(cell.row_index, cell.col_index, cell.rowspan, cell.colspan)
    if shape == "box_straddling_table_edge":
        outer = table.table_geometry.cell_bbox(0, 0, 1, 1)
        box = BBox(x0=max(0.0, outer.x0 - 20), top=box.top, x1=box.x1, bottom=box.bottom)
    finding = Finding(
        code="SYN_SENSITIVE_SPAN",
        severity=Severity.WARN,
        message="one table region must not be indexed",
        locator=PdfLocator(page=table.table_geometry.page, bbox=box),
    )
    chunker, _ = _exclusion_gate(container, result, finding)
    secret = cell.text or ""
    assert secret
    _no_leak(chunker, result, secret)
    with pytest.raises(ContractError) as exc:
        _chunks(chunker, result.run.parser_run_id, list(result.document.locators))
    assert exc.value.code is ErrorCode.QUALITY_HOLD


@pytest.mark.contract("REVIEW-B3", "T32", "PC07")
def test_parser_removed_nested_content_stays_indexable(container: Container) -> None:
    """Control: the parser's own INJECTED_CONTENT_REMOVED findings mark content that is
    already absent from the block, so the containing paragraph stays indexable."""
    result = ingest(container, "b1_nested_injection")
    assert result.indexable
    texts = [
        ch.text
        for ch in _chunks(
            container.chunker, result.run.parser_run_id, list(result.document.locators)
        )
    ]
    assert any("Hồ sơ gồm bảng điểm" in t for t in texts)


@pytest.mark.contract("REVIEW-B3", "V32-07", "PC07")
def test_forged_removal_finding_is_not_trusted(container: Container) -> None:
    """A removal-coded finding that the extraction did not emit is not 'already removed'."""
    result = ingest(container, "t32_lists_complete")
    lists = [b for b in result.document.blocks if b.kind is BlockKind.LIST]
    target = lists[1].locator
    assert isinstance(target, HtmlLocator)
    forged = Finding(
        code="INJECTED_CONTENT_REMOVED",
        severity=Severity.WARN,
        message="claims removal of real content",
        locator=target.model_copy(update={"element_path": target.element_path + "/li[2]"}),
    )
    chunker, _ = _exclusion_gate(container, result, forged)
    with pytest.raises(ContractError) as exc:
        _chunks(chunker, result.run.parser_run_id, list(result.document.locators))
    assert exc.value.code is ErrorCode.QUALITY_HOLD


# B3_HUMAN / RB2: HUMAN_REVIEW authority, evidence and adjudication ---------------------------
def _human(
    c: Container,
    result: IngestionResult,
    qa: ParseQA,
    *,
    reviewer: str = REVIEWER,
    evidence: str = "evidence://synthetic/review-1",
    evidence_sha: str | None = None,
    exclusions: list[PermittedExclusion] | None = None,
    profile_id: str | None = None,
) -> QAAssessment:
    case = next(k for k in c.cases if k.variant_id == str(result.run.source_variant_id))
    profile = c.qa_profiles[profile_id or case.qa_profile]
    return c.assessments.record(
        result.run.parser_run_id,
        profile,
        qa,
        assessor_kind=AssessorKind.HUMAN_REVIEW,
        permitted_exclusions=exclusions,
        reviewer_ref=reviewer,
        evidence_ref=evidence,
        evidence_sha256=evidence_sha or EVIDENCE.get(evidence, "f" * 64),
    )


def _held_after(c: Container, result: IngestionResult) -> None:
    with pytest.raises(ContractError) as exc:
        _chunks(c.chunker, result.run.parser_run_id, list(result.document.locators))
    assert exc.value.code is ErrorCode.QUALITY_HOLD


def _pass_keeping(result: IngestionResult) -> ParseQA:
    return ParseQA(status="PASS", findings=result.qa.findings, critical_omissions=[])


@pytest.mark.contract("REVIEW-B3H", "RB2", "V32-05")
def test_forged_reviewer_cannot_lift_a_hold(container: Container) -> None:
    result = ingest(container, "r3_unruled_table")
    with pytest.raises(ContractError) as exc:
        _human(container, result, _pass_keeping(result), reviewer="anyone-at-all")
    assert exc.value.code is ErrorCode.AUTH_DENIED
    _held_after(container, result)


@pytest.mark.contract("REVIEW-B3H", "RB2", "V32-05")
def test_fabricated_evidence_is_rejected(reviewed: Container) -> None:
    result = ingest(reviewed, "r3_unruled_table")
    [critical] = [f for f in result.qa.findings if f.severity is Severity.CRITICAL]
    valid_otherwise = [
        PermittedExclusion(
            finding_code=critical.code,
            locator=critical.locator,
            reason="synthetic false positive",
            excluded_from_index=False,
        )
    ]  # everything but the evidence is acceptable, so only the digest check can reject
    for ref, sha in (
        ("evidence://synthetic/review-1", "9" * 64),  # known ref, wrong digest
        ("evidence://synthetic/never-registered", "1" * 64),
    ):
        with pytest.raises(ContractError) as exc:
            _human(
                reviewed,
                result,
                _pass_keeping(result),
                evidence=ref,
                evidence_sha=sha,
                exclusions=valid_otherwise,
            )
        assert exc.value.code is ErrorCode.INPUT_INVALID
    _held_after(reviewed, result)


@pytest.mark.contract("REVIEW-B3H", "RB2", "V32-05", "V32-07")
def test_human_pass_over_unadjudicated_critical_is_rejected(reviewed: Container) -> None:
    result = ingest(reviewed, "r3_unruled_table")
    with pytest.raises(ContractError) as exc:
        _human(reviewed, result, _pass_keeping(result))  # no adjudication of the CRITICAL
    assert exc.value.code is ErrorCode.INPUT_INVALID
    _held_after(reviewed, result)


@pytest.mark.contract("REVIEW-B3H", "RB2", "V32-05")
def test_human_pass_with_critical_omissions_is_rejected(reviewed: Container) -> None:
    result = ingest(reviewed, "r3_unruled_table")
    [critical] = [f for f in result.qa.findings if f.severity is Severity.CRITICAL]
    adjudication = PermittedExclusion(
        finding_code=critical.code,
        locator=critical.locator,
        reason="synthetic false positive",
        excluded_from_index=False,
    )
    qa = ParseQA(
        status="PASS", findings=result.qa.findings, critical_omissions=result.qa.critical_omissions
    )
    with pytest.raises(ContractError) as exc:
        _human(reviewed, result, qa, exclusions=[adjudication])
    assert exc.value.code is ErrorCode.INPUT_INVALID
    _held_after(reviewed, result)


@pytest.mark.contract("REVIEW-B3H", "RB2", "V32-05")
def test_human_review_cannot_drop_findings(reviewed: Container) -> None:
    result = ingest(reviewed, "r3_unruled_table")
    with pytest.raises(ContractError) as exc:
        _human(reviewed, result, ParseQA(status="PASS", findings=[], critical_omissions=[]))
    assert exc.value.code is ErrorCode.INPUT_INVALID
    _held_after(reviewed, result)


@pytest.mark.contract("REVIEW-B3H", "RB2", "V32-05")
@pytest.mark.parametrize("case", ["t06_table_missing_note", "t32_lists_missing_one"])
def test_real_content_loss_cannot_be_adjudicated_by_qa_review(
    reviewed: Container, case: str
) -> None:
    """Material loss (missing note, missing list) needs a new extraction (V32-05), not a QA
    revision, even with an authorized reviewer, valid evidence and exact adjudications."""
    result = ingest(reviewed, case)
    criticals = [f for f in result.qa.findings if f.severity is Severity.CRITICAL]
    assert criticals
    adjudications = [
        PermittedExclusion(
            finding_code=f.code,
            locator=f.locator,
            reason="reviewer says acceptable",
            excluded_from_index=False,
        )
        for f in criticals
    ]
    with pytest.raises(ContractError) as exc:
        _human(reviewed, result, _pass_keeping(result), exclusions=adjudications)
    assert exc.value.code is ErrorCode.INPUT_INVALID
    _held_after(reviewed, result)


@pytest.mark.contract("REVIEW-B3H", "RB2")
def test_human_exclusion_must_be_scoped_to_a_located_finding(reviewed: Container) -> None:
    result = ingest(reviewed, "t32_lists_complete")
    blanket = PermittedExclusion(
        finding_code="LIST_COUNT_BELOW_CAPTURE", reason="blanket", excluded_from_index=False
    )
    qa = ParseQA(status="WARN", findings=result.qa.findings, critical_omissions=[])
    # The profile exclusion keeps the parser WARN covered (B4 gate), so only scope can fail.
    profile = reviewed.qa_profiles["SYN_HTML_LISTS_V1"]
    with pytest.raises(ContractError) as exc:
        _human(reviewed, result, qa, exclusions=[*profile.permitted_exclusions, blanket])
    assert exc.value.code is ErrorCode.INPUT_INVALID


@pytest.mark.contract("REVIEW-B3H", "RB1", "RB2")
def test_human_review_under_a_non_active_profile_is_rejected(reviewed: Container) -> None:
    result = ingest(reviewed, "r3_unruled_table")
    [critical] = [f for f in result.qa.findings if f.severity is Severity.CRITICAL]
    adjudication = PermittedExclusion(
        finding_code=critical.code,
        locator=critical.locator,
        reason="synthetic false positive",
        excluded_from_index=False,
    )  # valid under the active profile; only the profile choice is wrong
    with pytest.raises(ContractError) as exc:
        _human(
            reviewed,
            result,
            _pass_keeping(result),
            profile_id="SYN_BASIC_V1",
            exclusions=[adjudication],
        )
    assert exc.value.code is ErrorCode.INPUT_INVALID
    _held_after(reviewed, result)


@pytest.mark.contract("REVIEW-B3H", "V32-07")
def test_pass_with_uncovered_critical_never_allows_indexing() -> None:
    critical = Finding(code="UNVERIFIED_TABLE_STRUCTURE", severity=Severity.CRITICAL, message="x")
    stored = QAAssessment(
        qa_assessment_id=new_uuid4(),
        parser_run_id="a" * 64,
        qa_profile_id="P",
        qa_profile_version="1",
        assessment_revision=2,
        submission_key="b" * 64,
        status="PASS",
        findings=[critical],
        critical_omissions=[],
        assessor_kind=AssessorKind.HUMAN_REVIEW,
        assessed_at=datetime.now(UTC),
        reviewer_ref=REVIEWER,
        evidence_ref="evidence://synthetic/review-1",
        evidence_sha256="1" * 64,
    )
    assert not stored.allows_indexing
    omitted = stored.model_copy(update={"findings": [], "critical_omissions": ["X: lost"]})
    assert not omitted.allows_indexing


@pytest.mark.contract("REVIEW-B3H", "T-D1-b", "V32-05", "RB2")
def test_authorized_adjudication_of_a_heuristic_false_positive_is_indexable(
    reviewed: Container,
) -> None:
    """Positive path: an authorized reviewer with registered evidence adjudicates the one
    heuristic CRITICAL (R3, measured FP rate) at its exact locator."""
    result = ingest(reviewed, "r3_unruled_table")
    [critical] = [f for f in result.qa.findings if f.severity is Severity.CRITICAL]
    assert critical.code == "UNVERIFIED_TABLE_STRUCTURE" and critical.locator is not None
    review = _human(
        reviewed,
        result,
        _pass_keeping(result),
        exclusions=[
            PermittedExclusion(
                finding_code=critical.code,
                locator=critical.locator,
                reason="synthetic: reviewer documents a false positive",
                excluded_from_index=False,
            )
        ],
    )
    assert review.assessment_revision == 2 and review.allows_indexing
    assert _chunks(reviewed.chunker, result.run.parser_run_id, list(result.document.locators))


# RB1: the active profile is server-bound; unbound variants hold --------------------------------
@pytest.mark.contract("RB1", "V32-07")
def test_unbound_variant_has_no_effective_assessment(container: Container) -> None:
    result = ingest(container, "t06_table_ok")
    profile = container.qa_profiles["SYN_PDF_TABLE_V1"]
    service = QAAssessmentService(container.runs, InMemoryQAAssessmentRepository(), [profile], {})
    service.record(result.run.parser_run_id, profile, result.qa)
    assert service.effective(result.run.parser_run_id) is None
    chunker = StructureAwareChunker(container.runs, container.registry, ChunkConfig(), service)
    with pytest.raises(ContractError) as exc:
        _chunks(chunker, result.run.parser_run_id, list(result.document.locators))
    assert exc.value.code is ErrorCode.QUALITY_HOLD
