// v1.0.0-beta.4 (V3 refinement, backlog B01–B13). Each test names the backlog item it guards.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { visibleTitles } from "../lib/r3/source-titles.mjs";
import { citationTitle } from "../lib/r3/evidence.mjs";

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
  assert.equal(Object.keys(file.titles).length, 66);
  for (const [id, t] of Object.entries(file.titles)) {
    assert.equal(typeof t.approved, "boolean", id);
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

/* B02: the statement follows the code on both sides of the API */
test("B02: the privacy text says what the server does with the chosen programme", () => {
  const model = read("lib/r3/model.ts"), page = read("app/privacy/page.tsx");
  assert.doesNotMatch(model, /Chương trình đang chọn không được chuyển tới bước tìm kiếm/);
  for (const text of [model, page]) assert.match(text, /không nhận mã này/);
  assert.match(read("lib/chat/rag-provider.mjs"), /programme_id/); // the scope is sent to the API
  const prompt = read("../src/sarag/domain/answer/prompt.py");
  assert.doesNotMatch(prompt, /programme_id|cycle_id/); // and never written into the LLM prompt
});

/* B03: the scroll itself is measured in the browser (tests/v3.browser.mjs) */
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
