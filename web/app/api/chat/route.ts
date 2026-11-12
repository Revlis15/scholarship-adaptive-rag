// v1.2 Chat API: public (guests allowed), CSRF-checked, rate-limited and budgeted in Postgres, and
// served by the configured ChatProvider (GeminiDirect for now). /api/ask and its {query} contract
// to the R3 backend are unchanged and separate.
//
// POST /api/chat  { message, threadId?, programmeId?, cycleId?, history? }
//   200 { provider, model, labels, answer, truncated, threadId, saved }
//   4xx/5xx { error: { code, message } }  (+ Retry-After on 429/503 where a wait helps)
import { randomUUID } from "node:crypto";
import type { NextRequest } from "next/server";
import { currentViewer } from "@/lib/auth";
import { CHAT_LIMITS, GEMINI_LABELS, parseChatRequest, programmeContext, systemFor, trimHistory } from "@/lib/chat/policy.mjs";
import { ProviderError, chatMode, getChatProvider } from "@/lib/chat/provider.mjs";
import { maskPublicProviderAnswer } from "@/lib/chat/outbound-privacy.mjs";
import { publicSnapshot } from "@/lib/r3/snapshot";
import { fail, jsonBody, ok, originGuard, storeUnavailable, unauthenticated } from "@/lib/server/api";
import { getDb } from "@/lib/server/db";
import { acquireLease, admit, clientIp, limitsFromEnv, recordTokens, releaseLease, subjectKey } from "@/lib/server/ratelimit.mjs";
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
};
const LIMIT_TEXT: Record<string, string> = {
  RATE_LIMITED: "too many questions in a minute",
  DAILY_LIMIT: "daily question limit reached",
  BUDGET_EXHAUSTED: "the shared daily AI budget is used up",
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
  const db = getDb();
  if (!db) return storeUnavailable(); // no shared rate-limit state: refuse rather than run unprotected

  const viewer = await currentViewer();
  if (!viewer && req.threadId) return unauthenticated(); // a guest has no stored threads
  const secret = process.env.NEXTAUTH_SECRET ?? "";
  let subject: string;
  try {
    subject = subjectKey({ userId: viewer?.id ?? null, ip: clientIp(request.headers), secret });
  } catch {
    return fail(503, "NOT_CONFIGURED", "server secret is not configured");
  }

  const limits = limitsFromEnv();
  try {
    const gate = await admit(db, { subject, guest: !viewer, limits });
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
        history = trimHistory(thread.messages.map((m: { role: "user" | "assistant"; content: string }) => ({ role: m.role, content: m.content })));
      }
    }
    const snapshot = publicSnapshot();
    const context = programmeContext(snapshot, req.programmeId, req.cycleId);
    const known = context !== null;
    const cycleOk = known && req.cycleId !== null && snapshot.cycles.some((c) => c.id === req.cycleId && c.pid === req.programmeId);

    let result: { text: string; tokens: number; truncated: boolean };
    try {
      result = await provider.generate({
        system: systemFor(context),
        messages: [...history, { role: "user", content: req.message }],
        signal: AbortSignal.timeout(30_000),
      });
    } catch (error) {
      const code = error instanceof ProviderError ? error.code : "PROVIDER_ERROR";
      console.warn(`[chat] provider failure ${code}`); // the code only: no message, key or question
      const retry = error instanceof ProviderError ? error.retryAfter : null;
      return fail(PROVIDER_STATUS[code] ?? 502, code, "the AI provider could not answer", retry);
    }
    // Apply before both public return and account-history persistence.
    result = { ...result, text: maskPublicProviderAnswer(result.text) };
    await recordTokens(db, result.tokens).catch(() => {});

    let threadId: string | null = null;
    let saved = false;
    if (viewer) {
      try {
        threadId = req.threadId ?? (await createThread(db, viewer.id, req.message));
        const scope = { programmeId: known ? req.programmeId : null, cycleId: cycleOk ? req.cycleId : null };
        const q = await appendMessage(db, viewer.id, threadId, { role: "user", content: req.message, metadata: scope });
        const a = q && (await appendMessage(db, viewer.id, threadId, {
          role: "assistant", content: result.text, provider: provider.name,
          metadata: { ...scope, model: provider.model, tokens: result.tokens, truncated: result.truncated },
        }));
        saved = Boolean(q && a);
      } catch {
        saved = false; // the answer is still shown; the UI says it was not saved
      }
    }
    return ok({
      provider: provider.name,
      model: provider.model,
      labels: GEMINI_LABELS,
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
