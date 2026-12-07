"""OPS-01 database check for GCP dev (run through the job scholarlens-db-check, migrator identity;
see Invoke-SynthDbCheck in scholarlens-synthetic.ps1). Read only unless MODE == "mark-stale".

Prints one JSON line per database: migration ledgers with checksums, indexes (state, digests),
runs, approvals, roles, connections. For the synthetic database and INDEX_ID it also verifies the
OPS-01 identity: SEALED with content digest, synthetic binding, one approval recorded by the
approver role, every member added by one SUCCEEDED run of that index, manifest_uri =
<STORE>/<signed manifest key>, every raw_uri under <STORE>/. No document text, no credentials.

MODE "mark-stale" (only after the operator confirmed that no ELT execution is active) marks the
synthetic database's RUNNING runs FAILED through the lifecycle trigger; it never reopens a run or
changes its identity. The wrapper prepends MODE, INDEX_ID and STORE to this code.
"""

import json
import os

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

MODE = globals().get("MODE", "check")
INDEX_ID = globals().get("INDEX_ID", "")
STORE = globals().get("STORE", "")
BASE = conninfo_to_dict(os.environ["SARAG_RAG_DATABASE_URL"])


def conn(db, read_only=True):
    opts = "-c default_transaction_read_only=on" if read_only else ""
    return psycopg.connect(make_conninfo(**dict(BASE, dbname=db, options=opts)), autocommit=True)


def emit(**rec):
    print(json.dumps({"severity": "INFO", "message": "ops01 db check", **rec}, default=str))


def inspect(db):
    with conn(db) as c:

        def q(s, *p):
            return c.execute(s, p).fetchall()

        def reg(name):
            return q("SELECT to_regclass(%s) IS NOT NULL", name)[0][0]

        out = {"db": db, "read_only": q("SHOW transaction_read_only")[0][0]}
        for led in ("web_schema_migrations", "rag_schema_migrations"):
            out[led] = (
                q(f"SELECT name, sha256 FROM public.{led} ORDER BY 1")
                if reg("public." + led)
                else None
            )
        cols = {
            r[0]
            for r in q(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema='rag' AND table_name='indexes'"
            )
        }
        sel = ["index_id", "corpus_label"] + [
            k for k in ("state", "binding_sha256", "member_digest", "sealed_at") if k in cols
        ]
        if "content_digest" in cols:
            sel.append("content_digest IS NOT NULL AS has_content_digest")
        out["indexes"] = [
            dict(zip([s.split(" AS ")[-1] for s in sel], r, strict=True))
            for r in q(f"SELECT {', '.join(sel)} FROM rag.indexes ORDER BY created_at")
        ]
        out["members"] = dict(q("SELECT index_id, count(*) FROM rag.index_members GROUP BY 1"))
        out["runs"] = q(
            "SELECT index_id, status, count(*) FROM rag.ingestion_runs GROUP BY 1, 2 ORDER BY 1, 2"
        )
        out["runs_running"] = q(
            "SELECT run_id, index_id, started_at FROM rag.ingestion_runs WHERE status='RUNNING'"
        )
        if reg("rag.seal_approvals"):
            out["seal_approvals"] = q(
                "SELECT index_id, recorded_by, allowlist_id, approval_epoch, not_before, not_after"
                " FROM rag.seal_approvals ORDER BY approval_id"
            )
        if reg("public.chat_reservations"):
            out["reservations_open"] = q(
                "SELECT count(*) FROM public.chat_reservations WHERE status='RESERVED'"
            )[0][0]
        out["db_size_bytes"] = q("SELECT pg_database_size(current_database())")[0][0]
        if db == "scholarlens_synth" and INDEX_ID and "content_digest" in cols:
            out["identity"] = identity(q)
        return out


def identity(q):
    idx = q(
        "SELECT state, binding->>'corpus_class', binding->>'manifest_key',"
        " content_digest IS NOT NULL FROM rag.indexes WHERE index_id=%s",
        INDEX_ID,
    )
    if not idx:
        return {"ok": False, "reason": "index missing"}
    state, cls, manifest_key, has_cd = idx[0]
    appr = q("SELECT recorded_by FROM rag.seal_approvals WHERE index_id=%s", INDEX_ID)
    added = q(
        "SELECT DISTINCT m.added_run, r.status, r.index_id FROM rag.index_members m"
        " LEFT JOIN rag.ingestion_runs r ON r.run_id = m.added_run WHERE m.index_id=%s",
        INDEX_ID,
    )
    runs = q("SELECT DISTINCT manifest_uri FROM rag.ingestion_runs WHERE index_id=%s", INDEX_ID)
    outside = q(
        """SELECT count(*) FROM rag.index_members m JOIN rag.chunk_sets cs USING (chunk_set_id)
                   JOIN rag.documents d ON d.document_id = cs.document_id
                   WHERE m.index_id=%s AND left(d.raw_uri, length(%s) + 1) <> %s || '/'""",
        INDEX_ID,
        STORE,
        STORE,
    )[0][0]
    n = q("SELECT count(*) FROM rag.index_members WHERE index_id=%s", INDEX_ID)[0][0]
    res = {
        "state": state,
        "corpus_class": cls,
        "has_content_digest": has_cd,
        "members": n,
        "approvals_recorded_by": [r[0] for r in appr],
        "added_runs": [{"status": r[1], "same_index": r[2] == INDEX_ID} for r in added],
        "manifest_uris_ok": [r[0] == f"{STORE}/{manifest_key}" for r in runs],
        "raw_uri_outside_store": outside,
    }
    res["ok"] = (
        state == "SEALED"
        and cls == "synthetic"
        and has_cd
        and n > 0
        and len(appr) >= 1
        and all(r.endswith("_approver") for r in res["approvals_recorded_by"])
        and len(added) == 1
        and added[0][1] == "SUCCEEDED"
        and added[0][2] == INDEX_ID
        and res["manifest_uris_ok"]
        and all(res["manifest_uris_ok"])
        and outside == 0
    )
    return res


if MODE == "mark-stale":
    with conn("scholarlens_synth", read_only=False) as c:
        rows = c.execute(
            "UPDATE rag.ingestion_runs SET status='FAILED', finished_at=clock_timestamp()"
            " WHERE status='RUNNING' RETURNING run_id, index_id"
        ).fetchall()
    emit(mode=MODE, marked_failed=rows)

with conn("postgres") as c:
    emit(
        instance={
            "server_version": c.execute("SHOW server_version").fetchone()[0],
            "max_connections": c.execute("SHOW max_connections").fetchone()[0],
            "activity": c.execute(
                "SELECT datname, usename, count(*) FROM pg_stat_activity"
                " WHERE datname IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2"
            ).fetchall(),
            "roles": c.execute(
                "SELECT rolname FROM pg_roles WHERE rolname LIKE 'sl\\_%' ORDER BY 1"
            ).fetchall(),
            "memberships": c.execute(
                "SELECT r.rolname, m.rolname FROM pg_auth_members am"
                " JOIN pg_roles r ON r.oid=am.roleid JOIN pg_roles m ON m.oid=am.member"
                " WHERE m.rolname LIKE 'sl\\_%' ORDER BY 1, 2"
            ).fetchall(),
        }
    )
for name in ("scholarlens", "scholarlens_synth"):
    try:
        emit(**inspect(name))
    except Exception as error:  # report and continue; never print a DSN
        emit(db=name, error=type(error).__name__, detail=str(error)[:300])
