"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE_DIR = path.resolve(__dirname, "..", "pages", "陪伴小屋");
const CJK_RE = /[\u4e00-\u9fff]/;

const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const plain = value => JSON.parse(JSON.stringify(value));

function loadWebuiContext() {
  const storage = {getItem: () => null, setItem() {}, removeItem() {}};
  const ctx = vm.createContext({
    window: {},
    document: {
      documentElement: {dataset: {}},
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener() {},
    },
    sessionStorage: storage,
    localStorage: storage,
    Intl,
    Date,
    Object,
    Array,
    Number,
    String,
    Boolean,
    JSON,
    Math,
    Set,
    Map,
    URLSearchParams,
    setTimeout,
    clearTimeout,
    I: name => `<i data-lucide="${name}"></i>`,
    escapeHTML: value => String(value ?? ""),
    normalizeSearchText: value => String(value ?? "").normalize("NFKC").toLowerCase(),
    button: (text, attrs, kind) => `<button class="button ${kind}" ${attrs}>${text}</button>`,
  });
  vm.runInContext(readPage("workbench-page.js"), ctx, {filename: "workbench-page.js"});
  vm.runInContext(readPage("config-editor.js"), ctx, {filename: "config-editor.js"});
  return ctx;
}

const EXPECTED_ORDER = [
  "interpretation_enabled",
  "journal_material_enabled",
  "journal_material_max_chars",
  "background_presence_enabled",
  "background_poll_interval_seconds",
  "reply_auto_capture_enabled",
  "reply_auto_capture_cooldown_seconds",
];

const EXPECTED_LABELS = {
  interpretation_enabled: "解读屏幕画面",
  journal_material_enabled: "允许作为日记素材",
  journal_material_max_chars: "单条素材最长字数",
  background_presence_enabled: "后台电脑在场感知",
  background_poll_interval_seconds: "在场状态轮询间隔（秒）",
  reply_auto_capture_enabled: "入站回复自动附带实时截屏",
  reply_auto_capture_cooldown_seconds: "入站截屏最小冷却时长（秒）",
};

const EXPECTED_BOOLEAN_FIELDS = [
  "interpretation_enabled",
  "journal_material_enabled",
  "background_presence_enabled",
  "reply_auto_capture_enabled",
];

const EXPECTED_SCREEN_TITLE = "屏幕解读、桌面在场、入站看屏与日记素材";

test("spec.screen 声明 Wave 1 与 Wave 2 全部字段的中文标题、说明、标签、帮助与顺序", () => {
  const ctx = loadWebuiContext();
  const screen = ctx.window.CompanionConfigEditors.spec.screen;
  assert.ok(screen, "config-editor.js 缺少 spec.screen");
  assert.equal(screen.title, EXPECTED_SCREEN_TITLE);
  assert.match(screen.title, CJK_RE);
  assert.equal(
    screen.note,
    "决定截到的画面能否被解读、是否开启低开销桌面在场感知、是否在私聊入站回复时自动附带临时实时截屏，以及能否作为日记素材；各项默认关闭。",
  );
  assert.match(screen.note, CJK_RE);
  assert.deepEqual(plain(screen.order), EXPECTED_ORDER);
  assert.deepEqual(plain(screen.labels), EXPECTED_LABELS);

  for (const field of EXPECTED_ORDER) {
    const label = screen.labels[field];
    assert.equal(typeof label, "string", `screen.labels.${field} 必须为字符串`);
    assert.ok(label.trim().length > 0, `screen.labels.${field} 不能为空`);
    assert.notEqual(label, field, `screen.labels.${field} 不能退化为英文键`);
    assert.match(label, CJK_RE, `screen.labels.${field} 必须包含中文`);
  }

  for (const field of [
    ...EXPECTED_BOOLEAN_FIELDS,
    "background_poll_interval_seconds",
    "reply_auto_capture_cooldown_seconds",
  ]) {
    const help = screen.helps[field];
    assert.equal(typeof help, "string", `screen.helps.${field} 必须为字符串`);
    assert.ok(help.trim().length > 0, `screen.helps.${field} 不能为空`);
    assert.notEqual(help, field, `screen.helps.${field} 不能退化为英文键`);
    assert.match(help, CJK_RE, `screen.helps.${field} 必须包含中文`);
  }

  assert.equal(
    screen.helps.background_presence_enabled,
    "仅轮询电脑活跃、观影、空闲、挂机、锁屏与熄屏状态及脱敏应用、媒体、电源与近期活动轨迹（不传截图、零视觉模型消耗），仅存内存并在私聊回复时参考。",
  );
  assert.match(screen.helps.background_presence_enabled, /不传截图/);
  assert.match(screen.helps.background_presence_enabled, /零视觉模型消耗/);
  assert.match(screen.helps.background_poll_interval_seconds, /30/);
  assert.match(screen.helps.background_poll_interval_seconds, /600/);

  assert.match(screen.helps.reply_auto_capture_enabled, /零额外视觉模型消耗/);
  assert.match(screen.helps.reply_auto_capture_enabled, /前台回复模型/);
  assert.match(screen.helps.reply_auto_capture_enabled, /不落盘/);
  assert.match(screen.helps.reply_auto_capture_enabled, /锁屏、熄屏、挂机或私密应用时自动跳过/);
  assert.match(screen.helps.reply_auto_capture_enabled, /可单独开启/);
  assert.match(screen.helps.reply_auto_capture_cooldown_seconds, /0/);
  assert.match(screen.helps.reply_auto_capture_cooldown_seconds, /600/);
});

test("workbench-page.js 与 config-editor.js 的 errors 键集保持严格一致并更新 screen_configuration_invalid", () => {
  const ctx = loadWebuiContext();
  const wbErrors = ctx.window.CompanionWorkbench.errors;
  const ceErrors = ctx.window.CompanionConfigEditors.errors;

  assert.deepEqual(
    Object.keys(ceErrors).sort(),
    Object.keys(wbErrors).sort(),
    "CompanionConfigEditors.errors 必须与 CompanionWorkbench.errors 键集一致",
  );
  assert.equal(Object.keys(ceErrors).length, Object.keys(wbErrors).length);
  assert.equal(
    wbErrors.screen_configuration_invalid,
    "请核对屏幕开关、字数上限以及轮询与冷却时长范围。",
  );
  assert.match(wbErrors.screen_configuration_invalid, CJK_RE);
});

test("app.js 正确绑定 #screenConfigWorkspace 标题、搜索跳转与「全部功能」领域分组", () => {
  const ctx = loadWebuiContext();
  const appSrc = readPage("app.js");

  assert.match(
    appSrc,
    /configEditors\('screenConfigWorkspace',\['screen'\],'屏幕解读、桌面在场、入站看屏与日记素材'\)/,
    "app.js 必须使用更新后的 #screenConfigWorkspace 中文标签",
  );

  const sLoc = appSrc.indexOf("const configSearchLocations={");
  const eLoc = appSrc.indexOf("let visibleSearchResults=[];");
  assert.ok(sLoc >= 0 && eLoc > sLoc, "无法在 app.js 中定位 configSearchLocations");
  vm.runInContext(
    `${appSrc.slice(sLoc, eLoc)}
    window.__search = {configSearchLocations, configSearchLocation};`,
    ctx,
    {filename: "app-search.js"},
  );

  const pageLabelsMatch = appSrc.match(/const pageLabels=(\{[^}]+\});/);
  assert.ok(pageLabelsMatch, "无法在 app.js 中定位 pageLabels");
  const pageLabels = vm.runInNewContext(`(${pageLabelsMatch[1]})`);

  const screenEntries = plain(
    ctx.window.CompanionConfigEditors
      .searchEntries()
      .filter(entry => entry.group === "screen"),
  );
  assert.deepEqual(
    screenEntries.map(entry => entry.field),
    EXPECTED_ORDER,
    "searchEntries() 中的 screen 字段顺序必须与 spec.screen.order 一致",
  );

  for (const entry of screenEntries) {
    assert.equal(entry.groupTitle, EXPECTED_SCREEN_TITLE);
    assert.match(entry.label, CJK_RE);
    const loc = ctx.window.__search.configSearchLocation(entry);
    assert.ok(loc, `screen.${entry.field} 缺少搜索跳转位置`);
    assert.equal(loc.tab, "perception");
    assert.equal(loc.root, "#screenConfigWorkspace");
    assert.ok(pageLabels[loc.tab], `pageLabels 缺少 ${loc.tab}`);
    assert.match(pageLabels[loc.tab], CJK_RE);
  }

  const sAll = appSrc.indexOf("const allFeatureDomainOrder=");
  const eAll = appSrc.indexOf("/* 分发表只保留");
  assert.ok(sAll >= 0 && eAll > sAll, "无法在 app.js 中定位全部功能面板定义");
  ctx.window.CompanionProduct = {scopeKey: () => "role-screen-test"};
  ctx.product = ctx.window.CompanionProduct;
  vm.runInContext(
    `${appSrc.slice(sAll, eAll)}
    window.__all = {
      state: allFeaturesState,
      domainSections: allFeatureDomainSections,
      board: allFeatureBoardGroups,
      index: allFeatureIndex,
      render: renderAllFeatureBoard,
    };`,
    ctx,
    {filename: "app-all-features.js"},
  );

  assert.ok(
    ctx.window.__all.domainSections["理解、知识与感知"].includes("screen"),
    "allFeatureDomainSections['理解、知识与感知'] 必须包含 screen",
  );

  ctx.window.__all.state.sections = {
    screen: {
      section: "screen",
      group_id: "screen",
      scope: "window",
      edit_token: "a".repeat(64),
      settings: {
        interpretation_enabled: false,
        journal_material_enabled: false,
        journal_material_max_chars: 700,
        background_presence_enabled: false,
        background_poll_interval_seconds: 60,
        reply_auto_capture_enabled: false,
        reply_auto_capture_cooldown_seconds: 60,
      },
      fields: {
        interpretation_enabled: {kind: "boolean", default: false, write_layer: "window"},
        journal_material_enabled: {kind: "boolean", default: false, write_layer: "window"},
        journal_material_max_chars: {kind: "integer", default: 700, write_layer: "window"},
        background_presence_enabled: {kind: "boolean", default: false, write_layer: "window"},
        background_poll_interval_seconds: {kind: "integer", default: 60, write_layer: "window"},
        reply_auto_capture_enabled: {kind: "boolean", default: false, write_layer: "window"},
        reply_auto_capture_cooldown_seconds: {kind: "integer", default: 60, write_layer: "window"},
      },
    },
  };
  ctx.window.__all.state.endpoints = {screen: "host/targets/t/roles/r/config"};
  ctx.window.__all.state.draft = {
    screen: {
      interpretation_enabled: false,
      journal_material_enabled: false,
      background_presence_enabled: false,
      reply_auto_capture_enabled: false,
    },
  };
  ctx.window.__all.state.loaded = true;

  const board = plain(ctx.window.__all.board());
  assert.deepEqual(board.map(group => group.domain), ["理解、知识与感知"]);
  const rows = board[0].rows;
  assert.deepEqual(
    rows.map(row => row.key),
    EXPECTED_BOOLEAN_FIELDS.map(field => `screen.${field}`),
  );
  for (const row of rows) {
    assert.match(row.label, CJK_RE);
    assert.match(row.help, CJK_RE);
    assert.notEqual(row.label, row.field);
    assert.notEqual(row.help, row.field);
    assert.equal(row.scopeLabel, "当前角色/窗口");
  }

  const indexKeys = Object.keys(plain(ctx.window.__all.index()));
  assert.deepEqual(
    indexKeys,
    EXPECTED_BOOLEAN_FIELDS.map(field => `screen.${field}`),
  );

  const html = ctx.window.__all.render();
  assert.doesNotMatch(html, /<code>([^<]+)<\/code><small>\1<\/small>/);
  assert.match(html, /后台电脑在场感知/);
  assert.match(html, /入站回复自动附带实时截屏/);
});
