"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const LIFE_DIR = path.join(ROOT, "pages", "日记与生活");
const HOUSE_DIR = path.join(ROOT, "pages", "陪伴小屋");

function createDomElement(tag, id = "") {
  const listeners = new Map();
  const el = {
    tagName: String(tag || "DIV").toUpperCase(),
    id,
    className: "",
    textContent: "",
    innerHTML: "",
    value: "",
    checked: false,
    disabled: false,
    hidden: false,
    open: false,
    readOnly: false,
    style: {},
    dataset: {},
    attributes: new Map(),
    children: [],
    classList: {
      toggle() {},
      add() {},
      remove() {},
    },
    setAttribute(k, v) { this.attributes.set(k, String(v)); },
    getAttribute(k) { return this.attributes.get(k) ?? null; },
    addEventListener(type, fn) { listeners.set(type, fn); },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = [...nodes]; },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    closest() { return null; },
  };
  return el;
}

function collectText(node) {
  if (!node) return "";
  if (typeof node === "string") return node;
  return [node.textContent || "", ...(node.children || []).map(collectText)].filter(Boolean).join(" ");
}

async function runLifeApp(statusOverride = {}) {
  const source = fs.readFileSync(path.join(LIFE_DIR, "app.js"), "utf8");
  const elements = new Map();
  const ids = [
    "role", "participant", "host-state", "routine-state", "life-toolbar",
    "host-state-card", "routine-state-card", "next-routines", "sleep-overview",
    "sleep-summary-pills", "sleep-scope", "sleep-executor", "sleep-next",
    "sleep-active-wake", "sleep-active-wake-card", "sleep-pressure",
    "sleep-pressure-card", "sleep-pressure-bar", "sleep-debt", "sleep-debt-card",
    "sleep-debt-hint", "sleep-workload", "sleep-workload-card", "sleep-workload-bar",
    "sleep-recommended", "sleep-recommended-card", "journal-list", "journal-detail",
    "reading-list", "sleep-list", "receipt-list", "retry-id", "retry-date",
    "retry-form", "refresh", "notice", "editor", "start-host", "stop-host",
    "config-form", "newer", "older", "more-activities", "more-reading", "more-sleep",
    "backfill-badge", "reading-pager", "reading-prev", "reading-next", "reading-page-label",
  ];
  for (const id of ids) elements.set(id, createDomElement("div", id));
  const document = {
    hidden: false,
    documentElement: { dataset: {} },
    getElementById: id => {
      if (!elements.has(id)) elements.set(id, createDomElement("div", id));
      return elements.get(id);
    },
    createElement: tag => createDomElement(tag),
    querySelectorAll: () => [],
    querySelector: () => null,
    addEventListener() {},
  };
  const baseStatus = {
    role_id: "测试角色",
    participant: "测试私聊",
    host_state: "running",
    view_token: "v1",
    edit_token: "e1",
    config: {
      enabled: true, diary_enabled: true, sleep_enabled: true, reading_enabled: false,
      derive_enabled: true, timezone: "Asia/Shanghai", sleep_timezone: "Asia/Shanghai",
      timezone_mode: "follow_user", diary_time: "23:50", sleep_time: "00:30",
      sleep_variation_minutes: 20, sleep_window_minutes: 120, sleep_minutes: 480,
    },
    journals: [],
    activities: [],
    receipts: [],
    running: [],
    next_date: null,
    next_activity: null,
    sleep_schedule: null,
    ...statusOverride,
  };
  const bridge = {
    ready: async () => bridge,
    getContext: () => ({ pageName: "life", display: { role_name: "测试角色", subject_name: "测试对象" } }),
    apiGet: async () => structuredClone(baseStatus),
    apiPost: async () => ({ status: "ok", data: {} }),
  };
  const sandbox = {
    window: {
      AstrBotPluginPage: bridge,
      crypto: { getRandomValues(b) { b.fill(1); return b; } },
    },
    document,
    Intl,
    Date,
    Math,
    Number,
    String,
    Object,
    Array,
    Set,
    Map,
    JSON,
    Option: class { constructor(text, value) { this.textContent = text; this.value = value; } },
    setTimeout: () => 1,
    clearTimeout() {},
  };
  vm.runInNewContext(source, sandbox, { filename: path.join(LIFE_DIR, "app.js") });
  await new Promise(setImmediate);
  await new Promise(setImmediate);
  return { elements };
}

test("日记与生活：渲染 item.sleep 实睡/中断/宽限、interrupted 状态不谎报睡眠中、重度欠睡 danger 与 total=0 守卫", async () => {
  // 1. Interrupted state + heavy debt (320m) + sleep card with item.sleep & checkpoint + zero-total reading guard.
  const interrupted = await runLifeApp({
    sleep_schedule: {
      enabled: true,
      executor_is_current: true,
      executor_state: "available",
      sleep_state: "interrupted",
      active_wake_at: null,
      pause_wake_until: "2026-12-24T18:10:00Z",
      recommended_duration_minutes: 600,
      physiology: {
        sleep_pressure: 58,
        sleep_debt_minutes: 320,
        workload_score: 42,
        awake_minutes: 20,
        has_sleep_history: true,
      },
    },
    activities: [
      {
        activity_id: "sleep-intr-1",
        revision: 3,
        kind: "sleep",
        state: "paused",
        title: "夜间睡眠",
        checkpoint: "用户消息打断睡眠；进入清醒宽限后再评估是否续睡",
        started_at: "2026-12-24T16:30:00Z",
        updated_at: "2026-12-24T17:40:00Z",
        due_at: "2026-12-25T00:30:00Z",
        sleep: {
          kind: "night",
          target_minutes: 600,
          slept_seconds: 338 * 60,
          interruptions: 3,
          early_interruptions: 2,
          wake_until: "2026-12-24T18:10:00Z",
        },
        view_token: "vt-s1",
      },
      {
        activity_id: "book-zero-total",
        revision: 1,
        kind: "reading",
        state: "planned",
        title: "空进度书目",
        started_at: "2026-12-24T10:00:00Z",
        book_progress: { completed: 0, total: 0 },
        view_token: "vt-r1",
      },
    ],
  });

  // Active wake card must say 睡眠中断 · 清醒宽限至 (never 睡眠中) with warn tone!
  assert.match(interrupted.elements.get("sleep-active-wake").textContent, /^睡眠中断 · 清醒宽限至 /);
  assert.equal(interrupted.elements.get("sleep-active-wake-card").dataset.tone, "warn");
  const pillTexts = interrupted.elements.get("sleep-summary-pills").children.map(c => c.textContent);
  assert.match(pillTexts[0], /^睡眠中断 · 清醒宽限至 /);
  assert.ok(!pillTexts.includes("睡眠中"));

  // Heavy debt >= 240m: danger tone + X 小时 Y 分（N 分钟） format.
  assert.equal(interrupted.elements.get("sleep-debt").textContent, "5 小时 20 分（320 分钟）");
  assert.equal(interrupted.elements.get("sleep-debt-card").dataset.tone, "danger");

  // Sleep card displays credited slept duration, target, interruption + early-interruption count, and checkpoint!
  const sleepCardText = collectText(interrupted.elements.get("sleep-list"));
  assert.match(sleepCardText, /实睡 5 小时 38 分 \/ 目标 10 小时 · 中断 3 次（早醒 2 次）/);
  assert.match(sleepCardText, /清醒宽限至/);
  assert.match(sleepCardText, /用户消息打断睡眠/);

  // Reading card with total=0 must NOT render NaN% or Infinity%.
  const readingCardText = collectText(interrupted.elements.get("reading-list"));
  assert.doesNotMatch(readingCardText, /NaN|Infinity/);

  // 2. Negative debt clamped to 0 (ok) & sleeping recovery hint shown while sleeping with debt.
  const negativeDebt = await runLifeApp({
    sleep_schedule: {
      enabled: true,
      executor_is_current: true,
      executor_state: "available",
      sleep_state: "awake",
      active_wake_at: null,
      physiology: { sleep_pressure: 12, sleep_debt_minutes: -45, workload_score: 10, has_sleep_history: true },
    },
  });
  assert.equal(negativeDebt.elements.get("sleep-debt").textContent, "0 分钟");
  assert.equal(negativeDebt.elements.get("sleep-debt-card").dataset.tone, "ok");

  const sleepingRecovering = await runLifeApp({
    sleep_schedule: {
      enabled: true,
      executor_is_current: true,
      executor_state: "available",
      sleep_state: "sleeping",
      active_wake_at: "2026-12-25T00:30:00Z",
      physiology: { sleep_pressure: 0, sleep_debt_minutes: 150, workload_score: 20, has_sleep_history: true },
    },
  });
  assert.match(sleepingRecovering.elements.get("sleep-debt-hint").textContent, /正在睡眠恢复中/);
});

test("陪伴小屋 home-sidebar：优先使用 body_sleep.slept_minutes 且中断态显示睡眠中断不虚增墙钟时长", () => {
  const window = {};
  const document = { addEventListener() {} };
  vm.runInNewContext(fs.readFileSync(path.join(HOUSE_DIR, "home-sidebar.js"), "utf8"), {
    window, document, Intl, Date, Number, String, Object, Array, Set, Map, RegExp, Math, Boolean,
  });
  const sidebar = window.CompanionHomeSidebar;
  const startedAt = "2026-12-24T16:33:00Z";
  const now = Date.parse("2026-12-25T00:21:00Z"); // 468m wall clock since startedAt

  // 1. Sleeping: prefers credited slept_minutes (338m = 5 小时 38 分) over raw wall-clock 7 小时 48 分!
  const sleepingHtml = sidebar.renderState({
    now,
    state: {
      settings: { enabled: true, sleep_enabled: true },
      state: { state: "ready", updated_at: "2026-12-24T16:20:00Z", values: { sleep: "睡着了" } },
      body_sleep: { state: "sleeping", started_at: startedAt, slept_minutes: 338 },
      sleep_schedule: { enabled: true, sleep_state: "sleeping" },
    },
    life: { activities: [] },
  });
  assert.match(sleepingHtml, /睡眠中 · 已睡 5 小时 38 分/);
  assert.doesNotMatch(sleepingHtml, /7 小时 48 分/);

  // 2. Interrupted: renders 睡眠中断 · 已睡 5 小时 38 分 with warn tone and never ticks wall-clock delta!
  const interruptedHtml = sidebar.renderState({
    now: now + 45 * 60000,
    state: {
      settings: { enabled: true, sleep_enabled: true },
      state: { state: "ready", updated_at: "2026-12-24T23:40:00Z", values: { sleep: "半醒" } },
      body_sleep: { state: "interrupted", started_at: startedAt, slept_minutes: 338, wake_until: "2026-12-25T00:50:00Z" },
      sleep_schedule: { enabled: true, sleep_state: "interrupted" },
    },
    life: { activities: [] },
  });
  assert.match(interruptedHtml, /睡眠中断 · 已睡 5 小时 38 分/);
  assert.match(interruptedHtml, /data-tone="warn"/);
});

test("陪伴小屋 state-page：interrupted 节律映射为睡眠中断，并用欠睡/睡眠压力替换上次睡眠偏短", async () => {
  const target = {
    target_id: "t1",
    bot_id: "bot-1",
    scope_kind: "private",
    roles: [{ role_id: "role-1", state_api: "/astrbot_plugin_private_companion/state/t1" }],
  };
  const status = {
    state: { state: "saved", updated_at: "2026-12-25T00:10:00Z", values: { energy: 55, sleep: "半醒" } },
    settings: { enabled: true, sleep_enabled: true, energy_enabled: true },
    sleep_schedule: {
      enabled: true,
      time: "00:30",
      timezone: "Asia/Shanghai",
      duration_minutes: 480,
      variation_minutes: 20,
      executor_state: "available",
      executor_is_current: true,
      sleep_state: "interrupted",
      active_wake_at: null,
      pause_wake_until: "2026-12-25T00:40:00Z",
      physiology: { sleep_pressure: 52, sleep_debt_minutes: 140, workload_score: 30, has_sleep_history: true },
      rhythm: { phase: "interrupted", basis: "execution_receipt", sleep_debt_minutes: 140, sleep_pressure: 52 },
    },
    body_sleep: {
      state: "interrupted",
      started_at: "2026-12-24T16:30:00Z",
      wake_until: "2026-12-25T00:40:00Z",
      slept_minutes: 330,
      target_minutes: 510,
      interruptions: 2,
      early_interruptions: 2,
      sleep_debt_minutes: 140,
      sleep_pressure: 52,
    },
    maintenance: { enabled: true },
  };
  const bridge = {
    ready: async () => ({ pluginName: "astrbot_plugin_private_companion" }),
    apiGet: async () => ({ status: "ok", data: status }),
  };
  const root = {
    isConnected: true, innerHTML: "",
    addEventListener() {}, removeEventListener() {},
    querySelector: () => null, querySelectorAll: () => [], contains: () => false,
  };
  const window = {
    CompanionProduct: {
      hosted: () => true, scopeKey: () => "private:role-1", bridgeNow: () => bridge,
      directory: () => ({ installation_id: "i1", operator_id: "op", targets: [target] }),
      selection: () => ({ target_id: "t1", bot_id: "bot-1", role_id: "role-1" }),
      roleTarget: () => target,
    },
    CompanionStateEditor: {
      create: () => ({
        setScope() {}, setStatus() {}, invalidate() {}, markup: () => "", destroy() {},
        discardIfPristine: () => true, interacting: false,
      }),
    },
  };
  const document = { addEventListener() {}, querySelector: () => null, body: { classList: { toggle() {} } }, hidden: false };
  vm.runInNewContext(fs.readFileSync(path.join(HOUSE_DIR, "state-page.js"), "utf8"), {
    window, document, Promise, Intl, Date, console, setTimeout: () => 1, clearTimeout() {},
  });
  const page = window.CompanionStatePage;
  await page.mount(root, { section: "state", feature: "sleep" });
  await new Promise(r => setTimeout(r, 15));

  assert.match(root.innerHTML, /睡眠中断/);
  assert.doesNotMatch(root.innerHTML, /节律观察中/);
  assert.doesNotMatch(root.innerHTML, /上次睡眠偏短/);
  assert.match(root.innerHTML, /欠睡 140 分钟/);
  assert.match(root.innerHTML, /睡眠压力 52\/100/);
  assert.match(root.innerHTML, /实睡 330 \/ 目标 510 分钟/);
  assert.match(root.innerHTML, /中断 2 次（早醒 2 次）/);
  page.unmount();
});

test("陪伴小屋 app.js 与 perception-overview.js 守卫：bed chip 区分中断、null 能量不渲染 meter、负天数不显示 -N 天后", () => {
  const appSrc = fs.readFileSync(path.join(HOUSE_DIR, "app.js"), "utf8");

  // Extract furniturePanelStatus & observationContent cleanly to verify exact runtime behavior.
  const fStart = appSrc.indexOf("function furniturePanelStatus(");
  const fEnd = appSrc.indexOf("function syncFurniturePanelStatus(", fStart);
  assert.ok(fStart > 0 && fEnd > fStart);
  const furnitureSandbox = {
    product: {
      connection: () => ({ state: "connected" }),
      directory: () => ({}),
      role: () => ({ life_api: "/life" }),
      capability: () => false,
      unavailableCode: () => "",
      data: {
        life: {
          host_state: "running",
          config: { enabled: true, sleep_enabled: true },
          sleep_schedule: { enabled: true, sleep_state: "interrupted", active_wake_at: null, pause_wake_until: "2026-12-25T00:40:00Z" },
          activities: [{ kind: "sleep", state: "paused" }],
        },
        state: { body_sleep: { state: "interrupted" } },
      },
    },
    capabilityStatus: () => ["已就绪", ""],
  };
  vm.runInNewContext(appSrc.slice(fStart, fEnd) + "\nthis.__fn = furniturePanelStatus;", furnitureSandbox);
  assert.deepEqual([...furnitureSandbox.__fn("bed", {})], ["睡眠中断", "amber"]);

  furnitureSandbox.product.data.life.sleep_schedule.sleep_state = "sleeping";
  furnitureSandbox.product.data.life.sleep_schedule.active_wake_at = "2026-12-25T01:00:00Z";
  assert.deepEqual([...furnitureSandbox.__fn("bed", {})], ["睡眠中", "lavender"]);

  // Verify null / "" energy guard in observationContent.
  const oStart = appSrc.indexOf("function observationContent()");
  const oEnd = appSrc.indexOf("function homeAgendaCard()", oStart);
  assert.ok(oStart > 0 && oEnd > oStart);
  const obsSandbox = {
    observationFilter: "state",
    escapeHTML: s => String(s),
    chip: s => s,
    I: () => "",
    homeAgendaCard: () => "",
    homeMemoryCard: () => "",
    product: {
      stateValues: () => ({ energy: null, mood: "平静" }),
      unavailableReason: () => "",
    },
  };
  vm.runInNewContext(appSrc.slice(oStart, oEnd) + "\nthis.__obs = observationContent;", obsSandbox);
  const nullEnergyHtml = obsSandbox.__obs();
  assert.doesNotMatch(nullEnergyHtml, /心理能量 null/);
  assert.doesNotMatch(nullEnergyHtml, /<meter/);

  obsSandbox.product.stateValues = () => ({ energy: "", mood: "平静" });
  assert.doesNotMatch(obsSandbox.__obs(), /<meter/);

  obsSandbox.product.stateValues = () => ({ energy: 64, mood: "平静" });
  assert.match(obsSandbox.__obs(), /心理能量.*64.*<meter/s);

  // Verify perception-overview daysText handles negative days cleanly.
  const poSrc = fs.readFileSync(path.join(HOUSE_DIR, "perception-overview.js"), "utf8");
  const m = poSrc.match(/const daysText = ([^\n;]+);/);
  assert.ok(m, "daysText helper must exist in perception-overview.js");
  const daysText = vm.runInNewContext(`(${m[1]})`);
  assert.equal(daysText(-3), "3 天前");
  assert.equal(daysText(0), "今天");
  assert.equal(daysText(1), "明天");
  assert.equal(daysText(4), "4 天后");
});
