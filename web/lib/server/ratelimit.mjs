// Abuse protection for the public Chat API, kept in Postgres so every Netlify Function instance
// shares it (an in-memory counter would reset on each cold start and differ per instance).
// Buckets hold a keyed hash or a global name; a raw IP address or email is never stored.
import { createHmac } from "node:crypto";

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
    /** Gemini tokens (prompt + output, as reported by the API) for everybody, per UTC day. */
    tokenBudgetPerDay: int(env.CHAT_DAILY_TOKEN_BUDGET, 400_000),
    leaseSeconds: int(env.CHAT_LEASE_SECONDS, 45),
  });
}

/** The client address as Netlify's edge reports it. A client cannot set x-nf-client-connection-ip
 *  on Netlify; elsewhere the last X-Forwarded-For hop is the one the nearest proxy added. */
export function clientIp(headers) {
  const nf = headers.get("x-nf-client-connection-ip");
  if (nf && nf.trim()) return nf.trim();
  const xff = (headers.get("x-forwarded-for") ?? "").split(",").map((s) => s.trim()).filter(Boolean);
  return xff.length ? xff[xff.length - 1] : "unknown";
}

/** The rate-limit subject: the internal account ID, or a keyed hash of the guest's address. */
export function subjectKey({ userId, ip, secret }) {
  if (userId) return "u:" + userId;
  if (!secret || Buffer.byteLength(secret, "utf8") < 32) throw new Error("rate-limit secret missing");
  return "g:" + createHmac("sha256", secret).update("scholarlens-rate-limit|" + ip).digest("base64url").slice(0, 32);
}

const MINUTE = 60_000, DAY = 86_400_000;
const windowOf = (now, size) => new Date(Math.floor(now / size) * size);
const secondsLeft = (now, size) => Math.max(1, Math.ceil((size - (now % size)) / 1000));

async function hit(db, bucket, start, by = 1) {
  const { rows } = await db.query(
    `INSERT INTO rate_counters (bucket, window_start, hits) VALUES ($1, $2, $3)
     ON CONFLICT (bucket, window_start) DO UPDATE SET hits = rate_counters.hits + EXCLUDED.hits
     RETURNING hits`,
    [bucket, start, by],
  );
  return rows[0].hits;
}

async function read(db, bucket, start) {
  const { rows } = await db.query("SELECT hits FROM rate_counters WHERE bucket = $1 AND window_start = $2", [bucket, start]);
  return rows[0]?.hits ?? 0;
}

/**
 * Counts one chat request and decides whether it may run. Rejected requests count too, so a
 * client that keeps retrying stays limited.
 * @returns {Promise<{ ok: true } | { ok: false, code: string, retryAfter: number }>}
 */
export async function admit(db, { subject, guest, limits, now = Date.now() }) {
  const day = windowOf(now, DAY);
  if ((await read(db, "tokens:all", day)) >= limits.tokenBudgetPerDay) {
    return { ok: false, code: "BUDGET_EXHAUSTED", retryAfter: secondsLeft(now, DAY) };
  }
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

/** Adds the tokens a provider reported to today's shared budget. */
export async function recordTokens(db, tokens, now = Date.now()) {
  const n = Number.isInteger(tokens) && tokens > 0 ? tokens : 0;
  if (n) await hit(db, "tokens:all", windowOf(now, DAY), n);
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
