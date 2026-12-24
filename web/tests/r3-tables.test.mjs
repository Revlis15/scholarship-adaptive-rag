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
import { HUST_SKIP } from "./hust-snapshot.mjs";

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
  const chatClient = pathToFileURL(path.join(WEB, "lib/chat/chat-client.mjs")).href; // v1.2 import of the controller
  const provenance = pathToFileURL(path.join(WEB, "lib/chat/provenance.mjs")).href; // C7
  emit("app/r3/controller.ts", "controller.mjs", [["@/lib/r3/ask-client.mjs", client], ["@/lib/chat/chat-client.mjs", chatClient], ["@/lib/chat/provenance.mjs", provenance], ["@/lib/r3/evidence.mjs", pathToFileURL(path.join(WEB, "lib/r3/evidence.mjs")).href], ["@/lib/r3/model", "./model.mjs"]]);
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
    ["MOVED_ROUTES", model.MOVED_ROUTES, "conflict"], // beta.4 B04: was the invented SYN table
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

// UI v1.1: the default landing moved from Explore to Chat (handoff §3.1, owner point 4). The fallback
// is still one fixed learner route; an admin route still never opens for a learner.
test("an inherited route name falls back to the default learner route; a real route still opens", () => {
  assert.equal(model.DEFAULT_ROUTE, "chat");
  assert.equal(model.ROUTES[model.DEFAULT_ROUTE].admin, false);
  assert.equal(open("#/constructor").r, "chat");
  assert.equal(open("#/constructor", true).r, "chat");
  assert.equal(open("#/valueof").r, "chat");
  assert.equal(open("").r, "chat");
  assert.equal(open("#/chat").r, "chat");
  assert.equal(open("#/explore").r, "explore");
  assert.equal(open("#/builds", true).r, "builds");
  assert.equal(open("#/builds", false).r, "chat");
  for (const r of ["sources", "source", "approval", "builds"]) assert.equal(open(`#/${r}`, false).r, "chat", r);
});

test("a detail page needs a known programme; otherwise it is the Explore list", () => {
  assert.equal(open("#/detail").r, "explore");
  for (const key of INHERITED) assert.equal(open(`#/detail?p=${key}`).r, "explore", key);
  const s = open("#/detail?p=HUST-007&c=HUST-007");
  assert.equal(s.r, "detail");
  assert.equal(s.p, "HUST-007");
  assert.equal(model.ROUTES.detail.admin, false);
});

// beta.4 B04/B11: a page merged into the programme page still answers its old address.
test("an old address opens the page that holds its content now, with its programme, cycle and source", () => {
  for (const old of Object.keys(model.MOVED_ROUTES)) {
    const s = open(`#/${old}?p=HUST-007&c=HUST-007&e=DOC-005`);
    assert.deepEqual([s.r, s.p, s.c, s.d.src], ["detail", "HUST-007", "HUST-007", "DOC-005"], old);
    assert.equal(open(`#/${old}`).r, "explore", old); // no programme: the list, as for detail
    assert.equal(model.ROUTES[old], undefined, old);
  }
});

// v1.1 corrective pass, review F-02: "học bổng" names the opportunity and must not win over an
// explicit eligibility cue; a question about benefits still classifies as benefits.
test("an eligibility question that names a scholarship is an eligibility question", () => {
  const { classifyQ, PROMPT_TEXT } = model;
  assert.equal(classifyQ(PROMPT_TEXT.eligibility.q), "eligibility");
  assert.equal(PROMPT_TEXT.eligibility.cat, "eligibility");
  for (const q of ["Tôi có đáp ứng điều kiện học bổng này không?", "Điều kiện của học bổng là gì?", "Học bổng này dành cho đối tượng nào?", "Học bổng có yêu cầu ngoại ngữ không?"]) assert.equal(classifyQ(q), "eligibility", q);
  for (const q of ["Học bổng và quyền lợi được nêu ở đâu?", "Học bổng hỗ trợ những khoản nào?", "Quyền lợi của chương trình là gì?"]) assert.equal(classifyQ(q), "benefits", q);
  assert.equal(classifyQ("Hạn nộp học bổng là khi nào?"), "deadlines");
  assert.equal(classifyQ("Hồ sơ học bổng gồm gì?"), "documents");
});

// Final rereview F-07: "phí" inside "kinh phí" or "sinh hoạt phí" is funding, not a fee. Who pays
// decides: a fee the student must pay is an obligation even when a scholarship is named; a fee the
// programme covers is a benefit. Each case states the topic a reader means.
const MONEY_CASES = [
  // 1. funding ("kinh phí")
  ["Chương trình trao đổi Ulsan hỗ trợ kinh phí như thế nào?", "benefits"],
  ["Sinh viên HUST được hỗ trợ kinh phí gì khi tham gia chương trình này?", "benefits"],
  ["Có hỗ trợ kinh phí không?", "benefits"],
  // 2. living allowance
  ["Được nhận trợ cấp sinh hoạt không?", "benefits"],
  ["Có học bổng hoặc hỗ trợ sinh hoạt phí không?", "benefits"],
  // 3. financial support
  ["Chương trình tài trợ những khoản nào?", "benefits"],
  ["Sinh viên được hỗ trợ tài chính như thế nào?", "benefits"],
  ["Học bổng có hỗ trợ học phí không?", "benefits"],
  ["Có được miễn học phí không?", "benefits"],
  ["Chương trình hỗ trợ chi phí gì?", "benefits"],
  // 4. tuition to pay
  ["Có phải nộp học phí không?", "obligations"],
  ["Phải đóng những khoản phí nào?", "obligations"],
  // 5. compulsory insurance
  ["Có bắt buộc mua bảo hiểm không?", "obligations"],
  // 6. dormitory fee
  ["Phí ký túc xá bao nhiêu?", "obligations"],
  // 7. funding the student pays
  ["Sinh viên phải tự chi trả những khoản kinh phí nào?", "obligations"],
  // 8. a scholarship and a fee in one question
  ["Học bổng này có những khoản phí hoặc bảo hiểm nào phải đóng?", "obligations"],
  ["Học bổng có phí gì không?", "obligations"],
  // 9. eligibility that names a scholarship (F-02 must hold)
  ["Tôi có đáp ứng điều kiện học bổng này không?", "eligibility"],
  ["Điều kiện nhận học bổng hỗ trợ kinh phí là gì?", "eligibility"],
  // 10. deadlines and documents, no money
  ["Hạn nộp hồ sơ là khi nào?", "deadlines"],
  ["Hồ sơ cần những giấy tờ gì?", "documents"],
];

test("money questions: funding is benefits, what the student pays is obligations (F-07)", () => {
  for (const [q, want] of MONEY_CASES) assert.equal(model.classifyQ(q), want, q);
});

test("the money rule ignores case, accent encoding and punctuation", () => {
  for (const [q, want] of MONEY_CASES) {
    for (const v of [q.toUpperCase(), q.normalize("NFD"), q.replace(/[?,.]/g, " !! "), "  " + q.toLowerCase() + "..."]) assert.equal(model.classifyQ(v), want, JSON.stringify(v));
  }
  // "phí" only as a word of its own: never inside another word or after "kinh"/"sinh hoạt"/"miễn".
  assert.equal(model.owesMoney("Kinh phí học tập?"), false);
  assert.equal(model.owesMoney("Sinh hoạt phí hàng tháng?"), false);
  assert.equal(model.owesMoney("Có miễn phí không"), false);
  assert.equal(model.owesMoney("PHÍ ký túc xá?"), true);
});

// F-08 and the classifier audit: hand-written topics, never taken from classifyQ.
test("classifier audit matrix: every question gets the topic it asks (F-02, F-07, F-08)", async () => {
  const { AUDIT_CASES } = await import("./classifier-audit-cases.mjs");
  assert.ok(AUDIT_CASES.length >= 30);
  for (const c of AUDIT_CASES) {
    for (const v of [c.q, c.q.toUpperCase(), c.q.normalize("NFD"), " " + c.q.replace(/[?.,]/g, " ?! ") + "  "]) assert.equal(model.classifyQ(v), c.want, JSON.stringify(v));
  }
});

test("'hạn chế' and 'giới hạn' are not deadlines; due dates still are", () => {
  for (const q of ["có hạn chế không", "giới hạn số lượng", "Hạn mức hỗ trợ"]) assert.equal(model.asksDeadline(q), false, q);
  for (const q of ["hạn nộp", "Thời hạn đăng ký", "gia hạn", "hết hạn chưa", "mốc tuyển", "deadline"]) assert.equal(model.asksDeadline(q), true, q);
});

// Review F-06: the composer note follows the scope as it is now.
test("the suggestion note asks for what is missing now, and keeps the no-inference warning", () => {
  const { promptHint } = model;
  assert.equal(promptHint(null, false, false), "");
  const none = promptHint("eligibility", false, false), noCycle = promptHint("eligibility", true, false), full = promptHint("eligibility", true, true);
  assert.match(none, /Chọn chương trình/);
  assert.doesNotMatch(noCycle, /Chọn chương trình/);
  assert.match(noCycle, /Chọn kỳ tuyển/);
  assert.doesNotMatch(full, /Chọn chương trình|Chọn kỳ tuyển/);
  for (const h of [none, noCycle, full]) assert.match(h, /không suy ra hồ sơ cá nhân/);
  // UI/UX audit F04: the single-programme "compare" prompt is replaced by an available task.
  assert.equal(model.PROMPT_TEXT.compare, undefined);
  assert.match(promptHint("documents", true, true), /nguồn chính thức/);
  assert.match(promptHint("documents", false, false), /Chọn chương trình/);
});

// Review F-01: shared wording does not call every programme a scholarship.
test("learner route titles and prompts use 'chương trình'", () => {
  assert.equal(model.ROUTES.detail.t, "Chi tiết chương trình");
  assert.doesNotMatch(model.ROUTES.explore.t, /học bổng/i);
  for (const k of ["eligibility", "documents"]) assert.doesNotMatch(model.PROMPT_TEXT[k].q, /học bổng/i, k);
});

// Review F-03: opening Chat keeps a cycle chosen for the same programme, never guesses among
// several, and drops a cycle that belongs to another programme.
test("Chat from a programme keeps its chosen cycle and guesses none", () => {
  const multi = model.createModel({
    ...snapshot,
    programmes: [...snapshot.programmes, { id: "HUST-009", name: "o", country: "c", level: "l", type: "exchange", mono: "OS", cycles: ["HUST-009", "HUST-040"], nHust: 1, nReg: 0, nPartner: 0 }],
    cycles: [...snapshot.cycles, { id: "HUST-009", pid: "HUST-009", label: "2026", kind: "k", pub: "p" }, { id: "HUST-040", pid: "HUST-009", label: "2027", kind: "k", pub: "p" }],
  });
  globalThis.location = { hash: "" };
  const click = (ctl, a, arg) => ctl.click({ target: { closest: () => ({ dataset: { a, arg } }) }, preventDefault() {} });
  try {
    const ctl = new Controller(multi, false);
    ctl.apply("#/detail?p=HUST-009&c=HUST-040");
    click(ctl, "ask", "HUST-009");
    assert.deepEqual([ctl.S.p, ctl.S.c], ["HUST-009", "HUST-040"]);
    assert.match(location.hash, /^#\/chat\?p=HUST-009&c=HUST-040$/);
    const none = new Controller(multi, false);
    none.apply("#/detail?p=HUST-009");
    click(none, "ask", "HUST-009");
    assert.deepEqual([none.S.p, none.S.c], ["HUST-009", null]);
    const other = new Controller(multi, false);
    other.apply("#/detail?p=HUST-009&c=HUST-040");
    click(other, "ask", "HUST-007");
    assert.deepEqual([other.S.p, other.S.c], ["HUST-007", "HUST-007"]);
    const single = new Controller(multi, false);
    single.apply("#/explore");
    click(single, "ask", "HUST-007");
    assert.deepEqual([single.S.p, single.S.c], ["HUST-007", "HUST-007"]);
    click(single, "ask", "constructor");
    assert.deepEqual([single.S.p, single.S.c], ["HUST-007", "HUST-007"]);
  } finally {
    delete globalThis.location;
  }
});

test("only Chat and Explore are primary destinations", () => {
  const learner = Object.keys(model.ROUTES).filter((r) => !model.ROUTES[r].admin);
  assert.deepEqual([...new Set(learner.map(model.primaryOf))].sort(), ["chat", "explore"]);
  assert.equal(model.primaryOf("chat"), "chat");
  for (const r of ["explore", "saved", "detail", "eligibility", "checklist"]) assert.equal(model.primaryOf(r), "explore", r);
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
  // beta.4 B04: the invented sources SYN-A and SYN-B are gone; an old link to one opens nothing.
  assert.equal(open("#/explore?e=SYN-A").d, null);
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
  for (const v of ["2026-03-25", "2024-02-29", "2026-03", "2026-08", "2026"]) assert.equal(dateText(v), v.split("-").reverse().join("/"));
  assert.equal(dateText("2025-02-24 (page label only)"), "24/02/2025 (chỉ theo nhãn trang)");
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

test("every document type in the snapshot has a label, and no label is a code", { skip: HUST_SKIP }, () => {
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

test("chatBackend: one source for the chat backend shown in the strip, composer and help", () => {
  assert.equal(model.chatBackend("r3", null), "r3");
  assert.equal(model.chatBackend("r3", "adaptive-rag/test-double"), "r3");
  assert.equal(model.chatBackend("provider", "adaptive-rag/test-double"), "rag");
  assert.equal(model.chatBackend("provider", "synthetic-double-1"), "synthetic");
  assert.equal(model.chatBackend("provider", "gemini-3.5-flash-lite"), "gemini");
  assert.equal(model.chatBackend("provider", null), "gemini");
});

test("source-coverage labels shown to learners are words, not status codes", () => {
  for (const [code, v] of Object.entries(model.ST)) assert.notEqual(v.t, code, code);
});

test("privacy text follows the configured RAG generation provider and never overclaims", () => {
  const { ragLlm, privacyText, composerSentTo } = model;
  assert.equal(ragLlm("adaptive-rag/test-double"), "test-double");
  assert.equal(ragLlm("adaptive-rag/gemini"), "gemini");
  assert.equal(ragLlm("adaptive-rag/gemini-2.5-flash"), "unknown"); // only the exact modes the API enforces
  assert.equal(ragLlm("adaptive-rag/openai"), "openai");
  assert.equal(ragLlm("adaptive-rag/api"), "unknown");
  const td = privacyText("rag", "adaptive-rag/test-double");
  assert.match(td, /không có dữ liệu nào được gửi tới nhà cung cấp AI bên ngoài/);
  assert.match(td, /tối đa sáu tin nhắn gần nhất, mỗi tin nhắn tối đa 1\.500 ký tự/); // F-03
  assert.doesNotMatch(td, /sáu lượt/);
  // beta.4 B02: the old sentence denied that the programme reaches retrieval, which PFR-01 made false.
  assert.match(td, /mã chương trình và kỳ tuyển cũng được gửi tới máy chủ ScholarLens để chỉ tìm trong tài liệu/);
  assert.doesNotMatch(td, /không được chuyển tới bước tìm kiếm/);
  // A real LLM behind the API: question, history and evidence reach the provider, and the text says so.
  assert.match(privacyText("rag", "adaptive-rag/gemini"), /câu hỏi, lịch sử hội thoại nói trên và các đoạn trích tìm được tới Google Gemini API/);
  assert.match(privacyText("rag", "adaptive-rag/openai"), /OpenAI API/);
  // The openai mode may fall back to the Gemini free tier: both are disclosed wherever it is.
  assert.match(privacyText("rag", "adaptive-rag/openai"), /Google Gemini API \(gói miễn phí\)/);
  assert.match(composerSentTo("rag", "adaptive-rag/openai"), /OpenAI, hoặc Google Gemini/);
  assert.match(privacyText("rag", "adaptive-rag/api"), /Chưa xác minh được mô hình/);
  assert.match(privacyText("rag", "adaptive-rag/api"), /có thể gửi/);
  assert.doesNotMatch(privacyText("rag", "adaptive-rag/api"), /không có dữ liệu nào được gửi/);
  assert.match(composerSentTo("rag", "adaptive-rag/gemini"), /Google Gemini/);
  assert.match(composerSentTo("rag", "adaptive-rag/gemini-x"), /có thể được gửi tiếp/);
  assert.doesNotMatch(composerSentTo("rag", "adaptive-rag/test-double"), /Gemini|OpenAI/);
  assert.match(privacyText("gemini", "gemini-3.5-flash-lite"), /Google Gemini API/);
});

test("the scope is described as sent only where the backend uses it", () => {
  // PFR-01: the RAG API now limits evidence to the chosen programme, so the UI says so.
  assert.equal(model.scopeReachesBackend("rag"), true);
  assert.equal(model.scopeReachesBackend("r3"), false);
  assert.equal(model.scopeReachesBackend("gemini"), true);
  assert.equal(model.scopeReachesBackend("synthetic"), true);
  assert.match(model.scopeNote("rag"), /chỉ tìm bằng chứng trong tài liệu HUST của chương trình đang chọn/);
  assert.doesNotMatch(model.scopeNote("rag"), /không được gửi tới bước tìm kiếm|AI vẫn tra cứu toàn bộ/);
  assert.match(model.scopeNote("r3"), /AI vẫn tra cứu toàn bộ dữ liệu đã lập chỉ mục/);
  assert.match(model.privacyText("gemini", null), /tối đa sáu tin nhắn gần nhất/);
  for (const l of ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK", "LIVE_LLM"]) assert.ok(model.ANSWER_LABEL_TEXT[l], l);
});

test("F-01: r3 calls the picker a reference programme and says the AI searches all data; RAG uses it as the scope", () => {
  for (const b of ["r3"]) {
    const w = model.scopeWords(b);
    assert.equal(w.label, "Chương trình tham chiếu", b);
    assert.equal(w.turn, "Chương trình tham chiếu", b);
    assert.equal(w.hint, "AI vẫn tra cứu toàn bộ dữ liệu đã lập chỉ mục.", b);
    assert.doesNotMatch(model.scopeNote(b), /Phạm vi|đang hỏi/, b);
    assert.match(model.promptHint("eligibility", false, false, w.label), /“Chương trình tham chiếu”/);
  }
  for (const b of ["gemini", "synthetic"]) {
    const w = model.scopeWords(b);
    assert.equal(w.label, "Phạm vi", b);
    assert.equal(w.hint, null, b);
    assert.match(model.scopeNote(b), /được gửi kèm câu hỏi/, b);
  }
  const rag = model.scopeWords("rag");
  assert.equal(rag.label, "Phạm vi");
  assert.equal(rag.hint, null);
  assert.match(model.promptHint("eligibility", false, false), /“Chương trình đang hỏi”/);
});

test("Vietnamese UI dates retain partial precision and never shift a date-only field", () => {
  assert.equal(model.snapshotText("snapshot 2026-10-20"), "bản dữ liệu ngày 20/10/2026");
  assert.equal(model.snapshotText("Học kỳ 1 năm học 2026–2027"), "Học kỳ 1 năm học 2026–2027");
  assert.equal(model.timeText("2026-10-20", true), "20/10/2026");
});

test("history converts known instants to Vietnam time, sources preserve their zone", () => {
  const stamp = "2026-10-20T23:30:00.000-04:00";
  assert.equal(model.timeText(stamp, true), "10:30, 21/10/2026");
  assert.equal(model.timeText(stamp), "23:30, 20/10/2026 UTC-04:00");
  assert.equal(model.timeText("2026-10-20T07:30:00Z", true), "14:30, 20/10/2026");
  assert.equal(model.timeText("2026-10-20T14:30", true), "14:30, 20/10/2026");
});

test("invalid or missing times do not invent dates", () => {
  for (const v of [null, undefined, "", "2026-02-29T01:00Z", "2026-01-01T24:60", "2026-04-31", "2026-13"]) {
    assert.equal(model.timeText(v, true), "Chưa xác minh");
  }
});
