// v1.2 integration tests on a real Postgres-compatible engine with the deploy's own migrations:
// account isolation, deletion, limits, rate limits, the daily budget and per-subject concurrency.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { startDb } from "./v12-db.mjs";
import * as S from "../lib/server/store.mjs";
import { acquireLease, admit, limitsFromEnv, releaseLease, reserveBudget } from "../lib/server/ratelimit.mjs";

let db, pool, A, B;
before(async () => {
  db = await startDb();
  pool = db.pool;
  A = await S.upsertGoogleUser(pool, { sub: "google-a", email: "A@Example.com", name: "A", avatarUrl: null });
  B = await S.upsertGoogleUser(pool, { sub: "google-b", email: "b@example.com", name: "B", avatarUrl: null });
});
after(async () => { await db?.stop(); });

test("an account is keyed by the Google subject; a repeat sign-in refreshes it", async () => {
  const again = await S.upsertGoogleUser(pool, { sub: "google-a", email: "a2@example.com", name: "A2", avatarUrl: null });
  assert.equal(again, A);
  const u = await S.findUser(pool, A, "google-a");
  assert.equal(u.email, "a2@example.com");
  assert.equal(await S.findUser(pool, A, "google-b"), null); // ID and subject must match together
  assert.equal(await S.findUser(pool, "not-a-uuid", "google-a"), null);
});

test("turn ownership, rollback, retry, ordering and capacity", async () => {
  const save = (id, text, answer = text, user = A) => S.saveTurn(pool, user, id,
    { content: text, metadata: {} }, { content: answer, metadata: {}, provider: "test" });
  const id = await save(null, "first");
  try {
    await assert.rejects(save(id, "foreign", "a", B), /unavailable/);
    await assert.rejects(save(id, "retry", null)); // NOT NULL on second row
    await assert.rejects(save(null, "empty", null));
    assert.equal((await S.listThreads(pool, A)).length, 1);
    await save(id, "retry");
    if (db.kind === "postgresql") await Promise.all([save(id, "a"), save(id, "b")]);
    const { messages } = await S.getThread(pool, A, id);
    assert.equal(messages.length, db.kind === "postgresql" ? 8 : 4);
    for (let i = 0; i < messages.length; i += 2) {
      assert.equal(messages[i].role, "user");
      assert.equal(messages[i + 1].role, "assistant");
      assert.equal(messages[i].content, messages[i + 1].content);
    }
    await pool.query("INSERT INTO chat_messages(thread_id,role,content) SELECT $1,'user','x' FROM generate_series(1,$2::int)",
      [id, S.LIMITS.messagesPerThread - messages.length - 1]);
    await assert.rejects(save(id, "last"), /full/);
    assert.equal((await S.getThread(pool, A, id)).messages.length, S.LIMITS.messagesPerThread - 1);
  } finally { await S.deleteThread(pool, A, id); }
});

test("saved programmes belong to one account only", async () => {
  assert.equal(await S.saveProgramme(pool, A, "HUST-007", "HUST-007"), true);
  assert.equal(await S.saveProgramme(pool, A, "HUST-003", null), true);
  assert.equal(await S.saveProgramme(pool, A, "HUST-007", null), true); // idempotent, updates the cycle
  assert.deepEqual((await S.listSaved(pool, A)).map((x) => x.programmeId).sort(), ["HUST-003", "HUST-007"]);
  assert.deepEqual(await S.listSaved(pool, B), []);
  await S.unsaveProgramme(pool, B, "HUST-007"); // B cannot remove A's row
  assert.equal((await S.listSaved(pool, A)).length, 2);
  await S.unsaveProgramme(pool, A, "HUST-003");
  assert.deepEqual((await S.listSaved(pool, A)).map((x) => x.programmeId), ["HUST-007"]);
});

test("user A cannot read, write or delete user B's conversation", async () => {
  const tb = await S.createThread(pool, B, "Câu hỏi của B");
  assert.ok(await S.appendMessage(pool, B, tb, { role: "user", content: "riêng tư của B" }));
  assert.equal(await S.getThread(pool, A, tb), null);
  assert.equal(await S.appendMessage(pool, A, tb, { role: "user", content: "chen vào" }), null);
  assert.equal(await S.deleteThread(pool, A, tb), false);
  assert.equal(await S.deleteAllThreads(pool, A), 0);
  assert.deepEqual((await S.listThreads(pool, A)).map((t) => t.id), []);
  const t = await S.getThread(pool, B, tb);
  assert.equal(t.messages.length, 1);
  assert.equal(t.messages[0].content, "riêng tư của B");
});

test("a thread keeps its order, its title is short, and clear-all removes only the owner's threads", async () => {
  const ta = await S.createThread(pool, A, "x".repeat(300));
  await S.appendMessage(pool, A, ta, { role: "user", content: "q1", metadata: { programmeId: "HUST-007" } });
  await S.appendMessage(pool, A, ta, { role: "assistant", content: "a1", provider: "gemini", metadata: { model: "m", tokens: 5 } });
  const t = await S.getThread(pool, A, ta);
  assert.deepEqual(t.messages.map((m) => m.role), ["user", "assistant"]);
  assert.equal(t.messages[1].provider, "gemini");
  assert.ok(t.title.length <= S.LIMITS.titleChars);
  assert.equal(await S.deleteAllThreads(pool, A), 1);
  assert.equal((await S.listThreads(pool, B)).length, 1);
});

test("a deleted account takes its saved programmes, threads and messages with it", async () => {
  const C = await S.upsertGoogleUser(pool, { sub: "google-c", email: "c@example.com", name: null, avatarUrl: null });
  await S.saveProgramme(pool, C, "HUST-009", null);
  const tc = await S.createThread(pool, C, "q");
  await S.appendMessage(pool, C, tc, { role: "user", content: "q" });
  assert.equal(await S.deleteUser(pool, C), true);
  assert.equal(await S.findUser(pool, C, "google-c"), null);
  const left = await pool.query(
    "SELECT (SELECT count(*) FROM saved_programmes WHERE user_id = $1) s, (SELECT count(*) FROM chat_threads WHERE user_id = $1) t, (SELECT count(*) FROM chat_messages WHERE thread_id = $2) m",
    [C, tc],
  );
  assert.deepEqual(Object.values(left.rows[0]).map(Number), [0, 0, 0]);
  assert.equal((await S.listSaved(pool, B)).length, 0);
  assert.equal((await S.listThreads(pool, B)).length, 1); // other accounts are untouched
});

test("per-account caps hold", async () => {
  const D = await S.upsertGoogleUser(pool, { sub: "google-d", email: "d@example.com", name: null, avatarUrl: null });
  for (let i = 0; i < S.LIMITS.savedPerUser; i++) assert.equal(await S.saveProgramme(pool, D, "P-" + i, null), true);
  assert.equal(await S.saveProgramme(pool, D, "P-over", null), false);
  const td = await S.createThread(pool, D, "q");
  await pool.query("INSERT INTO chat_messages (thread_id, role, content) SELECT $1, 'user', 'x' FROM generate_series(1, $2)", [td, S.LIMITS.messagesPerThread]);
  assert.equal(await S.appendMessage(pool, D, td, { role: "user", content: "over" }), null);
});

test("rate limits: per minute, per day, guests in total; the token budget is reserved, not read", async () => {
  const L = limitsFromEnv({ CHAT_GUEST_PER_MINUTE: "2", CHAT_GUEST_PER_DAY: "3", CHAT_USER_PER_MINUTE: "3", CHAT_USER_PER_DAY: "5", CHAT_GUEST_GLOBAL_PER_DAY: "4", CHAT_DAILY_TOKEN_BUDGET: "1000" });
  const t0 = Date.UTC(2026, 10, 6, 10, 0, 5);
  const g = (subject, now) => admit(pool, { subject, guest: true, limits: L, now });
  assert.deepEqual(await g("g:1", t0), { ok: true });
  assert.deepEqual(await g("g:1", t0), { ok: true });
  const third = await g("g:1", t0);
  assert.equal(third.code, "RATE_LIMITED");
  assert.ok(third.retryAfter > 0 && third.retryAfter <= 60);
  // Next minute: the minute window resets, the day window does not (3rd admitted, 4th > 3 per day).
  assert.deepEqual(await g("g:1", t0 + 60_000), { ok: true });
  assert.equal((await g("g:1", t0 + 61_000)).code, "DAILY_LIMIT");
  // All guests together: 3 admitted so far; g:2 makes 4, then g:3 is over the global 4.
  assert.deepEqual(await g("g:2", t0 + 120_000), { ok: true });
  assert.equal((await g("g:3", t0 + 120_000)).code, "BUDGET_EXHAUSTED");
  // An account is not counted in the guest total and has its own, higher limits.
  for (let i = 0; i < 3; i++) assert.deepEqual(await admit(pool, { subject: "u:x", guest: false, limits: L, now: t0 + 180_000 }), { ok: true });
  assert.equal((await admit(pool, { subject: "u:x", guest: false, limits: L, now: t0 + 180_000 })).code, "RATE_LIMITED");
  // V12-SEC-02: the token budget is a reservation made right before the provider call; it stops
  // everybody once spent, until the next UTC day (details in v12-security.test.mjs).
  const t1 = Date.UTC(2026, 10, 7, 1, 0, 0);
  const r = (now) => reserveBudget(pool, { id: crypto.randomUUID(), subject: "u:y", tokens: 1000, limits: L, now });
  assert.equal((await r(t1)).ok, true);
  assert.equal((await r(t1)).code, "BUDGET_EXHAUSTED");
  assert.equal((await r(t1 + 86_400_000)).ok, true);
  // Nothing in the counters is a raw address or email.
  const { rows } = await pool.query("SELECT bucket FROM rate_counters");
  assert.ok(rows.every((r) => !/@|\d+\.\d+\.\d+\.\d+/.test(r.bucket)));
});

test("one request at a time per subject, across instances; an expired lease frees itself", async () => {
  const id1 = "11111111-1111-4111-8111-111111111111", id2 = "22222222-2222-4222-8222-222222222222";
  const [a, b] = await Promise.all([acquireLease(pool, "g:lease", id1, 30), acquireLease(pool, "g:lease", id2, 30)]);
  assert.equal([a, b].filter(Boolean).length, 1);
  const holder = a ?? b, other = holder === id1 ? id2 : id1;
  await releaseLease(pool, "g:lease", other); // releasing someone else's lease does nothing
  assert.equal(await acquireLease(pool, "g:lease", other, 30), null);
  await releaseLease(pool, "g:lease", holder);
  assert.equal(await acquireLease(pool, "g:lease", other, 30), other);
  await pool.query("UPDATE chat_leases SET expires_at = now() - interval '1 second' WHERE subject = 'g:lease'");
  assert.equal(await acquireLease(pool, "g:lease", id1, 30), id1);
});

test("the migrations create exactly the documented tables", async () => {
  const { rows } = await pool.query("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1");
  const names = rows.map((r) => r.table_name).filter((n) => !n.startsWith("_") && !n.includes("migration"));
  // V12-SEC-02 added chat_budget_days and chat_reservations (second migration).
  // SEC-02-R1 added chat_global_slots (third migration).
  assert.deepEqual(names, ["chat_budget_days", "chat_global_slots", "chat_leases", "chat_messages", "chat_reservations", "chat_threads", "rate_counters", "saved_programmes", "users"]);
  const cols = await pool.query("SELECT column_name FROM information_schema.columns WHERE table_name = 'users' ORDER BY ordinal_position");
  assert.deepEqual(cols.rows.map((r) => r.column_name), ["id", "google_sub", "email", "name", "avatar_url", "created_at", "updated_at"]);
});
