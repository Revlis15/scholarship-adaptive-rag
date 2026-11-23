// V12-SEC-02 (budget reservation) and V12-SEC-03 (trusted client identity), at the module level,
// on a real database with the deploy's migrations. Set SARAG_TEST_PG_ADMIN_URL to run the
// database cases on a real PostgreSQL server (concurrency evidence); by default they run on
// Netlify's local engine, which executes statements one at a time.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import pg from "pg";
import { REAL_PG, startDb } from "./v12-db.mjs";
import { authorizeDispatch, chargeFor, estimateTokens, expireReservations, limitsFromEnv, reserveBudget, settleBudget, subjectKey } from "../lib/server/ratelimit.mjs";
import { clientIdentity, identityMode, onNetlifyRuntime } from "../lib/server/client-identity.mjs";
import { readGeminiResponse } from "../lib/chat/provider.mjs";

let db;
before(async () => { db = await startDb(); });
after(async () => { await db?.stop(); });

const L = (over = {}) => ({ ...limitsFromEnv({}), tokenBudgetPerDay: 1_000_000, globalInflight: 1000, reservationSeconds: 120, ...over });
const DAY0 = Date.UTC(2031, 0, 1, 12); // each test uses its own day so the state does not mix
let dayN = 0;
const nextDay = () => DAY0 + 86_400_000 * ++dayN;
// SEC-02-R1: global slots are shared by every day, so each budget test starts from no open reservation.
const fresh = async () => {
  await db.pool.query("UPDATE chat_global_slots SET reservation_id = NULL, claimed_at = NULL");
  await db.pool.query("DELETE FROM chat_reservations");
};
const reserve = (tokens, limits, now, subject = "s:" + randomUUID()) => reserveBudget(db.pool, { id: randomUUID(), subject, tokens, limits, now });
const state = async (now) => (await db.pool.query("SELECT used_tokens::int u, reserved::int r, inflight FROM chat_budget_days WHERE day = $1", [new Date(now).toISOString().slice(0, 10)])).rows[0];

/* SEC-02 */
test("SEC-02: budget 1 token, 12 subjects at once: none is admitted", async () => {
  await fresh();
  const now = nextDay();
  const r = await Promise.all(Array.from({ length: 12 }, (_, i) => reserve(300, L({ tokenBudgetPerDay: 1 }), now, "s:" + i)));
  assert.equal(r.filter((x) => x.ok).length, 0);
  assert.ok(r.every((x) => x.code === "BUDGET_EXHAUSTED" && x.retryAfter > 0));
});

test("SEC-02: budget 1000, 12 concurrent reservations of 300: at most 3, and the books balance", async () => {
  await fresh();
  const now = nextDay();
  const r = await Promise.all(Array.from({ length: 12 }, (_, i) => reserve(300, L({ tokenBudgetPerDay: 1000 }), now, "s:" + i)));
  assert.equal(r.filter((x) => x.ok).length, 3);
  assert.deepEqual(await state(now), { u: 0, r: 900, inflight: 3 });
});

test("SEC-02: the global in-flight cap holds under concurrency, then frees a slot on settlement", async () => {
  await fresh();
  const now = nextDay();
  const lim = L({ globalInflight: 2 });
  const r = await Promise.all(Array.from({ length: 12 }, (_, i) => reserve(10, lim, now, "s:" + i)));
  const ok = r.filter((x) => x.ok);
  assert.equal(ok.length, 2);
  assert.ok(r.filter((x) => !x.ok).every((x) => x.code === "CAPACITY"));
  assert.equal(await settleBudget(db.pool, { id: ok[0].id, charged: 7, outcome: "SUCCESS" }), true);
  assert.equal((await reserve(10, lim, now)).ok, true);
});

test("SEC-02: several app instances (separate pools) on one database still cannot overrun the budget", async () => {
  await fresh();
  const now = nextDay();
  const pools = Array.from({ length: 4 }, () => new pg.Pool({ connectionString: db.url, max: 4 }));
  try {
    const r = await Promise.all(pools.flatMap((p, k) => Array.from({ length: 6 }, (_, i) =>
      reserveBudget(p, { id: randomUUID(), subject: `inst${k}:${i}`, tokens: 100, limits: L({ tokenBudgetPerDay: 1000 }), now }))));
    assert.equal(r.filter((x) => x.ok).length, 10);
    assert.deepEqual(await state(now), { u: 0, r: 1000, inflight: 10 });
  } finally {
    await Promise.all(pools.map((p) => p.end()));
  }
});

test("SEC-02: settlement charges reported usage and releases the rest of the reservation", async () => {
  await fresh();
  const now = nextDay();
  const a = await reserve(900, L({ tokenBudgetPerDay: 1000 }), now);
  assert.equal((await reserve(200, L({ tokenBudgetPerDay: 1000 }), now)).ok, false);
  assert.equal(await settleBudget(db.pool, { id: a.id, charged: 120, outcome: "SUCCESS" }), true);
  assert.deepEqual(await state(now), { u: 120, r: 0, inflight: 0 });
  assert.equal((await reserve(800, L({ tokenBudgetPerDay: 1000 }), now)).ok, true);
  // A reservation is settled once; a second settlement changes nothing.
  assert.equal(await settleBudget(db.pool, { id: a.id, charged: 1, outcome: "SUCCESS" }), false);
});

test("SEC-02: missing usage and failed calls are never charged as zero", () => {
  assert.equal(readGeminiResponse({ candidates: [{ content: { parts: [{ text: "a" }] } }] }).tokens, null);
  assert.equal(readGeminiResponse({ candidates: [{ content: { parts: [{ text: "a" }] } }], usageMetadata: { totalTokenCount: 0 } }).tokens, null);
  assert.equal(readGeminiResponse({ candidates: [{ content: { parts: [{ text: "a" }] } }], usageMetadata: { promptTokenCount: 5 } }).tokens, null);
  const base = { reserved: 900, inputEstimate: 100 };
  assert.equal(chargeFor({ ...base, outcome: "SUCCESS", usedTokens: 120 }), 120);
  assert.equal(chargeFor({ ...base, outcome: "SUCCESS", usedTokens: null }), 900);
  for (const c of ["PROVIDER_TIMEOUT", "PROVIDER_ERROR", "PROVIDER_BAD_RESPONSE", "PROVIDER_BLOCKED", "SOMETHING_NEW"]) assert.equal(chargeFor({ ...base, outcome: c, usedTokens: null }), 900, c);
  for (const c of ["PROVIDER_AUTH", "PROVIDER_RATE_LIMITED", "PROVIDER_NOT_CONFIGURED"]) assert.equal(chargeFor({ ...base, outcome: c, usedTokens: null }), 100, c);
  assert.equal(chargeFor({ reserved: 900, inputEstimate: 0, outcome: "PROVIDER_AUTH", usedTokens: null }), 1);
});

test("SEC-02: the reservation covers the whole prompt and the full output allowance", () => {
  const msgs = [{ role: "user", content: "x".repeat(1000) }];
  const est = estimateTokens({ system: "s".repeat(2000), messages: msgs, maxOutputTokens: 800 });
  assert.ok(est >= 800 + (3000 / 4)); // at least 4 characters per token plus the full output
});

test("SEC-02: an unsettled reservation expires and is charged in full, exactly once", async () => {
  await fresh();
  const now = nextDay();
  const lim = L({ tokenBudgetPerDay: 1000 });
  const a = await reserve(600, lim, now);
  // SEC-02-R2: only a DISPATCHED reservation can have reached the provider; that is the one charged in full.
  assert.equal((await authorizeDispatch(db.pool, { id: a.id })).ok, true);
  await db.pool.query("UPDATE chat_reservations SET expires_at = now() - interval '1 second' WHERE id = $1", [a.id]);
  // Expiry runs at the start of the next reservation and charges the whole 600.
  assert.equal((await reserve(500, lim, now)).ok, false);
  assert.deepEqual(await state(now), { u: 600, r: 0, inflight: 0 });
  // A late settlement of the expired reservation cannot refund or double-charge it.
  assert.equal(await settleBudget(db.pool, { id: a.id, charged: 10, outcome: "SUCCESS" }), false);
  await expireReservations(db.pool);
  assert.deepEqual(await state(now), { u: 600, r: 0, inflight: 0 });
});

test("SEC-02: if settlement cannot be written, the cost stays held and other requests cannot spend it", async () => {
  await fresh();
  const now = nextDay();
  const lim = L({ tokenBudgetPerDay: 1000 });
  const a = await reserve(700, lim, now);
  assert.equal((await authorizeDispatch(db.pool, { id: a.id })).ok, true); // SEC-02-R2: the provider was called
  await db.pool.query(`CREATE OR REPLACE FUNCTION t_fail_settle() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN IF NEW.status = 'SETTLED' THEN RAISE EXCEPTION 'synthetic accounting outage'; END IF; RETURN NEW; END $$`);
  await db.pool.query("CREATE TRIGGER t_fail_settle BEFORE UPDATE ON chat_reservations FOR EACH ROW EXECUTE FUNCTION t_fail_settle()");
  try {
    await assert.rejects(settleBudget(db.pool, { id: a.id, charged: 50, outcome: "SUCCESS" }));
    assert.deepEqual(await state(now), { u: 0, r: 700, inflight: 1 });
    assert.equal((await reserve(400, lim, now)).ok, false); // the held 700 still counts
  } finally {
    await db.pool.query("DROP TRIGGER t_fail_settle ON chat_reservations");
  }
  await db.pool.query("UPDATE chat_reservations SET expires_at = now() - interval '1 second' WHERE id = $1", [a.id]);
  await expireReservations(db.pool);
  assert.deepEqual(await state(now), { u: 700, r: 0, inflight: 0 });
});

test("SEC-02: a database failure before reservation raises, so the caller never reaches the provider", async () => {
  await fresh();
  await db.pool.query("ALTER TABLE chat_budget_days RENAME TO t_offline_budget");
  try {
    await assert.rejects(reserve(10, L(), nextDay()));
  } finally {
    await db.pool.query("ALTER TABLE t_offline_budget RENAME TO chat_budget_days");
  }
});

test("SEC-02: the legacy read-then-record budget is gone from the code path", async () => {
  await fresh();
  const src = (await import("node:fs")).readFileSync(new URL("../app/api/chat/route.ts", import.meta.url), "utf8");
  assert.doesNotMatch(src, /recordTokens|\.catch\(\(\) => \{\}\)\s*;?\s*\n\s*let threadId/);
  assert.ok(src.indexOf("reserveBudget(") < src.indexOf("provider.generate("));
});

/* SEC-03 */
const H = (o) => new Headers(o);
test("SEC-03: off Netlify, client-supplied x-nf and X-Forwarded-For headers are ignored", () => {
  for (const env of [{}, { SARAG_CLIENT_IP_MODE: "auto" }, { SARAG_CLIENT_IP_MODE: "netlify" }, { SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_MODE: "1" }, { SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_TRUST_NF_HEADER: "1" }, { SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_MODE: "1", SARAG_TEST_TRUST_NF_HEADER: "1", K_SERVICE: "svc" }, { SARAG_CLIENT_IP_MODE: "bogus" }, { SITE_ID: "not-a-uuid" }]) {
    assert.deepEqual(clientIdentity(H({ "x-nf-client-connection-ip": "198.51.100.1", "x-forwarded-for": "6.6.6.6, 7.7.7.7" }), env), { ip: null, source: "none" }, JSON.stringify(env));
  }
});

test("SEC-03: any number of spoofed addresses off Netlify maps every guest to one shared subject", () => {
  const secret = "s".repeat(40);
  const subjects = new Set();
  for (let i = 0; i < 50; i++) {
    const { ip } = clientIdentity(H({ "x-nf-client-connection-ip": `203.0.113.${i}`, "x-forwarded-for": `192.0.2.${i}` }), { K_SERVICE: "scholarlens-dev" });
    subjects.add(subjectKey({ userId: null, ip, secret }));
  }
  assert.deepEqual([...subjects], ["g:unverified"]);
});

test("SEC-03: on the Netlify runtime only Netlify's own header counts, and only a valid address", () => {
  const env = { SITE_ID: "1d01c0c0-4554-4747-93b8-34ce3448ab95" };
  assert.equal(onNetlifyRuntime(env), true);
  assert.deepEqual(identityMode(env), { kind: "netlify" });
  assert.equal(clientIdentity(H({ "x-nf-client-connection-ip": "198.51.100.7", "x-forwarded-for": "6.6.6.6" }), env).ip, "198.51.100.7");
  assert.equal(clientIdentity(H({ "x-forwarded-for": "6.6.6.6" }), env).ip, null); // no fallback to XFF
  for (const bad of ["", "unknown", "1.2.3.4, 5.6.7.8", "<script>", "999.1.1.1"]) assert.equal(clientIdentity(H({ "x-nf-client-connection-ip": bad }), env).ip, null, bad);
  assert.equal(clientIdentity(H({ "x-nf-client-connection-ip": "2001:db8::1" }), env).ip, "2001:db8::1");
});

test("SEC-03: xff-hops takes the address the trusted proxies saw, not the first or last entry", () => {
  const env = { SARAG_CLIENT_IP_MODE: "xff-hops:2" };
  // A Google Application Load Balancer appends "<client>, <lb>"; anything before is client-supplied.
  assert.equal(clientIdentity(H({ "x-forwarded-for": "6.6.6.6, 203.0.113.9, 35.191.0.1" }), env).ip, "203.0.113.9");
  assert.equal(clientIdentity(H({ "x-forwarded-for": "35.191.0.1" }), env).ip, null); // shorter chain than trusted hops
  assert.equal(clientIdentity(H({ "x-forwarded-for": "garbage, 35.191.0.1" }), env).ip, null);
  assert.equal(clientIdentity(H({ "x-nf-client-connection-ip": "198.51.100.1" }), env).ip, null);
  assert.deepEqual(identityMode({ SARAG_CLIENT_IP_MODE: "xff-hops:0" }), { kind: "none" });
});

test("SEC-03: the test stand-in for Netlify's edge needs two explicit flags and never applies on Cloud Run", () => {
  const ok = { SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_MODE: "1", SARAG_TEST_TRUST_NF_HEADER: "1" };
  assert.equal(clientIdentity(H({ "x-nf-client-connection-ip": "198.51.100.3" }), ok).ip, "198.51.100.3");
  assert.equal(clientIdentity(H({ "x-nf-client-connection-ip": "198.51.100.3" }), { ...ok, K_SERVICE: "x" }).ip, null);
});

test(`database kind used by this run: ${REAL_PG ? "real PostgreSQL" : "Netlify local engine (serial)"}`, () => {
  assert.ok(db.kind === "postgresql" || db.kind === "netlify-local-engine");
});
