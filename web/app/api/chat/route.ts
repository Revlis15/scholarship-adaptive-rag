// v1.2 Chat API: public (guests allowed), CSRF-checked, rate-limited and budgeted in Postgres, and
// served by the configured ChatProvider: GeminiDirect, or (Phase 8, CHAT_PROVIDER=rag) the unified
// RAG path through the private FastAPI (lib/chat/rag-provider.mjs), inside the same V12-SEC-02
// chain. /api/ask and its {query} contract are unchanged (extractive, no model call).
//
// POST /api/chat  { message, threadId?, programmeId?, cycleId?, history? }
//   200 { provider, model, labels, answer, truncated, threadId, saved }
//   4xx/5xx { error: { code, message } }  (+ Retry-After on 429/503 where a wait helps)
import { randomUUID } from "node:crypto";
import type { NextRequest } from "next/server";
import { currentViewer } from "@/lib/auth";
import { CHAT_LIMITS, parseChatRequest, programmeContext, systemFor, trimHistory } from "@/lib/chat/policy.mjs";
import { labelsFor } from "@/lib/chat/provenance.mjs";
import { dependenciesOf, historyTurn } from "@/lib/chat/answer-provenance.mjs";
import { ProviderError, chatMode, getChatProvider } from "@/lib/chat/provider.mjs";
import { publicSnapshot } from "@/lib/r3/snapshot";
import { fail, jsonBody, ok, originGuard, storeUnavailable, unauthenticated } from "@/lib/server/api";
import { getDb } from "@/lib/server/db";
import { clientIdentity } from "@/lib/server/client-identity.mjs";
import { runReserved } from "@/lib/server/dispatch.mjs";
import { acquireLease, admit, admitGeminiQuota, estimateTokens, geminiInputUpperBound, geminiQuota, limitsFromEnv, releaseLease, reserveBudget, serverNow, subjectKey } from "@/lib/server/ratelimit.mjs";
import { appendMessage, createThread, getThread } from "@/lib/server/store.mjs";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const PROVIDER_STATUS: Record<string, number> = {
  PROVIDER_NOT_CONFIGURED: 503,
  PROVIDER_AUTH: 502,
  PROVIDER_RATE_LIMITED: 503,
  PROVIDER_TIMEOUT: 504,
  PROVIDER_ERROR: 502,
  PROVIDER_BAD_RESPONSE: 502,
  PROVIDER_BLOCKED: 422,
  PROVIDER_INPUT_LIMIT: 422,
};
const LIMIT_TEXT: Record<string, string> = {
  RATE_LIMITED: "too many questions in a minute",
  DAILY_LIMIT: "daily question limit reached",
  BUDGET_EXHAUSTED: "the shared daily AI budget is used up",
  CAPACITY: "too many questions are being answered right now",
};

export async function POST(request: NextRequest) {
  const blocked = originGuard(request);
  if (blocked) return blocked;
  const body = await jsonBody(request, CHAT_LIMITS.bodyBytes);
  if ("error" in body) return body.error;
  const parsed = parseChatRequest(body.value);
  if (!parsed.ok) return fail(422, parsed.code, parsed.message);
  const req = parsed.value;

  const provider = chatMode() === "provider" ? getChatProvider() : null;
  if (!provider) return fail(503, "PROVIDER_NOT_CONFIGURED", "the chat provider is not configured");
  const quota = geminiQuota();
  // The Gemini quota applies to Gemini only (the synthetic test double makes no external call).
  const geminiQuotaNeeded = provider.name === "gemini";
  if (geminiQuotaNeeded && process.env.K_SERVICE && !quota) return fail(503, "PROVIDER_NOT_CONFIGURED", "the Gemini quota is not configured");
  const db = getDb();
  if (!db) return storeUnavailable(); // no shared rate-limit state: refuse rather than run unprotected
  let snapshot: ReturnType<typeof publicSnapshot>;
  try {
    snapshot = publicSnapshot(); // V12-SEC-01: no approved publication, no programme context at all
  } catch {
    return fail(503, "PUBLICATION_UNAVAILABLE", "public data is not available");
  }

  const viewer = await currentViewer();
  if (!viewer && req.threadId) return unauthenticated(); // a guest has no stored threads
  const secret = process.env.NEXTAUTH_SECRET ?? "";
  let subject: string;
  try {
    // V12-SEC-03: only an address the deployment topology vouches for; otherwise a shared subject.
    subject = subjectKey({ userId: viewer?.id ?? null, ip: viewer ? null : clientIdentity(request.headers).ip, secret });
  } catch {
    return fail(503, "NOT_CONFIGURED", "server secret is not configured");
  }

  const limits = limitsFromEnv();
  try {
    const gate = await admit(db, { subject, guest: !viewer, limits, now: serverNow() });
    if (!gate.ok) return fail(429, gate.code, LIMIT_TEXT[gate.code] ?? "limited", gate.retryAfter);
  } catch {
    return storeUnavailable();
  }
  const leaseId = randomUUID();
  let lease: string | null;
  try {
    lease = await acquireLease(db, subject, leaseId, limits.leaseSeconds);
  } catch {
    return storeUnavailable();
  }
  if (!lease) return fail(429, "BUSY", "another question is still being answered", 5);

  try {
    // History: an account's own stored thread (never the browser's copy); a guest's session copy.
    let history = trimHistory(req.history);
    if (viewer) {
      history = [];
      if (req.threadId) {
        const thread = await getThread(db, viewer.id, req.threadId);
        if (!thread) return fail(404, "NOT_FOUND", "conversation not found");
        // F2: a stored RAG answer re-enters a prompt only with the server-side provenance stored
        // with it (every document the model received); without it, it is left out. The API drops
        // it as well when one of those documents is no longer admitted.
        history = trimHistory(thread.messages.flatMap((m: { role: "user" | "assistant"; content: string; provider: string | null; metadata: Record<string, unknown> }) => {
          const turn = historyTurn(m);
          return turn ? [turn as { role: "user" | "assistant"; content: string; sources?: string[] }] : [];
        }));
      }
    }
    const context = programmeContext(snapshot, req.programmeId, req.cycleId);
    const known = context !== null;
    const cycleOk = known && req.cycleId !== null && snapshot.cycles.some((c) => c.id === req.cycleId && c.pid === req.programmeId);

    const system = systemFor(context);
    const messages = [...history, { role: "user" as const, content: req.message }];
    if (quota && geminiQuotaNeeded) {
      const admission = await admitGeminiQuota(db, { quota, tokens: geminiInputUpperBound(system, messages) });
      if (!admission.ok) return fail(429, "PROVIDER_RATE_LIMITED", "the Gemini quota is exhausted", admission.retryAfter);
    }

    // V12-SEC-02: reserve before the provider call. No reservation, no call: a database failure
    // here is a 503 before any cost can arise.
    // The RAG provider sizes its own reservation: the API adds the evidence to the prompt.
    const reserved = provider.reserveTokens?.({ messages }) ?? estimateTokens({ system, messages, maxOutputTokens: provider.maxOutputTokens });
    const inputEstimate = reserved - provider.maxOutputTokens;
    const reservationId = randomUUID();
    let reservation;
    try {
      reservation = await reserveBudget(db, { id: reservationId, subject, tokens: reserved, limits, now: serverNow() });
    } catch {
      return storeUnavailable();
    }
    if (!reservation.ok) return fail(reservation.code === "CAPACITY" ? 503 : 429, reservation.code, LIMIT_TEXT[reservation.code], reservation.retryAfter);

    // SEC-02-R2: a reservation does not by itself allow a provider call. runReserved() confirms the
    // dispatch in the database, calls the provider only if the confirmed lease still covers the whole
    // provider deadline, and settles the reservation exactly once (0 if the provider was never called).
    const run = await runReserved(db, {
      id: reservationId, reserved, inputEstimate,
      // `dispatch` reaches only the RAG provider, which signs it into the API assertion.
      call: (signal) => provider.generate({ system, messages, signal, dispatch: { id: reservationId, tokens: reserved } }),
    });
    if (run.kind === "not-dispatched") {
      console.warn(`[chat] not dispatched ${run.reason}`);
      return fail(503, "CAPACITY", LIMIT_TEXT.CAPACITY, 5);
    }
    if (run.kind === "provider-error") {
      const code = run.error instanceof ProviderError ? run.error.code : "PROVIDER_ERROR";
      const metrics = run.error instanceof ProviderError ? run.error.metrics : undefined;
      console.warn(JSON.stringify({ severity: "WARNING", event: "chat_provider", code, ...metrics }));
      const retry = run.error instanceof ProviderError ? run.error.retryAfter : null;
      return fail(PROVIDER_STATUS[code] ?? 502, code, "the AI provider could not answer", retry);
    }
    const result = run.result;
    console.info(JSON.stringify({ severity: "INFO", event: "chat_provider", ...result.metrics }));

    let threadId: string | null = null;
    let saved = false;
    if (viewer) {
      try {
        threadId = req.threadId ?? (await createThread(db, viewer.id, req.message));
        const scope = { programmeId: known ? req.programmeId : null, cycleId: cycleOk ? req.cycleId : null };
        const q = await appendMessage(db, viewer.id, threadId, { role: "user", content: req.message, metadata: scope });
        // RAG: the action, a compact citation list (label, source, document) and, F2, the
        // server-side provenance (every document the model received) are kept with the answer.
        const deps = result.rag ? dependenciesOf(result.rag) : null;
        const rag = result.rag
          ? {
              action: result.rag.action,
              citations: result.rag.citations.map((c) => ({ label: c.label, source: c.source_label, doc: c.anchor.source_variant_id })),
              ...(deps ? { deps } : {}),
            }
          : {};
        const a = q && (await appendMessage(db, viewer.id, threadId, {
          role: "assistant", content: result.text, provider: provider.name,
          metadata: { ...scope, model: provider.model, tokens: result.tokens, truncated: result.truncated, ...rag },
        }));
        saved = Boolean(q && a);
      } catch {
        saved = false; // the answer is still shown; the UI says it was not saved
      }
    }
    if (result.rag) {
      // Phase 8: the API answer (labels, action, citations, trace) for the cited-answer view.
      // Provenance stays on the server (it is for history checks, not for the browser).
      const { provenance: _provenance, ...publicRag } = result.rag as typeof result.rag & { provenance?: unknown };
      return ok({ provider: provider.name, model: provider.model, labels: result.rag.labels, answer: result.text, truncated: false, threadId, saved, rag: publicRag });
    }
    // C7: the provenance labels of the provider that really answered (never another vendor's).
    const labels = labelsFor(provider.name);
    if (!labels) return fail(502, "PROVIDER_BAD_RESPONSE", "the AI provider could not answer");
    return ok({
      provider: provider.name,
      model: provider.model,
      labels,
      answer: result.text,
      truncated: result.truncated,
      threadId,
      saved,
    });
  } catch {
    return storeUnavailable();
  } finally {
    await releaseLease(db, subject, leaseId).catch(() => {});
  }
}
