"""Adversarial regression for N1, CX-009, N2, CX-012/N4 and N5. Synthetic data and keys only.

Every key here is generated in memory and thrown away. Nothing is a real signature or release.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sarag.adapters.llm import OpenAICompatibleLLM
from sarag.adapters.parsers.table_detection_v2 import detect_shadow, margin_rail_words
from sarag.app.bootstrap import baseline_build_config, wire_baseline_retrieval
from sarag.app.corpus import (
    CANDIDATE_POLICY,
    CANDIDATE_ROLE,
    CHUNK_CONFIG,
    CORPUS_INPUT_POLICY,
    build_corpus_index,
    corpus_build_config,
    load_corpus,
)
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.locators import BBox, PdfLocator
from sarag.domain.answer.llm import ExtractiveTestLLM
from sarag.domain.answer.models import AuthContext, LLMRequest
from sarag.domain.answer.service import BaselineAnswerService
from sarag.domain.index.builder import ChunkSnapshotStage, IndexBuilder
from sarag.domain.index.builds import INDEX_NAMESPACES, BuildRequest, VersionedModelSpec
from sarag.domain.index.chunking import StructureAwareChunker, plan_units
from sarag.domain.index.models import BuildMode
from sarag.domain.index.release import (
    CandidateRelease,
    ReleaseSignature,
    ReleaseStatus,
    SignedReleaseAuthority,
    SignerRole,
    TrustedKey,
    signature_payload,
    verify_release,
)
from sarag.domain.knowledge.contacts import (
    ContactClass,
    classify_email,
    find_emails,
    mask_for_embedding,
    mask_person_contacts,
    record_for,
)
from sarag.domain.knowledge.footnotes import (
    NoteIndex,
    NoteLinkStatus,
    Site,
    cell_markers,
    table_site,
)
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalBlock,
    CanonicalDocument,
    GridDimensions,
    TableCellSpec,
    TableContextSpec,
)
from sarag.domain.knowledge.parsing import link_notes
from sarag.domain.knowledge.ports import BlockDraft
from sarag.domain.knowledge.quality import _note_findings, note_index
from sarag.domain.retrieval.access import StaticRetrievalAccess
from sarag.domain.retrieval.dense import DenseStage
from sarag.domain.retrieval.lexical import Bm25Stage
from sarag.domain.retrieval.models import ScopeFilter, baseline_retrieval_config
from sarag.domain.retrieval.service import BaselineHybridRetriever
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer
from test_codex_adversarial import (
    CONTACT_PAGE,
    _one_source_dataset,
    _public_b64,
    _release,
    _signed,
    _signed_authority,
    _Spy,
)

NOW = datetime(2026, 11, 4, tzinfo=UTC)

# --- N1: the signature binds the configuration that really runs ------------------------------


def _build_directly(corpus: Any, embedder: Any, authority: Any, manifest: Any, release: str) -> Any:
    """Calls the composition directly, without build_corpus_index and its policy."""
    chunker = StructureAwareChunker(
        corpus.runs, corpus.registry, CHUNK_CONFIG, corpus.assessments, authority
    )
    retrieval = wire_baseline_retrieval(
        chunker,
        corpus.runs,
        corpus.registry,
        embedder,
        admissions=authority,
        manifest_authority=authority,
        candidate_policies=[CANDIDATE_POLICY],
    )
    retrieval.builder.put_manifest(manifest)
    return retrieval.builder.build(
        BuildRequest(
            manifest_id=manifest.manifest_id,
            config_hash=retrieval.builder.config_hash,
            mode=BuildMode.CANDIDATE_BUILD,
            auth_ref=release,
        )
    )


def _refused(call: Any, *args: Any) -> ErrorCode:
    with pytest.raises(ContractError) as refused:
        call(*args)
    return refused.value.code


def test_n1_signed_masked_config_plus_unmasked_composition_is_refused(tmp_path: Path) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    authority, manifest, release = _signed_authority(corpus, corpus_build_config(spy).config_hash)
    code = _refused(_build_directly, corpus, spy, authority, manifest, release)
    assert code is ErrorCode.BUILD_CONFIG_INVALID
    assert spy.seen == [], "nothing may reach the provider before the check"


def test_n1_a_spoofed_model_id_gains_nothing(tmp_path: Path) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spoof = _Spy()
    spoof.spec = VersionedModelSpec(model_id="spy+contacts-v3", revision="1", dimension=2)
    authority, manifest, release = _signed_authority(corpus, corpus_build_config(spoof).config_hash)
    assert _refused(_build_directly, corpus, spoof, authority, manifest, release) is (
        ErrorCode.BUILD_CONFIG_INVALID
    )
    assert spoof.seen == []


def test_n1_release_signed_for_unmasked_config_cannot_build_either(tmp_path: Path) -> None:
    """Even two valid signatures do not allow a candidate index without the input policy."""
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    plain = baseline_build_config(CHUNK_CONFIG.config_hash, spy)  # type: ignore[arg-type]
    authority, manifest, release = _signed_authority(corpus, plain.config_hash)
    assert _refused(_build_directly, corpus, spy, authority, manifest, release) is (
        ErrorCode.BUILD_CONFIG_INVALID
    )
    assert spy.seen == []


def test_n1_signed_model_a_with_runtime_model_b_is_refused(tmp_path: Path) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    authority, manifest, release = _signed_authority(
        corpus,
        corpus_build_config(_Spy()).config_hash,  # type: ignore[arg-type]
    )
    other = _Spy()
    other.spec = VersionedModelSpec(model_id="other-model", revision="1", dimension=2)
    assert _refused(build_corpus_index, corpus, other, authority, manifest, release) is (
        ErrorCode.BUILD_CONFIG_INVALID
    )
    assert other.seen == []


@pytest.mark.parametrize(
    "change",
    [{"revision": "2"}, {"passage_prefix": "passage: "}, {"query_prefix": "q: "}, {"dimension": 3}],
)
def test_n1_any_pinned_model_field_counts(tmp_path: Path, change: dict[str, Any]) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    authority, manifest, release = _signed_authority(
        corpus,
        corpus_build_config(_Spy()).config_hash,  # type: ignore[arg-type]
    )
    other = _Spy()
    other.spec = other.spec.model_copy(update=change)
    assert _refused(build_corpus_index, corpus, other, authority, manifest, release) is (
        ErrorCode.BUILD_CONFIG_INVALID
    )


def test_n1_a_policy_that_only_states_an_id_is_refused(tmp_path: Path) -> None:
    class FakePolicy:
        policy_id = CORPUS_INPUT_POLICY.policy_id

        def apply(self, text: str) -> str:
            return text

    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    authority, manifest, release = _signed_authority(corpus, corpus_build_config(spy).config_hash)
    chunker = StructureAwareChunker(
        corpus.runs, corpus.registry, CHUNK_CONFIG, corpus.assessments, authority
    )
    retrieval = wire_baseline_retrieval(
        chunker,
        corpus.runs,
        corpus.registry,
        spy,
        admissions=authority,
        manifest_authority=authority,
        candidate_policies=[CANDIDATE_POLICY],
        input_policy=FakePolicy(),
    )
    retrieval.builder.put_manifest(manifest)
    request = BuildRequest(
        manifest_id=manifest.manifest_id,
        config_hash=retrieval.builder.config_hash,
        mode=BuildMode.CANDIDATE_BUILD,
        auth_ref=release,
    )
    assert _refused(retrieval.builder.build, request) is ErrorCode.BUILD_CONFIG_INVALID
    assert spy.seen == []


def test_n1_declared_config_cannot_hide_the_wired_stage(tmp_path: Path) -> None:
    """A caller declares the signed config, then wires a stage that runs something else."""
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    signed = corpus_build_config(spy)
    authority, manifest, release = _signed_authority(corpus, signed.config_hash)
    chunker = StructureAwareChunker(
        corpus.runs, corpus.registry, CHUNK_CONFIG, corpus.assessments, authority
    )
    builder = IndexBuilder(
        chunker,
        corpus.runs,
        corpus.registry,
        signed,
        [ChunkSnapshotStage(), Bm25Stage(VietnameseTokenizer()), DenseStage(spy)],
        admissions=authority,
        manifest_authority=authority,
        candidate_policies=[CANDIDATE_POLICY],
    )
    builder.put_manifest(manifest)
    request = BuildRequest(
        manifest_id=manifest.manifest_id,
        config_hash=signed.config_hash,
        mode=BuildMode.CANDIDATE_BUILD,
        auth_ref=release,
    )
    assert _refused(builder.build, request) is ErrorCode.BUILD_CONFIG_INVALID
    assert spy.seen == []


def test_n1_unsigned_or_blocked_manifests_never_build(tmp_path: Path) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    _, manifest, release = _signed_authority(corpus, corpus_build_config(spy).config_hash)
    nobody = SignedReleaseAuthority([], [], policy_version="1", reviewed_at=NOW)
    assert _refused(build_corpus_index, corpus, spy, nobody, manifest, release) is (
        ErrorCode.ADMISSION_UNSIGNED
    )
    assert _refused(_build_directly, corpus, spy, nobody, manifest, release) is (
        ErrorCode.ADMISSION_UNSIGNED
    )
    assert spy.seen == []


def test_n1_control_the_standard_build_passes_and_the_provider_sees_no_address(
    tmp_path: Path,
) -> None:
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    authority, manifest, release = _signed_authority(corpus, corpus_build_config(spy).config_hash)
    _, build = build_corpus_index(corpus, spy, authority, manifest, release)
    assert build.status.value == "VALIDATED"
    assert spy.seen and not any("@" in text for text in spy.seen)


# --- N3: keys, signer identity and signed metadata --------------------------------------------


def _keys() -> tuple[Ed25519PrivateKey, TrustedKey, Ed25519PrivateKey, TrustedKey]:
    first, second = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    owner = TrustedKey(
        key_id="k1", signer_id="owner", role=SignerRole.OWNER, public_key_b64=_public_b64(first)
    )
    steward = TrustedKey(
        key_id="k2",
        signer_id="steward",
        role=SignerRole.STEWARD,
        public_key_b64=_public_b64(second),
    )
    return first, owner, second, steward


def test_n3_control_two_real_keys_sign() -> None:
    first, owner, second, steward = _keys()
    release = _release()
    verdict = verify_release(
        release,
        [_signed(first, owner, release), _signed(second, steward, release)],
        [owner, steward],
    )
    assert verdict.status is ReleaseStatus.SIGNED


LOW_ORDER = [
    bytes(32),
    bytes([1]) + bytes(31),
    bytes.fromhex("ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
    bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"),
    bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"),
    bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa"),
    bytes.fromhex("edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
    bytes.fromhex("eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
]


@pytest.mark.parametrize("point", LOW_ORDER)
def test_n3_low_order_or_non_canonical_keys_cannot_verify(point: bytes) -> None:
    first, owner, _, _ = _keys()
    release = _release()
    bad = TrustedKey(
        key_id="k3",
        signer_id="steward",
        role=SignerRole.STEWARD,
        public_key_b64=base64.b64encode(point).decode(),
    )
    forged = ReleaseSignature(
        role=SignerRole.STEWARD,
        signer_id="steward",
        key_id="k3",
        signature_b64=base64.b64encode(bytes([1]) + bytes(31) + bytes(32)).decode(),
        signed_at=NOW,
    )
    verdict = verify_release(release, [_signed(first, owner, release), forged], [owner, bad])
    assert verdict.status is ReleaseStatus.REJECTED


@pytest.mark.parametrize("value", ["not base64!", "AAAA", base64.b64encode(bytes(33)).decode()])
def test_n3_malformed_keys_cannot_verify(value: str) -> None:
    first, owner, _, _ = _keys()
    release = _release()
    bad = TrustedKey(
        key_id="k3", signer_id="steward", role=SignerRole.STEWARD, public_key_b64=value
    )
    forged = _signed(first, bad, release)
    verdict = verify_release(release, [_signed(first, owner, release), forged], [owner, bad])
    assert verdict.status is ReleaseStatus.REJECTED


@pytest.mark.parametrize("spell", [lambda k: k + "\n", lambda k: k.rstrip("="), lambda k: " " + k])
def test_n3_only_one_spelling_of_a_key_is_accepted(spell: Any) -> None:
    first, owner, second, _ = _keys()
    release = _release()
    steward = TrustedKey(
        key_id="k2",
        signer_id="steward",
        role=SignerRole.STEWARD,
        public_key_b64=spell(_public_b64(second)),
    )
    verdict = verify_release(
        release,
        [_signed(first, owner, release), _signed(second, steward, release)],
        [owner, steward],
    )
    assert verdict.status is ReleaseStatus.REJECTED


def test_n3_two_key_ids_same_public_key_are_rejected() -> None:
    first, owner, _, _ = _keys()
    release = _release()
    steward = TrustedKey(
        key_id="k2",
        signer_id="another-label",
        role=SignerRole.STEWARD,
        public_key_b64=owner.public_key_b64,
    )
    verdict = verify_release(
        release,
        [_signed(first, owner, release), _signed(first, steward, release)],
        [owner, steward],
    )
    assert verdict.status is ReleaseStatus.REJECTED


@pytest.mark.parametrize("label", ["OWNER", " owner ", "ｏｗｎｅｒ", "Owner\t"])
def test_n3_two_spellings_of_one_signer_are_one_signer(label: str) -> None:
    first, owner, second, _ = _keys()
    release = _release()
    steward = TrustedKey(
        key_id="k2", signer_id=label, role=SignerRole.STEWARD, public_key_b64=_public_b64(second)
    )
    verdict = verify_release(
        release,
        [_signed(first, owner, release), _signed(second, steward, release)],
        [owner, steward],
    )
    assert verdict.status is ReleaseStatus.REJECTED


def test_n3_a_repeated_key_id_in_the_keyring_is_rejected() -> None:
    first, owner, second, steward = _keys()
    release = _release()
    twin = steward.model_copy(update={"key_id": "k1"})
    verdict = verify_release(
        release, [_signed(first, owner, release), _signed(second, twin, release)], [owner, twin]
    )
    assert verdict.status is ReleaseStatus.REJECTED


@pytest.mark.parametrize(
    "update",
    [
        {"signed_at": NOW - timedelta(days=30)},
        {"signed_at": NOW + timedelta(seconds=1)},
    ],
)
def test_n3_signed_metadata_cannot_be_altered(update: dict[str, Any]) -> None:
    first, owner, second, steward = _keys()
    release = _release()
    altered = _signed(first, owner, release).model_copy(update=update)
    verdict = verify_release(
        release, [altered, _signed(second, steward, release)], [owner, steward]
    )
    assert verdict.status is ReleaseStatus.REJECTED


@pytest.mark.parametrize(
    "field",
    ["manifest_id", "build_config_hash", "corpus_root_sha256"],
)
def test_n3_every_signed_release_field_counts(field: str) -> None:
    first, owner, second, steward = _keys()
    release = _release()
    signatures = [_signed(first, owner, release), _signed(second, steward, release)]
    changed = release.model_copy(update={field: "9" * 64})
    assert verify_release(changed, signatures, [owner, steward]).status is ReleaseStatus.REJECTED


def test_n3_blocker_removal_voids_the_signatures() -> None:
    first, owner, second, steward = _keys()
    blocked = _release().model_copy(update={"blockers": ("DOC-001: QA HOLD",)})
    signatures = [_signed(first, owner, blocked), _signed(second, steward, blocked)]
    assert verify_release(blocked, signatures, [owner, steward]).status is (
        ReleaseStatus.CANDIDATE_UNSIGNED
    )
    clean: CandidateRelease = blocked.model_copy(update={"blockers": ()})
    assert verify_release(clean, signatures, [owner, steward]).status is ReleaseStatus.REJECTED


@pytest.mark.parametrize("given", ["none", "owner", "steward"])
def test_n3_missing_signatures_stay_unsigned(given: str) -> None:
    first, owner, second, steward = _keys()
    release = _release()
    signatures = {
        "none": [],
        "owner": [_signed(first, owner, release)],
        "steward": [_signed(second, steward, release)],
    }[given]
    assert verify_release(release, signatures, [owner, steward]).status is (
        ReleaseStatus.CANDIDATE_UNSIGNED
    )


def test_n3_a_signature_for_one_role_cannot_serve_another() -> None:
    first, owner, second, steward = _keys()
    release = _release()
    payload = signature_payload(release, SignerRole.OWNER, "steward", "k2", NOW)
    claimed = ReleaseSignature(
        role=SignerRole.STEWARD,
        signer_id="steward",
        key_id="k2",
        signature_b64=base64.b64encode(second.sign(payload)).decode(),
        signed_at=NOW,
    )
    verdict = verify_release(release, [_signed(first, owner, release), claimed], [owner, steward])
    assert verdict.status is ReleaseStatus.REJECTED


# --- CX-009: multiplication needs evidence on both sides ------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("500 EUR/tháng * 04 tháng", []),
        ("500 EUR/tháng * 3 tháng", []),
        ("500 EUR * 3 months", []),
        ("USD 10 * 2 tháng", ["*"]),
        ("Fee (1) * 2 tháng", ["(1)", "*"]),
        ("Fee (1) USD * 2 tháng", ["(1)", "*"]),
        ("Fee (1) 500 EUR/tháng * 2 tháng", ["(1)"]),
        ("2 * 1 for Priority Applicants", ["*"]),
        ("2* (1 for Priority Applicants)", ["*"]),
        ("2 *\n1 for Priority", ["*"]),
        ("5 places * 1 reserved", ["*"]),
        ("12 * 2 tháng", ["*"]),
        ("500 EUR * 2", ["*"]),
        ("500 EUR * 2 suất", ["*"]),
        ("500 EUR/tháng * 2 tháng*", ["*"]),
        ("1 * 2 * 3", ["*"]),
    ],
)
def test_cx009_a_marker_is_kept_unless_multiplication_is_proved(
    text: str, expected: list[str]
) -> None:
    assert cell_markers(text) == expected


# --- N2: a shared marker is not evidence of a link ------------------------------------------


def _locator(page: int, top: float, x0: float = 50, x1: float = 550) -> PdfLocator:
    return PdfLocator(page=page, bbox=BBox(x0=x0, top=top, x1=x1, bottom=top + 10))


def _table(ordinal: int, page: int, cell: str, **where: Any) -> CanonicalBlock:
    locator = _locator(page, ordinal * 10.0, **where)
    context = TableContextSpec(
        table_id=f"t{ordinal}",
        origin_locator=locator,
        grid_dimensions=GridDimensions(rows=2, cols=1),
        cells=[
            TableCellSpec(row_index=0, col_index=0, text="Key"),
            TableCellSpec(row_index=1, col_index=0, text=cell),
        ],
    )
    return CanonicalBlock.model_construct(
        block_id=f"{ordinal:064x}",
        kind=BlockKind.TABLE,
        text=f"Key\n{cell}",
        locator=locator,
        ordinal=ordinal,
        section_path=None,
        table_context=context,
        table_geometry=None,
    )


def _note(ordinal: int, page: int, text: str, **where: Any) -> CanonicalBlock:
    return CanonicalBlock.model_construct(
        block_id=f"{ordinal:064x}",
        kind=BlockKind.FOOTNOTE,
        text=text,
        locator=_locator(page, ordinal * 10.0, **where),
        ordinal=ordinal,
        section_path=None,
        table_context=None,
        table_geometry=None,
    )


def _link(blocks: list[CanonicalBlock], table: CanonicalBlock, marker: str = "*") -> Any:
    return note_index(blocks).resolve(marker, table_site(table.ordinal, table.locator, table.text))


def test_n2_note_right_after_its_table_resolves() -> None:
    table, note = _table(5, 6, "2*"), _note(6, 6, "* its own note")
    link = _link([table, note], table)
    assert link.status is NoteLinkStatus.RESOLVED and link.note is note


def test_n2_note_on_another_page_is_unresolved_and_names_the_candidate() -> None:
    note, table = _note(2, 3, "* unrelated list on page 3"), _table(50, 6, "4*")
    link = _link([note, table], table)
    assert link.status is NoteLinkStatus.UNRESOLVED and link.note is None
    assert link.candidates[0].page == 3
    assert "p3#2" in link.evidence()


def test_n2_a_sole_note_on_the_next_page_is_carried_over_and_says_so() -> None:
    table, note = _table(5, 9, "*"), _note(6, 10, "* on the next page")
    link = _link([table, note], table)
    assert link.status is NoteLinkStatus.RESOLVED and link.note is note
    assert "next page" in link.reason


def test_n2_a_table_continued_on_the_next_page_reaches_its_note() -> None:
    first, second = _table(1, 5, "*"), _table(2, 6, "*")
    note = _note(3, 6, "* below the last fragment")
    assert _link([first, second, note], first).note is note
    assert _link([first, second, note], second).note is note


def _sectioned(block: CanonicalBlock, *path: str) -> CanonicalBlock:
    object.__setattr__(block, "section_path", list(path))
    return block


def test_n2_attached_marker_reaches_a_next_page_note_in_its_own_section() -> None:
    """Positive of a pair (RIR-07): the original input, plus the fact that makes it true."""
    table = _sectioned(_table(5, 9, "4*"), "Fees")
    note = _sectioned(_note(6, 10, "* on the next page"), "Fees")
    assert _link([table, note], table).note is note


@pytest.mark.parametrize(("table_path", "note_path"), [((), ()), (("Fees",), ("Other",))])
def test_n2_attached_marker_without_that_section_evidence_stays_open(
    table_path: tuple[str, ...], note_path: tuple[str, ...]
) -> None:
    """Negative of the pair, and the original input: being the only note on the next page proves
    nothing for an attached marker. Without a shared section this cannot be told from the
    independent note of IR-04, so it stays open and QA holds the table."""
    table, note = _table(5, 9, "4*"), _note(6, 10, "* on the next page")
    if table_path:
        _sectioned(table, *table_path)
        _sectioned(note, *note_path)
    link = _link([table, note], table)
    assert link.status is NoteLinkStatus.UNRESOLVED and link.note is None


def test_n2_attached_markers_reach_the_note_after_a_continued_table_in_one_section() -> None:
    first = _sectioned(_table(1, 5, "1*"), "Fees")
    second = _sectioned(_table(2, 6, "2*"), "Fees")
    note = _sectioned(_note(3, 6, "* below the last fragment"), "Fees")
    assert _link([first, second, note], first).note is note
    assert _link([first, second, note], second).note is note


def test_n2_attached_markers_in_look_alike_tables_without_a_section_stay_apart() -> None:
    first, second = _table(1, 5, "1*"), _table(2, 6, "2*")
    note = _note(3, 6, "* below the second table")
    assert _link([first, second, note], first).status is NoteLinkStatus.UNRESOLVED
    assert _link([first, second, note], second).note is note


def test_n2_a_different_table_on_the_next_page_is_not_a_continuation() -> None:
    first, note = _table(1, 5, "1*"), _note(3, 6, "* below the other table")
    other = _table(2, 6, "2*")
    object.__setattr__(other, "text", "Other header\n2*")
    assert _link([first, other, note], first).status is NoteLinkStatus.UNRESOLVED
    assert _link([first, other, note], other).note is note


def test_n2_next_page_is_refused_when_anything_makes_it_uncertain() -> None:
    table, note = _table(5, 9, "4*"), _note(7, 10, "* next page")
    earlier = _note(2, 3, "* same marker on page 3")
    assert _link([earlier, table, note], table).status is NoteLinkStatus.UNRESOLVED
    other = _table(6, 10, "plain")
    object.__setattr__(other, "text", "Other header\nplain")
    assert _link([table, other, note], table).status is NoteLinkStatus.UNRESOLVED
    far = _note(7, 11, "* two pages on")
    assert _link([table, far], table).status is NoteLinkStatus.UNRESOLVED
    before = _note(4, 8, "* previous page")
    assert _link([before, table], table).status is NoteLinkStatus.UNRESOLVED


def test_n2_two_tables_share_a_marker_only_the_nearest_gets_the_note() -> None:
    first, second = _table(5, 5, "1*"), _table(6, 5, "2*")
    note = _note(7, 5, "* below the second table")
    blocks = [first, second, note]
    assert _link(blocks, first).status is NoteLinkStatus.AMBIGUOUS
    assert _link(blocks, second).status is NoteLinkStatus.RESOLVED


def test_n2_each_table_with_its_own_note_is_not_crossed() -> None:
    first, note_a, second, note_b = (
        _table(1, 5, "1*"),
        _note(2, 5, "* note of the first"),
        _table(3, 5, "2*"),
        _note(4, 5, "* note of the second"),
    )
    blocks = [first, note_a, second, note_b]
    assert _link(blocks, first).note is note_a
    assert _link(blocks, second).note is note_b


def test_n2_note_before_the_table_is_not_verified() -> None:
    note, table = _note(4, 5, "* above the table"), _table(5, 5, "1*")
    assert _link([note, table], table).status is NoteLinkStatus.AMBIGUOUS


def test_n2_note_in_another_column_is_not_verified() -> None:
    table = _table(5, 5, "1*", x0=50, x1=280)
    note = _note(6, 5, "* other column", x0=310, x1=550)
    assert _link([table, note], table).status is NoteLinkStatus.AMBIGUOUS


def test_n2_two_notes_with_one_marker_are_ambiguous() -> None:
    table = _table(5, 5, "1*")
    blocks = [table, _note(6, 5, "* first country"), _note(7, 5, "* second country")]
    link = _link(blocks, table)
    assert link.status is NoteLinkStatus.AMBIGUOUS and len(link.candidates) == 2


def test_n2_html_tables_use_order_since_there_are_no_pages() -> None:
    notes = NoteIndex([("*", Site(4, None), "note")], [Site(1, None), Site(3, None)])
    assert notes.resolve("*", Site(3, None)).status is NoteLinkStatus.RESOLVED
    assert notes.resolve("*", Site(1, None)).status is NoteLinkStatus.AMBIGUOUS


def _drafts(blocks: list[CanonicalBlock]) -> list[BlockDraft]:
    return [
        BlockDraft(kind=b.kind, text=b.text, locator=b.locator, table_context=b.table_context)
        for b in blocks
    ]


@pytest.mark.parametrize(
    "blocks",
    [
        [_note(1, 3, "* page 3"), _table(2, 6, "4*")],
        [_table(1, 5, "1*"), _table(2, 5, "2*"), _note(3, 5, "* below")],
        [_table(1, 5, "1*"), _note(2, 5, "* one"), _note(3, 5, "* two")],
    ],
)
def test_n2_parser_attaches_nothing_and_qa_blocks_and_the_chunk_stays_clean(
    blocks: list[CanonicalBlock],
) -> None:
    table = blocks[0] if blocks[0].kind is BlockKind.TABLE else blocks[1]
    linked = next(
        d for d in link_notes(_drafts(blocks)) if d.locator == table.locator and d.table_context
    )
    assert linked.table_context is not None
    assert not linked.table_context.footnote_refs
    assert table.table_context is not None
    findings = _note_findings(linked.table_context, table, note_index(blocks))
    assert [f.code for f in findings] == ["UNRESOLVED_FOOTNOTE_MARKER"]
    document = CanonicalDocument.model_construct(blocks=blocks)
    stripped = table.model_copy(update={"table_context": linked.table_context})
    units = plan_units(
        document,
        [stripped if b is table else b for b in blocks],
        lambda _: True,
        1200,
        split_oversized=True,
    )
    holding = next(u for u in units if table.text.split("\n")[1] in u.text)
    for b in blocks:
        if b.kind is BlockKind.FOOTNOTE:
            assert b.text not in holding.text, "no note may be attached on a shared marker alone"
            assert any(b.text in u.text for u in units), "the note's own text is never lost"


# --- CX-012 / N4: every path that leaves the system ------------------------------------------


def test_cx012_llm_adapter_masks_for_any_caller() -> None:
    """A caller that skips the answer service still cannot send a person-named address out."""
    sent: list[bytes] = []

    def transport(request: Any, timeout: float) -> bytes:
        sent.append(request.data)
        return json.dumps(
            {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {}}
        ).encode()

    llm = OpenAICompatibleLLM(
        base_url="https://llm.example.invalid/v1",
        model_id="m",
        model_version="1",
        api_key="synthetic-" + "key",
        transport=transport,
    )
    llm.generate(
        LLMRequest(
            system="s",
            prompt="Ask first.last@example.edu or international@example.edu",
            max_output_tokens=10,
            temperature=0.0,
            timeout_s=1.0,
            json_schema={},
        )
    )
    assert sent and b"first.last" not in sent[0]
    assert b"[EMAIL]" in sent[0] and b"international@example.edu" in sent[0]


class _RecordingLLM(ExtractiveTestLLM):
    def __init__(self) -> None:
        super().__init__(("extractive",))
        self.prompts: list[str] = []

    def generate(self, request: LLMRequest) -> Any:
        self.prompts.append(request.prompt)
        return super().generate(request)


AUTH = AuthContext(principal_id="synthetic-tester", auth_method="test")


def _served(tmp_path: Path) -> tuple[Any, _RecordingLLM, Any, Any]:
    """The shipped retriever serves only the sandbox namespace, so a candidate build has no serving
    path yet. This test-only composition checks what such a path would send."""
    corpus = load_corpus(_one_source_dataset(tmp_path, CONTACT_PAGE))
    spy = _Spy()
    authority, manifest, release = _signed_authority(corpus, corpus_build_config(spy).config_hash)
    retrieval, build = build_corpus_index(corpus, spy, authority, manifest, release)
    scopes = [s for e in manifest.sources for s in e.scope_ids]
    access = StaticRetrievalAccess(
        {AUTH.principal_id: ScopeFilter(scope_ids=scopes, roles=[CANDIDATE_ROLE])}
    )
    _, lexical, dense = retrieval.builder._stages
    config = baseline_retrieval_config(retrieval.builder.config).model_copy(
        update={"index_namespace": INDEX_NAMESPACES[BuildMode.CANDIDATE_BUILD]}
    )
    retriever = BaselineHybridRetriever(
        retrieval.builder,
        retrieval.retriever._chunker,
        VietnameseTokenizer(),
        lexical,
        dense,
        config,
        access=access,
    )
    llm = _RecordingLLM()
    return BaselineAnswerService(retriever, lambda: build.build_id, llm), llm, spy, retrieval


def test_cx012_end_to_end_prompt_citation_and_answer_carry_no_person_address(
    tmp_path: Path,
) -> None:
    """Parser -> chunk -> BM25 + dense -> retrieval -> prompt -> LLM -> citation -> response."""
    service, llm, spy, _ = _served(tmp_path)
    answer = service.ask({"query": "Questions applications office first.last@example.edu"}, AUTH)
    leaked = "first.last"
    assert llm.prompts, "the provider double must have been called"
    assert not any(leaked in p for p in llm.prompts)
    assert not any(leaked in t for t in spy.seen), "query and passages go to the embedder masked"
    assert leaked not in (answer.answer or "")
    assert not any(leaked in c.excerpt for c in answer.citations)
    assert leaked not in answer.model_dump_json()
    # The role mailbox is an official contact and may be shown.
    assert any("international@example.edu" in p for p in llm.prompts)


def test_cx012_a_name_query_finds_nothing_through_the_address(tmp_path: Path) -> None:
    """Personal e-mail lookup is not enabled: the local part is not a BM25 term."""
    _, _, _, retrieval = _served(tmp_path)
    _, lexical, _ = retrieval.builder._stages
    for doc in next(iter(lexical._docs.values())).values():
        assert not {"first", "last", "international"} & set(doc)


def test_cx012_context_masks_hits_even_when_built_by_hand() -> None:
    """The context boundary does not rely on the retriever having cleaned anything."""
    assert mask_person_contacts("a first.last@example.edu b") == "a [EMAIL] b"
    assert mask_person_contacts("a international@example.edu b") == "a international@example.edu b"
    assert mask_person_contacts("a someone@example.edu b") == "a [EMAIL] b"
    assert mask_person_contacts("Write a@ example-uni. de now") == "Write [EMAIL] now"


def test_cx012_lexical_stage_indexes_no_part_of_an_address() -> None:
    policy = CORPUS_INPUT_POLICY
    tokens = VietnameseTokenizer().terms(policy.apply("Contact first.last@example.edu now"))
    assert not {"first", "last", "example", "edu"} & set(tokens)
    assert "contact" in tokens


@pytest.mark.parametrize(
    "address",
    [
        "a.b@example.edu",
        "A.B@EXAMPLE.EDU",
        "a@ example.edu",
        "a @example.edu",
        "a @ example.edu",
        "a@example. it",
        "a@example. uk",
        "a@example. eu",
        "a@example.\nedu",
        "a@\nexample.edu",
        "a.\nb@example.edu",
        "a [at] example.edu",
        "a(at)example.edu",
        "a＠example.edu",
        "nguyễn@example.edu",
        "a@ví-dụ.vn",
        "mailto:a@example.edu",
        "a_b@sub.example.ac.jp",
    ],
)
def test_n5_spellings_of_an_address_are_masked(address: str) -> None:
    masked = mask_for_embedding(f"Write to {address} today")
    assert "example" not in masked and "ví-dụ" not in masked
    assert "[EMAIL]" in masked
    assert "@" not in masked and "＠" not in masked


@pytest.mark.parametrize(
    "text",
    [
        "Study Widgets @ABCU Expo",
        "the rate at 5.5 percent",
        "meet at noon. He left",
        "a@localhost",
    ],
)
def test_n5_controls_ordinary_text_is_not_masked(text: str) -> None:
    assert mask_for_embedding(text) == text


def test_n5_unknown_address_counts_as_person_named() -> None:
    assert classify_email("x7@example.edu") is ContactClass.PERSON_NAMED
    assert classify_email("international @ example.edu") is ContactClass.ROLE
    assert record_for("A.B [at] example.edu").domain == "example.edu"
    assert find_emails("no address here") == []


# --- detector stress, shadow only -------------------------------------------------------------


def _line(text: str, top: float) -> dict[str, Any]:
    return {"text": text, "x0": 100.0, "x1": 400.0, "top": top, "bottom": top + 10}


def test_detector_price_list_with_dots_is_not_contents() -> None:
    rows = [
        _line(f"Fee {i} ............ {p}", 100.0 + i * 15) for i, p in enumerate((300, 120, 90))
    ]
    assert detect_shadow(1, rows, [], set(), 600.0, 800.0).removed["DOT_LEADER"] == 0
    big = [
        _line(f"Fee {i} ............ {p}", 100.0 + i * 15) for i, p in enumerate((1200, 1300, 1400))
    ]
    assert detect_shadow(1, big, [], set(), 600.0, 800.0).removed["DOT_LEADER"] == 0
    two = [_line(f"Fee {i} ............ {i + 1}", 100.0 + i * 15) for i in range(2)]
    assert detect_shadow(1, two, [], set(), 600.0, 800.0).removed["DOT_LEADER"] == 0


def test_detector_real_table_at_the_margin_is_not_a_rail() -> None:
    column = [
        {"text": "Yes", "x0": 545.0, "x1": 563.0, "top": 100.0 + i * 16, "bottom": 110.0 + i * 16}
        for i in range(14)
    ]
    assert margin_rail_words(column, 600, 800) == []


def test_detector_stays_out_of_production() -> None:
    src = Path(__file__).resolve().parents[1] / "src" / "sarag"
    assert not [
        p
        for p in src.rglob("*.py")
        if p.name != "table_detection_v2.py" and "table_detection_v2" in p.read_text("utf-8")
    ]


# --- signature helper really covers the release ----------------------------------------------


def test_signature_payload_differs_for_each_field() -> None:
    release = _release()
    base = signature_payload(release, SignerRole.OWNER, "o", "k", NOW)
    assert base != signature_payload(release, SignerRole.STEWARD, "o", "k", NOW)
    assert base != signature_payload(release, SignerRole.OWNER, "x", "k", NOW)
    assert base != signature_payload(release, SignerRole.OWNER, "o", "x", NOW)
    assert base != signature_payload(release, SignerRole.OWNER, "o", "k", NOW + timedelta(1))


# --- reporting and the sampler, on synthetic rows ----------------------------------------------


def _script(name: str) -> Any:
    path = Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_coverage_tiers_keep_the_three_questions_apart() -> None:
    def span(case: str, source: str, split: str, verdict: str = "PRESERVED") -> dict[str, str]:
        return {"case_id": case, "source_id": source, "split": split, "verdict": verdict}

    tiers = _script("build_gate_d_report").coverage_tiers(
        [
            span("A", "S1", "DEV"),
            span("A", "S2", "DEV"),
            span("B", "S2", "TEST"),
            span("C", "S1", "TEST", "OPEN"),
        ],
        {"S1"},
    )
    assert tiers["tier1_preview_all_60_sources"]["preserved"] == 3
    assert tiers["tier2_indexable_sources_only"]["preserved"] == 1
    assert tiers["tier3_per_case"] == {
        "positive_cases": 3,
        "fully_covered": 0,
        "partly_covered": 1,
        "not_covered": 2,
    }
    assert tiers["per_split"]["TEST"]["indexable_preserved"] == 0
    assert tiers["open_spans"] == 1


def test_detector_sample_is_a_pure_function_of_the_seed() -> None:
    draw = _script("sample_detector_fp").draw
    regions = [
        {"issue_id": f"R{i}", "source_id": f"S{i % 5}", "heuristic": f"H{i % 2}"}
        for i in range(200)
    ]
    assert draw(regions) == draw(regions)
    assert len(draw(regions)) <= 72
    assert {r["issue_id"] for r in draw(regions)} != {r["issue_id"] for r in draw(regions, seed=1)}
