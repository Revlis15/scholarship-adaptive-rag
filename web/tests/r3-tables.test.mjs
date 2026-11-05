// Lookup tables and URL parsing of the real model.ts and controller.ts. Inherited names such as
// "constructor" must be unknown keys. No test here touches the network or a browser. The two TS
// files are transpiled with the project's own compiler into a temporary folder.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import ts from "typescript";

const WEB = path.resolve(import.meta.dirname, "..");
const INHERITED = ["constructor", "__proto__", "toString", "hasOwnProperty", "valueOf"];
let tmp, model, Controller, m;

const emit = (file, outName, replace) => {
  let code = ts.transpileModule(fs.readFileSync(path.join(WEB, file), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  for (const [from, to] of replace) code = code.replaceAll(from, to);
  fs.writeFileSync(path.join(tmp, outName), code);
};

const snapshot = {
  programmes: [{ id: "HUST-007", name: "n", country: "c", level: "l", type: "exchange", mono: "UL", cycles: ["HUST-007"], nHust: 1, nReg: 0, nPartner: 0 }],
  cycles: [{ id: "HUST-007", pid: "HUST-007", label: "Kỳ", kind: "k", pub: "p" }],
  docs: [{ id: "DOC-005", pid: "HUST-007", title: "t", issuer: "i", type: "x", cycle: "c", pub: "p", eff: "e", fmt: "PDF", pages: 1, ver: "v", adm: "ADMITTED", sha: "a", url: null, tier: "partner" }],
  coverage: {}, subcalls: {}, doc026: {}, issues: [], supersedes: [],
  counts: {}, typeLabel: {},
  ui: { defaultSource: "DOC-005", learnerStripSnapshot: "", policyNote: "", eligibilityPolicyNote: "", conflictResolvedNote: "", checklistOverrides: {} },
  admin: null,
};

before(async () => {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "r3-tables-"));
  const client = pathToFileURL(path.join(WEB, "lib/r3/ask-client.mjs")).href;
  emit("lib/r3/model.ts", "model.mjs", []);
  emit("app/r3/controller.ts", "controller.mjs", [["@/lib/r3/ask-client.mjs", client], ["@/lib/r3/model", "./model.mjs"]]);
  globalThis.window = { scrollTo() {} };
  globalThis.document = { activeElement: null };
  model = await import(pathToFileURL(path.join(tmp, "model.mjs")).href);
  ({ Controller } = await import(pathToFileURL(path.join(tmp, "controller.mjs")).href));
  m = model.createModel(snapshot);
});
after(() => {
  fs.rmSync(tmp, { recursive: true, force: true });
  delete globalThis.window;
  delete globalThis.document;
});

const open = (hash, canAdmin = false) => {
  const ctl = new Controller(m, canAdmin);
  ctl.apply(hash);
  return ctl.S;
};

test("every lookup table knows its own keys and no inherited name", () => {
  for (const [name, table, own] of [
    ["ROUTES", model.ROUTES, "explore"],
    ["SYN", model.SYN, "SYN-A"],
    ["ERRORS", model.ERRORS, "BAD_RESPONSE"],
    ["REASONS", model.REASONS, "NO_EVIDENCE"],
    ["ST", model.ST, "SOURCED"],
    ["CAT", model.CAT, "credit"],
    ["TIER", model.TIER, "hust"],
    ["byProg", m.byProg, "HUST-007"],
    ["byCycle", m.byCycle, "HUST-007"],
    ["byDoc", m.byDoc, "DOC-005"],
  ]) {
    assert.ok(table[own], `${name}.${own}`);
    for (const key of INHERITED) assert.equal(table[key], undefined, `${name}.${key}`);
  }
  assert.equal(model.docType("constructor"), "Loại tài liệu khác");
  assert.equal(model.docType("REGULATION"), "Quyết định, quy định");
});

test("an inherited route name falls back to Explore; a real route still opens", () => {
  assert.equal(open("#/constructor").r, "explore");
  assert.equal(open("#/constructor", true).r, "explore");
  assert.equal(open("#/valueof").r, "explore");
  assert.equal(open("#/chat").r, "chat");
  assert.equal(open("#/builds", true).r, "builds");
  assert.equal(open("#/builds", false).r, "explore");
});

test("an inherited programme or cycle name is not a scope; a real ID is", () => {
  for (const key of INHERITED) {
    const s = open(`#/chat?p=${key}&c=${key}`);
    assert.equal(s.p, null, key);
    assert.equal(s.c, null, key);
  }
  const s = open("#/chat?p=HUST-007&c=HUST-007");
  assert.equal(s.p, "HUST-007");
  assert.equal(s.c, "HUST-007");
});

test("an inherited source name opens no drawer; a real source does", () => {
  for (const key of INHERITED) assert.equal(open(`#/explore?e=${key}`).d, null, key);
  assert.equal(open("#/explore?e=DOC-005").d.src, "DOC-005");
  assert.equal(open("#/explore?e=SYN-A").d.src, "SYN-A");
});

test("an inherited admin source name keeps the default source", () => {
  assert.equal(open("#/source?s=constructor", true).s, "DOC-005");
});

test("a query key named like an inherited property is ignored", () => {
  const s = open("#/chat?__proto__=x&constructor=y&p=HUST-007");
  assert.equal(s.p, "HUST-007");
  assert.equal({}.x, undefined);
  assert.equal(Object.getPrototypeOf({}), Object.prototype);
});

test("dates read as words when they are not verified, and stay as they are when they are", () => {
  const { dateText } = model;
  for (const v of ["2026-03-25", "2024-02-29", "2026-03", "2026-08", "2026"]) assert.equal(dateText(v), v);
  assert.equal(dateText("2025-02-24 (page label only)"), "2025-02-24 (chỉ theo nhãn trang)");
  assert.equal(dateText("Không áp dụng"), "Không áp dụng");
  for (const v of ["UNKNOWN", "UNVERIFIED", "", " ", null, undefined, 42, {}, [], "soon", "2026-13-01", "2025-02-29", "2026-00", "25/03/2026", "<b>2026</b>", "constructor"]) {
    assert.equal(dateText(v), "Chưa xác minh", JSON.stringify(v));
  }
});

test("placeholder issuers and cycles read as words; real values are untouched", () => {
  assert.equal(model.textOrUnverified("UNVERIFIED"), "Chưa xác minh");
  assert.equal(model.textOrUnverified("UNKNOWN"), "Chưa xác minh");
  assert.equal(model.textOrUnverified("University of Minho"), "University of Minho");
  assert.equal(model.textOrUnverified("MOBILE25; companion; issue date UNKNOWN"), "MOBILE25; companion; ngày ban hành chưa xác minh");
  assert.equal(model.textOrUnverified("General; effective date UNKNOWN"), "General; ngày hiệu lực chưa xác minh");
});

test("every document type in the snapshot has a label, and no label is a code", () => {
  const data = JSON.parse(fs.readFileSync(path.join(WEB, "content/hust_r3/data.json"), "utf8"));
  const types = [...new Set(data.docs.map((d) => d.type))];
  assert.deepEqual(types.filter((t) => !model.hasDocType(t)), []);
  for (const t of types) assert.doesNotMatch(model.docType(t), /_|^[A-Z ]+$|Official|Guidelines/, t);
  assert.equal(model.docType("FAQ_HTML"), "Câu hỏi thường gặp");
  assert.equal(model.docType("A_CODE_NOT_IN_THE_TABLE"), "Loại tài liệu khác");
  assert.equal(model.docType(undefined), "Loại tài liệu khác");
});

test("source descriptions share one form, and a failed download has no format", () => {
  const { docKindText, formatText } = model;
  assert.equal(docKindText({ type: "FAQ_HTML", fmt: "HTML", ver: "CONTENT_VERIFIED", pages: null }), "Câu hỏi thường gặp · Trang web");
  assert.equal(docKindText({ type: "CALL", fmt: "PDF", ver: "CONTENT_VERIFIED", pages: 7 }), "Thông báo mời ứng tuyển · Tài liệu PDF · 7 trang");
  assert.equal(docKindText({ type: "EXPECTED_PDF", fmt: "HTML", ver: "DOWNLOAD_FAILED", pages: null }), "Tài liệu PDF dự kiến, chưa tải được");
  assert.equal(formatText({ fmt: "SOMETHING", ver: "CONTENT_VERIFIED" }), "");
});
