"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const PAGE_DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const readPageFile = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function loadInSandbox(files, extraGlobals = {}) {
  const listeners = new Map();
  const dispatched = [];
  const win = {
    CustomEvent: class CustomEvent {
      constructor(type, init = {}) {
        this.type = type;
        this.detail = init.detail;
      }
    },
    Event: class Event {
      constructor(type) {
        this.type = type;
      }
    },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatchEvent(event) {
      dispatched.push(event);
      for (const fn of [...(listeners.get(event.type) || [])]) {
        fn(event);
      }
      return true;
    },
    setTimeout,
    clearTimeout,
    ...extraGlobals,
  };
  win.window = win;
  win.globalThis = win;
  const ctx = vm.createContext(win);
  for (const file of files) {
    vm.runInContext(readPageFile(file), ctx, { filename: file });
  }
  return { win, listeners, dispatched };
}

/* =========================================================================
 * 一、三层渐进配置视图（config-tiers.js）单元测试
 * ========================================================================= */

test("三层配置视图：默认专家实验室兼容、新手核心 6 项完整且零英文裸键", () => {
  const { win } = loadInSandbox(["config-tiers.js", "preset-diff-undo.js"]);
  const tiers = win.CompanionConfigTiers;
  const diffApi = win.CompanionPresetDiffUndo;

  assert.equal(tiers.DEFAULT_TIER, "expert");
  assert.equal(tiers.getTier(), "expert");
  assert.deepEqual(Array.from(tiers.TIERS, t => t.id), ["core", "advanced", "expert"]);
  assert.equal(tiers.CORE_SIX.length, 6);

  const expectedTitles = ["人设形象", "主回复模型", "主动找你节奏", "语音开关", "表情包与配图", "基础打扰边界"];
  assert.deepEqual(Array.from(tiers.CORE_SIX, item => item.title), expectedTitles);
  for (const item of tiers.CORE_SIX) {
    assert.equal(diffApi.isRawEnglishKey(item.title), false);
    assert.equal(diffApi.isRawEnglishKey(item.subtitle), false);
    assert.ok(item.route && item.route.tab);
  }
});

test("三层配置过滤：新手核心隐藏高阶项，但 dirty 项绝不被隐藏且自动标示徽标", () => {
  const { win } = loadInSandbox(["config-tiers.js"]);
  const tiers = win.CompanionConfigTiers;
  tiers.setTier("core");

  /* 普通未改动字段：core 可见，advanced 与 expert 被隐藏 */
  const coreField = tiers.evaluateFieldVisibility({
    group: "proactive.contact",
    field: "max_contacts_24h",
    isDirty: false,
  });
  assert.equal(coreField.visible, true);
  assert.equal(coreField.reason, "tier_match");

  const advField = tiers.evaluateFieldVisibility({
    group: "proactive.contact",
    field: "enable_daily_greetings",
    isDirty: false,
  });
  assert.equal(advField.visible, false);
  assert.equal(advField.reason, "hidden_by_tier");

  const expertField = tiers.evaluateFieldVisibility({
    group: "proactive.contact",
    field: "proactive_cadence_engine",
    isDirty: false,
  });
  assert.equal(expertField.visible, false);
  assert.equal(expertField.reason, "hidden_by_tier");

  /* 核心安全保护：当高阶或专家字段存在未保存改动（dirty）时，绝不隐藏！ */
  const dirtyExpert = tiers.evaluateFieldVisibility({
    group: "proactive.contact",
    field: "proactive_cadence_engine",
    isDirty: true,
  });
  assert.equal(dirtyExpert.visible, true);
  assert.equal(dirtyExpert.reason, "dirty_pinned");
  assert.equal(dirtyExpert.pinnedByDirty, true);
  assert.match(dirtyExpert.badgeText, /已修改/);
  assert.match(dirtyExpert.badgeText, /专家实验室/);

  /* 批量过滤：验证保留 dirty 高阶项、精确统计隐藏数与钉住数 */
  const batch = tiers.filterFields({
    tier: "core",
    group: "proactive.contact",
    fields: ["max_contacts_24h", "enable_daily_greetings", "proactive_cadence_engine", "quiet_enabled"],
    dirtySet: new Set(["proactive_cadence_engine"]),
  });
  assert.deepEqual(
    Array.from(batch.visibleFields),
    ["max_contacts_24h", "proactive_cadence_engine", "quiet_enabled"],
  );
  assert.deepEqual(Array.from(batch.hiddenFields), ["enable_daily_greetings"]);
  assert.equal(batch.dirtyPinnedFields.length, 1);
  assert.equal(batch.hiddenCount, 1);

  /* 左侧导航同样保护有未保存改动的高阶页面 */
  const hiddenNav = tiers.evaluateNavVisibility({ sectionId: "maintenance", tier: "core" });
  assert.equal(hiddenNav.visible, false);
  const dirtyNav = tiers.evaluateNavVisibility({ sectionId: "maintenance", tier: "core", hasDirty: true });
  assert.equal(dirtyNav.visible, true);
  assert.equal(dirtyNav.reason, "dirty_pinned");
});

test("三层配置搜索穿透：命中高阶/专家设置时自动穿透显示并携带中文层级徽标", () => {
  const { win } = loadInSandbox(["config-tiers.js"]);
  const tiers = win.CompanionConfigTiers;
  tiers.setTier("core");

  /* 方式 1：搜索查询直接命中 */
  const matched = tiers.evaluateFieldVisibility({
    group: "conversation.presentation",
    field: "passive_cadence_engine",
    searchQuery: "节奏引擎",
    matchesSearch: true,
  });
  assert.equal(matched.visible, true);
  assert.equal(matched.reason, "search_penetrated");
  assert.equal(matched.penetratedBySearch, true);
  assert.match(matched.badgeText, /搜索穿透/);
  assert.match(matched.badgeText, /专家实验室/);

  /* 方式 2：全局搜索跳转穿透登记 */
  const before = tiers.evaluateFieldVisibility({
    group: "conversation.presentation",
    field: "passive_cadence_engine",
  });
  assert.equal(before.visible, false);

  tiers.penetrate({ group: "conversation.presentation", field: "passive_cadence_engine", tab: "expression" });
  const after = tiers.evaluateFieldVisibility({
    group: "conversation.presentation",
    field: "passive_cadence_engine",
  });
  assert.equal(after.visible, true);
  assert.equal(after.penetratedBySearch, true);
  assert.match(after.badgeText, /搜索穿透/);

  /* 切换至专家实验室或主动清空后，穿透标记清理 */
  tiers.clearPenetration();
  assert.equal(
    tiers.evaluateFieldVisibility({ group: "conversation.presentation", field: "passive_cadence_engine" }).visible,
    false,
  );
});

test("三层配置偏好持久化：无痕/沙箱 SecurityError 自动回退，且不破坏后端 browser_preferences 契约", () => {
  const throwingStorage = {
    getItem() { throw Object.assign(new Error("blocked"), { name: "SecurityError" }); },
    setItem() { throw Object.assign(new Error("blocked"), { name: "SecurityError" }); },
  };
  let savedCalls = 0;

  /* 场景 A：后端 browserPreferences 未声明 config_tier（当前真实后端），绝不写入无效键 */
  const { win: winA } = loadInSandbox(["config-tiers.js"], {
    localStorage: throwingStorage,
    sessionStorage: throwingStorage,
    CompanionProduct: {
      browserPreferencesIdentity: () => "inst:op-1",
      browserPreferences: () => ({ selection: null, room_card_position: null }),
      saveBrowserPreferences: () => { savedCalls++; return Promise.resolve(true); },
    },
  });
  assert.equal(winA.CompanionConfigTiers.getTier(), "expert");
  assert.equal(winA.CompanionConfigTiers.setTier("core"), true);
  assert.equal(winA.CompanionConfigTiers.getTier(), "core");
  assert.equal(savedCalls, 0, "未扩展后端白名单时绝不调用 saveBrowserPreferences 写入未知键");

  /* 场景 B：若宿主偏好显式包含 config_tier 字段，则自动读写协同 */
  const prefState = { selection: null, room_card_position: null, config_tier: "advanced" };
  const savedPayloads = [];
  const { win: winB } = loadInSandbox(["config-tiers.js"], {
    localStorage: throwingStorage,
    sessionStorage: throwingStorage,
    CompanionProduct: {
      browserPreferencesIdentity: () => "inst:op-2",
      browserPreferences: () => prefState,
      saveBrowserPreferences: patch => {
        savedPayloads.push(patch);
        Object.assign(prefState, patch);
        return Promise.resolve(true);
      },
    },
  });
  assert.equal(winB.CompanionConfigTiers.getTier(), "advanced");
  winB.CompanionConfigTiers.setTier("core");
  assert.deepEqual(JSON.parse(JSON.stringify(savedPayloads)), [{ config_tier: "core" }]);
});

test("工作台真实集成：切到新手核心隐藏专家项，但已修改草稿永不丢失且自动钉住显示", async () => {
  let rootHtml = "";
  const root = {
    dataset: {},
    innerHTML: "",
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  Object.defineProperty(root, "innerHTML", {
    get: () => rootHtml,
    set: v => { rootHtml = String(v); },
  });

  const { win } = loadInSandbox(["config-tiers.js", "workbench-page.js"], {
    CompanionProduct: {
      hosted: () => true,
      identity: () => ({ installation_id: "inst-1", operator_id: "op-1" }),
      bridgeNow: () => ({
        apiGet: async () => ({
          settings: {
            enabled: true,
            voice_enabled: true,
            passive_cadence_engine: "auto_jev",
          },
          fields: {
            enabled: { kind: "boolean", default: true, apply_mode: "immediate", editable_layers: ["role"], write_layer: "role" },
            voice_enabled: { kind: "boolean", default: false, apply_mode: "immediate", editable_layers: ["role"], write_layer: "role" },
            passive_cadence_engine: { kind: "text", default: "auto_jev", apply_mode: "immediate", editable_layers: ["role"], write_layer: "role" },
          },
          provenance: {
            enabled: { layer: "role", explicit: true, revision: 1 },
            voice_enabled: { layer: "role", explicit: true, revision: 1 },
            passive_cadence_engine: { layer: "role", explicit: true, revision: 1 },
          },
          edit_token: "a".repeat(64),
          revision: 1,
          configuration_token: "cfg-1",
          apply_mode: "immediate",
          group_id: "conversation.presentation",
          scope: "role",
          layers: ["installation", "role"],
        }),
        apiPost: async () => ({}),
      }),
    },
  });

  const wb = win.CompanionWorkbench.create({
    group: "conversation.presentation",
    title: "表达配置测试",
    mount: () => root,
    endpoint: "/astrbot_plugin_private_companion/host/targets/t1/roles/r1/reply",
    sections: [
      { id: "voice", title: "语音与节奏引擎", fields: ["voice_enabled", "passive_cadence_engine"] },
    ],
    labels: {
      voice_enabled: "开启语音回复",
      passive_cadence_engine: "日常对话防单调节奏引擎",
    },
    choices: {
      passive_cadence_engine: { auto_jev: "自动优先 Laya", llm: "轻量模型", rules_only: "仅本地规则" },
    },
  });

  wb.mount();
  await new Promise(resolve => setTimeout(resolve, 20));

  /* 专家实验室下两个字段都可见 */
  assert.match(rootHtml, /data-wb-row="voice_enabled"/);
  assert.match(rootHtml, /data-wb-row="passive_cadence_engine"/);

  /* 切到新手核心：未改动的专家字段 passive_cadence_engine 被隐藏并出现折叠提示条 */
  win.CompanionConfigTiers.setTier("core");
  assert.match(rootHtml, /data-wb-row="voice_enabled"/);
  assert.doesNotMatch(rootHtml, /data-wb-row="passive_cadence_engine"/);
  assert.match(rootHtml, /wb-tier-fold-bar/);

  /* 搜索穿透：穿透专家字段后立即可见并显示「搜索穿透」徽标 */
  win.CompanionConfigTiers.penetrate({ group: "conversation.presentation", field: "passive_cadence_engine" });
  assert.match(rootHtml, /data-wb-row="passive_cadence_engine"/);
  assert.match(rootHtml, /cfg-tier-badge is-penetrated/);
  assert.match(rootHtml, /搜索穿透/);

  /* 清空穿透后，把专家字段改为未保存草稿（dirty），仍在新手核心下绝不被藏掉！ */
  win.CompanionConfigTiers.clearPenetration();
  wb.state.draft.passive_cadence_engine = "rules_only";
  win.CompanionConfigTiers.setTier("advanced");
  win.CompanionConfigTiers.setTier("core");
  assert.match(rootHtml, /data-wb-row="passive_cadence_engine"/);
  assert.match(rootHtml, /cfg-tier-badge is-dirty-pinned/);
  assert.match(rootHtml, /已修改/);
  assert.equal(wb.state.draft.passive_cadence_engine, "rules_only");

  wb.unmount();
});

/* =========================================================================
 * 二、预设应用前人话前后对比 Diff + 一键撤销（preset-diff-undo.js）单元测试
 * ========================================================================= */

test("预设 Diff 计算：精准过滤零变动项，纯中文人话格式化（每天主动联系上限：2 次 → 5 次）", () => {
  const { win } = loadInSandbox(["preset-diff-undo.js"]);
  const api = win.CompanionPresetDiffUndo;

  const current = {
    enabled: true,
    max_contacts_24h: 2,
    interval_seconds: 10800,
    quiet_enabled: true,
    proactive_intensity_preset: "balanced",
    voice_probability: 0.35,
    part_gap_ms: 900,
  };
  const target = {
    enabled: true, // 零变动：不应刷屏
    max_contacts_24h: 5,
    interval_seconds: 3600,
    quiet_enabled: false,
    proactive_intensity_preset: "high_private",
    voice_probability: 0.5,
    part_gap_ms: 1500,
  };

  const diff = api.computePresetDiff(current, target);
  assert.equal(diff.some(r => r.field === "enabled"), false, "零变动项不得出现在 Diff 中");
  assert.equal(diff.length, 6);

  const byField = Object.fromEntries(diff.map(r => [r.field, r]));
  assert.equal(byField.max_contacts_24h.label, "每天主动联系上限");
  assert.equal(byField.max_contacts_24h.beforeText, "2 次");
  assert.equal(byField.max_contacts_24h.afterText, "5 次");

  assert.equal(byField.interval_seconds.beforeText, "3 小时");
  assert.equal(byField.interval_seconds.afterText, "1 小时");

  assert.equal(byField.quiet_enabled.beforeText, "开启");
  assert.equal(byField.quiet_enabled.afterText, "关闭");

  assert.equal(byField.proactive_intensity_preset.beforeText, "均衡");
  assert.equal(byField.proactive_intensity_preset.afterText, "高频私聊");

  assert.equal(byField.voice_probability.beforeText, "35%");
  assert.equal(byField.voice_probability.afterText, "50%");

  assert.equal(byField.part_gap_ms.beforeText, "900 毫秒");
  assert.equal(byField.part_gap_ms.afterText, "1.5 秒");
});

test("预设 Diff 纯中文铁律：全站内置场景预设与未知字段均 0 原始英文键泄露", () => {
  const { win } = loadInSandbox(["preset-diff-undo.js"]);
  const api = win.CompanionPresetDiffUndo;

  /* 校验内置主动联系 & 回复风格全部预设 */
  for (const group of Object.values(api.SCENARIO_PRESETS)) {
    for (const preset of group) {
      assert.equal(api.isRawEnglishKey(preset.label), false);
      const diff = api.computePresetDiff({}, preset.values);
      assert.ok(diff.length > 0);
      for (const row of diff) {
        assert.equal(api.isRawEnglishKey(row.label), false, `标签泄露英文键：${row.field} -> ${row.label}`);
        assert.equal(api.isRawEnglishKey(row.beforeText), false, `旧值泄露英文键：${row.field} -> ${row.beforeText}`);
        assert.equal(api.isRawEnglishKey(row.afterText), false, `新值泄露英文键：${row.field} -> ${row.afterText}`);
      }
    }
  }

  /* 校验未知原始英文键与未知英文枚举值兜底净化 */
  const unknownDiff = api.computePresetDiff(
    { mystery_internal_flag: "legacy_raw_mode", "nested.unknown_key": false },
    { mystery_internal_flag: "experimental_v2_mode", "nested.unknown_key": true },
  );
  assert.equal(unknownDiff.length, 2);
  for (const row of unknownDiff) {
    assert.equal(api.isRawEnglishKey(row.label), false, `未知字段名不得露出英文键：${row.label}`);
    assert.equal(api.isRawEnglishKey(row.beforeText), false, `未知枚举旧值不得露出英文键：${row.beforeText}`);
    assert.equal(api.isRawEnglishKey(row.afterText), false, `未知枚举新值不得露出英文键：${row.afterText}`);
  }
});

test("预设应用流程与一键撤销：确认前弹窗对比、取消不改动、应用后一键 100% 还原快照与脏状态", async () => {
  const toasts = [];
  const { win } = loadInSandbox(["preset-diff-undo.js"], {
    CompanionToast: msg => toasts.push(msg),
  });
  const api = win.CompanionPresetDiffUndo;

  const state = {
    enabled: true,
    max_contacts_24h: 2,
    interval_seconds: 10800,
    quiet_enabled: true,
    unrelated_setting: "keep-me",
  };
  const dirty = new Set(["interval_seconds"]);

  /* 1. 无变化场景：不弹窗、不应用、温和提示 */
  let dialogCount = 0;
  api.setConfirmHandler(() => { dialogCount++; return true; });
  const noopRes = await api.applyPresetWithDiff({
    scope: "contact",
    presetId: "same",
    presetLabel: "当前一致",
    currentValues: state,
    targetValues: { max_contacts_24h: 2, quiet_enabled: true },
  });
  assert.equal(noopRes.applied, false);
  assert.equal(noopRes.reason, "no_change");
  assert.equal(dialogCount, 0);
  assert.match(toasts.at(-1), /无需改动/);

  /* 2. 用户点取消：弹窗收到准确 Diff，但绝不调用 onApply、不修改状态 */
  let capturedDiff = null;
  api.setConfirmHandler(({ diff }) => {
    dialogCount++;
    capturedDiff = diff;
    return false;
  });
  let applyCalled = false;
  const cancelRes = await api.applyPresetWithDiff({
    scope: "contact",
    presetId: "daily_balanced",
    presetLabel: "日常均衡",
    currentValues: state,
    targetValues: { max_contacts_24h: 5, interval_seconds: 7200, quiet_enabled: true },
    dirtyFields: dirty,
    onApply: () => { applyCalled = true; },
  });
  assert.equal(cancelRes.applied, false);
  assert.equal(cancelRes.reason, "cancelled");
  assert.equal(applyCalled, false);
  assert.equal(capturedDiff.length, 2); // quiet_enabled 未变，过滤掉
  assert.equal(state.max_contacts_24h, 2);
  assert.equal(api.getUndoState("contact"), null);

  /* 3. 用户点确认：应用补丁、生成撤销横幅与快照 */
  api.setConfirmHandler(() => true);
  const applyRes = await api.applyPresetWithDiff({
    scope: "contact",
    presetId: "daily_balanced",
    presetLabel: "日常均衡",
    currentValues: state,
    targetValues: { max_contacts_24h: 5, interval_seconds: 7200, quiet_enabled: true },
    dirtyFields: dirty,
    showFloating: false,
    onApply: patch => {
      Object.assign(state, patch);
      for (const k of Object.keys(patch)) dirty.add(k);
    },
    onRestore: (restorePatch, snap) => {
      Object.assign(state, restorePatch);
      for (const item of snap.changes) {
        if (!item.wasDirty) dirty.delete(item.field);
      }
    },
  });
  assert.equal(applyRes.applied, true);
  assert.equal(state.max_contacts_24h, 5);
  assert.equal(state.interval_seconds, 7200);
  assert.equal(state.unrelated_setting, "keep-me");
  assert.equal(dirty.has("max_contacts_24h"), true);
  assert.equal(dirty.has("interval_seconds"), true);

  const bannerHtml = api.renderUndoBanner("contact");
  assert.match(bannerHtml, /撤销上次预设改动/);
  assert.match(bannerHtml, /日常均衡/);

  /* 4. 一键撤销：受影响字段精准还原、原脏状态精准还原、不可重复撤销 */
  const undoRes = await api.undoLast("contact");
  assert.equal(undoRes.undone, true);
  assert.deepEqual(Array.from(undoRes.restoredFields).sort(), ["interval_seconds", "max_contacts_24h"]);
  assert.equal(state.max_contacts_24h, 2);
  assert.equal(state.interval_seconds, 10800);
  assert.equal(state.unrelated_setting, "keep-me");
  assert.equal(dirty.has("max_contacts_24h"), false, "应用前干净字段撤销后应恢复干净状态");
  assert.equal(dirty.has("interval_seconds"), true, "应用前原本就是草稿的字段撤销后应保留草稿标记");
  assert.equal(api.getUndoState("contact"), null);

  const secondUndo = await api.undoLast("contact");
  assert.equal(secondUndo.undone, false);
  assert.equal(secondUndo.reason, "empty");
});

test("原生 <dialog> 无障碍弹窗：支持 showModal、Escape 取消关闭与触发按钮焦点回退", async () => {
  const dialogListeners = new Map();
  let focusedEl = null;
  const triggerBtn = {
    isConnected: true,
    focus() { focusedEl = triggerBtn; },
  };
  const confirmBtn = {
    focus() { focusedEl = confirmBtn; },
  };
  const mockDialog = {
    id: "",
    className: "",
    dataset: {},
    open: false,
    innerHTML: "",
    attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener(type, fn) { dialogListeners.set(type, fn); },
    querySelector(sel) { return sel === "[data-preset-diff-confirm]" ? confirmBtn : null; },
    showModal() { this.open = true; },
    close() { this.open = false; },
  };
  const mockDoc = {
    activeElement: triggerBtn,
    body: { appendChild() {} },
    getElementById(id) { return id === mockDialog.id ? mockDialog : null; },
    createElement(tag) {
      assert.equal(tag, "dialog");
      return mockDialog;
    },
  };

  const { win } = loadInSandbox(["preset-diff-undo.js"], { document: mockDoc });
  const api = win.CompanionPresetDiffUndo;

  const diff = api.computePresetDiff({ max_contacts_24h: 2 }, { max_contacts_24h: 5 });
  const pending = api.openDiffDialog({
    presetLabel: "日常均衡",
    diff,
    triggerElement: triggerBtn,
  });

  assert.equal(mockDialog.open, true);
  assert.equal(focusedEl, confirmBtn, "弹窗打开后焦点应移入确认按钮");
  assert.match(mockDialog.innerHTML, /每天主动联系上限/);
  assert.match(mockDialog.innerHTML, /2 次/);
  assert.match(mockDialog.innerHTML, /5 次/);

  /* 模拟按下 Escape 触发原生 cancel 事件 */
  let defaultPrevented = false;
  dialogListeners.get("cancel")({ preventDefault() { defaultPrevented = true; } });
  const confirmed = await pending;
  assert.equal(defaultPrevented, true);
  assert.equal(confirmed, false);
  assert.equal(mockDialog.open, false);
  assert.equal(focusedEl, triggerBtn, "关闭弹窗后焦点必须回退到原触发按钮");
});

test("外观与设置页收纳：唯一槽位幂等刷新、完整解绑监听与非外观页零残留", () => {
  const winListeners = new Map();
  const rootListeners = new Map();
  let slotHtml = "";
  const panel = { hidden: false };
  const slot = {
    innerHTML: "",
    closest: sel => (sel === ".ap-config-tier-panel" ? panel : null),
    contains: () => false,
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  Object.defineProperty(slot, "innerHTML", {
    get: () => slotHtml,
    set: v => { slotHtml = String(v); },
  });

  let rootHtml = "";
  const root = {
    innerHTML: "",
    addEventListener(type, fn) { rootListeners.set(type, fn); },
    removeEventListener(type) { rootListeners.delete(type); },
    querySelector(sel) {
      if (sel === "[data-ap-config-tier-slot]") return slot;
      return null;
    },
    querySelectorAll: () => [],
  };
  Object.defineProperty(root, "innerHTML", {
    get: () => rootHtml,
    set: v => {
      rootHtml = String(v);
      const m = rootHtml.match(/data-ap-config-tier-slot>([\s\S]*?)<\/div>\s*<\/section>/);
      if (m) slotHtml = m[1];
    },
  });

  const registeredSources = new Map();
  const { win } = loadInSandbox(["config-tiers.js", "appearance-page.js"], {
    addEventListener(type, fn) {
      if (!winListeners.has(type)) winListeners.set(type, new Set());
      winListeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      winListeners.get(type)?.delete(fn);
    },
    dispatchEvent(ev) {
      for (const fn of [...(winListeners.get(ev.type) || [])]) fn(ev);
      return true;
    },
    document: {
      activeElement: null,
      getElementById: () => null,
    },
    matchMedia: () => ({ matches: false }),
    CompanionTheme: { THEMES: [{ id: "courtyard", label: "庭院", note: "清爽", mode: "light" }] },
    CompanionProduct: {
      appearance: () => ({ theme: "courtyard", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      followLight: () => false,
    },
    CompanionSearchRegistry: {
      register(id, fn) { registeredSources.set(id, fn); },
    },
  });

  /* 全局搜索注册校验 */
  const regFn = registeredSources.get("module.appearance.config_tier");
  assert.equal(typeof regFn, "function", "appearance-page.js 必须向 CompanionSearchRegistry 注册配置视图词条");
  const regItems = regFn();
  assert.equal(regItems.length, 1);
  assert.deepEqual(
    JSON.parse(JSON.stringify(regItems[0].location)),
    { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-cfg-tier-shell]" },
  );

  /* 挂载后槽位中严格有 1 个 [data-cfg-tier-shell] */
  win.CompanionAppearancePage.mount(root);
  assert.equal((rootHtml.match(/data-cfg-tier-shell/g) || []).length, 1, "首次渲染外观页应严格包含 1 个配置视图条");
  assert.equal((slotHtml.match(/data-cfg-tier-shell/g) || []).length, 1);

  /* 反复派发高频事件（workbench-state / scope-changed / config-tier-changed / modules-ready），始终严格为 1 */
  for (let i = 0; i < 6; i++) {
    win.dispatchEvent(new win.CustomEvent("companion:workbench-state"));
    win.dispatchEvent(new win.CustomEvent("companion:scope-changed"));
    win.dispatchEvent(new win.CustomEvent("companion:modules-ready"));
  }
  win.CompanionConfigTiers.setTier("core");
  assert.equal((slotHtml.match(/data-cfg-tier-shell/g) || []).length, 1, "高频事件叠加切档后槽位内仍必须严格为 1 个");
  assert.match(slotHtml, /data-active-tier="core"/);
  assert.equal((slotHtml.match(/data-cfg-core-jump="/g) || []).length, 6);

  /* 卸载后监听必须彻底清理，不再响应后续事件 */
  win.CompanionAppearancePage.unmount();
  assert.equal(winListeners.get("companion:config-tier-changed")?.size || 0, 0);
  assert.equal(winListeners.get("companion:workbench-state")?.size || 0, 0);
  assert.equal(winListeners.get("companion:scope-changed")?.size || 0, 0);
  assert.equal(winListeners.get("companion:modules-ready")?.size || 0, 0);

  /* 静态防回退：app.js 不得再向非外观页无条件注入配置视图条 */
  const appSrc = readPageFile("app.js");
  assert.doesNotMatch(appSrc, /insertConfigTierShell\s*\(/, "app.js 不得保留非外观页无条件注入函数");
  assert.match(appSrc, /function\s+pruneStrayConfigTierShells\s*\(/, "app.js 必须保留外观页外残留清理函数");
});

test("静态工程门禁：零原生 alert/confirm/prompt、脚本哈希与样式注册表完整", () => {
  const checkedScripts = [
    "config-tiers.js",
    "preset-diff-undo.js",
    "appearance-page.js",
    "app.js",
    "workbench-page.js",
    "contact-page.js",
    "reply-page.js",
    "laya-control-center.js",
  ];
  for (const name of checkedScripts) {
    const src = readPageFile(name)
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/(^|[^:\\])\/\/[^\n]*/g, "$1");
    assert.doesNotMatch(src, /\b(?:window\.)?(?:alert|confirm|prompt)\s*\(/, `${name} 不得使用原生弹窗`);
  }

  const indexHtml = readPageFile("index.html");
  assert.match(indexHtml, /<script defer src="config-tiers\.js\?v=[0-9a-f]{12}"><\/script>/);
  assert.match(indexHtml, /<script defer src="preset-diff-undo\.js\?v=[0-9a-f]{12}"><\/script>/);
  assert.ok(
    indexHtml.indexOf('src="config-tiers.js') < indexHtml.indexOf('src="app.js')
    && indexHtml.indexOf('src="preset-diff-undo.js') < indexHtml.indexOf('src="app.js'),
    "新模块必须在 app.js 之前加载",
  );

  const cssSources = JSON.parse(readPageFile("css-sources.json"));
  assert.ok(cssSources.includes("config-tiers-preset-diff.css"));

  const cssText = readPageFile("config-tiers-preset-diff.css");
  assert.match(cssText, /prefers-reduced-motion:\s*reduce/);
  assert.doesNotMatch(cssText, /#[0-9a-fA-F]{3,8}\b/, "新样式不得出现硬编码十六进制色值");
  assert.doesNotMatch(cssText, /\brgba?\s*\(/, "新样式不得出现硬编码 rgb/rgba 色值");
});

test("与 #1230 精简私聊布局优雅共存：外观页双注册、view-mode-changed 联动刷新且导航双过滤不互踩", () => {
  const winListeners = new Map();
  let slotHtml = "";
  let rootHtml = "";
  let currentViewMode = "full";
  const registeredSources = new Map();
  const simpleSwitchNode = {
    attrs: {},
    classList: {
      set: new Set(),
      toggle(cls, flag) { if (flag) this.set.add(cls); else this.set.delete(cls); },
    },
    setAttribute(k, v) { this.attrs[k] = String(v); },
  };
  const slotNode = {
    get innerHTML() { return slotHtml; },
    set innerHTML(v) { slotHtml = String(v); },
    closest: () => ({ hidden: false }),
    querySelector: () => null,
    querySelectorAll: () => [],
    contains: () => false,
  };
  const root = {
    get innerHTML() { return rootHtml; },
    set innerHTML(v) {
      rootHtml = String(v);
      const match = rootHtml.match(/data-ap-config-tier-slot>([\s\S]*?)<\/div>\s*<\/section>/);
      slotHtml = match ? match[1] : "";
    },
    querySelector(sel) {
      if (sel === "[data-ap-config-tier-slot]") return slotNode;
      if (sel === "[data-ap-simple-private]") return simpleSwitchNode;
      return null;
    },
    querySelectorAll: () => [],
    addEventListener() {},
    removeEventListener() {},
  };

  const { win } = loadInSandbox(["config-tiers.js", "appearance-page.js"], {
    document: {
      documentElement: { dataset: {} },
      activeElement: null,
      getElementById: () => null,
    },
    matchMedia: () => ({ matches: false }),
    addEventListener(type, fn) {
      if (!winListeners.has(type)) winListeners.set(type, new Set());
      winListeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      winListeners.get(type)?.delete(fn);
    },
    dispatchEvent(evt) {
      for (const fn of [...(winListeners.get(evt.type) || [])]) fn(evt);
    },
    CompanionTheme: { THEMES: [{ id: "courtyard", label: "庭院", note: "清爽", mode: "light" }] },
    CompanionProduct: {
      hosted: () => true,
      appearance: () => ({ theme: "courtyard", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      dimensions: {},
      followLight: () => false,
      viewMode: () => currentViewMode,
      setViewMode: mode => { currentViewMode = mode; },
    },
    CompanionDisplayPreferences: { largeText: () => false, liteRoom3D: () => false },
    CompanionSearchRegistry: {
      register(id, fn) { registeredSources.set(id, fn); },
    },
  });

  assert.equal(typeof registeredSources.get("module.appearance"), "function", "必须保留 #1230 外观与可读性搜索词条");
  assert.equal(typeof registeredSources.get("module.appearance.config_tier"), "function", "必须保留配置视图层级搜索词条");
  const baseItems = registeredSources.get("module.appearance")();
  assert.ok(baseItems.some(item => item.field === "appearance_simple_private"), "精简私聊视图搜索词条不得丢失");

  win.CompanionAppearancePage.mount(root);
  assert.match(rootHtml, /data-ap-simple-private/, "外观页必须保留 #1230 精简私聊视图开关");
  assert.equal((rootHtml.match(/data-cfg-tier-shell/g) || []).length, 1, "外观页必须共存且仅保留 1 份配置视图切换条");

  currentViewMode = "simple_private";
  win.dispatchEvent(new win.CustomEvent("companion:view-mode-changed"));
  assert.equal(simpleSwitchNode.attrs["aria-checked"], "true");
  assert.equal((slotHtml.match(/data-cfg-tier-shell/g) || []).length, 1, "切换精简私聊视图后槽位内配置视图条仍恒为 1");

  win.CompanionAppearancePage.unmount();
  assert.equal(winListeners.get("companion:view-mode-changed")?.size || 0, 0, "卸载时应解绑 view-mode-changed");

  const appSrc = readPageFile("app.js");
  assert.match(
    appSrc,
    /function\s+renderShellNavigation\s*\(\)[\s\S]{0,1400}syncRailTierFiltering\s*\(\)/,
    "renderShellNavigation() 必须在重绘左栏导航后同步执行 syncRailTierFiltering() 以与 #1230 共存",
  );
});
