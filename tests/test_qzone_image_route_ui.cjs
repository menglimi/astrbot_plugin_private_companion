"use strict";
/*
 * QQ 空间「生活说说生图路线」UI 与全局搜索合同测试：
 *   1. config-editor.js 在 QZONE_SECTIONS -> life 中暴露 life_publish_image_route，
 *      带规范中文标签、说明、搜索别名及默认「跟随全局生图队列」目录项；
 *   2. imageRouteCatalogFromOutput 动态提取已启用生图路线（在线端点 / NAI / ComfyUI / SD WebUI），
 *      跳过禁用端点与不可用 NAI；
 *   3. create(["qzone"], ...) 动态拉取 model_api + "/image/output" 并刷新目录，卸载时清理事件监听；
 *   4. 全局搜索检索「生活说说生图路线」「空间生图路线」「life_publish_image_route」命中并定位至 #qzoneConfigWorkspace；
 *   5. action-page.css 在移动端/粗指针断点保证 QQ 空间工作台下拉框满足 >=44px 触控高度。
 */

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const PAGE_DIR = path.resolve(__dirname, "..", "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function loadEditorsAndSearch() {
  const listeners = new Map();
  const dispatched = [];
  const doc = {
    hidden: false,
    documentElement: { dataset: {} },
    head: { appendChild() {} },
    body: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} }, appendChild() {} },
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: () => ({
      style: {},
      dataset: {},
      classList: { add() {}, remove() {}, toggle() {} },
      setAttribute() {},
      appendChild() {},
    }),
  };
  const win = {
    document: doc,
    location: { hash: "", pathname: "/", search: "" },
    history: { replaceState() {}, pushState() {} },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatchEvent(evt) {
      dispatched.push(evt?.type || "");
      for (const fn of listeners.get(evt?.type) || []) fn(evt);
    },
    scrollTo() {},
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionWorkbench: {
      escapeHTML: s => String(s ?? ""),
      create(options) {
        return {
          group: options.group,
          options,
          mount() {},
          refresh() { return Promise.resolve(); },
          stop() {},
          unmount() {},
          start() {},
        };
      },
    },
    CompanionProduct: {
      _scopeKind: "private",
      scopeKey: () => "test",
      role: () => ({
        role_id: "role-1",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/reply",
        config_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/config",
        model_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/model",
      }),
      target: () => ({ target_id: "t1", scope_kind: "private", bot_id: "bot-1" }),
      roleTarget: () => ({ target_id: "t1", scope_kind: "private", bot_id: "bot-1" }),
      relative: route => String(route || "").replace(/^\/astrbot_plugin_private_companion\//, ""),
      targets: () => [],
      roleLabel: () => "角色",
      accountLabel: () => "账号",
      targetLabel: () => "私聊",
      connection: () => ({ state: "connected", label: "已连接" }),
      manifest: { extensions: [], providers: [] },
      extension: () => null,
      provider: () => null,
      capability: () => null,
      workspace: () => "",
      statusLabel: () => "",
      appearance: () => ({}),
      followLight: () => false,
      setAppearance: (_, v) => v,
      request: async () => ({}),
    },
  };
  const ctx = vm.createContext({
    window: win,
    document: doc,
    globalThis: win,
    Event: class Event { constructor(type) { this.type = type; } },
    CustomEvent: class CustomEvent { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    location: win.location,
    history: win.history,
    console,
    structuredClone,
    setTimeout: () => 0,
    clearTimeout() {},
    setInterval: () => 0,
    clearInterval() {},
    requestAnimationFrame: cb => cb(0),
    cancelAnimationFrame() {},
    URL,
    URLSearchParams,
  });
  vm.runInContext(readPage("config-editor.js"), ctx, { filename: "config-editor.js" });
  const appSrc = readPage("app.js");
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  assert.ok(cutoff > 0);
  vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });
  return { ctx, win, listeners, dispatched };
}

test("QZone life section declares 生活说说生图路线 with Chinese copy, aliases, and default catalog", () => {
  const { win } = loadEditorsAndSearch();
  const qzone = win.CompanionConfigEditors.spec.qzone;
  const life = qzone.sections.find(section => section.id === "life");
  assert.ok(life && life.fields.includes("life_publish_image_route"));
  assert.equal(qzone.labels.life_publish_image_route, "生活说说生图路线");
  assert.match(qzone.helps.life_publish_image_route, /跟随.*全局生图队列/);
  assert.ok(Array.isArray(qzone.searchAliases.life_publish_image_route));
  assert.ok(qzone.searchAliases.life_publish_image_route.includes("空间生图路线"));
  assert.deepEqual(
    JSON.parse(JSON.stringify(qzone.catalogs.life_publish_image_route())),
    { "": "跟随全局生图队列" },
  );
  assert.equal(qzone.audit({ life_publish_image_route: "nai" }), null);
  assert.equal(qzone.audit({ life_publish_image_route: "a".repeat(65) }), "qzone_configuration_invalid");
  assert.equal(qzone.audit({ life_publish_image_route: "nai\nbad" }), "qzone_configuration_invalid");
});

test("imageRouteCatalogFromOutput lists only enabled configured routes in priority order", () => {
  const { win } = loadEditorsAndSearch();
  const catalog = JSON.parse(JSON.stringify(win.CompanionConfigEditors.imageRouteCatalogFromOutput({
    settings: {
      enabled: true,
      backend: "auto",
      endpoints: [
        { id: "ep1", name: "主力在线", enabled: true, platform: "gemini", model: "gemini-2.5-flash-image" },
        { id: "ep_off", name: "已禁用", enabled: false, platform: "openai", model: "gpt-image-1" },
      ],
      operation_routes: {
        generate: ["online:ep1", "online:ep_off", "nai", "comfyui", "sd_webui"],
        edit: ["online:ep1", "nai"],
      },
      comfyui: { base_url: "http://127.0.0.1:8188" },
      sd_webui: { base_url: "" },
    },
    nai: { available: true, default_model: "nai-diffusion-4-5-full" },
  })));
  assert.deepEqual(Object.keys(catalog), ["", "online:ep1", "nai", "comfyui"]);
  assert.equal(catalog[""], "跟随全局生图队列");
  assert.match(catalog["online:ep1"], /主力在线.*gemini-2\.5-flash-image.*gemini/);
  assert.match(catalog.nai, /NovelAI.*nai-diffusion-4-5-full/);
  assert.equal(catalog.comfyui, "ComfyUI 本地工作流");

  const naiUnavailable = JSON.parse(JSON.stringify(win.CompanionConfigEditors.imageRouteCatalogFromOutput({
    settings: {
      enabled: true,
      operation_routes: { generate: ["nai"] },
    },
    nai: { available: false },
  })));
  assert.deepEqual(naiUnavailable, { "": "跟随全局生图队列" });
});

test("create(['qzone']) fetches enabled image routes and cleans up config listener on unmount", async () => {
  const { win, listeners, dispatched } = loadEditorsAndSearch();
  const requests = [];
  win.CompanionProduct.request = async (method, route) => {
    requests.push({ method, route });
    return {
      settings: {
        enabled: true,
        endpoints: [
          { id: "ep1", name: "主力模型", enabled: true, platform: "openai", model: "gpt-image-1" },
        ],
        operation_routes: { generate: ["online:ep1", "nai"] },
      },
      nai: { available: true, default_model: "nai-diffusion-4-5-full" },
    };
  };
  const editor = win.CompanionConfigEditors.create(["qzone"], () => ({}));
  assert.ok(editor);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests.length, 1);
  assert.equal(requests[0].method, "GET");
  assert.equal(requests[0].route, "targets/t1/roles/role-1/model/image/output");
  assert.ok(dispatched.includes("companion:catalogs-updated"));
  const catalogFn = editor.state.instances[0].options.catalogs.life_publish_image_route;
  assert.deepEqual(Object.keys(catalogFn()), ["", "online:ep1", "nai"]);

  assert.equal(listeners.get("companion:config-changed")?.size || 0, 1);
  editor.unmount();
  assert.equal(listeners.get("companion:config-changed")?.size || 0, 0);

  // Even when a view restricts sectionIds, catalogs.life_publish_image_route must stay attached.
  const sliced = win.CompanionConfigEditors.create(["qzone"], () => ({}), {
    views: { qzone: { sectionIds: ["life"] } },
  });
  assert.ok(sliced);
  await new Promise(resolve => setImmediate(resolve));
  const slicedCatalogFn = sliced.state.instances[0].options.catalogs?.life_publish_image_route;
  assert.equal(typeof slicedCatalogFn, "function");
  assert.deepEqual(Object.keys(slicedCatalogFn()), ["", "online:ep1", "nai"]);
  sliced.unmount();
});

test("Global search indexes 生活说说生图路线 and routes to #qzoneConfigWorkspace", () => {
  const { ctx } = loadEditorsAndSearch();
  for (const query of ["生活说说生图路线", "空间生图路线", "life_publish_image_route"]) {
    const results = vm.runInContext(`rankedSearchResults(${JSON.stringify(query)})`, ctx);
    assert.ok(Array.isArray(results) && results.length > 0, `expected results for ${query}`);
    const match = results.slice(0, 3).find(item => item.entry?.field === "life_publish_image_route");
    assert.ok(match, `expected life_publish_image_route in top-3 for "${query}"`);
    const loc = match.location || match.entry.location;
    assert.equal(loc.next, "manage");
    assert.equal(loc.tab, "action");
    assert.equal(loc.root, "#qzoneConfigWorkspace");
  }
});

test("action-page.css preserves >=44px touch target for QZone workbench select controls", () => {
  const css = readPage("action-page.css");
  assert.match(
    css,
    /@media\(max-width:760px\),\(pointer:coarse\)\{[\s\S]*?\.action-qzone #qzoneConfigWorkspace \.wb-control select\{min-height:44px\}/,
  );
});
