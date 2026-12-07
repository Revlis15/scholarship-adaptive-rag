"""OPS-01 / B1: which artifact-bucket objects each database references (read-only; run through
the job scholarlens-db-check). Prints object URIs and identifiers only, never content. Used to
scope the synthetic ELT identity's bucket conditions to the synthetic paths, since parsed/ and
curated/ are shared with the main database's ELT."""

import json
import os

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

BASE = conninfo_to_dict(os.environ["SARAG_RAG_DATABASE_URL"])
out = {}
for db in ("scholarlens", "scholarlens_synth"):
    with psycopg.connect(make_conninfo(**dict(BASE, dbname=db)), autocommit=True) as c:
        c.execute("SET default_transaction_read_only = on")
        q = lambda sql: [r[0] for r in c.execute(sql).fetchall()]  # noqa: E731
        out[db] = {
            "raw_uri": q("SELECT DISTINCT raw_uri FROM rag.documents ORDER BY 1"),
            "manifest_uri": q("SELECT DISTINCT manifest_uri FROM rag.ingestion_runs ORDER BY 1"),
            "parsed_uri": q("SELECT DISTINCT parsed_uri FROM rag.parsed_documents ORDER BY 1"),
            "curated_uri": q("SELECT DISTINCT curated_uri FROM rag.chunk_sets ORDER BY 1"),
            "source_sha256": q("SELECT DISTINCT source_sha256 FROM rag.documents ORDER BY 1"),
        }
print(json.dumps({"severity": "INFO", "message": "ops01 storage paths", **out}))
