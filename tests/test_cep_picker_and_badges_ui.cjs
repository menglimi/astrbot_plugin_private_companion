"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

let chromium;
try { ({chromium} = require("playwright")); }
catch (err) { if (err.code !== "MODULE_NOT_FOUND") throw err; }

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, "");
}

function parseRgb(color) {
  const s = String(color || "").trim();
  const rgb = s.match(/rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*([0-9.]+))?\s*\)/i);
  if (rgb) {
    return {
      r: Number(rgb[1]),
      g: Number(rgb[2]),
      b: Number(rgb[3]),
      a: rgb[4] === undefined ? 1 : Number(rgb[4]),
    };
  }
  const srgb = s.match(/color\(\s*srgb\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)(?:\s*\/\s*([0-9.]+))?\s*\)/i);
  if (srgb) {
    return {
      r: Number(srgb[1]) * 255,
      g: Number(srgb[2]) * 255,
      b: Number(srgb[3]) * 255,
      a: srgb[4] === undefined ? 1 : Number(srgb[4]),
    };
  }
  return null;
}

function relativeLuminance({r, g, b}) {
  const channel = v => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

function blendRgb(fg, bg) {
  const a = fg.a ?? 1;
  return {
    r: fg.r * a + bg.r * (1 - a),
    g: fg.g * a + bg.g * (1 - a),
    b: fg.b * a + bg.b * (1 - a),
    a: 1,
  };
}

function contrastRatio(fgStr, bgStr, fallbackBg = {r: 255, g: 255, b: 255, a: 1}) {
  const bgParsed = parseRgb(bgStr) || fallbackBg;
  const bg = bgParsed.a < 1 ? blendRgb(bgParsed, fallbackBg) : bgParsed;
  const fgParsed = parseRgb(fgStr);
  if (!fgParsed) return 0;
  const fg = fgParsed.a < 1 ? blendRgb(fgParsed, bg) : fgParsed;
  const l1 = relativeLuminance(fg);
  const l2 = relativeLuminance(bg);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

test("静态卫生：零硬编码色值、零 backdrop-filter、旧冷紫 dialog 已清理、移动端防缩放与中文文案收口", () => {
  for (const name of ["entity-picker.css", "cep-authorization.css", "action-page.css", "navigation.css"]) {
    const css = stripComments(readPage(name));
    assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/, `${name} 不得包含硬编码 hex 色值`);
    assert.doesNotMatch(css, /\b(?:rgba?|hsla?)\(/, `${name} 不得包含硬编码 rgb/hsl 色值`);
    assert.doesNotMatch(css, /backdrop-filter\s*:/, `${name} 不得使用 backdrop-filter`);
  }

  const stylesCss = stripComments(readPage("styles.css"));
  assert.doesNotMatch(stylesCss, /#fafbff/i, "styles.css 应彻底清除旧冷紫 #fafbff");
  assert.doesNotMatch(stylesCss, /#ffffffe0/i, "styles.css 应清除旧 dialog 硬编码边框色 #ffffffe0");
  assert.doesNotMatch(stylesCss, /#40466629/i, "styles.css 应清除旧 dialog 硬编码阴影色 #40466629");
  assert.match(stylesCss, /dialog\{[^}]*background:var\(--t-surface-raised\)/);
  assert.match(stylesCss, /\.detail-dialog\{[^}]*background:var\(--t-surface-raised\)/);
  assert.match(stylesCss, /\.dialog-head\{[^}]*background:var\(--t-veil\)/);
  assert.match(stylesCss, /\.cep-permissions[\s\S]{0,240}font-size:max\(16px,var\(--fs-body\)\)/);
  assert.match(stylesCss, /\.ep-dialog[\s\S]{0,240}font-size:max\(16px,var\(--fs-body\)\)/);

  const setupJs = readPage("setup-guide.js");
  assert.doesNotMatch(setupJs, /「我会牢牢记住你」（astrbot_plugin_memory_companion）/,
    "setup-guide.js 用户可见中文文案不应拼接原始英文插件 ID");

  const indexHtml = readPage("index.html");
  assert.match(indexHtml, /<script\s+defer\s+src="entity-picker\.js\?v=[0-9a-f]{12}"><\/script>/);
  const cssSources = JSON.parse(readPage("css-sources.json"));
  assert.ok(cssSources.includes("entity-picker.css"), "css-sources.json 应注册 entity-picker.css");
  assert.match(readPage("home-bundle.css"), /\/\* entity-picker\.css \*\//, "home-bundle.css 应包含 entity-picker.css");
});

test("memory-page.js: .mem-rail-count 仅反映真实待处理批次，绝不把 history 历史列表长度当待处理数", async () => {
  const source = readPage("memory-page.js");
  const flush = () => new Promise(resolve => setImmediate(resolve));
  const settle = async () => { for (let i = 0; i < 8; i += 1) await flush(); };
  const requests = [];
  const win = {
    CompanionProduct: {
      hosted: () => true,
      selection: () => null,
      choose: () => {},
      bridgeNow: () => win.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(win.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      ready: () => Promise.resolve({pluginName: "astrbot_plugin_private_companion"}),
      apiGet: (route, values) => new Promise((resolve, reject) => {
        if (route === "page/ownership") {
          resolve({owner: "self", reason: "owner_module_absent", module: "", provider: "", display_name: ""});
          return;
        }
        requests.push({method: "GET", route, values, resolve, reject});
      }),
      apiPost: (route, values) => new Promise((resolve, reject) => requests.push({method: "POST", route, values, resolve, reject})),
    },
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    crypto: {randomUUID: () => "k-" + requests.length},
    matchMedia: () => ({matches: false}),
    requestAnimationFrame: () => 0,
    performance: {now: () => 0},
    document: {
      addEventListener() {},
      querySelector: () => null,
      querySelectorAll: () => [],
      body: {classList: {add() {}, remove() {}, toggle() {}}},
      title: "",
    },
    console,
    Intl, Date, JSON, Math, Number, Object, Array, String, Set, Map, Boolean, Error, Promise,
  };
  vm.runInNewContext(source, {
    window: win, crypto: win.crypto, document: win.document,
    setTimeout, clearTimeout, URL, Blob, console,
    Intl, Date, JSON, Math, Number, Object, Array, String, Set, Map, Boolean, Error, Promise,
    CSS: {escape: v => v},
  });

  const page = win.CompanionMemoryPage;
  const handlers = {};
  const inside = new Set();
  const root = {
    isConnected: true, innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener() {},
    contains(el) { return inside.has(el); },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    getElementsByClassName() { return []; },
  };

  try {
    const mounted = page.mount(root);
    await settle();
    const targetsReq = requests.find(r => r.route === "page/targets");
    targetsReq.resolve({
      status: "ok",
      data: {
        installation_id: "inst",
        operator_id: "op",
        targets: [{
          target_id: "t1", scope_kind: "private", participant_id: "u1", platform_id: "aiocqhttp", account_id: "b1",
          roles: [{role_id: "r1", memory_api: "/astrbot_plugin_private_companion/memory"}],
        }],
      },
    });
    await settle();
    for (const req of requests.filter(r => r.route === "memory" || r.route === "memory/overview")) {
      if (req.route === "memory") {
        req.resolve({status: "ok", data: {items: [], next_cursor: null, operator_id: "op", subject_id: "sub"}});
      } else {
        req.resolve({status: "ok", data: {local: {reflections: {total: 4, by_state: {complete: 4}}}, linkage: {state: "not_owner"}}});
      }
    }
    await settle();
    await mounted;

    // 切换到整理与修复 -> 全部批次 (history = true)，返回 4 条历史已完成记录，pendingCount 必须为 0
    const reflBtn = {disabled: false, id: "memory-area-reflections", dataset: {}};
    reflBtn.closest = () => reflBtn;
    inside.add(reflBtn);
    handlers.click({target: reflBtn});
    await settle();

    requests.filter(r => r.route === "memory/reflections").at(-1).resolve({status: "ok", data: {items: [], next_cursor: null}});
    requests.filter(r => r.route === "memory/overview").at(-1).resolve({
      status: "ok",
      data: {local: {reflections: {total: 4, by_state: {complete: 4}}}, linkage: {state: "not_owner"}},
    });
    await settle();

    const historyBtn = {disabled: false, id: "", dataset: {reflectionView: "history"}};
    historyBtn.closest = () => historyBtn;
    inside.add(historyBtn);
    handlers.click({target: historyBtn});
    await settle();

    const histItems = Array.from({length: 4}, (_, i) => ({
      batch_id: `h-${i}`, state: "complete", state_label: "已完成", summary: `历史批次 ${i}`, receipts: {}, remaining_sources: 0,
    }));
    requests.filter(r => r.route === "memory/reflections").at(-1).resolve({status: "ok", data: {items: histItems, next_cursor: null}});
    requests.filter(r => r.route === "memory/overview").at(-1).resolve({
      status: "ok",
      data: {local: {reflections: {total: 4, by_state: {complete: 4}}}, linkage: {state: "not_owner"}},
    });
    await settle();

    assert.equal(page.state.data.history, true);
    assert.equal(page.state.data.items.length, 4);
    assert.equal(page.state.data.pendingCount, 0);
    assert.match(root.innerHTML, /<span class="mem-rail-count" hidden>0<\/span>/,
      "history=true 且无真实待处理批次时，.mem-rail-count 必须保持 hidden");
    assert.doesNotMatch(root.innerHTML, /id="memory-area-reflections"[^>]*class="is-working"/,
      "history=true 且无真实待处理批次时不得点亮 is-working");

    // 当服务端确实有 2 个待处理（failed=1, partial=1）时，离开 reflections 切到 query 仍准确保留角标 2
    requests.length = 0;
    const queryBtn = {disabled: false, id: "memory-area-query", dataset: {}};
    queryBtn.closest = () => queryBtn;
    inside.add(queryBtn);
    page.state.data.pendingCount = 2;
    page.state.data.overview = {local: {reflections: {total: 6, by_state: {complete: 4, failed: 1, partial: 1}}}};
    handlers.click({target: queryBtn});
    await settle();
    assert.match(root.innerHTML, /<span class="mem-rail-count">2<\/span>/,
      "离开 reflections 切到其他区域时应保留真实 pendingCount 计数");
  } finally {
    page.unmount();
  }
});

test("Chromium E2E: 行动页待确认导引条、<=4 自适应卡片、>4 底部抽屉、顶栏角色/窗口 Bottom Sheet、角标重放与 6 主题 WCAG AA", {skip: !chromium}, async t => {
  const mimeTypes = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".png": "image/png",
  };

  const requestedCaps = [
    "role_identity.read", "role_context.read", "external_state.write", "room_state.sync",
    "external_state.read", "role_activities.read", "scene_chat.reply", "media_moment.submit",
    "proactive.signal", "memory.sync", "album.write",
    "device_context.read", "scene_chat.deliver", "image.generate", "artifacts.read",
  ];

  let cepMode = "cards";
  let cepState = null;

  function resetCepState(mode) {
    cepMode = mode;
    if (mode === "cards") {
      cepState = {
        context_key: "ctx-cards",
        pending_count: 1,
        extensions: [
          {
            extension_id: "astrbot_plugin_map_companion",
            display_name: "陪伴地图",
            description: "同步角色位置、场景随聊与室内房间状态",
            connected: true,
            requested: requestedCaps,
            granted: [],
            needs_review: true,
            edit_token: "tok-map-1",
          },
          {
            extension_id: "astrbot_plugin_voice_notes",
            display_name: "声景笔记",
            // Intentionally omit description to verify graceful fallback (never "undefined")
            connected: true,
            requested: requestedCaps.slice(0, 4),
            granted: requestedCaps.slice(0, 4),
            needs_review: false,
            edit_token: "tok-voice-1",
          },
        ],
        services: [],
      };
    } else {
      cepState = {
        context_key: "ctx-many",
        pending_count: 1,
        extensions: [
          {
            extension_id: "astrbot_plugin_map_companion",
            display_name: "陪伴地图",
            description: "通用世界引擎与日常位置足迹同步",
            connected: true,
            requested: requestedCaps,
            granted: [],
            needs_review: true,
            edit_token: "tok-1",
          },
          {
            extension_id: "astrbot_plugin_weather_craft",
            display_name: "晴雨物候",
            description: "根据本地天气自动同步小屋天色",
            connected: true,
            requested: requestedCaps.slice(0, 4),
            granted: requestedCaps.slice(0, 4),
            needs_review: false,
            edit_token: "tok-2",
          },
          {
            extension_id: "astrbot_plugin_photo_frame",
            display_name: "留影相框",
            description: "把共同留影摆上书桌相框",
            connected: true,
            requested: requestedCaps.slice(0, 6),
            granted: requestedCaps.slice(0, 2),
            needs_review: false,
            edit_token: "tok-3",
          },
          {
            extension_id: "astrbot_plugin_study_timer",
            display_name: "自习计时器",
            connected: true,
            requested: requestedCaps.slice(0, 4),
            granted: [],
            needs_review: false,
            edit_token: "tok-4",
          },
          {
            extension_id: "astrbot_plugin_music_radio",
            display_name: "留声机电台",
            description: "共听歌单与氛围音乐同步",
            connected: false,
            requested: requestedCaps.slice(0, 4),
            granted: ["role_identity.read"],
            needs_review: false,
            edit_token: "tok-5",
          },
          {
            extension_id: "astrbot_plugin_extremely_long_unbroken_identifier_extension",
            // No display_name & no description to test overflow-wrap:anywhere & zero overflow
            connected: true,
            requested: requestedCaps.slice(0, 4),
            granted: ["role_identity.read"],
            needs_review: false,
            edit_token: "tok-6",
          },
        ],
        services: [],
      };
    }
  }
  resetCepState("cards");

  const catalogData = {
    installation_id: "inst-ui-test",
    operator_id: "dashboard:admin",
    accounts_api: "/astrbot_plugin_private_companion/accounts",
    targets: [
      {
        target_id: "priv-kazusa",
        bot_id: "bot-main",
        account_name: "主账号 · QQ",
        platform_id: "aiocqhttp",
        scope_kind: "private",
        participant_id: "10001",
        display_name: "私聊 · 晨曦",
        roles: [
          {
            role_id: "kazusa",
            role_name: "和纱",
            config_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/kazusa/config",
            state_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/kazusa/state",
            model_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/kazusa/model",
            reply_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/kazusa/reply",
            memory_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/kazusa/memory",
          },
          {
            role_id: "hina",
            role_name: "日奈",
            config_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/hina/config",
            state_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/hina/state",
            model_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/hina/model",
            reply_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/hina/reply",
            memory_api: "/astrbot_plugin_private_companion/targets/priv-kazusa/roles/hina/memory",
          },
        ],
      },
      {
        target_id: "priv-friend-2",
        bot_id: "bot-main",
        account_name: "主账号 · QQ",
        platform_id: "aiocqhttp",
        scope_kind: "private",
        participant_id: "10002",
        display_name: "私聊 · 晚风",
        roles: [
          {
            role_id: "kazusa",
            role_name: "和纱",
            config_api: "/astrbot_plugin_private_companion/targets/priv-friend-2/roles/kazusa/config",
            state_api: "/astrbot_plugin_private_companion/targets/priv-friend-2/roles/kazusa/state",
            model_api: "/astrbot_plugin_private_companion/targets/priv-friend-2/roles/kazusa/model",
            reply_api: "/astrbot_plugin_private_companion/targets/priv-friend-2/roles/kazusa/reply",
            memory_api: "/astrbot_plugin_private_companion/targets/priv-friend-2/roles/kazusa/memory",
          },
        ],
      },
      {
        target_id: "group-tea",
        bot_id: "bot-main",
        account_name: "主账号 · QQ",
        platform_id: "aiocqhttp",
        scope_kind: "group",
        group_id: "90001",
        display_name: "群聊 · 放学后甜点部",
        roles: [
          {
            role_id: "kazusa",
            role_name: "和纱",
            config_api: "/astrbot_plugin_private_companion/targets/group-tea/roles/kazusa/config",
            state_api: "/astrbot_plugin_private_companion/targets/group-tea/roles/kazusa/state",
            model_api: "/astrbot_plugin_private_companion/targets/group-tea/roles/kazusa/model",
            reply_api: "/astrbot_plugin_private_companion/targets/group-tea/roles/kazusa/reply",
          },
        ],
      },
    ],
  };

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url || "/", "http://127.0.0.1");
    const pathname = decodeURIComponent(url.pathname);
    if (pathname === "/favicon.ico") { res.writeHead(204); res.end(); return; }
    if (pathname === "/test-mode") {
      const mode = url.searchParams.get("mode") || "cards";
      resetCepState(mode);
      res.writeHead(200, {"Content-Type": "application/json"});
      res.end(JSON.stringify({ok: true, mode}));
      return;
    }
    if (pathname === "/rpc") {
      let raw = "";
      for await (const chunk of req) raw += chunk;
      const {method, endpoint, params} = JSON.parse(raw || "{}");
      res.setHeader("Content-Type", "application/json");
      if (endpoint === "page/targets" || endpoint === "catalog") {
        res.end(JSON.stringify(catalogData));
        return;
      }
      if (endpoint === "integration/permissions") {
        if (method === "POST") {
          const ext = cepState.extensions.find(e => e.extension_id === params.extension_id);
          if (ext) {
            ext.granted = Array.isArray(params.capabilities) ? params.capabilities : [];
            ext.needs_review = false;
            ext.edit_token = ext.edit_token + "-saved";
          }
          cepState.pending_count = cepState.extensions.filter(e => e.connected && e.needs_review).length;
        }
        res.end(JSON.stringify(cepState));
        return;
      }
      if (endpoint === "integration/services") {
        res.end(JSON.stringify({services: []}));
        return;
      }
      if (endpoint === "integration/manifest") {
        res.end(JSON.stringify({
          product: {version: "test"},
          host: {enabled: true},
          core: [],
          extensions: [
            {plugin_id: "astrbot_plugin_map_companion", display_name: "陪伴地图", capability_id: "reality", integration_state: "connected"},
          ],
          providers: [],
          summary: {},
        }));
        return;
      }
      if (endpoint === "qzone/status") {
        res.end(JSON.stringify({
          installed: false, active: false, package_version: "1.0.0", credential: {state: "unknown"},
        }));
        return;
      }
      if (endpoint === "page/display-preferences" || endpoint === "page/browser-preferences") {
        res.end(JSON.stringify({preferences: {}}));
        return;
      }
      if (endpoint === "brand-icon") {
        res.end(JSON.stringify({custom: false}));
        return;
      }
      if (endpoint === "page/ownership") {
        res.end(JSON.stringify({owner: "self", reason: "owner_module_absent"}));
        return;
      }
      if (endpoint.endsWith("/config")) {
        res.end(JSON.stringify({sections: {role_profile: {edit_token: "rp1", settings: {name: "和纱"}, fields: {}}}}));
        return;
      }
      if (endpoint.endsWith("/model")) {
        res.end(JSON.stringify({tasks: [], providers: [], host_state: "running"}));
        return;
      }
      if (endpoint.endsWith("/reply")) {
        res.end(JSON.stringify({settings: {}, edit_token: "rt1", recent: [], tts: {state: "ready", providers: []}}));
        return;
      }
      if (endpoint.endsWith("/state")) {
        res.end(JSON.stringify({edit_token: "st1", settings: {}, state: {state: "ready", values: {energy: 82, mood: "平静"}}}));
        return;
      }
      if (endpoint.includes("harassment")) {
        res.end(JSON.stringify({enabled: false, settings: {}, groups: [], entries: [], rules: [], recent: []}));
        return;
      }
      res.end(JSON.stringify({items: [], events: [], candidates: [], signals: [], next_cursor: null, settings: {}, revision: 1}));
      return;
    }
    const rel = pathname === "/" ? "index.html" : pathname.replace(/^\/+/, "");
    const filePath = path.resolve(PAGE_DIR, rel);
    if (!filePath.startsWith(PAGE_DIR) || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      res.writeHead(404);
      res.end("not found");
      return;
    }
    res.writeHead(200, {"Content-Type": mimeTypes[path.extname(filePath).toLowerCase()] || "application/octet-stream"});
    res.end(fs.readFileSync(filePath));
  });

  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const baseUrl = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
    args: ["--disable-dev-shm-usage"],
  });
  t.after(async () => {
    await browser.close();
    server.closeAllConnections?.();
    await new Promise(resolve => server.close(resolve));
  });

  const context = await browser.newContext({viewport: {width: 1440, height: 900}});
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on("pageerror", err => errors.push(err?.stack || String(err)));

  await page.addInitScript(() => {
    try { localStorage.setItem("companion-v2-lite-room-3d", "1"); } catch (_) {}
    const rpc = (method, endpoint, params) => fetch("/rpc", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({method, endpoint, params}),
    }).then(r => r.json());
    window.AstrBotPluginPage = {
      ready: async () => ({pluginName: "astrbot_plugin_private_companion", pageName: "陪伴小屋", supportsConfigNavigation: true}),
      apiGet: (endpoint, params) => rpc("GET", endpoint, params),
      apiPost: (endpoint, params) => rpc("POST", endpoint, params),
      onContext: () => () => {},
    };
  });

  await page.goto(`${baseUrl}/index.html#manage/action`, {waitUntil: "networkidle"});
  await page.waitForFunction(() => window.CompanionProduct?.connection?.().state === "connected");
  await page.evaluate(() => window.CompanionProduct.choose("priv-kazusa", "kazusa"));
  await page.waitForSelector("[data-cep-picker-mode='cards']", {timeout: 8000});

  await t.test("行动页顶部待确认导引条 + 左栏/全部功能双角标同步 + renderShellNavigation 重放不丢角标", async () => {
    // 1. Callout banner rendered ABOVE Qzone with Chinese plugin name
    const callout = page.locator("#actionCepPendingCallout");
    await callout.waitFor({state: "visible"});
    const calloutText = await callout.innerText();
    assert.match(calloutText, /1 个外部插件待确认联动：陪伴地图/);
    assert.match(calloutText, /去确认 ↓/);

    // Verify callout precedes Qzone in DOM order
    const precedes = await page.evaluate(() => {
      const c = document.getElementById("actionCepPendingCallout");
      const q = document.querySelector(".action-qzone");
      return Boolean(c && q && (c.compareDocumentPosition(q) & Node.DOCUMENT_POSITION_FOLLOWING));
    });
    assert.equal(precedes, true, "待确认导引条必须排在 QQ 空间之前");

    // 2. Both left rail AND All Features overlay carry pending badge "1"
    const railBadge = page.locator('#shellNav [data-shell-section="action"] [data-cep-pending-badge]');
    const overlayBadge = page.locator('#navigationList [data-nav-tab="action"] [data-cep-pending-badge]');
    assert.equal(await railBadge.textContent(), "1");
    assert.equal(await overlayBadge.textContent(), "1");

    // 3. Rebuilding nav via CompanionDisplayPreferences.setRailLayout() replays cached badge immediately
    await page.evaluate(() => {
      window.CompanionDisplayPreferences.setRailLayout({hidden: ["mobile"], order: {}});
    });
    assert.equal(await page.locator('#shellNav [data-shell-section="action"] [data-cep-pending-badge]').textContent(), "1",
      "renderShellNavigation() 重建 nav.innerHTML 后必须立刻重放缓存角标");
    assert.equal(await page.locator('#navigationList [data-nav-tab="action"] [data-cep-pending-badge]').textContent(), "1");
    await page.evaluate(() => {
      window.CompanionDisplayPreferences.setRailLayout({hidden: [], order: {}});
    });
  });

  await t.test("<=4 扩展自适应分段卡片 + 智能默认选中待确认扩展 + 去确认脉冲跳转 + 缺 description 优雅兜底", async () => {
    const cards = page.locator(".cep-ext-card");
    assert.equal(await cards.count(), 2);
    // Smart auto-select picked pending 陪伴地图 immediately
    assert.equal(await page.locator('[data-cep-ext-card="astrbot_plugin_map_companion"]').getAttribute("aria-checked"), "true");
    assert.equal(await page.locator(".cep-plugin select").inputValue(), "astrbot_plugin_map_companion");

    const allCardsText = await page.locator(".cep-ext-cards").innerText();
    assert.match(allCardsText, /陪伴地图/);
    assert.match(allCardsText, /待确认/);
    assert.match(allCardsText, /声景笔记/);
    assert.match(allCardsText, /已授权 4\/4/);
    assert.equal(allCardsText.includes("undefined"), false, "缺失 description 时绝不可出现 undefined");

    // Switch to 声景笔记, then click 去确认 ↓ -> auto-selects back to 陪伴地图 and pulses focus
    await page.locator('[data-cep-ext-card="astrbot_plugin_voice_notes"]').click();
    assert.equal(await page.locator(".cep-plugin select").inputValue(), "astrbot_plugin_voice_notes");
    await page.locator("[data-action-cep-jump]").click();
    assert.equal(await page.locator('[data-cep-ext-card="astrbot_plugin_map_companion"]').getAttribute("aria-checked"), "true");
    assert.equal(await page.locator("#cepAuthorizationWorkspace").evaluate(el => el.classList.contains("is-cep-focus-pulse")), true);

    // Keyboard ArrowRight switches card smoothly
    await page.locator('[data-cep-ext-card="astrbot_plugin_map_companion"]').focus();
    await page.keyboard.press("ArrowRight");
    assert.equal(await page.locator('[data-cep-ext-card="astrbot_plugin_voice_notes"]').getAttribute("aria-checked"), "true");
    await page.keyboard.press("ArrowLeft");
    assert.equal(await page.locator('[data-cep-ext-card="astrbot_plugin_map_companion"]').getAttribute("aria-checked"), "true");

    // Grant recommended & save -> callout and BOTH nav badges disappear cleanly!
    await page.getByRole("button", {name: "勾选推荐同频"}).click();
    await page.getByRole("button", {name: "保存授权"}).click();
    await page.waitForFunction(() => document.getElementById("actionCepPendingCallout")?.hidden === true);
    assert.equal(await page.locator('#shellNav [data-shell-section="action"] [data-cep-pending-badge]').count(), 0);
    assert.equal(await page.locator('#navigationList [data-nav-tab="action"] [data-cep-pending-badge]').count(), 0);
  });

  await t.test(">4 扩展触发主题化选择器（桌面 Modal + 移动端 390px Bottom Sheet 搜索/选中/遮罩关闭/零溢出）", async () => {
    await page.evaluate(() => fetch("/test-mode?mode=many"));
    await page.locator("#cepAuthorizationWorkspace").getByRole("button", {name: "重新读取"}).click();
    await page.waitForSelector("[data-cep-picker-mode='sheet']");

    const trigger = page.locator("[data-cep-ext-trigger]");
    assert.match(await trigger.innerText(), /陪伴地图/);
    assert.match(await trigger.innerText(), /共 6/);

    // Desktop modal with search + keyboard ArrowDown/Enter
    await trigger.click();
    const dlg = page.locator("#companionEntityPickerDialog[open]");
    await dlg.waitFor({state: "visible"});
    const search = dlg.locator("[data-ep-search]");
    await search.waitFor({state: "visible"});
    await search.fill("留声机");
    assert.equal(await dlg.locator("[data-ep-option]").count(), 1);
    assert.match(await dlg.locator("[data-ep-option]").first().innerText(), /留声机电台/);
    assert.match(await dlg.locator("[data-ep-option]").first().innerText(), /已断开/);
    await search.press("Enter");
    await page.waitForFunction(() => !document.getElementById("companionEntityPickerDialog")?.open);
    assert.equal(await page.locator(".cep-plugin select").inputValue(), "astrbot_plugin_music_radio");

    // Mobile 390x844 Bottom Sheet geometry, touch target >= 44px, anti-zoom >= 16px, zero horizontal overflow
    await page.setViewportSize({width: 390, height: 844});
    await trigger.click();
    await dlg.waitFor({state: "visible"});
    const mobileMetrics = await page.evaluate(() => {
      const d = document.getElementById("companionEntityPickerDialog");
      const rect = d.getBoundingClientRect();
      const cs = getComputedStyle(d);
      const searchInput = d.querySelector("[data-ep-search]");
      const firstOpt = d.querySelector("[data-ep-option]");
      const handle = d.querySelector(".ep-sheet-handle-bar");
      return {
        bottomGap: Math.abs(window.innerHeight - rect.bottom),
        topLeftRadius: parseFloat(cs.borderTopLeftRadius),
        bottomLeftRadius: parseFloat(cs.borderBottomLeftRadius),
        handleVisible: getComputedStyle(handle).display !== "none",
        searchFontPx: parseFloat(getComputedStyle(searchInput).fontSize),
        optHeight: Math.round(firstOpt.getBoundingClientRect().height),
        overflow: document.documentElement.scrollWidth - window.innerWidth,
      };
    });
    assert.ok(mobileMetrics.bottomGap <= 2, `移动端抽屉应贴底，bottomGap=${mobileMetrics.bottomGap}`);
    assert.ok(mobileMetrics.topLeftRadius >= 16, `顶部圆角应为 --r-xl(20px)，实际 ${mobileMetrics.topLeftRadius}`);
    assert.equal(mobileMetrics.bottomLeftRadius, 0, "底部圆角应为 0");
    assert.equal(mobileMetrics.handleVisible, true, "移动端应显示顶部抓手条");
    assert.ok(mobileMetrics.searchFontPx >= 16, `移动端搜索框字号应 >= 16px 防缩放，实际 ${mobileMetrics.searchFontPx}`);
    assert.ok(mobileMetrics.optHeight >= 44, `移动端选项触区应 >= 44px，实际 ${mobileMetrics.optHeight}`);
    assert.ok(mobileMetrics.overflow <= 0, `390px 移动端不得横向溢出，overflow=${mobileMetrics.overflow}`);

    // Tap scrim closes cleanly
    await page.mouse.click(195, 40);
    await page.waitForFunction(() => !document.getElementById("companionEntityPickerDialog")?.open);
  });

  await t.test("顶栏高频实体选择器（会话窗口 [data-role-window]、切换角色 [data-self-role]、首页舞台角色）全部升级 Bottom Sheet 且保留 select 兼容", async () => {
    await page.setViewportSize({width: 390, height: 844});

    // 1. [data-role-window] on decision page
    await page.evaluate(() => window.navigate("manage", "decision"));
    await page.waitForSelector("[data-role-window-trigger]");
    const winSelectPointer = await page.locator("select[data-role-window]").evaluate(el => getComputedStyle(el).pointerEvents);
    assert.equal(winSelectPointer, "none", "原生 select[data-role-window] 必须 pointer-events:none 防止手机拉起系统白弹窗");
    await page.locator("[data-role-window-trigger]").click();
    const dlg = page.locator("#companionEntityPickerDialog[open]");
    await dlg.waitFor({state: "visible"});
    await dlg.locator('[data-ep-value="group-tea"]').click();
    await page.waitForFunction(() => !document.getElementById("companionEntityPickerDialog")?.open);
    assert.equal(await page.locator("select[data-role-window]").inputValue(), "group-tea");
    assert.match(await page.locator("[data-role-window-trigger]").innerText(), /放学后甜点部/);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));

    // 2. [data-self-role] on governance (Self) page
    await page.evaluate(() => window.navigate("manage", "governance"));
    await page.waitForSelector("[data-self-role-trigger]");
    const selfPointer = await page.locator("select[data-self-role]").evaluate(el => getComputedStyle(el).pointerEvents);
    assert.equal(selfPointer, "none", "原生 select[data-self-role] 必须 pointer-events:none");
    await page.locator("[data-self-role-trigger]").click();
    await dlg.waitFor({state: "visible"});
    await dlg.locator('[data-ep-option]').filter({hasText: "日奈"}).click();
    await page.waitForFunction(() => !document.getElementById("companionEntityPickerDialog")?.open);
    await page.waitForFunction(() => window.CompanionProduct.role()?.role_id === "hina");
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));

    // 3. Home stage role picker (#product-role)
    await page.evaluate(() => window.navigate("life", "home"));
    await page.waitForSelector(".stage-role-picker.is-ep-enhanced");
    await page.locator(".stage-role-picker.is-ep-enhanced").click();
    await dlg.waitFor({state: "visible"});
    await dlg.locator('[data-ep-option]').filter({hasText: "和纱"}).click();
    await page.waitForFunction(() => !document.getElementById("companionEntityPickerDialog")?.open);
    await page.waitForFunction(() => window.CompanionProduct.role()?.role_id === "kazusa");
  });

  await t.test("6 主题 WCAG AA >= 4.5:1 对比度、旧 <dialog> 暗色主题去冷紫泛白、375px 零溢出与 data-motion=off", async () => {
    await page.evaluate(() => fetch("/test-mode?mode=cards"));
    await page.evaluate(() => window.CompanionProduct.choose("priv-kazusa", "kazusa"));
    await page.evaluate(() => window.navigate("manage", "action"));
    await page.waitForSelector("[data-cep-picker-mode='cards']");
    await page.setViewportSize({width: 375, height: 812});

    const themes = ["courtyard", "dawn", "dusk", "night", "walnut", "contrast"];
    for (const theme of themes) {
      await page.evaluate(name => { document.documentElement.dataset.theme = name; }, theme);
      const checks = await page.evaluate(() => {
        const surfaceBg = getComputedStyle(document.documentElement).getPropertyValue("--t-surface-raised").trim();
        const callout = document.getElementById("actionCepPendingCallout");
        const calloutStrong = callout?.querySelector("strong");
        const card = document.querySelector(".cep-ext-card");
        const cardName = card?.querySelector(".cep-ext-name");
        const pill = document.querySelector(".cep-ext-pill--warn");
        const detailDlg = document.getElementById("detailDialog");
        return {
          overflow: document.documentElement.scrollWidth - window.innerWidth,
          surfaceBg,
          calloutBg: callout ? getComputedStyle(callout).backgroundColor : "",
          calloutFg: calloutStrong ? getComputedStyle(calloutStrong).color : "",
          cardBg: card ? getComputedStyle(card).backgroundColor : "",
          cardFg: cardName ? getComputedStyle(cardName).color : "",
          pillBg: pill ? getComputedStyle(pill).backgroundColor : "",
          pillFg: pill ? getComputedStyle(pill).color : "",
          detailDlgBg: detailDlg ? getComputedStyle(detailDlg).backgroundColor : "",
        };
      });
      assert.ok(checks.overflow <= 0, `[${theme}] 375px 出现横向溢出: ${checks.overflow}`);
      const cardRatio = contrastRatio(checks.cardFg, checks.cardBg);
      const pillRatio = contrastRatio(checks.pillFg, checks.pillBg);
      const calloutRatio = contrastRatio(checks.calloutFg, checks.calloutBg);
      assert.ok(cardRatio >= 4.5, `[${theme}] 扩展卡片标题对比度不足 4.5:1: ${cardRatio.toFixed(2)}`);
      assert.ok(pillRatio >= 4.5, `[${theme}] 状态胶囊对比度不足 4.5:1: ${pillRatio.toFixed(2)}`);
      assert.ok(calloutRatio >= 4.5, `[${theme}] 顶部待确认导引条对比度不足 4.5:1: ${calloutRatio.toFixed(2)}`);

      if (theme === "night" || theme === "walnut") {
        const bgRgb = parseRgb(checks.detailDlgBg);
        assert.ok(bgRgb && bgRgb.r < 90 && bgRgb.g < 90 && bgRgb.b < 90,
          `[${theme}] .detail-dialog 应走暗色 --t-surface-raised，不得回退浅冷紫 #fafbff (${checks.detailDlgBg})`);
      }
    }
    // Also verify picker dialog contrast in night & courtyard themes
    await page.evaluate(() => fetch("/test-mode?mode=many"));
    await page.locator("#cepAuthorizationWorkspace").getByRole("button", {name: "重新读取"}).click();
    await page.waitForSelector("[data-cep-ext-trigger]");
    for (const theme of ["courtyard", "night", "walnut", "contrast"]) {
      await page.evaluate(name => { document.documentElement.dataset.theme = name; }, theme);
      await page.locator("[data-cep-ext-trigger]").click();
      await page.waitForSelector("#companionEntityPickerDialog[open]");
      const dlgChecks = await page.evaluate(() => {
        const dlg = document.getElementById("companionEntityPickerDialog");
        const title = dlg.querySelector(".ep-option-title");
        const sheet = dlg.querySelector(".ep-sheet");
        const warnBadge = dlg.querySelector(".ep-badge--warn");
        return {
          sheetBg: getComputedStyle(sheet).backgroundColor,
          titleFg: getComputedStyle(title).color,
          warnBg: warnBadge ? getComputedStyle(warnBadge).backgroundColor : "",
          warnFg: warnBadge ? getComputedStyle(warnBadge).color : "",
          overflow: document.documentElement.scrollWidth - window.innerWidth,
        };
      });
      assert.ok(dlgChecks.overflow <= 0, `[${theme}] Bottom Sheet 375px 横向溢出: ${dlgChecks.overflow}`);
      const titleRatio = contrastRatio(dlgChecks.titleFg, dlgChecks.sheetBg);
      assert.ok(titleRatio >= 4.5, `[${theme}] Bottom Sheet 选项标题对比度不足 4.5:1: ${titleRatio.toFixed(2)}`);
      if (dlgChecks.warnBg) {
        const warnRatio = contrastRatio(dlgChecks.warnFg, dlgChecks.warnBg);
        assert.ok(warnRatio >= 4.5, `[${theme}] Bottom Sheet 待确认标签对比度不足 4.5:1: ${warnRatio.toFixed(2)}`);
      }
      await page.keyboard.press("Escape");
      await page.waitForFunction(() => !document.getElementById("companionEntityPickerDialog")?.open);
    }

    // Verify data-motion="off" disables dialog transition
    await page.evaluate(() => { document.documentElement.dataset.motion = "off"; });
    await page.locator("[data-cep-ext-trigger]").click();
    const dlgTransition = await page.locator("#companionEntityPickerDialog").evaluate(el => getComputedStyle(el).transitionDuration);
    assert.equal(dlgTransition, "0s", "data-motion=off 时抽屉必须 0s 瞬时呈现");
    await page.keyboard.press("Escape");
    await page.evaluate(() => { delete document.documentElement.dataset.motion; });
  });

  await t.test("Wave 9 回归：Bottom Sheet 滑入动效不被覆写、可搜索抽屉零跳动、冷启即现行动角标、切换角色保留图标、弹窗圆角无双焦点框与条纹隔离", async () => {
    // 1. 静态门禁：page-motion.css :where() 排除 .ep-dialog 且无 !important、Lucide 点击防护、入场 Toast 门控、自我聚焦态背景隔离
    const motionCss = stripComments(readPage("page-motion.css"));
    assert.match(motionCss, /:where\(dialog:not\(#detailDialog\):not\(\.detail-dialog\):not\(#searchDialog\):not\(\.ep-dialog\)\)/);
    assert.doesNotMatch(motionCss, /:where\(dialog:not\(#detailDialog\):not\(\.detail-dialog\):not\(#searchDialog\):not\(\.ep-dialog\)\)[\s\S]{0,400}transition-duration:[^;]*!important/);
    const stylesCss = stripComments(readPage("styles.css"));
    assert.match(stylesCss, /button>svg\[data-lucide\][^}]*pointer-events:none/);
    assert.match(stylesCss, /\[data-directory-search\]::-webkit-search-cancel-button/);
    assert.match(stylesCss, /\[data-native-search\]::-webkit-search-cancel-button/);
    assert.match(stylesCss, /\.external-url-dialog\{[^}]*border-radius:var\(--r-lg\)/);
    assert.match(stylesCss, /dialog\{[^}]*border-radius:var\(--r-lg\)/);
    const entranceCss = stripComments(readPage("entrance.css"));
    assert.match(entranceCss, /body\.is-entrance:not\(\.entrance-reveal\)\s+#toast\s*\{[^}]*opacity:\s*0/);
    const shellCss = stripComments(readPage("shell.css"));
    assert.match(shellCss, /#homeShell:has\(#self-panel-questionnaire:not\(\[hidden\]\)\)\s*\{[^}]*background-image:\s*none/);
    const navCss = stripComments(readPage("navigation.css"));
    assert.match(navCss, /@media\(min-width:761px\)\{\.navigation-dialog\{inset:0;margin:auto\}\}/);

    // 2. 移动端 Bottom Sheet 滑入时长(260ms/220ms)与可搜索抽屉稳定高度（打字零纵向跳动）+ 清空按钮 >=44px
    await page.setViewportSize({width: 390, height: 844});
    await page.emulateMedia({reducedMotion: "no-preference"});
    await page.evaluate(() => {
      document.documentElement.dataset.theme = "night";
      document.documentElement.dataset.motion = "full";
      document.body.classList.remove("reduce-motion");
    });
    await page.evaluate(() => fetch("/test-mode?mode=many"));
    await page.evaluate(() => window.navigate("manage", "action"));
    await page.waitForSelector("[data-cep-ext-trigger]");
    await page.evaluate(() => {
      document.documentElement.dataset.motion = "full";
      document.body.classList.remove("reduce-motion");
    });

    const closedMotion = await page.evaluate(() => {
      const d = document.getElementById("companionEntityPickerDialog");
      if (!d) return null;
      const cs = getComputedStyle(d);
      return {transform: cs.transform, dur: cs.transitionDuration};
    });
    await page.locator("[data-cep-ext-trigger]").click();
    const dlg = page.locator("#companionEntityPickerDialog[open]");
    await dlg.waitFor({state: "visible"});
    await page.waitForTimeout(360);
    const sheetCheck = await page.evaluate(() => {
      const d = document.getElementById("companionEntityPickerDialog");
      const bar = d.querySelector("[data-ep-search-bar]");
      const cs = getComputedStyle(d);
      return {
        searchable: d.dataset.epSearchable,
        dur: cs.transitionDuration,
        barTopBefore: Math.round(bar.getBoundingClientRect().top),
      };
    });
    assert.equal(sheetCheck.searchable, "true");
    assert.match(sheetCheck.dur, /0\.26s/, `移动端 Bottom Sheet 打开过渡应为 0.26s，实际 ${sheetCheck.dur}`);
    if (closedMotion) assert.match(closedMotion.dur, /0\.22s/, `移动端关闭过渡应为 0.22s，实际 ${closedMotion.dur}`);

    const searchInput = dlg.locator("[data-ep-search]");
    await searchInput.fill("完全不存在的词");
    await page.waitForTimeout(60);
    const afterFilter = await page.evaluate(() => {
      const d = document.getElementById("companionEntityPickerDialog");
      const bar = d.querySelector("[data-ep-search-bar]");
      const clearBtn = d.querySelector("[data-ep-clear]");
      return {
        barTopAfter: Math.round(bar.getBoundingClientRect().top),
        clearH: Math.round(clearBtn.getBoundingClientRect().height),
      };
    });
    assert.ok(Math.abs(afterFilter.barTopAfter - sheetCheck.barTopBefore) <= 2,
      `可搜索抽屉过滤时搜索条不得跳动: before=${sheetCheck.barTopBefore}, after=${afterFilter.barTopAfter}`);
    assert.ok(afterFilter.clearH >= 44, `移动端抽屉清空按钮触区应 >= 44px，实际 ${afterFilter.clearH}`);
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => !document.getElementById("companionEntityPickerDialog")?.open);

    // 3. 移动端导航角标不压住播放图标，且顶栏角色选择器切换后保留 house + chevron-down 图标 + >=44px 触控高度
    await page.evaluate(() => window.navigate("life", "home"));
    await page.waitForSelector(".stage-role-picker.is-ep-enhanced");
    await page.locator(".stage-role-picker.is-ep-enhanced").click();
    await dlg.waitFor({state: "visible"});
    await dlg.locator("[data-ep-option]").filter({hasText: "日奈"}).click();
    await page.waitForFunction(() => !document.getElementById("companionEntityPickerDialog")?.open);
    await page.waitForFunction(() => window.CompanionProduct.role()?.role_id === "hina");
    const homeChecks = await page.evaluate(() => {
      const picker = document.querySelector("#stageRole .stage-role-picker");
      const houseSvg = picker?.querySelector('svg[data-lucide="house"]');
      const caretSvg = picker?.querySelector('svg[data-lucide="chevron-down"]');
      const pickerRect = picker?.getBoundingClientRect();
      const overlayBtn = document.querySelector(".stage-overlay-button");
      const overlayRect = overlayBtn?.getBoundingClientRect();
      const afterCs = overlayBtn ? getComputedStyle(overlayBtn, "::after") : null;
      const overlayHitH = overlayRect ? Math.round(overlayRect.height + Math.abs(parseFloat(afterCs?.top || "0") || 0) + Math.abs(parseFloat(afterCs?.bottom || "0") || 0)) : 0;
      const overlayHitW = overlayRect ? Math.round(overlayRect.width + Math.abs(parseFloat(afterCs?.left || "0") || 0) + Math.abs(parseFloat(afterCs?.right || "0") || 0)) : 0;
      return {
        hasHouseSvg: Boolean(houseSvg),
        hasCaretSvg: Boolean(caretSvg),
        pickerH: pickerRect ? Math.round(pickerRect.height) : 0,
        overlayHitH,
        overlayHitW,
      };
    });
    assert.equal(homeChecks.hasHouseSvg, true, "切换角色后顶栏必须保留 house 图标");
    assert.equal(homeChecks.hasCaretSvg, true, "切换角色后顶栏必须保留 chevron-down 图标");
    assert.ok(homeChecks.pickerH >= 44, `移动端顶栏角色选择器高度应 >= 44px，实际 ${homeChecks.pickerH}`);
    assert.ok(homeChecks.overlayHitH >= 44 && homeChecks.overlayHitW >= 44,
      `移动端舞台重置按钮 ::after 触控热区应 >= 44×44px，实际 ${homeChecks.overlayHitW}×${homeChecks.overlayHitH}`);

    // 4. 切回和纱 + 校验首页冷启兜底拉取「行动」角标（即使 CompanionCepAuthorization 尚未加载）
    await page.evaluate(async () => {
      await fetch("/test-mode?mode=cards");
      const saved = window.CompanionCepAuthorization;
      window.CompanionCepAuthorization = undefined;
      try {
        window.CompanionProduct.choose("priv-kazusa", "kazusa");
        await window.refreshCepPendingBadge?.(true);
      } finally {
        window.CompanionCepAuthorization = saved;
      }
    });
    await page.waitForFunction(() => {
      const b = document.querySelector('#shellNav [data-shell-section="action"] .shell-cep-badge');
      return b && b.textContent.trim() === "1";
    });
    const badgeClearance = await page.evaluate(() => {
      const link = document.querySelector('#shellNav [data-shell-section="action"]');
      const icon = link?.querySelector("svg");
      const badge = link?.querySelector(".shell-cep-badge");
      if (!icon || !badge) return null;
      const ir = icon.getBoundingClientRect();
      const br = badge.getBoundingClientRect();
      const overlapW = Math.max(0, Math.min(ir.right, br.right) - Math.max(ir.left, br.left));
      const overlapH = Math.max(0, Math.min(ir.bottom, br.bottom) - Math.max(ir.top, br.top));
      return {overlapArea: Math.round(overlapW * overlapH), badgeRight: Math.round(br.right), linkRight: Math.round(link.getBoundingClientRect().right)};
    });
    assert.ok(badgeClearance && badgeClearance.overlapArea <= 8,
      `移动端行动角标不应压住图标: ${JSON.stringify(badgeClearance)}`);

    // 5. .config-path-dialog 圆角(--r-lg=16px)且无双焦点框冲突 + #navigationDialog 桌面端垂直居中
    await page.setViewportSize({width: 1440, height: 900});
    const dialogChecks = await page.evaluate(() => {
      window.showConfigPath({label: "示例设置"}, "runtime.demo", "示例说明");
      const cp = document.querySelector(".config-path-dialog");
      const cpRadius = cp ? parseFloat(getComputedStyle(cp).borderTopLeftRadius) : 0;
      const labelHighlight = Boolean(cp?.querySelector("label.is-search-target"));
      cp?.close();

      const nav = document.getElementById("navigationDialog");
      nav?.showModal?.();
      const nr = nav?.getBoundingClientRect();
      const centerDiff = nr ? Math.abs((nr.top + nr.bottom) / 2 - window.innerHeight / 2) : 999;
      nav?.close?.();
      return {cpRadius, labelHighlight, centerDiff: Math.round(centerDiff)};
    });
    assert.equal(dialogChecks.cpRadius, 16, `.config-path-dialog 圆角应为 --r-lg (16px)，实际 ${dialogChecks.cpRadius}`);
    assert.equal(dialogChecks.labelHighlight, false, ".config-path-dialog 打开聚焦时不应叠加 label.is-search-target 双焦点框");
    assert.ok(dialogChecks.centerDiff <= 20, `桌面端 #navigationDialog 应垂直居中，偏差 ${dialogChecks.centerDiff}px`);
  });

  assert.deepEqual(errors, [], `不应有未捕获页面错误: ${errors.join("; ")}`);
});
