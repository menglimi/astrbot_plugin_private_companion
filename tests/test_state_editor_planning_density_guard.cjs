"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../pages/陪伴小屋/state-editor.js"), "utf8");

test("planning edit buttons remain enabled when planning_density is undefined", () => {
  const window = {
    CompanionStateMaintenance: {
      fields: (kind) => (kind === "planning" ? ["planning_enabled", "planning_density"] : []),
      validField: (key, val) => {
        if (key === "planning_enabled") return typeof val === "boolean";
        if (key === "planning_density") return val === "sparse" || val === "full_day";
        return true;
      },
      titles: { planning: "日程与规划" },
      planningSummary: () => "<p>summary</p>",
      actionSummary: () => "summary",
      canAlign: () => false,
    },
    CompanionStateContact: {},
  };
  vm.runInNewContext(source, { window, structuredClone, JSON, console });
  const editor = window.CompanionStateEditor.create({
    changed() {},
    failed() {},
    refresh: async () => null,
    api: async () => ({}),
  });
  editor.setScope({ installation_id: "inst", operator_id: "admin", path: "role/state", window_selected: false });
  // Omit planning_density completely to simulate legacy role snapshot
  editor.setStatus({
    role_edit_token: "role-tok",
    settings: { planning_enabled: true },
    state: { values: {} },
    calendar: { items: [] },
  });

  const focused = editor.markup({ section: "state", feature: "planning" });
  const focusedBtn = focused.match(/<button[^>]*data-state-edit="planning"[^>]*>/);
  assert.ok(focusedBtn, "focused planning button should render");
  assert.doesNotMatch(focusedBtn[0], /\bdisabled\b/, "focused planning button must not be disabled when planning_density is undefined");

  const panel = editor.markup({ section: "state", configPanel: "planning" });
  const panelBtn = panel.match(/<button[^>]*data-state-edit="planning"[^>]*>/);
  assert.ok(panelBtn, "panel planning button should render");
  assert.doesNotMatch(panelBtn[0], /\bdisabled\b/, "panel planning button must not be disabled when planning_density is undefined");
  editor.destroy();
});
