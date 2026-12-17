"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages/陪伴小屋");
const workbenchSource = fs.readFileSync(path.join(PAGE_DIR, "workbench-page.js"), "utf8");
const pricingSource = fs.readFileSync(path.join(PAGE_DIR, "pricing-workbench.js"), "utf8");
const currencySource = fs.readFileSync(path.join(PAGE_DIR, "quota-currency.js"), "utf8");
const quotaSource = fs.readFileSync(path.join(PAGE_DIR, "quota-workbench.js"), "utf8");
const modelsSource = fs.readFileSync(path.join(PAGE_DIR, "models-page.js"), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));

function makeStorage() {
  const map = new Map();
  return {
    map,
    getItem: k => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: k => map.delete(k),
  };
}

function assertNoNestedLabels(html, contextLabel) {
  let depth = 0;
  const tagRe = /<(\/?)label\b[^>]*>/gi;
  let match;
  while ((match = tagRe.exec(html)) !== null) {
    if (match[1] === "/") {
      depth = Math.max(0, depth - 1);
    } else {
      depth += 1;
      assert.ok(depth <= 1, `${contextLabel}: detected nested <label> at offset ${match.index}`);
    }
  }
}

function sampleAdapters() {
  return [
    {
      id: "newapi",
      name: "NewAPI / OneAPI 标准站",
      short_name: "NewAPI",
      category: "relay",
      summary: "通过个人访问令牌查询余额、已用与最近一次消耗。",
      auth_guide: "请填写个人访问令牌（非 sk- 模型 Key）。",
      capabilities: { supports_provider_reuse: false, supports_one_time_login: true },
      fields: [
        { name: "auth_token", label: "个人访问令牌", kind: "secret", required: true, placeholder: "nap_..." },
        { name: "quota_per_unit", label: "额度换算除数", kind: "number", required: false, default: 500000, group: "advanced" },
      ],
    },
    {
      id: "newapi_user_id",
      name: "NewAPI 衍生站 / 需用户 ID 站",
      short_name: "衍生站 / UID",
      category: "relay",
      summary: "兼容需要 New-Api-User / Rix-Api-User / Veloera-User 请求头的衍生站。",
      auth_guide: "请填写系统访问令牌与站点数字用户 ID。",
      capabilities: { supports_provider_reuse: false, supports_one_time_login: true },
      fields: [
        { name: "auth_token", label: "系统访问令牌", kind: "secret", required: true, placeholder: "输入访问令牌" },
        { name: "user_id", label: "站点用户 ID", kind: "text", required: true, placeholder: "数字用户 ID" },
        {
          name: "user_id_header",
          label: "用户 ID 请求头",
          kind: "select",
          required: false,
          options: [
            { value: "New-Api-User", label: "New-Api-User" },
            { value: "Rix-Api-User", label: "Rix-Api-User" },
            { value: "Veloera-User", label: "Veloera-User" },
          ],
        },
      ],
    },
    {
      id: "deepseek",
      name: "DeepSeek 官方",
      short_name: "DeepSeek",
      category: "official",
      summary: "官方余额接口，可直接复用 AstrBot API Key。",
      auth_guide: "复用 AstrBot 供应商时无需重复填写 API Key。",
      capabilities: { supports_provider_reuse: true, supports_one_time_login: false },
      fields: [
        { name: "auth_token", label: "DeepSeek API Key", kind: "secret", required: false, placeholder: "sk-..." },
      ],
    },
    {
      id: "unsupported_official",
      name: "无公开余额接口平台",
      short_name: "官方暂不支持",
      category: "unsupported",
      summary: "该平台暂未提供余额查询接口。",
      capabilities: { supports_provider_reuse: false, supports_one_time_login: false },
      fields: [],
    },
  ];
}

function sampleQuotaPayload(overrides = {}) {
  return {
    edit_token: "tok-v1",
    legacy_projected: false,
    updated_at: "2026-11-24T12:00:00+08:00",
    adapters: sampleAdapters(),
    astrbot_providers: [
      { id: "ds_official", label: "DeepSeek 主线", api_origin: "https://api.deepseek.com", model_count: 2, models_preview: ["deepseek-chat"], enabled: true },
      { id: "relay_main", label: "中转主站", api_origin: "https://relay.example.com", model_count: 5, models_preview: ["claude-sonnet-4"], enabled: true },
    ],
    provider_usage: {
      ds_official: { calls: 42, total_tokens: 128500 },
      relay_main: { calls: 15, total_tokens: 34200 },
    },
    awareness: {
      mode: "primary",
      primary_station_id: "st-ds",
      target_currency: "CNY",
    },
    summary: {
      display_currency: "CNY",
      display_symbol: "¥",
      usd_cny_rate: 7.2,
      total_stations: 3,
      ok_count: 1,
      low_count: 1,
      critical_count: 0,
      error_count: 1,
      fiat_remaining: 172.0,
      cny_remaining: 100.0,
      usd_remaining: 10.0,
      cny_station_count: 1,
      usd_station_count: 1,
      non_fiat_station_count: 1,
      health_by_id: {
        "st-ds": "ok",
        "st-relay": "low",
        "st-shenren": "error",
      },
      converted_remaining_by_id: {
        "st-ds": 100.0,
        "st-relay": 72.0,
      },
    },
    stations: [
      {
        id: "st-ds",
        name: "DeepSeek 官方",
        adapter_id: "deepseek",
        source_mode: "astrbot_provider",
        astrbot_provider_id: "ds_official",
        base_url: "https://api.deepseek.com",
        enabled: true,
        participate_in_awareness: true,
        low_threshold: 10,
        critical_threshold: 2,
        has_token: false,
        has_proxy: false,
      },
      {
        id: "st-relay",
        name: "主力中转站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "relay_main",
        base_url: "https://relay.example.com",
        enabled: true,
        participate_in_awareness: true,
        low_threshold: 15,
        critical_threshold: 3,
        has_token: true,
        has_proxy: false,
      },
      {
        id: "st-shenren",
        name: "某衍生中转站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://rix.example.com",
        enabled: true,
        participate_in_awareness: false,
        low_threshold: 10,
        critical_threshold: 2,
        has_token: true,
        has_proxy: false,
      },
    ],
    snapshots: {
      "st-ds": {
        station_id: "st-ds",
        ok: true,
        remaining: 100.0,
        total: 200.0,
        used: 100.0,
        display_type: "CNY",
        symbol: "¥",
        group_name: "按量付费",
        checked_at: "2026-11-24T11:58:00+08:00",
        latency_ms: 145,
        logo_version: "v1-ds",
      },
      "st-relay": {
        station_id: "st-relay",
        ok: true,
        remaining: 10.0,
        total: 50.0,
        used: 40.0,
        display_type: "USD",
        symbol: "$",
        group_name: "vip",
        last_used_at: "2026-11-24T11:55:00+08:00",
        last_used_model: "claude-sonnet-4",
        last_used_cost: 0.042,
        checked_at: "2026-11-24T11:59:00+08:00",
        latency_ms: 210,
      },
      "st-shenren": {
        station_id: "st-shenren",
        ok: false,
        error_code: "requires_user_id",
        error: "站点要求携带 Rix-Api-User 请求头",
        repair_hint: "点击下方按钮补充用户 ID。",
        detected_header: "Rix-Api-User",
        checked_at: "2026-11-24T11:59:30+08:00",
      },
    },
    ...overrides,
  };
}

function quotaHarness() {
  const requests = [];
  const timers = [];
  const focused = [];
  const scrollCalls = [];
  const docHandlers = {};
  const winHandlers = new Map();
  const localStore = makeStorage();
  const sessionStore = makeStorage();
  const document = {
    hidden: false,
    activeElement: null,
    documentElement: { dataset: {} },
    body: { classList: { contains: () => false } },
    addEventListener(type, fn) { docHandlers[type] = fn; },
    removeEventListener(type) { delete docHandlers[type]; },
  };
  const window = {
    document,
    addEventListener(type, fn) {
      if (!winHandlers.has(type)) winHandlers.set(type, new Set());
      winHandlers.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      winHandlers.get(type)?.delete(fn);
    },
    dispatchEvent(ev) {
      for (const fn of [...(winHandlers.get(ev?.type) || [])]) fn(ev);
    },
    CompanionProduct: {
      hosted: () => true,
      role: () => ({ model_api: "/astrbot_plugin_private_companion/model" }),
      identity: () => ({ installation_id: "inst", operator_id: "operator" }),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({ then: resolve => resolve(window.AstrBotPluginPage) }),
    },
    AstrBotPluginPage: {
      apiGet: (route, params) => new Promise((resolve, reject) => {
        if (/[?#]/.test(route)) return reject(new Error("invalid plugin endpoint"));
        requests.push({ method: "GET", route, params, resolve, reject });
      }),
      apiPost: (route, values) => new Promise((resolve, reject) => {
        if (/[?#]/.test(route)) return reject(new Error("invalid plugin endpoint"));
        requests.push({ method: "POST", route, values, resolve, reject });
      }),
    },
    localStorage: localStore,
    sessionStorage: sessionStore,
    crypto: { randomUUID: () => "op-" + requests.length },
    lucide: { createIcons() {} },
  };
  const fakeSetTimeout = (fn, ms) => {
    const id = timers.length + 1;
    timers.push({ id, fn, ms, cleared: false });
    return id;
  };
  const fakeClearTimeout = id => {
    const item = timers.find(t => t.id === id);
    if (item) item.cleared = true;
  };
  const baseGlobals = {
    window, document, localStorage: localStore, sessionStorage: sessionStore,
    Intl, Date, Math, Number, String, Array, Object, Map, Set, JSON, Promise, URL,
    setTimeout: fakeSetTimeout, clearTimeout: fakeClearTimeout,
    setInterval: fakeSetTimeout, clearInterval: fakeClearTimeout,
    requestAnimationFrame: cb => cb(),
    crypto: window.crypto, AbortController,
  };
  vm.runInNewContext(workbenchSource, { ...baseGlobals });
  vm.runInNewContext(pricingSource, { ...baseGlobals });
  vm.runInNewContext(currencySource, { ...baseGlobals });
  vm.runInNewContext(quotaSource, { ...baseGlobals });
  vm.runInNewContext(modelsSource, { ...baseGlobals });

  const handlers = {};
  const root = {
    isConnected: true,
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener(type) { delete handlers[type]; },
    querySelector(selector) {
      const m = selector.match(/data-qw-field="([^"]+)"/);
      if (m && root.innerHTML.includes(`data-qw-field="${m[1]}"`)) {
        return {
          focus() { focused.push(m[1]); },
          scrollIntoView(opts) { scrollCalls.push({ selector, opts }); },
        };
      }
      if (selector === '[data-qw-aw-field="primary_station_id"]' && root.innerHTML.includes('data-qw-aw-field="primary_station_id"')) {
        return {
          focus() { focused.push("primary_station_id"); },
          scrollIntoView(opts) { scrollCalls.push({ selector, opts }); },
        };
      }
      return null;
    },
    querySelectorAll() { return []; },
    click(selector, dataset = {}) {
      const target = {
        dataset,
        matches: sel => sel === selector,
        closest: sel => sel === selector ? { dataset } : null,
      };
      handlers.click({ target });
    },
    input(selector, value, { dataset = {}, checked = false, type = "change" } = {}) {
      handlers[type]({
        type,
        target: {
          value, checked, dataset,
          matches: sel => sel === selector,
          closest: sel => sel === selector ? { dataset } : null,
        },
      });
    },
    keydown(key) {
      let prevented = false;
      docHandlers.keydown?.({ key, preventDefault() { prevented = true; } });
      return prevented;
    },
  };
  return {
    page: window.CompanionModelsPage,
    wb: window.CompanionQuotaWorkbench,
    document, winHandlers, scrollCalls,
    root, requests, timers, focused, localStore, sessionStore,
  };
}

test("Quota tab mounts cleanly, renders 4 KPIs with FX breakdown, station cards, icon hydration, and zero nested labels", async () => {
  const h = quotaHarness();
  const tabChanges = [];
  h.page.mount(h.root, { initialTab: "quota", onTabChange: tab => tabChanges.push(tab) });
  await flush();

  const getReq = h.requests.find(r => r.method === "GET" && r.route === "model/quota");
  assert.ok(getReq, "Mounting on initialTab=quota should immediately request GET model/quota");
  assert.ok(!h.requests.some(r => r.route === "model"), "Should not eagerly load fn tasks when mounting directly on quota");

  getReq.resolve(sampleQuotaPayload());
  await flush();
  await flush();

  const html = h.root.innerHTML;
  assertNoNestedLabels(html, "quota main view");
  assert.doesNotMatch(html, /¤/, "Placeholder currency glyph must never appear in UI");
  assert.match(html, /data-model-tab="quota"[^>]*aria-selected="true"/);
  assert.match(html, /1\/3/, "Tab badge should surface ok/total ratio");
  assert.match(html, /折合总余额（CNY）/);
  assert.match(html, /¥172\.00/);
  assert.match(html, /CNY ¥100\.00 · USD \$10\.00 · 另含 1 站非现金积分/);
  assert.match(html, /1 \/ 3/, "Health KPI should show ok / total");
  assert.match(html, /57 次/, "Linked provider usage KPI should sum calls (42 + 15)");
  assert.match(html, /DeepSeek 官方/);
  assert.match(html, /主力中转站/);
  assert.match(html, /claude-sonnet-4/, "Last consumption model should be displayed on station card");
  assert.match(html, /一键补充用户 ID/, "requires_user_id error card should expose 1-click repair button");

  // Lazy logo hydration must pass id & v via params object (never ? in route)
  const iconReq = h.requests.find(r => r.method === "GET" && r.route === "model/quota/icon");
  assert.ok(iconReq, "Should lazily hydrate station icons via backend base64 endpoint");
  assert.deepEqual({ ...iconReq.params }, { id: "st-ds", v: "v1-ds" });
  iconReq.resolve({ available: true, data_url: "data:image/png;base64,iVBORw0KGgo=" });
  await flush();
  assert.match(h.root.innerHTML, /data:image\/png;base64,iVBORw0KGgo=/);

  h.page.unmount();
});

test("SiliconFlow CN shows a successful key check without an unlimited or zero balance", async () => {
  const h = quotaHarness();
  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(sampleQuotaPayload({
    stations: [{
      id: "sf", name: "硅基流动", adapter_id: "siliconflow", enabled: true,
      source_mode: "manual", base_url: "https://api.siliconflow.cn/v1",
      key_check_only: true, participate_in_awareness: true,
    }],
    snapshots: { sf: { ok: true, remaining: null, display_type: "CNY" } },
    awareness: { mode: "primary", primary_station_id: "sf" },
    summary: {
      display_currency: "CNY", usd_cny_rate: 7.2, total_stations: 1, ok_count: 1,
      fiat_remaining: 0, health_by_id: { sf: "normal" },
    },
  }));
  await flush();
  const html = h.root.innerHTML;
  assert.match(html, /密钥可用/);
  assert.match(html, /重新验证/);
  assert.doesNotMatch(html, /不限额|¥0\.00|主站 · 硅基流动|data-qw-set-primary="sf"|data-qw-threshold-open="sf"/);
  h.page.unmount();
});

test("2-step wizard supports AstrBot provider import, hides redundant key on official reuse, and saves cleanly", async () => {
  const h = quotaHarness();
  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(sampleQuotaPayload());
  await flush();

  // Open wizard directly in astrbot_provider mode
  h.root.click("[data-qw-open-wizard]", { qwOpenWizard: "astrbot_provider" });
  await flush();
  assert.match(h.root.innerHTML, /选择已配置的 AstrBot 供应商/);

  // Pick DeepSeek provider -> triggers /quota/detect
  h.root.click("[data-qw-pick-provider]", { qwPickProvider: "ds_official" });
  await flush();
  const detectReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/detect");
  assert.ok(detectReq, "Picking an AstrBot provider should auto-detect adapter");
  assert.equal(detectReq.values.astrbot_provider_id, "ds_official");
  detectReq.resolve({
    ok: true,
    adapter_id: "deepseek",
    confidence: "high",
    suggested_name: "DeepSeek 官方",
    reason: "已识别为 DeepSeek 官方接口",
    auth_hint: "可直接复用 AstrBot 密钥，无需重复填写。",
  });
  await flush();
  assert.match(h.root.innerHTML, /已识别为 DeepSeek 官方接口/);

  // Proceed to Step 2
  h.root.click("[data-qw-step]", { qwStep: "2" });
  await flush();
  assertNoNestedLabels(h.root.innerHTML, "wizard step 2 official reuse");
  assert.match(h.root.innerHTML, /无需重复填写密钥/);
  assert.doesNotMatch(h.root.innerHTML, /data-qw-field="auth_token"/, "Redundant API key input must be hidden when reusing official AstrBot provider");

  // Save station
  h.root.click("[data-qw-save-station]");
  await flush();
  const saveReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/stations");
  assert.ok(saveReq, "Clicking save should POST model/quota/stations");
  assert.equal(saveReq.values.edit_token, "tok-v1");
  assert.equal(saveReq.values.station.adapter_id, "deepseek");
  assert.equal(saveReq.values.station.astrbot_provider_id, "ds_official");
  saveReq.resolve(sampleQuotaPayload({ edit_token: "tok-v2" }));
  await flush();
  assert.doesNotMatch(h.root.innerHTML, /qw-modal-backdrop/, "Wizard modal should close after save");

  h.page.unmount();
});

test("Self-healing test loop upgrades newapi -> newapi_user_id, focuses user_id, and one-time login clears password", async () => {
  const h = quotaHarness();
  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(sampleQuotaPayload());
  await flush();

  // Click 1-click repair on requires_user_id error card -> jumps straight into Step 2 with newapi_user_id & focus
  h.root.click("[data-qw-repair]", { qwRepair: "uid", qwStation: "st-shenren" });
  await flush();
  assert.match(h.root.innerHTML, /data-qw-field="user_id"/);
  assert.match(h.root.innerHTML, /Rix-Api-User/);
  assert.ok(h.focused.includes("user_id"), "1-click repair should immediately focus user_id field");

  // Close with Escape key
  assert.equal(h.root.keydown("Escape"), true, "Escape should close open quota wizard");
  assert.doesNotMatch(h.root.innerHTML, /qw-modal-backdrop/);

  // Now open manual newapi wizard and test self-healing directly from /quota/test response
  h.focused.length = 0;
  h.root.click("[data-qw-open-wizard]", { qwOpenWizard: "manual" });
  h.root.input("[data-qw-field]", "https://custom-relay.example.com", { dataset: { qwField: "base_url" }, type: "input" });
  h.root.click("[data-qw-pick-adapter]", { qwPickAdapter: "newapi" });
  h.root.click("[data-qw-step]", { qwStep: "2" });
  h.root.input("[data-qw-field]", "example-token-value", { dataset: { qwField: "auth_token" }, type: "input" });

  h.root.click("[data-qw-test-draft]");
  await flush();
  const testReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/test");
  assert.ok(testReq, "Should invoke POST model/quota/test");
  testReq.resolve({
    snapshot: {
      ok: false,
      error_code: "requires_user_id",
      error: "请携带 Veloera-User 用户 ID",
      detected_header: "Veloera-User",
    },
  });
  await flush();

  assert.match(h.root.innerHTML, /data-qw-field="user_id"/, "Self-healing should auto-expand user_id input");
  assert.match(h.root.innerHTML, /is-highlight/, "Self-healing should visually highlight user_id field");
  assert.ok(h.focused.includes("user_id"), "Self-healing should auto-focus user_id input");

  // Test one-time login exchange: populates token & user_id, never persists password
  h.root.input("[data-qw-login-field]", "alice", { dataset: { qwLoginField: "loginUser" }, type: "input" });
  h.root.input("[data-qw-login-field]", "ephemeral-pass-val", { dataset: { qwLoginField: "loginPass" }, type: "input" });
  h.root.click("[data-qw-exchange-token]");
  await flush();
  const exchReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/exchange-token");
  assert.ok(exchReq, "Should call POST model/quota/exchange-token");
  assert.equal(exchReq.values.username, "alice");
  assert.equal(exchReq.values.password, "ephemeral-pass-val");
  exchReq.resolve({ ok: true, access_token: "minted-access-tok", user_id: "8848" });
  await flush();
  assert.match(h.root.innerHTML, /8848/);
  assert.doesNotMatch(h.root.innerHTML, /ephemeral-pass-val/, "One-time password must be wiped immediately from UI memory");

  h.page.unmount();
});

test("Awareness policy panel updates mode & station participation and delete flow requires arm+confirm", async () => {
  const h = quotaHarness();
  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(sampleQuotaPayload());
  await flush();

  // Open awareness policy panel
  h.root.click("[data-qw-toggle-awareness]");
  await flush();
  assertNoNestedLabels(h.root.innerHTML, "awareness panel");
  h.root.input("[data-qw-aw-field]", "aggregate_sum", { dataset: { qwAwField: "mode" }, type: "change" });
  h.root.input("[data-qw-aw-station]", "", { dataset: { qwAwStation: "st-shenren" }, checked: true, type: "change" });
  h.root.click("[data-qw-save-awareness]");
  await flush();

  const awReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/awareness");
  assert.ok(awReq, "Saving awareness policy should POST model/quota/awareness");
  assert.equal(awReq.values.awareness.mode, "aggregate_sum");
  assert.ok(awReq.values.awareness.participating_station_ids.includes("st-shenren"));
  awReq.resolve(sampleQuotaPayload({
    awareness: { mode: "aggregate_sum", primary_station_id: "", target_currency: "CNY" },
  }));
  await flush();
  assert.match(h.root.innerHTML, /多站折算汇总/);

  // Two-step inline delete (arm -> confirm)
  h.root.click("[data-qw-delete-arm]", { qwDeleteArm: "st-shenren" });
  assert.match(h.root.innerHTML, /确认删除/);
  h.root.click("[data-qw-delete-confirm]", { qwDeleteConfirm: "st-shenren" });
  await flush();
  const delReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/stations/delete");
  assert.ok(delReq);
  assert.equal(delReq.values.station_id, "st-shenren");

  h.page.unmount();
});

test("quota-workbench.css uses 100% semantic design tokens with container queries and reduced-motion support", () => {
  const css = fs.readFileSync(path.join(PAGE_DIR, "quota-workbench.css"), "utf8");
  const stripped = css.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(stripped, /#[0-9a-fA-F]{3,8}\b/, "Must not contain hardcoded hex colors");
  assert.doesNotMatch(stripped, /\brgba?\s*\(/i, "Must not contain hardcoded rgb/rgba colors");
  assert.doesNotMatch(stripped, /\bhsla?\s*\(/i, "Must not contain hardcoded hsl/hsla colors");
  assert.match(stripped, /container-type:\s*inline-size/);
  assert.match(stripped, /container-name:\s*quota-wb/);
  assert.match(stripped, /@container\s+quota-wb/);
  assert.match(stripped, /prefers-reduced-motion:\s*reduce/);
  assert.match(stripped, /\.qw-status-pill\.ok\b/);
  assert.match(stripped, /\.qw-status-pill\.warn\b/);
  assert.match(stripped, /\.qw-status-pill\.risk\b/);
  // Mobile responsive polish contract (360px–600px)
  assert.match(stripped, /@media\s*\(max-width:\s*600px\)\s*\{[\s\S]*?\.qw-modal-backdrop\s*\{[^}]*padding:\s*var\(--sp-2\)/);
  assert.match(stripped, /@media\s*\(max-width:\s*600px\)\s*\{[\s\S]*?\.qw-modal\s*\{[^}]*max-height:\s*92dvh/);
  assert.match(stripped, /@media\s*\(max-width:\s*600px\)\s*\{[\s\S]*?\.qw-detect-row\s*\{[^}]*flex-direction:\s*column/);
  assert.match(stripped, /@media\s*\(max-width:\s*600px\)\s*\{[\s\S]*?\.qw-field-grid\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
  assert.match(stripped, /@media\s*\(max-width:\s*600px\)\s*\{[\s\S]*?\.qw-modal-foot\s*\{[^}]*env\(safe-area-inset-bottom\)/);
  assert.match(stripped, /@media\s*\(max-width:\s*600px\)\s*\{[\s\S]*?\.qw-modal-foot-right\s*\{[^}]*flex-wrap:\s*wrap/);
  assert.match(stripped, /@media\s*\(max-width:\s*560px\)\s*\{[\s\S]*?\.qw-card\s*\{[^}]*padding:\s*var\(--sp-3\)/);
  assert.match(stripped, /@media\s*\(max-width:\s*560px\)\s*\{[\s\S]*?\.qw-card-head\s*\{[^}]*flex-wrap:\s*wrap/);
  assert.match(stripped, /@media\s*\(max-width:\s*420px\)\s*\{[\s\S]*?\.qw-segment\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
  // Entrance animation must ONLY be scoped to .is-entering (never unconditional on .qw-modal-backdrop / .qw-modal)
  const backdropBase = stripped.match(/\.qw-modal-backdrop\s*\{([^}]*)\}/);
  const modalBase = stripped.match(/\.qw-modal\s*\{([^}]*)\}/);
  assert.ok(backdropBase && !/\banimation\s*:/i.test(backdropBase[1]), ".qw-modal-backdrop base rule must not define unconditional animation");
  assert.ok(modalBase && !/\banimation\s*:/i.test(modalBase[1]), ".qw-modal base rule must not define unconditional animation");
  assert.match(stripped, /\.qw-modal-backdrop\.is-entering\s*\{[^}]*animation:\s*qwFadeIn/);
  assert.match(stripped, /\.qw-modal\.is-entering\s*\{[^}]*animation:\s*qwSlideUp/);
  assert.match(stripped, /\.qw-test-preview\.is-fresh\s*\{[^}]*animation:\s*qwSoftReveal/);
  // Modal body & <details> must never clip expanded disclosures via flex-shrink or overflow:hidden
  assert.match(stripped, /\.qw-modal-body\s*\{[^}]*min-height:\s*0[^}]*overflow-y:\s*auto[^}]*overscroll-behavior:\s*contain/);
  assert.match(stripped, /\.qw-modal-body\s*>\s*\*\s*\{[^}]*flex-shrink:\s*0/);
  const detailsBlock = stripped.match(/\.qw-details\s*\{([^}]*)\}/);
  assert.ok(detailsBlock, ".qw-details rule must exist");
  assert.match(detailsBlock[1], /flex-shrink:\s*0/);
  assert.doesNotMatch(detailsBlock[1], /overflow\s*:\s*hidden/i, ".qw-details must not use overflow:hidden that clips expanded fields");
  // Item 10 & Item 11 layout + exhausted bar + reduced-motion contracts
  assert.match(stripped, /\.qw-field-grid\s*\{[^}]*align-items:\s*start/);
  assert.match(stripped, /\.qw-field-grid\s*>\s*\.qw-field:only-child\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/);
  assert.match(stripped, /\.qw-sub-bar-fill\.is-exhausted\s*\{[^}]*repeating-linear-gradient[^}]*var\(--t-risk\)/);
  assert.match(stripped, /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[\s\S]*?\.qw-conv-segment button/);
  assert.match(stripped, /:root\[data-motion="off"\]\s+\.qw-conv-segment button/);
});

test("OpenRouter unlimited key (ok=true, remaining=null), legacy projection card, advancedOpen persistence, sanitized SVG + brand emblem fallback, and unsafe URI defense", async () => {
  const h = quotaHarness();
  h.page.mount(h.root, { initialTab: "quota" });
  await flush();

  const payload = sampleQuotaPayload({
    legacy_projected: true,
    stations: [
      {
        id: "legacy-default",
        name: "旧版单站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://legacy.example.test",
        enabled: true,
        participate_in_awareness: true,
        has_token: true,
        has_proxy: false,
      },
      {
        id: "st-or-unlim",
        name: "OpenRouter 无限额",
        adapter_id: "openrouter",
        source_mode: "astrbot_provider",
        astrbot_provider_id: "ds_official",
        base_url: "https://openrouter.ai/api/v1",
        enabled: true,
        participate_in_awareness: false,
        has_token: false,
        has_proxy: false,
      },
      {
        id: "st-cat-svg",
        name: "示例中转站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://cat.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
      },
      {
        id: "st-cookie-custom",
        name: "饼干自定义币站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://cookie.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
      },
    ],
    snapshots: {
      "legacy-default": {
        station_id: "legacy-default",
        ok: true,
        remaining: 25.0,
        display_type: "USD",
        symbol: "$",
        checked_at: "2026-11-24T12:00:00+08:00",
        logo_version: "v-unsafe-uri",
      },
      "st-or-unlim": {
        station_id: "st-or-unlim",
        ok: true,
        remaining: null,
        used: 3.25,
        display_type: "USD",
        symbol: "$",
        extra: "当前 Key 未设置消费上限",
        checked_at: "2026-11-24T12:00:00+08:00",
      },
      "st-cat-svg": {
        station_id: "st-cat-svg",
        ok: true,
        remaining: 48.92,
        display_type: "CNY",
        symbol: "¥",
        checked_at: "2026-11-24T12:00:00+08:00",
        logo_version: "v-cat-svg",
      },
      "st-cookie-custom": {
        station_id: "st-cookie-custom",
        ok: true,
        remaining: 732.98,
        used: 2614.72,
        total: 3347.7,
        display_type: "CREDIT",
        symbol: "🍪",
        extra: "站内换算 10 🍪 = 1 基准单位 · 参考充值约 ¥73.30",
        checked_at: "2026-11-24T12:00:00+08:00",
      },
    },
    summary: {
      ...sampleQuotaPayload().summary,
      health_by_id: { "legacy-default": "normal", "st-or-unlim": "normal", "st-cat-svg": "normal", "st-cookie-custom": "normal" },
    },
  });
  h.requests.find(r => r.route === "model/quota").resolve(payload);
  await flush();
  await flush();

  const html = h.root.innerHTML;
  // Legacy projected card shows badge + migrate label and hides delete button
  assert.match(html, /旧版投影/);
  assert.match(html, /编辑并迁移/);
  assert.doesNotMatch(html, /data-qw-delete-arm="legacy-default"/);

  // OpenRouter unlimited key renders as healthy "不限额" + used + extra AND official inline brand SVG fallback
  assert.match(html, /不限额/);
  assert.match(html, /已用 \$3\.25/);
  assert.match(html, /当前 Key 未设置消费上限/);
  assert.doesNotMatch(html, /qw-balance-value is-error/);
  assert.match(html, /qw-avatar is-brand[^>]*data-qw-avatar="st-or-unlim"[\s\S]*?<svg class="qw-brand-svg"/);

  // Custom currency card displays custom symbol & transparent conversion note
  assert.match(html, /732\.98/);
  assert.match(html, /qw-balance-unit">🍪</);
  assert.match(html, /站内换算 10 🍪 = 1 基准单位 · 参考充值约 ¥73\.30/);

  // Non-base64 / text/html data URIs MUST still be rejected, while server-sanitized base64 SVG data URI renders safely inside <img>
  const unsafeReq = h.requests.find(r => r.route === "model/quota/icon" && r.params?.id === "legacy-default");
  const svgReq = h.requests.find(r => r.route === "model/quota/icon" && r.params?.id === "st-cat-svg");
  assert.ok(unsafeReq && svgReq);
  unsafeReq.resolve({ available: true, data_url: "data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==" });
  svgReq.resolve({ available: true, data_url: "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciPjwvc3ZnPg==" });
  await flush();
  assert.doesNotMatch(h.root.innerHTML, /data:text\/html/i);
  assert.match(h.root.innerHTML, /<img src="data:image\/svg\+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciPjwvc3ZnPg=="/);

  // Step 1 manual URL uses <label for="qw-step1-base-url"> (not wrapping button/div)
  h.root.click("[data-qw-open-wizard]", { qwOpenWizard: "manual" });
  assert.match(h.root.innerHTML, /<label for="qw-step1-base-url">站点根地址<\/label>/);
  assert.doesNotMatch(h.root.innerHTML, /<label[^>]*>(?:(?!<\/label>)[\s\S])*data-qw-detect(?:(?!<\/label>)[\s\S])*<\/label>/);

  // Step 2: advancedOpen persists across inner checkbox render + unlimited draft test preview succeeds
  h.root.input("[data-qw-field]", "https://openrouter.ai/api/v1", { dataset: { qwField: "base_url" }, type: "input" });
  h.root.click("[data-qw-step]", { qwStep: "2" });
  h.root.click("[data-qw-toggle-advanced]");
  h.root.input("[data-qw-check]", "", { dataset: { qwCheck: "allow_http" }, checked: true, type: "change" });
  assert.match(h.root.innerHTML, /<details class="qw-details"[^>]*\bopen\b/);

  h.root.click("[data-qw-test-draft]");
  await flush();
  h.requests.find(r => r.route === "model/quota/test").resolve({
    snapshot: { ok: true, remaining: null, used: 3.25, display_type: "USD", symbol: "$", extra: "无限额 Key", latency_ms: 95 },
  });
  await flush();
  assert.match(h.root.innerHTML, /连通性测试通过/);
  assert.match(h.root.innerHTML, /不限额（已用 \$3\.25）/);
  assert.doesNotMatch(h.root.innerHTML, /qw-test-preview is-fail/);

  h.page.unmount();
});

test("XSS payloads in station names, URLs, error text, and models are 100% HTML-escaped", async () => {
  const h = quotaHarness();
  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  const payload = sampleQuotaPayload();
  payload.stations[0].name = `<img src=x onerror="alert(1)">`;
  payload.stations[0].base_url = `https://evil.example/?q="><script>alert(2)</script>`;
  payload.snapshots["st-ds"].group_name = `<b>vip</b>`;
  payload.snapshots["st-relay"].last_used_model = `<svg onload=alert(3)>`;
  payload.snapshots["st-shenren"].error = `"><iframe src=javascript:alert(4)>`;
  h.requests.find(r => r.route === "model/quota").resolve(payload);
  await flush();

  const html = h.root.innerHTML;
  assert.doesNotMatch(html, /<script>alert\(2\)<\/script>/i);
  assert.doesNotMatch(html, /onerror="alert\(1\)"/i);
  assert.doesNotMatch(html, /<svg onload=/i);
  assert.doesNotMatch(html, /<iframe/i);
  assert.match(html, /&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;/);
  h.page.unmount();
});

function createMiniDom() {
  const VOID_TAGS = new Set(["input", "img", "br", "hr", "meta", "link", "source"]);
  const docHandlers = {};
  const document = {
    hidden: false,
    activeElement: null,
    documentElement: { dataset: {} },
    body: null,
    addEventListener(type, fn) { (docHandlers[type] ||= []).push(fn); },
    removeEventListener(type, fn) {
      if (!docHandlers[type]) return;
      docHandlers[type] = docHandlers[type].filter(f => f !== fn);
    },
    dispatchEvent(type, ev) {
      for (const fn of [...(docHandlers[type] || [])]) fn(ev);
    },
    createElement(tag) {
      return new MiniElement(tag, document);
    },
  };

  function toCamel(k) {
    return k.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
  }
  function parseAttrs(raw) {
    const map = new Map();
    const re = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
    let m;
    while ((m = re.exec(raw)) !== null) {
      const name = m[1].toLowerCase();
      const val = m[2] ?? m[3] ?? m[4] ?? "";
      map.set(name, val);
    }
    return map;
  }
  function decodeHtml(s) {
    return String(s).replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
  }
  function parseHtmlInto(parent, html) {
    parent.children = [];
    parent._text = "";
    const str = String(html || "");
    const stack = [parent];
    const tokenRe = /<(\/?)([a-zA-Z][a-zA-Z0-9-]*)((?:\s+[^>"']*(?:"[^"]*"|'[^']*')?)*?)\s*(\/?)>|([^<]+)/g;
    let m;
    while ((m = tokenRe.exec(str)) !== null) {
      const top = stack[stack.length - 1];
      if (m[5] !== undefined) {
        top._text += decodeHtml(m[5]);
        continue;
      }
      const isClose = m[1] === "/";
      const tag = m[2].toLowerCase();
      const attrStr = m[3] || "";
      const selfClose = m[4] === "/" || VOID_TAGS.has(tag);
      if (isClose) {
        for (let i = stack.length - 1; i >= 1; i--) {
          if (stack[i].tagName.toLowerCase() === tag) {
            stack.length = i;
            break;
          }
        }
      } else {
        const el = new MiniElement(tag, parent._doc);
        const attrs = parseAttrs(attrStr);
        for (const [k, v] of attrs.entries()) {
          el.setAttribute(k, decodeHtml(v));
        }
        top.appendChild(el);
        if (!selfClose) stack.push(el);
      }
    }
  }

  function matchSingleSelector(el, sel) {
    const s = sel.trim();
    if (!s) return false;
    // Support combined tag/class/attr selectors like button[data-qw-step="1"], .qw-field.is-highlight
    let rest = s;
    const tagMatch = rest.match(/^([a-zA-Z][a-zA-Z0-9-]*)/);
    if (tagMatch) {
      if (el.tagName.toLowerCase() !== tagMatch[1].toLowerCase()) return false;
      rest = rest.slice(tagMatch[1].length);
    }
    const parts = rest.match(/(\.[a-zA-Z0-9_-]+|#[a-zA-Z0-9_-]+|\[[^\]]+\])/g) || [];
    for (const part of parts) {
      if (part.startsWith(".")) {
        if (!el.classList.contains(part.slice(1))) return false;
      } else if (part.startsWith("#")) {
        if (el.getAttribute("id") !== part.slice(1)) return false;
      } else if (part.startsWith("[")) {
        const am = part.match(/^\[([a-zA-Z0-9_-]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\]]+)))?\]$/);
        if (!am) return false;
        const attrName = am[1].toLowerCase();
        const want = am[2] ?? am[3] ?? am[4];
        if (!el._attrs.has(attrName)) return false;
        if (want !== undefined && el._attrs.get(attrName) !== want) return false;
      }
    }
    return true;
  }

  class MiniElement {
    constructor(tag, doc) {
      this.tagName = String(tag).toUpperCase();
      this._doc = doc;
      this.parentNode = null;
      this.children = [];
      this._attrs = new Map();
      this._listeners = {};
      this._text = "";
      this._htmlRaw = "";
      this.scrollTop = 0;
      this.offsetWidth = 640;
      this.offsetHeight = 400;
      this.value = "";
      this.checked = false;
      this.disabled = false;
      this.open = false;
      this.inert = false;
      this.isConnected = true;
      const self = this;
      this.dataset = new Proxy({}, {
        get(_, prop) {
          if (typeof prop !== "string") return undefined;
          const attr = "data-" + prop.replace(/[A-Z]/g, c => "-" + c.toLowerCase());
          return self._attrs.get(attr);
        },
        set(_, prop, val) {
          const attr = "data-" + String(prop).replace(/[A-Z]/g, c => "-" + c.toLowerCase());
          self.setAttribute(attr, String(val));
          return true;
        },
      });
      this.classList = {
        _set() {
          return new Set((self._attrs.get("class") || "").split(/\s+/).filter(Boolean));
        },
        _save(set) {
          self._attrs.set("class", [...set].join(" "));
        },
        contains(c) { return this._set().has(c); },
        add(...cs) { const s = this._set(); cs.forEach(c => c && s.add(c)); this._save(s); },
        remove(...cs) { const s = this._set(); cs.forEach(c => s.delete(c)); this._save(s); },
        toggle(c, force) {
          const s = this._set();
          const next = force !== undefined ? Boolean(force) : !s.has(c);
          if (next) s.add(c); else s.delete(c);
          this._save(s);
          return next;
        },
      };
    }
    get className() { return this._attrs.get("class") || ""; }
    set className(v) { this._attrs.set("class", String(v || "")); }
    get title() { return this._attrs.get("title") || ""; }
    set title(v) { this._attrs.set("title", String(v || "")); }
    get textContent() {
      if (this.children.length === 0) return this._text;
      return this._text + this.children.map(c => c.textContent).join("");
    }
    set textContent(v) {
      this.children = [];
      this._text = String(v ?? "");
      this._htmlRaw = this._text;
    }
    get innerHTML() {
      return this._htmlRaw;
    }
    set innerHTML(v) {
      this._htmlRaw = String(v ?? "");
      parseHtmlInto(this, this._htmlRaw);
    }
    setAttribute(name, value) {
      const k = String(name).toLowerCase();
      const v = String(value ?? "");
      this._attrs.set(k, v);
      if (k === "value") this.value = v;
      if (k === "disabled") this.disabled = true;
      if (k === "checked") this.checked = true;
      if (k === "open") this.open = true;
    }
    getAttribute(name) {
      const k = String(name).toLowerCase();
      return this._attrs.has(k) ? this._attrs.get(k) : null;
    }
    removeAttribute(name) {
      const k = String(name).toLowerCase();
      this._attrs.delete(k);
      if (k === "disabled") this.disabled = false;
      if (k === "checked") this.checked = false;
      if (k === "open") this.open = false;
    }
    appendChild(child) {
      if (child.parentNode) child.remove();
      child.parentNode = this;
      this.children.push(child);
      return child;
    }
    remove() {
      if (!this.parentNode) return;
      this.parentNode.children = this.parentNode.children.filter(c => c !== this);
      this.parentNode = null;
    }
    contains(node) {
      let cur = node;
      while (cur) {
        if (cur === this) return true;
        cur = cur.parentNode;
      }
      return false;
    }
    matches(selector) {
      return String(selector).split(",").some(s => matchSingleSelector(this, s));
    }
    closest(selector) {
      let cur = this;
      while (cur) {
        if (cur.matches(selector)) return cur;
        cur = cur.parentNode;
      }
      return null;
    }
    querySelectorAll(selector) {
      const out = [];
      const walk = node => {
        for (const child of node.children) {
          if (child.matches(selector)) out.push(child);
          walk(child);
        }
      };
      walk(this);
      return out;
    }
    querySelector(selector) {
      return this.querySelectorAll(selector)[0] || null;
    }
    addEventListener(type, fn, opts) {
      (this._listeners[type] ||= []).push({ fn, once: Boolean(opts?.once) });
    }
    removeEventListener(type, fn) {
      if (!this._listeners[type]) return;
      this._listeners[type] = this._listeners[type].filter(item => item.fn !== fn);
    }
    dispatch(type, event = {}) {
      const ev = { type, target: this, preventDefault() {}, ...event };
      let cur = this;
      while (cur) {
        const list = [...(cur._listeners[type] || [])];
        for (const item of list) {
          if (item.once) cur.removeEventListener(type, item.fn);
          item.fn(ev);
        }
        cur = cur.parentNode;
      }
    }
    focus() { this._doc.activeElement = this; }
    blur() { if (this._doc.activeElement === this) this._doc.activeElement = null; }
  }

  document.body = new MiniElement("body", document);
  return { document, MiniElement };
}

test("Live DOM: modal shell persists (===) with zero re-animation, zero scroll jump, and zero focus loss across test/save/error/step/autoRefresh", async () => {
  const { document } = createMiniDom();
  const requests = [];
  const timers = [];
  const localStore = makeStorage();
  const sessionStore = makeStorage();
  const window = {
    document,
    CompanionProduct: {
      hosted: () => true,
      role: () => ({ model_api: "/astrbot_plugin_private_companion/model" }),
      identity: () => ({ installation_id: "inst", operator_id: "operator" }),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({ then: resolve => resolve(window.AstrBotPluginPage) }),
    },
    AstrBotPluginPage: {
      apiGet: (route, params) => new Promise((resolve, reject) => requests.push({ method: "GET", route, params, resolve, reject })),
      apiPost: (route, values) => new Promise((resolve, reject) => requests.push({ method: "POST", route, values, resolve, reject })),
    },
    localStorage: localStore,
    sessionStorage: sessionStore,
    crypto: { randomUUID: () => "op-" + requests.length },
    lucide: { createIcons() {} },
    matchMedia: () => ({ matches: false }),
  };
  const fakeSetTimeout = (fn, ms) => {
    const id = timers.length + 1;
    timers.push({ id, fn, ms, cleared: false });
    return id;
  };
  const fakeClearTimeout = id => {
    const item = timers.find(t => t.id === id);
    if (item) item.cleared = true;
  };
  const baseGlobals = {
    window, document, localStorage: localStore, sessionStorage: sessionStore,
    Intl, Date, Math, Number, String, Array, Object, Map, Set, JSON, Promise, URL,
    setTimeout: fakeSetTimeout, clearTimeout: fakeClearTimeout,
    setInterval: fakeSetTimeout, clearInterval: fakeClearTimeout,
    requestAnimationFrame: cb => cb(),
    matchMedia: window.matchMedia,
    crypto: window.crypto, AbortController,
  };
  vm.runInNewContext(workbenchSource, { ...baseGlobals });
  vm.runInNewContext(pricingSource, { ...baseGlobals });
  vm.runInNewContext(currencySource, { ...baseGlobals });
  vm.runInNewContext(quotaSource, { ...baseGlobals });
  vm.runInNewContext(modelsSource, { ...baseGlobals });

  const root = document.createElement("div");
  document.body.appendChild(root);

  window.CompanionModelsPage.mount(root, { initialTab: "quota" });
  await flush();
  requests.find(r => r.method === "GET" && r.route === "model/quota").resolve(sampleQuotaPayload());
  await flush();

  // Verify decoupled .qw-main inside .model-workspace-main and sibling .qw-modal-host physically outside wsMain
  const wsMain = root.querySelector(".model-workspace-main");
  const mainEl = root.querySelector("[data-qw-main]");
  const modalHost = root.querySelector("[data-qw-modal-host]");
  const cardRelayBefore = root.querySelector('[data-qw-card="st-relay"]');
  assert.ok(wsMain && mainEl && modalHost && cardRelayBefore);
  assert.equal(wsMain.contains(modalHost), false, ".qw-modal-host must live outside wsMain so wsMain updates never destroy an open modal");
  assert.equal(mainEl.contains(modalHost), false, ".qw-modal-host must be outside .qw-main");

  // Open edit modal on st-relay
  root.querySelector('[data-qw-edit="st-relay"]').dispatch("click");
  const backdropRef = modalHost.querySelector("[data-qw-modal-backdrop]");
  const modalRef = modalHost.querySelector(".qw-modal");
  const bodyRef = modalHost.querySelector("[data-qw-modal-body]");
  const nameInputRef = modalRef.querySelector('[data-qw-field="name"]');
  const testBtnRef = modalRef.querySelector("[data-qw-test-draft]");
  const saveBtnRef = modalRef.querySelector("[data-qw-save-station]");
  assert.ok(backdropRef && modalRef && bodyRef && nameInputRef && testBtnRef && saveBtnRef);
  assert.ok(backdropRef.classList.contains("is-entering"), "Initial open should trigger one-shot entrance animation");
  assert.ok(modalRef.classList.contains("is-entering"));

  // Finish one-shot entrance animation -> is-entering removed
  modalRef.dispatch("animationend");
  assert.equal(backdropRef.classList.contains("is-entering"), false);
  assert.equal(modalRef.classList.contains("is-entering"), false);

  // User scrolls modal body and focuses name input
  bodyRef.scrollTop = 240;
  nameInputRef.focus();
  assert.equal(document.activeElement, nameInputRef);

  // 1) Click「测试连通性」: pending -> success (ZERO rebuild, ZERO scroll jump, ZERO focus loss!)
  testBtnRef.dispatch("click");
  await flush();
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), backdropRef, "Backdrop must be exact same DOM node during test pending");
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef, "Modal must be exact same DOM node during test pending");
  assert.equal(modalHost.querySelector("[data-qw-test-draft]"), testBtnRef, "Test button itself must patch in place");
  assert.equal(testBtnRef.disabled, true);
  assert.equal(testBtnRef.textContent, "测试中…");
  assert.equal(backdropRef.classList.contains("is-entering"), false);
  assert.equal(modalRef.classList.contains("is-entering"), false);
  assert.equal(bodyRef.scrollTop, 240, "Scroll position must not jump on test pending");
  assert.equal(document.activeElement, nameInputRef, "Input focus must not be lost on test pending");

  const testReq1 = requests.filter(r => r.route === "model/quota/test").pop();
  testReq1.resolve({ snapshot: { ok: true, remaining: 42.5, display_type: "USD", symbol: "$", latency_ms: 88 } });
  await flush();
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), backdropRef);
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef);
  assert.equal(modalRef.querySelector('[data-qw-field="name"]'), nameInputRef);
  assert.equal(testBtnRef.disabled, false);
  assert.equal(testBtnRef.textContent, "测试连通性");
  assert.equal(bodyRef.scrollTop, 240, "Scroll position must remain 240 after test success");
  assert.equal(document.activeElement, nameInputRef, "Input focus must remain intact after test success");
  assert.equal(modalRef.classList.contains("is-entering"), false);
  assert.ok(modalRef.querySelector(".qw-test-preview.is-fresh"), "Only test result slot should softly reveal");

  // 2) Click「保存站点」: pending -> server error (ZERO modal rebuild/re-pop!)
  saveBtnRef.dispatch("click");
  await flush();
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef);
  assert.equal(saveBtnRef.disabled, true);
  assert.equal(saveBtnRef.textContent, "保存并刷新中…");
  assert.equal(bodyRef.scrollTop, 240);
  assert.equal(modalRef.classList.contains("is-entering"), false);

  const saveErrReq = requests.filter(r => r.route === "model/quota/stations").pop();
  saveErrReq.reject(Object.assign(new Error("quota_config_conflict"), { code: "quota_config_conflict" }));
  await flush();
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), backdropRef);
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef);
  assert.equal(saveBtnRef.disabled, false);
  assert.equal(saveBtnRef.textContent, "保存站点");
  assert.match(modalRef.querySelector("[data-qw-modal-error]").innerHTML, /已在别处更新/);
  assert.equal(bodyRef.scrollTop, 240);
  assert.equal(document.activeElement, nameInputRef);
  assert.equal(modalRef.classList.contains("is-entering"), false);

  // 3) Background autoRefresh fires while modal is STILL open -> main panel reconciles cards in place, modal untouched!
  const autoTimer = timers.filter(t => !t.cleared && t.ms >= 60000).pop();
  assert.ok(autoTimer, "Auto refresh timer should be scheduled");
  autoTimer.fn();
  await flush();
  const bgReq = requests.filter(r => r.route === "model/quota/refresh").pop();
  assert.ok(bgReq);
  const refreshedPayload = sampleQuotaPayload();
  refreshedPayload.snapshots["st-relay"].remaining = 8.88;
  bgReq.resolve(refreshedPayload);
  await flush();
  assert.equal(root.querySelector('[data-qw-card="st-relay"]'), cardRelayBefore, "Existing card should be reconciled in place without grid flash");
  assert.match(cardRelayBefore.innerHTML, /\$8\.88/);
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), backdropRef, "Background refresh must never touch modal backdrop");
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef, "Background refresh must never touch modal shell");
  assert.equal(bodyRef.scrollTop, 240);
  assert.equal(document.activeElement, nameInputRef);
  assert.equal(modalRef.classList.contains("is-entering"), false);

  // 4) Step 2 -> Step 1 -> Step 2 switch keeps exact same backdrop & modal DOM shell (zero popup replay) and resets scrollTop cleanly
  modalRef.querySelector('[data-qw-step="1"]').dispatch("click");
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), backdropRef);
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef);
  assert.equal(bodyRef.scrollTop, 0);
  assert.equal(modalRef.classList.contains("is-entering"), false);

  modalRef.querySelector('[data-qw-step="2"]').dispatch("click");
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), backdropRef);
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef);
  assert.equal(modalRef.classList.contains("is-entering"), false);

  // 4b) Self-healing requires_user_id test inside Live DOM expands user_id without recreating modal or losing scroll
  bodyRef.scrollTop = 180;
  modalRef.querySelector("[data-qw-test-draft]").dispatch("click");
  await flush();
  const healReq = requests.filter(r => r.route === "model/quota/test").pop();
  healReq.resolve({
    snapshot: { ok: false, error_code: "requires_user_id", error: "需要 Rix-Api-User", detected_header: "Rix-Api-User" },
  });
  await flush();
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), backdropRef);
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef);
  assert.equal(bodyRef.scrollTop, 180);
  assert.equal(modalRef.classList.contains("is-entering"), false);
  const uidInput = modalRef.querySelector('[data-qw-field="user_id"]');
  assert.ok(uidInput, "Self-healing should expand user_id in place");
  assert.equal(document.activeElement, uidInput, "Self-healing should focus expanded user_id input");

  // 5) Save succeeds -> modal closes cleanly ONCE, main panel refreshes
  modalRef.querySelector("[data-qw-save-station]").dispatch("click");
  await flush();
  const saveOkReq = requests.filter(r => r.route === "model/quota/stations").pop();
  saveOkReq.resolve(sampleQuotaPayload({ edit_token: "tok-v3" }));
  await flush();
  assert.equal(modalHost.getAttribute("aria-hidden"), "true");
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), null);
  assert.match(mainEl.querySelector("[data-qw-hero-core]").innerHTML, /站点已保存并完成实时刷新/);

  // 6) Step 1 (添加监测站点): source mode toggle, AstrBot provider pick, manual URL detect (pending->done), preset pick, and Step 1->2 keep exact same modal DOM shell
  mainEl.querySelector('[data-qw-open-wizard="manual"]').dispatch("click");
  const addBackdrop = modalHost.querySelector("[data-qw-modal-backdrop]");
  const addModal = modalHost.querySelector(".qw-modal");
  assert.ok(addBackdrop && addModal);
  assert.ok(addBackdrop.classList.contains("is-entering"));
  addModal.dispatch("animationend");
  assert.equal(addBackdrop.classList.contains("is-entering"), false);

  // Switch source mode manual -> astrbot_provider -> pick provider -> auto-detect pending & done
  addModal.querySelector('[data-qw-source-mode="astrbot_provider"]').dispatch("click");
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), addBackdrop);
  assert.equal(modalHost.querySelector(".qw-modal"), addModal);
  assert.equal(addModal.classList.contains("is-entering"), false);

  addModal.querySelector('[data-qw-pick-provider="ds_official"]').dispatch("click");
  await flush();
  assert.equal(modalHost.querySelector(".qw-modal"), addModal);
  assert.equal(addModal.classList.contains("is-entering"), false);
  const detProvReq = requests.filter(r => r.route === "model/quota/detect").pop();
  detProvReq.resolve({ ok: true, adapter_id: "deepseek", confidence: "high", reason: "已识别为 DeepSeek" });
  await flush();
  assert.equal(modalHost.querySelector(".qw-modal"), addModal);
  assert.match(addModal.querySelector("[data-qw-detect-slot]").innerHTML, /已识别为 DeepSeek/);

  // Switch back to manual, focus URL input, run manual detect pending -> done without losing focus or re-animating modal
  addModal.querySelector('[data-qw-source-mode="manual"]').dispatch("click");
  const urlInput = addModal.querySelector('[data-qw-field="base_url"]');
  urlInput.value = "https://relay.example.com";
  urlInput.focus();
  urlInput.dispatch("input");
  const detectBtn = addModal.querySelector("[data-qw-detect]");
  detectBtn.dispatch("click");
  await flush();
  assert.equal(modalHost.querySelector(".qw-modal"), addModal);
  assert.equal(addModal.querySelector("[data-qw-detect]"), detectBtn);
  assert.equal(detectBtn.disabled, true);
  assert.equal(detectBtn.textContent, "识别中…");
  assert.equal(document.activeElement, urlInput, "URL input focus must survive manual detect");
  const detManReq = requests.filter(r => r.route === "model/quota/detect").pop();
  detManReq.resolve({ ok: true, adapter_id: "newapi", confidence: "high", reason: "已识别为 NewAPI" });
  await flush();
  assert.equal(modalHost.querySelector(".qw-modal"), addModal);
  assert.equal(detectBtn.disabled, false);
  assert.equal(detectBtn.textContent, "智能识别");
  assert.equal(document.activeElement, urlInput);

  // Pick protocol preset chip & proceed to Step 2 inside exact same modal shell
  addModal.querySelector('[data-qw-pick-adapter="newapi_user_id"]').dispatch("click");
  assert.equal(modalHost.querySelector(".qw-modal"), addModal);
  assert.ok(addModal.querySelector('[data-qw-pick-adapter="newapi_user_id"]').classList.contains("is-active"));
  addModal.querySelector('[data-qw-step="2"]').dispatch("click");
  assert.equal(modalHost.querySelector("[data-qw-modal-backdrop]"), addBackdrop);
  assert.equal(modalHost.querySelector(".qw-modal"), addModal);
  assert.equal(addModal.classList.contains("is-entering"), false);
  assert.ok(addModal.querySelector('[data-qw-field="user_id"]'));

  // Close add modal cleanly
  addModal.querySelector("[data-qw-close-wizard]").dispatch("click");
  assert.equal(modalHost.getAttribute("aria-hidden"), "true");

  // 7) Awareness policy panel toggles & edits without destroying station cards
  const cardBeforeAw = root.querySelector('[data-qw-card="st-relay"]');
  mainEl.querySelector("[data-qw-toggle-awareness]").dispatch("click");
  assert.ok(mainEl.querySelector(".qw-awareness-panel"));
  assert.equal(root.querySelector('[data-qw-card="st-relay"]'), cardBeforeAw, "Opening awareness panel must not rebuild station cards");

  window.CompanionModelsPage.unmount();
});

test("Dual-unit toggle switches custom currency display in-place, persists preference, and renders active subscription sub-line", async () => {
  const h = quotaHarness();
  const payload = sampleQuotaPayload({
    summary: {
      display_currency: "CNY",
      display_symbol: "¥",
      usd_cny_rate: 7.2,
      total_stations: 1,
      ok_count: 1,
      low_count: 0,
      critical_count: 0,
      error_count: 0,
      fiat_remaining: 0,
      fiat_remaining_including_custom: 63.61,
      custom_converted_remaining: 63.61,
      custom_converted_count: 1,
      cny_remaining: 0,
      usd_remaining: 0,
      cny_station_count: 0,
      usd_station_count: 0,
      non_fiat_station_count: 1,
      health_by_id: { "st-cookie": "ok" },
      converted_remaining_by_id: { "st-cookie": 63.61 },
    },
    stations: [
      {
        id: "st-cookie",
        name: "饼干中转站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://cookie.example.com",
        enabled: true,
        participate_in_awareness: true,
        low_threshold: 10,
        critical_threshold: 2,
        has_token: true,
        has_proxy: false,
        fiat_currency: "CNY",
        fiat_per_base_unit: 0.1,
        display_unit_mode: "native",
      },
    ],
    snapshots: {
      "st-cookie": {
        station_id: "st-cookie",
        ok: true,
        remaining: 636.06,
        total: 1000,
        used: 363.94,
        display_type: "CREDIT",
        symbol: "🍪",
        fiat_currency: "CNY",
        fiat_symbol: "¥",
        fiat_per_base_unit: 0.1,
        fiat_remaining: 63.61,
        fiat_total: 100.0,
        fiat_used: 36.39,
        fiat_last_used_cost: 0.15,
        last_used_model: "claude-sonnet-4",
        last_used_cost: 1.5,
        last_used_at: "2026-11-25T06:00:00+08:00",
        subscriptions: [
          { title: "月卡 Plus", remaining: 4180, total: 5000, fiat_remaining: 418, active: true },
          { title: "周卡", remaining: 820, total: 1000, fiat_remaining: 82, active: true },
        ],
        checked_at: "2026-11-25T06:10:00+08:00",
      },
    },
    awareness: { mode: "primary", primary_station_id: "st-cookie", target_currency: "CNY" },
  });

  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(payload);
  await flush();

  assert.match(h.root.innerHTML, /qw-balance-value[^>]*>636\.06<\/span>[\s\S]*?qw-balance-unit">🍪<\/span>/);
  assert.match(h.root.innerHTML, /≈ ¥63\.61 · \$8\.83/);
  assert.match(h.root.innerHTML, /data-qw-set-unit="st-cookie" data-qw-unit="native"/);
  assert.match(h.root.innerHTML, /data-qw-set-unit="st-cookie" data-qw-unit="cny"/);
  assert.match(h.root.innerHTML, /data-qw-set-unit="st-cookie" data-qw-unit="usd"/);
  assert.match(h.root.innerHTML, /qw-sub-strip/);
  assert.match(h.root.innerHTML, /订阅余量[\s\S]*?5,000 🍪 ≈ ¥500\.00/);
  assert.match(h.root.innerHTML, /2 个套餐/);
  assert.match(h.root.innerHTML, /含折合共 ¥63\.61/);

  // Switch unit mode native -> cny -> usd via lightweight display-unit endpoint
  h.root.click("[data-qw-set-unit]", { qwSetUnit: "st-cookie", qwUnit: "cny" });
  await flush();

  assert.match(h.root.innerHTML, /qw-balance-value[^>]*>¥63\.61<\/span>/);
  assert.match(h.root.innerHTML, /原值 636\.06 🍪 · ≈ \$8\.83/);
  const saveReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/stations/st-cookie/display-unit");
  assert.ok(saveReq, "Unit switch should silently persist via POST /quota/stations/<id>/display-unit");
  assert.equal(saveReq.values.display_unit_mode, "cny");
  saveReq.resolve({ saved: true, station_id: "st-cookie", display_unit_mode: "cny", edit_token: "tok-v2" });
  await flush();

  // Switch to USD -> updates balance, subline, subscriptions, and last-use cost together!
  h.root.click("[data-qw-set-unit]", { qwSetUnit: "st-cookie", qwUnit: "usd" });
  await flush();
  assert.match(h.root.innerHTML, /qw-balance-value[^>]*>\$8\.83<\/span>/);
  assert.match(h.root.innerHTML, /原值 636\.06 🍪 · ≈ ¥63\.61（汇率 7\.20）/);
  const saveUsdReq = h.requests.filter(r => r.method === "POST" && r.route === "model/quota/stations/st-cookie/display-unit").pop();
  assert.equal(saveUsdReq.values.display_unit_mode, "usd");

  // Hero total balance card also supports in-place [ ¥ | $ ] switch!
  h.root.click("[data-qw-hero-currency]", { qwHeroCurrency: "USD" });
  await flush();
  assert.match(h.root.innerHTML, /折合总余额（USD）/);
  assert.match(h.root.innerHTML, /含折合共 \$8\.83/);

  h.page.unmount();
});

test("Primary station KPI, 1-click set primary, focusQuota(awareness), and 5+2 models tabs polish work together", async () => {
  const h = quotaHarness();
  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(sampleQuotaPayload());
  await flush();

  const html = h.root.innerHTML;
  // Keep the five configuration tabs and two operations tabs in their groups.
  assert.match(html, /class="model-tabs-wrap"/);
  assert.match(html, /class="model-tabs-group is-primary"/);
  assert.match(html, /class="model-tabs-group is-ops"/);

  // Hero KPI #4 and primary card badge + 1-click set primary button
  assert.match(html, /主站 · DeepSeek 官方/);
  assert.match(html, /★ 主站/);
  assert.match(html, /data-qw-set-primary="st-relay"/);
  assert.match(html, /设为主站/);

  // 1-click set primary on st-relay
  h.root.click("[data-qw-set-primary]", { qwSetPrimary: "st-relay" });
  await flush();
  const awReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/awareness");
  assert.ok(awReq, "Clicking 设为主站 should POST model/quota/awareness");
  assert.equal(awReq.values.awareness.mode, "primary");
  assert.equal(awReq.values.awareness.primary_station_id, "st-relay");
  assert.ok(awReq.values.awareness.participating_station_ids.includes("st-relay"));
  awReq.resolve(sampleQuotaPayload({
    edit_token: "tok-v2",
    awareness: { mode: "primary", primary_station_id: "st-relay", target_currency: "CNY" },
  }));
  await flush();
  assert.match(h.root.innerHTML, /主站 · 主力中转站/);

  // Deep-link focusQuota("awareness") opens the awareness policy panel
  h.page.focusQuota("awareness");
  await flush();
  assert.match(h.root.innerHTML, /qw-awareness-panel/);
  assert.match(h.root.innerHTML, /data-qw-aw-field="primary_station_id"/);

  // Switch to search tab with deepseek_provider_id bound -> renders compact green .c-dot instead of wide text pill
  h.root.click("[data-model-tab]", { modelTab: "search" });
  await flush();
  const searchReq = h.requests.find(r => r.method === "GET" && r.route === "model/search");
  if (searchReq) {
    searchReq.resolve({ deepseek_provider_id: "ds_official", providers: [] });
    await flush();
    assert.match(h.root.innerHTML, /data-model-tab="search"[\s\S]*?<span class="c-dot" title="已绑定"/);
  }

  h.page.unmount();
});

test("Polish: openAwareness honors reduced motion, resize listener cleans up on unmount, and toggleUnitMode serializes rapid clicks", async () => {
  const h = quotaHarness();
  h.document.documentElement.dataset.motion = "off";
  const payload = sampleQuotaPayload({
    edit_token: "tok-u1",
    stations: [
      {
        id: "st-cookie",
        name: "饼干站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://cookie.example.com",
        enabled: true,
        participate_in_awareness: true,
        has_token: true,
        has_proxy: false,
        fiat_currency: "CNY",
        fiat_per_base_unit: 0.1,
        display_unit_mode: "native",
      },
    ],
    snapshots: {
      "st-cookie": {
        station_id: "st-cookie",
        ok: true,
        remaining: 100,
        display_type: "CREDIT",
        symbol: "🍪",
        fiat_currency: "CNY",
        fiat_symbol: "¥",
        fiat_per_base_unit: 0.1,
        fiat_remaining: 10.0,
        checked_at: "2026-11-25T08:00:00+08:00",
      },
    },
    awareness: { mode: "primary", primary_station_id: "st-cookie", target_currency: "CNY" },
  });

  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  assert.equal(h.winHandlers.get("resize")?.size, 1, "mount should register one window resize listener");

  h.requests.find(r => r.route === "model/quota").resolve(payload);
  await flush();

  // 1) openAwareness respects reduced motion -> scrollIntoView({ behavior: "auto" })
  h.page.focusQuota("awareness");
  await flush();
  assert.equal(h.scrollCalls.length, 1);
  assert.equal(h.scrollCalls[0].opts.behavior, "auto");

  // 2) Rapid clicks on setStationUnitMode: native -> cny -> usd -> ONLY 1 in-flight POST at a time,
  //    then serializes 2nd POST cleanly via /quota/stations/<id>/display-unit!
  h.root.click("[data-qw-set-unit]", { qwSetUnit: "st-cookie", qwUnit: "cny" });
  h.root.click("[data-qw-set-unit]", { qwSetUnit: "st-cookie", qwUnit: "usd" });
  await flush();
  const posts1 = h.requests.filter(r => r.method === "POST" && r.route === "model/quota/stations/st-cookie/display-unit");
  assert.equal(posts1.length, 1, "Rapid clicks must not fire concurrent POSTs");
  assert.equal(posts1[0].values.display_unit_mode, "cny");

  // Resolve 1st POST -> queued 2nd switch ("usd") fires automatically
  posts1[0].resolve({ saved: true, station_id: "st-cookie", display_unit_mode: "cny", edit_token: "tok-u2" });
  await flush();
  const posts2 = h.requests.filter(r => r.method === "POST" && r.route === "model/quota/stations/st-cookie/display-unit");
  assert.equal(posts2.length, 2, "Queued second switch should flush after first POST finishes");
  assert.equal(posts2[1].values.display_unit_mode, "usd");
  posts2[1].resolve({ saved: true, station_id: "st-cookie", display_unit_mode: "usd", edit_token: "tok-u3" });
  await flush();
  assert.match(h.root.innerHTML, /qw-balance-value[^>]*>\$1\.39<\/span>/);

  // 2b) Cross-page companion:balance-unit-change event updates station card immediately
  h.winHandlers.get("companion:balance-unit-change")?.forEach(fn => fn({
    type: "companion:balance-unit-change",
    detail: { scopeKey: "station:st-cookie", stationId: "st-cookie", unit: "native", source: "maintenance" },
  }));
  assert.match(h.root.innerHTML, /qw-balance-value[^>]*>100<\/span>/);

  // 3) Unmount removes window resize and unit-sync listeners cleanly
  h.page.unmount();
  assert.equal(h.winHandlers.get("resize")?.size || 0, 0, "unmount must remove window resize listener");
  assert.equal(h.winHandlers.get("companion:balance-unit-change")?.size || 0, 0, "unmount must remove unit-sync listener");
});

test("Logo cache never poisons on available:false, clears backoff on manual refresh, uses localStorage L2 cache, and schedules 2.5s bg sync", async () => {
  const h = quotaHarness();
  const payload = sampleQuotaPayload({ background_refresh_scheduled: true });
  h.page.mount(h.root, { initialTab: "quota" });
  await flush();

  h.requests.find(r => r.method === "GET" && r.route === "model/quota").resolve(payload);
  await flush();
  await flush();

  // 1) background_refresh_scheduled=true schedules a 2500ms silent follow-up sync
  const bgTimer = h.timers.find(t => !t.cleared && t.ms === 2500);
  assert.ok(bgTimer, "background_refresh_scheduled should schedule a 2.5s silent follow-up GET /quota");

  // 2) First /quota/icon returns available:false -> MUST NOT poison iconCache
  const iconReq1 = h.requests.find(r => r.method === "GET" && r.route === "model/quota/icon" && r.params?.id === "st-ds");
  assert.ok(iconReq1);
  iconReq1.resolve({ available: false, data_url: "" });
  // Station with ok:true and empty logo_version (st-relay) also triggers bounded on-demand /quota/icon
  const relayOnDemand = h.requests.find(r => r.method === "GET" && r.route === "model/quota/icon" && r.params?.id === "st-relay");
  assert.ok(relayOnDemand, "Station with ok:true and empty logo_version should attempt bounded on-demand icon hydration");
  assert.equal(relayOnDemand.params.v, undefined);
  relayOnDemand.resolve({ available: false, data_url: "" });
  await flush();
  assert.doesNotMatch(h.root.innerHTML, /data:image\/png;base64,/);

  // Manual refresh clears backoff and retries /quota/icon for the SAME logo_version!
  h.root.click("[data-qw-refresh-all]");
  await flush();
  const refReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/refresh");
  assert.ok(refReq);
  refReq.resolve(sampleQuotaPayload({ background_refresh_scheduled: false }));
  await flush();
  await flush();

  const dsIconReqs = h.requests.filter(r => r.method === "GET" && r.route === "model/quota/icon" && r.params?.id === "st-ds");
  assert.equal(dsIconReqs.length, 2, "Manual refresh must clear icon backoff and retry icon fetch without poisoning");
  const pngDataUrl = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==";
  // Server returns a newer version ("v2-ds") than snapshot's stale "v1-ds": L2 localStorage MUST persist "v2-ds" (never overwritten back to "v1-ds")!
  dsIconReqs[1].resolve({ available: true, version: "v2-ds", data_url: pngDataUrl });
  await flush();
  assert.match(h.root.innerHTML, /data:image\/png;base64,iVBORw0KGgoAAAANSUhEUg==/);

  // 3) Logo is persisted in localStorage L2 cache under companion-qw-logo.v1:st-ds with actualVer="v2-ds"
  const storedRaw = h.localStore.getItem("companion-qw-logo.v1:st-ds");
  assert.ok(storedRaw, "Verified logo should be written to localStorage L2 cache");
  assert.equal(JSON.parse(storedRaw).v, "v2-ds", "localStorage L2 cache must retain server actualVer without being overwritten by stale snapshot version");
  assert.equal(JSON.parse(storedRaw).dataUrl, pngDataUrl);

  // 4) Fresh harness with pre-seeded localStorage renders real logo on first frame with ZERO /quota/icon requests for st-ds!
  h.page.unmount();
  const h2 = quotaHarness();
  h2.localStore.setItem("companion-qw-logo.v1:st-ds", storedRaw);
  h2.page.mount(h2.root, { initialTab: "quota" });
  await flush();
  const p2 = sampleQuotaPayload();
  p2.snapshots["st-ds"].logo_version = "v2-ds";
  h2.requests.find(r => r.method === "GET" && r.route === "model/quota").resolve(p2);
  await flush();
  assert.match(h2.root.innerHTML, /data:image\/png;base64,iVBORw0KGgoAAAANSUhEUg==/, "First frame should render L2 cached logo immediately");
  assert.equal(
    h2.requests.filter(r => r.route === "model/quota/icon" && r.params?.id === "st-ds").length,
    0,
    "L2 localStorage cache hit should skip redundant /quota/icon network call"
  );
  h2.page.unmount();
});

test("Wallet ledger row, 1-click inline threshold editor, universal multi-station subscription progress bars, and wallet edit modal UX", async () => {
  const h = quotaHarness();
  const future12d = new Date(Date.now() + (12 * 86400 + 3600) * 1000).toISOString();
  const future2d = new Date(Date.now() + (2 * 86400 + 3600) * 1000).toISOString();
  const payload = sampleQuotaPayload({
    stations: [
      {
        id: "st-xy",
        name: "星渊中转站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://api.syuan.org",
        enabled: true,
        participate_in_awareness: true,
        low_threshold: null,
        critical_threshold: null,
        has_token: true,
        has_proxy: false,
        display_unit_mode: "native",
      },
      {
        id: "st-key",
        name: "单 Key 限额站",
        adapter_id: "openai_billing",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://compat.example.test",
        enabled: true,
        participate_in_awareness: false,
        low_percent: 15,
        has_token: true,
        has_proxy: false,
      },
      {
        id: "st-sub2",
        name: "Sub2API 多套餐站",
        adapter_id: "sub2api",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://sub.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
      },
    ],
    snapshots: {
      "st-xy": {
        station_id: "st-xy",
        ok: true,
        remaining: 55.73,
        used: 807.48,
        total: null,
        remaining_percent: null,
        quota_model: "wallet",
        display_type: "CNY",
        symbol: "¥",
        checked_at: "2026-11-26T09:00:00+08:00",
      },
      "st-key": {
        station_id: "st-key",
        ok: true,
        remaining: 15.8,
        used: 4.2,
        total: 20.0,
        remaining_percent: 79.0,
        quota_model: "capped",
        is_key_scoped: true,
        display_type: "USD",
        symbol: "$",
        checked_at: "2026-11-26T09:00:00+08:00",
      },
      "st-sub2": {
        station_id: "st-sub2",
        ok: true,
        remaining: 25.0,
        quota_model: "wallet",
        display_type: "USD",
        symbol: "$",
        subscriptions: [
          { name: "月度主力包", remaining: 15.0, used: 5.0, total: 20.0, remaining_percent: 75.0, display_type: "USD", symbol: "$", expires_at: future12d, status: "active" },
          { name: "夜间流量包", remaining: 3.0, used: 27.0, total: 30.0, remaining_percent: 10.0, display_type: "USD", symbol: "$", expires_at: future2d, status: "low" },
          { name: "备用体验包", remaining: 2.0, used: 8.0, total: 10.0, remaining_percent: 20.0, display_type: "USD", symbol: "$", expires_at: future12d, status: "active" },
        ],
        checked_at: "2026-11-26T09:00:00+08:00",
      },
    },
    summary: {
      ...sampleQuotaPayload().summary,
      total_stations: 3,
      ok_count: 3,
      low_count: 0,
      critical_count: 0,
      error_count: 0,
      health_by_id: { "st-xy": "normal", "st-key": "normal", "st-sub2": "normal" },
      quota_model_by_id: { "st-xy": "wallet", "st-key": "capped", "st-sub2": "wallet" },
      effective_thresholds_by_id: {
        "st-xy": { quota_model: "wallet", source: "default", unit: "CNY", symbol: "¥", low: 10, critical: 3, fiat_currency: "CNY", fiat_symbol: "¥", fiat_per_native: 1, cny_low: 10, cny_critical: 3, usd_low: 1.39, usd_critical: 0.42 },
        "st-key": { quota_model: "capped", source: "none", unit: "USD", symbol: "$", low: null, critical: null, fiat_currency: "USD", fiat_symbol: "$", fiat_per_native: 1, low_percent: 15 },
        "st-sub2": { quota_model: "wallet", source: "default", unit: "USD", symbol: "$", low: 2, critical: 0.5, fiat_currency: "USD", fiat_symbol: "$", fiat_per_native: 1, cny_low: 14.4, cny_critical: 3.6, usd_low: 2, usd_critical: 0.5 },
      },
    },
  });

  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(payload);
  await flush();

  // 1) Wallet station renders crisp ledger reference row (NO fake progress bar / 总额 / 剩 %)
  const xyCardHtml = h.root.innerHTML.split('data-qw-card="st-xy"')[1].split('data-qw-card="st-key"')[0];
  assert.match(xyCardHtml, /¥55\.73/);
  assert.match(xyCardHtml, /累计消费 ¥807\.48/);
  assert.match(xyCardHtml, /data-qw-threshold-open="st-xy"[^>]*>预警线 ¥10</);
  assert.doesNotMatch(xyCardHtml, /qw-progress-track/, "Wallet card must not render misleading progress bar");
  assert.doesNotMatch(xyCardHtml, /总额/, "Wallet card must not fabricate total");

  // 2) Capped key-scoped station keeps real progress bar with Key 已用 / 限额 / 剩 79.0%
  const keyCardHtml = h.root.innerHTML.split('data-qw-card="st-key"')[1].split('data-qw-card="st-sub2"')[0];
  assert.match(keyCardHtml, /qw-progress-track/);
  assert.match(keyCardHtml, /Key 已用 \$4\.20/);
  assert.match(keyCardHtml, /限额 \$20\.00 · 剩 79\.0%/);

  // 3) Universal subscriptions panel on Sub2API defaults to a compact collapsible summary strip (aria-expanded="false", inert drawer, weighted 33.3%, earliest expiry), and expands all 3 plans on click
  const sub2CardHtml = h.root.innerHTML.split('data-qw-card="st-sub2"')[1];
  assert.match(sub2CardHtml, /data-qw-subs-toggle="st-sub2"[^>]*aria-expanded="false"/);
  assert.match(sub2CardHtml, /data-qw-subs-drawer="st-sub2"[^>]*inert/);
  assert.match(sub2CardHtml, /class="qw-sub-count-pill">3 个套餐</);
  assert.match(sub2CardHtml, /剩 33\.3%/, "Weighted remaining percentage across 20/60 USD plans must be 33.3%");
  assert.match(sub2CardHtml, /\$20\.00 \/ \$60\.00/);
  assert.match(sub2CardHtml, /最早 2 天后到期/);
  assert.match(sub2CardHtml, /qw-subs-summary-bar/);
  assert.match(sub2CardHtml, /明细/);

  // Clicking the summary strip expands the drawer cleanly (removes inert, sets aria-expanded="true", shows all 3 plans)
  h.root.click("[data-qw-subs-toggle]", { qwSubsToggle: "st-sub2" });
  const sub2Expanded = h.root.innerHTML.split('data-qw-card="st-sub2"')[1];
  assert.match(sub2Expanded, /data-qw-subscriptions="st-sub2"[^>]*class="[^"]*is-expanded|class="[^"]*is-expanded"[^>]*data-qw-subscriptions="st-sub2"/);
  assert.match(sub2Expanded, /data-qw-subs-toggle="st-sub2"[^>]*aria-expanded="true"/);
  assert.doesNotMatch(sub2Expanded, /data-qw-subs-drawer="st-sub2"[^>]*inert/);
  assert.match(sub2Expanded, /收起/);
  const subsListAfter = sub2Expanded.split('class="qw-subs-list is-scrollable"')[1];
  assert.ok(subsListAfter, "3+ subscriptions should enable bounded scroll container class is-scrollable");
  assert.equal((subsListAfter.match(/data-qw-sub-item/g) || []).length, 3, "All 3 subscriptions should render inside expanded drawer");
  assert.match(subsListAfter, /月度主力包/);
  assert.match(subsListAfter, /剩 75\.0%/);
  assert.match(subsListAfter, /夜间流量包/);
  assert.match(subsListAfter, /剩 10\.0%/);
  assert.match(subsListAfter, /备用体验包/);
  assert.match(subsListAfter, /qw-sub-bar-track/);
  assert.match(subsListAfter, /qw-sub-expiry/);

  // Refreshing station preserves expanded state in memory (does not jump back to collapsed)
  h.root.click("[data-qw-refresh-one]", { qwRefreshOne: "st-sub2" });
  await flush();
  const refreshSub2 = h.requests.find(r => r.method === "POST" && r.route === "model/quota/refresh");
  assert.ok(refreshSub2);
  refreshSub2.resolve(payload);
  await flush();
  const sub2AfterRefresh = h.root.innerHTML.split('data-qw-card="st-sub2"')[1];
  assert.match(sub2AfterRefresh, /data-qw-subs-toggle="st-sub2"[^>]*aria-expanded="true"/, "Refresh must preserve expanded subscription drawer state");
  assert.doesNotMatch(sub2AfterRefresh, /data-qw-subs-drawer="st-sub2"[^>]*inert/);

  // Clicking again collapses cleanly
  h.root.click("[data-qw-subs-toggle]", { qwSubsToggle: "st-sub2" });
  const sub2CollapsedAgain = h.root.innerHTML.split('data-qw-card="st-sub2"')[1];
  assert.match(sub2CollapsedAgain, /data-qw-subs-toggle="st-sub2"[^>]*aria-expanded="false"/);
  assert.match(sub2CollapsedAgain, /data-qw-subs-drawer="st-sub2"[^>]*inert/);

  // 4) 1-click inline threshold editor on wallet card: click 预警线 ¥10 -> pick ¥20 preset -> save via /thresholds
  h.root.click("[data-qw-threshold-open]", { qwThresholdOpen: "st-xy" });
  assert.match(h.root.innerHTML, /data-qw-threshold-editor="st-xy"/);
  h.root.click("[data-qw-th-preset-low]", { qwThPresetLow: "20", qwThPresetCrit: "5" });
  h.root.click("[data-qw-th-save]");
  await flush();
  const thReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/stations/st-xy/thresholds");
  assert.ok(thReq, "Saving inline threshold editor must POST model/quota/stations/<id>/thresholds");
  assert.equal(thReq.values.low_threshold, 20);
  assert.equal(thReq.values.critical_threshold, 5);
  thReq.resolve({
    ...payload,
    summary: {
      ...payload.summary,
      effective_thresholds_by_id: {
        ...payload.summary.effective_thresholds_by_id,
        "st-xy": { ...payload.summary.effective_thresholds_by_id["st-xy"], source: "custom", low: 20, critical: 5, cny_low: 20, cny_critical: 5 },
      },
    },
  });
  await flush();
  assert.match(h.root.innerHTML, /预警线 ¥20/);
  assert.doesNotMatch(h.root.innerHTML, /data-qw-threshold-editor="st-xy"/);

  // 5) Edit modal for wallet station promotes threshold card and hides inapplicable low_percent; capped station shows low_percent
  h.root.click("[data-qw-edit]", { qwEdit: "st-xy" });
  assert.match(h.root.innerHTML, /data-qw-wallet-thresholds/);
  assert.match(h.root.innerHTML, /偏低预警金额/);
  assert.doesNotMatch(h.root.innerHTML, /data-qw-field="low_percent"/, "Wallet edit modal must hide inapplicable low_percent");
  h.root.click("[data-qw-close-wizard]");

  h.root.click("[data-qw-edit]", { qwEdit: "st-key" });
  assert.doesNotMatch(h.root.innerHTML, /data-qw-wallet-thresholds/);
  assert.match(h.root.innerHTML, /data-qw-field="low_percent"/, "Capped edit modal must keep low_percent");

  h.page.unmount();
});

test("Universal subscription summary aligns with fiat-station currency mode and handles mixed-currency plans safely", async () => {
  const h = quotaHarness();
  const future10d = new Date(Date.now() + 10 * 86400 * 1000).toISOString();
  const payload = sampleQuotaPayload({
    stations: [
      {
        id: "st-usd-cny",
        name: "Sub2API 美元转人民币站",
        adapter_id: "sub2api",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://sub-fx.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_unit_mode: "cny",
      },
      {
        id: "st-mixed-fiat",
        name: "跨法币多套餐站",
        adapter_id: "custom_script",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://mixed-fiat.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_unit_mode: "native",
      },
      {
        id: "st-mixed-incompat",
        name: "异构币种套餐站",
        adapter_id: "custom_script",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://mixed-incompat.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_unit_mode: "native",
      },
    ],
    snapshots: {
      "st-usd-cny": {
        station_id: "st-usd-cny",
        ok: true,
        remaining: 25.0,
        quota_model: "wallet",
        display_type: "USD",
        symbol: "$",
        subscriptions: [
          { name: "主力包", remaining: 15.0, used: 5.0, total: 20.0, remaining_percent: 75.0, display_type: "USD", symbol: "$", expires_at: future10d, status: "active" },
          { name: "加餐包", remaining: 5.0, used: 5.0, total: 10.0, remaining_percent: 50.0, display_type: "USD", symbol: "$", expires_at: future10d, status: "active" },
        ],
        checked_at: "2026-11-26T09:00:00+08:00",
      },
      "st-mixed-fiat": {
        station_id: "st-mixed-fiat",
        ok: true,
        remaining: 10.0,
        quota_model: "wallet",
        display_type: "USD",
        symbol: "$",
        subscriptions: [
          { name: "美元包", remaining: 10.0, used: 0.0, total: 10.0, remaining_percent: 100.0, display_type: "USD", symbol: "$", status: "active" },
          { name: "人民币包", remaining: 20.0, used: 0.0, total: 20.0, remaining_percent: 100.0, display_type: "CNY", symbol: "¥", status: "active" },
        ],
        checked_at: "2026-11-26T09:00:00+08:00",
      },
      "st-mixed-incompat": {
        station_id: "st-mixed-incompat",
        ok: true,
        remaining: 10.0,
        quota_model: "wallet",
        display_type: "USD",
        symbol: "$",
        subscriptions: [
          { name: "美元包", remaining: 10.0, used: 0.0, total: 10.0, remaining_percent: 100.0, display_type: "USD", symbol: "$", status: "active" },
          { name: "Token 包", remaining: 50000, used: 50000, total: 100000, remaining_percent: 50.0, display_type: "TOKENS", symbol: "tokens", status: "active" },
        ],
        checked_at: "2026-11-26T09:00:00+08:00",
      },
    },
    summary: {
      ...sampleQuotaPayload().summary,
      display_currency: "CNY",
      display_symbol: "¥",
      usd_cny_rate: 7.2,
      total_stations: 3,
      ok_count: 3,
      low_count: 0,
      critical_count: 0,
      error_count: 0,
      health_by_id: { "st-usd-cny": "normal", "st-mixed-fiat": "normal", "st-mixed-incompat": "normal" },
      quota_model_by_id: { "st-usd-cny": "wallet", "st-mixed-fiat": "wallet", "st-mixed-incompat": "wallet" },
    },
  });

  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(payload);
  await flush();

  // 1) USD station switched to cny converts BOTH header total ($20 -> ¥144.00) and child bars ($15/$20 -> ¥108.00/¥144.00)
  const usdCnyCard = h.root.innerHTML.split('data-qw-card="st-usd-cny"')[1].split('data-qw-card="st-mixed-fiat"')[0];
  assert.match(usdCnyCard, /class="qw-subs-head[^"]*"[\s\S]*?<strong class="qw-num">¥144\.00<\/strong>/);
  assert.match(usdCnyCard, /¥144\.00 \/ ¥216\.00/);
  assert.match(usdCnyCard, /剩 66\.7%/);
  assert.match(usdCnyCard, /剩余 ¥108\.00 \/ ¥144\.00/);
  assert.match(usdCnyCard, /剩余 ¥36\.00 \/ ¥72\.00/);
  assert.doesNotMatch(usdCnyCard, /class="qw-subs-head[^"]*"[\s\S]*?\$20\.00/);

  // 2) Mixed USD + CNY subscriptions follow the active USD view (10 + 20/7.2).
  const mixedFiatCard = h.root.innerHTML.split('data-qw-card="st-mixed-fiat"')[1].split('data-qw-card="st-mixed-incompat"')[0];
  assert.match(mixedFiatCard, /class="qw-subs-head[^"]*"[\s\S]*?<strong class="qw-num">折合 \$12\.78<\/strong>/);
  assert.match(mixedFiatCard, /剩余 \$2\.78 \/ \$2\.78/);

  // 3) Incompatible USD + TOKENS subscriptions show 多币种 instead of adding 10 + 50000
  const mixedIncompatCard = h.root.innerHTML.split('data-qw-card="st-mixed-incompat"')[1];
  assert.match(mixedIncompatCard, /class="qw-subs-head[^"]*"[\s\S]*?<strong class="qw-num">多币种<\/strong>/);
  assert.doesNotMatch(mixedIncompatCard, /50,010/);

  h.page.unmount();
});

test("Compact subscription strip degrades gracefully for uncapped/no-expiry plans and folds credit rate caption inline without extra line", async () => {
  const h = quotaHarness();
  const payload = sampleQuotaPayload({
    stations: [
      {
        id: "st-uncapped",
        name: "无限额套餐站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://uncapped.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_unit_mode: "fiat",
        fiat_currency: "CNY",
        fiat_per_base_unit: 1.0,
      },
    ],
    snapshots: {
      "st-uncapped": {
        station_id: "st-uncapped",
        ok: true,
        remaining: 732.98,
        used: 3150.0,
        quota_model: "wallet",
        display_type: "CREDIT",
        symbol: "🍪",
        custom_exchange_rate: 10,
        site_recharge_price: 1.0,
        inferred_fiat_currency: "CNY",
        fiat_remaining: 73.30,
        fiat_used: 315.0,
        subscriptions: [
          { name: "无限量畅享包", remaining: 500, total: null, fiat_remaining: 50.0, display_type: "CREDIT", symbol: "🍪", fiat_currency: "CNY", status: "active" },
        ],
        checked_at: "2026-11-26T09:00:00+08:00",
      },
    },
    summary: {
      ...sampleQuotaPayload().summary,
      total_stations: 1,
      ok_count: 1,
      low_count: 0,
      critical_count: 0,
      error_count: 0,
      health_by_id: { "st-uncapped": "normal" },
      quota_model_by_id: { "st-uncapped": "wallet" },
    },
  });

  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(payload);
  await flush();

  const card = h.root.innerHTML.split('data-qw-card="st-uncapped"')[1];
  // 1) Credit rate caption folds inline next to conversion text and omits redundant standalone .qw-extra-line
  assert.match(card, /class="qw-balance-rate qw-num"[^>]*>· 10 🍪 = ¥1<\/span>/);
  assert.doesNotMatch(card, /class="qw-extra-line"/, "Rate caption must fold inline rather than burning an extra vertical row");

  // 2) Single non-generic plan shows plan name in pill; uncapped/no-expiry omits progress bar & shows clean fallback without dangling dots
  assert.match(card, /class="qw-sub-count-pill">无限量畅享包</);
  assert.doesNotMatch(card, /qw-subs-summary-bar/, "Uncapped-only subscriptions must not render a fake summary progress bar");
  assert.match(card, /不限上限套餐/);
  assert.doesNotMatch(card, /qw-subs-dot/, "Single metadata fragment must never emit a dangling separator dot");

  h.page.unmount();
});

test("Dual-bar subscription cards render rolling windows prominently, highlight exhausted windows with reset countdown + collapsed alert badge, and sync currency toggle", async () => {
  const h = quotaHarness();
  const in38h = new Date(Date.now() + 38 * 3600 * 1000).toISOString();
  const in4d = new Date(Date.now() + 4 * 86400 * 1000).toISOString();
  const in14d = new Date(Date.now() + 14 * 86400 * 1000).toISOString();
  const in25d = new Date(Date.now() + 25 * 86400 * 1000).toISOString();

  const payload = sampleQuotaPayload({
    stations: [
      {
        id: "st-cookie-win",
        name: "饼干周期站",
        adapter_id: "newapi_user_id",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://cookie-win.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_unit_mode: "native",
      },
      {
        id: "st-star-win",
        name: "月度会员站",
        adapter_id: "newapi_user_id",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://star-win.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_unit_mode: "native",
      },
      {
        id: "st-total-empty",
        name: "总包耗尽站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://empty-plan.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_unit_mode: "native",
      },
    ],
    snapshots: {
      "st-cookie-win": {
        station_id: "st-cookie-win",
        ok: true,
        remaining: 500,
        used: 200,
        quota_model: "wallet",
        display_type: "CREDIT",
        symbol: "🍪",
        custom_exchange_rate: 10,
        site_recharge_price: 1.0,
        inferred_fiat_currency: "CNY",
        fiat_remaining: 50.0,
        fiat_used: 20.0,
        subscriptions: [
          {
            name: "Pro",
            remaining: 1200,
            used: 1200,
            total: 2400,
            remaining_percent: 50.0,
            display_type: "CREDIT",
            symbol: "🍪",
            fiat_currency: "CNY",
            fiat_remaining: 120.0,
            fiat_total: 240.0,
            expires_at: in25d,
            status: "active",
            window_exhausted: false,
            windows: [
              {
                label: "每7天额度",
                used: 150,
                total: 600,
                remaining: 450,
                percent: 75.0,
                remaining_percent: 75.0,
                used_percent: 25.0,
                reset_at: in4d,
                exhausted: false,
                fiat_used: 15.0,
                fiat_total: 60.0,
                fiat_remaining: 45.0,
              },
            ],
          },
          {
            name: "Max",
            remaining: 800,
            used: 2200,
            total: 3000,
            remaining_percent: 26.7,
            display_type: "CREDIT",
            symbol: "🍪",
            fiat_currency: "CNY",
            fiat_remaining: 80.0,
            fiat_total: 300.0,
            expires_at: in25d,
            status: "window_exhausted",
            window_exhausted: true,
            windows: [
              {
                label: "每7天额度",
                used: 605,
                total: 600,
                remaining: 0,
                percent: 0.0,
                remaining_percent: 0.0,
                used_percent: 100.0,
                reset_at: in38h,
                exhausted: true,
                fiat_used: 60.5,
                fiat_total: 60.0,
                fiat_remaining: 0.0,
              },
            ],
          },
        ],
        checked_at: "2026-11-30T03:00:00+08:00",
      },
      "st-star-win": {
        station_id: "st-star-win",
        ok: true,
        remaining: 18.0,
        used: 12.0,
        quota_model: "wallet",
        display_type: "CREDIT",
        symbol: "◆",
        custom_exchange_rate: 1,
        site_recharge_price: 1.0,
        inferred_fiat_currency: "CNY",
        fiat_remaining: 18.0,
        fiat_used: 12.0,
        subscriptions_stale: true,
        subscriptions_error: "订阅接口请求超时，已沿用上次缓存",
        subscriptions: [
          {
            name: "会员·星耀",
            remaining: 25.0,
            used: 5.0,
            total: 30.0,
            remaining_percent: 83.3,
            display_type: "CREDIT",
            symbol: "◆",
            fiat_currency: "CNY",
            fiat_remaining: 25.0,
            fiat_total: 30.0,
            expires_at: in25d,
            status: "active",
            window_exhausted: false,
            windows: [
              {
                label: "月额度",
                used: 5.0,
                total: 20.0,
                remaining: 15.0,
                percent: 75.0,
                remaining_percent: 75.0,
                used_percent: 25.0,
                reset_at: in14d,
                exhausted: false,
                fiat_used: 5.0,
                fiat_total: 20.0,
                fiat_remaining: 15.0,
              },
            ],
          },
        ],
        checked_at: "2026-11-30T03:00:00+08:00",
      },
      "st-total-empty": {
        station_id: "st-total-empty",
        ok: true,
        remaining: 12.0,
        quota_model: "wallet",
        display_type: "CNY",
        symbol: "¥",
        subscriptions: [
          {
            name: "体验包",
            remaining: 0,
            used: 100,
            total: 100,
            remaining_percent: 0,
            display_type: "CNY",
            symbol: "¥",
            expires_at: in14d,
            status: "exhausted",
          },
        ],
        checked_at: "2026-11-30T03:00:00+08:00",
      },
    },
    summary: {
      ...sampleQuotaPayload().summary,
      total_stations: 3,
      ok_count: 3,
      low_count: 0,
      critical_count: 0,
      error_count: 0,
      health_by_id: { "st-cookie-win": "normal", "st-star-win": "normal", "st-total-empty": "normal" },
      quota_model_by_id: { "st-cookie-win": "wallet", "st-star-win": "wallet", "st-total-empty": "wallet" },
    },
  });

  h.page.mount(h.root, { initialTab: "quota" });
  await flush();
  h.requests.find(r => r.route === "model/quota").resolve(payload);
  await flush();

  // 1) Multi-plan rolling window card: collapsed header shows alert badge + reset countdown
  const cookieCardCollapsed = h.root.innerHTML.split('data-qw-card="st-cookie-win"')[1].split('data-qw-card="st-star-win"')[0];
  assert.match(cookieCardCollapsed, /qw-sub-strip qw-subs-panel has-window-alert/);
  assert.match(cookieCardCollapsed, /data-qw-subs-alert>1 项周期已用尽</);
  assert.match(cookieCardCollapsed, /Max 每7天额度 .*重置/);

  // Expand drawer -> rolling windows render prominently BEFORE total section, with exhausted pill & striped bar
  h.root.click("[data-qw-subs-toggle]", { qwSubsToggle: "st-cookie-win" });
  const cookieCardExpanded = h.root.innerHTML.split('data-qw-card="st-cookie-win"')[1].split('data-qw-card="st-star-win"')[0];
  assert.match(cookieCardExpanded, /qw-sub-item has-windows is-alert/);
  assert.match(cookieCardExpanded, /暂不可用/);
  assert.match(cookieCardExpanded, /data-qw-sub-exhausted>已用尽</);
  assert.match(cookieCardExpanded, /已用 100%/);
  assert.match(cookieCardExpanded, /qw-sub-bar-track is-exhausted/);
  assert.match(cookieCardExpanded, /qw-sub-bar-fill is-exhausted/);
  assert.match(cookieCardExpanded, /等待周期重置/);
  assert.match(cookieCardExpanded, /⏱ .*重置/);
  assert.match(cookieCardExpanded, /每7天额度/);
  assert.match(cookieCardExpanded, /剩余 450 🍪 \/ 600 🍪/);
  assert.match(cookieCardExpanded, /总额度/);
  assert.match(cookieCardExpanded, /剩余 800 🍪 \/ 3,000 🍪/);
  // Verify dual-bar hierarchy: rolling window section renders strictly above total section
  const firstWindowIdx = cookieCardExpanded.indexOf("data-qw-sub-windows");
  const firstTotalIdx = cookieCardExpanded.indexOf("data-qw-sub-total");
  assert.ok(firstWindowIdx > 0 && firstTotalIdx > firstWindowIdx, "Periodic rolling window must render prominently above total quota");

  // Switching station currency toggle 🍪 -> ¥ updates BOTH window metrics and total metrics in sync!
  h.root.click("[data-qw-set-unit]", { qwSetUnit: "st-cookie-win", qwUnit: "cny" });
  await flush();
  const unitReq = h.requests.find(r => r.method === "POST" && r.route === "model/quota/stations/st-cookie-win/display-unit");
  assert.ok(unitReq);
  unitReq.resolve({ saved: true, station_id: "st-cookie-win", display_unit_mode: "cny", edit_token: "tok-win-2" });
  await flush();
  const cookieCardCny = h.root.innerHTML.split('data-qw-card="st-cookie-win"')[1].split('data-qw-card="st-star-win"')[0];
  assert.match(cookieCardCny, /剩余 ¥45\.00 \/ ¥60\.00/, "Rolling window remaining/total should switch to ¥");
  assert.match(cookieCardCny, /已用 ¥60\.50 \/ ¥60\.00/, "Exhausted window overshoot should switch to ¥");
  assert.match(cookieCardCny, /剩余 ¥80\.00 \/ ¥300\.00/, "Secondary total section should switch to ¥");

  // 2) Single monthly membership card shows real plan name, monthly window summary, and non-destructive stale cache hint
  const starCard = h.root.innerHTML.split('data-qw-card="st-star-win"')[1].split('data-qw-card="st-total-empty"')[0];
  assert.match(starCard, /class="qw-sub-count-pill">会员·星耀</);
  assert.doesNotMatch(starCard, /data-qw-subs-alert/);
  assert.match(starCard, /月额度 剩 15 ◆ \/ 20 ◆/);
  assert.match(starCard, /class="is-warn" data-qw-subs-stale>沿用上次缓存（订阅暂未刷新）</);
  assert.match(starCard, /订阅接口请求超时，已沿用上次缓存/);

  // 3) Unexpired total-exhausted plan without windows renders alert badge + exhausted bar cleanly
  const emptyCard = h.root.innerHTML.split('data-qw-card="st-total-empty"')[1];
  assert.match(emptyCard, /data-qw-subs-alert>1 项套餐已用尽</);
  assert.match(emptyCard, /qw-sub-bar-track is-exhausted/);
  assert.match(emptyCard, /data-qw-sub-exhausted>已用尽</);

  h.page.unmount();
});

test("Live DOM: Edit modal 3-part newcomer-friendly conversion card replaces jargon, updates preview in place with zero focus loss, and collapses protocol overrides", async () => {
  const { document } = createMiniDom();
  const localStore = makeStorage();
  const sessionStore = makeStorage();
  const requests = [];
  const window = {
    document,
    location: { href: "http://127.0.0.1:6185/" },
    addEventListener() {},
    removeEventListener() {},
    CompanionProduct: {
      hosted: () => true,
      role: () => ({ model_api: "/astrbot_plugin_private_companion/model" }),
      identity: () => ({ installation_id: "inst", operator_id: "operator" }),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({ then: resolve => resolve(window.AstrBotPluginPage) }),
    },
    AstrBotPluginPage: {
      apiGet: (route, params) => new Promise((resolve, reject) => requests.push({ method: "GET", route, params, resolve, reject })),
      apiPost: (route, values) => new Promise((resolve, reject) => requests.push({ method: "POST", route, values, resolve, reject })),
    },
    localStorage: localStore,
    sessionStorage: sessionStore,
    crypto: { randomUUID: () => "op-" + requests.length },
    lucide: { createIcons() {} },
    matchMedia: () => ({ matches: false }),
  };
  const baseGlobals = {
    window, document, localStorage: localStore, sessionStorage: sessionStore,
    Intl, Date, Math, Number, String, Array, Object, Map, Set, JSON, Promise, URL,
    setTimeout: () => 1, clearTimeout: () => {},
    setInterval: () => 1, clearInterval: () => {},
    requestAnimationFrame: cb => cb(),
    matchMedia: window.matchMedia,
    crypto: window.crypto, AbortController,
  };
  vm.runInNewContext(workbenchSource, { ...baseGlobals });
  vm.runInNewContext(pricingSource, { ...baseGlobals });
  vm.runInNewContext(currencySource, { ...baseGlobals });
  vm.runInNewContext(quotaSource, { ...baseGlobals });
  vm.runInNewContext(modelsSource, { ...baseGlobals });

  const root = document.createElement("div");
  document.body.appendChild(root);

  const customAdapters = [
    {
      id: "newapi",
      name: "NewAPI / OneAPI 兼容站",
      short_name: "NewAPI / OneAPI",
      summary: "支持自动识别站内币种与订阅套餐",
      auth_guide: "填写系统访问令牌即可。",
      capabilities: { supports_one_time_login: true, supports_provider_reuse: false, requires_user_id: false, is_script: false },
      fields: [
        { name: "auth_token", label: "系统访问令牌", kind: "secret", required: true, group: "primary", placeholder: "输入令牌", hint: "" },
        {
          name: "display_type",
          label: "强制指定站内币种（一般留空）",
          kind: "select",
          required: false,
          group: "advanced",
          default: "",
          options: [
            { value: "", label: "自动识别（推荐）" },
            { value: "USD", label: "美元 ($)" },
            { value: "CNY", label: "人民币 (¥)" },
            { value: "CREDIT", label: "自定义单位 / 积分" },
          ],
          hint: "仅当站点未返回 /api/status 时使用",
        },
        {
          name: "quota_per_unit",
          label: "原始 quota 除数覆写（一般留空）",
          kind: "number",
          required: false,
          group: "advanced",
          default: "",
          placeholder: "500000",
          hint: "默认由站点 /api/status 自动读取",
        },
      ],
    },
  ];

  const payload = sampleQuotaPayload({
    adapters: customAdapters,
    stations: [
      {
        id: "st-star-custom",
        name: "钻石积分站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://star.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_type: "",
        quota_per_unit: 0,
        fiat_currency: "",
        fiat_per_base_unit: null,
        interval_sec: 300,
      },
      {
        id: "st-cny-pure",
        name: "人民币直充站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://cny.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_type: "",
        quota_per_unit: 0,
        fiat_currency: "",
        fiat_per_base_unit: null,
        interval_sec: 300,
      },
      {
        id: "st-cookie-saved",
        name: "八折饼干站",
        adapter_id: "newapi",
        source_mode: "manual",
        astrbot_provider_id: "",
        base_url: "https://cookie-disc.example.test",
        enabled: true,
        participate_in_awareness: false,
        has_token: true,
        has_proxy: false,
        display_type: "",
        quota_per_unit: 0,
        fiat_currency: "CNY",
        fiat_per_base_unit: 0.8,
        interval_sec: 300,
      },
    ],
    snapshots: {
      "st-star-custom": {
        station_id: "st-star-custom",
        ok: true,
        remaining: 32.5,
        used: 10.0,
        quota_model: "wallet",
        display_type: "CREDIT",
        symbol: "◆",
        quota_per_unit: 500000,
        custom_exchange_rate: 1,
        site_recharge_price: 1.0,
        inferred_fiat_currency: "CNY",
        fiat_remaining: 32.5,
        checked_at: "2026-11-30T03:00:00+08:00",
      },
      "st-cny-pure": {
        station_id: "st-cny-pure",
        ok: true,
        remaining: 88.0,
        used: 12.0,
        quota_model: "wallet",
        display_type: "CNY",
        symbol: "¥",
        quota_per_unit: 500000,
        checked_at: "2026-11-30T03:00:00+08:00",
      },
      "st-cookie-saved": {
        station_id: "st-cookie-saved",
        ok: true,
        remaining: 100.0,
        used: 50.0,
        quota_model: "wallet",
        display_type: "CREDIT",
        symbol: "🍪",
        quota_per_unit: 500000,
        custom_exchange_rate: 10,
        site_recharge_price: 1.0,
        inferred_fiat_currency: "CNY",
        fiat_remaining: 8.0,
        checked_at: "2026-11-30T03:00:00+08:00",
      },
    },
    summary: {
      ...sampleQuotaPayload().summary,
      usd_cny_rate: 7.2,
      total_stations: 3,
      ok_count: 3,
      low_count: 0,
      critical_count: 0,
      error_count: 0,
      health_by_id: { "st-star-custom": "normal", "st-cny-pure": "normal", "st-cookie-saved": "normal" },
      quota_model_by_id: { "st-star-custom": "wallet", "st-cny-pure": "wallet", "st-cookie-saved": "wallet" },
    },
  });

  window.CompanionModelsPage.mount(root, { initialTab: "quota" });
  await flush();
  requests.find(r => r.method === "GET" && r.route === "model/quota").resolve(payload);
  await flush();

  const modalHost = root.querySelector("[data-qw-modal-host]");

  // 1) Open edit modal for CUSTOM (CREDIT) station: check 3-part layout, zero jargon, collapsed protocol override
  root.querySelector('[data-qw-edit="st-star-custom"]').dispatch("click");
  const modalRef = modalHost.querySelector(".qw-modal");
  assert.ok(modalRef);
  const modalHtml = modalRef.querySelector("[data-qw-step-content]").innerHTML;
  assertNoNestedLabels(modalHtml, "Item 11 edit modal");
  assert.doesNotMatch(modalHtml, /每单位额度换算|每 1 基准单位折合法币|自定义币种折算法币/, "Confusing legacy conversion jargon must be completely removed");
  assert.match(modalHtml, /已自动识别：站内单位 ◆ · 默认 1 ◆ = ¥1/);
  assert.match(modalHtml, /1 元人民币 = 多少站内单位（◆）/);
  assert.match(modalHtml, /充值折扣（可选）/);
  assert.match(modalHtml, /站内 100 ◆ → 折合 <strong>¥100\.00<\/strong>/);
  assert.match(modalHtml, /当前余额 32\.5 ◆ → 卡片将显示 <strong>¥32\.50<\/strong>/);

  // Nested protocol override <details> must be collapsed by default and house display_type & quota_per_unit
  const protoDetails = modalRef.querySelector("[data-qw-protocol-override-details]");
  assert.ok(protoDetails, "Nested protocol override disclosure must exist");
  assert.equal(protoDetails.getAttribute("open"), null, "Protocol override must be collapsed by default");
  assert.equal(protoDetails.open, false, "Protocol override open flag must be false by default");
  assert.ok(protoDetails.querySelector('[data-qw-field="display_type"]'));
  assert.ok(protoDetails.querySelector('[data-qw-field="quota_per_unit"]'));

  // Typing in conv_units_per_fiat & conv_discount updates preview IN PLACE with ZERO modal rebuild & ZERO focus loss
  const unitsInput = modalRef.querySelector('[data-qw-conv-input="conv_units_per_fiat"]');
  const discInput = modalRef.querySelector('[data-qw-conv-input="conv_discount"]');
  assert.ok(unitsInput && discInput);
  unitsInput.focus();
  unitsInput.value = "10";
  unitsInput.dispatch("input");
  assert.equal(modalHost.querySelector(".qw-modal"), modalRef, "Modal must not rebuild on conversion input");
  assert.equal(modalRef.querySelector('[data-qw-conv-input="conv_units_per_fiat"]'), unitsInput, "Input node must persist");
  assert.equal(document.activeElement, unitsInput, "Focus must remain on units input while live preview updates");
  assert.match(modalRef.querySelector("[data-qw-conv-preview]").innerHTML, /站内 100 ◆ → 折合 <strong>¥10\.00<\/strong>/);
  assert.match(modalRef.querySelector("[data-qw-conv-preview]").innerHTML, /卡片将显示 <strong>¥3\.25<\/strong>/);

  discInput.focus();
  discInput.value = "0.8";
  discInput.dispatch("input");
  assert.equal(document.activeElement, discInput);
  assert.match(modalRef.querySelector("[data-qw-conv-preview]").innerHTML, /站内 100 ◆ → 折合 <strong>¥8\.00<\/strong>.*已按 8 折 计/);

  // Save verifies exact computed fiat_per_base_unit = (1 / 10) * 0.8 = 0.08
  modalRef.querySelector("[data-qw-save-station]").dispatch("click");
  await flush();
  const saveStarReq = requests.filter(r => r.method === "POST" && r.route === "model/quota/stations").pop();
  assert.ok(saveStarReq);
  assert.equal(saveStarReq.values.station.fiat_per_base_unit, 0.08);
  saveStarReq.resolve(payload);
  await flush();

  // 2) Switch fiat currency to USD without units: never falsely applies RMB site_price rate as USD; reset button restores auto
  root.querySelector('[data-qw-edit="st-star-custom"]').dispatch("click");
  const modalRef2 = modalHost.querySelector(".qw-modal");
  modalRef2.querySelector('[data-qw-fiat-cur="USD"]').dispatch("click");
  assert.match(modalRef2.querySelector("[data-qw-conv-units-label]").textContent, /1 美元 = 多少站内单位（◆）/);
  assert.match(modalRef2.querySelector("[data-qw-conv-preview]").innerHTML, /已选美元 \(\$\) 结算.*1 美元 = 多少站内单位/);
  assert.doesNotMatch(modalRef2.querySelector("[data-qw-conv-preview]").innerHTML, /\$100\.00/, "Must not misapply RMB rate to USD");
  modalRef2.querySelector("[data-qw-conv-reset]").dispatch("click");
  assert.match(modalRef2.querySelector("[data-qw-conv-preview]").innerHTML, /站内 100 ◆ → 折合 <strong>¥100\.00<\/strong>/);
  modalRef2.querySelector("[data-qw-close-wizard]").dispatch("click");

  // 3) Pure CNY station hides redundant conversion inputs and pairs interval_sec + proxy_url cleanly in 2-col grid
  root.querySelector('[data-qw-edit="st-cny-pure"]').dispatch("click");
  const modalCny = modalHost.querySelector(".qw-modal");
  assert.match(modalCny.querySelector("[data-qw-step-content]").innerHTML, /已自动识别：站内直接以 人民币 \(¥\) 计价 · 默认无需换算/);
  assert.equal(modalCny.querySelector("[data-qw-conv-controls]"), null, "Pure CNY site should hide redundant conversion inputs");
  const advDetails = modalCny.querySelector("[data-qw-advanced-details]");
  const pairedGrid = advDetails.querySelector(".qw-field-grid");
  assert.ok(pairedGrid.querySelector('[data-qw-field="interval_sec"]'));
  assert.ok(pairedGrid.querySelector('[data-qw-field="proxy_url"]'), "Wallet advanced grid should pair interval_sec and proxy_url with no orphan cell");
  modalCny.querySelector("[data-qw-close-wizard]").dispatch("click");

  // 4) Pre-existing saved 8-折 discount (fiat_per_base_unit=0.8 on 10 🍪 = ¥1 site) initializes cleanly and round-trips losslessly
  root.querySelector('[data-qw-edit="st-cookie-saved"]').dispatch("click");
  const modalSaved = modalHost.querySelector(".qw-modal");
  assert.equal(modalSaved.querySelector('[data-qw-conv-input="conv_discount"]').value, "0.8");
  assert.match(modalSaved.querySelector("[data-qw-step-content]").innerHTML, /站内 100 🍪 → 折合 <strong>¥8\.00<\/strong>/);
  modalSaved.querySelector("[data-qw-save-station]").dispatch("click");
  await flush();
  const saveCookieReq = requests.filter(r => r.method === "POST" && r.route === "model/quota/stations").pop();
  assert.equal(saveCookieReq.values.station.fiat_per_base_unit, 0.8);
  assert.equal(saveCookieReq.values.station.fiat_currency, "CNY");
  saveCookieReq.resolve(payload);
  await flush();

  window.CompanionModelsPage.unmount();
});
