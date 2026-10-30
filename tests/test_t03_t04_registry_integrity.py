"""T03 (registry alias lineage) and T04 (exact SHA, quarantine, archive recovery)."""

from __future__ import annotations

import io
import zipfile
from uuid import UUID

import pytest

from sarag.adapters.artifact_store import InMemoryArtifactStore
from sarag.app.bootstrap import Container
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import new_uuid4, sha256_hex
from sarag.domain.knowledge.models import ParseRequest
from sarag.domain.source.intake import ArtifactIntake
from sarag.domain.source.models import CaptureKind
from sarag.domain.source.registry import InMemorySourceRegistry


def _case(c: Container, name: str) -> tuple[str, UUID]:
    case = next(k for k in c.cases if k.name == name)
    return case.source_id, UUID(case.variant_id)


@pytest.mark.contract("T03", "PC03")
@pytest.mark.evidence("T03")
def test_alias_resolves_without_inflating_registry(container: Container) -> None:
    reg = container.registry
    count = reg.source_count
    _, variant_id = _case(container, "t03_alias_capture")
    by_id = reg.get_variant("SRC056", variant_id)
    by_alias = reg.get_variant("SRC056_SUP1", variant_id)
    assert by_alias == by_id and by_alias.source_id == "SRC056"
    assert reg.get_source("SRC056_SUP1").source_id == "SRC056"
    assert reg.source_count == count == 4


@pytest.mark.contract("T03", "PC03")
def test_unknown_source_is_not_auto_registered(container: Container) -> None:
    reg = container.registry
    count = reg.source_count
    with pytest.raises(ContractError) as exc:
        reg.get_variant("SRC178", new_uuid4())
    assert exc.value.code is ErrorCode.SOURCE_NOT_FOUND
    assert reg.source_count == count


@pytest.mark.contract("T03", "PC03")
def test_variant_must_belong_to_source(container: Container) -> None:
    _, variant_id = _case(container, "t06_table_ok")
    with pytest.raises(ContractError) as exc:
        container.registry.get_variant("SRC902", variant_id)
    assert exc.value.code is ErrorCode.VARIANT_NOT_FOUND


@pytest.mark.contract("T04", "PC03")
def test_registry_rejects_variant_hash_differing_from_artifact(container: Container) -> None:
    variant = container.registry.variants()[0]
    artifact = container.registry.get_artifact(variant.artifact_id)
    source = container.registry.get_source(variant.source_id)
    bad = variant.model_copy(update={"raw_sha256": "0" * 64})
    reg = InMemorySourceRegistry([source], [artifact], [bad])
    with pytest.raises(ContractError) as exc:
        reg.get_variant(variant.source_id, variant.source_variant_id)
    assert exc.value.code is ErrorCode.HASH_MISMATCH


@pytest.mark.contract("T04")
@pytest.mark.evidence("T04")
def test_one_byte_change_is_quarantined_and_archive_recovery_accepted(
    container: Container,
) -> None:
    _, variant_id = _case(container, "t06_table_ok")
    variant = container.registry.get_variant("SRC901", variant_id)
    artifact = container.registry.get_artifact(variant.artifact_id)
    original = container.store.read(artifact.immutable_ref)

    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("legacy/t06_table_ok.pdf", original)
    recovered = zipfile.ZipFile(io.BytesIO(archive.getvalue())).read("legacy/t06_table_ok.pdf")

    store = InMemoryArtifactStore()
    intake = ArtifactIntake(store)
    accepted = intake.accept(
        recovered,
        expected_sha256=variant.raw_sha256,
        mime="application/pdf",
        candidate_name="t06_table_ok.pdf",
        capture_method=CaptureKind.ARCHIVE_RECOVERY,
    )
    assert accepted.sha256 == variant.raw_sha256 == sha256_hex(original)
    assert store.read(accepted.immutable_ref) == original

    tampered = bytearray(original)
    tampered[len(tampered) // 2] ^= 0x01
    with pytest.raises(ContractError) as exc:
        intake.accept(
            bytes(tampered),
            expected_sha256=variant.raw_sha256,
            mime="application/pdf",
            candidate_name="t06_table_ok.pdf",  # same filename never wins
            capture_method=CaptureKind.ARCHIVE_RECOVERY,
        )
    assert exc.value.code is ErrorCode.HASH_MISMATCH
    assert [q.candidate_name for q in intake.quarantine] == ["t06_table_ok.pdf"]
    assert intake.quarantine[0].actual_sha256 == sha256_hex(bytes(tampered))
    assert store.read(accepted.immutable_ref) == original  # immutable original kept


@pytest.mark.contract("T04", "PC05")
def test_parser_recomputes_sha_of_stored_bytes(container: Container) -> None:
    _, variant_id = _case(container, "t06_table_ok")
    variant = container.registry.get_variant("SRC901", variant_id)
    artifact = container.registry.get_artifact(variant.artifact_id)
    config_hash = container.parser_profiles["pdf_h1_r1"].config_hash

    request = ParseRequest(
        variant_id=variant_id,
        artifact_id=artifact.artifact_id,
        sha256="f" * 64,
        mime=artifact.mime,
        parser_config_hash=config_hash,
    )
    with pytest.raises(ContractError) as exc:
        container.parser.parse(request)
    assert exc.value.code is ErrorCode.HASH_MISMATCH

    real_read = container.store.read

    def flipped(ref: str) -> bytes:
        data = bytearray(real_read(ref))
        data[-10] ^= 0x01
        return bytes(data)

    container.store.read = flipped  # type: ignore[method-assign]
    with pytest.raises(ContractError) as exc:
        container.parser.parse(request.model_copy(update={"sha256": artifact.sha256}))
    assert exc.value.code is ErrorCode.HASH_MISMATCH
