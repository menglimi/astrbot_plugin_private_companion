"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const rootDir = path.resolve(__dirname, "..");
const setupGuideSrc = fs.readFileSync(path.join(rootDir, "pages/陪伴小屋/setup-guide.js"), "utf8");
const productPageSrc = fs.readFileSync(path.join(rootDir, "pages/陪伴小屋/product-page.js"), "utf8");
const identityAppSrc = fs.readFileSync(path.join(rootDir, "pages/关系与权限/app.js"), "utf8");
const identityBundleSrc = fs.readFileSync(path.join(rootDir, "pages/陪伴小屋/workspace-bundles/identity.js"), "utf8");

function loadProductPage(catalogOverride = null) {
  const listeners = {};
  const document = {
    documentElement: {dataset: {}, style: {setProperty() {}}, classList: {toggle() {}, add() {}, remove() {}}},
    body: {dataset: {}, classList: {toggle() {}, add() {}, remove() {}}},
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: (name, fn) => { listeners[name] = fn; },
    hidden: false,
  };
  const bridge = {
    ready: async () => ({pluginName: "astrbot_plugin_private_companion"}),
    onContext: () => () => {},
    apiGet: async route => {
      if (route === "page/targets") return catalogOverride;
      if (route === "page/display-preferences") return {preferences: null};
      if (route === "page/browser-preferences") return {preferences: {selection: null}};
      if (route === "integration/manifest") return {extensions: [], providers: [], summary: {connected_count: 0}};
      return {items: []};
    },
    apiPost: async () => ({status: "ok", data: {}}),
    navigate: () => {},
  };
  const storage = new Map();
  const localStorage = {
    getItem: key => storage.get(key) ?? null,
    setItem: (key, val) => storage.set(key, String(val)),
    removeItem: key => storage.delete(key),
  };
  const sandbox = {
    window: {
      AstrBotPluginPage: bridge,
      location: {href: "http://localhost/api/plugin/page/content/astrbot_plugin_private_companion/cottage/", search: "", pathname: "/"},
      addEventListener: () => {},
      removeEventListener: () => {},
      CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
      dispatchEvent: () => {},
      matchMedia: () => ({matches: false, addEventListener: () => {}, removeEventListener: () => {}}),
      localStorage,
      document,
    },
    document,
    localStorage,
    console,
    Promise,
    Set,
    Map,
    String,
    Number,
    Object,
    Array,
    RegExp,
    Error,
    Date,
    JSON,
    Math,
    URL,
    URLSearchParams,
    setTimeout,
    clearTimeout,
    queueMicrotask,
  };
  vm.runInNewContext(productPageSrc, sandbox);
  return sandbox.window.CompanionProduct;
}

test("product-page labels handle WebChat usernames, webchat-user subjects, and keep QQ identical", async () => {
  const catalog = {
    installation_id: "inst-wc",
    operator_id: "dashboard:admin",
    operator_name: "管理员",
    targets: [
      {
        target_id: "wc-1",
        scope_kind: "private",
        platform_id: "webchat",
        platform_name: "webchat",
        account_id: "webchat",
        bot_id: "bot-wc",
        participant_id: "小白金",
        roles: [{role_id: "role-wc", role_name: "小伴", persona_ids: ["小伴"]}],
      },
    ],
  };
  const product = loadProductPage(catalog);
  await product.connect();
  await product.choose("wc-1", "role-wc", true);
  assert.equal(product.target()?.participant_id, "小白金");

  assert.equal(product.platformLabel({platform_id: "webchat"}), "WebChat");
  assert.equal(
    product.targetLabel({scope_kind: "private", platform_id: "webchat", participant_id: "小白金"}),
    "私聊 小白金",
  );
  assert.equal(
    product.targetLabel({scope_kind: "private", platform_id: "webchat", participant_id: "小白金", display_name: "小白金"}),
    "私聊 小白金",
  );
  assert.equal(
    product.subjectLabel({platform_id: "webchat", participant_id: "小白金"}),
    "小白金",
  );
  assert.equal(product.accountLabel({platform_id: "webchat", account_id: "webchat"}), "WebChat（内置）");
  assert.equal(product.accountLabel({platform_id: "webchat", account_id: "webchat-2"}), "WebChat webchat-2");
  assert.equal(product.actorLabel("webchat-user:小白金"), "小白金");
  assert.equal(product.actorLabel("webchat-user:other"), "授权用户");

  // Human-readable Chinese copy for host platform/account identity errors.
  for (const code of ["host_platform_changed", "host_account_changed", "host_account_identity_unavailable"]) {
    const label = product.errorLabel(code);
    assert.ok(label && !label.includes(code), `expected Chinese copy for ${code}, got: ${label}`);
  }

  // Zero regression on QQ / internal identifiers.
  assert.equal(
    product.targetLabel({scope_kind: "private", participant_id: "200", display_name: "朋友备注"}),
    "私聊 朋友备注（200）",
  );
  assert.equal(
    product.targetLabel({scope_kind: "private", participant_id: "onebot-user:internal"}),
    "私聊 当前对象",
  );
  assert.equal(product.accountLabel({account_id: "internal-account"}), "当前账号");
  assert.equal(product.accountLabel({account_id: "100", account_name: "小伴"}), "小伴（100）");
});

test("setup-guide renders built-in ChatUI note on Step 1 and translates host_platform_changed", async () => {
  const flush = () => new Promise(resolve => setImmediate(resolve));
  const settle = async () => { for (let i = 0; i < 8; i += 1) await flush(); };
  let html = "";
  const node = {
    addEventListener: () => {},
    removeEventListener: () => {},
    querySelector: () => null,
    get innerHTML() { return html; },
    set innerHTML(v) { html = v; },
  };
  const status = {
    binding: {bound: false, pending: false},
    binding_confirmed: false,
    prepared: false,
    ready: false,
    completed: [],
    skipped: [],
  };
  const product = {
    request: async (method, route) => {
      if (route === "setup/status") return status;
      if (route === "setup/profile") throw Object.assign(new Error("host_platform_changed"), {code: "host_platform_changed"});
      return {};
    },
    platformLabel: item => ({webchat: "WebChat", default: "QQ · OneBot"})[item.platform_name || item.platform_id],
    targets: () => [],
    accounts: () => [],
    personas: () => [],
    refreshDirectory: async () => {},
    role: () => null,
    scopeKey: () => "scope-1",
    unwrap: v => v,
  };
  const sandbox = {
    window: {
      CompanionProduct: product,
      CompanionConfigEditors: null,
      CompanionWorkbench: null,
      AstrBotPluginPage: {apiPost: async () => ({})},
      navigate: () => {},
    },
    document: {querySelector: () => null},
    Promise,
    Set,
    Map,
    String,
    Number,
    Object,
    Array,
    RegExp,
    Error,
    Date,
    JSON,
    Math,
    setTimeout,
    clearTimeout,
    sessionStorage: {getItem: () => null, setItem: () => {}, removeItem: () => {}},
  };
  vm.runInNewContext(setupGuideSrc, sandbox);
  await sandbox.window.CompanionSetup.mount(node);
  await settle();
  assert.match(html, /ChatUI（WebChat）/);
  assert.match(html, /无需额外配置适配器/);

  // Step 3 error rendering translates host_platform_changed / host_account_changed / host_account_identity_unavailable
  assert.match(setupGuideSrc, /host_platform_changed:\s*"[^"]*平台类型或实例标识/);
  assert.match(setupGuideSrc, /host_account_changed:\s*"[^"]*Bot 账号身份发生变化/);
  assert.match(setupGuideSrc, /host_account_identity_unavailable:\s*"[^"]*核验当前 Bot 账号身份/);
});

test("关系与权限 and synced workspace bundle map webchat to WebChat", () => {
  assert.match(identityAppSrc, /webchat\s*:\s*"WebChat"/);
  assert.match(identityAppSrc, /WebChat（内置）/);
  const bundleSandbox = {window: {}};
  vm.runInNewContext(identityBundleSrc, bundleSandbox);
  const decodedHtml = bundleSandbox.window.CompanionWorkspaceBundle?.identity || "";
  assert.match(decodedHtml, /webchat\s*:\s*"WebChat"/);
  assert.match(decodedHtml, /WebChat（内置）/);
});
