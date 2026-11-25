// Phase 9B UI survey (manual tool, not part of npm test): screenshots and automated checks of the
// main learner states at six viewports, for a before/after comparison of UI changes.
// Usage: node tests/ui-survey.mjs <dir with puppeteer and axe-core> <base url> <out dir> <label>
//   env: SARAG_DATABASE_URL (synthetic or test database), NEXTAUTH_SECRET, SITE (the https
//   NEXTAUTH_URL the server is configured with). A synthetic account is created for the signed-in
//   states and deleted at the end. Run it against a synthetic-profile build only.
// Per state and viewport: a screenshot, horizontal overflow, interactive targets under 24 px
// (WCAG 2.5.8) and under 44 px on touch widths, axe-core violations (WCAG 2.0/2.1/2.2 A/AA) and
// page errors. axe is a subset of WCAG, not a certification.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { encode } from "next-auth/jwt";
import pg from "pg";

const [CAP, BASE, OUT, LABEL] = process.argv.slice(2);
if (!CAP || !BASE || !OUT || !LABEL) { console.error("usage: ui-survey.mjs <cap dir> <base> <out dir> <label>"); process.exit(2); }
const SITE = process.env.SITE ?? "https://scholarlens.example";
const capRequire = createRequire(path.join(CAP, "x.js"));
const puppeteer = capRequire("puppeteer");
const axeSrc = fs.readFileSync(capRequire.resolve("axe-core/axe.min.js"), "utf8");
const COOKIE = (SITE.startsWith("https://") ? "__Secure-" : "") + "next-auth.session-token";
const VIEWPORTS = [[360, 780], [390, 844], [768, 1024], [1024, 768], [1440, 900], [1920, 1080]];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
fs.mkdirSync(path.join(OUT, LABEL), { recursive: true });

const db = new pg.Client({ connectionString: process.env.SARAG_DATABASE_URL });
await db.connect();
const { rows: [{ d }] } = await db.query("SELECT current_database() AS d");
if (!/synth|test/i.test(d)) throw new Error("refusing: not a synthetic or test database");
const sub = "ui-survey-synthetic-1", email = "ui-survey@example.invalid";
const { rows: [u] } = await db.query(
  `INSERT INTO users (google_sub, email, name, avatar_url) VALUES ($1, $2, '[SYNTHETIC] Sinh viên', NULL)
   ON CONFLICT (google_sub) DO UPDATE SET updated_at = now() RETURNING id`, [sub, email]);
const session = await encode({ token: { sub, uid: u.id, gsub: sub, email, name: "[SYNTHETIC] Sinh viên", picture: null }, secret: process.env.NEXTAUTH_SECRET, maxAge: 3600 });

const browser = await puppeteer.launch({ headless: true, executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe" });
async function page(w, h, signedIn, fault) {
  const p = await browser.newPage();
  p.__errs = [];
  await p.setRequestInterception(true);
  p.on("request", (r) => {
    const url = r.url();
    if (!url.startsWith(BASE)) { r.abort(); return; }
    if (fault && url === `${BASE}/api/chat`) {
      r.respond({ status: 429, contentType: "application/json", headers: { "Retry-After": "30" }, body: JSON.stringify({ error: { code: "RATE_LIMITED", message: "too many questions in a minute" } }) });
      return;
    }
    const headers = { ...r.headers(), ...(signedIn ? { cookie: `${COOKIE}=${session}` } : {}) };
    if (/^\/api\/(saved|threads|account|chat|ask)(\/|$)/.test(url.slice(BASE.length))) headers.origin = SITE;
    r.continue({ headers });
  });
  p.on("pageerror", (x) => p.__errs.push(x.message.slice(0, 200)));
  p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) p.__errs.push(m.text().slice(0, 200)); });
  await p.setViewport({ width: w, height: h, isMobile: w < 768, hasTouch: w < 1024 });
  return p;
}
const hydrated = (p) => p.waitForFunction(() => { const a = document.getElementById("app"); return a && Object.keys(a).some((k) => k.startsWith("__reactProps")); }, { timeout: 20000 });
async function open(p, hash) {
  await p.goto(`${BASE}/${hash}`, { waitUntil: "load" });
  await hydrated(p);
  await p.evaluateHandle("document.fonts.ready");
  await sleep(150);
}
async function ask(p, q) {
  await p.waitForSelector("#chat-input");
  await p.click("#chat-input");
  await p.type("#chat-input", q);
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => !document.querySelector("[aria-busy='true'], .typing"), { timeout: 30000 }).catch(() => {});
  await sleep(1200);
}

const STATES = [
  ["explore-guest", false, false, async (p) => open(p, "#/explore")],
  ["explore-empty", false, false, async (p) => { await open(p, "#/explore"); await p.type("#ex-q", "không có chương trình này xyz"); await sleep(400); }],
  ["detail-guest", false, false, async (p) => open(p, "#/detail?p=SYN-EX-AURORA&c=SYN-CY-AURORA-2027")],
  ["chat-empty-guest", false, false, async (p) => open(p, "#/chat")],
  ["chat-answer-guest", false, false, async (p) => { await open(p, "#/chat"); await ask(p, "Hạn nộp hồ sơ Meridian là ngày nào?"); }],
  ["chat-abstain-guest", false, false, async (p) => { await open(p, "#/chat"); await ask(p, "Xyzzy qwerty plugh?"); }],
  ["chat-error-guest", false, true, async (p) => { await open(p, "#/chat"); await ask(p, "Hạn nộp hồ sơ Aurora?"); }],
  ["explore-signed-in", true, false, async (p) => open(p, "#/explore")],
  ["chat-signed-in", true, false, async (p) => open(p, "#/chat")],
];

const report = { label: LABEL, base: BASE, generated: new Date().toISOString(), viewports: VIEWPORTS, results: [] };
for (const [name, signedIn, fault, go] of STATES) {
  for (const [w, h] of VIEWPORTS) {
    const p = await page(w, h, signedIn, fault);
    let error = null;
    try { await go(p); } catch (e) { error = String(e?.message ?? e).slice(0, 200); }
    const shot = path.join(OUT, LABEL, `${name}-${w}.png`);
    await p.screenshot({ path: shot, fullPage: true }).catch(() => {});
    // Full-page captures paint fixed elements (composer, bottom navigation) where the first viewport
    // ended; on touch widths the real viewport at the end of the page is captured as well.
    if (w < 768) {
      await p.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
      await sleep(150);
      await p.screenshot({ path: shot.replace(/\.png$/, "-end.png") }).catch(() => {});
      await p.evaluate(() => window.scrollTo(0, 0));
    }
    const m = await p.evaluate((touch) => {
      const doc = document.documentElement;
      const overflowX = Math.max(doc.scrollWidth, document.body.scrollWidth) - window.innerWidth;
      const visible = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && !el.closest("[inert]"); };
      const targets = [...document.querySelectorAll("button, a[href], input, select, textarea, [role=button]")].filter(visible);
      const small = (min) => targets.filter((el) => { const r = el.getBoundingClientRect(); return (r.width < min || r.height < min) && !el.matches(".skip, .sr-only"); })
        .map((el) => (el.getAttribute("aria-label") || el.textContent || el.id || el.tagName).trim().slice(0, 40));
      const wide = [...document.querySelectorAll("body *")].filter((el) => { const r = el.getBoundingClientRect(); return r.right > window.innerWidth + 1 && visible(el); })
        .slice(0, 5).map((el) => el.tagName.toLowerCase() + (el.className && typeof el.className === "string" ? "." + el.className.split(" ")[0] : ""));
      return { overflowX, wideElements: wide, targetsUnder24: small(24), targetsUnder44: touch ? small(44).length : null, scrollHeight: doc.scrollHeight };
    }, w < 1024);
    // WCAG 2.4.11 Focus Not Obscured: focus every control in <main> (the browser scrolls it into
    // view) and count those left entirely under the sticky composer, bottom navigation or top bar.
    m.focusObscured = await p.evaluate(() => {
      const covers = [...document.querySelectorAll(".chat.started .composer, .bottom-nav, .shell.learner .topbar")];
      const out = [];
      for (const el of document.querySelectorAll("main button, main a[href], main select, main input")) {
        if (el.closest(".composer") || el.getClientRects().length === 0) continue;
        el.focus();
        const r = el.getBoundingClientRect();
        const hidden = covers.some((c) => {
          const k = c.getBoundingClientRect();
          return getComputedStyle(c).position !== "static" && r.top >= k.top && r.bottom <= k.bottom && r.left >= k.left && r.right <= k.right;
        });
        if (hidden) out.push((el.getAttribute("aria-label") || el.textContent || el.tagName).trim().slice(0, 30));
      }
      document.activeElement?.blur();
      window.scrollTo(0, 0);
      return out;
    });
    await p.evaluate(axeSrc);
    const axe = await p.evaluate(async () => {
      const r = await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
      return {
        violations: r.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, targets: v.nodes.slice(0, 3).map((n) => n.target.join(" ")) })),
        incomplete: r.incomplete.map((v) => ({ id: v.id, nodes: v.nodes.length })),
      };
    });
    report.results.push({ state: name, width: w, error, ...m, axe, pageErrors: p.__errs.slice(0, 5) });
    await p.close();
  }
  console.log(JSON.stringify({ state: name, done: true }));
}
await browser.close();
await db.query("DELETE FROM users WHERE google_sub = $1", [sub]);
await db.end();
fs.writeFileSync(path.join(OUT, `${LABEL}.json`), JSON.stringify(report, null, 1));
const sum = (f) => report.results.reduce((n, r) => n + f(r), 0);
console.log(JSON.stringify({
  label: LABEL, captures: report.results.length, errors: sum((r) => (r.error ? 1 : 0)), overflowStates: sum((r) => (r.overflowX > 0 ? 1 : 0)),
  targetsUnder24: sum((r) => r.targetsUnder24.length), focusObscured: sum((r) => r.focusObscured.length), axeViolations: sum((r) => r.axe.violations.reduce((n, v) => n + v.nodes, 0)), pageErrors: sum((r) => r.pageErrors.length),
}));
