// The snapshot digest on made-up input, and the real candidate's manifest.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { checkManifest, snapshotDigest, DIGEST_FORMAT, MANIFEST_STATUS, SCHEMA_VERSION, SNAPSHOT_COMPONENTS } from "../scripts/snapshot-digest.mjs";
import { HUST_SKIP } from "./hust-snapshot.mjs";

const sha = (text) => createHash("sha256").update(text).digest("hex");
const CONTENT = path.resolve(import.meta.dirname, "../content/hust_r3");

const VECTOR = {
  files: { "data.json": "a".repeat(64), "overlay.json": "b".repeat(64), "schema.json": "c".repeat(64), "url-policy.json": "d".repeat(64) },
  snapshotVersion: "SYNTHETIC-1",
  schemaVersion: SCHEMA_VERSION,
  sourceSha256: "e".repeat(64),
  controlledDelta: { urlsWithheld: [{ pointer: "/docs/0/url", id: "DOC-1" }], fieldsDropped: [] },
};
// The same value is pinned in tests/test_repo_hygiene_r3.py, so the two implementations must agree.
const VECTOR_DIGEST = "e74355dc3480e5425401b8b19f405413e87d2d688b74892b435125bdc6f05e9e";

function fixture() {
  const blobs = {
    "data.json": Buffer.from('{"a":1}'),
    "overlay.json": Buffer.from('{"deadline":"made up"}'),
    "schema.json": Buffer.from(JSON.stringify({ schemaVersion: SCHEMA_VERSION, snapshotComponents: SNAPSHOT_COMPONENTS })),
    "url-policy.json": Buffer.from("{}"),
  };
  return { blobs, manifest: seal(blobs) };
}
function seal(blobs, version = "SYNTHETIC-1") {
  const core = {
    snapshotVersion: version,
    schemaVersion: SCHEMA_VERSION,
    digestFormat: DIGEST_FORMAT,
    status: MANIFEST_STATUS,
    sourceSha256: "e".repeat(64),
    files: Object.fromEntries(Object.entries(blobs).map(([k, v]) => [k, sha(v)])),
    controlledDelta: { urlsWithheld: [], fieldsDropped: [] },
  };
  return { ...core, snapshotSha256: snapshotDigest(core) };
}
const check = ({ blobs, manifest }) => checkManifest(manifest, (name) => blobs[name] ?? null);

test("the digest format is pinned, and is deterministic", () => {
  assert.equal(snapshotDigest(VECTOR), VECTOR_DIGEST);
  assert.equal(snapshotDigest(structuredClone(VECTOR)), snapshotDigest(VECTOR));
  const reordered = { ...VECTOR, files: Object.fromEntries(Object.entries(VECTOR.files).reverse()) };
  assert.equal(snapshotDigest(reordered), VECTOR_DIGEST);
});

test("every input changes the digest", () => {
  for (const name of SNAPSHOT_COMPONENTS) {
    assert.notEqual(snapshotDigest({ ...VECTOR, files: { ...VECTOR.files, [name]: "f".repeat(64) } }), VECTOR_DIGEST, name);
  }
  assert.notEqual(snapshotDigest({ ...VECTOR, snapshotVersion: "SYNTHETIC-2" }), VECTOR_DIGEST);
  assert.notEqual(snapshotDigest({ ...VECTOR, schemaVersion: "other/1" }), VECTOR_DIGEST);
  assert.notEqual(snapshotDigest({ ...VECTOR, sourceSha256: "f".repeat(64) }), VECTOR_DIGEST);
  assert.notEqual(snapshotDigest({ ...VECTOR, controlledDelta: { urlsWithheld: [], fieldsDropped: [] } }), VECTOR_DIGEST);
});

test("a component cannot be left out", () => {
  const { "overlay.json": _dropped, ...files } = VECTOR.files;
  assert.throws(() => snapshotDigest({ ...VECTOR, files }), /missing component overlay\.json/);
});

test("a sealed fixture passes; changed bytes under old hashes fail", () => {
  const f = fixture();
  assert.deepEqual(check(f), []);
  f.blobs["overlay.json"] = Buffer.from('{"deadline":"changed"}');
  assert.ok(check(f).includes("overlay.json: SHA-256 differs from SNAPSHOT_MANIFEST.json"));
});

test("a hand-edited digest or file list fails", () => {
  const forged = fixture();
  forged.manifest.snapshotSha256 = "0".repeat(64);
  assert.ok(check(forged).some((p) => p.includes("snapshotSha256 differs")));
  const lessFiles = fixture();
  delete lessFiles.manifest.files["url-policy.json"];
  assert.ok(check(lessFiles).some((p) => p.includes("file list differs")));
  const moreFiles = fixture();
  moreFiles.manifest.files["extra.json"] = "0".repeat(64);
  assert.ok(check(moreFiles).some((p) => p.includes("file list differs")));
});

test("the manifest cannot declare its own approval", () => {
  const status = fixture();
  status.manifest.status = "OWNER_APPROVED";
  assert.ok(check(status).some((p) => p.includes("status must stay CANDIDATE")));
  const extra = fixture();
  extra.manifest.approved = true;
  assert.deepEqual(check(extra), ["SNAPSHOT_MANIFEST.json: fields differ from the expected set"]);
});

test("the candidate manifest matches the actual bytes", { skip: HUST_SKIP }, () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(CONTENT, "SNAPSHOT_MANIFEST.json"), "utf8"));
  assert.deepEqual(checkManifest(manifest, (name) => fs.readFileSync(path.join(CONTENT, name))), []);
  assert.match(manifest.snapshotSha256, /^[0-9a-f]{64}$/);
});
