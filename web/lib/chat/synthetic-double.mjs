// Phase 7: the chat TEST DOUBLE of the synthetic dev profile (CHAT_PROVIDER=synthetic-double).
// It exists only in an image built with SARAG_CONTENT_PROFILE=dev-synthetic:
// scripts/select-content-profile.mjs deletes this file from every other build.
// It answers through the same /api/chat path as a real provider (admit -> lease -> reserve ->
// authorize dispatch -> generate -> settle) and makes no network call. Test scenarios are chosen by
// markers in the question, so a functional test can drive capacity, timeout and error paths:
//   [[hold:N]]   wait N ms (at most 20000) before answering, keeping the slot and lease busy
//   [[timeout]]  fail with PROVIDER_TIMEOUT after the call started (usage unknown: full charge)
//   [[error]]    fail with PROVIDER_ERROR
import { ProviderError } from "./provider-error.mjs";

const MAX_HOLD_MS = 20_000;
const int = (v, d) => {
  const n = Number.parseInt(v ?? "", 10);
  return Number.isInteger(n) && n > 0 ? n : d;
};
const words = (text) => (String(text).match(/\S+/g) ?? []).length;

function wait(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new ProviderError("PROVIDER_TIMEOUT"));
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => { clearTimeout(timer); reject(new ProviderError("PROVIDER_TIMEOUT")); }, { once: true });
  });
}

export function createSyntheticDouble(env = process.env) {
  const maxOutputTokens = int(env.CHAT_MAX_OUTPUT_TOKENS, 300);
  const provider = {
    name: "synthetic-double",
    model: "synthetic-double-1",
    verifiedFree: true,
    maxOutputTokens,
    async generate({ system, messages, signal }) {
      const started = performance.now();
      const question = String(messages.at(-1)?.content ?? "");
      const metrics = (status, input, output) => ({
        provider: provider.name, model: provider.model, actualModel: null, status, requestId: null,
        latencyMs: Math.round(performance.now() - started), inputTokens: input, outputTokens: output,
        reasoningTokens: null, totalTokens: input === null || output === null ? null : input + output, estimatedUsd: 0,
      });
      const hold = /\[\[hold:(\d{1,5})\]\]/.exec(question);
      if (hold) await wait(Math.min(Number(hold[1]), MAX_HOLD_MS), signal);
      if (question.includes("[[timeout]]")) {
        const failure = new ProviderError("PROVIDER_TIMEOUT");
        failure.metrics = metrics(null, null, null);
        throw failure;
      }
      if (question.includes("[[error]]")) {
        const failure = new ProviderError("PROVIDER_ERROR");
        failure.metrics = metrics(500, null, null);
        throw failure;
      }
      // The programme in scope, if the server put one into the system prompt.
      const programme = /\[SYNTHETIC\][^\n"]{3,80}/.exec(String(system))?.[0]?.trim() ?? null;
      const text = [
        "[SYNTHETIC] Câu trả lời mẫu của synthetic-double (TEST DOUBLE, không phải mô hình AI thật).",
        programme ? `Phạm vi đang chọn: ${programme}.` : "Chưa chọn chương trình.",
        `Câu hỏi có ${words(question)} từ; lượt hội thoại thứ ${messages.filter((m) => m.role === "user").length}.`,
      ].join(" ");
      const input = words(system) + messages.reduce((n, m) => n + words(m.content), 0);
      const output = Math.min(words(text), maxOutputTokens);
      return { text, tokens: input + output, truncated: false, metrics: metrics(200, input, output) };
    },
  };
  return provider;
}
