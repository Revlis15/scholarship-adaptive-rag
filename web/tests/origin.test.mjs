import { test } from "node:test";
import assert from "node:assert/strict";
import { canonicalOrigin, checkSameOrigin } from "../lib/origin.mjs";

const SITE = "https://scholarlens.netlify.app";
const PROD = { NEXTAUTH_URL: SITE, NODE_ENV: "production" };

test("the public origin matches the configured site", () => {
  assert.equal(checkSameOrigin(SITE, PROD), "OK");
  // NEXTAUTH_URL may carry a path or trailing slash; only its origin counts
  assert.equal(checkSameOrigin(SITE, { ...PROD, NEXTAUTH_URL: `${SITE}/api/auth` }), "OK");
});

test("an internal, proxy-derived request URL is irrelevant", () => {
  // The route never passes request.nextUrl.origin (e.g. http://127.0.0.1:3000 behind a proxy);
  // only the browser Origin and the configured site are compared.
  const internal = "http://127.0.0.1:3000";
  assert.equal(checkSameOrigin(SITE, PROD), "OK");
  assert.equal(checkSameOrigin(internal, PROD), "REJECTED");
});

test("other domains, subdomains and schemes are rejected", () => {
  for (const origin of [
    "https://evil.example",
    "https://scholarlens.netlify.app.evil.example",
    "https://feat-staging-app--scholarlens.netlify.app", // Netlify branch alias
    "https://abc123--scholarlens.netlify.app", // deploy permalink
    "https://netlify.app",
    "http://scholarlens.netlify.app", // http vs the https site
    "https://scholarlens.netlify.app:8443",
  ]) {
    assert.equal(checkSameOrigin(origin, PROD), "REJECTED", origin);
  }
});

test("missing, null and malformed Origin headers are rejected", () => {
  for (const origin of [
    undefined,
    null,
    "",
    "null",
    "scholarlens.netlify.app",
    "https://",
    "not a url",
    `${SITE}/`, // browsers never send a path or trailing slash
    `${SITE}/api/ask`,
    "HTTPS://SCHOLARLENS.NETLIFY.APP",
    "https://user:pw@scholarlens.netlify.app",
  ]) {
    assert.equal(checkSameOrigin(origin, PROD), "REJECTED", String(origin));
  }
});

test("a missing or invalid NEXTAUTH_URL fails closed", () => {
  for (const env of [
    {},
    { NODE_ENV: "production" },
    { NEXTAUTH_URL: "", NODE_ENV: "production" },
    { NEXTAUTH_URL: "scholarlens.netlify.app", NODE_ENV: "production" },
    { NEXTAUTH_URL: "http://scholarlens.netlify.app", NODE_ENV: "production" },
    { NEXTAUTH_URL: "http://localhost:3100", NODE_ENV: "production" },
    { NEXTAUTH_URL: "ftp://scholarlens.netlify.app", NODE_ENV: "production" },
    { NEXTAUTH_URL: "https://user:pw@scholarlens.netlify.app", NODE_ENV: "production" },
  ]) {
    assert.equal(canonicalOrigin(env), null, JSON.stringify(env));
    assert.equal(checkSameOrigin(SITE, env), "NOT_CONFIGURED", JSON.stringify(env));
  }
});

test("http on localhost works for local development only", () => {
  const dev = { NEXTAUTH_URL: "http://localhost:3100", NODE_ENV: "development" };
  assert.equal(checkSameOrigin("http://localhost:3100", dev), "OK");
  assert.equal(checkSameOrigin("http://localhost:3999", dev), "REJECTED");
  assert.equal(checkSameOrigin("http://127.0.0.1:3100", dev), "REJECTED");
  assert.equal(canonicalOrigin({ NEXTAUTH_URL: "http://evil.example", NODE_ENV: "development" }), null);
});
