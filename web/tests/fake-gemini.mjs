// A local stand-in for the Gemini REST API, used by CI instead of a real key and quota.
// The question text picks the behaviour, so a browser test can trigger each failure path:
//   "[[429]]" quota error · "[[401]]" bad key · "[[500]]" provider error · "[[slow]]" timeout
//   "[[empty]]" no text · "[[blocked]]" safety block · "[[cite]]" an answer that fakes citations
//   "[[nousage]]" an answer without usageMetadata
// Anything else gets a short plain-text answer echoing the question.
import http from "node:http";

export const FAKE_KEY = "test-gemini-key-not-real";

export function startFakeGemini({ slowMs = 4000 } = {}) {
  const calls = [];
  // SEC-02-R1 evidence: how many provider calls were running at once, at most.
  const live = { now: 0, max: 0 };
  const server = http.createServer((req, res) => {
    let raw = "";
    req.on("data", (c) => { raw += c; });
    live.now++; live.max = Math.max(live.max, live.now);
    res.on("close", () => { live.now--; });
    req.on("end", () => {
      let body = {};
      try { body = JSON.parse(raw); } catch { /* bad JSON is answered below */ }
      const m = /\/models\/([^/:]+):generateContent/.exec(req.url ?? "");
      const contents = Array.isArray(body.contents) ? body.contents : [];
      const last = contents[contents.length - 1]?.parts?.map((p) => p.text).join("") ?? "";
      calls.push({ url: req.url, model: m?.[1] ?? null, key: req.headers["x-goog-api-key"] ?? null, body });
      const send = (status, obj) => { res.writeHead(status, { "content-type": "application/json" }); res.end(JSON.stringify(obj)); };
      const err = (status, message, st) => send(status, { error: { code: status, message, status: st } });
      if (req.headers["x-goog-api-key"] !== FAKE_KEY || last.includes("[[401]]")) return err(400, "API key not valid. Please pass a valid API key.", "INVALID_ARGUMENT");
      if (!m) return err(404, "not found", "NOT_FOUND");
      if (last.includes("[[429]]")) return err(429, "Resource has been exhausted (e.g. check quota).", "RESOURCE_EXHAUSTED");
      if (last.includes("[[500]]")) return err(500, "internal", "INTERNAL");
      if (last.includes("[[slow]]")) { setTimeout(() => send(200, answer("chậm")), slowMs); return; }
      if (last.includes("[[empty]]")) return send(200, { candidates: [{ content: { role: "model", parts: [] }, finishReason: "STOP" }] });
      if (last.includes("[[blocked]]")) return send(200, { promptFeedback: { blockReason: "SAFETY" } });
      if (last.includes("[[cite]]")) return send(200, answer("Theo [E1] và N1 (DOC-001), hạn nộp là ngày 01/01/2027."));
      if (last.includes("[[nousage]]")) { const a = answer("Trả lời không kèm usage."); delete a.usageMetadata; return send(200, a); }
      return send(200, answer(`Trả lời thử nghiệm cho: ${last.slice(-120)}\n- Ý thứ nhất\n- Ý thứ hai`));
    });
  });
  function answer(text) {
    return {
      candidates: [{ content: { role: "model", parts: [{ text }] }, finishReason: "STOP", index: 0 }],
      usageMetadata: { promptTokenCount: 100, candidatesTokenCount: 20, totalTokenCount: 120 },
      modelVersion: "fake",
    };
  }
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      resolve({ url: `http://127.0.0.1:${port}`, calls, live, close: () => new Promise((r) => { server.closeAllConnections?.(); server.close(() => r()); }) });
    });
  });
}
