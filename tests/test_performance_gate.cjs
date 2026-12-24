/* Cottage loads directly without the removed performance-gate trap and exposes an honest client-side 3D toggle. */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const PAGE = path.join(__dirname, "..", "pages", "陪伴小屋");
const INDEX = fs.readFileSync(path.join(PAGE, "index.html"), "utf8");
const SCHEMA = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "_conf_schema.json"), "utf8"));

test("官方配置页不再暴露会隐藏管理界面的 performance.enabled 开关", () => {
  assert.equal(Object.keys(SCHEMA)[0], "performance");
  assert.equal(SCHEMA.performance.description, "性能调优");
  assert.equal("enabled" in SCHEMA.performance.items, false);
  assert.equal(SCHEMA.performance.items.profile.default, "auto");
  assert.equal(SCHEMA.performance.items.profile.invisible, true);
});

test("陪伴小屋不含旧 performance-gate.js 门控，首页直载核心包并按路由惰性声明子页资源", () => {
  assert.equal(fs.existsSync(path.join(PAGE, "performance-gate.js")), false);
  assert.doesNotMatch(INDEX, /companion-full-assets/);
  assert.doesNotMatch(INDEX, /performance-gate\.js/);
  assert.doesNotMatch(INDEX, /data-companion-booting/);
  for (const asset of ["home-bundle.css", "subpages-bundle.css", "assets/voxel-room.js", "app.js", "models-page.js", "tuning-page.js"]) {
    assert.match(INDEX, new RegExp(asset.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  }
  const cssSources = JSON.parse(fs.readFileSync(path.join(PAGE, "css-sources.json"), "utf8"));
  assert.ok(cssSources.includes("tokens.css"));
  assert.ok(cssSources.includes("models-page.css"));
});
