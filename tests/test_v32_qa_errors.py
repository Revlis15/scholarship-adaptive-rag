"""SC34 QA assessments and the V3.2 PC05/PC07 error mapping
(V32-05/07/08/09/10; D1, D2, O4, O6, O-11, N5, N6, N7, R2)."""

from __future__ import annotations

import json
import threading
from uuid import UUID

import pytest

from conftest import EVIDENCE, REVIEWER, case_of, ingest, make_parser
from sarag.app import cli
from sarag.app.bootstrap import Container
from sarag.app.errors import IncidentLog, public_envelope
from sarag.contracts.errors import (
    ContractError,
    ErrorCode,
    IllegalTransitionError,
)
from sarag.contracts.ids import new_uuid4
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import BuildMode, ChunkConfig, ChunkRequest
from sarag.domain.knowledge.assessment import InMemoryQAAssessmentRepository, QAAssessmentService
from sarag.domain.knowledge.models import (
    AssessorKind,
    ExtractionState,
    ParseQA,
    ParseRequest,
    PermittedExclusion,
    Severity,
)
from test_v32_attempts import FlakyHtml


def _chunk(c: Container, run_id: str, spans: list[object] | None = None) -> object:
    return c.chunker.chunk(
        ChunkRequest(
            parser_run_id=run_id,
            config_hash=c.chunker.config_hash,
            allowlisted_spans=spans,  # type: ignore[arg-type]
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )


def _pass(qa_like: ParseQA) -> ParseQA:
    return ParseQA(status="PASS", findings=qa_like.findings, critical_omissions=[])


# D1 / O6 --------------------------------------------------------------------------------------
@pytest.mark.contract("T-D1-b", "T-D1-c", "V32-05", "V32-07", "O6")
def test_qa_only_review_adds_a_revision_and_never_touches_the_extraction(
    reviewed: Container,
) -> None:
    # Review B3: this used a PASS over the real lost note of t06_table_missing_note with
    # unverified reviewer strings. Material loss now needs a new extraction; a QA-only review
    # is shown on the R3 heuristic CRITICAL, adjudicated at its exact locator by an
    # authorized reviewer with registered evidence.
    container = reviewed
    held = ingest(container, "r3_unruled_table")
    profile = container.qa_profiles["SYN_PDF_TABLE_V1"]
    before_run = container.runs.get(held.run.parser_run_id).model_dump(mode="json")
    before_doc = container.runs.document(held.run.parser_run_id)
    with pytest.raises(ContractError) as exc:
        _chunk(container, held.run.parser_run_id, held.document.locators)
    assert exc.value.code is ErrorCode.QUALITY_HOLD

    [critical] = [f for f in held.qa.findings if f.severity is Severity.CRITICAL]
    review = container.assessments.record(
        held.run.parser_run_id,
        profile,
        _pass(held.qa),
        assessor_kind=AssessorKind.HUMAN_REVIEW,
        permitted_exclusions=[
            PermittedExclusion(
                finding_code=critical.code,
                locator=critical.locator,
                reason="synthetic: reviewer documents a false positive",
                excluded_from_index=False,
            )
        ],
        reviewer_ref=REVIEWER,
        evidence_ref="evidence://synthetic/review-1",
        evidence_sha256=EVIDENCE["evidence://synthetic/review-1"],
    )
    assert review.assessment_revision == 2 and review.status == "PASS"
    assert review.qa_assessment_id != held.assessment.qa_assessment_id
    assert review.supersedes_qa_assessment_id == held.assessment.qa_assessment_id
    assert container.runs.get(held.run.parser_run_id).model_dump(mode="json") == before_run
    assert container.runs.document(held.run.parser_run_id) == before_doc
    assert _chunk(container, held.run.parser_run_id, held.document.locators).chunk_ids


@pytest.mark.contract("T-D1-c", "V32-07")
def test_warn_without_permitted_exclusions_is_treated_as_hold(container: Container) -> None:
    result = ingest(container, "t32_lists_complete")
    # Review B2: the no-exclusion profile must be registered and be the variant's active
    # profile (an unregistered profile is now QA_PROFILE_UNKNOWN, a non-active one is ignored).
    no_exclusion = container.qa_profiles["SYN_HTML_LISTS_V1"].model_copy(
        update={"permitted_exclusions": [], "profile_version": "test-no-exclusions"}
    )
    service = QAAssessmentService(
        container.runs,
        InMemoryQAAssessmentRepository(),
        [no_exclusion],
        {result.run.source_variant_id: ("SYN_HTML_LISTS_V1", "test-no-exclusions")},
    )
    chunker = StructureAwareChunker(container.runs, container.registry, ChunkConfig(), service)
    warn = service.record(result.run.parser_run_id, no_exclusion, result.qa)
    assert warn.status == "WARN" and not warn.allows_indexing
    assert service.effective(result.run.parser_run_id) == warn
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


@pytest.mark.contract("T-D1-d", "V32-07", "N4")
def test_crash_between_extraction_and_qa_recovers_without_re_extraction(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = container.quality.assess

    def crash(*args: object, **kwargs: object) -> ParseQA:
        raise RuntimeError("worker died after extraction")

    monkeypatch.setattr(container.quality, "assess", crash)
    with pytest.raises(RuntimeError):
        ingest(container, "t06_table_ok")
    [run] = container.runs.all()
    assert run.extraction_state is ExtractionState.EXTRACTED
    assert container.assessments.effective(run.parser_run_id) is None
    monkeypatch.setattr(container.quality, "assess", real)
    result = ingest(container, "t06_table_ok")
    assert result.run.parser_run_id == run.parser_run_id and result.indexable
    assert len(container.runs.attempts(run.parser_run_id)) == 1  # never re-extracted


@pytest.mark.contract("T-O6-a", "O6")
def test_submission_key_dedups_and_revisions_are_strictly_sequential(
    container: Container,
) -> None:
    result = ingest(container, "t06_table_ok")
    profile = container.qa_profiles["SYN_PDF_TABLE_V1"]
    out: list[object] = []
    threads = [
        threading.Thread(
            target=lambda: out.append(
                container.assessments.record(result.run.parser_run_id, profile, result.qa)
            )
        )
        for _ in range(6)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(a == result.assessment for a in out)  # identical submission -> same record
    held = ParseQA(status="HOLD", findings=result.qa.findings, critical_omissions=["X: test"])
    second = container.assessments.record(result.run.parser_run_id, profile, held)
    third = container.assessments.record(result.run.parser_run_id, profile, result.qa)
    assert [result.assessment.assessment_revision, second.assessment_revision] == [1, 2]
    assert third == result.assessment  # resubmitting an old payload does not rewind history
    with pytest.raises(ContractError) as exc:
        container.assessments.record(
            result.run.parser_run_id,
            profile,
            held,
            assessor_kind=AssessorKind.HUMAN_REVIEW,
            reviewer_ref="reviewer-synthetic-A",
        )  # HUMAN_REVIEW without evidence_ref / evidence_sha256
    assert exc.value.code is ErrorCode.INPUT_INVALID


# PC07 mapping (D2, R2, N6, O-11) ------------------------------------------------------------
@pytest.mark.contract("T-R2-a", "D2", "V32-09")
def test_pc07_on_failed_extraction_is_parse_failed(container: Container) -> None:
    with pytest.raises(ContractError):
        ingest(container, "t05_truncated")
    [run] = container.runs.all()
    with pytest.raises(ContractError) as exc:
        _chunk(
            container,
            run.parser_run_id,
            [PdfLocator(page=1, bbox=BBox(x0=0, top=0, x1=600, bottom=900))],
        )
    assert exc.value.code is ErrorCode.PARSE_FAILED


@pytest.mark.contract("T-R2-c", "T-O11-b", "N6", "O-11", "V32-09")
def test_pc07_malformed_unknown_and_not_ready_are_typed(container: Container) -> None:
    result = ingest(container, "t06_table_ok")
    with pytest.raises(ContractError) as exc:
        container.chunker.chunk({"parser_run_id": "not-a-sha", "build_mode": "OFFICIAL_EVAL"})
    assert exc.value.code is ErrorCode.INPUT_INVALID
    with pytest.raises(ContractError) as exc:
        _chunk(container, "e" * 64, result.document.locators)
    assert exc.value.code is ErrorCode.INPUT_INVALID
    for state in (ExtractionState.QUEUED, ExtractionState.RUNNING, ExtractionState.RETRY_EXHAUSTED):
        seeded = result.run.model_copy(update={"extraction_state": state})
        container.runs._runs[seeded.parser_run_id] = seeded
        with pytest.raises(ContractError) as exc:
            _chunk(container, result.run.parser_run_id, result.document.locators)
        assert exc.value.code is ErrorCode.EXTRACTION_NOT_READY
        envelope = public_envelope(exc.value, new_uuid4(), IncidentLog())
        assert envelope.code is ErrorCode.EXTRACTION_NOT_READY  # typed, not ER25


@pytest.mark.contract("T-O11-b", "O-11")
def test_retry_exhausted_is_never_retried_by_pc05_or_pc07(container: Container) -> None:
    flaky = FlakyHtml(failures=10)
    parser, _ = make_parser(container, [flaky])
    k = case_of(container, "t03_alias_capture")
    variant = container.registry.get_variant(k.source_id, UUID(k.variant_id))
    request = ParseRequest(
        source_variant_id=variant.source_variant_id,
        artifact_id=variant.artifact_id,
        sha256=variant.raw_sha256,
        mime="text/html",
        parser_config_hash=flaky.config_hash,
    )
    for _ in range(3):
        with pytest.raises(ContractError) as exc:
            parser.parse(request)
        assert exc.value.code is ErrorCode.EXTRACTION_NOT_READY
    assert flaky.calls == 3  # only the first batch ran


# PC05 mapping (N7) and the ER25 boundary (N5, O4) -------------------------------------------
@pytest.mark.contract("T-N7-a", "T-N7-b", "T-N7-c", "V32-10")
def test_pc05_config_mime_and_malformed_inputs_are_distinct(container: Container) -> None:
    k = case_of(container, "t06_table_ok")
    variant = container.registry.get_variant(k.source_id, UUID(k.variant_id))
    good = {
        "source_variant_id": str(variant.source_variant_id),
        "artifact_id": str(variant.artifact_id),
        "sha256": variant.raw_sha256,
        "mime": "application/pdf",
        "parser_config_hash": container.parser_profiles["pdf_h1_r1"].config_hash,
    }
    cases = [
        ({**good, "parser_config_hash": "0" * 64}, ErrorCode.CONFIG_MISMATCH),
        (
            {**good, "parser_config_hash": container.parser_profiles["html_default"].config_hash},
            ErrorCode.PARSER_UNSUPPORTED,
        ),
        ({**good, "sha256": "not-hex"}, ErrorCode.INPUT_INVALID),
        ({**good, "artifact_id": str(new_uuid4())}, ErrorCode.INPUT_INVALID),
    ]
    for request, code in cases:
        with pytest.raises(ContractError) as exc:
            container.parser.parse(request)
        assert exc.value.code is code, request
    assert container.runs.all() == []  # no fallback parser, nothing EXTRACTED


@pytest.mark.contract("T-N5-a", "T-N5-b", "V32-08", "O4")
def test_unexpected_faults_are_redacted_er25_and_typed_errors_keep_codes(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: object, **kwargs: object) -> object:
        raise IllegalTransitionError("Extraction", "EXTRACTED", "QUEUED")

    monkeypatch.setattr(cli, "verify_fixtures", boom)
    assert cli.main(["verify-fixtures"]) == 2
    envelope = json.loads(capsys.readouterr().err)
    assert envelope["code"] == "INTERNAL_ERROR" and envelope["message"] == "internal error"
    assert "EXTRACTED" not in json.dumps(envelope) and envelope.get("details") is None

    incidents = IncidentLog()
    typed = ContractError(ErrorCode.QUALITY_HOLD, "held", {"x": 1})
    assert public_envelope(typed, new_uuid4(), incidents).code is ErrorCode.QUALITY_HOLD
    assert incidents.records == []
