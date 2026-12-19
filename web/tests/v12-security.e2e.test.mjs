// V12-SEC-01/02/03 through the real API on the production build (`next start`): two app instances
// share one database (Netlify's local engine by default, or a real PostgreSQL server with
// SARAG_TEST_PG_ADMIN_URL), Gemini is the local fake. Requires `npm run build` first.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { REAL_PG, startDb } from "./v12-db.mjs";
import { FAKE_KEY, startFakeGemini } from "./fake-gemini.mjs";
import { SYSTEM_INSTRUCTION } from "../lib/chat/policy.mjs";
import { estimateTokens } from "../lib/server/ratelimit.mjs";

const require = createRequire(import.meta.url);
const NEXT_BIN = require.resolve("next/dist/bin/next");
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const SITE = "https://scholarlens.example";
const SECRET = "test-only-nextauth-secret-0123456789abcdef";
// A source record, not a cycle with the same ID: records carry a title after the programme ID.
const recordIn = (text, id) => new RegExp(`"id":"${id}","pid":"[^"]*","title"`).test(text);
const data = JSON.parse(fs.readFileSync(path.join(WEB_DIR, "content/hust_r3/data.json"), "utf8"));

let db, gemini;
const apps = {};
// One reservation for a "[[slow]] budget NN" question fits; two do not.
const ONE = estimateTokens({ system: SYSTEM_INSTRUCTION, messages: [{ role: "user", content: "[[slow]] budget 00" }], maxOutputTokens: 800 });
const BUDGET = Math.floor(ONE * 1.5);
const ROLL_MIDNIGHT = Date.UTC(2037, 0, 1);

function env(extra) {
  const e = {
    ...process.env, NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1",
    NEXTAUTH_URL: SITE, NEXTAUTH_SECRET: SECRET, GOOGLE_CLIENT_ID: "test-client-id", GOOGLE_CLIENT_SECRET: "test-client-secret",
    SARAG_DATABASE_URL: db.url, CHAT_PROVIDER: "gemini", GEMINI_API_KEY: FAKE_KEY, GEMINI_MODEL: "gemini-3.5-flash-lite",
    SARAG_TEST_MODE: "1", GEMINI_TEST_BASE_URL: gemini.url, CHAT_PROVIDER_TIMEOUT_MS: "8000", CHAT_MAX_OUTPUT_TOKENS: "800",
    CHAT_GUEST_PER_MINUTE: "100", CHAT_GUEST_PER_DAY: "1000", CHAT_GUEST_GLOBAL_PER_DAY: "10000",
    CHAT_DAILY_TOKEN_BUDGET: "100000000", CHAT_GLOBAL_INFLIGHT: "100",
    ...extra,
  };
  for (const k of ["SARAG_LOCAL_PREVIEW", "NETLIFY", "CONTEXT", "SITE_ID", "K_SERVICE", "NETLIFY_DB_URL", "SARAG_CLIENT_IP_MODE", "SARAG_TEST_TRUST_NF_HEADER", "SARAG_REQUIRE_PUBLICATION_APPROVAL"]) if (!(k in extra)) delete e[k];
  for (const [k, v] of Object.entries(extra)) if (v === undefined) delete e[k];
  return e;
}
async function startApp(port, appEnv) {
  const child = spawn(process.execPath, [NEXT_BIN, "start", "-p", String(port), "-H", "127.0.0.1"], { cwd: WEB_DIR, env: appEnv, stdio: "ignore" });
  const base = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 120; i++) {
    try { if ((await fetch(`${base}/api/auth/providers`)).ok) return { child, base }; } catch { /* not yet */ }
    await new Promise((r) => setTimeout(r, 500));
  }
  child.kill();
  throw new Error("next start did not become ready");
}

before(async () => {
  db = await startDb();
  gemini = await startFakeGemini({ slowMs: 2500 });
  [apps.plain, apps.budgetA, apps.budgetB, apps.inflight, apps.enforced] = await Promise.all([
    // Off Netlify, no stand-in: client-supplied x-nf headers must be ignored.
    startApp(3231, env({ CHAT_GUEST_PER_MINUTE: "3" })),
    // Two instances of one deployment, tight shared budget.
    startApp(3232, env({ CHAT_DAILY_TOKEN_BUDGET: String(BUDGET), SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_TRUST_NF_HEADER: "1" })),
    startApp(3233, env({ CHAT_DAILY_TOKEN_BUDGET: String(BUDGET), SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_TRUST_NF_HEADER: "1" })),
    startApp(3234, env({ CHAT_GLOBAL_INFLIGHT: "2", SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_TRUST_NF_HEADER: "1" })),
    // A server that must enforce publication approval (as on Netlify or Cloud Run).
    startApp(3235, env({ SARAG_REQUIRE_PUBLICATION_APPROVAL: "1" })),
  ]);
  // SEC-02-R1: two instances of one deployment whose clocks sit just before and just after 00:00 UTC.
  const rollEnv = (offset) => env({ CHAT_GLOBAL_INFLIGHT: "2", SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_TRUST_NF_HEADER: "1", SARAG_TEST_CLOCK_OFFSET_MS: String(offset) });
  [apps.beforeMidnight, apps.afterMidnight] = await Promise.all([
    startApp(3236, rollEnv(ROLL_MIDNIGHT - 20_000 - Date.now())),
    startApp(3237, rollEnv(ROLL_MIDNIGHT + 20_000 - Date.now())),
  ]);
});
after(async () => {
  for (const a of Object.values(apps)) a?.child.kill();
  await gemini?.close();
  await db?.stop();
});

let ipSeq = 0;
const nextIp = () => `198.51.100.${++ipSeq}`;
async function chat(base, message, headers = {}) {
  const r = await fetch(base + "/api/chat", { method: "POST", headers: { origin: SITE, "content-type": "application/json", ...headers }, body: JSON.stringify({ message }) });
  const text = await r.text();
  let json = null;
  try { json = JSON.parse(text); } catch { /* not JSON */ }
  return { status: r.status, json, text };
}
const resetBudget = async () => {
  await db.pool.query("UPDATE chat_global_slots SET reservation_id = NULL, claimed_at = NULL"); // SEC-02-R1
  await db.pool.query("DELETE FROM chat_reservations");
  await db.pool.query("DELETE FROM chat_budget_days");
};
const today = () => new Date().toISOString().slice(0, 10);
const budgetRow = async () => (await db.pool.query("SELECT used_tokens::int u, reserved::int r, inflight FROM chat_budget_days WHERE day = $1", [today()])).rows[0];

/* SEC-03 */
test("SEC-03: off Netlify, six forged x-nf-client-connection-ip values do not reset a guest's limit", async () => {
  const statuses = [];
  for (let i = 0; i < 6; i++) statuses.push((await chat(apps.plain.base, "giả mạo " + i, { "x-nf-client-connection-ip": `203.0.113.${100 + i}`, "x-forwarded-for": `192.0.2.${i}` })).status);
  assert.deepEqual(statuses, [200, 200, 200, 429, 429, 429]);
});

test("SEC-03: no header combination reaches a fresh guest bucket off Netlify", async () => {
  const r = await chat(apps.plain.base, "lần nữa", { "x-nf-client-connection-ip": "2001:db8::77", "x-forwarded-for": "198.51.100.200, 198.51.100.201", "x-real-ip": "198.51.100.202", forwarded: "for=198.51.100.203" });
  assert.equal(r.status, 429);
  assert.equal(r.json.error.code, "RATE_LIMITED");
});

/* SEC-02 */
test(`SEC-02 [${process.env.SARAG_TEST_PG_ADMIN_URL ? "PostgreSQL" : "local engine"}]: 12 concurrent guests over two instances with room for one reservation: one provider call`, async () => {
  await resetBudget();
  const before = gemini.calls.length;
  const res = await Promise.all(Array.from({ length: 12 }, (_, i) =>
    chat((i % 2 ? apps.budgetA : apps.budgetB).base, `[[slow]] budget ${String(i).padStart(2, "0")}`, { "x-nf-client-connection-ip": nextIp() })));
  const ok = res.filter((r) => r.status === 200).length;
  assert.equal(ok, 1, JSON.stringify(res.map((r) => r.status)));
  assert.equal(gemini.calls.length - before, 1);
  assert.ok(res.filter((r) => r.status !== 200).every((r) => r.status === 429 && r.json.error.code === "BUDGET_EXHAUSTED"));
  const row = await budgetRow();
  assert.deepEqual([row.r, row.inflight], [0, 0]);
  assert.equal(row.u, 120); // the fake reports 120 tokens; the reservation was released down to it
});

test("SEC-02: the global in-flight cap holds across simultaneous guests", async () => {
  await resetBudget();
  const before = gemini.calls.length;
  const res = await Promise.all(Array.from({ length: 6 }, (_, i) => chat(apps.inflight.base, `[[slow]] cap ${i}`, { "x-nf-client-connection-ip": nextIp() })));
  assert.equal(res.filter((r) => r.status === 200).length, 2, JSON.stringify(res.map((r) => r.status)));
  assert.ok(res.filter((r) => r.status !== 200).every((r) => r.status === 503 && r.json.error.code === "CAPACITY"));
  assert.equal(gemini.calls.length - before, 2);
});

test("SEC-02: a database failure before reservation never reaches Gemini", async () => {
  await resetBudget();
  const before = gemini.calls.length;
  await db.pool.query("ALTER TABLE chat_budget_days RENAME TO t_offline_budget");
  try {
    const r = await chat(apps.inflight.base, "db down", { "x-nf-client-connection-ip": nextIp() });
    assert.equal(r.status, 503);
    assert.equal(r.json.error.code, "STORE_UNAVAILABLE");
  } finally {
    await db.pool.query("ALTER TABLE t_offline_budget RENAME TO chat_budget_days");
  }
  assert.equal(gemini.calls.length, before);
});

test("SEC-02: if accounting fails after Gemini, the full reservation stays held and later requests cannot spend it", async () => {
  await resetBudget();
  await db.pool.query(`CREATE OR REPLACE FUNCTION t_fail_settle() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN IF NEW.status = 'SETTLED' THEN RAISE EXCEPTION 'synthetic accounting outage'; END IF; RETURN NEW; END $$`);
  await db.pool.query("CREATE TRIGGER t_fail_settle BEFORE UPDATE ON chat_reservations FOR EACH ROW EXECUTE FUNCTION t_fail_settle()");
  try {
    const first = await chat(apps.budgetA.base, "accounting outage", { "x-nf-client-connection-ip": nextIp() });
    assert.equal(first.status, 200); // the answer is already paid for; the cost is held, not lost
    const row = await budgetRow();
    assert.ok(row.r > 0 && row.inflight === 1 && row.u === 0, JSON.stringify(row));
    const before = gemini.calls.length;
    const second = await chat(apps.budgetB.base, "[[slow]] budget 99", { "x-nf-client-connection-ip": nextIp() });
    assert.equal(second.status, 429);
    assert.equal(second.json.error.code, "BUDGET_EXHAUSTED");
    assert.equal(gemini.calls.length, before);
  } finally {
    await db.pool.query("DROP TRIGGER t_fail_settle ON chat_reservations");
  }
  // When it expires, the held reservation is charged in full, not as zero.
  // SEC-02-R2: the provider was called, so the held reservation is DISPATCHED (it was RESERVED before).
  const open = (await db.pool.query("SELECT tokens::int t FROM chat_reservations WHERE status = 'DISPATCHED'")).rows;
  assert.equal(open.length, 1);
  await db.pool.query("UPDATE chat_reservations SET expires_at = now() - interval '1 second' WHERE status = 'DISPATCHED'");
  await chat(apps.inflight.base, "next", { "x-nf-client-connection-ip": nextIp() });
  const charged = (await db.pool.query("SELECT charged_tokens::int c, outcome FROM chat_reservations WHERE status = 'EXPIRED'")).rows;
  assert.deepEqual(charged, [{ c: open[0].t, outcome: "EXPIRED" }]);
});

test("SEC-02: an answer without usage is charged the full reservation, never zero", async () => {
  await resetBudget();
  const r = await chat(apps.inflight.base, "[[nousage]] câu hỏi", { "x-nf-client-connection-ip": nextIp() });
  assert.equal(r.status, 200);
  const row = (await db.pool.query("SELECT tokens::int t, charged_tokens::int c, outcome FROM chat_reservations")).rows[0];
  assert.equal(row.outcome, "SUCCESS");
  assert.equal(row.c, row.t);
  assert.ok(row.c > 800);
});

test("SEC-02: provider timeouts and errors are charged; a quota rejection is charged its prompt estimate", async () => {
  await resetBudget();
  for (const q of ["[[500]] e", "[[429]] q", "[[empty]] x"]) await chat(apps.inflight.base, q, { "x-nf-client-connection-ip": nextIp() });
  const rows = (await db.pool.query("SELECT outcome, tokens::int t, charged_tokens::int c FROM chat_reservations ORDER BY created_at")).rows;
  const by = Object.fromEntries(rows.map((r) => [r.outcome, r]));
  assert.equal(by.PROVIDER_ERROR.c, by.PROVIDER_ERROR.t);
  assert.equal(by.PROVIDER_BAD_RESPONSE.c, by.PROVIDER_BAD_RESPONSE.t);
  assert.ok(by.PROVIDER_RATE_LIMITED.c > 0 && by.PROVIDER_RATE_LIMITED.c < by.PROVIDER_RATE_LIMITED.t);
  assert.ok(rows.every((r) => r.c > 0));
});

test("SEC-02-R1: across 00:00 UTC and two instances, at most 2 provider calls run with a global cap of 2", async () => {
  await resetBudget();
  gemini.live.max = gemini.live.now;
  const base = gemini.live.now;
  const oldDay = [0, 1].map((i) => chat(apps.beforeMidnight.base, "[[slow]] trước nửa đêm " + i, { "x-nf-client-connection-ip": nextIp() }));
  await new Promise((r) => setTimeout(r, 600)); // both old-day calls are now running at the provider
  const newDay = await Promise.all(Array.from({ length: 12 }, (_, i) => chat(apps.afterMidnight.base, "[[slow]] sau nửa đêm " + i, { "x-nf-client-connection-ip": nextIp() })));
  assert.ok(newDay.every((r) => r.status === 503 && r.json.error.code === "CAPACITY"), JSON.stringify(newDay.map((r) => r.status)));
  assert.deepEqual((await Promise.all(oldDay)).map((r) => r.status), [200, 200]);
  assert.ok(gemini.live.max - base <= 2, String(gemini.live.max - base));
  // Once the old-day calls are settled, the new day gets slots again, and each day was charged its own.
  const later = await chat(apps.afterMidnight.base, "sau nửa đêm, sau khi giải phóng", { "x-nf-client-connection-ip": nextIp() });
  assert.equal(later.status, 200);
  const days = (await db.pool.query("SELECT day::text d, used_tokens::int u, reserved::int r, inflight FROM chat_budget_days ORDER BY day")).rows;
  assert.deepEqual(days.map((x) => [x.d, x.u, x.r, x.inflight]), [["2036-12-31", 240, 0, 0], ["2037-01-01", 120, 0, 0]]);
  assert.equal((await db.pool.query("SELECT count(*)::int n FROM chat_global_slots WHERE reservation_id IS NOT NULL")).rows[0].n, 0);
});

// The local engine (PGlite, WASM, one process) does not enforce statement_timeout; hosted Netlify
// Database and Cloud SQL are real PostgreSQL, which does. So this case needs a real server.
test("SEC-02-R2: a hanging reservation statement is cancelled by the server: nothing held, no provider call", { skip: !REAL_PG && "needs SARAG_TEST_PG_ADMIN_URL: the local engine does not enforce statement_timeout" }, async () => {
  await resetBudget();
  const before = gemini.calls.length;
  await db.pool.query(`CREATE OR REPLACE FUNCTION t_hang_reserve() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN PERFORM pg_sleep(14); RETURN NEW; END $$`);
  await db.pool.query("CREATE TRIGGER t_hang_reserve BEFORE INSERT ON chat_reservations FOR EACH ROW EXECUTE FUNCTION t_hang_reserve()");
  const t0 = Date.now();
  let r;
  try {
    r = await chat(apps.inflight.base, "treo", { "x-nf-client-connection-ip": nextIp() });
  } finally {
    await db.pool.query("DROP TRIGGER t_hang_reserve ON chat_reservations");
  }
  assert.equal(r.status, 503);
  assert.equal(r.json.error.code, "STORE_UNAVAILABLE");
  assert.ok(Date.now() - t0 < 14_000, "cancelled by statement_timeout (10 s), not after the 14 s hang");
  assert.equal(gemini.calls.length, before);
  assert.equal((await db.pool.query("SELECT count(*)::int n FROM chat_reservations")).rows[0].n, 0);
  assert.equal((await db.pool.query("SELECT count(*)::int n FROM chat_global_slots WHERE reservation_id IS NOT NULL")).rows[0].n, 0);
});

/* SEC-01 */
test("SEC-01: guest HTML holds no PENDING/REJECTED record, QA code, file hash or link-audit text", async () => {
  const html = await (await fetch(apps.plain.base)).text();
  const plain = html.replaceAll('\\"', '"');
  for (const d of data.docs) {
    if (d.sha) assert.ok(!html.includes(d.sha), d.id + " sha");
    if (d.adm !== "ADMITTED") assert.ok(!recordIn(plain, d.id), d.id);
  }
  for (const s of ["CONTENT_VERIFIED", "DOWNLOAD_FAILED", "CANONICAL_DRIVE", "linkAudit\":{", "NOT_VERIFIED\"", "ARCHIVE_MATCH", "DATE_ANOMALY", "ISS-002"]) assert.ok(!plain.includes(s), s);
});

test("SEC-01: a guest asking for a REJECTED or PENDING record by link gets nothing to open", async () => {
  const html = (await (await fetch(apps.plain.base + "/")).text()).replaceAll('\\"', '"');
  assert.ok(recordIn(html, "DOC-005")); // control: a published record is found by the same pattern
  for (const id of ["HUST-026", "DOC-002", "DOC-023"]) assert.ok(!recordIn(html, id), id);
});

// Final UAT A2: the manifest is bundled at build time and has been OWNER_APPROVED since B1
// (18/12/2026). The enforced server is checked against the bundled status; the PENDING case runs on
// independent fixtures in tests/sec01-gate.test.mjs (same gate, publicationDecision).
const BUNDLED = JSON.parse(fs.readFileSync(path.join(WEB_DIR, "publication/PUBLICATION_MANIFEST.json"), "utf8"));
test("SEC-01: a server that enforces approval serves exactly what the bundled manifest allows", async () => {
  const r = await fetch(apps.enforced.base);
  const html = await r.text();
  assert.equal(r.status, 200);
  const plain = html.replaceAll('\\"', '"');
  if (BUNDLED.status !== "OWNER_APPROVED") {
    // The app shell is served (navigation, sign-in, Chat notice), built from constants: no record at all.
    assert.match(html, /Chat AI chưa khả dụng/);
    assert.match(html, /publicationPending/);
    for (const x of [...data.programmes, ...data.docs, ...data.cycles]) assert.ok(!plain.includes(`"${x.id}"`) && !html.includes(x.id), x.id);
    const c = await chat(apps.enforced.base, "x");
    assert.equal(c.status, 503);
    assert.equal(c.json.error.code, "PUBLICATION_UNAVAILABLE");
    return;
  }
  // Approved: the public projection, and nothing the manifest does not list.
  assert.doesNotMatch(html, /Chat AI chưa khả dụng/);
  assert.ok(!/"publicationPending":true/.test(plain));
  assert.ok(recordIn(plain, "DOC-005"), "a published record is served");
  const listed = new Set(BUNDLED.docs);
  for (const d of data.docs) if (!listed.has(d.id)) assert.ok(!recordIn(plain, d.id), d.id + " is not in the manifest");
  for (const d of data.docs) if (d.sha) assert.ok(!html.includes(d.sha), d.id + " sha");
});
