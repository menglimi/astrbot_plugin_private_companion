/*
 * QQ 空间拓展区块（行动页）交互式快捷定位、扁平化编辑布局与移动端适配回归护栏。
 *
 * 锁定关键契约：
 *   1. 「能力开关」4 项开关 + 顶部开启统计徽章、「频控与主题策略」2 项策略 + 已启用主题徽章 +
 *      全部频控指标芯片均为真实 <button type="button">，带有精确的 section/field 定位属性与无障碍标签；
 *   2. 点击任一快捷定位芯片可同步切换配置工作台模块标签、滚动定位（尊重减弱动态效果）、
 *      聚焦精确控件并触发 .is-search-target 高亮脉冲；在途态（busy=true）与条件隐藏字段回退均可正常工作；
 *   3. #qzoneConfigWorkspace 使用无外框 .action-qzone-config 并以全模块 navigationLimit 挂载，
 *      消除外层多层嵌套套娃与 11 组设置纵向瀑布流；
 *   4. 离家态迷你画中画底部留白（--shell-pip-h）、移动端（<=700px / <=380px）单列回落、
 *      >=38px 触控热区、零横向溢出与减弱动态效果均完整覆盖。
 *
 * 用 node --test 运行。
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const read = (name) => fs.readFileSync(path.join(PAGE, name), "utf8");

function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, "");
}

function loadAppRuntime() {
  const APP = read("app.js");
  const listeners = new Map();
  const elementsById = new Map();
  const makeClassList = (initial = []) => {
    const set = new Set(initial);
    return {
      add: (...names) => names.forEach((n) => set.add(n)),
      remove: (...names) => names.forEach((n) => set.delete(n)),
      toggle: (name, force) => {
        if (force === undefined) {
          if (set.has(name)) { set.delete(name); return false; }
          set.add(name); return true;
        }
        if (force) set.add(name); else set.delete(name);
        return Boolean(force);
      },
      contains: (name) => set.has(name),
    };
  };
  const makeEl = (overrides = {}) => ({
    id: "",
    tagName: "DIV",
    dataset: {},
    style: {},
    hidden: false,
    open: false,
    value: "",
    textContent: "",
    innerHTML: "",
    offsetWidth: 100,
    tabIndex: 0,
    classList: makeClassList(),
    addEventListener: () => {},
    removeEventListener: () => {},
    setAttribute: () => {},
    removeAttribute: () => {},
    getAttribute: () => null,
    hasAttribute: () => false,
    matches: () => false,
    closest: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    focus: () => {},
    click: () => {},
    scrollIntoView: () => {},
    ...overrides,
  });

  const documentElement = makeEl({ dataset: { motion: "full" } });
  const body = makeEl();
  const document = {
    readyState: "complete",
    hidden: false,
    documentElement,
    head: makeEl(),
    body,
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener: () => {},
    getElementById: (id) => elementsById.get(id) || null,
    querySelector: (sel) => {
      const m = /^#([\w-]+)$/.exec(String(sel || "").trim());
      return m ? (elementsById.get(m[1]) || null) : null;
    },
    querySelectorAll: () => [],
    createElement: () => makeEl(),
  };

  let reducedMedia = false;
  const editorCalls = [];
  const window = {
    document,
    console,
    navigator: { language: "zh-CN" },
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    sessionStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    addEventListener: () => {},
    removeEventListener: () => {},
    matchMedia: () => ({ matches: reducedMedia, addEventListener: () => {}, removeEventListener: () => {} }),
    location: { hash: "", href: "http://localhost/", search: "", pathname: "/" },
    history: { replaceState: () => {}, pushState: () => {} },
    innerWidth: 1440,
    innerHeight: 900,
    getComputedStyle: () => ({ getPropertyValue: () => "" }),
    requestAnimationFrame: (cb) => { cb(0); return 0; },
    cancelAnimationFrame: () => {},
    setTimeout: () => ({ unref() {} }),
    clearTimeout: () => {},
    setInterval: () => 0,
    clearInterval: () => {},
    CompanionProduct: {
      role: () => null,
      roleLabel: () => "",
      scopeKey: () => "",
      appearance: () => ({ motion: "full" }),
      targets: () => [],
      manifest: null,
      connect: () => new Promise(() => {}),
      capability: () => null,
      statusLabel: () => "",
    },
    CompanionShell: { section: "action", selectSection: () => {}, selectView: () => {}, selectFurniture: () => {} },
    CompanionConfigEditors: {
      spec: { qzone: { sections: Array.from({ length: 11 }, (_, i) => ({ id: `s${i}` })) } },
      create(kinds, getRoot, views, endpoint) {
        editorCalls.push({ kinds, root: getRoot(), views, endpoint });
        return { restore() {}, paint() {}, read() {}, unmount() {} };
      },
    },
  };

  const context = vm.createContext({
    window,
    document,
    console,
    navigator: window.navigator,
    localStorage: window.localStorage,
    sessionStorage: window.sessionStorage,
    location: window.location,
    history: window.history,
    setTimeout: window.setTimeout,
    clearTimeout: window.clearTimeout,
    setInterval: window.setInterval,
    clearInterval: window.clearInterval,
    queueMicrotask,
    structuredClone,
    requestAnimationFrame: window.requestAnimationFrame,
    cancelAnimationFrame: window.cancelAnimationFrame,
    matchMedia: window.matchMedia,
    getComputedStyle: window.getComputedStyle,
    Intl,
    URL,
    URLSearchParams,
    TextEncoder,
    TextDecoder,
    crypto: require("node:crypto").webcrypto,
  });

  try {
    vm.runInContext(APP, context, { filename: "app.js" });
  } catch (error) {
    assert.match(error.message, /addEventListener/, `app.js 顶层加载异常：${error.message}`);
  }

  return {
    context,
    document,
    documentElement,
    body,
    elementsById,
    listeners,
    editorCalls,
    makeEl,
    makeClassList,
    setReducedMedia: (flag) => { reducedMedia = Boolean(flag); },
    run: (code) => vm.runInContext(code, context),
  };
}

function buildMockWorkbench(rt) {
  const state = {
    activeSection: "switches",
    clickedTabs: [],
    scrolls: [],
    focused: [],
  };

  const makeTab = (sectionId) => ({
    dataset: { wbSection: sectionId },
    getAttribute(attr) {
      if (attr === "aria-selected") return String(state.activeSection === sectionId);
      return null;
    },
    click() {
      state.clickedTabs.push(sectionId);
      state.activeSection = sectionId;
    },
  });

  const makeField = (fieldName, { hidden = false } = {}) => {
    const row = rt.makeEl({
      hidden,
      dataset: { wbRow: fieldName },
      classList: rt.makeClassList(["wb-field"]),
    });
    const control = rt.makeEl({
      tagName: "INPUT",
      dataset: { wbField: fieldName },
      matches: (sel) => sel.includes("input"),
      closest: (sel) => (sel.includes(".wb-field") ? row : null),
      scrollIntoView(opts) { state.scrolls.push({ field: fieldName, opts }); },
      focus(opts) { state.focused.push({ field: fieldName, opts }); },
    });
    return { row, control };
  };

  const sectionIds = ["switches", "throttle", "life", "topics", "life_documentary", "emotion_reflection"];
  const tabs = sectionIds.map(makeTab);
  const fields = {
    enabled: makeField("enabled"),
    like_enabled: makeField("like_enabled"),
    comment_enabled: makeField("comment_enabled"),
    publish_enabled: makeField("publish_enabled"),
    feed_recent_posts: makeField("feed_recent_posts"),
    action_min_interval_minutes: makeField("action_min_interval_minutes"),
    max_actions_per_tick: makeField("max_actions_per_tick"),
    daily_limits_enabled: makeField("daily_limits_enabled"),
    publish_max_daily: makeField("publish_max_daily"),
    topic_auto_enabled: makeField("topic_auto_enabled"),
    topic_require_confirmation: makeField("topic_require_confirmation"),
    life_documentary_enabled: makeField("life_documentary_enabled"),
  };
  const groups = Object.fromEntries(sectionIds.map((id) => {
    const el = rt.makeEl({
      dataset: { wbGroup: id },
      classList: rt.makeClassList(["wb-group"]),
      scrollIntoView(opts) { state.scrolls.push({ group: id, opts }); },
      focus(opts) { state.focused.push({ group: id, opts }); },
    });
    return [id, el];
  }));

  const root = rt.makeEl({
    id: "qzoneConfigWorkspace",
    querySelector(sel) {
      if (sel === '[data-config-host="qzone"]') return root;
      const panelGroup = /^\[data-wb-section-panel="([^"]+)"\] \.wb-group$/.exec(sel);
      if (panelGroup) return groups[panelGroup[1]] || null;
      return null;
    },
    querySelectorAll(sel) {
      if (sel === "[data-wb-section]") return tabs;
      if (sel === "[data-wb-group]") return Object.values(groups);
      if (sel === "[data-wb-field]") return Object.values(fields).map((item) => item.control);
      return [];
    },
  });

  rt.elementsById.set("qzoneConfigWorkspace", root);
  return { root, state, fields, groups };
}

test("能力开关、主题策略与频控芯片均渲染为带精确目标属性的可点击按钮", () => {
  const rt = loadAppRuntime();
  const sampleStatus = {
    installed: true,
    active: true,
    role_enabled: true,
    invoke_granted: true,
    publish_granted: true,
    package_version: "1.0.0",
    credential: { state: "unknown", source: "none", uin_masked: "", reason: "" },
    consented: {
      "qzone.feed.read": true,
      "qzone.post.like": true,
      "qzone.post.comment": true,
      "qzone.post.publish": true,
    },
    runtime: {
      settings: {
        enabled: true,
        like_enabled: true,
        comment_enabled: true,
        publish_enabled: true,
        feed_recent_posts: 10,
        action_min_interval_minutes: 30,
        max_actions_per_tick: 1,
        daily_limits_enabled: false,
        topic_auto_enabled: true,
        topic_require_confirmation: false,
      },
    },
    catalogue: {
      topics: [
        { id: "life_documentary", label: "生活纪实类", scenes: ["conversation"] },
        { id: "emotion_reflection", label: "情绪感悟类", scenes: ["conversation"] },
      ],
      scenes: { conversation: "对话" },
    },
  };
  rt.run(`qzoneState.status = ${JSON.stringify(sampleStatus)};`);
  const html = rt.run("qzoneStatusMarkup(qzoneState.status, true)");

  // 能力开关：顶部开启计数徽章 + 4 项开关均为 <button> 且带准确 field
  assert.match(html, /<button[^>]*class="action-qzone-tile-metric is-interactive is-ok"[^>]*data-qzone-jump-section="switches"[^>]*data-qzone-jump-field="enabled"/);
  for (const [label, field] of [
    ["总开关", "enabled"],
    ["点赞", "like_enabled"],
    ["回复", "comment_enabled"],
    ["发说说", "publish_enabled"],
  ]) {
    const pattern = new RegExp(
      `<button[^>]*type="button"[^>]*class="action-qzone-switch-item is-interactive[^"]*"[^>]*data-qzone-jump-section="switches"[^>]*data-qzone-jump-field="${field}"[^>]*>[\\s\\S]*?${label}[\\s\\S]*?<\\/button>`,
    );
    assert.match(html, pattern, `开关「${label}」应渲染为指向 ${field} 的交互按钮`);
  }

  // 频控与主题策略：顶部已启用主题徽章 + 2 项策略按钮 + 4 项原子频控芯片按钮
  assert.match(
    html,
    /<button[^>]*class="action-qzone-tile-metric is-interactive is-ok"[^>]*data-qzone-jump-section="life_documentary"[^>]*data-qzone-jump-fallback="topics"[^>]*data-qzone-jump-field="life_documentary_enabled"[^>]*>[\s\S]*?已启用主题 2 个[\s\S]*?<\/button>/,
  );
  assert.match(html, /<button[^>]*class="action-qzone-policy-item is-interactive"[^>]*data-qzone-jump-section="topics"[^>]*data-qzone-jump-field="topic_auto_enabled"[^>]*>[\s\S]*?模型自行发布[\s\S]*?<\/button>/);
  assert.match(html, /<button[^>]*class="action-qzone-policy-item is-interactive"[^>]*data-qzone-jump-section="topics"[^>]*data-qzone-jump-field="topic_require_confirmation"[^>]*>[\s\S]*?主题人工确认[\s\S]*?<\/button>/);

  for (const [section, field, text] of [
    ["switches", "feed_recent_posts", "每次读取动态 10 条"],
    ["throttle", "action_min_interval_minutes", "同类动作最短间隔 30 分钟"],
    ["throttle", "max_actions_per_tick", "每轮最多动作 1 个"],
    ["throttle", "daily_limits_enabled", "每日说说次数 无限"],
  ]) {
    const pattern = new RegExp(
      `<button[^>]*type="button"[^>]*class="action-qzone-limit-chip"[^>]*data-qzone-jump-section="${section}"[^>]*data-qzone-jump-field="${field}"[^>]*><span>${text}<\\/span><\\/button>`,
    );
    assert.match(html, pattern, `频控芯片「${text}」应指向 ${section}/${field}`);
  }

  // 开启每日上限时，芯片精准切向 publish_max_daily
  const capped = rt.run("qzoneLimitsMarkup({daily_limits_enabled:true,publish_max_daily:3})");
  assert.match(
    capped,
    /<button[^>]*class="action-qzone-limit-chip"[^>]*data-qzone-jump-section="throttle"[^>]*data-qzone-jump-field="publish_max_daily"[^>]*><span>每日最多说说 3 条<\/span><\/button>/,
  );

  // 凭据未检查时带内联「立即刷新」快捷入口，同时保留原有说明文案
  assert.match(html, /刷新凭据或读一次空间即可确认/);
  assert.match(html, /class="action-qzone-inline-link"[^>]*data-qzone-action="refresh-credentials"[^>]*><span>立即刷新<\/span>/);

  // 未授权全量能力时，授权卡片显示内联「去授权」快捷入口
  const partialConsent = rt.run(`qzoneConsentMarkup(${JSON.stringify({
    ...sampleStatus,
    consented: { "qzone.feed.read": true },
    publish_granted: false,
  })})`);
  assert.match(partialConsent, /class="action-qzone-inline-link"[^>]*data-qzone-action="authorize"[^>]*><span>去授权<\/span>/);
});

test("点击快捷定位芯片会切换分区、滚动、聚焦并触发高亮，且遵守减弱动态与隐藏回退", () => {
  const rt = loadAppRuntime();
  const wb = buildMockWorkbench(rt);

  // 1. 跨模块跳转到「发布节流 -> action_min_interval_minutes」
  const jumpedThrottle = rt.run(`qzoneJumpToSetting({section:'throttle',field:'action_min_interval_minutes'})`);
  assert.equal(jumpedThrottle, true);
  assert.deepEqual(wb.state.clickedTabs, ["throttle"]);
  assert.equal(wb.state.activeSection, "throttle");
  assert.equal(wb.state.focused.at(-1).field, "action_min_interval_minutes");
  assert.deepEqual(JSON.parse(JSON.stringify(wb.state.scrolls.at(-1))), {
    field: "action_min_interval_minutes",
    opts: { behavior: "smooth", block: "center" },
  });
  assert.equal(wb.fields.action_min_interval_minutes.row.classList.contains("is-search-target"), true);

  // 2. 点击「已启用主题 N 个」切到对应主题模块并高亮启用开关
  const jumpedTopic = rt.run(`qzoneJumpToSetting({section:'life_documentary',field:'life_documentary_enabled',fallbackSection:'topics'})`);
  assert.equal(jumpedTopic, true);
  assert.equal(wb.state.activeSection, "life_documentary");
  assert.equal(wb.state.focused.at(-1).field, "life_documentary_enabled");
  assert.equal(wb.fields.life_documentary_enabled.row.classList.contains("is-search-target"), true);

  // 3. 未知自定义主题 ID 自动回退到 fallbackSection ('topics')
  const jumpedFallback = rt.run(`qzoneJumpToSetting({section:'custom_unknown_topic',field:'custom_unknown_topic_enabled',fallbackSection:'topics'})`);
  assert.equal(jumpedFallback, true);
  assert.equal(wb.state.activeSection, "topics");
  assert.equal(wb.state.focused.at(-1).group, "topics");

  // 4. 条件隐藏字段（publish_max_daily 在关闭每日上限草稿态被隐藏）优雅回退到 daily_limits_enabled
  wb.fields.publish_max_daily.row.hidden = true;
  const jumpedHidden = rt.run(`qzoneJumpToSetting({section:'throttle',field:'publish_max_daily'})`);
  assert.equal(jumpedHidden, true);
  assert.equal(wb.state.focused.at(-1).field, "daily_limits_enabled");

  // 5. 减弱动态效果（data-motion="off"）时使用 instant 滚动
  rt.documentElement.dataset.motion = "off";
  rt.run(`qzoneJumpToSetting({section:'switches',field:'like_enabled'})`);
  assert.deepEqual(JSON.parse(JSON.stringify(wb.state.scrolls.at(-1))), {
    field: "like_enabled",
    opts: { behavior: "instant", block: "center" },
  });

  // 6. 在途态（qzoneState.busy = true）下通过全局点击委托仍可响应只读快捷定位
  rt.run("qzoneState.busy = true;");
  const clickListeners = rt.listeners.get("click") || [];
  assert.ok(clickListeners.length > 0, "app.js 应注册全局点击事件委托");
  const fakeButton = rt.makeEl({
    tagName: "BUTTON",
    dataset: { qzoneJumpSection: "topics", qzoneJumpField: "topic_require_confirmation" },
  });
  fakeButton.closest = (sel) => (sel === "button,a" ? fakeButton : null);
  clickListeners[0]({ target: fakeButton, preventDefault() {} });
  assert.equal(wb.state.activeSection, "topics");
  assert.equal(wb.state.focused.at(-1).field, "topic_require_confirmation");
});

test("配置区去重外层套娃框并启用全模块侧栏导航，不再把 11 组设置摊成瀑布流", () => {
  const rt = loadAppRuntime();
  const configHtml = rt.run("qzoneConfigMarkup()");
  assert.match(configHtml, /class="action-qzone-config"/, "配置区应使用无外框 .action-qzone-config 容器");
  assert.doesNotMatch(configHtml, /class="action-qzone-block"/, "配置区不应再多套一层 .action-qzone-block 边框盒");

  const workspace = rt.makeEl({ id: "qzoneConfigWorkspace" });
  rt.elementsById.set("qzoneConfigWorkspace", workspace);
  rt.run("mountQzoneConfigEditor()");
  assert.equal(rt.editorCalls.length, 1);
  assert.deepEqual(Array.from(rt.editorCalls[0].kinds), ["qzone"]);
  assert.equal(rt.editorCalls[0].views.qzone.navigationLimit, 11, "应透传全部分区数，启用侧栏/横条模块导航");
});

test("action-page.css 锁定扁平容器、画中画留白、移动端 >=38px 触控芯片与零硬编码色值", () => {
  const css = stripComments(read("action-page.css"));
  const bundle = stripComments(read("subpages-bundle.css"));

  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/, "action-page.css 禁止硬编码十六进制色值");
  assert.doesNotMatch(css, /\b(?:rgba?|hsla?)\(/, "action-page.css 禁止硬编码颜色函数");

  // 扁平化无框配置容器
  assert.match(css, /\.action-qzone-config\s*\{[^}]*border:\s*0[^}]*background:\s*transparent/);

  // 交互定位芯片与跳动箭头提示
  assert.match(css, /\.action-qzone-switch-item\.is-interactive:hover/);
  assert.match(css, /\.action-qzone-policy-item\.is-interactive:hover/);
  assert.match(css, /\.action-qzone-limit-chip:hover/);
  assert.match(css, /\.action-qzone-tile-metric\.is-interactive:hover/);

  // 离家态画中画底部与滚动定位留白
  assert.match(css, /#homeShell\[data-away="true"\]\s+\.action-page\s*\{[^}]*--shell-pip-h/);
  assert.match(css, /#homeShell\[data-away="true"\]\[data-pip-collapsed="true"\]\s+\.action-page/);
  assert.match(css, /scroll-margin-bottom:\s*calc\(var\(--sp-6\)\s*\+\s*var\(--shell-pip-h/);

  // 移动端单列、>=38px 触控热区、安全区与 380px 防溢出换行
  assert.match(css, /@media\s*\(max-width:\s*700px\)\s*\{[\s\S]*?env\(safe-area-inset-bottom/);
  assert.match(css, /@media\s*\(max-width:\s*700px\)\s*\{[\s\S]*?\.action-qzone-switch-item\s*\{[^}]*min-height:\s*40px/);
  assert.match(css, /@media\s*\(max-width:\s*700px\)\s*\{[\s\S]*?\.action-qzone-policy-item\s*\{[^}]*min-height:\s*40px/);
  assert.match(css, /@media\s*\(max-width:\s*700px\)\s*\{[\s\S]*?\.action-qzone-limit-chip\s*\{[^}]*min-height:\s*38px/);
  assert.match(css, /@media\s*\(max-width:\s*700px\)\s*\{[\s\S]*?\.action-qzone-tile-metric\.is-interactive\s*\{[^}]*min-height:\s*38px/);
  assert.match(css, /@media\s*\(max-width:\s*380px\)\s*\{[\s\S]*?\.action-qzone-limit-chip\s*\{[^}]*white-space:\s*normal/);

  // 减弱动态效果必须同时禁掉位移动画
  assert.match(css, /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[\s\S]*?transform:\s*none\s*!important/);
  assert.match(css, /:root:is\(\[data-motion="off"\],\[data-motion="low"\]\)\s+\.action-qzone[\s\S]*?transform:\s*none\s*!important/);

  // bundle.css 已同步包含新样式
  assert.match(bundle, /\.action-qzone-limit-chip\s*\{/);
  assert.match(bundle, /\.action-qzone-config\s*\{/);
});
