// Phase 7B/7C functional test of a running ScholarLens web service with the SYNTHETIC dev profile.
// Present only in images built with SARAG_CONTENT_PROFILE=dev-synthetic (select-content-profile.mjs
// removes it from every other build). Run as a Cloud Run Job, or locally against `next start`:
//   PHASE7_BASE=<web URL> SARAG_DATABASE_URL=... NEXTAUTH_SECRET=... node scripts/phase7-functional.mjs
//   (PHASE7_ORIGIN=<NEXTAUTH_URL> when it differs from PHASE7_BASE, e.g. a local http run)
// Optional: PHASE7_IAM=1 (send a Cloud Run ID token for PHASE7_BASE from the metadata server),
//           PHASE7_ASK=1 (Phase 7C: /api/ask through the BFF to the private API),
//           PHASE7_BUDGET=1 (last: exhaust the shared daily token budget of this database),
//           PHASE8_RAG=1 (the web runs CHAT_PROVIDER=rag: chat checks go through FastAPI).
// Test accounts are synthetic (sub phase7-synthetic-*, e-mail *@example.invalid), created in the
// synthetic database only, and deleted at the end. Session cookies are minted in memory with the
// service's NEXTAUTH_SECRET and never printed. Output: one JSON line per check (codes and counts).
import { randomUUID } from "node:crypto";
import { encode } from "next-auth/jwt";
import pg from "pg";
import { idTokenFor } from "../lib/server/gcp-id-token.mjs";

const env = process.env;
const BASE = (env.PHASE7_BASE ?? "").replace(/\/$/, "");
// The site origin (NEXTAUTH_URL): equal to BASE on Cloud Run; a local run may reach the server over
// http on loopback while the app is configured with an https site URL, as the e2e tests do.
const ORIGIN = (env.PHASE7_ORIGIN ?? BASE).replace(/\/$/, "");
const SECURE = ORIGIN.startsWith("https://");
const COOKIE = (SECURE ? "__Secure-" : "") + "next-auth.session-token";
const PREFIX = "phase7-synthetic-";
const results = [];
const db = new pg.Client({ connectionString: env.SARAG_DATABASE_URL, statement_timeout: 10_000, connectionTimeoutMillis: 5000 });

function record(test, pass, detail = {}) {
  results.push({ test, pass });
  console.log(JSON.stringify({ event: "phase7_check", test, pass, ...detail }));
}

let iamToken = null;
async function http(path, { method = "GET", body, cookie, origin = ORIGIN, headers = {} } = {}) {
  if (env.PHASE7_IAM === "1") iamToken = await idTokenFor(BASE);
  const h = { ...headers };
  if (iamToken) h["X-Serverless-Authorization"] = `Bearer ${iamToken}`;
  if (cookie) h.Cookie = `${COOKIE}=${cookie}`;
  if (body !== undefined) { h["Content-Type"] = "application/json"; h.Origin = origin; }
  else if (method !== "GET") h.Origin = origin;
  const started = performance.now();
  const res = await fetch(BASE + path, { method, headers: h, body: body === undefined ? undefined : JSON.stringify(body), redirect: "manual", signal: AbortSignal.timeout(45_000) });
  const text = await res.text();
  let json = null;
  try { json = JSON.parse(text); } catch { /* HTML */ }
  return { status: res.status, json, text, retryAfter: res.headers.get("retry-after"), ms: Math.round(performance.now() - started) };
}

async function makeUser(n) {
  const sub = `${PREFIX}${n}`, email = `syn-tester-${n}@example.invalid`, name = `[SYNTHETIC] Tester ${n}`;
  const { rows } = await db.query(
    `INSERT INTO users (google_sub, email, name, avatar_url) VALUES ($1, $2, $3, NULL)
     ON CONFLICT (google_sub) DO UPDATE SET updated_at = now() RETURNING id`, [sub, email, name]);
  const uid = rows[0].id;
  const cookie = await encode({ token: { sub, uid, gsub: sub, email, name, picture: null }, secret: env.NEXTAUTH_SECRET, maxAge: 3600 });
  return { n, uid, sub, email, cookie };
}

const chat = (message, opts = {}) => http("/api/chat", { method: "POST", body: { message, ...(opts.extra ?? {}) }, cookie: opts.cookie });
const RAG = env.PHASE8_RAG === "1";
const cited = (r) => (r.json?.rag?.citations ?? []).map((c) => c.anchor?.source_variant_id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  if (!BASE || !env.SARAG_DATABASE_URL || !env.NEXTAUTH_SECRET) throw new Error("PHASE7_BASE, SARAG_DATABASE_URL and NEXTAUTH_SECRET are required");
  await db.connect();
  const { rows: [{ dbname }] } = await db.query("SELECT current_database() AS dbname");
  // Never write test accounts into a database that is not a synthetic or test one.
  if (!/synth|test/i.test(dbname)) throw new Error("refusing: not a synthetic or test database");

  // 1. Guest: the synthetic catalogue, no unpublished record, no HUST record, link policy.
  const home = await http("/");
  const h = home.text;
  record("guest_home", home.status === 200 && h.includes("[SYNTHETIC] Aurora Exchange Lab") && h.includes("SYN-RES-LANTERN"), { status: home.status, ms: home.ms });
  record("guest_no_unpublished", !/SYN-DOC-MERIDIAN-DRAFT|SYN-DOC-LANTERN-OLD|Zephyr|Obsidian|SYN-ISS-001/.test(h));
  record("guest_no_hust_records", !/HUST-0\d\d|DOC-0\d\d|HUST-R3-META/.test(h));
  record("link_policy", h.includes("example.org/scholarlens-synthetic/aurora-exchange-lab") && !h.includes("example.org/scholarlens-synthetic/boreal-semester-bridge"));
  const providers = await http("/api/auth/providers");
  record("auth_google_provider", providers.status === 200 && providers.json?.google?.id === "google");

  // 2. Accounts and sessions (synthetic users; same upsert key as Google sign-in: google_sub).
  const [u1, u2, u3, u4, u5] = [await makeUser(1), await makeUser(2), await makeUser(3), await makeUser(4), await makeUser(5)];
  const again = await makeUser(1);
  const { rows: [{ n: dup }] } = await db.query("SELECT count(*)::int AS n FROM users WHERE google_sub = $1", [u1.sub]);
  record("relogin_no_duplicate", again.uid === u1.uid && dup === 1);
  const signedIn = await http("/", { cookie: u1.cookie });
  record("session_viewer", signedIn.status === 200 && signedIn.text.includes("Tài khoản: [SYNTHETIC] Tester 1") && !signedIn.text.includes("Quản trị"));
  const badCookie = await http("/", { cookie: u1.cookie.slice(0, -4) + "AAAA" });
  record("tampered_session_is_guest", badCookie.status === 200 && !badCookie.text.includes("Tài khoản: [SYNTHETIC]"));

  // 3. Saved programmes.
  const guestSaved = await http("/api/saved");
  const save = await http("/api/saved", { method: "POST", body: { programmeId: "SYN-EX-AURORA", cycleId: "SYN-CY-AURORA-2027" }, cookie: u1.cookie });
  const unknown = await http("/api/saved", { method: "POST", body: { programmeId: "SYN-UNKNOWN-001" }, cookie: u1.cookie });
  const list = await http("/api/saved", { cookie: u1.cookie });
  const unsave = await http("/api/saved", { method: "DELETE", body: { programmeId: "SYN-EX-AURORA" }, cookie: u1.cookie });
  record("saved_guest_401", guestSaved.status === 401);
  record("saved_add_list_remove", save.status === 200 && list.json?.saved?.some((s) => s.programmeId === "SYN-EX-AURORA") && unsave.status === 200 && unsave.json?.saved?.length === 0, { add: save.status, remove: unsave.status });
  record("saved_unknown_422", unknown.status === 422);
  await http("/api/saved", { method: "POST", body: { programmeId: "SYN-RES-LANTERN" }, cookie: u1.cookie }); // kept for the account deletion check

  // 4. Chat through the real /api/chat path: synthetic-double, or (PHASE8_RAG=1, CHAT_PROVIDER=rag)
  //    the unified path BFF -> FastAPI /api/v1/answer -> retrieval -> context -> LLMPort -> citations.
  const g = await chat(RAG ? "Aurora Exchange Lab là chương trình gì?" : "Xin chào, có những chương trình nào?");
  record("chat_guest", g.status === 200 && g.json?.provider === (RAG ? "adaptive-rag" : "synthetic-double") && g.json.labels?.includes("TEST_DOUBLE") && g.json.threadId === null, { status: g.status, ms: g.ms });
  const scoped = await chat(RAG ? "Hạn nộp hồ sơ Meridian là ngày nào?" : "Hạn nộp hồ sơ là khi nào?", { cookie: u1.cookie, extra: { programmeId: "SYN-EX-AURORA", cycleId: "SYN-CY-AURORA-2027" } });
  const tid = scoped.json?.threadId;
  const scopedOk = RAG
    ? scoped.json?.rag?.action === "ANSWER" && scoped.json.answer.includes("20/01/2027") && cited(scoped).includes("SYN-DOC-MERIDIAN-GUIDE")
    : scoped.json?.answer?.includes("Aurora Exchange Lab");
  record("chat_user_saved", scoped.status === 200 && scoped.json?.saved === true && typeof tid === "string" && scopedOk, { status: scoped.status, ms: scoped.ms, ...(RAG ? { cited: cited(scoped), diagnostics: scoped.json?.rag?.diagnostics } : {}) });
  const follow = await chat(RAG ? "Hạn nộp hồ sơ Aurora là khi nào?" : "Còn hồ sơ cần gì?", { cookie: u1.cookie, extra: { threadId: tid, programmeId: "SYN-EX-AURORA" } });
  const threads = await http("/api/threads", { cookie: u1.cookie });
  const thread = await http(`/api/threads/${tid}`, { cookie: u1.cookie });
  const stored = thread.json?.thread?.messages ?? [];
  record("history_list_open", follow.status === 200 && follow.json?.threadId === tid && threads.json?.threads?.some((t) => t.id === tid) && stored.length === 4 &&
    (!RAG || stored[1]?.sources?.some((s) => s.label.startsWith("E"))), { messages: stored.length });
  const other = await http(`/api/threads/${tid}`, { cookie: u2.cookie });
  record("history_isolated", other.status === 404);
  const del = await http(`/api/threads/${tid}`, { method: "DELETE", cookie: u1.cookie });
  const gone = await http(`/api/threads/${tid}`, { cookie: u1.cookie });
  record("history_delete", del.status === 200 && gone.status === 404);
  const csrf = await http("/api/chat", { method: "POST", body: { message: "x" }, origin: "https://evil.example" });
  const field = await chat("x", { extra: { model: "other" } });
  record("chat_csrf_and_schema", csrf.status === 403 && field.status === 422, { csrf: csrf.status, field: field.status });

  // 5. Rate limit (CHAT_USER_PER_MINUTE on the test revision).
  const perMinute = Number(env.PHASE7_USER_PER_MINUTE ?? 4);
  const burst = [];
  for (let i = 0; i <= perMinute; i++) burst.push(await chat(`Câu hỏi nhanh số ${i + 1}`, { cookie: u2.cookie }));
  const last = burst.at(-1);
  record("rate_limit_user", burst.slice(0, perMinute).every((r) => r.status === 200) && last.status === 429 && last.json?.error?.code === "RATE_LIMITED" && Number(last.retryAfter) > 0, { codes: burst.map((r) => r.status) });

  if (RAG) {
    // 6-7 (RAG). The test-double markers are not available through the API; instead: grounding,
    // unpublished sources, and settlement from the usage the API reported (one reservation per chat).
    const none = await chat("Xyzzy qwerty plugh?", { cookie: u5.cookie });
    record("rag_abstain", none.status === 200 && none.json?.rag?.action === "ABSTAIN" && none.json.rag.citations.length === 0, { reason: none.json?.rag?.reason_code ?? none.json?.error?.code });
    const pend = await chat("Trợ cấp đặc biệt Zephyr là bao nhiêu?", { cookie: u5.cookie });
    record("rag_pending_not_cited", pend.status === 200 && !(pend.json?.answer ?? "").includes("9.999") && !cited(pend).some((d) => ["SYN-DOC-MERIDIAN-DRAFT", "SYN-DOC-LANTERN-OLD"].includes(d)), { action: pend.json?.rag?.action, cited: cited(pend) });
    const multi = await chat("Hạn nộp hồ sơ Aurora và hạn nộp hồ sơ Lantern là khi nào?", { cookie: u5.cookie });
    record("rag_multi_source", multi.status === 200 && multi.json?.rag?.action === "ANSWER" && multi.json.rag.citations.every((c) => c.anchor?.locator?.kind === "html"), { cited: cited(multi) });
    const { rows: res } = await db.query("SELECT status, outcome, tokens::int, charged_tokens::int AS charged FROM chat_reservations WHERE subject = $1 ORDER BY created_at", ["u:" + u5.uid]);
    const usage = multi.json?.rag?.usage;
    const lastRes = res.at(-1);
    record("rag_settled_from_usage", res.length === 3 && res.every((r) => r.status === "SETTLED" && r.outcome === "SUCCESS") && lastRes.charged === usage?.input_tokens + usage?.output_tokens && lastRes.charged < lastRes.tokens && res[0].charged >= 1,
      { reservations: res.length, reserved: lastRes?.tokens, charged: lastRes?.charged, usage });
  } else {
  // 6. Concurrency (CHAT_GLOBAL_INFLIGHT=2): two held slots, a third subject gets CAPACITY, the same subject gets BUSY.
  const holdA = chat("[[hold:8000]] giữ chỗ A", { cookie: u3.cookie });
  const holdB = chat("[[hold:8000]] giữ chỗ B", { cookie: u4.cookie });
  await sleep(2500);
  const third = await chat("Câu hỏi thứ ba khi hết chỗ");
  const same = await chat("Câu hỏi trùng người dùng", { cookie: u3.cookie });
  const [a, b] = await Promise.all([holdA, holdB]);
  record("capacity_and_busy", a.status === 200 && b.status === 200 && third.status === 503 && third.json?.error?.code === "CAPACITY" && Number(third.retryAfter) > 0 && same.status === 429 && same.json?.error?.code === "BUSY",
    { held: [a.status, b.status], third: third.json?.error?.code ?? third.status, same: same.json?.error?.code ?? same.status, heldMs: [a.ms, b.ms] });

  // 7. Provider failure paths: timeout (usage unknown -> conservative charge) and error.
  const timeout = await chat("[[timeout]] mô phỏng quá thời gian", { cookie: u5.cookie });
  const { rows: [tres] } = await db.query("SELECT status, tokens::int, charged_tokens::int AS charged, outcome FROM chat_reservations WHERE subject = $1 ORDER BY created_at DESC LIMIT 1", ["u:" + u5.uid]);
  record("provider_timeout_settled", timeout.status === 504 && timeout.json?.error?.code === "PROVIDER_TIMEOUT" && tres?.status === "SETTLED" && tres.outcome === "PROVIDER_TIMEOUT" && tres.charged > 0, { reservation: tres });
  await sleep(1000);
  const error = await chat("[[error]] mô phỏng lỗi", { cookie: u5.cookie });
  record("provider_error", error.status === 502 && error.json?.error?.code === "PROVIDER_ERROR");
  }

  // 8. Phase 7C: /api/ask through the BFF to the private FastAPI (IAM + BFF assertion), Postgres index.
  if (env.PHASE7_ASK === "1") {
    const ask = (query, cookie) => http("/api/ask", { method: "POST", body: { query }, cookie });
    const cases = [
      ["ask_by_name", "Aurora Exchange Lab là chương trình gì?", { action: "ANSWER", docs: ["SYN-DOC-AURORA-CALL"] }],
      ["ask_deadline", "Hạn nộp hồ sơ Meridian là ngày nào?", { action: "ANSWER", docs: ["SYN-DOC-MERIDIAN-GUIDE"], text: "20/01/2027" }],
      ["ask_multi_source", "Hạn nộp hồ sơ Aurora và hạn nộp hồ sơ Lantern là khi nào?", { action: "ANSWER", docs: ["SYN-DOC-AURORA-CALL", "SYN-DOC-LANTERN-CALL"] }],
      ["ask_pending_not_retrieved", "Trợ cấp đặc biệt Zephyr là bao nhiêu?", { action: "ABSTAIN" }],
      ["ask_rejected_not_retrieved", "Chứng nhận Obsidian hạng 7 là gì?", { action: "ABSTAIN" }],
      ["ask_no_evidence", "Học bổng chính phủ Atlantis toàn phần năm 2030?", { action: "ABSTAIN" }],
    ];
    for (const [name, query, want] of cases) {
      const r = await ask(query, u1.cookie);
      const cites = (r.json?.citations ?? []).map((c) => c.anchor?.source_variant_id);
      const locOk = (r.json?.citations ?? []).every((c) => c.anchor?.locator?.kind === "html" && typeof c.anchor.locator.capture_ref === "string" && c.anchor.locator.capture_ref.length > 0);
      const pass = r.status === 200 && r.json?.action === want.action &&
        (want.docs ?? []).every((d) => cites.includes(d)) &&
        cites.every((d) => !["SYN-DOC-MERIDIAN-DRAFT", "SYN-DOC-LANTERN-OLD"].includes(d)) &&
        (!want.text || (r.json?.answer ?? "").includes(want.text)) && (want.action !== "ANSWER" || locOk) &&
        ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"].every((l) => r.json?.labels?.includes(l));
      record(name, pass, { status: r.status, action: r.json?.action ?? r.json?.error?.code, reason: r.json?.reason_code ?? null, cited: cites, ms: r.ms, diagnostics: r.json?.diagnostics ?? null });
    }
    const notInvited = await ask("Aurora Exchange Lab?", u2.cookie);
    const guestAsk = await ask("Aurora Exchange Lab?");
    record("ask_invite_only", notInvited.status === 401 && guestAsk.status === 401);
  }

  // 9. Account deletion (DELETE /api/account) removes the account and its data.
  const wrong = await http("/api/account", { method: "DELETE", body: { confirm: "yes" }, cookie: u1.cookie });
  const removed = await http("/api/account", { method: "DELETE", body: { confirm: "DELETE" }, cookie: u1.cookie });
  const { rows: [left] } = await db.query(
    `SELECT (SELECT count(*)::int FROM users WHERE id = $1) AS users,
            (SELECT count(*)::int FROM saved_programmes WHERE user_id = $1) AS saved,
            (SELECT count(*)::int FROM chat_threads WHERE user_id = $1) AS threads`, [u1.uid]);
  const after = await http("/", { cookie: u1.cookie });
  record("account_delete", wrong.status === 422 && removed.status === 200 && left.users === 0 && left.saved === 0 && left.threads === 0 && !after.text.includes("Tài khoản: [SYNTHETIC]"), { left });

  // 10. Shared daily token budget (optional, last: it closes chat for the rest of the UTC day).
  if (env.PHASE7_BUDGET === "1") {
    let hit = null;
    const codes = [];
    for (let i = 6; i < 16 && !hit; i++) {
      const u = await makeUser(i);
      for (let j = 0; j < perMinute && !hit; j++) {
        const r = await chat(`Câu hỏi ngân sách ${i}.${j}`, { cookie: u.cookie });
        codes.push(r.json?.error?.code ?? r.status);
        if (r.json?.error?.code === "BUDGET_EXHAUSTED") hit = r;
      }
    }
    record("budget_exhausted", hit !== null && hit.status === 429 && Number(hit.retryAfter) > 0, { requests: codes.length, codes: [...new Set(codes)] });
  }

  // 11. Nothing left held.
  await sleep(1500);
  const { rows: [open] } = await db.query(
    `SELECT (SELECT count(*)::int FROM chat_reservations WHERE status = 'RESERVED') AS reservations,
            (SELECT count(*)::int FROM chat_global_slots WHERE reservation_id IS NOT NULL) AS slots,
            (SELECT count(*)::int FROM chat_leases WHERE expires_at > now()) AS leases`);
  record("nothing_held", open.reservations === 0 && open.slots === 0 && open.leases === 0, { open });
}

try {
  await main();
} catch (error) {
  record("harness", false, { error: String(error?.message ?? error).slice(0, 160) });
} finally {
  try {
    const { rowCount } = await db.query("DELETE FROM users WHERE google_sub LIKE $1", [PREFIX + "%"]);
    console.log(JSON.stringify({ event: "phase7_cleanup", testUsersDeleted: rowCount }));
  } catch { /* not connected */ }
  await db.end().catch(() => {});
  const failed = results.filter((r) => !r.pass).map((r) => r.test);
  console.log(JSON.stringify({ event: "phase7_summary", checks: results.length, failed }));
  process.exitCode = failed.length ? 1 : 0;
}
