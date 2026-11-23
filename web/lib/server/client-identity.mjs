// V12-SEC-03: which client address, if any, the guest rate limit may trust. The answer depends on
// the deployment topology, never on what a request claims about itself.
//
//   SARAG_CLIENT_IP_MODE
//     auto (default)  netlify when the Netlify runtime is detected, otherwise none
//     netlify         x-nf-client-connection-ip, which Netlify's edge sets for every request.
//                     Honoured only on the Netlify runtime (SITE_ID, a reserved read-only variable
//                     Netlify sets for functions and that users cannot override) or in local tests.
//     xff-hops:N      the address N entries from the end of X-Forwarded-For, for a topology where
//                     exactly N trusted proxies append to it (each appends the address it saw).
//                     Example: a Google external Application Load Balancer appends
//                     "<client>, <lb>", so N=2. The operator must verify the real topology first.
//     none            no address is trusted.
//
// Without a trusted address the guest gets no address at all: every such guest shares one strict
// rate-limit subject ("g:unverified"). Rotating a header value then gains nothing. The shared token
// budget and the guest-wide daily ceiling apply on top in every mode.
import { isIP } from "node:net";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The Netlify function runtime, recognised by SITE_ID (reserved; cannot be set by a site). */
export function onNetlifyRuntime(env = process.env) {
  return typeof env.SITE_ID === "string" && UUID.test(env.SITE_ID);
}

/** The effective mode after the environment checks; a mode the runtime cannot back falls to none. */
export function identityMode(env = process.env) {
  const raw = (env.SARAG_CLIENT_IP_MODE ?? "auto").trim().toLowerCase();
  // Local tests may stand in for Netlify's edge, with two explicit opt-ins and never on Cloud Run.
  const testStandIn = env.SARAG_TEST_MODE === "1" && env.SARAG_TEST_TRUST_NF_HEADER === "1" && !env.K_SERVICE;
  const netlifyOk = onNetlifyRuntime(env) || testStandIn;
  if (raw === "auto") return onNetlifyRuntime(env) ? { kind: "netlify" } : { kind: "none" };
  if (raw === "netlify") return netlifyOk ? { kind: "netlify" } : { kind: "none" };
  const hops = /^xff-hops:([1-9])$/.exec(raw);
  if (hops) return { kind: "xff-hops", hops: Number(hops[1]) };
  return { kind: "none" };
}

const valid = (v) => (typeof v === "string" && isIP(v.trim()) ? v.trim() : null);

/**
 * @param {Headers} headers
 * @returns {{ ip: string | null, source: "netlify" | "xff-hops" | "none" }}
 *   ip is null when no trustworthy address exists for this request.
 */
export function clientIdentity(headers, env = process.env) {
  const mode = identityMode(env);
  if (mode.kind === "netlify") {
    return { ip: valid(headers.get("x-nf-client-connection-ip")), source: "netlify" };
  }
  if (mode.kind === "xff-hops") {
    const hops = (headers.get("x-forwarded-for") ?? "").split(",").map((s) => s.trim()).filter(Boolean);
    // Fewer entries than trusted proxies: the chain is not the expected one, trust nothing.
    return { ip: hops.length >= mode.hops ? valid(hops[hops.length - mode.hops]) : null, source: "xff-hops" };
  }
  return { ip: null, source: "none" };
}
