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

function buildVoiceStatus(overrides = {}) {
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
    voice_ja_fallback_provider_ids: "",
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
    edit_token: TOKEN,
    settings,
    fields,
    provenance,
    recent: [],
    tts: { state: "ready", providers: TTS_PROVIDERS },
  };
}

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

async function startVoiceServer(initialOverrides = {}) {
  const base = fixture();
  let currentStatus = buildVoiceStatus(initialOverrides);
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
      if (endpoint.endsWith("/reply") && method === "GET") {
        response.end(JSON.stringify({ status: "ok", data: currentStatus }));
        return;
      }
      if (endpoint.endsWith("/reply/configure") && method === "POST") {
        saves.push(params);
        const nextSettings = { ...currentStatus.settings, ...(params.changes || {}) };
        for (const key of params.reset_to_inherit || []) {
          nextSettings[key] = "";
        }
        currentStatus = buildVoiceStatus(nextSettings);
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

test("voice fallback picker & left-aligned labels browser E2E (desktop 1440x900 + mobile 390x844)", { skip: !chromium }, async () => {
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
    const engineGroup = frame.locator('[data-wb-group="voice_engine"]');
    await engineGroup.locator('[data-wb-tts-fallback="voice_fallback_provider_ids"]').waitFor({ state: "visible", timeout: 15000 });
    await page.waitForTimeout(240);

    // 1. Verify root-cause fix: ALL field titles in voice_engine are strictly left-aligned with help & control!
    const alignmentReport = await engineGroup.evaluate(group => {
      const fields = [...group.querySelectorAll(".wb-field")];
      return fields.map(field => {
        const name = field.dataset.wbRow;
        const main = field.querySelector(".wb-field-main");
        const label = main.querySelector(".wb-label");
        const help = main.querySelector(".wb-help");
        const control = main.querySelector(".wb-control");
        const toggle = label.querySelector(".wb-context-toggle");
        const mainStyle = getComputedStyle(main);
        const labelStyle = getComputedStyle(label);
        const labelRect = label.getBoundingClientRect();
        const helpRect = help.getBoundingClientRect();
        const ctrlRect = control.getBoundingClientRect();
        const toggleRect = toggle ? toggle.getBoundingClientRect() : null;
        return {
          name,
          mainAlignItems: mainStyle.alignItems,
          labelAlignSelf: labelStyle.alignSelf,
          fieldAlignSelf: getComputedStyle(field).alignSelf,
          labelLeft: Math.round(labelRect.left),
          helpLeft: Math.round(helpRect.left),
          ctrlLeft: Math.round(ctrlRect.left),
          helpBottom: Math.round(helpRect.bottom),
          ctrlTop: Math.round(ctrlRect.top),
          selectTop: Math.round((control.querySelector("select")?.getBoundingClientRect().top ?? ctrlRect.top)),
          labelWidth: Math.round(labelRect.width),
          ctrlWidth: Math.round(ctrlRect.width),
          toggleAtRight: toggleRect ? (labelRect.right - toggleRect.right) : null,
          fieldRect: {
            left: Math.round(field.getBoundingClientRect().left),
            top: Math.round(field.getBoundingClientRect().top),
            width: Math.round(field.getBoundingClientRect().width),
            height: Math.round(field.getBoundingClientRect().height),
          },
        };
      });
    });

    assert.equal(alignmentReport.length, 6, "voice_engine should render 4 TTS selects + 2 fallback pickers");
    for (const row of alignmentReport) {
      assert.equal(row.mainAlignItems, "stretch", `${row.name} .wb-field-main must stretch children`);
      assert.equal(row.labelAlignSelf, "stretch", `${row.name} .wb-label must stretch full width instead of centering`);
      assert.ok(Math.abs(row.labelLeft - row.helpLeft) <= 2, `${row.name} label left (${row.labelLeft}) must align with help left (${row.helpLeft})`);
      assert.ok(Math.abs(row.labelLeft - row.ctrlLeft) <= 2, `${row.name} label left (${row.labelLeft}) must align with control left (${row.ctrlLeft})`);
      assert.ok(Math.abs(row.labelWidth - row.ctrlWidth) <= 2, `${row.name} label width (${row.labelWidth}) must fill card width (${row.ctrlWidth})`);
      if (row.toggleAtRight != null) {
        assert.ok(row.toggleAtRight >= -1 && row.toggleAtRight <= 6, `${row.name} ⓘ icon should sit cleanly at right edge`);
      }
    }

    // Verify clean multi-column rhythm on desktop 1440x900 (NO single-column full-width stacking of catalog selects!)
    const primaryCard = alignmentReport.find(r => r.name === "voice_provider_id");
    const zhCard = alignmentReport.find(r => r.name === "voice_zh_provider_id");
    const jaCard = alignmentReport.find(r => r.name === "voice_ja_provider_id");
    const enCard = alignmentReport.find(r => r.name === "voice_en_provider_id");
    const fbCard = alignmentReport.find(r => r.name === "voice_fallback_provider_ids");
    const jaFbCard = alignmentReport.find(r => r.name === "voice_ja_fallback_provider_ids");
    assert.ok(Math.abs(primaryCard.fieldRect.top - zhCard.fieldRect.top) <= 4,
      `primary & zh TTS cards should sit side-by-side on desktop (tops ${primaryCard.fieldRect.top} vs ${zhCard.fieldRect.top})`);
    assert.ok(zhCard.fieldRect.left > primaryCard.fieldRect.left + primaryCard.fieldRect.width - 5,
      "zh TTS card should sit to the right of primary TTS card on desktop");
    // Verify 英语 TTS 扩展 (no reset button) keeps exact same tight top gap below help as 日语 TTS 扩展 (with reset button)
    const jaSelectGap = jaCard.selectTop - jaCard.helpBottom;
    const enSelectGap = enCard.selectTop - enCard.helpBottom;
    assert.ok(Math.abs(enSelectGap - jaSelectGap) <= 2,
      `en TTS select gap (${enSelectGap}px) must match ja TTS select gap (${jaSelectGap}px) within <= 2px`);
    assert.ok(Math.abs(enCard.selectTop - jaCard.selectTop) <= 2,
      `en TTS select top (${enCard.selectTop}) must align with ja TTS select top (${jaCard.selectTop}) within <= 2px`);
    assert.ok(Math.abs(fbCard.fieldRect.top - jaFbCard.fieldRect.top) <= 4,
      `fallback cards should sit side-by-side on desktop (tops ${fbCard.fieldRect.top} vs ${jaFbCard.fieldRect.top})`);
    assert.ok(jaFbCard.fieldRect.left > fbCard.fieldRect.left + fbCard.fieldRect.width - 5,
      "Japanese fallback card should sit to the right of general fallback card on desktop");
    // Verify Row 3 empty fallback card hugs its content (align-self: start) instead of stretching into blank void
    assert.equal(jaFbCard.fieldAlignSelf, "start", "empty fallback card must use align-self: start");
    assert.ok(jaFbCard.fieldRect.height < fbCard.fieldRect.height - 40,
      `empty fallback card (${jaFbCard.fieldRect.height}px) should stay compact vs 3-item card (${fbCard.fieldRect.height}px)`);
    // Verify row action buttons have >= 28x28 hit targets and crisp rest-state hairline border
    const opStyle = await engineGroup.locator('[data-wb-tts-fallback="voice_fallback_provider_ids"] .wb-tts-fb-op:not(:disabled)').first().evaluate(el => {
      const rect = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      return { width: Math.round(rect.width), height: Math.round(rect.height), borderStyle: cs.borderTopStyle, borderWidth: cs.borderTopWidth };
    });
    assert.ok(opStyle.width >= 28 && opStyle.height >= 28, `action button hit target should be >= 28x28, got ${opStyle.width}x${opStyle.height}`);
    assert.equal(opStyle.borderStyle, "solid");
    assert.equal(opStyle.borderWidth, "1px");

    // 2. Verify initial rendered items: friendly label + raw ID subtitle + offline badge preservation!
    const generalPicker = engineGroup.locator('[data-wb-tts-fallback="voice_fallback_provider_ids"]');
    const jaPicker = engineGroup.locator('[data-wb-tts-fallback="voice_ja_fallback_provider_ids"]');
    assert.equal(await generalPicker.locator(".wb-tts-fb-row").count(), 3);
    assert.match(await generalPicker.locator(".wb-tts-fb-row").nth(0).locator(".wb-tts-fb-name").textContent(), /FishAudio_CN · s1-mini · 温柔女声/);
    assert.equal(await generalPicker.locator(".wb-tts-fb-row").nth(0).locator(".wb-tts-fb-id").textContent(), "FishAudio_CN");
    assert.equal(await generalPicker.locator(".wb-tts-fb-row").nth(2).locator(".wb-tts-fb-name").textContent(), "legacy-offline-tts");
    assert.match(await generalPicker.locator(".wb-tts-fb-row").nth(2).locator(".wb-tts-fb-badge").textContent(), /未在当前 TTS 列表/);
    assert.equal(await generalPicker.locator('[data-wb-tts-fb-count]').textContent(), "3 / 5");

    // Verify empty state is compact single-line (no 120px textarea!)
    const emptyBox = jaPicker.locator(".wb-tts-fb-empty");
    await emptyBox.waitFor({ state: "visible" });
    assert.match(await emptyBox.textContent(), /留空时直接沿用通用备用顺序/);
    const emptyHeight = await emptyBox.evaluate(el => el.getBoundingClientRect().height);
    assert.ok(emptyHeight < 56, `compact empty state height should be < 56px, got ${emptyHeight}px`);
    assert.equal(await engineGroup.locator("textarea").count(), 0, "voice_engine must have zero raw <textarea> controls");

    // 3. Verify already-selected options are disabled in dropdown and adding works immediately!
    const disabledOpt = await generalPicker.locator('select option[value="FishAudio_CN"]').evaluate(el => ({
      disabled: el.disabled, text: el.textContent,
    }));
    assert.equal(disabledOpt.disabled, true);
    assert.match(disabledOpt.text, /已添加/);

    await generalPicker.locator('[data-wb-tts-fb-select]').selectOption("EdgeTTS_Fallback");
    assert.equal(await generalPicker.locator(".wb-tts-fb-row").count(), 4);
    assert.equal(await generalPicker.locator('[data-wb-tts-fb-count]').textContent(), "4 / 5");
    assert.equal(await generalPicker.locator('input[data-wb-field]').inputValue(), "FishAudio_CN, Breeze_Warm, legacy-offline-tts, EdgeTTS_Fallback");

    // 4. Verify editing an inherited field marks it dirty & removes is-inherited!
    const jaRow = engineGroup.locator('[data-wb-row="voice_ja_fallback_provider_ids"]');
    assert.equal(await jaRow.evaluate(el => el.classList.contains("is-inherited")), true);
    await jaPicker.locator('[data-wb-tts-fb-select]').selectOption("FishAudio_JP");
    assert.equal(await jaRow.evaluate(el => el.classList.contains("is-dirty")), true);
    assert.equal(await jaRow.evaluate(el => el.classList.contains("is-inherited")), false);

    // 5. Verify move up/down buttons & boundary disabling!
    assert.equal(await generalPicker.locator('[data-wb-tts-fb-move="up"]').nth(0).isDisabled(), true);
    assert.equal(await generalPicker.locator('[data-wb-tts-fb-move="down"]').nth(3).isDisabled(), true);
    await generalPicker.locator('[data-wb-tts-fb-move="up"]').nth(1).click();
    assert.equal(await generalPicker.locator('input[data-wb-field]').inputValue(), "Breeze_Warm, FishAudio_CN, legacy-offline-tts, EdgeTTS_Fallback");
    await generalPicker.locator('[data-wb-tts-fb-move="down"]').nth(0).click();
    assert.equal(await generalPicker.locator('input[data-wb-field]').inputValue(), "FishAudio_CN, Breeze_Warm, legacy-offline-tts, EdgeTTS_Fallback");

    // 6. Verify HTML5 drag-and-drop reorder with visual drop indicator!
    await generalPicker.evaluate(picker => {
      const rows = picker.querySelectorAll(".wb-tts-fb-row");
      const dt = new DataTransfer();
      rows[0].dispatchEvent(new DragEvent("dragstart", { bubbles: true, cancelable: true, dataTransfer: dt }));
      const targetRect = rows[2].getBoundingClientRect();
      rows[2].dispatchEvent(new DragEvent("dragover", {
        bubbles: true, cancelable: true, dataTransfer: dt, clientY: targetRect.bottom - 2,
      }));
      if (!rows[2].classList.contains("is-drop-after")) {
        throw new Error("expected is-drop-after indicator during dragover");
      }
      rows[2].dispatchEvent(new DragEvent("drop", {
        bubbles: true, cancelable: true, dataTransfer: dt, clientY: targetRect.bottom - 2,
      }));
      rows[0].dispatchEvent(new DragEvent("dragend", { bubbles: true, dataTransfer: dt }));
    });
    assert.equal(await generalPicker.locator('input[data-wb-field]').inputValue(), "Breeze_Warm, legacy-offline-tts, FishAudio_CN, EdgeTTS_Fallback");

    // 7. Verify manual ID add: real multiline clipboard paste + comma split, duplicate skip, max-5 cap & calm inline feedback!
    await generalPicker.locator('[data-wb-tts-fb-manual-toggle]').click();
    const manualInput = generalPicker.locator('[data-wb-tts-fb-manual-input]');
    await manualInput.waitFor({ state: "visible" });
    await manualInput.evaluate(el => {
      const dt = new DataTransfer();
      dt.setData("text/plain", "FishAudio_CN, custom-backup-1\ncustom-backup-overflow");
      el.focus();
      el.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dt }));
    });
    await manualInput.press("Enter");
    assert.equal(await generalPicker.locator(".wb-tts-fb-row").count(), 5);
    assert.equal(await generalPicker.locator('[data-wb-tts-fb-count]').textContent(), "5 / 5");
    assert.equal(await generalPicker.locator('[data-wb-tts-fb-select]').isDisabled(), true);
    assert.match(await generalPicker.locator('[data-wb-tts-fb-feedback]').textContent(), /已忽略 1 个重复项.*超出 5 个上限/);

    // 8. Verify Remove button & ↺ 恢复继承 reset!
    await generalPicker.locator('[data-wb-tts-fb-remove]').nth(4).click();
    assert.equal(await generalPicker.locator(".wb-tts-fb-row").count(), 4);
    assert.equal(await generalPicker.locator('[data-wb-tts-fb-select]').isDisabled(), false);

    const resetBtn = engineGroup.locator('[data-wb-row="voice_fallback_provider_ids"] [data-wb-reset="voice_fallback_provider_ids"]');
    await resetBtn.click();
    assert.equal(await generalPicker.locator('input[data-wb-field]').inputValue(), "FishAudio_CN, Breeze_Warm, legacy-offline-tts");
    assert.equal(await generalPicker.locator(".wb-tts-fb-row").count(), 3);

    // 9. Verify desktop zero horizontal overflow & reduced-motion compliance
    const desktopOverflow = await frame.locator("body").evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    assert.ok(desktopOverflow.scrollWidth <= desktopOverflow.innerWidth + 1,
      `Desktop 1440px overflow: scrollWidth=${desktopOverflow.scrollWidth} > innerWidth=${desktopOverflow.innerWidth}`);

    const motionCheck = await frame.locator("body").evaluate(() => {
      document.body.classList.add("reduce-motion");
      const row = document.querySelector(".wb-tts-fb-row");
      const anim = getComputedStyle(row).animationName;
      const dur = getComputedStyle(row).transitionDuration;
      document.body.classList.remove("reduce-motion");
      return { anim, dur };
    });
    assert.equal(motionCheck.anim, "none");
    assert.equal(motionCheck.dur, "0s");

    // 10. Verify search-jump lookup finds voice_fallback_provider_ids without hostConfigHint!
    const searchCheck = await frame.locator("body").evaluate(() => {
      const combined = [
        ...(window.CompanionReplyPage?.searchEntries?.() || []),
        ...(window.CompanionSearchRegistry?.collectSettings?.() || []),
      ];
      const prepared = window.CompanionSearchEngine.prepare(combined);
      const results = window.CompanionSearchEngine.search(prepared, "语音备用模型顺序");
      const jaResults = window.CompanionSearchEngine.search(prepared, "日语语音备用模型顺序");
      const idResults = window.CompanionSearchEngine.search(prepared, "voice_fallback_provider_ids");
      const owner = window.CompanionSearchRegistry.pluginConfigCanonicalOwner("voice_reply.fallback_provider_ids");
      const loc = window.CompanionSearchRegistry.pluginConfigLocation({
        path: "voice_reply.fallback_provider_ids", section: "voice_reply", field: "fallback_provider_ids",
      });
      return {
        topGeneral: results[0]?.item?.field || "",
        topGeneralHint: results[0]?.item?.location?.hostConfigHint || "",
        topJa: jaResults[0]?.item?.field || "",
        topById: idResults[0]?.item?.field || "",
        owner,
        locTargetField: loc?.targetField || "",
        locHint: loc?.hostConfigHint || "",
      };
    });
    assert.equal(searchCheck.topGeneral, "voice_fallback_provider_ids");
    assert.equal(searchCheck.topGeneralHint, "");
    assert.equal(searchCheck.topJa, "voice_ja_fallback_provider_ids");
    assert.equal(searchCheck.topById, "voice_fallback_provider_ids");
    assert.deepEqual(searchCheck.owner, { group: "conversation.presentation", field: "voice_fallback_provider_ids" });
    assert.equal(searchCheck.locTargetField, "voice_fallback_provider_ids");
    assert.equal(searchCheck.locHint, "");

    // 11. Verify mobile 390x844 viewport: zero horizontal overflow & crisp single-column left-aligned cards!
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(150);
    const mobileAudit = await engineGroup.evaluate(group => {
      const fields = [...group.querySelectorAll(".wb-field")];
      const maxRight = Math.max(...fields.map(f => f.getBoundingClientRect().right));
      const labelMisaligned = fields.filter(field => {
        const label = field.querySelector(".wb-label").getBoundingClientRect();
        const ctrl = field.querySelector(".wb-control").getBoundingClientRect();
        return Math.abs(label.left - ctrl.left) > 2;
      }).map(f => f.dataset.wbRow);
      return {
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
        maxRight: Math.round(maxRight),
        labelMisaligned,
      };
    });
    assert.ok(mobileAudit.scrollWidth <= mobileAudit.innerWidth + 1,
      `Mobile 390px overflow: scrollWidth=${mobileAudit.scrollWidth} > innerWidth=${mobileAudit.innerWidth}`);
    assert.deepEqual(mobileAudit.labelMisaligned, [], "Mobile voice_engine labels must stay left-aligned");
    assert.deepEqual(errors, [], `Expected zero browser console/page errors, got:\n${errors.join("\n")}`);
  } finally {
    await browser.close();
    await server.close();
  }
});
