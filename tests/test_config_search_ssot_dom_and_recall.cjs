"use strict";
/**
 * Tiers 2, 3, and 4 Automated CI Search Contract:
 *  - Tier 2: DOM Parity Gate & CollapsibleStateRegistry (<details> persistence)
 *  - Tier 3: Multi-Mode Jump Target Gate (litePerformanceMode cold-start 0-blackout,
 *            full view, simplePrivate + simplePrivateShowGroup, railHidden banner,
 *            and exact jump targets for all temperature/streaming/runtime config keys)
 *  - Tier 4: Bilingual / Colloquial / Dotted-Key / Option-Value Recall Gate
 */

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const REPO_ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(REPO_ROOT, "pages", "陪伴小屋");
const readPage = file => fs.readFileSync(path.join(PAGE_DIR, file), "utf8");

function buildFullSearchSandbox({ loadStaticCatalog = true, liteMode = false, railHidden = [] } = {}) {
  const location = { hash: "", pathname: "/", search: "" };
  const bannersInserted = [];
  const shellPanelBody = {
    classList: { contains: cls => cls === "shell-panel-body" },
    insertAdjacentHTML(_pos, html) { bannersInserted.push(html); },
  };
  const shellPanel = {
    querySelector: sel => {
      if (sel.includes("shell-panel-body")) return shellPanelBody;
      return null;
    },
    insertAdjacentHTML(_pos, html) { bannersInserted.push(html); },
  };
  const toastNode = { textContent: "", classList: { add() {}, remove() {} } };
  const docListeners = new Map();
  const document = {
    hidden: false,
    head: { appendChild() {} },
    body: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} }, appendChild() {} },
    documentElement: { dataset: {} },
    addEventListener(type, fn) {
      if (!docListeners.has(type)) docListeners.set(type, []);
      docListeners.get(type).push(fn);
    },
    removeEventListener() {},
    querySelector: sel => {
      if (sel === "#toast") return toastNode;
      if (sel === "#shellPanel") return shellPanel;
      return null;
    },
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, appendChild() {} }),
  };
  const catalogRequests = [];
  const scheduledIdle = [];
  const win = {
    document,
    location,
    history: { replaceState() {}, pushState() {} },
    addEventListener() {},
    removeEventListener() {},
    scrollTo() {},
    requestIdleCallback(fn) { scheduledIdle.push(fn); },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionWorkbench: {
      escapeHTML: s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
    },
    CompanionProduct: {
      _scopeKind: "private",
      _viewMode: "full",
      _simplePrivateShowGroup: false,
      hosted: () => true,
      viewMode() { return this._viewMode; },
      simplePrivateShowGroup() { return this._simplePrivateShowGroup; },
      scopeKey: () => "ci-test",
      role: () => ({
        role_id: "role-1",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/reply",
        config_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/config",
        growth_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/growth",
      }),
      target() { return { target_id: "t1", scope_kind: this._scopeKind, bot_id: "b1" }; },
      roleTarget() { return { target_id: "t1", scope_kind: this._scopeKind, bot_id: "b1" }; },
      targets: () => [{
        target_id: "t1",
        scope_kind: "private",
        bot_id: "b1",
        roles: [{
          role_id: "role-1",
          reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/reply",
          config_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/config",
          growth_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/growth",
        }],
      }],
      roleLabel: () => "角色",
      accountLabel: () => "账号",
      targetLabel: () => "私聊",
      connection: () => ({ state: "connected", label: "已连接" }),
      manifest: { extensions: [], providers: [] },
      extension: () => null,
      provider: () => null,
      capability: () => null,
      workspace: () => "",
      statusLabel: () => "已连接",
      appearance: () => ({ theme: "warm", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      followLight: () => false,
      setAppearance: (_, v) => v,
      request: async (method, route) => {
        catalogRequests.push({ method, route });
        return null;
      },
    },
  };
  const ctx = vm.createContext({
    window: win, document, globalThis: win, location, history: win.history,
    console, structuredClone,
    setTimeout: fn => { scheduledIdle.push(fn); return { unref() {} }; },
    clearTimeout() {},
    requestAnimationFrame: cb => cb(),
    requestIdleCallback: win.requestIdleCallback,
    matchMedia: win.matchMedia,
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    crypto: { randomUUID: () => "ci-uuid-0001" },
    CSS: { escape: s => String(s).replace(/["\\]/g, "\\$&") },
    Event: class { constructor(type) { this.type = type; } },
    CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts?.detail; } },
    MutationObserver: class { observe() {} disconnect() {} },
    WeakMap, WeakSet, URLSearchParams, RegExp, Intl, Math, Date, JSON, Object, Array, Map, Set, Number, String, Boolean, Promise,
  });
  ctx.window = win;
  win.window = win;

  const files = [
    "shell.js",
    "page-guards.js",
    ...(loadStaticCatalog ? ["search-catalog.generated.js"] : []),
    "search-engine.js",
    "config-tiers.js",
    "workbench-page.js",
    "config-editor.js",
    "reply-page.js",
    "host-options-page.js",
    "state-maintenance.js",
    "memory-settings-section.js",
    "perception-native-page.js",
    "contact-page.js",
    "appearance-page.js",
    "expression-page.js",
    "learning-page.js",
    "quota-workbench.js",
    "models-page.js",
    "image-materials-page.js",
    "maintenance-page.js",
    "laya-control-center.js",
    "decision-page.js",
    "understanding-page.js",
    "role-profile-transfer.js",
    "soul-panel.js",
  ];
  for (const file of files) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }
  const appSrc = readPage("app.js");
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });

  if (liteMode) vm.runInContext("litePerformanceMode = true;", ctx);
  if (railHidden.length) vm.runInContext(`railHidden = ${JSON.stringify(railHidden)};`, ctx);

  return { ctx, win, document, catalogRequests, scheduledIdle, bannersInserted };
}

/* =========================================================================
 * Tier 2: DOM Parity & CollapsibleStateRegistry (<details> persistence)
 * ========================================================================= */
test("Tier 2: CollapsibleStateRegistry persists open <details> across host-options save paint() and search reveal", async () => {
  const { ctx, win } = buildFullSearchSandbox();
  const cs = win.CompanionCollapsibleState;
  assert.ok(cs && typeof cs.openAttr === "function", "CompanionCollapsibleState must be exposed on window");

  // Default closed when unseen
  assert.equal(cs.isOpen("host-options.voice-global", false), false);
  assert.equal(cs.openAttr("host-options.voice-global", false), "");

  // Simulate user expanding details OR search-jump expandAncestorDetails
  const fakeDetails = {
    tagName: "DETAILS",
    open: false,
    dataset: { collapsibleId: "host-options.voice-global" },
    getAttribute: k => (k === "data-collapsible-id" ? "host-options.voice-global" : null),
    closest: () => null,
    parentElement: null,
  };
  const didExpand = vm.runInContext("expandAncestorDetails", ctx)(fakeDetails);
  assert.equal(didExpand, true);
  assert.equal(fakeDetails.open, true);
  assert.equal(cs.isOpen("host-options.voice-global", false), true);
  assert.equal(cs.openAttr("host-options.voice-global", false), " open");

  // Verify host-options-page.js renders voice-global OPEN after state is recorded & includes super_poke_enabled
  const hostOptionsSrc = readPage("host-options-page.js");
  assert.match(hostOptionsSrc, /data-collapsible-id="host-options\.voice-global"/);
  assert.match(hostOptionsSrc, /data-search-key="poke\.super_poke_enabled"/);
  const hostEntries = win.CompanionHostOptionsPage.searchEntries();
  assert.ok(
    hostEntries.some(e => e.group === "poke" && e.field === "super_poke_enabled"),
    "poke.super_poke_enabled must be registered in CompanionHostOptionsPage.searchEntries()"
  );
});

test("Tier 2: models-page streamingPolicyCard and image-materials AlbumRetentionPolicy DOM parity", () => {
  const modelsSrc = readPage("models-page.js");
  assert.match(modelsSrc, /data-streaming-policy-card/);
  assert.match(modelsSrc, /data-global-default-field="background_streaming_policy"/);
  assert.match(modelsSrc, /data-collapsible-id="models\.image-advanced"/);

  const materialsSrc = readPage("image-materials-page.js");
  assert.match(materialsSrc, /data-collapsible-id="image-materials\.album-retention"/);
  assert.match(materialsSrc, /data-im-retention-field="enabled"/);
  assert.match(materialsSrc, /data-im-retention-field="max_age_days"/);
  assert.match(materialsSrc, /data-im-retention-field="max_images"/);
  assert.match(materialsSrc, /data-im-orphans-preview/);
  assert.match(materialsSrc, /data-im-orphans-cleanup/);

  const learningSrc = readPage("learning-page.js");
  assert.match(learningSrc, /data-search-key="role\.growth\.\$\{field\}"/);

  const memberSrc = fs.readFileSync(path.join(REPO_ROOT, "pages", "关系与权限", "member-editor.js"), "utf8");
  assert.match(memberSrc, /data-search-key/);
});

/* =========================================================================
 * Tier 3: Multi-Mode Jump Target & Cold-Start Zero-Blackout Gate
 * ========================================================================= */
test("Tier 3: litePerformanceMode cold start has ZERO search blackout before GET search/catalog", async () => {
  const { ctx, win, catalogRequests, scheduledIdle } = buildFullSearchSandbox({
    loadStaticCatalog: true,
    liteMode: true,
  });

  // Immediately on cold start (0 network requests fired!), static catalog MUST be hydrated
  assert.equal(catalogRequests.length, 0);
  assert.equal(win.CompanionSearchRegistry.getCatalogSource(), "static");
  const staticCatalog = win.CompanionSearchRegistry.getCatalog();
  assert.ok(staticCatalog && Array.isArray(staticCatalog.plugin_config) && staticCatalog.plugin_config.length > 100);
  assert.ok(Array.isArray(staticCatalog.native_extensions) && staticCatalog.native_extensions.length === 3);

  // Search works immediately in litePerformanceMode with zero blackout
  const entries = vm.runInContext("searchableConfigEntries()", ctx);
  assert.ok(entries.length >= 600, `Expected full cold-start search index (>=600), got ${entries.length}`);

  const staticSchemaPaths = new Set(staticCatalog.plugin_config.map(i => i.path));
  const preReplyHits = vm.runInContext('rankedSearchResults("启用回复前表情")', ctx);
  assert.equal(preReplyHits[0]?.entry?.field, "qq_pre_reply_reaction.enabled");
  if (staticSchemaPaths.has("runtime.post_reply_sticker_enabled")) {
    const stickerHits = vm.runInContext('rankedSearchResults("回复后表情")', ctx);
    assert.equal(stickerHits[0]?.entry?.field, "runtime.post_reply_sticker_enabled");
  }

  // And warmSearchCatalogWhenIdle MUST NOT be blocked by litePerformanceMode anymore!
  vm.runInContext("warmSearchCatalogWhenIdle()", ctx);
  assert.ok(scheduledIdle.length > 0, "warmSearchCatalogWhenIdle must schedule hydration even in litePerformanceMode");
  for (const fn of scheduledIdle) fn();
  assert.ok(
    catalogRequests.some(r => r.method === "GET" && r.route === "search/catalog"),
    "idle warmer must request live GET search/catalog in litePerformanceMode"
  );
});

test("Tier 3: multi-mode jump accuracy (temperature, streaming, runtime config keys, simplePrivate, railHidden)", () => {
  const { ctx, win, bannersInserted } = buildFullSearchSandbox({
    loadStaticCatalog: true,
    railHidden: ["models", "output"],
  });
  const schemaPaths = new Set((win.CompanionSearchRegistry.getCatalog()?.plugin_config || []).map(i => i.path));
  const entries = vm.runInContext("searchableConfigEntries()", ctx);
  const findEntry = pred => entries.find(pred);

  // 1. Temperature & streaming route directly to live controls with zero wrong toast
  const convTemp = findEntry(r => r.entry.field === "conversation_temperature");
  assert.ok(convTemp, "conversation_temperature entry must exist");
  assert.equal(convTemp.location.tab, "models");
  assert.equal(convTemp.location.modelsTab, "fn");
  assert.match(convTemp.location.selector, /data-global-default-field="conversation_temperature"/);
  assert.equal(convTemp.location.hostConfigHint, undefined);

  const bgLock = findEntry(r => r.entry.field === "background_temperature_locked");
  assert.ok(bgLock, "background_temperature_locked entry must exist");
  assert.match(bgLock.location.selector, /data-global-default-field="background_temperature_locked"/);
  assert.equal(bgLock.location.hostConfigHint, undefined);

  const bgStream = findEntry(r => r.entry.field === "background_streaming_policy");
  assert.ok(bgStream, "background_streaming_policy entry must exist");
  assert.equal(bgStream.location.tab, "models");
  assert.match(bgStream.location.selector, /data-global-default-field="background_streaming_policy"/);
  assert.equal(bgStream.location.hostConfigHint, undefined);

  // 2. Runtime config keys route to their real semantic pages
  const talkVal = findEntry(r => r.entry.field === "group_talk_value");
  assert.ok(talkVal);
  assert.equal(talkVal.location.tab, "decision");
  assert.equal(talkVal.location.decisionView, "tempo");

  const autoQuote = findEntry(r => r.entry.field === "group_auto_quote_policy");
  assert.ok(autoQuote);
  assert.equal(autoQuote.location.tab, "expression");
  assert.equal(autoQuote.location.expressionModule, "expression-platform");

  if (schemaPaths.has("runtime.post_reply_sticker_enabled")) {
    const sticker = findEntry(r => r.entry.field === "runtime.post_reply_sticker_enabled");
    assert.ok(sticker);
    assert.equal(sticker.location.tab, "decision");
    assert.equal(sticker.location.decisionView, "laya");
    assert.match(sticker.location.selector, /runtime\.post_reply_sticker_enabled/);
    assert.doesNotMatch(String(sticker.location.hostConfigHint || ""), /任务槽位上限/);
  }

  if (schemaPaths.has("runtime.tool_result_compaction_preset")) {
    const compaction = findEntry(r => r.entry.field === "runtime.tool_result_compaction_preset");
    assert.ok(compaction);
    assert.equal(compaction.location.tab, "decision");
    assert.equal(compaction.location.decisionView, "tempo");
    assert.equal(compaction.location.cottageControl, true);
    assert.equal(compaction.location.hostConfigHint, undefined);
  }

  if (schemaPaths.has("runtime.group_tool_discovery_enabled")) {
    const discovery = findEntry(r => r.entry.field === "runtime.group_tool_discovery_enabled");
    assert.ok(discovery);
    assert.equal(discovery.location.tab, "decision");
    assert.equal(discovery.location.decisionView, "tempo");
  }

  // 3. railHidden search jump banner appears when target tab is hidden in rail
  const shown = vm.runInContext('showRailHiddenSearchBanner("models")', ctx);
  assert.equal(shown, true);
  assert.ok(
    bannersInserted.some(h => h.includes("data-search-rail-hidden-banner") && h.includes("此页面已在左栏隐藏")),
    "railHidden search jump must display dismissible rail-hidden notice banner"
  );

  // 4. simplePrivate default vs full (and optional simplePrivateShowGroup when shell supports it)
  vm.runInContext('window.CompanionProduct._viewMode = "simple_private"; window.CompanionProduct._simplePrivateShowGroup = false;', ctx);
  assert.equal(vm.runInContext('isCollapsedBySimplePrivate("decision")', ctx), true);
  if (typeof win.CompanionShell?.simplePrivateHiddenSections === "function") {
    vm.runInContext('window.CompanionProduct._simplePrivateShowGroup = true;', ctx);
    assert.equal(vm.runInContext('isCollapsedBySimplePrivate("decision")', ctx), false);
  }
  vm.runInContext('window.CompanionProduct._viewMode = "full";', ctx);
  assert.equal(vm.runInContext('isCollapsedBySimplePrivate("decision")', ctx), false);
});

/* =========================================================================
 * Tier 4: Bilingual / Colloquial / Dotted-Key / Option-Value Recall Gate
 * ========================================================================= */
test("Tier 4: golden bilingual, colloquial, dotted-key, and option-value recall suite", () => {
  const { ctx, win } = buildFullSearchSandbox({ loadStaticCatalog: true });
  const schemaPaths = new Set((win.CompanionSearchRegistry.getCatalog()?.plugin_config || []).map(i => i.path));
  const topHits = (query, limit = 5) =>
    vm.runInContext(`rankedSearchResults(${JSON.stringify(query)})`, ctx)
      .filter(r => r.kind === "setting")
      .slice(0, limit)
      .map(r => ({ group: r.entry.group, field: r.entry.field, label: r.entry.label, score: r.score }));

  const cases = [
    // Exact Top-1 assertions
    { query: "启用回复前表情", expectField: "qq_pre_reply_reaction.enabled", maxRank: 1 },
    { query: "回复后表情", expectField: "runtime.post_reply_sticker_enabled", maxRank: 1, requiresSchemaPath: "runtime.post_reply_sticker_enabled" },
    { query: "保守无损", expectField: "runtime.tool_result_compaction_preset", maxRank: 1, requiresSchemaPath: "runtime.tool_result_compaction_preset" },
    { query: "无 Laya 自然看群", expectField: "group_natural_view_without_laya_enabled", maxRank: 1 },
    { query: "看群活跃度", expectField: "group_talk_value", maxRank: 1 },
    { query: "概率引用", expectField: "group_auto_quote_policy", maxRank: 1 },
    { query: "孤儿图片", expectField: "orphans", expectGroup: "album.retention", maxRank: 1 },
    { query: "五连戳", expectField: "super_poke_enabled", maxRank: 1 },
    { query: "生图下载代理", expectField: "network.download_proxy", maxRank: 1 },
    { query: "后台流式", expectField: "background_streaming_policy", maxRank: 1 },
    { query: "对话温度", expectField: "conversation_temperature", maxRank: 1 },
    { query: "后台温度锁0", expectField: "background_temperature_locked", maxRank: 1 },
    { query: "本地世界书", expectField: "import_enabled", maxRank: 1 },
    { query: "记忆归属", expectField: "ownership_mode", maxRank: 1 },
    { query: "私聊打断", expectField: "private_interrupt_mode", maxRank: 1 },
    { query: "role.soul.profile_enabled", expectField: "role.soul.profile_enabled", maxRank: 1 },
    { query: "model.budget.daily_token_soft_limit", expectField: "daily_token_soft_limit", expectGroup: "budget", maxRank: 1 },
    { query: "按需加载工具", expectField: "runtime.group_tool_discovery_enabled", maxRank: 1, requiresSchemaPath: "runtime.group_tool_discovery_enabled" },
    // Top-3 recall assertions
    { query: "注意力漂移", expectField: "attention_drift_level", maxRank: 3 },
    { query: "话题锚定", expectField: "attention_anchor_policy", maxRank: 3 },
    { query: "相册保留", expectField: "enabled", expectGroup: "album.retention", maxRank: 3 },
    { query: "本地超分", expectField: "mode", expectGroup: "output.postprocess", maxRank: 3 },
    { query: "Real-ESRGAN", expectField: "mode", expectGroup: "output.postprocess", maxRank: 3 },
    { query: "重要纪念日", expectField: "important_dates", maxRank: 3 },
    { query: "语音识别服务", expectField: "speech.stt_provider_id", expectGroup: "native_ext.together", maxRank: 3 },
    { query: "AstrBot STT Provider", expectField: "speech.stt_provider_id", expectGroup: "native_ext.together", maxRank: 3 },
    { query: "持续更新熟人卡", expectField: "acquaintance_learning_enabled", expectGroup: "person.learning", maxRank: 1 },
    { query: "读取成长记录", expectField: "read_enabled", expectGroup: "role.growth", maxRank: 1 },
    { query: "自定义左侧导航栏", expectField: "appearance_rail_layout", maxRank: 1 },
  ];

  for (const tc of cases) {
    if (tc.requiresSchemaPath && !schemaPaths.has(tc.requiresSchemaPath)) continue;
    const hits = topHits(tc.query, Math.max(tc.maxRank, 5));
    const idx = hits.findIndex(
      h => h.field === tc.expectField && (!tc.expectGroup || h.group === tc.expectGroup)
    );
    assert.ok(
      idx >= 0 && idx < tc.maxRank,
      `Query "${tc.query}" expected ${tc.expectGroup ? tc.expectGroup + "." : ""}${tc.expectField} within Top-${tc.maxRank}, got: ${JSON.stringify(hits)}`
    );
  }

  // Zero dead cap-game / native_ext.game hits for "棋桌"
  const chessHits = vm.runInContext('rankedSearchResults("棋桌")', ctx);
  for (const hit of chessHits) {
    assert.notEqual(hit?.entry?.group, "native_ext.game", "Dead native_ext.game must never appear");
    assert.notEqual(hit?.data?.[4], "cap-game", "Dead cap-game must never appear");
  }
});
