/* 极速开箱向导、旧版迁移拆分、防截断导览、三段式微词典、首帧 color-scheme 与品牌图标零闪烁契约测试。
 * 用 node --test tests/test_quickstart_tour_and_glossary.cjs 运行。 */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE, name), "utf8");

function makeEventHost() {
  const listeners = new Map();
  let html = "";
  return {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type) { listeners.delete(type); },
    querySelector() { return null; },
    fire(type, event) { listeners.get(type)?.(event); },
  };
}

test("legacy-migration-wizard.js 独立拆出且 setup-guide.js 瘦身并保留完整上游能力", () => {
  const legacySrc = readPage("legacy-migration-wizard.js");
  const setupSrc = readPage("setup-guide.js");
  assert.match(legacySrc, /window\.CompanionLegacyMigration\s*=/);
  assert.match(setupSrc, /window\.CompanionLegacyMigration/);
  assert.match(setupSrc, /data-setup-action="open-quickstart"/);
  assert.match(setupSrc, /data-setup-action="start-tour"/);
  assert.match(setupSrc, /configuredModelIdOf/);
  assert.match(setupSrc, /taskFieldChoice/);
  assert.ok(setupSrc.split(/\r?\n/).length < 2600, "setup-guide.js 拆分旧版迁移后行数应明显收敛");
});

test("极速开箱向导 4 步全流程：模型与多级备用链保护、称呼预览、自定义配置默认 keep_current、生态搭档自检", async () => {
  const calls = [];
  const navCalls = [];
  let doneCalled = 0;
  let switchFullCalled = 0;

  const statusPayload = {
    step: "complete",
    ready: true,
    binding: { confirmed: true, display_name: "核心管理员", participant_id: "u-1" },
    model: {
      provider_id: "claude-main",
      fallback_provider_id: "deepseek-fb",
      fallback_provider_ids: ["deepseek-fb", "gemini-fb"],
      providers: [
        { id: "claude-main", name: "claude-main", model: "claude-sonnet" },
        { id: "deepseek-fb", name: "deepseek-fb", model: "deepseek-chat" },
        { id: "gemini-fb", name: "gemini-fb", model: "gemini-2.5" },
      ],
    },
    profile_summary: {
      loaded: true,
      role_name: "林晚",
      default_nickname: "阿明",
      avatar_data_url: "",
      has_avatar: false,
      role_name_limit: 80,
      nickname_limit: 100,
    },
    preset_summary: {
      loaded: true,
      proactive: {
        enabled: true,
        automatic_enabled: true,
        proactive_intensity_preset: "balanced",
        max_contacts_24h: 11,
        quiet_enabled: true,
        quiet_start: "23:00",
        quiet_end: "08:00",
      },
      group_participation: {
        enable_group_social_context: true,
        enable_group_interjection: false,
      },
    },
    memory_companion: { state: "connected" },
    capabilities: {
      image: { ready: true, state: "ok", label: "已就绪 · NAI-V4", detail: "NAI-V4" },
      voice: { ready: false, state: "off", label: "未配置（可选）", detail: "" },
      laya: { ready: true, state: "ok", label: "已就绪 · AstrBot 原生", detail: "AstrBot 原生" },
    },
  };

  const sandbox = {
    window: {
      navigate: (...args) => navCalls.push(args),
      CompanionProduct: {
        role: () => ({ role_id: "r1", role_name: "林晚", config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config" }),
        relative: p => p.replace(/^\/astrbot_plugin_private_companion\//, ""),
        request: async (method, route, body) => {
          calls.push({ method, route, body });
          if (route === "setup/status") return statusPayload;
          if (route === "setup/model") return { status: statusPayload };
          if (method === "GET" && route.endsWith("/config")) {
            const sec = body?.sections;
            return {
              sections: {
                [sec]: {
                  edit_token: `tok-${sec}`,
                  fields: sec === "proactive.contact"
                    ? { enabled: {}, automatic_enabled: {}, proactive_intensity_preset: {}, max_contacts_24h: {}, quiet_enabled: {}, quiet_start: {}, quiet_end: {} }
                    : sec === "group_participation"
                      ? { enable_group_social_context: {}, enable_group_interjection: {} }
                      : {},
                },
              },
            };
          }
          return { ok: true };
        },
      },
    },
    crypto: { randomUUID: () => "uuid-fixed" },
    Promise, Set, Map, Array, Object, String, Number, RegExp, Math, Date, JSON,
  };
  vm.runInNewContext(readPage("quickstart-wizard.js"), sandbox);
  const api = sandbox.window.CompanionQuickstartWizard;
  assert.equal(api.STEPS.length, 4);
  assert.equal(api.PRESETS.length, 4);

  const host = makeEventHost();
  api.mount(host, { onDone: () => doneCalled++, onSwitchFull: () => switchFullCalled++ });
  await new Promise(r => setImmediate(r));

  // Step 1: shows primary, fallback, and preserved extra chain
  assert.match(host.innerHTML, /claude-main/);
  assert.match(host.innerHTML, /gemini-fb/);

  // Save Step 1 without touching fallback -> payload omits fallback_provider_id so multi-chain stays intact
  host.fire("click", { target: { closest: s => (s === "[data-qs-action]" ? { dataset: { qsAction: "save-model" } } : null) } });
  await new Promise(r => setImmediate(r));
  const modelCall = calls.find(c => c.route === "setup/model");
  assert.equal(modelCall.body.provider_id, "claude-main");
  assert.equal(Object.prototype.hasOwnProperty.call(modelCall.body, "fallback_provider_id"), false);

  // Step 2: live role name & nickname hydrated; unchanged skips redundant write
  assert.match(host.innerHTML, /林晚/);
  assert.match(host.innerHTML, /阿明/);
  host.fire("click", { target: { closest: s => (s === "[data-qs-action]" ? { dataset: { qsAction: "save-persona" } } : null) } });
  await new Promise(r => setImmediate(r));
  assert.equal(calls.filter(c => c.route.endsWith("/configure")).length, 0);

  // Step 3: custom config (max_contacts_24h=11) defaults to keep_current
  assert.match(host.innerHTML, /data-qs-preset="keep_current"/);
  assert.match(host.innerHTML, /已自定义 · 未套用模板/);
  // Apply keep_current -> advances to Step 4 without writing config
  host.fire("click", { target: { closest: s => (s === "[data-qs-action]" ? { dataset: { qsAction: "apply-preset" } } : null) } });
  await new Promise(r => setImmediate(r));
  assert.equal(calls.filter(c => c.route.endsWith("/configure")).length, 0);

  // Step 4: live ecosystem status rendered
  assert.match(host.innerHTML, /已连接就绪 · 我会牢牢记住你/);
  assert.match(host.innerHTML, /已就绪 · NAI-V4/);
  assert.match(host.innerHTML, /已就绪 · AstrBot 原生/);

  // Switch back to Step 3, choose gentle_daily, apply -> writes proactive.contact without touching model
  host.fire("click", { target: { closest: s => (s === "[data-qs-step]" ? { dataset: { qsStep: "3" } } : null) } });
  host.fire("click", { target: { closest: s => (s === "[data-qs-preset]" ? { dataset: { qsPreset: "gentle_daily" } } : null) } });
  host.fire("click", { target: { closest: s => (s === "[data-qs-action]" ? { dataset: { qsAction: "apply-preset" } } : null) } });
  await new Promise(r => setImmediate(r));
  const presetWrite = calls.find(c => c.route.endsWith("/configure"));
  assert.equal(presetWrite.body.section, "proactive.contact");
  assert.equal(presetWrite.body.changes.max_contacts_24h, 4);

  // Finish navigates home
  host.fire("click", { target: { closest: s => (s === "[data-qs-action]" ? { dataset: { qsAction: "finish" } } : null) } });
  assert.equal(doneCalled, 1);
  assert.deepEqual(navCalls, [["life", "home"]]);

  api.unmount();
  assert.equal(switchFullCalled, 0);
});

test("CompanionTour 防截断定位、Escape 阻止冒泡并恢复焦点、文案零重复轻松开关", () => {
  let focusedBack = 0;
  let scrolledIntoView = 0;
  let stopPropCalls = 0;
  const opener = { isConnected: true, focus() { focusedBack++; } };
  const targetRect = { top: 680, bottom: 780, left: 20, right: 200, width: 180, height: 100 };
  const targetEl = {
    getBoundingClientRect: () => targetRect,
    scrollIntoView: () => { scrolledIntoView++; },
    closest: sel => (sel.includes(".rail") ? {} : null),
    parentElement: null,
  };
  const cardEl = {
    style: {},
    dataset: {},
    getBoundingClientRect: () => ({ width: 340, height: 240 }),
  };
  const spotEl = { style: {}, hidden: false };
  const backdropEl = { classList: { toggle() {} } };
  let layerNode = null;
  const docListeners = new Map();
  const winListeners = new Map();
  const storage = new Map();
  const document = {
    activeElement: opener,
    documentElement: { dataset: { motion: "full" } },
    body: { appendChild(el) { layerNode = el; } },
    querySelector: () => targetEl,
    createElement: () => ({
      className: "",
      dataset: {},
      style: {},
      innerHTML: "",
      addEventListener() {},
      removeEventListener() {},
      remove() { layerNode = null; },
      querySelector(sel) {
        if (sel === "[data-tour-card]") return cardEl;
        if (sel === "[data-tour-spotlight]") return spotEl;
        if (sel === "[data-tour-backdrop]") return backdropEl;
        return null;
      },
    }),
    addEventListener(type, fn) { docListeners.set(type, fn); },
    removeEventListener(type) { docListeners.delete(type); },
  };
  const win = {
    innerWidth: 375,
    innerHeight: 812,
    localStorage: { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v) },
    matchMedia: () => ({ matches: false }),
    addEventListener(type, fn) { winListeners.set(type, fn); },
    removeEventListener(type) { winListeners.delete(type); },
  };
  const sandbox = { window: win, document, Object, Array, Number, String, Math, Boolean, setTimeout, clearTimeout };
  vm.runInNewContext(readPage("companion-tour.js"), sandbox);
  const tour = sandbox.window.CompanionTour;

  // No duplicate easy/expert toggle copy in tour steps
  for (const step of tour.STEPS) {
    assert.doesNotMatch(step.title + step.body, /轻松模式|专家模式/);
  }

  assert.equal(tour.start(0), true);
  assert.equal(tour.isActive(), true);
  assert.ok(layerNode);
  const leftPx = parseInt(cardEl.style.left, 10);
  const topPx = parseInt(cardEl.style.top, 10);
  assert.ok(leftPx >= 16 && leftPx + 340 <= 375 + 1, `卡片横坐标越界: left=${leftPx}`);
  assert.ok(topPx >= 16 && topPx + 240 <= 812 - 16, `卡片纵坐标越界: top=${topPx}`);
  assert.ok(scrolledIntoView >= 0);

  // Escape closes tour, stops propagation, and restores focus to opener
  docListeners.get("keydown")({
    key: "Escape",
    preventDefault() {},
    stopPropagation() { stopPropCalls++; },
  });
  assert.equal(tour.isActive(), false);
  assert.equal(stopPropCalls, 1);
  assert.equal(focusedBack, 1);
});

test("三段式微词典 CompanionGlossary 可独立工作且绝不造重复 easy/expert 开关", () => {
  const wbSrc = readPage("workbench-page.js");
  const prodSrc = readPage("product-page.js");
  const appSrc = readPage("appearance-page.js");
  const indexHtml = readPage("index.html");

  // Ensure no duplicate easy/expert toggle overlaps the 3-tier progressive config view
  assert.doesNotMatch(wbSrc, /window\.CompanionUiMode|companion-v2-ui-mode|wb-advanced-fold/);
  assert.doesNotMatch(prodSrc, /uiModeKey|setUiMode|uiModeState|companion-v2-ui-mode/);
  assert.doesNotMatch(appSrc, /data-ap-ui-mode|CompanionUiMode/);
  assert.doesNotMatch(indexHtml, /companion-v2-ui-mode/);
  // Clean passive hook for 3-tier progressive config views
  assert.match(wbSrc, /companion:config-tier-changed/);

  const sandbox = {
    window: { addEventListener() {}, removeEventListener() {}, matchMedia: () => ({ matches: false }) },
    document: { documentElement: { dataset: {} } },
    Set, Map, Object, Array, String, Number, RegExp, Math, Date, JSON, Promise, Error, setTimeout, clearTimeout,
  };
  vm.runInNewContext(wbSrc, sandbox);
  const glossary = sandbox.window.CompanionGlossary;
  assert.ok(glossary, "应导出 window.CompanionGlossary");
  assert.equal(Object.keys(glossary.GLOSSARY).length, 13);
  for (const [key, entry] of Object.entries(glossary.GLOSSARY)) {
    assert.ok(entry.what && entry.rec && entry.when, `${key} 缺少三段式说明`);
  }
  assert.equal(glossary.glossaryOf("unknown_key"), null);
  assert.equal(glossary.has("max_contacts_24h"), true);
});

test("首帧内联脚本同步夜间 color-scheme 与 theme-color，无障碍减动效与零原生弹窗门禁", () => {
  const indexHtml = readPage("index.html");
  assert.match(indexHtml, /<meta name="theme-color" content="#eef3ec">/);
  assert.match(indexHtml, /html\[data-theme="night"\].*color-scheme:\s*dark/);

  // Extract and execute the inline theme bootstrap script under night, walnut, courtyard, and throwing localStorage
  const scriptMatches = [...indexHtml.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  const themeBoot = scriptMatches.find(m => m[1].includes("companion-v2-theme"))[1];

  function runBoot(savedTheme, throwStorage = false) {
    const metas = {
      "color-scheme": { content: "light", setAttribute(k, v) { if (k === "content") this.content = v; } },
      "theme-color": { content: "#eef3ec", setAttribute(k, v) { if (k === "content") this.content = v; } },
    };
    const root = { dataset: {}, style: {} };
    const ctx = {
      document: {
        documentElement: root,
        querySelector: sel => {
          if (sel.includes("color-scheme")) return metas["color-scheme"];
          if (sel.includes("theme-color")) return metas["theme-color"];
          return null;
        },
      },
      localStorage: {
        getItem(k) {
          if (throwStorage) throw new Error("SecurityError");
          return k === "companion-v2-theme" ? savedTheme : null;
        },
      },
      Object,
    };
    vm.runInNewContext(themeBoot, ctx);
    return { root, metas };
  }

  const night = runBoot("night");
  assert.equal(night.root.dataset.theme, "night");
  assert.equal(night.root.style.colorScheme, "dark");
  assert.equal(night.metas["color-scheme"].content, "dark");
  assert.equal(night.metas["theme-color"].content, "#15171f");

  const walnut = runBoot("walnut");
  assert.equal(walnut.root.style.colorScheme, "dark");
  assert.equal(walnut.metas["color-scheme"].content, "dark");
  assert.equal(walnut.metas["theme-color"].content, "#1d1a16");

  const courtyard = runBoot("courtyard");
  assert.equal(courtyard.root.style.colorScheme, "light");
  assert.equal(courtyard.metas["color-scheme"].content, "light");
  assert.equal(courtyard.metas["theme-color"].content, "#eef3ec");

  const sandboxed = runBoot("night", true);
  assert.equal(sandboxed.root.dataset.themeReady, "", "沙箱抛 SecurityError 时仍需安全放行 themeReady");

  // Static gates on added/modified JS & CSS files
  for (const jsFile of [
    "quickstart-wizard.js",
    "companion-tour.js",
    "legacy-migration-wizard.js",
    "setup-guide.js",
    "brand-icon.js",
    "workbench-page.js",
    "appearance-page.js",
    "product-page.js",
    "app.js",
    "models-page.js",
  ]) {
    const src = readPage(jsFile);
    assert.doesNotMatch(src, /(?:window\.)?\b(?:alert|confirm|prompt)\s*\(/, `${jsFile} 不得调用原生 alert/confirm/prompt`);
  }

  for (const cssFile of ["quickstart-wizard.css", "companion-tour.css", "brand-icon.css", "setup-guide.css", "workbench.css"]) {
    const css = readPage(cssFile);
    assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/, `${cssFile} 不得含硬编码 hex`);
    assert.match(css, /@media\s*\(prefers-reduced-motion:\s*reduce\)/, `${cssFile} 必须支持 prefers-reduced-motion: reduce`);
  }

  // 12-hex content hashes present in index.html
  for (const asset of [
    "legacy-migration-wizard.js",
    "quickstart-wizard.js",
    "companion-tour.js",
    "setup-guide.js",
    "brand-icon.js",
    "appearance-page.js",
    "workbench-page.js",
    "product-page.js",
    "app.js",
  ]) {
    assert.match(indexHtml, new RegExp(`${asset.replace(".", "\\.")}\\?v=[0-9a-f]{12}`), `${asset} 缺少 12 位内容哈希`);
  }
});

test("CompanionTour 侧栏外观步骤优先聚光 [data-shell-section=\"appearance\"] 而非回退到整条 #shellNav", () => {
  const appearanceBtn = {
    getBoundingClientRect: () => ({ top: 420, bottom: 456, left: 12, right: 204, width: 192, height: 36 }),
    scrollIntoView() {},
    closest: sel => (sel.includes(".rail") ? {} : null),
    parentElement: null,
  };
  const shellNav = {
    getBoundingClientRect: () => ({ top: 60, bottom: 720, left: 0, right: 220, width: 220, height: 660 }),
    scrollIntoView() {},
    closest: sel => (sel.includes(".rail") ? {} : null),
    parentElement: null,
  };
  const spotEl = { style: {}, hidden: false };
  const cardEl = { style: {}, dataset: {}, getBoundingClientRect: () => ({ width: 320, height: 200 }) };
  const backdropEl = { classList: { toggle() {} } };
  const doc = {
    activeElement: null,
    documentElement: { dataset: { motion: "full" } },
    body: { appendChild() {} },
    querySelector(sel) {
      if (sel === '[data-shell-section="appearance"]') return appearanceBtn;
      if (sel === "#shellNav") return shellNav;
      // Simulate real DOM document-order matching when given a combined selector list
      if (sel.includes("#shellNav")) return shellNav;
      return null;
    },
    createElement: () => ({
      className: "",
      dataset: {},
      style: {},
      innerHTML: "",
      addEventListener() {},
      removeEventListener() {},
      remove() {},
      querySelector(sel) {
        if (sel === "[data-tour-card]") return cardEl;
        if (sel === "[data-tour-spotlight]") return spotEl;
        if (sel === "[data-tour-backdrop]") return backdropEl;
        return null;
      },
    }),
    addEventListener() {},
    removeEventListener() {},
  };
  const win = {
    innerWidth: 1280,
    innerHeight: 800,
    localStorage: { getItem: () => null, setItem() {} },
    matchMedia: () => ({ matches: false }),
    addEventListener() {},
    removeEventListener() {},
  };
  const sandbox = { window: win, document: doc, Object, Array, Number, String, Math, Boolean, setTimeout, clearTimeout };
  vm.runInNewContext(readPage("companion-tour.js"), sandbox);
  const tour = sandbox.window.CompanionTour;

  assert.match(tour.STEPS[2].selector, /\[data-shell-section="appearance"\]/);
  assert.equal(tour.start(1), true);
  // Spotlight must frame the 36px-tall appearance button (height ~48px with pad), NOT the 660px-tall #shellNav!
  const spotHeight = parseInt(spotEl.style.height, 10);
  assert.ok(spotHeight > 0 && spotHeight < 100, `聚光高度应紧贴侧栏外观按钮而非整个侧栏: height=${spotHeight}`);
  tour.stop(false);
});
