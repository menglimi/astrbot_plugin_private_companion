"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

let chromium = null;
try { ({ chromium } = require("playwright")); } catch (_) { chromium = null; }

function launchBrowser() {
  return chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
    args: ["--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-gpu"],
  });
}

test("Host workspace bridge allows GET config?sections=group_access and updates #group-nonwl-policy-label", { skip: !chromium }, async t => {
  const browser = await launchBrowser();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 1220, height: 900 }, reducedMotion: "reduce" });
  page.setDefaultTimeout(5000);
  await page.setContent('<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready><body><div id="hostMount"></div></body></html>');
  await page.evaluate(() => {
    window.__apiGets = [];
    window.AstrBotPluginPage = {
      ready: async () => ({ pluginName: "astrbot_plugin_private_companion", query: {} }),
      apiGet: async (route, params) => {
        window.__apiGets.push({ route, params: params || null });
        if (route === "host/status") {
          return {
            status: "ok",
            data: {
              state: "running",
              running: true,
              can_start: true,
              accounts: [],
              platforms: [],
              issues: [],
              configuration: { enabled: true, accounts: [], groups: [], targets: [] },
            },
          };
        }
        if (route === "accounts") {
          const acct = { platform_id: "qq-main", account_id: "100", bot_id: "bot-a", label: "QQ 100" };
          return {
            status: "ok",
            data: {
              enabled: true,
              accounts: [acct],
              roles: [],
              targets: [],
              groups: [],
              discovered: { accounts: [acct], targets: [], personas: [], directory: { issues: [] } },
              platforms: [],
              personas: [],
            },
          };
        }
        if (route === "config" && params?.sections === "group_access") {
          return {
            status: "ok",
            data: {
              sections: {
                group_access: {
                  settings: {
                    non_whitelisted_policy: "admin_full_companion",
                    non_whitelisted_admin_scope: "astrbot_admin_or_core",
                    non_whitelisted_memory_mode: "follow_memory_plugin",
                  },
                },
              },
            },
          };
        }
        return { status: "ok", data: {} };
      },
      apiPost: async () => ({ status: "ok", data: {} }),
    };
  });
  await page.addScriptTag({ content: readPage("product-page.js") });
  await page.addScriptTag({ content: fs.readFileSync(path.join(PAGE_DIR, "workspace-bundles", "host.js"), "utf8") });
  await page.evaluate(async () => {
    await window.CompanionProduct.connect();
    const mount = document.getElementById("hostMount");
    mount.innerHTML = window.CompanionProduct.workspace("host");
    window.CompanionProduct.mountWorkspace();
  });

  const frame = page.frameLocator(".product-workspace-frame");
  const label = frame.locator("#group-nonwl-policy-label");
  await label.waitFor({ state: "attached" });
  await frame.locator("#group-nonwl-policy-label", { hasText: "管理员触发：完整陪伴（推荐）" }).waitFor({ state: "attached" });
  assert.equal(await label.textContent(), "管理员触发：完整陪伴（推荐）");
  const seenConfigGet = await page.evaluate(() =>
    window.__apiGets.some(item => item.route === "config" && item.params?.sections === "group_access")
  );
  assert.equal(seenConfigGet, true, "host workspace must read config?sections=group_access through host bridge");

  const disallowed = await page.frames().find(f => f !== page.mainFrame()).evaluate(() => new Promise(resolve => {
    const onMsg = ev => {
      if (ev.data?.channel === "companion-workspace" && ev.data?.requestId === "req-disallowed-cfg") {
        window.removeEventListener("message", onMsg);
        resolve(ev.data);
      }
    };
    window.addEventListener("message", onMsg);
    window.parent.postMessage({
      channel: "companion-workspace",
      kind: "request",
      requestId: "req-disallowed-cfg",
      method: "GET",
      path: "config",
      body: { sections: "models" },
    }, "*");
  }));
  assert.equal(disallowed.ok, false, "non-group_access config reads must remain blocked by host bridge allowlist");
});
