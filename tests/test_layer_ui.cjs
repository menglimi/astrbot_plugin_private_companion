"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE_DIR = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));
const drains = async (times = 8) => { for (let i = 0; i < times; i += 1) await flush(); };
const plain = value => JSON.parse(JSON.stringify(value));
const TOKEN = "a".repeat(64);
const PREFIX = "/astrbot_plugin_private_companion/";

function loadProduct() {
  const window = {
    addEventListener() {}, removeEventListener() {},
    matchMedia: () => ({matches: false, addEventListener() {}}),
    location: {hash: "", href: "http://localhost/#life"},
    history: {replaceState() {}}, innerWidth: 1440, innerHeight: 900,
    requestAnimationFrame: cb => { cb(0); return 0; }, cancelAnimationFrame() {},
  };
  const document = {
    readyState: "interactive", documentElement: {dataset: {}},
    head: {appendChild() {}}, body: {classList: {add() {}, remove() {}}},
    querySelector: () => null, querySelectorAll: () => [],
    createElement: () => ({addEventListener() {}, setAttribute() {}}),
    addEventListener() {},
  };
  vm.runInNewContext(readPage("product-page.js"), {
    window, document, navigator: {language: "zh-CN"}, setTimeout, clearTimeout,
    Promise, Object, JSON, Array, String, Number, Boolean, Math, Date, Error, console,
    matchMedia: () => ({matches: false}),
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  });
  return window.CompanionProduct;
}

test("targetLabel labels wildcard routes explicitly and never as 当前对象", () => {
  const product = loadProduct();
  assert.equal(product.targetLabel({scope_kind: "private", participant_id: "*"}), "全部私聊（通配路由）");
  assert.equal(product.targetLabel({scope_kind: "group", group_id: "*"}), "全部群聊（通配路由）");
  assert.equal(product.targetLabel({scope_kind: "private", participant_id: "10001"}), "私聊 10001");
  assert.equal(product.targetLabel({scope_kind: "group", group_id: "20002", display_name: "读书群"}), "群聊 读书群（20002）");
});

test("app.js config pages enable concreteOnly and clearly separate role defaults from session overrides", () => {
  const appSource = readPage("app.js");
  // Config pages block wildcard routes in [data-role-window].
  assert.match(appSource, /if\(\['decision','models','identity-feelings','perception','contact','understanding'\]\.includes\(section\)[\s\S]*?return \{kind:'window',concreteOnly:true\}/);
  // Default option is explicitly 「角色通用默认」 with optgroup for concrete overrides.
  assert.match(appSource, /角色通用默认/);
  assert.match(appSource, /针对具体会话的专属覆盖/);
  assert.match(appSource, /针对当前会话的专属覆盖 · 优先于角色通用默认/);
  assert.match(appSource, /角色通用默认 · 对所有未单独覆盖的会话生效/);
});

function replyHarness({selection, target, windowRole, role}) {
  const requests = [];
  const listeners = {};
  const inner = {};
  const slots = {};
  const store = new Map();
  const make = name => {
    const node = {
      dataset: {}, isConnected: true, textContent: "",
      classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
      querySelectorAll: () => [], querySelector: () => null, scrollIntoView() {},
      addEventListener: (type, handler) => { listeners[name + ":" + type] = handler; },
      removeEventListener: () => {},
    };
    Object.defineProperty(node, "innerHTML", {
      get: () => inner[name] || "",
      set: value => {
        inner[name] = value;
        for (const part of ["scope", "settings", "preview", "diagnostics"]) {
          if (!slots[part]) slots[part] = make(part);
        }
      },
    });
    return node;
  };
  const root = make("root");
  root.querySelector = selector => {
    const match = /^\[data-reply-part="(.+)"\]$/.exec(selector);
    return match ? slots[match[1]] || null : null;
  };
  const window = {
    addEventListener() {}, removeEventListener() {},
    CompanionProduct: {
      hosted: () => true,
      selection: () => selection,
      target: () => target,
      windowRole: () => windowRole || role,
      role: () => role,
      identity: () => ({installation_id: "inst", operator_id: "admin"}),
      scopeKey: () => JSON.stringify(["inst", "admin", selection.bot_id, selection.target_id, selection.role_id]),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(window.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      apiGet: (route, query) => new Promise((resolve, reject) =>
        requests.push({method: "GET", route, query, resolve, reject})),
      apiPost: (route, body) => new Promise((resolve, reject) =>
        requests.push({method: "POST", route, body, resolve, reject})),
    },
  };
  const sandbox = {
    window,
    sessionStorage: {
      getItem: k => store.get(k) || null,
      setItem: (k, v) => store.set(k, v),
      removeItem: k => store.delete(k),
    },
    crypto: {randomUUID: () => "op-layer-ui"},
    setTimeout, clearTimeout, URLSearchParams, Math, Number, Object, JSON, Array, String,
  };
  vm.runInNewContext(readPage("workbench-page.js"), sandbox);
  vm.runInNewContext(readPage("reply-page.js"), sandbox);
  return {page: window.CompanionReplyPage, root, slots, requests, listeners};
}

function minimalReplyStatus({scope, provenance, shadowed = [], shadowedWindows = [], windowOverrides = []}) {
  const settings = {part_gap_ms: 1500, enabled: true};
  const fields = {
    enabled: {kind: "boolean", default: true, apply_mode: "immediate", editable_layers: ["role", "window"], write_layer: scope},
    part_gap_ms: {kind: "integer", default: 1500, minimum: 0, maximum: 60000, apply_mode: "immediate", editable_layers: ["role", "window"], write_layer: scope},
  };
  return {
    settings, edit_token: TOKEN, revision: 1, configuration_token: "cfg",
    apply_mode: "next_sealed_reply", group_id: "conversation.presentation",
    scope, configuration_layer: scope,
    layers: scope === "role" ? ["installation", "role"] : ["installation", "role", "window"],
    provenance,
    shadowed_window_fields: shadowed,
    shadowed_windows: shadowedWindows,
    window_override_fields: windowOverrides,
    fields, recent: [], tts: {state: "ready", providers: []},
  };
}

test("reply-page requests ?layer=role for role defaults and shows shadowed banner + badge", async () => {
  const h = replyHarness({
    selection: {target_id: null, bot_id: "bot-1", role_id: "role-a"},
    target: null,
    role: {role_id: "role-a", reply_api: PREFIX + "targets/priv-1/roles/role-a/reply"},
  });
  h.page.mount(h.root, {view: "expression", expressionModule: "expression-text"});
  await drains();
  assert.equal(h.requests.length, 1);
  assert.equal(h.requests[0].route, "targets/priv-1/roles/role-a/reply");
  assert.deepEqual(plain(h.requests[0].query), {layer: "role"});
  h.requests[0].resolve(minimalReplyStatus({
    scope: "role",
    provenance: {
      enabled: {layer: "role", explicit: true, revision: 1},
      part_gap_ms: {layer: "role", explicit: true, revision: 1},
    },
    shadowed: ["part_gap_ms"],
    shadowedWindows: [{scope_kind: "private", native_scope_id: "10001", is_current_window: true, fields: ["part_gap_ms"]}],
  }));
  await drains();
  const html = h.slots.settings.innerHTML;
  assert.match(html, /data-wb-layer-banner="shadowed"/);
  assert.match(html, /data-wb-provenance="shadowed"[^>]*>已被会话覆盖/);
  assert.match(html, /data-wb-action="reset-window-all"[^>]*>清除当前会话覆盖/);
  h.page.unmount();
});

test("reply-page requests ?layer=window for concrete session, renders override badge and 1-click reset", async () => {
  const h = replyHarness({
    selection: {target_id: "priv-1", bot_id: "bot-1", role_id: "role-a"},
    target: {target_id: "priv-1", bot_id: "bot-1", scope_kind: "private", participant_id: "10001"},
    windowRole: {role_id: "role-a", reply_api: PREFIX + "targets/priv-1/roles/role-a/reply"},
    role: {role_id: "role-a", reply_api: PREFIX + "targets/priv-1/roles/role-a/reply"},
  });
  h.page.mount(h.root, {view: "expression", expressionModule: "expression-text"});
  await drains();
  assert.equal(h.requests.length, 1);
  assert.deepEqual(plain(h.requests[0].query), {layer: "window"});
  h.requests[0].resolve(minimalReplyStatus({
    scope: "window",
    provenance: {
      enabled: {layer: "role", explicit: false, revision: 1},
      part_gap_ms: {layer: "window", explicit: true, revision: 2},
    },
    windowOverrides: ["part_gap_ms"],
  }));
  await drains();
  const html = h.slots.settings.innerHTML;
  assert.match(html, /data-wb-layer-banner="window"/);
  assert.match(html, /data-wb-provenance="override"[^>]*>本会话覆盖/);
  assert.match(html, /data-wb-provenance="role"[^>]*>跟随角色/);
  assert.match(html, /data-wb-reset-window="part_gap_ms"[^>]*>[\s\S]*恢复跟随角色/);

  // Clicking 1-click reset sends POST .../reset-window with field + layer.
  const btn = {dataset: {wbResetWindow: "part_gap_ms"}};
  h.listeners["settings:click"]({
    target: {closest: selector => selector === "[data-wb-reset-window]" ? btn : null},
  });
  await drains();
  const resetReq = h.requests.find(req => req.route.endsWith("/reset-window"));
  assert.ok(resetReq, "1-click reset must POST to /reset-window");
  assert.deepEqual(plain(resetReq.body), {
    operation_key: "op-layer-ui",
    fields: ["part_gap_ms"],
    layer: "window",
  });
  resetReq.resolve({
    operation_id: "op-1", replayed: false, reset_fields: ["part_gap_ms"],
    status: minimalReplyStatus({
      scope: "window",
      provenance: {
        enabled: {layer: "role", explicit: false, revision: 1},
        part_gap_ms: {layer: "role", explicit: false, revision: 1},
      },
      windowOverrides: [],
    }),
  });
  await drains();
  assert.doesNotMatch(h.slots.settings.innerHTML, /data-wb-reset-window="part_gap_ms"/);
  assert.match(h.slots.settings.innerHTML, /已恢复跟随角色默认/);
  h.page.unmount();
});

test("perception-native-page passes ?layer=window, renders override badge and 1-click reset", async () => {
  const requests = [];
  const window = {
    CompanionProduct: {
      hosted: () => true,
      scopeKey: () => "role-1:priv-1",
      selection: () => ({target_id: "priv-1", bot_id: "bot-1", role_id: "role-1"}),
      target: () => ({target_id: "priv-1", bot_id: "bot-1", scope_kind: "private", participant_id: "10001"}),
      windowRole: () => ({role_id: "role-1", perception_native_api: PREFIX + "perception-native"}),
      role: () => ({role_id: "role-1", perception_native_api: PREFIX + "perception-native"}),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(window.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      apiGet: (route, query) => new Promise(resolve => requests.push({method: "GET", route, query, resolve})),
      apiPost: (route, body) => new Promise(resolve => requests.push({method: "POST", route, body, resolve})),
    },
  };
  vm.runInNewContext(readPage("perception-native-page.js"), {
    window, AbortController, crypto: {randomUUID: () => "perc-reset-op"}, TextEncoder, setTimeout, clearTimeout, Intl,
  });
  function makeRoot() {
    const handlers = {};
    return {
      isConnected: true, innerHTML: "",
      addEventListener(type, handler) { handlers[type] = handler; },
      clickResetField(name) {
        handlers.click({
          preventDefault() {},
          target: {closest: sel => sel === "[data-native-reset-field]" ? {dataset: {nativeResetField: name}} : null},
        });
      },
    };
  }
  const environment = makeRoot(), calendar = makeRoot(), model = makeRoot(), news = makeRoot();
  window.CompanionNativePerceptionPage.mount({environment, calendar, model, news});
  await flush();
  assert.equal(requests[0].route, "perception-native");
  assert.deepEqual(plain(requests[0].query), {layer: "window"});

  const payload = (overridden) => ({
    environment: {
      sources: {weather_ready: false, weather_provider: "", alerts_ready: false},
      settings: {
        planning_timezone: "Asia/Shanghai", planning_annual_calendars: "",
        planning_weather_enabled: false, planning_weather_location: "", planning_weather_max_age_minutes: 120,
      },
    },
    model: {
      edit_token: "t".repeat(64),
      scope: "window",
      configuration_layer: "window",
      provenance: {
        lunar_enabled: overridden ? {layer: "window", explicit: true, revision: 2} : {layer: "role", explicit: false, revision: 1},
      },
      window_override_fields: overridden ? ["lunar_enabled"] : [],
      shadowed_window_fields: [],
      settings: {
        calendar_enabled: true, calendar_timezone: "Asia/Shanghai",
        health_enabled: false, health_proactive_enabled: false,
        holiday_enabled: true, holiday_country: "CN",
        lunar_enabled: !overridden, automatic_solar_terms_enabled: false, almanac_enabled: false,
        platform_enabled: true, model_route_enabled: true, configured_modalities_enabled: true, guidance: "",
      },
    },
    contact: {settings: {date_checkin_enabled: false, important_dates: "[]", important_date_lookahead_days: 0, quiet_timezone: "Asia/Shanghai", balance_awareness_enabled: false}, effective: {automatic_allowed: false}},
    news: {edit_token: "t".repeat(64), source: {ready: false, assembled: false, kind: "disabled", label: ""}, diagnostic: {}, contact_enabled: false, automatic_enabled: false, settings: {news_share_enabled: false, "news.enabled": false, news_check_interval_minutes: 60, news_source_kind: "disabled", news_source_uid: "", news_source_url: ""}},
  });

  requests[0].resolve({status: "ok", data: payload(true)});
  await flush();
  assert.match(calendar.innerHTML, /data-native-layer-banner="window"/);
  assert.match(calendar.innerHTML, /data-native-provenance="override"[^>]*>本会话覆盖/);
  assert.match(calendar.innerHTML, /data-native-reset-field="lunar_enabled"[^>]*>恢复跟随角色/);

  calendar.clickResetField("lunar_enabled");
  await flush();
  assert.equal(requests[1].route, "perception-native/reset-window");
  assert.deepEqual(plain(requests[1].body), {
    operation_key: "perc-reset-op",
    fields: ["lunar_enabled"],
    layer: "window",
  });
  requests[1].resolve({status: "ok", data: {result: {reset_fields: ["lunar_enabled"]}, status: payload(false)}});
  await flush();
  assert.doesNotMatch(calendar.innerHTML, /data-native-reset-field="lunar_enabled"/);
  assert.match(calendar.innerHTML, /data-native-provenance="role"[^>]*>跟随角色/);
  window.CompanionNativePerceptionPage.unmount();
});
