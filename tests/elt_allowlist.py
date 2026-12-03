"""Test helper: a throwaway owner key and signed ELT allowlists (v2) for test manifests only."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from sarag.jobs.admission import (
    VerifiedAllowlist,
    generate_key,
    sign_allowlist,
    trusted_keys,
    verify_allowlist,
)
from sarag.jobs.elt import default_parsers, parser_key

PRIVATE, PUBLIC = generate_key()
KEY_ID = "test-owner"
KEYS = trusted_keys(f"{KEY_ID}={PUBLIC}")
MANIFEST_KEY = "raw/manifests/smoke.json"


def manifest_bytes(manifest: Mapping[str, Any]) -> bytes:
    """The exact bytes the tests write for a manifest (the approval binds their SHA-256)."""
    return json.dumps(manifest).encode("utf-8")


def payload_for(
    manifest: Mapping[str, Any],
    namespace: str,
    *,
    index_id: str = "smoke-idx",
    manifest_key: str = MANIFEST_KEY,
    pipeline: str = "smoke-hashing",
    corpus_class: str | None = None,
    data: bytes | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    """Approves every ADMITTED document of a test manifest exactly as listed, for exactly this
    manifest, pipeline build and index. ``raw/`` namespaces default to the synthetic class."""
    from sarag.jobs.cli import load_pipeline

    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "schema": "sarag-elt-allowlist-v2",
        "allowlist_id": "test-allowlist",
        "corpus_label": manifest["corpus_label"],
        "corpus_class": corpus_class
        or ("synthetic" if namespace.startswith("raw/") else "research"),
        "namespace": namespace,
        "approval_epoch": 1,
        "issued_at": (now - timedelta(minutes=5)).isoformat(),
        "expires_at": (now + timedelta(days=1)).isoformat(),
        "binding": {
            "manifest_key": manifest_key,
            "manifest_sha256": hashlib.sha256(data or manifest_bytes(manifest)).hexdigest(),
            "pipeline_config_hash": load_pipeline(pipeline).config_hash,
            "index_id": index_id,
        },
        "parsers": {mime: parser_key(a) for mime, a in default_parsers().items()},
        "entries": [
            {
                "document_id": d["document_id"],
                "input_ref": d["raw_key"],
                "sha256": d["sha256"],
                "mime": d["mime"],
                "edition": (d.get("metadata") or {}).get("edition"),
                "admission": "ADMITTED",
                "privacy": "APPROVED",
            }
            for d in manifest["documents"]
            if d["admission"] == "ADMITTED"
        ],
    }
    payload.update(overrides)
    return payload


def signed(payload: Mapping[str, Any], private: bytes = PRIVATE, key_id: str = KEY_ID) -> bytes:
    return sign_allowlist(payload, private, key_id)


def approve(
    url: str,
    manifest: Mapping[str, Any],
    namespace: str,
    *,
    index_id: str = "smoke-idx",
    manifest_key: str = MANIFEST_KEY,
    pipeline: str = "smoke-hashing",
    data: bytes | None = None,
    **overrides: Any,
) -> Any:
    """F1-A: the approval authority records the seal approval for exactly the allowlist the job
    will use (same payload arguments as ``allowlist_for``), through ``url`` (the approver role, or
    an administrator in tests without runtime roles)."""
    from sarag.jobs.approve import approve_seal
    from sarag.jobs.cli import load_pipeline
    from sarag.storage.postgres import connect

    payload = payload_for(
        manifest,
        namespace,
        index_id=index_id,
        manifest_key=manifest_key,
        pipeline=pipeline,
        data=data,
        **overrides,
    )
    with connect(url) as conn:
        return approve_seal(
            conn,
            allowlist_bytes=signed(payload),
            keys=KEYS,
            manifest_bytes=data or manifest_bytes(manifest),
            manifest_key=manifest_key,
            config=load_pipeline(pipeline),
            index_id=index_id,
        )


def allowlist_for(
    manifest: Mapping[str, Any], namespace: str, **overrides: Any
) -> VerifiedAllowlist:
    return verify_allowlist(
        signed(payload_for(manifest, namespace, **overrides)),
        KEYS,
        corpus_label=manifest["corpus_label"],
    )
