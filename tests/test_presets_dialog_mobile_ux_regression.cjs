"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");

test("Static CSS contracts: scroll-lock without body overflow:hidden, single scroll body at max-height<=520px, zero hardcoded colors, and sibling dialog touch parity", () => {
  const stylesCss = stripComments(readPage("styles.css"));
  assert.match(stylesCss, /html:has\(dialog\[open\]\)\{overflow:hidden;overscroll-behavior:none\}/);
  assert.match(stylesCss, /body:has\(dialog\[open\]\)\{overscroll-behavior:none;touch-action:none\}/);
  assert.match(stylesCss, /dialog::backdrop\{touch-action:none;overscroll-behavior:none\}/);
  assert.doesNotMatch(stylesCss, /body:has\(dialog\[open\]\)\s*\{[^}]*overflow\s*:\s*hidden/);

  const expCss = stripComments(readPage("experience-presets.css"));
  const hardcoded = expCss.match(/#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\s*\(/g) || [];
  assert.deepEqual(hardcoded, [], `experience-presets.css must have 0 hardcoded colors, got: ${hardcoded}`);
  assert.doesNotMatch(expCss, /transition\s*:\s*all\b/i);
  // max-height: 520px must NEVER flip scrolling container from .qs-exp-dialog-body to .qs-exp-dialog-form
  const maxHBlock = expCss.match(/@media\s*\(max-height:\s*520px\)\s*\{([\s\S]*?)\n\}/)?.[1] || "";
  assert.doesNotMatch(maxHBlock, /\.qs-exp-dialog-form\s*\{[^}]*overflow-y\s*:\s*auto/);
  assert.doesNotMatch(maxHBlock, /\.qs-exp-dialog-body\s*\{[^}]*overflow\s*:\s*visible/);
  assert.match(maxHBlock, /\.qs-exp-dialog\s+\.qs-exp-dialog-head/);
  assert.match(maxHBlock, /\.qs-exp-dialog\s+\.qs-exp-diff-meta/);
  assert.match(maxHBlock, /\.qs-exp-dialog\s+\.exp-outside-bar/);
  // Hide native WebKit search cancel button so search input renders only the single custom clear icon
  assert.match(expCss, /\.qs-exp-picker\s+input\[type="search"\]::-webkit-search-cancel-button\{[^}]*display:none/);
  // Close button covered in unified mobile/touch breakpoint
  assert.match(expCss, /@media\s*\(max-width:\s*860px\)\s*,\s*\(pointer:\s*coarse\)[\s\S]*?\.qs-exp-dialog-close\{\s*width:44px;\s*height:44px;/);

  // Sibling dialogs parity: <=860px / coarse pointer lifts fixed height caps + >=44px close & actions + backdrop touch-action
  for (const [file, closeSel] of [
    ["config-tiers-preset-diff.css", ".preset-diff-close"],
    ["brand-icon.css", ".brand-icon-close"],
    ["entity-picker.css", ".ep-close"],
    ["confirmation-dialog.css", ".confirmation-actions .button"],
    ["product-page.css", ".reading-source-dialog"],
    ["room-animation.css", "dialog.cottage-ysm"],
    ["laya-control-center.css", ".laya-hub-icon-close"],
    ["output-page.css", ".output-reader-close"],
    ["self-page.css", ".role-profile-draft-dialog"],
  ]) {
    const css = stripComments(readPage(file));
    assert.match(css, /@media\s*\(max-width:\s*860px\)\s*,\s*\(pointer:\s*coarse\)/, `${file} must align mobile/touch breakpoint to 860px / pointer:coarse`);
    assert.ok(css.includes(closeSel), `${file} must include ${closeSel}`);
    assert.doesNotMatch(css, /transition\s*:\s*all\b/i, `${file} must not use transition: all`);
  }
  const wsTheme = stripComments(readPage("workspace-theme.css"));
  assert.match(wsTheme, /:root\[data-theme\]:has\(dialog\[open\]\)\s+body\{overscroll-behavior:none;touch-action:none\}/);
  assert.match(wsTheme, /:root\[data-theme\]\s+dialog::backdrop\{touch-action:none;overscroll-behavior:none\}/);
});

function buildDialogHarnessHtml({ scopeKind = "private", withCep = true, replyOverrides = null, hostOverrides = null } = {}) {
  const tokensCss = readPage("tokens.css");
  const stylesCss = readPage("styles.css");
  const expCss = readPage("experience-presets.css");
  const cepCss = readPage("cep-slot-renderer.css");
  const presetDiffCss = readPage("config-tiers-preset-diff.css");
  const brandIconCss = readPage("brand-icon.css");
  const epCss = readPage("entity-picker.css");
  const confirmCss = readPage("confirmation-dialog.css");
  const productCss = readPage("product-page.css");
  const roomAnimCss = readPage("room-animation.css");
  const layaCss = readPage("laya-control-center.css");
  const outputCss = readPage("output-page.css");
  const cepJs = readPage("cep-slot-renderer.js");
  const expJs = readPage("experience-presets.js");

  return `<!doctype html><html lang="zh-CN" data-theme="courtyard"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>${tokensCss}\n${stylesCss}\n${expCss}\n${cepCss}\n${presetDiffCss}\n${brandIconCss}\n${epCss}\n${confirmCss}\n${productCss}\n${roomAnimCss}\n${layaCss}\n${outputCss}
      *{box-sizing:border-box}
      body{margin:0;padding:16px;background:var(--t-canvas);color:var(--t-text);font-family:system-ui,-apple-system,sans-serif;}
      .button{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:1px solid var(--t-line-firm);border-radius:var(--r-sm);background:var(--t-surface);color:var(--t-text-strong);font:inherit;font-size:var(--fs-tiny);font-weight:600;padding:8px 14px;cursor:pointer;}
      .button.primary{border-color:var(--t-accent);background:var(--t-accent);color:var(--t-on-accent,var(--t-surface-raised));}
      .bg-filler{height:2400px;padding:16px;background:var(--t-surface-soft);border-radius:var(--r-md);}
    </style>
  </head><body>
    <div id="heroHost"></div>
    <div class="bg-filler">背景占位内容（验证弹窗打开后滚动锁死不穿透）</div>
    <script>
      window.__postCalls = [];
      // Default state where geek_flagship proposes exactly 4 safe differences while red-tier self_profile stays OFF
      const replySettings = {
        prompt_minimal_persona_mode: true,
        first_person_thinking_monologue_enabled: true,
        allow_short_lead_bubble: true,
        strip_trailing_bubble_comma: true,
        strip_trailing_bubble_period: false,
        strip_action_brackets_enabled: true,
        part_gap_mode: "fixed",
        part_gap_ms: 0,
        streaming_mode: "incremental",
        group_debounce_preset: "smart_natural",
        group_air_guard_enabled: true,
        group_air_guard_mode: "hard_debt",
        reply_quote_enabled: true,
        reply_quote_group_enabled: true,
        reply_quote_policy: "probabilistic",
        group_auto_quote_policy: "smart_pushed",
        group_zone_c_temporal_elision_enabled: true,
        group_laya_peer_framing_enabled: true,
        group_eavesdrop_non_recipient_framing_enabled: true,
        group_voluntary_silence_enabled: false,
        group_post_gen_freshness_gate_enabled: true,
        inflight_same_sender_burst_merge_enabled: true,
        same_target_antirepeat_enabled: true,
        passive_cadence_enabled: true,
        passive_cadence_opener_diversity_enabled: true,
        attention_drift_level: "subtle",
        attention_anchor_policy: "balanced",
        attention_reaction_style: "natural",
        reply_length_preference: "balanced",
        group_talk_value: 0.3,
        private_debounce_semantic_mode: "off",
        private_reply_decision_enabled: false,
        rich_send_orchestrator_enabled: false,
        ...(${JSON.stringify(replyOverrides || {})}),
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
          tool_result_compaction_preset: "conservative_lossless",
          tool_result_compaction_enabled: true,
          tool_result_compaction_min_chars: 3500,
          tool_result_compaction_max_chars: 800,
          group_tool_discovery_enabled: true,
          ...(${JSON.stringify((hostOverrides && hostOverrides.group_tool_budget) || {})}),
        },
        model_runtime: {
          pre_first_token_steering_enabled: true,
          thinking_empty_reply_continuation_enabled: true,
          background_temperature_locked: false,
          background_streaming_policy: "inherit",
          background_reasoning_policy: "inherit",
          group_vision_thinking_effort: "minimal",
          trim_historical_reasoning: true,
          trim_signed_historical_reasoning: false,
          keep_recent_reasoning_turns: 0,
          tool_result_epoch_min_chars: 24000,
          tool_result_epoch_min_items: 6,
          layered_image_decay_enabled: false,
          layered_image_active_max_edge: 1024,
          // 1 of 4 geek defaults:
          async_subagent_research_enabled: false,
          async_subagent_max_concurrent: 2,
          async_subagent_timeout_seconds: 180,
          async_subagent_max_steps: 8,
          group_banter_fast_path_enabled: true,
          group_banter_fast_path_thinking_mode: "low",
          group_banter_fast_path_max_turns: 30,
          // 2 of 4 geek defaults:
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
        poke: { super_poke_enabled: false, super_poke_trigger_mode: "laya_semantic", tool_max_times: 0, tool_rate_limit_per_min: 12 },
        qq_pre_reply_reaction: { enabled: false, picker_mode: "static", semantics_mode: "processing_ack", clear_after_reply: false },
        qq_emoji_react: { max_per_turn: 0, max_per_message: 0, group_rate_limit_per_min: 20, pacing_min_ms: 220, pacing_max_ms: 450 },
      };
      const configSections = {
        life: { edit_token: "t-life", settings: { enabled: true, sleep_enabled: true, enable_rest_reply_simulation: true, rest_sleep_action: "hold_until_wake" } },
        "proactive.contact": { edit_token: "t-pro", settings: { enabled: true, compose_protocol: "reactive_continuation_v2", enable_proactive_burst: false, cross_platform_quiet_seconds: 1800, cross_platform_quiet_scope: "linked_only" } },
        "expression.learning": { edit_token: "t-exp", settings: { enabled: true, mmr_diversity_enabled: true, top_level_text_only: true, active_signal_limit: 200, auto_eviction_enabled: true, prereview_mode: "manual" } },
        "conversation.group_participation": {
          edit_token: "t-gp",
          settings: {
            enable_group_interjection: false, enable_group_repeat_follow: false,
            group_interject_style_preset: "classic", group_interject_dynamic_decay_enabled: false,
            group_interject_reply_now_threshold: 0.62, group_interject_max_daily: 6, group_interject_min_interval_minutes: 45,
            group_repeat_interrupt_mode: "multi_line", group_repeat_interrupt_media_strategy: "text_only",
            group_repeat_decision_engine: "probability", group_repeat_laya_confidence_threshold: 0.6,
            group_repeat_interrupt_cooldown_minutes: 5,
            // 3 & 4 of 4 geek defaults:
            group_lurking_history_enabled: false,
            group_lurking_persist_max_messages: 700, group_lurking_inject_max_messages: 300, group_lurking_dedupe_host_icl: false,
            group_vision_caption_mode: "off", group_vision_sticker_policy: "dedup_once", group_vision_coexistence_mode: "auto_yield",
          },
        },
        "relationship.affect": { edit_token: "t-aff", settings: { enabled: true, relationship_slow_burn_enabled: false } },
      };
      const semanticData = { edit_token: "t-sem", settings: { enabled: true, slang_enabled: true, slang_learning: true, slang_contrast_filter_enabled: true, slang_statistical_ngrams_enabled: true, slang_auto_context_match_enabled: true } };
      const layaData = { revision: 1, enabled: true, lane_isolation_enabled: true, turn_intent_bundle_enabled: true, followup_confidence_threshold: 45, foreground_max_concurrency: 8 };
      const stateData = { role_edit_token: "t-state", edit_token: "t-state", settings: { enabled: true, calendar_enabled: true, planning_enabled: true, state_projection_style: "embodied_prose", planning_density: "balanced" } };

      const bridge = {
        async apiGet(route) {
          if (route === "cep/contributions") {
            return {
              status: "ok",
              data: {
                contributions: ${withCep ? `[{
                  contribution_id: "ext_asmr:smart_upgrade:ambient",
                  schema_version: "cep.contribution.v2.5",
                  extension_id: "ext_asmr",
                  display_name: "陪伴ASMR",
                  slot: "smart_upgrade",
                  section_id: "ambient",
                  title: "陪伴ASMR · 轻声氛围增强",
                  description: "根据夜晚情绪自动混入柔和环境白噪音。",
                  version: "1.2.0",
                  icon: "sparkles",
                  fields: [{ key: "ambient_auto_mix", label: "夜晚自动混音", type: "bool", default: true }],
                  values: { ambient_auto_mix: true },
                }]` : "[]"},
              },
            };
          }
          return { status: "ok", data: {} };
        },
        async apiPost() { return { status: "ok", data: {} }; },
      };

      window.CompanionProduct = {
        hosted: () => true,
        bridgeNow: () => bridge,
        scopeKey: () => "scope-${scopeKind}",
        identity: () => ({ installation_id: "inst-1", operator_id: "op-1", account_id: "acc-1", account_label: "主账号" }),
        target: () => ({ scope_kind: "${scopeKind}", participant_id: "u1", target_id: "t1", bot_id: "bot-1", label: "${scopeKind === "group" ? "示例大群" : "示例私聊"}" }),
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
        targetLabel: () => "${scopeKind === "group" ? "示例大群" : "示例私聊"}",
        relative: v => String(v || "").replace(/^\\/+/, ""),
        unwrap: r => (r && r.data !== undefined ? r.data : r),
        request: async (method, endpoint, payload) => {
          const ep = String(endpoint || "");
          if (method === "POST") {
            window.__postCalls.push({ ep, payload });
            return { ok: true, saved: true, edit_token: "next-tok", role_edit_token: "next-tok", revision: 2 };
          }
          if (ep.includes("cep/contributions")) return (await bridge.apiGet("cep/contributions")).data;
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
    <script>${cepJs}</script>
    <script>${expJs}</script>
  </body></html>`;
}

test("Playwright Chromium 740x1500 touch (coarse): all 10 mobile/search/card/footer bugs fixed with 0 innerHTML writes", { skip: !chromium }, async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({
      viewport: { width: 740, height: 1500 },
      hasTouch: true,
      isMobile: true,
    });
    const page = await context.newPage();
    await page.setContent(buildDialogHarnessHtml({ scopeKind: "private", withCep: true }), { waitUntil: "load" });

    // Scroll background page before opening dialog to verify scroll lock
    await page.evaluate(() => window.scrollTo(0, 360));
    await page.waitForTimeout(50);

    const openMetrics = await page.evaluate(async () => {
      window.CompanionExperiencePresets.openExperiencePresetDialog("geek_flagship");
      await new Promise(r => setTimeout(r, 180));
      const dlg = document.querySelector("dialog.qs-exp-dialog");
      const form = dlg.querySelector("form.qs-exp-dialog-form");
      const head = form.querySelector(".qs-exp-dialog-head");
      const toolbar = form.querySelector(".qs-exp-dialog-toolbar");
      const body = form.querySelector(".qs-exp-dialog-body");
      const closeBtn = form.querySelector(".qs-exp-dialog-close");
      const restoreBtn = form.querySelector(".exp-restore-btn");
      const scenePills = [...form.querySelectorAll(".exp-scene-pill")];
      const firstCard = form.querySelector(".exp-card:not([hidden])");
      const firstCardFace = firstCard.querySelector(".exp-card-face");

      const dlgRect = dlg.getBoundingClientRect();
      const headRect = head.getBoundingClientRect();
      const toolbarRect = toolbar.getBoundingClientRect();
      const bodyRect = body.getBoundingClientRect();
      const closeRect = closeBtn.getBoundingClientRect();
      const restoreRect = restoreBtn.getBoundingClientRect();
      const firstCardRect = firstCard.getBoundingClientRect();
      const sceneTops = scenePills.map(p => Math.round(p.getBoundingClientRect().top));

      // Scroll body down by 350px and verify fixed toolbar stays pinned & unclipped
      body.scrollTop = 350;
      const toolbarAfterScroll = toolbar.getBoundingClientRect();
      const metaAfterScroll = form.querySelector(".qs-exp-diff-meta").getBoundingClientRect();

      return {
        dlgHeight: Math.round(dlgRect.height),
        dlgRight: Math.round(dlgRect.right),
        fixedTopHeight: Math.round(headRect.height + toolbarRect.height),
        bodyHeight: Math.round(bodyRect.height),
        firstCardVisiblePx: Math.round(bodyRect.bottom - firstCardRect.top),
        sceneTopSpread: Math.max(...sceneTops) - Math.min(...sceneTops),
        closeW: Math.round(closeRect.width),
        closeH: Math.round(closeRect.height),
        restoreH: Math.round(restoreRect.height),
        headToolsTopDelta: Math.abs(Math.round(closeRect.top - restoreRect.top)),
        cardFaceFlexDir: getComputedStyle(firstCardFace).flexDirection,
        toolbarPinnedDelta: Math.abs(Math.round(toolbarAfterScroll.top - toolbarRect.top)),
        metaFullyInsideToolbar: metaAfterScroll.top >= toolbarAfterScroll.top && metaAfterScroll.bottom <= toolbarAfterScroll.bottom + 1,
        bodyOverflowStyle: getComputedStyle(document.body).overflow,
        bodyTouchAction: getComputedStyle(document.body).touchAction,
        scrollTopBeforeKb: body.scrollTop,
        windowScrollY: Math.round(window.scrollY),
        cepRendered: Boolean(form.querySelector('[data-cep-contrib-slot="smart_upgrade"] .cep-v25-card')),
      };
    });

    // Bug 3: tall portrait viewport breaks 860px ceiling, close button 44x44 aligned with restore, right safe margin, single-col card face
    assert.ok(openMetrics.dlgHeight > 1000, `740x1500 dialog must expand past 860px cap (got ${openMetrics.dlgHeight}px)`);
    assert.ok(openMetrics.dlgRight <= 740 - 10, `dialog right edge must preserve margin (got ${openMetrics.dlgRight})`);
    assert.ok(openMetrics.closeW >= 44 && openMetrics.closeH >= 44, `close button must be >=44x44 (got ${openMetrics.closeW}x${openMetrics.closeH})`);
    assert.ok(openMetrics.restoreH >= 44, `restore button must be >=44px (got ${openMetrics.restoreH})`);
    assert.ok(openMetrics.headToolsTopDelta <= 2, `restore & close buttons must align vertically (delta=${openMetrics.headToolsTopDelta})`);
    assert.equal(openMetrics.cardFaceFlexDir, "column", "740px must trigger unified <=860px stacked card face (no 721-860 dead zone)");
    assert.notEqual(openMetrics.bodyOverflowStyle, "hidden", "body must not use overflow:hidden");
    assert.equal(openMetrics.bodyTouchAction, "none", "body touch-action must be none while dialog open");
    assert.equal(openMetrics.cepRendered, true, "CEP v2.5 card should hydrate inside dialog");

    // Bug 1: compact fixed top chrome + single-row scene pills + generous card viewport + toolbar pinned during scroll
    assert.ok(openMetrics.fixedTopHeight <= 190, `fixed top chrome too tall: ${openMetrics.fixedTopHeight}px`);
    assert.ok(openMetrics.firstCardVisiblePx >= 600, `740x1500 must show generous card area immediately (got ${openMetrics.firstCardVisiblePx}px)`);
    assert.ok(openMetrics.sceneTopSpread <= 2, `3 scene pills must stay in a single horizontal row (spread=${openMetrics.sceneTopSpread}px)`);
    assert.equal(openMetrics.toolbarPinnedDelta, 0, "toolbar must stay pinned while scrolling");
    assert.equal(openMetrics.metaFullyInsideToolbar, true, ".qs-exp-diff-meta must never be clipped by scroll");

    // Bug 1.2: Soft keyboard pop-up (height 1500 -> 460 -> 1500) must NOT reset .qs-exp-dialog-body.scrollTop to 0!
    await page.setViewportSize({ width: 740, height: 460 });
    await page.waitForTimeout(80);
    const duringKb = await page.evaluate(() => {
      const form = document.querySelector("form.qs-exp-dialog-form");
      const body = form.querySelector(".qs-exp-dialog-body");
      return {
        formOverflowY: getComputedStyle(form).overflowY,
        bodyOverflowY: getComputedStyle(body).overflowY,
        bodyScrollTop: Math.round(body.scrollTop),
      };
    });
    assert.equal(duringKb.formOverflowY, "hidden", "max-height<=520px must keep form overflow hidden");
    assert.equal(duringKb.bodyOverflowY, "auto", "max-height<=520px must keep .qs-exp-dialog-body as sole scroll container");
    assert.ok(duringKb.bodyScrollTop >= 280, `body.scrollTop reset during keyboard pop-up: ${duringKb.bodyScrollTop}`);

    await page.setViewportSize({ width: 740, height: 1500 });
    await page.waitForTimeout(80);
    const afterKb = await page.evaluate(() => Math.round(document.querySelector(".qs-exp-dialog-body").scrollTop));
    assert.ok(afterKb >= 280, `body.scrollTop reset after keyboard close: ${afterKb}`);

    // Now test Bugs 2, 4.1, 4.2, 4.3, 4.4, and 5 interactively while counting innerHTML writes === 0!
    const flow = await page.evaluate(async () => {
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

      const input = form.querySelector("[data-exp-filter]");
      const setQuery = q => {
        input.value = q;
        input.dispatchEvent(new Event("input", { bubbles: true }));
      };

      // --- Search "头像" ---
      setQuery("头像");
      const cepWrapHidden = Boolean(form.querySelector("[data-exp-cep-wrap]")?.hidden);
      const safeguardsFoldHidden = Boolean(form.querySelector('[data-exp-fold="safeguards"]')?.hidden);
      const relatedFold = form.querySelector('[data-exp-fold="related"]');
      const ecoFold = form.querySelector('[data-exp-fold="ecosystem"]');
      const relatedFoldHidden = Boolean(relatedFold?.hidden);
      const relatedFoldOpen = Boolean(relatedFold?.open);
      const ecoFoldHidden = Boolean(ecoFold?.hidden);
      const ecoFoldOpen = Boolean(ecoFold?.open);
      const statsAvatar = form.querySelector("[data-exp-stats]")?.textContent?.trim();
      const activeFiltersVisible = !form.querySelector("[data-exp-active-filters]")?.hidden;
      const clearFiltersBtnH = Math.round(form.querySelector("[data-exp-clear-filters]").getBoundingClientRect().height);

      // Bug 4.1: All 5 rows inside self_profile_autonomy visible (including master switch!) + direct hit marked
      const spCard = form.querySelector('[data-exp-card-id="self_profile_autonomy"]');
      const spRows = [...spCard.querySelectorAll("[data-exp-row]")];
      const spVisibleRows = spRows.filter(r => !r.hidden).map(r => r.dataset.expRow);
      const avatarHitClass = spCard.querySelector('[data-exp-row="host.model_runtime:self_profile_allow_avatar"]').classList.contains("is-search-hit");
      const masterRowVisible = !spCard.querySelector('[data-exp-row="host.model_runtime:self_profile_proactive_enabled"]').hidden;

      // Bug 4.2: life_proactive group tagsWrap hidden when only manual card is visible (no fake 2/2 count!)
      const lifeGroupTagsHidden = Boolean(form.querySelector('[data-exp-cat-panel="life_proactive"] [data-exp-group-tags]')?.hidden);

      // Bug 4.4: 收起 ^ button MUST collapse card even when subHit === true, and re-expand cleanly!
      const expandedBeforeCollapse = spCard.dataset.expanded;
      const toggleBtn = spCard.querySelector('[data-exp-card-toggle="self_profile_autonomy"]');
      toggleBtn.click();
      const expandedAfterCollapse = spCard.dataset.expanded;
      const toggleLabelAfterCollapse = toggleBtn.querySelector("[data-exp-drawer-label]").textContent.trim();
      toggleBtn.click();
      const expandedAfterReexpand = spCard.dataset.expanded;

      // Bug 4.3: Prerequisite locate & 1-click enable MUST keep dialog open!
      const prereqLocate = spCard.querySelector('[data-exp-dep-locate="host.model_runtime:self_profile_proactive_enabled"]');
      prereqLocate.click();
      const dialogStillOpenAfterLocate = dlg.open;
      const masterHighlighted = spCard.querySelector('[data-exp-row="host.model_runtime:self_profile_proactive_enabled"]').classList.contains("is-search-focus");

      // Bug 5 (State B: outside=4, inside=0): outside-bar visible with interactive actions
      const outsideBarStateB = {
        hidden: Boolean(form.querySelector("[data-exp-outside-bar]")?.hidden),
        viewBtnText: form.querySelector("[data-exp-view-selected]")?.textContent?.trim(),
        keepBtnText: form.querySelector("[data-exp-keep-visible-only]")?.textContent?.trim(),
        viewBtnH: Math.round(form.querySelector("[data-exp-view-selected]").getBoundingClientRect().height),
        confirmDisabled: form.querySelector("[data-exp-confirm]").disabled,
        confirmText: form.querySelector("[data-exp-confirm]").textContent.trim(),
      };

      // Bug 5 (State C: inside > 0 && outside > 0): check 1 visible item (allow_avatar)
      const avatarCb = spCard.querySelector('[data-exp-item-check="host.model_runtime:self_profile_allow_avatar"]');
      avatarCb.click();
      const stateC = {
        outsideBarHidden: Boolean(form.querySelector("[data-exp-outside-bar]")?.hidden),
        outsideCopy: form.querySelector("[data-exp-outside-copy]")?.textContent?.trim(),
        confirmDisabled: form.querySelector("[data-exp-confirm]").disabled,
        confirmText: form.querySelector("[data-exp-confirm]").textContent.trim(),
        reviewNeeded: form.querySelector("[data-exp-confirm]").dataset.expReviewNeeded,
      };

      // Clicking confirm in State C MUST NOT silently POST hidden items; it opens dirty review!
      form.querySelector("[data-exp-confirm]").click();
      await new Promise(r => setTimeout(r, 40));
      const afterConfirmGuard = {
        postCalls: window.__postCalls.length,
        dialogOpen: dlg.open,
        queryVal: input.value,
        dirtyActive: form.querySelector('[data-exp-status-filter="dirty"]').classList.contains("is-active"),
        confirmText: form.querySelector("[data-exp-confirm]").textContent.trim(),
        outsideBarHidden: Boolean(form.querySelector("[data-exp-outside-bar]")?.hidden),
      };

      // Test 1-click enable master switch + "仅保留当前可见已选" flow
      setQuery("头像");
      form.querySelector('[data-exp-status-filter="all"]').click();
      const depEnableBtn = spCard.querySelector('[data-exp-dep-enable="host.model_runtime:self_profile_proactive_enabled"]');
      depEnableBtn.click();
      const afterDepEnable = {
        dialogOpen: dlg.open,
        masterChecked: spCard.querySelector('[data-exp-item-check="host.model_runtime:self_profile_proactive_enabled"]').checked,
        prereqHidden: Boolean(spCard.querySelector('[data-exp-dependency="host.model_runtime:self_profile_proactive_enabled"]')?.hidden),
      };

      // Click "仅保留当前可见已选" -> drops the 4 outside items, leaving ONLY the 2 visible self_profile items!
      form.querySelector("[data-exp-keep-visible-only]").click();
      const afterKeepVisibleOnly = {
        outsideBarHidden: Boolean(form.querySelector("[data-exp-outside-bar]")?.hidden),
        confirmText: form.querySelector("[data-exp-confirm]").textContent.trim(),
        confirmDisabled: form.querySelector("[data-exp-confirm]").disabled,
      };

      // Test searching safeguard ("防串人") includes safeguard in count and opens safeguards fold
      setQuery("防串人");
      const safeguardSearch = {
        foldHidden: Boolean(form.querySelector('[data-exp-fold="safeguards"]')?.hidden),
        foldOpen: Boolean(form.querySelector('[data-exp-fold="safeguards"]')?.open),
        stats: form.querySelector("[data-exp-stats]")?.textContent?.trim(),
      };

      // Test searching CEP extension ("ASMR") shows matching CEP card cleanly
      setQuery("ASMR");
      const cepSearch = {
        wrapHidden: Boolean(form.querySelector("[data-exp-cep-wrap]")?.hidden),
        stats: form.querySelector("[data-exp-stats]")?.textContent?.trim(),
      };

      // Test unified statusFilter ("manual") with safe defaults selected -> outside > 0, no double standard!
      form.querySelector("[data-exp-restore-recommended]").click();
      form.querySelector('[data-exp-scene-pill="geek_flagship"]').click();
      form.querySelector('[data-exp-status-filter="manual"]').click();
      const manualFilterState = {
        outsideBarHidden: Boolean(form.querySelector("[data-exp-outside-bar]")?.hidden),
        confirmDisabled: form.querySelector("[data-exp-confirm]").disabled,
        confirmText: form.querySelector("[data-exp-confirm]").textContent.trim(),
        lifeGroupTagsHidden: Boolean(form.querySelector('[data-exp-cat-panel="life_proactive"] [data-exp-group-tags]')?.hidden),
      };

      // Click "清空筛选查看已选(N)" -> clears filter & shows dirty review with outside === 0
      form.querySelector("[data-exp-view-selected]").click();
      const afterViewSelected = {
        outsideBarHidden: Boolean(form.querySelector("[data-exp-outside-bar]")?.hidden),
        confirmDisabled: form.querySelector("[data-exp-confirm]").disabled,
        confirmText: form.querySelector("[data-exp-confirm]").textContent.trim(),
      };

      // Click top pinned "× 清空筛选" -> restores unfiltered state & pre-search fold open states
      form.querySelector("[data-exp-clear-filters]").click();
      const afterClearAll = {
        activeFiltersHidden: Boolean(form.querySelector("[data-exp-active-filters]")?.hidden),
        allFilterActive: form.querySelector('[data-exp-status-filter="all"]').classList.contains("is-active"),
        cepWrapHidden: Boolean(form.querySelector("[data-exp-cep-wrap]")?.hidden),
        relatedRestoredClosed: !Boolean(relatedFold?.open),
      };

      return {
        innerHtmlWrites,
        cepWrapHidden,
        safeguardsFoldHidden,
        relatedFoldHidden,
        relatedFoldOpen,
        ecoFoldHidden,
        ecoFoldOpen,
        statsAvatar,
        activeFiltersVisible,
        clearFiltersBtnH,
        spVisibleRowsCount: spVisibleRows.length,
        avatarHitClass,
        masterRowVisible,
        lifeGroupTagsHidden,
        expandedBeforeCollapse,
        expandedAfterCollapse,
        toggleLabelAfterCollapse,
        expandedAfterReexpand,
        dialogStillOpenAfterLocate,
        masterHighlighted,
        outsideBarStateB,
        stateC,
        afterConfirmGuard,
        afterDepEnable,
        afterKeepVisibleOnly,
        safeguardSearch,
        cepSearch,
        manualFilterState,
        afterViewSelected,
        afterClearAll,
      };
    });

    assert.equal(flow.innerHtmlWrites, 0, "all interactions must patch DOM in-place with 0 innerHTML writes");
    // Bug 2 assertions
    assert.equal(flow.cepWrapHidden, true, "CEP v2.5 slot must be hidden when searching '头像'");
    assert.equal(flow.safeguardsFoldHidden, true, "0-hit safeguards fold must be hidden during search");
    assert.equal(flow.relatedFoldHidden, false, "matched related fold must stay visible");
    assert.equal(flow.relatedFoldOpen, true, "matched related fold must auto-open during search");
    assert.equal(flow.ecoFoldHidden, false);
    assert.equal(flow.ecoFoldOpen, true);
    assert.equal(flow.statsAvatar, "找到 8 项 · 5 可改 · 0 已符合 · 1 单独配置 · 2 跨端指引");
    assert.equal(flow.activeFiltersVisible, true);
    assert.ok(flow.clearFiltersBtnH >= 44, `clear-filters button must be >=44px on coarse pointer (got ${flow.clearFiltersBtnH})`);
    assert.equal(flow.safeguardSearch.foldHidden, false, "matched safeguard fold must be visible");
    assert.equal(flow.safeguardSearch.foldOpen, true, "matched safeguard fold must be open");
    assert.match(flow.safeguardSearch.stats, /护航/, "safeguard search hit must be counted in stats");
    assert.equal(flow.cepSearch.wrapHidden, false, "CEP search hit must show matching CEP card");
    assert.match(flow.cepSearch.stats, /扩展/, "CEP search hit must be counted in stats");

    // Bug 4.1 assertions
    assert.equal(flow.spVisibleRowsCount, 5, "all 5 rows in matching self_profile card must be visible");
    assert.equal(flow.masterRowVisible, true, "master switch row must remain visible when searching sub-row");
    assert.equal(flow.avatarHitClass, true, "direct search hit row must receive .is-search-hit");

    // Bug 4.2 assertions
    assert.equal(flow.lifeGroupTagsHidden, true, "group count/toggle must hide when 0 visible safe items exist");

    // Bug 4.4 assertions
    assert.equal(flow.expandedBeforeCollapse, "true");
    assert.equal(flow.expandedAfterCollapse, "false", "collapse button must work even when subHit===true");
    assert.equal(flow.toggleLabelAfterCollapse, "微调 4 项");
    assert.equal(flow.expandedAfterReexpand, "true");

    // Bug 4.3 assertions
    assert.equal(flow.dialogStillOpenAfterLocate, true, "in-dialog prerequisite link must NEVER close dialog");
    assert.equal(flow.masterHighlighted, true, "prerequisite locate must highlight master switch row");
    assert.equal(flow.afterDepEnable.dialogOpen, true, "1-click enable master switch must NEVER close dialog");
    assert.equal(flow.afterDepEnable.masterChecked, true);
    assert.equal(flow.afterDepEnable.prereqHidden, true, "yellow prereq warning must auto-hide once master switch is checked");

    // Bug 5 assertions
    assert.equal(flow.outsideBarStateB.hidden, false);
    assert.match(flow.outsideBarStateB.viewBtnText, /^清空筛选查看已选\(\d+\)$/);
    assert.equal(flow.outsideBarStateB.keepBtnText, "仅保留当前可见已选");
    assert.ok(flow.outsideBarStateB.viewBtnH >= 44, `footer action button must be >=44px (got ${flow.outsideBarStateB.viewBtnH})`);
    assert.equal(flow.outsideBarStateB.confirmDisabled, true);
    assert.equal(flow.outsideBarStateB.confirmText, "已选项均在筛选外");

    assert.equal(flow.stateC.outsideBarHidden, false);
    assert.match(flow.stateC.outsideCopy, /当前可见已选 1 项，另有 \d+ 项在筛选外/);
    assert.equal(flow.stateC.reviewNeeded, "true");
    assert.match(flow.stateC.confirmText, /^核对全部 \d+ 项$/);

    assert.equal(flow.afterConfirmGuard.postCalls, 0, "MUST NEVER silently write outside items on primary click");
    assert.equal(flow.afterConfirmGuard.dialogOpen, true);
    assert.equal(flow.afterConfirmGuard.queryVal, "");
    assert.equal(flow.afterConfirmGuard.dirtyActive, true);
    assert.equal(flow.afterConfirmGuard.outsideBarHidden, true);
    assert.match(flow.afterConfirmGuard.confirmText, /^确认应用（\d+ 项）$/);

    assert.equal(flow.afterKeepVisibleOnly.outsideBarHidden, true);
    assert.equal(flow.afterKeepVisibleOnly.confirmDisabled, false);
    assert.equal(flow.afterKeepVisibleOnly.confirmText, "确认应用（2 项）");

    assert.equal(flow.manualFilterState.outsideBarHidden, false, "statusFilter='manual' must share same outside detection");
    assert.equal(flow.manualFilterState.confirmDisabled, true);
    assert.equal(flow.manualFilterState.confirmText, "已选项均在筛选外");
    assert.equal(flow.manualFilterState.lifeGroupTagsHidden, true);

    assert.equal(flow.afterViewSelected.outsideBarHidden, true);
    assert.equal(flow.afterViewSelected.confirmDisabled, false);
    assert.match(flow.afterViewSelected.confirmText, /^确认应用（\d+ 项）$/);

    assert.equal(flow.afterClearAll.activeFiltersHidden, true);
    assert.equal(flow.afterClearAll.allFilterActive, true);
    assert.equal(flow.afterClearAll.cepWrapHidden, false, "clearing filter restores CEP slot visibility");
    assert.equal(flow.afterClearAll.relatedRestoredClosed, true, "clearing filter restores related fold closed state");
  } finally {
    await browser.close();
  }
});

test("Playwright Chromium: 390x844 mobile, 1440x900 desktop, 6-theme WCAG AA contrast on new controls, and sibling dialogs >=44px touch parity", { skip: !chromium }, async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    // 1. 390x844 touch mobile + 1440x900 desktop layout checks
    for (const vp of [
      { name: "mobile-390", width: 390, height: 844, touch: true },
      { name: "desktop-1440", width: 1440, height: 900, touch: false },
    ]) {
      const ctx = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
        hasTouch: vp.touch,
        isMobile: vp.touch,
      });
      const page = await ctx.newPage();
      await page.setContent(buildDialogHarnessHtml({ scopeKind: "private", withCep: true }), { waitUntil: "load" });
      const res = await page.evaluate(async isTouch => {
        window.CompanionExperiencePresets.openExperiencePresetDialog("geek_flagship");
        await new Promise(r => setTimeout(r, 120));
        const dlg = document.querySelector("dialog.qs-exp-dialog");
        const form = dlg.querySelector("form.qs-exp-dialog-form");
        const head = form.querySelector(".qs-exp-dialog-head").getBoundingClientRect();
        const toolbar = form.querySelector(".qs-exp-dialog-toolbar").getBoundingClientRect();
        const body = form.querySelector(".qs-exp-dialog-body").getBoundingClientRect();
        const firstCard = form.querySelector(".exp-card:not([hidden])").getBoundingClientRect();

        // Trigger search "头像" to exercise active-filter bar, hit highlight, dep enable, and outside bar
        const input = form.querySelector("[data-exp-filter]");
        input.value = "头像";
        input.dispatchEvent(new Event("input", { bubbles: true }));
        await new Promise(r => setTimeout(r, 40));

        const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
        const dlgOverflow = dlg.scrollWidth - dlg.clientWidth;
        const outsideBarEl = form.querySelector("[data-exp-outside-bar]");
        const outsideBarH = outsideBarEl && !outsideBarEl.hidden ? Math.round(outsideBarEl.getBoundingClientRect().height) : 0;
        const spCardRect = form.querySelector('[data-exp-card-id="self_profile_autonomy"]')?.getBoundingClientRect();
        const bodyRectSearch = form.querySelector(".qs-exp-dialog-body").getBoundingClientRect();
        const searchCardVisibleImmediately = Boolean(spCardRect && spCardRect.top < bodyRectSearch.bottom - 40);
        const smallTargets = [];
        if (isTouch) {
          for (const sel of [
            ".qs-exp-dialog-close",
            ".exp-restore-btn",
            ".qs-exp-search-clear",
            ".exp-clear-filters-btn",
            ".exp-dep-locate",
            ".exp-dep-enable-btn",
            ".exp-foot-action-btn",
            ".qs-exp-dialog-btns .button",
          ]) {
            for (const el of dlg.querySelectorAll(sel)) {
              const r = el.getBoundingClientRect();
              if (r.width <= 0 || r.height <= 0) continue;
              if (r.height < 43.5) smallTargets.push({ sel, h: Number(r.height.toFixed(1)) });
            }
          }
        }
        return {
          docOverflow,
          dlgOverflow,
          fixedTopHeight: Math.round(head.height + toolbar.height),
          firstCardVisiblePx: Math.round(body.bottom - firstCard.top),
          outsideBarH,
          searchCardVisibleImmediately,
          smallTargets,
        };
      }, vp.touch);

      assert.ok(res.docOverflow <= 0, `${vp.name}: document overflow ${res.docOverflow}px`);
      assert.ok(res.dlgOverflow <= 1, `${vp.name}: dialog overflow ${res.dlgOverflow}px`);
      if (vp.touch) {
        assert.ok(res.fixedTopHeight <= 185, `${vp.name}: fixed top chrome ${res.fixedTopHeight}px > 185px`);
        assert.ok(res.firstCardVisiblePx >= 180, `${vp.name}: first card visible area ${res.firstCardVisiblePx}px < 180px`);
        assert.ok(res.outsideBarH > 0 && res.outsideBarH <= 120, `${vp.name}: outside-bar height must stay compact <=120px (got ${res.outsideBarH}px)`);
        assert.equal(res.searchCardVisibleImmediately, true, `${vp.name}: search match card must be immediately visible without scrolling`);
        assert.deepEqual(res.smallTargets, [], `${vp.name}: touch targets < 44px: ${JSON.stringify(res.smallTargets)}`);
      }
      await ctx.close();
    }

    // 2. All 6 themes WCAG AA (>= 4.5:1) contrast on ALL new controls
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.setContent(buildDialogHarnessHtml({ scopeKind: "private", withCep: false }), { waitUntil: "load" });
    const contrast = await page.evaluate(async () => {
      window.CompanionExperiencePresets.openExperiencePresetDialog("geek_flagship");
      await new Promise(r => setTimeout(r, 80));
      const form = document.querySelector("form.qs-exp-dialog-form");
      const input = form.querySelector("[data-exp-filter]");
      input.value = "头像";
      input.dispatchEvent(new Event("input", { bubbles: true }));
      await new Promise(r => setTimeout(r, 40));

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
        return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a), 1];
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
        const f = v => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); };
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
      };
      const ratio = (c1, c2) => {
        const l1 = lum(c1), l2 = lum(c2);
        return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      };

      const selectors = [
        ".exp-active-filter-summary",
        ".exp-clear-filters-btn",
        ".exp-dep-enable-btn",
        ".exp-outside-bar-copy",
        ".exp-foot-action-btn.is-primary-soft",
        ".exp-foot-action-btn:not(.is-primary-soft)",
        ".qs-exp-check-row.is-search-hit .qs-exp-diff-label",
      ];
      const failures = [];
      document.documentElement.dataset.motion = "off";
      for (const theme of ["dawn", "courtyard", "dusk", "night", "walnut", "contrast"]) {
        document.documentElement.dataset.theme = theme;
        void document.documentElement.offsetWidth;
        for (const sel of selectors) {
          const el = form.querySelector(sel);
          if (!el) continue;
          const fg = parseRgba(getComputedStyle(el).color);
          const bg = effectiveBg(el);
          const cr = ratio(fg[3] < 1 ? blendOver(fg, bg) : fg, bg);
          if (cr < 4.5) failures.push({ theme, sel, cr: Number(cr.toFixed(2)) });
        }
      }
      delete document.documentElement.dataset.motion;
      return failures;
    });
    assert.deepEqual(contrast, [], `WCAG AA (<4.5:1) failures on new controls: ${JSON.stringify(contrast)}`);

    // 3. Sibling dialogs on 740x1500 coarse touch: >=44px close buttons & tall portrait height not capped at 520/560/640/760px
    const touchCtx = await browser.newContext({
      viewport: { width: 740, height: 1500 },
      hasTouch: true,
      isMobile: true,
    });
    const sibPage = await touchCtx.newPage();
    await sibPage.setContent(buildDialogHarnessHtml({ withCep: false }), { waitUntil: "load" });
    const siblingMetrics = await sibPage.evaluate(() => {
      document.documentElement.dataset.motion = "off";
      const mount = html => {
        const wrap = document.createElement("div");
        wrap.innerHTML = html;
        const dlg = wrap.firstElementChild;
        document.body.appendChild(dlg);
        dlg.showModal();
        return dlg;
      };
      const pd = mount(`<dialog class="preset-diff-dialog"><div class="preset-diff-card"><div class="preset-diff-head"><span class="preset-diff-mark"></span><div class="preset-diff-head-copy"><h2>预设对比</h2></div><button type="button" class="preset-diff-close" aria-label="关闭">×</button></div><div class="preset-diff-body"><div style="height:1100px"></div></div><div class="preset-diff-actions"><button type="button" class="button">确认</button></div></div></dialog>`);
      const pdRect = pd.getBoundingClientRect();
      const pdClose = pd.querySelector(".preset-diff-close").getBoundingClientRect();
      pd.close(); pd.remove();

      const bi = mount(`<dialog class="brand-icon-dialog"><div class="brand-icon-shell"><div class="brand-icon-head"><div class="brand-icon-head-copy"><h2>图标裁剪</h2></div><button type="button" class="brand-icon-close" aria-label="关闭">×</button></div><div class="brand-icon-body"><div style="height:1100px"></div></div><div class="brand-icon-foot"><button type="button" class="button">保存</button></div></div></dialog>`);
      const biRect = bi.getBoundingClientRect();
      const biClose = bi.querySelector(".brand-icon-close").getBoundingClientRect();
      bi.close(); bi.remove();

      const ep = mount(`<dialog class="ep-dialog"><div class="ep-sheet"><div class="ep-head"><button type="button" class="ep-close" aria-label="关闭">×</button></div><div class="ep-list"><div style="height:1100px"></div></div></div></dialog>`);
      const epRect = ep.getBoundingClientRect();
      const epClose = ep.querySelector(".ep-close").getBoundingClientRect();
      ep.close(); ep.remove();

      const cf = mount(`<dialog class="confirmation-dialog"><div class="confirmation-copy"><span class="confirmation-mark"></span><div><h2>确认</h2><div style="height:900px"></div></div></div><div class="confirmation-actions"><button type="button" class="button">确认</button></div></dialog>`);
      const cfRect = cf.getBoundingClientRect();
      const cfBtn = cf.querySelector(".confirmation-actions .button").getBoundingClientRect();
      cf.close(); cf.remove();

      const sd = mount(`<dialog id="searchDialog" class="search-dialog"><div class="search-field"><input type="search"><button type="button" class="search-close" aria-label="关闭">×</button></div><div class="search-results"><div style="height:1100px"></div></div></dialog>`);
      const sdRect = sd.getBoundingClientRect();
      const sdClose = sd.querySelector(".search-close").getBoundingClientRect();
      sd.close(); sd.remove();

      const dd = mount(`<dialog id="detailDialog" class="detail-dialog"><div id="dialogContent"><div class="dialog-head"><h2>详情</h2><button type="button" class="icon-button" aria-label="关闭">×</button></div><div class="dialog-body"><div style="height:1100px"></div></div></div></dialog>`);
      const ddClose = dd.querySelector(".icon-button").getBoundingClientRect();
      dd.close(); dd.remove();

      const rs = mount(`<dialog id="readingSourceDialog" class="confirmation-dialog reading-source-dialog"><form><div class="reading-source-head"><h2>阅读来源</h2></div><div class="reading-source-body"><div style="height:1100px"></div></div><footer><button type="button" class="button">关闭</button></footer></form></dialog>`);
      const rsRect = rs.getBoundingClientRect();
      const rsBtn = rs.querySelector("footer .button").getBoundingClientRect();
      rs.close(); rs.remove();

      const ysm = mount(`<dialog class="cottage-ysm"><div class="ysm-top"><button type="button" class="ysm-icon" aria-label="关闭">×</button></div><div class="ysm-body"><div style="height:1100px"></div></div></dialog>`);
      const ysmRect = ysm.getBoundingClientRect();
      const ysmClose = ysm.querySelector(".ysm-icon").getBoundingClientRect();
      ysm.close(); ysm.remove();

      const ow = mount(`<dialog class="output-work-dialog"><div class="output-work-dialog-head"><button type="button" class="output-reader-close" aria-label="关闭">×</button></div><div class="output-work-text"><div style="height:1100px"></div></div></dialog>`);
      const owRect = ow.getBoundingClientRect();
      const owClose = ow.querySelector(".output-reader-close").getBoundingClientRect();
      ow.close(); ow.remove();

      const layaHost = document.createElement("div");
      layaHost.innerHTML = `<div class="laya-hub-modal-backdrop"><div class="laya-hub-modal-card"><div class="laya-hub-modal-head"><h3>确认</h3><button type="button" class="laya-hub-icon-close" aria-label="关闭">×</button></div><ul class="laya-hub-modal-diff"><li style="height:1000px"></li></ul></div></div>`;
      document.body.appendChild(layaHost);
      const layaCard = layaHost.querySelector(".laya-hub-modal-card").getBoundingClientRect();
      const layaClose = layaHost.querySelector(".laya-hub-icon-close").getBoundingClientRect();
      const layaBackdropTouch = getComputedStyle(layaHost.querySelector(".laya-hub-modal-backdrop")).touchAction;
      layaHost.remove();

      return {
        pdH: Math.round(pdRect.height), pdCloseH: Math.round(pdClose.height), pdCloseW: Math.round(pdClose.width),
        biH: Math.round(biRect.height), biCloseH: Math.round(biClose.height), biCloseW: Math.round(biClose.width),
        epH: Math.round(epRect.height), epCloseH: Math.round(epClose.height), epCloseW: Math.round(epClose.width),
        cfH: Math.round(cfRect.height), cfBtnH: Math.round(cfBtn.height),
        sdH: Math.round(sdRect.height), sdCloseW: Math.round(sdClose.width), sdCloseH: Math.round(sdClose.height),
        ddCloseW: Math.round(ddClose.width), ddCloseH: Math.round(ddClose.height),
        rsH: Math.round(rsRect.height), rsBtnH: Math.round(rsBtn.height),
        ysmH: Math.round(ysmRect.height), ysmCloseW: Math.round(ysmClose.width), ysmCloseH: Math.round(ysmClose.height),
        owH: Math.round(owRect.height), owCloseW: Math.round(owClose.width), owCloseH: Math.round(owClose.height),
        layaH: Math.round(layaCard.height), layaCloseW: Math.round(layaClose.width), layaCloseH: Math.round(layaClose.height),
        layaBackdropTouch,
      };
    });

    assert.ok(siblingMetrics.pdH > 800, `preset-diff-dialog should expand past 640px cap on 740x1500 (got ${siblingMetrics.pdH}px)`);
    assert.ok(siblingMetrics.pdCloseW >= 44 && siblingMetrics.pdCloseH >= 44, `preset-diff-close must be >=44x44 (got ${siblingMetrics.pdCloseW}x${siblingMetrics.pdCloseH})`);
    assert.ok(siblingMetrics.biH > 900, `brand-icon-dialog should expand past 760px cap on 740x1500 (got ${siblingMetrics.biH}px)`);
    assert.ok(siblingMetrics.biCloseW >= 44 && siblingMetrics.biCloseH >= 44, `brand-icon-close must be >=44x44 (got ${siblingMetrics.biCloseW}x${siblingMetrics.biCloseH})`);
    assert.ok(siblingMetrics.epH > 800, `ep-dialog should expand past 640px cap on 740x1500 (got ${siblingMetrics.epH}px)`);
    assert.ok(siblingMetrics.epCloseW >= 44 && siblingMetrics.epCloseH >= 44, `ep-close must be >=44x44 (got ${siblingMetrics.epCloseW}x${siblingMetrics.epCloseH})`);
    assert.ok(siblingMetrics.cfH > 700, `confirmation-dialog should expand past 520px cap on 740x1500 (got ${siblingMetrics.cfH}px)`);
    assert.ok(siblingMetrics.cfBtnH >= 44, `confirmation button must be >=44px (got ${siblingMetrics.cfBtnH})`);
    assert.ok(siblingMetrics.sdH > 850, `searchDialog should expand past 720px cap on 740x1500 (got ${siblingMetrics.sdH}px)`);
    assert.ok(siblingMetrics.sdCloseW >= 44 && siblingMetrics.sdCloseH >= 44, `searchDialog close must be >=44x44 (got ${siblingMetrics.sdCloseW}x${siblingMetrics.sdCloseH})`);
    assert.ok(siblingMetrics.ddCloseW >= 44 && siblingMetrics.ddCloseH >= 44, `detailDialog close must be >=44x44 (got ${siblingMetrics.ddCloseW}x${siblingMetrics.ddCloseH})`);
    assert.ok(siblingMetrics.rsH > 800, `readingSourceDialog should expand past 640px cap on 740x1500 (got ${siblingMetrics.rsH}px)`);
    assert.ok(siblingMetrics.rsBtnH >= 44, `readingSourceDialog footer button must be >=44px (got ${siblingMetrics.rsBtnH})`);
    assert.ok(siblingMetrics.ysmH > 900, `cottage-ysm should expand past 735px cap on 740x1500 (got ${siblingMetrics.ysmH}px)`);
    assert.ok(siblingMetrics.ysmCloseW >= 44 && siblingMetrics.ysmCloseH >= 44, `cottage-ysm close must be >=44x44`);
    assert.ok(siblingMetrics.owH > 1000, `output-work-dialog should expand past 860px cap on 740x1500 (got ${siblingMetrics.owH}px)`);
    assert.ok(siblingMetrics.owCloseW >= 44 && siblingMetrics.owCloseH >= 44, `output-reader-close must be >=44x44 (got ${siblingMetrics.owCloseW}x${siblingMetrics.owCloseH})`);
    assert.ok(siblingMetrics.layaH > 800, `laya-hub-modal-card should expand past 640px cap on 740x1500 (got ${siblingMetrics.layaH}px)`);
    assert.ok(siblingMetrics.layaCloseW >= 44 && siblingMetrics.layaCloseH >= 44, `laya-hub-icon-close must be >=44x44 (got ${siblingMetrics.layaCloseW}x${siblingMetrics.layaCloseH})`);
    assert.equal(siblingMetrics.layaBackdropTouch, "none", "laya-hub-modal-backdrop must lock touch-action:none");
    await touchCtx.close();
  } finally {
    await browser.close();
  }
});

test("Playwright Chromium: classic_original depEnable guard, single search clear icon, 390x460 soft-keyboard room, and toolbar freeze during async layer switch", { skip: !chromium }, async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    // 1. classic_original must NOT show or falsely confirm one-click depEnable when target stays OFF
    const classicCtx = await browser.newContext({ viewport: { width: 740, height: 1500 }, hasTouch: true, isMobile: true });
    const classicPage = await classicCtx.newPage();
    await classicPage.setContent(buildDialogHarnessHtml({
      scopeKind: "private",
      withCep: false,
      replyOverrides: { reply_quote_enabled: false },
      hostOverrides: { group_tool_budget: { tool_result_compaction_enabled: false } },
    }), { waitUntil: "load" });
    const classicRes = await classicPage.evaluate(async () => {
      window.CompanionExperiencePresets.openExperiencePresetDialog("classic_original");
      await new Promise(r => setTimeout(r, 80));
      const form = document.querySelector("form.qs-exp-dialog-form");
      const quoteKey = "conversation.presentation:reply_quote_enabled";
      const allDepBtns = [...form.querySelectorAll("[data-exp-dep-enable]")];
      const visibleDepBtns = allDepBtns.filter(b => !b.hidden && !b.closest("[data-exp-dependency]")?.hidden);
      const quoteBtn = allDepBtns.find(b => b.dataset.expDepEnable === quoteKey);
      const locateBtns = [...form.querySelectorAll(`[data-exp-dep-locate="${quoteKey}"]`)];
      // Even a direct programmatic click on a hidden depEnable button in classic_original must be a no-op
      if (quoteBtn) quoteBtn.click();
      await new Promise(r => setTimeout(r, 40));
      const statusAfterClick = form.querySelector("[data-exp-status]")?.textContent || "";
      const quoteBox = form.querySelector(`[data-exp-item-check="${quoteKey}"]`);
      const quoteCheckedInClassic = Boolean(quoteBox?.checked);

      // Now switch to natural_upgraded where reply_quote_enabled proposes true !== false -> button becomes visible & works
      form.querySelector('[data-exp-scene-pill="natural_upgraded"]').click();
      await new Promise(r => setTimeout(r, 60));
      const quoteBtnNow = form.querySelector(`[data-exp-dep-enable="${quoteKey}"]`);
      // Uncheck reply_quote_enabled first so its dependency chip shows up on child rows
      const qBoxNat = form.querySelector(`[data-exp-item-check="${quoteKey}"]`);
      if (qBoxNat && qBoxNat.checked) {
        qBoxNat.checked = false;
        qBoxNat.dispatchEvent(new Event("change", { bubbles: true }));
      }
      await new Promise(r => setTimeout(r, 40));
      const canEnableVisibleInNatural = Boolean(quoteBtnNow && !quoteBtnNow.hidden && !quoteBtnNow.closest("[data-exp-dependency]")?.hidden);
      quoteBtnNow?.click();
      await new Promise(r => setTimeout(r, 40));
      const quoteCheckedInNatural = Boolean(form.querySelector(`[data-exp-item-check="${quoteKey}"]`)?.checked);
      const statusAfterNaturalEnable = form.querySelector("[data-exp-status]")?.textContent || "";

      return {
        allDepCount: allDepBtns.length,
        visibleDepInClassic: visibleDepBtns.length,
        locateCount: locateBtns.length,
        statusAfterClick,
        quoteCheckedInClassic,
        canEnableVisibleInNatural,
        quoteCheckedInNatural,
        statusAfterNaturalEnable,
      };
    });
    assert.ok(classicRes.allDepCount > 0 && classicRes.locateCount > 0, "classic_original fixture should contain prerequisite chips");
    assert.equal(classicRes.visibleDepInClassic, 0, `classic_original must render 0 visible depEnable buttons, got ${classicRes.visibleDepInClassic}`);
    assert.equal(classicRes.quoteCheckedInClassic, false, "classic_original must not select unchanged OFF parent switch");
    assert.doesNotMatch(classicRes.statusAfterClick, /已勾选前提总开关/, "classic_original must never falsely claim success");
    assert.equal(classicRes.canEnableVisibleInNatural, true, "natural_upgraded must expose depEnable when target turns parent switch ON");
    assert.equal(classicRes.quoteCheckedInNatural, true, "natural_upgraded depEnable must check the parent switch");
    assert.match(classicRes.statusAfterNaturalEnable, /已勾选前提总开关/);
    await classicCtx.close();

    // 2. 390x460 soft-keyboard height + single clear X + toolbar freeze during async writeLayer switch
    const kbCtx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    const kbPage = await kbCtx.newPage();
    await kbPage.setContent(buildDialogHarnessHtml({ scopeKind: "private", withCep: false }), { waitUntil: "load" });
    const preKb = await kbPage.evaluate(async () => {
      window.CompanionExperiencePresets.openExperiencePresetDialog("geek_flagship");
      await new Promise(r => setTimeout(r, 80));
      const form = document.querySelector("form.qs-exp-dialog-form");
      const input = form.querySelector("[data-exp-filter]");
      const clearBtn = form.querySelector("[data-exp-clear-query]");
      const clearHiddenEmpty = clearBtn.hidden;
      input.focus();
      input.value = "头像";
      input.dispatchEvent(new Event("input", { bubbles: true }));
      await new Promise(r => setTimeout(r, 40));
      const clearHiddenWithText = clearBtn.hidden;
      const cancelRuleMatched = [...document.styleSheets].some(sheet => {
        try {
          return [...sheet.cssRules].some(rule =>
            String(rule.selectorText || "").includes("qs-exp-picker")
            && String(rule.selectorText || "").includes("::-webkit-search-cancel-button")
            && rule.style?.display === "none"
            && (rule.style?.appearance === "none" || rule.style?.webkitAppearance === "none"));
        } catch (_) { return false; }
      });
      const visibleClearButtons = [...form.querySelectorAll(".qs-exp-search-box button")].filter(b => !b.hidden).length;
      const body = form.querySelector(".qs-exp-dialog-body");
      // Make body tall enough to verify scrollTop persistence across keyboard resize
      body.scrollTop = 90;
      return {
        clearHiddenEmpty,
        clearHiddenWithText,
        cancelRuleMatched,
        visibleClearButtons,
        scrollBefore: Math.round(body.scrollTop),
      };
    });
    assert.equal(preKb.clearHiddenEmpty, true, "custom clear button must be hidden when query is empty");
    assert.equal(preKb.clearHiddenWithText, false, "custom clear button must appear when query has text");
    assert.equal(preKb.cancelRuleMatched, true, "loaded stylesheet must hide ::-webkit-search-cancel-button with appearance:none;display:none");
    assert.equal(preKb.visibleClearButtons, 1, "search box must show exactly 1 clear button");

    // Shrink viewport to 390x460 (mobile soft keyboard open while searching with outside-bar present)
    await kbPage.setViewportSize({ width: 390, height: 460 });
    await kbPage.waitForTimeout(80);
    const kbMetrics = await kbPage.evaluate(() => {
      const dlg = document.querySelector("dialog.qs-exp-dialog");
      const form = dlg.querySelector("form.qs-exp-dialog-form");
      const body = form.querySelector(".qs-exp-dialog-body");
      const meta = form.querySelector(".qs-exp-diff-meta");
      const outsideBar = form.querySelector("[data-exp-outside-bar]");
      const head = form.querySelector(".qs-exp-dialog-head");
      const toolbar = form.querySelector(".qs-exp-dialog-toolbar");
      const actions = form.querySelector(".qs-exp-dialog-actions");
      return {
        dlgH: Math.round(dlg.getBoundingClientRect().height),
        headH: Math.round(head.getBoundingClientRect().height),
        toolbarH: Math.round(toolbar.getBoundingClientRect().height),
        actionsH: Math.round(actions.getBoundingClientRect().height),
        bodyH: Math.round(body.getBoundingClientRect().height),
        bodyOverflowY: getComputedStyle(body).overflowY,
        formOverflowY: getComputedStyle(form).overflowY,
        metaDisplay: getComputedStyle(meta).display,
        outsideDisplay: getComputedStyle(outsideBar).display,
        scrollDuringKb: Math.round(body.scrollTop),
      };
    });
    assert.ok(kbMetrics.bodyH >= 220, `390x460 soft-keyboard body height must stay >=220px (got ${kbMetrics.bodyH}px; dlg=${kbMetrics.dlgH}, head=${kbMetrics.headH}, toolbar=${kbMetrics.toolbarH}, actions=${kbMetrics.actionsH})`);
    assert.equal(kbMetrics.metaDisplay, "none", "390x460 keyboard mode should collapse .qs-exp-diff-meta");
    assert.equal(kbMetrics.outsideDisplay, "none", "390x460 keyboard mode should collapse .exp-outside-bar");
    assert.match(kbMetrics.bodyOverflowY, /auto|scroll/, "body must remain sole scroll container in keyboard mode");
    assert.equal(kbMetrics.formOverflowY, "hidden", "form must remain overflow:hidden in keyboard mode");
    if (preKb.scrollBefore > 0) {
      assert.ok(kbMetrics.scrollDuringKb > 0, `scrollTop must survive soft-keyboard resize (before=${preKb.scrollBefore}, during=${kbMetrics.scrollDuringKb})`);
    }

    // Restore viewport to 390x844 and test toolbar freeze during async writeLayer switch
    await kbPage.setViewportSize({ width: 390, height: 844 });
    await kbPage.waitForTimeout(80);
    const freezeRes = await kbPage.evaluate(async () => {
      const form = document.querySelector("form.qs-exp-dialog-form");
      form.querySelector("[data-exp-clear-filters]").click();
      await new Promise(r => setTimeout(r, 40));

      let releaseRequest;
      const gate = new Promise(resolve => { releaseRequest = resolve; });
      const origRequest = window.CompanionProduct.request;
      window.CompanionProduct.request = async (...args) => {
        await gate;
        return origRequest(...args);
      };

      const winBtn = form.querySelector('[data-exp-layer="window"]');
      winBtn.click();
      await new Promise(r => setTimeout(r, 30));

      const dlg = document.querySelector("dialog.qs-exp-dialog");
      const toolbar = form.querySelector(".qs-exp-dialog-toolbar");
      const outsideBar = form.querySelector("[data-exp-outside-bar]");
      const filterInput = form.querySelector("[data-exp-filter]");
      const restoreBtn = form.querySelector("[data-exp-restore-recommended]");
      const statusWhileBusy = form.querySelector("[data-exp-status]")?.textContent || "";

      const stateBusy = {
        ariaBusy: dlg.getAttribute("aria-busy"),
        toolbarInert: Boolean(toolbar?.inert),
        outsideInert: Boolean(outsideBar?.inert),
        filterDisabled: Boolean(filterInput?.disabled),
        restoreDisabled: Boolean(restoreBtn?.disabled),
        statusWhileBusy,
      };

      // Dispatch a synthetic input event while busy -> must be ignored without clearing status or filtering
      filterInput.value = "绝不命中关键字xyz";
      filterInput.dispatchEvent(new Event("input", { bubbles: true }));
      await new Promise(r => setTimeout(r, 30));
      const statusAfterSyntheticInput = form.querySelector("[data-exp-status]")?.textContent || "";
      const noMatchHiddenDuringBusy = Boolean(form.querySelector("[data-exp-no-match]")?.hidden);

      // Restore request and finish async layer switch
      window.CompanionProduct.request = origRequest;
      releaseRequest();
      await new Promise(r => setTimeout(r, 100));

      const formAfter = document.querySelector("form.qs-exp-dialog-form");
      return {
        stateBusy,
        statusAfterSyntheticInput,
        noMatchHiddenDuringBusy,
        ariaBusyAfter: dlg.getAttribute("aria-busy"),
        toolbarInertAfter: Boolean(formAfter.querySelector(".qs-exp-dialog-toolbar")?.inert),
        filterDisabledAfter: Boolean(formAfter.querySelector("[data-exp-filter]")?.disabled),
        windowLayerActive: formAfter.querySelector('[data-exp-layer="window"]')?.classList.contains("is-active"),
      };
    });
    assert.equal(freezeRes.stateBusy.ariaBusy, "true");
    assert.equal(freezeRes.stateBusy.toolbarInert, true, "freeze(true) must set toolbar.inert = true");
    assert.equal(freezeRes.stateBusy.outsideInert, true, "freeze(true) must set outsideBar.inert = true");
    assert.equal(freezeRes.stateBusy.filterDisabled, true, "freeze(true) must disable search input");
    assert.equal(freezeRes.stateBusy.restoreDisabled, true, "freeze(true) must disable restore-recommended button");
    assert.match(freezeRes.stateBusy.statusWhileBusy, /正在读取设置/);
    assert.equal(freezeRes.statusAfterSyntheticInput, freezeRes.stateBusy.statusWhileBusy, "input during busy must NOT wipe status message");
    assert.equal(freezeRes.noMatchHiddenDuringBusy, true, "input during busy must NOT mutate search filter results");
    assert.equal(freezeRes.ariaBusyAfter, "false");
    assert.equal(freezeRes.toolbarInertAfter, false);
    assert.equal(freezeRes.filterDisabledAfter, false);
    assert.equal(freezeRes.windowLayerActive, true);
    await kbCtx.close();
  } finally {
    await browser.close();
  }
});
