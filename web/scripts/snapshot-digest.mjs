// The digest of the whole metadata snapshot. An owner decision (F-01) pins this value, so any
// change to a component or to the recorded delta needs a new decision. The same format is
// implemented in scripts/check_repo_hygiene.py; both are tested against one fixed vector.
// Script and test use only: app code never imports this file.
import { createHash } from "node:crypto";

export const DIGEST_FORMAT = "hust-r3-snapshot-digest/1";
export const SCHEMA_VERSION = "hust-r3-metadata/1";
export const CONTENT_PATH = "web/content/hust_r3";
export const SNAPSHOT_COMPONENTS = ["data.json", "overlay.json", "schema.json", "url-policy.json"];
export const MANIFEST_KEYS = ["snapshotVersion", "schemaVersion", "digestFormat", "status", "sourceSha256", "files", "controlledDelta", "snapshotSha256"];
export const MANIFEST_STATUS = "CANDIDATE";

const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");

/** Sorted keys, no spaces, no escaping of non-ASCII: the same bytes as the Python side. */
function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    const keys = Object.keys(value).sort();
    return `{${keys.map((k) => `${JSON.stringify(k)}:${canonical(value[k])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

/**
 * @param {{ files: Record<string, string>, snapshotVersion: string, schemaVersion: string, sourceSha256: string, controlledDelta: unknown }} input
 *   `files` maps each component name to the SHA-256 of its actual bytes.
 * @param {string} [contentPath] the repository path of the snapshot (the synthetic dev profile has its own)
 */
export function snapshotDigest({ files, snapshotVersion, schemaVersion, sourceSha256, controlledDelta }, contentPath = CONTENT_PATH) {
  const components = {};
  for (const name of SNAPSHOT_COMPONENTS) {
    if (!files[name]) throw new Error(`missing component ${name}`);
    components[`${contentPath}/${name}`] = files[name];
  }
  return sha256(canonical({ digestFormat: DIGEST_FORMAT, components, snapshotVersion, schemaVersion, sourceSha256, controlledDelta }));
}

/** Recomputes everything from `read(name)`, which returns the bytes of a file or null. Returns problems. */
export function checkManifest(manifest, read, contentPath = CONTENT_PATH) {
  const problems = [];
  const keys = Object.keys(manifest).sort().join();
  if (keys !== [...MANIFEST_KEYS].sort().join()) return ["SNAPSHOT_MANIFEST.json: fields differ from the expected set"];
  if (manifest.digestFormat !== DIGEST_FORMAT) problems.push("SNAPSHOT_MANIFEST.json: unknown digest format");
  if (manifest.schemaVersion !== SCHEMA_VERSION) problems.push("SNAPSHOT_MANIFEST.json: unknown schema version");
  if (manifest.status !== MANIFEST_STATUS) problems.push("SNAPSHOT_MANIFEST.json: status must stay CANDIDATE; approval is never recorded here");
  if (Object.keys(manifest.files).sort().join() !== [...SNAPSHOT_COMPONENTS].sort().join()) {
    return [...problems, "SNAPSHOT_MANIFEST.json: file list differs from the snapshot components"];
  }
  const actual = {};
  for (const name of SNAPSHOT_COMPONENTS) {
    const bytes = read(name);
    if (bytes === null) { problems.push(`${name}: missing`); continue; }
    actual[name] = sha256(bytes);
    if (actual[name] !== manifest.files[name]) problems.push(`${name}: SHA-256 differs from SNAPSHOT_MANIFEST.json`);
  }
  if (problems.length) return problems;
  const schema = JSON.parse(read("schema.json").toString("utf8"));
  if (schema.schemaVersion !== SCHEMA_VERSION) problems.push("schema.json: unknown schema version");
  if ([...(schema.snapshotComponents ?? [])].sort().join() !== [...SNAPSHOT_COMPONENTS].sort().join()) {
    problems.push("schema.json: snapshotComponents differ from the snapshot components");
  }
  const digest = snapshotDigest({ ...manifest, files: actual }, contentPath);
  if (digest !== manifest.snapshotSha256) problems.push("SNAPSHOT_MANIFEST.json: snapshotSha256 differs from the digest of the actual bytes");
  return problems;
}
