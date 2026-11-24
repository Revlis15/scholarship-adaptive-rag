// Phase 7: read-only state of scholarlens_synth after the cloud runs (execution-time args of the
// job scholarlens-synth-functional, identity sl-web-run, role sl_synth_app). Counts only.
import pg from "pg";
const db = new pg.Client({ connectionString: process.env.SARAG_DATABASE_URL });
await db.connect();
await db.query("BEGIN READ ONLY");
const q = async (s) => (await db.query(s)).rows;
const out = {
  database: (await q("SELECT current_database() AS d"))[0].d,
  users: (await q("SELECT count(*)::int AS n, count(*) FILTER (WHERE google_sub LIKE 'phase7-synthetic-%')::int AS test FROM users"))[0],
  reservations_by_status_outcome: await q("SELECT status, outcome, count(*)::int AS n, sum(tokens)::int AS reserved, sum(charged_tokens)::int AS charged FROM chat_reservations GROUP BY 1,2 ORDER BY 1,2"),
  open: (await q(`SELECT (SELECT count(*)::int FROM chat_reservations WHERE status IN ('RESERVED','DISPATCHED')) AS reservations,
    (SELECT count(*)::int FROM chat_global_slots WHERE reservation_id IS NOT NULL) AS slots_held,
    (SELECT count(*)::int FROM chat_global_slots) AS slots_total,
    (SELECT count(*)::int FROM chat_leases WHERE expires_at > now()) AS leases`))[0],
  charged_today_utc: (await q("SELECT coalesce(sum(charged_tokens),0)::int AS n FROM chat_reservations WHERE created_at >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'"))[0].n,
};
await db.query("ROLLBACK");
await db.end();
console.log(JSON.stringify({ severity: "INFO", message: "phase7 synth state", ...out }));
