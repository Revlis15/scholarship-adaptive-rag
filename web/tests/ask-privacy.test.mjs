import { test } from "node:test";
import assert from "node:assert/strict";
import { legacyAskPayloadIsSafe, legacyAskAnswerIsSafe, safeBackendErrorCode } from "../lib/r3/ask-privacy.mjs";

const locator = { kind: "pdf", page: 3, bbox: { x0: 40, top: 10, x1: 150, bottom: 100 } };
const clean = {
  labels: ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"],
  action: "ANSWER", answer: "Scholarship 2026-2027 [E1]", reason_code: null,
  citations: [{
    label: "E1", excerpt: "Application deadline 22 April 2027",
    source_label: "TEST source", span_refs: [locator],
    anchor: {
      citation_id: "c1", request_trace_id: "t1", build_id: "b1",
      chunk_id: "k1", source_variant_id: "s1", locator,
      issued_at: "2026-11-12T00:00:00+00:00", scope_id: null,
    },
  }],
  diagnostics: { steps: [{ component: "context", detail: { rank: 1 } }] },
};

test("safe original answer and citation object survive unmodified", () => {
  const before = JSON.stringify(clean);
  assert.equal(legacyAskAnswerIsSafe(clean), true);
  assert.equal(JSON.stringify(clean), before);
});

test("answer text, exact excerpts, source labels and diagnostic details fail closed", () => {
  const variants = [
    { ...clean, answer: "Please contact person@example.edu [E1]" },
    { ...clean, citations: [{ ...clean.citations[0], excerpt: "+82-42-865-2426" }] },
    { ...clean, citations: [{ ...clean.citations[0], source_label: "0912 345 678" }] },
    { ...clean, diagnostics: { steps: [{ detail: { debug: "Contact person@example.edu" } }] } },
    { ...clean, citations: [{ ...clean.citations[0], anchor: {
      ...clean.citations[0].anchor, source_variant_id: "qa@example.edu",
    } }] },
    { ...clean, citations: [{ ...clean.citations[0], span_refs: [{
      kind: "html", element_path: "/contact/0912 345 678", capture_ref: "x",
    }] }] },
  ];
  for (const candidate of variants) assert.equal(legacyAskAnswerIsSafe(candidate), false);
});

test("unknown and malformed return values fail closed", () => {
  for (const value of [null, [], "raw", { ...clean, answer: { text: "x" } },
    { ...clean, citations: {} }, { ...clean, diagnostics: null }]) {
    assert.equal(legacyAskAnswerIsSafe(value), false);
  }
  assert.equal(legacyAskPayloadIsSafe({ suspicious: undefined }), false);
});

test("dates, budgets and clean citation locators retain their original bytes", () => {
  const original = "2026-2027, 2,000 USD, 12,000,000 VND, 22 April 2027";
  const payload = { ...clean, answer: original, citations: [{
    ...clean.citations[0], excerpt: original,
  }] };
  assert.equal(legacyAskAnswerIsSafe(payload), true);
  assert.equal(payload.citations[0].span_refs[0], locator);
});

test("upstream error code may pass only strict ASCII identifier; messages never pass", () => {
  assert.equal(safeBackendErrorCode({ error: {
    code: "INDEX_STALE", message: "user@example.edu",
  } }), "INDEX_STALE");
  for (const value of [null, { error: { code: "secret@example.edu" } },
    { error: { code: "BAD CODE" } }, { error: { code: 3 } }]) {
    assert.equal(safeBackendErrorCode(value), "UPSTREAM_ERROR");
  }
});
