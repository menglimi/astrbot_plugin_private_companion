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
const TOKEN = "d".repeat(64);

const TTS_PROVIDERS = [
  { id: "SyuanDrama3", model: "drama-3", voice: "可莉" },
  { id: "FishAudio_CN", model: "s1-mini", voice: "温柔女声" },
  { id: "FishAudio_JP", model: "s1-jp", voice: "甜美日语" },
  { id: "Breeze_Warm", model: "breeze-v2", voice: "清晨轻语" },
  { id: "EdgeTTS_Fallback", model: "edge-neural", voice: "Xiaoxiao" },
  { id: "CosyVoice_Alt", model: "cosy-v2", voice: "舒缓旁白" },
];

function buildVoiceProjection(settings, editToken = TOKEN) {
  return {
    languages: [
      { k: "zh", n: "中文", bind: settings.voice_zh_provider_id || "" },
      { k: "ja", n: "日语", bind: settings.voice_ja_provider_id || "" },
      { k: "en", n: "英语", bind: settings.voice_en_provider_id || "" },
    ],
    channels: [
      {
        k: "private",
        n: "私聊",
        bindings: {
          zh: settings.voice_private_zh_provider_id || "",
          ja: settings.voice_private_ja_provider_id || "",
          en: settings.voice_private_en_provider_id || "",
        },
      },
      {
        k: "group",
        n: "群聊",
        bindings: {
          zh: settings.voice_group_zh_provider_id || "",
          ja: settings.voice_group_ja_provider_id || "",
          en: settings.voice_group_en_provider_id || "",
        },
      },
    ],
    providers: TTS_PROVIDERS,
    catalog_state: "ready",
    voice_provider_id: settings.voice_provider_id || "",
    default_provider_id: settings.voice_provider_id || "",
    fallback_provider_ids: settings.voice_fallback_provider_ids || "",
    zh_fallback_provider_ids: settings.voice_zh_fallback_provider_ids || "",
    ja_fallback_provider_ids: settings.voice_ja_fallback_provider_ids || "",
    en_fallback_provider_ids: settings.voice_en_fallback_provider_ids || "",
    timeout_seconds: settings.voice_timeout_seconds || 45,
    voice_enabled: Boolean(settings.voice_enabled),
    effective_voice_enabled: Boolean(settings.voice_enabled),
    voice_language: settings.voice_language || "zh",
    active_language: settings.voice_language || "zh",
    layer: "role",
    scope_kind: "private",
    shadowed_window_fields: [],
    shadowed_windows: [],
    window_override_fields: [],
    provenance: {},
    role_defaults: {},
    edit_token: editToken,
  };
}

function buildVoiceStatus(overrides = {}, editToken = TOKEN) {
  const settings = {
    enabled: true,
    llm_controlled: false,
    rules_enabled: true,
    rule_mode: "words",
    split_words: '["。","？","！"]',
    match_width_variants: true,
    rule_regex: "",
    strip_trailing_bubble_comma: true,
    threshold: 500,
    min_segment_chars: 5,
    max_segments: 5,
    prompt: "",
    streaming: true,
    streaming_mode: "buffered",
    part_gap_mode: "fixed",
    part_gap_ms: 0,
    part_gap_min_ms: 1500,
    part_gap_max_ms: 3500,
    part_gap_log_base: 1.8,
    t2i_segmentation_mode: "per_segment",
    image_position: "after_text",
    voice_enabled: true,
    voice_trigger_mode: "always",
    voice_generation_mode: "plain",
    voice_conversion_scope: "full",
    voice_segment_mode: "whole",
    voice_delivery_mode: "voice_and_text",
    voice_position: "after_media",
    voice_language: "zh",
    voice_foreign_text_mode: "original",
    voice_direction_mode: "auto",
    voice_probability: 0.85,
    voice_cooldown_seconds: 15,
    voice_min_speech_chars: 6,
    voice_max_speech_chars: 600,
    voice_timeout_seconds: 45,
    voice_stream_read_idle_timeout_seconds: 20,
    voice_drift_bridge_mode: "minimal",
    voice_group_ambient_max_stale_seconds: 55,
    voice_trigger_keywords: "",
    voice_extra_prompt: "",
    voice_primary_mention_keywords: "",
    voice_primary_mention_probability: 0.8,
    voice_primary_mention_prompt: "",
    voice_provider_id: "SyuanDrama3",
    voice_zh_provider_id: "FishAudio_CN",
    voice_ja_provider_id: "FishAudio_JP",
    voice_en_provider_id: "",
    voice_fallback_provider_ids: "FishAudio_CN, Breeze_Warm, legacy-offline-tts",
    voice_zh_fallback_provider_ids: "",
    voice_ja_fallback_provider_ids: "",
    voice_en_fallback_provider_ids: "",
    voice_asmr_enabled: false,
    voice_asmr_mode: "auto",
    voice_asmr_reference_id: "",
    voice_asmr_dsp_profile: "close_whisper",
    voice_asmr_ear_motion: "auto",
    voice_asmr_qq_stereo_mode: "voice_bubble_mono_safe",
    voice_asmr_room_tone: "off",
    voice_private_zh_provider_id: "",
    voice_private_ja_provider_id: "",
    voice_private_en_provider_id: "",
    voice_group_zh_provider_id: "",
    voice_group_ja_provider_id: "",
    voice_group_en_provider_id: "",
    ...overrides,
  };
  const fields = Object.fromEntries(Object.entries(settings).map(([name, val]) => [
    name,
    {
      kind: typeof val === "boolean" ? "boolean"
        : typeof val === "number" ? (Number.isInteger(val) && !name.includes("probability") ? "integer" : "probability")
          : "text",
      default: val,
      editable_layers: ["role", "window"],
      write_layer: "role",
      ...(name.includes("fallback_provider_ids") ? { maximum_chars: 512 } : {}),
    },
  ]));
  const provenance = Object.fromEntries(Object.keys(settings).map(name => [
    name,
    { layer: "role", explicit: ["voice_provider_id", "voice_zh_provider_id", "voice_ja_provider_id", "voice_fallback_provider_ids"].includes(name) },
  ]));
  return {
    scope: "role",
    layers: ["installation", "role", "window"],
    edit_token: editToken,
    settings,
    fields,
    provenance,
    recent: [],
    tts: { state: "ready", providers: TTS_PROVIDERS },
  };
}

const parentHtml = `<!doctype html><meta charset="utf-8"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;overflow:hidden}</style>
<iframe id="plugin" sandbox="allow-scripts allow-forms allow-downloads" src="/index.html#manage/models/voice"></iframe>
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

async function startVoiceServer(initialOverrides = {}) {
  const base = fixture();
  let rev = 1;
  const nextToken = () => String(++rev).padStart(64, "e");
  let currentStatus = buildVoiceStatus(initialOverrides, TOKEN);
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
        response.end(JSON.stringify({ status: "ok", data: { preferences: { theme: "courtyard", motion: "standard" } } }));
        return;
      }
      if (endpoint.endsWith("/model/voice") && method === "GET") {
        response.end(JSON.stringify({
          status: "ok",
          data: buildVoiceProjection(currentStatus.settings, currentStatus.edit_token),
        }));
        return;
      }
      if (endpoint.endsWith("/model/voice/save") && method === "POST") {
        saves.push(params);
        const nextSettings = { ...currentStatus.settings, ...(params.changes || {}) };
        for (const key of params.reset_to_inherit || []) nextSettings[key] = "";
        currentStatus = buildVoiceStatus(nextSettings, nextToken());
        response.end(JSON.stringify({
          status: "ok",
          data: {
            ...buildVoiceProjection(currentStatus.settings, currentStatus.edit_token),
            replayed: false,
            changed_fields: Object.keys(params.changes || {}),
          },
        }));
        return;
      }
      if (endpoint.endsWith("/reply") && method === "GET") {
        response.end(JSON.stringify({ status: "ok", data: currentStatus }));
        return;
      }
      if (endpoint.endsWith("/reply/configure") && method === "POST") {
        saves.push(params);
        const nextSettings = { ...currentStatus.settings, ...(params.changes || {}) };
        for (const key of params.reset_to_inherit || []) nextSettings[key] = "";
        currentStatus = buildVoiceStatus(nextSettings, nextToken());
        response.end(JSON.stringify({
          status: "ok",
          data: { result: { operation_id: "op-1", replayed: false }, status: currentStatus },
        }));
        return;
      }
      if (endpoint === "host/options" && method === "GET") {
        response.end(JSON.stringify({
          status: "ok",
          data: {
            voice_reply: { enabled: true, probability: 0.85, singsing_enabled: false },
            edit_tokens: { voice_reply: TOKEN },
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
      ".webp": "image/webp",
      ".jpg": "image/jpeg",
      ".png": "image/png",
      ".svg": "image/svg+xml",
    }[ext] || "application/octet-stream";
    response.setHeader("Content-Type", mime);
    if (rel === "index.html") {
      const html = readPage("index.html").replace("<head>", "<head>" + frameBridge);
      response.end(html);
      return;
    }
    response.end(fs.readFileSync(target));
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  return {
    url: `http://127.0.0.1:${port}/parent`,
    saves,
    close: () => new Promise(resolve => server.close(resolve)),
  };
}

test("SSOT voice fallback picker in models/voice browser E2E (desktop 1440x900 + mobile 390x844)", { skip: !chromium }, async () => {
  const server = await startVoiceServer();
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
    const generalPicker = frame.locator('[data-voice-fb-picker="general"]');
    const langPanel = frame.locator("[data-voice-fb-lang-panel]");
    await generalPicker.waitFor({ state: "visible", timeout: 15000 });
    await page.waitForTimeout(200);

    // 1. Verify Scheme 1 two-column desktop grid + pixel-aligned headers, rows & addbars!
    const gridRect = await frame.locator(".model-voice-fb-grid").evaluate(grid => {
      const boxes = [...grid.querySelectorAll(".model-voice-fb-box")];
      const b0 = boxes[0].getBoundingClientRect();
      const b1 = boxes[1].getBoundingClientRect();
      const h0 = boxes[0].querySelector(".model-voice-fb-head").getBoundingClientRect();
      const h1 = boxes[1].querySelector(".model-voice-fb-head").getBoundingClientRect();
      const a0 = boxes[0].querySelector(".model-voice-fb-addbar").getBoundingClientRect();
      const a1 = boxes[1].querySelector(".model-voice-fb-addbar").getBoundingClientRect();
      const addSel = boxes[0].querySelector(".model-voice-fb-addbar select").getBoundingClientRect();
      const addBtn = boxes[0].querySelector(".model-voice-fb-addbar button").getBoundingClientRect();
      return {
        leftTop: b0.top, rightTop: b1.top, rightLeft: b1.left, leftRight: b0.right,
        leftHeadH: h0.height, rightHeadH: h1.height,
        leftAddbarTop: a0.top, rightAddbarTop: a1.top,
        addSelH: addSel.height, addBtnH: addBtn.height,
        rightDupCount: boxes[1].querySelectorAll("[data-voice-fb-count]").length,
        hasDragHandle: boxes[0].querySelectorAll(".model-voice-fb-handle svg").length,
      };
    });
    assert.ok(Math.abs(gridRect.leftTop - gridRect.rightTop) <= 1, "general & per-language fallback cards align top pixel-for-pixel");
    assert.ok(gridRect.rightLeft >= gridRect.leftRight - 2, "per-language fallback card sits to the right of general fallback card");
    assert.ok(Math.abs(gridRect.leftHeadH - gridRect.rightHeadH) <= 1, `column headers must align in height (left=${gridRect.leftHeadH}, right=${gridRect.rightHeadH})`);
    assert.ok(Math.abs(gridRect.leftAddbarTop - gridRect.rightAddbarTop) <= 1, `bottom addbars must align horizontally pixel-for-pixel (left=${gridRect.leftAddbarTop}, right=${gridRect.rightAddbarTop})`);
    assert.ok(Math.abs(gridRect.addSelH - gridRect.addBtnH) <= 1, `addbar select & button must share exact height (select=${gridRect.addSelH}, btn=${gridRect.addBtnH})`);
    assert.equal(gridRect.rightDupCount, 0, "right column must NOT render duplicate n/5 counter badge");
    assert.equal(gridRect.hasDragHandle, 3, "every fallback row must display a Lucide grip drag handle");

    assert.equal(await langPanel.getAttribute("data-voice-fb-picker"), "zh", "right column auto-syncs to active role language (zh)");
    assert.equal(await langPanel.locator('[data-voice-fb-tab="zh"]').getAttribute("aria-selected"), "true");
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="zh"]').textContent(), "0/5");
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="ja"]').textContent(), "0/5");
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="en"]').textContent(), "0/5");

    assert.equal(await generalPicker.locator(".model-voice-fb-row").count(), 3);
    assert.match(await generalPicker.locator(".model-voice-fb-row").nth(0).textContent(), /FishAudio_CN · s1-mini · 温柔女声/);
    assert.match(await generalPicker.locator(".model-voice-fb-row").nth(0).textContent(), /与当前主模型相同/);
    assert.match(await generalPicker.locator(".model-voice-fb-row").nth(2).textContent(), /legacy-offline-tts.*未在当前 TTS 列表/);
    assert.equal(await generalPicker.locator('[data-voice-fb-count="general"]').textContent(), "3 / 5");
    assert.match(await langPanel.locator(".model-voice-fb-empty").textContent(), /中文留空时直接沿用通用备用顺序/);

    // 1b. Bidirectional UX: clicking top language card (ja / en) syncs right fallback column; clicking pill tab switches directly!
    await frame.locator('[data-voice-lang="ja"]').click();
    assert.equal(await langPanel.getAttribute("data-voice-fb-picker"), "ja");
    assert.equal(await langPanel.locator('[data-voice-fb-tab="ja"]').getAttribute("aria-selected"), "true");
    assert.match(await langPanel.locator(".model-voice-fb-empty").textContent(), /日语留空时直接沿用通用备用顺序/);

    await frame.locator('[data-voice-lang="en"]').click();
    assert.equal(await langPanel.getAttribute("data-voice-fb-picker"), "en");
    assert.equal(await langPanel.locator('[data-voice-fb-tab="en"]').getAttribute("aria-selected"), "true");
    assert.match(await langPanel.locator(".model-voice-fb-empty").textContent(), /英语留空时直接沿用通用备用顺序/);

    // Switch back to zh via top card, add zh fallback including a primary==fallback duplicate (FishAudio_CN) + Breeze_Warm!
    await frame.locator('[data-voice-lang="zh"]').click();
    assert.equal(await langPanel.getAttribute("data-voice-fb-picker"), "zh");
    await langPanel.locator('[data-voice-fb-add="zh"]').selectOption("FishAudio_CN");
    await langPanel.locator('[data-voice-fb-add="zh"]').selectOption("EdgeTTS_Fallback");
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="zh"]').textContent(), "2/5");
    assert.match(await langPanel.locator(".model-voice-fb-row").nth(0).textContent(), /与当前主模型相同/);
    // Pixel-for-pixel horizontal alignment of Row #1, Row #2, and bottom addbars when BOTH columns have rows!
    const rowAlign = await frame.locator(".model-voice-fb-grid").evaluate(grid => {
      const [leftBox, rightBox] = [...grid.querySelectorAll(".model-voice-fb-box")];
      const lRows = [...leftBox.querySelectorAll(".model-voice-fb-row")].map(el => el.getBoundingClientRect());
      const rRows = [...rightBox.querySelectorAll(".model-voice-fb-row")].map(el => el.getBoundingClientRect());
      const lAdd = leftBox.querySelector(".model-voice-fb-addbar").getBoundingClientRect();
      const rAdd = rightBox.querySelector(".model-voice-fb-addbar").getBoundingClientRect();
      return {
        row0Diff: Math.abs(lRows[0].top - rRows[0].top),
        row1Diff: Math.abs(lRows[1].top - rRows[1].top),
        addbarDiff: Math.abs(lAdd.top - rAdd.top),
        lRow0Top: lRows[0].top, rRow0Top: rRows[0].top,
        lRow1Top: lRows[1].top, rRow1Top: rRows[1].top,
        lAddTop: lAdd.top, rAddTop: rAdd.top,
      };
    });
    assert.ok(rowAlign.row0Diff <= 1, `Row #1 tops must align pixel-for-pixel: ${JSON.stringify(rowAlign)}`);
    assert.ok(rowAlign.row1Diff <= 1, `Row #2 tops must align pixel-for-pixel: ${JSON.stringify(rowAlign)}`);
    assert.ok(rowAlign.addbarDiff <= 1, `Bottom addbars must align pixel-for-pixel: ${JSON.stringify(rowAlign)}`);
    // Computed 5-tier concentric border-radius & footer typography verification in real Chromium!
    const geomCheck = await frame.locator("body").evaluate(() => {
      const rad = sel => Number.parseFloat(getComputedStyle(document.querySelector(sel)).borderTopLeftRadius);
      const fs = sel => Number.parseFloat(getComputedStyle(document.querySelector(sel)).fontSize);
      return {
        stickybar: rad(".model-voice-stickybar"),
        stickyBtn: rad(".model-voice-stickybar .button.small"),
        card: rad(".model-voice > .model-card"),
        fbBox: rad(".model-voice-fb-box"),
        fbTabs: rad(".model-voice-fb-tabs"),
        fbTab: rad(".model-voice-fb-tab"),
        fbTabBadge: rad(".model-voice-fb-tab-badge"),
        fbRow: rad(".model-voice-fb-row"),
        fbRank: rad(".model-voice-fb-rank"),
        fbOp: rad(".model-voice-fb-op"),
        vtab: rad(".model-vtabs button"),
        pillTag: rad(".model-voice-pill-tag"),
        chainBar: rad(".model-voice-chain-bar"),
        chainNode: rad(".model-voice-chain-node"),
        sampleFs: fs(".model-vfoot .model-sample"),
        disclaimerFs: fs(".model-vfoot .model-note"),
      };
    });
    assert.equal(geomCheck.stickybar, 16, `stickybar radius must be 16px (${JSON.stringify(geomCheck)})`);
    assert.equal(geomCheck.stickyBtn, 8, `stickybar button radius must be 8px (16 - 8 = 8 concentric)`);
    assert.equal(geomCheck.card, 16);
    assert.equal(geomCheck.fbBox, 12);
    assert.equal(geomCheck.fbTabs, 8);
    assert.equal(geomCheck.fbTab, 6);
    assert.equal(geomCheck.fbTabBadge, 4);
    assert.equal(geomCheck.fbRow, 8);
    assert.equal(geomCheck.fbOp, 6);
    assert.equal(geomCheck.fbRank, 4);
    assert.equal(geomCheck.vtab, 12);
    assert.equal(geomCheck.pillTag, 6);
    assert.equal(geomCheck.chainBar, 8);
    assert.equal(geomCheck.chainNode, 6);
    assert.ok(geomCheck.disclaimerFs < geomCheck.sampleFs,
      `footer disclaimer font (${geomCheck.disclaimerFs}px) must be smaller than sample (${geomCheck.sampleFs}px)`);
    // Top live effective chain preview reflects zh-specific fallback BEFORE universal fallback!
    assert.match(await frame.locator("[data-voice-effective-chain]").textContent(), /1\. EdgeTTS_Fallback[\s\S]*中文专属/);
    // 1-click "移除重复" removes zh primary duplicate cleanly!
    await langPanel.locator(".model-voice-inline-link").first().click();
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="zh"]').textContent(), "1/5");

    // Directly click pill tabs inside the right card (en & ja) without moving top selection!
    await langPanel.locator('[data-voice-fb-tab="en"]').click();
    assert.equal(await langPanel.getAttribute("data-voice-fb-picker"), "en");
    await langPanel.locator('[data-voice-fb-add="en"]').selectOption("Breeze_Warm");
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="en"]').textContent(), "1/5");

    await langPanel.locator('[data-voice-fb-tab="ja"]').click();
    assert.equal(await langPanel.getAttribute("data-voice-fb-picker"), "ja");
    await langPanel.locator('[data-voice-fb-add="ja"]').selectOption("CosyVoice_Alt");
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="ja"]').textContent(), "1/5");
    // All 3 pill tab counts remain visible simultaneously!
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="zh"]').textContent(), "1/5");
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="ja"]').textContent(), "1/5");
    assert.equal(await langPanel.locator('[data-voice-fb-tab-count="en"]').textContent(), "1/5");

    // 2. Dropdown marks already-added items disabled; selecting adds immediately!
    const disabledOpt = await generalPicker.locator('select option[value="FishAudio_CN"]').evaluate(el => ({
      disabled: el.disabled, text: el.textContent,
    }));
    assert.equal(disabledOpt.disabled, true);
    assert.match(disabledOpt.text, /已添加/);

    await generalPicker.locator('[data-voice-fb-add="general"]').selectOption("EdgeTTS_Fallback");
    assert.equal(await generalPicker.locator(".model-voice-fb-row").count(), 4);
    assert.equal(await generalPicker.locator('[data-voice-fb-count="general"]').textContent(), "4 / 5");

    // 3. Up/down move buttons & boundary disabling!
    assert.equal(await generalPicker.locator('[data-voice-fb-move="up"]').nth(0).isDisabled(), true);
    assert.equal(await generalPicker.locator('[data-voice-fb-move="down"]').nth(3).isDisabled(), true);
    await generalPicker.locator('[data-voice-fb-move="up"]').nth(1).click();
    assert.match(await generalPicker.locator(".model-voice-fb-row").nth(0).textContent(), /Breeze_Warm/);

    // 4. HTML5 drag-and-drop reorder!
    await generalPicker.evaluate(picker => {
      const rows = picker.querySelectorAll(".model-voice-fb-row");
      const dt = new DataTransfer();
      rows[0].dispatchEvent(new DragEvent("dragstart", { bubbles: true, cancelable: true, dataTransfer: dt }));
      const targetRect = rows[2].getBoundingClientRect();
      rows[2].dispatchEvent(new DragEvent("dragover", {
        bubbles: true, cancelable: true, dataTransfer: dt, clientY: targetRect.bottom - 2,
      }));
      rows[2].dispatchEvent(new DragEvent("drop", {
        bubbles: true, cancelable: true, dataTransfer: dt, clientY: targetRect.bottom - 2,
      }));
      rows[0].dispatchEvent(new DragEvent("dragend", { bubbles: true, dataTransfer: dt }));
    });
    assert.match(await generalPicker.locator(".model-voice-fb-row").nth(0).textContent(), /FishAudio_CN/);

    // 5. Multiline paste + Enter adds up to max 5 with dedup & overflow notice!
    await generalPicker.locator('[data-voice-fb-manual-toggle="general"]').click();
    const manualInput = generalPicker.locator('[data-voice-fb-manual-input="general"]');
    await manualInput.waitFor({ state: "visible" });
    await manualInput.evaluate(el => {
      const dt = new DataTransfer();
      dt.setData("text/plain", "FishAudio_CN, custom-backup-1\ncustom-backup-overflow");
      el.focus();
      el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dt }));
    });
    await manualInput.press("Enter");
    assert.equal(await generalPicker.locator(".model-voice-fb-row").count(), 5);
    assert.equal(await generalPicker.locator('[data-voice-fb-count="general"]').textContent(), "5 / 5");
    assert.equal(await generalPicker.locator('[data-voice-fb-add="general"]').isDisabled(), true);
    assert.match(await generalPicker.locator(".model-voice-fb-feedback").textContent(), /重复|上限/);

    // 6. 1-click "移除重复" button removes the primary==fallback duplicate row cleanly!
    await generalPicker.locator(".model-voice-inline-link").first().click();
    assert.equal(await generalPicker.locator(".model-voice-fb-row").count(), 4);

    // 7. Save from sticky bar & verify lossless comma-separated wire format across all 4 fallback chains!
    await frame.locator('[data-voice-stickybar] [data-voice-save]').click();
    await page.waitForTimeout(200);
    assert.equal(server.saves.length, 1);
    assert.equal(server.saves[0].changes.voice_zh_fallback_provider_ids, "EdgeTTS_Fallback");
    assert.equal(server.saves[0].changes.voice_ja_fallback_provider_ids, "CosyVoice_Alt");
    assert.equal(server.saves[0].changes.voice_en_fallback_provider_ids, "Breeze_Warm");
    assert.match(server.saves[0].changes.voice_fallback_provider_ids, /Breeze_Warm/);

    // 8. Verify search canonical owners for general + zh + ja + en point cleanly to models.surface -> #manage/models/voice!
    const searchCheck = await frame.locator("body").evaluate(() => {
      const combined = [
        ...(window.CompanionModelsPage?.searchEntries?.() || []),
        ...(window.CompanionSearchRegistry?.collectSettings?.() || []),
      ];
      const prepared = window.CompanionSearchEngine.prepare(combined);
      const results = window.CompanionSearchEngine.search(prepared, "语音备用模型顺序");
      const zhResults = window.CompanionSearchEngine.search(prepared, "中文语音备用模型顺序");
      const jaResults = window.CompanionSearchEngine.search(prepared, "日语语音备用模型顺序");
      const enResults = window.CompanionSearchEngine.search(prepared, "英语语音备用模型顺序");
      const owner = window.CompanionSearchRegistry.pluginConfigCanonicalOwner("voice_reply.fallback_provider_ids");
      const ownerZh = window.CompanionSearchRegistry.pluginConfigCanonicalOwner("voice_reply.zh_fallback_provider_ids");
      const ownerEn = window.CompanionSearchRegistry.pluginConfigCanonicalOwner("voice_reply.en_fallback_provider_ids");
      const loc = window.CompanionSearchRegistry.pluginConfigLocation({
        path: "voice_reply.fallback_provider_ids", section: "voice_reply", field: "fallback_provider_ids",
      });
      const locZh = window.CompanionSearchRegistry.pluginConfigLocation({
        path: "voice_reply.zh_fallback_provider_ids", section: "voice_reply", field: "zh_fallback_provider_ids",
      });
      const locEn = window.CompanionSearchRegistry.pluginConfigLocation({
        path: "voice_reply.en_fallback_provider_ids", section: "voice_reply", field: "en_fallback_provider_ids",
      });
      return {
        topGeneral: results[0]?.item?.field || "",
        topZh: zhResults[0]?.item?.field || "",
        topJa: jaResults[0]?.item?.field || "",
        topEn: enResults[0]?.item?.field || "",
        owner,
        ownerZh,
        ownerEn,
        locTab: loc?.tab || "",
        locModelsTab: loc?.modelsTab || "",
        locTargetField: loc?.targetField || "",
        locHint: loc?.hostConfigHint || "",
        locZhModelsTab: locZh?.modelsTab || "",
        locZhTargetField: locZh?.targetField || "",
        locEnModelsTab: locEn?.modelsTab || "",
        locEnTargetField: locEn?.targetField || "",
      };
    });
    assert.equal(searchCheck.topGeneral, "voice_fallback_provider_ids");
    assert.equal(searchCheck.topZh, "voice_zh_fallback_provider_ids");
    assert.equal(searchCheck.topJa, "voice_ja_fallback_provider_ids");
    assert.equal(searchCheck.topEn, "voice_en_fallback_provider_ids");
    assert.deepEqual(searchCheck.owner, { group: "models.surface", field: "voice_fallback_provider_ids" });
    assert.deepEqual(searchCheck.ownerZh, { group: "models.surface", field: "voice_zh_fallback_provider_ids" });
    assert.deepEqual(searchCheck.ownerEn, { group: "models.surface", field: "voice_en_fallback_provider_ids" });
    assert.equal(searchCheck.locTab, "models");
    assert.equal(searchCheck.locModelsTab, "voice");
    assert.equal(searchCheck.locTargetField, "voice_fallback_provider_ids");
    assert.equal(searchCheck.locHint, "");
    assert.equal(searchCheck.locZhModelsTab, "voice");
    assert.equal(searchCheck.locZhTargetField, "voice_zh_fallback_provider_ids");
    assert.equal(searchCheck.locEnModelsTab, "voice");
    assert.equal(searchCheck.locEnTargetField, "voice_en_fallback_provider_ids");

    // 8b. Verify WCAG AA (>= 4.5:1) contrast on 3-language fallback pill tabs in BOTH light (courtyard) & dark (night) modes!
    const contrastCheck = await frame.locator("body").evaluate(() => {
      const cvs = document.createElement("canvas");
      cvs.width = 1;
      cvs.height = 1;
      const ctx2d = cvs.getContext("2d", { willReadFrequently: true });
      const parseRgba = str => {
        const s = String(str || "").trim();
        if (!s || s === "transparent") return [0, 0, 0, 0];
        const mRgb = /rgba?\((\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)(?:,\s*(\d+(?:\.\d+)?))?\)/.exec(s);
        if (mRgb) return [Number(mRgb[1]), Number(mRgb[2]), Number(mRgb[3]), mRgb[4] === undefined ? 1 : Number(mRgb[4])];
        const mSrgb = /color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*\/\s*([\d.]+))?\)/.exec(s);
        if (mSrgb) return [Number(mSrgb[1]) * 255, Number(mSrgb[2]) * 255, Number(mSrgb[3]) * 255, mSrgb[4] === undefined ? 1 : Number(mSrgb[4])];
        ctx2d.clearRect(0, 0, 1, 1);
        ctx2d.fillStyle = s;
        ctx2d.fillRect(0, 0, 1, 1);
        const d = ctx2d.getImageData(0, 0, 1, 1).data;
        return [d[0], d[1], d[2], d[3] / 255];
      };
      const blend = (fg, bg) => {
        const a = fg[3];
        return [
          fg[0] * a + bg[0] * (1 - a),
          fg[1] * a + bg[1] * (1 - a),
          fg[2] * a + bg[2] * (1 - a),
          1,
        ];
      };
      const effectiveBg = el => {
        const stack = [];
        for (let cur = el; cur; cur = cur.parentElement) {
          const rgba = parseRgba(getComputedStyle(cur).backgroundColor);
          if (rgba[3] > 0) stack.push(rgba);
          if (rgba[3] >= 0.999) break;
        }
        let acc = [255, 255, 255, 1];
        for (let i = stack.length - 1; i >= 0; i--) acc = blend(stack[i], acc);
        return acc;
      };
      const lum = ([r, g, b]) => {
        const c = [r, g, b].map(v => {
          const s = v / 255;
          return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
      };
      const ratio = el => {
        const bg = effectiveBg(el);
        const fg = blend(parseRgba(getComputedStyle(el).color), bg);
        const l1 = lum(fg), l2 = lum(bg);
        return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2));
      };
      const measure = theme => {
        const prevMotion = document.documentElement.dataset.motion;
        document.documentElement.dataset.motion = "off";
        document.documentElement.dataset.theme = theme;
        void document.body.offsetHeight;
        const activeTab = document.querySelector(".model-voice-fb-tab.is-active");
        const idleTab = document.querySelector(".model-voice-fb-tab:not(.is-active)");
        const activeBadge = activeTab?.querySelector(".model-voice-fb-tab-badge");
        const idleBadge = idleTab?.querySelector(".model-voice-fb-tab-badge");
        const res = {
          activeTab: { ratio: ratio(activeTab), fg: getComputedStyle(activeTab).color, bg: getComputedStyle(activeTab).backgroundColor, parentBg: getComputedStyle(activeTab.parentElement).backgroundColor },
          idleTab: { ratio: ratio(idleTab), fg: getComputedStyle(idleTab).color, bg: getComputedStyle(idleTab).backgroundColor, parentBg: getComputedStyle(idleTab.parentElement).backgroundColor },
          activeBadge: { ratio: ratio(activeBadge), fg: getComputedStyle(activeBadge).color, bg: getComputedStyle(activeBadge).backgroundColor },
          idleBadge: { ratio: ratio(idleBadge), fg: getComputedStyle(idleBadge).color, bg: getComputedStyle(idleBadge).backgroundColor },
        };
        if (prevMotion === undefined) delete document.documentElement.dataset.motion;
        else document.documentElement.dataset.motion = prevMotion;
        return res;
      };
      const results = {};
      for (const theme of ["courtyard", "dawn", "dusk", "night", "walnut", "contrast"]) {
        results[theme] = measure(theme);
      }
      document.documentElement.dataset.theme = "courtyard";
      return results;
    });
    for (const [mode, metrics] of Object.entries(contrastCheck)) {
      for (const [label, info] of Object.entries(metrics)) {
        assert.ok(info.ratio >= 4.5, `WCAG AA contrast failed in ${mode} mode for ${label}: ${info.ratio}:1 < 4.5:1 (${JSON.stringify(info)})`);
      }
    }

    // 9. Desktop & Mobile 390x844 zero horizontal overflow!
    const desktopOverflow = await frame.locator("body").evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    assert.ok(desktopOverflow.scrollWidth <= desktopOverflow.innerWidth + 1,
      `Desktop overflow: ${desktopOverflow.scrollWidth} > ${desktopOverflow.innerWidth}`);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(150);
    const mobileOverflow = await frame.locator("body").evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    assert.ok(mobileOverflow.scrollWidth <= mobileOverflow.innerWidth + 1,
      `Mobile 390px overflow: ${mobileOverflow.scrollWidth} > ${mobileOverflow.innerWidth}`);
    assert.deepEqual(errors, [], `Expected zero browser console/page errors, got:\n${errors.join("\n")}`);
  } finally {
    await browser.close();
    await server.close();
  }
});
