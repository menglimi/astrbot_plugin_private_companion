"use strict";
/* Regression: persona standardization is an LLM call and must outlive BOTH the
   embedded bridge's 18s default AND the backend's 180s/240s deadline with a +15s
   buffer (eliminating the 180s == 180s zero-margin timeout race), and the cancel
   button must notify the real backend /persona/cancel endpoint with request_id. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const source = fs.readFileSync(path.resolve(__dirname,
  "../pages/陪伴小屋/workspaces/persona/app.js"), "utf8");

test("persona workspace aligns model timeouts above backend deadline and wires /persona/cancel", () => {
  assert.match(source, /const TIMEOUT_BUFFER_MS = 15000;/);
  assert.match(source, /const LONG_MODEL_TIMEOUT = \{timeoutMs: 195000\};/);
  assert.match(source, /function post\(path, body, options\) \{ return bridge\.apiPost\(path, body, options\)/);
  assert.match(source, /const modelTimeout = isLong =>/);
  for (const route of ["persona/standardize", "persona/tryouts", "persona/style-rules"]) {
    const at = source.indexOf(`"${route}"`);
    assert.ok(at >= 0, `${route} should be called`);
    assert.match(source.slice(at, at + 900), /LONG_MODEL_TIMEOUT|modelTimeout/,
      `${route} should pass the aligned long timeout`);
    assert.match(source.slice(Math.max(0, at - 600), at + 200), /request_id:\s*requestId/,
      `${route} should attach request_id for real backend cancellation`);
  }
  assert.match(source, /post\("persona\/cancel",\s*\{request_id:\s*reqId\}\)/,
    "cancel button and pagehide should call backend persona/cancel");
  assert.match(source, /persona_generation_cancelled/,
    "errors table should translate persona_generation_cancelled");
});
