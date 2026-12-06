/* Read-only runtime health badge tests for pages/陪伴小屋/state-contact.js. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

const pageRoot = path.resolve(__dirname, "../pages/陪伴小屋");

function loadStateContact() {
  const ctx = vm.createContext({ window: {}, Date, Number, Object, String, Array });
  vm.runInContext(
    fs.readFileSync(path.join(pageRoot, "state-contact.js"), "utf8"),
    ctx,
    { filename: "state-contact.js" }
  );
  return ctx.window.CompanionStateContact;
}

const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function baseValue(overrides = {}) {
  const purposes = {
    chat: { label: "日常话题", allowed: true, reason: null },
  };
  return {
    settings: {
      enabled: true,
      automatic_enabled: true,
      pause_until: "",
      note: "",
      quiet_enabled: false,
      quiet_start: "23:00",
      quiet_end: "07:00",
      quiet_timezone: "Asia/Shanghai",
      idle_seconds: 900,
      interval_seconds: 3600,
      event_max_age_seconds: 3600,
      max_contacts_24h: 3,
      silence_min_confidence: 0.66,
      silence_feedback_penalty: 0.2,
      weather_checkin_enabled: false,
      weather_checkin_time: "08:30",
      weather_sample_minutes: 60,
      weather_change_enabled: false,
      dedup_weather_window_minutes: 1080,
      official_weather_alert_enabled: false,
      official_alert_poll_minutes: 5,
      official_alert_min_severity: "",
      "chat.enabled": true,
      "chat.weight": 1,
      "chat.pause_until": "",
    },
    edit_token: "tok-1",
    purposes,
    host_state: "running",
    effective: {
      allowed: true,
      reason: null,
      automatic_allowed: true,
      automatic_reason: null,
      model_registered: true,
      readonly_fields: [],
    },
    watchdog_stats: { recovered_count: 0, last_recovered_at: null, last_reason: null },
    ...overrides,
  };
}

test("state-contact renders plain 运行中 when healthy with zero recoveries", () => {
  const contact = loadStateContact();
  const html = contact.summary(baseValue(), escapeHtml);
  assert.match(html, /运行与模型<\/dt><dd><span class="state-host-health is-running">运行中<\/span> · 联系模型已登记/);
  assert.doesNotMatch(html, /自动恢复/);
  assert.doesNotMatch(html, /已熔断/);
});

test("state-contact renders 24h auto-recovery count and plain-Chinese tooltip when recovered", () => {
  const contact = loadStateContact();
  const html = contact.summary(
    baseValue({
      watchdog_stats: {
        recovered_count: 2,
        last_recovered_at: "2026-12-06T12:00:00+00:00",
        last_reason: "stale_worker_cancelled",
      },
    }),
    escapeHtml
  );
  assert.match(html, /运行中 · 近 24h 自动恢复 2 次/);
  assert.match(html, /上次状态刷新超时卡住，已自动重启恢复/);
});

test("state-contact renders 运行异常（已熔断） and escapes failure_code when faulted", () => {
  const contact = loadStateContact();
  const html = contact.summary(
    baseValue({
      host_state: "faulted",
      failure_code: '<script>alert(1)</script>',
    }),
    escapeHtml
  );
  assert.match(html, /运行异常（已熔断）/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
});
