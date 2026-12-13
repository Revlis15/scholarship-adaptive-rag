// Account data of ScholarLens v1.2. Server-only. Every function takes the internal user ID that the
// caller resolved from the server session (lib/server/viewer.ts) — never an ID sent by a browser —
// and every statement is scoped by it, so one account can never read or change another's rows.
// `db` is anything with pg's `query(text, params) -> { rows }` (a pg.Pool in production).

export const LIMITS = Object.freeze({
  savedPerUser: 200,
  threadsPerUser: 200,
  messagesPerThread: 200,
  titleChars: 80,
});

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const isUuid = (v) => typeof v === "string" && UUID.test(v);

/** Creates or refreshes the account of a verified Google identity. Returns the internal user ID. */
export async function upsertGoogleUser(db, { sub, email, name, avatarUrl }) {
  if (typeof sub !== "string" || !sub || typeof email !== "string" || !email) throw new Error("google identity incomplete");
  const { rows } = await db.query(
    `INSERT INTO users (google_sub, email, name, avatar_url) VALUES ($1, $2, $3, $4)
     ON CONFLICT (google_sub) DO UPDATE
       SET email = EXCLUDED.email, name = EXCLUDED.name, avatar_url = EXCLUDED.avatar_url, updated_at = now()
     RETURNING id`,
    [sub, email.trim().toLowerCase(), name ?? null, avatarUrl ?? null],
  );
  return rows[0].id;
}

/** The account a session points at, or null when it was deleted since the session was issued. */
export async function findUser(db, userId, googleSub) {
  if (!isUuid(userId)) return null;
  const { rows } = await db.query(
    "SELECT id, email, name, avatar_url FROM users WHERE id = $1 AND google_sub = $2",
    [userId, googleSub],
  );
  return rows[0] ?? null;
}

/** Deletes the account; saved programmes, threads and messages go with it (ON DELETE CASCADE). */
export async function deleteUser(db, userId) {
  const { rows } = await db.query("DELETE FROM users WHERE id = $1 RETURNING id", [userId]);
  return rows.length === 1;
}

/* Saved programmes */
export async function listSaved(db, userId) {
  const { rows } = await db.query(
    "SELECT programme_id, cycle_id, saved_at FROM saved_programmes WHERE user_id = $1 ORDER BY saved_at DESC",
    [userId],
  );
  return rows.map((r) => ({ programmeId: r.programme_id, cycleId: r.cycle_id, savedAt: new Date(r.saved_at).toISOString() }));
}

/** Returns false when the account already holds the maximum number of saved programmes. */
export async function saveProgramme(db, userId, programmeId, cycleId) {
  const { rows } = await db.query(
    `INSERT INTO saved_programmes (user_id, programme_id, cycle_id)
     SELECT $1, $2, $3 WHERE (SELECT count(*) FROM saved_programmes WHERE user_id = $1) < $4
     ON CONFLICT (user_id, programme_id) DO UPDATE SET cycle_id = EXCLUDED.cycle_id
     RETURNING programme_id`,
    [userId, programmeId, cycleId ?? null, LIMITS.savedPerUser],
  );
  return rows.length === 1;
}

export async function unsaveProgramme(db, userId, programmeId) {
  await db.query("DELETE FROM saved_programmes WHERE user_id = $1 AND programme_id = $2", [userId, programmeId]);
}

/* Chat history */
export function titleOf(text) {
  const t = String(text).replace(/\s+/g, " ").trim();
  return t.length > LIMITS.titleChars ? t.slice(0, LIMITS.titleChars - 1) + "…" : t;
}

export async function listThreads(db, userId) {
  const { rows } = await db.query(
    "SELECT id, title, created_at, updated_at FROM chat_threads WHERE user_id = $1 ORDER BY updated_at DESC LIMIT $2",
    [userId, LIMITS.threadsPerUser],
  );
  return rows.map((r) => ({ id: r.id, title: r.title, createdAt: new Date(r.created_at).toISOString(), updatedAt: new Date(r.updated_at).toISOString() }));
}

/** A thread with its messages, only when it belongs to the user; otherwise null (same as missing). */
export async function getThread(db, userId, threadId) {
  if (!isUuid(threadId)) return null;
  const t = await db.query("SELECT id, title, created_at, updated_at FROM chat_threads WHERE id = $1 AND user_id = $2", [threadId, userId]);
  if (!t.rows.length) return null;
  const m = await db.query(
    "SELECT id, role, content, provider, metadata, created_at FROM chat_messages WHERE thread_id = $1 ORDER BY created_at, id LIMIT $2",
    [threadId, LIMITS.messagesPerThread],
  );
  const r = t.rows[0];
  return {
    id: r.id, title: r.title, createdAt: new Date(r.created_at).toISOString(), updatedAt: new Date(r.updated_at).toISOString(),
    messages: m.rows.map((x) => ({ id: x.id, role: x.role, content: x.content, provider: x.provider, metadata: x.metadata ?? {}, createdAt: new Date(x.created_at).toISOString() })),
  };
}

export async function createThread(db, userId, firstQuestion) {
  const { rows } = await db.query("INSERT INTO chat_threads (user_id, title) VALUES ($1, $2) RETURNING id", [userId, titleOf(firstQuestion)]);
  // Keep the newest threads only: an account cannot grow without bound.
  await db.query(
    `DELETE FROM chat_threads WHERE user_id = $1 AND id NOT IN
       (SELECT id FROM chat_threads WHERE user_id = $1 ORDER BY updated_at DESC LIMIT $2)`,
    [userId, LIMITS.threadsPerUser],
  );
  return rows[0].id;
}

// Persist after inference. Lock before counting so a waiting writer sees the committed
// pair in its next READ COMMITTED statement. now() alone ties both rows in a transaction.
export async function saveTurn(pool, userId, existingId, question, answer) {
  const db = await pool.connect();
  let discard = false;
  try {
    await db.query("BEGIN ISOLATION LEVEL READ COMMITTED");
    const id = existingId ?? await createThread(db, userId, question.content);
    const owner = await db.query(
      "SELECT id FROM chat_threads WHERE id = $1 AND user_id = $2 FOR UPDATE", [id, userId],
    );
    if (!owner.rows.length) throw new Error("thread unavailable");
    const inserted = await db.query(
      `WITH history AS (
         SELECT greatest(clock_timestamp(), max(created_at) + interval '1 microsecond') AS stamp
         FROM chat_messages WHERE thread_id = $1
         HAVING count(*) + 2 <= $7
       )
       INSERT INTO chat_messages (thread_id, role, content, provider, metadata, created_at)
       SELECT $1::uuid, 'user', $2, NULL::text, $3::jsonb, stamp FROM history
       UNION ALL
       SELECT $1::uuid, 'assistant', $4, $5, $6::jsonb, stamp + interval '1 microsecond' FROM history
       RETURNING created_at`,
      [id, question.content, JSON.stringify(question.metadata), answer.content, answer.provider,
       JSON.stringify(answer.metadata), LIMITS.messagesPerThread],
    );
    if (inserted.rows.length !== 2) throw new Error("thread full");
    await db.query("UPDATE chat_threads SET updated_at = clock_timestamp() WHERE id = $1 AND user_id = $2", [id, userId]);
    await db.query("COMMIT");
    return id;
  } catch (error) {
    try { await db.query("ROLLBACK"); } catch { discard = true; }
    throw error;
  } finally {
    db.release(discard);
  }
}

/** Appends one message to a thread the user owns. Returns false when the thread is not the user's or is full. */
export async function appendMessage(db, userId, threadId, { role, content, provider = null, metadata = {} }) {
  const { rows } = await db.query(
    `INSERT INTO chat_messages (thread_id, role, content, provider, metadata)
     SELECT t.id, $3, $4, $5, $6::jsonb FROM chat_threads t
      WHERE t.id = $1 AND t.user_id = $2
        AND (SELECT count(*) FROM chat_messages WHERE thread_id = t.id) < $7
     RETURNING id`,
    [threadId, userId, role, content, provider, JSON.stringify(metadata), LIMITS.messagesPerThread],
  );
  if (!rows.length) return null;
  await db.query("UPDATE chat_threads SET updated_at = now() WHERE id = $1 AND user_id = $2", [threadId, userId]);
  return rows[0].id;
}

export async function deleteThread(db, userId, threadId) {
  if (!isUuid(threadId)) return false;
  const { rows } = await db.query("DELETE FROM chat_threads WHERE id = $1 AND user_id = $2 RETURNING id", [threadId, userId]);
  return rows.length === 1;
}

export async function deleteAllThreads(db, userId) {
  const { rows } = await db.query("DELETE FROM chat_threads WHERE user_id = $1 RETURNING id", [userId]);
  return rows.length;
}
