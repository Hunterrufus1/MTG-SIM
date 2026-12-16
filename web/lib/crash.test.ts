import { test } from "node:test";
import assert from "node:assert/strict";
import { crashReport, isStaleCode } from "./crash.ts";

test("the report names the version, page, error and the top of the stack", () => {
  const e = new TypeError("Cannot read properties of undefined (reading 'includes')");
  e.stack = ["TypeError: boom", ...Array.from({ length: 20 }, (_, i) => `    at f${i} (page.js:1:${i})`)].join("\n");
  const r = crashReport(e, "0.27", "/decks/view/?id=3");
  assert.match(r, /^mtg-sim 0\.27\nPage: \/decks\/view\/\?id=3\n/);
  assert.match(r, /Error: TypeError: Cannot read properties of undefined \(reading 'includes'\)/);
  assert.match(r, /at f0 /);
  assert.doesNotMatch(r, /at f10 /); // only the first lines of the stack
});

test("an unknown version and a digest are reported", () => {
  const e = Object.assign(new Error("x"), { digest: "abc" });
  e.stack = "";
  const r = crashReport(e, null, "/");
  assert.match(r, /version unknown/);
  assert.match(r, /Digest: abc/);
});

test("code removed by an update is told apart from other errors", () => {
  const chunk = new Error("Loading chunk 205 failed.\n(error: http://127.0.0.1:8765/_next/static/chunks/205-a8.js)");
  chunk.name = "ChunkLoadError";
  assert.equal(isStaleCode(chunk), true);
  assert.equal(isStaleCode(new Error("Loading CSS chunk app-layout failed")), true);
  assert.equal(isStaleCode(new TypeError("Cannot read properties of null (reading 'join')")), false);
});
