"""RB-5, V3.2 r3.2 V32-04a/b/c: ChunkSet/Chunk identity (T-RB5-a..h).

The expected identities are recomputed here straight from the r3.2 text (envelope E1,
canonical JSON E2, explicit nulls E3, locator sets E5, schema_version "v2" E6), independently
of the production helpers.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from conftest import EVIDENCE, REVIEWER, ingest
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ImmutablePayloadConflict
from sarag.contracts.ids import new_uuid4
from sarag.contracts.locators import TypedLocator
from sarag.domain.index.models import BuildMode, Chunk, ChunkRequest, ChunkSet
from sarag.domain.knowledge.models import (
    AssessorKind,
    BlockKind,
    Finding,
    ParseQA,
    PermittedExclusion,
    Severity,
)
from sarag.domain.knowledge.pipeline import IngestionResult


def _cj(payload: Any) -> bytes:  # E2
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _e1(kind: str, payload: Any) -> str:  # E1 + E6
    return hashlib.sha256(
        _cj({"schema_version": "v2", "kind": kind, "payload": payload})
    ).hexdigest()


def _locator_set(locators: list[TypedLocator]) -> list[Any]:  # E4 + E5
    encoded = {_cj(loc.model_dump(mode="json")): loc.model_dump(mode="json") for loc in locators}
    return [encoded[k] for k in sorted(encoded)]


def expected_chunk_id(chunk: Chunk) -> str:  # V32-04c
    payload = chunk.model_dump(mode="json")
    del payload["chunk_id"]
    assert set(payload) == {
        "chunkset_id",
        "source_variant_id",
        "ordinal",
        "text",
        "text_sha256",
        "locator_refs",
        "block_ids",
        "header_context",
        "scope_ids",
    }
    return _e1("chunk", payload)


def expected_chunkset_id(
    result: IngestionResult,
    chunk_config_hash: str,
    spans: list[TypedLocator],
    excluded: list[TypedLocator],
) -> str:  # V32-04b
    return _e1(
        "chunkset",
        {
            "parser_run_id": result.run.parser_run_id,
            "clean_sha256": result.run.clean_sha256,
            "chunk_config_hash": chunk_config_hash,
            "allowlisted_spans": _locator_set(spans),
            "excluded_from_index": _locator_set(excluded),
        },
    )


def _chunk(c: Container, result: IngestionResult, spans: list[TypedLocator]) -> ChunkSet:
    return c.chunker.chunk(
        ChunkRequest(
            parser_run_id=result.run.parser_run_id,
            config_hash=c.chunker.config_hash,
            allowlisted_spans=spans,
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )


def _records(c: Container, cs: ChunkSet) -> list[Chunk]:
    return [c.chunker.get_chunk(i) for i in cs.chunk_ids]


@pytest.mark.contract("T-RB5-a", "RB5", "V32-04")
def test_two_allowlists_give_two_chunk_sets_without_er25(container: Container) -> None:
    result = ingest(container, "t32_lists_complete")
    spans = list(result.document.locators)
    first = _chunk(container, result, spans)
    second = _chunk(container, result, spans[:-1])  # r3.1: IMMUTABLE_PAYLOAD_CONFLICT (ER25)
    assert first.chunkset_id != second.chunkset_id
    assert not set(first.chunk_ids) & set(second.chunk_ids)
    assert all(ch.chunkset_id == first.chunkset_id for ch in _records(container, first))
    assert all(ch.chunkset_id == second.chunkset_id for ch in _records(container, second))


@pytest.mark.contract("T-RB5-b", "RB5", "V32-04", "V32-07")
def test_qa_revision_changing_exclusions_adds_a_new_chunk_set(reviewed: Container) -> None:
    c = reviewed
    result = ingest(c, "t32_lists_complete")
    spans = list(result.document.locators)
    old = _chunk(c, result, spans)
    old_records = [ch.model_copy() for ch in _records(c, old)]

    target = [b for b in result.document.blocks if b.kind is BlockKind.LIST][1]
    finding = Finding(
        code="REVIEWER_EXCLUDED",
        severity=Severity.WARN,
        message="reviewer excludes this list",
        locator=target.locator,
    )
    profile = c.qa_profiles["SYN_HTML_LISTS_V1"]
    c.assessments.record(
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
                excluded_from_index=True,
            ),
        ],
        reviewer_ref=REVIEWER,
        evidence_ref="evidence://synthetic/review-5",
        evidence_sha256=EVIDENCE["evidence://synthetic/review-5"],
    )
    new = _chunk(c, result, spans)  # r3.1: ER25 on the shared first chunk
    assert new.chunkset_id != old.chunkset_id
    assert all(target.block_id not in ch.block_ids for ch in _records(c, new))  # type: ignore[operator]
    assert [c.chunker.get_chunk(ch.chunk_id) for ch in old_records] == old_records  # unchanged


@pytest.mark.contract("T-RB5-c", "RB5", "V32-04")
def test_identical_rerun_is_idempotent(container: Container) -> None:
    result = ingest(container, "t36_long_table")
    spans = list(result.document.locators)
    first = _chunk(container, result, spans)
    records = [ch.model_dump(mode="json") for ch in _records(container, first)]
    again = _chunk(container, result, spans)
    assert again == first
    assert [ch.model_dump(mode="json") for ch in _records(container, again)] == records


@pytest.mark.contract("T-RB5-d", "RB5", "V32-04")
@pytest.mark.parametrize("case", ["t06_table_ok", "t36_long_table", "t32_lists_complete"])
def test_ids_recompute_exactly_from_stored_records(container: Container, case: str) -> None:
    result = ingest(container, case)
    spans = list(result.document.locators)
    cs = _chunk(container, result, spans)
    excluded = [
        f.locator
        for e in result.assessment.permitted_exclusions or []
        if e.excluded_from_index
        for f in result.assessment.findings
        if e.covers(f) and f.locator is not None
    ]
    assert cs.chunkset_id == expected_chunkset_id(
        result, container.chunker.config_hash, spans, excluded
    )
    for ch in _records(container, cs):
        assert ch.chunk_id == expected_chunk_id(ch)
        assert ch.text_sha256 == hashlib.sha256(ch.text.encode("utf-8")).hexdigest()
        assert ch.block_ids  # always set (V32-04c)


@pytest.mark.contract("T-RB5-e", "T-R1-d", "RB5", "O2")
def test_existing_chunk_id_with_any_changed_field_is_rejected(container: Container) -> None:
    result = ingest(container, "t06_table_ok")
    cs = _chunk(container, result, list(result.document.locators))
    stored = container.chunker.get_chunk(cs.chunk_ids[0])
    for change in (
        {"text": stored.text + " tampered"},
        {"block_ids": []},
        {"scope_ids": [new_uuid4()]},
        {"chunkset_id": "f" * 64},
    ):
        with pytest.raises(ImmutablePayloadConflict):
            container.chunker._put(  # type: ignore[attr-defined]
                container.chunker._chunks,  # type: ignore[attr-defined]
                stored.chunk_id,
                stored.model_copy(update=change),
                "chunk",
            )
        assert container.chunker.get_chunk(stored.chunk_id) == stored
    forged = stored.model_copy(update={"chunk_id": "e" * 64})  # fresh ID, fields don't hash to it
    with pytest.raises(ImmutablePayloadConflict):
        container.chunker._put(  # type: ignore[attr-defined]
            container.chunker._chunks,  # type: ignore[attr-defined]
            forged.chunk_id,
            forged,
            "chunk",
        )
    assert forged.chunk_id not in container.chunker._chunks  # type: ignore[attr-defined]


@pytest.mark.contract("T-RB5-f", "RB5", "V32-04")
def test_span_order_and_exact_duplicates_do_not_change_ids(container: Container) -> None:
    result = ingest(container, "t32_lists_complete")
    spans = list(result.document.locators)
    base = _chunk(container, result, spans)
    shuffled = _chunk(container, result, [*reversed(spans), spans[0], spans[-1]])
    assert shuffled == base


@pytest.mark.contract("T-RB5-g", "RB5", "V32-04")
def test_null_and_empty_list_are_distinct(container: Container) -> None:
    result = ingest(container, "t06_table_ok")
    cs = _chunk(container, result, list(result.document.locators))
    ch = container.chunker.get_chunk(cs.chunk_ids[0])
    assert ch.scope_ids is None
    ids = {
        expected_chunk_id(ch),
        expected_chunk_id(ch.model_copy(update={"scope_ids": []})),
        expected_chunk_id(ch.model_copy(update={"scope_ids": [new_uuid4()]})),
    }
    assert len(ids) == 3 and ch.chunk_id == expected_chunk_id(ch)
    # excluded_from_index is always present: [] is hashed, never omitted
    omitted = hashlib.sha256(
        _cj(
            {
                "schema_version": "v2",
                "kind": "chunkset",
                "payload": {
                    "parser_run_id": result.run.parser_run_id,
                    "clean_sha256": result.run.clean_sha256,
                    "chunk_config_hash": container.chunker.config_hash,
                    "allowlisted_spans": _locator_set(list(result.document.locators)),
                },
            }
        )
    ).hexdigest()
    assert cs.chunkset_id != omitted
    assert cs.chunkset_id == expected_chunkset_id(
        result, container.chunker.config_hash, list(result.document.locators), []
    )
