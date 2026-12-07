"""OPS-01 / B1: read-only snapshot of scholarlens_synth's RAG state (row counts and identifiers,
never content), taken before and after the ELT negative probe (run through scholarlens-db-check)."""

import json
import os

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

BASE = conninfo_to_dict(os.environ["SARAG_RAG_DATABASE_URL"])
TABLES = (
    "documents",
    "parsed_documents",
    "chunk_sets",
    "chunks",
    "chunk_embeddings",
    "indexes",
    "index_members",
    "ingestion_runs",
    "document_steps",
    "seal_approvals",
    "embedding_models",
)
with psycopg.connect(make_conninfo(**dict(BASE, dbname="scholarlens_synth")), autocommit=True) as c:
    c.execute("SET default_transaction_read_only = on")
    out = {
        "counts": {t: c.execute(f"SELECT count(*) FROM rag.{t}").fetchone()[0] for t in TABLES},
        "indexes": c.execute(
            "SELECT index_id, state, content_digest, member_digest FROM rag.indexes ORDER BY 1"
        ).fetchall(),
        "runs": c.execute(
            "SELECT run_id::text, index_id, status, started_at::text FROM rag.ingestion_runs"
            " ORDER BY started_at"
        ).fetchall(),
        "now": c.execute("SELECT now()::text").fetchone()[0],
    }
print(json.dumps({"severity": "INFO", "message": "ops01 synth state", **out}))
