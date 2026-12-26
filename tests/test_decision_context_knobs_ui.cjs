"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const { fixture } = require("./fixtures/role_scope_browser.cjs");
const { cookiePreferences } = require("./fixtures/browser_preferences_server.cjs");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const REPO_ROOT = path.resolve(__dirname, "..");
const PAGE_ROOT = path.join(REPO_ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_ROOT, name), "utf8");
const TOKEN = "d".repeat(64);

function buildLayaPayload(overrides = {}, rev = "rev-1") {
  return {
    enabled: true,
    mode: "gemini_decision",
    request_format: "native",
    endpoint: "https://relay.example/v1beta/decisions",
    endpoint_configured: true,
    api_key_set: true,
    remote_model: "gemini-decision-2",
    default_model: "gemini-decision-2",
    local_model_path: "",
    proxy: "",
    proxy_set: false,
    timeout_seconds: 18,
    followup_confidence_threshold: 45,
    turn_intent_bundle_enabled: true,
    multimodal_image_enabled: true,
    lane_isolation_enabled: true,
    foreground_max_concurrency: 8,
    background_max_concurrency: 4,
    max_questions_per_request: 0,
    max_batch_tokens: 0,
    decision_private_context_messages: 0,
    decision_group_context_messages: 0,
    decision_debounce_context_messages: 0,
    decision_proactive_context_messages: 0,
    decision_background_context_messages: 0,
    capability_tier: "gemini_decision",
    breaker_failure_threshold: 3,
    breaker_cooldown_seconds: 15,
    max_retries: 1,
    fallback_mode: "",
    fallback_astrbot_provider_id: "",
    fallback_endpoint: "",
    fallback_api_key_set: false,
    fallback_remote_model: "",
    custom_headers: {},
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
      default_provider_id: "hajimi_gd2",
      providers: [
        { id: "hajimi_gd2", type: "gemini_decision", model: "gemini-decision-2", supports_multimodal: true, max_questions: 128, is_default: true },
        { id: "starbridge_jev", type: "system_one_decision", model: "jev-1.14.0", api_base: "https://aiapi.starbridge.zone/v1/systemone", max_questions: 64, is_default: false },
        { id: "tokenrhythm_jev", type: "system_one_decision", model: "NeoHorse-Jev-4B", api_base: "https://api.tokenrhythm.studio/v1/systemone", max_questions: 16, is_default: false },
      ],
    },
    multimodal_capabilities: { supported: true, kind: "gemini_decision", negative_cached: false },
    supports_multimodal: true,
    onnx_available: true,
    breaker: { state: "closed", consecutive_failures: 0, cooldown_remaining_seconds: 0, last_error_code: "" },
    health_24h: { window_hours: 24, total_calls: 20, ok_calls: 20, error_rate: 0, p50_ms: 95, p95_ms: 180, top_modules: [] },
    intent_bundle_manifest: { core_heads: ["turn_posture", "media_request", "turn_tone", "memory_recall_need"], conditional_heads: [], head_count: 21 },
    memory_companion_laya: { detected: false, source: "absent" },
    ecosystem_laya: {},
    package_installed: false,
    revision: rev,
    edit_token: TOKEN,
    ...overrides,
  };
}

const parentHtml = hash => `<!doctype html><meta charset="utf-8"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;overflow:hidden}</style>
<iframe id="plugin" sandbox="allow-scripts allow-forms allow-downloads" src="/index.html${hash}"></iframe>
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

function inferTierForServer(state) {
  const mode = String(state.mode || "local").toLowerCase();
  const ep = String(state.endpoint || "").toLowerCase();
  const model = String(state.remote_model || "").toLowerCase();
  if (mode === "local" || mode === "workers_ai" || ep.includes("tokenrhythm") || model.includes("4b") || model.includes("neohorse")) {
    return "compact_4b";
  }
  if (mode === "gemini_decision" || model.includes("gemini-decision")) return "gemini_decision";
  const tail = model.split("/").pop() || "";
  if (tail === "jev" || tail.startsWith("jev-") || tail.startsWith("decider-")) return "official_jev";
  return "compact_4b";
}

async function startFixtureServer({ theme = "courtyard", initialLaya = {} } = {}) {
  const base = fixture();
  let rev = 1;
  let layaState = buildLayaPayload(initialLaya, `rev-${rev}`);
  const saves = [];
  const server = http.createServer(async (req, res) => {
    const parsedUrl = new URL(req.url, "http://test");
    const pathname = decodeURIComponent(parsedUrl.pathname);
    if (pathname === "/rpc") {
      let raw = "";
      for await (const chunk of req) raw += chunk;
      const { method, endpoint, params = {} } = JSON.parse(raw);
      res.setHeader("Content-Type", "application/json");
      if (endpoint === "page/browser-preferences") {
        res.end(JSON.stringify(cookiePreferences(req, res, method, params)));
        return;
      }
      if (endpoint === "page/display-preferences") {
        res.end(JSON.stringify({ status: "ok", data: { preferences: { theme, motion: "full" } } }));
        return;
      }
      if (endpoint.endsWith("/model/laya") && method === "GET") {
        res.end(JSON.stringify({ status: "ok", data: layaState }));
        return;
      }
      if (endpoint.endsWith("/model/laya/logs") && method === "GET") {
        res.end(JSON.stringify({ status: "ok", data: { items: [] } }));
        return;
      }
      if (endpoint.endsWith("/model/laya/save") && method === "POST") {
        saves.push(params);
        rev += 1;
        const merged = { ...layaState, ...(params.changes || {}) };
        merged.capability_tier = inferTierForServer(merged);
        layaState = buildLayaPayload(merged, `rev-${rev}`);
        res.end(JSON.stringify({ status: "ok", data: layaState }));
        return;
      }
      res.end(JSON.stringify({ status: "ok", data: base.rpc(method, endpoint, params) }));
      return;
    }
    if (pathname === "/host-models") {
      res.setHeader("Content-Type", "text/html; charset=utf-8");
      res.end(parentHtml("#manage/models/laya"));
      return;
    }
    if (pathname === "/host-hub") {
      res.setHeader("Content-Type", "text/html; charset=utf-8");
      res.end(parentHtml("#manage/decision/laya"));
      return;
    }
    if (pathname === "/index.html") {
      res.setHeader("Content-Type", "text/html; charset=utf-8");
      res.end(readPage("index.html").replace("</head>", `${frameBridge}</head>`));
      return;
    }
    const filePath = path.join(PAGE_ROOT, pathname.replace(/^\/+/, ""));
    if (filePath.startsWith(PAGE_ROOT) && fs.existsSync(filePath) && fs.statSync(filePath).isFile()) {
      const ext = path.extname(filePath).toLowerCase();
      const mime = ext === ".js" ? "application/javascript; charset=utf-8"
        : ext === ".css" ? "text/css; charset=utf-8"
        : ext === ".json" ? "application/json; charset=utf-8"
        : ext === ".svg" ? "image/svg+xml"
        : "application/octet-stream";
      res.setHeader("Content-Type", mime);
      res.end(fs.readFileSync(filePath));
      return;
    }
    res.statusCode = 404;
    res.end("not found");
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  return {
    origin: `http://127.0.0.1:${port}`,
    saves,
    getLayaState: () => layaState,
    close: () => new Promise(resolve => server.close(resolve)),
  };
}

test("models-page and laya-control-center expose all 5 decision context knobs and register them in search", () => {
  const modelsSrc = readPage("models-page.js");
  const hubSrc = readPage("laya-control-center.js");
  for (const key of [
    "decision_private_context_messages",
    "decision_group_context_messages",
    "decision_debounce_context_messages",
    "decision_proactive_context_messages",
    "decision_background_context_messages",
  ]) {
    assert.ok(modelsSrc.includes(key), `models-page.js must expose ${key}`);
    assert.ok(hubSrc.includes(key), `laya-control-center.js must expose ${key}`);
  }
  assert.match(modelsSrc, /data-collapsible-id="laya-subscene-context"/);
  assert.match(hubSrc, /data-laya-collapsible="subscene_context"/);

  // Verify global search recalls all 5 knobs directly
  const windowObj = {
    document: { hidden: false, body: { classList: { contains: () => false } } },
    CompanionProduct: { scopeKey: () => "t" },
  };
  const ctx = vm.createContext({
    window: windowObj, document: windowObj.document, globalThis: windowObj,
    console, Math, Date, JSON, Object, Array, Map, Set, RegExp, Intl, Number, String, Boolean,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(readPage("search-engine.js"), ctx, { filename: "search-engine.js" });
  vm.runInContext(readPage("search-catalog.generated.js"), ctx, { filename: "search-catalog.generated.js" });
  const engine = windowObj.CompanionSearchEngine;
  const registry = windowObj.CompanionSearchRegistry;
  registry.setCatalog(windowObj.CompanionStaticSearchCatalog);
  const prepared = engine.prepare(registry.collectSettings());

  for (const q of [
    "私聊决策历史条数上限",
    "群聊决策历史条数上限",
    "私聊防抖补话上下文条数",
    "主动消息预筛上下文条数",
    "后台状态与干预上下文条数",
    "decision_private_context_messages",
    "decision_background_context_messages",
  ]) {
    const hits = engine.search(prepared, q, { limit: 10 });
    assert.ok(hits.length > 0, `search query ${q} must return hits`);
    assert.ok(
      hits.some(h => String(h.item.field || "").includes("decision_") || String(h.item.path || "").includes("decision_")),
      `search query ${q} must match a decision context knob, got: ${hits.map(h => h.item.field).join(", ")}`,
    );
  }
});

test("Real Chromium audit: models-page + laya-control-center 5 knobs, anti-collapse <details>, 3-tier live badge, light/dark contrast, concentric radii, and 0px mobile overflow", { skip: !chromium }, async () => {
  const auditInFrame = async (frame, { isMobile }) => frame.evaluate(mobile => {
    const parseColor = str => {
      const m = String(str || "").match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
      if (!m) return null;
      return { r: Number(m[1]), g: Number(m[2]), b: Number(m[3]), a: m[4] === undefined ? 1 : Number(m[4]) };
    };
    const composite = (fg, bg) => ({
      r: fg.r * fg.a + bg.r * (1 - fg.a),
      g: fg.g * fg.a + bg.g * (1 - fg.a),
      b: fg.b * fg.a + bg.b * (1 - fg.a),
      a: 1,
    });
    const relLum = c => [c.r, c.g, c.b].map(v => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    }).reduce((acc, v, i) => acc + v * [0.2126, 0.7152, 0.0722][i], 0);
    const contrastRatio = (c1, c2) => {
      const l1 = relLum(c1);
      const l2 = relLum(c2);
      return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    };
    const effectiveBg = el => {
      const layers = [];
      let cur = el;
      while (cur && cur.nodeType === 1) {
        const bg = parseColor(getComputedStyle(cur).backgroundColor);
        if (bg && bg.a > 0) layers.push(bg);
        cur = cur.parentElement;
      }
      let base = { r: 255, g: 255, b: 255, a: 1 };
      for (let i = layers.length - 1; i >= 0; i -= 1) base = composite(layers[i], base);
      return base;
    };

    const lowContrast = [];
    const selectors = [
      "[data-laya-tier-badge]",
      '[data-collapsible-id="laya-subscene-context"] > summary',
      '[data-collapsible-id="laya-subscene-context"] .model-laya-help',
      '[data-laya-collapsible="subscene_context"] > summary strong',
      '[data-laya-collapsible="subscene_context"] .laya-hub-adv-copy p',
    ];
    for (const sel of selectors) {
      for (const el of document.querySelectorAll(sel)) {
        const rect = el.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) continue;
        const fg = parseColor(getComputedStyle(el).color);
        if (!fg) continue;
        const bg = effectiveBg(el);
        const effFg = fg.a < 1 ? composite(fg, bg) : fg;
        const ratio = contrastRatio(effFg, bg);
        if (ratio < 4.2) {
          lowContrast.push({ sel, ratio: Number(ratio.toFixed(2)), text: (el.textContent || "").trim().slice(0, 40) });
        }
      }
    }

    const radiusChecks = [];
    const subModelFold = document.querySelector('[data-collapsible-id="laya-subscene-context"]');
    if (subModelFold) {
      const outer = subModelFold.closest(".model-card") || subModelFold.parentElement;
      const outerR = parseFloat(getComputedStyle(outer).borderTopLeftRadius) || 0;
      const innerR = parseFloat(getComputedStyle(subModelFold).borderTopLeftRadius) || 0;
      radiusChecks.push({ kind: "models_subscene_fold", outerR, innerR, ok: outerR >= innerR && innerR > 0 });
    }
    const subHubFold = document.querySelector('[data-laya-collapsible="subscene_context"]');
    if (subHubFold) {
      const outer = subHubFold.closest(".laya-hub-advanced") || subHubFold.parentElement;
      const outerR = parseFloat(getComputedStyle(outer).borderTopLeftRadius) || 0;
      const innerR = parseFloat(getComputedStyle(subHubFold).borderTopLeftRadius) || 0;
      radiusChecks.push({ kind: "hub_subscene_fold", outerR, innerR, ok: outerR >= innerR && innerR > 0 });
    }

    const overflow = Math.max(
      document.documentElement.scrollWidth - document.documentElement.clientWidth,
      document.body ? document.body.scrollWidth - document.body.clientWidth : 0,
    );
    return { lowContrast, radiusChecks, overflow, mobile };
  }, isMobile);

  const browser = await chromium.launch({ headless: true });
  try {
    for (const theme of ["courtyard", "night"]) {
      const srv = await startFixtureServer({ theme });
      try {
        // 1) Models -> Laya page: desktop 1440x900
        const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
        const page = await context.newPage();
        const consoleErrors = [];
        const pageErrors = [];
        page.on("console", msg => { if (msg.type() === "error") consoleErrors.push(msg.text()); });
        page.on("pageerror", err => pageErrors.push(String(err)));

        await page.goto(`${srv.origin}/host-models`, { waitUntil: "networkidle" });
        const frame = page.frameLocator("#plugin");
        await frame.locator('[data-laya-field="decision_private_context_messages"]').waitFor({ state: "visible", timeout: 10000 });
        await frame.locator('[data-laya-field="decision_group_context_messages"]').waitFor({ state: "visible", timeout: 10000 });

        // Live 3-tier badge reflects Gemini Decision 2
        const badgeText = await frame.locator("[data-laya-tier-badge]").textContent();
        assert.match(badgeText, /Gemini Decision 2.*128 题.*64K/);

        // Sub-scene <details> starts collapsed, opens on click, NEVER snaps shut on input/change/save!
        const detailsLoc = frame.locator('[data-collapsible-id="laya-subscene-context"]');
        assert.equal(await detailsLoc.evaluate(el => el.open), false, "subscene drawer must start collapsed");
        await detailsLoc.locator("> summary").click();
        assert.equal(await detailsLoc.evaluate(el => el.open), true, "subscene drawer must open on click");

        await frame.locator('[data-laya-field="decision_private_context_messages"]').fill("22");
        await frame.locator('[data-laya-field="decision_private_context_messages"]').dispatchEvent("change");
        await frame.locator('[data-laya-field="decision_debounce_context_messages"]').fill("6");
        await frame.locator('[data-laya-field="decision_debounce_context_messages"]').dispatchEvent("change");
        await frame.locator('[data-laya-field="decision_proactive_context_messages"]').fill("16");
        await frame.locator('[data-laya-field="decision_proactive_context_messages"]').dispatchEvent("change");
        await frame.locator('[data-laya-field="decision_background_context_messages"]').fill("28");
        await frame.locator('[data-laya-field="decision_background_context_messages"]').dispatchEvent("change");

        assert.equal(await detailsLoc.evaluate(el => el.open), true, "subscene drawer must stay open while editing");

        // Audit desktop light/dark contrast + concentric radii on models-page
        const frameHandle = await page.locator("#plugin").elementHandle();
        const childFrame = await frameHandle.contentFrame();
        const desktopAudit = await auditInFrame(childFrame, { isMobile: false });
        assert.deepEqual(desktopAudit.lowContrast, [], `models-page (${theme}) contrast violations: ${JSON.stringify(desktopAudit.lowContrast)}`);
        assert.ok(desktopAudit.radiusChecks.every(r => r.ok), `models-page (${theme}) concentric radius failed: ${JSON.stringify(desktopAudit.radiusChecks)}`);

        // Save and verify drawer STILL stays open + payload has exact values!
        await frame.locator("[data-laya-save]").click();
        await page.waitForFunction(() => true);
        await frame.locator(".model-notice").waitFor({ state: "visible", timeout: 5000 });
        assert.equal(await detailsLoc.evaluate(el => el.open), true, "subscene drawer must stay open AFTER save");
        assert.equal(srv.saves.length, 1);
        assert.equal(srv.saves[0].changes.decision_private_context_messages, 22);
        assert.equal(srv.saves[0].changes.decision_debounce_context_messages, 6);
        assert.equal(srv.saves[0].changes.decision_proactive_context_messages, 16);
        assert.equal(srv.saves[0].changes.decision_background_context_messages, 28);

        // Switch mode to remote + StarBridge jev-1.14.0 -> live badge switches to 官方原研 Jev 64 题 / 32K
        await frame.locator('[data-laya-field="mode"]').selectOption("remote");
        await frame.locator('[data-laya-field="endpoint"]').fill("https://aiapi.starbridge.zone/v1/systemone");
        await frame.locator('[data-laya-field="endpoint"]').dispatchEvent("change");
        await frame.locator('[data-laya-field="remote_model"]').fill("jev-1.14.0");
        await frame.locator('[data-laya-field="remote_model"]').dispatchEvent("change");
        assert.match(await frame.locator("[data-laya-tier-badge]").textContent(), /官方原研 Jev.*64 题.*32K/);

        // Switch to NeoHorse-Jev-4B on tokenrhythm.studio -> live badge strictly stays 紧凑 4B 16 题 / 24K
        await frame.locator('[data-laya-field="endpoint"]').fill("https://api.tokenrhythm.studio/v1/systemone");
        await frame.locator('[data-laya-field="endpoint"]').dispatchEvent("change");
        await frame.locator('[data-laya-field="remote_model"]').fill("NeoHorse-Jev-4B");
        await frame.locator('[data-laya-field="remote_model"]').dispatchEvent("change");
        assert.match(await frame.locator("[data-laya-tier-badge]").textContent(), /紧凑 4B.*16 题.*24K/);

        // Mobile 390x844 overflow check on models-page
        await page.setViewportSize({ width: 390, height: 844 });
        await page.waitForTimeout(150);
        const mobileModelsAudit = await auditInFrame(childFrame, { isMobile: true });
        assert.ok(mobileModelsAudit.overflow <= 0, `models-page (${theme}) 390px mobile overflow=${mobileModelsAudit.overflow}`);

        // 2) Laya Control Center: desktop + mobile, opens nested subscene drawer, edits & saves cleanly!
        await page.setViewportSize({ width: 1440, height: 900 });
        await page.goto(`${srv.origin}/host-hub`, { waitUntil: "networkidle" });
        const hubFrame = page.frameLocator("#plugin");
        const advDrawer = hubFrame.locator('[data-laya-collapsible="advanced_thresholds"]');
        await advDrawer.waitFor({ state: "visible", timeout: 10000 });
        await advDrawer.locator("> summary").click();
        await hubFrame.locator('[data-laya-adv-field="laya.decision_private_context_messages"]').waitFor({ state: "visible", timeout: 5000 });
        await hubFrame.locator('[data-laya-adv-field="laya.decision_group_context_messages"]').waitFor({ state: "visible", timeout: 5000 });

        const hubSubDrawer = hubFrame.locator('[data-laya-collapsible="subscene_context"]');
        assert.equal(await hubSubDrawer.evaluate(el => el.open), false, "hub subscene drawer must start collapsed");
        await hubSubDrawer.locator("> summary").click();
        assert.equal(await hubSubDrawer.evaluate(el => el.open), true, "hub subscene drawer must open on click");

        const debNum = hubFrame.locator('[data-laya-adv-number="laya.decision_debounce_context_messages"]');
        await debNum.fill("8");
        await debNum.dispatchEvent("change");
        assert.equal(await hubSubDrawer.evaluate(el => el.open), true, "hub subscene drawer must stay open while editing");

        const hubFrameEl = await page.locator("#plugin").elementHandle();
        const hubChild = await hubFrameEl.contentFrame();
        const hubDesktopAudit = await auditInFrame(hubChild, { isMobile: false });
        assert.deepEqual(hubDesktopAudit.lowContrast, [], `hub (${theme}) contrast violations: ${JSON.stringify(hubDesktopAudit.lowContrast)}`);
        assert.ok(hubDesktopAudit.radiusChecks.every(r => r.ok), `hub (${theme}) concentric radius failed: ${JSON.stringify(hubDesktopAudit.radiusChecks)}`);

        await hubFrame.locator("[data-laya-hub-save]").click();
        await page.waitForTimeout(300);
        assert.equal(await hubSubDrawer.evaluate(el => el.open), true, "hub subscene drawer must stay open AFTER save");
        assert.equal(srv.getLayaState().decision_debounce_context_messages, 8);

        // Mobile 390x844 overflow check on Laya Control Center
        await page.setViewportSize({ width: 390, height: 844 });
        await page.waitForTimeout(150);
        const hubMobileAudit = await auditInFrame(hubChild, { isMobile: true });
        assert.ok(hubMobileAudit.overflow <= 0, `hub (${theme}) 390px mobile overflow=${hubMobileAudit.overflow}`);

        assert.deepEqual(consoleErrors, [], `console errors (${theme}): ${consoleErrors.join("; ")}`);
        assert.deepEqual(pageErrors, [], `page errors (${theme}): ${pageErrors.join("; ")}`);
        await context.close();
      } finally {
        await srv.close();
      }
    }
  } finally {
    await browser.close();
  }
});
