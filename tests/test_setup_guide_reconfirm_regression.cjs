/* 回归：首次向导第 3、4 步的「已完成这部分 / 重新确认完成」必须先保存
   当前步骤已审阅、已修改的档案草稿，再记录完成；涵盖 ready: true 保留提示、onInput 同步、
   saveProfileDraft 清理已保存草稿键以及 blocked 与 saveProfileDraft 口径一致。 */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const sourcePath = process.env.COMPANION_SETUP_GUIDE_SOURCE
  ? path.resolve(process.env.COMPANION_SETUP_GUIDE_SOURCE)
  : path.resolve(__dirname, "../pages/陪伴小屋/setup-guide.js");
const sourceDir = path.dirname(sourcePath);
const source = fs.readFileSync(sourcePath, "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));
const settle = async () => { for (let i = 0; i < 12; i += 1) await flush(); };
const plain = value => JSON.parse(JSON.stringify(value));

function harness({status, responses = {}, bridgeResponses = {}}) {
  const calls = [];
  const bridgeCalls = [];
  let html = "";
  let htmlWrites = 0;
  const listeners = {};
  const mountHosts = {
    "#setupStepEditor": {},
    "#setupAdvancedEditorHost": {},
    "#setupQuickReplyHost": {},
    "#setupQuickDecisionHost": {},
    "#setupQuickStateHost": {},
    "#setupLegacySettingsHost": {},
  };
  const node = {
    addEventListener: (name, fn) => { listeners[name] = fn; },
    removeEventListener: name => { delete listeners[name]; },
    querySelector: selector => mountHosts[selector] || null,
  };
  Object.defineProperty(node, "innerHTML", {get: () => html, set: value => { html = value; htmlWrites += 1; }});
  let currentStatus = status;
  const product = {
    request(method, route, body) {
      calls.push({method, route, body});
      const key = method + " " + route;
      let result = responses[key];
      if (Array.isArray(result)) result = result.length > 1 ? result.shift() : result[0];
      if (typeof result === "function") result = result(body);
      if (result instanceof Error) return Promise.reject(result);
      if (result !== undefined) return Promise.resolve(result);
      if (method === "GET" && route === "setup/status") return Promise.resolve(currentStatus);
      return Promise.resolve({});
    },
    platformLabel: () => "QQ · OneBot",
    targets: () => [],
    accounts: () => [],
    personas: () => [],
    async refreshDirectory() {},
    role: () => null,
    scopeKey: () => "installation-a:target-a:role-a",
    unwrap: response => response,
    relative(address) {
      const prefix = "/astrbot_plugin_private_companion/";
      assert.ok(address.startsWith(prefix));
      return address.slice(prefix.length);
    },
  };
  const bridge = {apiPost(route, body) {
    bridgeCalls.push({route, body});
    const result = bridgeResponses[route];
    return Promise.resolve(typeof result === "function" ? result(body) : result || {});
  }};
  const sandbox = {window: {CompanionProduct: product, CompanionConfigEditors: null,
    navigate: () => {}, CompanionConfirm: async () => true, CompanionWorkbench: null,
    AstrBotPluginPage: bridge,
    CompanionReplyPage: {mount() {}, unmount() {}},
    CompanionStatePage: {mount() {}, unmount() {}},
    CompanionModelsPage: {mount() {}, unmount() {}, isDirty: () => false, isBusy: () => false}},
  document: {querySelector: () => null}, Promise, Set, Map, String, Number, Object, Array, RegExp, Error, Date,
  JSON, Math, setTimeout, clearTimeout,
  sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}}};
  for (const name of ["migration-config-review.js", "migration-config-table.js", "legacy-migration-wizard.js"]) {
    vm.runInNewContext(fs.readFileSync(path.join(sourceDir, name), "utf8"), sandbox);
  }
  vm.runInNewContext(source, sandbox);
  return {
    calls,
    bridgeCalls,
    get html() { return html; },
    get htmlWrites() { return htmlWrites; },
    api: sandbox.window.CompanionSetup,
    mount: () => sandbox.window.CompanionSetup.mount(node, {}),
    unmount: () => sandbox.window.CompanionSetup.unmount(),
    click(action) {
      listeners.click({target: {closest: selector => selector === "[data-setup-action]"
        ? {dataset: {setupAction: action}} : null}});
    },
    gotoStep(step) {
      listeners.click({target: {closest: selector => selector === "[data-setup-goto-step]"
        ? {dataset: {setupGotoStep: step}} : null}});
    },
    input(name, value, dataset = {}) {
      listeners.input({target: {name, value, dataset}});
    },
    change(name, value, dataset = {}) {
      listeners.change({target: {name, value, dataset}});
    },
    updateStatus: value => { currentStatus = value; },
  };
}

const draftResponse = body => ({target: body.target,
  draft: {fields: {name: "航海者", key_lore: "熟悉潮汐和星图"}, notes: ["请核对推断"]},
  source: {name: "当前人格", source_preview: "以海图辨认方向"}, knowledge: [],
  limits: {name: 200, key_lore: 2000}});

const routes = page => page.calls.filter(call => call.method === "POST" && call.route.startsWith("setup/"))
  .map(call => call.route);

test("reopened wizard with ready: true preserves saved-profile notice across complete-step and prunes drafts", async () => {
  const role = {edit_token: "b".repeat(64), settings: {name: "", key_lore: ""},
    provenance: {name: {layer: "role"}, key_lore: {layer: "role"}}};
  const readyStatus = {
    step: "complete", prepared: true, ready: true, binding_confirmed: true,
    completed: ["binding", "model", "knowledge", "relationships", "proactive", "memory", "life"], skipped: [],
    binding: {platform_id: "qq-main", account_id: "100", participant_id: "200", persona_id: "晚星"},
    model: {provider_id: "p1", providers: [{id: "p1", name: "P1", capabilities: ["text"]}]},
  };
  const page = harness({status: readyStatus, responses: {
    "GET setup/profile": () => ({role_profile: role, relationship_profile: {edit_token: "c".repeat(64), settings: {}}}),
    "POST setup/profile/save": () => {
      role.settings = {name: "海图学者", key_lore: "熟悉潮汐和星图"};
      return {saved: true};
    },
    "POST setup/complete": {completed: readyStatus.completed, skipped: [], step: "complete", prepared: true, ready: true},
  }, bridgeResponses: {"setup/profile-draft": draftResponse}});
  page.mount();
  await settle();
  page.gotoStep("knowledge");
  await settle();
  assert.match(page.html, /重新确认完成/);
  page.click("generate-profile");
  await settle();

  // Typing via input (without blur/change) syncs profileFieldDrafts without triggering full re-render.
  const writesBeforeInput = page.htmlWrites;
  page.input("", "海图学者", {profileField: "name"});
  assert.equal(page.htmlWrites, writesBeforeInput, "onInput must not re-render textarea");
  assert.equal(page.api.isDirty(), true);

  page.click("complete-step");
  await settle();

  const writes = routes(page);
  assert.deepEqual(writes, ["setup/profile/save", "setup/complete"]);
  const saved = page.calls.find(call => call.method === "POST" && call.route === "setup/profile/save");
  assert.deepEqual(plain(saved.body.changes), {name: "海图学者", key_lore: "熟悉潮汐和星图"});
  assert.match(page.html, /已保存 2 项角色设定/, "saved notice must survive complete-step even when result.ready === true");
  assert.equal(page.api.isDirty(), false, "saveProfileDraft must prune saved profileFieldDrafts keys");
  page.unmount();
});

test("completing the knowledge step without editing the draft does not write the profile again", async () => {
  const role = {edit_token: "b".repeat(64), settings: {name: "航海者", key_lore: "熟悉潮汐和星图"},
    provenance: {name: {layer: "role"}, key_lore: {layer: "role"}}};
  const status = {step: "knowledge", prepared: true, ready: false, binding_confirmed: true,
    completed: [], skipped: []};
  const page = harness({status, responses: {
    "GET setup/profile": () => ({role_profile: role, relationship_profile: {edit_token: "c".repeat(64), settings: {}}}),
    "POST setup/profile/save": {saved: true},
    "POST setup/complete": {completed: ["knowledge"], skipped: [], step: "knowledge", prepared: true},
  }, bridgeResponses: {"setup/profile-draft": draftResponse}});
  page.mount();
  await settle();
  page.click("generate-profile");
  await settle();
  page.click("complete-step");
  await settle();
  assert.deepEqual(routes(page), ["setup/complete"]);
  page.unmount();
});

test("reconfirming the relationships step saves the edited acquaintance card first", async () => {
  const card = {edit_token: "d".repeat(64), settings: {default_nickname: "", interaction: ""},
    provenance: {default_nickname: {layer: "window"}, interaction: {layer: "window"}}};
  const status = {step: "relationships", prepared: true, ready: false, binding_confirmed: true,
    completed: ["relationships"], skipped: []};
  const page = harness({status, responses: {
    "GET setup/profile": () => ({relationship_profile: card, role_profile: {edit_token: "b".repeat(64), settings: {}}}),
    "POST setup/profile/save": {saved: true},
    "POST setup/complete": {completed: ["relationships"], skipped: [], step: "relationships", prepared: true},
  }, bridgeResponses: {"setup/profile-draft": body => ({target: body.target,
    draft: {fields: {default_nickname: "阿晴", interaction: "提醒休息"}, notes: []},
    source: {name: "当前人格"}, knowledge: [], limits: {default_nickname: 100, interaction: 2000}})}});
  page.mount();
  await settle();
  page.click("generate-profile");
  await settle();
  page.change("", "小晴", {profileField: "default_nickname"});
  page.click("complete-step");
  await settle();

  const saveIndex = page.calls.findIndex(call => call.method === "POST" && call.route === "setup/profile/save");
  const completeIndex = page.calls.findIndex(call => call.method === "POST" && call.route === "setup/complete");
  assert.ok(saveIndex >= 0 && completeIndex > saveIndex);
  const saved = page.calls[saveIndex];
  assert.equal(saved.body.target, "relationship_profile");
  assert.deepEqual(plain(saved.body.changes), {default_nickname: "小晴", interaction: "提醒休息"});
  page.unmount();
});

test("a failed draft save keeps the step open and does not record completion", async () => {
  const role = {edit_token: "b".repeat(64), settings: {name: "", key_lore: ""},
    provenance: {name: {layer: "role"}, key_lore: {layer: "role"}}};
  const status = {step: "knowledge", prepared: true, ready: false, binding_confirmed: true,
    completed: ["knowledge"], skipped: []};
  const page = harness({status, responses: {
    "GET setup/profile": () => ({role_profile: role, relationship_profile: {edit_token: "c".repeat(64), settings: {}}}),
    "POST setup/profile/save": new Error("保存通道暂时不可用，请稍后重试。"),
    "POST setup/complete": {completed: ["knowledge"], skipped: [], step: "knowledge", prepared: true},
  }, bridgeResponses: {"setup/profile-draft": draftResponse}});
  page.mount();
  await settle();
  page.click("generate-profile");
  await settle();
  page.change("", "海图学者", {profileField: "name"});
  page.click("complete-step");
  await settle();

  assert.equal(page.calls.some(call => call.route === "setup/complete"), false);
  assert.match(page.html, /保存通道暂时不可用/);
  page.unmount();
});

test("blocked overwrite semantics match saveProfileDraft when no empty field is writable, and allow mixed writable fields", async () => {
  // Case A: only existing field is selected & edited without overwrite -> blocked identically to saveProfileDraft.
  const roleOnlyExisting = {edit_token: "b".repeat(64), settings: {name: "旧名", key_lore: ""},
    provenance: {name: {layer: "role"}, key_lore: {layer: "role"}}};
  const status = {step: "knowledge", prepared: true, ready: false, binding_confirmed: true,
    completed: ["knowledge"], skipped: []};
  const pageA = harness({status, responses: {
    "GET setup/profile": () => ({role_profile: roleOnlyExisting, relationship_profile: {edit_token: "c".repeat(64), settings: {}}}),
    "POST setup/profile/save": {saved: true},
    "POST setup/complete": {completed: ["knowledge"], skipped: [], step: "knowledge", prepared: true},
  }, bridgeResponses: {"setup/profile-draft": body => ({target: body.target,
    draft: {fields: {name: "航海者", key_lore: ""}, notes: []},
    source: {name: "当前人格"}, knowledge: [], limits: {name: 200, key_lore: 2000}})}});
  pageA.mount();
  await settle();
  pageA.click("generate-profile");
  await settle();
  pageA.change("", "海图学者", {profileField: "name"});
  pageA.click("complete-step");
  await settle();
  assert.equal(pageA.calls.some(call => call.route === "setup/profile/save"), false);
  assert.equal(pageA.calls.some(call => call.route === "setup/complete"), false);
  assert.match(pageA.html, /打开“覆盖已有字段”后再保存/);
  pageA.unmount();

  // Case B: empty key_lore is also selected alongside existing name -> saves key_lore cleanly, matching saveProfileDraft.
  const roleMixed = {edit_token: "b".repeat(64), settings: {name: "旧名", key_lore: ""},
    provenance: {name: {layer: "role"}, key_lore: {layer: "role"}}};
  const pageB = harness({status, responses: {
    "GET setup/profile": () => ({role_profile: roleMixed, relationship_profile: {edit_token: "c".repeat(64), settings: {}}}),
    "POST setup/profile/save": {saved: true},
    "POST setup/complete": {completed: ["knowledge"], skipped: [], step: "knowledge", prepared: true},
  }, bridgeResponses: {"setup/profile-draft": draftResponse}});
  pageB.mount();
  await settle();
  pageB.click("generate-profile");
  await settle();
  pageB.change("", "海图学者", {profileField: "name"});
  pageB.click("complete-step");
  await settle();
  const savedB = pageB.calls.find(call => call.method === "POST" && call.route === "setup/profile/save");
  assert.ok(savedB);
  assert.deepEqual(plain(savedB.body.changes), {key_lore: "熟悉潮汐和星图"});
  assert.equal(pageB.calls.some(call => call.route === "setup/complete"), true);
  pageB.unmount();
});
