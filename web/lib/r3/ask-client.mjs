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

function validLocator(loc) {
  if (!isRecord(loc)) return false;
  if (loc.kind === "pdf") return exactKeys(loc, ["kind", "page", "bbox"]) && count(loc.page) && validBbox(loc.bbox);
  if (loc.kind === "html") return exactKeys(loc, ["kind", "element_path", "capture_ref"]) && text(loc.element_path) && text(loc.capture_ref);
  if (loc.kind === "xlsx") return exactKeys(loc, ["kind", "sheet", "row", "col"]) && text(loc.sheet) && count(loc.row) && count(loc.col);
  return false;
}

function validAnchor(a) {
  return isRecord(a) &&
    text(a.citation_id) && text(a.request_trace_id) && text(a.build_id) && text(a.chunk_id) &&
    text(a.source_variant_id) && text(a.issued_at) &&
    (a.scope_id === null || text(a.scope_id)) &&
    validLocator(a.locator);
}

function validCitation(c) {
  return isRecord(c) && text(c.label) && typeof c.excerpt === "string" && text(c.source_label) &&
    Array.isArray(c.span_refs) && c.span_refs.every(validLocator) && validAnchor(c.anchor);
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
  return UNKNOWN_LOCATION;
}

/**
 * @param {unknown[]} locators
 * @returns {string}
 */
export function locatorsText(locators) {
  return locators.length ? locators.map(locatorText).join(", ") : UNKNOWN_LOCATION;
}
