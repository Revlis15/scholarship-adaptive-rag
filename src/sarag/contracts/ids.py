"""SC28 canonical identifiers and hashing conventions.

- UUID = RFC 4122 UUIDv4 for events/identities.
- SHA256Hex = 64 lowercase hex characters (full digest, never truncated).
- source_id = existing SRCxxx registry identifier.
- Deterministic IDs (parser-derived blocks, ChunkSet, Chunk, Build) are the SHA-256 of
  canonical JSON (UTF-8, sorted keys) that carries ``schema_version``.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Annotated, Any

from pydantic import UUID4, StringConstraints

SCHEMA_VERSION = "v1"
# V3.2 r3.2 V32-04a E6: schema_version per derived-record kind. Kinds not listed keep
# SCHEMA_VERSION; a change to a kind's payload field list must bump that kind's version.
KIND_SCHEMA_VERSIONS = {"chunkset": "v2", "chunk": "v2"}

SHA256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
# ADR-003 (proposed V3.2 r3.3): corpus V2.1 IDs next to the backward-compatible SRC### form.
_SOURCE_PATTERN = (\n    r"^(?:SRC\\d{3}|(?:DOC|HUST|V21|HUC|HLK)-\\d{3}|"\n    r"V22(?:G|J|A|S)-\\d{3}|V22D-\\d{12,20})$"\n)\nSourceId = Annotated[str, StringConstraints(pattern=_SOURCE_PATTERN)]
NonEmptyStr = Annotated[str, StringConstraints(min_length=1)]

__all__ = [
    "KIND_SCHEMA_VERSIONS",
    "SCHEMA_VERSION",
    "UUID4",
    "NonEmptyStr",
    "SHA256Hex",
    "SourceId",
    "canonical_json",
    "content_id",
    "new_uuid4",
    "sha256_hex",
]


def canonical_json(payload: Any) -> bytes:
    """Canonical JSON bytes: UTF-8, sorted keys, no insignificant whitespace."""
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_id(kind: str, payload: Any) -> str:
    """Deterministic SHA-256 identity of a canonical, schema-versioned payload (E1)."""
    version = KIND_SCHEMA_VERSIONS.get(kind, SCHEMA_VERSION)
    return sha256_hex(canonical_json({"schema_version": version, "kind": kind, "payload": payload}))


def new_uuid4() -> uuid.UUID:
    return uuid.uuid4()
