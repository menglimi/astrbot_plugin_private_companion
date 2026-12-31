"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readRel = rel => fs.readFileSync(path.join(ROOT, rel), "utf8");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function loadPresetsApi() {
  const code = readPage("experience-presets.js");
  const ctx = {
    window: {},
    document: {},
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    URLSearchParams,
    console,
    setTimeout,
    clearTimeout,
  };
  ctx.window = ctx.window;
  vm.runInNewContext(code, ctx, { filename: "experience-presets.js" });
  return ctx.window.CompanionExperiencePresets;
}

test("50 progressive cards / 5 mental categories / 3 scene pills, 0 orphans, 3 bug fixes, red-tier iron law, and 0 hardcoded CSS colors", () => {
  const api = loadPresetsApi();
  const schema = JSON.parse(readRel("_conf_schema.json"));

  // 1. Exact architecture counts
  assert.equal(api.EXPERIENCE_PRESETS.length, 3);
  assert.deepEqual(
    Array.from(api.EXPERIENCE_PRESETS, p => p.id),
    ["classic_original", "natural_upgraded", "geek_flagship"],
  );
  assert.equal(api.MENTAL_CATEGORIES.length, 5);
  assert.deepEqual(
    Array.from(api.MENTAL_CATEGORIES, c => c.id),
    ["voice_cadence", "group_social", "life_proactive", "perf_engine", "ecosystem_shield"],
  );
  assert.equal(api.CAPABILITY_CARDS.length, 50);

  // Category distribution: 14 + 15 + 9 + 12 = 50
  const byCat = { voice_cadence: 0, group_social: 0, life_proactive: 0, perf_engine: 0 };
  for (const card of api.CAPABILITY_CARDS) {
    assert.ok(Object.hasOwn(byCat, card.category), `unexpected card category: ${card.category}`);
    byCat[card.category] += 1;
  }
  assert.deepEqual(byCat, { voice_cadence: 14, group_social: 15, life_proactive: 9, perf_engine: 12 });

  // 0 orphans & 0 unknown card paths & 0 voice fields
  const orphans = api.EXPERIENCE_FIELDS.filter(f => !api.CARD_BY_PATH.get(f.canonicalPath));
  assert.deepEqual(Array.from(orphans, f => f.canonicalPath), [], "every EXPERIENCE_FIELD must belong to a capability card");
  for (const card of api.CAPABILITY_CARDS) {
    for (const p of [card.primaryField, ...card.subFields]) {
      assert.ok(api.lookupFieldByPath(p), `card ${card.cardId} references unknown field path ${p}`);
    }
  }
  assert.equal(api.EXPERIENCE_FIELDS.some(f => f.field.includes("voice")), false);

  // 2. Three old bug regressions
  // BUG-EP-1: group_vision_caption_mode.natural must be "eager_background", not "off"
  const visionCaption = api.lookupFieldByPath("conversation.group_participation.group_vision_caption_mode");
  assert.equal(visionCaption.natural, "eager_background");
  assert.equal(visionCaption.classic, undefined);

  // BUG-EP-2: zero dead MC paths in ECOSYSTEM_UPGRADE_LINKS.mc
  const mcEco = api.ECOSYSTEM_UPGRADE_LINKS.find(c => c.id === "mc");
  assert.ok(mcEco && mcEco.items.length >= 10);
  for (const dead of [
    "group_memory.multi_person_cards_enabled",
    "retrieval.ppr_hub_debiasing_enabled",
    "retrieval.synonym_bridge_enabled",
    "retrieval.multimodal_image_embedding_enabled",
  ]) {
    assert.ok(!mcEco.items.some(i => i.path === dead), `dead MC path leaked: ${dead}`);
  }

  // BUG-EP-3: zero duplicate keys in EXPERIENCE_VALUE_LABELS and no duplicate cross_platform_quiet_seconds branch
  const jsSrc = readPage("experience-presets.js");
  const labelBlock = jsSrc.slice(
    jsSrc.indexOf("const EXPERIENCE_VALUE_LABELS = Object.freeze({"),
    jsSrc.indexOf("const EXPERIENCE_FIELD_TIERS ="),
  );
  const topKeys = [...labelBlock.matchAll(/^\s{4}([a-z0-9_]+)\s*:\s*Object\.freeze\(/gm)].map(m => m[1]);
  assert.equal(topKeys.length, new Set(topKeys).size, `duplicate keys in EXPERIENCE_VALUE_LABELS: ${topKeys}`);
  const fmtBlock = jsSrc.slice(
    jsSrc.indexOf("function formatExperienceValue("),
    jsSrc.indexOf("function formatExperienceValue(") + 4000,
  );
  const cpqMatches = fmtBlock.match(/(?:fieldName|field|key) === "cross_platform_quiet_seconds"/g) || [];
  assert.equal(cpqMatches.length, 1, "formatExperienceValue must check cross_platform_quiet_seconds exactly once");

  // 3. Red-tier iron law: default OFF in schema AND NEVER checked by ANY scene preset
  assert.equal(schema.model.items.background_temperature_locked.default, false);
  assert.equal(schema.model.items.background_reasoning_policy.default, "inherit");
  assert.equal(schema.segmentation.items.strip_trailing_bubble_period.default, false);
  assert.equal(schema.self_profile.items.proactive_enabled.default, false);
  assert.equal(schema.self_profile.items.allow_avatar.default, false);
  assert.equal(schema.self_profile.items.allow_signature.default, false);
  assert.equal(schema.self_profile.items.allow_nickname.default, false);
  assert.equal(schema.self_profile.items.allow_group_card.default, false);
  assert.equal(schema.runtime.items.kv_history_compaction_group_enabled.default, false);

  // Yellow-tier defaults ON + 1-click toggleable
  assert.equal(schema.segmentation.items.allow_short_lead_bubble.default, true);
  assert.equal(schema.runtime.items.post_reply_sticker_inline_after_text.default, false);
  for (const yellowPath of [
    "runtime.post_reply_sticker_inline_after_text",
    "conversation.presentation.allow_short_lead_bubble",
    "conversation.presentation.group_auto_quote_policy",
  ]) {
    assert.ok(api.CARD_BY_PATH.get(yellowPath), `yellow-tier field missing from capability cards: ${yellowPath}`);
  }

  const redPaths = [
    "model.background_temperature_locked",
    "self_profile.proactive_enabled",
    "self_profile.allow_avatar",
    "self_profile.allow_signature",
    "self_profile.allow_nickname",
    "self_profile.allow_group_card",
    "relationship.affect.relationship_slow_burn_enabled",
    "expression.learning.prereview_mode",
    "conversation.presentation.strip_trailing_bubble_period",
    "trim_signed_historical_reasoning",
    "runtime.kv_history_compaction_private_enabled",
    "runtime.post_reply_sticker_context_borrow_enabled",
    "qq_pre_reply_reaction.enabled",
    "conversation.presentation.rich_send_orchestrator_enabled",
    "storage.sqlite_low_io",
  ];
  for (const redPath of redPaths) {
    const spec = api.lookupFieldByPath(redPath);
    assert.ok(spec, `missing red-tier field ${redPath}`);
    assert.equal(spec.optional, true, `red-tier ${redPath} must be optional`);
    assert.ok(spec.manualOnly || spec.riskTier === "manual", `red-tier ${redPath} must be manualOnly`);
    assert.notEqual(spec.geek, true, `red-tier ${redPath} must NEVER have geek=true`);
    for (const preset of api.EXPERIENCE_PRESETS) {
      for (const patch of preset.patches) {
        assert.equal(
          patch.group === spec.group && Object.prototype.hasOwnProperty.call(patch.changes, spec.field),
          false,
          `red-tier ${redPath} leaked into preset ${preset.id}`,
        );
      }
    }
  }

  // 4. CSS 0 hardcoded color check
  const cssSrc = readPage("experience-presets.css").replace(/\/\*[\s\S]*?\*\//g, "");
  const hardcoded = cssSrc.match(/#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\s*\(/g) || [];
  assert.deepEqual(hardcoded, [], `experience-presets.css must have 0 hardcoded colors, found: ${hardcoded}`);
});

function buildBrowserHarnessHtml({ scopeKind = "private" } = {}) {
  const tokensCss = readPage("tokens.css");
  const expCss = readPage("experience-presets.css");
  const expJs = readPage("experience-presets.js");

  return `<!doctype html><html lang="zh-CN" data-theme="dawn"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>${tokensCss}\n${expCss}
      *{box-sizing:border-box}
      body{margin:0;padding:16px;background:var(--t-canvas);color:var(--t-text);font-family:system-ui,-apple-system,sans-serif;}
      .button{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:1px solid var(--t-line-firm);border-radius:var(--r-sm);background:var(--t-surface);color:var(--t-text-strong);font:inherit;font-size:var(--fs-tiny);font-weight:600;padding:8px 14px;cursor:pointer;}
      .button.primary{border-color:var(--t-accent);background:var(--t-accent);color:var(--t-on-accent,var(--t-surface-raised));}
    </style>
  </head><body>
    <div id="heroHost"></div>
    <script>
      const replySettings = {
        prompt_minimal_persona_mode: false,
        first_person_thinking_monologue_enabled: false,
        allow_short_lead_bubble: true,
        strip_trailing_bubble_comma: false,
        strip_trailing_bubble_period: false,
        strip_action_brackets_enabled: false,
        part_gap_mode: "fixed",
        part_gap_ms: 900,
        streaming_mode: "buffered",
        group_debounce_preset: "standard",
        group_air_guard_enabled: false,
        group_air_guard_mode: "prompt_hint",
        reply_quote_enabled: false,
        reply_quote_group_enabled: false,
        reply_quote_policy: "classic",
        group_auto_quote_policy: "auto",
        group_zone_c_temporal_elision_enabled: false,
        group_laya_peer_framing_enabled: true,
        group_eavesdrop_non_recipient_framing_enabled: true,
        group_voluntary_silence_enabled: false,
        group_post_gen_freshness_gate_enabled: true,
        inflight_same_sender_burst_merge_enabled: true,
        same_target_antirepeat_enabled: true,
        passive_cadence_enabled: true,
        passive_cadence_opener_diversity_enabled: false,
        attention_drift_level: "off",
        attention_anchor_policy: "balanced",
        attention_reaction_style: "off",
        reply_length_preference: "balanced",
        group_talk_value: 0.5,
        private_debounce_semantic_mode: "off",
        private_reply_decision_enabled: false,
        rich_send_orchestrator_enabled: false,
      };
      const hostOptions = {
        edit_tokens: {
          laya_runtime: "tok-lr",
          group_tool_budget: "tok-gtb",
          model_runtime: "tok-mr",
          poke: "tok-poke",
          qq_pre_reply_reaction: "tok-qpr",
          qq_emoji_react: "tok-qer",
        },
        laya_runtime: {
          post_reply_sticker_enabled: false,
          post_reply_sticker_inline_after_text: false,
          post_reply_sticker_placement_mode: "after_text",
          post_reply_sticker_context_borrow_enabled: false,
          post_reply_sticker_aesthetic_gate_enabled: false,
          post_reply_sticker_aesthetic_min_alignment: 0.32,
          post_reply_sticker_min_score: 0.74,
          post_reply_sticker_probability: 0.38,
        },
        group_tool_budget: {
          tool_result_compaction_preset: "off",
          tool_result_compaction_enabled: false,
          tool_result_compaction_min_chars: 3500,
          tool_result_compaction_max_chars: 800,
          group_tool_discovery_enabled: false,
        },
        model_runtime: {
          pre_first_token_steering_enabled: false,
          thinking_empty_reply_continuation_enabled: false,
          background_temperature_locked: false,
          background_streaming_policy: "inherit",
          background_reasoning_policy: "inherit",
          group_vision_thinking_effort: "minimal",
          trim_historical_reasoning: false,
          trim_signed_historical_reasoning: false,
          keep_recent_reasoning_turns: 0,
          tool_result_epoch_min_chars: 24000,
          tool_result_epoch_min_items: 6,
          layered_image_decay_enabled: false,
          layered_image_active_max_edge: 1024,
          async_subagent_research_enabled: false,
          async_subagent_max_concurrent: 2,
          async_subagent_timeout_seconds: 180,
          async_subagent_max_steps: 8,
          group_banter_fast_path_enabled: false,
          group_banter_fast_path_thinking_mode: "low",
          group_banter_fast_path_max_turns: 30,
          kv_history_compaction_group_enabled: false,
          kv_history_compaction_private_enabled: false,
          kv_history_compaction_mode: "warm_llm",
          kv_history_compaction_trigger_ratio: 0.75,
          self_profile_proactive_enabled: false,
          self_profile_allow_avatar: false,
          self_profile_allow_signature: false,
          self_profile_allow_nickname: false,
          self_profile_allow_group_card: false,
          sqlite_low_io: false,
        },
        poke: { super_poke_enabled: false, super_poke_trigger_mode: "probability", tool_max_times: 5, tool_rate_limit_per_min: 12 },
        qq_pre_reply_reaction: { enabled: false, picker_mode: "static", semantics_mode: "processing_ack", clear_after_reply: false },
        qq_emoji_react: { max_per_turn: 3, max_per_message: 3, group_rate_limit_per_min: 20, pacing_min_ms: 220, pacing_max_ms: 450 },
      };
      const configSections = {
        life: { edit_token: "t-life", settings: { enabled: true, sleep_enabled: true, enable_rest_reply_simulation: true, rest_sleep_action: "defer_15m" } },
        "proactive.contact": { edit_token: "t-pro", settings: { enabled: true, compose_protocol: "legacy_json", enable_proactive_burst: false, cross_platform_quiet_seconds: 0, cross_platform_quiet_scope: "linked_only" } },
        "expression.learning": { edit_token: "t-exp", settings: { enabled: true, mmr_diversity_enabled: false, top_level_text_only: false, active_signal_limit: 100, auto_eviction_enabled: false, prereview_mode: "manual" } },
        "conversation.group_participation": { edit_token: "t-gp", settings: { enable_group_interjection: false, enable_group_repeat_follow: false, group_interject_style_preset: "classic", group_interject_dynamic_decay_enabled: false, group_interject_reply_now_threshold: 0.62, group_interject_max_daily: 2, group_interject_min_interval_minutes: 180, group_repeat_interrupt_mode: "multi_line", group_repeat_interrupt_media_strategy: "text_only", group_repeat_decision_engine: "probability", group_repeat_laya_confidence_threshold: 0.6, group_repeat_interrupt_cooldown_minutes: 5, group_lurking_history_enabled: false, group_lurking_persist_max_messages: 700, group_lurking_inject_max_messages: 300, group_lurking_dedupe_host_icl: false, group_vision_caption_mode: "off", group_vision_sticker_policy: "skip", group_vision_coexistence_mode: "auto_yield" } },
        "relationship.affect": { edit_token: "t-aff", settings: { enabled: true, relationship_slow_burn_enabled: false } },
      };
      const semanticData = { edit_token: "t-sem", settings: { enabled: true, slang_enabled: true, slang_learning: true, slang_contrast_filter_enabled: false, slang_statistical_ngrams_enabled: false, slang_auto_context_match_enabled: false } };
      const layaData = { revision: 1, enabled: true, lane_isolation_enabled: true, turn_intent_bundle_enabled: false, followup_confidence_threshold: 45, foreground_max_concurrency: 4 };
      const stateData = { role_edit_token: "t-state", edit_token: "t-state", settings: { enabled: true, calendar_enabled: true, planning_enabled: true, state_projection_style: "structured", planning_density: "sparse" } };

      window.CompanionProduct = {
        hosted: () => true,
        scopeKey: () => "scope-${scopeKind}",
        identity: () => ({ installation_id: "inst-1", operator_id: "op-1", account_id: "acc-1", account_label: "主号" }),
        target: () => ({ scope_kind: "${scopeKind}", participant_id: "u1", target_id: "t1", bot_id: "bot-1", label: "${scopeKind === "group" ? "测试大群" : "测试私聊"}" }),
        selection: () => ({ target_id: "t1", role_id: "role-1", bot_id: "bot-1" }),
        role: () => ({
          role_id: "role-1",
          label: "小伴",
          reply_api: "/api/reply",
          config_api: "/api/config",
          state_api: "/api/state",
          model_api: "/api/model",
        }),
        roleLabel: () => "小伴",
        targetLabel: () => "${scopeKind === "group" ? "测试大群" : "测试私聊"}",
        relative: v => String(v || "").replace(/^\\/+/, ""),
        unwrap: r => (r && r.data !== undefined ? r.data : r),
        request: async (method, endpoint, payload) => {
          const ep = String(endpoint || "");
          if (ep.includes("host-options")) return hostOptions;
          if (ep.includes("/reply")) {
            return {
              settings: { ...replySettings },
              fields: Object.fromEntries(Object.keys(replySettings).map(k => [k, { value: replySettings[k], source: "role" }])),
              edit_token: "t-reply",
              role_edit_token: "t-reply-role",
              window_edit_token: "t-reply-win",
            };
          }
          if (ep.includes("/state")) return stateData;
          if (ep === "semantic" || ep.includes("/semantic")) return semanticData;
          if (ep.includes("/laya")) return layaData;
          if (ep === "config" || ep.includes("/config")) {
            const sec = payload?.sections || "life";
            if (configSections[sec]) return { sections: { [sec]: configSections[sec] } };
            return { sections: configSections };
          }
          return {};
        },
        subscribe: () => () => {},
      };
    </script>
    <script>${expJs}</script>
  </body></html>`;
}

test("Playwright Chromium: zero-flicker in-place patching, red-tier isolation, drawer & reduced-motion, CompanionJumpProtocol v2, and 6-theme WCAG AA contrast", { skip: !chromium }, async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.setContent(buildBrowserHarnessHtml({ scopeKind: "private" }), { waitUntil: "load" });

    // 1. Open dialog & verify 0 innerHTML writes across all interactions + identical DOM identity
    const interactionResult = await page.evaluate(async () => {
      const api = window.CompanionExperiencePresets;
      document.getElementById("heroHost").innerHTML = api.renderCard({ variant: "hero" });
      api.openExperiencePresetDialog("natural_upgraded");
      await new Promise(r => setTimeout(r, 80));

      const dlg = document.querySelector("dialog.qs-exp-dialog");
      const form = dlg.querySelector("form.qs-exp-dialog-form");
      let innerHtmlWrites = 0;
      const desc = Object.getOwnPropertyDescriptor(Element.prototype, "innerHTML");
      for (const el of [dlg, form]) {
        Object.defineProperty(el, "innerHTML", {
          configurable: true,
          get() { return desc.get.call(this); },
          set(v) { innerHtmlWrites += 1; return desc.set.call(this, v); },
        });
      }

      const cardBefore = form.querySelector('[data-exp-card-id="minimal_persona"]');
      const svgBefore = cardBefore.querySelector(".exp-drawer-chevron svg");
      const collapsedCardHeight = cardBefore.getBoundingClientRect().height;
      const initialCardsCount = form.querySelectorAll(".exp-card").length;
      const initialTabsCount = form.querySelectorAll("[data-exp-cat-tab]").length;
      const initialScenePillsCount = form.querySelectorAll("[data-exp-scene-pill]").length;

      // Helper to verify zero red-tier checkboxes checked
      const countCheckedRedItems = () => {
        let checked = 0;
        for (const card of form.querySelectorAll('.exp-card[data-risk-tier="manual"]')) {
          for (const cb of card.querySelectorAll('input[data-exp-item-check]:checked')) checked += 1;
        }
        return checked;
      };
      const redAfterNatural = countCheckedRedItems();

      // Switch scene pills: geek_flagship -> classic_original -> natural_upgraded
      form.querySelector('[data-exp-scene-pill="geek_flagship"]').click();
      const redAfterGeek = countCheckedRedItems();
      form.querySelector('[data-exp-scene-pill="classic_original"]').click();
      const redAfterClassic = countCheckedRedItems();
      form.querySelector('[data-exp-scene-pill="natural_upgraded"]').click();

      // Batch select "all" (全选安全项) must STILL keep 0 red-tier items checked
      form.querySelector('[data-exp-select="all"]').click();
      const redAfterSelectAllSafe = countCheckedRedItems();
      form.querySelector('[data-exp-restore-recommended]').click();

      // Switch all 5 category tabs & status filters
      for (const tab of form.querySelectorAll("[data-exp-cat-tab]")) tab.click();
      form.querySelector('[data-exp-cat-tab="voice_cadence"]').click();
      for (const pill of form.querySelectorAll("[data-exp-status-filter]")) pill.click();
      form.querySelector('[data-exp-status-filter="all"]').click();

      // Expand & collapse a card drawer and measure height delta
      const drawerToggle = cardBefore.querySelector("[data-exp-card-toggle]");
      const drawerEl = cardBefore.querySelector(".exp-card-drawer");
      drawerToggle.click();
      await new Promise(r => setTimeout(r, 280));
      const expandedState = cardBefore.getAttribute("data-expanded");
      const expandedDrawerHeight = drawerEl.getBoundingClientRect().height;
      drawerToggle.click();

      // Verify reduced-motion disables drawer transition
      document.documentElement.dataset.motion = "off";
      const reducedMotionDuration = getComputedStyle(drawerEl).transitionDuration;
      delete document.documentElement.dataset.motion;

      // CompanionJumpProtocol v2: while on voice_cadence + "recommended" filter, jump to red-tier self_profile.allow_avatar in life_proactive
      form.querySelector('[data-exp-status-filter="recommended"]').click();
      const jumpOk = api.focusExperienceField("self_profile.allow_avatar");
      await new Promise(r => setTimeout(r, 60));
      const selfProfileCard = form.querySelector('[data-exp-card-id="self_profile_autonomy"]');
      const activeTabAfterJump = form.querySelector('[data-exp-cat-tab][aria-selected="true"]')?.dataset?.expCatTab;
      const selfProfileExpanded = selfProfileCard?.getAttribute("data-expanded");
      const selfProfileHighlighted = selfProfileCard?.classList.contains("is-search-target") || selfProfileCard?.classList.contains("is-search-focus");
      const avatarRowHighlighted = Boolean(form.querySelector('[data-exp-canonical="self_profile.allow_avatar"]')?.classList.contains("is-search-focus"));

      // Reset to voice_cadence for identity & contrast checks
      form.querySelector('[data-exp-cat-tab="voice_cadence"]').click();
      const cardAfter = form.querySelector('[data-exp-card-id="minimal_persona"]');
      const svgAfter = cardAfter.querySelector(".exp-drawer-chevron svg");

      return {
        innerHtmlWrites,
        sameCard: cardBefore === cardAfter,
        sameSvg: svgBefore === svgAfter,
        initialCardsCount,
        initialTabsCount,
        initialScenePillsCount,
        collapsedCardHeight,
        expandedState,
        expandedDrawerHeight,
        reducedMotionDuration,
        redAfterNatural,
        redAfterGeek,
        redAfterClassic,
        redAfterSelectAllSafe,
        jumpOk,
        activeTabAfterJump,
        selfProfileExpanded,
        selfProfileHighlighted,
        avatarRowHighlighted,
      };
    });

    assert.equal(interactionResult.innerHtmlWrites, 0, "all interactions must patch DOM in-place with 0 innerHTML writes");
    assert.equal(interactionResult.sameCard, true, "card DOM identity must stay intact");
    assert.equal(interactionResult.sameSvg, true, "SVG chevron DOM identity must stay intact");
    assert.equal(interactionResult.initialCardsCount, 50);
    assert.equal(interactionResult.initialTabsCount, 5);
    assert.equal(interactionResult.initialScenePillsCount, 3);
    assert.ok(interactionResult.collapsedCardHeight >= 60 && interactionResult.collapsedCardHeight <= 155,
      `unexpected collapsed card height: ${interactionResult.collapsedCardHeight}`);
    assert.equal(interactionResult.expandedState, "true");
    assert.ok(interactionResult.expandedDrawerHeight > 40, `drawer did not expand: ${interactionResult.expandedDrawerHeight}`);
    assert.equal(interactionResult.reducedMotionDuration, "0s", "data-motion=off must disable drawer transitions");
    assert.equal(interactionResult.redAfterNatural, 0, "natural_upgraded must NEVER check red-tier items");
    assert.equal(interactionResult.redAfterGeek, 0, "geek_flagship must NEVER check red-tier items");
    assert.equal(interactionResult.redAfterClassic, 0, "classic_original must NEVER check red-tier items");
    assert.equal(interactionResult.redAfterSelectAllSafe, 0, "batch select-all-safe must NEVER check red-tier items");
    assert.equal(interactionResult.jumpOk, true, "CompanionJumpProtocol v2 jump must succeed");
    assert.equal(interactionResult.activeTabAfterJump, "life_proactive");
    assert.equal(interactionResult.selfProfileExpanded, "true");
    assert.equal(interactionResult.selfProfileHighlighted, true);
    assert.equal(interactionResult.avatarRowHighlighted, true);

    // 2. All 6 themes WCAG AA contrast audit (>= 4.5:1 for text)
    const contrastReport = await page.evaluate(() => {
      const cv = document.createElement("canvas");
      cv.width = cv.height = 1;
      const c2d = cv.getContext("2d", { willReadFrequently: true });
      const parseRgba = str => {
        const s = String(str || "").trim();
        if (!s || s === "transparent") return [0, 0, 0, 0];
        const mRgb = s.match(/^rgba?\(\s*([\d.]+)\s*[,\s]\s*([\d.]+)\s*[,\s]\s*([\d.]+)(?:\s*[,/]\s*([\d.]+))?\s*\)$/i);
        if (mRgb) return [Number(mRgb[1]), Number(mRgb[2]), Number(mRgb[3]), mRgb[4] === undefined ? 1 : Number(mRgb[4])];
        const mSrgb = s.match(/^color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*\/\s*([\d.]+))?\s*\)$/i);
        if (mSrgb) {
          return [
            Number(mSrgb[1]) * 255,
            Number(mSrgb[2]) * 255,
            Number(mSrgb[3]) * 255,
            mSrgb[4] === undefined ? 1 : Number(mSrgb[4]),
          ];
        }
        c2d.clearRect(0, 0, 1, 1);
        c2d.fillStyle = s;
        c2d.fillRect(0, 0, 1, 1);
        const [r, g, b, a] = c2d.getImageData(0, 0, 1, 1).data;
        return [r, g, b, a / 255];
      };
      const blendOver = (fg, bg) => {
        const a = fg[3];
        return [
          fg[0] * a + bg[0] * (1 - a),
          fg[1] * a + bg[1] * (1 - a),
          fg[2] * a + bg[2] * (1 - a),
          1,
        ];
      };
      const effectiveBg = el => {
        const layers = [];
        let cur = el;
        while (cur && cur.nodeType === 1) {
          const c = parseRgba(getComputedStyle(cur).backgroundColor);
          if (c[3] > 0) layers.push(c);
          if (c[3] >= 0.999) break;
          cur = cur.parentElement;
        }
        let acc = [255, 255, 255, 1];
        for (let i = layers.length - 1; i >= 0; i -= 1) acc = blendOver(layers[i], acc);
        return acc;
      };
      const lum = ([r, g, b]) => {
        const f = v => {
          const s = v / 255;
          return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
        };
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
      };
      const ratio = (c1, c2) => {
        const l1 = lum(c1), l2 = lum(c2);
        return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      };

      const selectors = [
        ".qs-exp-dialog-head h3",
        ".exp-scene-pill.is-active strong",
        ".exp-cat-tab.is-active",
        ".exp-card-title",
        ".exp-card-effect",
        ".exp-card-badge.is-recommended",
        ".exp-card-badge.is-manual",
        ".exp-card-state-pill",
        ".exp-drawer-toggle",
      ];
      const themes = ["dawn", "courtyard", "dusk", "night", "walnut", "contrast"];
      const failures = [];
      const mins = {};
      document.documentElement.classList.add("is-theme-switching");
      for (const theme of themes) {
        document.documentElement.dataset.theme = theme;
        void document.documentElement.offsetWidth;
        let themeMin = 99;
        for (const sel of selectors) {
          const el = document.querySelector(sel);
          if (!el) continue;
          const fg = parseRgba(getComputedStyle(el).color);
          const bg = effectiveBg(el);
          const fgOpaque = fg[3] < 1 ? blendOver(fg, bg) : fg;
          const cr = ratio(fgOpaque, bg);
          if (cr < themeMin) themeMin = cr;
          if (cr < 4.5) failures.push({ theme, sel, cr: Number(cr.toFixed(2)) });
        }
        mins[theme] = Number(themeMin.toFixed(2));
      }
      document.documentElement.classList.remove("is-theme-switching");
      return { mins, failures };
    });

    assert.deepEqual(
      contrastReport.failures,
      [],
      `WCAG AA (<4.5:1) contrast failures: ${JSON.stringify(contrastReport.failures)} (mins=${JSON.stringify(contrastReport.mins)})`,
    );
    for (const [theme, minCr] of Object.entries(contrastReport.mins)) {
      assert.ok(minCr >= 4.5, `${theme} min contrast ${minCr} < 4.5`);
    }
  } finally {
    await browser.close();
  }
});

test("Playwright Chromium: 1440x900, 390x844, and 360x800 zero horizontal overflow, full-width hints/prereqs, and >=44px mobile touch targets", { skip: !chromium }, async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    for (const vp of [
      { name: "desktop-1440", width: 1440, height: 900, mobile: false },
      { name: "mobile-390", width: 390, height: 844, mobile: true },
      { name: "mobile-360", width: 360, height: 800, mobile: true },
    ]) {
      const page = await browser.newPage({ viewport: { width: vp.width, height: vp.height } });
      await page.setContent(buildBrowserHarnessHtml({ scopeKind: "group" }), { waitUntil: "load" });

      const metrics = await page.evaluate(async isMobile => {
        const api = window.CompanionExperiencePresets;
        document.getElementById("heroHost").innerHTML = api.renderCard({ variant: "hero" });
        api.openExperiencePresetDialog("natural_upgraded");
        await new Promise(r => setTimeout(r, 80));

        const dlg = document.querySelector("dialog.qs-exp-dialog");
        const form = dlg.querySelector("form.qs-exp-dialog-form");

        // Expand a card with prereq bar (reply_quote_suite in voice_cadence)
        const quoteCard = form.querySelector('[data-exp-card-id="reply_quote_suite"]');
        quoteCard?.querySelector("[data-exp-card-toggle]")?.click();
        await new Promise(r => setTimeout(r, 260));

        const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
        const dlgOverflow = dlg.scrollWidth - dlg.clientWidth;

        // Measure full-width prereq & hint widths
        const prereqEl = quoteCard?.querySelector(".exp-card-prereq");
        const prereqWidth = prereqEl ? prereqEl.getBoundingClientRect().width : 0;

        // Measure all visible interactive touch targets on mobile
        const smallTargets = [];
        if (isMobile) {
          const targetSelectors = [
            ".qs-exp-dialog-close",
            ".exp-scene-pill",
            ".exp-cat-tab",
            ".exp-status-pill",
            ".exp-switch-wrap",
            ".exp-drawer-toggle",
            ".exp-restore-btn",
            ".qs-exp-scope-opt",
            ".qs-exp-link",
            ".qs-exp-group-toggle",
            ".qs-exp-row-check-label",
            ".qs-exp-dialog-btns .button",
          ];
          for (const sel of targetSelectors) {
            for (const el of dlg.querySelectorAll(sel)) {
              const rect = el.getBoundingClientRect();
              if (rect.width <= 0 || rect.height <= 0) continue;
              if (rect.height < 43.5) {
                smallTargets.push({ sel, text: (el.textContent || el.getAttribute("aria-label") || "").trim().slice(0, 24), h: Number(rect.height.toFixed(1)) });
              }
            }
          }
          // Also check ecosystem jump buttons in category 5
          form.querySelector('[data-exp-cat-tab="ecosystem_shield"]').click();
          const ecoFold = form.querySelector('[data-exp-fold="ecosystem"]');
          if (ecoFold) ecoFold.open = true;
          await new Promise(r => setTimeout(r, 40));
          for (const el of dlg.querySelectorAll(".qs-exp-eco-jump")) {
            const rect = el.getBoundingClientRect();
            if (rect.width > 0 && rect.height > 0 && rect.height < 43.5) {
              smallTargets.push({ sel: ".qs-exp-eco-jump", text: el.textContent.trim().slice(0, 24), h: Number(rect.height.toFixed(1)) });
            }
          }
        }
        return { docOverflow, dlgOverflow, prereqWidth, smallTargets };
      }, vp.mobile);

      assert.ok(metrics.docOverflow <= 0, `${vp.name}: document horizontal overflow ${metrics.docOverflow}px`);
      assert.ok(metrics.dlgOverflow <= 1, `${vp.name}: dialog horizontal overflow ${metrics.dlgOverflow}px`);
      if (metrics.prereqWidth > 0) {
        const minPrereqW = vp.mobile ? 220 : 480;
        assert.ok(metrics.prereqWidth >= minPrereqW, `${vp.name}: prereq bar collapsed to ${metrics.prereqWidth}px (<${minPrereqW}px)`);
      }
      assert.deepEqual(
        metrics.smallTargets,
        [],
        `${vp.name}: touch targets < 44px: ${JSON.stringify(metrics.smallTargets.slice(0, 8))}`,
      );
      await page.close();
    }
  } finally {
    await browser.close();
  }
});

test("Global search cold & warm closure: v7.7.0 + newly added features + dedup & routing fixes recall accurately with 0 duplicates", () => {
  const windowObj = {
    document: {
      hidden: false,
      readyState: "complete",
      head: { appendChild() {} },
      body: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} }, appendChild() {} },
      documentElement: { dataset: {} },
      addEventListener() {},
      removeEventListener() {},
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: () => null,
    },
    location: { hash: "", pathname: "/", search: "" },
    history: { replaceState() {}, pushState() {} },
    addEventListener() {},
    removeEventListener() {},
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionWorkbench: { escapeHTML: s => String(s ?? "") },
    CompanionProduct: {
      scopeKey: () => "test",
      target: () => ({ scope_kind: "private", target_id: "t1" }),
      role: () => ({ role_id: "r1" }),
      request: async () => ({}),
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document: windowObj.document,
    globalThis: windowObj,
    console,
    setTimeout,
    clearTimeout,
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    URLSearchParams,
    Map, Set, WeakMap, WeakSet, RegExp, Intl, Math, Date, JSON, Object, Array, Number, String, Boolean, Promise,
  });
  windowObj.window = windowObj;

  for (const file of [
    "search-catalog.generated.js",
    "search-engine.js",
    "config-tiers.js",
    "workbench-page.js",
    "config-editor.js",
    "reply-page.js",
    "models-page.js",
    "laya-control-center.js",
    "self-relationship.js",
    "experience-presets.js",
  ]) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }

  const reg = windowObj.CompanionSearchRegistry;
  assert.equal(reg.getCatalogSource(), "static", "cold-start static search catalog must load synchronously");
  const allSettings = [
    ...reg.collectSettings(),
    ...(windowObj.CompanionReplyPage?.searchEntries?.() || []),
    ...(windowObj.CompanionConfigEditors?.searchEntries?.() || []),
  ];

  // Verify zero duplicate (group, section, field) entries across all registered settings
  const seen = new Set();
  for (const entry of reg.collectSettings()) {
    const k = `${entry.group}|${entry.section}|${entry.field}`;
    assert.equal(seen.has(k), false, `duplicate search entry: ${k}`);
    seen.add(k);
  }

  // Verify pluginConfigCanonicalOwner fixes
  assert.deepEqual(
    { ...reg.pluginConfigCanonicalOwner("trim_historical_reasoning") },
    { group: "host.reasoning_trim", field: "trim_historical_reasoning" },
  );
  assert.deepEqual(
    { ...reg.pluginConfigCanonicalOwner("private_debounce_semantic.model_dir") },
    { group: "models.surface", field: "laya.local_onnx_model_dir" },
  );
  assert.deepEqual(
    { ...reg.pluginConfigCanonicalOwner("private_debounce_semantic.threshold") },
    { group: "decision.laya", field: "private_debounce_semantic.threshold" },
  );

  // Verify v7.7.0 + newly added entries exist in cold-start search catalog
  const fields = new Set(allSettings.map(e => e.field));
  for (const required of [
    "allow_short_lead_bubble",
    "strip_trailing_bubble_period",
    "runtime.post_reply_sticker_inline_after_text",
    "self_profile.proactive_enabled",
    "self_profile.allow_avatar",
    "relationship_slow_burn_enabled",
    "prereview_mode",
    "runtime.tool_result_epoch_min_chars",
    "storage.sqlite_low_io",
    "ysm_studio",
    "proactive_vitality_panel",
    "huawei_health_sync",
  ]) {
    assert.ok(
      fields.has(required) || allSettings.some(e => e.path === required || e.dottedKey === required || `${e.group}.${e.field}` === required),
      `cold-start search missing required entry: ${required}`,
    );
  }

  // Verify diary_backfill_max_days routes to #lifeConfigWorkspace and qzone lookback routes to #qzoneConfigWorkspace
  const diaryEntry = allSettings.find(e => e.field === "runtime.diary_backfill_max_days");
  assert.equal(diaryEntry?.location?.root, "#lifeConfigWorkspace");
  const qzoneEntry = allSettings.find(e => e.field === "runtime.qzone_life_publish_diary_lookback_days");
  assert.equal(qzoneEntry?.location?.root, "#qzoneConfigWorkspace");
  const lowIoEntry = allSettings.find(e => e.field === "storage.sqlite_low_io");
  assert.equal(lowIoEntry?.location?.root, "#storageWorkspace");
  assert.match(String(lowIoEntry?.location?.selector || ""), /data-storage-low-io-toggle/);
  const storagePageSrc = readPage("storage-page.js");
  assert.match(storagePageSrc, /data-storage-low-io-toggle/);
  assert.match(storagePageSrc, /data-search-key="storage\.sqlite_low_io"/);

  // Verify every layaHubAnchor in CAPABILITY_CARDS has a direct #layaControlCenter search entry
  const layaEntries = allSettings.filter(e => e.location?.root === "#layaControlCenter");
  const cardsWithLaya = windowObj.CompanionExperiencePresets.CAPABILITY_CARDS.filter(c => c.layaHubAnchor);
  assert.ok(cardsWithLaya.length >= 13);
  for (const card of cardsWithLaya) {
    const anchor = card.layaHubAnchor;
    const hit = layaEntries.find(e => e.field === anchor || (e.aliases || []).includes(anchor) || (e.schemaPaths || []).includes(anchor));
    assert.ok(hit, `layaHubAnchor ${card.cardId} (${anchor}) must have a #layaControlCenter entry`);
  }
  // Verify app.js honors preferRoot in searchResultForPath / openPath
  const appJsSrc = readPage("app.js");
  assert.match(appJsSrc, /function searchResultForPath\(path,options=\{\}\)/);
  assert.match(appJsSrc, /preferRoot/);
});

test("Playwright Chromium: bidirectional 3-scene-pill switching, classic card switch toggle, all 15 red-tier cards manually toggleable, and accurate card status/filter classification", { skip: !chromium }, async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.setContent(buildBrowserHarnessHtml({ scopeKind: "private" }), { waitUntil: "load" });

    // Scenario A: Start from classic_original -> switch to natural_upgraded -> geek_flagship -> classic_original
    // with prompt_minimal_persona_mode=true already enabled so classic proposes downgrade!
    const res = await page.evaluate(async () => {
      replySettings.prompt_minimal_persona_mode = true;
      const api = window.CompanionExperiencePresets;
      api.openExperiencePresetDialog("classic_original");
      await new Promise(r => setTimeout(r, 80));

      const dlg = document.querySelector("dialog.qs-exp-dialog");
      const form = dlg.querySelector("form.qs-exp-dialog-form");
      let innerHtmlWrites = 0;
      const desc = Object.getOwnPropertyDescriptor(Element.prototype, "innerHTML");
      for (const el of [dlg, form]) {
        Object.defineProperty(el, "innerHTML", {
          configurable: true,
          get() { return desc.get.call(this); },
          set(v) { innerHtmlWrites += 1; return desc.set.call(this, v); },
        });
      }

      // 1. In classic_original, buffered / off / legacy_json defaults must not falsely show "已开启",
      //    and allMatched / tierSummary / inapplicable counts are accurate
      const streamStateClassic = form.querySelector('[data-exp-card-id="streaming_cadence"] [data-exp-card-state]')?.textContent?.trim();
      const streamSwClassic = form.querySelector('[data-exp-card-switch="streaming_cadence"]')?.checked;
      const driftStateClassic = form.querySelector('[data-exp-card-id="attention_drift_axes"] [data-exp-card-state]')?.textContent?.trim();
      const driftSwClassic = form.querySelector('[data-exp-card-switch="attention_drift_axes"]')?.checked;
      const composeStateClassic = form.querySelector('[data-exp-card-id="proactive_compose_v2"] [data-exp-card-state]')?.textContent?.trim();
      const composeSwClassic = form.querySelector('[data-exp-card-switch="proactive_compose_v2"]')?.checked;
      const planStateClassic = form.querySelector('[data-exp-card-id="daily_planning_density"] [data-exp-card-state]')?.textContent?.trim();
      const tierSummaryClassic = form.querySelector('[data-exp-tier-summary]')?.textContent?.trim();
      const statsTextClassic = form.querySelector('[data-exp-stats]')?.textContent?.trim();

      // 2. In classic_original, minimal_persona (cur=true, classic=false) supports bidirectional card switch toggling
      const minCard = form.querySelector('[data-exp-card-id="minimal_persona"]');
      const minSw = minCard.querySelector('[data-exp-card-switch="minimal_persona"]');
      const minCb = minCard.querySelector('[data-exp-item-check="conversation.presentation:prompt_minimal_persona_mode"]');
      const minStateEl = minCard.querySelector('[data-exp-card-state]');
      const minBefore = { sw: minSw.checked, cb: minCb.checked, state: minStateEl.textContent.trim() };
      minSw.click();
      const minAfterFirst = { sw: minSw.checked, cb: minCb.checked, state: minStateEl.textContent.trim() };
      minSw.click();
      const minAfterSecond = { sw: minSw.checked, cb: minCb.checked, state: minStateEl.textContent.trim() };

      // 3. Switching classic -> natural_upgraded populates all 50 cards, updates tierSummary/allMatched/groupTags in-place!
      form.querySelector('[data-exp-scene-pill="natural_upgraded"]').click();
      const selfProfRowsAfterClassicToNat = form.querySelectorAll('[data-exp-card-id="self_profile_autonomy"] [data-exp-row]').length;
      const jumpAfterClassicToNat = api.focusExperienceField("self_profile.allow_avatar");
      const allMatchedHiddenInNat = Boolean(form.querySelector('[data-exp-all-matched]')?.hidden);
      const tierSummaryNat = form.querySelector('[data-exp-tier-summary]')?.textContent?.trim();
      const visibleGroupToggleCountNat = [...form.querySelectorAll('[data-exp-group-tags]')].filter(el => !el.hidden).length;

      // 3b. daily_planning_density ("sparse" -> "balanced") & reply_length_pref ("balanced") card switches never stick OFF
      form.querySelector('[data-exp-cat-tab="life_proactive"]').click();
      const planCard = form.querySelector('[data-exp-card-id="daily_planning_density"]');
      const planSw = planCard.querySelector('[data-exp-card-switch="daily_planning_density"]');
      const planBeforeClick = planSw.checked;
      planSw.click();
      const planAfterUnselect = planSw.checked;
      planSw.click();
      const planAfterReselect = planSw.checked;

      // 3c. Mixed recommended card whose primary is already matched disables main switch (no bounce on sub-item diff)
      form.querySelector('[data-exp-cat-tab="perf_engine"]').click();
      const layaSwDisabledWhenPrimaryMatched = form.querySelector('[data-exp-card-switch="laya_lanes_and_storage"]')?.disabled;

      // 4. trim_signed_reasoning & kv_compaction_private + all manual cards are enabled for manual toggle
      // while 0% auto-checked!
      const trimCard = form.querySelector('[data-exp-card-id="trim_signed_reasoning"]');
      const trimSw = trimCard.querySelector('[data-exp-card-switch="trim_signed_reasoning"]');
      const trimCb = trimCard.querySelector('[data-exp-item-check="host.model_runtime:trim_signed_historical_reasoning"]');
      const trimInitial = { disabled: trimSw.disabled, checked: trimSw.checked, cbHidden: trimCb.hidden, cbDisabled: trimCb.disabled };
      trimSw.click();
      const trimAfterManualOn = { checked: trimSw.checked, cbChecked: trimCb.checked };
      trimSw.click(); // reset back off

      const kvPrivCard = form.querySelector('[data-exp-card-id="kv_compaction_private"]');
      const kvPrivSw = kvPrivCard.querySelector('[data-exp-card-switch="kv_compaction_private"]');
      const kvPrivCb = kvPrivCard.querySelector('[data-exp-item-check="host.model_runtime:kv_history_compaction_private_enabled"]');
      const kvPrivInitial = { disabled: kvPrivSw.disabled, checked: kvPrivSw.checked, cbHidden: kvPrivCb.hidden, cbDisabled: kvPrivCb.disabled };
      kvPrivSw.click();
      const kvPrivAfterManualOn = { checked: kvPrivSw.checked, cbChecked: kvPrivCb.checked };
      kvPrivSw.click();

      // 5. background_temp_and_stream shows "未开启" (not "已开启") when locked=false & subfields=inherit
      const bgTempState = form.querySelector('[data-exp-card-id="background_temp_and_stream"] [data-exp-card-state]')?.textContent?.trim();

      // 6. Mixed recommended card laya_lanes_and_storage (contains manual storage.sqlite_low_io)
      // stays visible under "recommended" filter and NOT marked is-manual!
      const layaCard = form.querySelector('[data-exp-card-id="laya_lanes_and_storage"]');
      const layaHasManualClass = layaCard.classList.contains("is-manual");
      form.querySelector('[data-exp-status-filter="recommended"]').click();
      const layaVisibleUnderRecommended = !layaCard.hidden;
      form.querySelector('[data-exp-status-filter="manual"]').click();
      const layaHiddenUnderManual = layaCard.hidden;
      form.querySelector('[data-exp-status-filter="all"]').click();

      // 7. Reverse switch natural_upgraded -> classic_original restores minimal_persona (alreadyOn in natural)
      // MUST regain visible enabled checkbox & visible "只用这项" button in classic!
      form.querySelector('[data-exp-cat-tab="voice_cadence"]').click();
      const minCbInNaturalHidden = minCb.hidden;
      form.querySelector('[data-exp-scene-pill="classic_original"]').click();
      const minOnlyBtn = minCard.querySelector('[data-exp-only="conversation.presentation:prompt_minimal_persona_mode"]');
      const minInClassicAfterSwitch = {
        cbHidden: minCb.hidden,
        cbDisabled: minCb.disabled,
        cbChecked: minCb.checked,
        onlyHidden: minOnlyBtn.hidden,
      };

      // 8. Laya control center jump passes preferRoot="#layaControlCenter" and falls back to nav hash when openPath returns false
      const layaJumpCalls = [];
      window.CompanionSettings = {
        async openPath(target, opts) {
          layaJumpCalls.push({ target, opts });
          return false;
        },
      };
      const layaJumpBtn = form.querySelector('[data-exp-card-id="laya_lanes_and_storage"] [data-exp-laya-anchor]');
      layaJumpBtn.click();
      await new Promise(r => setTimeout(r, 30));
      const hashAfterFallback = window.location.hash;

      return {
        innerHtmlWrites,
        streamStateClassic,
        streamSwClassic,
        driftStateClassic,
        driftSwClassic,
        composeStateClassic,
        composeSwClassic,
        planStateClassic,
        tierSummaryClassic,
        statsTextClassic,
        minBefore,
        minAfterFirst,
        minAfterSecond,
        selfProfRowsAfterClassicToNat,
        jumpAfterClassicToNat,
        allMatchedHiddenInNat,
        tierSummaryNat,
        visibleGroupToggleCountNat,
        planBeforeClick,
        planAfterUnselect,
        planAfterReselect,
        layaSwDisabledWhenPrimaryMatched,
        trimInitial,
        trimAfterManualOn,
        kvPrivInitial,
        kvPrivAfterManualOn,
        bgTempState,
        layaHasManualClass,
        layaVisibleUnderRecommended,
        layaHiddenUnderManual,
        minCbInNaturalHidden,
        minInClassicAfterSwitch,
        layaJumpCalls,
        hashAfterFallback,
      };
    });

    assert.equal(res.innerHtmlWrites, 0, "bidirectional pill switching must perform 0 innerHTML writes");
    assert.equal(res.streamStateClassic, "未开启");
    assert.equal(res.streamSwClassic, false);
    assert.equal(res.driftStateClassic, "未开启");
    assert.equal(res.driftSwClassic, false);
    assert.equal(res.composeStateClassic, "未开启");
    assert.equal(res.composeSwClassic, false);
    assert.equal(res.planStateClassic, "未开启");
    assert.match(res.tierSummaryClassic, /^可恢复经典项/);
    assert.ok(!/^共 137 项/.test(res.statsTextClassic), `classic stats must exclude inapplicable rows: ${res.statsTextClassic}`);

    assert.deepEqual(res.minBefore, { sw: false, cb: true, state: "待保存 1 项" });
    assert.deepEqual(res.minAfterFirst, { sw: true, cb: false, state: "已开启" });
    assert.deepEqual(res.minAfterSecond, { sw: false, cb: true, state: "待保存 1 项" });

    assert.equal(res.selfProfRowsAfterClassicToNat, 5, "classic->natural must expose all 5 self_profile rows");
    assert.equal(res.jumpAfterClassicToNat, true, "focusExperienceField must succeed after classic->natural");
    assert.equal(res.allMatchedHiddenInNat, true, "allMatched banner must hide after classic->natural");
    assert.match(res.tierSummaryNat, /推荐升级项 .* · 可选进阶体验/);
    assert.ok(res.visibleGroupToggleCountNat >= 3, `category group toggles must restore after classic->natural (got ${res.visibleGroupToggleCountNat})`);
    assert.equal(res.planBeforeClick, true, "daily_planning_density selected for balanced must visually show checked");
    assert.equal(res.planAfterUnselect, false, "daily_planning_density uncheck must toggle off");
    assert.equal(res.planAfterReselect, true, "daily_planning_density recheck must toggle back on");
    assert.equal(res.layaSwDisabledWhenPrimaryMatched, true, "already-matched primary disables main card switch so it never bounces");
    assert.deepEqual(res.layaJumpCalls, [{ target: "turn_intent_bundle_enabled", opts: { preferRoot: "#layaControlCenter" } }]);
    assert.equal(res.hashAfterFallback, "#manage/decision/laya");

    assert.deepEqual(res.trimInitial, { disabled: false, checked: false, cbHidden: false, cbDisabled: false });
    assert.deepEqual(res.trimAfterManualOn, { checked: true, cbChecked: true });
    assert.deepEqual(res.kvPrivInitial, { disabled: false, checked: false, cbHidden: false, cbDisabled: false });
    assert.deepEqual(res.kvPrivAfterManualOn, { checked: true, cbChecked: true });

    assert.equal(res.bgTempState, "未开启", "background_temp_and_stream must not falsely show 已开启");
    assert.equal(res.layaHasManualClass, false, "mixed recommended card must not carry is-manual class");
    assert.equal(res.layaVisibleUnderRecommended, true, "laya_lanes_and_storage must stay visible under recommended filter");
    assert.equal(res.layaHiddenUnderManual, true, "laya_lanes_and_storage must not be misclassified under manual filter");

    assert.equal(res.minCbInNaturalHidden, true, "already-matched row hides checkbox in natural");
    assert.deepEqual(res.minInClassicAfterSwitch, {
      cbHidden: false,
      cbDisabled: false,
      cbChecked: true,
      onlyHidden: false,
    });
  } finally {
    await browser.close();
  }
});
