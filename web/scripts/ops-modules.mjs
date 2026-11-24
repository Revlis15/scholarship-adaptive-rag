// Phase 9 (web/Dockerfile): the operator scripts (migrate, gcp-llm-smoke, the Phase 7 functional
// test) import packages that the standalone server bundles into its chunks instead of keeping them
// in its traced node_modules. This copies those packages and their production dependency closure,
// as the lockfile installed them, into <out>/node_modules. No network, no version resolution.
//   node scripts/ops-modules.mjs <out-dir>
import fs from "node:fs";
import path from "node:path";

const ROOTS = ["pg", "next-auth", "@google/genai"];
const WEB = path.resolve(import.meta.dirname, "..");
const out = process.argv[2];
if (!out) { console.error("usage: ops-modules.mjs <out-dir>"); process.exit(2); }

const seen = new Set();
const queue = [...ROOTS];
while (queue.length) {
  const name = queue.shift();
  if (seen.has(name)) continue;
  const dir = path.join(WEB, "node_modules", name);
  if (!fs.existsSync(path.join(dir, "package.json"))) {
    // A dependency nested under its parent is copied with the parent; an optional one may be absent.
    continue;
  }
  seen.add(name);
  const pkg = JSON.parse(fs.readFileSync(path.join(dir, "package.json"), "utf8"));
  // Production dependencies only; peers (next, react, ...) are provided by the server or unused.
  for (const dep of Object.keys({ ...pkg.dependencies, ...pkg.optionalDependencies })) queue.push(dep);
}
for (const name of [...seen].sort()) {
  fs.cpSync(path.join(WEB, "node_modules", name), path.join(out, "node_modules", name), { recursive: true, dereference: true });
}
console.log(`ops modules: ${seen.size} packages`);
