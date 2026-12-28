"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const MODELS_SRC = fs.readFileSync(path.join(ROOT, "pages/陪伴小屋/models-page.js"), "utf8");
const SEARCH_SRC = fs.readFileSync(path.join(ROOT, "pages/陪伴小屋/search-engine.js"), "utf8");
const WB_SRC = fs.readFileSync(path.join(ROOT, "pages/陪伴小屋/workbench-page.js"), "utf8");

test("models-page renders, edits, tracks dirty state and saves content_policy_fallback", async () => {
  const listeners = new Map();
  let mountedHtml = "";
  const savedPayloads = [];
  const rootNode = {
    isConnected: true,
    get innerHTML() { return mountedHtml; },
    set innerHTML(v) { mountedHtml = String(v); },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type) { listeners.delete(type); },
    contains() { return true; },
    querySelectorAll() { return []; },
    querySelector() { return null; },
  };
  const respond = (_method, route, body) => {
    if (route === "model" || route === "model/status") {
      return Promise.resolve({
        providers: [], tasks: [], active_groups: [], host_state: "running",
        global_defaults: {provider_id: "", fallback_provider_id: ""},
      });
    }
    if (route === "model/image") {
      return Promise.resolve({
        enabled: {"image.generate": true, "image.edit": true, "image.mask_edit": false},
        authorization: "checked_for_each_invocation",
        actions: [
          {action: "image.generate", state: "ready", loaded: true, current: true, registered: true},
          {action: "image.edit", state: "ready", loaded: true, current: true, registered: true},
        ],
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
          enabled: true,
          backend: "auto",
          content_policy_fallback: false,
          timeout_failover: false,
          endpoints: [{
            id: "ep-1",
            name: "主力模型",
            enabled: true,
            platform: "openai",
            model: "gpt-image-2.6-flare",
            base_url: "https://api.example.invalid/v1",
            width: 1024,
            height: 1024,
            timeout_seconds: 120,
            api_key_set: true,
            api_key_hint: "sk-••••9876",
            quality: "",
            response_format: "",
            max_reference_images: 4,
          }],
          comfyui: {base_url: "", timeout_seconds: 300, workflows: {}, api_key_set: false, api_key_hint: ""},
          sd_webui: {base_url: "", timeout_seconds: 300, parameters: {}, api_key_set: false, api_key_hint: ""},
          network: {download_proxy_set: false, use_environment_proxy: false},
          operation_routes: {generate: ["online:ep-1"], edit: ["online:ep-1"]},
        },
      });
    }
    if (route === "model/image/output/save") {
      savedPayloads.push(JSON.parse(JSON.stringify(body)));
      return Promise.resolve({
        revision: "b".repeat(64),
        host_registered: true,
        auto_reconnected: false,
        limits: {max_endpoints: 24},
        nai: {installed: false, available: false, operations: []},
        settings: body.changes,
      });
    }
    return Promise.resolve({});
  };

  const registryEntries = [];
  const win = {
    CompanionSearchRegistry: {
      register(id, provider) { registryEntries.push({id, items: provider()}); },
    },
    CompanionProduct: {
      hosted: () => true,
      role: () => ({role_id: "role-a", model_api: "/astrbot_plugin_private_companion/model"}),
      identity: () => ({installation_id: "inst", operator_id: "operator"}),
      bridgeNow: () => win.AstrBotPluginPage,
      bridgeFor: () => Promise.resolve(win.AstrBotPluginPage),
    },
    AstrBotPluginPage: {
      apiGet: route => respond("GET", route, null),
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
    console, AbortController, setTimeout, clearTimeout, Promise, JSON,
    Object, Array, Map, Set, String, Number, Boolean, Error, URL, Date, Math,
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

  assert.match(mountedHtml, /data-img-policy-card/);
  assert.match(mountedHtml, /data-img-config-field="content_policy_fallback"/);
  assert.match(mountedHtml, /内容审核退回时自动切换异构备用路线/);
  assert.doesNotMatch(mountedHtml, /data-img-config-field="content_policy_fallback" checked/);
  assert.match(mountedHtml, /data-img-config-field="timeout_failover"/);
  assert.match(mountedHtml, /超时自动切换备用线路/);
  assert.doesNotMatch(mountedHtml, /data-img-config-field="timeout_failover" checked/);
  assert.equal(page.isDirty(), false);

  // Toggle switches ON
  const toggleTarget = {
    type: "checkbox",
    checked: true,
    dataset: {imgConfigField: "content_policy_fallback"},
    matches: sel => sel === "[data-img-config-field]",
  };
  listeners.get("change")({type: "change", target: toggleTarget});
  listeners.get("change")({
    type: "change",
    target: {
      type: "checkbox",
      checked: true,
      dataset: {imgConfigField: "timeout_failover"},
      matches: sel => sel === "[data-img-config-field]",
    },
  });
  await settle();

  assert.equal(page.isDirty(), true);
  assert.ok(
    Array.from(page.changedFields()).includes("生图模型 · 内容审核退回时自动切换异构备用路线"),
    `unexpected changedFields: ${JSON.stringify(page.changedFields())}`,
  );
  assert.ok(
    Array.from(page.changedFields()).includes("生图模型 · 超时自动切换备用线路"),
    `unexpected changedFields: ${JSON.stringify(page.changedFields())}`,
  );
  assert.match(mountedHtml, /data-img-config-field="content_policy_fallback" checked/);
  assert.match(mountedHtml, /data-img-config-field="timeout_failover" checked/);

  // Save and verify payload
  listeners.get("click")({target: {closest: sel => sel === "[data-img-config-save]" ? {} : null}});
  await settle();

  assert.equal(savedPayloads.length, 1);
  assert.equal(savedPayloads[0].changes.content_policy_fallback, true);
  assert.equal(savedPayloads[0].changes.timeout_failover, true);
  assert.equal(page.isDirty(), false);

  // Verify models-page search registry entry
  const modelsEntry = registryEntries
    .flatMap(r => r.items)
    .find(item => item.field === "content_policy_fallback");
  assert.ok(modelsEntry, "models-page must register content_policy_fallback in CompanionSearchRegistry");
  assert.equal(modelsEntry.location.modelsTab, "image");
  assert.match(modelsEntry.location.selector, /content_policy_fallback/);

  page.unmount();
});

test("search-engine cold-start index recalls content_policy_fallback on Chinese and English queries", () => {
  const win = {localStorage: {getItem: () => null, setItem() {}, removeItem() {}}};
  const ctx = {
    window: win,
    localStorage: win.localStorage,
    console, JSON, Object, Array, Map, Set, String, Number, Boolean, RegExp, Math, Date, Error,
  };
  vm.runInNewContext(SEARCH_SRC, ctx, {filename: "search-engine.js"});
  const engine = win.CompanionSearchEngine;
  const registry = win.CompanionSearchRegistry;
  assert.ok(engine && registry, "CompanionSearchEngine & CompanionSearchRegistry must initialize");
  const index = engine.prepare(registry.collectSettings());

  for (const query of ["内容审核退回", "异构备用路线", "content_policy_fallback"]) {
    const hits = engine.search(index, query, {limit: 5});
    assert.ok(hits.length > 0, `expected search hits for ${query}`);
    const top = hits[0].item;
    assert.equal(top.field, "content_policy_fallback", `expected top hit for ${query}, got ${top.field}`);
    assert.equal(top.location.tab, "models");
    assert.equal(top.location.modelsTab, "image");
    assert.match(top.location.selector, /data-img-config-field="content_policy_fallback"/);
  }
  for (const query of ["超时自动切换备用线路", "生图超时切源", "timeout_failover"]) {
    const hits = engine.search(index, query, {limit: 5});
    assert.ok(hits.length > 0, `expected search hits for ${query}`);
    const top = hits[0].item;
    assert.equal(top.field, "timeout_failover", `expected top hit for ${query}, got ${top.field}`);
    assert.equal(top.location.tab, "models");
    assert.equal(top.location.modelsTab, "image");
    assert.match(top.location.selector, /data-img-config-field="timeout_failover"/);
  }
});
