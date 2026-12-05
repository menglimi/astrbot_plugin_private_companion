/* CompanionPanelKit 轻量前端底座与零构建原生按需懒加载单测。
 *
 * 覆盖：
 *   1. createMountGuard：挂载令牌、AbortSignal、事件监听/定时器/观察器自动回收、断连判定与联动请求取消；
 *   2. createLatestRequestGuard：AbortController + 单调 reqSeq 彻底消灭快切异步竞态错位覆写；
 *   3. createFocusReturn / focusFirst / trapFocus / normalizeRelativePath：统一无障碍焦点回退与桥路径规范化；
 *   4. performance-gate.js + CompanionPanelKit.assets：首屏跳过非首屏重型 data-lazy-group 脚本，按需串行加载、
 *      并发去重、预加载、asset_token 过期自动续签重试与失败后可重试恢复；
 *   5. 零构建红线与 index.html 强缓存 12 位 SHA-256 哈希契约守卫。
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const KIT_SRC = fs.readFileSync(path.join(PAGE, "companion-panel-kit.js"), "utf8");
const GATE_SRC = fs.readFileSync(path.join(PAGE, "performance-gate.js"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(PAGE, "index.html"), "utf8");
const BUILD_MANIFEST = JSON.parse(fs.readFileSync(path.join(PAGE, "page-build.json"), "utf8"));

function loadKit(extraGlobals = {}) {
  const appended = [];
  const dispatched = [];
  const head = {
    appendChild(node) {
      appended.push(node);
      if (typeof extraGlobals.onAppend === "function") extraGlobals.onAppend(node);
      return node;
    },
  };
  const document = extraGlobals.document || {
    head,
    activeElement: null,
    body: { focus() {} },
    createElement(tag) {
      const attrs = {};
      return {
        tagName: String(tag).toUpperCase(),
        attrs,
        setAttribute(k, v) { attrs[k] = String(v); },
        getAttribute(k) { return attrs[k] ?? null; },
        remove() { this.removed = true; },
      };
    },
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  const window = {
    document,
    location: { href: "http://localhost/api/plugin/page/content/astrbot_plugin_private_companion/cottage/" },
    AbortController: globalThis.AbortController,
    CustomEvent: class { constructor(type, init = {}) { this.type = type; this.detail = init.detail; } },
    dispatchEvent(event) { dispatched.push(event); },
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    ...(extraGlobals.window || {}),
  };
  const ctx = vm.createContext({
    window,
    document,
    URL,
    URLSearchParams,
    AbortController: globalThis.AbortController,
    Promise,
    Map,
    Set,
    Array,
    Object,
    String,
    Number,
    Boolean,
    Error,
    TypeError,
    Date,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
  });
  vm.runInContext(KIT_SRC, ctx, { filename: "companion-panel-kit.js" });
  return { kit: ctx.window.CompanionPanelKit, window: ctx.window, document, appended, dispatched };
}

test("createMountGuard 自动托管监听、定时器、观察器与子请求守卫，卸载后零泄漏", () => {
  const { kit } = loadKit();
  const root = { isConnected: true };
  const guard = kit.createMountGuard(root);
  assert.equal(guard.isActive(), true);
  assert.equal(guard.signal.aborted, false);

  let clicks = 0;
  let removed = 0;
  let disconnected = 0;
  let tracked = 0;
  let timerFired = 0;

  const target = {
    listeners: new Map(),
    addEventListener(type, fn, opts) {
      this.listeners.set(type, { fn, opts });
      opts?.signal?.addEventListener?.("abort", () => { removed += 1; this.listeners.delete(type); });
    },
    removeEventListener(type) { removed += 1; this.listeners.delete(type); },
    fire(type) { this.listeners.get(type)?.fn({ type }); },
  };

  guard.on(target, "click", () => { clicks += 1; });
  target.fire("click");
  assert.equal(clicks, 1);

  guard.observe({ disconnect() { disconnected += 1; } });
  guard.track(() => { tracked += 1; });
  guard.timeout(() => { timerFired += 1; }, 5000);
  const reqGuard = guard.createRequestGuard();
  const ticket = reqGuard.begin("list");
  assert.equal(ticket.signal.aborted, false);

  // DOM 断连后立即视为失活
  root.isConnected = false;
  assert.equal(guard.isActive(), false);
  target.fire("click");
  assert.equal(clicks, 1, "节点断连后回调不得再执行");

  // dispose() 幂等回收全部资源
  guard.dispose();
  guard.dispose();
  assert.equal(guard.signal.aborted, true);
  assert.equal(removed, 1);
  assert.equal(disconnected, 1);
  assert.equal(tracked, 1);
  assert.equal(ticket.signal.aborted, true);
  assert.equal(timerFired, 0);
});

test("createLatestRequestGuard 在慢 A 后快 B 切换时自动中止 A 并拒绝旧响应覆写", async () => {
  const { kit } = loadKit();
  const guard = kit.createLatestRequestGuard();
  let resolveA;
  let signalA;

  const promiseA = guard.run("detail", ({ signal }) => {
    signalA = signal;
    return new Promise(resolve => { resolveA = resolve; });
  });

  const resultB = await guard.run("detail", async ({ signal, isLatest }) => {
    assert.equal(signal.aborted, false);
    assert.equal(isLatest(), true);
    return "payload-B";
  });
  assert.equal(resultB.stale, false);
  assert.equal(resultB.value, "payload-B");
  assert.equal(signalA.aborted, true, "后发请求必须自动中止前序在飞请求");

  // 慢请求 A 最终返回，必须标记为 stale 且不提供有效值
  resolveA("payload-A");
  const resultA = await promiseA;
  assert.equal(resultA.stale, true);
  assert.equal(resultA.value, undefined);

  // 不同通道互不干扰
  const [r1, r2] = await Promise.all([
    guard.run("left", async () => "L"),
    guard.run("right", async () => "R"),
  ]);
  assert.equal(r1.value, "L");
  assert.equal(r2.value, "R");

  // 真实业务异常（非 abort）原样抛出
  await assert.rejects(
    guard.run("err", async () => { throw new Error("server_500"); }),
    /server_500/,
  );
});

test("createFocusReturn / focusFirst / trapFocus / normalizeRelativePath 契约完整", () => {
  let focused = null;
  const trigger = { isConnected: true, focus() { focused = "trigger"; } };
  const fallback = { isConnected: true, hasAttribute: () => true, focus() { focused = "fallback"; } };
  const firstBtn = { isConnected: true, focus() { focused = "first"; } };
  const lastBtn = { isConnected: true, focus() { focused = "last"; } };

  const doc = {
    activeElement: trigger,
    body: { focus() { focused = "body"; } },
    querySelector: sel => sel === "#shellPanel" ? fallback : null,
  };
  const { kit } = loadKit({ document: doc });

  // 触发元素仍在文档时准确归位
  const ret1 = kit.createFocusReturn();
  assert.equal(ret1.restore(), true);
  assert.equal(focused, "trigger");

  // 触发元素已卸载时安全回退到 fallback
  trigger.isConnected = false;
  focused = null;
  const ret2 = kit.createFocusReturn(trigger, { fallback: "#shellPanel" });
  assert.equal(ret2.restore(), true);
  assert.equal(focused, "fallback");

  // focusFirst 聚焦容器内首个可用控件
  const dialog = {
    isConnected: true,
    listeners: {},
    querySelectorAll: () => [firstBtn, lastBtn],
    contains: node => node === firstBtn || node === lastBtn,
    addEventListener(type, fn) { this.listeners[type] = fn; },
    removeEventListener(type) { delete this.listeners[type]; },
  };
  assert.equal(kit.focusFirst(dialog), true);
  assert.equal(focused, "first");

  // trapFocus 拦截 Tab 环回与 Escape
  let escaped = 0;
  const untrap = kit.trapFocus(dialog, { onEscape: () => { escaped += 1; } });
  doc.activeElement = lastBtn;
  let prevented = false;
  dialog.listeners.keydown({ key: "Tab", shiftKey: false, preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(focused, "first");

  dialog.listeners.keydown({ key: "Escape", preventDefault() {} });
  assert.equal(escaped, 1);
  untrap();

  // normalizeRelativePath 自动剥离插件前缀与前导斜杠
  assert.equal(kit.normalizeRelativePath("/astrbot_plugin_private_companion/targets/t1/config"), "targets/t1/config");
  assert.equal(kit.normalizeRelativePath("///targets/t1/config"), "targets/t1/config");
  assert.equal(kit.normalizeRelativePath("soul/profile"), "soul/profile");
});

test("CompanionPanelKit.assets 支持串行按需加载、并发去重、预加载与 asset_token 自动续签重试", async () => {
  const loadOrder = [];
  let failOnceForToken = true;
  const { kit, appended, dispatched } = loadKit({
    onAppend(node) {
      if (node.tagName !== "SCRIPT") return;
      loadOrder.push(node.src);
      queueMicrotask(() => {
        if (failOnceForToken && node.src.includes("asset_token=expired")) {
          failOnceForToken = false;
          node.onerror?.();
          return;
        }
        node.onload?.();
      });
    },
  });

  kit.assets.registerLazyGroup("models", [
    { src: "http://localhost/pricing-workbench.js?v=111111111111&asset_token=expired", key: "pricing-workbench.js" },
    { src: "http://localhost/models-page.js?v=222222222222&asset_token=fresh", key: "models-page.js" },
  ]);

  assert.equal(kit.assets.isGroupLoaded("models"), false);
  assert.equal(kit.assets.preloadLazyGroup("models"), 2);
  assert.equal(kit.assets.preloadLazyGroup("models"), 0, "重复预加载应去重");
  assert.equal(appended.filter(n => n.tagName === "LINK" && n.rel === "preload").length, 2);

  let refreshedCount = 0;
  const refreshUrl = async src => {
    refreshedCount += 1;
    return src.replace("asset_token=expired", "asset_token=renewed");
  };

  // 并发触发两次加载应复用同一 Promise
  const [res1, res2] = await Promise.all([
    kit.assets.ensureLazyGroup("models", { refreshUrl }),
    kit.assets.ensureLazyGroup("models", { refreshUrl }),
  ]);
  assert.equal(res1.loaded, true);
  assert.equal(res2.loaded, true);
  assert.equal(refreshedCount, 1, "过期 asset_token 应仅续签一次");
  assert.deepEqual(loadOrder, [
    "http://localhost/pricing-workbench.js?v=111111111111&asset_token=expired",
    "http://localhost/pricing-workbench.js?v=111111111111&asset_token=renewed",
    "http://localhost/models-page.js?v=222222222222&asset_token=fresh",
  ]);
  assert.equal(kit.assets.isGroupLoaded("models"), true);
  assert.equal(dispatched.some(e => e.type === "companion:lazy-group-ready" && e.detail.group === "models"), true);

  // 已加载组再次请求直接命中缓存不重复插入 script
  const beforeCount = loadOrder.length;
  const cached = await kit.assets.ensureLazyGroup("models");
  assert.equal(cached.cached, true);
  assert.equal(loadOrder.length, beforeCount);
});

test("performance-gate.js 首屏跳过 data-lazy-group 重型脚本并完整登记至 __companionLazyScripts", async () => {
  const inserted = [];
  const mkNode = (tag, attrs) => ({
    nodeType: 1,
    tagName: tag,
    src: attrs.src || "",
    getAttribute: k => attrs[k] ?? null,
    addEventListener() {},
    cloneNode() { return mkNode(tag, attrs); },
  });
  const templateNodes = [
    mkNode("SCRIPT", { src: "http://localhost/app.js?v=111111111111" }),
    mkNode("SCRIPT", { src: "http://localhost/models-page.js?v=222222222222&asset_token=tok1", "data-lazy-group": "models", "data-lazy-key": "models-page.js" }),
    mkNode("SCRIPT", { src: "http://localhost/maintenance-page.js?v=333333333333&asset_token=tok1", "data-lazy-group": "maintenance", "data-lazy-key": "maintenance-page.js" }),
    mkNode("SCRIPT", { src: "http://localhost/module-ready.js?v=444444444444" }),
  ];
  const head = {
    insertBefore(node) { inserted.push(node); },
    appendChild(node) { inserted.push(node); },
  };
  const template = {
    parentNode: head,
    content: { childNodes: templateNodes },
  };
  const document = {
    documentElement: { dataset: {}, removeAttribute() {} },
    head,
    body: { replaceChildren() {} },
    getElementById: id => id === "companion-full-assets" ? template : null,
  };
  const window = {
    document,
    AstrBotPluginPage: {
      ready: async () => ({}),
      apiGet: async () => ({ status: "ok", data: { enabled: false } }),
    },
  };
  vm.runInNewContext(GATE_SRC, {
    window, document, Promise, Array, Object, String, Error,
    setTimeout: cb => { cb(); return 1; },
    clearTimeout() {},
  });
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));

  const bootSrcs = inserted.map(n => n.src);
  assert.deepEqual(bootSrcs, [
    "http://localhost/app.js?v=111111111111",
    "http://localhost/module-ready.js?v=444444444444",
  ], "首屏只激活核心脚本，非首屏 data-lazy-group 脚本不得阻塞首屏");
  assert.equal(window.__companionLazyScripts.models.length, 1);
  assert.equal(window.__companionLazyScripts.models[0].src, "http://localhost/models-page.js?v=222222222222&asset_token=tok1");
  assert.equal(window.__companionLazyScripts.maintenance.length, 1);
});

test("index.html 零构建合规、延迟重型模块 >= 1MB 且全部 ?v= 强缓存哈希与 page-build.json 对齐", () => {
  // 1) 严禁引入任何前端构建工具链配置
  for (const banned of ["package.json", "vite.config.js", "vite.config.ts", "webpack.config.js", "esbuild.config.js"]) {
    assert.equal(fs.existsSync(path.join(ROOT, banned)), false, `不得引入构建工具配置 ${banned}`);
  }

  // 2) companion-panel-kit.js 排在 app.js 之前且带 12 位哈希
  const kitIdx = INDEX_HTML.indexOf('src="companion-panel-kit.js?v=');
  const appIdx = INDEX_HTML.indexOf('src="app.js?v=');
  assert.ok(kitIdx > 0 && appIdx > kitIdx, "companion-panel-kit.js 必须在 app.js 之前加载");

  // 3) 校验所有 data-lazy-group 脚本都携带 12 位内容哈希且合计释放首屏 >= 1,000 KB
  const lazyScripts = [...INDEX_HTML.matchAll(/<script[^>]*src="([^"?]+\.js)\?v=([0-9a-f]{12})"[^>]*data-lazy-group="([^"]+)"[^>]*>/g)];
  assert.ok(lazyScripts.length >= 10, `应至少标记 10 个非首屏懒加载脚本，实测 ${lazyScripts.length}`);
  let deferredBytes = 0;
  for (const [, file, hash] of lazyScripts) {
    assert.ok(BUILD_MANIFEST.files[file], `page-build.json 缺少 ${file}`);
    assert.equal(hash, BUILD_MANIFEST.files[file].slice(0, 12), `${file} 强缓存哈希未同步`);
    deferredBytes += fs.statSync(path.join(PAGE, file)).size;
  }
  assert.ok(deferredBytes >= 1000 * 1024, `首屏延后脚本总体积应 >= 1000 KiB，实测 ${(deferredBytes / 1024).toFixed(1)} KiB`);
});
