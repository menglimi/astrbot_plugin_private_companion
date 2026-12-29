/* Regression: template_list subfield queries resolve to the single real entry
 * and native-extension-panel focuses the template_list <fieldset data-field="l2d_hotkeys">.
 * Run: node --test tests/test_template_list_search_jump_regression.cjs */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGES = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGES, name), "utf8");

test("search-engine indexes l2d_hotkeys and cep_v2_activity_grants subfield aliases onto single entries", () => {
  const window = {};
  const sandbox = vm.createContext({window, document: {}, Set, Map, JSON, String, Boolean, Array, Object, RegExp, Math});
  vm.runInContext(readPage("search-catalog.generated.js"), sandbox);
  vm.runInContext(readPage("search-engine.js"), sandbox);
  const registry = sandbox.window.CompanionSearchRegistry;
  const engine = sandbox.window.CompanionSearchEngine;
  registry.setCatalog(sandbox.window.CompanionStaticSearchCatalog);
  const index = engine.prepare(registry.collectSettings());

  const l2dHits = engine.search(index, "hotkey_id").map(r => r.item).filter(item => item.field === "l2d_hotkeys");
  assert.equal(l2dHits.length, 1);
  assert.equal(l2dHits[0].location?.nativeExtension?.field, "l2d_hotkeys");

  const cepHits = engine.search(index, "扩展注册 ID").map(r => r.item).filter(item => item.field === "cep_v2_activity_grants");
  assert.equal(cepHits.length, 1);
  assert.equal(cepHits[0].location?.selector, "#cepAuthorizationWorkspace");
});

test("native-extension-panel renders data-field on template_list fieldset and focuses it even when empty", async () => {
  let html = "";
  let scrolled = false;
  let focused = false;
  let highlighted = null;
  const addButton = {
    focus() { focused = true; },
  };
  const fieldsetEl = {
    hidden: false,
    parentElement: null,
    closest: () => null,
    querySelector: sel => (sel.includes("button") ? addButton : null),
    scrollIntoView() { scrolled = true; },
  };
  const root = {
    isConnected: true,
    innerHTML: "",
    addEventListener() {},
    removeEventListener() {},
    setAttribute() {},
    querySelector(sel) {
      if (sel === '[data-field="l2d_hotkeys"]' && html.includes('data-field="l2d_hotkeys"')) return fieldsetEl;
      return null;
    },
    querySelectorAll() { return []; },
  };
  Object.defineProperty(root, "innerHTML", {get: () => html, set: v => { html = String(v); }});

  const window = {
    matchMedia: () => ({matches: true}),
    CompanionSearchHighlight: el => { highlighted = el; },
    CompanionProduct: {
      hosted: () => true,
      identity: () => ({installation_id: "inst", operator_id: "op"}),
      provider: () => ({owner: "companion_v2", assembled: true, desired_state: "active"}),
      extension: () => ({owner: "companion_v2", assembled: true, desired_state: "active"}),
      refreshIntegrations: async () => {},
      relative: p => p.replace(/^\/astrbot_plugin_private_companion\//, ""),
      request: async () => ({
        extensions: {
          live: {
            revision: "rev-live",
            runtime: {state: "running", error_code: null},
            settings: {l2d_hotkeys: []},
            schema: {
              l2d_hotkeys: {
                description: "Live2D 表情按键条目",
                type: "template_list",
                default: [],
                templates: {
                  default: {
                    name: "Live2D 表情",
                    items: {name: {description: "表情名称", type: "string", default: "开心"}},
                  },
                },
              },
            },
          },
        },
      }),
    },
  };
  const sandbox = vm.createContext({
    window,
    document: {documentElement: {dataset: {}}, querySelector: () => null},
    CSS: {escape: s => s},
    Promise, Set, Map, Array, Object, String, Number, Boolean, JSON, RegExp, Math, setTimeout, clearTimeout,
    structuredClone,
  });
  vm.runInContext(readPage("native-extension-panel.js"), sandbox);
  const panel = sandbox.window.CompanionNativeExtensionPanel.mount(root, {extensionId: "live"});
  for (let i = 0; i < 10; i += 1) await new Promise(resolve => setImmediate(resolve));
  const ok = panel.applyFieldFocus("l2d_hotkeys");
  await new Promise(resolve => setTimeout(resolve, 60));

  assert.equal(ok, true);
  assert.match(html, /<fieldset class="native-extension-templates"[^>]*data-field="l2d_hotkeys"/);
  assert.equal(scrolled, true);
  assert.equal(focused, true);
  assert.equal(highlighted, fieldsetEl);
  panel?.unmount?.();
});
