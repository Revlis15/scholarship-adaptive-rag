// A real database for v1.2 tests, with the same migration files a deploy applies.
//   default                    Netlify's local engine (PGlite behind pg-gateway), in memory.
//   SARAG_TEST_PG_ADMIN_URL    a real PostgreSQL server: each startDb() creates a fresh database,
//                              applies the migrations in order, and drops it on stop(). Use it for
//                              concurrency evidence: the local engine runs statements serially.
// No hosted database is involved either way.
import fs from "node:fs";
import path from "node:path";
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";
import { NetlifyDB } from "@netlify/database-dev";
import pg from "pg";

export const MIGRATIONS = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "netlify", "database", "migrations");
export const REAL_PG = Boolean(process.env.SARAG_TEST_PG_ADMIN_URL);

export async function startDb() {
  if (REAL_PG) return startRealPg(process.env.SARAG_TEST_PG_ADMIN_URL);
  const db = new NetlifyDB({ logger: () => {} });
  const url = await db.start();
  await db.applyMigrations(MIGRATIONS);
  const pool = new pg.Pool({ connectionString: url, max: 4 });
  return {
    url, pool, kind: "netlify-local-engine",
    async stop() {
      await pool.end();
      await db.stop();
    },
  };
}

async function startRealPg(adminUrl) {
  const name = "sl_test_" + randomBytes(6).toString("hex");
  const admin = new pg.Client({ connectionString: adminUrl });
  await admin.connect();
  // UTF8 like any hosted PostgreSQL; a Windows-initialised local cluster may default to WIN1252.
  await admin.query(`CREATE DATABASE ${name} ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C' TEMPLATE template0`);
  await admin.end();
  const u = new URL(adminUrl);
  u.pathname = "/" + name;
  const url = u.toString();
  const migrate = new pg.Client({ connectionString: url });
  await migrate.connect();
  for (const f of fs.readdirSync(MIGRATIONS).filter((x) => x.endsWith(".sql")).sort()) {
    await migrate.query(fs.readFileSync(path.join(MIGRATIONS, f), "utf8"));
  }
  await migrate.end();
  const pool = new pg.Pool({ connectionString: url, max: 16 });
  return {
    url, pool, kind: "postgresql",
    async stop() {
      await pool.end();
      const a = new pg.Client({ connectionString: adminUrl });
      await a.connect();
      await a.query(`DROP DATABASE IF EXISTS ${name} WITH (FORCE)`);
      await a.end();
    },
  };
}
