// Fails the build on metadata that the export step would refuse.
//   node scripts/check-r3-metadata.mjs                  checks web/content/hust_r3 (before next build)
//   node scripts/check-r3-metadata.mjs --build          also scans .next for access-carrying links (after it)
// Both run inside the "build" script itself, not in pre/post hooks: npm skips hooks under ignore-scripts.
//   node scripts/check-r3-metadata.mjs --build --raw <producer data.json>
//       also looks for the exact withheld URLs and their parameter values. Local use only: the
//       producer file is not in this repository. Output holds IDs and file names, never values.
// .next/cache is skipped: it is not deployed, and a clean build starts without it.
// In a deploy build, every mode also requires the owner decision: see deploy-gate.mjs.
// V12-SEC-01: every mode also checks publication/PUBLICATION_MANIFEST.json against this snapshot;
// a deploy build additionally requires that manifest to be OWNER_APPROVED.
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { validateSnapshot } from "../lib/r3/metadata.mjs";
import { APPROVED, validatePublication } from "../lib/r3/publication.mjs";
import { ACCESS_LINK_MARKERS } from "./access-markers.mjs";
import { isDeployBuild, runDeployGate } from "./deploy-gate.mjs";
import { checkManifest } from "./snapshot-digest.mjs";
import { contentProfile } from "./content-profile.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
// Phase 7: the build-time content profile (SARAG_CONTENT_PROFILE); a synthetic profile is refused
// in a deploy build by contentProfile().
const PROFILE = contentProfile();
const CONTENT = path.join(WEB, PROFILE.content);
const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");
const bytes = (name) => fs.readFileSync(path.join(CONTENT, name));
const json = (name) => JSON.parse(bytes(name).toString("utf8"));

const args = process.argv.slice(2);
const problems = [];

// G-02: a tree without this profile's snapshot (a Submission Candidate ships without the HUST
// snapshot while its publication is pending) stops here with a plain reason; still fail-closed.
if (!fs.existsSync(path.join(CONTENT, "SNAPSHOT_MANIFEST.json"))) {
  console.error(
    `R3 metadata [${PROFILE.name}]: ${PROFILE.content}/ is not in this tree, so this build cannot run.\n` +
      (PROFILE.name === "hust"
        ? "  The HUST snapshot is distributed only after its publication is approved. For a local build of the\n" +
          "  synthetic fixture, set SARAG_CONTENT_PROFILE=dev-synthetic (refused in any deploy build).\n"
        : ""),
  );
  process.exit(1);
}

const manifest = json("SNAPSHOT_MANIFEST.json");
problems.push(...checkManifest(manifest, (name) => (fs.existsSync(path.join(CONTENT, name)) ? bytes(name) : null), PROFILE.digestPath));
const allowedFiles = new Set(["SNAPSHOT_MANIFEST.json", ...Object.keys(manifest.files)]);
for (const name of fs.readdirSync(CONTENT)) {
  if (!allowedFiles.has(name)) problems.push(`${name}: file not listed in SNAPSHOT_MANIFEST.json`);
}
problems.push(...validateSnapshot({
  data: json("data.json"),
  overlay: json("overlay.json"),
  schema: json("schema.json"),
  policy: json("url-policy.json"),
  sha256,
}));
const PUBLICATION = path.join(WEB, PROFILE.publication);
if (!fs.existsSync(PUBLICATION)) problems.push("publication/PUBLICATION_MANIFEST.json: missing");
else {
  let publication = null;
  try {
    publication = JSON.parse(fs.readFileSync(PUBLICATION, "utf8"));
  } catch {
    problems.push("publication/PUBLICATION_MANIFEST.json: invalid JSON");
  }
  if (publication) {
    problems.push(...validatePublication(publication, manifest, json("data.json")));
    if (isDeployBuild() && publication.status !== APPROVED) {
      problems.push(`publication: status ${publication.status}; a deploy build needs the owner publication approval`);
    }
    if (publication.status !== APPROVED) console.log(`publication ${publication.publicationId}: ${publication.status} (not deployable)`);
  }
}
if (isDeployBuild()) problems.push(...runDeployGate(WEB));

if (args.includes("--build")) {
  const needles = ACCESS_LINK_MARKERS.map((marker) => ({ label: `marker ${marker}`, text: marker }));
  // Two-way profile isolation: no record ID of the other profile in this build output.
  for (const marker of PROFILE.foreignMarkers) needles.push({ label: `foreign profile marker ${marker}`, text: marker });
  const rawIndex = args.indexOf("--raw");
  if (rawIndex >= 0) {
    const policy = json("url-policy.json");
    for (const doc of JSON.parse(fs.readFileSync(args[rawIndex + 1], "utf8")).docs) {
      if (policy.entries[doc.id]?.decision !== "WITHHOLD" || !doc.url) continue;
      needles.push({ label: `${doc.id} url`, text: doc.url.toLowerCase() });
      for (const [name, value] of new URL(doc.url).searchParams) {
        if (value.length >= 6) needles.push({ label: `${doc.id} parameter ${name}`, text: value.toLowerCase() });
      }
    }
  }
  const root = path.join(WEB, ".next");
  let scanned = 0;
  for (const rel of fs.readdirSync(root, { recursive: true }).map(String)) {
    if (rel === "cache" || rel.startsWith(`cache${path.sep}`)) continue;
    const file = path.join(root, rel);
    if (!fs.statSync(file).isFile() || file.endsWith(".woff2")) continue;
    scanned += 1;
    const text = fs.readFileSync(file, "utf8").toLowerCase();
    for (const needle of needles) if (text.includes(needle.text)) problems.push(`.next/${rel}: ${needle.label}`);
  }
  console.log(`scanned ${scanned} build files for ${needles.length} needles`);
}

for (const problem of problems) console.error(`R3 METADATA FAIL ${problem}`);
console.log(`R3 metadata [${PROFILE.name}] ${manifest.snapshotVersion} ${manifest.snapshotSha256}: ${problems.length} problem(s)`);
process.exit(problems.length ? 1 : 0);
