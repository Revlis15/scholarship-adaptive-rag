import { test } from "node:test";
import assert from "node:assert/strict";
import { publicLink } from "../lib/r3/safe-url.mjs";

test("plain public links pass, including an ordinary id parameter", () => {
  const url = "https://qldt.hust.edu.vn/students/hop-tac-doi-ngoai/45?id=45";
  assert.equal(publicLink(url), url);
});

test("share links and access parameters are withheld", () => {
  for (const url of [
    "https://example-my.sharepoint.com/:b:/g/personal/someone_example/abc?e=MadeUp1&download=1",
    "https://example.edu/download?file=OPAQUE&fname=OPAQUE",
    "https://example.edu/x?token=abc",
    "https://user:pw@example.edu/x",
    "javascript:alert(1)",
    "not a url",
    "",
    null,
    undefined,
  ]) {
    assert.equal(publicLink(url), null, String(url));
  }
});
