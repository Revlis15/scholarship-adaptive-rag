"""Read-only check of the RAG schema after the cloud ELT smoke, plus one hybrid retrieval over the
synthetic index (BM25 in memory + pgvector on Cloud SQL). Prints counts, IDs and scores only."""

import json
import os
import time

import psycopg

from sarag.jobs.cli import load_pipeline
from sarag.pipeline.embedding import make_embedder
from sarag.pipeline.retrieval import Retriever
from sarag.storage.postgres import PgIndexSearch

with psycopg.connect(os.environ["SARAG_RAG_DATABASE_URL"], autocommit=True) as c:
    one = lambda s, *p: c.execute(s, p).fetchone()[0]  # noqa: E731
    out = {
        "runs": c.execute("SELECT status, count(*) FROM rag.ingestion_runs GROUP BY 1 ORDER BY 1").fetchall(),
        "documents": c.execute("SELECT admission, count(*) FROM rag.documents GROUP BY 1 ORDER BY 1").fetchall(),
        "chunks": one("SELECT count(*) FROM rag.chunks"),
        "embeddings": one("SELECT count(*) FROM rag.chunk_embeddings"),
        "index_members": c.execute(
            "SELECT m.index_id, count(*) FROM rag.index_members m GROUP BY 1").fetchall(),
        "non_admitted_in_index": one(
            "SELECT count(*) FROM rag.index_members m JOIN rag.chunk_sets s USING (chunk_set_id)"
            " JOIN rag.documents d USING (document_id) WHERE d.admission <> 'ADMITTED'"),
        "hnsw_indexes": [r[0] for r in c.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'rag' AND indexname LIKE 'chunk_embeddings_hnsw_%'")],
        "steps_failed": c.execute(
            "SELECT document_id, step, count(*) FROM rag.document_steps WHERE status = 'FAILED' GROUP BY 1, 2").fetchall(),
        "max_connections": one("SHOW max_connections"),
        "connections_now": one("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"),
    }
    cfg = load_pipeline("smoke-hashing")
    search = PgIndexSearch(c, "dev-synthetic-smoke")
    started = time.perf_counter()
    result = Retriever(cfg, lexical=search, dense=search, embedder=make_embedder(cfg.embedding, {})).retrieve(
        "eligibility table synthetic programme")
    out["retrieval"] = {
        "ms": round((time.perf_counter() - started) * 1000, 1),
        "hits": [{"chunk": h.chunk_id[:12], "score": round(h.score, 5), "legs": h.legs} for h in result.hits],
    }
    print(json.dumps({"severity": "INFO", "message": "rag check", **out}, default=str))
