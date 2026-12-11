"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE_DIR = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

test("runtime.strip_completed_turn_reasoning has dedicated hostConfigHint and hits Top-3 by Chinese/English aliases", () => {
  const win = {
    document: { documentElement: { dataset: {} }, body: { classList: { contains: () => false } } },
    CompanionProduct: { manifest: { extensions: [], providers: [] } },
  };
  const ctx = vm.createContext({
    window: win,
    globalThis: win,
    document: win.document,
    console,
    Map, Set, Object, Array, String, Number, Boolean, RegExp, Math, JSON, Date, Intl,
  });
  ctx.window = win;
  win.window = win;
  vm.runInContext(readPage("search-engine.js"), ctx, { filename: "search-engine.js" });

  const schema = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../_conf_schema.json"), "utf8"));
  const fieldDef = schema.runtime.items.strip_completed_turn_reasoning;
  assert.ok(fieldDef, "_conf_schema.json must define runtime.strip_completed_turn_reasoning");

  win.CompanionSearchRegistry.setCatalog({
    plugin_config: [
      {
        path: "runtime.strip_completed_turn_reasoning",
        section: "runtime",
        section_title: "运行",
        field: "strip_completed_turn_reasoning",
        label: fieldDef.description,
        description: fieldDef.description,
        hint: fieldDef.hint,
        type: "bool",
        current_value: true,
      },
      {
        path: "runtime.reply_timeout_seconds",
        section: "runtime",
        section_title: "运行",
        field: "reply_timeout_seconds",
        label: "等待模型回复超时",
        description: "等待模型回复超时",
        hint: "运行期等待超时设置",
        type: "int",
      },
    ],
  });

  const entries = win.CompanionSearchRegistry.collectSettings();
  const target = entries.find(e => e.field === "runtime.strip_completed_turn_reasoning");
  assert.ok(target, "strip_completed_turn_reasoning must be indexed");
  assert.equal(target.location.tab, "maintenance");
  assert.equal(target.location.root, "#maintenanceWorkspace");
  assert.match(target.location.hostConfigHint, /清理已完成轮次的历史思考过程/);
  assert.doesNotMatch(target.location.hostConfigHint, /等待超时与任务槽位上限/);

  const engine = win.CompanionSearchEngine;
  const index = engine.prepare(entries, entry => ({
    title: entry.label,
    subtitle: `${entry.groupTitle || ""} ${entry.sectionTitle || ""}`,
    help: entry.help || "",
    aliases: entry.aliases || [],
    field: entry.field || "",
  }));

  for (const query of ["清理历史思考", "思考过程剥离", "reasoning", "省 Token"]) {
    const ranked = engine.search(index, query);
    assert.ok(
      ranked.slice(0, 3).some(r => r.item.field === "runtime.strip_completed_turn_reasoning"),
      `Query "${query}" must rank runtime.strip_completed_turn_reasoning in Top-3, got ${JSON.stringify(ranked.slice(0, 5).map(r => `${r.item.field}(${r.score})`))}`
    );
  }
});
