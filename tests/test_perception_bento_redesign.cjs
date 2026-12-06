/* 感知仪表盘编辑风 Bento 视觉升级契约测试：
 *   1. 全宽态势摘要条：零双图标杂乱、比例健康进度条、全部/实况在线/待命/待处理/未启用筛选胶囊与高亮联动；
 *   2. 01 时空 · 环境双层活态 Bento 集群：时钟/时区胶囊/无重复农历元行 + 动态天气图标 + 真实语义告警（绝非平静绿）+ 重要日期倒计时胶囊；
 *   3. 02–04 响应式双列 Bento 卡片、点击查看详情/展开整组（无内联 onclick）与选中态高亮；
 *   4. 全令牌化设计纪律（零硬编码色值、零 --font-mono、零裸 localStorage、零 AI 闪烁星标、全量 prefers-reduced-motion 与 PiP 避让兼容）。
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE, name), "utf8");
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");
const flush = () => new Promise(resolve => setImmediate(resolve));

function mountDashboard({
  condition = "多云",
  temperature = -6,
  alerts = [
    {id: "a1", title: "Kältewarnung", severity: "severe", ends_at: "2026-12-04T08:00:00Z", description: "严寒低温预警，注意保暖。"},
    {id: "a2", title: "Glättewarnung", severity: "moderate", ends_at: "2026-12-04T12:00:00Z", description: "路面结冰预警。"},
  ],
  nextUpcoming = {label: "对方生日", date_text: "3月4日", source: "私聊资料", days_until: 91, calendar: "gregorian"},
  almanac = {status: "disabled"},
} = {}) {
  const fixedNow = new Date("2026-12-03T12:10:12Z");
  class FixedDate extends Date {
    constructor(...args) { super(...(args.length ? args : [fixedNow])); }
    static now() { return fixedNow.getTime(); }
  }
  const handlers = {};
  const activations = [];
  const clockNodes = {};
  const parentNodes = {
    "#perception-detail-mihome": {hidden: true},
    "#mihomeStatusWorkspace": {innerHTML: ""},
    "#perceptionRecallWorkspace": {innerHTML: ""},
    "#perceptionInjectionWorkspace": {innerHTML: ""},
    "#perceptionBalanceSourceWorkspace": {innerHTML: "", addEventListener() {}, querySelector: () => null},
  };
  const previewPanel = {id: "perceptionSingleItemPreview", hidden: true, innerHTML: "", addEventListener() {}, querySelector: () => null};
  const statusChip = {id: "perceptionSingleItemStatus", hidden: true, innerHTML: ""};
  const buttons = [];
  const root = {
    isConnected: true,
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener(type) { delete handlers[type]; },
    querySelector(selector) {
      const m = /\[data-context-clock-(time|date|zone|lunar|tag|period|progress|dot)\]/.exec(selector);
      if (m) return clockNodes[m[1]] || (clockNodes[m[1]] = {textContent: "", hidden: false, style: {}});
      return null;
    },
    querySelectorAll(selector) {
      return selector === "[data-board-goto]" ? buttons : [];
    },
    parentElement: {querySelector: sel => parentNodes[sel] || null},
  };
  const product = {
    scopeKey: () => `bento-${condition}-${alerts.length}`,
    role: () => ({
      role_id: "role-berlin",
      model_api: "/astrbot_plugin_private_companion/model",
      perception_native_api: "/astrbot_plugin_private_companion/perception-native",
      reply_api: "reply",
    }),
    capability: () => ({integration_state: "connected", runtime_ready: true}),
    provider: () => ({integration_state: "connected", runtime_ready: true}),
    statusLabel: v => v,
    data: {state: {state: {values: {}, settings: {}}}},
    stateValues: () => null,
    selection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-berlin"}),
    roleSelection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-berlin"}),
    target: () => ({target_id: "t1", bot_id: "b1", scope_kind: "private"}),
    windowRole: () => product.role(),
    relative: v => v,
    unwrap: v => v,
    request: async (_method, route) => {
      if (route.endsWith("/runtime")) return {
        observed_at: "2026-12-03T12:08:00Z",
        weather: {
          state: "available", location: "柏林", provider: "qweather",
          condition, temperature_c: temperature, humidity_pct: 64, wind_kph: 14,
          observed_at: "2026-12-03T12:05:00Z", alerts,
        },
        screen: {state: "empty"},
        reality: {state: "ready", reason: "no_recent_snapshot"},
        camera: {state: "disabled", enabled: false},
        calendar: {
          status: "available", timezone: "Europe/Berlin", local_date: "2026-12-03",
          weekday: "星期四", local_time: "13:10",
          lunar_status: "available", lunar_date: "2026年十月廿五",
          automatic_solar_terms: {status: "disabled"},
          almanac,
        },
        other_injections: [],
      };
      if (route.endsWith("/balance")) return {
        configured: true, available: true, provider: "newapi", provider_label: "额度看板",
        currency_label: "USD", amount: "42.50", observed_at: "2026-12-03T12:00:00Z", state: "available",
      };
      if (route.endsWith("/voice")) return {
        languages: [{k: "zh-CN", n: "中文", bind: "tts-1"}],
        providers: [{id: "tts-1", model: "drama-3"}],
        catalog_state: "ready", voice_enabled: true,
      };
      if (route.endsWith("/image")) return {
        actions: [], preferred_image: {name: "NAI", enabled: true, model: "nai-diffusion-5-curated"},
      };
      if (route === "huawei-health/status") return {bound: false};
      if (route === "reply/recalls") return {enabled: true, entries: []};
      if (route.endsWith("/materials")) return {state: "ready", count: 3, items: []};
      return {
        tasks: [
          {kind: "conversation.reply", fields: {provider: {value: "p-chat"}}},
          {kind: "vision.review", fields: {provider: {value: "p-vis"}}},
        ],
        providers: [
          {id: "p-chat", model: "[AN]gemini-4-hydrogen-high"},
          {id: "p-vis", model: "vision-pro"},
        ],
      };
    },
    bridgeNow: () => ({
      apiGet: async route => route === "extensions"
        ? {extensions: {reality: {settings: {enabled: true, mihome: {enabled: false}}, management: {mihome: {tool_settings: {enable_readonly_tool: false}, devices: []}}}}}
        : route === "host-options/balance"
          ? {service_balance: {source: "plugin", source_state: "configured"}, edit_tokens: {balance: "b".repeat(64)}}
          : {settings: {}},
      apiPost: async () => ({}),
    }),
  };
  const native = {
    subscribe(cb) {
      cb({
        ready: true,
        environment: {weatherReady: true, alertsReady: true, locationName: "柏林", weatherEnabled: true, timezone: "Europe/Berlin"},
        model: {calendarEnabled: true, timezone: "Europe/Berlin"},
        contact: {
          dateCheckinEnabled: true, lookaheadDays: 7, lookahead_days: 7,
          configured_count: nextUpcoming ? 4 : 0,
          configured_items: nextUpcoming ? [nextUpcoming] : [],
          next_upcoming: nextUpcoming,
        },
        news: {ready: true, assembled: true, networkStatus: "succeeded", itemCount: 5, label: "AI 早报"},
      });
      return () => {};
    },
    refresh() {},
  };
  const document = {
    getElementById: id => id === "perceptionSingleItemPreview" ? previewPanel
      : id === "perceptionSingleItemStatus" ? statusChip : null,
  };
  const win = {
    document,
    CompanionProduct: product,
    CompanionNativePerceptionPage: native,
    CompanionPerceptionTabs: {
      activate(dest, opts) {
        activations.push({dest, opts});
        win.CompanionPerceptionOverviewPage.select(dest, opts);
        if (opts?.single && opts?.itemId) win.CompanionPerceptionOverviewPage.preview(opts.itemId);
      },
    },
  };
  const source = readPage("perception-overview.js");
  vm.runInNewContext(source, {
    window: win, document, Date: FixedDate, Intl, JSON, Number, String, Array, Object, RegExp, Set, Map,
    AbortController, setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
  });
  win.CompanionPerceptionOverviewPage.mount(root);
  const click = (selector, dataset) => handlers.click({
    target: {closest: sel => sel === selector ? {dataset} : null},
    preventDefault() {},
  });
  return {page: win.CompanionPerceptionOverviewPage, root, clockNodes, previewPanel, statusChip, activations, click};
}

test("全宽态势摘要条去除双图标杂乱、提供比例健康条与五档状态筛选胶囊联动", async () => {
  const h = mountDashboard();
  for (let i = 0; i < 6; i++) await flush();

  const html = h.root.innerHTML;
  // 1. 同步状态胶囊无双图标（● + ✓）叠加
  const syncBlock = html.match(/<span class="perception-board-sync is-ready">[\s\S]*?<\/span>/)?.[0] || "";
  assert.match(syncBlock, /perception-sync-dot/);
  assert.match(syncBlock, /真实状态已同步/);
  assert.doesNotMatch(syncBlock, /data-lucide="check"/, "同步状态胶囊不应同时堆叠实心点与对勾图标");

  // 2. 比例健康进度条
  assert.match(html, /class="perception-health-meter"/);
  assert.match(html, /class="perception-health-seg is-ready" style="width:\d+\.\d+%"/);

  // 3. 五档筛选胶囊（全部 / 实况在线 / 待命 / 待处理 / 未启用）
  for (const state of ["all", "ready", "standby", "pending", "off"]) {
    assert.match(html, new RegExp(`data-summary-state="${state}"`));
  }
  assert.match(html, /class="perception-summary-pill is-all is-active"[^>]*data-summary-state="all"/);
  assert.doesNotMatch(html, /data-filter-state=/);

  // 4. 点击「实况在线」筛选胶囊 -> 看板进入过滤高亮态 + 顶部快捷跳转条展示匹配项
  h.click("[data-summary-state]", {summaryState: "ready"});
  assert.match(h.root.innerHTML, /data-filter-state="ready"/);
  assert.match(h.root.innerHTML, /class="perception-summary-pill is-ready is-active"/);
  assert.match(h.root.innerHTML, /id="perception-channel-env-weather"[^>]*data-filter-match="true"/);
  assert.match(h.root.innerHTML, /id="perception-channel-device-camera"[^>]*data-filter-match="false"/);
  assert.match(h.root.innerHTML, /id="perception-summary-popover" class="perception-summary-popover is-ready"/);

  // 5. 点击「待处理」切换筛选 -> 待处理项高亮
  h.click("[data-summary-state]", {summaryState: "pending"});
  assert.match(h.root.innerHTML, /data-filter-state="pending"/);
  assert.match(h.root.innerHTML, /id="perception-channel-device-location"[^>]*data-filter-match="true"/);
  assert.match(h.root.innerHTML, /id="perception-channel-env-weather"[^>]*data-filter-match="false"/);

  // 6. 点击「全部」清空筛选并关闭快捷条
  h.click("[data-summary-state]", {summaryState: "all"});
  assert.doesNotMatch(h.root.innerHTML, /data-filter-state=/);
  assert.doesNotMatch(h.root.innerHTML, /id="perception-summary-popover"/);
  assert.match(h.root.innerHTML, /class="perception-summary-pill is-all is-active"/);

  h.page.unmount();
});

test("01 时空 · 环境双层活态 Bento 集群：时钟/时区胶囊、语义告警（绝非平静绿）与倒计时胶囊", async () => {
  const h = mountDashboard();
  for (let i = 0; i < 6; i++) await flush();

  const html = h.root.innerHTML;
  assert.match(html, /<ul class="perception-bento-list is-atmosphere">/);
  for (const slot of ["clock", "location", "weather", "alert", "dates"]) {
    assert.match(html, new RegExp(`class="perception-env-slot is-env-${slot}`));
    assert.match(html, new RegExp(`data-env-card="${slot}"`));
  }

  // 时钟卡：tabular 时钟 + 时区胶囊 + 24h 进度微轨 + 农历不重复出现两次
  const clockCard = html.match(/<button[^>]*id="perception-channel-env-calendar"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(clockCard, /class="perception-zone-pill" data-context-clock-zone>Europe\/Berlin</);
  assert.equal(h.clockNodes.time.textContent, "13:10:12");
  assert.match(h.clockNodes.date.textContent, /12 月 3 日 · 星期四 · 农历2026年十月廿五/);
  assert.match(h.clockNodes.progress.style.width, /^\d+\.\d+%$/);
  assert.match(h.clockNodes.dot.style.left, /^\d+\.\d+%$/);
  assert.doesNotMatch(clockCard, /<span class="perception-card-meta">农历/, "农历已在日期主行呈现，不应在副注行重复渲染");

  // 天气预警（严寒预警 Kältewarnung）：必须使用语义告警态 is-alert + is-severe，绝不使用平静绿 is-ready 徽标
  const alertCard = html.match(/<button[^>]*id="perception-channel-env-alert"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(alertCard, /data-perception-tone="alert"/);
  assert.match(alertCard, /data-alert-severity="severe"/);
  assert.match(alertCard, /class="perception-reading-badge is-alert is-severe"[^>]*>[\s\S]*?2 条预警/);
  assert.doesNotMatch(alertCard, /class="perception-reading-badge is-ready"/, "生效中的天气预警绝不能使用平静鼠尾草绿徽标");

  // 重要日期：展示精致倒计时胶囊（91 天后）
  const datesCard = html.match(/<button[^>]*id="perception-channel-env-dates"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(datesCard, /class="perception-countdown-pill">91 天后<\/span>/);
  assert.match(datesCard, /对方生日（91 天后）/);

  // 点击天气预警卡片 -> 触发单项检视并同步告警语义徽标至预览抽屉和页头
  h.click("[data-board-goto]", {
    boardGoto: "config-environment:perception-detail-place",
    boardSingle: "true",
    perceptionItem: "env-alert",
    itemTitle: "天气预警",
    boardGroup: "01 时空 · 环境",
  });
  assert.equal(h.activations.length, 1);
  assert.equal(h.activations[0].opts.itemId, "env-alert");
  assert.equal(h.activations[0].opts.single, true);
  assert.match(h.previewPanel.innerHTML, /class="perception-item-preview is-alert is-severe"/);
  assert.match(h.statusChip.innerHTML, /class="perception-reading-badge is-alert is-severe"/);

  h.page.unmount();

  // 普通级别天气预警 -> is-alert + warn 级别
  const mild = mountDashboard({
    condition: "小雪",
    temperature: -2,
    alerts: [{id: "m1", title: "大风蓝色预警", severity: "minor", ends_at: "2026-12-04T06:00:00Z"}],
  });
  for (let i = 0; i < 6; i++) await flush();
  const mildWeather = mild.root.innerHTML.match(/<button[^>]*id="perception-channel-env-weather"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(mildWeather, /data-lucide="cloud-snow"/, "下雪天应动态匹配 cloud-snow 图标");
  const mildAlert = mild.root.innerHTML.match(/<button[^>]*id="perception-channel-env-alert"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(mildAlert, /data-perception-tone="alert"/);
  assert.match(mildAlert, /data-alert-severity="warn"/);
  assert.match(mildAlert, /class="perception-reading-badge is-alert"/);
  assert.doesNotMatch(mildAlert, /is-severe/);
  mild.page.unmount();
});

test("02–04 响应式 Bento 卡片、单项检视展开整组入口（无内联 onclick）与全令牌设计纪律", () => {
  const overviewJs = readPage("perception-overview.js");
  const semanticCss = stripComments(readPage("semantic-page.css"));
  const subpagesCss = stripComments(readPage("perception-subpages.css"));
  const decisionCss = stripComments(readPage("decision-page.css"));
  const appJs = readPage("app.js");

  // 单项检视页头具备返回与展开整组快捷入口，且采用事件委托（零内联 onclick）
  assert.match(appJs, /function openPerceptionSingleGroup\(/);
  assert.match(appJs, /openSingleGroup:openPerceptionSingleGroup/);
  assert.match(appJs, /class="perception-single-back" data-perception-close-single/);
  assert.match(appJs, /class="perception-single-jump" data-perception-open-group/);
  assert.match(appJs, /if\(el\.hasAttribute\('data-perception-open-group'\)\)\{openPerceptionSingleGroup\(\);return;\}/);
  const singleHeadBlock = appJs.match(/id="perceptionSingleItemHead"[\s\S]*?id="perceptionSingleItemPreview"/)?.[0] || "";
  assert.doesNotMatch(singleHeadBlock, /\bonclick\s*=/i, "感知单项页头不得使用内联 onclick=");

  // 严禁硬编码色值、--font-mono、裸 localStorage、AI 闪烁星标
  assert.doesNotMatch(semanticCss, /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch|hwb)\(/, "semantic-page.css 不得包含硬编码色值");
  assert.doesNotMatch(subpagesCss, /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch|hwb)\(/, "perception-subpages.css 不得包含硬编码色值");
  assert.doesNotMatch(decisionCss, /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch|hwb)\(/, "decision-page.css 不得包含硬编码色值");
  assert.doesNotMatch(semanticCss + subpagesCss + decisionCss, /var\(--font-mono\b/, "不得使用未声明的 --font-mono");
  assert.doesNotMatch(overviewJs, /\blocalStorage\b/, "perception-overview.js 不得使用裸 localStorage");
  assert.doesNotMatch(overviewJs, /[✦✨]|data-lucide="sparkles"/, "感知仪表盘不得使用 AI 闪烁星标");

  // 告警样式与减少动效覆盖完整（含 :hover transform 归零及 data-motion="low"/"off"）
  assert.match(semanticCss, /\.perception-reading-badge\.is-alert\{[^}]*color:var\(--t-warn-ink\)/);
  assert.match(semanticCss, /\.perception-reading-badge\.is-alert\.is-severe\{[^}]*color:var\(--t-risk-ink\)/);
  assert.match(semanticCss, /\.perception-setting-row\[data-perception-tone="alert"\]\{[^}]*var\(--t-warn/);
  assert.match(semanticCss, /\.perception-setting-row\[data-perception-tone="alert"\]\[data-alert-severity="severe"\]\{[^}]*var\(--t-risk/);
  assert.match(semanticCss, /@media\(prefers-reduced-motion:reduce\)\{[^}]*\.perception-health-seg/);
  assert.match(semanticCss, /@media\(prefers-reduced-motion:reduce\)\{[^}]*\.perception-summary-close/);
  assert.match(semanticCss, /@media\(prefers-reduced-motion:reduce\)\{[^}]*\.perception-setting-row:hover/);
  assert.match(semanticCss, /@media\(prefers-reduced-motion:reduce\)\{[^}]*\.perception-day-fill/);
  assert.match(semanticCss, /:root\[data-motion="off"\]\s+\.perception-board-open/);
  assert.match(semanticCss, /:root\[data-motion="low"\]\s+\.perception-board-open/);

  // 零空白双排 12 列 01 集群 + 02–04 平衡零孤儿网格 + 死代码清理
  assert.match(semanticCss, /\.perception-env-slot\.is-env-clock\{grid-column:1 \/ 8;grid-row:1\}/);
  assert.match(semanticCss, /\.perception-env-slot\.is-env-weather\{grid-column:8 \/ 13;grid-row:1\}/);
  assert.match(semanticCss, /\.perception-env-slot\.is-env-location\{grid-column:1 \/ 4;grid-row:2\}/);
  assert.match(semanticCss, /\.perception-env-slot\.is-env-alert\{grid-column:4 \/ 8;grid-row:2\}/);
  assert.match(semanticCss, /\.perception-env-slot\.is-env-dates\{grid-column:8 \/ 13;grid-row:2\}/);
  assert.match(semanticCss, /\.perception-bento-list:not\(\.is-atmosphere\)\[data-bento-count="5"\]\{grid-template-columns:repeat\(6,minmax\(0,1fr\)\)\}/);
  assert.match(semanticCss, /\.perception-bento-list:not\(\.is-atmosphere\)\[data-bento-count="5"\]>li:nth-child\(-n\+3\)\{grid-column:span 2\}/);
  assert.match(semanticCss, /\.perception-bento-list:not\(\.is-atmosphere\)\[data-bento-count="5"\]>li:nth-child\(n\+4\)\{grid-column:span 3\}/);
  assert.match(semanticCss, /\.perception-setting-row\{[^}]*justify-content:flex-start;[^}]*min-height:82px/);
  assert.doesNotMatch(semanticCss, /\.perception-board-card\b/, "已淘汰的旧版 perception-board-card 死样式应被清理");
});

test("零空白编辑风升级：紧凑顶栏、时段/同频胶囊、天气与所在地微胶囊、02–04 data-bento-count", async () => {
  const h = mountDashboard();
  for (let i = 0; i < 6; i++) await flush();
  const html = h.root.innerHTML;

  // 紧凑顶栏去掉冗长双行副标题，同时保留通道计数与刷新按钮
  assert.doesNotMatch(html, /class="perception-board-sub"/);
  assert.match(html, /<b>\d+ 个感知通道 · \d+ 项实况在线<\/b>/);

  // 01 天气大读数 + 湿度/风速/来源微胶囊，01 所在地附事实时区微胶囊
  const weatherCard = html.match(/<button[^>]*id="perception-channel-env-weather"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(weatherCard, /class="perception-weather-temp">-6°C<\/span>/);
  assert.match(weatherCard, /class="perception-micro-chip">湿度 64%<\/span>/);
  assert.match(weatherCard, /class="perception-micro-chip">风速 14 km\/h<\/span>/);
  const locationCard = html.match(/<button[^>]*id="perception-channel-env-location"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(locationCard, /class="perception-micro-chip is-zone">Europe\/Berlin<\/span>/);

  // 01 时钟含 24h 日照进度微轨
  const clockCard = html.match(/<button[^>]*id="perception-channel-env-calendar"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(clockCard, /class="perception-day-track"/);
  assert.match(clockCard, /data-context-clock-period/);

  // 02 模型能力内联微胶囊 + 02–04 data-bento-count 平衡声明
  const modelCard = html.match(/<button[^>]*id="perception-channel-model-conversation"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(modelCard, /class="perception-chip-row"/);
  assert.match(modelCard, /class="perception-micro-chip">Provider p-chat<\/span>/);
  assert.match(html, /<ul class="perception-bento-list" data-bento-count="4">/);
  assert.match(html, /<ul class="perception-bento-list" data-bento-count="5">/);
  assert.match(html, /<ul class="perception-bento-list" data-bento-count="3">/);
  h.page.unmount();
});
