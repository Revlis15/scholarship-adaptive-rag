// Browser suite for the integrated R3 app. Derived from the approved prototype harness
// (scholarlens-stitch/r2/src/verify.mjs); assertions are kept except where the backend replaces a
// simulation, as listed in docs/review/R3_INTEGRATION_HANDOFF.md.
// It drives the production build (`next start`) with a real next-auth session cookie, through a
// fault proxy, against a running API. Requires `npm run build` first. Not part of `npm test`.
// Usage: node tests/r3.browser.mjs <dir with puppeteer and axe-core> <api url> <output.json> <DESIGN.md>
// API: SARAG_DEMO_ENABLED=true SARAG_TESTERS=admin@example.com,tester@example.com
//      SARAG_API_ASSERTION_KEY=<the test key below> SARAG_RATE_PER_MINUTE=600 uv run sarag-api
import fs from "node:fs";
import path from "node:path";
import http from "node:http";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { encode } from "next-auth/jwt";
// v1.2: a signed-in session is an account only when the database knows it (local test database).
import { startDb } from "./v12-db.mjs";
import { upsertGoogleUser } from "../lib/server/store.mjs";
const [, , CAP, UPSTREAM, OUT, DESIGN_MD] = process.argv;
const capRequire = createRequire(path.join(CAP, "x.js"));
const puppeteer = capRequire("puppeteer");
const axeSrc = fs.readFileSync(capRequire.resolve("axe-core/axe.min.js"), "utf8");
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const DATA_JSON = path.join(WEB_DIR, "content/hust_r3/data.json");
const data = JSON.parse(fs.readFileSync(DATA_JSON, "utf8"));
const NEXT_BIN = createRequire(import.meta.url).resolve("next/dist/bin/next");
const SITE = "https://scholarlens.example";
const SECRET = "test-only-nextauth-secret-0123456789abcdef";
const KEY = "test-only-assertion-key-0123456789abcdef";
const ADMIN = "admin@example.com", LEARNER = "tester@example.com";
const COOKIE = "__Secure-next-auth.session-token";
const LABELS = ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"];

/* Fault proxy between the BFF and the API. A queued fault answers one request; otherwise the
   request goes to the real API. Every forwarded body is recorded. */
const faults = [];
const proxied = [];
const stub = (extra) => ({ labels: LABELS, action: "ABSTAIN", answer: null, citations: [], evidence_ids: [], reason_code: "NO_EVIDENCE", trace_id: "00000000-0000-4000-8000-000000000001", request_id: "00000000-0000-4000-8000-000000000002", build_id: "stub", diagnostics: {}, ...extra });
const BBOX = { x0: 0, top: 0, x1: 10, bottom: 10 };
const anchorOf = (id) => ({ citation_id: id, request_trace_id: "00000000-0000-4000-8000-000000000001", build_id: "b1", chunk_id: "h1", source_variant_id: "s1", locator: { kind: "pdf", page: 2, bbox: BBOX }, issued_at: "2026-11-05T00:00:00+00:00", scope_id: null });
const citation = (label, extra) => ({ label, excerpt: "Đoạn trích tổng hợp", source_label: "synthetic fixture", span_refs: [{ kind: "pdf", page: 2, bbox: BBOX }], anchor: anchorOf("c-" + label), ...extra });
const answered = (extra) => stub({ action: "ANSWER", answer: "Câu trả lời đúng định dạng [E1]", reason_code: null, citations: [citation("E1")], ...extra });
const JSON_FAULT = {
  abstain: [200, stub()],
  rate: [429, { error: { code: "RATE_LIMITED", message: "too many requests", trace_id: "00000000-0000-4000-8000-000000000003" } }],
  denied: [403, { error: { code: "AUTH_DENIED", message: "not an invited tester", trace_id: "00000000-0000-4000-8000-000000000004" } }],
  unlabelled: [200, stub({ labels: ["STAGING"], action: "ANSWER", answer: "Không được hiển thị" })],
  xss: [200, stub({ action: "ANSWER", answer: '<img src=x onerror="window.__pwned=1"> [E1]', reason_code: null, citations: [citation("E1", { excerpt: '<script>window.__pwned=1</script>', source_label: '<b>x</b>', span_refs: [{ kind: "html", element_path: "<i>p</i>", capture_ref: "c" }] })] })],
  valid: [200, answered()],
  validHtml: [200, answered({ citations: [citation("E1", { span_refs: [{ kind: "html", element_path: "/main/p[1]", capture_ref: "c" }] })] })],
  validXlsx: [200, answered({ citations: [citation("E1", { span_refs: [{ kind: "xlsx", sheet: "Sheet1", row: 2, col: 3 }] })] })],
  validNotInline: [200, answered({ answer: "Câu trả lời đúng định dạng, không có nhãn trong văn bản." })],
  missingLabels: [200, answered({ labels: ["SYNTHETIC_ONLY", "TEST_DOUBLE"] })],
  noCitation: [200, answered({ citations: [] })],
  nullLocator: [200, answered({ citations: [citation("E1", { span_refs: [null] })] })],
  wrongKind: [200, answered({ citations: [citation("E1", { span_refs: [{ kind: "docx", page: 1 }] })] })],
  wrongType: [200, answered({ citations: [citation("E1", { span_refs: [{ kind: "pdf", page: "2", bbox: BBOX }] })] })],
  duplicate: [200, answered({ citations: [citation("E1"), citation("E1", { anchor: anchorOf("c2") })] })],
  unresolved: [200, answered({ answer: "Câu trả lời đúng định dạng [E1] [E9]" })],
  objectExcerpt: [200, answered({ citations: [citation("E1", { excerpt: { a: 1 } })] })],
  objectTrace: [200, answered({ trace_id: { a: 1 } })],
  objectAnswer: [200, answered({ answer: { a: 1 } })],
  errorProto: [500, { error: { code: "__proto__", message: "m", trace_id: "00000000-0000-4000-8000-000000000005" } }],
  errorCtor: [500, { error: { code: "constructor", message: "m", trace_id: "00000000-0000-4000-8000-000000000006" } }],
  reasonCtor: [200, stub({ reason_code: "constructor" })],
  reasonProto: [200, stub({ reason_code: "__proto__" })],
};
const proxy = http.createServer((req, res) => {
  const chunks = [];
  req.on("data", (c) => chunks.push(c));
  req.on("end", async () => {
    const body = Buffer.concat(chunks);
    proxied.push(body.toString("utf8"));
    const fault = faults.shift();
    if (fault === "waking") { res.writeHead(502, { "Content-Type": "text/html" }); res.end("<html>waking</html>"); return; }
    if (fault === "drop") { req.socket.destroy(); return; }
    if (fault === "slow") await new Promise((r) => setTimeout(r, 900));
    if (JSON_FAULT[fault]) {
      res.writeHead(JSON_FAULT[fault][0], { "Content-Type": "application/json" });
      res.end(JSON.stringify(JSON_FAULT[fault][1]));
      return;
    }
    const up = await fetch(UPSTREAM + req.url, { method: req.method, headers: { "Content-Type": req.headers["content-type"], Authorization: req.headers.authorization }, body });
    res.writeHead(up.status, { "Content-Type": up.headers.get("content-type") ?? "application/json" });
    res.end(await up.text());
  });
});
await new Promise((r) => proxy.listen(0, "127.0.0.1", r));

const PORT = 3214, BASE = `http://127.0.0.1:${PORT}`;
const db = await startDb();
const accounts = {};
for (const email of [ADMIN, LEARNER]) accounts[email] = { id: await upsertGoogleUser(db.pool, { sub: "google-" + email, email, name: email, avatarUrl: null }), gsub: "google-" + email };
const nextEnv = { ...process.env, NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1", NEXTAUTH_URL: SITE, NEXTAUTH_SECRET: SECRET, GOOGLE_CLIENT_ID: "test-client-id", GOOGLE_CLIENT_SECRET: "test-client-secret", SARAG_ALLOWED_EMAILS: `${ADMIN},${LEARNER}`, SARAG_ADMIN_PREVIEW_EMAILS: ADMIN, SARAG_API_URL: `http://127.0.0.1:${proxy.address().port}`, SARAG_API_ASSERTION_KEY: KEY, SARAG_DATABASE_URL: db.url };
delete nextEnv.SARAG_LOCAL_PREVIEW;
const nextProc = spawn(process.execPath, [NEXT_BIN, "start", "-p", String(PORT), "-H", "127.0.0.1"], { cwd: WEB_DIR, env: nextEnv, stdio: "ignore" });
const stopServers = () => { nextProc.kill(); proxy.close(); proxy.closeAllConnections(); };
for (let i = 0; ; i++) {
  try { if ((await fetch(`${BASE}/api/auth/providers`)).ok) break; } catch { /* not listening yet */ }
  if (i > 120) { stopServers(); throw new Error("next start did not become ready"); }
  await new Promise((r) => setTimeout(r, 500));
}

const SCREENS = ["S-U01", "S-U02", "S-U03", "S-U04", "S-U05", "S-U06", "S-A02", "S-A03", "S-A04", "S-A05"];
const HASH = { "S-U01": "#/explore", "S-U02": "#/chat?p=HUST-007&c=HUST-007", "S-U03": "#/chat?p=HUST-007&c=HUST-007", "S-U04": "#/conflict?p=HUST-007&c=HUST-007", "S-U05": "#/eligibility?p=HUST-007&c=HUST-007", "S-U06": "#/checklist?p=HUST-007&c=HUST-007", "S-A02": "#/sources", "S-A03": "#/source?s=DOC-005", "S-A04": "#/approval?s=DOC-005", "S-A05": "#/builds" };
const VP = [[1440, 900], [768, 1024], [390, 844], [360, 800]];
const BAD = /aurora|meridian|hikari|tokyo|kỳ xuân 2026|ielts|toefl|toeic|\busd\b|\beur\b|triệu|your next chapter|fixture|\bgold\b|28 PASS|29 HOLD|TABLE_GRID|ROW_GROUP/i;
const out = { generated: new Date().toISOString(), target: "next start + real API + fault proxy", viewport: [], content: [], interactions: [], r3: [], integration: [], axe: [], axeIncomplete: [], a11yTree: [],
  // The prototype loaded ten script-free exports. Hash routes are unknown to the server, so here one
  // real check runs on GET / with scripts off. It says nothing about each screen or deep link.
  noScript: { perScreenExport: "NOT_APPLICABLE", ssrChecks: [] },
  coverageMapping: [
    { prototype: "content audit, script-free export per screen (10 flags)", integrated: "one SSR check of GET / with scripts off (noScript.ssrChecks)", why: "A Next.js page has no per-screen export; the 10 content records no longer carry a flag" },
    { prototype: "R2-01 unknown-cycle failure retries to CLARIFY in its programme", integrated: "Missing cycle: CLARIFY with its chips, nothing sent", why: "A missing scope never reaches the network, so no failure can occur. Retry from this state is not exercised" },
    { prototype: "R2-01 no-programme failure retries to CLARIFY", integrated: "Missing programme: CLARIFY, nothing sent", why: "Same" },
    { prototype: "forced failures through the scenario select", integrated: "fault proxy between BFF and API", why: "The select was removed by spec" },
    { prototype: "S-U02/S-U03 seeded E1, E2 metadata citations", integrated: "asked through the UI; metadata pointers are N1, N2", why: "E is reserved for backend citations (F-05)" },
    { prototype: "lastCites over metadata E citations", integrated: "lastCites over N pointers; API citations checked in the integration section", why: "Two evidence classes; not the same measurement as the prototype's" },
    { prototype: "Preserve: data.json unchanged since R2", integrated: "Preserve: snapshot is the exported candidate recorded in its manifest", why: "F-02 changes the bytes by a controlled delta; the old pin would keep the sensitive links" },
    { prototype: "After sign-in the same question can be retried (first port of this harness)", integrated: "Cookie restored on the same document: the stored question can be retried", why: "No OAuth round-trip and no reload run; state lives in memory, and a reload clears it" },
    { prototype: "Backend text rendered as text, unknown [E9] ignored (one fixture)", integrated: "two fixtures: hostile text on a valid answer; an unresolved [E9] is BAD_RESPONSE", why: "IR-03 refuses an unresolved inline citation, so the hostile-text check needs a valid fixture to reach the renderer" },
  ] };
const b = await puppeteer.launch({ headless: true, executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rec = (id, pass, detail) => out.interactions.push({ id, pass: !!pass, detail: detail ?? "" });
const sessions = {};
async function sessionCookie(email) {
  const acc = accounts[email];
  if (!sessions[email]) sessions[email] = `${COOKIE}=${await encode({ token: { email, name: email, sub: acc?.gsub ?? email, ...(acc ? { uid: acc.id, gsub: acc.gsub } : {}) }, secret: SECRET })}`;
  return sessions[email];
}
/* Chrome talks to http://127.0.0.1 while the site is configured as https (like the proxy on
   Netlify), so the session cookie and the Origin of a same-origin POST are set on the request. */
async function newPage(email = ADMIN, w = 1440, h = 900) {
  const p = await b.newPage();
  p.__ext = []; p.__errs = []; p.__dropCookieOnAsk = false;
  const cookie = email ? await sessionCookie(email) : null;
  await p.setRequestInterception(true);
  p.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(BASE) && !u.startsWith("data:")) { p.__ext.push(u); r.abort(); return; }
    if (u.startsWith("data:")) { r.continue(); return; }
    const headers = { ...r.headers() };
    const isAsk = u === `${BASE}/api/ask`;
    if (cookie && !(isAsk && p.__dropCookieOnAsk)) headers.cookie = cookie;
    // v1.2: the account APIs (saved programmes) check Origin like /api/ask does.
    if (isAsk || /^\/api\/(saved|threads|account|chat)(\/|$)/.test(u.slice(BASE.length))) headers.origin = SITE;
    r.continue({ headers });
  });
  p.on("pageerror", (x) => p.__errs.push(x.message));
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) p.__errs.push(m.text().slice(0, 200)); });
  await p.setViewport({ width: w, height: h });
  return p;
}
const hydrated = (p) => p.waitForFunction(() => { const a = document.getElementById("app"); return a && Object.keys(a).some((k) => k.startsWith("__reactProps")); }, { timeout: 15000 });
async function openHash(hash, w = 1440, h = 900, email = ADMIN) {
  const p = await newPage(email, w, h);
  await p.goto(BASE + "/" + hash, { waitUntil: "load" });
  await hydrated(p);
  await p.evaluateHandle("document.fonts.ready");
  await sleep(60);
  return p;
}
const settle = async (p) => { await sleep(40); await p.waitForFunction(() => !document.querySelector('.composer-row') || !document.querySelector('[role="status"].stamp'), { timeout: 30000 }); await sleep(40); };
const clickSel = async (p, sel) => { await p.evaluate((s) => document.querySelector(s).click(), sel); await sleep(90); };
const active = (p) => p.evaluate(() => { const a = document.activeElement; return a ? (a.id || a.getAttribute("aria-label") || a.dataset?.a || a.tagName) : null; });
const text = (p, sel) => p.evaluate((s) => document.querySelector(s)?.innerText ?? null, sel);
/* The prototype seeded S-U02 and S-U03 from fixtures. Here the same three questions go through the UI. */
async function seedChat(p) {
  await p.select("#scope-p", "HUST-003"); await sleep(90);
  await p.type("#chat-input", "Hồ sơ của Erasmus+ Porto cần những gì?"); await p.keyboard.press("Enter"); await settle(p);
  await p.select("#scope-p", "HUST-007"); await sleep(90);
  await p.type("#chat-input", "Ulsan Thu 2026 yêu cầu hồ sơ gì?"); await p.keyboard.press("Enter"); await settle(p);
  await p.type("#chat-input", "Tín chỉ ở Ulsan có được HUST công nhận không?"); await p.keyboard.press("Enter"); await settle(p);
}
async function open(k, w = 1440, h = 900) {
  const p = await openHash(HASH[k], w, h);
  if (k === "S-U02" || k === "S-U03") await seedChat(p);
  if (k === "S-U03") { await clickSel(p, '[data-a="cite"][data-arg^="HUST-007|§3|N1"]'); await sleep(90); }
  return p;
}

// A. Layout at four viewports
for (const k of SCREENS) {
  for (const [w, h] of VP) {
    const p = await open(k, w, h);
    const ext = p.__ext, errs = p.__errs;
    const m = await p.evaluate(() => {
      const cw = document.documentElement.clientWidth;
      const scrollAnc = (e) => { for (let x = e.parentElement; x; x = x.parentElement) { const o = getComputedStyle(x).overflowX; if (o === "auto" || o === "scroll" || o === "hidden") return true; } return false; };
      const offenders = [], clipped = [];
      document.querySelectorAll("body *").forEach((e) => {
        const r = e.getBoundingClientRect();
        if (!r.width || !r.height || e.closest(".sr-only,.skip")) return;
        if ((r.right > cw + 0.5 || r.left < -0.5) && !scrollAnc(e)) offenders.push(String(e.className || e.tagName).slice(0, 24) + ":" + Math.round(r.right));
      });
      document.querySelectorAll("button,.tag,a.btn,h1,h2,h3,label,p,dd").forEach((e) => {
        if (e.closest(".sr-only")) return;
        if (e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0 && getComputedStyle(e).display !== "inline") clipped.push((e.textContent || "").trim().slice(0, 28));
      });
      const broken = [];
      document.querySelectorAll(".tag").forEach((e) => {
        const t = e.textContent.trim();
        if (t && !/\s/.test(t) && e.getBoundingClientRect().height > 2 * parseFloat(getComputedStyle(e).lineHeight) + 8) broken.push(t);
      });
      const sb = document.querySelector(".shell > .sidebar"), menu = document.querySelector(".menu-btn"), s = document.querySelector(".strip");
      return { sw: document.documentElement.scrollWidth, cw, offenders: offenders.slice(0, 5), clipped: clipped.slice(0, 5), broken: broken.slice(0, 5), sidebar: !!sb && getComputedStyle(sb).display !== "none", menu: !!menu && getComputedStyle(menu).display !== "none", strip: !!s && s.textContent.includes("PROTOTYPE HỌC THUẬT ĐỘC LẬP"), font: document.fonts.check('14px "Noto Sans Variable"', "Đạt ướ") };
    });
    const wantSide = w >= 900;
    const pass = m.sw <= m.cw && !m.offenders.length && !m.clipped.length && !m.broken.length && m.sidebar === wantSide && m.menu === !wantSide && m.strip && m.font && !ext.length && !errs.length;
    out.viewport.push({ screen: k, viewport: `${w}x${h}`, pass, ...m, external: ext.length, errors: errs });
    await p.close();
  }
}

// B. Content audit: visible text, dropdowns, placeholders, labels; plus the static fallback
const known = new Set([...data.docs.map((d) => d.id), ...data.programmes.map((q) => q.id), ...data.cycles.map((c) => c.id)]);
const allowedProg = new Set(data.programmes.map((q) => q.id));
for (const k of SCREENS) {
  const p = await open(k);
  const t = await p.evaluate(() => [document.body.innerText, [...document.querySelectorAll("option")].map((o) => o.textContent).join(" | "), [...document.querySelectorAll("[placeholder]")].map((o) => o.placeholder).join(" | "), [...document.querySelectorAll("[aria-label]")].map((o) => o.getAttribute("aria-label")).join(" | ")].join("\n"));
  const hits = [...new Set((t.match(new RegExp(BAD.source, "gi")) || []).map((x) => x.toLowerCase()))];
  const ids = [...new Set(t.match(/\b(?:HUST|DOC|V21)-\d{3}\b/g) || [])].filter((x) => !known.has(x));
  const opts = await p.evaluate(() => [...document.querySelectorAll("#scope-p option")].map((o) => o.value).filter(Boolean));
  const scopeOk = opts.length ? opts.length === 22 && opts.every((x) => allowedProg.has(x)) : null;
  await p.close();
  out.content.push({ screen: k, forbidden: hits, unknownIds: ids, scopeOptionsValid: scopeOk, pass: !hits.length && !ids.length && scopeOk !== false });
}

// C. Interaction tests in the exported HTML
{ // Explore catalogue and classification
  const p = await open("S-U01");
  const n = await p.$$eval(".prog", (x) => x.length);
  rec("U01-22-cards", n === 22, `${n} cards`);
  const names = await p.$$eval(".prog h3", (x) => x.map((e) => e.textContent));
  rec("U01-no-policy-card", !names.some((x) => /hỗ trợ học bổng|Policy|BenQ/.test(x)), "policy and rejected rows are not cards");
  const tabs = {};
  for (const t of ["exchange", "degree", "research"]) { await clickSel(p, `.tab[data-arg="${t}"]`); tabs[t] = await p.$$eval(".prog", (x) => x.length); }
  rec("U01-tab-counts", tabs.exchange === 9 && tabs.degree === 10 && tabs.research === 3, JSON.stringify(tabs));
  await clickSel(p, '.tab[data-arg="all"]');
  await p.select("#ex-country", "Hàn Quốc"); await sleep(80);
  rec("U01-filter", (await p.$$eval(".prog", (x) => x.length)) === 1, "country filter → 1");
  await p.select("#ex-country", "");
  await p.type("#ex-q", "khongtontai"); await sleep(80);
  rec("U01-search-focus-kept", (await active(p)) === "ex-q", "focus stays in search while typing");
  rec("U01-empty-state", (await text(p, "main")).includes("Không tìm thấy chương trình phù hợp với bộ lọc hiện tại."), "empty state");
  await clickSel(p, '[data-a="ex-clear"]');
  // UI v1.1: saving moved from the card to the detail page; the saved list is linked from the results line.
  await clickSel(p, '[data-a="detail"][data-arg="HUST-007"]');
  await clickSel(p, '[data-a="ex-save"][data-arg="HUST-007"]'); await sleep(500);
  // v1.2: was "Đã lưu trong phiên này" / "Đã lưu trong phiên (1)": saving now goes to the account.
  rec("U01-bookmark", (await p.$eval('[data-a="ex-save"][data-arg="HUST-007"]', (x) => x.getAttribute("aria-pressed"))) === "true" && /Đã lưu/.test(await text(p, ".detail-actions")), "saved in the account");
  await clickSel(p, '[data-a="detail-back"]'); await sleep(90);
  rec("U01-bookmark count", /Đã lưu \(1\)/.test(await text(p, ".results")), await text(p, ".results"));
  await clickSel(p, '.results [data-a="nav"][data-arg="saved"]');
  rec("U01-saved-view", (await p.$$eval(".prog", (x) => x.length)) === 1, "saved view lists it");
  await clickSel(p, '.sidebar [data-a="nav"][data-arg="explore"]');
  await clickSel(p, '[data-a="ask"][data-arg="HUST-007"]');
  rec("U01→U02 known cycle", (await p.$eval("#scope-p", (x) => x.value)) === "HUST-007" && (await p.$eval("#scope-c", (x) => x.value)) === "HUST-007", "programme and cycle carried");
  await clickSel(p, '.sidebar [data-a="nav"][data-arg="explore"]');
  await clickSel(p, '[data-a="ask"][data-arg="HUST-003"]');
  rec("U01→U02 multi-cycle stays unknown", (await p.$eval("#scope-p", (x) => x.value)) === "HUST-003" && (await p.$eval("#scope-c", (x) => x.value)) === "", "cycle not guessed");
  await p.close();
}
{ // Chat states and citations
  const p = await open("S-U02");
  // UI v1.1: the rail legend that always printed ANSWER/CLARIFY/ABSTAIN moved into Help, so page-wide text
  // no longer proves anything. Each seeded turn's own status tag is read instead; ABSTAIN depends on the API.
  const states = await p.$$eval(".turn .a-head .tag", (x) => x.map((e) => e.innerText.split(" · ")[0]));
  rec("U02-three-states", states.length === 3 && states[0] === "CLARIFY" && states.slice(1).every((s) => s === "ANSWER" || s === "ABSTAIN") && states.includes("ANSWER"), "per-turn tags: " + states.join(","));
  await clickSel(p, '[data-a="cite"][data-arg^="HUST-007|§3|N1"]');
  const d1 = await text(p, ".drawer");
  rec("U02-E1=§3 in drawer", /§3, Hồ sơ dự tuyển/.test(d1) && /HUST-007/.test(d1), "chat E1 and drawer locator match");
  await p.keyboard.press("Escape"); await sleep(90);
  await clickSel(p, '[data-a="cite"][data-arg^="DOC-005|§1 · p1|N2"]');
  const d2 = await text(p, ".drawer");
  rec("U02-E2=§1·p1 in drawer", /§1 · p1/.test(d2) && /University of Ulsan/.test(d2), "partner citation matches");
  rec("U02-locator-verified-label", /Đã đối chiếu thủ công/.test(d2), "verified flag shown");
  await p.keyboard.press("Escape"); await sleep(90);
  await clickSel(p, '[data-a="clarify"][data-arg$="|HUST-003"]'); await settle(p);
  rec("U02-clarify-sets-cycle", (await p.$eval("#scope-p", (x) => x.value)) === "HUST-003" && (await p.$eval("#scope-c", (x) => x.value)) === "HUST-003", "chip sets scope");
  const after = await p.$$eval(".turn", (x) => x.map((e) => e.innerText));
  rec("U02-per-turn-scope-kept", after.length === 4 && /MOBILE25/.test(after[3]) && /Chưa rõ chu kỳ/.test(after[0]) && /HUST-007/.test(after[1]), "earlier stamps unchanged");
  faults.push("waking");
  await p.type("#chat-input", "Hồ sơ là gì?"); await sleep(40);
  await p.keyboard.press("Enter"); await settle(p);
  const lastErr = await p.$$eval(".turn", (x) => x[x.length - 1].innerText);
  rec("U02-api-error-separate", /API ERROR/.test(lastErr) && /BACKEND_WAKING/.test(lastErr) && !/ABSTAIN/.test(lastErr), "error is not abstention");
  await clickSel(p, '[data-a="retry"]'); await settle(p);
  const lastOk = await p.$$eval(".turn", (x) => x[x.length - 1].innerText);
  rec("U02-retry", /ANSWER|ABSTAIN/.test(lastOk), "retry produces a response");
  await p.select("#scope-p", ""); await sleep(90);
  await p.type("#chat-input", "Hồ sơ là gì?"); await p.keyboard.press("Enter"); await settle(p);
  const noProg = await p.$$eval(".turn", (x) => x[x.length - 1].innerText);
  rec("U02-no-programme-clarify", /CLARIFY/.test(noProg) && /chương trình nào/.test(noProg), "programme unknown");
  await p.close();
}
{ // Evidence drawer accessibility at phone and desktop sizes
  for (const [w, h] of VP) {
    const p = await open("S-U03", w, h);
    const a = await p.evaluate(() => {
      const d = document.querySelector(".drawer");
      d.scrollTop = d.scrollHeight;
      const last = d.lastElementChild.getBoundingClientRect();
      return { role: d.getAttribute("role"), modal: d.getAttribute("aria-modal"), inert: document.querySelector(".shell").hasAttribute("inert"), reach: last.bottom <= window.innerHeight + 1, scrollable: d.scrollHeight >= d.clientHeight, widthOk: d.getBoundingClientRect().right <= document.documentElement.clientWidth + 0.5, focus: document.activeElement.id };
    });
    rec(`U03-drawer ${w}x${h}`, a.role === "dialog" && a.modal === "true" && a.inert && a.reach && a.widthOk && a.focus === "dr-close", JSON.stringify(a));
    await p.close();
  }
  const p = await open("S-U03");
  const seen = new Set();
  for (let i = 0; i < 14; i++) { await p.keyboard.press("Tab"); seen.add(await p.evaluate(() => !!document.activeElement.closest(".drawer"))); }
  rec("U03-focus-trap", seen.size === 1 && seen.has(true), "14 tabs stay inside");
  await p.keyboard.press("Escape"); await sleep(120);
  rec("U03-escape-closes", !(await p.$(".drawer")) && !(await p.evaluate(() => document.querySelector(".shell").hasAttribute("inert"))), "closed; background restored");
  await clickSel(p, '[data-a="cite"][data-arg^="HUST-007|§3|N1"]');
  await p.evaluate(() => document.querySelector('[data-a="cite"][data-arg^="HUST-007|§3|N1"]'));
  await clickSel(p, "#dr-close"); await sleep(120);
  rec("U03-return-focus", (await p.evaluate(() => document.activeElement.dataset?.arg || "")).startsWith("HUST-007|§3|N1"), await active(p));
  await p.close();
  const q = await open("S-U03");
  await q.select("#dr-access", "restricted"); await sleep(70);
  rec("U03-restricted-state", /hạn chế truy cập/.test(await text(q, ".drawer")), "");
  await q.select("#dr-access", "broken"); await sleep(70);
  rec("U03-broken-state", /Không thể mở trích dẫn/.test(await text(q, ".drawer")), "");
  await q.close();
}
{ // Conflict policy
  const p = await open("S-U04");
  const t = await text(p, "main");
  rec("U04-synthetic-labelled", /VÍ DỤ MẪU · SYNTHETIC/.test(t), "");
  rec("U04-no-real-ISS-002", !/ISS-002/.test(t) && !/10\.04\.2025|15th of April/.test(t), "real anomaly stays in admin");
  await clickSel(p, '[data-a="cite"][data-arg="SYN-A||"]');
  rec("U04-synthetic-drawer", /SYNTHETIC/.test(await text(p, ".drawer")), "");
  await p.close();
}
{ // Eligibility and Checklist
  const p = await open("S-U05");
  const t = await text(p, "main");
  rec("U05-no-verdict", !/\bMET\b|NOT_MET|đủ điều kiện rồi/.test(t) && /UNKNOWN/.test(t) && /NOT_FOUND/.test(t), "UNKNOWN + NOT_FOUND shown");
  rec("U05-no-thresholds", !/GPA|CPA|\b3\.0\b/.test(t), "no thresholds shown");
  await p.select("#scope-p", "HUST-003"); await sleep(90);
  rec("U05-unknown-cycle-prompts", /Chọn chu kỳ/.test(await text(p, "main")), "asks for cycle, shows no criteria");
  await clickSel(p, '[data-a="pick-cycle"][data-arg="HUST-003"]');
  const t2 = await text(p, "main .stack");
  rec("U05-scope-driven-sources", /Call 2/.test(t2) && /V21-002/.test(t2) && !/HUST-007/.test(t2), "Porto shows Porto sources only (scope dropdown excluded)");
  await p.close();
  const c = await open("S-U06");
  const total = await c.$$eval(".check input", (x) => x.length);
  await clickSel(c, "#chk-0"); await clickSel(c, "#chk-1");
  rec("U06-count-updates", (await text(c, "#progress-count")).startsWith(`2/${total}`), await text(c, "#progress-count"));
  rec("U06-progress-bar", (await c.$eval("progress", (x) => x.value)) === 2, "");
  await clickSel(c, '[data-a="check-reset"]');
  rec("U06-reset", (await text(c, "#progress-count")).startsWith(`0/${total}`) && (await c.$$eval(".check input:checked", (x) => x.length)) === 0, "");
  const ct = await text(c, "main");
  rec("U06-no-doc-names", !/\bCV\b|passport|transcript|hộ chiếu|bảng điểm/i.test(ct), "no document list");
  rec("U06-steps-separate", /Nộp bản gốc tại HUST/.test(ct) && /Nộp online cho HUST/.test(ct) && /Nộp cho trường đối tác/.test(ct), "three steps");
  rec("U06-no-iss-link", !/ISS-002/.test(ct), "");
  await c.close();
}
{ // Admin
  const p = await open("S-A02");
  const t = await text(p, "main");
  rec("A02-qa-not-verified", /NOT_VERIFIED/.test(t) && !/28 PASS|\b29 HOLD/.test(t), "");
  await p.type("#reg-q", "HUST-007"); await sleep(90);
  const r = await text(p, "tbody");
  rec("A02-HUST-007-cycle", /Kỳ Thu 2026/.test(r), "not plain 2026");
  await clickSel(p, '[data-a="open-source"][data-arg="DOC-005"]');
  const s = await text(p, "main");
  rec("A02→A03 link", /DOC-005/.test(s) && /Chi tiết nguồn/.test(s), "");
  rec("A03-iss-002-admin", /DATE_ANOMALY/.test(s) && /CONFLICT_CANDIDATE/.test(s) && /10\.04\.2025/.test(s) && /12\.04\.2026/.test(s) && /15th of April, 2026/.test(s), "channels separated, source wording");
  rec("A03-no-defect-counts", !/TABLE_GRID|ROW_GROUP/.test(s), "");
  await clickSel(p, '[data-a="nav"][data-arg="approval"]');
  rec("A03→A04 keeps source", /DOC-005/.test(await text(p, "main")), "");
  const dis = await p.$eval("#ap-APPROVE_SCOPED", (x) => x.disabled);
  rec("A04-approve-blocked", dis, "");
  await p.evaluate(() => document.querySelector("#ap-APPROVE_SCOPED").click()); await sleep(50);
  rec("A04-approve-cannot-select", !(await p.$eval("#ap-APPROVE_SCOPED", (x) => x.checked)), "");
  rec("A04-submit-needs-reason", await p.$eval('form[data-form=approval] button[type=submit]', (x) => x.disabled), "");
  await p.type("#ap-reason", "Lý do mô phỏng đủ dài"); await sleep(40);
  await clickSel(p, 'form[data-form=approval] button[type=submit]');
  rec("A04-confirm-step", !!(await p.$('[data-a="ap-commit"]')), "");
  await clickSel(p, '[data-a="ap-commit"]');
  const rc = await text(p, '[role=status]');
  rec("A04-session-record", /HOLD · DOC-005/.test(rc), rc.slice(0, 80));
  await clickSel(p, '[data-a="nav"][data-arg="builds"]');
  const bt = await text(p, "main");
  rec("A05-publish-disabled", await p.$eval('.actions button[disabled][aria-describedby="pub-note"]', (x) => x.disabled), "");
  rec("A05-no-signed-claim", /Chưa có bản dựng đã ký/.test(bt) && /NOT_VERIFIED/.test(bt), "");
  await p.close();
}
{ // Mobile navigation
  for (const [w, h] of [[768, 1024], [390, 844], [360, 800]]) {
    const p = await open("S-A04", w, h);
    await clickSel(p, ".menu-btn");
    const o = await p.evaluate(() => ({ open: !!document.querySelector(".sheet"), inert: document.querySelector(".shell").hasAttribute("inert"), focus: document.activeElement.id, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));
    await p.keyboard.press("Escape"); await sleep(90);
    const c = await p.evaluate(() => ({ closed: !document.querySelector(".sheet"), focusMenu: document.activeElement.classList.contains("menu-btn") }));
    rec(`Nav-sheet ${w}`, o.open && o.inert && o.focus === "nav-close" && c.closed && c.focusMenu && o.sw <= o.cw, JSON.stringify({ ...o, ...c }));
    await p.close();
  }
  // UI v1.1: on phones the two primary destinations are a bottom bar; the sheet holds account and help.
  const p = await open("S-U05", 390, 844);
  await clickSel(p, '.bottom-nav [data-a="nav"][data-arg="chat"]');
  rec("Nav-keeps-scope mobile", (await p.$eval("#scope-p", (x) => x.value)) === "HUST-007" && (await p.$eval("#scope-c", (x) => x.value)) === "HUST-007" && !(await p.$(".sheet")), "programme and cycle carried");
  await p.close();
}

// C2. R3 regressions. Each records into out.r3; a thrown error (e.g. missing control in the R2 build) counts as a failure.
const r3 = (id, pass, detail) => out.r3.push({ id, pass: !!pass, detail: detail ?? "" });
async function guard(id, fn) { try { await fn(); } catch (x) { r3(id, false, "threw: " + x.message.slice(0, 160)); } }
const scope = (p) => p.evaluate(() => ({ p: document.querySelector("#scope-p").value, c: document.querySelector("#scope-c").value, hash: location.hash }));
const turns = (p) => p.$$eval(".turn", (x) => x.map((e) => e.innerText));
const lastCites = (p) => p.evaluate(() => { const t = [...document.querySelectorAll(".turn")].pop(); return [...t.querySelectorAll('[data-a="cite"]')].map((b) => b.dataset.arg).filter((x) => !x.startsWith("API|")); });
const lastTurnText = (p) => p.evaluate(() => [...document.querySelectorAll(".turn")].pop().innerText);
const lastRetry = (p) => p.evaluate(() => { const b = [...document.querySelectorAll('[data-a="retry"]')].pop(); if (!b) throw new Error("no Retry button"); b.focus(); b.click(); });
async function setScope(p, pid, cid) {
  await p.select("#scope-p", pid); await sleep(90);
  if (cid != null) { await p.select("#scope-c", cid); await sleep(90); }
}
async function failTurn(p, q, pid, cid) {
  await setScope(p, pid, cid);
  faults.push("waking");
  await p.type("#chat-input", q); await sleep(30);
  await p.keyboard.press("Enter"); await settle(p);
}
// Expected citations are computed from the data file, not from the UI under test.
function expectedCites(cid, cat) {
  const rows = [data.coverage[cid][cat], ...((data.subcalls[cid] || []).map((s) => data.coverage[s.row][cat]))];
  const refs = [];
  rows.forEach((c) => { if (c.st === "SOURCED" || c.st === "PARTIAL") c.refs.forEach((r) => refs.push(r)); });
  return refs.map((r, i) => `${r.src}|${r.loc || ""}|N${i + 1}`);
}
async function chat(w = 1440, h = 900, hash = "#/chat") { return openHash(hash, w, h); }

// R2-01 Retry uses the failed turn's immutable context
await guard("R2-01 Ulsan→Porto MOBILE24: citations stay Ulsan", async () => {
  const p = await chat();
  await failTurn(p, "Hồ sơ dự tuyển gồm những gì?", "HUST-007", "HUST-007");
  const failed = await lastTurnText(p);
  await setScope(p, "HUST-003", "HUST-004");
  await lastRetry(p); await settle(p);
  const cites = await lastCites(p), t = await lastTurnText(p), want = expectedCites("HUST-007", "documents");
  r3("R2-01 Ulsan→Porto MOBILE24: citations stay Ulsan", JSON.stringify(cites) === JSON.stringify(want) && /HUST-007/.test(t) && /Kỳ Thu 2026/.test(t) && !/DOC-003|MOBILE24/.test(t) && /Hồ sơ dự tuyển gồm những gì\?/.test(t) && /Hồ sơ dự tuyển gồm/.test(failed), JSON.stringify({ cites, want }));
  const s = await scope(p);
  r3("R2-01 scope bar keeps user's Porto selection", s.p === "HUST-003" && s.c === "HUST-004" && /p=HUST-003/.test(s.hash) && /c=HUST-004/.test(s.hash), JSON.stringify(s));
  const all = await turns(p);
  r3("R2-01 failed turn kept in conversation", all.length === 2 && /API ERROR/.test(all[0]) && /HUST-007/.test(all[0]), `${all.length} turns`);
  await p.evaluate(() => [...document.querySelectorAll(".turn")].pop().querySelector('[data-a="cite"]:not([data-arg^="API|"])').click()); await sleep(120);
  const dr = await text(p, ".drawer");
  r3("R2-01 retried E1 opens the Ulsan source in the drawer", /HUST-007/.test(dr) && /§3/.test(dr) && !/DOC-003/.test(dr) && /Đã đối chiếu thủ công/.test(dr), dr.slice(0, 120));
  await p.close();
});
await guard("R2-01 Porto MOBILE24→Ulsan", async () => {
  const p = await chat();
  await failTurn(p, "Hồ sơ cần những gì?", "HUST-003", "HUST-004");
  await setScope(p, "HUST-007");
  await lastRetry(p); await settle(p);
  const cites = await lastCites(p), want = expectedCites("HUST-004", "documents"), t = await lastTurnText(p);
  r3("R2-01 Porto MOBILE24→Ulsan", want.length > 0 && JSON.stringify(cites) === JSON.stringify(want) && /MOBILE24/.test(t), JSON.stringify({ cites, want }));
  await p.close();
});
await guard("R2-01 same programme, other cycle (MOBILE24→MOBILE25)", async () => {
  const p = await chat();
  await failTurn(p, "Hồ sơ cần những gì?", "HUST-003", "HUST-004");
  await setScope(p, "HUST-003", "HUST-003");
  await lastRetry(p); await settle(p);
  const cites = await lastCites(p), want = expectedCites("HUST-004", "documents"), t = await lastTurnText(p), s = await scope(p);
  r3("R2-01 same programme, other cycle (MOBILE24→MOBILE25)", JSON.stringify(cites) === JSON.stringify(want) && /MOBILE24/.test(t) && !/MOBILE25/.test(t) && s.c === "HUST-003", JSON.stringify({ cites, want, s }));
  await p.close();
});
await guard("R2-01 scope cleared before Retry", async () => {
  const p = await chat();
  await failTurn(p, "Hồ sơ dự tuyển?", "HUST-007", "HUST-007");
  await setScope(p, "");
  await lastRetry(p); await settle(p);
  const cites = await lastCites(p), s = await scope(p);
  r3("R2-01 scope cleared before Retry", JSON.stringify(cites) === JSON.stringify(expectedCites("HUST-007", "documents")) && s.p === "", JSON.stringify({ cites, s }));
  await p.close();
});
await guard("R2-01 scope changed while Retry is pending", async () => {
  const p = await chat();
  await failTurn(p, "Hồ sơ dự tuyển?", "HUST-007", "HUST-007");
  await lastRetry(p); await sleep(40);
  await setScope(p, "HUST-003", "HUST-004"); await settle(p);
  const cites = await lastCites(p);
  r3("R2-01 scope changed while Retry is pending", JSON.stringify(cites) === JSON.stringify(expectedCites("HUST-007", "documents")), JSON.stringify(cites));
  await p.close();
});
await guard("R2-01 failed sample question keeps its category", async () => {
  // UI v1.1: suggestions are at most two follow-ups after a response, so one response comes first.
  const p = await chat();
  await setScope(p, "HUST-007", "HUST-007");
  faults.push("abstain");
  await p.type("#chat-input", "Hồ sơ dự tuyển?"); await p.keyboard.press("Enter"); await settle(p);
  const offered = await p.$$eval('.followups [data-a="sample"]', (x) => x.map((e) => e.dataset.arg.split("|")[0]));
  faults.push("waking");
  await clickSel(p, '.followups [data-a="sample"]'); await settle(p);
  await setScope(p, "HUST-003", "HUST-004");
  await lastRetry(p); await settle(p);
  const cites = await lastCites(p), cat = offered[0];
  r3("R2-01 failed sample question keeps its category", offered.length === 2 && !offered.includes("documents") && JSON.stringify(cites) === JSON.stringify(expectedCites("HUST-007", cat)), JSON.stringify({ offered, cites }));
  await p.close();
});
await guard("Missing cycle: CLARIFY with its chips, nothing sent", async () => {
  const p = await chat();
  await setScope(p, "HUST-003", "");
  const before = proxied.length;
  await p.type("#chat-input", "Hồ sơ cần những gì?"); await p.keyboard.press("Enter"); await settle(p);
  const t = await lastTurnText(p), chips = await p.evaluate(() => [...[...document.querySelectorAll(".turn")].pop().querySelectorAll('[data-a="clarify"]')].map((x) => x.dataset.arg.split("|")[1]));
  r3("Missing cycle: CLARIFY with its chips, nothing sent", /CLARIFY/.test(t) && /HUST-003/.test(t) && /Chưa rõ chu kỳ/.test(t) && chips.join() === "HUST-003,HUST-004" && proxied.length === before, JSON.stringify({ chips, sent: proxied.length - before }));
  await p.close();
});
await guard("Missing programme: CLARIFY, nothing sent", async () => {
  const p = await chat();
  const before = proxied.length;
  await p.type("#chat-input", "Hồ sơ cần những gì?"); await p.keyboard.press("Enter"); await settle(p);
  const t = await lastTurnText(p);
  r3("Missing programme: CLARIFY, nothing sent", /CLARIFY/.test(t) && /chương trình nào/.test(t) && /Chưa chọn chương trình/.test(t) && proxied.length === before, t.slice(0, 120));
  await p.close();
});
await guard("R2-01 unanswerable failure retries to ABSTAIN in its scope", async () => {
  const p = await chat();
  await failTurn(p, "Xin chào", "HUST-007", "HUST-007");
  await setScope(p, "HUST-003", "HUST-004");
  faults.push("abstain");
  await lastRetry(p); await settle(p);
  const t = await lastTurnText(p), c = await lastCites(p);
  r3("R2-01 unanswerable failure retries to ABSTAIN in its scope", /ABSTAIN/.test(t) && /HUST-007/.test(t) && !/MOBILE24/.test(t) && c.length === 0, t.slice(0, 120));
  await p.close();
});
await guard("R2-01 Retry keeps the user's unsent draft", async () => {
  const p = await chat();
  await failTurn(p, "Hồ sơ dự tuyển?", "HUST-007", "HUST-007");
  await p.type("#chat-input", "bản nháp chưa gửi"); await sleep(40);
  await lastRetry(p); await settle(p);
  r3("R2-01 Retry keeps the user's unsent draft", (await p.$eval("#chat-input", (x) => x.value)) === "bản nháp chưa gửi", "");
  await p.close();
});
await guard("Composer stays empty after a response", async () => {
  const p = await chat(1440, 900, "#/chat?p=HUST-007&c=HUST-007");
  await p.type("#chat-input", "Hồ sơ dự tuyển?"); await p.keyboard.press("Enter"); await settle(p);
  const a = await p.evaluate(() => ({ v: document.querySelector("#chat-input").value, off: document.querySelector("form[data-form=chat] button[type=submit]").disabled }));
  r3("Composer stays empty after a response", a.v === "" && a.off, JSON.stringify(a));
  await p.close();
});
await guard("R2-01 resolved error cannot be retried twice", async () => {
  const p = await chat();
  await failTurn(p, "Hồ sơ dự tuyển?", "HUST-007", "HUST-007");
  await lastRetry(p); await settle(p);
  const n = await p.$$eval('[data-a="retry"]', (x) => x.length), all = await turns(p), focus = await p.evaluate(() => document.activeElement.classList.contains("turn"));
  r3("R2-01 resolved error cannot be retried twice", n === 0 && all.length === 2 && /Đã thử lại/.test(all[0]), `${n} retry buttons, ${all.length} turns`);
  r3("R2-01 focus moves to the retried answer", focus, await active(p));
  await p.close();
});
await guard("R2-01 all 24 call/cycle records survive a scope change", async () => {
  const p = await chat(), bad = [];
  let tested = 0;
  for (const c of data.cycles) {
    const want = expectedCites(c.id, "documents");
    await failTurn(p, "Hồ sơ cần những gì?", c.pid, c.id);
    const other = c.pid === "HUST-007" ? ["HUST-003", "HUST-004"] : ["HUST-007", "HUST-007"];
    await setScope(p, other[0], other[1]);
    await lastRetry(p); await settle(p);
    const cites = await lastCites(p), t = await lastTurnText(p);
    const crossOk = cites.every((x) => { const d = data.docs.find((y) => y.id === x.split("|")[0]); return d && d.pid === c.pid; });
    tested++;
    if (JSON.stringify(cites) !== JSON.stringify(want) || !crossOk || !t.includes(c.pid)) bad.push({ c: c.id, cites, want });
  }
  r3("R2-01 all 24 call/cycle records survive a scope change", tested === 24 && !bad.length, `${tested} tested; ${bad.length} wrong ${JSON.stringify(bad.slice(0, 2))}`);
  await p.close();
});
await guard("Clarify answer takes focus, not the page heading", async () => {
  const p = await open("S-U02");
  await clickSel(p, '[data-a="clarify"][data-arg$="|HUST-003"]'); await settle(p); await sleep(60);
  const f = await p.evaluate(() => document.activeElement.className + "/" + document.activeElement.tagName);
  r3("Clarify answer takes focus, not the page heading", /turn/.test(f), f);
  await p.close();
});

// R2-02 Help over mobile navigation, on all ten screens
const KEYS = async (p, key, n, shift) => { const seen = []; if (shift) await p.keyboard.down("Shift"); for (let i = 0; i < n; i++) { await p.keyboard.press(key); seen.push(await p.evaluate(() => { const a = document.activeElement; const help = document.querySelector("#hp-close")?.closest(".drawer"); return help && help.contains(a) ? "help" : a.closest(".sheet") ? "sheet" : a === document.body ? "body" : "shell"; })); } if (shift) await p.keyboard.up("Shift"); return seen; };
for (const k of SCREENS) {
  for (const [w, h] of [[390, 844], [360, 800]]) {
    const id = `R2-02 ${k} ${w}: Help over nav`;
    await guard(id, async () => {
      const p = await open(k, w, h);
      if (k === "S-U03") { await p.keyboard.press("Escape"); await sleep(120); }
      await p.focus(".menu-btn"); await p.keyboard.press("Enter"); await sleep(90);
      const s1 = await p.evaluate(() => ({ sheet: !!document.querySelector(".sheet"), focus: document.activeElement.id }));
      await p.focus('.sheet [data-a="help"]'); await p.keyboard.press("Enter"); await sleep(90);
      const s2 = await p.evaluate(() => { const active = [...document.querySelectorAll('[role="dialog"]')].filter((d) => !d.closest("[inert]")); return { active: active.map((d) => d.getAttribute("aria-labelledby") || d.getAttribute("aria-label")), focus: document.activeElement.id, shellInert: document.querySelector(".shell").hasAttribute("inert") && document.querySelector(".skip").hasAttribute("inert") }; });
      const tabF = await KEYS(p, "Tab", 8), tabB = await KEYS(p, "Tab", 8, true);
      await p.keyboard.press("Escape"); await sleep(90);
      const s3 = await p.evaluate(() => ({ help: !!document.querySelector("#hp-close"), sheet: !!document.querySelector(".sheet"), inert: !!document.querySelector(".sheet")?.hasAttribute("inert"), focusHelp: document.activeElement.dataset?.a === "help" && !!document.activeElement.closest(".sheet") }));
      const inSheet = await KEYS(p, "Tab", 12), inSheetB = await KEYS(p, "Tab", 12, true);
      await p.keyboard.press("Escape"); await sleep(90);
      const s4 = await p.evaluate(() => ({ dialogs: document.querySelectorAll('[role="dialog"]').length, overlays: document.querySelectorAll(".overlay").length, shellInert: document.querySelector(".shell").hasAttribute("inert"), locked: document.body.classList.contains("modal-open"), focusMenu: document.activeElement.classList.contains("menu-btn") }));
      await p.keyboard.press("Tab");
      const after = await p.evaluate(() => document.activeElement !== document.body && !!document.activeElement.closest(".shell"));
      const pass = s1.sheet && s1.focus === "nav-close" && s2.active.length === 1 && s2.active[0] === "hp-title" && s2.focus === "hp-close" && s2.shellInert && tabF.concat(tabB).every((x) => x === "help") && !s3.help && s3.sheet && !s3.inert && s3.focusHelp && inSheet.concat(inSheetB).every((x) => x === "sheet") && !s4.dialogs && !s4.overlays && !s4.shellInert && !s4.locked && s4.focusMenu && after;
      r3(id, pass, JSON.stringify({ s2, tab: [...new Set(tabF.concat(tabB))], s3, sheetTab: [...new Set(inSheet.concat(inSheetB))], s4, after }));
      await p.close();
    });
  }
}
for (const [w, h] of [[390, 844], [360, 800]]) {
  await guard(`R2-02 ${w}: Help backdrop dismisses Help only`, async () => {
    const p = await open("S-U01", w, h);
    await clickSel(p, ".menu-btn"); await clickSel(p, '.sheet [data-a="help"]');
    await p.evaluate(() => [...document.querySelectorAll(".overlay")].pop().click()); await sleep(90);
    const a = await p.evaluate(() => ({ help: !!document.querySelector("#hp-close"), sheet: !!document.querySelector(".sheet") }));
    r3(`R2-02 ${w}: Help backdrop dismisses Help only`, !a.help && a.sheet, JSON.stringify(a));
    await p.close();
  });
  await guard(`R2-02 ${w}: top-bar Help returns to the top-bar button`, async () => {
    const p = await open("S-U01", w, h);
    await p.focus('.topbar [data-a="help"]'); await p.keyboard.press("Enter"); await sleep(90);
    await p.keyboard.press("Escape"); await sleep(90);
    r3(`R2-02 ${w}: top-bar Help returns to the top-bar button`, await p.evaluate(() => !!document.activeElement.closest(".topbar") && document.activeElement.dataset.a === "help"), await active(p));
    await p.close();
  });
  await guard(`R2-02 ${w}: browser Back from Help over nav leaves no stale dialog`, async () => {
    const p = await open("S-U05", w, h);
    await clickSel(p, ".menu-btn"); await clickSel(p, '.sheet [data-a="nav"][data-arg="explore"]'); await sleep(120); // v1.1: the sheet lists only Explore and Chat
    await clickSel(p, ".menu-btn"); await clickSel(p, '.sheet [data-a="help"]');
    await p.goBack(); await sleep(160);
    const a = await p.evaluate(() => ({ dialogs: document.querySelectorAll('[role="dialog"]').length, inert: document.querySelector(".shell").hasAttribute("inert"), h1: document.activeElement.tagName, title: document.querySelector("h1").innerText }));
    r3(`R2-02 ${w}: browser Back from Help over nav leaves no stale dialog`, !a.dialogs && !a.inert && a.h1 === "H1", JSON.stringify(a));
    await p.close();
  });
}

// R2-03 Route heading focus versus dialog dismissal focus
for (const [w, h] of [[390, 844], [360, 800]]) {
  // UI v1.1: Checklist is no longer a menu item; the same focus rule is checked on U05 → Explore.
  await guard(`R2-03 ${w}: U05→U01 via menu focuses the Explore heading`, async () => {
    const p = await open("S-U05", w, h);
    await p.focus(".menu-btn"); await p.keyboard.press("Enter"); await sleep(90);
    await p.focus('.sheet [data-a="nav"][data-arg="explore"]'); await p.keyboard.press("Enter"); await sleep(140);
    const a = await p.evaluate(() => ({ tag: document.activeElement.tagName, txt: document.activeElement.innerText, sheet: !!document.querySelector(".sheet"), hash: location.hash }));
    r3(`R2-03 ${w}: U05→U01 via menu focuses the Explore heading`, a.tag === "H1" && /Khám phá/.test(a.txt) && !a.sheet && /p=HUST-007/.test(a.hash), JSON.stringify(a));
    await p.close();
  });
}
await guard("R2-03 1440: route via sidebar focuses heading", async () => {
  const p = await open("S-U05");
  await p.focus('.sidebar [data-a="nav"][data-arg="explore"]'); await p.keyboard.press("Enter"); await sleep(140);
  const a = await p.evaluate(() => ({ tag: document.activeElement.tagName, txt: document.activeElement.innerText }));
  r3("R2-03 1440: route via sidebar focuses heading", a.tag === "H1" && /Khám phá/.test(a.txt), JSON.stringify(a));
  await p.close();
});
await guard("R2-03 1440: Help returns focus to its own opener", async () => {
  const p = await open("S-A02"); // v1.1: learner screens have no top bar at 1440; admin screens keep it
  const where = () => p.evaluate(() => { const a = document.activeElement; return a.closest(".topbar") ? "topbar" : a.closest(".sidebar") ? "sidebar" : a.tagName; });
  await p.focus('.topbar [data-a="help"]'); await p.keyboard.press("Enter"); await sleep(90);
  await p.keyboard.press("Escape"); await sleep(90);
  const top = await where();
  await p.focus('.sidebar [data-a="help"]'); await p.keyboard.press("Enter"); await sleep(90);
  await clickSel(p, "#hp-close");
  const side = await where();
  const uniq = await p.$$eval('[data-a="help"]', (x) => x.map((e) => e.dataset.arg));
  r3("R2-03 1440: header Help returns to header button", top === "topbar", top);
  r3("R2-03 1440: sidebar Help returns to sidebar button", side === "sidebar", side);
  r3("R2-03 Help openers are uniquely identified", new Set(uniq).size === uniq.length, uniq.join());
  await p.close();
});
await guard("R2-03 repeated citation returns focus to the chip actually used", async () => {
  const p = await chat();
  await setScope(p, "HUST-007", "HUST-007");
  for (let i = 0; i < 2; i++) { await p.type("#chat-input", "Hồ sơ dự tuyển?"); await p.keyboard.press("Enter"); await settle(p); }
  const idx = await p.evaluate(() => { const list = [...document.querySelectorAll('[data-a="cite"][data-arg^="HUST-007|§3|N1"]')]; list[1].focus(); list[1].click(); return list.length; });
  await sleep(120);
  await p.keyboard.press("Escape"); await sleep(120);
  const ok = await p.evaluate(() => { const list = [...document.querySelectorAll('[data-a="cite"][data-arg^="HUST-007|§3|N1"]')]; return list.indexOf(document.activeElement); });
  r3("R2-03 repeated citation returns focus to the chip actually used", idx === 2 && ok === 1, `index ${ok} of ${idx}`);
  await p.close();
});
await guard("R2-03 browser Back closes the drawer and restores its opener", async () => {
  const p = await chat(1440, 900, "#/chat?p=HUST-007&c=HUST-007");
  await p.type("#chat-input", "Hồ sơ dự tuyển?"); await p.keyboard.press("Enter"); await settle(p);
  await clickSel(p, '[data-a="cite"]'); await sleep(90);
  await p.goBack(); await sleep(150);
  const a = await p.evaluate(() => ({ dr: !!document.querySelector(".drawer"), a: document.activeElement.dataset?.a }));
  r3("R2-03 browser Back closes the drawer and restores its opener", !a.dr && a.a === "cite", JSON.stringify(a));
  await p.close();
});
await guard("Nav sheet has no desktop-only collapse control", async () => {
  const p = await open("S-U01", 390, 844);
  await clickSel(p, ".menu-btn");
  r3("Nav sheet has no desktop-only collapse control", !(await p.$('.sheet [data-a="collapse"]')), "");
  await p.close();
});
await guard("Desktop sidebar collapse keeps keyboard focus", async () => {
  const p = await open("S-U01");
  await p.focus('.sidebar [data-a="collapse"]'); await p.keyboard.press("Enter"); await sleep(90);
  const a = await p.evaluate(() => document.activeElement.classList.contains("expand-btn"));
  await p.keyboard.press("Enter"); await sleep(90);
  const c = await p.evaluate(() => !!document.activeElement.closest(".sidebar"));
  r3("Desktop sidebar collapse keeps keyboard focus", a && c, JSON.stringify({ a, c }));
  await p.close();
});

// R2-04 No aria-label on generic elements
for (const k of SCREENS) {
  await guard(`R2-04 ${k}: no aria-label on generic elements`, async () => {
    const p = await open(k);
    const bad = await p.evaluate(() => [...document.querySelectorAll("div[aria-label],span[aria-label],p[aria-label],b[aria-label]")].filter((e) => !e.getAttribute("role")).map((e) => e.outerHTML.slice(0, 70)));
    r3(`R2-04 ${k}: no aria-label on generic elements`, !bad.length, bad.join(" ; "));
    await p.close();
  });
}
await guard("R2-04 language and source-tier text available to assistive tech", async () => {
  const p = await open("S-U03");
  const a = await p.evaluate(() => ({ lang: document.querySelector(".top-right").textContent, tiers: document.querySelector(".tiers")?.textContent || "" }));
  r3("R2-04 language and source-tier text available to assistive tech", /Ngôn ngữ/.test(a.lang) && /Phân loại nguồn/.test(a.tiers), JSON.stringify(a));
  await p.close();
});

// R2-05 Inline confirmation semantics and keyboard flow
await guard("R2-05 keyboard: HOLD, DEFER, REJECT; APPROVE_SCOPED blocked", async () => {
  const p = await open("S-A04");
  const cur = () => p.evaluate(() => document.querySelector('input[name="decision"]:checked').value);
  await p.focus("#ap-HOLD");
  const seq = [await cur()];
  for (let i = 0; i < 3; i++) { await p.keyboard.press("ArrowDown"); await sleep(70); seq.push(await cur()); }
  const foc = await p.evaluate(() => document.activeElement.id);
  r3("R2-05 arrow keys cycle HOLD/DEFER/REJECT and skip blocked APPROVE_SCOPED", seq.join() === "HOLD,DEFER,REJECT,HOLD" && foc === "ap-HOLD", seq.join() + " focus " + foc);
  for (const dec of ["HOLD", "DEFER", "REJECT"]) {
    await p.focus("#ap-" + dec); await p.keyboard.press("Space"); await sleep(70);
    await p.evaluate(() => { const r = document.querySelector("#ap-reason"); r.focus(); r.select(); });
    await p.keyboard.type("Lý do mô phỏng đủ dài " + dec); await sleep(40);
    await p.keyboard.press("Tab"); await p.keyboard.press("Enter"); await sleep(90);
    const c = await p.evaluate(() => ({ alert: document.querySelectorAll('[role="alertdialog"]').length, group: document.querySelector('[data-a="ap-commit"]')?.closest('[role="group"]')?.getAttribute("aria-labelledby"), title: document.querySelector("#ap-confirm-title")?.textContent, focus: document.activeElement.dataset?.a, shellInert: document.querySelector(".shell").hasAttribute("inert") }));
    await p.keyboard.press("Enter"); await sleep(90);
    const rec2 = await text(p, "[role=status]"), focusAfter = await p.evaluate(() => document.activeElement.id);
    r3(`R2-05 ${dec}: inline confirm then record by keyboard`, !c.alert && c.group === "ap-confirm-title" && c.title.includes(dec) && c.focus === "ap-commit" && !c.shellInert && rec2.startsWith(dec + " · DOC-005") && focusAfter === "ap-reason", JSON.stringify({ c, rec2: rec2.slice(0, 40), focusAfter }));
  }
  const a = await p.evaluate(() => { const x = document.querySelector("#ap-APPROVE_SCOPED"); x.click(); return { dis: x.disabled, chk: x.checked }; });
  r3("R2-05 APPROVE_SCOPED stays blocked", a.dis && !a.chk, JSON.stringify(a));
  await p.close();
});
await guard("R2-05 Cancel returns focus to the submit button", async () => {
  const p = await open("S-A04");
  await p.type("#ap-reason", "Lý do mô phỏng đủ dài"); await sleep(40);
  await p.focus("form[data-form=approval] button[type=submit]"); await p.keyboard.press("Enter"); await sleep(90);
  await p.focus('[data-a="ap-cancel"]'); await p.keyboard.press("Enter"); await sleep(90);
  const a = await p.evaluate(() => ({ type: document.activeElement.type, reason: document.querySelector("#ap-reason").value, rec: document.querySelector("[role=status]").textContent }));
  r3("R2-05 Cancel returns focus to the submit button", a.type === "submit" && a.reason.length > 10 && /Chưa ghi nhận/.test(a.rec), JSON.stringify(a));
  await p.close();
});
await guard("R2-05 editing during confirmation cancels it", async () => {
  const p = await open("S-A04");
  await p.type("#ap-reason", "Lý do mô phỏng đủ dài"); await sleep(40);
  await clickSel(p, "form[data-form=approval] button[type=submit]");
  await p.focus("#ap-reason"); await p.keyboard.down("Control"); await p.keyboard.press("KeyA"); await p.keyboard.up("Control"); await p.keyboard.type("ngắn"); await sleep(90);
  const a = await p.evaluate(() => ({ commit: !!document.querySelector('[data-a="ap-commit"]'), sub: document.querySelector("form[data-form=approval] button[type=submit]")?.disabled, focus: document.activeElement.id, v: document.querySelector("#ap-reason").value }));
  r3("R2-05 editing during confirmation cancels it", !a.commit && a.sub === true && a.focus === "ap-reason" && a.v === "ngắn", JSON.stringify(a));
  await p.close();
});

// R2-06 Type tokens in the design document match computed styles
{
  const md = fs.readFileSync(DESIGN_MD, "utf8");
  const token = (n) => { const m = new RegExp(`^  ${n}: \\{ size: (\\d+)px, weight: (\\d+)`, "m").exec(md); return m ? { size: m[1] + "px", weight: m[2] } : null; };
  for (const [w, h] of [[1440, 900], [360, 800]]) {
    await guard(`R2-06 ${w}: tokens match computed styles`, async () => {
      const p = await open("S-A03", w, h);
      const c = await p.evaluate(() => { const g = (s) => { const x = getComputedStyle(document.querySelector(s)); return { size: x.fontSize, weight: x.fontWeight }; }; return { h1: g("h1"), h2: g("section.card h2"), body: g("body") }; });
      const ok = (a, t) => t && a.size === t.size && a.weight === t.weight;
      r3(`R2-06 ${w}: tokens match computed styles`, ok(c.h1, token(w < 700 ? "page-title-compact" : "page-title")) && ok(c.h2, token("card-title")) && ok(c.body, token("body")), JSON.stringify({ c, card: token("card-title") }));
      await p.close();
    });
  }
  r3("R2-06 prose no longer states 19px", !/19px\/600|Section titles 19px/.test(md), "");
}

// Preservation: facts and governance that must not move in this repair pass
await guard("Preserve: counts, disclosure, governance, accent token", async () => {
  const p0 = await open("S-U01");
  const css = await p0.evaluate(() => ({ primary: getComputedStyle(document.documentElement).getPropertyValue("--primary").trim(), t: document.querySelector("main").innerText, strip: document.querySelector(".strip").innerText, cards: document.querySelectorAll(".prog").length }));
  await p0.close();
  r3("Preserve: accent token stays #a6192e", css.primary.toLowerCase() === "#a6192e", css.primary);
  r3("Preserve: 22 programmes, 24 records, classification marked provisional", css.cards === 22 && data.programmes.length === 22 && data.cycles.length === 24 && /22 chương trình · 24 bản ghi/.test(css.t) && /trạng thái đề xuất/.test(css.t), "");
  r3("Preserve: independent academic prototype disclosure", /PROTOTYPE HỌC THUẬT ĐỘC LẬP/.test(css.strip) && /không phải dịch vụ chính thức của HUST/.test(css.strip), "");
  const hash = (await import("node:crypto")).createHash("sha256").update(fs.readFileSync(DATA_JSON)).digest("hex");
  const manifest = JSON.parse(fs.readFileSync(path.join(path.dirname(DATA_JSON), "SNAPSHOT_MANIFEST.json"), "utf8"));
  r3("Preserve: snapshot is the exported candidate recorded in its manifest", hash === manifest.files["data.json"] && manifest.sourceSha256 === "49ebeb098888bcfee4f35f69df86ca7ff1dde2b921f00d853b5f0a336fea98a0", hash.slice(0, 16));
  const u = await open("S-U04"); const t4 = await text(u, "main"); await u.close();
  r3("Preserve: learner conflict SYNTHETIC only, no ISS-002", /SYNTHETIC/.test(t4) && !/ISS-002/.test(t4), "");
  const a = await open("S-A03"); const t3 = await text(a, "main"); await a.close();
  r3("Preserve: ISS-002 stays an admin candidate; QA NOT_VERIFIED", /CONFLICT_CANDIDATE/.test(t3) && /Chưa giải quyết/.test(t3) && /NOT_VERIFIED/.test(t3), "");
  const q = await open("S-A05"); const pub = await q.$eval('.actions button[disabled][aria-describedby="pub-note"]', (x) => x.disabled); await q.close();
  r3("Preserve: publish disabled", pub, "");
});

// D. Automated accessibility scan (axe-core; a subset of WCAG, not certification). Default states plus every dialog state.
const AXE_TAGS = ["wcag2a", "wcag21a", "wcag2aa", "wcag21aa", "wcag22aa"]; // wcag21a added in the v1.1 corrective pass (review F-05)
async function scan(p, k, label) {
  await p.evaluate(axeSrc);
  const r = await p.evaluate((tags) => window.axe.run(document, { runOnly: tags }), AXE_TAGS);
  out.axe.push({ screen: k, viewport: label, violations: r.violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, sample: v.nodes[0].html.slice(0, 110), info: (v.nodes[0].any[0]?.message || "").slice(0, 120) })), incomplete: r.incomplete.length });
  r.incomplete.forEach((v) => v.nodes.forEach((n) => out.axeIncomplete.push({ screen: k, state: label, rule: v.id, target: String(n.target), html: n.html.slice(0, 140), why: (n.any[0]?.message || n.all[0]?.message || n.none[0]?.message || "").slice(0, 170) })));
}
for (const k of SCREENS) {
  for (const [w, h] of [[1440, 900], [390, 844]]) {
    const p = await open(k, w, h);
    await scan(p, k, `${w}x${h}`);
    await p.close();
  }
}
const axeDialogs = async (label, fn) => { try { await fn(); } catch (x) { out.axe.push({ screen: label, viewport: "not reachable in this build", violations: [], incomplete: 0, note: x.message.slice(0, 100) }); } };
for (const w of [390, 360]) {
  await axeDialogs(`S-U02 ${w} dialogs`, async () => {
    const p = await open("S-U02", w, w === 390 ? 844 : 800);
    await clickSel(p, ".menu-btn");
    await scan(p, "S-U02", `${w} nav sheet`);
    await clickSel(p, '.sheet [data-a="help"]');
    await scan(p, "S-U02", `${w} Help over nav`);
    await p.close();
  });
}
await axeDialogs("S-A04 confirm", async () => {
  const p = await open("S-A04");
  await p.type("#ap-reason", "Lý do mô phỏng đủ dài"); await sleep(40);
  await clickSel(p, "form[data-form=approval] button[type=submit]");
  await scan(p, "S-A04", "1440 inline confirmation");
  await p.close();
  const q = await open("S-U01");
  await clickSel(q, '.sidebar [data-a="help"]'); // v1.1: no learner top bar at 1440
  await scan(q, "S-U01", "1440 Help");
  await q.close();
});

// E. Accessibility tree spot checks for R2-04 and R2-05
{
  const names = (n, acc = []) => { if (!n) return acc; acc.push({ role: n.role, name: n.name }); (n.children || []).forEach((c) => names(c, acc)); return acc; };
  const p = await open("S-U03");
  const tree = names(await p.accessibility.snapshot({ interestingOnly: false }));
  out.a11yTree.push({ state: "S-U03 drawer", dialog: tree.filter((x) => x.role === "dialog"), tiers: tree.filter((x) => /Phân loại nguồn/.test(x.name || "")).slice(0, 2) });
  await p.close();
  const q = await open("S-U01");
  const t2 = names(await q.accessibility.snapshot({ interestingOnly: false }));
  out.a11yTree.push({ state: "S-U01 shell", language: t2.filter((x) => /Ngôn ngữ/.test(x.name || "")).slice(0, 2) });
  await q.close();
  const a = await open("S-A04");
  await a.type("#ap-reason", "Lý do mô phỏng đủ dài"); await sleep(40);
  await clickSel(a, "form[data-form=approval] button[type=submit]");
  const t3 = names(await a.accessibility.snapshot({ interestingOnly: false }));
  out.a11yTree.push({ state: "S-A04 confirmation", alertdialog: t3.filter((x) => x.role === "alertdialog"), group: t3.filter((x) => x.role === "group" && /Ghi nhận/.test(x.name || "")) });
  await a.close();
}

// F. Integration: what the prototype could not test.
const int = (id, pass, detail) => out.integration.push({ id, pass: !!pass, detail: detail ?? "" });
async function iguard(id, fn) { try { await fn(); } catch (x) { int(id, false, "threw: " + x.message.slice(0, 180)); } }
const lastTurn = (p) => p.evaluate(() => [...document.querySelectorAll(".turn")].pop().innerText);
const askNow = async (p, q) => { await p.type("#chat-input", q); await p.keyboard.press("Enter"); await settle(p); };
const SCOPED = "#/chat?p=HUST-007&c=HUST-007";

await iguard("Real API answer", async () => {
  const p = await openHash(SCOPED);
  await askNow(p, "Hồ sơ cần nộp gồm những gì?");
  const t = await lastTurn(p);
  int("Real API: ANSWER with all four labels", /ANSWER/.test(t) && LABELS.every((l) => t.includes(l)), t.slice(0, 200));
  int("Real API: says it is not from the HUST source of the chosen scope", /không phải từ nguồn HUST/.test(t) && /Không gửi phạm vi tới backend/.test(t), "");
  const chips = await p.$$eval('.turn [data-a="cite"][data-arg^="API|"]', (x) => x.length);
  int("Real API: citations rendered as chips", chips > 0, `${chips} chips`);
  await p.evaluate(() => { const c = document.querySelector('.turn [data-a="cite"][data-arg^="API|"]'); c.focus(); c.click(); window.__chip = c; });
  await sleep(150);
  const d = await text(p, ".drawer");
  int("Citation drawer: excerpt and provenance from the API", /Citation ID/.test(d) && /Chunk/.test(d) && /Build/.test(d) && /Trace/.test(d) && /Đoạn trích/.test(d) && /Không phải nguồn HUST/.test(d) && /SYNTHETIC/.test(d), d.slice(0, 160));
  int("Citation drawer: no link out and no HUST status tags", !(await p.$('.drawer a[href]')) && !/ADMITTED|NOT_INDEXED/.test(d), "");
  const url = await p.evaluate(() => location.hash);
  int("Citation link holds no answer content", /e=API/.test(url) && !/%20/.test(url), url);
  await p.keyboard.press("Escape"); await sleep(150);
  int("Citation drawer: Escape returns focus to the exact chip", await p.evaluate(() => document.activeElement === window.__chip), await active(p));
  const hust = await p.$$eval('.hust-pointers [data-a="cite"]', (x) => x.map((e) => e.dataset.arg));
  int("HUST pointers stay separate and open the HUST source", hust.length > 0 && hust[0].startsWith("HUST-007|"), hust.join());
  await p.evaluate(() => document.querySelector('.hust-pointers [data-a="cite"]').click()); await sleep(150);
  const dh = await text(p, ".drawer");
  int("HUST pointer drawer shows manifest status, not a synthetic label", /HUST-007/.test(dh) && /Đã đối chiếu thủ công|Theo coverage matrix/.test(dh) && !/Không phải nguồn HUST/.test(dh), "");
  int("No page errors or CSP violations", p.__errs.length === 0 && p.__ext.length === 0, JSON.stringify([p.__errs, p.__ext]).slice(0, 200));
  await p.close();
});

await iguard("Scope is frozen", async () => {
  const p = await openHash(SCOPED);
  faults.push("slow");
  await p.type("#chat-input", "Hồ sơ cần nộp gồm những gì?"); await p.keyboard.press("Enter"); await sleep(120);
  int("Pending: composer send disabled and status shown", await p.evaluate(() => !!document.querySelector('[role="status"]') && document.querySelector("form[data-form=chat] button[type=submit]").disabled), "");
  await p.select("#scope-p", "HUST-003"); await sleep(60); await p.select("#scope-c", "HUST-004");
  await settle(p);
  const t = await lastTurn(p), cites = await p.evaluate(() => [...[...document.querySelectorAll(".turn")].pop().querySelectorAll('[data-a="cite"]')].map((x) => x.dataset.arg).filter((x) => !x.startsWith("API|")));
  int("A scope change while pending does not move the answer", /HUST-007/.test(t) && !/MOBILE24/.test(t) && cites.every((x) => !x.startsWith("DOC-003")), t.slice(0, 120));
  await p.close();
});

const errorCase = async (id, fault, code, extra) => {
  await iguard(id, async () => {
    const p = await openHash(SCOPED);
    faults.push(fault);
    const q = "Hồ sơ cần nộp gồm những gì?";
    await askNow(p, q);
    const t = await lastTurn(p);
    const retry = await p.$('[data-a="retry"]');
    const draft = await p.$eval("#chat-input", (x) => x.value);
    int(id, /API ERROR/.test(t) && t.includes(code) && !/ABSTAIN/.test(t) && !/ANSWER · /.test(t) && t.includes(q) && !!retry && draft === "" && (!extra || extra(t)), t.slice(0, 200));
    await p.close();
  });
};
await errorCase("Render asleep (HTML 502) -> BACKEND_WAKING, not ABSTAIN", "waking", "BACKEND_WAKING");
await errorCase("API down -> BACKEND_UNREACHABLE", "drop", "BACKEND_UNREACHABLE");
await errorCase("429 -> RATE_LIMITED with trace", "rate", "RATE_LIMITED", (t) => /trace 00000000/.test(t));
await errorCase("403 from API -> AUTH_DENIED", "denied", "AUTH_DENIED");
await errorCase("Answer without synthetic labels is not displayed", "unlabelled", "BAD_RESPONSE", (t) => !/Không được hiển thị/.test(t));

/* The rail always says API ERROR, so page-wide text proves nothing: read only the new turn. */
const sendAndReadTurn = async (p, fault, q) => {
  const before = await p.$$eval(".turn", (x) => x.map((e) => e.dataset.t));
  faults.push(fault);
  await askNow(p, q);
  const after = await p.$$eval(".turn", (x) => x.map((e) => e.dataset.t));
  const added = after.filter((id) => !before.includes(id));
  const turn = await p.evaluate((id) => {
    const t = document.querySelector('.turn[data-t="' + id + '"]');
    if (!t) return null;
    return { text: t.innerText, err: !!t.querySelector(".a.err"), retry: !!t.querySelector('[data-a="retry"]'), answerTag: t.innerText.includes("ANSWER · "), abstainTag: t.innerText.includes("ABSTAIN · ") };
  }, added[0]);
  return { added: added.length, turn };
};
const MALFORMED = [
  ["IR-03 probe: labels missing", "missingLabels"],
  ["IR-03 probe: ANSWER without citations", "noCitation"],
  ["IR-03 probe: span_refs [null]", "nullLocator"],
  ["IR-03 variant: locator of an unknown kind", "wrongKind"],
  ["IR-03 variant: locator with a wrong type", "wrongType"],
  ["IR-03 variant: duplicate citation label", "duplicate"],
  ["IR-03 variant: inline citation that does not resolve", "unresolved"],
  ["IR-03 variant: object in the excerpt", "objectExcerpt"],
  ["IR-03 variant: object in trace_id", "objectTrace"],
  ["IR-03 variant: object in answer", "objectAnswer"],
];
for (const [id, fault] of MALFORMED) {
  await iguard(id, async () => {
    const p = await openHash(SCOPED);
    const q = "Câu hỏi " + fault;
    const { added, turn } = await sendAndReadTurn(p, fault, q);
    const pass = added === 1 && turn && turn.err && /API ERROR/.test(turn.text) && turn.text.includes("BAD_RESPONSE") && turn.text.includes(q) && turn.retry && !turn.answerTag && !turn.abstainTag && !p.__errs.length;
    int(id + ": BAD_RESPONSE in that turn, no page error", pass, JSON.stringify({ added, turn: turn?.text.slice(0, 160), errs: p.__errs }));
    await p.close();
  });
}
for (const [id, fault] of [["IR-03 control: valid PDF locator", "valid"], ["IR-03 control: valid HTML locator", "validHtml"], ["IR-03 control: valid XLSX locator", "validXlsx"], ["IR-03 control: citation listed, not inline", "validNotInline"]]) {
  await iguard(id, async () => {
    const p = await openHash(SCOPED);
    const { added, turn } = await sendAndReadTurn(p, fault, "Câu hỏi " + fault);
    int(id + ": shown as an answer, no error", added === 1 && turn && turn.answerTag && !turn.err && !/API ERROR/.test(turn.text) && !p.__errs.length, JSON.stringify({ added, turn: turn?.text.slice(0, 160), errs: p.__errs }));
    await p.close();
  });
}
await iguard("Malformed after a valid turn", async () => {
  const p = await openHash(SCOPED);
  // UI v1.1: the status legend moved from the rail into Help, so no page text says API ERROR beforehand.
  const pageBefore = await p.evaluate(() => document.querySelector("main").innerText);
  const first = await sendAndReadTurn(p, "valid", "Câu hỏi đầu");
  const second = await sendAndReadTurn(p, "nullLocator", "Câu hỏi sau");
  const third = await sendAndReadTurn(p, "valid", "Câu hỏi cuối");
  const all = await p.$$eval(".turn", (x) => x.map((e) => !!e.querySelector(".a.err")));
  int("Only the malformed turn is an error; earlier and later turns stay answers", !/API ERROR/.test(pageBefore) && first.turn.answerTag && second.turn.err && third.turn.answerTag && !third.turn.err && all.join() === "false,true,false" && !p.__errs.length, JSON.stringify({ all, errs: p.__errs }));
  await p.close();
});
for (const [id, fault, want, code] of [
  ["IR-06 error code __proto__", "errorProto", "Dịch vụ tạm thời chưa sẵn sàng.", "__proto__"],
  ["IR-06 error code constructor", "errorCtor", "Dịch vụ tạm thời chưa sẵn sàng.", "constructor"],
  ["IR-06 reason code constructor", "reasonCtor", "Hệ thống không đưa ra câu trả lời.", "constructor"],
  ["IR-06 reason code __proto__", "reasonProto", "Hệ thống không đưa ra câu trả lời.", "__proto__"],
]) {
  await iguard(id, async () => {
    const p = await openHash(SCOPED);
    const { added, turn } = await sendAndReadTurn(p, fault, "Câu hỏi " + fault);
    int(id + ": falls back to the generic text, no page error", added === 1 && turn && turn.text.includes(want) && turn.text.includes(code) && !/function|\[object/.test(turn.text) && !p.__errs.length, JSON.stringify({ text: turn?.text.slice(0, 200), errs: p.__errs }));
    await p.close();
  });
}
for (const email of [ADMIN, LEARNER]) {
  await iguard("IR-06 deep links " + email, async () => {
    const who = email === ADMIN ? "admin" : "learner";
    const read = (p) => p.evaluate(() => ({ h1: document.querySelector("h1")?.innerText ?? "", dialogs: document.querySelectorAll('[role="dialog"]').length, inert: document.querySelector(".shell")?.hasAttribute("inert"), scope: document.querySelector("#scope-p")?.value ?? null, cards: document.querySelectorAll(".prog").length, nav: document.querySelector('[aria-current="page"]')?.dataset.arg ?? null }));
    // UI v1.1: the default learner route is the Chat landing (handoff §3.1), so an unknown route lands there.
    const home = await openHash("#/chat", 1440, 900, email);
    const homeH1 = (await read(home)).h1;
    await home.close();
    const route = await openHash("#/constructor", 1440, 900, email);
    const r = await read(route);
    int("IR-06 " + who + ": #/constructor is the Chat landing, not Builds", r.h1 === homeH1 && /Tìm học bổng và chương trình trao đổi quốc tế/.test(r.h1) && r.nav === "chat" && !route.__errs.length, JSON.stringify(r));
    await route.close();
    for (const key of ["constructor", "__proto__", "toString"]) {
      const c = await openHash("#/chat?p=" + key + "&c=" + key, 1440, 900, email);
      const a = await read(c);
      int("IR-06 " + who + ": #/chat?p=" + key + " is no programme, no crash", a.scope === "" && /Tìm học bổng và chương trình trao đổi quốc tế/.test(a.h1) && !c.__errs.length, JSON.stringify({ a, errs: c.__errs }));
      await c.close();
    }
    const e = await openHash("#/explore?e=constructor", 1440, 900, email);
    const d = await read(e);
    int("IR-06 " + who + ": #/explore?e=constructor opens no drawer", d.dialogs === 0 && !d.inert && !e.__errs.length, JSON.stringify(d));
    await e.close();
    const good = await openHash("#/chat?p=HUST-007&c=HUST-007", 1440, 900, email);
    const g = await read(good);
    int("IR-06 " + who + " control: a real programme still scopes", g.scope === "HUST-007" && !good.__errs.length, JSON.stringify(g));
    await good.close();
    const doc = await openHash("#/explore?e=DOC-005", 1440, 900, email);
    const dd = await read(doc);
    int("IR-06 " + who + " control: a real source still opens the drawer", dd.dialogs === 1 && !doc.__errs.length, JSON.stringify(dd));
    await doc.close();
  });
}

await iguard("Healthy abstention", async () => {
  const p = await openHash(SCOPED);
  faults.push("abstain");
  await askNow(p, "Hồ sơ cần nộp gồm những gì?");
  const t = await lastTurn(p);
  int("ABSTAIN from the API is not an error and makes no claim about HUST", /ABSTAIN/.test(t) && /NO_EVIDENCE/.test(t) && !/API ERROR/.test(t) && /không nói lên gì về quy định của HUST/.test(t) && !(await p.$('[data-a="retry"]')), t.slice(0, 200));
  await p.close();
});

await iguard("Hostile backend text", async () => {
  const p = await openHash(SCOPED);
  faults.push("xss");
  await askNow(p, "Hồ sơ cần nộp gồm những gì?");
  const a = await p.evaluate(() => { const t = [...document.querySelectorAll(".turn")].pop(); return { imgs: t.querySelectorAll("img,script,b,i").length, pwned: !!window.__pwned, shown: t.innerText.includes("<img"), api: t.querySelectorAll('[data-a="cite"][data-arg^="API|"]').length, errorTurn: !!t.querySelector(".a.err") }; });
  await p.evaluate(() => document.querySelector('[data-a="cite"][data-arg^="API|"]').click()); await sleep(150);
  const dr = await p.evaluate(() => ({ html: document.querySelector(".drawer").querySelectorAll("script,b:not(.x),i").length, pwned: !!window.__pwned }));
  int("Backend text is rendered as text, on a valid answer that reaches the renderer", !a.imgs && !a.pwned && a.shown && a.api > 0 && !a.errorTurn && !dr.html && !dr.pwned, JSON.stringify({ a, dr }));
  await p.close();
});

await iguard("Session expiry", async () => {
  const p = await openHash(SCOPED);
  p.__dropCookieOnAsk = true;
  await askNow(p, "Hồ sơ cần nộp gồm những gì?");
  const t = await lastTurn(p), link = await p.$eval('.turn a[href="/api/auth/signin/google"]', (x) => x.textContent);
  int("Expired session: error turn, question kept, sign-in link", /UNAUTHENTICATED/.test(t) && t.includes("Hồ sơ cần nộp") && /Đăng nhập lại/.test(link), t.slice(0, 160));
  int("Expired session: the turn does not promise to keep the question across sign-in", /xóa hội thoại trong phiên này/.test(t) && !/vẫn được giữ/.test(t), t.slice(0, 260));
  p.__dropCookieOnAsk = false;
  await p.evaluate(() => { const r = document.querySelector('[data-a="retry"]'); r.focus(); r.click(); }); await settle(p);
  int("Cookie restored on the same document (no OAuth round-trip, no reload): the stored question can be retried", /ANSWER|ABSTAIN/.test(await lastTurn(p)), "");
  await p.close();
});

await iguard("Learner role", async () => {
  const p = await openHash("#/source?s=DOC-005", 1440, 900, LEARNER);
  const a = await p.evaluate(() => ({ h1: document.querySelector("h1").innerText, sw: !!document.querySelector('button.switch'), adminNav: !!document.querySelector('[data-a="nav"][data-arg="sources"]'), iss: document.documentElement.outerHTML.includes("DATE_ANOMALY") }));
  int("Learner: admin routes fall back to the Chat landing; no switch; no anomaly data", /Tìm học bổng và chương trình trao đổi quốc tế/.test(a.h1) && !a.sw && !a.adminNav && !a.iss, JSON.stringify(a));
  await p.close();
});

await iguard("Identity", async () => {
  const p = await openHash("#/explore");
  const t = await text(p, ".sidebar .profile");
  // v1.2: sign-out is a button (next-auth signOut) in the account menu, no longer a link to /api/auth/signout.
  await clickSel(p, '.sidebar [data-a="acct-toggle"]');
  int("Sidebar shows the signed-in account and a sign-out control in its account menu", t.includes(ADMIN) && !!(await p.$('.sidebar .acct-menu [data-a="signout"]')), t);
  await p.close();
});

await iguard("No session", async () => {
  const p = await newPage(null);
  await p.goto(BASE + "/" + SCOPED, { waitUntil: "load" });
  const a = await p.evaluate(() => ({ signin: !!document.querySelector('[data-a="signin"]'), app: !!document.getElementById("app"), html: document.documentElement.outerHTML.includes("HUST-007"), admin: document.documentElement.outerHTML.includes("DATE_ANOMALY") }));
  // v1.2: was "No session: sign-in only, no app, no data". The owner decision opens the app to guests
  // with the public projection; sign-in is optional and admin data stays out.
  int("No session: the public app with an optional sign-in, no admin data, also on a deep link", a.signin && a.app && a.html && !a.admin, JSON.stringify(a));
  await p.close();
});

await iguard("SSR", async () => {
  const p = await newPage(ADMIN);
  await p.setJavaScriptEnabled(false);
  await p.goto(BASE + "/", { waitUntil: "load" });
  const ssrOk = await p.evaluate(() => !!document.querySelector("h1") && document.body.innerText.length > 200);
  int("Server-rendered page is readable without scripts", ssrOk, "GET / only");
  out.noScript.ssrChecks.push({ url: "/", scriptsDisabled: true, pass: ssrOk, covers: "the server-rendered default route only" });
  await p.close();
});

await iguard("Robust links", async () => {
  const p = await openHash("#/chat?p=%E0%A4%A&e=API&l=999&lb=E1");
  const a = await p.evaluate(() => ({ dialogs: document.querySelectorAll('[role="dialog"]').length, inert: document.querySelector(".shell").hasAttribute("inert"), h1: !!document.querySelector("h1") }));
  int("Malformed link or a citation from an old session leaves no stale dialog", !a.dialogs && !a.inert && a.h1 && !p.__errs.length, JSON.stringify(a));
  await p.close();
  const q = await openHash("#/explore?e=NOPE-1");
  int("Unknown source link leaves no stale dialog", await q.evaluate(() => !document.querySelector('[role="dialog"]') && !document.querySelector(".shell").hasAttribute("inert")), "");
  await q.close();
});

await iguard("Withheld and kept links", async () => {
  const drawer = async (id, email) => {
    const p = await openHash("#/explore?e=" + id, 1440, 900, email);
    const a = await p.evaluate((want) => { const d = document.querySelector(".drawer"); return { open: !!d, link: !!d && [...d.querySelectorAll("a[href]")].some((x) => /Mở nguồn gốc/.test(x.textContent)), note: !!d && /Liên kết gốc không hiển thị trong bản này/.test(d.innerText), source: !!d && d.innerText.includes(want), unverified: !!d && /Liên kết chưa được xác minh/.test(d.innerText), checked: !!d && /Liên kết đã được đối chiếu ngày 2026-11-05/.test(d.innerText), content: !!d && /Xác minh nội dung: CONTENT_VERIFIED/.test(d.innerText), notRefuted: !!d && /không phủ nhận nội dung nguồn/.test(d.innerText) }; }, id);
    await p.close();
    return a;
  };
  for (const email of [LEARNER, ADMIN]) {
    for (const id of ["DOC-017", "DOC-020", "DOC-025", "HUST-026"]) {
      const a = await drawer(id, email);
      if (email === ADMIN) int(`F-01 ${id} (admin): drawer opens with the source record and no link`, a.open && a.source && !a.link && a.note && !a.unverified && !a.checked, JSON.stringify(a));
      // V12-SEC-01: was the same check for the learner. These records are PENDING or REJECTED, so the
      // publication manifest does not list them: a non-admin page does not have the record at all.
      else int(`F-01 ${id} (non-admin, V12-SEC-01 publication): the unpublished record does not open at all`, !a.open && !a.source && !a.link, JSON.stringify(a));
    }
    for (const id of ["DOC-016", "V21-016", "V21-018"]) {
      const a = await drawer(id, email);
      if (email === ADMIN) int(`F-01 ${id} (admin): the link stays, labelled unverified, content verification apart`, a.open && a.source && a.link && !a.note && a.unverified && a.content && a.notRefuted, JSON.stringify(a));
      // v1.2: was the same check for the learner. The public projection (every non-admin visitor) shows
      // a link only when its audit is VERIFIED, so an unverified link is now withheld there.
      // V12-SEC-01: the content-verification code is not a published field either, so its tag is absent.
      else int(`F-01 ${id} (non-admin, v1.2 public projection): the record stays, the unverified link and the QA code are withheld`, a.open && a.source && !a.link && a.note && !a.unverified && !a.content, JSON.stringify(a));
    }
  }
});

await iguard("UX-01 other screens", async () => {
  const ok = await (async () => { const p = await openHash("#/explore?e=HUST-001"); const t = await text(p, ".drawer"); await p.close(); return t; })();
  int("UX-01: a checked link says so, with its date", /Liên kết đã được đối chiếu ngày 2026-11-05/.test(ok) && !/chưa được xác minh/.test(ok), "");
  const a = await openHash("#/source?s=DOC-016"); const t = await text(a, "main"); await a.close();
  int("UX-01 on S-A03: the unverified link is labelled there too", /Liên kết chưa được xác minh/.test(t) && /Mở tệp gốc/.test(t), "");
  for (const [w, h] of [[390, 844], [360, 800]]) {
    // v1.2: the unverified link and its label now reach the admin projection only, so the layout check uses it.
    const p = await openHash("#/explore?e=DOC-016", w, h, ADMIN);
    const g = await p.evaluate(() => { const d = document.querySelector(".drawer"), s = d.querySelector(".link-state"), r = s.getBoundingClientRect(), dr = d.getBoundingClientRect(); return { sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, dsw: d.scrollWidth, dcw: d.clientWidth, inside: r.left >= dr.left && r.right <= dr.right }; });
    await p.close();
    int(`UX-01 at ${w}px: the label stays inside the drawer`, g.sw === g.cw && g.dsw === g.dcw && g.inside, JSON.stringify(g));
  }
});

await iguard("UX-03 and UX-04", async () => {
  const CODES_TEXT = /_HTML\b|EXPECTED_PDF|LINK_LANDING_PAGE|FORM_WITH_POLICY|HOSTED_TRANSLATION|HOST_LABS|APPLICATION_(FORM|GUIDELINES)|Official HTML|Official FAQ/;
  const CODES = /\bUNKNOWN\b|\bUNVERIFIED\b|[A-Z]+_HTML\b|EXPECTED_PDF|LINK_LANDING_PAGE|FORM_WITH_POLICY|HOSTED_TRANSLATION|HOST_LABS|APPLICATION_(FORM|GUIDELINES)|Official HTML|Official FAQ/;
  const p = await openHash("#/explore", 1440, 900, ADMIN);
  const bad = [];
  for (const d of data.docs) {
    await p.evaluate((id) => { location.hash = "#/explore?e=" + id; }, d.id); await sleep(40);
    const meta = await p.evaluate(() => document.querySelector(".drawer dl.meta")?.innerText ?? "");
    if (!meta) { bad.push(d.id + ": no drawer"); continue; }
    if (CODES.test(meta)) bad.push(d.id + ": code " + CODES.exec(meta)[0]);
    const row = (name) => new RegExp(name + "\\s+(.+)").exec(meta)?.[1];
    if (d.pub === "UNKNOWN" && row("Ngày công bố") !== "Chưa xác minh") bad.push(d.id + ": pub");
    if (d.eff === "UNKNOWN" && row("Ngày hiệu lực") !== "Chưa xác minh") bad.push(d.id + ": eff");
    if (/^\d{4}-\d{2}-\d{2}$/.test(d.pub) && row("Ngày công bố") !== d.pub) bad.push(d.id + ": a verified pub changed");
    if (/^\d{4}-\d{2}-\d{2}$/.test(d.eff) && row("Ngày hiệu lực") !== d.eff) bad.push(d.id + ": a verified eff changed");
  }
  await p.close();
  int("UX-03, UX-04: all 71 source drawers show dates and types in words, verified dates unchanged", !bad.length, bad.slice(0, 8).join("; "));
  const a = await openHash("#/source?s=DOC-016"); const t = await text(a, "main"); await a.close();
  int("UX-03, UX-04 on S-A03: same words as the drawer", /Câu hỏi thường gặp/.test(t) && !/FAQ_HTML/.test(t) && /Ngày công bố\s+Chưa xác minh/.test(t) && /Ngày hiệu lực\s+Chưa xác minh/.test(t), "");
  const s = await openHash("#/sources");
  const o = await s.evaluate(() => [...document.querySelectorAll("#reg-type option")].map((x) => x.textContent));
  int("UX-04 on S-A02: the type filter lists words, each once", o.includes("Câu hỏi thường gặp") && !o.some((x) => CODES_TEXT.test(x)) && new Set(o).size === o.length, o.join(" | ").slice(0, 200));
  await s.select("#reg-type", "Câu hỏi thường gặp"); await sleep(120);
  const n = await s.evaluate(() => document.querySelectorAll("tbody tr").length);
  int("UX-04 on S-A02: filtering by a shared label finds every code behind it", n === data.docs.filter((d) => ["FAQ_HTML", "Official FAQ"].includes(d.type)).length, String(n));
  const fm = await s.evaluate(() => document.querySelector("tbody small")?.innerText ?? "");
  int("UX-04 on S-A02: the list shows the format in words", /Trang web|Tài liệu PDF/.test(fm), fm);
  await s.close();
  // V12-SEC-01: DOC-017 is PENDING and therefore not published; the failed-download wording is
  // checked where the record exists, the admin projection (it was the learner before).
  const f = await openHash("#/explore?e=DOC-017", 1440, 900, ADMIN);
  const k = await f.evaluate(() => document.querySelector(".drawer dl.meta").innerText);
  await f.close();
  int("UX-04: a failed download is not shown as a web page", /Tài liệu PDF dự kiến, chưa tải được/.test(k) && !/Trang web/.test(k), "");
});

await iguard("UX-05", async () => {
  for (const [route, h] of [["#/sources", "Danh mục"], ["#/source?s=DOC-005", "Chi tiết"], ["#/approval?s=DOC-005", "Phê duyệt"], ["#/builds", "Bản dựng"]]) {
    const p = await openHash(route);
    const a = await p.evaluate(() => ({ eyebrow: document.querySelector("main .eyebrow")?.innerText ?? "", body: document.body.innerText, title: document.title, sw: document.querySelector(".sidebar .switch small")?.innerText ?? "", current: document.querySelector('.sidebar [aria-current="page"]')?.innerText ?? "", crumb: document.querySelector(".crumb-root")?.innerText ?? "" }));
    await p.close();
    int(`UX-05 ${route}: one role label, no competing one`, a.eyebrow.toLowerCase() === "quản trị minh họa" && !/knowledge desk|vai trò giả lập|vai trò minh họa/i.test(a.body) && a.sw === "Quản trị minh họa" && a.crumb === "Quản trị" && a.current.length > 0 && !/S-[UA]\d/.test(a.title), JSON.stringify({ e: a.eyebrow, s: a.sw, t: a.title }));
  }
  const q = await openHash("#/sources", 1440, 900, LEARNER);
  const l = await q.evaluate(() => document.body.innerText);
  await q.close();
  int("UX-05: a learner sees no admin role label", !/quản trị minh họa/i.test(l), "");
});

for (const [w, h] of [[1440, 900], [768, 1024], [390, 844], [360, 800]]) {
  await iguard(`UX-06 ${w}`, async () => {
    const p = await openHash("#/explore", w, h, LEARNER);
    const normal = await p.evaluate(() => { const g = document.querySelector(".prog-grid"), n = document.querySelector(".policy"); return n.compareDocumentPosition(g) & Node.DOCUMENT_POSITION_FOLLOWING; });
    await p.type("#ex-q", "zzzzzz"); await sleep(150);
    const a = await p.evaluate(() => { const e = document.querySelector("section.empty"), r = document.querySelector(".results"), n = document.querySelector(".policy"); return { h2: e?.querySelector("h2")?.innerText, afterResults: !!(r.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING), beforePolicy: !!(e.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING), policyKept: /DOC-026/.test(n.innerText), count: r.innerText, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }; });
    int(`UX-06 ${w}: empty state after the count and before the policy note, nothing lost`, a.h2 === "Không tìm thấy chương trình phù hợp với bộ lọc hiện tại." && a.afterResults && a.beforePolicy && a.policyKept && /0 \/ 22/.test(a.count) && /Xóa (bộ )?lọc/.test(a.count) && a.sw === a.cw && !!normal, JSON.stringify(a));
    await p.focus('section.empty [data-a="ex-clear"]');
    await p.keyboard.press("Enter"); await sleep(200);
    const b = await p.evaluate(() => ({ cards: document.querySelectorAll(".prog").length, focus: document.activeElement?.id, value: document.querySelector("#ex-q").value, empty: !!document.querySelector("section.empty") }));
    int(`UX-06 ${w}: Xóa lọc works by keyboard and focus goes to the search box`, b.cards === 22 && b.focus === "ex-q" && b.value === "" && !b.empty && !p.__errs.length, JSON.stringify(b));
    await p.close();
  });
}

await iguard("ISS-002 first line", async () => {
  const p = await openHash("#/source?s=HUST-007");
  const t = await text(p, "main");
  await p.close();
  int("ISS-002 on S-A03: 10.04.2025 (Thứ Sáu), CONFLICT_CANDIDATE, no corrected year", t.includes("10.04.2025 (Thứ Sáu)") && !t.includes("10.04.2026") && t.includes("CONFLICT_CANDIDATE"), "");
  const q = await openHash("#/source?s=HUST-007", 1440, 900, LEARNER);
  const has = await q.evaluate(() => document.documentElement.outerHTML.includes("10.04.2025"));
  await q.close();
  int("ISS-002 line does not reach a learner", !has, "");
});

await iguard("Reload", async () => {
  const p = await openHash(SCOPED);
  await askNow(p, "Hồ sơ cần nộp gồm những gì?");
  await p.reload({ waitUntil: "load" }); await hydrated(p); await sleep(80);
  const a = await p.evaluate(() => ({ turns: document.querySelectorAll(".turn").length, p: document.querySelector("#scope-p").value }));
  int("Reload clears the conversation and keeps the linked scope", a.turns === 0 && a.p === "HUST-007", JSON.stringify(a));
  await p.close();
});

await iguard("Disabled demo controls", async () => {
  const p = await openHash(SCOPED);
  int("Prototype scenario select is gone", !(await p.$("#chat-mode")), "");
  const q = await openHash(SCOPED + "&demo=1");
  int("?demo=1 seeds nothing", (await q.$$eval(".turn", (x) => x.length)) === 0, "");
  await p.close(); await q.close();
});

// G. UI v1.1 acceptance (SCHOLARLENS_UIUX_V1_1 handoff, AC-01 to AC-12). Learner account throughout.
out.v11 = [];
const v11 = (id, pass, detail) => out.v11.push({ id, pass: !!pass, detail: detail ?? "" });
async function vguard(id, fn) { try { await fn(); } catch (x) { v11(id, false, "threw: " + x.message.slice(0, 180)); } }
const VP5 = [...VP, [320, 568]];
for (const [w, h] of VP5) {
  await vguard(`AC-01 ${w}`, async () => {
    const p = await openHash("#/chat", w, h, LEARNER);
    const a = await p.evaluate(() => {
      const vis = (e) => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden";
      const navs = [...document.querySelectorAll("nav")].filter(vis);
      return navs.map((n) => [...n.querySelectorAll("button")].filter(vis).map((b) => b.innerText.trim()));
    });
    v11(`AC-01 ${w}x${h}: one visible primary nav with exactly Khám phá and Chat AI`, a.length === 1 && a[0].join("|") === "Khám phá|Chat AI", JSON.stringify(a));
    await p.close();
  });
  await vguard(`AC-02 ${w}`, async () => {
    const p = await openHash("#/chat", w, h, LEARNER);
    const a = await p.evaluate(() => {
      const bn = document.querySelector(".bottom-nav"), limit = bn && bn.getClientRects().length ? bn.getBoundingClientRect().top : innerHeight;
      const r = (s) => document.querySelector(s)?.getBoundingClientRect();
      const prompts = [...document.querySelectorAll(".prompts .chip")].map((b) => ({ t: b.innerText, bottom: b.getBoundingClientRect().bottom }));
      return { h1: document.querySelector("h1").innerText, composer: r("#chat-input")?.bottom, prompts, explore: r('.landing-more [data-a="nav"][data-arg="explore"]')?.bottom, limit, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, details: document.querySelectorAll("main details").length };
    });
    const inView = (y) => y != null && y <= a.limit + 0.5;
    const pass = /Tìm học bổng và chương trình trao đổi quốc tế/.test(a.h1) && a.prompts.length === 3 && a.prompts.map((x) => x.t).join("|") === "Tìm chương trình phù hợp với tôi|Tôi có đáp ứng điều kiện của chương trình này không?|So sánh hai chương trình" && !a.details && a.sw <= a.cw && (w < 390 || (inView(a.composer) && a.prompts.every((x) => inView(x.bottom)) && inView(a.explore)));
    v11(`AC-02 ${w}x${h}: landing shows the composer, three open prompts and the Explore entry${w < 390 ? " (no overflow; first-screen fit not required below 390)" : " in the first screen"}`, pass, JSON.stringify(a));
    await p.close();
  });
}
await vguard("AC-02 prompts", async () => {
  const p = await openHash("#/chat", 1440, 900, LEARNER);
  const before = proxied.length;
  await clickSel(p, '.prompts [data-a="prefill"][data-arg="eligibility"]'); await sleep(90);
  const a = await p.evaluate(() => ({ v: document.querySelector("#chat-input").value, focus: document.activeElement.id, hint: document.querySelector(".composer-hint")?.innerText ?? "", turns: document.querySelectorAll(".turn").length }));
  v11("AC-02 eligibility prompt without a programme: prefilled, focus on the programme picker, nothing sent", /điều kiện/.test(a.v) && a.focus === "scope-p" && /Chọn chương trình/.test(a.hint) && /không suy ra hồ sơ cá nhân/.test(a.hint) && !a.turns && proxied.length === before, JSON.stringify(a));
  await clickSel(p, '.prompts [data-a="prefill"][data-arg="compare"]'); await sleep(90);
  const c = await p.evaluate(() => ({ v: document.querySelector("#chat-input").value, hint: document.querySelector(".composer-hint")?.innerText ?? "" }));
  v11("AC-02 compare prompt: prefilled with an honest limit, no invented pair", /^So sánh hai chương trình: $/.test(c.v) && /chưa so sánh hai chương trình/.test(c.hint) && proxied.length === before, JSON.stringify(c));
  await clickSel(p, '.prompts [data-a="find-level"]'); await sleep(150);
  const e = await p.evaluate(() => ({ h1: document.querySelector("h1").innerText, focus: document.activeElement.id, hash: location.hash }));
  v11("AC-02 find prompt: opens Explore with focus on the level filter, no AI call", /Khám phá/.test(e.h1) && e.focus === "ex-level" && /#\/explore/.test(e.hash) && proxied.length === before, JSON.stringify(e));
  await p.close();
});
for (const [w, h] of [[1440, 900], [390, 844], [360, 800]]) {
  await vguard(`AC-03 ${w}`, async () => {
    const p = await openHash(SCOPED, w, h, LEARNER);
    faults.push("valid");
    await p.focus("#chat-input"); await p.keyboard.type("Hồ sơ cần nộp gồm những gì?"); await p.keyboard.press("Enter"); await settle(p);
    await p.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight)); await sleep(80);
    const a = await p.evaluate(() => {
      const c = document.querySelector("#chat-input").getBoundingClientRect(), bn = document.querySelector(".bottom-nav");
      const navTop = bn && bn.getClientRects().length ? bn.getBoundingClientRect().top : innerHeight;
      return { hero: !!document.querySelector(".hero"), prompts: !!document.querySelector(".prompts"), bar: document.querySelector(".chat-bar h1")?.innerText, composerBottom: c.bottom, navTop, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth };
    });
    await p.focus("#chat-input"); await p.keyboard.type("Hỏi tiếp"); await sleep(40);
    const typed = await p.$eval("#chat-input", (x) => x.value);
    v11(`AC-03 ${w}x${h}: after sending, hero and prompts go, composer stays usable and above the bottom bar`, !a.hero && !a.prompts && a.bar === "Chat AI" && a.composerBottom <= a.navTop + 0.5 && a.sw <= a.cw && typed === "Hỏi tiếp", JSON.stringify(a));
    await p.close();
  });
}
await vguard("AC-04", async () => {
  const p = await openHash("#/explore", 1440, 900, LEARNER);
  const a = await p.evaluate(() => ({ selects: [...document.querySelectorAll(".ex-controls select")].map((s) => s.id), search: !!document.querySelector("#ex-q"), tabs: document.querySelectorAll(".ex-controls .tab").length }));
  const countries = new Set(data.programmes.map((x) => x.country)).size;
  v11("AC-04: search, type chips and at most two selects; country only because the data has several countries", a.search && a.tabs === 4 && a.selects.join() === (countries > 1 ? "ex-level,ex-country" : "ex-level"), JSON.stringify({ ...a, countries }));
  await p.close();
  const m = await openHash("#/explore", 390, 844, LEARNER);
  const hidden = await m.evaluate(() => !document.querySelector("#ex-level").getClientRects().length);
  await clickSel(m, '[data-a="ex-filters"]');
  const shown = await m.evaluate(() => ({ vis: document.querySelector("#ex-level").getClientRects().length > 0, focus: document.activeElement.id, exp: document.querySelector('[data-a="ex-filters"]').getAttribute("aria-expanded") }));
  v11("AC-04 390: filters sit behind one Bộ lọc button that moves focus to them", hidden && shown.vis && shown.focus === "ex-level" && shown.exp === "true", JSON.stringify(shown));
  await m.close();
});
await vguard("AC-05", async () => {
  const p = await openHash("#/explore", 1440, 900, LEARNER);
  const cards = await p.$$eval(".prog", (x) => x.map((c) => ({ h: c.querySelector("h3").innerText, dt: [...c.querySelectorAll("dt")].map((d) => d.innerText.toLowerCase()), dd: [...c.querySelectorAll("dd")].map((d) => d.innerText), btn: [...c.querySelectorAll("button")].map((b) => b.innerText.trim()) })));
  const bad = cards.filter((c) => c.dt.join("|") !== "quốc gia|bậc học|mức tài trợ|kỳ tuyển|hạn nộp" || c.dd[2] !== "Chưa có dữ liệu xác minh" || c.dd[4] !== "Chưa xác minh hạn nộp" || c.btn.join("|") !== "Xem chi tiết|Mở Chat về chương trình này");
  const text0 = await text(p, ".prog-grid");
  v11("AC-05: 22 cards, each with the same five facts, missing funding and deadline said as such, two actions", cards.length === 22 && !bad.length && !/toàn phần|đang mở|full/i.test(text0), JSON.stringify(bad.slice(0, 2)));
  await p.close();
});
await vguard("AC-06", async () => {
  const p = await openHash("#/explore", 1440, 900, LEARNER);
  await p.select("#ex-level", "Thạc sĩ"); await sleep(90);
  const n = await p.$$eval(".prog", (x) => x.length);
  const last = await p.$$eval('.prog [data-a="detail"]', (x) => x[x.length - 1].dataset.arg);
  await p.evaluate((id) => document.querySelector(`[data-a="detail"][data-arg="${id}"]`).scrollIntoView({ block: "center", behavior: "instant" }), last); await sleep(60);
  const y0 = await p.evaluate(() => scrollY);
  await clickSel(p, `[data-a="detail"][data-arg="${last}"]`); await sleep(150);
  const d = await p.evaluate(() => ({ h1: document.querySelector("h1").innerText, focus: document.activeElement.tagName, sections: [...document.querySelectorAll("main h2")].map((x) => x.innerText) }));
  await clickSel(p, '[data-a="detail-back"]'); await sleep(200);
  const b = await p.evaluate(() => ({ y: scrollY, level: document.querySelector("#ex-level").value, n: document.querySelectorAll(".prog").length, focus: document.activeElement.dataset?.arg }));
  await clickSel(p, `[data-a="detail"][data-arg="${last}"]`); await sleep(150);
  await p.goBack(); await sleep(200);
  const g = await p.evaluate(() => ({ y: scrollY, n: document.querySelectorAll(".prog").length, focus: document.activeElement.dataset?.arg }));
  const want = ["Tổng quan chương trình", "Hạn nộp và kỳ tuyển", "Mức tài trợ", "Điều kiện ứng tuyển", "Hồ sơ và quy trình ứng tuyển", "Nguồn tham khảo chính thức"];
  v11("AC-06: detail has the six groups and takes focus on its heading", want.every((x) => d.sections.includes(x)) && d.focus === "H1", JSON.stringify(d));
  v11("AC-06: back (button and browser Back) keeps filter, list and position, focus on the card's button", b.level === "Thạc sĩ" && b.n === n && Math.abs(b.y - y0) < 4 && b.focus === last && g.n === n && Math.abs(g.y - y0) < 4 && g.focus === last, JSON.stringify({ y0, b, g }));
  await p.close();
});
await vguard("AC-07", async () => {
  const p = await openHash("#/explore", 1440, 900, LEARNER);
  await clickSel(p, '.prog [data-a="ask"][data-arg="HUST-007"]'); await sleep(150);
  const a = await p.evaluate(() => ({ p: document.querySelector("#scope-p").value, c: document.querySelector("#scope-c").value, note: document.querySelector(".scope-note").innerText }));
  const before = proxied.length;
  faults.push("valid");
  await p.type("#chat-input", "Hồ sơ cần nộp gồm những gì?"); await p.keyboard.press("Enter"); await settle(p);
  const body = JSON.parse(proxied[before] ?? "{}");
  v11("AC-07: card → Chat keeps the programme in the UI, says it is not sent, and the request holds only the question", a.p === "HUST-007" && a.c === "HUST-007" && /chưa được gửi tới AI/.test(a.note) && Object.keys(body).join() === "query" && body.query === "Hồ sơ cần nộp gồm những gì?", JSON.stringify({ a, body }));
  await p.close();
});
JSON_FAULT.listAnswer = [200, answered({ answer: "Câu trả lời trực tiếp [E1][E1].\n- Ý thứ nhất [E1]\n- Ý thứ hai\n\nĐoạn cuối [E1] [E1]" })];
for (const [w, h] of [[1440, 900], [390, 844]]) {
  await vguard(`AC-08/09 ${w}`, async () => {
    const p = await openHash(SCOPED, w, h, LEARNER);
    faults.push("listAnswer");
    await askNow(p, "Tóm tắt thành ba ý");
    const a = await p.evaluate(() => {
      const t = [...document.querySelectorAll(".turn")].pop(), ans = t.querySelector(".answer");
      const vis = (e) => e.getClientRects().length > 0;
      return { lis: ans.querySelectorAll("ul > li").length, rawDash: /(^|\n)- /.test(ans.innerText), inline: ans.querySelectorAll('[data-a="cite"]').length, actions: [...t.querySelectorAll(".a-actions button")].filter(vis).map((b) => b.innerText.trim() || b.getAttribute("aria-label")), text: ans.innerText };
    });
    v11(`AC-08 ${w}: bullets are a real list; only Sao chép and the … button are shown`, a.lis === 2 && !a.rawDash && a.actions.join("|") === "Sao chép|···", JSON.stringify(a));
    v11(`AC-09 ${w}: a citation repeated next to itself is shown once; text is not cut`, a.inline === 3 && /Ý thứ hai/.test(a.text) && /Đoạn cuối/.test(a.text), JSON.stringify({ inline: a.inline }));
    const id = await p.evaluate(() => [...document.querySelectorAll(".turn")].pop().dataset.t);
    await p.focus(`[data-a="more"][data-arg="${id}"]`); await p.keyboard.press("Enter"); await sleep(90);
    const m1 = await p.evaluate(() => ({ items: [...document.querySelectorAll(".more-menu button")].map((b) => b.innerText), focus: !!document.activeElement.closest(".more-menu") }));
    await p.keyboard.press("Escape"); await sleep(90);
    const m2 = await p.evaluate((id) => ({ open: !!document.querySelector(".more-menu"), back: document.activeElement.dataset?.a === "more" && document.activeElement.dataset.arg === id }), id);
    v11(`AC-08 ${w}: … opens a short menu, Escape closes it and returns focus`, m1.items.length === 2 && m1.focus && !m2.open && m2.back, JSON.stringify({ m1, m2 }));
    await p.close();
  });
}
await vguard("AC-12 and history", async () => {
  const p = await openHash(SCOPED, 1440, 900, LEARNER);
  faults.push("valid");
  await askNow(p, "Câu hỏi một");
  await p.focus('[data-a="hist-open"]'); await p.keyboard.press("Enter"); await sleep(90);
  const h1 = await p.evaluate(() => ({ dialog: !!document.querySelector('[aria-labelledby="hist-title"]'), focus: document.activeElement.id, items: [...document.querySelectorAll(".hist-item span")].map((x) => x.innerText), note: document.querySelector("#hist-title").parentElement.innerText }));
  await p.keyboard.press("Escape"); await sleep(90);
  const back = await p.evaluate(() => document.activeElement.dataset?.a);
  await clickSel(p, '[data-a="new-chat"]'); await sleep(90);
  const fresh = await p.evaluate(() => ({ turns: document.querySelectorAll(".turn").length, hero: !!document.querySelector(".hero"), focus: document.activeElement.id }));
  v11("History: opens from a button in Chat, lists this page's questions, says nothing is stored; Escape returns focus", h1.dialog && h1.focus === "hist-close" && h1.items.join() === "Câu hỏi một" && /tải lại trang sẽ xóa/.test(h1.note) && back === "hist-open", JSON.stringify(h1));
  v11("New chat: empty landing, composer focused", fresh.turns === 0 && fresh.hero && fresh.focus === "chat-input", JSON.stringify(fresh));
  await p.close();
});
for (const [w, h] of [[1440, 900], [768, 1024], [390, 844], [360, 800]]) {
  await vguard(`AC-10 ${w}`, async () => {
    const p = await openHash("#/explore?e=DOC-016", w, h, LEARNER);
    const a = await p.evaluate(() => { const d = document.querySelector(".drawer").getBoundingClientRect(); return { w: Math.round(d.width), right: Math.round(d.right), vw: document.documentElement.clientWidth, trust: !!document.querySelector(".trust-list"), focus: document.activeElement.id }; });
    const full = w < 900;
    v11(`AC-10 ${w}x${h}: evidence is ${full ? "full screen" : "a right-side panel"}, with the trust summary and focus on Close`, (full ? a.w === a.vw : a.w < a.vw && a.right === a.vw) && a.trust && a.focus === "dr-close", JSON.stringify(a));
    await p.close();
  });
}

// G2. v1.1 corrective pass: regressions for Codex review F-01 to F-06 (CODEX_UI_V1_1_INDEPENDENT_REVIEW.md).
out.v11fix = [];
const fix = (id, pass, detail) => out.v11fix.push({ id, pass: !!pass, detail: detail ?? "" });
async function fguard(id, fn) { try { await fn(); } catch (x) { fix(id, false, "threw: " + x.message.slice(0, 180)); } }
const CTA = "Mở Chat về chương trình này";
const cardOf = (p, id) => p.evaluate((id) => { const c = document.querySelector(`.prog [data-a="detail"][data-arg="${id}"]`)?.closest(".prog"); return c ? { kind: c.querySelector(".prog-kind").textContent, funding: [...c.querySelectorAll("dd")][2].innerText } : null; }, id);
for (const [w, h] of VP) {
  await fguard(`F-01 ${w}`, async () => {
    const p = await openHash("#/explore", w, h, LEARNER);
    await clickSel(p, '.tab[data-arg="exchange"]');
    const ex = await p.$$eval(".prog", (x) => x.map((c) => { const b = c.querySelector('[data-a="ask"]'); return { v: b.innerText.trim(), n: b.getAttribute("aria-label") }; }));
    const osaka = await cardOf(p, "HUST-009"), ncku = await cardOf(p, "HUST-008");
    const all = await p.evaluate(() => document.querySelector("main").innerText);
    await p.close();
    const kind = (id) => data.cycles.filter((c) => c.pid === id).map((c) => c.kind);
    fix(`F-01 ${w}x${h}: all 9 exchange cards say "${CTA}" and the accessible name starts with it`, ex.length === 9 && ex.every((x) => x.v === CTA && x.n.startsWith(CTA + ": ")) && !/học bổng này/.test(all), JSON.stringify(ex.slice(0, 2)));
    fix(`F-01 ${w}x${h}: Osaka HUST-009 and NCKU HUST-008 keep their metadata kind; funding stays unverified, not "none"`, osaka && ncku && kind("HUST-009").includes(osaka.kind) && /không học bổng/i.test(osaka.kind) && kind("HUST-008").includes(ncku.kind) && /không nhất thiết/i.test(ncku.kind) && osaka.funding === "Chưa có dữ liệu xác minh" && ncku.funding === "Chưa có dữ liệu xác minh", JSON.stringify({ osaka, ncku }));
  });
}
await fguard("F-01 chat and detail", async () => {
  const p = await openHash("#/chat", 1440, 900, LEARNER);
  const l = await p.evaluate(() => ({ h1: document.querySelector("h1").innerText, label: document.querySelector('label[for="scope-p"], #scope-p')?.closest("label")?.innerText.split("\n")[0], text: document.querySelector("main").innerText, ph: document.querySelector("#chat-input").placeholder, clear: null }));
  await p.close();
  fix("F-01 landing names scholarships and exchanges; picker says 'Chương trình đang hỏi'; no shared text calls every programme a scholarship", /học bổng và chương trình trao đổi quốc tế/i.test(l.h1) && l.label === "Chương trình đang hỏi" && !/học bổng (này|đang)|một học bổng/i.test(l.text + l.ph), JSON.stringify(l));
  const d = await openHash("#/detail?p=HUST-009&c=HUST-040", 1440, 900, LEARNER);
  const t = await d.evaluate(() => ({ title: document.querySelector(".detail-head .eyebrow")?.textContent ?? "", cta: document.querySelector('.detail-actions [data-a="ask"]').innerText.trim(), kind: document.querySelector(".detail-head .prog-kind").innerText, text: document.querySelector("main").innerText }));
  await d.close();
  fix("F-01 detail of an exchange without scholarship: visible page label, CTA and kind", t.title === "Chi tiết chương trình" && t.cta === CTA && /không học bổng/i.test(t.kind) && !/học bổng này/.test(t.text), JSON.stringify({ title: t.title, cta: t.cta, kind: t.kind }));
});
await fguard("F-02", async () => {
  const p = await openHash(SCOPED, 1440, 900, LEARNER);
  faults.push("valid");
  await clickSel(p, '.prompts [data-a="prefill"][data-arg="eligibility"]'); await sleep(60);
  await p.focus("#chat-input"); await p.keyboard.press("Enter"); await settle(p);
  const a = await p.evaluate(() => ({ head: document.querySelector(".turn .hust-pointers strong")?.innerText ?? "", cites: [...document.querySelectorAll('.turn .hust-pointers [data-a="cite"]')].map((b) => b.dataset.arg) }));
  fix("F-02: the sent eligibility suggestion points to the eligibility sources (§1), not benefits (§2)", /đối tượng và điều kiện/.test(a.head) && JSON.stringify(a.cites) === JSON.stringify(expectedCites("HUST-007", "eligibility")) && a.cites[0].startsWith("HUST-007|§1"), JSON.stringify(a));
  faults.push("valid");
  await p.evaluate(() => { const t = document.querySelector("#chat-input"); t.focus(); t.select(); });
  await p.keyboard.type("Học bổng và quyền lợi được nêu ở đâu?");
  await p.keyboard.press("Enter"); await settle(p);
  const b2 = await lastCites(p);
  fix("F-02: an edited suggestion is classified again (benefits text gets benefits sources)", JSON.stringify(b2) === JSON.stringify(expectedCites("HUST-007", "benefits")), JSON.stringify(b2));
  await p.close();
});
await fguard("F-03", async () => {
  const p = await openHash("#/detail?p=HUST-009&c=HUST-040", 1440, 900, LEARNER);
  await clickSel(p, '.detail-actions [data-a="ask"]'); await sleep(150);
  const a = await p.evaluate(() => ({ hash: location.hash, p: document.querySelector("#scope-p").value, c: document.querySelector("#scope-c").value, note: document.querySelector(".scope-note").innerText }));
  fix("F-03: Detail (Osaka, 2027) → Chat keeps programme and cycle in the URL and the picker, and says they are not sent", /p=HUST-009/.test(a.hash) && /c=HUST-040/.test(a.hash) && a.p === "HUST-009" && a.c === "HUST-040" && /chưa được gửi tới AI/.test(a.note), JSON.stringify(a));
  await p.select("#scope-p", "HUST-007"); await sleep(90);
  const s1 = await p.evaluate(() => ({ c: document.querySelector("#scope-c").value, hash: location.hash }));
  await p.select("#scope-p", "HUST-009"); await sleep(90);
  const s2 = await p.evaluate(() => ({ c: document.querySelector("#scope-c").value, hash: location.hash }));
  fix("F-03: switching programme drops a cycle of the other programme and guesses none among several", s1.c === "HUST-007" && s2.c === "" && !/c=/.test(s2.hash), JSON.stringify({ s1, s2 }));
  await p.close();
  const q = await openHash("#/detail?p=HUST-009", 1440, 900, LEARNER);
  await clickSel(q, '.detail-actions [data-a="ask"]'); await sleep(150);
  const n = await q.evaluate(() => ({ c: document.querySelector("#scope-c").value, hash: location.hash }));
  fix("F-03: no cycle chosen in Detail → none in Chat", n.c === "" && !/c=/.test(n.hash), JSON.stringify(n));
  await q.close();
});
for (const [w, h] of [[1440, 900], [390, 844]]) {
  await fguard(`F-04 ${w}`, async () => {
    const p = await openHash("#/explore", w, h, LEARNER);
    if (w < 700) await clickSel(p, '[data-a="ex-filters"]');
    await p.select("#ex-level", "Thạc sĩ"); await sleep(90);
    await p.evaluate(() => document.querySelector('.prog [data-a="detail"][data-arg="HUST-008"]').scrollIntoView({ block: "center", behavior: "instant" })); await sleep(60);
    const y0 = await p.evaluate(() => scrollY);
    await clickSel(p, '.prog [data-a="detail"][data-arg="HUST-008"]'); await sleep(150);
    await p.goBack(); await sleep(220);
    const a = await p.evaluate(() => ({ a: document.activeElement.dataset?.a, arg: document.activeElement.dataset?.arg, tag: document.activeElement.tagName, level: document.querySelector("#ex-level").value, y: scrollY, hash: location.hash }));
    fix(`F-04 ${w}x${h}: first browser Back from Detail puts focus on the card that opened it; filter and position kept`, a.a === "detail" && a.arg === "HUST-008" && a.level === "Thạc sĩ" && Math.abs(a.y - y0) < 4, JSON.stringify({ y0, ...a }));
    await p.close();
  });
}
await fguard("F-04 fallback", async () => {
  const p = await openHash("#/detail?p=HUST-007&c=HUST-007", 1440, 900, LEARNER);
  await clickSel(p, '.detail-actions [data-a="ex-save"]'); await sleep(500); // v1.2: stored through /api/saved
  await p.evaluate(() => { location.hash = "#/saved?p=HUST-007&c=HUST-007"; }); await sleep(150);
  await clickSel(p, '.prog [data-a="detail"][data-arg="HUST-007"]'); await sleep(150);
  await clickSel(p, '.detail-actions [data-a="ex-save"]'); await sleep(500); // unsaved: the card leaves the saved list
  await p.goBack(); await sleep(200);
  const a = await p.evaluate(() => ({ tag: document.activeElement.tagName, h1: document.querySelector("h1").innerText, cards: document.querySelectorAll(".prog").length }));
  fix("F-04 fallback: when the opening card is gone, focus goes to the list heading", a.tag === "H1" && a.cards === 0 && /đã lưu/i.test(a.h1), JSON.stringify(a));
  await p.close();
});
await fguard("F-05 names", async () => {
  for (const hash of ["#/explore", "#/detail?p=HUST-009&c=HUST-040"]) {
    const p = await openHash(hash, 1440, 900, LEARNER);
    const bad = await p.evaluate(() => [...document.querySelectorAll("main button[aria-label], main a[aria-label]")].filter((b) => { const v = b.innerText.replace(/\s+/g, " ").trim(); return v && !b.getAttribute("aria-label").toLowerCase().includes(v.toLowerCase()); }).map((b) => b.innerText.trim() + " ≠ " + b.getAttribute("aria-label")));
    fix(`F-05 ${hash}: every labelled control's accessible name contains its visible text`, !bad.length, bad.slice(0, 3).join(" ; "));
    await p.close();
  }
});
for (const [label, hash, w, h, prep] of [
  ["detail", "#/detail?p=HUST-009&c=HUST-040", 1440, 900], ["detail", "#/detail?p=HUST-009&c=HUST-040", 768, 1024], ["detail", "#/detail?p=HUST-008", 390, 844], ["detail", "#/detail?p=HUST-007&c=HUST-007", 360, 800],
  ["chat landing", "#/chat", 1440, 900], ["chat landing", "#/chat", 390, 844],
  ["explore filters", "#/explore", 390, 844, async (p) => clickSel(p, '[data-a="ex-filters"]')],
  ["history", SCOPED, 1440, 900, async (p) => { faults.push("valid"); await askNow(p, "Câu hỏi một"); await clickSel(p, '[data-a="hist-open"]'); }],
  ["answer menu", SCOPED, 390, 844, async (p) => { faults.push("valid"); await askNow(p, "Câu hỏi một"); await clickSel(p, '[data-a="more"]'); }],
]) {
  await fguard(`F-05 axe ${label} ${w}`, async () => {
    const p = await openHash(hash, w, h, LEARNER);
    if (prep) await prep(p);
    await scan(p, "v1.1 " + label, `${w}x${h}`);
    const last = out.axe[out.axe.length - 1];
    fix(`F-05 axe (${AXE_TAGS.join(",")}) ${label} ${w}x${h}: no violation, in particular no label-content-name-mismatch`, last.violations.length === 0, JSON.stringify(last.violations));
    await p.close();
  });
}
await fguard("F-06", async () => {
  const p = await openHash("#/chat", 1440, 900, LEARNER);
  const hint = () => p.evaluate(() => document.querySelector("#composer-hint")?.innerText ?? "");
  await clickSel(p, '.prompts [data-a="prefill"][data-arg="eligibility"]');
  const h0 = await hint();
  await p.select("#scope-p", "HUST-009"); await sleep(90);
  const h1 = await hint();
  await p.select("#scope-c", "HUST-040"); await sleep(90);
  const h2 = await hint();
  await clickSel(p, '[data-a="scope-clear"]');
  const h3 = await hint();
  await p.select("#scope-p", "HUST-007"); await sleep(90);
  const h4 = await hint();
  const keep = [h0, h1, h2, h3, h4].every((x) => /không suy ra hồ sơ cá nhân/.test(x));
  fix("F-06: the note follows the scope: choose programme → choose cycle → nothing to choose; clearing asks again", /Chọn chương trình/.test(h0) && !/Chọn chương trình/.test(h1) && /Chọn kỳ tuyển/.test(h1) && !/Chọn/.test(h2) && /Chọn chương trình/.test(h3) && !/Chọn/.test(h4) && keep, JSON.stringify({ h0, h1, h2, h3, h4 }));
  await p.close();
});

// G3. Final rereview F-07: money questions lead to the right HUST source group, checked on the
// sources actually shown (heading, N pointer IDs and locators), the forwarded body and E/N separation.
const MONEY = [
  ["Chương trình trao đổi này hỗ trợ kinh phí như thế nào?", "benefits", /học bổng và quyền lợi/],
  ["Sinh viên được hỗ trợ kinh phí gì khi tham gia chương trình này?", "benefits", /học bổng và quyền lợi/],
  ["Có học bổng hoặc hỗ trợ sinh hoạt phí không?", "benefits", /học bổng và quyền lợi/],
  ["Phí ký túc xá bao nhiêu?", "obligations", /nghĩa vụ, phí và bảo hiểm/],
  ["Học bổng này có những khoản phí hoặc bảo hiểm nào phải đóng?", "obligations", /nghĩa vụ, phí và bảo hiểm/],
];
for (const [pid, cid] of [["HUST-007", "HUST-007"], ["HUST-003", "HUST-003"], ["HUST-009", "HUST-040"]]) {
  for (const [w, h] of [[1440, 900], [390, 844]]) {
    await fguard(`F-07 ${pid} ${w}`, async () => {
      const p = await openHash(`#/chat?p=${pid}&c=${cid}`, w, h, LEARNER);
      const bad = [];
      for (const [q, cat, head] of MONEY) {
        const sent = proxied.length;
        faults.push("valid");
        await askNow(p, q);
        const t = await p.evaluate(() => {
          const turn = [...document.querySelectorAll(".turn")].pop(), box = turn.querySelector(".hust-pointers");
          const args = [...turn.querySelectorAll('[data-a="cite"]')].map((b) => b.dataset.arg);
          return { head: box?.querySelector("strong")?.innerText ?? "", lines: [...(box?.querySelectorAll(".ref-line .mono") ?? [])].map((x) => x.innerText), n: [...(box?.querySelectorAll('[data-a="cite"]') ?? [])].map((b) => b.dataset.arg), e: args.filter((a) => a.startsWith("API|")), eInBox: !!box?.querySelector('[data-a="cite"][data-arg^="API|"]') };
        });
        const want = expectedCites(cid, cat), body = proxied[sent] ? JSON.parse(proxied[sent]) : null;
        const nDocs = t.n.map((a) => data.docs.find((d) => d.id === a.split("|")[0]));
        const ok = head.test(t.head) && JSON.stringify(t.n) === JSON.stringify(want) && want.length > 0 && nDocs.every((d) => d && d.pid === pid)
          && body && Object.keys(body).join() === "query" && body.query === q && t.e.length > 0 && !t.eInBox && t.n.every((a) => !a.startsWith("API|"));
        if (!ok) bad.push({ q, cat, ...t, want, body });
      }
      fix(`F-07 ${pid}/${cid} ${w}x${h}: funding → benefits sources, fees to pay → obligations sources; question sent unchanged; E and N apart`, !bad.length, JSON.stringify(bad.slice(0, 2)));
      await p.close();
    });
  }
}
await fguard("F-07 keeps F-02", async () => {
  const p = await openHash(SCOPED, 1440, 900, LEARNER);
  faults.push("valid");
  await askNow(p, "Điều kiện nhận học bổng hỗ trợ kinh phí là gì?");
  const n = await lastCites(p);
  fix("F-07 keeps F-02: an eligibility question naming funding still gets eligibility sources", JSON.stringify(n) === JSON.stringify(expectedCites("HUST-007", "eligibility")), JSON.stringify(n));
  await p.close();
});

// G4. F-08 and the classifier audit: restriction questions get eligibility sources, due-date and
// submission questions keep theirs. The eligibility pointers are also compared with the list written
// independently in the F-08 task (source and locator), not only with expectedCites().
const ELIG_FIXED = { "HUST-007": ["HUST-007|§1"], "HUST-003": ["HUST-003|§2", "V21-002|§3.2", "V21-004|§3.2"], "HUST-040": ["DOC-015|§1"] };
const F08 = [
  ["Chương trình có hạn chế đối tượng tham gia không?", "eligibility", /đối tượng và điều kiện/],
  ["Điều kiện tham gia có hạn chế đối với sinh viên năm nhất không?", "eligibility", /đối tượng và điều kiện/],
  ["Có giới hạn độ tuổi ứng tuyển không?", "eligibility", /đối tượng và điều kiện/],
  ["Hạn nộp hồ sơ là khi nào?", "deadlines", /mốc thời gian/],
  ["Nộp hồ sơ ở đâu?", "process", /quy trình nộp/],
];
for (const [pid, cid] of [["HUST-007", "HUST-007"], ["HUST-003", "HUST-003"], ["HUST-009", "HUST-040"]]) {
  for (const [w, h] of [[1440, 900], [390, 844]]) {
    await fguard(`F-08 ${pid} ${w}`, async () => {
      const p = await openHash(`#/chat?p=${pid}&c=${cid}`, w, h, LEARNER);
      const bad = [];
      for (const [q, cat, head] of F08) {
        const sent = proxied.length;
        faults.push("valid");
        await askNow(p, q);
        const t = await p.evaluate(() => {
          const turn = [...document.querySelectorAll(".turn")].pop(), box = turn.querySelector(".hust-pointers");
          return { head: box?.querySelector("strong")?.innerText ?? "", n: [...(box?.querySelectorAll('[data-a="cite"]') ?? [])].map((b) => b.dataset.arg), e: [...turn.querySelectorAll('[data-a="cite"][data-arg^="API|"]')].length, eInBox: !!box?.querySelector('[data-a="cite"][data-arg^="API|"]') };
        });
        const want = expectedCites(cid, cat), body = proxied[sent] ? JSON.parse(proxied[sent]) : null;
        const fixedOk = cat !== "eligibility" || JSON.stringify(t.n.map((a) => a.split("|").slice(0, 2).join("|"))) === JSON.stringify(ELIG_FIXED[cid]);
        const ok = head.test(t.head) && want.length > 0 && JSON.stringify(t.n) === JSON.stringify(want) && fixedOk
          && body && Object.keys(body).join() === "query" && body.query === q && t.e > 0 && !t.eInBox;
        if (!ok) bad.push({ q, cat, ...t, want, body });
      }
      fix(`F-08 ${pid}/${cid} ${w}x${h}: restriction → eligibility sources (fixed list), due date → deadlines, where to submit → process; query unchanged; E/N apart`, !bad.length, JSON.stringify(bad.slice(0, 2)));
      await p.close();
    });
  }
}

await b.close();
stopServers();
await db.stop();
out.proxied = { calls: proxied.length, bodiesWithAnythingButQuery: proxied.filter((x) => Object.keys(JSON.parse(x)).join() !== "query").length };
const incompleteOf = (re) => out.axeIncomplete.filter((x) => re.test(x.why ?? "")).length;
out.contrastIncomplete = { nodes: out.axeIncomplete.length, overlap: incompleteOf(/overlap/i), gradient: incompleteOf(/gradient/i), status: "NOT_CONCLUDED", note: "axe could not decide these nodes. They are not counted as pass or as a contrast failure; a manual or pixel check is still needed." };
fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
const vf = out.viewport.filter((x) => !x.pass), cf = out.content.filter((x) => !x.pass), itf = out.interactions.filter((x) => !x.pass), ax = out.axe.filter((x) => x.violations.length);
console.log(`viewport: ${out.viewport.length - vf.length}/${out.viewport.length} pass`);
vf.forEach((x) => console.log(" VP FAIL", x.screen, x.viewport, JSON.stringify({ sw: x.sw, cw: x.cw, off: x.offenders, clip: x.clipped, broken: x.broken, side: x.sidebar, menu: x.menu, strip: x.strip, font: x.font, ext: x.external, err: x.errors })));
console.log(`content: ${out.content.length - cf.length}/${out.content.length} pass`);
cf.forEach((x) => console.log(" CT FAIL", JSON.stringify(x)));
console.log(`interactions: ${out.interactions.length - itf.length}/${out.interactions.length} pass`);
itf.forEach((x) => console.log(" IT FAIL", x.id, x.detail));
const rf = out.r3.filter((x) => !x.pass);
console.log(`r3 regressions: ${out.r3.length - rf.length}/${out.r3.length} pass`);
rf.forEach((x) => console.log(" R3 FAIL", x.id, String(x.detail).slice(0, 220)));
const inf = out.integration.filter((x) => !x.pass);
console.log(`integration: ${out.integration.length - inf.length}/${out.integration.length} pass`);
inf.forEach((x) => console.log(" INT FAIL", x.id, String(x.detail).slice(0, 220)));
const vv = (out.v11 ?? []).filter((x) => !x.pass);
console.log(`v1.1 acceptance: ${(out.v11 ?? []).length - vv.length}/${(out.v11 ?? []).length} pass`);
vv.forEach((x) => console.log(" V11 FAIL", x.id, String(x.detail).slice(0, 220)));
const vf2 = (out.v11fix ?? []).filter((x) => !x.pass);
console.log(`v1.1 corrective regressions: ${(out.v11fix ?? []).length - vf2.length}/${(out.v11fix ?? []).length} pass`);
vf2.forEach((x) => console.log(" FIX FAIL", x.id, String(x.detail).slice(0, 260)));
console.log(`axe: ${out.axe.length - ax.length}/${out.axe.length} clean; incomplete rule nodes NOT CONCLUDED: ${out.axeIncomplete.length} (overlap ${out.contrastIncomplete.overlap}, gradient ${out.contrastIncomplete.gradient})`);
console.log(`no-script: per-screen export ${out.noScript.perScreenExport}; SSR checks ${out.noScript.ssrChecks.filter((x) => x.pass).length}/${out.noScript.ssrChecks.length}`);
const agg = {}; ax.forEach((x) => x.violations.forEach((v) => { agg[v.id] = agg[v.id] || { n: 0, sample: v.sample, info: v.info }; agg[v.id].n += v.n; }));
console.log(JSON.stringify(agg, null, 0));
