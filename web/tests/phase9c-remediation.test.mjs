// Phase 9C final remediation, web side: C2 (payload-bound dispatch), C4 (stored history sources),
// C5 (egress for Gemini direct, OpenAI direct, the RAG API and the metadata token helper), C7
// (provider provenance) and OPT-02 (no provider import cycle). Loopback servers and spies only:
// no real provider, key or network.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import test from "node:test";
import { createGeminiProvider, createOpenAIProvider, ProviderError } from "../lib/chat/provider.mjs";
import { ProviderError as LeafError } from "../lib/chat/provider-error.mjs";
import { createRagProvider, mapAnswerFailure } from "../lib/chat/rag-provider.mjs";
import { labelsFor, provenanceMatches, provenanceOf } from "../lib/chat/provenance.mjs";
import { validGenAnswer } from "../lib/chat/chat-client.mjs";
import { trimHistory } from "../lib/chat/policy.mjs";
import { EgressError, destinationAllowed, egressFetch } from "../lib/server/egress.mjs";
import { _clearIdTokenCache, idTokenFor } from "../lib/server/gcp-id-token.mjs";

const WEB = path.resolve(import.meta.dirname, "..");

// ---- loopback servers: a sink that records requests, a redirector that points at it ----------
function serve(handler) {
  const hits = [];
  const server = http.createServer((req, res) => {
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", () => { hits.push({ url: req.url, headers: req.headers, body }); handler(req, res, body); });
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => {
    resolve({ url: `http://127.0.0.1:${server.address().port}`, hits, close: () => new Promise((r) => { server.closeAllConnections?.(); server.close(() => r()); }) });
  }));
}
const json = (res, status, obj) => { res.writeHead(status, { "content-type": "application/json" }); res.end(JSON.stringify(obj)); };
const GEMINI_OK = {
  candidates: [{ content: { role: "model", parts: [{ text: "Trả lời." }] }, finishReason: "STOP" }],
  usageMetadata: { promptTokenCount: 10, candidatesTokenCount: 5, totalTokenCount: 15 },
};

function geminiEnv(base, extra = {}) {
  return {
    GEMINI_API_KEY: "SECRET-TEST-KEY", GEMINI_MODEL: "gemini-2.5-flash", SARAG_TEST_MODE: "1",
    GEMINI_TEST_BASE_URL: base, CHAT_PROVIDER_TIMEOUT_MS: "2000", ...extra,
  };
}
const MSG = { system: "s", messages: [{ role: "user", content: "Hạn nộp?" }] };

test("C5: the egress allowlist names hosts, exact origins and loopback only", () => {
  assert.equal(destinationAllowed("https://generativelanguage.googleapis.com/v1beta/x"), true);
  assert.equal(destinationAllowed("https://api.openai.com/v1/responses"), true);
  for (const url of ["http://api.openai.com/v1", "https://evil.example/v1", "https://u:p@api.openai.com/v1", "file:///etc/passwd", "not a url",
    "http://169.254.169.254/computeMetadata/v1/", "http://127.0.0.1:1/x"]) {
    assert.equal(destinationAllowed(url), false, url);
  }
  assert.equal(destinationAllowed("http://127.0.0.1:8080/x", { loopback: true }), true);
  assert.equal(destinationAllowed("https://api.example.run.app/api/v1/answer", { hosts: [], origins: ["https://api.example.run.app"] }), true);
  assert.equal(destinationAllowed("https://api.example.run.app.evil/api", { hosts: [], origins: ["https://api.example.run.app"] }), false);
});

test("C5: egressFetch refuses before connecting, never follows a redirect and bounds the body", async () => {
  let called = 0;
  await assert.rejects(egressFetch("https://evil.example/x", {}, { fetchImpl: async () => { called++; }, maxBytes: 10, allow: {} }),
    (e) => e instanceof EgressError && e.code === "DESTINATION_NOT_ALLOWED");
  assert.equal(called, 0);
  const sink = await serve((req, res) => json(res, 200, { big: "x".repeat(5000) }));
  const redirect = await serve((req, res) => { res.writeHead(302, { location: `${sink.url}/steal` }); res.end(); });
  try {
    await assert.rejects(egressFetch(`${redirect.url}/x`, { method: "POST", body: "{}", headers: { "x-goog-api-key": "SECRET" } }, { maxBytes: 1024, allow: { loopback: true } }));
    assert.equal(sink.hits.length, 0, "the redirect target never saw the request");
    await assert.rejects(egressFetch(`${sink.url}/x`, {}, { maxBytes: 1024, allow: { loopback: true } }),
      (e) => e instanceof EgressError && e.code === "RESPONSE_TOO_LARGE");
  } finally {
    await sink.close();
    await redirect.close();
  }
});

test("C5: Gemini direct uses the REST adapter: key in a header, no redirect, bounded, timed out", async () => {
  const sink = await serve((req, res) => json(res, 200, GEMINI_OK));
  const redirect = await serve((req, res) => { res.writeHead(307, { location: `${sink.url}/v1beta/models/m:generateContent` }); res.end(); });
  const big = await serve((req, res) => json(res, 200, { ...GEMINI_OK, pad: "x".repeat(2 * 1024 * 1024) }));
  const slow = await serve((req, res) => setTimeout(() => json(res, 200, GEMINI_OK), 3000));
  try {
    const ok = await createGeminiProvider(geminiEnv(sink.url)).generate(MSG);
    assert.equal(ok.text, "Trả lời.");
    assert.equal(sink.hits[0].headers["x-goog-api-key"], "SECRET-TEST-KEY");
    assert.match(sink.hits[0].url, /^\/v1beta\/models\/gemini-2\.5-flash:generateContent$/);
    const sent = JSON.parse(sink.hits[0].body);
    assert.deepEqual(sent.systemInstruction, { parts: [{ text: "s" }] });
    assert.equal(sent.generationConfig.candidateCount, 1);
    assert.ok(!("tools" in sent) && !("toolConfig" in sent));

    const before = sink.hits.length;
    await assert.rejects(createGeminiProvider(geminiEnv(redirect.url)).generate(MSG), (e) => e instanceof ProviderError && e.code === "PROVIDER_ERROR");
    assert.equal(sink.hits.length, before, "the key never reached the redirect target");
    await assert.rejects(createGeminiProvider(geminiEnv(big.url)).generate(MSG), (e) => e.code === "PROVIDER_BAD_RESPONSE");
    await assert.rejects(createGeminiProvider(geminiEnv(slow.url, { CHAT_PROVIDER_TIMEOUT_MS: "300" })).generate(MSG), (e) => e.code === "PROVIDER_TIMEOUT");
  } finally {
    for (const s of [sink, redirect, big, slow]) await s.close();
  }
});

test("C5: a non-loopback test base or a managed runtime never redirects Gemini anywhere", async () => {
  let calls = 0;
  const spy = async () => { calls++; return new Response("{}"); };
  const evil = createGeminiProvider(geminiEnv("https://evil.example"), { fetchImpl: spy });
  await assert.rejects(evil.generate(MSG), (e) => e.code === "PROVIDER_NOT_CONFIGURED");
  assert.equal(calls, 0);
  const seen = [];
  const managed = createGeminiProvider(geminiEnv("http://127.0.0.1:9", { K_SERVICE: "x", GEMINI_FREE_TIER_VERIFIED: "1" }), {
    fetchImpl: async (url, init) => { seen.push({ url, redirect: init.redirect }); return new Response(JSON.stringify(GEMINI_OK)); },
  });
  await managed.generate(MSG);
  assert.deepEqual(seen, [{ url: "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent", redirect: "error" }]);
});

test("C5: OpenAI direct has the same transport guarantees", async () => {
  const env = { OPENAI_ENABLED: "true", OPENAI_API_KEY: "k", OPENAI_MODEL: "gpt-6-luna" };
  const seen = [];
  const big = createOpenAIProvider(env, { fetchImpl: async (url, init) => { seen.push(init.redirect); return new Response("x".repeat(2 * 1024 * 1024)); } });
  await assert.rejects(big.generate(MSG), (e) => e.code === "PROVIDER_BAD_RESPONSE");
  const redirected = createOpenAIProvider(env, { fetchImpl: async () => { throw new TypeError("fetch failed: redirect mode is set to error"); } });
  await assert.rejects(redirected.generate(MSG), (e) => e.code === "PROVIDER_ERROR");
  assert.deepEqual(seen, ["error"]);
});

test("C5: the metadata token helper pins its host, refuses redirects and bounds the token", async () => {
  _clearIdTokenCache();
  const seen = [];
  await assert.rejects(idTokenFor("https://api.example.run.app", {
    fetchImpl: async (url, init) => { seen.push({ url, redirect: init.redirect }); return new Response("x".repeat(64 * 1024)); },
  }));
  assert.equal(seen.length, 1);
  assert.equal(seen[0].redirect, "error");
  assert.ok(seen[0].url.startsWith("http://metadata.google.internal/computeMetadata/v1/"));
});

const RAG_ENV = {
  SARAG_API_URL: "http://127.0.0.1:1", SARAG_API_ASSERTION_KEY: "k".repeat(40),
  SARAG_RAG_PRINCIPAL: "chat@bff.internal", SARAG_RAG_GENERATION_LABEL: "test-double",
};
const RAG_OK = {
  labels: ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"], action: "ABSTAIN", answer: null, reason_code: "NO_EVIDENCE",
  citations: [], trace_id: "t", build_id: "b", diagnostics: {}, usage: { input_tokens: 0, output_tokens: 0, source: "none" },
};
const claimsOf = (auth) => JSON.parse(Buffer.from(auth.replace("Bearer ", "").split(".")[1], "base64url").toString());

test("C2: the dispatch assertion signs the SHA-256 of the exact body; C4: stored sources travel", async () => {
  const seen = [];
  const p = createRagProvider(RAG_ENV, { fetchImpl: async (url, init) => { seen.push(init); return new Response(JSON.stringify(RAG_OK)); }, iamHeaders: async () => ({}) });
  const IX = `ix@${"0".repeat(64)}`;
  const messages = [
    { role: "user", content: "câu cũ" },
    { role: "assistant", content: "trả lời cũ", sources: ["SYN-DOC-1"], index: IX },
    { role: "user", content: "câu khác" },
    // F2: malformed provenance is not trimmed into a smaller trusted list; the turn is left out
    // with the question it answered
    { role: "assistant", content: "trả lời xấu", sources: ["SYN-DOC-1", "bad id!", 7], index: IX },
    { role: "user", content: "Hạn nộp?" },
  ];
  await p.generate({ messages, dispatch: { id: "0e5a7c4e-9c1b-4a3e-8f6d-2b1c3d4e5f60", tokens: 5000 } });
  const body = seen[0].body;
  assert.equal(claimsOf(seen[0].headers.Authorization).bdy, createHash("sha256").update(body, "utf8").digest("hex"));
  assert.equal(seen[0].redirect, "error");
  assert.deepEqual(JSON.parse(body).history, [
    { role: "user", content: "câu cũ" },
    { role: "assistant", content: "trả lời cũ", sources: ["SYN-DOC-1"], index: IX },
  ]);
  // only stored (server-side) history keeps its provenance, [] included; trimming adds none
  const stored = [
    { role: "user", content: "a" }, { role: "assistant", content: "b", sources: ["D"], index: IX },
    { role: "user", content: "c" }, { role: "assistant", content: "d", sources: [] },
  ];
  assert.deepEqual(trimHistory(stored), stored);
  assert.deepEqual(trimHistory([{ role: "user", content: "a" }, { role: "assistant", content: "b" }]),
    [{ role: "user", content: "a" }, { role: "assistant", content: "b" }]);
});

test("C2: a payload mismatch or a used reservation is a pre-generation refusal", () => {
  for (const code of ["DISPATCH_PAYLOAD_MISMATCH", "DISPATCH_REPLAYED"]) assert.equal(mapAnswerFailure(409, code).code, "PROVIDER_AUTH");
});

test("C5: an oversized API answer is a bad response, not an answer", async () => {
  const p = createRagProvider(RAG_ENV, { fetchImpl: async () => new Response(JSON.stringify({ ...RAG_OK, pad: "x".repeat(2 * 1024 * 1024) })), iamHeaders: async () => ({}) });
  await assert.rejects(p.generate({ messages: [{ role: "user", content: "x" }], dispatch: { id: "0e5a7c4e-9c1b-4a3e-8f6d-2b1c3d4e5f60", tokens: 10 } }),
    (e) => e.code === "PROVIDER_BAD_RESPONSE");
});

test("C7: provenance labels are exact per provider; a mislabelled answer is refused", () => {
  assert.deepEqual(labelsFor("synthetic-double"), ["SYNTHETIC_ONLY", "TEST_DOUBLE", "NOT_VERIFIED_AGAINST_HUST_SOURCES"]);
  assert.equal(labelsFor("adaptive-rag"), null);
  const base = { model: "m", answer: "x", truncated: false, saved: false, threadId: null };
  assert.equal(validGenAnswer({ ...base, provider: "gemini", labels: labelsFor("gemini") }), true);
  assert.equal(validGenAnswer({ ...base, provider: "openai", labels: labelsFor("openai") }), true);
  assert.equal(validGenAnswer({ ...base, provider: "synthetic-double", labels: labelsFor("synthetic-double") }), true);
  // the Phase 9B shape: synthetic answers carrying Gemini's labels
  assert.equal(validGenAnswer({ ...base, provider: "synthetic-double", labels: ["GEMINI_EXPERIMENTAL", "NOT_VERIFIED_AGAINST_HUST_SOURCES", "SYNTHETIC_ONLY", "TEST_DOUBLE"] }), false);
  assert.equal(validGenAnswer({ ...base, provider: "gemini", labels: labelsFor("synthetic-double") }), false);
  assert.equal(validGenAnswer({ ...base, provider: "openai", labels: labelsFor("gemini") }), false);
  assert.equal(validGenAnswer({ ...base, provider: "unknown", labels: [] }), false);
  assert.equal(provenanceMatches("__proto__", []), false);
  assert.deepEqual(provenanceOf("unknown"), { labels: [], vendor: null, trial: false });
  assert.equal(provenanceOf("synthetic-double").vendor, null);
  assert.equal(provenanceOf("gemini").vendor, "Google Gemini");
  assert.equal(provenanceOf("openai").vendor, "OpenAI");
});

test("C7: the view takes provenance from the provider, and reopened history never defaults to Gemini", () => {
  const chat = fs.readFileSync(path.join(WEB, "app/r3/Chat.tsx"), "utf8");
  const body = chat.slice(chat.indexOf("function GeminiBody"), chat.indexOf("function TurnView"));
  assert.match(body, /provenanceOf\(t\.gen\.provider\)/);
  assert.match(body, /<TrialBadge labels=\{t\.gen\.labels\} \/>/);
  assert.doesNotMatch(body, /Do Google Gemini\{/, "no hard-coded vendor sentence");
  const ctl = fs.readFileSync(path.join(WEB, "app/r3/controller.ts"), "utf8");
  assert.doesNotMatch(ctl, /a\.provider \?\? "gemini"/);
  assert.match(ctl, /labelsFor\(a\.provider \?\? ""\)/);
  const route = fs.readFileSync(path.join(WEB, "app/api/chat/route.ts"), "utf8");
  assert.match(route, /const labels = labelsFor\(provider\.name\)/);
  assert.doesNotMatch(route, /\[\.\.\.GEMINI_LABELS, "SYNTHETIC_ONLY"/);
});

// ---- OPT-02: the static import graph of app/ and lib/ has no cycle ----------------------------
function importGraph() {
  const files = [];
  const walk = (dir) => {
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) walk(p);
      else if (/\.(mjs|ts|tsx)$/.test(e.name) && !/\.d\.mts$/.test(e.name)) files.push(p);
    }
  };
  walk(path.join(WEB, "app"));
  walk(path.join(WEB, "lib"));
  const resolve = (from, spec) => {
    let base;
    if (spec.startsWith("@/")) base = path.join(WEB, spec.slice(2));
    else if (spec.startsWith(".")) base = path.resolve(path.dirname(from), spec);
    else return null;
    for (const cand of [base, base + ".ts", base + ".tsx", base + ".mjs", path.join(base, "index.ts")]) if (files.includes(cand)) return cand;
    return null;
  };
  const graph = new Map();
  for (const f of files) {
    const src = fs.readFileSync(f, "utf8");
    const deps = [...src.matchAll(/^\s*(?:import|export)\s+(?!type\b)[^;]*?from\s+["']([^"']+)["']/gm)].map((m) => resolve(f, m[1])).filter(Boolean);
    graph.set(f, deps);
  }
  return graph;
}

test("OPT-02: no import cycle among app/ and lib/ (the provider registry cycle is gone)", () => {
  const graph = importGraph();
  assert.ok(graph.size > 40, "the walk found the app and lib modules");
  const state = new Map();
  const cycles = [];
  const visit = (n, stack) => {
    state.set(n, 1);
    for (const d of graph.get(n) ?? []) {
      if (state.get(d) === 1) cycles.push([...stack.slice(stack.indexOf(d)), d].map((x) => path.relative(WEB, x)));
      else if (!state.get(d)) visit(d, [...stack, d]);
    }
    state.set(n, 2);
  };
  for (const n of graph.keys()) if (!state.get(n)) visit(n, [n]);
  assert.deepEqual(cycles, []);
  const rag = graph.get(path.join(WEB, "lib/chat/rag-provider.mjs"));
  assert.ok(!rag.includes(path.join(WEB, "lib/chat/provider.mjs")));
  assert.equal(ProviderError, LeafError, "one error class, re-exported by the registry");
});
