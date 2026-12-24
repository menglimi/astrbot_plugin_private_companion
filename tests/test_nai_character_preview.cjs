"use strict";

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const OUTPUT_JS = fs.readFileSync(path.join(PAGE_DIR, "output-page.js"), "utf8");
const OUTPUT_CSS = fs.readFileSync(path.join(PAGE_DIR, "output-page.css"), "utf8");
const SUBPAGES_BUNDLE_CSS = fs.readFileSync(path.join(PAGE_DIR, "subpages-bundle.css"), "utf8");

async function renderCaptureDetail(detailPayload) {
  const captureHost = {innerHTML: ""};
  const listeners = new Map();
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["[data-output-preview-image]", {
      hidden: true,
      src: "",
      alt: "",
      addEventListener() {},
      removeEventListener() {},
      removeAttribute() {},
    }],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputLocalWorkspace", {innerHTML: ""}],
    ["#outputPromptCaptureWorkspace", captureHost],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);
  const windowObj = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint) {
        if (endpoint === "model/image/output") {
          return {
            settings: {backend: "nai", enabled: true, endpoints: [], operation_routes: {generate: ["nai"], edit: []}, comfyui: {}, sd_webui: {}},
            nai: null,
            revision: "r1",
            host_registered: true,
          };
        }
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: false}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") {
          return {
            enabled: true,
            retention: 40,
            items: [{
              id: detailPayload.id || "0123456789abcdef01234567",
              captured_at: "2026-12-06T12:00:00Z",
              operation: "generate",
              backend: "nai",
              submissions: Array.isArray(detailPayload.submissions) ? detailPayload.submissions.length : 1,
              warning_count: 0,
            }],
          };
        }
        if (endpoint === "model/image/prompts/detail") return detailPayload;
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    addEventListener() {},
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: () => [],
  };
  const ctx = {
    window: windowObj,
    document: windowObj.document,
    crypto: {randomUUID: () => "op"},
    console,
    AbortController,
    Event,
    setTimeout,
    clearTimeout,
    Promise,
    Math,
    Date,
    JSON,
    Object,
    String,
    Number,
    Array,
    Map,
    Set,
    Error,
  };
  vm.runInNewContext(OUTPUT_JS, ctx, {filename: "output-page.js"});
  const settle = async () => {
    for (let i = 0; i < 4; i++) await new Promise(resolve => setImmediate(resolve));
  };
  windowObj.CompanionOutputPage.mount(root);
  await settle();
  listeners.get("click")?.({
    target: {
      closest: () => ({
        disabled: false,
        dataset: {
          outputNativeAction: "capture-open",
          captureId: detailPayload.id || "0123456789abcdef01234567",
        },
      }),
    },
  });
  await settle();
  const html = captureHost.innerHTML;
  windowObj.CompanionOutputPage.unmount();
  return html;
}

test("NAI 5x5 preview renders positioned bubbles, tooltips, and keyboard focus for characters", async () => {
  const html = await renderCaptureDetail({
    id: "0123456789abcdef01234567",
    model_prompt: "2girls, sunset rooftop, warm breeze",
    characters: [
      {prompt: "1girl, silver hair, white cardigan", x: 0.25, y: 0.5},
      {char_caption: "1girl, short black hair, scarf", x: 0.75, y: 0.4},
    ],
    submissions: [{backend: "nai", boundary: "nai_plugin_input", prompts: {prompt_text: "2girls, sunset rooftop"}}],
  });

  assert.match(html, /data-output-nai-character-stage/);
  assert.match(html, /class="output-nai-stage-grid"/);
  assert.match(html, /M20 0V100M40 0V100M60 0V100M80 0V100M0 20H100M0 40H100M0 60H100M0 80H100/);
  assert.match(html, /tabindex="0" data-nai-char-index="1" data-nai-char-x="0\.25" data-nai-char-y="0\.50" style="left:25%;top:50%"/);
  assert.match(html, /tabindex="0" data-nai-char-index="2" data-nai-char-x="0\.75" data-nai-char-y="0\.40" style="left:75%;top:40%"/);
  assert.match(html, /role="tooltip"><strong>#1 \(0\.25, 0\.50\)<\/strong><span>1girl, silver hair, white cardigan<\/span>/);
  assert.match(html, /1girl, short black hair, scarf/);
});

test("NAI 5x5 preview supports request.characters, parameters.characters, clamping, defaults, and 6-slot cap", async () => {
  const htmlFromRequest = await renderCaptureDetail({
    id: "1123456789abcdef01234567",
    model_prompt: "group scene",
    request: {
      characters: [
        {prompt: "left clamped", x: -0.5, y: 1.8},
        {prompt: "defaults on invalid", x: true, y: Number.NaN},
        {prompt: "missing coords"},
        {prompt: "slot 4", x: 0.2, y: 0.2},
        {prompt: "slot 5", x: 0.8, y: 0.8},
        {prompt: "slot 6", x: 1.0, y: 0.0},
        {prompt: "slot 7 should be capped", x: 0.1, y: 0.1},
      ],
    },
    submissions: [],
  });

  assert.match(htmlFromRequest, /data-nai-char-index="1" data-nai-char-x="0\.00" data-nai-char-y="1\.00" style="left:0%;top:100%"/);
  assert.match(htmlFromRequest, /data-nai-char-index="2" data-nai-char-x="0\.50" data-nai-char-y="0\.50" style="left:50%;top:50%"/);
  assert.match(htmlFromRequest, /data-nai-char-index="3" data-nai-char-x="0\.50" data-nai-char-y="0\.50" style="left:50%;top:50%"/);
  assert.match(htmlFromRequest, /data-nai-char-index="6"/);
  assert.doesNotMatch(htmlFromRequest, /data-nai-char-index="7"/);
  assert.doesNotMatch(htmlFromRequest, /slot 7 should be capped/);

  const htmlFromParams = await renderCaptureDetail({
    id: "2123456789abcdef01234567",
    model_prompt: "duo",
    parameters: {
      characters: [{prompt: "from parameters", x: 0.33, y: 0.67}],
    },
    submissions: [],
  });
  assert.match(htmlFromParams, /data-output-nai-character-stage/);
  assert.match(htmlFromParams, /style="left:33%;top:67%"/);
  assert.match(htmlFromParams, /from parameters/);
});

test("NAI 5x5 preview escapes HTML/XSS payloads in prompt and char_caption", async () => {
  const payload = `<img src=x onerror="alert('xss')"><script>evil()</script> & "quote"`;
  const html = await renderCaptureDetail({
    id: "3123456789abcdef01234567",
    model_prompt: "safe",
    characters: [{char_caption: payload, x: 0.4, y: 0.6}],
    submissions: [],
  });

  assert.match(html, /data-output-nai-character-stage/);
  assert.doesNotMatch(html, /<img\s+src=x/i);
  assert.doesNotMatch(html, /<script>evil/i);
  assert.match(html, /&lt;img src=x onerror=&quot;alert\(&#39;xss&#39;\)&quot;&gt;&lt;script&gt;evil\(\)&lt;\/script&gt; &amp; &quot;quote&quot;/);
});

test("Capture records without characters or with empty characters render zero extra preview DOM", async () => {
  const noCharsHtml = await renderCaptureDetail({
    id: "4123456789abcdef01234567",
    model_prompt: "solo portrait, cafe window",
    submissions: [{backend: "nai", boundary: "nai_plugin_input", prompts: {prompt_text: "1girl, cafe"}}],
  });
  assert.doesNotMatch(noCharsHtml, /data-output-nai-character-stage/);
  assert.doesNotMatch(noCharsHtml, /output-nai-stage-/);

  const emptyCharsHtml = await renderCaptureDetail({
    id: "5123456789abcdef01234567",
    model_prompt: "solo portrait",
    characters: [],
    parameters: {characters: []},
    submissions: [],
  });
  assert.doesNotMatch(emptyCharsHtml, /data-output-nai-character-stage/);
  assert.doesNotMatch(emptyCharsHtml, /output-nai-stage-/);
});

test("NAI 5x5 preview CSS uses pure design tokens and stays synced with subpages-bundle.css and page-build.json", () => {
  const stageCssMatch = OUTPUT_CSS.match(/\.output-nai-stage-card[\s\S]*$/);
  assert.ok(stageCssMatch, "output-page.css must define .output-nai-stage-card styles");
  const stageCss = stageCssMatch[0];
  assert.doesNotMatch(stageCss, /#[0-9a-fA-F]{3,8}\b|\brgba?\(/, "NAI preview CSS must not hardcode colors");
  assert.match(SUBPAGES_BUNDLE_CSS, /\.output-nai-stage-card\{/, "subpages-bundle.css must include .output-nai-stage-card");

  const manifest = JSON.parse(fs.readFileSync(path.join(PAGE_DIR, "page-build.json"), "utf8"));
  for (const rel of ["output-page.js", "output-page.css", "home-bundle.css", "subpages-bundle.css", "index.html"]) {
    const raw = fs.readFileSync(path.join(PAGE_DIR, rel), "utf8").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    const normalized = `${raw.replace(/\n+$/, "")}\n`;
    const digest = crypto.createHash("sha256").update(normalized, "utf8").digest("hex");
    assert.equal(manifest.files[rel], digest, `page-build.json hash mismatch for ${rel}`);
  }
});
