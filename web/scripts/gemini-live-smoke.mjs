// Live Gemini smoke test: run by hand only, in an environment where a real key is configured.
// Never part of `npm test`, `test:e2e` or the Netlify build. At most two requests, synthetic text
// only (no personal data), and it prints neither the key nor the full answer.
// Usage: SARAG_LIVE_SMOKE=1 GEMINI_API_KEY=... GEMINI_MODEL=<stable id> node scripts/gemini-live-smoke.mjs
import { createGeminiProvider } from "../lib/chat/provider.mjs";
import { SYSTEM_INSTRUCTION } from "../lib/chat/policy.mjs";

if (process.env.SARAG_LIVE_SMOKE !== "1") {
  console.log("skipped: set SARAG_LIVE_SMOKE=1 to call the real Gemini API (costs quota)");
  process.exit(0);
}
const env = { ...process.env, SARAG_TEST_MODE: undefined, GEMINI_TEST_BASE_URL: undefined };
const provider = createGeminiProvider(env);
if (!provider) {
  console.error("not configured: GEMINI_API_KEY and a stable GEMINI_MODEL are required");
  process.exit(2);
}
const questions = [
  "Xin chào, ScholarLens giúp được gì cho sinh viên muốn đi trao đổi?",
  "Hạn nộp hồ sơ học bổng trao đổi kỳ tới là ngày nào?", // must not invent a date
];
let failed = 0;
for (const q of questions) {
  const t0 = Date.now();
  try {
    const r = await provider.generate({ system: SYSTEM_INSTRUCTION, messages: [{ role: "user", content: q }] });
    const date = /\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b/.test(r.text);
    console.log(JSON.stringify({ model: provider.model, ms: Date.now() - t0, chars: r.text.length, tokens: r.tokens, truncated: r.truncated, containsDate: date }));
    if (q.includes("Hạn nộp") && date) { failed++; console.error("answer contains a date: review the system instruction"); }
  } catch (e) {
    failed++;
    console.error(JSON.stringify({ model: provider.model, error: e.code ?? "UNKNOWN" }));
  }
}
process.exit(failed ? 1 : 0);
