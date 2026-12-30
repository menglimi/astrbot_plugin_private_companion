"use strict";

/**
 * Dual-Zone Laya UI Comprehensive Verification Suite
 * Covers:
 *  1. Zero duplicate switch IDs (4 copy-pasted group rows eliminated) + all newly absorbed switches/controls
 *  2. judge_enabled search selector accuracy + 100% search metadata coverage (incl. 7 fallback/custom_headers)
 *  3. Dual-Zone SSOT: zero overlap between models-page.js (Engine Room) and laya-control-center.js (Control Tower)
 *  4. Real Headless Chromium E2E:
 *     - Zero-flicker in-place DOM patching (0 full root wipes, SVG & focus preserved across clicks/modal/sandbox/discard)
 *     - Bidirectional direct jump + return breadcrumb + auto-open <details> + highlight
 *     - All 6 cottage themes WCAG AA (>= 4.5:1) contrast
 *     - Desktop 1440x900 & Mobile 390x844 / 360x800: 0px horizontal overflow & >= 44px touch targets
 */

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const vm = require("node:vm");

let chromium = null;
try {
  ({ chromium } = require("playwright"));
} catch {
  chromium = null;
}

const REPO_ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(REPO_ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const TOKEN = "d".repeat(64);
const flush = () => new Promise(resolve => setImmediate(resolve));

function createDualZoneVmHarness() {
  const registered = new Map();
  const stateStore = {
    "targets/t1/roles/r1/model/laya": {
      enabled: true,
      mode: "gemini_decision",
      request_format: "native",
      endpoint: "https://generativelanguage.googleapis.com/v1beta/decisions",
      endpoint_configured: true,
      api_key_set: true,
      remote_model: "gemini-decision-1",
      default_model: "gemini-decision-1",
      capability_tier: "gemini_decision",
      timeout_seconds: 18,
      lane_isolation_enabled: true,
      foreground_max_concurrency: 8,
      background_max_concurrency: 2,
      multimodal_image_enabled: true,
      supports_multimodal: true,
      max_retries: 1,
      breaker_failure_threshold: 4,
      breaker_cooldown_seconds: 20,
      max_questions_per_request: 0,
      max_batch_tokens: 0,
      fallback_mode: "remote",
      fallback_endpoint: "https://backup.example.test/v1/systemone",
      fallback_remote_model: "jev-latest",
      fallback_api_key_set: false,
      custom_headers: { "X-Env": "prod" },
      turn_intent_bundle_enabled: true,
      followup_confidence_threshold: 50,
      decision_private_context_messages: 0,
      decision_group_context_messages: 24,
      decision_debounce_context_messages: 0,
      decision_proactive_context_messages: 0,
      decision_background_context_messages: 0,
      decision_fields: {
        turn_state: true,
        action: true,
        reply_intent: true,
        reply_style: true,
        reply_form: true,
        segment_mode: true,
        tool_need: false,
      },
      onnx_available: false,
      breaker: { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0 },
      memory_companion_laya: {
        detected: true,
        recall_gate_mode: "auto",
        recall_gate_timeout_seconds: 1.2,
        write_gate_engine: "auto_jev",
        write_gate_async_timeout_seconds: 4.5,
        enable_p5_b1_recall_gate: true,
        enable_p5_b1_bridge_gate: false,
        summary_worthiness_gate_enabled: true,
        temporal_llm_fallback_enabled: true,
        temporal_llm_provider_id: "fast-temporal-llm",
        first_person_verifier_timeout_seconds: 28.0,
      },
      ecosystem_laya: {
        map_companion: { detected: true, scene_auto_decision_gate: "auto_jev" },
        video_watch: { detected: true, provider_id: "vw-judge", enabled_scenes: ["comment_gate"] },
        game_companion: { detected: false },
        live_companion: { detected: true, enabled: true, provider_id: "live-judge" },
      },
      revision: "rev-dual-1",
    },
    "targets/t1/roles/r1/model/laya/logs": { events: [], scope: "all", available: true },
    "targets/t1/roles/r1/reply?layer=role": {
      edit_token: TOKEN,
      settings: {
        private_debounce_enabled: true,
        private_debounce_text_enabled: true,
        private_debounce_semantic_mode: "laya",
        private_reply_decision_enabled: true,
        private_reply_decision_min_confidence: 0.72,
        private_reply_decision_wait_seconds: 15,
        private_reply_decision_max_silent_per_hour: 4,
        group_wakeup_enabled: true,
        group_wakeup_semantic_review_enabled: true,
        group_wakeup_question_enabled: true,
        group_wakeup_image_enabled: false,
        group_wakeup_cold_group_enabled: true,
        group_voluntary_silence_enabled: true,
        group_talk_value: 0.35,
        group_natural_view_without_laya_enabled: false,
        group_laya_peer_framing_enabled: true,
        group_eavesdrop_non_recipient_framing_enabled: true,
        group_post_gen_freshness_gate_enabled: true,
        group_interject_style_preset: "tsundere_restrained",
        group_interject_dynamic_decay_enabled: true,
        passive_cadence_enabled: true,
        passive_cadence_engine: "auto_jev",
        voice_gate_engine: "auto_jev",
        sticker_gate_engine: "auto_jev",
        visual_gate_engine: "auto_jev",
        private_closing_guard_enabled: true,
      },
    },
    "targets/t1/roles/r1/reply/harassment": {
      edit_token: TOKEN,
      settings: { enabled: true, judge_enabled: true, judge_threshold: 0.7 },
    },
    "host-options": {
      poke: { enabled: true, poke_decision_engine: "auto_jev", context_reply_enabled: true, super_poke_enabled: true, super_poke_trigger_mode: "hybrid" },
      qq_pre_reply_reaction: {
        enabled: true,
        picker_mode: "auto_jev",
        semantics_mode: "auto",
        clear_after_reply: true,
        channel_scope: "group_only",
        turn_note_enabled: true,
      },
      laya_runtime: {
        post_reply_sticker_enabled: true,
        post_reply_sticker_placement_mode: "after_text",
        post_reply_sticker_context_borrow_enabled: true,
        post_reply_sticker_aesthetic_gate_enabled: true,
        post_reply_sticker_min_score: 0.62,
        post_reply_sticker_probability: 0.55,
        post_reply_sticker_aesthetic_min_alignment: 0.52,
        semantic_debounce_maximum_wait_ms: 15000,
        semantic_debounce_threshold: 0.55,
        semantic_debounce_inference_timeout_ms: 4000,
        semantic_debounce_model_dir: "/opt/onnx/debounce",
      },
      group_banter_fast_path: {
        group_banter_fast_path_enabled: true,
        group_banter_fast_path_thinking_mode: "low",
        group_banter_fast_path_max_turns: 30,
      },
      dsh_tasks: { enabled: true },
      edit_tokens: {
        poke: TOKEN,
        qq_pre_reply_reaction: TOKEN,
        laya_runtime: TOKEN,
        group_banter_fast_path: TOKEN,
      },
    },
    "config?sections=proactive.contact": {
      sections: {
        "proactive.contact": {
          edit_token: TOKEN,
          settings: {
            enabled: true,
            proactive_cadence_engine: "auto_jev",
            enable_llm_proactive_persona_judge: true,
            proactive_persona_judge_threshold: 65,
            proactive_persona_judge_exempt_purposes: "greeting,reminder",
            proactive_persona_judge_cache_minutes: 30,
          },
        },
      },
    },
    "targets/t1/roles/r1/config?sections=qzone,group_participation,image_review": {
      sections: {
        qzone: { edit_token: TOKEN, settings: { enabled: true, qzone_gate_engine: "auto_jev" } },
        group_participation: {
          edit_token: TOKEN,
          settings: {
            enable_group_repeat_follow: true,
            group_repeat_decision_engine: "auto_jev",
            group_repeat_laya_confidence_threshold: 0.6,
            group_repeat_interrupt_cooldown_minutes: 10,
            group_interject_reply_now_threshold: 0.58,
            group_conversation_followup_enabled: true,
            group_conversation_followup_seconds: 90,
            group_conversation_followup_max_turns: 3,
            group_wakeup_debounce_pending_penalty: 65,
          },
        },
        image_review: {
          edit_token: TOKEN,
          settings: {
            enable_group_nsfw_private_fallback: true,
            group_nsfw_image_review_min_confidence: 0.75,
            group_nsfw_image_review_timeout_seconds: 8,
          },
        },
      },
    },
    "targets/t1/roles/r1/config?sections=busy_gate": {
      sections: {
        busy_gate: {
          edit_token: TOKEN,
          settings: { busy_reply_gate_enabled: true },
        },
      },
    },
    "targets/t1/roles/r1/state": {
      role_edit_token: TOKEN,
      settings: { enabled: true, background_gate_engine: "auto_jev" },
    },
  };

  const posts = [];
  const bridge = {
    apiGet: async (route, params) => {
      const qs = params && Object.keys(params).length
        ? `?${Object.entries(params).map(([k, v]) => `${k}=${v}`).join("&")}`
        : "";
      const key = route + qs;
      if (Object.hasOwn(stateStore, key)) return { status: "ok", data: structuredClone(stateStore[key]) };
      if (Object.hasOwn(stateStore, route)) return { status: "ok", data: structuredClone(stateStore[route]) };
      return { status: "ok", data: {} };
    },
    apiPost: async (route, payload) => {
      posts.push({ route, payload: structuredClone(payload) });
      if (route.endsWith("/laya/save")) {
        Object.assign(stateStore["targets/t1/roles/r1/model/laya"], payload.changes || {});
        return { status: "ok", data: structuredClone(stateStore["targets/t1/roles/r1/model/laya"]) };
      }
      if (route.endsWith("/config/configure") && payload.section === "busy_gate") {
        Object.assign(stateStore["targets/t1/roles/r1/config?sections=busy_gate"].sections.busy_gate.settings, payload.changes || {});
        return { status: "ok", data: { status: "ok" } };
      }
      if (route === "host-options/laya_runtime") {
        Object.assign(stateStore["host-options"].laya_runtime, payload.changes || {});
        return { status: "ok", data: { status: "ok" } };
      }
      return { status: "ok", data: { status: "ok" } };
    },
  };

  const windowObj = {
    lucide: { createIcons() {} },
    CompanionToast() {},
    CompanionPageGuards: { register: () => () => {} },
    CompanionSearchRegistry: {
      register(id, fn) { registered.set(id, fn); },
    },
    CompanionProduct: {
      hosted: () => true,
      identity: () => ({ installation_id: "inst-dual", operator_id: "op-1" }),
      bridgeNow: () => bridge,
      bridgeFor: async () => bridge,
      selection: () => ({ target_id: "", role_id: "r1" }),
      target: () => ({ target_id: "t1", scope_kind: "private", participant_id: "*", group_id: "*" }),
      roleTarget: () => ({ target_id: "t1", scope_kind: "private" }),
      targetLabel: () => "全局角色默认",
      role: () => ({
        role_id: "r1",
        model_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/model",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply",
        config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config",
        state_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/state",
      }),
      targets: () => [],
      emitConfigChanged() {},
      invalidateGetCache() {},
    },
  };

  const ctx = vm.createContext({
    window: windowObj,
    globalThis: windowObj,
    AbortController,
    crypto: { randomUUID: () => "dual-uuid-1" },
    CSS: { escape: s => String(s).replace(/["\\]/g, "\\$&") },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    setTimeout,
    clearTimeout,
    console,
    Math, Date, JSON, Object, Array, Map, Set, RegExp, Number, String, Boolean, Promise, URLSearchParams,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;

  vm.runInContext(readPage("workbench-page.js"), ctx, { filename: "workbench-page.js" });
  vm.runInContext(readPage("laya-control-center.js"), ctx, { filename: "laya-control-center.js" });
  vm.runInContext(readPage("models-page.js"), ctx, { filename: "models-page.js" });

  return {
    windowObj,
    hub: windowObj.CompanionLayaControlCenter,
    models: windowObj.CompanionModelsPage,
    registered,
    stateStore,
    posts,
  };
}

test("1. Zero duplicate rows in SWITCH_GROUPS/ALL_SWITCHES + all 14 absorbed business items & busy_gate save", async () => {
  const h = createDualZoneVmHarness();
  const { SWITCH_GROUPS, ALL_SWITCHES, ADVANCED_CONTROLS, COMPANION_SUB_SPECS, TURN_INTENT_SUBSYSTEMS, PRESETS } = h.hub._helpers;

  // Zero duplicate IDs across SWITCH_GROUPS
  const seenSwitchIds = new Set();
  for (const group of SWITCH_GROUPS) {
    for (const sw of group.switches) {
      assert.equal(seenSwitchIds.has(sw.id), false, `Duplicate switch ID in SWITCH_GROUPS: ${sw.id}`);
      seenSwitchIds.add(sw.id);
    }
  }
  // Specifically verify the 4 previously copy-pasted group switches appear ONCE
  for (const id of [
    "group_eavesdrop_non_recipient_framing_enabled",
    "group_post_gen_freshness_gate_enabled",
    "group_interject_style_preset",
    "group_interject_dynamic_decay_enabled",
  ]) {
    assert.equal(ALL_SWITCHES.filter(s => s.id === id).length, 1, `Switch ${id} must exist exactly once`);
  }

  // Zero duplicate IDs in ADVANCED_CONTROLS & TURN_INTENT_SUBSYSTEMS; zero ghost heads (no image_feedback)
  const advIds = ADVANCED_CONTROLS.map(a => a.id);
  assert.equal(new Set(advIds).size, advIds.length, "ADVANCED_CONTROLS must have zero duplicate IDs");
  const subIds = TURN_INTENT_SUBSYSTEMS.map(s => s.id);
  assert.equal(new Set(subIds).size, subIds.length, "TURN_INTENT_SUBSYSTEMS must have zero duplicate IDs");
  assert.equal(subIds.includes("image_feedback"), false, "Ghost intent head image_feedback must not exist in TURN_INTENT_SUBSYSTEMS");
  const bundlePy = fs.readFileSync(path.join(REPO_ROOT, "companion_v2", "decision", "turn_intent_bundle.py"), "utf8");
  const backendHeads = new Set([...bundlePy.matchAll(/"([a-z][a-z0-9_]+)":\s*(?:frozenset|REPLY_)/g)].map(m => m[1]));
  backendHeads.add("action");
  backendHeads.add("reply_now");
  for (const sub of TURN_INTENT_SUBSYSTEMS) {
    for (const head of String(sub.head || "").split("·").map(s => s.trim()).filter(Boolean)) {
      assert.ok(backendHeads.has(head), `TURN_INTENT_SUBSYSTEMS head "${head}" (${sub.id}) must exist in real backend contract`);
    }
  }
  const exemptSpec = ADVANCED_CONTROLS.find(a => a.id === "proactive_persona_judge_exempt_purposes");
  assert.doesNotMatch(exemptSpec.placeholder, /\bmorning\b/, "proactive_persona_judge_exempt_purposes placeholder must not suggest invalid key morning");
  assert.match(exemptSpec.placeholder, /\bgreeting\b/, "proactive_persona_judge_exempt_purposes placeholder must use valid key greeting");

  // All real absorbed business switches exist and are declared in ALL 3 PRESETS; zero ghost fields
  for (const id of [
    "group_voluntary_silence_enabled",
    "group_repeat_decision_engine",
    "enable_llm_proactive_persona_judge",
    "busy_reply_gate_enabled",
  ]) {
    assert.ok(seenSwitchIds.has(id), `Absorbed switch missing: ${id}`);
    for (const preset of PRESETS) {
      assert.ok(Object.hasOwn(preset.targets, id), `Preset ${preset.id} missing target for ${id}`);
    }
  }
  for (const ghostId of ["afterglow_jev_enabled", "laya_prescreen_soft_only"]) {
    assert.equal(seenSwitchIds.has(ghostId), false, `Ghost backend field must not exist in SWITCH_GROUPS: ${ghostId}`);
    for (const preset of PRESETS) {
      assert.equal(Object.hasOwn(preset.targets, ghostId), false, `Ghost field must not exist in preset ${preset.id}: ${ghostId}`);
    }
  }
  const busySpec = ALL_SWITCHES.find(s => s.id === "busy_reply_gate_enabled");
  assert.equal(busySpec.jump.tab, "contact", "busy_reply_gate_enabled must jump to contact tab");
  assert.equal(busySpec.jump.contactView, "gates", "busy_reply_gate_enabled must jump to contactView=gates");
  const banterTurnsSpec = ADVANCED_CONTROLS.find(a => a.id === "runtime.group_banter_fast_path_max_turns");
  assert.equal(banterTurnsSpec.step, 1, "group_banter_fast_path_max_turns step must match backend (1)");
  const followupSecSpec = ADVANCED_CONTROLS.find(a => a.id === "group_conversation_followup_seconds");
  assert.equal(followupSecSpec.min, 15, "group_conversation_followup_seconds min must match reply_settings.py (15)");
  assert.equal(followupSecSpec.max, 1800, "group_conversation_followup_seconds max must match reply_settings.py (1800)");
  const pendingPenaltySpec = ADVANCED_CONTROLS.find(a => a.id === "group_wakeup_debounce_pending_penalty");
  assert.equal(pendingPenaltySpec.defaultValue, 65, "group_wakeup_debounce_pending_penalty defaultValue must match reply_settings.py (65)");

  // Ghost image review toggle must be absent; enable_group_nsfw_private_fallback is the master toggle
  assert.equal(Object.hasOwn(COMPANION_SUB_SPECS, "group_nsfw_image_review_enabled"), false, "Ghost group_nsfw_image_review_enabled must not exist in COMPANION_SUB_SPECS");
  assert.equal(COMPANION_SUB_SPECS.enable_group_nsfw_private_fallback.title, "启用群聊成图审核");
  assert.equal(
    h.hub._helpers.isProcessingAckSemantics(
      { hostOptions: { qq_pre_reply_reaction: { enabled: true, semantics_mode: "auto" } } },
      { "qq_pre_reply_reaction.semantics_mode": "processing_ack" }
    ),
    true,
    "isProcessingAckSemantics must read pending draft semantics_mode"
  );
  assert.equal(
    h.hub._helpers.isProcessingAckSemantics(
      { hostOptions: { qq_pre_reply_reaction: { enabled: true, semantics_mode: "processing_ack" } } },
      { "qq_pre_reply_reaction.enabled": false }
    ),
    false,
    "isProcessingAckSemantics must respect draft disabling qq_pre_reply_reaction.enabled"
  );

  // Newly absorbed companion sub-toggles & business advanced controls
  for (const id of [
    "group_wakeup_question_enabled",
    "group_wakeup_image_enabled",
    "group_wakeup_cold_group_enabled",
    "enable_group_nsfw_private_fallback",
  ]) {
    assert.ok(Object.hasOwn(COMPANION_SUB_SPECS, id), `Absorbed companion sub-spec missing: ${id}`);
  }
  for (const id of [
    "runtime.group_banter_fast_path_max_turns",
    "proactive_persona_judge_exempt_purposes",
    "proactive_persona_judge_cache_minutes",
  ]) {
    assert.ok(advIds.includes(id), `Absorbed advanced control missing: ${id}`);
  }

  // Mount hub and verify rendered DOM + busy_gate save
  const handlers = {};
  const root = {
    innerHTML: "",
    addEventListener(t, fn) { handlers[t] = fn; },
    removeEventListener(t) { delete handlers[t]; },
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  h.hub.mount(root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  for (let i = 0; i < 8; i += 1) await flush();

  // Verify the 4 previously duplicated rows render ONCE each in HTML
  for (const id of [
    "group_eavesdrop_non_recipient_framing_enabled",
    "group_post_gen_freshness_gate_enabled",
    "group_interject_style_preset",
    "group_interject_dynamic_decay_enabled",
  ]) {
    const matches = root.innerHTML.match(new RegExp(`data-laya-hub-row="${id}"`, "g")) || [];
    assert.equal(matches.length, 1, `Row ${id} must render exactly once in HTML`);
  }
  // Verify MC 10th field & live_companion eco card render
  assert.match(root.innerHTML, /data-laya-mc-key="retrieval\.temporal_llm_provider_id"/);
  assert.match(root.innerHTML, /fast-temporal-llm/);
  assert.match(root.innerHTML, /data-laya-eco-plugin="live_companion"/);
  // Verify data-search-key on companion sub-toggles & unprefixed data-laya-adv-field compatibility
  for (const key of [
    "qq_pre_reply_reaction.channel_scope",
    "qq_pre_reply_reaction.turn_note_enabled",
    "group_wakeup_question_enabled",
    "group_wakeup_image_enabled",
    "group_wakeup_cold_group_enabled",
    "enable_group_nsfw_private_fallback",
  ]) {
    assert.match(root.innerHTML, new RegExp(`data-search-key="${key.replace(".", "\\.")}"`));
  }
  assert.match(root.innerHTML, /data-laya-adv-field="judge_threshold"/, "Unprefixed alias data-laya-adv-field must exist for search-engine.js:3792");
  assert.match(root.innerHTML, /data-laya-adv-field="group_interject_reply_now_threshold"/, "group_interject_reply_now_threshold must render in advanced drawer");
  assert.doesNotMatch(root.innerHTML, /group_nsfw_image_review_enabled/, "Ghost group_nsfw_image_review_enabled must not render in Hub DOM");
  assert.doesNotMatch(root.innerHTML, /私聊转投/, "Misleading 私聊转投 copy must not appear on image_review_gate master toggle");

  // Client-side validation rejects invalid proactive_persona_judge_exempt_purposes key ("morning") before POST
  const postsBeforeInvalid = h.posts.length;
  handlers.change({
    target: {
      value: "morning,reminder",
      closest: s => (s === "[data-laya-adv-text]" ? { value: "morning,reminder", dataset: { layaAdvText: "proactive_persona_judge_exempt_purposes" } } : null),
    },
  });
  handlers.click({ target: { closest: s => (s === "[data-laya-hub-save]" ? {} : null) } });
  for (let i = 0; i < 6; i += 1) await flush();
  assert.equal(h.posts.length, postsBeforeInvalid, "Invalid proactive exempt purpose 'morning' must be rejected client-side before POST");
  assert.match(root.innerHTML, /未知契机键/, "Invalid exempt purpose must display localized validation guidance");
  handlers.click({ target: { closest: s => (s === "[data-laya-hub-discard]" ? {} : null) } });

  // Toggle busy_reply_gate_enabled and save -> posts to busy_gate section
  handlers.click({
    target: {
      closest: s => (s === "[data-laya-hub-switch]" ? { dataset: { layaHubSwitch: "busy_reply_gate_enabled", layaHubValue: "false" } } : null),
    },
  });
  handlers.click({
    target: { closest: s => (s === "[data-laya-hub-save]" ? {} : null) },
  });
  for (let i = 0; i < 12; i += 1) await flush();
  const busyPost = h.posts.find(p => p.route.endsWith("/config/configure") && p.payload.section === "busy_gate");
  assert.ok(busyPost, "busy_reply_gate_enabled must save to busy_gate config section");
  assert.equal(busyPost.payload.changes.busy_reply_gate_enabled, false);
  h.hub.unmount();
});

test("2. judge_enabled search selector bug fixed + 100% Laya & Engine-Room search metadata with zero duplicates", () => {
  const h = createDualZoneVmHarness();
  const hubEntries = h.hub.searchEntries();
  const modelEntries = h.registered.get("module.models")();

  // Zero (group, field) duplicates across both modules
  const seen = new Set();
  for (const entry of [...hubEntries, ...modelEntries]) {
    const key = `${entry.group}|${entry.field}`;
    assert.equal(seen.has(key), false, `Duplicate search entry: ${key}`);
    seen.add(key);
  }

  // judge_enabled selector MUST target judge_enabled (NEVER group_repeat_decision_engine!)
  const judgeEntries = [
    ...hubEntries.filter(e => e.field === "judge_enabled"),
    ...h.hub.guardSearchEntries().filter(e => e.field === "judge_enabled"),
  ];
  assert.ok(judgeEntries.length >= 2);
  for (const je of judgeEntries) {
    assert.match(je.location.selector, /data-search-key="judge_enabled"/);
    assert.match(je.location.selector, /data-laya-hub-row="judge_enabled"/);
    assert.doesNotMatch(je.location.selector, /group_repeat_decision_engine/);
  }

  // All 7 previously unsearchable Laya engine-room fields + resilience + ONNX + related providers registered
  const modelFields = new Set(modelEntries.map(e => e.field));
  for (const field of [
    "laya.fallback_mode",
    "laya.fallback_astrbot_provider_id",
    "laya.fallback_endpoint",
    "laya.fallback_api_key",
    "laya.fallback_remote_model",
    "laya.custom_headers",
    "laya.multimodal_image_enabled",
    "laya.breaker_failure_threshold",
    "laya.breaker_cooldown_seconds",
    "laya.max_retries",
    "laya.background_max_concurrency",
    "laya.local_onnx_model_dir",
    "laya.related_judgment_providers",
  ]) {
    assert.ok(modelFields.has(field), `models-page must register search entry for ${field}`);
  }
});

test("3. Dual-Zone SSOT: zero editable field overlap between Laya Control Center and Laya 判断 (Engine Room) + dynamic 22 heads", async () => {
  const h = createDualZoneVmHarness();
  const hubRoot = {
    innerHTML: "",
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  h.hub.mount(hubRoot, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  for (let i = 0; i < 8; i += 1) await flush();

  // Control Center MUST NOT have editable inputs for the 10 engine-room infra fields or ONNX model_dir
  for (const infraKey of [
    "laya.timeout_seconds",
    "laya.lane_isolation_enabled",
    "laya.foreground_max_concurrency",
    "laya.background_max_concurrency",
    "laya.multimodal_image_enabled",
    "laya.max_retries",
    "laya.breaker_failure_threshold",
    "laya.breaker_cooldown_seconds",
    "laya.max_questions_per_request",
    "laya.max_batch_tokens",
    "private_debounce_semantic.model_dir",
  ]) {
    assert.doesNotMatch(hubRoot.innerHTML, new RegExp(`data-laya-adv-(?:number|bool|text|range)="${infraKey.replace(".", "\\.")}"`));
  }
  assert.match(hubRoot.innerHTML, /data-laya-engine-summary/);
  assert.match(hubRoot.innerHTML, /data-laya-onnx-dir-summary="true"/);

  // Engine Room (models-page.js) MUST NOT have editable inputs for business switches/context/7-dim
  const modelsRoot = {
    isConnected: true,
    innerHTML: "",
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  h.models.mount(modelsRoot, { initialTab: "laya" });
  for (let i = 0; i < 10; i += 1) await flush();

  assert.match(modelsRoot.innerHTML, /Laya 判断（引擎机房）/);
  assert.match(modelsRoot.innerHTML, /覆盖全部 22 个语义判断维度/);
  assert.doesNotMatch(modelsRoot.innerHTML, /覆盖全部 17 个语义判断维度/);
  assert.match(modelsRoot.innerHTML, /data-laya-business-handoff/);
  assert.match(modelsRoot.innerHTML, /data-collapsible-id="laya-local-onnx-models"/);
  assert.match(modelsRoot.innerHTML, /data-laya-onnx-dir/);
  assert.match(modelsRoot.innerHTML, /data-laya-related-providers/);
  assert.match(modelsRoot.innerHTML, /data-laya-eco-topology/);
  assert.match(modelsRoot.innerHTML, /fast-temporal-llm/);

  for (const bizField of [
    "followup_confidence_threshold",
    "turn_intent_bundle_enabled",
    "decision_private_context_messages",
    "decision_group_context_messages",
    "decision_debounce_context_messages",
    "decision_proactive_context_messages",
    "decision_background_context_messages",
  ]) {
    assert.doesNotMatch(modelsRoot.innerHTML, new RegExp(`data-laya-field="${bizField}"`), `Engine Room must not duplicate editable input for ${bizField}`);
  }
  assert.doesNotMatch(modelsRoot.innerHTML, /<input[^>]+data-laya-decision=/, "Engine Room must not duplicate editable 7-dim checkboxes");

  // Compliance: zero hardcoded colors in both CSS files & zero localStorage in laya-control-center.js
  for (const cssFile of ["laya-control-center.css", "models-page.css"]) {
    const css = readPage(cssFile);
    assert.doesNotMatch(css, /var\(--font-mono\)/, `${cssFile} must not use var(--font-mono)`);
    assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/, `${cssFile} must not contain hardcoded hex colors`);
    assert.doesNotMatch(css, /\brgba?\s*\(/i, `${cssFile} must not contain hardcoded rgb/rgba colors`);
    assert.doesNotMatch(css, /\bhsla?\s*\(/i, `${cssFile} must not contain hardcoded hsl/hsla colors`);
  }
  assert.doesNotMatch(readPage("laya-control-center.js"), /\blocalStorage\b/, "laya-control-center.js must not reference localStorage");

  h.hub.unmount();
  h.models.unmount();
});

async function startDualZoneFixtureServer() {
  const layaState = {
    enabled: true,
    mode: "gemini_decision",
    request_format: "native",
    endpoint: "https://generativelanguage.googleapis.com/v1beta/decisions",
    endpoint_configured: true,
    api_key_set: true,
    remote_model: "gemini-decision-2",
    default_model: "gemini-decision-1",
    capability_tier: "gemini_decision",
    timeout_seconds: 18,
    lane_isolation_enabled: true,
    foreground_max_concurrency: 8,
    background_max_concurrency: 2,
    multimodal_image_enabled: true,
    supports_multimodal: true,
    max_retries: 1,
    breaker_failure_threshold: 3,
    breaker_cooldown_seconds: 15,
    max_questions_per_request: 0,
    max_batch_tokens: 0,
    fallback_mode: "remote",
    fallback_endpoint: "https://backup.example.test/v1/systemone",
    fallback_remote_model: "jev-latest",
    fallback_api_key_set: false,
    custom_headers: {},
    turn_intent_bundle_enabled: true,
    followup_confidence_threshold: 45,
    decision_private_context_messages: 0,
    decision_group_context_messages: 24,
    decision_debounce_context_messages: 0,
    decision_proactive_context_messages: 0,
    decision_background_context_messages: 0,
    decision_fields: {
      turn_state: true, action: true, reply_intent: true,
      reply_style: true, reply_form: true, segment_mode: true, tool_need: true,
    },
    onnx_available: false,
    breaker: { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0 },
    health_24h: {
      window_hours: 24, total_calls: 42, ok_calls: 41, error_rate: 0.02, p50_ms: 95, p95_ms: 210,
      top_modules: [{ source: "group_wakeup_review", share: 0.55, count: 23 }],
    },
    memory_companion_laya: {
      detected: true, recall_gate_mode: "auto", recall_gate_timeout_seconds: 1.2,
      write_gate_engine: "auto_jev", write_gate_async_timeout_seconds: 4.5,
      enable_p5_b1_recall_gate: true, enable_p5_b1_bridge_gate: false,
      summary_worthiness_gate_enabled: true, temporal_llm_fallback_enabled: true,
      temporal_llm_provider_id: "fast-temporal", first_person_verifier_timeout_seconds: 28,
    },
    ecosystem_laya: { map_companion: { detected: true, scene_auto_decision_gate: "auto_jev" } },
    intent_bundle_manifest: {
      core_heads: ["turn_state", "action", "reply_intent", "reply_style"],
      conditional_heads: Array.from({ length: 21 }, (_, idx) => `cond_head_${idx + 1}`),
      head_count: 25,
    },
    revision: "rev-e2e-1",
  };
  const hostOpts = {
    poke: { enabled: true, poke_decision_engine: "auto_jev", context_reply_enabled: true, super_poke_enabled: true, super_poke_trigger_mode: "hybrid" },
    qq_pre_reply_reaction: { enabled: true, picker_mode: "auto_jev", semantics_mode: "auto", clear_after_reply: true, channel_scope: "group_only", turn_note_enabled: true },
    laya_runtime: {
      post_reply_sticker_enabled: true, post_reply_sticker_placement_mode: "after_text",
      post_reply_sticker_context_borrow_enabled: true, post_reply_sticker_aesthetic_gate_enabled: true,
      post_reply_sticker_min_score: 0.62, post_reply_sticker_probability: 0.5, post_reply_sticker_aesthetic_min_alignment: 0.5,
      semantic_debounce_maximum_wait_ms: 15000, semantic_debounce_threshold: 0.55,
      semantic_debounce_inference_timeout_ms: 4000, semantic_debounce_model_dir: "/opt/models/onnx",
    },
    group_banter_fast_path: { group_banter_fast_path_enabled: true, group_banter_fast_path_thinking_mode: "low", group_banter_fast_path_max_turns: 30 },
    dsh_tasks: { enabled: true },
    edit_tokens: { poke: TOKEN, qq_pre_reply_reaction: TOKEN, laya_runtime: TOKEN, group_banter_fast_path: TOKEN },
  };
  const makeTaskFields = provider => ({
    provider: { value: provider, inherited_value: provider, source: "role", inherited_source: "installation", explicit: true },
    fallback: { value: "", inherited_value: "", source: "default", inherited_source: "default", explicit: false },
    prompt: { value: "", inherited_value: "", source: "default", inherited_source: "default", explicit: false },
    max_output_tokens: { value: 4096, inherited_value: 4096, source: "role", inherited_source: "installation", explicit: false },
    timeout_seconds: { value: 60, inherited_value: 60, source: "default", inherited_source: "default", explicit: false },
    replacement_rules: { value: "[]", inherited_value: "[]", source: "default", inherited_source: "default", explicit: false },
    fallback_on_refusal: { value: false, inherited_value: false, source: "default", inherited_source: "default", explicit: false },
    refusal_terms: { value: "", inherited_value: "", source: "default", inherited_source: "default", explicit: false },
    replacement_scope: { value: "all", inherited_value: "all", source: "default", inherited_source: "default", explicit: false },
  });
  const fnModelStatus = {
    scope_kind: "private",
    role_id: "r1",
    host_state: "running",
    providers: [
      { id: "prov-main", name: "Main LLM", model: "gpt-main", capabilities: ["text"], max_output_tokens: 8192 },
      { id: "prov-vision", name: "Vision LLM", model: "gpt-vision", capabilities: ["text", "image"], max_output_tokens: 8192 },
    ],
    global_defaults: {
      provider_id: "prov-main",
      fallback_provider_id: "",
      background_reasoning_policy: "inherit",
      background_streaming_policy: "inherit",
      background_temperature_locked: true,
    },
    tasks: [
      { kind: "conversation.reply", lane: "foreground", capabilities: ["text"], edit_token: TOKEN, application_state: "applied", fields: makeTaskFields("prov-main") },
      { kind: "proactive.judge", lane: "background", capabilities: ["text"], edit_token: TOKEN, application_state: "applied", fields: makeTaskFields("prov-main") },
      { kind: "conversation.image_review", lane: "background", capabilities: ["text", "image"], edit_token: TOKEN, application_state: "applied", fields: makeTaskFields("prov-vision") },
      { kind: "role.state.maintain", lane: "background", capabilities: ["text"], edit_token: TOKEN, application_state: "applied", fields: makeTaskFields("prov-main") },
    ],
  };
  const groupRepeatConfig = {
    edit_token: TOKEN,
    settings: {
      group_repeat_interrupt_provider_id: "prov-main",
      group_repeat_interrupt_thinking_effort: "low",
    },
  };

  const rpcDelays = { hostOptionsMs: 0, layaMs: 0, layaPostMs: 0, groupRepeatMs: 0, replyGetMs: 0, replyPostMs: 0 };
  const rpcControls = {
    gateHostOptions: false, hostOptionsWaiters: [], hostOptionsGetCount: 0,
    gateOnnxPost: false, onnxPostWaiters: [],
    gateBreakerReset: false, breakerResetWaiters: [],
    totalGetCount: 0,
    onnxPostTokens: [], onnxPostReturnToken: "",
  };
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, "http://127.0.0.1");
    if (url.pathname === "/harness") {
      res.setHeader("Content-Type", "text/html; charset=utf-8");
      res.end(`<!doctype html><html lang="zh-CN" data-theme="courtyard" data-theme-ready="1" data-room-ready="1"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <link rel="stylesheet" href="/asset/tokens.css">
        <link rel="stylesheet" href="/asset/styles.css">
        <link rel="stylesheet" href="/asset/models-page.css">
        <link rel="stylesheet" href="/asset/laya-control-center.css">
        <style>body{margin:0;padding:12px;background:var(--t-canvas);color:var(--t-text);font-family:var(--font-sans,system-ui,sans-serif)}[data-view-panel][hidden]{display:none}</style>
      </head><body>
        <main id="dualHarness">
          <nav id="shellNav"><button type="button" data-shell-section="appearance">外观与设置</button></nav>
          <section data-view-panel="hub"><div id="layaControlCenter" class="laya-hub-host"></div></section>
          <section data-view-panel="models" hidden><div id="modelWorkspace"></div></section>
          <dialog id="confirmationDialog" class="dialog" style="padding:16px">
            <div class="dialog-panel">
              <h2 id="confirmationTitle"></h2>
              <p id="confirmationMessage"></p>
              <div id="confirmationDetails" hidden></div>
              <p id="confirmationStatus" hidden></p>
              <div class="dialog-actions">
                <button type="button" id="confirmationCancel">留在此页</button>
                <button type="button" id="confirmationAccept">放弃改动并离开</button>
                <button type="button" id="confirmationSave">保存并切换</button>
              </div>
            </div>
          </dialog>
        </main>
        <script src="/asset/confirmation-dialog.js"></script>
        <script>
          window.lucide = {
            createIcons({ nodes } = {}) {
              for (const el of (nodes || document.querySelectorAll("[data-lucide]:not(svg)"))) {
                const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
                svg.setAttribute("data-lucide", el.getAttribute("data-lucide") || "dot");
                svg.setAttribute("width", "16");
                svg.setAttribute("height", "16");
                el.replaceWith(svg);
              }
            },
          };
          window.CompanionToast = () => {};
          window.__guards = new Map();
          window.CompanionPageGuards = {
            register(id, title, isDirtyFn, opts = {}) {
              const entry = {
                id,
                title: typeof title === "string" ? title : id,
                isDirty: typeof isDirtyFn === "function" ? isDirtyFn : () => false,
                fields: typeof opts?.fields === "function" ? opts.fields : () => [],
                save: typeof opts?.save === "function" ? opts.save : null,
                discard: typeof opts?.discard === "function" ? opts.discard : null,
              };
              window.__guards.set(id, entry);
              return () => window.__guards.delete(id);
            },
            dirty() {
              const out = [];
              for (const [id, g] of window.__guards.entries()) {
                try {
                  if (g?.isDirty?.()) out.push({ id, title: g.title || id, fields: g.fields?.() || [], guard: g });
                } catch {}
              }
              return out;
            },
            get(id) { return window.__guards.get(id) || null; },
          };
          window.__extraDirtyWorkbench = [];
          window.__extraDirtyProduct = [];
          window.CompanionCollapsibleState = (() => {
            const map = new Map();
            return {
              isOpen: (id, def = false) => (map.has(id) ? map.get(id) : def),
              setOpen: (id, open) => map.set(id, Boolean(open)),
              openAttr: (id, def = false) => (map.has(id) ? map.get(id) : def) ? " open" : "",
            };
          })();
          async function rpc(method, route, body) {
            const resp = await fetch("/rpc", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ method, route, body }),
            });
            return resp.json();
          }
          window.AstrBotPluginPage = {
            apiGet: (route, query) => {
              const qs = query && Object.keys(query).length ? "?" + new URLSearchParams(query).toString() : "";
              return rpc("GET", route + qs);
            },
            apiPost: (route, body) => rpc("POST", route, body),
          };
          window.CompanionProduct = {
            hosted: () => true,
            identity: () => ({ installation_id: "inst-e2e", operator_id: "op-e2e" }),
            bridgeNow: () => window.AstrBotPluginPage,
            bridgeFor: async () => window.AstrBotPluginPage,
            selection: () => ({ target_id: "", role_id: "r1" }),
            target: () => ({ target_id: "t1", scope_kind: "private", participant_id: "*", group_id: "*" }),
            roleTarget: () => ({ target_id: "t1", scope_kind: "private" }),
            targetLabel: () => "全局角色默认",
            role: () => ({
              role_id: "r1",
              model_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/model",
              reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply",
              config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config",
              state_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/state",
            }),
            targets: () => [],
            workspaceDirtyDrafts: () => window.__extraDirtyProduct.slice(),
            _epoch: 1,
            mutationEpoch() { return this._epoch; },
            emitConfigChanged() { this._epoch += 1; },
            invalidateGetCache() {},
          };
        </script>
        <script src="/asset/workbench-page.js"></script>
        <script>
          if (window.CompanionWorkbench) {
            const origDirtyEditors = window.CompanionWorkbench.dirtyEditors?.bind(window.CompanionWorkbench);
            window.CompanionWorkbench.dirtyEditors = () => [
              ...(origDirtyEditors ? origDirtyEditors() : []),
              ...window.__extraDirtyWorkbench,
            ];
          }
        </script>
        <script src="/asset/search-engine.js"></script>
        <script src="/asset/search-catalog.generated.js"></script>
        <script src="/asset/laya-control-center.js"></script>
        <script src="/asset/models-page.js"></script>
        <script>
          window.__tabChanges = [];
          window.__highlights = [];
          window.CompanionSearchHighlight = el => {
            el?.classList?.add?.("is-search-target");
            const tag = el?.dataset?.taskRow
              || (el?.hasAttribute?.("data-repeat-model-card") ? "repeat-card" : "")
              || el?.dataset?.layaField
              || el?.dataset?.layaHubRow
              || (el?.hasAttribute?.("data-laya-onnx-dir") ? "onnx-dir" : "")
              || (el?.tagName || "el");
            window.__highlights.push(tag);
          };
          if (window.CompanionStaticSearchCatalog && window.CompanionSearchRegistry?.setCatalog) {
            window.CompanionSearchRegistry.setCatalog(window.CompanionStaticSearchCatalog, "static");
          }
          function showView(view, opts = {}) {
            const hubSec = document.querySelector('[data-view-panel="hub"]');
            const modSec = document.querySelector('[data-view-panel="models"]');
            if (view === "models") {
              hubSec.hidden = true;
              modSec.hidden = false;
              window.CompanionModelsPage.mount(document.getElementById("modelWorkspace"), {
                initialTab: opts.modelsTab || "laya",
                onTabChange: tab => window.__tabChanges.push(tab),
              });
            } else {
              modSec.hidden = true;
              hubSec.hidden = false;
              window.CompanionLayaControlCenter.mount(document.getElementById("layaControlCenter"), {
                scopeKind: "private",
                harassmentApi: "targets/t1/roles/r1/reply/harassment",
              });
            }
          }
          window.__showView = showView;
          window.__blockNav = false;
          document.addEventListener("click", ev => {
            if (window.__blockNav) return;
            const goBtn = ev.target && ev.target.closest ? ev.target.closest("[data-go='manage']") : null;
            if (!goBtn) return;
            if (goBtn.dataset.manage === "models" && goBtn.dataset.manageSubtab === "laya") {
              setTimeout(() => showView("models"), 0);
            } else if (goBtn.dataset.manage === "decision" && goBtn.dataset.manageSubtab === "laya") {
              setTimeout(() => showView("hub"), 0);
            }
          });
          showView("hub");
        </script>
      </body></html>`);
      return;
    }
    if (url.pathname.startsWith("/asset/")) {
      const file = path.basename(url.pathname);
      const fp = path.join(PAGE_DIR, file);
      res.setHeader("Content-Type", file.endsWith(".css") ? "text/css; charset=utf-8" : "application/javascript; charset=utf-8");
      res.end(fs.readFileSync(fp));
      return;
    }
    if (url.pathname === "/rpc") {
      let raw = "";
      for await (const ch of req) raw += ch;
      const { method, route, body } = JSON.parse(raw || "{}");
      res.setHeader("Content-Type", "application/json");
      if (method === "GET") {
        rpcControls.totalGetCount += 1;
        if (route.includes("/model/laya/logs")) return res.end(JSON.stringify({ status: "ok", data: { events: [], available: true, scope: "all" } }));
        if (route.includes("/model/laya")) {
          if (rpcDelays.layaMs > 0) await new Promise(r => setTimeout(r, rpcDelays.layaMs));
          return res.end(JSON.stringify({ status: "ok", data: layaState }));
        }
        if (route.endsWith("/model") || route.includes("/model?")) return res.end(JSON.stringify({ status: "ok", data: fnModelStatus }));
        if (route.includes("sections=group_participation") && !route.includes("qzone")) {
          if (rpcDelays.groupRepeatMs > 0) await new Promise(r => setTimeout(r, rpcDelays.groupRepeatMs));
          return res.end(JSON.stringify({ status: "ok", data: { sections: { group_participation: groupRepeatConfig } } }));
        }
        if (route.includes("/reply/harassment")) return res.end(JSON.stringify({ status: "ok", data: { edit_token: TOKEN, settings: { enabled: true, judge_enabled: true, judge_threshold: 0.7 } } }));
        if (route.includes("/reply")) {
          if (rpcDelays.replyGetMs > 0) await new Promise(r => setTimeout(r, rpcDelays.replyGetMs));
          return res.end(JSON.stringify({
            status: "ok",
            data: {
              edit_token: TOKEN,
              settings: {
                private_debounce_enabled: true, private_debounce_text_enabled: true, private_debounce_semantic_mode: "laya",
                private_reply_decision_enabled: true, private_reply_decision_min_confidence: 0.72, private_reply_decision_wait_seconds: 15, private_reply_decision_max_silent_per_hour: 4,
                group_wakeup_enabled: true, group_wakeup_semantic_review_enabled: true,
                group_wakeup_question_enabled: true, group_wakeup_image_enabled: false, group_wakeup_cold_group_enabled: true,
                group_voluntary_silence_enabled: true, group_talk_value: 0.35, group_natural_view_without_laya_enabled: false,
                group_laya_peer_framing_enabled: true, group_eavesdrop_non_recipient_framing_enabled: true,
                group_post_gen_freshness_gate_enabled: true, group_interject_style_preset: "tsundere_restrained", group_interject_dynamic_decay_enabled: true,
                passive_cadence_enabled: true, passive_cadence_engine: "auto_jev",
                voice_gate_engine: "auto_jev", sticker_gate_engine: "auto_jev", visual_gate_engine: "auto_jev",
                private_closing_guard_enabled: true,
              },
            },
          }));
        }
        if (route === "host-options") {
          rpcControls.hostOptionsGetCount += 1;
          if (rpcControls.gateHostOptions) {
            await new Promise(resolve => rpcControls.hostOptionsWaiters.push(resolve));
          } else if (rpcDelays.hostOptionsMs > 0) {
            await new Promise(r => setTimeout(r, rpcDelays.hostOptionsMs));
          }
          return res.end(JSON.stringify({ status: "ok", data: hostOpts }));
        }
        if (route.includes("sections=proactive.contact")) {
          return res.end(JSON.stringify({
            status: "ok",
            data: {
              sections: {
                "proactive.contact": {
                  edit_token: TOKEN,
                  settings: {
                    enabled: true, proactive_cadence_engine: "auto_jev",
                    enable_llm_proactive_persona_judge: true,
                    proactive_persona_judge_threshold: 65, proactive_persona_judge_exempt_purposes: "reminder", proactive_persona_judge_cache_minutes: 30,
                  },
                },
              },
            },
          }));
        }
        if (route.includes("sections=busy_gate")) {
          return res.end(JSON.stringify({ status: "ok", data: { sections: { busy_gate: { edit_token: TOKEN, settings: { busy_reply_gate_enabled: true } } } } }));
        }
        if (route.includes("sections=qzone")) {
          return res.end(JSON.stringify({
            status: "ok",
            data: {
              sections: {
                qzone: { edit_token: TOKEN, settings: { enabled: true, qzone_gate_engine: "auto_jev" } },
                group_participation: {
                  edit_token: TOKEN,
                  settings: {
                    enable_group_repeat_follow: true, group_repeat_decision_engine: "auto_jev",
                    group_repeat_laya_confidence_threshold: 0.6, group_repeat_interrupt_cooldown_minutes: 10,
                    group_interject_reply_now_threshold: 0.58,
                    group_conversation_followup_enabled: true, group_conversation_followup_seconds: 90,
                    group_conversation_followup_max_turns: 3, group_wakeup_debounce_pending_penalty: 65,
                  },
                },
                image_review: {
                  edit_token: TOKEN,
                  settings: {
                    enable_group_nsfw_private_fallback: true,
                    group_nsfw_image_review_min_confidence: 0.75, group_nsfw_image_review_timeout_seconds: 8,
                  },
                },
              },
            },
          }));
        }
        if (route.includes("/state")) return res.end(JSON.stringify({ status: "ok", data: { role_edit_token: TOKEN, settings: { enabled: true, background_gate_engine: "auto_jev" } } }));
        return res.end(JSON.stringify({ status: "ok", data: {} }));
      }
      if (route.endsWith("/laya/save")) {
        if (rpcDelays.layaPostMs > 0) await new Promise(r => setTimeout(r, rpcDelays.layaPostMs));
        Object.assign(layaState, body?.changes || {});
        return res.end(JSON.stringify({ status: "ok", data: layaState }));
      }
      if (route.endsWith("/laya/breaker/reset")) {
        if (rpcControls.gateBreakerReset) {
          await new Promise(resolve => rpcControls.breakerResetWaiters.push(resolve));
        }
        layaState.breaker = { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0 };
        return res.end(JSON.stringify({ status: "ok", data: layaState }));
      }
      if (route.endsWith("/laya/multimodal/reset")) {
        layaState.supports_multimodal = true;
        return res.end(JSON.stringify({ status: "ok", data: layaState }));
      }
      if (route.endsWith("/laya/test")) {
        return res.end(JSON.stringify({ status: "ok", data: { status: "ok", latency_ms: 42, mode: layaState.mode } }));
      }
      if (route.includes("/reply") && rpcDelays.replyPostMs > 0) {
        await new Promise(r => setTimeout(r, rpcDelays.replyPostMs));
      }
      if (route === "host-options/laya_runtime") {
        rpcControls.onnxPostTokens.push(body?.edit_token || "");
        if (rpcControls.gateOnnxPost) {
          await new Promise(resolve => rpcControls.onnxPostWaiters.push(resolve));
        }
        Object.assign(hostOpts.laya_runtime, body?.changes || {});
        layaState.onnx_available = Boolean(String(hostOpts.laya_runtime.semantic_debounce_model_dir || "").trim());
        const data = { status: "ok" };
        if (rpcControls.onnxPostReturnToken) {
          hostOpts.edit_tokens.laya_runtime = rpcControls.onnxPostReturnToken;
          data.edit_tokens = { laya_runtime: rpcControls.onnxPostReturnToken };
        }
        return res.end(JSON.stringify({ status: "ok", data }));
      }
      return res.end(JSON.stringify({ status: "ok", data: { status: "ok" } }));
    }
    res.statusCode = 404;
    res.end();
  });

  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const addr = server.address();
  return {
    origin: `http://127.0.0.1:${addr.port}`,
    layaState,
    hostOpts,
    rpcDelays,
    rpcControls,
    close: () => new Promise(resolve => server.close(resolve)),
  };
}

test("4. Real Chromium E2E: Zero-flicker in-place patching, bidirectional breadcrumbs, 6-theme WCAG AA (>=4.5:1), and 0px mobile overflow + >=44px touch targets", { skip: !chromium }, async () => {
  const srv = await startDualZoneFixtureServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));

    await page.goto(`${srv.origin}/harness`, { waitUntil: "networkidle" });
    await page.locator('[data-laya-hub-row="group_repeat_decision_engine"]').waitFor({ state: "visible", timeout: 10000 });

    // A) Zero-flicker in-place DOM patching across 5 switches + sub-toggle + modal + sandbox + discard
    const flickerAudit = await page.evaluate(() => {
      const rootEl = document.getElementById("layaControlCenter");
      const hubBefore = rootEl.querySelector(".laya-hub");
      const svgBefore = rootEl.querySelector(".laya-hub-group-icon svg");
      let rootWipes = 0;
      const obs = new MutationObserver(muts => {
        for (const m of muts) {
          for (const rem of m.removedNodes) {
            if (rem === hubBefore || rem.classList?.contains?.("laya-hub")) rootWipes += 1;
          }
        }
      });
      obs.observe(rootEl, { childList: true });

      const switchIds = [
        ["group_wakeup_semantic_review_enabled", "false"],
        ["group_repeat_decision_engine", "probability"],
        ["private_reply_decision_enabled", "false"],
        ["judge_enabled", "false"],
        ["busy_reply_gate_enabled", "false"],
      ];
      let focusKeptAll = true;
      for (const [id, val] of switchIds) {
        const btn = rootEl.querySelector(`[data-laya-hub-switch="${id}"][data-laya-hub-value="${val}"]`);
        btn.focus();
        btn.click();
        if (document.activeElement !== btn) focusKeptAll = false;
      }

      const subBtn = rootEl.querySelector('[data-laya-sub-toggle="group_wakeup_question_enabled"]');
      subBtn.focus();
      subBtn.click();
      const subFocusKept = document.activeElement === subBtn;
      const dirtyCountBeforeDiscard = rootEl.querySelector("[data-laya-hub-dirty-count]").textContent.trim();

      // Open & cancel preset modal without root wipe
      rootEl.querySelector('[data-laya-hub-preset="rules_only"]').click();
      const modalOpened = Boolean(rootEl.querySelector("[data-laya-hub-preset-modal]"));
      rootEl.querySelector("[data-laya-hub-preset-cancel]").click();
      const modalClosed = !rootEl.querySelector("[data-laya-hub-preset-modal]");

      // Open & close sandbox drawer without root wipe
      rootEl.querySelector("[data-laya-hub-sandbox-open]").click();
      const sandboxOpened = Boolean(rootEl.querySelector("[data-laya-sandbox-drawer]"));
      rootEl.querySelector("[data-laya-sandbox-close]").click();
      const sandboxClosed = !rootEl.querySelector("[data-laya-sandbox-drawer]");

      // Discard all draft edits in place without root wipe
      rootEl.querySelector("[data-laya-hub-discard]").click();
      const dirtyHiddenAfterDiscard = rootEl.querySelector("[data-laya-hub-dirty-bar]").hidden;

      obs.disconnect();
      return {
        rootWipes,
        sameHubNode: rootEl.querySelector(".laya-hub") === hubBefore,
        sameSvgNode: rootEl.querySelector(".laya-hub-group-icon svg") === svgBefore,
        focusKeptAll,
        subFocusKept,
        dirtyCountBeforeDiscard,
        modalOpened,
        modalClosed,
        sandboxOpened,
        sandboxClosed,
        dirtyHiddenAfterDiscard,
      };
    });

    assert.equal(flickerAudit.rootWipes, 0, "Zero full-root innerHTML wipes allowed during interactive edits");
    assert.equal(flickerAudit.sameHubNode, true, ".laya-hub root element must stay identical");
    assert.equal(flickerAudit.sameSvgNode, true, "Lucide <svg> nodes must stay identical across clicks");
    assert.equal(flickerAudit.focusKeptAll, true, "Keyboard focus must stay on clicked switch buttons");
    assert.equal(flickerAudit.subFocusKept, true, "Keyboard focus must stay on clicked companion sub-toggle");
    assert.equal(flickerAudit.dirtyCountBeforeDiscard, "6");
    assert.equal(flickerAudit.modalOpened, true);
    assert.equal(flickerAudit.modalClosed, true);
    assert.equal(flickerAudit.sandboxOpened, true);
    assert.equal(flickerAudit.sandboxClosed, true);
    assert.equal(flickerAudit.dirtyHiddenAfterDiscard, true);

    // B) Bidirectional direct jump: Control Center -> Engine Room (auto-opens laya-advanced-resilience + shows return breadcrumb)
    await page.locator('[data-laya-collapsible="advanced_thresholds"] > summary').click();
    await page.locator("[data-laya-engine-summary] [data-laya-dual-jump='models']").click();
    await page.locator(".model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(150);

    const modelsJumpState = await page.evaluate(() => ({
      hasBreadcrumb: Boolean(document.querySelector('#modelWorkspace [data-laya-return-breadcrumb]')),
      breadcrumbText: document.querySelector('#modelWorkspace [data-laya-return-back]')?.textContent?.trim() || "",
      resilienceOpen: Boolean(document.querySelector('#modelWorkspace [data-collapsible-id="laya-advanced-resilience"]')?.open),
      hasHandoffCard: Boolean(document.querySelector('#modelWorkspace [data-laya-business-handoff]')),
      dupBizInputs: document.querySelectorAll('#modelWorkspace input[data-laya-field="followup_confidence_threshold"], #modelWorkspace input[data-laya-decision]').length,
    }));
    assert.equal(modelsJumpState.hasBreadcrumb, true, "Return breadcrumb must render in Engine Room");
    assert.match(modelsJumpState.breadcrumbText, /返回 Laya 控制中心/);
    assert.equal(modelsJumpState.resilienceOpen, true, "Target <details> laya-advanced-resilience must auto-open");
    assert.equal(modelsJumpState.hasHandoffCard, true, "Business handoff summary card must render");
    assert.equal(modelsJumpState.dupBizInputs, 0, "Zero duplicated business inputs in Engine Room");

    // In-place deploy drawer toggle + master toggle in Engine Room (0 wsMain wipe)
    const engineInPlace = await page.evaluate(() => {
      const card = document.querySelector("#modelWorkspace .model-laya-main-card");
      const deployBtn = document.querySelector("#modelWorkspace [data-laya-deploy-toggle]");
      deployBtn.click();
      const sameAfterDeploy = document.querySelector("#modelWorkspace .model-laya-main-card") === card;
      const master = document.querySelector('#modelWorkspace input[data-laya-field="enabled"]');
      master.checked = false;
      master.dispatchEvent(new Event("change", { bubbles: true }));
      const sameAfterMaster = document.querySelector("#modelWorkspace .model-laya-main-card") === card;
      master.checked = true;
      master.dispatchEvent(new Event("change", { bubbles: true }));
      return { sameAfterDeploy, sameAfterMaster };
    });
    assert.equal(engineInPlace.sameAfterDeploy, true, "Deploy drawer toggle must patch in-place");
    assert.equal(engineInPlace.sameAfterMaster, true, "Master enable toggle must patch in-place");

    // Jump from Engine Room -> Control Center ("配置 7 维分类与阈值 ›") -> auto-opens advanced_thresholds + shows return breadcrumb
    await page.locator('#modelWorkspace [data-laya-business-handoff] [data-laya-dual-collapsible="advanced_thresholds"]').click();
    await page.locator('#layaControlCenter [data-laya-return-breadcrumb]').waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(150);

    const hubJumpState = await page.evaluate(() => ({
      breadcrumbText: document.querySelector('#layaControlCenter [data-laya-return-back]')?.textContent?.trim() || "",
      advOpen: Boolean(document.querySelector('#layaControlCenter [data-laya-collapsible="advanced_thresholds"]')?.open),
    }));
    assert.match(hubJumpState.breadcrumbText, /返回 Laya 判断（引擎机房）/);
    assert.equal(hubJumpState.advOpen, true, "advanced_thresholds drawer must auto-open on jump from Engine Room");

    // C) All 6 cottage themes WCAG AA (>= 4.5:1) contrast check across BOTH zones
    const contrastEval = (selectors) => page.evaluate(sels => {
      const cvs = document.createElement("canvas");
      cvs.width = 1; cvs.height = 1;
      const ctx2d = cvs.getContext("2d", { willReadFrequently: true });
      const parseRgba = s => {
        ctx2d.clearRect(0, 0, 1, 1);
        ctx2d.fillStyle = s;
        ctx2d.fillRect(0, 0, 1, 1);
        const d = ctx2d.getImageData(0, 0, 1, 1).data;
        return [d[0], d[1], d[2], d[3] / 255];
      };
      const blend = (fg, bg) => {
        const a = fg[3];
        return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a), 1];
      };
      const effBg = el => {
        const st = [];
        for (let c = el; c; c = c.parentElement) {
          const r = parseRgba(getComputedStyle(c).backgroundColor);
          if (r[3] > 0) st.push(r);
          if (r[3] >= 0.999) break;
        }
        let acc = [255, 255, 255, 1];
        for (let i = st.length - 1; i >= 0; i -= 1) acc = blend(st[i], acc);
        return acc;
      };
      const lum = ([r, g, b]) => [r, g, b].map(v => {
        const x = v / 255;
        return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
      }).reduce((acc, v, i) => acc + v * [0.2126, 0.7152, 0.0722][i], 0);
      const failures = [];
      const prevMotion = document.documentElement.dataset.motion || "";
      document.documentElement.dataset.motion = "off";
      document.body.classList.add("reduce-motion");
      const noTrans = document.createElement("style");
      noTrans.textContent = "*,*::before,*::after{transition:none!important;animation:none!important}";
      document.head.appendChild(noTrans);
      for (const theme of ["dawn", "courtyard", "dusk", "night", "walnut", "contrast"]) {
        document.documentElement.dataset.theme = theme;
        void document.body.offsetHeight;
        for (const sel of sels) {
          const el = document.querySelector(sel);
          if (!el) continue;
          const rect = el.getBoundingClientRect();
          if (rect.width <= 0 || rect.height <= 0) continue;
          const bg = effBg(el);
          const fg = blend(parseRgba(getComputedStyle(el).color), bg);
          const l1 = lum(fg);
          const l2 = lum(bg);
          const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
          if (ratio < 4.5) failures.push({ theme, sel, ratio: Number(ratio.toFixed(2)) });
        }
      }
      noTrans.remove();
      document.body.classList.remove("reduce-motion");
      document.documentElement.dataset.motion = prevMotion;
      document.documentElement.dataset.theme = "courtyard";
      return failures;
    }, selectors);

    const hubContrastFailures = await contrastEval([
      "#layaControlCenter .laya-dual-breadcrumb-back",
      "#layaControlCenter .laya-hub-status-chip.is-link",
      "#layaControlCenter .laya-hub-engine-summary-head strong",
      "#layaControlCenter .laya-hub-engine-summary-copy p",
      "#layaControlCenter .laya-hub-row-title strong",
    ]);
    assert.deepEqual(hubContrastFailures, [], `Hub 6-theme WCAG AA failures: ${JSON.stringify(hubContrastFailures)}`);

    // D) Desktop 1440x900 & Mobile 390x844 / 360x800: 0px horizontal overflow + >= 44px touch targets on Hub
    for (const vp of [{ width: 1440, height: 900, mobile: false }, { width: 390, height: 844, mobile: true }, { width: 360, height: 800, mobile: true }]) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.waitForTimeout(80);
      const layout = await page.evaluate(isMobile => {
        const overflow = Math.max(
          document.documentElement.scrollWidth - document.documentElement.clientWidth,
          document.body.scrollWidth - document.body.clientWidth,
        );
        const smallTargets = [];
        if (isMobile) {
          for (const sel of [
            "#layaControlCenter .laya-dual-breadcrumb-back",
            "#layaControlCenter .laya-dual-breadcrumb-dismiss",
            "#layaControlCenter .laya-hub-status-chip.is-link",
            "#layaControlCenter .laya-hub-engine-jump",
            "#layaControlCenter [data-laya-hub-switch]",
            "#layaControlCenter [data-laya-sub-toggle]",
          ]) {
            for (const el of document.querySelectorAll(sel)) {
              const r = el.getBoundingClientRect();
              if (r.width > 0 && r.height > 0 && r.height < 43.5) {
                smallTargets.push({ sel, h: Math.round(r.height) });
              }
            }
          }
        }
        return { overflow, smallTargets };
      }, vp.mobile);
      assert.ok(layout.overflow <= 0, `Hub ${vp.width}x${vp.height} overflow=${layout.overflow}px`);
      assert.deepEqual(layout.smallTargets, [], `Hub ${vp.width}x${vp.height} touch targets <44px: ${JSON.stringify(layout.smallTargets.slice(0, 5))}`);
    }

    // Switch back to Engine Room (models/laya) for 6-theme WCAG AA + mobile 390/360 checks
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.locator("#layaControlCenter [data-laya-hub-open-conn]").click();
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.locator('#modelWorkspace [data-collapsible-id="laya-local-onnx-models"] > summary').click();
    await page.waitForTimeout(150);

    const modelsContrastFailures = await contrastEval([
      "#modelWorkspace .laya-dual-breadcrumb-back",
      "#modelWorkspace .model-laya-handoff-pill",
      "#modelWorkspace .model-laya-handoff-dim.is-on",
      "#modelWorkspace .model-laya-provider-copy strong",
      "#modelWorkspace .model-laya-provider-copy small",
    ]);
    assert.deepEqual(modelsContrastFailures, [], `Engine Room 6-theme WCAG AA failures: ${JSON.stringify(modelsContrastFailures)}`);

    for (const vp of [{ width: 1440, height: 900, mobile: false }, { width: 390, height: 844, mobile: true }, { width: 360, height: 800, mobile: true }]) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.waitForTimeout(80);
      const layout = await page.evaluate(isMobile => {
        const overflow = Math.max(
          document.documentElement.scrollWidth - document.documentElement.clientWidth,
          document.body.scrollWidth - document.body.clientWidth,
        );
        const smallTargets = [];
        if (isMobile) {
          for (const sel of [
            "#modelWorkspace .laya-dual-breadcrumb-back",
            "#modelWorkspace .laya-dual-breadcrumb-dismiss",
            "#modelWorkspace [data-laya-business-handoff] .button",
            "#modelWorkspace [data-laya-onnx-dir]",
            "#modelWorkspace [data-laya-onnx-save]",
            "#modelWorkspace [data-laya-save]",
          ]) {
            for (const el of document.querySelectorAll(sel)) {
              const r = el.getBoundingClientRect();
              if (r.width > 0 && r.height > 0 && r.height < 43.5) {
                smallTargets.push({ sel, h: Math.round(r.height) });
              }
            }
          }
        }
        return { overflow, smallTargets };
      }, vp.mobile);
      assert.ok(layout.overflow <= 0, `Engine Room ${vp.width}x${vp.height} overflow=${layout.overflow}px`);
      assert.deepEqual(layout.smallTargets, [], `Engine Room ${vp.width}x${vp.height} touch targets <44px: ${JSON.stringify(layout.smallTargets.slice(0, 5))}`);
    }

    assert.deepEqual(pageErrors, [], `Runtime page errors: ${pageErrors.join("; ")}`);
    await context.close();
  } finally {
    await browser.close();
    await srv.close();
  }
});

test("5. Search Engine + Static Catalog SSOT: zero duplicate results and 100% live selectors for all 12 migrated fields", () => {
  const registered = new Map();
  const windowObj = {
    lucide: { createIcons() {} },
    CompanionToast() {},
    CompanionPageGuards: { register: () => () => {} },
    CompanionProduct: {
      hosted: () => true,
      identity: () => ({ installation_id: "inst-s", operator_id: "op-s" }),
      selection: () => ({ target_id: "", role_id: "r1" }),
      target: () => ({ target_id: "t1", scope_kind: "private" }),
      role: () => ({ role_id: "r1" }),
      targets: () => [],
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    globalThis: windowObj,
    AbortController,
    CSS: { escape: s => String(s).replace(/["\\]/g, "\\$&") },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    setTimeout, clearTimeout, console,
    Math, Date, JSON, Object, Array, Map, Set, RegExp, Number, String, Boolean, Promise, URLSearchParams,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(readPage("search-engine.js"), ctx, { filename: "search-engine.js" });
  vm.runInContext(readPage("search-catalog.generated.js"), ctx, { filename: "search-catalog.generated.js" });
  vm.runInContext(readPage("workbench-page.js"), ctx, { filename: "workbench-page.js" });
  windowObj.CompanionSearchRegistry.setCatalog(windowObj.CompanionStaticSearchCatalog, "static");
  const coldEntries = windowObj.CompanionSearchRegistry.collectSettings();
  const coldKeySet = new Set(coldEntries.map(e => `${e.group}|${e.section}|${e.field}`));

  vm.runInContext(readPage("laya-control-center.js"), ctx, { filename: "laya-control-center.js" });
  vm.runInContext(readPage("models-page.js"), ctx, { filename: "models-page.js" });

  const entries = windowObj.CompanionSearchRegistry.collectSettings();
  // Cold-start zero regression: all 13 models.surface|laya|* + models.tab|laya|* entries must exist before models-page.js loads
  const coldMissingLayaEngine = entries.filter(e =>
    e.section === "laya" && (e.group === "models.surface" || e.group === "models.tab")
    && !coldKeySet.has(`${e.group}|${e.section}|${e.field}`)
  );
  assert.deepEqual(
    [...coldMissingLayaEngine.map(e => `${e.group}|${e.field}`)],
    [],
    "Zero Laya Engine Room search entries may be missing during cold start before models-page.js loads",
  );
  // Zero unprojected temporal_llm_provider_id alias in related_judgment_providers
  const relatedEntry = entries.find(e => e.field === "laya.related_judgment_providers");
  assert.ok(relatedEntry, "laya.related_judgment_providers must exist");
  assert.equal((relatedEntry.aliases || []).includes("temporal_llm_provider_id"), false, "Unprojected temporal_llm_provider_id must not appear in search aliases");
  const byPath = new Map();
  for (const e of entries) {
    const p = windowObj.CompanionSearchRegistry.canonicalSettingPath(e);
    if (!p) continue;
    if (!byPath.has(p)) byPath.set(p, []);
    byPath.get(p).push(e);
  }

  // All 4 Engine-Room fields must appear ONCE, targeting models/laya with [data-laya-field="..."]
  for (const engineField of [
    "lane_isolation_enabled",
    "foreground_max_concurrency",
    "max_questions_per_request",
    "max_batch_tokens",
  ]) {
    const hits = entries.filter(e =>
      e.field === engineField || e.field === `laya_${engineField}` || e.path === `laya.${engineField}`
    );
    assert.equal(hits.length, 1, `Engine field ${engineField} must have exactly 1 search entry, got ${hits.length}: ${JSON.stringify(hits.map(x => [x.group, x.field]))}`);
    assert.equal(hits[0].location.tab, "models");
    assert.equal(hits[0].location.modelsTab, "laya");
    assert.match(hits[0].location.selector, new RegExp(`data-laya-field="${engineField}"`));
  }

  // All 7 migrated Control-Center fields (followup, bundle, 5 context knobs) must appear ONCE, targeting #layaControlCenter
  const subsceneKeys = new Set([
    "laya.decision_debounce_context_messages",
    "laya.decision_proactive_context_messages",
    "laya.decision_background_context_messages",
  ]);
  for (const [bare, expectedField] of [
    ["followup_confidence_threshold", "followup_confidence_threshold"],
    ["turn_intent_bundle_enabled", "turn_intent_bundle_enabled"],
    ["decision_private_context_messages", "laya.decision_private_context_messages"],
    ["decision_group_context_messages", "laya.decision_group_context_messages"],
    ["decision_debounce_context_messages", "laya.decision_debounce_context_messages"],
    ["decision_proactive_context_messages", "laya.decision_proactive_context_messages"],
    ["decision_background_context_messages", "laya.decision_background_context_messages"],
  ]) {
    const hits = entries.filter(e =>
      e.field === bare || e.field === `laya_${bare}` || e.field === expectedField || e.path === `laya.${bare}`
    );
    assert.equal(hits.length, 1, `Control Center field ${bare} must have exactly 1 search entry, got ${hits.length}: ${JSON.stringify(hits.map(x => [x.group, x.field]))}`);
    assert.equal(hits[0].location.tab, "decision");
    assert.equal(hits[0].location.subtab, "laya");
    assert.equal(hits[0].location.root, "#layaControlCenter");
    if (subsceneKeys.has(expectedField)) {
      assert.match(hits[0].location.selector, /data-laya-collapsible="subscene_context"/, `${expectedField} must include subscene_context collapsible`);
    }
  }

  // All 7 decision_fields dimensions must appear ONCE, targeting #layaControlCenter (never dead models.laya [data-laya-decision]:enabled)
  for (const dim of ["turn_state", "action", "reply_intent", "reply_style", "reply_form", "segment_mode", "tool_need"]) {
    const hits = entries.filter(e =>
      e.field === `decision_fields.${dim}` || (e.group === "models.laya" && e.field === dim) || e.path === `laya.decision_fields.${dim}`
    );
    assert.equal(hits.length, 1, `decision_fields.${dim} must have exactly 1 search entry, got ${hits.length}: ${JSON.stringify(hits.map(x => [x.group, x.field]))}`);
    assert.equal(hits[0].location.root, "#layaControlCenter");
    assert.match(hits[0].location.selector, new RegExp(`data-laya-adv-field="decision_fields\\.${dim}"`));
  }
  assert.equal(entries.some(e => e.field === "laya_decision_fields"), false, "Legacy duplicate laya_decision_fields must be removed");
  assert.equal(entries.some(e => e.field === "afterglow_jev_enabled" || e.field === "laya_prescreen_soft_only"), false, "Ghost switches must not exist in search entries");
  void registered;
});

test("6. Conditional memory_companion temporal_llm_provider_id, state.busy guard, and reduced-motion CSS compliance", async () => {
  const h = createDualZoneVmHarness();
  // Remove temporal_llm_provider_id to match real backend astrbot_host/laya_manifest.py projection (9 fields)
  delete h.stateStore["targets/t1/roles/r1/model/laya"].memory_companion_laya.temporal_llm_provider_id;

  const hubRoot = { innerHTML: "", addEventListener() {}, removeEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };
  h.hub.mount(hubRoot, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  for (let i = 0; i < 8; i += 1) await flush();

  assert.doesNotMatch(hubRoot.innerHTML, /data-laya-mc-key="retrieval\.temporal_llm_provider_id"/, "Must not fabricate temporal_llm_provider_id tile when omitted by backend");
  assert.match(hubRoot.innerHTML, /上述 9 项参数归属/, "Footer must dynamically report 9 items when backend projects 9 fields");

  const modelsRoot = { isConnected: true, innerHTML: "", addEventListener() {}, removeEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };
  h.models.mount(modelsRoot, { initialTab: "laya" });
  for (let i = 0; i < 10; i += 1) await flush();

  assert.doesNotMatch(modelsRoot.innerHTML, /跟随记忆插件默认/, "Engine Room must not fabricate default temporal provider when backend omits field");
  assert.doesNotMatch(modelsRoot.innerHTML, /retrieval\.temporal_llm_provider_id/, "Engine Room must not show unprojected code key");

  // Verify zero dead state.saving reference & reduced-motion CSS coverage
  const hubSrc = readPage("laya-control-center.js");
  assert.doesNotMatch(hubSrc, /state\??\.saving\b/, "onExternalConfigChanged must check state.busy, not nonexistent state.saving");
  const hubCss = readPage("laya-control-center.css");
  assert.match(hubCss, /:root\[data-motion="off"\]\s+\.laya-dual-breadcrumb-back/);
  assert.match(hubCss, /body\.reduce-motion\s+\.laya-dual-breadcrumb-dismiss/);
  const modelsCss = readPage("models-page.css");
  assert.match(modelsCss, /prefers-reduced-motion:reduce\)\{[^}]*\.model-laya-notice-cta/);
  assert.match(modelsCss, /body\.reduce-motion\s+\.model-laya-notice-cta/);

  // Verify every data-laya-focus-task rendered by Engine Room matches a real task kind in groups
  const modelsSrc = readPage("models-page.js");
  const focusTaskMatches = [...modelsRoot.innerHTML.matchAll(/data-laya-focus-task="([^"]+)"/g)].map(m => m[1]);
  assert.deepEqual(focusTaskMatches, ["proactive.judge", "conversation.image_review", "role.state.maintain"]);
  for (const kind of focusTaskMatches) {
    assert.ok(modelsSrc.includes(`["${kind}"`), `data-laya-focus-task="${kind}" must exist in models-page groups table`);
  }

  h.hub.unmount();
  h.models.unmount();
});

test("7. Real Chromium E2E: ONNX copy/dirty/save/discard, text-input space preservation, bundle pill/talk_value/notice in-place sync, WCAG focus return, dirty-cancel nav guard, and all related-provider jumps", { skip: !chromium }, async () => {
  const srv = await startDualZoneFixtureServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));

    await page.goto(`${srv.origin}/harness`, { waitUntil: "networkidle" });
    await page.locator('[data-laya-hub-row="turn_intent_bundle_enabled"]').waitFor({ state: "visible", timeout: 10000 });

    // A) Control Center interactive fixes: text input spaces, bundle pill sync, talk_value dirty badge, notice clear, breadcrumb dismiss focus, dirty-leave cancel guard
    const hubAudit = await page.evaluate(() => {
      const rootEl = document.getElementById("layaControlCenter");

      // 1. Open advanced drawer & test text input space preservation
      window.CompanionLayaControlCenter.openCollapsibleGroup("advanced_thresholds");
      const textInput = rootEl.querySelector('[data-laya-adv-text="proactive_persona_judge_exempt_purposes"]');
      textInput.focus();
      textInput.value = "greeting, reminder ";
      textInput.dispatchEvent(new Event("input", { bubbles: true }));
      const valDuringInput = textInput.value;
      textInput.dispatchEvent(new Event("change", { bubbles: true }));
      const valAfterChange = textInput.value;

      // 2. Toggle turn_intent_bundle_enabled -> bundle strip status pill updates in place
      const pillEl = rootEl.querySelector("[data-laya-bundle-status-pill]");
      const pillBefore = pillEl.textContent.trim();
      rootEl.querySelector('[data-laya-hub-switch="turn_intent_bundle_enabled"][data-laya-hub-value="false"]').click();
      const pillAfterOff = pillEl.textContent.trim();

      // 3. Edit group_talk_value numeric input -> adds .laya-hub-dirty-dot & formats 0.50
      const talkNum = rootEl.querySelector('[data-laya-talk-number="group_talk_value"]');
      talkNum.value = "0.5";
      talkNum.dispatchEvent(new Event("change", { bubbles: true }));
      const talkRow = rootEl.querySelector('[data-laya-hub-row="group_talk_value"]');
      const talkHasDirtyDot = Boolean(talkRow.querySelector(".laya-hub-dirty-dot"));
      const talkFormatted = talkNum.value;

      // 4. Dirty-cancel navigation guard: clicking dual jump while dirty must NOT mutate __CompanionLayaDualZoneNav before approval
      window.__CompanionLayaDualZoneNav = { from: "models", fromLabel: "Laya 判断（引擎机房）", to: "hub", reason: "保留中", focused: true, createdAt: Date.now() };
      window.CompanionLayaControlCenter.mount(rootEl, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
      const prevNavSnapshot = window.__CompanionLayaDualZoneNav;
      window.__blockNav = true;
      rootEl.querySelector("[data-laya-hub-open-conn]").click();
      const navIntactAfterDirtyCancelJump = window.__CompanionLayaDualZoneNav === prevNavSnapshot;

      // Clicking return-back while dirty must also preserve __CompanionLayaDualZoneNav until approved
      rootEl.querySelector("[data-laya-return-back]").click();
      const navIntactAfterDirtyCancelBack = window.__CompanionLayaDualZoneNav === prevNavSnapshot;
      window.__blockNav = false;

      // 5. Dismiss return breadcrumb -> focus MUST move to heading (not document.body)
      const dismissBtn = rootEl.querySelector("[data-laya-return-dismiss]");
      dismissBtn.focus();
      dismissBtn.click();
      const activeAfterHubDismiss = document.activeElement?.hasAttribute?.("data-laya-hub-heading") || false;
      const droppedToBodyHub = document.activeElement === document.body;

      // 6. Discard restores bundle strip pill in place
      rootEl.querySelector("[data-laya-hub-discard]").click();
      const pillAfterDiscard = rootEl.querySelector("[data-laya-bundle-status-pill]").textContent.trim();

      return {
        valDuringInput,
        valAfterChange,
        pillBefore,
        pillAfterOff,
        pillAfterDiscard,
        talkHasDirtyDot,
        talkFormatted,
        navIntactAfterDirtyCancelJump,
        navIntactAfterDirtyCancelBack,
        activeAfterHubDismiss,
        droppedToBodyHub,
      };
    });

    assert.equal(hubAudit.valDuringInput, "greeting, reminder ", "onInput must preserve spaces while typing");
    assert.equal(hubAudit.valAfterChange, "greeting, reminder", "onChange must trim trailing spaces cleanly");
    assert.equal(hubAudit.pillBefore, "单次推理联动中");
    assert.equal(hubAudit.pillAfterOff, "单次汇总未开");
    assert.equal(hubAudit.pillAfterDiscard, "单次推理联动中");
    assert.equal(hubAudit.talkHasDirtyDot, true, "group_talk_value change must render 待保存 badge");
    assert.equal(hubAudit.talkFormatted, "0.50", "group_talk_value must format consistently to 2 decimals");
    assert.equal(hubAudit.navIntactAfterDirtyCancelJump, true, "Cancelled dirty jump must not overwrite DualZoneNav");
    assert.equal(hubAudit.navIntactAfterDirtyCancelBack, true, "Cancelled dirty return-back must not wipe DualZoneNav");
    assert.equal(hubAudit.activeAfterHubDismiss, true, "Dismissing Hub breadcrumb must focus heading");
    assert.equal(hubAudit.droppedToBodyHub, false, "Focus must never drop to document.body");

    // B) Verify all 12 migrated search selectors match LIVE DOM controls on Hub and Engine Room
    const hubSearchHits = await page.evaluate(() => {
      window.CompanionLayaControlCenter.openCollapsibleGroup("advanced_thresholds");
      window.CompanionLayaControlCenter.openCollapsibleGroup("subscene_context");
      const entries = window.CompanionSearchRegistry.collectSettings();
      const hubFields = [
        "followup_confidence_threshold",
        "turn_intent_bundle_enabled",
        "laya.decision_private_context_messages",
        "laya.decision_group_context_messages",
        "laya.decision_debounce_context_messages",
        "laya.decision_proactive_context_messages",
        "laya.decision_background_context_messages",
        "decision_fields.turn_state",
        "decision_fields.action",
        "group_interject_reply_now_threshold",
      ];
      return hubFields.map(f => {
        const entry = entries.find(e => e.field === f);
        const el = entry ? document.querySelector(entry.location.selector) : null;
        return { f, found: Boolean(entry), domMatch: Boolean(el) };
      });
    });
    for (const r of hubSearchHits) {
      assert.equal(r.found, true, `Search entry missing for ${r.f}`);
      assert.equal(r.domMatch, true, `Live Hub DOM selector missed for ${r.f}`);
    }

    // C) Switch to Engine Room & verify ONNX help text, a11y label/describedby, dirty guard, save refresh, discard, dismiss focus, and re-select breadcrumb
    await page.locator("#layaControlCenter [data-laya-hub-open-conn]").click();
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.locator('#modelWorkspace [data-collapsible-id="laya-local-onnx-models"] > summary').click();
    await page.waitForTimeout(200);

    const engineAudit = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const onnxInput = ws.querySelector("[data-laya-onnx-dir]");
      const onnxLabel = ws.querySelector('label[for="laya-onnx-dir-input"]');
      const onnxHelp = ws.querySelector("#laya-onnx-dir-help");

      // Check Engine Room live DOM selector match for all 4 engine fields
      const entries = window.CompanionSearchRegistry.collectSettings();
      const engineFieldMatches = ["lane_isolation_enabled", "foreground_max_concurrency", "max_questions_per_request", "max_batch_tokens"].every(k => {
        const entry = entries.find(e => e.field === `laya_${k}`);
        return Boolean(entry && ws.querySelector(entry.location.selector));
      });

      // Dismiss Engine Room breadcrumb -> focus moves to [data-laya-engine-heading] (not body)
      const dismissBtn = ws.querySelector("[data-laya-return-dismiss]");
      dismissBtn.focus();
      dismissBtn.click();
      const activeAfterEngineDismiss = document.activeElement?.hasAttribute?.("data-laya-engine-heading") || false;
      const droppedToBodyEngine = document.activeElement === document.body;

      // Re-selecting selectTab("laya") while already on laya renders a newly recorded breadcrumb
      window.CompanionLayaControlCenter.recordDualZoneJump({ from: "hub", fromLabel: "Laya 控制中心", to: "models", reason: "二次跳转测试" });
      window.CompanionModelsPage.selectTab("laya");
      const reselectHasBreadcrumb = Boolean(ws.querySelector("[data-laya-return-breadcrumb]"));

      // ONNX dirty guard + discard + saveBeforeLeave (preserving dirty Laya draft & refreshing onnx_available)
      const helpTextWhenAvailable = ws.querySelector("[data-laya-onnx-help]")?.textContent?.trim() || "";
      const dirInput = ws.querySelector("[data-laya-onnx-dir]");
      dirInput.value = "/opt/models/onnx-v2";
      dirInput.dispatchEvent(new Event("input", { bubbles: true }));
      const dirtyAfterOnnxEdit = window.CompanionModelsPage.isDirty();
      const changedAfterOnnxEdit = window.CompanionModelsPage.changedFields();

      // Test dirty-cancel nav guard on Engine Room
      const prevNav = window.__CompanionLayaDualZoneNav;
      window.__blockNav = true;
      ws.querySelector('[data-laya-business-handoff] [data-laya-dual-jump="hub"]').click();
      window.__blockNav = false;
      const engineNavIntactAfterDirtyCancel = window.__CompanionLayaDualZoneNav === prevNav;

      // Save via saveBeforeLeave -> should save ONNX dir AND refresh onnx_available badge to ready
      const saveRes = await window.CompanionModelsPage.saveBeforeLeave();
      const dirtyAfterSave = window.CompanionModelsPage.isDirty();
      const onnxReadyTagText = ws.querySelector(".model-laya-onnx-head .model-tag")?.textContent?.trim() || "";

      // Test discardChanges reverts ONNX draft
      const dirInput2 = ws.querySelector("[data-laya-onnx-dir]");
      dirInput2.value = "/tmp/discard-me";
      dirInput2.dispatchEvent(new Event("input", { bubbles: true }));
      const dirtyBeforeDiscard = window.CompanionModelsPage.isDirty();
      window.CompanionModelsPage.discardChanges();
      const dirtyAfterDiscard = window.CompanionModelsPage.isDirty();

      return {
        hasLabel: Boolean(onnxLabel),
        hasDescribedBy: onnxInput.getAttribute("aria-describedby") === "laya-onnx-dir-help" && Boolean(onnxHelp),
        helpTextWhenAvailable,
        engineFieldMatches,
        activeAfterEngineDismiss,
        droppedToBodyEngine,
        reselectHasBreadcrumb,
        dirtyAfterOnnxEdit,
        changedAfterOnnxEdit,
        engineNavIntactAfterDirtyCancel,
        saveRes,
        dirtyAfterSave,
        onnxReadyTagText,
        dirtyBeforeDiscard,
        dirtyAfterDiscard,
      };
    });

    assert.equal(engineAudit.hasLabel, true, "ONNX input must have explicit <label for='laya-onnx-dir-input'>");
    assert.equal(engineAudit.hasDescribedBy, true, "ONNX input must have aria-describedby='laya-onnx-dir-help'");
    assert.match(engineAudit.helpTextWhenAvailable, /private_debounce_semantic\.model_dir/, "ONNX help copy must update when host-options exposes the field");
    assert.doesNotMatch(engineAudit.helpTextWhenAvailable, /暂未暴露/, "ONNX help copy must never contradict enabled input");
    assert.equal(engineAudit.engineFieldMatches, true, "All 4 Engine-Room search selectors must hit live inputs");
    assert.equal(engineAudit.activeAfterEngineDismiss, true, "Dismissing Engine Room breadcrumb must focus heading");
    assert.equal(engineAudit.droppedToBodyEngine, false, "Focus must never drop to document.body");
    assert.equal(engineAudit.reselectHasBreadcrumb, true, "Re-selecting laya tab must render new breadcrumb");
    assert.equal(engineAudit.dirtyAfterOnnxEdit, true, "Editing ONNX dir must mark models-page dirty");
    assert.ok(engineAudit.changedAfterOnnxEdit.some(c => c.includes("ONNX")), "changedFields must include ONNX dir");
    assert.equal(engineAudit.engineNavIntactAfterDirtyCancel, true, "Cancelled dirty jump in Engine Room must not overwrite DualZoneNav");
    assert.equal(engineAudit.saveRes, true, "saveBeforeLeave must persist ONNX dir cleanly");
    assert.equal(engineAudit.dirtyAfterSave, false);
    assert.equal(engineAudit.onnxReadyTagText, "ONNX 模型已就绪", "Saving ONNX dir must refresh onnx_available readiness badge");
    assert.equal(engineAudit.dirtyBeforeDiscard, true);
    assert.equal(engineAudit.dirtyAfterDiscard, false);

    // D) Click EVERY related judgment provider jump button in Engine Room (proactive.judge, conversation.image_review, role.state.maintain, group_repeat)
    for (const kind of ["proactive.judge", "conversation.image_review", "role.state.maintain"]) {
      await page.evaluate(() => {
        window.__tabChanges.length = 0;
        window.CompanionModelsPage.selectTab("laya");
      });
      await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
      const fold = page.locator('#modelWorkspace [data-collapsible-id="laya-local-onnx-models"]');
      if (!(await fold.evaluate(el => el.open))) {
        await fold.locator("> summary").click();
      }
      await page.locator(`#modelWorkspace [data-laya-focus-task="${kind}"]`).click();
      await page.locator(`#modelWorkspace [data-task-row="${kind}"]`).waitFor({ state: "visible", timeout: 5000 });
      await page.waitForTimeout(120);
      const jumpRes = await page.evaluate(targetKind => {
        const ws = document.getElementById("modelWorkspace");
        const fnActive = ws.querySelector('[data-model-tab="fn"]')?.getAttribute("aria-selected") === "true"
          || ws.querySelector('[data-model-tab="fn"]')?.classList?.contains("on");
        const taskRow = ws.querySelector(`[data-task-row="${targetKind}"]`);
        const expanded = Boolean(
          taskRow?.classList?.contains("is-active")
          || taskRow?.classList?.contains("open")
          || ws.querySelector(`[data-model-open="${targetKind}"][aria-expanded="true"]`)
        );
        return { fnActive, hasTaskRow: Boolean(taskRow), expanded, notifiedFn: window.__tabChanges.includes("fn") };
      }, kind);
      assert.equal(jumpRes.fnActive, true, `Clicking ${kind} jump must switch to fn tab`);
      assert.equal(jumpRes.hasTaskRow, true, `Target task row ${kind} must exist in fn tab`);
      assert.equal(jumpRes.expanded, true, `Target task inspector ${kind} must open`);
      assert.equal(jumpRes.notifiedFn, true, `Clicking ${kind} jump must notify onTabChange('fn')`);
    }

    // Group repeat card jump button
    await page.evaluate(() => {
      window.__tabChanges.length = 0;
      window.CompanionModelsPage.selectTab("laya");
    });
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    const foldRep = page.locator('#modelWorkspace [data-collapsible-id="laya-local-onnx-models"]');
    if (!(await foldRep.evaluate(el => el.open))) {
      await foldRep.locator("> summary").click();
    }
    await page.locator('#modelWorkspace [data-laya-focus-card="group_repeat"]').click();
    await page.waitForTimeout(150);
    const repeatJumpRes = await page.evaluate(() => {
      const ws = document.getElementById("modelWorkspace");
      return {
        hasRepeatCard: Boolean(ws.querySelector("[data-repeat-model-card]")),
        notifiedFn: window.__tabChanges.includes("fn"),
      };
    });
    assert.equal(repeatJumpRes.hasRepeatCard, true, "Group repeat jump must render and target [data-repeat-model-card]");
    assert.equal(repeatJumpRes.notifiedFn, true, "Group repeat jump must notify onTabChange('fn')");

    assert.deepEqual(pageErrors, [], `Runtime page errors: ${pageErrors.join("; ")}`);
    await context.close();
  } finally {
    await browser.close();
    await srv.close();
  }
});

test("8. Real Chromium E2E: real confirmation-dialog flows, busy-guard protection, manifest head_count=25, image_review single toggle, live semantics badge, and async focus preservation", { skip: !chromium }, async () => {
  const srv = await startDualZoneFixtureServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));

    await page.goto(`${srv.origin}/harness`, { waitUntil: "networkidle" });
    await page.locator('[data-laya-hub-row="group_voluntary_silence_enabled"]').waitFor({ state: "visible", timeout: 10000 });

    // A1) Live intent_bundle_manifest.head_count (25) & single image_review_gate toggle & live semantics_mode warning badge
    const hubLiveCheck = await page.evaluate(() => {
      const rootEl = document.getElementById("layaControlCenter");
      const hubBefore = rootEl.querySelector(".laya-hub");
      let rootWipes = 0;
      const obs = new MutationObserver(muts => {
        for (const m of muts) {
          for (const rem of m.removedNodes) {
            if (rem === hubBefore || rem.classList?.contains?.("laya-hub")) rootWipes += 1;
          }
        }
      });
      obs.observe(rootEl, { childList: true });

      const bundleText = rootEl.querySelector('[data-laya-collapsible="bundle_subsystems"]')?.textContent || "";
      const imgGate = rootEl.querySelector('[data-laya-auto-gate="image_review_gate"]');
      const imgSubBtns = imgGate ? [...imgGate.querySelectorAll("[data-laya-sub-toggle]")] : [];
      const imgToggleBefore = imgSubBtns[0]?.textContent?.trim() || "";
      imgSubBtns[0]?.click();
      const imgToggleAfter = imgSubBtns[0]?.textContent?.trim() || "";

      // Toggle qq_pre_reply_reaction.semantics_mode -> processing_ack & verify live warning badge on picker_mode row
      const pickerRow = rootEl.querySelector('[data-laya-hub-row="qq_pre_reply_reaction.picker_mode"]');
      const warnBefore = Boolean(pickerRow?.querySelector("[data-laya-hub-semantics-warn]"));
      rootEl.querySelector('[data-laya-hub-switch="qq_pre_reply_reaction.semantics_mode"][data-laya-hub-value="processing_ack"]').click();
      const warnAfterAck = Boolean(pickerRow?.querySelector('[data-laya-hub-semantics-warn="processing_ack"]'));
      rootEl.querySelector("[data-laya-hub-discard]").click();
      const warnAfterDiscard = Boolean(pickerRow?.querySelector("[data-laya-hub-semantics-warn]"));
      obs.disconnect();
      return {
        has25InHub: bundleText.includes("25"),
        imgBtnCount: imgSubBtns.length,
        imgBtnKey: imgSubBtns[0]?.dataset?.layaSubToggle || "",
        imgToggleBefore,
        imgToggleAfter,
        hasMisleadingFallbackCopy: (imgGate?.textContent || "").includes("私聊转投"),
        warnBefore,
        warnAfterAck,
        warnAfterDiscard,
        rootWipes,
      };
    });
    assert.equal(hubLiveCheck.has25InHub, true, "Hub must render manifest head_count=25");
    assert.equal(hubLiveCheck.imgBtnCount, 1, "image_review_gate must render exactly 1 master toggle");
    assert.equal(hubLiveCheck.imgBtnKey, "enable_group_nsfw_private_fallback");
    assert.equal(hubLiveCheck.imgToggleBefore, "已开启");
    assert.equal(hubLiveCheck.imgToggleAfter, "去开启 *");
    assert.equal(hubLiveCheck.hasMisleadingFallbackCopy, false);
    assert.equal(hubLiveCheck.warnBefore, false);
    assert.equal(hubLiveCheck.warnAfterAck, true, "Toggling semantics_mode to processing_ack must immediately show semantics warning badge in place");
    assert.equal(hubLiveCheck.warnAfterDiscard, false, "Discarding draft must immediately clear semantics warning badge in place");
    assert.equal(hubLiveCheck.rootWipes, 0, "In-place toggle + semantics badge + discard must cause 0 root wipes");

    // A2) Busy-guard protection: while save is in flight (state.busy === true), BOTH saveBeforeLeave() and discardBeforeLeave() must return { error }, never true
    srv.rpcDelays.replyPostMs = 240;
    const busyGuardRes = await page.evaluate(async () => {
      const rootEl = document.getElementById("layaControlCenter");
      const guard = window.CompanionPageGuards.get("laya-control-center");
      rootEl.querySelector('[data-laya-hub-switch="group_voluntary_silence_enabled"][data-laya-hub-value="false"]').click();
      rootEl.querySelector("[data-laya-hub-save]").click();
      await new Promise(r => setTimeout(r, 30));
      const saveWhileBusy = await guard.save();
      const discardWhileBusy = guard.discard();
      const stillDirtyDuringBusy = guard.isDirty();
      return {
        saveIsErrorObj: Boolean(saveWhileBusy && typeof saveWhileBusy === "object" && typeof saveWhileBusy.error === "string"),
        saveReturnedTrue: saveWhileBusy === true,
        discardIsErrorObj: Boolean(discardWhileBusy && typeof discardWhileBusy === "object" && typeof discardWhileBusy.error === "string"),
        discardReturnedTrue: discardWhileBusy === true,
        stillDirtyDuringBusy,
      };
    });
    await page.waitForTimeout(320);
    srv.rpcDelays.replyPostMs = 0;
    assert.equal(busyGuardRes.saveReturnedTrue, false, "saveBeforeLeave must NEVER return true while state.busy");
    assert.equal(busyGuardRes.saveIsErrorObj, true, "saveBeforeLeave must return { error } while state.busy");
    assert.equal(busyGuardRes.discardReturnedTrue, false, "discardBeforeLeave must NEVER return true while state.busy");
    assert.equal(busyGuardRes.discardIsErrorObj, true, "discardBeforeLeave must return { error } while state.busy");
    assert.equal(busyGuardRes.stillDirtyDuringBusy, true, "Dirty draft must NOT be dropped when discardBeforeLeave is blocked by state.busy");

    // A3) Real confirmation-dialog.js: clicking #confirmationMessage / #confirmationDetails then #confirmationAccept MUST preserve staged Hub DualZoneNav!
    const hubDialogBodyRes = await page.evaluate(async () => {
      const rootEl = document.getElementById("layaControlCenter");
      const guard = window.CompanionPageGuards.get("laya-control-center");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      rootEl.querySelector('[data-laya-hub-switch="group_voluntary_silence_enabled"][data-laya-hub-value="false"]').click();
      rootEl.querySelector("[data-laya-hub-open-conn]").click();
      const confirmPromise = window.CompanionConfirm({
        title: "有未保存改动",
        message: "是否离开当前页面？",
        details: [{ title: "Laya 控制中心", fields: ["群聊主动沉默开关"] }],
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        saveText: "保存并切换",
        onConfirm: () => guard.discard(),
        onSave: () => guard.save(),
      });
      document.getElementById("confirmationMessage").click();
      document.getElementById("confirmationDetails").click();
      document.getElementById("confirmationAccept").click();
      const confirmed = await confirmPromise;
      window.CompanionLayaControlCenter.unmount();
      const nav = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { confirmed, to: nav?.to || "", from: nav?.from || "" };
    });
    assert.equal(hubDialogBodyRes.confirmed, true);
    assert.equal(hubDialogBodyRes.to, "models", "Clicking dialog message/details before confirming must preserve staged Hub DualZoneNav");

    // A4) Real confirmation-dialog.js: dirty Hub -> dual jump -> #confirmationCancel -> sidebar appearance -> discard & unmount => ZERO DualZoneNav leak
    await page.evaluate(() => window.__showView("hub"));
    await page.locator('[data-laya-hub-row="group_voluntary_silence_enabled"]').waitFor({ state: "visible", timeout: 10000 });
    const hubCrossRouteLeak = await page.evaluate(async () => {
      const rootEl = document.getElementById("layaControlCenter");
      const guard = window.CompanionPageGuards.get("laya-control-center");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      rootEl.querySelector('[data-laya-hub-switch="group_voluntary_silence_enabled"][data-laya-hub-value="false"]').click();
      rootEl.querySelector("[data-laya-hub-open-conn]").click();
      const cancelPromise = window.CompanionConfirm({
        title: "有未保存改动",
        message: "确认离开？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        onConfirm: () => guard.discard(),
      });
      document.getElementById("confirmationCancel").click();
      await cancelPromise;
      document.querySelector('[data-shell-section="appearance"]').click();
      const secondPromise = window.CompanionConfirm({
        title: "有未保存改动",
        message: "确认前往外观页？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        onConfirm: () => guard.discard(),
      });
      document.getElementById("confirmationAccept").click();
      await secondPromise;
      window.CompanionLayaControlCenter.unmount();
      const leaked = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return leaked;
    });
    assert.equal(hubCrossRouteLeak, null, "Cancelled Hub dual-jump must NOT leak into DualZoneNav when later discarding to an unrelated route");

    // A5) External dirty source (CompanionWorkbench.dirtyEditors) while Hub is clean: clicking dual jump must NOT eagerly mutate DualZoneNav
    await page.evaluate(() => window.__showView("hub"));
    await page.locator('[data-laya-hub-row="group_repeat_decision_engine"]').waitFor({ state: "visible", timeout: 10000 });
    const extDirtyHubRes = await page.evaluate(async () => {
      const rootEl = document.getElementById("layaControlCenter");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      window.__extraDirtyWorkbench = [{ title: "角色配置工作台", fields: ["system_prompt"] }];
      rootEl.querySelector("[data-laya-hub-open-conn]").click();
      const immediateNav = window.__CompanionLayaDualZoneNav;
      const p = window.CompanionConfirm({
        title: "其他页面有未保存改动",
        message: "是否离开？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
      });
      document.getElementById("confirmationCancel").click();
      await p;
      window.__extraDirtyWorkbench = [];
      window.CompanionLayaControlCenter.unmount();
      const afterCancelUnmount = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { immediateNav, afterCancelUnmount };
    });
    assert.equal(extDirtyHubRes.immediateNav, null, "Dual jump must NOT eagerly mutate DualZoneNav when CompanionWorkbench has dirty editors");
    assert.equal(extDirtyHubRes.afterCancelUnmount, null, "Cancelling external dirty dialog must leave DualZoneNav null");

    // Re-mount Hub and test scroll-row focus + highlight under reduced motion
    await page.evaluate(() => window.__showView("hub"));
    await page.locator('[data-laya-hub-row="group_repeat_decision_engine"]').waitFor({ state: "visible", timeout: 10000 });
    const scrollRowRes = await page.evaluate(() => {
      document.documentElement.dataset.motion = "off";
      window.__highlights.length = 0;
      document.querySelector('#layaControlCenter [data-laya-scroll-row="group_repeat_decision_engine"]').click();
      const row = document.querySelector('#layaControlCenter [data-laya-hub-row="group_repeat_decision_engine"]');
      const focusInside = row.contains(document.activeElement);
      const highlighted = window.__highlights.includes("group_repeat_decision_engine") || row.classList.contains("is-search-target");
      document.documentElement.dataset.motion = "";
      return { focusInside, highlighted };
    });
    assert.equal(scrollRowRes.focusInside, true, "[data-laya-scroll-row] must move keyboard focus into target row");
    assert.equal(scrollRowRes.highlighted, true, "[data-laya-scroll-row] must highlight target row");

    // B) Async ONNX focus (Path A) + Engine Room manifest head_count=25 check
    srv.rpcDelays.hostOptionsMs = 140;
    await page.evaluate(() => {
      window.__CompanionLayaDualZoneNav = null;
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "hub",
        fromLabel: "Laya 控制中心",
        to: "models",
        openCollapsible: "laya-local-onnx-models",
        focusSelector: "[data-laya-onnx-dir]",
        reason: "配置本地 ONNX 语义防抖模型目录",
      });
      window.__showView("models");
    });
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(320);
    const onnxFocusRes = await page.evaluate(() => {
      const ws = document.getElementById("modelWorkspace");
      const inp = ws.querySelector("[data-laya-onnx-dir]");
      const guideText = ws.querySelector(".model-laya-guide")?.textContent || "";
      return {
        foldOpen: Boolean(ws.querySelector('[data-collapsible-id="laya-local-onnx-models"]')?.open),
        onnxDisabled: Boolean(inp?.disabled),
        activeTag: document.activeElement?.tagName || "",
        activeIsOnnxInput: document.activeElement === inp,
        navFocused: Boolean(window.__CompanionLayaDualZoneNav?.focused),
        has25InEngineRoom: guideText.includes("25"),
      };
    });
    srv.rpcDelays.hostOptionsMs = 0;
    assert.equal(onnxFocusRes.foldOpen, true);
    assert.equal(onnxFocusRes.onnxDisabled, false);
    assert.equal(onnxFocusRes.activeIsOnnxInput, true, `Async ONNX jump must focus enabled input, got activeTag=${onnxFocusRes.activeTag}`);
    assert.equal(onnxFocusRes.navFocused, true);
    assert.equal(onnxFocusRes.has25InEngineRoom, true, "Engine Room business handoff must read real intent_bundle_manifest.head_count=25");

    // C1) Engine Room with REAL confirmation-dialog.js: click message/details then accept -> preserves staged DualZoneNav!
    const engineDialogBodyRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      const timeoutEl = ws.querySelector('[data-laya-field="timeout_seconds"]');
      timeoutEl.value = "31";
      timeoutEl.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector('[data-laya-business-handoff] [data-laya-dual-jump="hub"]').click();
      const confirmPromise = window.CompanionConfirm({
        title: "有未保存改动",
        message: "是否离开模型与连接？",
        details: [{ title: "Laya 判断", fields: ["调用超时"] }],
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        onConfirm: () => window.CompanionModelsPage.discardChanges(),
      });
      document.getElementById("confirmationMessage").click();
      document.getElementById("confirmationDetails").click();
      document.getElementById("confirmationAccept").click();
      const confirmed = await confirmPromise;
      window.CompanionModelsPage.unmount();
      const nav = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { confirmed, to: nav?.to || "" };
    });
    assert.equal(engineDialogBodyRes.confirmed, true);
    assert.equal(engineDialogBodyRes.to, "hub", "Clicking dialog message/details before confirming must preserve staged Engine Room DualZoneNav");

    // C2) Engine Room dirty -> cancel dialog -> sidebar appearance -> discard & unmount => ZERO DualZoneNav leak, PLUS CompanionProduct.workspaceDirtyDrafts() check
    await page.evaluate(() => window.__showView("models"));
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    const engineCrossRouteLeak = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      window.__extraDirtyProduct = [{ title: "规则工作区", fields: ["rule_1"] }];
      ws.querySelector('[data-laya-business-handoff] [data-laya-dual-jump="hub"]').click();
      const immediateExtNav = window.__CompanionLayaDualZoneNav;
      window.__extraDirtyProduct = [];
      document.querySelector('[data-shell-section="appearance"]').click();

      const timeoutEl = ws.querySelector('[data-laya-field="timeout_seconds"]');
      timeoutEl.value = "33";
      timeoutEl.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector('[data-laya-business-handoff] [data-laya-dual-jump="hub"]').click();
      const p1 = window.CompanionConfirm({
        title: "有未保存改动",
        message: "确认离开？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        onConfirm: () => window.CompanionModelsPage.discardChanges(),
      });
      document.getElementById("confirmationCancel").click();
      await p1;
      document.querySelector('[data-shell-section="appearance"]').click();
      const p2 = window.CompanionConfirm({
        title: "有未保存改动",
        message: "确认前往外观页？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        onConfirm: () => window.CompanionModelsPage.discardChanges(),
      });
      document.getElementById("confirmationAccept").click();
      await p2;
      window.CompanionModelsPage.unmount();
      const leaked = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { immediateExtNav, leaked };
    });
    assert.equal(engineCrossRouteLeak.immediateExtNav, null, "Engine Room dual jump must NOT eagerly mutate DualZoneNav when CompanionProduct.workspaceDirtyDrafts() is non-empty");
    assert.equal(engineCrossRouteLeak.leaked, null, "Cancelled Engine Room dual-jump must NOT leak into DualZoneNav when later discarding to an unrelated route");

    // D) Stale re-enter refresh focus (Path B): cached data + bumped mutationEpoch + 140ms /laya delay -> focus MUST land on timeout_seconds, NOT BODY
    await page.evaluate(() => window.__showView("models"));
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(80);
    srv.rpcDelays.layaMs = 140;
    await page.evaluate(() => {
      window.CompanionModelsPage.unmount();
      window.CompanionProduct.emitConfigChanged();
      window.__highlights.length = 0;
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "hub",
        fromLabel: "Laya 控制中心",
        to: "models",
        openCollapsible: "laya-advanced-resilience",
        focusSelector: '[data-laya-field="timeout_seconds"]',
        reason: "调整调用超时与引擎韧性",
      });
      window.__showView("models");
    });
    await page.waitForTimeout(320);
    const staleRefreshFocusRes = await page.evaluate(() => {
      const inp = document.querySelector('#modelWorkspace [data-laya-field="timeout_seconds"]');
      return {
        timeoutDisabled: Boolean(inp?.disabled),
        activeTag: document.activeElement?.tagName || "",
        activeIsTimeout: document.activeElement === inp,
        hasHighlight: Boolean(inp?.classList?.contains("is-search-target")) || window.__highlights.includes("timeout_seconds"),
      };
    });
    srv.rpcDelays.layaMs = 0;
    assert.equal(staleRefreshFocusRes.timeoutDisabled, false);
    assert.equal(staleRefreshFocusRes.activeIsTimeout, true, `Stale re-enter refresh must focus timeout_seconds after load, got activeTag=${staleRefreshFocusRes.activeTag}`);
    assert.equal(staleRefreshFocusRes.hasHighlight, true, "Stale re-enter refresh must preserve highlight after render");

    // E) Cold load jump to group_repeat card from fresh laya tab (160ms groupRepeat delay) -> focus MUST land inside [data-repeat-model-card] with highlight
    srv.rpcDelays.groupRepeatMs = 160;
    await page.goto(`${srv.origin}/harness`, { waitUntil: "networkidle" });
    await page.evaluate(() => {
      window.__highlights.length = 0;
      window.__showView("models", { modelsTab: "laya" });
    });
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.locator('#modelWorkspace [data-collapsible-id="laya-local-onnx-models"] > summary').click();
    await page.locator('#modelWorkspace [data-laya-focus-card="group_repeat"]').click();
    await page.waitForTimeout(360);
    const coldRepeatRes = await page.evaluate(() => {
      const card = document.querySelector("#modelWorkspace [data-repeat-model-card]");
      const select = card?.querySelector('[data-repeat-model-field="group_repeat_interrupt_provider_id"]');
      return {
        cardExists: Boolean(card),
        selectExists: Boolean(select),
        activeTag: document.activeElement?.tagName || "",
        activeInsideCard: Boolean(card && card.contains(document.activeElement)),
        highlighted: Boolean(card?.classList?.contains("is-search-target")) || window.__highlights.includes("repeat-card"),
      };
    });
    srv.rpcDelays.groupRepeatMs = 0;
    assert.equal(coldRepeatRes.cardExists, true);
    assert.equal(coldRepeatRes.selectExists, true);
    assert.equal(coldRepeatRes.activeInsideCard, true, `Cold group_repeat jump must focus inside card after async load, got activeTag=${coldRepeatRes.activeTag}`);
    assert.equal(coldRepeatRes.highlighted, true, "Cold group_repeat jump must highlight [data-repeat-model-card]");

    assert.deepEqual(pageErrors, [], `Runtime page errors: ${pageErrors.join("; ")}`);
    await context.close();
  } finally {
    await browser.close();
    await srv.close();
  }
});

test("9. Real Chromium E2E: empty-draft busy leave guard, fast unmount/remount ONNX deadlock immunity, aria-busy Escape/backdrop protection, Hub async focus race, stale breadcrumb cleanup, and direct ONNX token consumption", { skip: !chromium }, async () => {
  const srv = await startDualZoneFixtureServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));

    await page.goto(`${srv.origin}/harness`, { waitUntil: "networkidle" });
    await page.locator('[data-laya-hub-row="group_voluntary_silence_enabled"]').waitFor({ state: "visible", timeout: 10000 });

    // 1) Empty-draft preset batch in flight -> isDirty() === true, CompanionPageGuards.dirty() non-empty with Chinese label, Hero dual-jump disabled, and guard save/discard refuse
    srv.rpcDelays.replyPostMs = 240;
    const presetBusyRes = await page.evaluate(async () => {
      const rootEl = document.getElementById("layaControlCenter");
      const guard = window.CompanionPageGuards.get("laya-control-center");
      // First check readable Chinese field title for dirty switch
      rootEl.querySelector('[data-laya-hub-switch="group_voluntary_silence_enabled"][data-laya-hub-value="false"]').click();
      const dirtyFieldLabels = guard.fields();
      rootEl.querySelector("[data-laya-hub-discard]").click();

      // Open rules_only preset modal with empty draft and confirm
      rootEl.querySelector('[data-laya-hub-preset="rules_only"]').click();
      rootEl.querySelector("[data-laya-hub-preset-confirm]").click();
      await new Promise(r => setTimeout(r, 35));
      const dirtyList = window.CompanionPageGuards.dirty();
      const openConnBtn = rootEl.querySelector("[data-laya-hub-open-conn]");
      const saveWhilePresetBusy = await guard.save();
      const discardWhilePresetBusy = guard.discard();
      return {
        dirtyFieldLabels,
        isDirtyDuringPreset: window.CompanionLayaControlCenter.isDirty(),
        pageGuardsDirtyCount: dirtyList.length,
        busyFields: dirtyList[0]?.fields || [],
        dualJumpDisabled: Boolean(openConnBtn?.disabled),
        saveErr: Boolean(saveWhilePresetBusy && typeof saveWhilePresetBusy === "object" && saveWhilePresetBusy.error),
        discardErr: Boolean(discardWhilePresetBusy && typeof discardWhilePresetBusy === "object" && discardWhilePresetBusy.error),
      };
    });
    await page.waitForTimeout(380);
    srv.rpcDelays.replyPostMs = 0;
    assert.equal(presetBusyRes.dirtyFieldLabels.includes("group_voluntary_silence_enabled"), false, "Confirmation dialog fields should show Chinese title, not raw key");
    assert.equal(presetBusyRes.dirtyFieldLabels.length, 1);
    assert.equal(presetBusyRes.isDirtyDuringPreset, true, "Empty-draft preset batch must report isDirty() === true while busy");
    assert.equal(presetBusyRes.pageGuardsDirtyCount, 1, "CompanionPageGuards.dirty() must intercept navigation during busy preset batch");
    assert.equal(presetBusyRes.busyFields.length, 1, "Busy confirmation details must provide a readable description");
    assert.equal(presetBusyRes.dualJumpDisabled, true, "Hero dual-jump button must be disabled while busy");
    assert.equal(presetBusyRes.saveErr, true);
    assert.equal(presetBusyRes.discardErr, true);

    const idleAfterPreset = await page.evaluate(() => ({
      isDirty: window.CompanionLayaControlCenter.isDirty(),
      dualJumpDisabled: Boolean(document.querySelector("#layaControlCenter [data-laya-hub-open-conn]")?.disabled),
    }));
    assert.equal(idleAfterPreset.isDirty, false);
    assert.equal(idleAfterPreset.dualJumpDisabled, false);

    // 2) Confirmation dialog aria-busy="true" Escape + backdrop click during async save (Hub)
    srv.rpcDelays.replyPostMs = 180;
    const hubBusyEscRes = await page.evaluate(async () => {
      const rootEl = document.getElementById("layaControlCenter");
      const guard = window.CompanionPageGuards.get("laya-control-center");
      const dlg = document.getElementById("confirmationDialog");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      rootEl.querySelector('[data-laya-hub-switch="group_voluntary_silence_enabled"][data-laya-hub-value="false"]').click();
      rootEl.querySelector("[data-laya-hub-open-conn]").click();
      const confirmPromise = window.CompanionConfirm({
        title: "有未保存改动",
        message: "是否保存并跳转？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        saveText: "保存并切换",
        onConfirm: () => guard.discard(),
        onSave: () => guard.save(),
      });
      document.getElementById("confirmationSave").click();
      await new Promise(r => setTimeout(r, 35));
      const ariaBusy = dlg.getAttribute("aria-busy");
      // Press Escape AND click dialog backdrop while aria-busy="true" -> confirmation-dialog ignores cancel, so pendingDualZoneNav MUST survive!
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      dlg.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      const confirmed = await confirmPromise;
      window.CompanionLayaControlCenter.unmount();
      const nav = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { ariaBusy, confirmed, navTo: nav?.to || null };
    });
    srv.rpcDelays.replyPostMs = 0;
    assert.equal(hubBusyEscRes.ariaBusy, "true");
    assert.equal(hubBusyEscRes.confirmed, true);
    assert.equal(hubBusyEscRes.navTo, "models", "Escape/backdrop click during aria-busy async save must NOT wipe Hub pendingDualZoneNav");

    // 3) Fast unmount + remount while GET host-options #1 is held in flight -> ZERO onnxLoading deadlock & focus lands cleanly
    srv.rpcControls.gateHostOptions = true;
    srv.rpcControls.hostOptionsWaiters.length = 0;
    await page.evaluate(() => {
      window.__CompanionLayaDualZoneNav = null;
      window.__showView("models", { modelsTab: "laya" });
    });
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(80);
    assert.equal(srv.rpcControls.hostOptionsWaiters.length, 1, "First mount must have 1 pending GET host-options");

    // Rapid unmount -> record dual-zone jump to ONNX dir -> remount (issues GET host-options #2)
    await page.evaluate(() => {
      window.CompanionModelsPage.unmount();
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "hub",
        fromLabel: "Laya 控制中心",
        to: "models",
        openCollapsible: "laya-local-onnx-models",
        focusSelector: "[data-laya-onnx-dir]",
        reason: "快速重入配置本地 ONNX 目录",
      });
      window.__showView("models", { modelsTab: "laya" });
    });
    await page.waitForTimeout(80);
    assert.equal(srv.rpcControls.hostOptionsWaiters.length, 2, "Remount must NOT be deadlocked by stale onnxLoading and must issue a fresh GET host-options");

    // Release stale request #1 FIRST -> must NOT break request #2 or leave input permanently disabled
    srv.rpcControls.hostOptionsWaiters[0]();
    await page.waitForTimeout(50);
    srv.rpcControls.hostOptionsWaiters[1]();
    srv.rpcControls.gateHostOptions = false;
    await page.waitForTimeout(120);

    const fastRemountRes = await page.evaluate(() => {
      const ws = document.getElementById("modelWorkspace");
      const inp = ws.querySelector("[data-laya-onnx-dir]");
      const help = ws.querySelector("[data-laya-onnx-help]")?.textContent || "";
      return {
        onnxDisabled: Boolean(inp?.disabled),
        helpText: help,
        activeIsOnnxInput: document.activeElement === inp,
        navFocused: Boolean(window.__CompanionLayaDualZoneNav?.focused),
      };
    });
    assert.equal(fastRemountRes.onnxDisabled, false, "ONNX input must NOT be permanently disabled after fast unmount/remount");
    assert.equal(fastRemountRes.helpText.includes("正在读取本地 ONNX 目录配置"), false, "ONNX help must not stay stuck on loading copy");
    assert.equal(fastRemountRes.activeIsOnnxInput, true, "ONNX input must receive focus after second request settles");
    assert.equal(fastRemountRes.navFocused, true);

    // 4) Direct POST edit_tokens.laya_runtime consumption on consecutive saves without requiring GET host-options
    srv.rpcControls.onnxPostTokens.length = 0;
    srv.rpcControls.onnxPostReturnToken = "tok-rotated-direct-2";
    const getsBeforeOnnxSave = srv.rpcControls.hostOptionsGetCount;
    await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const inp = ws.querySelector("[data-laya-onnx-dir]");
      inp.value = "/opt/models/onnx-v2";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector("[data-laya-onnx-save]").click();
    });
    await page.waitForTimeout(140);
    const getsAfterFirstSave = srv.rpcControls.hostOptionsGetCount;
    srv.rpcControls.onnxPostReturnToken = "tok-rotated-direct-3";
    await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const inp = ws.querySelector("[data-laya-onnx-dir]");
      inp.value = "/opt/models/onnx-v3";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector("[data-laya-onnx-save]").click();
    });
    await page.waitForTimeout(140);
    srv.rpcControls.onnxPostReturnToken = "";
    assert.equal(getsAfterFirstSave, getsBeforeOnnxSave, "When POST returns edit_tokens.laya_runtime, no redundant GET host-options is needed");
    assert.equal(srv.rpcControls.onnxPostTokens[1], "tok-rotated-direct-2", "Second ONNX save must directly use edit_token returned by first POST");

    // 5) Confirmation dialog aria-busy="true" Escape + backdrop click during async save (Engine Room)
    srv.rpcDelays.layaPostMs = 180;
    const engineBusyEscRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const dlg = document.getElementById("confirmationDialog");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      const timeoutEl = ws.querySelector('[data-laya-field="timeout_seconds"]');
      timeoutEl.value = "29";
      timeoutEl.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector('[data-laya-business-handoff] [data-laya-dual-jump="hub"]').click();
      const confirmPromise = window.CompanionConfirm({
        title: "有未保存改动",
        message: "是否保存并跳转？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        saveText: "保存并切换",
        onConfirm: () => window.CompanionModelsPage.discardChanges(),
        onSave: () => window.CompanionModelsPage.saveBeforeLeave(),
      });
      document.getElementById("confirmationSave").click();
      await new Promise(r => setTimeout(r, 35));
      const ariaBusy = dlg.getAttribute("aria-busy");
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      dlg.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      const confirmed = await confirmPromise;
      window.CompanionModelsPage.unmount();
      const nav = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { ariaBusy, confirmed, navTo: nav?.to || null };
    });
    srv.rpcDelays.layaPostMs = 0;
    assert.equal(engineBusyEscRes.ariaBusy, "true");
    assert.equal(engineBusyEscRes.confirmed, true);
    assert.equal(engineBusyEscRes.navTo, "hub", "Escape/backdrop click during aria-busy async save must NOT wipe Engine Room layaPendingDualNav");

    // 6) Hub consumeDualZoneFocus() loading guard + stale breadcrumb cleanup on unrelated unmount
    srv.rpcDelays.replyGetMs = 160;
    await page.evaluate(() => {
      window.__highlights.length = 0;
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "models",
        fromLabel: "Laya 判断（引擎机房）",
        to: "hub",
        focusSelector: '[data-laya-hub-row="group_repeat_decision_engine"]',
        reason: "返回调整群复读触发方式",
      });
      window.__showView("hub");
    });
    await page.waitForTimeout(40);
    const duringHubLoadFocused = await page.evaluate(() => Boolean(window.__CompanionLayaDualZoneNav?.focused));
    await page.waitForTimeout(260);
    srv.rpcDelays.replyGetMs = 0;
    const afterHubLoadRes = await page.evaluate(() => {
      const row = document.querySelector('#layaControlCenter [data-laya-hub-row="group_repeat_decision_engine"]');
      const navFocused = Boolean(window.__CompanionLayaDualZoneNav?.focused);
      const focusInside = Boolean(row && row.contains(document.activeElement));
      // Leave Hub to an unrelated route (unmount without pendingDualZoneNav) -> stale breadcrumb MUST be cleared
      window.CompanionLayaControlCenter.unmount();
      const navAfterUnrelatedLeave = window.__CompanionLayaDualZoneNav;
      return { navFocused, focusInside, navAfterUnrelatedLeave };
    });
    assert.equal(duringHubLoadFocused, false, "consumeDualZoneFocus must NOT mark nav.focused=true while Hub is still loading");
    assert.equal(afterHubLoadRes.navFocused, true, "consumeDualZoneFocus must mark nav.focused=true once Hub finishes loading");
    assert.equal(afterHubLoadRes.focusInside, true, "Focus must land inside target Hub row after async load completes");
    assert.equal(afterHubLoadRes.navAfterUnrelatedLeave, null, "Unmounting a consumed Hub page to an unrelated route must clear stale breadcrumb");

    assert.deepEqual(pageErrors, [], `Runtime page errors: ${pageErrors.join("; ")}`);
    await context.close();
  } finally {
    await browser.close();
    await srv.close();
  }
});

test("10. Real Chromium E2E: Engine Room busy-leave guard, unmount/remount zero-freeze deadlock immunity, stale rAF focus non-stealing, and Hub resetHubBreaker generation guard", { skip: !chromium }, async () => {
  const srv = await startDualZoneFixtureServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));

    await page.goto(`${srv.origin}/harness`, { waitUntil: "networkidle" });
    await page.evaluate(() => window.__showView("models", { modelsTab: "laya" }));
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(100);

    // 1) Engine Room layaResetBreaker: busy leave guard + fast unmount/remount zero-freeze + stale finally non-interference
    srv.rpcControls.gateBreakerReset = true;
    srv.rpcControls.breakerResetWaiters.length = 0;
    const breakerBusyRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      ws.querySelector("[data-laya-breaker-reset]").click();
      await new Promise(r => setTimeout(r, 30));
      const isDirty = window.CompanionModelsPage.isDirty();
      const isBusy = window.CompanionModelsPage.isBusy();
      const changed = window.CompanionModelsPage.changedFields();
      const saveErr = await window.CompanionModelsPage.saveBeforeLeave();
      const discardErr = window.CompanionModelsPage.discardChanges();
      return {
        isDirty,
        isBusy,
        changedLen: changed.length,
        saveBlocked: Boolean(saveErr && typeof saveErr === "object" && saveErr.error),
        discardBlocked: Boolean(discardErr && typeof discardErr === "object" && discardErr.error),
      };
    });
    assert.equal(breakerBusyRes.isDirty, true, "Engine Room laya.busy must report isDirty() === true for leave guard");
    assert.equal(breakerBusyRes.isBusy, true);
    assert.ok(breakerBusyRes.changedLen >= 1, "changedFields() must report readable busy label during laya.busy");
    assert.equal(breakerBusyRes.saveBlocked, true);
    assert.equal(breakerBusyRes.discardBlocked, true);
    assert.equal(srv.rpcControls.breakerResetWaiters.length, 1);

    // Unmount and remount while request #1 is still in flight -> controls MUST NOT be stuck disabled, and stale #1 finally MUST NOT break new request #2 lock
    const remountRes = await page.evaluate(async () => {
      window.CompanionModelsPage.unmount();
      window.__showView("models", { modelsTab: "laya" });
      await new Promise(r => setTimeout(r, 30));
      const ws = document.getElementById("modelWorkspace");
      const refreshDisabled = Boolean(ws.querySelector("[data-laya-refresh]")?.disabled);
      const enabledDisabled = Boolean(ws.querySelector('[data-laya-field="enabled"]')?.disabled);
      const onnxDisabled = Boolean(ws.querySelector("[data-laya-onnx-dir]")?.disabled);
      // Kick off a second breaker reset on the fresh mount
      ws.querySelector("[data-laya-breaker-reset]").click();
      await new Promise(r => setTimeout(r, 30));
      return { refreshDisabled, enabledDisabled, onnxDisabled };
    });
    assert.equal(remountRes.refreshDisabled, false, "Refresh button must NOT stay disabled after unmount/remount");
    assert.equal(remountRes.enabledDisabled, false, "Master toggle must NOT stay disabled after unmount/remount");
    assert.equal(remountRes.onnxDisabled, false, "ONNX input must NOT stay disabled after unmount/remount");
    assert.equal(srv.rpcControls.breakerResetWaiters.length, 2, "Second breaker reset must start on fresh mount");

    // Release stale request #1 FIRST -> request #2 MUST remain busy (token protection!)
    srv.rpcControls.breakerResetWaiters[0]();
    await page.waitForTimeout(50);
    const busyAfterStaleSettle = await page.evaluate(() => window.CompanionModelsPage.isBusy());
    assert.equal(busyAfterStaleSettle, true, "Stale request #1 finally must NOT clear request #2 busy lock");

    // Release request #2 -> cleanly settles and unlocks UI
    srv.rpcControls.breakerResetWaiters[1]();
    srv.rpcControls.gateBreakerReset = false;
    await page.waitForTimeout(100);
    const settledRes = await page.evaluate(() => ({
      isBusy: window.CompanionModelsPage.isBusy(),
      isDirty: window.CompanionModelsPage.isDirty(),
      refreshDisabled: Boolean(document.querySelector("#modelWorkspace [data-laya-refresh]")?.disabled),
    }));
    assert.equal(settledRes.isBusy, false);
    assert.equal(settledRes.isDirty, false);
    assert.equal(settledRes.refreshDisabled, false);

    // 2) Engine Room layaSaveOnnxModelDir post-POST layaRefreshQuiet: isDirty() stays true until quiet refresh finishes, and unmount/remount never freezes ONNX input
    srv.rpcDelays.layaMs = 200;
    const onnxPostBusyRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const inp = ws.querySelector("[data-laya-onnx-dir]");
      inp.value = "/opt/models/onnx-next";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector("[data-laya-onnx-save]").click();
      await new Promise(r => setTimeout(r, 45));
      const isDirtyDuringQuietRefresh = window.CompanionModelsPage.isDirty();
      const isBusyDuringQuietRefresh = window.CompanionModelsPage.isBusy();
      window.CompanionModelsPage.unmount();
      window.__showView("models", { modelsTab: "laya" });
      await new Promise(r => setTimeout(r, 30));
      const onnxDisabledAfterRemount = Boolean(document.querySelector("#modelWorkspace [data-laya-onnx-dir]")?.disabled);
      return { isDirtyDuringQuietRefresh, isBusyDuringQuietRefresh, onnxDisabledAfterRemount };
    });
    await page.waitForTimeout(240);
    srv.rpcDelays.layaMs = 0;
    const onnxDisabledAfterQuietSettle = await page.evaluate(() => Boolean(document.querySelector("#modelWorkspace [data-laya-onnx-dir]")?.disabled));
    assert.equal(onnxPostBusyRes.isBusyDuringQuietRefresh, true);
    assert.equal(onnxPostBusyRes.isDirtyDuringQuietRefresh, true, "isDirty() must stay true while layaSaveOnnxModelDir is finishing post-POST refresh");
    assert.equal(onnxPostBusyRes.onnxDisabledAfterRemount, false, "ONNX input must NOT be disabled after unmount/remount");
    assert.equal(onnxDisabledAfterQuietSettle, false, "ONNX input must remain enabled after stale quiet refresh settles");

    // 3) layaConsumeDualZoneFocus stale rAF immunity: unmount + clear nav + remount before rAF fires -> ZERO focus stealing or stale highlight
    const staleRafRes = await page.evaluate(async () => {
      window.CompanionModelsPage.unmount();
      window.__highlights.length = 0;
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "hub",
        fromLabel: "Laya 控制中心",
        to: "models",
        focusSelector: '[data-laya-field="mode"]',
        reason: "切换接入模式",
      });
      // Mount schedules rAF(applyFocus); immediately unmount, clear nav, clear highlights, and remount cleanly before rAF runs
      window.__showView("models", { modelsTab: "laya" });
      window.CompanionModelsPage.unmount();
      window.__CompanionLayaDualZoneNav = null;
      window.__highlights.length = 0;
      window.__showView("models", { modelsTab: "laya" });
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const modeEl = document.querySelector('#modelWorkspace [data-laya-field="mode"]');
      return {
        stoleFocusToMode: document.activeElement === modeEl,
        highlightedMode: window.__highlights.includes("mode") || Boolean(modeEl?.classList?.contains("is-search-target")),
      };
    });
    assert.equal(staleRafRes.stoleFocusToMode, false, "Stale rAF from unmounted generation must NOT steal focus on fresh mount");
    assert.equal(staleRafRes.highlightedMode, false, "Stale rAF from unmounted generation must NOT apply highlight on fresh mount");

    // 4) Hub resetHubBreaker mountGeneration guard: unmount + remount before breaker reset settles -> ZERO notice pollution & ZERO extra loadAll GETs
    srv.layaState.breaker = { state: "open", cooldown_remaining_seconds: 12, consecutive_failures: 3 };
    srv.rpcControls.gateBreakerReset = true;
    srv.rpcControls.breakerResetWaiters.length = 0;
    await page.evaluate(() => {
      window.CompanionModelsPage.unmount();
      window.CompanionLayaControlCenter.unmount();
      window.__showView("hub");
    });
    await page.locator("#layaControlCenter [data-laya-hub-breaker-reset]").waitFor({ state: "visible", timeout: 10000 });
    await page.evaluate(async () => {
      document.querySelector("#layaControlCenter [data-laya-hub-breaker-reset]").click();
      await new Promise(r => setTimeout(r, 30));
    });
    assert.equal(srv.rpcControls.breakerResetWaiters.length, 1, "Hub breaker reset POST must be in flight");

    // Unmount and remount Hub cleanly while breaker reset POST is pending
    await page.evaluate(() => {
      window.CompanionLayaControlCenter.unmount();
      window.__showView("hub");
    });
    await page.locator("#layaControlCenter [data-laya-hub-row='group_voluntary_silence_enabled']").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(80);
    const getsBeforeStaleBreaker = srv.rpcControls.totalGetCount;

    // Release stale breaker reset POST from unmounted generation
    srv.rpcControls.breakerResetWaiters[0]();
    srv.rpcControls.gateBreakerReset = false;
    await page.waitForTimeout(140);
    const hubStaleBreakerRes = await page.evaluate(() => ({
      noticeText: document.querySelector("#layaControlCenter [data-laya-notice-slot]")?.textContent || "",
    }));
    const extraGets = srv.rpcControls.totalGetCount - getsBeforeStaleBreaker;
    assert.equal(hubStaleBreakerRes.noticeText.includes("已重置 Laya 熔断器"), false, "Stale resetHubBreaker must NOT overwrite remounted Hub notice");
    assert.equal(extraGets, 0, `Stale resetHubBreaker must NOT trigger extra loadAll GETs (got ${extraGets})`);

    assert.deepEqual(pageErrors, [], `Runtime page errors: ${pageErrors.join("; ")}`);
    await context.close();
  } finally {
    await browser.close();
    await srv.close();
  }
});

test("11. Real Chromium E2E + Cold Search: ONNX busy mutex & stale GET rollback immunity, repeat-card stale rAF guard, dialog padding click parity, early-leave ghost breadcrumb cleanup, and cold-start recall for absorbed Hub fields", { skip: !chromium }, async () => {
  // 0) Cold-start search recall (without loading laya-control-center.js!) for all 9 newly absorbed Hub fields + zero warm duplicates
  const coldWin = {
    document: { querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, removeEventListener() {}, documentElement: { dataset: {} } },
    addEventListener() {}, removeEventListener() {},
    CompanionProduct: { hosted: () => true, identity: () => ({ installation_id: "i", operator_id: "o" }), selection: () => ({}), role: () => null, target: () => null, targets: () => [] },
    CompanionPageGuards: { register: () => () => {}, dirty: () => [] },
    CompanionToast() {},
    lucide: { createIcons() {} },
  };
  const coldCtx = vm.createContext({
    window: coldWin, globalThis: coldWin, document: coldWin.document,
    console, Math, Date, JSON, Object, Array, Map, Set, RegExp, Number, String, Boolean, Promise, URLSearchParams, setTimeout, clearTimeout,
  });
  coldCtx.window = coldWin; coldWin.window = coldWin;
  vm.runInContext(readPage("search-catalog.generated.js"), coldCtx, { filename: "search-catalog.generated.js" });
  vm.runInContext(readPage("search-engine.js"), coldCtx, { filename: "search-engine.js" });
  coldWin.CompanionSearchRegistry.setCatalog(coldWin.CompanionStaticSearchCatalog, "static");
  const coldSettings = coldWin.CompanionSearchRegistry.collectSettings();
  const coldKeySet = new Set(coldSettings.map(e => `${e.group}|${e.section}|${e.field}`));
  const absorbedColdKeys = [
    "busy_reply_gate_enabled",
    "enable_group_nsfw_private_fallback",
    "enable_llm_proactive_persona_judge",
    "proactive_persona_judge_exempt_purposes",
    "proactive_persona_judge_cache_minutes",
    "group_wakeup_question_enabled",
    "group_wakeup_image_enabled",
    "group_wakeup_cold_group_enabled",
    "group_interject_reply_now_threshold",
  ];
  for (const field of absorbedColdKeys) {
    assert.equal(coldKeySet.has(`decision.laya|laya|${field}`), true, `Absorbed Hub field must exist in cold-start search catalog: ${field}`);
  }
  // Loading laya-control-center.js afterwards must deduplicate cleanly with ZERO duplicate group|section|field keys
  vm.runInContext(readPage("laya-control-center.js"), coldCtx, { filename: "laya-control-center.js" });
  const warmSettings = coldWin.CompanionSearchRegistry.collectSettings();
  const warmKeys = warmSettings.map(e => `${e.group}|${e.section}|${e.field}`);
  assert.equal(new Set(warmKeys).size, warmKeys.length, "Cold + warm merge must produce zero duplicate group|section|field entries");

  // 0b) CSS cascade check: models-page.css reduced-motion media query appears AFTER .model-laya-notice-cta base rule
  const modelsCss = readPage("models-page.css");
  const noticeCtaBaseIdx = modelsCss.indexOf(".model-laya-notice-cta{appearance:");
  const lastReducedMotion = modelsCss.lastIndexOf("@media (prefers-reduced-motion:reduce)");
  assert.ok(noticeCtaBaseIdx >= 0 && lastReducedMotion > noticeCtaBaseIdx, "models-page.css @media (prefers-reduced-motion:reduce) must appear after .model-laya-notice-cta base rule");

  const srv = await startDualZoneFixtureServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));

    await page.goto(`${srv.origin}/harness`, { waitUntil: "networkidle" });
    await page.evaluate(() => {
      window.CompanionLayaControlCenter.unmount();
      window.__showView("models", { modelsTab: "laya" });
    });
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(100);

    // 1) ONNX busy mutex + stale GET host-options rollback immunity
    srv.rpcControls.gateOnnxPost = true;
    srv.rpcControls.onnxPostWaiters.length = 0;
    srv.rpcControls.onnxPostTokens.length = 0;
    srv.rpcControls.onnxPostReturnToken = "tok-fresh-after-onnx";
    const onnxMutexRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const inp = ws.querySelector("[data-laya-onnx-dir]");
      inp.value = "/opt/models/onnx-protected";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector("[data-laya-onnx-save]").click();
      await new Promise(r => setTimeout(r, 30));
      // Trigger external config-changed event while onnxBusy === true (must NOT trigger layaRefresh / stale GET!)
      window.dispatchEvent(new CustomEvent("companion:config-changed", { detail: { source: "laya-control-center", domain: "laya" } }));
      await new Promise(r => setTimeout(r, 30));
      return {
        refreshDisabledDuringOnnxBusy: Boolean(ws.querySelector("[data-laya-refresh]")?.disabled),
        saveLayaDisabledDuringOnnxBusy: Boolean(ws.querySelector("[data-laya-save]")?.disabled),
        decideDisabledDuringOnnxBusy: Boolean(ws.querySelector("[data-laya-decide]")?.disabled),
        breakerDisabledDuringOnnxBusy: Boolean(ws.querySelector("[data-laya-breaker-reset]")?.disabled),
      };
    });
    assert.equal(onnxMutexRes.refreshDisabledDuringOnnxBusy, true, "Refresh must be disabled while onnxBusy");
    assert.equal(onnxMutexRes.decideDisabledDuringOnnxBusy, true, "Decide button must be disabled while onnxBusy");
    assert.equal(onnxMutexRes.breakerDisabledDuringOnnxBusy, true, "Breaker reset must be disabled while onnxBusy");
    assert.equal(srv.rpcControls.onnxPostWaiters.length, 1);

    // Release ONNX POST -> verify saved value & fresh token survive cleanly on consecutive save
    srv.rpcControls.onnxPostWaiters[0]();
    srv.rpcControls.gateOnnxPost = false;
    await page.waitForTimeout(160);
    const afterOnnxSaveRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const inp = ws.querySelector("[data-laya-onnx-dir]");
      const savedVal = inp.value;
      inp.value = "/opt/models/onnx-protected-2";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector("[data-laya-onnx-save]").click();
      return { savedVal };
    });
    await page.waitForTimeout(160);
    srv.rpcControls.onnxPostReturnToken = "";
    assert.equal(afterOnnxSaveRes.savedVal, "/opt/models/onnx-protected");
    assert.equal(srv.rpcControls.onnxPostTokens[1], "tok-fresh-after-onnx", "Fresh edit_token must not be clobbered by stale GET");

    // 2) maybeFlushPendingRepeatCardFocus stale rAF immunity across unmount/remount
    const repeatRafRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const focusAnchor = document.querySelector('[data-shell-section="appearance"]');
      // Trigger group_repeat jump from laya tab -> queues rAF(locateRepeatModelCard)
      ws.querySelector('[data-laya-focus-card="group_repeat"]').click();
      // Synchronously unmount & remount fn tab before rAF runs, and focus unrelated shell button
      window.CompanionModelsPage.unmount();
      window.__highlights.length = 0;
      window.__showView("models", { modelsTab: "fn" });
      focusAnchor.focus();
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const card = document.querySelector("#modelWorkspace [data-repeat-model-card]");
      return {
        activeInsideRepeatCard: Boolean(card && card.contains(document.activeElement)),
        highlightedRepeatCard: window.__highlights.includes("repeat-card"),
      };
    });
    assert.equal(repeatRafRes.activeInsideRepeatCard, false, "Stale maybeFlushPendingRepeatCardFocus rAF must NOT steal focus after remount");
    assert.equal(repeatRafRes.highlightedRepeatCard, false, "Stale maybeFlushPendingRepeatCardFocus rAF must NOT highlight card after remount");

    // 3) Dialog padding click parity (ev.target === dialog inside bounds) preserves staged nav on BOTH Engine Room and Hub!
    await page.evaluate(() => {
      window.CompanionModelsPage.unmount();
      window.__showView("models", { modelsTab: "laya" });
    });
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(80);
    const enginePaddingRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const dlg = document.getElementById("confirmationDialog");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      const timeoutEl = ws.querySelector('[data-laya-field="timeout_seconds"]');
      timeoutEl.value = "37";
      timeoutEl.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector('[data-laya-business-handoff] [data-laya-dual-jump="hub"]').click();
      const confirmPromise = window.CompanionConfirm({
        title: "有未保存改动",
        message: "确认离开模型页？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        onConfirm: () => window.CompanionModelsPage.discardChanges(),
      });
      const rect = dlg.getBoundingClientRect();
      // Click <dialog> padding inside bounding rect -> real confirmation-dialog.js keeps dialog open, so staged nav MUST survive!
      dlg.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: rect.left + 4, clientY: rect.top + 4 }));
      const stillOpen = dlg.open;
      document.getElementById("confirmationAccept").click();
      const confirmed = await confirmPromise;
      window.CompanionModelsPage.unmount();
      const nav = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { stillOpen, confirmed, navTo: nav?.to || null };
    });
    assert.equal(enginePaddingRes.stillOpen, true);
    assert.equal(enginePaddingRes.confirmed, true);
    assert.equal(enginePaddingRes.navTo, "hub", "Clicking dialog padding inside bounds must NOT clear Engine Room staged nav");

    await page.evaluate(() => window.__showView("hub"));
    await page.locator('#layaControlCenter [data-laya-hub-row="group_voluntary_silence_enabled"]').waitFor({ state: "visible", timeout: 10000 });
    const hubPaddingRes = await page.evaluate(async () => {
      const rootEl = document.getElementById("layaControlCenter");
      const guard = window.CompanionPageGuards.get("laya-control-center");
      const dlg = document.getElementById("confirmationDialog");
      window.__CompanionLayaDualZoneNav = null;
      window.__blockNav = true;
      rootEl.querySelector('[data-laya-hub-switch="group_voluntary_silence_enabled"][data-laya-hub-value="false"]').click();
      rootEl.querySelector("[data-laya-hub-open-conn]").click();
      const confirmPromise = window.CompanionConfirm({
        title: "有未保存改动",
        message: "确认离开控制中心？",
        confirmText: "放弃改动并离开",
        cancelText: "留在此页",
        onConfirm: () => guard.discard(),
      });
      const rect = dlg.getBoundingClientRect();
      dlg.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: rect.left + 4, clientY: rect.top + 4 }));
      const stillOpen = dlg.open;
      document.getElementById("confirmationAccept").click();
      const confirmed = await confirmPromise;
      window.CompanionLayaControlCenter.unmount();
      const nav = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { stillOpen, confirmed, navTo: nav?.to || null };
    });
    assert.equal(hubPaddingRes.stillOpen, true);
    assert.equal(hubPaddingRes.confirmed, true);
    assert.equal(hubPaddingRes.navTo, "models", "Clicking dialog padding inside bounds must NOT clear Hub staged nav");

    // 4) Early unmount during async loading (focused === false) MUST clear ghost breadcrumb on BOTH Engine Room and Hub!
    srv.rpcDelays.layaMs = 200;
    srv.rpcDelays.replyGetMs = 200;
    const earlyLeaveRes = await page.evaluate(async () => {
      // Engine Room early leave while /laya GET is still loading
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "hub", fromLabel: "Laya 控制中心", to: "models",
        focusSelector: '[data-laya-field="mode"]', reason: "早离测试",
      });
      window.__showView("models", { modelsTab: "laya" });
      await new Promise(r => setTimeout(r, 25));
      window.CompanionModelsPage.unmount();
      const navAfterModelsEarlyLeave = window.__CompanionLayaDualZoneNav;

      // Hub early leave while /reply GET is still loading
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "models", fromLabel: "Laya 判断（引擎机房）", to: "hub",
        focusSelector: '[data-laya-hub-row="group_repeat_decision_engine"]', reason: "早离测试",
      });
      window.__showView("hub");
      await new Promise(r => setTimeout(r, 25));
      window.CompanionLayaControlCenter.unmount();
      const navAfterHubEarlyLeave = window.__CompanionLayaDualZoneNav;
      return { navAfterModelsEarlyLeave, navAfterHubEarlyLeave };
    });
    await page.waitForTimeout(240);
    srv.rpcDelays.layaMs = 0;
    srv.rpcDelays.replyGetMs = 0;
    assert.equal(earlyLeaveRes.navAfterModelsEarlyLeave, null, "Unmounting Engine Room during async loading must clear unconsumed DualZoneNav");
    assert.equal(earlyLeaveRes.navAfterHubEarlyLeave, null, "Unmounting Hub during async loading must clear unconsumed DualZoneNav");

    assert.deepEqual(pageErrors, [], `Runtime page errors: ${pageErrors.join("; ")}`);
    await context.close();
  } finally {
    await browser.close();
    await srv.close();
  }
});

test("12. Real Chromium E2E + Full Cold Search: 100% cold decision.laya recall, reset breaker/mm draft preservation, onnxBusy secret mutex, unapproved unmount breadcrumb cleanup, focusTask rAF guard, 390px notice wrap, and preset enum normalization", { skip: !chromium }, async () => {
  // 1) Full 100% cold-start coverage for ALL warm decision.laya entries (0 missing, 0 misroutes, 0 duplicates)
  const coldWin = {
    document: { querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, removeEventListener() {}, documentElement: { dataset: {} } },
    addEventListener() {}, removeEventListener() {},
    CompanionProduct: { hosted: () => true, identity: () => ({ installation_id: "i", operator_id: "o" }), selection: () => ({}), role: () => null, target: () => null, targets: () => [] },
    CompanionPageGuards: { register: () => () => {}, dirty: () => [] },
    CompanionToast() {},
    lucide: { createIcons() {} },
  };
  const coldCtx = vm.createContext({
    window: coldWin, globalThis: coldWin, document: coldWin.document,
    console, Math, Date, JSON, Object, Array, Map, Set, RegExp, Number, String, Boolean, Promise, URLSearchParams, setTimeout, clearTimeout,
  });
  coldCtx.window = coldWin; coldWin.window = coldWin;
  vm.runInContext(readPage("search-catalog.generated.js"), coldCtx, { filename: "search-catalog.generated.js" });
  vm.runInContext(readPage("search-engine.js"), coldCtx, { filename: "search-engine.js" });
  coldWin.CompanionSearchRegistry.setCatalog(coldWin.CompanionStaticSearchCatalog, "static");
  const coldAll = coldWin.CompanionSearchRegistry.collectSettings();
  const coldKeySet = new Set(coldAll.map(e => `${e.group}|${e.section}|${e.field}`));
  const coldIdx = coldWin.CompanionSearchEngine.prepare(coldAll);

  // Key fields that previously had zero cold hits or misrouted to unrelated pages
  for (const q of [
    "group_interject_style_preset",
    "group_interject_dynamic_decay_enabled",
    "private_debounce_semantic_mode",
    "passive_cadence_engine",
    "voice_gate_engine",
    "sticker_gate_engine",
    "visual_gate_engine",
    "memory_companion_laya",
    "laya_advanced_thresholds",
    "harassment.judge_threshold",
  ]) {
    const hits = coldWin.CompanionSearchEngine.search(coldIdx, q, { limit: 10 });
    assert.ok(
      hits.some(h => { const it = h.item || h.entry; return it?.group === "decision.laya" && it?.field === q; }),
      `Cold search for "${q}" must hit decision.laya|${q}; got: ${hits.slice(0, 3).map(h => { const it = h.item || h.entry; return `${it?.group}|${it?.field}`; }).join(", ")}`
    );
  }

  // Cold-start decision.harassment must route to #decisionWorkspace (matching warm decision-page.js)
  // and MUST NOT duplicate #layaControlCenter hits for judge_enabled / 防骚扰边界语义分诊 / judge_threshold
  for (const q of ["judge_enabled", "防骚扰边界语义分诊", "judge_threshold"]) {
    const hits = coldWin.CompanionSearchEngine.search(coldIdx, q, { limit: 10 });
    const items = hits.map(h => h.item || h.entry).filter(Boolean);
    const hubHits = items.filter(it => it.location?.root === "#layaControlCenter" && (it.field === "judge_enabled" || it.field === "harassment.judge_threshold" || it.field === "judge_threshold"));
    const sameFieldHubHits = hubHits.filter(it => (q === "judge_threshold" ? it.field.includes("judge_threshold") : it.field === "judge_enabled"));
    assert.equal(
      sameFieldHubHits.length,
      1,
      `Cold search for "${q}" must return exactly 1 #layaControlCenter entry (no duplicate Hub hits); got: ${sameFieldHubHits.map(it => `${it.group}|${it.field}`).join(", ")}`
    );
    const guardHit = items.find(it => it.group === "decision.harassment");
    assert.ok(guardHit, `Cold search for "${q}" should still expose decision.harassment entry`);
    assert.equal(guardHit.location?.root, "#decisionWorkspace", `Cold decision.harassment must target #decisionWorkspace (not #layaControlCenter)`);
    assert.equal(guardHit.location?.decisionView, "guard");
    assert.equal(guardHit.location?.subtab, "guard");
    assert.equal(guardHit.location?.scopeRequirement, "private");
  }

  // Load laya-control-center.js + decision-page.js warm -> assert 100% cold/warm parity for decision.laya & decision.harassment
  vm.runInContext(readPage("laya-control-center.js"), coldCtx, { filename: "laya-control-center.js" });
  vm.runInContext(readPage("decision-page.js"), coldCtx, { filename: "decision-page.js" });
  const warmAll = coldWin.CompanionSearchRegistry.collectSettings();
  const warmDecisionLaya = warmAll.filter(e => e.group === "decision.laya");
  const missingCold = warmDecisionLaya.filter(e => !coldKeySet.has(`${e.group}|${e.section}|${e.field}`));
  assert.deepEqual(
    Array.from(missingCold, e => e.field),
    [],
    `All ${warmDecisionLaya.length} decision.laya entries must exist in cold start`
  );
  for (const field of ["judge_enabled", "judge_threshold"]) {
    const coldH = coldAll.find(e => e.group === "decision.harassment" && e.field === field);
    const warmH = warmAll.find(e => e.group === "decision.harassment" && e.field === field);
    assert.ok(coldH && warmH, `Both cold and warm must have decision.harassment|${field}`);
    assert.equal(coldH.location?.root, warmH.location?.root, `Cold/warm root must match for decision.harassment|${field}`);
    assert.equal(coldH.location?.decisionView, warmH.location?.decisionView, `Cold/warm decisionView must match for decision.harassment|${field}`);
    assert.equal(coldH.location?.subtab, warmH.location?.subtab, `Cold/warm subtab must match for decision.harassment|${field}`);
  }
  const warmKeys = warmAll.map(e => `${e.group}|${e.section}|${e.field}`);
  assert.equal(new Set(warmKeys).size, warmKeys.length, "Cold + warm merge must have zero duplicate keys");

  // Enum whitelist normalization for group_interject_style_preset
  const norm = coldWin.CompanionLayaControlCenter._helpers.normalizeSwitchValue;
  assert.equal(norm({ id: "group_interject_style_preset", kind: "enum" }, "balanced"), "classic");
  assert.equal(norm({ id: "group_interject_style_preset", kind: "enum" }, ""), "classic");
  assert.equal(norm({ id: "group_interject_style_preset", kind: "enum" }, "tsundere_restrained"), "tsundere_restrained");

  const srv = await startDualZoneFixtureServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));

    await page.goto(`${srv.origin}/harness`, { waitUntil: "networkidle" });
    await page.evaluate(() => {
      window.CompanionLayaControlCenter.unmount();
      window.__showView("models", { modelsTab: "laya" });
    });
    await page.locator("#modelWorkspace .model-laya-main-card").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(100);

    // 2) layaResetBreaker & layaResetMultimodalCache preserve dirty draft (timeout_seconds + api_key)
    const draftPreserveRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const timeoutEl = ws.querySelector('[data-laya-field="timeout_seconds"]');
      const keyEl = ws.querySelector("#laya-secret-api_key");
      timeoutEl.value = "99";
      timeoutEl.dispatchEvent(new Event("input", { bubbles: true }));
      keyEl.value = "sk-unsaved-secret";
      keyEl.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector("[data-laya-breaker-reset]").click();
      await new Promise(r => setTimeout(r, 120));
      const afterBreaker = {
        timeout: ws.querySelector('[data-laya-field="timeout_seconds"]')?.value,
        apiKey: ws.querySelector("#laya-secret-api_key")?.value,
        dirty: window.CompanionModelsPage.isDirty(),
      };
      ws.querySelector("[data-laya-mm-reset]").click();
      await new Promise(r => setTimeout(r, 120));
      const afterMm = {
        timeout: ws.querySelector('[data-laya-field="timeout_seconds"]')?.value,
        apiKey: ws.querySelector("#laya-secret-api_key")?.value,
        dirty: window.CompanionModelsPage.isDirty(),
      };
      window.CompanionModelsPage.discardChanges();
      return { afterBreaker, afterMm };
    });
    assert.equal(draftPreserveRes.afterBreaker.timeout, "99", "layaResetBreaker must preserve unsaved timeout_seconds draft");
    assert.equal(draftPreserveRes.afterBreaker.apiKey, "sk-unsaved-secret", "layaResetBreaker must preserve unsaved api_key draft");
    assert.equal(draftPreserveRes.afterBreaker.dirty, true);
    assert.equal(draftPreserveRes.afterMm.timeout, "99", "layaResetMultimodalCache must preserve unsaved timeout_seconds draft");
    assert.equal(draftPreserveRes.afterMm.apiKey, "sk-unsaved-secret", "layaResetMultimodalCache must preserve unsaved api_key draft");
    assert.equal(draftPreserveRes.afterMm.dirty, true);

    // 3) l.onnxBusy disables layaSecretField controls & blocks layaApplyPreset
    srv.rpcControls.gateOnnxPost = true;
    srv.rpcControls.onnxPostWaiters.length = 0;
    const secretMutexRes = await page.evaluate(async () => {
      const ws = document.getElementById("modelWorkspace");
      const inp = ws.querySelector("[data-laya-onnx-dir]");
      inp.value = "/opt/models/onnx-secret-lock";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector("[data-laya-onnx-save]").click();
      await new Promise(r => setTimeout(r, 35));
      // Programmatic input event while onnxBusy MUST be ignored (cannot mutate onnxDirDraft or enable save)
      inp.value = "/opt/models/mutated-during-busy";
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      return {
        apiKeyDisabled: Boolean(ws.querySelector("#laya-secret-api_key")?.disabled),
        clearApiKeyDisabled: Boolean(ws.querySelector('[data-laya-field="clear_api_key"]')?.disabled),
        fbApiKeyDisabled: Boolean(ws.querySelector("#laya-secret-fallback_api_key")?.disabled),
        presetDisabled: Boolean(ws.querySelector("[data-laya-preset]")?.disabled),
        onnxSaveDisabledDuringBusy: Boolean(ws.querySelector("[data-laya-onnx-save]")?.disabled),
      };
    });
    srv.rpcControls.onnxPostWaiters[0]?.();
    srv.rpcControls.gateOnnxPost = false;
    await page.waitForTimeout(140);
    const onnxDirAfterBusy = await page.evaluate(() => document.querySelector("#modelWorkspace [data-laya-onnx-dir]")?.value || "");
    assert.equal(secretMutexRes.apiKeyDisabled, true, "#laya-secret-api_key must be disabled while onnxBusy");
    assert.equal(secretMutexRes.clearApiKeyDisabled, true, "clear_api_key checkbox must be disabled while onnxBusy");
    assert.equal(secretMutexRes.fbApiKeyDisabled, true, "#laya-secret-fallback_api_key must be disabled while onnxBusy");
    assert.equal(secretMutexRes.presetDisabled, true, "Laya preset buttons must be disabled while onnxBusy");
    assert.equal(secretMutexRes.onnxSaveDisabledDuringBusy, true, "ONNX save button must stay disabled on programmatic input while onnxBusy");
    assert.equal(onnxDirAfterBusy, "/opt/models/onnx-secret-lock", "Programmatic ONNX input while onnxBusy must not clobber saved draft");

    // 4) Unapproved pending unmount clears existing incoming breadcrumb on BOTH Engine Room and Hub
    const unapprovedCleanupRes = await page.evaluate(async () => {
      // Engine Room: incoming nav to:"models", dirty, click dual-jump (approved=false), unmount directly -> MUST clear nav!
      window.CompanionModelsPage.unmount();
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "hub", fromLabel: "Laya 控制中心", to: "models", reason: "from-hub",
      });
      window.__blockNav = true;
      window.__showView("models", { modelsTab: "laya" });
      await new Promise(r => setTimeout(r, 80));
      const ws = document.getElementById("modelWorkspace");
      const timeoutEl = ws.querySelector('[data-laya-field="timeout_seconds"]');
      timeoutEl.value = "44";
      timeoutEl.dispatchEvent(new Event("input", { bubbles: true }));
      ws.querySelector('[data-laya-business-handoff] [data-laya-dual-jump="hub"]').click();
      window.CompanionModelsPage.unmount();
      const navAfterModelsUnapproved = window.__CompanionLayaDualZoneNav;

      // Hub: incoming nav to:"hub", dirty, click dual-jump (approved=false), unmount directly -> MUST clear nav!
      window.CompanionLayaControlCenter.recordDualZoneJump({
        from: "models", fromLabel: "Laya 判断（引擎机房）", to: "hub", reason: "from-models",
      });
      window.__showView("hub");
      await new Promise(r => setTimeout(r, 80));
      const rootEl = document.getElementById("layaControlCenter");
      rootEl.querySelector('[data-laya-hub-switch="group_voluntary_silence_enabled"][data-laya-hub-value="false"]').click();
      rootEl.querySelector("[data-laya-hub-open-conn]").click();
      window.CompanionLayaControlCenter.unmount();
      const navAfterHubUnapproved = window.__CompanionLayaDualZoneNav;
      window.__blockNav = false;
      return { navAfterModelsUnapproved, navAfterHubUnapproved };
    });
    assert.equal(unapprovedCleanupRes.navAfterModelsUnapproved, null, "Unmounting Engine Room with unapproved pending nav must still clear old incoming breadcrumb");
    assert.equal(unapprovedCleanupRes.navAfterHubUnapproved, null, "Unmounting Hub with unapproved pending nav must still clear old incoming breadcrumb");

    // 5) focusTask() stale rAF guard: unmount + remount laya tab before rAF runs -> ZERO stale focus/toast
    const focusTaskRafRes = await page.evaluate(async () => {
      window.__showView("models", { modelsTab: "laya" });
      await new Promise(r => setTimeout(r, 80));
      const toasts = [];
      const origToast = window.CompanionToast;
      window.CompanionToast = msg => toasts.push(msg);
      const focusAnchor = document.querySelector('[data-shell-section="appearance"]');
      document.querySelector('#modelWorkspace [data-laya-focus-task="proactive.judge"]').click();
      // Immediately unmount and remount laya tab before rAF runs
      window.CompanionModelsPage.unmount();
      window.__showView("models", { modelsTab: "laya" });
      focusAnchor.focus();
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      window.CompanionToast = origToast;
      return {
        stayedOnAnchor: document.activeElement === focusAnchor,
        toastCount: toasts.length,
      };
    });
    assert.equal(focusTaskRafRes.stayedOnAnchor, true, "Stale focusTask rAF must NOT steal focus after unmount/remount");
    assert.equal(focusTaskRafRes.toastCount, 0, "Stale focusTask rAF must NOT fire stale toast after unmount/remount");

    // 6) Mobile 390x844 justReady .model-notice wraps cleanly (notice text span NOT crushed to ~84px!)
    await page.setViewportSize({ width: 390, height: 844 });
    await page.evaluate(async () => {
      window.CompanionModelsPage.discardChanges();
      window.CompanionModelsPage.unmount();
      window.__showView("models", { modelsTab: "laya" });
    });
    await page.locator("#modelWorkspace [data-laya-test]:not([disabled])").waitFor({ state: "visible", timeout: 10000 });
    await page.evaluate(() => document.querySelector("#modelWorkspace [data-laya-test]").click());
    await page.locator("#modelWorkspace .model-laya-notice-cta").waitFor({ state: "visible", timeout: 10000 });
    const mobileNoticeRes = await page.evaluate(() => {
      const notice = document.querySelector("#modelWorkspace .model-laya-pane .model-notice");
      const span = notice?.querySelector("span");
      const cta = notice?.querySelector(".model-laya-notice-cta");
      const style = notice ? getComputedStyle(notice) : null;
      return {
        flexWrap: style?.flexWrap || "",
        noticeWidth: notice ? Math.round(notice.getBoundingClientRect().width) : 0,
        spanWidth: span ? Math.round(span.getBoundingClientRect().width) : 0,
        ctaHeight: cta ? Math.round(cta.getBoundingClientRect().height) : 0,
        overflowPx: Math.max(0, Math.round(document.documentElement.scrollWidth - document.documentElement.clientWidth)),
      };
    });
    assert.equal(mobileNoticeRes.flexWrap, "wrap", ".model-laya-pane .model-notice must enable flex-wrap: wrap");
    assert.ok(mobileNoticeRes.spanWidth >= 220, `Mobile notice text span must not be crushed (got ${mobileNoticeRes.spanWidth}px)`);
    assert.ok(mobileNoticeRes.ctaHeight >= 44, `Mobile CTA button must meet >=44px touch target (got ${mobileNoticeRes.ctaHeight}px)`);
    assert.equal(mobileNoticeRes.overflowPx, 0, `Mobile 390px viewport must have 0px overflow (got ${mobileNoticeRes.overflowPx}px)`);

    // 7) ALL Hub -> Engine Room buttons rendered via renderJumpButton() emit data-laya-dual-jump="models",
    //    record breadcrumb on click, and stage dirty-leave nav when Hub is dirty
    await page.setViewportSize({ width: 1440, height: 900 });
    srv.layaState.supports_multimodal = false;
    srv.layaState.endpoint_configured = true;
    await page.evaluate(async () => {
      window.CompanionModelsPage.unmount();
      window.CompanionLayaControlCenter.clearDualZoneNav();
      window.__showView("hub");
    });
    await page.locator('#layaControlCenter [data-laya-hub-row="turn_intent_bundle_enabled"]').waitFor({ state: "visible", timeout: 10000 });
    const hubJumpAudit = await page.evaluate(() => {
      const rootEl = document.getElementById("layaControlCenter");
      const allModelsButtons = [...rootEl.querySelectorAll('button[data-manage="models"][data-manage-subtab="laya"]:not([data-laya-return-back])')];
      const missingDualJump = allModelsButtons.filter(b => b.dataset.layaDualJump !== "models").map(b => b.textContent.trim());
      const bundleBtn = rootEl.querySelector('[data-laya-hub-row="turn_intent_bundle_enabled"] button[data-manage="models"][data-manage-subtab="laya"]');
      const mmBtn = rootEl.querySelector('[data-laya-auto-gate="image_review_gate"] button[data-manage="models"][data-manage-subtab="laya"]');
      return {
        totalModelsButtons: allModelsButtons.length,
        missingDualJump,
        bundleHasDualJump: bundleBtn?.dataset.layaDualJump === "models",
        mmHasDualJump: mmBtn?.dataset.layaDualJump === "models",
      };
    });
    assert.ok(hubJumpAudit.totalModelsButtons >= 5, "Hub must render Engine Room jump buttons");
    assert.deepEqual(hubJumpAudit.missingDualJump, [], `Every Hub -> Engine Room button must emit data-laya-dual-jump="models"; missing: ${hubJumpAudit.missingDualJump.join(", ")}`);
    assert.equal(hubJumpAudit.bundleHasDualJump, true, "turn_intent_bundle_enabled jump must carry data-laya-dual-jump=models");
    assert.equal(hubJumpAudit.mmHasDualJump, true, "image_review_gate multimodalJump must carry data-laya-dual-jump=models");

    // Check not_ready auto-gates also emit data-laya-dual-jump="models"
    srv.layaState.endpoint_configured = false;
    await page.evaluate(async () => {
      await window.CompanionLayaControlCenter.refresh();
    });
    const notReadyAudit = await page.evaluate(() => {
      const rootEl = document.getElementById("layaControlCenter");
      const notReadyBtns = [...rootEl.querySelectorAll('[data-laya-auto-gate] button[data-manage="models"][data-manage-subtab="laya"]')];
      return {
        count: notReadyBtns.length,
        allDualJump: notReadyBtns.length > 0 && notReadyBtns.every(b => b.dataset.layaDualJump === "models"),
      };
    });
    assert.equal(notReadyAudit.allDualJump, true, `All ${notReadyAudit.count} not_ready gate buttons must emit data-laya-dual-jump="models"`);

    // Clicking turn_intent_bundle_enabled 「连接与调优」 opens Engine Room WITH return breadcrumb
    srv.layaState.endpoint_configured = true;
    await page.evaluate(() => {
      document.querySelector('#layaControlCenter [data-laya-hub-row="turn_intent_bundle_enabled"] button[data-manage="models"][data-manage-subtab="laya"]').click();
    });
    await page.locator("#modelWorkspace [data-laya-return-back]").waitFor({ state: "visible", timeout: 10000 });
    const returnBackText = await page.locator("#modelWorkspace [data-laya-return-back]").textContent();
    assert.ok(returnBackText.includes("Laya 控制中心"), `Clicking turn_intent_bundle_enabled jump must show return breadcrumb; got: ${returnBackText}`);

    assert.deepEqual(pageErrors, [], `Runtime page errors: ${pageErrors.join("; ")}`);
    await context.close();
  } finally {
    await browser.close();
    await srv.close();
  }
});
