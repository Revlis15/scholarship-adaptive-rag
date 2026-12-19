// Abuse protection for the public Chat API, kept in Postgres so every app instance shares it (an
// in-memory counter would reset on each cold start and differ per instance). Buckets hold a keyed
// hash or a global name; a raw IP address or email is never stored.
//
// V12-SEC-02: the shared AI budget is no longer read-then-recorded. A request first RESERVES a
// conservative token amount (input estimate + max output) in one locking SQL statement, which also
// caps how many provider calls run at once across all instances. Only then is the provider called.
// Afterwards the reservation is SETTLED with the reported usage, or with a conservative charge when
// usage is missing or the call failed. A reservation that is never settled (crash, DB outage after
// the provider) is EXPIRED and charged in full, so it can never become free budget.
//
// SEC-02-R1: two invariants, kept separately.
//   Daily budget  each reservation is charged to the UTC day fixed when it was made
//                 (chat_budget_days row), whatever the day when it is settled or expires.
//   Global slots  each running provider call holds one row of chat_global_slots, numbered
//                 1..globalInflight, independent of any day; held slots can never exceed the cap.
// Every change is one SQL statement (reserve, settle, expire), so slot, budget and reservation
// change together or not at all; there is no multi-statement transaction to leave half done.
//
// SEC-02-R2: a reservation alone does not allow a provider call. Lifecycle:
//   RESERVED    -> DISPATCHED  authorizeDispatch(): one statement, checks status and lease on the
//                              database clock, and sets a fresh lease covering the provider
//                              deadline plus a margin. The caller measures the statement's round
//                              trip on its own monotonic clock from BEFORE sending it, so a slow
//                              statement or a slow response can only shorten the time it believes
//                              it has, never lengthen it; it calls the provider only if the rest of
//                              the lease still covers the provider deadline plus a safety margin.
//   RESERVED|DISPATCHED -> SETTLED   settleBudget()
//   RESERVED|DISPATCHED -> EXPIRED   expireReservations(): DISPATCHED is charged in full,
//                                    RESERVED was never dispatched and is charged 0.
// A lease is only ever extended by RESERVED -> DISPATCHED, which requires the reservation to be
// RESERVED and unexpired at that instant; an expired or reclaimed reservation cannot come back.
import { createHmac } from "node:crypto";
import { performance } from "node:perf_hooks";

/** The longest a provider call can run: /api/chat aborts it after this (and the SDK times out
 *  earlier). A reservation, and so its slot, must outlive it; see limitsFromEnv. D1: 55 s, so a
 *  question that waits for a cold API instance (start-up incl. the query encoder) still gets its
 *  answer; below the API request timeout (60 s) and the 60 s API assertion lifetime, above the
 *  generation timeout (20 s). */
export const PROVIDER_DEADLINE_MS = 55_000;
/** Rows in chat_global_slots (migration 20261116090000): the highest usable global cap. */
export const MAX_GLOBAL_SLOTS = 64;
/** Margin after the provider deadline before an unsettled reservation may expire. */
const EXPIRY_MARGIN_SECONDS = 60;
/** Lease set when a dispatch is confirmed, counted from the moment the database confirms it. */
export const DISPATCH_LEASE_MS = PROVIDER_DEADLINE_MS + 60_000;
/** Left over after the provider deadline, for settlement and clock-rate differences. */
export const DISPATCH_SAFETY_MS = 15_000;

const int = (v, d) => {
  const n = Number.parseInt(v ?? "", 10);
  return Number.isInteger(n) && n > 0 ? n : d;
};

/** Limits from the server environment, with conservative defaults for a free, public prototype. */
export function limitsFromEnv(env = process.env) {
  return Object.freeze({
    guest: Object.freeze({ perMinute: int(env.CHAT_GUEST_PER_MINUTE, 4), perDay: int(env.CHAT_GUEST_PER_DAY, 20) }),
    user: Object.freeze({ perMinute: int(env.CHAT_USER_PER_MINUTE, 8), perDay: int(env.CHAT_USER_PER_DAY, 60) }),
    /** All guests together, per UTC day: anonymous traffic cannot spend the whole budget. */
    guestGlobalPerDay: int(env.CHAT_GUEST_GLOBAL_PER_DAY, 500),
    /** Gemini tokens (prompt + output) for everybody, per UTC day, reserved before each call. */
    tokenBudgetPerDay: int(env.CHAT_DAILY_TOKEN_BUDGET, 400_000),
    /** Provider calls running at the same time, across all app instances and UTC days. */
    globalInflight: Math.min(int(env.CHAT_GLOBAL_INFLIGHT, 4), MAX_GLOBAL_SLOTS),
    /** How long a RESERVED (not yet dispatched) reservation holds its slot before it expires.
     *  SEC-02-R2: this no longer has to cover the provider call; dispatch sets its own lease. */
    reservationSeconds: Math.max(int(env.CHAT_RESERVATION_SECONDS, 120), PROVIDER_DEADLINE_MS / 1000 + EXPIRY_MARGIN_SECONDS),
    leaseSeconds: int(env.CHAT_LEASE_SECONDS, 90),
  });
}

/** The rate-limit subject: the internal account ID, a keyed hash of a trusted client address, or
 *  one shared subject for every guest whose address cannot be trusted (lib/server/client-identity). */
export function subjectKey({ userId, ip, secret }) {
  if (userId) return "u:" + userId;
  if (!secret || Buffer.byteLength(secret, "utf8") < 32) throw new Error("rate-limit secret missing");
  if (!ip) return "g:unverified";
  return "g:" + createHmac("sha256", secret).update("scholarlens-rate-limit|" + ip).digest("base64url").slice(0, 32);
}

const MINUTE = 60_000, DAY = 86_400_000;
const windowOf = (now, size) => new Date(Math.floor(now / size) * size);
const secondsLeft = (now, size) => Math.max(1, Math.ceil((size - (now % size)) / 1000));
export const dayOf = (now = Date.now()) => new Date(now).toISOString().slice(0, 10);

/** The server clock for rate limits and the budget day. Local tests may shift it (to cross 00:00 UTC
 *  deterministically) with SARAG_TEST_CLOCK_OFFSET_MS, honoured only with SARAG_TEST_MODE=1 and
 *  never on Netlify (SITE_ID/NETLIFY) or Cloud Run (K_SERVICE). */
export function serverNow(env = process.env) {
  const testOk = env.SARAG_TEST_MODE === "1" && !env.SITE_ID && !env.NETLIFY && !env.K_SERVICE;
  const offset = testOk ? Number.parseInt(env.SARAG_TEST_CLOCK_OFFSET_MS ?? "", 10) : NaN;
  return Date.now() + (Number.isFinite(offset) ? offset : 0);
}

async function hit(db, bucket, start, by = 1) {
  const { rows } = await db.query(
    `INSERT INTO rate_counters (bucket, window_start, hits) VALUES ($1, $2, $3)
     ON CONFLICT (bucket, window_start) DO UPDATE SET hits = rate_counters.hits + EXCLUDED.hits
     RETURNING hits`,
    [bucket, start, by],
  );
  return rows[0].hits;
}

export function geminiQuota(env = process.env) {
  const [rpm, tpm, rpd] = ["GEMINI_MAX_RPM", "GEMINI_MAX_TPM", "GEMINI_MAX_RPD"].map((key) => {
    const v = env[key];
    return /^\d+$/.test(v ?? "") && Number(v) <= 10_000_000 ? Number(v) : 0;
  });
  return rpm && tpm && rpd ? { rpm, tpm, rpd } : null;
}

// A single conditional UPSERT prevents concurrent callers from admitting beyond each limit.
async function within(db, bucket, start, amount, cap) {
  if (amount > cap) return false;
  const { rows } = await db.query(
    `INSERT INTO rate_counters (bucket, window_start, hits) VALUES ($1, $2, $3)
     ON CONFLICT (bucket, window_start) DO UPDATE SET hits = rate_counters.hits + EXCLUDED.hits
     WHERE rate_counters.hits + EXCLUDED.hits <= $4
     RETURNING hits`, [bucket, start, amount, cap],
  );
  return rows.length === 1;
}

export const geminiInputUpperBound = (system, messages) => Buffer.byteLength(system, "utf8")
  + messages.reduce((n, m) => n + Buffer.byteLength(m.content, "utf8") + 24, 64);

export async function admitGeminiQuota(db, { quota, tokens, now = Date.now() }) {
  // Sliding 60s protection via 2x admission headroom across adjacent fixed minute buckets.
  // A rolling 24h safety margin similarly spans two UTC buckets without depending on PT DST.
  for (const [key, period, amount, cap] of [
    ["rpd", DAY, 1, Math.floor(quota.rpd / 2)],
    ["rpm", MINUTE, 1, Math.floor(quota.rpm / 2)],
    ["tpm", MINUTE, tokens, Math.floor(quota.tpm / 2)],
  ]) {
    if (!await within(db, "provider:gemini:" + key, windowOf(now, period), amount, cap)) {
      return { ok: false, retryAfter: secondsLeft(now, period) };
    }
  }
  return { ok: true };
}

/** Fixed campaign, atomic across jobs and retries. Its operator-facing lease is never refunded. */
export function claimPhase6Attempt(db, provider) {
  if (provider !== "gemini" && provider !== "openai") throw new Error("unsupported smoke provider");
  // rate_counters has a rolling cleanup, so use a reserved future bucket for this finite campaign.
  return within(db, "phase6-smoke:" + provider, new Date("9999-12-31T00:00:00Z"), 1, 2);
}

/**
 * Counts one chat request against the per-subject and guest-wide request limits. Rejected
 * requests count too, so a client that keeps retrying stays limited. The token budget is not
 * checked here: it is reserved by reserveBudget() right before the provider call.
 * @returns {Promise<{ ok: true } | { ok: false, code: string, retryAfter: number }>}
 */
export async function admit(db, { subject, guest, limits, now = Date.now() }) {
  const day = windowOf(now, DAY);
  const tier = guest ? limits.guest : limits.user;
  if ((await hit(db, "m:" + subject, windowOf(now, MINUTE))) > tier.perMinute) {
    return { ok: false, code: "RATE_LIMITED", retryAfter: secondsLeft(now, MINUTE) };
  }
  if ((await hit(db, "d:" + subject, day)) > tier.perDay) {
    return { ok: false, code: "DAILY_LIMIT", retryAfter: secondsLeft(now, DAY) };
  }
  if (guest && (await hit(db, "guests:all", day)) > limits.guestGlobalPerDay) {
    return { ok: false, code: "BUDGET_EXHAUSTED", retryAfter: secondsLeft(now, DAY) };
  }
  if (Math.random() < 0.02) await db.query("DELETE FROM rate_counters WHERE window_start < $1", [new Date(now - 2 * DAY)]);
  return { ok: true };
}

/** A conservative token estimate for one call: every character of the prompt counted as half a
 *  token (Vietnamese text tokenizes denser than English), a fixed overhead, plus the full output
 *  allowance. Usage reported afterwards replaces it at settlement. */
export function estimateTokens({ system, messages, maxOutputTokens }) {
  const chars = (system?.length ?? 0) + messages.reduce((n, m) => n + m.content.length + 16, 0);
  return Math.ceil(chars / 2) + 64 + maxOutputTokens;
}

/**
 * Charges every reservation whose time ran out, in full, to the day it was made. Runs before each
 * reservation; one statement, so a reservation is expired and charged exactly once.
 */
export async function expireReservations(db) {
  // SKIP LOCKED: a reservation being settled or expired by someone else right now is left to them,
  // so concurrent callers never wait on each other here (no lock cycle) and charge it once.
  await db.query(
    `WITH candidate AS (
       SELECT id FROM chat_reservations
        WHERE status IN ('RESERVED', 'DISPATCHED') AND expires_at < now()
        ORDER BY id FOR UPDATE SKIP LOCKED
     ), expired AS (
       -- A DISPATCHED call may have been billed: charge it in full. A RESERVED one never reached
       -- the provider (dispatch needs an unexpired RESERVED row, and this statement ends that).
       UPDATE chat_reservations r SET status = 'EXPIRED',
              charged_tokens = CASE WHEN r.status = 'DISPATCHED' THEN r.tokens ELSE 0 END,
              outcome = CASE WHEN r.status = 'DISPATCHED' THEN 'EXPIRED' ELSE 'EXPIRED_UNDISPATCHED' END,
              settled_at = now()
         FROM candidate c WHERE r.id = c.id AND r.status IN ('RESERVED', 'DISPATCHED')
        RETURNING r.id, r.day, r.tokens, r.charged_tokens, r.slot
     ), per_day AS (SELECT day, sum(tokens) AS t, sum(charged_tokens) AS c, count(*) AS n FROM expired GROUP BY day),
     days AS (
       UPDATE chat_budget_days b
          SET reserved = b.reserved - p.t, used_tokens = b.used_tokens + p.c, inflight = b.inflight - p.n
         FROM per_day p WHERE b.day = p.day
        RETURNING b.day
     )
     UPDATE chat_global_slots g SET reservation_id = NULL, claimed_at = NULL
       FROM expired e WHERE g.slot = e.slot AND g.reservation_id = e.id`,
  );
}

/**
 * Reserves `tokens` of today's budget and one global in-flight slot, atomically. The UPDATE locks
 * the day row; a concurrent statement waits and re-checks the condition against the new values,
 * so the budget and the slot count can never be overrun, whatever the number of instances.
 * @returns {Promise<{ ok: true, id: string, tokens: number } | { ok: false, code: "BUDGET_EXHAUSTED" | "CAPACITY", retryAfter: number }>}
 */
export async function reserveBudget(db, { id, subject, tokens, limits, now = Date.now() }) {
  if (!Number.isInteger(tokens) || tokens <= 0) throw new Error("reservation needs a positive token amount");
  const day = dayOf(now);
  await expireReservations(db);
  await db.query("INSERT INTO chat_budget_days (day) VALUES ($1) ON CONFLICT (day) DO NOTHING", [day]);
  // One statement, three conditions, all or nothing:
  //   budget  locks this day's row (FOR UPDATE; a waiter re-reads the committed row) and checks it;
  //   slot    claims the lowest free global slot <= cap, only if the budget check passed; SKIP
  //           LOCKED lets concurrent claimers take different rows, and the outer UPDATE re-checks
  //           that the row is still free, so two reservations can never hold one slot;
  //   taken   adds the tokens to the locked day row, only if a slot was claimed;
  //   INSERT  records the reservation with its slot, only if both happened.
  // Lock order is always day row, then slot row (never waited on), so reserve cannot deadlock with
  // settle (reservation row, day row, slot row) or expire (which skips locked rows).
  const { rows } = await db.query(
    `WITH budget AS (
       SELECT day FROM chat_budget_days
        WHERE day = $1 AND used_tokens + reserved + $2 <= $3
        FOR UPDATE
     ), slot AS (
       UPDATE chat_global_slots s SET reservation_id = $5, claimed_at = now()
        WHERE s.slot = (
                SELECT slot FROM chat_global_slots
                 WHERE slot <= $4 AND reservation_id IS NULL AND EXISTS (SELECT 1 FROM budget)
                 ORDER BY slot LIMIT 1
                 FOR UPDATE SKIP LOCKED)
          AND s.reservation_id IS NULL
       RETURNING s.slot
     ), taken AS (
       UPDATE chat_budget_days d SET reserved = d.reserved + $2, inflight = d.inflight + 1
         FROM slot WHERE d.day = $1
        RETURNING d.day, slot.slot
     )
     INSERT INTO chat_reservations (id, day, subject, tokens, status, expires_at, slot)
     SELECT $5, day, $6, $2, 'RESERVED', now() + make_interval(secs => $7), slot FROM taken
     RETURNING id`,
    [day, tokens, limits.tokenBudgetPerDay, limits.globalInflight, id, subject, limits.reservationSeconds],
  );
  if (rows.length) return { ok: true, id: rows[0].id, tokens };
  const state = await db.query("SELECT used_tokens, reserved FROM chat_budget_days WHERE day = $1", [day]);
  const s = state.rows[0];
  const budgetFull = !s || Number(s.used_tokens) + Number(s.reserved) + tokens > limits.tokenBudgetPerDay;
  // A full budget waits for the next UTC day; a full set of slots frees up within seconds.
  return budgetFull
    ? { ok: false, code: "BUDGET_EXHAUSTED", retryAfter: secondsLeft(now, DAY) }
    : { ok: false, code: "CAPACITY", retryAfter: 5 };
}

/**
 * RESERVED -> DISPATCHED, the only way to obtain the right to call the provider.
 * One statement: the row must still be RESERVED, unexpired on the database clock at execution
 * (clock_timestamp), and own its global slot. The new lease starts at that same instant.
 * Row locking: a concurrent expiry skips this row while it is locked (SKIP LOCKED); if the expiry
 * committed first, this UPDATE re-reads the row, finds it no longer RESERVED, and changes nothing.
 *
 * `clock()` is the caller's monotonic clock. It is read before the statement is sent, so the
 * database confirmed at or after that instant; the lease therefore lasts at least until
 * start + DISPATCH_LEASE_MS on that clock. `callDeadline` is the latest monotonic instant by which
 * the provider call must be over (lease end minus DISPATCH_SAFETY_MS).
 * @returns {Promise<{ ok: true, callDeadline: number } | { ok: false, reason: "NOT_DISPATCHABLE" | "AUTHORIZATION_TOO_SLOW", dispatched: boolean }>}
 */
export async function authorizeDispatch(db, { id, clock = () => performance.now() }) {
  const start = clock();
  const { rows } = await db.query(
    `UPDATE chat_reservations r
        SET status = 'DISPATCHED', dispatched_at = clock_timestamp(),
            expires_at = clock_timestamp() + make_interval(secs => $2)
      WHERE r.id = $1 AND r.status = 'RESERVED' AND r.expires_at > clock_timestamp()
        AND EXISTS (SELECT 1 FROM chat_global_slots g WHERE g.slot = r.slot AND g.reservation_id = r.id)
      RETURNING r.id`,
    [id, DISPATCH_LEASE_MS / 1000],
  );
  if (rows.length !== 1) return { ok: false, reason: "NOT_DISPATCHABLE", dispatched: false };
  const callDeadline = start + DISPATCH_LEASE_MS - DISPATCH_SAFETY_MS;
  if (callDeadline - clock() < PROVIDER_DEADLINE_MS) return { ok: false, reason: "AUTHORIZATION_TOO_SLOW", dispatched: true };
  return { ok: true, callDeadline };
}

/** Provider outcomes that Google rejects before any generation: only the prompt estimate is
 *  charged. Everything else (timeout, 5xx, empty, blocked, unknown) is charged the full reservation,
 *  because the provider may already have billed it. */
const REJECTED_BEFORE_GENERATION = new Set(["PROVIDER_AUTH", "PROVIDER_RATE_LIMITED", "PROVIDER_NOT_CONFIGURED", "PROVIDER_QUOTA_EXHAUSTED"]);

/** The charge for one finished call; never zero. */
export function chargeFor({ reserved, inputEstimate, outcome, usedTokens }) {
  if (outcome === "SUCCESS") return Number.isInteger(usedTokens) && usedTokens > 0 ? usedTokens : reserved;
  return REJECTED_BEFORE_GENERATION.has(outcome) ? Math.max(1, inputEstimate) : reserved;
}

/**
 * Settles an open reservation: releases what was held and charges `charged` tokens. Throws when
 * the database refuses; the reservation then stays open and is charged in full when it expires.
 * Returns false when the reservation was no longer open (it had already expired and been charged).
 */
export async function settleBudget(db, { id, charged, outcome }) {
  if (!Number.isInteger(charged) || charged < 0) throw new Error("invalid charge");
  // The reservation's own transition gates everything: only the call that moves it from RESERVED
  // charges its day (the day fixed at reservation, not today) and frees its slot. A repeated or
  // late settlement, or one racing expiry, finds no RESERVED row and changes nothing.
  const { rows } = await db.query(
    `WITH done AS (
       UPDATE chat_reservations SET status = 'SETTLED', charged_tokens = $2, outcome = $3, settled_at = now()
        WHERE id = $1 AND status IN ('RESERVED', 'DISPATCHED')
        RETURNING day, tokens, slot
     ), days AS (
       UPDATE chat_budget_days b
          SET reserved = b.reserved - d.tokens, used_tokens = b.used_tokens + $2, inflight = b.inflight - 1
         FROM done d WHERE b.day = d.day
        RETURNING b.day
     ), freed AS (
       UPDATE chat_global_slots g SET reservation_id = NULL, claimed_at = NULL
         FROM done d WHERE g.slot = d.slot AND g.reservation_id = $1
        RETURNING g.slot
     )
     SELECT (SELECT count(*) FROM days)::int AS days, (SELECT count(*) FROM freed)::int AS slots`,
    [id, charged, outcome],
  );
  return rows[0].days === 1;
}

/** One request at a time per subject. Returns a lease ID, or null while another one is running. */
export async function acquireLease(db, subject, leaseId, seconds) {
  const { rows } = await db.query(
    `INSERT INTO chat_leases (subject, lease_id, expires_at) VALUES ($1, $2, now() + make_interval(secs => $3))
     ON CONFLICT (subject) DO UPDATE SET lease_id = EXCLUDED.lease_id, expires_at = EXCLUDED.expires_at
       WHERE chat_leases.expires_at < now()
     RETURNING lease_id`,
    [subject, leaseId, seconds],
  );
  return rows.length ? rows[0].lease_id : null;
}

export async function releaseLease(db, subject, leaseId) {
  await db.query("DELETE FROM chat_leases WHERE subject = $1 AND lease_id = $2", [subject, leaseId]);
}
