// PFR-01..04 (product functional readiness): programme/cycle scope to the API, guest multi-turn
// provenance references, verified source links in citations. Functional QA only.
import { test } from "node:test";
import assert from "node:assert/strict";
import { GUEST_REF, GUEST_REF_TTL_S, signGuestRef, verifyGuestRef } from "../lib/chat/guest-ref.mjs";
import { parseChatRequest, trimHistory } from "../lib/chat/policy.mjs";
import { fitRagHistory } from "../lib/chat/answer-provenance.mjs";
import { classifyChatResponse, guestHistory } from "../lib/chat/chat-client.mjs";
import { createRagProvider } from "../lib/chat/rag-provider.mjs";
import { validApiAnswer } from "../lib/r3/ask-client.mjs";

const SECRET = "s".repeat(48);
const INDEX = `sl-product-hust-strict79-bgem3-v1@${"a".repeat(64)}`;
const DOCS = ["HUST-040", "DOC-015"];
const NOW = Date.UTC(2026, 11, 18, 8, 0, 0);
const ANSWER = "Sinh viên cần GPA từ 2.5 [E1].";

test("guest ref: the server's seal round-trips with the same answer text", () => {
  const ref = signGuestRef({ secret: SECRET, index: INDEX, docs: DOCS, content: ANSWER, now: NOW });
  assert.match(ref, GUEST_REF);
  assert.deepEqual(verifyGuestRef({ secret: SECRET, ref, content: ANSWER, now: NOW + 1000 }), { index: INDEX, docs: ["DOC-015", "HUST-040"] });
  // History carries the first 1500 characters: the seal covers exactly that.
  const long = "x".repeat(2000);
  const r2 = signGuestRef({ secret: SECRET, index: INDEX, docs: DOCS, content: long, now: NOW });
  assert.ok(verifyGuestRef({ secret: SECRET, ref: r2, content: long.slice(0, 1500), now: NOW }));
});

test("guest ref: tampering, other text, another secret, expiry and junk are all refused", () => {
  const ref = signGuestRef({ secret: SECRET, index: INDEX, docs: DOCS, content: ANSWER, now: NOW });
  const [v, payload, tag] = ref.split(".");
  const forged = Buffer.from(JSON.stringify({ ...JSON.parse(Buffer.from(payload, "base64url").toString()), d: ["HUST-005"] })).toString("base64url");
  const cases = [
    { ref: `${v}.${forged}.${tag}`, content: ANSWER }, // provenance tampering (other documents)
    { ref: `${v}.${payload}.${"A".repeat(43)}`, content: ANSWER }, // forged MAC
    { ref, content: "Một câu trả lời khác [E1]." }, // the seal of another answer
    { ref: "v2.abc.def", content: ANSWER },
    { ref: 42, content: ANSWER },
    { ref: "", content: ANSWER },
  ];
  for (const c of cases) assert.equal(verifyGuestRef({ secret: SECRET, now: NOW, ...c }), null);
  assert.equal(verifyGuestRef({ secret: "t".repeat(48), ref, content: ANSWER, now: NOW }), null);
  assert.equal(verifyGuestRef({ secret: SECRET, ref, content: ANSWER, now: NOW + (GUEST_REF_TTL_S + 1) * 1000 }), null);
  assert.equal(verifyGuestRef({ secret: "", ref, content: ANSWER, now: NOW }), null);
});

test("guest ref: never issued for provenance history may not carry", () => {
  assert.equal(signGuestRef({ secret: SECRET, index: "bad", docs: DOCS, content: ANSWER }), null);
  assert.equal(signGuestRef({ secret: SECRET, index: INDEX, docs: ["../etc"], content: ANSWER }), null);
  assert.equal(signGuestRef({ secret: SECRET, index: INDEX, docs: Array.from({ length: 65 }, (_, i) => `D-${i}`), content: ANSWER }), null);
  assert.equal(signGuestRef({ secret: "", index: INDEX, docs: DOCS, content: ANSWER }), null);
});

test("policy: a ref is accepted only on an assistant turn and only in the sealed format", () => {
  const ref = signGuestRef({ secret: SECRET, index: INDEX, docs: DOCS, content: ANSWER, now: NOW });
  const ok = parseChatRequest({ message: "Còn quyền lợi thì sao?", history: [{ role: "user", content: "Điều kiện?" }, { role: "assistant", content: ANSWER, ref }] });
  assert.equal(ok.ok, true);
  assert.equal(ok.value.history[1].ref, ref);
  for (const history of [
    [{ role: "user", content: "x", ref }],
    [{ role: "assistant", content: "x", ref: "not-a-ref" }],
    [{ role: "assistant", content: "x", ref: 7 }],
    [{ role: "assistant", content: "x", sources: ["HUST-040"] }], // client-declared provenance
    [{ role: "assistant", content: "x", index: INDEX }],
  ]) assert.equal(parseChatRequest({ message: "q", history }).ok, false, JSON.stringify(history));
});

test("guest follow-up: a verified turn reaches the RAG request with its provenance; an unsealed one is left out", () => {
  const ref = signGuestRef({ secret: SECRET, index: INDEX, docs: DOCS, content: ANSWER, now: Date.now() });
  const fromBrowser = [
    { role: "user", content: "Điều kiện OUICP-S?" }, { role: "assistant", content: ANSWER, ref },
    { role: "user", content: "Còn NCKU?" }, { role: "assistant", content: "Câu trả lời không có seal [E1]." },
  ];
  // What the route does: verify each sealed turn, then the usual limits and F2 fit.
  const verified = fromBrowser.map((h) => {
    const v = h.role === "assistant" && h.ref ? verifyGuestRef({ secret: SECRET, ref: h.ref, content: h.content }) : null;
    return v ? { role: h.role, content: h.content, sources: v.docs, index: v.index } : { role: h.role, content: h.content };
  });
  const history = fitRagHistory(trimHistory(verified), "Hạn nộp là khi nào?");
  assert.deepEqual(history, [
    { role: "user", content: "Điều kiện OUICP-S?" },
    { role: "assistant", content: ANSWER, sources: ["DOC-015", "HUST-040"], index: INDEX },
  ]);
});

test("client: guest history sends each answer's ref unchanged; malformed refs from a response are dropped", () => {
  const ref = signGuestRef({ secret: SECRET, index: INDEX, docs: DOCS, content: ANSWER, now: NOW });
  assert.deepEqual(guestHistory([{ q: "Điều kiện?", a: ANSWER, ref }, { q: "Quyền lợi?", a: "Không có seal" }]), [
    { role: "user", content: "Điều kiện?" }, { role: "assistant", content: ANSWER, ref },
    { role: "user", content: "Quyền lợi?" }, { role: "assistant", content: "Không có seal" },
  ]);
  const rag = {
    labels: ["STAGING", "NON_BENCHMARK", "TEST_DOUBLE"], action: "ANSWER", answer: ANSWER, reason_code: null,
    citations: [CITATION], trace_id: "t", build_id: "b", diagnostics: {},
  };
  const good = classifyChatResponse(200, { provider: "adaptive-rag", saved: false, threadId: null, rag, historyRef: ref });
  assert.equal(good.answer.historyRef, ref);
  const bad = classifyChatResponse(200, { provider: "adaptive-rag", saved: false, threadId: null, rag, historyRef: "x" });
  assert.equal(bad.kind, "answer");
  assert.equal(bad.answer.historyRef, undefined);
});

const LOC = { kind: "html", element_path: "/html[1]/body[1]/p[1]", capture_ref: "x" };
const CITATION = {
  label: "E1", excerpt: "…", source_label: "Thông báo", span_refs: [LOC],
  anchor: { citation_id: "c1", request_trace_id: "t", build_id: "b", chunk_id: "ch", source_variant_id: "HUST-040", issued_at: "2026-12-18T00:00:00Z", scope_id: null, locator: LOC },
};
const answerWith = (source) => ({
  labels: ["STAGING", "NON_BENCHMARK"], action: "ANSWER", answer: "A [E1]", reason_code: null,
  citations: [{ ...CITATION, source }], trace_id: "t", build_id: "b", diagnostics: {},
});

test("citations: a source link is accepted only as a verified https link of a known kind", () => {
  const validApi = (d) => validApiAnswer(d, ["STAGING", "NON_BENCHMARK"]);
  const link = { published: "2026-10-20", url: "https://hust.edu.vn/a", url_kind: "DIRECT", host: "hust.edu.vn", version_note: true };
  assert.equal(validApi(answerWith(link)), true);
  assert.equal(validApi(answerWith(undefined)), true);
  assert.equal(validApi(answerWith(null)), true);
  assert.equal(validApi(answerWith({ published: null, url: null, url_kind: null, host: null })), true);
  for (const bad of [
    { ...link, url: "http://hust.edu.vn/a", host: "hust.edu.vn" },
    { ...link, url: "javascript:alert(1)" },
    { ...link, host: "evil.example" },
    { ...link, url_kind: "SIGNED" },
    { ...link, published: "20/10/2026" },
    { ...link, url: "https://user:pw@hust.edu.vn/a", host: "hust.edu.vn" },
    { published: null, url: null, url_kind: "DIRECT", host: null },
    "https://hust.edu.vn/a",
  ]) assert.equal(validApi(answerWith(bad)), false, JSON.stringify(bad));
});

test("rag provider: the validated programme/cycle scope reaches the API body; none without a scope", async () => {
  const seen = [];
  const fetchImpl = async (url, init) => {
    seen.push(JSON.parse(init.body));
    return new Response(JSON.stringify({ ...answerWith(null), labels: ["STAGING", "NON_BENCHMARK", "TEST_DOUBLE"], usage: { input_tokens: 1, output_tokens: 1, source: "estimate" } }), { status: 200 });
  };
  const env = { SARAG_API_URL: "https://api.example/", SARAG_API_ASSERTION_KEY: "k".repeat(40), SARAG_RAG_PRINCIPAL: "chat@bff.internal", SARAG_RAG_GENERATION_LABEL: "test-double" };
  const p = createRagProvider(env, { fetchImpl, iamHeaders: async () => ({}) });
  const dispatch = { id: "0b9a3a8e-3f57-4f0c-9d55-6d7cbd3f3c11", tokens: 5000 };
  await p.generate({ messages: [{ role: "user", content: "Điều kiện?" }], dispatch, scope: { programme_id: "HUST-009", cycle_id: "HUST-040" } });
  await p.generate({ messages: [{ role: "user", content: "Điều kiện?" }], dispatch });
  assert.deepEqual(seen[0], { query: "Điều kiện?", history: [], scope: { programme_id: "HUST-009", cycle_id: "HUST-040" } });
  assert.deepEqual(seen[1], { query: "Điều kiện?", history: [] });
});
