// The HUST metadata boundary. Every source below is made up; none of it comes from the producer file.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { checkUrlPolicy, exportSnapshot, projectSnapshot, validateSnapshot } from "../lib/r3/metadata.mjs";

const CONTENT = path.resolve(import.meta.dirname, "../content/hust_r3");
const read = (name) => JSON.parse(fs.readFileSync(path.join(CONTENT, name), "utf8"));
const schema = read("schema.json");
const sha256 = (text) => createHash("sha256").update(text).digest("hex");

const GOOD_URL = "https://example.edu/notice?id=45";
const SHARE_URL = "https://example-my.sharepoint.com/:b:/g/personal/someone_example/abc?e=Token1&download=1";
const OPAQUE_URL = "https://example.edu/download?Action=downloadfile&file=OPAQUE-FILE&fname=OPAQUE-NAME";
const doc = (id, url) => ({ id, pid: "P-1", title: "t", issuer: "i", type: "x", cycle: "c", pub: "p", eff: "e", fmt: "PDF", pages: null, ver: "v", adm: "ADMITTED", sha: "abc", url, tier: "hust" });
const policy = () => ({
  mustWithhold: ["DOC-023", "DOC-024"],
  entries: {
    "DOC-001": { decision: "ALLOW", sha256: sha256(GOOD_URL), host: "example.edu", audit: { status: "VERIFIED", date: "2000-01-01" } },
    "DOC-023": { decision: "WITHHOLD", reason: "r" },
    "DOC-024": { decision: "WITHHOLD", reason: "r" },
  },
});
const refCell = { st: "SOURCED", refs: [{ src: "DOC-001", loc: "§1", ok: false }] };
const source = () => ({
  programmes: [{ id: "P-1", name: "n", country: "c", level: "l", type: "exchange", mono: "PR", cycles: ["P-1"], nHust: 1, nReg: 0, nPartner: 0 }],
  cycles: [{ id: "P-1", pid: "P-1", cycle: "c", label: "L", kind: "k", level: "l", pub: "p", name: "n", url: GOOD_URL, rule: "r", type: "exchange" }],
  docs: [doc("DOC-001", GOOD_URL), doc("DOC-023", OPAQUE_URL), doc("DOC-024", SHARE_URL), doc("DOC-030", null)],
  coverage: { "P-1": { eligibility: refCell } },
  subcalls: {},
  doc026: { scope: { src: "DOC-001", loc: "§1", ok: true, name: "n" } },
  issues: [{ id: "ISS-1", sources: ["DOC-001"], type: "T", status: "S" }],
  supersedes: [],
  counts: { programmes: 1, cycles: 1, rows: 1, docs: 4, admitted: 1, pending: 0, rejected: 0, tHust: 1, tReg: 0, tPartner: 0, tabs: { exchange: 1, degree: 0, research: 0 } },
  typeLabel: { exchange: "Trao đổi" },
  excluded: [{ row: "R", pid: "P-9", name: "Rejected", reason: "REJECTED" }],
});
const overlay = () => ({
  defaultSource: "DOC-001", learnerStripSnapshot: "s", policyNote: "p", eligibilityPolicyNote: "e", conflictResolvedNote: "c",
  checklistOverrides: {},
  admin: { corpusName: "n", corpusDate: "d", corpusRoot: "r", adminStripSnapshot: "a", anomaly: { id: "ISS-1", tags: [], rows: [], notes: [] } },
});
const run = (src = source(), pol = policy()) => exportSnapshot({ source: src, overlay: overlay(), schema, policy: pol, sha256 });

test("the export withholds both sensitive sources and keeps their identity and status", () => {
  const { data, delta } = run();
  const text = JSON.stringify(data);
  for (const leak of ["sharepoint", "OPAQUE", "Token1", "fname"]) assert.ok(!text.includes(leak), leak);
  for (const id of ["DOC-023", "DOC-024"]) {
    const out = data.docs.find((d) => d.id === id);
    assert.equal(out.url, null);
    assert.equal(out.adm, "ADMITTED");
    assert.equal(out.sha, "abc");
  }
  assert.equal(data.docs.find((d) => d.id === "DOC-001").url, GOOD_URL);
  assert.deepEqual(delta.urlsWithheld.map((x) => x.id), ["DOC-023", "DOC-024"]);
  assert.ok(!("excluded" in data));
  assert.ok(!("url" in data.cycles[0]));
});

test("a re-export cannot bring a sensitive URL back", () => {
  const pol = policy();
  delete pol.entries["DOC-024"];
  assert.throws(() => run(source(), pol), /policy\/DOC-024: must be WITHHOLD|docs\/DOC-024: URL has no policy entry/);
});

test("the export error names the source, never the URL", () => {
  const pol = policy();
  delete pol.entries["DOC-024"];
  assert.throws(() => run(source(), pol), (error) => !error.message.includes("sharepoint") && !error.message.includes("Token1"));
});

test("a new URL, or a changed URL, is refused until its source ID is reviewed", () => {
  const added = source();
  added.docs.push(doc("DOC-099", "https://example.edu/plain"));
  assert.throws(() => run(added), /docs\/DOC-099: URL has no policy entry/);
  const changed = source();
  changed.docs[0].url = "https://example.edu/notice?id=46";
  assert.throws(() => run(changed), /docs\/DOC-001: URL differs from the reviewed one/);
});

test("a URL with no known bad marker still needs a policy entry: this is not a denylist", () => {
  const problems = checkUrlPolicy([{ id: "DOC-050", url: "https://harmless.example/a" }], { mustWithhold: [], entries: {} }, sha256);
  assert.deepEqual(problems, ["docs/DOC-050: URL has no policy entry"]);
});

test("a new source field stops the export instead of flowing in", () => {
  const src = source();
  src.docs[0].contact_email = "x";
  assert.throws(() => run(src), /undeclared source fields: docs\[\]\.contact_email/);
});

test("validation rejects unknown fields, wrong types and link or contact text in plain fields", () => {
  const { data } = run();
  const check = (d, o = overlay()) => validateSnapshot({ data: d, overlay: o, schema, policy: policy(), sha256 });
  assert.deepEqual(check(data), []);
  const extra = structuredClone(data);
  extra.docs[0].secret = "x";
  assert.ok(check(extra).includes("data.docs[0].secret: field not in schema"));
  const wrong = structuredClone(data);
  wrong.docs[0].pages = "7";
  assert.ok(check(wrong).some((p) => p.startsWith("data.docs[0].pages")));
  for (const phone of ["0912 345 678", "+82-42-865-2426"]) {
    const smuggledPhone = structuredClone(data);
    smuggledPhone.docs[0].title = "University office " + phone;
    assert.ok(check(smuggledPhone).some((p) => p.startsWith("data.docs[0].title: link or contact")));
  }
  for (const hidden of [SHARE_URL, "someone@example.edu"]) {
    const smuggled = structuredClone(data);
    smuggled.docs[0].title = hidden;
    assert.ok(check(smuggled).some((p) => p.startsWith("data.docs[0].title: link or contact")));
  }
  const notText = structuredClone(data);
  notText.docs[0].url = 3;
  assert.ok(check(notText).includes("data.docs[0].url: expected url or null"));
  const overlayExtra = overlay();
  overlayExtra.admin.extra = "x";
  assert.ok(check(data, overlayExtra).includes("overlay.admin.extra: field not in schema"));
  const back = structuredClone(data);
  back.docs.find((d) => d.id === "DOC-024").url = SHARE_URL;
  assert.ok(check(back).includes("docs/DOC-024: URL is withheld by policy but present"));
});

test("a learner payload holds no admin data, and neither payload takes unknown fields", () => {
  const { data } = run();
  const polluted = structuredClone(data);
  polluted.newField = "leak";
  polluted.docs[0].newField = "leak";
  const over = overlay();
  over.newField = "leak";
  const learner = projectSnapshot({ data: polluted, overlay: over, schema, audience: "learner" });
  const admin = projectSnapshot({ data: polluted, overlay: over, schema, audience: "admin" });
  assert.deepEqual(learner.issues, []);
  assert.equal(learner.admin, null);
  assert.equal(admin.issues.length, 1);
  assert.equal(admin.admin.anomaly.id, "ISS-1");
  for (const payload of [learner, admin]) assert.ok(!JSON.stringify(payload).includes("leak"));
});

test("the runtime link filter stays behind the export", () => {
  const { data } = run();
  const unsafe = structuredClone(data);
  unsafe.docs.find((d) => d.id === "DOC-024").url = SHARE_URL;
  const page = projectSnapshot({ data: unsafe, overlay: overlay(), schema, audience: "admin" });
  assert.equal(page.docs.find((d) => d.id === "DOC-024").url, null);
});

test("the export carries the link audit status in its safe form, and only with a link", () => {
  const pol = policy();
  pol.entries["DOC-001"].audit = { status: "NOT_VERIFIED", date: "2000-01-01", reason: "free text stays out", reasonCode: "CODE" };
  const { data } = run(source(), pol);
  const byId = Object.fromEntries(data.docs.map((d) => [d.id, d]));
  assert.deepEqual(byId["DOC-001"].linkAudit, { status: "NOT_VERIFIED", date: "2000-01-01", reasonCode: "CODE" });
  for (const id of ["DOC-023", "DOC-024", "DOC-030"]) assert.equal(byId[id].linkAudit, null, id);
  assert.ok(!JSON.stringify(data).includes("free text stays out"));
});

test("a link's audit status must match the policy and exists only with a link", () => {
  const check = (d, pol = policy()) => validateSnapshot({ data: d, overlay: overlay(), schema, policy: pol, sha256 });
  const { data } = run();
  const row = (x) => x.docs.find((d) => d.id === "DOC-001");
  const promoted = structuredClone(data);
  row(promoted).linkAudit.status = "NOT_VERIFIED";
  assert.ok(check(promoted).includes("docs/DOC-001: link audit status differs from the policy"));
  const dropped = structuredClone(data);
  row(dropped).linkAudit = null;
  assert.ok(check(dropped).includes("docs/DOC-001: link audit status differs from the policy"));
  const extra = structuredClone(data);
  row(extra).linkAudit.reason = "x";
  assert.ok(check(extra).includes("data.docs[0].linkAudit.reason: field not in schema"));
  const orphan = structuredClone(data);
  orphan.docs.find((d) => d.id === "DOC-030").linkAudit = { status: "VERIFIED", date: "x", reasonCode: null };
  assert.ok(check(orphan).includes("docs/DOC-030: link audit status without a link"));
  const noAudit = policy();
  delete noAudit.entries["DOC-001"].audit;
  assert.ok(check(data, noAudit).includes("docs/DOC-001: allowed URL has no audit status in the policy"));
  const badStatus = policy();
  badStatus.entries["DOC-001"].audit.status = "MAYBE";
  assert.ok(check(data, badStatus).includes("docs/DOC-001: allowed URL has no audit status in the policy"));
});

test("the candidate's link audit status follows the F-01 audit", () => {
  const data = read("data.json");
  const count = (status) => data.docs.filter((d) => d.linkAudit?.status === status).length;
  assert.equal(count("VERIFIED"), 54);
  assert.deepEqual(data.docs.filter((d) => d.linkAudit?.status === "NOT_VERIFIED").map((d) => d.id).sort(), ["DOC-016", "V21-016", "V21-018"]);
  assert.equal(data.docs.filter((d) => d.url === null && d.linkAudit !== null).length, 0);
  // Content verification is a separate field and did not move.
  for (const id of ["DOC-016", "V21-016", "V21-018"]) assert.equal(data.docs.find((d) => d.id === id).ver, "CONTENT_VERIFIED", id);
});

test("no React file names a source to decide how its link looks", () => {
  const dir = path.resolve(import.meta.dirname, "../app/r3");
  for (const name of fs.readdirSync(dir)) {
    const text = fs.readFileSync(path.join(dir, name), "utf8");
    for (const id of ["DOC-016", "V21-016", "V21-018"]) assert.ok(!text.includes(id), `${id} in ${name}`);
  }
});

test("owner decisions after the F-01 audit are in the candidate", () => {
  const data = read("data.json");
  const overlay = read("overlay.json");
  const pol = read("url-policy.json");
  const byId = Object.fromEntries(data.docs.map((d) => [d.id, d]));
  const before = { "DOC-017": ["HUST-002", "PENDING", "DOWNLOAD_FAILED"], "HUST-026": ["HUST-026", "REJECTED", "CONTENT_VERIFIED"] };
  for (const id of ["DOC-017", "DOC-020", "DOC-025", "HUST-026"]) {
    assert.equal(byId[id].url, null, id);
    assert.equal(pol.entries[id].decision, "WITHHOLD", id);
    assert.ok(pol.mustWithhold.includes(id), id);
    assert.ok(!("sha256" in pol.entries[id]), id);
    if (before[id]) assert.deepEqual([byId[id].pid, byId[id].adm, byId[id].ver], before[id], id);
  }
  // Kept, and not promoted: NOT_VERIFIED stays as the audit wrote it.
  for (const id of ["DOC-016", "V21-016", "V21-018"]) {
    assert.equal(typeof byId[id].url, "string", id);
    assert.equal(pol.entries[id].decision, "ALLOW", id);
    assert.equal(pol.entries[id].audit.status, "NOT_VERIFIED", id);
    assert.ok(pol.entries[id].audit.reason.length > 0, id);
  }
  const allowed = Object.values(pol.entries).filter((e) => e.decision === "ALLOW").length;
  assert.equal(allowed, 57);
  assert.equal(data.docs.filter((d) => d.url).length, 57);
  // Year as printed in the source, nothing corrected, status unchanged.
  assert.equal(overlay.admin.anomaly.rows[0][2], "trước 17h00 ngày 10.04.2025 (Thứ Sáu)");
  assert.equal(overlay.admin.anomaly.rows[1][2], "trước 24h00 ngày 12.04.2026");
  assert.equal(overlay.admin.anomaly.rows[2][2], "no later than 15th of April, 2026");
  assert.ok(!JSON.stringify(overlay).includes("10.04.2026"));
  assert.ok(overlay.admin.anomaly.tags.includes("CONFLICT_CANDIDATE"));
  assert.equal(data.issues.find((i) => i.id === "ISS-002").status, "CONFLICT_CANDIDATE");
});

test("the candidate snapshot passes, and its hashes match the manifest", () => {
  const manifest = read("SNAPSHOT_MANIFEST.json");
  for (const [name, expected] of Object.entries(manifest.files)) {
    assert.equal(sha256(fs.readFileSync(path.join(CONTENT, name))), expected, name);
  }
  const data = read("data.json");
  assert.deepEqual(validateSnapshot({ data, overlay: read("overlay.json"), schema, policy: read("url-policy.json"), sha256 }), []);
  assert.equal(manifest.status, "CANDIDATE");
  // Identity, status and provenance of the withheld sources and their V21 alternatives stay apart.
  const byId = Object.fromEntries(data.docs.map((d) => [d.id, d]));
  for (const id of ["DOC-023", "DOC-024"]) {
    assert.equal(byId[id].url, null);
    assert.equal(byId[id].ver, "DOWNLOAD_FAILED");
    assert.equal(byId[id].adm, "PENDING");
  }
  for (const id of ["V21-008", "V21-019"]) {
    assert.equal(byId[id].ver, "CONTENT_VERIFIED");
    assert.equal(byId[id].adm, "ADMITTED");
  }
});

test("public snapshot audit: projected free-text does not contain recognized phone contacts", () => {
  const data = read("data.json");
  const projected = projectSnapshot({
    data, overlay: read("overlay.json"), schema, audience: "learner",
  });
  const checkString = (value, path = "snapshot") => {
    if (typeof value === "string") {
      if (/^https?:\/\//.test(value)) return; // URLs have independent admission policy.
      assert.doesNotMatch(value, /(?<![\w])(?:\+84|0)[\s.\-]?(?:[35789](?:[\s.\-]?\d){8}|2(?:[\s.\-]?\d){8,10})(?![\w])/, path);
      assert.doesNotMatch(value, /(?<![\w])\+(?:[1-9]\d{0,2})[\s.()\-]*(?:\d[\s.()\-]*){7,12}(?![\w])/, path);
    } else if (Array.isArray(value)) value.forEach((v, i) => checkString(v, path + "[" + i + "]"));
    else if (value && typeof value === "object") {
      Object.entries(value).forEach(([k, v]) => checkString(v, path + "." + k));
    }
  };
  checkString(projected);
});
