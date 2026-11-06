// Screen parity between the approved R3 export and the integrated app (8 screens that do not
// depend on the backend): main text, tag and control counts, computed styles and layout boxes.
// Usage: node tests/r3.parity.mjs <dir with puppeteer> <r2/review_html_r3> <output.json>
// Requires `npm run build`. A difference is reported, not judged; the handoff explains each one.
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { encode } from "next-auth/jwt";

const [, , CAP, R3_DIR, OUT] = process.argv;
const puppeteer = createRequire(path.join(CAP, "x.js"))("puppeteer");
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const NEXT_BIN = createRequire(import.meta.url).resolve("next/dist/bin/next");
const SECRET = "test-only-nextauth-secret-0123456789abcdef";
const EMAIL = "admin@example.com";
const PORT = 3215, BASE = `http://127.0.0.1:${PORT}`;
const env = { ...process.env, NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1", NEXTAUTH_URL: "https://scholarlens.example", NEXTAUTH_SECRET: SECRET, GOOGLE_CLIENT_ID: "x", GOOGLE_CLIENT_SECRET: "x", SARAG_ALLOWED_EMAILS: EMAIL, SARAG_ADMIN_PREVIEW_EMAILS: EMAIL };
const server = spawn(process.execPath, [NEXT_BIN, "start", "-p", String(PORT), "-H", "127.0.0.1"], { cwd: WEB_DIR, env, stdio: "ignore" });
for (let i = 0; ; i++) {
  try { if ((await fetch(`${BASE}/api/auth/providers`)).ok) break; } catch { /* not ready */ }
  if (i > 120) { server.kill(); throw new Error("not ready"); }
  await new Promise((r) => setTimeout(r, 500));
}
const cookie = `__Secure-next-auth.session-token=${await encode({ token: { email: EMAIL, name: EMAIL, sub: EMAIL }, secret: SECRET })}`;
const SCREENS = { "S-U01": "#/explore", "S-U04": "#/conflict?p=HUST-007&c=HUST-007", "S-U05": "#/eligibility?p=HUST-007&c=HUST-007", "S-U06": "#/checklist?p=HUST-007&c=HUST-007", "S-A02": "#/sources", "S-A03": "#/source?s=DOC-005", "S-A04": "#/approval?s=DOC-005", "S-A05": "#/builds" };
const SELECTORS = ["body", "h1", ".eyebrow", ".heading p", "section.card", "section.card h2", ".tag", ".btn", ".nav-item", ".strip", ".topbar", ".sidebar", "main", ".prog", ".prog h3", ".row", ".tile", "dl.meta", "th", "td", ".notice", ".foot", "select", "input[type=search]"];
const PROPS = ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "color", "backgroundColor", "borderTopColor", "borderTopLeftRadius", "paddingTop", "paddingLeft"];
const snapshot = (p) => p.evaluate((SELECTORS, PROPS) => {
  const styles = {}, boxes = {};
  for (const s of SELECTORS) {
    const el = document.querySelector(s);
    if (!el) continue;
    const c = getComputedStyle(el), r = el.getBoundingClientRect();
    styles[s] = Object.fromEntries(PROPS.map((k) => [k, c[k]]));
    boxes[s] = { x: Math.round(r.x), w: Math.round(r.width) };
  }
  const main = document.querySelector("main");
  return {
    text: main.innerText.split("\n").map((x) => x.trim()).filter(Boolean),
    counts: Object.fromEntries(["button", "a", "select", "input", "textarea", ".tag", ".card", "h1", "h2", "h3", "table tr"].map((s) => [s, main.querySelectorAll(s).length])),
    controls: [...main.querySelectorAll("[data-a]")].map((x) => x.dataset.a + ":" + x.dataset.arg),
    aria: [...main.querySelectorAll("[aria-label]")].map((x) => x.getAttribute("aria-label")),
    options: [...main.querySelectorAll("option")].map((x) => x.textContent),
    styles, boxes,
  };
}, SELECTORS, PROPS);
const b = await puppeteer.launch({ headless: true, executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const report = {};
for (const w of [1440, 390]) {
  for (const [k, hash] of Object.entries(SCREENS)) {
    const a = await b.newPage();
    await a.setViewport({ width: w, height: 900 });
    await a.goto("file:///" + path.join(R3_DIR, k + ".html").split(path.sep).join("/"), { waitUntil: "load" });
    await a.evaluateHandle("document.fonts.ready");
    const r3 = await snapshot(a);
    await a.close();
    const n = await b.newPage();
    await n.setViewport({ width: w, height: 900 });
    await n.setRequestInterception(true);
    n.on("request", (r) => r.continue({ headers: { ...r.headers(), cookie } }));
    await n.goto(`${BASE}/${hash}`, { waitUntil: "load" });
    await n.waitForFunction(() => Object.keys(document.getElementById("app") ?? {}).some((x) => x.startsWith("__reactProps")));
    await n.evaluateHandle("document.fonts.ready");
    await new Promise((r) => setTimeout(r, 100));
    const app = await snapshot(n);
    await n.close();
    const diffList = (x, y) => ({ onlyR3: x.filter((v) => !y.includes(v)), onlyApp: y.filter((v) => !x.includes(v)) });
    const styleDiff = [];
    for (const s of Object.keys(r3.styles)) for (const prop of PROPS) if (app.styles[s]?.[prop] !== r3.styles[s][prop]) styleDiff.push(`${s}.${prop}: ${r3.styles[s][prop]} -> ${app.styles[s]?.[prop]}`);
    const boxDiff = Object.keys(r3.boxes).filter((s) => JSON.stringify(r3.boxes[s]) !== JSON.stringify(app.boxes[s])).map((s) => `${s}: ${JSON.stringify(r3.boxes[s])} -> ${JSON.stringify(app.boxes[s])}`);
    const countDiff = Object.keys(r3.counts).filter((s) => r3.counts[s] !== app.counts[s]).map((s) => `${s}: ${r3.counts[s]} -> ${app.counts[s]}`);
    report[`${k}@${w}`] = { text: diffList(r3.text, app.text), controls: diffList(r3.controls, app.controls), aria: diffList(r3.aria, app.aria), options: diffList(r3.options, app.options), countDiff, styleDiff, boxDiff };
  }
}
await b.close();
server.kill();
fs.writeFileSync(OUT, JSON.stringify(report, null, 1));
for (const [k, v] of Object.entries(report)) {
  console.log(k, JSON.stringify({ text: [v.text.onlyR3.length, v.text.onlyApp.length], controls: [v.controls.onlyR3.length, v.controls.onlyApp.length], aria: [v.aria.onlyR3.length, v.aria.onlyApp.length], options: [v.options.onlyR3.length, v.options.onlyApp.length], counts: v.countDiff.length, styles: v.styleDiff.length, boxes: v.boxDiff.length }));
}
