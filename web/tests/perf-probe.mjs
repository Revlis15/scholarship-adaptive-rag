// Phase 9B frontend performance probe (manual tool, not part of npm test). Same build, same data,
// same machine for a before/after comparison; every number is the median of RUNS cold loads.
// Usage: node tests/perf-probe.mjs <dir with puppeteer> <base url> <out.json> [runs=5]
// Measures per cold load of "/" (new browser context, cache disabled, 1440x900): HTML and JS bytes
// (decoded), number of requests, DOMContentLoaded, load, LCP, CLS; then in the same page: the time
// from a navigation click to the next route's heading, and the time to an answer for one RAG chat.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const [CAP, BASE, OUT, RUNS = "5"] = process.argv.slice(2);
const SITE = process.env.SITE ?? "https://scholarlens.example";
const puppeteer = createRequire(path.join(CAP, "x.js"))("puppeteer");
const median = (xs) => { const s = [...xs].sort((a, b) => a - b); return s.length ? s[Math.floor((s.length - 1) / 2)] : null; };
const browser = await puppeteer.launch({ headless: true, executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe" });
const runs = [];
for (let i = 0; i < Number(RUNS); i++) {
  const ctx = await browser.createBrowserContext();
  const p = await ctx.newPage();
  await p.setCacheEnabled(false);
  await p.setViewport({ width: 1440, height: 900 });
  const bytes = { html: 0, js: 0, css: 0, font: 0, other: 0 };
  let requests = 0;

  p.on("response", async (res) => {
    requests++;
    const type = res.request().resourceType();
    const len = (await res.buffer().catch(() => Buffer.alloc(0))).length;
    const key = type === "document" ? "html" : type === "script" ? "js" : type === "stylesheet" ? "css" : type === "font" ? "font" : "other";
    bytes[key] += len;
  });
  await p.evaluateOnNewDocument(() => {
    window.__lcp = 0; window.__cls = 0;
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__lcp = e.startTime; }).observe({ type: "largest-contentful-paint", buffered: true });
    new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; }).observe({ type: "layout-shift", buffered: true });
  });
  await p.goto(`${BASE}/#/explore`, { waitUntil: "networkidle0" });
  await p.waitForFunction(() => { const a = document.getElementById("app"); return a && Object.keys(a).some((k) => k.startsWith("__reactProps")); });
  await new Promise((r) => setTimeout(r, 300));
  const nav = await p.evaluate(() => {
    const t = performance.getEntriesByType("navigation")[0];
    return { dcl: Math.round(t.domContentLoadedEventEnd), load: Math.round(t.loadEventEnd), lcp: Math.round(window.__lcp), cls: Number(window.__cls.toFixed(4)) };
  });
  // Route change: Explore -> programme detail (client-side, hash route).
  const routeMs = await p.evaluate(async () => {
    const btn = document.querySelector("main [data-a='detail'], main button[data-a^='detail']");
    const t0 = performance.now();
    (btn ?? document.querySelector("main .card button"))?.click();
    for (let k = 0; k < 200; k++) {
      await new Promise((r) => requestAnimationFrame(r));
      if (location.hash.startsWith("#/detail")) return Math.round(performance.now() - t0);
    }
    return null;
  });
  // One RAG chat round trip, measured from Enter to the rendered answer. No request interception
  // anywhere (it delays resources and inflated CLS); the server checks Origin against its https site.
  await p.setExtraHTTPHeaders({ origin: SITE });
  await p.goto(`${BASE}/#/chat`, { waitUntil: "networkidle0" });
  await p.waitForSelector("#chat-input");
  await p.type("#chat-input", "Hạn nộp hồ sơ Meridian là ngày nào?");
  const t0 = Date.now();
  await p.keyboard.press("Enter");
  await p.waitForFunction(() => document.querySelectorAll(".turn .sources, .turn .a.err").length > 0, { timeout: 30000 }).catch(() => {});
  const chatMs = Date.now() - t0;
  runs.push({ ...nav, bytes, requests, routeMs, chatMs });
  await ctx.close();
}
await browser.close();
const pick = (f) => median(runs.map(f));
const summary = {
  base: BASE, runs: runs.length, generated: new Date().toISOString(),
  median: {
    htmlKB: Math.round(pick((r) => r.bytes.html) / 1024), jsKB: Math.round(pick((r) => r.bytes.js) / 1024), cssKB: Math.round(pick((r) => r.bytes.css) / 1024),
    fontKB: Math.round(pick((r) => r.bytes.font) / 1024), requests: pick((r) => r.requests), dcl: pick((r) => r.dcl), load: pick((r) => r.load),
    lcp: pick((r) => r.lcp), cls: pick((r) => r.cls), routeMs: pick((r) => r.routeMs), chatMs: pick((r) => r.chatMs),
  },
  samples: runs,
};
fs.writeFileSync(OUT, JSON.stringify(summary, null, 1));
console.log(JSON.stringify(summary.median));
