import { test } from "node:test";
import assert from "node:assert/strict";
import { askBackend, classifyResponse, locatorText, locatorsText } from "../lib/r3/ask-client.mjs";

// Shapes follow _public() in src/sarag/app/http.py and CitationView in domain/answer/models.py.
const pdf = { kind: "pdf", page: 2, bbox: { x0: 0, top: 0, x1: 10, bottom: 10 } };
const html = { kind: "html", element_path: "/main/p[1]", capture_ref: "cap" };
const xlsx = { kind: "xlsx", sheet: "Sheet1", row: 2, col: 3 };
const anchor = (id = "c") => ({
  citation_id: id,
  request_trace_id: "t",
  build_id: "b",
  chunk_id: "h",
  source_variant_id: "s",
  locator: pdf,
  issued_at: "2026-11-05T00:00:00+00:00",
  scope_id: null,
});
const citation = {
  label: "E1",
  excerpt: "x",
  source_label: "synthetic",
  span_refs: [pdf],
  anchor: anchor(),
};
const answer = {
  labels: ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"],
  action: "ANSWER",
  answer: "a [E1]",
  reason_code: null,
  citations: [citation],
  trace_id: "t",
  build_id: "b",
  diagnostics: {},
};
const withCitation = (patch) => ({ ...answer, citations: [{ ...citation, ...patch }] });
const withAnchor = (patch) => withCitation({ anchor: { ...anchor(), ...patch } });
const refused = (body, what) => {
  const out = classifyResponse(200, body);
  assert.equal(out.kind, "error", what ?? JSON.stringify(body));
  assert.equal(out.code, "BAD_RESPONSE", what ?? JSON.stringify(body));
};

test("a labelled answer and a labelled abstention are accepted", () => {
  assert.equal(classifyResponse(200, answer).kind, "answer");
  const abstain = { ...answer, action: "ABSTAIN", answer: null, citations: [], reason_code: "NO_EVIDENCE" };
  assert.equal(classifyResponse(200, abstain).kind, "answer");
});

test("positive controls: every locator kind, several citations, a citation that is not inline", () => {
  for (const loc of [pdf, html, xlsx]) {
    assert.equal(classifyResponse(200, withCitation({ span_refs: [loc] })).kind, "answer", loc.kind);
    assert.equal(classifyResponse(200, withAnchor({ locator: loc })).kind, "answer", loc.kind);
  }
  assert.equal(classifyResponse(200, { ...answer, answer: "no inline label here" }).kind, "answer");
  const two = {
    ...answer,
    answer: "a [E1]",
    citations: [citation, { ...citation, label: "E2", anchor: anchor("c2") }],
  };
  assert.equal(classifyResponse(200, two).kind, "answer");
  assert.equal(classifyResponse(200, withAnchor({ scope_id: "scope" })).kind, "answer");
  assert.equal(classifyResponse(200, { ...answer, action: "CLARIFY", answer: null, citations: [] }).kind, "answer");
});

test("Gold citations bind the exact evidence, source and cohort and render its actual address", () => {
  const loc = {
    kind: "gold_sanitized",
    identity: { document_id: "s", edition: "1", sanitized_sha256: "a".repeat(64),
      snapshot_version: "test-snapshot", configuration: "STRICT_VERIFIED",
      approval_digest: "b".repeat(64) },
    block_ordinal: 0,
    locator: { page: 2, bbox: null, table: "p2-t0", row: 0, column: 1 },
  };
  const response = (refs, primary = loc, source = "s") => withCitation({
    span_refs: refs, anchor: { ...anchor(), locator: primary, source_variant_id: source },
  });
  assert.equal(classifyResponse(200, response([loc])).kind, "answer");
  assert.match(locatorText(loc), /Trang 2.*bảng p2-t0.*hàng 0, cột 1/);
  refused(response([loc], loc, "foreign"));
  refused(response([{ ...loc, block_ordinal: 1 }]));
  refused(response([loc, { ...loc, identity: { ...loc.identity, configuration: "EXTENDED_INTERNAL" } }]));
  for (const bad of [
    { ...loc, locator: { ...loc.locator, page: 0 } },
    { ...loc, locator: { ...loc.locator, row: -1 } },
    { ...loc, locator: "https://example.invalid/" },
    { ...loc, cells: [{ locator: "/html/body/p", text: "unexpected" }] },
  ]) refused(response([bad], bad));
});

test("error envelopes stay errors and keep code, trace and Retry-After", () => {
  const out = classifyResponse(503, { error: { code: "BACKEND_WAKING", message: "m", trace_id: "t" } }, "30");
  assert.deepEqual(out, { kind: "error", code: "BACKEND_WAKING", message: "m", traceId: "t", status: 503, retryAfter: "30" });
});

test("anything unexpected is BAD_RESPONSE, never an answer or an abstention", () => {
  const { labels: _drop, ...noLabels } = answer;
  for (const [status, body] of [
    [200, undefined],
    [200, "text"],
    [200, noLabels],
    [200, { ...answer, labels: ["STAGING"] }], // not marked synthetic: must not be displayed
    [200, { ...answer, action: "OTHER" }],
    [200, { ...answer, answer: "" }],
    [200, { ...answer, citations: [{ label: "E1" }] }],
    [500, answer],
  ]) {
    const out = classifyResponse(status, body);
    assert.equal(out.kind, "error", JSON.stringify(body));
    assert.equal(out.code, "BAD_RESPONSE");
  }
});

test("IR-03 probe 1: an answer missing any of the four labels is refused", () => {
  refused({ ...answer, labels: ["SYNTHETIC_ONLY", "TEST_DOUBLE"] });
  for (const label of answer.labels) refused({ ...answer, labels: answer.labels.filter((l) => l !== label) }, label);
});

test("IR-03 probe 2: ANSWER with no citation is refused", () => {
  refused({ ...answer, citations: [] });
  refused({ ...answer, answer: "no inline label", citations: [] });
});

test("IR-03 probe 3: a null locator is refused and locatorText survives it", () => {
  refused(withCitation({ span_refs: [null] }));
  assert.equal(locatorText(null), "không rõ");
});

test("locators of the wrong kind or type are refused", () => {
  for (const loc of [
    undefined, "pdf", 3, [], {},
    { kind: "docx" },
    { kind: { x: 1 } },
    { ...pdf, page: 0 },
    { ...pdf, page: "2" },
    { ...pdf, page: 1.5 },
    { kind: "pdf", page: 2 },
    { ...pdf, bbox: null },
    { ...pdf, bbox: { x0: 5, top: 0, x1: 1, bottom: 1 } },
    { ...pdf, bbox: { x0: -1, top: 0, x1: 1, bottom: 1 } },
    { ...pdf, extra: 1 },
    { ...html, element_path: "" },
    { ...html, element_path: { a: 1 } },
    { kind: "html", element_path: "/a" },
    { ...xlsx, row: 0 },
    { ...xlsx, sheet: null },
    { kind: "xlsx", sheet: "s", row: 1 },
  ]) {
    refused(withCitation({ span_refs: [loc] }), `span_refs ${JSON.stringify(loc)}`);
    refused(withAnchor({ locator: loc }), `anchor ${JSON.stringify(loc)}`);
  }
});

test("citations must be unique and every inline citation must resolve", () => {
  refused({ ...answer, citations: [citation, { ...citation, anchor: anchor("c2") }] }, "duplicate label");
  refused({ ...answer, citations: [citation, { ...citation, label: "E2" }] }, "duplicate citation id");
  refused({ ...answer, answer: "a [E1] [E9]" }, "unresolved inline");
  refused({ ...answer, answer: "a [E9]" }, "only unresolved inline");
  refused({ ...answer, answer: "   " }, "blank answer");
});

test("objects and nulls in rendered fields are refused", () => {
  const obj = { toString: "x" };
  for (const [what, body] of [
    ["answer object", { ...answer, answer: obj }],
    ["answer missing", { ...answer, answer: undefined }],
    ["reason object", { ...answer, reason_code: obj }],
    ["reason number", { ...answer, reason_code: 3 }],
    ["trace object", { ...answer, trace_id: obj }],
    ["trace null", { ...answer, trace_id: null }],
    ["build null", { ...answer, build_id: null }],
    ["diagnostics null", { ...answer, diagnostics: null }],
    ["diagnostics array", { ...answer, diagnostics: [] }],
    ["label object in labels", { ...answer, labels: [...answer.labels, obj] }],
    ["duplicate labels", { ...answer, labels: [...answer.labels, "STAGING"] }],
    ["citation null", { ...answer, citations: [null] }],
    ["citation label object", withCitation({ label: obj })],
    ["excerpt object", withCitation({ excerpt: obj })],
    ["excerpt null", withCitation({ excerpt: null })],
    ["source label object", withCitation({ source_label: obj })],
    ["source label null", withCitation({ source_label: null })],
    ["span_refs object", withCitation({ span_refs: obj })],
    ["anchor null", withCitation({ anchor: null })],
    ["citation id object", withAnchor({ citation_id: obj })],
    ["chunk id null", withAnchor({ chunk_id: null })],
    ["build id number", withAnchor({ build_id: 1 })],
    ["scope object", withAnchor({ scope_id: obj })],
    ["issued_at null", withAnchor({ issued_at: null })],
    ["array body", [answer]],
  ]) {
    refused(body, what);
  }
});

test("askBackend sends only the question, same-origin", async () => {
  let call;
  const fake = async (url, init) => {
    call = { url, init };
    return new Response(JSON.stringify(answer), { status: 200 });
  };
  const out = await askBackend("câu hỏi", fake);
  assert.equal(out.kind, "answer");
  assert.equal(call.url, "/api/ask");
  assert.equal(call.init.method, "POST");
  assert.deepEqual(JSON.parse(call.init.body), { query: "câu hỏi" });
});

test("network failure and a non-JSON body are errors", async () => {
  const down = await askBackend("q", async () => { throw new TypeError("failed"); });
  assert.equal(down.code, "NETWORK");
  const html = await askBackend("q", async () => new Response("<html>", { status: 200 }));
  assert.equal(html.code, "BAD_RESPONSE");
});

test("locators read as text", () => {
  assert.equal(locatorText({ kind: "pdf", page: 3 }), "PDF trang 3");
  assert.equal(locatorText({ kind: "html", element_path: "/a" }), "HTML /a");
  assert.equal(locatorText({ kind: "xlsx", sheet: "S", row: 2, col: 3 }), "XLSX S hàng 2 cột 3");
  assert.equal(locatorText({}), "không rõ");
});

test("locatorText has a safe fallback for any input", () => {
  for (const bad of [null, undefined, 1, "x", [], {}, { kind: "docx" }, { kind: { a: 1 } }, { kind: "pdf", page: {} }, { kind: "html", element_path: {} }, { kind: "xlsx", sheet: "s" }]) {
    assert.equal(locatorText(bad), "không rõ", JSON.stringify(bad));
  }
  assert.equal(locatorsText([]), "không rõ");
  assert.equal(locatorsText([{ kind: "pdf", page: 1 }, null]), "PDF trang 1, không rõ");
});
