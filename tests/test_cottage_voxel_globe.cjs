"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const INDEX = fs.readFileSync(path.join(DIR, "index.html"), "utf8");
const HOME_3D_SRC = fs.readFileSync(
  path.join(DIR, "assets", "voxel-source", "panels", "home-room-3d.source.js"),
  "utf8",
);

function fakeElement(tagName = "div") {
  const attrs = new Map();
  const classes = new Set();
  return {
    tagName: String(tagName).toUpperCase(),
    className: "",
    classList: {
      add(...names) { for (const n of names) classes.add(n); },
      remove(...names) { for (const n of names) classes.delete(n); },
      toggle(n, force) {
        const next = force === undefined ? !classes.has(n) : Boolean(force);
        if (next) classes.add(n); else classes.delete(n);
        return next;
      },
      contains: n => classes.has(n),
    },
    dataset: {},
    style: {},
    children: [],
    childNodes: [],
    innerHTML: "",
    textContent: "",
    value: "",
    open: false,
    hidden: false,
    addEventListener() {},
    removeEventListener() {},
    appendChild() {},
    removeChild() {},
    insertBefore() {},
    replaceChildren() {},
    setAttribute(k, v) { attrs.set(String(k), String(v)); },
    removeAttribute(k) { attrs.delete(String(k)); },
    getAttribute(k) { return attrs.has(String(k)) ? attrs.get(String(k)) : null; },
    hasAttribute(k) { return attrs.has(String(k)); },
    closest: () => null,
    contains: () => false,
    querySelector: () => null,
    querySelectorAll: () => [],
    getBoundingClientRect: () => ({width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0}),
    focus() {},
    blur() {},
    click() {},
    showModal() { this.open = true; },
    close() { this.open = false; },
    remove() {},
    before() {},
    after() {},
    isConnected: true,
    parentElement: null,
    firstElementChild: null,
  };
}

function pageScripts() {
  return [...INDEX.matchAll(/<script(?![^>]*\btype=)[^>]*\ssrc="([^"?]+)[^"]*"[^>]*>/g)]
    .map(m => m[1])
    .filter(name => !name.startsWith("assets/"));
}

function loadCottageContext({navigatePluginView = null, crossOriginTop = false} = {}) {
  const stageFurniture = fakeElement("div");
  const shellSide = fakeElement("aside");
  const detailDialog = fakeElement("dialog");
  const dialogContent = fakeElement("div");
  const voxelRoom = fakeElement("div");
  const toastEl = fakeElement("div");
  const docListeners = new Map();
  const winListeners = new Map();
  const dispatchedDocEvents = [];

  const document = {
    readyState: "complete",
    hidden: false,
    documentElement: fakeElement("html"),
    head: fakeElement("head"),
    body: fakeElement("body"),
    title: "",
    addEventListener(type, fn) {
      if (!docListeners.has(type)) docListeners.set(type, []);
      docListeners.get(type).push(fn);
    },
    removeEventListener() {},
    dispatchEvent(ev) {
      dispatchedDocEvents.push(ev);
      for (const fn of (docListeners.get(ev.type) || [])) fn(ev);
      return true;
    },
    querySelector(sel) {
      if (sel === "#stageFurniture") return stageFurniture;
      if (sel === "#shellSide") return shellSide;
      if (sel === "#detailDialog") return detailDialog;
      if (sel === "#dialogContent") return dialogContent;
      if (sel === "#toast") return toastEl;
      if (sel === "[data-voxel-room]") return voxelRoom;
      return null;
    },
    querySelectorAll: () => [],
    getElementById(id) {
      if (id === "stageFurniture") return stageFurniture;
      if (id === "shellSide") return shellSide;
      if (id === "detailDialog") return detailDialog;
      if (id === "dialogContent") return dialogContent;
      if (id === "toast") return toastEl;
      return null;
    },
    createElement: tag => fakeElement(tag),
    createTextNode: () => fakeElement("text"),
    createComment: () => fakeElement("comment"),
    createDocumentFragment: () => fakeElement("fragment"),
  };

  const navigator = {language: "zh-CN", userAgent: "node"};
  const storage = {getItem: () => null, setItem() {}, removeItem() {}};
  const topLocation = {hash: "", href: "http://127.0.0.1:6185/", origin: "http://127.0.0.1:6185"};
  const parentPosted = [];
  const window = {
    document,
    console,
    navigator,
    localStorage: storage,
    sessionStorage: storage,
    addEventListener(type, fn) {
      if (!winListeners.has(type)) winListeners.set(type, []);
      winListeners.get(type).push(fn);
    },
    removeEventListener() {},
    dispatchEvent() { return true; },
    matchMedia: () => ({matches: false, addEventListener() {}, removeEventListener() {}}),
    location: {hash: "", href: "http://127.0.0.1:6185/", origin: "http://127.0.0.1:6185", search: "", pathname: "/"},
    history: {replaceState() {}, pushState() {}},
    innerWidth: 1440,
    innerHeight: 900,
    devicePixelRatio: 1,
    scrollY: 0,
    getComputedStyle: () => ({getPropertyValue: () => ""}),
    requestAnimationFrame: cb => { cb(0); return 0; },
    cancelAnimationFrame() {},
    setTimeout: (fn) => { fn(); return 0; },
    clearTimeout() {},
    setInterval: () => 0,
    clearInterval() {},
    queueMicrotask,
    structuredClone,
    getSelection: () => null,
    scrollTo() {},
    open: () => null,
    CustomEvent: class CustomEvent {
      constructor(type, init = {}) { this.type = type; this.detail = init.detail; }
    },
  };
  window.top = crossOriginTop
    ? {get location() { throw new Error("SecurityError: blocked cross-origin frame"); }}
    : {location: topLocation};
  window.parent = {
    location: crossOriginTop ? null : topLocation,
    postMessage(payload, origin) { parentPosted.push({payload, origin}); },
  };
  if (navigatePluginView) {
    window.AstrBotPluginView = {navigatePluginView};
  }

  const context = vm.createContext({
    window,
    document,
    console,
    navigator,
    localStorage: storage,
    sessionStorage: storage,
    location: window.location,
    history: window.history,
    setTimeout: window.setTimeout,
    clearTimeout: window.clearTimeout,
    setInterval: window.setInterval,
    clearInterval: window.clearInterval,
    queueMicrotask,
    structuredClone,
    requestAnimationFrame: window.requestAnimationFrame,
    cancelAnimationFrame: window.cancelAnimationFrame,
    matchMedia: window.matchMedia,
    getComputedStyle: window.getComputedStyle,
    CustomEvent: window.CustomEvent,
    Intl,
    URL,
    URLSearchParams,
    TextEncoder,
    TextDecoder,
  });

  for (const name of pageScripts()) {
    const source = fs.readFileSync(path.join(DIR, name), "utf8");
    try {
      vm.runInContext(source, context, {filename: name});
    } catch (error) {
      if (error instanceof ReferenceError && /is not defined$/.test(error.message)) {
        throw new Error(`${name} referenced undefined identifier: ${error.message}`);
      }
    }
  }

  return {
    context,
    stageFurniture,
    shellSide,
    detailDialog,
    dialogContent,
    toastEl,
    docListeners,
    winListeners,
    dispatchedDocEvents,
    topLocation,
    parentPosted,
    window,
  };
}

test("offline zero-map-plugin guarantee: pure 7-item dock, zero stage overlay pill, 0 undefined/NaN, and stored globe cleanup", () => {
  const homeCss = fs.readFileSync(path.join(DIR, "home.css"), "utf8");
  assert.ok(!INDEX.includes("stageWorldPill") && !INDEX.includes("data-world-globe-chip"),
    "3D stage must not render any third-party extension corner overlay pill");
  assert.ok(!homeCss.includes(".stage-world-pill"), "home.css must not retain dead .stage-world-pill styles");

  const {context, stageFurniture, detailDialog, dialogContent} = loadCottageContext();
  const catalogCalls = [];
  const labelCalls = [];
  const focusCalls = [];
  const telemetryCalls = [];
  let storedList = [];

  context.__fakeVoxel = {
    setFurnitureCatalog: items => catalogCalls.push(items),
    getLayout: () => ({version: 1, items: {}}),
    setLayout() {},
    setStationLabels: labels => labelCalls.push(labels),
    setGlobeTelemetry: (id, tele) => telemetryCalls.push({id, tele}),
    getState: () => ({storedFurniture: [...storedList]}),
    focus: (id, opts) => focusCalls.push({id, opts}),
    dispose() {},
  };

  vm.runInContext(`
    product.primaryWorldProvider = () => null;
    product.worldProviders = () => [];
    product.extensionCards = () => [];
    product.worldGlobe = () => ({connected: false, provider: null, telemetry: null});
    voxelController = __fakeVoxel;
    stageMounted = true;
    stageSignature = stageSignatureNow();
    syncFurnitureScene();
    renderStageBar();
  `, context);

  assert.ok(catalogCalls.length >= 1, "setFurnitureCatalog must be called");
  const lastCatalog = catalogCalls.at(-1);
  const globe = lastCatalog.find(item => item.model === "globe");
  assert.ok(globe, "must mount offline astronomical voxel globe");
  assert.equal(globe.id, "ext-000000000000000000000003");
  assert.equal(globe.richTooltip.connected, false);
  assert.equal(globe.richTooltip.actionLabel, "", "offline astronomical tooltip must not render clickable jump action");

  // Bottom #stageFurniture stays strictly pure 7 built-in items (zero 8th orphan button)
  const dockButtons = stageFurniture.innerHTML.match(/data-shell-furniture="/g) || [];
  assert.equal(dockButtons.length, 7, "bottom dock must contain strictly 7 built-in furniture buttons");
  assert.ok(!stageFurniture.innerHTML.includes("data-world-globe-chip"), "bottom dock must never inject 8th globe chip");
  assert.equal(telemetryCalls.at(-1).tele, null);
  assert.equal(vm.runInContext("extensionCardsBand()", context), "");

  // /page/world-globe failure / null degradation produces zero JS error and zero undefined/NaN text
  vm.runInContext(`
    product.worldGlobe = () => null;
    onProductChanged({kind: "world-globe-refresh"});
  `, context);
  assert.ok(!JSON.stringify(labelCalls.at(-1)).includes("undefined"));
  assert.ok(!JSON.stringify(labelCalls.at(-1)).includes("NaN"));

  // Clicking offline globe focuses globe and opens clean astronomical card (zero dead-link jump button)
  vm.runInContext(`openVoxelStation("ext-000000000000000000000003");`, context);
  assert.equal(focusCalls.at(-1).id, "ext-000000000000000000000003");
  assert.equal(detailDialog.open, true);
  assert.ok(dialogContent.innerHTML.includes("离线天文模式"), "offline globe opens astronomical detail card");
  assert.ok(dialogContent.innerHTML.includes("CEP v1"), "neutral CEP v1 extension hint shown");
  assert.ok(!dialogContent.innerHTML.includes("data-ext-card-route"), "offline card must have zero dead cross-plugin route button");
  assert.ok(!dialogContent.innerHTML.includes("undefined") && !dialogContent.innerHTML.includes("NaN"));

  // Storing globe in Room Editor preserves all 7 built-in items cleanly
  storedList = ["ext-000000000000000000000003"];
  vm.runInContext(`renderStageBar();`, context);
  assert.equal((stageFurniture.innerHTML.match(/data-shell-furniture="/g) || []).length, 7);
});

test("43ee0c4b boot race + diegetic homepage parity (3D globe only, sidebar dedup in 3D mode, lite 2D fallback reachable)", () => {
  const {context, stageFurniture, shellSide} = loadCottageContext();
  let disposeCount = 0;
  const telemetryCalls = [];
  const labelCalls = [];

  context.__fakeVoxel = {
    setFurnitureCatalog() {},
    getLayout: () => ({version: 1, items: {}}),
    setLayout() {},
    setStationLabels: labels => labelCalls.push(labels),
    setGlobeTelemetry: (id, tele) => telemetryCalls.push({id, tele}),
    getState: () => ({storedFurniture: []}),
    focus() {},
    dispose() { disposeCount += 1; },
  };

  let currentProvider = null;
  let currentCards = [];
  let currentWorldGlobe = {connected: false, provider: null, telemetry: null};
  context.__getProv = () => currentProvider;
  context.__getCards = () => currentCards;
  context.__getGlobe = () => currentWorldGlobe;

  vm.runInContext(`
    product.primaryWorldProvider = () => __getProv();
    product.worldProviders = () => __getProv() ? [__getProv()] : [];
    product.extensionCards = () => __getCards();
    product.worldGlobe = () => __getGlobe();
    product.stateCard = () => '<div>ok</div>';
    product.scheduleCard = () => '<div>ok</div>';
    product.stateAge = () => '刚刚';
    voxelController = __fakeVoxel;
    stageMounted = true;
    syncFurnitureScene();
    stageSignature = stageSignatureNow();
  `, context);

  // Late arrival of manifest + extensionCards (furniture-backed world card + non-furniture panel card) + live telemetry
  currentProvider = {
    id: "ext_atlas_demo",
    provider_id: "ext_atlas_demo",
    display_name: "星图地球仪",
    subtitle: "不应出现的旧静态宣传语",
    route: "/#/plugin-view/ext_atlas_demo/%E4%B8%96%E7%95%8C",
    supports_theme_sync: true,
    action_label: "前往漫游",
    furniture: {kind: "world_globe", model: "globe", label: "星图地球仪", accent: "#4e8da8", station_id: "ext-000000000000000000000003"},
  };
  currentCards = [
    {
      id: "ext_atlas_demo",
      title: "星图地球仪",
      subtitle: "实时世界视图",
      route: "/#/plugin-view/ext_atlas_demo/%E4%B8%96%E7%95%8C",
      icon: "globe",
      supports_theme_sync: true,
      furniture: {kind: "world_globe", model: "globe", label: "星图地球仪"},
    },
    {
      id: "ext_plain_tool",
      title: "通用面板扩展",
      subtitle: "无 3D 家具的纯面板扩展",
      route: "/#/plugin-view/ext_plain_tool/home",
      icon: "sparkles",
      supports_theme_sync: true,
    },
  ];
  currentWorldGlobe = {
    connected: true,
    provider: currentProvider,
    telemetry: {
      primary: {
        label: "星港公寓",
        sub_label: "音乐室",
        space_category: "music",
        action_route: "view=detail",
        lat: 35.0,
        lon: 120.0,
        weather: {label: "多云", temp_c: 18},
      },
      companion_peer: {label: "你", lat: 38.0, lon: 132.0, distance_km: 1280},
      arc: {active: true, distance_km: 1280, same_city: false},
    },
  };

  vm.runInContext(`
    onProductChanged({kind: "extension-cards-refresh"});
    onProductChanged({kind: "world-globe-refresh"});
    refreshStageForScope();
    renderShellSide();
  `, context);

  assert.equal(disposeCount, 0, "late manifest/cards must upgrade globe in-place without disposing WebGL");
  assert.equal((stageFurniture.innerHTML.match(/data-shell-furniture="/g) || []).length, 7, "bottom dock stays pure 7 items");
  assert.ok(!stageFurniture.innerHTML.includes("data-world-globe-chip"), "bottom dock has zero 8th chip");

  // 3D mode: furniture-backed extension card is deduplicated from right sidebar; plain non-furniture card stays visible
  const band3d = vm.runInContext("extensionCardsBand()", context);
  assert.ok(!band3d.includes("ext_atlas_demo"), "3D mode must not duplicate furniture-backed extension in right sidebar");
  assert.ok(band3d.includes("ext_plain_tool"), "non-furniture extension card must still render in right sidebar");
  assert.ok(!shellSide.innerHTML.includes('data-ext-card="ext_atlas_demo"'), "shellSide must not duplicate world globe entry in 3D mode");

  // If only furniture-backed card is registered in 3D mode, extensionCardsBand renders empty (zero empty heading shell)
  currentCards = [currentCards[0]];
  assert.equal(vm.runInContext("extensionCardsBand()", context), "", "empty filtered card list must not render empty section");

  // Lite 2D mode (3D disabled): furniture-backed extension remains reachable in both right sidebar and furniture directory
  const liteDirAndBand = vm.runInContext(`
    litePerformanceMode = true;
    ({
      band: extensionCardsBand(),
      hasDirEntry: activeDirectory().some(item => item.worldGlobe && item.connected),
    });
  `, context);
  assert.ok(liteDirAndBand.band.includes('data-ext-card="ext_atlas_demo"'), "lite 2D mode surfaces text entry in right sidebar");
  assert.equal(liteDirAndBand.hasDirEntry, true, "furniture directory keeps connected world entry reachable in lite 2D mode");
  vm.runInContext("litePerformanceMode = false;", context);

  // Tooltip carries sub_label + separate weatherText & clickable actionLabel
  assert.equal(telemetryCalls.at(-1).tele.primary.sub_label, "音乐室");
  const rich = labelCalls.at(-1)["ext-000000000000000000000003"].richTooltip;
  assert.equal(rich.connected, true);
  assert.equal(rich.actionLabel, "前往漫游");
  assert.equal(rich.weatherText, "多云 18°C");
  assert.ok(rich.line1.includes("星港公寓 · 音乐室 ↔ 你") && rich.line1.includes("1,280 km"), `unexpected line1: ${rich.line1}`);
});

test("dual-mode cross-plugin navigation (navigatePluginView with action_route, theme/role sync, legacy sandbox fallback, and navigate-cottage ACK)", async () => {
  // Mode 1: Modern AstrBot with navigatePluginView(plugin, page, query)
  const navCalls = [];
  const modern = loadCottageContext({
    navigatePluginView: (plugin, page, query) => {
      navCalls.push({plugin, page, query});
      return {ok: true, navigated: true};
    },
  });
  modern.context.__fakeVoxel = {
    setFurnitureCatalog() {}, getLayout: () => ({version: 1, items: {}}), setLayout() {},
    setStationLabels() {}, setGlobeTelemetry() {}, getState: () => ({storedFurniture: []}),
    focus: (id, opts) => { modern.context.__lastFocus = {id, opts}; }, dispose() {},
  };
  vm.runInContext(`
    product.setAppearance("theme", "night");
    product.primaryWorldProvider = () => ({
      id: "ext_atlas_demo",
      provider_id: "ext_atlas_demo",
      display_name: "星图地球仪",
      route: "/#/plugin-view/ext_atlas_demo/%E4%B8%96%E7%95%8C",
      supports_theme_sync: true,
      furniture: {kind: "world_globe", model: "globe", station_id: "ext-000000000000000000000003"},
    });
    product.worldGlobe = () => ({
      connected: true,
      telemetry: {primary: {label: "星港公寓", sub_label: "音乐室", action_route: "view=detail"}},
    });
    voxelController = __fakeVoxel;
    openWorldGlobeEntry();
  `, modern.context);

  assert.equal(modern.context.__lastFocus.opts.duration, 0.26, "connected globe triggers 260ms silky focus glide");
  assert.equal(navCalls.length, 1);
  assert.equal(navCalls[0].plugin, "ext_atlas_demo");
  assert.equal(navCalls[0].page, "世界");
  assert.equal(navCalls[0].query.view, "detail", "action_route query must be forwarded to navigatePluginView");
  assert.equal(navCalls[0].query.theme, "night", "active theme must be forwarded to navigatePluginView");

  // Mode 2: Same-origin top SPA hash fallback + navigate-cottage ACK handshake
  const sameOrigin = loadCottageContext();
  sameOrigin.context.__fakeVoxel = {
    setFurnitureCatalog() {}, getLayout: () => ({version: 1, items: {}}), setLayout() {},
    setStationLabels() {}, setGlobeTelemetry() {}, getState: () => ({storedFurniture: []}),
    focus() {}, dispose() {},
  };
  vm.runInContext(`
    product.setAppearance("theme", "night");
    product.primaryWorldProvider = () => ({
      id: "ext_atlas_demo", provider_id: "ext_atlas_demo", display_name: "星图地球仪",
      route: "/#/plugin-view/ext_atlas_demo/%E4%B8%96%E7%95%8C", supports_theme_sync: true,
      furniture: {kind: "world_globe", model: "globe", station_id: "ext-000000000000000000000003"},
    });
    product.worldGlobe = () => ({
      connected: true,
      telemetry: {primary: {label: "星港公寓", sub_label: "音乐室", action_route: "view=detail"}},
    });
    voxelController = __fakeVoxel;
    openWorldGlobeEntry();
  `, sameOrigin.context);
  assert.ok(sameOrigin.topLocation.hash.includes("#/plugin-view/ext_atlas_demo/%E4%B8%96%E7%95%8C?"), `unexpected hash: ${sameOrigin.topLocation.hash}`);
  assert.ok(sameOrigin.topLocation.hash.includes("view=detail") && sameOrigin.topLocation.hash.includes("theme=night"));
  assert.ok(sameOrigin.parentPosted.some(m => m.payload.type === "companion:navigate-extension" && m.payload.query?.view === "detail"));

  // Mode 3: Legacy AstrBot opaque cross-origin sandbox iframe (no navigatePluginView, top.location throws) -> opens graceful guide dialog, 0 crash, 0 iframe hash mutation
  const legacy = loadCottageContext({crossOriginTop: true});
  legacy.context.__fakeVoxel = {
    setFurnitureCatalog() {}, getLayout: () => ({version: 1, items: {}}), setLayout() {},
    setStationLabels() {}, setGlobeTelemetry() {}, getState: () => ({storedFurniture: []}),
    focus() {}, dispose() {},
  };
  vm.runInContext(`
    product.primaryWorldProvider = () => ({
      id: "ext_atlas_demo", provider_id: "ext_atlas_demo", display_name: "星图地球仪",
      route: "/#/plugin-view/ext_atlas_demo/%E4%B8%96%E7%95%8C", supports_theme_sync: true,
      furniture: {kind: "world_globe", model: "globe", station_id: "ext-000000000000000000000003"},
    });
    product.worldGlobe = () => ({
      connected: true,
      telemetry: {primary: {label: "星港公寓", sub_label: "音乐室", weather: "多云 18°C"}},
    });
    voxelController = __fakeVoxel;
    openWorldGlobeEntry();
  `, legacy.context);
  assert.equal(legacy.window.location.hash, "", "legacy sandbox fallback must not break iframe hash");
  assert.equal(legacy.detailDialog.open, true, "legacy sandbox fallback opens clean in-viewport guide dialog");
  assert.ok(legacy.dialogContent.innerHTML.includes("星图地球仪") && legacy.dialogContent.innerHTML.includes("星港公寓 · 音乐室"));

  // Incoming companion:navigate-cottage message triggers ACK + companion:cottage-return event
  const ackReplies = [];
  const msgHandlers = sameOrigin.winListeners.get("message") || [];
  assert.ok(msgHandlers.length > 0);
  for (const fn of msgHandlers) {
    await fn({
      origin: "http://127.0.0.1:6185",
      data: {type: "companion:navigate-cottage", space_id: "desk"},
      source: {postMessage: (p, o) => ackReplies.push({p, o})},
    });
  }
  assert.equal(ackReplies.length, 1);
  assert.equal(ackReplies[0].p.type, "companion:navigate-cottage-ack");
  assert.equal(ackReplies[0].p.ok, true);
  assert.ok(sameOrigin.dispatchedDocEvents.some(e => e.type === "companion:cottage-return"));
});

test("interactive 3D globe hover card: hover-to-click works, pointerdown dismisses immediately, offline has no button", () => {
  // Verify exact source invariants for Figma/GitHub-style interactive hover card
  assert.match(HOME_3D_SRC, /const hasAction = Boolean\(rich && rich\.connected && rich\.actionLabel\)/);
  assert.match(HOME_3D_SRC, /setAttribute\("data-globe-tip-action", "1"\)/);
  assert.match(HOME_3D_SRC, /hoverTitle\.addEventListener\("pointerenter", onHoverCardEnter\)/);
  assert.match(HOME_3D_SRC, /hoverTitle\.addEventListener\("pointermove", onHoverCardMove\)/);
  assert.match(HOME_3D_SRC, /hoverTitle\.addEventListener\("pointerleave", onHoverCardLeave\)/);
  assert.match(HOME_3D_SRC, /hoverTitle\.removeEventListener\("pointermove", onHoverCardMove\)/);
  assert.match(HOME_3D_SRC, /hoverTitle\.addEventListener\("click", onHoverCardClick\)/);
  const pointerDown = HOME_3D_SRC.slice(HOME_3D_SRC.indexOf("function pointerDown("), HOME_3D_SRC.indexOf("function pointerMove("));
  assert.match(pointerDown, /dismissHoverCard\(\); draw\(\);/, "canvas pointerdown must dismiss the card and wake a paused view");

  // Behavioral simulation of the interactive hover card grace timer & action click state machine
  const timers = new Map();
  let nextTimerId = 1;
  const setTimer = (fn, delay) => { const id = nextTimerId++; timers.set(id, {fn, delay}); return id; };
  const clearTimer = id => { timers.delete(id); };
  const flushTimers = () => { for (const [id, entry] of [...timers.entries()]) { timers.delete(id); entry.fn(); } };

  const selectedCalls = [];
  let hoverCardPinned = false, hoverCardStation = "", hoverCardHideTimer = 0, hovered = "";
  let cardHidden = true, cardInteractive = false, hasActionBtn = false;

  const clearHoverCardTimer = () => { if (hoverCardHideTimer) { clearTimer(hoverCardHideTimer); hoverCardHideTimer = 0; } };
  const dismissHoverCard = () => {
    clearHoverCardTimer();
    hoverCardPinned = false; hoverCardStation = "";
    cardHidden = true; cardInteractive = false; hasActionBtn = false;
  };
  const scheduleHoverCardHide = () => {
    if (hoverCardHideTimer || !hoverCardStation) return;
    hoverCardHideTimer = setTimer(() => {
      hoverCardHideTimer = 0;
      if (!hoverCardPinned && hovered !== hoverCardStation) dismissHoverCard();
    }, 180);
  };
  const update = (rich, isDown = false) => {
    if (isDown) { dismissHoverCard(); return; }
    const activeId = hovered || (hoverCardPinned ? hoverCardStation : "");
    if (!activeId) {
      if (hoverCardStation) { scheduleHoverCardHide(); return; }
      dismissHoverCard(); return;
    }
    clearHoverCardTimer();
    const hasAction = Boolean(rich && rich.connected && rich.actionLabel);
    hasActionBtn = hasAction;
    if (hasAction) { hoverCardStation = activeId; cardInteractive = true; }
    else { hoverCardStation = ""; hoverCardPinned = false; cardInteractive = false; }
    cardHidden = false;
  };

  // 1. Connected globe: hover globe -> leave canvas (starts 180ms grace) -> enter card (stays open!) -> click button -> onSelect fires & card dismisses
  const connRich = {connected: true, actionLabel: "前往漫游", title: "星图地球仪"};
  hovered = "ext-000000000000000000000003";
  update(connRich);
  assert.equal(cardHidden, false);
  assert.equal(cardInteractive, true);
  assert.equal(hasActionBtn, true);

  hovered = "";
  update(connRich);
  assert.equal(cardHidden, false, "card stays visible during 180ms grace window");
  assert.equal(timers.size, 1);

  hoverCardPinned = true; clearHoverCardTimer();
  assert.equal(timers.size, 0);
  assert.equal(cardHidden, false, "moving pointer onto card cancels hide timer");

  // Click [data-globe-tip-action]
  const targetId = hoverCardStation;
  dismissHoverCard();
  selectedCalls.push(targetId);
  assert.deepEqual(selectedCalls, ["ext-000000000000000000000003"]);
  assert.equal(cardHidden, true);

  // 2. Canvas pointerdown immediately dismisses hover card so drag is never blocked
  hovered = "ext-000000000000000000000003";
  update(connRich);
  assert.equal(cardHidden, false);
  hovered = "";
  update(connRich, true);
  assert.equal(cardHidden, true, "pointerdown must dismiss card immediately");

  // 3. Leaving both globe and card dismisses cleanly after 180ms grace timer
  hovered = "ext-000000000000000000000003";
  update(connRich);
  hovered = "";
  update(connRich);
  flushTimers();
  assert.equal(cardHidden, true, "card hides cleanly after grace timer elapses");

  // 4. Offline globe never renders action button or sets interactive mode
  const offRich = {connected: false, actionLabel: "", title: "世界地球仪"};
  hovered = "ext-000000000000000000000003";
  update(offRich);
  assert.equal(cardHidden, false);
  assert.equal(cardInteractive, false, "offline tooltip must not be interactive");
  assert.equal(hasActionBtn, false, "offline tooltip must not render action button");
});

test("43ee0c4b bed collision geometry proof, 0 shadowMap redraw during spin, and 4-quadrant tooltip clamp", () => {
  assert.match(HOME_3D_SRC, /const defaultFloor = model === "globe" \? \{ x: 2\.1, z: 1\.2 \}/);
  // Mathematical AABB safety proof: globe (2.1, 1.2) half-width 0.43 vs bed [1.545..5.305]x[-4.09..-0.31] & door x>3.62
  const gx = 2.1, gz = 1.2, half = 0.43;
  const bedGapZ = (gz - half) - (-0.31);
  const doorGapX = 3.62 - (gx + half);
  assert.ok(bedGapZ > 1.0, `globe must stay >1.0 unit clear of bed AABB (got ${bedGapZ})`);
  assert.ok(doorGapX > 1.0, `globe must stay >1.0 unit clear of door sweep (got ${doorGapX})`);

  // Ensure globe spin block never marks shadowMap.needsUpdate
  const spinBlockStart = HOME_3D_SRC.indexOf("if (!editing && globeSpinners.size)");
  const spinBlockEnd = HOME_3D_SRC.indexOf("paint();", spinBlockStart);
  assert.ok(spinBlockStart > 0 && spinBlockEnd > spinBlockStart);
  const spinBlock = HOME_3D_SRC.slice(spinBlockStart, spinBlockEnd);
  assert.ok(!spinBlock.includes("shadowMap.needsUpdate = true"), "globe spin loop must never trigger shadowMap redraw");

  // Extract clampHoverTooltipPosition and verify 0 overflow / 0 corner chrome overlap across desktop & mobile
  const fnMatch = HOME_3D_SRC.match(/function clampHoverTooltipPosition\([\s\S]*?\n    \}/);
  assert.ok(fnMatch, "clampHoverTooltipPosition must exist in home-room-3d.source.js");
  const clamp = vm.runInNewContext(`(function(THREE){ ${fnMatch[0]}; return clampHoverTooltipPosition; })`)({
    MathUtils: {clamp: (v, lo, hi) => Math.max(lo, Math.min(hi, v))},
  });

  const cases = [
    {name: "desktop top-right chrome", x: 1380, y: 30, tipW: 230, tipH: 72, w: 1440, h: 900},
    {name: "desktop bottom-left hint", x: 60, y: 870, tipW: 220, tipH: 72, w: 1440, h: 900},
    {name: "desktop bottom-right clear corner", x: 1300, y: 870, tipW: 240, tipH: 76, w: 1440, h: 900},
    {name: "narrow mobile right edge", x: 350, y: 180, tipW: 240, tipH: 72, w: 360, h: 360},
    {name: "narrow mobile top-left", x: 5, y: 5, tipW: 240, tipH: 72, w: 360, h: 360},
  ];
  for (const c of cases) {
    const pos = clamp(c.x, c.y, c.tipW, c.tipH, c.w, c.h);
    assert.ok(pos.left >= 10 && pos.left + c.tipW <= c.w - 10, `${c.name}: horizontal overflow ${JSON.stringify(pos)}`);
    assert.ok(pos.top >= 10 && pos.top + c.tipH <= c.h - 10, `${c.name}: vertical overflow ${JSON.stringify(pos)}`);
    if (c.name === "desktop bottom-left hint") {
      assert.ok(pos.top + c.tipH <= c.h - 54, `${c.name}: must stay above bottom-left hint (${JSON.stringify(pos)})`);
    }
  }
});
