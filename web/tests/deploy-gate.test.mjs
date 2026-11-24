// The Netlify deploy gate, run as a real process on a temporary tree that holds only synthetic
// metadata and a synthetic decision. The npm cases use a stub "next", so they show what the build
// script does around next build. Real next build runs are evidence outside this suite.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { CONTENT, DECISION, PUBLICATION, seal, writeDecision, writePublication, writeSnapshot } from "./deploy-gate.fixture.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const REPO = path.resolve(WEB, "..");
const COPIED = [
  "scripts/check_repo_hygiene.py",
  "web/scripts/check-r3-metadata.mjs",
  "web/scripts/deploy-gate.mjs",
  "web/scripts/snapshot-digest.mjs",
  "web/scripts/access-markers.mjs",
  "web/scripts/content-profile.mjs",
  "web/lib/r3/metadata.mjs",
  "web/lib/r3/publication.mjs", // V12-SEC-01: the gate also checks the publication manifest
  "web/lib/r3/safe-url.mjs",
];
const SIGNALS = ["NETLIFY", "CONTEXT", "DEPLOY_ID", "DEPLOY_URL", "SITE_ID"];
const CONTEXTS = ["production", "deploy-preview", "branch-deploy", "dev", "anything-else"];
const netlify = (context = "production") => ({ NETLIFY: "true", CONTEXT: context, DEPLOY_ID: "synthetic" });

let parent;
let count = 0;
before(() => { parent = fs.mkdtempSync(path.join(os.tmpdir(), "r3-gate-")); });
after(() => { fs.rmSync(parent, { recursive: true, force: true }); });

/** A fresh tree with a sealed snapshot and, by default, a decision matching it. */
function tree({ decision = true } = {}) {
  const root = path.join(parent, String((count += 1)));
  for (const rel of COPIED) {
    fs.mkdirSync(path.dirname(path.join(root, rel)), { recursive: true });
    fs.copyFileSync(path.join(REPO, rel), path.join(root, rel));
  }
  const manifest = writeSnapshot(root);
  if (decision) writeDecision(root, manifest);
  writePublication(root, manifest);
  return { root, manifest };
}

function prebuild(root, extra = {}, pathValue = process.env.PATH) {
  const env = { ...process.env, PATH: pathValue };
  for (const name of SIGNALS) delete env[name];
  delete env.Path; // Windows keeps PATH under this name too
  const run = spawnSync(process.execPath, [path.join(root, "web/scripts/check-r3-metadata.mjs")], { env: { ...env, ...extra }, encoding: "utf8" });
  return { status: run.status, output: `${run.stdout}${run.stderr}` };
}
const refused = (result, text) => {
  assert.notEqual(result.status, 0, result.output);
  if (text) assert.match(result.output, text);
};
const accepted = (result) => assert.equal(result.status, 0, result.output);

test("the build script itself runs the gate and the artifact scan around next build", () => {
  const { scripts } = JSON.parse(fs.readFileSync(path.join(WEB, "package.json"), "utf8"));
  assert.equal(scripts.build, "node scripts/check-r3-metadata.mjs && next build && node scripts/check-r3-metadata.mjs --build");
  // A hook would be skipped under ignore-scripts, so the build must not rely on one.
  assert.equal(scripts.prebuild, undefined);
  assert.equal(scripts.postbuild, undefined);
});

test("netlify.toml runs npm run build", () => {
  const toml = fs.readFileSync(path.join(WEB, "netlify.toml"), "utf8");
  assert.match(toml, /^\s*command\s*=\s*"[^"]*npm run build[^"]*"/m);
  assert.doesNotMatch(toml, /next build/);
});

// npm run build with a stub next: it records that it ran, and can plant something in .next.
function npmTree(options) {
  const made = tree(options);
  const web = path.join(made.root, "web");
  const pkg = JSON.parse(fs.readFileSync(path.join(WEB, "package.json"), "utf8"));
  fs.writeFileSync(path.join(web, "package.json"), JSON.stringify({ name: "synthetic", private: true, scripts: { build: pkg.scripts.build } }));
  const bin = path.join(web, "node_modules", ".bin");
  fs.mkdirSync(bin, { recursive: true });
  fs.writeFileSync(path.join(bin, "stub-next.cjs"), [
    'const fs = require("fs");',
    'fs.mkdirSync(".next/server", { recursive: true });',
    'fs.writeFileSync(".next/server/page.js", process.env.STUB_NEXT_OUTPUT || "ok");',
    'fs.writeFileSync(".next/BUILD_ID", "stub");',
  ].join("\n"));
  fs.writeFileSync(path.join(bin, "next"), '#!/bin/sh\nexec node "$(dirname "$0")/stub-next.cjs"\n', { mode: 0o755 });
  fs.writeFileSync(path.join(bin, "next.cmd"), '@node "%~dp0stub-next.cjs"\r\n');
  return { ...made, web };
}

function npmBuild(web, extra = {}) {
  const env = { ...process.env, ...extra };
  const run = spawnSync("npm", ["run", "build"], { cwd: web, env, encoding: "utf8", shell: true });
  return { status: run.status, output: `${run.stdout}${run.stderr}`, nextRan: fs.existsSync(path.join(web, ".next/BUILD_ID")) };
}

for (const [mode, npmEnv] of [["with lifecycle hooks", {}], ["under NPM_CONFIG_IGNORE_SCRIPTS=true", { NPM_CONFIG_IGNORE_SCRIPTS: "true" }]]) {
  const deploy = { ...netlify(), ...npmEnv };

  test(`npm run build ${mode}: a pending decision is refused before next build`, () => {
    const { root, manifest, web } = npmTree();
    writeDecision(root, manifest, { Status: "PENDING_OWNER_APPROVAL", "Approved-By": "PENDING_OWNER_APPROVAL" });
    const r = npmBuild(web, deploy);
    assert.notEqual(r.status, 0, r.output);
    assert.equal(r.nextRan, false);
    assert.match(r.output, /no owner decision/);
  });

  test(`npm run build ${mode}: a wrong digest is refused before next build`, () => {
    const { root, manifest, web } = npmTree();
    writeDecision(root, manifest, { "Snapshot-SHA256": "0".repeat(64) });
    const r = npmBuild(web, deploy);
    assert.notEqual(r.status, 0, r.output);
    assert.equal(r.nextRan, false);
  });

  test(`npm run build ${mode}: a changed overlay with a resealed manifest and the old decision is refused`, () => {
    const { root, web } = npmTree();
    fs.writeFileSync(path.join(root, CONTENT, "overlay.json"), JSON.stringify({ deadline: "synthetic deadline B" }));
    seal(root);
    const r = npmBuild(web, deploy);
    assert.notEqual(r.status, 0, r.output);
    assert.equal(r.nextRan, false);
  });

  test(`npm run build ${mode}: a valid synthetic decision builds, and the artifact scan runs`, () => {
    const { web } = npmTree();
    const r = npmBuild(web, deploy);
    assert.equal(r.status, 0, r.output);
    assert.equal(r.nextRan, true);
    assert.match(r.output, /scanned \d+ build files/);
  });

  test(`npm run build ${mode}: the artifact scan fails the build on an access-carrying link`, () => {
    const { web } = npmTree();
    const r = npmBuild(web, { ...deploy, STUB_NEXT_OUTPUT: "x sharepoint.com y" });
    assert.notEqual(r.status, 0, r.output);
    assert.equal(r.nextRan, true);
    assert.match(r.output, /marker sharepoint\.com/);
  });
}

test("a valid synthetic snapshot and decision pass in every deploy context", () => {
  const { root } = tree();
  for (const context of CONTEXTS) accepted(prebuild(root, netlify(context)));
});

test("a missing decision fails in every deploy context", () => {
  const { root } = tree({ decision: false });
  for (const context of CONTEXTS) refused(prebuild(root, netlify(context)), /no owner decision/);
});

test("any one Netlify signal is enough to require the decision, whatever its value", () => {
  const { root } = tree({ decision: false });
  for (const name of SIGNALS) {
    refused(prebuild(root, { [name]: "x" }), /no owner decision/);
    refused(prebuild(root, { [name]: "false" }), /no owner decision/);
  }
});

test("outside a deploy build, a missing decision does not stop the snapshot check", () => {
  const { root } = tree({ decision: false });
  accepted(prebuild(root));
});

test("a decision with the wrong digest fails", () => {
  const { root, manifest } = tree();
  writeDecision(root, manifest, { "Snapshot-SHA256": "0".repeat(64) });
  refused(prebuild(root, netlify()), /Snapshot-SHA256 does not match/);
});

test("a pending decision fails", () => {
  const { root, manifest } = tree();
  writeDecision(root, manifest, { Status: "PENDING_OWNER_APPROVAL", "Approved-By": "PENDING_OWNER_APPROVAL" });
  refused(prebuild(root, netlify()), /no owner decision/);
});

test("a changed overlay fails, with the old manifest", () => {
  const { root } = tree();
  fs.writeFileSync(path.join(root, CONTENT, "overlay.json"), JSON.stringify({ deadline: "synthetic deadline B" }));
  refused(prebuild(root, netlify()), /overlay\.json: SHA-256 differs/);
});

test("IR-07: a changed overlay with a fully resealed manifest fails on the old decision", () => {
  const { root, manifest } = tree();
  fs.writeFileSync(path.join(root, CONTENT, "overlay.json"), JSON.stringify({ deadline: "synthetic deadline B" }));
  const resealed = seal(root);
  assert.equal(resealed.files["data.json"], manifest.files["data.json"]);
  assert.notEqual(resealed.snapshotSha256, manifest.snapshotSha256);
  // V12-SEC-01: a resealed snapshot also needs its own publication manifest; rebinding it here keeps
  // this case about the F-01 decision (a stale publication manifest is refused by its own test).
  writePublication(root, resealed);
  accepted(prebuild(root)); // internally consistent, so only the decision can catch it
  refused(prebuild(root, netlify()), /Snapshot-SHA256 does not match/);
});

test("a replaced manifest fails: forged digest, declared approval, missing file", () => {
  for (const edit of [
    (m) => { m.snapshotSha256 = "0".repeat(64); },
    (m) => { m.status = "OWNER_APPROVED"; },
    (m) => { m.approved = true; },
    (m) => { delete m.files["overlay.json"]; },
  ]) {
    const { root } = tree();
    const file = path.join(root, CONTENT, "SNAPSHOT_MANIFEST.json");
    const manifest = JSON.parse(fs.readFileSync(file, "utf8"));
    edit(manifest);
    fs.writeFileSync(file, JSON.stringify(manifest));
    refused(prebuild(root, netlify()));
  }
});

test("a deleted manifest or component fails", () => {
  for (const name of ["SNAPSHOT_MANIFEST.json", "data.json", "overlay.json", "schema.json", "url-policy.json"]) {
    const { root } = tree();
    fs.rmSync(path.join(root, CONTENT, name));
    refused(prebuild(root, netlify()));
  }
});

test("an extra metadata file fails", () => {
  const { root } = tree();
  fs.writeFileSync(path.join(root, CONTENT, "extra.json"), "{}");
  refused(prebuild(root, netlify()));
});

test("if the gate cannot run, the build fails", () => {
  const noScript = tree();
  fs.rmSync(path.join(noScript.root, "scripts/check_repo_hygiene.py"));
  refused(prebuild(noScript.root, netlify()), /check_repo_hygiene\.py is not available/);
  const noPython = tree();
  refused(prebuild(noPython.root, netlify(), path.join(noPython.root, "no-such-dir")), /Python 3 is not available/);
  const noDecisionDir = tree();
  fs.rmSync(path.join(noDecisionDir.root, path.dirname(DECISION)), { recursive: true });
  refused(prebuild(noDecisionDir.root, netlify()), /no owner decision/);
});

// V12-SEC-01: the publication manifest is checked in every mode; a deploy needs it OWNER_APPROVED.
test("a pending publication manifest is refused in a deploy build and only reported outside one", () => {
  const { root, manifest } = tree();
  writePublication(root, manifest, { status: "PENDING_OWNER_PUBLICATION_APPROVAL", approvedBy: null, approvedOn: null, decisionSource: null });
  for (const context of CONTEXTS) refused(prebuild(root, netlify(context)), /needs the owner publication approval/);
  const local = prebuild(root);
  accepted(local);
  assert.match(local.output, /PENDING_OWNER_PUBLICATION_APPROVAL \(not deployable\)/);
});

test("a publication manifest for another snapshot, or a missing one, fails in every mode", () => {
  const other = tree();
  writePublication(other.root, other.manifest, { snapshotSha256: "0".repeat(64) });
  refused(prebuild(other.root), /snapshotSha256 does not match/);
  refused(prebuild(other.root, netlify()), /snapshotSha256 does not match/);
  const missing = tree();
  fs.rmSync(path.join(missing.root, PUBLICATION));
  refused(prebuild(missing.root), /PUBLICATION_MANIFEST\.json: missing/);
});

test("a publication manifest cannot claim approval without who, when and where, nor list a non-admitted record", () => {
  const { root, manifest } = tree();
  writePublication(root, manifest, { approvedBy: "", decisionSource: null });
  refused(prebuild(root, netlify()), /OWNER_APPROVED needs approvedBy/);
  writePublication(root, manifest, { docs: ["SYN-1"] }); // the synthetic record has no admission
  refused(prebuild(root), /SYN-1 is undefined, not ADMITTED/);
  writePublication(root, manifest, { fields: { programmes: ["id", "name", "cycles"], cycles: ["id", "pid", "label"], docs: ["id", "pid", "title", "secret"], overlay: [] } });
  refused(prebuild(root), /fields\.docs\.secret is not publishable/);
});
