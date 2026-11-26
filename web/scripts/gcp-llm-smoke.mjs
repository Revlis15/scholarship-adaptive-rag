// Private Cloud Run Job. The mock mode rolls back temporary PostgreSQL tables and makes no LLM calls.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import pg from "pg";
import { createGeminiProvider, createOpenAIProvider, estimateOpenAICost } from "../lib/chat/provider.mjs";
import { runReserved } from "../lib/server/dispatch.mjs";
import { backendIamHeaders } from "../lib/server/gcp-id-token.mjs";
import {
  admit, admitGeminiQuota, claimPhase6Attempt, geminiInputUpperBound, geminiQuota, limitsFromEnv,
  reserveBudget,
} from "../lib/server/ratelimit.mjs";

const mode = process.argv[2];
const env = process.env;
const system = "This is a synthetic system connectivity test. Reply in one brief sentence.";
const messages = [{ role: "user", content: "Name a color for a fictional lantern." }];
const log = (data) => console.log(JSON.stringify({ event: "phase6_llm_smoke", mode, ...data }));
const db = new pg.Client({ connectionString: env.SARAG_DATABASE_URL, statement_timeout: 10_000, connectionTimeoutMillis: 5000 });

async function reservation(provider, input, limits, call) {
  const id = randomUUID();
  const tokens = input + provider.maxOutputTokens;
  const admitted = await reserveBudget(db, { id, subject: "phase6:" + provider.name, tokens, limits });
  if (!admitted.ok) return admitted;
  const run = await runReserved(db, { id, reserved: tokens, inputEstimate: input, call });
  const { rows } = await db.query("SELECT status, charged_tokens::int, outcome FROM chat_reservations WHERE id=$1", [id]);
  return { ok: true, run, settlement: rows[0] };
}

async function mock() {
  const audience = env.SARAG_API_IAM_AUDIENCE;
  if (env.CLOUD_RUN_JOB) {
    if (!/^https:\/\/scholarlens-api-\d+\.[a-z0-9-]+\.run\.app$/.test(audience ?? "")) throw new Error("API_AUDIENCE");
    const url = audience + "/ready";
    const options = { redirect: "error", signal: AbortSignal.timeout(10_000) };
    const anonymous = await fetch(url, options);
    const authenticated = await fetch(url, { ...options, headers: await backendIamHeaders() });
    assert.equal(anonymous.status, 403);
    assert.equal(authenticated.status, 200);
    log({ apiAnonymous: anonymous.status, apiAuthenticated: authenticated.status });
  }
  const queryStarted = performance.now();
  const { rows: [sql] } = await db.query(`SELECT current_user AS db_role,
    current_setting('max_connections')::int AS max_connections,
    (SELECT count(*)::int FROM pg_stat_activity WHERE datname=current_database() AND state='active') AS active,
    (SELECT count(*)::int FROM pg_stat_activity WHERE datname=current_database() AND state='idle') AS idle,
    (SELECT count(*)::int FROM public.chat_global_slots) AS slots`);
  assert.equal(sql.slots, 64);
  log({ sql, queryMs: Math.round((performance.now() - queryStarted) * 10) / 10, noExternalCalls: true });
  await db.query("BEGIN");
  try {
    for (const table of ["rate_counters", "chat_budget_days", "chat_reservations", "chat_global_slots"]) {
      await db.query(`CREATE TEMP TABLE ${table} (LIKE public.${table} INCLUDING ALL) ON COMMIT DROP`);
    }
    await db.query("SET LOCAL search_path = pg_temp, public");
    await db.query("INSERT INTO chat_global_slots (slot) VALUES (1), (2)");
    const now = Date.now();
    const limits = { ...limitsFromEnv(), user: { perMinute: 1, perDay: 5 }, globalInflight: 1, tokenBudgetPerDay: 100 };
    const subject = "phase6:mock";
    assert.equal((await admit(db, { subject, guest: false, limits, now })).ok, true);
    assert.equal((await admit(db, { subject, guest: false, limits, now })).code, "RATE_LIMITED");
    const quota = { rpm: 2, tpm: 200, rpd: 10 };
    assert.equal((await admitGeminiQuota(db, { quota, tokens: 25, now })).ok, true);
    assert.equal((await admitGeminiQuota(db, { quota, tokens: 25, now })).ok, false);
    assert.equal(await claimPhase6Attempt(db, "openai"), true);
    assert.equal(await claimPhase6Attempt(db, "openai"), true);
    assert.equal(await claimPhase6Attempt(db, "openai"), false);
    assert.equal(await claimPhase6Attempt(db, "gemini"), true);
    const provider = { name: "mock", maxOutputTokens: 10 };
    let dispatched;
    const dispatchSeen = new Promise((resolve) => { dispatched = resolve; });
    let release;
    const hold = new Promise((resolve) => { release = resolve; });
    let mockCalls = 0;
    const first = reservation(provider, 10, limits, async () => {
      mockCalls++;
      const { rows } = await db.query("SELECT count(*)::int AS n FROM chat_reservations WHERE status='DISPATCHED'");
      dispatched(rows[0].n);
      await hold;
      return { tokens: 12 };
    });
    try {
      assert.equal(await Promise.race([dispatchSeen, first.then(() => null)]), 1);
      const second = await reservation(provider, 10, limits, () => { throw new Error("unexpected dispatch"); });
      assert.equal(second.code, "CAPACITY");
    } finally {
      release();
      const completed = await first;
      assert.equal(completed.run.kind, "ok");
      assert.deepEqual(completed.settlement, { status: "SETTLED", charged_tokens: 12, outcome: "SUCCESS" });
    }
    const failure = await reservation(provider, 10, limits, async () => {
      mockCalls++;
      throw Object.assign(new Error("synthetic"), { code: "PROVIDER_TIMEOUT" });
    });
    assert.equal(failure.settlement.charged_tokens, 20);
    assert.equal(failure.settlement.outcome, "PROVIDER_TIMEOUT");
    const { rows } = await db.query("SELECT count(*)::int AS open FROM chat_global_slots WHERE reservation_id IS NOT NULL");
    assert.equal(rows[0].open, 0);
    log({ syntheticRateLimit: "PASS", globalSlot: "PASS", settlement: "PASS", mockCalls, externalCalls: 0 });
  } finally {
    await db.query("ROLLBACK");
  }
}

async function live() {
  if (env.CLOUD_RUN_JOB !== "scholarlens-s2s-check" || env.SARAG_PHASE6_LIVE_APPROVED !== mode) throw new Error("LIVE_UNAPPROVED");
  const input = geminiInputUpperBound(system, messages);
  const provider = mode === "gemini" ? createGeminiProvider({ ...env, CHAT_MAX_OUTPUT_TOKENS: "128" }) : createOpenAIProvider();
  if (!provider) throw new Error("PROVIDER_NOT_CONFIGURED");
  if (mode === "gemini") {
    const quota = geminiQuota();
    if (!quota || !(await admitGeminiQuota(db, { quota, tokens: input })).ok) throw new Error("GEMINI_QUOTA_UNAVAILABLE");
  } else if ((estimateOpenAICost(provider.model, 1000, 512) ?? Infinity) * 2 > 0.05) {
    throw new Error("COST_CEILING");
  }
  const result = await reservation(provider, input, limitsFromEnv(), async (signal) => {
    if (!await claimPhase6Attempt(db, mode)) {
      throw Object.assign(new Error("attempt cap reached"), { code: "ATTEMPTS_EXHAUSTED" });
    }
    log({ provider: mode, model: provider.model, attempt: true });
    return provider.generate({ system, messages, signal });
  });
  const run = result.run;
  log({ provider: mode, model: provider.model, outcome: run?.kind ?? result.code, settlement: result.settlement,
    code: run?.code ?? run?.reason, ...(run?.result?.metrics ?? run?.error?.metrics) });
  if (run?.kind !== "ok" || result.settlement?.status !== "SETTLED") process.exitCode = 1;
}

try {
  if (!env.SARAG_DATABASE_URL || !["mock", "gemini", "openai"].includes(mode)) throw new Error("INVALID_CONFIGURATION");
  await db.connect();
  if (mode === "mock") await mock();
  else await live();
} catch (error) {
  log({ severity: "ERROR", code: error?.code === "ERR_ASSERTION" ? "ASSERTION_FAILED" : "SMOKE_FAILED" });
  process.exitCode = 1;
} finally {
  await db.end().catch(() => {});
}
