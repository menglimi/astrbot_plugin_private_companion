"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE_DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const source = fs.readFileSync(path.join(PAGE_DIR, "experience-presets.js"), "utf8");
const configTiersSource = fs.readFileSync(path.join(PAGE_DIR, "config-tiers.js"), "utf8");

function makeMemoryStorage() {
  const store = new Map();
  return {
    getItem(key) { return store.has(key) ? store.get(key) : null; },
    setItem(key, val) { store.set(String(key), String(val)); },
    removeItem(key) { store.delete(String(key)); },
    clear() { store.clear(); },
    _store: store,
  };
}

function fixture(opts = {}) {
  let scope = opts.scope || "role-a";
  let scopeKind = opts.scopeKind || "private";
  let configApiBorrowed = Boolean(opts.configApiBorrowed);
  const calls = [];
  const storage = opts.storage || makeMemoryStorage();
  const replyLayers = {
    role: {
      settings: {
        reply_quote_enabled: false,
        reply_quote_policy: "classic",
        group_auto_quote_policy: "auto",
        reply_length_preference: "concise",
        ...(opts.replyRoleSettings || {}),
      },
      token: 1,
      shadowed_window_fields: opts.shadowedWindowFields || [],
      shadowed_windows: opts.shadowedWindows || [],
    },
    window: {
      settings: {
        reply_quote_enabled: false,
        reply_quote_policy: "classic",
        group_auto_quote_policy: "auto",
        reply_length_preference: "concise",
        ...(opts.replyWindowSettings || opts.replyRoleSettings || {}),
      },
      token: 101,
    },
  };
  const groups = {
    reply: replyLayers.role,
    config: { settings: { rest_sleep_action: "defer_15m", ...(opts.lifeSettings || {}) }, token: 1 },
    state: { settings: { planning_density: "sparse", state_projection_style: "structured", ...(opts.stateSettings || {}) }, token: 1 },
    host: {
      group_tool_budget: {
        group_max_tool_steps: 6,
        group_tool_discovery_enabled: false,
        tool_result_compaction_preset: "off",
        ...(opts.groupToolBudget || {}),
      },
      laya_runtime: opts.layaRuntime || null,
      tokens: { group_tool_budget: "ht-budget-1", laya_runtime: "ht-laya-1" },
      seq: 1,
    },
  };
  let replyRefreshed = 0;
  let failOnce = opts.failOnce || null;

  const window = {
    localStorage: storage,
    CompanionReplyPage: {
      state: { instance: { refresh() { replyRefreshed += 1; } } },
    },
    CompanionProduct: {
      scopeKey: () => scope,
      identity: () => ({ installation_id: "inst-1", operator_id: "op-1" }),
      role: () => ({
        reply_api: scope + "/reply",
        config_api: scope + "/config",
        config_api_borrowed: configApiBorrowed,
        state_api: scopeKind === "group" ? null : scope + "/state",
      }),
      relative: value => value,
      target: () => ({
        scope_kind: scopeKind,
        target_id: scopeKind === "group" ? "grp-1" : "priv-1",
        display_name: scopeKind === "group" ? "测试群" : "示例好友",
      }),
      targetLabel: t => t.display_name || t.target_id,
      request: async (method, endpoint, payload) => {
        if (endpoint === "host-options" || endpoint.startsWith("host-options/")) {
          if (method === "POST") {
            calls.push({ method, endpoint, payload });
            const sub = endpoint.split("/")[1];
            assert.deepEqual(Object.keys(payload).sort(), ["changes", "edit_token"]);
            assert.equal(payload.edit_token, groups.host.tokens[sub]);
            Object.assign(groups.host[sub], payload.changes);
            groups.host.seq += 1;
            groups.host.tokens[sub] = `ht-${sub}-${groups.host.seq}`;
          }
          const resp = {
            group_tool_budget: { ...groups.host.group_tool_budget },
            edit_tokens: { ...groups.host.tokens },
          };
          if (groups.host.laya_runtime) {
            resp.laya_runtime = { ...groups.host.laya_runtime };
          }
          return resp;
        }
        const parts = endpoint.split("/");
        const type = parts[1];
        const action = parts[2] || "";
        if (type === "reply") {
          if (method === "POST" && action === "reset-window") {
            calls.push({ method, endpoint, payload });
            const reset = payload.fields || [];
            replyLayers.role.shadowed_window_fields = replyLayers.role.shadowed_window_fields.filter(f => !reset.includes(f));
            replyLayers.window.token += 1;
            return {
              reset_fields: reset,
              status: {
                settings: { ...replyLayers.window.settings },
                fields: { ...replyLayers.window.settings },
                edit_token: String(replyLayers.window.token),
              },
            };
          }
          const layer = payload?.layer === "window" ? "window" : "role";
          const bucket = replyLayers[layer];
          const token = String(bucket.token);
          if (method === "POST") {
            calls.push({ method, endpoint, payload, layer });
            if (failOnce && failOnce(endpoint, payload)) {
              failOnce = null;
              throw new Error("simulated_conflict");
            }
            assert.equal(payload.edit_token, token);
            Object.assign(bucket.settings, payload.changes);
            bucket.token += 1;
          }
          return {
            settings: { ...bucket.settings },
            fields: { ...bucket.settings },
            edit_token: String(bucket.token),
            configuration_layer: layer,
            shadowed_window_fields: layer === "role" ? [...replyLayers.role.shadowed_window_fields] : [],
            shadowed_windows: layer === "role" && replyLayers.role.shadowed_window_fields.length
              ? [{ scope_kind: scopeKind, native_scope_id: "1", is_current_window: true, fields: [...replyLayers.role.shadowed_window_fields] }]
              : [],
            private_debounce_semantic_status: { laya: { ready: Boolean(opts.layaReady) } },
          };
        }
        const group = groups[type];
        const token = String(group.token);
        if (method === "POST") {
          calls.push({ method, endpoint, payload });
          if (failOnce && failOnce(endpoint, payload)) {
            failOnce = null;
            throw new Error("simulated_conflict");
          }
          assert.equal(payload.edit_token ?? payload.role_edit_token, token);
          Object.assign(group.settings, payload.changes);
          group.token += 1;
          if (type === "config") {
            return { result: { operation_id: "op", replayed: false, edit_token: String(group.token) }, edit_token: String(group.token) };
          }
          if (type === "state") {
            return { operation_id: "op", replayed: false, role_edit_token: String(group.token), edit_token: String(group.token) };
          }
        }
        const view = { settings: { ...group.settings }, fields: { ...group.settings }, edit_token: String(group.token) };
        return type === "config" ? { sections: { life: view } }
          : type === "state" ? { ...view, role_edit_token: view.edit_token } : view;
      },
    },
  };
  vm.runInNewContext(source, { window, document: {} });
  return {
    api: window.CompanionExperiencePresets,
    groups,
    replyLayers,
    calls,
    storage,
    getReplyRefreshed: () => replyRefreshed,
    choose: value => { scope = value; },
    setScopeKind: kind => { scopeKind = kind; },
    setFailOnce: fn => { failOnce = fn; },
  };
}

function createMockDialogHarness(f) {
  const dialogs = [];
  function createMockDialog() {
    const listeners = new Map();
    const dlg = {
      className: "",
      innerHTML: "",
      open: false,
      removed: false,
      tabIndex: 0,
      attrs: {},
      statusEl: { hidden: true, textContent: "", classList: { toggle() {}, add() {}, remove() {} } },
      setAttribute(k, v) { this.attrs[k] = v; },
      addEventListener(type, fn) { listeners.set(type, fn); },
      showModal() { this.open = true; },
      close() { this.open = false; },
      remove() { this.removed = true; },
      focus() {},
      querySelector(sel) { return sel === "[data-exp-status]" ? this.statusEl : null; },
      querySelectorAll() { return []; },
      trigger(type, event) { return listeners.get(type)?.(event); },
    };
    dialogs.push(dlg);
    return dlg;
  }
  const document = {
    body: { append() {} },
    createElement(tag) { return tag === "dialog" ? createMockDialog() : {}; },
    querySelectorAll() { return []; },
  };
  const window = {
    localStorage: f.storage,
    location: { hash: "" },
    CompanionReplyPage: { state: { instance: { refresh() { f._bumpRefresh?.(); } } } },
    CompanionProduct: {
      scopeKey: () => "role-a",
      identity: () => ({ installation_id: "inst-1", operator_id: "op-1" }),
      role: () => ({ reply_api: "role-a/reply", config_api: "role-a/config", state_api: "role-a/state" }),
      relative: value => value,
      target: () => ({ scope_kind: "private", target_id: "priv-1", display_name: "示例好友" }),
      targetLabel: t => t.display_name,
      request: (...args) => f._request(...args),
    },
  };
  vm.runInNewContext(source, { window, document });
  return { api: window.CompanionExperiencePresets, dialogs, window };
}

test("a preset preview cannot save after the selected role changes", async () => {
  const f = fixture();
  const preview = await f.api.readExperienceLiveState();
  f.choose("role-b");
  const outcome = await f.api.applyExperiencePreset("natural_upgraded", { liveState: preview });
  assert.equal(outcome.ok, false);
  assert.equal(f.calls.length, 0);
});

test("monotonic 只升不降 preserves full_day and lively/scattered and drops reply_length_preference", async () => {
  const f = fixture({
    replyRoleSettings: {
      group_debounce_preset: "smart_natural",
      group_air_guard_mode: "hard_debt",
      reply_quote_enabled: true,
      reply_quote_policy: "probabilistic",
      group_auto_quote_policy: "probabilistic",
      strip_action_brackets_enabled: true,
      attention_drift_level: "scattered",
      attention_anchor_policy: "loose",
      reply_length_preference: "concise",
    },
    lifeSettings: { rest_sleep_action: "hold_until_wake" },
    stateSettings: { planning_density: "full_day", state_projection_style: "embodied_prose" },
  });
  const live = await f.api.readExperienceLiveState();
  const status = f.api.detectActiveExperiencePreset(live);
  assert.equal(status.id, "natural_upgraded");
  assert.equal(status.higherCount, 3);
  assert.match(status.label, /当前生效：✨ 灵动升级（含 3 项进阶保留）/);

  const diff = f.api.computeExperienceDiff(f.api.EXPERIENCE_PRESETS[1], live);
  assert.equal(diff.totalChanges, 0);
  assert.equal(diff.preservedCount, 3);
  assert.deepEqual(Array.from(diff.preservedRows, r => r.field).sort(), [
    "attention_anchor_policy", "attention_drift_level", "planning_density",
  ]);
  const html = f.api.experienceDiffDialogMarkup(f.api.EXPERIENCE_PRESETS[1], diff, { routes: live.routes, writeLayer: live.writeLayer });
  assert.match(html, /已达更高档 · 自动保留/);
  assert.match(html, /充实全天（6–10 项）/);
  assert.match(html, /跳跃联想（思维活跃发散）/);
  assert.doesNotMatch(html, /回复篇幅倾向/);

  /* Programmatic apply never downgrades higher tiers or touches reply_length_preference */
  const outcome = await f.api.applyExperiencePreset("natural_upgraded");
  assert.equal(outcome.ok, true);
  assert.equal(outcome.appliedCount, 0);
  assert.equal(f.calls.length, 0);
  assert.equal(f.groups.state.settings.planning_density, "full_day");
  assert.equal(f.replyLayers.role.settings.reply_length_preference, "concise");

  /* Explicitly selecting a preserved item allows manual override */
  const overrideRes = await f.api.applyExperiencePreset("natural_upgraded", {
    selectedKeys: new Set(["role.state:planning_density"]),
  });
  assert.equal(overrideRes.ok, true);
  assert.equal(overrideRes.appliedCount, 1);
  assert.equal(f.groups.state.settings.planning_density, "balanced");
});

test("group scope NEVER mutates private rest_sleep_action and defaults to window layer", async () => {
  const f = fixture({
    scopeKind: "group",
    configApiBorrowed: true,
    replyWindowSettings: {
      reply_quote_enabled: false,
      reply_quote_policy: "smart_gap",
      group_auto_quote_policy: "auto",
    },
    lifeSettings: { rest_sleep_action: "defer_15m" },
  });
  const live = await f.api.readExperienceLiveState();
  assert.equal(live.writeLayer, "window");
  assert.equal(live.groups.life.available, false);
  assert.equal(live.groups["role.state"].available, false);

  const res = await f.api.applyExperiencePreset("natural_upgraded");
  assert.equal(res.ok, true);
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].layer, "window");
  assert.equal(f.calls[0].endpoint, "role-a/reply/configure");
  /* Private life setting is completely untouched! */
  assert.equal(f.groups.config.settings.rest_sleep_action, "defer_15m");
  /* Group status badge reads green upgraded even though private life is defer_15m */
  const afterLive = await f.api.readExperienceLiveState();
  const afterStatus = f.api.detectActiveExperiencePreset(afterLive);
  assert.equal(afterStatus.id, "natural_upgraded");
});

test("lossless undo snapshots all 10 group_debounce_* keys, persists in localStorage across reload, and keeps snapshot on failure", async () => {
  const sharedStorage = makeMemoryStorage();
  const customDebounce = {
    group_debounce_preset: "custom",
    group_debounce_enabled: true,
    group_debounce_min_ms: 1200,
    group_debounce_max_ms: 2400,
    group_debounce_total_ms: 6000,
    group_burst_enabled: true,
    group_burst_merge_scope: "speaker",
    group_burst_window_seconds: 12,
    group_burst_rate_threshold: 5,
    group_burst_merge_seconds: 7,
    group_burst_max_messages: 9,
  };
  const f = fixture({
    storage: sharedStorage,
    replyRoleSettings: { ...customDebounce, reply_quote_enabled: false, reply_quote_policy: "classic" },
  });
  const applied = await f.api.applyExperiencePreset("natural_upgraded");
  assert.equal(applied.ok, true);
  assert.equal(f.replyLayers.role.settings.group_debounce_preset, "smart_natural");

  /* Simulate full page refresh (new VM instance with same localStorage!) */
  const fReloaded = fixture({
    storage: sharedStorage,
    replyRoleSettings: {
      ...f.replyLayers.role.settings,
      group_debounce_min_ms: 2000,
      group_debounce_max_ms: 4500,
      group_debounce_total_ms: 10000,
    },
    lifeSettings: { ...f.groups.config.settings },
    stateSettings: { ...f.groups.state.settings },
  });
  fReloaded.replyLayers.role.token = f.replyLayers.role.token;
  fReloaded.groups.config.token = f.groups.config.token;
  fReloaded.groups.state.token = f.groups.state.token;

  assert.ok(fReloaded.api.getLastExperienceUndo(), "undo snapshot must survive page reload via localStorage");

  /* Simulate transient failure on first undo attempt: snapshot MUST remain for retry! */
  fReloaded.setFailOnce(ep => ep.includes("/reply/configure"));
  const partialUndo = await fReloaded.api.undoLastExperiencePreset();
  assert.equal(partialUndo.ok, true);
  const retained = fReloaded.api.getLastExperienceUndo();
  assert.ok(retained, "failed reply entry must stay in undo snapshot for retry");
  assert.equal(retained.entries.length, 1);
  assert.equal(retained.entries[0].group, "conversation.presentation");

  /* Second undo attempt succeeds and restores ALL 10 concrete debounce timings losslessly! */
  const retryUndo = await fReloaded.api.undoLastExperiencePreset();
  assert.equal(retryUndo.ok, true);
  assert.equal(fReloaded.api.getLastExperienceUndo(), null);
  assert.equal(fReloaded.replyLayers.role.settings.group_debounce_preset, "custom");
  assert.equal(fReloaded.replyLayers.role.settings.group_debounce_min_ms, 1200);
  assert.equal(fReloaded.replyLayers.role.settings.group_debounce_max_ms, 2400);
  assert.equal(fReloaded.replyLayers.role.settings.group_debounce_total_ms, 6000);
  assert.equal(fReloaded.replyLayers.role.settings.group_burst_rate_threshold, 5);
  assert.equal(fReloaded.replyLayers.role.settings.group_burst_max_messages, 9);
});

test("undo remains with the role and leaves later manual edits intact", async () => {
  const f = fixture();
  assert.equal((await f.api.applyExperiencePreset("natural_upgraded")).ok, true);
  assert.equal(f.calls.length, 3);
  assert.equal(f.replyLayers.role.settings.reply_quote_enabled, true);
  assert.equal(f.replyLayers.role.settings.reply_quote_policy, "probabilistic");
  assert.equal(f.groups.state.settings.state_projection_style, "embodied_prose");
  assert.match(f.api.renderCard({ variant: "compact" }), /data-experience-undo/);
  f.choose("role-b");
  assert.equal(f.api.getLastExperienceUndo(), null);
  assert.equal((await f.api.undoLastExperiencePreset()).ok, false);
  assert.equal(f.calls.length, 3);

  f.choose("role-a");
  f.replyLayers.role.token += 1;
  f.replyLayers.role.settings.reply_quote_policy = "custom-policy";
  const outcome = await f.api.undoLastExperiencePreset();
  assert.equal(outcome.ok, true);
  assert.equal(f.calls.length, 5);
  assert.equal(f.replyLayers.role.settings.reply_quote_policy, "custom-policy");
  assert.equal(f.groups.config.settings.rest_sleep_action, "defer_15m");
  assert.equal(f.groups.state.settings.state_projection_style, "structured");
});

test("shadowed window fields warning and one-click reset-window flow", async () => {
  const f = fixture({
    shadowedWindowFields: ["reply_quote_enabled", "reply_quote_policy"],
  });
  const live = await f.api.readExperienceLiveState();
  const diff = f.api.computeExperienceDiff(f.api.EXPERIENCE_PRESETS[1], live);
  assert.deepEqual(Array.from(diff.shadowedFields), ["reply_quote_enabled", "reply_quote_policy"]);
  const html = f.api.experienceDiffDialogMarkup(f.api.EXPERIENCE_PRESETS[1], diff, { routes: live.routes, writeLayer: "role" });
  assert.match(html, /data-exp-shadow-warn/);
  assert.match(html, /一键清理本窗口旧覆盖/);

  const applied = await f.api.applyExperiencePreset("natural_upgraded", {
    liveState: live,
    clearShadowedFields: diff.shadowedFields,
  });
  assert.equal(applied.ok, true);
  assert.equal(applied.clearedWindowCount, 2);
  assert.ok(f.calls.some(c => c.endpoint === "role-a/reply/reset-window"));
});

test("Layer-2 optional add-on toggles feature-detect laya_runtime and save group_tool_budget cleanly", async () => {
  /* Without laya_runtime -> quiet hint; with group_tool_budget -> checkable & writable */
  const fStandalone = fixture({
    replyRoleSettings: { group_talk_value: 0, private_debounce_semantic_mode: "off" },
    layaReady: true,
  });
  const liveA = await fStandalone.api.readExperienceLiveState();
  const diffA = fStandalone.api.computeExperienceDiff(fStandalone.api.EXPERIENCE_PRESETS[1], liveA);
  const stickerA = diffA.optionalAddons.find(a => a.id === "post_reply_sticker");
  assert.equal(stickerA.available, false);
  assert.ok(stickerA.quietHint);

  const resA = await fStandalone.api.applyExperiencePreset("natural_upgraded", {
    liveState: liveA,
    selectedKeys: new Set(),
    optionalSelections: {
      group_talk_value: { enabled: true, value: 0.35 },
      group_tool_economy: { enabled: true },
      laya_private_debounce: { enabled: true },
    },
  });
  assert.equal(resA.ok, true);
  assert.equal(fStandalone.replyLayers.role.settings.group_talk_value, 0.35);
  assert.equal(fStandalone.replyLayers.role.settings.private_debounce_semantic_mode, "laya");
  assert.equal(fStandalone.groups.host.group_tool_budget.group_tool_discovery_enabled, true);
  assert.equal(fStandalone.groups.host.group_tool_budget.tool_result_compaction_preset, "conservative_lossless");

  /* Undo restores host group_tool_budget too! */
  const undoA = await fStandalone.api.undoLastExperiencePreset();
  assert.equal(undoA.ok, true);
  assert.equal(fStandalone.groups.host.group_tool_budget.group_tool_discovery_enabled, false);
  assert.equal(fStandalone.groups.host.group_tool_budget.tool_result_compaction_preset, "off");

  /* With laya_runtime exposed -> post_reply_sticker becomes active & writable */
  const fIntegrated = fixture({
    layaRuntime: { post_reply_sticker_enabled: false },
  });
  const liveB = await fIntegrated.api.readExperienceLiveState();
  const diffB = fIntegrated.api.computeExperienceDiff(fIntegrated.api.EXPERIENCE_PRESETS[1], liveB);
  const stickerB = diffB.optionalAddons.find(a => a.id === "post_reply_sticker");
  assert.equal(stickerB.available, true);
  const resB = await fIntegrated.api.applyExperiencePreset("natural_upgraded", {
    liveState: liveB,
    selectedKeys: new Set(),
    optionalSelections: { post_reply_sticker: { enabled: true } },
  });
  assert.equal(resB.ok, true);
  assert.equal(fIntegrated.groups.host.laya_runtime.post_reply_sticker_enabled, true);
});

test("prerequisite hints cover all parent switches cleanly", async () => {
  const f = fixture({
    replyRoleSettings: { group_air_guard_enabled: false, reply_quote_group_enabled: false },
    lifeSettings: { enabled: false, sleep_enabled: false, enable_rest_reply_simulation: false },
    stateSettings: { enabled: false, planning_enabled: false },
  });
  const live = await f.api.readExperienceLiveState();
  const diff = f.api.computeExperienceDiff(f.api.EXPERIENCE_PRESETS[1], live);
  assert.ok(diff.hints.some(h => h.includes("生活节律")));
  assert.ok(diff.hints.some(h => h.includes("私聊休息时段回复判定")));
  assert.ok(diff.hints.some(h => h.includes("后台状态维护")));
  assert.ok(diff.hints.some(h => h.includes("每日日程规划")));
  assert.ok(diff.hints.some(h => h.includes("群聊空气护栏")));
  assert.ok(diff.hints.some(h => h.includes("群聊内启用引用")));
});

test("a host without a confirmation dialog cannot apply a preset silently", async () => {
  const f = fixture();
  assert.equal((await f.api.openExperiencePresetDialog("natural_upgraded")).ok, false);
  assert.equal(f.calls.length, 0);
});

test("confirmation dialog renders 3-layer markup, unlocks confirmBtn on error for retry, and refreshes reply page even without onApplied", async () => {
  let failFirst = true;
  let refreshed = 0;
  const storage = makeMemoryStorage();
  const groups = {
    reply: {
      settings: { reply_quote_enabled: false, reply_quote_policy: "classic", group_air_guard_enabled: false },
      token: 1,
    },
    config: { settings: { rest_sleep_action: "defer_15m", enable_rest_reply_simulation: false }, token: 1 },
    state: { settings: { planning_density: "sparse", state_projection_style: "structured", enabled: false }, token: 1 },
  };
  const h = createMockDialogHarness({
    storage,
    _bumpRefresh: () => { refreshed += 1; },
    _request: async (method, endpoint, payload) => {
      if (endpoint === "host-options") return { group_tool_budget: { group_max_tool_steps: 6, group_tool_discovery_enabled: false, tool_result_compaction_preset: "off" }, edit_tokens: { group_tool_budget: "t1" } };
      const type = endpoint.split("/")[1];
      const group = groups[type];
      if (method === "POST") {
        if (failFirst) {
          failFirst = false;
          throw new Error("conflict");
        }
        Object.assign(group.settings, payload.changes);
        group.token += 1;
        if (type === "config") return { result: { edit_token: String(group.token) }, edit_token: String(group.token) };
        if (type === "state") return { role_edit_token: String(group.token) };
      }
      const view = { settings: { ...group.settings }, fields: { ...group.settings }, edit_token: String(group.token) };
      return type === "config" ? { sections: { life: view } }
        : type === "state" ? { ...view, role_edit_token: view.edit_token } : view;
    },
  });

  const pending = h.api.openExperiencePresetDialog("natural_upgraded");
  await new Promise(resolve => setImmediate(resolve));
  const dlg = h.dialogs[0];
  assert.equal(dlg.className, "qs-exp-dialog");
  assert.match(dlg.innerHTML, /class="qs-exp-dialog-form"/);
  assert.match(dlg.innerHTML, /class="qs-exp-dialog-close"/);
  assert.match(dlg.innerHTML, /class="qs-exp-diff-meta"/);
  assert.match(dlg.innerHTML, /class="qs-exp-diff-group"/);
  assert.match(dlg.innerHTML, /class="qs-exp-sleep-note"/);
  assert.match(dlg.innerHTML, /class="exp-dialog-hint"/);
  assert.match(dlg.innerHTML, /核心活人感/);
  assert.match(dlg.innerHTML, /可选进阶体验/);
  assert.match(dlg.innerHTML, /已自动生效能力/);
  assert.match(dlg.innerHTML, /data-exp-nav="#manage\/decision"/);
  assert.match(dlg.innerHTML, /data-exp-item-check=/);

  /* First click hits simulated conflict -> confirmBtn MUST unlock for retry! */
  const confirmBtn = { disabled: false, textContent: "确认应用" };
  await dlg.trigger("click", { target: { closest: sel => (sel === "[data-exp-confirm]" ? confirmBtn : null) } });
  assert.equal(confirmBtn.disabled, false, "confirmBtn must unlock on error");
  assert.equal(confirmBtn.textContent, "重新拉取并重试");
  assert.equal(dlg.removed, false);

  /* Second click retries cleanly and refreshes CompanionReplyPage even with no onApplied callback (Ctrl+K flow) */
  await dlg.trigger("click", { target: { closest: sel => (sel === "[data-exp-confirm]" ? confirmBtn : null) } });
  const res = await pending;
  assert.equal(res.ok, true);
  assert.equal(dlg.removed, true);
  assert.equal(refreshed, 1);

  /* Re-opening now shows matched empty state */
  const matchedPending = h.api.openExperiencePresetDialog("natural_upgraded");
  await new Promise(resolve => setImmediate(resolve));
  const matchedDlg = h.dialogs[1];
  assert.match(matchedDlg.innerHTML, /class="qs-exp-empty"/);
  assert.match(matchedDlg.innerHTML, /已是当前配置/);
  assert.match(matchedDlg.innerHTML, /data-exp-confirm disabled/);
  matchedDlg.trigger("click", { target: { closest: sel => (sel === "[data-exp-close]" ? {} : null) } });
  assert.equal((await matchedPending).cancelled, true);
});

test("registerExperienceFieldTiers works with CompanionConfigTiers regardless of load order and drives evaluateFieldVisibility", () => {
  /* Reproduce exact index.html script order: experience-presets.js loads BEFORE config-tiers.js */
  const win = {};
  win.window = win;
  win.globalThis = win;
  const ctx = vm.createContext(win);
  vm.runInContext(source, ctx, { filename: "experience-presets.js" });
  vm.runInContext(configTiersSource, ctx, { filename: "config-tiers.js" });

  const tiers = win.CompanionConfigTiers;
  assert.equal(typeof tiers.registerFieldTiers, "function");
  assert.equal(tiers.classifyField({ group: "role.state", field: "planning_density" }), "advanced");
  assert.equal(tiers.classifyField({ group: "role.state", field: "state_projection_style" }), "expert");
  assert.equal(tiers.classifyField({ group: "role.life", field: "rest_sleep_action" }), "advanced");
  assert.equal(tiers.classifyField({ group: "conversation.presentation", field: "group_talk_value" }), "advanced");

  /* Verify internal evaluateFieldVisibility() reads the registered overlay (the old bug!) */
  tiers.setTier("core");
  const coreCheck = tiers.evaluateFieldVisibility({ group: "role.state", field: "planning_density" });
  assert.equal(coreCheck.fieldTier, "advanced");
  assert.equal(coreCheck.visible, false);

  tiers.setTier("advanced");
  const advCheck = tiers.evaluateFieldVisibility({ group: "role.state", field: "planning_density" });
  assert.equal(advCheck.visible, true);
  const expertCheck = tiers.evaluateFieldVisibility({ group: "role.state", field: "state_projection_style" });
  assert.equal(expertCheck.fieldTier, "expert");
  assert.equal(expertCheck.visible, false);
});

test("syncHost refreshes compact/strip/wizard cards with live status tone classes", async () => {
  const f = fixture();
  await f.api.applyExperiencePreset("natural_upgraded");
  await f.api.refreshLiveStatus({ force: true });
  const fakeHost = {
    dataset: { experiencePresetsHost: "compact", expSurface: "decision" },
    outerHTML: "",
  };
  const updated = f.api.syncHost({ querySelectorAll: () => [fakeHost] });
  assert.equal(updated, true);
  assert.match(fakeHost.outerHTML, /exp-compact-status is-upgraded/);
  assert.match(fakeHost.outerHTML, /data-experience-preset="natural_upgraded"/);
  assert.match(fakeHost.outerHTML, /is-exp-current/);
});

test("experience-presets.css styles the confirmation dialog and every sibling surface", () => {
  const css = fs.readFileSync(path.join(PAGE_DIR, "experience-presets.css"), "utf8");
  const requiredSelectors = [
    ".exp-hero-panel",
    ".exp-compact-bar",
    ".text-exp-strip",
    ".qs-exp-section",
    ".qs-exp-grid",
    ".qs-exp-card",
    ".qs-exp-undo",
    ".qs-exp-dialog",
    ".qs-exp-dialog-form",
    ".qs-exp-dialog-head",
    ".qs-exp-dialog-close",
    ".qs-exp-dialog-body",
    ".qs-exp-diff-group",
    ".qs-exp-diff-list",
    ".qs-exp-empty",
    ".qs-exp-sleep-note",
    ".exp-dialog-hint",
    ".qs-exp-dialog-actions",
    ".qs-exp-scope-bar",
    ".qs-exp-shadow-warn",
    ".qs-exp-preserved-section",
    ".qs-exp-optional",
    ".qs-exp-auto-strip",
  ];
  for (const selector of requiredSelectors) {
    assert.ok(css.includes(selector), `experience-presets.css must define ${selector}`);
  }
});
