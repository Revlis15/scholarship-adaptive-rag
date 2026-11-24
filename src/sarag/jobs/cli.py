"""``sarag-job``: Cloud Run Job entry point (same image as the API).

    sarag-job migrate [--dry-run]
    sarag-job bootstrap-roles
    sarag-job elt --manifest raw/manifests/<name>.json --pipeline <profile or path> --index-id <id>

Configuration (environment, injected from Secret Manager / job settings):
    SARAG_RAG_DATABASE_URL   PostgreSQL URL of the RAG database (never logged)
    APP_PW, RAG_PW           runtime role passwords (only for bootstrap-roles)
    SARAG_APP_ROLE, SARAG_RAG_ROLE   role names (default sl_app, sl_rag)
    SARAG_READER_ROLE, READER_PW     optional read-only role on schema rag (the API)
    SARAG_RESTRICT_CONNECT=1         revoke the PUBLIC connect right on this database
    SARAG_ARTIFACT_STORE     gs://<bucket> or a local directory: parsed/, curated/ (written once)
    SARAG_RAW_STORE          optional gs://<bucket> or directory holding raw/ (read only);
                             defaults to SARAG_ARTIFACT_STORE
    GEMINI_API_KEY           only when the pipeline's embedding provider is "gemini"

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
    e = sub.add_parser("elt", help="RAW -> parsed -> QA -> chunks -> embeddings -> index")
    e.add_argument("--manifest", required=True, help="object key under raw/manifests/")
    e.add_argument("--pipeline", required=True, help="profile name or JSON file")
    e.add_argument("--index-id", required=True)
    e.add_argument("--allow-partial", action="store_true", help="exit 0 even if documents failed")
    args = parser.parse_args(argv)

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
                restrict_connect=os.environ.get("SARAG_RESTRICT_CONNECT") == "1",
            )
        except RoleBootstrapError as error:
            print(json.dumps({"severity": "ERROR", "message": str(error)}))
            return 2
        print(json.dumps({"severity": "INFO", "message": "database runtime roles configured"}))
        return 0

    from sarag.adapters.blobstore import open_store
    from sarag.jobs.elt import run_elt
    from sarag.pipeline.embedding import make_embedder

    location = os.environ.get("SARAG_ARTIFACT_STORE", "")
    if not location:
        print(json.dumps({"severity": "ERROR", "message": "SARAG_ARTIFACT_STORE is not set"}))
        return 2
    if not args.manifest.startswith("raw/manifests/"):
        print(
            json.dumps(
                {"severity": "ERROR", "message": "the manifest must be under raw/manifests/"}
            )
        )
        return 2
    config = load_pipeline(args.pipeline)
    embedder = make_embedder(config.embedding, os.environ)
    with connect(_db_url()) as conn:
        result = run_elt(
            store=open_store(location),
            raw_store=open_store(os.environ.get("SARAG_RAW_STORE") or location),
            repo=RagRepository(conn),
            manifest_key=args.manifest,
            config=config,
            embedder=embedder,
            index_id=args.index_id,
        )
    return 0 if result.status == "SUCCEEDED" or args.allow_partial else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
