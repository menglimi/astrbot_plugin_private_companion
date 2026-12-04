"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const REPO_ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(REPO_ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

test("models-page exposes Google Gemini Decision (gemini-decision-1) and image.prompt_authoring", () => {
  const src = readPage("models-page.js");
  assert.match(src, /\["gemini_decision",\s*"Google Gemini Decision \(gemini-decision-1\)"\]/);
  assert.match(src, /https:\/\/generativelanguage\.googleapis\.com\/v1beta\/decisions/);
  assert.match(src, /x-goog-api-key/);
  assert.match(src, /\["image\.prompt_authoring",\s*"文生图文案与提示词润色"/);
});

test("decision-page unlocks harassment judge_enabled control with Chinese label", () => {
  const src = readPage("decision-page.js");
  assert.doesNotMatch(src, /guardField\("judge_enabled",\s*"判断模型（预留，当前版本未接入）"/);
  assert.match(src, /guardField\("judge_enabled",\s*"语义判断模型（Laya \/ JEV 四类边界分诊，可选）",\s*"bool",\s*draft,\s*disabled\)/);
});

test("global search returns accurate results for skill / skills / 技能 / 内置技能 / agent skill / companion-deployment / gemini-decision-1 / image.prompt_authoring", () => {
  const windowObj = {
    document: { hidden: false, body: { classList: { contains: () => false } } },
    CompanionProduct: { scopeKey: () => "t" },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document: windowObj.document,
    globalThis: windowObj,
    console,
    Math,
    Date,
    JSON,
    Object,
    Array,
    Map,
    Set,
    RegExp,
    Intl,
    Number,
    String,
    Boolean,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(readPage("search-engine.js"), ctx, { filename: "search-engine.js" });

  const engine = windowObj.CompanionSearchEngine;
  const registry = windowObj.CompanionSearchRegistry;
  registry.setCatalog({
    version: 1,
    model_tasks: [
      {
        kind: "image.prompt_authoring",
        group: "内容工作",
        label: "文生图文案与提示词润色",
        description: "将场景意图润色为文生图提示词与画面文案，与地图伴侣共用可回退模型槽位",
        aliases: ["生图提示词模型", "文生图润色", "提示词润色", "image.prompt_authoring"],
      },
      {
        kind: "role.growth.progress",
        group: "生活与成长",
        label: "成长进展",
        description: "根据已完成确认提出进展",
        aliases: ["技能成长模型", "技能", "skill", "skills"],
      },
    ],
    builtin_skills: [
      {
        id: "companion-deployment",
        label: "内置部署技能（companion-deployment / Agent Skill）",
        description: "部署、升级与配置 AstrBot 插件指南。",
        relative_path: "skills/companion-deployment/SKILL.md",
        aliases: ["skill", "skills", "技能", "内置技能", "agent skill", "companion-deployment"],
      },
    ],
  });

  const allEntries = engine.prepare(registry.collectSettings());

  for (const query of ["skill", "skills", "技能", "内置技能", "agent skill", "companion-deployment"]) {
    const hits = engine.search(allEntries, query, { limit: 12 });
    assert.ok(hits.length > 0, `query ${query} must return results`);
    const fields = hits.map(h => h.item.field);
    assert.ok(
      fields.includes("builtin_skill.companion-deployment") || fields.includes("role_growth_skills_overview"),
      `query ${query} expected builtin deployment skill or role growth skills, got: ${fields.join(", ")}`,
    );
  }

  // Verify searching "skill" specifically surfaces BOTH built-in deployment skill AND role growth skills
  const skillHits = engine.search(allEntries, "skill", { limit: 12 }).map(h => h.item.field);
  assert.ok(skillHits.includes("builtin_skill.companion-deployment"), `missing builtin skill in: ${skillHits}`);
  assert.ok(skillHits.includes("role_growth_skills_overview"), `missing role growth skills in: ${skillHits}`);

  // Verify gemini-decision-1 and image.prompt_authoring are directly searchable
  const gemHits = engine.search(allEntries, "gemini-decision-1", { limit: 8 }).map(h => h.item.field);
  assert.ok(gemHits.includes("laya_connection_mode") || gemHits.includes("laya_decision_model"), `missing gemini-decision-1 in: ${gemHits}`);

  const imgPromptHits = engine.search(allEntries, "image.prompt_authoring", { limit: 8 }).map(h => h.item.field);
  assert.ok(imgPromptHits.includes("image.prompt_authoring"), `missing image.prompt_authoring in: ${imgPromptHits}`);
});
