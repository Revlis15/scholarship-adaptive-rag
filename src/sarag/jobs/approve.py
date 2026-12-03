"""F1-A (Phase 9C round 3): the seal approval authority.

The ELT role builds an index but cannot seal it on its own: ``rag.seal_index`` (migration 0005)
requires a row of ``rag.seal_approvals`` for exactly that index and binding, open at the seal, that
covers every member document. Only the approval authority's database role can write that table
(``bootstrap_runtime_roles(approver_role=...)``); the ELT credential cannot create, change or move
a row. ``approve_seal`` is that authority: run by the operator with its own credential
(``sarag-job approve-seal``, ``SARAG_APPROVER_DATABASE_URL``), never by the ELT job.

Before it records anything it verifies, independently of the job:

* the Ed25519 signature with a key of ITS trusted key list, the validity window and the minimum
  epoch (``verify_allowlist``);
* the manifest bytes digest, the corpus label, the pipeline configuration and the target index
  (``VerifiedAllowlist.check_run``);
* the revocations in force (allowlist ID, epoch floor);
* the index binding digest, computed exactly like the job (``binding_digest``).

The row records the binding digest, allowlist ID, epoch, signed digest, key, the validity window
and the approved documents (ID, bytes digest, edition). The database checks the window again at
the seal, after its locks, so an approval that expired since it was recorded does not seal.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sarag.contracts.ids import sha256_hex
from sarag.jobs.admission import AdmissionDenied, verify_allowlist
from sarag.pipeline.config import PipelineConfig
from sarag.storage.postgres import binding_digest


@dataclass(frozen=True)
class SealApproval:
    index_id: str
    binding_sha256: str
    allowlist_id: str
    approval_epoch: int
    allowlist_sha256: str
    documents: int
    recorded: bool  # False: the same approval was already recorded (idempotent)


def approve_seal(
    conn: Any,
    *,
    allowlist_bytes: bytes,
    keys: Mapping[str, Any],
    manifest_bytes: bytes,
    manifest_key: str,
    config: PipelineConfig,
    index_id: str,
    min_epoch: int = 1,
    now: datetime | None = None,
) -> SealApproval:
    """Verifies the owner's approval for one index and records it. ``AdmissionDenied`` (stable
    code) when anything does not verify; nothing is written then."""
    from pydantic import ValidationError

    from sarag.jobs.elt import SourceManifest

    try:
        manifest = SourceManifest.model_validate_json(manifest_bytes)
    except (ValidationError, ValueError):
        raise AdmissionDenied("DENY_MANIFEST_FIELDS") from None
    allowlist = verify_allowlist(
        allowlist_bytes, keys, corpus_label=manifest.corpus_label, min_epoch=min_epoch, now=now
    )
    allowlist.check_run(
        manifest_key=manifest_key,
        manifest_sha256=sha256_hex(manifest_bytes),
        corpus_label=manifest.corpus_label,
        pipeline_config_hash=config.config_hash,
        index_id=index_id,
    )
    p = allowlist.payload
    try:
        rows = conn.execute("SELECT kind, value FROM rag.approval_revocations").fetchall()
    except Exception:
        raise AdmissionDenied("DENY_POLICY_UNAVAILABLE") from None
    floor = max((int(v) for k, v in rows if k == "EPOCH_FLOOR"), default=0)
    if p.approval_epoch < floor or any(k == "ALLOWLIST" and v == p.allowlist_id for k, v in rows):
        raise AdmissionDenied("DENY_REVOKED")
    digest = binding_digest(
        allowlist.binding_record(), config.chunking.config_hash, config.embedding.model_key
    )
    documents = [
        {"document_id": e.document_id, "sha256": e.sha256, "edition": e.edition}
        for e in sorted(p.entries, key=lambda e: e.document_id)
        if e.admission == "ADMITTED" and e.privacy == "APPROVED"
    ]
    row = conn.execute(
        "INSERT INTO rag.seal_approvals (index_id, binding_sha256, allowlist_id, approval_epoch,"
        " allowlist_sha256, key_id, not_before, not_after, documents)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (index_id, allowlist_sha256) DO NOTHING RETURNING approval_id",
        (
            index_id,
            digest,
            p.allowlist_id,
            p.approval_epoch,
            allowlist.digest,
            allowlist.key_id,
            p.issued_at,
            p.expires_at,
            json.dumps(documents),
        ),
    ).fetchone()
    return SealApproval(
        index_id=index_id,
        binding_sha256=digest,
        allowlist_id=p.allowlist_id,
        approval_epoch=p.approval_epoch,
        allowlist_sha256=allowlist.digest,
        documents=len(documents),
        recorded=row is not None,
    )


def summary(approval: SealApproval) -> dict[str, Any]:
    """What the CLI prints: identifiers only (no document list, no key material)."""
    return {
        "severity": "INFO",
        "message": "seal approval recorded" if approval.recorded else "seal approval present",
        "index_id": approval.index_id,
        "binding_sha256": approval.binding_sha256,
        "allowlist_id": approval.allowlist_id,
        "approval_epoch": approval.approval_epoch,
        "documents": approval.documents,
    }
