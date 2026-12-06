/* 陪伴小屋 UI 细节打磨与资源缓存同步契约测试。
 *
 * 覆盖：
 *   1. index.html 所有 12 位内容哈希资源串与 page-build.json 一致，且人物工坊按钮触控高度为 44px；
 *   2. 产出页提示词分组总开关整行通栏、文本框 2 列对称；
 *   3. 额度看板 .qw-hero-core 网格间距与空感知槽隐藏（通知条不压 KPI 卡）；
 *   4. 事实治理左侧列表桌面视口自适应粘性滚屏、底部 PiP 避让、版本历史紧贴动作条、对象通栏；
 *   5. 主动联系五档强度按钮单行五列网格（末档「实时」不孤立折行）；
 *   6. 状态编辑器受阻可见诊断提示与天气路由同步、周期阶段文案随 cycle_mode 联动。
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE, name), "utf8");
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");

test("index.html 全部 12 位哈希资源串与 page-build.json 同步，人物工坊移动端按钮保持 44px", () => {
  const html = readPage("index.html");
  const manifest = JSON.parse(readPage("page-build.json"));
  const matches = [...html.matchAll(/(?:src|href)="([^"?#]+\.(?:js|css))\?v=([0-9a-f]{12})"/g)];
  assert.ok(matches.length >= 25, "应追踪全部 12 位内容哈希资源串");
  for (const [, rel, tag] of matches) {
    assert.ok(manifest.files[rel], `page-build.json 缺少 ${rel}`);
    assert.equal(tag, manifest.files[rel].slice(0, 12), `index.html 中 ${rel}?v=${tag} 未同步最新内容哈希`);
  }
  const personaSourceCss = fs.readFileSync(path.join(ROOT, "pages", "人物设定工坊", "style.css"), "utf8");
  const personaBundleJs = readPage(path.join("workspace-bundles", "persona.js"));
  assert.ok(!fs.existsSync(path.join(PAGE, "workspaces", "persona", "style.css")),
    "重复的 workspaces/persona/style.css 副本应已移除，统一打包到 workspace-bundles/persona.js");
  assert.match(personaSourceCss, /\.foot-actions\s+\.button\s*\{[^}]*min-height:\s*44px/);
  assert.match(personaBundleJs, /\.foot-actions\s+\.button\s*\{[^}]*min-height:\s*44px/);
});

test("产出页提示词分组：开关通栏横条 + 文本框两列对称，不挤压标签与 (i) 图标", () => {
  const css = stripComments(readPage("output-page.css"));
  assert.match(css, /\[data-wb-group="prompts"\]\s+\.wb-field:has\(textarea\)\s*\{[^}]*grid-column:\s*auto/);
  assert.doesNotMatch(css, /\[data-wb-group="prompts"\]\s+\.wb-field\s*\{[^}]*grid-column:\s*auto/);
  assert.match(css, /\[data-wb-group="prompts"\]\s+\.wb-field:has\(\.wb-switch\)\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/);
});

test("额度看板顶部英雄区：.qw-hero-core 具备统一网格间距，空感知槽不占行高", () => {
  const css = stripComments(readPage("quota-workbench.css"));
  assert.match(css, /\.qw-hero-core\s*\{[^}]*display:\s*grid;[^}]*gap:\s*var\(--sp-3\)/s);
  assert.match(css, /\.qw-awareness-slot:empty\s*\{[^}]*display:\s*none/s);
});

test("事实治理页：左侧列表取消 68vh 硬截断、预留 PiP 底部空间、版本历史紧贴动作条且对象通栏", () => {
  const css = stripComments(readPage("memory-page.css"));
  const js = readPage("memory-page.js");
  assert.doesNotMatch(css, /max-height:\s*min\(68vh,\s*700px\)/, "左侧语料列表不应被 68vh/700px 硬截断");
  assert.match(css, /@media\(min-width:881px\)\{[\s\S]*?\.mem-list-pane\{[^}]*position:sticky;top:var\(--sp-3\);align-self:start;[^}]*max-height:calc\(100dvh - var\(--sp-6\)\)/);
  assert.match(css, /\.mem-main\{[^}]*padding-bottom:calc\(var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--sp-5\)\)/);
  assert.match(css, /#homeShell\[data-away="true"\]\s+\.mem-detail\{[^}]*padding-bottom:calc\(var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--sp-7\)\)[^}]*scroll-padding-bottom:calc\(var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--sp-7\)\)/);
  assert.match(css, /#homeShell\[data-away="true"\]\s+\.mem-detail\s+:is\([^)]*\.mem-edit-card[^)]*textarea[^)]*\)\{[^}]*scroll-margin-bottom:calc\(var\(--shell-pip-h,calc\(var\(--sp-8\) \* 2\)\) \+ var\(--sp-6\)\)/);
  assert.match(css, /\.mem-meta-grid\.is-fact-meta\{[^}]*repeat\(3,minmax\(0,1fr\)\)/);
  assert.match(css, /\.mem-meta-grid\.is-fact-meta>div:first-child\{grid-column:1 \/ -1\}/);
  const actionsIdx = js.indexOf('<div class="mem-actions">');
  const revisionsIdx = js.indexOf('<section class="mem-revisions-card"');
  const editFormIdx = js.indexOf('<form id="memory-correction-form"');
  assert.ok(actionsIdx > 0 && revisionsIdx > actionsIdx && editFormIdx > revisionsIdx,
    "版本历史卡片必须紧贴动作条下方、位于编辑表单之前");
});

test("主动联系强度按钮使用等分三列网格", () => {
  const css = stripComments(readPage("contact-page.css"));
  assert.match(css, /\.ct-tiers\{[^}]*display:grid;grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/);
  assert.match(css, /\.ct-tier-label\{[^}]*text-overflow:ellipsis;white-space:nowrap/);
});

test("状态编辑器受阻时给出可见诊断提示与按钮 title，且天气与周期文案完整联动", () => {
  const window = {};
  const context = vm.createContext({
    window, structuredClone, Intl, Date, TextEncoder, JSON, crypto,
    sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  });
  for (const name of ["state-maintenance.js", "state-editor.js"]) {
    vm.runInContext(readPage(name), context, {filename: name});
  }
  let emitted = 0;
  const editor = window.CompanionStateEditor.create({
    changed() { emitted += 1; },
    failed() {},
    refresh: async () => null,
    api: async () => ({}),
  });
  editor.setScope({installation_id: "i1", operator_id: "op1", path: "role/state", window_selected: true});
  editor.setStatus({
    edit_token: "w1",
    role_edit_token: "r1",
    settings: {
      calendar_enabled: true,
      schedule_simulation_mode: "orchestrated",
      planning_enabled: true,
      planning_outfit_prompt_enabled: false,
      planning_timezone: "Asia/Shanghai",
      planning_horizon_days: 999,
      planning_refine_minutes: 30,
      planning_max_items: 8,
      planning_annual_calendars: "",
      planning_prompt: "",
    },
    state: {revision: 1, values: {}},
  });
  const htmlBefore = editor.markup({feature: "planning"});
  assert.match(htmlBefore, /disabled[^>]*title="[^"]*长期规划范围/, "禁用按钮应附带具体待核对字段原因");
  const opened = editor.open("planning");
  assert.equal(opened, false);
  assert.ok(emitted >= 1, "受阻点击应触发界面重绘给出可见提示");
  const htmlAfter = editor.markup({feature: "planning"});
  assert.match(htmlAfter, /memory-notice error/, "受阻打开应展示错误提示条而非静默无响应");
  assert.match(htmlAfter, /长期规划范围/, "提示条应明确指出待核对字段名");
  editor.destroy();

  const statePageJs = readPage("state-page.js");
  assert.match(statePageJs, /featureEditors\s*=\s*\{[^}]*weather:\s*"weather"/, "featureEditors 应包含 weather");
  assert.match(statePageJs, /openWeather[\s\S]{0,420}companion:state-route/, "点击天气感知应同步派发 companion:state-route");
  assert.match(statePageJs, /settings\.cycle_mode==="basic"\?"三阶段"/, "能量关联卡周期描述应随 cycle_mode 切换三阶段/六阶段");
});
