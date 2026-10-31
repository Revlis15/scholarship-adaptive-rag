// End-to-end smoke of the API with the BFF's own assertion signer.
// Usage: SARAG_API_URL=... SARAG_API_ASSERTION_KEY=... SMOKE_SUBJECT=<invited email> \
//        node scripts/smoke-api.mjs        (exit 0 = all checks passed)
import { signAssertion } from "../lib/assertion.mjs";

const base = (process.env.SARAG_API_URL ?? "").replace(/\/$/, "");
const key = process.env.SARAG_API_ASSERTION_KEY ?? "";
const subject = process.env.SMOKE_SUBJECT ?? "";
if (!base || !key || !subject) {
  console.error("set SARAG_API_URL, SARAG_API_ASSERTION_KEY and SMOKE_SUBJECT");
  process.exit(2);
}

const results = [];
async function check(name, fn) {
  try {
    const detail = await fn();
    results.push({ name, ok: true, detail });
  } catch (error) {
    results.push({ name, ok: false, detail: String(error?.message ?? error) });
  }
}
function expect(cond, message) {
  if (!cond) throw new Error(message);
}
const ask = (headers, body = { query: "Hồ sơ cần nộp gồm những gì?" }) =>
  fetch(`${base}/api/v1/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(body),
  });

await check("healthz", async () => {
  const r = await fetch(`${base}/healthz`);
  expect(r.status === 200, `status ${r.status}`);
  return await r.json();
});
await check("readyz demo enabled", async () => {
  const data = await (await fetch(`${base}/readyz`)).json();
  expect(data.demo_enabled === true, JSON.stringify(data));
  return data;
});
await check("no assertion -> 401", async () => {
  const r = await ask({});
  expect(r.status === 401, `status ${r.status}`);
  return r.status;
});
await check("uninvited subject -> 403", async () => {
  const r = await ask({ Authorization: `Bearer ${signAssertion("intruder@example.invalid", key)}` });
  expect(r.status === 403, `status ${r.status}`);
  return r.status;
});
await check("invited tester -> cited ANSWER with TEST_DOUBLE labels", async () => {
  const r = await ask({ Authorization: `Bearer ${signAssertion(subject, key)}` });
  const data = await r.json();
  expect(r.status === 200, `status ${r.status} ${JSON.stringify(data)}`);
  expect(data.action === "ANSWER" && data.citations.length > 0, JSON.stringify(data));
  expect(data.labels.includes("TEST_DOUBLE") && data.labels.includes("NON_BENCHMARK"), "labels");
  expect(r.headers.get("x-content-type-options") === "nosniff", "security headers");
  return { answer: data.answer, citations: data.citations.map((c) => c.label) };
});
await check("identity in body is rejected", async () => {
  const r = await ask(
    { Authorization: `Bearer ${signAssertion(subject, key)}` },
    { query: "x", principal_id: "someone@else" },
  );
  expect(r.status === 422, `status ${r.status}`);
  return r.status;
});

console.log(JSON.stringify({ base, results }, null, 2));
process.exit(results.every((r) => r.ok) ? 0 : 1);
