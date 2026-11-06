// The v1.2 account database: Netlify Database (Postgres) in deployments, any Postgres URL elsewhere.
// Server-only. SARAG_DATABASE_URL overrides (tests, a non-Netlify host); otherwise the connection
// string Netlify provisions for this deploy (production, or the deploy preview's own branch).
import pg from "pg";
import { getConnectionString } from "@netlify/database";

let pool: pg.Pool | null = null;
let resolved = false;

function connectionString(): string | null {
  if (process.env.SARAG_DATABASE_URL) return process.env.SARAG_DATABASE_URL;
  try {
    return getConnectionString() || null;
  } catch {
    return null; // not provisioned: account features report STORE_UNAVAILABLE
  }
}

/** A shared pool, or null when no database is configured. */
export function getDb(): pg.Pool | null {
  if (!resolved) {
    resolved = true;
    const url = connectionString();
    if (url) {
      pool = new pg.Pool({ connectionString: url, max: 3, idleTimeoutMillis: 10_000, connectionTimeoutMillis: 5_000 });
      pool.on("error", () => { /* an idle client failed; the next query reconnects */ });
    }
  }
  return pool;
}
