"""Local immutable artifact store (ArtifactStorePort).

``fixture://<relative path>`` resolves inside the read-only fixture root;
``artifact://sha256/<hex>`` is content-addressed under a writable store root.
A Neon Object Storage (S3-compatible) adapter can implement the same port later.
"""

from __future__ import annotations

from pathlib import Path

from sarag.contracts.ids import sha256_hex

_FIXTURE = "fixture://"
_ARTIFACT = "artifact://sha256/"


class LocalArtifactStore:
    def __init__(self, fixture_root: Path, store_root: Path | None = None) -> None:
        self._fixture_root = fixture_root.resolve()
        self._store_root = store_root.resolve() if store_root else None

    def read(self, immutable_ref: str) -> bytes:
        if immutable_ref.startswith(_FIXTURE):
            path = (self._fixture_root / immutable_ref[len(_FIXTURE) :]).resolve()
            if not path.is_relative_to(self._fixture_root):
                raise ValueError("fixture reference escapes the fixture root")
            return path.read_bytes()
        if immutable_ref.startswith(_ARTIFACT) and self._store_root is not None:
            return (self._store_root / immutable_ref[len(_ARTIFACT) :]).read_bytes()
        raise ValueError(f"unsupported immutable_ref scheme: {immutable_ref.split(':', 1)[0]}")

    def put(self, data: bytes) -> str:
        if self._store_root is None:
            raise ValueError("artifact store is read-only (no store_root configured)")
        digest = sha256_hex(data)
        path = self._store_root / digest
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return f"{_ARTIFACT}{digest}"


class InMemoryArtifactStore:
    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}

    def read(self, immutable_ref: str) -> bytes:
        return self._blobs[immutable_ref]

    def put(self, data: bytes) -> str:
        ref = f"{_ARTIFACT}{sha256_hex(data)}"
        self._blobs.setdefault(ref, data)
        return ref
