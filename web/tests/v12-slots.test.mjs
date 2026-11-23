// SEC-02-R1: the global in-flight cap holds across UTC days, instances and failures, while each
// reservation is still charged to the day it was made on. Run with SARAG_TEST_PG_ADMIN_URL for a
// real PostgreSQL server (concurrency evidence); the default local engine runs statements serially.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { randomUUID, randomBytes } from "node:crypto";
import pg from "pg";
import { MIGRATIONS, REAL_PG, startDb } from "./v12-db.mjs";
import { MAX_GLOBAL_SLOTS, PROVIDER_DEADLINE_MS, authorizeDispatch, expireReservations, limitsFromEnv, reserveBudget, settleBudget } from "../lib/server/ratelimit.mjs";

let db, p1, p2;
before(async () => {
  db = await startDb();
  // Two independent pools stand for two app instances.
  p1 = new pg.Pool({ connectionString: db.url, max: 8 });
  p2 = new pg.Pool({ connectionString: db.url, max: 8 });
});
after(async () => {
  await p1?.end();
  await p2?.end();
  await db?.stop();
});

const MIDNIGHT = Date.UTC(2036, 2, 1);
const L = (over = {}) => ({ ...limitsFromEnv({}), tokenBudgetPerDay: 10_000_000, globalInflight: 2, ...over });
const reserve = (pool, now, limits = L(), tokens = 100) => reserveBudget(pool, { id: randomUUID(), subject: "s:" + randomUUID(), tokens, limits, now });
const q = async (sql, params) => (await db.pool.query(sql, params)).rows;
const held = async () => Number((await q("SELECT count(*) n FROM chat_global_slots WHERE reservation_id IS NOT NULL"))[0].n);
const open = async () => Number((await q("SELECT count(*) n FROM chat_reservations WHERE status = 'RESERVED'"))[0].n);
const day = (d) => q("SELECT used_tokens::int u, reserved::int r, inflight FROM chat_budget_days WHERE day = $1", [d]).then((r) => r[0]);
async function fresh() {
  await q("UPDATE chat_global_slots SET reservation_id = NULL, claimed_at = NULL");
  await q("DELETE FROM chat_reservations");
  await q("DELETE FROM chat_budget_days");
}
const expireNow = (id) => q("UPDATE chat_reservations SET expires_at = now() - interval '1 second' WHERE id = $1", [id]);

test(`R1: two reservations open before 00:00 UTC; after midnight no third or fourth slot (${REAL_PG ? "PostgreSQL" : "local engine"})`, async () => {
  await fresh();
  const old = await Promise.all(Array.from({ length: 12 }, (_, i) => reserve(i % 2 ? p1 : p2, MIDNIGHT - 1000)));
  assert.equal(old.filter((x) => x.ok).length, 2);
  const after = await Promise.all(Array.from({ length: 12 }, (_, i) => reserve(i % 2 ? p1 : p2, MIDNIGHT + 1000)));
  assert.equal(after.filter((x) => x.ok).length, 0);
  assert.ok(after.every((x) => x.code === "CAPACITY"));
  assert.equal(await open(), 2);
  assert.equal(await held(), 2);
});

test("R1: when one old-day call finishes, exactly one new slot is granted, and it is charged to the old day", async () => {
  await fresh();
  const old = (await Promise.all([reserve(p1, MIDNIGHT - 1000), reserve(p2, MIDNIGHT - 1000)])).filter((x) => x.ok);
  assert.equal(old.length, 2);
  assert.equal(await settleBudget(p1, { id: old[0].id, charged: 40, outcome: "SUCCESS" }), true);
  const oldDay = await day("2036-02-29");
  assert.deepEqual(oldDay, { u: 40, r: 100, inflight: 1 }); // the old day keeps the other open one
  const next = await Promise.all(Array.from({ length: 12 }, (_, i) => reserve(i % 2 ? p1 : p2, MIDNIGHT + 1000)));
  assert.equal(next.filter((x) => x.ok).length, 1);
  assert.equal(await held(), 2);
  // Settling the other old reservation after midnight still charges the old day, not today.
  assert.equal(await settleBudget(p2, { id: old[1].id, charged: 60, outcome: "SUCCESS" }), true);
  assert.deepEqual(await day("2036-02-29"), { u: 100, r: 0, inflight: 0 });
  assert.deepEqual(await day("2036-03-01"), { u: 0, r: 100, inflight: 1 });
});

test("R1: many requests race for the last slot: exactly one wins", async () => {
  await fresh();
  assert.equal((await reserve(p1, MIDNIGHT + 5000)).ok, true);
  const r = await Promise.all(Array.from({ length: 24 }, (_, i) => reserve(i % 2 ? p1 : p2, i % 3 ? MIDNIGHT + 5000 : MIDNIGHT - 5000)));
  assert.equal(r.filter((x) => x.ok).length, 1);
  assert.equal(await held(), 2);
});

test("R1: a repeated or concurrent settlement releases the slot once and charges once", async () => {
  await fresh();
  const a = await reserve(p1, MIDNIGHT);
  const results = await Promise.all(Array.from({ length: 8 }, (_, i) => settleBudget(i % 2 ? p1 : p2, { id: a.id, charged: 30, outcome: "SUCCESS" })));
  assert.equal(results.filter(Boolean).length, 1);
  assert.equal(await held(), 0);
  assert.deepEqual(await day("2036-03-01"), { u: 30, r: 0, inflight: 0 });
  // A slot freed once is not freed again by a later stray settlement of another reservation.
  const b = await reserve(p1, MIDNIGHT), c = await reserve(p2, MIDNIGHT);
  assert.equal(await settleBudget(p1, { id: a.id, charged: 30, outcome: "SUCCESS" }), false);
  assert.equal(await held(), 2);
  await settleBudget(p1, { id: b.id, charged: 1, outcome: "SUCCESS" });
  await settleBudget(p1, { id: c.id, charged: 1, outcome: "SUCCESS" });
});

test("R1: expiry and settlement racing on the same reservation: one wins, one charge, one release", async () => {
  await fresh();
  for (let round = 0; round < 25; round++) {
    const r = await reserve(round % 2 ? p1 : p2, MIDNIGHT + round);
    assert.equal((await authorizeDispatch(round % 2 ? p1 : p2, { id: r.id })).ok, true); // SEC-02-R2
    await expireNow(r.id);
    const [settled] = await Promise.all([
      settleBudget(round % 2 ? p2 : p1, { id: r.id, charged: 10, outcome: "SUCCESS" }),
      expireReservations(round % 2 ? p1 : p2),
      expireReservations(round % 2 ? p2 : p1),
    ]);
    const row = (await q("SELECT status, charged_tokens::int c FROM chat_reservations WHERE id = $1", [r.id]))[0];
    assert.ok(settled ? row.status === "SETTLED" && row.c === 10 : row.status === "EXPIRED" && row.c === 100, JSON.stringify({ settled, row }));
  }
  assert.equal(await held(), 0);
  const total = Number((await q("SELECT coalesce(sum(charged_tokens), 0) n FROM chat_reservations"))[0].n);
  const d = await day("2036-03-01");
  assert.deepEqual([d.u, d.r, d.inflight], [total, 0, 0]);
});

test("R1: a statement that fails half-way leaves no slot, no reserved tokens and no reservation", async () => {
  await fresh();
  await q(`CREATE OR REPLACE FUNCTION t_fail_insert() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic failure'; END $$`);
  await q("CREATE TRIGGER t_fail_insert BEFORE INSERT ON chat_reservations FOR EACH ROW EXECUTE FUNCTION t_fail_insert()");
  try {
    await assert.rejects(reserve(p1, MIDNIGHT));
  } finally {
    await q("DROP TRIGGER t_fail_insert ON chat_reservations");
  }
  assert.equal(await held(), 0);
  assert.equal(await open(), 0);
  assert.deepEqual(await day("2036-03-01"), { u: 0, r: 0, inflight: 0 });
  assert.equal((await reserve(p1, MIDNIGHT)).ok, true); // nothing was left stuck
});

test("R1: a database failure before reservation raises: the caller never reaches the provider", async () => {
  await fresh();
  await q("ALTER TABLE chat_global_slots RENAME TO t_slots_offline");
  try {
    await assert.rejects(reserve(p1, MIDNIGHT));
  } finally {
    await q("ALTER TABLE t_slots_offline RENAME TO chat_global_slots");
  }
  assert.equal(await open(), 0);
});

test("R1: after a crash (no settlement), the slot stays held until expiry, then is freed and charged in full", async () => {
  await fresh();
  const a = await reserve(p1, MIDNIGHT), b = await reserve(p2, MIDNIGHT);
  assert.ok(a.ok && b.ok);
  // SEC-02-R2: both calls were dispatched before the "crash".
  assert.ok((await authorizeDispatch(p1, { id: a.id })).ok && (await authorizeDispatch(p2, { id: b.id })).ok);
  // "Restart": a brand-new instance runs recovery while the calls could still be running.
  const restarted = new pg.Pool({ connectionString: db.url, max: 2 });
  try {
    await expireReservations(restarted);
    assert.equal(await held(), 2);
    assert.equal((await reserve(restarted, MIDNIGHT)).code, "CAPACITY");
    await expireNow(a.id);
    assert.equal((await reserve(restarted, MIDNIGHT)).ok, true); // expiry ran first, one slot freed
    const row = (await q("SELECT status, charged_tokens::int c FROM chat_reservations WHERE id = $1", [a.id]))[0];
    assert.deepEqual(row, { status: "EXPIRED", c: 100 });
    assert.equal(await held(), 2);
  } finally {
    await restarted.end();
  }
});

test("R1: a reservation outlives the provider deadline: no slot can be freed while its call may still run", () => {
  assert.ok(limitsFromEnv({ CHAT_RESERVATION_SECONDS: "1" }).reservationSeconds * 1000 >= PROVIDER_DEADLINE_MS + 60_000);
  assert.equal(limitsFromEnv({ CHAT_GLOBAL_INFLIGHT: "500" }).globalInflight, MAX_GLOBAL_SLOTS);
  // SEC-02-R2: the provider call moved behind the dispatch step; its abort is still bounded by the deadline.
  const dispatch = fs.readFileSync(new URL("../lib/server/dispatch.mjs", import.meta.url), "utf8");
  assert.match(dispatch, /AbortSignal\.timeout\(Math\.min\(PROVIDER_DEADLINE_MS,/);
});

test("R1: stress over two days and two instances: held slots never exceed the cap; books balance", async () => {
  await fresh();
  const cap = 3, lim = L({ globalInflight: cap });
  let maxHeld = 0, maxOpen = 0, stop = false;
  const sampler = (async () => {
    while (!stop) {
      const [h] = await q("SELECT (SELECT count(*) FROM chat_global_slots WHERE reservation_id IS NOT NULL)::int h, (SELECT count(*) FROM chat_reservations WHERE status = 'RESERVED')::int o");
      maxHeld = Math.max(maxHeld, h.h); maxOpen = Math.max(maxOpen, h.o);
      await new Promise((r) => setTimeout(r, 2));
    }
  })();
  let granted = 0;
  const worker = async (pool, w) => {
    for (let i = 0; i < 40; i++) {
      const now = (w + i) % 2 ? MIDNIGHT - 2000 : MIDNIGHT + 2000;
      const r = await reserve(pool, now, lim);
      if (!r.ok) continue;
      granted++;
      await new Promise((res) => setTimeout(res, Math.floor(Math.random() * 6)));
      if (i % 7 === 0) { await expireNow(r.id); await expireReservations(pool); }
      else await settleBudget(pool, { id: r.id, charged: 1 + (i % 50), outcome: "SUCCESS" });
    }
  };
  await Promise.all(Array.from({ length: 12 }, (_, w) => worker(w % 2 ? p1 : p2, w)));
  stop = true;
  await sampler;
  assert.ok(granted > 10, String(granted));
  assert.ok(maxHeld <= cap && maxOpen <= cap, JSON.stringify({ maxHeld, maxOpen }));
  assert.equal(await held(), 0);
  assert.equal(await open(), 0);
  for (const d of ["2036-02-29", "2036-03-01"]) {
    const row = await day(d);
    const ledger = Number((await q("SELECT coalesce(sum(charged_tokens), 0) n FROM chat_reservations WHERE day = $1", [d]))[0].n);
    assert.deepEqual([row.u, row.r, row.inflight], [ledger, 0, 0], d);
  }
});

test("R1: the third migration applies inside a transaction that can be rolled back, and slots open reservations", { skip: !REAL_PG && "needs SARAG_TEST_PG_ADMIN_URL (real PostgreSQL)" }, async () => {
  const admin = new pg.Client({ connectionString: process.env.SARAG_TEST_PG_ADMIN_URL });
  await admin.connect();
  const name = "sl_mig_" + randomBytes(5).toString("hex");
  await admin.query(`CREATE DATABASE ${name} ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C' TEMPLATE template0`);
  const u = new URL(process.env.SARAG_TEST_PG_ADMIN_URL);
  u.pathname = "/" + name;
  const c = new pg.Client({ connectionString: u.toString() });
  await c.connect();
  try {
    const files = fs.readdirSync(MIGRATIONS).filter((f) => f.endsWith(".sql")).sort();
    assert.ok(files.length >= 3); // SEC-02-R2 added a fourth migration after this one
    for (const f of files.slice(0, 2)) await c.query(fs.readFileSync(path.join(MIGRATIONS, f), "utf8"));
    await c.query("INSERT INTO chat_budget_days (day, reserved, inflight) VALUES ('2036-01-01', 300, 3)");
    for (let i = 0; i < 3; i++) await c.query("INSERT INTO chat_reservations (id, day, subject, tokens, status, expires_at) VALUES ($1, '2036-01-01', 's', 100, 'RESERVED', now() + interval '1 hour')", [randomUUID()]);
    const third = fs.readFileSync(path.join(MIGRATIONS, files[2]), "utf8");
    // A failed migration rolls back completely.
    await c.query("BEGIN");
    await c.query(third);
    await assert.rejects(c.query("SELECT 1/0"));
    await c.query("ROLLBACK");
    assert.equal((await c.query("SELECT to_regclass('public.chat_global_slots') t")).rows[0].t, null);
    // Applied for real: the three open reservations hold slots 1..3.
    await c.query("BEGIN");
    await c.query(third);
    await c.query("COMMIT");
    const slots = (await c.query("SELECT slot FROM chat_global_slots WHERE reservation_id IS NOT NULL ORDER BY slot")).rows.map((r) => r.slot);
    assert.deepEqual(slots, [1, 2, 3]);
    assert.equal((await c.query("SELECT count(*)::int n FROM chat_reservations WHERE slot IS NOT NULL")).rows[0].n, 3);
    assert.equal((await c.query("SELECT count(*)::int n FROM chat_global_slots")).rows[0].n, MAX_GLOBAL_SLOTS);
  } finally {
    await c.end();
    await admin.query(`DROP DATABASE IF EXISTS ${name} WITH (FORCE)`);
    await admin.end();
  }
});
