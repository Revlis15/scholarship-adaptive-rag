// The HUST metadata boundary: strict schema, per-source URL policy and audience projection.
// schema.json lists every field that may exist. A field that is not listed is an export error or
// a validation error, and is never copied into a page payload.
import { publicLink } from "./safe-url.mjs";

/** Text that must only ever appear in a reviewed `url` field. */
const LINK_OR_CONTACT = /:\/\/|\bwww\.|@|sharepoint\.com|1drv\.ms/i;
// Public metadata must not silently carry unapproved telephone contacts in free text.
// Restrict detection to phone-shaped values (not arbitrary long numbers/years).
const PHONE_CONTACT = /(?<![\w])(?:\+84|0)[\s.\-]?(?:[35789](?:[\s.\-]?\d){8}|2(?:[\s.\-]?\d){8,10})(?![\w])|(?<![\w])\+(?:[1-9]\d{0,2})[\s.()\-]*(?:\d[\s.()\-]*){7,12}(?![\w])/;

const SCALARS = {
  string: (v) => typeof v === "string",
  int: (v) => Number.isInteger(v),
  bool: (v) => typeof v === "boolean",
  url: (v) => typeof v === "string",
};
const isRecord = (v) => typeof v === "object" && v !== null && !Array.isArray(v);

function resolve(node, schema) {
  return node.$ref ? schema.definitions[node.$ref] : node;
}

function walkValidate(value, rawNode, schema, path, problems) {
  const node = resolve(rawNode, schema);
  if (value === null && node.nullable) return;
  if (node.type === "object") {
    if (!isRecord(value)) { problems.push(`${path}: expected object`); return; }
    for (const key of Object.keys(value)) {
      if (!Object.hasOwn(node.fields, key)) problems.push(`${path}.${key}: field not in schema`);
    }
    for (const [key, child] of Object.entries(node.fields)) {
      if (Object.hasOwn(value, key)) walkValidate(value[key], child, schema, `${path}.${key}`, problems);
      else if (!resolve(child, schema).optional) problems.push(`${path}.${key}: missing`);
    }
  } else if (node.type === "array") {
    if (!Array.isArray(value)) { problems.push(`${path}: expected array`); return; }
    value.forEach((item, i) => walkValidate(item, node.items, schema, `${path}[${i}]`, problems));
  } else if (node.type === "map") {
    if (!isRecord(value)) { problems.push(`${path}: expected object`); return; }
    for (const key of Object.keys(value)) walkValidate(value[key], node.values, schema, `${path}.${key}`, problems);
  } else if (!SCALARS[node.type]?.(value)) {
    problems.push(`${path}: expected ${node.type}${node.nullable ? " or null" : ""}`);
  } else if (node.type === "string" && (LINK_OR_CONTACT.test(value) || PHONE_CONTACT.test(value))) {
    problems.push(`${path}: link or contact text outside a reviewed url field`);
  }
}

const LINK_AUDIT_STATUS = new Set(["VERIFIED", "NOT_VERIFIED"]);

/** The only form of a link's audit status that reaches a page. The policy's free-text reason stays out. */
export function linkAuditOf(entry) {
  const audit = entry?.audit;
  return audit ? { status: audit.status, date: audit.date, reasonCode: audit.reasonCode ?? null } : null;
}

/** A URL may be present only for a source ID the policy allows, with the exact reviewed bytes. */
export function checkUrlPolicy(docs, policy, sha256) {
  const problems = [];
  const seen = new Set();
  for (const doc of docs) {
    seen.add(doc.id);
    const entry = Object.hasOwn(policy.entries, doc.id) ? policy.entries[doc.id] : null;
    if (doc.url === null) {
      if (entry?.decision === "ALLOW") problems.push(`docs/${doc.id}: policy allows a URL but the record has none`);
      if ((doc.linkAudit ?? null) !== null) problems.push(`docs/${doc.id}: link audit status without a link`);
      continue;
    }
    if (typeof doc.url !== "string") continue; // the schema check reports the wrong type
    if (!entry) problems.push(`docs/${doc.id}: URL has no policy entry`);
    else if (entry.decision !== "ALLOW") problems.push(`docs/${doc.id}: URL is withheld by policy but present`);
    else if (entry.sha256 !== sha256(doc.url)) problems.push(`docs/${doc.id}: URL differs from the reviewed one`);
    else if (!publicLink(doc.url)) problems.push(`docs/${doc.id}: URL fails the runtime link filter`);
    else if (!LINK_AUDIT_STATUS.has(entry.audit?.status)) problems.push(`docs/${doc.id}: allowed URL has no audit status in the policy`);
    else if (JSON.stringify(doc.linkAudit ?? null) !== JSON.stringify(linkAuditOf(entry))) problems.push(`docs/${doc.id}: link audit status differs from the policy`);
  }
  for (const id of Object.keys(policy.entries)) {
    if (!seen.has(id)) problems.push(`policy/${id}: source is not in the snapshot`);
  }
  for (const id of policy.mustWithhold) {
    if (policy.entries[id]?.decision !== "WITHHOLD") problems.push(`policy/${id}: must be WITHHOLD`);
  }
  return problems;
}

/** All problems of a data/overlay pair. Empty means valid; messages hold IDs and paths, never values. */
export function validateSnapshot({ data, overlay, schema, policy, sha256 }) {
  const problems = [];
  walkValidate(data, schema.data, schema, "data", problems);
  walkValidate(overlay, schema.overlay, schema, "overlay", problems);
  if (Array.isArray(data?.docs) && data.docs.every(isRecord)) problems.push(...checkUrlPolicy(data.docs, policy, sha256));
  return problems;
}

/** Copies only schema fields. `mapUrl` runs on every url field. */
function project(value, rawNode, schema, audience, mapUrl) {
  const node = resolve(rawNode, schema);
  if (node.audience === "admin" && audience !== "admin") return node.learnerValue;
  if (value === null || value === undefined) return value;
  if (node.type === "object") {
    const out = {};
    for (const [key, child] of Object.entries(node.fields)) {
      if (Object.hasOwn(value, key)) out[key] = project(value[key], child, schema, audience, mapUrl);
    }
    return out;
  }
  if (node.type === "array") return value.map((item) => project(item, node.items, schema, audience, mapUrl));
  if (node.type === "map") {
    return Object.fromEntries(Object.keys(value).map((key) => [key, project(value[key], node.values, schema, audience, mapUrl)]));
  }
  return node.type === "url" ? mapUrl(value) : value;
}

/** The page payload for one audience. New fields cannot pass: there is no spread of source data here. */
export function projectSnapshot({ data, overlay, schema, audience, mapUrl = publicLink }) {
  const d = project(data, schema.data, schema, audience, mapUrl);
  const { admin, ...ui } = project(overlay, schema.overlay, schema, audience, mapUrl);
  return { ...d, ui, admin };
}

/**
 * v1.2 public projection (docs/decisions/V1_2_PUBLIC_ACCESS_DECISION.md), applied after the learner
 * projection for every non-admin visitor, signed in or not. On top of the learner rules (admin-only
 * fields replaced, WITHHOLD URLs already null in data.json), a source link reaches the public only
 * when the source is ADMITTED and its link audit is VERIFIED. Other records keep their metadata
 * without a link. Returns a new object; the input is not changed.
 */
export function publicProjection(snapshot) {
  if (snapshot.admin !== null && snapshot.admin !== undefined) throw new Error("public projection needs the learner projection");
  const docs = snapshot.docs.map((d) => {
    const publicLink = d.url !== null && d.adm === "ADMITTED" && d.linkAudit?.status === "VERIFIED";
    return publicLink ? { ...d } : { ...d, url: null, linkAudit: null };
  });
  return { ...snapshot, docs };
}

function unknownFields(value, rawNode, schema, path, out) {
  const node = resolve(rawNode, schema);
  if (value === null || typeof value !== "object") return;
  if (node.type === "object" && isRecord(value)) {
    for (const key of Object.keys(value)) {
      const here = path ? `${path}.${key}` : key;
      if (Object.hasOwn(node.fields, key)) unknownFields(value[key], node.fields[key], schema, here, out);
      else out.set(here, (out.get(here) ?? 0) + 1);
    }
  } else if (node.type === "array" && Array.isArray(value)) {
    value.forEach((item) => unknownFields(item, node.items, schema, `${path}[]`, out));
  } else if (node.type === "map" && isRecord(value)) {
    for (const key of Object.keys(value)) unknownFields(value[key], node.values, schema, `${path}{}`, out);
  }
}

/**
 * The only way into data.json. Throws, naming IDs and paths only, on an undeclared field, a URL
 * without a policy entry, or a URL whose bytes differ from the reviewed ones.
 * @returns {{ data: any, delta: { urlsWithheld: {pointer: string, id: string}[], fieldsDropped: {field: string, records: number}[] } }}
 */
export function exportSnapshot({ source, overlay, schema, policy, sha256 }) {
  const found = new Map();
  unknownFields(source, schema.data, schema, "", found);
  const undeclared = [...found.keys()].filter((field) => !schema.droppedFromSource.includes(field));
  if (undeclared.length) throw new Error(`undeclared source fields: ${undeclared.join(", ")}`);

  const urlsWithheld = [];
  const data = project(source, schema.data, schema, "admin", (url) => url);
  data.docs.forEach((doc, i) => {
    if (doc.url !== null && policy.entries[doc.id]?.decision === "WITHHOLD") {
      doc.url = null;
      urlsWithheld.push({ pointer: `/docs/${i}/url`, id: doc.id });
    }
    doc.linkAudit = doc.url === null ? null : linkAuditOf(policy.entries[doc.id]);
  });
  const problems = validateSnapshot({ data, overlay, schema, policy, sha256 });
  if (problems.length) throw new Error(`export refused:\n${problems.join("\n")}`);
  return {
    data,
    delta: {
      urlsWithheld,
      fieldsDropped: [...found.entries()].map(([field, records]) => ({ field, records })),
    },
  };
}
