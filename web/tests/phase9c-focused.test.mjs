// Phase 9C focused closure, web side of F2: the BFF keeps the server-side provenance of RAG answers
// (every document the model received, bound to the index reference it was recorded under), reuses
// a stored answer only with it and within the shared history contract, and withholds a stored
// answer when a dependency is revoked, unknown, from another index or cannot be checked.
// Spies and the local database engine only: no API, provider or network.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import {
  DOCUMENT_ID, HISTORY_MESSAGE_CHARS, HISTORY_MESSAGES, INDEX_REF, MAX_DEPENDENCIES, MAX_PROVENANCE_BATCHES,
  PROVENANCE_BATCH, RAG_PROVIDER, REQUEST_BODY_BYTES, WITHHELD_TEXT,
  dependenciesOf, fitRagHistory, historyFor, historyTurn, storedDependencies, withholdRevoked,
} from "../lib/chat/answer-provenance.mjs";
import { createProvenanceCheck, createRagProvider } from "../lib/chat/rag-provider.mjs";
import { parseChatRequest, trimHistory } from "../lib/chat/policy.mjs";
import { startDb } from "./v12-db.mjs";
import * as S from "../lib/server/store.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const IX = `ix@${"a".repeat(64)}`;
const IX_OLD = `ix-old@${"b".repeat(64)}`;
const docs = (n, p = "D") => Array.from({ length: n }, (_, i) => `${p}${String(i).padStart(3, "0")}`);
const rag = (deps, extra = {}) => ({ role: "assistant", content: "answer", provider: RAG_PROVIDER, metadata: deps === undefined ? {} : { deps }, ...extra });
const turn = (sources, index = IX, content = "answer") => ({ role: "assistant", content, sources, ...(index ? { index } : {}) });

test("F2: one contract with the API (src/sarag/app/history_contract.py)", () => {
  const py = fs.readFileSync(path.join(WEB, "..", "src", "sarag", "app", "history_contract.py"), "utf8");
  const num = (name) => Number(py.match(new RegExp(`^${name} = ([0-9_]+)$`, "m"))[1].replaceAll("_", ""));
  const re = (name) => py.match(new RegExp(`^${name} = r"(.+)"$`, "m"))[1];
  assert.equal(HISTORY_MESSAGES, num("HISTORY_MESSAGES"));
  assert.equal(HISTORY_MESSAGE_CHARS, num("HISTORY_MESSAGE_CHARS"));
  assert.equal(MAX_DEPENDENCIES, num("MAX_DEPENDENCIES"));
  assert.equal(PROVENANCE_BATCH, num("PROVENANCE_BATCH"));
  assert.equal(REQUEST_BODY_BYTES, num("REQUEST_BODY_BYTES"));
  assert.equal(DOCUMENT_ID.source, re("DOCUMENT_ID"));
  assert.equal(INDEX_REF.source, re("INDEX_REF"));
  // the largest provenance batch fits the body cap
  assert.ok(Buffer.byteLength(JSON.stringify({ index: `${"i".repeat(80)}@${"0".repeat(64)}`, documents: Array(PROVENANCE_BATCH).fill("D".repeat(200)) })) < REQUEST_BODY_BYTES);
});

test("F2: provenance comes from the API answer, bound to its index, never from its citations", () => {
  assert.deepEqual(dependenciesOf({ provenance: { index_ref: IX, documents: ["B", "A", "A"] } }), { index: IX, docs: ["A", "B"] });
  assert.equal(dependenciesOf({ provenance: { documents: ["A"] } }), null); // no index reference
  assert.equal(dependenciesOf({ citations: [{ anchor: { source_variant_id: "A" } }] }), null);
  assert.equal(dependenciesOf({ provenance: { index_ref: IX, documents: ["ok", "bad id!"] } }), null); // never a subset
  assert.deepEqual(dependenciesOf({ provenance: { index_ref: IX, documents: docs(MAX_DEPENDENCIES) } })?.docs.length, MAX_DEPENDENCIES);
  assert.equal(dependenciesOf({ provenance: { index_ref: IX, documents: docs(MAX_DEPENDENCIES + 1) } }), null);
  assert.deepEqual(dependenciesOf({ provenance: { index_ref: IX, documents: [] } }), { index: IX, docs: [] });
  assert.deepEqual(storedDependencies({ deps: { index: IX, docs: ["SYN-DOC-1"] } }), { index: IX, docs: ["SYN-DOC-1"] });
  assert.equal(storedDependencies({ deps: ["SYN-DOC-1"] }), null); // the earlier, unbound list: legacy
  assert.equal(storedDependencies({ citations: [{ doc: "SYN-DOC-1" }] }), null);
});

test("F2: stored answers become history only with bound provenance; a provider switch drops RAG answers", () => {
  const thread = [
    { role: "user", content: "q1" }, rag({ index: IX, docs: ["A", "B"] }, { content: "a1" }),
    { role: "user", content: "q2" }, rag(undefined, { content: "legacy" }),
    { role: "user", content: "q3" }, { role: "assistant", content: "direct", provider: "gemini", metadata: {} },
    { role: "user", content: "q4" },
  ];
  assert.deepEqual(historyTurn(thread[1], RAG_PROVIDER), { role: "assistant", content: "a1", sources: ["A", "B"], index: IX });
  assert.deepEqual(historyFor(thread, RAG_PROVIDER), [
    { role: "user", content: "q1" }, { role: "assistant", content: "a1", sources: ["A", "B"], index: IX },
    { role: "user", content: "q3" }, { role: "assistant", content: "direct", sources: [] },
    { role: "user", content: "q4" },
  ]);
  // a direct provider cannot check index provenance: RAG answers stay out of its prompt
  assert.deepEqual(historyFor(thread, "gemini").map((m) => m.content), ["q3", "direct", "q4"]);
});

test("F2: 7 and more dependencies travel complete; accumulation, the limits and whole-turn removal", () => {
  const q = "Câu hỏi tiếp?";
  const seven = fitRagHistory([{ role: "user", content: "q" }, turn(docs(7))], q);
  assert.deepEqual(seven.at(-1).sources, docs(7)); // case 1: no 422, nothing cut
  // case 2: dependencies accumulate over follow-ups; each newer set holds the older one
  const t1 = docs(10), t2 = [...t1, ...docs(20, "E")], t3 = [...t2, ...docs(30, "F")];
  const chain = [{ role: "user", content: "q1" }, turn(t1), { role: "user", content: "q2" }, turn(t2), { role: "user", content: "q3" }, turn(t3)];
  const fitted = fitRagHistory(chain, q);
  assert.equal(fitted.length, 6);
  assert.deepEqual(fitted.at(-1).sources, t3);
  // case 3: at the limit kept; past it the turn and everything older are left out whole
  assert.equal(fitRagHistory([{ role: "user", content: "q" }, turn(docs(MAX_DEPENDENCIES))], q).length, 2);
  const over = fitRagHistory([{ role: "user", content: "q" }, turn(docs(MAX_DEPENDENCIES + 1))], q);
  assert.deepEqual(over, []); // not a 64-document part of 65
  const union = fitRagHistory([{ role: "user", content: "old" }, turn(docs(40, "X")), { role: "user", content: "new" }, turn(docs(40, "Y"))], q);
  assert.deepEqual(union.map((m) => m.content), ["new", "answer"]); // 80 > 64: the older turn ends the history
  // message count and body bytes are separate limits
  const many = Array.from({ length: 10 }, (_, i) => (i % 2 ? turn([]) : { role: "user", content: `q${i}` }));
  assert.equal(fitRagHistory(many, q).length, HISTORY_MESSAGES);
  const long = Array.from({ length: 6 }, (_, i) => (i % 2 ? turn(docs(64, `L${i}`), IX, "ê".repeat(1500)) : { role: "user", content: "\u0001".repeat(1500) }));
  const big = fitRagHistory(long, q);
  assert.ok(Buffer.byteLength(JSON.stringify({ query: q, history: big }), "utf8") <= REQUEST_BODY_BYTES);
  assert.ok(big.length < 6 && big.length >= 2);
  // unverifiable turns (guest copy, unbound, malformed) are left out with their question
  const guest = fitRagHistory([{ role: "user", content: "g1" }, { role: "assistant", content: "guest" }, { role: "user", content: "g2" }, turn(["A"], null)], q);
  assert.deepEqual(guest, []);
});

test("F2: the RAG request body fits the API cap and carries the fitted history", async () => {
  const seen = [];
  const env = { SARAG_API_URL: "http://127.0.0.1:1", SARAG_API_ASSERTION_KEY: "k".repeat(40), SARAG_RAG_PRINCIPAL: "chat@bff.internal", SARAG_RAG_GENERATION_LABEL: "test-double" };
  const ok = { labels: ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"], action: "ABSTAIN", answer: null, citations: [], usage: { input_tokens: 0, output_tokens: 0 } };
  const p = createRagProvider(env, { fetchImpl: async (url, init) => { seen.push(init); return new Response(JSON.stringify(ok)); }, iamHeaders: async () => ({}) });
  const messages = [...Array.from({ length: 6 }, (_, i) => (i % 2 ? turn(docs(7, `S${i}`), IX, "â".repeat(1500)) : { role: "user", content: "ơ".repeat(1500) })), { role: "user", content: "ư".repeat(1000) }];
  await p.generate({ messages, dispatch: { id: "0e5a7c4e-9c1b-4a3e-8f6d-2b1c3d4e5f60", tokens: 5000 } });
  assert.ok(Buffer.byteLength(seen[0].body, "utf8") <= REQUEST_BODY_BYTES);
  const sent = JSON.parse(seen[0].body).history;
  assert.ok(sent.length >= 2 && sent[0].role === "user");
  for (const m of sent.filter((m) => m.role === "assistant")) assert.equal(m.sources.length, 7);
});

test("F2: guests cannot send provenance; the browser copy never carries sources", () => {
  const bad = parseChatRequest({ message: "q", history: [{ role: "user", content: "a" }, { role: "assistant", content: "b", sources: ["A"], index: IX }] });
  assert.equal(bad.ok, false);
  const good = parseChatRequest({ message: "q", history: [{ role: "user", content: "a" }, { role: "assistant", content: "b" }] });
  assert.deepEqual(fitRagHistory(trimHistory(good.value.history), "q"), []); // left out, with its question
});

test("F2: stored answers are withheld per batch and per index; failures fail closed", async () => {
  const many = docs(300);
  const messages = [
    { role: "user", content: "q1", provider: null, metadata: {} },
    rag({ index: IX, docs: ["A", "B"] }, { id: "ok" }),
    rag({ index: IX, docs: ["A", "C"] }, { id: "revoked" }),
    rag(undefined, { id: "no-provenance" }),
    rag(["A"], { id: "legacy-list" }),
    rag({ index: IX_OLD, docs: ["A"] }, { id: "other-index" }),
    rag({ index: IX, docs: many.slice(0, 64) }, { id: "first-batch" }),
    rag({ index: IX, docs: many.slice(236, 300) }, { id: "last-batch" }),
    { role: "assistant", content: "direct", provider: "gemini", metadata: {}, id: "gemini" },
  ];
  const calls = [];
  const check = async (index, batch) => {
    calls.push([index, batch.length]);
    if (index !== IX) return new Set(batch); // a lying API about another index: confirms nothing below
    if (batch.includes(many[299])) return null; // the batch with the last documents fails
    return new Set(batch.filter((d) => d !== "C"));
  };
  const out = await withholdRevoked(messages, async (index, batch) => (index === IX ? check(index, batch) : null));
  const by = Object.fromEntries(out.filter((m) => m.id).map((m) => [m.id, Boolean(m.withheld)]));
  assert.deepEqual(by, { ok: false, revoked: true, "no-provenance": true, "legacy-list": true, "other-index": true, "first-batch": false, "last-batch": true, gemini: false });
  assert.ok(calls.every(([, n]) => n <= PROVENANCE_BATCH));
  assert.equal(calls.filter(([i]) => i === IX).length, Math.ceil((3 + 128) / PROVENANCE_BATCH)); // A, B, C + 2 × 64
  for (const failing of [async () => null, async () => { throw new Error("down"); }]) {
    const all = await withholdRevoked(messages, failing);
    assert.ok(all.filter((m) => m.provider === RAG_PROVIDER).every((m) => m.withheld), "fail safe");
    assert.ok(!all.find((m) => m.id === "gemini").withheld);
  }
  // beyond the batch budget, dependencies are unknown: withheld, not assumed
  const huge = Array.from({ length: MAX_PROVENANCE_BATCHES + 1 }, (_, i) => rag({ index: IX, docs: docs(PROVENANCE_BATCH, `Z${i}-`).slice(0, 64) }, { id: `h${i}` }));
  const extra = huge.flatMap((m, i) => [m, rag({ index: IX, docs: docs(64, `W${i}-`) }, { id: `w${i}` })]);
  let n = 0;
  const bounded = await withholdRevoked(extra, async (_i, batch) => { n++; return new Set(batch); });
  assert.equal(n, MAX_PROVENANCE_BATCHES);
  assert.ok(bounded.some((m) => m.withheld) && bounded.some((m) => !m.withheld));
});

test("F2: the provenance check sends the index reference and accepts only an answer about it", async () => {
  const env = { SARAG_API_URL: "http://127.0.0.1:1", SARAG_API_ASSERTION_KEY: "k".repeat(40), SARAG_RAG_PRINCIPAL: "chat@bff.internal" };
  const seen = [];
  const check = createProvenanceCheck(env, {
    fetchImpl: async (url, init) => { seen.push({ url, init }); return new Response(JSON.stringify({ index_ref: IX, admitted: ["A"] })); },
    iamHeaders: async () => ({}),
  });
  assert.deepEqual([...(await check(IX, ["A", "B"]))], ["A"]);
  assert.equal(seen[0].url, "http://127.0.0.1:1/api/v1/provenance");
  assert.equal(seen[0].init.redirect, "error");
  assert.deepEqual(JSON.parse(seen[0].init.body), { index: IX, documents: ["A", "B"] });
  assert.match(seen[0].init.headers.Authorization, /^Bearer /);
  assert.equal(await check(IX_OLD, ["A"]), null); // the API serves another index now (cutover)
  for (const res of [new Response("{}", { status: 503 }), new Response("not json"), new Response(JSON.stringify({ index_ref: IX, admitted: [1] })), new Response(JSON.stringify({ admitted: ["A"] })), new Response("x".repeat(70_000))]) {
    const c = createProvenanceCheck(env, { fetchImpl: async () => res, iamHeaders: async () => ({}) });
    assert.equal(await c(IX, ["A"]), null);
  }
  assert.equal(createProvenanceCheck({}), null);
});

test("F2-C: an empty RAG dependency set keeps its index; only a direct-provider [] has none", async () => {
  // response -> persistence: a RAG answer with no evidence still carries its index reference
  const empty = dependenciesOf({ provenance: { index_ref: IX, documents: [] } });
  assert.deepEqual(empty, { index: IX, docs: [] });
  assert.equal(dependenciesOf({ provenance: { documents: [] } }), null); // missing identity
  assert.equal(dependenciesOf({ provenance: { index_ref: "bad", documents: [] } }), null);
  // history read -> dispatch: the RAG turn travels with its index; a direct answer without one
  const ragEmpty = rag({ index: IX, docs: [] }, { content: "Chưa tìm thấy bằng chứng." });
  const direct = { role: "assistant", content: "direct", provider: "gemini", metadata: {} };
  assert.deepEqual(historyTurn(ragEmpty, RAG_PROVIDER), { role: "assistant", content: "Chưa tìm thấy bằng chứng.", sources: [], index: IX });
  assert.deepEqual(historyTurn(direct, RAG_PROVIDER), { role: "assistant", content: "direct", sources: [] });
  const sent = fitRagHistory(historyFor([{ role: "user", content: "q1" }, ragEmpty, { role: "user", content: "q2" }, direct], RAG_PROVIDER), "q3");
  assert.deepEqual(sent, [
    { role: "user", content: "q1" }, { role: "assistant", content: "Chưa tìm thấy bằng chứng.", sources: [], index: IX },
    { role: "user", content: "q2" }, { role: "assistant", content: "direct", sources: [] },
  ]);
  // an empty set with a malformed index is not a direct answer: left out with its question
  assert.deepEqual(fitRagHistory([{ role: "user", content: "q" }, { role: "assistant", content: "a", sources: [], index: "nope" }], "q2"), []);
  // a direct provider never receives the RAG answer, empty or not
  assert.deepEqual(historyFor([{ role: "user", content: "q1" }, ragEmpty], "gemini"), []);
});

test("F2-C: reopening checks the index of an empty dependency set like any other", async () => {
  const ragEmpty = (index, id) => rag({ index, docs: [] }, { id });
  const legacy = rag(undefined, { id: "legacy" });
  const direct = { role: "assistant", content: "direct", provider: "gemini", metadata: {}, id: "direct" };
  const thread = [ragEmpty(IX, "current"), ragEmpty(IX_OLD, "old-index"), legacy, direct];
  const calls = [];
  const api = async (index, docs) => { calls.push([index, docs.length]); return index === IX ? new Set() : null; };
  const out = await withholdRevoked(thread, api);
  const by = Object.fromEntries(out.map((m) => [m.id, Boolean(m.withheld)]));
  assert.deepEqual(by, { current: false, "old-index": true, legacy: true, direct: false });
  assert.deepEqual(calls.sort(), [[IX_OLD, 0], [IX, 0]]); // each index asked once, with no IDs
  for (const failing of [async () => null, async () => { throw new Error("down"); }]) {
    const unavailable = await withholdRevoked(thread, failing); // provenance unavailable
    assert.deepEqual(unavailable.map((m) => Boolean(m.withheld)), [true, true, true, false]);
  }
  // the real check rejects an answer about another index, also for an empty set (cutover)
  const env = { SARAG_API_URL: "http://127.0.0.1:1", SARAG_API_ASSERTION_KEY: "k".repeat(40), SARAG_RAG_PRINCIPAL: "chat@bff.internal" };
  const seen = [];
  const check = createProvenanceCheck(env, { fetchImpl: async (u, init) => { seen.push(JSON.parse(init.body)); return new Response(JSON.stringify({ index_ref: IX, admitted: [] })); }, iamHeaders: async () => ({}) });
  assert.deepEqual([...(await check(IX, []))], []);
  assert.equal(await check(IX_OLD, []), null);
  assert.deepEqual(seen[0], { index: IX, documents: [] });
});


test("F2: provenance is stored per account and read back only by its owner (local database engine)", async () => {
  const db = await startDb();
  try {
    const A = await S.upsertGoogleUser(db.pool, { sub: "google-pa", email: "pa@example.com", name: null, avatarUrl: null });
    const B = await S.upsertGoogleUser(db.pool, { sub: "google-pb", email: "pb@example.com", name: null, avatarUrl: null });
    const t = await S.createThread(db.pool, A, "q");
    await S.appendMessage(db.pool, A, t, { role: "user", content: "q" });
    const deps = dependenciesOf({ provenance: { index_ref: IX, documents: docs(7) } });
    await S.appendMessage(db.pool, A, t, { role: "assistant", content: "a", provider: RAG_PROVIDER, metadata: { action: "ANSWER", citations: [], deps } });
    assert.equal(await S.getThread(db.pool, B, t), null); // another account: not found
    const own = await S.getThread(db.pool, A, t);
    assert.deepEqual(historyFor(own.messages, RAG_PROVIDER).at(-1), { role: "assistant", content: "a", sources: docs(7), index: IX });
  } finally {
    await db.stop();
  }
});

test("F2: the chat route stores bound provenance, keeps it from the browser; the thread route withholds", () => {
  const route = fs.readFileSync(path.join(WEB, "app/api/chat/route.ts"), "utf8");
  assert.match(route, /const deps = result\.rag \? dependenciesOf\(result\.rag\) : null;/);
  assert.match(route, /\.\.\.\(deps \? \{ deps \} : \{\}\)/);
  // The browser copy goes through publicAnswer() (provenance dropped; behaviour tested in phase8.test.mjs).
  assert.match(route, /const publicRag = publicAnswer\(result\.rag, /);
  assert.match(fs.readFileSync(path.join(WEB, "lib/chat/rag-provider.mjs"), "utf8"), /const \{ provenance: _provenance, diagnostics, \.\.\.rest \} = rag;/);
  assert.match(route, /rag: publicRag/);
  assert.match(route, /historyFor\(thread\.messages as .*, provider\.name\)/);
  const thread = fs.readFileSync(path.join(WEB, "app/api/threads/[id]/route.ts"), "utf8");
  assert.match(thread, /withholdRevoked\(/);
  assert.match(thread, /content: WITHHELD_TEXT/);
  assert.match(thread, /withheld: true, sources: \[\]/);
  assert.ok(WITHHELD_TEXT.includes("ẩn"));
  const provider = fs.readFileSync(path.join(WEB, "lib/chat/rag-provider.mjs"), "utf8");
  assert.match(provider, /const history = fitRagHistory\(messages\.slice\(0, -1\), query\);/);
});
