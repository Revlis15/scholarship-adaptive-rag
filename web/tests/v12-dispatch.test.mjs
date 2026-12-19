// SEC-02-R2: the provider is only called through a database-confirmed dispatch whose lease covers
// the whole provider window. Every case counts real calls to a provider stand-in and checks the
// database. Set SARAG_TEST_PG_ADMIN_URL for a real PostgreSQL server (concurrency evidence).
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { performance } from "node:perf_hooks";
import pg from "pg";
import { REAL_PG, startDb } from "./v12-db.mjs";
import {
  DISPATCH_LEASE_MS, DISPATCH_SAFETY_MS, PROVIDER_DEADLINE_MS,
  authorizeDispatch, expireReservations, limitsFromEnv, reserveBudget, settleBudget,
} from "../lib/server/ratelimit.mjs";
import { runReserved } from "../lib/server/dispatch.mjs";

let db, p1, p2;
before(async () => {
  db = await startDb();
  p1 = new pg.Pool({ connectionString: db.url, max: 8 });
  p2 = new pg.Pool({ connectionString: db.url, max: 8 });
});
after(async () => {
  await p1?.end();
  await p2?.end();
  await db?.stop();
});

const NOW = Date.UTC(2038, 4, 4, 12);
const L = (over = {}) => ({ ...limitsFromEnv({}), tokenBudgetPerDay: 10_000_000, globalInflight: 1, ...over });
const q = async (sql, params) => (await db.pool.query(sql, params)).rows;
const row = async (id) => (await q("SELECT status, outcome, charged_tokens::int c, dispatched_at IS NOT NULL dispatched FROM chat_reservations WHERE id = $1", [id]))[0];
const held = async () => Number((await q("SELECT count(*) n FROM chat_global_slots WHERE reservation_id IS NOT NULL"))[0].n);
const reserve = (pool = p1, limits = L()) => reserveBudget(pool, { id: randomUUID(), subject: "s:" + randomUUID(), tokens: 100, limits, now: NOW });
const expireNow = (id) => q("UPDATE chat_reservations SET expires_at = now() - interval '1 second' WHERE id = $1", [id]);
async function fresh() {
  await q("UPDATE chat_global_slots SET reservation_id = NULL, claimed_at = NULL");
  await q("DELETE FROM chat_reservations");
  await q("DELETE FROM chat_budget_days");
}
/** A provider stand-in that counts calls and how many are open at once. */
function provider(behaviour = async () => ({ tokens: 40 })) {
  const p = { calls: 0, open: 0, maxOpen: 0, signals: [] };
  p.call = async (signal) => {
    p.calls++; p.open++; p.maxOpen = Math.max(p.maxOpen, p.open);
    p.signals.push(signal);
    try { return await behaviour(signal); } finally { p.open--; }
  };
  return p;
}
const run = (id, prov, extra = {}) => runReserved(extra.db ?? p1, { id, reserved: 100, inputEstimate: 20, call: prov.call, ...extra });

test(`R2: an expired RESERVED reservation never reaches the provider (${REAL_PG ? "PostgreSQL" : "local engine"})`, async () => {
  await fresh();
  const r = await reserve();
  await expireNow(r.id); // the reservation statement took longer than its lease, as in Codex's 95 s probe
  const prov = provider();
  const out = await run(r.id, prov);
  assert.deepEqual([out.kind, out.reason, prov.calls], ["not-dispatched", "NOT_DISPATCHABLE", 0]);
  const x = await row(r.id);
  assert.ok(!x.dispatched && x.c === 0 && ["SETTLED", "EXPIRED"].includes(x.status), JSON.stringify(x));
  assert.equal(await held(), 0);
});

test("R2: an expired reservation reclaimed by another instance cannot be revived by a late dispatch", async () => {
  await fresh();
  const a = await reserve(p1);
  await expireNow(a.id);
  const b = await reserve(p2); // expiry runs first and hands slot 1 to b
  assert.equal(b.ok, true);
  assert.deepEqual(await row(a.id), { status: "EXPIRED", outcome: "EXPIRED_UNDISPATCHED", c: 0, dispatched: false });
  const late = await authorizeDispatch(p1, { id: a.id });
  assert.deepEqual(late, { ok: false, reason: "NOT_DISPATCHABLE", dispatched: false });
  assert.equal((await q("SELECT reservation_id FROM chat_global_slots WHERE slot = 1"))[0].reservation_id, b.id);
  assert.equal((await row(b.id)).status, "RESERVED");
});

test("R2: a dispatch confirmation that comes back too late (slow statement or slow response) is not used", async () => {
  await fresh();
  const r = await reserve();
  let t = performance.now();
  const clock = () => t;
  // The statement runs normally, but the round trip as seen by the caller takes 45.001 s.
  const slowDb = { query: async (...a) => { const res = await p1.query(...a); if (/SET status = 'DISPATCHED'/.test(a[0])) t += DISPATCH_LEASE_MS - DISPATCH_SAFETY_MS - PROVIDER_DEADLINE_MS + 1; return res; } };
  const prov = provider();
  const out = await runReserved(slowDb, { id: r.id, reserved: 100, inputEstimate: 20, call: prov.call, clock });
  assert.deepEqual([out.kind, out.reason, prov.calls], ["not-dispatched", "AUTHORIZATION_TOO_SLOW", 0]);
  assert.deepEqual(await row(r.id), { status: "SETTLED", outcome: "AUTHORIZATION_TOO_SLOW", c: 0, dispatched: true });
  assert.equal(await held(), 0);
});

test("R2: a confirmation within the window dispatches, with an abort no later than the provider deadline", async () => {
  await fresh();
  const r = await reserve();
  let t = performance.now();
  const clock = () => t;
  const slowDb = { query: async (...a) => { const res = await p1.query(...a); if (/SET status = 'DISPATCHED'/.test(a[0])) t += 40_000; return res; } };
  const orig = AbortSignal.timeout;
  let ms = null;
  AbortSignal.timeout = (x) => { ms = x; return orig.call(AbortSignal, x); };
  try {
    const prov = provider();
    const out = await runReserved(slowDb, { id: r.id, reserved: 100, inputEstimate: 20, call: prov.call, clock });
    assert.deepEqual([out.kind, prov.calls], ["ok", 1]);
  } finally {
    AbortSignal.timeout = orig;
  }
  assert.ok(ms !== null && ms <= PROVIDER_DEADLINE_MS, String(ms));
  // 40 s of the 90 s lease are gone; what is left still covers the deadline plus the safety margin.
  assert.ok(DISPATCH_LEASE_MS - 40_000 - ms >= DISPATCH_SAFETY_MS);
  assert.deepEqual(await row(r.id), { status: "SETTLED", outcome: "SUCCESS", c: 40, dispatched: true });
});

test("R2: the lease of a dispatch starts when the database confirms it and is at least the provider window", async () => {
  await fresh();
  const r = await reserve();
  await q(`CREATE OR REPLACE FUNCTION t_slow_dispatch() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN IF NEW.status = 'DISPATCHED' THEN PERFORM pg_sleep(1.5); END IF; RETURN NEW; END $$`);
  await q("CREATE TRIGGER t_slow_dispatch BEFORE UPDATE ON chat_reservations FOR EACH ROW EXECUTE FUNCTION t_slow_dispatch()");
  try {
    const before = Date.now();
    const a = await authorizeDispatch(p1, { id: r.id });
    assert.equal(a.ok, true);
    const [x] = await q("SELECT extract(epoch FROM expires_at - dispatched_at) * 1000 AS lease, extract(epoch FROM dispatched_at) * 1000 AS at FROM chat_reservations WHERE id = $1", [r.id]);
    assert.ok(Math.abs(Number(x.lease) - DISPATCH_LEASE_MS) < 5, String(x.lease));
    assert.ok(Number(x.at) >= before - 1000, "the lease clock reads at execution, after the request was sent");
  } finally {
    await q("DROP TRIGGER t_slow_dispatch ON chat_reservations");
  }
  await settleBudget(p1, { id: r.id, charged: 1, outcome: "SUCCESS" });
});

test("R2: expiry racing a dispatch: either the call ran under a valid lease, or nothing ran and nothing was charged", async () => {
  await fresh();
  let dispatchedRounds = 0; // reported in the test name below; either branch is a valid outcome
  for (let round = 0; round < 30; round++) {
    const r = await reserve(round % 2 ? p1 : p2);
    await q("UPDATE chat_reservations SET expires_at = clock_timestamp() + interval '15 milliseconds' WHERE id = $1", [r.id]);
    await new Promise((res) => setTimeout(res, round % 3 === 0 ? 0 : 15));
    const prov = provider();
    const [out] = await Promise.all([run(r.id, prov, { db: round % 2 ? p2 : p1 }), expireReservations(p1), expireReservations(p2)]);
    const x = await row(r.id);
    if (out.kind === "ok") {
      dispatchedRounds++;
      assert.ok(prov.calls === 1 && x.dispatched && x.status === "SETTLED" && x.c === 40, JSON.stringify({ out, x }));
    } else {
      assert.ok(prov.calls === 0 && !x.dispatched && x.c === 0, JSON.stringify({ out, x }));
    }
    assert.equal(await held(), 0);
  }
});

test("R2: settle and expire racing on a dispatched reservation: one charge, one release", async () => {
  await fresh();
  for (let round = 0; round < 25; round++) {
    const r = await reserve(round % 2 ? p1 : p2);
    assert.equal((await authorizeDispatch(round % 2 ? p2 : p1, { id: r.id })).ok, true);
    await expireNow(r.id);
    const [settled] = await Promise.all([
      settleBudget(round % 2 ? p1 : p2, { id: r.id, charged: 10, outcome: "SUCCESS" }),
      expireReservations(p1), expireReservations(p2),
    ]);
    const x = await row(r.id);
    assert.ok(settled ? x.status === "SETTLED" && x.c === 10 : x.status === "EXPIRED" && x.c === 100, JSON.stringify({ settled, x }));
    assert.equal(await settleBudget(p1, { id: r.id, charged: 99, outcome: "SUCCESS" }), false);
  }
  assert.equal(await held(), 0);
  const [d] = await q("SELECT used_tokens::int u, reserved::int r, inflight FROM chat_budget_days");
  const [sum] = await q("SELECT coalesce(sum(charged_tokens), 0)::int n FROM chat_reservations");
  assert.deepEqual([d.u, d.r, d.inflight], [sum.n, 0, 0]);
});

test("R2: crash between reserve and dispatch: slot held until expiry, then freed with no charge and no call", async () => {
  await fresh();
  const a = await reserve(p1);
  assert.equal((await reserve(p2)).code, "CAPACITY");
  await expireNow(a.id);
  const b = await reserve(p2);
  assert.equal(b.ok, true);
  assert.deepEqual(await row(a.id), { status: "EXPIRED", outcome: "EXPIRED_UNDISPATCHED", c: 0, dispatched: false });
  await settleBudget(p2, { id: b.id, charged: 0, outcome: "TEST" });
});

test("R2: crash after dispatch: the slot stays held for the whole lease, then is freed and charged in full", async () => {
  await fresh();
  const a = await reserve(p1);
  assert.equal((await authorizeDispatch(p1, { id: a.id })).ok, true);
  const restarted = new pg.Pool({ connectionString: db.url, max: 2 });
  try {
    await expireReservations(restarted);
    assert.equal((await reserve(restarted)).code, "CAPACITY");
    await expireNow(a.id);
    assert.equal((await reserve(restarted)).ok, true);
    assert.deepEqual(await row(a.id), { status: "EXPIRED", outcome: "EXPIRED", c: 100, dispatched: true });
  } finally {
    await restarted.end();
  }
});

test("R2: provider timeout or abort: charged as a failed call, slot freed, the abort fires by the deadline", async () => {
  await fresh();
  const r = await reserve();
  const orig = AbortSignal.timeout;
  let ms = null;
  AbortSignal.timeout = (x) => { ms = x; return orig.call(AbortSignal, 20); };
  const prov = provider((signal) => new Promise((_, rej) => signal.addEventListener("abort", () => rej(Object.assign(new Error("aborted"), { name: "AbortError" })))));
  try {
    const out = await run(r.id, prov);
    assert.deepEqual([out.kind, out.code, prov.calls, prov.open], ["provider-error", "PROVIDER_ERROR", 1, 0]);
  } finally {
    AbortSignal.timeout = orig;
  }
  assert.ok(ms <= PROVIDER_DEADLINE_MS);
  assert.deepEqual(await row(r.id), { status: "SETTLED", outcome: "PROVIDER_ERROR", c: 100, dispatched: true });
  assert.equal(await held(), 0);
});

test("R2: database connection lost at dispatch: no provider call, whether or not the statement committed", async () => {
  for (const committed of [false, true]) {
    await fresh();
    const r = await reserve();
    let first = true;
    const lossy = { query: async (...a) => {
      if (first && /SET status = 'DISPATCHED'/.test(a[0])) {
        first = false;
        if (committed) await p1.query(...a);
        throw Object.assign(new Error("Connection terminated unexpectedly"), { code: "ECONNRESET" });
      }
      return p1.query(...a);
    } };
    const prov = provider();
    const out = await runReserved(lossy, { id: r.id, reserved: 100, inputEstimate: 20, call: prov.call });
    assert.deepEqual([out.kind, out.reason, prov.calls], ["not-dispatched", "DISPATCH_UNCONFIRMED", 0]);
    const x = await row(r.id);
    assert.deepEqual([x.status, x.c, x.dispatched], ["SETTLED", 0, committed]);
    assert.equal(await held(), 0);
  }
});

test("R2: many contenders over two instances, some expiring before dispatch: never more than the cap open at the provider", async () => {
  await fresh();
  const cap = 2, lim = L({ globalInflight: cap });
  const shared = { open: 0, maxOpen: 0, calls: 0 };
  const call = async () => {
    shared.calls++; shared.open++; shared.maxOpen = Math.max(shared.maxOpen, shared.open);
    await new Promise((res) => setTimeout(res, 3 + Math.floor(Math.random() * 8)));
    shared.open--;
    return { tokens: 5 };
  };
  let granted = 0, expiredFirst = 0;
  const worker = async (pool, w) => {
    for (let i = 0; i < 30; i++) {
      const r = await reserveBudget(pool, { id: randomUUID(), subject: `w${w}`, tokens: 50, limits: lim, now: (w + i) % 2 ? NOW : NOW + 86_400_000 });
      if (!r.ok) continue;
      granted++;
      if (i % 5 === 0) { await expireNow(r.id); expiredFirst++; await expireReservations(pool); }
      await runReserved(pool, { id: r.id, reserved: 50, inputEstimate: 10, call });
    }
  };
  await Promise.all(Array.from({ length: 10 }, (_, w) => worker(w % 2 ? p1 : p2, w)));
  assert.ok(granted > 10 && expiredFirst > 0, JSON.stringify({ granted, expiredFirst }));
  assert.ok(shared.maxOpen <= cap, JSON.stringify(shared));
  assert.equal(await held(), 0);
  const undispatchedCalls = Number((await q("SELECT count(*) n FROM chat_reservations WHERE dispatched_at IS NULL AND outcome = 'SUCCESS'"))[0].n);
  assert.equal(undispatchedCalls, 0);
  assert.equal(shared.calls, Number((await q("SELECT count(*) n FROM chat_reservations WHERE outcome = 'SUCCESS'"))[0].n));
});

test("D1: timeout order generation < BFF provider deadline < API assertion lifetime", async () => {
  const { LIFETIME_S } = await import("../lib/assertion.mjs");
  const generationS = 20; // SARAG_GENERATION_TIMEOUT_S of the API (deploy configuration)
  assert.equal(PROVIDER_DEADLINE_MS, 55_000);
  assert.ok(generationS * 1000 < PROVIDER_DEADLINE_MS);
  // The API skips the model call once the assertion expired; the BFF has stopped waiting by then.
  assert.ok(PROVIDER_DEADLINE_MS < LIFETIME_S * 1000);
  assert.ok(DISPATCH_LEASE_MS - DISPATCH_SAFETY_MS >= PROVIDER_DEADLINE_MS);
});

test("D2-06: an API refusal before the model call settles at 0 once; an unknown provider state keeps the full charge", async () => {
  const { mapAnswerFailure } = await import("../lib/chat/rag-provider.mjs");
  for (const code of ["BUDGET_TOO_SMALL", "DEADLINE_TOO_SHORT", "GENERATION_MODE_MISMATCH", "DISPATCH_PAYLOAD_MISMATCH", "DISPATCH_REPLAYED"]) {
    assert.equal(mapAnswerFailure(code === "DEADLINE_TOO_SHORT" ? 504 : 422, code).modelNotCalled, true, code);
  }
  for (const [status, code] of [[504, "UPSTREAM_TIMEOUT"], [503, "MODEL_PROVIDER_ERROR"], [502, "OUTPUT_SCHEMA_INVALID"], [500, undefined]]) {
    assert.equal(mapAnswerFailure(status, code).modelNotCalled, undefined, String(code));
  }
  await fresh();
  const day = async () => (await q("SELECT used_tokens::int u, reserved::int r, inflight::int i FROM chat_budget_days"))[0];
  const r = await reserve();
  const out = await run(r.id, provider(async () => { throw mapAnswerFailure(422, "BUDGET_TOO_SMALL"); }));
  assert.deepEqual([out.kind, out.code], ["provider-error", "PROVIDER_INPUT_LIMIT"]);
  assert.deepEqual(await row(r.id), { status: "SETTLED", outcome: "PROVIDER_INPUT_LIMIT", c: 0, dispatched: true });
  assert.deepEqual(await day(), { u: 0, r: 0, i: 0 });
  assert.equal(await settleBudget(p1, { id: r.id, charged: 100, outcome: "LATE" }), false); // settled once
  assert.equal(await held(), 0);
  const t = await reserve();
  await run(t.id, provider(async () => { throw mapAnswerFailure(504, "UPSTREAM_TIMEOUT"); }));
  assert.deepEqual(await row(t.id), { status: "SETTLED", outcome: "PROVIDER_TIMEOUT", c: 100, dispatched: true });
  assert.deepEqual(await day(), { u: 100, r: 0, i: 0 });
});
