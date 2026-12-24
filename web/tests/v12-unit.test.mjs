// v1.2 unit tests: sign-in rule, public metadata projection, chat request policy, system
// instruction, provider error mapping, browser response classification. No network, no secrets.
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createHash } from "node:crypto";
import { maySignIn, GOOGLE_SCOPE } from "../lib/server/signin.mjs";
import { projectSnapshot } from "../lib/r3/metadata.mjs";
import { publicProjection } from "../lib/r3/publication.mjs";
import { CHAT_LIMITS, GEMINI_LABELS, SYSTEM_INSTRUCTION, parseChatRequest, programmeContext, systemFor, trimHistory } from "../lib/chat/policy.mjs";
import { ProviderError, createGeminiProvider, getChatProvider, mapGeminiError, modelAllowed, readGeminiResponse } from "../lib/chat/provider.mjs";
import { classifyChatResponse, guestHistory, validGenAnswer } from "../lib/chat/chat-client.mjs";
import { limitsFromEnv, subjectKey } from "../lib/server/ratelimit.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const read = (p) => JSON.parse(fs.readFileSync(path.join(WEB, p), "utf8"));
const data = read("content/hust_r3/data.json");
const overlay = read("content/hust_r3/overlay.json");
const schema = read("content/hust_r3/schema.json");
const policy = read("content/hust_r3/url-policy.json");
const learner = projectSnapshot({ data, overlay, schema, audience: "learner" });
const manifest = read("publication/PUBLICATION_MANIFEST.json");
const pub = publicProjection(learner, manifest);

/* Phase B: sign-in */
test("any verified Google account may sign in: no invite list for ordinary accounts", () => {
  const g = { provider: "google" };
  assert.equal(maySignIn(g, { sub: "1", email: "new.student@gmail.com", email_verified: true }), true);
  assert.equal(maySignIn(g, { sub: "2", email: "someone@hust.edu.vn", email_verified: true }), true);
});
test("an unverified, incomplete or non-Google identity may not sign in", () => {
  const g = { provider: "google" };
  assert.equal(maySignIn(g, { sub: "1", email: "a@b.c", email_verified: false }), false);
  assert.equal(maySignIn(g, { sub: "1", email: "a@b.c", email_verified: "true" }), false);
  assert.equal(maySignIn(g, { sub: "1", email: "a@b.c" }), false);
  assert.equal(maySignIn(g, { email: "a@b.c", email_verified: true }), false);
  assert.equal(maySignIn(g, { sub: "1", email_verified: true }), false);
  assert.equal(maySignIn({ provider: "github" }, { sub: "1", email: "a@b.c", email_verified: true }), false);
  assert.equal(maySignIn(null, null), false);
});
test("Google sign-in asks for identity only: no Gmail, Contacts or Drive scope", () => {
  assert.equal(GOOGLE_SCOPE, "openid email profile");
  const auth = fs.readFileSync(path.join(WEB, "lib/auth.ts"), "utf8");
  assert.match(auth, /scope: GOOGLE_SCOPE/);
  assert.equal(auth.match(/scope:/g).length, 1); // the only scope is the identity one above
  assert.doesNotMatch(auth, /googleapis\.com\/auth|gmail\.|contacts\.|drive\./i);
  assert.match(auth, /maySignIn\(account, p\)/);
  assert.doesNotMatch(auth.slice(auth.indexOf("async signIn"), auth.indexOf("async jwt")), /SARAG_ALLOWED_EMAILS|isInvited/);
});
test("admin rights stay on their own server-side list", () => {
  const auth = fs.readFileSync(path.join(WEB, "lib/auth.ts"), "utf8");
  assert.match(auth, /isInvited\(email, process\.env\.SARAG_ADMIN_PREVIEW_EMAILS\)/);
});

/* Phase A: public metadata projection */
test("the public projection has no admin data and no withheld link", () => {
  assert.equal(pub.admin, null);
  const byId = Object.fromEntries(pub.docs.map((d) => [d.id, d]));
  for (const id of policy.mustWithhold) assert.equal(byId[id]?.url ?? null, null, id);
  for (const [id, e] of Object.entries(policy.entries)) if (e.decision === "WITHHOLD") assert.equal(byId[id]?.url ?? null, null, id);
});
test("a public link needs an ADMITTED source and a VERIFIED link audit", () => {
  let shown = 0;
  for (const d of pub.docs) {
    assert.equal(d.linkAudit, null, d.id); // V12-SEC-01: audit metadata is not published
    if (d.url === null) continue;
    shown++;
    const src = learner.docs.find((x) => x.id === d.id);
    assert.equal(src.adm, "ADMITTED", d.id);
    assert.equal(src.linkAudit?.status, "VERIFIED", d.id);
    const e = policy.entries[d.id];
    assert.equal(e.decision, "ALLOW", d.id);
    assert.equal(createHash("sha256").update(d.url, "utf8").digest("hex"), e.sha256, d.id);
  }
  assert.ok(shown > 0);
  // Learner-visible links that the public does not get: unverified links and links of pending sources.
  const dropped = learner.docs.filter((d) => d.url !== null && (pub.docs.find((x) => x.id === d.id)?.url ?? null) === null).map((d) => d.id);
  for (const id of ["DOC-016", "V21-016", "V21-018"]) assert.ok(dropped.includes(id), id);
  assert.ok(learner.docs.filter((d) => d.adm !== "ADMITTED" && d.url !== null).every((d) => dropped.includes(d.id)));
});
test("the public projection copies, never changes its input, and refuses an admin projection", () => {
  const before = JSON.stringify(learner);
  publicProjection(learner, manifest);
  assert.equal(JSON.stringify(learner), before);
  const admin = projectSnapshot({ data, overlay, schema, audience: "admin" });
  assert.throws(() => publicProjection(admin, manifest), /learner projection/);
  assert.throws(() => publicProjection(learner, null), /manifest missing/);
});
test("no public string carries an access-carrying link (DOC-023 / DOC-024 style)", () => {
  const text = JSON.stringify(pub);
  assert.doesNotMatch(text, /sharepoint\.com|1drv\.ms|[?&](file|fname|e|share|token|access)=/i);
});

/* Phase C: chat policy */
test("a chat request accepts only the documented fields and sizes", () => {
  assert.equal(parseChatRequest({ message: "Xin chào" }).ok, true);
  const okFull = parseChatRequest({ message: " Hỏi ", threadId: null, programmeId: "HUST-007", cycleId: "HUST-007", history: [{ role: "user", content: "a" }, { role: "assistant", content: "b" }] });
  assert.equal(okFull.ok, true);
  assert.equal(okFull.value.message, "Hỏi");
  for (const bad of [
    null, [], "x", {}, { message: "" }, { message: "   " }, { message: "x".repeat(CHAT_LIMITS.questionChars + 1) },
    { message: "q", userId: "u" }, { message: "q", role: "admin" }, { message: "q", model: "x" }, { message: "q", context: "facts" },
    { message: "q", threadId: "not-a-uuid" }, { message: "q", programmeId: "../etc" }, { message: "q", cycleId: "HUST-007" },
    { message: "q", history: "x" }, { message: "q", history: Array(CHAT_LIMITS.historyMessages + 1).fill({ role: "user", content: "a" }) },
    { message: "q", history: [{ role: "system", content: "a" }] }, { message: "q", history: [{ role: "user", content: "a", extra: 1 }] },
    { message: "q", history: [{ role: "user", content: "x".repeat(CHAT_LIMITS.historyMessageChars + 1) }] },
    { message: "q", history: Array(5).fill({ role: "user", content: "x".repeat(1400) }) },
  ]) assert.equal(parseChatRequest(bad).ok, false, JSON.stringify(bad)?.slice(0, 80));
});
test("history keeps the newest messages within limits and starts with the user", () => {
  const msgs = Array.from({ length: 10 }, (_, i) => ({ role: i % 2 ? "assistant" : "user", content: "m" + i }));
  const h = trimHistory(msgs);
  assert.ok(h.length <= CHAT_LIMITS.historyMessages);
  assert.equal(h[0].role, "user");
  assert.equal(h[h.length - 1].content, "m9");
  const long = trimHistory([{ role: "user", content: "x".repeat(5000) }, { role: "assistant", content: "y" }]);
  assert.ok(long.every((m) => m.content.length <= CHAT_LIMITS.historyMessageChars));
});
test("the system instruction is Vietnamese, HUST-scoped, multi-country, and forbids invented facts and citations", () => {
  assert.match(SYSTEM_INSTRUCTION, /tiếng Việt/);
  assert.match(SYSTEM_INSTRUCTION, /HUST/);
  assert.match(SYSTEM_INSTRUCTION, /mọi quốc gia, không chỉ Vương quốc Anh/);
  assert.match(SYSTEM_INSTRUCTION, /Không bao giờ tự tạo hoặc phỏng đoán hạn nộp/);
  assert.match(SYSTEM_INSTRUCTION, /mức tài trợ/);
  assert.match(SYSTEM_INSTRUCTION, /Không tạo trích dẫn/);
  assert.match(SYSTEM_INSTRUCTION, /\[E1\], N1/);
  assert.match(SYSTEM_INSTRUCTION, /Không kết luận người dùng đạt hay không đạt/);
});
test("programme context comes from the public projection only and states no detail it does not have", () => {
  const ctx = programmeContext(pub, "HUST-007", "HUST-007");
  const p = pub.programmes.find((x) => x.id === "HUST-007");
  assert.ok(ctx.includes(p.name) && ctx.includes(p.country));
  assert.match(ctx, /KHÔNG có nội dung chi tiết/);
  assert.doesNotMatch(ctx, /https?:|DOC-|V21-|\d{1,2}\/\d{1,2}\/\d{4}|USD|EUR|VND|triệu|GPA/);
  assert.equal(programmeContext(pub, "NOPE-1", null), null);
  assert.equal(programmeContext(pub, null, null), null);
  assert.equal(systemFor(null), SYSTEM_INSTRUCTION);
  assert.ok(systemFor(ctx).endsWith(ctx));
  // A cycle of another programme is not the chosen cycle.
  const other = pub.cycles.find((c) => c.pid !== "HUST-007");
  assert.doesNotMatch(programmeContext(pub, "HUST-007", other.id), /Kỳ tuyển đang chọn/);
});

/* Phase C: provider */
test("the provider is chosen by CHAT_PROVIDER and needs a key and a stable model", () => {
  const env = { CHAT_PROVIDER: "gemini", GEMINI_API_KEY: "k", GEMINI_MODEL: "gemini-3.5-flash-lite" };
  assert.equal(getChatProvider({ CHAT_PROVIDER: "r3" }), null); // beta.4 B13: the removed mode answers nothing
  assert.equal(getChatProvider({}), null);
  assert.equal(getChatProvider({ ...env, GEMINI_API_KEY: "" }), null);
  assert.equal(getChatProvider({ ...env, GEMINI_MODEL: "" }), null);
  assert.equal(getChatProvider(env).name, "gemini");
  assert.equal(modelAllowed("gemini-3-flash-preview", {}), false);
  assert.equal(modelAllowed("gemini-2.0-flash-exp", {}), false);
  assert.equal(modelAllowed("gemini-3-flash-preview", { GEMINI_ALLOW_PREVIEW: "1" }), true);
  assert.equal(modelAllowed("models/../x", {}), false);
  assert.equal(createGeminiProvider({ ...env, GEMINI_MODEL: "gemini-3-pro-preview" }), null);
});
test("provider errors map to codes and drop the original message", () => {
  const leak = "API key not valid: AIzaSyFAKE-SECRET";
  const cases = [
    [{ status: 400, message: leak }, "PROVIDER_AUTH"], [{ status: 401, message: leak }, "PROVIDER_AUTH"], [{ status: 403 }, "PROVIDER_AUTH"],
    [{ status: 429 }, "PROVIDER_RATE_LIMITED"], [{ status: 404 }, "PROVIDER_NOT_CONFIGURED"], [{ status: 500, message: leak }, "PROVIDER_ERROR"],
    [{ status: 504 }, "PROVIDER_TIMEOUT"], [Object.assign(new Error("x"), { name: "AbortError" }), "PROVIDER_TIMEOUT"], [new Error("boom"), "PROVIDER_ERROR"],
  ];
  for (const [err, code] of cases) {
    const e = mapGeminiError(err);
    assert.ok(e instanceof ProviderError);
    assert.equal(e.code, code);
    assert.doesNotMatch(e.message + (e.stack ?? ""), /AIza|SECRET/);
  }
});
test("only a non-empty text answer is accepted", () => {
  const ok = readGeminiResponse({ candidates: [{ content: { parts: [{ text: " Xin chào " }] }, finishReason: "STOP" }], usageMetadata: { totalTokenCount: 42 } });
  assert.deepEqual(ok, { text: "Xin chào", tokens: 42, truncated: false });
  assert.equal(readGeminiResponse({ candidates: [{ content: { parts: [{ text: "a" }] }, finishReason: "MAX_TOKENS" }] }).truncated, true);
  assert.equal(readGeminiResponse({ candidates: [{ content: { parts: [{ text: "lý luận", thought: true }, { text: "đáp" }] } }] }).text, "đáp");
  for (const [res, code] of [
    [null, "PROVIDER_BAD_RESPONSE"], [{}, "PROVIDER_BAD_RESPONSE"], [{ candidates: [] }, "PROVIDER_BAD_RESPONSE"],
    [{ candidates: [{ content: { parts: [{ text: "  " }] } }] }, "PROVIDER_BAD_RESPONSE"],
    [{ promptFeedback: { blockReason: "SAFETY" } }, "PROVIDER_BLOCKED"],
    [{ candidates: [{ content: { parts: [{ text: "x" }] }, finishReason: "SAFETY" }] }, "PROVIDER_BLOCKED"],
  ]) assert.throws(() => readGeminiResponse(res), (e) => e.code === code);
});

/* Browser classification */
const good = { provider: "gemini", model: "m", labels: [...GEMINI_LABELS], answer: "Trả lời", truncated: false, threadId: null, saved: false };
test("the browser renders only a complete, labelled provider answer", () => {
  assert.equal(classifyChatResponse(200, good).kind, "answer");
  assert.equal(validGenAnswer({ ...good, threadId: "123e4567-e89b-12d3-a456-426614174000" }), true);
  for (const bad of [{ ...good, labels: ["GEMINI_EXPERIMENTAL"] }, { ...good, answer: " " }, { ...good, threadId: "x" }, { ...good, saved: "no" }, null, "text"]) {
    const r = classifyChatResponse(200, bad);
    assert.equal(r.kind, "error");
    assert.equal(r.code, "BAD_RESPONSE");
  }
  const err = classifyChatResponse(429, { error: { code: "RATE_LIMITED", message: "m" } }, "30");
  assert.deepEqual([err.kind, err.code, err.retryAfter], ["error", "RATE_LIMITED", "30"]);
  assert.equal(classifyChatResponse(500, undefined).code, "BAD_RESPONSE");
});
test("a guest's history sent to the server fits the server limits", () => {
  const pairs = Array.from({ length: 8 }, (_, i) => ({ q: "q".repeat(2000) + i, a: "a".repeat(2000) + i }));
  const h = guestHistory(pairs);
  assert.ok(h.length <= 6 && h[0].role === "user");
  assert.equal(parseChatRequest({ message: "x", history: h }).ok, true);
});

/* Phase D: rate-limit identity */
test("rate-limit subjects never hold a raw address; an untrusted guest shares one subject", () => {
  const secret = "s".repeat(40);
  const g = subjectKey({ userId: null, ip: "203.0.113.7", secret });
  assert.match(g, /^g:[A-Za-z0-9_-]{32}$/);
  assert.ok(!g.includes("203.0.113.7"));
  assert.equal(subjectKey({ userId: null, ip: "203.0.113.7", secret }), g);
  assert.notEqual(subjectKey({ userId: null, ip: "203.0.113.8", secret }), g);
  assert.equal(subjectKey({ userId: "u1", ip: "x", secret }), "u:u1");
  assert.throws(() => subjectKey({ userId: null, ip: "1", secret: "short" }));
  assert.equal(subjectKey({ userId: null, ip: null, secret }), "g:unverified");
  // Which address is trusted at all is tested in v12-security.test.mjs (V12-SEC-03).
});
test("guests get tighter limits than accounts, and every limit is bounded", () => {
  const l = limitsFromEnv({});
  assert.ok(l.guest.perMinute < l.user.perMinute && l.guest.perDay < l.user.perDay);
  assert.ok(l.guestGlobalPerDay > 0 && l.tokenBudgetPerDay > 0 && l.leaseSeconds > 0);
  assert.equal(limitsFromEnv({ CHAT_GUEST_PER_DAY: "abc" }).guest.perDay, l.guest.perDay);
  assert.equal(limitsFromEnv({ CHAT_GUEST_PER_DAY: "3" }).guest.perDay, 3);
});
test("no server secret can reach the browser: no NEXT_PUBLIC variable and no key in client modules", () => {
  const files = [];
  const walk = (d) => { for (const f of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, f.name); if (f.isDirectory()) walk(p); else if (/\.(ts|tsx|mjs)$/.test(f.name)) files.push(p); } };
  walk(path.join(WEB, "app")); walk(path.join(WEB, "lib"));
  for (const f of files) assert.doesNotMatch(fs.readFileSync(f, "utf8"), /NEXT_PUBLIC_/, f);
  for (const f of files.filter((p) => /app[\\/]r3[\\/]|chat-client/.test(p))) {
    assert.doesNotMatch(fs.readFileSync(f, "utf8"), /GEMINI_API_KEY|process\.env|@google\/genai/, f);
  }
});
