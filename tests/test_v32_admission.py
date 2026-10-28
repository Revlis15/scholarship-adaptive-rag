"""PC07 server-side admission / build-mode / scope guard (V32-11; R4, O3). PC08 is M2."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from conftest import _no_sleep, case_of, ingest
from sarag.app.bootstrap import Container, build_container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import new_uuid4
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.admission.models import (
    AdmissionDecision,
    ApprovalState,
    InMemoryAdmissionRegistry,
)
from sarag.domain.index.chunking import StructureAwareChunker
from sarag.domain.index.models import BuildMode, ChunkConfig, ChunkRequest
from sarag.domain.source.models import RegisteredSource, SourceType
from sarag.domain.source.registry import InMemorySourceRegistry

WHOLE_PAGE = PdfLocator(page=1, bbox=BBox(x0=0, top=0, x1=1000, bottom=1000))


def _decision(c: Container, case: str, **overrides: Any) -> AdmissionDecision:
    k = case_of(c, case)
    variant_id = UUID(k.variant_id)
    return AdmissionDecision.model_validate(
        {
            "approval_id": str(new_uuid4()),
            "source_variant_id": str(variant_id),
            "policy_version": "SYN-POLICY-1",
            "decision": ApprovalState.APPROVED,
            "role": "SYNTHETIC_TEST_ONLY",
            "approved_scopes": [str(s.scope_id) for s in c.registry.scopes_for(variant_id)],
            "allowlisted_spans": [WHOLE_PAGE.model_dump()],
            "owner_signer_id": "owner-synthetic",
            "steward_signer_id": "steward-synthetic",
            **overrides,
        }
    )


def _candidate(c: Container, run_id: str, admission_ref: str | None, **extra: Any) -> object:
    return c.chunker.chunk(
        ChunkRequest(
            parser_run_id=run_id,
            config_hash=c.chunker.config_hash,
            build_mode=BuildMode.CANDIDATE_BUILD,
            admission_ref=admission_ref,
            **extra,
        )
    )


@pytest.fixture
def setup() -> tuple[Container, dict[str, AdmissionDecision], str]:
    base = build_container(sleep=_no_sleep)
    decisions = {
        "signed": _decision(base, "t06_table_ok"),
        "unsigned": _decision(base, "t06_table_ok", steward_signer_id=None),
        "pending": _decision(base, "t06_table_ok", decision=ApprovalState.PENDING),
        "other_variant": _decision(base, "t36_cross_page_note"),
        "narrow_scope": _decision(base, "t06_table_ok", approved_scopes=[str(new_uuid4())]),
    }
    c = build_container(admissions=InMemoryAdmissionRegistry(decisions.values()), sleep=_no_sleep)
    run_id = ingest(c, "t06_table_ok").run.parser_run_id
    return c, decisions, run_id


@pytest.mark.contract("T-R4-a", "T07", "V32-11", "O3")
def test_candidate_build_without_admission_is_unsigned_and_emits_nothing(
    setup: tuple[Container, dict[str, AdmissionDecision], str],
) -> None:
    c, _, run_id = setup
    for ref in (None, "unknown-admission"):
        with pytest.raises(ContractError) as exc:
            _candidate(c, run_id, ref)
        assert exc.value.code is ErrorCode.ADMISSION_UNSIGNED
    assert c.chunker._chunks == {}

    default = build_container(sleep=_no_sleep)  # M1 default: deny-all admission port
    default_run = ingest(default, "t06_table_ok").run.parser_run_id
    with pytest.raises(ContractError) as exc:
        _candidate(default, default_run, "anything")
    assert exc.value.code is ErrorCode.ADMISSION_UNSIGNED


@pytest.mark.contract("T-R4-b", "T07", "V32-11", "O3")
@pytest.mark.parametrize("name", ["unsigned", "pending", "other_variant"])
def test_unsigned_pending_or_unbound_admission_is_rejected(
    setup: tuple[Container, dict[str, AdmissionDecision], str], name: str
) -> None:
    c, decisions, run_id = setup
    with pytest.raises(ContractError) as exc:
        _candidate(c, run_id, str(decisions[name].approval_id))
    assert exc.value.code is ErrorCode.ADMISSION_UNSIGNED
    assert c.chunker._chunks == {}


@pytest.mark.contract("T-R4-c", "V32-11")
def test_candidate_build_rejects_caller_allowlists(
    setup: tuple[Container, dict[str, AdmissionDecision], str],
) -> None:
    c, decisions, run_id = setup
    with pytest.raises(ContractError) as exc:
        _candidate(c, run_id, str(decisions["signed"].approval_id), allowlisted_spans=[WHOLE_PAGE])
    assert exc.value.code is ErrorCode.INPUT_INVALID
    assert c.chunker._chunks == {}


@pytest.mark.contract("T-R4-e", "V32-11", "O3")
def test_signed_admission_that_does_not_cover_the_scope_is_scope_disallowed(
    setup: tuple[Container, dict[str, AdmissionDecision], str],
) -> None:
    c, decisions, run_id = setup
    with pytest.raises(ContractError) as exc:
        _candidate(c, run_id, str(decisions["narrow_scope"].approval_id))
    assert exc.value.code is ErrorCode.SCOPE_DISALLOWED
    assert c.chunker._chunks == {}
    chunkset = _candidate(c, run_id, str(decisions["signed"].approval_id))  # positive control
    assert chunkset.chunk_ids  # type: ignore[attr-defined]


@pytest.mark.contract("T-R4-d", "V32-11", "O3")
def test_sandbox_dev_is_denied_for_non_synthetic_sources(container: Container) -> None:
    result = ingest(container, "t06_table_ok")
    k = case_of(container, "t06_table_ok")
    synthetic = container.registry.get_source(k.source_id)
    external = RegisteredSource.model_validate(
        {**synthetic.model_dump(), "source_type": SourceType.EXTERNAL_PUBLICATION}
    )
    variant = container.registry.get_variant(k.source_id, UUID(k.variant_id))
    registry = InMemorySourceRegistry(
        [external],
        [container.registry.get_artifact(variant.artifact_id)],
        [variant],
        container.registry.scopes_for(variant.source_variant_id),
    )
    chunker = StructureAwareChunker(container.runs, registry, ChunkConfig(), container.assessments)
    with pytest.raises(ContractError) as exc:
        chunker.chunk(
            ChunkRequest(
                parser_run_id=result.run.parser_run_id,
                config_hash=chunker.config_hash,
                allowlisted_spans=result.document.locators,
                build_mode=BuildMode.SANDBOX_DEV,
            )
        )
    assert exc.value.code is ErrorCode.BUILD_MODE_DENIED  # never ADMISSION_UNSIGNED
    assert chunker._chunks == {}
    with pytest.raises(ContractError) as exc:  # no client-selected privileged mode exists
        container.chunker.chunk(
            {
                "parser_run_id": result.run.parser_run_id,
                "config_hash": container.chunker.config_hash,
                "build_mode": "OFFICIAL_EVAL",
            }
        )
    assert exc.value.code is ErrorCode.INPUT_INVALID
