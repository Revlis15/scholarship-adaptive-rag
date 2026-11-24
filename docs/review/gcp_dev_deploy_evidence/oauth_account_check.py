"""Read-only OAuth account check (Cloud Run Job scholarlens-db-check, execution-time args).
Prints counts and timestamps only: no email, name, Google subject or avatar."""
import json
import os

import psycopg

with psycopg.connect(os.environ["SARAG_RAG_DATABASE_URL"], connect_timeout=10) as conn:
    conn.execute("SET TRANSACTION READ ONLY")
    one = lambda q: conn.execute(q).fetchone()[0]
    out = {
        "users": one("SELECT count(*) FROM public.users"),
        "distinct_google_sub": one("SELECT count(DISTINCT google_sub) FROM public.users"),
        "distinct_email": one("SELECT count(DISTINCT email) FROM public.users"),
        "emails_with_more_than_one_row": one("SELECT count(*) FROM (SELECT email FROM public.users GROUP BY email HAVING count(*) > 1) d"),
        "email_not_lowercase": one("SELECT count(*) FROM public.users WHERE email <> lower(email)"),
        "avatar_not_google_https": one("SELECT count(*) FROM public.users WHERE avatar_url IS NOT NULL AND avatar_url NOT LIKE 'https://lh3.googleusercontent.com/%'"),
        "rows": [
            {"created_at": r[0].isoformat(), "updated_at": r[1].isoformat(), "refreshed_after_create": r[1] > r[0], "saved": r[2], "threads": r[3]}
            for r in conn.execute(
                "SELECT u.created_at, u.updated_at,"
                " (SELECT count(*) FROM public.saved_programmes s WHERE s.user_id = u.id),"
                " (SELECT count(*) FROM public.chat_threads t WHERE t.user_id = u.id)"
                " FROM public.users u ORDER BY u.created_at"
            ).fetchall()
        ],
        "open_reservations": one("SELECT count(*) FROM public.chat_reservations WHERE status IN ('RESERVED','DISPATCHED')"),
        "slots_held": one("SELECT count(*) FROM public.chat_global_slots WHERE reservation_id IS NOT NULL"),
    }
print(json.dumps({"severity": "INFO", "message": "oauth account check", **out}))
