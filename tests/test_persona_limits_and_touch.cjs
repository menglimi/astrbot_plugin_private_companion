"use strict";
/* Regression suite for PR pc-11:
 * 1. Zero silent .slice(0, 30000) or maxlength="30000" truncation in persona/designer/bridge.
 * 2. Honest char counters + explicit over-limit validation feedback without mutating user text.
 * 3. Mobile .foot-actions .button touch target meets 44px minimum in source and synced CSS.
 */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const read = rel => fs.readFileSync(path.join(ROOT, rel), "utf8");

test("persona workshop, designer, and cottage bridge contain zero silent 30000-char truncation", () => {
  const files = [
    "pages/人物设定工坊/app.js",
    "pages/人物设定工坊/workspace.html",
    "pages/新的她/app.js",
    "pages/新的她/workspace.html",
    "pages/陪伴小屋/workspace-bundles/persona.js",
    "pages/陪伴小屋/workspace-bundles/designer.js",
    "pages/陪伴小屋/product-page.js",
  ];
  for (const rel of files) {
    const src = read(rel);
    assert.doesNotMatch(src, /\.slice\(\s*0\s*,\s*30000\s*\)/, `${rel} must not silently slice at 30000`);
    assert.doesNotMatch(src, /maxlength\s*=\s*"30000"/i, `${rel} must not silently truncate paste via maxlength=30000`);
    assert.doesNotMatch(src, /\["source_text"\s*,\s*30000\]/, `${rel} must not cap source_text at 30000`);
  }
});

test("persona workshop mobile .foot-actions .button meets 44px WCAG touch target", () => {
  const css = read("pages/人物设定工坊/style.css");
  assert.match(css, /\.foot-actions\s+\.button\s*\{[^}]*min-height:\s*44px/, "pages/人物设定工坊/style.css must use min-height: 44px");
  assert.doesNotMatch(css, /\.foot-actions\s+\.button\s*\{[^}]*min-height:\s*40px/, "pages/人物设定工坊/style.css must not regress to 40px");
  assert.match(read("pages/陪伴小屋/workspace-bundles/persona.js"), /\.foot-actions\s+\.button\s*\{[^}]*min-height:\s*44px/,
    "workspace-bundles/persona.js must reflect min-height: 44px");
});

test("designer sanitizeDocument preserves 45k and 70k source_text verbatim without silent slicing", () => {
  const designerJs = read("pages/新的她/app.js");
  const start = designerJs.indexOf("  const STAGES = [");
  const end = designerJs.indexOf("  function hasDocumentContent(", start);
  assert.ok(start > 0 && end > start);

  // Extract only the pure declarations + sanitizeDocument without browser globals.
  const slice = designerJs.slice(start, end);
  const sanitizeStart = slice.indexOf("  function sanitizeDocument(");
  assert.ok(sanitizeStart > 0);
  const ctx = vm.createContext({
    STAGES: ["positioning", "personality", "voice", "background", "review"],
    STALE_STAGE_INPUT_RE: /^我们先聊“([^”]+)”这一部分。$/,
    DEFAULT_LIMITS: {provider_id: 200, source_persona_id: 200, source_text: 65536, confirmed: 16000, draft: 65536, lorebook: 20000, input: 8000},
    newDocument: mode => ({mode, stage: "positioning", provider_id: "", source_persona_id: "", source_text: "",
      confirmed: "", draft: "", lorebook: "", input: "", messages: [], options: []}),
  });
  vm.runInContext(slice.slice(sanitizeStart), ctx);

  const text45k = "琴".repeat(45000);
  const res45k = ctx.sanitizeDocument({stage: "voice", source_text: text45k, draft: text45k}, "optimize");
  assert.equal(res45k.source_text.length, 45000);
  assert.equal(res45k.draft.length, 45000);

  // Over-limit text (70k) is preserved verbatim so the honest counter + validation can alert the user.
  const text70k = "雪".repeat(70000);
  const res70k = ctx.sanitizeDocument({stage: "review", source_text: text70k}, "optimize");
  assert.equal(res70k.source_text.length, 70000);
});

test("workshop paintPasteCount reports honest limit ratio and over-limit validation without truncating", () => {
  const workshopJs = read("pages/人物设定工坊/app.js");
  const fnStart = workshopJs.indexOf("  function paintPasteCount()");
  const fnEnd = workshopJs.indexOf("  function paintProviderChoices()", fnStart);
  assert.ok(fnStart > 0 && fnEnd > fnStart);

  const makeEl = (value = "") => {
    const classes = new Set();
    const attrs = {};
    return {
      value,
      textContent: "",
      hidden: true,
      classList: {toggle(name, on) { if (on) classes.add(name); else classes.delete(name); }, has: name => classes.has(name)},
      setAttribute(k, v) { attrs[k] = String(v); },
      getAttribute(k) { return attrs[k]; },
    };
  };
  const els = {
    "source-text": makeEl("和".repeat(45000)),
    "paste-char-count": makeEl(),
    "paste-limit-hint": makeEl(),
  };
  const ctx = vm.createContext({
    $: id => els[id] || null,
    count: value => Array.from(String(value || "")).length,
    limitOf: key => ({source_chars: 65536}[key]),
    formatLimitCount: (used, max) => used > max
      ? `${used.toLocaleString("zh-CN")} / ${max.toLocaleString("zh-CN")} 字 · 超出 ${(used - max).toLocaleString("zh-CN")} 字`
      : `${used.toLocaleString("zh-CN")} / ${max.toLocaleString("zh-CN")} 字`,
  });
  vm.runInContext(workshopJs.slice(fnStart, fnEnd), ctx);

  // 45,000 / 65,536 -> valid, no error, verbatim length intact
  ctx.paintPasteCount();
  assert.equal(els["source-text"].value.length, 45000);
  assert.equal(els["source-text"].getAttribute("aria-invalid"), "false");
  assert.equal(els["paste-char-count"].classList.has("is-over-limit"), false);
  assert.equal(els["paste-limit-hint"].hidden, true);
  assert.match(els["paste-char-count"].textContent, /45,000 \/ 65,536 字/);

  // 70,000 / 65,536 -> over-limit feedback shown, text NOT sliced!
  els["source-text"].value = "纱".repeat(70000);
  ctx.paintPasteCount();
  assert.equal(els["source-text"].value.length, 70000);
  assert.equal(els["source-text"].getAttribute("aria-invalid"), "true");
  assert.equal(els["paste-char-count"].classList.has("is-over-limit"), true);
  assert.equal(els["paste-limit-hint"].hidden, false);
  assert.match(els["paste-limit-hint"].textContent, /超出 4,464 字/);
});

test("persona workshop #note Enter listener guards IME composition in canonical source and bundle", () => {
  const rel = "pages/人物设定工坊/app.js";
  const src = read(rel);
  const match = src.match(/\$\("note"\)\.addEventListener\("keydown",\s*(event\s*=>\s*\{[\s\S]*?\})\);/);
  assert.ok(match, `${rel} missing #note keydown listener`);
  let saved = 0;
  const handler = vm.runInNewContext(`(${match[1]})`, { saveDraft: () => { saved += 1; } });

  handler({ key: "Enter", isComposing: true, keyCode: 13 });
  handler({ key: "Enter", isComposing: false, keyCode: 229 });
  assert.equal(saved, 0, `${rel} #note IME composition Enter must not trigger saveDraft()`);

  handler({ key: "Enter", isComposing: false, keyCode: 13 });
  assert.equal(saved, 1, `${rel} #note plain Enter should trigger saveDraft()`);

  assert.ok(!fs.existsSync(path.join(ROOT, "pages/陪伴小屋/workspaces/persona/app.js")),
    "duplicated workspaces/persona/app.js should be removed in favor of workspace-bundles/persona.js");
  assert.match(read("pages/陪伴小屋/workspace-bundles/persona.js"), /isComposing/,
    "workspace-bundles/persona.js must embed IME composition guard");
});
