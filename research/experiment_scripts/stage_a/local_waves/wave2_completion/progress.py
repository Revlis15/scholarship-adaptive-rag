"""Report research ingestion counters through the existing restricted reader."""

import json
import os
from pathlib import Path
import sys

from psycopg.conninfo import conninfo_to_dict, make_conninfo
from sarag.storage.postgres import connect

if __name__=="__main__":
    runtime=Path(os.environ["LOCALAPPDATA"])/"ScholarLens/sl-phase11-e000-599d3a1b3d"
    stored=json.loads((runtime/"extended.private-connections.json").read_bytes())["reader"]
    assert conninfo_to_dict(stored)["host"]=="127.0.0.1"
    with connect(make_conninfo(stored,port=int(sys.argv[1]))) as conn:
        conn.execute("SET default_transaction_read_only=on")
        rows=conn.execute(
            "SELECT r.index_id,r.status,s.step,s.status,count(*),"
            "sum(coalesce(s.detail->>'vectors',s.detail->>'chunks')::int),"
            " sum((s.detail->>'ms')::int) FROM rag.document_steps s JOIN rag.ingestion_runs r USING(run_id)"
            " WHERE r.index_id IN (%s,%s) AND s.step IN ('chunk','embed')"
            " GROUP BY r.index_id,r.status,s.step,s.status ORDER BY 1,2,3,4",
            ("sl26-wave2-e004q-extended-v1","sl26-wave2-e001-extended-v3"),
        ).fetchall()
        for row in rows:
            print(row)
        active=conn.execute(
            "SELECT count(c.chunk_id) FROM rag.ingestion_runs r JOIN rag.document_steps s USING(run_id)"
            " JOIN rag.index_members m ON m.index_id=%s"
            " JOIN rag.chunk_sets cs ON cs.chunk_set_id=m.chunk_set_id AND cs.document_id=s.document_id"
            " JOIN rag.chunks c ON c.chunk_set_id=m.chunk_set_id"
            " WHERE r.index_id=%s AND r.status='RUNNING' AND s.step='chunk'"
            " AND NOT EXISTS (SELECT 1 FROM rag.document_steps z WHERE z.run_id=s.run_id"
            " AND z.document_id=s.document_id AND z.step='embed')",
            ("sl26-e000-fixed-e5s-extended-v1","sl26-wave2-e004q-extended-v1"),
        ).fetchone()[0]
        print("Qwen chunks in currently embedding document:",active)
