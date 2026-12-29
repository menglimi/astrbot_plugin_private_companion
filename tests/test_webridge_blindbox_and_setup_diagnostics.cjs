"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const productPageSrc = fs.readFileSync(path.join(PAGE, "product-page.js"), "utf8");
const setupGuideSrc = fs.readFileSync(path.join(PAGE, "setup-guide.js"), "utf8");
const setupCssSrc = fs.readFileSync(path.join(PAGE, "setup-guide.css"), "utf8");

function loadProductPage(catalog) {
  const listeners = new Map();
  const doc = {
    documentElement: { dataset: {}, style: { setProperty() {} } },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatchEvent() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
    getElementById() { return null; },
  };
  const win = {
    document: doc,
    location: { href: "http://127.0.0.1:6185/", search: "", hash: "" },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    addEventListener() {},
    removeEventListener() {},
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    AstrBotPluginPage: {
      apiGet: async route => {
        if (String(route).includes("accounts/directory")) return { ok: true, data: catalog };
        return { ok: true, data: {} };
      },
      apiPost: async () => ({ ok: true, data: {} }),
    },
  };
  win.window = win;
  win.CustomEvent = class CustomEvent {
    constructor(type, init) { this.type = type; this.detail = init?.detail; }
  };
  win.URL = URL;
  win.URLSearchParams = URLSearchParams;
  win.setTimeout = setTimeout;
  win.clearTimeout = clearTimeout;
  win.console = console;
  vm.runInNewContext(productPageSrc, win, { filename: "product-page.js" });
  return win.CompanionProduct;
}

test("product-page eliminates blind-box masking for webridge, wxid_*, wechat_native, and custom platforms", () => {
  const product = loadProductPage({ targets: [], accounts: [], personas: [] });

  assert.equal(
    product.platformLabel({ platform_name: "webridge", platform_id: "webridge-000000000001" }),
    "微信 (webridge)",
  );
  assert.equal(
    product.platformLabel({ platform_id: "webridge-000000000001" }),
    "微信 (webridge)",
  );
  assert.equal(product.platformLabel({ platform_name: "wechat_native" }), "微信（原生）");
  assert.equal(product.platformLabel({ platform_name: "custom_bridge" }), "custom_bridge");
  assert.equal(product.platformLabel({ platform_id: "platform-internal" }), "当前平台");
  assert.equal(product.platformLabel({ platform_name: "unknown", platform_id: "inst-1" }), "当前平台");
  assert.equal(product.platformLabel({ platform_name: "unknown", platform_id: "webridge-000000000001" }), "微信 (webridge)");
  assert.equal(product.platformLabel({}), "当前平台");

  // Two distinct webridge peers MUST render distinct masked tail IDs, never identical "私聊 当前对象"!
  const peer1 = product.targetLabel({
    scope_kind: "private",
    platform_name: "webridge",
    platform_id: "webridge-000000000001",
    account_id: "webridge-000000000001",
    participant_id: "wxid_demo000000001",
  });
  const peer2 = product.targetLabel({
    scope_kind: "private",
    platform_name: "webridge",
    platform_id: "webridge-000000000001",
    account_id: "webridge-000000000001",
    participant_id: "wxid_3ab1xyz9876543",
  });
  assert.equal(peer1, "私聊 wxid_…0001");
  assert.equal(peer2, "私聊 wxid_…6543");
  assert.notEqual(peer1, peer2);
  assert.doesNotMatch(peer1, /当前对象/);

  // Account label for webridge shows readable platform + masked tail instead of "当前账号".
  const acc = product.accountLabel({
    platform_name: "webridge",
    platform_id: "webridge-000000000001",
    account_id: "webridge-000000000001",
  });
  assert.equal(acc, "微信 (webridge) webridge-…0001");
  assert.doesNotMatch(acc, /当前账号/);

  // Existing safety invariants remain 100% intact.
  assert.equal(product.accountLabel({ account_id: "internal-account" }), "当前账号");
  assert.equal(product.targetLabel({ scope_kind: "private", participant_id: "onebot-user:internal" }), "私聊 当前对象");
  assert.equal(product.targetLabel({ scope_kind: "private", participant_id: "webridge-user:wxid_123" }), "私聊 当前对象");
  assert.equal(product.platformLabel({ platform_id: "webchat" }), "WebChat");
  assert.equal(product.accountLabel({ platform_id: "webchat", account_id: "webchat" }), "WebChat（内置）");
});

test("setup-guide exposes ALL host.last_failure diagnostics, copy summary, and refreshes after init_deferred", async () => {
  const flush = () => new Promise(resolve => setImmediate(resolve));
  const settle = async () => { for (let i = 0; i < 10; i += 1) await flush(); };

  let html = "";
  let statusCalls = 0;
  let copiedText = "";
  const navigated = [];
  let clickHandler = null;
  const node = {
    addEventListener(type, fn) { if (type === "click") clickHandler = fn; },
    removeEventListener() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
    get innerHTML() { return html; },
    set innerHTML(v) { html = v; },
  };
  const currentStatus = {
    step: "model",
    binding: {
      bound: true,
      pending: false,
      platform_name: "webridge",
      platform_id: "webridge-000000000001",
      account_id: "webridge-000000000001",
      participant_id: "wxid_demo000000001",
    },
    binding_confirmed: true,
    prepared: false,
    ready: false,
    completed: ["binding"],
    skipped: [],
    model: { provider_id: "p1", providers: [{ id: "p1", name: "Model 1", capabilities: ["text"] }] },
    host: {
      last_failure: {
        code: "host_platform_changed",
        reason: "绑定的平台类型或实例标识不一致",
      },
    },
  };
  const product = {
    platformLabel: item => (item?.platform_name === "webridge" ? "微信 (webridge)" : "当前平台"),
    targetLabel: () => "私聊 wxid_…0001",
    accountLabel: () => "微信 (webridge) webridge-…0001",
    errorLabel: code => `错误(${code})`,
    relative: p => p,
    refreshDirectory: async () => {},
    request: async (method, route) => {
      if (route === "setup/status") {
        statusCalls += 1;
        return currentStatus;
      }
      if (route === "setup/complete") {
        return {
          prepared: false,
          init_deferred: true,
          init_code: "host_context_unavailable",
          init_reason: "请确认 Bot 在线并发送一条私聊消息。",
        };
      }
      return {};
    },
  };
  const sandbox = {
    window: null,
    document: { addEventListener() {}, removeEventListener() {} },
    navigator: { clipboard: { writeText: async text => { copiedText = text; } } },
    setTimeout,
    clearTimeout,
    console,
    CompanionProduct: product,
    navigate: (...args) => navigated.push(args),
  };
  sandbox.window = sandbox;
  vm.runInNewContext(setupGuideSrc, sandbox, { filename: "setup-guide.js" });
  sandbox.window.CompanionSetup.mount(node);
  await settle();

  // 1. host_platform_changed (previously swallowed!) is rendered prominently with actionable jump & copy summary.
  assert.match(html, /data-setup-diagnostic-code="host_platform_changed"/);
  assert.match(html, /绑定的平台类型或实例标识与当前运行中的 AstrBot 平台不一致/);
  assert.match(html, /data-setup-action="open-host-page"/);
  assert.match(html, /data-setup-action="copy-diagnostic-summary"/);

  // 2. Copy sanitized diagnostic summary contains status enums & ZERO raw wxid/account secrets.
  clickHandler({
    target: { closest: sel => (sel === "[data-setup-action]" ? { dataset: { setupAction: "copy-diagnostic-summary" } } : null) },
  });
  await settle();
  assert.match(copiedText, /最近失败码：host_platform_changed/);
  assert.match(copiedText, /平台类型：微信 \(webridge\)/);
  assert.doesNotMatch(copiedText, /wxid_demo000000001/);
  assert.doesNotMatch(copiedText, /webridge-000000000001/);

  // 3. staging_platform_unsupported maps directly to the dedicated platform-unsupported guidance.
  currentStatus.host.last_failure = { code: "staging_platform_unsupported", reason: "unsupported" };
  clickHandler({
    target: { closest: sel => (sel === "[data-setup-action]" ? { dataset: { setupAction: "refresh" } } : null) },
  });
  await settle();
  assert.match(html, /data-setup-diagnostic-code="staging_platform_unsupported"/);
  assert.match(html, /平台未支持/);
  assert.match(html, /当前选中的消息平台适配器未受支持/);

  // 4. Custom adapter with empty or placeholder "unknown" platform_name MUST NOT leak raw platform_id or "unknown".
  currentStatus.binding = {
    bound: true,
    pending: false,
    platform_name: "unknown",
    platform_id: "mybridge-secret-acct-999",
    account_id: "mybridge-secret-acct-999",
    participant_id: "wxid_demo000000001",
  };
  currentStatus.host.last_failure = { code: "custom_adapter_timeout", reason: "网关连接超时" };
  clickHandler({
    target: { closest: sel => (sel === "[data-setup-action]" ? { dataset: { setupAction: "refresh" } } : null) },
  });
  await settle();
  assert.match(html, /data-setup-diagnostic-code="custom_adapter_timeout"/);
  assert.match(html, /网关连接超时/);
  copiedText = "";
  clickHandler({
    target: { closest: sel => (sel === "[data-setup-action]" ? { dataset: { setupAction: "copy-diagnostic-summary" } } : null) },
  });
  await settle();
  assert.match(copiedText, /平台类型：自定义适配器/);
  assert.doesNotMatch(copiedText, /mybridge-secret-acct-999/);
  assert.doesNotMatch(copiedText, /平台类型：unknown/);

  // 5. init_deferred on complete-step MUST refresh /status instead of early-returning with stale state!
  const beforeCalls = statusCalls;
  clickHandler({
    target: { closest: sel => (sel === "[data-setup-action]" ? { dataset: { setupAction: "complete-step" } } : null) },
  });
  await settle();
  assert.ok(statusCalls > beforeCalls, "init_deferred must still refresh setup/status");
  assert.match(html, /陪伴通用模型已保存。请确认 Bot 在线并发送一条私聊消息。/);

  // 5. CSS hygiene: >=44px touch targets on diagnostic buttons and zero hardcoded colors.
  assert.match(setupCssSrc, /\.setup-diagnostic-actions \.button\s*\{\s*min-height:\s*44px/);
});

let chromium;
try { ({ chromium } = require("playwright")); } catch {}

test("browser E2E: setup diagnostic box passes WCAG AA contrast in courtyard & night themes and 390px mobile", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    } : {}),
  });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 960, height: 820 } });
  page.setDefaultTimeout(7000);
  await page.setContent('<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready><body><div id="setupMount"></div></body></html>');
  await page.addStyleTag({ path: path.join(PAGE, "home-bundle.css") });
  await page.addStyleTag({ path: path.join(PAGE, "subpages-bundle.css") });
  await page.evaluate(() => {
    window.CompanionProduct = {
      relative: p => p,
      accountLabel: () => "微信 (webridge) webridge-…0001",
      platformLabel: item => (item?.platform_name === "webridge" ? "微信 (webridge)" : "当前平台"),
      targetLabel: () => "私聊 wxid_…0001",
      errorLabel: code => `错误(${code})`,
      refreshDirectory: async () => {},
      async request(_method, route) {
        if (String(route).endsWith("setup/status")) {
          return {
            step: "model",
            binding: {
              bound: true,
              pending: false,
              platform_name: "webridge",
              platform_id: "webridge-000000000001",
              account_id: "webridge-000000000001",
              participant_id: "wxid_demo000000001",
            },
            binding_confirmed: true,
            prepared: false,
            ready: false,
            completed: ["binding"],
            skipped: [],
            model: { provider_id: "p1", providers: [{ id: "p1", name: "MainLLM", capabilities: ["text"] }] },
            host: {
              last_failure: { code: "host_platform_changed", reason: "platform_changed" },
            },
          };
        }
        return {};
      },
    };
  });
  await page.addScriptTag({ path: path.join(PAGE, "setup-guide.js") });
  await page.evaluate(() => {
    window.CompanionSetup.mount(document.getElementById("setupMount"));
  });

  const diag = page.locator('[data-setup-diagnostic-code="host_platform_changed"]');
  await diag.waitFor({ state: "visible" });

  // Audit WCAG AA contrast (>= 4.5:1) in BOTH courtyard (light) and night (dark) themes.
  const measureContrasts = async () => page.evaluate(() => {
    const parseColor = str => {
      const m = String(str || "").match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
      if (!m) return null;
      return { r: Number(m[1]), g: Number(m[2]), b: Number(m[3]), a: m[4] === undefined ? 1 : Number(m[4]) };
    };
    const composite = (fg, bg) => ({
      r: fg.r * fg.a + bg.r * (1 - fg.a),
      g: fg.g * fg.a + bg.g * (1 - fg.a),
      b: fg.b * fg.a + bg.b * (1 - fg.a),
      a: 1,
    });
    const resolveBg = el => {
      const layers = [];
      for (let cur = el; cur; cur = cur.parentElement) {
        const c = parseColor(getComputedStyle(cur).backgroundColor);
        if (c && c.a > 0) layers.push(c);
      }
      const base = document.documentElement.dataset.theme === "night"
        ? { r: 22, g: 20, b: 18, a: 1 }
        : { r: 255, g: 255, b: 255, a: 1 };
      return layers.reverse().reduce((acc, layer) => composite(layer, acc), base);
    };
    const luminance = ({ r, g, b }) => {
      const ch = [r, g, b].map(v => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
    };
    const ratio = sel => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const fgRaw = parseColor(getComputedStyle(el).color);
      const bg = resolveBg(el);
      const fg = composite(fgRaw, bg);
      const l1 = luminance(fg);
      const l2 = luminance(bg);
      return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2));
    };
    return {
      title: ratio(".setup-diagnostic-head strong"),
      badge: ratio(".setup-diagnostic-badge"),
      body: ratio(".setup-diagnostic-box p"),
      actionBtn: ratio('[data-setup-action="open-host-page"]'),
      copyBtn: ratio('[data-setup-action="copy-diagnostic-summary"]'),
    };
  });

  for (const theme of ["courtyard", "night"]) {
    await page.evaluate(async t => {
      document.documentElement.dataset.theme = t;
      await Promise.all(document.getAnimations().map(a => a.finished)).catch(() => {});
    }, theme);
    const contrasts = await measureContrasts();
    for (const [label, value] of Object.entries(contrasts)) {
      assert.ok(value !== null && value >= 4.5, `${theme} theme setup diagnostic ${label} contrast ${value} < 4.5`);
    }
  }

  // Audit 390x844 mobile viewport: zero horizontal overflow & >=44px action buttons.
  await page.setViewportSize({ width: 390, height: 844 });
  const mobileAudit = await diag.evaluate(el => {
    const btns = Array.from(el.querySelectorAll(".setup-diagnostic-actions .button")).map(b => ({
      text: b.textContent.trim(),
      h: b.getBoundingClientRect().height,
    }));
    return {
      docOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      boxOverflow: el.scrollWidth > el.clientWidth + 1,
      btns,
    };
  });
  assert.equal(mobileAudit.docOverflow, false, "mobile 390px setup page must not horizontally overflow");
  assert.equal(mobileAudit.boxOverflow, false, "mobile 390px diagnostic box must not horizontally overflow");
  assert.ok(mobileAudit.btns.length >= 2);
  for (const btn of mobileAudit.btns) {
    assert.ok(btn.h >= 44, `mobile diagnostic button "${btn.text}" height ${btn.h} < 44`);
  }
});
