"""PC07 / SC08 / SC09 / SC28: deterministic, allowlist-bounded chunking; PC05 idempotency."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import ingest
from sarag.app.bootstrap import Container, build_container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.index.models import BuildMode, ChunkConfig, ChunkRequest, ChunkSet
from sarag.domain.knowledge.models import BlockKind


def _chunkset(c: Container, case: str, **overrides: object) -> ChunkSet:
    result = ingest(c, case)
    request = ChunkRequest(
        parser_run_id=result.run.parser_run_id,
        config_hash=c.chunker.config_hash,
        allowlisted_spans=result.document.locators,
        build_mode=BuildMode.SANDBOX_DEV,
    )
    return c.chunker.chunk(request.model_copy(update=overrides))


def _records(c: Container, case: str) -> dict[str, Any]:
    result = ingest(c, case)
    chunkset = _chunkset(c, case)
    return {
        "document": result.document.model_dump(mode="json"),
        "chunkset": chunkset.model_dump(mode="json"),
        "chunks": [c.chunker.get_chunk(i).model_dump(mode="json") for i in chunkset.chunk_ids],
    }


@pytest.mark.contract("PC07", "SC28", "DATA5", "T-R1-a")
@pytest.mark.parametrize(
    "case", ["t06_table_ok", "t36_cross_page_note", "t36_long_table", "t32_lists_complete"]
)
def test_rebuild_reproduces_identical_ids_and_full_records(case: str) -> None:
    """R1: same input/config/version -> same parser_run_id, block_ids and complete records.

    M1 only compared chunk_ids, which hid block_ids changing with a random run UUID.
    """
    first = _records(build_container(), case)
    second = _records(build_container(), case)
    assert first == second
    assert first["document"]["parser_run_id"] == first["chunkset"]["parser_run_id"]


@pytest.mark.contract("PC07", "SC28")
def test_changed_chunk_config_changes_ids() -> None:
    small = build_container(chunk_config=ChunkConfig(max_chars=40))
    a = _chunkset(build_container(), "t32_lists_complete")
    b = _chunkset(small, "t32_lists_complete")
    assert a.chunk_config_hash != b.chunk_config_hash
    assert a.chunkset_id != b.chunkset_id
    assert set(a.chunk_ids).isdisjoint(b.chunk_ids)


@pytest.mark.contract("PC07")
def test_config_hash_mismatch_is_rejected(container: Container) -> None:
    with pytest.raises(ContractError) as exc:
        _chunkset(container, "t06_table_ok", config_hash="0" * 64)
    assert exc.value.code is ErrorCode.CHUNK_CONFIG_INVALID


@pytest.mark.contract("PC07")
def test_empty_or_non_matching_allowlist_is_disallowed(container: Container) -> None:
    with pytest.raises(ContractError) as exc:
        _chunkset(container, "t06_table_ok", allowlisted_spans=[])
    assert exc.value.code is ErrorCode.SCOPE_DISALLOWED
    elsewhere = PdfLocator(page=9, bbox=BBox(x0=0, top=0, x1=600, bottom=900))
    with pytest.raises(ContractError) as exc:
        _chunkset(container, "t06_table_ok", allowlisted_spans=[elsewhere])
    assert exc.value.code is ErrorCode.SCOPE_DISALLOWED


@pytest.mark.contract("PC07", "T36", "T-R2-d")
def test_table_allowlisted_without_its_exception_fails_closed(container: Container) -> None:
    result = ingest(container, "t36_cross_page_note")
    page1_only = PdfLocator(page=1, bbox=BBox(x0=0, top=0, x1=600, bottom=900))
    with pytest.raises(ContractError) as exc:
        container.chunker.chunk(
            ChunkRequest(
                parser_run_id=result.run.parser_run_id,
                config_hash=container.chunker.config_hash,
                allowlisted_spans=[page1_only],
                build_mode=BuildMode.SANDBOX_DEV,
            )
        )
    assert exc.value.code is ErrorCode.CRITICAL_CONTENT_LOSS


@pytest.mark.contract("PC07", "SC09", "T-N1-a")
def test_chunks_carry_variant_provenance_and_stay_in_one_section(container: Container) -> None:
    result = ingest(container, "t32_lists_complete")
    cs = _chunkset(container, "t32_lists_complete")
    blocks = {b.block_id: b for b in result.document.blocks}
    for chunk_id in cs.chunk_ids:
        chunk = container.chunker.get_chunk(chunk_id)
        assert chunk.chunkset_id == cs.chunkset_id
        assert chunk.source_variant_id == result.run.source_variant_id
        sections = {tuple(blocks[b].section_path or []) for b in chunk.block_ids or []}
        assert len(sections) == 1
        assert chunk.locator_refs == [blocks[b].locator for b in chunk.block_ids or []]
    assert any(b.kind is BlockKind.LIST for b in result.document.blocks)


@pytest.mark.contract("PC05", "T-N3-a")
def test_parse_is_idempotent_for_same_variant_bytes_and_config(container: Container) -> None:
    first = ingest(container, "t06_table_ok")
    second = ingest(container, "t06_table_ok")
    assert first.run.parser_run_id == second.run.parser_run_id
    assert first.document == second.document
    assert first.assessment == second.assessment  # submission_key dedup, no new revision
    assert len(container.runs.all()) == 1
    assert len(container.runs.attempts(first.run.parser_run_id)) == 1
