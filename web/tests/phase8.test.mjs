// Phase 8: the unified chat path on the BFF side (rag provider, dispatch claims, chat client).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { getChatProvider } from "../lib/chat/provider.mjs";
import { ABSTAIN_TEXT, GENERATION_MODES, createRagProvider, mapAnswerFailure, publicAnswer } from "../lib/chat/rag-provider.mjs";
import { classifyChatResponse } from "../lib/chat/chat-client.mjs";
import { signAssertion } from "../lib/assertion.mjs";

const KEY = "k".repeat(40);
const ENV = { SARAG_API_URL: "https://api.example/", SARAG_API_ASSERTION_KEY: KEY, SARAG_RAG_PRINCIPAL: "chat@bff.internal", SARAG_RAG_GENERATION_LABEL: "test-double" };
const RID = "0b9a3a8e-3f57-4f0c-9d55-6d7cbd3f3c11";
const LOC = { kind: "html", element_path: "/html[1]/body[1]/p[1]", capture_ref: "x" };
const CITATION = {
  label: "E1", excerpt: "Hạn nộp…", source_label: "[SYNTHETIC] Aurora", span_refs: [LOC],
  anchor: { citation_id: "c1", request_trace_id: "t1", build_id: "b", chunk_id: "ch", source_variant_id: "SYN-DOC-AURORA-CALL", issued_at: "2026-11-24T00:00:00Z", scope_id: null, locator: LOC },
};
const API_ANSWER = {
  labels: ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"], action: "ANSWER", answer: "Hạn nộp là 15/03/2027 [E1]",
  reason_code: null, citations: [CITATION], trace_id: "t1", build_id: "b",
  diagnostics: { generation: { model_id: "sarag-extractive-test-llm" } }, usage: { input_tokens: 300, output_tokens: 40, source: "estimate" },
};
const claims = (auth) => JSON.parse(Buffer.from(auth.replace("Bearer ", "").split(".")[1], "base64url").toString());

function fakeFetch(status, body, seen = []) {
  return async (url, init) => {
    seen.push({ url, init });
    return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  };
}

test("rag provider: configured only with API URL, key, principal; selected by CHAT_PROVIDER=rag", () => {
  assert.equal(createRagProvider({}), null);
  assert.equal(createRagProvider({ ...ENV, SARAG_RAG_PRINCIPAL: "" }), null);
  assert.equal(createRagProvider({ ...ENV, SARAG_API_ASSERTION_KEY: "short" }), null);
  const p = getChatProvider({ ...ENV, CHAT_PROVIDER: "rag" });
  assert.equal(p.name, "adaptive-rag");
  assert.equal(p.model, "adaptive-rag/test-double");
  // The reservation covers the evidence the API adds, not just the question.
  assert.ok(p.reserveTokens({ messages: [{ role: "user", content: "x".repeat(100) }] }) >= 4000 + 400 + 400);
});

test("rag provider: signs the dispatched reservation and sends only question + history", async () => {
  const seen = [];
  const p = createRagProvider(ENV, { fetchImpl: fakeFetch(200, API_ANSWER, seen), iamHeaders: async () => ({ "X-Serverless-Authorization": "Bearer id" }) });
  const messages = [{ role: "user", content: "Trước" }, { role: "assistant", content: "Đáp", sources: [] }, { role: "user", content: "Hạn nộp Aurora?" }];
  const out = await p.generate({ system: "ignored", messages, dispatch: { id: RID, tokens: 5200 } });
  assert.equal(seen[0].url, "https://api.example/api/v1/answer");
  assert.deepEqual(JSON.parse(seen[0].init.body), { query: "Hạn nộp Aurora?", history: messages.slice(0, 2) });
  const c = claims(seen[0].init.headers.Authorization);
  assert.equal(c.rid, RID);
  assert.equal(c.tok, 5200);
  assert.equal(c.sub, "chat@bff.internal");
  assert.equal(seen[0].init.headers["X-Serverless-Authorization"], "Bearer id");
  assert.equal(out.tokens, 340);
  assert.equal(out.text, API_ANSWER.answer);
  assert.equal(out.rag.citations.length, 1);
  assert.equal(out.metrics.actualModel, "sarag-extractive-test-llm");
  await assert.rejects(p.generate({ system: "", messages }), { code: "PROVIDER_NOT_CONFIGURED" }); // no dispatch, no call
});

test("rag provider: usage decides the charge; ABSTAIN is never free and unknown usage is charged in full", async () => {
  const abstain = { ...API_ANSWER, action: "ABSTAIN", answer: null, reason_code: "NO_EVIDENCE", citations: [], usage: { input_tokens: 0, output_tokens: 0, source: "none" } };
  const p = createRagProvider(ENV, { fetchImpl: fakeFetch(200, abstain), iamHeaders: async () => ({}) });
  const out = await p.generate({ messages: [{ role: "user", content: "Zephyr?" }], dispatch: { id: RID, tokens: 5000 } });
  assert.equal(out.tokens, 1);
  assert.equal(out.text, ABSTAIN_TEXT);
  const unknown = createRagProvider(ENV, { fetchImpl: fakeFetch(200, { ...API_ANSWER, usage: { input_tokens: null, output_tokens: null } }), iamHeaders: async () => ({}) });
  assert.equal((await unknown.generate({ messages: [{ role: "user", content: "q" }], dispatch: { id: RID, tokens: 5000 } })).tokens, null);
});

test("rag provider: API failures map to provider codes; abort is a timeout", async () => {
  assert.equal(mapAnswerFailure(504, "UPSTREAM_TIMEOUT").code, "PROVIDER_TIMEOUT");
  assert.equal(mapAnswerFailure(422, "BUDGET_TOO_SMALL").code, "PROVIDER_INPUT_LIMIT");
  assert.equal(mapAnswerFailure(403, "DISPATCH_REQUIRED").code, "PROVIDER_AUTH");
  assert.equal(mapAnswerFailure(502, "OUTPUT_SCHEMA_INVALID").code, "PROVIDER_BAD_RESPONSE");
  assert.equal(mapAnswerFailure(503, "MODEL_PROVIDER_ERROR").code, "PROVIDER_ERROR");
  const msgs = [{ role: "user", content: "q" }];
  const bad = createRagProvider(ENV, { fetchImpl: fakeFetch(200, { action: "MAYBE" }), iamHeaders: async () => ({}) });
  await assert.rejects(bad.generate({ messages: msgs, dispatch: { id: RID, tokens: 5000 } }), { code: "PROVIDER_BAD_RESPONSE" });
  const ctl = new AbortController();
  const slow = createRagProvider(ENV, { fetchImpl: async () => { ctl.abort(); throw Object.assign(new Error("aborted"), { name: "AbortError" }); }, iamHeaders: async () => ({}) });
  await assert.rejects(slow.generate({ messages: msgs, signal: ctl.signal, dispatch: { id: RID, tokens: 5000 } }), { code: "PROVIDER_TIMEOUT" });
});

test("assertion: dispatch claims only when given, still HS256 over the same key", () => {
  const plain = signAssertion("a@b.c", KEY, 1000);
  assert.equal(claims(plain).rid, undefined);
  const t = signAssertion("a@b.c", KEY, 1000, { rid: RID, tok: 10 });
  const [h, b, mac] = t.split(".");
  assert.equal(createHmac("sha256", KEY).update(`${h}.${b}`).digest("base64url"), mac);
  assert.deepEqual([claims(t).rid, claims(t).tok], [RID, 10]);
});

test("chat client: a RAG chat answer becomes a cited answer turn; malformed ones are refused", () => {
  const body = { provider: "adaptive-rag", model: "adaptive-rag/test-double", labels: API_ANSWER.labels, answer: API_ANSWER.answer, truncated: false, threadId: null, saved: false, rag: API_ANSWER };
  const out = classifyChatResponse(200, body);
  assert.equal(out.kind, "answer");
  assert.equal(out.answer.action, "ANSWER");
  assert.equal("provider" in out.answer, false);
  assert.equal(out.answer.citations[0].label, "E1");
  // An inline label without a citation, or a missing label set, is never rendered.
  assert.equal(classifyChatResponse(200, { ...body, rag: { ...API_ANSWER, answer: "x [E2]" } }).code, "BAD_RESPONSE");
  assert.equal(classifyChatResponse(200, { ...body, rag: { ...API_ANSWER, labels: ["STAGING"] } }).code, "BAD_RESPONSE");
  // The v1.2 provider answers are unchanged.
  const gen = { provider: "gemini", model: "m", labels: ["GEMINI_EXPERIMENTAL", "NOT_VERIFIED_AGAINST_HUST_SOURCES"], answer: "a", truncated: false, threadId: null, saved: false };
  assert.equal(classifyChatResponse(200, gen).kind, "answer");
});

// F-02: the generation mode is part of the dispatch, enforced by the API before any model call,
// and every answer must carry the label of that mode.
test("F-02: only an explicit known generation mode configures the rag provider", () => {
  for (const mode of ["test-double", "gemini", "openai"]) assert.equal(createRagProvider({ ...ENV, SARAG_RAG_GENERATION_LABEL: mode }).model, "adaptive-rag/" + mode);
  for (const bad of [undefined, "", "api", "Gemini", "gemini-2.5-flash", "test double"]) {
    assert.equal(createRagProvider({ ...ENV, SARAG_RAG_GENERATION_LABEL: bad }), null, String(bad));
  }
  assert.deepEqual([...GENERATION_MODES], ["test-double", "gemini", "openai"]);
});

test("F-02: the dispatch carries the authorised mode (claim gen)", async () => {
  for (const mode of ["test-double", "gemini"]) {
    const seen = [];
    const labels = mode === "test-double" ? API_ANSWER.labels : ["STAGING", "SYNTHETIC_ONLY", "LIVE_LLM", "NON_BENCHMARK"];
    const p = createRagProvider({ ...ENV, SARAG_RAG_GENERATION_LABEL: mode }, { fetchImpl: fakeFetch(200, { ...API_ANSWER, labels }, seen), iamHeaders: async () => ({}) });
    await p.generate({ messages: [{ role: "user", content: "q" }], dispatch: { id: RID, tokens: 5000 } });
    assert.equal(claims(seen[0].init.headers.Authorization).gen, mode);
  }
  assert.equal(claims(signAssertion("a@b.c", KEY, 1000, { rid: RID, tok: 10 })).gen, undefined);
});

test("F-02: an API that refuses the mode is a pre-generation refusal, charged as such", () => {
  assert.equal(mapAnswerFailure(409, "GENERATION_MODE_MISMATCH").code, "PROVIDER_NOT_CONFIGURED");
});

test("F-02: an answer whose labels do not match the authorised mode is never shown", async () => {
  const msgs = [{ role: "user", content: "q" }];
  const live = ["STAGING", "SYNTHETIC_ONLY", "LIVE_LLM", "NON_BENCHMARK"];
  const cases = [
    ["test-double", live],
    ["test-double", [...API_ANSWER.labels, "LIVE_LLM"]],
    ["test-double", ["STAGING"]],
    ["gemini", API_ANSWER.labels],
    ["openai", [...live, "TEST_DOUBLE"]],
  ];
  for (const [mode, labels] of cases) {
    const p = createRagProvider({ ...ENV, SARAG_RAG_GENERATION_LABEL: mode }, { fetchImpl: fakeFetch(200, { ...API_ANSWER, labels }), iamHeaders: async () => ({}) });
    await assert.rejects(p.generate({ messages: msgs, dispatch: { id: RID, tokens: 5000 } }), { code: "PROVIDER_BAD_RESPONSE" }, mode + " " + labels.join(","));
  }
});

test("rag answer to the browser: no provenance, diagnostics only in a diagnostics build, anchors kept", () => {
  const anchor = { citation_id: "c1", request_trace_id: "t", build_id: "b", chunk_id: "k", source_variant_id: "DOC-1", issued_at: "2026-12-18T00:00:00Z", scope_id: null, locator: {} };
  const rag = {
    labels: ["LIVE_LLM"], action: "ANSWER", answer: "x", reason_code: null, trace_id: "t", build_id: "b",
    citations: [{ label: "E1", excerpt: "e", source_label: "s", span_refs: [{}], anchor }],
    usage: { input_tokens: 1, output_tokens: 1, source: "provider" },
    diagnostics: { prompt_sha256: "p", pipeline_config: "h", legs: ["dense"], generation: { model_id: "m" } },
    provenance: { index_id: "i", index_ref: "r", documents: ["DOC-1"] },
  };
  const pub = publicAnswer(rag, false);
  assert.equal("provenance" in pub, false);
  assert.deepEqual(pub.diagnostics, {});
  assert.deepEqual(pub.citations[0].anchor, anchor);
  assert.equal(JSON.stringify(pub).includes("prompt_sha256"), false);
  assert.deepEqual(publicAnswer(rag, true).diagnostics, rag.diagnostics);
  assert.equal("provenance" in publicAnswer(rag, true), false);
});