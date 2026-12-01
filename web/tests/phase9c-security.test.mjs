// Phase 9C security regression (BFF side): bounded request bodies, response headers, OAuth checks,
// and untrusted API output. Synthetic, no network.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { readBounded } from "../lib/server/body.mjs";
import { createRagProvider } from "../lib/chat/rag-provider.mjs";

const stream = (chunks) =>
  new ReadableStream({
    pull(controller) {
      const next = chunks.shift();
      if (next === undefined) controller.close();
      else controller.enqueue(new TextEncoder().encode(next));
    },
  });

test("SEC9C-12: a declared oversize body is refused before reading", async () => {
  let pulled = false;
  const body = new ReadableStream({ pull() { pulled = true; } }, { highWaterMark: 0 });
  const out = await readBounded({ headers: new Headers({ "content-length": "99999" }), body }, 1024);
  assert.deepEqual(out, { tooLarge: true });
  assert.equal(pulled, false);
  assert.deepEqual(await readBounded({ headers: new Headers({ "content-length": "-1" }), body: null }, 10), { tooLarge: true });
});

test("SEC9C-12: a chunked body is read only up to the limit", async () => {
  const chunks = Array.from({ length: 1000 }, () => "x".repeat(1024));
  const out = await readBounded({ headers: new Headers(), body: stream(chunks) }, 4096);
  assert.deepEqual(out, { tooLarge: true });
  assert.ok(chunks.length > 900, "the rest of the stream was never pulled");
  const ok = await readBounded({ headers: new Headers(), body: stream(['{"q":"', "Hạn nộp", '"}']) }, 4096);
  assert.deepEqual(JSON.parse(ok.text), { q: "Hạn nộp" });
});

test("SEC9C-18: security headers include HSTS, CSP without remote script, frame denial", async () => {
  const { default: config } = await import("../next.config.mjs");
  const [{ headers }] = await config.headers();
  const h = Object.fromEntries(headers.map((x) => [x.key, x.value]));
  assert.match(h["Strict-Transport-Security"], /max-age=\d{7,}/);
  assert.equal(h["X-Frame-Options"], "DENY");
  assert.match(h["Content-Security-Policy"], /frame-ancestors 'none'/);
  assert.match(h["Content-Security-Policy"], /connect-src 'self'(;|$)/);
  assert.doesNotMatch(h["Content-Security-Policy"], /script-src[^;]*https?:/);
});

test("SEC9C-02: Google sign-in uses state + PKCE and the redirect callback stays on the site", async () => {
  const mod = (await import("next-auth/providers/google")).default;
  const google = (mod.default ?? mod)({ clientId: "x", clientSecret: "y" });
  assert.deepEqual([...google.checks].sort(), ["pkce", "state"]);
  const src = readFileSync(new URL("../lib/auth.ts", import.meta.url), "utf8");
  assert.doesNotMatch(src, /redirect\s*\(/, "no custom redirect callback: Auth.js keeps same-origin redirects");
  assert.match(src, /debug:\s*false/);
});

test("SEC9C-10: an API answer with markup stays plain text; an unexpected label is refused", async () => {
  const env = {
    SARAG_API_URL: "http://api.invalid", SARAG_API_ASSERTION_KEY: "k".repeat(40),
    SARAG_RAG_PRINCIPAL: "chat@bff.internal", SARAG_RAG_GENERATION_LABEL: "test-double",
  };
  const answer = '<img src=x onerror=alert(1)> [x](javascript:alert(1)) [E1]';
  const respond = (labels) => async () => new Response(JSON.stringify({
    labels, action: "ANSWER", answer, citations: [], usage: { input_tokens: 1, output_tokens: 1 },
  }), { status: 200, headers: { "content-type": "application/json" } });
  const dispatch = { id: "00000000-0000-4000-8000-000000000000", tokens: 5000 };
  const messages = [{ role: "user", content: "Hạn nộp?" }];
  const ok = await createRagProvider(env, { fetchImpl: respond(["TEST_DOUBLE"]), iamHeaders: async () => ({}) })
    .generate({ messages, dispatch });
  assert.equal(ok.text, answer); // a string: the UI renders text nodes only (web/app/r3/Chat.tsx)
  await assert.rejects(
    createRagProvider(env, { fetchImpl: respond(["LIVE_LLM"]), iamHeaders: async () => ({}) }).generate({ messages, dispatch }),
    (e) => e.code === "PROVIDER_BAD_RESPONSE",
  );
});

test("SEC9C-10: the chat UI has no HTML sink for answers", () => {
  const chat = readFileSync(new URL("../app/r3/Chat.tsx", import.meta.url), "utf8");
  assert.doesNotMatch(chat, /dangerouslySetInnerHTML|innerHTML/);
});
