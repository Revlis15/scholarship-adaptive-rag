import assert from "node:assert/strict";
import { createServer } from "node:http";
import { test } from "node:test";
import {
  chatMode, createGeminiProvider, createOpenAIProvider, estimateOpenAICost, getChatProvider,
} from "../lib/chat/provider.mjs";
import { parseChatRequest } from "../lib/chat/policy.mjs";

const env = { OPENAI_ENABLED: "true", OPENAI_MODEL: "gpt-6-luna", OPENAI_API_KEY: "synthetic-key" };
const input = { system: "Synthetic test", messages: [{ role: "user", content: "Say green." }] };
const completed = {
  status: "completed", output: [{ type: "message", content: [{ type: "output_text", text: "Green." }] }],
  usage: { input_tokens: 20, output_tokens: 30, output_tokens_details: { reasoning_tokens: 10 }, total_tokens: 50 },
};

test("OpenAI is opt-in for the operator and the application cannot select it or fall back", () => {
  assert.equal(createOpenAIProvider({ ...env, OPENAI_ENABLED: "false" }), null);
  assert.equal(createOpenAIProvider({ ...env, OPENAI_MODEL: "unpriced-model" }), null);
  assert.equal(createOpenAIProvider({ ...env, OPENAI_API_KEY: " " }), null);
  assert.equal(getChatProvider({ ...env, CHAT_PROVIDER: "openai" }), null);
  assert.equal(chatMode({ CHAT_PROVIDER: "openai" }), "provider");
  assert.equal(getChatProvider({ ...env, CHAT_PROVIDER: "gemini", LLM_AUTO_FALLBACK: "true" }), null);
  assert.equal(parseChatRequest({ message: "x", provider: "openai" }).ok, false);
  assert.equal(parseChatRequest({ message: "x", role: "admin" }).ok, false);
  assert.equal(getChatProvider({ CHAT_PROVIDER: "gemini", GEMINI_API_KEY: "k", GEMINI_MODEL: "gemini-3.1-flash-lite", K_SERVICE: "web" }), null);
});

test("OpenAI performs one capped stateless Responses request and accounts for reasoning once", async () => {
  let calls = 0;
  const provider = createOpenAIProvider(env, { fetchImpl: async (url, opt) => {
    calls++;
    assert.equal(url, "https://api.openai.com/v1/responses");
    assert.equal(opt.redirect, "error");
    const body = JSON.parse(opt.body);
    assert.equal(body.model, "gpt-6-luna");
    assert.equal(body.max_output_tokens, 512);
    assert.equal(body.store, false);
    assert.deepEqual(body.tools, []);
    assert.equal(body.service_tier, "default");
    return Response.json(completed, { headers: { "x-request-id": "req_mock01" } });
  } });
  const result = await provider.generate(input);
  assert.equal(result.tokens, 50);
  assert.equal(result.metrics.requestId, "req_mock01");
  assert.equal(result.metrics.reasoningTokens, 10);
  assert.equal(result.metrics.estimatedUsd, 0.000017);
  assert.equal(estimateOpenAICost("gpt-6-luna", 1000, 512) * 2, 0.000712);
  await assert.rejects(provider.generate({ ...input, system: "ế".repeat(400) }), { code: "PROVIDER_INPUT_LIMIT" });
  assert.equal(calls, 1);
});

test("OpenAI maps auth, quota, unavailable model, timeout and malformed responses without retries", async () => {
  for (const [status, code] of [[401, "PROVIDER_AUTH"], [429, "PROVIDER_RATE_LIMITED"], [404, "PROVIDER_NOT_CONFIGURED"], [504, "PROVIDER_TIMEOUT"], [200, "PROVIDER_BAD_RESPONSE"]]) {
    let calls = 0;
    const provider = createOpenAIProvider(env, { fetchImpl: async () => {
      calls++;
      return new Response("synthetic-key not permitted", { status, headers: { "retry-after": "15" } });
    } });
    await assert.rejects(provider.generate(input), (error) => {
      assert.equal(error.code, code);
      assert.equal(error.metrics.status, status);
      assert.doesNotMatch(error.message + JSON.stringify(error.metrics), /synthetic-key/);
      if (status === 429) assert.equal(error.retryAfter, 15);
      return true;
    });
    assert.equal(calls, 1);
  }
  const controller = new AbortController();
  controller.abort();
  const provider = createOpenAIProvider(env, { fetchImpl: async (_url, { signal }) => signal.throwIfAborted() });
  await assert.rejects(provider.generate({ ...input, signal: controller.signal }), { code: "PROVIDER_TIMEOUT" });
});

test("Gemini SDK transport uses a single Developer API attempt, with no grounding or fallback", async (t) => {
  const results = [
    [200, { candidates: [{ finishReason: "STOP", content: { parts: [{ text: "Green." }] } }],
      usageMetadata: { promptTokenCount: 15, candidatesTokenCount: 8, thoughtsTokenCount: 7, totalTokenCount: 30 } }],
    [429, { error: { code: 429, message: "quota", status: "RESOURCE_EXHAUSTED" } }],
  ];
  const requests = [];
  const server = createServer(async (request, response) => {
    const buffers = [];
    for await (const chunk of request) buffers.push(chunk);
    requests.push({ url: request.url, body: JSON.parse(Buffer.concat(buffers)) });
    const [status, body] = results.shift() ?? [500, {}];
    response.writeHead(status, { "content-type": "application/json" });
    response.end(JSON.stringify(body));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => new Promise((resolve) => server.close(resolve)));
  const provider = createGeminiProvider({
    GEMINI_API_KEY: "synthetic-key", GEMINI_MODEL: "gemini-3.1-flash-lite", GEMINI_FREE_TIER_VERIFIED: "1",
    SARAG_TEST_MODE: "1", GEMINI_TEST_BASE_URL: "http://127.0.0.1:" + server.address().port,
  });
  const result = await provider.generate(input);
  assert.equal(result.tokens, 30);
  assert.equal(result.metrics.outputTokens, 15);
  assert.equal(result.metrics.estimatedUsd, 0);
  await assert.rejects(provider.generate(input), { code: "PROVIDER_RATE_LIMITED" });
  assert.equal(requests.length, 2);
  assert.match(requests[0].url, /\/models\/gemini-3\.1-flash-lite:generateContent/);
  assert.equal(requests[0].body.tools, undefined);
  assert.equal(requests[0].body.generationConfig.candidateCount, 1);
});
