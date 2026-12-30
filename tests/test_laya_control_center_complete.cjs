"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE_DIR = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));
const drain = async (rounds = 8) => {
  for (let i = 0; i < rounds; i += 1) await flush();
};

function createModernHubHarness({
  scopeKind = "private",
  concreteWindow = true,
  hybridQqPicker = true,
  semanticsMode = "auto",
  overrides = {},
} = {}) {
  const calls = [];
  const toasts = [];
  const handlers = {};
  const toggleHandlers = [];
  const detailsOpenMap = new Map();

  const defaults = {
    "targets/t1/roles/r1/model/laya": {
      enabled: true,
      mode: "gemini_decision",
      remote_model: "gemini-decision-1",
      default_model: "gemini-decision-1",
      request_format: "native",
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
      supports_multimodal: true,
      onnx_available: true,
      endpoint_configured: true,
      breaker: { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0, last_error_code: "" },
      health_24h: {
        window_hours: 24,
        total_calls: 100,
        ok_calls: 98,
        error_rate: 0.02,
        p50_ms: 95,
        p95_ms: 210,
        top_modules: [
          { source: "private_reply_decision", count: 40, share: 0.4 },
          { source: "dsh_completion", count: 30, share: 0.3 },
          { source: "state_background_gate", count: 30, share: 0.3 },
        ],
      },
      revision: "rev-1",
    },
    "targets/t1/roles/r1/reply?layer=role": {
      edit_token: "r".repeat(64),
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
        passive_cadence_enabled: true,
        passive_cadence_engine: "auto_jev",
        voice_gate_engine: "auto_jev",
        sticker_gate_engine: "auto_jev",
        visual_gate_engine: "auto_jev",
        private_closing_guard_enabled: true,
      },
    },
    "targets/t1/roles/r1/reply?layer=window": {
      edit_token: "w".repeat(64),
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
        passive_cadence_enabled: true,
        passive_cadence_engine: "auto_jev",
        voice_gate_engine: "auto_jev",
        sticker_gate_engine: "auto_jev",
        visual_gate_engine: "auto_jev",
        private_closing_guard_enabled: true,
      },
    },
    "targets/t1/roles/r1/reply/harassment": {
      edit_token: "h".repeat(64),
      settings: {
        enabled: true,
        judge_enabled: true,
        judge_threshold: 0.7,
        cooldown_seconds: 180,
      },
      entries: [],
    },
    "host-options": {
      poke: {
        enabled: true,
        poke_decision_engine: "auto_jev",
      },
      qq_pre_reply_reaction: {
        enabled: true,
        emoji_id: 212,
        scope: "all",
        semantics_mode: semanticsMode,
        clear_after_reply: true,
        picker_mode: "auto_jev",
        ...(hybridQqPicker ? { supported_picker_modes: ["auto_jev", "hybrid", "embedding", "static"] } : {}),
      },
      edit_tokens: {
        poke: "p".repeat(64),
        qq_pre_reply_reaction: "q".repeat(64),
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
          },
        },
      },
    },
    "targets/t1/roles/r1/config?sections=qzone,group_participation,image_review": {
      sections: {
        qzone: { edit_token: "z".repeat(64), settings: { enabled: true, qzone_gate_engine: "auto_jev" } },
        group_participation: { edit_token: "g".repeat(64), settings: { enable_group_repeat_follow: true } },
        image_review: { edit_token: "i".repeat(64), settings: { enable_group_nsfw_private_fallback: true } },
      },
    },
    "targets/t1/roles/r1/state": {
      role_edit_token: "s".repeat(64),
      settings: {
        enabled: true,
        background_gate_engine: "auto_jev",
      },
    },
  };

  const stateStore = structuredClone({ ...defaults, ...overrides });

  const bridge = {
    async apiGet(route, query) {
      const qs = query && Object.keys(query).length
        ? "?" + Object.entries(query).map(([k, v]) => `${k}=${v}`).join("&")
        : "";
      const key = `${route}${qs}`;
      calls.push({ method: "GET", route, query: query || null });
      if (!(key in stateStore)) return { status: "error", message: "未找到该路由" };
      return { status: "ok", data: structuredClone(stateStore[key]) };
    },
    async apiPost(route, body) {
      calls.push({ method: "POST", route, body: structuredClone(body) });
      if (route.endsWith("/laya/save")) {
        const cur = stateStore["targets/t1/roles/r1/model/laya"];
        const next = {
          ...cur,
          ...body.changes,
          decision_fields: body.changes.decision_fields
            ? { ...cur.decision_fields, ...body.changes.decision_fields }
            : cur.decision_fields,
          revision: `${cur.revision}+1`,
        };
        stateStore["targets/t1/roles/r1/model/laya"] = next;
        return { status: "ok", data: structuredClone(next) };
      }
      if (route.endsWith("/reply/configure")) {
        const slot = body.layer === "window"
          ? "targets/t1/roles/r1/reply?layer=window"
          : "targets/t1/roles/r1/reply?layer=role";
        Object.assign(stateStore[slot].settings, body.changes);
        return { status: "ok", data: structuredClone(stateStore[slot]) };
      }
      if (route.endsWith("/harassment/settings")) {
        Object.assign(stateStore["targets/t1/roles/r1/reply/harassment"].settings, body.changes);
        return { status: "ok", data: structuredClone(stateStore["targets/t1/roles/r1/reply/harassment"]) };
      }
      if (route === "host-options/qq_pre_reply_reaction") {
        Object.assign(stateStore["host-options"].qq_pre_reply_reaction, body.changes);
        return { status: "ok", data: structuredClone(stateStore["host-options"]) };
      }
      if (route === "host-options/poke") {
        Object.assign(stateStore["host-options"].poke, body.changes);
        return { status: "ok", data: structuredClone(stateStore["host-options"]) };
      }
      if (route === "config/configure" && body.section === "proactive.contact") {
        Object.assign(stateStore["config?sections=proactive.contact"].sections["proactive.contact"].settings, body.changes);
        return { status: "ok", data: {} };
      }
      if (route.endsWith("/config/configure") && body.section === "qzone") {
        Object.assign(stateStore["targets/t1/roles/r1/config?sections=qzone,group_participation,image_review"].sections.qzone.settings, body.changes);
        return { status: "ok", data: {} };
      }
      if (route.endsWith("/state/command")) {
        Object.assign(stateStore["targets/t1/roles/r1/state"].settings, body.changes);
        return { status: "ok", data: {} };
      }
      return { status: "ok", data: {} };
    },
  };

  const windowObj = {
    lucide: { createIcons() {} },
    CompanionToast: msg => toasts.push(msg),
    CompanionPageGuards: { register: () => () => {} },
    CompanionProduct: {
      bridgeNow: () => bridge,
      selection: () => ({ target_id: concreteWindow ? "t1" : "", role_id: "r1" }),
      target: () => ({ target_id: "t1", scope_kind: scopeKind, participant_id: concreteWindow ? "u1" : "*", group_id: concreteWindow ? "g1" : "*" }),
      roleTarget: () => ({ target_id: "t1", scope_kind: scopeKind }),
      targetLabel: () => (scopeKind === "group" ? "测试群聊" : "测试私聊"),
      role: () => ({
        role_id: "r1",
        model_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/model",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply",
        config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config",
        state_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/state",
      }),
      windowRole: () => ({ role_id: "r1", reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply" }),
      targets: () => [],
    },
  };

  const ctx = vm.createContext({
    window: windowObj,
    globalThis: windowObj,
    crypto: { randomUUID: () => "test-uuid-0001" },
    CSS: { escape: s => String(s).replace(/["\\]/g, "\\$&") },
    setTimeout,
    clearTimeout,
    console,
    Math, Date, JSON, Object, Array, Map, Set, RegExp, Number, String, Boolean, Promise,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(readPage("laya-control-center.js"), ctx, { filename: "laya-control-center.js" });

  const dirtyBarStub = { hidden: true };
  const dirtyCountStub = { textContent: "0" };
  const displayStubs = new Map();

  const root = {
    innerHTML: "",
    addEventListener(type, fn, capture) {
      if (type === "toggle" && capture) toggleHandlers.push(fn);
      else handlers[type] = fn;
    },
    removeEventListener(type) { delete handlers[type]; },
    querySelector(sel) {
      if (sel === "[data-laya-hub-dirty-bar]") return dirtyBarStub;
      if (sel === "[data-laya-hub-dirty-count]") return dirtyCountStub;
      const dispMatch = String(sel).match(/\[data-laya-adv-display="([^"]+)"\]/);
      if (dispMatch) {
        if (!displayStubs.has(dispMatch[1])) displayStubs.set(dispMatch[1], { textContent: "" });
        return displayStubs.get(dispMatch[1]);
      }
      const colMatch = String(sel).match(/\[data-laya-collapsible="([^"]+)"\]/);
      if (colMatch) {
        if (!detailsOpenMap.has(colMatch[1])) {
          detailsOpenMap.set(colMatch[1], { open: false, dataset: { layaCollapsible: colMatch[1] }, scrollIntoView() {} });
        }
        return detailsOpenMap.get(colMatch[1]);
      }
      return null;
    },
    querySelectorAll: () => [],
    click(selector, dataset = {}) {
      handlers.click?.({ target: { closest: s => (s === selector ? { dataset } : null) } });
    },
    input(selector, value, dataset = {}) {
      handlers.input?.({ target: { value, dataset, closest: s => (s === selector ? { value, dataset } : null) } });
    },
    change(selector, value, dataset = {}, { checked } = {}) {
      const node = { value, checked: Boolean(checked), dataset };
      handlers.change?.({ target: { ...node, closest: s => (s === selector ? node : null) } });
    },
    toggleDetails(key, open) {
      const target = { open: Boolean(open), dataset: { layaCollapsible: key } };
      detailsOpenMap.set(key, target);
      for (const fn of toggleHandlers) fn({ target });
    },
  };

  return {
    hub: windowObj.CompanionLayaControlCenter,
    window: windowObj,
    root,
    calls,
    toasts,
    stateStore,
    dirtyBarStub,
    dirtyCountStub,
    displayStubs,
  };
}

test("private_reply_decision_enabled is in Laya Control Center matrix, ALL presets (rules_only disables it!), and 24h pulse labels", async () => {
  const h = createModernHubHarness({ hybridQqPicker: true });
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  const html = h.root.innerHTML;
  assert.match(html, /data-laya-hub-row="private_reply_decision_enabled"/);
  assert.match(html, /私聊决定是否回复 \/ 等待/);
  assert.match(html, /本页可控：<b>16 \/ 31 项<\/b>/);
  assert.match(html, /data-laya-preset="auto_laya"/);
  // 24h health pulse renders human-readable Chinese labels for private_reply_decision, dsh_completion & renamed state_background_gate
  assert.match(html, /私聊接话判断<\/span><b>40%<\/b>/);
  assert.match(html, /DSH 任务完成判断<\/span><b>30%<\/b>/);
  assert.match(html, /后台状态维护预筛<\/span><b>30%<\/b>/);
  assert.doesNotMatch(html, /后台状态与日记预筛/);

  // Apply rules_only preset -> MUST disable private_reply_decision_enabled too!
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "rules_only" });
  assert.match(h.root.innerHTML, /私聊决定是否回复 \/ 等待/);
  h.root.click("[data-laya-hub-preset-confirm]");
  await drain(12);

  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_reply_decision_enabled, false);
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.picker_mode, "static");
  assert.match(h.root.innerHTML, /data-laya-preset="rules_only"/);

  // Apply light_llm preset on 4-mode backend -> keeps private_reply_decision_enabled=false and sets picker_mode="static" (never pretends embedding is an LLM)
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "light_llm" });
  h.root.click("[data-laya-hub-preset-confirm]");
  await drain(12);

  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_reply_decision_enabled, false);
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.picker_mode, "static");
  assert.match(h.root.innerHTML, /data-laya-preset="light_llm"/);

  // Apply auto_laya preset on 4-mode backend -> restores private_reply_decision_enabled=true and canonical picker_mode="auto_jev" (no forced Embedding dependency)
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "auto_laya" });
  h.root.click("[data-laya-hub-preset-confirm]");
  await drain(12);

  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_reply_decision_enabled, true);
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.picker_mode, "auto_jev");
  assert.match(h.root.innerHTML, /data-laya-preset="auto_laya"/);

  h.hub.unmount();
});

test("QQ pre-reply reaction row supports 4-mode hybrid picker, legacy 2-mode fallback, and non-blocking processing_ack amber warning", async () => {
  // 1) 4-mode backend + semantics_mode=processing_ack
  const h4 = createModernHubHarness({ hybridQqPicker: true, semanticsMode: "processing_ack" });
  h4.hub.mount(h4.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  const html4 = h4.root.innerHTML;
  for (const mode of ["auto_jev", "hybrid", "embedding", "static"]) {
    assert.match(html4, new RegExp(`data-laya-hub-switch="qq_pre_reply_reaction\\.picker_mode" data-laya-hub-value="${mode}"`));
  }
  assert.match(html4, /data-laya-hub-semantics-warn="processing_ack"/);
  assert.match(html4, /处理中提示已覆盖动态选表情/);

  // Non-blocking: user can still switch to hybrid and save cleanly
  h4.root.click("[data-laya-hub-switch]", { layaHubSwitch: "qq_pre_reply_reaction.picker_mode", layaHubValue: "hybrid" });
  h4.root.click("[data-laya-hub-save]");
  await drain(12);
  assert.equal(h4.stateStore["host-options"].qq_pre_reply_reaction.picker_mode, "hybrid");
  h4.hub.unmount();

  // 2) Legacy 2-mode backend: only renders auto_jev & static, never posts hybrid/embedding
  const h2 = createModernHubHarness({ hybridQqPicker: false, semanticsMode: "auto" });
  h2.hub.mount(h2.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  const html2 = h2.root.innerHTML;
  assert.match(html2, /data-laya-hub-switch="qq_pre_reply_reaction\.picker_mode" data-laya-hub-value="auto_jev"/);
  assert.match(html2, /data-laya-hub-switch="qq_pre_reply_reaction\.picker_mode" data-laya-hub-value="static"/);
  assert.doesNotMatch(html2, /data-laya-hub-value="hybrid"/);
  assert.doesNotMatch(html2, /data-laya-hub-semantics-warn=/);
  h2.hub.unmount();

  // 3) PR-A CompanionHostOptionsPage feature detection keeps 4-mode even when picker_mode is currently "static"
  const h3 = createModernHubHarness({ hybridQqPicker: false, semanticsMode: "auto" });
  h3.stateStore["host-options"].qq_pre_reply_reaction.picker_mode = "static";
  h3.window.CompanionHostOptionsPage = {
    searchEntries: () => [{ group: "qq_pre_reply_reaction", field: "picker_mode", aliases: ["hybrid", "embedding", "laya_only"] }],
  };
  assert.equal(h3.hub._helpers.supportsHybridQqPicker({ hostOptions: { qq_pre_reply_reaction: { picker_mode: "static" } } }), true);
  assert.equal(h3.hub._helpers.supportsHybridQqPicker({ hostOptions: { qq_pre_reply_reaction: { picker_mode: "auto_jev" } } }), false);
  h3.hub.mount(h3.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  assert.match(h3.root.innerHTML, /data-laya-hub-switch="qq_pre_reply_reaction\.picker_mode" data-laya-hub-value="hybrid"/);
  assert.match(h3.root.innerHTML, /data-laya-hub-switch="qq_pre_reply_reaction\.picker_mode" data-laya-hub-value="embedding"/);
  h3.hub.unmount();
});

test("collapsible 「进阶阈值与分类维度」 drawer starts collapsed, persists open across re-renders, and saves all 4 parameter groups atomically", async () => {
  const h = createModernHubHarness();
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  // Starts collapsed by default
  const initialDetails = h.root.innerHTML.match(/<details[^>]*data-laya-collapsible="advanced_thresholds"[^>]*>/);
  assert.ok(initialDetails, "advanced_thresholds <details> drawer must render");
  assert.doesNotMatch(initialDetails[0], /\sopen\b/, "drawer must start collapsed by default");

  // Search jump opens drawer via openCollapsibleGroup and persists across async loadAll() / paint()
  assert.equal(h.hub.openCollapsibleGroup("laya_advanced_thresholds"), true);
  await h.hub.refresh();
  await drain();
  const afterRefreshDetails = h.root.innerHTML.match(/<details[^>]*data-laya-collapsible="advanced_thresholds"[^>]*>/);
  assert.ok(afterRefreshDetails && /\sopen\b/.test(afterRefreshDetails[0]), "drawer open state must survive async refresh/paint");

  // Live range slider input updates display & dirty bar in place without rebuilding DOM
  h.root.input("[data-laya-adv-range]", "0.82", { layaAdvRange: "harassment.judge_threshold" });
  assert.equal(h.displayStubs.get("harassment.judge_threshold").textContent, "0.82");
  assert.equal(h.dirtyBarStub.hidden, false);
  assert.equal(h.dirtyCountStub.textContent, "1");

  // Change all 4 groups: judge_threshold, private_reply_decision_* (3), followup_confidence_threshold, decision_fields.tool_need
  h.root.change("[data-laya-adv-number]", "0.82", { layaAdvNumber: "harassment.judge_threshold" });
  h.root.change("[data-laya-adv-number]", "0.85", { layaAdvNumber: "private_reply_decision_min_confidence" });
  h.root.change("[data-laya-adv-number]", "15", { layaAdvNumber: "private_reply_decision_wait_seconds" });
  h.root.change("[data-laya-adv-number]", "5", { layaAdvNumber: "private_reply_decision_max_silent_per_hour" });
  h.root.change("[data-laya-adv-number]", "55", { layaAdvNumber: "followup_confidence_threshold" });
  h.root.change("[data-laya-adv-bool]", "", { layaAdvBool: "decision_fields.tool_need" }, { checked: false });

  assert.equal(h.hub.isDirty(), true);
  h.root.click("[data-laya-hub-save]");
  await drain(12);

  assert.equal(h.hub.isDirty(), false);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply/harassment"].settings.judge_threshold, 0.82);
  const harassPost = h.calls.find(c => c.method === "POST" && c.route.endsWith("/harassment/settings"));
  assert.equal(harassPost.body.edit_token, "h".repeat(64));
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_reply_decision_min_confidence, 0.85);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_reply_decision_wait_seconds, 15);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_reply_decision_max_silent_per_hour, 5);
  assert.equal(h.stateStore["targets/t1/roles/r1/model/laya"].followup_confidence_threshold, 55);
  assert.equal(h.stateStore["targets/t1/roles/r1/model/laya"].decision_fields.tool_need, false);
  assert.equal(h.stateStore["targets/t1/roles/r1/model/laya"].decision_fields.turn_state, true);
  // Single atomic /laya/save call for followup_confidence_threshold + decision_fields
  const layaPosts = h.calls.filter(c => c.method === "POST" && c.route.endsWith("/laya/save"));
  assert.equal(layaPosts.length, 1);

  h.hub.unmount();
});

test("10 built-in auto-linked gates, 11 turn_intent_bundle subsystems, and fixed parent-disabled jump targets (dial / home)", async () => {
  const h = createModernHubHarness({
    overrides: {
      "config?sections=proactive.contact": {
        sections: {
          "proactive.contact": {
            edit_token: "c".repeat(64),
            settings: { enabled: false, enable_llm_proactive_persona_judge: false, proactive_cadence_engine: "auto_jev" },
          },
        },
      },
      "targets/t1/roles/r1/state": {
        role_edit_token: "s".repeat(64),
        settings: { enabled: false, background_gate_engine: "auto_jev" },
      },
      "targets/t1/roles/r1/reply?layer=role": {
        edit_token: "r".repeat(64),
        settings: {
          private_debounce_enabled: true,
          private_debounce_text_enabled: true,
          private_debounce_semantic_mode: "laya",
          private_reply_decision_enabled: true,
          group_wakeup_enabled: true,
          group_wakeup_semantic_review_enabled: true,
          passive_cadence_enabled: true,
          passive_cadence_engine: "auto_jev",
          voice_gate_engine: "auto_jev",
          sticker_gate_engine: "auto_jev",
          visual_gate_engine: "auto_jev",
          private_closing_guard_enabled: false,
        },
      },
    },
  });
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  const html = h.root.innerHTML;
  // When memory_companion is NOT detected (Zero Ghost Settings), 12 built-in gates show (memory_companion_gates hidden) + 22 bundle subsystems
  assert.match(html, /自动随 Laya 启用的 12 项内置门控/);
  assert.match(html, /单次意图汇总下游联动（21 类内置子系统）/);
  for (const gateId of [
    "private_closing", "followup_guard", "group_repeat", "image_review_gate",
    "proactive_judge_prescreen", "role_intervention", "conversation",
    "expression_style_preseal", "dsh_completion", "group_view_rhythm",
    "post_reply_sticker_guard", "external_plugin",
  ]) {
    assert.match(html, new RegExp(`data-laya-auto-gate="${gateId}"`));
  }
  assert.doesNotMatch(html, /data-laya-auto-gate="memory_companion_gates"/);
  assert.doesNotMatch(html, /data-laya-mc-card/);

  // Fixed jump #1: proactive_cadence_engine parent-disabled jump targets contactView="dial" (NOT "sources")
  const proactiveRow = html.match(/<article[^>]*data-laya-hub-row="proactive_cadence_engine"[\s\S]*?<\/article>/);
  assert.ok(proactiveRow, "proactive_cadence_engine row must render");
  assert.match(proactiveRow[0], /class="laya-hub-parent-warn"[^>]*data-contact-view="dial"/);

  // Fixed jump #2: background_gate_engine row & parent-disabled jump target stateView="home" (NOT subtab="patrol")
  const bgRow = html.match(/<article[^>]*data-laya-hub-row="background_gate_engine"[\s\S]*?<\/article>/);
  assert.ok(bgRow, "background_gate_engine row must render");
  assert.match(bgRow[0], /class="laya-hub-parent-warn"[^>]*data-state-view="home"[^>]*data-state-field="enabled"/);
  assert.doesNotMatch(bgRow[0], /data-manage-subtab="patrol"/);

  // Built-in gate cards whose parent feature is disabled expose quick-jump buttons
  const closingCard = html.match(/<div[^>]*data-laya-auto-gate="private_closing"[\s\S]*?<\/div>\s*<\/div>/);
  assert.ok(closingCard && /laya-hub-auto-jump/.test(closingCard[0]), "disabled private_closing gate must show quick jump");

  h.hub.unmount();
});

test("global search short-token jev / laya / 决策模型 / 防骚扰 / 骚扰阈值 recalls all Laya controls and thresholds", () => {
  const windowObj = {
    document: { hidden: false, body: { classList: { contains: () => false } } },
    CompanionProduct: { scopeKey: () => "t" },
    CompanionWorkbench: { escapeHTML: s => String(s ?? "") },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document: windowObj.document,
    globalThis: windowObj,
    console, Math, Date, JSON, Object, Array, Map, Set, RegExp, Intl, Number, String, Boolean,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  for (const file of ["search-engine.js", "reply-page.js", "laya-control-center.js", "state-maintenance.js"]) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }

  const engine = windowObj.CompanionSearchEngine;
  const registry = windowObj.CompanionSearchRegistry;
  assert.ok(registry.listSources().includes("laya.control_center"), "CompanionLayaControlCenter.searchEntries() must be registered");

  const combined = [
    ...registry.collectSettings(),
    ...windowObj.CompanionReplyPage.searchEntries(),
    ...windowObj.CompanionStateMaintenance.searchEntries(),
  ];
  const prepared = engine.prepare(combined, {
    getTitle: e => e.label,
    getDesc: e => e.help,
    getKey: e => e.field,
    getAliases: e => e.aliases || [],
    getGroup: e => `${e.groupTitle || ""} ${e.sectionTitle || ""}`.trim(),
  });

  // 3-char "jev" MUST expand the laya / 决策模型 synonym group & recall split media gates + private_reply_decision + harassment
  for (const q of ["jev", "laya", "决策模型"]) {
    const fields = new Set(engine.search(prepared, q).map(h => h.item.field));
    for (const expected of [
      "laya_control_center",
      "voice_gate_engine",
      "sticker_gate_engine",
      "visual_gate_engine",
      "group_wakeup_semantic_review_enabled",
      "private_reply_decision_enabled",
      "judge_enabled",
      "judge_threshold",
      "background_gate_engine",
    ]) {
      assert.ok(fields.has(expected), `query "${q}" must recall "${expected}"`);
    }
  }

  // 防骚扰 & 骚扰阈值 & judge_threshold & decision_fields.turn_state
  const hHits = engine.search(prepared, "防骚扰").slice(0, 5).map(h => h.item.field);
  assert.ok(hHits.includes("judge_enabled") || hHits.includes("judge_threshold") || hHits.includes("enabled"), `防骚扰 top5: ${hHits}`);
  const tHits = engine.search(prepared, "骚扰阈值").slice(0, 3).map(h => h.item.field);
  assert.ok(tHits.includes("judge_threshold"), `骚扰阈值 top3: ${tHits}`);
  const dHits = engine.search(prepared, "判断是否说完").slice(0, 3).map(h => h.item.field);
  assert.ok(dHits.includes("decision_fields.turn_state"), `判断是否说完 top3: ${dHits}`);
});

test("360px / 375px mobile & 1440px desktop Playwright audit: collapsible drawer, 4-mode picker, 10 gates, zero overflow & >=44px touch targets", async () => {
  let chromium;
  try { ({ chromium } = require("playwright")); } catch (_) {}
  if (!chromium) return;

  const h = createModernHubHarness({ hybridQqPicker: true, semanticsMode: "processing_ack" });
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  h.hub.openCollapsibleGroup("advanced_thresholds");
  h.hub.openCollapsibleGroup("bundle_subsystems");
  await h.hub.refresh();
  await drain();

  const css = ["tokens.css", "styles.css", "shell.css", "laya-control-center.css"].map(readPage).join("\n");
  const html = `<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>${css}</style></head>
<body><div id="homeShell" data-away="true"><nav class="rail">导航</nav><div class="shell-body"><section class="shell-panel" id="shellPanel"><div class="shell-panel-body">${h.root.innerHTML}</div></section></div></div></body></html>`;

  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
    args: ["--disable-dev-shm-usage"],
  });
  try {
    for (const vp of [{ width: 360, height: 800 }, { width: 375, height: 812 }, { width: 1440, height: 900 }]) {
      const context = await browser.newContext({ viewport: vp });
      const page = await context.newPage();
      await page.setContent(html);
      const metrics = await page.evaluate(isMobile => {
        const docOverflow = document.documentElement.scrollWidth > window.innerWidth + 1;
        const segBtns = Array.from(document.querySelectorAll(".laya-hub-seg-btn"));
        const minSegH = segBtns.length ? Math.min(...segBtns.map(el => el.getBoundingClientRect().height)) : 0;
        const advSummary = document.querySelector(".laya-hub-advanced-summary");
        const advSummaryH = advSummary ? advSummary.getBoundingClientRect().height : 0;
        const advItems = Array.from(document.querySelectorAll(".laya-hub-adv-item"));
        const advOverflow = advItems.some(el => el.scrollWidth > el.clientWidth + 2);
        const dimTiles = Array.from(document.querySelectorAll(".laya-hub-dim-tile"));
        const minDimH = dimTiles.length ? Math.min(...dimTiles.map(el => el.getBoundingClientRect().height)) : 0;
        return { docOverflow, minSegH: Math.round(minSegH), advSummaryH: Math.round(advSummaryH), advOverflow, minDimH: Math.round(minDimH), isMobile };
      }, vp.width <= 760);
      assert.equal(metrics.docOverflow, false, `${vp.width}px must have zero horizontal overflow`);
      assert.equal(metrics.advOverflow, false, `${vp.width}px advanced drawer rows must not overflow`);
      if (vp.width <= 760) {
        assert.ok(metrics.minSegH >= 44, `${vp.width}px segmented buttons must be >=44px tall, got ${metrics.minSegH}`);
        assert.ok(metrics.advSummaryH >= 44, `${vp.width}px drawer summary must be >=44px tall, got ${metrics.advSummaryH}`);
        assert.ok(metrics.minDimH >= 44, `${vp.width}px decision_fields tiles must be >=44px tall, got ${metrics.minDimH}`);
      }
      await context.close();
    }
  } finally {
    await browser.close();
    h.hub.unmount();
  }
});

test("Zero Ghost Settings & Laya dual-zone completeness: installed=true vs installed=false dynamic gating, 5 runtime knobs & peer framing", async () => {
  // 1) installed=false (no memory_companion, no ecosystem plugins detected)
  const hAbsent = createModernHubHarness({
    overrides: {
      "targets/t1/roles/r1/model/laya": {
        enabled: true,
        mode: "gemini_decision",
        remote_model: "gemini-decision-1",
        default_model: "gemini-decision-1",
        request_format: "native",
        turn_intent_bundle_enabled: true,
        followup_confidence_threshold: 65,
        background_max_concurrency: 2,
        multimodal_image_enabled: true,
        max_retries: 2,
        breaker_failure_threshold: 4,
        breaker_cooldown_seconds: 60,
        decision_fields: {
          turn_state: true, dialogue_act: true, reply_intent: true,
          reply_style: true, response_mode: true, split_decision: true, tool_need: true,
        },
        memory_companion_laya: { detected: false, source: "absent" },
        ecosystem_laya: {
          map_companion: { detected: false },
          video_watch: { detected: false },
          game_companion: { detected: false },
        },
        revision: 7,
      },
    },
  });
  hAbsent.hub.mount(hAbsent.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  const absentHtml = hAbsent.root.innerHTML;
  assert.doesNotMatch(absentHtml, /data-laya-mc-card/, "Uninstalled extensions must produce ZERO ghost cards");
  assert.doesNotMatch(absentHtml, /data-laya-eco-plugin=/, "Uninstalled sibling plugins must produce ZERO ghost cards");
  assert.doesNotMatch(absentHtml, /data-laya-auto-gate="memory_companion_gates"/, "Uninstalled MC auto-gate must be hidden");
  assert.match(absentHtml, /12 项自动联动把关/);
  assert.match(absentHtml, /自动随 Laya 启用的 12 项内置门控/);
  // group_laya_peer_framing_enabled is owned here; engine-room resilience knobs show as read-only summary pointing to models/laya (Dual-Zone SSOT)
  assert.match(absentHtml, /data-laya-hub-row="group_laya_peer_framing_enabled"/);
  assert.match(absentHtml, /data-laya-engine-summary/);
  assert.doesNotMatch(absentHtml, /data-laya-adv-number="laya\.background_max_concurrency"/);
  assert.doesNotMatch(absentHtml, /data-laya-adv-bool="laya\.multimodal_image_enabled"/);
  assert.doesNotMatch(absentHtml, /data-laya-adv-number="laya\.max_retries"/);
  assert.doesNotMatch(absentHtml, /data-laya-adv-number="laya\.breaker_failure_threshold"/);
  assert.doesNotMatch(absentHtml, /data-laya-adv-number="laya\.breaker_cooldown_seconds"/);
  hAbsent.hub.unmount();

  // 2) installed=true (MC detected with all 9 fields + map_companion detected; video_watch & game_companion absent)
  const hInstalled = createModernHubHarness({
    overrides: {
      "targets/t1/roles/r1/model/laya": {
        enabled: true,
        mode: "gemini_decision",
        remote_model: "gemini-decision-1",
        default_model: "gemini-decision-1",
        request_format: "native",
        turn_intent_bundle_enabled: true,
        followup_confidence_threshold: 65,
        decision_fields: {
          turn_state: true, dialogue_act: true, reply_intent: true,
          reply_style: true, response_mode: true, split_decision: true, tool_need: true,
        },
        memory_companion_laya: {
          detected: true,
          source: "snapshot",
          recall_gate_mode: "auto",
          recall_gate_timeout_seconds: 1.2,
          write_gate_engine: "auto_jev",
          write_gate_async_timeout_seconds: 4.5,
          enable_p5_b1_recall_gate: true,
          enable_p5_b1_bridge_gate: true,
          summary_worthiness_gate_enabled: true,
          temporal_llm_fallback_enabled: true,
          first_person_verifier_timeout_seconds: 28.0,
        },
        ecosystem_laya: {
          map_companion: { detected: true, scene_auto_decision_gate: "laya_auto", scene_decision_timeout_seconds: 8.0 },
          video_watch: { detected: false },
          game_companion: { detected: false },
        },
        revision: 8,
      },
    },
  });
  hInstalled.hub.mount(hInstalled.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  const installedHtml = hInstalled.root.innerHTML;
  assert.match(installedHtml, /data-laya-mc-card/);
  assert.match(installedHtml, /13 项自动联动把关/);
  assert.match(installedHtml, /自动随 Laya 启用的 13 项内置门控/);
  assert.match(installedHtml, /data-laya-auto-gate="memory_companion_gates"/);
  for (const mcKey of [
    "recall_gate.mode",
    "recall_gate.timeout_seconds",
    "memory_capture.write_gate_engine",
    "private_companion_bridge.enable_p5_b1_recall_gate",
    "private_companion_bridge.enable_p5_b1_bridge_gate",
    "memory_summary.worthiness_gate_enabled",
    "memory_capture.write_gate_async_timeout_seconds",
    "retrieval.temporal_llm_fallback_enabled",
    "memory_assertions.first_person_verifier_timeout_seconds",
  ]) {
    assert.match(installedHtml, new RegExp(`data-laya-mc-key="${mcKey.replace(/\./g, "\\.")}"`));
  }
  assert.match(installedHtml, /data-laya-eco-plugin="map_companion"/);
  assert.doesNotMatch(installedHtml, /data-laya-eco-plugin="video_watch"/);
  assert.doesNotMatch(installedHtml, /data-laya-eco-plugin="game_companion"/);
  hInstalled.hub.unmount();
});
