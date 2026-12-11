"""SA-03 / TB-01: runtime-enforced document integrity with an independent trusted binding.

``rag.content_digest`` (migration 0003) binds chunk text, locators, vectors and the document's source SHA-256, title and
URL, but not ``documents.mime`` or ``documents.metadata`` (edition, programme, tier, cycle, language, Gold citation
identity). The identity trigger forbids changing them while an index holds the document, but a privileged role, a
disabled trigger or a doctored dump would go unnoticed by the seal.

This guard is option B of the design (doc 04): the expected document records are derived from the *signed* manifest
(its SHA-256 is a binding of the owner-signed approval), never from the database being checked. The reader calls
``verify_documents`` when it opens an index, before the first query and before results are published; any difference
denies (fail closed). The digest is versioned (``INTEGRITY_VERSION``) and stored in the checkpoint record, so a restore
can refuse a wrong or missing version.

Field classes (doc 04 §2):
  immutable, bound here      document_id, source_sha256, mime, title, source_url, metadata (all keys)
  mutable runtime policy     admission (must be ADMITTED to be served; checked separately, never sealed)
  provenance only            raw_uri (run-specific staging location), created_at, updated_at
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

INTEGRITY_VERSION = "sl26-document-integrity-v1"
FIELDS = ("document_id", "source_sha256", "mime", "title", "source_url", "metadata")


class IntegrityDenied(Exception):
    def __init__(self, code: str, detail: dict | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail or {}


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def record(document_id, source_sha256, mime, title, source_url, metadata) -> dict:
    """Exact field values. The ELT writer stores ``metadata.model_dump(mode="json", exclude_none=True)`` (elt.py), which is
    also how the expectation is derived, so no normalisation is applied: an explicit JSON null, an added key, a changed
    number type or '' versus NULL all differ. Only key order is canonicalised (JSONB does not preserve it)."""
    if metadata is not None and not isinstance(metadata, dict):
        raise IntegrityDenied("DENY_DOCUMENT_INTEGRITY", {"metadata": "not an object"})
    return {"document_id": document_id, "source_sha256": source_sha256, "mime": mime, "title": title,
            "source_url": source_url, "metadata": metadata}


def digest(records: list[dict]) -> str:
    rows = sorted(records, key=lambda r: r["document_id"])
    return hashlib.sha256(_canon({"version": INTEGRITY_VERSION, "documents": rows})).hexdigest()


def expected_from_manifest(raw_manifest: bytes, signed_manifest_sha256: str) -> dict:
    """Expected records from the manifest bytes bound by the signed approval. Raises if the bytes are not the signed ones."""
    from sarag.jobs.elt import SourceManifest
    if hashlib.sha256(raw_manifest).hexdigest() != signed_manifest_sha256:
        raise IntegrityDenied("DENY_MANIFEST_NOT_SIGNED")
    manifest = SourceManifest.model_validate_json(raw_manifest)
    recs = [record(d.document_id, d.sha256, d.mime, d.title, d.url, d.metadata.model_dump(mode="json", exclude_none=True))
            for d in manifest.documents]
    return {"version": INTEGRITY_VERSION, "digest": digest(recs), "records": {r["document_id"]: r for r in recs}}


_SQL = ("SELECT DISTINCT d.document_id, d.source_sha256, d.mime, d.title, d.source_url, d.metadata, d.admission"
        " FROM rag.index_members m JOIN rag.chunk_sets s ON s.chunk_set_id = m.chunk_set_id"
        " JOIN rag.documents d ON d.document_id = s.document_id WHERE m.index_id = %s")


def observed_from_db(conn, index_id: str) -> tuple[list[dict], dict[str, str]]:
    rows = conn.execute(_SQL, (index_id,)).fetchall()
    recs, admission = [], {}
    for doc_id, sha, mime, title, url, meta, adm in rows:
        if isinstance(meta, (str, bytes)):  # a driver without the JSONB loader: parse, never default
            meta = json.loads(meta)
        recs.append(record(doc_id, sha, mime, title, url, meta))
        admission[doc_id] = adm
    return recs, admission


def verify_documents(conn, index_id: str, expected: dict, *, require_admitted: bool = True) -> dict:
    """Compare the index's documents with the signed expectation. Returns the evidence record (counts only) or raises
    ``IntegrityDenied``: DENY_DOCUMENT_SET (missing or extra documents), DENY_DOCUMENT_INTEGRITY (any field differs),
    DENY_DOCUMENT_ADMISSION (a member document is not ADMITTED when required)."""
    if expected.get("version") != INTEGRITY_VERSION:
        raise IntegrityDenied("DENY_INTEGRITY_VERSION", {"version": expected.get("version")})
    recs, admission = observed_from_db(conn, index_id)
    have = {r["document_id"]: r for r in recs}
    want = expected["records"]
    if set(have) != set(want):
        raise IntegrityDenied("DENY_DOCUMENT_SET", {"missing": len(set(want) - set(have)), "extra": len(set(have) - set(want))})
    diff = {f: sum(have[d][f] != want[d][f] for d in want) for f in FIELDS}
    if any(diff.values()) or digest(recs) != expected["digest"]:
        raise IntegrityDenied("DENY_DOCUMENT_INTEGRITY", {"fields_differing": {k: v for k, v in diff.items() if v}})
    not_admitted = sum(a != "ADMITTED" for a in admission.values())
    if require_admitted and not_admitted:
        raise IntegrityDenied("DENY_DOCUMENT_ADMISSION", {"not_admitted": not_admitted})
    return {"version": INTEGRITY_VERSION, "digest": expected["digest"], "documents": len(have), "status": "VERIFIED",
            "not_admitted": not_admitted}


# D-4C: explicit, narrow compatibility policy. Only the exact Stage A checkpoints listed here may lack
# ``document_integrity``; each is pinned by checkpoint-record SHA-256, object prefix, generation and file SHA-256, approval
# and index. The policy never replaces authorization, revocation, generation/SHA checks or the post-restore document check
# against the signed manifest (``verify_documents`` always runs). Default: no legacy checkpoint is accepted.
LEGACY_POLICY = "sl26-legacy-checkpoint-v1"
LEGACY_CHECKPOINTS = {
    "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3": {
        "experiment": "E004M", "execution": "sl-research-b2-vpzbb",
        "prefix": "db-state/exp/e004m/20261211T034106Z-sl-research-b2-vpzbb/",
        "checkpoint_generation": 1796960805140783,
        "approval_digest": "f3f1c14714ad476b7aff08a2afe58bdcb57ec87d60ddf930c8eaa77386d26288",
        "allowlist_id": "sl26-gcp-wave2-e004m-extended-v1-gcpresearch",
        "index_id": "sl26-gcp-wave2-e004m-extended-v1",
        "files": {"db.dump": ["a754064a8945bdef040e22426aea7e5c25c5c149868a47dd5be941611e3bb110", 1796960804911399],
                  "roles.sql": ["2c10d42a3f00cf35000b6427c029666af2e89c0f6ec7ba4d751be013904cce6a", 1796960805070017],
                  "allowlist.signed.json": ["5bafc14534209b079831ab3c1383e28ff6d9bbf0d3f153e6b39a7f81d2e761a5", 1796960804766684],
                  "manifest.json": ["f777e6a8774d77961f8197260c6af6800510ef2718477f96746908d214ca6556", 1796960804982589]},
    },
}


def legacy_identity(checkpoint_sha256: str, rec: dict, policy: str | None, *, prefix: str | None = None,
                    generations: dict | None = None) -> dict:
    """Admit a checkpoint without integrity evidence only under LEGACY_POLICY and only if it is exactly a pinned one.
    ``prefix``/``generations`` (object name -> generation, incl. checkpoint.json) are checked when the caller knows them
    (pre-download admission); the runtime checks record identity and file digests."""
    if policy != LEGACY_POLICY:
        raise IntegrityDenied("DENY_INTEGRITY_EVIDENCE_MISSING")
    pin = LEGACY_CHECKPOINTS.get(checkpoint_sha256)
    if pin is None:
        raise IntegrityDenied("DENY_LEGACY_NOT_PINNED")
    if (rec.get("experiment"), rec.get("approval_digest"), rec.get("allowlist_id"), rec.get("index", {}).get("index_id")) != (
            pin["experiment"], pin["approval_digest"], pin["allowlist_id"], pin["index_id"]):
        raise IntegrityDenied("DENY_LEGACY_IDENTITY", {"field": "approval/index"})
    if rec.get("files") != {n: v[0] for n, v in pin["files"].items()}:
        raise IntegrityDenied("DENY_LEGACY_IDENTITY", {"field": "files"})
    if prefix is not None and prefix != pin["prefix"]:
        raise IntegrityDenied("DENY_LEGACY_IDENTITY", {"field": "prefix"})
    if generations is not None:
        want = {n: v[1] for n, v in pin["files"].items()} | {"checkpoint.json": pin["checkpoint_generation"]}
        if {n: int(g) for n, g in generations.items()} != want:
            raise IntegrityDenied("DENY_LEGACY_IDENTITY", {"field": "generations"})
    return {"status": "LEGACY_PINNED", "experiment": pin["experiment"], "execution": pin["execution"]}


def check_checkpoint_integrity(rec: dict, expected: dict, *, checkpoint_sha256: str, legacy_policy: str | None = None) -> str:
    """A checkpoint must carry the integrity version and digest it was sealed with. Stage A checkpoints carry none and are
    accepted only through ``legacy_identity`` (exact pinned checkpoints); the caller must still run ``verify_documents``
    on the restored database against the signed manifest before any reader uses it."""
    got = rec.get("document_integrity")
    if got is None:
        legacy_identity(checkpoint_sha256, rec, legacy_policy)
        return "LEGACY_PINNED_RECOMPUTED_FROM_SIGNED_MANIFEST"
    if got.get("version") != INTEGRITY_VERSION:
        raise IntegrityDenied("DENY_INTEGRITY_VERSION", {"version": got.get("version")})
    if got.get("digest") != expected["digest"]:
        raise IntegrityDenied("DENY_DOCUMENT_INTEGRITY", {"checkpoint_digest": "differs"})
    return "VERIFIED"
