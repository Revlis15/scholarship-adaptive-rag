// Phase 7: the synthetic dev content profile, its build-time selection and the chat test double.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { projectSnapshot, validateSnapshot } from "../lib/r3/metadata.mjs";
import { publicProjection, validatePublication } from "../lib/r3/publication.mjs";
import { getChatProvider } from "../lib/chat/provider.mjs";
import { createSyntheticDouble } from "../lib/chat/synthetic-double.mjs";
import { contentProfile } from "../scripts/content-profile.mjs";
import { checkManifest } from "../scripts/snapshot-digest.mjs";
import { HUST_SKIP } from "./hust-snapshot.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const SYN = path.join(WEB, "content/dev_synthetic");
const read = (p) => JSON.parse(fs.readFileSync(p, "utf8"));
const sha256 = (b) => createHash("sha256").update(b).digest("hex");
const data = read(path.join(SYN, "data.json"));
const overlay = read(path.join(SYN, "overlay.json"));
const schema = read(path.join(SYN, "schema.json"));
const policy = read(path.join(SYN, "url-policy.json"));
const manifest = read(path.join(SYN, "SNAPSHOT_MANIFEST.json"));
const publication = read(path.join(WEB, "publication/dev_synthetic/PUBLICATION_MANIFEST.json"));

test("synthetic snapshot: generated outputs are up to date and deterministic", () => {
  const r = spawnSync(process.execPath, ["scripts/make-dev-synthetic.mjs", "--check"], { cwd: WEB, encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
});

test("synthetic snapshot: fictional records only, valid against the shared schema and URL policy", () => {
  assert.deepEqual(validateSnapshot({ data, overlay, schema, policy, sha256 }), []);
  for (const kind of ["programmes", "cycles", "docs"]) for (const r of data[kind]) assert.match(r.id, /^SYN-/, r.id);
  for (const r of [...data.programmes, ...data.docs]) assert.match(r.name ?? r.title, /^\[SYNTHETIC\]/);
  for (const d of data.docs) if (d.url) assert.match(d.url, /^https:\/\/example\.org\//);
  assert.deepEqual([data.counts.programmes, data.counts.cycles, data.counts.docs], [4, 5, 7]);
  assert.deepEqual([data.counts.admitted, data.counts.pending, data.counts.rejected], [5, 1, 1]);
  const text = JSON.stringify({ data, overlay });
  assert.doesNotMatch(text, /HUST-\d|DOC-\d|@(?!example\.invalid)[a-z0-9-]+\.[a-z]/i);
});

test("synthetic snapshot: digest covers the dev_synthetic path; publication is pending and bound to it", () => {
  assert.deepEqual(checkManifest(manifest, (n) => fs.readFileSync(path.join(SYN, n)), "web/content/dev_synthetic"), []);
  assert.notDeepEqual(checkManifest(manifest, (n) => fs.readFileSync(path.join(SYN, n))), []); // HUST path differs
  assert.deepEqual(validatePublication(publication, manifest, data), []);
  assert.equal(publication.snapshotSha256, manifest.snapshotSha256);
  assert.ok(["PENDING_OWNER_PUBLICATION_APPROVAL", "OWNER_APPROVED"].includes(publication.status));
  if (publication.status !== "OWNER_APPROVED") assert.equal(publication.approvedBy, null);
});

test("synthetic publication: PENDING and REJECTED sources, unverified links and their pointers stay out", () => {
  const pub = publicProjection(projectSnapshot({ data, overlay, schema, audience: "learner" }), publication);
  assert.deepEqual(pub.docs.map((d) => d.id).sort(), ["SYN-DOC-AURORA-CALL", "SYN-DOC-BOREAL-PARTNER", "SYN-DOC-LANTERN-CALL", "SYN-DOC-MERIDIAN-GUIDE", "SYN-DOC-REGULATION"]);
  assert.equal(pub.docs.find((d) => d.id === "SYN-DOC-AURORA-CALL").url, "https://example.org/scholarlens-synthetic/aurora-exchange-lab");
  assert.equal(pub.docs.find((d) => d.id === "SYN-DOC-BOREAL-PARTNER").url, null); // NOT_VERIFIED
  assert.equal(pub.coverage["SYN-CY-MERIDIAN-2027"].other.st, "UNKNOWN"); // pointer to the PENDING draft
  assert.deepEqual(pub.issues, []);
  const text = JSON.stringify(pub);
  for (const s of ["SYN-DOC-MERIDIAN-DRAFT", "SYN-DOC-LANTERN-OLD", "SYN-ISS-001"]) assert.ok(!text.includes(s), s);
});

test("content profile: HUST by default; synthetic refused in a deploy or production build and when unknown", () => {
  assert.equal(contentProfile({}).name, "hust");
  assert.equal(contentProfile({ SARAG_CONTENT_PROFILE: "dev-synthetic" }).content, "content/dev_synthetic");
  for (const env of [{ CONTEXT: "production" }, { NETLIFY: "true" }, { SITE_ID: "x" }, { SARAG_DEPLOY_CONTEXT: "production" }]) {
    assert.throws(() => contentProfile({ SARAG_CONTENT_PROFILE: "dev-synthetic", ...env }), /refused/);
  }
  assert.throws(() => contentProfile({ SARAG_CONTENT_PROFILE: "other" }), /unknown/);
});

function copyTree() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "sl-profile-"));
  for (const rel of ["scripts", "lib", "content", "publication"]) fs.cpSync(path.join(WEB, rel), path.join(dir, rel), { recursive: true });
  return dir;
}
const select = (dir, name, env = {}) =>
  spawnSync(process.execPath, [path.join(dir, "scripts/select-content-profile.mjs"), name], { encoding: "utf8", env: { ...process.env, ...env, CONTEXT: undefined, NETLIFY: undefined } });

test("select-content-profile: each image keeps only its own content and test code", { skip: HUST_SKIP }, () => {
  const hust = copyTree();
  const synth = copyTree();
  try {
    assert.equal(select(hust, "hust").status, 0);
    for (const rel of ["content/dev_synthetic", "publication/dev_synthetic", "lib/chat/synthetic-double.mjs", "scripts/phase7-functional.mjs", "scripts/make-dev-synthetic.mjs"]) {
      assert.ok(!fs.existsSync(path.join(hust, rel)), rel);
    }
    assert.match(fs.readFileSync(path.join(hust, "lib/r3/content.ts"), "utf8"), /content\/hust_r3\/data\.json/);
    assert.equal(select(synth, "dev-synthetic").status, 0);
    assert.ok(!fs.existsSync(path.join(synth, "content/hust_r3")) && !fs.existsSync(path.join(synth, "publication/PUBLICATION_MANIFEST.json")));
    const content = fs.readFileSync(path.join(synth, "lib/r3/content.ts"), "utf8");
    assert.match(content, /content\/dev_synthetic\/data\.json/);
    assert.doesNotMatch(content, /hust_r3/);
    assert.match(fs.readFileSync(path.join(synth, "lib/chat/profile-provider.mjs"), "utf8"), /synthetic-double\.mjs/);
    const refused = select(copyTree(), "dev-synthetic", { SARAG_DEPLOY_CONTEXT: "production" });
    assert.notEqual(refused.status, 0);
  } finally {
    fs.rmSync(hust, { recursive: true, force: true });
    fs.rmSync(synth, { recursive: true, force: true });
  }
});

test("chat test double: absent from the default build; deterministic answers and scripted failures", { skip: HUST_SKIP }, async () => {
  assert.equal(getChatProvider({ CHAT_PROVIDER: "synthetic-double" }), null); // committed profile-provider.mjs
  const p = createSyntheticDouble({});
  const ok = await p.generate({ system: "Phạm vi: [SYNTHETIC] Aurora Exchange Lab", messages: [{ role: "user", content: "Hạn nộp?" }] });
  assert.match(ok.text, /^\[SYNTHETIC\].*TEST DOUBLE/);
  assert.match(ok.text, /Aurora Exchange Lab/);
  assert.ok(ok.tokens > 0 && ok.metrics.estimatedUsd === 0);
  const t0 = Date.now();
  await p.generate({ system: "", messages: [{ role: "user", content: "[[hold:120]] chờ" }] });
  assert.ok(Date.now() - t0 >= 100);
  await assert.rejects(p.generate({ system: "", messages: [{ role: "user", content: "[[timeout]]" }] }), { code: "PROVIDER_TIMEOUT" });
  await assert.rejects(p.generate({ system: "", messages: [{ role: "user", content: "[[error]]" }] }), { code: "PROVIDER_ERROR" });
  const ac = new AbortController();
  const held = p.generate({ system: "", messages: [{ role: "user", content: "[[hold:5000]]" }], signal: ac.signal });
  ac.abort();
  await assert.rejects(held, { code: "PROVIDER_TIMEOUT" });
});
