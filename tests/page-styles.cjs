/* 页面样式是否真的"被引用"。
 *
 * index.html 将 css-sources.json 拆分为两份确定性合包（tools/sync_framework_page.py）：
 *   - home-bundle.css：首页首屏同步加载；
 *   - subpages-bundle.css：放在 inert <template data-subpage-style> 中，进入子页时按需挂入。
 * 所以「某张样式表生效」由三步保证：
 *   1. 它在 css-sources.json 里；
 *   2. index.html 带缓存串引用 home-bundle.css 与 subpages-bundle.css；
 *   3. 对应合包里包含该源文件的段落。
 * 几个样式测试都要查这件事，放在这里，免得各写一遍、各漏一处。
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const GENERATED_BUNDLES = Object.freeze(["home-bundle.css", "subpages-bundle.css"]);

function bundledSources() {
  return JSON.parse(fs.readFileSync(path.join(DIR, "css-sources.json"), "utf8"));
}

function readAllBundledCss() {
  return GENERATED_BUNDLES.map(name => fs.readFileSync(path.join(DIR, name), "utf8")).join("\n");
}

function assertStylesheetBundled(name, detail) {
  assert.ok(bundledSources().includes(name),
    `css-sources.json 没有列出 ${name}：${detail || "这张表的规则不会进样式合包"}`);
  const html = fs.readFileSync(path.join(DIR, "index.html"), "utf8");
  assert.match(html, /href="home-bundle\.css\?v=[\w.-]+"/,
    "index.html 没有带缓存串引用 home-bundle.css");
  assert.match(html, /href="subpages-bundle\.css\?v=[\w.-]+"/,
    "index.html 没有带缓存串引用 subpages-bundle.css");
  assert.ok(readAllBundledCss().includes(`/* ${name} */`),
    `home-bundle.css / subpages-bundle.css 均找不到 ${name} 段落`);
}

module.exports = {DIR, GENERATED_BUNDLES, bundledSources, readAllBundledCss, assertStylesheetBundled};
