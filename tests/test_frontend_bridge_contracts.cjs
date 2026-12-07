/* 前端桥接契约、配置覆盖、无障碍、沙箱弹窗与静态门禁回归测试。 */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGES = path.join(ROOT, "pages");
const HOUSE = path.join(PAGES, "陪伴小屋");
const HOST_PREFIX = "/astrbot_plugin_private_companion/";

function readHouse(name) {
  return fs.readFileSync(path.join(HOUSE, name), "utf8");
}

function listSourceFiles(dir, exts) {
  const out = [];
  for (const entry of fs.readdirSync(dir, {withFileTypes: true})) {
    if (["assets", "workspace-bundles", "workspaces"].includes(entry.name)) continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...listSourceFiles(full, exts));
    else if (exts.includes(path.extname(entry.name))) out.push(full);
  }
  return out;
}

function stripJsCommentsForCallCheck(code) {
  return code
    .replace(/\/\*[\s\S]*?\*\//g, " ")
    .replace(/(^|[^:\\])\/\/[^\n]*/g, "$1");
}

test("严格桥接下 maintenance-page.js 与 config-editor.js 均发插件相对路径，0 处 404 或非法端点", async () => {
  const seen = [];
  function strictAssertRelative(endpoint) {
    assert.equal(typeof endpoint, "string");
    assert.ok(!endpoint.startsWith("/"), `Bridge rejected leading slash: ${endpoint}`);
    assert.ok(
      !endpoint.startsWith("astrbot_plugin_private_companion/"),
      `Bridge returned 404 on duplicate plugin prefix: ${endpoint}`,
    );
    seen.push(endpoint);
  }

  // 1) maintenance-page.js configPath() 与 configRequest() 应严格经 product.relative() 剥离前缀与前导斜杠
  const maintSource = readHouse("maintenance-page.js");
  const configPathMatch = maintSource.match(/function configPath\([^)]*\)\s*\{[\s\S]*?\n  \}/);
  const configReqMatch = maintSource.match(/async function configRequest\([^)]*\)\s*\{[\s\S]*?\n  \}/);
  assert.ok(configPathMatch && configReqMatch, "configPath/configRequest not found in maintenance-page.js");
  const maintSandbox = {
    encodeURIComponent,
    configEndpoint: () => `${HOST_PREFIX}targets/t-1/roles/r-1/config`,
    window: {
      CompanionProduct: {
        relative: p => {
          if (!p.startsWith(HOST_PREFIX)) throw new Error("invalid_response");
          return p.slice(HOST_PREFIX.length);
        },
        request: async (method, endpoint, payload) => {
          strictAssertRelative(endpoint);
          return {ok: true, method, endpoint, payload};
        },
      },
    },
    api: async (method, endpoint) => {
      strictAssertRelative(endpoint);
      return {ok: true, method, endpoint};
    },
  };
  vm.runInNewContext(
    `${configPathMatch[0]}\n${configReqMatch[0]}\nglobalThis.configPath = configPath;\nglobalThis.configRequest = configRequest;`,
    maintSandbox,
  );
  assert.equal(maintSandbox.configPath(), "targets/t-1/roles/r-1/config");
  const getPromptRes = await maintSandbox.configRequest("GET", "", null, {section: "system_prompts"});
  assert.equal(getPromptRes.endpoint, "targets/t-1/roles/r-1/config");
  const postPromptRes = await maintSandbox.configRequest("POST", "/system-prompts", {values: {}});
  assert.equal(postPromptRes.endpoint, "targets/t-1/roles/r-1/config/system-prompts");
  maintSandbox.window.CompanionProduct = {};
  assert.equal(maintSandbox.configPath(), "targets/t-1/roles/r-1/config");
  seen.length = 0;

  // 2) config-editor.js batchRead() 应严格经 product.relative() 剥离前缀，拒绝重复前缀 404
  const editorSource = readHouse("config-editor.js");
  const batchReadMatch = editorSource.match(/batchRead = \(\) => \{[\s\S]*?\n      \};/);
  assert.ok(batchReadMatch, "batchRead closure not found in config-editor.js");
  const runBatchCase = async (endpoint, withRelative) => {
    const batchSandbox = {
      configBus: endpoint === `${HOST_PREFIX}config`,
      endpoint,
      sectionNames: "image.output,qzone",
      product: {
        selection: () => ({target_id: "t-1", role_id: "r-1"}),
        ...(withRelative ? {
          relative: p => {
            if (!p.startsWith(HOST_PREFIX)) throw new Error("invalid_response");
            return p.slice(HOST_PREFIX.length);
          },
        } : {}),
        request: async (method, ep, query) => {
          assert.equal(method, "GET");
          strictAssertRelative(ep);
          return {
            sections: {
              "image.output": {values: {image_delivery_mode: "auto_send"}},
              qzone: {values: {life_publish_respect_sleep: true}},
            },
            query,
          };
        },
      },
    };
    vm.runInNewContext(`let batchRead = null; ${batchReadMatch[0]} globalThis.batchRead = batchRead;`, batchSandbox);
    return batchSandbox.batchRead();
  };
  const batchRoleRes = await runBatchCase(`${HOST_PREFIX}targets/t-1/roles/r-1/config`, true);
  assert.equal(batchRoleRes.sections["image.output"].values.image_delivery_mode, "auto_send");
  const batchBusRes = await runBatchCase(`${HOST_PREFIX}config`, false);
  assert.equal(batchBusRes.sections.qzone.values.life_publish_respect_sleep, true);
  assert.deepEqual(seen, ["targets/t-1/roles/r-1/config", "config"]);

  // 3) product-page.js request() 对误传前导斜杠或重复前缀做安全兜底并记录 console.warn
  const productSource = readHouse("product-page.js");
  const warnings = [];
  const bridgeGets = [];
  const documentMock = {
    readyState: "complete",
    documentElement: {dataset: {}, style: {}},
    head: {appendChild() {}},
    body: {appendChild() {}, classList: {add() {}, remove() {}, contains() { return false; }}},
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: () => ({dataset: {}, classList: {add() {}, remove() {}}, setAttribute() {}, addEventListener() {}, remove() {}}),
    addEventListener() {},
  };
  const windowMock = {
    location: {href: "http://localhost/"},
    addEventListener() {},
    dispatchEvent() {},
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
    matchMedia: () => ({matches: false}),
    AstrBotPluginPage: {
      ready: async () => ({pluginName: "astrbot_plugin_private_companion"}),
      onContext: () => () => {},
      apiGet: async endpoint => {
        strictAssertRelative(endpoint);
        bridgeGets.push(endpoint);
        if (endpoint === "page/targets") return {installation_id: "i1", operator_id: "op1", targets: []};
        if (endpoint === "page/browser-preferences") return {preferences: null};
        if (endpoint === "page/display-preferences") return {preferences: null};
        if (endpoint === "integration/manifest") return {extensions: [], providers: []};
        return {ok: true, endpoint};
      },
      apiPost: async endpoint => {
        strictAssertRelative(endpoint);
        return {ok: true, endpoint};
      },
    },
  };
  vm.runInNewContext(productSource, {
    window: windowMock,
    document: documentMock,
    URL,
    navigator: {language: "zh-CN"},
    setTimeout,
    clearTimeout,
    console: {warn: (...args) => warnings.push(args), error() {}, log() {}},
    matchMedia: () => ({matches: false}),
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  });
  await windowMock.CompanionProduct.connect(() => {});
  bridgeGets.length = 0;
  warnings.length = 0;

  await windowMock.CompanionProduct.request("GET", "/astrbot_plugin_private_companion/targets/t1/roles/r1/config/batch");
  await windowMock.CompanionProduct.request("GET", "/targets/t1/roles/r1/config/system-prompts");
  assert.deepEqual(bridgeGets, [
    "targets/t1/roles/r1/config/batch",
    "targets/t1/roles/r1/config/system-prompts",
  ]);
  assert.equal(warnings.length, 2, "product.request() must warn when normalizing non-relative paths");
});

test("全站 pages/ 零内联 onclick=，index.html 全量内容哈希且 qzone-images.css 已并入 bundle", () => {
  const files = listSourceFiles(PAGES, [".html", ".js"]);
  const inlineHandlers = [];
  for (const file of files) {
    const content = fs.readFileSync(file, "utf8");
    const lines = content.split(/\r?\n/);
    lines.forEach((line, idx) => {
      if (/<[^>]*\bonclick\s*=/i.test(line)) {
        inlineHandlers.push(`${path.relative(ROOT, file)}:${idx + 1}`);
      }
    });
  }
  assert.deepEqual(inlineHandlers, [], `发现 CSP 违规内联 onclick=: ${inlineHandlers.join(", ")}`);

  const indexHtml = readHouse("index.html");
  const assetRefs = [...indexHtml.matchAll(/(?:src|href)="([^"?#:][^"?#]*\.(?:js|css))(?:\?v=([^"]*))?"/g)];
  assert.ok(assetRefs.length >= 60, `Expected >=60 local JS/CSS refs in index.html, got ${assetRefs.length}`);
  const nonHashed = assetRefs
    .filter(([, , ver]) => !/^[0-9a-f]{12,16}$/.test(ver || ""))
    .map(([, file, ver]) => `${file}?v=${ver || ""}`);
  assert.deepEqual(nonHashed, [], `以下静态资源未使用内容哈希: ${nonHashed.join(", ")}`);

  assert.doesNotMatch(indexHtml, /qzone-images\.css/, "qzone-images.css 不应再作为独立 <link> 加载");
  const cssSources = JSON.parse(readHouse("css-sources.json"));
  assert.ok(cssSources.includes("qzone-images.css"), "qzone-images.css 应纳入 css-sources.json");
});

test("宿主管理页后台轮询随 document.visibilityState 暂停与前台立即刷新", () => {
  const hostJs = fs.readFileSync(path.join(PAGES, "宿主管理", "app.js"), "utf8");
  assert.match(hostJs, /document\.visibilityState\s*===\s*"hidden"/);
  assert.match(hostJs, /addEventListener\("visibilitychange"/);
  assert.match(hostJs, /addEventListener\("pagehide"/);
  assert.match(hostJs, /function startBackgroundPolling\(/);
  assert.match(hostJs, /function stopBackgroundPolling\(/);
});

test("全站零原生 alert/confirm/prompt，且角色档案导入无 window.location.reload()", () => {
  const files = listSourceFiles(PAGES, [".html", ".js"]);
  const violations = [];
  const nativeCall = /(?:^|[^.\w$])(?:window\.)?(?:alert|confirm|prompt)\s*\(/;
  for (const file of files) {
    const cleaned = stripJsCommentsForCallCheck(fs.readFileSync(file, "utf8"));
    const lines = cleaned.split(/\r?\n/);
    lines.forEach((line, idx) => {
      if (nativeCall.test(line)) {
        if (/["'`][^"'`]*(?:alert|confirm|prompt)\s*\(/.test(line)) return;
        if (/function\s+(?:alert|confirm|prompt)\s*\(/.test(line)) return;
        violations.push(`${path.relative(ROOT, file)}:${idx + 1}: ${line.trim().slice(0, 80)}`);
      }
    });
  }
  assert.deepEqual(violations, [], `发现原生浏览器阻塞弹窗调用: ${violations.join(" | ")}`);

  const transferJs = readHouse("role-profile-transfer.js");
  assert.doesNotMatch(transferJs, /location\.reload\s*\(/, "role-profile-transfer.js 不得使用 location.reload()");
  assert.match(transferJs, /companion:role-profile-updated/);

  const dialogJs = readHouse("confirmation-dialog.js");
  assert.match(dialogJs, /window\.CompanionAlert\s*=/);
});

test("7 层 z-index 单调阶梯、#toast Top-Layer popover 与 prefers-reduced-motion 归零 0s", () => {
  const tokensCss = readHouse("tokens.css");
  const bridgeCss = readHouse("tokens-bridge.css");
  assert.doesNotMatch(tokensCss, /:root\[data-motion\]\s*\*\{[^}]*transition-duration:\s*var\(--dur\)\s*!important/);
  assert.doesNotMatch(bridgeCss, /:root\[data-motion\]\s*\*\{[^}]*transition-duration:\s*var\(--dur\)\s*!important/);
  assert.match(tokensCss, /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[\s\S]*--dur-fast:\s*0s;[\s\S]*--dur:\s*0s;[\s\S]*transition-duration:\s*0s\s*!important/);

  const layers = [
    "--z-sticky-header",
    "--z-sticky-savebar",
    "--z-floating-pip",
    "--z-drawer",
    "--z-modal",
    "--z-popover",
    "--z-toast",
  ];
  const values = layers.map(name => {
    const match = tokensCss.match(new RegExp(`${name}\\s*:\\s*(\\d+)`));
    assert.ok(match, `tokens.css 缺少 ${name}`);
    return Number(match[1]);
  });
  for (let i = 1; i < values.length; i++) {
    assert.ok(values[i] > values[i - 1], `z-index 阶梯未严格递增: ${layers[i - 1]}=${values[i - 1]}, ${layers[i]}=${values[i]}`);
  }

  const indexHtml = readHouse("index.html");
  assert.match(indexHtml, /<div id="toast"[^>]*popover="manual"/);
  const stylesCss = readHouse("styles.css");
  assert.match(stylesCss, /#toast:popover-open\{/);
  const appJs = readHouse("app.js");
  assert.match(appJs, /showPopover\s*\(\)/);
});

test("外观页开关为语义化 <button type=\"button\" role=\"switch\"> 并支持键盘切换", () => {
  const appearanceJs = readHouse("appearance-page.js");
  assert.doesNotMatch(appearanceJs, /<label[^>]*class="ap-switch-row"/, "不应再使用 label 包裹 span[role=switch]");
  assert.match(appearanceJs, /<button type="button" class="ap-switch[^\n>]*" role="switch"/);
  const switchMatches = [...appearanceJs.matchAll(/<button type="button" class="ap-switch[^\n>]*" role="switch"/g)];
  assert.ok(switchMatches.length >= 4, `外观页至少 4 个开关应为语义化 button[role=switch]，实际 ${switchMatches.length}`);
});

test("Laya 控制中心保存锁覆盖 loadAll 重载，且作用域签名区分同类不同群/角色", () => {
  const layaJs = readHouse("laya-control-center.js");
  assert.match(layaJs, /function computeScopeSignature\(/);
  assert.match(layaJs, /target_id/);
  assert.match(layaJs, /group_id/);
  const saveBlock = layaJs.match(/async function saveChangesMap[\s\S]*?\n  \}/);
  assert.ok(saveBlock, "saveChangesMap not found");
  const loadIdx = saveBlock[0].indexOf("await loadAll(");
  const finallyIdx = saveBlock[0].indexOf("finally");
  assert.ok(loadIdx > 0 && finallyIdx > loadIdx, "state.busy 必须延至 await loadAll() 之后的 finally 释放");
});

test("product-page.js 与 embedded-bridge.js 的 sessionNonce 握手与过时帧拒收 + theme-color 同步", async () => {
  const productSource = readHouse("product-page.js");
  const bridgeSource = readHouse("embedded-bridge.js");

  const metaTags = {
    "theme-color": {content: "#eef3ec", setAttribute(k, v) { if (k === "content") this.content = v; }},
    "color-scheme": {content: "light", setAttribute(k, v) { if (k === "content") this.content = v; }},
  };
  let messageHandler = null;
  const apiCalls = [];
  const frameMessages = [];
  const frameOwner = {
    isConnected: true,
    style: {},
    srcdoc: "",
    parentElement: {
      dataset: {workspace: "host", workspaceTab: ""},
      setAttribute() {},
      querySelector: () => null,
    },
    contentWindow: {postMessage: msg => frameMessages.push(msg)},
  };
  const documentMock = {
    readyState: "complete",
    documentElement: {dataset: {}, style: {}},
    head: {appendChild() {}},
    body: {appendChild() {}, classList: {add() {}, remove() {}, contains() { return false; }}},
    querySelector: sel => {
      const m = sel.match(/^meta\[name="([^"]+)"\]$/);
      return m ? metaTags[m[1]] || null : null;
    },
    querySelectorAll: sel => (sel === ".product-workspace-frame" ? [frameOwner] : []),
    getElementById: () => null,
    createElement: () => ({dataset: {}, classList: {add() {}, remove() {}}, setAttribute() {}, addEventListener() {}, remove() {}}),
    addEventListener() {},
  };
  const windowMock = {
    location: {href: "http://localhost/"},
    addEventListener(type, fn) { if (type === "message") messageHandler = fn; },
    dispatchEvent() {},
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
    matchMedia: () => ({matches: false}),
    CompanionWorkspaceBundle: {host: "<p>host</p>"},
    AstrBotPluginPage: {
      ready: async () => ({pluginName: "astrbot_plugin_private_companion"}),
      onContext: () => () => {},
      apiGet: async endpoint => {
        apiCalls.push(endpoint);
        if (endpoint === "page/targets") return {installation_id: "i1", operator_id: "op1", targets: []};
        if (endpoint === "page/browser-preferences") return {preferences: null};
        if (endpoint === "page/display-preferences") return {preferences: null};
        if (endpoint === "integration/manifest") return {extensions: [], providers: []};
        return {ok: true};
      },
      apiPost: async () => ({ok: true}),
    },
  };
  vm.runInNewContext(productSource, {
    window: windowMock,
    document: documentMock,
    URL,
    crypto: globalThis.crypto,
    navigator: {language: "zh-CN"},
    setTimeout,
    clearTimeout,
    console: {warn() {}, error() {}, log() {}},
    matchMedia: () => ({matches: false}),
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  });
  await windowMock.CompanionProduct.connect(() => {});

  // 1) theme-color & color-scheme 动态同步
  windowMock.CompanionProduct.setTheme("night");
  assert.equal(metaTags["theme-color"].content, "#15171f");
  assert.equal(metaTags["color-scheme"].content, "dark");
  windowMock.CompanionProduct.setTheme("courtyard");
  assert.equal(metaTags["theme-color"].content, "#eef3ec");
  assert.equal(metaTags["color-scheme"].content, "light");

  // 2) sessionNonce 握手与过时帧拦截
  windowMock.CompanionProduct.mountWorkspace();
  apiCalls.length = 0;
  await messageHandler({source: frameOwner.contentWindow, data: {channel: "companion-workspace", kind: "ready"}});
  const ctxMsg = frameMessages.find(m => m.kind === "context");
  assert.ok(ctxMsg && typeof ctxMsg.sessionNonce === "string" && ctxMsg.sessionNonce.length >= 12);

  await messageHandler({
    source: frameOwner.contentWindow,
    data: {channel: "companion-workspace", sessionNonce: "stale-nonce-from-old-frame", kind: "request", requestId: "r-stale", method: "GET", path: "host/status"},
  });
  assert.equal(apiCalls.length, 0, "错误 sessionNonce 的请求不应被桥接执行");

  await messageHandler({
    source: frameOwner.contentWindow,
    data: {channel: "companion-workspace", sessionNonce: ctxMsg.sessionNonce, kind: "request", requestId: "r-ok", method: "GET", path: "host/status"},
  });
  assert.deepEqual(apiCalls, ["host/status"]);
  assert.equal(frameMessages.at(-1).sessionNonce, ctxMsg.sessionNonce);

  apiCalls.length = 0;
  await messageHandler({
    source: frameOwner.contentWindow,
    data: {channel: "companion-workspace", kind: "request", requestId: "r-missing", method: "GET", path: "host/status"},
  });
  assert.equal(apiCalls.length, 0, "握手确认后缺失 sessionNonce 的请求应被拒收");

  // 3) embedded-bridge.js 子帧侧正确回传 sessionNonce 并忽略不匹配 nonce 的父消息
  const childOutbound = [];
  let childOnMessage = null;
  const parentMock = {postMessage: msg => childOutbound.push(msg)};
  const childDoc = {
    documentElement: {dataset: {}},
    body: {},
    addEventListener() {},
    dispatchEvent() {},
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  const childWin = {
    addEventListener(type, fn) { if (type === "message") childOnMessage = fn; },
    matchMedia: () => ({matches: false}),
  };
  vm.runInNewContext(bridgeSource, {
    window: childWin,
    parent: parentMock,
    document: childDoc,
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
    setTimeout,
    clearTimeout,
    crypto: globalThis.crypto,
  });
  assert.equal(childOutbound[0].kind, "ready");
  childOnMessage({
    source: parentMock,
    data: {channel: "companion-workspace", kind: "context", sessionNonce: "nonce-xyz-123", context: {pageName: "host"}},
  });
  assert.equal(childWin.AstrBotPluginPage.getSessionNonce(), "nonce-xyz-123");
  const reqPromise = childWin.AstrBotPluginPage.apiGet("host/status");
  const reqOut = childOutbound.at(-1);
  assert.equal(reqOut.sessionNonce, "nonce-xyz-123");
  childOnMessage({
    source: parentMock,
    data: {channel: "companion-workspace", sessionNonce: "wrong-nonce", kind: "response", requestId: reqOut.requestId, ok: true, data: {spoofed: true}},
  });
  childOnMessage({
    source: parentMock,
    data: {channel: "companion-workspace", sessionNonce: "nonce-xyz-123", kind: "response", requestId: reqOut.requestId, ok: true, data: {real: true}},
  });
  assert.deepEqual(await reqPromise, {real: true});
});

test("非提交按钮补齐 type 属性、self-page.css 标签列与主题令牌 rgba 正则准确去重", () => {
  const files = listSourceFiles(HOUSE, [".html", ".js"]);
  const missing = [];
  const pat = /<button\b(?![^>]*\btype=)[^>]*>/g;
  for (const file of files) {
    const text = fs.readFileSync(file, "utf8");
    const lines = text.split(/\r?\n/);
    lines.forEach((line, idx) => {
      for (const m of line.matchAll(pat)) {
        if (m[0].includes("${typed}")) continue;
        missing.push(`${path.relative(ROOT, file)}:${idx + 1}: ${m[0].slice(0, 80)}`);
      }
    });
  }
  assert.deepEqual(missing, [], `存在缺少 type 属性的 <button>: ${missing.join(" | ")}`);

  const selfCss = readHouse("self-page.css");
  assert.match(selfCss, /minmax\(12em,\s*1fr\)/, "self-page.css 须保持 minmax(12em, 1fr) 防止标签列被压窄");

  const themeAuditPy = fs.readFileSync(path.join(ROOT, "tools", "audit_theme_tokens.py"), "utf8");
  assert.match(themeAuditPy, /FUNC_COLOR\s*=\s*re\.compile\(r"\\b\(\?:rgba\?\|hsla\?\|oklch/, "FUNC_COLOR 须匹配完整色值函数而非裸前缀");
});
