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
      model_runtime: opts.modelRuntime || null,
      poke: opts.poke || null,
      qq_pre_reply_reaction: opts.qqPreReplyReaction || null,
      qq_emoji_react: opts.qqEmojiReact || null,
      tokens: {
        group_tool_budget: "ht-budget-1",
        laya_runtime: "ht-laya-1",
        model_runtime: "ht-modelrt-1",
        poke: "ht-poke-1",
        qq_pre_reply_reaction: "ht-qqpre-1",
        qq_emoji_react: "ht-qqreact-1",
      },
      overrides: opts.hostOverrides || {},
      seq: 1,
    },
    expression: opts.expressionSettings ? { settings: { ...opts.expressionSettings }, token: 1 } : null,
    groupParticipation: opts.groupParticipationSettings ? { settings: { ...opts.groupParticipationSettings }, token: 1 } : null,
    laya: opts.layaSettings ? { settings: { ...opts.layaSettings }, revision: 1 } : null,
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
        model_api: opts.layaSettings ? scope + "/model" : null,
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
            const expectedKeys = payload.reset ? ["changes", "edit_token", "reset"] : ["changes", "edit_token"];
            assert.deepEqual(Object.keys(payload).sort(), expectedKeys);
            assert.equal(payload.edit_token, groups.host.tokens[sub]);
            Object.assign(groups.host[sub], payload.changes);
            groups.host.seq += 1;
            groups.host.tokens[sub] = `ht-${sub}-${groups.host.seq}`;
          }
          const resp = {
            group_tool_budget: { ...groups.host.group_tool_budget },
            edit_tokens: { ...groups.host.tokens },
          };
          for (const extraKey of ["laya_runtime", "model_runtime", "poke", "qq_pre_reply_reaction", "qq_emoji_react"]) {
            if (groups.host[extraKey]) resp[extraKey] = { ...groups.host[extraKey] };
          }
          if (Object.keys(groups.host.overrides).length) resp.override_fields = { ...groups.host.overrides };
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
            provenance: opts.provenance?.[layer],
            window_override_fields: layer === "window" ? opts.windowOverrides : [],
            shared_private_fields: layer === "window" ? opts.sharedFields : [],
            shadowed_window_fields: layer === "role" ? [...replyLayers.role.shadowed_window_fields] : [],
            shadowed_windows: layer === "role" && replyLayers.role.shadowed_window_fields.length
              ? [{ scope_kind: scopeKind, native_scope_id: "1", is_current_window: true, fields: [...replyLayers.role.shadowed_window_fields] }]
              : [],
            private_debounce_semantic_status: { laya: { ready: Boolean(opts.layaReady) } },
          };
        }
        if (type === "model" && action === "laya") {
          const laya = groups.laya;
          if (!laya) throw new Error("laya_unavailable");
          if (method === "POST" && parts[3] === "save") {
            calls.push({ method, endpoint, payload });
            assert.equal(payload.revision, laya.revision);
            Object.assign(laya.settings, payload.changes);
            laya.revision += 1;
          }
          return { ...laya.settings, revision: laya.revision };
        }
        const group = type === "config" && payload?.section === "expression.learning"
          ? groups.expression
          : type === "config" && payload?.section === "group_participation"
            ? groups.groupParticipation
            : groups[type];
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
            opts.afterState?.(() => { scope = "role-b"; });
            return { operation_id: "op", replayed: false, role_edit_token: String(group.token), edit_token: String(group.token) };
          }
        }
        const view = { settings: { ...group.settings }, fields: { ...group.settings }, edit_token: String(group.token) };
        if (type === "config") {
          const sections = { life: view };
          if (groups.expression) {
            sections["expression.learning"] = {
              settings: { ...groups.expression.settings },
              fields: { ...groups.expression.settings },
              edit_token: String(groups.expression.token),
            };
          }
          if (groups.groupParticipation) {
            sections.group_participation = {
              settings: { ...groups.groupParticipation.settings },
              fields: { ...groups.groupParticipation.settings },
              edit_token: String(groups.groupParticipation.token),
            };
          }
          return { sections };
        }
        return type === "state" ? { ...view, role_edit_token: view.edit_token, ...opts.stateLayers } : view;
      },
    },
  };
  vm.runInNewContext(source, { window, document: {} });
  return {
    api: window.CompanionExperiencePresets,
    window,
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
      querySelector(sel) {
        if (f._querySelector) {
          const hit = f._querySelector(sel, this);
          if (hit) return hit;
        }
        return sel === "[data-exp-status]" ? this.statusEl : null;
      },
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
  const ctx = { window, document, ...(f._sandbox || {}) };
  vm.runInNewContext(source, ctx);
  return { api: window.CompanionExperiencePresets, dialogs, window, document };
}

test("a preset preview cannot save after the selected role changes", async () => {
  const f = fixture();
  const preview = await f.api.readExperienceLiveState();
  f.choose("role-b");
  const outcome = await f.api.applyExperiencePreset("natural_upgraded", { liveState: preview });
  assert.equal(outcome.ok, false);
  assert.equal(f.calls.length, 0);
});

test("a single projection change never clears reply overrides, and undo restores inherited ownership", async () => {
  const f = fixture({
    stateLayers: {role_override_fields: [], window_override_fields: [], shadowed_role_settings: {}},
    shadowedWindowFields: ["reply_quote_enabled", "reply_quote_policy"],
  });
  const snapshot = await f.api.readExperienceLiveState();
  const diff = f.api.computeExperienceDiff(f.api.EXPERIENCE_PRESETS[1], snapshot);
  const result = await f.api.applyExperiencePreset("natural_upgraded", {
    liveState: snapshot, selectedKeys: new Set(["role.state:state_projection_style"]),
    clearShadowedFields: [...diff.shadowedFields, "streaming"],
  });
  assert.equal(result.appliedCount, 1);
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].endpoint, "role-a/state/command");
  assert.equal(f.calls[0].payload.action, "configure_role");
  assert.deepEqual({...f.calls[0].payload.changes}, {state_projection_style: "embodied_prose"});
  assert.equal((await f.api.undoLastExperiencePreset()).ok, true);
  assert.equal(f.calls.length, 2);
  assert.deepEqual({...f.calls[1].payload.changes}, {});
  assert.deepEqual([...f.calls[1].payload.reset_to_inherit], ["state_projection_style"]);
});

test("all changes are optional, role and window remain distinct, and snapshot changes stop writes", async () => {
  const f = fixture({
    stateLayers: {role_override_fields: [], window_override_fields: ["state_projection_style"],
      shadowed_role_settings: {state_projection_style: "embodied_prose"}},
    stateSettings: {state_projection_style: "structured"},
    sharedFields: ["reply_quote_enabled"],
    afterState: change => change(),
    layaRuntime: {post_reply_sticker_enabled: false},
  });
  const role = await f.api.readExperienceLiveState();
  const preset = f.api.EXPERIENCE_PRESETS[1];
  const diff = f.api.computeExperienceDiff(preset, role);
  assert.ok(diff.matchedRows.some(row => row.field === "state_projection_style" && row.shadowedFields.length));
  await f.api.applyExperiencePreset(preset.id, {liveState: role, selectedKeys: new Set()});
  assert.equal(f.calls.length, 0);
  const local = await f.api.readExperienceLiveState({writeLayer: "window"});
  const result = await f.api.applyExperiencePreset(preset.id, {liveState: local,
    selectedKeys: new Set(["role.state:state_projection_style", "role.state:planning_density",
      "conversation.presentation:reply_quote_enabled", "host.laya_runtime:post_reply_sticker_enabled"])});
  assert.equal(result.ok, false);
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].payload.action, "configure_window");
  assert.deepEqual({...f.calls[0].payload.changes}, {state_projection_style: "embodied_prose"});
  assert.equal(f.api.getLastExperienceUndo(), null);
  f.choose("role-a");
  assert.equal(f.api.getLastExperienceUndo().entries.length, 1);
});

test("monotonic 只升不降 preserves full_day and lively/scattered and keeps length opt-in", async () => {
  const f = fixture({
    replyRoleSettings: {
      group_debounce_preset: "smart_natural",
      group_air_guard_mode: "hard_debt",
      reply_quote_enabled: true,
      reply_quote_policy: "probabilistic",
      group_auto_quote_policy: "smart_pushed",
      strip_action_brackets_enabled: true,
      attention_drift_level: "scattered",
      attention_anchor_policy: "loose",
      reply_length_preference: "concise",
    },
    lifeSettings: { rest_sleep_action: "hold_until_wake" },
    stateSettings: { planning_density: "full_day", state_projection_style: "embodied_prose" },
    groupToolBudget: { tool_result_compaction_preset: "conservative_lossless" },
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
  assert.ok(diff.optionalAddons.some(row => row.field === "reply_length_preference" && !row.defaultChecked));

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
    groupToolBudget: { tool_result_compaction_preset: "conservative_lossless" },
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

test("undo checks each saved field, including an edited value later set back to the same value", async () => {
  const provenance = {role:{
    reply_quote_enabled:{explicit:true,revision:2},
    reply_quote_policy:{explicit:true,revision:2},
    group_auto_quote_policy:{explicit:true,revision:2},
  }};
  const f = fixture({provenance});
  const selectedKeys = new Set(["reply_quote_enabled","reply_quote_policy","group_auto_quote_policy"]
    .map(key=>"conversation.presentation:"+key));
  const saved = await f.api.applyExperiencePreset("natural_upgraded",{selectedKeys});
  assert.equal(saved.appliedCount,3);
  assert.equal(f.calls.length,1);
  f.replyLayers.role.settings.reply_quote_policy="classic";
  provenance.role.reply_quote_policy.revision=3;
  provenance.role.group_auto_quote_policy.revision=4;
  f.replyLayers.role.token=4;
  const undo = await f.api.undoLastExperiencePreset();
  assert.equal(undo.ok,true);
  assert.equal(f.calls.length,2);
  assert.deepEqual({...f.calls.at(-1).payload.changes},{reply_quote_enabled:false});
  assert.equal(f.calls.at(-1).payload.edit_token,"4");
  assert.match(undo.message,/2 项/);
});

test("a partially edited debounce bundle is not restored piecemeal", async () => {
  const provenance = {role:{
    group_debounce_preset:{explicit:true,revision:1},
    group_debounce_min_ms:{explicit:true,revision:1},
    reply_quote_enabled:{explicit:true,revision:1},
  }};
  const f=fixture({provenance,replyRoleSettings:{group_debounce_preset:"custom",group_debounce_min_ms:1200}});
  const selectedKeys=new Set(["conversation.presentation:reply_quote_enabled","conversation.presentation:group_debounce_preset"]);
  const applied=await f.api.applyExperiencePreset("natural_upgraded",{selectedKeys});
  assert.equal(applied.appliedCount,2);
  f.replyLayers.role.settings.group_debounce_min_ms=1500;
  provenance.role.group_debounce_min_ms.revision=3;
  f.replyLayers.role.token=3;
  const result=await f.api.undoLastExperiencePreset();
  assert.equal(result.ok,true);
  assert.deepEqual({...f.calls.at(-1).payload.changes},{reply_quote_enabled:false});
  assert.equal(f.replyLayers.role.settings.group_debounce_min_ms,1500);
});

test("undo remains with the role and leaves later manual edits intact", async () => {
  const f = fixture({ groupToolBudget: { tool_result_compaction_preset: "conservative_lossless" } });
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
  assert.doesNotMatch(html, /data-exp-reset-shadow-now/);
  assert.match(html, /data-exp-clear-shadow=/);
  assert.doesNotMatch(html, /data-exp-clear-shadow="[^"]+"[^>]*checked/);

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
      if (endpoint === "host-options") return { group_tool_budget: { group_max_tool_steps: 6, group_tool_discovery_enabled: false, tool_result_compaction_preset: "conservative_lossless" }, edit_tokens: { group_tool_budget: "t1" } };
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
  assert.match(dlg.innerHTML, /推荐升级项/);
  assert.match(dlg.innerHTML, /可选进阶体验/);
  assert.match(dlg.innerHTML, /关联能力与前提/);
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

test("live status cannot replace a focused preset before keyboard activation", () => {
  const f = fixture();
  let blur;
  const button = {matches: () => true, addEventListener(type, fn) { if (type === "blur") blur = fn; }};
  const host = {dataset: {experiencePresetsHost: "compact"}, querySelector: () => button, outerHTML: "stable"};
  assert.equal(f.api.syncHost({querySelectorAll: () => [host]}), false);
  assert.equal(host.outerHTML, "stable");
  assert.equal(typeof blur, "function");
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
    ".qs-exp-target-summary",
    ".qs-exp-target-chip",
    "[data-exp-no-match]",
    ".qs-exp-shadow-check",
    ".qs-exp-only",
    ".qs-exp-fold",
    ".qs-exp-related",
  ];
  for (const selector of requiredSelectors) {
    assert.ok(css.includes(selector), `experience-presets.css must define ${selector}`);
  }
});

test("preview displays target account, role, and window identity and warns clearly on stale version conflict", async () => {
  const f = fixture({
    failOnce: endpoint => endpoint.startsWith("role-a/reply"),
  });
  f.window.CompanionProduct.accountLabel = () => "示例主账号";
  f.window.CompanionProduct.roleLabel = () => "林夏";
  const live = await f.api.readExperienceLiveState();
  const diff = f.api.computeExperienceDiff(f.api.EXPERIENCE_PRESETS[1], live);
  const html = f.api.experienceDiffDialogMarkup(f.api.EXPERIENCE_PRESETS[1], diff, {
    routes: live.routes,
    writeLayer: live.writeLayer,
  });
  assert.match(html, /data-exp-target-summary/);
  assert.match(html, /<em>目标账号<\/em><strong>示例主账号<\/strong>/);
  assert.match(html, /<em>目标角色<\/em><strong>林夏<\/strong>/);
  assert.match(html, /<em>当前私聊<\/em><strong>示例好友<\/strong>/);

  const conflictRes = await f.api.applyExperiencePreset("natural_upgraded", { liveState: live });
  assert.equal(conflictRes.ok, false);
  assert.equal(conflictRes.conflict, true);
  assert.equal(conflictRes.stale, true);
  assert.match(conflictRes.message, /配置版本已过期，请先刷新预览后再确认/);
});

test("canonicalPath index has 0 alias mismatches and auto-derived tiers have 0 unregistered fields", () => {
  const f = fixture();
  const { EXPERIENCE_FIELDS, FIELD_BY_PATH, lookupFieldByPath, settingAliases, resolveExperienceFieldTier } = f.api;
  let aliasMismatches = 0;
  let unregisteredTiers = 0;
  for (const item of EXPERIENCE_FIELDS) {
    assert.ok(item.canonicalPath, `missing canonicalPath for ${item.itemKey}`);
    assert.equal(FIELD_BY_PATH.get(item.canonicalPath), item, `FIELD_BY_PATH must index ${item.canonicalPath}`);
    assert.equal(lookupFieldByPath(item.canonicalPath), item);
    const aliases = settingAliases(item.canonicalPath);
    if (!aliases.length) aliasMismatches += 1;
    const tier = resolveExperienceFieldTier(item.canonicalPath);
    if (!["core", "advanced", "expert"].includes(tier)) unregisteredTiers += 1;
    assert.ok(!item.canonicalPath.includes("light_dual_brain"), "cancelled light_dual_brain must never appear");
  }
  assert.equal(aliasMismatches, 0, "aliasMismatches must be 0");
  assert.equal(unregisteredTiers, 0, "unregisteredTiers must be 0");
  // Verify previously broken host-group lookups now succeed via canonicalPath AND storage group
  assert.ok(settingAliases("runtime.post_reply_sticker_enabled").length > 0);
  assert.ok(settingAliases("runtime.tool_result_compaction_preset").length > 0);
  assert.ok(settingAliases("model.background_streaming_policy").length > 0);
  assert.ok(settingAliases("poke.super_poke_trigger_mode").length > 0);
  assert.ok(settingAliases("qq_pre_reply_reaction.picker_mode").length > 0);
  assert.ok(settingAliases("qq_emoji_react.max_per_message").length > 0);
});

test("L1/L2/L4 contracts: minimal persona label, background_streaming_policy=inherit, L4 read-only cards, and multi-group save/undo", async () => {
  const f = fixture({
    replyRoleSettings: {
      prompt_minimal_persona_mode: false,
      first_person_thinking_monologue_enabled: false,
      strip_trailing_bubble_comma: false,
      streaming_mode: "buffered",
      part_gap_mode: "random",
      part_gap_ms: 900,
    },
    modelRuntime: {
      background_streaming_policy: "off",
      background_temperature_locked: false,
      thinking_empty_reply_continuation_enabled: false,
      trim_historical_reasoning: false,
      pre_first_token_steering_enabled: false,
      layered_image_decay_enabled: false,
      layered_image_active_max_edge: 1024,
      async_subagent_research_enabled: false,
    },
    poke: {
      super_poke_enabled: false,
      super_poke_trigger_mode: "probability",
      tool_max_times: 1,
    },
    qqPreReplyReaction: { enabled: false, picker_mode: "static", semantics_mode: "processing_ack" },
    qqEmojiReact: { max_per_turn: 3, max_per_message: 3, group_rate_limit_per_min: 20, pacing_min_ms: 220, pacing_max_ms: 450 },
    expressionSettings: { mmr_diversity_enabled: false, top_level_text_only: false },
    layaSettings: { lane_isolation_enabled: false, foreground_max_concurrency: 4, turn_intent_bundle_enabled: false, followup_confidence_threshold: 0 },
  });

  // Label & default recommendation assertions
  const minimal = f.api.lookupFieldByPath("conversation.presentation.prompt_minimal_persona_mode");
  assert.equal(minimal.label, "插件规则极简去客服味模式（100% 保留原角色人设）");
  assert.equal(minimal.optional, undefined);
  const bgStream = f.api.lookupFieldByPath("model.background_streaming_policy");
  assert.equal(bgStream.natural, "inherit", "background_streaming_policy MUST default/recommend inherit, never off");
  assert.equal(bgStream.optional, true);

  // L4 Ecosystem cards must cover mc, map, core, android and never include light_dual_brain
  const ecoIds = Array.from(f.api.ECOSYSTEM_UPGRADE_LINKS, c => c.id);
  assert.deepEqual(ecoIds, ["mc", "map", "core", "android"]);
  assert.ok(!JSON.stringify(f.api.ECOSYSTEM_UPGRADE_LINKS).includes("light_dual_brain"));

  const live = await f.api.readExperienceLiveState();
  const diff = f.api.computeExperienceDiff(f.api.EXPERIENCE_PRESETS[1], live);
  const html = f.api.experienceDiffDialogMarkup(f.api.EXPERIENCE_PRESETS[1], diff, { routes: live.routes, writeLayer: live.writeLayer });
  assert.match(html, /data-exp-fold="ecosystem"/);
  assert.match(html, /data-exp-eco-card="mc"/);
  assert.match(html, /data-exp-eco-card="map"/);
  assert.match(html, /data-exp-eco-card="core"/);
  assert.match(html, /data-exp-eco-card="android"/);
  assert.match(html, /只读指引/);

  // Apply across reply, model_runtime, expression.learning, laya, poke, qq_emoji_react + undo cleanly
  const applied = await f.api.applyExperiencePreset("natural_upgraded", {
    liveState: live,
    selectedKeys: new Set([
      "conversation.presentation:prompt_minimal_persona_mode",
      "host.model_runtime:background_streaming_policy",
      "host.model_runtime:pre_first_token_steering_enabled",
      "host.poke:super_poke_trigger_mode",
      "host.qq_emoji_react:max_per_message",
      "expression.learning:mmr_diversity_enabled",
      "laya:lane_isolation_enabled",
    ]),
  });
  assert.equal(applied.ok, true, applied.message);
  assert.equal(f.replyLayers.role.settings.prompt_minimal_persona_mode, true);
  assert.equal(f.groups.host.model_runtime.background_streaming_policy, "inherit");
  assert.equal(f.groups.host.model_runtime.pre_first_token_steering_enabled, true);
  assert.equal(f.groups.host.poke.super_poke_trigger_mode, "laya_semantic");
  assert.equal(f.groups.host.qq_emoji_react.max_per_message, 0);
  assert.equal(f.groups.expression.settings.mmr_diversity_enabled, true);
  assert.equal(f.groups.laya.settings.lane_isolation_enabled, true);

  const undone = await f.api.undoLastExperiencePreset();
  assert.equal(undone.ok, true, undone.message);
  assert.equal(f.replyLayers.role.settings.prompt_minimal_persona_mode, false);
  assert.equal(f.groups.host.model_runtime.background_streaming_policy, "off");
  assert.equal(f.groups.host.poke.super_poke_trigger_mode, "probability");
  assert.equal(f.groups.expression.settings.mmr_diversity_enabled, false);
  assert.equal(f.groups.laya.settings.lane_isolation_enabled, false);
});

test("media.layered_image_decay_enabled carries colloquial multi-image compression aliases", () => {
  const f = fixture();
  const item = f.api.lookupFieldByPath("media.layered_image_decay_enabled");
  assert.ok(item, "media.layered_image_decay_enabled must be registered");
  const aliases = f.api.settingAliases("media.layered_image_decay_enabled");
  for (const phrase of ["多图压缩", "图片压缩", "多图清晰度", "视觉压缩"]) {
    assert.ok(aliases.includes(phrase), `missing colloquial alias ${phrase}`);
  }
});

test("L4 copyExperiencePath avoids Permissions Policy console error in restricted iframe", async () => {
  function runWithEnv({ inIframe, allowAttr = null, featurePolicyAllows = null, permissionState = null, execOk = true }) {
    const clipboardCalls = [];
    const execCalls = [];
    const appended = [];
    const removed = [];
    let restoredFocus = 0;
    const prevBtn = { focus() { restoredFocus += 1; } };
    const win = {
      frameElement: allowAttr === null ? null : { getAttribute: name => (name === "allow" ? allowAttr : null) },
    };
    win.self = win;
    win.top = inIframe ? {} : win;
    const dialog = {
      appendChild(node) { appended.push(node); },
      removeChild(node) { removed.push(node); },
    };
    const doc = {
      activeElement: prevBtn,
      body: { appendChild(node) { appended.push(node); }, removeChild(node) { removed.push(node); } },
      featurePolicy: featurePolicyAllows === null ? undefined : { allowsFeature: () => featurePolicyAllows },
      createElement(tag) {
        return {
          tag,
          value: "",
          style: {},
          attrs: {},
          setAttribute(k, v) { this.attrs[k] = v; },
          focus() {},
          select() {},
          setSelectionRange() {},
          remove() { removed.push(this); },
        };
      },
      execCommand: execOk === null ? undefined : cmd => { execCalls.push(cmd); return execOk; },
    };
    const nav = {
      clipboard: {
        async writeText(val) {
          clipboardCalls.push(val);
        },
      },
      permissions: permissionState === null ? undefined : {
        async query() { return { state: permissionState }; },
      },
    };
    vm.runInNewContext(source, { window: win, document: doc, navigator: nav });
    return {
      api: win.CompanionExperiencePresets,
      dialog,
      clipboardCalls,
      execCalls,
      appended,
      removed,
      getRestoredFocus: () => restoredFocus,
    };
  }

  // Case 1: Restricted iframe (no allow="clipboard-write") where execCommand("copy") succeeds.
  // Copies via temporary <textarea> inside modal dialog and NEVER invokes navigator.clipboard.writeText().
  const c1 = runWithEnv({ inIframe: true, allowAttr: "", featurePolicyAllows: false, execOk: true });
  assert.equal(await c1.api.copyExperiencePath("kb_auto_timeout_seconds", c1.dialog), true);
  assert.deepEqual(c1.execCalls, ["copy"]);
  assert.deepEqual(c1.clipboardCalls, []);
  assert.equal(c1.appended.length, 1);
  assert.equal(c1.appended[0].value, "kb_auto_timeout_seconds");
  assert.equal(c1.removed.length, 1);
  assert.equal(c1.getRestoredFocus(), 1);

  // Case 2: Restricted iframe where execCommand("copy") returns false AND featurePolicy denies clipboard-write.
  // Must NOT call navigator.clipboard.writeText() (0 Permissions Policy console error), returns false cleanly.
  const c2 = runWithEnv({ inIframe: true, allowAttr: "", featurePolicyAllows: false, execOk: false });
  assert.equal(await c2.api.copyExperiencePath("kb_auto_timeout_seconds", c2.dialog), false);
  assert.deepEqual(c2.clipboardCalls, []);

  // Case 3: Restricted iframe without featurePolicy API and denied/missing permissions -> still never calls writeText.
  const c3 = runWithEnv({ inIframe: true, allowAttr: "", featurePolicyAllows: null, permissionState: "denied", execOk: false });
  assert.equal(await c3.api.copyExperiencePath("together.background_voice_fgs_enabled", c3.dialog), false);
  assert.deepEqual(c3.clipboardCalls, []);

  // Case 4: Iframe with explicit allow="clipboard-write" and featurePolicy allowing -> falls back to writeText cleanly.
  const c4 = runWithEnv({ inIframe: true, allowAttr: "clipboard-write; autoplay", featurePolicyAllows: true, execOk: null });
  assert.equal(await c4.api.copyExperiencePath("kb_auto_timeout_seconds", c4.dialog), true);
  assert.deepEqual(c4.clipboardCalls, ["kb_auto_timeout_seconds"]);

  // Case 5: Top-level window without execCommand -> falls back to writeText cleanly.
  const c5 = runWithEnv({ inIframe: false, featurePolicyAllows: true, execOk: null });
  assert.equal(await c5.api.copyExperiencePath("kb_auto_timeout_seconds", c5.dialog), true);
  assert.deepEqual(c5.clipboardCalls, ["kb_auto_timeout_seconds"]);
});

test("unified Lingdong hub exposes banter fast-path, aesthetic gate, expression pool, warm compaction, and built-in safeguards", async () => {
  const f = fixture({
    scopeKind: "group",
    modelRuntime: {
      group_banter_fast_path_enabled: false,
      group_banter_fast_path_thinking_mode: "inherit",
      group_banter_fast_path_max_turns: 30,
      kv_history_compaction_enabled: true,
      kv_history_compaction_group_enabled: false,
      kv_history_compaction_private_enabled: false,
      kv_history_compaction_mode: "warm_llm",
      kv_history_compaction_trigger_ratio: 0.75,
    },
    layaRuntime: {
      post_reply_sticker_enabled: true,
      post_reply_sticker_context_borrow_enabled: true,
      post_reply_sticker_aesthetic_gate_enabled: false,
      post_reply_sticker_aesthetic_min_alignment: 0.32,
    },
    expressionSettings: {
      active_signal_limit: 60,
      auto_eviction_enabled: false,
    },
  });
  const api = f.api;
  const requiredPaths = [
    "runtime.group_banter_fast_path_enabled",
    "runtime.group_banter_fast_path_thinking_mode",
    "runtime.group_banter_fast_path_max_turns",
    "runtime.post_reply_sticker_aesthetic_gate_enabled",
    "runtime.post_reply_sticker_aesthetic_min_alignment",
    "expression.learning.active_signal_limit",
    "expression.learning.auto_eviction_enabled",
    "runtime.kv_history_compaction_group_enabled",
    "runtime.kv_history_compaction_private_enabled",
    "runtime.kv_history_compaction_mode",
    "runtime.kv_history_compaction_trigger_ratio",
  ];
  for (const p of requiredPaths) {
    const item = api.lookupFieldByPath(p);
    assert.ok(item, `missing Smart Upgrade item: ${p}`);
    assert.ok((api.settingAliases(p) || []).length > 0, `missing aliases for ${p}`);
  }
  assert.equal(api.lookupFieldByPath("runtime.group_banter_fast_path_thinking_mode").natural, "low");
  assert.equal(api.lookupFieldByPath("expression.learning.active_signal_limit").natural, 200);
  assert.equal(api.lookupFieldByPath("runtime.kv_history_compaction_trigger_ratio").natural, 0.75);
  assert.ok(Array.isArray(api.BUILTIN_SAFEGUARDS) && api.BUILTIN_SAFEGUARDS.length >= 4);

  const preset = api.EXPERIENCE_PRESETS.find(p => p.id === "natural_upgraded");
  const live = await api.readExperienceLiveState({ force: true });
  const diff = api.computeExperienceDiff(preset, live);
  const markup = api.experienceDiffDialogMarkup(preset, diff, { writeLayer: diff.writeLayer });
  assert.ok(markup.includes('data-exp-fold="safeguards"'));
  assert.ok(markup.includes("群聊自然视野与防串人组"));
  assert.ok(markup.includes("表达规则置顶锁与软归档找回"));
  assert.ok(markup.includes("#manage/learning/signals"));

  // Apply banter fast-path (3A low thinking) + warm compaction + aesthetic gate in group scope + undo cleanly
  const applied = await api.applyExperiencePreset("natural_upgraded", {
    liveState: live,
    selectedKeys: new Set([
      "host.model_runtime:group_banter_fast_path_enabled",
      "host.model_runtime:group_banter_fast_path_thinking_mode",
      "host.model_runtime:kv_history_compaction_group_enabled",
      "host.laya_runtime:post_reply_sticker_aesthetic_gate_enabled",
    ]),
  });
  assert.equal(applied.ok, true, applied.message);
  assert.equal(f.groups.host.model_runtime.group_banter_fast_path_enabled, true);
  assert.equal(f.groups.host.model_runtime.group_banter_fast_path_thinking_mode, "low");
  assert.equal(f.groups.host.model_runtime.kv_history_compaction_group_enabled, true);
  assert.equal(f.groups.host.laya_runtime.post_reply_sticker_aesthetic_gate_enabled, true);

  const undone = await api.undoLastExperiencePreset();
  assert.equal(undone.ok, true, undone.message);
  assert.equal(f.groups.host.model_runtime.group_banter_fast_path_enabled, false);
  assert.equal(f.groups.host.model_runtime.group_banter_fast_path_thinking_mode, "inherit");
  assert.equal(f.groups.host.model_runtime.kv_history_compaction_group_enabled, false);
  const undoModel = f.calls.filter(c => c.endpoint === "host-options/model_runtime").at(-1);
  assert.equal(undoModel.payload.changes.kv_history_compaction_enabled, true);
  assert.equal(f.groups.host.laya_runtime.post_reply_sticker_aesthetic_gate_enabled, false);

  // Expression learning pool capacity (200) + soft-archive auto-eviction apply & undo cleanly in role/private scope
  const fp = fixture({
    scopeKind: "private",
    expressionSettings: {
      active_signal_limit: 60,
      auto_eviction_enabled: false,
    },
  });
  const livePriv = await fp.api.readExperienceLiveState({ force: true });
  const appliedExpr = await fp.api.applyExperiencePreset("natural_upgraded", {
    liveState: livePriv,
    selectedKeys: new Set([
      "expression.learning:active_signal_limit",
      "expression.learning:auto_eviction_enabled",
    ]),
  });
  assert.equal(appliedExpr.ok, true, appliedExpr.message);
  assert.equal(fp.groups.expression.settings.active_signal_limit, 200);
  assert.equal(fp.groups.expression.settings.auto_eviction_enabled, true);
  const undoneExpr = await fp.api.undoLastExperiencePreset();
  assert.equal(undoneExpr.ok, true, undoneExpr.message);
  assert.equal(fp.groups.expression.settings.active_signal_limit, 60);
  assert.equal(fp.groups.expression.settings.auto_eviction_enabled, false);
});

test("Wave 2 MaiBot upgrades live inside Lingdong hub with opt-in defaults, unlimited poke/emoji, and group_participation save/undo", async () => {
  const f = fixture({
    scopeKind: "group",
    replyWindowSettings: {
      reply_quote_enabled: true,
      reply_quote_group_enabled: true,
      group_auto_quote_policy: "auto",
      group_zone_c_temporal_elision_enabled: false,
      group_laya_peer_framing_enabled: false,
      passive_cadence_enabled: true,
      passive_cadence_opener_diversity_enabled: false,
      group_voluntary_silence_enabled: false,
      group_post_gen_freshness_gate_enabled: false,
    },
    groupParticipationSettings: {
      enable_group_interjection: true,
      group_interject_max_daily: 2,
      group_interject_min_interval_minutes: 180,
    },
    poke: { tool_max_times: 5 },
    qqPreReplyReaction: { enabled: true, clear_after_reply: false },
    qqEmojiReact: { max_per_turn: 5, max_per_message: 20 },
  });
  const { api } = f;

  // Classic defaults preserve legacy OFF values (zero-surprise for existing users)
  assert.equal(api.lookupFieldByPath("conversation.presentation.group_auto_quote_policy").natural, "smart_pushed");
  assert.equal(api.lookupFieldByPath("conversation.presentation.group_auto_quote_policy").classic, "auto");
  for (const key of [
    "conversation.presentation.group_zone_c_temporal_elision_enabled",
    "conversation.presentation.group_laya_peer_framing_enabled",
    "conversation.presentation.passive_cadence_opener_diversity_enabled",
  ]) {
    const spec = api.lookupFieldByPath(key);
    assert.ok(spec, `missing L1 field ${key}`);
    assert.equal(spec.natural, true);
    assert.equal(spec.classic, false);
  }
  for (const key of [
    "conversation.presentation.group_voluntary_silence_enabled",
    "conversation.presentation.group_post_gen_freshness_gate_enabled",
    "conversation.group_participation.group_interject_max_daily",
    "conversation.group_participation.group_interject_min_interval_minutes",
    "qq_pre_reply_reaction.clear_after_reply",
  ]) {
    const spec = api.lookupFieldByPath(key);
    assert.ok(spec, `missing L2 field ${key}`);
    assert.equal(spec.optional, true);
  }

  // Poke & emoji_react never cap at 5/20; group voice is never touched by presets
  assert.equal(api.lookupFieldByPath("poke.tool_max_times").natural, 0);
  assert.equal(api.lookupFieldByPath("qq_emoji_react.max_per_turn").natural, 0);
  assert.equal(api.lookupFieldByPath("qq_emoji_react.max_per_message").natural, 0);
  assert.equal(api.EXPERIENCE_FIELDS.some(x => x.field.includes("voice")), false);

  // L3 safeguard & L4 MC multi-person / LivingMemory links (real verified MC paths, zero dead paths)
  assert.ok(api.BUILTIN_SAFEGUARDS.some(s => s.id === "runtime_resilience_and_hygiene"));
  const mcCard = api.ECOSYSTEM_UPGRADE_LINKS.find(c => c.id === "mc");
  for (const p of [
    "memory_injection.group_multi_peer_cards_enabled",
    "retrieval_advanced.graph_ppr_hub_debias_enabled",
    "retrieval_advanced.graph_ppr_synonym_bridges_enabled",
    "persona_memory.person_card_render_style",
  ]) {
    assert.ok(mcCard.items.some(item => item.path === p), `missing MC L4 link ${p}`);
  }
  for (const dead of [
    "group_memory.multi_person_cards_enabled",
    "retrieval.ppr_hub_debiasing_enabled",
    "retrieval.synonym_bridge_enabled",
    "retrieval.multimodal_image_embedding_enabled",
  ]) {
    assert.ok(!mcCard.items.some(item => item.path === dead), `dead MC path must be removed: ${dead}`);
  }

  // Apply & undo group_participation + reply + qq_pre_reply_reaction.clear_after_reply cleanly
  const live = await api.readExperienceLiveState();
  const applied = await api.applyExperiencePreset("natural_upgraded", {
    liveState: live,
    selectedKeys: new Set([
      "conversation.presentation:group_auto_quote_policy",
      "conversation.presentation:group_zone_c_temporal_elision_enabled",
      "conversation.presentation:group_voluntary_silence_enabled",
      "conversation.group_participation:group_interject_max_daily",
      "conversation.group_participation:group_interject_min_interval_minutes",
      "host.poke:tool_max_times",
      "host.qq_pre_reply_reaction:clear_after_reply",
    ]),
  });
  assert.equal(applied.ok, true, applied.message);
  assert.equal(f.replyLayers.window.settings.group_auto_quote_policy, "smart_pushed");
  assert.equal(f.replyLayers.window.settings.group_zone_c_temporal_elision_enabled, true);
  assert.equal(f.replyLayers.window.settings.group_voluntary_silence_enabled, true);
  assert.equal(f.groups.groupParticipation.settings.group_interject_max_daily, 6);
  assert.equal(f.groups.groupParticipation.settings.group_interject_min_interval_minutes, 45);
  assert.equal(f.groups.host.poke.tool_max_times, 0);
  assert.equal(f.groups.host.qq_pre_reply_reaction.clear_after_reply, true);

  const undone = await api.undoLastExperiencePreset();
  assert.equal(undone.ok, true, undone.message);
  assert.equal(f.groups.groupParticipation.settings.group_interject_max_daily, 2);
  assert.equal(f.groups.groupParticipation.settings.group_interject_min_interval_minutes, 180);
  assert.equal(f.groups.host.poke.tool_max_times, 5);
  assert.equal(f.groups.host.qq_pre_reply_reaction.clear_after_reply, false);
});

test("yellow '部分设置未读取' badge never triggers before concrete window selection and never caches uncertain states", async () => {
  // 1. Wildcard/unselected target (concreteWindow=false) with global host-options -> returns unknown, NOT 部分设置未读取
  const f = fixture();
  f.window.CompanionProduct.target = () => ({ scope_kind: "private", participant_id: "*", target_id: "*" });
  const preLive = await f.api.readExperienceLiveState({ preview: false });
  assert.equal(preLive.routes.concreteWindow, false);
  const preStatus = f.api.detectActiveExperiencePreset(preLive);
  assert.equal(preStatus.id, "unknown");
  assert.doesNotMatch(preStatus.label, /部分设置未读取/);

  // 2. Concrete window with transient failure on life -> uncertain=true with exact group name, NOT cached for 15s
  let failLifeOnce = true;
  const f2 = fixture({
    replyRoleSettings: {
      reply_quote_enabled: true,
      reply_quote_policy: "probabilistic",
      group_auto_quote_policy: "smart_pushed",
    },
    lifeSettings: { rest_sleep_action: "hold_until_wake" },
    stateSettings: { planning_density: "balanced", state_projection_style: "embodied_prose" },
    groupToolBudget: { tool_result_compaction_preset: "conservative_lossless" },
  });
  const origReq = f2.window.CompanionProduct.request;
  f2.window.CompanionProduct.request = async (method, endpoint, payload) => {
    if (failLifeOnce && method === "GET" && endpoint.endsWith("/config") && payload?.sections === "life") {
      failLifeOnce = false;
      throw new Error("transient_timeout");
    }
    return origReq(method, endpoint, payload);
  };
  const first = await f2.api.refreshLiveStatus();
  assert.equal(first.uncertain, true);
  assert.equal(first.label, "部分设置未读取");
  assert.match(first.detail, /作息与睡眠策略/);

  // Immediate second refresh (without force:true!) must NOT return cached uncertain state; recovers cleanly!
  const second = await f2.api.refreshLiveStatus();
  assert.equal(second.id, "natural_upgraded");
  assert.notEqual(second.label, "部分设置未读取");
});

test("direct badge jump opens <details> and defers center scrollIntoView via rAF + transitionend settle", async () => {
  const rafQueue = [];
  const scrollCalls = [];
  const detailsListeners = new Map();
  const detailsNode = {
    open: false,
    addEventListener(type, fn) { detailsListeners.set(type, fn); },
    removeEventListener(type, fn) { if (detailsListeners.get(type) === fn) detailsListeners.delete(type); },
  };
  const focusNode = {
    isConnected: true,
    classList: { added: [], add(cls) { this.added.push(cls); } },
    closest(sel) { return sel === "details" ? detailsNode : null; },
    scrollIntoView(opts) { scrollCalls.push(opts); },
    querySelector() { return { focus() {} }; },
  };
  const h = createMockDialogHarness({
    _querySelector: sel => (sel.includes("part_gap_mode") ? focusNode : null),
    _sandbox: { setTimeout, clearTimeout },
    _request: async (method, endpoint) => {
      if (endpoint === "host-options") return { group_tool_budget: { group_max_tool_steps: 6, group_tool_discovery_enabled: false, tool_result_compaction_preset: "conservative_lossless" }, edit_tokens: { group_tool_budget: "t1" } };
      const type = endpoint.split("/")[1];
      const view = {
        settings: type === "reply"
          ? { reply_quote_enabled: false, reply_quote_policy: "classic", part_gap_mode: "fixed" }
          : type === "config"
            ? { rest_sleep_action: "defer_15m" }
            : { planning_density: "sparse", state_projection_style: "structured" },
        fields: { part_gap_mode: "fixed" },
        edit_token: "1",
      };
      return type === "config" ? { sections: { life: view } }
        : type === "state" ? { ...view, role_edit_token: "1" } : view;
    },
  });
  h.window.requestAnimationFrame = fn => { rafQueue.push(fn); return rafQueue.length; };

  const pending = h.api.openExperiencePresetDialog("natural_upgraded", { field: "conversation.presentation.part_gap_mode" });
  await new Promise(resolve => setImmediate(resolve));
  const dlg = h.dialogs[0];
  assert.equal(detailsNode.open, true, "target row's parent <details> must open immediately");
  assert.ok(focusNode.classList.added.includes("is-search-focus"));
  assert.deepEqual({ ...scrollCalls[0] }, { block: "center", behavior: "instant" });

  // Flush double requestAnimationFrame
  assert.equal(rafQueue.length, 1);
  rafQueue.shift()();
  assert.equal(rafQueue.length, 1);
  rafQueue.shift()();
  assert.equal(scrollCalls.length, 2);
  assert.deepEqual({ ...scrollCalls[1] }, { block: "center", behavior: "instant" });

  // Non-height transitionend (e.g. opacity) must NOT prematurely settle height listener
  const onEnd = detailsListeners.get("transitionend");
  assert.equal(typeof onEnd, "function");
  onEnd({ target: detailsNode, propertyName: "opacity" });
  assert.equal(scrollCalls.length, 2);
  assert.equal(detailsListeners.has("transitionend"), true);

  // Height transitionend settles and scrolls target row to center cleanly
  onEnd({ target: detailsNode, propertyName: "height" });
  assert.equal(scrollCalls.length, 3);
  assert.deepEqual({ ...scrollCalls[2] }, { block: "center", behavior: "instant" });
  assert.equal(detailsListeners.has("transitionend"), false);

  dlg.trigger("click", { target: { closest: sel => (sel === "[data-exp-close]" ? {} : null) } });
  assert.equal((await pending).cancelled, true);
});

test("✨ 灵动升级安全登记跨平台防打扰与主动消息起草协议（默认 linked_only + 1800s + 多轮热续写）并可完整应用与撤销", async () => {
  const f = fixture();
  const scopeField = f.api.EXPERIENCE_FIELDS.find(x => x.group === "proactive.contact" && x.field === "cross_platform_quiet_scope");
  const secField = f.api.EXPERIENCE_FIELDS.find(x => x.group === "proactive.contact" && x.field === "cross_platform_quiet_seconds");
  const protoField = f.api.EXPERIENCE_FIELDS.find(x => x.group === "proactive.contact" && x.field === "compose_protocol");
  assert.ok(scopeField, "cross_platform_quiet_scope should be registered in EXPERIENCE_FIELDS");
  assert.ok(secField, "cross_platform_quiet_seconds should be registered in EXPERIENCE_FIELDS");
  assert.ok(protoField, "compose_protocol should be registered in EXPERIENCE_FIELDS");
  assert.equal(scopeField.natural, "linked_only");
  assert.equal(scopeField.classic, "linked_only");
  assert.notEqual(scopeField.natural, "same_role_private");
  assert.equal(secField.natural, 1800);
  assert.equal(secField.classic, 0);
  assert.equal(protoField.natural, "reactive_continuation_v2");
  assert.equal(protoField.classic, "legacy_json");
  assert.equal(protoField.tier, "core");

  // Wire installation-level `config` / `config/configure` for proactive.contact
  const contactState = {
    settings: {
      cross_platform_quiet_scope: "linked_only",
      cross_platform_quiet_seconds: 0,
      compose_protocol: "legacy_json",
    },
    token: 1,
  };
  const contactPosts = [];
  const origReq = f.window.CompanionProduct.request;
  f.window.CompanionProduct.request = async (method, endpoint, payload) => {
    if (endpoint === "config" && method === "GET" && payload?.sections === "proactive.contact") {
      return {
        sections: {
          "proactive.contact": {
            settings: { ...contactState.settings },
            fields: { ...contactState.settings },
            edit_token: "ct-" + contactState.token,
          },
        },
      };
    }
    if (endpoint === "config/configure" && method === "POST" && payload?.section === "proactive.contact") {
      assert.equal(payload.edit_token, "ct-" + contactState.token);
      contactPosts.push(structuredClone(payload));
      Object.assign(contactState.settings, payload.changes);
      contactState.token += 1;
      return { result: { operation_id: "op-ct", replayed: false, edit_token: "ct-" + contactState.token } };
    }
    return origReq(method, endpoint, payload);
  };

  const applyRes = await f.api.applyExperiencePreset("natural_upgraded");
  assert.equal(applyRes.ok, true);
  assert.equal(contactPosts.length, 1);
  assert.deepEqual(contactPosts[0].changes, {
    cross_platform_quiet_seconds: 1800,
    compose_protocol: "reactive_continuation_v2",
  });
  assert.equal(contactState.settings.cross_platform_quiet_scope, "linked_only");
  assert.equal(contactState.settings.cross_platform_quiet_seconds, 1800);
  assert.equal(contactState.settings.compose_protocol, "reactive_continuation_v2");

  const undoRes = await f.api.undoLastExperiencePreset();
  assert.equal(undoRes.ok, true);
  assert.equal(contactState.settings.cross_platform_quiet_seconds, 0);
  assert.equal(contactState.settings.cross_platform_quiet_scope, "linked_only");
  assert.equal(contactState.settings.compose_protocol, "legacy_json");
});

test("Smart Upgrade activation hints default to full-width block layout and wrap in .exp-dialog-hints", () => {
  const css = fs.readFileSync(path.join(PAGE_DIR, "experience-presets.css"), "utf8");
  const hintBlock = css.match(/\.exp-dialog-hint\s*\{([\s\S]*?)\}/)?.[1] || "";
  assert.match(hintBlock, /display\s*:\s*block/);
  assert.doesNotMatch(hintBlock, /grid-template-columns\s*:\s*18px/);
  assert.match(css, /\.exp-dialog-hint:has\(>\s*svg\)/);
  assert.match(source, /<div class="exp-dialog-hints">\$\{diff\.hints\.map/);
});
