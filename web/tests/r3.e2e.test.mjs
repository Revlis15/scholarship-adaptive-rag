// The R3 page on the real build (`next start`, production): access control of the HUST snapshot,
// the admin split, and the same-origin chat check with a real next-auth session cookie against
// a stub backend. No Google secrets. Requires `npm run build` first.
// v1.2 (docs/decisions/V1_2_PUBLIC_ACCESS_DECISION.md): the page is public. A guest and any
// non-admin account get the public projection; an account is real only when the database knows
// it, so sessions here carry the account ID and Google subject of rows in a local test database.
// Assertions changed by that decision are marked "v1.2:" with the reason.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import { createRequire } from "node:module";
import path from "node:path";
import { encode } from "next-auth/jwt";
import { ACCESS_LINK_MARKERS } from "../scripts/access-markers.mjs";
import { startDb } from "./v12-db.mjs";
import { upsertGoogleUser } from "../lib/server/store.mjs";

const require = createRequire(import.meta.url);
const NEXT_BIN = require.resolve("next/dist/bin/next");
const WEB_DIR = path.resolve(import.meta.dirname, "..");
const SITE = "https://scholarlens.example";
const SECRET = "test-only-nextauth-secret-0123456789abcdef";
const KEY = "test-only-assertion-key-0123456789abcdef";
const LEARNER = "tester@example.com";
const ADMIN = "admin@example.com";
const COOKIE = "__Secure-next-auth.session-token";
// HUST facts that must never be readable without a session.
const SNAPSHOT_SENTINELS = ["HUST-007", "DOC-005", "12044/QĐ", "Erasmus+ ICM"];
const ADMIN_SENTINELS = ["ISS-002", "10.04.2025", "15th of April", "12510641a9ae", "DATE_ANOMALY"];

let backend;
let server;
let db;
const accounts = {};
const seen = [];
const stubAnswer = {
  labels: ["STAGING", "SYNTHETIC_ONLY", "TEST_DOUBLE", "NON_BENCHMARK"],
  action: "ABSTAIN",
  answer: null,
  citations: [],
  reason_code: "NO_EVIDENCE",
  trace_id: "t",
  build_id: "b",
  diagnostics: {},
};

async function session(email) {
  const a = accounts[email]; // v1.2: a known account carries its ID and Google subject
  const token = await encode({ token: { email, name: email, sub: a?.gsub ?? email, ...(a ? { uid: a.id, gsub: a.gsub } : {}) }, secret: SECRET });
  return `${COOKIE}=${token}`;
}

const appEnv = (extra) => {
  const env = {
    ...process.env,
    NODE_ENV: "production",
    NEXT_TELEMETRY_DISABLED: "1",
    NEXTAUTH_URL: SITE,
    NEXTAUTH_SECRET: SECRET,
    GOOGLE_CLIENT_ID: "test-client-id",
    GOOGLE_CLIENT_SECRET: "test-client-secret",
    SARAG_ALLOWED_EMAILS: `${LEARNER},${ADMIN}`,
    SARAG_ADMIN_PREVIEW_EMAILS: ADMIN,
    SARAG_API_URL: `http://127.0.0.1:${backend.address().port}`,
    SARAG_API_ASSERTION_KEY: KEY,
    SARAG_DATABASE_URL: db.url,
    ...extra,
  };
  delete env.SARAG_LOCAL_PREVIEW;
  for (const [k, v] of Object.entries(extra)) if (v === undefined) delete env[k];
  return env;
};

async function startApp(port, env) {
  const child = spawn(process.execPath, [NEXT_BIN, "start", "-p", String(port), "-H", "127.0.0.1"], { cwd: WEB_DIR, env, stdio: "ignore" });
  const base = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 120; i++) {
    try {
      if ((await fetch(`${base}/api/auth/providers`)).ok) return { child, base };
    } catch { /* not listening yet */ }
    await new Promise((r) => setTimeout(r, 500));
  }
  child.kill();
  throw new Error("next start did not become ready");
}

before(async () => {
  db = await startDb();
  for (const email of [LEARNER, ADMIN]) {
    const gsub = "google-" + email;
    accounts[email] = { id: await upsertGoogleUser(db.pool, { sub: gsub, email, name: email, avatarUrl: null }), gsub };
  }
  backend = http.createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
      seen.push({ url: req.url, auth: req.headers.authorization, body });
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify(stubAnswer));
    });
  });
  await new Promise((r) => backend.listen(0, "127.0.0.1", r));
  server = await startApp(3213, appEnv({}));
});
after(async () => {
  server?.child.kill();
  backend?.close();
  await db?.stop();
});

const page = async (cookie) => (await fetch(server.base, { headers: cookie ? { cookie } : {} })).text();

// v1.2: was "without a session the page offers Google sign-in and holds no HUST metadata". The owner
// decision makes the page public: a guest gets the public projection and an optional sign-in button,
// and still no admin data.
test("without a session the page is public: public HUST metadata, optional sign-in, no admin data", async () => {
  const html = await page();
  assert.match(html, /Đăng nhập bằng Google/);
  for (const s of SNAPSHOT_SENTINELS) assert.ok(html.includes(s), s);
  for (const s of ADMIN_SENTINELS) assert.ok(!html.includes(s), s);
});

// v1.2: was "a session outside the allowlist gets the same page". It still gets the same page as a
// guest: a session the database does not know is not an account.
test("a session the database does not know gets the guest page, also when it was issued earlier", async () => {
  const html = await page(await session("former@example.com"));
  assert.match(html, /Đăng nhập bằng Google/);
  assert.ok(!html.includes("former@example.com"));
  for (const s of ADMIN_SENTINELS) assert.ok(!html.includes(s), s);
});

test("the public static bundle holds no HUST metadata or anomaly data", () => {
  const root = path.join(WEB_DIR, ".next", "static");
  const files = fs.readdirSync(root, { recursive: true }).map((f) => path.join(root, String(f))).filter((f) => fs.statSync(f).isFile());
  assert.ok(files.length > 0);
  for (const file of files) {
    if (file.endsWith(".woff2")) continue;
    const text = fs.readFileSync(file, "utf8");
    for (const s of [...SNAPSHOT_SENTINELS, ...ADMIN_SENTINELS]) assert.ok(!text.includes(s), `${s} in ${file}`);
  }
});

test("a learner gets the snapshot but not the admin data", async () => {
  const html = await page(await session(LEARNER));
  assert.ok(html.includes("HUST-007"));
  for (const s of ADMIN_SENTINELS) assert.ok(!html.includes(s), s);
});

test("an admin-preview account also gets the admin data", async () => {
  const html = await page(await session(ADMIN));
  for (const s of ADMIN_SENTINELS) assert.ok(html.includes(s), s);
});

test("no access-carrying link reaches the browser", async () => {
  const html = await page(await session(ADMIN));
  assert.ok(!html.includes("sharepoint.com"));
  assert.ok(!html.includes("Action=downloadfile"));
});

test("no access-carrying link is in any deployed build file, server chunks and source maps included", () => {
  const root = path.join(WEB_DIR, ".next");
  const files = fs.readdirSync(root, { recursive: true }).map(String)
    .filter((rel) => rel !== "cache" && !rel.startsWith(`cache${path.sep}`))
    .map((rel) => path.join(root, rel))
    .filter((f) => fs.statSync(f).isFile() && !f.endsWith(".woff2"));
  assert.ok(files.some((f) => f.includes(`${path.sep}server${path.sep}`) && f.endsWith(".map")), "server source maps were scanned");
  for (const file of files) {
    const text = fs.readFileSync(file, "utf8").toLowerCase();
    for (const marker of ACCESS_LINK_MARKERS) assert.ok(!text.includes(marker), `${marker} in ${path.relative(WEB_DIR, file)}`);
  }
});

// beta.4: the acceptance server (tests/local-server.mjs) has account switches and stored answers.
// None of it, and no fictional dataset, may be part of what is deployed.
test("the build holds no acceptance server, stored or sample answer, test account or synthetic dataset", () => {
  const root = path.join(WEB_DIR, ".next");
  const synthetic = JSON.parse(fs.readFileSync(path.join(WEB_DIR, "content/dev_synthetic/data.json"), "utf8")).programmes.map((p) => p.name);
  const markers = ["/__local", "sl_local", "x-survey", "[[quota]]", "[[slow]]", "câu trả lời mẫu, dùng để kiểm tra", "Sinh viên mẫu", "sinhvien@example", "quantri@example",
    "tests/local-server", "createSyntheticDouble", ...synthetic];
  assert.ok(synthetic.length > 0);
  const files = fs.readdirSync(root, { recursive: true }).map(String)
    .filter((rel) => rel !== "cache" && !rel.startsWith(`cache${path.sep}`))
    .map((rel) => path.join(root, rel)).filter((f) => fs.statSync(f).isFile() && !f.endsWith(".woff2"));
  for (const file of files) {
    const text = fs.readFileSync(file, "utf8");
    for (const m of markers) assert.ok(!text.includes(m), `${m} in ${path.relative(WEB_DIR, file)}`);
  }
});

// The RSC payload escapes quotes, so it is read back as plain JSON text before matching.
const urlInPayload = (html, id) => {
  const m = new RegExp(`"id":"${id}".*?"url":(null|"[^"]*")`).exec(html.replaceAll('\\"', '"'));
  assert.ok(m, `${id} is in the payload`);
  return m[1];
};

// A source record, not a cycle with the same ID: records carry a title after the programme ID.
const recordIn = (html, id) => new RegExp(`"id":"${id}","pid":"[^"]*","title"`).test(html.replaceAll('\\"', '"'));

// V12-SEC-01: was "the withheld sources stay listed for every audience, with no link". The admin
// projection still lists them without a link. The public projection (guests and every non-admin
// account) publishes only the records of the publication manifest: these six, all PENDING or
// REJECTED, are not in it, so neither the record nor a link reaches those pages.
test("the withheld sources stay listed, without a link, for admin only; the public payload has no such record", async () => {
  const adminPage = await page(await session(ADMIN));
  for (const id of ["DOC-017", "DOC-020", "DOC-023", "DOC-024", "DOC-025", "HUST-026"]) assert.equal(urlInPayload(adminPage, id), "null", `${id} for admin`);
  for (const email of [null, LEARNER]) {
    const html = await page(email ? await session(email) : undefined);
    assert.ok(recordIn(html, "DOC-005"), "control: a published record is found");
    for (const id of ["DOC-017", "DOC-020", "DOC-023", "DOC-024", "DOC-025", "HUST-026"]) assert.ok(!recordIn(html, id), `${id} for ${email}`);
  }
  // v1.2: the three links labelled "not verified" stay for the admin projection only. The public
  // projection (guests and every non-admin account) shows a link only when it is VERIFIED.
  const admin = await page(await session(ADMIN));
  for (const id of ["DOC-016", "V21-016", "V21-018"]) assert.notEqual(urlInPayload(admin, id), "null", `${id} for admin`);
  for (const email of [null, LEARNER]) {
    const html = await page(email ? await session(email) : undefined);
    for (const id of ["DOC-016", "V21-016", "V21-018"]) assert.equal(urlInPayload(html, id), "null", `${id} for ${email}`);
  }
});

test("the link audit status reaches the page in its safe form only", async () => {
  for (const email of [null, LEARNER, ADMIN]) {
    const html = (await page(email ? await session(email) : undefined)).replaceAll('\\"', '"');
    const audit = (id) => new RegExp(`"id":"${id}".*?"linkAudit":(null|\\{[^}]*\\})`).exec(html)?.[1];
    // v1.2: an unverified link and its audit reach the admin projection only.
    // V12-SEC-01: link-audit metadata is not in the publication manifest, so the public payload
    // carries none at all (it was the VERIFIED audit of HUST-001 for every audience before).
    assert.equal(audit("DOC-016"), email === ADMIN ? '{"status":"NOT_VERIFIED","date":"2026-11-05","reasonCode":"ARCHIVE_MATCH_TITLE_BELOW_THRESHOLD"}' : "null");
    assert.equal(audit("HUST-001"), email === ADMIN ? '{"status":"VERIFIED","date":"2026-11-05","reasonCode":null}' : "null");
    if (email === ADMIN) assert.equal(audit("DOC-017"), "null");
    else assert.ok(!/"linkAudit":\{/.test(html), "no link-audit object in the public payload");
    // The policy's free text, hashes and hosts stay on the server.
    for (const s of ["the record title overlaps", "mustWithhold", "reviewKind", "STRUCTURAL_THEN"]) assert.ok(!html.includes(s), s);
  }
});

test("the first ISS-002 line keeps the source's year and weekday, for admin accounts only", async () => {
  const admin = await page(await session(ADMIN));
  assert.ok(admin.includes("10.04.2025 (Thứ Sáu)"));
  assert.ok(!admin.includes("10.04.2026"));
  assert.ok(admin.includes("CONFLICT_CANDIDATE"));
  const learner = await page(await session(LEARNER));
  for (const s of ["10.04.2025", "Thứ Sáu)", "CONFLICT_CANDIDATE"]) assert.ok(!learner.includes(s), s);
});

test("fields the screens do not use are not in any page payload", async () => {
  for (const email of [LEARNER, ADMIN]) {
    const html = await page(await session(email));
    for (const s of ["excluded", "kind_contains", "default:học bổng"]) assert.ok(!html.includes(s), `${s} for ${email}`);
  }
});

// Controlled delta from the R3 producer output, SHA-256 49ebeb09...98a0, recorded with reasons in
// content/hust_r3/SNAPSHOT_MANIFEST.json (since HUST-R3-META-2.1.1): the links of DOC-023 and DOC-024
// removed (F-02), those of DOC-017, DOC-020, DOC-025 and HUST-026 removed (owner decision after the
// F-01 audit, HUST-R3-META-2.1.3), fields no screen reads dropped, and docs[].linkAudit added (UX-01,
// HUST-R3-META-2.1.4). HUST-R3-META-2.2.1 adds the product corpus refresh of 2026-12-24 (10
// programmes, 11 cycles, 15 sources); earlier records are unchanged. Change this pin only with a new export
// and a new manifest entry, never to make a failing test pass.
test("the served data is the exported candidate snapshot, and the manifest records it", () => {
  const bytes = fs.readFileSync(path.join(WEB_DIR, "content/hust_r3/data.json"));
  const sha = createHash("sha256").update(bytes).digest("hex");
  assert.equal(sha, "886f0e506bbf295903e3601ac224207aeb894e219cc71e4f0fbe15d04ad31488");
  const manifest = JSON.parse(fs.readFileSync(path.join(WEB_DIR, "content/hust_r3/SNAPSHOT_MANIFEST.json"), "utf8"));
  assert.equal(manifest.files["data.json"], sha);
  assert.deepEqual(manifest.controlledDelta.urlsWithheld.map((x) => x.id).sort(), ["DOC-017", "DOC-020", "DOC-023", "DOC-024", "DOC-025", "HUST-026"]);
});

// F-03: session, then invite list, then admin list. Each line is a separate server configuration.
for (const [port, name, env, expectAdmin] of [
  [3221, "no admin list: nobody is admin", { SARAG_ADMIN_PREVIEW_EMAILS: undefined }, false],
  [3222, "empty admin list: nobody is admin", { SARAG_ADMIN_PREVIEW_EMAILS: "" }, false],
  // v1.2: was "admin-listed but not invited: sign-in page only". The invite list no longer gates the
  // page; admin rights come from the admin list alone, for a signed-in account the database knows.
  [3223, "admin-listed: admin; the retired invite list changes nothing", { SARAG_ALLOWED_EMAILS: LEARNER }, true],
  // v1.2: was "...: no session stays signed out" with the sign-in page; now the public guest page.
  [3224, "local preview flag in production: no session stays a guest, never admin", { SARAG_LOCAL_PREVIEW: "1", SARAG_ADMIN_PREVIEW_EMAILS: "local-preview@localhost" }, undefined],
]) {
  test(`admin preview config, ${name}`, async () => {
    const app = await startApp(port, { ...appEnv(env), ...(env.SARAG_LOCAL_PREVIEW ? { SARAG_LOCAL_PREVIEW: env.SARAG_LOCAL_PREVIEW } : {}) });
    try {
      const get = async (cookie) => (await fetch(app.base, { headers: cookie ? { cookie } : {} })).text();
      if (expectAdmin === undefined) {
        const html = await get();
        assert.match(html, /Đăng nhập bằng Google/);
        assert.ok(!html.includes("local-preview@localhost"));
        for (const s of ADMIN_SENTINELS) assert.ok(!html.includes(s), s);
        return;
      }
      const html = await get(await session(ADMIN));
      if (expectAdmin === true) {
        for (const s of ADMIN_SENTINELS) assert.ok(html.includes(s), s);
        return;
      }
      assert.ok(html.includes("HUST-007"));
      for (const s of ADMIN_SENTINELS) assert.ok(!html.includes(s), s);
    } finally {
      app.child.kill();
    }
  });
}

// beta.4 B13: /api/ask is removed. The signed dispatch and the forwarded body of the remaining path are
// covered by tests/multi-llm.test.mjs, tests/phase8.test.mjs and tests/rag-history.e2e.test.mjs.
test("the removed /api/ask answers 404 with or without a session, and nothing reaches the backend", async () => {
  const count = seen.length;
  for (const cookie of [undefined, await session(LEARNER)]) {
    const r = await fetch(`${server.base}/api/ask`, { method: "POST", headers: { "Content-Type": "application/json", Origin: SITE, ...(cookie ? { cookie } : {}) }, body: JSON.stringify({ query: "Hồ sơ?" }) });
    assert.equal(r.status, 404);
  }
  assert.equal(seen.length, count);
});

test("Chat path: a valid session does not bypass CSRF", async () => {
  const count = seen.length;
  const r = await fetch(`${server.base}/api/chat`, { method: "POST", headers: { "Content-Type": "application/json", Origin: "https://evil.example", cookie: await session(LEARNER) }, body: JSON.stringify({ message: "x" }) });
  assert.equal(r.status, 403);
  assert.equal(seen.length, count); // the backend was never called
});

test("security headers stay on the R3 page", async () => {
  const r = await fetch(server.base, { headers: { cookie: await session(LEARNER) } });
  assert.match(r.headers.get("content-security-policy") ?? "", /connect-src 'self'/);
  assert.equal(r.headers.get("x-frame-options"), "DENY");
  assert.match(r.headers.get("x-robots-tag") ?? "", /noindex/);
});
