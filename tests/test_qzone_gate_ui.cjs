"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE_DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const readPage = (file) => fs.readFileSync(path.join(PAGE_DIR, file), "utf8");

function loadEditorsAndSearch() {
  const windowObj = {
    document: {
      hidden: false,
      body: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} } },
      documentElement: { dataset: {} },
      addEventListener() {},
      removeEventListener() {},
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: () => null,
      createElement: () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, appendChild() {} }),
    },
    location: { hash: "", pathname: "/", search: "" },
    history: { replaceState() {}, pushState() {} },
    addEventListener() {},
    removeEventListener() {},
    scrollTo() {},
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionWorkbench: {
      escapeHTML: (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
    },
    CompanionProduct: {
      scopeKey: () => "test",
      role: () => ({ role_id: "role-1", config_api: "/api/config" }),
      target: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
      roleTarget: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
      targets: () => [],
      manifest: { extensions: [], providers: [] },
      connection: () => ({ state: "connected", label: "已连接" }),
      appearance: () => ({ theme: "warm", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      followLight: () => false,
      request: async () => ({}),
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document: windowObj.document,
    globalThis: windowObj,
    location: windowObj.location,
    history: windowObj.history,
    console,
    structuredClone,
    setTimeout,
    clearTimeout,
    requestAnimationFrame: (cb) => cb(),
    matchMedia: windowObj.matchMedia,
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    URLSearchParams,
    RegExp,
    Intl,
    Math,
    Date,
    JSON,
    Object,
    Array,
    Map,
    Set,
    Number,
    String,
    Boolean,
    Promise,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  for (const file of ["shell.js", "page-guards.js", "search-engine.js", "config-editor.js"]) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }
  const appSrc = readPage("app.js");
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  assert.ok(cutoff > 0, "expected app.js bootstrap cutoff");
  vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });
  return { ctx, win: windowObj };
}

test("QZone config spec exposes 空间动态与评论智能门控 with 3 exact modes", () => {
  const { win } = loadEditorsAndSearch();
  const qzone = win.CompanionConfigEditors.spec.qzone;
  assert.ok(qzone, "qzone config spec must exist");
  assert.equal(qzone.labels.qzone_gate_engine, "空间动态与评论智能门控");
  assert.deepEqual(JSON.parse(JSON.stringify(qzone.choices.qzone_gate_engine)), {
    auto_jev: "自动优先 Laya JEV",
    llm: "轻量 LLM 辅助",
    rules_only: "仅本地规则",
  });
  assert.ok(qzone.helps.qzone_gate_engine && qzone.helps.qzone_gate_engine.includes("Laya JEV"));
  assert.ok(qzone.order.includes("qzone_gate_engine"), "qzone_gate_engine must be in qzone.order");
  const switches = qzone.sections.find((section) => section.id === "switches");
  assert.ok(switches && switches.fields.includes("qzone_gate_engine"));
});

test("the QQ Zone and image panels place existing backend settings in their editable sections", () => {
  const { win } = loadEditorsAndSearch();
  const spec = win.CompanionConfigEditors.spec;
  const life = spec.qzone.sections.find(section => section.id === "life");
  for (const field of ["life_publish_style_preset", "life_publish_length_rhythm",
    "life_publish_allow_photo_only", "life_publish_respect_sleep"]) {
    assert.ok(life.fields.includes(field));
    assert.ok(spec.qzone.labels[field]);
  }
  assert.deepEqual(Object.keys(spec.qzone.choices.life_publish_style_preset), ["natural_feed", "minimal_photo", "classic_diary"]);
  assert.deepEqual(Object.keys(spec.qzone.choices.life_publish_length_rhythm), ["varied", "short", "medium", "long"]);

  const image = spec["image.output"];
  const triggers = image.sections.find(section => section.id === "triggers");
  assert.ok(triggers.fields.includes("image_delivery_mode"));
  assert.ok(triggers.fields.includes("inspect_generated_image"));
  assert.deepEqual(Object.keys(image.choices.image_delivery_mode), ["auto_send", "model_review"]);
});

test("Global search indexes 空间动态与评论智能门控 and routes to #qzoneConfigWorkspace", () => {
  const { ctx } = loadEditorsAndSearch();
  for (const query of ["空间动态与评论智能门控", "空间门控", "防小作文", "评论分流", "qzone_gate_engine"]) {
    const results = vm.runInContext(`rankedSearchResults(${JSON.stringify(query)})`, ctx);
    assert.ok(Array.isArray(results) && results.length > 0, `expected search results for ${query}`);
    const match = results.slice(0, 3).find((item) => item.entry && item.entry.field === "qzone_gate_engine");
    assert.ok(match, `expected qzone_gate_engine in top-3 for query "${query}"`);
    const loc = match.location || match.entry.location;
    assert.ok(loc, `expected resolved location for query "${query}"`);
    assert.equal(loc.next, "manage");
    assert.equal(loc.tab, "action");
    assert.equal(loc.root, "#qzoneConfigWorkspace");
  }
});
