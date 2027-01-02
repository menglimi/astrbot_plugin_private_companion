"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const PAGE_DIR = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function createJumpHarness({
  replySrcOverride = null,
  stickyTopPx = 58,
  railRect = { top: 0, bottom: 58, height: 58, width: 390 },
  deferRaf = false,
} = {}) {
  const toasts = [];
  const scrollByCalls = [];
  const rafQueue = [];
  const domBySelector = new Map();
  const windowListeners = new Map();
  const resizeObservers = [];
  const mutationObservers = [];

  const addWindowListener = (type, fn) => {
    if (!windowListeners.has(type)) windowListeners.set(type, new Set());
    windowListeners.get(type).add(fn);
  };
  const removeWindowListener = (type, fn) => {
    windowListeners.get(type)?.delete(fn);
  };
  const dispatchWindowEvent = (type, ev = {}) => {
    const set = windowListeners.get(type);
    if (!set) return;
    for (const fn of [...set]) fn({ type, ...ev });
  };

  const document = {
    hidden: false,
    head: { appendChild() {} },
    body: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} }, appendChild() {} },
    documentElement: { dataset: {} },
    addEventListener() {},
    removeEventListener() {},
    querySelector(sel) {
      if (sel === "#homeShell > .rail") {
        return railRect ? { getBoundingClientRect: () => railRect } : null;
      }
      return domBySelector.get(sel) || null;
    },
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, appendChild() {} }),
  };

  const windowObj = {
    document,
    location: { hash: "", pathname: "/", search: "" },
    history: { replaceState() {}, pushState() {} },
    innerHeight: 844,
    innerWidth: 390,
    addEventListener: addWindowListener,
    removeEventListener: removeWindowListener,
    dispatchEvent: dispatchWindowEvent,
    scrollTo() {},
    scrollBy(opts) { scrollByCalls.push(opts); },
    getComputedStyle: () => ({
      getPropertyValue(prop) {
        if (prop === "--shell-sticky-top") return `${stickyTopPx}px`;
        if (prop === "--shell-scroll-pad-top") return `${stickyTopPx + 16}px`;
        return "";
      },
    }),
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionProduct: {
      hosted: () => true,
      scopeKey: () => "test-scope",
      role: () => ({
        role_id: "role-1",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/reply",
        config_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/config",
      }),
      target: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
      targets: () => [],
      identity: () => ({ installation_id: "inst-1", operator_id: "op-1" }),
      manifest: { extensions: [], providers: [] },
      extension: () => null,
      provider: () => null,
      capability: () => null,
      workspace: () => "",
      appearance: () => ({ theme: "courtyard", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      followLight: () => false,
      request: async () => ({}),
    },
  };

  const raf = cb => {
    if (deferRaf) rafQueue.push(cb);
    else cb();
  };

  const ctx = vm.createContext({
    window: windowObj,
    document,
    globalThis: windowObj,
    location: windowObj.location,
    history: windowObj.history,
    console,
    structuredClone,
    setTimeout,
    clearTimeout,
    requestAnimationFrame: raf,
    matchMedia: windowObj.matchMedia,
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    crypto: { randomUUID: () => "test-uuid-1" },
    CSS: { escape: s => String(s).replace(/["\\]/g, "\\$&") },
    Event: class { constructor(type) { this.type = type; } },
    CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts?.detail; } },
    ResizeObserver: class {
      constructor(cb) { this.cb = cb; this.observed = new Set(); this.disconnected = false; resizeObservers.push(this); }
      observe(node) { if (!this.disconnected) this.observed.add(node); }
      unobserve(node) { this.observed.delete(node); }
      disconnect() { this.disconnected = true; this.observed.clear(); }
      trigger(entries = []) { if (!this.disconnected) this.cb(entries, this); }
    },
    MutationObserver: class {
      constructor(cb) { this.cb = cb; this.observed = new Set(); this.disconnected = false; mutationObservers.push(this); }
      observe(node) { if (!this.disconnected) this.observed.add(node); }
      disconnect() { this.disconnected = true; this.observed.clear(); }
      trigger(records = []) { if (!this.disconnected) this.cb(records, this); }
    },
    WeakMap, WeakSet, URLSearchParams, RegExp, Intl, Math, Date, JSON, Object, Array, Map, Set, Number, String, Boolean, Promise,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;

  for (const file of [
    "shell.js",
    "page-guards.js",
    "search-engine.js",
    "config-tiers.js",
    "workbench-page.js",
    "config-editor.js",
    "perception-native-page.js",
    "contact-page.js",
    "models-page.js",
    "decision-page.js",
    "understanding-page.js",
  ]) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }
  vm.runInContext(replySrcOverride ?? readPage("reply-page.js"), ctx, { filename: "reply-page.js" });

  const appSrc = readPage("app.js");
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  assert.ok(cutoff > 0, "app.js cutoff must exist");
  vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });
  vm.runInContext("toast = msg => { window.__toasts.push(msg); };", ctx);
  windowObj.__toasts = toasts;

  return {
    ctx,
    win: windowObj,
    toasts,
    scrollByCalls,
    domBySelector,
    resizeObservers,
    mutationObservers,
    windowListeners,
    dispatchWindowEvent,
    flushRaf() {
      const pending = rafQueue.splice(0, rafQueue.length);
      pending.forEach(cb => cb());
    },
    run: code => vm.runInContext(code, ctx),
  };
}

test("PC-S1 SSOT: CompanionReplyPage.sectionRouteFor covers every module section and automatically routes newly added voice_future_demo without touching app.js", () => {
  // Inject a synthetic voice_future_demo section into reply-page.js ONLY (never touching app.js!)
  const baseReplySrc = readPage("reply-page.js");
  const patchedReplySrc = baseReplySrc
    .replace(/"expression-voice"\s*:\s*\[/, '$&"voice_future_demo", ')
    .replace(
      `{id: "voice_asmr", title:`,
      `{id: "voice_future_demo", title: "未来语音实验室", collapsible: true, openWhenField: "voice_asmr_enabled", fields: ["voice_asmr_enabled"]},\n      {id: "voice_asmr", title:`
    );
  assert.notEqual(patchedReplySrc, baseReplySrc, "synthetic voice_future_demo patch should apply cleanly");

  const h = createJumpHarness({ replySrcOverride: patchedReplySrc });
  const appSrc = readPage("app.js");
  const replySearchBlock = appSrc.match(/function replySearchLocation\s*\([^)]*\)\s*\{([\s\S]*?)\n\}/);
  assert.ok(replySearchBlock, "replySearchLocation must exist in app.js");
  assert.match(replySearchBlock[1], /sectionRouteFor/, "replySearchLocation must delegate to sectionRouteFor SSOT");
  assert.doesNotMatch(replySearchBlock[1], /\bvoiceSections\b|\bplatformSections\b/, "app.js must not duplicate hardcoded voice/platform section arrays");

  // Newly added voice_future_demo section automatically resolves to expression-voice!
  const demoRoute = h.win.CompanionReplyPage.sectionRouteFor("voice_future_demo");
  assert.deepEqual({ ...demoRoute }, {
    next: "manage",
    tab: "expression",
    subtab: "voice",
    root: "#replyWorkspace",
    expressionModule: "expression-voice",
  });
  const dailyRoute = h.win.CompanionReplyPage.sectionRouteFor("voice_daily_gate");
  assert.deepEqual({ ...dailyRoute }, { ...demoRoute });
  const resolved = h.run(`resolveSettingTarget({ group: "conversation.presentation", section: "voice_future_demo", field: "voice_asmr_enabled" })`);
  assert.equal(resolved.tab, "expression");
  assert.equal(resolved.subtab, "voice");
  assert.equal(resolved.expressionModule, "expression-voice");
  assert.equal(resolved.root, "#replyWorkspace");

  // Unknown section returns null instead of silently dumping into expression-text Tab 1
  assert.equal(h.win.CompanionReplyPage.sectionRouteFor("nonexistent_future_section"), null);
  assert.equal(h.run(`resolveSettingTarget({ group: "conversation.presentation", section: "nonexistent_future_section", field: "x" })`), null);

  // Verify SSOT exports on other modules
  assert.ok(Array.isArray(h.win.CompanionModelsPage.MODEL_TABS) && h.win.CompanionModelsPage.MODEL_TABS.includes("laya"));
  assert.ok(Array.isArray(h.win.CompanionContactPage.VALID_VIEWS) && h.win.CompanionContactPage.VALID_VIEWS.includes("gates"));
  assert.ok(Array.isArray(h.win.CompanionDecisionPage.VALID_VIEWS) && h.win.CompanionDecisionPage.VALID_VIEWS.includes("laya"));
  assert.ok(Array.isArray(h.win.CompanionUnderstandingPage.VALID_TABS) && h.win.CompanionUnderstandingPage.VALID_TABS.includes("forwards"));
  assert.equal(
    h.win.CompanionNativePerceptionPage.routeForField("current_time_enabled", "models").root,
    "#nativeCalendarWorkspace"
  );
  assert.ok(h.win.CompanionConfigEditors.sectionIdsFor("role_profile").includes("identity"));
});

test("PC-S2 Collapsible persistence: openCollapsibleGroup persists across async adopt/paint re-renders across core/advanced/expert tiers", () => {
  const h = createJumpHarness();
  const tiers = h.win.CompanionConfigTiers;
  const wb = h.win.CompanionWorkbench;

  for (const tier of ["core", "advanced", "expert"]) {
    tiers._resetForTest();
    tiers.setTier(tier);

    const detailsNode = {
      tagName: "DETAILS",
      open: false,
      dataset: { wbGroup: "voice_asmr" },
      parentElement: null,
      closest(sel) { return sel === "details" ? this : null; },
      getAttribute(attr) { return attr === "data-wb-group" ? "voice_asmr" : ""; },
    };
    const childInput = {
      tagName: "INPUT",
      dataset: { wbField: "voice_enabled" },
      parentElement: detailsNode,
      closest(sel) { return sel === "details" ? detailsNode : null; },
    };
    const hostNode = {
      isConnected: true,
      innerHTML: "",
      addEventListener() {},
      removeEventListener() {},
      contains(node) { return node === detailsNode || node === childInput || node === hostNode; },
      closest: () => null,
      querySelector(sel) {
        if (sel.includes('data-wb-group="voice_asmr"')) return detailsNode;
        return null;
      },
      querySelectorAll: () => [],
    };
    detailsNode.parentElement = hostNode;

    const sectionsDef = [{
      id: "voice_asmr",
      title: "ASMR 沉浸语音适配",
      collapsible: true,
      openWhenField: "voice_enabled",
      fields: ["voice_enabled", "voice_extra_prompt"],
    }];
    const fieldsPayload = {
      voice_enabled: { kind: "bool", value: false, default: false, editable: ["role"] },
      voice_extra_prompt: { kind: "text", value: "", default: "", editable: ["role"] },
    };
    const settingsPayload = { voice_enabled: false, voice_extra_prompt: "" };

    const inst = wb.create({
      group: "conversation.presentation",
      title: "语音朗读",
      labels: { voice_enabled: "启用语音", voice_extra_prompt: "语音表达偏好" },
      sections: sectionsDef,
      navigationLimit: 0,
      visibility: { voice_extra_prompt: { voice_enabled: true } },
      order: ["voice_enabled", "voice_extra_prompt"],
      endpoint: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/reply",
      mount: () => hostNode,
    });
    inst.state.status = { scope: "role", layers: ["role"], fields: fieldsPayload, settings: settingsPayload, edit_token: "b".repeat(64) };
    inst.state.base = { ...settingsPayload };
    inst.state.draft = { ...settingsPayload };
    inst.state.container = {
      group: "conversation.presentation",
      title: "语音朗读",
      order: ["voice_enabled", "voice_extra_prompt"],
      fields: {
        voice_enabled: { name: "voice_enabled", kind: "bool", label: "启用语音", editable: ["role"], visibleWhen: null },
        voice_extra_prompt: { name: "voice_extra_prompt", kind: "text", label: "语音表达偏好", editable: ["role"], visibleWhen: { voice_enabled: true } },
      },
      layers: ["role"],
      groups: [{ ...sectionsDef[0], defaultOpen: false }],
      navigationLimit: 0,
      writeLayer: "role",
    };

    inst.attach();
    assert.match(hostNode.innerHTML, /<details class="wb-group wb-group-collapsible[^"]*" data-wb-group="voice_asmr">/, `(${tier}) should start collapsed`);

    // Simulate search jump calling expandAncestorDetails(childInput)
    const expanded = h.run("expandAncestorDetails")(childInput);
    assert.equal(expanded, true, `(${tier}) expandAncestorDetails should return true`);
    assert.equal(detailsNode.open, true, `(${tier}) DOM details.open must be true`);
    assert.equal(inst.state.collapsibleOpen.voice_asmr, true, `(${tier}) state.collapsibleOpen must persist true`);

    // Simulate async GET .../reply adopt() / paint() re-render while toggle is still OFF
    inst.attach();
    assert.match(hostNode.innerHTML, /<details class="wb-group wb-group-collapsible[^"]*" data-wb-group="voice_asmr" open>/, `(${tier}) collapsible card must NOT snap shut after async re-render`);

    inst.unmount();
  }
});

test("PC-S3 Recursive cross-section & 4-hop dependency penetration + smart unsatisfied parent guidance without mutating settings", () => {
  const h = createJumpHarness();
  const tiers = h.win.CompanionConfigTiers;
  const pen = h.win.CompanionSearchPenetrator;

  // 1. Cross-section dependency: private_closing_guard_window_seconds (private_closing) -> private_closing_guard_enabled (silence_policy)
  tiers._resetForTest();
  tiers.setTier("core");
  const crossEntry = {
    group: "conversation.presentation",
    section: "private_closing",
    field: "private_closing_guard_window_seconds",
  };
  const crossLoc = h.run(`resolveSettingTarget(${JSON.stringify(crossEntry)})`);
  assert.equal(crossLoc.decisionView, "safety");
  const crossRes = pen.revealSetting(crossEntry, crossLoc);
  assert.ok(crossRes.dependencyChain.some(c => c.field === "private_closing_guard_enabled" && c.section === "silence_policy"));
  assert.equal(tiers.isPenetrated({ group: "conversation.presentation", section: "private_closing", field: "private_closing_guard_window_seconds" }), true);
  assert.equal(tiers.isPenetrated({ group: "conversation.presentation", section: "silence_policy", field: "private_closing_guard_enabled" }), true);

  // 2. 4-hop chain: private_debounce_image_wait_ms -> private_debounce_image_mode -> private_debounce_image_enabled -> private_debounce_enabled
  tiers._resetForTest();
  tiers.setTier("core");
  const deepEntry = {
    group: "conversation.presentation",
    section: "private_debounce",
    field: "private_debounce_image_wait_ms",
  };
  const deepLoc = h.run(`resolveSettingTarget(${JSON.stringify(deepEntry)})`);
  const deepRes = pen.revealSetting(deepEntry, deepLoc);
  const chainFields = deepRes.dependencyChain.map(c => c.field);
  assert.ok(chainFields.includes("private_debounce_image_mode"));
  assert.ok(chainFields.includes("private_debounce_image_enabled"));
  assert.ok(chainFields.includes("private_debounce_enabled"));
  for (const parent of ["private_debounce_image_mode", "private_debounce_image_enabled", "private_debounce_enabled"]) {
    assert.equal(
      tiers.isPenetrated({ group: "conversation.presentation", section: "private_debounce", field: parent }),
      true,
      `ancestor ${parent} must be penetrated in core tier`
    );
  }

  // 3. Multi-condition smart parent guidance: when enabled & image_enabled are ALREADY true, redirect to image_mode (the unsatisfied parent) without mutating values!
  const makeControl = (field, props) => {
    const classes = new Set();
    return {
      dataset: { wbField: field },
      ...props,
      focused: false,
      scrolled: false,
      classList: {
        add(c) { classes.add(c); },
        remove(c) { classes.delete(c); },
        contains(c) { return classes.has(c); },
      },
      offsetWidth: 100,
      matches: () => true,
      closest(sel) {
        if (sel === "[hidden]") return props.hidden ? this : null;
        if (sel.includes(".wb-field")) return this;
        return null;
      },
      focus(opts) { this.focused = true; this.focusOpts = opts; },
      scrollIntoView(opts) { this.scrolled = true; this.scrollOpts = opts; },
    };
  };
  const cEnabled = makeControl("private_debounce_enabled", { type: "checkbox", checked: true, hidden: false });
  const cImgEnabled = makeControl("private_debounce_image_enabled", { type: "checkbox", checked: true, hidden: false });
  const cImgMode = makeControl("private_debounce_image_mode", { type: "select-one", value: "auto", hidden: false });
  const cWaitMs = makeControl("private_debounce_image_wait_ms", { type: "number", value: "1800", hidden: true });

  const scopeHost = {
    querySelectorAll(sel) {
      if (sel === "[data-wb-field]") return [cEnabled, cImgEnabled, cImgMode, cWaitMs];
      return [];
    },
  };
  h.toasts.length = 0;
  const redirect = pen.revealElement(cWaitMs, {
    scopeHost,
    fieldName: "private_debounce_image_wait_ms",
    preferredGroup: "conversation.presentation",
    highlight: true,
  });
  assert.equal(redirect.redirectedToParent, true);
  assert.equal(redirect.parentElement, cImgMode, "must highlight the unsatisfied parent (image_mode), not already-ON checkbox");
  assert.equal(cImgMode.classList.contains("is-search-target"), true);
  assert.equal(cImgMode.focused, true);
  assert.equal(cImgMode.focusOpts?.preventScroll, true);
  assert.equal(cImgMode.value, "auto", "must NEVER mutate user setting");
  assert.equal(cEnabled.checked, true);
  assert.ok(h.toasts.length === 1 && h.toasts[0].includes("不会自动改写你的配置"), "must show clear Chinese guidance toast");
});

test("PC-S5 Sticky-clearance CSS & double-rAF layout-settled scroll prevents sticky header clipping", () => {
  const wbCss = readPage("workbench.css");
  const motionCss = readPage("page-motion.css");
  for (const sel of [".wb-field", ".wb-row", ".wb-group", ".wb-group-collapsible", ".host-options-row"]) {
    assert.ok(wbCss.includes(sel), `workbench.css must include ${sel}`);
  }
  assert.match(wbCss, /scroll-margin-top:\s*var\(--shell-scroll-pad-top/, "workbench.css must bind scroll-margin-top to --shell-scroll-pad-top");
  assert.match(motionCss, /\.is-search-target\s*\{[\s\S]*scroll-margin-top:\s*var\(--shell-scroll-pad-top/, "page-motion.css .is-search-target must declare scroll-margin-top");

  const h = createJumpHarness({ deferRaf: true, stickyTopPx: 58, railRect: { top: 0, bottom: 58, height: 58, width: 390 } });
  const classes = new Set();
  const detailsNode = {
    tagName: "DETAILS",
    open: false,
    dataset: { wbGroup: "voice_asmr" },
    parentElement: null,
    closest(sel) { return sel === "details" ? this : null; },
    getAttribute: () => "voice_asmr",
  };
  const target = {
    isConnected: true,
    tagName: "INPUT",
    parentElement: detailsNode,
    classList: { add(c) { classes.add(c); }, remove(c) { classes.delete(c); }, contains(c) { return classes.has(c); } },
    offsetWidth: 120,
    scrolled: 0,
    focused: false,
    focusOpts: null,
    matches: () => true,
    closest(sel) {
      if (sel === "details") return detailsNode;
      if (sel === "[hidden]") return null;
      if (sel.includes(".wb-field")) return this;
      return null;
    },
    scrollIntoView() { this.scrolled += 1; },
    focus(opts) { this.focused = true; this.focusOpts = opts; },
    /* Simulates element landing at y=24px (clipped behind 74px sticky clearance!) after <details> reflow */
    getBoundingClientRect: () => ({ top: 24, bottom: 80, height: 56, width: 340 }),
  };

  h.run("focusTokenTaskElement")(target, { highlight: true });
  assert.equal(detailsNode.open, true);
  assert.equal(target.scrolled, 1);
  assert.equal(target.focused, true);
  assert.equal(target.focusOpts?.preventScroll, true);
  assert.equal(target.classList.contains("is-search-target"), true);
  assert.equal(h.scrollByCalls.length, 0, "must wait for double-rAF before measuring settled layout");

  // Frame 1 queues Frame 2
  h.flushRaf();
  assert.equal(h.scrollByCalls.length, 0, "must wait for second rAF frame");

  // Frame 2 verifies rect.top (24) < stickyBottom (74) and nudges up by -50px
  h.flushRaf();
  assert.equal(h.scrollByCalls.length, 1, "second rAF must nudge scroll to clear sticky header");
  assert.equal(h.scrollByCalls[0].top, 24 - 74, "scrollBy delta must bring rect.top to stickyBottom");
});

test("PC-S6 Comma-separated selector priority order & async child-field waiting never early-match parent containers", async () => {
  const h = createJumpHarness();

  // 1. splitCssSelectorList respects quotes, escapes, [...], and (...)
  const parts = h.run(`splitCssSelectorList(':is([data-label="a,b"], .alt), [data-key=\\'x,y\\'], #fallbackHost')`);
  assert.deepEqual([...parts], [':is([data-label="a,b"], .alt)', "[data-key='x,y']", "#fallbackHost"]);

  const makeFocusTarget = (id) => {
    const classes = new Set();
    return {
      id,
      isConnected: true,
      tagName: "DIV",
      offsetWidth: 160,
      scrolled: 0,
      focused: false,
      classList: {
        add(c) { classes.add(c); },
        remove(c) { classes.delete(c); },
        contains(c) { return classes.has(c); },
      },
      matches: () => false,
      closest: () => null,
      scrollIntoView() { this.scrolled += 1; },
      focus() { this.focused = true; },
      getBoundingClientRect: () => ({ top: 180, bottom: 240, height: 60, width: 320 }),
    };
  };

  // 2. Priority order beats DOM ancestor order: '#qqEmojiReactPolicySection [data-wb-field="allow_private"], #qqEmojiReactPolicySection'
  const ancestorSec = makeFocusTarget("qqEmojiReactPolicySection");
  const childField = makeFocusTarget("allowPrivateField");
  const pokeHost = {
    ...makeFocusTarget("pokePolicyWorkspace"),
    matches: sel => sel === "#pokePolicyWorkspace",
    querySelector(sel) {
      if (String(sel).includes(",")) return ancestorSec; // simulates native CSS DOM-order ancestor trap
      if (sel === '#qqEmojiReactPolicySection [data-wb-field="allow_private"]') return childField;
      if (sel === "#qqEmojiReactPolicySection") return ancestorSec;
      return null;
    },
    querySelectorAll: () => [],
  };
  h.domBySelector.set("#pokePolicyWorkspace", pokeHost);
  h.run(`waitAndFocusTarget({
    root: "#pokePolicyWorkspace",
    selector: '#qqEmojiReactPolicySection [data-wb-field="allow_private"], #qqEmojiReactPolicySection',
    highlight: true,
    maxAttempts: 4,
  }, tokenTaskSettingsJump)`);
  assert.equal(childField.scrolled, 1, "must scroll to higher-priority child field, not DOM-earlier ancestor");
  assert.equal(childField.classList.contains("is-search-target"), true, "must highlight child field");
  assert.equal(ancestorSec.scrolled, 0, "must NOT stop on ancestor container when child exists");

  // 3. Async child-field waiting: '#imageMaterialsWorkspace' matches scopeHost immediately,
  //    must WAIT across retries until async '[data-im-retention-field="retention_days"]' renders!
  const retentionField = makeFocusTarget("retentionDaysField");
  let asyncRendered = false;
  let pollCount = 0;
  const matHost = {
    ...makeFocusTarget("imageMaterialsWorkspace"),
    matches: sel => sel === "#imageMaterialsWorkspace",
    querySelector(sel) {
      pollCount += 1;
      if (asyncRendered && sel === '[data-im-retention-field="retention_days"]') return retentionField;
      return null;
    },
    querySelectorAll: () => [],
  };
  h.domBySelector.set("#imageMaterialsWorkspace", matHost);
  setTimeout(() => { asyncRendered = true; }, 110);
  h.run(`waitAndFocusTarget({
    root: "#imageMaterialsWorkspace",
    selector: '[data-im-retention-field="retention_days"], #imageMaterialsWorkspace',
    highlight: true,
    maxAttempts: 8,
  }, tokenTaskSettingsJump)`);
  assert.equal(matHost.scrolled, 0, "must NOT early-match scopeHost on attempt 0 before async child renders");
  assert.equal(retentionField.scrolled, 0);
  await new Promise(resolve => setTimeout(resolve, 260));
  assert.ok(pollCount >= 2, "must retry waiting for async child field");
  assert.equal(retentionField.scrolled, 1, "must scroll to async-rendered retention field once available");
  assert.equal(retentionField.classList.contains("is-search-target"), true, "must highlight async-rendered retention field");
  assert.equal(matHost.scrolled, 0, "must never fall back to workspace root when async child renders in time");

  // 4. Final-attempt fallback: when child NEVER renders, falls back cleanly on final attempt
  const missingHost = {
    ...makeFocusTarget("missingHost"),
    matches: sel => sel === "#missingHost",
    querySelector: sel => (sel === "#fallbackSection" ? ancestorSec : null),
    querySelectorAll: () => [],
  };
  h.domBySelector.set("#missingHost", missingHost);
  h.run(`waitAndFocusTarget({
    root: "#missingHost",
    selector: '[data-never-rendered="1"], #fallbackSection, #missingHost',
    highlight: true,
    maxAttempts: 1,
  }, tokenTaskSettingsJump)`);
  assert.equal(ancestorSec.scrolled, 0, "must still wait on attempt 0 before final attempt");
  await new Promise(resolve => setTimeout(resolve, 140));
  assert.equal(ancestorSec.scrolled, 1, "must fall back to #fallbackSection in priority order on final attempt");
  assert.equal(missingHost.scrolled, 0, "must prefer #fallbackSection over trailing #missingHost");
});

test("PC-S7 Post-jump CLS layout-shift & async DOM re-render anchor re-centers, restores highlight, and yields immediately to user interaction", async () => {
  const h = createJumpHarness({ stickyTopPx: 58, railRect: { top: 0, bottom: 58, height: 58, width: 390 } });

  // Helper building a mutable DOM target whose viewport rect simulates real scrolling & CLS drift.
  const makeLiveTarget = (id, { initialTop = 260, height = 56, detailsParent = null, highlightHost = null } = {}) => {
    const classes = new Set();
    let currentTop = initialTop;
    const scrollCalls = [];
    const node = {
      id,
      isConnected: true,
      tagName: "INPUT",
      offsetWidth: 160,
      parentElement: detailsParent,
      scrollCalls,
      focused: false,
      classList: {
        add(c) { classes.add(c); },
        remove(c) { classes.delete(c); },
        contains(c) { return classes.has(c); },
      },
      matches: () => true,
      closest(sel) {
        if (sel === "details") return detailsParent;
        if (sel === "[hidden]") return null;
        if (sel.includes("label") || sel.includes(".host-options-row")) return highlightHost || node;
        return null;
      },
      focus() { node.focused = true; },
      scrollIntoView(opts) {
        scrollCalls.push(opts || {});
        // Center into viewport (844px tall) -> ~394px, or simulate sticky overlap when requested
        currentTop = node._postScrollTop !== undefined ? node._postScrollTop : 360;
      },
      getBoundingClientRect() {
        return { top: currentTop, bottom: currentTop + height, height, width: 340 };
      },
      shiftBy(deltaPx) { currentTop += deltaPx; },
      setTop(y) { currentTop = y; },
    };
    return node;
  };

  // (a) Async sibling layout expansion (+3000px) pushes target off-screen -> ResizeObserver re-anchors into viewport & clamps sticky header!
  const emojiRow = makeLiveTarget("emojiAllowPrivate", { initialTop: 320 });
  const pokeHost = {
    id: "pokePolicyWorkspace",
    isConnected: true,
    matches: sel => sel === "#pokePolicyWorkspace",
    querySelector: sel => (sel === '#qqEmojiReactPolicySection [data-wb-field="allow_private"]' ? emojiRow : null),
    querySelectorAll: () => [],
  };
  h.domBySelector.set("#pokePolicyWorkspace", pokeHost);
  h.scrollByCalls.length = 0;

  h.run(`waitAndFocusTarget({
    root: "#pokePolicyWorkspace",
    selector: '#qqEmojiReactPolicySection [data-wb-field="allow_private"]',
    highlight: true,
    maxAttempts: 4,
  }, tokenTaskSettingsJump)`);

  assert.equal(emojiRow.scrollCalls.length, 1, "initial jump must scroll once");
  assert.equal(emojiRow.classList.contains("is-search-target"), true);

  // Simulate async sibling cards above expanding docH by +3000px!
  emojiRow.shiftBy(3000);
  assert.ok(emojiRow.getBoundingClientRect().top > 3000, "target should have drifted far below viewport");
  const activeRo = h.resizeObservers.find(ro => !ro.disconnected);
  assert.ok(activeRo, "must attach an active ResizeObserver during stability window");
  // Simulate scrollIntoView landing slightly clipped at y=40 (< stickyBottom 74 + 12 = 86) to verify sticky clamp
  emojiRow._postScrollTop = 40;
  activeRo.trigger();

  assert.equal(emojiRow.scrollCalls.length, 2, "CLS expansion must trigger instant re-anchor scroll");
  assert.equal(emojiRow.scrollCalls[1].behavior, "instant");
  assert.equal(emojiRow.scrollCalls[1].block, "center");
  assert.equal(h.scrollByCalls.length, 1, "must clamp below stickyBottom + 12 after re-anchor");
  assert.equal(h.scrollByCalls[0].top, 40 - (74 + 12));
  assert.equal(h.scrollByCalls[0].behavior, "instant");

  // (b) Async DOM replacement detaches original node (image-materials-page.js innerHTML replace) ->
  //     re-queries priority selector, re-opens ancestor <details>, restores .is-search-target, and re-anchors!
  const oldLabelClasses = new Set();
  const oldLabel = {
    tagName: "LABEL",
    offsetWidth: 200,
    classList: {
      add(c) { oldLabelClasses.add(c); },
      remove(c) { oldLabelClasses.delete(c); },
      contains(c) { return oldLabelClasses.has(c); },
    },
  };
  const oldInput = makeLiveTarget("retentionOld", { initialTop: 340, highlightHost: oldLabel });

  const freshDetails = {
    tagName: "DETAILS",
    open: false,
    dataset: { wbGroup: "album_retention" },
    parentElement: null,
    closest(sel) { return sel === "details" ? this : null; },
    getAttribute: () => "album_retention",
  };
  const freshLabelClasses = new Set();
  const freshLabel = {
    tagName: "LABEL",
    offsetWidth: 200,
    classList: {
      add(c) { freshLabelClasses.add(c); },
      remove(c) { freshLabelClasses.delete(c); },
      contains(c) { return freshLabelClasses.has(c); },
    },
  };
  const freshInput = makeLiveTarget("retentionFresh", { initialTop: 2851, detailsParent: freshDetails, highlightHost: freshLabel });
  let liveRetentionNode = oldInput;
  const matHost = {
    id: "imageMaterialsWorkspace",
    isConnected: true,
    matches: sel => sel === "#imageMaterialsWorkspace",
    querySelector: sel => (sel === '[data-im-retention-field="retention_days"]' ? liveRetentionNode : null),
    querySelectorAll: () => [],
  };
  h.domBySelector.set("#imageMaterialsWorkspace", matHost);

  h.run(`tokenTaskSettingsJump += 1; waitAndFocusTarget({
    root: "#imageMaterialsWorkspace",
    selector: '[data-im-retention-field="retention_days"]',
    highlight: true,
    maxAttempts: 4,
  }, tokenTaskSettingsJump)`);

  assert.equal(oldInput.scrollCalls.length, 1);
  assert.equal(oldLabel.classList.contains("is-search-target"), true);

  // Simulate async innerHTML re-render: old node detached, fresh node rendered off-screen at y=2851px inside collapsed <details>!
  oldInput.isConnected = false;
  liveRetentionNode = freshInput;
  const activeMo = h.mutationObservers.find(mo => !mo.disconnected);
  assert.ok(activeMo, "must attach active MutationObserver when resolveElement is provided");
  activeMo.trigger();

  assert.equal(freshDetails.open, true, "re-rendered target must reopen collapsed ancestor <details>");
  assert.equal(freshLabel.classList.contains("is-search-target"), true, "re-rendered target must restore .is-search-target highlight");
  assert.equal(freshInput.scrollCalls.length, 1, "re-rendered off-screen target must be re-anchored into viewport");
  assert.equal(freshInput.scrollCalls[0].behavior, "instant");
  assert.ok(freshInput.getBoundingClientRect().top >= 86 && freshInput.getBoundingClientRect().bottom <= 844 - 16,
    "re-anchored target must sit cleanly inside comfortable viewport zone");

  // (c) User interaction (wheel / touchstart / pointerdown / navigation keydown) MUST immediately cancel anchor!
  for (const [label, eventType, eventPayload] of [
    ["wheel", "wheel", { deltaY: 120 }],
    ["touchstart", "touchstart", {}],
    ["pointerdown", "pointerdown", {}],
    ["ArrowDown keydown", "keydown", { key: "ArrowDown", code: "ArrowDown" }],
  ]) {
    const cancelTarget = makeLiveTarget(`cancel_${eventType}`, { initialTop: 320 });
    h.run("window.CompanionSearchScrollSettle")(cancelTarget, {
      highlight: true,
      anchorDurationMs: 1800,
      checkpointsMs: [40, 120],
    });
    assert.equal(cancelTarget.scrollCalls.length, 1, `(${label}) initial scroll runs`);
    const roForCancel = h.resizeObservers[h.resizeObservers.length - 1];
    assert.equal(roForCancel.disconnected, false, `(${label}) observer starts connected`);

    // First real user interaction cancels immediately!
    h.dispatchWindowEvent(eventType, eventPayload);
    assert.equal(roForCancel.disconnected, true, `(${label}) must immediately disconnect ResizeObserver`);

    // Subsequent layout expansion (+2500px) & checkpoint wait MUST NOT fight the user!
    cancelTarget.shiftBy(2500);
    roForCancel.trigger();
    await new Promise(resolve => setTimeout(resolve, 65));
    assert.equal(cancelTarget.scrollCalls.length, 1, `(${label}) must NEVER scroll again after user interaction`);
  }

  // Cleanup any active anchor so timers never linger
  h.run("window.CompanionSearchScrollAnchorCancel()");
});

test("PC-S8 Collapsible HTML-first contract: every <details data-collapsible-id> across pages/陪伴小屋/*.js emits openAttr/isOpen in its opening tag", () => {
  const jsFiles = fs.readdirSync(PAGE_DIR)
    .filter(name => name.endsWith(".js") && !name.endsWith(".generated.js"));
  const violations = [];
  let checkedCount = 0;

  for (const file of jsFiles) {
    const src = readPage(file);
    let idx = 0;
    while ((idx = src.indexOf("<details", idx)) !== -1) {
      // Scan balanced template literal ${...} expressions until the closing `>` of the opening <details ...> tag
      let cursor = idx + 8;
      let exprDepth = 0;
      let tagEnd = -1;
      while (cursor < src.length) {
        const ch = src[cursor];
        const next = src[cursor + 1];
        if (ch === "$" && next === "{") {
          exprDepth += 1;
          cursor += 2;
          continue;
        }
        if (exprDepth > 0) {
          if (ch === "{") exprDepth += 1;
          else if (ch === "}") exprDepth -= 1;
          cursor += 1;
          continue;
        }
        if (ch === ">") {
          tagEnd = cursor;
          break;
        }
        cursor += 1;
      }
      if (tagEnd === -1) break;
      const openTag = src.slice(idx, tagEnd + 1);
      idx = tagEnd + 1;
      if (!openTag.includes("data-collapsible-id=")) continue;
      checkedCount += 1;
      const hasInlineOpenState = /openAttr|isOpen\b|\bopen\b\s*\?|\$\{[^}]*(?:OpenAttr|openAttr|Open\b|\bopen\b)/i.test(openTag);
      if (!hasInlineOpenState) {
        const line = src.slice(0, idx).split("\n").length;
        violations.push(`${file}:${line} missing initial openAttr/isOpen in opening tag: ${openTag}`);
      }
    }
  }

  assert.ok(checkedCount >= 18, `expected at least 18 <details data-collapsible-id> declarations, found ${checkedCount}`);
  assert.deepEqual(violations, [], "Found <details data-collapsible-id> without HTML-first openAttr/isOpen:\n" + violations.join("\n"));
});

test("PC-S9 Sibling collapsible persistence: host-options nested form sync, setup-guide nested routes, models rule-json/laya-guide/legacy-raw & state/perception/migration", () => {
  const hostSrc = readPage("host-options-page.js");
  assert.match(hostSrc, /data-collapsible-id="kv-compaction-manual-caps"\$\{window\.CompanionCollapsibleState\?\.openAttr/);
  assert.match(hostSrc, /form\.querySelectorAll\?\.\("details\[data-collapsible-id\]"\)/, "host-options onSubmit must sync nested <details> inside <form>");

  const setupSrc = readPage("setup-guide.js");
  assert.match(setupSrc, /data-collapsible-id="setup\.model-advanced"\$\{window\.CompanionCollapsibleState\?\.openAttr/);
  assert.match(setupSrc, /setup\.task-route:\$\{task\.kind\}/);
  assert.match(setupSrc, /setup\.quick-task-route:\$\{task\.kind\}/);

  const modelsSrc = readPage("models-page.js");
  assert.match(modelsSrc, /data-collapsible-id="models\.laya-guide"\$\{window\.CompanionCollapsibleState\?\.openAttr/);
  assert.match(modelsSrc, /data-collapsible-id="models\.image-legacy-raw"\$\{window\.CompanionCollapsibleState\?\.openAttr/);
  assert.match(modelsSrc, /models\.rule-json:\$\{task\.kind\}/);
  assert.match(modelsSrc, /models\.laya-log:/);

  const screenSrc = readPage("screen-access.js");
  assert.match(screenSrc, /data-collapsible-id="perception\.screen-source-form"\$\{window\.CompanionCollapsibleState\?\.openAttr/);

  const realitySrc = readPage("reality-access.js");
  assert.match(realitySrc, /perception\.reality-consent-advanced:\$\{title\}/);

  const stateMaintSrc = readPage("state-maintenance.js");
  assert.match(stateMaintSrc, /data-collapsible-id="state\.annual-advanced"/);
  assert.match(stateMaintSrc, /data-collapsible-id="state\.weather-location-advanced"\$\{window\.CompanionCollapsibleState\?\.openAttr/);

  const migrationSrc = readPage("legacy-migration-wizard.js");
  assert.match(migrationSrc, /data-migration-detail="source-manual"\$\{legacyOpenDetails\.has\("source-manual"\)/);
  assert.match(migrationSrc, /data-migration-detail="config-options"\$\{legacyOpenDetails\.has\("config-options"\)/);

  const exprSrc = readPage("expression-signals-page.js");
  assert.match(exprSrc, /data-collapsible-id="expression-signals\.rule-applicability"\$\{window\.CompanionCollapsibleState\?\.openAttr/);
});
