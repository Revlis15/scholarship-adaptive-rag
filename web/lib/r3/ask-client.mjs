// Browser side of the /api/ask BFF. Sends only the question and classifies every outcome so an
// operational failure can never be shown as ABSTAIN and an unlabelled or malformed answer is
// never rendered. The shapes follow src/sarag/app/http.py (_public) and
// src/sarag/domain/answer/models.py (CitationView, CitationAnchor, TypedLocator).
const ACTIONS = new Set(["ANSWER", "ABSTAIN", "CLARIFY"]);
const REQUIRED_LABELS = ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"];

/** Splits answer text around inline citations; odd indexes are the `[E1]` parts. */
export const INLINE_CITATION = /(\[E\d+\])/g;

const isRecord = (v) => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v) => typeof v === "string" && v.length > 0;
const count = (v) => Number.isInteger(v) && v > 0;
const coord = (v) => typeof v === "number" && Number.isFinite(v) && v >= 0;
const exactKeys = (o, keys) => {
  const present = Object.keys(o);
  return present.length === keys.length && keys.every((k) => Object.hasOwn(o, k));
};

function validBbox(b) {
  return isRecord(b) && exactKeys(b, ["x0", "top", "x1", "bottom"]) &&
    coord(b.x0) && coord(b.top) && coord(b.x1) && coord(b.bottom) && b.x0 <= b.x1 && b.top <= b.bottom;
}

const index = (v) => Number.isSafeInteger(v) && v >= 0;
const hexDigest = (v) => typeof v === "string" && /^[0-9a-f]{64}$/.test(v);
const goldId = (v) => typeof v === "string" && /^[A-Za-z0-9][A-Za-z0-9_:-]{0,199}$/.test(v);
const optional = (v, check) => v === undefined || v === null || check(v);
const knownKeys = (o, allowed) => Object.keys(o).every((key) => allowed.includes(key));
const sameValue = (a, b) => {
  if (a === b) return true;
  if (Array.isArray(a)) return Array.isArray(b) && a.length === b.length && a.every((v, i) => sameValue(v, b[i]));
  return isRecord(a) && isRecord(b) && exactKeys(b, Object.keys(a)) &&
    Object.keys(a).every((key) => sameValue(a[key], b[key]));
};

function goldBox(b) {
  return Array.isArray(b) ? b.length === 4 && b.every(coord) && b[0] <= b[2] && b[1] <= b[3] : validBbox(b);
}

const physicalGold = /^physical page ([1-9][0-9]*) bbox ([0-9]+(?:\.[0-9]+)?),([0-9]+(?:\.[0-9]+)?),([0-9]+(?:\.[0-9]+)?),([0-9]+(?:\.[0-9]+)?)$/;

function goldLocation(loc) {
  if (typeof loc === "string" && loc.length <= 2048) {
    const physical = physicalGold.exec(loc);
    if (physical) return count(Number(physical[1])) && goldBox(physical.slice(2).map(Number));
    return /^(?:\/[A-Za-z0-9_:/@.()\[\]*-]+|ScholarshipInfo\.Content#\/[A-Za-z0-9_:/@.()\[\]*-]+|(?:\$\.ScholarshipInfo|__NEXT_DATA__\.props\.pageProps)(?:\.[A-Za-z][A-Za-z0-9_]*)+|field:[A-Za-z][A-Za-z0-9_/-]*\/paragraph:[1-9][0-9]*)$/.test(loc);
  }
  return isRecord(loc) && knownKeys(loc, ["kind", "page", "bbox", "unit", "table", "row", "column"]) &&
    count(loc.page) && (loc.bbox === null ? index(loc.row) && index(loc.column) : goldBox(loc.bbox)) &&
    optional(loc.kind, (v) => v === "pdf") &&
    optional(loc.unit, (v) => v === "pdf_points" || v === "native_image_pixels") &&
    optional(loc.row, index) && optional(loc.column, index) &&
    optional(loc.table, (v) => count(v) || typeof v === "string" && new RegExp(`^p${loc.page}-t[0-9]+$`).test(v));
}

function goldCell(cell) {
  const span = (x) => count(x) || typeof x === "string" && /^[1-9][0-9]*$/.test(x);
  return isRecord(cell) && knownKeys(cell, ["locator", "row", "column", "rowspan", "colspan"]) &&
    goldLocation(cell.locator) && optional(cell.row, index) && optional(cell.column, index) &&
    optional(cell.rowspan, span) && optional(cell.colspan, span) &&
    (!isRecord(cell.locator) || ((cell.row ?? null) === (cell.locator.row ?? null) &&
      (cell.column ?? null) === (cell.locator.column ?? null)));
}

function goldBlockGeometry(loc) {
  if (loc.page == null && loc.bbox == null) return true;
  if (!count(loc.page) || !Array.isArray(loc.bbox) || !goldBox(loc.bbox)) return false;
  const original = loc.locator;
  if (isRecord(original)) {
    const b = original.bbox;
    const box = Array.isArray(b) ? b : isRecord(b) ? [b.x0, b.top, b.x1, b.bottom] : null;
    return loc.page === original.page && sameValue(loc.bbox, box);
  }
  const rounded = physicalGold.exec(original);
  return !rounded || (loc.page === Number(rounded[1]) &&
    rounded.slice(2).every((coord, i) => Math.abs(Number(coord) - loc.bbox[i]) <= 0.0005000001));
}

function goldLocator(loc) {
  const id = loc.identity;
  return knownKeys(loc, ["kind", "identity", "block_ordinal", "locator", "page", "bbox", "cells"]) &&
    isRecord(id) && exactKeys(id, ["document_id", "edition", "sanitized_sha256", "snapshot_version", "configuration", "approval_digest"]) &&
    goldId(id.document_id) && text(id.edition) && id.edition.length <= 200 &&
    hexDigest(id.sanitized_sha256) && goldId(id.snapshot_version) && hexDigest(id.approval_digest) &&
    ["STRICT_VERIFIED", "EXTENDED_INTERNAL"].includes(id.configuration) &&
    index(loc.block_ordinal) && goldLocation(loc.locator) &&
    goldBlockGeometry(loc) &&
    optional(loc.cells, (cells) => Array.isArray(cells) && cells.every(goldCell));
}

function validLocator(loc) {
  if (!isRecord(loc)) return false;
  if (loc.kind === "pdf") return exactKeys(loc, ["kind", "page", "bbox"]) && count(loc.page) && validBbox(loc.bbox);
  if (loc.kind === "html") return exactKeys(loc, ["kind", "element_path", "capture_ref"]) && text(loc.element_path) && text(loc.capture_ref);
  if (loc.kind === "xlsx") return exactKeys(loc, ["kind", "sheet", "row", "col"]) && text(loc.sheet) && count(loc.row) && count(loc.col);
  if (loc.kind === "gold_sanitized") return goldLocator(loc);
  return false;
}

function validAnchor(a) {
  return isRecord(a) &&
    text(a.citation_id) && text(a.request_trace_id) && text(a.build_id) && text(a.chunk_id) &&
    text(a.source_variant_id) && text(a.issued_at) &&
    (a.scope_id === null || text(a.scope_id)) &&
    validLocator(a.locator);
}

/** PFR-03: public facts about the cited document; a link only as an https URL of a known kind. */
function validSource(s) {
  if (s === undefined || s === null) return true;
  if (!isRecord(s)) return false;
  if (!(s.published === null || (typeof s.published === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s.published)))) return false;
  if (s.url === null) return s.url_kind === null && s.host === null;
  let u;
  try { u = new URL(s.url); } catch { return false; }
  return u.protocol === "https:" && !u.username && !u.password && u.host === s.host &&
    (s.url_kind === "DIRECT" || s.url_kind === "LANDING_PAGE") &&
    (s.version_note === undefined || typeof s.version_note === "boolean");
}

/** D2 UAT-2: the answer's facts (dates "YYYY-MM-DD"/"--MM-DD", amounts) this source states verbatim. */
function validSupport(s) {
  if (s === undefined) return true;
  return isRecord(s) && exactKeys(s, ["facts", "bound_by_server"]) && typeof s.bound_by_server === "boolean" &&
    Array.isArray(s.facts) && s.facts.length <= 40 && s.facts.every((f) => typeof f === "string" && /^(\d{4}|-)-\d{2}-\d{2}$|^\d{3,11}$/.test(f));
}

function validCitation(c) {
  if (!(isRecord(c) && text(c.label) && typeof c.excerpt === "string" && text(c.source_label) &&
    Array.isArray(c.span_refs) && c.span_refs.every(validLocator) && validAnchor(c.anchor) && validSource(c.source) && validSupport(c.support))) return false;
  const primary = c.anchor.locator;
  if (primary.kind !== "gold_sanitized") return !c.span_refs.some((s) => s.kind === "gold_sanitized");
  return primary.identity.document_id === c.anchor.source_variant_id &&
    c.span_refs.every((s) => s.kind === "gold_sanitized" && sameValue(s.identity, primary.identity)) &&
    c.span_refs.some((s) => sameValue(s, primary));
}

const distinct = (values) => new Set(values).size === values.length;

function validLabels(labels, required) {
  return Array.isArray(labels) && labels.every(text) && distinct(labels) &&
    required.every((label) => labels.includes(label));
}

/** Every recognised inline citation must resolve. A citation need not appear inline. */
function inlineResolves(answer, citations) {
  const known = new Set(citations.map((c) => c.label));
  return (answer.match(INLINE_CITATION) ?? []).every((part) => known.has(part.slice(1, -1)));
}

/** The answer shape of the API (/api/v1/ask, and /api/v1/answer inside a chat response). */
export function validApiAnswer(d, required = REQUIRED_LABELS) {
  return isRecord(d) && validAnswer(d, required);
}

function validAnswer(d, required = REQUIRED_LABELS) {
  if (!ACTIONS.has(d.action) || !validLabels(d.labels, required)) return false;
  if (!(d.answer === null || typeof d.answer === "string")) return false;
  if (!(d.reason_code === null || text(d.reason_code))) return false;
  if (!text(d.trace_id) || !text(d.build_id) || !isRecord(d.diagnostics)) return false;
  if (!Array.isArray(d.citations) || !d.citations.every(validCitation)) return false;
  if (!distinct(d.citations.map((c) => c.label)) || !distinct(d.citations.map((c) => c.anchor.citation_id))) return false;
  if (d.action !== "ANSWER") return true;
  return typeof d.answer === "string" && d.answer.trim().length > 0 && d.citations.length > 0 && inlineResolves(d.answer, d.citations);
}

/**
 * @param {number} status
 * @param {unknown} body parsed JSON, or undefined when the body was not JSON
 * @param {string | null} [retryAfter]
 */
export function classifyResponse(status, body, retryAfter = null) {
  const data = /** @type {any} */ (body);
  if (data && typeof data === "object" && data.error && typeof data.error.code === "string") {
    return {
      kind: "error",
      code: data.error.code,
      message: typeof data.error.message === "string" ? data.error.message : "",
      traceId: typeof data.error.trace_id === "string" ? data.error.trace_id : null,
      status,
      retryAfter,
    };
  }
  if (status === 200 && isRecord(data) && validAnswer(data)) return { kind: "answer", answer: data };
  return {
    kind: "error",
    code: "BAD_RESPONSE",
    message: "unexpected response",
    traceId: null,
    status,
    retryAfter: null,
  };
}

/**
 * @param {string} query the question only: identity and scope are never sent
 * @param {typeof fetch} [fetchImpl]
 */
export async function askBackend(query, fetchImpl = fetch) {
  let response;
  try {
    response = await fetchImpl("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    });
  } catch {
    return {
      kind: "error",
      code: "NETWORK",
      message: "network error",
      traceId: null,
      status: 0,
      retryAfter: null,
    };
  }
  let body;
  try {
    body = await response.json();
  } catch {
    body = undefined;
  }
  return classifyResponse(response.status, body, response.headers.get("retry-after"));
}

const UNKNOWN_LOCATION = "không rõ";

/**
 * Never throws and never prints an object, whatever it is given.
 * @param {unknown} loc
 * @returns {string}
 */
export function locatorText(loc) {
  const l = /** @type {any} */ (loc);
  if (!isRecord(l)) return UNKNOWN_LOCATION;
  if (l.kind === "pdf" && count(l.page)) return `PDF trang ${l.page}`;
  if (l.kind === "html" && text(l.element_path)) return `HTML ${l.element_path}`;
  if (l.kind === "xlsx" && text(l.sheet) && count(l.row) && count(l.col)) return `XLSX ${l.sheet} hàng ${l.row} cột ${l.col}`;
  if (l.kind === "gold_sanitized" && goldLocator(l)) {
    const ref = l.locator;
    if (typeof ref === "string") return ref;
    const unit = ref.unit === "native_image_pixels" ? "ảnh" : "tài liệu";
    const cell = ref.row == null ? "" : ` · hàng ${ref.row}${ref.column == null ? "" : `, cột ${ref.column}`}`;
    return `Trang ${ref.page} · ${unit}${ref.table == null ? "" : ` · bảng ${ref.table}`}${cell}`;
  }
  return UNKNOWN_LOCATION;
}

/**
 * @param {unknown[]} locators
 * @returns {string}
 */
export function locatorsText(locators) {
  return locators.length ? locators.map(locatorText).join(", ") : UNKNOWN_LOCATION;
}
