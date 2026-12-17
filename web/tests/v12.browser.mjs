// v1.2 browser suite: public access, optional Google account, Gemini chat (local fake), saved
// programmes and history, isolation, admin split, mobile bottom navigation with real touch taps,
// and axe on the new states. Production build (`next start`), real Postgres-compatible database
// (Netlify's local engine with the deploy's migrations). Requires `npm run build` first.
// Usage: node tests/v12.browser.mjs <dir with puppeteer and axe-core> <output.json>
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { encode } from "next-auth/jwt";
import { startDb } from "./v12-db.mjs";
import { FAKE_KEY, startFakeGemini } from "./fake-gemini.mjs";
import { upsertGoogleUser } from "../lib/server/store.mjs";

const [, , CAP, OUT] = process.argv;
const capRequire = createRequire(path.join(CAP, "x.js"));
const puppeteer = capRequire("puppeteer");
const axeSrc = fs.readFileSync(capRequire.resolve("axe-core/axe.min.js"), "utf8");
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const NEXT_BIN = createRequire(import.meta.url).resolve("next/dist/bin/next");
const SITE = "https://scholarlens.example";
const SECRET = "test-only-nextauth-secret-0123456789abcdef";
const COOKIE = "__Secure-next-auth.session-token";
const PORT = 3218, BASE = `http://127.0.0.1:${PORT}`;
const AXE_TAGS = ["wcag2a", "wcag21a", "wcag2aa", "wcag21aa", "wcag22aa"];
const ADMIN_SENTINELS = ["ISS-002", "DATE_ANOMALY", "12510641a9ae"];
const DESKTOP = [1440, 900], MOBILE = [390, 844];

const db = await startDb();
const gemini = await startFakeGemini({ slowMs: 4000 });
const users = {};
for (const [k, email] of [["a", "student.a@gmail.com"], ["b", "student.b@gmail.com"], ["admin", "admin@example.com"], ["gone", "gone@gmail.com"]]) {
  const gsub = "google-" + k;
  users[k] = { id: await upsertGoogleUser(db.pool, { sub: gsub, email, name: "Sinh viên " + k.toUpperCase(), avatarUrl: null }), email, gsub };
}
const env = {
  ...process.env, NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1", NEXTAUTH_URL: SITE, NEXTAUTH_SECRET: SECRET,
  GOOGLE_CLIENT_ID: "test-client-id", GOOGLE_CLIENT_SECRET: "test-client-secret", SARAG_ADMIN_PREVIEW_EMAILS: "admin@example.com",
  SARAG_DATABASE_URL: db.url, CHAT_PROVIDER: "gemini", GEMINI_API_KEY: FAKE_KEY, GEMINI_MODEL: "gemini-3.5-flash-lite",
  SARAG_TEST_MODE: "1", GEMINI_TEST_BASE_URL: gemini.url, CHAT_PROVIDER_TIMEOUT_MS: "1500",
  CHAT_GUEST_PER_MINUTE: "60", CHAT_GUEST_PER_DAY: "500", CHAT_USER_PER_MINUTE: "60", CHAT_USER_PER_DAY: "500",
};
for (const k of ["SARAG_LOCAL_PREVIEW", "SARAG_ALLOWED_EMAILS", "NETLIFY", "CONTEXT"]) delete env[k];
const nextProc = spawn(process.execPath, [NEXT_BIN, "start", "-p", String(PORT), "-H", "127.0.0.1"], { cwd: WEB_DIR, env, stdio: "ignore" });
for (let i = 0; ; i++) {
  try { if ((await fetch(`${BASE}/api/auth/providers`)).ok) break; } catch { /* not yet */ }
  if (i > 120) { nextProc.kill(); throw new Error("next start did not become ready"); }
  await new Promise((r) => setTimeout(r, 500));
}

const out = { generated: new Date().toISOString(), target: "next start + local Postgres engine + fake Gemini", checks: [], axe: [], axeIncomplete: 0, chatBodies: [], external: [] };
const rec = (id, pass, detail) => out.checks.push({ id, pass: !!pass, detail: typeof detail === "string" ? detail : JSON.stringify(detail ?? "") });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const b = await puppeteer.launch({ headless: true, executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe" });

async function cookieFor(u) {
  return `${COOKIE}=${await encode({ token: { email: u.email, name: u.name, sub: u.gsub, uid: u.id, gsub: u.gsub }, secret: SECRET })}`;
}
/** A page whose requests carry the user's session cookie (null: guest) and, for the app's own
 *  state-changing APIs, the site's canonical Origin (the browser here talks to 127.0.0.1). */
async function newPage(user, [w, h] = DESKTOP, touch = false) {
  const p = await b.newPage();
  p.__cookie = user ? await cookieFor(user) : null;
  p.__errs = []; p.__api = [];
  await p.setRequestInterception(true);
  p.on("request", (r) => {
    const u = r.url();
    if (u.startsWith("data:")) { r.continue(); return; }
    if (!u.startsWith(BASE)) { out.external.push(u.split("?")[0]); p.__ext = u; r.abort(); return; }
    const headers = { ...r.headers() };
    if (p.__cookie) headers.cookie = p.__cookie + (headers.cookie ? "; " + headers.cookie : "");
    const rel = u.slice(BASE.length);
    if (/^\/api\//.test(rel)) {
      p.__api.push({ method: r.method(), path: rel.split("?")[0], body: r.postData() ?? null });
      if (r.method() !== "GET") headers.origin = SITE;
    }
    if (rel === "/api/chat") out.chatBodies.push(Object.keys(JSON.parse(r.postData() ?? "{}")).sort().join(","));
    r.continue({ headers });
  });
  p.on("pageerror", (x) => p.__errs.push(x.message));
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|ERR_FAILED|net::/.test(m.text())) p.__errs.push(m.text().slice(0, 200)); });
  await p.setViewport({ width: w, height: h, isMobile: touch, hasTouch: touch, deviceScaleFactor: 1 });
  return p;
}
const hydrated = (p) => p.waitForFunction(() => { const a = document.getElementById("app"); return a && Object.keys(a).some((k) => k.startsWith("__reactProps")); }, { timeout: 15000 });
async function open(user, hash = "", vp = DESKTOP, touch = false) {
  const p = await newPage(user, vp, touch);
  const resp = await p.goto(BASE + "/" + hash, { waitUntil: "load" });
  p.__status = resp.status(); p.__redirects = resp.request().redirectChain().length;
  await hydrated(p); await sleep(80);
  return p;
}
const txt = (p, sel) => p.evaluate((s) => document.querySelector(s)?.innerText ?? null, sel);
const click = async (p, sel) => { await p.evaluate((s) => { const e = document.querySelector(s); if (!e) throw new Error("missing " + s); e.click(); }, sel); await sleep(120); };
const visible = (p, sel) => p.evaluate((s) => { const e = document.querySelector(s); if (!e) return false; const r = e.getBoundingClientRect(); const st = getComputedStyle(e); return r.width > 0 && r.height > 0 && st.visibility !== "hidden" && st.display !== "none"; }, sel);
async function ask(p, q) {
  await p.focus("#chat-input");
  await p.evaluate(() => { const t = document.querySelector("#chat-input"); t.select?.(); });
  await p.keyboard.type(q);
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => !document.querySelector(".pending"), { timeout: 15000 });
  await sleep(150);
  return p.evaluate(() => { const t = [...document.querySelectorAll(".turn")].pop(); return t ? t.innerText : ""; });
}
async function axe(p, label) {
  await p.evaluate(axeSrc);
  const r = await p.evaluate((tags) => window.axe.run(document, { runOnly: tags }), AXE_TAGS);
  out.axe.push({ label, violations: r.violations.map((v) => ({ id: v.id, n: v.nodes.length, sample: v.nodes[0]?.target })) });
  out.axeIncomplete += r.incomplete.reduce((n, v) => n + v.nodes.length, 0);
  return r.violations.length;
}
async function guard(name, fn) { try { await fn(); } catch (e) { rec(name + " (threw)", false, String(e?.stack ?? e).slice(0, 300)); } }

/* G1 — public access */
for (const [vp, touch, tag] of [[DESKTOP, false, "desktop"], [MOBILE, true, "mobile"]]) {
  await guard("G1 " + tag, async () => {
    const p = await open(null, "", vp, touch);
    const a = await p.evaluate(() => ({
      url: location.pathname, h1: document.querySelector("main h1")?.innerText, prompts: document.querySelectorAll('.prompts [data-a]').length,
      signin: [...document.querySelectorAll('[data-a="signin"]')].filter((e) => e.getClientRects().length).map((e) => e.innerText),
      bottom: [...document.querySelectorAll(".bottom-nav button")].filter((e) => e.getClientRects().length).map((e) => e.innerText.trim()),
      sideNav: [...document.querySelectorAll('.sidebar nav [data-a="nav"]')].map((e) => e.innerText.trim()),
      admin: document.documentElement.outerHTML.includes("DATE_ANOMALY"),
    }));
    rec(`G1 ${tag}: guest gets the Chat landing at / without login redirect`, p.__status === 200 && p.__redirects === 0 && a.url === "/" && /Bạn muốn tìm cơ hội nào/.test(a.h1) && a.prompts === 3, a);
    rec(`G1 ${tag}: an optional "Đăng nhập" button is visible; no admin data`, a.signin.length >= 1 && a.signin.some((s) => /Đăng nhập/.test(s)) && !a.admin, a.signin);
    if (tag === "mobile") rec("G1 mobile: primary navigation is still only Khám phá and Chat AI", a.bottom.join("|") === "Khám phá|Chat AI", a.bottom);
    else rec("G1 desktop: primary navigation is still only Khám phá and Chat AI", a.sideNav.join("|") === "Khám phá|Chat AI", a.sideNav);
    rec(`G1 ${tag}: axe clean on the guest landing`, (await axe(p, `guest landing ${tag}`)) === 0, out.axe.at(-1).violations);
    await p.close();
  });
}

/* G2 — guest chat with Gemini */
await guard("G2", async () => {
  const p = await open(null, "#/chat");
  const help = await txt(p, "#composer-help");
  rec("G2: the composer states that questions go to Google Gemini and warns about personal data", /Google Gemini/.test(help) && /thông tin cá nhân nhạy cảm/.test(help) && /chỉ giữ trong trang này/.test(help), help);
  const t = await ask(p, "Có những học bổng trao đổi nào ở châu Âu?");
  const a = await p.evaluate(() => { const t = [...document.querySelectorAll(".turn")].pop(); return { tag: t.querySelector(".a-head .tag")?.innerText, cites: t.querySelectorAll(".cite").length, prov: t.querySelector(".provenance")?.innerText ?? "", list: t.querySelectorAll(".answer ul li").length }; });
  rec("G2: a guest gets a Gemini answer labelled experimental and not verified against HUST sources", /GEMINI · Thử nghiệm/i.test(a.tag) && /CHƯA ĐỐI CHIẾU NGUỒN HUST/i.test(a.prov) && /Google Gemini/.test(a.prov) && /Trả lời thử nghiệm/.test(t), a);
  rec("G2: plain-text bullets render as a real list; no citation button without a source", a.list === 2 && a.cites === 0, a);
  rec("G2: the chat went to /api/chat only (R3 /api/ask untouched)", p.__api.some((x) => x.path === "/api/chat") && !p.__api.some((x) => x.path === "/api/ask"), p.__api.map((x) => x.path));
  rec("G2: axe clean with a Gemini answer", (await axe(p, "guest gemini answer")) === 0, out.axe.at(-1).violations);
  await p.close();
});

/* G3 — HUST pointers stay separate from Gemini text; fake citations stay plain text */
await guard("G3", async () => {
  const p = await open(null, "#/chat?p=HUST-007&c=HUST-007");
  await ask(p, "Chương trình có hạn chế đối tượng tham gia không?");
  const a = await p.evaluate(() => { const t = [...document.querySelectorAll(".turn")].pop(); const hp = t.querySelector(".hust-pointers"); return { inAnswer: !!t.querySelector(".answer .hust-pointers"), refs: hp ? [...hp.querySelectorAll(".ref-line .cite")].map((e) => e.dataset.arg) : [], stamp: hp?.querySelector(".stamp")?.innerText ?? "", scope: t.querySelector(".turn-scope")?.innerText ?? "" }; });
  rec("G3: eligibility pointers come from the metadata (HUST-007 · §1), outside the Gemini text, marked not made by AI", a.refs.length === 1 && a.refs[0].startsWith("HUST-007|§1|") && !a.inAnswer && /không do AI tạo/.test(a.stamp), a);
  rec("G3: the turn says the programme ID was sent as context", /Gửi kèm mã chương trình/.test(a.scope), a.scope);
  const body = JSON.parse(p.__api.filter((x) => x.path === "/api/chat").pop().body);
  rec("G3: the request carries only the question, scope IDs and the guest's page history", Object.keys(body).sort().join(",") === "cycleId,history,message,programmeId,threadId" && body.programmeId === "HUST-007" && body.threadId === null && body.history.length === 0, body);
  const t2 = await ask(p, "[[cite]] hạn nộp là khi nào?");
  const c = await p.evaluate(() => { const t = [...document.querySelectorAll(".turn")].pop(); return { cites: t.querySelectorAll(".answer .cite").length, hasE1: t.querySelector(".answer").innerText.includes("[E1]") }; });
  rec("G3: '[E1]' written by Gemini stays plain text, never an evidence button", c.cites === 0 && c.hasE1, { ...c, t2: t2.slice(0, 120) });
  const body2 = JSON.parse(p.__api.filter((x) => x.path === "/api/chat").pop().body);
  rec("G3: the second guest question sends the first answer as page history", body2.history.length === 2 && body2.history[0].role === "user", body2.history.map((h) => h.role));
  await p.close();
});

/* G4 — provider errors */
await guard("G4", async () => {
  const p = await open(null, "#/chat");
  for (const [q, code, re] of [["[[429]]", "PROVIDER_RATE_LIMITED", /quá tải hoặc hết hạn mức/], ["[[slow]]", "PROVIDER_TIMEOUT", /phản hồi quá lâu/], ["[[401]]", "PROVIDER_AUTH", /cấu hình khóa API/], ["[[empty]]", "PROVIDER_BAD_RESPONSE", /rỗng hoặc không hợp lệ/]]) {
    const response = p.waitForResponse(r => r.url().endsWith("/api/chat") && r.request().method() === "POST");
    const t = await ask(p, q);
    const failure = await (await response).json();
    const retry = await p.evaluate(() => !![...document.querySelectorAll(".turn")].pop().querySelector('[data-a="retry"]'));
    rec(`G4: ${code} shows a system error with a plain explanation and a retry, no secret`, failure.error.code === code && !t.includes(code) && !await p.$(".tech-ids") && re.test(t) && /Không thể trả lời lúc này/.test(t) && retry && !t.includes(FAKE_KEY) && !/API key not valid|stack/i.test(t), t.slice(0, 200));
  }
  rec("G4: axe clean with error turns", (await axe(p, "provider errors")) === 0, out.axe.at(-1).violations);
  await p.close();
});

/* G5 — guest save invitation */
for (const [vp, touch, tag] of [[DESKTOP, false, "desktop"], [MOBILE, true, "mobile"]]) {
  await guard("G5 " + tag, async () => {
    const p = await open(null, "#/detail?p=HUST-007&c=HUST-007", vp, touch);
    await click(p, '.detail-actions [data-a="ex-save"]'); await sleep(100);
    const a = await p.evaluate(() => ({ invite: document.querySelector("#save-invite")?.innerText ?? null, focus: document.activeElement?.id, expanded: document.querySelector('.detail-actions [data-a="ex-save"]').getAttribute("aria-expanded"), dialogs: document.querySelectorAll('[role="dialog"]').length }));
    rec(`G5 ${tag}: a guest pressing Lưu gets a light, non-blocking sign-in invitation`, /Đăng nhập để lưu chương trình/.test(a.invite ?? "") && /Không bắt buộc/.test(a.invite) && a.focus === "save-invite" && a.expanded === "true" && a.dialogs === 0, a);
    rec(`G5 ${tag}: no request tried to save for a guest`, !p.__api.some((x) => x.path === "/api/saved"), p.__api.map((x) => x.path));
    rec(`G5 ${tag}: axe clean with the invitation open`, (await axe(p, `save invite ${tag}`)) === 0, out.axe.at(-1).violations);
    await p.keyboard.press("Escape"); await sleep(120);
    const b2 = await p.evaluate(() => ({ invite: !!document.querySelector("#save-invite"), focus: document.activeElement?.dataset?.a }));
    rec(`G5 ${tag}: Escape closes it and returns focus to Lưu; exploring continues`, !b2.invite && b2.focus === "ex-save", b2);
    await click(p, '[data-a="ask"][data-arg="HUST-007"]'); await sleep(150);
    rec(`G5 ${tag}: the guest can still open Chat from the programme`, (await p.evaluate(() => location.hash)).startsWith("#/chat"), await p.evaluate(() => location.hash));
    await p.close();
  });
}
await guard("G5 saved", async () => {
  const p = await open(null, "#/saved");
  const t = await txt(p, "main");
  rec("G5: a guest on the saved page sees why it is empty and an optional sign-in", /Lưu chương trình cần tài khoản/.test(t) && !!(await p.$('main [data-a="signin"]')), t.slice(0, 200));
  await p.close();
});

/* G6 — sign-in starts Google OAuth with identity scopes only (the Google side is not run) */
await guard("G6", async () => {
  const p = await open(null, "");
  await click(p, '.sidebar [data-a="signin"]');
  await p.waitForFunction(() => true); await sleep(1500);
  const url = p.__ext ?? "";
  const q = url ? new URL(url).searchParams : new URLSearchParams();
  rec("G6: 'Đăng nhập bằng Google' starts Google OAuth for this app with scope openid email profile only", url.startsWith("https://accounts.google.com/") && q.get("client_id") === "test-client-id" && q.get("scope") === "openid email profile", url.slice(0, 200));
  await p.close();
});

/* G7 — mobile bottom navigation with real touch taps */
await guard("G7", async () => {
  const p = await open(null, "", MOBILE, true);
  const tap = async (label) => {
    const box = await p.evaluate((l) => { const e = [...document.querySelectorAll(".bottom-nav button")].find((x) => x.innerText.trim() === l); const r = e.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; }, label);
    const hit = await p.evaluate((x, y) => { const e = document.elementFromPoint(x, y); return e?.closest(".bottom-nav button")?.innerText.trim() ?? e?.className ?? null; }, box.x, box.y);
    await p.touchscreen.tap(box.x, box.y); await sleep(250);
    return { hit, hash: await p.evaluate(() => location.hash), h1: await txt(p, "main h1") };
  };
  const e = await tap("Khám phá"), c = await tap("Chat AI");
  rec("G7 mobile: a real touch tap on Khám phá reaches the button and opens Explore", e.hit === "Khám phá" && e.hash.startsWith("#/explore") && /Khám phá chương trình/.test(e.h1), e);
  rec("G7 mobile: a real touch tap on Chat AI reaches the button and opens Chat", c.hit === "Chat AI" && c.hash.startsWith("#/chat") && /Bạn muốn tìm cơ hội nào/.test(c.h1), c);
  const top = await p.evaluate(() => { const s = document.querySelector(".signin-top"); const r = s?.getBoundingClientRect(); return s ? { w: r.width, h: r.height, text: s.innerText } : null; });
  rec("G7 mobile: the header has a compact Đăng nhập button (at least 24px tall)", top && top.h >= 24 && /Đăng nhập/.test(top.text), top);
  const overflow = await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  rec("G7 mobile: no horizontal overflow on the guest landing", !overflow, String(overflow));
  await p.close();
});

/* G8 — signed-in account: saved programmes and history persist across sign-out/sign-in */
for (const [vp, touch, tag] of [[DESKTOP, false, "desktop"], [MOBILE, true, "mobile"]]) {
  await guard("G8 " + tag, async () => {
    const u = tag === "desktop" ? users.a : users.b;
    const p = await open(u, "#/detail?p=HUST-003&c=HUST-003", vp, touch);
    const prof = tag === "desktop" ? await txt(p, ".sidebar .profile") : await p.evaluate(() => document.querySelector(".avatar-btn")?.getAttribute("aria-label"));
    rec(`G8 ${tag}: the signed-in account shows its name, no sign-in button`, (prof ?? "").includes("Sinh viên") && !(await visible(p, '[data-a="signin"]')), prof);
    await click(p, '.detail-actions [data-a="ex-save"]'); await sleep(600);
    const s1 = await p.evaluate(() => ({ pressed: document.querySelector('.detail-actions [data-a="ex-save"]').getAttribute("aria-pressed"), text: document.querySelector('.detail-actions [data-a="ex-save"]').innerText, note: document.querySelector(".toast")?.innerText ?? "" }));
    rec(`G8 ${tag}: Lưu chương trình stores it in the account`, s1.pressed === "true" && /Đã lưu/.test(s1.text) && /Đã lưu chương trình vào tài khoản/.test(s1.note), s1);
    await p.goto(BASE + "/#/chat?p=HUST-003&c=HUST-003", { waitUntil: "load" }); await hydrated(p); await sleep(100);
    await ask(p, "Hồ sơ của chương trình này gồm gì?");
    await ask(p, "Còn quy trình nộp thì sao?");
    const chats = p.__api.filter((x) => x.path === "/api/chat").map((x) => JSON.parse(x.body));
    rec(`G8 ${tag}: an account sends no browser history; the second question names the stored thread`, chats.length === 2 && !("history" in chats[0]) && chats[0].threadId === null && /^[0-9a-f-]{36}$/.test(chats[1].threadId ?? ""), chats.map((c) => ({ t: c.threadId, h: "history" in c })));
    const help = await txt(p, "#composer-help");
    rec(`G8 ${tag}: the composer says the conversation is stored in the account and can be deleted`, /lưu vào tài khoản/.test(help) && /xóa được/.test(help), help);
    await p.close();
    // "Sign out and sign in again": a fresh page with a fresh session cookie for the same account.
    const q = await open(u, "", vp, touch);
    if (tag === "mobile") { await click(q, ".avatar-btn"); await sleep(150); }
    const where = tag === "mobile" ? ".sheet" : ".sidebar";
    await click(q, `${where} [data-a="acct-toggle"]`); await sleep(120);
    const menu = await txt(q, `${where} .acct-menu`);
    rec(`G8 ${tag}: after signing in again the account menu shows the saved programme and the history entry`, /Chương trình đã lưu \(1\)/.test(menu ?? "") && /Lịch sử Chat AI/.test(menu) && /Đăng xuất/.test(menu) && /Xóa tài khoản/.test(menu), menu);
    rec(`G8 ${tag}: axe clean with the account menu open`, (await axe(q, `account menu ${tag}`)) === 0, out.axe.at(-1).violations);
    await click(q, `${where} .acct-menu [data-a="hist-open"]`); await sleep(500);
    const h = await q.evaluate(() => ({ title: document.querySelector("#hist-title")?.innerText, rows: [...document.querySelectorAll(".hist-row .hist-item span")].map((e) => e.innerText), stamp: document.querySelector('[role="dialog"] .stamp')?.innerText }));
    rec(`G8 ${tag}: the history lists the stored conversation`, h.rows.length === 1 && /Hồ sơ của chương trình này/.test(h.rows[0]) && /Lưu trong tài khoản/.test(h.stamp), h);
    rec(`G8 ${tag}: axe clean with the stored history open`, (await axe(q, `stored history ${tag}`)) === 0, out.axe.at(-1).violations);
    await click(q, ".hist-row .hist-item"); await sleep(600);
    const turns = await q.evaluate(() => ({ chat: document.querySelector("main").classList.contains("r-chat"), n: document.querySelectorAll(".turn").length, ptr: [...document.querySelectorAll(".turn .hust-pointers")].length, tag: document.querySelector(".turn .a-head .tag")?.innerText }));
    rec(`G8 ${tag}: opening it restores both turns as Gemini answers, with HUST pointers recomputed from metadata`, turns.chat && turns.n === 2 && turns.ptr >= 1 && /GEMINI/i.test(turns.tag), turns);
    q.__api.length = 0;
    await ask(q, "Thêm một câu nữa");
    const body = JSON.parse(q.__api.filter((x) => x.path === "/api/chat").pop().body);
    rec(`G8 ${tag}: a question in a reopened conversation continues the same stored thread`, /^[0-9a-f-]{36}$/.test(body.threadId ?? ""), body.threadId);
    // Clear all history with confirmation.
    if (tag === "mobile") { await click(q, ".avatar-btn"); await sleep(150); }
    await click(q, `${where} [data-a="acct-toggle"]`); await sleep(100);
    await click(q, `${where} .acct-menu [data-a="hist-open"]`); await sleep(500);
    await click(q, '[data-a="hist-clear"]'); await sleep(100);
    const conf = await q.evaluate(() => ({ text: document.querySelector('[aria-label="Xác nhận xóa toàn bộ lịch sử"]')?.innerText ?? "", focus: document.activeElement?.dataset?.a }));
    await click(q, '[data-a="hist-clear-yes"]'); await sleep(500);
    const left = (await db.pool.query("SELECT count(*)::int n FROM chat_threads WHERE user_id = $1", [u.id])).rows[0].n;
    rec(`G8 ${tag}: Xóa toàn bộ lịch sử asks to confirm, then deletes the account's history`, /Không thể hoàn tác/.test(conf.text) && conf.focus === "hist-clear-yes" && left === 0, { ...conf, left });
    rec(`G8 ${tag}: no page error`, q.__errs.length === 0, q.__errs);
    await q.close();
  });
}

/* G9 — isolation in the UI */
await guard("G9", async () => {
  await db.pool.query("INSERT INTO chat_threads (user_id, title) VALUES ($1, 'Bí mật của A')", [users.a.id]);
  const p = await open(users.b, "");
  await click(p, '.sidebar [data-a="acct-toggle"]');
  await click(p, '.sidebar .acct-menu [data-a="hist-open"]'); await sleep(500);
  const rows = await p.evaluate(() => [...document.querySelectorAll(".hist-row")].map((e) => e.innerText));
  const html = await p.content();
  rec("G9: user B sees none of user A's conversations or saved programmes", !rows.some((r) => r.includes("Bí mật của A")) && !html.includes("Bí mật của A") && !html.includes(users.a.email), rows);
  const t = (await db.pool.query("SELECT id FROM chat_threads WHERE user_id = $1 LIMIT 1", [users.a.id])).rows[0].id;
  const r = await p.evaluate(async (id) => (await fetch("/api/threads/" + id)).status, t);
  rec("G9: user B fetching user A's thread by ID from the page gets 404", r === 404, String(r));
  await p.close();
});

/* G10 — admin split */
await guard("G10", async () => {
  const p = await open(users.a, "#/sources");
  const a = await p.evaluate((s) => ({ h1: document.querySelector("main h1")?.innerText, adminNav: !!document.querySelector('[data-a="nav"][data-arg="sources"]'), data: s.some((x) => document.documentElement.outerHTML.includes(x)) }), ADMIN_SENTINELS);
  rec("G10: an ordinary account cannot reach the admin shell or its data", !a.adminNav && !a.data && /Bạn muốn tìm cơ hội nào/.test(a.h1), a);
  await p.close();
  const q = await open(users.admin, "#/sources");
  const c = await q.evaluate(() => ({ h1: document.querySelector("main h1")?.innerText, nav: !!document.querySelector('[data-a="nav"][data-arg="sources"]') }));
  rec("G10: a server-listed admin account still gets the admin shell", c.nav && /nguồn/i.test(c.h1), c);
  await q.close();
});

/* G11 — delete the account */
await guard("G11", async () => {
  const u = users.gone;
  await db.pool.query("INSERT INTO saved_programmes (user_id, programme_id) VALUES ($1, 'HUST-007')", [u.id]);
  const p = await open(u, "");
  await click(p, '.sidebar [data-a="acct-toggle"]');
  await click(p, '.sidebar [data-a="acct-delete"]');
  const conf = await p.evaluate(() => ({ text: document.querySelector('[aria-label="Xác nhận xóa tài khoản"]')?.innerText ?? "", focus: document.activeElement?.dataset?.a }));
  rec("G11: Xóa tài khoản asks to confirm, focus on Hủy first", /Không thể hoàn tác/.test(conf.text) && conf.focus === "acct-delete-no", conf);
  rec("G11: axe clean with the delete confirmation open", (await axe(p, "account delete confirm")) === 0, out.axe.at(-1).violations);
  await click(p, '.sidebar [data-a="acct-delete-yes"]'); await sleep(1500);
  const n = (await db.pool.query("SELECT (SELECT count(*) FROM users WHERE id = $1)::int u, (SELECT count(*) FROM saved_programmes WHERE user_id = $1)::int s", [u.id])).rows[0];
  const so = p.__api.find((x) => x.path === "/api/auth/signout");
  rec("G11: confirming deletes the account and its data, then signs out", n.u === 0 && n.s === 0 && !!so, { ...n, signout: !!so });
  await p.close();
  const q = await open(u, "");
  rec("G11: the old session cookie now gets the guest page", !!(await q.$('.sidebar [data-a="signin"]')), "");
  await q.close();
});

/* G12 — secrets */
await guard("G12", async () => {
  const p = await open(users.a, "#/chat");
  const scripts = await p.evaluate(() => [...document.scripts].map((s) => s.src).filter(Boolean));
  let leaked = [];
  for (const src of scripts) { const t = await (await fetch(src.replace(/^https?:\/\/[^/]+/, BASE))).text(); for (const k of [FAKE_KEY, "GEMINI_API_KEY", "generativelanguage", "SARAG_DATABASE_URL"]) if (t.includes(k)) leaked.push(k + " in " + src); }
  const html = await p.content();
  for (const k of [FAKE_KEY, "GEMINI_API_KEY", users.a.id, users.a.gsub]) if (html.includes(k)) leaked.push(k + " in page");
  const session = await p.evaluate(async () => (await fetch("/api/auth/session")).text());
  if (session.includes(users.a.id) || session.includes("gsub")) leaked.push("internal ID in /api/auth/session");
  rec("G12: no Gemini key, database URL or internal account ID reaches the browser", leaked.length === 0 && scripts.length > 0, leaked);
  await p.close();
});

/* G13 — V12-SEC-01 in the browser: what Codex reproduced, a guest opening a REJECTED record by link */
await guard("G13", async () => {
  for (const [vp, tag] of [[DESKTOP, "desktop"], [MOBILE, "mobile"]]) {
    for (const id of ["HUST-026", "DOC-002", "DOC-023"]) {
      const p = await open(null, "#/chat?e=" + id, vp, tag === "mobile");
      const a = await p.evaluate(() => ({ drawer: !!document.querySelector(".drawer"), admission: /Admission:|REJECTED|PENDING/.test(document.body.innerText) }));
      rec(`G13 ${tag}: a guest link to unpublished record ${id} opens nothing and shows no admission status`, !a.drawer && !a.admission, a);
      await p.close();
    }
    const q = await open(null, "#/explore?e=DOC-005", vp, tag === "mobile");
    const b = await q.evaluate(() => { const d = document.querySelector(".drawer"); const t = d?.innerText ?? ""; return { open: !!d, qa: /Xác minh nội dung:|Admission:|QA: |Chỉ mục: |SHA-256|CONTENT_VERIFIED/.test(t), neutral: /không thuộc dữ liệu công khai/.test(t) }; });
    rec(`G13 ${tag}: a published record opens without internal QA codes, admission tags or file hash`, b.open && !b.qa && b.neutral, b);
    rec(`G13 ${tag}: axe clean on the public source drawer`, (await axe(q, `public drawer ${tag}`)) === 0, out.axe.at(-1).violations);
    await q.close();
  }
});

rec("G*: the app called no third-party host except Google's OAuth page when asked", out.external.every((u) => u.startsWith("https://accounts.google.com/") || u.startsWith(SITE)), [...new Set(out.external)]);
rec("G*: every /api/chat body used only the documented fields", out.chatBodies.every((k) => k.split(",").every((f) => ["cycleId", "history", "message", "programmeId", "threadId"].includes(f))), [...new Set(out.chatBodies)]);

await b.close();
nextProc.kill();
await gemini.close();
await db.stop();
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
const fails = out.checks.filter((x) => !x.pass);
console.log(`v1.2 browser: ${out.checks.length - fails.length}/${out.checks.length} pass`);
fails.forEach((x) => console.log(" FAIL", x.id, x.detail.slice(0, 300)));
const ax = out.axe.filter((x) => x.violations.length);
console.log(`axe: ${out.axe.length - ax.length}/${out.axe.length} clean; incomplete nodes NOT CONCLUDED: ${out.axeIncomplete}`);
process.exit(fails.length ? 1 : 0);
