// Phase 9C focused closure, web side of F2: the BFF keeps the server-side provenance of RAG answers
// (every document the model received), reuses a stored answer in a prompt only with it, and
// withholds a stored answer when a dependency is revoked, unknown or the check cannot answer.
// Spies only: no API, provider or network.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { RAG_PROVIDER, WITHHELD_TEXT, dependenciesOf, historyTurn, storedDependencies, withholdRevoked } from "../lib/chat/answer-provenance.mjs";
import { createProvenanceCheck } from "../lib/chat/rag-provider.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const rag = (deps, extra = {}) => ({ role: "assistant", content: "answer", provider: RAG_PROVIDER, metadata: deps === undefined ? {} : { deps }, ...extra });

test("F2: provenance comes from the API answer, never from its citations", () => {
  assert.deepEqual(dependenciesOf({ provenance: { documents: ["B", "A", "A"] }, citations: [{ anchor: { source_variant_id: "A" } }] }), ["A", "B"]);
  assert.equal(dependenciesOf({ citations: [{ anchor: { source_variant_id: "A" } }] }), null); // no provenance: none
  assert.equal(dependenciesOf({ provenance: { documents: ["ok", "bad id!"] } }), null); // malformed: none, not a subset
  assert.equal(dependenciesOf({ provenance: { documents: Array.from({ length: 201 }, (_, i) => `D${i}`) } }), null);
  assert.deepEqual(dependenciesOf({ provenance: { documents: [] } }), []);
  assert.deepEqual(storedDependencies({ deps: ["SYN-DOC-1"] }), ["SYN-DOC-1"]);
  assert.equal(storedDependencies({ citations: [{ doc: "SYN-DOC-1" }] }), null);
});

test("F2: a stored answer re-enters a prompt only with its stored provenance", () => {
  assert.deepEqual(historyTurn({ role: "user", content: "q" }), { role: "user", content: "q" });
  assert.deepEqual(historyTurn(rag(["A", "B"])), { role: "assistant", content: "answer", sources: ["A", "B"] });
  assert.equal(historyTurn(rag(undefined)), null); // stored before provenance existed
  assert.equal(historyTurn({ ...rag(undefined), metadata: { citations: [{ doc: "A" }] } }), null); // citations are not provenance
  assert.deepEqual(historyTurn({ role: "assistant", content: "x", provider: "gemini", metadata: {} }), { role: "assistant", content: "x", sources: [] });
});

test("F2: stored answers are withheld when a dependency is revoked, unknown or unverifiable", async () => {
  const messages = [
    { role: "user", content: "q1", provider: null, metadata: {} },
    rag(["A", "B"], { id: "ok" }),
    rag(["A", "C"], { id: "revoked" }),
    rag(undefined, { id: "no-provenance" }),
    { role: "assistant", content: "direct", provider: "gemini", metadata: {}, id: "gemini" },
  ];
  const seen = [];
  const out = await withholdRevoked(messages, async (docs) => { seen.push(docs); return new Set(["A", "B"]); });
  assert.deepEqual(seen, [["A", "B", "C"]]); // one check for the whole thread
  const by = Object.fromEntries(out.filter((m) => m.id).map((m) => [m.id, Boolean(m.withheld)]));
  assert.deepEqual(by, { ok: false, revoked: true, "no-provenance": true, gemini: false });
  for (const failing of [async () => null, async () => { throw new Error("down"); }]) {
    const all = await withholdRevoked(messages, failing);
    assert.ok(all.filter((m) => m.provider === RAG_PROVIDER).every((m) => m.withheld), "fail safe");
    assert.ok(!all.find((m) => m.id === "gemini").withheld);
  }
  assert.equal(await withholdRevoked([{ role: "user", content: "x", metadata: {} }], async () => { throw new Error("unused"); }).then((r) => r.length), 1);
});

test("F2: the provenance check asks the API with a BFF assertion, bounded, and fails safe", async () => {
  const env = { SARAG_API_URL: "http://127.0.0.1:1", SARAG_API_ASSERTION_KEY: "k".repeat(40), SARAG_RAG_PRINCIPAL: "chat@bff.internal" };
  const seen = [];
  const check = createProvenanceCheck(env, {
    fetchImpl: async (url, init) => { seen.push({ url, init }); return new Response(JSON.stringify({ index_id: "ix", admitted: ["A"] })); },
    iamHeaders: async () => ({}),
  });
  assert.deepEqual([...(await check(["A", "B"]))], ["A"]);
  assert.equal(seen[0].url, "http://127.0.0.1:1/api/v1/provenance");
  assert.equal(seen[0].init.redirect, "error");
  assert.deepEqual(JSON.parse(seen[0].init.body), { documents: ["A", "B"] });
  assert.match(seen[0].init.headers.Authorization, /^Bearer /);
  for (const res of [new Response("{}", { status: 503 }), new Response("not json"), new Response(JSON.stringify({ admitted: [1] })), new Response("x".repeat(70_000))]) {
    const c = createProvenanceCheck(env, { fetchImpl: async () => res, iamHeaders: async () => ({}) });
    assert.equal(await c(["A"]), null);
  }
  assert.equal(createProvenanceCheck({}), null);
});

test("F2: the chat route stores provenance, keeps it from the browser; the thread route withholds", () => {
  const route = fs.readFileSync(path.join(WEB, "app/api/chat/route.ts"), "utf8");
  assert.match(route, /const deps = result\.rag \? dependenciesOf\(result\.rag\) : null;/);
  assert.match(route, /\.\.\.\(deps \? \{ deps \} : \{\}\)/);
  assert.match(route, /const \{ provenance: _provenance, \.\.\.publicRag \}/);
  assert.match(route, /rag: publicRag/);
  assert.match(route, /historyTurn\(m\)/);
  assert.doesNotMatch(route, /m\.metadata\.citations\.map\(\(c\) => c\?\.doc\)/, "citations are not used as provenance");
  const thread = fs.readFileSync(path.join(WEB, "app/api/threads/[id]/route.ts"), "utf8");
  assert.match(thread, /withholdRevoked\(/);
  assert.match(thread, /content: WITHHELD_TEXT/);
  assert.match(thread, /withheld: true, sources: \[\]/);
  assert.ok(WITHHELD_TEXT.includes("ẩn"));
});
