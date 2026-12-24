// End-to-end test of the origin check of /api/chat on the built app (`next start`, production).
// Requests reach the server at http://127.0.0.1 while NEXTAUTH_URL is a public https site,
// i.e. the server-side request origin differs from the browser origin, as behind Netlify.
// Requires `npm run build` first. No Google secrets, no chat provider: an accepted origin
// stops at the provider check (503 PROVIDER_NOT_CONFIGURED), which shows the CSRF check passed.
// (beta.4 B13: these checks ran on /api/ask, which is removed; both routes share originGuard.)
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import path from "node:path";

const require = createRequire(import.meta.url);
const NEXT_BIN = require.resolve("next/dist/bin/next");
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const SITE = "https://scholarlens.example";

async function startServer(port, extraEnv) {
  const env = {
    ...process.env,
    NODE_ENV: "production",
    NEXT_TELEMETRY_DISABLED: "1",
    NEXTAUTH_SECRET: "test-only-nextauth-secret-0123456789abcdef",
    GOOGLE_CLIENT_ID: "test-client-id",
    GOOGLE_CLIENT_SECRET: "test-client-secret",
    CHAT_PROVIDER: undefined,
    SARAG_API_URL: "http://127.0.0.1:9", // never reached in these tests
    SARAG_API_ASSERTION_KEY: "test-only-assertion-key-0123456789abcdef",
    ...extraEnv,
  };
  for (const [key, value] of Object.entries(env)) if (value === undefined) delete env[key];
  const child = spawn(process.execPath, [NEXT_BIN, "start", "-p", String(port), "-H", "127.0.0.1"], {
    cwd: WEB_DIR,
    env,
    stdio: "ignore",
  });
  const base = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 120; i++) {
    try {
      if ((await fetch(`${base}/api/auth/providers`)).ok) return { child, base };
    } catch {
      // not listening yet
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  child.kill();
  throw new Error("next start did not become ready");
}

function ask(base, headers = {}, body = JSON.stringify({ message: "Hồ sơ cần nộp gồm những gì?" })) {
  return fetch(`${base}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body,
  });
}

async function code(response) {
  return (await response.json()).error?.code;
}

let configured;
let unconfigured;
before(async () => {
  configured = await startServer(3211, { NEXTAUTH_URL: SITE });
  unconfigured = await startServer(3212, { NEXTAUTH_URL: undefined });
});
after(() => {
  configured?.child.kill();
  unconfigured?.child.kill();
});

test("public origin passes CSRF although the server sees an internal origin", async () => {
  const r = await ask(configured.base, { Origin: SITE });
  assert.equal(r.status, 503); // reached the provider check: no false CSRF rejection
  assert.equal(await code(r), "PROVIDER_NOT_CONFIGURED");
});

test("cross-origin, alias, http, missing and null origins stay rejected", async () => {
  for (const origin of [
    "https://evil.example",
    "https://staging--scholarlens.example",
    "http://scholarlens.example",
    configured.base, // the internal origin itself is not the site
    "null",
    `${SITE}/`,
    undefined,
  ]) {
    const r = await ask(configured.base, origin === undefined ? {} : { Origin: origin });
    assert.equal(r.status, 403, String(origin));
    assert.equal(await code(r), "CSRF_REJECTED");
  }
});

test("other BFF checks are unchanged after the origin check", async () => {
  const notJson = await fetch(`${configured.base}/api/chat`, {
    method: "POST",
    headers: { Origin: SITE, "Content-Type": "text/plain" },
    body: "x",
  });
  assert.equal(notJson.status, 415);
  const providers = await (await fetch(`${configured.base}/api/auth/providers`)).json();
  assert.equal(providers.google?.id, "google"); // Google sign-in still configured
});

test("a missing NEXTAUTH_URL fails closed", async () => {
  const r = await ask(unconfigured.base, { Origin: SITE });
  assert.equal(r.status, 503);
  assert.equal(await code(r), "NOT_CONFIGURED");
});
