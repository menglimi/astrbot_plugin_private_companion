/* CEP v2 Generic Capability Slots & Service Grants UI Regression Suite.
 *
 * Covers:
 *   1. Zero third-party plugin-name hardcoding, bundle sync, token & concentric radius hygiene;
 *   2. Zero-footprint empty & 404 degradation (0px height, 0 DOM nodes, 0 console errors);
 *   3. Option A dynamic 7th 「语音理解」 tab appearing & vanishing cleanly;
 *   4. Primary card + secondary compact strip rendering, settings save without focus loss,
 *      optimistic revision conflict recovery, confirmed actions with inline alertdialog & refresh;
 *   5. Live bi-directional ServiceGrants sync between capability cards and #cepAuthorizationWorkspace
 *      (including backend display_name rendering);
 *   6. Real Chromium concentric radii, WCAG AA >= 4.5:1 contrast across all 6 themes,
 *      reduced-motion / data-motion="off", and 390x844 mobile 0px overflow & touch targets.
 *
 * Uses ONLY neutral example panel IDs (example.web_reader / example.voice_stt / example.action_tool).
 */
"use strict";

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const {GENERATED_BUNDLES} = require("./page-styles.cjs");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");

const SLOTS_JS = readPage("cep-capability-slots.js");
const SLOTS_CSS = readPage("cep-capability-slots.css");
const AUTH_JS = readPage("cep-authorization.js");
const UND_JS = readPage("understanding-page.js");
const MODELS_JS = readPage("models-page.js");
const INDEX_HTML = readPage("index.html");
const CSS_SOURCES = JSON.parse(readPage("css-sources.json"));
const PAGE_BUILD = JSON.parse(readPage("page-build.json"));

const SAMPLE_SERVICES = [
  {
    service_type: "web.fetch_article",
    provider_id: "example.web_reader",
    plugin_id: "example_web_reader_plugin",
    display_name: "示例网页正文引擎",
    priority: 60,
    enabled: true,
    active: true,
    metadata: { markdown: true },
  },
  {
    service_type: "audio.transcribe",
    provider_id: "example.voice_stt",
    plugin_id: "example_voice_stt_plugin",
    display_name: "示例语音听觉引擎",
    priority: 60,
    enabled: true,
    active: true,
    metadata: { cache: true },
  },
];

const SAMPLE_PANELS = [
  {
    panel_id: "example.web_reader.main",
    plugin_id: "example_web_reader_plugin",
    slot: "understanding.web",
    secondary_slots: ["models.search"],
    title: "示例网页正文引擎",
    subtitle: "多层正文提取 · 缓存分页 · 公开链接读取",
    icon: "globe",
    priority: 60,
    state: "ready",
    state_label: "已就绪",
    summary: "直抓与缓存就绪，正文预算 6000 字",
    version: "v1.2.0",
    metrics: [
      { label: "抓取通道", value: "直抓 + 备选", detail: "公开链接匿名访问", tone: "ok" },
      { label: "正文缓存", value: "12 / 128 篇", detail: "TTL 600 秒", tone: "neutral" },
      { label: "正文预算", value: "6,000 字", detail: "上限 24,000 字", tone: "neutral" },
      { label: "重复工具治理", value: "已隐藏", detail: "避免重复抓页工具", tone: "ok" },
    ],
    badges: [
      { label: "仅公开 HTTP(S)", tone: "ok" },
      { label: "内网拦截已开启", tone: "ok" },
    ],
    warnings: ["示例告警：当前未配置备用抓取通道，遇到强验证站点将直接返回受限提示。"],
    schema: [
      { key: "enabled", type: "bool", label: "启用正文增强", description: "开启后优先提取干净正文" },
      { key: "timeout_sec", type: "int", label: "抓取超时", min: 5, max: 60, unit: "秒" },
      { key: "ratio", type: "float", label: "采样系数", min: 0.1, max: 1.0, step: 0.1 },
      {
        key: "mode",
        type: "select",
        label: "提取模式",
        options: [
          { value: "markdown", label: "Markdown 精排" },
          { value: "plain", label: "纯文本摘录" },
        ],
      },
      { key: "sandbox_note", type: "text_readonly", label: "只读安全策略" },
      { key: "api_key", type: "text_readonly", label: "不应渲染的密钥字段" },
      { key: "secret_token", type: "bool", label: "不应渲染的令牌字段" },
      { key: "unsafe_type", type: "password", label: "不应渲染的未知类型" },
    ],
    values: {
      enabled: true,
      timeout_sec: 15,
      ratio: 0.5,
      mode: "markdown",
      sandbox_note: "严禁暴露敏感凭据",
      api_key: "SHOULD_NEVER_RENDER",
    },
    revision: "rev-web-1",
    actions: [
      { id: "clear_cache", label: "清空正文缓存", icon: "trash-2", tone: "neutral" },
    ],
    service_types: ["web.fetch_article"],
    services: [SAMPLE_SERVICES[0]],
    config_route: "/#/extension/plugins",
  },
  {
    panel_id: "example.voice_stt.main",
    plugin_id: "example_voice_stt_plugin",
    slot: "understanding.voice",
    secondary_slots: ["models.voice"],
    title: "示例语音听觉引擎",
    subtitle: "多通道语音转写 · 声学分析与缓存",
    icon: "ear",
    priority: 60,
    state: "ready",
    state_label: "主备就绪",
    summary: "主备双通道在线 · 缓存已启用",
    version: "v2.0.1",
    metrics: [
      { label: "识别通道", value: "主 + 备", detail: "自动故障转移", tone: "ok" },
      { label: "转写缓存", value: "24 条", detail: "TTL 24h", tone: "neutral" },
    ],
    badges: [{ label: "内网保护已开启", tone: "ok" }],
    warnings: [],
    schema: [
      { key: "enable_voice", type: "bool", label: "启用语音听觉" },
      {
        key: "output_mode",
        type: "select",
        label: "输出模式",
        options: [
          { value: "rich", label: "声学分析" },
          { value: "simple", label: "纯原话" },
        ],
      },
    ],
    values: { enable_voice: true, output_mode: "rich" },
    revision: "rev-voice-1",
    actions: [
      { id: "probe_endpoints", label: "检查通道状态", icon: "activity", tone: "neutral" },
    ],
    service_types: ["audio.transcribe"],
    services: [SAMPLE_SERVICES[1]],
    config_route: "/#/extension/plugins",
  },
  {
    panel_id: "example.action_tool.main",
    plugin_id: "example_action_tool_plugin",
    slot: "action.capabilities",
    secondary_slots: [],
    title: "示例外部行动工具",
    subtitle: "会话治理 · 安全沙箱运行状态",
    icon: "compass",
    priority: 60,
    state: "degraded",
    state_label: "等待体检",
    summary: "活跃会话 2 / 4 · 沙箱安全边界已锁定",
    version: "v0.9.0",
    metrics: [
      { label: "活跃会话", value: "2 / 4", detail: "空闲自动回收", tone: "neutral" },
      { label: "沙箱上限", value: "32 MB", detail: "仅受控目录", tone: "ok" },
    ],
    badges: [
      { label: "仅管理员: 已开启", tone: "ok" },
      { label: "高危脚本: 已关闭", tone: "ok" },
    ],
    warnings: [],
    schema: [
      { key: "max_sessions", type: "int", label: "最大并发会话", min: 1, max: 10 },
    ],
    values: { max_sessions: 4 },
    revision: "rev-act-1",
    actions: [
      { id: "probe_status", label: "立即体检环境", icon: "refresh-cw", tone: "neutral" },
      {
        id: "release_all",
        label: "释放全部会话",
        icon: "power",
        tone: "warn",
        confirm: "将关闭全部受管会话（不影响手动窗口），确认继续？",
      },
    ],
    service_types: [],
    services: [],
    config_route: "/#/extension/plugins",
  },
];

test("零第三方插件名硬编码、bundle 同步与令牌/圆角静态卫生门禁", () => {
  const hardcodedPluginIdRe = /\bastrbot_plugin_[a-z0-9_]+\b/i;
  for (const [name, content] of [
    ["cep-capability-slots.js", SLOTS_JS],
    ["cep-capability-slots.css", SLOTS_CSS],
    ["cep-authorization.js", AUTH_JS],
  ]) {
    assert.equal(hardcodedPluginIdRe.test(content), false, `${name} 不得包含任何硬编码插件 ID`);
  }

  // Zero hardcoded colors & zero backdrop-filter in cep-capability-slots.css
  const cleanCss = stripComments(SLOTS_CSS);
  assert.doesNotMatch(cleanCss, /#[0-9a-fA-F]{3,8}\b/, "cep-capability-slots.css 不得硬编码十六进制颜色");
  assert.doesNotMatch(cleanCss, /\b(?:rgba?|hsla?)\(/, "cep-capability-slots.css 不得硬编码 rgb/hsl 颜色");
  assert.doesNotMatch(cleanCss, /backdrop-filter\s*:/i, "cep-capability-slots.css 禁止使用 backdrop-filter");
  assert.doesNotMatch(
    cleanCss,
    /repeat\(\s*auto-(?:fit|fill)\s*,\s*minmax\(\s*\d+(?:\.\d+)?px\s*,/,
    "auto-fit 网格必须使用 min(..., 100%) 防窄屏溢出",
  );

  // Strict 5-tier concentric border-radius tokens present
  for (const token of ["--r-lg", "--r-md", "--r-sm", "--r-xs", "--r-2xs"]) {
    assert.ok(cleanCss.includes(`var(${token})`), `cep-capability-slots.css 应使用同心圆角令牌 ${token}`);
  }

  // Registration & build manifest consistency
  assert.ok(CSS_SOURCES.includes("cep-capability-slots.css"), "css-sources.json 应包含 cep-capability-slots.css");
  const scripts = [...INDEX_HTML.matchAll(/<script[^>]*\ssrc="([^"?]+)[^"]*"/g)].map(m => m[1]);
  const searchIdx = scripts.indexOf("search-engine.js");
  const appIdx = scripts.indexOf("app.js");
  const slotsIdx = scripts.indexOf("cep-capability-slots.js");
  const readyIdx = scripts.indexOf("module-ready.js");
  assert.ok(slotsIdx > searchIdx, "cep-capability-slots.js 必须在 search-engine.js 之后加载");
  assert.ok(slotsIdx > appIdx, "cep-capability-slots.js 必须在 app.js 之后加载");
  assert.ok(slotsIdx < readyIdx, "cep-capability-slots.js 必须在 module-ready.js 之前加载");

  const expectedHash = PAGE_BUILD.files["cep-capability-slots.js"];
  assert.ok(expectedHash, "page-build.json 缺少 cep-capability-slots.js 摘要");
  assert.match(INDEX_HTML, new RegExp(`cep-capability-slots\\.js\\?v=${expectedHash.slice(0, 12)}`));
  const actualNormalized = (SLOTS_JS.replace(/\r\n/g, "\n").replace(/\r/g, "\n").replace(/\n+$/, "") + "\n");
  assert.equal(crypto.createHash("sha256").update(actualNormalized, "utf8").digest("hex"), expectedHash);
});

test("动态搜索注册与敏感字段前端纵深防御（Node VM）", async () => {
  const registered = new Map();
  const win = {
    CompanionSearchRegistry: {
      register(id, fn) { registered.set(id, fn); },
    },
    addEventListener() {},
    dispatchEvent() {},
  };
  vm.runInNewContext(SLOTS_JS, { window: win, Event: class { constructor(t) { this.type = t; } }, CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o?.detail; } } });
  const mod = win.CompanionCepCapabilitySlots;
  assert.ok(mod, "CompanionCepCapabilitySlots 未挂载");
  assert.equal(mod.searchEntries().length, 0, "未加载任何面板时冷启动搜索项应为空");

  await mod.refresh({
    api: async () => ({ ok: true, panels: structuredClone(SAMPLE_PANELS), services: structuredClone(SAMPLE_SERVICES) }),
  });
  const liveEntries = registered.get("module.cepCapabilitySlots")();
  assert.ok(liveEntries.some(e => e.label === "示例网页正文引擎" && e.location.understandingTab === "web"));
  assert.ok(liveEntries.some(e => e.label === "示例语音听觉引擎" && e.location.understandingTab === "voice"));
  assert.ok(liveEntries.some(e => e.label === "抓取超时" && e.location.selector === '[data-cep-setting="example.web_reader.main:timeout_sec"]'));
  assert.equal(liveEntries.some(e => /api_key|secret_token|unsafe_type/i.test(e.field)), false, "敏感键与非法类型绝不可进入搜索索引");

  // Refresh to empty clears search entries
  await mod.refresh({
    api: async () => ({ ok: true, panels: [], services: [] }),
  });
  assert.equal(mod.searchEntries().length, 0, "面板清空后搜索索引应随之归零");
});

let chromium;
try { ({ chromium } = require("playwright")); }
catch (err) { if (err.code !== "MODULE_NOT_FOUND") throw err; }

function parseCssColor(raw) {
  const m = String(raw || "").match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
  if (!m) return null;
  return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
}

function blendOver(fg, bg) {
  const a = fg[3];
  return [
    fg[0] * a + bg[0] * (1 - a),
    fg[1] * a + bg[1] * (1 - a),
    fg[2] * a + bg[2] * (1 - a),
  ];
}

function relLuminance([r, g, b]) {
  const ch = v => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
}

function contrastRatioRgb(fgRgb, bgRgb) {
  const l1 = relLuminance(fgRgb);
  const l2 = relLuminance(bgRgb);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

test("Chromium 实机：0px 退化、动态第 7 页签、主/次槽位、无失焦编辑、确认动作、ServiceGrants 联动、同心圆角、六主题 WCAG AA 与 390×844 移动端", { skip: !chromium }, async t => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
    args: [
      "--disable-background-networking",
      "--disable-component-update",
      "--disable-sync",
      "--host-resolver-rules=MAP * ~NOTFOUND",
      "--disable-gpu",
    ],
  });
  t.after(() => browser.close());

  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, reducedMotion: "no-preference" });
  page.setDefaultTimeout(6000);
  const consoleErrors = [];
  page.on("console", msg => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", err => consoleErrors.push(String(err)));

  await page.route("**/*", route => route.abort());
  await page.setContent(`<!doctype html>
    <html lang="zh-CN" data-theme="courtyard" data-radius="standard" data-density="standard" data-type-scale="m" data-motion="full" data-theme-ready data-room-ready>
    <body style="margin:0;padding:16px;background:var(--t-canvas);color:var(--t-text);">
      <div id="homeShell" data-away="true" style="--shell-pip-h:140px;">
      <section class="shell-panel">
        <header class="shell-panel-head"><h2>理解 · <span data-understanding-heading>总览</span></h2></header>
        <section class="role-context"></section>
        <div class="shell-panel-body">
      <div id="understandingPage" class="understanding-page" data-understanding-page data-understanding-active="overview">
        <nav class="understanding-tabs" role="tablist">
          <button type="button" role="tab" aria-selected="true" data-understanding-tab="overview">总览</button>
          <button type="button" role="tab" aria-selected="false" data-understanding-tab="image">图片理解</button>
          <button type="button" role="tab" aria-selected="false" data-understanding-tab="video">视频理解</button>
          <button type="button" role="tab" aria-selected="false" data-understanding-tab="file">文件理解</button>
          <button type="button" role="tab" aria-selected="false" data-understanding-tab="web">网页理解</button>
          <button type="button" role="tab" aria-selected="false" data-understanding-tab="forwards">合并转发</button>
        </nav>
        <section class="understanding-panel" role="tabpanel" data-understanding-panel="overview"><div data-understanding-editor-slot="overview"><div id="contextImageWorkspace"></div></div></section>
        <section class="understanding-panel" role="tabpanel" data-understanding-panel="image" hidden><div data-understanding-editor-slot="image"></div><div class="cep-slot-host" data-cep-slot="understanding.image" hidden></div></section>
        <section class="understanding-panel" role="tabpanel" data-understanding-panel="video" hidden><div data-understanding-editor-slot="video"></div><div class="cep-slot-host" data-cep-slot="understanding.video" hidden></div></section>
        <section class="understanding-panel" role="tabpanel" data-understanding-panel="file" hidden><div data-understanding-editor-slot="file"></div><div class="cep-slot-host" data-cep-slot="understanding.file" hidden></div></section>
        <section class="understanding-panel" role="tabpanel" data-understanding-panel="web" hidden><div data-understanding-editor-slot="web"></div><div class="cep-slot-host" data-cep-slot="understanding.web" hidden></div></section>
        <section class="understanding-panel" role="tabpanel" data-understanding-panel="forwards" hidden><div data-understanding-editor-slot="forwards"></div></section>
      </div>
        </div>
      </section>
      <section id="modelsMock" class="model-workspace" style="margin-top:16px;">
        <div class="cep-slot-host" data-cep-slot="models.search" data-cep-compact="1" hidden></div>
        <div class="cep-slot-host" data-cep-slot="models.voice" data-cep-compact="1" hidden></div>
      </section>
      <section id="actionMock" class="action-page" style="margin-top:16px;">
        <div id="cepAuthorizationWorkspace"></div>
        <div class="cep-slot-host" data-cep-slot="action.capabilities" hidden></div>
      </section>
      <section id="perceptionMock" class="perception-page" style="margin-top:16px;">
        <div class="cep-slot-host" data-cep-slot="perception.external" hidden></div>
      </section>
      </div>
    </body></html>`);

  for (const name of GENERATED_BUNDLES) {
    await page.addStyleTag({ path: path.join(PAGE_DIR, name) });
  }
  await page.addScriptTag({ content: UND_JS });
  await page.addScriptTag({ content: AUTH_JS });
  await page.addScriptTag({ content: SLOTS_JS });

  // === 1. Empty & 404 Zero-Footprint Degradation ===
  const emptyCheck = await page.evaluate(async () => {
    window.CompanionUnderstandingPage.mount(document.getElementById("understandingPage"));
    await window.CompanionCepCapabilitySlots.mountIn(document.body, {
      api: async () => {
        const err = new Error("404 Not Found");
        err.code = "route_not_found";
        throw err;
      },
    });
    const slots = [...document.querySelectorAll("[data-cep-slot]")];
    return {
      tabCount: document.querySelectorAll("[data-understanding-tab]").length,
      voiceTabCount: document.querySelectorAll('[data-understanding-tab="voice"]').length,
      allHidden: slots.every(s => s.hidden === true),
      maxHeight: Math.max(...slots.map(s => s.getBoundingClientRect().height)),
      totalChildren: slots.reduce((sum, s) => sum + s.childElementCount, 0),
    };
  });
  assert.equal(emptyCheck.tabCount, 6, "0 语音面板时应严格保持原 6 个理解页签");
  assert.equal(emptyCheck.voiceTabCount, 0, "0 语音面板时不应渲染第 7 页签 DOM");
  assert.equal(emptyCheck.allHidden, true);
  assert.equal(emptyCheck.maxHeight, 0, "空槽位必须为 0px 占位");
  assert.equal(emptyCheck.totalChildren, 0, "空槽位内部必须为 0 DOM 节点");
  assert.deepEqual(consoleErrors, [], "404 降级不得产生控制台错误");

  // === 2. Mount Live Panels + Dynamic 7th Tab + ServiceGrants + Secondary Strips ===
  await page.evaluate(async ({ panels, services }) => {
    window.CompanionCepCapabilitySlots._resetForTest();
    window.__state = {
      panels: structuredClone(panels),
      services: structuredClone(services),
      settingsCalls: [],
      actionCalls: [],
      serviceCalls: [],
      navJumps: [],
      configRoutes: [],
      conflictNext: false,
    };
    window.__api = async (method, route, body) => {
      if (method === "GET" && route === "integration/panels") {
        return {
          ok: true,
          panels: structuredClone(window.__state.panels),
          services: structuredClone(window.__state.services),
        };
      }
      if (method === "POST" && route === "integration/panels/settings") {
        window.__state.settingsCalls.push(structuredClone(body));
        if (window.__state.conflictNext) {
          window.__state.conflictNext = false;
          throw Object.assign(new Error("revision conflict"), { code: "panel_revision_conflict" });
        }
        const p = window.__state.panels.find(item => item.panel_id === body.panel_id);
        Object.assign(p.values, body.changes);
        p.revision = "rev-web-2";
        return { ok: true, message: "示例配置已保存", panel: structuredClone(p) };
      }
      if (method === "POST" && route === "integration/panels/action") {
        window.__state.actionCalls.push(structuredClone(body));
        const p = window.__state.panels.find(item => item.panel_id === body.panel_id);
        if (body.action_id === "release_all") {
          p.state = "ready";
          p.state_label = "已释放";
          p.metrics[0].value = "0 / 4";
        }
        return { ok: true, message: "已释放全部受管会话", panel: structuredClone(p) };
      }
      if (method === "POST" && route === "integration/services") {
        window.__state.serviceCalls.push(structuredClone(body));
        const svc = window.__state.services.find(
          s => s.service_type === body.service_type && s.provider_id === body.provider_id
        );
        svc.enabled = body.enabled;
        for (const p of window.__state.panels) {
          for (const ps of p.services) {
            if (ps.service_type === body.service_type && ps.provider_id === body.provider_id) {
              ps.enabled = body.enabled;
            }
          }
        }
        return { ok: true, service: structuredClone(svc), services: structuredClone(window.__state.services) };
      }
      if (method === "GET" && route === "integration/permissions") {
        return {
          context_key: "ctx-demo",
          extensions: [{
            extension_id: "example_map_ext",
            display_name: "示例扩展展示名",
            connected: true,
            requested: ["role_identity.read"],
            granted: [],
            edit_token: "et-1",
          }],
          services: structuredClone(window.__state.services),
        };
      }
      throw new Error("unexpected route: " + method + " " + route);
    };

    await window.CompanionCepAuthorization.mount(document.getElementById("cepAuthorizationWorkspace"), {
      api: window.__api,
      getTarget: () => ({ bot_id: "b1", target_id: "t1", role_id: "r1" }),
    });
    await window.CompanionCepCapabilitySlots.mountIn(document.body, {
      force: true,
      api: window.__api,
      onNavigateSlot: (slot, panelId) => window.__state.navJumps.push([slot, panelId]),
      onOpenConfigRoute: (route, panel) => window.__state.configRoutes.push([route, panel.panel_id]),
    });
  }, { panels: SAMPLE_PANELS, services: SAMPLE_SERVICES });

  // Dynamic 7th tab appeared!
  assert.equal(await page.locator("[data-understanding-tab]").count(), 7);
  assert.equal(await page.locator('[data-understanding-tab="voice"]').isVisible(), true);
  assert.equal((await page.locator('[data-understanding-tab="voice"]').innerText()).trim(), "语音理解");

  // Switch to 「语音理解」 tab and assert voice primary panel renders & dynamic heading updates
  await page.locator('[data-understanding-tab="voice"]').click();
  assert.equal(await page.locator('[data-understanding-panel="voice"]').isVisible(), true);
  assert.equal(await page.locator('[data-cep-panel="example.voice_stt.main"][data-cep-slot-mode="primary"]').isVisible(), true);
  assert.equal((await page.locator("[data-understanding-heading]").innerText()).trim(), "语音理解", "切换至语音理解页签时顶栏标题必须更新为「语音理解」");

  // Switch to 「网页理解」 tab and inspect primary panel & dynamic heading update
  await page.locator('[data-understanding-tab="web"]').click();
  assert.equal((await page.locator("[data-understanding-heading]").innerText()).trim(), "网页理解", "切换至网页理解页签时顶栏标题必须更新为「网页理解」");
  const webCard = page.locator('[data-cep-panel="example.web_reader.main"][data-cep-slot-mode="primary"]');
  assert.equal(await webCard.isVisible(), true);
  assert.equal(await webCard.locator(".cep-cap-metric").count(), 4);
  assert.equal(await webCard.locator(".cep-cap-badge").count(), 2);
  assert.equal(await webCard.locator(".cep-cap-warnings").isVisible(), true);
  // Defense-in-depth: secret keys & password types NEVER rendered!
  const webText = await webCard.innerText();
  assert.equal(webText.includes("SHOULD_NEVER_RENDER"), false);
  assert.equal(await webCard.locator('[data-cep-field-key="api_key"]').count(), 0);
  assert.equal(await webCard.locator('[data-cep-field-key="secret_token"]').count(), 0);
  assert.equal(await webCard.locator('[data-cep-field-key="unsafe_type"]').count(), 0);

  // Config route link works
  await webCard.locator("[data-cep-config-route]").click();
  assert.deepEqual(await page.evaluate(() => window.__state.configRoutes), [["/#/extension/plugins", "example.web_reader.main"]]);

  // Secondary compact strip in models.search + primary jump
  const searchStrip = page.locator('[data-cep-slot="models.search"] [data-cep-panel="example.web_reader.main"][data-cep-slot-mode="secondary"]');
  assert.equal(await searchStrip.isVisible(), true);
  await searchStrip.locator("[data-cep-jump-slot]").click();
  assert.deepEqual(await page.evaluate(() => window.__state.navJumps), [["understanding.web", "example.web_reader.main"]]);

  // === 3. No Focus Loss on Typing + Settings Save + Revision Conflict ===
  const timeoutInput = webCard.locator('[data-cep-field-key="timeout_sec"] input');
  await timeoutInput.focus();
  await timeoutInput.fill("25");
  const focusPreserved = await timeoutInput.evaluate(el => el === document.activeElement);
  assert.equal(focusPreserved, true, "输入数值过程中不得重建表单导致失焦");
  await webCard.locator('[data-cep-field-key="enabled"]').click();
  await webCard.locator('[data-cep-field-key="mode"] select').selectOption("plain");
  assert.match(await webCard.locator("[data-cep-form-note]").innerText(), /已改动 3 项/);

  // Simulate revision conflict first
  await page.evaluate(() => { window.__state.conflictNext = true; });
  await webCard.locator("[data-cep-form-save]").click();
  assert.match(await webCard.locator("[data-cep-form-note]").innerText(), /别处更新/);
  assert.equal(await webCard.locator("[data-cep-form-reload]").isVisible(), true);

  // Click reload -> restores cleanly -> edit timeout -> save succeeds
  await webCard.locator("[data-cep-form-reload]").click();
  await webCard.locator('[data-cep-field-key="timeout_sec"] input').fill("30");
  await webCard.locator("[data-cep-form-save]").click();
  const lastSettingsCall = await page.evaluate(() => window.__state.settingsCalls.at(-1));
  assert.deepEqual(lastSettingsCall, {
    panel_id: "example.web_reader.main",
    revision: "rev-web-1",
    changes: { timeout_sec: 30 },
  });
  assert.match(await webCard.locator("[data-cep-form-note]").innerText(), /示例配置已保存/);

  // === 4. Confirmed Action (Inline Alertdialog + Cancel + Confirm + Auto-Refresh) ===
  const actCard = page.locator('[data-cep-panel="example.action_tool.main"]');
  assert.equal(await actCard.isVisible(), true);
  await actCard.locator('[data-cep-action-id="release_all"]').click();
  assert.equal(await page.evaluate(() => window.__state.actionCalls.length), 0, "未确认前绝不可直接触发危险动作");
  assert.equal(await actCard.locator('[role="alertdialog"]').isVisible(), true);
  await actCard.locator("[data-cep-confirm-cancel]").click();
  assert.equal(await actCard.locator('[role="alertdialog"]').count(), 0);
  await actCard.locator('[data-cep-action-id="release_all"]').click();
  await actCard.locator('[data-cep-confirm-accept="release_all"]').click();
  assert.deepEqual(await page.evaluate(() => window.__state.actionCalls), [
    { panel_id: "example.action_tool.main", action_id: "release_all" },
  ]);
  assert.match(await actCard.locator(".cep-cap-status").innerText(), /已释放全部受管会话/);
  assert.match(await actCard.locator(".cep-cap-metric").first().innerText(), /0 \/ 4/);

  // === 5. Backend display_name + Bi-directional Live ServiceGrants Sync ===
  const chooserOptions = await page.locator("#cepAuthorizationWorkspace .cep-plugin select option").allInnerTexts();
  assert.ok(chooserOptions.some(t => t.includes("示例扩展展示名")), "应渲染后端提供的 display_name");
  const authSvcRow = page.locator('#cepAuthorizationWorkspace .cep-service-row[data-cep-service-type="web.fetch_article"]');
  assert.equal(await authSvcRow.isVisible(), true);
  assert.equal(await authSvcRow.getAttribute("aria-checked"), "true");
  await authSvcRow.click();
  assert.equal(await authSvcRow.getAttribute("aria-checked"), "false");
  assert.equal(
    await webCard.locator('[data-cep-service-type="web.fetch_article"]').getAttribute("aria-checked"),
    "false",
    "在外部插件授权页关闭服务联动后，主能力卡片开关必须即时同步关闭",
  );
  assert.equal(
    await searchStrip.locator('[data-cep-service-type="web.fetch_article"]').getAttribute("aria-checked"),
    "false",
    "次槽位紧凑条开关必须即时同步关闭",
  );
  // Flip back ON from primary card header
  await webCard.locator('[data-cep-service-type="web.fetch_article"]').click();
  assert.equal(await authSvcRow.getAttribute("aria-checked"), "true", "从能力卡片开启后，外部插件授权页必须即时同步开启");

  // === 6. Strict 5-Tier Concentric Border Radii Hierarchy + Peer Alignment + PiP Scroll Margin + Motion Off ===
  for (const [mode, exp] of [
    ["sharp", { card: 12, settings: 8, field: 6, input: 4, version: 2 }],
    ["standard", { card: 16, settings: 12, field: 8, input: 6, version: 4 }],
    ["round", { card: 20, settings: 14, field: 10, input: 8, version: 6 }],
  ]) {
    await page.evaluate(r => { document.documentElement.dataset.radius = r; }, mode);
    const radii = await page.evaluate(() => {
      const px = sel => parseFloat(getComputedStyle(document.querySelector(sel)).borderTopLeftRadius);
      return {
        card: px(".cep-cap-card"),
        settings: px(".cep-cap-settings"),
        warnings: px(".cep-cap-warnings"),
        metric: px(".cep-cap-metric"),
        field: px(".cep-cap-field"),
        input: px(".cep-cap-input"),
        select: px(".cep-cap-select"),
        readonly: px(".cep-cap-readonly"),
        serviceToggle: px(".cep-cap-service-toggle"),
        configLink: px(".cep-cap-config-link"),
        jumpBtn: px(".cep-cap-jump-btn"),
        badge: px(".cep-cap-badge"),
        actionBtn: px(".cep-cap-action-btn"),
        version: px(".cep-cap-version"),
      };
    });
    assert.equal(radii.card, exp.card, `${mode}: card radius`);
    assert.equal(radii.settings, exp.settings, `${mode}: settings radius`);
    assert.equal(radii.warnings, exp.settings, `${mode}: warnings radius`);
    assert.equal(radii.metric, exp.field, `${mode}: metric radius`);
    assert.equal(radii.field, exp.field, `${mode}: field radius`);
    assert.equal(radii.input, exp.input, `${mode}: input radius`);
    assert.equal(radii.select, exp.input, `${mode}: select radius`);
    assert.equal(radii.readonly, exp.input, `${mode}: readonly radius`);
    assert.ok(radii.input < radii.field, `${mode}: 嵌套输入框圆角 (${radii.input}) 必须严格小于外层字段卡 (${radii.field})`);
    assert.equal(radii.configLink, radii.serviceToggle, `${mode}: 40px 同级配置链接与服务开关圆角必须一致`);
    assert.equal(radii.jumpBtn, radii.serviceToggle, `${mode}: 40px 同级跳转按钮与服务开关圆角必须一致`);
    assert.equal(radii.badge, exp.input, `${mode}: badge radius`);
    assert.equal(radii.actionBtn, exp.input, `${mode}: actionBtn radius`);
    assert.equal(radii.version, exp.version, `${mode}: version radius`);
    assert.ok(radii.card > radii.settings && radii.settings > radii.field && radii.field > radii.input && radii.input > radii.version);
  }
  await page.evaluate(() => { document.documentElement.dataset.radius = "standard"; });

  // Open inline alertdialog for PiP scroll-margin & 6-theme contrast checks
  await actCard.locator('[data-cep-action-id="release_all"]').click();
  assert.equal(await actCard.locator('[role="alertdialog"]').isVisible(), true);

  // Desktop PiP scroll-margin-bottom check
  const pipScrollMargins = await page.evaluate(() => {
    const val = sel => parseFloat(getComputedStyle(document.querySelector(sel)).scrollMarginBottom);
    return {
      card: val(".cep-cap-card"),
      confirm: val(".cep-cap-confirm"),
      field: val(".cep-cap-field"),
      fieldSwitch: val(".cep-cap-field-switch"),
    };
  });
  for (const [k, v] of Object.entries(pipScrollMargins)) {
    assert.ok(v >= 170, `桌面 PiP 避让 scroll-margin-bottom(${k}) 应 >= 170px，实际为 ${v}px`);
  }

  await page.evaluate(() => { document.documentElement.dataset.motion = "off"; });
  const motionDur = await page.evaluate(() => getComputedStyle(document.querySelector(".cep-cap-card")).transitionDuration);
  assert.equal(motionDur, "0s", 'data-motion="off" 必须关闭过渡动画');
  await page.evaluate(() => { document.documentElement.dataset.motion = "full"; });

  // === 7. WCAG AA (>= 4.5:1) & Inline Alertdialog CTA Contrast (>= 4.5:1 text & >= 3.0:1 bg-vs-dialog) Across ALL 6 Themes ===
  const themes = ["courtyard", "dawn", "dusk", "night", "walnut", "contrast"];
  await page.evaluate(() => { document.documentElement.dataset.motion = "off"; });
  for (const theme of themes) {
    await page.evaluate(async name => {
      document.documentElement.dataset.theme = name;
      await new Promise(r => requestAnimationFrame(() => setTimeout(r, 15)));
    }, theme);
    const { pairs, confirmPair } = await page.evaluate(() => {
      const resolveBg = el => {
        const layers = [];
        let cur = el;
        while (cur && cur.nodeType === 1) {
          const bg = getComputedStyle(cur).backgroundColor;
          if (bg && bg !== "rgba(0, 0, 0, 0)" && bg !== "transparent") layers.push(bg);
          cur = cur.parentElement;
        }
        return layers;
      };
      const targets = [
        ["cardTitle", '.cep-cap-card .cep-cap-title'],
        ["cardSubtitle", '.cep-cap-card .cep-cap-subtitle'],
        ["statePill", '.cep-cap-card .cep-cap-state'],
        ["badgeOk", '.cep-cap-card .cep-cap-badge[data-tone="ok"]'],
        ["warning", '.cep-cap-card .cep-cap-warnings'],
        ["metricLabel", '.cep-cap-card .cep-cap-metric-label'],
        ["metricValue", '.cep-cap-card .cep-cap-metric-value'],
        ["primaryBtn", '.cep-cap-card .cep-cap-form-btn--primary'],
        ["actionWarnBtn", '[data-cep-panel="example.action_tool.main"] [data-cep-action-id="release_all"]'],
        ["confirmAcceptBtn", '.cep-cap-confirm [data-cep-confirm-accept]'],
        ["stripTitle", '.cep-cap-strip .cep-cap-strip-title'],
        ["serviceName", '#cepAuthorizationWorkspace .cep-service-name'],
      ];
      const dialogEl = document.querySelector(".cep-cap-confirm");
      const acceptEl = document.querySelector(".cep-cap-confirm [data-cep-confirm-accept]");
      return {
        pairs: targets.map(([name, sel]) => {
          const el = document.querySelector(sel);
          const cs = getComputedStyle(el);
          return {
            name,
            color: cs.color,
            varStrong: cs.getPropertyValue("--t-text-strong").trim(),
            trans: cs.transitionDuration,
            bgLayers: resolveBg(el),
          };
        }),
        confirmPair: {
          dialogBgLayers: resolveBg(dialogEl),
          acceptBgLayers: resolveBg(acceptEl),
          acceptColor: getComputedStyle(acceptEl).color,
        },
      };
    });
    const composite = layers => {
      let bg = [255, 255, 255];
      for (const layerStr of [...layers].reverse()) {
        const rgba = parseCssColor(layerStr);
        if (rgba) bg = blendOver(rgba, bg);
      }
      return bg;
    };
    for (const item of pairs) {
      const bg = composite(item.bgLayers);
      const fgRgba = parseCssColor(item.color);
      assert.ok(fgRgba, `${theme}/${item.name}: 无法解析前景色 ${item.color}`);
      const fg = blendOver(fgRgba, bg);
      const ratio = contrastRatioRgb(fg, bg);
      assert.ok(
        ratio >= 4.5,
        `${theme} 主题 ${item.name} 对比度 ${ratio.toFixed(2)}:1 低于 WCAG AA 4.5:1 (fg=${item.color}, varStrong=${item.varStrong}, trans=${item.trans}, bgLayers=${JSON.stringify(item.bgLayers)})`,
      );
    }
    const dlgBg = composite(confirmPair.dialogBgLayers);
    const btnBg = composite(confirmPair.acceptBgLayers);
    const btnVsDlg = contrastRatioRgb(btnBg, dlgBg);
    assert.ok(
      btnVsDlg >= 3.0,
      `${theme} 主题 alertdialog 确认按钮背景与弹窗背景对比度 ${btnVsDlg.toFixed(2)}:1 低于 3.0:1`,
    );
  }
  await actCard.locator("[data-cep-confirm-cancel]").click();
  await page.evaluate(() => { document.documentElement.dataset.theme = "courtyard"; document.documentElement.dataset.motion = "full"; });

  // === 8. Mobile 390x844 Ergonomics: 0px Overflow, 2-Col Metrics, >=40px Touch Targets & 7-Tab Scroll Affordance ===
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => {
    window.dispatchEvent(new Event("resize"));
    const nav = document.querySelector(".understanding-tabs");
    if (nav) { nav.scrollLeft = 0; nav.dispatchEvent(new Event("scroll")); }
  });
  const mobileAudit = await page.evaluate(() => {
    const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
    const webCardEl = document.querySelector('[data-cep-panel="example.web_reader.main"][data-cep-slot-mode="primary"]');
    const metrics = [...webCardEl.querySelectorAll(".cep-cap-metric")];
    const firstRowTop = metrics[0].getBoundingClientRect().top;
    const secondRowTop = metrics[1].getBoundingClientRect().top;
    const controls = [
      ...document.querySelectorAll(".understanding-tabs button, .cep-cap-card button, .cep-cap-card input, .cep-cap-card select, .cep-cap-strip button, .cep-service-row"),
    ].filter(el => !el.hidden && el.getBoundingClientRect().width > 0);
    const shortControls = controls
      .map(el => ({ cls: el.className || el.getAttribute("data-understanding-tab"), h: Math.round(el.getBoundingClientRect().height) }))
      .filter(item => item.h < 40);
    const wideOverflow = [...document.querySelectorAll(".cep-cap-card, .cep-cap-strip, .cep-service-row")]
      .filter(el => el.getBoundingClientRect().right > window.innerWidth + 1)
      .map(el => el.className);
    const nav = document.querySelector(".understanding-tabs");
    const navOverflow = nav.scrollWidth - nav.clientWidth;
    const fadeRightAtStart = nav.dataset.fadeRight;
    const snapType = getComputedStyle(nav).scrollSnapType;
    nav.scrollLeft = nav.scrollWidth;
    nav.dispatchEvent(new Event("scroll"));
    const fadeRightAtEnd = nav.dataset.fadeRight;
    nav.scrollLeft = 0;
    nav.dispatchEvent(new Event("scroll"));
    return {
      docOverflow,
      metrics2Col: Math.abs(firstRowTop - secondRowTop) <= 2,
      shortControls,
      wideOverflow,
      navOverflow,
      fadeRightAtStart,
      fadeRightAtEnd,
      snapType,
    };
  });
  assert.ok(mobileAudit.docOverflow <= 0, `390×844 移动端出现横向溢出: ${mobileAudit.docOverflow}px`);
  assert.equal(mobileAudit.metrics2Col, true, "390×844 移动端 KPI 指标应保持紧凑双列排版");
  assert.deepEqual(mobileAudit.shortControls, [], "390×844 所有可交互控件（含理解 7 页签）高度须 >= 40px");
  assert.deepEqual(mobileAudit.wideOverflow, [], "卡片/紧凑条不得超出 390px 视口右缘");
  assert.ok(mobileAudit.navOverflow > 20, "390×844 移动端 7 页签应保持横向滚动条");
  assert.equal(mobileAudit.fadeRightAtStart, "1", "390×844 移动端未滚到最右端时必须展示右侧滚动渐变提示");
  assert.equal(mobileAudit.fadeRightAtEnd, "0", "390×844 移动端滚至最右端后右侧滚动渐变提示应收起");
  assert.match(mobileAudit.snapType, /^x(?:\s+proximity)?$/, "390×844 移动端理解页签须开启横向 scroll-snap");

  // === 9. Dynamic 7th Tab Vanishes Cleanly When Voice Panel Unregisters ===
  await page.locator('[data-understanding-tab="voice"]').click();
  assert.equal(await page.evaluate(() => window.CompanionUnderstandingPage.activeTab()), "voice");
  await page.evaluate(async () => {
    window.__state.panels = [];
    window.__state.services = [];
    await window.CompanionCepCapabilitySlots.refresh({ api: window.__api });
  });
  assert.equal(await page.locator("[data-understanding-tab]").count(), 6, "语音面板卸载后第 7 页签必须消失恢复 6 页签");
  assert.equal(await page.evaluate(() => window.CompanionUnderstandingPage.activeTab()), "overview", "正在查看的语音页签消失后应平滑回落总览");
  assert.deepEqual(consoleErrors, [], "全程不得产生任何控制台错误");
});
