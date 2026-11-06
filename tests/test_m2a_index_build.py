"""M2A: PC08 IndexBuilder, SC10-SC12, ST02 (T07, T09, T11, T12, T26, T31). Synthetic only.

The fake lexical/vector stages here are interface doubles for fault injection; they index
nothing and make no retrieval claim (BM25 and dense stages are M2B).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel, ValidationError

from conftest import EVIDENCE, REVIEWER, _no_sleep, case_of, ingest
from sarag.app.bootstrap import Container, build_container
from sarag.app.errors import IncidentLog, public_envelope
from sarag.contracts.errors import (
    ContractError,
    ErrorCode,
    IllegalTransitionError,
    ImmutablePayloadConflict,
)
from sarag.contracts.ids import new_uuid4
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.admission.models import (
    AdmissionDecision,
    ApprovalState,
    InMemoryAdmissionRegistry,
)
from sarag.domain.index.builder import (
    ChunkSnapshotStage,
    IndexBuilder,
    IndexStage,
    StageReport,
)
from sarag.domain.index.builds import (
    SANDBOX_POLICY,
    SANDBOX_ROLE,
    ApprovedSourceManifest,
    ApprovedVariantEntry,
    BuildConfig,
    BuildEvent,
    BuildRequest,
    BuildState,
    CheckKind,
    IndexBuild,
    ManifestPolicy,
    SandboxEntryRequest,
    StageSpec,
    VersionedModelSpec,
    build_identity,
    chunk_ids_sha256,
    manifest_identity,
    membership_sha256,
)
from sarag.domain.index.models import BuildMode, Chunk, ChunkRequest
from sarag.domain.knowledge.models import (
    AssessorKind,
    BlockKind,
    Finding,
    ParseQA,
    PermittedExclusion,
    Severity,
)
from sarag.domain.source.models import RegisteredSource, SourceType
from sarag.domain.source.registry import InMemorySourceRegistry

INDEXABLE = ["t06_table_ok", "t32_lists_complete", "t36_long_table"]


def _entry(c: Container, case: str) -> SandboxEntryRequest:
    result = ingest(c, case)
    return SandboxEntryRequest(
        parser_run_id=result.run.parser_run_id, allowlisted_spans=result.document.locators
    )


def _manifest(c: Container, *cases: str) -> ApprovedSourceManifest:
    return c.index_builder.create_sandbox_manifest([_entry(c, k) for k in cases])


def _request(builder: IndexBuilder, manifest_id: str, **overrides: Any) -> BuildRequest:
    return BuildRequest.model_validate(
        {
            "mode": BuildMode.SANDBOX_DEV,
            "manifest_id": manifest_id,
            "config_hash": builder.config_hash,
            **overrides,
        }
    )


def _code(fn: Any, *args: Any) -> ErrorCode:
    with pytest.raises(ContractError) as exc:
        fn(*args)
    return exc.value.code


class FakeStage:
    """Interface double: records what it staged, can report a wrong config or fail."""

    def __init__(
        self,
        name: str,
        *,
        tokenizer_id: str | None = None,
        model: VersionedModelSpec | None = None,
        fail: bool = False,
        drop: int = 0,
    ) -> None:
        self.spec = StageSpec(name=name, version="fake-1")
        self._tokenizer_id = tokenizer_id
        self._model = model
        self._fail = fail
        self._drop = drop
        self.staged: dict[str, list[str]] = {}

    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> StageReport:
        ids = [c.chunk_id for c in chunks][self._drop :]
        self.staged[build_id] = ids  # written before a possible failure: a partial stage
        if self._fail:
            raise RuntimeError("injected vector backend fault")
        return StageReport(
            name=self.spec.name,
            version=self.spec.version,
            entry_count=len(ids),
            chunk_ids_sha256=chunk_ids_sha256(ids),
            tokenizer_id=self._tokenizer_id,
            model=self._model,
        )

    def discard(self, build_id: str) -> None:
        self.staged.pop(build_id, None)


TOKENIZER = "syn-tokenizer-1"
MODEL = VersionedModelSpec(model_id="syn-fake-embedding", revision="r1", dimension=8)


def _builder(
    c: Container,
    stages: list[IndexStage],
    *,
    tokenizer_id: str | None = TOKENIZER,
    model: VersionedModelSpec | None = MODEL,
    **kwargs: Any,
) -> IndexBuilder:
    config = BuildConfig(
        chunk_config_hash=c.chunker.config_hash,
        stages=[s.spec for s in stages],
        tokenizer_id=tokenizer_id,
        model_versions=model,
    )
    return IndexBuilder(c.chunker, c.runs, c.registry, config, stages, **kwargs)


# --- T31: one chunk, N builds --------------------------------------------------------------


@pytest.mark.contract("T31", "PC08", "SC10", "SC12", "A04")
@pytest.mark.evidence("T31")
def test_t31_same_chunk_in_two_builds_has_distinct_membership(container: Container) -> None:
    b = container.index_builder
    small = _manifest(container, "t06_table_ok")
    large = _manifest(container, "t06_table_ok", "t32_lists_complete")
    build_a, members_a = b.build(_request(b, small.manifest_id))
    build_b, members_b = b.build(_request(b, large.manifest_id))

    assert build_a.build_id != build_b.build_id
    assert {build_a.status, build_b.status} == {BuildState.VALIDATED}
    shared = {r.chunk_id for r in members_a} & {r.chunk_id for r in members_b}
    assert shared == {r.chunk_id for r in members_a}  # every t06 chunk is reused by build B
    for chunk_id in shared:
        ref_a, ref_b = b.member(build_a.build_id, chunk_id), b.member(build_b.build_id, chunk_id)
        assert ref_a is not None and ref_b is not None
        assert ref_a.key == (build_a.build_id, chunk_id) != ref_b.key
    only_b = {r.chunk_id for r in members_b} - shared
    assert only_b and all(b.member(build_a.build_id, x) is None for x in only_b)
    assert len({r.key for r in [*members_a, *members_b]}) == len(members_a) + len(members_b)


@pytest.mark.contract("T31", "PC08", "SC10", "A04")
def test_t31_membership_is_exactly_the_admitted_chunks_and_immutable(
    container: Container,
) -> None:
    b = container.index_builder
    result = ingest(container, "t36_long_table")
    manifest = _manifest(container, "t36_long_table")
    build, members = b.build(_request(b, manifest.manifest_id))
    chunkset = container.chunker.chunk(
        ChunkRequest(
            parser_run_id=result.run.parser_run_id,
            config_hash=container.chunker.config_hash,
            allowlisted_spans=result.document.locators,
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )
    assert sorted(r.chunk_id for r in members) == sorted(chunkset.chunk_ids)
    variant = result.run.source_variant_id
    scopes = sorted(str(s.scope_id) for s in container.registry.scopes_for(variant))
    for ref in members:
        chunk = container.chunker.get_chunk(ref.chunk_id)
        assert ref.build_id == build.build_id and ref.source_variant_id == variant
        assert (ref.index_namespace, ref.scope_role, ref.admission_ref) == (
            "sandbox",
            SANDBOX_ROLE,
            None,
        )
        assert sorted(str(s) for s in ref.allowed_scope_ids or []) == scopes
        assert ref.span_refs == tuple(chunk.locator_refs)
    with pytest.raises(ValidationError):
        members[0].chunk_id = "0" * 64  # type: ignore[misc]
    members.clear()  # a caller's copy; the stored membership is unaffected
    assert len(b.members(build.build_id)) == len(chunkset.chunk_ids)


@pytest.mark.contract("T31", "PC08", "SC11", "A02")
def test_t31_forged_manifest_or_build_identity_is_rejected(container: Container) -> None:
    manifest = _manifest(container, "t06_table_ok")
    data = manifest.model_dump(mode="json")
    with pytest.raises(ValidationError):
        ApprovedSourceManifest.model_validate({**data, "manifest_id": "f" * 64})
    with pytest.raises(ValidationError):  # same content, entry order changed -> not canonical
        ApprovedSourceManifest.model_validate({**data, "sources": data["sources"] * 2})
    build, _ = container.index_builder.build(
        _request(container.index_builder, manifest.manifest_id)
    )
    with pytest.raises(ValidationError):
        IndexBuild.model_validate({**build.model_dump(mode="json"), "build_id": "e" * 64})


# --- unauthorized membership (A02/A04) -----------------------------------------------------


@pytest.mark.contract("T31", "PC08", "SC11", "A02", "A04")
def test_sandbox_manifest_rejects_hold_gold_keys_unknown_and_duplicates(
    container: Container,
) -> None:
    b = container.index_builder
    hold = ingest(container, "t06_table_missing_note")
    assert not hold.indexable
    assert _code(b.create_sandbox_manifest, [_entry(container, "t06_table_missing_note")]) is (
        ErrorCode.QUALITY_HOLD
    )
    good = _entry(container, "t06_table_ok").model_dump(mode="json")
    assert _code(b.create_sandbox_manifest, [{**good, "gold_answer": "x"}]) is (
        ErrorCode.INPUT_INVALID
    )
    assert _code(b.create_sandbox_manifest, [{**good, "parser_run_id": "a" * 64}]) is (
        ErrorCode.INPUT_INVALID
    )
    assert _code(b.create_sandbox_manifest, [good, good]) is ErrorCode.INPUT_INVALID
    assert _code(b.create_sandbox_manifest, []) is ErrorCode.INPUT_INVALID
    assert b.builds() == []


def _tampered(manifest: ApprovedSourceManifest, **change: Any) -> ApprovedSourceManifest:
    entry = manifest.sources[0].model_copy(update=change)
    return ApprovedSourceManifest.create(SANDBOX_POLICY, [entry])


@pytest.mark.contract("T31", "PC08", "SC10", "A04")
@pytest.mark.parametrize(
    ("case", "change", "cause"),
    [
        ("t06_table_ok", {"chunkset_id": "c" * 64}, "STALE_CHUNKSET"),
        ("t06_table_ok", {"raw_sha256": "d" * 64}, "MANIFEST_LINEAGE_MISMATCH"),
        ("t32_lists_complete", "narrow_spans", "STALE_CHUNKSET"),
        ("t06_table_missing_note", "hold_run", "QUALITY_HOLD"),
    ],
)
def test_tampered_or_unindexable_entries_fail_the_build_with_zero_members(
    container: Container, case: str, change: Any, cause: str
) -> None:
    b = container.index_builder
    good = _manifest(container, "t06_table_ok" if case == "t06_table_missing_note" else case)
    if change == "narrow_spans":
        change = {"allowlisted_spans": good.sources[0].allowlisted_spans[:1]}
    elif change == "hold_run":
        hold = ingest(container, case)
        change = {
            "source_variant_id": hold.run.source_variant_id,
            "parser_run_id": hold.run.parser_run_id,
            "raw_sha256": hold.run.raw_sha256,
            "clean_sha256": hold.run.clean_sha256,
            "scope_ids": tuple(
                sorted(
                    (s.scope_id for s in container.registry.scopes_for(hold.run.source_variant_id)),
                    key=str,
                )
            ),
        }
    manifest = b.put_manifest(_tampered(good, **change))
    with pytest.raises(ContractError) as exc:
        b.build(_request(b, manifest.manifest_id))
    assert exc.value.code is ErrorCode.INDEX_BUILD_FAILED
    assert exc.value.details is not None and exc.value.details["cause"] == cause
    (failed,) = b.builds()
    assert failed.status is BuildState.FAILED
    assert _code(b.members, failed.build_id) is ErrorCode.BUILD_NOT_VALIDATED


@pytest.mark.contract("T-R4-d", "PC08", "V32-11", "A02")
def test_sandbox_build_denies_a_non_synthetic_variant_without_a_record(
    container: Container,
) -> None:
    manifest = _manifest(container, "t06_table_ok")
    k = case_of(container, "t06_table_ok")
    synthetic = container.registry.get_source(k.source_id)
    variant = container.registry.get_variant(k.source_id, UUID(k.variant_id))
    external = InMemorySourceRegistry(
        [
            RegisteredSource.model_validate(
                {**synthetic.model_dump(), "source_type": SourceType.EXTERNAL_PUBLICATION}
            )
        ],
        [container.registry.get_artifact(variant.artifact_id)],
        [variant],
        container.registry.scopes_for(variant.source_variant_id),
    )
    b = IndexBuilder(
        container.chunker,
        container.runs,
        external,
        container.index_builder.config,
        [ChunkSnapshotStage()],
    )
    b.put_manifest(manifest)
    assert _code(b.build, _request(b, manifest.manifest_id)) is ErrorCode.BUILD_MODE_DENIED
    assert b.builds() == []


# --- T07: CANDIDATE_BUILD needs signatures ----------------------------------------------------


@pytest.mark.contract("T07", "PC08", "ER07", "V32-11", "C01")
@pytest.mark.evidence("T07")
def test_t07_candidate_build_from_qa_only_list_is_unsigned_zero_builds(
    container: Container,
) -> None:
    b = container.index_builder
    qa_only = _manifest(container, *INDEXABLE)  # QA-passed, registered, zero approvals
    for auth_ref in (None, "signed-by-nobody"):
        request = _request(
            b, qa_only.manifest_id, mode=BuildMode.CANDIDATE_BUILD, auth_ref=auth_ref
        )
        assert _code(b.build, request) is ErrorCode.ADMISSION_UNSIGNED
    assert b.builds() == []  # zero official/candidate build
    with pytest.raises(ContractError) as exc:  # no client-selected official mode exists
        b.build(
            {**_request(b, qa_only.manifest_id).model_dump(mode="json"), "mode": "OFFICIAL_EVAL"}
        )
    assert exc.value.code is ErrorCode.INPUT_INVALID
    request = _request(b, qa_only.manifest_id, auth_ref="x")
    assert _code(b.build, request) is ErrorCode.INPUT_INVALID  # sandbox takes no auth_ref


WHOLE_PAGE = PdfLocator(page=1, bbox=BBox(x0=0, top=0, x1=1000, bottom=1000))
CANDIDATE_POLICY = ManifestPolicy(
    policy_id="SYN-CANDIDATE", policy_version="SYN-POLICY-1", build_mode=BuildMode.CANDIDATE_BUILD
)


class _Authority:
    def __init__(self) -> None:
        self.signed: set[tuple[str, str]] = set()
        self.config_hash: str | None = None

    def is_signed(self, manifest_id: str, auth_ref: str) -> bool:
        return (manifest_id, auth_ref) in self.signed

    def signed_config_hash(self, auth_ref: str) -> str | None:
        return self.config_hash


def _decision(c: Container, **overrides: Any) -> AdmissionDecision:
    variant_id = UUID(case_of(c, "t06_table_ok").variant_id)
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


@pytest.mark.contract("T07", "PC08", "ER07", "V32-11")
@pytest.mark.parametrize(
    ("variant", "expected"),
    [
        ("signed", None),
        ("no_admission", ErrorCode.ADMISSION_UNSIGNED),
        ("unsigned", ErrorCode.ADMISSION_UNSIGNED),
        ("pending", ErrorCode.ADMISSION_UNSIGNED),
        ("other_variant", ErrorCode.ADMISSION_UNSIGNED),
        ("other_spans", ErrorCode.ADMISSION_UNSIGNED),
        ("policy_version", ErrorCode.POLICY_VERSION_MISMATCH),
        ("unsigned_manifest", ErrorCode.ADMISSION_UNSIGNED),
        ("unknown_policy", ErrorCode.POLICY_VERSION_MISMATCH),
        # signed admission approves a scope the registry does not give the variant
        ("extra_scope", ErrorCode.SCOPE_DISALLOWED),
    ],
)
def test_t07_candidate_gate_rechecks_every_signature(
    variant: str, expected: ErrorCode | None
) -> None:
    base = build_container(sleep=_no_sleep)
    decisions = {
        "signed": _decision(base),
        "unsigned": _decision(base, steward_signer_id=None),
        "pending": _decision(base, decision=ApprovalState.PENDING),
        "other_variant": _decision(
            base, source_variant_id=case_of(base, "t36_cross_page_note").variant_id
        ),
        "policy_version": _decision(base, policy_version="SYN-POLICY-2"),
    }
    extra = _decision(base)
    decisions["extra_scope"] = extra.model_copy(
        update={"approved_scopes": [*(extra.approved_scopes or []), new_uuid4()]}
    )
    c = build_container(admissions=InMemoryAdmissionRegistry(decisions.values()), sleep=_no_sleep)
    result = ingest(c, "t06_table_ok")
    signed = decisions["signed"]
    chunkset = c.chunker.chunk(
        ChunkRequest(
            parser_run_id=result.run.parser_run_id,
            config_hash=c.chunker.config_hash,
            build_mode=BuildMode.CANDIDATE_BUILD,
            admission_ref=str(signed.approval_id),
        )
    )
    entry = {
        "source_variant_id": result.run.source_variant_id,
        "raw_sha256": result.run.raw_sha256,
        "clean_sha256": result.run.clean_sha256,
        "parser_run_id": result.run.parser_run_id,
        "chunkset_id": chunkset.chunkset_id,
        "role": signed.role,
        "allowlisted_spans": [WHOLE_PAGE],
        "scope_ids": signed.approved_scopes,
        "admission_ref": signed.approval_id,
    }
    if variant in decisions and variant != "signed":
        entry["admission_ref"] = decisions[variant].approval_id
        if variant == "extra_scope":
            entry["scope_ids"] = decisions[variant].approved_scopes
    elif variant == "no_admission":
        entry["admission_ref"] = None
    elif variant == "other_spans":
        entry["allowlisted_spans"] = result.document.locators
    policy = CANDIDATE_POLICY
    if variant == "unknown_policy":
        policy = CANDIDATE_POLICY.model_copy(update={"policy_id": "SYN-UNREGISTERED"})
    manifest = ApprovedSourceManifest.create(policy, [ApprovedVariantEntry.model_validate(entry)])
    authority = _Authority()
    if variant != "unsigned_manifest":
        authority.signed.add((manifest.manifest_id, "release-1"))
    authority.config_hash = c.index_builder.config_hash
    b = IndexBuilder(
        c.chunker,
        c.runs,
        c.registry,
        c.index_builder.config,
        [ChunkSnapshotStage()],
        admissions=InMemoryAdmissionRegistry(decisions.values()),
        manifest_authority=authority,
        candidate_policies=[CANDIDATE_POLICY],
    )
    b.put_manifest(manifest)
    request = _request(
        b, manifest.manifest_id, mode=BuildMode.CANDIDATE_BUILD, auth_ref="release-1"
    )
    if expected is not None:
        assert _code(b.build, request) is expected
        assert b.builds() == []
        return
    build, members = b.build(request)  # positive control: synthetic in-memory signatures only
    assert build.status is BuildState.VALIDATED and members
    assert {(r.index_namespace, r.scope_role, r.admission_ref) for r in members} == {
        ("candidate", signed.role, signed.approval_id)
    }
    checks = [k.check_id for k in b.run_postbuild_checks(build.build_id)]
    assert _code(b.validate_publish, build.build_id, checks, "owner") is ErrorCode.AUTH_DENIED
    assert b.get(build.build_id).status is BuildState.VALIDATED
    # a candidate manifest is never a sandbox manifest
    assert _code(b.build, _request(b, manifest.manifest_id)) is ErrorCode.BUILD_MODE_DENIED


# --- T09: pinned build configuration ---------------------------------------------------------


@pytest.mark.contract("T09", "PC08", "SC12", "A06", "ER09")
def test_t09_tokenizer_or_model_change_changes_config_and_build_id(container: Container) -> None:
    manifest = _manifest(container, "t06_table_ok")
    ids = set()
    for tokenizer, model in [
        (TOKENIZER, MODEL),
        ("syn-tokenizer-2", MODEL),
        (TOKENIZER, MODEL.model_copy(update={"dimension": 16})),
        (TOKENIZER, MODEL.model_copy(update={"revision": "r2"})),
    ]:
        stages: list[IndexStage] = [
            ChunkSnapshotStage(),
            FakeStage("lexical_fake", tokenizer_id=tokenizer),
            FakeStage("vector_fake", model=model),
        ]
        b = _builder(container, stages, tokenizer_id=tokenizer, model=model)
        b.put_manifest(manifest)
        build, _ = b.build(_request(b, manifest.manifest_id))
        assert (build.tokenizer_id, build.model_versions) == (tokenizer, model)
        ids.add((b.config_hash, build.build_id))
        # a reader pinned to another config cannot use this build
        assert _code(b.require_validated, build.build_id, "0" * 64) is ErrorCode.CONFIG_MISMATCH
        assert b.require_validated(build.build_id, b.config_hash) == build
    assert len({c for c, _ in ids}) == len({i for _, i in ids}) == 4


@pytest.mark.contract("T09", "PC08", "A06", "ER09", "ER14")
@pytest.mark.parametrize(
    ("stage", "expected"),
    [
        (
            FakeStage("vector_fake", model=MODEL.model_copy(update={"dimension": 16})),
            ErrorCode.VECTOR_VERSION_MISMATCH,
        ),
        (
            FakeStage("vector_fake", model=MODEL.model_copy(update={"model_id": "other"})),
            ErrorCode.VECTOR_VERSION_MISMATCH,
        ),
        (FakeStage("vector_fake", tokenizer_id="syn-tokenizer-2"), ErrorCode.CONFIG_MISMATCH),
    ],
)
def test_t09_stage_output_that_differs_from_the_pinned_config_fails_the_build(
    container: Container, stage: FakeStage, expected: ErrorCode
) -> None:
    b = _builder(container, [ChunkSnapshotStage(), stage])
    manifest = b.put_manifest(_manifest(container, "t06_table_ok"))
    assert _code(b.build, _request(b, manifest.manifest_id)) is expected
    (build,) = b.builds()
    assert build.status is BuildState.FAILED and stage.staged == {}
    assert b.events(build.build_id)[-1].reason_code is expected


@pytest.mark.contract("T09", "PC08", "ER09")
def test_t09_request_with_another_config_hash_creates_no_build(container: Container) -> None:
    b = container.index_builder
    manifest = _manifest(container, "t06_table_ok")
    other = _builder(container, [ChunkSnapshotStage()]).config_hash
    request = _request(b, manifest.manifest_id, config_hash=other)
    assert _code(b.build, request) is ErrorCode.BUILD_CONFIG_INVALID
    assert _code(b.build, _request(b, "b" * 64)) is ErrorCode.INPUT_INVALID  # unknown manifest
    assert _code(b.get, "b" * 64) is ErrorCode.BUILD_NOT_AVAILABLE
    assert b.builds() == []


# --- T11: atomic staging under fault injection ------------------------------------------------


@pytest.mark.contract("T11", "PC08", "ST02", "ER11", "A03", "A05")
def test_t11_vector_stage_fault_after_lexical_stage_leaves_no_partial_index(
    container: Container,
) -> None:
    lexical = FakeStage("lexical_fake", tokenizer_id=TOKENIZER)
    vector = FakeStage("vector_fake", model=MODEL, fail=True)
    healthy = _builder(
        container,
        [ChunkSnapshotStage(), FakeStage("lexical_fake"), FakeStage("vector_fake", model=MODEL)],
    )
    b = _builder(container, [ChunkSnapshotStage(), lexical, vector])
    previous = healthy.put_manifest(_manifest(container, "t06_table_ok"))
    old, old_members = healthy.build(_request(healthy, previous.manifest_id))

    manifest = b.put_manifest(_manifest(container, "t06_table_ok", "t36_long_table"))
    with pytest.raises(ContractError) as exc:
        b.build(_request(b, manifest.manifest_id))
    assert exc.value.code is ErrorCode.INDEX_BUILD_FAILED
    assert exc.value.details is not None and exc.value.details["cause"] == "STAGE_ERROR"
    (failed,) = b.builds()
    assert failed.status is BuildState.FAILED
    assert lexical.staged == {} and vector.staged == {}  # the partial lexical stage is discarded
    for read in (b.members, b.stage_reports, b.run_postbuild_checks):
        assert _code(read, failed.build_id) is ErrorCode.BUILD_NOT_VALIDATED
    assert [(e.to_state, e.reason_code) for e in b.events(failed.build_id)] == [
        (BuildState.STAGING, None),
        (BuildState.BUILDING, None),
        (BuildState.FAILED, ErrorCode.INDEX_BUILD_FAILED),
    ]
    # the same request does not resume or overwrite the failed build, even once the fault is gone
    vector._fail = False
    events = b.events(failed.build_id)
    assert _code(b.build, _request(b, manifest.manifest_id)) is ErrorCode.INDEX_BUILD_FAILED
    assert b.get(failed.build_id).status is BuildState.FAILED
    assert b.events(failed.build_id) == events and vector.staged == {}
    # an earlier VALIDATED build is unaffected
    assert healthy.get(old.build_id) == old and healthy.members(old.build_id) == old_members


@pytest.mark.contract("T11", "PC08", "ER11", "A05")
def test_t11_stage_that_indexed_fewer_chunks_fails_validation(container: Container) -> None:
    stage = FakeStage("lexical_fake", drop=1)
    b = _builder(container, [ChunkSnapshotStage(), stage], tokenizer_id=None, model=None)
    manifest = b.put_manifest(_manifest(container, "t36_long_table"))
    with pytest.raises(ContractError) as exc:
        b.build(_request(b, manifest.manifest_id))
    assert exc.value.code is ErrorCode.INDEX_BUILD_FAILED
    assert exc.value.details is not None and exc.value.details["cause"] == "INCOMPLETE_STAGE"
    assert stage.staged == {} and b.builds()[0].status is BuildState.FAILED


# --- T26: ST02 lifecycle and publish guard ---------------------------------------------------


@pytest.mark.contract("T26", "SC12", "ST02", "A03")
def test_t26_lifecycle_events_and_illegal_transitions(container: Container) -> None:
    b = container.index_builder
    manifest = _manifest(container, "t06_table_ok")
    build, _ = b.build(_request(b, manifest.manifest_id))
    events = b.events(build.build_id)
    assert [(e.from_state, e.to_state) for e in events] == [
        (None, BuildState.STAGING),
        (BuildState.STAGING, BuildState.BUILDING),
        (BuildState.BUILDING, BuildState.VALIDATED),
    ]
    staging = BuildEvent(
        build_id=build.build_id, seq=0, from_state=None, to_state=BuildState.STAGING
    )
    for start, illegal in [
        (staging, BuildState.VALIDATED),
        (staging.next(BuildState.BUILDING), BuildState.PUBLISHED),
        (staging.next(BuildState.FAILED), BuildState.STAGING),
        (staging.next(BuildState.FAILED), BuildState.VALIDATED),
    ]:
        with pytest.raises(IllegalTransitionError):
            start.next(illegal)


@pytest.mark.contract("T26", "PC09", "SC12", "SC13", "ST02", "ER12")
def test_t26_validated_build_cannot_be_published_without_postbuild_proof(
    container: Container,
) -> None:
    b = container.index_builder
    manifest = _manifest(container, "t06_table_ok")
    build, members = b.build(_request(b, manifest.manifest_id))
    for refs in ([], ["0" * 64]):  # no proof, or a reference the server never recorded
        assert _code(b.validate_publish, build.build_id, refs, "owner") is (
            ErrorCode.POSTBUILD_CHECK_FAILED
        )
    checks = b.run_postbuild_checks(build.build_id)
    assert all(k.passed for k in checks)
    partial = [checks[0].check_id]
    assert _code(b.validate_publish, build.build_id, partial, "owner") is (
        ErrorCode.POSTBUILD_CHECK_FAILED
    )
    full = [k.check_id for k in checks]
    assert _code(b.validate_publish, build.build_id, full, "owner") is ErrorCode.BUILD_MODE_DENIED
    assert b.get(build.build_id).status is BuildState.VALIDATED  # never PUBLISHED
    assert BuildState.PUBLISHED not in {e.to_state for e in b.events(build.build_id)}
    assert b.members(build.build_id) == members


# --- T12: postbuild checks -------------------------------------------------------------------


def _exclude_a_list(c: Container, case: str) -> None:
    result = ingest(c, case)
    target = [b for b in result.document.blocks if b.kind is BlockKind.LIST][1]
    profile = c.qa_profiles["SYN_HTML_LISTS_V1"]
    c.assessments.record(
        result.run.parser_run_id,
        profile,
        ParseQA(
            status="WARN",
            findings=[
                *result.qa.findings,
                Finding(
                    code="REVIEWER_EXCLUDED",
                    severity=Severity.WARN,
                    message="reviewer excludes this list",
                    locator=target.locator,
                ),
            ],
            critical_omissions=[],
        ),
        assessor_kind=AssessorKind.HUMAN_REVIEW,
        permitted_exclusions=[
            *profile.permitted_exclusions,
            PermittedExclusion(
                finding_code="REVIEWER_EXCLUDED",
                locator=target.locator,
                reason="synthetic reviewer exclusion",
                excluded_from_index=True,
            ),
        ],
        reviewer_ref=REVIEWER,
        evidence_ref="evidence://synthetic/review-4",
        evidence_sha256=EVIDENCE["evidence://synthetic/review-4"],
    )


@pytest.mark.contract("T12", "PC09", "ER12", "A05", "A08")
def test_t12_qa_revision_after_build_fails_the_rebuild_check(reviewed: Container) -> None:
    b = reviewed.index_builder
    manifest = _manifest(reviewed, "t32_lists_complete")
    build, members = b.build(_request(b, manifest.manifest_id))
    assert all(k.passed for k in b.run_postbuild_checks(build.build_id))

    _exclude_a_list(reviewed, "t32_lists_complete")  # membership is now stale
    checks = {k.kind: k for k in b.run_postbuild_checks(build.build_id)}
    assert not checks[CheckKind.REBUILD_IDENTICAL].passed
    assert checks[CheckKind.REBUILD_IDENTICAL].failure == "STALE_CHUNKSET"
    refs = [k.check_id for k in checks.values()]
    assert _code(b.validate_publish, build.build_id, refs, "owner") is (
        ErrorCode.POSTBUILD_CHECK_FAILED
    )
    assert b.get(build.build_id).status is BuildState.VALIDATED  # kept, never eval-eligible
    assert b.members(build.build_id) == members  # records are immutable, not rewritten


@pytest.mark.contract("T12", "PC09", "ER12", "A08")
def test_t12_injected_unauthorized_member_fails_the_leakage_check(container: Container) -> None:
    b = container.index_builder
    build_a, _ = b.build(_request(b, _manifest(container, "t06_table_ok").manifest_id))
    build_b, members_b = b.build(
        _request(b, _manifest(container, "t32_lists_complete").manifest_id)
    )
    intruder = members_b[0].model_copy(update={"build_id": build_a.build_id})
    b._members[build_a.build_id][intruder.chunk_id] = intruder  # type: ignore[attr-defined]  # fault
    checks = {k.kind: k for k in b.run_postbuild_checks(build_a.build_id)}
    assert checks[CheckKind.MEMBERSHIP_LEAKAGE].failure == "UNAUTHORIZED_MEMBER"
    assert checks[CheckKind.REBUILD_IDENTICAL].failure == "MEMBERSHIP_CHANGED"
    refs = [k.check_id for k in checks.values()]
    assert _code(b.validate_publish, build_a.build_id, refs, "owner") is (
        ErrorCode.POSTBUILD_CHECK_FAILED
    )
    # a passed check of another build is no proof for this one
    other = [k.check_id for k in b.run_postbuild_checks(build_b.build_id)]
    assert _code(b.validate_publish, build_a.build_id, other, "owner") is (
        ErrorCode.POSTBUILD_CHECK_FAILED
    )


# --- determinism / idempotency (A03, A08) --------------------------------------------------


@pytest.mark.contract("PC08", "SC11", "SC12", "A02", "A03", "A08")
def test_build_is_deterministic_and_idempotent_across_containers() -> None:
    def run(order: list[str]) -> tuple[str, str, list[str]]:
        c = build_container(sleep=_no_sleep)
        manifest = _manifest(c, *order)
        b = c.index_builder
        first = b.build(_request(b, manifest.manifest_id))
        assert b.build(_request(b, manifest.manifest_id)) == first  # idempotent
        assert len(b.builds()) == 1 and len(b.events(first[0].build_id)) == 3
        return manifest.manifest_id, first[0].build_id, [r.chunk_id for r in first[1]]

    assert run(INDEXABLE) == run(list(reversed(INDEXABLE)))


# --- PR #3 review: deep immutability, manifest identity, server-authoritative scopes --------
# ``frozen=True`` only blocks field reassignment. These tests mutate nested collections and,
# as a deliberate bypass, call ``object.__setattr__`` on returned or stored objects.


def _build(b: IndexBuilder, manifest_id: str) -> Any:
    return b.build(
        BuildRequest(mode=BuildMode.SANDBOX_DEV, manifest_id=manifest_id, config_hash=b.config_hash)
    )


def _mutable_containers(value: Any, path: str = "") -> list[str]:
    """Paths of every list/dict/set reachable from a model (deep immutability probe)."""
    if isinstance(value, list | dict | set | bytearray):
        return [path or "<root>"]
    if isinstance(value, BaseModel):
        return [
            p
            for name in type(value).model_fields
            for p in _mutable_containers(getattr(value, name), f"{path}.{name}")
        ]
    if isinstance(value, tuple):
        return [p for i, v in enumerate(value) for p in _mutable_containers(v, f"{path}[{i}]")]
    return []


@pytest.mark.contract("T31", "SC10", "SC11", "SC12", "PR3-IMM")
def test_every_returned_m2a_record_is_deeply_immutable(container: Container) -> None:
    b = container.index_builder
    manifest = _manifest(container, "t06_table_ok", "t32_lists_complete")
    build, members = _build(b, manifest.manifest_id)
    checks = b.run_postbuild_checks(build.build_id)
    records: list[BaseModel] = [
        manifest,
        b.get_manifest(manifest.manifest_id),
        b.get(build.build_id),
        b.config,
        *members,
        *checks,
        *b.events(build.build_id),
        *b.stage_reports(build.build_id),
    ]
    assert {p for r in records for p in _mutable_containers(r)} == set()


@pytest.mark.contract("T31", "SC11", "PR3-IMM")
def test_codex_repro_returned_manifest_cannot_gain_a_scope(container: Container) -> None:
    b = container.index_builder
    created = _manifest(container, "t06_table_ok")
    original_scopes = created.sources[0].scope_ids
    for returned in (created, b.get_manifest(created.manifest_id), b.put_manifest(created)):
        with pytest.raises(AttributeError):
            returned.sources[0].scope_ids.append(uuid4())  # type: ignore[attr-defined]
        with pytest.raises(AttributeError):
            returned.sources.append(returned.sources[0])  # type: ignore[attr-defined]
        # deliberate bypass on the returned object: the store keeps its own copy
        object.__setattr__(returned.sources[0], "scope_ids", (*original_scopes, new_uuid4()))
    build, members = _build(b, created.manifest_id)
    assert build.status is BuildState.VALIDATED
    assert {r.allowed_scope_ids for r in members} == {original_scopes}
    assert b.get_manifest(created.manifest_id).sources[0].scope_ids == original_scopes
    assert all(k.passed for k in b.run_postbuild_checks(build.build_id))


@pytest.mark.contract("SC11", "PR3-IMM")
def test_put_manifest_rejects_content_that_does_not_hash_to_its_id(container: Container) -> None:
    b = container.index_builder
    good = _manifest(container, "t06_table_ok")
    widened = good.sources[0].model_copy(
        update={"scope_ids": (*good.sources[0].scope_ids, new_uuid4())}
    )
    for forged in (
        good.model_copy(update={"sources": (widened,)}),  # model_copy skips validation
        ApprovedSourceManifest.model_construct(**{**dict(good), "sources": (widened,)}),
    ):
        with pytest.raises(ContractError) as exc:
            b.put_manifest(forged)
        assert exc.value.code is ErrorCode.INPUT_INVALID
    assert b.get_manifest(good.manifest_id) == good


@pytest.mark.contract("SC11", "PR3-IMM")
def test_put_manifest_never_keeps_the_callers_object(container: Container) -> None:
    good = _manifest(container, "t06_table_ok")
    caller = ApprovedSourceManifest.model_validate(good.model_dump(mode="json"))
    fresh = IndexBuilder(  # empty store: the caller's manifest is the first one written
        container.chunker,
        container.runs,
        container.registry,
        container.index_builder.config,
        [ChunkSnapshotStage()],
    )
    returned = fresh.put_manifest(caller)
    assert returned is not caller
    object.__setattr__(caller.sources[0], "scope_ids", (new_uuid4(),))  # caller edits after
    assert fresh.get_manifest(good.manifest_id) == good
    build, members = _build(fresh, good.manifest_id)
    assert build.status is BuildState.VALIDATED
    assert {r.allowed_scope_ids for r in members} == {good.sources[0].scope_ids}


@pytest.mark.contract("SC11", "O2", "PR3-IMM")
def test_tampered_stored_manifest_is_an_integrity_fault(container: Container) -> None:
    b = container.index_builder
    manifest = _manifest(container, "t06_table_ok")
    built = _manifest(container, "t32_lists_complete")
    build, _ = _build(b, built.manifest_id)
    for stored in (manifest, built):  # fault injection into the store itself
        entry = b._manifests[stored.manifest_id].sources[0]  # type: ignore[attr-defined]
        object.__setattr__(entry, "scope_ids", (*entry.scope_ids, new_uuid4()))

    with pytest.raises(ImmutablePayloadConflict) as exc:
        _build(b, manifest.manifest_id)
    assert public_envelope(exc.value, new_uuid4(), IncidentLog()).code is ErrorCode.INTERNAL_ERROR
    assert [x.build_id for x in b.builds()] == [build.build_id]  # no new build record

    checks = b.run_postbuild_checks(build.build_id)
    assert [(k.kind, k.passed, k.failure) for k in checks] == [
        (CheckKind.REBUILD_IDENTICAL, False, "MANIFEST_INTEGRITY"),
        (CheckKind.MEMBERSHIP_LEAKAGE, False, "MANIFEST_INTEGRITY"),
    ]
    with pytest.raises(ContractError) as err:
        b.validate_publish(build.build_id, [k.check_id for k in checks], "owner")
    assert err.value.code is ErrorCode.POSTBUILD_CHECK_FAILED


@pytest.mark.contract("T31", "SC10", "PR3-IMM")
def test_returned_membership_cannot_change_stored_membership(container: Container) -> None:
    b = container.index_builder
    manifest = _manifest(container, "t36_long_table")
    build, built_members = _build(b, manifest.manifest_id)
    before = membership_sha256(b.members(build.build_id))
    first = built_members[0]
    for ref in (first, b.members(build.build_id)[0], b.member(build.build_id, first.chunk_id)):
        assert ref is not None
        with pytest.raises(AttributeError):
            ref.allowed_scope_ids.clear()  # type: ignore[union-attr]
        with pytest.raises(AttributeError):
            ref.span_refs.append(ref.span_refs[0])  # type: ignore[union-attr]
        object.__setattr__(ref, "allowed_scope_ids", ())
        object.__setattr__(ref, "span_refs", ())
    assert membership_sha256(b.members(build.build_id)) == before
    assert b.member(build.build_id, first.chunk_id) == b.members(build.build_id)[0]
    assert all(k.passed for k in b.run_postbuild_checks(build.build_id))


@pytest.mark.contract("T12", "SC10", "PR3-IMM")
@pytest.mark.parametrize(
    "field",
    [
        "allowed_scope_ids",
        "allowed_scope_ids_empty",
        "span_refs",
        "span_refs_reordered",
        "index_namespace",
        "scope_role",
        "admission_ref",
        "build_id",
        "source_variant_id",
        "rekeyed",
    ],
)
def test_tampered_stored_member_fails_the_postbuild_checks(
    container: Container, field: str
) -> None:
    b = container.index_builder
    build, members = _build(b, _manifest(container, "t36_cross_page_note").manifest_id)
    store = b._members[build.build_id]  # type: ignore[attr-defined]
    target = max(members, key=lambda r: len(r.span_refs or ()))  # a table + note chunk
    stored = store[target.chunk_id]
    other = ingest(container, "t32_lists_complete").run.source_variant_id
    tampered: dict[str, Any] = {
        "allowed_scope_ids": (*stored.allowed_scope_ids, new_uuid4()),
        "allowed_scope_ids_empty": (),
        "span_refs": (),
        "span_refs_reordered": stored.span_refs[::-1],
        "index_namespace": "candidate",
        "scope_role": "SYNTHETIC_TEST_ONLY",
        "admission_ref": new_uuid4(),
        "build_id": "e" * 64,
        "source_variant_id": other,
    }
    if field == "rekeyed":  # the same record filed under another chunk's key
        store[next(r.chunk_id for r in members if r.chunk_id != target.chunk_id)] = stored
    else:
        assert field != "span_refs_reordered" or len(stored.span_refs) > 1
        name = field.removesuffix("_empty").removesuffix("_reordered")
        object.__setattr__(stored, name, tampered[field])  # fault injection into the store
    checks = {k.kind: k for k in b.run_postbuild_checks(build.build_id)}
    assert checks[CheckKind.MEMBERSHIP_LEAKAGE].failure == "UNAUTHORIZED_MEMBER"
    assert checks[CheckKind.REBUILD_IDENTICAL].failure == "MEMBERSHIP_CHANGED"
    refs = [k.check_id for k in checks.values()]
    assert _code(b.validate_publish, build.build_id, refs, "owner") is (
        ErrorCode.POSTBUILD_CHECK_FAILED
    )


@pytest.mark.contract("T09", "A06", "PR3-IMM")
def test_build_config_is_owned_and_immutable(container: Container) -> None:
    config = BuildConfig(
        chunk_config_hash=container.chunker.config_hash, stages=[ChunkSnapshotStage.spec]
    )
    b = IndexBuilder(
        container.chunker, container.runs, container.registry, config, [ChunkSnapshotStage()]
    )
    expected = b.config_hash
    with pytest.raises(AttributeError):
        config.stages.append(ChunkSnapshotStage.spec)  # type: ignore[attr-defined]
    object.__setattr__(config, "tokenizer_id", "swapped-after-wiring")
    returned = b.config
    object.__setattr__(returned, "tokenizer_id", "swapped-on-the-returned-object")
    assert returned is not config and b.config.tokenizer_id is None
    assert b.config_hash == expected
    manifest = b.put_manifest(_manifest(container, "t06_table_ok"))
    build, _ = _build(b, manifest.manifest_id)
    assert build.config_hash == expected
    assert build.build_id == build_identity(manifest.manifest_id, expected, BuildMode.SANDBOX_DEV)


class _Stage:
    """Records the chunks it is given; with ``tamper`` it then edits them in place."""

    def __init__(self, name: str, *, tamper: bool = False) -> None:
        self.spec = StageSpec(name=name, version="1")
        self._tamper = tamper
        self.seen: list[Chunk] = []

    def stage(self, build_id: str, chunks: Sequence[Chunk]) -> StageReport:
        self.seen = [c.model_copy(deep=True) for c in chunks]
        ids = [c.chunk_id for c in chunks]
        if self._tamper:
            for chunk in chunks:
                chunk.locator_refs.clear()
                object.__setattr__(chunk, "text", "tampered")
        return StageReport(
            name=self.spec.name,
            version=self.spec.version,
            entry_count=len(ids),
            chunk_ids_sha256=chunk_ids_sha256(ids),
        )

    def discard(self, build_id: str) -> None:
        self.seen = []


@pytest.mark.contract("A05", "SC09", "PR3-IMM")
def test_a_stage_cannot_alter_stored_chunks_or_another_stages_input(
    container: Container,
) -> None:
    tampering, observer = _Stage("tampering", tamper=True), _Stage("observer")
    config = BuildConfig(
        chunk_config_hash=container.chunker.config_hash,
        stages=[tampering.spec, observer.spec],
    )
    b = IndexBuilder(
        container.chunker, container.runs, container.registry, config, [tampering, observer]
    )
    manifest = b.put_manifest(_manifest(container, "t06_table_ok"))
    build, members = _build(b, manifest.manifest_id)
    stored = [container.chunker.get_chunk(r.chunk_id) for r in members]
    assert all(c.text != "tampered" and c.locator_refs for c in stored)
    assert sorted(observer.seen, key=lambda c: c.chunk_id) == stored  # untouched input
    for ref, chunk in zip(members, stored, strict=True):
        assert tuple(chunk.locator_refs) == ref.span_refs
    assert all(k.passed for k in b.run_postbuild_checks(build.build_id))


@pytest.mark.contract("SC08", "SC09", "PR3-IMM")
def test_chunker_reads_are_copies(container: Container) -> None:
    result = ingest(container, "t36_long_table")
    request = ChunkRequest(
        parser_run_id=result.run.parser_run_id,
        config_hash=container.chunker.config_hash,
        allowlisted_spans=result.document.locators,
        build_mode=BuildMode.SANDBOX_DEV,
    )
    chunkset = container.chunker.chunk(request)  # first write of this chunk set
    ids = chunkset.chunk_ids
    assert chunkset.ordered_chunk_ids is not None
    chunkset.ordered_chunk_ids.clear()
    chunk = container.chunker.get_chunk(ids[0])
    original = chunk.model_copy(deep=True)
    chunk.locator_refs.clear()
    assert container.chunker.chunk(request).chunk_ids == ids
    assert container.chunker.get_chunk(ids[0]) == original
    # and a build over the same extraction still validates with the original chunk set
    manifest = _manifest(container, "t36_long_table")
    entry: ApprovedVariantEntry = manifest.sources[0]
    assert entry.chunkset_id == chunkset.chunkset_id
    build, members = _build(container.index_builder, manifest.manifest_id)
    assert build.status is BuildState.VALIDATED
    assert sorted(r.chunk_id for r in members) == sorted(ids)
    assert ApprovedSourceManifest.create(SANDBOX_POLICY, [entry]).manifest_id == (
        manifest.manifest_id
    )


def _forged(manifest: ApprovedSourceManifest, scope_ids: Any) -> ApprovedSourceManifest:
    """An attacker-built manifest: chosen scopes, hash recomputed correctly over them."""
    entry = manifest.sources[0].model_copy(update={"scope_ids": tuple(scope_ids)})
    return ApprovedSourceManifest.create(SANDBOX_POLICY, [entry])


@pytest.mark.contract("T31", "SC10", "SC11", "ER08", "PR3-IMM")
@pytest.mark.parametrize("kind", ["extra", "replaced", "empty", "foreign"])
def test_forged_manifest_with_recomputed_hash_cannot_change_scopes(
    container: Container, kind: str
) -> None:
    b = container.index_builder
    good = _manifest(container, "t06_table_ok")
    own = good.sources[0].scope_ids
    foreign = ingest(container, "t32_lists_complete").run.source_variant_id
    scopes = {
        "extra": (*own, uuid4()),
        "replaced": (uuid4(),),
        "empty": (),
        "foreign": tuple(s.scope_id for s in container.registry.scopes_for(foreign)),
    }[kind]
    forged = b.put_manifest(_forged(good, scopes))  # storing is not authorization
    assert forged.manifest_id != good.manifest_id
    assert _code(b.build, _request(b, forged.manifest_id)) is ErrorCode.SCOPE_DISALLOWED
    assert b.builds() == []  # no build record, no membership
    build, members = b.build(_request(b, good.manifest_id))  # positive control
    assert build.status is BuildState.VALIDATED
    assert {r.allowed_scope_ids for r in members} == {own}


@pytest.mark.contract("SC11", "E5", "PR3-IMM")
def test_reordered_or_duplicated_collections_are_rejected(container: Container) -> None:
    b = container.index_builder
    good = _manifest(container, "t06_table_ok", "t32_lists_complete")
    data = good.model_dump(mode="json")
    t32 = next(e for e in data["sources"] if len(e["allowlisted_spans"]) > 1)
    variants: list[list[Any]] = [
        data["sources"][::-1],  # entries out of canonical order
        [*data["sources"], data["sources"][0]],  # duplicated entry
        [
            {**e, "allowlisted_spans": e["allowlisted_spans"][::-1]} if e is t32 else e
            for e in data["sources"]
        ],  # spans out of canonical order
        [
            {**e, "allowlisted_spans": [*e["allowlisted_spans"], e["allowlisted_spans"][0]]}
            if e is t32
            else e
            for e in data["sources"]
        ],  # duplicated span
    ]
    for sources in variants:
        payload = {**data, "sources": sources}
        payload.pop("manifest_id")
        recomputed = {"manifest_id": manifest_identity(payload), **payload}
        with pytest.raises(ValidationError):
            ApprovedSourceManifest.model_validate(recomputed)
        unvalidated = ApprovedSourceManifest.model_construct(
            manifest_id=recomputed["manifest_id"],
            policy_hash=good.policy_hash,
            # an entry alone accepts any order; canonical order is a manifest-level rule
            sources=tuple(ApprovedVariantEntry.model_validate(s) for s in sources),
            snapshot_name=None,
            approved_at=None,
        )
        assert _code(b.put_manifest, unvalidated) is ErrorCode.INPUT_INVALID
    assert [m.manifest_id for m in b._manifests.values()] == [good.manifest_id]  # type: ignore[attr-defined]
