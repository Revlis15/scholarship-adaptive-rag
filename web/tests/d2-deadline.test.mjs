// D2-03: one deadline rule for Explore, the programme page and Chat AI (lib/r3/deadline.mjs).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  CATALOGUE_DEADLINE_NOTE, answerDeadline, classifiedDates, cycleDeadline, dateVi, deadlineDates, deadlineLines, isDeadlineQuestion, todayIso,
} from "../lib/r3/deadline.mjs";

const NOW = Date.parse("2026-12-19T03:00:00Z");

test("today is the calendar day in Vietnam (UTC+7), not UTC", () => {
  assert.equal(todayIso(Date.parse("2026-12-18T16:59:00Z")), "2026-12-18");
  assert.equal(todayIso(Date.parse("2026-12-18T17:00:00Z")), "2026-12-19");
  assert.equal(dateVi("2026-10-30"), "30/10/2026");
  assert.equal(dateVi("--11-16"), "16/11");
});

test("deadline questions; limits and Korea are not deadlines", () => {
  for (const q of ["Hạn nộp hồ sơ là khi nào?", "Khi nào hết hạn đăng ký?", "Mốc thời gian nộp?", "deadline?"]) assert.ok(isDeadlineQuestion(q), q);
  for (const q of ["Có hạn chế gì về ngành?", "Giới hạn số suất?", "Học bổng ở Hàn Quốc gồm gì?", "Quyền lợi là gì?"]) assert.ok(!isDeadlineQuestion(q), q);
});

test("dates in deadline sentences only; a publication date is never a deadline", () => {
  const a = "Hạn nộp hồ sơ là 30/10/2026 [E2]. Phỏng vấn từ 16/11 – 20/11/2026 [E4]. Một nguồn khác ghi hạn chót ngày 29 tháng 10 năm 2026 [E6]. Thông báo được công bố ngày 12/10/2026 [E1].";
  assert.deepEqual(deadlineDates(a), ["2026-10-30", "2026-10-29"]);
  assert.deepEqual(deadlineDates("Thông báo công bố ngày 14/05/2026, nộp hồ sơ trước ngày 01.06.2026."), ["2026-06-01"]);
  assert.deepEqual(deadlineDates("Đăng ký từ 01/11 đến 20/11/2026."), ["2026-11-20"]); // a window: opens, closes
  assert.deepEqual(deadlineDates("Hạn nộp là 31/02/2026."), []); // impossible date dropped
  assert.deepEqual(deadlineDates("Mức hỗ trợ 12.000.000 đồng, giới hạn 1.200 USD."), []);
  assert.deepEqual(deadlineDates(null), []);
});

test("states: source-recorded unverified, past, several, not found, verified", () => {
  const past = answerDeadline({ question: "Hạn nộp?", answer: "Hạn nộp 30/10/2026 [E1]. Nguồn khác ghi hạn chót 29/10/2026 [E2].", now: NOW });
  assert.deepEqual(past, { status: "SOURCE_UNVERIFIED", dates: ["2026-10-30", "2026-10-29"], past: ["2026-10-30", "2026-10-29"], several: true, today: "2026-12-19", opens: [], otherClose: [], programme: [] });
  const lines = deadlineLines(past);
  assert.match(lines[0], /^Hạn nộp chưa được xác minh\. Hạn nộp ghi trong tài liệu nguồn: 30\/10\/2026, 29\/10\/2026\.$/);
  assert.match(lines[1], /không thống nhất/);
  assert.match(lines[2], /^Hạn nộp đã qua so với hôm nay \(19\/12\/2026, giờ Việt Nam\)/);
  assert.match(lines.at(-1), /thông báo chính thức/);
  const future = answerDeadline({ question: "Khi nào?", answer: "Nộp hồ sơ trước ngày 15/01/2027 [E1].", now: NOW });
  assert.deepEqual([future.status, future.past, future.several], ["SOURCE_UNVERIFIED", [], false]);
  assert.ok(!deadlineLines(future).some((l) => l.startsWith("Hạn nộp đã qua")));
  const none = answerDeadline({ question: "Hạn nộp là bao giờ?", answer: null, now: NOW });
  assert.equal(none.status, "NOT_FOUND");
  assert.match(deadlineLines(none)[0], /Không tìm thấy hạn nộp.*Ngày công bố tài liệu không phải hạn nộp/);
  assert.equal(answerDeadline({ question: "Quyền lợi là gì?", answer: "Miễn học phí [E1].", now: NOW }), null);
  const v = answerDeadline({ question: "Hạn nộp?", answer: "x", verified: { date: "2026-11-01" }, now: NOW });
  assert.deepEqual([v.status, v.past], ["VERIFIED", ["2026-11-01"]]);
  assert.deepEqual(deadlineLines(null), []);
});

test("Explore and the programme page: no verified deadline in the approved publication", () => {
  const data = JSON.parse(readFileSync(new URL("../content/hust_r3/data.json", import.meta.url), "utf8"));
  for (const c of data.cycles) assert.deepEqual(cycleDeadline(c, NOW), { status: "NOT_VERIFIED", text: "Chưa có hạn nộp đã xác minh" }, c.id);
  assert.equal(cycleDeadline({ pub: "2026-05-14" }).status, "NOT_VERIFIED"); // a publication date is not a deadline
  assert.equal(cycleDeadline({ deadline: { date: "2026-11-01", verified: false } }).status, "NOT_VERIFIED");
  assert.deepEqual(cycleDeadline({ deadline: { date: "2026-11-01", verified: true } }, NOW), { status: "VERIFIED_PAST", text: "Hạn nộp 01/11/2026 (đã qua)" });
  assert.match(CATALOGUE_DEADLINE_NOTE, /Ngày công bố không phải hạn nộp/);
  const learner = readFileSync(new URL("../app/r3/Learner.tsx", import.meta.url), "utf8");
  const chat = readFileSync(new URL("../app/r3/Chat.tsx", import.meta.url), "utf8");
  assert.ok(learner.includes("cycleDeadline(") && learner.includes("CATALOGUE_DEADLINE_NOTE"));
  assert.ok(chat.includes("answerDeadline(") && chat.includes("deadlineLines("));
});

// D2 UAT (19/12): a window is one deadline, not a conflict; a registration-close label next to an
// explicit "hạn nộp" is shown apart; programme dates and opening dates are never deadlines.
test("UAT Minho: an application window 11/03/2026 – 10/04/2026 is opening + deadline, not 'several'", () => {
  for (const a of ["Thời gian nộp hồ sơ là từ 11/03/2026 đến 10/04/2026 [E1].", "Hạn nộp hồ sơ: 11/03/2026 – 10/04/2026 [E1]."]) {
    const n = answerDeadline({ question: "Hạn nộp là khi nào?", answer: a, now: NOW });
    assert.deepEqual([n.status, n.dates, n.opens, n.several, n.past], ["SOURCE_UNVERIFIED", ["2026-04-10"], ["2026-03-11"], false, ["2026-04-10"]], a);
    const lines = deadlineLines(n);
    assert.ok(!lines.some((l) => /không thống nhất|nhiều hạn nộp/.test(l)), a);
    assert.ok(lines.some((l) => l.startsWith("Ngày mở nhận hồ sơ ghi trong nguồn: 11/03/2026")), a);
  }
});

test("UAT Porto: 'hạn nộp 20/02/2026' stays the deadline; '31/07/2027 kết thúc đăng ký' is shown apart", () => {
  const a = "Hạn nộp hồ sơ là ngày 20/02/2026 [E1] và ngày kết thúc đăng ký là 31/07/2027 [E1].";
  assert.deepEqual(classifiedDates(a), [{ iso: "2026-02-20", kind: "DUE" }, { iso: "2027-07-31", kind: "REG_CLOSE" }]);
  const n = answerDeadline({ question: "Hạn nộp?", answer: a, now: NOW });
  assert.deepEqual([n.dates, n.otherClose, n.several, n.past], [["2026-02-20"], ["2027-07-31"], false, ["2026-02-20"]]);
  assert.ok(deadlineLines(n).some((l) => l.includes("kết thúc đăng ký") && l.includes("31/07/2027")));
  // with no explicit deadline, registration close is the deadline
  assert.deepEqual(deadlineDates("Ngày kết thúc đăng ký là 31/07/2027."), ["2027-07-31"]);
});

test("UAT: programme start/end dates and opening dates are not deadlines", () => {
  const a = "Hạn nộp 20/02/2026; ngày bắt đầu đăng ký 23/01/2026, bắt đầu trao đổi 01/09/2026 [E1]. Hạn nộp hồ sơ trước ngày 20/02/2026, thời gian thực hiện 01/09/2026 – 31/07/2027.";
  const n = answerDeadline({ question: "Hạn nộp?", answer: a, now: NOW });
  assert.deepEqual([n.dates, n.opens, n.programme, n.several], [["2026-02-20"], ["2026-01-23"], ["2026-09-01", "2027-07-31"], false]);
  const b = answerDeadline({ question: "Hạn nộp?", answer: "Ngày bắt đầu đăng ký 23/01/2026, hạn nộp 20/02/2026.", now: NOW });
  assert.deepEqual([b.dates, b.opens], [["2026-02-20"], ["2026-01-23"]]);
  assert.ok(deadlineLines(b).some((l) => l.includes("không phải hạn nộp")));
});