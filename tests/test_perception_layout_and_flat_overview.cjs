/* 感知 5 页签排版重构、天气凭据默认折叠、产出粘性展示与 #944 平铺感知仪表盘契约测试。 */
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

test("01 时空与环境 & 05 外部与记录采用独立双列垂直栈，彻底移除 span 2 空白洞", () => {
  const app = readPage("app.js");
  const css = stripComments(readPage("perception-subpages.css"));
  assert.doesNotMatch(css, /grid-row:\s*1\s*\/\s*span\s+2/, "01 时空与环境不应保留 grid-row: 1 / span 2");
  assert.doesNotMatch(css, /grid-row:\s*2\s*\/\s*span\s+2/, "05 外部与记录不应保留 grid-row: 2 / span 2");
  assert.match(css, /\.perception-config-col\s*\{[^}]*display:\s*flex;[^}]*flex-direction:\s*column;[^}]*gap:\s*var\(--sp-3\)/s);
  assert.match(
    css,
    /\.perception-config-workspace\.is-single-item\s+\.perception-config-col:not\(:has\(>\s*\.perception-subpanel:not\(\[hidden\]\),\s*>\s*\.perception-config-zone:not\(\[hidden\]\)\s*>\s*\.perception-subpanel:not\(\[hidden\]\)\)\)\{display:none\}/,
    "单项模式下即使通过 .perception-config-zone[hidden] 收起同级分区，空列也必须隐藏",
  );
  const weatherCss = stripComments(readPage("weather-source.css"));
  const headingPos = weatherCss.indexOf(".weather-source-auth-heading {");
  const summaryPos = weatherCss.indexOf(".weather-source-auth-heading.weather-source-auth-summary-bar {");
  assert.ok(headingPos >= 0 && summaryPos > headingPos, "weather-source-auth-summary-bar 必须在 heading 之后声明以保证 align-items: center 生效");

  const envPage = app.slice(app.indexOf('id="perception-page-environment"'), app.indexOf('id="perception-page-models"'));
  assert.equal((envPage.match(/class="perception-config-col /g) || []).length, 2, "时空与环境应分为左右独立两列");
  const extPage = app.slice(app.indexOf('id="perception-page-external"'), app.indexOf('function settingsJump('));
  assert.equal((extPage.match(/class="perception-config-col /g) || []).length, 2, "外部与记录应分为左右独立两列");
});

test("02 模型能力采用方案 A 全宽流畅大卡与顶部快捷跳转胶囊，03 现实触及面板具统一间距", () => {
  const app = readPage("app.js");
  const css = stripComments(readPage("perception-subpages.css"));
  assert.match(css, /\.perception-config-grid-models\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/);
  assert.match(css, /\.perception-config-grid-models\s+#nativeModelWorkspace\s+\.perception-setting:has\(textarea\)\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/);
  assert.match(css, /\.reality-config-pane\s*\{[^}]*display:\s*grid;[^}]*gap:\s*var\(--sp-3\)/s);

  const modelsPage = app.slice(app.indexOf('id="perception-page-models"'), app.indexOf('id="perception-page-reality"'));
  assert.match(modelsPage, /class="perception-jump-pills"/);
  assert.match(modelsPage, /data-perception-section="detail-context"/);
  assert.match(modelsPage, /data-perception-section="detail-model-route"/);
  assert.match(modelsPage, /data-perception-section="detail-injection"/);
});

test("日期与历法头部操作栏将「刷新」与「保存设置」对齐同排，产出页采用全宽顶锚定页签与 88px 横向概览条", () => {
  const nativeJs = readPage("perception-native-page.js");
  assert.match(nativeJs, /class="perception-settings-heading-actions"[\s\S]*?refreshButton\("刷新"\)[\s\S]*?保存设置/);
  const outputCss = stripComments(readPage("output-page.css"));
  assert.match(outputCss, /\.output-hero-strip\{[^}]*min-height:88px/);
  assert.match(outputCss, /\.output-floating-dock-inner\{/);
});

test("和风天气凭据已配置时默认收起为紧凑状态条，点击修改或未配置时自动展开", async () => {
  const source = readPage("weather-source-page.js");
  function mountWeather(statusOverrides = {}, settingsOverrides = {}) {
    const listeners = {};
    const status = {
      settings: {
        provider: "qweather", api_host: "abc.re.qweatherapi.com", refresh_minutes: 30,
        jwt_credential_id: "", jwt_project_id: "", jwt_developer_id: "", has_jwt_private_key: false,
        ...settingsOverrides,
      },
      actual_provider: "qweather", edit_token: "a".repeat(64), has_credential: true,
      credential_kind: "api_key", credential_source: "plugin", source_state: "ready",
      ...statusOverrides,
    };
    const bridge = {apiGet: async () => status, apiPost: async () => status};
    const window = {
      CompanionProduct: {bridgeNow: () => bridge, bridgeFor: async () => bridge, scopeKey: () => "role-1"},
      addEventListener() {},
    };
    const root = {
      isConnected: true, innerHTML: "",
      addEventListener(type, fn) { listeners[type] = fn; },
      removeEventListener(type) { delete listeners[type]; },
      dispatch(type, event) { return listeners[type]?.(event); },
    };
    vm.runInNewContext(source, {window, Promise, Object, String, Number, Error, AbortController, setTimeout, clearTimeout});
    window.CompanionWeatherSourcePage.mount(root);
    return {page: window.CompanionWeatherSourcePage, root};
  }

  // 已配置凭据：默认紧凑折叠，显示「修改凭据」
  const configured = mountWeather();
  await flush();
  assert.match(configured.root.innerHTML, /weather-source-auth-card is-compact/);
  assert.doesNotMatch(configured.root.innerHTML, /<details class="weather-source-auth-disclosure" open>/);
  assert.match(configured.root.innerHTML, /修改凭据/);

  // 点击切换：展开为完整认证表单
  configured.root.dispatch("click", {
    target: {closest: sel => sel === "[data-weather-source-action]" ? {dataset: {weatherSourceAction: "toggle-auth"}} : null},
    preventDefault() {},
  });
  assert.match(configured.root.innerHTML, /weather-source-auth-card is-expanded/);
  assert.match(configured.root.innerHTML, /<details class="weather-source-auth-disclosure" open>/);
  assert.match(configured.root.innerHTML, /收起凭据/);
  configured.page.unmount();

  // 未配置凭据：默认展开
  const unconfigured = mountWeather({has_credential: false, credential_kind: "", credential_source: "none", actual_provider: "open-meteo"}, {provider: "auto", api_host: ""});
  await flush();
  assert.match(unconfigured.root.innerHTML, /<details class="weather-source-auth-disclosure" open>/);
  unconfigured.page.unmount();
});

test("Issue #944：感知仪表盘输出平铺分组清单（零 hero-grid/mini-grid/board-card 卡片嵌套）并保证组内与顶栏通道计数 100% 精确一致", async () => {
  const overviewJs = readPage("perception-overview.js");
  assert.match(overviewJs, /class="perception-board perception-settings-list"/);
  assert.match(overviewJs, /class="perception-settings-group"/);
  assert.match(overviewJs, /class="perception-setting-row /);
  assert.doesNotMatch(overviewJs, /class="perception-(?:board-card|hero-grid|mini-grid|hero |mini )/,
    "感知仪表盘不应再渲染多层嵌套的 board-card / hero / mini 卡片网格");
  assert.match(overviewJs, /class="perception-telemetry-top"/);
  assert.match(overviewJs, /class="perception-telemetry-bottom"/);

  // 无天气预警时，「01 时空 · 环境」渲染 5 行且顶栏总数 === 四组条目数之和 === 实际渲染按钮行数
  const fixedNow = new Date("2026-10-01T10:00:00Z");
  class FixedDate extends Date {
    constructor(...args) { super(...(args.length ? args : [fixedNow])); }
    static now() { return fixedNow.getTime(); }
  }
  const parentNodes = {
    "#perception-detail-mihome": {hidden: true},
    "#mihomeStatusWorkspace": {innerHTML: ""},
    "#perceptionRecallWorkspace": {innerHTML: ""},
    "#perceptionInjectionWorkspace": {innerHTML: ""},
    "#perceptionBalanceSourceWorkspace": {innerHTML: "", addEventListener() {}, querySelector: () => null},
  };
  const root = {
    isConnected: true, innerHTML: "",
    addEventListener() {}, removeEventListener() {},
    querySelector: () => ({textContent: "", hidden: false, focus() {}}),
    parentElement: {querySelector: sel => parentNodes[sel] || null},
  };
  const product = {
    scopeKey: () => "role-count-check",
    role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model",
      perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "reply"}),
    provider: () => ({integration_state: "connected", runtime_ready: true}),
    statusLabel: v => v,
    data: {state: {state: {values: {}, settings: {}}}},
    stateValues: () => null,
    selection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-1"}),
    roleSelection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-1"}),
    target: () => ({target_id: "t1", bot_id: "b1", scope_kind: "private"}),
    windowRole: () => product.role(),
    relative: v => v, unwrap: v => v,
    request: async (_m, route) => {
      if (route.endsWith("/runtime")) return {
        observed_at: "2026-10-01T10:00:00Z",
        weather: {state: "available", location: "维也纳", provider: "qweather", condition: "晴", temperature_c: -1, alerts: []},
        screen: {state: "empty"},
        reality: {state: "ready", reason: "no_recent_snapshot"},
        camera: {state: "disabled", enabled: false},
        calendar: {status: "available", timezone: "Asia/Shanghai", local_date: "2026-10-01", weekday: "星期四", local_time: "18:00"},
        other_injections: [],
      };
      if (route.endsWith("/balance")) return {configured: true, available: true, provider: "newapi", provider_label: "额度看板", currency_label: "CREDIT", amount: "732.98", observed_at: "2026-10-01T09:59:00Z", state: "available"};
      if (route.endsWith("/voice")) return {languages: [{k: "zh-CN", n: "中文", bind: "tts-1"}], providers: [{id: "tts-1", model: "s2.1"}], catalog_state: "ready", voice_enabled: true};
      if (route.endsWith("/image")) return {actions: [], preferred_image: {name: "NAI", enabled: true, model: "nai-v4"}};
      if (route === "huawei-health/status") return {bound: false};
      if (route === "reply/recalls") return {enabled: true, entries: []};
      if (route.endsWith("/materials")) return {state: "ready", count: 2, items: []};
      return {tasks: [{kind: "conversation.reply", fields: {provider: {value: "p1"}}}, {kind: "vision.review", fields: {provider: {value: "p2"}}}],
        providers: [{id: "p1", model: "chat-m"}, {id: "p2", model: "vision-m"}]};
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
        environment: {weatherReady: true, alertsReady: true, locationName: "维也纳", weatherEnabled: true, timezone: "Asia/Shanghai"},
        model: {calendarEnabled: true, timezone: "Asia/Shanghai"},
        contact: {dateCheckinEnabled: true, lookaheadDays: 7, configured_count: 4, configured_items: [{label: "生日", date_text: "3月4日", days_until: 94}]},
        news: {ready: true, assembled: true, networkStatus: "succeeded", itemCount: 2, label: "AI 日报"},
      });
      return () => {};
    },
    refresh() {},
  };
  const win = {CompanionProduct: product, CompanionNativePerceptionPage: native, CompanionPerceptionTabs: {activate() {}}};
  vm.runInNewContext(overviewJs, {
    window: win, Date: FixedDate, Intl, JSON, Number, String, Array, Object, RegExp,
    AbortController, setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
  });
  win.CompanionPerceptionOverviewPage.mount(root);
  for (let i = 0; i < 6; i++) await flush();

  const html = root.innerHTML;
  const envHead = /aria-label="时空 · 环境：(\d+) 个条目，(\d+) 项实况在线"/.exec(html);
  assert.ok(envHead, "应渲染「时空 · 环境」分组头");
  assert.equal(Number(envHead[1]), 5, "无预警时「01 时空 · 环境」渲染 5 行，头部计数必须为 5 而非 4");
  assert.equal(Number(envHead[2]), 4, "无预警且已就绪时「01 时空 · 环境」在线数应为 4");

  const headline = /(\d+) 个感知通道 · (\d+) 项实况在线/.exec(html);
  assert.ok(headline);
  const totalDeclared = Number(headline[1]);
  const heads = [...html.matchAll(/aria-label="[^"]+：(\d+) 个条目，(\d+) 项实况在线"/g)];
  const groupSum = heads.reduce((acc, m) => acc + Number(m[1]), 0);
  const renderedRows = (html.match(/id="perception-channel-[^"]+"/g) || []).length;
  assert.equal(totalDeclared, groupSum, "顶栏通道总数必须等于 4 组条目数之和");
  assert.equal(totalDeclared, renderedRows, "顶栏通道总数必须精确等于实际渲染的通道行数");
  win.CompanionPerceptionOverviewPage.unmount();
});

test("感知单项预览（外部资讯及同级视图）：慷慨滚屏 + 一键展开全部 + 奇数尾卡通栏 + 本地时间格式化 + 过滤主动念头记录", async () => {
  const semanticCss = stripComments(readPage("semantic-page.css"));
  const subpagesCss = stripComments(readPage("perception-subpages.css"));
  const overviewJs = readPage("perception-overview.js");

  assert.match(semanticCss, /\.perception-preview-fields\.is-cols-3\{grid-template-columns:repeat\(3,minmax\(0,1fr\)\)\}/,
    "3 项摘要卡（如日期与历法、重要日期、语音模型）在桌面端应采用对称 3 列横条");
  assert.match(semanticCss, /\.perception-preview-fields:not\(\.is-cols-3\)\s+\.perception-preview-field:last-child:nth-child\(odd\)\{grid-column:1 \/ -1\}/,
    "非 3 列奇数摘要卡（如外部资讯第 5 卡）末卡应自动通栏消除右侧空白");
  assert.match(semanticCss, /\.health-preview-section:last-child:nth-child\(odd\)\{grid-column:1 \/ -1\}/,
    "运动健康奇数分区末卡应自动通栏消除空白");
  assert.match(semanticCss, /\.perception-preview-material-list\{[^}]*max-height:clamp\(380px,56dvh,620px\);overflow-y:auto;overscroll-behavior:auto/,
    "单项内容预览列表默认滚屏高度应放宽至 clamp(380px, 56dvh, 620px) 且不截断外层页面滚轮");
  assert.match(semanticCss, /\.perception-preview-material-list\.is-expanded\{max-height:none;overflow:visible/,
    "点击展开全部后应彻底解除内层限高随主页面自然滚动");
  assert.match(semanticCss, /\.health-preview-section ul\{[^}]*max-height:clamp\(260px,38dvh,420px\)[^}]*overscroll-behavior:auto/,
    "运动健康预览分区内层列表高度应放宽并不截留滚轮");
  assert.match(subpagesCss, /\.hw-health-summary pre\{[^}]*max-height:clamp\(360px,50dvh,560px\)[^}]*overscroll-behavior:auto/,
    "健康感知原文摘要预格式化区应放宽高度并不截留滚轮");

  const flush = () => new Promise(resolve => setImmediate(resolve));
  const previewListeners = {};
  const previewPanel = {
    id: "perceptionSingleItemPreview",
    hidden: true,
    innerHTML: "",
    addEventListener(type, fn) { previewListeners[type] = fn; },
    querySelector() { return null; },
  };
  const root = {
    isConnected: true,
    innerHTML: "",
    parentElement: {querySelector: () => null},
    addEventListener() {},
    querySelectorAll: () => [],
    querySelector: () => null,
  };
  const product = {
    scopeKey: () => "role-preview-upgrade",
    role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model",
      perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "reply"}),
    capability: () => ({integration_state: "connected", runtime_ready: true}),
    statusLabel: v => v,
    data: {state: {state: {values: {}, settings: {}}}},
    stateValues: () => null,
    selection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-1"}),
    target: () => ({target_id: "t1", bot_id: "b1", scope_kind: "private"}),
    windowRole: () => product.role(),
    relative: v => v, unwrap: v => v,
    request: async (_m, route) => {
      if (route.endsWith("/runtime")) return {
        observed_at: "2026-11-29T20:48:00Z",
        weather: {state: "available", location: "维也纳", provider: "qweather", condition: "晴", temperature_c: -1, alerts: []},
        screen: {state: "empty"},
        reality: {state: "ready", reason: "no_recent_snapshot"},
        camera: {state: "disabled", enabled: false},
        calendar: {status: "available", timezone: "Asia/Shanghai", local_date: "2026-11-30", weekday: "星期一", local_time: "04:48"},
        other_injections: [],
      };
      if (route.endsWith("/balance")) return {configured: false, available: false, state: "not_configured"};
      if (route.endsWith("/voice")) return {languages: [], providers: [], catalog_state: "ready", voice_enabled: false};
      if (route.endsWith("/image")) return {actions: [], preferred_image: null};
      if (route === "huawei-health/status") return {bound: false};
      if (route === "reply/recalls") return {
        enabled: true,
        entries: Array.from({length: 4}, (_, i) => ({
          local_time: `2026-11-30 0${i + 1}:00`, author: "测试用户", text: `撤回消息 ${i + 1}`,
        })),
      };
      if (route.endsWith("/materials")) return {
        state: "ready",
        checked_at: "2026-11-29T20:30:10.487011+00:00",
        shared_count: 5,
        trace_count: 2,
        count: 7,
        items: [
          ...Array.from({length: 5}, (_, i) => ({
            id: `news-${i + 1}`, scope: "role", category: "资讯", source: "示例早报",
            title: `外部资讯条目 ${i + 1}`, detail: `资讯摘要内容 ${i + 1}`,
            url: `https://example.test/news/${i + 1}`,
            captured_at: "2026-11-29T20:10:00+00:00",
          })),
          {
            id: "trace-1", scope: "window", trace_window_id: "win-1",
            category: "未发送的念头", source: "主动念头记录",
            title: "这是一次日常主动联系机会。可以从角色自己的想法自然开口。",
            captured_at: "2026-11-29T19:00:00+00:00",
          },
          {
            id: "trace-2", scope: "window", trace_window_id: "win-1",
            category: "主动消息", source: "主动消息记录",
            title: "上一条主动消息已有一段时间。",
            captured_at: "2026-11-29T18:00:00+00:00",
          },
        ],
      };
      return {tasks: [], providers: []};
    },
    bridgeNow: () => ({
      apiGet: async route => route === "extensions"
        ? {extensions: {reality: {settings: {enabled: false}, management: {mihome: {available: false, devices: [], tool_settings: {enable_readonly_tool: false}}}}}}
        : {service_balance: {source: "none", source_state: "not_configured"}, edit_tokens: {balance: "b".repeat(64)}},
      apiPost: async () => ({}),
    }),
  };
  const native = {
    subscribe(cb) {
      cb({
        ready: true,
        environment: {weatherReady: true, alertsReady: true, locationName: "维也纳", weatherEnabled: true, timezone: "Asia/Shanghai"},
        model: {calendarEnabled: true, timezone: "Asia/Shanghai"},
        contact: {
          dateCheckinEnabled: true, lookaheadDays: 7, configured_count: 5,
          configured_items: Array.from({length: 5}, (_, i) => ({label: `重要日子 ${i + 1}`, date_text: `12月${i + 1}日`, days_until: i + 1})),
        },
        news: {
          ready: true, assembled: true, networkStatus: "succeeded", itemCount: 10,
          label: "示例早报", lastCheckedAt: "2026-11-29T20:30:10.487011+00:00",
          explorationEnabled: true, explorationSearchReady: true, explorationSearchLabel: "网页搜索",
          explorationInterests: "钢琴, 音乐会", explorationIntervalHours: 8, explorationResultCount: 6,
        },
      });
      return () => {};
    },
    refresh() {},
  };
  const document = {
    getElementById: id => (id === "perceptionSingleItemPreview" ? previewPanel : null),
  };
  const win = {document, CompanionProduct: product, CompanionNativePerceptionPage: native, CompanionPerceptionTabs: {activate() {}}};
  vm.runInNewContext(overviewJs, {
    window: win, document, Date, Intl, JSON, Number, String, Array, Object, RegExp, Set, Map,
    AbortController, setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
  });
  win.CompanionPerceptionOverviewPage.mount(root);
  for (let i = 0; i < 6; i++) await flush();

  const newsHtml = win.CompanionPerceptionOverviewPage.preview("ext-external");
  assert.match(newsHtml, /title="2026-11-29T20:30:10\.487011\+00:00">2026-11-30 04:30 · 10 条<\/strong>/,
    "最近检查应格式化为清晰本地时间（2026-11-30 04:30 · 10 条），并在 title 中保留原始 ISO 时间戳");
  assert.match(newsHtml, /外部资讯条目 1/, "应展示真实外部资讯条目");
  assert.match(newsHtml, /外部资讯条目 5/, "应展示全部 5 条真实外部资讯");
  assert.doesNotMatch(newsHtml, /这是一次日常主动联系机会|上一条主动消息已有一段时间|主动念头记录|主动消息记录/,
    "外部资讯预览列表必须过滤掉主动联系/念头记录模板，不得混入内部提示词");
  assert.match(newsHtml, /已自动归类隐藏 2 条近期主动念头\/触发记录/, "底部注记应清晰说明已隐藏的主动念头/触发记录数");
  assert.match(newsHtml, /data-preview-list-toggle="ext-external" aria-expanded="false">展开全部 \(5 条\)<\/button>/,
    "超过 3 条时应提供一键「展开全部 (5 条)」切换胶囊");
  assert.doesNotMatch(newsHtml, /perception-preview-material-list is-scroll is-expanded/,
    "默认应为舒适滚动窗口而非展开状态");

  /* 点击一键「展开全部 (5 条)」后应切为 is-expanded 与「收起为滚动窗」 */
  assert.equal(typeof previewListeners.click, "function", "应向 #perceptionSingleItemPreview 挂载点击委派");
  previewListeners.click({
    target: {closest: sel => (sel === "[data-preview-list-toggle]" ? {dataset: {previewListToggle: "ext-external"}} : null)},
  });
  assert.match(previewPanel.innerHTML, /perception-preview-material-list is-scroll is-expanded/,
    "点击展开全部后应添加 .is-expanded 解除滚动窗口限高");
  assert.match(previewPanel.innerHTML, /data-preview-list-toggle="ext-external" aria-expanded="true">收起为滚动窗<\/button>/,
    "展开后按钮文案应切为「收起为滚动窗」");

  /* 再次点击应收起回滚动窗口 */
  previewListeners.click({
    target: {closest: sel => (sel === "[data-preview-list-toggle]" ? {dataset: {previewListToggle: "ext-external"}} : null)},
  });
  assert.doesNotMatch(previewPanel.innerHTML, /is-expanded/);
  assert.match(previewPanel.innerHTML, /aria-expanded="false">展开全部 \(5 条\)<\/button>/);

  /* 同级视图审计：重要日期（5 项）与撤回记录（4 项）同样提供统一展开切换与条目数徽标 */
  const datesHtml = win.CompanionPerceptionOverviewPage.preview("env-dates");
  assert.match(datesHtml, /data-preview-list-toggle="env-dates" aria-expanded="false">展开全部 \(5 条\)<\/button>/);
  const recallsHtml = win.CompanionPerceptionOverviewPage.preview("device-recalls");
  assert.match(recallsHtml, /data-preview-list-toggle="device-recalls" aria-expanded="false">展开全部 \(4 条\)<\/button>/);

  win.CompanionPerceptionOverviewPage.unmount();
});

test("语音模型优先展示当前生效朗读语种（如日语 ja）与对应绑定模型，且单项配置页完成编辑风排版与移动端适配", async () => {
  const semanticCss = stripComments(readPage("semantic-page.css"));
  const subpagesCss = stripComments(readPage("perception-subpages.css"));
  const appJs = readPage("app.js");
  const overviewJs = readPage("perception-overview.js");

  /* 1. 样式契约：跟随角色微胶囊不被撑宽、等高设置瓷砖、顶部单行面包屑、底部 PiP 避让与移动端响应 */
  assert.doesNotMatch(semanticCss, /\.perception-setting-toggle\s+span\{/,
    "绝不能使用后代选择器 .perception-setting-toggle span 误伤内层 .native-prov-badge 微胶囊");
  assert.match(semanticCss, /\.perception-setting-toggle>span\{[^}]*display:grid/,
    "开关文案容器应严格限定直系子代 .perception-setting-toggle>span");
  assert.match(semanticCss, /\.perception-setting\s+\.native-prov-badge\{[^}]*display:inline-flex;align-items:center;width:fit-content/,
    "跟随角色/会话覆盖微胶囊必须保持 inline-flex 与 width:fit-content，绝不横向拉宽");
  assert.match(semanticCss, /\.perception-setting-toggle\{[^}]*border:1px solid var\(--t-line\);border-radius:var\(--r-sm\);background:var\(--t-surface-soft\)/,
    "开关设置项应使用统一等高暖色调瓷砖");
  assert.match(semanticCss, /#homeShell\[data-away="true"\]\s+\.perception-config-workspace\{[^}]*padding-bottom:calc\(var\(--shell-pip-h/,
    "单项配置页底部必须预留悬浮迷你小屋（--shell-pip-h）滚动避让");
  assert.match(semanticCss, /@media\(max-width:720px\)\{[^}]*\.perception-preview-fields,\.perception-preview-fields\.is-cols-3\{grid-template-columns:minmax\(0,1fr\)\}/,
    "移动端（<=720px）3 列摘要条应干净折叠为单列堆叠");
  assert.match(subpagesCss, /\.perception-config-workspace\.is-single-item\s+\.perception-config-page-heading\{display:none\}/,
    "单项模式下应隐藏多余的分类大标题避免双层冗余页头");
  assert.match(appJs, /id="perceptionSingleItemGroup"[\s\S]*id="perceptionSingleItemTitle"[\s\S]*id="perceptionSingleItemStatus"/,
    "单项页头应采用单行面包屑（分组 / 条目）加右侧实况状态胶囊");

  /* 2. 语音模型活跃语种解析：同时绑定 zh 与 ja 时按 active_language 精准展示 */
  const flush = () => new Promise(resolve => setImmediate(resolve));
  async function mountWithVoice(voicePayload) {
    const statusChip = {id: "perceptionSingleItemStatus", hidden: true, innerHTML: ""};
    const previewPanel = {id: "perceptionSingleItemPreview", hidden: true, innerHTML: "", addEventListener() {}, querySelector: () => null};
    const root = {
      isConnected: true, innerHTML: "", parentElement: {querySelector: () => null},
      addEventListener() {}, querySelectorAll: () => [], querySelector: () => null,
    };
    const product = {
      scopeKey: () => `voice-case-${voicePayload.active_language || "auto"}`,
      role: () => ({role_id: "role-v", model_api: "/astrbot_plugin_private_companion/model",
        perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "reply"}),
      capability: () => ({integration_state: "connected", runtime_ready: true}),
      statusLabel: v => v,
      data: {state: {state: {values: {}, settings: {}}}},
      stateValues: () => null,
      selection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-v"}),
      target: () => ({target_id: "t1", bot_id: "b1", scope_kind: "private"}),
      windowRole: () => product.role(),
      relative: v => v, unwrap: v => v,
      request: async (_m, route) => {
        if (route.endsWith("/voice")) return voicePayload;
        if (route.endsWith("/runtime")) return {
          observed_at: "2026-11-30T00:00:00Z",
          weather: {state: "available", location: "测试城", provider: "qweather", condition: "晴", temperature_c: 12, alerts: []},
          screen: {state: "empty"}, reality: {state: "ready", reason: "no_recent_snapshot"},
          camera: {state: "disabled", enabled: false},
          calendar: {status: "available", timezone: "Asia/Shanghai", local_date: "2026-11-30", weekday: "星期一", period: "早上", lunar_status: "available", lunar_date: "农历十月廿二"},
          other_injections: [],
        };
        if (route.endsWith("/balance")) return {configured: false, available: false, state: "not_configured"};
        if (route.endsWith("/image")) return {actions: [], preferred_image: null};
        if (route === "huawei-health/status") return {bound: false};
        if (route === "reply/recalls") return {enabled: true, entries: []};
        if (route.endsWith("/materials")) return {state: "ready", count: 0, items: []};
        return {tasks: [], providers: []};
      },
      bridgeNow: () => ({
        apiGet: async route => route === "extensions"
          ? {extensions: {reality: {settings: {enabled: false}, management: {mihome: {available: false, devices: [], tool_settings: {enable_readonly_tool: false}}}}}}
          : {service_balance: {source: "none", source_state: "not_configured"}, edit_tokens: {balance: "b".repeat(64)}},
        apiPost: async () => ({}),
      }),
    };
    const native = {
      subscribe(cb) {
        cb({ready: true, environment: {weatherReady: true, alertsReady: false, locationName: "测试城", timezone: "Asia/Shanghai"},
          model: {calendarEnabled: true, timezone: "Asia/Shanghai"}, contact: {}, news: {}});
        return () => {};
      },
      refresh() {},
    };
    const document = {
      getElementById: id => id === "perceptionSingleItemPreview" ? previewPanel
        : id === "perceptionSingleItemStatus" ? statusChip : null,
    };
    const win = {document, CompanionProduct: product, CompanionNativePerceptionPage: native, CompanionPerceptionTabs: {activate() {}}};
    vm.runInNewContext(overviewJs, {
      window: win, document, Date, Intl, JSON, Number, String, Array, Object, RegExp, Set, Map,
      AbortController, setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
    });
    win.CompanionPerceptionOverviewPage.mount(root);
    for (let i = 0; i < 6; i++) await flush();
    const res = {
      html: root.innerHTML,
      ttsPreview: win.CompanionPerceptionOverviewPage.preview("model-tts"),
      calPreview: win.CompanionPerceptionOverviewPage.preview("env-calendar"),
      statusChipHtml: statusChip.innerHTML,
    };
    win.CompanionPerceptionOverviewPage.unmount();
    return res;
  }

  /* Case A: 活跃语种为日语 ja，同时存在中文 zh 绑定 -> 必须展示日语模型与「日语（当前）· 另配中文」 */
  const jaCase = await mountWithVoice({
    active_language: "ja",
    voice_language: "ja",
    active_channel: "private",
    active_provider_id: "tts-ja-provider",
    effective_voice_enabled: true,
    voice_enabled: true,
    catalog_state: "ready",
    languages: [
      {k: "zh", n: "中文", bind: "tts-zh-provider"},
      {k: "ja", n: "日语", bind: "tts-ja-provider"},
      {k: "en", n: "英语", bind: ""},
    ],
    providers: [
      {id: "tts-zh-provider", label: "中文朗读", model: "model-zh-v1"},
      {id: "tts-ja-provider", label: "日语朗读", model: "model-ja-v2"},
    ],
  });
  assert.match(jaCase.html, /id="perception-channel-model-tts"[\s\S]*?model-ja-v2[\s\S]*?日语（当前）· 另配中文 · 已就绪/,
    "活跃语种为日语时，语音模型行必须优先显示日语模型并标注「日语（当前）· 另配中文」");
  assert.doesNotMatch(jaCase.html, /id="perception-channel-model-tts"[\s\S]*?<strong>model-zh-v1<\/strong>/,
    "活跃语种为日语时绝不能误显示中文模型为主读数");
  assert.match(jaCase.ttsPreview, /perception-preview-fields is-cols-3/, "语音模型单项预览 3 项摘要应使用 3 列对称横条");
  assert.match(jaCase.ttsPreview, /当前朗读语种<\/span><strong[^>]*>日语<\/strong>/);
  assert.match(jaCase.ttsPreview, /当前绑定模型<\/span><strong[^>]*>model-ja-v2<\/strong>/);
  assert.match(jaCase.calPreview, /perception-preview-fields is-cols-3/, "日期与历法单项预览 3 项摘要应使用 3 列对称横条");
  assert.match(jaCase.statusChipHtml, /服务端日历/, "单项页头右侧状态胶囊应同步当前条目实况徽标");

  /* Case B: 活跃语种切为英语 en -> 自动展示英语绑定模型 */
  const enCase = await mountWithVoice({
    active_language: "en",
    voice_language: "en",
    active_provider_id: "tts-en-provider",
    voice_enabled: true,
    catalog_state: "ready",
    languages: [
      {k: "zh", n: "中文", bind: "tts-zh-provider"},
      {k: "en", n: "英语", bind: "tts-en-provider"},
    ],
    providers: [
      {id: "tts-zh-provider", model: "model-zh-v1"},
      {id: "tts-en-provider", model: "model-en-v3"},
    ],
  });
  assert.match(enCase.html, /id="perception-channel-model-tts"[\s\S]*?model-en-v3[\s\S]*?英语（当前）· 另配中文 · 已就绪/);

  /* Case C: 兼容旧后端（未传 active_language）且仅日语有绑定 -> 自动识别日语而非硬编码中文 */
  const autoJaCase = await mountWithVoice({
    voice_enabled: true,
    catalog_state: "ready",
    languages: [
      {k: "zh", n: "中文", bind: ""},
      {k: "ja", n: "日语", bind: "tts-ja-only"},
    ],
    providers: [{id: "tts-ja-only", model: "model-ja-only"}],
  });
  assert.match(autoJaCase.html, /id="perception-channel-model-tts"[\s\S]*?model-ja-only[\s\S]*?日语 · 已就绪/);
});

test("日期与历法单项面包屑保持 01 时空 · 环境 且外部资讯下栏检查时间格式化为本地时间", async () => {
  const overviewJs = readPage("perception-overview.js");
  const nativeJs = readPage("perception-native-page.js");
  const appJs = readPage("app.js");
  const flush = () => new Promise(resolve => setImmediate(resolve));

  /* 1. 感知仪表盘：日期与历法保留 config-models:perception-detail-context 契约，并携带 01 时空 · 环境 分组标签 */
  const clickHandlers = {};
  const activated = [];
  const root = {
    isConnected: true, innerHTML: "", parentElement: {querySelector: () => null},
    addEventListener(type, fn) { clickHandlers[type] = fn; },
    querySelectorAll: () => [], querySelector: () => null,
  };
  const product = {
    scopeKey: () => "calendar-breadcrumb-case",
    role: () => ({role_id: "role-cal", model_api: "/astrbot_plugin_private_companion/model",
      perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "reply"}),
    capability: () => ({integration_state: "connected", runtime_ready: true}),
    statusLabel: v => v,
    data: {state: {state: {values: {}, settings: {}}}},
    stateValues: () => null,
    selection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-cal"}),
    target: () => ({target_id: "t1", bot_id: "b1", scope_kind: "private"}),
    windowRole: () => product.role(),
    relative: v => v, unwrap: v => v,
    request: async (_m, route) => {
      if (route.endsWith("/runtime")) return {
        observed_at: "2026-11-29T20:48:00Z",
        weather: {state: "available", location: "维也纳", provider: "qweather", condition: "晴", temperature_c: -1, alerts: []},
        screen: {state: "empty"}, reality: {state: "ready", reason: "no_recent_snapshot"},
        camera: {state: "disabled", enabled: false},
        calendar: {status: "available", timezone: "Asia/Shanghai", local_date: "2026-11-30", weekday: "星期一", period: "清晨"},
        other_injections: [],
      };
      if (route.endsWith("/balance")) return {configured: false, available: false, state: "not_configured"};
      if (route.endsWith("/voice")) return {languages: [], providers: [], catalog_state: "ready", voice_enabled: false};
      if (route.endsWith("/image")) return {actions: [], preferred_image: null};
      if (route === "huawei-health/status") return {bound: false};
      if (route === "reply/recalls") return {enabled: true, entries: []};
      if (route.endsWith("/materials")) return {state: "ready", count: 0, items: []};
      return {tasks: [], providers: []};
    },
    bridgeNow: () => ({
      apiGet: async route => route === "extensions"
        ? {extensions: {reality: {settings: {enabled: false}, management: {mihome: {available: false, devices: [], tool_settings: {enable_readonly_tool: false}}}}}}
        : {service_balance: {source: "none", source_state: "not_configured"}, edit_tokens: {balance: "b".repeat(64)}},
      apiPost: async () => ({}),
    }),
  };
  const nativeStub = {
    subscribe(cb) {
      cb({
        ready: true,
        environment: {weatherReady: true, alertsReady: false, locationName: "维也纳", timezone: "Asia/Shanghai"},
        model: {calendarEnabled: true, timezone: "Asia/Shanghai"},
        contact: {},
        news: {ready: true, assembled: true, networkStatus: "succeeded", itemCount: 10, label: "示例早报", lastCheckedAt: "2026-11-29T20:30:10.487011+00:00"},
      });
      return () => {};
    },
    refresh() {},
  };
  const win = {
    CompanionProduct: product,
    CompanionNativePerceptionPage: nativeStub,
    CompanionPerceptionTabs: {activate(dest, opts) { activated.push({dest, opts}); }},
  };
  vm.runInNewContext(overviewJs, {
    window: win, Date, Intl, JSON, Number, String, Array, Object, RegExp, Set, Map,
    AbortController, setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
  });
  win.CompanionPerceptionOverviewPage.mount(root);
  for (let i = 0; i < 6; i++) await flush();

  assert.match(
    root.innerHTML,
    /id="perception-channel-env-calendar"[^>]*data-board-goto="config-models:perception-detail-context"[^>]*data-board-group="01 时空 · 环境"/,
    "日期与历法行应保留既有路由目标并声明 data-board-group=\"01 时空 · 环境\"",
  );
  assert.doesNotMatch(root.innerHTML, /最近同步 2026-11-29T20:30:10/, "总览行详情不应直接露出原始 UTC ISO 字符串");
  assert.match(root.innerHTML, /最近同步 2026-11-30 04:30/, "总览行详情应展示本地化时间");

  clickHandlers.click({
    target: {
      closest: sel => (sel === "[data-board-goto]" ? {
        dataset: {
          boardGoto: "config-models:perception-detail-context",
          boardSingle: "true",
          perceptionItem: "env-calendar",
          itemTitle: "日期与历法",
          boardGroup: "01 时空 · 环境",
        },
      } : null),
    },
  });
  assert.equal(activated.length, 1);
  assert.equal(activated[0].dest, "config-models:perception-detail-context");
  assert.equal(activated[0].opts.itemGroup, "01 时空 · 环境");
  win.CompanionPerceptionOverviewPage.unmount();

  /* 2. app.js activatePerceptionTab：单项页头面包屑显示 01 时空 · 环境 / 日期与历法（绝不误标为 02 模型能力） */
  const fnStart = appJs.indexOf("function activatePerceptionTab(");
  const fnEnd = appJs.indexOf("\n/* 仪表盘与其他页面入口共用配置定位", fnStart);
  assert.ok(fnStart >= 0 && fnEnd > fnStart, "应能在 app.js 中定位 activatePerceptionTab");
  const headEl = {hidden: true};
  const groupEl = {textContent: ""};
  const titleEl = {textContent: ""};
  const previewEl = {hidden: true, innerHTML: ""};
  const subpanelEl = {id: "perception-detail-context", hidden: false, open: false, dataset: {}, closest: () => null, querySelector: () => null};
  const pageEl = {
    hidden: true,
    dataset: {perceptionPage: "config-models"},
    querySelector: sel => (sel === ".perception-config-page-heading span" ? {textContent: "02"}
      : sel === ".perception-config-page-heading h2" ? {textContent: "模型能力"} : null),
    querySelectorAll: () => [],
  };
  const panelEl = {
    id: "config-models",
    closest: sel => (sel === "[data-perception-page]" ? pageEl : null),
    contains: node => node === subpanelEl,
    querySelectorAll: () => [subpanelEl],
    querySelector: () => null,
  };
  const workspaceEl = {hidden: true, dataset: {}, classList: {toggle() {}}};
  const appCtx = {
    document: {
      getElementById: id => ({
        "config-models": panelEl,
        "perception-detail-context": subpanelEl,
        perceptionConfigWorkspace: workspaceEl,
        perceptionSingleItemHead: headEl,
        perceptionSingleItemGroup: groupEl,
        perceptionSingleItemTitle: titleEl,
        perceptionSingleItemPreview: previewEl,
      })[id] || null,
      documentElement: {dataset: {}},
    },
    window: {
      matchMedia: () => ({matches: false}),
      CompanionRealityAccess: {focus() {}},
      CompanionPerceptionOverviewPage: {preview: () => "<p>ok</p>", select() {}},
      CompanionPageMotion: {reveal() {}},
    },
    $$: () => [],
    restorePerceptionSingleDetails() {},
    selectRealitySection() {},
    icons() {},
    state: {reduceMotion: true},
  };
  vm.runInNewContext(`${appJs.slice(fnStart, fnEnd)}; this.activatePerceptionTab = activatePerceptionTab;`, appCtx);
  appCtx.activatePerceptionTab("config-models:perception-detail-context", {
    single: true, itemId: "env-calendar", itemTitle: "日期与历法", itemGroup: "01 时空 · 环境",
  });
  assert.equal(groupEl.textContent, "01 时空 · 环境");
  assert.equal(titleEl.textContent, "日期与历法");

  /* 即使外部深链未显式传 itemGroup，env-calendar 亦应回退为 01 时空 · 环境，而真实模型项仍显示 02 模型能力 */
  appCtx.activatePerceptionTab("config-models:perception-detail-context", {
    single: true, itemId: "env-calendar", itemTitle: "日期与历法",
  });
  assert.equal(groupEl.textContent, "01 时空 · 环境");
  appCtx.activatePerceptionTab("config-models:perception-detail-context", {
    single: true, itemId: "model-tts", itemTitle: "语音模型",
  });
  assert.equal(groupEl.textContent, "02 模型能力");

  /* 3. perception-native-page.js：外部资讯成功检查状态胶囊与已获取资讯同步时间格式化为本地 YYYY-MM-DD HH:mm */
  const nativeRequests = [];
  const nativeWin = {
    CompanionProduct: {
      hosted: () => true, scopeKey: () => "role-news-ts",
      selection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-1"}),
      target: () => ({target_id: "t1", bot_id: "b1", scope_kind: "private"}),
      windowRole: () => ({role_id: "role-1", perception_native_api: "/astrbot_plugin_private_companion/perception-native"}),
      role: () => ({role_id: "role-1", perception_native_api: "/astrbot_plugin_private_companion/perception-native"}),
      bridgeNow: () => nativeWin.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(nativeWin.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      apiGet: route => new Promise(resolve => nativeRequests.push({route, resolve})),
      apiPost: () => Promise.resolve({status: "ok", data: {}}),
    },
  };
  vm.runInNewContext(nativeJs, {window: nativeWin, AbortController, crypto: globalThis.crypto, TextEncoder, setTimeout, clearTimeout, Intl});
  const makeNode = () => ({isConnected: true, innerHTML: "", addEventListener() {}});
  const envNode = makeNode(), calNode = makeNode(), modelNode = makeNode(), newsNode = makeNode();
  nativeWin.CompanionNativePerceptionPage.mount({environment: envNode, calendar: calNode, model: modelNode, news: newsNode});
  nativeRequests[0].resolve({
    status: "ok",
    data: {
      environment: {
        sources: {weather_ready: true, weather_provider: "qweather", alerts_ready: true},
        settings: {
          planning_timezone: "Asia/Shanghai", planning_annual_calendars: "",
          planning_weather_enabled: true, planning_weather_location: JSON.stringify({name: "维也纳"}),
          planning_weather_max_age_minutes: 60,
        },
      },
      model: {
        edit_token: "rev-1",
        settings: {
          calendar_enabled: true, calendar_timezone: "Asia/Shanghai",
          health_enabled: false, health_proactive_enabled: false,
          holiday_enabled: true, holiday_country: "CN", lunar_enabled: true,
          automatic_solar_terms_enabled: false, almanac_enabled: false,
          platform_enabled: true, model_route_enabled: true,
          configured_modalities_enabled: true, guidance: "",
        },
      },
      contact: {
        settings: {
          date_checkin_enabled: true, important_dates: "[]",
          important_date_lookahead_days: 7, quiet_timezone: "Asia/Shanghai",
          balance_awareness_enabled: true,
        },
        effective: {automatic_allowed: true},
      },
      news: {
        edit_token: "rev-1",
        source: {ready: true, assembled: true, kind: "rss", label: "示例早报"},
        diagnostic: {
          source: {ready: true, assembled: true, kind: "rss", label: "示例早报"},
          network_status: "succeeded",
          last_attempt_at: "2026-11-29T20:30:10.487011+00:00",
          last_checked_at: "2026-11-29T20:30:10.487011+00:00",
          last_success_at: "2026-11-29T20:30:10.487011+00:00",
          item_count: 10,
          items: [],
          candidate: false,
          failure: null,
        },
        contact_enabled: true,
        automatic_enabled: true,
        settings: {
          news_share_enabled: false, "news.enabled": false,
          news_check_interval_minutes: 60, news_source_kind: "host",
          news_source_uid: "", news_source_url: "",
        },
      },
    },
  });
  await flush();

  assert.match(
    newsNode.innerHTML,
    /网络检查通过 · <time title="2026-11-29T20:30:10\.487011\+00:00">2026-11-30 04:30<\/time> · 10 条/,
    "外部资讯下方状态胶囊应将 UTC ISO 格式化为本地 YYYY-MM-DD HH:mm 并在 title 保留原始 ISO",
  );
  assert.match(
    newsNode.innerHTML,
    /最近同步 <time title="2026-11-29T20:30:10\.487011\+00:00">2026-11-30 04:30<\/time>/,
    "已获取资讯区同步时间应同样格式化为本地 YYYY-MM-DD HH:mm",
  );
  const visibleNewsText = newsNode.innerHTML.replace(/<[^>]+>/g, "");
  assert.doesNotMatch(visibleNewsText, /2026-11-29T20:30:10/, "可见文案中不得直接露出原始 UTC ISO 时间戳");
  nativeWin.CompanionNativePerceptionPage.unmount();
});

test("外部资讯与同级列表支持点击展开全文、独立保留原文链接，过滤提示支持一键前往主动与联系", async () => {
  const overviewJs = readPage("perception-overview.js");
  const nativeJs = readPage("perception-native-page.js");
  const flush = () => new Promise(resolve => setImmediate(resolve));

  /* 1. 感知单项预览：当前资讯条目展开全文 + 过滤提示内联跳转按钮 + 撤回/预警长文展开 */
  const previewListeners = {};
  const previewPanel = {
    id: "perceptionSingleItemPreview",
    hidden: true,
    innerHTML: "",
    addEventListener(type, fn) { previewListeners[type] = fn; },
    querySelector: () => null,
  };
  const root = {
    isConnected: true, innerHTML: "", parentElement: {querySelector: () => null},
    addEventListener() {}, querySelectorAll: () => [], querySelector: () => null,
  };
  const fullDailyBody = "要闻\n• 第一条完整新闻进展\n• 第二条完整技术详情\n这是在展开全文后才应出现的完整尾段内容。";
  const longRecall = "这是一条非常长的撤回消息内容，".repeat(18) + "结尾关键信息。";
  const product = {
    scopeKey: () => "expand-full-text-case",
    role: () => ({role_id: "role-exp", model_api: "/astrbot_plugin_private_companion/model",
      perception_native_api: "/astrbot_plugin_private_companion/perception-native", reply_api: "reply"}),
    capability: () => ({integration_state: "connected", runtime_ready: true}),
    statusLabel: v => v,
    data: {state: {state: {values: {}, settings: {}}}},
    stateValues: () => null,
    selection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-exp"}),
    target: () => ({target_id: "t1", bot_id: "b1", scope_kind: "private"}),
    windowRole: () => product.role(),
    relative: v => v, unwrap: v => v,
    request: async (_m, route) => {
      if (route.endsWith("/runtime")) return {
        observed_at: "2026-11-29T20:48:00Z",
        weather: {
          state: "available", location: "测试城", provider: "qweather", condition: "大风", temperature_c: 8,
          alerts: [{
            id: "a1", title: "大风蓝色预警", severity: "蓝色",
            ends_at: "2026-11-30T08:00:00Z",
            description: "预计未来 24 小时阵风可达 7 至 8 级，".repeat(12) + "请注意防风安全。",
          }],
        },
        screen: {state: "empty"}, reality: {state: "ready", reason: "no_recent_snapshot"},
        camera: {state: "disabled", enabled: false},
        calendar: {status: "available", timezone: "Asia/Shanghai", local_date: "2026-11-30", weekday: "星期一", period: "清晨"},
        other_injections: [],
      };
      if (route.endsWith("/balance")) return {configured: false, available: false, state: "not_configured"};
      if (route.endsWith("/voice")) return {languages: [], providers: [], catalog_state: "ready", voice_enabled: false};
      if (route.endsWith("/image")) return {actions: [], preferred_image: null};
      if (route === "huawei-health/status") return {bound: false};
      if (route === "reply/recalls") return {enabled: true, entries: [{id: "r1", local_time: "2026-11-30 01:00", author: "测试用户", text: longRecall}]};
      if (route.endsWith("/materials")) return {
        state: "ready", checked_at: "2026-11-29T20:30:10+00:00", shared_count: 1, trace_count: 127, count: 2,
        items: [
          {
            id: "daily-1", scope: "role", category: "资讯", source: "示例早报", note: "示例早报",
            title: "2026-11-29",
            detail: "简短截断摘要内容…",
            full_text: fullDailyBody,
            url: "https://daily.example.test/issues/2026-11-29",
            captured_at: "2026-11-29T20:10:00+00:00",
          },
          {
            id: "trace-1", scope: "window", trace_window_id: "win-1",
            trace_target: "测试<img src=x onerror=1>目标", trace_role: "测试<b>角色</b>",
            category: "未发送的念头", source: "主动念头记录", title: "内部念头",
            captured_at: "2026-11-29T19:00:00+00:00",
          },
        ],
      };
      return {tasks: [], providers: []};
    },
    bridgeNow: () => ({
      apiGet: async route => route === "extensions"
        ? {extensions: {reality: {settings: {enabled: false}, management: {mihome: {available: false, devices: [], tool_settings: {enable_readonly_tool: false}}}}}}
        : {service_balance: {source: "none", source_state: "not_configured"}, edit_tokens: {balance: "b".repeat(64)}},
      apiPost: async () => ({}),
    }),
  };
  const nativeStub = {
    subscribe(cb) {
      cb({
        ready: true,
        environment: {weatherReady: true, alertsReady: true, locationName: "测试城", timezone: "Asia/Shanghai"},
        model: {calendarEnabled: true, timezone: "Asia/Shanghai"},
        contact: {},
        news: {ready: true, assembled: true, networkStatus: "succeeded", itemCount: 10, label: "示例早报", lastCheckedAt: "2026-11-29T20:30:10+00:00"},
      });
      return () => {};
    },
    refresh() {},
  };
  const document = {getElementById: id => (id === "perceptionSingleItemPreview" ? previewPanel : null)};
  const win = {document, CompanionProduct: product, CompanionNativePerceptionPage: nativeStub, CompanionPerceptionTabs: {activate() {}}};
  vm.runInNewContext(overviewJs, {
    window: win, document, Date, Intl, JSON, Number, String, Array, Object, RegExp, Set, Map,
    AbortController, setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout,
  });
  win.CompanionPerceptionOverviewPage.mount(root);
  for (let i = 0; i < 6; i++) await flush();

  const collapsedNews = win.CompanionPerceptionOverviewPage.preview("ext-external");
  assert.match(collapsedNews, /data-preview-item-toggle="ext:daily-1" aria-expanded="false">展开全文 ▾<\/button>/);
  assert.doesNotMatch(collapsedNews, /展开全文后才应出现的完整尾段内容/);
  assert.match(collapsedNews, /class="perception-inline-toggle" data-preview-traces-toggle aria-expanded="false" aria-controls="perceptionFilteredTraces">查看这 1 条内部记录 ▾<\/button>/,
    "隐藏主动念头/触发记录后必须提供内联可展开查看入口");
  assert.match(collapsedNews, /class="perception-inline-jump" data-go="manage" data-manage="contact" data-contact-view="materials">前往「主动与联系」管理规则 ›<\/button>/,
    "跳转按钮文案应准确表达前往「主动与联系」管理规则");

  /* 点击「查看这 N 条内部记录」应就地展开只读记录抽屉，再点收起 */
  previewListeners.click({
    target: {closest: sel => (sel === "[data-preview-traces-toggle]" ? {dataset: {}} : null)},
  });
  assert.match(previewPanel.innerHTML, /id="perceptionFilteredTraces"/);
  assert.match(previewPanel.innerHTML, /未发送的念头[\s\S]*内部念头/);
  assert.doesNotMatch(previewPanel.innerHTML, /<img src=x onerror=1>|<b>角色<\/b>/,
    "内部记录抽屉中的 trace_target/trace_role/source 必须经过 HTML 转义防止 XSS");
  assert.match(previewPanel.innerHTML, /&lt;img src=x onerror=1&gt;/);
  assert.match(previewPanel.innerHTML, /data-preview-traces-toggle aria-expanded="true"[^>]*>收起内部记录 ▴<\/button>/);
  previewListeners.click({
    target: {closest: sel => (sel === "[data-preview-traces-toggle]" ? {dataset: {}} : null)},
  });
  assert.doesNotMatch(previewPanel.innerHTML, /id="perceptionFilteredTraces"/);

  /* 点击展开全文后展示完整正文 */
  previewListeners.click({
    target: {closest: sel => (sel === "[data-preview-item-toggle]" ? {dataset: {previewItemToggle: "ext:daily-1"}} : null)},
  });
  assert.match(previewPanel.innerHTML, /class="perception-item-fulltext"/);
  assert.match(previewPanel.innerHTML, /展开全文后才应出现的完整尾段内容/);
  assert.match(previewPanel.innerHTML, /data-preview-item-toggle="ext:daily-1" aria-expanded="true">收起 ▴<\/button>/);

  /* 再次点击收起 */
  previewListeners.click({
    target: {closest: sel => (sel === "[data-preview-item-toggle]" ? {dataset: {previewItemToggle: "ext:daily-1"}} : null)},
  });
  assert.doesNotMatch(previewPanel.innerHTML, /展开全文后才应出现的完整尾段内容/);

  /* 撤回记录与天气预警长文同样支持展开全文 */
  const recallCollapsed = win.CompanionPerceptionOverviewPage.preview("device-recalls");
  assert.match(recallCollapsed, /data-preview-item-toggle="recall:r1" aria-expanded="false">展开全文 ▾<\/button>/);
  assert.doesNotMatch(recallCollapsed, /结尾关键信息/);
  const alertCollapsed = win.CompanionPerceptionOverviewPage.preview("env-alert");
  assert.match(alertCollapsed, /data-preview-item-toggle="alert:a1" aria-expanded="false">展开全文 ▾<\/button>/);
  win.CompanionPerceptionOverviewPage.unmount();

  /* 2. 下栏 PERSISTED FEED（perception-native-page.js）：独立展开全文 + 本地化发布时间 + 不冲突外链 */
  const nativeRequests = [];
  const newsClickHandlers = {};
  const nativeWin = {
    CompanionProduct: {
      hosted: () => true, scopeKey: () => "role-feed-expand",
      selection: () => ({target_id: "t1", bot_id: "b1", role_id: "role-1"}),
      target: () => ({target_id: "t1", bot_id: "b1", scope_kind: "private"}),
      windowRole: () => ({role_id: "role-1", perception_native_api: "/astrbot_plugin_private_companion/perception-native"}),
      role: () => ({role_id: "role-1", perception_native_api: "/astrbot_plugin_private_companion/perception-native"}),
      bridgeNow: () => nativeWin.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(nativeWin.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      apiGet: route => new Promise(resolve => nativeRequests.push({route, resolve})),
      apiPost: () => Promise.resolve({status: "ok", data: {}}),
    },
  };
  vm.runInNewContext(nativeJs, {window: nativeWin, AbortController, crypto: globalThis.crypto, TextEncoder, setTimeout, clearTimeout, Intl});
  const makeNode = (isNews = false) => ({
    isConnected: true, innerHTML: "",
    addEventListener(type, fn) { if (isNews) newsClickHandlers[type] = fn; },
    querySelector: () => null,
  });
  const envNode = makeNode(), calNode = makeNode(), modelNode = makeNode(), newsNode = makeNode(true);
  nativeWin.CompanionNativePerceptionPage.mount({environment: envNode, calendar: calNode, model: modelNode, news: newsNode});
  nativeRequests[0].resolve({
    status: "ok",
    data: {
      environment: {
        sources: {weather_ready: true, weather_provider: "qweather", alerts_ready: true},
        settings: {planning_timezone: "Asia/Shanghai", planning_annual_calendars: "", planning_weather_enabled: true, planning_weather_location: "{}", planning_weather_max_age_minutes: 60},
      },
      model: {
        edit_token: "rev-1",
        settings: {calendar_enabled: true, calendar_timezone: "Asia/Shanghai", health_enabled: false, health_proactive_enabled: false, holiday_enabled: true, holiday_country: "CN", lunar_enabled: true, automatic_solar_terms_enabled: false, almanac_enabled: false, platform_enabled: true, model_route_enabled: true, configured_modalities_enabled: true, guidance: ""},
      },
      contact: {
        settings: {date_checkin_enabled: true, important_dates: "[]", important_date_lookahead_days: 7, quiet_timezone: "Asia/Shanghai", balance_awareness_enabled: true},
        effective: {automatic_allowed: true},
      },
      news: {
        edit_token: "rev-1",
        source: {ready: true, assembled: true, kind: "rss", label: "示例早报"},
        diagnostic: {
          source: {ready: true, assembled: true, kind: "rss", label: "示例早报"},
          network_status: "succeeded",
          last_attempt_at: "2026-11-29T20:30:10+00:00",
          last_checked_at: "2026-11-29T20:30:10+00:00",
          last_success_at: "2026-11-29T20:30:10+00:00",
          item_count: 1,
          items: [{
            title: "2026-11-29",
            source: "示例早报",
            url: "https://daily.example.test/issues/2026-11-29",
            published_at: "2026-11-29T01:02:17+00:00",
            summary: "被 RSS 截断的 180 字摘要…",
            full_text: fullDailyBody,
          }],
          candidate: false,
          failure: null,
        },
        contact_enabled: true, automatic_enabled: true,
        settings: {news_share_enabled: false, "news.enabled": false, news_check_interval_minutes: 60, news_source_kind: "host", news_source_uid: "", news_source_url: ""},
      },
    },
  });
  await flush();

  assert.match(newsNode.innerHTML, /<time title="2026-11-29T01:02:17\+00:00">2026-11-29 09:02<\/time>/,
    "已获取资讯条目发布时间应格式化为本地 YYYY-MM-DD HH:mm");
  assert.match(newsNode.innerHTML, /data-native-feed-toggle="https:\/\/daily\.example\.test\/issues\/2026-11-29" aria-expanded="false">展开全文 ▾<\/button>/);
  assert.doesNotMatch(newsNode.innerHTML, /展开全文后才应出现的完整尾段内容/);

  newsClickHandlers.click({
    target: {closest: sel => (sel === "[data-native-feed-toggle]" ? {dataset: {nativeFeedToggle: "https://daily.example.test/issues/2026-11-29"}} : null)},
  });
  assert.match(newsNode.innerHTML, /class="native-news-feed-full"/);
  assert.match(newsNode.innerHTML, /展开全文后才应出现的完整尾段内容/);
  assert.match(newsNode.innerHTML, /aria-expanded="true">收起 ▴<\/button>/);
  nativeWin.CompanionNativePerceptionPage.unmount();
});

test("宿主安全沙箱内外部链接自动降级复制与提示，且主动检视卡片支持展开全文与切换日期引导", async () => {
  const appJs = readPage("app.js");
  const contactJs = readPage("contact-page.js");

  /* 1. app.js 沙箱外链探测与降级复制（不拦截正常非沙箱页面，沙箱内不静默吞点击） */
  const extStart = appJs.indexOf("function isPopupSandboxed()");
  const extEnd = appJs.indexOf("\ndocument.addEventListener('click'", extStart);
  assert.ok(extStart >= 0 && extEnd > extStart, "app.js 应定义 isPopupSandboxed 与 openExternalUrl");
  const copiedTexts = [];
  const toasts = [];
  const makeEnv = ({inIframe, origin, sandbox}) => {
    const winObj = {
      location: {origin},
      origin,
      frameElement: sandbox != null ? {getAttribute: name => (name === "sandbox" ? sandbox : null)} : null,
      openCalls: [],
      open(...args) { this.openCalls.push(args); return null; },
    };
    winObj.self = winObj;
    winObj.top = inIframe ? {isTop: true} : winObj;
    const ctx = {
      window: winObj,
      document: {
        body: {appendChild() {}},
        createElement: () => ({
          value: "", style: {}, setAttribute() {}, focus() {}, select() {}, remove() {},
        }),
        execCommand: cmd => { if (cmd === "copy") { copiedTexts.push("execCopy"); return true; } return false; },
        getElementById: () => null,
      },
      navigator: {},
      escapeHTML: s => String(s),
      toast: msg => toasts.push(msg),
      setTimeout: fn => { fn(); return 1; },
      clearTimeout() {},
    };
    vm.runInNewContext(appJs.slice(extStart, extEnd), ctx);
    return winObj;
  };

  /* 1a. AstrBot iframe（opaque origin="null"，无 allow-popups）：识别沙箱并自动复制 + 反馈 */
  const sandboxWin = makeEnv({inIframe: true, origin: "null", sandbox: null});
  assert.equal(sandboxWin.CompanionExternalLink.isPopupSandboxed(), true);
  const triggerEl = {isConnected: true, dataset: {}, textContent: "原文 ↗", querySelector: () => null};
  sandboxWin.CompanionExternalLink.open("https://daily.example.test/issues/2026-11-29", triggerEl);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(copiedTexts.length, 1, "沙箱内点击外链应同步触发复制");
  assert.ok(toasts.some(msg => /已自动复制原文链接/.test(msg)), "沙箱内点击外链应弹出清晰中文提示");

  /* 1b. 非沙箱独立页面：isPopupSandboxed 为 false，直接放行原生 window.open */
  const standaloneWin = makeEnv({inIframe: false, origin: "http://127.0.0.1:6185", sandbox: null});
  assert.equal(standaloneWin.CompanionExternalLink.isPopupSandboxed(), false);
  standaloneWin.CompanionExternalLink.open("https://daily.example.test/issues/2026-11-29");
  assert.equal(standaloneWin.openCalls.length, 1);

  /* 2. contact-page.js 主动检视：支持 full_text 展开全文与空日切换日期提示 */
  assert.match(contactJs, /data-material-expand=/, "主动检视素材卡应支持点击展开全文");
  assert.match(contactJs, /class="ct-material-fulltext"/, "主动检视素材卡展开后应渲染完整正文区");
  assert.match(contactJs, /可切换上方「主动记录日期」查看前几日记录/, "当天无主动记录时应提示切换上方日期查看历史记录");
});
