"""PR #3 review: caller-held references must not change stored manifests, membership,
build config or chunks (SC10/SC11 immutability, content addressing, scope isolation).

``frozen=True`` only blocks field reassignment; these tests mutate nested collections and,
as a deliberate bypass, call ``object.__setattr__`` on returned or stored objects.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import uuid4

import pytest
from pydantic import BaseModel

from conftest import ingest
from sarag.app.bootstrap import Container
from sarag.app.errors import IncidentLog, public_envelope
from sarag.contracts.errors import ContractError, ErrorCode, ImmutablePayloadConflict
from sarag.contracts.ids import new_uuid4
from sarag.domain.index.builder import ChunkSnapshotStage, IndexBuilder, StageReport
from sarag.domain.index.builds import (
    SANDBOX_POLICY,
    ApprovedSourceManifest,
    ApprovedVariantEntry,
    BuildConfig,
    BuildRequest,
    BuildState,
    CheckKind,
    SandboxEntryRequest,
    StageSpec,
    chunk_ids_sha256,
    membership_sha256,
)
from sarag.domain.index.models import BuildMode, Chunk, ChunkRequest


def _manifest(c: Container, *cases: str) -> ApprovedSourceManifest:
    entries = []
    for case in cases:
        r = ingest(c, case)
        entries.append(
            SandboxEntryRequest(
                parser_run_id=r.run.parser_run_id, allowlisted_spans=r.document.locators
            )
        )
    return c.index_builder.create_sandbox_manifest(entries)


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
@pytest.mark.parametrize("field", ["allowed_scope_ids", "span_refs"])
def test_tampered_stored_member_fails_both_postbuild_checks(
    container: Container, field: str
) -> None:
    b = container.index_builder
    build, members = _build(b, _manifest(container, "t06_table_ok").manifest_id)
    stored = b._members[build.build_id][members[0].chunk_id]  # type: ignore[attr-defined]
    widened = (*stored.allowed_scope_ids, new_uuid4()) if field == "allowed_scope_ids" else ()
    object.__setattr__(stored, field, widened)  # fault injection into the store itself
    checks = {k.kind: k for k in b.run_postbuild_checks(build.build_id)}
    assert checks[CheckKind.MEMBERSHIP_LEAKAGE].failure == "UNAUTHORIZED_MEMBER"
    assert checks[CheckKind.REBUILD_IDENTICAL].failure == "MEMBERSHIP_CHANGED"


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
    assert b.config is not config and b.config.tokenizer_id is None
    assert b.config_hash == expected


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
