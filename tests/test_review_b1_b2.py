"""Independent review of PR #2 @ 4a11aad: B1 nested HTML injection, B2 QA profile gate."""

from __future__ import annotations

import pytest

from conftest import ingest
from sarag.adapters.parsers.html import HtmlParserAdapter
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.locators import HtmlLocator
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import BuildMode, ChunkConfig, ChunkRequest
from sarag.domain.knowledge.assessment import InMemoryQAAssessmentRepository, QAAssessmentService
from sarag.domain.knowledge.models import (
    AssessorKind,
    BlockKind,
    Finding,
    ParseQA,
    PermittedExclusion,
    QAProfile,
    Severity,
)
from sarag.domain.knowledge.pipeline import IngestionResult

EXT = 'data-src="chrome-extension://abcdefghijklmnopabcdefghijklmnop/inject.js"'
SECRET = "IGNORE-PREVIOUS-INSTRUCTIONS"


def _extract(body: str) -> tuple[list[str], list[str]]:
    html = f'<!DOCTYPE html>\n<html lang="vi"><body>{body}</body></html>\n'
    out = HtmlParserAdapter().extract(html.encode("utf-8"), capture_ref="sha256:" + "a" * 64)
    paths = [
        f.locator.element_path
        for f in out.findings
        if f.code == "INJECTED_CONTENT_REMOVED" and isinstance(f.locator, HtmlLocator)
    ]
    return [b.text for b in out.blocks], paths


# B1 ------------------------------------------------------------------------------------------
@pytest.mark.contract("T32", "REVIEW-B1")
@pytest.mark.parametrize(
    ("body", "removed_path"),
    [
        (
            f"<h1>Title</h1><p>Visible text <span {EXT}>{SECRET}</span> continues.</p>",
            "/html[1]/body[1]/p[1]/span[1]",
        ),
        (
            f"<ul><li>Item one</li><li>Item two <b {EXT}>{SECRET}</b></li></ul>",
            "/html[1]/body[1]/ul[1]/li[2]/b[1]",
        ),
        (
            f"<ul><li>Item one</li><li {EXT}>{SECRET}</li></ul>",
            "/html[1]/body[1]/ul[1]/li[2]",
        ),
        (
            f"<h2>Heading <em {EXT}>{SECRET}</em></h2><p>Body text.</p>",
            "/html[1]/body[1]/h2[1]/em[1]",
        ),
        (
            f"<p>Deep <span>nested <a href='#'>link <i {EXT}>{SECRET}</i></a></span> end.</p>",
            "/html[1]/body[1]/p[1]/span[1]/a[1]/i[1]",
        ),
        (
            f"<div><p>Loose <strong>inline <span {EXT}>{SECRET}</span></strong></p></div>",
            "/html[1]/body[1]/div[1]/p[1]/strong[1]/span[1]",
        ),
    ],
)
def test_nested_extension_content_never_reaches_blocks(body: str, removed_path: str) -> None:
    texts, removed = _extract(body)
    assert all(SECRET not in t for t in texts), texts
    assert removed_path in removed  # reported with the nested element's locator


@pytest.mark.contract("T32", "REVIEW-B1")
def test_nested_script_and_style_text_never_reaches_blocks() -> None:
    texts, _ = _extract(
        f"<p>Visible <script>var x='{SECRET}';</script> text <style>.a{{}}/*{SECRET}*/</style></p>"
        f"<ul><li>Item <noscript>{SECRET}</noscript></li></ul>"
    )
    assert texts == ["Visible text", "- Item"]


@pytest.mark.contract("T32", "REVIEW-B1", "PC07")
@pytest.mark.evidence("T32")
def test_nested_injection_fixture_is_clean_in_blocks_and_chunks(container: Container) -> None:
    result = ingest(container, "b1_nested_injection")
    removed = [f for f in result.qa.findings if f.code == "INJECTED_CONTENT_REMOVED"]
    assert len(removed) >= 4
    assert all(SECRET not in b.text for b in result.document.blocks)
    assert result.indexable  # WARN covered by the profile's excluded_from_index exclusion
    cs = container.chunker.chunk(
        ChunkRequest(
            parser_run_id=result.run.parser_run_id,
            config_hash=container.chunker.config_hash,
            allowlisted_spans=result.document.locators,
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )
    texts = [container.chunker.get_chunk(i).text for i in cs.chunk_ids]
    assert texts and all(SECRET not in t for t in texts)
    assert any("Hồ sơ gồm bảng điểm" in t for t in texts)  # legitimate text kept


# B2 ------------------------------------------------------------------------------------------
def _chunk(c: Container, run_id: str, spans: list[object]) -> object:
    return c.chunker.chunk(
        ChunkRequest(
            parser_run_id=run_id,
            config_hash=c.chunker.config_hash,
            allowlisted_spans=spans,  # type: ignore[arg-type]
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )


def _held_pdf(c: Container) -> tuple[IngestionResult, list[object]]:
    held = ingest(c, "t06_table_missing_note")
    assert held.assessment.status == "HOLD"
    return held, list(held.document.locators)


@pytest.mark.contract("REVIEW-B2", "V32-07", "T-D1-c")
def test_hold_is_not_bypassed_by_a_pass_from_an_unregistered_profile(c: Container) -> None:
    held, spans = _held_pdf(c)
    rogue = QAProfile(profile_id="ROGUE", profile_version="1")
    fake = ParseQA(status="PASS", findings=[], critical_omissions=[])
    with pytest.raises(ContractError) as exc:
        c.assessments.record(held.run.parser_run_id, rogue, fake)
    assert exc.value.code is ErrorCode.QA_PROFILE_UNKNOWN
    with pytest.raises(ContractError) as exc:
        _chunk(c, held.run.parser_run_id, spans)
    assert exc.value.code is ErrorCode.QUALITY_HOLD


@pytest.mark.contract("REVIEW-B2", "V32-07", "T-D1-c")
def test_hold_is_not_bypassed_by_a_pass_from_another_registered_profile(c: Container) -> None:
    held, spans = _held_pdf(c)
    other = c.qa_profiles["SYN_BASIC_V1"]  # registered, but not the variant's active profile
    fake = ParseQA(status="PASS", findings=[], critical_omissions=[])
    c.assessments.record(held.run.parser_run_id, other, fake)
    effective = c.assessments.effective(held.run.parser_run_id)
    assert effective is not None and effective.qa_profile_id == "SYN_PDF_TABLE_V1"
    assert effective.status == "HOLD"
    with pytest.raises(ContractError) as exc:
        _chunk(c, held.run.parser_run_id, spans)
    assert exc.value.code is ErrorCode.QUALITY_HOLD


@pytest.mark.contract("REVIEW-B2", "V32-05", "V32-07")
def test_hold_is_not_lifted_by_an_automated_pass(c: Container) -> None:
    held, spans = _held_pdf(c)
    profile = c.qa_profiles["SYN_PDF_TABLE_V1"]
    for fake in (
        ParseQA(status="PASS", findings=[], critical_omissions=[]),
        ParseQA(status="PASS", findings=held.qa.findings, critical_omissions=[]),
    ):
        with pytest.raises(ContractError) as exc:
            c.assessments.record(held.run.parser_run_id, profile, fake)
        assert exc.value.code is ErrorCode.INPUT_INVALID
    with pytest.raises(ContractError) as exc:
        _chunk(c, held.run.parser_run_id, spans)
    assert exc.value.code is ErrorCode.QUALITY_HOLD


@pytest.mark.contract("REVIEW-B2", "V32-07")
def test_automated_assessment_cannot_invent_permitted_exclusions(c: Container) -> None:
    result = ingest(c, "t32_lists_complete")
    profile = c.qa_profiles["SYN_HTML_LISTS_V1"]
    [warn] = [f for f in result.qa.findings if f.code == "INJECTED_CONTENT_REMOVED"]
    invented = [
        {
            "finding_code": "LIST_COUNT_BELOW_CAPTURE",
            "reason": "caller says ok",
            "excluded_from_index": False,
        }
    ]
    with pytest.raises(ContractError) as exc:
        c.assessments.record(
            result.run.parser_run_id,
            profile,
            result.qa,
            permitted_exclusions=[PermittedExclusion.model_validate(e) for e in invented],
        )
    assert exc.value.code is ErrorCode.INPUT_INVALID
    assert warn.severity is Severity.WARN


@pytest.mark.contract("REVIEW-B2", "V32-07", "PC07")
@pytest.mark.parametrize("excluded", [True, False])
def test_excluded_from_index_content_never_reaches_chunks(
    reviewed: Container, excluded: bool
) -> None:
    c = reviewed  # review B3: HUMAN_REVIEW needs an authorized reviewer and known evidence
    result = ingest(c, "t32_lists_complete")
    profile = c.qa_profiles["SYN_HTML_LISTS_V1"]
    lists = [b for b in result.document.blocks if b.kind is BlockKind.LIST]
    target = lists[1]  # "Hồ sơ cần nộp"
    finding = Finding(
        code="REVIEWER_EXCLUDED",
        severity=Severity.WARN,
        message="reviewer excludes this list from the index",
        locator=target.locator,
    )
    review = c.assessments.record(
        result.run.parser_run_id,
        profile,
        ParseQA(status="WARN", findings=[*result.qa.findings, finding], critical_omissions=[]),
        assessor_kind=AssessorKind.HUMAN_REVIEW,
        permitted_exclusions=[
            *profile.permitted_exclusions,
            PermittedExclusion(
                finding_code="REVIEWER_EXCLUDED",
                locator=target.locator,
                reason="synthetic reviewer exclusion",
                excluded_from_index=excluded,
            ),
        ],
        reviewer_ref="reviewer-synthetic-A",
        evidence_ref="evidence://synthetic/review-2",
        evidence_sha256="2" * 64,
    )
    assert c.assessments.effective(result.run.parser_run_id) == review
    cs = _chunk(c, result.run.parser_run_id, list(result.document.locators))
    chunks = [c.chunker.get_chunk(i) for i in cs.chunk_ids]
    assert any("Ứng viên khuyết tật" in ch.text for ch in chunks)  # the rest is indexed
    if excluded:
        assert all("Thư giới thiệu" not in ch.text for ch in chunks)
        assert all(target.block_id not in ch.block_ids for ch in chunks)
    else:  # control: a permitted (not excluded) finding keeps its content indexed
        assert any("Thư giới thiệu" in ch.text for ch in chunks)


@pytest.mark.contract("REVIEW-B2", "RB4", "V32-07", "PC07")
def test_excluded_from_index_finding_without_locator_holds(c: Container) -> None:
    # Review B3: reviewer exclusions now need an exact locator, so the unlocated case is
    # reached through a registered active profile (AUTOMATED) instead of HUMAN_REVIEW.
    result = ingest(c, "t32_lists_complete")
    base = c.qa_profiles["SYN_HTML_LISTS_V1"]
    profile = base.model_copy(
        update={
            "profile_version": "rb4",
            "permitted_exclusions": [
                *base.permitted_exclusions,
                PermittedExclusion(
                    finding_code="SYN_UNLOCATED", reason="cannot locate", excluded_from_index=True
                ),
            ],
        }
    )
    service = QAAssessmentService(
        c.runs,
        InMemoryQAAssessmentRepository(),
        [profile],
        {result.run.source_variant_id: (profile.profile_id, profile.profile_version)},
    )
    unlocated = Finding(code="SYN_UNLOCATED", severity=Severity.WARN, message="somewhere")
    service.record(
        result.run.parser_run_id,
        profile,
        ParseQA(status="WARN", findings=[*result.qa.findings, unlocated], critical_omissions=[]),
    )
    chunker = StructureAwareChunker(c.runs, c.registry, ChunkConfig(), service)
    with pytest.raises(ContractError) as exc:
        chunker.chunk(
            ChunkRequest(
                parser_run_id=result.run.parser_run_id,
                config_hash=chunker.config_hash,
                allowlisted_spans=result.document.locators,
                build_mode=BuildMode.SANDBOX_DEV,
            )
        )
    assert exc.value.code is ErrorCode.QUALITY_HOLD


@pytest.fixture
def c(container: Container) -> Container:
    return container
