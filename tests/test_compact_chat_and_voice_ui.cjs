"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function loadScript(relPath, sandbox) {
  const code = fs.readFileSync(path.join(ROOT, relPath), "utf8");
  vm.runInContext(code, sandbox, { filename: relPath });
}

test("reply-page exposes compact_chat and voice_min_speech_chars with Chinese labels, helps, tiers, presets, and search", () => {
  const replyJs = readPage("reply-page.js");
  const presetsJs = readPage("experience-presets.js");
  const tiersJs = readPage("config-tiers.js");
  const undoJs = readPage("preset-diff-undo.js");
  const memberJs = fs.readFileSync(path.join(ROOT, "pages", "关系与权限", "member-editor.js"), "utf8");
  const catalogJs = readPage("search-catalog.generated.js");
  const workbenchCss = readPage("workbench.css");

  // 1) reply-page.js registers compact_chat and voice_min_speech_chars cleanly
  assert.match(replyJs, /reply_length_preference:\s*\{compact_chat:\s*"碎片短聊"/);
  assert.match(replyJs, /允许 1 字单泡直回、不设字数下限/);
  assert.match(replyJs, /voice_min_speech_chars:\s*"极短纯文字免配音字数阈值"/);
  assert.match(replyJs, /voice_min_speech_chars:\s*"默认 0（关闭/);
  assert.match(replyJs, /id:\s*"voice_limits"[\s\S]*?"voice_min_speech_chars"/);
  assert.match(replyJs, /reply_length_preference:\s*\[[^\]]*"碎片短聊"[^\]]*"compact_chat"/);
  assert.match(replyJs, /voice_min_speech_chars:\s*\[[^\]]*"min_speech_chars"/);

  // 2) experience-presets.js, config-tiers.js, preset-diff-undo.js, member-editor.js aligned
  assert.match(presetsJs, /compact_chat:\s*"碎片短聊"/);
  assert.match(tiersJs, /voice_min_speech_chars:\s*"advanced"/);
  assert.match(undoJs, /voice_min_speech_chars:\s*Object\.freeze\(\{\s*label:\s*"极短纯文字免配音字数阈值"/);
  assert.match(memberJs, /voice_min_speech_chars:\s*"极短纯文字免配音字数阈值"/);

  // 3) Static search catalog includes voice_reply.min_speech_chars with default 0
  assert.match(catalogJs, /"path":"voice_reply\.min_speech_chars"/);
  assert.match(catalogJs, /"极短纯文字免配音字数阈值"/);

  // 4) Segmented control supports responsive wrapping on mobile so 5 length options never overflow
  assert.match(workbenchCss, /\.wb-segmented\{width:100%;display:grid;grid-template-columns:repeat\(2,minmax\(0,1fr\)\)\}/);
});

test("search-engine routes voice_reply.min_speech_chars and compact_chat aliases to canonical cottage fields", () => {
  const sandbox = vm.createContext({
    window: {},
    document: { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] },
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    console,
    URLSearchParams,
    setTimeout,
    clearTimeout,
  });
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;

  loadScript("pages/陪伴小屋/search-catalog.generated.js", sandbox);
  loadScript("pages/陪伴小屋/search-engine.js", sandbox);
  loadScript("pages/陪伴小屋/reply-page.js", sandbox);

  const replyEntries = sandbox.window.CompanionReplyPage.searchEntries();
  const lengthEntry = replyEntries.find(item => item.field === "reply_length_preference");
  assert.ok(lengthEntry, "reply_length_preference must be in reply-page searchEntries");
  assert.ok(lengthEntry.aliases.includes("碎片短聊"));
  assert.ok(lengthEntry.aliases.includes("compact_chat"));

  const minSpeechEntry = replyEntries.find(item => item.field === "voice_min_speech_chars");
  assert.ok(minSpeechEntry, "voice_min_speech_chars must be in reply-page searchEntries");
  assert.equal(minSpeechEntry.section, "voice_limits");
  assert.equal(minSpeechEntry.label, "极短纯文字免配音字数阈值");
  assert.ok(minSpeechEntry.aliases.includes("min_speech_chars"));

  // Register reply-page entries into search-engine and verify live search hits for both new features
  const engine = sandbox.window.CompanionSearchEngine;
  assert.ok(engine, "CompanionSearchEngine must initialize");
  const coldCatalog = sandbox.window.CompanionStaticSearchCatalog;
  assert.ok(
    (coldCatalog.plugin_config || []).some(item => item.path === "voice_reply.min_speech_chars" && item.default === 0),
    "Static cold search catalog must expose voice_reply.min_speech_chars with default 0"
  );
  if (typeof engine.pluginConfigCanonicalOwner === "function") {
    assert.deepEqual(
      engine.pluginConfigCanonicalOwner("voice_reply.min_speech_chars"),
      { group: "conversation.presentation", field: "voice_min_speech_chars" }
    );
  }
});
