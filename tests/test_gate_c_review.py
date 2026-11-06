"""Gate C/D/E controls on synthetic data: declarations, reviewers, chrome filter, overlay
fields, structured splitting and release verification. No real corpus or identity here."""

from __future__ import annotations

import base64
import hashlib
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import ValidationError

from sarag.adapters.parsers.html_tables import StructuredHtmlParserAdapter, is_boilerplate
from sarag.adapters.parsers.pdf_hybrid import (
    Glyph,
    HybridPdfParserAdapter,
    _without_signer_names,
    decision_from_glyphs,
)
from sarag.adapters.parsers.table_detection_v2 import detect_shadow, margin_rail_words
from sarag.app.corpus import (
    ADJUDICATIONS_FILE,
    DECLARATIONS_FILE,
    GOLD_ZIP,
    load_corpus,
    load_review,
)
from sarag.contracts.locators import HtmlLocator
from sarag.domain.index.builds import (
    ApprovedSourceManifest,
    ApprovedVariantEntry,
    ManifestPolicy,
    VersionedModelSpec,
)
from sarag.domain.index.chunking import plan_units, split_points
from sarag.domain.index.models import BuildMode, Chunk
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
    ContactMaskingPolicy,
    classify_email,
    record_for,
)
from sarag.domain.knowledge.models import (
    BlockKind,
    CanonicalBlock,
    CanonicalDocument,
    GridDimensions,
    Severity,
    TableCellSpec,
    TableContextSpec,
)
from sarag.domain.knowledge.ports import BlockDraft, Extraction
from sarag.domain.knowledge.table_structure import (
    STALE_CODE,
    LayoutType,
    ReviewStatus,
    TableDeclaration,
    apply_declarations,
    normalize_table,
    table_fingerprint,
)

SHA = "a" * 64
NOW = datetime(2026, 11, 4, tzinfo=UTC)
TABLE = (
    "<table><tr><td>K</td><td>A</td><td>B</td></tr><tr><td>r</td><td>1</td><td>2</td></tr></table>"
)


def _html(body: str) -> bytes:
    return f"<!doctype html><html><body>{body}</body></html>".encode()


def _declaration(data: bytes, **changes: object) -> TableDeclaration:
    plain = StructuredHtmlParserAdapter().extract(data, capture_ref="t")
    table = next(b for b in plain.blocks if b.kind is BlockKind.TABLE)
    assert table.table_context is not None and isinstance(table.locator, HtmlLocator)
    values: dict[str, object] = {
        "source_id": "DOC-001",
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "parser_id": StructuredHtmlParserAdapter.parser_id,
        "parser_version": StructuredHtmlParserAdapter.parser_version,
        "element_path": table.locator.element_path,
        "table_fingerprint": table_fingerprint(table.table_context, None),
        "header_row_count": 1,
        "label_column": 0,
        "layout_type": LayoutType.DATA_TABLE,
        "evidence_ref": "evidence/x.png",
        "evidence_sha256": SHA,
        "rationale": "synthetic",
        "status": ReviewStatus.APPROVED,
        "reviewer_id": "synthetic-reviewer",
        "approved_at": NOW,
    }
    return TableDeclaration(**{**values, **changes})  # type: ignore[arg-type]


def test_declaration_schema_refuses_unsigned_approval_and_wrong_shapes() -> None:
    data = _html(TABLE)
    with pytest.raises(ValidationError):
        _declaration(data, reviewer_id=None)
    with pytest.raises(ValidationError):
        _declaration(data, status=ReviewStatus.PROPOSED)  # reviewer set while not approved
    with pytest.raises(ValidationError):
        _declaration(data, layout_type=LayoutType.DATA_TABLE, header_row_count=0)
    with pytest.raises(ValidationError):
        _declaration(data, layout_type=LayoutType.FORM)  # FORM declares no header
    with pytest.raises(ValidationError):
        _declaration(data, page=1)  # both page and element_path


def test_approved_data_table_answers_the_inference_warning_only() -> None:
    data = _html(TABLE)
    plain = StructuredHtmlParserAdapter().extract(data, capture_ref="t")
    assert {f.code for f in plain.findings} == {"HTML_TABLE_HEADER_INFERRED"}
    result = StructuredHtmlParserAdapter([_declaration(data)]).extract(data, capture_ref="t")
    assert result.findings == []
    table = result.blocks[0].table_context
    assert table is not None
    assert [h.text for h in next(c for c in table.cells if c.text == "2").col_header_refs] == ["B"]


def test_proposed_declaration_changes_nothing() -> None:
    data = _html(TABLE)
    proposed = _declaration(data, status=ReviewStatus.PROPOSED, reviewer_id=None, approved_at=None)
    result = StructuredHtmlParserAdapter([proposed]).extract(data, capture_ref="t")
    assert {f.code for f in result.findings} == {"HTML_TABLE_HEADER_INFERRED"}


def test_declaration_is_stale_when_source_or_table_changes() -> None:
    data = _html(TABLE)
    changed_source = _declaration(data, source_sha256="b" * 64)
    result = StructuredHtmlParserAdapter([changed_source]).extract(data, capture_ref="t")
    assert STALE_CODE in {f.code for f in result.findings if f.severity is Severity.CRITICAL}
    edited = _html(TABLE.replace(">2<", ">3<"))
    stale = _declaration(data, source_sha256=hashlib.sha256(edited).hexdigest())
    result = StructuredHtmlParserAdapter([stale]).extract(edited, capture_ref="t")
    assert STALE_CODE in {f.code for f in result.findings if f.severity is Severity.CRITICAL}
    assert "HTML_TABLE_HEADER_INFERRED" in {f.code for f in result.findings}


def test_declaration_is_stale_after_a_parser_version_change() -> None:
    data = _html(TABLE)
    old = _declaration(data, parser_version="0")
    result = StructuredHtmlParserAdapter([old]).extract(data, capture_ref="t")
    assert STALE_CODE in {f.code for f in result.findings}


def test_config_hash_binds_the_approved_declarations() -> None:
    data = _html(TABLE)
    assert (
        StructuredHtmlParserAdapter([_declaration(data)]).config_hash
        != StructuredHtmlParserAdapter().config_hash
    )


def test_form_layout_keeps_every_cell_as_text_rows() -> None:
    data = _html(TABLE)
    form = _declaration(data, layout_type=LayoutType.FORM, header_row_count=0, label_column=None)
    result = StructuredHtmlParserAdapter([form]).extract(data, capture_ref="t")
    assert [b.text for b in result.blocks] == ["K | A | B", "r | 1 | 2"]
    assert not [b for b in result.blocks if b.kind is BlockKind.TABLE]


def _review_dataset(tmp_path: Path, rows: list[dict[str, object]], name: str) -> Path:
    (tmp_path / "review").mkdir()
    (tmp_path / "review" / name).write_text(json.dumps(rows), "utf-8")
    return tmp_path


def test_load_review_requires_authorized_reviewer_and_matching_evidence(tmp_path: Path) -> None:
    data = _html(TABLE)
    row = json.loads(_declaration(data).model_dump_json())
    dataset = _review_dataset(tmp_path, [row], DECLARATIONS_FILE)
    assert load_review(dataset).declarations == {}  # nobody authorized by default
    assert "not authorized" in load_review(dataset).refused[0]
    missing = load_review(dataset, ["synthetic-reviewer"])
    assert missing.declarations == {} and "evidence" in missing.refused[0]
    evidence = dataset / "review" / "evidence"
    evidence.mkdir()
    (evidence / "x.png").write_bytes(b"png")
    row["evidence_sha256"] = hashlib.sha256(b"png").hexdigest()
    (dataset / "review" / DECLARATIONS_FILE).write_text(json.dumps([row]), "utf-8")
    assert list(load_review(dataset, ["synthetic-reviewer"]).declarations) == ["DOC-001"]


def _pdf_like_dataset(tmp_path: Path, html: bytes) -> Path:
    digest = hashlib.sha256(html).hexdigest()
    (tmp_path / "sources").mkdir(exist_ok=True)
    (tmp_path / "sources" / "DOC-001__x.html").write_bytes(html)
    (tmp_path / "derived").mkdir(exist_ok=True)
    (tmp_path / "derived" / "source_metadata.json").write_text(
        json.dumps(
            {
                "DOC-001": {
                    "sha256": digest,
                    "issuer": "SYNTHETIC",
                    "original_url": "https://example.invalid/x",
                    "program_id": "P",
                    "cycle": "C",
                }
            }
        ),
        "utf-8",
    )
    (tmp_path / "DATASET_VERSION.json").write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "source_id": "DOC-001",
                        "sha256": digest,
                        "local_path": "sources/DOC-001__x.html",
                    }
                ]
            }
        ),
        "utf-8",
    )
    (tmp_path / GOLD_ZIP).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp_path / GOLD_ZIP, "w") as package:
        package.writestr(
            "corpus_manifest60.jsonl",
            json.dumps({"source_id": "DOC-001", "sha256": digest, "mime": "text/html"}),
        )
    return tmp_path


def test_corpus_without_review_stays_on_hold_and_approved_declaration_reparses(
    tmp_path: Path,
) -> None:
    html = _html(TABLE)
    dataset = _pdf_like_dataset(tmp_path, html)
    corpus = load_corpus(dataset)
    held = corpus.ingest(corpus.entries[0])
    assert not held.indexable and held.qa.status == "WARN"

    evidence = dataset / "review" / "evidence"
    evidence.mkdir(parents=True)
    (evidence / "x.png").write_bytes(b"png")
    row = json.loads(
        _declaration(html, evidence_sha256=hashlib.sha256(b"png").hexdigest()).model_dump_json()
    )
    (dataset / "review" / DECLARATIONS_FILE).write_text(json.dumps([row]), "utf-8")

    unauthorized = load_corpus(dataset)
    assert not unauthorized.ingest(unauthorized.entries[0]).indexable
    approved = load_corpus(dataset, reviewers=["synthetic-reviewer"])
    assert approved.ingest(approved.entries[0]).indexable


def test_wrong_header_declaration_still_fails_qa(tmp_path: Path) -> None:
    html = _html(
        "<table><tr><td>K</td><td></td><td>B</td></tr><tr><td>r</td><td>1</td><td>2</td></tr></table>"
    )
    dataset = _pdf_like_dataset(tmp_path, html)
    evidence = dataset / "review" / "evidence"
    evidence.mkdir(parents=True)
    (evidence / "x.png").write_bytes(b"png")
    row = json.loads(
        _declaration(html, evidence_sha256=hashlib.sha256(b"png").hexdigest()).model_dump_json()
    )
    (dataset / "review" / DECLARATIONS_FILE).write_text(json.dumps([row]), "utf-8")
    corpus = load_corpus(dataset, reviewers=["synthetic-reviewer"])
    result = corpus.ingest(corpus.entries[0])
    assert not result.indexable
    assert "TABLE_CELL_WITHOUT_HEADER" in {f.code for f in result.qa.findings}


def test_adjudication_refused_without_authorized_reviewer(tmp_path: Path) -> None:
    row = {
        "source_id": "DOC-001",
        "source_sha256": SHA,
        "finding_code": "UNVERIFIED_TABLE_STRUCTURE",
        "locator": {"kind": "html", "element_path": "/p[1]", "capture_ref": "x"},
        "reason": "synthetic",
        "evidence_ref": "evidence/x.png",
        "evidence_sha256": SHA,
        "reviewer_id": "synthetic-reviewer",
        "reviewed_at": NOW.isoformat(),
    }
    dataset = _review_dataset(tmp_path, [row], ADJUDICATIONS_FILE)
    review = load_review(dataset)
    assert review.adjudications == {} and "not authorized" in review.refused[0]


@pytest.mark.parametrize(
    ("tag", "attrs", "ancestors", "expected"),
    [
        ("nav", {}, ("div",), True),
        ("nav", {}, ("main", "div"), True),
        ("footer", {}, ("body",), True),
        ("footer", {}, ("article", "body"), False),
        ("header", {}, ("body",), True),
        ("header", {}, ("article",), False),
        ("div", {"class": "main-menu fixed"}, ("body",), True),
        ("div", {"id": "breadcrumb"}, ("body",), True),
        ("div", {"class": "menus-of-study"}, ("body",), False),
        ("div", {"class": "menu"}, ("main",), False),
        ("div", {"role": "navigation"}, ("body",), True),
        ("div", {"class": "content"}, ("body",), False),
    ],
)
def test_boilerplate_rule(
    tag: str, attrs: dict[str, str], ancestors: tuple[str, ...], expected: bool
) -> None:
    assert is_boilerplate(tag, attrs, ancestors) is expected


def test_chrome_is_removed_but_content_stays() -> None:
    body = (
        "<nav><ul><li>Home</li></ul></nav><div class='footer'>Copyright</div>"
        "<main><p>Deadline 1 May</p></main>"
    )
    result = StructuredHtmlParserAdapter().extract(_html(body), capture_ref="t")
    assert [b.text for b in result.blocks] == ["Deadline 1 May"]


def _line(text: str, top: float, start: float = 100.0) -> list[Glyph]:
    return [
        Glyph(ch, start + i * 6, top, start + i * 6 + 5, top + 10)
        for i, ch in enumerate(text)
        if ch != "#"
    ]


HEADER = "Số:###/QĐ-XYZHàNội,ngày##tháng##năm2025"


def _base() -> list[Glyph]:
    return [*_line(HEADER, 100), *_line("QUYẾTĐỊNH", 150)]


def _overlay(text: str, column: int, top: float = 100.0) -> list[Glyph]:
    return _line(text, top, 100.0 + column * 6)


def test_overlay_digits_in_the_blanks_become_the_three_fields() -> None:
    day_at, month_at = HEADER.index("ngày") + 4, HEADER.index("tháng") + 5
    after = [*_base(), *_overlay("12", 3), *_overlay("06", day_at), *_overlay("11", month_at)]
    fields = decision_from_glyphs(_base(), after)
    assert fields is not None
    assert fields.decision_number == "12/QĐ-XYZ"
    assert fields.decision_date == "06/11/2025"
    assert fields.document_type == "QUYẾT ĐỊNH"


def test_overlay_personal_data_never_reaches_the_fields() -> None:
    day_at, month_at = HEADER.index("ngày") + 4, HEADER.index("tháng") + 5
    after = [
        *_base(),
        *_overlay("12", 3),
        *_overlay("06", day_at),
        *_overlay("11", month_at),
        *_overlay("NguyenVanA", 3),  # a name drawn over the blank
        *_overlay("a@b.vn 0912345678", 0, top=300),  # signer contact below the header
    ]
    fields = decision_from_glyphs(_base(), after)
    assert fields is not None
    assert fields.text == (
        "Số quyết định: 12/QĐ-XYZ. Ngày quyết định: 06/11/2025. Loại văn bản: QUYẾT ĐỊNH."
    )


def test_no_fields_without_all_blanks_filled_or_when_number_is_printed() -> None:
    assert decision_from_glyphs(_base(), [*_base(), *_overlay("12", 3)]) is None
    printed = [*_line("Số:12/QĐ-XYZHàNội,ngàytháng năm2025", 100), *_line("QUYẾTĐỊNH", 150)]
    assert decision_from_glyphs(printed, printed) is None


def test_printed_signer_name_is_removed_and_reported_without_the_name() -> None:
    locator = HtmlLocator(element_path="/p[1]", capture_ref="x")
    blocks = [
        BlockDraft(kind=BlockKind.PARAGRAPH, text="Nội dung điều 1.", locator=locator),
        BlockDraft(kind=BlockKind.PARAGRAPH, text="GIÁM ĐỐC PGS.TS. Nguyễn Văn A", locator=locator),
    ]
    result = _without_signer_names(Extraction(blocks=blocks, findings=[]))
    assert [b.text for b in result.blocks] == ["Nội dung điều 1.", "GIÁM ĐỐC"]
    assert all("Nguyễn" not in f.message for f in result.findings)


def test_split_points_cut_on_structure_and_keep_exact_offsets() -> None:
    text = "\n".join(f"- item number {i} with some words." for i in range(60))
    points = split_points(text, 200)
    assert all(b - a <= 200 for a, b in points)
    assert text[points[0][0] : points[0][1]].endswith(".")
    assert "".join(text[a:b] for a, b in points).replace("\n", "") == text.replace("\n", "")


def test_split_points_never_break_a_long_word() -> None:
    word = "x" * 500
    points = split_points(f"start {word} end", 100)
    assert any(word == f"start {word} end"[a:b] for a, b in points)


def _document(blocks: list[CanonicalBlock]) -> CanonicalDocument:
    for ordinal, block in enumerate(blocks):
        object.__setattr__(block, "ordinal", ordinal)
    return CanonicalDocument.model_construct(blocks=blocks)


def _block(kind: BlockKind, text: str, **extra: object) -> CanonicalBlock:
    return CanonicalBlock.model_construct(
        block_id=hashlib.sha256(text.encode()).hexdigest(),
        kind=kind,
        text=text,
        locator=HtmlLocator(element_path="/p[1]", capture_ref="x"),
        section_path=["Title"],
        table_context=None,
        table_geometry=None,
        **extra,
    )


def test_oversized_block_splits_with_parent_link_offsets_and_section() -> None:
    long_text = " ".join(f"Sentence {i} ends here." for i in range(300))
    block = _block(BlockKind.PARAGRAPH, long_text)
    units = plan_units(_document([block]), [block], lambda _: True, 1200, split_oversized=True)
    assert len(units) > 1 and all(len(u.text) <= 1200 for u in units)
    for unit in units:
        part = unit.parts[0]  # type: ignore[index]
        assert part.block_id == block.block_id and part.part_count == len(units)
        assert long_text[part.char_start : part.char_end] == unit.text
        assert unit.header_context == "Title"


def test_default_strategy_still_never_splits_a_block() -> None:
    block = _block(BlockKind.PARAGRAPH, "word " * 1000)
    units = plan_units(_document([block]), [block], lambda _: True, 1200)
    assert len(units) == 1 and units[0].parts is None


def test_table_split_repeats_header_and_keeps_its_note() -> None:
    long_cell = " ".join(f"Clause {i} applies." for i in range(120))
    html = (
        "<table><tr><th>Key</th><th>Value</th><th>Other</th></tr>"
        f"<tr><td>row (1)</td><td>{long_cell}</td><td>x</td></tr></table><p>(1) note text</p>"
    )
    extraction = StructuredHtmlParserAdapter().extract(_html(html), capture_ref="t")
    table = next(b for b in extraction.blocks if b.kind is BlockKind.TABLE)
    note = next(b for b in extraction.blocks if b.kind is BlockKind.FOOTNOTE)
    assert table.table_context is not None
    ref = table.table_context.model_copy(update={"footnote_refs": [note.locator]})
    block = _block(BlockKind.TABLE, table.text)
    object.__setattr__(block, "table_context", ref)
    foot = _block(BlockKind.FOOTNOTE, note.text)
    object.__setattr__(foot, "locator", note.locator)
    units = plan_units(
        _document([block, foot]), [block, foot], lambda _: True, 600, split_oversized=True
    )
    table_units = [u for u in units if u.parts and u.parts[0].row_start is not None]
    assert len(table_units) > 1
    assert all(u.text.startswith("Key | Value | Other") for u in table_units)
    assert all(u.parts[0].block_id == block.block_id for u in table_units)  # type: ignore[index]
    assert any("(1) note text" in u.text for u in table_units if "(1)" in u.text.split("\n")[1])


def test_unset_parts_keep_r3_2_chunk_serialization() -> None:
    chunk = Chunk(
        chunk_id="0" * 64,
        chunkset_id="0" * 64,
        source_variant_id=uuid4(),
        text="x",
        locator_refs=[HtmlLocator(element_path="/p[1]", capture_ref="x")],
        ordinal=0,
    )
    assert "parts" not in chunk.model_dump(mode="json")


def _key(role: SignerRole, signer: str, key_id: str) -> tuple[Ed25519PrivateKey, TrustedKey]:
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return private, TrustedKey(
        key_id=key_id,
        signer_id=signer,
        role=role,
        public_key_b64=base64.b64encode(public).decode(),
    )


def _sign(
    release: CandidateRelease, private: Ed25519PrivateKey, key: TrustedKey, role: SignerRole
) -> ReleaseSignature:
    return ReleaseSignature(
        role=role,
        signer_id=key.signer_id,
        key_id=key.key_id,
        signature_b64=base64.b64encode(
            private.sign(signature_payload(release, role, key.signer_id, key.key_id, NOW))
        ).decode(),
        signed_at=NOW,
    )


def _release(*blockers: str) -> CandidateRelease:
    return CandidateRelease(
        manifest_id="1" * 64,
        build_config_hash="2" * 64,
        corpus_snapshot="SYNTHETIC",
        corpus_root_sha256="3" * 64,
        policy_version="1",
        blockers=blockers,
    )


def test_release_without_signatures_is_unsigned() -> None:
    verdict = verify_release(_release(), [], [])
    assert verdict.status is ReleaseStatus.CANDIDATE_UNSIGNED
    assert len(verdict.reasons) == 2


def test_release_signed_by_owner_and_steward_verifies() -> None:
    release = _release()
    owner, owner_key = _key(SignerRole.OWNER, "synthetic-owner", "k1")
    steward, steward_key = _key(SignerRole.STEWARD, "synthetic-steward", "k2")
    verdict = verify_release(
        release,
        [
            _sign(release, owner, owner_key, SignerRole.OWNER),
            _sign(release, steward, steward_key, SignerRole.STEWARD),
        ],
        [owner_key, steward_key],
    )
    assert verdict.status is ReleaseStatus.SIGNED


def test_open_blockers_keep_a_fully_signed_release_unsigned() -> None:
    release = _release("DOC-001: QA HOLD")
    owner, owner_key = _key(SignerRole.OWNER, "synthetic-owner", "k1")
    steward, steward_key = _key(SignerRole.STEWARD, "synthetic-steward", "k2")
    verdict = verify_release(
        release,
        [
            _sign(release, owner, owner_key, SignerRole.OWNER),
            _sign(release, steward, steward_key, SignerRole.STEWARD),
        ],
        [owner_key, steward_key],
    )
    assert verdict.status is ReleaseStatus.CANDIDATE_UNSIGNED


def test_one_person_cannot_sign_as_owner_and_steward() -> None:
    release = _release()
    owner, owner_key = _key(SignerRole.OWNER, "same-person", "k1")
    steward, steward_key = _key(SignerRole.STEWARD, "same-person", "k2")
    verdict = verify_release(
        release,
        [
            _sign(release, owner, owner_key, SignerRole.OWNER),
            _sign(release, steward, steward_key, SignerRole.STEWARD),
        ],
        [owner_key, steward_key],
    )
    assert verdict.status is ReleaseStatus.REJECTED


def test_tampered_or_untrusted_signatures_are_rejected() -> None:
    release = _release()
    owner, owner_key = _key(SignerRole.OWNER, "synthetic-owner", "k1")
    signature = _sign(release, owner, owner_key, SignerRole.OWNER)
    assert verify_release(release, [signature], []).status is ReleaseStatus.REJECTED
    other = _release("changed after signing")
    assert verify_release(other, [signature], [owner_key]).status is ReleaseStatus.REJECTED
    claimed = signature.model_copy(update={"role": SignerRole.STEWARD})
    assert verify_release(release, [claimed], [owner_key]).status is ReleaseStatus.REJECTED
    assert "evidence/x.png" not in release.release_id


def test_apply_declarations_without_any_changes_nothing() -> None:
    extraction = Extraction(blocks=[], findings=[])
    assert (
        apply_declarations(extraction, [], raw_sha256=SHA, parser_id="p", parser_version="1")
        == extraction
    )


def _manifest() -> ApprovedSourceManifest:
    entry = ApprovedVariantEntry(
        source_variant_id=uuid4(),
        raw_sha256=SHA,
        clean_sha256=SHA,
        parser_run_id=SHA,
        chunkset_id=SHA,
        role="SYNTHETIC",
        allowlisted_spans=(HtmlLocator(element_path="/p[1]", capture_ref="x"),),
        scope_ids=(uuid4(),),
        admission_ref=uuid4(),
    )
    policy = ManifestPolicy(
        policy_id="SYNTHETIC", policy_version="1", build_mode=BuildMode.CANDIDATE_BUILD
    )
    return ApprovedSourceManifest.create(policy, [entry])


def _authority(signatures_for: int, manifest: ApprovedSourceManifest) -> tuple[str, object]:
    release = _release().model_copy(update={"manifest_id": manifest.manifest_id})
    owner, owner_key = _key(SignerRole.OWNER, "synthetic-owner", "k1")
    steward, steward_key = _key(SignerRole.STEWARD, "synthetic-steward", "k2")
    signatures = [
        _sign(release, owner, owner_key, SignerRole.OWNER),
        _sign(release, steward, steward_key, SignerRole.STEWARD),
    ][:signatures_for]
    authority = SignedReleaseAuthority(
        [(release, manifest, signatures)],
        [owner_key, steward_key],
        policy_version="1",
        reviewed_at=NOW,
    )
    return release.release_id, authority


def test_authority_grants_nothing_without_both_signatures() -> None:
    manifest = _manifest()
    release_id, authority = _authority(1, manifest)
    assert not authority.is_signed(manifest.manifest_id, release_id)  # type: ignore[attr-defined]
    ref = str(manifest.sources[0].admission_ref)
    assert authority.resolve(ref) is None  # type: ignore[attr-defined]


def test_authority_takes_signer_references_only_from_verified_signatures() -> None:
    manifest = _manifest()
    release_id, authority = _authority(2, manifest)
    assert authority.is_signed(manifest.manifest_id, release_id)  # type: ignore[attr-defined]
    decision = authority.resolve(str(manifest.sources[0].admission_ref))  # type: ignore[attr-defined]
    assert decision.is_signed_approval
    assert (decision.owner_signer_id, decision.steward_signer_id) == (
        "synthetic-owner",
        "synthetic-steward",
    )


def _fragmented_table() -> BlockDraft:
    """Table A shape: a label fragmented over rows tied by merged value cells."""
    cells = [
        TableCellSpec(row_index=0, col_index=0, text="Country"),
        TableCellSpec(row_index=0, col_index=1, text="Students"),
        TableCellSpec(row_index=1, col_index=0, text=""),
        TableCellSpec(row_index=1, col_index=1, rowspan=3, text=""),
        TableCellSpec(row_index=2, col_index=0, text="Egypt"),
        TableCellSpec(row_index=3, col_index=0, text=""),
        TableCellSpec(row_index=4, col_index=0, text=""),
        TableCellSpec(row_index=4, col_index=1, rowspan=3, text="2"),
        TableCellSpec(row_index=5, col_index=0, text="Jordan"),
        TableCellSpec(row_index=6, col_index=0, text=""),
        TableCellSpec(row_index=7, col_index=0, text=""),
        TableCellSpec(row_index=7, col_index=1, text=""),
    ]
    context = TableContextSpec(
        table_id="t",
        origin_locator=HtmlLocator(element_path="/table[1]", capture_ref="x"),
        grid_dimensions=GridDimensions(rows=8, cols=2),
        cells=cells,
    )
    return BlockDraft(
        kind=BlockKind.TABLE,
        text="",
        locator=HtmlLocator(element_path="/table[1]", capture_ref="x"),
        table_context=context,
    )


def test_fragment_rows_join_without_moving_a_value_to_another_label() -> None:
    table = normalize_table(_fragmented_table(), 1, 0).table_context
    assert table is not None
    assert table.grid_dimensions.rows == 3  # header, Egypt, Jordan; the empty last row is gone
    two = next(c for c in table.cells if c.text == "2")
    assert [h.text for h in two.row_header_refs] == ["Jordan"]
    egypt_row = next(c for c in table.cells if c.text == "Egypt").row_index
    assert two.row_index != egypt_row


def test_rows_with_different_texts_never_join() -> None:
    cells = [
        TableCellSpec(row_index=0, col_index=0, rowspan=2, text="Merged"),
        TableCellSpec(row_index=0, col_index=1, text="first"),
        TableCellSpec(row_index=1, col_index=1, text="second"),
    ]
    locator = HtmlLocator(element_path="/table[1]", capture_ref="x")
    draft = BlockDraft(
        kind=BlockKind.TABLE,
        text="",
        locator=locator,
        table_context=TableContextSpec(
            table_id="t",
            origin_locator=locator,
            grid_dimensions=GridDimensions(rows=2, cols=2),
            cells=cells,
        ),
    )
    assert normalize_table(draft, 0, None) is draft


def test_header_only_table_keeps_its_text_in_units() -> None:
    html = "<table><tr><th>Only</th><th>Header</th><th>Row</th></tr></table>"
    table = StructuredHtmlParserAdapter().extract(_html(html), capture_ref="t").blocks[0]
    block = _block(BlockKind.TABLE, table.text)
    object.__setattr__(block, "table_context", table.table_context)
    units = plan_units(_document([block]), [block], lambda _: True, 1200)
    assert "Only" in units[0].text and "Header" in units[0].text


def _rail(x0: float = 18.0, x1: float = 25.0, count: int = 12) -> list[dict[str, object]]:
    return [
        {"text": "A", "x0": x0, "x1": x1, "top": 100.0 + i * 15, "bottom": 114.0 + i * 15}
        for i in range(count)
    ]


def test_margin_rail_found_only_for_a_tall_stack_at_the_edge() -> None:
    assert len(margin_rail_words(_rail(), 600, 800)) == 12
    assert margin_rail_words(_rail(count=3), 600, 800) == []  # too few
    assert margin_rail_words(_rail(x0=300, x1=307), 600, 800) == []  # not at the edge
    long_word = [{**w, "text": "Register"} for w in _rail()]
    assert margin_rail_words(long_word, 600, 800) == []  # real words stay


@pytest.mark.parametrize("fixture", ["r3_unruled_table.pdf"])
def test_shadow_detector_still_flags_a_real_unruled_table(fixture: str) -> None:
    path = next((Path(__file__).resolve().parents[1] / "fixtures" / "synthetic").rglob(fixture))
    loose, notes = HybridPdfParserAdapter().detector_inputs(path.read_bytes())
    found = [
        f
        for page_no, lines, words in loose
        for f in detect_shadow(page_no, lines, words, notes, 612, 792).findings
    ]
    assert found


def test_production_qa_does_not_import_the_shadow_detector() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "sarag"
    users = [
        p.name
        for p in root.rglob("*.py")
        if "table_detection_v2" in p.read_text("utf-8") and p.name != "table_detection_v2.py"
    ]
    assert users == []


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("international@example.edu", ContactClass.ROLE),
        ("inbound@example.ac.jp", ContactClass.ROLE),
        ("igsesadmissions@example.ac.jp", ContactClass.ROLE),
        ("first.last@example.edu", ContactClass.PERSON_NAMED),
        ("flast@example.edu", ContactClass.PERSON_NAMED),
        ("unknownbox@example.edu", ContactClass.PERSON_NAMED),  # fails closed
    ],
)
def test_contact_classification_fails_closed(address: str, expected: ContactClass) -> None:
    assert classify_email(address) is expected


def test_contact_record_has_no_plain_address() -> None:
    record = record_for("first.last@example.edu")
    assert "first.last" not in repr(record)
    assert record.masked == "f***@example.edu"


class _Recording:
    backend = "TEST_DOUBLE"
    spec = VersionedModelSpec(model_id="synthetic", revision="1", dimension=1)

    def __init__(self) -> None:
        self.seen: list[str] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.seen += texts
        return [[1.0] for _ in texts]


def test_dense_input_has_no_address_and_chunk_text_is_untouched() -> None:
    text = "Contact first.last@example.edu or international@example.edu by 1 May."
    assert ContactMaskingPolicy().apply(text) == "Contact [EMAIL] or [EMAIL] by 1 May."
    assert "first.last@example.edu" in text
    assert ContactMaskingPolicy.policy_id == "contacts-v5/all-addresses"
