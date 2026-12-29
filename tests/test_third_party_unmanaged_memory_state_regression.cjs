/* Regression: frontend hint / setup guide / quickstart represent third_party_unmanaged honestly.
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

const EXTERNAL_OTHER = {
  ...THIRD_PARTY,
  state: "external_other",
  owner: "external",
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

test("memory companion hint treats third_party_unmanaged as coexistence warn guiding to external_passthrough", () => {
  const hint = hintHarness();
  const seeded = hint.seed(THIRD_PARTY);
  assert.equal(seeded.state, "third_party_unmanaged");
  assert.equal(seeded.external_name, "LivingMemory");
  assert.equal(seeded.owner, "self");

  // Non-blocking on home compact overview, but must never pretend to be ok.
  assert.equal(hint.needsAttention(seeded), false);
  assert.equal(hint.shouldShowBanner(seeded), false);
  assert.equal(hint.renderCard(THIRD_PARTY, { compact: true, allowDismiss: true, context: "home" }), "");

  const card = hint.renderCard(THIRD_PARTY, { allowDismiss: true, showWhenConnected: true, context: "setup-step-3" });
  assert.match(card, /mc-hint-card is-warn/);
  assert.match(card, /data-mc-hint-state="third_party_unmanaged"/);
  assert.match(card, /第三方并行未托管/);
  assert.match(card, /LivingMemory/);
  assert.match(card, /external_passthrough/);
  assert.match(card, /查看托管指引/);
  assert.doesNotMatch(card, /mc-hint-card is-ok/);
  assert.doesNotMatch(card, /强烈建议安装/);
  assert.doesNotMatch(card, /data-mc-hint-action="dismiss-permanent"/);

  const missing = hint.seed({ state: "missing" });
  assert.equal(missing.state, "missing");
  assert.equal(hint.needsAttention(missing), true);
});

test("memory companion dialog shows external_passthrough guide (not install steps) and transitions cleanly", async () => {
  let dialogHtml = "";
  let dialogWrites = 0;
  let dialogClick = null;
  const statusEl = { textContent: "" };
  const recheckBtn = {
    dataset: { mcDialogAction: "recheck" },
    disabled: false,
    textContent: "我已切换归属模式，重新检测",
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
  let currentStatus = THIRD_PARTY;
  const sandbox = {
    window: { CompanionProduct: { request: () => Promise.resolve(currentStatus) } },
    document: { createElement: () => dialogNode, body: { appendChild() {} } },
    Promise, Set, Map, String, Number, Object, Array, RegExp, Error, Date, JSON,
  };
  vm.runInNewContext(readPage("memory-companion-hint.js"), sandbox);
  const hint = sandbox.window.CompanionMemoryCompanionHint;
  await hint.load();
  hint.openGuideDialog();
  assert.equal(dialogWrites, 1);
  assert.match(dialogHtml, /第三方记忆插件〈LivingMemory〉并行托管说明/);
  assert.match(dialogHtml, /external_passthrough/);
  assert.match(dialogHtml, /事实与经历 → 整理策略/);
  assert.doesNotMatch(dialogHtml, /安装与接通「我会牢牢记住你」/);
  assert.doesNotMatch(dialogHtml, /配合「我会牢牢记住你」（推荐）/);

  // Recheck while still unmanaged must not rewrite dialog markup.
  await dialogClick({ target: recheckBtn });
  assert.equal(dialogWrites, 1);
  assert.match(statusEl.textContent, /external_passthrough/);

  // After switching ownership_mode to external_passthrough, recheck transitions to external_other.
  currentStatus = EXTERNAL_OTHER;
  await dialogClick({ target: recheckBtn });
  assert.equal(dialogWrites, 2);
  assert.match(statusEl.textContent, /已接入外部记忆插件〈LivingMemory〉/);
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

test("setup guide ready hub renders coexistence warn card for third_party_unmanaged", async () => {
  const withHint = setupHarness({ hint: true, memoryCompanion: THIRD_PARTY });
  await withHint.mount();
  assert.match(withHint.html, /data-mc-hint-state="third_party_unmanaged"/);
  assert.match(withHint.html, /mc-hint-card is-warn/);
  assert.match(withHint.html, /external_passthrough/);
  assert.doesNotMatch(withHint.html, /当前仅启用轻量内置记忆/);
  assert.doesNotMatch(withHint.html, /强烈建议安装/);
  withHint.unmount();

  const withoutHint = setupHarness({ hint: false, memoryCompanion: THIRD_PARTY });
  await withoutHint.mount();
  assert.match(withoutHint.html, /data-mc-hint-state="third_party_unmanaged"/);
  assert.match(withoutHint.html, /mc-hint-card is-warn/);
  assert.match(withoutHint.html, /external_passthrough/);
  assert.doesNotMatch(withoutHint.html, /当前仅启用本插件轻量内置记忆/);
  withoutHint.unmount();
});

test("quickstart wizard ecosystem step shows coexistence warn pill for third_party_unmanaged", async () => {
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
  assert.match(html, /qs-eco-pill is-warn">检测到并行 · LivingMemory/);
  assert.doesNotMatch(html, /qs-eco-pill is-ok/);
  sandbox.window.CompanionQuickstartWizard.unmount();
});

test("memory-settings section displays coexistence warn banner for third_party_unmanaged only", () => {
  const hintHost = { innerHTML: "" };
  const wbHost = { innerHTML: "" };
  const root = {
    textContent: "",
    innerHTML: "",
    children: [],
    appendChild(node) { this.children.push(node); },
  };
  let createdCount = 0;
  const sandbox = {
    window: {
      CompanionProduct: {
        hosted: () => true,
        role: () => ({ memory_api: "/astrbot_plugin_private_companion/memory/role-1" }),
        request: () => Promise.resolve(THIRD_PARTY),
      },
      CompanionWorkbench: {
        create: () => ({ mount() {}, unmount() {} }),
      },
    },
    document: {
      createElement() {
        createdCount += 1;
        return createdCount === 1 ? hintHost : wbHost;
      },
    },
    Promise, Set, Map, JSON, String, Boolean, Error,
  };
  vm.runInNewContext(readPage("memory-companion-hint.js"), sandbox);
  vm.runInNewContext(readPage("memory-settings-section.js"), sandbox);
  sandbox.window.CompanionMemoryCompanionHint.seed(THIRD_PARTY);
  sandbox.window.CompanionMemorySettingsSection.mount(root);
  assert.match(hintHost.innerHTML, /data-mc-hint-state="third_party_unmanaged"/);
  assert.match(hintHost.innerHTML, /mc-hint-card is-warn/);
  assert.match(hintHost.innerHTML, /external_passthrough/);

  sandbox.window.CompanionMemoryCompanionHint.seed(EXTERNAL_OTHER);
  assert.equal(hintHost.innerHTML, "");
  sandbox.window.CompanionMemorySettingsSection.unmount();
});
