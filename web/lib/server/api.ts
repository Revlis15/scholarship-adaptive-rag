// Shared guards of the v1.2 API routes. Errors are { error: { code, message } } with no-store, and
// never contain a stack, a key, an email or a database message.
import { NextResponse, type NextRequest } from "next/server";
import { checkSameOrigin } from "@/lib/origin.mjs";
import { readBounded } from "@/lib/server/body.mjs";

export function fail(status: number, code: string, message: string, retryAfter?: number | null) {
  const headers: Record<string, string> = { "Cache-Control": "no-store" };
  if (retryAfter) headers["Retry-After"] = String(retryAfter);
  return NextResponse.json({ error: { code, message } }, { status, headers });
}

export function ok(body: unknown, status = 200) {
  return NextResponse.json(body, { status, headers: { "Cache-Control": "no-store" } });
}

/** CSRF for every state-changing request (guest chat included): the browser Origin must equal the
 *  configured canonical site (NEXTAUTH_URL, D610). A missing configuration fails closed. */
export function originGuard(request: NextRequest): NextResponse | null {
  const site = checkSameOrigin(request.headers.get("origin"), process.env);
  if (site === "NOT_CONFIGURED") return fail(503, "NOT_CONFIGURED", "site URL is not configured");
  if (site !== "OK") return fail(403, "CSRF_REJECTED", "cross-site request refused");
  return null;
}

/** Reads a JSON body of at most `maxBytes`. Returns the parsed value or an error response. */
export async function jsonBody(request: NextRequest, maxBytes: number): Promise<{ value: unknown } | { error: NextResponse }> {
  if (request.headers.get("content-type")?.split(";")[0].trim() !== "application/json") {
    return { error: fail(415, "UNSUPPORTED_MEDIA_TYPE", "JSON required") };
  }
  const read = await readBounded(request, maxBytes);
  if (!("text" in read)) return { error: fail(413, "PAYLOAD_TOO_LARGE", "request too large") };
  try {
    return { value: JSON.parse(read.text) };
  } catch {
    return { error: fail(422, "INPUT_INVALID", "invalid request") };
  }
}

export const unauthenticated = () => fail(401, "UNAUTHENTICATED", "sign in with Google to use this feature");
export const storeUnavailable = () => fail(503, "STORE_UNAVAILABLE", "account storage is not available");
