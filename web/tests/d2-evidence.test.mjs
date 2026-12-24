// D2 UAT (19/12): the source panel shows a readable title, excerpt and location; the exact locators
// stay available under "Chi tiết kỹ thuật" (lib/r3/evidence.mjs, app/r3/Dialogs.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { citationNotes, citationTitle, locationSummary, readableExcerpt, supportedFacts, supportLine, technicalLocators } from "../lib/r3/evidence.mjs";
import { answerDeadline, deadlineLines } from "../lib/r3/deadline.mjs";
import { validApiAnswer } from "../lib/r3/ask-client.mjs";

const ID = { document_id: "HUST-003", document_version: "v1" };
const html = (locator) => ({ kind: "gold_sanitized", identity: ID, locator });

test("title: the catalogue title, else the API label unless it is only a document code", () => {
  const byDoc = { "HUST-003": { title: "Trao đổi sinh viên tại Đại học Porto" } };
  assert.equal(citationTitle({ source_label: "HUST-003", anchor: { source_variant_id: "HUST-003" } }, byDoc), "Trao đổi sinh viên tại Đại học Porto");
  assert.equal(citationTitle({ source_label: "Quy chế học bổng", anchor: { source_variant_id: "X-1" } }, byDoc), "Quy chế học bổng");
  // beta.4 B01: the neutral name changed, and longer codes (H26-…) count as codes too.
  assert.equal(citationTitle({ source_label: "DOC-021", anchor: { source_variant_id: "DOC-021" } }, {}), "Tài liệu nguồn chưa có tên hiển thị");
  assert.equal(citationTitle({ source_label: "HLK-019", anchor: { source_variant_id: "HLK-019" } }), "Tài liệu nguồn chưa có tên hiển thị");
});

test("excerpt: page-data IDs and millisecond timestamps go, redaction markers read as words, prose stays verbatim", () => {
  const raw = "4507026967232513 Trao đổi sinh viên tại Đại học Porto [MOBILE25] 1769158800000 1771606500000\n1788195600000 Hạn nộp hồ sơ: Ngày 20/2/2026. Xem [REDACTED_URLS]. [REDACTED_LABELLED_PERSON_DATA]";
  const out = readableExcerpt(raw);
  assert.ok(!/\d{12,}/.test(out), out);
  assert.ok(out.includes("Trao đổi sinh viên tại Đại học Porto [MOBILE25]"));
  assert.ok(out.includes("Hạn nộp hồ sơ: Ngày 20/2/2026."));
  assert.ok(out.includes("[liên kết đã ẩn]") && out.includes("[thông tin đã ẩn]") && !out.includes("REDACTED"));
  // ordinary numbers are not touched
  assert.equal(readableExcerpt("Sinh hoạt phí 850 EUR/tháng, vé máy bay 1735 EUR, mã hồ sơ 2026-0412."), "Sinh hoạt phí 850 EUR/tháng, vé máy bay 1735 EUR, mã hồ sơ 2026-0412.");
  // nothing readable left: empty, so the panel says so instead of showing numbers
  assert.equal(readableExcerpt("4507026967232513 1769158800000 1771606500000"), "");
  assert.equal(readableExcerpt(null), "");
});

test("location: plain words by default; XPath and __NEXT_DATA__ paths only in the technical details", () => {
  const refs = [html("__NEXT_DATA__.props.pageProps.exchange.registerTo"), html("/html/body/div/div/main/div/div[2]/div/div[2]/div[3]/div[2]/div[1]/p[9]")];
  const s = locationSummary(refs);
  assert.ok(!s.includes("/html") && !s.includes("NEXT_DATA"), s);
  assert.match(s, /^Nội dung trang web \(gồm dữ liệu kỹ thuật của trang\) · 2 vị trí$/);
  assert.deepEqual(technicalLocators(refs), ["__NEXT_DATA__.props.pageProps.exchange.registerTo", "/html/body/div/div/main/div/div[2]/div/div[2]/div[3]/div[2]/div[1]/p[9]"]);
  assert.equal(locationSummary([{ kind: "gold_sanitized", identity: ID, locator: { page: 12, unit: "document" } }, { kind: "pdf", page: 11 }]), "Trang 11, 12 · 2 vị trí");
  assert.equal(locationSummary([]), "Chưa xác định vị trí");
});

test("the panel uses the readable forms; locators, document code and chunk sit in a collapsed details", () => {
  const dialogs = readFileSync(new URL("../app/r3/Dialogs.tsx", import.meta.url), "utf8");
  assert.ok(dialogs.includes("citationTitle(c, m.titles)") && dialogs.includes("readableExcerpt(c.excerpt)") && dialogs.includes("locationSummary(c.span_refs)"));
  assert.match(dialogs, /<details className="tech-details">\s*<summary>Chi tiết kỹ thuật<\/summary>[\s\S]*technicalLocators\(c\.span_refs\)/);
  assert.ok(!dialogs.includes("locatorsText("), "raw locators are no longer the default location line");
  // only a verified link is a link (unchanged: src.url comes from the API's verified source chain)
  assert.ok(dialogs.includes("{src?.url") && dialogs.includes("Chưa có liên kết gốc đã xác minh"));
  const chat = readFileSync(new URL("../app/r3/Chat.tsx", import.meta.url), "utf8");
  assert.ok(chat.includes("citationTitle(c, m.titles)") && !chat.includes("{c.source_label} ·"));
});

// UAT-2: the 8396c22 rule passed a test like this one and still failed in the browser (the
// composer kept `margin:0` from `.student .composer`). The evidence is the browser measurement,
// tests/v3_browser.py (composer; until beta.3 d2-layout.browser.mjs); this static guard only keeps the two boxes identical.
// beta.4 B05: v2.css is gone; one nested rule now gives both boxes the same padding, gutters and measure.
test("chat layout: the composer uses the conversation's box (padding, gutters, centred measure)", () => {
  const css = readFileSync(new URL("../app/globals.css", import.meta.url), "utf8");
  assert.match(css, /\.chat\.started :is\(\.conversation,\.composer\)\{position:relative;padding-inline:24px;scrollbar-gutter:stable both-edges\}/);
  assert.match(css, /\.chat\.started :is\(\.conversation,\.composer\)>:not\(\.sr-only\)\{width:100%;max-width:var\(--measure\);margin-inline:auto\}/);
  assert.match(css, /\.chat\.started \.composer\{overflow:hidden;/); // the gutter needs a scroll container
  // the narrow-screen padding is shared too, and no other rule gives one of the two its own
  assert.match(css, /\.chat\.started :is\(\.conversation,\.composer\)\{padding-inline:16px\}/);
  assert.equal(css.match(/^\s*(?:\.chat\.started )?\.(?:conversation|composer)\{[^}]*(?:padding-inline|padding:|margin)/gm), null);
});

test("support: facts the cited sources state, notes on how sources are attached, one panel line", () => {
  const c = (label, facts, bound) => ({ label, support: { facts, bound_by_server: bound } });
  assert.deepEqual(supportedFacts([c("E1", ["2026-02-20"], true), c("E2", ["2026-02-20", "850"], false)]), ["2026-02-20", "850"]);
  assert.equal(supportedFacts([c("E1", [], false), { label: "E2" }]), null); // older API: unknown, not "none"
  assert.equal(supportedFacts([]), null);
  assert.deepEqual(citationNotes("Hạn nộp là 20/2/2026 [E1].", [c("E1", ["2026-02-20"], false)]), []);
  assert.deepEqual(citationNotes("Hạn nộp là 20/2/2026.", [c("E1", [], false)]), ["Câu trả lời không gắn nguồn cho từng ý; các tài liệu bên dưới được dẫn cho toàn bộ câu trả lời."]);
  const bound = citationNotes("Hạn nộp là 20/2/2026 [E1]. Chương trình dành cho sinh viên.", [c("E1", ["2026-02-20"], true)]);
  assert.equal(bound.length, 2);
  assert.match(bound[0], /do hệ thống gắn/);
  assert.match(bound[1], /Câu không có nhãn nguồn/);
  assert.equal(supportLine(c("E1", ["2026-02-20", "--04-10", "850"], true)), "Nguồn này ghi nguyên văn: 20/02/2026, 10/04, 850.");
  assert.equal(supportLine(c("E1", [], false)), "Nguồn này không ghi nguyên văn ngày hoặc số nào của câu trả lời.");
  assert.equal(supportLine({ label: "E1" }), null);
});

test("deadline: a date no cited source states is flagged, never presented as sourced", () => {
  const now = Date.UTC(2026, 11, 19, 5);
  const ok = answerDeadline({ question: "Hạn nộp hồ sơ khi nào?", answer: "Hạn nộp hồ sơ là ngày 20/2/2026.", now, supported: ["2026-02-20"] });
  assert.equal(ok.unsupported, undefined);
  const missing = answerDeadline({ question: "Hạn nộp hồ sơ khi nào?", answer: "Hạn nộp hồ sơ là ngày 20/2/2026.", now, supported: [] });
  assert.deepEqual(missing.unsupported, ["2026-02-20"]);
  assert.ok(deadlineLines(missing).some((l) => l.startsWith("Không tìm thấy ngày 20/02/2026 nguyên văn trong các đoạn nguồn được dẫn")));
  // unknown support (older API): no flag
  assert.equal(answerDeadline({ question: "Hạn nộp hồ sơ khi nào?", answer: "Hạn nộp hồ sơ là ngày 20/2/2026.", now }).unsupported, undefined);
  // the source wrote the day without the year
  assert.equal(answerDeadline({ question: "Hạn nộp hồ sơ khi nào?", answer: "Hạn nộp hồ sơ là ngày 20/2/2026.", now, supported: ["--02-20"] }).unsupported, undefined);
});

test("the panel says which answer it belongs to, and closes when a new question is sent", () => {
  const dialogs = readFileSync(new URL("../app/r3/Dialogs.tsx", import.meta.url), "utf8");
  // beta.4 B08: the quoted question is replaced by the number of the answer it was opened from, which
  // stays marked (aria-pressed) beside the panel, and by "Nguồn k trên n" of that answer.
  assert.match(dialogs, /Nguồn \$\{numbers\.get\(c\.label\)\} trên \$\{order\.length\}/);
  assert.match(readFileSync(new URL("../app/r3/Chat.tsx", import.meta.url), "utf8"), /aria-pressed=\{open === mark\.arg\}/);
  assert.ok(dialogs.includes("supportLine(c)"));
  const ctl = readFileSync(new URL("../app/r3/controller.ts", import.meta.url), "utf8");
  assert.match(ctl, /private async send\([^)]*\) \{\s*const c = this\.S\.chat;[\s\S]{0,200}if \(this\.S\.d\?\.src === API_SOURCE\) \{ this\.S\.d = null;/);
});

test("a citation's support is accepted only in its exact shape", () => {
  const LOC = { kind: "html", element_path: "/html[1]/body[1]/p[1]", capture_ref: "x" };
  const cit = (support) => ({ label: "E1", excerpt: "…", source_label: "T", span_refs: [LOC], ...(support === undefined ? {} : { support }),
    anchor: { citation_id: "c1", request_trace_id: "t", build_id: "b", chunk_id: "ch", source_variant_id: "HUST-003", issued_at: "2026-12-19T00:00:00Z", scope_id: null, locator: LOC } });
  const ans = (support) => ({ labels: ["STAGING", "NON_BENCHMARK"], action: "ANSWER", answer: "A [E1]", reason_code: null, citations: [cit(support)], trace_id: "t", build_id: "b", diagnostics: {} });
  const ok = (s) => validApiAnswer(ans(s), ["STAGING", "NON_BENCHMARK"]);
  assert.equal(ok(undefined), true);
  assert.equal(ok({ facts: ["2026-02-20", "--04-10", "850"], bound_by_server: true }), true);
  for (const bad of [null, { facts: ["20/02/2026"], bound_by_server: true }, { facts: [], bound_by_server: "yes" }, { facts: [], bound_by_server: false, extra: 1 }, { facts: "x", bound_by_server: false }]) {
    assert.equal(ok(bad), false, JSON.stringify(bad));
  }
});
