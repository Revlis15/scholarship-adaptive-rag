import { test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { isInvited, signAssertion } from "../lib/assertion.mjs";

const KEY = "test-only-assertion-key-0123456789abcdef";

test("assertion is a verifiable HS256 JWS with short lifetime", () => {
  const token = signAssertion("  Tester@Example.com ", KEY, 1_900_000_000);
  const [header, body, mac] = token.split(".");
  assert.deepEqual(JSON.parse(Buffer.from(header, "base64url")), { alg: "HS256", typ: "JWT" });
  const claims = JSON.parse(Buffer.from(body, "base64url"));
  assert.equal(claims.sub, "tester@example.com");
  assert.equal(claims.iss, "sarag-bff");
  assert.equal(claims.aud, "sarag-api");
  assert.equal(claims.exp - claims.iat, 60);
  assert.ok(claims.jti.length >= 16);
  const expected = createHmac("sha256", KEY).update(`${header}.${body}`).digest("base64url");
  assert.equal(mac, expected);
  assert.notEqual(signAssertion("a@b.c", KEY), signAssertion("a@b.c", KEY)); // fresh jti
});

test("short keys are refused", () => {
  assert.throws(() => signAssertion("a@b.c", "short"));
});

test("allowlist matching is exact and case-insensitive", () => {
  assert.equal(isInvited("Tester@Example.com", "tester@example.com, other@x.y"), true);
  assert.equal(isInvited("tester@example.com.evil", "tester@example.com"), false);
  assert.equal(isInvited("", "tester@example.com"), false);
  assert.equal(isInvited("tester@example.com", ""), false);
});
