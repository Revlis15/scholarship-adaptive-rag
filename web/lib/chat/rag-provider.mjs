// Phase 8: the unified chat path. CHAT_PROVIDER=rag makes /api/chat answer through FastAPI:
//   Chat UI -> /api/chat (auth, session, history, V12-SEC-02 admit/lease/reserve/dispatch/settle)
//   -> this provider -> FastAPI POST /api/v1/answer (private: Cloud Run IAM + BFF assertion)
//   -> retrieval -> context -> one LLMPort call -> checked citations -> { answer, citations, usage }.
// The assertion carries the dispatched reservation (rid, tok): the API generates only for such a
// claim, fits prompt + output into `tok` and reports usage, which settles the reservation here.
// Nothing is counted on the API side, so no quota is counted twice. /api/ask ({query}) is
// unchanged and extractive only.
import { signAssertion } from "../assertion.mjs";
import { backendIamHeaders } from "../server/gcp-id-token.mjs";
import { ProviderError } from "./provider.mjs";

const int = (v, d) => {
  const n = Number.parseInt(v ?? "", 10);
  return Number.isInteger(n) && n > 0 ? n : d;
};
const count = (v) => (Number.isSafeInteger(v) && v >= 0 ? v : null);

/** API failures as chat provider codes (route.ts maps them to HTTP and to the charge). */
export function mapAnswerFailure(status, code) {
  if (code === "UPSTREAM_TIMEOUT" || status === 504) return new ProviderError("PROVIDER_TIMEOUT");
  if (code === "BUDGET_TOO_SMALL") return new ProviderError("PROVIDER_INPUT_LIMIT");
  if (status === 401 || status === 403) return new ProviderError("PROVIDER_AUTH");
  if (status === 429) return new ProviderError("PROVIDER_RATE_LIMITED", 30);
  if (code === "OUTPUT_SCHEMA_INVALID" || status === 502) return new ProviderError("PROVIDER_BAD_RESPONSE");
  return new ProviderError("PROVIDER_ERROR");
}

export const ABSTAIN_TEXT = "Chưa tìm thấy bằng chứng trong các nguồn đã lập chỉ mục để trả lời câu hỏi này.";

/**
 * @param {Record<string, string | undefined>} [env]
 * @param {{ fetchImpl?: typeof fetch, iamHeaders?: () => Promise<Record<string, string>> }} [deps]
 */
export function createRagProvider(env = process.env, { fetchImpl = fetch, iamHeaders = () => backendIamHeaders(env) } = {}) {
  const apiUrl = env.SARAG_API_URL?.replace(/\/$/, "");
  const key = env.SARAG_API_ASSERTION_KEY;
  // The BFF's own service principal, on the API's SARAG_TESTERS list. End users never reach the
  // API directly; their access, limits and budget are enforced here first.
  const principal = env.SARAG_RAG_PRINCIPAL;
  if (!apiUrl || !key || Buffer.byteLength(key, "utf8") < 32 || !principal || !/^[^\s@,]+@[^\s@,]+$/.test(principal)) return null;
  const maxOutputTokens = int(env.CHAT_MAX_OUTPUT_TOKENS, 400);
  // Upper bound of the evidence the API puts into the prompt (pipeline context budget, words,
  // counted conservatively as tokens), plus the API's system prompt.
  const contextTokens = int(env.CHAT_RAG_CONTEXT_TOKENS, 4000);
  const provider = {
    name: "adaptive-rag",
    model: `adaptive-rag/${env.SARAG_RAG_GENERATION_LABEL || "api"}`,
    verifiedFree: false,
    maxOutputTokens,
    /** The reservation for one call: question + history at half a token per character, the
     *  evidence allowance, the API prompt overhead and the full output allowance. */
    reserveTokens({ messages }) {
      const chars = messages.reduce((n, m) => n + m.content.length + 16, 0);
      return Math.ceil(chars / 2) + contextTokens + 400 + maxOutputTokens;
    },
    /** @param {{ messages: {role: string, content: string}[], signal?: AbortSignal, dispatch: { id: string, tokens: number } }} input */
    async generate({ messages, signal, dispatch }) {
      if (!dispatch?.id || !Number.isInteger(dispatch.tokens)) throw new ProviderError("PROVIDER_NOT_CONFIGURED");
      const started = performance.now();
      const query = String(messages.at(-1)?.content ?? "");
      const history = messages.slice(0, -1).slice(-6).map((m) => ({ role: m.role, content: m.content.slice(0, 1500) }));
      const metrics = (status, rag) => ({
        provider: provider.name, model: provider.model,
        actualModel: typeof rag?.diagnostics?.generation?.model_id === "string" ? rag.diagnostics.generation.model_id.slice(0, 64) : null,
        status, requestId: null, latencyMs: Math.round(performance.now() - started),
        inputTokens: count(rag?.usage?.input_tokens), outputTokens: count(rag?.usage?.output_tokens),
        reasoningTokens: null, totalTokens: null, estimatedUsd: null,
      });
      let res;
      try {
        res = await fetchImpl(`${apiUrl}/api/v1/answer`, {
          method: "POST", redirect: "error", signal, cache: "no-store",
          headers: {
            ...(await iamHeaders()),
            "Content-Type": "application/json",
            Authorization: `Bearer ${signAssertion(principal, key, undefined, { rid: dispatch.id, tok: dispatch.tokens })}`,
          },
          body: JSON.stringify({ query, history }),
        });
      } catch (error) {
        const failure = signal?.aborted || error?.name === "TimeoutError" ? new ProviderError("PROVIDER_TIMEOUT") : new ProviderError("PROVIDER_ERROR");
        failure.metrics = metrics(null, null);
        throw failure;
      }
      let data;
      try {
        data = await res.json();
      } catch {
        data = undefined;
      }
      if (!res.ok) {
        const failure = mapAnswerFailure(res.status, data?.error?.code);
        failure.metrics = metrics(res.status, null);
        throw failure;
      }
      if (!data || (data.action !== "ANSWER" && data.action !== "ABSTAIN") || !Array.isArray(data.citations)) {
        const failure = new ProviderError("PROVIDER_BAD_RESPONSE");
        failure.metrics = metrics(res.status, null);
        throw failure;
      }
      const input = count(data.usage?.input_tokens);
      const output = count(data.usage?.output_tokens);
      // Usage unknown (a provider that did not report it): null, so the reservation is charged in
      // full. Known usage of 0 (ABSTAIN before any model call): 1, the minimum charge.
      const tokens = input === null || output === null ? null : Math.max(1, input + output);
      const text = data.action === "ANSWER" && typeof data.answer === "string" && data.answer.trim() ? data.answer.slice(0, 8000) : ABSTAIN_TEXT;
      return { text, tokens, truncated: false, metrics: metrics(res.status, data), rag: data };
    },
  };
  return provider;
}
