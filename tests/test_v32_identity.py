"""V3.2 identity, lineage and idempotency: V32-01/02/04/06/12 (N1, N2, N3, R1, R5, O2, O7)."""

from __future__ import annotations

import threading
import unicodedata
from uuid import UUID

import pytest
from pydantic import ValidationError

from conftest import case_of, ingest, make_parser
from sarag.adapters.parsers.pdf import PdfParserAdapter, PdfParserConfig
from sarag.app.bootstrap import Container
from sarag.app.errors import IncidentLog, public_envelope
from sarag.contracts.errors import ContractError, ErrorCode, ImmutablePayloadConflict
from sarag.contracts.ids import SCHEMA_VERSION, new_uuid4
from sarag.contracts.locators import HtmlLocator
from sarag.domain.index.models import BuildMode, ChunkRequest
from sarag.domain.knowledge.models import ParseRequest
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION, clean_content_hash
from sarag.domain.knowledge.parsing import request_digest
from sarag.domain.source.models import SourceVariant
from sarag.domain.source.registry import InMemorySourceRegistry


def _request(c: Container, case: str, **overrides: object) -> ParseRequest:
    k = case_of(c, case)
    variant = c.registry.get_variant(k.source_id, UUID(k.variant_id))
    artifact = c.registry.get_artifact(variant.artifact_id)
    return ParseRequest(
        source_variant_id=variant.source_variant_id,
        artifact_id=artifact.artifact_id,
        sha256=variant.raw_sha256,
        mime=artifact.mime,
        parser_config_hash=c.parser_profiles[k.parser_profile].config_hash,
    ).model_copy(update=overrides)


# N1 / V32-01 -----------------------------------------------------------------------------
@pytest.mark.contract("T-N1-a", "T-N1-b", "V32-01")
def test_variant_id_is_an_alias_of_source_variant_id(container: Container) -> None:
    canonical = _request(container, "t06_table_ok")
    data = canonical.model_dump(mode="json")
    legacy = {**{k: v for k, v in data.items() if k != "source_variant_id"}}
    legacy["variant_id"] = data["source_variant_id"]
    assert ParseRequest.model_validate(legacy) == canonical
    assert (
        ParseRequest.model_validate({**data, "variant_id": data["source_variant_id"]}) == canonical
    )
    assert (
        "variant_id" not in canonical.model_dump()
        and canonical.variant_id == canonical.source_variant_id
    )
    with pytest.raises(ValidationError):
        ParseRequest.model_validate({**data, "variant_id": str(new_uuid4())})

    result = ingest(container, "t06_table_ok")
    [scope] = container.registry.scopes_for(result.run.source_variant_id)
    assert result.run.source_variant_id == canonical.source_variant_id == scope.source_variant_id


# R1 / V32-02, V32-04 -------------------------------------------------------------------------
@pytest.mark.contract("T-R1-c", "V32-02")
def test_parser_version_or_config_change_yields_a_new_parser_run_id(container: Container) -> None:
    class NextVersion(PdfParserAdapter):
        parser_version = "99"

    base = PdfParserAdapter(PdfParserConfig(table_header_rows=1))
    other_config = PdfParserAdapter(PdfParserConfig(table_header_rows=2))
    parser, runs = make_parser(container, [base, other_config, NextVersion()])
    req = _request(container, "t06_table_ok")
    ids = {
        parser.parse(req.model_copy(update={"parser_config_hash": a.config_hash})).parser_run_id
        for a in (base, other_config, NextVersion())
    }
    assert len(ids) == 3 and {r.parser_run_id for r in runs.all()} == ids  # all retained


@pytest.mark.contract("T-R1-d", "V32-04", "O2")
def test_same_id_with_different_payload_is_rejected_never_overwritten(
    container: Container,
) -> None:
    result = ingest(container, "t06_table_ok")
    stored = container.runs.document(result.run.parser_run_id)
    assert stored is not None
    tampered = stored.model_copy(update={"blocks": stored.blocks[:-1]})
    with pytest.raises(ImmutablePayloadConflict) as exc:
        container.runs.put_document(tampered)
    assert container.runs.document(result.run.parser_run_id) == stored  # unchanged

    chunkset = container.chunker.chunk(
        ChunkRequest(
            parser_run_id=result.run.parser_run_id,
            config_hash=container.chunker.config_hash,
            allowlisted_spans=result.document.locators,
            build_mode=BuildMode.SANDBOX_DEV,
        )
    )
    first = container.chunker.get_chunk(chunkset.chunk_ids[0])
    with pytest.raises(ImmutablePayloadConflict):
        container.chunker._put(  # the chunk store's write path
            container.chunker._chunks,
            first.chunk_id,
            first.model_copy(update={"block_ids": []}),
            "chunk",
        )
    assert container.chunker.get_chunk(first.chunk_id) == first

    incidents = IncidentLog()
    trace = new_uuid4()
    envelope = public_envelope(exc.value, trace, incidents)
    assert envelope.code is ErrorCode.INTERNAL_ERROR and envelope.details is None
    assert envelope.message == "internal error" and result.run.parser_run_id not in envelope.message
    assert envelope.code is not ErrorCode.IDEMPOTENCY_CONFLICT
    [incident] = incidents.records
    assert incident["diagnostic"] == "IMMUTABLE_PAYLOAD_CONFLICT"
    assert incident["trace_id"] == str(trace) and incident["record_kind"] == "canonical_document"


# O7 -------------------------------------------------------------------------------------------
@pytest.mark.contract("T-O7-a", "V32-02", "T04")
def test_raw_sha_must_match_sc02_and_stored_bytes(container: Container) -> None:
    with pytest.raises(ContractError) as exc:
        container.parser.parse(_request(container, "t06_table_ok", sha256="f" * 64))
    assert exc.value.code is ErrorCode.HASH_MISMATCH

    real_read = container.store.read
    container.store.read = lambda ref: real_read(ref)[:-1] + b"X"  # type: ignore[method-assign]
    with pytest.raises(ContractError) as exc:
        container.parser.parse(_request(container, "t06_table_ok"))
    assert exc.value.code is ErrorCode.HASH_MISMATCH
    assert container.runs.all() == []  # no extraction created


# N2 / V32-05 ----------------------------------------------------------------------------------
@pytest.mark.contract("T-N2-a", "V32-05")
def test_content_changing_remediation_gets_new_id_and_keeps_old_hold(
    container: Container,
) -> None:
    held = ingest(container, "t06_table_missing_header")
    assert held.assessment.status == "HOLD"
    k = case_of(container, "t06_table_missing_header")
    fixed = container.pipeline.ingest(
        k.source_id,
        UUID(k.variant_id),
        container.parser_profiles["pdf_h2_r1"].config_hash,  # changed parser config
        container.qa_profiles[k.qa_profile],
    )
    assert fixed.run.parser_run_id != held.run.parser_run_id
    assert container.runs.find(held.run.parser_run_id) == held.run
    assert container.assessments.effective(held.run.parser_run_id) == held.assessment


# N3 / V32-06 ----------------------------------------------------------------------------------
@pytest.mark.contract("T-N3-a", "V32-06")
def test_concurrent_identical_requests_create_one_extraction(container: Container) -> None:
    results: list[object] = []
    errors: list[BaseException] = []

    def work() -> None:
        try:
            results.append(ingest(container, "t36_long_table").document)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and len(results) == 8 and all(r == results[0] for r in results)
    [run] = container.runs.all()
    assert len(container.runs.attempts(run.parser_run_id)) == 1


@pytest.mark.contract("T-N3-b", "T-N3-c", "V32-06", "D3")
def test_same_key_with_different_digest_is_an_idempotency_conflict(container: Container) -> None:
    first = ingest(container, "t06_table_ok")
    request = _request(container, "t06_table_ok")
    assert request_digest(request) == first.run.request_digest
    legacy = ParseRequest.model_validate(
        {
            **request.model_dump(mode="json", exclude={"source_variant_id"}),
            "variant_id": str(request.source_variant_id),
        }
    )
    assert request_digest(legacy) == request_digest(request)  # alias, no trace/time inputs
    with pytest.raises(ContractError) as exc:
        container.parser.parse(request.model_copy(update={"mime": "application/x-pdf"}))
    assert exc.value.code is ErrorCode.IDEMPOTENCY_CONFLICT
    assert container.runs.document(first.run.parser_run_id) == first.document


@pytest.mark.contract("T-N3-d", "T-N1-a", "V32-06")
def test_two_variants_sharing_one_artifact_get_two_extractions(container: Container) -> None:
    k = case_of(container, "t06_table_ok")
    original = container.registry.get_variant(k.source_id, UUID(k.variant_id))
    twin = SourceVariant.model_validate({**original.model_dump(), "source_variant_id": new_uuid4()})
    registry = InMemorySourceRegistry(
        [container.registry.get_source(k.source_id)],
        [container.registry.get_artifact(original.artifact_id)],
        [original, twin],
    )
    adapter = container.parser_profiles[k.parser_profile]
    shared, _ = make_parser(container, [adapter], registry=registry)
    docs = [
        shared.parse(_request(container, "t06_table_ok", source_variant_id=v.source_variant_id))
        for v in (original, twin)
    ]
    assert docs[0].parser_run_id != docs[1].parser_run_id
    assert docs[0].clean_sha256 == docs[1].clean_sha256  # same bytes, same clean content


# R5 / V32-12, N-E2 ----------------------------------------------------------------------------
def _chunk_ids(c: Container, case: str) -> list[str]:
    result = ingest(c, case)
    return c.chunker.chunk(
        ChunkRequest(
            parser_run_id=result.run.parser_run_id,
            config_hash=c.chunker.config_hash,
            allowlisted_spans=result.document.locators,
            build_mode=BuildMode.SANDBOX_DEV,
        )
    ).chunk_ids


@pytest.mark.contract("T-R5-a", "T-R5-c", "V32-12", "N-E2")
def test_nfc_nfd_artifacts_share_clean_hash_but_not_lineage_ids(container: Container) -> None:
    nfc = ingest(container, "r5_vi_nfc")
    nfd = ingest(container, "r5_vi_nfd")
    assert nfc.run.raw_sha256 != nfd.run.raw_sha256
    raw_nfd = container.store.read(
        container.registry.get_artifact(nfd.run.artifact_id).immutable_ref
    ).decode("utf-8")
    assert not unicodedata.is_normalized("NFC", raw_nfd)  # raw bytes kept as captured
    assert [b.text for b in nfc.document.blocks] == [b.text for b in nfd.document.blocks]
    assert all(unicodedata.is_normalized("NFC", b.text) for b in nfd.document.blocks)
    assert nfc.document.clean_sha256 == nfd.document.clean_sha256
    assert nfc.run.parser_run_id != nfd.run.parser_run_id
    assert {b.block_id for b in nfc.document.blocks}.isdisjoint(
        b.block_id for b in nfd.document.blocks
    )
    assert set(_chunk_ids(container, "r5_vi_nfc")).isdisjoint(_chunk_ids(container, "r5_vi_nfd"))


@pytest.mark.contract("T-R5-b", "V32-12")
def test_normalizer_version_is_pinned_in_config_hash(
    container: Container, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = container.parser_profiles["html_default"]
    before = adapter.config_hash
    first = ingest(container, "r5_vi_nfc").run.parser_run_id
    monkeypatch.setitem(TEXT_NORMALIZATION, "normalizer_version", "2")
    assert adapter.config_hash != before
    parser, _ = make_parser(container, [adapter])
    second = parser.parse(_request(container, "r5_vi_nfc", parser_config_hash=adapter.config_hash))
    assert second.parser_run_id != first
    assert SCHEMA_VERSION == "v1"  # no schema_version bump for normalization


@pytest.mark.contract("N-E2", "TS-08")
def test_clean_hash_tracks_structure_but_not_locator_provenance(container: Container) -> None:
    ok = ingest(container, "t06_table_ok").document
    no_header = ingest(container, "t06_table_missing_header").document
    no_note = ingest(container, "t06_table_missing_note").document
    assert len({ok.clean_sha256, no_header.clean_sha256, no_note.clean_sha256}) == 3

    html = ingest(container, "r5_vi_nfc").document
    moved = [
        b.model_copy(
            update={
                "locator": HtmlLocator(element_path=b.locator.element_path, capture_ref="sha256:x")
            }  # type: ignore[union-attr]
        )
        for b in html.blocks
    ]
    assert clean_content_hash(moved) == html.clean_sha256
    relabelled = [moved[0].model_copy(update={"text": moved[0].text + "!"}), *moved[1:]]
    assert clean_content_hash(relabelled) != html.clean_sha256
