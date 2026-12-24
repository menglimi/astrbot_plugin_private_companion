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
const TOKEN = "b".repeat(64);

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

async function startCollapsibleServer() {
  const base = fixture();
  let rev = 1;
  let layaData = {
    enabled: true,
    mode: "remote",
    request_format: "native",
    endpoint: "https://laya.example.test/v1/systemone",
    endpoint_configured: true,
    api_key_set: true,
    remote_model: "multilingual",
    local_model_path: "",
    proxy: "http://127.0.0.1:7890",
    proxy_set: true,
    timeout_seconds: 20,
    followup_confidence_threshold: 45,
    turn_intent_bundle_enabled: true,
    lane_isolation_enabled: true,
    foreground_max_concurrency: 8,
    max_questions_per_request: 0,
    max_batch_tokens: 0,
    decision_fields: {
      turn_state: true, action: true, reply_intent: true, reply_style: true,
      reply_form: true, segment_mode: true, tool_need: true,
    },
    package_installed: false,
    edit_token: TOKEN,
  };
  let kvData = {
    enabled: true,
    trigger_ratio: 0.75,
    keep_recent_turns: 8,
    max_summary_chars: 1400,
    trigger_tokens: 0,
    trigger_messages: 0,
    min_messages_to_compact: 6,
    max_stale_age_seconds: 1800,
  };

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
        response.end(JSON.stringify({ status: "ok", data: layaData }));
        return;
      }
      if (endpoint.endsWith("/model/laya/logs") && method === "GET") {
        response.end(JSON.stringify({
          status: "ok",
          data: {
            events: [{
              id: "evt-1",
              status: "ok",
              source: "group_admission",
              mode: "remote",
              observed_at: "2026-12-24T01:00:00Z",
              elapsed_ms: 42,
              decision: { action: "reply" },
              reason_code: "high_interest",
            }],
          },
        }));
        return;
      }
      if (endpoint.endsWith("/model/laya/save") && method === "POST") {
        rev += 1;
        layaData = { ...layaData, ...(params.changes || {}), edit_token: String(rev).padStart(64, "b") };
        response.end(JSON.stringify({ status: "ok", data: layaData }));
        return;
      }
      if ((endpoint === "host-options" || endpoint === "host/options") && method === "GET") {
        response.end(JSON.stringify({
          status: "ok",
          data: {
            voice_reply: { enabled: true, probability: 0.85, singsing_enabled: false },
            kv_history_compaction: kvData,
            edit_tokens: { voice_reply: TOKEN, kv_history_compaction: TOKEN },
          },
        }));
        return;
      }
      if ((endpoint === "host-options/kv_history_compaction" || endpoint === "host/options/save") && method === "POST") {
        if (params.changes) kvData = { ...kvData, ...params.changes };
        rev += 1;
        response.end(JSON.stringify({
          status: "ok",
          data: {
            voice_reply: { enabled: true, probability: 0.85, singsing_enabled: false },
            kv_history_compaction: kvData,
            edit_tokens: { voice_reply: TOKEN, kv_history_compaction: String(rev).padStart(64, "b") },
          },
        }));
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
    close: () => new Promise(resolve => server.close(resolve)),
  };
}

test("Collapsible <details> persistence in real Chromium: Laya scalar edits (0 wipe/0 flash) + save re-render + kv-compaction nested form save", { skip: !chromium }, async () => {
  const server = await startCollapsibleServer();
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
    const guideFold = frame.locator('details[data-collapsible-id="models.laya-guide"]');
    const logFold = frame.locator('details[data-collapsible-id="models.laya-log:evt-1"]');
    await guideFold.waitFor({ state: "visible", timeout: 15000 });
    await logFold.waitFor({ state: "visible", timeout: 15000 });

    // 1. Expand both Laya guide & Laya log <details>
    await guideFold.locator("summary").click();
    await logFold.locator("summary").click();
    await page.waitForTimeout(100);
    assert.equal(await guideFold.evaluate(el => el.open), true);
    assert.equal(await logFold.evaluate(el => el.open), true);

    // Scroll timeout_seconds into view first, then attach wsMain wipe observer & record scrollY
    await frame.locator('[data-laya-field="timeout_seconds"]').scrollIntoViewIfNeeded();
    await page.waitForTimeout(80);
    const beforeY = await frame.locator("body").evaluate(() => {
      const wsMain = document.querySelector(".model-workspace-main");
      window.__wsWipes = 0;
      window.__wsObs = new MutationObserver(() => { window.__wsWipes += 1; });
      window.__wsObs.observe(wsMain, { childList: true });
      return window.scrollY;
    });

    await frame.locator('[data-laya-field="timeout_seconds"]').fill("25");
    await frame.locator('[data-laya-field="timeout_seconds"]').dispatchEvent("change");
    await frame.locator('[data-laya-field="proxy"]').fill("");
    await frame.locator('[data-laya-field="proxy"]').dispatchEvent("change");
    await page.waitForTimeout(80);

    const afterScalar = await frame.locator("body").evaluate(() => ({
      wipes: window.__wsWipes,
      scrollY: window.scrollY,
      guideOpen: document.querySelector('details[data-collapsible-id="models.laya-guide"]')?.open,
      logOpen: document.querySelector('details[data-collapsible-id="models.laya-log:evt-1"]')?.open,
      proxyBadgeText: document.querySelector('[data-laya-proxy-badge]')?.textContent?.trim(),
      saveDisabled: document.querySelector('[data-laya-save]')?.disabled,
    }));
    assert.equal(afterScalar.wipes, 0, "scalar Laya edits must NOT nuke wsMain.innerHTML");
    assert.equal(afterScalar.guideOpen, true);
    assert.equal(afterScalar.logOpen, true);
    assert.equal(afterScalar.proxyBadgeText, "直连", "proxy badge must update in-place");
    assert.equal(afterScalar.saveDisabled, false, "Save button must unlock immediately");
    assert.ok(Math.abs(afterScalar.scrollY - beforeY) <= 2);

    // 2. Click Save (triggers full innerHTML re-render) -> BOTH <details> stay open on frame 1!
    await frame.locator("[data-laya-save]").click();
    await page.waitForTimeout(200);
    assert.equal(await guideFold.evaluate(el => el.open && el.hasAttribute("open")), true);
    assert.equal(await logFold.evaluate(el => el.open && el.hasAttribute("open")), true);

    // 3. Test host-options nested kv-compaction-manual-caps inside <form> via CompanionHostOptionsPage mount
    const kvPersist = await frame.locator("body").evaluate(async () => {
      const host = document.createElement("div");
      host.id = "kvCompactionWorkspace";
      document.body.appendChild(host);
      window.CompanionHostOptionsPage.mount({ kvCompactionRoot: host });
      for (let i = 0; i < 40; i++) {
        if (host.querySelector('details[data-collapsible-id="kv-compaction-manual-caps"]')) break;
        await new Promise(r => setTimeout(r, 50));
      }
      const det = host.querySelector('details[data-collapsible-id="kv-compaction-manual-caps"]');
      det.querySelector("summary").click();
      await new Promise(r => setTimeout(r, 60));
      const openBeforeSave = det.open;
      const form = host.querySelector('form[data-host-form="kv_history_compaction"]');
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 200));
      const detAfter = host.querySelector('details[data-collapsible-id="kv-compaction-manual-caps"]');
      const openAfterSave = Boolean(detAfter && detAfter.open && detAfter.hasAttribute("open"));
      window.CompanionHostOptionsPage.unmount();
      host.remove();
      return { openBeforeSave, openAfterSave };
    });
    assert.equal(kvPersist.openBeforeSave, true, "kv-compaction-manual-caps should open on click");
    assert.equal(kvPersist.openAfterSave, true, "kv-compaction-manual-caps must stay open after nested form save");

    assert.deepEqual(errors, [], `Expected zero console/page errors, got:\n${errors.join("\n")}`);
  } finally {
    await browser.close();
    await server.close();
  }
});
