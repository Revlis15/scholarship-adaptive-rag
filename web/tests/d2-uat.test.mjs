// D2 UAT (19/12, 11:29Z): the first question after a cold start of the API failed. The API started
// (5.8 s) and preloaded (38.9 s) inside the request, retrieval took ~3 s, and the API then had less
// than 3 s of the caller's window left, so it did not call Gemini (DEADLINE_TOO_SHORT, charged 0).
// The page said "Dịch vụ AI phản hồi quá lâu". Now: a distinct code, plain words, one automatic retry.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { mapAnswerFailure } from "../lib/chat/rag-provider.mjs";
import { PROVIDER_CODES } from "../lib/chat/provider-error.mjs";

test("DEADLINE_TOO_SHORT is PROVIDER_WARMING (model not called, charged 0); a real timeout stays PROVIDER_TIMEOUT", () => {
  const warm = mapAnswerFailure(504, "DEADLINE_TOO_SHORT");
  assert.deepEqual([warm.code, warm.modelNotCalled, warm.retryAfter], ["PROVIDER_WARMING", true, 1]);
  assert.ok(PROVIDER_CODES.includes("PROVIDER_WARMING"));
  const late = mapAnswerFailure(504, "UPSTREAM_TIMEOUT");
  assert.deepEqual([late.code, late.modelNotCalled], ["PROVIDER_TIMEOUT", undefined]);
  assert.equal(mapAnswerFailure(504, undefined).code, "PROVIDER_TIMEOUT");
});

test("route: PROVIDER_WARMING is 503 and the warning log says whether the model was called", () => {
  const route = readFileSync(new URL("../app/api/chat/route.ts", import.meta.url), "utf8");
  assert.match(route, /PROVIDER_WARMING: 503/);
  assert.match(route, /event: "chat_provider", code, modelNotCalled/);
});

test("page: plain words, and exactly one automatic retry of the original turn (never of a retry)", () => {
  const model = readFileSync(new URL("../lib/r3/model.ts", import.meta.url), "utf8");
  assert.match(model, /PROVIDER_WARMING: "Hệ thống vừa khởi động[^"]*AI chưa được gọi[^"]*không bị tính vào hạn mức AI\."/);
  const ctl = readFileSync(new URL("../app/r3/controller.ts", import.meta.url), "utf8");
  assert.match(ctl, /out\.code === "PROVIDER_WARMING" && retryOf == null\) queueMicrotask\(\(\) => this\.retry\(t\)\)/);
  // retry() refuses a turn already retried and any send while one is pending
  assert.match(ctl, /if \(!failed \|\| this\.S\.chat\.pending \|\| failed\.retried\) return;/);
  const chat = readFileSync(new URL("../app/r3/Chat.tsx", import.meta.url), "utf8");
  assert.match(chat, /err\.code === "PROVIDER_WARMING" && t\.retryOf == null[\s\S]{0,80}Đang tự động thử lại/);
});
