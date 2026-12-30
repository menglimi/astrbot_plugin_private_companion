"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.resolve(ROOT, "pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));
const drain = async (rounds = 10) => {
  for (let i = 0; i < rounds; i += 1) await flush();
};

function createV2Harness({
  scopeKind = "private",
  targetId = "t1",
  roleId = "r1",
  concreteWindow = true,
  dshEnabled = false,
  mcDetected = true,
  windowOverrideFields = [],
  withPresetUndo = false,
  overrides = {},
} = {}) {
  const calls = [];
  const toasts = [];
  const handlers = {};
  const winListeners = new Map();
  let activeTargetId = targetId;
  let activeRoleId = roleId;
  let activeScopeKind = scopeKind;
  const focusedSelectors = [];

  const routeBase = () => `targets/${activeTargetId}/roles/${activeRoleId}`;

  const makeDefaults = base => ({
    [`${base}/model/laya`]: {
      enabled: true,
      mode: "gemini_decision",
      remote_model: "gemini-decision-1",
      default_model: "gemini-decision-1",
      request_format: "native",
      timeout_seconds: 20,
      turn_intent_bundle_enabled: true,
      followup_confidence_threshold: 45,
      decision_fields: {
        turn_state: true,
        action: true,
        reply_intent: true,
        reply_style: true,
        reply_form: true,
        segment_mode: true,
        tool_need: true,
      },
      intent_bundle_manifest: {
        core_heads: ["turn_posture", "media_request", "turn_tone", "memory_recall_need"],
        conditional_heads: [
          "sticker_pref_signal", "voice_lang", "wake_urgency", "private_closing_intent",
          "group_mood", "host_tool_hint", "memory_query_focus", "affect_interaction_cue",
          "active_extension_control", "reply_intent", "reply_style", "expression_intent", "temporal_recall_scope",
          "group_image_reference",
        ],
        head_count: 22,
      },
      memory_companion_laya: mcDetected
        ? {
            detected: true,
            source: "snapshot",
            recall_gate_mode: "auto",
            recall_gate_timeout_seconds: 1.2,
            write_gate_engine: "auto_jev",
            enable_p5_b1_recall_gate: true,
            summary_worthiness_gate_enabled: true,
          }
        : {
            detected: false,
            source: "absent",
            recall_gate_mode: null,
            recall_gate_timeout_seconds: null,
            write_gate_engine: null,
            enable_p5_b1_recall_gate: null,
            summary_worthiness_gate_enabled: null,
          },
      supports_multimodal: true,
      onnx_available: true,
      endpoint_configured: true,
      breaker: { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0, last_error_code: "" },
      health_24h: {
        window_hours: 24,
        total_calls: 60,
        ok_calls: 59,
        error_rate: 0.016,
        p50_ms: 88,
        p95_ms: 190,
        top_modules: [
          { source: "memory_companion.summary_worthiness_gate", count: 30, share: 0.5 },
          { source: "group_view_rhythm", count: 18, share: 0.3 },
          { source: "post_reply_sticker", count: 12, share: 0.2 },
        ],
      },
      revision: 1,
    },
    [`${base}/reply?layer=role`]: {
      edit_token: "r".repeat(64),
      shadowed_window_fields: [...windowOverrideFields],
      settings: {
        private_debounce_enabled: true,
        private_debounce_text_enabled: true,
        private_debounce_semantic_mode: "laya",
        private_reply_decision_enabled: true,
        private_reply_decision_min_confidence: 0.7,
        private_reply_decision_wait_seconds: 8,
        private_reply_decision_max_silent_per_hour: 3,
        group_wakeup_enabled: true,
        group_wakeup_semantic_review_enabled: true,
        group_talk_value: 0.35,
        group_natural_view_without_laya_enabled: false,
        passive_cadence_enabled: true,
        passive_cadence_engine: "auto_jev",
        voice_gate_engine: "auto_jev",
        voice_asmr_enabled: true,
        voice_asmr_mode: "auto",
        sticker_gate_engine: "auto_jev",
        visual_gate_engine: "auto_jev",
        private_closing_guard_enabled: true,
        private_closing_guard_window_seconds: 1800,
      },
    },
    [`${base}/reply?layer=window`]: {
      edit_token: "w".repeat(64),
      window_override_fields: [...windowOverrideFields],
      settings: {
        private_debounce_enabled: true,
        private_debounce_text_enabled: true,
        private_debounce_semantic_mode: "laya",
        private_reply_decision_enabled: true,
        private_reply_decision_min_confidence: 0.7,
        private_reply_decision_wait_seconds: 8,
        private_reply_decision_max_silent_per_hour: 3,
        group_wakeup_enabled: true,
        group_wakeup_semantic_review_enabled: true,
        group_talk_value: 0.15,
        group_natural_view_without_laya_enabled: false,
        passive_cadence_enabled: true,
        passive_cadence_engine: "rules_only",
        voice_gate_engine: "auto_jev",
        voice_asmr_enabled: true,
        voice_asmr_mode: "auto",
        sticker_gate_engine: "auto_jev",
        visual_gate_engine: "auto_jev",
        private_closing_guard_enabled: true,
        private_closing_guard_window_seconds: 1800,
      },
    },
    [`${base}/reply/harassment`]: {
      edit_token: "h".repeat(64),
      settings: { enabled: true, judge_enabled: true, judge_threshold: 0.7, cooldown_seconds: 180 },
      entries: [],
    },
    "host-options": {
      poke: {
        enabled: true,
        poke_decision_engine: "auto_jev",
        poke_response_mode: "independent",
        context_reply_enabled: false,
      },
      qq_pre_reply_reaction: {
        enabled: true,
        emoji_id: 212,
        scope: "all",
        channel_scope: "group_only",
        semantics_mode: "auto",
        clear_after_reply: true,
        picker_mode: "auto_jev",
        supported_picker_modes: ["auto_jev", "hybrid", "embedding", "static"],
        turn_note_enabled: true,
      },
      laya_runtime: {
        post_reply_sticker_enabled: false,
        post_reply_sticker_min_score: 0.74,
        post_reply_sticker_probability: 0.38,
        semantic_debounce_maximum_wait_ms: 15000,
        semantic_debounce_threshold: 0.8,
        semantic_debounce_inference_timeout_ms: 1500,
      },
      ...(dshEnabled === null ? {} : { dsh_tasks: { enabled: dshEnabled } }),
      edit_tokens: {
        poke: "p".repeat(64),
        qq_pre_reply_reaction: "q".repeat(64),
        laya_runtime: "l".repeat(64),
      },
    },
    "config?sections=proactive.contact": {
      sections: {
        "proactive.contact": {
          edit_token: "c".repeat(64),
          settings: {
            enabled: true,
            enable_llm_proactive_persona_judge: true,
            proactive_cadence_engine: "auto_jev",
            proactive_persona_judge_threshold: 62,
          },
        },
      },
    },
    [`${base}/config?sections=qzone,group_participation,image_review`]: {
      sections: {
        qzone: { edit_token: "z".repeat(64), settings: { enabled: true, qzone_gate_engine: "auto_jev" } },
        group_participation: { edit_token: "g".repeat(64), settings: { enable_group_repeat_follow: true } },
        image_review: {
          edit_token: "i".repeat(64),
          settings: {
            enable_group_nsfw_private_fallback: true,
            group_nsfw_image_review_min_confidence: 0.7,
            group_nsfw_image_review_timeout_seconds: 8.0,
          },
        },
      },
    },
    [`${base}/state`]: {
      role_edit_token: "s".repeat(64),
      settings: { enabled: true, background_gate_engine: "auto_jev" },
    },
  });

  const stateStore = structuredClone({ ...makeDefaults(routeBase()), ...overrides });
  const ensureTargetStore = base => {
    const fresh = makeDefaults(base);
    for (const [k, v] of Object.entries(fresh)) {
      if (!(k in stateStore)) stateStore[k] = structuredClone(v);
    }
  };

  const bridge = {
    async apiGet(route, query) {
      const qs = query && Object.keys(query).length
        ? "?" + Object.entries(query).map(([k, v]) => `${k}=${v}`).join("&")
        : "";
      const key = `${route}${qs}`;
      calls.push({ method: "GET", route, query: query || null, key });
      if (!(key in stateStore)) return { status: "error", message: "未找到该路由" };
      return { status: "ok", data: structuredClone(stateStore[key]) };
    },
    async apiPost(route, body) {
      calls.push({ method: "POST", route, body: structuredClone(body) });
      const base = routeBase();
      if (route.endsWith("/laya/save")) {
        const key = `${base}/model/laya`;
        const cur = stateStore[key];
        const next = {
          ...cur,
          ...body.changes,
          decision_fields: body.changes.decision_fields
            ? { ...cur.decision_fields, ...body.changes.decision_fields }
            : cur.decision_fields,
          revision: (Number(cur.revision) || 0) + 1,
        };
        stateStore[key] = next;
        return { status: "ok", data: structuredClone(next) };
      }
      if (route.endsWith("/reply/configure")) {
        const slot = body.layer === "window" ? `${base}/reply?layer=window` : `${base}/reply?layer=role`;
        Object.assign(stateStore[slot].settings, body.changes);
        return { status: "ok", data: structuredClone(stateStore[slot]) };
      }
      if (route.endsWith("/reply/reset-window")) {
        const roleKey = `${base}/reply?layer=role`;
        const winKey = `${base}/reply?layer=window`;
        const remove = new Set(body.fields || []);
        stateStore[roleKey].shadowed_window_fields = (stateStore[roleKey].shadowed_window_fields || []).filter(f => !remove.has(f));
        stateStore[winKey].window_override_fields = (stateStore[winKey].window_override_fields || []).filter(f => !remove.has(f));
        for (const f of remove) {
          stateStore[winKey].settings[f] = stateStore[roleKey].settings[f];
        }
        return { status: "ok", data: { reset_fields: [...remove] } };
      }
      if (route.endsWith("/harassment/settings")) {
        Object.assign(stateStore[`${base}/reply/harassment`].settings, body.changes);
        return { status: "ok", data: structuredClone(stateStore[`${base}/reply/harassment`]) };
      }
      if (route === "host-options/qq_pre_reply_reaction") {
        Object.assign(stateStore["host-options"].qq_pre_reply_reaction, body.changes);
        return { status: "ok", data: structuredClone(stateStore["host-options"]) };
      }
      if (route === "host-options/poke") {
        Object.assign(stateStore["host-options"].poke, body.changes);
        return { status: "ok", data: structuredClone(stateStore["host-options"]) };
      }
      if (route === "host-options/laya_runtime") {
        Object.assign(stateStore["host-options"].laya_runtime, body.changes);
        return { status: "ok", data: structuredClone(stateStore["host-options"]) };
      }
      if (route === "config/configure" && body.section === "proactive.contact") {
        Object.assign(stateStore["config?sections=proactive.contact"].sections["proactive.contact"].settings, body.changes);
        return { status: "ok", data: {} };
      }
      if (route.endsWith("/config/configure") && (body.section === "qzone" || body.section === "image_review")) {
        Object.assign(stateStore[`${base}/config?sections=qzone,group_participation,image_review`].sections[body.section].settings, body.changes);
        return { status: "ok", data: {} };
      }
      if (route.endsWith("/state/command")) {
        Object.assign(stateStore[`${base}/state`].settings, body.changes);
        return { status: "ok", data: {} };
      }
      return { status: "ok", data: {} };
    },
  };

  const docObj = {
    body: { appendChild() {} },
    activeElement: null,
    getElementById: () => null,
    createElement: tag => ({
      tagName: String(tag).toUpperCase(),
      dataset: {},
      style: {},
      hidden: false,
      setAttribute() {},
      addEventListener() {},
      showModal() {},
      close() {},
      querySelector: () => null,
    }),
    addEventListener() {},
    removeEventListener() {},
  };

  const windowObj = {
    document: docObj,
    lucide: { createIcons() {} },
    CompanionToast: msg => toasts.push(msg),
    CompanionPageGuards: { register: () => () => {} },
    addEventListener(type, fn) {
      const set = winListeners.get(type) || new Set();
      set.add(fn);
      winListeners.set(type, set);
    },
    removeEventListener(type, fn) {
      winListeners.get(type)?.delete(fn);
    },
    dispatchEvent(ev) {
      for (const fn of [...(winListeners.get(ev.type) || [])]) fn(ev);
    },
    CustomEvent: class CustomEvent {
      constructor(type, init = {}) {
        this.type = type;
        this.detail = init.detail;
      }
    },
    Event: class Event {
      constructor(type) { this.type = type; }
    },
    CompanionProduct: {
      bridgeNow: () => bridge,
      selection: () => ({ target_id: concreteWindow ? activeTargetId : "", role_id: activeRoleId }),
      target: () => ({
        target_id: activeTargetId,
        scope_kind: activeScopeKind,
        participant_id: concreteWindow ? "u1" : "*",
        group_id: concreteWindow ? "g1" : "*",
      }),
      roleTarget: () => ({ target_id: activeTargetId, scope_kind: activeScopeKind }),
      targetLabel: () => (activeScopeKind === "group" ? `群聊 ${activeTargetId}` : `私聊 ${activeTargetId}`),
      role: () => ({
        role_id: activeRoleId,
        model_api: `/astrbot_plugin_private_companion/${routeBase()}/model`,
        reply_api: `/astrbot_plugin_private_companion/${routeBase()}/reply`,
        config_api: `/astrbot_plugin_private_companion/${routeBase()}/config`,
        state_api: `/astrbot_plugin_private_companion/${routeBase()}/state`,
      }),
      windowRole: () => ({
        role_id: activeRoleId,
        reply_api: `/astrbot_plugin_private_companion/${routeBase()}/reply`,
      }),
      targets: () => [],
    },
  };

  const ctx = vm.createContext({
    window: windowObj,
    document: docObj,
    globalThis: windowObj,
    CustomEvent: windowObj.CustomEvent,
    Event: windowObj.Event,
    crypto: { randomUUID: () => "v2-uuid-0001" },
    CSS: { escape: s => String(s).replace(/["\\]/g, "\\$&") },
    setTimeout,
    clearTimeout,
    console,
    Math, Date, JSON, Object, Array, Map, Set, RegExp, Number, String, Boolean, Promise,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  if (withPresetUndo) {
    vm.runInContext(readPage("preset-diff-undo.js"), ctx, { filename: "preset-diff-undo.js" });
  }
  vm.runInContext(readPage("laya-control-center.js"), ctx, { filename: "laya-control-center.js" });

  const root = {
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener(type) { delete handlers[type]; },
    querySelector(sel) {
      return {
        focus() { focusedSelectors.push(sel); },
        scrollIntoView() {},
      };
    },
    querySelectorAll: () => [],
    click(selector, dataset = {}) {
      handlers.click?.({
        target: {
          closest: s => (s === selector ? { dataset, getAttribute: () => "" } : null),
        },
      });
    },
    change(selector, value, dataset = {}, { checked } = {}) {
      const node = { value, checked: Boolean(checked), dataset };
      handlers.change?.({ target: { ...node, closest: s => (s === selector ? node : null) } });
    },
  };

  return {
    hub: windowObj.CompanionLayaControlCenter,
    undoApi: windowObj.CompanionPresetDiffUndo,
    window: windowObj,
    root,
    calls,
    toasts,
    stateStore,
    focusedSelectors,
    switchTarget(nextTargetId, nextScope = activeScopeKind) {
      activeTargetId = nextTargetId;
      activeScopeKind = nextScope;
      ensureTargetStore(routeBase());
    },
  };
}

test("Single-Source Contract: 22 intent heads parity, zero stale '4–16'/'16 个语义头'/models-page copy, all group cadence/sticker + 13 pre-existing keys exposed", () => {
  const bundlePy = fs.readFileSync(path.join(ROOT, "companion_v2/decision/turn_intent_bundle.py"), "utf8");
  const coreBlock = bundlePy.match(/CORE_HEADS\s*=\s*\(([\s\S]*?)\)/);
  const condBlock = bundlePy.match(/CONDITIONAL_HEADS\s*=\s*\(([\s\S]*?)\)/);
  assert.ok(coreBlock && condBlock, "turn_intent_bundle.py must declare CORE_HEADS and CONDITIONAL_HEADS");
  const backendHeads = [...coreBlock[1].matchAll(/"([a-z_]+)"/g), ...condBlock[1].matchAll(/"([a-z_]+)"/g)].map(m => m[1]);
  assert.equal(backendHeads.length, 22, "Expected 22 semantic heads in turn_intent_bundle.py");

  const layaJs = readPage("laya-control-center.js");
  assert.doesNotMatch(layaJs, /4–16/);
  assert.doesNotMatch(layaJs, /16 个语义头/);
  const modelsJs = readPage("models-page.js");
  assert.doesNotMatch(modelsJs, /仅群聊候选进入 Laya 判断，私聊始终走 AstrBot 核心回复/);

  const h = createV2Harness();
  const { ALL_SWITCHES, ADVANCED_CONTROLS, COMPANION_SUB_SPECS, TURN_INTENT_SUBSYSTEMS, LAYA_SOURCE_LABELS } = h.hub._helpers;
  const coveredHeads = new Set(
    TURN_INTENT_SUBSYSTEMS.flatMap(sub => sub.head.split("·").map(s => s.trim()))
  );
  for (const head of backendHeads) {
    assert.ok(coveredHeads.has(head), `TURN_INTENT_SUBSYSTEMS must cover backend head "${head}"`);
  }

  const switchIds = new Set(ALL_SWITCHES.map(s => s.id));
  const advIds = new Set(ADVANCED_CONTROLS.map(s => s.id));
  const subIds = new Set(Object.keys(COMPANION_SUB_SPECS));

  for (const requiredSwitch of [
    "group_talk_value",
    "group_natural_view_without_laya_enabled",
    "runtime.post_reply_sticker_enabled",
    "qq_pre_reply_reaction.semantics_mode",
    "poke.context_reply_enabled",
  ]) {
    assert.ok(switchIds.has(requiredSwitch), `Missing switch "${requiredSwitch}"`);
  }
  // Engine-room infrastructure knobs belong exclusively in models-page.js (Dual-Zone SSOT)
  assert.equal(advIds.has("laya.timeout_seconds"), false, "laya.timeout_seconds must live solely in models-page.js");
  for (const requiredAdv of [
    "followup_confidence_threshold",
    "private_debounce_semantic.maximum_wait_ms",
    "private_debounce_semantic.threshold",
    "private_debounce_semantic.inference_timeout_ms",
    "runtime.post_reply_sticker_min_score",
    "runtime.post_reply_sticker_probability",
    "proactive_persona_judge_threshold",
    "proactive_persona_judge_exempt_purposes",
    "proactive_persona_judge_cache_minutes",
    "runtime.group_banter_fast_path_max_turns",
    "group_nsfw_image_review_min_confidence",
    "group_nsfw_image_review_timeout_seconds",
  ]) {
    assert.ok(advIds.has(requiredAdv), `Missing advanced threshold "${requiredAdv}"`);
  }
  assert.ok(subIds.has("qq_pre_reply_reaction.channel_scope"));
  assert.ok(subIds.has("qq_pre_reply_reaction.turn_note_enabled"));
  assert.ok(LAYA_SOURCE_LABELS["memory_companion.summary_worthiness_gate"]);
  assert.ok(LAYA_SOURCE_LABELS["memory_companion.write_gate"]);
  assert.ok(LAYA_SOURCE_LABELS.group_view_rhythm);
  assert.ok(LAYA_SOURCE_LABELS.post_reply_sticker);
});

test("Bugs 1 & 3: Laya preset modal preserves layer badges & focus return even when CompanionPresetDiffUndo is interactive, [data-preset-undo='laya'] works, and undo writes back to ORIGINAL layer without scope drift", async () => {
  const h = createV2Harness({ withPresetUndo: true });
  assert.equal(h.undoApi.isInteractive(), true, "CompanionPresetDiffUndo must be interactive in this test");

  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  // Apply rules_only while in "role" mode -> MUST open renderPresetModal() with per-layer summary & badges
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "rules_only" });
  assert.match(h.root.innerHTML, /data-laya-hub-preset-modal/);
  assert.match(h.root.innerHTML, /data-laya-hub-preset-summary/);
  assert.match(h.root.innerHTML, /将更新：全局 \d+ 项 · 角色默认 \d+ 项/);
  assert.match(h.root.innerHTML, /laya-hub-layer-badge is-role/);

  h.root.click("[data-laya-hub-preset-confirm]");
  await drain(16);

  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.passive_cadence_engine, "rules_only");
  assert.match(h.root.innerHTML, /data-preset-undo="laya"/);
  assert.ok(h.focusedSelectors.includes('[data-laya-hub-preset="rules_only"]'), "Focus must return to trigger preset button");

  // Switch scopeWriteMode to "window" BEFORE clicking inline [data-preset-undo="laya"]!
  h.root.click("[data-laya-hub-scope-mode]", { layaHubScopeMode: "window" });
  await drain(12);
  assert.match(h.root.innerHTML, /data-scope-write-mode="window"/);

  const postsBeforeUndo = h.calls.filter(c => c.method === "POST").length;
  h.root.click("[data-preset-undo]", { presetUndo: "laya" });
  await drain(16);

  const undoPosts = h.calls.filter(c => c.method === "POST").slice(postsBeforeUndo);
  const replyUndoPosts = undoPosts.filter(c => c.route.endsWith("/reply/configure"));
  assert.equal(replyUndoPosts.length, 1, "Undo must issue reply/configure");
  assert.equal(replyUndoPosts[0].body.layer, "role", "Undo MUST write back to original 'role' layer, NEVER drift into 'window'!");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.passive_cadence_engine, "auto_jev");

  h.hub.unmount();
});

test("Bug 2: dsh_completion reflects real host-options dsh_tasks.enabled (no false green when disabled or unknown)", async () => {
  const hOff = createV2Harness({ dshEnabled: false });
  hOff.hub.mount(hOff.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  const dshOff = hOff.root.innerHTML.match(/data-laya-auto-gate="dsh_completion"[\s\S]*?<\/div>\s*<\/div>/);
  assert.ok(dshOff && /is-parent_off/.test(dshOff[0]) && /DSH 桥接未开/.test(dshOff[0]), "Disabled DSH must NOT show green");
  hOff.hub.unmount();

  const hOn = createV2Harness({ dshEnabled: true });
  hOn.hub.mount(hOn.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  const dshOn = hOn.root.innerHTML.match(/data-laya-auto-gate="dsh_completion"[\s\S]*?<\/div>\s*<\/div>/);
  assert.ok(dshOn && /is-active/.test(dshOn[0]) && /随 DSH 联动/.test(dshOn[0]), "Enabled DSH must show active green");
  hOn.hub.unmount();

  const hLegacy = createV2Harness({ dshEnabled: null });
  hLegacy.hub.mount(hLegacy.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  const dshUnknown = hLegacy.root.innerHTML.match(/data-laya-auto-gate="dsh_completion"[\s\S]*?<\/div>\s*<\/div>/);
  assert.ok(dshUnknown && /is-unknown/.test(dshUnknown[0]), "Legacy backend without dsh_tasks must show unknown, never false green");
  hLegacy.hub.unmount();
});

test("Bug 4: picker_mode canonicalizes to auto_jev across presets & preset-diff-undo dictionary translates all 5 modes", async () => {
  const h = createV2Harness({ withPresetUndo: true });
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  assert.match(h.root.innerHTML, /data-laya-preset="auto_laya"/, "Default auto_jev on 4-mode backend must match auto_laya (not custom)");

  for (const mode of ["auto_jev", "laya_only", "hybrid", "embedding", "static"]) {
    const label = h.undoApi.formatHumanValue("qq_pre_reply_reaction.picker_mode", mode);
    assert.ok(!/^[a-z_]+$/.test(label) && label !== "自定义项", `picker_mode "${mode}" must translate to Chinese, got "${label}"`);
  }
  h.hub.unmount();
});

test("Bug 5: role mode detects shadowed window overrides with one-click reset AND mount() reloads on Group A -> Group B targetId change", async () => {
  const h = createV2Harness({
    scopeKind: "group",
    targetId: "group-A",
    windowOverrideFields: ["passive_cadence_engine", "group_talk_value"],
  });
  h.hub.mount(h.root, { scopeKind: "group", targetId: "group-A", harassmentApi: "" });
  await drain();

  // Window reply MUST be fetched even in default role mode!
  assert.ok(h.calls.some(c => c.key === "targets/group-A/roles/r1/reply?layer=window"));
  assert.match(h.root.innerHTML, /data-laya-hub-shadow-banner/);
  assert.match(h.root.innerHTML, /data-laya-hub-shadowed="passive_cadence_engine"/);
  assert.match(h.root.innerHTML, /data-laya-hub-reset-field="passive_cadence_engine"/);

  // One-click reset calls /reply/reset-window cleanly
  h.root.click("[data-laya-hub-reset-field]", { layaHubResetField: "passive_cadence_engine" });
  await drain(12);
  const resetCall = h.calls.find(c => c.method === "POST" && c.route.endsWith("/reply/reset-window"));
  assert.ok(resetCall, "One-click reset must POST /reply/reset-window");
  assert.deepEqual(resetCall.body.fields, ["passive_cadence_engine"]);
  assert.doesNotMatch(h.root.innerHTML, /data-laya-hub-shadowed="passive_cadence_engine"/);

  // Switch Group A -> Group B (both scopeKind="group", harassmentApi=""!) -> MUST trigger reload for group-B!
  h.switchTarget("group-B", "group");
  h.hub.mount(h.root, { scopeKind: "group", targetId: "group-B", harassmentApi: "" });
  await drain();
  assert.ok(
    h.calls.some(c => c.method === "GET" && c.route === "targets/group-B/roles/r1/reply"),
    "Group A -> Group B switch must reload Group B's configuration",
  );
  h.hub.unmount();
});

test("Group cadence & sticker controls, 13 pre-existing thresholds, ASMR card, Memory Companion read-only card & search row anchors", async () => {
  const h = createV2Harness({ mcDetected: true, dshEnabled: true });
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  const html = h.root.innerHTML;
  // ASMR linkage card on voice_gate_engine
  assert.match(html, /data-laya-asmr-card="true"/);
  assert.match(html, /ASMR 贴耳轻语：已开启 · 自动感知/);
  // Memory Companion cross-plugin read-only card (all 4 keys)
  assert.match(html, /data-laya-mc-card/);
  assert.match(html, /记忆伴侣（我会牢牢记住你）联动状态/);
  for (const mcKey of [
    "recall_gate.mode",
    "recall_gate.timeout_seconds",
    "memory_capture.write_gate_engine",
    "private_companion_bridge.enable_p5_b1_recall_gate",
  ]) {
    assert.match(html, new RegExp(`data-laya-mc-key="${mcKey.replace(".", "\\.")}"`));
  }
  // 24h pulse translates memory_companion.summary_worthiness_gate & group_view_rhythm & post_reply_sticker
  assert.match(html, /记忆摘要价值筛查（外部记忆插件）/);
  assert.match(html, /群聊自然看群观望节奏/);
  assert.match(html, /回复后极速表情补片护栏/);

  // Save new switches + companion sub-toggle + new advanced thresholds across all buckets
  h.root.click("[data-laya-hub-switch]", { layaHubSwitch: "group_talk_value", layaHubValue: "0.6" });
  h.root.click("[data-laya-hub-switch]", { layaHubSwitch: "group_natural_view_without_laya_enabled", layaHubValue: "true" });
  h.root.click("[data-laya-hub-switch]", { layaHubSwitch: "runtime.post_reply_sticker_enabled", layaHubValue: "true" });
  h.root.click("[data-laya-hub-switch]", { layaHubSwitch: "qq_pre_reply_reaction.semantics_mode", layaHubValue: "emotional_keep" });
  h.root.click("[data-laya-sub-toggle]", { layaSubToggle: "qq_pre_reply_reaction.channel_scope", layaSubNext: "all" });
  h.root.click("[data-laya-hub-switch]", { layaHubSwitch: "poke.context_reply_enabled", layaHubValue: "true" });
  h.root.change("[data-laya-adv-number]", "55", { layaAdvNumber: "followup_confidence_threshold" });
  h.root.change("[data-laya-adv-number]", "22000", { layaAdvNumber: "private_debounce_semantic.maximum_wait_ms" });
  h.root.change("[data-laya-adv-number]", "0.68", { layaAdvNumber: "runtime.post_reply_sticker_min_score" });
  h.root.change("[data-laya-adv-number]", "72", { layaAdvNumber: "proactive_persona_judge_threshold" });
  h.root.change("[data-laya-adv-number]", "0.85", { layaAdvNumber: "group_nsfw_image_review_min_confidence" });
  h.root.change("[data-laya-adv-number]", "12.5", { layaAdvNumber: "group_nsfw_image_review_timeout_seconds" });

  h.root.click("[data-laya-hub-save]");
  await drain(18);

  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.group_talk_value, 0.6);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.group_natural_view_without_laya_enabled, true);
  assert.equal(h.stateStore["host-options"].laya_runtime.post_reply_sticker_enabled, true);
  assert.equal(h.stateStore["host-options"].laya_runtime.semantic_debounce_maximum_wait_ms, 22000);
  assert.equal(h.stateStore["host-options"].laya_runtime.post_reply_sticker_min_score, 0.68);
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.semantics_mode, "emotional_keep");
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.channel_scope, "all");
  assert.equal(h.stateStore["host-options"].poke.context_reply_enabled, true);
  assert.equal(h.stateStore["targets/t1/roles/r1/model/laya"].followup_confidence_threshold, 55);
  assert.equal(h.stateStore["config?sections=proactive.contact"].sections["proactive.contact"].settings.proactive_persona_judge_threshold, 72);
  assert.equal(h.stateStore["targets/t1/roles/r1/config?sections=qzone,group_participation,image_review"].sections.image_review.settings.group_nsfw_image_review_min_confidence, 0.85);
  assert.equal(h.stateStore["targets/t1/roles/r1/config?sections=qzone,group_participation,image_review"].sections.image_review.settings.group_nsfw_image_review_timeout_seconds, 12.5);

  // Search entries have row-anchored data-search-key selectors for every active switch
  const entries = h.hub.searchEntries();
  const byField = new Map(entries.map(e => [e.field, e]));
  for (const spec of h.hub._helpers.ALL_SWITCHES) {
    if (spec.id === "multimodal_gate_engine") continue;
    const entry = byField.get(spec.id);
    assert.ok(entry, `searchEntries() must include switch "${spec.id}"`);
    assert.ok(entry.location.selector.includes(`data-search-key="${spec.id}"`), `search entry "${spec.id}" must target data-search-key`);
  }
  assert.ok(byField.has("memory_companion_laya"), "searchEntries() must include memory_companion_laya");
  h.hub.unmount();
});

test("Playwright Layout Hygiene: Voxel PiP auto-compacts on Laya Control Center and has STRICTLY 0 px² overlap with preset cards & dirty bar at 1280×720, 1366×768, 1440×900, and 375×812", async () => {
  let chromium;
  try { ({ chromium } = require("playwright")); } catch (_) {}
  if (!chromium) return;

  const h = createV2Harness({ mcDetected: true, dshEnabled: true });
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  // Trigger a dirty edit so the sticky dirty bar is ALSO rendered and visible
  h.root.click("[data-laya-hub-switch]", { layaHubSwitch: "group_talk_value", layaHubValue: "0.6" });
  await drain();

  const indexHtml = readPage("index.html");
  const stageMatch = indexHtml.match(/<section class="stage-region"[\s\S]*?<\/section>/);
  assert.ok(stageMatch, "index.html must contain .stage-region markup");
  const css = ["tokens.css", "styles.css", "shell.css", "laya-control-center.css"].map(readPage).join("\n");
  const roleCardJs = readPage("role-card.js");

  const pageHtml = `<!doctype html><html data-theme="courtyard" data-density="standard" data-theme-ready data-room-ready>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>${css}</style></head>
<body>
<div id="homeShell" data-away="true">
  <nav class="rail" aria-label="插件导航">导航</nav>
  <div class="shell-body">
    ${stageMatch[0]}
    <section class="shell-panel" id="shellPanel">
      <div class="shell-panel-body">${h.root.innerHTML}</div>
    </section>
  </div>
</div>
<script>
window.CompanionShell = { section: "decision", onChange() {} };
window.CompanionProduct = {
  identity: () => ({ installation_id: "inst-v2" }),
  role: () => ({ role_id: "r1", role_name: "测试角色" }),
  roleTarget: () => ({ bot_id: "b1", account_name: "主号", scope_kind: "private" }),
  roleChoices: () => [],
  roleChoiceKey: () => "b1:r1",
  roleLabel: r => r.role_name || "测试角色",
  accountLabel: () => "主号",
  browserPreferences: () => ({}),
  browserPreferencesIdentity: () => "inst-v2",
  browserPreferencesNotice: () => "",
  saveBrowserPreferences: async () => true,
};
${roleCardJs}
</script>
</body></html>`;

  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
    args: ["--disable-dev-shm-usage"],
  });
  try {
    for (const vp of [
      { width: 1280, height: 720 },
      { width: 1366, height: 768 },
      { width: 1440, height: 900 },
      { width: 375, height: 812 },
    ]) {
      const context = await browser.newContext({ viewport: vp });
      const page = await context.newPage();
      await page.setContent(pageHtml);
      await page.waitForTimeout(60);
      const metrics = await page.evaluate(isMobile => {
        const overlapArea = (a, b) => {
          const x = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
          const y = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
          return Math.round(x * y);
        };
        const stage = document.querySelector(".stage-region");
        const stageRect = stage.getBoundingClientRect();
        const presetOverlap = Array.from(document.querySelectorAll(".laya-hub-preset"))
          .reduce((sum, card) => sum + overlapArea(stageRect, card.getBoundingClientRect()), 0);
        const dirtyBar = document.querySelector("[data-laya-hub-dirty-bar]");
        const dirtyRect = dirtyBar.getBoundingClientRect();
        const dirtyOverlap = overlapArea(stageRect, dirtyRect);
        const dirtyZ = Number(getComputedStyle(dirtyBar).zIndex);
        const stageZ = Number(getComputedStyle(stage).zIndex);
        const docOverflow = document.documentElement.scrollWidth > window.innerWidth + 1;
        return {
          isMobile,
          collapsed: stage.dataset.roleCardCollapsed,
          presetOverlap,
          dirtyOverlap,
          dirtyZ,
          stageZ,
          docOverflow,
        };
      }, vp.width <= 760);

      assert.equal(metrics.docOverflow, false, `${vp.width}x${vp.height} must have zero horizontal overflow`);
      assert.equal(metrics.collapsed, "true", `${vp.width}x${vp.height} Laya Control Center must auto-compact PiP`);
      assert.equal(metrics.presetOverlap, 0, `${vp.width}x${vp.height} PiP vs preset cards overlap must be strictly 0 px²`);
      assert.equal(metrics.dirtyOverlap, 0, `${vp.width}x${vp.height} PiP vs dirty bar overlap must be strictly 0 px²`);
      assert.ok(metrics.dirtyZ > metrics.stageZ, `${vp.width}x${vp.height} dirty bar z-index (${metrics.dirtyZ}) must exceed PiP (${metrics.stageZ})`);
      await context.close();
    }
  } finally {
    await browser.close();
    h.hub.unmount();
  }
});
