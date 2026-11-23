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
      // SEC-02-R2: no statement may hang indefinitely. statement_timeout makes the server cancel and
      // roll back a slow statement (a slow reservation then holds nothing); query_timeout is the
      // client-side backstop. Dispatch safety does not depend on these values (it measures its own
      // round trip); they bound how long a request can wait.
      const statementMs = Number.parseInt(process.env.SARAG_DB_STATEMENT_TIMEOUT_MS ?? "", 10) || 10_000;
      pool = new pg.Pool({
        connectionString: url, max: 3, idleTimeoutMillis: 10_000, connectionTimeoutMillis: 5_000,
        statement_timeout: statementMs, query_timeout: statementMs + 5_000,
      });
      pool.on("error", () => { /* an idle client failed; the next query reconnects */ });
    }
  }
  return pool;
}
