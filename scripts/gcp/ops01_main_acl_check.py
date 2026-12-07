"""OPS-01 / B1: what the synthetic SQL roles may do in the MAIN database, from the catalog only
(has_*_privilege, ownership, memberships); reads no application row. Run through the job
scholarlens-db-check (read-only transaction)."""

import json
import os

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

BASE = conninfo_to_dict(os.environ["SARAG_RAG_DATABASE_URL"])
ROLES = ("sl_synth_app", "sl_synth_rag", "sl_synth_reader", "sl_synth_replay", "sl_synth_approver")
out = {}
with psycopg.connect(make_conninfo(**dict(BASE, dbname="scholarlens")), autocommit=True) as c:
    c.execute("SET default_transaction_read_only = on")

    def one(sql, *a):
        return c.execute(sql, a).fetchone()[0]

    for r in ROLES:
        if not one("SELECT count(*) FROM pg_roles WHERE rolname = %s", r):
            out[r] = "absent"
            continue
        out[r] = {
            "database": {
                p: one("SELECT has_database_privilege(%s, current_database(), %s)", r, p)
                for p in ("CONNECT", "TEMP", "CREATE")
            },
            "schemas": {
                s: {
                    p: one("SELECT has_schema_privilege(%s, %s, %s)", r, s, p)
                    for p in ("USAGE", "CREATE")
                }
                for s in ("public", "rag", "replay")
                if one("SELECT to_regnamespace(%s) IS NOT NULL", s)
            },
            "tables_with_any_dml": one(
                "SELECT count(*) FROM pg_class t JOIN pg_namespace n ON n.oid = t.relnamespace"
                " WHERE t.relkind IN ('r','p','v','m') AND n.nspname IN ('public','rag','replay')"
                " AND (has_table_privilege(%s, t.oid, 'SELECT')"
                " OR has_table_privilege(%s, t.oid, 'INSERT')"
                " OR has_table_privilege(%s, t.oid, 'UPDATE')"
                " OR has_table_privilege(%s, t.oid, 'DELETE')"
                " OR has_table_privilege(%s, t.oid, 'TRUNCATE'))",
                r,
                r,
                r,
                r,
                r,
            ),
            "owned_objects": one(
                "SELECT count(*) FROM pg_class t JOIN pg_roles o ON o.oid = t.relowner"
                " WHERE o.rolname = %s",
                r,
            ),
            "executable_security_definer_functions": one(
                "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
                " WHERE p.prosecdef AND n.nspname IN ('public','rag','replay')"
                " AND has_function_privilege(%s, p.oid, 'EXECUTE')",
                r,
            ),
            "member_of": [
                m[0]
                for m in c.execute(
                    "SELECT g.rolname FROM pg_auth_members am JOIN pg_roles g ON g.oid = am.roleid"
                    " JOIN pg_roles u ON u.oid = am.member WHERE u.rolname = %s",
                    (r,),
                ).fetchall()
            ],
        }
    out["main_rag_migrations"] = [
        x[0]
        for x in c.execute("SELECT name FROM public.rag_schema_migrations ORDER BY 1").fetchall()
    ]
print(json.dumps({"severity": "INFO", "message": "ops01 main acl", "roles": out}))
