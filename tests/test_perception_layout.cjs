/* 感知仪表板编辑风平铺分组清单与窄屏折排契约（兼容 v7.3.10 与 Issue #944）。
 *
 * 锁住三项核心视觉不变量：
 *   1. 窄屏 ≤900px 单列规则必须排在两列声明之后，不被源码顺序覆盖；
 *   2. 仪表盘采用「零嵌套平铺分组清单」（.perception-board.perception-settings-list + .perception-settings-group + .perception-setting-row），
 *      组头精确作用域于 .perception-settings-group>.perception-settings-heading（绝不污染表单标题），行间以细分割线分隔；
 *   3. 窄屏（≤540px）自动切换为两行排布（标题+徽标占第一行，读数整宽落第二行），并预留右下角悬浮画中画留白。
 */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const CSS = fs.readFileSync(path.join(__dirname, "..", "pages", "陪伴小屋", "semantic-page.css"), "utf8");

test("窄屏单列规则排在两列声明之后，否则会被源码顺序盖掉", () => {
  const twoColumn = CSS.lastIndexOf(".perception-board{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))");
  const pattern = /@media\(max-width:900px\)\{\s*\.perception-board\{grid-template-columns:minmax\(0,1fr\)\}/g;
  const positions = [...CSS.matchAll(pattern)].map(match => match.index);
  assert.ok(twoColumn >= 0, "找不到 .perception-board 的两列声明");
  assert.ok(positions.length, "缺少 ≤900px 的 .perception-board 单列规则");
  assert.ok(Math.max(...positions) > twoColumn, "单列规则必须放在最后的双列声明之后");
});

test("感知仪表盘采用 v7.3.10 平铺设置清单 + 精确作用域组头 + 窄屏两行折回 + 画中画底部避让", () => {
  assert.match(CSS, /\.perception-board\.perception-settings-list\{display:block\}/);
  assert.match(
    CSS,
    /\.perception-settings-group>\.perception-settings-heading\{[^}]*border-bottom:1px solid var\(--t-line-firm\)/,
    "感知总览分组头必须限定在 .perception-settings-group>.perception-settings-heading 内，避免串扰下方配置表单头",
  );
  assert.match(
    CSS,
    /\.perception-setting-row\{[^}]*display:grid;[^}]*border:0;[^}]*background:transparent/,
    "桌面端平铺行项应无内层子卡边框，保持单行对齐",
  );
  assert.match(
    CSS,
    /@media\(max-width:540px\)\{[\s\S]*?\.perception-setting-value\{grid-column:2\/4;grid-row:2\}/,
    "窄屏下行项应将读数折到第二整行，确保标题与徽标不被挤扁",
  );
  assert.match(
    CSS,
    /\.perception-page\{[^}]*padding-bottom:calc\(var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--sp-5\)\)/,
    "感知页底部必须为右下角悬浮迷你小屋预留安全留白",
  );
});
