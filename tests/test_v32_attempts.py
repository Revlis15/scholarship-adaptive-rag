"""SC33 attempts / batches, bounded transient retry and supervised requeue
(V32-03, V32-07; R7, O5, O-11, O-12)."""

from __future__ import annotations

from uuid import UUID

import pytest

from conftest import case_of, make_parser
from sarag.adapters.parsers.html import HtmlParserAdapter
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.knowledge.models import (
    AttemptState,
    BatchState,
    CanonicalDocument,
    ErrorClass,
    ExtractionState,
    ParseRequest,
)
from sarag.domain.knowledge.ports import Extraction, TransientExtractionError

OPERATOR = "op-synthetic-1"


class FlakyHtml(HtmlParserAdapter):
    """Raises a transient fault for the first ``failures`` extract calls, then delegates."""

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        self.calls += 1
        if self.calls <= self.failures:
            raise TransientExtractionError("synthetic provider timeout")
        return super().extract(data, capture_ref=capture_ref)


def _request(c: Container, case: str = "t03_alias_capture") -> ParseRequest:
    k = case_of(c, case)
    variant = c.registry.get_variant(k.source_id, UUID(k.variant_id))
    artifact = c.registry.get_artifact(variant.artifact_id)
    return ParseRequest(
        source_variant_id=variant.source_variant_id,
        artifact_id=artifact.artifact_id,
        sha256=variant.raw_sha256,
        mime=artifact.mime,
        parser_config_hash=HtmlParserAdapter().config_hash,
    )


@pytest.mark.contract("T-R7-a", "V32-03", "R7")
def test_transient_fault_then_success_within_one_batch(container: Container) -> None:
    delays: list[float] = []
    parser, runs = make_parser(container, [FlakyHtml(failures=1)], delays=delays)
    document = parser.parse(_request(container))
    run = runs.get(document.parser_run_id)
    assert run.extraction_state is ExtractionState.EXTRACTED
    attempts = runs.attempts(run.parser_run_id)
    assert [a.attempt_state for a in attempts] == [
        AttemptState.FAILED_TRANSIENT,
        AttemptState.SUCCEEDED,
    ]
    assert len({a.execution_batch_id for a in attempts}) == 1
    assert len({a.execution_attempt_id for a in attempts}) == 2
    assert attempts[-1].batch_state is BatchState.SUCCEEDED and delays == [0.5]


@pytest.mark.contract("T-R7-c", "V32-03", "O5")
def test_exhausted_transient_retries_fail_the_batch_not_the_extraction(
    container: Container,
) -> None:
    delays: list[float] = []
    parser, runs = make_parser(container, [FlakyHtml(failures=10)], max_attempts=3, delays=delays)
    with pytest.raises(ContractError) as exc:
        parser.parse(_request(container))
    assert exc.value.code is ErrorCode.EXTRACTION_NOT_READY
    assert exc.value.details == {
        "extraction_state": "RETRY_EXHAUSTED",
        "next_action": "OPERATOR_REQUEUE_REQUIRED",
    }
    [run] = runs.all()
    assert run.extraction_state is ExtractionState.RETRY_EXHAUSTED  # not FAILED
    attempts = runs.attempts(run.parser_run_id)
    assert len(attempts) == 3 and attempts[-1].batch_state is BatchState.FAILED
    assert all(a.error_class is ErrorClass.TRANSIENT for a in attempts)
    assert delays == [0.5, 1.0]  # bounded exponential backoff, no sleep after the last
    with pytest.raises(ContractError) as again:  # replay never re-runs automatically
        parser.parse(_request(container))
    assert again.value.code is ErrorCode.EXTRACTION_NOT_READY
    assert len(runs.attempts(run.parser_run_id)) == 3 and runs.document(run.parser_run_id) is None


@pytest.mark.contract("T-O5-a", "V32-03", "O5")
def test_supervised_requeue_keeps_parser_run_id_and_opens_a_new_batch(
    container: Container,
) -> None:
    flaky = FlakyHtml(failures=3)
    parser, runs = make_parser(container, [flaky], max_attempts=3, operators=[OPERATOR])
    with pytest.raises(ContractError):
        parser.parse(_request(container))
    [run] = runs.all()
    document = parser.requeue(run.parser_run_id, "RQ-2026-10-28-001", operator_id=OPERATOR)
    assert isinstance(document, CanonicalDocument)
    assert document.parser_run_id == run.parser_run_id  # same fingerprint, no version change
    final = runs.get(run.parser_run_id)
    assert final.extraction_state is ExtractionState.EXTRACTED
    attempts = runs.attempts(run.parser_run_id)
    batches = {a.batch_no: a.execution_batch_id for a in attempts}
    assert sorted(batches) == [1, 2] and len(set(batches.values())) == 2
    assert [a.batch_state for a in attempts if a.batch_no == 1][-1] is BatchState.FAILED
    second = [a for a in attempts if a.batch_no == 2]
    assert [a.requeue_ref for a in second] == ["RQ-2026-10-28-001"]
    assert all(a.requeue_ref is None for a in attempts if a.batch_no == 1)
    assert parser.parse(_request(container)) == document  # one logical result


@pytest.mark.contract("T-O5-b", "T-R7-b", "O5", "O-12")
@pytest.mark.parametrize("ref", ["RQ-1", "", "bad ref with spaces"])
def test_requeue_is_rejected_outside_retry_exhausted_or_with_bad_ref(
    container: Container, ref: str
) -> None:
    parser, runs = make_parser(container, [HtmlParserAdapter()], operators=[OPERATOR])
    document = parser.parse(_request(container))
    with pytest.raises(ContractError) as exc:
        parser.requeue(document.parser_run_id, ref, operator_id=OPERATOR)
    assert exc.value.code is ErrorCode.INPUT_INVALID
    assert runs.get(document.parser_run_id).extraction_state is ExtractionState.EXTRACTED
    assert runs.document(document.parser_run_id) == document
    assert len(runs.attempts(document.parser_run_id)) == 1

    for state in (ExtractionState.QUEUED, ExtractionState.RUNNING, ExtractionState.FAILED):
        seeded = runs.get(document.parser_run_id).model_copy(update={"extraction_state": state})
        runs._runs[seeded.parser_run_id] = seeded  # seed a lifecycle state directly
        with pytest.raises(ContractError) as exc:
            parser.requeue(document.parser_run_id, "RQ-1", operator_id=OPERATOR)
        assert exc.value.code is ErrorCode.INPUT_INVALID
        assert runs.get(document.parser_run_id).extraction_state is state


@pytest.mark.contract("T-O12-a", "O-12")
def test_unauthorized_requeue_is_denied_before_any_state_disclosure(
    container: Container,
) -> None:
    parser, runs = make_parser(container, [FlakyHtml(failures=10)], operators=[OPERATOR])
    with pytest.raises(ContractError):
        parser.parse(_request(container))
    [run] = runs.all()
    for target in (run.parser_run_id, "f" * 64):  # existing and unknown runs look the same
        with pytest.raises(ContractError) as exc:
            parser.requeue(target, "", operator_id="intruder")
        assert exc.value.code is ErrorCode.AUTH_DENIED
        assert exc.value.details is None
    assert runs.get(run.parser_run_id).extraction_state is ExtractionState.RETRY_EXHAUSTED
    assert len(runs.attempts(run.parser_run_id)) == 3


@pytest.mark.contract("T-O11-a", "O-11", "V32-06", "V32-07")
@pytest.mark.parametrize(
    ("state", "next_action"),
    [
        (ExtractionState.QUEUED, "WAIT"),
        (ExtractionState.RUNNING, "WAIT"),
        (ExtractionState.RETRY_EXHAUSTED, "OPERATOR_REQUEUE_REQUIRED"),
    ],
)
def test_pc05_replay_of_unfinished_extraction_returns_er26(
    container: Container, state: ExtractionState, next_action: str
) -> None:
    flaky = FlakyHtml(failures=10)
    parser, runs = make_parser(container, [flaky])
    with pytest.raises(ContractError):
        parser.parse(_request(container))
    [run] = runs.all()
    runs._runs[run.parser_run_id] = run.model_copy(update={"extraction_state": state})
    calls = flaky.calls
    with pytest.raises(ContractError) as exc:
        parser.parse(_request(container))
    assert exc.value.code is ErrorCode.EXTRACTION_NOT_READY  # never ER25 or a provider code
    assert exc.value.details == {"extraction_state": state.value, "next_action": next_action}
    assert (
        flaky.calls == calls and len(runs.all()) == 1 and runs.document(run.parser_run_id) is None
    )
