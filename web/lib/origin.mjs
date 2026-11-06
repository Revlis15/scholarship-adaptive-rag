// CSRF origin check for the BFF (D610). Behind Netlify, `request.nextUrl.origin` is the
// site's primary URL, not the origin the browser used, so it cannot be the reference. The
// allowed origin is the explicitly configured NEXTAUTH_URL; request Host / X-Forwarded-*
// headers are never consulted.

const LOOPBACK = new Set(["localhost", "127.0.0.1", "[::1]"]);

/**
 * The canonical site origin from NEXTAUTH_URL, or null when it is missing or not acceptable:
 * https only, except http on a loopback host outside production.
 * @param {{ NEXTAUTH_URL?: string, NODE_ENV?: string }} env
 * @returns {string | null}
 */
export function canonicalOrigin(env) {
  const raw = env.NEXTAUTH_URL?.trim();
  if (!raw) return null;
  let url;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.username || url.password) return null;
  if (url.protocol === "https:") return url.origin;
  if (url.protocol === "http:" && LOOPBACK.has(url.hostname) && env.NODE_ENV !== "production") {
    return url.origin;
  }
  return null;
}

/**
 * @param {string | null | undefined} originHeader the request's Origin header
 * @param {{ NEXTAUTH_URL?: string, NODE_ENV?: string }} env
 * @returns {"OK" | "NOT_CONFIGURED" | "REJECTED"}
 */
export function checkSameOrigin(originHeader, env) {
  const allowed = canonicalOrigin(env);
  if (!allowed) return "NOT_CONFIGURED";
  if (!originHeader || originHeader === "null") return "REJECTED";
  let parsed;
  try {
    parsed = new URL(originHeader);
  } catch {
    return "REJECTED";
  }
  // Browsers send an exact serialized origin; anything else (path, slash, case) is refused.
  if (parsed.origin !== originHeader) return "REJECTED";
  return originHeader === allowed ? "OK" : "REJECTED";
}
