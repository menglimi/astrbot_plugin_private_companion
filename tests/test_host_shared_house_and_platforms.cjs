"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const hostJs = fs.readFileSync(path.join(ROOT, "pages", "宿主管理", "app.js"), "utf8");
const hostHtml = fs.readFileSync(path.join(ROOT, "pages", "宿主管理", "workspace.html"), "utf8");
const hostBundle = fs.readFileSync(path.join(ROOT, "pages", "陪伴小屋", "workspace-bundles", "host.js"), "utf8");

class MiniElement {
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
    this.placeholder = "";
    this.type = "";
    this.checked = false;
    this.hidden = false;
    this.maxLength = 0;
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  getAttribute(name) {
    return this.attributes[name] ?? null;
  }
  addEventListener(event, handler) {
    (this.listeners[event] ||= []).push(handler);
  }
  dispatch(eventName, event = {}) {
    const payload = {target: this, stopPropagation() {}, ...event};
    for (const fn of this.listeners[eventName] || []) fn(payload);
  }
  append(...items) {
    for (const item of items) {
      if (item && typeof item === "object") {
        item.parent = this;
        this.children.push(item);
      }
    }
  }
  replaceChildren(...items) {
    this.children = [];
    this.append(...items);
  }
  remove() {
    if (!this.parent) return;
    this.parent.children = this.parent.children.filter(child => child !== this);
    this.parent = null;
  }
  matches(selector) {
    if (selector === ".account-binding-card") return this.className.split(/\s+/).includes("account-binding-card");
    if (selector === ".role-binding-card") return this.className.split(/\s+/).includes("role-binding-card");
    if (selector === "[data-role-id]") return Object.hasOwn(this.dataset, "roleId");
    if (selector === "[data-reuse-role]") return Object.hasOwn(this.dataset, "reuseRole");
    if (selector === "[data-persona-choice]") return Object.hasOwn(this.dataset, "personaChoice");
    if (selector === "[data-persona-choice]:checked") {
      return Object.hasOwn(this.dataset, "personaChoice") && this.checked === true;
    }
    if (selector === ".account-role-list") return this.className.split(/\s+/).includes("account-role-list");
    if (selector === ".role-persona-choices") return this.className.split(/\s+/).includes("role-persona-choices");
    return false;
  }
  closest(selector) {
    let cur = this;
    while (cur) {
      if (cur.matches(selector)) return cur;
      cur = cur.parent;
    }
    return null;
  }
  querySelectorAll(selector) {
    const out = [];
    const visit = node => {
      for (const child of node.children) {
        if (child.matches(selector)) out.push(child);
        visit(child);
      }
    };
    visit(this);
    return out;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
}

function loadPlatformLabel() {
  const start = hostJs.indexOf("  const PLATFORM_LABELS =");
  const end = hostJs.indexOf("  const nativeId =", start);
  assert.notEqual(start, -1, "PLATFORM_LABELS map must exist");
  assert.notEqual(end, -1);
  const ctx = vm.createContext({});
  vm.runInContext(hostJs.slice(start, end) + "\nthis.platformLabel = platformLabel;", ctx);
  return ctx.platformLabel;
}

function loadRolePickerHarness(bindingConfig) {
  const editAccounts = new MiniElement("div");
  const datalist = new MiniElement("datalist");
  const dirtyCalls = [];
  const start = hostJs.indexOf("  const EXISTING_ROLE_DATALIST_ID =");
  const end = hostJs.indexOf("  function accountConnectionLabel(", start);
  assert.notEqual(start, -1, "existing-role helpers must exist");
  assert.notEqual(end, -1);

  const ctx = vm.createContext({
    bindingConfig,
    document: {createElement: tag => new MiniElement(tag)},
    $: id => (id === "edit-accounts" ? editAccounts : id === "existing-role-names" ? datalist : null),
    personaName: name => name || "未确定人格",
    roleDisplayName: roleId => String(roleId || "").trim() || "当前角色",
    nativePersonaKey: (botId, personaId) => JSON.stringify([botId, personaId]),
    personaHasNativeWindow: () => true,
    markBindingsDirty(owner) {
      dirtyCalls.push(owner?.dataset?.accountBot || "");
      ctx.refreshExistingRolePickers();
    },
  });
  vm.runInContext(
    hostJs.slice(start, end) +
    "\nthis.knownRoleCatalog = knownRoleCatalog;" +
    "\nthis.applyExistingRoleToCard = applyExistingRoleToCard;" +
    "\nthis.refreshExistingRolePickers = refreshExistingRolePickers;" +
    "\nthis.roleBindingCard = roleBindingCard;",
    ctx
  );
  return {ctx, editAccounts, datalist, dirtyCalls};
}

test("platformLabel maps WeChat and common platform adapters without falling back to 当前平台", () => {
  const platformLabel = loadPlatformLabel();
  assert.equal(platformLabel("weixin_oc"), "微信");
  assert.equal(platformLabel("wechat"), "微信");
  assert.equal(platformLabel("wechat_native"), "微信");
  assert.equal(platformLabel("gewechat"), "微信");
  assert.equal(platformLabel("WEIXIN_OC"), "微信");
  assert.equal(platformLabel(" wechat "), "微信");
  assert.equal(platformLabel("wecom"), "企业微信");
  assert.equal(platformLabel("wecom_ai_bot"), "企业微信 AI 机器人");
  assert.equal(platformLabel("weixin_official_account"), "微信公众号");
  assert.equal(platformLabel("douyin"), "抖音");
  assert.equal(platformLabel("DOUYIN"), "抖音");
  assert.equal(platformLabel("telegram"), "Telegram");
  assert.equal(platformLabel("aiocqhttp"), "QQ · OneBot");
  assert.equal(platformLabel("qq_official"), "QQ 官方机器人");
  assert.equal(platformLabel("unknown_platform_xyz"), "当前平台");
  assert.equal(platformLabel(""), "当前平台");
  assert.ok(!fs.existsSync(path.join(ROOT, "pages", "陪伴小屋", "workspaces", "host", "app.js")),
    "duplicated host/app.js should be removed in favor of workspace-bundles/host.js");
  assert.ok(hostBundle.includes(JSON.stringify(hostJs.trim().slice(0, 120)).slice(1, -1)),
    "host bundle should include canonical pages/宿主管理/app.js");
});

test("host workspace HTML includes cross-platform shared-house hint and existing-role datalist", () => {
  for (const [label, html] of [["pages/宿主管理/workspace.html", hostHtml], ["workspace-bundles/host.js", hostBundle]]) {
    assert.match(html, /跨平台共用同一角色小屋/, `${label} should explain cross-platform shared house`);
    assert.match(html, /保持相同角色名与人设即可共享/, `${label} should mention keeping the same role name and persona`);
    assert.match(html, /<datalist id=\\?"existing-role-names\\?"><\/datalist>/, `${label} should declare existing-role datalist`);
  }
});

test("existing-role datalist and reuse picker populate role name and auto-match shared persona across platforms", () => {
  const qqAccount = {platform_id: "qq-main", platform_name: "aiocqhttp", account_id: "10001", bot_id: "bot-qq"};
  const wxAccount = {platform_id: "wx-main", platform_name: "weixin_oc", account_id: "wx-u1", bot_id: "bot-wx"};
  const config = {
    personas: [{bot_id: "bot-qq", persona_id: "小缘-私聊", role_id: "小缘"}],
    discovered: {
      accounts: [qqAccount, wxAccount],
      personas: [
        {bot_id: "bot-qq", persona_id: "小缘-私聊", label: "小缘-私聊"},
        {bot_id: "bot-wx", persona_id: "小缘-私聊", label: "小缘-私聊"},
        {bot_id: "bot-wx", persona_id: "别的人格", label: "别的人格"},
      ],
    },
  };
  const {ctx, editAccounts, datalist, dirtyCalls} = loadRolePickerHarness(config);

  const qqWrap = new MiniElement("section");
  qqWrap.className = "account-binding-card";
  qqWrap.dataset.accountBot = "bot-qq";
  const qqCard = ctx.roleBindingCard(qqAccount, "小缘", config.personas);
  qqWrap.append(qqCard);

  const wxWrap = new MiniElement("section");
  wxWrap.className = "account-binding-card";
  wxWrap.dataset.accountBot = "bot-wx";
  const wxCard = ctx.roleBindingCard(wxAccount, "", []);
  wxWrap.append(wxCard);

  editAccounts.append(qqWrap, wxWrap);
  ctx.refreshExistingRolePickers();

  // Datalist offers existing role name and input binds to it.
  assert.deepEqual(datalist.children.map(option => option.value), ["小缘"]);
  const wxInput = wxCard.querySelector("[data-role-id]");
  assert.equal(wxInput.getAttribute("list"), "existing-role-names");

  // QQ card already uses 小缘 so its reuse picker stays hidden; WeChat card exposes it.
  const qqPicker = qqCard.querySelector("[data-reuse-role]");
  const wxPicker = wxCard.querySelector("[data-reuse-role]");
  assert.equal(qqPicker.hidden, true);
  assert.equal(wxPicker.hidden, false);
  assert.deepEqual(wxPicker.children.map(option => option.value), ["", "小缘"]);

  // Picking 小缘 fills role name, checks the matching persona on WeChat, and marks bindings dirty.
  wxPicker.value = "小缘";
  wxPicker.dispatch("change");
  assert.equal(wxInput.value, "小缘");
  const wxChecked = wxCard.querySelectorAll("[data-persona-choice]:checked").map(el => el.dataset.personaId);
  assert.deepEqual(wxChecked, ["小缘-私聊"]);
  assert.deepEqual(dirtyCalls, ["bot-wx"]);
  assert.equal(wxPicker.hidden, true, "once reused on WeChat card, 小缘 is no longer offered as an unselected choice");
});
