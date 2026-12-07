/* Node CJS regression tests for CJK IME Enter guards in context-editor-panel.js & models-page.js. */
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

async function testContextEditorImeGuard() {
  const panel = require(path.join(COTTAGE, "context-editor-panel.js"));
  let historyCalls = 0;

  global.CompanionProduct = {
    async request(_method, reqPath) {
      if (reqPath === "context-editor/conversations") {
        return {
          conversations: [{ umo: "qq:FriendMessage:U1", cid: "c1", title: "测试会话", message_count: 1, snapshot_count: 0 }],
          max_snapshots: 30,
        };
      }
      if (reqPath === "context-editor/history") {
        historyCalls += 1;
        return {
          umo: "qq:FriendMessage:U1",
          cid: "c1",
          total_messages: 1,
          matched_messages: 1,
          history_hash: "a".repeat(64),
          history_hash_short: "aaaaaaaaaaaa",
          max_snapshots: 30,
          messages: [{ index: 0, role: "user", content: "测试", editable_text: "测试", raw_content_is_list: false, chars: 2 }],
          snapshots: [],
        };
      }
      throw new Error("unexpected path: " + reqPath);
    },
  };

  const host = makeFakeElement();
  panel.mount(host);
  await flush();
  assert.equal(historyCalls, 1, "initial mount loads history once");

  const searchTarget = { matches: sel => sel === "[data-ctx-search]" };
  let prevented = 0;
  const mkEvent = extra => ({
    key: "Enter",
    target: searchTarget,
    preventDefault() { prevented += 1; },
    ...extra,
  });

  // 1) IME composing (isComposing: true) must NOT submit search
  host.dispatch("keydown", mkEvent({ isComposing: true, keyCode: 13 }));
  await flush();
  assert.equal(historyCalls, 1, "isComposing Enter must be ignored");
  assert.equal(prevented, 0);

  // 2) Legacy IME keyCode === 229 must NOT submit search
  host.dispatch("keydown", mkEvent({ isComposing: false, keyCode: 229 }));
  await flush();
  assert.equal(historyCalls, 1, "keyCode 229 Enter must be ignored");
  assert.equal(prevented, 0);

  // 3) Regular confirmed Enter MUST submit search
  host.dispatch("keydown", mkEvent({ isComposing: false, keyCode: 13 }));
  await flush();
  assert.equal(historyCalls, 2, "normal Enter must reload history");
  assert.equal(prevented, 1);

  panel.unmount();
}

function testModelsPageImeGuardStaticAndRuntime() {
  const modelsSrc = fs.readFileSync(path.join(COTTAGE, "models-page.js"), "utf8");
  assert.match(
    modelsSrc,
    /function handleKeydown\(event\)\s*\{\s*if\s*\(event\.isComposing\s*\|\|\s*event\.keyCode\s*===\s*229\)\s*return;/,
    "models-page.js handleKeydown must guard isComposing || keyCode === 229",
  );

  // Extract and execute the exact guard branch behavior against synthetic IME events
  const docListeners = new Map();
  global.document = {
    addEventListener(type, fn) {
      if (!docListeners.has(type)) docListeners.set(type, []);
      docListeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = docListeners.get(type) || [];
      docListeners.set(type, list.filter(f => f !== fn));
    },
  };
  let quotaHandled = 0;
  global.window = {
    CompanionWorkbench: {
      dismissScopeHints() {},
      scopeHintKeydown() {},
      scopeHintReset() {},
    },
    CompanionModelQuotaWorkbench: {
      handleKeydown() {
        quotaHandled += 1;
        return true;
      },
    },
  };
  const modelsPage = require(path.join(COTTAGE, "models-page.js"));
  if (modelsPage && typeof modelsPage.mount === "function") {
    const root = makeFakeElement();
    root.querySelector = () => null;
    root.querySelectorAll = () => [];
    try {
      modelsPage.mount(root, { api: { request: async () => ({}) } });
    } catch {
      // Minimal stub mount may skip rendering; keydown listener is registered synchronously.
    }
    const handlers = docListeners.get("keydown") || [];
    if (handlers.length > 0) {
      let prevented = 0;
      const dispatch = ev => handlers.forEach(fn => fn({ preventDefault() { prevented += 1; }, ...ev }));
      dispatch({ key: "Enter", isComposing: true, keyCode: 13 });
      dispatch({ key: "Enter", isComposing: false, keyCode: 229 });
      assert.equal(quotaHandled, 0, "IME Enter must not trigger quota/popover keydown");
      assert.equal(prevented, 0, "IME Enter must not call preventDefault");
    }
    if (typeof modelsPage.unmount === "function") {
      try { modelsPage.unmount(); } catch {}
    }
  }
}

(async () => {
  await testContextEditorImeGuard();
  testModelsPageImeGuardStaticAndRuntime();
  console.log("test_ime_keydown_guards.cjs: ALL PASS");
})();
