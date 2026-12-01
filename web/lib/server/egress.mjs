// C5: one outbound policy for the BFF's provider calls (Gemini direct, OpenAI direct, the private
// RAG API) and the Cloud Run metadata token helper, matching sarag/adapters/egress.py:
//   * destination allowlist: a fixed provider host over https, the configured RAG API origin, or a
//     loopback http server in local tests only; anything else is refused before a connection opens;
//   * redirects are refused ("error"), so a 3xx can never carry a key or a prompt to another host;
//   * the response body is read up to a byte limit, never in full first;
//   * the caller's AbortSignal carries the timeout; errors are typed codes, never response text.
import { readBounded } from "./body.mjs";

export const PROVIDER_HOSTS = Object.freeze(["generativelanguage.googleapis.com", "api.openai.com"]);
const LOOPBACK = new Set(["127.0.0.1", "localhost", "[::1]"]);

export class EgressError extends Error {
  /** @param {"DESTINATION_NOT_ALLOWED" | "RESPONSE_TOO_LARGE"} code */
  constructor(code) {
    super(code);
    this.name = "EgressError";
    this.code = code;
  }
}

/**
 * @param {string} url
 * @param {{ hosts?: readonly string[], origins?: readonly string[], loopback?: boolean }} allow
 *   hosts: https hosts; origins: exact origins (the configured RAG API); loopback: http/https to
 *   a loopback address (tests and local runs only)
 */
export function destinationAllowed(url, { hosts = PROVIDER_HOSTS, origins = [], loopback = false } = {}) {
  let u;
  try {
    u = new URL(url);
  } catch {
    return false;
  }
  if (u.username || u.password) return false;
  if (origins.includes(u.origin)) return true;
  if (loopback && LOOPBACK.has(u.hostname) && (u.protocol === "http:" || u.protocol === "https:")) return true;
  return u.protocol === "https:" && hosts.includes(u.hostname);
}

/**
 * fetch() under the egress policy. Returns status, headers and the bounded body text; throws
 * EgressError for a refused destination or an oversized body, and the fetch error otherwise
 * (AbortError/TimeoutError from the caller's signal, TypeError for a refused redirect).
 * @param {string} url
 * @param {RequestInit} init
 * @param {{ fetchImpl?: typeof fetch, maxBytes: number, allow: Parameters<typeof destinationAllowed>[1] }} policy
 * @returns {Promise<{ status: number, ok: boolean, headers: Headers, text: string }>}
 */
export async function egressFetch(url, init, { fetchImpl = fetch, maxBytes, allow }) {
  if (!destinationAllowed(url, allow)) throw new EgressError("DESTINATION_NOT_ALLOWED");
  const res = await fetchImpl(url, { ...init, redirect: "error" });
  const body = await readBounded(res, maxBytes);
  if ("tooLarge" in body) throw new EgressError("RESPONSE_TOO_LARGE");
  return { status: res.status, ok: res.ok, headers: res.headers, text: body.text };
}

/** JSON of a bounded body, or undefined when it is not JSON. */
export function jsonOf(text) {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}
