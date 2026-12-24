// GCP readiness: Cloud Run IAM ID tokens for the BFF, the migration runner, Cloud SQL socket URLs,
// the health route and the test-only guards. No metadata server, no Google API, no hosted DB.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import pg from "pg";
import { parse } from "pg-connection-string";
import { _clearIdTokenCache, backendIamHeaders, idTokenFor } from "../lib/server/gcp-id-token.mjs";
import { MIGRATIONS, migrate } from "../scripts/migrate.mjs";
import { REAL_PG, startDb } from "./v12-db.mjs";

const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const jwt = (exp) => `h.${Buffer.from(JSON.stringify({ exp, aud: "x" })).toString("base64url")}.s`;

function fakeMetadata(tokens) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, headers: init.headers });
    const token = tokens.shift();
    return token === undefined ? new Response("no", { status: 500 }) : new Response(token, { status: 200 });
  };
  return { calls, fetchImpl };
}

test("GCP: ID token comes from the metadata server with the audience and the Metadata-Flavor header", async () => {
  _clearIdTokenCache();
  const now = Date.UTC(2026, 10, 23, 12);
  const { calls, fetchImpl } = fakeMetadata([jwt(now / 1000 + 3600)]);
  const token = await idTokenFor("https://sl-api-abc-as.a.run.app", { fetchImpl, now: () => now });
  assert.equal(token, jwt(now / 1000 + 3600));
  assert.equal(calls.length, 1);
  assert.match(calls[0].url, /^http:\/\/metadata\.google\.internal\/computeMetadata\/v1\/instance\/service-accounts\/default\/identity\?audience=https%3A%2F%2Fsl-api-abc-as\.a\.run\.app&format=full$/);
  assert.equal(calls[0].headers["Metadata-Flavor"], "Google");
});

test("GCP: ID tokens are cached until five minutes before expiry, then refreshed", async () => {
  _clearIdTokenCache();
  let now = Date.UTC(2026, 10, 23, 12);
  const first = jwt(now / 1000 + 3600), second = jwt(now / 1000 + 7200);
  const { calls, fetchImpl } = fakeMetadata([first, second]);
  const aud = "https://sl-api.example.run.app";
  assert.equal(await idTokenFor(aud, { fetchImpl, now: () => now }), first);
  now += 50 * 60_000;
  assert.equal(await idTokenFor(aud, { fetchImpl, now: () => now }), first);
  now += 6 * 60_000; // 4 minutes left
  assert.equal(await idTokenFor(aud, { fetchImpl, now: () => now }), second);
  assert.equal(calls.length, 2);
});

test("GCP: a bad audience, a metadata error or an unreadable token fails closed", async () => {
  _clearIdTokenCache();
  await assert.rejects(idTokenFor("http://plain.example"), /https/);
  await assert.rejects(idTokenFor("https://a.run.app", fakeMetadata([])), /500/);
  await assert.rejects(idTokenFor("https://b.run.app", fakeMetadata(["not-a-jwt"])), /unreadable/);
});

test("GCP: no IAM header unless SARAG_API_IAM_AUDIENCE is set; with it, X-Serverless-Authorization only", async () => {
  _clearIdTokenCache();
  assert.deepEqual(await backendIamHeaders({}), {});
  const now = Date.now();
  const headers = await backendIamHeaders({ SARAG_API_IAM_AUDIENCE: "https://c.run.app" }, fakeMetadata([jwt(now / 1000 + 3600)]));
  assert.deepEqual(Object.keys(headers), ["X-Serverless-Authorization"]);
  assert.match(headers["X-Serverless-Authorization"], /^Bearer h\./);
  // the BFF keeps its own assertion in Authorization; the IAM token never replaces it
  // (beta.4 B13: read from the RAG provider, the only backend caller since /api/ask was removed)
  const provider = fs.readFileSync(path.join(WEB, "lib/chat/rag-provider.mjs"), "utf8");
  assert.match(provider, /\.\.\.\(await iamHeaders\(\)\),\s*"Content-Type": "application\/json",\s*Authorization: `Bearer \$\{signAssertion\(principal, key, /);
});

test("GCP: Cloud SQL unix-socket URLs parse into a socket host for pg (no code change needed)", () => {
  const cfg = parse("postgresql://app:pw@/scholarlens?host=/cloudsql/scholarlens-dev:asia-southeast1:sl-dev");
  assert.equal(cfg.host, "/cloudsql/scholarlens-dev:asia-southeast1:sl-dev");
  assert.equal(cfg.database, "scholarlens");
});

test("GCP: the fake-provider and test-clock switches are off on Cloud Run (K_SERVICE)", () => {
  const provider = fs.readFileSync(path.join(WEB, "lib/chat/provider.mjs"), "utf8");
  assert.match(provider, /SARAG_TEST_MODE === "1" && !env\.NETLIFY && !env\.K_SERVICE && env\.GEMINI_TEST_BASE_URL/);
  const ratelimit = fs.readFileSync(path.join(WEB, "lib/server/ratelimit.mjs"), "utf8");
  assert.match(ratelimit, /!env\.K_SERVICE/);
});

test("GCP: /api/health is static and leaks nothing", async () => {
  const src = fs.readFileSync(path.join(WEB, "app/api/health/route.ts"), "utf8");
  assert.doesNotMatch(src, /getDb|process\.env|GEMINI|SECRET/);
  assert.match(src, /\{ status: "ok" \}/);
  assert.match(src, /"Cache-Control": "no-store"/);
});

test("GCP: migration runner applies every file once, matches the direct schema, refuses edited files", { skip: !REAL_PG && "needs SARAG_TEST_PG_ADMIN_URL (real PostgreSQL)" }, async () => {
  const direct = await startDb(); // files applied directly, as Netlify does
  const viaRunner = await startDb();
  try {
    // the second database: drop what startDb applied, then let the runner build it from scratch
    await viaRunner.pool.query("DROP SCHEMA public CASCADE; CREATE SCHEMA public");
    const dry = await migrate(viaRunner.url, { dryRun: true });
    const files = fs.readdirSync(MIGRATIONS).filter((f) => f.endsWith(".sql")).sort();
    assert.deepEqual(dry, { applied: [], pending: files });
    assert.deepEqual((await migrate(viaRunner.url)).applied, files);
    assert.deepEqual(await migrate(viaRunner.url), { applied: [], pending: [] });

    const shape = async (pool) => (await pool.query(
      `SELECT table_name, column_name, data_type, is_nullable FROM information_schema.columns
       WHERE table_schema = 'public' AND table_name <> 'web_schema_migrations' ORDER BY 1, 2`)).rows;
    assert.deepEqual(await shape(viaRunner.pool), await shape(direct.pool));
    const cons = async (pool) => (await pool.query(
      `SELECT conrelid::regclass::text AS t, contype, pg_get_constraintdef(oid) AS def FROM pg_constraint
       WHERE connamespace = 'public'::regnamespace AND conrelid::regclass::text <> 'web_schema_migrations' ORDER BY 1, 2, 3`)).rows;
    assert.deepEqual(await cons(viaRunner.pool), await cons(direct.pool));

    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "sl-mig-"));
    for (const f of files) fs.copyFileSync(path.join(MIGRATIONS, f), path.join(tmp, f));
    fs.appendFileSync(path.join(tmp, files[0]), "\n-- edited after apply\n");
    await assert.rejects(migrate(viaRunner.url, { dir: tmp }), /changed after it was applied/);
    fs.rmSync(tmp, { recursive: true, force: true });
  } finally {
    await direct.stop();
    await viaRunner.stop();
  }
});

test("GCP: a failing migration rolls back and is not recorded", { skip: !REAL_PG && "needs SARAG_TEST_PG_ADMIN_URL (real PostgreSQL)" }, async () => {
  const db = await startDb();
  try {
    await db.pool.query("DROP SCHEMA public CASCADE; CREATE SCHEMA public");
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "sl-mig-"));
    fs.writeFileSync(path.join(tmp, "0001_ok.sql"), "CREATE TABLE t_ok (id int);");
    fs.writeFileSync(path.join(tmp, "0002_bad.sql"), "CREATE TABLE t_bad (id int); SELECT no_such_function();");
    await assert.rejects(migrate(db.url, { dir: tmp }), /0002_bad\.sql failed/);
    const { rows } = await db.pool.query("SELECT name FROM web_schema_migrations ORDER BY 1");
    assert.deepEqual(rows.map((r) => r.name), ["0001_ok.sql"]);
    const bad = await db.pool.query("SELECT to_regclass('public.t_bad') AS t");
    assert.equal(bad.rows[0].t, null);
    fs.rmSync(tmp, { recursive: true, force: true });
  } finally {
    await db.stop();
  }
});

test("GCP: the web Dockerfile builds without secrets and keeps the deploy gate for production images", () => {
  const docker = fs.readFileSync(path.join(WEB, "Dockerfile"), "utf8");
  const code = docker.split("\n").filter((line) => !line.trim().startsWith("#")).join("\n");
  assert.doesNotMatch(code, /SECRET|API_KEY|DATABASE_URL|\.env/i); // comments may mention them
  assert.match(code, /CONTEXT="\$SARAG_DEPLOY_CONTEXT" npm run build/);
  assert.match(code, /USER node/);
  // Phase 9: the standalone server binds HOSTNAME on PORT (Cloud Run sets PORT).
  assert.match(code, /HOSTNAME=0\.0\.0\.0/);
  assert.match(code, /CMD \["node", "server\.js"\]/);
  assert.match(code, /NEXT_OUTPUT_STANDALONE=1/);
  const ignore = fs.readFileSync(path.join(WEB, "Dockerfile.dockerignore"), "utf8");
  for (const p of ["**/.env*", "**/node_modules", "**/.next", "docs/review"]) assert.ok(ignore.includes(p), p);
});
