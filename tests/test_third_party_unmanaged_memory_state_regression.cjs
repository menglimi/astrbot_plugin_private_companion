/* Regression: frontend hint / setup guide / quickstart recognize third_party_unmanaged (#pageattr-1).
 * Run: node --test tests/test_third_party_unmanaged_memory_state_regression.cjs */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGES = path.join(__dirname, "..", "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGES, name), "utf8");

const THIRD_PARTY = {
  state: "third_party_unmanaged",
  owner: "self",
  reason: "owner_module_absent",
  external_name: "LivingMemory",
  third_party_plugins: [{ plugin_id: "astrbot_plugin_livingmemory", display_name: "LivingMemory" }],
  plugin_id: "astrbot_plugin_memory_companion",
  display_name: "我会牢牢记住你",
  repo_url: "https://github.com/menglimi/astrbot_plugin_memory_companion",
  hint_dismissed: false,
};

const settle = async () => { for (let i = 0; i < 8; i += 1) await new Promise(resolve => setImmediate(resolve)); };

function hintHarness(responses = {}) {
  const window = {
    CompanionProduct: {
      request(method, route) {
        const value = responses[`${method} ${route}`];
        return Promise.resolve(typeof value === "function" ? value() : value);
      },
    },
  };
  const context = vm.createContext({ window, document: {}, Promise, Set, Map, JSON, String, Boolean, Error });
  vm.runInContext(readPage("memory-companion-hint.js"), context);
  return context.window.CompanionMemoryCompanionHint;
}

test("memory companion hint keeps third_party_unmanaged state, never warns, and shows external memory name", () => {
  const hint = hintHarness();
  const seeded = hint.seed(THIRD_PARTY);
  assert.equal(seeded.state, "third_party_unmanaged");
  assert.equal(seeded.external_name, "LivingMemory");
  assert.equal(seeded.owner, "self");

  // Must not be treated as "missing": no banner / no attention / no card in compact home slot.
  assert.equal(hint.needsAttention(seeded), false);
  assert.equal(hint.shouldShowBanner(seeded), false);
  assert.equal(hint.renderCard(THIRD_PARTY, { compact: true, allowDismiss: true, context: "home" }), "");

  // Where the status card is shown explicitly (setup step / ready hub), it is an info-style ok card.
  const card = hint.renderCard(THIRD_PARTY, { allowDismiss: true, showWhenConnected: true, context: "setup-step-3" });
  assert.match(card, /mc-hint-card is-ok/);
  assert.match(card, /data-mc-hint-state="third_party_unmanaged"/);
  assert.match(card, /已检测到第三方记忆插件〈LivingMemory〉接管/);
  assert.match(card, /第三方接管/);
  assert.doesNotMatch(card, /当前仅启用轻量内置记忆/);
  assert.doesNotMatch(card, /强烈建议安装/);
  assert.doesNotMatch(card, /data-mc-hint-action="dismiss-permanent"/);

  // A missing state still warns exactly as before.
  const missing = hint.seed({ state: "missing" });
  assert.equal(missing.state, "missing");
  assert.equal(hint.needsAttention(missing), true);
});

test("memory companion dialog recheck reports third-party takeover without rewriting unchanged dialog", async () => {
  let dialogHtml = "";
  let dialogWrites = 0;
  let dialogClick = null;
  const statusEl = { textContent: "" };
  const recheckBtn = {
    dataset: { mcDialogAction: "recheck" },
    disabled: false,
    textContent: "我已安装 / 启用，重新检测",
    closest: sel => sel === "[data-mc-dialog-action]" ? recheckBtn : null,
  };
  const dialogNode = {
    className: "",
    isConnected: true,
    open: false,
    scrollTop: 0,
    setAttribute() {},
    addEventListener(type, fn) { if (type === "click") dialogClick = fn; },
    showModal() { this.open = true; },
    close() { this.open = false; },
    querySelector: sel => sel === "[data-mc-dialog-status]" ? statusEl : null,
  };
  Object.defineProperty(dialogNode, "innerHTML", {
    get: () => dialogHtml,
    set: v => { dialogHtml = v; dialogWrites += 1; },
  });
  const sandbox = {
    window: { CompanionProduct: { request: () => Promise.resolve(THIRD_PARTY) } },
    document: { createElement: () => dialogNode, body: { appendChild() {} } },
    Promise, Set, Map, String, Number, Object, Array, RegExp, Error, Date, JSON,
  };
  vm.runInNewContext(readPage("memory-companion-hint.js"), sandbox);
  const hint = sandbox.window.CompanionMemoryCompanionHint;
  await hint.load();
  hint.openGuideDialog();
  assert.equal(dialogWrites, 1);
  assert.match(dialogHtml, /LivingMemory/);
  assert.match(dialogHtml, /第三方接管/);

  await dialogClick({ target: recheckBtn });
  assert.equal(dialogWrites, 1, "unchanged third_party_unmanaged state must not rewrite dialog markup");
  assert.equal(dialogNode.scrollTop, 0);
  assert.match(statusEl.textContent, /已检测到第三方记忆插件〈LivingMemory〉接管/);
  assert.doesNotMatch(statusEl.textContent, /暂未检测到/);
});

function setupHarness({ hint, memoryCompanion }) {
  const listeners = {};
  let html = "";
  const node = {
    addEventListener(name, fn) { listeners[name] = fn; },
    removeEventListener(name) { delete listeners[name]; },
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  Object.defineProperty(node, "innerHTML", { get: () => html, set: v => { html = v; } });
  const status = {
    step: "complete",
    binding_confirmed: true,
    prepared: true,
    ready: true,
    completed: ["model"],
    skipped: [],
    finished_at: "2026-12-28T00:00:00Z",
    host: { accepting: true },
    binding: { platform_id: "qq-main", account_id: "100", participant_id: "200", persona_id: "晚星" },
    model: { provider_id: "p1", providers: [{ id: "p1", name: "P1", capabilities: ["text"] }] },
    memory_companion: memoryCompanion,
  };
  const product = {
    request(method, route) {
      if (method === "GET" && route === "setup/status") return Promise.resolve(status);
      return Promise.resolve({});
    },
    targets: () => [],
    accounts: () => [],
    personas: () => [],
    refreshDirectory: async () => {},
    role: () => null,
    scopeKey: () => "",
    unwrap: v => v,
    relative: addr => addr.replace("/astrbot_plugin_private_companion/", ""),
  };
  const sandbox = {
    window: { CompanionProduct: product, AstrBotPluginPage: {} },
    document: { querySelector: () => null },
    Promise, Set, Map, String, Number, Object, Array, RegExp, Error, Date, JSON, Math,
    setTimeout, clearTimeout,
  };
  if (hint) vm.runInNewContext(readPage("memory-companion-hint.js"), sandbox);
  vm.runInNewContext(readPage("setup-guide.js"), sandbox);
  return {
    get html() { return html; },
    async mount() { sandbox.window.CompanionSetup.mount(node); await settle(); },
    unmount() { sandbox.window.CompanionSetup.unmount(); },
  };
}

test("setup guide start hub shows third-party takeover card instead of install nag", async () => {
  const withHint = setupHarness({ hint: true, memoryCompanion: THIRD_PARTY });
  await withHint.mount();
  assert.match(withHint.html, /已检测到第三方记忆插件〈LivingMemory〉接管/);
  assert.match(withHint.html, /data-mc-hint-state="third_party_unmanaged"/);
  assert.doesNotMatch(withHint.html, /当前仅启用轻量内置记忆/);
  assert.doesNotMatch(withHint.html, /强烈建议安装/);
  withHint.unmount();

  // Without memory-companion-hint.js on the page, setup-guide's inline fallback must agree.
  const withoutHint = setupHarness({ hint: false, memoryCompanion: THIRD_PARTY });
  await withoutHint.mount();
  assert.match(withoutHint.html, /data-mc-hint-state="third_party_unmanaged"/);
  assert.match(withoutHint.html, /已检测到第三方记忆插件〈LivingMemory〉接管，长期记忆由它提供。/);
  assert.match(withoutHint.html, /mc-hint-card is-ok/);
  assert.doesNotMatch(withoutHint.html, /当前仅启用本插件轻量内置记忆/);
  assert.doesNotMatch(withoutHint.html, /强烈建议安装/);
  withoutHint.unmount();
});

test("quickstart wizard ecosystem step treats third_party_unmanaged as third-party takeover, not missing", async () => {
  const statusPayload = {
    step: "complete",
    ready: true,
    binding: { confirmed: true, display_name: "核心管理员", participant_id: "u-1" },
    model: { provider_id: "claude-main", providers: [{ id: "claude-main", name: "claude-main", model: "claude-sonnet" }] },
    memory_companion: THIRD_PARTY,
    capabilities: { image: { ready: false, state: "off", label: "未配置（可选）", detail: "" } },
  };
  const listeners = new Map();
  let html = "";
  const host = {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type) { listeners.delete(type); },
    querySelector() { return null; },
  };
  const sandbox = {
    window: {
      navigate() {},
      CompanionProduct: {
        request: async (method, route) => (route === "setup/status" ? statusPayload : { ok: true }),
        role: () => null,
        relative: p => p.replace(/^\/astrbot_plugin_private_companion\//, ""),
      },
    },
    crypto: { randomUUID: () => "uuid-fixed" },
    Promise, Set, Map, Array, Object, String, Number, RegExp, Math, Date, JSON,
  };
  vm.runInNewContext(readPage("quickstart-wizard.js"), sandbox);
  sandbox.window.CompanionQuickstartWizard.mount(host, {});
  await settle();
  listeners.get("click")({ target: { closest: sel => sel === "[data-qs-step]" ? { dataset: { qsStep: "4" } } : null } });
  assert.match(html, /data-qs-eco-card="memory"/);
  assert.match(html, /第三方接管 · LivingMemory/);
  assert.match(html, /qs-eco-pill is-ok">第三方接管 · LivingMemory/);
  assert.doesNotMatch(html, /未安装（可选）/);
  sandbox.window.CompanionQuickstartWizard.unmount();
});
