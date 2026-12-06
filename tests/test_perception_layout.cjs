/* 感知仪表盘编辑风 Bento 卡片排版、活态时空集群、窄屏响应式与画中画避让契约。
 *
 * 锁住四项核心视觉不变量：
 *   1. 窄屏 ≤900px 单列规则必须排在两列声明之后，不被源码顺序覆盖；
 *   2. 组头精确作用域于 .perception-settings-group>.perception-settings-heading（绝不污染表单标题）；
 *   3. 01 时空 · 环境采用双层 12 列活态 Bento 集群（.perception-bento-list.is-atmosphere），
 *      02–04 采用响应式双列 Bento 网格（minmax(min(290px,100%),1fr)，≤640px 自动回落单列），
 *      卡片具备 1px 细线边框、36×36 圆角图标井与 160ms 悬浮微升；
 *   4. 感知页、感知分区页与决策页底部预留令牌化安全留白，并与 --shell-pip-avoid-w/h 44px 右缘浮标和谐兼容。
 */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const COTTAGE_DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const CSS = fs.readFileSync(path.join(COTTAGE_DIR, "semantic-page.css"), "utf8");
const SUBPAGES_CSS = fs.readFileSync(path.join(COTTAGE_DIR, "perception-subpages.css"), "utf8");
const DECISION_CSS = fs.readFileSync(path.join(COTTAGE_DIR, "decision-page.css"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(COTTAGE_DIR, "index.html"), "utf8");

test("窄屏单列规则排在两列声明之后，否则会被源码顺序盖掉", () => {
  const twoColumn = CSS.lastIndexOf(".perception-board{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))");
  const pattern = /@media\(max-width:900px\)\{\s*\.perception-board\{grid-template-columns:minmax\(0,1fr\)\}/g;
  const positions = [...CSS.matchAll(pattern)].map(match => match.index);
  assert.ok(twoColumn >= 0, "找不到 .perception-board 的两列声明");
  assert.ok(positions.length, "缺少 ≤900px 的 .perception-board 单列规则");
  assert.ok(Math.max(...positions) > twoColumn, "单列规则必须放在最后的双列声明之后");
});

test("感知仪表盘采用编辑风 Bento 卡片集群 + 精确作用域组头 + 移动端单列折回 + 画中画与头像浮标避让", () => {
  assert.match(CSS, /\.perception-board\.perception-settings-list\{display:block\}/);
  assert.match(
    CSS,
    /\.perception-settings-group>\.perception-settings-heading\{[^}]*border-bottom:1px solid var\(--t-line-firm\)/,
    "感知总览分组头必须限定在 .perception-settings-group>.perception-settings-heading 内，避免串扰下方配置表单头",
  );
  assert.match(
    CSS,
    /\.perception-bento-list\{[^}]*display:grid;[^}]*grid-template-columns:repeat\(auto-fill,minmax\(min\(290px,100%\),1fr\)\)/,
    "02–04 分组应采用响应式双列 Bento 网格",
  );
  assert.match(
    CSS,
    /\.perception-bento-list\.is-atmosphere\{grid-template-columns:repeat\(12,minmax\(0,1fr\)\)/,
    "01 时空 · 环境应采用 12 列双层活态 Bento 集群",
  );
  assert.match(
    CSS,
    /\.perception-setting-row\{[^}]*border:1px solid var\(--t-line\);border-radius:var\(--r-md\);background:var\(--t-surface\)/,
    "感知卡片应具备细线边框、圆角与温和浮层表面",
  );
  assert.match(
    CSS,
    /\.perception-setting-icon\{[^}]*width:36px;height:36px;[^}]*border-radius:var\(--r-md\)/,
    "感知卡片图标井应采用 36×36px 圆角容器",
  );
  assert.match(
    CSS,
    /@media\(max-width:640px\)\{[\s\S]*?\.perception-bento-list,\.perception-bento-list\.is-atmosphere\{grid-template-columns:minmax\(0,1fr\)\}/,
    "移动端（≤640px）所有 Bento 网格必须干净回落单列",
  );
  assert.match(
    CSS,
    /\.perception-page\{[^}]*padding-bottom:max\(calc\(var\(--sp-8\) \* 2 \+ var\(--sp-6\)\),calc\(var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--sp-7\)\)\)/,
    "感知页底部必须为右下角悬浮迷你小屋预留 ≥132px 的令牌化安全留白",
  );
  assert.match(
    CSS,
    /#homeShell\[data-away="true"\] \.perception-overview-workspace\{[^}]*padding-bottom:max\([^}]*var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--shell-pad,var\(--sp-5\)\) \+ var\(--sp-7\)/,
    "桌面端感知总览工作区必须包含 --shell-pad 底部余量以避让右下角悬浮小屋画中画",
  );
  assert.match(
    CSS,
    /#homeShell\[data-away="true"\]:has\(\.stage-region\[data-role-card-collapsed="true"\]\) \.perception-overview-workspace\{[^}]*var\(--shell-pip-avoid-h,/,
    "收起为 44px 右缘角色头像浮标或移动胶囊时，感知总览仍须遵循 --shell-pip-avoid-h 避免遮挡",
  );
  assert.match(
    CSS,
    /@media\(max-width:640px\)\{[\s\S]*?\.perception-settings-group>\.perception-settings-heading\{[^}]*flex-wrap:nowrap[\s\S]*?#homeShell\[data-away="true"\] \.perception-overview-workspace\{[^}]*padding-right:var\(--sp-1\)[^}]*padding-bottom:max\(/,
    "移动端（≤640px）应紧凑折回总览头与单行组头，并为悬浮小屋胶囊预留底/右侧安全避让",
  );
  assert.match(
    SUBPAGES_CSS,
    /#homeShell\[data-away="true"\] \.perception-config-page\{[^}]*var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--shell-pad,var\(--sp-5\)\) \+ var\(--sp-7\)/,
    "感知分区配置页必须为桌面悬浮画中画预留令牌化底部滚动余量",
  );
  assert.match(
    SUBPAGES_CSS,
    /#homeShell\[data-away="true"\]:has\(\.stage-region\[data-role-card-collapsed="true"\]\) \.perception-config-page\{[^}]*var\(--shell-pip-avoid-h,/,
    "感知分区配置页收起态须遵循 --shell-pip-avoid-h 避让 44px 角色头像浮标",
  );
  assert.match(
    DECISION_CSS,
    /#homeShell\[data-away="true"\] \.guard-footer\{padding-right:calc\(var\(--shell-pip-avoid-w,\s*var\(--shell-pip-w,\s*0px\)\) \+ var\(--sp-4\)\)\}/,
    "决策页防骚扰底栏须遵循 --shell-pip-avoid-w 避让右缘头像浮标",
  );
  assert.match(
    DECISION_CSS,
    /#homeShell\[data-away="true"\] \.decision-page\{[^}]*var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--shell-pad,var\(--sp-5\)\) \+ var\(--sp-7\)/,
    "决策页必须为桌面悬浮画中画预留令牌化底部滚动余量",
  );
  assert.match(
    DECISION_CSS,
    /#homeShell\[data-away="true"\]:has\(\.stage-region\[data-role-card-collapsed="true"\]\) \.decision-page\{[^}]*var\(--shell-pip-avoid-h,/,
    "决策页收起态须遵循 --shell-pip-avoid-h 避让 44px 角色头像浮标",
  );
});

test("沙盒 iframe 禁用 localStorage/sessionStorage 时首屏引导与产品页零未捕获 SecurityError", () => {
  const secErr = (prop) => {
    const err = new Error(`Failed to read the '${prop}' property from 'Window': The document is sandboxed and lacks the 'allow-same-origin' flag.`);
    err.name = "SecurityError";
    throw err;
  };
  const makeSandbox = () => {
    const docEl = { dataset: {}, style: {}, setAttribute() {}, removeAttribute() {}, hasAttribute: () => false };
    const noop = () => {};
    const ctx = {
      document: {
        documentElement: docEl,
        head: { appendChild: noop },
        body: { appendChild: noop, removeChild: noop, classList: { add: noop, remove: noop, toggle: noop, contains: () => false } },
        readyState: "complete",
        getElementById: () => null,
        querySelector: () => null,
        querySelectorAll: () => [],
        createElement: () => ({ style: {}, dataset: {}, className: "", classList: { add: noop, remove: noop, toggle: noop, contains: () => false }, setAttribute: noop, appendChild: noop, removeChild: noop, remove: noop, addEventListener: noop }),
        addEventListener: noop,
        dispatchEvent: noop,
      },
      navigator: { userAgent: "sandbox-test" },
      location: { href: "about:srcdoc", hash: "", search: "", pathname: "/", origin: "null" },
      history: { replaceState: noop, pushState: noop, state: null },
      setTimeout: () => 0,
      clearTimeout: noop,
      requestAnimationFrame: () => 0,
      matchMedia: () => ({ matches: false, addEventListener: noop, removeEventListener: noop }),
      addEventListener: noop,
      removeEventListener: noop,
      dispatchEvent: noop,
      CustomEvent: function(type, init) { this.type = type; this.detail = init?.detail; },
      URL, URLSearchParams, Map, Set, Promise, JSON, Math, Date, RegExp, Object, Array, Number, String, Boolean,
      console: { log: noop, warn: noop, error: noop },
      parent: { postMessage: noop },
    };
    ctx.window = ctx;
    ctx.self = ctx;
    ctx.globalThis = ctx;
    Object.defineProperty(ctx, "localStorage", { get() { secErr("localStorage"); }, configurable: true });
    Object.defineProperty(ctx, "sessionStorage", { get() { secErr("sessionStorage"); }, configurable: true });
    return vm.createContext(ctx);
  };

  // 1. Execute inline theme bootstrap in index.html under throwing localStorage getter.
  const firstScriptMatch = INDEX_HTML.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(firstScriptMatch, "index.html 缺少内联主题引导脚本");
  const sandbox = makeSandbox();
  assert.doesNotThrow(() => vm.runInContext(firstScriptMatch[1], sandbox, { filename: "index.html#bootstrap" }));
  assert.equal(sandbox.document.documentElement.dataset.themeReady, "");
  assert.equal(sandbox.document.documentElement.dataset.theme, "courtyard");
  assert.equal(sandbox.document.documentElement.dataset.density, "standard");

  // 2. Load theme.js + product-page.js and invoke theme/appearance setters under throwing storage getters.
  const themeSrc = fs.readFileSync(path.join(COTTAGE_DIR, "theme.js"), "utf8");
  const productSrc = fs.readFileSync(path.join(COTTAGE_DIR, "product-page.js"), "utf8");
  assert.doesNotThrow(() => {
    vm.runInContext(themeSrc, sandbox, { filename: "theme.js" });
    vm.runInContext(productSrc, sandbox, { filename: "product-page.js" });
    sandbox.window.CompanionProduct.setTheme("night");
    sandbox.window.CompanionProduct.setAppearance("density", "compact");
    sandbox.window.CompanionProduct.setFollowLight(true);
  });
});
