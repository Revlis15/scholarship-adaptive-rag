import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

// Transpile the actual client controller and resolve Next aliases for Node's test runner.
function moduleUrl(file) {
  const source = readFileSync(new URL(file, import.meta.url), "utf8");
  const js = ts.transpileModule(source, {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
  }).outputText;
  return "data:text/javascript;base64," + Buffer.from(js.replaceAll(/"@\/([^"]+)"/g, (_, path) =>
    JSON.stringify(path === "lib/r3/model" ? moduleUrl("../lib/r3/model.ts") :
      new URL("../" + path, import.meta.url).href))).toString("base64");
}

const { Controller } = await import(moduleUrl("../app/r3/controller.ts"));

test("only the current history read may replace the chat", async (t) => {
  const pending = [];
  t.mock.method(globalThis, "fetch", (url, { signal, method }) => {
    if (method === "DELETE") return Promise.resolve(Response.json({}));
    if (url === "/api/threads") return Promise.resolve(Response.json({ threads: [] }));
    // Ignore abort to simulate cancellation after response headers arrived.
    return new Promise(resolve => pending.push({ signal, resolve }));
  });
  const ctl = new Controller({ D: { ui: {} } }, false);
  ctl.S.r = "chat";
  const complete = (i) => pending[i].resolve(Response.json({ thread: { messages: [] } }));
  const a = ctl.openThread("a"), b = ctl.openThread("b");
  complete(1);
  await b;
  complete(0);
  await a;
  assert.ok(pending[0].signal.aborted);
  assert.equal(ctl.S.chat.threadId, "b");
  const broken = ctl.openThread("unavailable");
  pending.at(-1).resolve(Response.json({}, { status: 503 }));
  await broken;
  assert.equal(ctl.S.chat.threadId, "b");
  const retry = ctl.openThread("retry");
  complete(pending.length - 1);
  await retry;
  assert.equal(ctl.S.chat.threadId, "retry");
  for (const cancel of [() => ctl.newChat(), () => ctl.deleteThread("x"),
                        () => ctl.clearHistory(), () => ctl.unmount()]) {
    const request = ctl.openThread("x");
    await cancel();
    assert.ok(pending.at(-1).signal.aborted);
    complete(pending.length - 1);
    await request;
    assert.equal(ctl.S.chat.threadId, null);
  }
});

test("restoring history pairs adjacent roles and checks scope against current metadata", async (t) => {
  const messages = [
    { role: "assistant", content: "orphan" },
    { role: "user", content: "incomplete" },
    { role: "user", content: "first", programmeId: "p", cycleId: "other" },
    { role: "assistant", content: "one", truncated: false },
    { role: "user", content: "second", programmeId: "p", cycleId: "c" },
    { role: "assistant", content: "two", provider: "gemini", sources: [{ label: "1", source: "fixture" }] },
    { role: "user", content: "pending" },
  ];
  t.mock.method(globalThis, "fetch", async () => Response.json({ thread: { messages } }));
  const ctl = new Controller({
    D: { ui: {} }, byProg: { p: {} }, byCycle: { other: { pid: "q" }, c: { pid: "p" } },
    makeCtx: (q, pid, cid) => ({ q, pid, cid }),
  }, false);
  ctl.S.r = "chat";
  await ctl.openThread("thread");
  const [first, second] = ctl.S.chat.turns;
  assert.equal(ctl.S.chat.turns.length, 2);
  assert.deepEqual(first.ctx, { q: "first", pid: "p", cid: null });
  assert.equal(first.gen.provider, "unknown");
  assert.deepEqual(first.gen.labels, []);
  assert.equal(second.gen.provider, "gemini");
  assert.deepEqual(second.gen.labels, ["GEMINI_EXPERIMENTAL", "NOT_VERIFIED_AGAINST_HUST_SOURCES"]);
  assert.deepEqual(second.ctx, { q: "second", pid: "p", cid: "c" });
  assert.deepEqual(second.gen.sources, messages[5].sources);
  assert.equal(second.gen.answer, "two");
  assert.equal(second.gen.threadId, "thread");
});
