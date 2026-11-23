// A synthetic metadata snapshot and a synthetic decision, for deploy gate tests only. Nothing here
// is HUST data or an owner decision. The decision is only ever written under a given temp root.
// CLI: node deploy-gate.fixture.mjs <root>   writes both under <root>.
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { DIGEST_FORMAT, MANIFEST_STATUS, SCHEMA_VERSION, SNAPSHOT_COMPONENTS, snapshotDigest } from "../scripts/snapshot-digest.mjs";

export const CONTENT = "web/content/hust_r3";
export const DECISION = "docs/decisions/R3_METADATA_EXCEPTION.md";
export const PUBLICATION = "web/publication/PUBLICATION_MANIFEST.json";
const sha = (bytes) => createHash("sha256").update(bytes).digest("hex");

const SCHEMA = {
  schemaVersion: SCHEMA_VERSION,
  snapshotComponents: SNAPSHOT_COMPONENTS,
  definitions: {},
  droppedFromSource: [],
  data: {
    type: "object",
    fields: {
      docs: {
        type: "array",
        items: { type: "object", fields: { id: { type: "string" }, url: { type: "url", nullable: true } } },
      },
    },
  },
  overlay: { type: "object", fields: { deadline: { type: "string" } } },
};

export function writeSnapshot(root, overlayText = "synthetic deadline A") {
  const dir = path.join(root, CONTENT);
  fs.mkdirSync(dir, { recursive: true });
  const put = (name, value) => fs.writeFileSync(path.join(dir, name), JSON.stringify(value));
  put("data.json", { docs: [{ id: "SYN-1", url: null }] });
  put("overlay.json", { deadline: overlayText });
  put("schema.json", SCHEMA);
  put("url-policy.json", { mustWithhold: [], entries: {} });
  return seal(root);
}

export function seal(root) {
  const dir = path.join(root, CONTENT);
  const core = {
    snapshotVersion: "SYNTHETIC-1",
    schemaVersion: SCHEMA_VERSION,
    digestFormat: DIGEST_FORMAT,
    status: MANIFEST_STATUS,
    sourceSha256: "e".repeat(64),
    files: Object.fromEntries(SNAPSHOT_COMPONENTS.map((name) => [name, sha(fs.readFileSync(path.join(dir, name)))])),
    controlledDelta: { urlsWithheld: [], fieldsDropped: [] },
  };
  const manifest = { ...core, snapshotSha256: snapshotDigest(core) };
  fs.writeFileSync(path.join(dir, "SNAPSHOT_MANIFEST.json"), JSON.stringify(manifest));
  return manifest;
}

export function decisionText(manifest, override = {}) {
  const fields = {
    "Decision-Format": "hust-r3-metadata-decision/1",
    "Decision-ID": "F-01",
    Status: "OWNER_APPROVED",
    Scope: "hust-r3-ui-metadata-only/1",
    "Snapshot-Version": manifest.snapshotVersion,
    "Schema-Version": manifest.schemaVersion,
    "Digest-Format": manifest.digestFormat,
    "Snapshot-SHA256": manifest.snapshotSha256,
    "Approved-By": "synthetic fixture",
    "Approved-On": "2000-01-01",
    "Decision-Source": "synthetic fixture",
    "Approval-Form": "synthetic fixture",
    ...override,
  };
  const lines = Object.entries(fields).map(([k, v]) => `${k}: ${v}`);
  for (const [name, digest] of Object.entries(manifest.files)) lines.push(`Component-SHA256: ${CONTENT}/${name} ${digest}`);
  return ["# Synthetic fixture", "<!-- R3-DECISION-BEGIN -->", ...lines, "<!-- R3-DECISION-END -->", ""].join("\n");
}

/** A synthetic publication manifest (V12-SEC-01) bound to the synthetic snapshot; publishes nothing. */
export function writePublication(root, manifest, override = {}) {
  const file = path.join(root, PUBLICATION);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify({
    format: "scholarlens-public-publication/1",
    publicationId: "SYNTHETIC-PUB",
    status: "OWNER_APPROVED",
    snapshotVersion: manifest.snapshotVersion,
    snapshotSha256: manifest.snapshotSha256,
    approvedBy: "synthetic fixture",
    approvedOn: "2000-01-01",
    decisionSource: "synthetic fixture",
    fields: {
      programmes: ["id", "name", "cycles"],
      cycles: ["id", "pid", "label"],
      docs: ["id", "pid", "title"],
      overlay: [],
    },
    programmes: [],
    cycles: [],
    docs: [],
    ...override,
  }));
}

export function writeDecision(root, manifest, override) {
  const file = path.join(root, DECISION);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, decisionText(manifest, override));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const root = process.argv[2];
  const manifest = writeSnapshot(root);
  writeDecision(root, manifest);
  writePublication(root, manifest);
}
