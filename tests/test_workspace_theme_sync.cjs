/* 6 个嵌入式 srcdoc 工作区同源主题引擎与实时桥接回归测试。
 *
 * 覆盖：
 *   1. 六个嵌入式工作区样式表零静态硬编码 hex/rgba 色值，统一经 tokens.css + workspace-theme.css 继承；
 *   2. 六个工作区 × 六套原生主题（courtyard / dawn / dusk / night / walnut / contrast）全语义对比度 >= WCAG AA 4.5:1；
 *   3. product-page.js 首帧无闪烁 srcdoc 主题预注、theme-color/color-scheme 元数据同步与 sessionNonce 隔离；
 *   4. embedded-bridge.js 实时接收主题/令牌快照、旧主题名迁移、color-scheme 同步、安全值校验与 sessionNonce 防串扰；
 *   5. 全部 6 份 workspace-bundles/*.js 完整内联主壳色板、workspace-theme.css 与桥接脚本且无残留外部 link。
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const read = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf8").replace(/\r\n/g, "\n");
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");

const WORKSPACES = {
  host: "宿主管理",
  life: "日记与生活",
  relationships: "关系与记忆",
  identity: "关系与权限",
  persona: "人物设定工坊",
  designer: "新的她",
};
const ALL_THEMES = ["courtyard", "dawn", "dusk", "night", "walnut", "contrast"];

function hexToRgb(hex) {
  const clean = String(hex).trim().replace(/^#/, "");
  const full = clean.length === 3 ? clean.split("").map(c => c + c).join("") : clean;
  return [0, 2, 4].map(offset => parseInt(full.slice(offset, offset + 2), 16));
}

function relativeLuminance([r, g, b]) {
  const ch = v => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
}

function contrastRatio(fgHex, bgHex) {
  const l1 = relativeLuminance(hexToRgb(fgHex));
  const l2 = relativeLuminance(hexToRgb(bgHex));
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

function extractThemeMaps(css) {
  const clean = stripComments(css);
  const themes = new Map();
  for (const match of clean.matchAll(/([^{}]+)\{([^{}]+)\}/g)) {
    const [, selector, body] = match;
    for (const id of ALL_THEMES) {
      if (!selector.includes(`data-theme="${id}"`)) continue;
      if (!themes.has(id)) themes.set(id, {});
      const map = themes.get(id);
      for (const decl of body.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+)/gi)) {
        map[decl[1]] = decl[2].trim();
      }
    }
  }
  return themes;
}

function extractRootVarMap(css) {
  const clean = stripComments(css);
  const map = {};
  for (const match of clean.matchAll(/([^{}]+)\{([^{}]+)\}/g)) {
    const [, selector, body] = match;
    if (!/(^|,)\s*:root(?:\[data-theme\])?\s*(,|$)/.test(selector.trim())) continue;
    for (const decl of body.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+)/gi)) {
      map[decl[1]] = decl[2].trim();
    }
  }
  return map;
}

function resolveVar(value, maps, depth = 0) {
  if (!value || depth > 8) return value;
  const trimmed = String(value).trim();
  const match = /^var\(\s*(--[a-z0-9-]+)\s*(?:,\s*([^)]+))?\)$/i.exec(trimmed);
  if (!match) return trimmed;
  const [, name, fallback] = match;
  for (const map of maps) {
    if (map && map[name] && map[name] !== trimmed) {
      return resolveVar(map[name], maps, depth + 1);
    }
  }
  return fallback ? resolveVar(fallback.trim(), maps, depth + 1) : trimmed;
}

test("全部 6 个嵌入式工作区源码零静态硬编码色值，独立页与投影页完整引用主壳主题源", () => {
  for (const [id, cnName] of Object.entries(WORKSPACES)) {
    const css = stripComments(read("pages", cnName, "style.css"));
    assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/, `${id} (${cnName}) 不得保留静态 hex 色值`);
    const funcColors = [...css.matchAll(/\b(?:rgba?|hsla?|oklch|lab)\([^)]*\)/gi)]
      .map(m => m[0])
      .filter(v => !/^hsla?\(\s*var\(--/i.test(v));
    assert.deepEqual(funcColors, [], `${id} (${cnName}) 仍残留静态函数色值：${funcColors.join(", ")}`);

    const projectedCss = read("pages", "陪伴小屋", "workspaces", id, "style.css");
    assert.equal(projectedCss.trim(), read("pages", cnName, "style.css").trim(),
      `workspaces/${id}/style.css 未同步`);

    const sourceHtml = read("pages", cnName, "workspace.html");
    assert.match(sourceHtml, /href="\.\.\/陪伴小屋\/tokens\.css"/, `${id}/workspace.html 应引入 tokens.css`);
    assert.match(sourceHtml, /href="\.\.\/陪伴小屋\/workspace-theme\.css"/, `${id}/workspace.html 应引入 workspace-theme.css`);

    const projectedHtml = read("pages", "陪伴小屋", "workspaces", id, "index.html");
    assert.match(projectedHtml, /href="\.\.\/\.\.\/tokens\.css"/, `workspaces/${id}/index.html 应改写为 ../../tokens.css`);
    assert.match(projectedHtml, /href="\.\.\/\.\.\/workspace-theme\.css"/, `workspaces/${id}/index.html 应改写为 ../../workspace-theme.css`);
  }

  // 宿主管理拓扑图账号序列色已迁至语义令牌，无静态 hex
  const hostJs = read("pages", "宿主管理", "app.js");
  assert.doesNotMatch(hostJs, /#[0-9a-fA-F]{6}\b/, "宿主管理/app.js 不得残留硬编码 hex 账号色");
});

test("全部 6 个工作区 × 6 套原生主题全语义前后景对比度达标 WCAG AA (>= 4.5:1)", () => {
  const tokensMaps = extractThemeMaps(read("pages", "陪伴小屋", "tokens.css"));
  const bridgeMap = extractRootVarMap(read("pages", "陪伴小屋", "workspace-theme.css"));
  assert.equal(tokensMaps.size, 6);

  const semanticPairs = [
    ["--ink", "--page"],
    ["--ink", "--surface"],
    ["--ink", "--surface-muted"],
    ["--muted", "--surface"],
    ["--accent-strong", "--accent-soft"],
    ["--on-solid", "--accent-solid"],
    ["--on-solid", "--accent-solid-hover"],
    ["--success", "--success-soft"],
    ["--warning", "--warning-soft"],
    ["--danger", "--danger-soft"],
    ["--teal", "--teal-soft"],
    ["--coral", "--coral-soft"],
    ["--info", "--info-soft"],
    ["--text-primary", "--bg-canvas"],
    ["--text-strong", "--bg-surface-raised"],
  ];

  for (const themeId of ALL_THEMES) {
    const palette = tokensMaps.get(themeId);
    const resolve = key => resolveVar(bridgeMap[key], [palette, bridgeMap]);
    for (const [fg, bg] of semanticPairs) {
      const fgHex = resolve(fg);
      const bgHex = resolve(bg);
      assert.ok(fgHex?.startsWith("#") && bgHex?.startsWith("#"), `${themeId}: ${fg}=${fgHex}, ${bg}=${bgHex} 未解析到 hex`);
      const ratio = contrastRatio(fgHex, bgHex);
      assert.ok(ratio >= 4.5, `${themeId}: ${fg}(${fgHex}) / ${bg}(${bgHex}) 对比度仅 ${ratio.toFixed(2)}:1 (< 4.5:1)`);
    }
    if (themeId === "night" || themeId === "walnut") {
      assert.ok(relativeLuminance(hexToRgb(resolve("--page"))) < 0.05, `${themeId} 底色必须为深色`);
      assert.ok(contrastRatio(resolve("--ink"), resolve("--surface")) >= 7.0, `${themeId} 正文对比度应 >= 7:1`);
    }
  }
});

test("全部 6 份 srcdoc workspace-bundles/*.js 均已内联六套色板、主题桥且无外部相对 link", () => {
  for (const id of Object.keys(WORKSPACES)) {
    const raw = read("pages", "陪伴小屋", "workspace-bundles", `${id}.js`);
    const html = JSON.parse(raw.slice(raw.indexOf(']="') + 2, raw.lastIndexOf('";') + 1));
    assert.doesNotMatch(html, /href="\.\.\/陪伴小屋\/(?:tokens|workspace-theme)\.css"/,
      `workspace-bundles/${id}.js 不应残留未内联的相对 CSS link`);
    const style = (html.match(/<style>([\s\S]*?)<\/style>/) || [])[1] || "";
    for (const themeId of ALL_THEMES) {
      assert.ok(style.includes(`data-theme="${themeId}"`), `workspace-bundles/${id}.js 缺少主题 ${themeId}`);
    }
    for (const token of ["--bg-canvas:", "--text-primary:", "--teal:", "--surface-raised:", "--ok-ink:"]) {
      assert.ok(style.includes(token), `workspace-bundles/${id}.js 缺少工作区投影变量 ${token}`);
    }
  }
});

test("embedded-bridge.js 实时同步主题、令牌快照、旧主题名迁移、color-scheme 与 sessionNonce 防串扰", () => {
  const bridgeSrc = read("pages", "陪伴小屋", "embedded-bridge.js");
  const messages = [];
  const docEvents = {};
  const setProps = new Map();
  let onMessage = null;
  let metaScheme = "light";

  const rootStyle = {
    colorScheme: "light",
    setProperty(k, v) { setProps.set(k, v); },
    removeProperty(k) { setProps.delete(k); },
  };
  const parent = { postMessage(msg) { messages.push(msg); } };
  const document = {
    documentElement: { dataset: { theme: "courtyard" }, style: rootStyle },
    querySelector(sel) {
      if (sel === 'meta[name="color-scheme"]') {
        return { setAttribute(attr, val) { if (attr === "content") metaScheme = val; } };
      }
      return null;
    },
    addEventListener(type, fn) { docEvents[type] = fn; },
    dispatchEvent(event) { docEvents[event.type]?.(event); },
  };
  const window = {
    parent,
    addEventListener(type, fn) { if (type === "message") onMessage = fn; },
  };
  class TestCustomEvent { constructor(type, init = {}) { this.type = type; this.detail = init.detail; } }

  vm.runInNewContext(bridgeSrc, {
    window, document, parent, setTimeout, clearTimeout,
    Promise, Map, Set, Number, Math, Object, String, CustomEvent: TestCustomEvent,
  });
  messages.length = 0;

  const themeChanges = [];
  docEvents["companion-theme-change"] = event => themeChanges.push(event.detail);

  // 1) 绑定首个 sessionNonce 并同步 night 深色主题 + 令牌快照（同时过滤危险注入值）
  onMessage({
    source: parent,
    data: {
      channel: "companion-workspace",
      kind: "appearance",
      sessionNonce: "nonce-A",
      appearance: { theme: "night", density: "compact", radius: "sharp", typeScale: "l", motion: "low" },
      tokens: {
        "--t-canvas": "#15171f",
        "--t-text": "#e5e6ec",
        "--evil-prop": "#fff",
        "--t-accent": "red; background: url(javascript:alert(1))",
      },
    },
  });
  assert.equal(document.documentElement.dataset.theme, "night");
  assert.equal(document.documentElement.dataset.density, "compact");
  assert.equal(rootStyle.colorScheme, "dark");
  assert.equal(metaScheme, "dark");
  assert.equal(setProps.get("--t-canvas"), "#15171f");
  assert.equal(setProps.get("--t-text"), "#e5e6ec");
  assert.equal(setProps.has("--evil-prop"), false, "非白名单变量名不得写入");
  assert.equal(setProps.has("--t-accent"), false, "包含分号/url 的危险 CSS 值必须被拒绝");
  assert.equal(themeChanges.at(-1).theme, "night");

  // 2) 旧主题名迁移（mist -> dawn）且切回浅色 color-scheme
  onMessage({
    source: parent,
    data: {
      channel: "companion-workspace",
      kind: "theme",
      sessionNonce: "nonce-A",
      theme: "mist",
      tokens: { "--t-canvas": "#f4f1ea" },
    },
  });
  assert.equal(document.documentElement.dataset.theme, "dawn");
  assert.equal(rootStyle.colorScheme, "light");
  assert.equal(metaScheme, "light");
  assert.equal(setProps.get("--t-canvas"), "#f4f1ea");
  assert.equal(setProps.has("--t-text"), false, "新快照未包含的旧内联覆写应自动回收");

  // 3) 不同 sessionNonce 的滞后/串扰消息必须被静默丢弃
  onMessage({
    source: parent,
    data: {
      channel: "companion-workspace",
      kind: "theme",
      sessionNonce: "nonce-STALE",
      theme: "walnut",
    },
  });
  assert.equal(document.documentElement.dataset.theme, "dawn", "不匹配的 sessionNonce 不得覆写当前主题");

  // 4) 子页回传消息自动附带已绑定的 sessionNonce
  window.AstrBotPluginPage.reportDraft({ dirty: true });
  assert.equal(messages.at(-1).sessionNonce, "nonce-A");
});

test("product-page.js 对真实工作区 srcdoc 首帧预注当前主题并同步 theme-color / color-scheme", () => {
  const productSrc = read("pages", "陪伴小屋", "product-page.js");
  let themeColor = "#eef1f8";
  let colorScheme = "light";
  const computedMap = {
    "--t-canvas": "#15171f",
    "--t-surface": "#22252f",
    "--t-text": "#e5e6ec",
  };
  const document = {
    readyState: "complete",
    documentElement: { dataset: {} },
    body: { classList: { contains: () => false, add() {}, remove() {} } },
    querySelector(sel) {
      if (sel === 'meta[name="theme-color"]') return { setAttribute(k, v) { if (k === "content") themeColor = v; } };
      if (sel === 'meta[name="color-scheme"]') return { setAttribute(k, v) { if (k === "content") colorScheme = v; } };
      return null;
    },
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: () => ({ addEventListener() {}, setAttribute() {} }),
    addEventListener() {},
  };
  const window = {
    location: { href: "http://localhost/" },
    addEventListener() {},
    dispatchEvent() {},
    matchMedia: () => ({ matches: false }),
  };
  vm.runInNewContext(productSrc, {
    window, document, URL, navigator: { language: "zh-CN" },
    setTimeout, clearTimeout, console,
    getComputedStyle: () => ({ getPropertyValue: name => computedMap[name] || "" }),
    matchMedia: () => ({ matches: false }),
    localStorage: { getItem: k => k === "companion-v2-theme" ? "night" : null, setItem() {}, removeItem() {} },
  });

  const product = window.CompanionProduct;
  assert.equal(themeColor, "#15171f", "暗色主题下应同步 <meta name=theme-color>");
  assert.equal(colorScheme, "dark", "暗色主题下应同步 <meta name=color-scheme>");

  const tokens = product.collectThemeTokens();
  assert.equal(tokens["--t-canvas"], "#15171f");
  assert.equal(tokens["--t-text"], "#e5e6ec");

  const realHtml = '<!doctype html><html lang="zh-CN"><head><meta name="color-scheme" content="light"></head><body></body></html>';
  const hydrated = product.hydrateWorkspaceSrcdoc(realHtml);
  assert.match(hydrated, /<html lang="zh-CN"[^>]*data-theme="night"/);
  assert.match(hydrated, /<meta name="color-scheme" content="dark">/);

  // 非完整 HTML 片段（单测桩）保持原样不改写
  assert.equal(product.hydrateWorkspaceSrcdoc("<p>host</p>"), "<p>host</p>");
});
