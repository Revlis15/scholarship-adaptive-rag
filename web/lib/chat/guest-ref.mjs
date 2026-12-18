// PFR-04: guest multi-turn chat without server-side storage.
//
// A guest's conversation lives only in the browser tab. An earlier RAG answer may re-enter a new
// prompt only with the provenance the server recorded for it (F2): every document the model
// received, bound to the index. For an account that provenance is stored with the thread; for a
// guest the BFF returns it sealed in an opaque reference, `v1.<payload>.<mac>`:
//
//   payload = { i: index_ref, d: documents, h: SHA-256 of the answer text as history carries it
//               (first HISTORY_MESSAGE_CHARS characters), e: expiry (epoch seconds) }
//   mac     = HMAC-SHA-256 under a key derived from NEXTAUTH_SECRET for this purpose only.
//
// The browser cannot forge or alter it (other documents, another answer text, a later expiry),
// and the API re-checks every document against the current index and policy at dispatch, as for an
// account. Nothing is stored: no new retention. A reference only vouches for text the holder
// already has, so a replayed one gives nothing beyond that text; it expires after GUEST_REF_TTL_S.
import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import { DOCUMENT_ID, HISTORY_MESSAGE_CHARS, INDEX_REF, MAX_DEPENDENCIES } from "./answer-provenance.mjs";

export const GUEST_REF_TTL_S = 4 * 60 * 60;
export const GUEST_REF_MAX_CHARS = 4096;
export const GUEST_REF = /^v1\.[A-Za-z0-9_-]{1,4000}\.[A-Za-z0-9_-]{43}$/;

const keyFor = (secret) => createHmac("sha256", secret).update("sl-guest-history-ref-v1").digest();
const textHash = (content) => createHash("sha256").update(String(content).slice(0, HISTORY_MESSAGE_CHARS), "utf8").digest("hex");
const mac = (key, payload) => createHmac("sha256", key).update(payload).digest("base64url");

/**
 * @param {{ secret: string, index: string, docs: string[], content: string, now?: number }} input
 * @returns {string | null} null when the provenance is not one that history may carry
 */
export function signGuestRef({ secret, index, docs, content, now = Date.now() }) {
  if (!secret || typeof index !== "string" || !INDEX_REF.test(index)) return null;
  if (!Array.isArray(docs) || docs.length > MAX_DEPENDENCIES || !docs.every((d) => typeof d === "string" && DOCUMENT_ID.test(d))) return null;
  const payload = Buffer.from(JSON.stringify({
    i: index, d: [...new Set(docs)].sort(), h: textHash(content), e: Math.floor(now / 1000) + GUEST_REF_TTL_S,
  }), "utf8").toString("base64url");
  const ref = `v1.${payload}.${mac(keyFor(secret), payload)}`;
  return ref.length <= GUEST_REF_MAX_CHARS ? ref : null;
}

/**
 * The provenance a guest history turn may carry, or null (forged, altered, expired, for other
 * text, or malformed). Never throws.
 * @param {{ secret: string, ref: unknown, content: string, now?: number }} input
 * @returns {{ index: string, docs: string[] } | null}
 */
export function verifyGuestRef({ secret, ref, content, now = Date.now() }) {
  if (!secret || typeof ref !== "string" || ref.length > GUEST_REF_MAX_CHARS || !GUEST_REF.test(ref)) return null;
  const [, payload, tag] = ref.split(".");
  const want = Buffer.from(mac(keyFor(secret), payload));
  const got = Buffer.from(tag);
  if (want.length !== got.length || !timingSafeEqual(want, got)) return null;
  let p;
  try {
    p = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
  } catch {
    return null;
  }
  if (!p || typeof p !== "object" || typeof p.i !== "string" || !INDEX_REF.test(p.i)) return null;
  if (!Array.isArray(p.d) || p.d.length > MAX_DEPENDENCIES || !p.d.every((d) => typeof d === "string" && DOCUMENT_ID.test(d))) return null;
  if (!Number.isInteger(p.e) || p.e < Math.floor(now / 1000)) return null;
  if (p.h !== textHash(content)) return null;
  return { index: p.i, docs: [...p.d] };
}
