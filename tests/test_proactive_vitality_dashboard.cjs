"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function loadHomeSidebar() {
  const src = readPage("home-sidebar.js");
  const sandbox = { window: {}, Intl, Date, Math, Number, String, Array, Object, Set, Map, JSON };
  vm.runInNewContext(src, sandbox);
  return sandbox.window.CompanionHomeSidebar;
}

test("CompanionHomeSidebar.renderVitality renders 5 health metrics, reservoirs, recent log, and degrades cleanly when empty", () => {
  const sidebar = loadHomeSidebar();
  assert.equal(typeof sidebar.renderVitality, "function");

  // 1. Populated healthy state
  const healthyHtml = sidebar.renderVitality({
    vitality: {
      available: true,
      has_samples: true,
      window_days: 7,
      sample_count: 18,
      metrics: {
        delivery_rate: 0.83,
        self_abandon_rate: 0.11,
        judge_block_rate: 0.06,
        short_message_ratio: 0.67,
        schedule_anchor_repeat_rate: 0.09,
        afterglow_active_count: 2,
        voice_attach_rate: 0.28,
      },
      period_reservoirs: [
        { label: "早间", remaining: 1, capacity: 2, active: false },
        { label: "午后", remaining: 2, capacity: 2, active: true },
        { label: "晚间", remaining: 1, capacity: 1, active: false },
      ],
      cooldown: { remaining_seconds: 240 },
      afterglow: { stage: "轻唤等待" },
      recent_events: [
        { outcome: "sent", reason: "想起刚才聊到的曲子，轻问一句", at_label: "15:10" },
        { outcome: "self_abandoned", reason: "刚聊完不久，自然留白", at_label: "13:45" },
      ],
    },
  });
  assert.match(healthyHtml, /生命力自然/);
  assert.match(healthyHtml, /83%/);
  assert.match(healthyHtml, /9%/);
  assert.match(healthyHtml, /67%/);
  assert.match(healthyHtml, /自弃 11% · 拦截 6%/);
  assert.match(healthyHtml, /2 组 · 语音 28%/);
  assert.match(healthyHtml, /午后<\/span><b>2\/2<\/b>/);
  assert.match(healthyHtml, /冷却：4分钟/);
  assert.match(healthyHtml, /最近 2 条触发与跳过轨迹/);
  assert.ok(!healthyHtml.includes("undefined") && !healthyHtml.includes("NaN"));

  // 2. Warning tone when schedule anchor repetition > 20%
  const warnHtml = sidebar.renderVitality({
    vitality: {
      has_samples: true,
      sample_count: 10,
      metrics: { delivery_rate: 0.45, schedule_anchor_repeat_rate: 0.41 },
    },
  });
  assert.match(warnHtml, /节律偏机械/);
  assert.match(warnHtml, /data-tone="warn"/);

  // 3. Graceful empty-state fallback when endpoint unmounted / unavailable
  const emptyHtml = sidebar.renderVitality({ vitality: { available: false, has_samples: false } });
  assert.match(emptyHtml, /data-vitality-state="empty"/);
  assert.match(emptyHtml, /等待采集/);
  assert.ok(!emptyHtml.includes("undefined") && !emptyHtml.includes("NaN"));

  // 4. Strict [0.0, 1.0] ratio contract (0.01 = 1%, 1.0 = 100%, no >1 heuristic ambiguity)
  const ratioHtml = sidebar.renderVitality({
    vitality: {
      has_samples: true,
      sample_count: 5,
      metrics: { delivery_rate: 1.0, schedule_anchor_repeat_rate: 0.01 },
    },
  });
  assert.match(ratioHtml, />100%</);
  assert.match(ratioHtml, />1%</);
  assert.match(ratioHtml, /生命力自然/);

  // 5. outcomeLabel falls back cleanly to ev.kind as well as ev.outcome/status
  const kindHtml = sidebar.renderVitality({
    vitality: {
      has_samples: true,
      sample_count: 2,
      metrics: { delivery_rate: 0.5 },
      recent_events: [
        { kind: "delivered", summary: "已送达条目" },
        { outcome: "judge_blocked", summary: "拦截条目" },
      ],
    },
  });
  assert.match(kindHtml, />已发送</);
  assert.match(kindHtml, />拦截</);
});

test("Playwright Chromium: Proactive Vitality Dashboard has 0px overflow (1440/390/360), >=44px mobile touch targets, and WCAG AA across all 6 themes", { skip: !chromium }, async () => {
  const sidebar = loadHomeSidebar();
  const tokensCss = readPage("tokens.css");
  const homeCss = readPage("home.css");
  const lucideSrc = fs.readFileSync(path.join(PAGE_DIR, "assets", "lucide.min.js"), "utf8");
  const cardMarkup = sidebar.renderVitality({
    vitality: {
      has_samples: true,
      window_days: 7,
      sample_count: 24,
      metrics: {
        delivery_rate: 0.79,
        self_abandon_rate: 0.13,
        judge_block_rate: 0.08,
        short_message_ratio: 0.64,
        schedule_anchor_repeat_rate: 0.12,
        afterglow_active_count: 3,
        voice_attach_rate: 0.31,
      },
      period_reservoirs: [
        { label: "早间", remaining: 1, capacity: 2, active: false },
        { label: "午后", remaining: 2, capacity: 2, active: true },
        { label: "晚间", remaining: 1, capacity: 1, active: false },
      ],
      cooldown: { remaining_seconds: 185 },
      afterglow: { stage: "柔声轻唤" },
      recent_events: [
        { outcome: "sent", reason: "雨声有点大，突然想起你刚才说出门忘带伞了", at_label: "16:05" },
        { outcome: "blocked", reason: "当前正在专注工作租约期内，延后打扰", at_label: "14:30" },
      ],
    },
  });

  const buildHtml = theme => `<!doctype html><html lang="zh-CN" data-theme="${theme}"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>${tokensCss}\n${homeCss}\nbody{margin:0;padding:16px;background:var(--t-canvas);color:var(--t-text);font-family:var(--font-sans,system-ui);}</style>
    </head><body>
      <aside style="max-width:340px;width:100%;box-sizing:border-box;">
        <section class="home-band home-side-band home-vitality-band">
          <header class="home-band-head"><h2>主动生命力</h2><button type="button" class="text-button home-side-action">主动设置</button></header>
          ${cardMarkup}
        </section>
      </aside>
      <script>${lucideSrc}</script>
      <script>window.lucide?.createIcons?.({attrs:{"aria-hidden":"true"}});</script>
    </body></html>`;

  const browser = await chromium.launch({ headless: true });
  try {
    // Viewport & mobile touch target verification (desktop 1440x900 + mobile 390x844 + compact 360x800)
    for (const vp of [{ width: 1440, height: 900 }, { width: 390, height: 844 }, { width: 360, height: 800 }]) {
      const page = await browser.newPage({ viewport: vp });
      await page.setContent(buildHtml("courtyard"), { waitUntil: "load" });
      const m = await page.evaluate(() => {
        const log = document.querySelector(".home-vitality-log");
        if (log) log.open = true;
        const refreshRect = document.querySelector(".home-vitality-refresh").getBoundingClientRect();
        const summaryRect = document.querySelector(".home-vitality-log-head").getBoundingClientRect();
        const overflowX = document.documentElement.scrollWidth - window.innerWidth;
        const cardRect = document.querySelector(".home-vitality-card").getBoundingClientRect();
        return {
          overflowX,
          refreshW: Math.round(refreshRect.width),
          refreshH: Math.round(refreshRect.height),
          summaryH: Math.round(summaryRect.height),
          cardRight: Math.round(cardRect.right),
        };
      });
      assert.ok(m.overflowX <= 0, `expected 0px horizontal overflow at ${vp.width}x${vp.height}, got ${m.overflowX}px`);
      assert.ok(m.cardRight <= vp.width, `card overflows viewport width at ${vp.width}px`);
      if (vp.width <= 760) {
        assert.ok(m.refreshW >= 44 && m.refreshH >= 44, `mobile refresh touch target must be >=44px, got ${m.refreshW}x${m.refreshH}`);
        assert.ok(m.summaryH >= 44, `mobile log toggle touch target must be >=44px, got ${m.summaryH}px`);
      }
      await page.close();
    }

    // All 6 themes WCAG AA contrast verification on primary KPI value vs KPI card surface
    const themes = ["courtyard", "dawn", "dusk", "night", "walnut", "contrast"];
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    for (const theme of themes) {
      await page.setContent(buildHtml(theme), { waitUntil: "load" });
      const ratio = await page.evaluate(() => {
        const parseRgb = str => (str.match(/\d+(?:\.\d+)?/g) || [0, 0, 0]).slice(0, 3).map(Number);
        const lum = ([r, g, b]) => {
          const f = v => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); };
          return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
        };
        const kpi = document.querySelector(".home-vitality-kpi");
        const val = document.querySelector(".home-vitality-kpi-value");
        const fg = parseRgb(getComputedStyle(val).color);
        const bg = parseRgb(getComputedStyle(kpi).backgroundColor);
        const l1 = Math.max(lum(fg), lum(bg)), l2 = Math.min(lum(fg), lum(bg));
        return (l1 + 0.05) / (l2 + 0.05);
      });
      assert.ok(ratio >= 4.5, `theme ${theme} KPI contrast ratio must meet WCAG AA >= 4.5:1, got ${ratio.toFixed(2)}:1`);
    }
    await page.close();
  } finally {
    await browser.close();
  }
});

test("product-page.js auto-fetches /page/proactive-vitality on cold connect(), applySelection(), and refreshDirectoryAfterMapping()", async () => {
  const productSrc = readPage("product-page.js");
  // Verify exact call sites inside connect, applySelection, and refreshDirectoryAfterMapping
  const connectSlice = productSrc.slice(
    productSrc.indexOf("async function connect("),
    productSrc.indexOf("async function refreshDirectoryAfterMapping("),
  );
  const remapSlice = productSrc.slice(
    productSrc.indexOf("async function refreshDirectoryAfterMapping("),
    productSrc.indexOf("function workspaceApi("),
  );
  const selectSlice = productSrc.slice(
    productSrc.indexOf("async function applySelection("),
    productSrc.indexOf("function choose("),
  );
  assert.match(connectSlice, /refreshProactiveVitality\(\{quiet:\s*false\}\)/, "connect() must auto-fetch proactive vitality");
  assert.match(remapSlice, /refreshProactiveVitality\(\{quiet:\s*false\}\)/, "refreshDirectoryAfterMapping() must auto-fetch proactive vitality");
  assert.match(selectSlice, /refreshProactiveVitality\(\{quiet:\s*false\}\)/, "applySelection() must auto-fetch proactive vitality");

  // Runtime VM verification: boot CompanionProduct.connect() -> switch target -> assert GET page/proactive-vitality fires automatically
  const vitalityCalls = [];
  const bridge = {
    pluginId: "astrbot_plugin_private_companion",
    ready: async () => ({ pluginName: "astrbot_plugin_private_companion", theme: "light" }),
    apiGet: async (route, params) => {
      if (route === "page/targets") {
        return {
          status: "ok",
          data: {
            installation_id: "inst-1",
            targets: [
              {
                target_id: "t1", bot_id: "b1", scope_kind: "private", label: "小雨",
                roles: [{ role_id: "r1", label: "千夏", state_api: "/astrbot_plugin_private_companion/state", life_api: "/astrbot_plugin_private_companion/life", memory_api: "/astrbot_plugin_private_companion/memory", growth_api: "/astrbot_plugin_private_companion/growth", config_api: "/astrbot_plugin_private_companion/config" }],
              },
              {
                target_id: "t2", bot_id: "b1", scope_kind: "private", label: "阿明",
                roles: [{ role_id: "r1", label: "千夏", state_api: "/astrbot_plugin_private_companion/state", life_api: "/astrbot_plugin_private_companion/life", memory_api: "/astrbot_plugin_private_companion/memory", growth_api: "/astrbot_plugin_private_companion/growth", config_api: "/astrbot_plugin_private_companion/config" }],
              },
            ],
            accounts: [],
            personas: [],
          },
        };
      }
      if (route === "page/proactive-vitality") {
        vitalityCalls.push({ ...(params || {}) });
        return {
          status: "ok",
          data: {
            available: true,
            has_samples: true,
            window_days: 7,
            sample_count: 9,
            metrics: { delivery_rate: 0.89 },
            recent_events: [],
          },
        };
      }
      if (route === "page/browser-preferences") return { status: "ok", data: { preferences: null } };
      if (route === "page/extension-cards") return { status: "ok", data: { cards: [] } };
      if (route === "integration/manifest") return { status: "ok", data: { integrations: [] } };
      return { status: "ok", data: {} };
    },
    apiPost: async () => ({ status: "ok", data: {} }),
    getContext: () => ({ theme: "light", pluginId: "astrbot_plugin_private_companion" }),
    onContextChange: () => () => {},
  };
  const noopEl = {
    innerHTML: "", textContent: "", dataset: {}, classList: { add() {}, remove() {}, toggle() {} },
    addEventListener() {}, removeEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; },
    setAttribute() {}, getAttribute() { return ""; }, style: {},
  };
  const doc = {
    documentElement: { dataset: {}, style: {}, setAttribute() {}, getAttribute() { return ""; } },
    body: noopEl,
    hidden: false,
    cookie: "",
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent() {},
  };
  const sandbox = {
    window: {
      AstrBotPluginPage: bridge,
      __ASTRBOT_PLUGIN_BRIDGE__: bridge,
      location: { search: "", hash: "", href: "http://localhost/" },
      addEventListener() {},
      removeEventListener() {},
      matchMedia: () => ({ matches: false, addEventListener() {} }),
      localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
      sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
      parent: null,
      postMessage() {},
      CustomEvent: function CustomEvent(t, d) { this.type = t; this.detail = d?.detail; },
      dispatchEvent() {},
      CompanionHomeSidebar: loadHomeSidebar(),
    },
    document: doc,
    location: { search: "", hash: "", href: "http://localhost/" },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    navigator: { language: "zh-CN" },
    URLSearchParams,
    CustomEvent: function CustomEvent(t, d) { this.type = t; this.detail = d?.detail; },
    setTimeout,
    clearTimeout,
    setInterval: () => 0,
    clearInterval() {},
    queueMicrotask,
    Promise,
    Date,
    Math,
    JSON,
    Number,
    String,
    Array,
    Object,
    Map,
    Set,
    console,
  };
  sandbox.window.window = sandbox.window;
  sandbox.window.document = doc;
  vm.runInNewContext(productSrc, sandbox);
  const product = sandbox.window.CompanionProduct;
  assert.ok(product, "CompanionProduct must initialize");

  await product.connect(() => {});
  await new Promise(r => setTimeout(r, 40));
  assert.ok(vitalityCalls.length >= 1, `cold connect() must auto-fetch page/proactive-vitality, got ${vitalityCalls.length}`);
  assert.equal(vitalityCalls[0].role_id, "r1");
  assert.equal(product.proactiveVitality()?.sample_count, 9);

  // Switch selection to t2 -> must auto-fetch vitality for t2 without clicking manual refresh
  const okSwitch = await product.choose("t2", "r1");
  assert.equal(okSwitch, true);
  await new Promise(r => setTimeout(r, 40));
  assert.ok(vitalityCalls.some(c => c.target_id === "t2"), "applySelection() must auto-fetch page/proactive-vitality for new target");

  // Mapping refresh -> must auto-fetch vitality again
  const beforeRemap = vitalityCalls.length;
  await product.refreshDirectory();
  await new Promise(r => setTimeout(r, 40));
  assert.ok(vitalityCalls.length > beforeRemap, "refreshDirectoryAfterMapping() must auto-fetch page/proactive-vitality");
});
