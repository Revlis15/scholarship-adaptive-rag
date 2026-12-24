// D2 UAT: how a citation reads in the source panel. Presentation only: the API's excerpt, labels and
// locators are unchanged and stay available under "Chi tiết kỹ thuật"; nothing is added to the
// source text, only machine values (page-data IDs, millisecond timestamps) and redaction markers
// are removed or put in plain words.
import { locatorText } from "./ask-client.mjs";

// A source ID ("HUC-001", "H26-A-7FC272793098", "RC1-SUP-20261114-001"): never a title.
const CODE = /^(?=.*\d)[A-Z0-9]+(?:-[A-Z0-9]+)+$/;
// 12+ digits standing alone: a page-data ID or a millisecond timestamp, never prose.
const MACHINE_NUMBER = /(^|[\s(])\d{12,}(?=$|[\s),.;])/g;

/**
 * The document title to show: the known name, else the API label unless it is only a code, else the
 * verified host of the document. A code is never shown as a title.
 * @param {{ source_label: string, source?: { host?: string | null } | null, anchor?: { source_variant_id?: string } }} c
 * @param {Record<string, { title?: string }>} titles
 */
export function citationTitle(c, titles = {}) {
  const label = typeof c?.source_label === "string" ? c.source_label.trim() : "";
  const known = titles[c?.anchor?.source_variant_id ?? ""]?.title ?? titles[label]?.title;
  if (known) return known;
  if (label && !CODE.test(label)) return label;
  return c?.source?.host ? "Tài liệu trên " + c.source.host : "Tài liệu nguồn chưa có tên hiển thị";
}

/** The excerpt without machine values; redaction markers in words. "" when nothing readable is left. */
export function readableExcerpt(text) {
  if (typeof text !== "string") return "";
  const out = text
    .replace(MACHINE_NUMBER, "$1")
    .replace(/\[REDACTED_URLS?\]/g, "[liên kết đã ẩn]")
    .replace(/\[REDACTED_[A-Z_]+\]/g, "[thông tin đã ẩn]")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/\n\s*\n+/g, "\n")
    .trim();
  return (out.match(/\p{L}/gu) ?? []).length >= 12 ? out : "";
}

const isPath = (s) => typeof s === "string" && (s.startsWith("/") || s.startsWith("__NEXT_DATA__") || s.startsWith("$."));

/** Where in the document, in plain words: PDF pages, or "trang web" for HTML element paths. */
export function locationSummary(refs) {
  if (!Array.isArray(refs) || !refs.length) return "Chưa xác định vị trí";
  const pages = new Set(), kinds = new Set();
  for (const r of refs) {
    const ref = r?.kind === "gold_sanitized" ? r.locator : null;
    if (r?.kind === "pdf" && r.page) pages.add(r.page);
    else if (ref && typeof ref === "object" && ref.page) pages.add(ref.page);
    else if (r?.kind === "html" || isPath(ref)) kinds.add(typeof ref === "string" && ref.startsWith("__NEXT_DATA__") ? "data" : "web");
    else kinds.add("other");
  }
  const parts = [];
  if (pages.size) parts.push("Trang " + [...pages].sort((a, b) => a - b).join(", "));
  if (kinds.has("web") || kinds.has("data")) parts.push("Nội dung trang web" + (kinds.has("data") ? " (gồm dữ liệu kỹ thuật của trang)" : ""));
  if (kinds.has("other") && !parts.length) parts.push("Vị trí trong tài liệu");
  return parts.join(" · ") + (refs.length > 1 ? ` · ${refs.length} vị trí` : "");
}

/** The exact locators, for the collapsed technical details (audit). */
export function technicalLocators(refs) {
  return Array.isArray(refs) ? refs.map((r) => (r?.kind === "gold_sanitized" && typeof r.locator === "string" ? r.locator : locatorText(r))) : [];
}

/** D2 UAT-2: the facts the cited sources state verbatim (API support), or null when not reported. */
export function supportedFacts(citations) {
  if (!Array.isArray(citations) || !citations.length || !citations.every((c) => c?.support && Array.isArray(c.support.facts))) return null;
  return [...new Set(citations.flatMap((c) => c.support.facts))];
}

const INLINE = /\[E\d+\]/;
/** Plain notes on how the answer's sources are attached (no notes for an answer the model marked). */
export function citationNotes(answer, citations) {
  if (!Array.isArray(citations) || !citations.length || typeof answer !== "string") return [];
  const notes = [];
  if (citations.some((c) => c?.support?.bound_by_server)) notes.push("Nhãn nguồn trong câu trả lời do hệ thống gắn: chỉ ở câu có ngày hoặc số khớp nguyên văn với đoạn nguồn mà mô hình đã dẫn.");
  if (!INLINE.test(answer)) notes.push("Câu trả lời không gắn nguồn cho từng ý; các tài liệu bên dưới được dẫn cho toàn bộ câu trả lời.");
  else if (citations.some((c) => c?.support?.bound_by_server) && answer.split(/(?<=[.!?])\s+/).some((s) => s.trim() && !INLINE.test(s))) notes.push("Câu không có nhãn nguồn là câu chưa khớp nguyên văn với nguồn nào; hãy đối chiếu tài liệu bên dưới.");
  return notes;
}

const dateWords = (f) => (/^\d{4}-/.test(f) ? f.split("-").reverse().join("/") : /^--/.test(f) ? f.slice(2).split("-").reverse().join("/") : f);
/** One line for the panel: which of the answer's facts this excerpt's source states. */
export function supportLine(c) {
  const s = c?.support;
  if (!s || !Array.isArray(s.facts)) return null;
  return s.facts.length
    ? "Nguồn này ghi nguyên văn: " + s.facts.map(dateWords).join(", ") + "."
    : "Nguồn này không ghi nguyên văn ngày hoặc số nào của câu trả lời.";
}

const LABEL = /\[(E\d+)\]/g;
/**
 * B07: what the reader sees instead of the API's labels. Numbers run 1, 2, 3 in the order the answer
 * cites them (sources it never cites come last), and passages of one document form one entry. The
 * API label stays the key everywhere (URL, panel, stored history), so the mapping cannot drift.
 * @param {string | null} answer
 * @param {{ label: string, anchor: { source_variant_id: string } }[]} citations
 */
export function numberCitations(answer, citations) {
  const known = new Map(citations.map((c) => [c.label, c]));
  const order = [...new Set([...(answer ?? "").matchAll(LABEL)].map((m) => m[1]).filter((l) => known.has(l)).concat([...known.keys()]))];
  const numbers = new Map(order.map((label, i) => [label, i + 1]));
  const documents = new Map();
  for (const label of order) {
    const id = known.get(label).anchor.source_variant_id;
    if (!documents.has(id)) documents.set(id, []);
    documents.get(id).push(label);
  }
  return { order, numbers, documents: [...documents].map(([id, labels]) => ({ id, labels, first: known.get(labels[0]) })) };
}

/**
 * One row per document for the source list. Two sources of one announcement keep their own IDs and
 * numbers; the later row says which number it repeats (`same`). Only a known name is compared: the
 * fallback "Tài liệu trên …" names a site, not a document.
 */
export function sourceRows({ numbers, documents }, titles) {
  const seen = new Map();
  return documents.map(({ id, labels, first }) => {
    const nums = labels.map((l) => numbers.get(l)), title = citationTitle(first, titles);
    const same = seen.get(title) ?? null;
    if (titles[id]?.title === title && same === null) seen.set(title, nums[0]);
    return { id, labels, first, nums, title, same };
  });
}

/** The answer as copied: the same numbers as on the page, and with `titles` its list of sources. */
export function copyText(answer, citations, titles = null) {
  const { numbers, documents } = numberCitations(answer, citations);
  const text = (answer ?? "").replace(LABEL, (all, label) => (numbers.has(label) ? `[${numbers.get(label)}]` : all));
  if (!titles || !documents.length) return text;
  return text + "\n\nNguồn:\n" + documents.map(({ labels, first }) =>
    `[${labels.map((l) => numbers.get(l)).join(", ")}] ${citationTitle(first, titles)}` + (first.source?.url ? " – " + first.source.url : "")).join("\n");
}

/** B08: the excerpt cut at the answer's facts (as the API reports them), for highlighting. */
export function markFacts(excerpt, facts) {
  const forms = (facts ?? []).flatMap((f) => {
    const m = /^(?:(\d{4})|-)-(\d{2})-(\d{2})$/.exec(f);
    if (!m) return [f.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")];
    const [d, mo] = [`0?${Number(m[3])}`, `0?${Number(m[2])}`];
    return [m[1] ? `${d}[/.-]${mo}[/.-]${m[1]}|${m[1]}-${m[2]}-${m[3]}` : `${d}[/.-]${mo}`];
  });
  if (!forms.length) return [{ text: excerpt, hit: false }];
  return excerpt.split(new RegExp(`((?<![\\d.,/])(?:${forms.join("|")})(?![\\d/]|[.,]\\d))`)).map((text, i) => ({ text, hit: i % 2 === 1 })).filter((p) => p.text);
}
