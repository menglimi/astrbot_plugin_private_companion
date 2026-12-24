"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function buildSearchContext() {
  const win = {
    location: { hash: "", search: "", href: "http://localhost/" },
    history: { replaceState() {}, pushState() {} },
    addEventListener() {},
    removeEventListener() {},
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionProduct: {
      scopeKey: () => "role-a",
      identity: () => ({ installation_id: "i", operator_id: "o" }),
      role: () => ({ reply_api: "r/reply", config_api: "r/config", state_api: "r/state", model_api: "r/model" }),
      windowRole: () => ({ role_id: "r1", reply_api: "r/reply", config_api: "r/config", state_api: "r/state", model_api: "r/model" }),
      selection: () => ({ target_id: "t1", bot_id: "b1", role_id: "r1" }),
      target: () => ({ target_id: "t1", bot_id: "b1", scope_kind: "group", participant_id: "u1", display_name: "测试群" }),
      relative: v => v,
      request: async () => ({}),
    },
  };
  const doc = {
    readyState: "complete",
    documentElement: { dataset: {}, style: { setProperty() {} } },
    body: { classList: { toggle() {}, add() {}, remove() {} }, append() {} },
    head: { appendChild() {} },
    addEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: () => ({ setAttribute() {}, querySelector: () => null, querySelectorAll: () => [], append() {}, remove() {} }),
  };
  const ctx = vm.createContext({
    window: win, document: doc, globalThis: win, location: win.location, history: win.history,
    console, structuredClone, setTimeout, clearTimeout, requestAnimationFrame: cb => cb(),
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    crypto: { randomUUID: () => "uuid" },
    CSS: { escape: s => String(s) },
    Event: class {},
    CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o?.detail; } },
    MutationObserver: class { observe() {} disconnect() {} },
    WeakMap, WeakSet, URLSearchParams, RegExp, Intl, Math, Date, JSON, Object, Array, Map, Set, Number, String, Boolean, Promise,
  });
  ctx.window = win;
  win.window = win;

  for (const file of [
    "shell.js", "page-guards.js", "search-catalog.generated.js", "search-engine.js",
    "config-tiers.js", "workbench-page.js", "config-editor.js", "reply-page.js",
    "host-options-page.js", "state-maintenance.js", "memory-settings-section.js",
    "perception-native-page.js", "contact-page.js", "appearance-page.js",
    "expression-page.js", "learning-page.js", "quota-workbench.js", "models-page.js",
    "image-materials-page.js", "maintenance-page.js", "laya-control-center.js",
    "decision-page.js", "understanding-page.js", "semantic-page.js",
    "role-profile-transfer.js", "soul-panel.js", "cep-authorization.js", "experience-presets.js",
  ]) {
    if (fs.existsSync(path.join(PAGE_DIR, file))) {
      vm.runInContext(readPage(file), ctx, { filename: file });
    }
  }
  const appSrc = readPage("app.js");
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });
  return ctx;
}

const KV_COMPACTION_KEYS = [
  "kv_history_compaction_enabled",
  "kv_history_compaction_private_enabled",
  "kv_history_compaction_group_enabled",
  "kv_history_compaction_mode",
  "kv_history_compaction_trigger_ratio",
  "kv_history_compaction_provider_id",
  "kv_history_compaction_timeout_seconds",
  "kv_history_compaction_private_max_messages",
  "kv_history_compaction_private_max_chars",
  "kv_history_compaction_group_max_messages",
  "kv_history_compaction_group_max_chars",
  "kv_history_compaction_max_messages",
  "kv_history_compaction_max_chars",
  "kv_history_compaction_step_ratio",
];

const BANTER_FAST_PATH_KEYS = [
  "group_banter_fast_path_enabled",
  "group_banter_fast_path_provider_id",
  "group_banter_fast_path_thinking_mode",
  "group_banter_fast_path_max_turns",
];

const STICKER_AESTHETIC_KEYS = [
  "post_reply_sticker_enabled",
  "post_reply_sticker_placement_mode",
  "post_reply_sticker_context_borrow_enabled",
  "post_reply_sticker_min_score",
  "post_reply_sticker_probability",
  "post_reply_sticker_aesthetic_gate_enabled",
  "post_reply_sticker_aesthetic_min_alignment",
];

test("Newly added Cottage settings resolve cleanly via searchResultForPath and Chinese keyword ranking with exact DOM targets", () => {
  const ctx = buildSearchContext();
  const resolve = p => vm.runInContext(`searchResultForPath(${JSON.stringify(p)})`, ctx);
  const rank = q => vm.runInContext(`rankedSearchResults(${JSON.stringify(q)})`, ctx).filter(r => r && r.kind === "setting");
  const hostSrc = readPage("host-options-page.js");
  const layaSrc = readPage("laya-control-center.js");
  const hasBanterUi = hostSrc.includes("group_banter_fast_path_enabled");
  const hasAestheticUi = layaSrc.includes("post_reply_sticker_aesthetic_gate_enabled");
  const hasSoulMetaphor = readPage("soul-panel.js").includes("allowance_metaphor");

  // 1. All 14 KV warm compaction settings route directly to #kvCompactionWorkspace (zero stale toast)
  for (const field of KV_COMPACTION_KEYS) {
    const p = `runtime.${field}`;
    const res = resolve(p);
    assert.ok(res, `searchResultForPath(${p}) must resolve`);
    const loc = res.location;
    assert.equal(loc.tab, "maintenance", `${p} tab`);
    assert.equal(loc.subtab, "cache", `${p} subtab`);
    assert.equal(loc.root, "#kvCompactionWorkspace", `${p} root`);
    assert.ok(!loc.hostConfigHint, `${p} must be a live Cottage control without hostConfigHint`);
  }

  // 2. All 4 Group Banter Fast-Path settings route directly to #groupToolBudgetWorkspace when present
  if (hasBanterUi) {
    for (const field of BANTER_FAST_PATH_KEYS) {
      const p = `runtime.${field}`;
      const res = resolve(p);
      assert.ok(res, `searchResultForPath(${p}) must resolve`);
      assert.equal(res.location.tab, "decision", `${p} tab`);
      assert.equal(res.location.decisionView, "tempo", `${p} decisionView`);
      assert.equal(res.location.root, "#groupToolBudgetWorkspace", `${p} root`);
      assert.ok(!res.location.hostConfigHint, `${p} must not fall back to hostConfigHint`);
    }
  }

  // 3. All 7 Post-Reply Sticker settings (incl. aesthetic gate) route directly to #layaControlCenter when present
  if (hasAestheticUi) {
    for (const field of STICKER_AESTHETIC_KEYS) {
      const p = `runtime.${field}`;
      const res = resolve(p);
      assert.ok(res, `searchResultForPath(${p}) must resolve`);
      assert.equal(res.location.tab, "decision", `${p} tab`);
      assert.equal(res.location.decisionView, "laya", `${p} decisionView`);
      assert.equal(res.location.root, "#layaControlCenter", `${p} root`);
      assert.match(res.location.selector || "", new RegExp(`data-search-key="runtime\\.${field}"`), `${p} exact selector`);
      assert.ok(!res.location.hostConfigHint, `${p} must not carry stale hostConfigHint`);
    }
  }

  // 4. Expression learning, balance amount, and soul profile settings locate cleanly
  for (const p of [
    "expression.learning.mmr_diversity_enabled",
    "expression.learning.top_level_text_only",
    "proactive.contact.balance_include_amount_in_message",
  ]) {
    const res = resolve(p);
    assert.ok(res && res.location?.root, `${p} must resolve to a concrete workspace root`);
    assert.ok(!res.location.hostConfigHint, `${p} must not carry hostConfigHint`);
  }
  const configEditorSrc = readPage("config-editor.js");
  for (const field of ["active_signal_limit", "auto_eviction_enabled"]) {
    if (!configEditorSrc.includes(field)) continue;
    const p = `expression.learning.${field}`;
    const res = resolve(p);
    assert.ok(res && res.location?.root === "#expressionLearningConfigWorkspace", `${p} must resolve to learning strategy`);
  }
  if (hasSoulMetaphor) {
    for (const p of ["soul_profile.allowance_metaphor", "soul_profile.manual_override_lock"]) {
      const res = resolve(p);
      assert.ok(res && res.location?.root === "#soulProfileWorkspace", `${p} must resolve to #soulProfileWorkspace`);
    }
  }

  // 5. Chinese keyword Top-3 search recall
  const probes = [
    ["群聊热缓存异步对话压缩", "runtime.kv_history_compaction_group_enabled"],
    ["私聊热缓存异步对话压缩", "runtime.kv_history_compaction_private_enabled"],
    ["按模型上限自动触发比例", "runtime.kv_history_compaction_trigger_ratio"],
    ["在消息里说出金额", "proactive.contact.balance_include_amount_in_message"],
  ];
  if (hasBanterUi) {
    probes.push(
      ["群聊轻快纯聊通道", "runtime.group_banter_fast_path_enabled"],
      ["纯聊通道思考强度档位", "runtime.group_banter_fast_path_thinking_mode"],
      ["纯聊通道独立快模型", "runtime.group_banter_fast_path_provider_id"],
    );
  }
  if (hasAestheticUi) {
    probes.push(
      ["借用画风把关", "runtime.post_reply_sticker_aesthetic_gate_enabled"],
      ["美学契合下限", "runtime.post_reply_sticker_aesthetic_min_alignment"],
    );
  }
  if (hasSoulMetaphor) {
    probes.push(["额度自然称呼", "soul_profile.allowance_metaphor"]);
  }
  for (const [query, expectedPath] of probes) {
    const top3 = rank(query).slice(0, 3);
    const hit = top3.some(r => {
      const paths = new Set([...(r.schemaPaths || []), r.entry?.dottedKey, `${r.entry?.group}.${r.entry?.field}`].filter(Boolean));
      return paths.has(expectedPath);
    });
    assert.ok(hit, `Chinese query "${query}" must rank ${expectedPath} in Top-3 (got ${top3.map(r => r.entry?.dottedKey).join(", ")})`);
  }
});

test("Playwright DOM Locate Audit: every newly added Cottage control mounts, auto-expands details, and highlights cleanly", async () => {
  let chromium;
  try { ({ chromium } = require("playwright")); } catch (_) {}
  if (!chromium) return;

  const bundleCss = readPage("home-bundle.css") + "\n" + readPage("subpages-bundle.css");
  const hostOptionsJs = readPage("host-options-page.js");
  const layaJs = readPage("laya-control-center.js");
  const hasBanterUi = hostOptionsJs.includes("group_banter_fast_path_enabled");
  const hasAestheticUi = layaJs.includes("post_reply_sticker_aesthetic_gate_enabled");

  const htmlDoc = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <style>${bundleCss}</style>
</head>
<body>
  <div id="homeShell" class="shell">
    <main class="shell-panel-body">
      <section id="groupToolBudgetWorkspace"></section>
      <section id="kvCompactionWorkspace"></section>
      <section id="layaControlCenter"></section>
    </main>
  </div>
</body>
</html>`;

  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
    args: ["--disable-dev-shm-usage"],
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    await page.setContent(htmlDoc, { waitUntil: "load" });
    await page.evaluate(() => {
      const hostOptionsData = {
        status: "ok",
        data: {
          voice_reply: { enabled: false, singsing_enabled: false, probability: 0.2, private_probability: -1, group_probability: -1 },
          poke: { enabled: true, trigger_probability: 0.5, back_probability: 0.5, back_times: 1, model_reply_enabled: false, model_reply_probability: 0.3, context_reply_enabled: false, context_delay_seconds: 5, replies: ["哼"] },
          qq_pre_reply_reaction: { enabled: true, picker_mode: "auto_jev", emoji_id: 1, scope: "all", semantics_mode: "auto", channel_scope: "group_only", clear_after_reply: false, turn_note_enabled: true },
          qq_emoji_react: { max_per_turn: 0, max_per_message: 0, max_messages_per_turn: 0, group_rate_limit_per_min: 40, pacing_min_ms: 220, pacing_max_ms: 450, allow_private: false },
          forward_intake: { max_forwards: 4, max_nodes: 32, max_depth: 4, parse_nested: true },
          forward_bounds: { max_forwards: 10, max_nodes: 300, max_depth: 10 },
          group_tool_budget: { group_max_tool_steps: 0, group_tool_discovery_enabled: false, tool_result_compaction_preset: "off", tool_result_compaction_enabled: false, tool_result_compaction_min_chars: 2000, tool_result_compaction_max_chars: 600 },
          group_tool_budget_bounds: { max_steps: 256, tool_result_compaction_min_chars: [100, 100000], tool_result_compaction_max_chars: [120, 8000] },
          group_banter_fast_path: { group_banter_fast_path_enabled: true, group_banter_fast_path_provider_id: "", group_banter_fast_path_thinking_mode: "low", group_banter_fast_path_max_turns: 30 },
          kv_history_compaction: {
            kv_history_compaction_enabled: true,
            kv_history_compaction_private_enabled: true,
            kv_history_compaction_group_enabled: true,
            kv_history_compaction_mode: "warm_llm",
            kv_history_compaction_trigger_ratio: 0.75,
            kv_history_compaction_provider_id: "",
            kv_history_compaction_timeout_seconds: 45,
            kv_history_compaction_private_max_messages: 0,
            kv_history_compaction_private_max_chars: 0,
            kv_history_compaction_group_max_messages: 0,
            kv_history_compaction_group_max_chars: 0,
            kv_history_compaction_max_messages: 40,
            kv_history_compaction_max_chars: 24000,
            kv_history_compaction_step_ratio: 0.2,
          },
          laya_runtime: {
            post_reply_sticker_enabled: true,
            post_reply_sticker_min_score: 0.74,
            post_reply_sticker_probability: 0.38,
            post_reply_sticker_placement_mode: "natural_mixed",
            post_reply_sticker_context_borrow_enabled: true,
            post_reply_sticker_aesthetic_gate_enabled: true,
            post_reply_sticker_aesthetic_min_alignment: 0.32,
            semantic_debounce_maximum_wait_ms: 15000,
            semantic_debounce_threshold: 0.8,
            semantic_debounce_inference_timeout_ms: 1500,
          },
          edit_tokens: {
            group_tool_budget: "tok-gtb",
            group_banter_fast_path: "tok-banter",
            kv_history_compaction: "tok-kv",
            laya_runtime: "tok-laya",
          },
          apply_modes: {
            group_tool_budget: "immediate_next_input",
            group_banter_fast_path: "immediate_next_input",
            kv_history_compaction: "immediate_next_input",
            laya_runtime: "immediate_next_input",
          },
        },
      };
      window.AstrBotPluginPage = {
        apiGet: async endpoint => {
          if (endpoint === "host-options") return hostOptionsData;
          if (String(endpoint).includes("laya")) {
            return {
              status: "ok",
              data: {
                enabled: true, ready: true, provider_id: "laya-1",
                settings: { enabled: true, timeout_seconds: 20, followup_confidence_threshold: 0, turn_intent_bundle_enabled: true, decision_fields: {} },
              },
            };
          }
          return { status: "ok", data: { settings: {}, values: {}, effective: {} } };
        },
        apiPost: async () => hostOptionsData,
      };
      window.CompanionProduct = {
        bridgeNow: () => window.AstrBotPluginPage,
        bridgeFor: async () => window.AstrBotPluginPage,
        role: () => ({ role_id: "kazusa", reply_api: "role/reply", config_api: "role/config", model_api: "role/model" }),
        target: () => ({ scope_kind: "group", display_name: "测试群" }),
        request: async endpoint => window.AstrBotPluginPage.apiGet(endpoint),
      };
    });
    await page.addScriptTag({ content: hostOptionsJs });
    await page.addScriptTag({ content: layaJs });

    const result = await page.evaluate(async ({ kvKeys, banterKeys, stickerKeys, hasBanterUi: checkBanter, hasAestheticUi: checkAesthetic }) => {
      window.CompanionHostOptionsPage.mount({
        groupToolBudgetRoot: document.getElementById("groupToolBudgetWorkspace"),
        kvCompactionRoot: document.getElementById("kvCompactionWorkspace"),
      });
      if (checkAesthetic && window.CompanionLayaControlCenter?.mount) {
        window.CompanionLayaControlCenter.mount(document.getElementById("layaControlCenter"), { scopeKind: "group" });
      }
      await new Promise(r => setTimeout(r, 120));

      function locateAndReveal(rootSel, key) {
        const root = document.querySelector(rootSel);
        const node = root?.querySelector(`[data-search-key="runtime.${key}"]`);
        if (!node) return { found: false };
        for (let cur = node.parentElement; cur; cur = cur.parentElement) {
          if (cur.tagName === "DETAILS") cur.open = true;
        }
        node.scrollIntoView({ block: "center" });
        const row = node.closest(".host-options-row, .laya-hub-adv-item, .laya-hub-subtoggle, .laya-hub-row") || node;
        const r = row.getBoundingClientRect();
        return { found: true, width: r.width, height: r.height };
      }

      const missing = [];
      for (const k of kvKeys) {
        const res = locateAndReveal("#kvCompactionWorkspace", k);
        if (!res.found || res.width <= 0 || res.height <= 0) missing.push(`kv:${k}:${JSON.stringify(res)}`);
      }
      if (checkBanter) {
        for (const k of banterKeys) {
          const res = locateAndReveal("#groupToolBudgetWorkspace", k);
          if (!res.found || res.width <= 0 || res.height <= 0) missing.push(`banter:${k}:${JSON.stringify(res)}`);
        }
      }
      if (checkAesthetic) {
        for (const k of stickerKeys) {
          const res = locateAndReveal("#layaControlCenter", k);
          if (!res.found || res.width <= 0 || res.height <= 0) missing.push(`sticker:${k}:${JSON.stringify(res)}`);
        }
      }
      return { missing };
    }, { kvKeys: KV_COMPACTION_KEYS, banterKeys: BANTER_FAST_PATH_KEYS, stickerKeys: STICKER_AESTHETIC_KEYS, hasBanterUi, hasAestheticUi });

    assert.deepEqual(result.missing, [], `All newly added Cottage controls must mount and reveal cleanly: ${result.missing.join(", ")}`);
    await page.close();
  } finally {
    await browser.close();
  }
});
