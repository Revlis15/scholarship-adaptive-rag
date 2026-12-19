// V12-SEC-01: what anonymous visitors may receive is decided by a publication manifest, not by
// admission or link verification. Three separate states:
//   ADMITTED         the source entered the data process (data.json `adm`), unchanged here;
//   VERIFIED         the link audit status (url-policy.json), unchanged here;
//   publication      this manifest: which programmes, cycles and source records, and which of their
//                    fields, reach the public projection. Fail-closed: nothing is public unless
//                    listed, and a deployment refuses a manifest the owner has not approved.
// The manifest is bound to one snapshot (version + digest) and is checked byte-free here, against
// the snapshot it is given; the build gate (scripts/check-r3-metadata.mjs) runs the same checks.

export const PUBLICATION_FORMAT = "scholarlens-public-publication/1";
export const PUBLICATION_STATUSES = Object.freeze(["PENDING_OWNER_PUBLICATION_APPROVAL", "OWNER_APPROVED"]);
export const APPROVED = "OWNER_APPROVED";

/** Fields that may ever be listed for publication, per entity. Anything else is refused. */
export const PUBLISHABLE_FIELDS = Object.freeze({
  programmes: ["id", "name", "country", "level", "type", "mono", "cycles", "nHust", "nReg", "nPartner"],
  cycles: ["id", "pid", "label", "kind", "pub"],
  docs: ["id", "pid", "title", "issuer", "type", "cycle", "pub", "eff", "fmt", "pages", "adm", "tier", "url", "ver", "sha", "linkAudit"],
  overlay: ["defaultSource", "learnerStripSnapshot", "policyNote", "eligibilityPolicyNote", "conflictResolvedNote", "checklistOverrides"],
});
/** Required in every published record. */
const KEY_FIELDS = { programmes: ["id", "name", "cycles"], cycles: ["id", "pid", "label"], docs: ["id", "pid", "title"] };

const isRecord = (v) => typeof v === "object" && v !== null && !Array.isArray(v);
const strList = (v) => Array.isArray(v) && v.every((x) => typeof x === "string" && x.length > 0);
const filled = (v) => typeof v === "string" && v.trim().length > 0 && !/PENDING/i.test(v);

/**
 * Problems of a publication manifest against the snapshot it claims to cover. Empty means valid.
 * Messages hold IDs and field names only.
 * @param {any} pub the manifest
 * @param {{ snapshotVersion: string, snapshotSha256: string }} snapshotManifest
 * @param {{ programmes: any[], cycles: any[], docs: any[] }} data the exported data.json
 */
export function validatePublication(pub, snapshotManifest, data) {
  const p = [];
  if (!isRecord(pub)) return ["publication: not an object"];
  if (pub.format !== PUBLICATION_FORMAT) p.push("publication: unknown format");
  if (!PUBLICATION_STATUSES.includes(pub.status)) p.push("publication: unknown status");
  if (pub.snapshotVersion !== snapshotManifest.snapshotVersion) p.push("publication: snapshotVersion does not match the snapshot");
  if (pub.snapshotSha256 !== snapshotManifest.snapshotSha256) p.push("publication: snapshotSha256 does not match the snapshot");
  if (pub.status === APPROVED && !(filled(pub.approvedBy) && /^\d{4}-\d{2}-\d{2}$/.test(pub.approvedOn ?? "") && filled(pub.decisionSource))) {
    p.push("publication: OWNER_APPROVED needs approvedBy, approvedOn (YYYY-MM-DD) and decisionSource");
  }
  if (pub.status !== APPROVED && (pub.approvedBy || pub.approvedOn)) p.push("publication: approval fields set on a manifest that is not approved");
  if (!isRecord(pub.fields)) return [...p, "publication: fields missing"];
  for (const kind of Object.keys(PUBLISHABLE_FIELDS)) {
    const list = pub.fields[kind];
    if (!strList(list)) { p.push(`publication: fields.${kind} must be a list`); continue; }
    if (new Set(list).size !== list.length) p.push(`publication: fields.${kind} has duplicates`);
    for (const f of list) if (!PUBLISHABLE_FIELDS[kind].includes(f)) p.push(`publication: fields.${kind}.${f} is not publishable`);
    for (const f of KEY_FIELDS[kind] ?? []) if (!list.includes(f)) p.push(`publication: fields.${kind} must include ${f}`);
  }
  for (const kind of ["programmes", "cycles", "docs"]) {
    if (!strList(pub[kind])) { p.push(`publication: ${kind} must be a list of IDs`); continue; }
    if (new Set(pub[kind]).size !== pub[kind].length) p.push(`publication: ${kind} has duplicate IDs`);
  }
  if (p.length) return p;
  const progs = new Map((data?.programmes ?? []).map((x) => [x.id, x]));
  const cycles = new Map((data?.cycles ?? []).map((x) => [x.id, x]));
  const docs = new Map((data?.docs ?? []).map((x) => [x.id, x]));
  const pubProgs = new Set(pub.programmes);
  for (const id of pub.programmes) if (!progs.has(id)) p.push(`publication: programme ${id} is not in the snapshot`);
  for (const id of pub.cycles) {
    const c = cycles.get(id);
    if (!c) p.push(`publication: cycle ${id} is not in the snapshot`);
    else if (!pubProgs.has(c.pid)) p.push(`publication: cycle ${id} belongs to an unpublished programme`);
  }
  for (const id of pub.docs) {
    const d = docs.get(id);
    if (!d) { p.push(`publication: source ${id} is not in the snapshot`); continue; }
    // Publication never widens admission: a PENDING or REJECTED record cannot be listed.
    if (d.adm !== "ADMITTED") p.push(`publication: source ${id} is ${d.adm}, not ADMITTED`);
    if (progs.has(d.pid) && !pubProgs.has(d.pid)) p.push(`publication: source ${id} belongs to an unpublished programme`);
  }
  return p;
}

const pick = (obj, fields, all) => Object.fromEntries(all.map((f) => [f, fields.includes(f) && Object.hasOwn(obj, f) ? obj[f] : null]));

/**
 * The public projection: built only from what the manifest lists, from the learner projection.
 * Records not listed are absent; fields not listed are null (the shape stays the same for the UI).
 * A source link needs, on top of being published: the url field listed, ADMITTED, and a VERIFIED
 * link audit (withheld links are already null in data.json). Returns a new object.
 */
export function publicProjection(snapshot, pub) {
  if (snapshot.admin !== null && snapshot.admin !== undefined) throw new Error("public projection needs the learner projection");
  if (!isRecord(pub) || !isRecord(pub.fields)) throw new Error("publication manifest missing");
  const F = pub.fields;
  const progIds = new Set(pub.programmes.filter((id) => snapshot.programmes.some((x) => x.id === id)));
  const cycleIds = new Set(pub.cycles.filter((id) => snapshot.cycles.some((c) => c.id === id && progIds.has(c.pid))));
  const isProgramme = new Set(snapshot.programmes.map((x) => x.id));
  const docIds = new Set(pub.docs.filter((id) => {
    const d = snapshot.docs.find((x) => x.id === id);
    return d && d.adm === "ADMITTED" && (!isProgramme.has(d.pid) || progIds.has(d.pid));
  }));

  const docs = snapshot.docs.filter((d) => docIds.has(d.id)).map((d) => {
    const out = pick(d, F.docs, PUBLISHABLE_FIELDS.docs);
    const link = F.docs.includes("url") && d.url !== null && d.adm === "ADMITTED" && d.linkAudit?.status === "VERIFIED";
    out.url = link ? d.url : null;
    if (!link) out.linkAudit = null;
    return out;
  });
  const tierCount = (pid, tier) => docs.filter((d) => d.pid === pid && d.tier === tier).length;
  const programmes = snapshot.programmes.filter((x) => progIds.has(x.id)).map((x) => {
    const out = pick(x, F.programmes, PUBLISHABLE_FIELDS.programmes);
    out.cycles = x.cycles.filter((c) => cycleIds.has(c));
    // Counts describe the published sources only; unpublished ones are not even counted.
    if (F.programmes.includes("nHust")) out.nHust = tierCount(x.id, "hust");
    if (F.programmes.includes("nReg")) out.nReg = tierCount(x.id, "reg");
    if (F.programmes.includes("nPartner")) out.nPartner = tierCount(x.id, "partner");
    return out;
  });
  const cycles = snapshot.cycles.filter((c) => cycleIds.has(c.id)).map((c) => pick(c, F.cycles, PUBLISHABLE_FIELDS.cycles));

  const subcalls = Object.fromEntries(Object.entries(snapshot.subcalls).filter(([cid]) => cycleIds.has(cid)));
  const rows = new Set([...cycleIds, ...Object.values(subcalls).flat().map((s) => s.row)]);
  const coverage = {};
  for (const [row, cells] of Object.entries(snapshot.coverage)) {
    if (!rows.has(row)) continue;
    coverage[row] = Object.fromEntries(Object.entries(cells).map(([cat, cell]) => {
      const refs = cell.refs.filter((r) => docIds.has(r.src)).map((r) => ({ ...r }));
      // A pointer to an unpublished source is dropped; a cell left without pointers says nothing.
      const st = (cell.st === "SOURCED" || cell.st === "PARTIAL") && cell.refs.length && !refs.length ? "UNKNOWN" : cell.st;
      return [cat, { st, refs }];
    }));
  }
  const doc026 = Object.fromEntries(Object.entries(snapshot.doc026).filter(([, r]) => docIds.has(r.src)).map(([k, r]) => [k, { ...r }]));
  const supersedes = snapshot.supersedes.filter((s) => docIds.has(s.a) && docIds.has(s.b));

  const ui = pick(snapshot.ui, F.overlay, PUBLISHABLE_FIELDS.overlay);
  if (ui.checklistOverrides) {
    ui.checklistOverrides = Object.fromEntries(Object.entries(ui.checklistOverrides)
      .filter(([cid]) => cycleIds.has(cid))
      .map(([cid, items]) => [cid, items.filter((it) => docIds.has(it.src))]));
  } else ui.checklistOverrides = {};
  if (!docIds.has(ui.defaultSource)) ui.defaultSource = docs[0]?.id ?? null;

  const tabs = { exchange: 0, degree: 0, research: 0 };
  for (const x of programmes) if (Object.hasOwn(tabs, x.type)) tabs[x.type] += 1;
  const counts = {
    programmes: programmes.length, cycles: cycles.length, rows: Object.keys(coverage).length,
    docs: docs.length, admitted: docs.length, pending: 0, rejected: 0,
    tHust: docs.filter((d) => d.tier === "hust").length, tReg: docs.filter((d) => d.tier === "reg").length, tPartner: docs.filter((d) => d.tier === "partner").length,
    tabs,
  };
  // Issues (conflict candidates) are internal QA: never public.
  return { programmes, cycles, docs, coverage, subcalls, doc026, issues: [], supersedes, counts, typeLabel: { ...snapshot.typeLabel }, ui, admin: null };
}

/**
 * The publication gate as one pure decision (lib/r3/snapshot.ts applies it to the bundled
 * manifest): an invalid manifest is never served; a valid one that is not OWNER_APPROVED is not
 * served by a server that enforces approval. Pure, so tests can drive it with fixtures.
 * @returns {{ ok: true } | { ok: false, reason: "INVALID" | "NOT_APPROVED" }}
 */
export function publicationDecision(pub, snapshotManifest, data, env = process.env) {
  if (validatePublication(pub, snapshotManifest, data).length) return { ok: false, reason: "INVALID" };
  if (pub.status !== APPROVED && publicationEnforced(env)) return { ok: false, reason: "NOT_APPROVED" };
  return { ok: true };
}

/** A server that must not serve an unapproved publication: Netlify (SITE_ID, reserved at runtime;
 *  NETLIFY/CONTEXT at build), Cloud Run (K_SERVICE), or an explicit opt-in. */
export function publicationEnforced(env = process.env) {
  return Boolean(env.SITE_ID || env.NETLIFY || env.CONTEXT || env.K_SERVICE || env.SARAG_REQUIRE_PUBLICATION_APPROVAL === "1");
}
