"""Object storage for the ELT job: a local directory (tests, laptops) or Google Cloud Storage.

Layout of one bucket (or directory):

* ``raw/``          source bytes and manifests, written by the corpus team; the job only reads
* ``parsed/``       parser output per (source sha256, parser key)
* ``curated/``      chunk sets (JSONL) per chunk set ID
* ``experiments/``  experiment artifacts (later)

Writes are write-once: an object that already exists is never replaced. Writing different
bytes to an existing key is an error, so a rerun cannot silently change a derived artifact,
and nothing under ``raw/`` can be written by the job at all.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Protocol

READ_ONLY_PREFIXES = ("raw/",)


class BlobConflict(Exception):
    """An existing object holds different bytes."""


class ObjectTooLarge(Exception):
    """The object is larger than the caller's bound; it was not read."""


class BlobStore(Protocol):
    def uri(self, key: str) -> str: ...

    def read(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def write_once(self, key: str, data: bytes, content_type: str) -> bool:
        """True when created, False when identical bytes were already there."""
        ...


def _check_key(key: str) -> None:
    if not key or key.startswith("/") or ".." in key.split("/") or "\\" in key:
        raise ValueError(f"invalid object key: {key!r}")


def _check_writable(key: str) -> None:
    _check_key(key)
    if key.startswith(READ_ONLY_PREFIXES):
        raise PermissionError(f"the job never writes under {key.split('/', 1)[0]}/")


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def uri(self, key: str) -> str:
        return (self._root / key).as_uri()

    def _path(self, key: str) -> Path:
        _check_key(key)
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("key escapes the store root")
        return path

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def read_bounded(self, key: str, limit: int) -> bytes:
        """At most ``limit`` bytes; a larger object is refused before it is read (C3)."""
        path = self._path(key)
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
        if len(data) > limit:
            raise ObjectTooLarge(key)
        return data

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def write_once(self, key: str, data: bytes, content_type: str) -> bool:
        _check_writable(key)
        path = self._path(key)
        if path.exists():
            if hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(data).digest():
                raise BlobConflict(key)
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".partial")
        tmp.write_bytes(data)
        tmp.replace(path)
        return True


class GcsBlobStore:
    """``google-cloud-storage`` (extra ``gcp``); credentials from the runtime service account."""

    def __init__(self, bucket: str, client: Any | None = None) -> None:
        if client is None:
            from google.cloud import storage

            client = storage.Client()
        self._bucket_name = bucket
        self._bucket = client.bucket(bucket)

    def uri(self, key: str) -> str:
        return f"gs://{self._bucket_name}/{key}"

    def read(self, key: str) -> bytes:
        _check_key(key)
        data: bytes = self._bucket.blob(key).download_as_bytes()
        return data

    def read_bounded(self, key: str, limit: int) -> bytes:
        """The object's size is checked from its metadata before the download, and the download
        is pinned to that generation, so a replaced object is not read either (C3)."""
        _check_key(key)
        blob = self._bucket.get_blob(key)
        if blob is None:
            raise FileNotFoundError(key)
        if blob.size is None or blob.size > limit:
            raise ObjectTooLarge(key)
        data: bytes = blob.download_as_bytes(if_generation_match=blob.generation)
        if len(data) > limit:
            raise ObjectTooLarge(key)
        return data

    def exists(self, key: str) -> bool:
        _check_key(key)
        return bool(self._bucket.blob(key).exists())

    def write_once(self, key: str, data: bytes, content_type: str) -> bool:
        _check_writable(key)
        from google.api_core.exceptions import PreconditionFailed

        blob = self._bucket.blob(key)
        try:
            # if_generation_match=0: create only if absent (atomic on the server).
            blob.upload_from_string(data, content_type=content_type, if_generation_match=0)
            return True
        except PreconditionFailed:
            if hashlib.sha256(blob.download_as_bytes()).digest() != hashlib.sha256(data).digest():
                raise BlobConflict(key) from None
            return False


def open_store(location: str) -> BlobStore:
    """``gs://bucket`` or a local directory path."""
    if location.startswith("gs://"):
        bucket = location[5:].strip("/")
        if not bucket or "/" in bucket:
            raise ValueError("use gs://<bucket> (prefixes are fixed: raw/, parsed/, curated/)")
        return GcsBlobStore(bucket)
    return LocalBlobStore(Path(location))
