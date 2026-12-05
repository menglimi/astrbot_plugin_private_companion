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

test("真实 Chromium：三层配置视图 + 预设人话 Diff 弹窗 + 一键撤销 + 4 视口零溢出 + 6 主题校验", {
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
  await frame.locator("[data-cfg-tier-shell]").waitFor({ state: "visible" });
  await frame.locator('[data-contact-preset="daily_balanced"]').waitFor({ state: "visible" });

  await t.test("三层配置视图切换：新手核心 6 项卡片、左侧导航分层过滤、搜索穿透徽标", async () => {
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "expert");

    /* 切换到新手核心 */
    await frame.locator('.cfg-tier-pill[data-cfg-tier="core"]').click();
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "core");
    assert.equal(await frame.locator('.cfg-tier-pill[data-cfg-tier="core"]').getAttribute("aria-checked"), "true");

    const coreCards = await frame.locator("[data-cfg-core-jump]").count();
    assert.equal(coreCards, 6, "新手核心视图必须完整展示 6 大核心入口");

    const railHiddenInCore = await frame.locator("#shellNav [data-shell-section][hidden]").count();
    assert.ok(railHiddenInCore > 0, "新手核心模式下左侧专家/进阶导航项应按层级收敛");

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
    await page.keyboard.press("Escape");
    await frame.waitForFunction(() => !document.querySelector("#searchDialog")?.open);

    /* 切到常用进阶与专家实验室 */
    await frame.locator('.cfg-tier-pill[data-cfg-tier="advanced"]').click();
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "advanced");
    await frame.locator('.cfg-tier-pill[data-cfg-tier="expert"]').click();
    assert.equal(await frame.evaluate(() => window.CompanionConfigTiers.getTier()), "expert");
    assert.equal(await frame.locator("#shellNav [data-shell-section][hidden]").count(), 0, "专家实验室应完整展示所有导航项");
  });

  await t.test("预设人话前后对比 <dialog>：Escape 关闭与焦点回退、确认应用与一键撤销精确还原", async () => {
    const presetBtn = frame.locator('[data-contact-preset="daily_balanced"]');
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
    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });

      /* 检查新手核心视图（含 6 项卡片区） */
      await frame.locator('.cfg-tier-pill[data-cfg-tier="core"]').click();
      await frame.waitForTimeout(80);
      const coreMetrics = await frame.evaluate(() => ({
        innerWidth: window.innerWidth,
        docScrollWidth: document.documentElement.scrollWidth,
        bodyScrollWidth: document.body.scrollWidth,
      }));
      assert.ok(
        coreMetrics.docScrollWidth <= coreMetrics.innerWidth + 1,
        `${vp.name}（新手核心）横向溢出：scrollWidth=${coreMetrics.docScrollWidth} > innerWidth=${coreMetrics.innerWidth}`,
      );

      /* 检查 1280px 与 375px 下打开 Diff 弹窗时零裁切、零溢出 */
      if (vp.width === 1280 || vp.width === 375) {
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
    }
    await page.setViewportSize({ width: 1280, height: 800 });
  });

  await t.test("6 套原生主题视觉令牌响应完整（dawn / courtyard / dusk / night / walnut / contrast）", async () => {
    await frame.locator('.cfg-tier-pill[data-cfg-tier="core"]').click();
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
          tierBar: readColors(".cfg-tier-bar"),
          coreHub: readColors("[data-cfg-core-hub]"),
          presetCard: readColors('[data-contact-preset="daily_balanced"]'),
          dialog: readColors("#presetDiffDialog"),
          dialogMark: readColors(".preset-diff-mark"),
        };
      });

      assert.ok(styles.tierBar && styles.tierBar.bg && styles.tierBar.bg !== "rgba(0, 0, 0, 0)", `${theme}: tierBar 背景色无效`);
      assert.ok(styles.coreHub && styles.coreHub.bg && styles.coreHub.bg !== "rgba(0, 0, 0, 0)", `${theme}: coreHub 背景色无效`);
      assert.ok(styles.presetCard && styles.presetCard.bg && styles.presetCard.bg !== "rgba(0, 0, 0, 0)", `${theme}: presetCard 背景色无效`);
      assert.ok(styles.dialog && styles.dialog.bg && styles.dialog.bg !== "rgba(0, 0, 0, 0)", `${theme}: dialog 背景色无效`);
      assert.ok(styles.dialogMark && styles.dialogMark.color, `${theme}: dialogMark 强调色无效`);
      seenDialogBgs.add(styles.dialog.bg);
      seenThemeSignatures.add(`${styles.tierBar.bg}|${styles.dialog.bg}|${styles.dialogMark.color}`);

      await page.keyboard.press("Escape");
      await frame.waitForFunction(() => !document.getElementById("presetDiffDialog")?.open);
    }

    assert.equal(seenDialogBgs.size, 3, "亮色 / 夜读 / 深林三档浮层底色令牌应精确匹配 tokens.css");
    assert.equal(seenThemeSignatures.size, 6, "6 套原生主题切换时新组件必须呈现 6 套互不相同的真实色板");
  });

  assert.deepEqual(errors, [], `运行期不得出现未捕获 pageerror：${errors.join("; ")}`);
});
