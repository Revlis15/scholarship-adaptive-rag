// OPS-01 test-run shim for scholarlens-synth-functional (Invoke-SynthFunctional). Not part of any
// service image. The web image of e50dce2 copies lib/server/gcp-id-token.mjs for the operator
// scripts but not the modules it imports since bc57e84 (egress.mjs, body.mjs), so the harness
// cannot start in that image (ERR_MODULE_NOT_FOUND). This rebuilds the harness tree under /tmp
// (the image's /app is read-only for the node user): the harness and gcp-id-token.mjs are copied
// unchanged from the image, egress.mjs and body.mjs are the exact bytes of the deployed commit
// (EG/BO, base64, filled in by the wrapper), and node_modules is the image's own. It prints the
// SHA-256 of all four files, so the run is checkable against the commit.
// PHASE7_AUDIENCE (optional): the ID-token audience to request from the metadata server, for a run
// against a revision tag URL (Cloud Run IAM accepts the service URL as audience, not the tag URL).
const fs = require("fs"), c = require("crypto");
const R = "/tmp/h";
fs.mkdirSync(R + "/lib/server", { recursive: true });
fs.mkdirSync(R + "/scripts", { recursive: true });
fs.copyFileSync("/app/scripts/phase7-functional.mjs", R + "/scripts/phase7-functional.mjs");
fs.copyFileSync("/app/lib/server/gcp-id-token.mjs", R + "/lib/server/gcp-id-token.mjs");
const F = { "egress.mjs": "EG", "body.mjs": "BO" };
const out = {};
for (const [n, b] of Object.entries(F)) {
  const buf = Buffer.from(b, "base64");
  fs.writeFileSync(R + "/lib/server/" + n, buf);
  out["lib/server/" + n] = c.createHash("sha256").update(buf).digest("hex");
}
for (const f of ["scripts/phase7-functional.mjs", "lib/server/gcp-id-token.mjs"]) out[f] = c.createHash("sha256").update(fs.readFileSync(R + "/" + f)).digest("hex");
fs.symlinkSync("/app/node_modules", R + "/node_modules");
console.log(JSON.stringify({ event: "harness_shim", sha256: out }));
const AUD = process.env.PHASE7_AUDIENCE;
if (AUD) {
  const of = globalThis.fetch;
  globalThis.fetch = (u, o) => {
    if (typeof u === "string" && u.startsWith("http://metadata.google.internal/")) {
      const x = new URL(u);
      x.searchParams.set("audience", AUD);
      u = x.toString();
    }
    return of(u, o);
  };
  console.log(JSON.stringify({ event: "harness_shim", metadata_audience: AUD }));
}
import(R + "/scripts/phase7-functional.mjs").catch((e) => { console.error(String(e)); process.exit(1); });
