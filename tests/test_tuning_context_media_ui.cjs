"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const PAGE_DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const TUNING_JS = fs.readFileSync(path.join(PAGE_DIR, "tuning-page.js"), "utf8");
const TUNING_CSS = fs.readFileSync(path.join(PAGE_DIR, "tuning-page.css"), "utf8");

function fakeButton(attrs = {}) {
  const map = new Map(Object.entries(attrs));
  return {
    hasAttribute: name => map.has(name),
    getAttribute: name => (map.has(name) ? map.get(name) : null),
    setAttribute(name, value) { map.set(name, String(value)); },
    closest(selector) { return selector === "button" ? this : null; },
  };
}

test("tuning page renders context_media group 4 with vision enum stacked 3-options, bool switch, and visual cache", async () => {
  const calls = [];
  const base = {
    cache_size_mb: 32,
    group_lurking_history_enabled: false,
    group_lurking_persist_max_messages: 700,
    group_lurking_inject_max_messages: 300,
    group_vision_caption_mode: "off",
    group_vision_timeout_seconds: 75,
    visual_byte_cache_mb: 128,
  };
  let payload = {
    profile: "balanced",
    profile_label: "平衡推荐",
    resolved_profile: "balanced",
    resolved_profile_label: "平衡推荐",
    overrides: {},
    override_count: 0,
    baseline: {...base},
    baselines: {auto: {...base}, eco: {...base}, balanced: {...base}, turbo: {...base}, compat: {...base}},
    values: {...base},
    clamped_fields: [],
    hardware: {
      effective_memory_bytes: 16 * 1024 ** 3,
      effective_memory_gib: 16.0,
      cgroup_limited: false,
      cpu_count: 8,
      is_32bit: false,
      recommended_profile: "turbo",
      recommended_profile_label: "高性能流畅",
      recommendation_reason: "内存充裕",
    },
    profiles: [
      {id: "auto", label: "自动推荐", badge: "默认", summary: "自动", recommended_for: "多数用户", preview_cache: "自适应", preview_concurrency: "自适应", preview_disk: "自动"},
      {id: "balanced", label: "平衡推荐", badge: "主力", summary: "折中", recommended_for: "日常", preview_cache: "32 MB", preview_concurrency: "3", preview_disk: "常规"},
    ],
    groups: [
      {id: "database", title: "数据库读写", description: "SQLite 引擎"},
      {id: "context_media", title: "视觉与上下文预算", description: "群聊潜水历史与增量注入预算"},
    ],
    fields: [
      {key: "cache_size_mb", group: "database", label: "主库内存缓存", kind: "int", unit: "MB", minimum: 4, maximum: 512, step: 4, hot_reload: true, apply_mode: "立即热生效", effect_hint: "缓存"},
      {key: "group_lurking_history_enabled", group: "context_media", label: "启用自托管群聊潜水历史", kind: "bool", hot_reload: true, apply_mode: "立即热生效", effect_hint: "自托管潜水记录"},
      {key: "group_lurking_persist_max_messages", group: "context_media", label: "持久化最大消息数量", kind: "int", unit: "条", minimum: 50, maximum: 10000, step: 50, hot_reload: true, apply_mode: "立即热生效", effect_hint: "持久化条数"},
      {key: "group_lurking_inject_max_messages", group: "context_media", label: "注入上下文最大消息数量", kind: "int", unit: "条", minimum: 16, maximum: 2000, step: 10, hot_reload: true, apply_mode: "立即热生效", effect_hint: "增量注入"},
      {key: "group_vision_caption_mode", group: "context_media", label: "群图看图模式", kind: "enum", hot_reload: true, apply_mode: "立即热生效", effect_hint: "后台预看图", options: [
        {value: "eager_background", label: "后台预看图（推荐）", note: "静默预看"},
        {value: "pre_expiry_lazy", label: "先保鲜按需看图", note: "按需调用"},
        {value: "off", label: "关闭自管看图", note: "经典原味"},
      ]},
      {key: "group_vision_timeout_seconds", group: "context_media", label: "看图超时秒数", kind: "int", unit: "秒", minimum: 30, maximum: 300, step: 5, hot_reload: true, apply_mode: "立即热生效", effect_hint: "视觉超时"},
      {key: "visual_byte_cache_mb", group: "context_media", label: "原图字节缓存上限", kind: "int", unit: "MB", minimum: 16, maximum: 1024, step: 16, hot_reload: true, apply_mode: "立即热生效", effect_hint: "视觉缓存"},
    ],
    runtime: {reader_pool_size: 6},
  };

  const window = {
    AstrBotPluginPage: {
      async apiGet(route) {
        calls.push(["GET", route]);
        return {status: "ok", data: payload};
      },
      async apiPost(route, body) {
        calls.push(["POST", route, body]);
        payload = {...payload, overrides: body.overrides || {}, override_count: Object.keys(body.overrides || {}).length};
        return {status: "ok", data: payload};
      },
    },
  };
  const sandbox = {window, document: {}, setTimeout, clearTimeout, Promise, Number, String, Object, Array, Error, Math};
  vm.runInNewContext(TUNING_JS, sandbox);

  const listeners = new Map();
  let html = "";
  let renders = 0;
  const boolSwitchNode = {attrs: {"aria-checked": "false"}, setAttribute(k, v) { this.attrs[k] = String(v); }};
  const boolStateNode = {textContent: "已关闭"};
  const root = {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(v) { html = v; renders += 1; },
    querySelector(sel) {
      if (sel === '[data-tuning-bool-key="group_lurking_history_enabled"]') return boolSwitchNode;
      if (sel === '[data-tuning-bool-state="group_lurking_history_enabled"]') return boolStateNode;
      return null;
    },
    addEventListener(name, fn) {
      if (!listeners.has(name)) listeners.set(name, new Set());
      listeners.get(name).add(fn);
    },
    dispatch(name, ev) {
      for (const fn of listeners.get(name) || []) fn(ev);
    },
  };

  window.CompanionTuningPage.mount(root);
  await new Promise(r => setTimeout(r, 20));

  assert.match(html, /视觉与上下文预算/);
  assert.match(html, /持久化最大消息数量/);
  assert.match(html, /注入上下文最大消息数量/);
  assert.match(html, /群图看图模式/);
  assert.match(html, /看图超时秒数/);
  assert.match(html, /原图字节缓存上限/);
  assert.match(html, /tuning-enum-group is-stacked/);
  assert.match(html, /tuning-bool-switch/);

  // Toggle bool field in-place without rebuilding DOM!
  const beforeRenders = renders;
  root.dispatch("click", {target: fakeButton({"data-tuning-bool-key": "group_lurking_history_enabled"})});
  assert.equal(renders, beforeRenders, "bool switch toggle must patch DOM in-place");
  assert.equal(boolSwitchNode.attrs["aria-checked"], "true");
  assert.equal(boolStateNode.textContent, "已开启");

  // Save posts boolean override cleanly!
  root.dispatch("click", {target: fakeButton({"data-tuning-save": ""})});
  await new Promise(r => setTimeout(r, 20));
  const postCall = calls.find(c => c[0] === "POST");
  assert.ok(postCall, "expected POST save call");
  assert.equal(postCall[2].overrides.group_lurking_history_enabled, true);
});

test("tuning-page.css enforces >=44px touch targets and stacked 3-option enum polish", () => {
  assert.match(TUNING_CSS, /\.tuning-enum-btn\{[\s\S]*?min-height:44px/);
  assert.match(TUNING_CSS, /\.tuning-bool-control\{[\s\S]*?min-height:44px/);
  assert.match(TUNING_CSS, /\.tuning-enum-group\.is-stacked\{/);
});
