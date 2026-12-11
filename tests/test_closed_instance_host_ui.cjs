"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const source = fs.readFileSync(path.join(ROOT, "pages", "宿主管理", "app.js"), "utf8");

class MiniEl {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.className = "";
    this.dataset = {};
    this.attributes = {};
    this.children = [];
    this.parent = null;
    this.listeners = {};
    this.value = "";
    this.textContent = "";
    this.title = "";
    this.type = "";
    this.checked = false;
    this.hidden = false;
    this.disabled = false;
    this.maxLength = 0;
  }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k] ?? null; }
  addEventListener(ev, fn) { (this.listeners[ev] ||= []).push(fn); }
  click() { for (const fn of this.listeners.click || []) fn({target: this, stopPropagation() {}}); }
  append(...items) {
    for (const item of items) {
      if (item && typeof item === "object") {
        item.parent = this;
        this.children.push(item);
      }
    }
  }
  replaceChildren(...items) { this.children = []; this.append(...items); }
  remove() {
    if (!this.parent) return;
    this.parent.children = this.parent.children.filter(c => c !== this);
    this.parent = null;
  }
  matches(selector) {
    const classes = this.className.split(/\s+/).filter(Boolean);
    if (selector === ".account-binding-card") return classes.includes("account-binding-card");
    if (selector === ".role-binding-card") return classes.includes("role-binding-card");
    if (selector === ".account-role-list") return classes.includes("account-role-list");
    if (selector === ".account-connection-badge") return classes.includes("account-connection-badge");
    if (selector === ".account-remove-offline") return classes.includes("account-remove-offline");
    if (selector === "[data-role-id]") return Object.hasOwn(this.dataset, "roleId");
    if (selector === "[data-persona-choice]") return Object.hasOwn(this.dataset, "personaChoice");
    if (selector === "[data-persona-choice]:checked") return Object.hasOwn(this.dataset, "personaChoice") && this.checked === true;
    return false;
  }
  closest(sel) {
    let cur = this;
    while (cur) { if (cur.matches(sel)) return cur; cur = cur.parent; }
    return null;
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = node => {
      for (const child of node.children) {
        if (child.matches(sel)) out.push(child);
        walk(child);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

function buildHarness(snapshot, postResponse = null) {
  const editAccounts = new MiniEl("div");
  const bindingCheck = new MiniEl("span");
  const saveBtn = new MiniEl("button");
  const notices = [];
  const posted = [];
  const sliceActive = source.slice(source.indexOf("  function activeRoleAssignments("), source.indexOf("  function mergeSharedRolePersonas("));
  const sliceCard = source.slice(source.indexOf("  function accountConnectionLabel("), source.indexOf("  function refreshPersonaVisibility("));
  const sliceSave = source.slice(source.indexOf("  async function saveBindingConfig("), source.indexOf("  function renderStatus("));
  const ctx = vm.createContext({
    document: {createElement: tag => new MiniEl(tag)},
    $: id => ({ "edit-accounts": editAccounts, "binding-check": bindingCheck, "save-bindings": saveBtn }[id] || null),
    notices,
    posted,
    snapshot,
    postResponse,
  });
  vm.runInContext(`
    let bindingsDirty = false;
    let excludedAccountKeys = new Set();
    let bindingConfig = snapshot;
    let acquaintanceDirectory = null;
    const accountApi = "accounts";
    const window = {parent: {postMessage() {}}};
    const nativePersonaKey = (botId, personaId) => JSON.stringify([botId, personaId]);
    const bindingAccountKey = row => row.platform_id + "|" + row.account_id + "|" + row.bot_id;
    const platformLabel = v => v || "QQ";
    const accountChoiceLabel = row => row.account_name || ("账号 " + (row.account_id || row.platform_id));
    const codeOf = e => e?.code || e?.message || "";
    const publicError = e => codeOf(e);
    const failureMessage = c => c;
    function setBusy() {}
    function updateBindingCheck() {}
    function refreshExistingRolePickers() {}
    function refreshPersonaVisibility() {}
    function renderBindingEditor(val) { bindingConfig = val; }
    async function readStatus() {}
    function markBindingsDirty() { bindingsDirty = true; }
    function notice(message, kind) { notices.push({message, kind}); }
    function roleBindingCard(account, roleId, rows) {
      const card = document.createElement("section");
      card.className = "role-binding-card";
      card.dataset.botId = String(account.bot_id || "");
      const input = document.createElement("input");
      input.dataset.roleId = "";
      input.value = roleId;
      card.append(input);
      for (const row of rows) {
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.dataset.personaChoice = "";
        cb.dataset.botId = row.bot_id;
        cb.dataset.personaId = row.persona_id;
        cb.checked = true;
        card.append(cb);
      }
      return card;
    }
    async function api(method, endpoint, body) {
      if (method === "POST") {
        posted.push(body);
        return postResponse || {configuration: snapshot, started: true, waiting_accounts: []};
      }
      return snapshot;
    }
    ${sliceActive}
    ${sliceCard}
    ${sliceSave}
    globalThis.page = {
      renderAccountEditor, mappedAccounts, activeRoleAssignments, saveBindingConfig,
      excludedKeys: () => [...excludedAccountKeys],
    };
  `, ctx);
  return {page: ctx.page, editAccounts, notices, posted};
}

test("closed instance sharing bot_id can be excluded independently while keeping online sibling and personas", async () => {
  const online = {platform_id: "qq-new", account_id: "100", bot_id: "bot-shared", connection_status: "ready"};
  const closed = {platform_id: "qq-old", account_id: "100", bot_id: "bot-shared", connection_status: "platform_unavailable"};
  const snapshot = {
    accounts: [online, closed],
    personas: [{bot_id: "bot-shared", persona_id: "main-persona", role_id: "companion"}],
    groups: [],
    discovered: {accounts: [online, closed], personas: [{bot_id: "bot-shared", persona_id: "main-persona"}]},
  };
  const h = buildHarness(snapshot);
  h.page.renderAccountEditor(snapshot);

  const cards = h.editAccounts.querySelectorAll(".account-binding-card");
  assert.equal(cards.length, 2);
  assert.equal(cards[0].querySelector(".account-connection-badge").textContent, "已在线");
  assert.equal(cards[0].querySelector(".account-remove-offline"), null);
  assert.equal(cards[1].querySelector(".account-connection-badge").textContent, "平台实例未加载（已关闭）");

  const removeBtn = cards[1].querySelector(".account-remove-offline");
  assert.ok(removeBtn, "closed instance card must offer remove button");
  assert.match(removeBtn.textContent, /移出此已关闭实例/);

  // Click to exclude only the closed instance.
  removeBtn.click();
  assert.equal(cards[1].dataset.excluded, "true");
  assert.match(removeBtn.textContent, /恢复保留此实例/);

  const selected = h.page.mappedAccounts();
  assert.equal(selected.length, 1);
  assert.equal(selected[0].platform_id, "qq-new");
  assert.deepEqual(JSON.parse(JSON.stringify(h.page.activeRoleAssignments())), [
    {bot_id: "bot-shared", persona_id: "main-persona", role_id: "companion"},
  ]);

  await h.page.saveBindingConfig();
  assert.equal(h.posted.length, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(h.posted[0].accounts)), [{platform_id: "qq-new", account_id: "100", bot_id: "bot-shared"}]);
  assert.equal(h.page.excludedKeys().length, 0);
});

test("saving with waiting_accounts kept displays clear waiting status notice", async () => {
  const online = {platform_id: "qq-a", account_id: "100", bot_id: "bot-a", connection_status: "ready"};
  const closed = {platform_id: "qq-b", account_id: "200", bot_id: "bot-b", connection_status: "platform_unavailable"};
  const snapshot = {
    accounts: [online, closed],
    personas: [
      {bot_id: "bot-a", persona_id: "p-a", role_id: "r-a"},
      {bot_id: "bot-b", persona_id: "p-b", role_id: "r-b"},
    ],
    groups: [],
    discovered: {accounts: [online, closed], personas: []},
  };
  const h = buildHarness(snapshot, {
    configuration: snapshot,
    started: true,
    waiting_accounts: [{platform_id: "qq-b", account_id: "200", bot_id: "bot-b", reason_code: "host_platform_unavailable"}],
  });
  h.page.renderAccountEditor(snapshot);

  await h.page.saveBindingConfig();
  assert.equal(h.notices.at(-1).kind, "success");
  assert.match(h.notices.at(-1).message, /已保存并生效/);
  assert.match(h.notices.at(-1).message, /1 个账号.*200.*暂挂为等待状态/);
});
