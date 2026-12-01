/* 「主动与联系 → 强度档位 · 三圈 & 问候窗口 · 内圈」排版与交互契约测试。
 *
 * 守住以下设计不变量：
 *   1. 6 档预设严格采用 3×2 桌面网格、2×3 窄容器 / 移动端网格（<=640px），彻底消除孤立尾行；
 *   2. 每张档位卡具备顶栏名称 + 选中指示点、倍率、实际换算预览与语义刻度条，切换即时更新当前生效带；
 *   3. 「当前生效」采用眉标 + 档位胶囊 + 等宽双指标带，窄屏 / 手机端平滑折成单列对照行；
 *   4. 「强度档位 · 三圈」与「问候窗口 · 内圈」等高对齐，底栏基础值输入与深夜开关齐平收尾，统一数值单位控件；
 *   5. 离开首页悬浮迷你小屋时追加基于令牌的底部缓冲与移动端安全区，绝不遮挡「允许深夜一条」；
 *   6. 全部使用语义令牌与尺度令牌，覆盖键盘焦点与 prefers-reduced-motion。
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const JS = fs.readFileSync(path.join(PAGE_DIR, "contact-page.js"), "utf8");
const CSS = fs.readFileSync(path.join(PAGE_DIR, "contact-page.css"), "utf8");
const TOKENS_CSS = fs.readFileSync(path.join(PAGE_DIR, "tokens.css"), "utf8");
const CLEAN_CSS = CSS.replace(/\/\*[\s\S]*?\*\//g, "");

const HOST = "astrbot_plugin_private_companion";
const flush = () => new Promise(resolve => setImmediate(resolve));
const settle = async () => { for (let i = 0; i < 6; i++) await flush(); };

function mountDialPage(settingsOverrides = {}) {
  const baseSettings = {
    enabled: true, automatic_enabled: true, quiet_enabled: true,
    quiet_start: "23:00", quiet_end: "07:00", quiet_timezone: "Asia/Shanghai",
    proactive_intensity_preset: "balanced", proactive_hour_activity_enabled: true,
    proactive_hour_activity_curve: new Array(24).fill("1.00").join(","),
    interval_seconds: 1800, idle_seconds: 514, max_contacts_24h: 3,
    enable_daily_greetings: true,
    greeting_morning_window: "07:45-10:20",
    greeting_noon_window: "12:05-13:35",
    greeting_evening_window: "20:10-21:20",
    allow_insomnia_night_message: false,
    ...settingsOverrides,
  };
  const window = {
    navigator: {clipboard: {writeText: async () => {}}},
    CompanionProduct: {
      hosted: () => true,
      scopeKey: () => JSON.stringify(["install-1", "target-1", "role-1"]),
      identity: () => ({installation_id: "install-1", operator_id: "admin-1"}),
      role: () => ({role_id: "role-1", config_api: "/" + HOST + "/config"}),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => Promise.resolve(window.AstrBotPluginPage),
    },
    AstrBotPluginPage: {
      ready: () => Promise.resolve({pluginName: HOST}),
      apiGet: (route) => new Promise((resolve) => {
        if (route === "config") {
          resolve({status: "ok", data: {sections: {"proactive.contact": {
            edit_token: "b".repeat(64), scope: "installation", settings: baseSettings, fields: {},
          }}}});
          return;
        }
        resolve({status: "ok", data: {state: "ready", items: [], count: 0}});
      }),
      apiPost: () => Promise.resolve({status: "ok", data: {}}),
    },
    document: {
      addEventListener: () => {},
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: () => null,
      documentElement: {dataset: {}},
      body: {classList: {add: () => {}, remove: () => {}, toggle: () => {}}},
      title: "",
    },
    history: {state: null, replaceState: () => {}},
    matchMedia: () => ({matches: false}),
    console, Intl, Date, JSON, Math, Number, Object, Array, String, Set, Map, Boolean, Error, Promise,
    localStorage: {getItem: () => null, setItem: () => {}, removeItem: () => {}},
  };
  const sessionStorage = {getItem: () => null, setItem: () => {}, removeItem: () => {}};
  vm.runInNewContext(JS, {
    window, document: window.document, navigator: window.navigator, console, Intl, Date, JSON, Math,
    Number, Object, Array, String, Set, Map, Boolean, Error, Promise,
    localStorage: window.localStorage, sessionStorage, URL, matchMedia: () => ({matches: false}),
    setTimeout, clearTimeout, setInterval, clearInterval,
  });
  const handlers = {};
  const host = {
    isConnected: true,
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener() {},
    contains() { return true; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    dispatch(type, event) { return handlers[type]?.(event); },
  };
  return {page: window.CompanionContactPage, host};
}

function clickTier(host, tierKey) {
  const button = {
    dataset: {tier: tierKey},
    closest(selector) {
      if (selector === "[data-tier]") return button;
      return null;
    },
  };
  host.dispatch("click", {target: button, preventDefault() {}});
}

test("强度档位网格：桌面 3×2、窄容器与移动端（<=640px）2×3，彻底消除孤立尾行", () => {
  assert.match(
    CLEAN_CSS,
    /\.ct-tiers\{[^}]*display:grid;grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/,
    "桌面端 6 档必须使用 3 列网格构成对称 3×2 矩阵",
  );
  assert.doesNotMatch(
    CLEAN_CSS,
    /\.ct-tiers\{[^}]*flex-wrap/,
    "不得退回 flex-wrap 以避免折行后出现孤立尾行",
  );
  assert.match(
    CLEAN_CSS,
    /@container ct-block \(max-width:360px\)\{[\s\S]*?\.ct-tiers\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)\}/,
    "窄卡片容器下应平滑折为 2×3 网格",
  );
  assert.match(
    CLEAN_CSS,
    /@media \(max-width:640px\)\{[\s\S]*?\.ct-tiers\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/,
    "移动端 <=640px 视口下应明确折为 2×3 网格",
  );
  assert.doesNotMatch(
    CLEAN_CSS,
    /\.ct-tier\{[^}]*min-width:58px/,
    "移除旧版 880px 窄屏 58px 挤压规则",
  );
});

test("6 档预设卡结构完整、选中指示点与当前生效换算条随点击实时联动", async () => {
  const {page, host} = mountDialPage({
    proactive_intensity_preset: "balanced",
    interval_seconds: 1800,
    idle_seconds: 514,
  });
  page.mount(host);
  await settle();

  const tierButtons = [...host.innerHTML.matchAll(/<button[^>]*data-tier="([^"]+)"[^>]*>([\s\S]*?)<\/button>/g)];
  assert.deepEqual(
    tierButtons.map(match => match[1]),
    ["off", "custom", "balanced", "high_private", "high_group", "live"],
    "六档预设键顺序完整",
  );

  const offTile = tierButtons[0][0];
  assert.match(offTile, /class="[^"]*ct-tier[^"]*is-off/, "关闭档位应带 is-off 弱化语义类");
  assert.match(offTile, /停发自动消息[\s\S]*?仅保留被动回应/, "关闭档位保持三行纵向节奏与其余档位齐平");

  const balancedTile = tierButtons[2][0];
  assert.match(balancedTile, /aria-checked="true"/, "当前生效的均衡档应标记 aria-checked=true");
  assert.match(balancedTile, /class="[^"]*ct-tier is-on/, "当前生效的均衡档应带 is-on 选中态");
  assert.match(
    balancedTile,
    /<span class="ct-tier-indicator" aria-hidden="true"><svg[\s\S]*?<\/svg><\/span>/,
    "选中档位右上角应展示勾选指示点",
  );

  const customTile = tierButtons[1][0];
  assert.match(
    customTile,
    /<span class="ct-tier-indicator" aria-hidden="true"><\/span>/,
    "未选中档位指示点保持空圆环",
  );

  assert.match(
    host.innerHTML,
    /<div class="ct-tier-effective" role="status" aria-live="polite">[\s\S]*?<em class="ct-tier-status-badge">均衡<\/em>[\s\S]*?<strong>24 分钟<\/strong>[\s\S]*?<strong>6 分钟<\/strong>/,
    "初始当前生效条应展示均衡胶囊与 24 分钟 / 6 分钟换算值",
  );

  clickTier(host, "high_private");
  assert.match(
    host.innerHTML,
    /aria-checked="true" data-tier="high_private"[\s\S]*?class="ct-tier is-on is-dirty"/,
    "切换到高频私聊后应立刻更新选中态并标记未保存",
  );
  assert.match(
    host.innerHTML,
    /<div class="ct-tier-effective" role="status" aria-live="polite">[\s\S]*?<em class="ct-tier-status-badge">高频私聊<\/em>[\s\S]*?<strong>15 分钟<\/strong>[\s\S]*?<strong>3 分钟<\/strong>/,
    "切换到高频私聊后当前生效条应立即刷新为 15 分钟与 3 分钟",
  );

  clickTier(host, "live");
  assert.match(
    host.innerHTML,
    /<div class="ct-tier-effective" role="status" aria-live="polite">[\s\S]*?<em class="ct-tier-status-badge">实时<\/em>[\s\S]*?<strong>6 分钟<\/strong>[\s\S]*?<strong>51 秒<\/strong>/,
    "切换到实时档位后当前生效条应立即刷新为 6 分钟与 51 秒",
  );

  page.unmount();
});

test("强度档位与问候窗口双列等高对齐、基础值与深夜开关分区分明且数值单位统一", async () => {
  const {page, host} = mountDialPage();
  page.mount(host);
  await settle();

  assert.match(
    CLEAN_CSS,
    /\.ct-rest\{[^}]*align-items:stretch/,
    "双列卡片行应使用 align-items:stretch 保持等高对齐",
  );
  assert.match(
    host.innerHTML,
    /<div class="ct-tier-inputs">[\s\S]*?data-field="interval_seconds"[\s\S]*?data-field="idle_seconds"[\s\S]*?<\/div>/,
    "两个基础值输入应归入 .ct-tier-inputs 底栏网格",
  );
  assert.match(
    host.innerHTML,
    /<div class="ct-greet-windows">[\s\S]*?data-field="greeting_morning_window"[\s\S]*?data-field="greeting_noon_window"[\s\S]*?data-field="greeting_evening_window"[\s\S]*?<\/div>/,
    "早午晚三个问候窗口应归入柔和分组槽 .ct-greet-windows",
  );
  assert.match(
    host.innerHTML,
    /<div class="ct-greet-night">[\s\S]*?data-field="allow_insomnia_night_message"[\s\S]*?<\/div>/,
    "「允许深夜一条」应位于 .ct-greet-night 底部收尾带",
  );
  assert.match(
    CLEAN_CSS,
    /\.ct-tier-inputs\{[^}]*margin-top:auto;padding-top:var\(--sp-3\);border-top:1px solid var\(--t-line\)/,
    "强度档位底栏应贴底对齐并带顶部分割线",
  );
  assert.match(
    CLEAN_CSS,
    /\.ct-greet-night\{[^}]*margin-top:auto;padding-top:var\(--sp-3\);border-top:1px solid var\(--t-line\)/,
    "问候窗口深夜收尾带应贴底对齐并与左卡形成对称节奏",
  );
  assert.match(
    CLEAN_CSS,
    /\.ct-input-unit:focus-within\{[^}]*border-color:var\(--t-accent\)/,
    "数值 + 单位控件应由外层容器统一呈现焦点环",
  );
  assert.match(
    CLEAN_CSS,
    /\.ct-input-unit i\{[^}]*border-left:1px solid var\(--t-line\);\s*background:var\(--t-surface-soft\)/,
    "单位后缀应以柔和拼接帽呈现，清晰区分数值与单位",
  );
  assert.match(
    CLEAN_CSS,
    /@media \(max-width:520px\)\{[\s\S]*?\.ct-tier-metrics\{grid-template-columns:minmax\(0,1fr\)/,
    "移动端窄屏下当前生效双指标应优雅折为单列，杜绝横向拥挤",
  );

  page.unmount();
});

test("悬浮迷你小屋底部缓冲与减弱动效 / 焦点无障碍 / 语义令牌完整", () => {
  assert.match(
    CLEAN_CSS,
    /#homeShell\[data-away="true"\] \.ct-main\{[^}]*padding-bottom:calc\(var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--shell-pad,var\(--sp-6\)\) \+ var\(--sp-6\) \+ env\(safe-area-inset-bottom,0px\)\)/,
    "离开小屋首页时必须为右下角迷你小屋与移动端安全区预留充足底部空间",
  );
  assert.match(
    CLEAN_CSS,
    /#homeShell\[data-away="true"\]\[data-pip-collapsed="true"\] \.ct-main,[\s\S]*?padding-bottom:calc\(var\(--sp-7\) \+ env\(safe-area-inset-bottom,0px\)\)/,
    "迷你小屋折叠或停靠后应自动收缩额外留白并保留底部安全区",
  );
  assert.match(
    CLEAN_CSS,
    /\.ct-tier:focus-visible\{outline:2px solid var\(--t-focus\);outline-offset:2px\}/,
    "档位按钮必须具备清晰键盘焦点指示",
  );
  const reducedIdx = CLEAN_CSS.indexOf("@media (prefers-reduced-motion:reduce)");
  assert.notEqual(reducedIdx, -1, "必须包含 prefers-reduced-motion 规则");
  const reducedCss = CLEAN_CSS.slice(reducedIdx);
  for (const selector of [".ct-tier", ".ct-tier-bar", ".ct-tier-indicator", ".ct-input-unit"]) {
    assert.ok(reducedCss.includes(selector), `prefers-reduced-motion 应覆盖 ${selector} 过渡`);
  }
  assert.ok(reducedCss.includes(".ct-tier:hover{transform:none}"), "减弱动效下应禁止档位卡悬停上浮");

  assert.doesNotMatch(
    CLEAN_CSS,
    /\.ct-tier-effective\[role="status"\]\{[^}]*rem/,
    "当前生效条不得残留硬编码 rem 间距",
  );

  const declared = new Set([...TOKENS_CSS.matchAll(/(--t-[a-z0-9-]+)\s*:/g)].map(m => m[1]));
  const used = new Set([...CLEAN_CSS.matchAll(/var\((--t-[a-z0-9-]+)\)/g)].map(m => m[1]));
  const missing = [...used].filter(token => !declared.has(token));
  assert.deepEqual(missing, [], `contact-page.css 不得引用未声明的主题令牌：${missing.join(", ")}`);
});
