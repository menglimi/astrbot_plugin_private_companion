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

function createHubHarness({
  scopeKind = "private",
  concreteWindow = true,
  responses = {},
  failRoutes = {},
  failPostRoutes = {},
} = {}) {
  const calls = [];
  const toasts = [];
  const handlers = {};
  const registeredGuards = new Map();

  const defaults = {
    "targets/t1/roles/r1/model/laya": {
      enabled: true,
      mode: "gemini_decision",
      remote_model: "gemini-decision-1",
      default_model: "gemini-decision-1",
      request_format: "native",
      turn_intent_bundle_enabled: false,
      supports_multimodal: true,
      onnx_available: true,
      endpoint_configured: true,
      breaker: { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0, last_error_code: "" },
      health_24h: {
        window_hours: 24,
        total_calls: 50,
        ok_calls: 48,
        error_rate: 0.04,
        p50_ms: 112,
        p95_ms: 268,
        top_modules: [
          { source: "turn_intent_bundle", count: 24, share: 0.48 },
          { source: "expression_style_preseal", count: 16, share: 0.32 },
          { source: "state_background_gate", count: 10, share: 0.2 },
        ],
      },
      revision: 3,
    },
    "targets/t1/roles/r1/reply?layer=role": {
      edit_token: "r".repeat(64),
      settings: {
        private_debounce_enabled: true,
        private_debounce_semantic_mode: "off",
        group_wakeup_enabled: true,
        group_wakeup_semantic_review_enabled: false,
        passive_cadence_enabled: true,
        passive_cadence_engine: "rules_only",
        multimodal_gate_engine: "rules_only",
        private_closing_guard_enabled: true,
        unrelated_reply_flag: "keep-me",
      },
    },
    "targets/t1/roles/r1/reply?layer=window": {
      edit_token: "w".repeat(64),
      settings: {
        private_debounce_enabled: true,
        private_debounce_semantic_mode: "off",
        group_wakeup_enabled: true,
        group_wakeup_semantic_review_enabled: false,
        passive_cadence_enabled: true,
        passive_cadence_engine: "rules_only",
        multimodal_gate_engine: "rules_only",
        private_closing_guard_enabled: true,
        unrelated_reply_flag: "keep-window",
      },
    },
    "targets/t1/roles/r1/reply/harassment": {
      settings: {
        enabled: true,
        judge_enabled: false,
        cooldown_seconds: 180,
      },
      entries: [],
    },
    "host-options": {
      poke: {
        enabled: true,
        poke_decision_engine: "rules_only",
        trigger_probability: 0.3,
      },
      qq_pre_reply_reaction: {
        enabled: true,
        emoji_id: 212,
        scope: "all",
        clear_after_reply: true,
        picker_mode: "static",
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
            proactive_cadence_engine: "rules_only",
            max_contacts_24h: 6,
          },
        },
      },
    },
    "targets/t1/roles/r1/config?sections=qzone,group_participation,image_review": {
      sections: {
        qzone: {
          edit_token: "z".repeat(64),
          settings: {
            enabled: true,
            qzone_gate_engine: "rules_only",
          },
        },
        group_participation: {
          edit_token: "g".repeat(64),
          settings: {
            enable_group_repeat_follow: true,
          },
        },
        image_review: {
          edit_token: "i".repeat(64),
          settings: {
            enable_group_nsfw_private_fallback: true,
          },
        },
      },
    },
    "targets/t1/roles/r1/state": {
      role_edit_token: "s".repeat(64),
      settings: {
        enabled: true,
        background_gate_engine: "rules_only",
      },
    },
    "POST:targets/t1/roles/r1/model/laya/dry-run": {
      scope_kind: "private",
      text_preview: "等下我再发个图",
      mode: "gemini_decision",
      enabled: true,
      total_latency_ms: 142,
      modules: [
        {
          module: "private_debounce",
          label: "私聊补话判断",
          verdict: "等待补充",
          tone: "wait",
          summary: "检测到后续发图意图，建议延长等待",
          confidence: 0.91,
          latency_ms: 58,
          engine: "laya",
          fallback_reason: "",
          skipped_reason: "",
        },
        {
          module: "harassment_guard",
          label: "防骚扰语义分诊",
          verdict: "正常放行",
          tone: "allow",
          summary: "普通日常交流",
          confidence: 0.97,
          latency_ms: 41,
          engine: "laya",
          fallback_reason: "",
          skipped_reason: "",
        },
        {
          module: "private_closing",
          label: "私聊自然收尾",
          verdict: "保持对话",
          tone: "silence",
          summary: "非道别语境",
          confidence: null,
          latency_ms: 1,
          engine: "rules",
          fallback_reason: "",
          skipped_reason: "rules_only",
        },
      ],
      bundle_comparison: {
        bundled: { status: "ok", latency_ms: 82, calls: 1, heads: ["turn_posture", "turn_tone", "media_request", "memory_recall_need"], answers: {}, fallback_reason: "" },
        split: { status: "ok", latency_ms: 212, calls: 4, heads: ["turn_posture", "turn_tone", "media_request", "memory_recall_need"], answers: {}, fallback_reason: "" },
        saved_calls: 3,
        latency_delta_ms: 130,
      },
    },
  };

  const stateStore = {};
  for (const [k, v] of Object.entries(defaults)) {
    stateStore[k] = structuredClone(Object.hasOwn(responses, k) ? responses[k] : v);
  }
  // Allow shorthand reply override in responses["targets/t1/roles/r1/reply"]
  if (Object.hasOwn(responses, "targets/t1/roles/r1/reply")) {
    stateStore["targets/t1/roles/r1/reply?layer=role"] = structuredClone(responses["targets/t1/roles/r1/reply"]);
    stateStore["targets/t1/roles/r1/reply?layer=window"] = structuredClone(responses["targets/t1/roles/r1/reply"]);
  }

  const routeKey = (route, query) => {
    if (!query || typeof query !== "object") return route;
    const qs = Object.entries(query)
      .map(([k, v]) => `${k}=${v}`)
      .join("&");
    return qs ? `${route}?${qs}` : route;
  };

  const postFailCounters = { ...failPostRoutes };

  const bridge = {
    async apiGet(route, query) {
      const key = routeKey(route, query);
      calls.push({ method: "GET", route, query, key });
      if (Object.hasOwn(failRoutes, key)) {
        const err = failRoutes[key];
        return { status: "error", message: err.message || err, data: { code: err.code || err } };
      }
      if (!Object.hasOwn(stateStore, key)) {
        return { status: "error", message: "未找到该路由", data: { code: "route_not_found" } };
      }
      return { status: "ok", data: structuredClone(stateStore[key]) };
    },
    async apiPost(route, body) {
      calls.push({ method: "POST", route, body: structuredClone(body) });
      const postKey = body?.section ? `${route}#${body.section}` : route;
      const failSpec = postFailCounters[postKey] ?? postFailCounters[route];
      if (failSpec) {
        if (typeof failSpec === "object" && failSpec.once) {
          delete postFailCounters[postKey];
          delete postFailCounters[route];
        }
        const msg = typeof failSpec === "string" ? failSpec : (failSpec.message || "simulated_post_error");
        return { status: "error", message: msg, data: { code: typeof failSpec === "object" ? (failSpec.code || "err") : "err" } };
      }
      if (route === "targets/t1/roles/r1/model/laya/save") {
        const cur = stateStore["targets/t1/roles/r1/model/laya"];
        Object.assign(cur, body.changes);
        cur.revision += 1;
        return { status: "ok", data: structuredClone(cur) };
      }
      if (route === "targets/t1/roles/r1/model/laya/dry-run") {
        const key = "POST:targets/t1/roles/r1/model/laya/dry-run";
        if (stateStore[key] === null) {
          return { status: "error", message: "未找到该路由", data: { code: "route_not_found" } };
        }
        const payload = structuredClone(stateStore[key]);
        payload.scope_kind = body.scope_kind || payload.scope_kind;
        payload.text_preview = body.text || payload.text_preview;
        if (!body.compare_bundle) payload.bundle_comparison = null;
        return { status: "ok", data: payload };
      }
      if (route === "targets/t1/roles/r1/reply/configure") {
        const layer = body.layer === "window" ? "window" : "role";
        const cur = stateStore[`targets/t1/roles/r1/reply?layer=${layer}`];
        if (body.edit_token !== cur.edit_token) {
          return { status: "error", message: "edit_token_conflict", data: { code: "edit_token_conflict" } };
        }
        Object.assign(cur.settings, body.changes);
        cur.edit_token = (layer === "window" ? "W" : "R").repeat(64);
        // Role write also rotates window token to mirror real backend
        if (layer === "role") {
          stateStore["targets/t1/roles/r1/reply?layer=window"].edit_token = "V".repeat(64);
        }
        return { status: "ok", data: { status: structuredClone(cur) } };
      }
      if (route === "targets/t1/roles/r1/reply/harassment/settings") {
        const cur = stateStore["targets/t1/roles/r1/reply/harassment"];
        cur.settings = { ...body.changes };
        return { status: "ok", data: structuredClone(cur) };
      }
      if (route === "host-options/qq_pre_reply_reaction") {
        const cur = stateStore["host-options"];
        Object.assign(cur.qq_pre_reply_reaction, body.changes);
        cur.edit_tokens.qq_pre_reply_reaction = "Q".repeat(64);
        return { status: "ok", data: structuredClone(cur) };
      }
      if (route === "host-options/poke") {
        const cur = stateStore["host-options"];
        Object.assign(cur.poke, body.changes);
        cur.edit_tokens.poke = "P".repeat(64);
        return { status: "ok", data: structuredClone(cur) };
      }
      if (route === "config/configure" && body.section === "proactive.contact") {
        const cur = stateStore["config?sections=proactive.contact"].sections["proactive.contact"];
        Object.assign(cur.settings, body.changes);
        cur.edit_token = "C".repeat(64);
        return { status: "ok", data: { result: { saved: true } } };
      }
      if (route === "targets/t1/roles/r1/config/configure" && body.section === "qzone") {
        const cur = stateStore["targets/t1/roles/r1/config?sections=qzone,group_participation,image_review"].sections.qzone;
        Object.assign(cur.settings, body.changes);
        cur.edit_token = "Z".repeat(64);
        return { status: "ok", data: { result: { saved: true } } };
      }
      if (route === "targets/t1/roles/r1/state/command") {
        const cur = stateStore["targets/t1/roles/r1/state"];
        Object.assign(cur.settings, body.changes);
        cur.role_edit_token = "S".repeat(64);
        return { status: "ok", data: structuredClone(cur) };
      }
      return { status: "error", message: "unexpected_post", data: { code: "unexpected_post" } };
    },
  };

  const targetObj = scopeKind === "group"
    ? { target_id: "t1", scope_kind: "group", group_id: concreteWindow ? "g100" : "*" }
    : { target_id: "t1", scope_kind: "private", participant_id: concreteWindow ? "u1" : "*" };

  const windowObj = {
    lucide: { createIcons() {} },
    CompanionToast: msg => toasts.push(msg),
    CompanionPageGuards: {
      register(id, title, dirty, actions) {
        registeredGuards.set(id, { id, title, dirty, actions });
        return () => registeredGuards.delete(id);
      },
    },
    CompanionProduct: {
      bridgeNow: () => bridge,
      selection: () => ({ target_id: "t1", role_id: "r1" }),
      target: () => targetObj,
      roleTarget: () => ({ target_id: "t1", scope_kind: scopeKind }),
      targetLabel: () => (scopeKind === "group" ? "示例群聊" : "示例私聊"),
      role: () => ({
        role_id: "r1",
        model_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/model",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply",
        config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config",
        state_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/state",
      }),
      windowRole: () => ({
        role_id: "r1",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply",
      }),
      targets: () => [],
    },
  };

  const ctx = vm.createContext({
    window: windowObj,
    globalThis: windowObj,
    crypto: { randomUUID: () => "uuid-" + calls.length },
    setTimeout,
    clearTimeout,
    console,
  });
  ctx.window = windowObj;
  vm.runInContext(readPage("laya-control-center.js"), ctx, { filename: "laya-control-center.js" });

  const sandboxRunBtnStub = { disabled: true };
  const root = {
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener(type) { delete handlers[type]; },
    querySelector(sel) {
      if (sel === "[data-laya-sandbox-run]") return sandboxRunBtnStub;
      return null;
    },
    querySelectorAll: () => [],
    click(selector, dataset = {}) {
      handlers.click?.({
        target: {
          closest: sel => (sel === selector ? { dataset } : null),
        },
      });
    },
    input(selector, value) {
      handlers.input?.({
        target: {
          value,
          closest: sel => (sel === selector ? { value } : null),
        },
      });
    },
    change(selector, checked) {
      handlers.change?.({
        target: {
          checked,
          closest: sel => (sel === selector ? { checked } : null),
        },
      });
    },
    keydown(key) {
      handlers.keydown?.({ key });
    },
  };

  return {
    hub: windowObj.CompanionLayaControlCenter,
    root,
    calls,
    toasts,
    stateStore,
    registeredGuards,
    sandboxRunBtnStub,
  };
}

test("1-click presets open confirmation modal with exact per-layer summary and fan out to all 11 switches including turn_intent_bundle_enabled", async () => {
  const h = createHubHarness();
  h.hub.mount(h.root, {
    scopeKind: "private",
    harassmentApi: "targets/t1/roles/r1/reply/harassment",
  });
  await drain();

  // Initial state matches rules_only across all 12 available switches (29 total slots in legacy multimodal_gate_engine mode; 0 copy-pasted duplicates)
  assert.match(h.root.innerHTML, /data-laya-preset="rules_only"/);
  assert.match(h.root.innerHTML, /本页可控：<b>12 \/ 29 项<\/b>/);
  assert.match(h.root.innerHTML, /单次意图汇总加速/);
  assert.match(h.root.innerHTML, /QQ 消息气泡贴回应（回复前）/);
  assert.match(h.root.innerHTML, /全局与角色默认（推荐）/);
  assert.match(h.root.innerHTML, /仅当前会话覆盖/);

  // Clicking preset opens confirmation modal BEFORE writing anything
  const postsBeforeModal = h.calls.filter(c => c.method === "POST").length;
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "auto_laya" });
  assert.equal(h.calls.filter(c => c.method === "POST").length, postsBeforeModal);
  assert.match(h.root.innerHTML, /data-laya-hub-preset-modal/);
  assert.match(h.root.innerHTML, /将更新：全局 4 项 · 角色默认 7 项/);

  // Cancel closes modal with 0 writes
  h.root.click("[data-laya-hub-preset-cancel]");
  assert.doesNotMatch(h.root.innerHTML, /data-laya-hub-preset-modal/);
  assert.equal(h.calls.filter(c => c.method === "POST").length, postsBeforeModal);

  // Re-open and confirm preset 1: auto_laya
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "auto_laya" });
  h.root.click("[data-laya-hub-preset-confirm]");
  await drain(12);

  assert.match(h.root.innerHTML, /data-laya-preset="auto_laya"/);
  assert.equal(h.stateStore["targets/t1/roles/r1/model/laya"].turn_intent_bundle_enabled, true);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_debounce_semantic_mode, "laya");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.group_wakeup_semantic_review_enabled, true);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.passive_cadence_engine, "auto_jev");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.multimodal_gate_engine, "auto_jev");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.unrelated_reply_flag, "keep-me");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply/harassment"].settings.judge_enabled, true);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply/harassment"].settings.cooldown_seconds, 180);
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.picker_mode, "auto_jev");
  assert.equal(h.stateStore["host-options"].poke.poke_decision_engine, "auto_jev");
  assert.equal(h.stateStore["config?sections=proactive.contact"].sections["proactive.contact"].settings.proactive_cadence_engine, "auto_jev");
  assert.equal(h.stateStore["targets/t1/roles/r1/config?sections=qzone,group_participation,image_review"].sections.qzone.settings.qzone_gate_engine, "auto_jev");
  assert.equal(h.stateStore["targets/t1/roles/r1/state"].settings.background_gate_engine, "auto_jev");
  assert.ok(h.toasts.some(msg => msg.includes("全链路自动优先 Laya（推荐）") && msg.includes("11 项")));

  // Confirm preset 2: light_llm
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "light_llm" });
  h.root.click("[data-laya-hub-preset-confirm]");
  await drain(12);
  assert.match(h.root.innerHTML, /data-laya-preset="light_llm"/);
  assert.equal(h.stateStore["targets/t1/roles/r1/model/laya"].turn_intent_bundle_enabled, false);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.passive_cadence_engine, "llm");
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.picker_mode, "static");

  // Confirm preset 3: rules_only
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "rules_only" });
  h.root.click("[data-laya-hub-preset-confirm]");
  await drain(12);
  assert.match(h.root.innerHTML, /data-laya-preset="rules_only"/);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply/harassment"].settings.judge_enabled, false);

  h.hub.unmount();
});

test("zero cross-scope dead writes: private window routes group-only switch to ROLE, and group window routes private-only switch to ROLE", async () => {
  // 1) Private concrete window switched to 仅当前会话覆盖
  const priv = createHubHarness({ scopeKind: "private", concreteWindow: true });
  priv.hub.mount(priv.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  priv.root.click("[data-laya-hub-scope-mode]", { layaHubScopeMode: "window" });
  await drain();

  assert.match(priv.root.innerHTML, /data-scope-write-mode="window"/);
  assert.match(priv.root.innerHTML, /data-laya-hub-row="private_debounce_semantic_mode"[^>]*data-laya-hub-write-layer="window"/);
  assert.match(priv.root.innerHTML, /data-laya-hub-row="group_wakeup_semantic_review_enabled"[^>]*data-laya-hub-write-layer="role"/);

  // Toggle BOTH private-only and group-only switches together
  priv.root.click("[data-laya-hub-switch]", { layaHubSwitch: "private_debounce_semantic_mode", layaHubValue: "laya" });
  priv.root.click("[data-laya-hub-switch]", { layaHubSwitch: "group_wakeup_semantic_review_enabled", layaHubValue: "true" });
  priv.root.click("[data-laya-hub-save]");
  await drain(12);

  const privReplyPosts = priv.calls.filter(c => c.method === "POST" && c.route.endsWith("/reply/configure"));
  assert.equal(privReplyPosts.length, 2, "must split role and window writes cleanly");
  const rolePost = privReplyPosts.find(p => p.body.layer === "role");
  const winPost = privReplyPosts.find(p => p.body.layer === "window");
  assert.deepEqual(rolePost.body.changes, { group_wakeup_semantic_review_enabled: true });
  assert.deepEqual(winPost.body.changes, { private_debounce_semantic_mode: "laya" });
  // Ensure group-only key NEVER touched window layer!
  assert.equal(priv.stateStore["targets/t1/roles/r1/reply?layer=window"].settings.group_wakeup_semantic_review_enabled, false);
  assert.equal(priv.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.group_wakeup_semantic_review_enabled, true);
  priv.hub.unmount();

  // 2) Group concrete window switched to 仅当前会话覆盖
  const grp = createHubHarness({ scopeKind: "group", concreteWindow: true });
  grp.hub.mount(grp.root, { scopeKind: "group", harassmentApi: "" });
  await drain();

  grp.root.click("[data-laya-hub-scope-mode]", { layaHubScopeMode: "window" });
  await drain();

  assert.match(grp.root.innerHTML, /data-laya-hub-row="group_wakeup_semantic_review_enabled"[^>]*data-laya-hub-write-layer="window"/);
  assert.match(grp.root.innerHTML, /data-laya-hub-row="private_debounce_semantic_mode"[^>]*data-laya-hub-write-layer="role"/);

  grp.root.click("[data-laya-hub-switch]", { layaHubSwitch: "private_debounce_semantic_mode", layaHubValue: "laya" });
  grp.root.click("[data-laya-hub-switch]", { layaHubSwitch: "group_wakeup_semantic_review_enabled", layaHubValue: "true" });
  grp.root.click("[data-laya-hub-save]");
  await drain(12);

  const grpReplyPosts = grp.calls.filter(c => c.method === "POST" && c.route.endsWith("/reply/configure"));
  assert.equal(grpReplyPosts.length, 2);
  assert.deepEqual(grpReplyPosts.find(p => p.body.layer === "role").body.changes, { private_debounce_semantic_mode: "laya" });
  assert.deepEqual(grpReplyPosts.find(p => p.body.layer === "window").body.changes, { group_wakeup_semantic_review_enabled: true });
  // Ensure private-only key NEVER touched group window layer!
  assert.equal(grp.stateStore["targets/t1/roles/r1/reply?layer=window"].settings.private_debounce_semantic_mode, "off");
  assert.equal(grp.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_debounce_semantic_mode, "laya");
  grp.hub.unmount();
});

test("partial save failure offers 仅重试失败项 and retries ONLY the failed section", async () => {
  const h = createHubHarness({
    failPostRoutes: {
      "targets/t1/roles/r1/config/configure#qzone": { once: true, message: "空间配置临时繁忙" },
    },
  });
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  h.root.click("[data-laya-hub-switch]", { layaHubSwitch: "private_debounce_semantic_mode", layaHubValue: "laya" });
  h.root.click("[data-laya-hub-switch]", { layaHubSwitch: "qzone_gate_engine", layaHubValue: "auto_jev" });
  h.root.click("[data-laya-hub-save]");
  await drain(12);

  assert.match(h.root.innerHTML, /仅重试失败项（1）/);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_debounce_semantic_mode, "laya");
  assert.equal(h.stateStore["targets/t1/roles/r1/config?sections=qzone,group_participation,image_review"].sections.qzone.settings.qzone_gate_engine, "rules_only");
  assert.equal(h.hub.isDirty(), true);

  const postsBeforeRetry = h.calls.filter(c => c.method === "POST").length;
  h.root.click("[data-laya-hub-retry-failed]");
  await drain(12);

  const retryPosts = h.calls.filter(c => c.method === "POST").slice(postsBeforeRetry);
  assert.equal(retryPosts.length, 1, "retry must ONLY POST the failed bucket");
  assert.equal(retryPosts[0].route, "targets/t1/roles/r1/config/configure");
  assert.equal(retryPosts[0].body.section, "qzone");
  assert.equal(h.hub.isDirty(), false);
  assert.doesNotMatch(h.root.innerHTML, /仅重试失败项/);

  h.hub.unmount();
});

test("readiness truth checks eliminate fake green badges, flag disabled parents, guard unavailable ONNX, and handle group-only qzone cleanly", async () => {
  // 1) endpoint_configured: false + onnx_available: false + disabled parent switches + group-only qzone disabled
  const h = createHubHarness({
    scopeKind: "group",
    responses: {
      "targets/t1/roles/r1/model/laya": {
        enabled: true,
        mode: "remote",
        endpoint: "",
        endpoint_configured: false,
        supports_multimodal: false,
        onnx_available: false,
        turn_intent_bundle_enabled: true,
        breaker: { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0, last_error_code: "" },
        health_24h: { window_hours: 24, total_calls: 0, ok_calls: 0, error_rate: 0, p50_ms: 0, p95_ms: 0, top_modules: [] },
        revision: 4,
      },
      "targets/t1/roles/r1/reply": {
        edit_token: "r".repeat(64),
        settings: {
          private_debounce_enabled: false,
          private_debounce_semantic_mode: "off",
          group_wakeup_enabled: false,
          group_wakeup_semantic_review_enabled: false,
          passive_cadence_enabled: true,
          passive_cadence_engine: "auto_jev",
          private_closing_guard_enabled: true,
        },
      },
      "targets/t1/roles/r1/config?sections=qzone,group_participation,image_review": {
        sections: {
          qzone: { available: false, disabled: true, reason: "group_only_role_unavailable", settings: {}, edit_token: "" },
          group_participation: { available: true, settings: { enable_group_repeat_follow: true } },
          image_review: { available: true, settings: { enable_group_nsfw_private_fallback: true } },
        },
      },
    },
  });
  h.hub.mount(h.root, { scopeKind: "group", harassmentApi: "" });
  await drain();

  // No fake green when endpoint is not configured!
  assert.match(h.root.innerHTML, /data-laya-readiness="not_ready"/);
  assert.match(h.root.innerHTML, /Laya 未就绪 · 待配置/);
  assert.match(h.root.innerHTML, /data-laya-hub-readiness-warn/);
  assert.doesNotMatch(h.root.innerHTML, /自动生效中/);
  assert.match(h.root.innerHTML, /连接未就绪/);

  // Parent feature disabled badges appear
  assert.match(h.root.innerHTML, /class="laya-hub-parent-warn"[^>]*>父功能未开启 · 去开启/);

  // Group-only role qzone shows clean Chinese label, zero raw English errors
  assert.match(h.root.innerHTML, /纯群聊角色不适用空间配置/);
  assert.doesNotMatch(h.root.innerHTML, /unknown configuration section|group_only_role_unavailable/);

  // Unavailable ONNX guard blocks selecting onnx; when mode is "off"/"laya", no false yellow warning renders
  assert.match(h.root.innerHTML, /data-laya-hub-unready="onnx"/);
  assert.doesNotMatch(h.root.innerHTML, /data-laya-onnx-note="true"/, "must not show false yellow ONNX warning when mode is not onnx");
  assert.doesNotMatch(h.root.innerHTML, /class="laya-hub-subchip"[^>]*>[^<]*本地 ONNX/);
  assert.doesNotMatch(h.root.innerHTML, /class="laya-hub-subchip[^"]*"[^>]*>(?:(?!<\/span>)[\s\S])*<code>/, "subchip must never host prose with <code>");
  h.root.click("[data-laya-hub-switch]", {
    layaHubSwitch: "private_debounce_semantic_mode",
    layaHubValue: "onnx",
    layaHubUnready: "onnx",
  });
  assert.equal(h.hub.isDirty(), false, "clicking unavailable ONNX must not dirty draft");
  assert.match(h.root.innerHTML, /本机尚未安装或未配置本地 ONNX/);

  // Empty 24h pulse renders clean empty state
  assert.match(h.root.innerHTML, /近 24h 暂无 Laya 决策调用记录/);

  h.hub.unmount();

  // 1b) When private_debounce_semantic_mode IS "onnx" while onnx_available is false, the block-flow .laya-hub-subnote renders
  const onnxWarnH = createHubHarness({
    scopeKind: "private",
    responses: {
      "targets/t1/roles/r1/model/laya": {
        enabled: true,
        mode: "gemini_decision",
        endpoint_configured: true,
        supports_multimodal: true,
        onnx_available: false,
        turn_intent_bundle_enabled: true,
        breaker: { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0, last_error_code: "" },
        health_24h: { window_hours: 24, total_calls: 0, ok_calls: 0, error_rate: 0, p50_ms: 0, p95_ms: 0, top_modules: [] },
        revision: 4,
      },
      "targets/t1/roles/r1/reply": {
        edit_token: "r".repeat(64),
        settings: {
          private_debounce_enabled: true,
          private_debounce_semantic_mode: "onnx",
        },
      },
    },
  });
  onnxWarnH.hub.mount(onnxWarnH.root, { scopeKind: "private", harassmentApi: "" });
  await drain();
  assert.match(
    onnxWarnH.root.innerHTML,
    /<p class="laya-hub-subnote" role="note" data-laya-onnx-note="true">本地 ONNX 目录未就绪：请在插件配置 <code>private_debounce_semantic\.model_dir<\/code> 指定含 <code>model\.onnx<\/code> 与 <code>tokenizer\.json<\/code> 的目录/,
  );
  onnxWarnH.hub.unmount();

  // 2) Circuit breaker open overrides green state to warm amber cooldown
  const openH = createHubHarness({
    responses: {
      "targets/t1/roles/r1/model/laya": {
        enabled: true,
        mode: "gemini_decision",
        endpoint_configured: true,
        supports_multimodal: true,
        onnx_available: true,
        turn_intent_bundle_enabled: true,
        breaker: { state: "open", cooldown_remaining_seconds: 27.4, consecutive_failures: 3, last_error_code: "timeout" },
        health_24h: { window_hours: 24, total_calls: 10, ok_calls: 7, error_rate: 0.3, p50_ms: 150, p95_ms: 420, top_modules: [] },
        revision: 5,
      },
    },
  });
  openH.hub.mount(openH.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  assert.match(openH.root.innerHTML, /data-laya-readiness="breaker_open"/);
  assert.match(openH.root.innerHTML, /熔断冷却中 · 28s/);
  assert.doesNotMatch(openH.root.innerHTML, /自动生效中/);
  openH.hub.unmount();
});

test("24h health pulse strip renders P50/P95 latency, success rate, breaker state, and Top-3 Chinese module share bar", async () => {
  const h = createHubHarness();
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  assert.match(h.root.innerHTML, /data-laya-hub-pulse/);
  assert.match(h.root.innerHTML, /P50 \/ P95 耗时 <b>112 \/ 268 ms<\/b>/);
  assert.match(h.root.innerHTML, /成功率 <b>96%<\/b> <small>\(48\/50\)<\/small>/);
  assert.match(h.root.innerHTML, /熔断：正常闭合/);
  assert.match(h.root.innerHTML, /单次意图汇总加速<\/span><b>48%<\/b>/);
  assert.match(h.root.innerHTML, /表达风格预判<\/span><b>32%<\/b>/);
  assert.match(h.root.innerHTML, /后台状态维护预筛<\/span><b>20%<\/b>/);
  const pulseIdx = h.root.innerHTML.indexOf("data-laya-hub-pulse");
  assert.ok(pulseIdx >= 0, "pulse strip must be rendered");
  const pulseEnd = h.root.innerHTML.indexOf("data-laya-hub-presets", pulseIdx);
  const pulseSlice = pulseEnd > pulseIdx ? h.root.innerHTML.slice(pulseIdx, pulseEnd) : h.root.innerHTML.slice(pulseIdx, pulseIdx + 2000);
  assert.doesNotMatch(pulseSlice, /expression_style_preseal|state_background_gate/);
  assert.doesNotMatch(h.root.innerHTML.replace(/<[^>]+>/g, " "), /expression_style_preseal|state_background_gate/);
  h.hub.unmount();
});

test("1-click 试测一句话 sandbox drawer sends zero-side-effect dry-run, renders verdicts + bundle comparison, and degrades gracefully on 404", async () => {
  const h = createHubHarness();
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();

  // Open drawer
  h.root.click("[data-laya-hub-sandbox-open]");
  assert.match(h.root.innerHTML, /data-laya-sandbox-drawer/);
  assert.match(h.root.innerHTML, /等下我再发个图/);
  assert.match(h.root.innerHTML, /晚安啦明天见/);
  assert.match(h.root.innerHTML, /哈哈哈哈笑死我了/);
  assert.match(h.root.innerHTML, /别发表情包了/);

  // Click chip + enable compare_bundle + run dry-run
  h.root.click("[data-laya-sandbox-chip]", { layaSandboxChip: "等下我再发个图", layaSandboxChipScope: "private" });
  h.root.change("[data-laya-sandbox-compare]", true);
  h.root.click("[data-laya-sandbox-run]");
  await drain(8);

  const dryRunPost = h.calls.find(c => c.method === "POST" && c.route.endsWith("/laya/dry-run"));
  assert.ok(dryRunPost, "must call POST {modelRoute}/laya/dry-run");
  assert.deepEqual(dryRunPost.body, {
    text: "等下我再发个图",
    scope_kind: "private",
    compare_bundle: true,
  });
  assert.match(h.root.innerHTML, /laya-sandbox-card is-wait/);
  assert.match(h.root.innerHTML, /laya-sandbox-card is-allow/);
  assert.match(h.root.innerHTML, /laya-sandbox-card is-silence/);
  assert.match(h.root.innerHTML, /等待补充/);
  assert.match(h.root.innerHTML, /置信度 91%/);
  assert.match(h.root.innerHTML, /58 ms/);
  assert.match(h.root.innerHTML, /节省 3 次调用 · 减少耗时 130 ms/);

  // Close with Escape
  h.root.keydown("Escape");
  assert.doesNotMatch(h.root.innerHTML, /data-laya-sandbox-drawer/);
  h.hub.unmount();

  // Graceful degradation on 404
  const legacy = createHubHarness({
    responses: { "POST:targets/t1/roles/r1/model/laya/dry-run": null },
  });
  legacy.hub.mount(legacy.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  legacy.root.click("[data-laya-hub-sandbox-open]");
  legacy.root.input("[data-laya-sandbox-input]", "晚安啦明天见");
  assert.equal(legacy.sandboxRunBtnStub.disabled, false);
  legacy.root.click("[data-laya-sandbox-run]");
  await drain(8);
  assert.match(legacy.root.innerHTML, /试测接口暂未就绪/);
  legacy.hub.unmount();
});

test("prose notices use block-flow .laya-hub-subnote with inline <code> pills; short chips/toggles can wrap without crushing text", () => {
  const hubCss = readPage("laya-control-center.css");
  const hubJs = readPage("laya-control-center.js");
  const rule = selector => {
    const m = hubCss.match(new RegExp(`(?:^|\\n)${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\{([^}]*)\\}`));
    assert.ok(m, `missing CSS rule ${selector}`);
    return m[1];
  };
  const note = rule(".laya-hub-subnote");
  assert.match(note, /(?:^|;)display:block(?:;|$)/);
  assert.doesNotMatch(note, /display:(?:inline-)?flex/);
  assert.match(note, /flex:1 1 100%/, "subnote must take a full substrip line instead of shrinking beside siblings");
  assert.match(note, /min-width:0/);
  assert.match(note, /line-height:1\.65/);
  assert.match(note, /overflow-wrap:anywhere/);
  const code = rule(".laya-hub-subnote code");
  assert.match(code, /(?:^|;)display:inline(?:;|$)/);
  assert.match(code, /padding:1px var\(--sp-1\)/);
  assert.match(code, /border-radius:var\(--r-micro\)/);
  assert.match(code, /word-break:break-all/);
  assert.match(code, /box-decoration-break:clone/);
  for (const sel of [".laya-hub-subchip", ".laya-hub-subtoggle"]) {
    const body = rule(sel);
    assert.match(body, /flex-wrap:wrap/, `${sel} must wrap`);
    assert.match(body, /min-width:0/, `${sel} must allow shrink`);
    assert.match(body, /max-width:100%/, `${sel} must stay inside the substrip`);
  }
  // No prose + <code> mix inside an inline-flex chip anywhere in the template source.
  assert.doesNotMatch(hubJs, /class="laya-hub-sub(?:chip|toggle)[^"]*"[^>]*>(?:(?!<\/(?:span|button)>)[\s\S])*<code>/);
  assert.match(hubJs, /class="laya-hub-subtoggle-text">适用渠道：<b>/);
  assert.match(hubJs, /class="laya-hub-subtoggle-text">告知主模型已贴表情：<b>/);
});

test("sticky dirty bar CSS, desktop PiP collapse toggle with localStorage persistence, and all 4 deep-link fixes work cleanly", async () => {
  const hubCss = readPage("laya-control-center.css");
  const shellCss = readPage("shell.css");
  const indexHtml = readPage("index.html");

  // 1) Sticky dirty bar + safe bottom clearance (tokenized z-index via --z-sticky-savebar)
  assert.match(hubCss, /\.laya-hub-dirty-bar\{[^}]*position:sticky;[^}]*bottom:var\(--sp-3\);[^}]*z-index:(?:var\(--z-sticky-savebar,\s*20\)|20)/);
  assert.match(hubCss, /\.laya-hub-row\{[^}]*scroll-margin-bottom:calc\(var\(--shell-pip-avoid-h/);
  assert.match(shellCss, /body:not\(\.room-editing\) #homeShell\[data-away="true"\] \.stage-role-card-collapse\s*\{/);
  assert.match(indexHtml, /data-role-card-collapse[^>]*title="贴边收起"/);

  // 2) Desktop PiP collapse/expand persistence in role-card.js
  const storage = new Map();
  const makeRoleCardEnv = () => {
    const ls = {
      getItem: k => (storage.has(k) ? storage.get(k) : null),
      setItem: (k, v) => storage.set(k, String(v)),
      removeItem: k => storage.delete(k),
    };
    const makeEl = (extra = {}) => {
      const listeners = {};
      return {
        dataset: {},
        style: {
          props: {},
          setProperty(k, v) { this.props[k] = v; },
          removeProperty(k) { delete this.props[k]; },
          getPropertyValue(k) { return this.props[k] || ""; },
        },
        attrs: {},
        hidden: false,
        textContent: "",
        title: "",
        offsetWidth: 176,
        offsetHeight: 104,
        setAttribute(k, v) { this.attrs[k] = v; },
        getBoundingClientRect: () => ({ left: 1200, top: 700, right: 1376, bottom: 804, width: 176, height: 104 }),
        focus() {},
        replaceChildren() {},
        contains: () => false,
        addEventListener(type, fn) { listeners[type] = fn; },
        click() { listeners.click?.({ stopPropagation() {}, detail: 1 }); },
        ...extra,
      };
    };
    const homeShell = makeEl();
    const region = makeEl();
    const scene = makeEl();
    const pill = makeEl({ hidden: true });
    const pillInitial = makeEl();
    const collapseBtn = makeEl();
    const name = makeEl();
    const toggle = makeEl();
    const menu = makeEl({ hidden: true });
    const select = makeEl();
    const status = makeEl();
    const reset = makeEl();
    const main = makeEl({ getBoundingClientRect: () => ({ left: 220, top: 0, right: 1440, bottom: 900, width: 1220, height: 900 }) });
    const bySel = {
      "#homeShell": homeShell,
      ".stage-region": region,
      "#stageScene": scene,
      "[data-role-card-pill]": pill,
      "[data-role-card-pill-initial]": pillInitial,
      "[data-role-card-collapse]": collapseBtn,
      "[data-role-card-name]": name,
      "[data-role-card-switch]": toggle,
      "#roleCardMenu": menu,
      "[data-role-card-choice]": select,
      "[data-role-card-status]": status,
      "[data-role-card-reset]": reset,
      ".shell-body": main,
    };
    const doc = {
      body: { classList: { contains: () => false } },
      documentElement: { dataset: {}, clientHeight: 900, getBoundingClientRect: () => ({ width: 1440 }) },
      activeElement: null,
      querySelector: s => bySel[s] || null,
      createElement: () => ({ value: "", textContent: "" }),
      addEventListener() {},
    };
    const win = {
      innerWidth: 1440,
      innerHeight: 900,
      matchMedia: () => ({ matches: false }),
      addEventListener() {},
      CompanionShell: { section: "decision", onChange() {} },
      CompanionProduct: {
        role: () => ({ role_id: "r1" }),
        roleTarget: () => ({ bot_id: "b1" }),
        roleChoices: () => [],
        roleChoiceKey: () => "k",
        roleLabel: () => "晨曦",
        accountLabel: () => "主号",
        browserPreferences: () => ({}),
        browserPreferencesIdentity: () => "id1",
        browserPreferencesNotice: () => "",
        saveBrowserPreferences: () => Promise.resolve(true),
      },
    };
    const ctx = vm.createContext({
      window: win,
      document: doc,
      localStorage: ls,
      sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
      ResizeObserver: class { observe() {} },
      requestAnimationFrame: fn => fn(),
      setTimeout,
      clearTimeout,
      console,
    });
    ctx.window = win;
    vm.runInContext(readPage("role-card.js"), ctx, { filename: "role-card.js" });
    return { homeShell, region, pill, collapseBtn, reset };
  };

  const rc1 = makeRoleCardEnv();
  assert.equal(rc1.homeShell.dataset.pipCollapsed, "false");
  rc1.collapseBtn.click();
  assert.equal(rc1.region.dataset.roleCardCollapsed, "true");
  assert.equal(rc1.homeShell.dataset.pipCollapsed, "true");
  assert.equal(rc1.pill.hidden, false);
  assert.equal(storage.get("companion-desktop-pip-collapsed.v1"), "1");

  // Reloading restores desktop collapsed preference
  const rc2 = makeRoleCardEnv();
  assert.equal(rc2.region.dataset.roleCardCollapsed, "true");
  assert.equal(rc2.homeShell.dataset.pipCollapsed, "true");
  assert.equal(rc2.pill.hidden, false);

  // Expanding restores PiP and updates localStorage
  rc2.pill.click();
  assert.equal(rc2.region.dataset.roleCardCollapsed, "false");
  assert.equal(rc2.homeShell.dataset.pipCollapsed, "false");
  assert.equal(rc2.pill.hidden, true);
  assert.equal(storage.get("companion-desktop-pip-collapsed.v1"), "0");

  // 3) Deep link markup & subtab reload on re-entering Laya Control Center
  const hub = createHubHarness();
  hub.hub.mount(hub.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment" });
  await drain();
  assert.match(hub.root.innerHTML, /data-manage="expression" data-manage-subtab="platform" data-page-anchor="qqReactionPolicySection"/);
  assert.match(hub.root.innerHTML, /data-go="life" data-life-target="state" data-state-view="home" data-state-field="background_gate_engine"/);

  // Simulate sibling subtab editing reply & rotating edit_token, then returning to Laya tab
  hub.stateStore["targets/t1/roles/r1/reply?layer=role"].edit_token = "N".repeat(64);
  hub.stateStore["targets/t1/roles/r1/reply?layer=role"].settings.private_debounce_semantic_mode = "laya";
  hub.hub.mount(hub.root, { scopeKind: "private", harassmentApi: "targets/t1/roles/r1/reply/harassment", refreshOnReenter: true });
  await drain();

  // Now toggle & save — MUST use rotated edit_token ("N"...) with ZERO conflict!
  hub.root.click("[data-laya-hub-switch]", { layaHubSwitch: "group_wakeup_semantic_review_enabled", layaHubValue: "true" });
  hub.root.click("[data-laya-hub-save]");
  await drain(10);
  const lastReplyPost = hub.calls.filter(c => c.method === "POST" && c.route.endsWith("/reply/configure")).at(-1);
  assert.equal(lastReplyPost.body.edit_token, "N".repeat(64));
  assert.equal(hub.hub.isDirty(), false);
  hub.hub.unmount();

  // 4) app.js deep-link fixes verified on source contracts
  const appJs = readPage("app.js");
  assert.doesNotMatch(appJs, /tab==='state'&&\[[^\]]+\]\.includes\(subtab\)\?subtab\s*:\s*'archive'/);
  assert.match(appJs, /const decisionViewSame=inPlaceDecisionView&&window\.CompanionDecisionPage\?\.currentView\?\.\(\)===destination\.subtab;/);
  assert.match(appJs, /if\(navResult&&typeof navResult\.then==='function'\)\{\s*navResult\.then\(allowed=>\{if\(allowed\)runPostNav\(\);\}\);/);

  // 5) host-options-page.js renders and saves qq_pre_reply_reaction section inside #pokePolicyWorkspace
  const hostCalls = [];
  const hostHandlers = {};
  const hostWin = {
    CompanionProduct: {
      bridgeNow: () => ({
        apiGet: async () => ({
          status: "ok",
          data: {
            poke: { enabled: true, trigger_probability: 0.3, back_probability: 0.2, back_times: 1, model_reply_enabled: false, model_reply_probability: 0.3, replies: ["我在"], context_reply_enabled: false, context_delay_seconds: 0 },
            qq_pre_reply_reaction: { enabled: true, emoji_id: 212, scope: "all", clear_after_reply: true, picker_mode: "auto_jev" },
            edit_tokens: { poke: "p".repeat(64), qq_pre_reply_reaction: "q".repeat(64) },
            apply_modes: { poke: "immediate", qq_pre_reply_reaction: "immediate" },
          },
        }),
        apiPost: async (route, body) => {
          hostCalls.push({ route, body });
          return {
            status: "ok",
            data: {
              poke: { enabled: true, trigger_probability: 0.3, back_probability: 0.2, back_times: 1, model_reply_enabled: false, model_reply_probability: 0.3, replies: ["我在"], context_reply_enabled: false, context_delay_seconds: 0 },
              qq_pre_reply_reaction: { enabled: true, emoji_id: 76, scope: "companion", clear_after_reply: false, picker_mode: "static" },
              edit_tokens: { poke: "p".repeat(64), qq_pre_reply_reaction: "Q".repeat(64) },
              apply_modes: { poke: "immediate", qq_pre_reply_reaction: "immediate" },
            },
          };
        },
      }),
    },
  };
  vm.runInNewContext(readPage("host-options-page.js"), { window: hostWin, setTimeout, clearTimeout });
  const pokeRoot = {
    id: "pokePolicyWorkspace",
    dataset: {},
    innerHTML: "",
    addEventListener(type, fn) { hostHandlers[type] = fn; },
    removeEventListener(type) { delete hostHandlers[type]; },
  };
  hostWin.CompanionHostOptionsPage.mount({ pokeRoot });
  await drain();
  assert.match(pokeRoot.innerHTML, /id="pokePolicySection"/);
  assert.match(pokeRoot.innerHTML, /id="qqReactionPolicySection"/);
  assert.match(pokeRoot.innerHTML, /data-host-form="qq_pre_reply_reaction"/);
});

test("models-page Laya decision logs map all module sources to Chinese labels without leaking raw English keys", async () => {
  const requests = [];
  const store = new Map();
  const windowObj = {
    CompanionProduct: {
      hosted: () => true,
      role: () => ({ model_api: "/astrbot_plugin_private_companion/model" }),
      identity: () => ({ installation_id: "inst-log", operator_id: "op" }),
      bridgeNow: () => windowObj.AstrBotPluginPage,
      bridgeFor: () => ({ then: resolve => resolve(windowObj.AstrBotPluginPage) }),
    },
    AstrBotPluginPage: {
      apiGet: (route, params) => new Promise((resolve, reject) => requests.push({ method: "GET", route, params, resolve, reject })),
      apiPost: (route, values) => new Promise((resolve, reject) => requests.push({ method: "POST", route, values, resolve, reject })),
    },
    sessionStorage: {
      getItem: k => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, v),
      removeItem: k => store.delete(k),
    },
    crypto: { randomUUID: () => "id-" + requests.length },
  };
  vm.runInNewContext(readPage("workbench-page.js"), { window: windowObj, setTimeout, clearTimeout });
  vm.runInNewContext(readPage("models-page.js"), { window: windowObj, crypto: windowObj.crypto, AbortController, setTimeout, clearTimeout });

  const handlers = {};
  const node = {
    isConnected: true,
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener(type) { delete handlers[type]; },
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  windowObj.CompanionModelsPage.mount(node);
  requests[0].resolve({ tasks: [], providers: [], host_state: "running" });
  await flush();

  handlers.click({
    target: {
      closest: sel => (sel === "[data-model-tab]" ? { dataset: { modelTab: "laya" } } : null),
    },
  });
  requests.find(r => r.route === "model/laya").resolve({
    enabled: true,
    mode: "gemini_decision",
    endpoint_configured: true,
    revision: "rev-1",
  });
  requests.find(r => r.route === "model/laya/logs").resolve({
    events: [
      { status: "ok", source: "expression_style_preseal", elapsed_ms: 42, observed_at: "2026-12-01T01:00:00Z" },
      { status: "ok", source: "state_background_gate", elapsed_ms: 51, observed_at: "2026-12-01T01:01:00Z" },
      { status: "ok", source: "qzone_gate", elapsed_ms: 63, observed_at: "2026-12-01T01:02:00Z" },
      { status: "ok", source: "proactive_judge_prescreen", elapsed_ms: 39, observed_at: "2026-12-01T01:03:00Z" },
      { status: "ok", source: "turn_intent_bundle", elapsed_ms: 74, observed_at: "2026-12-01T01:04:00Z" },
    ],
  });
  await flush();

  const historyMatch = node.innerHTML.match(/<ol class="model-laya-history">[\s\S]*?<\/ol>/);
  assert.ok(historyMatch, "must render model-laya-history list");
  const historyHtml = historyMatch[0];
  assert.match(historyHtml, /表达风格预判/);
  assert.match(historyHtml, /后台状态维护预筛/);
  assert.match(historyHtml, /QQ 空间动态分流/);
  assert.match(historyHtml, /主动开场预筛/);
  assert.match(historyHtml, /单次意图汇总加速/);
  assert.doesNotMatch(historyHtml, /expression_style_preseal|state_background_gate|qzone_gate|proactive_judge_prescreen|turn_intent_bundle/);
  windowObj.CompanionModelsPage.unmount();
});

test("mixed-state detection switches to 自定义组合 and custom fine-tuning tracks dirty guard + saves", async () => {
  const h = createHubHarness();
  h.hub.mount(h.root, {
    scopeKind: "private",
    harassmentApi: "targets/t1/roles/r1/reply/harassment",
  });
  await drain();

  assert.equal(h.hub.isDirty(), false);
  h.root.click("[data-laya-hub-switch]", {
    layaHubSwitch: "private_debounce_semantic_mode",
    layaHubValue: "laya",
  });

  assert.equal(h.hub.isDirty(), true);
  assert.equal(h.registeredGuards.get("laya-control-center")?.dirty(), true);
  assert.match(h.root.innerHTML, /data-laya-preset="custom"/);
  assert.match(h.root.innerHTML, /当前：自定义组合/);
  assert.match(h.root.innerHTML, /已调整 <strong data-laya-hub-dirty-count>1<\/strong> 项模块策略/);

  const postBefore = h.calls.filter(c => c.method === "POST").length;
  h.root.click("[data-laya-hub-save]", {});
  await drain(10);
  const newPosts = h.calls.filter(c => c.method === "POST").slice(postBefore);
  assert.equal(newPosts.length, 1);
  assert.equal(newPosts[0].route, "targets/t1/roles/r1/reply/configure");
  assert.equal(newPosts[0].body.layer, "role");
  assert.deepEqual(newPosts[0].body.changes, { private_debounce_semantic_mode: "laya" });
  assert.equal(h.hub.isDirty(), false);
  assert.match(h.root.innerHTML, /当前：自定义组合/);

  h.root.change("[data-laya-hub-master]", false);
  await drain(8);
  assert.equal(h.stateStore["targets/t1/roles/r1/model/laya"].enabled, false);
  assert.match(h.root.innerHTML, /Laya 未启用/);
  assert.match(h.root.innerHTML, /未启用 Laya/);

  h.hub.unmount();
  assert.equal(h.registeredGuards.size, 0);
});

test("graceful partial-key handling when optional keys are absent and in group scope", async () => {
  const h = createHubHarness({
    scopeKind: "group",
    responses: {
      "targets/t1/roles/r1/model/laya": {
        enabled: true,
        mode: "gemini_decision",
        remote_model: "gemini-decision-1",
        default_model: "gemini-decision-1",
        request_format: "native",
        revision: 3,
      },
      "targets/t1/roles/r1/reply": {
        edit_token: "r".repeat(64),
        settings: {
          private_debounce_semantic_mode: "off",
          group_wakeup_semantic_review_enabled: false,
          private_closing_guard_enabled: true,
        },
      },
      "host-options": {
        poke: { enabled: true, trigger_probability: 0.25 },
        qq_pre_reply_reaction: { enabled: true, emoji_id: 212, scope: "all", clear_after_reply: true, picker_mode: "static" },
        edit_tokens: { poke: "p".repeat(64), qq_pre_reply_reaction: "q".repeat(64) },
      },
      "config?sections=proactive.contact": {
        sections: {
          "proactive.contact": {
            edit_token: "c".repeat(64),
            settings: { enabled: true, enable_llm_proactive_persona_judge: false },
          },
        },
      },
      "targets/t1/roles/r1/config?sections=qzone,group_participation,image_review": {
        sections: {
          qzone: { edit_token: "z".repeat(64), settings: { enabled: true } },
          group_participation: { edit_token: "g".repeat(64), settings: { enable_group_repeat_follow: false } },
          image_review: { edit_token: "i".repeat(64), settings: { enable_group_nsfw_private_fallback: true } },
        },
      },
      "targets/t1/roles/r1/state": {
        role_edit_token: "s".repeat(64),
        settings: { enabled: true },
      },
    },
  });

  h.hub.mount(h.root, { scopeKind: "group", harassmentApi: "" });
  await drain();

  assert.match(h.root.innerHTML, /本页可控：<b>4 \/ 29 项<\/b>/);
  assert.match(h.root.innerHTML, /仅私聊窗口生效/);
  assert.match(h.root.innerHTML, /当前后端未启用此模块开关/);

  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "auto_laya" });
  h.root.click("[data-laya-hub-preset-confirm]");
  await drain(12);

  const posts = h.calls.filter(c => c.method === "POST");
  assert.deepEqual(
    posts.map(p => p.route).sort(),
    ["host-options/qq_pre_reply_reaction", "targets/t1/roles/r1/reply/configure"],
  );
  assert.deepEqual(posts.find(p => p.route.endsWith("/configure")).body.changes, {
    private_debounce_semantic_mode: "laya",
    group_wakeup_semantic_review_enabled: true,
  });
  assert.deepEqual(posts.find(p => p.route === "host-options/qq_pre_reply_reaction").body.changes, {
    picker_mode: "auto_jev",
  });
  assert.match(h.root.innerHTML, /data-laya-preset="auto_laya"/);

  h.hub.unmount();
});

test("auto-piggyback 13 gates reflect live Laya + parent feature + multimodal + DSH + MC status", () => {
  const h = createHubHarness();
  const { buildAutoGatesState } = h.hub._helpers;

  const active = buildAutoGatesState({
    laya: {
      phase: "ready",
      data: {
        enabled: true,
        mode: "gemini_decision",
        endpoint_configured: true,
        supports_multimodal: true,
        memory_companion_laya: { detected: true, recall_gate_mode: "auto", write_gate_engine: "auto_jev" },
      },
    },
    reply: { phase: "ready", settings: { private_closing_guard_enabled: true, group_talk_value: 0.35, group_wakeup_enabled: true } },
    hostOptions: { phase: "ready", laya_runtime: { post_reply_sticker_enabled: true } },
    dshTasks: { phase: "ready", enabled: true },
    groupParticipation: { phase: "ready", settings: { enable_group_repeat_follow: true } },
    imageReview: { phase: "ready", settings: { enable_group_nsfw_private_fallback: true } },
    proactive: { phase: "ready", settings: { enabled: true, enable_llm_proactive_persona_judge: true } },
  });
  assert.equal(active.length, 13);
  assert.ok(active.every(item => item.state === "active"), `Expected all 13 gates active: ${JSON.stringify(active)}`);

  const nonMm = buildAutoGatesState({
    laya: {
      phase: "ready",
      data: {
        enabled: true,
        mode: "remote",
        endpoint_configured: true,
        supports_multimodal: false,
        memory_companion_laya: { detected: false },
      },
    },
    reply: { phase: "ready", settings: { private_closing_guard_enabled: false, group_talk_value: 0 } },
    hostOptions: { phase: "ready", laya_runtime: { post_reply_sticker_enabled: false } },
    dshTasks: { phase: "ready", enabled: false },
    groupParticipation: { phase: "ready", settings: { enable_group_repeat_follow: false } },
    imageReview: { phase: "ready", settings: { enable_group_nsfw_private_fallback: true } },
    proactive: { phase: "ready", settings: { enabled: true, enable_llm_proactive_persona_judge: false } },
  });
  const byId = Object.fromEntries(nonMm.map(item => [item.id, item]));
  assert.equal(byId.followup_guard.state, "active");
  assert.equal(byId.role_intervention.state, "active");
  assert.equal(byId.conversation.state, "active");
  assert.equal(byId.expression_style_preseal.state, "active");
  assert.equal(byId.dsh_completion.state, "parent_off");
  assert.equal(byId.external_plugin.state, "active");
  assert.equal(byId.private_closing.state, "parent_off");
  assert.equal(byId.group_repeat.state, "parent_off");
  assert.equal(byId.image_review_gate.state, "parent_off");
  assert.equal(byId.proactive_judge_prescreen.state, "parent_off");
  assert.equal(byId.group_view_rhythm.state, "parent_off");
  assert.equal(byId.post_reply_sticker_guard.state, "parent_off");
  assert.equal(byId.memory_companion_gates.state, "off");
});

test("search engine routes laya / jev / 控制中心 / 决策中心 / 统一配置 / picker_mode directly to 决策 → Laya 控制中心", () => {
  const windowObj = {
    document: { hidden: false, body: { classList: { contains: () => false } } },
    CompanionProduct: { scopeKey: () => "t" },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document: windowObj.document,
    globalThis: windowObj,
    console, Math, Date, JSON, Object, Array, Map, Set, RegExp, Intl, Number, String, Boolean,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(readPage("search-engine.js"), ctx, { filename: "search-engine.js" });

  const engine = windowObj.CompanionSearchEngine;
  const registry = windowObj.CompanionSearchRegistry;
  const entries = engine.prepare(registry.collectSettings());

  for (const query of ["laya", "jev", "控制中心", "决策中心", "统一配置", "Laya 决策控制中心"]) {
    const hits = engine.search(entries, query, { limit: 10 });
    assert.ok(hits.length > 0, `query ${query} must return hits`);
    const hubHit = hits.find(hit => hit.item.field === "laya_control_center");
    assert.ok(hubHit, `query "${query}" must surface laya_control_center, got: ${hits.map(x => x.item.field).join(", ")}`);
    assert.equal(hubHit.item.location.tab, "decision");
    assert.equal(hubHit.item.location.decisionView, "laya");
    assert.equal(hubHit.item.location.root, "#layaControlCenter");
  }

  const pickerLoc = registry.pluginConfigLocation({
    section: "qq_pre_reply_reaction",
    field: "picker_mode",
    path: "qq_pre_reply_reaction.picker_mode",
  });
  assert.equal(pickerLoc.tab, "decision");
  assert.equal(pickerLoc.decisionView, "laya");
  assert.equal(pickerLoc.root, "#layaControlCenter");
});

test("all 6 scattered subpages include lightweight jump banners and new assets stay strictly compliant", () => {
  for (const file of [
    "models-page.js",
    "contact-page.js",
    "reply-page.js",
    "state-maintenance.js",
    "host-options-page.js",
    "config-editor.js",
    "decision-page.js",
  ]) {
    const src = readPage(file);
    assert.match(src, /laya-hub-jump-banner/, `${file} must include Layer 3 jump banner`);
  }

  const hubJs = readPage("laya-control-center.js");
  const hubCss = readPage("laya-control-center.css");
  const bannedFontVar = new RegExp(`var\\(--${"font"}-mono\\)`);
  const bannedTrackerId = new RegExp(`${"PC"}-${"PR"}-\\d+`, "i");
  for (const [name, text] of [["laya-control-center.js", hubJs], ["laya-control-center.css", hubCss]]) {
    assert.doesNotMatch(text, bannedFontVar, `${name} must not use font-mono CSS var`);
    assert.doesNotMatch(text, /\blocalStorage\b/, `${name} must not access bare localStorage`);
    assert.doesNotMatch(text, bannedTrackerId, `${name} must not contain internal PR tracker IDs`);
  }
  assert.doesNotMatch(hubCss, /#[0-9a-fA-F]{3,8}\b/, "laya-control-center.css must not hardcode hex colors");
  assert.doesNotMatch(hubCss, /\b(?:rgba?|hsla?)\(/, "laya-control-center.css must not hardcode rgb/hsl colors");
  assert.match(hubCss, /\.laya-hub-status-chip\{[^}]*border-radius:var\(--r-xs\)/, "status chip inside --r-md hero must use concentric radius var(--r-xs)");
  assert.match(hubCss, /\.laya-hub-origin-link\{[^}]*opacity:1\b/, "origin link must keep opacity:1 for WCAG AA contrast inside passive rows");
  assert.doesNotMatch(hubJs, /icon:\s*["']sparkles["']|✨/, "laya-control-center.js must use crisp geometric icons instead of AI sparkles");
});

test("index.html wires laya-control-center.js directly before decision-page.js and page-build.json stays synced", () => {
  const indexHtml = readPage("index.html");
  const manifest = JSON.parse(readPage("page-build.json"));

  assert.doesNotMatch(indexHtml, /<template\s+id="companion-full-assets">/, "index.html must load assets directly without inert gate template");

  const decisionBundle = indexHtml.match(/<template data-route-bundle="decision">([\s\S]*?)<\/template>/);
  assert.ok(decisionBundle, "index.html must declare the decision route bundle");
  const layaMatch = decisionBundle[1].match(/<script\s+src="laya-control-center\.js\?v=([0-9a-f]{12})"><\/script>/);
  assert.ok(layaMatch, "the decision bundle must include versioned laya-control-center.js");
  assert.ok(decisionBundle[1].indexOf('src="decision-page.js') > layaMatch.index);

  const decisionIndex = indexHtml.indexOf('src="decision-page.js');
  const modelsIndex = indexHtml.indexOf('src="models-page.js');
  const layaIndex = indexHtml.indexOf('src="laya-control-center.js');
  assert.ok(decisionIndex > layaIndex, "laya-control-center.js must load before decision-page.js");
  assert.ok(modelsIndex > layaIndex, "laya-control-center.js must load before models-page.js");

  assert.ok(manifest.files["laya-control-center.js"], "page-build.json must track laya-control-center.js");
  assert.ok(manifest.files["laya-control-center.css"], "page-build.json must track laya-control-center.css");
  assert.equal(
    layaMatch[1],
    manifest.files["laya-control-center.js"].slice(0, 12),
    "index.html version query must match synced page-build.json digest"
  );

  // All modified scripts in this feature must use synced 12-char content hashes in index.html
  for (const script of [
    "host-options-page.js",
    "decision-page.js",
    "search-engine.js",
    "role-card.js",
    "product-page.js",
    "config-editor.js",
    "models-page.js",
    "app.js",
    "laya-control-center.js",
  ]) {
    const escaped = script.replace(".", "\\.");
    const m = indexHtml.match(new RegExp(`<script(?:\\s+defer)?\\s+src="${escaped}\\?v=([0-9a-f]{12})"><\\/script>`));
    assert.ok(m, `${script} must use 12-char content hash ?v= in index.html`);
    assert.equal(m[1], manifest.files[script].slice(0, 12), `${script} hash must match page-build.json`);
  }
});

test("sandbox translates all backend English verdicts, statuses, summaries, sources, and reasons with zero bare codes", async () => {
  const englishDryRun = {
    scope_kind: "private",
    text_preview: "别发表情包了",
    mode: "remote",
    enabled: true,
    total_latency_ms: 185,
    modules: [
      {
        module: "turn_intent_bundle",
        label: "单次意图汇总",
        verdict: "distressed · stressed · recall:deep",
        tone: "warn",
        summary: "单次合并 6 项判断：姿态=distressed，语气=stressed，媒体=text_only，记忆=deep",
        confidence: 0.89,
        latency_ms: 62,
        engine: "laya",
        fallback_reason: "",
        skipped_reason: "",
      },
      {
        module: "private_debounce",
        label: "私聊连续输入语义补话",
        verdict: "complete",
        tone: "allow",
        summary: "0ms 快速规则直通（terminal_punctuation）：判定已说完",
        confidence: null,
        latency_ms: 0,
        engine: "rules",
        fallback_reason: "",
        skipped_reason: "",
      },
      {
        module: "harassment_triage",
        label: "防骚扰边界语义分诊",
        verdict: "safe",
        tone: "allow",
        summary: "正常交流，放行",
        confidence: 0.96,
        latency_ms: 41,
        engine: "laya",
        fallback_reason: "",
        skipped_reason: "",
      },
      {
        module: "multimodal_gate",
        label: "语音 / 表情包 / 配图触发门控",
        verdict: "inappropriate",
        tone: "silence",
        summary: "0ms 规则抑制：user_text_only_request",
        confidence: null,
        latency_ms: 0,
        engine: "rules",
        fallback_reason: "",
        skipped_reason: "",
      },
      {
        module: "qq_pre_reply_reaction",
        label: "QQ 消息气泡贴回应",
        verdict: "static",
        tone: "neutral",
        summary: "动态贴表情判断降级，回落固定表情",
        confidence: null,
        latency_ms: 12,
        engine: "rules",
        fallback_reason: "laya_response_invalid",
        skipped_reason: "",
      },
      {
        module: "private_closing",
        label: "私聊收尾守卫",
        verdict: "natural_close",
        tone: "silence",
        summary: "本地规则命中收尾词（goodnight,farewell）",
        confidence: null,
        latency_ms: 0,
        engine: "rules",
        fallback_reason: "",
        skipped_reason: "",
      },
      {
        module: "group_wakeup_review",
        label: "群聊提问与兴趣复核",
        verdict: "fallback",
        tone: "neutral",
        summary: "群聊复核调用降级，沿用规则结果",
        confidence: null,
        latency_ms: 15,
        engine: "rules",
        fallback_reason: "laya_contract_invalid",
        skipped_reason: "",
      },
    ],
    bundle_comparison: {
      bundled: { status: "failed", latency_ms: 45, calls: 0, heads: [], answers: {}, fallback_reason: "laya_response_invalid" },
      split: { status: "failed", latency_ms: 95, calls: 0, heads: [], answers: {}, fallback_reason: "laya_contract_invalid" },
      saved_calls: 0,
      latency_delta_ms: 50,
    },
  };

  const h = createHubHarness({
    responses: { "POST:targets/t1/roles/r1/model/laya/dry-run": englishDryRun },
  });
  h.hub.mount(h.root, { scopeKind: "private" });
  await drain();
  h.root.click("[data-laya-hub-sandbox-open]");
  h.root.input("[data-laya-sandbox-input]", "别发表情包了");
  h.root.change("[data-laya-sandbox-compare]", true);
  h.root.click("[data-laya-sandbox-run]");
  await drain();

  const html = h.root.innerHTML;
  // Verify translated Chinese appears
  for (const expected of [
    "情绪低落 · 紧绷压力 · 深度回忆",
    "姿态=情绪低落，语气=紧绷压力，媒体=仅文字，记忆=深度回忆",
    "已说完",
    "句末带完整标点，直接放行",
    "正常放行",
    "建议抑制媒体",
    "用户明确要求纯文字，抑制多媒体",
    "固定表情",
    "自然收尾",
    "晚安道别、告别辞",
    "已降级",
    "已降级失败",
    "Laya 响应格式无效，已安全降级",
    "Laya 返回选项超出约定范围，已安全降级",
  ]) {
    assert.ok(html.includes(expected), `sandbox output should include Chinese translation "${expected}"`);
  }
  // Verify ZERO raw English verdicts / reason codes / status codes leak into visible output
  const outputMatch = html.match(/data-laya-sandbox-output>([\s\S]*?)<\/div>\s*<\/div>\s*<\/aside>/);
  assert.ok(outputMatch, "sandbox output section must exist");
  const visibleText = outputMatch[1].replace(/<[^>]+>/g, " ");
  for (const banned of [
    /\bcomplete\b/,
    /\bsafe\b/,
    /\binappropriate\b/,
    /\bfallback\b/,
    /\bstatic\b/,
    /\bnatural_close\b/,
    /\buser_text_only_request\b/,
    /\bterminal_punctuation\b/,
    /\blaya_response_invalid\b/,
    /\blaya_contract_invalid\b/,
    /\bfailed\b/,
    /\bdistressed\b/,
    /\bstressed\b/,
    /\brecall:deep\b/,
    /\bgoodnight\b/,
  ]) {
    assert.doesNotMatch(visibleText, banned, `visible sandbox text must not leak raw English token ${banned}: ${visibleText}`);
  }

  // Verify all 3 previously missing sources and 7 previously missing reasons + models-page parity
  const helpers = h.hub._helpers;
  for (const [src, label] of [
    ["poke_action", "戳一戳动作选择"],
    ["poke_context_gate", "戳一戳语境门控"],
    ["memory_companion.recall_gate", "记忆召回门控（外部记忆插件）"],
  ]) {
    assert.equal(helpers.sourceLabel(src), label);
  }
  const modelsSrc = readPage("models-page.js");
  assert.match(modelsSrc, /poke_action:/);
  assert.match(modelsSrc, /poke_context_gate:/);
  assert.match(modelsSrc, /"memory_companion\.recall_gate":/);
  for (const reasonCode of [
    "laya_endpoint_missing",
    "turn_intent_bundle_disabled",
    "laya_inference_timeout",
    "laya_transport_failed",
    "laya_auth_failed",
    "laya_http_error",
    "laya_skipped",
  ]) {
    assert.notEqual(helpers.translateReason(reasonCode), reasonCode, `reason ${reasonCode} must translate to Chinese`);
  }
  assert.equal(helpers.routeMissing({ status: 404 }), true);
  assert.equal(helpers.routeMissing({ code: "route_not_found" }), true);
  assert.equal(helpers.routeMissing({ message: "Not Found" }), true);
  assert.doesNotMatch(readPage("search-engine.js"), /全部 11 项 Laya \/ JEV/);
  assert.match(readPage("search-engine.js"), /全部模块 Laya \/ JEV/);
  h.hub.unmount();
});

test("document-level Escape closes overlays after paint() DOM rebuild, restores focus, and partial save invokes onSaved()", async () => {
  const docHandlers = {};
  const focusedSelectors = [];
  const docObj = {
    activeElement: null,
    addEventListener(type, fn) { docHandlers[type] = fn; },
    removeEventListener(type, fn) { if (docHandlers[type] === fn) delete docHandlers[type]; },
  };
  const h = createHubHarness({
    failPostRoutes: { "host-options/poke": "simulated_partial_fail" },
  });
  // Re-run with document wired so document-level keydown & focus restoration are exercised
  const win2 = {
    lucide: { createIcons() {} },
    CompanionToast: () => {},
    CompanionPageGuards: { register: () => () => {} },
    CompanionProduct: {
      bridgeNow: () => ({
        apiGet: async (route, query) => {
          const qs = query ? `?${Object.entries(query).map(([k, v]) => `${k}=${v}`).join("&")}` : "";
          const map = {
            "targets/t1/roles/r1/model/laya": { enabled: true, mode: "remote", revision: 1, turn_intent_bundle_enabled: false },
            "targets/t1/roles/r1/reply?layer=role": { edit_token: "a".repeat(64), settings: { private_debounce_semantic_mode: "off" } },
            "targets/t1/roles/r1/reply/harassment": { settings: { enabled: true, judge_enabled: false } },
            "host-options": { poke: { enabled: true, poke_decision_engine: "rules_only" }, qq_pre_reply_reaction: { enabled: true, picker_mode: "static" }, edit_tokens: { poke: "p".repeat(64), qq_pre_reply_reaction: "q".repeat(64) } },
            "config?sections=proactive.contact": { sections: { "proactive.contact": { edit_token: "c".repeat(64), settings: { enabled: true, proactive_cadence_engine: "rules_only" } } } },
            "targets/t1/roles/r1/config?sections=qzone,group_participation,image_review": { sections: { qzone: { edit_token: "z".repeat(64), settings: { enabled: true, qzone_gate_engine: "rules_only" } } } },
            "targets/t1/roles/r1/state": { role_edit_token: "s".repeat(64), settings: { enabled: true, background_gate_engine: "rules_only" } },
          };
          return map[route + qs] ? { status: "ok", data: structuredClone(map[route + qs]) } : { status: "error", message: "未找到该路由" };
        },
        apiPost: async (route, body) => {
          if (route === "host-options/poke") return { status: "error", message: "poke_write_failed" };
          if (route === "targets/t1/roles/r1/model/laya/save") return { status: "ok", data: { enabled: true, mode: "remote", revision: 2, turn_intent_bundle_enabled: Boolean(body.changes.turn_intent_bundle_enabled) } };
          return { status: "ok", data: {} };
        },
      }),
      selection: () => ({ target_id: "t1", role_id: "r1" }),
      target: () => ({ target_id: "t1", scope_kind: "private", participant_id: "u1" }),
      roleTarget: () => ({ target_id: "t1", scope_kind: "private" }),
      targetLabel: () => "私聊",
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
  const ctx2 = vm.createContext({
    window: win2,
    document: docObj,
    globalThis: win2,
    crypto: { randomUUID: () => "u-1" },
    setTimeout,
    clearTimeout,
    console,
  });
  ctx2.window = win2;
  vm.runInContext(readPage("laya-control-center.js"), ctx2, { filename: "laya-control-center.js" });

  const rootHandlers = {};
  const drawerBodyStub = { scrollTop: 140 };
  const root2 = {
    innerHTML: "",
    addEventListener(type, fn) { rootHandlers[type] = fn; },
    removeEventListener(type) { delete rootHandlers[type]; },
    querySelector(sel) {
      if (sel === ".laya-hub-drawer-body") return drawerBodyStub;
      return { focus: () => focusedSelectors.push(sel) };
    },
    querySelectorAll: () => [],
  };

  let savedCalls = 0;
  win2.CompanionLayaControlCenter.mount(root2, { scopeKind: "private", onSaved: () => { savedCalls += 1; } });
  await drain();
  assert.equal(typeof docHandlers.keydown, "function", "Escape listener must be registered on document");

  // Open sandbox drawer, click chip (triggers paint() rebuilding innerHTML), then press Escape on document
  rootHandlers.click({ target: { closest: sel => (sel === "[data-laya-hub-sandbox-open]" ? { dataset: {} } : null) } });
  assert.match(root2.innerHTML, /data-laya-sandbox-drawer/);
  drawerBodyStub.scrollTop = 140;
  rootHandlers.click({ target: { closest: sel => (sel === "[data-laya-sandbox-chip]" ? { dataset: { layaSandboxChip: "晚安", layaSandboxChipScope: "private" } } : null) } });
  assert.equal(drawerBodyStub.scrollTop, 140, "drawer body scrollTop must be preserved across paint()");
  docHandlers.keydown({ key: "Escape", preventDefault() {}, stopPropagation() {} });
  assert.doesNotMatch(root2.innerHTML, /data-laya-sandbox-drawer/, "document Escape must close sandbox drawer after paint()");
  assert.equal(focusedSelectors.at(-1), "[data-laya-hub-sandbox-open]", "closing sandbox must restore focus to trigger");

  // Open preset modal, then press Escape on document
  rootHandlers.click({ target: { closest: sel => (sel === "[data-laya-hub-preset]" ? { dataset: { layaHubPreset: "auto_laya" } } : null) } });
  assert.match(root2.innerHTML, /data-laya-hub-preset-modal/);
  docHandlers.keydown({ key: "Escape", preventDefault() {}, stopPropagation() {} });
  assert.doesNotMatch(root2.innerHTML, /data-laya-hub-preset-modal/, "document Escape must close preset modal");
  assert.equal(focusedSelectors.at(-1), '[data-laya-hub-preset="auto_laya"]', "closing modal must restore focus to preset trigger");

  // Partial save (turn_intent_bundle succeeds, poke fails) must still call onSaved()
  rootHandlers.click({ target: { closest: sel => (sel === "[data-laya-hub-switch]" ? { dataset: { layaHubSwitch: "turn_intent_bundle_enabled", layaHubValue: "true" } } : null) } });
  rootHandlers.click({ target: { closest: sel => (sel === "[data-laya-hub-switch]" ? { dataset: { layaHubSwitch: "poke.poke_decision_engine", layaHubValue: "auto_jev" } } : null) } });
  rootHandlers.click({ target: { closest: sel => (sel === "[data-laya-hub-save]" ? { dataset: {} } : null) } });
  await drain();
  assert.equal(savedCalls, 1, "partial save with updatedCount > 0 must still invoke onSaved()");

  win2.CompanionLayaControlCenter.unmount();
  assert.equal(docHandlers.keydown, undefined, "unmount() must clean up document keydown listener");
  h.hub.unmount();
});

test("375px 移动端 Laya Hero 4 按钮零裁切折行且沙盒长裁决零横向溢出", async () => {
  let chromium;
  try { ({ chromium } = require("playwright")); } catch (_) {}
  if (!chromium) return;

  const css = ["tokens.css", "styles.css", "shell.css", "laya-control-center.css"].map(readPage).join("\n");
  const html = `<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>${css}</style></head>
<body>
<div id="homeShell" data-away="true">
  <nav class="rail">导航</nav>
  <div class="shell-body">
    <section class="shell-panel" id="shellPanel">
      <div class="shell-panel-body">
        <div class="laya-hub">
          <section class="laya-hub-hero" data-test-hero>
            <div class="laya-hub-hero-head">
              <div class="laya-hub-hero-copy">
                <span class="laya-hub-eyebrow">Laya / JEV 统一决策控制中心</span>
                <h2>一屏管理全部语义判断开关</h2>
                <p>默认优先 Laya 毫秒级判断，未配置时静默回退本地规则。</p>
              </div>
              <div class="laya-hub-hero-actions" data-test-actions>
                <label class="laya-hub-master"><input type="checkbox" checked><span><strong>全局 Laya</strong><small>已启用</small></span></label>
                <button type="button" class="button small laya-hub-sandbox-trigger">试测一句话</button>
                <button type="button" class="button small">前往连接与测试 ›</button>
                <button type="button" class="button small">刷新</button>
              </div>
            </div>
            <div class="laya-hub-status-strip">
              <span class="laya-hub-status-chip is-ok" data-test-chip><b>Laya 已就绪</b></span>
              <span class="laya-hub-status-chip">能力档位：<b>Gemini Decision</b></span>
            </div>
            <div class="laya-hub-pulse" data-test-pulse>
              <div class="laya-hub-pulse-modules">
                <div class="laya-hub-pulse-bar" data-test-pulse-bar>
                  <span class="laya-hub-pulse-seg is-rank-1" style="flex:65 0 0%"></span>
                  <span class="laya-hub-pulse-seg is-rank-2" style="flex:35 0 0%"></span>
                </div>
                <div class="laya-hub-pulse-legend" data-test-pulse-legend>
                  <span class="laya-hub-pulse-mod"><i class="is-rank-1"></i><span>memory_companion.write_gate.unlocalized_super_long_fallback_key_name</span><b>65%</b></span>
                  <span class="laya-hub-pulse-mod"><i class="is-rank-2"></i><span>记忆摘要叙事框架门控（外部记忆插件）</span><b>35%</b></span>
                </div>
              </div>
            </div>
          </section>
          <section class="laya-hub-group">
            <div class="laya-hub-rows">
              <article class="laya-hub-row">
                <div class="laya-hub-row-copy">
                  <div class="laya-hub-row-title">
                    <strong>单次意图汇总加速</strong>
                    <button type="button" class="laya-hub-origin-link">原位置 ›</button>
                  </div>
                </div>
                <div class="laya-hub-row-control">
                  <div class="laya-hub-seg">
                    <button type="button" class="laya-hub-seg-btn is-active">开启</button>
                    <button type="button" class="laya-hub-seg-btn">关闭</button>
                  </div>
                </div>
              </article>
              <div class="laya-hub-adv-item">
                <div class="laya-hub-adv-control">
                  <div class="laya-hub-adv-slider-wrap">
                    <label class="laya-hub-adv-num-box" data-test-adv-box>
                      <input type="number" class="laya-hub-adv-num" value="12" data-test-adv-num>
                      <span class="laya-hub-adv-unit">秒</span>
                    </label>
                  </div>
                </div>
              </div>
            </div>
          </section>
          <div class="laya-hub-drawer-backdrop">
            <aside class="laya-hub-drawer">
              <div class="laya-hub-drawer-body">
                <div class="laya-sandbox-cards">
                  <article class="laya-sandbox-card is-warn" data-test-sb-card>
                    <div class="laya-sandbox-card-head">
                      <strong>单次意图汇总加速</strong>
                      <span class="laya-sandbox-verdict is-warn" data-test-sb-verdict>情绪低落 · 紧绷压力 · 深度回忆</span>
                    </div>
                  </article>
                </div>
              </div>
            </aside>
          </div>
        </div>
      </div>
    </section>
  </div>
</div></body></html>`;

  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
    args: ["--disable-dev-shm-usage"],
  });
  try {
    const context = await browser.newContext({ viewport: { width: 375, height: 812 } });
    const page = await context.newPage();
    await page.setContent(html);
    const result = await page.evaluate(() => {
      const panelRect = document.querySelector("#shellPanel").getBoundingClientRect();
      const heroRect = document.querySelector("[data-test-hero]").getBoundingClientRect();
      const actionsRect = document.querySelector("[data-test-actions]").getBoundingClientRect();
      const actionChildren = Array.from(document.querySelectorAll("[data-test-actions] > *")).map(el => ({
        text: el.textContent.trim(),
        right: Math.round(el.getBoundingClientRect().right * 10) / 10,
        height: Math.round(el.getBoundingClientRect().height),
      }));
      const sbCard = document.querySelector("[data-test-sb-card]");
      const sbCardRect = sbCard.getBoundingClientRect();
      const sbVerdictRect = document.querySelector("[data-test-sb-verdict]").getBoundingClientRect();
      const segBtnH = Math.round(document.querySelector(".laya-hub-seg-btn").getBoundingClientRect().height);
      const originEl = document.querySelector(".laya-hub-origin-link");
      const originH = Math.round(originEl.getBoundingClientRect().height);
      const originOpacity = Number.parseFloat(getComputedStyle(originEl).opacity);
      const heroR = Number.parseFloat(getComputedStyle(document.querySelector("[data-test-hero]")).borderTopLeftRadius);
      const chipR = Number.parseFloat(getComputedStyle(document.querySelector("[data-test-chip]")).borderTopLeftRadius);
      const pulseRight = Math.round(document.querySelector("[data-test-pulse]").getBoundingClientRect().right * 10) / 10;
      const pulseBarRight = Math.round(document.querySelector("[data-test-pulse-bar]").getBoundingClientRect().right * 10) / 10;
      const pulseLegendRight = Math.round(document.querySelector("[data-test-pulse-legend]").getBoundingClientRect().right * 10) / 10;
      const advNumH = Math.round(document.querySelector("[data-test-adv-num]").getBoundingClientRect().height);
      return {
        docOverflow: document.documentElement.scrollWidth > innerWidth,
        panelRight: Math.round(panelRect.right * 10) / 10,
        heroRight: Math.round(heroRect.right * 10) / 10,
        actionsRight: Math.round(actionsRect.right * 10) / 10,
        actionChildren,
        sbOverflow: sbCard.scrollWidth > sbCard.clientWidth + 1 || sbVerdictRect.right > sbCardRect.right + 1,
        segBtnH,
        originH,
        originOpacity,
        heroR,
        chipR,
        pulseRight,
        pulseBarRight,
        pulseLegendRight,
        advNumH,
      };
    });
    assert.equal(result.docOverflow, false, "375px 文档不得横向溢出");
    assert.ok(result.actionsRight <= result.heroRight + 1, `Hero 操作栏(${result.actionsRight}) 不得超出 Hero 右缘(${result.heroRight})`);
    assert.ok(result.pulseRight <= result.heroRight + 1 && result.pulseBarRight <= result.heroRight + 1 && result.pulseLegendRight <= result.heroRight + 1,
      `375px 健康脉搏长 key 必须自动折行不撑破 Hero (hero=${result.heroRight}, pulse=${result.pulseRight}, bar=${result.pulseBarRight}, legend=${result.pulseLegendRight})`);
    assert.ok(result.chipR < result.heroR, `状态芯片圆角(${result.chipR})必须严格小于 Hero 外框(${result.heroR})`);
    assert.equal(result.originOpacity, 1, "行内跳转链静态 opacity 必须为 1");
    assert.ok(result.advNumH >= 40, `375px 进阶数字输入框高度应 >= 40px，实际 ${result.advNumH}`);
    for (const child of result.actionChildren) {
      assert.ok(child.right <= result.heroRight + 1 && child.right <= 375, `375px Hero 子控件 "${child.text}" 右缘 ${child.right} 超出 Hero ${result.heroRight}`);
    }
    assert.equal(result.sbOverflow, false, "375px 沙盒长裁决卡片不得横向溢出");
    assert.ok(result.segBtnH >= 36, `375px 分段按钮高度应 >= 36px，实际 ${result.segBtnH}`);
    assert.ok(result.originH >= 32, `375px 行内跳转链高度应 >= 32px，实际 ${result.originH}`);
    await context.close();
  } finally {
    await browser.close();
  }
});

test("Laya Control Center polish: localized write_gate & video_watch labels, tier/fallback hero chips, dynamic intentHeadCount tooltip, <label> adv-num-box, and mobile pulse wrap", async () => {
  const h = createHubHarness({
    scopeKind: "private",
    responses: {
      "targets/t1/roles/r1/model/laya": {
        enabled: true,
        mode: "gemini_decision",
        remote_model: "gemini-decision-2",
        capability_tier: "gemini_decision",
        fallback_remote_model: "jev-latest",
        endpoint_configured: true,
        supports_multimodal: true,
        onnx_available: false,
        turn_intent_bundle_enabled: true,
        timeout_seconds: 12,
        followup_confidence_threshold: 55,
        intent_bundle_manifest: { head_count: 21 },
        breaker: { state: "closed", cooldown_remaining_seconds: 0, consecutive_failures: 0, last_error_code: "" },
        health_24h: {
          window_hours: 24,
          total_calls: 100,
          ok_calls: 99,
          error_rate: 0.01,
          p50_ms: 82,
          p95_ms: 190,
          top_modules: [
            { source: "memory_companion.write_gate.summary_narrative_frame", share: 0.5, count: 50 },
            { source: "memory_companion.write_gate.write_salience", share: 0.3, count: 30 },
            { source: "memory_companion.write_gate.unknown_future_gate", share: 0.2, count: 20 },
          ],
        },
        ecosystem_laya: {
          video_watch: {
            detected: true,
            provider_id: "gemini-main",
            enabled_scenes: [
              "role_gate",
              "candidate_triage",
              "taste_and_gate",
              "comment_gate",
              "memory_recall",
              "digest_refresh",
            ],
          },
        },
        revision: 9,
      },
      "targets/t1/roles/r1/reply": {
        edit_token: "r".repeat(64),
        settings: {
          private_debounce_enabled: true,
          private_debounce_semantic_mode: "laya",
        },
      },
    },
  });
  h.hub.mount(h.root, { scopeKind: "private", harassmentApi: "" });
  await drain();

  const html = h.root.innerHTML;
  // 1. Sub-gate Chinese labels + prefix fallback (no raw memory_companion.write_gate.*)
  assert.match(html, /记忆摘要叙事框架门控（外部记忆插件）/);
  assert.match(html, /记忆写入显著度门控（外部记忆插件）/);
  assert.match(html, /记忆写入微门控（外部记忆插件）/);
  assert.doesNotMatch(html, /memory_companion\.write_gate\./);
  assert.equal(h.hub._helpers.sourceLabel("memory_companion.write_gate.scar_scene_policy"), "敏感心事留痕门控（外部记忆插件）");
  assert.equal(h.hub._helpers.sourceLabel("memory_companion.write_gate.any_new_gate"), "记忆写入微门控（外部记忆插件）");

  // 2. All 6 video_watch scenes localized cleanly
  for (const label of [
    "作息与状态门禁",
    "候选批排与封面预审",
    "喜好校准与记忆门禁",
    "评论前置分流",
    "看片记忆召回",
    "历史摘要刷新选优",
  ]) {
    assert.ok(html.includes(label), `Missing localized video_watch scene: ${label}`);
  }
  assert.doesNotMatch(html, /role gate|candidate triage|taste and gate|comment gate|memory recall|digest refresh/i);

  // 3. Hero tier & fallback model chips
  assert.match(html, /data-laya-hub-tier-chip>能力档位：<b>Gemini Decision<\/b>/);
  assert.match(html, /data-laya-hub-fallback-chip>备用模型：<b>jev-latest<\/b>/);

  // 4. No false yellow ONNX warning when "laya" is selected
  assert.doesNotMatch(html, /data-laya-onnx-note="true"/);

  // 5. <label class="laya-hub-adv-num-box"> wraps numeric inputs
  assert.match(html, /<label class="laya-hub-adv-num-box">/);
  assert.doesNotMatch(html, /<div class="laya-hub-adv-num-box">/);

  // 6. Dynamic intentHeadCount in tooltip (21 from manifest, not hardcoded 17)
  assert.match(html, /按场景一次合并完成最多 21 项轻量语义判断/);
  assert.doesNotMatch(html, /按场景一次合并完成最多 17 项轻量语义判断/);

  // CSS rules for pulse mobile wrap & 40px mobile numeric inputs
  const hubCss = readPage("laya-control-center.css");
  assert.match(hubCss, /\.laya-hub-pulse-modules\{[^}]*grid-template-columns:minmax\(0,1fr\)/);
  assert.match(hubCss, /\.laya-hub-pulse-legend\{[^}]*min-width:0[^}]*max-width:100%/);
  assert.match(hubCss, /\.laya-hub-pulse-mod\{[^}]*max-width:100%/);
  assert.match(hubCss, /\.laya-hub-pulse-mod>span\{[^}]*min-width:0[^}]*overflow-wrap:anywhere/);
  assert.match(hubCss, /\.laya-hub-adv-num,\.laya-hub-talk-num\{min-height:40px\}/);

  h.hub.unmount();
});
