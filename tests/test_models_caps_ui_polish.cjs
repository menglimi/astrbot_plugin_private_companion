"use strict";

/* Regression suite for models, capabilities, decision, and subpages responsive & WCAG AA UI polish. */

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const read = rel => fs.readFileSync(path.join(ROOT, rel), "utf8");

test("models-page: zero image re-render opacity flash, hit-pill wrap, scope group, concise selects, KPI ellipsis+title, stickybar & PiP clearance, concentric radii, mobile touch targets", () => {
  const css = read("pages/陪伴小屋/models-page.css");
  const js = read("pages/陪伴小屋/models-page.js");

  // no unconditional model-panel-in flash on re-rendered image panel roots
  assert.doesNotMatch(css, /\.model-imgconfig\{[^}]*animation\s*:\s*model-panel-in/);
  assert.doesNotMatch(css, /\.model-img-main\{[^}]*animation\s*:\s*model-panel-in/);

  // hit-pill wrapping & policy scope label/control grouped together
  assert.match(css, /\.model-hit-pill\{[^}]*white-space:normal;overflow-wrap:anywhere;max-width:100%\}/);
  assert.match(css, /\.model-policy-scope-group\{display:inline-flex;align-items:center;gap:var\(--sp-2\);flex-wrap:wrap;margin-left:auto/);
  assert.match(js, /<div class="model-policy-scope-group"><span class="model-policy-scope-label">作用范围<\/span><div class="model-seg model-policy-scope"/);

  // concise select labels + 44px mobile selects + addbar full-width + mobile nested padding
  assert.match(js, /\+ 添加已加载语音服务…/);
  assert.match(js, /跟随通用 TTS（\$\{defaultBind\}）/);
  assert.match(js, /跟随\$\{item\.n\}（\$\{baseEff\.primary\}）/);
  assert.match(js, /\["gemini_decision",\s*"Gemini Decision \(Google\)"\]/);
  assert.match(js, /\["remote",\s*"备用远程 SystemOne"\]/);
  assert.match(js, /\["gemini_decision",\s*"备用 Gemini Decision"\]/);
  assert.match(css, /@media\(max-width:760px\)\{[\s\S]*?\.model-workspace select\{min-height:44px\}/);
  assert.match(css, /@media\(max-width:560px\)\{[\s\S]*?\.model-voice-fb-addbar select\{flex:1 1 100%\}/);

  // mobile image route card title span + tools order
  assert.match(css, /\.model-img-route-title\{flex:1 1 calc\(100% - 42px\)\}/);
  assert.match(css, /\.model-img-route-tools\{order:4;margin-left:auto\}/);

  // unconditional voice KPI single-line ellipsis + title attr for non-short KPI values
  assert.match(css, /\.model-voice \.model-kpi b\{font-size:var\(--fs-lead\);overflow:hidden;text-overflow:ellipsis;white-space:nowrap\}/);
  assert.match(js, /plain\.length > 4 \? ` title="\$\{esc\(plain\)\}"` : ""/);

  // bottom PiP clearance on .model-voice/.model-image + right-aligned sticky actions
  assert.match(css, /\.model-voice,\.model-image\{[^}]*padding-bottom:calc\(var\(--sp-4\) \+ var\(--shell-pip-avoid-h, 0px\)\)/);
  assert.match(css, /\.model-voice-sticky-actions\{[^}]*margin-left:auto\}/);

  // Laya section head top-right tier badge alignment
  assert.match(css, /\.model-laya-section-head\{display:flex;align-items:flex-start;/);
  assert.match(css, /\.model-laya-section-head>div:first-child\{display:grid;gap:2px;flex:1 1 280px;min-width:0\}/);

  // concentric radii (.model-laya-main-card 16px, .model-kpi 8px, .model-vtabs button 8px) + 40px mobile pills
  assert.match(css, /\.model-laya-main-card\{border-radius:var\(--r-lg\)\}/);
  assert.match(css, /\.model-kpi\{[^}]*border-radius:var\(--r-sm\)/);
  assert.match(css, /\.model-vtabs button\{[^}]*border-radius:var\(--r-sm\)/);
  assert.match(css, /@media \(max-width:760px\),\(pointer:coarse\)\{\.model-rrow-follow,\.model-lk,\.model-pill\.m,\.model-rgroup-toggle\{min-height:40px/);
});

test("perception, understanding, CEP, weather, decision, and host-options responsive & layout fixes", () => {
  const percCss = read("pages/陪伴小屋/perception-subpages.css");
  const semCss = read("pages/陪伴小屋/semantic-page.css");
  const undCss = read("pages/陪伴小屋/understanding-page.css");
  const cepCss = read("pages/陪伴小屋/cep-capability-slots.css");
  const wxCss = read("pages/陪伴小屋/weather-source.css");
  const decCss = read("pages/陪伴小屋/decision-page.css");
  const decJs = read("pages/陪伴小屋/decision-page.js");
  const hostCss = read("pages/陪伴小屋/host-options.css");

  // 现实触及 4-tab rail 2x2 grid on mobile, non-colliding on tablet
  assert.match(percCss, /@media\(max-width:560px\)\{[\s\S]*?\.reality-config-rail\{grid-auto-flow:row;grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/);
  assert.match(percCss, /grid-auto-columns:minmax\(max-content,1fr\)/);

  // symmetric left-edge fade overlay on .understanding-tabs
  assert.match(undCss, /\.understanding-tabs\[data-fade-left="1"\]::before\{[^}]*z-index:2/);
  assert.match(undCss, /\.understanding-tabs\[data-fade-right="1"\]::after\{[^}]*z-index:2/);

  // 2-col desktop CEP settings grid + full-span odd last child
  assert.match(cepCss, /\.cep-cap-settings-grid\s*\{\s*display:\s*grid;\s*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\);/);
  assert.match(cepCss, /\.cep-cap-settings-grid\s*>\s*:last-child:nth-child\(odd\)\s*\{\s*grid-column:\s*1\s*\/\s*-1;/);
  assert.match(cepCss, /@container cep-cap-card \(max-width: 560px\)\s*\{[\s\S]*?\.cep-cap-settings-grid\s*\{\s*grid-template-columns:\s*minmax\(0,\s*1fr\);/);

  // weather-source container query prevents select clipping
  assert.match(wxCss, /\.weather-source-settings\s*\{[^}]*container-type:\s*inline-size;\s*container-name:\s*weather-source;/);
  assert.match(wxCss, /@container weather-source \(max-width: 480px\)\s*\{\s*\.weather-source-grid/);

  // decision-current cap, 5th card span, dynamic dual-sided fade, active tab scrollIntoView
  assert.match(decCss, /\.decision-current\{[^}]*max-width:240px;overflow:hidden;text-overflow:ellipsis;/);
  assert.match(decCss, /\.decision-stats-five>\*:last-child:nth-child\(odd\)\{grid-column:1\/-1\}/);
  assert.match(decCss, /\.decision-tab-list\[data-fade-left="1"\]\[data-fade-right="1"\]/);
  assert.match(decJs, /function scrollActiveTabIntoView\(view\)/);
  assert.match(decJs, /function syncTabsOverflow\(\)/);

  // Runtime check on decision-page.js: tempo badge stays concise & setView scrolls active tab + sets fade flags
  let scrolledArgs = null;
  const tabList = {
    scrollWidth: 640,
    clientWidth: 320,
    scrollLeft: 120,
    dataset: {},
    addEventListener() {},
    removeEventListener() {},
  };
  const currentEl = { textContent: "", title: "" };
  const tempoBtn = {
    dataset: { decisionTab: "tempo" },
    setAttribute() {},
    classList: { toggle() {} },
    scrollIntoView(opts) { scrolledArgs = opts; },
  };
  const root = {
    dataset: {},
    innerHTML: "",
    addEventListener() {},
    removeEventListener() {},
    querySelector(sel) {
      if (sel === ".decision-tab-list") return tabList;
      if (sel === "[data-decision-current]") return currentEl;
      if (sel === '[data-decision-tab="tempo"]') return tempoBtn;
      return null;
    },
    querySelectorAll(sel) {
      if (sel === "[data-decision-tab]") return [tempoBtn];
      return [];
    },
  };
  const win = {
    addEventListener() {},
    removeEventListener() {},
    matchMedia: () => ({ matches: false }),
    requestAnimationFrame: fn => fn(),
  };
  const ctx = vm.createContext({
    window: win,
    document: { documentElement: { dataset: {} }, body: { classList: { contains: () => false } } },
    globalThis: win,
    console,
    Math, Date, JSON, Object, Array, Map, Set, RegExp, Number, String, Boolean, Promise,
  });
  ctx.window = win;
  win.window = win;
  vm.runInContext(decJs, ctx, { filename: "decision-page.js" });
  win.CompanionDecisionPage.mount(root, {});
  win.CompanionDecisionPage.updateReplyStatus({
    settings: {
      group_wakeup_enabled: true,
      group_debounce_enabled: true,
      group_debounce_preset: "smart_natural",
      group_wakeup_cold_group_enabled: false,
    },
  });
  win.CompanionDecisionPage.setView("tempo");
  assert.equal(currentEl.textContent, "群聊防抖 · 智能自然 · 冷群 · 关闭");
  assert.equal(currentEl.title, currentEl.textContent);
  assert.deepEqual({ ...scrolledArgs }, { behavior: "smooth", inline: "center", block: "nearest" });
  assert.equal(tabList.dataset.fadeLeft, "1");
  assert.equal(tabList.dataset.fadeRight, "1");
  win.CompanionDecisionPage.unmount();

  // host-options-select desktop 320px & mobile 100% + 44px
  assert.match(hostCss, /\.host-options-select\s*\{[^}]*max-width:\s*320px;/);
  assert.match(hostCss, /@media \(max-width: 760px\)\s*\{\s*\.host-options-select\s*\{\s*max-width:\s*none;\s*width:\s*100%;\s*min-height:\s*44px;\s*\}/);

  // mobile touch comfort 40px on perception pills/buttons
  assert.match(percCss, /\.perception-jump-pill\{min-height:40px\}/);
  assert.match(semCss, /\.perception-summary-pill\{flex:none;min-height:40px;/);
  assert.match(semCss, /\.perception-board-open\{min-height:40px;/);
});

test("concentric radii, mobile touch targets, WCAG AA contrast, and concise select copy across subpages", () => {
  const textCss = read("pages/陪伴小屋/text-page.css");
  const pricingCss = read("pages/陪伴小屋/pricing-workbench.css");
  const quotaCss = read("pages/陪伴小屋/quota-workbench.css");
  const appearCss = read("pages/陪伴小屋/appearance-page.css");
  const maintCss = read("pages/陪伴小屋/maintenance-page.css");
  const semJs = read("pages/陪伴小屋/semantic-page.js");
  const replyJs = read("pages/陪伴小屋/reply-page.js");
  const exprCss = read("pages/陪伴小屋/expression-config.css");
  const learnCss = read("pages/陪伴小屋/learning-hub.css");
  const outCss = read("pages/陪伴小屋/output-page.css");

  // concentric .qq-chat (16px) -> .qq-bubble (8px) & .qq-voice (8px)
  assert.match(textCss, /\.text-hero-preview\.is-chat\{[^}]*border-radius:var\(--r-xl\)\}/);
  assert.match(textCss, /\.qq-chat\{[^}]*border-radius:var\(--r-lg\)/);
  assert.match(textCss, /\.qq-bubble\{[^}]*border-radius:var\(--r-sm\)\s+var\(--r-2xs\)\s+var\(--r-sm\)\s+var\(--r-sm\)/);
  assert.match(textCss, /\.qq-voice\{[^}]*border-radius:var\(--r-sm\)/);

  // mobile touch targets >= 40px in pricing & quota workbenches
  assert.match(pricingCss, /@media \(max-width: 760px\), \(pointer: coarse\)[\s\S]*?\.pw-seg button\s*\{[^}]*min-height:\s*40px;\s*min-width:\s*40px;/);
  assert.match(pricingCss, /@media \(max-width: 760px\), \(pointer: coarse\)[\s\S]*?\.pw-link-btn\s*\{[^}]*min-height:\s*40px;\s*min-width:\s*40px;/);
  assert.match(quotaCss, /@media \(max-width: 760px\), \(pointer: coarse\)[\s\S]*?\.qw-unit-switch button\s*\{[^}]*min-height:\s*40px;\s*min-width:\s*40px;/);
  assert.match(quotaCss, /@media \(max-width: 760px\), \(pointer: coarse\)[\s\S]*?\.qw-threshold-trigger\s*\{[^}]*min-height:\s*40px;\s*min-width:\s*40px;/);

  // amber section badge uses --t-warn-ink (6.38:1 in courtyard, >=5.4:1 all light, >=9.9:1 dark)
  assert.match(appearCss, /\.ap-section-number\.amber\{background:var\(--t-warn-ink\);color:var\(--t-text-invert\)\}/);

  // .maint-external-source & children constrained to min-width: 0; max-width: 100%
  assert.match(maintCss, /\.maint-external-source\s*\{[^}]*min-width:\s*0;\s*max-width:\s*100%;/);
  assert.match(maintCss, /\.maint-token-source-note\s*>\s*span\s*\{\s*min-width:\s*0;\s*overflow-wrap:\s*anywhere;\s*\}/);
  assert.match(maintCss, /\.maint-memory-linkage\s*\{[^}]*min-width:0;\s*max-width:100%;/);

  // concise select option copy
  assert.match(semJs, /\["auto","自动选择（多模态优先）"\]/);
  assert.match(semJs, /\["decision_multimodal","仅多模态判断模型"\]/);
  assert.match(semJs, /\["vlm","仅视觉对话模型"\]/);
  assert.match(semJs, /\["decision_text","仅纯文本判断模型"\]/);
  assert.match(replyJs, /timed:\s*"限时等待（超时送入）"/);
  assert.match(replyJs, /infinite:\s*"无限防抖（等补文字\/满8张）"/);
  assert.match(replyJs, /close_whisper:\s*"贴耳温润降齿音"/);
  assert.match(replyJs, /binaural_ear:\s*"双耳 3D 立体声"/);
  assert.match(replyJs, /voice_bubble_mono_safe:\s*"QQ 语音条（单声道）"/);
  assert.match(replyJs, /stereo_file:\s*"立体声 MP3 文件"/);

  // remove resting opacity contrast fades
  assert.match(exprCss, /\.reply-preview-position-tag\.is-unavailable\{border-style:dashed;color:var\(--t-text-soft\)\}/);
  assert.doesNotMatch(exprCss, /\.reply-preview-position-tag\.is-unavailable\{[^}]*opacity/);
  assert.match(learnCss, /\.lh-signal-filter span\{font-variant-numeric:tabular-nums;opacity:1\}/);
  assert.match(learnCss, /\.learning-review-workspace \.lh-review-filters button span\{margin-inline-start:var\(--sp-1\);opacity:1;font-variant-numeric:tabular-nums\}/);
  assert.match(outCss, /\.output-works-chip b\{[^}]*opacity:1\}/);
  assert.match(outCss, /\.output-work-bookplate-seal\{[^}]*opacity:1;/);
});
