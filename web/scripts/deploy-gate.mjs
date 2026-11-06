// Deploy builds carry the metadata snapshot, so they need the owner decision for it (F-01).
// This file holds no check of its own: it runs check_r3_metadata() from
// scripts/check_repo_hygiene.py, the IR-07 gate, against the bytes on disk. Any doubt fails.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

// Documented read-only Netlify build variables. Any one marks a deploy build, whatever its value
// and whatever the deploy context. BUILD_ID is left out: other CI systems also set it.
export const DEPLOY_SIGNALS = ["NETLIFY", "CONTEXT", "DEPLOY_ID", "DEPLOY_URL", "SITE_ID"];

export function isDeployBuild(env = process.env) {
  return DEPLOY_SIGNALS.some((name) => env[name] !== undefined);
}

function findPython(env) {
  for (const command of ["python3", "python"]) {
    const probe = spawnSync(command, ["--version"], { env, encoding: "utf8" });
    if (probe.status === 0 && /^Python 3\./.test(`${probe.stdout}${probe.stderr}`)) return command;
  }
  return null;
}

/** @returns {string[]} problems; empty only when the gate itself ran and accepted the snapshot */
export function runDeployGate(webDir, env = process.env) {
  const script = path.resolve(webDir, "../scripts/check_repo_hygiene.py");
  if (!fs.existsSync(script)) return ["deploy gate: scripts/check_repo_hygiene.py is not available"];
  const python = findPython(env);
  if (!python) return ["deploy gate: Python 3 is not available"];
  const run = spawnSync(python, [script, "--r3-worktree"], { env, encoding: "utf8" });
  if (run.status === 0) return [];
  const output = `${run.stdout ?? ""}${run.stderr ?? ""}`.trim();
  return [`deploy gate refused this build: ${output || "no output"}`];
}
