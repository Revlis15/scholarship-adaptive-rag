"""Read-only database check for the dev instance (run as a Cloud Run Job, migration identity).
Prints versions, limits, migration ledgers, table counts and runtime-role privileges; no data."""

import json
import os

import psycopg

with psycopg.connect(os.environ["SARAG_RAG_DATABASE_URL"], autocommit=True) as c:
    q = lambda s, *p: c.execute(s, p).fetchall()  # noqa: E731
    out = {
        "server_version": q("SHOW server_version")[0][0],
        "vector_extension": q("SELECT extversion FROM pg_extension WHERE extname = 'vector'"),
        "max_connections": q("SHOW max_connections")[0][0],
        "connections_now": q("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")[0][0],
        "web_migrations": [r[0] for r in q("SELECT name FROM public.web_schema_migrations ORDER BY 1")],
        "rag_migrations": [r[0] for r in q("SELECT name FROM public.rag_schema_migrations ORDER BY 1")],
        "tables": {s: n for s, n in q("SELECT table_schema, count(*) FROM information_schema.tables"
                                      " WHERE table_schema IN ('public', 'rag') GROUP BY 1")},
        "global_slots": q("SELECT count(*) FROM public.chat_global_slots")[0][0],
        "sl_app_can_create_in_public": q("SELECT has_schema_privilege('sl_app', 'public', 'CREATE')")[0][0],
        "sl_app_can_use_rag": q("SELECT has_schema_privilege('sl_app', 'rag', 'USAGE')")[0][0],
        "sl_rag_can_use_public_users": q("SELECT has_table_privilege('sl_rag', 'public.users', 'SELECT')")[0][0],
        "chunk_embeddings_owner": q("SELECT tableowner FROM pg_tables WHERE schemaname = 'rag'"
                                    " AND tablename = 'chunk_embeddings'")[0][0],
        "ssl": q("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()"),
    }
    print(json.dumps({"severity": "INFO", "message": "db check", **out}, default=str))
