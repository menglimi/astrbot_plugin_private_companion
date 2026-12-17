"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function loadHomeSidebar() {
  const window = {};
  const document = { addEventListener() {} };
  vm.runInNewContext(readPage("home-sidebar.js"), {
    window, document, Intl, Date, Number, String, Object, Array, Set, Map, RegExp, Math, Boolean,
  });
  return window.CompanionHomeSidebar;
}

test("首页日程规划失败时展示一键重新生成日程按钮并保留私聊口令提示", () => {
  const sidebar = loadHomeSidebar();
  const now = new Date("2026-12-17T08:30:00+08:00");
  const failedState = {
    state: "saved",
    timezone: "Asia/Shanghai",
    planning: {
      enabled: true,
      calendar_enabled: true,
      running: false,
      daily_result: {
        state: "failed",
        reason: "模型请求超时",
        day: "2026-12-17",
      },
      next_check: "2026-12-17T09:00:00+08:00",
    },
  };
  const failedLife = {
    state: "ok",
    timezone: "Asia/Shanghai",
    events: [],
    calendar: { enabled: true },
  };

  // 失败空闲态：展示一键按钮并保留私聊口令提示
  const idleHtml = sidebar.renderSchedule({ state: failedState, life: failedLife, now });
  assert.match(idleHtml, /data-agenda-regenerate-plan/);
  assert.match(idleHtml, /重新生成日程/);
  assert.match(idleHtml, /重新生成日程」/);
  assert.doesNotMatch(idleHtml, /data-agenda-regenerate-plan[^>]*disabled/);

  // 提交中态：按钮禁用并展示加载状态
  const loadingHtml = sidebar.renderSchedule({ state: failedState, life: failedLife, now, planningRegenerating: true });
  assert.match(loadingHtml, /data-agenda-regenerate-plan[^>]*disabled/);
  assert.match(loadingHtml, /正在重新规划…/);
  assert.match(loadingHtml, /loader-circle/);

  // 回执提示正常展示
  const fbHtml = sidebar.renderSchedule({
    state: failedState,
    life: failedLife,
    now,
    planningFeedback: "请先更新后端后再试",
  });
  assert.match(fbHtml, /请先更新后端后再试/);
});

test("状态页在规划失败时展示一键重新生成按钮并触发 calendar.plan 指令", async () => {
  const posts = [];
  let postError = null;
  let statusCalls = 0;
  const target = {
    target_id: "selected",
    bot_id: "bot-1",
    scope_kind: "private",
    roles: [{ role_id: "role-1", state_api: "/astrbot_plugin_private_companion/state/selected" }],
  };
  const statusPayload = {
    state: { state: "saved", updated_at: "2026-12-17T00:10:00Z", values: { energy: 72, health: "良好", hunger: "不饿", mood: "平静" } },
    settings: {
      enabled: true,
      calendar_enabled: true,
      planning_enabled: true,
      energy_enabled: true,
      sleep_enabled: true,
      health_enabled: true,
      hunger_enabled: true,
      mood_enabled: true,
    },
    sleep_schedule: { enabled: true },
    maintenance: { enabled: true },
    planning: {
      enabled: true,
      calendar_enabled: true,
      running: false,
      daily_result: {
        state: "failed",
        reason: "模型响应格式异常",
        day: "2026-12-17",
      },
      next_check: "2026-12-17T02:00:00Z",
    },
  };
  const bridge = {
    ready: async () => ({ pluginName: "astrbot_plugin_private_companion" }),
    apiGet: async () => { statusCalls += 1; return { status: "ok", data: statusPayload }; },
    apiPost: async (route, body) => {
      posts.push({ route, body });
      if (postError) throw postError;
      return { status: "ok", data: { accepted: true } };
    },
  };
  const listeners = new Map();
  const root = {
    isConnected: true,
    innerHTML: "",
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    contains: () => false,
  };
  const window = {
    CompanionProduct: {
      hosted: () => true,
      scopeKey: () => "private:role-1",
      bridgeNow: () => bridge,
      directory: () => ({ installation_id: "install", operator_id: "operator", targets: [target] }),
      selection: () => ({ target_id: "selected", bot_id: "bot-1", role_id: "role-1" }),
      roleTarget: () => target,
      refreshSummary: async () => true,
    },
    CompanionStateEditor: {
      create: () => ({
        setScope() {}, setStatus() {}, invalidate() {}, markup: () => "", destroy() {},
        discardIfPristine: () => true, click: () => false, interacting: false,
      }),
    },
  };
  const document = { addEventListener() {}, querySelector: () => null, body: { classList: { toggle() {} } }, hidden: false };
  vm.runInNewContext(readPage("state-page.js"), {
    window, document, Promise, Intl, Date, console, setTimeout: () => 1, clearTimeout() {},
  });
  const page = window.CompanionStatePage;
  await page.mount(root, { section: "state", feature: null });
  await new Promise(r => setTimeout(r, 15));

  assert.match(root.innerHTML, /data-state-regenerate-plan/);
  assert.match(root.innerHTML, /重新生成日程/);

  // 点击一键重新生成按钮
  const clickHandler = listeners.get("click");
  assert.equal(typeof clickHandler, "function");
  const fakeBtn = {
    dataset: { stateRegeneratePlan: "" },
    closest: sel => (sel.includes("data-state-regenerate-plan") ? fakeBtn : null),
  };
  clickHandler({ target: fakeBtn, preventDefault() {} });
  await new Promise(r => setTimeout(r, 25));

  assert.equal(posts.length, 1);
  assert.match(posts[0].route, /\/command$/);
  assert.equal(posts[0].body.action, "calendar.plan");
  assert.equal(posts[0].body.mode, "daily");
  assert.equal(posts[0].body.refresh, true);
  assert.ok(posts[0].body.operation_key);
  assert.ok(statusCalls >= 2, "触发 calendar.plan 后应重新拉取状态");

  // 兼容旧后端返回 state_command_invalid 时的温和提示
  postError = Object.assign(new Error("state_command_invalid"), { code: "state_command_invalid" });
  clickHandler({ target: fakeBtn, preventDefault() {} });
  await new Promise(r => setTimeout(r, 25));
  assert.match(root.innerHTML, /重新生成日程/);
  page.unmount();
});

test("熟睡自然化标题与柔和投影屏蔽睡前旧心情与旧忙碌", () => {
  const sidebar = loadHomeSidebar();

  // 1. 历史机械睡眠标题按时段自然化
  assert.equal(sidebar.humanizeSleepTitle("角色开始一段睡眠", { start: "2026-12-17T00:20:00+08:00" }, null, "Asia/Shanghai"), "夜间睡眠");
  assert.equal(sidebar.humanizeSleepTitle("角色开始一段睡眠", { start: "2026-12-17T13:15:00+08:00" }, null, "Asia/Shanghai"), "午间小憩");
  assert.equal(sidebar.humanizeSleepTitle("角色短暂午休", { start: "2026-12-17T13:15:00+08:00" }, null, "Asia/Shanghai"), "午间小憩");

  const nightLife = {
    state: "ok",
    timezone: "Asia/Shanghai",
    activities: [
      { activity_id: "s1", kind: "sleep", state: "active", title: "角色开始一段睡眠", started_at: "2026-12-17T00:20:00+08:00", due_at: "2026-12-17T07:40:00+08:00" },
      { activity_id: "s2", kind: "sleep", state: "planned", title: "角色短暂午休", due_at: "2026-12-17T13:15:00+08:00" },
    ],
  };
  const nightHtml = sidebar.renderSchedule({ life: nightLife, now: Date.parse("2026-12-17T01:00:00+08:00") });
  assert.match(nightHtml, /夜间睡眠/);
  assert.match(nightHtml, /午间小憩/);
  assert.doesNotMatch(nightHtml, /角色开始一段睡眠|角色短暂午休/);

  // 2. 睡眠期间睡前陈旧快照自动投影为柔和休息提示
  const staleNow = new Date("2026-12-17T03:30:00+08:00");
  const staleState = {
    state: {
      state: "saved",
      updated_at: "2026-12-16T15:00:00+08:00",
      values: {
        energy: 64,
        health: "良好",
        hunger: "不饿",
        mood: "白天练琴很开心",
        busy: "随时能闲聊",
        sleep: "睡眠中",
        location: "房间",
      },
    },
    settings: {
      enabled: true, energy_enabled: true, health_enabled: true, hunger_enabled: true,
      mood_enabled: true, busy_enabled: true, sleep_enabled: true, location_enabled: true,
    },
    body_sleep: {
      state: "sleeping",
      started_at: "2026-12-17T00:20:00+08:00",
      planned_wake_at: "2026-12-17T07:40:00+08:00",
    },
  };
  const sleepingLife = {
    state: "ok",
    timezone: "Asia/Shanghai",
    body_sleep: staleState.body_sleep,
    events: [],
  };
  const cardHtml = sidebar.renderState({ state: staleState, life: sleepingLife, now: staleNow });
  assert.doesNotMatch(cardHtml, /随时能闲聊/, "熟睡期间不应继续展示睡前旧忙碌状态");
  assert.doesNotMatch(cardHtml, /白天练琴很开心/, "熟睡期间不应继续展示睡前旧心情");
  assert.match(cardHtml, /休息中 · 暂不打扰/);
  assert.match(cardHtml, /安睡中/);

  const ageLabel = sidebar.stateAge({ state: staleState, life: sleepingLife, now: Date.parse("2026-12-17T03:30:00+08:00") });
  assert.match(ageLabel, /睡眠中 · 醒后更新/);
});
