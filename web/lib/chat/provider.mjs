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
import { GoogleGenAI } from "@google/genai";

export const PROVIDER_CODES = Object.freeze([
  "PROVIDER_NOT_CONFIGURED", "PROVIDER_AUTH", "PROVIDER_RATE_LIMITED", "PROVIDER_TIMEOUT",
  "PROVIDER_ERROR", "PROVIDER_BAD_RESPONSE", "PROVIDER_BLOCKED",
]);

export class ProviderError extends Error {
  /** @param {string} code one of PROVIDER_CODES @param {number | null} [retryAfter] */
  constructor(code, retryAfter = null) {
    super(code);
    this.name = "ProviderError";
    this.code = code;
    this.retryAfter = retryAfter;
  }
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
 * GeminiDirect: the official @google/genai SDK, server side only.
 * `baseUrl` points the SDK at a local fake in tests; it is ignored unless SARAG_TEST_MODE=1.
 */
export function createGeminiProvider(env = process.env) {
  const apiKey = env.GEMINI_API_KEY;
  const model = env.GEMINI_MODEL;
  if (!apiKey || !modelAllowed(model, env)) return null;
  const timeout = int(env.CHAT_PROVIDER_TIMEOUT_MS, 20_000);
  const maxOutputTokens = int(env.CHAT_MAX_OUTPUT_TOKENS, 800);
  // The fake-provider redirect is for local tests only: never on Netlify or Cloud Run (K_SERVICE).
  const testBase = env.SARAG_TEST_MODE === "1" && !env.NETLIFY && !env.K_SERVICE && env.GEMINI_TEST_BASE_URL ? env.GEMINI_TEST_BASE_URL : undefined;
  // One HTTP attempt per call: each call is covered by exactly one budget reservation (V12-SEC-02).
  const ai = new GoogleGenAI({ apiKey, httpOptions: { timeout, retryOptions: { attempts: 1 }, ...(testBase ? { baseUrl: testBase } : {}) } });
  return {
    name: "gemini",
    model,
    /** The output allowance, reserved in full before each call (V12-SEC-02). */
    maxOutputTokens,
    async generate({ system, messages, signal }) {
      let res;
      try {
        res = await ai.models.generateContent({
          model,
          contents: messages.map((m) => ({ role: m.role === "assistant" ? "model" : "user", parts: [{ text: m.content }] })),
          config: {
            systemInstruction: system,
            maxOutputTokens,
            temperature: 0.3,
            candidateCount: 1,
            ...(signal ? { abortSignal: signal } : {}),
          },
        });
      } catch (error) {
        throw mapGeminiError(error);
      }
      return readGeminiResponse(res);
    },
  };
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
  const pos = (v) => Number.isInteger(v) && v > 0;
  const tokens = pos(u.totalTokenCount) ? u.totalTokenCount
    : pos(u.promptTokenCount) && pos(u.candidatesTokenCount) ? u.promptTokenCount + u.candidatesTokenCount : null;
  return { text: text.slice(0, 8000), tokens, truncated: reason === "MAX_TOKENS" };
}

/** The provider chosen by CHAT_PROVIDER. Only "gemini" exists in v1.2; AdaptiveRAG plugs in here. */
export function getChatProvider(env = process.env) {
  if (env.CHAT_PROVIDER === "gemini") return createGeminiProvider(env);
  return null;
}

/** Which chat the UI runs: the v1.2 provider chat, or the R3 synthetic backend through /api/ask. */
export function chatMode(env = process.env) {
  return env.CHAT_PROVIDER === "gemini" ? "provider" : "r3";
}
