"""T05 (unsupported/corrupted input) and T25 (ST01 ParserRun transitions)."""

from __future__ import annotations

import pytest

from conftest import ingest
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode, IllegalTransitionError
from sarag.contracts.ids import new_uuid4
from sarag.domain.knowledge.models import ParserRun, ParserState


@pytest.mark.contract("T05", "PC05")
@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("t05_truncated", ErrorCode.PARSE_FAILED),
        ("t05_archive", ErrorCode.PARSER_UNSUPPORTED),
        ("t05_html_declared_pdf", ErrorCode.PARSER_UNSUPPORTED),
    ],
)
def test_broken_inputs_fail_typed_without_parsed_run(
    container: Container, case: str, code: ErrorCode
) -> None:
    with pytest.raises(ContractError) as exc:
        ingest(container, case)
    assert exc.value.code is code
    variant_id = next(k.variant_id for k in container.cases if k.name == case)
    runs = [r for r in container.runs.all() if str(r.variant_id) == variant_id]
    assert all(r.status is not ParserState.PARSED for r in runs)
    if code is ErrorCode.PARSE_FAILED:
        assert [r.status for r in runs] == [ParserState.FAILED]
        assert container.runs.document(runs[0].parser_run_id) is None
    else:
        assert runs == []  # rejected before any run is created


@pytest.mark.contract("T05", "PC05")
def test_failed_parse_is_not_silently_retried(container: Container) -> None:
    for _ in range(2):
        with pytest.raises(ContractError) as exc:
            ingest(container, "t05_truncated")
        assert exc.value.code is ErrorCode.PARSE_FAILED
    assert len(container.runs.all()) == 1


def _run() -> ParserRun:
    return ParserRun(
        parser_run_id=new_uuid4(),
        variant_id=new_uuid4(),
        artifact_id=new_uuid4(),
        parser_id="p",
        parser_version="1",
        config_hash="a" * 64,
        status=ParserState.QUEUED,
    )


@pytest.mark.contract("T25", "ST01")
def test_legal_transitions_only() -> None:
    queued = _run()
    with pytest.raises(IllegalTransitionError):
        queued.transition(ParserState.PARSED)
    running = queued.transition(ParserState.RUNNING)
    held = running.transition(ParserState.HOLD)
    for target in ParserState:
        with pytest.raises(IllegalTransitionError):
            held.transition(target)
    assert running.transition(ParserState.PARSED).status is ParserState.PARSED
    assert running.transition(ParserState.FAILED).status is ParserState.FAILED


@pytest.mark.contract("T25", "ST01")
def test_parsed_rejected_after_critical_omission() -> None:
    running = _run().transition(ParserState.RUNNING)
    with pytest.raises(IllegalTransitionError):
        running.transition(ParserState.PARSED, critical_findings=1)


@pytest.mark.contract("T25", "T06", "ST01")
def test_missing_table_note_ends_in_hold(container: Container) -> None:
    result = ingest(container, "t06_table_missing_note")
    assert result.qa.status == "HOLD"
    assert result.run.status is ParserState.HOLD
    assert container.runs.get(result.run.parser_run_id).status is ParserState.HOLD
    assert any("UNRESOLVED_FOOTNOTE_MARKER" in o for o in result.qa.critical_omissions)
