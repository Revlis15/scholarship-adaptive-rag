// D2 UAT (19/12): the source panel shows a readable title, excerpt and location; the exact locators
// stay available under "Chi tiết kỹ thuật" (lib/r3/evidence.mjs, app/r3/Dialogs.tsx).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { citationTitle, locationSummary, readableExcerpt, technicalLocators } from "../lib/r3/evidence.mjs";

const ID = { document_id: "HUST-003", document_version: "v1" };
const html = (locator) => ({ kind: "gold_sanitized", identity: ID, locator });

test("title: the catalogue title, else the API label unless it is only a document code", () => {
  const byDoc = { "HUST-003": { title: "Trao đổi sinh viên tại Đại học Porto" } };
  assert.equal(citationTitle({ source_label: "HUST-003", anchor: { source_variant_id: "HUST-003" } }, byDoc), "Trao đổi sinh viên tại Đại học Porto");
  assert.equal(citationTitle({ source_label: "Quy chế học bổng", anchor: { source_variant_id: "X-1" } }, byDoc), "Quy chế học bổng");
  assert.equal(citationTitle({ source_label: "DOC-021", anchor: { source_variant_id: "DOC-021" } }, {}), "Tài liệu nguồn (chưa có tiêu đề hiển thị)");
  assert.equal(citationTitle({ source_label: "HLK-019", anchor: { source_variant_id: "HLK-019" } }), "Tài liệu nguồn (chưa có tiêu đề hiển thị)");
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
  assert.ok(dialogs.includes("citationTitle(c, m.byDoc)") && dialogs.includes("readableExcerpt(c.excerpt)") && dialogs.includes("locationSummary(c.span_refs)"));
  assert.match(dialogs, /<details className="tech-details">\s*<summary>Chi tiết kỹ thuật<\/summary>[\s\S]*technicalLocators\(c\.span_refs\)/);
  assert.ok(!dialogs.includes("locatorsText("), "raw locators are no longer the default location line");
  // only a verified link is a link (unchanged: src.url comes from the API's verified source chain)
  assert.ok(dialogs.includes("{src?.url") && dialogs.includes("Chưa có liên kết gốc đã xác minh"));
  const chat = readFileSync(new URL("../app/r3/Chat.tsx", import.meta.url), "utf8");
  assert.ok(chat.includes("citationTitle(c, m.byDoc)") && !chat.includes("{c.source_label} ·"));
});

test("chat layout: the conversation and the composer share one axis and width", () => {
  const css = readFileSync(new URL("../app/v2.css", import.meta.url), "utf8");
  assert.match(css, /\.student \.chat\.started \.conversation \{[^}]*scrollbar-gutter:stable both-edges/);
  assert.match(css, /\.student \.chat\.started \.conversation>\* \{[^}]*max-width:var\(--measure\);margin-inline:auto/);
  assert.match(css, /\.student \.chat\.started \.composer \{max-width:var\(--measure\)\}/);
});
