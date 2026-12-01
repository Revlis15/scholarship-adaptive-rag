"""Test helper: a throwaway owner key and signed ELT allowlists for synthetic manifests only."""

from __future__ import annotations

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


def payload_for(manifest: Mapping[str, Any], namespace: str, **overrides: Any) -> dict[str, Any]:
    """Approves every ADMITTED document of a synthetic manifest exactly as listed."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "schema": "sarag-elt-allowlist-v1",
        "allowlist_id": "test-allowlist",
        "corpus_label": manifest["corpus_label"],
        "namespace": namespace,
        "approval_epoch": 1,
        "issued_at": (now - timedelta(minutes=5)).isoformat(),
        "expires_at": (now + timedelta(days=1)).isoformat(),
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


def allowlist_for(
    manifest: Mapping[str, Any], namespace: str, **overrides: Any
) -> VerifiedAllowlist:
    return verify_allowlist(
        signed(payload_for(manifest, namespace, **overrides)),
        KEYS,
        corpus_label=manifest["corpus_label"],
    )
