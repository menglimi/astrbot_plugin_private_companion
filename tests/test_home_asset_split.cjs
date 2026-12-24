/* 陪伴小屋首页与子页资源拆分契约回归测试。
 *
 * 守住四组不变量：
 *   1. home-bundle.css 与 subpages-bundle.css 精确划分 css-sources.json（零漏项、零重复、保源序），
 *      旧单块 bundle.css 不再滞留，首页首屏仅同步链接 home-bundle.css 与 home-loading.css；
 *   2. index.html 首屏直接加载 <= 20 个核心 defer 脚本（<= 1.6 MB），其余子页脚本全部位于
 *      inert <template data-route-bundle="..."> 中（供 AstrBot 透明改写 asset_token），
 *      且无重复脚本、所有路由分包与 app.js 的 ROUTE_BUNDLE_DEPS 完全对齐；
 *   3. 路由资源加载器按拓扑 DAG 去重加载、并发共享单飞 Promise、加载失败释放缓存允许重试，
 *      子页样式表按 home-bundle.css -> subpages-bundle.css -> qzone-images.css -> ui-field-align.css
 *      顺序原位插槽挂入并等待 onload。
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

function extractBundleSections(css) {
  return [...css.matchAll(/^\/\* ([^ ]+\.css) \*\/$/gm)].map(m => m[1]);
}

function stripTemplates(html) {
  return html.replace(/<template\b[\s\S]*?<\/template>/gi, "");
}

test("home-bundle.css 与 subpages-bundle.css 精确划分 css-sources.json 且保持原始顺序", () => {
  const sources = JSON.parse(readPage("css-sources.json"));
  const homeCss = readPage("home-bundle.css");
  const subCss = readPage("subpages-bundle.css");
  const homeSections = extractBundleSections(homeCss);
  const subSections = extractBundleSections(subCss);

  assert.equal(fs.existsSync(path.join(PAGE, "bundle.css")), false, "旧单块 bundle.css 应移除");
  assert.ok(homeSections.length >= 12, "home-bundle.css 应包含首页核心样式表");
  assert.ok(subSections.length >= 45, "subpages-bundle.css 应承载大部分子页样式表");

  const overlap = homeSections.filter(name => subSections.includes(name));
  assert.deepEqual(overlap, [], `样式表不得同时出现在两份合包中：${overlap.join("、")}`);

  const union = new Set([...homeSections, ...subSections]);
  assert.deepEqual([...union].sort(), [...sources].sort(), "两份合包的并集必须与 css-sources.json 完全一致");

  const orderIndices = list => list.map(name => sources.indexOf(name));
  const assertAscending = (label, list) => {
    const idx = orderIndices(list);
    for (let i = 1; i < idx.length; i += 1) {
      assert.ok(idx[i] > idx[i - 1], `${label} 破坏了 css-sources.json 源顺序：${list[i - 1]} -> ${list[i]}`);
    }
  };
  assertAscending("home-bundle.css", homeSections);
  assertAscending("subpages-bundle.css", subSections);

  const homeBytes = Buffer.byteLength(homeCss, "utf8");
  const subBytes = Buffer.byteLength(subCss, "utf8");
  assert.ok(homeBytes <= 450 * 1024, `home-bundle.css 过大：${(homeBytes / 1024).toFixed(1)} KB`);
  assert.ok(subBytes >= 1800 * 1024, `subpages-bundle.css 偏小，可能未拆出子页样式：${(subBytes / 1024).toFixed(1)} KB`);
});

test("index.html 仅同步加载首页核心 CSS 与 JS，子页资源全部位于 inert template 且与 ROUTE_BUNDLE_DEPS 对齐", () => {
  const html = readPage("index.html");
  const directHtml = stripTemplates(html);

  const directLinks = [...directHtml.matchAll(/<link\s+rel="stylesheet"\s+href="([^"?]+)[^"]*"/g)].map(m => m[1]);
  assert.deepEqual(directLinks, ["home-bundle.css", "home-loading.css"],
    `首页直接链接的样式表应仅含 home-bundle.css 与 home-loading.css，实际：${directLinks.join(", ")}`);

  const subStyleMatch = html.match(/<template\s+data-subpage-style="subpages">([\s\S]*?)<\/template>/);
  assert.ok(subStyleMatch, "index.html 缺少 <template data-subpage-style=\"subpages\">");
  const lazyLinks = [...subStyleMatch[1].matchAll(/<link\s+rel="stylesheet"\s+href="([^"?]+)[^"]*"/g)].map(m => m[1]);
  assert.deepEqual(lazyLinks, ["subpages-bundle.css", "qzone-images.css", "ui-field-align.css"]);

  const directScripts = [...directHtml.matchAll(/<script\s+defer\s+src="([^"?]+)[^"]*"/g)].map(m => m[1]);
  assert.ok(directScripts.length <= 20, `首屏 defer 脚本过多：${directScripts.length}`);
  const directBytes = directScripts.reduce((sum, rel) => sum + fs.statSync(path.join(PAGE, rel)).size, 0);
  assert.ok(directBytes <= 1700 * 1024, `首屏核心 JS 体积超预算：${(directBytes / 1024).toFixed(1)} KB`);

  const routeTemplates = new Map();
  for (const m of html.matchAll(/<template\s+data-route-bundle="([^"]+)">([\s\S]*?)<\/template>/g)) {
    const scripts = [...m[2].matchAll(/<script\s+src="([^"?]+)[^"]*"/g)].map(s => s[1]);
    assert.ok(scripts.length >= 1, `路由分包 ${m[1]} 为空`);
    routeTemplates.set(m[1], scripts);
  }
  assert.ok(routeTemplates.size >= 15, `路由分包数量异常：${routeTemplates.size}`);

  // 所有脚本全局唯一（无重复引用）
  const allScripts = [...directScripts, ...[...routeTemplates.values()].flat()];
  assert.equal(new Set(allScripts).size, allScripts.length, "index.html 存在重复脚本声明");

  // 核对 app.js 中 ROUTE_BUNDLE_DEPS 声明的所有分包均存在于 index.html
  const appSrc = readPage("app.js");
  const depsMatch = appSrc.match(/const ROUTE_BUNDLE_DEPS=Object\.freeze\((\{[\s\S]*?\})\);/);
  assert.ok(depsMatch, "app.js 缺少 ROUTE_BUNDLE_DEPS");
  const deps = vm.runInNewContext(`(${depsMatch[1]})`);
  for (const [bundleName, prereqs] of Object.entries(deps)) {
    assert.ok(routeTemplates.has(bundleName), `ROUTE_BUNDLE_DEPS 中的 ${bundleName} 缺少对应 <template data-route-bundle>`);
    for (const dep of prereqs) {
      assert.ok(dep in deps, `分包 ${bundleName} 声明了未知前置依赖 ${dep}`);
    }
  }
  for (const tplName of routeTemplates.keys()) {
    if (tplName === "modules-ready") continue;
    assert.ok(tplName in deps, `<template data-route-bundle="${tplName}"> 未在 app.js 的 ROUTE_BUNDLE_DEPS 中登记`);
  }
});

test("路由资源加载器按拓扑 DAG 去重加载、原位插入子页样式并在失败后支持重试", async () => {
  const appSrc = readPage("app.js");
  const start = appSrc.indexOf("const ROUTE_BUNDLE_DEPS=Object.freeze(");
  const end = appSrc.indexOf("function loadRoomEngine()");
  assert.ok(start > 0 && end > start, "无法定位 app.js 路由加载器区块");
  const loaderSnippet = appSrc.slice(start, end);

  const headChildren = [];
  const head = {
    appendChild(node) {
      node.parentNode = head;
      headChildren.push(node);
      if (node.tagName === "SCRIPT") onScriptMounted(node);
    },
  };
  const makeNode = (tag, attrs = {}) => {
    const node = {
      tagName: tag.toUpperCase(),
      ...attrs,
      dataset: {},
      parentNode: head,
      getAttribute(k) { return this[k] ?? null; },
      after(other) {
        const idx = headChildren.indexOf(this);
        other.parentNode = head;
        if (idx >= 0) headChildren.splice(idx + 1, 0, other);
        else headChildren.push(other);
      },
      before(other) {
        const idx = headChildren.indexOf(this);
        other.parentNode = head;
        if (idx >= 0) headChildren.splice(idx, 0, other);
        else headChildren.push(other);
      },
      remove() {
        const idx = headChildren.indexOf(this);
        if (idx >= 0) headChildren.splice(idx, 1);
        this.parentNode = null;
      },
    };
    return node;
  };

  const homeStyleLink = makeNode("link", {rel: "stylesheet", href: "home-bundle.css?v=home"});
  const homeLoadingLink = makeNode("link", {rel: "stylesheet", href: "home-loading.css?v=load"});
  headChildren.push(homeStyleLink, homeLoadingLink);

  const templates = {
    'template[data-subpage-style="subpages"]': {
      content: {
        querySelectorAll: () => [
          makeNode("link", {href: "subpages-bundle.css?v=sub"}),
          makeNode("link", {href: "qzone-images.css?v=qz"}),
          makeNode("link", {href: "ui-field-align.css?v=ui"}),
        ],
      },
    },
    'template[data-route-bundle="search"]': {
      content: {querySelectorAll: () => [makeNode("script", {src: "search-engine.js?v=1"})]},
    },
    'template[data-route-bundle="shared"]': {
      content: {querySelectorAll: () => [makeNode("script", {src: "workbench-page.js?v=1"})]},
    },
    'template[data-route-bundle="semantic"]': {
      content: {querySelectorAll: () => [makeNode("script", {src: "semantic-page.js?v=1"})]},
    },
    'template[data-route-bundle="expression"]': {
      content: {querySelectorAll: () => [makeNode("script", {src: "reply-page.js?v=1"})]},
    },
  };

  const executedScripts = [];
  let failOnce = "reply-page.js?v=1";
  let modulesReadyCount = 0;

  function onScriptMounted(node) {
    queueMicrotask(() => {
      if (node.src === failOnce) {
        failOnce = "";
        node.onerror?.();
        return;
      }
      executedScripts.push(node.src);
      node.onload?.();
    });
  }

  const origBefore = homeStyleLink.before;
  const ctxDocument = {
    head,
    querySelector: sel => sel === 'link[data-home-style]' ? homeStyleLink : (templates[sel] || null),
    createComment: text => {
      const c = makeNode("#comment", {text});
      const baseBefore = c.before.bind(c);
      c.before = node => {
        baseBefore(node);
        if (node.tagName === "LINK" && node.rel === "stylesheet") {
          // 故意打乱完成顺序（ui-field-align 最快完成），验证 DOM 级联顺序仍严格受插槽控制。
          const delay = node.href.includes("ui-field-align") ? 0 : node.href.includes("qzone") ? 2 : 5;
          setTimeout(() => node.onload?.(), delay);
        }
      };
      return c;
    },
    createElement: tag => makeNode(tag),
  };

  const windowObj = {
    dispatchEvent(ev) { if (ev?.type === "companion:modules-ready") modulesReadyCount += 1; },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document: ctxDocument,
    CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts?.detail; } },
    Set, Map, Promise, Object, Array, Error, console,
    route: "life", manageTab: "", dataPane: "", manageTabs: [], manageSubtitles: {},
    panelHead: () => "", button: () => "", escapeHTML: s => String(s), icons: () => {},
    invalidateSearchCache: () => {}, toast: () => {},
  });
  vm.runInContext(loaderSnippet, ctx);

  // 首次并发调用：reply-page.js 模拟失败一次 -> 确认失败后缓存释放，二次重试成功。
  await assert.rejects(() => Promise.all([
    windowObj.CompanionRouteAssets.ensure(["expression"], {styles: true}),
    windowObj.CompanionRouteAssets.ensure(["expression"], {styles: true}),
  ]));
  await windowObj.CompanionRouteAssets.ensure(["expression"], {styles: true});

  assert.deepEqual(executedScripts, [
    "search-engine.js?v=1",
    "workbench-page.js?v=1",
    "semantic-page.js?v=1",
    "reply-page.js?v=1",
  ], "前置依赖必须严格按拓扑顺序去重执行");

  const stylesheetOrder = headChildren
    .filter(n => n.tagName === "LINK" && n.rel === "stylesheet")
    .map(n => n.href);
  assert.deepEqual(stylesheetOrder, [
    "home-bundle.css?v=home",
    "subpages-bundle.css?v=sub",
    "qzone-images.css?v=qz",
    "ui-field-align.css?v=ui",
    "home-loading.css?v=load",
  ], "子页样式表必须按原位插槽严格排在 home-bundle.css 之后、home-loading.css 之前");

  assert.equal(windowObj.CompanionRouteAssets.isReady(["expression"], true), true);
  assert.equal(modulesReadyCount, 1);

  // 再次调用应瞬时命中缓存，不重复加载任何脚本。
  await windowObj.CompanionRouteAssets.ensure(["expression"], {styles: true});
  assert.equal(executedScripts.length, 4);
});

test("首屏永久导航栏与帮助入口规则已下沉到 home-bundle.css（shell.css），冷启动不依赖懒加载 help-page.css", () => {
  const homeBundle = readPage("home-bundle.css");
  const helpCss = readPage("help-page.css");
  const indexHtml = readPage("index.html");

  assert.match(homeBundle, /#homeShell\s+\.rail-foot\s*\{\s*flex:\s*none;\s*\}/,
    "home-bundle.css 必须同步包含 #homeShell .rail-foot 固定底栏规则");
  assert.match(homeBundle, /#homeShell:not\(\[data-rail="expanded"\]\)\s+\.help-entry/,
    "home-bundle.css 必须同步包含窄屏图标栏 .help-entry 样式");
  assert.match(homeBundle, /#homeShell\s+\.rail-foot\s+\.help-entry\s*\{[^}]*width:\s*44px/s,
    "home-bundle.css 必须同步包含移动端 44px .help-entry 样式");
  assert.doesNotMatch(helpCss, /#homeShell\s+\.rail-foot/,
    "懒加载 help-page.css 不应再持有永久导航外壳规则");
  assert.match(indexHtml, /class="shell-nav-link help-entry"[\s\S]{0,140}<span>我有问题<\/span>/,
    "index.html 底部帮助入口应使用 <span> 与其余 rail-foot 按钮结构对齐");
});
