"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const readPage = name => fs.readFileSync(path.join(ROOT, "pages", "陪伴小屋", name), "utf8");

function mountStatePage(statusOverride = {}) {
  const target = {
    target_id: "selected",
    bot_id: "bot-1",
    scope_kind: "private",
    roles: [{ role_id: "role-1", state_api: "/astrbot_plugin_private_companion/state/selected" }],
  };
  const status = {
    state: {
      state: "saved",
      updated_at: "2026-12-06T16:23:56Z",
      values: {
        energy: 68,
        sleep: "困意已经上来了，已经躺好准备睡",
        location: "宿舍",
        busy: "睡前收整基本做完，正准备睡觉",
        hunger: "不饿",
        health: "良好",
        mood: "平静",
      },
    },
    settings: {
      enabled: true,
      energy_enabled: true,
      sleep_enabled: true,
      health_enabled: true,
      hunger_enabled: true,
      mood_enabled: true,
      location_enabled: true,
      busy_enabled: true,
    },
    sleep_schedule: { enabled: true },
    maintenance: {
      enabled: true,
      next_at: "2026-12-07T00:47:00Z",
      review_due_at: "2026-12-06T16:32:13Z",
      review_deferred_by_sleep: false,
    },
    body_sleep: null,
    ...statusOverride,
  };
  const bridge = {
    ready: async () => ({ pluginName: "astrbot_plugin_private_companion" }),
    apiGet: async () => ({ status: "ok", data: status }),
  };
  const window = {
    CompanionProduct: {
      hosted: () => true,
      scopeKey: () => "private:role-1",
      bridgeNow: () => bridge,
      directory: () => ({ installation_id: "install", operator_id: "operator", targets: [target] }),
      selection: () => ({ target_id: "selected", bot_id: "bot-1", role_id: "role-1" }),
      roleTarget: () => target,
    },
    CompanionStateEditor: {
      create: () => ({
        setScope() {},
        setStatus() {},
        invalidate() {},
        markup: () => "",
        destroy() {},
        discardIfPristine: () => true,
        interacting: false,
      }),
    },
  };
  const document = {
    addEventListener() {},
    querySelector: () => null,
    body: { classList: { toggle() {} } },
    hidden: false,
  };
  const root = {
    isConnected: true,
    innerHTML: "",
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    contains: () => false,
  };
  vm.runInNewContext(readPage("state-page.js"), {
    window, document, Promise, Intl, Date, console, setTimeout: () => 1, clearTimeout() {},
  });
  const page = window.CompanionStatePage;
  return { page, root, ready: page.mount(root, { section: "state", feature: null }) };
}

function loadHomeSidebar() {
  const window = {};
  const document = { addEventListener() {} };
  vm.runInNewContext(readPage("home-sidebar.js"), {
    window, document, Intl, Date, Number, String, Object, Array, Set, Map, RegExp, Math, Boolean,
  });
  return window.CompanionHomeSidebar;
}

test("state-page renders 复核预约 醒后复核 and paused-snapshot note during active sleep", async () => {
  const h = mountStatePage({
    body_sleep: {
      state: "sleeping",
      started_at: "2026-12-06T16:31:00Z",
      planned_wake_at: "2026-12-07T00:46:00Z",
    },
    maintenance: {
      enabled: true,
      next_at: "2026-12-07T00:47:00Z",
      review_due_at: "2026-12-06T16:32:13Z",
      review_deferred_by_sleep: true,
    },
  });
  await h.ready;
  assert.match(h.root.innerHTML, /复核预约 醒后复核/);
  assert.doesNotMatch(h.root.innerHTML, /复核预约 2026/);
  assert.match(h.root.innerHTML, /睡眠期间快照暂停更新/);
  assert.match(h.root.innerHTML, /实际睡眠回执 · 其余状态将在醒后刷新/);
  h.page.unmount();
});

test("state-page keeps normal review appointment timestamp when not deferred by sleep", async () => {
  const h = mountStatePage({
    body_sleep: { state: "awake" },
    maintenance: {
      enabled: true,
      next_at: "2026-12-07T01:00:00Z",
      review_due_at: "2026-12-07T00:55:00Z",
      review_deferred_by_sleep: false,
    },
  });
  await h.ready;
  assert.match(h.root.innerHTML, /复核预约 2026/);
  assert.doesNotMatch(h.root.innerHTML, /复核预约 醒后复核/);
  assert.doesNotMatch(h.root.innerHTML, /睡眠期间快照暂停更新/);
  h.page.unmount();
});

test("home-sidebar demotes overlapping wall-clock role_plan when ACTIVE sleep is running (single 进行中 badge)", () => {
  const { renderSchedule } = loadHomeSidebar();
  const now = Date.parse("2026-12-07T00:13:00Z"); // 08:13 Asia/Shanghai
  const state = {
    settings: { enabled: true, planning_timezone: "Asia/Shanghai" },
    state: { revision: 1, values: {} },
    occurrences: {
      items: [
        {
          id: "plan-wake",
          sequence: 0,
          kind: "role_plan",
          state: "accepted",
          title: "起床洗漱",
          start: "2026-12-06T23:00:00Z",
          end: "2026-12-06T23:50:00Z",
          detail: "早起",
        },
        {
          id: "plan-class",
          sequence: 0,
          kind: "role_plan",
          state: "accepted",
          title: "专业课（两节连堂）",
          start: "2026-12-07T00:00:00Z",
          end: "2026-12-07T01:40:00Z",
          detail: "早八专业课",
        },
      ],
      partial: false,
    },
    body_sleep: {
      state: "sleeping",
      started_at: "2026-12-06T16:31:00Z",
      planned_wake_at: "2026-12-07T00:46:00Z",
    },
    sleep_schedule: { enabled: true },
  };
  const life = {
    activities: [
      {
        activity_id: "sleep-1",
        kind: "sleep",
        state: "active",
        title: "角色开始一段睡眠",
        started_at: "2026-12-06T16:31:00Z",
        updated_at: "2026-12-06T16:31:00Z",
        due_at: "2026-12-07T00:46:00Z",
        checkpoint: "",
      },
    ],
    config: { diary_enabled: false },
  };

  const html = renderSchedule({ state, life, now });
  const badges = html.match(/<span class="home-agenda-now-badge">进行中<\/span>/g) || [];
  assert.equal(badges.length, 1, "active sleep overlapping role_plan must render exactly one 进行中 badge");
  assert.match(html, /data-sleep-deferred="true"[\s\S]*?专业课（两节连堂）[\s\S]*?计划时段（睡眠中）/);
  // Demoted role_plan row must NOT carry data-current="true" or aria-current="time".
  const classRow = html.match(/<li class="home-agenda-row"[^>]*data-sleep-deferred="true"[^>]*>[\s\S]*?<\/li>/);
  assert.ok(classRow, "expected sleep-deferred row markup");
  assert.doesNotMatch(classRow[0], /data-current="true"|aria-current="time"|home-agenda-now-badge/);

  // Fallback body:sleep row (when life.activities lacks the sleep entry) must also demote overlapping role_plan.
  const fallbackHtml = renderSchedule({ state, life: { activities: [], config: { diary_enabled: false } }, now });
  assert.equal((fallbackHtml.match(/<span class="home-agenda-now-badge">进行中<\/span>/g) || []).length, 1);
  assert.match(fallbackHtml, /计划时段（睡眠中）/);

  // Once awake, 专业课 becomes the single current row again with its 进行中 badge.
  const awakeState = { ...state, body_sleep: { state: "awake" } };
  const awakeLife = { activities: [], config: { diary_enabled: false } };
  const awakeHtml = renderSchedule({ state: awakeState, life: awakeLife, now });
  assert.equal((awakeHtml.match(/<span class="home-agenda-now-badge">进行中<\/span>/g) || []).length, 1);
  assert.doesNotMatch(awakeHtml, /data-sleep-deferred="true"|计划时段（睡眠中）/);
  assert.match(awakeHtml, /专业课（两节连堂）<\/strong><span class="home-agenda-now-badge">进行中<\/span>/);
});
