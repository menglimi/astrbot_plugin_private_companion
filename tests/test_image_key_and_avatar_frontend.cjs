"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const MODELS_SRC = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/models-page.js"), "utf8");
const OUTPUT_SRC = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/output-page.js"), "utf8");
const APP_SRC = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/app.js"), "utf8");
const WB_SRC = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/workbench-page.js"), "utf8");
const CFG_EDITOR_SRC = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/config-editor.js"), "utf8");

test("models-page preserves typed API Key across change/re-render, displays masked hint, and auto-enables new online endpoints", async () => {
  const requests = [];
  const listeners = new Map();
  let mountedHtml = "";
  const rootNode = {
    isConnected: true,
    get innerHTML() { return mountedHtml; },
    set innerHTML(v) { mountedHtml = String(v); },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener() {},
    contains() { return true; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
  const respond = (method, route, body) => {
    requests.push({method, route, body});
    if (route === "model" || route === "model/status") {
      return Promise.resolve({
        providers: [{id: "p1", capabilities: ["text"], max_output_tokens: 8192}],
        tasks: [],
        host_state: "running",
      });
    }
    if (route === "model/image") {
      return Promise.resolve({
        actions: [{action: "image.generate", enabled: true, loaded: true, current: true, registered: true, state: "ready", diagnostic_code: ""}],
        enabled: {"image.generate": true, "image.edit": false, "image.mask_edit": false},
        module: {state: "running"},
        authorization: "checked_for_each_invocation",
      });
    }
    if (route === "model/image-schema") return Promise.resolve({image_provider_group: {}});
    if (route === "model/image/output") {
      return Promise.resolve({
        revision: "a".repeat(64),
        host_registered: true,
        limits: {max_endpoints: 24},
        nai: {installed: false, available: false, operations: []},
        settings: {
          enabled: false,
          backend: "online_api",
          endpoints: [{
            id: "ep-1",
            name: "GPT Image",
            enabled: true,
            platform: "openai",
            model: "gpt-image-1",
            base_url: "https://api.example.invalid/v1",
            width: 1024,
            height: 1024,
            timeout_seconds: 180,
            api_key_set: true,
            api_key_hint: "sk-••••9876",
            quality: "",
            response_format: "",
            max_reference_images: 4,
          }],
          comfyui: {base_url: "", timeout_seconds: 300, workflows: {}, api_key_set: false, api_key_hint: ""},
          sd_webui: {base_url: "", timeout_seconds: 300, parameters: {}, api_key_set: false, api_key_hint: ""},
          network: {download_proxy_set: false, use_environment_proxy: false},
          operation_routes: {generate: ["online:ep-1"], edit: []},
        },
      });
    }
    if (route === "model/image/output/save") {
      return Promise.resolve({
        revision: "b".repeat(64),
        host_registered: true,
        auto_reconnected: true,
        limits: {max_endpoints: 24},
        nai: {installed: false, available: false, operations: []},
        settings: body.changes,
      });
    }
    return Promise.resolve({});
  };
  const win = {
    CompanionProduct: {
      hosted: () => true,
      role: () => ({role_id: "role-a", model_api: "/astrbot_plugin_private_companion/model"}),
      identity: () => ({installation_id: "inst", operator_id: "operator"}),
      bridgeNow: () => win.AstrBotPluginPage,
      bridgeFor: () => Promise.resolve(win.AstrBotPluginPage),
    },
    AstrBotPluginPage: {
      apiGet: (route) => respond("GET", route, null),
      apiPost: (route, body) => respond("POST", route, body),
    },
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    dispatchEvent() {},
    addEventListener() {},
    removeEventListener() {},
    requestAnimationFrame: fn => fn(),
    lucide: {createIcons() {}},
  };
  const ctx = {
    window: win,
    document: {documentElement: {dataset: {}}, addEventListener() {}, removeEventListener() {}},
    localStorage: win.localStorage,
    sessionStorage: win.sessionStorage,
    crypto: {randomUUID: () => "11111111-2222-3333-4444-555555555555"},
    console,
    AbortController,
    setTimeout,
    clearTimeout,
    Promise,
    JSON,
    Object,
    Array,
    Map,
    Set,
    String,
    Number,
    Boolean,
    Error,
    URL,
    Date,
    Math,
  };
  vm.runInNewContext(WB_SRC, {window: win, setTimeout, clearTimeout});
  vm.runInNewContext(MODELS_SRC, ctx, {filename: "models-page.js"});
  const page = win.CompanionModelsPage;
  page.mount(rootNode);
  const settle = async () => { for (let k = 0; k < 8; k++) await new Promise(r => setImmediate(r)); };
  await settle();

  // Switch to image tab
  listeners.get("click")({target: {closest: sel => sel === "[data-model-tab]" ? {dataset: {modelTab: "image"}} : null}});
  await settle();

  // 1. Masked hint renders cleanly without plaintext
  assert.match(mountedHtml, /已保存 · sk-••••9876/);
  assert.match(mountedHtml, /已保存（sk-••••9876）· 留空保留/);

  // 2. Typing a new key + firing change event MUST preserve value (never wipe to "")
  const keyTarget = {
    type: "password",
    value: "sk-typed-draft-secret-1234",
    dataset: {imgConfigField: "endpoints.0.api_key"},
    matches: sel => sel === "[data-img-config-field]",
  };
  listeners.get("input")({type: "input", target: keyTarget});
  listeners.get("change")({type: "change", target: keyTarget});
  await settle();
  assert.match(mountedHtml, /data-img-config-field="endpoints\.0\.api_key" value="sk-typed-draft-secret-1234"/);
  assert.match(mountedHtml, /待保存新密钥/);

  // 3. Clicking "新增在线模型" auto-enables both the new endpoint and the master backend switch
  listeners.get("click")({target: {closest: sel => sel === "[data-img-model-add]" ? {} : null}});
  await settle();
  assert.match(mountedHtml, /已新增在线生图模型并开启生图后端总开关/);
  assert.match(mountedHtml, /data-img-config-field="enabled" checked/);
  assert.match(mountedHtml, /data-img-config-field="endpoints\.1\.enabled" checked/);

  page.unmount();
});

test("output-page renders consolidated overview card pointing to models->image instead of incomplete 3-platform editor", async () => {
  const queueHost = {innerHTML: ""};
  const selectorHost = {innerHTML: ""};
  const single = new Map([
    ["#outputBackendWorkspace", queueHost],
    ["[data-output-native-selector]", selectorHost],
    ["#outputNaiWorkspace", {innerHTML: "", hidden: false}],
    ["#outputLocalWorkspace", {innerHTML: ""}],
    ["#outputPromptCaptureWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
  ]);
  const win = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      targets: () => [],
      relative: v => v,
      async request(_method, endpoint) {
        if (endpoint === "model/image/output") {
          return {
            revision: "r1",
            host_registered: true,
            nai: {installed: false, available: false, operations: []},
            settings: {
              enabled: true,
              backend: "online_api",
              endpoints: [{
                id: "ep-1",
                name: "OpenAI 主力",
                enabled: true,
                platform: "openai",
                model: "gpt-image-1",
                base_url: "https://api.example.invalid/v1",
                api_key_set: true,
                api_key_hint: "sk-••••4321",
              }],
              comfyui: {base_url: "", timeout_seconds: 300, workflows: {}, api_key_set: false, api_key_hint: ""},
              sd_webui: {base_url: "", timeout_seconds: 300, parameters: {}, api_key_set: false, api_key_hint: ""},
              operation_routes: {generate: ["online:ep-1"], edit: ["online:ep-1"]},
            },
          };
        }
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: false}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        return {};
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener() {},
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: () => [],
  };
  vm.runInNewContext(OUTPUT_SRC, {
    window: win, document: win.document, crypto: {randomUUID: () => "op"}, console,
    AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error,
  }, {filename: "output-page.js"});
  win.CompanionOutputPage.mount(root);
  for (let k = 0; k < 5; k++) await new Promise(r => setImmediate(r));

  assert.match(queueHost.innerHTML, /data-output-backend-overview/);
  assert.match(queueHost.innerHTML, /data-go="manage" data-manage="models" data-model-tab-target="image"/);
  assert.match(queueHost.innerHTML, /sk-••••4321/);
  assert.doesNotMatch(queueHost.innerHTML, /data-output-native-field="endpoints\.0\.platform"/);
  assert.match(selectorHost.innerHTML, /data-model-tab-target="image"/);
  win.CompanionOutputPage.unmount();
});

test("config-editor exposes Chinese labels for image_delivery_mode and inspect_generated_image", () => {
  assert.match(CFG_EDITOR_SRC, /image_delivery_mode:"成图投递方式"/);
  assert.match(CFG_EDITOR_SRC, /inspect_generated_image:"生图后自动看图复核"/);
});

test("avatar compressor supports 4K adaptive size/quality ladder and workbench 4xx errors never lock into pending", () => {
  assert.match(APP_SRC, /TARGET_ROLE_AVATAR_DATA_URL_CHARS=30055/);
  assert.match(APP_SRC, /\[256,192,144,128,96\]/);
  assert.match(APP_SRC, /\[\.84,\.72,\.60,\.48,\.36,\.28\]/);
  assert.match(WB_SRC, /isClient4xx = httpStatus >= 400 && httpStatus < 500/);
  assert.match(WB_SRC, /\(!state\.status \|\| state\.bad\) && !state\.stale/);
});
