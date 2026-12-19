// D2 UAT-2: measure the chat layout in a real browser (production build), and capture screenshots.
// The conversation and the composer must share one horizontal axis and one width at every
// viewport, with the sidebar open or collapsed, the source pane open or closed, a short or long
// conversation (scrollbar shown or not). No model is called: /api/chat is answered in the browser
// with a replay fixture built from the two stored UAT-2 answers (scripts in the D2 package).
// Requires `npm run build`. Not part of `npm test`.
// Usage: node tests/d2-layout.browser.mjs <dir with puppeteer> <fixture.json> <out dir> <before|after>
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { encode } from "next-auth/jwt";
import { startDb } from "./v12-db.mjs";
import { upsertGoogleUser } from "../lib/server/store.mjs";

const [, , CAP, FIXTURE, OUT, PHASE] = process.argv;
const puppeteer = createRequire(path.join(CAP, "x.js"))("puppeteer");
const fixture = JSON.parse(fs.readFileSync(FIXTURE, "utf8"));
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const NEXT_BIN = createRequire(import.meta.url).resolve("next/dist/bin/next");
const SITE = "https://scholarlens.example", SECRET = "test-only-nextauth-secret-0123456789abcdef";
const EMAIL = "tester@example.com", COOKIE = "__Secure-next-auth.session-token";
const PORT = 3217, BASE = `http://127.0.0.1:${PORT}`;
fs.mkdirSync(OUT, { recursive: true });

const db = await startDb();
const uid = await upsertGoogleUser(db.pool, { sub: "google-" + EMAIL, email: EMAIL, name: "Tester", avatarUrl: null });
const env = { ...process.env, NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1", NEXTAUTH_URL: SITE, NEXTAUTH_SECRET: SECRET,
  GOOGLE_CLIENT_ID: "test-client-id", GOOGLE_CLIENT_SECRET: "test-client-secret", SARAG_ALLOWED_EMAILS: EMAIL,
  CHAT_PROVIDER: "rag", SARAG_API_URL: "http://127.0.0.1:9", SARAG_API_ASSERTION_KEY: "test-only-assertion-key-0123456789abcdef", SARAG_DATABASE_URL: db.url };
delete env.SARAG_LOCAL_PREVIEW;
const next = spawn(process.execPath, [NEXT_BIN, "start", "-p", String(PORT), "-H", "127.0.0.1"], { cwd: WEB_DIR, env, stdio: "ignore" });
const stop = async () => { next.kill(); await db.stop(); };
for (let i = 0; ; i++) {
  try { if ((await fetch(`${BASE}/api/auth/providers`)).ok) break; } catch { /* starting */ }
  if (i > 120) { await stop(); throw new Error("next start did not become ready"); }
  await new Promise((r) => setTimeout(r, 500));
}
const cookie = `${COOKIE}=${await encode({ token: { email: EMAIL, name: "Tester", sub: "google-" + EMAIL, uid, gsub: "google-" + EMAIL }, secret: SECRET })}`;

const QUESTIONS = ["Hạn nộp hồ sơ University of Porto là khi nào?", "Còn University of Minho thì thời gian nhận hồ sơ thế nào?"];
const LOC = { pdf: { kind: "pdf", page: 12, bbox: { x0: 56, top: 120, x1: 540, bottom: 180 } }, html: { kind: "html", element_path: "/html[1]/body[1]/div[1]/p[7]", capture_ref: "hust-003" } };
function ragAnswer(i) {
  const f = fixture[i % fixture.length];
  const old = PHASE === "before";
  const loc = f.doc === "DOC-021" ? LOC.pdf : LOC.html;
  return {
    provider: "adaptive-rag", saved: false, threadId: null,
    rag: {
      labels: ["STAGING", "NON_BENCHMARK", "LIVE_LLM"], action: "ANSWER", answer: old ? f.old_answer : f.answer, reason_code: null,
      citations: [{
        label: f.label, excerpt: old ? f.old_excerpt : f.excerpt, source_label: f.doc, span_refs: [loc],
        ...(old ? {} : { support: f.support }),
        anchor: { citation_id: "c" + i, request_trace_id: "t" + i, build_id: "replay", chunk_id: "ch" + i, source_variant_id: f.doc, locator: loc, issued_at: "2026-12-19T12:00:00Z", scope_id: null },
      }],
      trace_id: "t" + i, build_id: "replay", diagnostics: {},
    },
  };
}

const browser = await puppeteer.launch({ headless: true, executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe" });
async function page(w, h) {
  const p = await browser.newPage();
  let n = 0;
  await p.setRequestInterception(true);
  p.on("request", (r) => {
    const u = r.url();
    if (!u.startsWith(BASE)) { r.abort(); return; }
    if (u === `${BASE}/api/chat` && r.method() === "POST") {
      r.respond({ status: 200, contentType: "application/json", body: JSON.stringify(ragAnswer(n++)) });
      return;
    }
    const headers = { ...r.headers(), cookie };
    if (/^\/api\//.test(u.slice(BASE.length))) headers.origin = SITE;
    r.continue({ headers });
  });
  // A phone: touch, overlay scrollbars (no gutter), as on the owner's device class.
  await p.setViewport({ width: w, height: h, ...(w < 900 ? { isMobile: true, hasTouch: true } : {}) });
  await p.goto(`${BASE}/#/chat`, { waitUntil: "networkidle0" });
  await p.waitForSelector("#chat-input");
  return p;
}
async function ask(p, q) {
  const before = await p.$$eval(".turn", (t) => t.length);
  await p.click("#chat-input");
  await p.type("#chat-input", q);
  await p.keyboard.press("Enter");
  await p.waitForFunction((n) => document.querySelectorAll(".turn:not(.pending-turn)").length > n, { timeout: 15000 }, before);
  await new Promise((r) => setTimeout(r, 250));
}
const measure = (p) => p.evaluate(() => {
  const box = (sel) => { const e = document.querySelector(sel); if (!e) return null; const r = e.getBoundingClientRect(); return { x: Math.round(r.left), w: Math.round(r.width), c: Math.round(r.left + r.width / 2), y: Math.round(r.top), h: Math.round(r.height) }; };
  const conv = document.querySelector(".conversation");
  const turns = document.querySelectorAll(".conversation .turn");
  const last = turns[turns.length - 1];
  const lr = last?.getBoundingClientRect();
  return {
    vw: innerWidth, conversation: box(".conversation"), turn: lr ? { x: Math.round(lr.left), w: Math.round(lr.width), c: Math.round(lr.left + lr.width / 2) } : null,
    composer: box(".composer"), composerRow: box(".composer-row"), mainCol: box(".main-col"), sidebar: box(".sidebar"), drawer: box(".drawer.evidence"),
    scrollbar: conv ? conv.scrollHeight > conv.clientHeight : false, scrollbarWidth: conv ? conv.offsetWidth - conv.clientWidth : 0,
    split: document.getElementById("app")?.classList.contains("split-source") ?? false,
    collapsed: document.querySelector(".shell")?.classList.contains("collapsed") ?? false,
  };
});

const rows = [];
const VIEWPORTS = [[1280, 800], [1440, 900], [1920, 1080], [390, 844]];
for (const [w, h] of VIEWPORTS) {
  for (const length of ["short", "long"]) {
    for (const sidebar of w >= 900 ? ["open", "collapsed"] : ["mobile"]) {
      for (const pane of ["closed", "open"]) {
        const p = await page(w, h);
        if (sidebar === "collapsed") { await p.click('.sidebar [data-a="collapse"]'); await new Promise((r) => setTimeout(r, 300)); }
        const asks = length === "short" ? 2 : 8;
        for (let i = 0; i < asks; i++) await ask(p, QUESTIONS[i % 2] + (i > 1 ? ` (${i})` : ""));
        if (pane === "open") {
          await p.evaluate(() => document.querySelectorAll(".conversation details").forEach((d) => { d.open = true; }));
          const cites = await p.$$('.conversation .turn:last-of-type [data-a="cite"]');
          if (cites.length) { await cites[cites.length - 1].click(); await p.waitForSelector(".drawer.evidence", { timeout: 5000 }).catch(() => {}); await new Promise((r) => setTimeout(r, 300)); }
        }
        const m = await measure(p);
        const id = `${w}-${length}-${sidebar}-${pane}`;
        // The visible input box is .composer-row (the <form> itself has no border or background).
        const dx = m.turn && m.composerRow ? m.turn.c - m.composerRow.c : null;
        const dl = m.turn && m.composerRow ? m.turn.x - m.composerRow.x : null;
        const dw = m.turn && m.composerRow ? m.turn.w - m.composerRow.w : null;
        rows.push({ id, ...m, centreDelta: dx, leftDelta: dl, widthDelta: dw, pass: Math.abs(dx) <= 1 && Math.abs(dl) <= 1 && Math.abs(dw) <= 2 });
        await p.screenshot({ path: path.join(OUT, `${PHASE}-${id}.png`) });
        await p.close();
      }
    }
  }
}
// The source pane follows the newest answer: open the Porto source, ask about Minho.
{
  const p = await page(1440, 900);
  await ask(p, QUESTIONS[0]);
  await p.evaluate(() => document.querySelectorAll(".conversation details").forEach((d) => { d.open = true; }));
  await (await p.$('.conversation [data-a="cite"]'))?.click();
  await p.waitForSelector(".drawer.evidence", { timeout: 5000 }).catch(() => {});
  await p.screenshot({ path: path.join(OUT, `${PHASE}-pane-first-answer.png`) });
  await ask(p, QUESTIONS[1]);
  const stillOpen = !!(await p.$(".drawer.evidence"));
  await p.screenshot({ path: path.join(OUT, `${PHASE}-pane-after-second-question.png`) });
  rows.push({ id: "pane-after-second-question", paneStillOpen: stillOpen });
  await p.close();
}
await browser.close();
await stop();
fs.writeFileSync(path.join(OUT, `${PHASE}-layout.json`), JSON.stringify(rows, null, 1));
for (const r of rows) {
  if (r.paneStillOpen !== undefined) { console.log(`${r.id}: pane still open = ${r.paneStillOpen}`); continue; }
  console.log(`${r.id.padEnd(28)} turn x=${r.turn?.x} w=${r.turn?.w} | input x=${r.composerRow?.x} w=${r.composerRow?.w} | dCentre=${r.centreDelta} dLeft=${r.leftDelta} dW=${r.widthDelta} | scrollbar=${r.scrollbar}(${r.scrollbarWidth}) split=${r.split} | ${r.pass ? "PASS" : "FAIL"}`);
}
