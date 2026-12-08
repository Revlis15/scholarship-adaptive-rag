from __future__ import annotations

import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from elt_allowlist import KEYS, payload_for, signed
from sarag.adapters.gold import (
    GOLD_PROFILE,
    GOLD_VERSION,
    GoldBinding,
    GoldCatalog,
    GoldDenied,
    GoldLoader,
    LocalGoldInputStore,
)
from sarag.adapters.gold_release import GoldReleasePin, load_gold_catalogs
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.elt import SourceManifest, default_parsers

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/synthetic/gold_adapter_cases.jsonl"
_CASES = [json.loads(line) for line in _FIXTURE.read_bytes().splitlines()]
_SNAPSHOT = "synthetic-test-only"


class SpyStore:
    def __init__(self, payload: bytes | None) -> None:
        self.payload = payload
        self.reads: list[str] = []

    def read(self, key: str) -> bytes:
        self.reads.append(key)
        if self.payload is None:
            raise FileNotFoundError(key)
        return self.payload


class SpyCache:
    def __init__(self) -> None:
        self.items: dict[str, bytes] = {}
        self.reads: list[str] = []
        self.writes: list[str] = []

    def get(self, key: str) -> bytes | None:
        self.reads.append(key)
        return self.items.get(key)

    def put(self, key: str, value: bytes) -> None:
        self.writes.append(key)
        self.items[key] = value


def _case(case: dict[str, Any]) -> tuple[GoldCatalog, SpyStore, SpyCache, dict[str, Any]]:
    fixture = case["input"]
    data = fixture["payload_utf8_exact"].encode()
    if case["test_id"] == "digest_mismatch":
        data += b" "
    binding = GoldBinding(
        document_id=fixture["document_id"],
        edition=case["approval_edition"],
        sha256=case["approval_digest"],
        input_ref="sanitized-strict/fixture-notice-1.json",
        parser_profile=fixture["parser_profile"],
        research_admission=fixture["admission"],
        privacy="APPROVED_FOR_EXACT_SANITIZED_BYTES"
        if fixture["privacy"] == "APPROVED"
        else "PENDING",
        publication="PENDING_SEPARATE",
    )
    catalog = GoldCatalog(_SNAPSHOT, "STRICT_VERIFIED", "0" * 64, {binding.document_id: binding})
    request = catalog.request(binding.document_id).model_dump()
    request.update({k: fixture[k] for k in ("edition", "mime", "sha256", "input_ref")})
    request["configuration"] = case["request_config"]
    # A missing sanitized object must terminate independent of a legacy RAW hint in the case.
    if "evaluation_ref" in fixture:
        request["evaluation_ref"] = fixture["evaluation_ref"]
    store = SpyStore(None if fixture.get("sanitized_missing") else data)
    return catalog, store, SpyCache(), request


@pytest.mark.parametrize("case", _CASES, ids=[case["test_id"] for case in _CASES])
def test_snapshot_synthetic_case(case: dict[str, Any]) -> None:
    catalog, store, cache, request = _case(case)
    loader = GoldLoader(catalog, store, cache)
    if case["expected"] == "ALLOW_IMPORT":
        imported = loader.load(request)
        expected = json.loads(case["input"]["payload_utf8_exact"])["blocks"][0]["locator"]
        assert json.loads(json.dumps(imported.segments()[0].locator["locator"])) == expected
        assert store.reads == [request["input_ref"]]
        assert len(cache.reads) == len(cache.writes) == 1
        return
    with pytest.raises(GoldDenied, match=f"^{case['expected']}$"):
        loader.load(request)
    assert cache.reads == cache.writes == []
    if case["test_id"] in {"digest_mismatch", "raw_fallback", "invalid_locator_approved_digest"}:
        assert store.reads == ["sanitized-strict/fixture-notice-1.json"]
    else:
        assert store.reads == []


@pytest.mark.parametrize(
    ("target", "code"),
    [
        (b"%PDF-1.7", "DENY_MIME"),
        (b"<html><p>synthetic</p></html>", "DENY_MIME"),
        (b'{"question_id":"test","ground_truth":"test"}', "DENY_SCHEMA"),
        (
            b'{"source_id":"fixture:wrong","edition":"fixture-edition-1",'
            b'"blocks":[{"text":"test","locator":"/html/p"}]}',
            "DENY_SOURCE_ID",
        ),
        (
            b'{"source_id":"fixture:notice-1","source_id":"fixture:notice-1",'
            b'"edition":"fixture-edition-1","blocks":[{"text":"test","locator":"/html/p"}]}',
            "DENY_SCHEMA",
        ),
    ],
)
def test_approved_bytes_must_match_sanitized_schema(target: bytes, code: str) -> None:
    catalog, _, cache, request = _case(_CASES[0])
    doc_id = request["document_id"]
    binding = catalog.bindings[doc_id].model_copy(update={"sha256": sha256_hex(target)})
    catalog = replace(catalog, bindings={doc_id: binding})
    store = SpyStore(target)
    with pytest.raises(GoldDenied, match=code):
        GoldLoader(catalog, store, cache).load(catalog.request(doc_id))
    assert store.reads == [request["input_ref"]] and not cache.reads and not cache.writes


@pytest.mark.parametrize(
    "ref",
    [
        "sanitized-strict/../fixture-notice-1.json",
        r"sanitized-strict\fixture-notice-1.json",
        "sanitized-strict/fixture-notice-1.json:ads",
        "sanitized-extended/fixture-notice-1.json",
        "sanitized-strict/fixture-notice-1.md",
        "/sanitized-strict/fixture-notice-1.json",
        "D:/sanitized-strict/fixture-notice-1.json",
        "gs://bucket/sanitized-strict/fixture-notice-1.json",
        "sanitized-strict/%2e%2e/fixture-notice-1.json",
        "evidence/fixture-notice-1.json",
    ],
)
def test_namespace_before_any_io(ref: str) -> None:
    catalog, store, cache, request = _case(_CASES[0])
    request["input_ref"] = ref
    with pytest.raises(GoldDenied, match="DENY_NAMESPACE"):
        GoldLoader(catalog, store, cache).load(request)
    assert store.reads == cache.reads == cache.writes == []


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"purpose": "public_publication"}, "DENY_PUBLICATION"),
        ({"snapshot_version": "not-approved"}, "DENY_SNAPSHOT"),
        ({"document_id": "fixture:extended-only"}, "DENY_CONFIG"),
        ({"parser_profile": "other"}, "DENY_APPROVAL_BINDING"),
        ({"parser_version": "2"}, "DENY_APPROVAL_BINDING"),
        ({"sha256": "1" * 64}, "DENY_APPROVAL_BINDING"),
        ({"raw_override_ref": "raw/x.html"}, "DENY_MANIFEST_FIELDS"),
    ],
)
def test_gate_with_seeded_cache_has_no_side_effects(
    overrides: dict[str, str], expected: str
) -> None:
    catalog, store, cache, request = _case(_CASES[0])
    cache.items["unsafe"] = b"cached"
    with pytest.raises(GoldDenied, match=expected):
        GoldLoader(catalog, store, cache).load(request | overrides)
    assert store.reads == cache.reads == cache.writes == []


def test_cache_poisoning_and_digest_revalidation() -> None:
    catalog, store, cache, request = _case(_CASES[0])
    loader = GoldLoader(catalog, store, cache)
    original = loader.load(request)
    assert loader.load(request).segments() == original.segments()
    (key,) = cache.items
    cache.items[key] = b'{"publication":"approved"}'
    with pytest.raises(GoldDenied, match="DENY_CACHE_POISONING"):
        loader.load(request)
    assert cache.writes == [key]
    store.payload = b"unapproved new edition"
    with pytest.raises(GoldDenied, match="DENY_DIGEST"):
        loader.load(request)
    assert cache.reads == [key, key, key]


def test_real_locator_shapes_keep_coordinates_spans_and_nulls() -> None:
    catalog, _, cache, request = _case(_CASES[0])
    doc_id = request["document_id"]
    blocks = [
        {
            "kind": "tr",
            "text": "synthetic table",
            "page": 1,
            "bbox": [1, 2, 30, 40],
            "locator": {"page": 1, "bbox": [1, 2, 30, 40], "table": 1, "row": 0},
            "cells": [
                {
                    "text": "",
                    "row": 0,
                    "column": 2,
                    "locator": {"page": 1, "bbox": None, "table": "p1-t0", "row": 0, "column": 2},
                },
                {
                    "text": "Cell",
                    "locator": "/html/table/tr[1]/td[2]",
                    "rowspan": "2",
                    "colspan": "1",
                },
            ],
        },
        {
            "kind": "footnote",
            "text": "note",
            "locator": {"page": 1, "bbox": [2, 3, 4, 5], "unit": "native_image_pixels"},
        },
        {
            "kind": "p",
            "text": "PDF box",
            "locator": {
                "page": 2,
                "kind": "pdf",
                "bbox": {"x0": 1, "top": 2, "x1": 3, "bottom": 4},
            },
        },
        {
            "kind": "pdf_text",
            "text": "explicit string and box",
            "page": 2,
            "bbox": [1, 2, 3, 4],
            "locator": "physical page 2 bbox 1,2,3,4",
        },
    ]
    data = canonical_json({"source_id": doc_id, "edition": request["edition"], "blocks": blocks})
    new = catalog.bindings[doc_id].model_copy(update={"sha256": sha256_hex(data)})
    catalog = replace(catalog, bindings={doc_id: new})
    document = GoldLoader(catalog, SpyStore(data), cache).load(catalog.request(doc_id))
    assert document.payload.model_dump(mode="json", exclude_unset=True)["blocks"] == blocks
    assert [x.locator["locator"] for x in document.segments()] == [b["locator"] for b in blocks]
    assert document.segments()[0].locator["cells"] == blocks[0]["cells"]


def test_local_stores_do_not_cross_configuration(tmp_path: Path) -> None:
    strict, extended = tmp_path / "sanitized-strict", tmp_path / "sanitized-extended"
    strict.mkdir()
    extended.mkdir()
    (extended / "extended-only.json").write_bytes(b"synthetic")
    store = LocalGoldInputStore(strict, "STRICT_VERIFIED")
    with pytest.raises(GoldDenied, match="DENY_NAMESPACE"):
        store.read("sanitized-extended/extended-only.json")
    with pytest.raises(FileNotFoundError):
        store.read("sanitized-strict/extended-only.json")
    assert (
        LocalGoldInputStore(extended, "EXTENDED_INTERNAL").read(
            "sanitized-extended/extended-only.json"
        )
        == b"synthetic"
    )


def test_symlink_or_junction_cannot_open_other_store(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "doc.json").write_bytes(b"synthetic")
    root = tmp_path / "sanitized-strict"
    try:
        root.symlink_to(outside, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        subprocess.run(
            ["cmd.exe", "/c", "mklink", "/J", str(root), str(outside)],
            check=True,
            capture_output=True,
        )
    with pytest.raises(GoldDenied, match="DENY_NAMESPACE"):
        LocalGoldInputStore(root, "STRICT_VERIFIED")


def test_hardlinked_document_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "sanitized-strict"
    root.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_bytes(b"synthetic")
    os.link(outside, root / "doc.json")
    with pytest.raises(GoldDenied, match="DENY_NAMESPACE"):
        LocalGoldInputStore(root, "STRICT_VERIFIED").read("sanitized-strict/doc.json")


def _fake_controls(root: Path) -> tuple[GoldReleasePin, bytes]:
    version, candidate, doc, edition = _SNAPSHOT, "candidate", "sample", "edition"
    configs = ["STRICT_VERIFIED", "EXTENDED_INTERNAL"]
    programme_cycles = [{"programme_id": "sample-programme", "cycle": None, "basis": "fixture"}]
    derivative = {"path": f"research_corpus/documents/{doc}.json", "sha256": "1" * 64}
    body = {
        "OWNER_APPROVAL_RECORD.json": {
            "record_type": "OWNER_INTERNAL_RESEARCH_APPROVAL",
            "snapshot_version": version,
            "candidate_sha256": "2" * 64,
            "candidate_version": candidate,
            "approval": "APPROVED_INTERNAL",
            "freeze": "AUTHORIZED",
            "public_publication": "PENDING_SEPARATE",
        },
        "SourceManifest.jsonl": {
            "source_id": doc,
            "edition": edition,
            "configs": configs,
            "raw_sha256": "3" * 64,
            "published_at": None,
            "generation": "11",
            "programme_cycles": programme_cycles,
            "scope": "READY",
            "admission": "PENDING",
            "derivative": {
                "json": derivative,
                "markdown": {
                    "path": f"research_corpus/documents/{doc}.md",
                    "sha256": "4" * 64,
                },
            },
        },
        "SOURCE_APPROVAL_BINDINGS.jsonl": {
            "source_id": doc,
            "edition": edition,
            "configurations": configs,
            "sanitized_sha256": derivative["sha256"],
            "approval_record": "OWNER_APPROVAL_RECORD.json",
            "research_admission": "APPROVED_INTERNAL",
            "privacy": "APPROVED_FOR_EXACT_SANITIZED_BYTES",
            "public_publication": "PENDING_SEPARATE",
        },
        "ELT_SANITIZED_HANDOFF_MAPPING.jsonl": {
            "document_id": doc,
            "sanitized_derivative": derivative,
            "original_mime": "text/html",
            "sanitized_mime": "application/json",
            "source_sha256_historical": "3" * 64,
            "historical_generation": "11",
            "historical_origin": "gs://test/raw/x.html",
            "authority_url": None,
            "metadata": {
                "configurations": configs,
                "programme_cycles": programme_cycles,
                "edition": edition,
                "scope_status": "READY",
                "publisher_date_status": "UNKNOWN",
            },
            "pending_import": {"raw_key": None, "elt_manifest_version": None},
        },
    }
    for short in ("strict", "extended"):
        body[f"config/{short}.json"] = {
            "configuration": short,
            "version": candidate,
            "documents": 1,
            "source_ids": [doc],
        }
    for name, value in body.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(canonical_json(value))
    digest = {name: sha256_hex((root / name).read_bytes()) for name in body}
    snapshot = {
        "version": version,
        "official_snapshot": True,
        "status": "FROZEN_APPROVED_INTERNAL",
        "signed_candidate_sha256": "2" * 64,
        "signed_candidate_version": candidate,
        "source_count": 1,
        "public_publication": "PENDING_SEPARATE",
        "source_approval_bindings": "SOURCE_APPROVAL_BINDINGS.jsonl",
        "source_manifest": "SourceManifest.jsonl",
        "approval_record_sha256": digest["OWNER_APPROVAL_RECORD.json"],
        "source_manifest_sha256": digest["SourceManifest.jsonl"],
        "source_approval_bindings_sha256": digest["SOURCE_APPROVAL_BINDINGS.jsonl"],
        "configurations": [
            {
                "configuration": short,
                "document_count": 1,
                "candidate_config_sha256": digest[f"config/{short}.json"],
            }
            for short in ("strict", "extended")
        ],
    }
    lineage = {
        "snapshot_version": version,
        "signed_payload_sha256": "2" * 64,
        "approval_record_sha256": snapshot["approval_record_sha256"],
        "conditional_ctsv_exception_sources": 0,
        "ctsv_dates": "UNKNOWN",
        "ctsv_confirmed_coverage": False,
        "snapshot_window": ["2026-01-01", "2026-11-16"],
        "rolling_window": ["2026-01-01", None],
    }
    (root / "SNAPSHOT_MANIFEST.json").write_bytes(canonical_json(snapshot))
    (root / "LINEAGE.json").write_bytes(canonical_json(lineage))
    inventory = [
        {
            "key": f"releases/{version}/governance/{path}",
            "sha256": value,
            "bytes": 1,
            "generation": "12",
        }
        for path, value in digest.items()
        if path != "ELT_SANITIZED_HANDOFF_MAPPING.jsonl"
    ]
    inventory += [
        {
            "key": f"releases/{version}/documents/shared/{doc}.{ext}",
            "sha256": value,
            "bytes": 1,
            "generation": "13",
        }
        for ext, value in (("json", "1" * 64), ("md", "4" * 64))
    ]
    marker = canonical_json(
        {
            "version": version,
            "tier": "GOLD",
            "status": "DATA_SYNC_VERIFIED",
            "publication": "PENDING_SEPARATE",
            "snapshot_checksums_sha256": "5" * 64,
            "documents": 1,
            "strict_shared": 1,
            "extended_only": 0,
            "objects": inventory,
            "payload_objects": len(inventory),
            "payload_bytes": len(inventory),
        }
    )
    pin = GoldReleasePin(
        version,
        "14",
        sha256_hex(marker),
        sha256_hex(canonical_json(snapshot)),
        "5" * 64,
        digest["ELT_SANITIZED_HANDOFF_MAPPING.jsonl"],
        sha256_hex(canonical_json(lineage)),
        1,
        1,
    )
    return pin, marker


@pytest.mark.parametrize(
    "name",
    [
        "OWNER_APPROVAL_RECORD.json",
        "config/strict.json",
        "SOURCE_APPROVAL_BINDINGS.jsonl",
        "ELT_SANITIZED_HANDOFF_MAPPING.jsonl",
        "SNAPSHOT_MANIFEST.json",
    ],
)
def test_approval_catalog_rejects_edited_controls(tmp_path: Path, name: str) -> None:
    pin, marker = _fake_controls(tmp_path)
    catalog = load_gold_catalogs(tmp_path, marker, "14", pin=pin)
    request = catalog["STRICT_VERIFIED"].request("sample")
    assert (request.parser_profile, request.parser_version) == (GOLD_PROFILE, GOLD_VERSION)
    assert catalog["STRICT_VERIFIED"].bindings["sample"].programme_cycles[0].cycle is None
    with (tmp_path / name).open("ab") as file:
        file.write(b" ")
    with pytest.raises(GoldDenied, match="DENY_RELEASE_CONTROLS"):
        load_gold_catalogs(tmp_path, marker, "14", pin=pin)


def test_approval_catalog_rejects_unpinned_marker_or_generation(tmp_path: Path) -> None:
    pin, marker = _fake_controls(tmp_path)
    for data, gen in ((marker + b" ", "14"), (marker, "15")):
        with pytest.raises(GoldDenied, match="DENY_GOLD_MARKER"):
            load_gold_catalogs(tmp_path, data, gen, pin=pin)


def test_existing_synthetic_elt_manifest_and_parsers_remain_opt_in() -> None:
    fixture = Path(__file__).parents[1] / "fixtures/dev_synthetic/elt_manifest.json"
    manifest = SourceManifest.model_validate_json(fixture.read_bytes())
    assert manifest.documents
    from sarag.adapters.parsers.sanitized_json import SanitizedJsonImporter

    parsers = default_parsers()
    assert set(parsers) == {"application/pdf", "text/html", "application/json"}
    assert type(parsers["application/json"]) is SanitizedJsonImporter
    assert all(doc.raw_key.startswith("raw/") for doc in manifest.documents)


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("exact", None),
        ("wrong_configuration", "DENY_CONFIG"),
        ("wrong_parser", "DENY_APPROVAL_BINDING"),
        ("revoked", "DENY_REVOKED"),
        ("signature_required", "DENY_SIGNATURE"),
    ],
)
def test_phase9c_runtime_allowlist_is_a_separate_gate(scenario: str, expected: str | None) -> None:
    catalog, store, cache, request = _case(_CASES[0])
    doc_id = request["document_id"]
    binding = catalog.bindings[doc_id]
    candidate = {
        "corpus_label": "another-cohort"
        if scenario == "wrong_configuration"
        else catalog.elt_corpus_label,
        "documents": [
            {
                "document_id": doc_id,
                "raw_key": binding.input_ref,
                "sha256": binding.sha256,
                "mime": binding.mime,
                "admission": "ADMITTED",
                "metadata": {"edition": binding.edition},
            }
        ],
    }
    payload = payload_for(
        candidate,
        "sanitized-strict/",
        parsers={
            binding.mime: "wrong-parser" if scenario == "wrong_parser" else binding.elt_parser_key
        },
    )
    verifier = {
        "signed_allowlist": signed(payload),
        "trusted_keys": {} if scenario == "signature_required" else KEYS,
        "min_epoch": 2 if scenario == "revoked" else 1,
    }
    loader = GoldLoader(catalog, store, cache)
    if expected is None:
        assert loader.load_for_elt(doc_id, **verifier).document_id == doc_id
        assert store.reads == [binding.input_ref]
    else:
        with pytest.raises(GoldDenied, match=expected):
            loader.load_for_elt(doc_id, **verifier)
        assert store.reads == cache.reads == cache.writes == []
