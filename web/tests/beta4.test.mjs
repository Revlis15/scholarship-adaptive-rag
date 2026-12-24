// v1.0.0-beta.4 (V3 refinement, backlog B01–B13). Each test names the backlog item it guards.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { catalogueModel } from "./emit-model.mjs";
import { visibleTitles } from "../lib/r3/source-titles.mjs";
import { citationTitle, copyText, markFacts, numberCitations, sourceRows } from "../lib/r3/evidence.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const file = JSON.parse(read("content/source-titles.json"));
const catalogue = JSON.parse(read("content/hust_r3/data.json"));
const INTERNAL = /\b(?:H26-[A-Z0-9-]+|HUC-\d+|HLK-\d+|V2[12]G?-\d+|RC1-[A-Z0-9-]+|HUST-\d{3}|DOC-\d{3}|SYN-[A-Z]+)\b/;

/* B01 */
test("B01: a proposed name is shown only after approval, and preview never works on a deployed server", () => {
  const f = { titles: { A: { title: " Tên A ", approved: true }, B: { title: "Tên B", approved: false }, C: { title: "", approved: true } } };
  assert.deepEqual(visibleTitles(f, {}), { A: "Tên A" });
  assert.deepEqual(visibleTitles(f, { SARAG_PREVIEW_SOURCE_TITLES: "1" }), { A: "Tên A", B: "Tên B" });
  for (const k of ["K_SERVICE", "NETLIFY", "SITE_ID", "CONTEXT"]) assert.deepEqual(visibleTitles(f, { SARAG_PREVIEW_SOURCE_TITLES: "1", [k]: "x" }), { A: "Tên A" }, k);
});

test("B01: no name in the file is an internal code, and an approval is a plain true", () => {
  assert.equal(Object.keys(file.titles).length, 92); // every source of the index; approved by the owner on 25/12/2026
  for (const [id, t] of Object.entries(file.titles)) {
    assert.equal(t.approved, true, id);
    assert.doesNotMatch(t.title, /^THÔNG BÁO|^Thông báo| - Đại học Bách Khoa Hà Nội$/, id);
    assert.notEqual(t.title, t.title.toUpperCase(), id);
    assert.ok(t.title.length >= 10 && !INTERNAL.test(t.title), id);
    assert.deepEqual(Object.keys(t).sort(), ["approved", "title"], id);
  }
});

test("B01: a source ID is never the title, for every index source, approved or not", () => {
  const ids = [...Object.keys(file.titles), ...catalogue.docs.map((d) => d.id)];
  for (const id of ids) {
    const named = citationTitle({ source_label: id, source: { host: "hust.edu.vn" }, anchor: { source_variant_id: id } }, {});
    assert.equal(named, "Tài liệu trên hust.edu.vn", id);
    assert.equal(citationTitle({ source_label: id }, {}), "Tài liệu nguồn chưa có tên hiển thị", id);
    assert.equal(citationTitle({ source_label: id }, { [id]: { title: "Tên đã duyệt" } }), "Tên đã duyệt", id);
  }
});

test("B01: two sources of one announcement keep their numbers; the later row says so; fallbacks are never compared", () => {
  const pair = ["H26-A-7EDE69D82B84", "HUC-001"], titles = Object.fromEntries(Object.entries(file.titles).map(([id, t]) => [id, { title: t.title }]));
  const cite = (label, id) => ({ label, source_label: id, source: { host: "hust.edu.vn" }, anchor: { source_variant_id: id } });
  const rows = sourceRows(numberCitations("a [E1] b [E2] c [E3]", [cite("E1", pair[0]), cite("E2", "HUC-004"), cite("E3", pair[1])]), titles);
  assert.deepEqual(rows.map((r) => [r.id, r.nums, r.same]), [[pair[0], [1], null], ["HUC-004", [2], null], [pair[1], [3], 1]]);
  assert.equal(rows[0].title, rows[2].title);
  const unnamed = sourceRows(numberCitations("a [E1] b [E2]", [cite("E1", "NO-1"), cite("E2", "NO-2")]), titles);
  assert.deepEqual(unnamed.map((r) => r.same), [null, null]);
  const byName = Map.groupBy(Object.entries(file.titles), ([, t]) => t.title);
  assert.deepEqual([...byName.values()].filter((v) => v.length > 1).map((v) => v.map(([id]) => id)), [pair], "only this pair shares a name");
});

/* B02: the statement follows the code on both sides of the API */
test("B02: the privacy text says what the server does with the chosen programme", () => {
  const model = read("lib/r3/model.ts"), page = read("app/privacy/page.tsx");
  assert.doesNotMatch(model, /Chương trình đang chọn không được chuyển tới bước tìm kiếm/);
  for (const text of [model, page]) assert.match(text, /không nhận mã này/);
  assert.match(read("lib/chat/rag-provider.mjs"), /programme_id/); // the scope is sent to the API
  const prompt = read("../src/sarag/domain/answer/prompt.py");
  assert.doesNotMatch(prompt, /programme_id|cycle_id/); // and never written into the LLM prompt
});

/* B03: the scroll itself is measured in the browser (tests/v3_browser.py) */
test("B03: sending never depends on the reader's scroll position; only the automatic retry does", () => {
  const ctl = read("app/r3/controller.ts");
  assert.match(ctl, /const follow = !automatic \|\| readerAtEnd\(\);/);
  assert.match(ctl, /if \(follow\) requestAnimationFrame\(\(\) => document\.querySelector\("\.pending-turn"\)\?\.scrollIntoView/);
  assert.doesNotMatch(ctl, /if \(!c\.turns\.length \|\| readerAtEnd\(\)\)/);
});

/* B04 */
test("B04: no invented comparison data is left in the learner app", () => {
  for (const f of ["app/r3/Learner.tsx", "app/r3/Dialogs.tsx", "app/r3/App.tsx", "app/r3/controller.ts", "lib/r3/model.ts"]) {
    assert.doesNotMatch(read(f), /SYN-[AB]|Nguồn mẫu|Tuyên bố mẫu|VÍ DỤ MẪU|Đơn vị mẫu/, f);
  }
});

/* B05 */
test("B05: one learner stylesheet on tokens; the admin look is nested and cannot reach it", () => {
  const css = read("app/globals.css"), admin = read("app/admin.css");
  assert.doesNotMatch(read("app/layout.tsx"), /v2\.css/);
  const learner = css.slice(css.indexOf(".student{"), css.indexOf("@keyframes dot"));
  for (const size of learner.matchAll(/font-size:([^;}]+)/g)) assert.match(size[1], /^(var\(--t[1-5]\)|inherit)$/);
  assert.deepEqual([...new Set([...learner.matchAll(/max-width:(\d+)px\)\{/g)].map((x) => x[1]))].sort(), ["1199", "899"]);
  // every admin rule sits inside the one .admin-ui block
  assert.match(admin.replace(/\/\*[\s\S]*?\*\//g, "").trim(), /^\.admin-ui \{[\s\S]*\n\}$/);
});

/* B09 */
test("B09: history is in the sidebar, at most two steps from any page, and delete asks first", () => {
  const shell = read("app/r3/Shell.tsx"), ctl = read("app/r3/controller.ts");
  for (const a of ["hist-thread", "hist-delete", "hist-delete-yes", "hist-delete-no", "hist-clear", "hist-clear-yes"]) {
    assert.ok(shell.includes(`a="${a}"`), a);
    assert.ok(ctl.includes(`a === "${a}"`), a);
  }
  assert.doesNotMatch(ctl, /window\.confirm|hist-open/);
  assert.match(read("app/r3/App.tsx"), /<TopBar ctl=\{ctl\} \/>/);
  assert.equal(read("app/r3/App.tsx").includes("bottom-nav"), false);
});

/* B07: numbers are a view of the API labels; the label stays the key */
const cite = (label, id, source = null) => ({ label, source_label: id, source, anchor: { source_variant_id: id } });
const CITED = [cite("E2", "HUST-007"), cite("E4", "HUC-001", { host: "hust.edu.vn", url: "https://hust.edu.vn/a" }), cite("E9", "HUST-007"), cite("E11", "HUST-040")];
test("B07: numbers follow the order of the text, run without gaps, and group by document", () => {
  const n = numberCitations("Một [E9]. Hai [E4][E9]. Ba [E2]. Lạ [E77].", CITED);
  assert.deepEqual(n.order, ["E9", "E4", "E2", "E11"]); // E11 is listed though the text never cites it
  assert.deepEqual([...n.numbers], [["E9", 1], ["E4", 2], ["E2", 3], ["E11", 4]]);
  assert.deepEqual(n.documents.map((d) => [d.id, d.labels]), [["HUST-007", ["E9", "E2"]], ["HUC-001", ["E4"]], ["HUST-040", ["E11"]]]);
  // the mapping is a bijection: every number leads back to exactly one API label
  assert.equal(new Set(n.numbers.values()).size, CITED.length);
  for (const [label, k] of n.numbers) assert.equal(n.order[k - 1], label);
  assert.deepEqual(numberCitations(null, []), { order: [], numbers: new Map(), documents: [] });
  assert.deepEqual(numberCitations("Không gắn nguồn.", CITED).order, CITED.map((c) => c.label));
});
test("B07: the copied text carries the numbers of the page and one line per document", () => {
  const text = copyText("Một [E9]. Hai [E4]. Ba [E2]. Lạ [E77].", CITED, { "HUST-007": { title: "Tên A" } });
  assert.equal(text, "Một [1]. Hai [2]. Ba [3]. Lạ [E77].\n\nNguồn:\n[1, 3] Tên A\n[2] Tài liệu trên hust.edu.vn – https://hust.edu.vn/a\n[4] Tài liệu nguồn chưa có tên hiển thị");
  assert.equal(copyText("Một [E9].", CITED), "Một [1].");
});
test("B07: a stored conversation numbers its citations and never shows a source ID", () => {
  const chat = read("app/r3/Chat.tsx");
  const stored = chat.slice(chat.indexOf('t.gen.provider === "adaptive-rag"'), chat.indexOf("// C7: the provenance"));
  assert.match(stored, /numberCitations\(t\.gen\.answer, cited\)/);
  assert.match(stored, /m\.byDoc\[id\] \? id \+ "\|\|" : null/); // opened only when the catalogue has the record
  assert.doesNotMatch(chat, /\{s\.source\}|source_label\}/);
});

/* B08 */
test("B08: facts are marked where the excerpt states them, and the excerpt text never changes", () => {
  const t = "Hạn nộp: 20/2/2026 (hoặc 20/02/2026). Học bổng 850 EUR, mã 18501, 1.850 USD. Ngày 10/4.";
  const parts = markFacts(t, ["2026-02-20", "850", "--04-10"]);
  assert.equal(parts.map((p) => p.text).join(""), t);
  assert.deepEqual(parts.filter((p) => p.hit).map((p) => p.text), ["20/2/2026", "20/02/2026", "850", "10/4"]);
  for (const none of [[], null, undefined]) assert.deepEqual(markFacts(t, none), [{ text: t, hit: false }]);
  assert.equal(markFacts("a (b", ["(b"]).map((p) => p.text).join(""), "a (b"); // a fact is not a pattern
});
test("B08: source codes and locators are in the panel only in diagnostics mode", () => {
  const dialogs = read("app/r3/Dialogs.tsx");
  const panel = dialogs.slice(dialogs.indexOf("function ApiCitation("), dialogs.indexOf("function SourceBody("));
  const [shown, technical] = panel.split("{showDiagnostics && <details");
  assert.doesNotMatch(shown, /anchor\.(source_variant_id|chunk_id)\}|technicalLocators/);
  assert.match(technical, /source_variant_id\}[\s\S]*chunk_id\}/);
});

/* B06 (D1a): the exact short notice, and when each text shows */
test("B06: the full data notice stands until this page has sent a question", () => {
  const chat = read("app/r3/Chat.tsx"), model = read("lib/r3/model.ts"), ctl = read("app/r3/controller.ts");
  assert.ok(model.includes('"Câu hỏi được gửi tới OpenAI hoặc Google Gemini. Đừng nhập thông tin nhạy cảm."'));
  assert.match(chat, /\{c\.sent \? shortNotice\(backend, model\) : composerSentTo\(backend, model\)\} <Btn a="help" arg="privacy"[^>]*>Chi tiết<\/Btn>/);
  // only a send sets it: opening a stored conversation or starting a new one does not
  assert.equal(ctl.match(/\.sent = true/g).length, 1);
  assert.match(ctl.slice(ctl.indexOf("private async send(")), /^[\s\S]{0,1600}c\.sent = true/);
  assert.match(ctl, /sent: false/); // every page load starts with the full text
});

/* B10 (D1c) */
test("B10: newest publication date first; a programme without one comes last and gets no date", async () => {
  const m = await catalogueModel();
  const list = m.newestFirst(m.D.programmes), dates = list.map(m.publishedOn);
  assert.equal(new Set(list.map((p) => p.id)).size, m.D.programmes.length);
  const known = dates.filter(Boolean);
  assert.ok(known.length > 20);
  assert.deepEqual(known, [...known].sort().reverse());
  assert.deepEqual(dates.slice(known.length), dates.slice(known.length).map(() => null)); // undated ones only at the end
  for (const p of list) {
    const own = p.cycles.map((c) => m.byCycle[c].pub);
    assert.ok(m.publishedOn(p) === null ? own.every((d) => !/^\d{4}-\d{2}-\d{2}$/.test(d)) : own.includes(m.publishedOn(p)), p.id);
  }
  const row = read("app/r3/Learner.tsx").match(/function Row\([\s\S]*?\n\}\n/)[0];
  assert.match(row, /"Công bố " \+ dateText\(pub\) : "Chưa rõ ngày công bố"/);
  assert.doesNotMatch(row, /deadline|Hạn nộp/i); // the row never puts a publication date where a deadline is expected
});

/* B11 (D1b): nothing a merged page could open is lost */
test("B11: the detail page opens every source place the three merged pages did", async () => {
  const m = await catalogueModel();
  const key = (r) => r.src + "|" + (r.loc ?? "");
  let checked = 0;
  for (const c of m.D.cycles) {
    const { places, gaps } = m.readingGuide(c.id), shown = new Set(places.map((x) => key(x.ref)));
    const rows = [c.id, ...(m.D.subcalls[c.id] ?? []).map((s) => s.row)];
    for (const row of rows) for (const cell of Object.values(m.D.coverage[row])) for (const r of cell.refs) { assert.ok(shown.has(key(r)), c.id + " " + key(r)); checked++; }
    for (const it of m.D.ui.checklistOverrides[c.id] ?? []) { assert.ok(shown.has(key(it)), c.id + " " + key(it)); checked++; }
    for (const x of places) assert.ok(x.topic && m.byDoc[x.ref.src], c.id); // each one opens a real record
    // a topic is reported missing once, and never both "sourced" and missing in the same row
    const missing = gaps.flatMap((g) => g.topics);
    assert.equal(new Set(missing).size, missing.length, c.id);
  }
  assert.ok(checked > 200, String(checked));
});
test("B11: the chips and the button hand the programme over to Chat; nothing is sent by itself", () => {
  const learner = read("app/r3/Learner.tsx"), ctl = read("app/r3/controller.ts");
  assert.match(learner, /a="ask" arg=\{p\.id \+ "\|" \+ q\}/);
  const ask = ctl.slice(ctl.indexOf('a === "ask"'), ctl.indexOf('a === "pick-cycle"'));
  assert.match(ask, /S\.chat\.input = question/);
  assert.doesNotMatch(ask, /this\.(ask|send|sendComposer)\(/);
  assert.doesNotMatch(learner, /Checklist|Eligibility\(|ScopeBar/);
});
