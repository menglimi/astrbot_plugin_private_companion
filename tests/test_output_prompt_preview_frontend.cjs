"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const OUTPUT_SRC = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/output-page.js"), "utf8");
const CFG_EDITOR_SRC = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/config-editor.js"), "utf8");
const QS_CSS = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/quickstart-wizard.css"), "utf8");

test("output-page renders live 3-tier prompt previewer with scenario tabs and NAI opt-in clarity", async () => {
  const captureHost = {innerHTML: ""};
  const listeners = new Map();
  const fieldValues = {
    prompt_format: {value: "traditional"},
    style: {value: "custom"},
    style_prompt: {value: "soft film grain, warm lighting"},
    apply_style_prompt_to_nai: {type: "checkbox", checked: false},
    fixed_prompt_mode: {value: "prepend"},
    apply_fixed_prompt_only_for_character: {type: "checkbox", checked: true},
    negative_mode: {value: "merge"},
    negative_prompt: {value: "extra fingers"},
    text2img_fixed_prompt: {value: "clean composition"},
    text2img_negative_prompt: {value: "lowres, watermark"},
    selfie_fixed_prompt: {value: "natural selfie framing"},
    selfie_negative_prompt: {value: "inconsistent face"},
    edit_fixed_prompt: {value: "preserve unedited pixels"},
    edit_negative_prompt: {value: "identity change"},
  };
  const root = {
    isConnected: true,
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector(sel) {
      if (sel === "#outputPromptCaptureWorkspace") return captureHost;
      const m = sel.match(/^\[data-wb-field="([^"]+)"\](:checked)?$/);
      if (m) {
        const entry = fieldValues[m[1]];
        if (!entry) return null;
        if (m[2] === ":checked") return entry.type === "checkbox" && entry.checked ? entry : null;
        return entry;
      }
      return null;
    },
    querySelectorAll: () => [],
  };
  const win = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      targets: () => [],
      relative: v => v,
      async request(_m, endpoint) {
        if (endpoint === "model/image/output") {
          return {
            revision: "r1",
            host_registered: true,
            nai: {installed: true, available: true, operations: ["generate"]},
            settings: {
              enabled: true,
              backend: "nai",
              endpoints: [],
              comfyui: {},
              sd_webui: {},
              operation_routes: {generate: ["nai"], edit: []},
            },
          };
        }
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: false}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        return {};
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  vm.runInNewContext(OUTPUT_SRC, {
    window: win, document: win.document, crypto: {randomUUID: () => "op"}, console,
    AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error,
  }, {filename: "output-page.js"});
  win.CompanionOutputPage.mount(root);
  for (let k = 0; k < 5; k++) await new Promise(r => setImmediate(r));

  assert.match(captureHost.innerHTML, /data-output-prompt-previewer/);
  assert.match(captureHost.innerHTML, /NAI 默认沿用插件画师串/);
  assert.match(captureHost.innerHTML, /clean composition/);

  // Toggle NAI opt-in overlay -> style_prompt now appears in positive preview!
  fieldValues.apply_style_prompt_to_nai.checked = true;
  listeners.get("input")({target: {matches: s => s === "[data-wb-field]"}});
  assert.match(captureHost.innerHTML, /已叠加至 NAI/);
  assert.match(captureHost.innerHTML, /soft film grain, warm lighting/);

  // Switch scenario to scene_only -> character fixed prompt is visibly skipped
  listeners.get("click")({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "preview-scenario", previewScenario: "scene_only"}})}});
  assert.match(captureHost.innerHTML, /纯风景已自动跳过角色固定词/);
  assert.doesNotMatch(captureHost.innerHTML, /<pre data-output-preview-positive>[^<]*clean composition/);

  win.CompanionOutputPage.unmount();
});

test("config-editor exposes apply_style_prompt_to_nai and quickstart-wizard guards long nicknames with ellipsis", () => {
  assert.match(CFG_EDITOR_SRC, /apply_style_prompt_to_nai:"NAI 路线也叠加自定义风格词"/);
  assert.match(QS_CSS, /\.qs-identity-copy strong\{[^}]*text-overflow:ellipsis/);
  assert.match(QS_CSS, /\.qs-identity-chip\{[^}]*text-overflow:ellipsis/);
});
