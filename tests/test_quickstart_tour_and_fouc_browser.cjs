/* 真实 Chromium (Playwright) 端到端验收：
 *   1. 4 步极速开箱向导完整交互流程 + 开始使用 Bento 就绪体检卡片 + 0 重复精简开关
 *   2. 交互式导览在 1280×800 与 375×812 视口下防截断、按钮 100% 可见、Escape 不误退
 *   3. 品牌图标首帧零白闪（冷启动中性占位不闪默认屋标 + 热刷新首帧即显自定义图且 0 DOM 重写）
 *   4. 夜间主题首帧动态 <meta name="color-scheme"> 与暗底联动（消灭夜间滚动条闪白）+ 运行时切换同步
 *   5. 1280×800 与 375×812 零横向溢出、零 pageerror
 *
 * 用 node --test tests/test_quickstart_tour_and_fouc_browser.cjs 运行。 */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const PAGE_ROOT = path.join(__dirname, "..", "pages", "陪伴小屋");
const read = name => fs.readFileSync(path.join(PAGE_ROOT, name), "utf8");
const SAMPLE_PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg==";

function createServer(state) {
  const mimeTypes = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".webp": "image/webp",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
  };

  return http.createServer(async (req, res) => {
    const urlObj = new URL(req.url, "http://127.0.0.1");
    const pathname = decodeURIComponent(urlObj.pathname);

    if (pathname === "/rpc") {
      let raw = "";
      for await (const chunk of req) raw += chunk;
      const { method, endpoint, params } = JSON.parse(raw || "{}");
      res.setHeader("Content-Type", "application/json; charset=utf-8");

      if (endpoint === "brand-icon/meta" && state.brandDelayMs > 0) {
        await new Promise(r => setTimeout(r, state.brandDelayMs));
      }
      if (endpoint === "page/performance-mode") {
        res.end(JSON.stringify({ status: "ok", data: { enabled: false, profile: "balanced" } }));
        return;
      }
      if (endpoint === "page/display-preferences") {
        if (method === "POST") state.savedPrefs = params || state.savedPrefs;
        res.end(JSON.stringify({ status: "ok", data: { preferences: state.savedPrefs } }));
        return;
      }
      if (endpoint === "page/browser-preferences") {
        res.end(JSON.stringify({ status: "ok", data: { preferences: {} } }));
        return;
      }
      if (endpoint === "page/hint-preferences") {
        res.end(JSON.stringify({ status: "ok", data: { dismissedHints: { memoryCompanion: false, wikiNotice: true } } }));
        return;
      }
      if (endpoint === "brand-icon/meta") {
        res.end(JSON.stringify({
          status: "ok",
          data: state.brandMeta || { custom: false, updated_at: "", mime: "", size: 0, url: "", data_url: "" },
        }));
        return;
      }
      if (endpoint === "integration/manifest") {
        res.end(JSON.stringify({ status: "ok", data: { extensions: [], providers: [] } }));
        return;
      }
      if (endpoint === "page/targets") {
        res.end(JSON.stringify({
          status: "ok",
          data: {
            installation_id: "inst-e2e",
            operator_id: "admin",
            bots: [{ bot_id: "bot-1", label: "主账号" }],
            targets: [{
              target_id: "t-private-1",
              bot_id: "bot-1",
              platform_id: "onebot",
              account_id: "10001",
              participant_id: "20002",
              scope_kind: "private",
              display_name: "核心管理员",
              roles: [{
                role_id: "role-1",
                role_name: "林晚",
                persona_ids: ["persona-1"],
                config_api: "/astrbot_plugin_private_companion/targets/t-private-1/roles/role-1/config",
                reply_api: "/astrbot_plugin_private_companion/targets/t-private-1/roles/role-1/reply",
              }],
            }],
          },
        }));
        return;
      }
      if (endpoint === "setup/status") {
        res.end(JSON.stringify({
          status: "ok",
          data: {
            step: "complete",
            ready: true,
            prepared: true,
            binding_confirmed: true,
            completed: ["binding", "model", "knowledge", "relationships", "proactive", "life", "group"],
            skipped: [],
            binding: { bound: true, confirmed: true, pending: false, platform_id: "onebot", account_id: "10001", participant_id: "20002", display_name: "核心管理员", role_id: "role-1" },
            model: {
              provider_id: state.providerId || "claude-main",
              configured_provider_id: state.providerId || "claude-main",
              fallback_provider_id: "deepseek-backup",
              fallback_provider_ids: ["deepseek-backup", "gemini-backup"],
              providers: [
                { id: "claude-main", name: "claude-main", model: "claude-sonnet", capabilities: ["text", "image"] },
                { id: "deepseek-backup", name: "deepseek-backup", model: "deepseek-chat", capabilities: ["text"] },
                { id: "gemini-backup", name: "gemini-backup", model: "gemini-2.5", capabilities: ["text", "image"] },
              ],
              primary_supports_vision: true,
              vision_providers: [],
            },
            profile_summary: {
              loaded: true,
              role_name: state.roleName || "林晚",
              default_nickname: state.nickname || "阿明",
              avatar_data_url: SAMPLE_PNG,
              has_avatar: true,
              role_name_limit: 80,
              nickname_limit: 100,
            },
            preset_summary: {
              loaded: true,
              proactive: {
                enabled: true,
                automatic_enabled: true,
                proactive_intensity_preset: "balanced",
                max_contacts_24h: 12,
                quiet_enabled: true,
                quiet_start: "23:00",
                quiet_end: "08:00",
              },
              group_participation: {
                enable_group_social_context: true,
                enable_group_interjection: false,
              },
            },
            memory_companion: { state: "connected", hint_dismissed: false },
            capabilities: {
              image: { ready: true, state: "ok", label: "已就绪 · NAI-V4", detail: "NAI-V4" },
              voice: { ready: true, state: "ok", label: "已就绪 · FishTTS", detail: "FishTTS" },
              laya: { ready: true, state: "ok", label: "已就绪 · AstrBot 原生", detail: "AstrBot 原生" },
            },
            host: { accepting: true },
          },
        }));
        return;
      }
      if (endpoint === "setup/model") {
        state.providerId = params?.provider_id || state.providerId;
        state.modelSaves.push(params);
        res.end(JSON.stringify({ status: "ok", data: { provider_id: state.providerId } }));
        return;
      }
      if (endpoint === "setup/profile") {
        res.end(JSON.stringify({
          status: "ok",
          data: {
            role_profile: { edit_token: "tok-setup-role", settings: { name: state.roleName } },
            relationship_profile: { edit_token: "tok-setup-rel", settings: { default_nickname: state.nickname } },
          },
        }));
        return;
      }
      if (endpoint === "setup/profile/save") {
        state.configWrites.push(params);
        if (params?.target === "role_profile" && params?.changes?.name) state.roleName = params.changes.name;
        if (params?.target === "relationship_profile" && params?.changes?.default_nickname) state.nickname = params.changes.default_nickname;
        res.end(JSON.stringify({ status: "ok", data: { saved: true } }));
        return;
      }
      if (endpoint === "setup/health") {
        res.end(JSON.stringify({
          status: "ok",
          data: {
            can_finish: true,
            checks: [
              { id: "binding", label: "核心管理员窗口", status: "ok", summary: "已绑定核心私聊窗口" },
              { id: "model", label: "陪伴主模型", status: "ok", summary: "已配置 claude-main" },
              { id: "memory", label: "长期记忆搭档", status: "ok", summary: "已连接 我会牢牢记住你" },
              { id: "proactive", label: "主动陪伴开关", status: "ok", summary: "私聊主动联系已开启" },
            ],
          },
        }));
        return;
      }
      if (endpoint.endsWith("/config") && method === "GET") {
        const sec = params?.sections || "proactive.contact";
        res.end(JSON.stringify({
          status: "ok",
          data: {
            sections: {
              [sec]: {
                edit_token: `tok-${sec}`,
                values: sec === "role_profile" ? { name: state.roleName }
                  : sec === "relationship_profile" ? { default_nickname: state.nickname }
                  : { enabled: true, automatic_enabled: true, proactive_intensity_preset: "balanced", max_contacts_24h: 12, quiet_enabled: true, quiet_start: "23:00", quiet_end: "08:00" },
                fields: sec === "proactive.contact"
                  ? {
                      enabled: { kind: "boolean", default: true },
                      automatic_enabled: { kind: "boolean", default: true },
                      proactive_intensity_preset: { kind: "text", default: "balanced" },
                      max_contacts_24h: { kind: "integer", minimum: 1, maximum: 24, default: 6 },
                      quiet_enabled: { kind: "boolean", default: true },
                      quiet_start: { kind: "text", default: "23:00" },
                      quiet_end: { kind: "text", default: "08:00" },
                    }
                  : {},
                layers: ["installation", "role", "window"],
                write_layer: "installation",
                provenance: {},
              },
            },
            section_errors: {},
          },
        }));
        return;
      }
      if (endpoint.endsWith("/configure") && method === "POST") {
        state.configWrites.push(params);
        if (params?.section === "role_profile" && params?.changes?.name) state.roleName = params.changes.name;
        if (params?.section === "relationship_profile" && params?.changes?.default_nickname) state.nickname = params.changes.default_nickname;
        res.end(JSON.stringify({ status: "ok", data: { result: { saved: true } } }));
        return;
      }
      res.end(JSON.stringify({ status: "ok", data: {} }));
      return;
    }

    if (pathname === "/api/plugin/page/bridge-sdk.js") {
      res.setHeader("Content-Type", "application/javascript; charset=utf-8");
      res.end(`
        window.AstrBotPluginPage = {
          async ready() { return { pluginName: "astrbot_plugin_private_companion" }; },
          apiGet(endpoint, params) {
            return fetch("/rpc", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ method: "GET", endpoint, params: params || {} }),
            }).then(r => r.json());
          },
          apiPost(endpoint, params) {
            return fetch("/rpc", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ method: "POST", endpoint, params: params || {} }),
            }).then(r => r.json());
          },
          onContext() { return () => {}; },
        };
      `);
      return;
    }

    if (pathname === "/assets/voxel-room.js") {
      res.setHeader("Content-Type", "application/javascript; charset=utf-8");
      res.end(`
        window.createVoxelRoom = () => ({
          setLight() {}, setMood() {}, setWeather() {}, setActivity() {}, setRoomTheme() {},
          setFurniture() {}, setOutfit() {}, resize() {}, dispose() {}, resetCamera() {},
          onReady(cb) { if (typeof cb === "function") setTimeout(cb, 0); },
        });
      `);
      return;
    }

    const rel = pathname === "/" ? "index.html" : pathname.replace(/^\/+/, "");
    const abs = path.resolve(PAGE_ROOT, rel);
    if (!abs.startsWith(PAGE_ROOT) || !fs.existsSync(abs) || !fs.statSync(abs).isFile()) {
      res.statusCode = 404;
      res.end("not found");
      return;
    }
    const ext = path.extname(abs).toLowerCase();
    res.setHeader("Content-Type", mimeTypes[ext] || "application/octet-stream");
    if (rel === "index.html") {
      let html = read("index.html");
      html = html.replace("</head>", '<script src="/api/plugin/page/bridge-sdk.js"></script></head>');
      res.end(html);
      return;
    }
    res.end(fs.readFileSync(abs));
  });
}

test("Playwright 实机验证：品牌图标首帧零闪、夜间 color-scheme 首帧联动、4 步向导、防截断导览与 1280/375px 零溢出", { skip: !chromium }, async t => {
  const state = {
    brandDelayMs: 320,
    brandMeta: {
      custom: true,
      updated_at: "2026-12-06T00:00:00+00:00",
      mime: "image/png",
      size: 2048,
      url: "/astrbot_plugin_private_companion/brand-icon?v=1",
      data_url: SAMPLE_PNG,
    },
    savedPrefs: null,
    providerId: "claude-main",
    roleName: "林晚",
    nickname: "阿明",
    modelSaves: [],
    configWrites: [],
  };
  const server = createServer(state);
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const baseUrl = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ headless: true });

  try {
    // 1. Night theme first-paint zero white scrollbar flash + Cold brand icon zero default-icon flash
    const nightCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const nightPage = await nightCtx.newPage();
    const nightErrors = [];
    nightPage.on("pageerror", err => nightErrors.push(String(err)));
    await nightPage.addInitScript(() => {
      try {
        localStorage.setItem("companion-v2-theme", "night");
        localStorage.removeItem("companion-v2-brand-icon-cache");
      } catch (_) {}
      window.__firstPaintSnap = null;
      document.addEventListener("DOMContentLoaded", () => {
        const root = document.documentElement;
        const csMeta = document.querySelector('meta[name="color-scheme"]');
        const tcMeta = document.querySelector('meta[name="theme-color"]');
        const defaultSvg = document.querySelector("#railBrand .brand-symbol > svg, #railBrand .brand-symbol > [data-lucide]");
        window.__firstPaintSnap = {
          theme: root.dataset.theme,
          colorSchemeMeta: csMeta?.getAttribute("content"),
          themeColorMeta: tcMeta?.getAttribute("content"),
          inlineColorScheme: root.style.colorScheme,
          computedColorScheme: getComputedStyle(root).colorScheme,
          computedBg: getComputedStyle(root).backgroundColor,
          brandState: root.dataset.brandIconState,
          defaultIconOpacity: defaultSvg ? getComputedStyle(defaultSvg).opacity : "none",
        };
      });
    });

    await nightPage.goto(baseUrl + "/", { waitUntil: "domcontentloaded" });
    const coldSnap = await nightPage.evaluate(() => window.__firstPaintSnap);
    assert.equal(coldSnap.theme, "night");
    assert.equal(coldSnap.colorSchemeMeta, "dark", "夜间主题首帧 <meta name=color-scheme> 必须立即为 dark");
    assert.equal(coldSnap.themeColorMeta, "#15171f", "夜间主题首帧 <meta name=theme-color> 必须立即为 #15171f");
    assert.equal(coldSnap.inlineColorScheme, "dark");
    assert.match(coldSnap.computedColorScheme, /dark/, "夜间主题首帧计算 color-scheme 必须为 dark（防滚动条闪白）");
    assert.equal(coldSnap.computedBg, "rgb(21, 23, 31)", "夜间主题首帧 html 底色必须为深色 #15171f");
    assert.equal(coldSnap.brandState, "loading", "冷启动无缓存时品牌图标必须处于中性 loading 状态");
    assert.equal(coldSnap.defaultIconOpacity, "0", "冷启动未就绪前默认小屋图标必须隐藏（零默认图标闪现）");

    // Wait for delayed brand-icon/meta to settle and verify custom icon appears & caches
    await nightPage.waitForFunction(() => document.documentElement.dataset.brandIconState === "custom", { timeout: 5000 });
    const cachedAfterCold = await nightPage.evaluate(() => JSON.parse(localStorage.getItem("companion-v2-brand-icon-cache") || "null"));
    assert.equal(cachedAfterCold?.state, "custom");
    assert.equal(cachedAfterCold?.src, SAMPLE_PNG);

    // Runtime theme switch: night -> courtyard updates meta dynamically
    await nightPage.evaluate(() => window.CompanionProduct?.setTheme?.("courtyard"));
    const lightMeta = await nightPage.evaluate(() => ({
      cs: document.querySelector('meta[name="color-scheme"]')?.getAttribute("content"),
      tc: document.querySelector('meta[name="theme-color"]')?.getAttribute("content"),
      styleCs: document.documentElement.style.colorScheme,
    }));
    assert.equal(lightMeta.cs, "light");
    assert.equal(lightMeta.tc, "#eef3ec");
    assert.equal(lightMeta.styleCs, "light");
    assert.deepEqual(nightErrors, []);

    // 2. Warm reload: cached custom brand icon renders on frame 0 with 0 DOM churn when server matches
    const warmPage = await nightCtx.newPage();
    const warmErrors = [];
    warmPage.on("pageerror", err => warmErrors.push(String(err)));
    await warmPage.addInitScript(() => {
      window.__warmSnap = null;
      window.__brandSrcMutations = 0;
      document.addEventListener("DOMContentLoaded", () => {
        const sym = document.querySelector("#railBrand .brand-symbol");
        const img = sym?.querySelector("img.brand-symbol-img");
        window.__warmSnap = {
          brandState: document.documentElement.dataset.brandIconState,
          hasImgImmediately: Boolean(img),
          imgSrc: img?.getAttribute("src") || "",
          hasDefaultSvg: Boolean(sym?.querySelector(":scope > svg, :scope > [data-lucide]")),
        };
        if (sym) {
          const obs = new MutationObserver(records => {
            for (const rec of records) {
              if (rec.type === "attributes" && rec.attributeName === "src") window.__brandSrcMutations++;
              for (const added of rec.addedNodes || []) {
                if (added.tagName === "IMG") window.__brandSrcMutations++;
              }
            }
          });
          obs.observe(sym, { childList: true, subtree: true, attributes: true, attributeFilter: ["src"] });
        }
      });
    });
    await warmPage.goto(baseUrl + "/", { waitUntil: "domcontentloaded" });
    const warmSnap = await warmPage.evaluate(() => window.__warmSnap);
    assert.equal(warmSnap.brandState, "custom", "热刷新首帧即进入 custom 状态");
    assert.equal(warmSnap.hasImgImmediately, true, "热刷新首帧即已同步绘出自定义品牌图标");
    assert.equal(warmSnap.imgSrc, SAMPLE_PNG);
    assert.equal(warmSnap.hasDefaultSvg, false, "热刷新绝不闪出默认小屋图标");

    await warmPage.waitForTimeout(state.brandDelayMs + 250);
    const mutations = await warmPage.evaluate(() => window.__brandSrcMutations);
    assert.equal(mutations, 0, "服务端返回相同图标时 0 次 img 重写（绝对零闪烁）");
    assert.deepEqual(warmErrors, []);
    await nightCtx.close();

    // 3. 4-step Quickstart Wizard, Interactive Tour anti-clipping, 3-part glossary, and 1280/375px zero overflow
    state.brandDelayMs = 0;
    for (const vp of [{ width: 1280, height: 800 }, { width: 375, height: 812 }]) {
      const ctx = await browser.newContext({ viewport: vp });
      const page = await ctx.newPage();
      const errors = [];
      page.on("pageerror", err => errors.push(String(err)));
      await page.addInitScript(() => {
        try { localStorage.setItem("companion-v2-theme", "courtyard"); } catch (_) {}
      });
      await page.goto(baseUrl + "/", { waitUntil: "networkidle" });
      await page.waitForFunction(() => Boolean(window.CompanionSetup && window.CompanionQuickstartWizard && window.CompanionTour), { timeout: 5000 });

      // Navigate to 开始使用
      await page.evaluate(() => window.navigate?.("manage", "setup"));
      await page.waitForSelector('[data-setup-action="open-quickstart"]', { timeout: 5000 });

      // Check zero overflow on 开始使用
      const setupOverflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
      assert.equal(setupOverflow, true, `${vp.width}px 开始使用页不得横向溢出`);

      // Open 4-step Quickstart Wizard
      await page.click('[data-setup-action="open-quickstart"]');
      await page.waitForSelector("[data-quickstart-wizard]", { timeout: 5000 });

      // Step 1 -> Save model -> Step 2
      const s1Overflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
      assert.equal(s1Overflow, true, `${vp.width}px 开箱向导第 1 步不得横向溢出`);
      await page.click('[data-qs-action="save-model"]');
      await page.waitForSelector("[data-qs-identity-preview]", { timeout: 5000 });

      // Step 2: edit nickname & preview updates live -> next Step 3
      await page.fill("[data-qs-nickname]", "小满同学");
      const liveNick = await page.textContent(".qs-identity-chip");
      assert.match(liveNick, /小满同学/);
      await page.click('[data-qs-action="save-persona"]');
      await page.waitForSelector('[data-qs-live-summary]', { timeout: 5000 });

      // Step 3: custom config defaults to keep_current
      const keepChecked = await page.getAttribute('[data-qs-preset="keep_current"]', "aria-checked");
      assert.equal(keepChecked, "true");
      const s3Overflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
      assert.equal(s3Overflow, true, `${vp.width}px 开箱向导第 3 步不得横向溢出`);
      await page.click('[data-qs-action="apply-preset"]');
      await page.waitForSelector('[data-qs-eco-card="memory"]', { timeout: 5000 });

      // Step 4: 4 ecosystem partner cards & zero overflow
      const ecoCount = await page.locator("[data-qs-eco-card]").count();
      assert.equal(ecoCount, 4);
      const s4Overflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
      assert.equal(s4Overflow, true, `${vp.width}px 开箱向导第 4 步不得横向溢出`);

      // Launch Interactive Tour and verify anti-clipping across every step
      await page.click('[data-qs-action="start-tour"]');
      await page.waitForSelector("[data-tour-card]", { timeout: 5000 });
      for (let guard = 0; guard < 8; guard++) {
        const box = await page.evaluate(() => {
          const card = document.querySelector("[data-tour-card]");
          const btn = card?.querySelector('[data-tour-action="next"], [data-tour-action="finish"]');
          const cr = card?.getBoundingClientRect();
          const br = btn?.getBoundingClientRect();
          return cr && br ? {
            vw: window.innerWidth,
            vh: window.innerHeight,
            cLeft: cr.left, cRight: cr.right, cTop: cr.top, cBottom: cr.bottom,
            bBottom: br.bottom, bRight: br.right,
            action: btn.dataset.tourAction,
          } : null;
        });
        assert.ok(box, `${vp.width}px 导览卡片应渲染`);
        assert.ok(box.cLeft >= 0 && box.cRight <= box.vw + 1, `${vp.width}px 导览卡横向越界: ${JSON.stringify(box)}`);
        assert.ok(box.cTop >= 0 && box.cBottom <= box.vh + 1, `${vp.width}px 导览卡纵向越界: ${JSON.stringify(box)}`);
        assert.ok(box.bBottom <= box.vh + 1 && box.bRight <= box.vw + 1, `${vp.width}px 导览主按钮被裁切: ${JSON.stringify(box)}`);
        if (box.action === "finish") {
          await page.keyboard.press("Escape");
          break;
        }
        await page.click('[data-tour-action="next"]');
        await page.waitForTimeout(80);
      }
      const tourStillOpen = await page.locator("[data-tour-card]").count();
      assert.equal(tourStillOpen, 0, "按 Escape 后导览浮层应关闭");

      // Navigate to 外观与设置 and verify zero duplicate easy/expert toggle + tour trigger present + zero overflow
      await page.evaluate(() => window.navigate?.("manage", "appearance"));
      await page.waitForSelector("[data-ap-start-tour]", { timeout: 5000 });
      const dupToggleCount = await page.locator("[data-ap-ui-mode], #uiModeToggle").count();
      assert.equal(dupToggleCount, 0, "外观页与侧栏绝不得出现与三层配置视图重叠的重复开关");
      const apOverflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
      assert.equal(apOverflow, true, `${vp.width}px 外观与设置页不得横向溢出`);

      // Verify 3-part micro-glossary toggle in workbench (CompanionGlossary)
      const glossaryInfo = await page.evaluate(() => {
        const entry = window.CompanionGlossary?.glossaryOf?.("max_contacts_24h");
        return {
          hasGlossary: Boolean(entry?.what && entry?.rec && entry?.when),
          hasDuplicateUiMode: Boolean(window.CompanionUiMode),
        };
      });
      assert.equal(glossaryInfo.hasGlossary, true, "三段式微词典应导出完整 what/rec/when 说明");
      assert.equal(glossaryInfo.hasDuplicateUiMode, false, "绝不得挂载与三层配置视图冲突的 CompanionUiMode");

      assert.deepEqual(errors, [], `${vp.width}px 不得出现未捕获 pageerror`);
      await ctx.close();
    }
  } finally {
    await browser.close();
  }
});
