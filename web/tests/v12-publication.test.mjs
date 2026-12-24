// V12-SEC-01 negative tests: the public projection holds only what the publication manifest lists,
// never PENDING or REJECTED records, internal QA codes, file hashes, link-audit metadata, withheld or
// unverified links, or admin data; and the manifest is bound to this exact snapshot.
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { projectSnapshot } from "../lib/r3/metadata.mjs";
import { publicProjection, publicationEnforced, validatePublication } from "../lib/r3/publication.mjs";
import { programmeContext } from "../lib/chat/policy.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const read = (p) => JSON.parse(fs.readFileSync(path.join(WEB, p), "utf8"));
const data = read("content/hust_r3/data.json");
const overlay = read("content/hust_r3/overlay.json");
const schema = read("content/hust_r3/schema.json");
const policy = read("content/hust_r3/url-policy.json");
const snap = read("content/hust_r3/SNAPSHOT_MANIFEST.json");
const manifest = read("publication/PUBLICATION_MANIFEST.json");
const learner = projectSnapshot({ data, overlay, schema, audience: "learner" });
const pub = publicProjection(learner, manifest);
const text = JSON.stringify(pub);
const unpublished = data.docs.filter((d) => d.adm !== "ADMITTED");

// D1 (18/12/2026): the file is the B1 candidate the owner approved (DUYỆT B1: 20 programmes, 22 cycles,
// 53 sources). 24/12/2026: the owner approved the corpus refresh, HUST-R3-META-2.2.1 (30 programmes,
// 33 cycles, 68 sources); the pins below follow that decision.
test("the manifest is the owner-approved publication of 24/12/2026, bound to this snapshot", () => {
  assert.equal(manifest.status, "OWNER_APPROVED");
  assert.match(manifest.approvedBy, /project owner .*HUST-R3-META-2\.2\.1/);
  assert.equal(manifest.approvedOn, "2026-12-24");
  assert.match(manifest.decisionSource, /Duyệt công bố snapshot HUST-R3-META-2\.2\.1/);
  assert.deepEqual([manifest.programmes.length, manifest.cycles.length, manifest.docs.length], [30, 33, 68]);
  assert.equal(manifest.snapshotVersion, snap.snapshotVersion);
  assert.equal(manifest.snapshotSha256, snap.snapshotSha256);
  assert.deepEqual(validatePublication(manifest, snap, data), []);
});

test("no PENDING or REJECTED record reaches the public projection, in any section", () => {
  assert.equal(unpublished.length, 11);
  const ids = new Set(unpublished.map((d) => d.id));
  assert.ok(pub.docs.every((d) => !ids.has(d.id)));
  for (const row of Object.values(pub.coverage)) for (const cell of Object.values(row)) for (const r of cell.refs) assert.ok(!ids.has(r.src), r.src);
  for (const r of Object.values(pub.doc026)) assert.ok(!ids.has(r.src));
  for (const s of pub.supersedes) assert.ok(!ids.has(s.a) && !ids.has(s.b));
  for (const items of Object.values(pub.ui.checklistOverrides)) for (const it of items) assert.ok(!ids.has(it.src));
  assert.ok(!ids.has(pub.ui.defaultSource));
  // Titles that belong only to unpublished records are nowhere in the payload.
  const publishedTitles = new Set(pub.docs.map((d) => d.title));
  for (const d of unpublished) if (!publishedTitles.has(d.title)) assert.ok(!text.includes(JSON.stringify(d.title).slice(1, -1)), d.id);
  assert.deepEqual([pub.counts.pending, pub.counts.rejected, pub.counts.docs], [0, 0, 68]);
});

test("no internal QA code, file hash or link-audit metadata is public", () => {
  for (const d of pub.docs) assert.deepEqual([d.ver, d.sha, d.linkAudit], [null, null, null], d.id);
  for (const code of new Set(data.docs.map((d) => d.ver))) assert.ok(!text.includes(code), code);
  for (const d of data.docs) if (d.sha) assert.ok(!text.includes(d.sha), d.id);
  for (const s of ["VERIFIED\"", "NOT_VERIFIED", "reasonCode", "ARCHIVE_MATCH", "CONFLICT_CANDIDATE", "ISS-0"]) assert.ok(!text.includes(s), s);
  assert.deepEqual(pub.issues, []);
  assert.equal(pub.admin, null);
});

test("withheld and unverified links stay out; the 58 public links pass admission + VERIFIED + policy", () => {
  for (const id of policy.mustWithhold) assert.ok(!pub.docs.some((d) => d.id === id && d.url));
  const raw = new Map(data.docs.map((d) => [d.id, d]));
  for (const d of data.docs) {
    if (!d.url) continue;
    const p = pub.docs.find((x) => x.id === d.id);
    if (d.adm !== "ADMITTED" || d.linkAudit?.status !== "VERIFIED") assert.ok(!text.includes(d.url), d.id);
    else if (!manifest.docs.includes(d.id)) assert.equal(p, undefined, d.id); // not in the B1 publication
    else assert.equal(p?.url, d.url, d.id);
  }
  assert.equal(pub.docs.filter((d) => d.url).length, 58);
  for (const d of pub.docs.filter((x) => x.url)) assert.equal(policy.entries[d.id].decision, "ALLOW", d.id);
  assert.ok([...raw.values()].length === 86);
});

test("an unlisted record or field is absent even if it is ADMITTED: the manifest, not admission, decides", () => {
  const fewer = { ...manifest, docs: manifest.docs.filter((id) => id !== "DOC-005"), fields: { ...manifest.fields, docs: manifest.fields.docs.filter((f) => f !== "issuer") } };
  const p = publicProjection(learner, fewer);
  assert.ok(!p.docs.some((d) => d.id === "DOC-005"));
  assert.ok(p.docs.every((d) => d.issuer === null));
  const noProg = { ...manifest, programmes: manifest.programmes.filter((id) => id !== "HUST-007"), cycles: manifest.cycles.filter((id) => id !== "HUST-007") };
  const q = publicProjection(learner, noProg);
  assert.ok(!q.programmes.some((x) => x.id === "HUST-007") && !q.cycles.some((c) => c.pid === "HUST-007") && !q.coverage["HUST-007"]);
  assert.ok(!q.docs.some((d) => d.pid === "HUST-007"));
  assert.equal(programmeContext(q, "HUST-007", "HUST-007"), null); // no Gemini context for it either
});

test("even a manifest that lists PENDING or REJECTED records publishes none of them", () => {
  const forced = { ...manifest, docs: [...manifest.docs, ...unpublished.map((d) => d.id)] };
  assert.ok(validatePublication(forced, snap, data).some((p) => /not ADMITTED/.test(p)));
  const p = publicProjection(learner, forced);
  assert.equal(p.docs.length, 68);
});

test("a manifest for another snapshot, an unknown field or a self-declared approval is refused", () => {
  const bad = (over) => validatePublication({ ...manifest, ...over }, snap, data);
  assert.match(bad({ snapshotSha256: "0".repeat(64) }).join(), /snapshotSha256 does not match/);
  assert.match(bad({ snapshotVersion: "HUST-R3-META-9" }).join(), /snapshotVersion does not match/);
  assert.match(bad({ status: "APPROVED" }).join(), /unknown status/);
  assert.match(bad({ status: "OWNER_APPROVED", approvedBy: null, approvedOn: null, decisionSource: null }).join(), /needs approvedBy/);
  assert.match(bad({ status: "OWNER_APPROVED", approvedBy: "PENDING", approvedOn: "2026-11-15", decisionSource: "x" }).join(), /needs approvedBy/);
  assert.match(bad({ status: "PENDING_OWNER_PUBLICATION_APPROVAL", approvedBy: "someone" }).join(), /approval fields set/);
  assert.match(bad({ fields: { ...manifest.fields, docs: [...manifest.fields.docs, "excerpt"] } }).join(), /docs\.excerpt is not publishable/);
  assert.match(bad({ fields: { ...manifest.fields, docs: ["pid", "title"] } }).join(), /must include id/);
  assert.match(bad({ cycles: ["NOPE-1"] }).join(), /cycle NOPE-1 is not in the snapshot/);
  assert.match(bad({ programmes: manifest.programmes.filter((id) => id !== "HUST-007") }).join(), /cycle HUST-007 belongs to an unpublished programme/);
});

test("a deployed server enforces approval: Netlify, Cloud Run, or an explicit opt-in", () => {
  for (const env of [{ SITE_ID: "x" }, { NETLIFY: "true" }, { CONTEXT: "production" }, { K_SERVICE: "svc" }, { SARAG_REQUIRE_PUBLICATION_APPROVAL: "1" }]) assert.equal(publicationEnforced(env), true, JSON.stringify(env));
  assert.equal(publicationEnforced({}), false);
});

test("the shape the UI reads is intact: every programme has its cycles, every pointer opens a published source", () => {
  const docs = new Set(pub.docs.map((d) => d.id));
  for (const p of pub.programmes) for (const c of p.cycles) assert.ok(pub.cycles.some((x) => x.id === c), c);
  for (const row of Object.values(pub.coverage)) for (const cell of Object.values(row)) for (const r of cell.refs) assert.ok(docs.has(r.src));
  assert.ok(docs.has(pub.ui.defaultSource));
  assert.deepEqual(pub.counts.tabs, { exchange: 10, degree: 15, research: 5 });
});
