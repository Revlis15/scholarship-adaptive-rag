"""Least-privilege runtime roles for the ScholarLens dev database (run AFTER both migrations).

Runs as a Cloud Run Job with the migration identity (sl_migrator, a cloudsqlsuperuser member that
owns the schema). Passwords come from Secret Manager through the environment; nothing is printed
except role names and grant counts. Idempotent.

  sl_app  web runtime: DML on schema public (tables, sequences, functions); no DDL
  sl_rag  ELT/retrieval: DML on schema rag; owns rag.chunk_embeddings so it can add the
          per-model HNSW index; sl_migrator is a member of sl_rag so later migrations still work
"""

import json
import os

import psycopg
from psycopg import sql

url = os.environ["SARAG_RAG_DATABASE_URL"]  # sl_migrator
passwords = {"sl_app": os.environ["APP_PW"], "sl_rag": os.environ["RAG_PW"]}

with psycopg.connect(url, autocommit=True) as conn:
    done = []
    for role, pw in passwords.items():
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        verb = "ALTER" if exists else "CREATE"
        # Cloud SQL refuses ALTER ROLE ... NOSUPERUSER even when unchanged, so a rerun only resets
        # LOGIN and the password; the attributes are verified below instead.
        attrs = " LOGIN PASSWORD {}" if exists else " LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
        conn.execute(sql.SQL(verb + " ROLE {}" + attrs).format(sql.Identifier(role), sql.Literal(pw)))
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE scholarlens TO {}").format(sql.Identifier(role)))
        done.append(f"{verb.lower()} {role}")

    statements = [
        # web runtime
        "GRANT USAGE ON SCHEMA public TO sl_app",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO sl_app",
        "REVOKE ALL ON public.web_schema_migrations FROM sl_app",
        "GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO sl_app",
        "GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO sl_app",
        "ALTER DEFAULT PRIVILEGES FOR ROLE sl_migrator IN SCHEMA public"
        " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sl_app",
        "ALTER DEFAULT PRIVILEGES FOR ROLE sl_migrator IN SCHEMA public"
        " GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO sl_app",
        # RAG runtime
        "GRANT USAGE ON SCHEMA rag TO sl_rag",
        # CREATE INDEX needs CREATE on the table's schema (found on Cloud SQL: the per-model HNSW
        # index failed with "permission denied for schema rag"); limited to schema rag.
        "GRANT CREATE ON SCHEMA rag TO sl_rag",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA rag TO sl_rag",
        "GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA rag TO sl_rag",
        "ALTER DEFAULT PRIVILEGES FOR ROLE sl_migrator IN SCHEMA rag"
        " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sl_rag",
        "GRANT sl_rag TO sl_migrator",
        "ALTER TABLE rag.chunk_embeddings OWNER TO sl_rag",
        # nobody else creates objects
        "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
    ]
    for stmt in statements:
        conn.execute(stmt)

    check = conn.execute(
        "SELECT r.rolname, r.rolsuper, r.rolcreaterole, r.rolcreatedb,"
        " pg_has_role(r.rolname, 'cloudsqlsuperuser', 'member')"
        " FROM pg_roles r WHERE r.rolname IN ('sl_app', 'sl_rag') ORDER BY 1"
    ).fetchall()
    grants = conn.execute(
        "SELECT grantee, table_schema, count(*) FROM information_schema.role_table_grants"
        " WHERE grantee IN ('sl_app', 'sl_rag') GROUP BY 1, 2 ORDER BY 1, 2"
    ).fetchall()
    print(json.dumps({
        "severity": "INFO", "message": "db roles bootstrapped", "roles": done,
        "attributes": [{"role": c[0], "superuser": c[1], "createrole": c[2], "createdb": c[3],
                        "cloudsqlsuperuser": c[4]} for c in check],
        "table_grants": [{"grantee": g[0], "schema": g[1], "privileges": g[2]} for g in grants],
    }))
