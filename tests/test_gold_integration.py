"""Synthetic only: Gold v2 identity, typed citation and migration 0008 through real roles."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from elt_allowlist import KEYS, signed
from sarag.adapters.blobstore import LocalBlobStore
from sarag.adapters.gold import NAMESPACES, Configuration, GoldBinding, GoldCatalog, GoldDenied
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
from sarag.app.pg_rag import IndexBindingError, PgRag
from sarag.contracts.gold_locators import GoldCitationLocator, check_gold_citation
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.contracts.locators import TypedLocator
from sarag.jobs.admission import AdmissionDenied, verify_allowlist
from sarag.jobs.approve import approve_seal
from sarag.jobs.elt import run_elt
from sarag.jobs.gold_integration import integration_controls, manifest_bytes
from sarag.pipeline.embedding import HashingEmbedder
from sarag.storage.postgres import PgIndexSearch, RagRepository, connect
from test_phase7_synthetic import synth_db  # noqa: F401 (fixture)
from test_phase9c_focused import _roles


def fixture(config: Configuration) -> tuple[GoldCatalog, bytes]:
    doc_id = "FIXTURE-GOLD"
    artifact = canonical_json(
        {
            "source_id": doc_id,
            "edition": "test-e1",
            "blocks": [
                {
                    "kind": "table",
                    "text": "Synthetic Gold programme closes 07/02/2099.",
                    "locator": {"page": 2, "bbox": [1, 2, 3, 4], "unit": "pdf_points"},
                    "cells": [
                        {
                            "text": "07/02/2099",
                            "row": 0,
                            "column": 1,
                            "locator": {
                                "page": 2,
                                "bbox": None,
                                "table": "p2-t0",
                                "row": 0,
                                "column": 1,
                            },
                        }
                    ],
                }
            ],
        }
    )
    binding = GoldBinding(
        document_id=doc_id,
        edition="test-e1",
        sha256=sha256_hex(artifact),
        input_ref=f"{NAMESPACES[config]}/{doc_id}.json",
        bytes=len(artifact),
        research_admission="APPROVED_INTERNAL",
        privacy="APPROVED_FOR_EXACT_SANITIZED_BYTES",
        publication="PENDING_SEPARATE",
    )
    return GoldCatalog("synthetic-local", config, "a" * 64, {doc_id: binding}), artifact


@pytest.mark.parametrize(
    "change",
    [
        "document_id",
        "edition",
        "digest",
        "configuration",
        "page",
        "column",
        "unsupported",
        "missing",
        "unknown",
        "bbox",
    ],
)
def test_gold_citation_refuses_malformed_or_cross_asset_anchor(change: str) -> None:
    catalog, artifact = fixture("STRICT_VERIFIED")
    anchor = GoldJsonImporter(catalog).import_segments(artifact, "FIXTURE-GOLD")[0]["locator"]
    identity = dict(anchor["identity"])
    if change == "document_id":
        anchor["identity"]["document_id"] = "FIXTURE-OTHER"
    elif change == "edition":
        anchor["identity"]["edition"] = "other"
    elif change == "digest":
        anchor["identity"]["sanitized_sha256"] = "b" * 64
    elif change == "configuration":
        anchor["identity"]["configuration"] = "EXTENDED_INTERNAL"
    elif change == "page":
        anchor["locator"]["page"] = 0
    elif change == "column":
        anchor["cells"][0]["column"] = 9
    elif change == "unsupported":
        anchor["locator"] = "https://example.invalid"
    elif change == "missing":
        del anchor["locator"]
    elif change == "bbox":
        anchor["locator"]["bbox"] = [9, 2, 3, 4]
    else:
        anchor["cells"][0]["text"] = "unexpected cell payload"
    with pytest.raises(ValueError, match="GOLD_CITATION_"):
        check_gold_citation(anchor, "FIXTURE-GOLD", "STRICT_VERIFIED", identity)


def test_gold_parser_does_not_read_or_accept_wrong_source_bytes() -> None:
    catalog, artifact = fixture("STRICT_VERIFIED")
    parser = GoldJsonImporter(catalog)
    with pytest.raises(GoldDenied, match="DENY_DIGEST"):
        parser.import_segments(artifact.replace(b"test-e1", b"test-e2"), "FIXTURE-GOLD")
    with pytest.raises(GoldDenied, match="DENY_CONFIG"):
        parser.import_segments(artifact, "FIXTURE-OTHER")


@pytest.mark.skipif(not os.environ.get("SARAG_TEST_RAG_ADMIN_URL"), reason="needs isolated DB")
@pytest.mark.parametrize("configuration", ["STRICT_VERIFIED", "EXTENDED_INTERNAL"])
def test_gold_v2_runtime_roles_seal_and_read_back_exact_citation(
    synth_db: dict[str, str],  # noqa: F811 (fixture)
    tmp_path: Path,
    configuration: Configuration,
) -> None:
    db = _roles(synth_db)
    catalog, artifact = fixture(configuration)
    now = datetime.now(UTC)
    manifest, config, payload = integration_controls(
        catalog,
        issued_at=now - timedelta(seconds=5),
        expires_at=now + timedelta(minutes=3),
        epoch=2,
    )
    data = manifest_bytes(manifest)
    binding = payload.binding
    root = tmp_path / "input"
    path = root / binding.manifest_key
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    (root / manifest.documents[0].raw_key).write_bytes(artifact)
    raw = GoldEltInputStore(root, catalog, binding.manifest_key)
    with pytest.raises(GoldDenied, match="DENY_NAMESPACE"):
        raw.read("raw/FIXTURE-GOLD.json")
    with pytest.raises(GoldDenied, match="DENY_NAMESPACE"):
        other = "sanitized-extended" if configuration == "STRICT_VERIFIED" else "sanitized-strict"
        raw.read(f"{other}/FIXTURE-GOLD.json")
    envelope = signed(payload.model_dump(mode="json", by_alias=True))
    verified = verify_allowlist(envelope, KEYS, corpus_label=payload.corpus_label)
    with pytest.raises(AdmissionDenied, match="DENY_APPROVAL_BINDING"):
        verified.check_run(
            manifest_key=binding.manifest_key,
            manifest_sha256=binding.manifest_sha256,
            corpus_label=payload.corpus_label,
            pipeline_config_hash="0" * 64,
            index_id=binding.index_id,
        )
    with connect(db["approver"]) as conn:
        approval = approve_seal(
            conn,
            allowlist_bytes=envelope,
            keys=KEYS,
            manifest_bytes=data,
            manifest_key=binding.manifest_key,
            config=config,
            index_id=binding.index_id,
        )
        assert approval.documents == 1
    parsed = tmp_path / "parsed"
    parsed.mkdir()
    parser = GoldJsonImporter(catalog)
    with connect(db["rag"]) as conn:
        result = run_elt(
            store=LocalBlobStore(parsed),
            raw_store=raw,
            repo=RagRepository(conn),
            manifest_key=binding.manifest_key,
            config=config,
            embedder=HashingEmbedder(config.embedding),
            index_id=binding.index_id,
            allowlist=verified,
            parsers={"application/json": parser},
            log=lambda *a, **k: None,
        )
    assert result.status == "SUCCEEDED" and result.index_state == "SEALED"
    with connect(db["reader"]) as conn:
        search = PgIndexSearch(conn, binding.index_id)
        assert search.state == "SEALED" and search.content_digest == search.content_digest_now()
        chunk_id = conn.execute("SELECT chunk_id FROM rag.chunks").fetchone()[0]
        chunk = search.hydrate([chunk_id, "0" * 64])[chunk_id]
        assert chunk.locators == [parser.import_segments(artifact, "FIXTURE-GOLD")[0]["locator"]]
        assert search.hydrate(["0" * 64]) == {}
        assert search.authorize([chunk_id], ["FIXTURE-GOLD"]) == ({chunk_id}, {"FIXTURE-GOLD"})
        assert search.binding_sha256 is not None and search.member_digest is not None
        from sarag.storage.postgres import index_identity

        index_ref = (
            f"{binding.index_id}@{index_identity(search.binding_sha256, search.member_digest)}"
        )
    with pytest.raises(IndexBindingError, match="INDEX_NOT_APPROVED_FOR_SERVING"):
        PgRag(db["reader"], binding.index_id, config).warm()
    rag = PgRag(db["reader"], binding.index_id, config, publication_approved_index=index_ref)
    try:
        # Exact lexical positive control for the extractive test double, not a relevance test.
        cited = rag.ask("Synthetic Gold programme closes", uuid.uuid4())
        assert cited["action"] == "ANSWER", cited["reason_code"]
        anchor = cited["citations"][0]["anchor"]
        assert anchor["source_variant_id"] == "FIXTURE-GOLD"
        assert anchor["locator"] == chunk.locators[0]
        location = TypeAdapter(TypedLocator).validate_python(anchor["locator"])
        assert isinstance(location, GoldCitationLocator) and location.identity.edition == "test-e1"
        assert rag.admitted_documents(index_ref, ["FIXTURE-GOLD"]) == ["FIXTURE-GOLD"]
        assert rag.admitted_documents("foreign", ["FIXTURE-GOLD"]) == []
    finally:
        if rag._conn is not None:
            rag._conn.close()
