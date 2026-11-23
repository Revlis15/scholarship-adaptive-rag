// Writes the implementer's PROPOSAL for the public publication manifest (V12-SEC-01) from the
// current snapshot. It never approves anything: status stays PENDING_OWNER_PUBLICATION_APPROVAL
// and the approval fields stay null until the owner edits them in a reviewed change.
//   node scripts/propose-publication.mjs            writes publication/PUBLICATION_MANIFEST.json
//   node scripts/propose-publication.mjs --check    exits 1 if the file differs from the proposal
// Proposal rule (strict): every programme and cycle; only ADMITTED source records; no content
// verification code, no file hash and no link audit metadata; links only through the existing
// admission + VERIFIED link policy. PENDING and REJECTED records are listed as withheld.
import fs from "node:fs";
import path from "node:path";
import { PUBLICATION_FORMAT } from "../lib/r3/publication.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const read = (rel) => JSON.parse(fs.readFileSync(path.join(WEB, rel), "utf8"));
const data = read("content/hust_r3/data.json");
const snap = read("content/hust_r3/SNAPSHOT_MANIFEST.json");
const OUT = path.join(WEB, "publication/PUBLICATION_MANIFEST.json");

const proposal = {
  format: PUBLICATION_FORMAT,
  publicationId: "HUST-R3-PUBLIC-PROPOSAL-1",
  status: "PENDING_OWNER_PUBLICATION_APPROVAL",
  snapshotVersion: snap.snapshotVersion,
  snapshotSha256: snap.snapshotSha256,
  approvedBy: null,
  approvedOn: null,
  decisionSource: null,
  proposal: {
    by: "implementer (Claude Code), V12 security corrective pass",
    on: "2026-11-15",
    rule: "All programmes and cycles; ADMITTED source records only; fields without content-verification code, file hash or link-audit metadata; source links only when ADMITTED and link audit VERIFIED. PENDING and REJECTED records are not published.",
  },
  fields: {
    programmes: ["id", "name", "country", "level", "type", "mono", "cycles", "nHust", "nReg", "nPartner"],
    cycles: ["id", "pid", "label", "kind", "pub"],
    docs: ["id", "pid", "title", "issuer", "type", "cycle", "pub", "eff", "fmt", "pages", "adm", "tier", "url"],
    overlay: ["defaultSource", "learnerStripSnapshot", "policyNote", "eligibilityPolicyNote", "conflictResolvedNote", "checklistOverrides"],
  },
  programmes: data.programmes.map((p) => p.id),
  cycles: data.cycles.map((c) => c.id),
  docs: data.docs.filter((d) => d.adm === "ADMITTED").map((d) => d.id),
  withheld: {
    docs: data.docs.filter((d) => d.adm !== "ADMITTED").map((d) => ({ id: d.id, admission: d.adm })),
    docFields: ["ver", "sha", "linkAudit"],
    sections: ["issues", "coverage rows of sources/regulations that are not published cycles", "admin overlay"],
  },
};

const text = JSON.stringify(proposal, null, 2) + "\n";
if (process.argv.includes("--check")) {
  const same = fs.existsSync(OUT) && fs.readFileSync(OUT, "utf8") === text;
  console.log(same ? "publication manifest matches the proposal" : "publication manifest differs from the proposal");
  process.exit(same ? 0 : 1);
}
fs.mkdirSync(path.dirname(OUT), { recursive: true });
fs.writeFileSync(OUT, text);
console.log(`wrote ${path.relative(WEB, OUT)}: ${proposal.programmes.length} programmes, ${proposal.cycles.length} cycles, ${proposal.docs.length} sources (${proposal.withheld.docs.length} withheld)`);
