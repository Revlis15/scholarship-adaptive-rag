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
and, since F1-D (migration 0006), what it verified, so the database can compare it with the data
it seals instead of trusting a digest the ELT role stored: the binding record itself (the object
the digest is computed from), the pipeline build (chunking and embedding configuration) and the
approved documents (ID, bytes digest, edition, MIME type, input object key, approved parser,
title, URL and metadata from the bound manifest). The database checks all of it and the window
again at the seal, after its locks.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sarag.contracts.ids import sha256_hex
from sarag.jobs.admission import AdmissionDenied, VerifiedAllowlist, verify_allowlist
from sarag.pipeline.config import PipelineConfig
from sarag.storage.postgres import binding_digest, binding_record

if TYPE_CHECKING:
    from sarag.jobs.elt import SourceManifest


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
    code) when anything does not verify; nothing is written then. ``DENY_APPROVAL_OUTDATED``: the
    same signed approval was recorded before migration 0006 (without what was verified); it no
    longer seals, so the owner re-signs (a new window gives a new record)."""
    from pydantic import ValidationError

    from sarag.jobs.elt import SourceManifest

    try:
        manifest = SourceManifest.model_validate_json(manifest_bytes)
    except (ValidationError, ValueError):
        raise AdmissionDenied("DENY_MANIFEST_FIELDS") from None
    ids = [d.document_id for d in manifest.documents]
    if len(set(ids)) != len(ids):  # one document row per ID: which listing would be served?
        raise AdmissionDenied("DENY_MANIFEST_FIELDS")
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
    chunking_hash, model_key = config.chunking.config_hash, config.embedding.model_key
    binding = binding_record(allowlist.binding_record(), chunking_hash, model_key)
    digest = binding_digest(allowlist.binding_record(), chunking_hash, model_key)
    build = {
        "chunking": config.chunking.model_dump(mode="json"),
        # what rag.embedding_models.config holds, without the batch size (not part of the model)
        "embedding": config.embedding.model_dump(mode="json", exclude={"batch_size"}),
    }
    documents = approved_documents(allowlist, manifest)
    row = conn.execute(
        "INSERT INTO rag.seal_approvals (index_id, binding_sha256, allowlist_id, approval_epoch,"
        " allowlist_sha256, key_id, not_before, not_after, documents, binding, build)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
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
            json.dumps(binding),
            json.dumps(build),
        ),
    ).fetchone()
    if row is None:  # recorded before: only a record with the verified binding seals (0006)
        held = conn.execute(
            "SELECT binding IS NOT NULL FROM rag.seal_approvals"
            " WHERE index_id = %s AND allowlist_sha256 = %s",
            (index_id, allowlist.digest),
        ).fetchone()
        if not (held and held[0]):
            raise AdmissionDenied("DENY_APPROVAL_OUTDATED")
    return SealApproval(
        index_id=index_id,
        binding_sha256=digest,
        allowlist_id=p.allowlist_id,
        approval_epoch=p.approval_epoch,
        allowlist_sha256=allowlist.digest,
        documents=len(documents),
        recorded=row is not None,
    )


def approved_documents(
    allowlist: VerifiedAllowlist, manifest: SourceManifest
) -> list[dict[str, Any]]:
    """Per document the job may admit, what it stores for it (its ``rag.documents`` row and chunk
    set): the signed entry (ID, bytes digest, edition, MIME type, input object key), the parser
    approved for that MIME type, and title, URL and metadata as the manifest whose bytes the
    approval binds lists them. A document the job would exclude (the same ``check`` the job runs)
    is not listed, so nothing of it can be sealed."""
    parsers = allowlist.payload.parsers
    out: list[dict[str, Any]] = []
    for doc in sorted(manifest.documents, key=lambda d: d.document_id):
        try:
            entry = allowlist.check(
                document_id=doc.document_id,
                input_ref=doc.raw_key,
                sha256=doc.sha256,
                mime=doc.mime,
                admission=doc.admission,
                edition=doc.metadata.edition,
                parser=parsers.get(doc.mime),
            )
        except AdmissionDenied:
            continue
        out.append(
            {
                "document_id": entry.document_id,
                "sha256": entry.sha256,
                "edition": entry.edition,
                "mime": entry.mime,
                "input_ref": entry.input_ref,
                "parser_key": parsers[entry.mime],
                "title": doc.title,
                "source_url": doc.url,
                "metadata": doc.metadata.model_dump(mode="json", exclude_none=True),
            }
        )
    return out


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
