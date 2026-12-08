/* Regression suite for global search cold-start completeness, jump reliability,
 * 3-layer hidden-state penetrator, iframe Ctrl+K / '/', IME & two-stage Esc,
 * and runtime-probed Command Palette empty state + safe inline preference toggles. */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function createFakeEl(tag = "DIV", extra = {}) {
  const attrs = new Map();
  const listeners = new Map();
  const classSet = new Set(extra.classes || []);
  const el = {
    tagName: tag.toUpperCase(),
    id: extra.id || "",
    value: extra.value || "",
    hidden: Boolean(extra.hidden),
    open: Boolean(extra.open),
    isConnected: extra.isConnected !== false,
    scrollTop: extra.scrollTop ?? 0,
    tabIndex: 0,
    textContent: "",
    innerHTML: "",
    dataset: { ...(extra.dataset || {}) },
    style: {},
    parentElement: extra.parentElement || null,
    children: [],
    classList: {
      add(...xs) { xs.forEach(x => classSet.add(x)); },
      remove(...xs) { xs.forEach(x => classSet.delete(x)); },
      contains(x) { return classSet.has(x); },
      toggle(x, force) {
        const next = force === undefined ? !classSet.has(x) : Boolean(force);
        if (next) classSet.add(x); else classSet.delete(x);
        return next;
      },
    },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    hasAttribute(k) { return attrs.has(k); },
    removeAttribute(k) { attrs.delete(k); },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type);
      if (list) listeners.set(type, list.filter(f => f !== fn));
    },
    dispatch(type, event = {}) {
      const ev = { target: el, currentTarget: el, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() {}, ...event };
      for (const fn of (listeners.get(type) || []).slice()) fn(ev);
      return ev;
    },
    focus() { el._focused = true; },
    blur() { el._focused = false; },
    click() { el._clicked = (el._clicked || 0) + 1; },
    scrollIntoView(opts) { el._scrolled = opts || true; },
    close() { el.open = false; },
    showModal() { el.open = true; },
    matches(sel) {
      if (sel.includes("button") && el.tagName === "BUTTON") return true;
      if (sel.includes("input") && el.tagName === "INPUT") return true;
      if (sel.includes("select") && el.tagName === "SELECT") return true;
      if (sel.includes("textarea") && el.tagName === "TEXTAREA") return true;
      return false;
    },
    closest(sel) {
      let cur = el;
      while (cur) {
        if (sel === "[hidden]" && cur.hidden) return cur;
        if (sel === "dialog" && cur.tagName === "DIALOG") return cur;
        if (sel === "details" && cur.tagName === "DETAILS") return cur;
        if (sel.startsWith(".") && cur.classList?.contains(sel.slice(1))) return cur;
        if (sel.includes(",") && sel.split(",").some(part => {
          const p = part.trim();
          return p.startsWith(".") && cur.classList?.contains(p.slice(1));
        })) return cur;
        cur = cur.parentElement;
      }
      return null;
    },
    querySelector: () => null,
    querySelectorAll: () => [],
    appendChild(child) { this.children.push(child); return child; },
    insertBefore(child) { this.children.unshift(child); return child; },
    insertAdjacentHTML(_pos, html) { el._inserted = (el._inserted || "") + html; },
    remove() { el._removed = true; },
    ...extra,
  };
  return el;
}

function loadAppContext({ loadLazy = true, withOptionalCapabilities = false, viewMode = "full", initialTier = "expert" } = {}) {
  const storageMap = new Map();
  const localStorage = {
    getItem: k => (storageMap.has(k) ? storageMap.get(k) : null),
    setItem: (k, v) => storageMap.set(k, String(v)),
    removeItem: k => storageMap.delete(k),
  };
  const toasts = [];
  const navigated = [];
  const domNodes = new Map();
  const dialog = createFakeEl("DIALOG", { id: "searchDialog", classes: ["search-dialog"] });
  const input = createFakeEl("INPUT", { id: "globalSearch" });
  const results = createFakeEl("DIV", { id: "searchResults" });
  const searchCount = createFakeEl("SPAN", { id: "searchCount" });
  const clearBtn = createFakeEl("BUTTON", { dataset: { clearSearch: "" } });
  const undoBtn = createFakeEl("BUTTON", { dataset: { searchInlineUndo: "" }, hidden: true });
  const syncEl = createFakeEl("SPAN", { dataset: { searchCatalogSync: "" }, hidden: true });
  const shellPanel = createFakeEl("SECTION", { id: "shellPanel" });
  const detailDialog = createFakeEl("DIALOG", { id: "detailDialog", classes: ["detail-dialog", "detail-dialog-settings"] });

  domNodes.set("#searchDialog", dialog);
  domNodes.set("#globalSearch", input);
  domNodes.set("#searchResults", results);
  domNodes.set("#searchCount", searchCount);
  domNodes.set("[data-clear-search]", clearBtn);
  domNodes.set("[data-search-inline-undo]", undoBtn);
  domNodes.set("[data-search-catalog-sync]", syncEl);
  domNodes.set("#shellPanel", shellPanel);
  domNodes.set("#detailDialog", detailDialog);
  domNodes.set("#toast", createFakeEl("DIV", { id: "toast" }));
  domNodes.set("#searchButton", createFakeEl("BUTTON", { id: "searchButton" }));

  let curViewMode = viewMode;
  let curTheme = "courtyard";
  let curFollowLight = false;
  let curLargeText = false;
  let curLite3D = false;
  let curTier = initialTier;
  const penetratedTabs = new Set();

  const document = {
    hidden: false,
    body: createFakeEl("BODY"),
    head: createFakeEl("HEAD"),
    documentElement: createFakeEl("HTML"),
    activeElement: null,
    addEventListener() {},
    removeEventListener() {},
    createElement: tag => createFakeEl(tag),
    createDocumentFragment: () => ({ children: [], appendChild(n) { this.children.push(n); } }),
    querySelector: sel => domNodes.get(sel) || null,
    querySelectorAll: () => [],
    getElementById: id => domNodes.get(`#${id}`) || null,
  };
  const productApi = {
    scopeKey: () => "scope-1",
    hosted: () => false,
    role: () => ({ role_id: "r1", model_api: "/m", perception_native_api: "/pn", screen_access_api: "/sa", reality_access_api: "/ra" }),
    target: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
    roleTarget: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
    targets: () => [],
    appearance: () => ({ theme: curTheme, density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
    setAppearance(k, v) { if (k === "theme") curTheme = v; return v; },
    followLight: () => curFollowLight,
    setFollowLight(v) { curFollowLight = Boolean(v); return curFollowLight; },
    manifest: { extensions: [], providers: [] },
    extension: () => null,
    provider: () => null,
    capability: () => null,
    statusLabel: () => "已连接",
    roleLabel: () => "角色",
    accountLabel: () => "账号",
    connection: () => ({ state: "connected", label: "已连接" }),
    unmountWorkspace() {},
    displayPreferencesChanged() {},
    focusWorkspace() {},
  };
  const displayPrefs = {
    largeText: () => curLargeText,
    setLargeText(v) { curLargeText = Boolean(v); return curLargeText; },
  };
  if (withOptionalCapabilities) {
    productApi.viewMode = () => curViewMode;
    productApi.setViewMode = m => { curViewMode = m; return m; };
    displayPrefs.liteRoom3D = () => curLite3D;
    displayPrefs.setLiteRoom3D = v => { curLite3D = Boolean(v); return curLite3D; };
  }
  const windowObj = {
    document,
    location: { hash: "", pathname: "/", search: "" },
    history: { pushState() {}, replaceState() {} },
    addEventListener() {},
    removeEventListener() {},
    scrollTo() {},
    lucide: { createIcons() {} },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionDisplayPreferences: displayPrefs,
    CompanionWorkbench: {
      escapeHTML: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
      dirtyEditors: () => [],
    },
    CompanionProduct: productApi,
  };
  const ctx = vm.createContext({
    window: windowObj,
    globalThis: windowObj,
    document,
    location: windowObj.location,
    history: windowObj.history,
    localStorage,
    sessionStorage: localStorage,
    console,
    structuredClone,
    setTimeout: (fn, ms, ...args) => { const t = setTimeout(fn, ms, ...args); t?.unref?.(); return t; },
    clearTimeout,
    requestAnimationFrame: cb => cb(),
    matchMedia: windowObj.matchMedia,
    CSS: { escape: s => String(s).replace(/([^\w-])/g, "\\$1") },
    MutationObserver: class { observe() {} disconnect() {} },
    CustomEvent: class { constructor(type, init = {}) { this.type = type; this.detail = init.detail; } },
    Event: class { constructor(type) { this.type = type; } },
    URLSearchParams,
    RegExp, Intl, Math, Date, JSON, Object, Array, Map, Set, WeakMap, WeakSet, Number, String, Boolean, Promise,
  });
  windowObj.window = windowObj;

  const eager = [
    "theme.js", "shell.js", "page-guards.js", "search-engine.js",
    "config-editor.js", "reply-page.js", "host-options-page.js",
    "state-maintenance.js", "memory-settings-section.js", "perception-native-page.js",
  ];
  const lazy = ["models-page.js", "image-materials-page.js", "maintenance-page.js", "appearance-page.js", "role-profile-transfer.js"];
  for (const file of eager) vm.runInContext(readPage(file), ctx, { filename: file });
  if (loadLazy) {
    for (const file of lazy) vm.runInContext(readPage(file), ctx, { filename: file });
  }
  if (withOptionalCapabilities) {
    windowObj.CompanionShell.SIMPLE_PRIVATE_HIDDEN_SECTIONS = ["decision", "identity-groups"];
    const rank = t => ({ core: 0, advanced: 1, expert: 2 }[t] ?? 2);
    windowObj.CompanionConfigTiers = {
      getTier: () => curTier,
      setTier: t => { curTier = t; return curTier; },
      tierMeta: t => ({ label: { core: "新手核心", advanced: "常用进阶", expert: "专家实验室" }[t] || t }),
      tierRank: rank,
      classifyNavSection: tab => (tab === "decision" ? "expert" : "core"),
      classifyField: ({ navTab }) => (navTab === "decision" ? "expert" : "core"),
      renderTierBadge: () => '<span class="cfg-tier-badge">高阶</span>',
      penetrate: ({ tab }) => { if (tab) penetratedTabs.add(tab); },
      isPenetrated: ({ tab }) => penetratedTabs.has(tab),
    };
  }

  const appSrc = readPage("app.js");
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });
  vm.runInContext(`
    toast = msg => { window.__toasts.push(msg); };
    navigate = (next, tab, subtab) => { window.__navigated.push({next, tab, subtab: subtab || ''}); route = next; if (next === 'manage') manageTab = tab; return true; };
    render = () => {};
  `, ctx);
  windowObj.__toasts = toasts;
  windowObj.__navigated = navigated;
  return {
    ctx, win: windowObj, domNodes, dialog, input, results, searchCount, shellPanel, detailDialog,
    toasts, navigated, localStorage, storageMap,
    run: code => vm.runInContext(code, ctx),
  };
}

test("cold-start zero lazy loss, efficiency subtab, role transfer selector, calendar current_time_enabled & #1123 private_reply_decision", () => {
  const cold = loadAppContext({ loadLazy: false });
  const warm = loadAppContext({ loadLazy: true });
  const coldKeys = new Set(cold.win.CompanionSearchRegistry.collectSettings().map(e => `${e.group}|${e.section}|${e.field}`));
  const warmList = warm.win.CompanionSearchRegistry.collectSettings();
  const missingCold = warmList.filter(e => !coldKeys.has(`${e.group}|${e.section}|${e.field}`));
  assert.equal(missingCold.length, 0, `Cold start must miss 0 lazy entries, missed: ${missingCold.map(e => e.field)}`);

  const p50 = warmList.find(e => e.field === "maintenance_stage_p50_latency");
  assert.equal(p50.location.subtab, "efficiency");

  const rpt = warmList.find(e => e.field === "role_profile_import_export");
  assert.ok(rpt.location.selector.includes("data-role-profile-transfer"));

  const calLoc = cold.run(`resolveSettingTarget({group:"conversation.perception",section:"models",field:"current_time_enabled"})`);
  assert.equal(calLoc.root, "#nativeCalendarWorkspace");
  assert.equal(calLoc.perceptionTab, "config-environment:perception-detail-calendar");

  // #1123 private_reply_decision fields resolve to decision/tempo & have visibleWhen dependencies
  const prdLoc = cold.run(`resolveSettingTarget({group:"conversation.presentation",section:"private_reply_decision",field:"private_reply_decision_enabled"})`);
  assert.equal(prdLoc.tab, "decision");
  assert.equal(prdLoc.decisionView, "tempo");
  assert.equal(prdLoc.root, "#decisionReplyWorkspace");
  const dep = cold.win.CompanionReplyPage.dependencyOf("private_reply_decision_wait_seconds");
  assert.ok(dep && dep.conditions.some(c => c.field === "private_reply_decision_enabled" && c.expected === true));
});

test("cold-start models jump executes waitAndFocusTarget after lazy load", async () => {
  const h = loadAppContext({ loadLazy: false });
  let resolveLazy;
  let lazyCalls = 0;
  const focusedTarget = createFakeEl("BUTTON", { dataset: { modelPm: "peak" } });
  const modelWs = createFakeEl("DIV", { id: "modelWorkspace" });
  modelWs.querySelector = sel => (sel.includes("data-model-pm") ? focusedTarget : null);
  h.domNodes.set("#modelWorkspace", modelWs);

  h.win.CompanionPanelKit = {
    assets: {
      ensureLazyGroup(group) {
        lazyCalls += 1;
        return new Promise(res => { resolveLazy = () => res({ loaded: true, group }); });
      },
    },
  };

  h.win.CompanionModelsPage = undefined;
  let selectTabCalled = "";
  let selectSubCalled = null;
  const jumpPromise = h.run(`openSearchSetting({
    entry: { group: "models.surface", section: "pol", field: "models_replacement_policy", label: "模型替换策略" },
    location: {
      next: "manage", tab: "models", modelsTab: "fn", modelsSub: "pol", modelsPolMode: "peak", root: "#modelWorkspace",
      selector: '[data-model-pm="peak"], .model-pol-card, #modelWorkspace',
    },
  })`);
  await jumpPromise;
  assert.equal(lazyCalls, 1);

  h.win.CompanionModelsPage = {
    mount() {},
    selectTab(tab) { selectTabCalled = tab; },
    selectSub(sub, opts) { selectSubCalled = { sub, opts }; },
  };
  resolveLazy();
  await new Promise(r => setTimeout(r, 20));

  assert.equal(selectTabCalled, "fn");
  assert.equal(selectSubCalled.sub, "pol");
  assert.equal(selectSubCalled.opts.mode, "peak");
  assert.ok(focusedTarget._scrolled, "Cold-start models jump must scroll & focus target selector via waitAndFocusTarget");
  assert.ok(focusedTarget._focused);
});

test("system prompt results load the maintenance editor and select the matching slot", async () => {
  const h = loadAppContext({loadLazy: false});
  const registry = h.win.CompanionSearchRegistry;
  registry.setCatalog({system_prompts: [{
    key: "voice_rules", label: "语音标签规则", group: "语音规则", description: "语音标签格式",
    aliases: ["pc_tts", "朗读标签"],
  }]});
  const entry = registry.collectSettings().find(item => item.group === "system.prompts");
  assert.ok(entry.aliases.includes("system.prompts.voice_rules"));
  assert.ok(entry.aliases.includes("pc_tts"));
  assert.equal(entry.location.subtab, "system-prompts");

  const workspace = createFakeEl("DIV", {id: "maintenanceWorkspace"});
  const tasks = [];
  h.domNodes.set("#maintenanceWorkspace", workspace);
  h.win.CompanionPanelKit = {assets: {async ensureLazyGroup(group) {
    assert.equal(group, "maintenance");
    h.win.CompanionMaintenancePage = {mount() {
      workspace.querySelector = selector => selector === entry.location.selector ? createFakeEl("BUTTON") : null;
    }, selectSystemPrompt(key, options) { tasks.push([key, options.focus]); }};
  }}};
  h.win.CompanionMaintenancePage = undefined;
  const result = JSON.stringify({entry, location: entry.location});
  assert.equal(await h.run(`openSearchSetting(${result})`), true);
  await new Promise(resolve => setTimeout(resolve, 20));
  assert.deepEqual(tasks, [["voice_rules", true]]);
});

test("focusTokenTaskElement preserves scroll position inside detail-dialog-settings", () => {
  const h = loadAppContext();
  h.detailDialog.scrollTop = 420;
  const fieldEl = createFakeEl("INPUT", { parentElement: h.detailDialog });
  h.win.__fieldEl = fieldEl;
  h.run(`focusTokenTaskElement(window.__fieldEl, { highlight: true })`);
  assert.equal(h.detailDialog.scrollTop, 420, "detail-dialog-settings scrollTop must NOT be reset to 0");
  assert.ok(fieldEl._scrolled);
  assert.ok(fieldEl._focused);
});

test("visibleWhen hidden field redirects highlight to visible parent toggle (including #1123 private_reply_decision)", () => {
  const h = loadAppContext();
  for (const [childField, parentField, expectWord] of [
    ["private_debounce_min_ms", "private_debounce_enabled", "防抖"],
    ["private_reply_decision_wait_seconds", "private_reply_decision_enabled", "私聊接话判断"],
  ]) {
    h.toasts.length = 0;
    const hiddenRow = createFakeEl("DIV", { hidden: true, classes: ["wb-field"] });
    const targetInput = createFakeEl("INPUT", { parentElement: hiddenRow, dataset: { wbField: childField } });
    const parentInput = createFakeEl("INPUT", { hidden: false, dataset: { wbField: parentField } });
    const host = createFakeEl("DIV", { id: "decisionReplyWorkspace" });
    host.querySelectorAll = sel => (sel === "[data-wb-field]" ? [parentInput, targetInput] : []);
    host.querySelector = sel => (sel.includes(parentField) ? parentInput : null);

    h.win.__target = targetInput;
    h.win.__host = host;
    const ok = h.run(`focusTokenTaskElement(window.__target, { highlight: true, scopeHost: window.__host, fieldName: ${JSON.stringify(childField)} })`);
    assert.equal(ok, true);
    assert.ok(parentInput._scrolled, `Must scroll to visible parent toggle ${parentField}`);
    assert.ok(parentInput._focused, `Must focus visible parent toggle ${parentField}`);
    assert.ok(!targetInput._scrolled, `Must not scroll hidden target ${childField}`);
    assert.ok(h.toasts.some(t => t.includes(expectWord)), `Expected parent guidance toast mentioning "${expectWord}", got: ${JSON.stringify(h.toasts)}`);
  }
});

test("CompanionNativeExtensionPanel.focusField isolates onlyGroup (mobile vs reality dialog)", () => {
  const panelCode = readPage("native-extension-panel.js");
  const win = {
    addEventListener() {},
    removeEventListener() {},
    document: { querySelector: () => null, querySelectorAll: () => [] },
    CompanionProduct: {
      hosted: () => false,
      scopeKey: () => "s1",
      request: async () => ({ extensions: [] }),
    },
    CSS: { escape: s => s },
  };
  const ctx = vm.createContext({
    window: win, globalThis: win, document: win.document, console,
    setTimeout: (fn, ms, ...args) => { const t = setTimeout(fn, ms, ...args); t?.unref?.(); return t; }, clearTimeout, Map, Set, Object, Array, JSON, String, Number, Boolean, Promise, RegExp,
  });
  vm.runInContext(panelCode, ctx, { filename: "native-extension-panel.js" });

  assert.match(panelCode, /function focusField\(extensionId, fieldPath, options = \{\}\)/);
  assert.match(panelCode, /panelGroup === targetOnlyGroup/);
  assert.match(panelCode, /expectedGroup === actualGroup/);
  assert.equal(win.CompanionNativeExtensionPanel.focusField("reality", "camera.camera_enabled", { onlyGroup: "" }), true);
  assert.equal(win.CompanionNativeExtensionPanel.focusField("reality", "mobile.host", { onlyGroup: "mobile" }), true);
});

test("3-layer penetrator reveals high-tier pages, simple_private banner, and conditionalParentHint", async () => {
  const h = loadAppContext({ withOptionalCapabilities: true, viewMode: "simple_private", initialTier: "core" });
  await h.run(`openSearchPage(['决策','说明','brain','manage','decision',{decisionView:'overview'}])`);
  assert.equal(h.win.CompanionConfigTiers.isPenetrated({ tab: "decision" }), true, "openSearchPage must penetrate ConfigTiers for high-tier tabs");
  assert.ok(h.shellPanel._inserted.includes("data-search-simple-private-banner"), "Must show simple_private switch-back banner for collapsed section");
  assert.ok(h.shellPanel._inserted.includes("切回完整视图"));

  const fallbackEl = createFakeEl("INPUT", { dataset: { balanceField: "advanced_enabled" } });
  const ws = createFakeEl("DIV", { id: "perceptionBalanceSourceWorkspace" });
  ws.querySelector = () => fallbackEl;
  h.domNodes.set("#perceptionBalanceSourceWorkspace", ws);
  h.run(`waitAndFocusTarget({
    root: "#perceptionBalanceSourceWorkspace",
    targetField: "advanced_script",
    selector: '[data-balance-field="advanced_script"], [data-balance-field="advanced_enabled"]',
    conditionalParentHint: "请先勾选「启用高级设置」后再编辑。",
    highlight: true,
  }, tokenTaskSettingsJump)`);
  assert.ok(h.toasts.some(t => t.includes("启用高级设置")), "Must display conditionalParentHint when fallback element does not match targetField");
});

test("embedded-bridge forwards Ctrl+K and non-editable '/' via companion-workspace open-search", () => {
  const posted = [];
  const docListeners = new Map();
  const win = {
    parent: { postMessage: (msg) => posted.push(msg) },
    addEventListener() {},
    document: {
      documentElement: { dataset: {}, style: {} },
      addEventListener(type, fn) {
        if (!docListeners.has(type)) docListeners.set(type, []);
        docListeners.get(type).push(fn);
      },
      querySelector: () => null,
      querySelectorAll: () => [],
    },
    matchMedia: () => ({ matches: false }),
  };
  const ctx = vm.createContext({
    window: win, globalThis: win, parent: win.parent, document: win.document,
    CustomEvent: class { constructor(t, i) { this.type = t; this.detail = i?.detail; } },
    setTimeout: (fn, ms, ...args) => { const t = setTimeout(fn, ms, ...args); t?.unref?.(); return t; }, clearTimeout, Map, Set, Object, Array, JSON, String, Number, Boolean, Promise, RegExp, Math,
  });
  vm.runInContext(readPage("embedded-bridge.js"), ctx, { filename: "embedded-bridge.js" });
  const keydownHandlers = docListeners.get("keydown") || [];
  assert.ok(keydownHandlers.length >= 1, "embedded-bridge must register document keydown handler");

  let prevented = false;
  keydownHandlers[0]({ ctrlKey: true, key: "k", target: { tagName: "BODY" }, preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(posted.at(-1)?.kind, "open-search");
  assert.equal(posted.at(-1)?.toggle, true);

  const beforeLen = posted.length;
  keydownHandlers[0]({ key: "/", target: { tagName: "INPUT" }, preventDefault() {} });
  assert.equal(posted.length, beforeLen, "'/' inside input must not steal typing");

  keydownHandlers[0]({ key: "/", target: { tagName: "DIV" }, preventDefault() {} });
  assert.equal(posted.length, beforeLen + 1);
  assert.equal(posted.at(-1)?.kind, "open-search");
});

test("runtime-probed Command Palette hides unmerged actions on baseline, runs real toggles with undo, guards IME/Esc/Tab & CJK homophones", () => {
  const h = loadAppContext({ withOptionalCapabilities: false });
  h.dialog.open = true;

  // 1) Baseline empty-state Command Palette renders all capabilities available on current main (zero dead buttons)
  h.input.value = "";
  h.run(`renderSearch()`);
  assert.match(h.results.innerHTML, /常用快捷操作/);
  assert.match(h.results.innerHTML, /切换深浅配色主题/);
  assert.match(h.results.innerHTML, /开关跟随小屋光照切主题/);
  assert.match(h.results.innerHTML, /开关放大辅助文字/);
  assert.match(h.results.innerHTML, /开关 3D 小屋场景渲染/);
  assert.match(h.results.innerHTML, /打开 Laya 决策控制中心/);
  assert.doesNotMatch(h.results.innerHTML, /切换精简私聊视图/, "Unmerged simple_private must stay hidden when viewMode capability is absent");
  assert.doesNotMatch(h.results.innerHTML, /切换 3 档配置视图/, "Unmerged config_tier must stay hidden when CompanionConfigTiers is absent");
  assert.match(h.results.innerHTML, /全部页面目录/);

  // 2) Record recent and verify sanitized localStorage entry appears at top
  h.run(`recordSearchRecent({ kind: 'page', data: ['自我','','user-round','manage','governance',{}] })`);
  const stored = JSON.parse(h.localStorage.getItem("companion-v2-search-recent"));
  assert.equal(stored.length, 1);
  assert.equal(stored[0].kind, "page");
  h.run(`renderSearch()`);
  assert.match(h.results.innerHTML, /最近打开/);

  // 3) Tab on #globalSearch cycles scope all -> settings -> pages -> actions -> all
  h.run(`handleGlobalSearchKeydown({ key: 'Tab', shiftKey: false, target: document.querySelector('#globalSearch'), preventDefault(){} })`);
  assert.equal(h.run(`searchScope`), "settings");
  h.run(`handleGlobalSearchKeydown({ key: 'Tab', shiftKey: false, target: document.querySelector('#globalSearch'), preventDefault(){} })`);
  assert.equal(h.run(`searchScope`), "pages");
  h.run(`handleGlobalSearchKeydown({ key: 'Tab', shiftKey: false, target: document.querySelector('#globalSearch'), preventDefault(){} })`);
  assert.equal(h.run(`searchScope`), "actions");
  h.run(`handleGlobalSearchKeydown({ key: 'Tab', shiftKey: false, target: document.querySelector('#globalSearch'), preventDefault(){} })`);
  assert.equal(h.run(`searchScope`), "all");

  h.run(`visibleSearchResults = visibleSearchResults.slice(0, 2); activeSearchResultIndex = 0;`);
  h.run(`handleGlobalSearchKeydown({ key: 'PageUp', preventDefault(){} })`);
  assert.equal(h.run(`activeSearchResultIndex`), 1);
  h.run(`handleGlobalSearchKeydown({ key: 'PageDown', preventDefault(){} })`);
  assert.equal(h.run(`activeSearchResultIndex`), 0);

  // 4) Two-stage Esc + IME composition guard
  h.input.value = "私聊接话判断";
  h.run(`handleGlobalSearchKeydown({ key: 'Escape', preventDefault(){} })`);
  assert.equal(h.input.value, "", "First Esc must clear non-empty input");
  assert.equal(h.dialog.open, true, "First Esc must keep search dialog open");

  h.run(`isSearchComposing = true`);
  h.run(`handleGlobalSearchKeydown({ key: 'Escape', preventDefault(){} })`);
  assert.equal(h.dialog.open, true, "Esc during IME composition must never close dialog");
  h.run(`isSearchComposing = false`);

  h.run(`handleGlobalSearchKeydown({ key: 'Escape', preventDefault(){} })`);
  assert.equal(h.dialog.classList.contains("is-closing"), true, "Second Esc on empty input must start close transition");
  h.dialog.dispatch("animationend", { target: h.dialog });
  assert.equal(h.dialog.open, false, "Dialog must close cleanly once transition finishes");

  // 5) Safe inline toggles work for real baseline capabilities (theme, follow_light, large_text) & support undo
  assert.equal(h.win.CompanionProduct.appearance().theme, "courtyard");
  assert.equal(h.run(`runSafeInlinePreference('theme')`), true);
  assert.equal(h.win.CompanionProduct.appearance().theme, "night");
  assert.ok(h.run(`Boolean(lastInlinePreferenceUndo)`));
  h.run(`lastInlinePreferenceUndo.undo()`);
  assert.equal(h.win.CompanionProduct.appearance().theme, "courtyard");

  assert.equal(h.win.CompanionProduct.followLight(), false);
  assert.equal(h.run(`runSafeInlinePreference('follow_light')`), true);
  assert.equal(h.win.CompanionProduct.followLight(), true);
  h.run(`lastInlinePreferenceUndo.undo()`);
  assert.equal(h.win.CompanionProduct.followLight(), false);

  assert.equal(h.win.CompanionDisplayPreferences.largeText(), false);
  assert.equal(h.run(`runSafeInlinePreference('large_text')`), true);
  assert.equal(h.win.CompanionDisplayPreferences.largeText(), true);
  h.run(`lastInlinePreferenceUndo.undo()`);
  assert.equal(h.win.CompanionDisplayPreferences.largeText(), false);

  assert.equal(h.win.CompanionDisplayPreferences.liteRoom3D(), false);
  assert.equal(h.run(`runSafeInlinePreference('lite_3d')`), true);
  assert.equal(h.win.CompanionDisplayPreferences.liteRoom3D(), true);
  h.run(`lastInlinePreferenceUndo.undo()`);
  assert.equal(h.win.CompanionDisplayPreferences.liteRoom3D(), false);

  // Clicking every available quick action returns true without throwing
  const actionsCount = h.run(`getAvailableSearchQuickActions().length`);
  assert.equal(actionsCount, 7);
  for (let i = 0; i < actionsCount; i += 1) {
    assert.equal(h.run(`runSearchQuickAction(getAvailableSearchQuickActions()[${i}])`), true);
  }

  // 6) Chinese 2-4 char homophone typo fallback ("声图" / "防豆" / "节加日" / "语因")
  for (const [typo, expectSub] of [
    ["声图", "生图"],
    ["防豆", "防抖"],
    ["节加日", "节假日"],
    ["语因", "语音"],
  ]) {
    const hits = h.run(`rankedSearchResults(${JSON.stringify(typo)})`);
    assert.ok(hits.length > 0, `Expected hits for "${typo}"`);
    const top5Text = hits.slice(0, 5).map(r => (r.kind === "page" ? `${r.data[0]} ${r.data[1]}` : `${r.entry.label} ${r.entry.help}`)).join(" ");
    assert.ok(top5Text.includes(expectSub), `Expected "${typo}" top 5 to mention "${expectSub}", got: ${top5Text.slice(0, 140)}`);
  }

  // 7) Optional capabilities auto-enable dynamically when present
  const hOpt = loadAppContext({ withOptionalCapabilities: true });
  let optLite3D = false;
  hOpt.win.CompanionDisplayPreferences.liteRoom3D = () => optLite3D;
  hOpt.win.CompanionDisplayPreferences.setLiteRoom3D = v => { optLite3D = Boolean(v); return optLite3D; };
  assert.equal(hOpt.run(`runSafeInlinePreference('simple_private')`), true);
  assert.equal(hOpt.win.CompanionProduct.viewMode(), "simple_private");
  hOpt.run(`lastInlinePreferenceUndo.undo()`);
  assert.equal(hOpt.win.CompanionProduct.viewMode(), "full");
  assert.equal(hOpt.run(`runSafeInlinePreference('lite_3d')`), true);
  assert.equal(hOpt.win.CompanionDisplayPreferences.liteRoom3D(), true);
  hOpt.run(`lastInlinePreferenceUndo.undo()`);
  assert.equal(hOpt.win.CompanionDisplayPreferences.liteRoom3D(), false);
  assert.equal(hOpt.run(`runSafeInlinePreference('config_tier')`), true);

  // 8) Action badge hygiene & compact meta container (no stretched sausage pills)
  h.input.value = "";
  h.run(`setSearchScope('all')`);
  const quickGroupMatch = h.results.innerHTML.match(/常用快捷操作<\/span><\/div>([\s\S]*?)<\/div><div class="search-group">/);
  assert.ok(quickGroupMatch, "Expected 常用快捷操作 group in empty-state all scope");
  assert.doesNotMatch(quickGroupMatch[1], /search-action-badge/, "Quick action group must not repeat 快捷操作 badge on every row");
  assert.match(quickGroupMatch[1], /class="search-result-meta"/, "Live status pill & inline action must be grouped inside .search-result-meta");

  h.run(`setSearchScope('actions')`);
  assert.doesNotMatch(h.results.innerHTML, /search-action-badge/, "Dedicated actions scope must not repeat 快捷操作 badge");

  h.run(`setSearchScope('all')`);
  h.input.value = "切换深浅配色主题";
  h.run(`renderSearch()`);
  assert.match(h.results.innerHTML, /search-action-badge/, "Mixed all-scope query results should keep light 快捷操作 badge to distinguish actions");

  const stylesCss = readPage("styles.css");
  assert.doesNotMatch(
    stylesCss,
    /\.search-result>span:not\(\.search-result-icon\):not\(\.search-result-arrow\)/,
    "Broad span flex:1 selector must stay removed so .search-live-pill / .search-inline-action stay compact",
  );
});
