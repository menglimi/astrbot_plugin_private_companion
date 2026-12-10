"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/output-page.js"), "utf8");

function mountOutputPage() {
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);
  const requests = [];
  const confirms = [];
  const listeners = new Map();
  const role = {role_id: "role-a", model_api: "model", image_material_api: "image-materials"};
  const window = {
    CompanionConfirm: async (opts) => { confirms.push(opts); return true; },
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => role,
      targets: () => [],
      relative: value => value,
      async request(method, endpoint, body) {
        requests.push({method, endpoint, body});
        if (endpoint === "integration/manifest") return {nai: null};
        if (endpoint === "model/image/observability") return {images: {total: 1, items: []}, content: {available: false}};
        if (endpoint === "model/image/output") return {
          settings: {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: [], edit: []}},
          nai: null, revision: "r1", host_registered: false,
        };
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {
          items: [{image_id: "img-1", thumbnail: "data:image/png;base64,AAA", width: 512, height: 512, created_at: "2026-10-12T04:05:00Z", action: "image.generate"}],
          next_cursor: null, total: 1,
        };
        if (endpoint === "image-materials/album/purge") return {purged: 1, freed_bytes: 2 * 1024 * 1024, freed_mb: 2.0};
        if (endpoint === "image-materials/album/orphans/scan") return {orphan_count: 3, total_bytes: 6 * 1024 * 1024, total_mb: 6.0, scan_token: "tok-orphan-1"};
        if (endpoint === "image-materials/album/orphans/cleanup") return {removed_count: 3, freed_bytes: 6 * 1024 * 1024, freed_mb: 6.0};
        throw new Error(`unexpected request: ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(type, listener) { listeners.set(type, listener); },
    removeEventListener() {},
    contains() { return true; },
    querySelector(selector) { return single.get(selector) || null; },
    querySelectorAll() { return []; },
  };
  const ctx = {
    window, document: window.document, crypto: {randomUUID: () => "op-1326"}, console, AbortController, Event,
    setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error,
  };
  vm.runInNewContext(source, ctx, {filename: "output-page.js"});
  const page = window.CompanionOutputPage;
  page.mount(root, {view: "detail"});
  const clickAction = (action) => {
    const handler = listeners.get("click");
    handler?.({
      target: {
        closest: (sel) => sel === "[data-output-native-action]" ? {dataset: {outputNativeAction: action}} : null,
      },
      preventDefault() {},
    });
  };
  const toggleSelectAll = (checked) => {
    const handler = listeners.get("change");
    handler?.({
      target: {
        matches: (sel) => sel === "[data-output-album-select-all]",
        checked,
        dataset: {},
      },
    });
  };
  return {single, requests, confirms, page, clickAction, toggleSelectAll};
}

test("output album UI exposes purge and 2-phase orphan scan->cleanup actions", async () => {
  const state = mountOutputPage();
  await new Promise(r => setTimeout(r, 25));

  const galleryHtml = state.single.get("#outputAlbumWorkspace").innerHTML;
  assert.match(galleryHtml, /彻底删除/);
  assert.match(galleryHtml, /清理孤儿文件/);

  // Select all & purge
  state.toggleSelectAll(true);
  state.clickAction("album-purge");
  await new Promise(r => setTimeout(r, 25));

  assert.ok(state.requests.some(r => r.endpoint === "image-materials/album/purge" && r.body.image_ids[0] === "img-1"));
  assert.match(state.single.get("#outputAlbumWorkspace").innerHTML, /2\.00 MB/);

  // 2-phase orphan scan -> confirm -> cleanup
  state.clickAction("album-orphan-scan");
  await new Promise(r => setTimeout(r, 25));

  assert.ok(state.requests.some(r => r.endpoint === "image-materials/album/orphans/scan"));
  const cleanupReq = state.requests.find(r => r.endpoint === "image-materials/album/orphans/cleanup");
  assert.ok(cleanupReq, "expected phase-2 orphan cleanup POST");
  assert.equal(cleanupReq.body.scan_token, "tok-orphan-1");
  assert.ok(state.confirms.some(c => /6\.00 MB/.test(c.message)));
  state.page.unmount();
});
