"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const pageRoot = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(pageRoot, name), "utf8");

test("life config-editor shows follow_user effective timezone callout and pauses city TZ fields while preserving values", async () => {
  const listeners = new Map();
  const host = {
    isConnected: true,
    innerHTML: "",
    classList: { add() {}, toggle() {}, remove() {} },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  const root = {
    classList: { add() {} },
    textContent: "",
    appendChild() {},
    querySelector: sel => (sel === '[data-config-host="life"]' ? host : null),
  };
  const statusPayload = {
    sections: {
      life: {
        settings: {
          enabled: true,
          timezone_mode: "follow_user",
          timezone: "Europe/Vienna",
          diary_enabled: true,
          diary_time: "23:50",
          sleep_enabled: true,
          sleep_time: "00:30",
          sleep_variation_minutes: 20,
          sleep_window_minutes: 120,
          sleep_minutes: 480,
          sleep_timezone: "Europe/Vienna",
          reading_enabled: false,
          reading_share_in_group: false,
          derive_enabled: true,
          diary_style_prompt: "",
          dream_theme_candidates: "",
          dream_mixed_themes_enabled: false,
          dream_intimate_theme_enabled: false,
          dream_afterglow_mode: "auto",
          enable_rest_reply_simulation: false,
          rest_sleep_action: "defer_15m",
          rest_reply_mode: "probability",
          rest_reply_probability: 10,
          rest_reply_llm_threshold: 0,
          rest_reply_active_windows: "",
          rest_reply_awake_grace_minutes: 15,
          enable_rest_backlog_reply: false,
          rest_backlog_max_messages: 8,
        },
        edit_token: "a".repeat(64),
        revision: 12,
        group_id: "role.life",
        scope: "window",
        apply_mode: "immediate",
        layers: ["role", "window"],
        provenance: {
          timezone_mode: { layer: "role", explicit: false },
          timezone: { layer: "role", explicit: false },
          sleep_timezone: { layer: "role", explicit: false },
        },
        window_override_fields: [],
        timezone_policy: {
          timezone_mode: "follow_user",
          user_timezone: "Asia/Shanghai",
          configured_role_timezone: "Europe/Vienna",
          effective_role_timezone: "Asia/Shanghai",
          is_cross_timezone: false,
        },
        fields: {
          enabled: { kind: "bool", write_layer: "window", editable_layers: ["window"], default: false },
          timezone_mode: { kind: "text", write_layer: "role", editable_layers: ["role"], default: "follow_user" },
          timezone: { kind: "text", write_layer: "role", editable_layers: ["role"], default: "Asia/Shanghai" },
          diary_enabled: { kind: "bool", write_layer: "window", editable_layers: ["window"], default: true },
          diary_time: { kind: "text", write_layer: "window", editable_layers: ["window"], default: "23:50" },
          sleep_enabled: { kind: "bool", write_layer: "role", editable_layers: ["role"], default: false },
          sleep_time: { kind: "text", write_layer: "role", editable_layers: ["role"], default: "00:30" },
          sleep_variation_minutes: { kind: "int", minimum: 0, maximum: 120, write_layer: "role", editable_layers: ["role"], default: 20 },
          sleep_window_minutes: { kind: "int", minimum: 0, maximum: 360, write_layer: "role", editable_layers: ["role"], default: 120 },
          sleep_minutes: { kind: "int", minimum: 1, maximum: 1440, write_layer: "role", editable_layers: ["role"], default: 480 },
          sleep_timezone: { kind: "text", write_layer: "role", editable_layers: ["role"], default: "Asia/Shanghai" },
        },
      },
    },
  };
  const bridge = {
    apiGet: async () => ({ status: "ok", data: statusPayload }),
    apiPost: async () => ({ status: "ok", data: {} }),
  };
  const ctx = vm.createContext({
    window: {
      CompanionProduct: {
        hosted: () => true,
        bridgeNow: () => bridge,
        bridgeFor: async () => bridge,
        scopeKey: () => "scope-life-1",
        selection: () => ({ target_id: "t1", role_id: "r1" }),
        role: () => ({ role_id: "r1", config_api: "/astrbot_plugin_private_companion/config" }),
        request: async () => statusPayload,
        relative: p => p.replace(/^\/astrbot_plugin_private_companion\//, ""),
        roleTarget: () => ({ target_id: "t1", bot_id: "b1", scope_kind: "private" }),
        directory: () => ({ installation_id: "inst", operator_id: "op", targets: [] }),
      },
      addEventListener() {},
      removeEventListener() {},
      dispatchEvent() {},
    },
    document: {
      createElement: tag => ({ tagName: tag.toUpperCase(), dataset: {}, className: "", innerHTML: "", setAttribute() {} }),
      addEventListener() {},
      removeEventListener() {},
    },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    Intl, Date, Promise, console, setTimeout, clearTimeout,
  });
  vm.runInContext(readPage("workbench-page.js"), ctx, { filename: "workbench-page.js" });
  vm.runInContext(readPage("config-editor.js"), ctx, { filename: "config-editor.js" });

  const mounted = ctx.window.CompanionConfigEditors.create(
    ["life"],
    () => root,
  );
  mounted.paint();
  await new Promise(resolve => setTimeout(resolve, 25));

  assert.match(host.innerHTML, /data-wb-tz-callout="follow_user"/);
  assert.match(host.innerHTML, /当前有效时区：Asia\/Shanghai/);
  assert.match(host.innerHTML, /跟随用户自动同步，下方独立城市时区暂停生效/);
  assert.match(host.innerHTML, /data-wb-row="timezone" data-wb-policy-paused="true"/);
  assert.match(host.innerHTML, /data-wb-row="sleep_timezone" data-wb-policy-paused="true"/);
  assert.match(host.innerHTML, /同频暂停生效/);
  // Stored city timezone value is preserved cleanly in draft
  assert.equal(mounted.state.instances[0].state.draft.timezone, "Europe/Vienna");
  assert.equal(mounted.state.instances[0].state.draft.sleep_timezone, "Europe/Vienna");
  assert.doesNotMatch(host.innerHTML, /本会话覆盖/);

  // Switching timezone_mode to role_city immediately un-pauses city TZ fields & preserves Europe/Vienna
  const onChange = listeners.get("change");
  assert.equal(typeof onChange, "function");
  onChange({
    target: {
      dataset: { wbField: "timezone_mode" },
      tagName: "SELECT",
      value: "role_city",
      closest: () => null,
    },
  });
  assert.match(host.innerHTML, /data-wb-tz-callout="role_city"/);
  assert.match(host.innerHTML, /当前有效时区：Europe\/Vienna/);
  assert.doesNotMatch(host.innerHTML, /data-wb-policy-paused="true"/);
  assert.equal(mounted.state.instances[0].state.draft.timezone, "Europe/Vienna");
  mounted.unmount();
});

test("perception-native-page calendar form shows follow_user callout and pauses calendar_timezone", async () => {
  const flush = () => new Promise(resolve => setImmediate(resolve));
  const requests = [];
  const win = {
    CompanionProduct: {
      hosted: () => true,
      scopeKey: () => "role-1",
      selection: () => ({ target_id: "t1", bot_id: "b1", role_id: "role-1" }),
      target: () => ({ target_id: "t1", bot_id: "b1", scope_kind: "private" }),
      windowRole: () => ({ role_id: "role-1", perception_native_api: "/astrbot_plugin_private_companion/perception-native" }),
      role: () => ({ role_id: "role-1", perception_native_api: "/astrbot_plugin_private_companion/perception-native" }),
      bridgeNow: () => win.AstrBotPluginPage,
      bridgeFor: () => ({ then: resolve => resolve(win.AstrBotPluginPage) }),
    },
    AstrBotPluginPage: {
      apiGet: route => new Promise(resolve => requests.push({ method: "GET", route, resolve })),
      apiPost: (route, body) => new Promise(resolve => requests.push({ method: "POST", route, body, resolve })),
    },
  };
  vm.runInNewContext(readPage("perception-native-page.js"), {
    window: win, AbortController, crypto, TextEncoder, setTimeout, clearTimeout, Intl,
  });
  const mkRoot = () => ({ isConnected: true, innerHTML: "", addEventListener() {} });
  const environment = mkRoot();
  const calendar = mkRoot();
  const model = mkRoot();
  const news = mkRoot();
  win.CompanionNativePerceptionPage.mount({ environment, calendar, model, news });

  requests[0].resolve({
    status: "ok",
    data: {
      timezone_policy: {
        timezone_mode: "follow_user",
        user_timezone: "Asia/Shanghai",
        configured_role_timezone: "Europe/Vienna",
        effective_role_timezone: "Asia/Shanghai",
        is_cross_timezone: false,
      },
      environment: {
        sources: { weather_ready: true, weather_provider: "open-meteo", alerts_ready: false },
        settings: {
          planning_timezone: "Europe/Vienna",
          planning_annual_calendars: "",
          planning_weather_enabled: false,
          planning_weather_location: "",
          planning_weather_max_age_minutes: 120,
        },
      },
      model: {
        edit_token: "rev-1",
        settings: {
          calendar_enabled: true, calendar_timezone: "Europe/Vienna",
          health_enabled: false, health_proactive_enabled: false,
          holiday_enabled: true, holiday_country: "CN",
          lunar_enabled: true, automatic_solar_terms_enabled: false, almanac_enabled: false,
          platform_enabled: true, model_route_enabled: true, configured_modalities_enabled: true, guidance: "",
        },
      },
      contact: {
        settings: {
          date_checkin_enabled: true,
          important_dates: "[]",
          important_date_lookahead_days: 0,
          quiet_timezone: "Asia/Shanghai",
          balance_awareness_enabled: true,
        },
        effective: { automatic_allowed: true },
      },
      news: {
        edit_token: "rev-1",
        source: { ready: false, assembled: false, kind: "rss", label: "" },
        diagnostic: {
          source: { ready: false, assembled: false, kind: "rss", label: "" },
          network_status: "not_checked",
          last_attempt_at: null,
          last_checked_at: null,
          failure: null,
          item_count: 0,
          candidate: false,
        },
        contact_enabled: false,
        automatic_enabled: false,
        settings: {
          news_share_enabled: false,
          "news.enabled": false,
          news_check_interval_minutes: 60,
          news_source_kind: "host",
          news_source_uid: "",
          news_source_url: "",
        },
      },
    },
  });
  await flush();

  assert.match(calendar.innerHTML, /data-native-tz-callout="follow_user"/);
  assert.match(calendar.innerHTML, /当前有效时区：Asia\/Shanghai/);
  assert.match(calendar.innerHTML, /data-native-policy-paused-row="calendar_timezone"/);
  assert.match(calendar.innerHTML, /同频暂停生效/);
  assert.match(calendar.innerHTML, /value="Europe\/Vienna"/);
  win.CompanionNativePerceptionPage.unmount();
});

test("state-maintenance datetime form shows follow_user effective timezone callout and dimmed city TZ", () => {
  const ctx = vm.createContext({ window: {}, Intl, Date, TextEncoder });
  vm.runInContext(readPage("state-maintenance.js"), ctx, { filename: "state-maintenance.js" });
  const m = ctx.window.CompanionStateMaintenance;
  const esc = v => String(v ?? "");

  const followHtml = m.form({
    kind: "datetime",
    values: { planning_timezone: "Europe/Vienna" },
    timezonePolicy: {
      timezone_mode: "follow_user",
      user_timezone: "Asia/Shanghai",
      effective_role_timezone: "Asia/Shanghai",
    },
  }, esc);
  assert.match(followHtml, /data-state-tz-callout="follow_user"/);
  assert.match(followHtml, /当前有效时区：Asia\/Shanghai/);
  assert.match(followHtml, /data-state-tz-paused="true"/);
  assert.match(followHtml, /已保留备用城市时区：Europe\/Vienna/);

  const cityHtml = m.form({
    kind: "datetime",
    values: { planning_timezone: "Europe/Vienna" },
    timezonePolicy: {
      timezone_mode: "role_city",
      user_timezone: "Asia/Shanghai",
      effective_role_timezone: "Europe/Vienna",
    },
  }, esc);
  assert.doesNotMatch(cityHtml, /data-state-tz-callout="follow_user"/);
  assert.doesNotMatch(cityHtml, /data-state-tz-paused="true"/);
});
