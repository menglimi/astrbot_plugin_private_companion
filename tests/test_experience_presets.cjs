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
