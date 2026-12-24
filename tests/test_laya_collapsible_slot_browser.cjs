"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const test = require("node:test");
const { fixture } = require("./fixtures/role_scope_browser.cjs");
const { cookiePreferences } = require("./fixtures/browser_preferences_server.cjs");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const PAGE_ROOT = path.join(__dirname, "..", "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_ROOT, name), "utf8");
const TOKEN = "c".repeat(64);

function buildLayaPayload(overrides = {}, editToken = TOKEN) {
  return {
    enabled: true,
    mode: "remote",
    request_format: "native",
    endpoint: "https://laya.example.test/v1/decisions/",
    endpoint_configured: true,
    api_key_set: true,
    remote_model: "multilingual",
    local_model_path: "",
    proxy: "",
    proxy_set: false,
    timeout_seconds: 20,
    followup_confidence_threshold: 45,
    turn_intent_bundle_enabled: true,
    multimodal_image_enabled: false,
    lane_isolation_enabled: true,
    foreground_max_concurrency: 8,
    background_max_concurrency: 2,
    max_questions_per_request: 0,
    max_batch_tokens: 0,
    breaker_failure_threshold: 3,
    breaker_cooldown_seconds: 15,
    max_retries: 0,
    fallback_mode: "",
    fallback_astrbot_provider_id: "",
    fallback_endpoint: "",
    fallback_api_key_set: false,
    fallback_remote_model: "",
    custom_headers_text: "",
    decision_fields: {
      turn_state: true,
      action: true,
      reply_intent: true,
      reply_style: true,
      reply_form: true,
      segment_mode: true,
      tool_need: true,
    },
    astrbot_decision: {
      supported: true,
      default_provider_id: "fast-judge",
      providers: [
        { id: "fast-judge", model: "qwen-turbo", is_default: true },
        { id: "backup-judge", model: "gpt-4o-mini", is_default: false },
      ],
    },
    multimodal_capabilities: { supported: false, negative_cached: false },
    breaker: { state: "closed", consecutive_failures: 0 },
    package_installed: false,
    edit_token: editToken,
    ...overrides,
  };
}

const parentHtml = `<!doctype html><meta charset="utf-8"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;overflow:hidden}</style>
<iframe id="plugin" sandbox="allow-scripts allow-forms allow-downloads" src="/index.html#manage/models/laya"></iframe>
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

async function startLayaServer() {
  const base = fixture();
  let rev = 1;
  let layaState = buildLayaPayload();
  const saves = [];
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
      if (endpoint === "page/display-preferences") {
        response.end(JSON.stringify({ status: "ok", data: { preferences: { theme: "courtyard", motion: "full" } } }));
        return;
      }
      if (endpoint.endsWith("/model/laya") && method === "GET") {
        response.end(JSON.stringify({ status: "ok", data: layaState }));
        return;
      }
      if (endpoint.endsWith("/model/laya/logs") && method === "GET") {
        response.end(JSON.stringify({ status: "ok", data: { items: [] } }));
        return;
      }
      if (endpoint.endsWith("/model/laya/save") && method === "POST") {
        saves.push(params);
        rev += 1;
        layaState = buildLayaPayload(
          { ...layaState, ...(params.changes || {}) },
          String(rev).padStart(64, "c"),
        );
        response.end(JSON.stringify({ status: "ok", data: layaState }));
        return;
      }
      response.end(JSON.stringify({ status: "ok", data: base.rpc(method, endpoint, params) }));
      return;
    }
    if (pathname === "/parent") {
      response.setHeader("Content-Type", "text/html; charset=utf-8");
      response.end(parentHtml);
      return;
    }
    const rel = pathname === "/" ? "index.html" : pathname.replace(/^\/+/, "");
    const target = path.join(PAGE_ROOT, rel);
    if (!target.startsWith(PAGE_ROOT) || !fs.existsSync(target) || fs.statSync(target).isDirectory()) {
      response.statusCode = 404;
      response.end("not found");
      return;
    }
    const ext = path.extname(target).toLowerCase();
    const mime = {
      ".html": "text/html; charset=utf-8",
      ".js": "application/javascript; charset=utf-8",
      ".css": "text/css; charset=utf-8",
      ".json": "application/json; charset=utf-8",
      ".svg": "image/svg+xml",
    }[ext] || "application/octet-stream";
    response.setHeader("Content-Type", mime);
    if (rel === "index.html") {
      response.end(readPage("index.html").replace("<head>", "<head>" + frameBridge));
      return;
    }
    response.end(fs.readFileSync(target));
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  return {
    url: `http://127.0.0.1:${server.address().port}/parent`,
    saves,
    close: () => new Promise(resolve => server.close(resolve)),
  };
}

test("Laya advanced resilience <details> stays open with 0 flash, 0 scroll jump, and preserved focus across fallback_mode switches & save", { skip: !chromium }, async () => {
  const server = await startLayaServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", err => errors.push(`pageerror: ${err.message}`));
    page.on("console", msg => {
      if (msg.type() === "error") errors.push(`console.error: ${msg.text()}`);
    });

    await page.goto(server.url, { waitUntil: "domcontentloaded" });
    const frame = page.frameLocator("#plugin");
    const fold = frame.locator('details[data-collapsible-id="laya-advanced-resilience"]');
    await fold.waitFor({ state: "visible", timeout: 15000 });
    await page.waitForTimeout(200);

    // Verify concentric 8px radius inside 12px .model-laya-section
    const radii = await frame.locator("body").evaluate(() => {
      const sec = document.querySelector(".model-laya-section");
      const fl = document.querySelector(".model-laya-advanced-fold");
      return {
        section: Number.parseFloat(getComputedStyle(sec).borderTopLeftRadius),
        fold: Number.parseFloat(getComputedStyle(fl).borderTopLeftRadius),
      };
    });
    assert.equal(radii.section, 12);
    assert.equal(radii.fold, 8);

    // 1. Expand the advanced resilience <details> and scroll it comfortably into view
    await fold.locator("summary").click();
    await page.waitForTimeout(150);
    assert.equal(await fold.evaluate(el => el.open), true, "<details> must open on summary click");
    await fold.scrollIntoViewIfNeeded();
    await page.waitForTimeout(100);

    // Install DOM identity, open-attribute flash observer, wsMain wipe observer & record scrollY
    const before = await frame.locator("body").evaluate(() => {
      const detailsEl = document.querySelector('details[data-collapsible-id="laya-advanced-resilience"]');
      const selectEl = document.querySelector('[data-laya-field="fallback_mode"]');
      const wsMain = document.querySelector(".model-workspace-main");
      window.__layaTestRefs = { detailsEl, selectEl, openMutations: 0, wsWipes: 0 };
      window.__layaOpenObs = new MutationObserver(recs => {
        for (const r of recs) {
          if (r.attributeName === "open") window.__layaTestRefs.openMutations += 1;
        }
      });
      window.__layaOpenObs.observe(detailsEl, { attributes: true, attributeFilter: ["open"] });
      window.__layaWsObs = new MutationObserver(() => { window.__layaTestRefs.wsWipes += 1; });
      window.__layaWsObs.observe(wsMain, { childList: true });
      selectEl.focus();
      return {
        scrollY: window.scrollY,
        activeIsSelect: document.activeElement === selectEl,
      };
    });
    assert.equal(before.activeIsSelect, true, "fallback_mode <select> should be focused before switch");

    // 2. Switch fallback_mode -> "remote" -> "astrbot" -> "jev"
    await fold.locator('[data-laya-field="fallback_mode"]').selectOption("remote");
    await page.waitForTimeout(60);
    assert.equal(await fold.locator('[data-laya-field="fallback_endpoint"]').isVisible(), true);
    assert.equal(await fold.locator('[data-laya-field="fallback_api_key"]').isVisible(), true);
    assert.equal(await fold.locator('[data-laya-field="fallback_remote_model"]').isVisible(), true);
    assert.equal(await frame.locator("[data-laya-save]").isDisabled(), false, "Save button must unlock immediately");

    await fold.locator('[data-laya-field="fallback_mode"]').selectOption("astrbot");
    await page.waitForTimeout(60);
    assert.equal(await fold.locator('[data-laya-field="fallback_astrbot_provider_id"]').isVisible(), true);
    assert.equal(await fold.locator('[data-laya-field="fallback_endpoint"]').count(), 0);

    await fold.locator('[data-laya-field="fallback_mode"]').selectOption("remote");
    await page.waitForTimeout(60);

    // Also edit scalar inputs inside <details> (number & textarea) and trigger change/blur
    await fold.locator('[data-laya-field="breaker_failure_threshold"]').fill("5");
    await fold.locator('[data-laya-field="breaker_failure_threshold"]').dispatchEvent("change");
    await fold.locator('[data-laya-field="fallback_endpoint"]').fill("https://backup.example.test/v1/decisions/");
    await fold.locator('[data-laya-field="fallback_endpoint"]').dispatchEvent("change");
    await fold.locator('[data-laya-field="fallback_mode"]').focus();
    await page.waitForTimeout(80);

    const afterSlot = await frame.locator("body").evaluate(() => {
      const detailsEl = document.querySelector('details[data-collapsible-id="laya-advanced-resilience"]');
      const selectEl = document.querySelector('[data-laya-field="fallback_mode"]');
      return {
        open: detailsEl.open,
        sameDetailsNode: detailsEl === window.__layaTestRefs.detailsEl,
        sameSelectNode: selectEl === window.__layaTestRefs.selectEl,
        focusPreserved: document.activeElement === window.__layaTestRefs.selectEl,
        openMutations: window.__layaTestRefs.openMutations,
        wsWipes: window.__layaTestRefs.wsWipes,
        scrollY: window.scrollY,
      };
    });
    assert.equal(afterSlot.open, true, "<details> must remain open");
    assert.equal(afterSlot.sameDetailsNode, true, "<details> DOM node must NOT be replaced");
    assert.equal(afterSlot.sameSelectNode, true, "fallback_mode <select> DOM node must NOT be replaced");
    assert.equal(afterSlot.focusPreserved, true, "fallback_mode <select> must keep focus");
    assert.equal(afterSlot.openMutations, 0, "ZERO open-attribute flash mutations allowed");
    assert.equal(afterSlot.wsWipes, 0, "ZERO wsMain.innerHTML full wipes allowed during slot/scalar edits");
    assert.ok(Math.abs(afterSlot.scrollY - before.scrollY) <= 2,
      `ZERO scroll jump allowed (before=${before.scrollY}, after=${afterSlot.scrollY})`);

    // 3. Click Save (which triggers a full re-render from backend payload) -> <details> MUST mount already open via openAttr!
    await frame.locator("[data-laya-save]").click();
    await page.waitForTimeout(200);
    assert.equal(server.saves.length, 1);
    assert.equal(server.saves[0].changes.fallback_mode, "remote");
    assert.equal(server.saves[0].changes.breaker_failure_threshold, 5);
    assert.equal(await fold.evaluate(el => el.open && el.hasAttribute("open")), true,
      "after full save re-render, laya-advanced-resilience must mount with open attribute already set (zero flash!)");

    // 4. Click Refresh (another full re-render) -> STILL open!
    await frame.locator("[data-laya-refresh]").click();
    await page.waitForTimeout(200);
    assert.equal(await fold.evaluate(el => el.open && el.hasAttribute("open")), true,
      "after Refresh re-render, laya-advanced-resilience must stay open");

    assert.deepEqual(errors, [], `Expected zero console/page errors, got:\n${errors.join("\n")}`);
  } finally {
    await browser.close();
    await server.close();
  }
});
