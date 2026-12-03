"""``sarag-job``: Cloud Run Job entry point (same image as the API).

    sarag-job migrate [--dry-run]
    sarag-job bootstrap-roles
    sarag-job elt --manifest raw/manifests/<name>.json
                  --allowlist raw/manifests/<name>.allowlist.json
                  --pipeline <profile or path> --index-id <id>
    sarag-job approve-seal --manifest raw/manifests/<name>.json
                  --allowlist raw/manifests/<name>.allowlist.json
                  --pipeline <profile or path> --index-id <id>
                  the seal approval authority (operator, its own credential; never the ELT job):
                  verifies the signed allowlist and records the approval rag.seal_index requires
    sarag-job revoke (--epoch-floor N | --allowlist ID) [--reason TEXT]
                  append-only revocation, effective at the next check of every running job and
                  at the next request of the API (C6)
    sarag-job keygen --out <private key file>            (owner, offline; prints the public key)
    sarag-job sign-allowlist --payload <json> --key <private key file> --key-id <id> --out <file>

Configuration (environment, injected from Secret Manager / job settings):
    SARAG_RAG_DATABASE_URL   PostgreSQL URL of the RAG database (never logged)
    APP_PW, RAG_PW           runtime role passwords (only for bootstrap-roles)
    SARAG_APP_ROLE, SARAG_RAG_ROLE   role names (default sl_app, sl_rag)
    SARAG_READER_ROLE, READER_PW     optional read-only role on schema rag (the API)
    SARAG_RESTRICT_CONNECT=1         revoke the PUBLIC connect right on this database
    SARAG_ARTIFACT_STORE     gs://<bucket> or a local directory: parsed/, curated/ (written once)
    SARAG_RAW_STORE          optional gs://<bucket> or directory holding raw/ (read only);
                             defaults to SARAG_ARTIFACT_STORE
    SARAG_ELT_TRUSTED_KEYS   owner public keys that may sign allowlists: key_id=<base64url>,...
                             (no key: every document is denied, SEC9C-04)
    SARAG_ELT_MIN_APPROVAL_EPOCH  allowlists below this epoch are revoked (default 1); the
                             database revocations (sarag-job revoke) can only raise this floor
    GEMINI_API_KEY           only when the pipeline's embedding provider is "gemini", together
                             with SARAG_REMOTE_EMBEDDING_APPROVED=1 and a remote_embedding approval
                             signed in the allowlist (SEC9C-09, C5)
    REPLAY_PW, SARAG_REPLAY_ROLE    optional API replay role (bootstrap-roles, C2)
    APPROVER_PW, SARAG_APPROVER_ROLE  optional seal approval authority role (bootstrap-roles,
                             F1-A); it may only read revocations and append rag.seal_approvals
    SARAG_APPROVER_DATABASE_URL   approve-seal only: the approver role's URL (never given to
                             the ELT job)
    SARAG_APPROVER_TRUSTED_KEYS   approve-seal only: owner public keys the authority trusts
                             (same format as SARAG_ELT_TRUSTED_KEYS); SARAG_APPROVER_MIN_EPOCH

Exit codes: 0 success, 1 some documents failed (rerun to retry them), 2 usage/config error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from sarag.pipeline.config import PipelineConfig

PROFILES = Path(__file__).resolve().parents[1] / "pipeline" / "profiles"


def load_pipeline(name_or_path: str) -> PipelineConfig:
    path = Path(name_or_path)
    if not path.suffix:
        path = PROFILES / f"{name_or_path}.json"
    return PipelineConfig.load(path)


def _db_url() -> str:
    url = os.environ.get("SARAG_RAG_DATABASE_URL", "")
    if not url:
        raise SystemExit("SARAG_RAG_DATABASE_URL is not set")
    return url


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sarag-job")
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("migrate", help="apply the RAG schema migrations")
    m.add_argument("--dry-run", action="store_true")
    sub.add_parser("bootstrap-roles", help="configure dev runtime roles after both migrations")
    r = sub.add_parser("revoke", help="append a revocation of ELT approvals")
    target = r.add_mutually_exclusive_group(required=True)
    target.add_argument("--epoch-floor", type=int)
    target.add_argument("--allowlist")
    r.add_argument("--reason")
    e = sub.add_parser("elt", help="RAW -> parsed -> QA -> chunks -> embeddings -> index")
    e.add_argument("--manifest", required=True, help="object key under raw/manifests/")
    e.add_argument(
        "--allowlist", required=True, help="signed admission allowlist under raw/manifests/"
    )
    e.add_argument("--pipeline", required=True, help="profile name or JSON file")
    e.add_argument("--index-id", required=True)
    e.add_argument("--allow-partial", action="store_true", help="exit 0 even if documents failed")
    a = sub.add_parser("approve-seal", help="approval authority: record a verified seal approval")
    a.add_argument("--manifest", required=True, help="object key under raw/manifests/")
    a.add_argument("--allowlist", required=True, help="signed allowlist under raw/manifests/")
    a.add_argument("--pipeline", required=True, help="profile name or JSON file")
    a.add_argument("--index-id", required=True)
    k = sub.add_parser("keygen", help="owner: new Ed25519 allowlist key (offline)")
    k.add_argument("--out", required=True, help="new file for the private key (must not exist)")
    s = sub.add_parser("sign-allowlist", help="owner: sign an admission allowlist payload")
    s.add_argument("--payload", required=True)
    s.add_argument("--key", required=True, help="private key file written by keygen")
    s.add_argument("--key-id", required=True)
    s.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    if args.command in ("keygen", "sign-allowlist"):
        return _owner_command(args)

    from sarag.storage.postgres import (
        RagRepository,
        RoleBootstrapError,
        bootstrap_runtime_roles,
        connect,
        migrate,
    )

    if args.command == "migrate":
        names = migrate(_db_url(), dry_run=args.dry_run)
        print(
            json.dumps(
                {
                    "severity": "INFO",
                    "message": "migrations",
                    "dry_run": args.dry_run,
                    "names": names,
                }
            )
        )
        return 0

    if args.command == "bootstrap-roles":
        try:
            bootstrap_runtime_roles(
                _db_url(),
                app_password=os.environ.get("APP_PW", ""),
                rag_password=os.environ.get("RAG_PW", ""),
                app_role=os.environ.get("SARAG_APP_ROLE", "sl_app"),
                rag_role=os.environ.get("SARAG_RAG_ROLE", "sl_rag"),
                reader_role=os.environ.get("SARAG_READER_ROLE") or None,
                reader_password=os.environ.get("READER_PW", ""),
                replay_role=os.environ.get("SARAG_REPLAY_ROLE") or None,
                replay_password=os.environ.get("REPLAY_PW", ""),
                approver_role=os.environ.get("SARAG_APPROVER_ROLE") or None,
                approver_password=os.environ.get("APPROVER_PW", ""),
                restrict_connect=os.environ.get("SARAG_RESTRICT_CONNECT") == "1",
            )
        except RoleBootstrapError as error:
            print(json.dumps({"severity": "ERROR", "message": str(error)}))
            return 2
        print(json.dumps({"severity": "INFO", "message": "database runtime roles configured"}))
        return 0

    if args.command == "revoke":
        if args.epoch_floor is not None and not 1 <= args.epoch_floor <= 999_999_999:
            print(json.dumps({"severity": "ERROR", "message": "invalid epoch floor"}))
            return 2
        kind, value = (
            ("EPOCH_FLOOR", str(args.epoch_floor))
            if args.epoch_floor is not None
            else ("ALLOWLIST", args.allowlist)
        )
        with connect(_db_url()) as conn:
            RagRepository(conn).revoke(kind, value, args.reason)
        print(json.dumps({"severity": "INFO", "message": "revocation recorded", "kind": kind}))
        return 0

    if args.command == "approve-seal":
        return _approve_seal(args)

    from sarag.adapters.blobstore import open_store
    from sarag.jobs.elt import run_elt
    from sarag.pipeline.embedding import make_embedder

    location = os.environ.get("SARAG_ARTIFACT_STORE", "")
    if not location:
        print(json.dumps({"severity": "ERROR", "message": "SARAG_ARTIFACT_STORE is not set"}))
        return 2
    if not args.manifest.startswith("raw/manifests/") or not args.allowlist.startswith(
        "raw/manifests/"
    ):
        print(
            json.dumps(
                {
                    "severity": "ERROR",
                    "message": "the manifest and the allowlist must be under raw/manifests/",
                }
            )
        )
        return 2
    from pydantic import ValidationError

    from sarag.jobs.admission import (
        AdmissionDenied,
        ApprovalPolicy,
        trusted_keys,
        verify_allowlist,
    )
    from sarag.jobs.elt import MAX_MANIFEST_BYTES, SourceManifest, read_bounded

    def refused(code: str) -> int:
        print(json.dumps({"severity": "ERROR", "message": "allowlist refused", "code": code}))
        return 2

    config = load_pipeline(args.pipeline)
    raw_store = open_store(os.environ.get("SARAG_RAW_STORE") or location)
    min_epoch = int(os.environ.get("SARAG_ELT_MIN_APPROVAL_EPOCH", "1"))
    try:
        keys = trusted_keys(os.environ.get("SARAG_ELT_TRUSTED_KEYS", ""))
    except ValueError:
        return refused("DENY_TRUST_CONFIG")
    try:
        manifest = SourceManifest.model_validate_json(
            read_bounded(raw_store, args.manifest, MAX_MANIFEST_BYTES)
        )
        allowlist = verify_allowlist(
            read_bounded(raw_store, args.allowlist, MAX_MANIFEST_BYTES),
            keys,
            corpus_label=manifest.corpus_label,
            min_epoch=min_epoch,
        )
    except AdmissionDenied as denied:
        return refused(denied.code)
    except ValidationError:
        return refused("DENY_MANIFEST_FIELDS")
    embedder = make_embedder(config.embedding, os.environ)
    with connect(_db_url()) as conn:
        repo = RagRepository(conn)
        try:
            result = run_elt(
                store=open_store(location),
                raw_store=raw_store,
                repo=repo,
                manifest_key=args.manifest,
                config=config,
                embedder=embedder,
                index_id=args.index_id,
                allowlist=allowlist,
                policy=ApprovalPolicy(allowlist, source=repo, min_epoch=min_epoch),
            )
        except AdmissionDenied as denied:
            return refused(denied.code)
    if result.stopped:
        return 2
    return 0 if result.status == "SUCCEEDED" or args.allow_partial else 1


def _approve_seal(args: argparse.Namespace) -> int:
    """The seal approval authority (F1-A): its own database credential and trusted keys; reads
    the manifest and the allowlist read-only from the raw store. Prints identifiers only."""
    from sarag.adapters.blobstore import open_store
    from sarag.jobs.admission import AdmissionDenied, trusted_keys
    from sarag.jobs.approve import approve_seal, summary
    from sarag.jobs.elt import MAX_MANIFEST_BYTES, read_bounded
    from sarag.storage.postgres import connect

    def refused(code: str) -> int:
        print(json.dumps({"severity": "ERROR", "message": "seal approval refused", "code": code}))
        return 2

    url = os.environ.get("SARAG_APPROVER_DATABASE_URL", "")
    location = os.environ.get("SARAG_RAW_STORE") or os.environ.get("SARAG_ARTIFACT_STORE", "")
    if not url or not location:
        return refused("DENY_TRUST_CONFIG")
    if not args.manifest.startswith("raw/manifests/") or not args.allowlist.startswith(
        "raw/manifests/"
    ):
        return refused("DENY_MANIFEST_FIELDS")
    try:
        keys = trusted_keys(os.environ.get("SARAG_APPROVER_TRUSTED_KEYS", ""))
        min_epoch = int(os.environ.get("SARAG_APPROVER_MIN_EPOCH", "1"))
    except ValueError:
        return refused("DENY_TRUST_CONFIG")
    raw = open_store(location)
    try:
        manifest_bytes = read_bounded(raw, args.manifest, MAX_MANIFEST_BYTES)
        allowlist_bytes = read_bounded(raw, args.allowlist, MAX_MANIFEST_BYTES)
    except Exception:
        return refused("DENY_MANIFEST_FIELDS")
    with connect(url) as conn:
        try:
            approval = approve_seal(
                conn,
                allowlist_bytes=allowlist_bytes,
                keys=keys,
                manifest_bytes=manifest_bytes,
                manifest_key=args.manifest,
                config=load_pipeline(args.pipeline),
                index_id=args.index_id,
                min_epoch=min_epoch,
            )
        except AdmissionDenied as denied:
            return refused(denied.code)
    print(json.dumps(summary(approval)))
    return 0


def _owner_command(args: argparse.Namespace) -> int:
    """Owner tools; they run offline on the owner's machine, never in the job."""
    from sarag.jobs.admission import generate_key, sign_allowlist

    if args.command == "keygen":
        private, public = generate_key()
        out = Path(args.out)
        # Exclusive create: an existing key is never overwritten. The private key is not printed.
        with open(out, "xb") as handle:
            handle.write(private)
        print(json.dumps({"key_file": str(out), "public_key": public}))
        return 0
    payload = json.loads(Path(args.payload).read_text("utf-8"))
    signed = sign_allowlist(payload, Path(args.key).read_bytes(), args.key_id)
    with open(args.out, "xb") as handle:
        handle.write(signed)
    print(json.dumps({"signed": args.out, "key_id": args.key_id}))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
