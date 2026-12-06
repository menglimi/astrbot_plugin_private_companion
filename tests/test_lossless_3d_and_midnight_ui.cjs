/* UI tests for midnight recent-calls decoupling, live client-side 3D toggle, and manifest hash sync. */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE_DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

test("maintenance recent-calls defaults to 全部最近 80 条 and does not vanish to 0 / N at midnight", async () => {
  const maintJs = readPage("maintenance-page.js");
  const listeners = {};
  const root = {
    innerHTML: "",
    isConnected: true,
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    removeEventListener(type, fn) { listeners[type] = (listeners[type] || []).filter(f => f !== fn); },
    querySelectorAll: () => [],
    querySelector: () => null,
  };

  // Midnight rollover: generated_at is 2026-12-06 00:02 while all 3 recent calls occurred on 2026-12-05 23:55.
  const payload = {
    generated_at: "2026-12-06T00:02:00+08:00",
    summary: { tokens: 1200, calls: 3, failures: 0 },
    daily: [{ day: "2026-12-05", tokens: 1200, calls: 3, failures: 0 }],
    history: [{ day: "2026-12-05", tokens: 1200, calls: 3, failures: 0 }],
    hourly: [],
    windows: {},
    totals: { tokens: 1200, calls: 3, failures: 0 },
    providers: [{ id: "p-main", name: "Main" }],
    recent: [
      { at: "2026-12-05T23:58:00+08:00", kind: "core_reply", provider: "p-main", tokens: 400, state: "completed" },
      { at: "2026-12-05T23:55:00+08:00", kind: "proactive.compose", provider: "p-main", tokens: 400, state: "completed" },
      { at: "2026-12-05T23:50:00+08:00", kind: "role.state.maintain", provider: "p-main", tokens: 400, state: "completed" },
    ],
    usage_sources: {
      companion: {
        generated_at: "2026-12-06T00:02:00+08:00",
        daily: [{ day: "2026-12-05", tokens: 1200, calls: 3, failures: 0 }],
        history: [{ day: "2026-12-05", tokens: 1200, calls: 3, failures: 0 }],
        hourly: [],
        windows: {},
        totals: { tokens: 1200, calls: 3, failures: 0 },
        providers: [{ id: "p-main", name: "Main" }],
        recent: [
          { at: "2026-12-05T23:58:00+08:00", kind: "core_reply", provider: "p-main", tokens: 400, state: "completed" },
          { at: "2026-12-05T23:55:00+08:00", kind: "proactive.compose", provider: "p-main", tokens: 400, state: "completed" },
          { at: "2026-12-05T23:50:00+08:00", kind: "role.state.maintain", provider: "p-main", tokens: 400, state: "completed" },
        ],
      },
    },
    runtime: { identity_scope: { dashboard_operator: "verified", role_access: "verified", token_ledger: "current_role" } },
  };

  const bridge = {
    apiGet: async (route) => {
      if (String(route).includes("maintenance")) return { status: "ok", data: payload };
      return { status: "ok", data: {} };
    },
    apiPost: async () => ({ status: "ok", data: {} }),
  };

  const sandbox = {
    window: {
      AstrBotPluginPage: bridge,
      CompanionProduct: {
        hosted: () => true,
        scopeKey: () => "scope-midnight",
        roleLabel: () => "测试角色",
        role: () => ({ role_id: "r1", model_api: "/astrbot_plugin_private_companion/models" }),
        target: () => ({ id: "t1", scope_kind: "private" }),
        roleTarget: () => ({
          id: "t1",
          scope_kind: "private",
          roles: [{ role_id: "r1", model_api: "/astrbot_plugin_private_companion/models" }],
        }),
        connection: () => ({ state: "connected" }),
        bridgeNow: () => bridge,
        bridgeFor: async () => bridge,
        request: async (_method, endpoint) => {
          if (String(endpoint).includes("maintenance")) return payload;
          return {};
        },
        whenBridgeReady: async () => true,
      },
      lucide: { createIcons() {} },
      addEventListener() {},
      removeEventListener() {},
    },
    document: { documentElement: { dataset: {} }, hidden: false, addEventListener() {}, removeEventListener() {} },
    localStorage: { getItem: () => null, setItem() {} },
    sessionStorage: { getItem: () => null, setItem() {} },
    URLSearchParams, Date, Intl, Math, JSON, Object, Array, Map, Set, Number, String, Boolean, RegExp, Promise,
    setTimeout, clearTimeout, console,
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(maintJs, sandbox);

  sandbox.window.CompanionMaintenancePage.mount(root, { activeView: "recent" });
  await new Promise(resolve => setTimeout(resolve, 30));

  // Default recentPeriod is "all" (全部最近 80 条) so midnight NEVER hides yesterday's 3 recent calls!
  assert.match(root.innerHTML, /data-recent-period/);
  assert.match(root.innerHTML, /全部最近 80 条/);
  assert.match(root.innerHTML, /3 \/ 3 条/, "crossing midnight must still show all 3 recent calls by default");

  // Switching recentPeriod to "today" filters to 0 / 3 条 cleanly
  for (const fn of listeners.change || []) {
    fn({ target: { matches: s => s === "[data-recent-period]", value: "today" } });
  }
  assert.match(root.innerHTML, /0 \/ 3 条/);

  // Switching recentPeriod to "date" reveals [data-recent-date] and selecting 2026-12-05 restores 3 / 3 条
  for (const fn of listeners.change || []) {
    fn({ target: { matches: s => s === "[data-recent-period]", value: "date" } });
  }
  assert.match(root.innerHTML, /data-recent-date/);
  for (const fn of listeners.change || []) {
    fn({ target: { matches: s => s === "[data-recent-date]", value: "2026-12-05" } });
  }
  assert.match(root.innerHTML, /3 \/ 3 条/);

  sandbox.window.CompanionMaintenancePage.unmount();
});

test("client-side 3D cottage render toggle switches live in app.js without reload and updates appearance-page.js", () => {
  const appearanceJs = readPage("appearance-page.js");
  let lite3D = false;
  const root = {
    innerHTML: "",
    listeners: {},
    addEventListener(t, fn) { this.listeners[t] = fn; },
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  const sandbox = {
    window: {
      CompanionTheme: { THEMES: [{ id: "courtyard", label: "庭院", note: "明朗", mode: "light", light: "day" }] },
      CompanionProduct: {
        appearance: () => ({ theme: "courtyard", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
        followLight: () => false,
      },
      CompanionDisplayPreferences: {
        largeText: () => false,
        liteRoom3D: () => lite3D,
        setLiteRoom3D: value => { lite3D = Boolean(value); return lite3D; },
      },
      matchMedia: () => ({ matches: false }),
    },
    document: { documentElement: { dataset: {} } },
    setTimeout, clearTimeout,
  };
  vm.runInNewContext(appearanceJs, sandbox);
  sandbox.window.CompanionAppearancePage.mount(root);
  assert.match(root.innerHTML, /关闭 3D 小屋场景渲染（仅保留轻量文字入口）/);
  assert.match(root.innerHTML, /data-ap-lite-3d/);

  const switchEl = {
    dataset: { apLite3d: "" },
    classes: new Set(),
    attrs: {},
    classList: { toggle(n, on) { on ? switchEl.classes.add(n) : switchEl.classes.delete(n); } },
    setAttribute(k, v) { switchEl.attrs[k] = v; },
    closest: sel => (sel === "[data-ap-lite-3d]" ? switchEl : null),
  };
  root.listeners.click({ target: switchEl });
  assert.equal(lite3D, true);
  assert.equal(switchEl.attrs["aria-checked"], "true");

  root.listeners.click({ target: switchEl });
  assert.equal(lite3D, false);
  assert.equal(switchEl.attrs["aria-checked"], "false");
  sandbox.window.CompanionAppearancePage.unmount();
});

test("index.html uses 12-hex content hashes matching page-build.json for all modified scripts", () => {
  const indexHtml = readPage("index.html");
  const buildJson = JSON.parse(readPage("page-build.json"));
  const files = buildJson.files || {};
  for (const script of ["app.js", "appearance-page.js", "maintenance-page.js", "product-page.js",
                        "room-editor.js", "search-engine.js", "tuning-page.js"]) {
    const sha256 = files[script];
    assert.ok(typeof sha256 === "string" && /^[0-9a-f]{64}$/.test(sha256),
      `missing sha256 in page-build.json for ${script}`);
    const expectedHash = sha256.slice(0, 12);
    assert.ok(indexHtml.includes(`${script}?v=${expectedHash}`),
      `index.html must reference ${script}?v=${expectedHash}`);
  }
});
