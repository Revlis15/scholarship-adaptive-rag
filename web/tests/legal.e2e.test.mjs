// /privacy and /terms on the built app (`next start`, production; run `npm run build` first):
// 200 without a session, linked to each other and back to the app, no app shell or boot script
// needed to read them. Plus a consistency check: the facts the privacy page states must match the
// values the system actually uses, so a config change cannot leave the policy silently wrong.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { LIMITS } from "../lib/server/store.mjs";
import { GOOGLE_SCOPE } from "../lib/server/signin.mjs";

const require = createRequire(import.meta.url);
const NEXT_BIN = require.resolve("next/dist/bin/next");
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const PORT = 3197;
let child;
let base;

before(async () => {
  const env = { ...process.env, NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1", NEXTAUTH_SECRET: "test-only-nextauth-secret-0123456789abcdef" };
  child = spawn(process.execPath, [NEXT_BIN, "start", "-p", String(PORT), "-H", "127.0.0.1"], { cwd: WEB_DIR, env, stdio: "ignore" });
  base = `http://127.0.0.1:${PORT}`;
  for (let i = 0; i < 120; i++) {
    try {
      if ((await fetch(`${base}/privacy`)).ok) return;
    } catch {
      // not listening yet
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error("next start did not become ready");
});
after(() => child?.kill());

for (const [route, title, other] of [["/privacy", "Chính sách quyền riêng tư", "/terms"], ["/terms", "Điều khoản sử dụng", "/privacy"]]) {
  test(`${route}: 200 without a session, readable, linked`, async () => {
    const res = await fetch(base + route, { redirect: "manual" });
    assert.equal(res.status, 200);
    assert.match(res.headers.get("content-type") ?? "", /text\/html/);
    const html = await res.text();
    assert.ok(html.includes(`<h1>${title}</h1>`), "page heading");
    assert.ok(html.includes(`href="${other}"`), "link to the other legal page");
    assert.ok(html.includes('href="/"'), "link back to the app");
    assert.ok(html.includes('class="legal"'), "legal layout (hides the app boot notice)");
    assert.ok(!html.includes("Đăng nhập bằng Google"), "no app shell");
    // Owner rule: no invented legal entity or contact address.
    assert.ok(!/mailto:/.test(html), "no unconfirmed contact address");
  });
}

test("privacy facts match the running configuration", () => {
  const page = readFileSync(path.join(WEB_DIR, "app/privacy/page.tsx"), "utf8");
  const auth = readFileSync(path.join(WEB_DIR, "lib/auth.ts"), "utf8");
  const rate = readFileSync(path.join(WEB_DIR, "lib/server/ratelimit.mjs"), "utf8");
  for (const s of GOOGLE_SCOPE.split(" ")) assert.ok(page.includes(`<code>${s}</code>`), `scope ${s} listed`);
  assert.ok(auth.includes("maxAge: 8 * 60 * 60") && page.includes("hết hạn sau 8 giờ"), "session lifetime");
  assert.ok(page.includes(`tối đa ${LIMITS.threadsPerUser} cuộc trò chuyện`), "thread cap");
  assert.ok(rate.includes("new Date(now - 2 * DAY)") && page.includes("khoảng 2 ngày"), "counter retention");
  assert.ok(page.includes("Free Tier") && page.includes("ai.google.dev/gemini-api/terms"), "Gemini free-tier notice");
  // The deployed provider (deploy_private.ps1) is the one the page names, with its fallback.
  const deploy = readFileSync(path.join(WEB_DIR, "../deploy/product/deploy_private.ps1"), "utf8");
  assert.ok(deploy.includes("SARAG_RAG_GENERATION_LABEL=openai") && deploy.includes("SARAG_GENERATION_FALLBACK_PROVIDER=gemini"), "deployed providers");
  assert.ok(page.includes("Chat AI dùng OpenAI API") && page.includes("developers.openai.com/api/docs/guides/your-data"), "OpenAI notice");
});
