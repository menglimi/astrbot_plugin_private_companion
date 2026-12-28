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

const CANONICAL_SAMPLES = [
  "role.life.diary_enabled",
  "runtime.forward_max_forwards",
  "conversation.busy_gate.busy_activity_keywords",
  "expression.reaction.embedding_backfill_enabled",
  "cep.role_identity.read",
];

test("CompanionSearchRegistry exports canonicalSettingPath and canonical FieldRegistry paths resolve via searchResultForPath", () => {
  const ctx = buildSearchContext();
  const registry = vm.runInContext("window.CompanionSearchRegistry", ctx);
  assert.ok(registry, "window.CompanionSearchRegistry must be exposed by search-engine.js");
  assert.equal(typeof registry.canonicalSettingPath, "function", "CompanionSearchRegistry.canonicalSettingPath must be exported (app.js searchableConfigEntries depends on it)");

  // The exported function maps legacy-style entries to their canonical FieldRegistry dotted key.
  const sampleEntry = { group: "life", field: "diary_enabled" };
  assert.equal(registry.canonicalSettingPath(sampleEntry), "role.life.diary_enabled", "life.diary_enabled must canonicalize to role.life.diary_enabled");
  assert.equal(registry.canonicalSettingPath({ group: "forward_intake", field: "max_forwards" }), "runtime.forward_max_forwards");

  // Entries built by searchableConfigEntries() must carry the canonical path in their schemaPaths.
  const entries = vm.runInContext("searchableConfigEntries()", ctx);
  const entryFor = (group, field) => entries.find(item => item.entry?.group === group && item.entry?.field === field);
  const life = entryFor("life", "diary_enabled");
  assert.ok(life, "life.diary_enabled entry must exist in searchableConfigEntries()");
  assert.ok(life.schemaPaths.includes("role.life.diary_enabled"), `life.diary_enabled schemaPaths must include canonical key (got ${JSON.stringify(life.schemaPaths)})`);
  assert.ok(life.entry.aliases.includes("role.life.diary_enabled"), "canonical key must also be part of aliases");

  // Canonical dotted keys used by deep links / experience-presets links resolve to a concrete location.
  for (const canonicalPath of CANONICAL_SAMPLES) {
    const result = vm.runInContext(`searchResultForPath(${JSON.stringify(canonicalPath)})`, ctx);
    assert.ok(result, `searchResultForPath(${canonicalPath}) must resolve after canonicalSettingPath is exported`);
    assert.equal(result.kind, "setting", `${canonicalPath} must return a setting result`);
    assert.ok(result.location && Object.keys(result.location).length > 0, `${canonicalPath} must carry a concrete jump location`);
    const paths = new Set([...(result.schemaPaths || []), ...((result.entry && result.entry.aliases) || [])]);
    assert.ok(paths.has(canonicalPath), `resolved result for ${canonicalPath} must carry the canonical key in schemaPaths or aliases (got ${JSON.stringify([...paths])})`);
  }
});
