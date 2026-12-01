// Chat providers behind one interface, so the Chat UI and /api/chat stay the same when the
// temporary GeminiDirect provider is replaced by AdaptiveRAG.
//
// interface ChatProvider {
//   name: string;            // "gemini"
//   model: string;
//   generate({ system, messages, signal }): Promise<{ text: string, tokens: number, truncated: boolean }>
//     messages: [{ role: "user" | "assistant", content }], the last one is the new question.
//     Throws ProviderError with one of PROVIDER_CODES; never an error carrying a key or a stack.
// }
// C5: every direct provider goes through lib/server/egress.mjs (host allowlist, no redirect,
// bounded response, the caller's deadline). ProviderError lives in a leaf module (OPT-02).
import { EgressError, egressFetch, jsonOf } from "../server/egress.mjs";
import { PROVIDER_CODES, ProviderError } from "./provider-error.mjs";
import { profileProvider } from "./profile-provider.mjs";
import { createRagProvider } from "./rag-provider.mjs";

export { PROVIDER_CODES, ProviderError };

const MAX_PROVIDER_RESPONSE_BYTES = 1024 * 1024;
const GEMINI_BASE = "https://generativelanguage.googleapis.com";

const OPENAI_PRICES = Object.freeze({ "gpt-6-luna": Object.freeze({ input: 0.10, output: 0.50 }) });
const OPENAI_INPUT_LIMIT = 1000;
const OPENAI_OUTPUT_LIMIT = 512;
const safeRequestId = (value) => typeof value === "string" && /^(req|request|gen|resp)[_-][A-Za-z0-9_-]{1,120}$/.test(value) ? value : null;
const count = (value) => Number.isSafeInteger(value) && value >= 0 ? value : null;

export function estimateOpenAICost(model, input, output) {
  const price = Object.hasOwn(OPENAI_PRICES, model) ? OPENAI_PRICES[model] : null;
  return price && count(input) !== null && count(output) !== null
    ? (input * price.input + output * price.output) / 1_000_000 : null;
}

function providerEvent(provider, { status, requestId, latencyMs, input, output, reasoning, total, actualModel }) {
  return {
    provider: provider.name, model: provider.model,
    actualModel: typeof actualModel === "string" && /^[a-z0-9][a-z0-9.-]{2,63}$/.test(actualModel) ? actualModel : null,
    status, requestId: safeRequestId(requestId),
    latencyMs: Math.round(latencyMs), inputTokens: count(input), outputTokens: count(output),
    reasoningTokens: count(reasoning), totalTokens: count(total),
    estimatedUsd: provider.name === "openai" ? estimateOpenAICost(provider.model, input, output)
      : provider.verifiedFree ? 0 : null,
  };
}

const int = (v, d) => {
  const n = Number.parseInt(v ?? "", 10);
  return Number.isInteger(n) && n > 0 ? n : d;
};

/** Preview and experimental models can be withdrawn at short notice; they need an explicit opt-in. */
export function modelAllowed(model, env) {
  if (typeof model !== "string" || !/^[a-z0-9][a-z0-9.-]{2,63}$/.test(model)) return false;
  return env.GEMINI_ALLOW_PREVIEW === "1" || !/(preview|exp|experimental)/.test(model);
}

/** Maps any SDK or network failure to a provider code. Messages and stacks are dropped here. */
export function mapGeminiError(error) {
  if (error instanceof ProviderError) return error;
  // C5: a refused destination or an oversized body is a provider failure, never retried.
  if (error instanceof EgressError) return new ProviderError(error.code === "RESPONSE_TOO_LARGE" ? "PROVIDER_BAD_RESPONSE" : "PROVIDER_NOT_CONFIGURED");
  const name = error?.name ?? "";
  if (name === "AbortError" || name === "TimeoutError" || /timed? ?out|aborted/i.test(String(error?.message ?? ""))) {
    return new ProviderError("PROVIDER_TIMEOUT");
  }
  const status = typeof error?.status === "number" ? error.status : null;
  const msg = String(error?.message ?? "");
  if (status === 401 || status === 403 || (status === 400 && /api[ _]key/i.test(msg))) return new ProviderError("PROVIDER_AUTH");
  if (status === 429) return new ProviderError("PROVIDER_RATE_LIMITED", 30);
  if (status === 404) return new ProviderError("PROVIDER_NOT_CONFIGURED"); // unknown or retired model
  if (status === 408 || status === 504) return new ProviderError("PROVIDER_TIMEOUT");
  return new ProviderError("PROVIDER_ERROR");
}

/**
 * GeminiDirect: the Gemini REST API (models/{model}:generateContent), server side only, through
 * the egress policy (C5). The @google/genai SDK fetches with default options (redirects followed,
 * whole body read), so it is not used. `GEMINI_TEST_BASE_URL` points at a local fake in tests; it
 * is ignored unless SARAG_TEST_MODE=1 off Netlify/Cloud Run, and only a loopback address is allowed.
 * @param {Record<string, string | undefined>} [env]
 * @param {{ fetchImpl?: typeof fetch }} [deps]
 */
export function createGeminiProvider(env = process.env, { fetchImpl = fetch } = {}) {
  const apiKey = env.GEMINI_API_KEY;
  const model = env.GEMINI_MODEL;
  const managed = Boolean(env.K_SERVICE || env.CLOUD_RUN_JOB);
  const verifiedFree = env.GEMINI_FREE_TIER_VERIFIED === "1";
  if (!apiKey?.trim() || !modelAllowed(model, env) || (managed && (!verifiedFree || /(?:preview|exp)/.test(model)))) return null;
  const timeout = int(env.CHAT_PROVIDER_TIMEOUT_MS, 20_000);
  const maxOutputTokens = int(env.CHAT_MAX_OUTPUT_TOKENS, 800);
  // The fake-provider redirect is for local tests only: never on Netlify or Cloud Run (K_SERVICE).
  const testBase = env.SARAG_TEST_MODE === "1" && !env.NETLIFY && !env.K_SERVICE && env.GEMINI_TEST_BASE_URL && !env.CLOUD_RUN_JOB
    ? env.GEMINI_TEST_BASE_URL : undefined;
  // One HTTP attempt per call: each call is covered by exactly one budget reservation (V12-SEC-02).
  const url = `${(testBase ?? GEMINI_BASE).replace(/\/$/, "")}/v1beta/models/${encodeURIComponent(model)}:generateContent`;
  const allow = { loopback: Boolean(testBase) };
  const provider = {
    name: "gemini",
    model,
    verifiedFree,
    /** The output allowance, reserved in full before each call (V12-SEC-02). */
    maxOutputTokens,
    async generate({ system, messages, signal }) {
      const started = performance.now();
      let res;
      let status = null;
      const deadline = signal ? AbortSignal.any([signal, AbortSignal.timeout(timeout)]) : AbortSignal.timeout(timeout);
      try {
        const out = await egressFetch(url, {
          method: "POST", signal: deadline, cache: "no-store",
          headers: { "Content-Type": "application/json", "x-goog-api-key": apiKey },
          body: JSON.stringify({
            contents: messages.map((m) => ({ role: m.role === "assistant" ? "model" : "user", parts: [{ text: m.content }] })),
            systemInstruction: { parts: [{ text: system }] },
            generationConfig: { maxOutputTokens, temperature: 0.3, candidateCount: 1 },
          }),
        }, { fetchImpl, maxBytes: MAX_PROVIDER_RESPONSE_BYTES, allow });
        status = out.status;
        res = jsonOf(out.text);
        if (!out.ok) throw Object.assign(new Error("gemini http"), { status, message: String(res?.error?.message ?? "") });
        if (res === undefined) throw new ProviderError("PROVIDER_BAD_RESPONSE");
      } catch (error) {
        const failure = deadline.aborted ? new ProviderError("PROVIDER_TIMEOUT") : mapGeminiError(error);
        failure.metrics = providerEvent(provider, { status, latencyMs: performance.now() - started });
        throw failure;
      }
      const u = res?.usageMetadata;
      const output = count(u?.candidatesTokenCount) === null ? null : u.candidatesTokenCount + (count(u.thoughtsTokenCount) ?? 0);
      const metrics = providerEvent(provider, {
        status: 200, requestId: res?.responseId,
        latencyMs: performance.now() - started, input: u?.promptTokenCount, output,
        reasoning: u?.thoughtsTokenCount, total: u?.totalTokenCount, actualModel: res?.modelVersion,
      });
      try {
        return { ...readGeminiResponse(res), metrics };
      } catch (error) {
        error.metrics = metrics;
        throw error;
      }
    },
  };
  return provider;
}

/** Accepts only a non-empty text answer from the first candidate. */
export function readGeminiResponse(res) {
  if (!res || typeof res !== "object") throw new ProviderError("PROVIDER_BAD_RESPONSE");
  if (res.promptFeedback?.blockReason) throw new ProviderError("PROVIDER_BLOCKED");
  const cand = Array.isArray(res.candidates) ? res.candidates[0] : undefined;
  const reason = cand?.finishReason;
  if (reason === "SAFETY" || reason === "BLOCKLIST" || reason === "PROHIBITED_CONTENT" || reason === "SPII" || reason === "RECITATION") {
    throw new ProviderError("PROVIDER_BLOCKED");
  }
  const parts = Array.isArray(cand?.content?.parts) ? cand.content.parts : [];
  const text = parts.filter((p) => p && typeof p.text === "string" && !p.thought).map((p) => p.text).join("").trim();
  if (!text) throw new ProviderError("PROVIDER_BAD_RESPONSE");
  // V12-SEC-02: missing or implausible usage is null, never 0. The caller then charges the full
  // reservation instead of treating the call as free.
  const u = res.usageMetadata ?? {};
  const pos = (v) => Number.isSafeInteger(v) && v > 0;
  const tokens = pos(u.totalTokenCount) ? u.totalTokenCount
    : pos(u.promptTokenCount) && pos(u.candidatesTokenCount)
      ? u.promptTokenCount + u.candidatesTokenCount + (count(u.thoughtsTokenCount) ?? 0) : null;
  return { text: text.slice(0, 8000), tokens, truncated: reason === "MAX_TOKENS" };
}

/** OpenAI is used by the offline smoke command only. There is no HTTP selector. */
export function createOpenAIProvider(env = process.env, { fetchImpl = fetch } = {}) {
  const model = env.OPENAI_MODEL;
  const key = env.OPENAI_API_KEY?.trim();
  if (env.OPENAI_ENABLED !== "true" || !key || !Object.hasOwn(OPENAI_PRICES, model)) return null;
  const provider = {
    name: "openai", model, maxOutputTokens: OPENAI_OUTPUT_LIMIT,
    async generate({ system, messages, signal }) {
      const bytes = Buffer.byteLength(system, "utf8") + messages.reduce((n, message) => n + Buffer.byteLength(message.content, "utf8") + 24, 64);
      if (bytes > OPENAI_INPUT_LIMIT) throw new ProviderError("PROVIDER_INPUT_LIMIT");
      const started = performance.now();
      const timeout = AbortSignal.timeout(Math.min(int(env.OPENAI_TIMEOUT_MS, 15_000), 25_000));
      const deadline = signal ? AbortSignal.any([signal, timeout]) : timeout;
      let status = null;
      let requestId = null;
      let metrics;
      try {
        const res = await egressFetch("https://api.openai.com/v1/responses", {
          method: "POST", signal: deadline,
          headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
          body: JSON.stringify({
            model, instructions: system, input: messages, max_output_tokens: OPENAI_OUTPUT_LIMIT,
            store: false, service_tier: "default", tools: [],
          }),
        }, { fetchImpl, maxBytes: MAX_PROVIDER_RESPONSE_BYTES, allow: {} });
        status = res.status;
        requestId = res.headers.get("x-request-id");
        if (!res.ok) {
          const retry = Number(res.headers.get("retry-after"));
          if (status === 429) throw new ProviderError("PROVIDER_RATE_LIMITED", retry > 0 && Number.isFinite(retry) ? Math.min(3600, Math.ceil(retry)) : 30);
          throw mapGeminiError({ status });
        }
        const data = JSON.parse(res.text);
        const u = data?.usage;
        metrics = providerEvent(provider, {
          status, requestId, latencyMs: performance.now() - started, input: u?.input_tokens,
          output: u?.output_tokens, reasoning: u?.output_tokens_details?.reasoning_tokens, total: u?.total_tokens, actualModel: data?.model,
        });
        const parts = Array.isArray(data?.output) ? data.output.flatMap((item) => item?.type === "message" && Array.isArray(item.content) ? item.content : []) : [];
        if (parts.some((part) => part?.type === "refusal")) throw new ProviderError("PROVIDER_BLOCKED");
        const truncated = data?.status === "incomplete" && data.incomplete_details?.reason === "max_output_tokens";
        const text = parts.filter((part) => part?.type === "output_text" && typeof part.text === "string").map((part) => part.text).join("").trim();
        if (!text || (data?.status !== "completed" && !truncated)) throw new ProviderError("PROVIDER_BAD_RESPONSE");
        const total = metrics.totalTokens || (metrics.inputTokens !== null && metrics.outputTokens !== null ? metrics.inputTokens + metrics.outputTokens : 0);
        return { text: text.slice(0, 8000), tokens: total || null, truncated, metrics };
      } catch (error) {
        const failure = deadline.aborted ? new ProviderError("PROVIDER_TIMEOUT") : error instanceof SyntaxError
          ? new ProviderError("PROVIDER_BAD_RESPONSE") : mapGeminiError(error);
        failure.metrics = metrics ?? providerEvent(provider, { status, requestId, latencyMs: performance.now() - started });
        throw failure;
      }
    },
  };
  return provider;
}

/** The application can select the default Gemini provider, the unified RAG path through FastAPI
 *  (Phase 8: retrieval, context, generation and citations on the API), or the build-time test
 *  double of the synthetic dev profile (null in every other build). */
export function getChatProvider(env = process.env) {
  if (env.CHAT_PROVIDER === "gemini") return createGeminiProvider(env);
  if (env.CHAT_PROVIDER === "rag") return createRagProvider(env);
  if (env.CHAT_PROVIDER === "synthetic-double") return profileProvider(env);
  return null;
}

/** Which chat the UI runs: the v1.2 provider chat, or the R3 synthetic backend through /api/ask. */
export function chatMode(env = process.env) {
  return !env.CHAT_PROVIDER || env.CHAT_PROVIDER === "r3" ? "r3" : "provider";
}
