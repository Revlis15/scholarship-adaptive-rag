// Applies web/netlify/database/migrations/*.sql to a PostgreSQL database outside Netlify (Cloud SQL).
// Netlify applies these files itself on deploy; on Cloud Run nothing does, so a one-off Cloud Run
// Job runs this script with the migration identity before the web service takes traffic. The web
// service never runs DDL at start-up.
//
//   SARAG_DATABASE_URL=... node scripts/migrate.mjs [--dry-run]
//
// Rules: files apply in name order, each once, inside its own transaction, under an advisory lock
// (two concurrent runs cannot interleave). The SHA-256 of every applied file is recorded in
// public.web_schema_migrations; a file that changed after it was applied stops the run (never edit
// an applied migration: add a new one). The connection string is never printed.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import pg from "pg";

export const MIGRATIONS = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "netlify", "database", "migrations");
const LOCK_KEY = 0x5a61_6732;

/**
 * @param {string} url
 * @param {{ dir?: string, dryRun?: boolean }} [options]
 * @returns {Promise<{ applied: string[], pending: string[] }>}
 */
export async function migrate(url, { dir = MIGRATIONS, dryRun = false } = {}) {
  const files = fs.readdirSync(dir).filter((f) => f.endsWith(".sql")).sort();
  const client = new pg.Client({ connectionString: url, connectionTimeoutMillis: 10_000 });
  await client.connect();
  try {
    await client.query("SELECT pg_advisory_lock($1)", [LOCK_KEY]);
    await client.query(
      "CREATE TABLE IF NOT EXISTS public.web_schema_migrations (name text PRIMARY KEY, sha256 text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())",
    );
    const { rows } = await client.query("SELECT name, sha256 FROM public.web_schema_migrations");
    const done = new Map(rows.map((r) => [r.name, r.sha256]));
    const pending = [];
    const applied = [];
    for (const name of files) {
      const sql = fs.readFileSync(path.join(dir, name));
      const sha = crypto.createHash("sha256").update(sql).digest("hex");
      if (done.has(name)) {
        if (done.get(name) !== sha) throw new Error(`${name} changed after it was applied`);
        continue;
      }
      pending.push(name);
      if (dryRun) continue;
      await client.query("BEGIN");
      try {
        await client.query(sql.toString("utf8"));
        await client.query("INSERT INTO public.web_schema_migrations (name, sha256) VALUES ($1, $2)", [name, sha]);
        await client.query("COMMIT");
      } catch (error) {
        await client.query("ROLLBACK");
        throw new Error(`${name} failed: ${error instanceof Error ? error.message : "error"}`);
      }
      applied.push(name);
    }
    return { applied, pending };
  } finally {
    await client.query("SELECT pg_advisory_unlock($1)", [LOCK_KEY]).catch(() => {});
    await client.end();
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const url = process.env.SARAG_DATABASE_URL;
  if (!url) {
    console.error(JSON.stringify({ severity: "ERROR", message: "SARAG_DATABASE_URL is not set" }));
    process.exit(2);
  }
  const dryRun = process.argv.includes("--dry-run");
  migrate(url, { dryRun }).then(
    (result) => console.log(JSON.stringify({ severity: "INFO", message: "web migrations", dryRun, ...result })),
    (error) => {
      console.error(JSON.stringify({ severity: "ERROR", message: error instanceof Error ? error.message : "migration failed" }));
      process.exit(1);
    },
  );
}
