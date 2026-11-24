"""Phase 7 isolation check of the main database `scholarlens` (Cloud Run Job scholarlens-db-check,
execution-time args, read-only transaction). For every table in public and rag: row count and the
latest value of each timestamp column, plus the RAG index ids. Prints counts and timestamps only."""
import json
import os

import psycopg

CUTOFF = "2026-11-24T07:40:00+00:00"  # after the Phase 6B acceptance; Phase 7 started later

with psycopg.connect(os.environ["SARAG_RAG_DATABASE_URL"], connect_timeout=10) as conn:
    conn.execute("SET TRANSACTION READ ONLY")
    db = conn.execute("SELECT current_database()").fetchone()[0]
    cols = conn.execute(
        "SELECT table_schema, table_name, column_name FROM information_schema.columns"
        " WHERE table_schema IN ('public','rag') AND data_type LIKE 'timestamp%' ORDER BY 1,2,3"
    ).fetchall()
    tables = conn.execute(
        "SELECT table_schema, table_name FROM information_schema.tables"
        " WHERE table_schema IN ('public','rag') AND table_type='BASE TABLE' ORDER BY 1,2"
    ).fetchall()
    out, after = {}, []
    for s, t in tables:
        n = conn.execute(f'SELECT count(*) FROM "{s}"."{t}"').fetchone()[0]
        latest = {}
        for cs, ct, c in cols:
            if (cs, ct) == (s, t):
                v = conn.execute(f'SELECT max("{c}") FROM "{s}"."{t}"').fetchone()[0]
                latest[c] = v.isoformat() if v else None
                if v and v.isoformat() > CUTOFF:
                    n_after = conn.execute(f'SELECT count(*) FROM "{s}"."{t}" WHERE "{c}" > %s', (CUTOFF,)).fetchone()[0]
                    after.append({"table": f"{s}.{t}", "column": c, "rows_after_cutoff": n_after})
        out[f"{s}.{t}"] = {"rows": n, "latest": latest}
    indexes = []
    for s, t in tables:
        if s == "rag":
            has = conn.execute(
                "SELECT 1 FROM information_schema.columns WHERE table_schema='rag' AND table_name=%s AND column_name='index_id'", (t,)
            ).fetchone()
            if has:
                indexes += [f"{t}:{r[0]}:{r[1]}" for r in conn.execute(f'SELECT index_id, count(*) FROM rag."{t}" GROUP BY 1 ORDER BY 1')]
print(json.dumps({"severity": "INFO", "message": "phase7 isolation check", "database": db, "cutoff": CUTOFF,
                  "written_after_cutoff": after, "rag_index_ids": indexes, "tables": out}, default=str))
