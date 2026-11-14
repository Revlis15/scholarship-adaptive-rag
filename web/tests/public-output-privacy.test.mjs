import { test } from "node:test";
import assert from "node:assert/strict";
import { maskPublicProviderAnswer } from "../lib/chat/outbound-privacy.mjs";

test("public provider response masks contact values before history or response", () => {
  const text = "Contact +82-42-865-2426, +1 (212) 555-0100, 0912 345 678, or alice@university.edu.";
  const masked = maskPublicProviderAnswer(text);
  assert.equal(masked.includes("@"), false);
  assert.equal(masked.includes("865-2426"), false);
  assert.equal(masked.includes("555-0100"), false);
  assert.equal(masked.includes("345 678"), false);
  assert.equal((masked.match(/\[PHONE\]/g) ?? []).length, 3);
  assert.equal((masked.match(/\[EMAIL\]/g) ?? []).length, 1);
});

test("policy text, awards and application dates are not destroyed", () => {
  const original = "2026-2027, 22 April 2027, 2000 USD, 12,000,000 VND, 3 scholarships.";
  assert.equal(maskPublicProviderAnswer(original), original);
});

test("nontext provider answer fails closed", () => {
  assert.throws(() => maskPublicProviderAnswer({ text: "foo" }), TypeError);
});
