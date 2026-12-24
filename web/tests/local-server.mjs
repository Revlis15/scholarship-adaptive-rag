// The production build on this machine, for browser tests and owner acceptance: the real pages and
// BFF, the embedded test database, fictional accounts, and a stand-in for the private API that
// replays stored answers. No model, no Google sign-in and no cloud service is reached; keys found
// in the environment are dropped. Requires `npm run build`.
//   node tests/local-server.mjs            PORT (4401), REPLAY (JSON of stored answers), STOP (file)
//   /__local/guest | /__local/account | /__local/admin   choose who the browser is
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { createRequire } from "node:module";
import { randomUUID } from "node:crypto";
import { encode } from "next-auth/jwt";
import { startDb } from "./v12-db.mjs";
import { upsertGoogleUser } from "../lib/server/store.mjs";

const web = path.resolve(import.meta.dirname, "..");
const port = Number(process.env.PORT || 4401), origin = `http://127.0.0.1:${port}`, site = "https://scholarlens.example";
for (const k of Object.keys(process.env)) if (/API_KEY|^SARAG_|^CHAT_|^NETLIFY|^K_SERVICE$/.test(k) && k !== "SARAG_PREVIEW_SOURCE_TITLES") delete process.env[k];

const para = (n, e) => `Đoạn ${n} của câu trả lời mẫu, dùng để kiểm tra giao diện và không phải thông tin học bổng. Nội dung đủ dài để phần hội thoại phải cuộn trên cả màn hình rộng lẫn điện thoại ${e}.`;
const SAMPLE = [{
  action: "ANSWER", reason: null,
  answer: [para(1, "[E3]"), para(2, "[E1][E1]"), "- Ý thứ nhất [E1]\n- Ý thứ hai [E2] [E4]", ...[3, 4, 5, 6, 7, 8].map((n) => para(n, "[E2]"))].join("\n\n"),
  cites: [
    { label: "E1", doc: "HUST-001", excerpt: "Đoạn trích mẫu thứ nhất. Hạn nộp mẫu 31/12/2027.", published: "2026-05-14", url: "https://hust.edu.vn/" },
    { label: "E2", doc: "HUST-002", excerpt: "Đoạn trích mẫu thứ hai.", published: null, url: null },
    { label: "E3", doc: "H26-NO-SUCH-SOURCE", excerpt: "Đoạn trích mẫu thứ ba.", published: "2026-03-02", url: "https://hust.edu.vn/" },
    { label: "E4", doc: "HUST-001", excerpt: "Đoạn trích mẫu thứ tư.", published: "2026-05-14", url: "https://hust.edu.vn/" },
  ],
}];
const stored = process.env.REPLAY ? JSON.parse(fs.readFileSync(process.env.REPLAY, "utf8")) : null;
const words = (s) => new Set(s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().match(/[a-z0-9]{2,}/g) ?? []);
/** The stored answer whose question shares most words with this one; otherwise an abstention. */
function pick(q) {
  if (!stored) return SAMPLE[0];
  const asked = words(q);
  const score = (a) => { const w = words(a.q); return [...w].filter((x) => asked.has(x)).length / Math.max(w.size, asked.size, 1); };
  const best = stored.map((a) => [score(a), a]).sort((a, b) => b[0] - a[0])[0];
  return best[0] >= 0.5 ? best[1] : { action: "ABSTAIN", reason: "NO_EVIDENCE", answer: null, cites: [] };
}

const INDEX = `local@${"a".repeat(64)}`;
function answer(q) {
  const a = pick(q), trace = randomUUID();
  return {
    labels: ["STAGING", "NON_BENCHMARK", "LIVE_LLM"], action: a.action, answer: a.answer, reason_code: a.reason, trace_id: trace, build_id: "local", diagnostics: {},
    citations: a.cites.map((c, i) => {
      const locator = { kind: "html", element_path: `/html/body/main/div[${i + 1}]`, capture_ref: "local" };
      const host = c.url && new URL(c.url).host;
      return {
        label: c.label, excerpt: c.excerpt, source_label: c.doc, span_refs: [locator], source: { published: c.published, url: c.url, url_kind: c.url ? "DIRECT" : null, host },
        anchor: { citation_id: `c${i}`, request_trace_id: trace, build_id: "local", chunk_id: `k${i}`, source_variant_id: c.doc, issued_at: "2026-12-24T00:00:00Z", scope_id: null, locator },
      };
    }),
    usage: { input_tokens: 100, output_tokens: 20, source: "local" }, provenance: { index_id: "local", index_ref: INDEX, documents: [...new Set(a.cites.map((c) => c.doc))] },
  };
}
const revoked = new Set();
const api = http.createServer((req, res) => {
  let raw = "";
  req.on("data", (c) => { raw += c; });
  req.on("end", () => {
    const body = JSON.parse(raw || "{}");
    const send = (status, value) => { res.writeHead(status, { "content-type": "application/json" }); res.end(JSON.stringify(value)); };
    if (req.url === "/api/v1/provenance") return send(200, { index_ref: INDEX, admitted: body.documents.filter((d) => !revoked.has(d)) });
    if (req.url !== "/api/v1/answer") return send(404, {});
    if (body.query.includes("[[quota]]")) return send(429, { error: { code: "UPSTREAM_QUOTA_EXHAUSTED" } });
    setTimeout(() => send(200, answer(body.query)), body.query.includes("[[slow]]") ? 1500 : 250);
  });
});
await new Promise((r) => api.listen(0, "127.0.0.1", r));

const db = await startDb(), secret = randomUUID();
const session = new Map();
/** The session cookie of a fictional account: "account", "account2", … or "admin". */
async function sessionFor(who) {
  if (!/^(account|admin)\d{0,2}$/.test(who ?? "")) return null;
  if (!session.has(who)) session.set(who, (async () => {
    const admin = who === "admin", sub = "local-" + who;
    const uid = await upsertGoogleUser(db.pool, { sub, email: (admin ? "quantri" : "sinhvien" + who.slice(7)) + "@example.invalid", name: admin ? "Quản trị mẫu" : "Sinh viên mẫu", avatarUrl: null });
    return "__Secure-next-auth.session-token=" + await encode({ secret, token: { uid, gsub: sub } });
  })());
  return session.get(who);
}
Object.assign(process.env, {
  NODE_ENV: "production", NEXT_TELEMETRY_DISABLED: "1", NEXTAUTH_URL: site, NEXTAUTH_SECRET: secret, GOOGLE_CLIENT_ID: "local", GOOGLE_CLIENT_SECRET: "local",
  SARAG_DATABASE_URL: db.url, CHAT_PROVIDER: "rag", SARAG_RAG_PRINCIPAL: "local@example.invalid", SARAG_API_URL: `http://127.0.0.1:${api.address().port}`,
  SARAG_API_ASSERTION_KEY: randomUUID(), SARAG_RAG_GENERATION_LABEL: "openai", SARAG_ADMIN_PREVIEW_EMAILS: "quantri@example.invalid",
  SARAG_TEST_MODE: "1", SARAG_CLIENT_IP_MODE: "netlify", SARAG_TEST_TRUST_NF_HEADER: "1",
  CHAT_GUEST_PER_MINUTE: "500", CHAT_USER_PER_MINUTE: "500", CHAT_GUEST_PER_DAY: "5000", CHAT_USER_PER_DAY: "5000", CHAT_GUEST_GLOBAL_PER_DAY: "5000", CHAT_DAILY_TOKEN_BUDGET: "100000000", CHAT_GLOBAL_INFLIGHT: "16",
});
process.chdir(web);
const app = createRequire(import.meta.url)("next")({ dev: false, hostname: "127.0.0.1", port });
await app.prepare();
const handle = app.getRequestHandler();
http.createServer(async (req, res) => {
  const as = /^\/__local\/(guest|account|admin)$/.exec(req.url ?? "")?.[1];
  if (as) return res.writeHead(302, { "set-cookie": `sl_local=${as}; Path=/; SameSite=Lax`, location: "/" }).end();
  // Tests only: make a document count as withdrawn, or allowed again.
  const mark = /^\/__local\/(revoke|admit)\/([\w-]+)$/.exec(req.url ?? "");
  if (mark) { if (mark[1] === "revoke") revoked.add(mark[2]); else revoked.delete(mark[2]); return res.writeHead(204).end(); }
  const who = await sessionFor(req.headers["x-survey"] ?? /sl_local=(\w+)/.exec(req.headers.cookie ?? "")?.[1]);
  if (who) req.headers.cookie = who; else delete req.headers.cookie;
  // Each test browser is its own guest (one question at a time is allowed per guest address).
  req.headers["x-nf-client-connection-ip"] = `198.51.100.${Number(req.headers["x-client"]) || 1}`;
  if (req.headers.origin === origin) req.headers.origin = site; // the site is configured as https
  handle(req, res);
}).listen(port, "127.0.0.1", () => console.log("ready " + origin));
if (process.env.STOP) setInterval(() => { if (fs.existsSync(process.env.STOP)) process.exit(0); }, 800);
