"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = (...parts) => fs.readFileSync(path.join(PAGE_DIR, ...parts), "utf8");
const readRepo = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));

test("Group 1: Lucide icon hydration excludes rendered <svg> and scopes virtual root across subpages", () => {
  const scopedFiles = [
    "decision-page.js", "workbench-page.js", "laya-control-center.js", "reply-page.js",
    "models-page.js", "output-page.js", "phone-setup.js", "phone-usage.js",
    "self-review-page.js", "semantic-page.js", "maintenance-page.js",
    "native-extension-panel.js", "home-environment.js", "image-materials-page.js",
    "expression-signals-page.js", "learning-overview.js", "learning-review-page.js",
    "reality-access.js", "role-profile-draft.js", "role-profile-migration.js",
    "screen-access.js", "self-relationship.js", "state-page.js",
    "understanding-page.js", "brand-icon.js",
  ];
  for (const file of scopedFiles) {
    const src = readPage(file);
    assert.doesNotMatch(
      src,
      /createIcons\s*\(\s*\)|createIcons\s*\(\s*\{\s*attrs\s*:/,
      `${file} must not invoke unscoped full-document lucide.createIcons`
    );
    assert.doesNotMatch(
      src,
      /createIcons\s*\(\s*\{\s*nodes\s*:[^}]*querySelectorAll\s*\??\.\s*\(\s*["']\[data-lucide\]["']\s*\)/,
      `${file} must not pass raw [data-lucide] nodes without :not(svg) filtering`
    );
    assert.match(
      src,
      /\[data-lucide\]:not\(svg\)/,
      `${file} must filter unrendered placeholders via [data-lucide]:not(svg)`
    );
  }

  // Runtime proof: decision-page onGroupInput never scans #groupParticipationConfigWorkspace or touches existing SVGs.
  const decisionSrc = readPage("decision-page.js");
  const touchedSelectors = [];
  const createIconRoots = [];
  const makePanel = view => ({
    dataset: { decisionPanel: view },
    innerHTML: "",
    hidden: false,
    querySelectorAll(sel) {
      touchedSelectors.push(`${view}:${sel}`);
      return sel === "[data-lucide]:not(svg)" ? [{ tagName: "I", name: "check" }] : [];
    },
  });
  const panels = new Map(["overview", "response", "tempo", "safety", "guard", "group"].map(v => [v, makePanel(v)]));
  let participationScanned = false;
  const listeners = new Map();
  const root = {
    innerHTML: "",
    dataset: {},
    querySelector(sel) {
      const m = sel.match(/^\[data-decision-panel="([^"]+)"\]$/);
      if (m) return panels.get(m[1]) || null;
      if (sel === "[data-decision-current]") return { textContent: "" };
      if (sel === "#groupParticipationConfigWorkspace") {
        return {
          querySelectorAll() { participationScanned = true; return []; },
          companionConfigEditor: { setVisibleGroups() {} },
        };
      }
      return null;
    },
    querySelectorAll(sel) {
      if (sel === "[data-decision-panel]") return [...panels.values()];
      return [];
    },
    addEventListener(type, fn) {
      const list = listeners.get(type) || [];
      list.push(fn);
      listeners.set(type, list);
    },
    removeEventListener(type, fn) {
      listeners.set(type, (listeners.get(type) || []).filter(item => item !== fn));
    },
  };
  const win = {
    CompanionProduct: { bridgeFor: async () => ({ apiGet: async () => ({}), apiPost: async () => ({}) }), unwrap: v => v },
    lucide: {
      createIcons(opts) {
        assert.ok(opts?.root && typeof opts.root.querySelectorAll === "function", "createIcons must receive scoped virtual root");
        const passed = opts.root.querySelectorAll("[data-lucide]");
        createIconRoots.push(passed);
      },
    },
  };
  vm.runInNewContext(decisionSrc, { window: win });
  win.CompanionDecisionPage.mount(root, { scopeKind: "group", groupSettingsMarkup: "" });
  touchedSelectors.length = 0;
  createIconRoots.length = 0;

  // Simulate blur/change inside #groupParticipationConfigWorkspace
  const changeHandlers = listeners.get("change") || [];
  for (const fn of changeHandlers) {
    fn({ target: { closest: s => (s.includes("#groupParticipationConfigWorkspace") ? {} : null) } });
  }
  assert.equal(participationScanned, false, "blur/change inside groupParticipationConfigWorkspace must never scan its SVGs");
  assert.ok(touchedSelectors.every(s => s.endsWith(":[data-lucide]:not(svg)")), "only :not(svg) selectors should run");
  assert.ok(touchedSelectors.every(s => s.startsWith("overview:") || s.startsWith("group:")), "only group/overview summary panels re-render on group input");
  assert.match(readPage("workbench.css"), /button>svg\[data-lucide\],\s*button>\[data-lucide\]\{pointer-events:none\}/);
  assert.match(readPage("decision-page.js"), /\(harassment\.data\.entries \|\| \[\]\)\.length/);
  win.CompanionDecisionPage.unmount();
});

test("Group 2: Models/Voice/Image/Laya details animation gating, touch targets, scope prefix, and undefined guards", () => {
  const modelsCss = readPage("models-page.css");
  const modelsJs = readPage("models-page.js");
  const replyJs = readPage("reply-page.js");
  const pricingCss = readPage("pricing-workbench.css");
  const quotaCss = readPage("quota-workbench.css");

  // Transient .is-just-opened gating on <details> reveal animations (no unconditional [open] blink on innerHTML rerender)
  assert.doesNotMatch(modelsCss, /\.model-laya-advanced-fold\[open\]>:not\(summary\)\{animation:/);
  assert.doesNotMatch(modelsCss, /\.model-imgr-ext\[open\] \.model-imgr-body\{animation:/);
  assert.match(modelsCss, /\.model-laya-advanced-fold\[open\]\.is-just-opened>:not\(summary\)\{animation:model-laya-details-reveal/);
  assert.match(modelsCss, /\.model-imgconfig \.model-imgr-ext\[open\]\.is-just-opened \.model-imgr-body\{animation:model-panel-in/);
  assert.match(modelsCss, /\.model-img-route-details\[open\]\.is-just-opened>:not\(summary\)/);
  assert.match(modelsJs, /handleDetailsToggle/);
  assert.match(modelsJs, /handleDetailsAnimationEnd/);
  assert.match(modelsJs, /is-just-opened/);

  // No downgrading @media(pointer:coarse) 40px/38px block in models-page.css; >=44px mobile controls across models/pricing/quota
  assert.doesNotMatch(modelsCss, /@media\(pointer:coarse\)\{\s*\.model-voice-fb-op\{min-width:40px/);
  assert.match(modelsCss, /\.model-voice-chain-node\{[^}]*flex-wrap:wrap/);
  assert.match(modelsCss, /\.model-voice-chain-node em\{[^}]*white-space:nowrap/);
  assert.match(pricingCss, /@media \(max-width: 760px\), \(pointer: coarse\)[\s\S]*?\.pw-day-pill \{[\s\S]*?min-height: 44px/);
  assert.match(quotaCss, /@media \(max-width: 760px\), \(pointer: coarse\)[\s\S]*?\.qw-threshold-trigger \{[\s\S]*?min-height: 44px/);

  // No duplicate "私聊 · 私聊" prefix in voiceWindowScopeLabel
  const scopeMatch = modelsJs.match(/const voiceWindowScopeLabel = \(\) => \{[\s\S]*?\n  \};/);
  assert.ok(scopeMatch, "voiceWindowScopeLabel helper must exist");
  const makeScopeFn = (target, label) => {
    const sandbox = { window: { CompanionProduct: { target: () => target, targetLabel: () => label } } };
    vm.runInNewContext(`${scopeMatch[0]}; this.run = voiceWindowScopeLabel;`, sandbox);
    return sandbox.run();
  };
  assert.equal(makeScopeFn({ scope_kind: "private" }, "私聊 阿澈"), "私聊 阿澈");
  assert.equal(makeScopeFn({ scope_kind: "group" }, "群聊 读书群"), "群聊 读书群");
  assert.equal(makeScopeFn({ scope_kind: "private" }, "阿澈"), "私聊 · 阿澈");
  assert.equal(makeScopeFn({ scope_kind: "private" }, ""), "当前私聊窗口");

  // Guard undefineds in models-page.js and undefined in reply-page.js choiceText
  assert.doesNotMatch(modelsJs, /v\.data\.timeout_seconds \+ "s"/);
  assert.match(modelsJs, /Number\.isFinite\(Number\(v\.data\.timeout_seconds\)\) \? `\$\{v\.data\.timeout_seconds\}s` : "—"/);
  assert.match(replyJs, /const choiceText = \(name, value\) => choices\[name\]\?\.\[value\] \?\? \(value != null && value !== "" \? String\(value\) : "默认"\);/);
});

test("Group 3: Workbench & Laya 3-option segmented controls, touch targets, and inline ⓘ label flow", () => {
  const wbCss = readPage("workbench.css");
  const layaCss = readPage("laya-control-center.css");
  const presetsCss = readPage("experience-presets.css");

  assert.match(wbCss, /\.wb-label\{\s*display:block;/);
  assert.match(readPage("self-page.css"), /\.self-page \.wb-journal \.wb-field-main>\.wb-label\{[^}]*display:block;/);
  assert.match(wbCss, /\.wb-segmented:has\(>\.wb-segmented-option:nth-child\(3\):last-child\)\{[\s\S]*?grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/);
  assert.match(wbCss, /\.wb-field:has\([^)]*\.wb-segmented:has\(>\.wb-segmented-option:nth-child\(3\)\)/);
  assert.match(wbCss, /\.wb-quote-remove\{position:relative;width:44px;height:44px/);
  assert.match(wbCss, /\.wb-gallery-remove::after[\s\S]*?inset:-6px/);
  assert.match(layaCss, /\.laya-hub-breaker-reset-btn\{min-height:44px/);
  assert.match(layaCss, /\.laya-hub-auto-seg\{display:grid;grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/);
  assert.match(presetsCss, /\.qs-exp-dialog-close\{\s*width:44px;\s*height:44px;/);
});

test("Group 4: Layer Inspector localizes ignored_legacy, includes it in issue count/filter, renders diff badge & mobile stacked cards", async () => {
  const layersJs = readPage("layers-page.js");
  const layersCss = readPage("layers-page.css");

  const requests = [];
  const listeners = new Map();
  let html = "";
  const root = {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(v) { html = v; },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type) { listeners.delete(type); },
    querySelector() { return null; },
  };
  const win = {
    CompanionProduct: {
      request(method, route, body) {
        return new Promise((resolve, reject) => requests.push({ method, route, body, resolve, reject }));
      },
    },
  };
  vm.runInNewContext(layersJs, {
    window: win,
    document: { body: { appendChild() {} }, createElement: () => ({ click() {}, remove() {} }) },
    console, setTimeout, clearTimeout, Promise, Object, Array, Map, Set, JSON, Date, Number, String, Boolean, Math, Error,
    crypto: { randomUUID: () => "op-v9" },
  });

  win.CompanionLayersPage.mount(root);
  requests[0].resolve({
    summary: { total: 4, active: 1, orphaned: 1, legacy_duplicate: 0, ignored_legacy: 1, empty_ghost: 1 },
    layers: [
      { target_key: "k-active", layer: "installation", display_name: "全局默认", field_count: 1, groups: ["budget"], revision: 1, protected: true, status: "active" },
      { target_key: "k-orphan", layer: "window", role_id: "r1", role_name: "林晚", display_name: "群聊 100", field_count: 1, groups: ["proactive"], revision: 2, protected: false, status: "orphaned" },
      { target_key: "k-legacy", layer: "window", role_id: "r1", role_name: "林晚", display_name: "旧窗口覆盖", field_count: 2, groups: ["proactive"], revision: 2, protected: false, status: "ignored_legacy", status_reason: "已被上级配置接管" },
      { target_key: "k-ghost", layer: "window", role_id: "r1", role_name: "林晚", display_name: "空壳窗口", field_count: 0, groups: [], revision: 1, protected: false, status: "empty_ghost" },
    ],
  });
  await flush();

  assert.match(root.innerHTML, /已失效旧覆盖/);
  assert.doesNotMatch(root.innerHTML, />ignored_legacy</);
  assert.match(root.innerHTML, /异常与旧层 \(2\)/);

  // Switch filter to issues -> ignored_legacy remains visible
  const click = (selector, dataset = {}) => {
    const node = { dataset, matches: () => false, closest: s => (s === selector ? node : null) };
    listeners.get("click")?.({ target: node });
  };
  click("[data-layers-filter]", { layersFilter: "issues" });
  assert.match(root.innerHTML, /旧窗口覆盖/);
  assert.match(root.innerHTML, /群聊 100/);
  assert.doesNotMatch(root.innerHTML, /空壳窗口/);

  // Inspect diff -> field-level ignored_legacy badge + data-label attrs for mobile cards
  click("[data-layers-diff]", { layersDiff: "k-legacy" });
  const diffReq = requests.find(r => r.route === "config/layers/diff");
  diffReq.resolve({
    target_key: "k-legacy", layer: "window", revision: 2, field_count: 1,
    fields: [{ field_id: "proactive.private_enabled", value: true, fallback_value: false, fallback_source: "role", registered: true, status: "ignored_legacy", status_reason: "已被角色层接管" }],
  });
  await flush();
  assert.match(root.innerHTML, /已被上级覆盖/);
  assert.match(root.innerHTML, /data-label="配置分组与字段"/);
  assert.match(root.innerHTML, /data-label="本层覆盖值"/);
  assert.match(root.innerHTML, /data-label="删除后恢复为"/);

  // Mobile stacked card rules & 44px touch targets
  assert.match(layersCss, /@media \(max-width:700px\)[\s\S]*?\.layers-diff-table td::before\{[\s\S]*?content:attr\(data-label\)/);
  assert.match(layersCss, /\.layers-filter-btn,\s*\.role-context-layers-link[\s\S]*?min-height:44px/);
  win.CompanionLayersPage.unmount();
});

test("Group 5: Maintenance Light WCAG AA overrides, raw token copy cleanup, and Contact/Self touch targets", () => {
  const maintCss = readPage("maintenance-page.css");
  const contactJs = readPage("contact-page.js");
  const configEditorJs = readPage("config-editor.js");
  const soulJs = readPage("soul-panel.js");
  const contactCss = readPage("contact-page.css");
  const selfCss = readPage("self-page.css");

  assert.match(maintCss, /:root:not\(\[data-theme="night"\]\):not\(\[data-theme="walnut"\]\):not\(\[data-theme="dark"\]\) \.maint-cache-panel,[\s\S]*?--maint-token-series-1:/);
  assert.match(maintCss, /:root:not\(\[data-theme="night"\]\):not\(\[data-theme="walnut"\]\):not\(\[data-theme="dark"\]\) \.maint-cache-panel,[\s\S]*?--maint-token-series-3:\s*var\(--t-warn-ink/);
  assert.match(maintCss, /:root:not\(\[data-theme="night"\]\):not\(\[data-theme="walnut"\]\):not\(\[data-theme="dark"\]\) \.maint-cache-panel \[data-part="write"\]/);
  assert.match(maintCss, /:root:not\(\[data-theme="night"\]\):not\(\[data-theme="walnut"\]\):not\(\[data-theme="dark"\]\) \.maint-cache-panel \[data-part="system"\]/);

  assert.doesNotMatch(contactJs, /（round_guidance）|在 round_guidance 中/);
  assert.doesNotMatch(configEditorJs, /在主动联系 round_guidance 中/);
  assert.doesNotMatch(soulJs, /当前关闭（role\.soul\.profile_enabled = false）/);
  assert.match(soulJs, /当前关闭（尚未启用自动画像驱动）/);
  // Keep search alias intact
  assert.match(soulJs, /field:\s*"role\.soul\.profile_enabled"/);

  assert.match(contactCss, /\.ct-purpose-guidance-control select[\s\S]*?min-height:44px/);
  assert.match(selfCss, /@media \(max-width:760px\), \(pointer:coarse\)\{\s*\.sticker,/);
});

test("Group 6: Standalone workspaces body bg, member-dialog viewport positioning, diary initialTab/backfill, and touch targets", () => {
  const personaCss = readRepo("pages", "人物设定工坊", "style.css");
  const designerCss = readRepo("pages", "新的她", "style.css");
  const identityCss = readRepo("pages", "关系与权限", "style.css");
  const identityJs = readRepo("pages", "关系与权限", "member-editor.js");
  const hostCss = readRepo("pages", "宿主管理", "style.css");
  const lifeJs = readRepo("pages", "日记与生活", "app.js");
  const lifeCss = readRepo("pages", "日记与生活", "style.css");

  // Opaque body background in persona & designer (completes P0 striped-seam fix)
  assert.match(personaCss, /body \{[^}]*background: var\(--page\)/);
  assert.match(designerCss, /body\{[^}]*background:var\(--page\)/);

  // Member dialog viewport positioning + preventScroll + search clear button dedupe
  assert.match(identityJs, /getHostViewport/);
  assert.match(identityJs, /companion-viewport-change/);
  assert.match(identityJs, /close\.focus\?\.\(\{preventScroll: true\}\)/);
  assert.match(identityCss, /#directory-search::-webkit-search-cancel-button/);
  assert.match(identityCss, /\.member-dialog-host\.is-viewport-positioned/);
  assert.match(identityCss, /@media \(max-width: 760px\), \(pointer: coarse\)[\s\S]*?\.member-icon-button/);

  // Diary initialTab + backfill out-of-range immediate validation + single-line backfill chips
  assert.match(lifeJs, /const VALID_TABS = \["archive", "reading", "sleep", "receipts"\]/);
  assert.match(lifeJs, /applyInitialTab\(bridge\?\.getContext\?\.\(\)\?\.tab\)/);
  assert.match(lifeJs, /\$\("editor-form"\)\.noValidate = action === "backfill"/);
  assert.match(lifeJs, /if \(minDate && chosen < minDate\) \{[\s\S]*?errorBox\.textContent = errors\.journal_trigger_too_old;[\s\S]*?submit\.disabled = true/);
  assert.match(lifeCss, /\.backfill-chip \{[\s\S]*?white-space: nowrap;/);

  // Host topology-role-heading mobile touch target
  assert.match(hostCss, /\.topology-role-heading \{ min-height: 44px/);
  assert.match(personaCss, /\.ctx-pill,[\s\S]*?\.flow-line \.seg-btn[\s\S]*?min-height: 44px/);
  assert.match(designerCss, /@media\(max-width:760px\),\(pointer:coarse\)\{[^}]*\.mode-switch button/);
});
