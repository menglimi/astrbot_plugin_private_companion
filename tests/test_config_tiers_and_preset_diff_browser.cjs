"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const { fixture } = require("./fixtures/role_scope_browser.cjs");
const { cookiePreferences } = require("./fixtures/browser_preferences_server.cjs");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const PAGE_ROOT = path.join(__dirname, "..", "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_ROOT, name), "utf8");
const THEMES = ["dawn", "courtyard", "dusk", "night", "walnut", "contrast"];
const VIEWPORTS = [
  { name: "1920px", width: 1920, height: 1080 },
  { name: "1440px", width: 1440, height: 900 },
  { name: "1280px", width: 1280, height: 800 },
  { name: "375px", width: 375, height: 812 },
];

const CONTACT_SETTINGS = {
  enabled: true,
  automatic_enabled: true,
  proactive_intensity_preset: "balanced",
  max_contacts_24h: 2,
  interval_seconds: 10800,
  idle_seconds: 1800,
  quiet_enabled: true,
  quiet_start: "23:00",
  quiet_end: "07:00",
  quiet_timezone: "Asia/Shanghai",
  proactive_hour_activity_enabled: true,
  proactive_hour_activity_curve: [0.4, 0.4, 0.4, 0.4, 0.4, 0.4].concat(new Array(18).fill(1)).join(","),
  enable_daily_greetings: false,
  enable_proactive_burst: false,
  allow_insomnia_night_message: false,
  unanswered_slowdown_start: 2,
  unanswered_pause_after: 4,
};

const CONTACT_FIELDS = Object.fromEntries(Object.entries(CONTACT_SETTINGS).map(([name, val]) => [
  name,
  {
    kind: typeof val === "boolean" ? "boolean" : typeof val === "number" ? "integer" : "text",
    default: val,
    apply_mode: "immediate",
    editable_layers: ["installation", "role"],
    write_layer: "role",
  },
]));

const parentHtml = `<!doctype html><meta charset="utf-8"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;overflow:hidden}</style>
<iframe id="plugin" sandbox="allow-scripts allow-forms allow-downloads" src="/index.html#manage/contact"></iframe>
<script>
addEventListener("message", async event => {
  const frame = document.querySelector("iframe");
  if (event.source !== frame.contentWindow || event.data?.channel !== "test-plugin-request") return;
  const { id, method, endpoint, params } = event.data;
  try {
    const response = await fetch("/rpc", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ method, endpoint, params }),
    });
    if (!response.ok) throw new Error("rpc_failed_" + response.status);
    event.source.postMessage({ channel: "test-plugin-response", id, value: await response.json() }, "*");
  } catch (error) {
    event.source.postMessage({ channel: "test-plugin-response", id, error: error.message }, "*");
  }
});
</script>`;

const frameBridge = `<script>
(() => {
  let sequence = 0;
  const pending = new Map();
  addEventListener("message", event => {
    if (event.source !== parent || event.data?.channel !== "test-plugin-response") return;
    const { id, value, error } = event.data;
    const task = pending.get(id);
    if (!task) return;
    pending.delete(id);
    if (error) task.reject(new Error(error)); else task.resolve(value);
  });
  const request = (method, endpoint, params) => new Promise((resolve, reject) => {
    const id = ++sequence;
    pending.set(id, { resolve, reject });
    parent.postMessage({ channel: "test-plugin-request", id, method, endpoint, params }, "*");
  });
  window.AstrBotPluginPage = {
    ready: async () => ({ pluginName: "astrbot_plugin_private_companion", pageName: "陪伴小屋" }),
    apiGet: (endpoint, params) => request("GET", endpoint, params),
    apiPost: (endpoint, params) => request("POST", endpoint, params),
    onContext: () => () => {},
  };
})();
</script>`;

async function startTestServer() {
  const base = fixture();
  const token = "c".repeat(64);
  const css = JSON.parse(readPage("css-sources.json")).map(readPage).join("\n");

  const server = http.createServer(async (request, response) => {
    const pathname = decodeURIComponent(new URL(request.url, "http://test").pathname);
    if (pathname === "/rpc") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const { method, endpoint, params = {} } = JSON.parse(raw);
      response.setHeader("Content-Type", "application/json");
      if (endpoint === "page/browser-preferences") {
        response.end(JSON.stringify(cookiePreferences(request, response, method, params)));
        return;
      }
      if (endpoint === "setup/proactive-recipients") {
        response.end(JSON.stringify({
          status: "ok",
          data: {
            candidates: [{ target_id: "private-a", label: "测试用户a · QQ" }],
            selected_target_id: "private-a",
          },
        }));
        return;
      }
      if (endpoint.endsWith("/config") || endpoint === "config") {
        const sections = String(params.sections || "proactive.contact").split(",").filter(Boolean);
        const out = {};
        for (const section of sections) {
          if (section === "proactive.contact") {
            out[section] = {
              section,
              settings: { ...CONTACT_SETTINGS },
              fields: CONTACT_FIELDS,
              provenance: Object.fromEntries(Object.keys(CONTACT_SETTINGS).map(k => [
                k,
                { layer: "role", explicit: true, revision: 1 },
              ])),
              edit_token: token,
              revision: 1,
              configuration_token: "cfg-contact",
              apply_mode: "immediate",
              scope: "installation",
              layers: ["installation"],
            };
          } else {
            out[section] = {
              section,
              settings: {},
              fields: {},
              provenance: {},
              edit_token: token,
              revision: 1,
              scope: "role",
              layers: ["installation", "role"],
            };
          }
        }
        response.end(JSON.stringify({ sections: out }));
        return;
      }
      if (endpoint.includes("perception-native")) {
        response.end(JSON.stringify({
          enabled: true,
          state: "ready",
          now_minute: 600,
          now_label: "10:00",
          in_quiet: false,
          recent_contacts: [],
        }));
        return;
      }
      response.end(JSON.stringify(base.rpc(method, endpoint, params)));
      return;
    }

    if (pathname === "/") {
      response.setHeader("Content-Type", "text/html; charset=utf-8");
      response.end(parentHtml);
      return;
    }

    const file = pathname.slice(1);
    if (file === "bundle.css") {
      response.setHeader("Content-Type", "text/css; charset=utf-8");
      response.end(css);
      return;
    }
    const types = {
      ".js": "application/javascript; charset=utf-8",
      ".css": "text/css; charset=utf-8",
      ".html": "text/html; charset=utf-8",
      ".webp": "image/webp",
      ".json": "application/json; charset=utf-8",
      ".svg": "image/svg+xml",
    };
    try {
      const content = file === "index.html"
        ? readPage(file).replace("<head>", "<head>" + frameBridge)
        : fs.readFileSync(path.join(PAGE_ROOT, file));
      response.setHeader("Content-Type", types[path.extname(file)] || "application/octet-stream");
      response.end(content);
    } catch (_) {
      response.writeHead(404);
      response.end();
    }
  });

  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  return {
    url: `http://127.0.0.1:${server.address().port}/`,
    close: () => new Promise(resolve => server.close(resolve)),
  };
}

async function openSection(frame, section) {
  await frame.locator(`#shellNav [data-shell-section="${section}"]`).click();
  await frame.waitForFunction(expected => window.CompanionShell?.section === expected, section);
}

test("真实 Chromium：配置视图唯一落位外观页（非外观页=0/外观页恒=1防双行）+ 搜索直达 + 三档过滤 + 预设 Diff/Undo + 4 视口 + 6 主题", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const server = await startTestServer();
  const browser = await chromium.launch({
    headless: true,
    args: ["--disable-dev-shm-usage"],
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
  });
  const errors = [];
  let context;
  let page;
  let frame;

  t.after(async () => {
    await context?.close();
    await browser?.close();
    await server.close();
  });

  context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    reducedMotion: "reduce",
  });
  page = await context.newPage();
  page.setDefaultTimeout(12000);
  page.on("pageerror", error => errors.push(error.message));

  await page.goto(server.url);
  frame = page.frames().find(item => item.url().includes("/index.html"));
  assert.ok(frame, "陪伴小屋 iframe 应成功挂载");

  await frame.waitForFunction(() => window.CompanionProduct?.connection?.().state === "connected");
  await frame.locator('[data-contact-preset="daily_balanced"]').waitFor({ state: "visible" });

  await t.test("硬回归一：非外观页（contact / models / understanding）DOM 中 [data-cfg-tier-shell] 严格为 0", async () => {
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 0, "contact 页不得渲染 [data-cfg-tier-shell]");

    await openSection(frame, "models");
    await frame.waitForTimeout(80);
    await frame.evaluate(() => {
      for (let i = 0; i < 4; i++) window.dispatchEvent(new CustomEvent("companion:workbench-state"));
    });
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 0, "models 页及高频 workbench-state 后必须恒为 0");

    /* 模拟任何历史/缓存泄漏节点，验证 updateConfigTierShell 自动清理归零 */
    const afterPrune = await frame.evaluate(() => {
      const host = document.getElementById("shellPanel");
      const stray = document.createElement("div");
      stray.setAttribute("data-cfg-tier-shell", "");
      host.prepend(stray);
      window.dispatchEvent(new CustomEvent("companion:workbench-state"));
      return document.querySelectorAll("[data-cfg-tier-shell]").length;
    });
    assert.equal(afterPrune, 0, "非外观页任何残留 [data-cfg-tier-shell] 必须被立即清理为 0");

    await openSection(frame, "understanding");
    await frame.waitForTimeout(80);
    await frame.evaluate(() => window.dispatchEvent(new CustomEvent("companion:workbench-state")));
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 0, "understanding 页必须恒为 0");
  });

  await t.test("硬回归二：外观页反复切页/切配置范围/高频 workbench-state 后 [data-cfg-tier-shell] 严格恒为 1（根治双行重复）", async () => {
    await openSection(frame, "appearance");
    await frame.locator("#appearanceWorkspace [data-ap-config-tier-slot] [data-cfg-tier-shell]").waitFor({ state: "visible" });
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 1, "外观页首次进入必须严格为 1 个");

    /* 反复在 appearance / models / contact / understanding 间来回切换 */
    for (const next of ["models", "appearance", "contact", "appearance", "understanding", "appearance"]) {
      await openSection(frame, next);
      await frame.waitForTimeout(40);
      const expected = next === "appearance" ? 1 : 0;
      assert.equal(
        await frame.locator("[data-cfg-tier-shell]").count(),
        expected,
        `切换到 ${next} 页后 [data-cfg-tier-shell] 必须严格为 ${expected}`,
      );
    }

    /* 在外观页连续触发配置范围变化、高频 workbench-state、模块补载、档位变化与残留节点注入 */
    const stressCount = await frame.evaluate(() => {
      const host = document.getElementById("shellPanel");
      const stray = document.createElement("div");
      stray.setAttribute("data-cfg-tier-shell", "");
      host.prepend(stray);
      for (let i = 0; i < 8; i++) {
        window.dispatchEvent(new CustomEvent("companion:workbench-state"));
        window.dispatchEvent(new CustomEvent("companion:scope-changed"));
      }
      window.dispatchEvent(new CustomEvent("companion:modules-ready"));
      return {
        total: document.querySelectorAll("[data-cfg-tier-shell]").length,
        inSlot: document.querySelectorAll("#appearanceWorkspace [data-ap-config-tier-slot] [data-cfg-tier-shell]").length,
      };
    });
    assert.equal(stressCount.total, 1, "高频事件叠加残留清理后全页 [data-cfg-tier-shell] 必须严格为 1");
    assert.equal(stressCount.inSlot, 1, "配置视图条必须唯一位于 #appearanceWorkspace [data-ap-config-tier-slot] 内");
  });

  await t.test("硬回归三：全局搜索「配置视图 / 新手核心 / 常用进阶 / 专家实验室」直达外观页并聚焦切换条", async () => {
    await openSection(frame, "contact");
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 0);

    await frame.locator("#searchButton").click();
    await frame.locator("#globalSearch").waitFor({ state: "visible" });
    for (const keyword of ["配置视图", "常用进阶", "专家实验室", "新手核心"]) {
      await frame.locator("#globalSearch").fill(keyword);
      await frame.waitForFunction(() => {
        const items = [...document.querySelectorAll("#searchResults .search-result")];
        return items.some(item => (item.textContent || "").includes("配置视图（新手核心 6 项 / 常用进阶 / 专家实验室）"));
      });
    }
    await frame.locator("#searchResults .search-result", { hasText: "配置视图（新手核心 6 项 / 常用进阶 / 专家实验室）" }).first().click();

    await frame.waitForFunction(() => window.CompanionShell?.section === "appearance");
    await frame.locator("#appearanceWorkspace [data-cfg-tier-shell]").waitFor({ state: "visible" });
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 1, "从全局搜索跳转外观页后必须唯一显示 1 份配置视图条");
  });

  await t.test("三层配置视图切换：外观页切档、6 项清单图标与直达、左侧导航分层过滤、跨页生效与搜索穿透徽标", async () => {
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "expert");

    /* 在外观页切换到新手核心 */
    await frame.locator('#appearanceWorkspace .cfg-tier-pill[data-cfg-tier="core"]').click();
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "core");
    assert.equal(await frame.locator('#appearanceWorkspace .cfg-tier-pill[data-cfg-tier="core"]').getAttribute("aria-checked"), "true");
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 1);

    const coreCards = await frame.locator("#appearanceWorkspace [data-cfg-core-jump]").count();
    assert.equal(coreCards, 6, "新手核心视图必须完整展示 6 大核心入口");
    const hydratedIcons = await frame.locator("#appearanceWorkspace .cfg-core-card-icon svg").count();
    assert.equal(hydratedIcons, 6, "外观页槽位内 6 大核心入口的 Lucide SVG 图标必须完整渲染");

    /* 验证「收起清单 / 展开 6 项清单」单次点击生效，无事件冒泡双次翻转 Bug */
    await frame.locator("#appearanceWorkspace [data-cfg-core-hub-toggle]").click();
    assert.equal(await frame.locator("#appearanceWorkspace [data-cfg-core-hub-toggle]").getAttribute("aria-expanded"), "false");
    await frame.locator("#appearanceWorkspace [data-cfg-core-hub-toggle]").click();
    assert.equal(await frame.locator("#appearanceWorkspace [data-cfg-core-hub-toggle]").getAttribute("aria-expanded"), "true");

    const railHiddenInCore = await frame.locator("#shellNav [data-shell-section][hidden]").count();
    assert.ok(railHiddenInCore > 0, "新手核心模式下左侧专家/进阶导航项应按层级收敛");

    /* 点击 6 大核心入口之一「主动找你节奏」直达 contact 页：确认无 [data-cfg-tier-shell]，且核心档位过滤全站保持生效 */
    await frame.locator('#appearanceWorkspace [data-cfg-core-jump="proactive_rhythm"]').click();
    await frame.waitForFunction(() => window.CompanionShell?.section === "contact");
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 0);
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "core");
    assert.ok(await frame.locator("#shellNav [data-shell-section][hidden]").count() > 0);

    /* 搜索穿透：在核心视图下打开全局搜索并搜高阶/专家项，结果必须携带层级徽标 */
    await frame.locator("#searchButton").click();
    await frame.locator("#globalSearch").waitFor({ state: "visible" });
    await frame.locator("#globalSearch").fill("去重");
    await frame.waitForFunction(() => {
      const box = document.querySelector("#searchResults");
      return Boolean(box && box.querySelector("[data-cfg-tier-badge]"));
    });
    const badgeText = await frame.locator("#searchResults [data-cfg-tier-badge]").first().textContent();
    assert.match(badgeText || "", /专家实验室|常用进阶/, "搜索命中高阶配置必须标示清晰中文层级徽标");
    /* 命令面板输入非空时首次 Escape 清空检索词，再次 Escape 关闭弹窗 */
    await page.keyboard.press("Escape");
    if (await frame.evaluate(() => Boolean(document.querySelector("#searchDialog")?.open))) {
      await page.keyboard.press("Escape");
    }
    await frame.waitForFunction(() => !document.querySelector("#searchDialog")?.open);

    /* 回到外观页切到常用进阶与专家实验室 */
    await openSection(frame, "appearance");
    await frame.locator('#appearanceWorkspace .cfg-tier-pill[data-cfg-tier="advanced"]').click();
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "advanced");
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 1);

    await frame.locator('#appearanceWorkspace .cfg-tier-pill[data-cfg-tier="expert"]').click();
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "expert");
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 1);
    assert.equal(await frame.locator("#shellNav [data-shell-section][hidden]").count(), 0, "专家实验室应完整展示所有导航项");
  });

  await t.test("预设人话前后对比 <dialog>：Escape 关闭与焦点回退、确认应用与一键撤销精确还原", async () => {
    await openSection(frame, "contact");
    assert.equal(await frame.locator("[data-cfg-tier-shell]").count(), 0);

    const presetBtn = frame.locator('[data-contact-preset="daily_balanced"]');
    await presetBtn.waitFor({ state: "visible" });
    await presetBtn.focus();
    await presetBtn.click();

    const dialog = frame.locator("#presetDiffDialog");
    await dialog.waitFor({ state: "visible" });
    assert.equal(await frame.evaluate(() => document.getElementById("presetDiffDialog")?.open), true);

    /* 校验纯中文大白话 Diff 内容与零英文裸键 */
    const dialogText = await dialog.innerText();
    assert.match(dialogText, /每天主动联系上限/);
    assert.match(dialogText, /2 次/);
    assert.match(dialogText, /5 次/);
    assert.match(dialogText, /两次主动联系最短间隔/);
    assert.match(dialogText, /3 小时/);
    assert.match(dialogText, /1 小时/);
    assert.doesNotMatch(dialogText, /\bmax_contacts_24h\b|\binterval_seconds\b|\bquiet_enabled\b|\bproactive_intensity_preset\b/);

    /* 验证 Escape 关闭且焦点精准回退到原触发按钮 */
    await page.keyboard.press("Escape");
    await frame.waitForFunction(() => !document.getElementById("presetDiffDialog")?.open);
    const activePresetAfterEsc = await frame.evaluate(() => document.activeElement?.dataset?.contactPreset || "");
    assert.equal(activePresetAfterEsc, "daily_balanced", "Escape 关闭后焦点必须回退到原触发预设按钮");
    assert.equal(await frame.locator('[data-preset-undo="contact"]').count(), 0, "取消后不得产生撤销条");

    /* 再次点击并确认应用 */
    await presetBtn.click();
    await dialog.waitFor({ state: "visible" });
    await frame.locator("[data-preset-diff-confirm]").click();
    await frame.waitForFunction(() => !document.getElementById("presetDiffDialog")?.open);

    /* 应用后出现温和撤销条，且页面内数值已切换为 5 次 */
    const undoBtn = frame.locator('[data-preset-undo="contact"]').first();
    await undoBtn.waitFor({ state: "visible" });
    assert.match(await undoBtn.textContent() || "", /撤销上次预设改动/);
    const maxAfterApply = await frame.evaluate(() => {
      const input = document.querySelector('[data-field="max_contacts_24h"]');
      return input ? input.value : null;
    });
    if (maxAfterApply !== null) assert.equal(maxAfterApply, "5");

    /* 点击一键撤销：1 秒还原并收起撤销条 */
    await undoBtn.click();
    await frame.waitForFunction(() => !document.querySelector('[data-preset-undo="contact"]'));
    const maxAfterUndo = await frame.evaluate(() => {
      const input = document.querySelector('[data-field="max_contacts_24h"]');
      return input ? input.value : null;
    });
    if (maxAfterUndo !== null) assert.equal(maxAfterUndo, "2");
  });

  await t.test("1920 / 1440 / 1280 / 375px 全视口零横向溢出、零裁切", async () => {
    await openSection(frame, "appearance");
    await frame.locator('#appearanceWorkspace .cfg-tier-pill[data-cfg-tier="core"]').click();

    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await frame.waitForTimeout(80);
      const coreMetrics = await frame.evaluate(() => {
        const shell = document.querySelector("#appearanceWorkspace [data-cfg-tier-shell]");
        const rect = shell ? shell.getBoundingClientRect() : null;
        return {
          innerWidth: window.innerWidth,
          docScrollWidth: document.documentElement.scrollWidth,
          bodyScrollWidth: document.body.scrollWidth,
          count: document.querySelectorAll("[data-cfg-tier-shell]").length,
          left: rect ? rect.left : -999,
          right: rect ? rect.right : 99999,
        };
      });
      assert.equal(coreMetrics.count, 1, `${vp.name} 外观页必须恒为 1 个配置视图条`);
      assert.ok(
        coreMetrics.docScrollWidth <= coreMetrics.innerWidth + 1,
        `${vp.name}（外观页新手核心）横向溢出：scrollWidth=${coreMetrics.docScrollWidth} > innerWidth=${coreMetrics.innerWidth}`,
      );
      assert.ok(
        coreMetrics.left >= -1 && coreMetrics.right <= coreMetrics.innerWidth + 1,
        `${vp.name}（外观页配置视图条）横向裁切：left=${coreMetrics.left}, right=${coreMetrics.right}, vw=${coreMetrics.innerWidth}`,
      );
    }

    await openSection(frame, "contact");
    for (const vp of VIEWPORTS.filter(item => item.width === 1280 || item.width === 375)) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await frame.waitForTimeout(60);
      await frame.locator('[data-contact-preset="daily_balanced"]').click();
      await frame.locator("#presetDiffDialog").waitFor({ state: "visible" });
      const dialogMetrics = await frame.evaluate(() => {
        const d = document.getElementById("presetDiffDialog");
        const rect = d.getBoundingClientRect();
        return {
          innerWidth: window.innerWidth,
          innerHeight: window.innerHeight,
          left: rect.left,
          right: rect.right,
          top: rect.top,
          bottom: rect.bottom,
          dialogScrollW: d.scrollWidth,
          dialogClientW: d.clientWidth,
        };
      });
      assert.ok(dialogMetrics.left >= -1 && dialogMetrics.right <= dialogMetrics.innerWidth + 1,
        `${vp.name} Diff 弹窗水平越界：left=${dialogMetrics.left}, right=${dialogMetrics.right}, vw=${dialogMetrics.innerWidth}`);
      assert.ok(dialogMetrics.dialogScrollW <= dialogMetrics.dialogClientW + 2,
        `${vp.name} Diff 弹窗内部横向溢出：scrollWidth=${dialogMetrics.dialogScrollW} > clientWidth=${dialogMetrics.dialogClientW}`);
      await page.keyboard.press("Escape");
      await frame.waitForFunction(() => !document.getElementById("presetDiffDialog")?.open);
    }
    await page.setViewportSize({ width: 1280, height: 800 });
  });

  await t.test("6 套原生主题视觉令牌响应完整（dawn / courtyard / dusk / night / walnut / contrast）", async () => {
    await openSection(frame, "appearance");
    await frame.locator('#appearanceWorkspace .cfg-tier-pill[data-cfg-tier="core"]').click();

    const tierBarByTheme = {};
    for (const theme of THEMES) {
      await frame.evaluate(nextTheme => {
        document.documentElement.dataset.theme = nextTheme;
      }, theme);
      const styles = await frame.evaluate(() => {
        const readColors = sel => {
          const el = document.querySelector(sel);
          if (!el) return null;
          const cs = getComputedStyle(el);
          return { bg: cs.backgroundColor, color: cs.color, border: cs.borderTopColor };
        };
        return {
          tierBar: readColors("#appearanceWorkspace .cfg-tier-bar"),
          coreHub: readColors("#appearanceWorkspace [data-cfg-core-hub]"),
        };
      });
      assert.ok(styles.tierBar && styles.tierBar.bg && styles.tierBar.bg !== "rgba(0, 0, 0, 0)", `${theme}: tierBar 背景色无效`);
      assert.ok(styles.coreHub && styles.coreHub.bg && styles.coreHub.bg !== "rgba(0, 0, 0, 0)", `${theme}: coreHub 背景色无效`);
      tierBarByTheme[theme] = styles.tierBar.bg;
    }

    await openSection(frame, "contact");
    const seenDialogBgs = new Set();
    const seenThemeSignatures = new Set();

    for (const theme of THEMES) {
      await frame.evaluate(nextTheme => {
        document.documentElement.dataset.theme = nextTheme;
      }, theme);
      await frame.locator('[data-contact-preset="daily_balanced"]').click();
      await frame.locator("#presetDiffDialog").waitFor({ state: "visible" });

      const styles = await frame.evaluate(() => {
        const readColors = sel => {
          const el = document.querySelector(sel);
          if (!el) return null;
          const cs = getComputedStyle(el);
          return { bg: cs.backgroundColor, color: cs.color, border: cs.borderTopColor };
        };
        return {
          presetCard: readColors('[data-contact-preset="daily_balanced"]'),
          dialog: readColors("#presetDiffDialog"),
          dialogMark: readColors(".preset-diff-mark"),
        };
      });

      assert.ok(styles.presetCard && styles.presetCard.bg && styles.presetCard.bg !== "rgba(0, 0, 0, 0)", `${theme}: presetCard 背景色无效`);
      assert.ok(styles.dialog && styles.dialog.bg && styles.dialog.bg !== "rgba(0, 0, 0, 0)", `${theme}: dialog 背景色无效`);
      assert.ok(styles.dialogMark && styles.dialogMark.color, `${theme}: dialogMark 强调色无效`);
      seenDialogBgs.add(styles.dialog.bg);
      seenThemeSignatures.add(`${tierBarByTheme[theme]}|${styles.dialog.bg}|${styles.dialogMark.color}`);

      await page.keyboard.press("Escape");
      await frame.waitForFunction(() => !document.getElementById("presetDiffDialog")?.open);
    }

    assert.equal(seenDialogBgs.size, 3, "亮色 / 夜读 / 深林三档浮层底色令牌应精确匹配 tokens.css");
    assert.equal(seenThemeSignatures.size, 6, "6 套原生主题切换时新组件必须呈现 6 套互不相同的真实色板");
  });

  assert.deepEqual(errors, [], `运行期不得出现未捕获 pageerror：${errors.join("; ")}`);
});
