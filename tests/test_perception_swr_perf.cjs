"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {performance} = require("node:perf_hooks");

const overviewSource = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/perception-overview.js"), "utf8");
const huaweiSource = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/huawei-health-page.js"), "utf8");
const extPanelSource = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/native-extension-panel.js"), "utf8");
const appSource = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/app.js"), "utf8");

function buildOverviewHarness({embedModelProjections = true, deferred = false} = {}) {
  let listener = null;
  let innerHtmlWrites = 0;
  const lucideCalls = [];
  const requested = [];
  const bridgeRequests = [];
  const rafQueue = [];
  let rafId = 0;
  const resolvers = [];

  const maybeDefer = value => {
    if (!deferred) return Promise.resolve(value);
    return new Promise(resolve => { resolvers.push(() => resolve(value)); });
  };

  const parentNodes = {
    "#perception-detail-mihome": {hidden: true},
    "#mihomeStatusWorkspace": {innerHTML: ""},
    "#perceptionRecallWorkspace": {innerHTML: ""},
    "#perceptionInjectionWorkspace": {innerHTML: ""},
    "#perceptionBalanceSourceWorkspace": {
      innerHTML: "", handlers: {},
      addEventListener(type, h) { this.handlers[type] = h; },
      querySelector() { return null; },
    },
  };

  let htmlValue = "";
  const root = {
    isConnected: true,
    handlers: {},
    get innerHTML() { return htmlValue; },
    set innerHTML(v) { innerHtmlWrites += 1; htmlValue = String(v); },
    addEventListener(type, h) { this.handlers[type] = h; },
    removeEventListener(type) { delete this.handlers[type]; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    parentElement: {querySelector(sel) { return parentNodes[sel] || null; }},
  };

  const snapshot = {
    ready: true,
    environment: {weatherReady: true, alertsReady: true, locationName: "测试城市", weatherEnabled: true, timezone: "Europe/Berlin"},
    model: {calendarEnabled: true, timezone: "Europe/Berlin", modalitiesEnabled: true},
    contact: {dateCheckinEnabled: true, lookaheadDays: 7, timezone: "Europe/Berlin", balanceAwarenessEnabled: true, automaticAllowed: true, dates: "[]"},
    news: {ready: true, assembled: true, networkStatus: "succeeded", itemCount: 1, label: "测试源", sourceKind: "rss", lastCheckedAt: "2026-10-01 10:00"},
  };

  const voiceProjection = {
    languages: [{k: "zh-CN", n: "中文", bind: "tts-main"}],
    providers: [{id: "tts-main", label: "TTS 主路由", model: "tts-swr-model"}],
    catalog_state: "ready",
    voice_enabled: true,
  };
  const imageProjection = {
    actions: [{action: "image.generate", enabled: true, owner: "Image 扩展", provider_id: "img-swr", state: "ready"}],
    preferred_image: {model: "img-swr-model", name: "测试生图", enabled: true},
  };
  const modelPayload = {
    tasks: [
      {kind: "conversation.reply", fields: {provider: {value: "p-main"}}},
      {kind: "vision.review", fields: {provider: {value: "p-vision"}}},
    ],
    providers: [
      {id: "p-main", model: "chat-swr-model"},
      {id: "p-vision", model: "vision-swr-model"},
    ],
    ...(embedModelProjections ? {voice_projection: voiceProjection, image_projection: imageProjection} : {}),
  };
  const runtimePayload = {
    observed_at: "2026-10-01T10:00:00Z",
    weather: {state: "available", location: "测试城市", provider: "qweather", condition: "晴", temperature_c: 21, observed_at: "2026-10-01T09:59:00Z", alerts: []},
    screen: {state: "empty"},
    reality: {state: "ready", snapshot: {}},
    calendar: {status: "available", timezone: "Europe/Berlin", local_date: "2026-10-01", weekday: "星期四"},
    camera: {state: "ready", enabled: true},
    other_injections: [],
  };

  const product = {
    scopeKey: () => "scope-swr",
    role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model", perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "reply"}),
    windowRole: () => product.role(),
    selection: () => ({target_id: "t-1", bot_id: "b-1", role_id: "role-1"}),
    roleSelection: () => ({target_id: "t-1", bot_id: "b-1", role_id: "role-1"}),
    target: () => ({target_id: "t-1", bot_id: "b-1", scope_kind: "private"}),
    relative: v => v,
    unwrap: v => v,
    request: (_method, route) => {
      requested.push(route);
      if (route.endsWith("/runtime")) return maybeDefer(runtimePayload);
      if (route.endsWith("/balance")) return maybeDefer({configured: true, available: true, provider: "multi_station", provider_label: "多站点额度看板", currency_label: "CNY", amount: "88.50", observed_at: "2026-10-01T09:59:00Z", state: "available"});
      if (route.endsWith("/voice")) return maybeDefer(voiceProjection);
      if (route.endsWith("/image")) return maybeDefer(imageProjection);
      if (route === "huawei-health/status") return maybeDefer({bound: false, latest: null});
      if (route === "reply/recalls") return maybeDefer({enabled: false, entries: []});
      if (route.endsWith("/materials")) return maybeDefer({state: "ready", count: 0, items: []});
      return maybeDefer(modelPayload);
    },
    bridgeNow: () => ({
      apiGet: route => {
        bridgeRequests.push(route);
        if (route === "semantic") return maybeDefer({settings: {analysis_provider: "vision-swr"}});
        if (route === "extensions") return maybeDefer({extensions: {reality: {settings: {enabled: true, mihome: {enabled: false}}, management: {mihome: {tool_settings: {enable_readonly_tool: false}, devices: []}}}}});
        if (route === "host-options/balance") return maybeDefer({service_balance: {source: "none", source_state: "not_configured", provider: "newapi", url: "", user_id: "", value_divisor: "500000", has_api_key: false}, edit_tokens: {balance: "e".repeat(64)}});
        return maybeDefer({});
      },
    }),
  };

  const native = {
    subscribe(cb) { listener = cb; cb(snapshot); return () => { listener = null; }; },
    refresh() {},
  };

  const windowObj = {
    CompanionProduct: product,
    CompanionNativePerceptionPage: native,
    lucide: {createIcons(opts) { lucideCalls.push(opts); }},
  };

  const requestAnimationFrame = cb => {
    const id = ++rafId;
    rafQueue.push({id, cb});
    return id;
  };
  const cancelAnimationFrame = id => {
    const idx = rafQueue.findIndex(item => item.id === id);
    if (idx >= 0) rafQueue.splice(idx, 1);
  };

  vm.runInNewContext(overviewSource, {
    window: windowObj,
    Date, Intl, JSON, Number, String, Array, Object, RegExp, Map, Set, AbortController,
    setInterval: () => 1,
    clearInterval: () => {},
    setTimeout, clearTimeout,
    requestAnimationFrame, cancelAnimationFrame,
  });

  return {
    page: windowObj.CompanionPerceptionOverviewPage,
    root,
    requested,
    bridgeRequests,
    lucideCalls,
    get innerHtmlWrites() { return innerHtmlWrites; },
    resetCounts() { innerHtmlWrites = 0; lucideCalls.length = 0; requested.length = 0; bridgeRequests.length = 0; },
    flushRaf() {
      const batch = rafQueue.splice(0, rafQueue.length);
      for (const item of batch) item.cb();
    },
    resolveAll() {
      const batch = resolvers.splice(0, resolvers.length);
      for (const fn of batch) fn();
    },
    setDeferred(val) { deferred = val; },
    emit(next) { listener?.(next); },
  };
}

test("warm SWR remount renders cached cards in <16ms with zero 读取中 flash and coalesces rAF renders", async () => {
  const h = buildOverviewHarness({embedModelProjections: true, deferred: false});
  h.page.mount(h.root);
  await new Promise(resolve => setImmediate(resolve));
  h.flushRaf();

  assert.match(h.root.innerHTML, /chat-swr-model/);
  assert.match(h.root.innerHTML, /tts-swr-model/);
  assert.match(h.root.innerHTML, /img-swr-model/);
  assert.match(h.root.innerHTML, /21°C/);
  // Embedded projections from /model eliminate separate /model/voice and /model/image fetches.
  assert.equal(h.requested.some(r => r.endsWith("/voice")), false, "must not fetch /model/voice when embedded");
  assert.equal(h.requested.some(r => r.endsWith("/image")), false, "must not fetch /model/image when embedded");
  // Every lucide.createIcons call must be root-scoped (never full-document).
  assert.ok(h.lucideCalls.length > 0);
  for (const call of h.lucideCalls) {
    assert.ok(call && call.root, "lucide.createIcons must pass a scoped root");
  }

  // Remount with deferred network to simulate slow network on tab switch.
  h.page.unmount();
  h.resetCounts();
  h.setDeferred(true);

  const t0 = performance.now();
  h.page.mount(h.root);
  const warmPaintMs = performance.now() - t0;

  assert.ok(warmPaintMs < 16, `warm SWR first-paint must be <16ms, got ${warmPaintMs.toFixed(2)}ms`);
  assert.equal(h.innerHtmlWrites, 1, "warm mount must perform exactly 1 synchronous DOM paint before network settles");
  assert.doesNotMatch(h.root.innerHTML, /读取中/, "warm SWR remount must never flash 读取中");
  assert.match(h.root.innerHTML, /真实状态已同步/);
  assert.match(h.root.innerHTML, /chat-swr-model/);
  assert.match(h.root.innerHTML, /tts-swr-model/);
  assert.match(h.root.innerHTML, /img-swr-model/);
  assert.match(h.root.innerHTML, /21°C/);

  // Resolve ALL concurrent background responses in one turn -> coalesced into 1 rAF rebuild.
  h.resolveAll();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.innerHtmlWrites, 1, "background resolutions wait for coalesced rAF frame");
  h.flushRaf();
  assert.equal(h.innerHtmlWrites, 2, "all 9 background completions coalesce into 1 single rAF DOM rebuild");
  assert.ok(h.lucideCalls.every(call => Boolean(call?.root)), "all coalesced lucide calls stay scoped");
  h.page.unmount();
});

test("cold mount with rAF coalesces 23 legacy rebuilds down to <=3 DOM rebuilds", async () => {
  const h = buildOverviewHarness({embedModelProjections: true, deferred: false});
  h.page.mount(h.root);
  assert.equal(h.innerHtmlWrites, 1, "cold mount does only 1 initial paint before awaits resolve");
  await new Promise(resolve => setImmediate(resolve));
  h.flushRaf();
  assert.ok(h.innerHtmlWrites <= 3, `expected <=3 DOM rebuilds on cold mount, got ${h.innerHtmlWrites}`);
  assert.equal(h.requested.some(r => r.endsWith("/voice")), false);
  assert.equal(h.requested.some(r => r.endsWith("/image")), false);
  h.page.unmount();
});

test("Huawei Health reuses cached perception-native status without duplicate GET", async () => {
  const requests = [];
  const root = {isConnected: true, innerHTML: "", addEventListener() {}, removeEventListener() {}, querySelector() { return null; }};
  const product = {
    hosted: () => true,
    role: () => ({perception_native_api: "/astrbot_plugin_private_companion/perception-native"}),
    relative: v => v.replace(/^\/astrbot_plugin_private_companion\//, ""),
    request: async (_method, route) => {
      requests.push(route);
      if (route === "huawei-health/status") {
        return {bound: false, cookie: {exists: false, count: 0}, token: {cached: false, left: 0}, credentials: {state: "absent"}, login: {state: "IDLE"}, browser: {found: true}};
      }
      return {model: {edit_token: "tok", settings: {health_enabled: true, health_proactive_enabled: false}}};
    },
  };
  const nativeCached = {model: {edit_token: "tok", settings: {health_enabled: true, health_proactive_enabled: false}}};
  const windowObj = {
    CompanionProduct: product,
    CompanionNativePerceptionPage: {cachedStatus: p => (p === "perception-native" ? nativeCached : null)},
  };
  vm.runInNewContext(huaweiSource, {window: windowObj, crypto, setInterval, clearInterval, setTimeout, clearTimeout, console});
  windowObj.CompanionHuaweiHealthPage.mount(root);
  for (let i = 0; i < 6; i += 1) await new Promise(resolve => setImmediate(resolve));

  assert.deepEqual(requests, ["huawei-health/status"], "must reuse cached perception-native instead of issuing duplicate GET");
  assert.match(root.innerHTML, /健康摘要进入当前私聊/);
  windowObj.CompanionHuaweiHealthPage.unmount();
});

test("CompanionNativeExtensionPanel.fetchExtensions deduplicates concurrent GET extensions", async () => {
  let calls = 0;
  let release;
  const windowObj = {
    CompanionProduct: {
      request: (_method, route) => {
        if (route === "extensions") {
          calls += 1;
          return new Promise(resolve => { release = () => resolve({extensions: {reality: {settings: {}, schema: {}, revision: "r1"}}}); });
        }
        return Promise.resolve({});
      },
    },
  };
  vm.runInNewContext(extPanelSource, {window: windowObj, Date, JSON, Map, Set, Object, Array, String, Number, RegExp, Promise, setTimeout, clearTimeout});
  const p1 = windowObj.CompanionNativeExtensionPanel.fetchExtensions();
  const p2 = windowObj.CompanionNativeExtensionPanel.fetchExtensions();
  assert.equal(calls, 1, "concurrent callers share one single-flight GET extensions");
  release();
  const [r1, r2] = await Promise.all([p1, p2]);
  assert.deepEqual(r1, r2);
  // Warm short-TTL reuse
  await windowObj.CompanionNativeExtensionPanel.fetchExtensions();
  assert.equal(calls, 1, "warm TTL avoids duplicate GET extensions within 2s");
  windowObj.CompanionNativeExtensionPanel.invalidateExtensionsCache();
  const p3 = windowObj.CompanionNativeExtensionPanel.fetchExtensions();
  assert.equal(calls, 2, "invalidateExtensionsCache forces fresh fetch");
  release();
  await p3;
});

test("app.js lazy-mounts hidden perception subpanels only when revealed", () => {
  assert.match(appSource, /function isHiddenPerceptionHost\(/);
  assert.match(appSource, /function mountPerceptionSubpanels\(/);
  assert.match(appSource, /window\.__companionMountPerceptionSubpanels\?\.\(\{modelTab\}\)/);
  assert.match(appSource, /window\.__companionMountPerceptionSubpanels\?\.\(\)/);

  const helperCode = appSource.match(/const mountedPerceptionHosts = new WeakSet\(\);[\s\S]*?function isHiddenPerceptionHost\([\s\S]*?\n\}/)?.[0];
  assert.ok(helperCode, "isHiddenPerceptionHost helper must exist");

  const workspace = {id: "perceptionConfigWorkspace", hidden: true, children: [], contains(n) { return this.children.includes(n); }};
  const pageHealth = {hidden: true};
  const paneAccess = {hidden: false};
  const paneDevices = {hidden: true};
  const huaweiNode = {closest(sel) { return sel === "[data-perception-page]" ? pageHealth : null; }};
  const realityDeviceNode = {closest(sel) { return sel === "[data-perception-page]" ? {hidden: false} : sel === "[data-reality-panel]" ? paneDevices : null; }};
  const realityAccessNode = {closest(sel) { return sel === "[data-perception-page]" ? {hidden: false} : sel === "[data-reality-panel]" ? paneAccess : null; }};
  const outsideNode = {closest() { return null; }};
  workspace.children.push(huaweiNode, realityDeviceNode, realityAccessNode);

  const ctx = {document: {getElementById: id => (id === "perceptionConfigWorkspace" ? workspace : null)}};
  vm.runInNewContext(`${helperCode}\nglobalThis.isHiddenPerceptionHost = isHiddenPerceptionHost;`, ctx);

  // Tab-open state: workspace is hidden -> all subpanels inside workspace are skipped; outside nodes mount normally.
  assert.equal(ctx.isHiddenPerceptionHost(huaweiNode), true);
  assert.equal(ctx.isHiddenPerceptionHost(realityAccessNode), true);
  assert.equal(ctx.isHiddenPerceptionHost(realityDeviceNode), true);
  assert.equal(ctx.isHiddenPerceptionHost(outsideNode), false);

  // Reveal workspace + health page -> health mounts, hidden reality devices stays unmounted.
  workspace.hidden = false;
  pageHealth.hidden = false;
  assert.equal(ctx.isHiddenPerceptionHost(huaweiNode), false);
  assert.equal(ctx.isHiddenPerceptionHost(realityAccessNode), false);
  assert.equal(ctx.isHiddenPerceptionHost(realityDeviceNode), true);

  // Reveal reality devices pane -> now mounts on demand.
  paneDevices.hidden = false;
  assert.equal(ctx.isHiddenPerceptionHost(realityDeviceNode), false);
});

test("dashboard-summary BFF collapses perception tab open into 1 HTTP request and warm resume skips redraw in <16ms", async () => {
  const requested = [];
  const bridgeRequests = [];
  let innerHtmlWrites = 0;
  const lucideCalls = [];
  let mutationEpoch = 0;

  const summaryPayload = {
    schema_version: 1,
    observed_at: "2026-10-01T10:00:00Z",
    scope: "window",
    layer: "window",
    native_perception: {
      environment: {
        settings: {
          planning_timezone: "Europe/Berlin",
          planning_annual_calendars: "[]",
          planning_weather_enabled: true,
          planning_weather_location: JSON.stringify({name: "测试城市"}),
          planning_weather_max_age_minutes: 30,
        },
        sources: {weather_ready: true, weather_provider: "qweather", alerts_ready: true},
      },
      model: {settings: {calendar_enabled: true, calendar_timezone: "Europe/Berlin"}, edit_token: "a".repeat(64)},
      contact: {settings: {balance_awareness_enabled: true}, effective: {automatic_allowed: true}, dates: "[]", lookaheadDays: 7},
      news: {settings: {}, edit_token: "b".repeat(64), source: {ready: true, assembled: true, kind: "rss", label: "测试源"}, diagnostic: {network_status: "succeeded", item_count: 1}},
    },
    runtime: {
      observed_at: "2026-10-01T10:00:00Z",
      weather: {state: "available", location: "测试城市", provider: "qweather", condition: "晴", temperature_c: 21, observed_at: "2026-10-01T09:59:00Z", alerts: []},
      screen: {state: "empty"},
      reality: {state: "ready", snapshot: {}},
      calendar: {status: "available", timezone: "Europe/Berlin", local_date: "2026-10-01", weekday: "星期四"},
      camera: {state: "ready", enabled: true},
      other_injections: [],
    },
    model: {
      tasks: [{kind: "conversation.reply", fields: {provider: {value: "p-main"}}}],
      providers: [{id: "p-main", model: "chat-bff-model"}],
      voice_projection: {languages: [{k: "zh-CN", n: "中文", bind: "tts-1"}], providers: [{id: "tts-1", model: "tts-bff-model"}], catalog_state: "ready", voice_enabled: true},
      image_projection: {actions: [{action: "image.generate", enabled: true, owner: "Image 扩展", state: "ready"}], preferred_image: {model: "img-bff-model", name: "测试生图", enabled: true}},
    },
    semantic: {settings: {analysis_provider: "vision-bff"}, catalog: {reaction: {enabled: 12, disabled: 0, total: 12, embedded: 12}}},
    extensions: {extensions: {reality: {settings: {enabled: true, mihome: {enabled: false}}, management: {mihome: {tool_settings: {enable_readonly_tool: false}, devices: []}}}}},
    huawei_health: {bound: false, latest: null},
    materials: {state: "ready", count: 0, shared_count: 0, items: []},
    balance_config: {service_balance: {source: "none", source_state: "not_configured", provider: "newapi", url: "", user_id: "", value_divisor: "500000", has_api_key: false}, edit_tokens: {balance: "e".repeat(64)}},
    balance_status: {configured: true, available: true, provider: "multi_station", provider_label: "多站点", currency_label: "CNY", amount: "88.50", observed_at: "2026-10-01T09:59:00Z", state: "available"},
    recalls: {enabled: false, entries: []},
    errors: {},
  };

  let htmlValue = "";
  const root = {
    isConnected: true,
    dataset: {},
    handlers: {},
    get innerHTML() { return htmlValue; },
    set innerHTML(v) { innerHtmlWrites += 1; htmlValue = String(v); },
    addEventListener(type, h) { this.handlers[type] = h; },
    removeEventListener(type) { delete this.handlers[type]; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    parentElement: {querySelector() { return null; }},
  };

  const product = {
    hosted: () => true,
    scopeKey: () => "scope-bff",
    getMutationEpoch: () => mutationEpoch,
    invalidateGetCache: () => { mutationEpoch += 1; },
    role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model", perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "reply"}),
    windowRole: () => product.role(),
    selection: () => ({target_id: "t-1", bot_id: "b-1", role_id: "role-1"}),
    roleSelection: () => ({target_id: "t-1", bot_id: "b-1", role_id: "role-1"}),
    target: () => ({target_id: "t-1", bot_id: "b-1", scope_kind: "private"}),
    relative: v => v.replace(/^\/astrbot_plugin_private_companion\//, ""),
    unwrap: v => v,
    request: async (_method, route, query) => {
      requested.push({route, query});
      if (route.endsWith("/dashboard-summary")) return summaryPayload;
      throw new Error(`unexpected individual request: ${route}`);
    },
    bridgeNow: () => ({apiGet: async route => { bridgeRequests.push(route); return {}; }}),
  };

  const windowObj = {
    CompanionProduct: product,
    CompanionNativePerceptionPage: {
      subscribe() { return () => {}; },
      refresh() {},
    },
    lucide: {createIcons(opts) { lucideCalls.push(opts); }},
  };

  vm.runInNewContext(overviewSource, {
    window: windowObj,
    Date, Intl, JSON, Number, String, Array, Object, RegExp, Map, Set, AbortController,
    setInterval: () => 1, clearInterval: () => {}, setTimeout, clearTimeout,
  });

  const page = windowObj.CompanionPerceptionOverviewPage;
  page.mount(root);
  await new Promise(resolve => setImmediate(resolve));

  // 1 single BFF HTTP request replaces 16 separate requests!
  assert.equal(requested.length, 1, `expected exactly 1 BFF request, got ${requested.length}`);
  assert.equal(requested[0].route, "perception-native/dashboard-summary");
  assert.equal(bridgeRequests.length, 0, "must not fire separate bridge requests when dashboard-summary succeeds");
  assert.match(root.innerHTML, /chat-bff-model/);
  assert.match(root.innerHTML, /tts-bff-model/);
  assert.match(root.innerHTML, /img-bff-model/);
  assert.match(root.innerHTML, /21°C/);
  assert.equal(page.hasRenderedOverview(), true);
  assert.equal(page.isFresh(), true);

  // Warm tab-switch suspend -> resume within 15s: <16ms, 0 DOM rebuilds, 0 lucide calls, 0 HTTP requests!
  const writesBefore = innerHtmlWrites;
  const lucideBefore = lucideCalls.length;
  const reqsBefore = requested.length;
  page.suspend();
  const t0 = performance.now();
  const resumed = page.resume();
  const resumeMs = performance.now() - t0;

  assert.equal(resumed, true);
  assert.ok(resumeMs < 16, `warm tab-switch resume must be <16ms, got ${resumeMs.toFixed(2)}ms`);
  assert.equal(innerHtmlWrites, writesBefore, "warm resume must skip root.innerHTML rebuild");
  assert.equal(lucideCalls.length, lucideBefore, "warm resume must skip lucide.createIcons");
  assert.equal(requested.length, reqsBefore, "warm resume within 15s must fire 0 HTTP requests");
  assert.doesNotMatch(root.innerHTML, /读取中/);

  // After a cross-tab mutation (mutationEpoch bumps), resume triggers 1 background SWR refresh,
  // and diff-skip avoids DOM rewrite when rendered HTML is unchanged!
  mutationEpoch += 1;
  page.resume();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requested.length, reqsBefore + 1, "post-mutation resume kicks 1 background BFF refresh");
  assert.equal(innerHtmlWrites, writesBefore, "identical BFF summary must diff-skip root.innerHTML rewrite");

  page.unmount();
});

test("dashboard-summary falls back gracefully to individual endpoints on 404 from older backends", async () => {
  const requested = [];
  const bridgeRequests = [];
  const root = {isConnected: true, dataset: {}, innerHTML: "", addEventListener() {}, removeEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; }, parentElement: {querySelector() { return null; }}};

  const product = {
    hosted: () => true,
    scopeKey: () => "scope-404",
    role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model", perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "/astrbot_plugin_private_companion/reply"}),
    windowRole: () => product.role(),
    selection: () => ({target_id: "t-1", bot_id: "b-1", role_id: "role-1"}),
    roleSelection: () => ({target_id: "t-1", bot_id: "b-1", role_id: "role-1"}),
    target: () => ({target_id: "t-1", bot_id: "b-1", scope_kind: "private"}),
    relative: v => v.replace(/^\/astrbot_plugin_private_companion\//, ""),
    unwrap: v => v,
    request: async (_method, route) => {
      requested.push(route);
      if (route.endsWith("/dashboard-summary")) {
        throw Object.assign(new Error("未找到该路由"), {code: "plugin_route_missing"});
      }
      if (route === "perception-native/runtime") {
        return {observed_at: "2026-10-01T10:00:00Z", weather: {state: "available", location: "旧版城", condition: "多云", temperature_c: 18, observed_at: "2026-10-01T09:59:00Z", alerts: []}, screen: {state: "empty"}, reality: {state: "ready", snapshot: {}}, calendar: {status: "available", timezone: "Europe/Berlin", local_date: "2026-10-01"}, camera: {state: "ready", enabled: true}, other_injections: []};
      }
      if (route === "model") {
        return {tasks: [{kind: "conversation.reply", fields: {provider: {value: "p1"}}}], providers: [{id: "p1", model: "fallback-chat-model"}], voice_projection: {languages: [], providers: [], voice_enabled: false}, image_projection: {actions: []}};
      }
      if (route === "model/balance") return {configured: false, available: false, state: "not_configured"};
      if (route === "huawei-health/status") return {bound: false, latest: null};
      if (route === "reply/recalls") return {enabled: false, entries: []};
      if (route === "perception-native/materials") return {state: "ready", count: 0, items: []};
      return {};
    },
    bridgeNow: () => ({
      apiGet: async route => {
        bridgeRequests.push(route);
        if (route === "semantic") return {settings: {analysis_provider: ""}};
        if (route === "extensions") return {extensions: {reality: {settings: {enabled: false}, management: {mihome: {tool_settings: {enable_readonly_tool: false}, devices: []}}}}};
        if (route === "host-options/balance") return {service_balance: {source: "none", source_state: "not_configured"}, edit_tokens: {balance: "c".repeat(64)}};
        return {};
      },
    }),
  };
  const windowObj = {CompanionProduct: product, CompanionNativePerceptionPage: {subscribe() { return () => {}; }, refresh() {}}};
  vm.runInNewContext(overviewSource, {window: windowObj, Date, Intl, JSON, Number, String, Array, Object, RegExp, Map, Set, AbortController, setInterval: () => 1, clearInterval: () => {}, setTimeout, clearTimeout});

  windowObj.CompanionPerceptionOverviewPage.mount(root);
  for (let i = 0; i < 6; i += 1) await new Promise(resolve => setImmediate(resolve));

  assert.ok(requested.includes("perception-native/dashboard-summary"), "must probe dashboard-summary first");
  assert.ok(requested.includes("model"), "must fall back to individual /model on 404");
  assert.ok(requested.includes("perception-native/runtime"), "must fall back to /runtime on 404");
  assert.match(root.innerHTML, /fallback-chat-model/);
  assert.match(root.innerHTML, /18°C/);
  windowObj.CompanionPerceptionOverviewPage.unmount();
});

test("in-flight GET deduplicator collapses 5 simultaneous proactive.contact calls into 1 fetch and invalidates on POST", async () => {
  const productSource = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/product-page.js"), "utf8");
  let getCalls = 0;
  let postCalls = 0;
  let releaseGet = null;
  const bridge = {
    ready: async () => ({pluginName: "astrbot_plugin_private_companion"}),
    apiGet: (route, query) => {
      if (route === "config" && query?.sections === "proactive.contact") {
        getCalls += 1;
        return new Promise(resolve => {
          releaseGet = () => resolve({status: "ok", data: {sections: {"proactive.contact": {rev: getCalls, settings: {enabled: true}}}}});
        });
      }
      if (route === "page/targets") return Promise.resolve({status: "ok", data: {installation_id: "inst-1", operator_id: "op-1", targets: []}});
      return Promise.resolve({status: "ok", data: {}});
    },
    apiPost: async () => {
      postCalls += 1;
      return {status: "ok", data: {saved: true}};
    },
  };
  const docEl = {dataset: {}};
  const windowObj = {
    AstrBotPluginPage: bridge,
    document: {documentElement: docEl, body: {classList: {contains: () => false}}, querySelectorAll: () => [], addEventListener() {}},
    addEventListener() {},
    dispatchEvent() {},
    matchMedia: () => ({matches: false}),
  };
  vm.runInNewContext(productSource, {
    window: windowObj,
    document: windowObj.document,
    globalThis: windowObj,
    Date, JSON, Map, Set, Object, Array, String, Number, RegExp, Promise, WeakSet,
    setTimeout, clearTimeout, console, structuredClone,
  });
  await windowObj.CompanionProduct.connect(() => {});

  // Fire 5 simultaneous identical GET config?sections=proactive.contact requests.
  const calls = Array.from({length: 5}, () =>
    windowObj.CompanionProduct.request("GET", "config", {sections: "proactive.contact"})
  );
  assert.equal(getCalls, 1, "5 simultaneous identical GETs must collapse into 1 network call");
  releaseGet();
  const results = await Promise.all(calls);
  assert.equal(results.length, 5);
  assert.equal(results[0].sections["proactive.contact"].rev, 1);
  assert.equal(results[4].sections["proactive.contact"].rev, 1);
  // Cloned responses remain isolated.
  results[0].sections["proactive.contact"].settings.enabled = false;
  assert.equal(results[1].sections["proactive.contact"].settings.enabled, true);

  // Warm TTL reuse within 15s fires 0 additional GETs.
  const cachedRes = await windowObj.CompanionProduct.request("GET", "config", {sections: "proactive.contact"});
  assert.equal(getCalls, 1, "warm TTL cache must avoid duplicate GET within 15s");
  assert.equal(cachedRes.sections["proactive.contact"].rev, 1);

  // Mutating POST automatically invalidates the GET cache.
  const postsBefore = postCalls;
  await windowObj.CompanionProduct.request("POST", "config/configure", {section: "proactive.contact"});
  assert.equal(postCalls, postsBefore + 1);
  const afterPostPromise = windowObj.CompanionProduct.request("GET", "config", {sections: "proactive.contact"});
  assert.equal(getCalls, 2, "POST must invalidate GET cache so next GET fetches fresh");
  releaseGet();
  const freshRes = await afterPostPromise;
  assert.equal(freshRes.sections["proactive.contact"].rev, 2);
});

test("app.js lazy-mounts hidden perception config editors and preserves panel on warm tab switch; mobile filter strip has pure-token trailing padding", () => {
  assert.match(appSource, /function mountPerceptionConfigEditors\(/);
  assert.match(appSource, /let cachedPerceptionPanel = null;/);
  assert.match(appSource, /function canParkPerceptionPanel\(/);
  assert.match(appSource, /function parkPerceptionPanel\(/);
  assert.match(appSource, /CompanionPerceptionOverviewPage\?\.suspend\?\.\(\)/);
  assert.match(appSource, /CompanionPerceptionOverviewPage\?\.resume\?\.\(\)/);
  assert.match(appSource, /else if\(!cachedPerceptionPanel\)guarded\('感知上下文卸载'/);
  assert.match(appSource, /icons\(host\)/);

  const semanticCss = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/semantic-page.css"), "utf8");
  const subpagesCss = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/perception-subpages.css"), "utf8");
  assert.match(semanticCss, /\.perception-board-summary-pills\{[^}]*padding-right:var\(--sp-3\)[^}]*scroll-padding-inline:var\(--sp-3\)/);
  assert.match(subpagesCss, /\.perception-board-summary-pills\{[^}]*padding-right:var\(--sp-3\)[^}]*scroll-padding-inline:var\(--sp-3\)/);
});

test("paintPanel() parks and reuses exact #perceptionOverviewWorkspace DOM node across tabs and invalidates on scope/route change", () => {
  const parkStart = appSource.indexOf("const mountedPerceptionHosts = new WeakSet();");
  const parkEnd = appSource.indexOf("function guarded(label,run){");
  assert.ok(parkStart > 0 && parkEnd > parkStart, "failed to slice paintPanel block from app.js");
  const paintSlice = appSource.slice(parkStart, parkEnd);

  // Build minimal DOM harness supporting real Node/DocumentFragment parking & same-node identity checks.
  class FakeNode {
    constructor(id = "", tag = "div") {
      this.id = id;
      this.tagName = tag.toUpperCase();
      this.children = [];
      this.parentNode = null;
      this.hidden = false;
      this.dataset = {};
      this._html = "";
    }
    get firstChild() { return this.children[0] || null; }
    get isConnected() {
      let cur = this;
      while (cur) {
        if (cur === docRoot) return true;
        cur = cur.parentNode;
      }
      return false;
    }
    appendChild(child) {
      if (child instanceof FakeFragment) {
        while (child.children.length) this.appendChild(child.children[0]);
        return child;
      }
      if (child.parentNode) {
        const idx = child.parentNode.children.indexOf(child);
        if (idx >= 0) child.parentNode.children.splice(idx, 1);
      }
      child.parentNode = this;
      this.children.push(child);
      return child;
    }
    get textContent() { return this._html; }
    set textContent(v) {
      for (const c of this.children) c.parentNode = null;
      this.children = [];
      this._html = String(v);
    }
    get innerHTML() { return this._html; }
    set innerHTML(v) {
      for (const c of this.children) c.parentNode = null;
      this.children = [];
      this._html = String(v);
      if (this._html.includes("perceptionOverviewWorkspace")) {
        const overview = new FakeNode("perceptionOverviewWorkspace");
        const cfg = new FakeNode("perceptionConfigWorkspace");
        cfg.hidden = true;
        this.appendChild(overview);
        this.appendChild(cfg);
      } else if (this._html.trim()) {
        this.appendChild(new FakeNode("otherSectionChild"));
      }
    }
    querySelector(sel) {
      const targetId = sel.startsWith("#") ? sel.slice(1) : "";
      const walk = node => {
        for (const c of node.children) {
          if (targetId && c.id === targetId) return c;
          const found = walk(c);
          if (found) return found;
        }
        return null;
      };
      return walk(this);
    }
  }
  class FakeFragment extends FakeNode {
    constructor() { super("", "#fragment"); }
  }

  const docRoot = new FakeNode("document");
  const shellPanel = new FakeNode("shellPanel");
  docRoot.appendChild(shellPanel);

  let currentScope = "scope-A";
  let currentRoute = "/api/v1";
  const events = [];
  let mountedNode = null;
  let mountedScope = "";
  let mountedRoute = "";
  let iconsCalls = 0;
  let innerHtmlRebuilds = 0;
  const origInnerHtmlDesc = Object.getOwnPropertyDescriptor(FakeNode.prototype, "innerHTML");
  Object.defineProperty(shellPanel, "innerHTML", {
    get() { return origInnerHtmlDesc.get.call(this); },
    set(v) { innerHtmlRebuilds += 1; origInnerHtmlDesc.set.call(this, v); },
  });

  const shellState = {section: "perception", furniture: null, view: null};
  const overviewMock = {
    mount(node) {
      events.push("mount");
      mountedNode = node;
      mountedScope = currentScope;
      mountedRoute = `${currentRoute}|${currentRoute}||`;
    },
    unmount() {
      events.push("unmount");
      mountedNode = null;
      mountedScope = "";
      mountedRoute = "";
    },
    suspend() { events.push("suspend"); },
    resume() {
      events.push("resume");
      return Boolean(mountedNode && mountedNode.isConnected);
    },
    hasRenderedOverview(expScope = "", expRoute = "") {
      if (!mountedNode) return false;
      if (expScope && mountedScope !== expScope) return false;
      if (expRoute && mountedRoute !== expRoute) return false;
      return true;
    },
  };

  const ctx = {
    WeakSet,
    document: {
      activeElement: null,
      createDocumentFragment: () => new FakeFragment(),
      getElementById: id => docRoot.querySelector(`#${id}`),
    },
    window: {
      addEventListener() {},
      CompanionShell: shellState,
      CompanionPerceptionOverviewPage: overviewMock,
      CompanionDecisionPage: {unmount() { events.push("decision.unmount"); }},
      CompanionPageMotion: null,
    },
    product: {
      scopeKey: () => currentScope,
      role: () => ({model_api: currentRoute, perception_native_api: currentRoute, screen_access_api: "", reality_access_api: ""}),
      unmountWorkspace() {},
    },
    $: sel => (sel === "#shellPanel" ? shellPanel : docRoot.querySelector(sel)),
    renderSectionPanel: sec => (sec === "perception" ? '<div id="perceptionOverviewWorkspace"></div><div id="perceptionConfigWorkspace" hidden></div>' : `<div id="sec-${sec}">${sec}</div>`),
    renderFurniturePanel: f => `<div id="furn-${f}">${f}</div>`,
    renderViewPanel: v => `<div id="view-${v}">${v}</div>`,
    renderHomePanel: () => '<div id="homePanel">home</div>',
    insertRoleContext() {},
    roleContextMarkup: () => "",
    unmountConfigEditors() {},
    destroyQzoneAlbumAutoLoader() {},
    unmountSetupGuide() {},
    currentNavigationHref: () => `#${shellState.section || "home"}`,
    pruneStrayConfigTierShells() {},
    guarded(_label, fn) { fn(); },
    icons() { iconsCalls += 1; },
    mountPanelWorkspaces() {
      const node = docRoot.querySelector("#perceptionOverviewWorkspace");
      if (node) overviewMock.mount(node);
      else if (!ctx.__getCached()) overviewMock.unmount();
    },
  };
  ctx.globalThis = ctx;
  vm.runInNewContext(
    `${paintSlice}\nglobalThis.paintPanel = paintPanel;\nglobalThis.discardPerceptionPanelCache = discardPerceptionPanelCache;\nglobalThis.__getCached = () => cachedPerceptionPanel;`,
    ctx
  );

  // 1. Initial mount on Perception
  ctx.paintPanel();
  const originalNode = shellPanel.querySelector("#perceptionOverviewWorkspace");
  assert.ok(originalNode, "initial Perception mount creates #perceptionOverviewWorkspace");
  assert.equal(events.filter(e => e === "mount").length, 1);

  // 2. Direct paintPanel() switch Perception -> Decision (without calling render()!)
  shellState.section = "decision";
  ctx.paintPanel();
  assert.equal(shellPanel.querySelector("#perceptionOverviewWorkspace"), null, "Decision tab replaces shellPanel");
  assert.ok(ctx.__getCached(), "paintPanel() must park Perception fragment before replacing host");
  assert.equal(events.includes("unmount"), false, "mountPanelWorkspaces must NOT unmount parked Perception panel");
  assert.equal(events.filter(e => e === "suspend").length, 1);

  // 3. Warm tab switch Decision -> Perception: exact same DOM node reused, 0 innerHTML rebuilds, 0 icons(host)!
  const rebuildsBefore = innerHtmlRebuilds;
  const iconsBefore = iconsCalls;
  shellState.section = "perception";
  const t0 = performance.now();
  ctx.paintPanel();
  const switchMs = performance.now() - t0;
  const restoredNode = shellPanel.querySelector("#perceptionOverviewWorkspace");
  assert.strictEqual(restoredNode, originalNode, "sameDomNodeReused must be true on Decision -> Perception");
  assert.equal(innerHtmlRebuilds, rebuildsBefore, "warm restore must skip host.innerHTML rebuild");
  assert.equal(iconsCalls, iconsBefore, "warm restore must skip icons(host)");
  assert.ok(switchMs < 16, `warm paintPanel() restore must be <16ms, got ${switchMs.toFixed(2)}ms`);
  assert.equal(events.filter(e => e === "decision.unmount").length, 1, "direct paintPanel restore unmounts non-perception workspace");

  // 4. Second switch Perception -> Home -> Perception also reuses the exact same DOM node!
  shellState.section = null;
  ctx.paintPanel();
  assert.ok(ctx.__getCached(), "Home switch parks Perception cleanly");
  shellState.section = "perception";
  ctx.paintPanel();
  assert.strictEqual(shellPanel.querySelector("#perceptionOverviewWorkspace"), originalNode, "sameDomNodeReused must remain true on Home -> Perception");

  // 5. Scope change invalidates parked cache and forces clean rebuild with new DOM node
  shellState.section = "decision";
  ctx.paintPanel();
  assert.ok(ctx.__getCached());
  currentScope = "scope-B";
  shellState.section = "perception";
  ctx.paintPanel();
  const rebuiltNode = shellPanel.querySelector("#perceptionOverviewWorkspace");
  assert.ok(rebuiltNode && rebuiltNode !== originalNode, "scope change must invalidate parked node and rebuild");
  assert.equal(events.includes("unmount"), true, "invalidated cache must unmount old overview cleanly");
});

test("exact shell.selectSection sequence (paintPanel('decision') -> render() -> paintPanel('perception') -> render()) preserves parked DOM node in <16ms", () => {
  const startIdx = appSource.indexOf("let cachedPerceptionPanel = null;");
  const endIdx = appSource.indexOf("function guarded(label,run){", startIdx);
  assert.ok(startIdx > 0 && endIdx > startIdx, "failed to locate cachedPerceptionPanel..paintPanel slice in app.js");
  const paintSlice = appSource.slice(startIdx, endIdx);

  const renderStart = appSource.indexOf("const shellPanelHost=$('#shellPanel');");
  const renderEnd = appSource.indexOf("window.CompanionNativePerceptionPage?.unmount", renderStart);
  assert.ok(renderStart > 0 && renderEnd > renderStart, "failed to locate render() perception cache block in app.js");
  const renderCacheSlice = appSource.slice(renderStart, renderEnd);

  class FakeNode {
    constructor(id = "", tag = "div") {
      this.id = id;
      this.tagName = tag.toUpperCase();
      this.children = [];
      this.parentNode = null;
      this.hidden = false;
      this._html = "";
    }
    get firstChild() { return this.children[0] || null; }
    get isConnected() {
      let cur = this;
      while (cur) {
        if (cur.id === "document") return true;
        cur = cur.parentNode;
      }
      return false;
    }
    appendChild(child) {
      if (child.tagName === "#FRAGMENT") {
        for (const grand of child.children.splice(0, child.children.length)) this.appendChild(grand);
        return child;
      }
      if (child.parentNode) {
        const idx = child.parentNode.children.indexOf(child);
        if (idx >= 0) child.parentNode.children.splice(idx, 1);
      }
      child.parentNode = this;
      this.children.push(child);
      return child;
    }
    set textContent(v) {
      for (const c of this.children) c.parentNode = null;
      this.children = [];
      this._html = String(v);
    }
    get innerHTML() { return this._html; }
    set innerHTML(v) {
      for (const c of this.children) c.parentNode = null;
      this.children = [];
      this._html = String(v);
      if (this._html.includes("perceptionOverviewWorkspace")) {
        const overview = new FakeNode("perceptionOverviewWorkspace");
        const cfg = new FakeNode("perceptionConfigWorkspace");
        cfg.hidden = true;
        this.appendChild(overview);
        this.appendChild(cfg);
      } else if (this._html.trim()) {
        this.appendChild(new FakeNode("otherSectionChild"));
      }
    }
    querySelector(sel) {
      const targetId = sel.startsWith("#") ? sel.slice(1) : "";
      const walk = node => {
        for (const c of node.children) {
          if (targetId && c.id === targetId) return c;
          const found = walk(c);
          if (found) return found;
        }
        return null;
      };
      return walk(this);
    }
  }
  class FakeFragment extends FakeNode {
    constructor() { super("", "#fragment"); }
  }

  const docRoot = new FakeNode("document");
  const shellPanel = new FakeNode("shellPanel");
  docRoot.appendChild(shellPanel);

  let currentScope = "scope-r4";
  let currentRoute = "/api/v1";
  let httpRequests = 0;
  let innerHtmlRebuilds = 0;
  let iconsCalls = 0;
  const events = [];
  let mountedNode = null;
  let mountedScope = "";
  let mountedRoute = "";

  const origInnerHtmlDesc = Object.getOwnPropertyDescriptor(FakeNode.prototype, "innerHTML");
  Object.defineProperty(shellPanel, "innerHTML", {
    get() { return origInnerHtmlDesc.get.call(this); },
    set(v) { innerHtmlRebuilds += 1; origInnerHtmlDesc.set.call(this, v); },
  });

  const shellState = {section: "perception", furniture: null, view: null};
  const overviewMock = {
    mount(node) {
      events.push("mount");
      httpRequests += 1;
      mountedNode = node;
      mountedScope = currentScope;
      mountedRoute = `${currentRoute}|${currentRoute}||`;
    },
    unmount() {
      events.push("unmount");
      mountedNode = null;
      mountedScope = "";
      mountedRoute = "";
    },
    suspend() { events.push("suspend"); },
    resume() {
      events.push("resume");
      return Boolean(mountedNode && mountedNode.isConnected);
    },
    hasRenderedOverview(expScope = "", expRoute = "") {
      if (!mountedNode) return false;
      if (expScope && mountedScope !== expScope) return false;
      if (expRoute && mountedRoute !== expRoute) return false;
      return true;
    },
  };

  const ctx = {
    WeakSet,
    route: "manage",
    manageTab: "perception",
    document: {
      activeElement: null,
      createDocumentFragment: () => new FakeFragment(),
      getElementById: id => docRoot.querySelector(`#${id}`),
    },
    window: {
      addEventListener() {},
      CompanionShell: shellState,
      CompanionPerceptionOverviewPage: overviewMock,
      CompanionDecisionPage: {unmount() { events.push("decision.unmount"); }},
      CompanionPageMotion: null,
    },
    product: {
      scopeKey: () => currentScope,
      role: () => ({model_api: currentRoute, perception_native_api: currentRoute, screen_access_api: "", reality_access_api: ""}),
      unmountWorkspace() {},
    },
    $: sel => (sel === "#shellPanel" ? shellPanel : docRoot.querySelector(sel)),
    renderSectionPanel: sec => (sec === "perception" ? '<div id="perceptionOverviewWorkspace"></div><div id="perceptionConfigWorkspace" hidden></div>' : `<div id="sec-${sec}">${sec}</div>`),
    renderFurniturePanel: f => `<div id="furn-${f}">${f}</div>`,
    renderViewPanel: v => `<div id="view-${v}">${v}</div>`,
    renderHomePanel: () => '<div id="homePanel">home</div>',
    insertRoleContext() {},
    roleContextMarkup: () => "",
    unmountConfigEditors() {},
    destroyQzoneAlbumAutoLoader() {},
    unmountSetupGuide() {},
    currentNavigationHref: () => `#${shellState.section || "home"}`,
    pruneStrayConfigTierShells() {},
    guarded(_label, fn) { fn(); },
    icons() { iconsCalls += 1; },
    mountPanelWorkspaces() {
      const node = docRoot.querySelector("#perceptionOverviewWorkspace");
      if (node) overviewMock.mount(node);
      else if (!ctx.__getCached()) overviewMock.unmount();
    },
  };
  ctx.globalThis = ctx;
  vm.runInNewContext(
    `${paintSlice}\nfunction runRenderCachePhase(){\n${renderCacheSlice}\n}\nglobalThis.paintPanel = paintPanel;\nglobalThis.runRenderCachePhase = runRenderCachePhase;\nglobalThis.__getCached = () => cachedPerceptionPanel;`,
    ctx
  );

  // 1. Initial mount on Perception
  ctx.paintPanel();
  const originalNode = shellPanel.querySelector("#perceptionOverviewWorkspace");
  assert.ok(originalNode, "initial Perception mount creates #perceptionOverviewWorkspace");
  assert.equal(httpRequests, 1);

  // 2. Exact shell.selectSection('decision') sequence: paintPanel('decision') -> render()
  shellState.section = "decision";
  ctx.route = "manage";
  ctx.manageTab = "decision";
  ctx.paintPanel();
  assert.ok(ctx.__getCached(), "paintPanel('decision') must park Perception panel");
  ctx.runRenderCachePhase();
  assert.ok(ctx.__getCached(), "render() immediately after paintPanel('decision') MUST preserve valid cachedPerceptionPanel");
  assert.equal(events.includes("unmount"), false, "render() must NOT unmount parked Perception panel");

  // 3. Secondary non-perception hop (决策 -> 回到小屋): paintPanel(home) -> render() still preserves cache
  shellState.section = null;
  ctx.route = "life";
  ctx.manageTab = "decision";
  ctx.paintPanel();
  ctx.runRenderCachePhase();
  assert.ok(ctx.__getCached(), "navigating Decision -> Home must keep parked Perception panel intact");
  assert.equal(events.includes("unmount"), false);

  // 4. Warm return back to Perception: paintPanel('perception') -> render() -> paintPanel('perception')
  const rebuildsBefore = innerHtmlRebuilds;
  const iconsBefore = iconsCalls;
  const httpBefore = httpRequests;
  shellState.section = "perception";
  ctx.route = "manage";
  ctx.manageTab = "perception";
  const t0 = performance.now();
  ctx.paintPanel();
  ctx.runRenderCachePhase();
  ctx.paintPanel();
  const switchMs = performance.now() - t0;

  assert.strictEqual(
    shellPanel.querySelector("#perceptionOverviewWorkspace"),
    originalNode,
    "sameDomNodeReused must be true across paintPanel('decision') -> render() -> paintPanel('perception') -> render()"
  );
  assert.equal(innerHtmlRebuilds, rebuildsBefore, "0 innerHTML wipes on warm return");
  assert.equal(iconsCalls, iconsBefore, "0 icons(host) rescans on warm return");
  assert.equal(httpRequests, httpBefore, "0 HTTP requests on warm return");
  assert.ok(switchMs < 16, `warm switch must complete in <16ms, got ${switchMs.toFixed(2)}ms`);

  // 5. Scope change invalidates parked cache during render()
  shellState.section = "decision";
  ctx.route = "manage";
  ctx.manageTab = "decision";
  ctx.paintPanel();
  assert.ok(ctx.__getCached());
  currentScope = "scope-r4-other";
  ctx.runRenderCachePhase();
  assert.equal(ctx.__getCached(), null, "render() must discard stale parked panel when scope changes");
  assert.equal(events.includes("unmount"), true, "stale parked panel must unmount cleanly");
});

test("companion:scope-changed with identical scopeKey preserves cachedPerceptionPanel (sameDomNodeReused) and evicts on scope change or disconnect", () => {
  const scopeListenerLine = appSource.match(/window\.addEventListener\('companion:scope-changed',[^\n]+/)?.[0];
  assert.ok(scopeListenerLine, "companion:scope-changed listener must exist in app.js");
  assert.match(scopeListenerLine, /discardStalePerceptionPanelCache\(/, "companion:scope-changed must guard cache eviction with discardStalePerceptionPanelCache");

  const onProductBlock = appSource.match(/function onProductChanged\(reason\)\{[\s\S]*?\n\}/)?.[0];
  assert.ok(onProductBlock, "onProductChanged must exist in app.js");
  assert.equal(
    /discardPerceptionPanelCache\(/.test(onProductBlock),
    false,
    "onProductChanged must not unconditionally call discardPerceptionPanelCache"
  );
  assert.match(onProductBlock, /discardStalePerceptionPanelCache\(/);

  const startIdx = appSource.indexOf("window.addEventListener('companion:scope-changed',");
  const endIdx = appSource.indexOf("function guarded(label,run){", startIdx);
  assert.ok(startIdx > 0 && endIdx > startIdx, "failed to locate scope-changed + paintPanel slice in app.js");
  const slice = appSource.slice(startIdx, endIdx);

  class FakeNode {
    constructor(id = "", tag = "div") {
      this.id = id;
      this.tagName = tag.toUpperCase();
      this.children = [];
      this.parentNode = null;
      this.hidden = false;
      this._html = "";
    }
    get firstChild() { return this.children[0] || null; }
    get isConnected() {
      let cur = this;
      while (cur) {
        if (cur.id === "document") return true;
        cur = cur.parentNode;
      }
      return false;
    }
    appendChild(child) {
      if (child.tagName === "#FRAGMENT") {
        for (const grand of child.children.splice(0, child.children.length)) this.appendChild(grand);
        return child;
      }
      if (child.parentNode) {
        const idx = child.parentNode.children.indexOf(child);
        if (idx >= 0) child.parentNode.children.splice(idx, 1);
      }
      child.parentNode = this;
      this.children.push(child);
      return child;
    }
    set textContent(v) {
      for (const c of this.children) c.parentNode = null;
      this.children = [];
      this._html = String(v);
    }
    get innerHTML() { return this._html; }
    set innerHTML(v) {
      for (const c of this.children) c.parentNode = null;
      this.children = [];
      this._html = String(v);
      if (this._html.includes("perceptionOverviewWorkspace")) {
        const overview = new FakeNode("perceptionOverviewWorkspace");
        const cfg = new FakeNode("perceptionConfigWorkspace");
        cfg.hidden = true;
        this.appendChild(overview);
        this.appendChild(cfg);
      } else if (this._html.trim()) {
        this.appendChild(new FakeNode("otherSectionChild"));
      }
    }
    querySelector(sel) {
      const targetId = sel.startsWith("#") ? sel.slice(1) : "";
      const walk = node => {
        for (const c of node.children) {
          if (targetId && c.id === targetId) return c;
          const found = walk(c);
          if (found) return found;
        }
        return null;
      };
      return walk(this);
    }
  }
  class FakeFragment extends FakeNode {
    constructor() { super("", "#fragment"); }
  }

  const docRoot = new FakeNode("document");
  const shellPanel = new FakeNode("shellPanel");
  docRoot.appendChild(shellPanel);

  let currentScope = "scope-same";
  let currentRoute = "/api/v1";
  let mountedNode = null;
  let mountedScope = "";
  let mountedRoute = "";
  let innerHtmlRebuilds = 0;
  const events = [];
  const listeners = new Map();

  const origInnerHtmlDesc = Object.getOwnPropertyDescriptor(FakeNode.prototype, "innerHTML");
  Object.defineProperty(shellPanel, "innerHTML", {
    get() { return origInnerHtmlDesc.get.call(this); },
    set(v) { innerHtmlRebuilds += 1; origInnerHtmlDesc.set.call(this, v); },
  });

  const shellState = {section: "perception", furniture: null, view: null};
  const overviewMock = {
    mount(node) {
      events.push("mount");
      mountedNode = node;
      mountedScope = currentScope;
      mountedRoute = `${currentRoute}|${currentRoute}||`;
    },
    unmount() {
      events.push("unmount");
      mountedNode = null;
      mountedScope = "";
      mountedRoute = "";
    },
    suspend() { events.push("suspend"); },
    resume() {
      events.push("resume");
      return Boolean(mountedNode && mountedNode.isConnected);
    },
    hasRenderedOverview(expScope = "", expRoute = "") {
      if (!mountedNode) return false;
      if (expScope && mountedScope !== expScope) return false;
      if (expRoute && mountedRoute !== expRoute) return false;
      return true;
    },
  };

  const ctx = {
    WeakSet,
    document: {
      activeElement: null,
      createDocumentFragment: () => new FakeFragment(),
      getElementById: id => docRoot.querySelector(`#${id}`),
    },
    window: {
      addEventListener(type, fn) {
        if (!listeners.has(type)) listeners.set(type, []);
        listeners.get(type).push(fn);
      },
      dispatchEvent(evt) {
        for (const fn of listeners.get(evt.type) || []) fn(evt);
      },
      CompanionShell: shellState,
      CompanionPerceptionOverviewPage: overviewMock,
      CompanionDecisionPage: {unmount() {}},
      CompanionPageMotion: null,
    },
    product: {
      scopeKey: () => currentScope,
      role: () => ({model_api: currentRoute, perception_native_api: currentRoute, screen_access_api: "", reality_access_api: ""}),
      unmountWorkspace() {},
    },
    $: sel => (sel === "#shellPanel" ? shellPanel : docRoot.querySelector(sel)),
    renderSectionPanel: sec => (sec === "perception" ? '<div id="perceptionOverviewWorkspace"></div><div id="perceptionConfigWorkspace" hidden></div>' : `<div id="sec-${sec}">${sec}</div>`),
    renderFurniturePanel: f => `<div id="furn-${f}">${f}</div>`,
    renderViewPanel: v => `<div id="view-${v}">${v}</div>`,
    renderHomePanel: () => '<div id="homePanel">home</div>',
    insertRoleContext() {},
    roleContextMarkup: () => "",
    updateRoleContext() {},
    refreshStageForScope() {},
    renderShellNavigation() {},
    loadRoomLayout: () => Promise.resolve(),
    unmountConfigEditors() {},
    destroyQzoneAlbumAutoLoader() {},
    unmountSetupGuide() {},
    currentNavigationHref: () => `#${shellState.section || "home"}`,
    pruneStrayConfigTierShells() {},
    guarded(_label, fn) { fn(); },
    icons() {},
    mountPanelWorkspaces() {
      const node = docRoot.querySelector("#perceptionOverviewWorkspace");
      if (node) overviewMock.mount(node);
      else if (!ctx.__getCached()) overviewMock.unmount();
    },
  };
  ctx.globalThis = ctx;
  vm.runInNewContext(
    `${slice}\nglobalThis.paintPanel = paintPanel;\nglobalThis.discardStalePerceptionPanelCache = discardStalePerceptionPanelCache;\nglobalThis.__getCached = () => cachedPerceptionPanel;`,
    ctx
  );

  // 1. Mount Perception and leave for Decision -> parks panel
  ctx.paintPanel();
  const originalNode = shellPanel.querySelector("#perceptionOverviewWorkspace");
  assert.ok(originalNode);
  shellState.section = "decision";
  ctx.paintPanel();
  assert.ok(ctx.__getCached(), "leaving Perception must park cachedPerceptionPanel");

  // 2. Redundant companion:scope-changed (product-page renderScope -> notifyScope) with SAME scopeKey must NOT evict!
  ctx.window.dispatchEvent({type: "companion:scope-changed"});
  ctx.discardStalePerceptionPanelCache({unmount: false});
  assert.ok(ctx.__getCached(), "same-scope companion:scope-changed must preserve cachedPerceptionPanel");
  assert.equal(events.includes("unmount"), false, "same-scope companion:scope-changed must NOT unmount overview");

  // 3. Returning to Perception reuses exact same DOM node with 0 innerHTML wipes!
  const rebuildsBefore = innerHtmlRebuilds;
  shellState.section = "perception";
  ctx.paintPanel();
  assert.strictEqual(
    shellPanel.querySelector("#perceptionOverviewWorkspace"),
    originalNode,
    "sameDomNodeReused must be true after same-scope companion:scope-changed"
  );
  assert.equal(innerHtmlRebuilds, rebuildsBefore, "0 innerHTML wipes on warm return after same-scope event");

  // 4. Park again and dispatch companion:scope-changed with a DIFFERENT scopeKey -> MUST evict cleanly!
  shellState.section = "decision";
  ctx.paintPanel();
  assert.ok(ctx.__getCached());
  currentScope = "scope-different";
  ctx.window.dispatchEvent({type: "companion:scope-changed"});
  assert.equal(ctx.__getCached(), null, "different-scope companion:scope-changed must evict cachedPerceptionPanel");
  assert.equal(events.includes("unmount"), true, "different-scope eviction must unmount overview cleanly");

  // 5. Return to Perception builds a fresh DOM node for the new scope; disconnect (empty scopeKey) also evicts cleanly.
  shellState.section = "perception";
  ctx.paintPanel();
  const rebuiltNode = shellPanel.querySelector("#perceptionOverviewWorkspace");
  assert.ok(rebuiltNode && rebuiltNode !== originalNode, "new scope must rebuild fresh DOM node");
  shellState.section = null;
  ctx.paintPanel();
  assert.ok(ctx.__getCached());
  currentScope = "";
  ctx.window.dispatchEvent({type: "companion:scope-changed"});
  assert.equal(ctx.__getCached(), null, "empty/disconnected scopeKey must evict cachedPerceptionPanel");
});

test("compact dashboard-summary lazily hydrates full_text and traces from /materials when expanding preview drawer", async () => {
  const requested = [];
  let previewPanelHandlers = {};
  const previewPanel = {
    innerHTML: "",
    hidden: false,
    addEventListener(type, fn) { previewPanelHandlers[type] = fn; },
    querySelector() { return null; },
  };
  const root = {
    isConnected: true,
    dataset: {},
    innerHTML: "",
    addEventListener() {},
    removeEventListener() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
    parentElement: {querySelector() { return null; }},
  };

  const compactSummary = {
    schema_version: 1,
    observed_at: "2026-10-01T10:00:00Z",
    scope: "window",
    layer: "window",
    native_perception: {
      environment: {settings: {planning_timezone: "Europe/Berlin", planning_annual_calendars: "[]", planning_weather_enabled: true, planning_weather_location: "{}", planning_weather_max_age_minutes: 30}, sources: {weather_ready: true, alerts_ready: false}},
      model: {settings: {calendar_enabled: true, calendar_timezone: "Europe/Berlin"}, edit_token: "a".repeat(64)},
      contact: {settings: {balance_awareness_enabled: false}, effective: {automatic_allowed: true}, dates: "[]", lookaheadDays: 7},
      news: {settings: {}, edit_token: "b".repeat(64), source: {ready: true, assembled: true, kind: "rss", label: "日报源"}, diagnostic: {network_status: "succeeded", item_count: 1, items: [{title: "新闻甲", summary: "短摘要", url: "https://example.test/1", published_at: "2026-10-01T09:00:00Z", has_full_text: true}]}},
    },
    runtime: {observed_at: "2026-10-01T10:00:00Z", weather: {state: "available", location: "柏林", condition: "晴", temperature_c: 20, observed_at: "2026-10-01T09:59:00Z", alerts: []}, screen: {state: "empty"}, reality: {state: "ready", snapshot: {}}, calendar: {status: "available", timezone: "Europe/Berlin", local_date: "2026-10-01", weekday: "星期四"}, camera: {state: "ready", enabled: true}, other_injections: []},
    model: {tasks: [{kind: "conversation.reply", fields: {provider: {value: "p1"}}}], providers: [{id: "p1", model: "m1"}], voice_projection: {languages: [], providers: [], voice_enabled: false}, image_projection: {actions: []}},
    semantic: {settings: {analysis_provider: ""}},
    extensions: {extensions: {reality: {settings: {enabled: true, mihome: {enabled: false}}, management: {mihome: {available: true, tool_settings: {enable_readonly_tool: false}, devices: []}}}}},
    huawei_health: {bound: false, latest: null},
    materials: {
      state: "ready",
      compact: true,
      count: 2,
      shared_count: 1,
      trace_count: 45,
      items: [
        {id: "news-1", title: "新闻甲", detail: "短摘要", source: "共享资讯池", captured_at: "2026-10-01T09:00:00Z", url: "https://example.test/1", has_full_text: true},
        {id: "tr-1", category: "主动消息", source: "主动消息记录", scope: "window", trace_window_id: "w1", title: "念头1", detail: "截断详情", captured_at: "2026-10-01T08:00:00Z", has_more_detail: true},
      ],
    },
    balance_config: {service_balance: {source: "none", source_state: "not_configured"}, edit_tokens: {balance: "c".repeat(64)}},
    balance_status: {configured: false, available: false, state: "not_configured"},
    recalls: {enabled: false, entries: []},
    errors: {},
  };

  const fullMaterials = {
    state: "ready",
    count: 2,
    shared_count: 1,
    trace_count: 45,
    items: [
      {id: "news-1", title: "新闻甲", detail: "短摘要", full_text: "这是按需拉取的完整新闻正文内容，包含多段深度细节。", source: "共享资讯池", captured_at: "2026-10-01T09:00:00Z", url: "https://example.test/1"},
      {id: "tr-1", category: "主动消息", source: "主动消息记录", scope: "window", trace_window_id: "w1", title: "念头1", detail: "完整主动消息详情内容", captured_at: "2026-10-01T08:00:00Z"},
    ],
  };

  const product = {
    hosted: () => true,
    scopeKey: () => "scope-compact",
    role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model", perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "reply"}),
    windowRole: () => product.role(),
    selection: () => ({target_id: "t-1", bot_id: "b-1", role_id: "role-1"}),
    target: () => ({target_id: "t-1", bot_id: "b-1", scope_kind: "private"}),
    relative: v => v.replace(/^\/astrbot_plugin_private_companion\//, ""),
    unwrap: v => v,
    request: async (_m, route) => {
      requested.push(route);
      if (route.endsWith("/dashboard-summary")) return compactSummary;
      if (route.endsWith("/materials")) return fullMaterials;
      return {};
    },
    bridgeNow: () => ({apiGet: async () => ({})}),
  };

  const windowObj = {
    CompanionProduct: product,
    CompanionNativePerceptionPage: {subscribe() { return () => {}; }, refresh() {}},
    lucide: {createIcons() {}},
  };
  vm.runInNewContext(overviewSource, {
    window: windowObj,
    document: {getElementById: id => (id === "perceptionSingleItemPreview" ? previewPanel : null)},
    Date, Intl, JSON, Number, String, Array, Object, RegExp, Map, Set, AbortController,
    setInterval: () => 1, clearInterval: () => {}, setTimeout, clearTimeout,
  });

  const page = windowObj.CompanionPerceptionOverviewPage;
  page.mount(root);
  await new Promise(resolve => setImmediate(resolve));

  // Initial load fetches ONLY dashboard-summary (not /materials)
  assert.deepEqual(requested, ["perception-native/dashboard-summary"]);
  const previewMarkup = page.preview("ext-external");
  assert.match(previewMarkup, /展开全文/, "has_full_text must render expand button even before full_text is loaded");
  assert.match(previewMarkup, /45 条/, "compact trace_count must preserve exact hidden trace count");

  // Clicking expand on news item triggers on-demand /materials fetch and renders full_text!
  previewPanelHandlers.click({
    target: {closest: sel => (sel === "[data-preview-item-toggle]" ? {dataset: {previewItemToggle: "ext:news-1"}} : null)},
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(requested, ["perception-native/dashboard-summary", "perception-native/materials"]);
  assert.match(previewPanel.innerHTML, /这是按需拉取的完整新闻正文内容/);

  page.unmount();
});
