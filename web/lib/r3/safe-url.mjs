// Only plain public links reach the browser (INTERACTION_SPEC_R3: "Withheld when the link
// carries an access parameter"; "Never guess a link"). A withheld link becomes null; the UI
// then says the original link is not shown.
const SHARE_HOSTS = /(^|\.)sharepoint\.com$|(^|\.)1drv\.ms$|(^|\.)onedrive\.live\.com$/i;
const ACCESS_PARAMS = /^(e|token|access_token|auth|key|sig|signature|sv|se|code|file|fname)$/i;

/**
 * @param {string | null | undefined} raw
 * @returns {string | null}
 */
export function publicLink(raw) {
  if (!raw) return null;
  let url;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") return null;
  if (url.username || url.password) return null;
  if (SHARE_HOSTS.test(url.hostname)) return null;
  for (const name of url.searchParams.keys()) if (ACCESS_PARAMS.test(name)) return null;
  return url.href;
}
