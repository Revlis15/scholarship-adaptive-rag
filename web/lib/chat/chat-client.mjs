// Browser side of the v1.2 Chat API and the account APIs. Every outcome is classified, so a
// provider failure is never shown as an answer and a malformed answer is never rendered.
import { validApiAnswer } from "../r3/ask-client.mjs";
import { provenanceMatches } from "./provenance.mjs";

/** Same format as lib/chat/guest-ref.mjs (server side; the browser never reads the content). */
const GUEST_REF = /^v1\.[A-Za-z0-9_-]{1,4000}\.[A-Za-z0-9_-]{43}$/;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const RAG_LABELS = ["STAGING", "NON_BENCHMARK"];
const isRecord = (v) => typeof v === "object" && v !== null && !Array.isArray(v);

/** Same limits as lib/chat/policy.mjs CHAT_LIMITS (the server enforces them again). */
export const HISTORY = Object.freeze({ messages: 6, messageChars: 1500, totalChars: 6000 });

function failure(code, status, message = "", retryAfter = null) {
  return { kind: "error", code, message, traceId: null, status, retryAfter };
}

/** C7: a direct answer is accepted only with a known provider and exactly that provider's labels. */
export function validGenAnswer(d) {
  return isRecord(d) && typeof d.provider === "string" && provenanceMatches(d.provider, d.labels) &&
    (d.model === null || typeof d.model === "string") &&
    typeof d.answer === "string" && d.answer.trim().length > 0 &&
    typeof d.truncated === "boolean" && typeof d.saved === "boolean" &&
    (d.threadId === null || (typeof d.threadId === "string" && UUID.test(d.threadId)));
}

/** Phase 8: a chat answer from the unified RAG path carries the API answer (citations included). */
export function validRagChat(d) {
  return isRecord(d) && d.provider === "adaptive-rag" && typeof d.saved === "boolean" &&
    (d.threadId === null || (typeof d.threadId === "string" && UUID.test(d.threadId))) &&
    validApiAnswer(d.rag, RAG_LABELS) && (d.rag.labels.includes("TEST_DOUBLE") || d.rag.labels.includes("LIVE_LLM")) &&
    d.rag.action !== "CLARIFY";
}

/** @returns {{kind:"answer", answer:any} | {kind:"error", code:string, message:string, traceId:null, status:number, retryAfter:string|null}} */
export function classifyChatResponse(status, body, retryAfter = null) {
  if (isRecord(body) && isRecord(body.error) && typeof body.error.code === "string") {
    return failure(body.error.code, status, typeof body.error.message === "string" ? body.error.message : "", retryAfter);
  }
  // A RAG answer becomes an API answer turn (ANSWER / ABSTAIN with citations), plus the thread.
  if (status === 200 && isRecord(body) && "rag" in body) {
    return validRagChat(body)
      ? { kind: "answer", answer: { ...body.rag, threadId: body.threadId, saved: body.saved, ...(typeof body.historyRef === "string" && GUEST_REF.test(body.historyRef) ? { historyRef: body.historyRef } : {}) } }
      : failure("BAD_RESPONSE", status, "unexpected response");
  }
  if (status === 200 && validGenAnswer(body)) return { kind: "answer", answer: body };
  return failure("BAD_RESPONSE", status, "unexpected response");
}

/** The newest question/answer pairs of a guest's page conversation, within the history limits. */
export function guestHistory(pairs) {
  const msgs = [];
  for (const p of pairs) {
    msgs.push({ role: "user", content: p.q.slice(0, HISTORY.messageChars) });
    // PFR-04: the reference the server sealed with this answer travels with it, unchanged.
    msgs.push({ role: "assistant", content: p.a.slice(0, HISTORY.messageChars), ...(p.ref ? { ref: p.ref } : {}) });
  }
  let out = msgs.slice(-HISTORY.messages);
  while (out.length && (out.reduce((n, m) => n + m.content.length, 0) > HISTORY.totalChars || out[0].role !== "user")) out = out.slice(1);
  return out;
}

async function call(url, method, body, fetchImpl, signal, extra = {}) {
  let response;
  try {
    response = await fetchImpl(url, {
      method, signal,
      headers: body === undefined ? {} : { "Content-Type": "application/json", ...extra },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
    });
  } catch {
    return { status: 0, body: undefined, retryAfter: null };
  }
  let parsed;
  try { parsed = await response.json(); } catch { parsed = undefined; }
  return { status: response.status, body: parsed, retryAfter: response.headers.get("retry-after") };
}

/** POST /api/chat. `payload` is { message, threadId, programmeId, cycleId, history }. `notice`: the
 *  chat model whose data notice this page shows (rag-provider.mjs NOTICE_HEADER). */
export async function sendChat(payload, notice = null, fetchImpl = fetch) {
  const r = await call("/api/chat", "POST", payload, fetchImpl, undefined, notice ? { "X-ScholarLens-Notice": notice } : {});
  if (r.status === 0) return failure("NETWORK", 0, "network error");
  return classifyChatResponse(r.status, r.body, r.retryAfter);
}

/** Account calls: { ok: true, data } or { ok: false, code }. */
export async function account(url, method = "GET", body = undefined, fetchImpl = fetch, signal = undefined) {
  const r = await call(url, method, body, fetchImpl, signal);
  if (r.status === 200 && isRecord(r.body)) return { ok: true, data: r.body };
  const code = isRecord(r.body) && isRecord(r.body.error) && typeof r.body.error.code === "string" ? r.body.error.code : r.status === 0 ? "NETWORK" : "BAD_RESPONSE";
  return { ok: false, code };
}
