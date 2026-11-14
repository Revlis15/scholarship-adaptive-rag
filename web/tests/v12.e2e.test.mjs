// v1.2 end-to-end tests on the production build (`next start`), with a real Postgres-compatible
// database (Netlify's local engine, the deploy's own migrations) and a local fake of the Gemini
// REST API. No real Google login, Gemini key or quota is used.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { encode } from "next-auth/jwt";
import { startDb } from "./v12-db.mjs";
import { FAKE_KEY, startFakeGemini } from "./fake-gemini.mjs";
import { projectSnapshot, publicProjection } from "../lib/r3/metadata.mjs";
import { upsertGoogleUser } from "../lib/server/store.mjs";

const require = createRequire(import.meta.url);
const NEXT_BIN = require.resolve("next/dist/bin/next");
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const SITE = "https://scholarlens.example";
const SECRET = "test-only-" + "nextauth-secret-0123456789abcdef";
const COOKIE = "__Secure-next-auth.session-token";
const ADMIN_SENTINELS = ["ISS-002", "10.04.2025", "15th of April", "12510641a9ae", "DATE_ANOMALY"];
const MODEL = "gemini-3.5-flash-lite";

let db, gemini, app, noStore;
const users = {};
let ipSeq = 0;
const nextIp = () => `198.51.100.${++ipSeq}`;

const read = (p) => JSON.parse(fs.readFileSync(path.join(WEB_DIR, p), "utf8"));
const data = read("content/hust_r3/data.json");
const learner = projectSnapshot({ data, overlay: read("content/hust_r3/overlay.json"), schema: read("content/hust_r3/schema.json"), audience: "learner" });
const pub = publicProjection(learner);

function env(extra) {
  const e = {
    ...process.env, NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1",
    NEXTAUTH_URL: SITE, NEXTAUTH_SECRET: SECRET, GOOGLE_CLIENT_ID: "test-client-id", GOOGLE_CLIENT_SECRET: "test-client-secret",
    SARAG_ADMIN_PREVIEW_EMAILS: "admin@example.com", SARAG_ALLOWED_EMAILS: "invited@example.com",
    SARAG_API_URL: "http://127.0.0.1:9", SARAG_API_ASSERTION_KEY: "test-only-assertion-key-0123456789abcdef",
    CHAT_PROVIDER: "gemini", GEMINI_API_KEY: FAKE_KEY, GEMINI_MODEL: MODEL, SARAG_TEST_MODE: "1", GEMINI_TEST_BASE_URL: gemini.url,
    CHAT_PROVIDER_TIMEOUT_MS: "1500", CHAT_GUEST_PER_MINUTE: "3", CHAT_GUEST_PER_DAY: "50", CHAT_USER_PER_MINUTE: "20", CHAT_USER_PER_DAY: "200",
    CHAT_GUEST_GLOBAL_PER_DAY: "1000", CHAT_DAILY_TOKEN_BUDGET: "10000000",
    ...extra,
  };
  for (const k of ["SARAG_LOCAL_PREVIEW", "NETLIFY", "CONTEXT", "NETLIFY_DB_URL"]) delete e[k];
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

async function sessionFor(u, secret = SECRET) {
  const token = await encode({ token: { email: u.email, name: u.name, sub: u.gsub, uid: u.id, gsub: u.gsub }, secret });
  return `${COOKIE}=${token}`;
}

before(async () => {
  db = await startDb();
  gemini = await startFakeGemini({ slowMs: 3000 });
  for (const [k, email] of [["a", "student.a@gmail.com"], ["b", "student.b@gmail.com"], ["admin", "admin@example.com"], ["gone", "gone@gmail.com"]]) {
    const gsub = "google-" + k;
    users[k] = { id: await upsertGoogleUser(db.pool, { sub: gsub, email, name: "User " + k, avatarUrl: null }), email, name: "User " + k, gsub };
  }
  app = await startApp(3215, env({ SARAG_DATABASE_URL: db.url }));
  noStore = await startApp(3216, env({ SARAG_DATABASE_URL: undefined, CHAT_PROVIDER: undefined }));
});
after(async () => {
  app?.child.kill();
  noStore?.child.kill();
  await gemini?.close();
  await db?.stop();
});

const page = async (base, cookie) => {
  const r = await fetch(base, { headers: cookie ? { cookie } : {}, redirect: "manual" });
  return { status: r.status, html: await r.text() };
};
function call(pathname, { method = "POST", body, cookie, origin = SITE, ip = nextIp(), type = "application/json", base = app.base } = {}) {
  const headers = { "x-nf-client-connection-ip": ip };
  if (origin) headers.origin = origin;
  if (cookie) headers.cookie = cookie;
  if (body !== undefined) headers["content-type"] = type;
  return fetch(base + pathname, { method, headers, body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body) })
    .then(async (r) => ({ status: r.status, retryAfter: r.headers.get("retry-after"), text: await r.text() }))
    .then((r) => ({ ...r, json: (() => { try { return JSON.parse(r.text); } catch { return null; } })() }));
}

/* Phase A: public access */
test("a guest opens the root URL without any redirect and gets the Chat landing with public data", async () => {
  const { status, html } = await page(app.base);
  assert.equal(status, 200);
  assert.match(html, /Tìm học bổng và chương trình trao đổi quốc tế/);
  assert.match(html, /Đăng nhập bằng Google/);
  assert.ok(html.includes("HUST-007") && html.includes(pub.programmes[0].name.replace(/&/g, "&amp;")));
  assert.match(html, /GEMINI|Gemini/);
});
test("the guest page holds no admin data and no withheld, unverified or pending-source link", async () => {
  const { html } = await page(app.base);
  for (const s of ADMIN_SENTINELS) assert.ok(!html.includes(s), s);
  const hidden = data.docs.filter((d) => d.url && pub.docs.find((x) => x.id === d.id).url === null);
  assert.ok(hidden.length >= 7);
  for (const d of hidden) assert.ok(!html.includes(d.url) && !html.includes(d.url.replace(/&/g, "\\u0026")), d.id);
  assert.doesNotMatch(html, /sharepoint\.com|1drv\.ms/i);
});
test("only Google is offered as a sign-in provider", async () => {
  const r = await (await fetch(app.base + "/api/auth/providers")).json();
  assert.deepEqual(Object.keys(r), ["google"]);
});

/* Phase B: accounts */
test("a new Google account needs no invitation: its session works for account features", async () => {
  // users.a is not on SARAG_ALLOWED_EMAILS (that list now only gates the R3 backend /api/ask).
  const cookie = await sessionFor(users.a);
  const { html } = await page(app.base, cookie);
  assert.ok(html.includes(users.a.email));
  assert.ok(!html.includes("Đăng nhập bằng Google"));
  const r = await call("/api/saved", { method: "GET", cookie });
  assert.equal(r.status, 200);
});
test("an ordinary account does not become admin; a listed admin account does", async () => {
  const { html } = await page(app.base, await sessionFor(users.a));
  for (const s of ADMIN_SENTINELS) assert.ok(!html.includes(s), s);
  const adm = await page(app.base, await sessionFor(users.admin));
  assert.ok(ADMIN_SENTINELS.some((s) => adm.html.includes(s)));
});
test("a forged, mismatched or unknown session is a guest", async () => {
  for (const cookie of [
    await sessionFor(users.a, "another-secret-0123456789abcdef-0123456789"),
    await sessionFor({ ...users.a, gsub: users.b.gsub }),
    await sessionFor({ ...users.a, id: "00000000-0000-4000-8000-000000000000" }),
    `${COOKIE}=garbage`,
  ]) {
    assert.equal((await call("/api/saved", { method: "GET", cookie })).status, 401);
    assert.match((await page(app.base, cookie)).html, /Đăng nhập bằng Google/);
  }
});
test("a guest cannot use account APIs", async () => {
  assert.equal((await call("/api/saved", { method: "GET" })).status, 401);
  assert.equal((await call("/api/saved", { body: { programmeId: "HUST-007" } })).status, 401);
  assert.equal((await call("/api/threads", { method: "GET" })).status, 401);
  assert.equal((await call("/api/account", { method: "DELETE", body: { confirm: "DELETE" } })).status, 401);
});
test("saved programmes: save, list, unsave, and they survive signing out and in again", async () => {
  const cookie = await sessionFor(users.a);
  assert.equal((await call("/api/saved", { body: { programmeId: "HUST-007", cycleId: "HUST-007" }, cookie })).status, 200);
  const r = await call("/api/saved", { body: { programmeId: "HUST-003" }, cookie });
  assert.deepEqual(r.json.saved.map((s) => s.programmeId).sort(), ["HUST-003", "HUST-007"]);
  // "Sign out and in": a brand new session cookie for the same account.
  const again = await sessionFor(users.a);
  assert.deepEqual((await call("/api/saved", { method: "GET", cookie: again })).json.saved.map((s) => s.programmeId).sort(), ["HUST-003", "HUST-007"]);
  const { html } = await page(app.base, again);
  assert.match(html, /Chương trình đã lưu \(2\)|\\"saved\\":\[|initialSaved/);
  assert.deepEqual((await call("/api/saved", { method: "DELETE", body: { programmeId: "HUST-003" }, cookie: again })).json.saved.map((s) => s.programmeId), ["HUST-007"]);
  assert.deepEqual((await call("/api/saved", { method: "GET", cookie: await sessionFor(users.b) })).json.saved, []);
});
test("saving checks IDs against the public data and refuses extra fields", async () => {
  const cookie = await sessionFor(users.a);
  const other = pub.cycles.find((c) => c.pid !== "HUST-007");
  for (const body of [{ programmeId: "NOPE-1" }, { programmeId: "HUST-007", cycleId: other.id }, { programmeId: "HUST-007", userId: users.b.id }, ["HUST-007"], {}]) {
    assert.equal((await call("/api/saved", { body, cookie })).status, 422, JSON.stringify(body));
  }
});

/* Phase C: Gemini chat */
test("a guest can chat: the answer is labelled experimental and nothing is stored", async () => {
  const before = gemini.calls.length;
  const r = await call("/api/chat", { body: { message: "Học bổng trao đổi ở Hàn Quốc?", programmeId: "HUST-007", cycleId: "HUST-007" } });
  assert.equal(r.status, 200, r.text);
  assert.deepEqual(Object.keys(r.json).sort(), ["answer", "labels", "model", "provider", "saved", "threadId", "truncated"]);
  assert.equal(r.json.provider, "gemini");
  assert.equal(r.json.model, MODEL);
  assert.ok(r.json.labels.includes("GEMINI_EXPERIMENTAL") && r.json.labels.includes("NOT_VERIFIED_AGAINST_HUST_SOURCES"));
  assert.equal(r.json.threadId, null);
  assert.equal(r.json.saved, false);
  const sent = gemini.calls[before];
  assert.equal(sent.model, MODEL);
  assert.equal(sent.key, FAKE_KEY);
  const system = sent.body.systemInstruction.parts.map((p) => p.text).join("");
  assert.match(system, /Không bao giờ tự tạo hoặc phỏng đoán hạn nộp/);
  assert.match(system, /mã HUST-007/);
  assert.ok(sent.body.generationConfig.maxOutputTokens > 0);
  assert.ok(!r.text.includes(FAKE_KEY));
  const { rows } = await db.pool.query("SELECT count(*)::int n FROM chat_messages");
  assert.equal(rows[0].n, 0);
});
test("a guest's page history reaches the model; a programme ID unknown to the public data adds no context", async () => {
  const before = gemini.calls.length;
  const history = [{ role: "user", content: "Câu trước" }, { role: "assistant", content: "Trả lời trước" }];
  const r = await call("/api/chat", { body: { message: "Câu sau", programmeId: "DOC-023", history } });
  assert.equal(r.status, 200);
  const sent = gemini.calls[before];
  assert.equal(sent.body.contents.length, 3);
  assert.doesNotMatch(sent.body.systemInstruction.parts.map((p) => p.text).join(""), /Ngữ cảnh ScholarLens \(metadata công khai|Chương trình người dùng đang hỏi/);
});
test("an account's conversation is stored and its history is read on the server, not from the browser", async () => {
  const cookie = await sessionFor(users.a);
  const first = await call("/api/chat", { body: { message: "Câu hỏi đầu", programmeId: "HUST-007" }, cookie });
  assert.equal(first.status, 200, first.text);
  assert.match(first.json.threadId, /^[0-9a-f-]{36}$/);
  assert.equal(first.json.saved, true);
  const before = gemini.calls.length;
  const second = await call("/api/chat", { body: { message: "Câu hỏi tiếp", threadId: first.json.threadId, history: [{ role: "user", content: "GIẢ MẠO" }] }, cookie });
  assert.equal(second.status, 200);
  const contents = gemini.calls[before].body.contents.map((c) => c.parts.map((p) => p.text).join(""));
  assert.equal(contents.length, 3);
  assert.equal(contents[0], "Câu hỏi đầu");
  assert.ok(!contents.join(" ").includes("GIẢ MẠO"));
  const list = await call("/api/threads", { method: "GET", cookie });
  assert.equal(list.json.threads[0].id, first.json.threadId);
  const t = await call("/api/threads/" + first.json.threadId, { method: "GET", cookie });
  assert.deepEqual(t.json.thread.messages.map((m) => m.role), ["user", "assistant", "user", "assistant"]);
  assert.equal(t.json.thread.messages[0].programmeId, "HUST-007");
  assert.ok(!("metadata" in t.json.thread.messages[1]));
  users.a.thread = first.json.threadId;
});
test("public Gemini answer and saved assistant history mask synthetic contact canaries", async () => {
  const cookie = await sessionFor(users.a);
  const phone = "+82-42-865-2426";
  const email = "qa.contact@example.org";
  const r = await call("/api/chat", { body: { message: `Kiểm thử liên hệ ${phone} và ${email}` }, cookie });
  assert.equal(r.status, 200, r.text);
  assert.equal(r.json.saved, true);
  assert.ok(!r.json.answer.includes(phone));
  assert.ok(!r.json.answer.includes(email));
  assert.ok(r.json.answer.includes("[PHONE]"));
  assert.ok(r.json.answer.includes("[EMAIL]"));
  const thread = await call("/api/threads/" + r.json.threadId, { method: "GET", cookie });
  assert.equal(thread.status, 200);
  const assistant = thread.json.thread.messages.find((m) => m.role === "assistant");
  assert.ok(assistant);
  assert.ok(!assistant.content.includes(phone));
  assert.ok(!assistant.content.includes(email));
  const originalQuestion = thread.json.thread.messages.find((m) => m.role === "user");
  assert.ok(originalQuestion);
  assert.ok(!originalQuestion.content.includes(phone));
  assert.ok(!originalQuestion.content.includes(email));
  assert.ok(originalQuestion.content.includes("[PHONE]"));
  assert.ok(originalQuestion.content.includes("[EMAIL]"));
  assert.ok(!thread.json.thread.title.includes(phone));
  assert.ok(!thread.json.thread.title.includes(email));
  const titles = await call("/api/threads", { method: "GET", cookie });
  const listed = titles.json.threads.find((t) => t.id === r.json.threadId);
  assert.ok(listed);
  assert.ok(!listed.title.includes(phone));
  assert.ok(!listed.title.includes(email));
  assert.ok(listed.title.includes("[PHONE]"));
  // The GET boundary masks without silently altering the owner's private database records.
  const raw = await db.pool.query("SELECT title FROM chat_threads WHERE id = $1", [r.json.threadId]);
  assert.ok(raw.rows[0].title.includes(phone));
  // A message saved before the outbound guard must also be sanitized when read.
  const savedAssistant = await db.pool.query(
    "SELECT id, content FROM chat_messages WHERE thread_id = $1 AND role = 'assistant' LIMIT 1",
    [r.json.threadId],
  );
  const oldAssistant = savedAssistant.rows[0];
  assert.ok(oldAssistant);
  const legacyContent = "Legacy contact " + phone + " and " + email;
  await db.pool.query("UPDATE chat_messages SET content = $1 WHERE id = $2", [legacyContent, oldAssistant.id]);
  const oldHistory = await call("/api/threads/" + r.json.threadId, { method: "GET", cookie });
  const legacyRead = oldHistory.json.thread.messages.find((m) => m.role === "assistant");
  assert.ok(!legacyRead.content.includes(phone));
  assert.ok(!legacyRead.content.includes(email));
  assert.ok(legacyRead.content.includes("[PHONE]"));
  assert.ok(legacyRead.content.includes("[EMAIL]"));
  const savedRaw = await db.pool.query("SELECT content FROM chat_messages WHERE id = $1", [oldAssistant.id]);
  assert.equal(savedRaw.rows[0].content, legacyContent);
  await db.pool.query("UPDATE chat_messages SET content = $1 WHERE id = $2", [oldAssistant.content, oldAssistant.id]);
  // Do not leave an extra thread that changes the existing delete-history fixture.
  assert.equal((await call("/api/threads/" + r.json.threadId, { method: "DELETE", cookie })).status, 200);
});
test("user A's conversation is invisible and untouchable for user B", async () => {
  const cookie = await sessionFor(users.b);
  const id = users.a.thread;
  assert.equal((await call("/api/threads/" + id, { method: "GET", cookie })).status, 404);
  assert.equal((await call("/api/threads/" + id, { method: "DELETE", cookie })).status, 404);
  assert.equal((await call("/api/chat", { body: { message: "chen", threadId: id }, cookie })).status, 404);
  assert.deepEqual((await call("/api/threads", { method: "GET", cookie })).json.threads, []);
  assert.equal((await call("/api/threads/" + id, { method: "GET", cookie: await sessionFor(users.a) })).status, 200);
  assert.equal((await call("/api/chat", { body: { message: "khách", threadId: id } })).status, 401);
});
test("history can be deleted one conversation at a time and all at once", async () => {
  const cookie = await sessionFor(users.a);
  const extra = await call("/api/chat", { body: { message: "Để xóa" }, cookie });
  assert.equal((await call("/api/threads/" + extra.json.threadId, { method: "DELETE", cookie })).status, 200);
  assert.equal((await call("/api/threads/" + extra.json.threadId, { method: "GET", cookie })).status, 404);
  assert.equal((await call("/api/threads", { method: "DELETE", cookie })).json.deleted, 1);
  assert.deepEqual((await call("/api/threads", { method: "GET", cookie })).json.threads, []);
});

/* Phase D: protections */
test("chat and account changes need the site's own Origin and JSON", async () => {
  const cookie = await sessionFor(users.a);
  assert.equal((await call("/api/chat", { body: { message: "x" }, origin: null })).status, 403);
  assert.equal((await call("/api/chat", { body: { message: "x" }, origin: "https://evil.example" })).status, 403);
  assert.equal((await call("/api/chat", { body: "message=x", type: "application/x-www-form-urlencoded" })).status, 415);
  assert.equal((await call("/api/chat", { body: { message: "x".repeat(20_000) } })).status, 413);
  assert.equal((await call("/api/chat", { body: { message: "x", userId: users.b.id } })).status, 422);
  assert.equal((await call("/api/saved", { body: { programmeId: "HUST-007" }, cookie, origin: "https://evil.example" })).status, 403);
  assert.equal((await call("/api/threads", { method: "DELETE", cookie, origin: null })).status, 403);
  assert.equal((await call("/api/account", { method: "DELETE", body: { confirm: "DELETE" }, cookie, origin: null })).status, 403);
});
test("a guest is rate-limited per address, with Retry-After", async () => {
  // The production limiter uses fixed UTC minute buckets. If requests straddle
  // a minute boundary, a new bucket legitimately returns 200 rather than 429.
  // Reprobe once with a fresh test IP instead of weakening production limits.
  let result;
  for (let attempt = 0; attempt < 2; attempt++) {
    const ip = nextIp();
    const minute = Math.floor(Date.now() / 60_000);
    const statuses = [];
    for (let i = 0; i < 3; i++) {
      statuses.push((await call("/api/chat", { body: { message: "q" + i }, ip })).status);
    }
    const fourth = await call("/api/chat", { body: { message: "q4" }, ip });
    if (Math.floor(Date.now() / 60_000) !== minute) continue;
    assert.deepEqual(statuses, [200, 200, 200]);
    result = fourth;
    break;
  }
  assert.ok(result, "test requests crossed two consecutive UTC minute boundaries");
  assert.equal(result.status, 429);
  assert.equal(result.json.error.code, "RATE_LIMITED");
  assert.ok(Number(result.retryAfter) > 0);
  assert.equal((await call("/api/chat", { body: { message: "q5" } })).status, 200); // another address is not affected
});
test("one question at a time per guest: a second concurrent one is BUSY", async () => {
  const ip = nextIp();
  const slow = call("/api/chat", { body: { message: "[[slow]]" }, ip });
  await new Promise((r) => setTimeout(r, 300));
  const second = await call("/api/chat", { body: { message: "song song" }, ip });
  assert.equal(second.status, 429);
  assert.equal(second.json.error.code, "BUSY");
  assert.equal((await slow).status, 504);
});
test("provider failures become clear error codes without leaking the key or the provider message", async () => {
  const cases = [["[[429]]", 503, "PROVIDER_RATE_LIMITED"], ["[[401]]", 502, "PROVIDER_AUTH"], ["[[500]]", 502, "PROVIDER_ERROR"], ["[[slow]]", 504, "PROVIDER_TIMEOUT"], ["[[empty]]", 502, "PROVIDER_BAD_RESPONSE"], ["[[blocked]]", 422, "PROVIDER_BLOCKED"]];
  for (const [q, status, code] of cases) {
    const r = await call("/api/chat", { body: { message: q } });
    assert.equal(r.status, status, q);
    assert.deepEqual(Object.keys(r.json), ["error"]);
    assert.equal(r.json.error.code, code, q);
    assert.doesNotMatch(r.text, new RegExp(FAKE_KEY + "|API key not valid|exhausted|at .*\\.js|stack"), q);
  }
  const wrongKey = await startApp(3217, env({ SARAG_DATABASE_URL: db.url, GEMINI_API_KEY: "wrong-key" }));
  try {
    const r = await call("/api/chat", { body: { message: "x" }, base: wrongKey.base });
    assert.equal(r.status, 502);
    assert.equal(r.json.error.code, "PROVIDER_AUTH");
    assert.ok(!r.text.includes("wrong-key"));
  } finally {
    wrongKey.child.kill();
  }
});
test("without a database or provider the site stays public and the APIs fail closed", async () => {
  const { status, html } = await page(noStore.base);
  assert.equal(status, 200);
  assert.match(html, /Tìm học bổng/);
  assert.ok(!html.includes(">Đăng nhập bằng Google<"));
  assert.equal((await call("/api/chat", { body: { message: "x" }, base: noStore.base })).json.error.code, "PROVIDER_NOT_CONFIGURED");
  assert.equal((await call("/api/saved", { method: "GET", cookie: await sessionFor(users.a), base: noStore.base })).status, 401);
});
test("the Gemini key and SDK never reach the browser bundle or the page", async () => {
  const files = [];
  const walk = (d) => { for (const f of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, f.name); if (f.isDirectory()) walk(p); else files.push(p); } };
  walk(path.join(WEB_DIR, ".next", "static"));
  assert.ok(files.length > 0);
  for (const f of files) {
    const t = fs.readFileSync(f, "latin1");
    for (const needle of [FAKE_KEY, "GEMINI_API_KEY", "generativelanguage.googleapis", "SARAG_DATABASE_URL", "NETLIFY_DB_URL", "google_sub"]) assert.ok(!t.includes(needle), `${needle} in ${f}`);
  }
  for (const cookie of [undefined, await sessionFor(users.a)]) {
    const { html } = await page(app.base, cookie);
    assert.ok(!html.includes(FAKE_KEY) && !html.includes("GEMINI_API_KEY") && !html.includes(users.a.id) && !html.includes("google-a"));
  }
});
test("the R3 backend contract is unchanged: /api/ask still needs an invited account", async () => {
  const r = await call("/api/ask", { body: { query: "x" }, cookie: await sessionFor(users.a) });
  assert.equal(r.status, 401);
  assert.equal(r.json.error.code, "UNAUTHENTICATED");
});
test("deleting the account removes its data and its old session becomes a guest", async () => {
  const cookie = await sessionFor(users.gone);
  await call("/api/saved", { body: { programmeId: "HUST-007" }, cookie });
  await call("/api/chat", { body: { message: "sẽ bị xóa" }, cookie });
  assert.equal((await call("/api/account", { method: "DELETE", body: {}, cookie })).status, 422);
  assert.equal((await call("/api/account", { method: "DELETE", body: { confirm: "DELETE" }, cookie })).status, 200);
  assert.equal((await call("/api/saved", { method: "GET", cookie })).status, 401);
  assert.match((await page(app.base, cookie)).html, /Đăng nhập bằng Google/);
  const { rows } = await db.pool.query("SELECT count(*)::int n FROM users WHERE id = $1", [users.gone.id]);
  assert.equal(rows[0].n, 0);
  assert.equal((await call("/api/saved", { method: "GET", cookie: await sessionFor(users.a) })).status, 200);
});
