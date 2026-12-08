from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from elt_allowlist import KEY_ID, KEYS, PRIVATE, signed
from sarag.adapters.gold import (
    NAMESPACES,
    Configuration,
    GoldBinding,
    GoldCatalog,
    GoldDenied,
    GoldInput,
    ProgrammeCycle,
)
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs import elt, gold_pilot
from sarag.jobs.gold_pilot import PilotRuntime, propose_allowlist, run_gold_pilot


def _fixture(configuration: Configuration) -> tuple[GoldCatalog, dict[str, bytes]]:
    namespace = NAMESPACES[configuration]
    ids = ["fixture-html", "fixture-pdf"]
    if configuration == "EXTENDED_INTERNAL":
        ids.append("fixture-conditional")
    examples = {
        "fixture-html": [{"kind": "h2", "text": "Synthetic", "locator": "/html/body/h2[1]"}],
        "fixture-pdf": [
            {
                "kind": "table",
                "text": "Column",
                "locator": {"page": 2, "bbox": [1, 2, 3, 4], "unit": "pdf_points"},
                "cells": [
                    {
                        "text": "",
                        "row": 0,
                        "column": 2,
                        "rowspan": "2",
                        "colspan": 2,
                        "locator": {
                            "page": 2,
                            "table": "p2-t0",
                            "bbox": None,
                            "row": 0,
                            "column": 2,
                        },
                    }
                ],
            },
            {
                "kind": "footnote",
                "text": "Synthetic note",
                "locator": {"page": 1, "bbox": [10, 15, 100, 200], "unit": "native_image_pixels"},
            },
        ],
        "fixture-conditional": [{"text": "Synthetic CTSV", "locator": "field:body/paragraph:1"}],
    }
    data: dict[str, bytes] = {}
    bindings: dict[str, GoldBinding] = {}
    for doc_id in ids:
        key = f"{namespace}/{doc_id}.json"
        data[key] = canonical_json(
            {"source_id": doc_id, "edition": "1", "blocks": examples[doc_id]}
        )
        bindings[doc_id] = GoldBinding(
            document_id=doc_id,
            input_ref=key,
            edition="1",
            sha256=sha256_hex(data[key]),
            bytes=len(data[key]),
            research_admission="APPROVED_INTERNAL",
            privacy="APPROVED_FOR_EXACT_SANITIZED_BYTES",
            publication="PENDING_SEPARATE",
            publisher_date_status="UNKNOWN",
            conditional_ctsv_scope=doc_id == "fixture-conditional",
            programme_cycles=(
                ProgrammeCycle(programme_id="fixture", cycle=None, basis="synthetic"),
            ),
        )
    return GoldCatalog("synthetic-local-pilot", configuration, "0" * 64, bindings), data


def _payload(catalog: GoldCatalog) -> dict[str, Any]:
    now = datetime.now(UTC)
    return propose_allowlist(
        catalog,
        approval_epoch=2,
        issued_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(minutes=5),
    ).model_dump(mode="json", by_alias=True)


def _runtime(catalog: GoldCatalog) -> PilotRuntime:
    return PilotRuntime(signed(_payload(catalog)), KEYS, 2)


class _Store:
    def __init__(self, data: dict[str, bytes]) -> None:
        self.data = data
        self.opened: list[list[str]] = []
        self.reads: list[str] = []

    def open(self, bindings: Sequence[GoldBinding]) -> GoldInput:
        self.opened.append([binding.document_id for binding in bindings])
        return self

    def read(self, key: str) -> bytes:
        self.reads.append(key)
        if key not in self.data:
            raise FileNotFoundError(key)
        return self.data[key]


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("missing", "DENY_SIGNATURE"),
        ("key_untrusted", "DENY_SIGNATURE"),
        ("tampered", "DENY_SIGNATURE"),
        ("expired", "DENY_EXPIRED"),
        ("revoked", "DENY_REVOKED"),
        ("digest", "DENY_APPROVAL_BINDING"),
        ("edition", "DENY_APPROVAL_BINDING"),
        ("parser", "DENY_APPROVAL_BINDING"),
        ("mime", "DENY_MIME"),
        ("other_namespace", "DENY_NAMESPACE"),
        ("raw_ref", "DENY_NAMESPACE"),
        ("evaluation_ref", "DENY_NAMESPACE"),
        ("traversal", "DENY_NAMESPACE"),
        ("purpose", "DENY_PURPOSE"),
        ("v1_binding", "DENY_MANIFEST_FIELDS"),
        ("manifest_key", "DENY_APPROVAL_BINDING"),
        ("manifest_sha256", "DENY_APPROVAL_BINDING"),
        ("pipeline_config_hash", "DENY_APPROVAL_BINDING"),
        ("index_id", "DENY_APPROVAL_BINDING"),
        ("remote_embedding", "DENY_PURPOSE"),
        ("extra_member", "DENY_CONFIG"),
        ("missing_member", "DENY_CONFIG"),
        ("payload_pending", "DENY_PRIVACY"),
        ("dataset_pending", "DENY_PRIVACY"),
    ],
)
def test_batch_denials_precede_store_cache_and_output(
    case: str, reason: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog, data = _fixture("STRICT_VERIFIED")
    spy = _Store(data)
    payload = _payload(catalog)
    entry = payload["entries"][1]  # Breach is on a document outside the selected Pilot A sample.
    if case == "expired":
        now = datetime.now(UTC)
        payload.update(
            issued_at=(now - timedelta(days=2)).isoformat(),
            expires_at=(now - timedelta(days=1)).isoformat(),
        )
    if case == "digest":
        entry["sha256"] = "b" * 64
    if case == "edition":
        entry["edition"] = "2"
    if case == "parser":
        payload["parsers"]["application/json"] = "other"
    if case == "mime":
        entry["mime"] = "application/pdf"
    if case == "other_namespace":
        payload["namespace"] = "sanitized-extended/"
    if case == "raw_ref":
        entry["input_ref"] = "raw/archive/fixture.json"
    if case == "evaluation_ref":
        entry["input_ref"] = "evaluation/ground-truth.json"
    if case == "traversal":
        entry["input_ref"] = "sanitized-strict/../fixture.json"
    if case == "purpose":
        payload["allowlist_id"] = "public-publication"
    if case == "v1_binding":
        del payload["binding"]
    if case in {"manifest_key", "manifest_sha256", "pipeline_config_hash", "index_id"}:
        payload["binding"][case] = "a" * 64
    if case == "remote_embedding":
        payload["remote_embedding"] = {
            "provider": "gemini",
            "model_id": "synthetic-test",
            "destination": "generativelanguage.googleapis.com",
            "task": "RETRIEVAL_DOCUMENT",
            "data_class": "SANITIZED_INTERNAL",
            "max_texts": 1,
            "max_chars": 10,
        }
    if case == "extra_member":
        payload["entries"].append({**entry, "document_id": "fixture-conditional"})
    if case == "missing_member":
        payload["entries"].pop()
    if case == "payload_pending":
        entry["privacy"] = "PENDING"
    if case == "dataset_pending":
        pending = catalog.bindings["fixture-pdf"].model_copy(update={"privacy": "PENDING"})
        catalog = replace(catalog, bindings={**catalog.bindings, "fixture-pdf": pending})
    if case == "v1_binding":
        # The production signer refuses malformed payloads. Sign at the primitive
        # boundary so the verifier still has to reject a valid signature on one.
        import base64

        signature = Ed25519PrivateKey.from_private_bytes(PRIVATE).sign(canonical_json(payload))
        envelope = canonical_json(
            {
                "payload": payload,
                "signature": {
                    "alg": "Ed25519",
                    "key_id": KEY_ID,
                    "value": base64.urlsafe_b64encode(signature).decode("ascii").rstrip("="),
                },
            }
        )
    else:
        envelope = signed(payload)
    if case == "tampered":
        tampered = json.loads(envelope)
        tampered["payload"]["approval_epoch"] += 1
        envelope = canonical_json(tampered)
    runtime = PilotRuntime(
        b"" if case == "missing" else envelope,
        {} if case == "key_untrusted" else KEYS,
        3 if case == "revoked" else 2,
    )

    def no_cache(*args: Any) -> None:
        pytest.fail("cache constructed during failed admission")

    monkeypatch.setattr(gold_pilot, "_BatchCache", no_cache)
    with pytest.raises(GoldDenied, match=reason):
        run_gold_pilot(catalog, runtime, ("fixture-html",), spy.open, tmp_path, phase="a")
    assert spy.opened == spy.reads == []
    assert list(tmp_path.iterdir()) == []


def test_strict_rejects_extended_allowlist_and_extended_only_id(tmp_path: Path) -> None:
    strict, data = _fixture("STRICT_VERIFIED")
    extended, _ = _fixture("EXTENDED_INTERNAL")
    spy = _Store(data)
    for runtime, doc_id in (
        (_runtime(extended), "fixture-html"),
        (_runtime(strict), "fixture-conditional"),
    ):
        with pytest.raises(GoldDenied, match="DENY_CONFIG"):
            run_gold_pilot(strict, runtime, (doc_id,), spy.open, tmp_path, phase="a")
    assert spy.opened == []


@pytest.mark.parametrize(
    ("data", "updated_digest", "reason"),
    [
        (None, False, "DENY_NO_FALLBACK"),
        (b"modified", False, "DENY_DIGEST"),
        (b"%PDF-1.7", True, "DENY_MIME"),
        (b'{"question_id":"synthetic","ground_truth":"synthetic"}', True, "DENY_SCHEMA"),
    ],
)
def test_no_invalid_document_enters_cache_or_output(
    data: bytes | None,
    updated_digest: bool,
    reason: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog, samples = _fixture("STRICT_VERIFIED")
    binding = catalog.bindings["fixture-html"]
    if data is None:
        del samples[binding.input_ref]
    else:
        samples[binding.input_ref] = data
    if updated_digest and data is not None:
        binding = binding.model_copy(update={"sha256": sha256_hex(data), "bytes": len(data)})
        catalog = replace(catalog, bindings={**catalog.bindings, "fixture-html": binding})
    spy = _Store(samples)
    monkeypatch.setattr(gold_pilot._BatchCache, "get", lambda *_: pytest.fail("early cache lookup"))
    with pytest.raises(GoldDenied, match=reason):
        run_gold_pilot(catalog, _runtime(catalog), ("fixture-html",), spy.open, tmp_path, phase="a")
    assert spy.reads == [binding.input_ref]
    assert not list(tmp_path.rglob("pilot-*.json"))


def test_phase_b_waits_for_matching_sample_receipt(tmp_path: Path) -> None:
    catalog, data = _fixture("STRICT_VERIFIED")
    spy = _Store(data)
    runtime = _runtime(catalog)
    sample = ("fixture-pdf",)
    with pytest.raises(GoldDenied, match="DENY_PILOT_A_REQUIRED"):
        run_gold_pilot(catalog, runtime, sample, spy.open, tmp_path, phase="b")
    assert spy.opened == []
    run_gold_pilot(catalog, runtime, sample, spy.open, tmp_path, phase="a")
    receipt = tmp_path / "sanitized-strict/pilot-a.json"
    receipt.write_bytes(b"{}")
    with pytest.raises(GoldDenied, match="DENY_PILOT_A_RECEIPT"):
        run_gold_pilot(catalog, runtime, sample, spy.open, tmp_path, phase="b")
    assert spy.opened == [["fixture-pdf"], ["fixture-pdf"]]
    assert not list(tmp_path.rglob("pilot-b.json"))


def test_shared_document_cannot_reuse_other_configuration_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_instances = []
    base = gold_pilot._BatchCache

    class SpyCache(base):
        def __init__(self) -> None:
            super().__init__()
            cache_instances.append(self)

        def put(self, key: str, value: bytes) -> None:
            # Poison the earlier configuration once its document has completed the cache write.
            super().put(key, b"poisoned" if len(cache_instances) == 1 else value)

    monkeypatch.setattr(gold_pilot, "_BatchCache", SpyCache)
    for config in ("STRICT_VERIFIED", "EXTENDED_INTERNAL"):
        catalog, data = _fixture(config)
        run_gold_pilot(
            catalog, _runtime(catalog), ("fixture-html",), _Store(data).open, tmp_path, phase="a"
        )
    assert len(cache_instances) == 2


def test_staging_denies_existing_hardlink(tmp_path: Path) -> None:
    catalog, data = _fixture("STRICT_VERIFIED")
    doc_id = "fixture-html"
    snapshot = tmp_path / "frozen"
    documents = snapshot / "research_corpus/documents"
    documents.mkdir(parents=True)
    binding = catalog.bindings[doc_id]
    source = documents / f"{doc_id}.json"
    source.write_bytes(data[binding.input_ref])
    inputs = tmp_path / "inputs"
    store = inputs / "sanitized-strict"
    store.mkdir(parents=True)
    outside = tmp_path / "outside.json"
    outside.write_bytes(data[binding.input_ref])
    os.link(outside, store / source.name)
    with pytest.raises(GoldDenied, match="DENY_NAMESPACE"):
        run_gold_pilot(
            catalog,
            _runtime(catalog),
            (doc_id,),
            lambda bindings: gold_pilot._stage_store(snapshot, inputs, catalog, bindings),
            tmp_path,
            phase="a",
        )
    assert not list(tmp_path.rglob("pilot-*.json"))
    assert outside.read_bytes() == source.read_bytes()


def test_cli_synthetic_full_route_citation_and_idempotence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    record_property: Callable[[str, object], None],
) -> None:
    from elt_allowlist import KEY_ID, PUBLIC
    from sarag.app import generation
    from sarag.pipeline import chunkers, embedding, retrieval
    from sarag.storage import postgres

    called = Counter(
        dict.fromkeys(
            ("full_elt", "raw_parser", "chunker", "embedding", "llm", "indexer", "retrieval"), 0
        )
    )

    def forbidden(name: str) -> Callable[..., Any]:
        def refuse(*args: Any, **kwargs: Any) -> None:
            called[name] += 1
            pytest.fail(f"unexpected {name}")

        return refuse

    monkeypatch.setattr(elt, "run_elt", forbidden("full_elt"))
    monkeypatch.setattr(elt.HtmlParserAdapter, "extract", forbidden("raw_parser"))
    monkeypatch.setattr(elt.PdfParserAdapter, "extract", forbidden("raw_parser"))
    monkeypatch.setattr(chunkers, "make_chunker", forbidden("chunker"))
    monkeypatch.setattr(embedding, "make_embedder", forbidden("embedding"))
    monkeypatch.setattr(generation, "configured_generator", forbidden("llm"))
    monkeypatch.setattr(postgres.RagRepository, "ensure_index", forbidden("indexer"))
    monkeypatch.setattr(retrieval.Retriever, "retrieve", forbidden("retrieval"))
    monkeypatch.setattr(postgres, "connect", forbidden("retrieval"))

    strict, strict_data = _fixture("STRICT_VERIFIED")
    extended, extended_data = _fixture("EXTENDED_INTERNAL")
    snapshots = tmp_path / "frozen"
    documents = snapshots / "research_corpus/documents"
    documents.mkdir(parents=True)
    for key, payload in (strict_data | extended_data).items():
        (documents / key.split("/")[1]).write_bytes(payload)
    receipts = tmp_path / "GOLD_SYNC_RECEIPTS.json"
    receipts.write_bytes(b"synthetic-test-control")
    monkeypatch.setenv("SARAG_ELT_TRUSTED_KEYS", f"{KEY_ID}={PUBLIC}")
    monkeypatch.setenv("SARAG_ELT_MIN_APPROVAL_EPOCH", "2")
    monkeypatch.setattr(gold_pilot, "reconstruct_local_gold_marker", lambda data: data)
    monkeypatch.setattr(
        gold_pilot,
        "load_gold_catalogs",
        lambda *args: {"STRICT_VERIFIED": strict, "EXTENDED_INTERNAL": extended},
    )
    monkeypatch.setattr(gold_pilot, "_SAMPLE_SHARED", ("fixture-html",))
    monkeypatch.setattr(gold_pilot, "_SAMPLE_EXTENDED_ONLY", ("fixture-conditional",))
    workspace = tmp_path / "pilot"
    all_qa = []
    for short, catalog in (("strict", strict), ("extended", extended)):
        auth = tmp_path / f"{short}-synthetic-allowlist.json"
        auth.write_bytes(_runtime(catalog).signed_allowlist)
        args = [
            "--snapshot",
            str(snapshots),
            "--gold-receipts",
            str(receipts),
            "--workspace",
            str(workspace),
            "--allowlist",
            str(auth),
            "--configuration",
            short,
        ]
        assert gold_pilot.main([*args, "--phase", "a"]) == 0
        first = json.loads(capsys.readouterr().out)
        assert first["documents"] == (1 if short == "strict" else 2)
        assert gold_pilot.main([*args, "--phase", "b"]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["status"] == "PARSED_SEGMENTS_VERIFIED"
        assert result["documents"] == len(catalog.bindings)
        assert result["parsed_segments"] == (3 if short == "strict" else 4)
        assert result["table_cells"] == 1
        pdf = next(row for row in result["citation_qa"] if row["document_id"] == "fixture-pdf")
        for metric in (
            "pdf_point_locators",
            "page_local_table_ids",
            "poster_pixel_locators",
            "null_bbox_locators",
            "footnote_blocks",
            "null_programme_cycles",
        ):
            assert pdf[metric] == 1
        assert any(row.get("xpath_locators") == 1 for row in result["citation_qa"])
        assert all(
            row["original_source_open_and_ui"] == "NOT_TESTED" for row in result["citation_qa"]
        )
        all_qa.extend(result["citation_qa"])
        assert gold_pilot.main([*args, "--phase", "b"]) == 0
        assert json.loads(capsys.readouterr().out) == result
        namespace = NAMESPACES[catalog.configuration]
        path = workspace / "outputs" / namespace
        assert sorted(item.name for item in path.iterdir()) == ["pilot-a.json", "pilot-b.json"]
        content = (path / "pilot-b.json").read_bytes()
        assert sha256_hex(content) == result["output_sha256"]
        persisted = json.loads(content)["documents"]
        assert len({doc["source"]["document_id"] for doc in persisted}) == result["documents"]
        assert {doc["source"]["publication"] for doc in persisted} == {"PENDING_SEPARATE"}
        assert len(list((workspace / "inputs" / namespace).iterdir())) == result["documents"]
    assert not (workspace / "inputs/sanitized-strict/fixture-conditional.json").exists()
    record_property("gold_pilot_citation_qa", json.dumps(all_qa))
    record_property("gold_pilot_forbidden_calls", json.dumps(called))


def test_cli_without_trust_never_opens_controls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SARAG_ELT_TRUSTED_KEYS", raising=False)
    monkeypatch.setattr(gold_pilot, "read_confined", lambda *_: pytest.fail("unexpected I/O"))
    assert (
        gold_pilot.main(
            [
                "--snapshot",
                str(tmp_path / "unavailable"),
                "--gold-receipts",
                str(tmp_path / "unavailable"),
                "--workspace",
                str(tmp_path / "pilot"),
                "--allowlist",
                str(tmp_path / "unavailable"),
                "--configuration",
                "extended",
                "--phase",
                "a",
            ]
        )
        == 2
    )
    assert list(tmp_path.iterdir()) == []
