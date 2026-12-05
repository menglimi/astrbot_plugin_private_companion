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

function createHubHarness({ scopeKind = "private", responses = {}, failRoutes = {} } = {}) {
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
      revision: 3,
    },
    "targets/t1/roles/r1/reply": {
      edit_token: "r".repeat(64),
      settings: {
        private_debounce_semantic_mode: "off",
        group_wakeup_semantic_review_enabled: false,
        passive_cadence_engine: "rules_only",
        multimodal_gate_engine: "rules_only",
        private_closing_guard_enabled: true,
        unrelated_reply_flag: "keep-me",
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
  };

  const stateStore = {};
  for (const [k, v] of Object.entries(defaults)) {
    stateStore[k] = structuredClone(Object.hasOwn(responses, k) ? responses[k] : v);
  }

  const routeKey = (route, query) => {
    if (!query || typeof query !== "object") return route;
    const qs = Object.entries(query)
      .filter(([k]) => k !== "layer")
      .map(([k, v]) => `${k}=${v}`)
      .join("&");
    return qs ? `${route}?${qs}` : route;
  };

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
      if (route === "targets/t1/roles/r1/model/laya/save") {
        const cur = stateStore["targets/t1/roles/r1/model/laya"];
        cur.enabled = body.changes.enabled;
        cur.revision += 1;
        return { status: "ok", data: structuredClone(cur) };
      }
      if (route === "targets/t1/roles/r1/reply/configure") {
        const cur = stateStore["targets/t1/roles/r1/reply"];
        Object.assign(cur.settings, body.changes);
        cur.edit_token = "R".repeat(64);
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
      target: () => ({ target_id: "t1", scope_kind: scopeKind, participant_id: "u1" }),
      roleTarget: () => ({ target_id: "t1", scope_kind: scopeKind }),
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

  const root = {
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener(type) { delete handlers[type]; },
    querySelectorAll: () => [],
    click(selector, dataset) {
      handlers.click?.({
        target: {
          closest: sel => (sel === selector ? { dataset } : null),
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
  };

  return {
    hub: windowObj.CompanionLayaControlCenter,
    root,
    calls,
    toasts,
    stateStore,
    registeredGuards,
  };
}

test("1-click presets fan out cleanly to all 10 switches and preserve unrelated fields", async () => {
  const h = createHubHarness();
  h.hub.mount(h.root, {
    scopeKind: "private",
    harassmentApi: "targets/t1/roles/r1/reply/harassment",
  });
  await drain();

  // Initial state matches rules_only across all 10 switches
  assert.match(h.root.innerHTML, /data-laya-preset="rules_only"/);
  assert.match(h.root.innerHTML, /本页可控：<b>10 \/ 10 项<\/b>/);
  assert.match(h.root.innerHTML, /QQ 消息气泡贴回应（回复前）/);
  assert.doesNotMatch(h.root.innerHTML, /QQ 回复前表情挑选/);

  // Click preset 1: auto_laya
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "auto_laya" });
  await drain(12);

  assert.match(h.root.innerHTML, /data-laya-preset="auto_laya"/);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.private_debounce_semantic_mode, "laya");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.group_wakeup_semantic_review_enabled, true);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.passive_cadence_engine, "auto_jev");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.multimodal_gate_engine, "auto_jev");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.unrelated_reply_flag, "keep-me");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply/harassment"].settings.judge_enabled, true);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply/harassment"].settings.cooldown_seconds, 180);
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.picker_mode, "auto_jev");
  assert.equal(h.stateStore["host-options"].poke.poke_decision_engine, "auto_jev");
  assert.equal(h.stateStore["config?sections=proactive.contact"].sections["proactive.contact"].settings.proactive_cadence_engine, "auto_jev");
  assert.equal(h.stateStore["config?sections=proactive.contact"].sections["proactive.contact"].settings.max_contacts_24h, 6);
  assert.equal(h.stateStore["targets/t1/roles/r1/config?sections=qzone,group_participation,image_review"].sections.qzone.settings.qzone_gate_engine, "auto_jev");
  assert.equal(h.stateStore["targets/t1/roles/r1/state"].settings.background_gate_engine, "auto_jev");
  assert.ok(h.toasts.some(msg => msg.includes("全链路自动优先 Laya（推荐）") && msg.includes("10 项")));

  // Click preset 2: light_llm
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "light_llm" });
  await drain(12);

  assert.match(h.root.innerHTML, /data-laya-preset="light_llm"/);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.passive_cadence_engine, "llm");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.multimodal_gate_engine, "llm");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.private_debounce_semantic_mode, "off");
  assert.equal(h.stateStore["targets/t1/roles/r1/reply"].settings.group_wakeup_semantic_review_enabled, false);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply/harassment"].settings.judge_enabled, true);
  assert.equal(h.stateStore["host-options"].qq_pre_reply_reaction.picker_mode, "static");
  assert.equal(h.stateStore["host-options"].poke.poke_decision_engine, "llm");
  assert.equal(h.stateStore["config?sections=proactive.contact"].sections["proactive.contact"].settings.proactive_cadence_engine, "llm");
  assert.equal(h.stateStore["targets/t1/roles/r1/config?sections=qzone,group_participation,image_review"].sections.qzone.settings.qzone_gate_engine, "llm");
  assert.equal(h.stateStore["targets/t1/roles/r1/state"].settings.background_gate_engine, "llm");

  // Click preset 3: rules_only
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "rules_only" });
  await drain(12);

  assert.match(h.root.innerHTML, /data-laya-preset="rules_only"/);
  assert.equal(h.stateStore["targets/t1/roles/r1/reply/harassment"].settings.judge_enabled, false);
  assert.equal(h.stateStore["host-options"].poke.poke_decision_engine, "rules_only");

  h.hub.unmount();
});

test("mixed-state detection switches to 自定义组合 and custom fine-tuning tracks dirty guard + saves", async () => {
  const h = createHubHarness();
  h.hub.mount(h.root, {
    scopeKind: "private",
    harassmentApi: "targets/t1/roles/r1/reply/harassment",
  });
  await drain();

  // Toggle one switch to create mixed state
  assert.equal(h.hub.isDirty(), false);
  h.root.click("[data-laya-hub-switch]", {
    layaHubSwitch: "private_debounce_semantic_mode",
    layaHubValue: "laya",
  });

  assert.equal(h.hub.isDirty(), true);
  assert.equal(h.registeredGuards.get("laya-control-center")?.dirty(), true);
  assert.match(h.root.innerHTML, /data-laya-preset="custom"/);
  assert.match(h.root.innerHTML, /当前：自定义组合/);
  assert.match(h.root.innerHTML, /已调整 <strong>1<\/strong> 项模块策略/);

  // Save custom draft — should ONLY POST to reply/configure
  const postBefore = h.calls.filter(c => c.method === "POST").length;
  h.root.click("[data-laya-hub-save]", {});
  await drain(10);
  const newPosts = h.calls.filter(c => c.method === "POST").slice(postBefore);
  assert.equal(newPosts.length, 1);
  assert.equal(newPosts[0].route, "targets/t1/roles/r1/reply/configure");
  assert.deepEqual(newPosts[0].body.changes, { private_debounce_semantic_mode: "laya" });
  assert.equal(h.hub.isDirty(), false);
  assert.match(h.root.innerHTML, /当前：自定义组合/);

  // Inline master Laya switch toggles via /laya/save
  h.root.change("[data-laya-hub-master]", false);
  await drain(8);
  assert.equal(h.stateStore["targets/t1/roles/r1/model/laya"].enabled, false);
  assert.match(h.root.innerHTML, /Laya 未启用/);
  assert.match(h.root.innerHTML, /未启用 Laya/);

  h.hub.unmount();
  assert.equal(h.registeredGuards.size, 0);
});

test("graceful partial-key handling when sibling PR keys are absent on base branch and in group scope", async () => {
  const h = createHubHarness({
    scopeKind: "group",
    responses: {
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

  // Only 3 keys available in group scope on base branch (debounce, group_wakeup, picker_mode)
  assert.match(h.root.innerHTML, /本页可控：<b>3 \/ 10 项<\/b>/);
  assert.match(h.root.innerHTML, /仅私聊窗口生效/);
  assert.match(h.root.innerHTML, /当前后端未启用此模块开关/);

  // Applying auto_laya preset MUST ONLY write those 3 keys (reply + qq_pre_reply_reaction), NEVER poke/proactive/qzone/state/harassment!
  h.root.click("[data-laya-hub-preset]", { layaHubPreset: "auto_laya" });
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

test("auto-piggyback 6 gates reflect live Laya + parent feature + multimodal backend status", () => {
  const h = createHubHarness();
  const { buildAutoGatesState } = h.hub._helpers;

  // All enabled with gemini_decision multimodal backend
  const active = buildAutoGatesState({
    laya: { phase: "ready", data: { enabled: true, mode: "gemini_decision" } },
    reply: { phase: "ready", settings: { private_closing_guard_enabled: true } },
    groupParticipation: { phase: "ready", settings: { enable_group_repeat_follow: true } },
    imageReview: { phase: "ready", settings: { enable_group_nsfw_private_fallback: true } },
    proactive: { phase: "ready", settings: { enabled: true, enable_llm_proactive_persona_judge: true } },
  });
  assert.equal(active.length, 6);
  assert.ok(active.every(item => item.state === "active"), `Expected all 6 gates active: ${JSON.stringify(active)}`);

  // Non-multimodal Laya backend turns image_review_gate into parent_off
  const nonMm = buildAutoGatesState({
    laya: { phase: "ready", data: { enabled: true, mode: "remote" } },
    reply: { phase: "ready", settings: { private_closing_guard_enabled: false } },
    groupParticipation: { phase: "ready", settings: { enable_group_repeat_follow: false } },
    imageReview: { phase: "ready", settings: { enable_group_nsfw_private_fallback: true } },
    proactive: { phase: "ready", settings: { enabled: true, enable_llm_proactive_persona_judge: false } },
  });
  const byId = Object.fromEntries(nonMm.map(item => [item.id, item]));
  assert.equal(byId.followup_guard.state, "active");
  assert.equal(byId.role_intervention.state, "active");
  assert.equal(byId.private_closing.state, "parent_off");
  assert.equal(byId.group_repeat.state, "parent_off");
  assert.equal(byId.image_review_gate.state, "parent_off");
  assert.equal(byId.proactive_judge_prescreen.state, "parent_off");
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
  assert.match(hubCss, /\.laya-hub-status-chip\{[^}]*border-radius:var\(--r-md\)/, "multi-line-capable status chip must use card radius var(--r-md)");
  assert.doesNotMatch(hubJs, /icon:\s*["']sparkles["']|✨/, "laya-control-center.js must use crisp geometric icons instead of AI sparkles");
});

test("index.html wires laya-control-center.js inside companion-full-assets before decision-page.js and page-build.json stays synced", () => {
  const indexHtml = readPage("index.html");
  const manifest = JSON.parse(readPage("page-build.json"));

  const templateMatch = indexHtml.match(/<template\s+id="companion-full-assets">([\s\S]*?)<\/template>/);
  assert.ok(templateMatch, "index.html must contain <template id=\"companion-full-assets\">");
  const fullAssets = templateMatch[1];

  const layaMatch = fullAssets.match(/<script\s+defer\s+src="laya-control-center\.js\?v=([0-9a-f]{12})"><\/script>/);
  assert.ok(layaMatch, "companion-full-assets must include deferred laya-control-center.js with 12-char version hash");

  const decisionIndex = fullAssets.indexOf('src="decision-page.js');
  const modelsIndex = fullAssets.indexOf('src="models-page.js');
  const layaIndex = fullAssets.indexOf('src="laya-control-center.js');
  assert.ok(decisionIndex > layaIndex, "laya-control-center.js must load before decision-page.js");
  assert.ok(modelsIndex > layaIndex, "laya-control-center.js must load before models-page.js");

  assert.ok(manifest.files["laya-control-center.js"], "page-build.json must track laya-control-center.js");
  assert.ok(manifest.files["laya-control-center.css"], "page-build.json must track laya-control-center.css");
  assert.equal(
    layaMatch[1],
    manifest.files["laya-control-center.js"].slice(0, 12),
    "index.html version query must match synced page-build.json digest"
  );
});
