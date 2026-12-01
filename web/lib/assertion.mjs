// BFF -> API identity assertion: a short-lived HS256 JWS, verified by sarag/app/auth.py.
// Server-only module (node:crypto); the key never reaches the browser.
import { createHmac, randomUUID } from "node:crypto";

export const ISSUER = "sarag-bff";
export const AUDIENCE = "sarag-api";
export const LIFETIME_S = 60;

function b64url(input) {
  return Buffer.from(input).toString("base64url");
}

/**
 * @param {string} subject verified, allowlisted email of the signed-in tester
 * @param {string} key shared secret (at least 32 bytes)
 * @param {number} [nowSeconds]
 * @param {{ rid: string, tok: number, gen?: string, bdy?: string }} [dispatch] only inside the
 *   SEC-02 dispatch of a budget reservation (lib/chat/rag-provider.mjs): the API generates an
 *   answer only for such a claim; `bdy` is the SHA-256 (hex) of the exact request body (C2).
 * @returns {string}
 */
export function signAssertion(subject, key, nowSeconds = Math.floor(Date.now() / 1000), dispatch = undefined) {
  if (!key || Buffer.byteLength(key, "utf8") < 32) {
    throw new Error("SARAG_API_ASSERTION_KEY must be at least 32 bytes");
  }
  const header = b64url(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const claims = {
    iss: ISSUER,
    aud: AUDIENCE,
    sub: subject.trim().toLowerCase(),
    iat: nowSeconds,
    exp: nowSeconds + LIFETIME_S,
    jti: randomUUID().replaceAll("-", ""),
    ...(dispatch ? { rid: dispatch.rid, tok: dispatch.tok, ...(dispatch.gen ? { gen: dispatch.gen } : {}), ...(dispatch.bdy ? { bdy: dispatch.bdy } : {}) } : {}),
  };
  const body = b64url(JSON.stringify(claims));
  const mac = createHmac("sha256", key).update(`${header}.${body}`).digest("base64url");
  return `${header}.${body}.${mac}`;
}

/**
 * @param {string | null | undefined} email
 * @param {string | undefined} allowlist comma-separated invited emails
 */
export function isInvited(email, allowlist) {
  if (!email) return false;
  const invited = (allowlist ?? "")
    .split(",")
    .map((e) => e.trim().toLowerCase())
    .filter(Boolean);
  return invited.includes(email.trim().toLowerCase());
}
