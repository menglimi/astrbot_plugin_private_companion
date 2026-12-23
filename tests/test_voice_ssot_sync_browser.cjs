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

const TTS_PROVIDERS = [
  { id: "SyuanDrama3", model: "drama-3", voice: "可莉" },
  { id: "FishAudio_CN", model: "s1-mini", voice: "温柔女声" },
  { id: "FishAudio_JP", model: "s1-jp", voice: "甜美日语" },
  { id: "FishAudio_EN", model: "s1-en", voice: "Clear EN" },
  { id: "CosyVoice_New", model: "cosy-v2", voice: "清晨暖声" },
  { id: "Backup_One", model: "backup-v1", voice: "备用一号" },
];

const parentHtml = `<!doctype html><meta charset="utf-8"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;overflow:hidden}</style>
<iframe id="plugin" sandbox="allow-scripts allow-forms allow-downloads" src="/index.html#manage/expression/voice"></iframe>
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

async function startSsotServer() {
  const base = fixture();
  let rev = 1;
  const nextToken = () => String(++rev).padStart(64, "a");
  let token = "a".repeat(64);

  const roleSettings = {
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
    voice_probability: 0.9,
    voice_cooldown_seconds: 15,
    voice_min_speech_chars: 6,
    voice_max_speech_chars: 600,
    voice_timeout_seconds: 40,
    voice_stream_read_idle_timeout_seconds: 20,
    voice_drift_bridge_mode: "minimal",
    voice_group_ambient_max_stale_seconds: 55,
    voice_trigger_keywords: "",
    voice_extra_prompt: "",
    voice_primary_mention_keywords: "",
    voice_primary_mention_probability: 0.8,
    voice_primary_mention_prompt: "",
    // Start 3/3 pinned so changing default triggers the inline sync prompt!
    voice_provider_id: "SyuanDrama3",
    voice_zh_provider_id: "FishAudio_CN",
    voice_ja_provider_id: "FishAudio_JP",
    voice_en_provider_id: "FishAudio_EN",
    voice_fallback_provider_ids: "Backup_One",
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
  };
  const windowOverrides = {};

  const effectiveSettings = layer => (layer === "role" ? { ...roleSettings } : { ...roleSettings, ...windowOverrides });
  const buildReplyStatus = () => {
    const merged = effectiveSettings("window");
    const fields = Object.fromEntries(Object.entries(merged).map(([name, val]) => [
      name,
      {
        kind: typeof val === "boolean" ? "boolean"
          : typeof val === "number" ? (Number.isInteger(val) && !name.includes("probability") ? "integer" : "probability")
            : "text",
        default: val,
        editable_layers: ["role", "window"],
        write_layer: "window",
      },
    ]));
    const provenance = Object.fromEntries(Object.keys(merged).map(name => [
      name,
      Object.hasOwn(windowOverrides, name)
        ? { layer: "window", explicit: true }
        : { layer: "role", explicit: true },
    ]));
    return {
      scope: "window",
      scope_kind: "private",
      layers: ["installation", "role", "window"],
      edit_token: token,
      settings: merged,
      fields,
      provenance,
      window_override_fields: Object.keys(windowOverrides),
      shadowed_window_fields: Object.keys(windowOverrides),
      recent: [],
      tts: { state: "ready", providers: TTS_PROVIDERS },
    };
  };
  const buildVoiceProjection = (layer = "role") => {
    const s = effectiveSettings(layer);
    const winKeys = Object.keys(windowOverrides);
    return {
      languages: [
        { k: "zh", n: "中文", bind: s.voice_zh_provider_id },
        { k: "ja", n: "日语", bind: s.voice_ja_provider_id },
        { k: "en", n: "英语", bind: s.voice_en_provider_id },
      ],
      channels: [
        { k: "private", n: "私聊", bindings: { zh: s.voice_private_zh_provider_id, ja: s.voice_private_ja_provider_id, en: s.voice_private_en_provider_id } },
        { k: "group", n: "群聊", bindings: { zh: s.voice_group_zh_provider_id, ja: s.voice_group_ja_provider_id, en: s.voice_group_en_provider_id } },
      ],
      providers: TTS_PROVIDERS,
      catalog_state: "ready",
      voice_provider_id: s.voice_provider_id,
      default_provider_id: s.voice_provider_id,
      fallback_provider_ids: s.voice_fallback_provider_ids,
      zh_fallback_provider_ids: s.voice_zh_fallback_provider_ids,
      ja_fallback_provider_ids: s.voice_ja_fallback_provider_ids,
      en_fallback_provider_ids: s.voice_en_fallback_provider_ids,
      timeout_seconds: s.voice_timeout_seconds,
      voice_enabled: s.voice_enabled,
      effective_voice_enabled: s.voice_enabled,
      voice_language: s.voice_language,
      active_language: s.voice_language,
      layer,
      scope_kind: "private",
      shadowed_window_fields: layer === "role" ? winKeys : [],
      shadowed_windows: layer === "role" && winKeys.length
        ? [{ scope_kind: "private", native_scope_id: "user-a", is_current_window: true, fields: winKeys }]
        : [],
      window_override_fields: winKeys,
      provenance: Object.fromEntries(winKeys.map(k => [k, { layer: "window", explicit: true }])),
      role_defaults: { ...roleSettings },
      edit_token: token,
    };
  };

  const rpcLog = [];
  let imageGets = 0, searchGets = 0, layaGets = 0, voiceGets = 0, replyGets = 0;

  const server = http.createServer(async (request, response) => {
    const pathname = decodeURIComponent(new URL(request.url, "http://test").pathname);
    if (pathname === "/rpc") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const { method, endpoint, params = {} } = JSON.parse(raw);
      rpcLog.push({ method, endpoint, params });
      response.setHeader("Content-Type", "application/json");
      if (endpoint === "page/browser-preferences") {
        response.end(JSON.stringify(cookiePreferences(request, response, method, params)));
        return;
      }
      if (endpoint === "page/display-preferences") {
        response.end(JSON.stringify({ status: "ok", data: { preferences: { theme: "courtyard", motion: "standard" } } }));
        return;
      }
      if (endpoint.endsWith("/reply") && method === "GET") {
        replyGets += 1;
        response.end(JSON.stringify({ status: "ok", data: buildReplyStatus() }));
        return;
      }
      if (endpoint.endsWith("/reply/configure") && method === "POST") {
        Object.assign(roleSettings, params.changes || {});
        token = nextToken();
        response.end(JSON.stringify({
          status: "ok",
          data: { result: { operation_id: "reply-op-" + rev, replayed: false }, status: buildReplyStatus() },
        }));
        return;
      }
      if (endpoint.endsWith("/model/voice") && method === "GET") {
        voiceGets += 1;
        const layer = params.layer === "window" ? "window" : "role";
        response.end(JSON.stringify({ status: "ok", data: buildVoiceProjection(layer) }));
        return;
      }
      if (endpoint.endsWith("/model/voice/save") && method === "POST") {
        const layer = params.layer === "window" ? "window" : "role";
        const targetMap = layer === "window" ? windowOverrides : roleSettings;
        Object.assign(targetMap, params.changes || {});
        for (const k of params.reset_to_inherit || []) delete windowOverrides[k];
        token = nextToken();
        response.end(JSON.stringify({
          status: "ok",
          data: { ...buildVoiceProjection(layer), replayed: false, changed_fields: Object.keys(params.changes || {}) },
        }));
        return;
      }
      if (endpoint.endsWith("/model/voice/test") && method === "POST") {
        const lang = params.language || "zh";
        const effProvider = params.provider_id || roleSettings[`voice_${lang}_provider_id`] || roleSettings.voice_provider_id;
        response.end(JSON.stringify({
          status: "ok",
          data: {
            provider_id: effProvider,
            resolved_source: params.provider_id ? "explicit" : "default",
            attempted_providers: [effProvider],
            fallback_used: false,
            status: "ok",
            latency_ms: 19,
            code: "",
            audio_base64: Buffer.from("RIFF0000WAVE").toString("base64"),
            audio_mime_type: "audio/wav",
          },
        }));
        return;
      }
      if (endpoint.endsWith("/model/image") && method === "GET") {
        imageGets += 1;
        response.end(JSON.stringify({ status: "ok", data: { actions: [], providers: [], edit_token: token } }));
        return;
      }
      if (endpoint.endsWith("/model/image-schema") && method === "GET") {
        response.end(JSON.stringify({ status: "ok", data: { image_provider_group: {} } }));
        return;
      }
      if (endpoint.endsWith("/model/image/output") && method === "GET") {
        response.end(JSON.stringify({
          status: "ok",
          data: {
            enabled: false, backend: "api", endpoints: [], operation_routes: { generate: [], edit: [] },
            network: {}, comfyui: {}, sd_webui: {}, edit_token: token,
          },
        }));
        return;
      }
      if (endpoint.endsWith("/model/search") && method === "GET") {
        searchGets += 1;
        response.end(JSON.stringify({
          status: "ok",
          data: { deepseek_provider_id: "", providers: [], enabled: false, edit_token: token },
        }));
        return;
      }
      if (endpoint.endsWith("/model/laya") && method === "GET") {
        layaGets += 1;
        response.end(JSON.stringify({
          status: "ok",
          data: { enabled: false, mode: "local", model: "", remote_url: "", edit_token: token },
        }));
        return;
      }
      if (endpoint.endsWith("/model/laya/logs") && method === "GET") {
        response.end(JSON.stringify({ status: "ok", data: { items: [] } }));
        return;
      }
      if (endpoint === "host/options" && method === "GET") {
        response.end(JSON.stringify({
          status: "ok",
          data: { voice_reply: { enabled: true, probability: 0.9, singsing_enabled: false }, edit_tokens: { voice_reply: token } },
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
    rpcLog,
    counts: () => ({ imageGets, searchGets, layaGets, voiceGets, replyGets }),
    close: () => new Promise(resolve => server.close(resolve)),
  };
}

test("Scheme A SSOT + Dual-Scope + Auto-Follow + 3/3 Pinned Sync + Cross-Page Stale-Cache E2E", { skip: !chromium }, async () => {
  const server = await startSsotServer();
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", err => errors.push(`pageerror: ${err.message}`));
    page.on("console", msg => {
      if (msg.type() === "error") errors.push(`console.error: ${msg.text()}`);
    });

    // 1. Open 图 2 (#manage/expression/voice) first so reply-page caches the initial 15s snapshot!
    await page.goto(server.url, { waitUntil: "domcontentloaded" });
    const frame = page.frameLocator("#plugin");
    const summaryCard = frame.locator("[data-voice-engine-summary]");
    await summaryCard.waitFor({ state: "visible", timeout: 15000 });
    assert.match(await summaryCard.textContent(), /SyuanDrama3/);
    assert.match(await summaryCard.textContent(), /FishAudio_CN/);
    assert.equal(await frame.locator('[data-wb-group="voice_engine"]').count(), 0, "no split-brain voice_engine in expression/voice");
    assert.equal(await frame.locator('[data-wb-group="voice_channels"]').count(), 0, "no split-brain voice_channels in expression/voice");

    // 2. Click 1-click CTA to jump to 图 1 (#manage/models/voice)!
    await frame.locator("[data-voice-engine-jump]").click();
    await frame.locator("[data-voice-center]").waitFor({ state: "visible", timeout: 15000 });
    await page.waitForTimeout(150);

    // Verify User #3: Auto-follow role's voice_language ("zh") instead of hardcoded "ja"!
    assert.equal(
      await frame.locator('[data-voice-lang="zh"]').evaluate(el => el.classList.contains("on")),
      true,
      "voice tab must auto-select role voice_language (zh), not hardcoded ja"
    );

    // Verify per-channel override matrix starts collapsed by default & expands on click!
    assert.equal(await frame.locator("[data-voice-matrix-toggle]").getAttribute("aria-expanded"), "false");
    await frame.locator("[data-voice-matrix-toggle]").click();
    assert.equal(await frame.locator("[data-voice-matrix-toggle]").getAttribute("aria-expanded"), "true");

    // 3. Switch to Role scope (in case default mounted on concrete window), change General TTS while 3/3 langs pinned!
    await frame.locator('[data-voice-scope-bar] [data-voice-layer="role"]').click();
    await page.waitForTimeout(150);
    await frame.locator("[data-voice-default-provider]").selectOption("CosyVoice_New");

    // Verify sleek inline 3/3 pinned sync prompt banner!
    const pinBanner = frame.locator("[data-voice-pin-sync-banner]");
    await pinBanner.waitFor({ state: "visible", timeout: 5000 });
    assert.match(await pinBanner.textContent(), /3\/3 个语种单独固定在旧服务/);
    await frame.locator("[data-voice-sync-all-langs]").click();
    // Also configure zh & en per-language fallback chains via Scheme 1 right-column pill tabs!
    const langFbPanel = frame.locator("[data-voice-fb-lang-panel]");
    await langFbPanel.locator('[data-voice-fb-tab="zh"]').click();
    await langFbPanel.locator('[data-voice-fb-add="zh"]').selectOption("FishAudio_CN");
    await langFbPanel.locator('[data-voice-fb-tab="en"]').click();
    await langFbPanel.locator('[data-voice-fb-add="en"]').selectOption("FishAudio_EN");
    await frame.locator("[data-voice-stickybar] [data-voice-save]").click();
    await page.waitForTimeout(200);

    const lastVoiceSave = server.rpcLog.filter(r => r.endpoint.endsWith("/model/voice/save")).at(-1);
    assert.equal(lastVoiceSave.params.changes.voice_provider_id, "CosyVoice_New");
    assert.equal(lastVoiceSave.params.changes.voice_zh_provider_id, "");
    assert.equal(lastVoiceSave.params.changes.voice_ja_provider_id, "");
    assert.equal(lastVoiceSave.params.changes.voice_en_provider_id, "");
    assert.equal(lastVoiceSave.params.changes.voice_zh_fallback_provider_ids, "FishAudio_CN");
    assert.equal(lastVoiceSave.params.changes.voice_en_fallback_provider_ids, "FishAudio_EN");

    // 4. Verify truthful blank-language copy AND "测试合成" stays ENABLED on blank/inheriting language!
    const blankOptText = await frame.locator('[data-voice-provider] option[value=""]').textContent();
    assert.match(blankOptText, /跟随通用 TTS（当前生效：CosyVoice_New/);
    assert.doesNotMatch(blankOptText, /跟随 AstrBot/);
    const testBtn = frame.locator("[data-ve-test]");
    assert.equal(await testBtn.isDisabled(), false, "test synthesis must stay enabled when language inherits default TTS");
    await testBtn.click();
    await page.waitForTimeout(200);
    const lastTestReq = server.rpcLog.filter(r => r.endpoint.endsWith("/model/voice/test")).at(-1);
    assert.equal(lastTestReq.params.provider_id, "");
    assert.equal(lastTestReq.params.language, "zh");
    assert.match(await frame.locator("[data-voice-lang-card]").textContent(), /语音合成成功/);

    // 5. Verify Dual-Scope (role-only guard -> select concrete window -> Window override -> Role shadow warning -> Reset to inherit)!
    assert.equal(
      await frame.locator('[data-voice-scope-bar] [data-voice-layer="window"]').isDisabled(),
      true,
      "window scope toggle must be disabled until a concrete chat window is selected"
    );
    await frame.locator("body").evaluate(() => {
      window.CompanionProduct.choose("private-a", "shared-role");
    });
    await page.waitForTimeout(250);
    await frame.locator('[data-voice-scope-bar] [data-voice-layer="window"]').click();
    await page.waitForTimeout(150);
    assert.match(await frame.locator("[data-voice-window-note]").textContent(), /窗口覆盖/);
    await frame.locator("[data-voice-default-provider]").selectOption("FishAudio_CN");
    await frame.locator("[data-voice-stickybar] [data-voice-save]").click();
    await page.waitForTimeout(200);
    const winSave = server.rpcLog.filter(r => r.endpoint.endsWith("/model/voice/save")).at(-1);
    assert.equal(winSave.params.layer, "window");
    assert.equal(winSave.params.changes.voice_provider_id, "FishAudio_CN");

    // Switch back to role scope -> MUST display explicit window-shadow warning banner!
    await frame.locator('[data-voice-scope-bar] [data-voice-layer="role"]').click();
    await page.waitForTimeout(150);
    const shadowBanner = frame.locator("[data-voice-shadow-banner]");
    await shadowBanner.waitFor({ state: "visible", timeout: 5000 });
    assert.match(await shadowBanner.textContent(), /会话窗口单独覆盖了语音引擎/);

    // Switch back to window scope and reset back to inherit!
    await frame.locator('[data-voice-scope-bar] [data-voice-layer="window"]').click();
    await page.waitForTimeout(150);
    await frame.locator("[data-voice-reset-window]").click();
    await page.waitForTimeout(200);
    const resetCall = server.rpcLog.filter(r => r.endpoint.endsWith("/model/voice/save")).at(-1);
    assert.equal(resetCall.params.layer, "window");
    assert.deepEqual(resetCall.params.reset_to_inherit, ["voice_provider_id"]);

    // 6. Verify 图 1 -> 图 2 0ms sync (well inside old 15s READ_CACHE TTL) including 3-lang fallback summary!
    await frame.locator('[data-voice-stickybar] [data-manage="expression"]').click();
    await summaryCard.waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(200);
    const summaryText = await summaryCard.textContent();
    assert.match(summaryText, /CosyVoice_New/,
      "图 2 must immediately reflect 图 1 save (CosyVoice_New) with zero 15s stale cache!");
    assert.match(summaryText, /中文备用链[\s\S]*FishAudio_CN/,
      "图 2 live summary must immediately reflect zh fallback chain saved in 图 1!");
    assert.match(summaryText, /英语备用链[\s\S]*FishAudio_EN/,
      "图 2 live summary must immediately reflect en fallback chain saved in 图 1!");
    assert.doesNotMatch(summaryText, /SyuanDrama3/,
      "stale SyuanDrama3 must be gone from 图 2 immediately!");

    // 7. Verify 图 2 -> 图 1 0ms sync (change voice_language to ja in 图 2, return to 图 1)!
    const voiceGetsBefore = server.counts().voiceGets;
    await frame.locator('[data-wb-field="voice_language"]').selectOption("ja");
    await frame.locator('[data-wb-action="save"]').first().click();
    await page.waitForTimeout(250);
    await frame.locator("[data-voice-engine-jump]").click();
    await frame.locator("[data-voice-center]").waitFor({ state: "visible", timeout: 10000 });
    await page.waitForTimeout(200);
    assert.ok(server.counts().voiceGets > voiceGetsBefore,
      "图 1 MUST re-fetch /model/voice after 图 2 saved (zero permanent states Map .loaded lock!)");

    // 8. User #4: Cross-Page Stale-Cache Sweep across ALL 模型与连接 tabs (image, search, laya)!
    await frame.locator('[data-model-tab="image"]').click();
    await page.waitForTimeout(150);
    await frame.locator('[data-model-tab="search"]').click();
    await page.waitForTimeout(150);
    await frame.locator('[data-model-tab="laya"]').click();
    await page.waitForTimeout(150);
    const beforeSweep = server.counts();

    // Simulate external config save via unified CompanionProduct.emitConfigChanged bus!
    await frame.locator("body").evaluate(() => {
      window.CompanionProduct.emitConfigChanged({ source: "external-test", domain: "all" });
    });
    await page.waitForTimeout(150);
    // Active tab (laya) refreshes immediately in 0ms!
    assert.ok(server.counts().layaGets > beforeSweep.layaGets, "active laya tab must auto-refresh on config-changed");

    // Switching to image & search tabs must also re-fetch cleanly instead of staying locked on .loaded=true!
    await frame.locator('[data-model-tab="image"]').click();
    await page.waitForTimeout(150);
    assert.ok(server.counts().imageGets > beforeSweep.imageGets, "image tab must re-fetch after cross-page config-changed");

    await frame.locator('[data-model-tab="search"]').click();
    await page.waitForTimeout(150);
    assert.ok(server.counts().searchGets > beforeSweep.searchGets, "search tab must re-fetch after cross-page config-changed");

    // 9. Verify Desktop + Mobile 390x844 layout & ZERO console/page errors!
    await frame.locator('[data-model-tab="voice"]').click();
    await page.waitForTimeout(150);
    const desk = await frame.locator("body").evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
    }));
    assert.ok(desk.scrollWidth <= desk.innerWidth + 1, `Desktop overflow: ${desk.scrollWidth} > ${desk.innerWidth}`);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(150);
    const mob = await frame.locator("body").evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
    }));
    assert.ok(mob.scrollWidth <= mob.innerWidth + 1, `Mobile overflow: ${mob.scrollWidth} > ${mob.innerWidth}`);
    assert.deepEqual(errors, [], `Expected ZERO browser console/page errors, got:\n${errors.join("\n")}`);
  } finally {
    await browser.close();
    await server.close();
  }
});
