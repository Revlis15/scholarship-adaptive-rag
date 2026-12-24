// The mandatory step between the R3 producer output and web/content/hust_r3/data.json.
// Usage: node scripts/export-r3-metadata.mjs <producer data.json> [--verify]
// The producer file holds access-carrying links, so it stays outside this repository and this
// script prints IDs and paths only. --verify re-exports and compares instead of writing.
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { exportSnapshot } from "../lib/r3/metadata.mjs";
import { DIGEST_FORMAT, MANIFEST_STATUS, snapshotDigest } from "./snapshot-digest.mjs";

const CONTENT = path.resolve(import.meta.dirname, "../content/hust_r3");
const VERSION = "HUST-R3-META-2.2.1";
// What this version changes against the previous one, recorded in the manifest and so in the digest.
const CHANGES_SINCE_PREVIOUS = {
  previousVersion: "HUST-R3-META-2.1.4",
  decision: "Product corpus refresh of 2026-12-24 (HUST notices published 2026-11-17 to 2026-12-24, and four of 2026-10-22 to 2026-11-11 by owner decision); candidate, waits for the owner publication record",
  programmesAdded: ["HUST-043", "HUST-044", "HUST-045", "HUST-046", "HUST-047", "HUST-048", "HUST-050", "HUST-051", "HUST-052", "HUST-053"],
  cyclesAdded: ["HUST-043", "HUST-044", "HUST-045", "HUST-046", "HUST-047", "HUST-048", "HUST-049", "HUST-050", "HUST-051", "HUST-052", "HUST-053"],
  docsAdded: ["HUST-043", "HUST-044", "HUST-045", "HUST-046", "HUST-047", "HUST-048", "HUST-049", "HUST-050", "HUST-051", "HUST-052", "HUST-053", "DOC-028", "DOC-029", "DOC-030", "DOC-031"],
  auditStatusRecorded: "The 15 added links were opened once without credentials on 2026-12-24: all HTTP 200",
  unchanged: ["records, URLs and decisions of version 2.1.4", "schema.json"],
};
const sha256 = (text) => createHash("sha256").update(text).digest("hex");
const readJson = (name) => JSON.parse(fs.readFileSync(path.join(CONTENT, name), "utf8"));

const [sourcePath, flag] = process.argv.slice(2);
if (!sourcePath) {
  console.error("usage: export-r3-metadata.mjs <producer data.json> [--verify]");
  process.exit(2);
}
const sourceBytes = fs.readFileSync(sourcePath);
const schema = readJson("schema.json");
const policy = readJson("url-policy.json");
const overlay = readJson("overlay.json");

let result;
try {
  result = exportSnapshot({ source: JSON.parse(sourceBytes.toString("utf8")), overlay, schema, policy, sha256 });
} catch (error) {
  console.error(error.message);
  process.exit(1);
}
const dataText = JSON.stringify(result.data);
const hashOf = (name) => sha256(fs.readFileSync(path.join(CONTENT, name)));
const core = {
  snapshotVersion: VERSION,
  schemaVersion: schema.schemaVersion,
  digestFormat: DIGEST_FORMAT,
  // Approval never lives in this file; it is the separate owner decision that pins snapshotSha256.
  status: MANIFEST_STATUS,
  sourceSha256: sha256(sourceBytes),
  files: {
    "data.json": sha256(dataText),
    "overlay.json": hashOf("overlay.json"),
    "schema.json": hashOf("schema.json"),
    "url-policy.json": hashOf("url-policy.json"),
  },
  controlledDelta: { ...result.delta, sincePreviousVersion: CHANGES_SINCE_PREVIOUS },
};
const manifest = { ...core, snapshotSha256: snapshotDigest(core) };
const manifestText = `${JSON.stringify(manifest, null, 2)}\n`;

if (flag === "--verify") {
  const same = fs.readFileSync(path.join(CONTENT, "data.json"), "utf8") === dataText
    && fs.readFileSync(path.join(CONTENT, "SNAPSHOT_MANIFEST.json"), "utf8") === manifestText;
  console.log(same ? "export matches the candidate" : "export DIFFERS from the candidate");
  process.exit(same ? 0 : 1);
}
fs.writeFileSync(path.join(CONTENT, "data.json"), dataText);
fs.writeFileSync(path.join(CONTENT, "SNAPSHOT_MANIFEST.json"), manifestText);
console.log(`${VERSION}: snapshot ${manifest.snapshotSha256}`);
console.log(`withheld: ${result.delta.urlsWithheld.map((x) => x.id).join(", ")}`);
console.log(`dropped fields: ${result.delta.fieldsDropped.map((x) => x.field).join(", ")}`);
