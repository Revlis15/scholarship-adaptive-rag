// Phase 8: the unified chat path. CHAT_PROVIDER=rag makes /api/chat answer through FastAPI:
//   Chat UI -> /api/chat (auth, session, history, V12-SEC-02 admit/lease/reserve/dispatch/settle)
//   -> this provider -> FastAPI POST /api/v1/answer (private: Cloud Run IAM + BFF assertion)
//   -> retrieval -> context -> one LLMPort call -> checked citations -> { answer, citations, usage }.
// The assertion carries the dispatched reservation (rid, tok): the API generates only for such a
// claim, fits prompt + output into `tok` and reports usage, which settles the reservation here.
// Nothing is counted on the API side, so no quota is counted twice. /api/ask ({query}) is
// unchanged and extractive only.
// C2: the assertion also signs the SHA-256 of the exact body bytes (claim `bdy`); the API checks it
// and consumes the reservation once in its shared replay store before retrieval.
// C5: the call goes through the egress policy: only the configured API origin, no redirect,
// bounded response.
import { createHash } from "node:crypto";
import { signAssertion } from "../assertion.mjs";
import { EgressError, egressFetch, jsonOf } from "../server/egress.mjs";
import { backendIamHeaders } from "../server/gcp-id-token.mjs";
import { ProviderError } from "./provider-error.mjs";
import { INDEX_REF, fitRagHistory } from "./answer-provenance.mjs";

const MAX_API_RESPONSE_BYTES = 1024 * 1024;

const int = (v, d) => {
  const n = Number.parseInt(v ?? "", 10);
  return Number.isInteger(n) && n > 0 ? n : d;
};
const count = (v) => (Number.isSafeInteger(v) && v >= 0 ? v : null);

/** F-02: the generation modes the BFF may authorise. The API generates only when its own
 *  SARAG_GENERATION_PROVIDER equals the mode signed into the dispatch (claim `gen`), and refuses
 *  before retrieval and before any model call otherwise. The privacy text is built from this mode. */
export const GENERATION_MODES = Object.freeze(["test-double", "gemini", "openai"]);
/** The answer label each mode must carry; the other one means the API ran something else. */
const MODE_LABEL = Object.freeze({ "test-double": "TEST_DOUBLE", gemini: "LIVE_LLM", openai: "LIVE_LLM" });

/** The page states which AI services receive a question, and names what it stated in this header (its
 *  `chat.model`). A page loaded before OpenAI was disclosed (an open tab across a release) names
 *  nothing: its questions are authorised for Gemini only, the service its text names, and the API
 *  then never sends them to OpenAI. The header can only be set by the person asking, for their own
 *  question; the authorisation itself is signed by this server (claim `gen`). A header, not a body
 *  field, so a page of this release also works with an earlier web release (rollback). */
export const NOTICE_HEADER = "x-scholarlens-notice";
export function disclosedEnv(env, notice) {
  const paid = env.CHAT_PROVIDER === "rag" && (env.SARAG_RAG_GENERATION_LABEL ?? "").trim() === "openai";
  return paid && notice !== "adaptive-rag/openai" ? { ...env, SARAG_RAG_GENERATION_LABEL: "gemini" } : env;
}

/** D2-06: API refusals that are decided before the model call, by the API itself (our own,
 *  authenticated service): no model call happened, so the reservation is settled at 0. Every
 *  other failure keeps the conservative charge (ratelimit.mjs chargeFor). */
const MODEL_NOT_CALLED = new Set(["GENERATION_MODE_MISMATCH", "DISPATCH_PAYLOAD_MISMATCH", "DISPATCH_REPLAYED", "BUDGET_TOO_SMALL", "DEADLINE_TOO_SHORT"]);

/** API failures as chat provider codes (route.ts maps them to HTTP and to the charge). */
export function mapAnswerFailure(status, code) {
  const failure = providerFailure(status, code);
  if (MODEL_NOT_CALLED.has(code)) failure.modelNotCalled = true;
  return failure;
}

function providerFailure(status, code) {
  // Refused before generation: charged like any other pre-generation refusal (ratelimit.mjs).
  if (code === "GENERATION_MODE_MISMATCH") return new ProviderError("PROVIDER_NOT_CONFIGURED");
  // C2: refused before retrieval (payload not the one signed, or the reservation already used).
  if (code === "DISPATCH_PAYLOAD_MISMATCH" || code === "DISPATCH_REPLAYED") return new ProviderError("PROVIDER_AUTH");
  // DEADLINE_TOO_SHORT: the API had too little of the request's time left to call the model.
  // D2 UAT: after a cold start (~45 s) the model is not called at all; a retry now finds the API warm.
  if (code === "DEADLINE_TOO_SHORT") return new ProviderError("PROVIDER_WARMING", 1);
  if (code === "UPSTREAM_TIMEOUT" || status === 504) return new ProviderError("PROVIDER_TIMEOUT");
  // No provider could take the call (OpenAI cap or credit, then the Gemini Free Tier quota): said plainly, no retry hint.
  if (code === "UPSTREAM_QUOTA_EXHAUSTED") return new ProviderError("PROVIDER_QUOTA_EXHAUSTED");
  if (code === "BUDGET_TOO_SMALL") return new ProviderError("PROVIDER_INPUT_LIMIT");
  if (status === 401 || status === 403) return new ProviderError("PROVIDER_AUTH");
  if (status === 429) return new ProviderError("PROVIDER_RATE_LIMITED", 30);
  if (code === "OUTPUT_SCHEMA_INVALID" || status === 502) return new ProviderError("PROVIDER_BAD_RESPONSE");
  return new ProviderError("PROVIDER_ERROR");
}

/**
 * The API answer as the browser may see it: provenance stays on the server (history checks) and
 * the retrieval/generation diagnostics (timings, legs, pipeline and prompt digests, model spec)
 * only reach a diagnostics build (`showDiagnostics`). Citation anchors stay: the client maps and
 * validates citations by them.
 * @param {Record<string, unknown>} rag
 * @param {boolean} showDiagnostics
 */
export function publicAnswer(rag, showDiagnostics) {
  const { provenance: _provenance, diagnostics, ...rest } = rag;
  return { ...rest, diagnostics: showDiagnostics && diagnostics && typeof diagnostics === "object" ? diagnostics : {} };
}

export const ABSTAIN_TEXT = "Chưa tìm thấy bằng chứng trong các nguồn đã lập chỉ mục để trả lời câu hỏi này.";

/**
 * F2: asks the API which of `documents`, recorded under index reference `index`, are still
 * admitted, for a stored answer about to be shown. Returns the admitted Set, or null (not
 * configured, refused, unreadable, or the API now serves another index): the caller then
 * withholds the answers of that batch (fail safe).
 * @param {Record<string, string | undefined>} [env]
 * @param {{ fetchImpl?: typeof fetch, iamHeaders?: () => Promise<Record<string, string>> }} [deps]
 * @returns {((index: string, documents: string[]) => Promise<Set<string> | null>) | null}
 */
export function createProvenanceCheck(env = process.env, { fetchImpl = fetch, iamHeaders = () => backendIamHeaders(env) } = {}) {
  const apiUrl = env.SARAG_API_URL?.replace(/\/$/, "");
  const key = env.SARAG_API_ASSERTION_KEY;
  const principal = env.SARAG_RAG_PRINCIPAL;
  if (!apiUrl || !key || Buffer.byteLength(key, "utf8") < 32 || !principal) return null;
  let origin;
  try {
    origin = new URL(apiUrl).origin;
  } catch {
    return null;
  }
  return async (index, documents) => {
    try {
      const res = await egressFetch(`${apiUrl}/api/v1/provenance`, {
        method: "POST", signal: AbortSignal.timeout(5_000), cache: "no-store",
        headers: { ...(await iamHeaders()), "Content-Type": "application/json", Authorization: `Bearer ${signAssertion(principal, key)}` },
        body: JSON.stringify({ index, documents }),
      }, { fetchImpl, maxBytes: 64 * 1024, allow: { hosts: [], origins: [origin] } });
      const data = jsonOf(res.text);
      if (!res.ok || !Array.isArray(data?.admitted) || !data.admitted.every((d) => typeof d === "string")) return null;
      // The answer must be about the index the dependencies were recorded under (cutover).
      if (typeof data.index_ref !== "string" || !INDEX_REF.test(data.index_ref) || data.index_ref !== index) return null;
      return new Set(data.admitted);
    } catch {
      return null;
    }
  };
}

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
  let origin;
  try {
    origin = new URL(apiUrl).origin;
  } catch {
    return null;
  }
  // F-02: an explicit, known generation mode is required; without one nothing is promised and
  // nothing is dispatched (the chat reports PROVIDER_NOT_CONFIGURED).
  const mode = (env.SARAG_RAG_GENERATION_LABEL ?? "").trim();
  if (!GENERATION_MODES.includes(mode)) return null;
  const maxOutputTokens = int(env.CHAT_MAX_OUTPUT_TOKENS, 400);
  // Upper bound of the evidence the API puts into the prompt (pipeline context budget, words,
  // counted conservatively as tokens), plus the API's system prompt.
  const contextTokens = int(env.CHAT_RAG_CONTEXT_TOKENS, 4000);
  const provider = {
    name: "adaptive-rag",
    model: `adaptive-rag/${mode}`,
    generationMode: mode,
    verifiedFree: false,
    maxOutputTokens,
    /** The reservation for one call: question + history at half a token per character, the
     *  evidence allowance, the API prompt overhead and the full output allowance. */
    reserveTokens({ messages }) {
      const chars = messages.reduce((n, m) => n + m.content.length + 16, 0);
      return Math.ceil(chars / 2) + contextTokens + 400 + maxOutputTokens;
    },
    /** @param {{ messages: {role: string, content: string}[], signal?: AbortSignal, dispatch: { id: string, tokens: number }, scope?: { programme_id: string, cycle_id: string | null } | null }} input */
    async generate({ messages, signal, dispatch, scope = null }) {
      if (!dispatch?.id || !Number.isInteger(dispatch.tokens)) throw new ProviderError("PROVIDER_NOT_CONFIGURED");
      const started = performance.now();
      const query = String(messages.at(-1)?.content ?? "");
      // F2: the newest turns that fit the history contract (messages, dependencies, body bytes);
      // an assistant turn travels with the complete dependency set and index reference stored with
      // its answer ([] when it used no index evidence) or is left out with its question (guest
      // history, no provenance). The API decides again, with the evidence, at dispatch.
      const history = fitRagHistory(messages.slice(0, -1), query);
      // PFR-01: the programme/cycle the BFF validated against the approved publication.
      const body = JSON.stringify(scope ? { query, history, scope } : { query, history });
      const bdy = createHash("sha256").update(body, "utf8").digest("hex");
      const metrics = (status, rag) => ({
        provider: provider.name, model: provider.model,
        actualModel: typeof rag?.diagnostics?.generation?.model_id === "string" ? rag.diagnostics.generation.model_id.slice(0, 64) : null,
        status, requestId: null, latencyMs: Math.round(performance.now() - started),
        inputTokens: count(rag?.usage?.input_tokens), outputTokens: count(rag?.usage?.output_tokens),
        reasoningTokens: null, totalTokens: null, estimatedUsd: null,
      });
      let res;
      try {
        res = await egressFetch(`${apiUrl}/api/v1/answer`, {
          method: "POST", signal, cache: "no-store",
          headers: {
            ...(await iamHeaders()),
            "Content-Type": "application/json",
            Authorization: `Bearer ${signAssertion(principal, key, undefined, { rid: dispatch.id, tok: dispatch.tokens, gen: mode, bdy })}`,
          },
          body,
        }, { fetchImpl, maxBytes: MAX_API_RESPONSE_BYTES, allow: { hosts: [], origins: [origin] } });
      } catch (error) {
        const failure = signal?.aborted || error?.name === "TimeoutError" ? new ProviderError("PROVIDER_TIMEOUT")
          : error instanceof EgressError && error.code === "RESPONSE_TOO_LARGE" ? new ProviderError("PROVIDER_BAD_RESPONSE")
            : new ProviderError("PROVIDER_ERROR");
        failure.metrics = metrics(null, null);
        throw failure;
      }
      const data = jsonOf(res.text);
      if (!res.ok) {
        const failure = mapAnswerFailure(res.status, data?.error?.code);
        failure.metrics = metrics(res.status, null);
        throw failure;
      }
      // F-02: the answer must carry the label of the authorised mode and not the other one.
      const labels = Array.isArray(data?.labels) ? data.labels : [];
      const other = MODE_LABEL[mode] === "TEST_DOUBLE" ? "LIVE_LLM" : "TEST_DOUBLE";
      if (!labels.includes(MODE_LABEL[mode]) || labels.includes(other)) {
        const failure = new ProviderError("PROVIDER_BAD_RESPONSE");
        failure.metrics = metrics(res.status, null);
        console.warn(JSON.stringify({ severity: "WARNING", event: "rag_generation_label_mismatch", mode }));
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
