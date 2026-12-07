"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const INDEX = fs.readFileSync(path.join(DIR, "index.html"), "utf8");

function fakeElement(tagName = "div") {
  const attrs = new Map();
  return {
    tagName: String(tagName).toUpperCase(),
    classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
    dataset: {},
    style: {},
    children: [],
    childNodes: [],
    innerHTML: "",
    textContent: "",
    value: "",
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

function loadAppContext({cards = [], navigatePluginView = null} = {}) {
  const shellSide = fakeElement("aside");
  const listeners = new Map();
  const document = {
    readyState: "complete",
    hidden: false,
    documentElement: fakeElement("html"),
    head: fakeElement("head"),
    body: fakeElement("body"),
    title: "",
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener() {},
    querySelector(sel) {
      if (sel === "#shellSide") return shellSide;
      return null;
    },
    querySelectorAll: () => [],
    getElementById(id) {
      if (id === "shellSide") return shellSide;
      return null;
    },
    createElement: tag => fakeElement(tag),
    createTextNode: () => fakeElement("text"),
    createComment: () => fakeElement("comment"),
    createDocumentFragment: () => fakeElement("fragment"),
  };
  const navigator = {language: "zh-CN", userAgent: "node"};
  const storage = {getItem: () => null, setItem() {}, removeItem() {}};
  const window = {
    document,
    console,
    navigator,
    localStorage: storage,
    sessionStorage: storage,
    addEventListener() {},
    removeEventListener() {},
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
    setTimeout: () => 0,
    clearTimeout() {},
    setInterval: () => 0,
    clearInterval() {},
    queueMicrotask,
    structuredClone,
    getSelection: () => null,
    scrollTo() {},
    open: () => null,
  };
  window.top = window;
  window.parent = window;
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
    Intl,
    URL,
    URLSearchParams,
    TextEncoder,
    TextDecoder,
  });

  const scripts = pageScripts();
  for (const name of scripts) {
    const source = fs.readFileSync(path.join(DIR, name), "utf8");
    try {
      vm.runInContext(source, context, {filename: name});
    } catch (error) {
      if (error instanceof ReferenceError && /is not defined$/.test(error.message)) {
        throw new Error(`${name} referenced undefined identifier: ${error.message}`);
      }
    }
  }

  let currentCards = cards.slice();
  context.__setCards = next => { currentCards = next.slice(); };
  vm.runInContext(`
    product.extensionCards = () => __getCards();
    product.stateCard = () => '<div data-test-state>精力 76 · 客厅</div>';
    product.scheduleCard = () => '<div data-test-schedule>14:00 练琴</div>';
    product.stateAge = () => '刚刚';
  `, Object.assign(context, {__getCards: () => currentCards.map(c => ({...c}))}));

  return {context, shellSide, listeners, window};
}

test("extensionCardsBand and renderShellSide render cleanly with non-empty cards and escape HTML", () => {
  const {context, shellSide} = loadAppContext({
    cards: [
      {
        id: 'ext_demo"1',
        title: "空间扩展 <script>alert(1)</script>",
        subtitle: "3D 场景 & 实时状态",
        route: "/#/plugin-view/demo_ext/%E7%A9%BA%E9%97%B4%E6%89%A9%E5%B1%95",
        icon: "globe",
        supports_theme_sync: true,
      },
      {
        id: "ext_bad_proto",
        title: "危险协议拦截",
        subtitle: "只展示标题",
        route: "javascript:alert(1)",
        icon: "../bad icon!",
      },
    ],
  });

  const band = vm.runInContext("extensionCardsBand()", context);
  assert.ok(band.includes('data-extension-cards'), "expected extension cards section");
  assert.ok(band.includes("&lt;script&gt;alert(1)&lt;/script&gt;"), "title must be HTML-escaped");
  assert.ok(band.includes("3D 场景 &amp; 实时状态"), "subtitle must be HTML-escaped");
  assert.ok(band.includes('data-ext-card="ext_demo&quot;1"'), "card id must be attribute-escaped");
  assert.ok(band.includes('data-lucide="globe"'), "valid lucide icon preserved");
  assert.ok(band.includes('data-lucide="puzzle"'), "invalid icon falls back to puzzle");
  assert.ok(!band.includes("javascript:"), "dangerous route protocol must be stripped");

  // Crucial regression: renderShellSide must not throw ReferenceError and must paint real state + schedule + cards
  assert.doesNotThrow(() => vm.runInContext("renderShellSide()", context));
  assert.ok(shellSide.innerHTML.includes("data-test-state"), "state card must render alongside extension cards");
  assert.ok(shellSide.innerHTML.includes("data-test-schedule"), "schedule card must render alongside extension cards");
  assert.ok(shellSide.innerHTML.includes("data-extension-cards"), "extension cards band must render in #shellSide");
});

test("extensionCardsBand returns empty string when no extension cards are registered", () => {
  const {context, shellSide} = loadAppContext({cards: []});
  assert.equal(vm.runInContext("extensionCardsBand()", context), "");
  assert.doesNotThrow(() => vm.runInContext("renderShellSide()", context));
  assert.ok(shellSide.innerHTML.includes("data-test-state"));
  assert.ok(!shellSide.innerHTML.includes("data-extension-cards"));
});

test("onProductChanged handles extension-cards-refresh via renderShellSide without full re-render", () => {
  const {context, shellSide} = loadAppContext({cards: []});
  vm.runInContext("renderShellSide()", context);
  assert.ok(!shellSide.innerHTML.includes("data-extension-cards"));

  context.__setCards([{id: "ext_live", title: "实时扩展", subtitle: "动态挂载", route: "/#/plugin-view/demo/view", icon: "compass"}]);
  let fullRenderCalls = 0;
  context.__markFullRender = () => { fullRenderCalls += 1; };
  vm.runInContext("render = () => __markFullRender(); onProductChanged({kind: 'extension-cards-refresh'});", context);
  assert.equal(fullRenderCalls, 0, "extension-cards-refresh must not trigger a full-page render");
  assert.ok(shellSide.innerHTML.includes("实时扩展"), "sidebar must immediately display newly registered card");
});

test("extCardRoute click handler supports both /plugin-page/ and /plugin-view/ routes", async () => {
  const calls = [];
  const {listeners} = loadAppContext({
    navigatePluginView: async (pluginName, pageName) => {
      calls.push({pluginName, pageName});
      return {ok: true, navigated: true};
    },
  });
  const clickHandlers = listeners.get("click") || [];
  assert.ok(clickHandlers.length > 0, "document click listener must be registered");

  for (const route of [
    "/#/plugin-page/demo_ext_429/%E7%A4%BA%E4%BE%8B%E9%A1%B5",
    "/#/plugin-view/demo_ext_430/%E6%96%B0%E8%A7%86%E5%9B%BE",
  ]) {
    const button = fakeElement("button");
    button.dataset.extCardRoute = route;
    button.dataset.extCardId = "demo";
    button.closest = sel => (typeof sel === "string" && (sel.includes("data-ext-card-route") || sel === "button" || sel.startsWith("button,") || sel.includes(",button"))) ? button : null;
    const event = {target: button, preventDefault() {}};
    for (const fn of clickHandlers) fn(event);
  }
  await new Promise(resolve => setImmediate(resolve));

  assert.deepEqual(calls, [
    {pluginName: "demo_ext_429", pageName: "示例页"},
    {pluginName: "demo_ext_430", pageName: "新视图"},
  ]);
});
