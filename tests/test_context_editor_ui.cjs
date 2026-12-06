/* Node CJS verification suite for Visual Context Editor UI panel. */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..");
const COTTAGE = path.join(ROOT, "pages", "陪伴小屋");

function makeFakeElement() {
  const listeners = new Map();
  return {
    innerHTML: "",
    isConnected: true,
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter(f => f !== fn));
    },
    dispatch(type, event) {
      for (const fn of listeners.get(type) || []) fn(event);
    },
  };
}

async function flush(times = 4) {
  for (let i = 0; i < times; i++) {
    await new Promise(resolve => setImmediate(resolve));
  }
}

async function testMarkupAndEncodingSafety() {
  const panel = require(path.join(COTTAGE, "context-editor-panel.js"));

  // Safe conversation key encoding handles "||" inside umo/cid without splitting corruption
  const key = panel.encodeConvKey("qq:FriendMessage:a||b", "cid||1");
  assert.deepEqual(panel.decodeConvKey(key), {umo: "qq:FriendMessage:a||b", cid: "cid||1"});

  // XSS safety + multimodal badge + label for/id bindings in edit mode
  const html = panel.renderMessagesMarkup(
    [{index: 0, role: "user", content: "<b>测试</b>", editable_text: "测试", raw_content_is_list: true, media_part_types: ["image_url"], chars: 9}],
    null, "", "", false,
  );
  assert.match(html, /&lt;b&gt;测试&lt;\/b&gt;/);
  assert.match(html, /含 1 个图片块/);
  assert.match(html, /data-ctx-start-edit="0"/);
  assert.match(html, /data-ctx-delete="0"/);

  const editHtml = panel.renderMessagesMarkup(
    [{index: 0, role: "user", content: "测试\n[image_url]", editable_text: "测试", raw_content_is_list: true, media_part_types: ["image_url"]}],
    0, "user", "测试", false,
  );
  assert.match(editHtml, /<label for="ctxEditRole-0">/);
  assert.match(editHtml, /id="ctxEditRole-0"/);
  assert.match(editHtml, /<label for="ctxEditContent-0">/);
  assert.match(editHtml, /id="ctxEditContent-0"/);
}

async function testConfirmationRaceAndUnmountSafety() {
  const panel = require(path.join(COTTAGE, "context-editor-panel.js"));

  const calls = [];
  const deferredHistory = [];
  global.CompanionProduct = {
    async request(method, reqPath, payload) {
      assert.equal(reqPath.startsWith("/"), false, "bridge path must not start with '/': " + reqPath);
      calls.push({method, reqPath, payload});
      if (reqPath === "context-editor/conversations") {
        return {
          conversations: [
            {umo: "qq:FriendMessage:A", cid: "cA", title: "会话 A", message_count: 1, snapshot_count: 1},
            {umo: "qq:FriendMessage:B", cid: "cB", title: "会话 B", message_count: 1, snapshot_count: 0},
          ],
          max_snapshots: 30,
        };
      }
      if (reqPath === "context-editor/history") {
        return new Promise((resolve, reject) => {
          deferredHistory.push({payload, resolve, reject});
        });
      }
      if (reqPath === "context-editor/delete" || reqPath === "context-editor/rollback" || reqPath === "context-editor/edit") {
        return {ok: true};
      }
      throw new Error("unexpected path: " + reqPath);
    },
  };

  // 1. Mount & race: switch from A -> B before A resolves; resolve B first, then A late!
  const host = makeFakeElement();
  panel.mount(host);
  await flush();
  assert.equal(deferredHistory.length, 1);
  assert.equal(deferredHistory[0].payload.umo, "qq:FriendMessage:A");

  // Switch to B while A is still in flight
  host.dispatch("change", {
    target: {
      matches: sel => sel === "[data-ctx-conv]",
      value: panel.encodeConvKey("qq:FriendMessage:B", "cB"),
    },
  });
  await flush();
  assert.equal(deferredHistory.length, 2);
  assert.equal(deferredHistory[1].payload.umo, "qq:FriendMessage:B");

  // Resolve B first
  deferredHistory[1].resolve({
    umo: "qq:FriendMessage:B", cid: "cB", total_messages: 1, matched_messages: 1,
    history_hash: "b".repeat(64), history_hash_short: "bbbbbbbbbbbb", max_snapshots: 30,
    messages: [{index: 0, role: "assistant", content: "来自会话B", editable_text: "来自会话B", raw_content_is_list: false, chars: 5}],
    snapshots: [{snapshot_id: "snap-b1", action: "edit", note: "B快照", message_count: 1, created_at: "2026-12-06T10:00:00Z"}],
  });
  await flush();
  assert.match(host.innerHTML, /来自会话B/);
  assert.match(host.innerHTML, /bbbbbbbbbbbb/);

  // Now A resolves late -> MUST be discarded!
  deferredHistory[0].resolve({
    umo: "qq:FriendMessage:A", cid: "cA", total_messages: 1, matched_messages: 1,
    history_hash: "a".repeat(64), history_hash_short: "aaaaaaaaaaaa", max_snapshots: 30,
    messages: [{index: 0, role: "user", content: "过期会话A", editable_text: "过期会话A", raw_content_is_list: false, chars: 5}],
    snapshots: [],
  });
  await flush();
  assert.match(host.innerHTML, /来自会话B/);
  assert.doesNotMatch(host.innerHTML, /过期会话A/);
  assert.match(host.innerHTML, /bbbbbbbbbbbb/);

  // 2. Delete & Rollback MUST prompt CompanionConfirm; cancel sends 0 POSTs!
  const confirmCalls = [];
  let confirmAnswer = false;
  global.CompanionConfirm = async opts => {
    confirmCalls.push(opts);
    return confirmAnswer;
  };

  const beforeCount = calls.length;
  host.dispatch("click", {target: {closest: sel => (sel === "[data-ctx-delete]" ? {dataset: {ctxDelete: "0"}} : null)}});
  await flush();
  assert.equal(confirmCalls.length, 1);
  assert.equal(confirmCalls[0].danger, true);
  assert.equal(calls.length, beforeCount, "canceled delete must send 0 POSTs");

  host.dispatch("click", {target: {closest: sel => (sel === "[data-ctx-rollback]" ? {dataset: {ctxRollback: "snap-b1"}} : null)}});
  await flush();
  assert.equal(confirmCalls.length, 2);
  assert.equal(calls.length, beforeCount, "canceled rollback must send 0 POSTs");

  // Confirm rollback -> sends POST with expected_hash!
  confirmAnswer = true;
  host.dispatch("click", {target: {closest: sel => (sel === "[data-ctx-rollback]" ? {dataset: {ctxRollback: "snap-b1"}} : null)}});
  await flush();
  const rbCall = calls.find(c => c.reqPath === "context-editor/rollback");
  assert.ok(rbCall, "confirmed rollback must send POST");
  assert.equal(rbCall.payload.snapshot_id, "snap-b1");
  assert.equal(rbCall.payload.expected_hash, "b".repeat(64));

  // 3. Enter key in search input triggers loadHistory
  const beforeSearch = deferredHistory.length;
  host.dispatch("keydown", {
    key: "Enter",
    preventDefault() {},
    target: {matches: sel => sel === "[data-ctx-search]"},
  });
  await flush();
  assert.ok(deferredHistory.length > beforeSearch, "Enter key in search input must trigger search");

  // 4. Unmount while history request is in flight -> resolving late MUST NOT throw TypeError
  const pendingAfterUnmount = deferredHistory[deferredHistory.length - 1];
  panel.unmount();
  pendingAfterUnmount.resolve({
    umo: "qq:FriendMessage:B", cid: "cB", total_messages: 0, matched_messages: 0,
    history_hash: "c".repeat(64), history_hash_short: "cccccccccccc", max_snapshots: 30,
    messages: [], snapshots: [],
  });
  await flush();
}

function testStaticContracts() {
  const js = fs.readFileSync(path.join(COTTAGE, "context-editor-panel.js"), "utf8");
  const css = fs.readFileSync(path.join(COTTAGE, "context-editor-panel.css"), "utf8");
  const indexHtml = fs.readFileSync(path.join(COTTAGE, "index.html"), "utf8");
  const productJs = fs.readFileSync(path.join(COTTAGE, "product-page.js"), "utf8");

  assert.doesNotMatch(js, /\b(?:alert|confirm|prompt)\s*\(/, "must not call native alert/confirm/prompt");
  assert.match(indexHtml, /context-editor-panel\.js\?v=[0-9a-f]{12}/);
  assert.match(css, /\.ctx-btn\.is-danger:hover/);
  assert.match(productJs, /context_editor_conflict:/);
  assert.match(productJs, /context_snapshot_not_found:/);
}

async function main() {
  await testMarkupAndEncodingSafety();
  await testConfirmationRaceAndUnmountSafety();
  testStaticContracts();
  console.log("ALL Context Editor UI CJS tests passed!");
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
