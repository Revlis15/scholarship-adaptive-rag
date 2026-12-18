// PDA-05/06: guest seal integrity at the edges (what is sealed is exactly what history carries)
// and the plain lines shown for premise findings. Product QA only; no research data.
import { test } from "node:test";
import assert from "node:assert/strict";
import { signGuestRef, verifyGuestRef } from "../lib/chat/guest-ref.mjs";
import { CHAT_LIMITS, parseChatRequest, trimHistory } from "../lib/chat/policy.mjs";
import { HISTORY_MESSAGE_CHARS, fitRagHistory } from "../lib/chat/answer-provenance.mjs";
import { HISTORY, guestHistory } from "../lib/chat/chat-client.mjs";
import { premiseLines } from "../lib/r3/premise.mjs";

const SECRET = "s".repeat(48);
const INDEX = `sl-product-hust-strict79-bgem3-v1@${"a".repeat(64)}`;
const INDEX2 = `sl-product-hust-strict79-bgem3-v2@${"b".repeat(64)}`;
const NOW = Date.now();
const seal = (content, docs = ["HUST-040"], index = INDEX) => signGuestRef({ secret: SECRET, index, docs, content, now: NOW });

/** What the route does with a guest's history: verify each sealed turn, then the limits and F2 fit. */
function routeHistory(browserHistory, query = "Câu hỏi tiếp?") {
  const parsed = parseChatRequest({ message: query, history: browserHistory });
  assert.equal(parsed.ok, true, JSON.stringify(parsed));
  const verified = parsed.value.history.map((h) => {
    const v = h.role === "assistant" && h.ref ? verifyGuestRef({ secret: SECRET, ref: h.ref, content: h.content, now: NOW }) : null;
    return v ? { role: h.role, content: h.content, sources: v.docs, index: v.index } : { role: h.role, content: h.content };
  });
  return fitRagHistory(trimHistory(verified), query);
}

test("limits agree: client, policy and provenance all carry the same 1500 characters", () => {
  assert.equal(HISTORY.messageChars, HISTORY_MESSAGE_CHARS);
  assert.equal(CHAT_LIMITS.historyMessageChars, HISTORY_MESSAGE_CHARS);
  assert.equal(HISTORY.messages, CHAT_LIMITS.historyMessages);
  assert.equal(HISTORY.totalChars, CHAT_LIMITS.historyTotalChars);
});

test("long answer: the sealed prefix is exactly the text history carries; the rest never travels", () => {
  const answer = "Đoạn **markdown** [E1]\n\n- mục 1\n- mục 2\n" + "x".repeat(3000);
  const ref = seal(answer);
  const [sent] = guestHistory([{ q: "Hỏi", a: answer, ref }]).slice(1);
  assert.equal(sent.content.length, 1500);
  assert.equal(sent.content, answer.slice(0, 1500));
  const out = routeHistory([{ role: "user", content: "Hỏi" }, sent]);
  assert.equal(out[1].content, answer.slice(0, 1500));
  assert.deepEqual(out[1].sources, ["HUST-040"]);
  // a browser that appends to the sealed prefix, or sends another prefix, loses the provenance
  for (const content of [answer.slice(0, 1499) + "y", answer.slice(1, 1501), answer.slice(0, 1499)]) {
    assert.equal(verifyGuestRef({ secret: SECRET, ref, content, now: NOW }), null);
  }
});

test("a surrogate pair cut at the 1500 boundary verifies the same on both sides", () => {
  const answer = "a".repeat(1499) + "😀" + "tail";
  const ref = seal(answer);
  const [, sent] = guestHistory([{ q: "Hỏi", a: answer, ref }]);
  assert.equal(sent.content.length, 1500);
  assert.ok(verifyGuestRef({ secret: SECRET, ref, content: sent.content, now: NOW }));
});

test("no normalisation: another Unicode form or changed whitespace is not the sealed text", () => {
  const nfc = "Điều kiện: GPA ≥ 2.5 ở Nhật Bản [E1].";
  const ref = seal(nfc);
  assert.ok(verifyGuestRef({ secret: SECRET, ref, content: nfc, now: NOW }));
  for (const content of [nfc.normalize("NFD"), ` ${nfc}`, nfc + "\n", nfc.replace(" ", "  ")]) {
    assert.equal(verifyGuestRef({ secret: SECRET, ref, content, now: NOW }), null, JSON.stringify(content));
  }
  // and the policy passes the content through unchanged (no trim, no normalisation)
  const parsed = parseChatRequest({ message: "q", history: [{ role: "user", content: "u" }, { role: "assistant", content: ` ${nfc}\n`, ref }] });
  assert.equal(parsed.value.history[1].content, ` ${nfc}\n`);
});

test("1, 2, 3, 5 and 10 turns: only the newest that fit travel; each keeps its own seal", () => {
  for (const turns of [1, 2, 3, 5, 10]) {
    const pairs = Array.from({ length: turns }, (_, i) => {
      const a = `Trả lời ${i} [E1].`;
      return { q: `Hỏi ${i}`, a, ref: seal(a, [`DOC-${i}`]) };
    });
    const out = routeHistory(guestHistory(pairs));
    const assistants = out.filter((m) => m.role === "assistant");
    assert.equal(assistants.length, Math.min(turns, CHAT_LIMITS.historyMessages / 2), `turns=${turns}`);
    for (const m of assistants) assert.deepEqual(m.sources, [`DOC-${m.content.match(/\d+/)[0]}`]);
  }
});

test("many citations: a seal carries at most the dependency limit and the set is never cut", () => {
  const docs = Array.from({ length: 64 }, (_, i) => `DOC-${i}`);
  const ref = seal("A [E1]", docs);
  assert.ok(ref);
  assert.equal(verifyGuestRef({ secret: SECRET, ref, content: "A [E1]", now: NOW }).docs.length, 64);
  assert.equal(seal("A [E1]", [...docs, "DOC-64"]), null);
});

test("two guests: a seal vouches only for its own text; swapping seals verifies nothing", () => {
  const a1 = "Khách 1 [E1].";
  const a2 = "Khách 2 [E1].";
  const r1 = seal(a1, ["DOC-1"]);
  const r2 = seal(a2, ["DOC-2"]);
  assert.equal(verifyGuestRef({ secret: SECRET, ref: r1, content: a2, now: NOW }), null);
  assert.equal(verifyGuestRef({ secret: SECRET, ref: r2, content: a1, now: NOW }), null);
  const out = routeHistory([{ role: "user", content: "q" }, { role: "assistant", content: a1, ref: r2 }]);
  assert.deepEqual(out, []); // the unverified answer is left out with its question
});

test("index change: the seal keeps its index; the request carries it for the API to drop", () => {
  const ref = seal("A [E1]", ["DOC-1"], INDEX2);
  const out = routeHistory([{ role: "user", content: "q" }, { role: "assistant", content: "A [E1]", ref }]);
  assert.equal(out[1].index, INDEX2); // the API compares it with the served index (F2)
});

test("key rotation and expiry: every earlier seal stops verifying (fail safe)", () => {
  const ref = seal("A [E1]");
  assert.equal(verifyGuestRef({ secret: "r".repeat(48), ref, content: "A [E1]", now: NOW }), null);
  assert.equal(verifyGuestRef({ secret: SECRET, ref, content: "A [E1]", now: NOW + 5 * 3600 * 1000 }), null);
});

test("the seal payload holds only the index, document IDs, a hash and an expiry", () => {
  const ref = seal("Nội dung có email a@b.c và đường dẫn C:\\x [E1].");
  const payload = JSON.parse(Buffer.from(ref.split(".")[1], "base64url").toString("utf8"));
  assert.deepEqual(Object.keys(payload).sort(), ["d", "e", "h", "i"]);
  assert.match(payload.h, /^[0-9a-f]{64}$/);
  assert.ok(!ref.includes(SECRET) && !JSON.stringify(payload).includes("@b.c"));
});

test("premise lines: a country conflict states the verified fact and asks", () => {
  const lines = premiseLines({ premise: [{ kind: "COUNTRY", programme: "Chương trình A", verified: "Nhật Bản", asked: ["Hàn Quốc"] }] });
  assert.deepEqual(lines, ["Theo danh mục đã xác minh, «Chương trình A» ở Nhật Bản, không phải Hàn Quốc. Bạn muốn tìm hiểu chương trình này, hay một chương trình tại Hàn Quốc?"]);
});

test("premise lines: notes, type conflicts; unknown or malformed findings are left out", () => {
  const lines = premiseLines({
    premise: [
      { kind: "PROGRAMME_TYPE", programme: "B", verified: "exchange", asked: "degree" },
      { kind: "CYCLE_YEAR", programme: "B", verified: ["2026", "2027"], asked: [2024] },
      { kind: "AUDIENCE", programme: "B", verified: "Đại học năm 3–4" },
      { kind: "COUNTRY_NOT_IN_CATALOGUE", asked: ["Ấn Độ"] },
      { kind: "SOMETHING_NEW", verified: "x" },
      { kind: "COUNTRY", programme: "B", verified: { x: 1 }, asked: [] },
      { kind: "PROGRAMME_TYPE", programme: "B", verified: "<script>", asked: "degree" },
    ],
  });
  assert.equal(lines.length, 4);
  assert.match(lines[0], /chương trình trao đổi, không phải chương trình học lấy bằng/);
  assert.match(lines[1], /chỉ có kỳ 2026, 2027; câu hỏi nhắc năm 2024/);
  assert.equal(premiseLines(undefined).length, 0);
  assert.equal(premiseLines({}).length, 0);
});
