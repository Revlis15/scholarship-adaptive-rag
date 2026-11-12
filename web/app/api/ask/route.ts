// BFF: the only caller of the backend. It authenticates the tester (session + allowlist),
// signs a 60-second assertion for that identity and forwards just the question.
import { NextResponse, type NextRequest } from "next/server";
import { signAssertion } from "@/lib/assertion.mjs";
import { checkSameOrigin } from "@/lib/origin.mjs";
import { invitedEmail } from "@/lib/auth";
import { legacyAskAnswerIsSafe, safeBackendErrorCode } from "@/lib/r3/ask-privacy.mjs";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const MAX_BODY_BYTES = 4096;
const BACKEND_TIMEOUT_MS = 25_000;

function fail(status: number, code: string, message: string, retryAfter?: number) {
  const headers: Record<string, string> = { "Cache-Control": "no-store" };
  if (retryAfter) headers["Retry-After"] = String(retryAfter);
  return NextResponse.json({ error: { code, message } }, { status, headers });
}

export async function POST(request: NextRequest) {
  // CSRF: the browser Origin must equal the configured canonical site (NEXTAUTH_URL), not the
  // proxy-derived request URL (D610). A missing or invalid configuration fails closed.
  const site = checkSameOrigin(request.headers.get("origin"), process.env);
  if (site === "NOT_CONFIGURED") return fail(503, "NOT_CONFIGURED", "site URL is not configured");
  if (site !== "OK") return fail(403, "CSRF_REJECTED", "cross-site request refused");
  if (request.headers.get("content-type")?.split(";")[0].trim() !== "application/json") {
    return fail(415, "UNSUPPORTED_MEDIA_TYPE", "JSON required");
  }
  const email = await invitedEmail();
  if (!email) return fail(401, "UNAUTHENTICATED", "sign in with an invited account");

  const raw = await request.text();
  if (Buffer.byteLength(raw, "utf8") > MAX_BODY_BYTES) {
    return fail(413, "PAYLOAD_TOO_LARGE", "question too long");
  }
  let query: unknown;
  try {
    query = (JSON.parse(raw) as { query?: unknown }).query;
  } catch {
    return fail(422, "INPUT_INVALID", "invalid request");
  }
  if (typeof query !== "string" || !query.trim() || query.length > 1000) {
    return fail(422, "INPUT_INVALID", "enter a question of 1-1000 characters");
  }

  const apiUrl = process.env.SARAG_API_URL;
  const key = process.env.SARAG_API_ASSERTION_KEY;
  if (!apiUrl || !key) return fail(503, "NOT_CONFIGURED", "backend is not configured");

  try {
    const response = await fetch(`${apiUrl.replace(/\/$/, "")}/api/v1/ask`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${signAssertion(email, key)}`,
      },
      body: JSON.stringify({ query }), // only the question; identity is in the assertion
      signal: AbortSignal.timeout(BACKEND_TIMEOUT_MS),
      cache: "no-store",
    });
    // Render Free sleeps when idle: its proxy answers 502/503 while the service wakes.
    if ((response.status === 502 || response.status === 503) &&
        !response.headers.get("content-type")?.includes("application/json")) {
      return fail(503, "BACKEND_WAKING", "the backend is starting, retry in a minute", 30);
    }
    const data: unknown = await response.json();
    if (!response.ok) {
      // The backend error may contain question text or internal details.
      return fail(response.status, safeBackendErrorCode(data), "the backend could not answer");
    }
    // Never redact individual citation excerpts: doing so would break the
    // original evidence relationship. Quarantine the complete response instead.
    if (!legacyAskAnswerIsSafe(data)) {
      return fail(502, "OUTPUT_PRIVACY_HOLD", "the backend response was withheld");
    }
    return NextResponse.json(data, {
      status: response.status,
      headers: { "Cache-Control": "no-store" },
    });
  } catch (error) {
    const timedOut = error instanceof Error && error.name === "TimeoutError";
    return timedOut
      ? fail(503, "BACKEND_WAKING", "the backend is starting, retry in a minute", 30)
      : fail(502, "BACKEND_UNREACHABLE", "the backend could not be reached");
  }
}
