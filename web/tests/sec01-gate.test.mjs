// SEC-01 with independent fixtures (Final UAT A2). The committed manifest has been OWNER_APPROVED
// since the B1 decision (18/12/2026), so the e2e server can no longer show the PENDING case: the
// manifest is bundled at build time. The gate is one pure decision (publicationDecision, applied to
// the bundled manifest by lib/r3/snapshot.ts); here it runs on in-memory copies of the committed
// files, PENDING and OWNER_APPROVED, enforced and not. Nothing on disk changes.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { APPROVED, publicationDecision, publicationEnforced, publicProjection } from "../lib/r3/publication.mjs";

const read = (p) => JSON.parse(readFileSync(new URL(p, import.meta.url), "utf8"));
const committed = read("../publication/PUBLICATION_MANIFEST.json");
const snapshotManifest = read("../content/hust_r3/SNAPSHOT_MANIFEST.json");
const data = read("../content/hust_r3/data.json");

const approved = () => ({ ...structuredClone(committed), status: APPROVED, approvedBy: "fixture owner", approvedOn: "2026-12-18", decisionSource: "fixture" });
const pending = () => ({ ...structuredClone(committed), status: "PENDING_OWNER_PUBLICATION_APPROVAL", approvedBy: null, approvedOn: null, decisionSource: null });
const ENFORCED = [{ SARAG_REQUIRE_PUBLICATION_APPROVAL: "1" }, { K_SERVICE: "scholarlens-web" }, { SITE_ID: "x" }, { NETLIFY: "true" }, { CONTEXT: "production" }];
const LOCAL = {};

test("SEC-01: the committed manifest is a valid OWNER_APPROVED publication (B1)", () => {
  assert.equal(committed.status, APPROVED);
  assert.deepEqual(publicationDecision(committed, snapshotManifest, data, { K_SERVICE: "scholarlens-web" }), { ok: true });
});

test("SEC-01: a PENDING manifest is never served by a server that enforces approval", () => {
  for (const env of ENFORCED) {
    assert.equal(publicationEnforced(env), true, JSON.stringify(env));
    assert.deepEqual(publicationDecision(pending(), snapshotManifest, data, env), { ok: false, reason: "NOT_APPROVED" }, JSON.stringify(env));
  }
  // a local development server (no deployment marker) may preview a pending manifest
  assert.deepEqual(publicationDecision(pending(), snapshotManifest, data, LOCAL), { ok: true });
});

test("SEC-01: an OWNER_APPROVED manifest is served when enforced, only if it is complete and matches the snapshot", () => {
  for (const env of ENFORCED) assert.deepEqual(publicationDecision(approved(), snapshotManifest, data, env), { ok: true });
  const bad = [
    { ...approved(), approvedBy: null },                         // approval without its owner
    { ...approved(), approvedOn: "18/12/2026" },                  // approval date not ISO
    { ...approved(), decisionSource: "" },                        // approval without its source
    { ...approved(), snapshotSha256: "0".repeat(64) },            // another snapshot
    { ...approved(), status: "APPROVED" },                        // unknown status
    { ...pending(), approvedBy: "someone" },                      // pending with approval fields
    { ...approved(), programmes: [...committed.programmes, "HUST-999"] }, // unknown record
    { ...approved(), fields: { ...committed.fields, docs: [...committed.fields.docs, "internalNote"] } }, // unpublishable field
  ];
  for (const pub of bad) {
    for (const env of [...ENFORCED, LOCAL]) assert.deepEqual(publicationDecision(pub, snapshotManifest, data, env), { ok: false, reason: "INVALID" });
  }
});

test("SEC-01: the served projection holds only what the approved manifest lists", () => {
  const snap = { programmes: data.programmes, cycles: data.cycles, docs: data.docs, coverage: {}, subcalls: {}, doc026: {}, issues: [], supersedes: [], counts: {}, typeLabel: {}, ui: {}, admin: null };
  const fewer = { ...approved(), docs: committed.docs.slice(0, 3) };
  const out = publicProjection(snap, fewer);
  assert.ok(out.docs.every((d) => fewer.docs.includes(d.id)));
  assert.ok(out.docs.length <= 3);
});

test("SEC-01: snapshot.ts applies this decision to the bundled manifest (no other path)", () => {
  const src = readFileSync(new URL("../lib/r3/snapshot.ts", import.meta.url), "utf8");
  assert.match(src, /const decision = publicationDecision\(publication, snapshotManifest, data\);\s*if \(!decision\.ok\) throw new PublicationUnavailable/);
  assert.ok(!/status !== APPROVED/.test(src), "the gate is not duplicated in snapshot.ts");
});
