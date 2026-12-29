"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const {readAllBundledCss} = require("./page-styles.cjs");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const readRel = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf8");

test("CSS/JS modal contract: zero body:has(dialog[open]) overflow-lock and zero top-layer ::backdrop blur", () => {
  const bundleCss = readAllBundledCss();
  const stylesCss = readPage("styles.css");
  const themeSkins = readPage("theme-skins.css");
  const appJs = readPage("app.js");

  assert.match(stylesCss, /html:has\(dialog\[open\]\)\{overflow:hidden;overscroll-behavior:none\}/);
  assert.doesNotMatch(bundleCss, /body:has\(dialog\[open\]\)\s*\{[^}]*overflow\s*:\s*hidden/);
  assert.doesNotMatch(bundleCss, /::backdrop\s*\{[^}]*backdrop-filter\s*:/);
  assert.doesNotMatch(themeSkins, /#homeShell\s*\{[^}]*background-attachment\s*:\s*fixed/);
  assert.match(appJs, /focus\(\s*\{\s*preventScroll\s*:\s*true\s*\}\s*\)/);
  for (const sub of ["关系与权限", "关系与记忆", "宿主管理", "人物设定工坊"]) {
    const cssPath = path.join(ROOT, "pages", sub, "style.css");
    if (fs.existsSync(cssPath)) {
      const subCss = fs.readFileSync(cssPath, "utf8");
      assert.doesNotMatch(subCss, /dialog::backdrop\s*\{[^}]*backdrop-filter\s*:/, `${sub}/style.css must not blur ::backdrop`);
    }
  }
});

test("Locators & Cross-Plugin Deep Links: new & rescued controls have cottageControl=true and zero hostConfigHint", () => {
  const win = {
    document: { hidden: false, body: { classList: { contains: () => false } } },
    CompanionProduct: { scopeKey: () => "t" },
    CompanionWorkbench: { escapeHTML: s => String(s ?? "") },
    CompanionSearchRegistry: null,
  };
  const ctx = vm.createContext({ window: win, globalThis: win, console, Set, Map, Array, Object, String, Number, Boolean, RegExp, Math, JSON });
  ctx.window = win;
  vm.runInContext(readPage("search-engine.js"), ctx, { filename: "search-engine.js" });
  const reg = win.CompanionSearchRegistry;

  const directCottagePaths = [
    ["runtime", "async_subagent_max_steps"],
    ["runtime", "async_subagent_research_enabled"],
    ["runtime", "async_subagent_max_concurrent"],
    ["runtime", "async_subagent_timeout_seconds"],
    ["runtime", "pre_first_token_steering_enabled"],
    ["model", "thinking_empty_reply_continuation_enabled"],
    ["trim_historical_reasoning", "trim_historical_reasoning"],
    ["trim_signed_historical_reasoning", "trim_signed_historical_reasoning"],
    ["keep_recent_reasoning_turns", "keep_recent_reasoning_turns"],
    ["media", "layered_image_decay_enabled"],
    ["media", "layered_image_active_max_edge"],
    ["private_debounce_semantic", "threshold"],
    ["private_debounce_semantic", "maximum_wait_ms"],
    ["private_debounce_semantic", "inference_timeout_ms"],
    ["private_debounce_semantic", "model_dir"],
    ["qq_pre_reply_reaction", "enabled"],
    ["qq_pre_reply_reaction", "clear_after_reply"],
    ["qq_emoji_react", "max_per_turn"],
    ["qq_emoji_react", "max_per_message"],
    ["runtime", "tool_result_compaction_preset"],
    ["runtime", "group_natural_view_without_laya_enabled"],
  ];

  for (const [section, field] of directCottagePaths) {
    const fullPath = section === field ? field : `${section}.${field}`;
    const loc = reg.pluginConfigLocation({ section, field, path: fullPath });
    assert.ok(loc, `missing pluginConfigLocation for ${fullPath}`);
    assert.equal(loc.cottageControl, true, `${fullPath} must be marked cottageControl=true`);
    assert.equal(loc.hostConfigHint, undefined, `${fullPath} must NOT fall back to hostConfigHint dead-end`);
  }

  // Verify app.js openNativeConfig wires cross-plugin deep links & non-blocking banner
  const appJs = readPage("app.js");
  assert.match(appJs, /astrbot_plugin_memory_companion[\s\S]{0,80}记忆面板/);
  assert.match(appJs, /astrbot_plugin_map_companion[\s\S]{0,80}陪伴地图/);
  assert.match(appJs, /navigatePluginView/);
  assert.match(appJs, /showGlobalConfigBanner/);
});

test("UX guards: host draft-state guard, IME isComposing, zero lookbehind, and dead module pruning", () => {
  const productJs = readPage("product-page.js");
  // prevTab captured BEFORE Object.assign(previous, context)
  assert.match(productJs, /const prevTab = previous\.tab;[\s\S]{0,400}const tabChanged = context\.kind === "designer" && prevTab !== context\.tab;/);
  // draft-state accepts both identity and host workspaces
  assert.match(productJs, /if\s*\(\s*\["identity"\s*,\s*"host"\]\.includes\(context\.kind\)\s*\)\s*context\.draft\s*=\s*message\.draft;/);

  // IME isComposing guards across all affected modules
  for (const file of [
    "maintenance-page.js",
    "layers-page.js",
    "image-materials-page.js",
    "models-page.js",
    "pricing-workbench.js",
    "legacy-migration-wizard.js",
  ]) {
    const src = readPage(file);
    assert.match(src, /event\.isComposing/, `${file} must guard IME composition with event.isComposing`);
  }

  // Zero lookbehind regex in home-sidebar.js and 人物设定工坊/app.js
  const sidebarJs = readPage("home-sidebar.js");
  assert.doesNotMatch(sidebarJs, /\(\?<[=!]/, "home-sidebar.js must not use ES2018 lookbehind regex");
  const workshopJs = readRel("pages", "人物设定工坊", "app.js");
  assert.doesNotMatch(workshopJs, /\(\?<[=!]/, "人物设定工坊/app.js must not use ES2018 lookbehind regex");

  // Dead modules pruned
  assert.equal(fs.existsSync(path.join(PAGE_DIR, "care-page.js")), false);
  assert.equal(fs.existsSync(path.join(PAGE_DIR, "care.css")), false);
});

test("Headless Chromium E2E: Search, Preset, and Detail modals preserve railTop=0, scrollY, 0 double-dialogs, and 0 console errors", async () => {
  const { chromium } = require("playwright");

  const mimeTypes = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
  };

  const server = http.createServer((req, res) => {
    const urlPath = decodeURIComponent((req.url || "/").split("?")[0]);
    if (urlPath === "/favicon.ico") { res.writeHead(204); res.end(); return; }
    if (urlPath === "/api/plugin/page/bridge-sdk.js") {
      res.writeHead(200, { "Content-Type": "application/javascript; charset=utf-8" });
      res.end(`
        window.AstrBotPluginPage = {
          ready: async () => ({ pluginName: "astrbot_plugin_private_companion", supportsConfigNavigation: true }),
          apiGet: async (route) => {
            if (route === "catalog") return { status: "ok", data: { accounts_api: "/astrbot_plugin_private_companion/accounts", targets: [{ target_id: "t1", bot_id: "b1", scope_kind: "private", participant_id: "u1", display_name: "测试好友", account_name: "主账号", roles: [{ role_id: "r1", role_name: "测试角色", reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply", config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config", state_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/state", model_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/model" }] }] } };
            if (route.endsWith("/reply")) return { status: "ok", data: { edit_token: "rt1", configuration_layer: "role", settings: { prompt_minimal_persona_mode: false, reply_quote_enabled: false, reply_quote_policy: "classic", group_auto_quote_policy: "auto" }, fields: { prompt_minimal_persona_mode: {}, reply_quote_enabled: {}, reply_quote_policy: {}, group_auto_quote_policy: {} } } };
            if (route.endsWith("/config")) return { status: "ok", data: { sections: { life: { edit_token: "lt1", settings: { rest_sleep_action: "defer_15m" }, fields: { rest_sleep_action: {} } }, "expression.learning": { edit_token: "et1", settings: { mmr_diversity_enabled: false }, fields: { mmr_diversity_enabled: {} } } } } };
            if (route.endsWith("/state")) return { status: "ok", data: { edit_token: "st1", role_edit_token: "st1", settings: { planning_density: "sparse", state_projection_style: "structured" }, state: { values: { energy: 80, mood: "平静", health: "良好" } } } };
            if (route.endsWith("/model/laya")) return { status: "ok", data: { revision: 1, enabled: true, lane_isolation_enabled: true, turn_intent_bundle_enabled: true } };
            if (route === "host-options") return { status: "ok", data: { edit_tokens: { model_runtime: "mt1", group_tool_budget: "bt1" }, model_runtime: { pre_first_token_steering_enabled: true }, group_tool_budget: { tool_result_compaction_preset: "conservative_lossless" } } };
            if (route === "page/display-preferences") return { status: "ok", data: { preferences: {} } };
            if (route === "page/browser-preferences") return { status: "ok", data: { preferences: {} } };
            if (route === "brand-icon") return { status: "ok", data: { custom: false } };
            if (route === "search/catalog") return { status: "ok", data: { plugin_config: [], native_extensions: [] } };
            return { status: "ok", data: {} };
          },
          apiPost: async () => ({ status: "ok", data: { ok: true } }),
          navigatePluginView: async () => ({ ok: true }),
          navigatePluginConfig: async () => ({ ok: true }),
        };
      `);
      return;
    }
    const rel = urlPath === "/" ? "index.html" : urlPath.replace(/^\/+/, "");
    const filePath = path.resolve(PAGE_DIR, rel);
    if (!filePath.startsWith(PAGE_DIR) || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      res.writeHead(404);
      res.end("not found");
      return;
    }
    const ext = path.extname(filePath).toLowerCase();
    res.writeHead(200, { "Content-Type": mimeTypes[ext] || "application/octet-stream" });
    res.end(fs.readFileSync(filePath));
  });

  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const port = server.address().port;
  const chromePath = [
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  ].find(p => fs.existsSync(p));

  const browser = await chromium.launch({
    headless: true,
    ...(chromePath ? { executablePath: chromePath } : {}),
  });

  try {
    const context = await browser.newContext({ viewport: { width: 1366, height: 820 } });
    const page = await context.newPage();
    const pageErrors = [];
    const consoleErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));
    page.on("console", msg => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto(`http://127.0.0.1:${port}/index.html`, { waitUntil: "networkidle" });
    await page.waitForTimeout(450);

    // Ensure tall scrollable page INSIDE #homeShell so sticky .shell-rail stays pinned
    await page.evaluate(() => {
      const host = document.querySelector("#shellPanel, .shell-body, #homeShell") || document.body;
      const spacer = document.createElement("div");
      spacer.id = "modalScrollTestSpacer";
      spacer.style.height = "1800px";
      host.appendChild(spacer);
      window.scrollTo(0, 420);
    });
    await page.waitForTimeout(100);

    const beforeScroll = await page.evaluate(() => ({
      scrollY: Math.round(window.scrollY),
      railTop: Math.round(document.querySelector(".shell-rail, .rail")?.getBoundingClientRect?.().top ?? -999),
    }));
    assert.ok(beforeScroll.scrollY >= 380, `expected scrolled page, got scrollY=${beforeScroll.scrollY}`);
    assert.equal(beforeScroll.railTop, 0, `railTop must be 0 before opening modal, got ${beforeScroll.railTop}`);

    // 1. Open Search dialog via Ctrl+K shortcut while scrolled halfway down the page
    await page.keyboard.press("Control+k");
    await page.waitForSelector("#searchDialog[open]", { timeout: 3000 });
    await page.waitForTimeout(200);

    const duringSearch = await page.evaluate(() => {
      const rail = document.querySelector(".shell-rail, .rail");
      const home = document.querySelector("#homeShell");
      const openDialogs = document.querySelectorAll("dialog[open]").length;
      const bodyOverflow = getComputedStyle(document.body).overflow;
      return {
        scrollY: Math.round(window.scrollY),
        railTop: Math.round(rail?.getBoundingClientRect?.().top ?? -999),
        homeOpacity: Number(getComputedStyle(home).opacity),
        homeBgAttach: getComputedStyle(home).backgroundAttachment,
        openDialogs,
        bodyOverflow,
      };
    });
    assert.equal(duringSearch.railTop, 0, `railTop must remain 0 during Search dialog, got ${duringSearch.railTop}`);
    assert.ok(Math.abs(duringSearch.scrollY - beforeScroll.scrollY) <= 4, `scrollY shifted during Search dialog: ${beforeScroll.scrollY} -> ${duringSearch.scrollY}`);
    assert.equal(duringSearch.openDialogs, 1, "exactly 1 dialog open for Search");
    assert.notEqual(duringSearch.bodyOverflow, "hidden", "body must NOT become overflow:hidden when dialog opens");
    assert.equal(duringSearch.homeOpacity, 1, "#homeShell must remain fully visible behind modal scrim");
    assert.notEqual(duringSearch.homeBgAttach, "fixed", "#homeShell must not use background-attachment:fixed");

    // 2. Open Preset Upgrade modal while Search is open -> MUST close Search first (0 double-dialogs!)
    await page.evaluate(() => {
      const searchDlg = document.getElementById("searchDialog");
      if (searchDlg?.open) searchDlg.close();
      void window.CompanionExperiencePresets?.openExperiencePresetDialog?.("natural_upgraded");
    });
    await page.waitForSelector(".qs-exp-dialog[open]", { timeout: 5000 });
    await page.waitForTimeout(200);

    const duringExp = await page.evaluate(() => {
      const rail = document.querySelector(".shell-rail, .rail");
      const openDialogs = document.querySelectorAll("dialog[open]").length;
      return {
        scrollY: Math.round(window.scrollY),
        railTop: Math.round(rail?.getBoundingClientRect?.().top ?? -999),
        openDialogs,
        expOpen: Boolean(document.querySelector(".qs-exp-dialog[open]")),
      };
    });
    assert.equal(duringExp.expOpen, true, "Lingdong Upgrade modal must be open");
    assert.equal(duringExp.openDialogs, 1, "ZERO double-stacked <dialog open> allowed");
    assert.equal(duringExp.railTop, 0, `railTop must stay 0 during Lingdong Upgrade modal, got ${duringExp.railTop}`);
    assert.ok(Math.abs(duringExp.scrollY - beforeScroll.scrollY) <= 4, `scrollY shifted during Lingdong Upgrade modal: ${beforeScroll.scrollY} -> ${duringExp.scrollY}`);

    // Close Lingdong Upgrade modal via Escape
    await page.keyboard.press("Escape");
    await page.waitForTimeout(200);

    // 3. Open Detail/Path modal and verify railTop=0, scrollY intact, 0 double-dialogs
    await page.evaluate(() => {
      const dlg = document.getElementById("detailDialog");
      const content = document.getElementById("dialogContent");
      if (content) content.innerHTML = '<div class="dialog-head"><h2 id="dialogTitle">配置路径</h2></div><div class="dialog-body"><p>验证背景不消失</p></div>';
      dlg?.showModal?.();
    });
    await page.waitForTimeout(150);
    const duringDetail = await page.evaluate(() => ({
      scrollY: Math.round(window.scrollY),
      railTop: Math.round(document.querySelector(".shell-rail, .rail")?.getBoundingClientRect?.().top ?? -999),
      openDialogs: document.querySelectorAll("dialog[open]").length,
    }));
    assert.equal(duringDetail.openDialogs, 1);
    assert.equal(duringDetail.railTop, 0);
    assert.ok(Math.abs(duringDetail.scrollY - beforeScroll.scrollY) <= 4);

    await page.keyboard.press("Escape");
    await page.waitForTimeout(150);

    const afterClose = await page.evaluate(() => ({
      scrollY: Math.round(window.scrollY),
      railTop: Math.round(document.querySelector(".shell-rail, .rail")?.getBoundingClientRect?.().top ?? -999),
      openDialogs: document.querySelectorAll("dialog[open]").length,
    }));
    assert.equal(afterClose.openDialogs, 0);
    assert.equal(afterClose.railTop, 0);
    assert.ok(Math.abs(afterClose.scrollY - beforeScroll.scrollY) <= 4);

    assert.deepEqual(pageErrors, [], `unexpected pageerror: ${pageErrors.join("; ")}`);
    const realConsoleErrors = consoleErrors.filter(m => !/favicon\.ico/i.test(m));
    assert.deepEqual(realConsoleErrors, [], `unexpected console.error: ${realConsoleErrors.join("; ")}`);
  } finally {
    await browser.close();
    server.closeAllConnections?.();
    await new Promise(resolve => server.close(resolve));
  }
});
