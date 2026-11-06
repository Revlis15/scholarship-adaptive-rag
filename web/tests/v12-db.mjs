// A real Postgres-compatible database for v1.2 tests: Netlify's local engine, in memory, with the
// same migration files a deploy applies. No network and no hosted database are involved.
import path from "node:path";
import { fileURLToPath } from "node:url";
import { NetlifyDB } from "@netlify/database-dev";
import pg from "pg";

export const MIGRATIONS = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "netlify", "database", "migrations");

export async function startDb() {
  const db = new NetlifyDB({ logger: () => {} });
  const url = await db.start();
  await db.applyMigrations(MIGRATIONS);
  const pool = new pg.Pool({ connectionString: url, max: 4 });
  return {
    url,
    pool,
    async stop() {
      await pool.end();
      await db.stop();
    },
  };
}
