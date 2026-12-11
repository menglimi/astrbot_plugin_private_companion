const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "pages", "陪伴小屋", "experience-presets.js"), "utf8");

function fixture() {
  let scope = "role-a";
  const calls = [];
  const groups = {
    reply: {settings: {reply_quote_enabled: false, reply_quote_policy: "classic"}, token: 1},
    config: {settings: {rest_sleep_action: "defer_15m"}, token: 1},
    state: {settings: {planning_density: "sparse", state_projection_style: "structured"}, token: 1},
  };
  const window = {
    CompanionProduct: {
      scopeKey: () => scope,
      role: () => ({reply_api: scope + "/reply", config_api: scope + "/config", state_api: scope + "/state"}),
      relative: value => value,
      target: () => ({scope_kind: "private"}),
      request: async (method, endpoint, payload) => {
        const group = groups[endpoint.split("/")[1]];
        const type = endpoint.split("/")[1];
        const token = String(group.token);
        if (method === "POST") {
          calls.push({endpoint, payload});
          assert.equal(payload.edit_token ?? payload.role_edit_token, token);
          Object.assign(group.settings, payload.changes);
          group.token += 1;
        }
        const view = {settings: {...group.settings}, fields: {...group.settings}, edit_token: String(group.token)};
        return type === "config" ? {sections: {life: view}}
          : type === "state" ? {...view, role_edit_token: view.edit_token} : view;
      },
    },
  };
  vm.runInNewContext(source, {window, document: {}});
  return {api: window.CompanionExperiencePresets, groups, calls, choose: value => { scope = value; }};
}

test("a preset preview cannot save after the selected role changes", async () => {
  const f = fixture();
  const preview = await f.api.readExperienceLiveState();
  f.choose("role-b");
  const outcome = await f.api.applyExperiencePreset("natural_upgraded", {liveState: preview});
  assert.equal(outcome.ok, false);
  assert.equal(f.calls.length, 0);
});

test("undo remains with the role and leaves later edits intact", async () => {
  const f = fixture();
  assert.equal((await f.api.applyExperiencePreset("natural_upgraded")).ok, true);
  assert.equal(f.calls.length, 3);
  assert.equal(f.groups.reply.settings.reply_quote_enabled, true);
  assert.equal(f.groups.state.settings.state_projection_style, "embodied_prose");
  assert.match(f.api.renderCard({variant: "compact"}), /data-experience-undo/);
  f.choose("role-b");
  assert.equal(f.api.getLastExperienceUndo(), null);
  assert.equal((await f.api.undoLastExperiencePreset()).ok, false);
  assert.equal(f.calls.length, 3);

  f.choose("role-a");
  f.groups.reply.token += 1;
  f.groups.reply.settings.reply_quote_policy = "custom-policy";
  const outcome = await f.api.undoLastExperiencePreset();
  assert.equal(outcome.ok, true);
  assert.equal(f.calls.length, 5);
  assert.equal(f.groups.reply.settings.reply_quote_policy, "custom-policy");
  assert.equal(f.groups.config.settings.rest_sleep_action, "defer_15m");
  assert.equal(f.groups.state.settings.state_projection_style, "structured");
});

test("a host without a confirmation dialog cannot apply a preset silently", async () => {
  const f = fixture();
  assert.equal((await f.api.openExperiencePresetDialog("natural_upgraded")).ok, false);
  assert.equal(f.calls.length, 0);
});

test("confirmation dialog renders matched and diff states with structured markup and closes cleanly", async () => {
  let scope = "role-a";
  const groups = {
    reply: {settings: {reply_quote_enabled: false, reply_quote_policy: "classic"}, token: 1},
    config: {settings: {rest_sleep_action: "defer_15m", enable_rest_reply_simulation: false}, token: 1},
    state: {settings: {planning_density: "sparse", state_projection_style: "structured", enabled: false}, token: 1},
  };
  const dialogs = [];
  function createMockDialog() {
    const listeners = new Map();
    const dlg = {
      className: "",
      innerHTML: "",
      open: false,
      removed: false,
      tabIndex: 0,
      attrs: {},
      setAttribute(k, v) { this.attrs[k] = v; },
      addEventListener(type, fn) { listeners.set(type, fn); },
      showModal() { this.open = true; },
      close() { this.open = false; },
      remove() { this.removed = true; },
      focus() {},
      querySelector() { return null; },
      querySelectorAll() { return []; },
      trigger(type, event) { return listeners.get(type)?.(event); },
    };
    dialogs.push(dlg);
    return dlg;
  }
  const window = {
    CompanionProduct: {
      scopeKey: () => scope,
      role: () => ({reply_api: scope + "/reply", config_api: scope + "/config", state_api: scope + "/state"}),
      relative: value => value,
      target: () => ({scope_kind: "private"}),
      request: async (_method, endpoint) => {
        const type = endpoint.split("/")[1];
        const group = groups[type];
        const view = {settings: {...group.settings}, fields: {...group.settings}, edit_token: String(group.token)};
        return type === "config" ? {sections: {life: view}}
          : type === "state" ? {...view, role_edit_token: view.edit_token} : view;
      },
    },
  };
  const document = {
    body: {append() {}},
    createElement(tag) { return tag === "dialog" ? createMockDialog() : {}; },
  };
  vm.runInNewContext(source, {window, document});
  const api = window.CompanionExperiencePresets;

  const diffPending = api.openExperiencePresetDialog("natural_upgraded");
  await new Promise(resolve => setImmediate(resolve));
  const diffDialog = dialogs[0];
  assert.equal(diffDialog.className, "qs-exp-dialog");
  assert.match(diffDialog.innerHTML, /class="qs-exp-dialog-form"/);
  assert.match(diffDialog.innerHTML, /class="qs-exp-dialog-close"/);
  assert.match(diffDialog.innerHTML, /class="qs-exp-diff-meta"/);
  assert.match(diffDialog.innerHTML, /class="qs-exp-diff-group"/);
  assert.match(diffDialog.innerHTML, /class="qs-exp-sleep-note"/);
  assert.match(diffDialog.innerHTML, /class="exp-dialog-hint"/);
  assert.match(diffDialog.innerHTML, /确认应用（共 5 项变更）/);
  diffDialog.trigger("cancel", {preventDefault() {}});
  const diffResult = await diffPending;
  assert.equal(diffResult.cancelled, true);
  assert.equal(diffDialog.removed, true);

  Object.assign(groups.reply.settings, {reply_quote_enabled: true, reply_quote_policy: "smart_gap"});
  groups.config.settings.rest_sleep_action = "hold_until_wake";
  Object.assign(groups.state.settings, {planning_density: "balanced", state_projection_style: "embodied_prose"});

  const matchedPending = api.openExperiencePresetDialog("natural_upgraded");
  await new Promise(resolve => setImmediate(resolve));
  const matchedDialog = dialogs[1];
  assert.match(matchedDialog.innerHTML, /class="qs-exp-empty"/);
  assert.match(matchedDialog.innerHTML, /已是当前配置/);
  assert.match(matchedDialog.innerHTML, /data-exp-confirm disabled/);
  assert.match(matchedDialog.innerHTML, /class="exp-dialog-hints"/);
  matchedDialog.trigger("click", {target: {closest: sel => (sel === "[data-exp-close]" ? {} : null)}});
  const matchedResult = await matchedPending;
  assert.equal(matchedResult.cancelled, true);
  assert.equal(matchedDialog.removed, true);
});

test("syncHost refreshes compact/strip/wizard cards with live status tone classes", async () => {
  const f = fixture();
  await f.api.applyExperiencePreset("natural_upgraded");
  await f.api.refreshLiveStatus({force: true});
  const fakeHost = {
    dataset: {experiencePresetsHost: "compact", expSurface: "decision"},
    outerHTML: "",
  };
  const updated = f.api.syncHost({querySelectorAll: () => [fakeHost]});
  assert.equal(updated, true);
  assert.match(fakeHost.outerHTML, /exp-compact-status is-upgraded/);
  assert.match(fakeHost.outerHTML, /data-experience-preset="natural_upgraded"/);
  assert.match(fakeHost.outerHTML, /is-exp-current/);
});

test("experience-presets.css styles the confirmation dialog and every sibling surface", () => {
  const css = fs.readFileSync(path.join(__dirname, "..", "pages", "陪伴小屋", "experience-presets.css"), "utf8");
  const requiredSelectors = [
    ".exp-hero-panel",
    ".exp-compact-bar",
    ".text-exp-strip",
    ".qs-exp-section",
    ".qs-exp-grid",
    ".qs-exp-card",
    ".qs-exp-undo",
    ".qs-exp-dialog",
    ".qs-exp-dialog-form",
    ".qs-exp-dialog-head",
    ".qs-exp-dialog-close",
    ".qs-exp-dialog-body",
    ".qs-exp-diff-group",
    ".qs-exp-diff-list",
    ".qs-exp-empty",
    ".qs-exp-sleep-note",
    ".exp-dialog-hint",
    ".qs-exp-dialog-actions",
  ];
  for (const selector of requiredSelectors) {
    assert.ok(css.includes(selector), `experience-presets.css must define ${selector}`);
  }
});
