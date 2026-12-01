// Cloud Run service-to-service authentication for the BFF -> FastAPI call.
// When SARAG_API_IAM_AUDIENCE is set (the backend's run.app URL), the BFF fetches a Google-signed
// ID token for its own service account from the metadata server and sends it in
// X-Serverless-Authorization. Cloud Run IAM checks that header (roles/run.invoker) and strips the
// signature, so the existing Authorization: Bearer <BFF assertion> keeps working unchanged.
// Off Cloud Run (Netlify, local) the variable is unset and nothing changes.
// C5: the fixed metadata host only, no redirect, a bounded token body and a 3 s deadline.
import { egressFetch } from "./egress.mjs";

const METADATA_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity";
const REFRESH_MARGIN_MS = 5 * 60_000;
const MAX_TOKEN_BYTES = 16 * 1024;
const METADATA_ORIGIN = new URL(METADATA_URL).origin;

/** @type {Map<string, { token: string, exp: number }>} */
const cache = new Map();

function expiryMs(token) {
  const part = token.split(".")[1];
  if (!part) return 0;
  try {
    const payload = JSON.parse(Buffer.from(part, "base64url").toString("utf8"));
    return typeof payload.exp === "number" ? payload.exp * 1000 : 0;
  } catch {
    return 0;
  }
}

/**
 * A cached ID token for `audience`, or throws. `fetchImpl` and `now` exist for tests only.
 * @param {string} audience
 * @param {{ fetchImpl?: typeof fetch, now?: () => number }} [options]
 * @returns {Promise<string>}
 */
export async function idTokenFor(audience, { fetchImpl = fetch, now = Date.now } = {}) {
  if (!/^https:\/\/[^\s/]+(\/.*)?$/.test(audience)) throw new Error("IAM audience must be an https URL");
  const hit = cache.get(audience);
  if (hit && hit.exp - REFRESH_MARGIN_MS > now()) return hit.token;
  const url = `${METADATA_URL}?audience=${encodeURIComponent(audience)}&format=full`;
  const res = await egressFetch(url, { headers: { "Metadata-Flavor": "Google" }, signal: AbortSignal.timeout(3_000), cache: "no-store" },
    { fetchImpl, maxBytes: MAX_TOKEN_BYTES, allow: { hosts: [], origins: [METADATA_ORIGIN] } });
  if (!res.ok) throw new Error(`metadata server answered ${res.status}`);
  const token = res.text.trim();
  const exp = expiryMs(token);
  if (!exp) throw new Error("metadata server returned an unreadable token");
  cache.set(audience, { token, exp });
  return token;
}

/** Extra headers for a backend call: {} unless SARAG_API_IAM_AUDIENCE is configured. */
export async function backendIamHeaders(env = process.env, options = {}) {
  const audience = env.SARAG_API_IAM_AUDIENCE;
  if (!audience) return {};
  return { "X-Serverless-Authorization": `Bearer ${await idTokenFor(audience, options)}` };
}

export function _clearIdTokenCache() {
  cache.clear();
}
