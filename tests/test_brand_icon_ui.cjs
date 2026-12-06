"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const PAGE_DIR = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");

const SAMPLE_PNG_DATA_URL =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";

function makeClassList(initial = []) {
  const set = new Set(initial);
  return {
    add: (...items) => items.forEach(i => set.add(i)),
    remove: (...items) => items.forEach(i => set.delete(i)),
    toggle: (item, force) => {
      const next = force === undefined ? !set.has(item) : Boolean(force);
      if (next) set.add(item); else set.delete(item);
      return next;
    },
    contains: item => set.has(item),
  };
}

test("brand-icon.js 零闪烁水合左上角图标、支持点击触发裁剪弹窗、上传与恢复默认", async () => {
  const brandJs = readPage("brand-icon.js");
  const requests = [];
  const toasts = [];
  const symbolListeners = {};
  const dialogListeners = {};

  const symbol = {
    classList: makeClassList(["brand-symbol"]),
    attrs: {},
    dataset: {},
    innerHTML: '<i data-lucide="house"></i>',
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(type, fn) { symbolListeners[type] = fn; },
    querySelector: () => null,
    focus() {},
    isConnected: true,
  };
  const railBrand = {
    id: "railBrand",
    classList: makeClassList(["rail-brand"]),
    querySelector: sel => (sel === ".brand-symbol" ? symbol : null),
  };
  const apvMark = {
    classList: makeClassList(["apv-brand-mark"]),
    innerHTML: "",
    textContent: "屋",
  };
  const dialog = {
    id: "brandIconDialog",
    className: "",
    open: false,
    isConnected: true,
    innerHTML: "",
    attrs: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    removeAttribute(k) { delete this.attrs[k]; },
    showModal() { this.open = true; },
    close() { this.open = false; },
    addEventListener(type, fn) { dialogListeners[type] = fn; },
    querySelector(sel) {
      if (sel === "[data-brand-crop-wrap]") return { clientWidth: 260, classList: makeClassList() };
      if (sel === "[data-brand-crop-canvas]") return { width: 260, height: 260, getContext: () => ({ setTransform() {}, clearRect() {}, drawImage() {} }) };
      if (sel === "[data-brand-preview-rail]" || sel === "[data-brand-preview-orb]") {
        return { classList: makeClassList(), innerHTML: "" };
      }
      return null;
    },
  };

  let serverMeta = {
    custom: true,
    updated_at: "2026-11-30T00:05:00+00:00",
    mime: "image/png",
    size: 1024,
    url: "/astrbot_plugin_private_companion/brand-icon?v=abc123",
    data_url: SAMPLE_PNG_DATA_URL,
  };

  const document = {
    readyState: "complete",
    activeElement: null,
    body: { appendChild() {} },
    getElementById: id => (id === "railBrand" ? railBrand : id === "brandIconDialog" ? dialog : null),
    querySelectorAll: sel => (sel === ".apv-brand-mark" ? [apvMark] : []),
    createElement: tag => {
      if (tag === "dialog") return dialog;
      if (tag === "canvas") {
        return {
          width: 256,
          height: 256,
          getContext: () => ({ clearRect() {}, drawImage() {} }),
          toDataURL: () => SAMPLE_PNG_DATA_URL,
        };
      }
      return {};
    },
  };

  const win = {
    document,
    devicePixelRatio: 1,
    toast: msg => toasts.push(msg),
    CompanionProduct: {
      unwrap: v => v,
      request: async (method, endpoint, body) => {
        requests.push({ method, endpoint, body });
        if (method === "GET" && endpoint === "brand-icon/meta") return serverMeta;
        if (method === "POST" && endpoint === "brand-icon") {
          serverMeta = {
            ok: true,
            custom: true,
            updated_at: "2026-11-30T00:10:00+00:00",
            mime: "image/png",
            size: 2048,
            url: "/astrbot_plugin_private_companion/brand-icon?v=def456",
            data_url: body.data_url,
          };
          return serverMeta;
        }
        if (method === "POST" && endpoint === "brand-icon/reset") {
          serverMeta = { ok: true, custom: false, updated_at: "", mime: "", size: 0, url: "", data_url: "" };
          return serverMeta;
        }
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
  };

  vm.runInNewContext(brandJs, {
    window: win, document, Date, Intl, Math, Number, String, Array, Object, RegExp, Set, Promise,
    setTimeout, clearTimeout,
  });
  await new Promise(resolve => setImmediate(resolve));

  assert.equal(requests[0].endpoint, "brand-icon/meta");
  assert.equal(symbol.classList.contains("has-custom-icon"), true, "水合自定义图标后 .brand-symbol 应加上 .has-custom-icon");
  assert.match(symbol.innerHTML, /class="brand-symbol-img"/, "自定义图标应渲染为 .brand-symbol-img");
  assert.equal(apvMark.classList.contains("has-custom"), true, "外观预览窗微图标应同步水合");

  /* 点击左上角图标应阻止跳回首页并弹出裁剪工作台 */
  let prevented = false, stopped = false;
  symbolListeners.click({ preventDefault() { prevented = true; }, stopPropagation() { stopped = true; } });
  assert.equal(prevented, true);
  assert.equal(stopped, true);
  assert.equal(dialog.open, true);
  assert.match(dialog.innerHTML, /自定义左上角图标/);

  /* 平移裁剪边界夹紧与上传保存 */
  win.CompanionBrandIcon._internals.setDraftForTest({
    img: { width: 512, height: 256 },
    naturalW: 512,
    naturalH: 256,
    rawDataUrl: SAMPLE_PNG_DATA_URL,
    mime: "image/png",
    fileName: "avatar.png",
    fileSize: 2048,
    zoom: 1.5,
    panX: 9999,
    panY: -9999,
  });
  win.CompanionBrandIcon._internals.clampPan(260);
  const clamped = win.CompanionBrandIcon._internals.getDraft();
  assert.ok(clamped.panX < 9999 && clamped.panX > 0, "水平平移应按画布缩放比例安全夹紧");
  assert.ok(clamped.panY > -9999 && clamped.panY < 0, "垂直平移应按画布缩放比例安全夹紧");

  dialogListeners.click({ target: { closest: sel => (sel === "[data-brand-save]" ? {} : null) } });
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(requests.some(r => r.method === "POST" && r.endpoint === "brand-icon" && r.body.data_url === SAMPLE_PNG_DATA_URL));
  assert.equal(dialog.open, false, "保存成功后应自动关闭弹窗");
  assert.ok(toasts.some(t => /左上角品牌图标已更新/.test(t)));

  /* 恢复默认图标应还原为默认小屋图标 */
  await win.CompanionBrandIcon.resetToDefault();
  assert.ok(requests.some(r => r.method === "POST" && r.endpoint === "brand-icon/reset"));
  assert.equal(symbol.classList.contains("has-custom-icon"), false, "恢复默认后应移除 .has-custom-icon");
  assert.match(symbol.innerHTML, /<svg/, "恢复默认后应还原小屋 SVG 图标");
  assert.equal(apvMark.classList.contains("has-custom"), false);
});

test("外观与设置页展示自定义图标入口、全局搜索收录自定义左上角图标，且 brand-icon.css 零硬编码色值与尺度", () => {
  const appearanceJs = readPage("appearance-page.js");
  const appJs = readPage("app.js");
  const brandCss = stripComments(readPage("brand-icon.css"));
  const indexHtml = readPage("index.html");

  assert.match(indexHtml, /brand-icon\.js\?v=/, "index.html 应引入 brand-icon.js");
  assert.match(appearanceJs, /自定义左上角图标[\s\S]*data-ap-brand-icon/, "外观与设置页应渲染自定义左上角图标卡片与按钮");
  assert.match(appJs, /\['自定义左上角图标'[\s\S]*openBrandIcon:true[\s\S]*'自定义图标'[\s\S]*'左上角图标'[\s\S]*'zdytb'[\s\S]*'zsjtb'/,
    "app.js searchIndex 应完整收录自定义左上角图标与拼音/别名");
  assert.match(appJs, /if\(opts\.openBrandIcon\)window\.CompanionBrandIcon\?\.openModal\?\.\(\)/,
    "点击全局搜索结果应自动打开自定义图标裁剪弹窗");

  assert.doesNotMatch(brandCss, /#[0-9a-fA-F]{3,8}\b/, "brand-icon.css 不得出现硬编码 hex 色值");
  assert.doesNotMatch(brandCss, /rgba?\(/i, "brand-icon.css 不得出现硬编码 rgb()/rgba()");
  assert.match(brandCss, /@media\s*\(max-width:\s*640px\)/, "brand-icon.css 应提供移动端 <=640px 响应布局");
  assert.match(brandCss, /@media\s*\(prefers-reduced-motion:\s*reduce\)/, "brand-icon.css 应遵循 prefers-reduced-motion");
  assert.match(brandCss, /:root\[data-motion="off"\]/, "brand-icon.css 应遵循 [data-motion=\"off\"]");

  /* 自定义图标与全部预览/裁剪框应保持与原小屋图标一致的圆角方形，而非圆形 */
  const expectRuleRadius = (selectorRe, expectedRadiusRe, label) => {
    const m = brandCss.match(new RegExp(`${selectorRe}\\s*\\{([^}]*)\\}`));
    assert.ok(m, `未找到 ${label} 的 CSS 规则`);
    assert.match(m[1], expectedRadiusRe, `${label} 应使用与原图标一致的圆角方形令牌`);
    assert.doesNotMatch(m[1], /border-radius\s*:\s*(?:var\(--r-pill\)|50%|999px)/, `${label} 不应被裁成圆形`);
  };
  expectRuleRadius("#homeShell\\s+\\.rail-brand\\s+\\.brand-symbol\\.has-custom-icon", /border-radius\s*:\s*var\(--r-md\)/, "侧栏/移动端顶栏自定义图标");
  expectRuleRadius("\\.ap-brand-thumb", /border-radius\s*:\s*var\(--r-md\)/, "外观页图标缩略图");
  expectRuleRadius("\\.apv-brand-mark\\.has-custom", /border-radius\s*:\s*var\(--skin-r-sm,\s*var\(--r-sm\)\)/, "外观预览窗微图标");
  expectRuleRadius("\\.brand-icon-crop-guide", /border-radius\s*:\s*calc\(var\(--r-xl\)\s*\*\s*2\.4\)/, "裁剪工作台辅助框");
  expectRuleRadius("\\.brand-icon-rail-mock-badge", /border-radius\s*:\s*var\(--r-md\)/, "侧栏实时预览徽标");
  expectRuleRadius("\\.brand-icon-orb-preview", /border-radius\s*:\s*var\(--r-lg\)/, "大尺寸细节预览框");
});

test("brand-icon 零闪烁首帧缓存命中时不重设 DOM，冷启动未就绪时隐藏默认图标", async () => {
  const brandJs = readPage("brand-icon.js");
  const indexHtml = readPage("index.html");
  assert.match(indexHtml, /companion-v2-brand-icon-cache/, "index.html 首帧内联脚本应读取品牌图标缓存");
  assert.match(indexHtml, /dataset\.brandIconState="loading"/, "冷启动无缓存时应设为 loading 隐藏默认图标");

  const storage = new Map([
    [
      "companion-v2-brand-icon-cache",
      JSON.stringify({
        state: "custom",
        src: SAMPLE_PNG_DATA_URL,
        version: "2026-12-01T00:00:00+00:00",
        updatedAt: "2026-12-01T00:00:00+00:00",
      }),
    ],
  ]);
  let innerHtmlWrites = 0;
  let currentHtml = `<img class="brand-symbol-img" data-brand-img-state="ready" src="${SAMPLE_PNG_DATA_URL}" alt="陪伴小屋图标">`;
  const symbol = {
    classList: makeClassList(["brand-symbol", "has-custom-icon"]),
    attrs: {},
    dataset: { brandRenderedSrc: SAMPLE_PNG_DATA_URL },
    get innerHTML() { return currentHtml; },
    set innerHTML(v) { innerHtmlWrites++; currentHtml = v; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener() {},
    appendChild() {},
    querySelector: sel => (sel === ".brand-symbol-edit" ? {} : null),
  };
  const railBrand = {
    id: "railBrand",
    classList: makeClassList(["rail-brand"]),
    querySelector: sel => (sel === ".brand-symbol" ? symbol : null),
  };
  const docEl = { dataset: { brandIconState: "custom" } };
  const document = {
    readyState: "complete",
    documentElement: docEl,
    body: { appendChild() {} },
    getElementById: id => (id === "railBrand" ? railBrand : null),
    querySelectorAll: () => [],
    createElement: () => ({ setAttribute() {}, innerHTML: "" }),
  };
  const win = {
    document,
    CompanionProduct: {
      unwrap: v => v,
      request: async () => ({
        custom: true,
        updated_at: "2026-12-01T00:00:00+00:00",
        mime: "image/png",
        size: 1024,
        url: "/astrbot_plugin_private_companion/brand-icon?v=same",
        data_url: SAMPLE_PNG_DATA_URL,
      }),
    },
  };
  const localStorage = {
    getItem: k => storage.get(k) ?? null,
    setItem: (k, v) => storage.set(k, v),
    removeItem: k => storage.delete(k),
  };
  vm.runInNewContext(brandJs, {
    window: win, document, localStorage, Date, Intl, Math, Number, String, Array, Object, RegExp, Set, Promise, JSON,
    setTimeout, clearTimeout,
  });
  await new Promise(resolve => setImmediate(resolve));

  assert.equal(docEl.dataset.brandIconState, "custom");
  assert.equal(innerHtmlWrites, 0, "服务端返回与缓存完全一致时不应重写 .brand-symbol DOM（零闪烁）");
});
