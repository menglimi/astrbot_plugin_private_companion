"use strict";

/* Regression & real browser UI verification for ComfyUI / SD WebUI local-probe fixes:
   1. input vs change event guards on data-img-comfy-mode / output / file (no focus loss or double file read)
   2. disabled propagated to imageSchemaBlock controls when saving/loading/testing
   3. clear_api_key respected in probe, free-vram, and comfyui import-workflow
   4. data-img-sd-checkpoint updates both configDraft and configText["sd."+op]
   5. dragleave inside dropzone child elements does not strip .is-dragover
   6. .model-img-file-btn:focus-within & >=44px mobile touch targets verified in Chromium */

const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const PAGES_DIR = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGES_DIR, name), "utf8");
const SHELL_SOURCE = readPage("shell.js");
const WORKBENCH_SOURCE = readPage("workbench-page.js");
const MODELS_SOURCE = readPage("models-page.js");

const flush = async () => {
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
};
const guardTimeout = (callback, delay) => {
  const timer = setTimeout(callback, delay);
  timer.unref?.();
  return timer;
};

function makeHarness() {
  const requests = [];
  const listeners = new Map();
  let renderCount = 0;
  let html = "";
  const root = {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); renderCount += 1; },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      listeners.set(type, (listeners.get(type) || []).filter(x => x !== fn));
    },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    dispatch(type, target, extra = {}) {
      const event = {type, target, preventDefault() {}, ...extra};
      for (const fn of [...(listeners.get(type) || [])]) fn(event);
    },
    click(selector, dataset = {}) {
      const el = {dataset, matches: s => s === selector, closest: s => (s === selector ? el : null)};
      this.dispatch("click", el);
    },
    change(selector, {value, checked, type = "text", files, tagName = "INPUT", ...dataset} = {}) {
      const el = {dataset, value, checked, type, files, tagName, matches: s => s === selector, closest: s => (s === selector ? el : null)};
      this.dispatch("change", el);
    },
    input(selector, {value, checked, type = "text", files, tagName = "INPUT", ...dataset} = {}) {
      const el = {dataset, value, checked, type, files, tagName, matches: s => s === selector, closest: s => (s === selector ? el : null)};
      this.dispatch("input", el);
    },
  };
  const windowObj = {
    setTimeout: guardTimeout,
    clearTimeout,
    addEventListener() {},
    removeEventListener() {},
    CompanionProduct: {
      hosted: () => true,
      identity: () => ({installation_id: "inst-local-img", operator_id: "op-local-img"}),
      role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model"}),
      roleTarget: () => ({scope_kind: "private", roles: [{role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model"}]}),
      selection: () => ({target_id: "target-1", role_id: "role-1"}),
      bridgeNow: () => windowObj.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(windowObj.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      apiGet: (route, params) => new Promise((resolve, reject) => requests.push({method: "GET", route, params, resolve, reject})),
      apiPost: (route, values) => new Promise((resolve, reject) => requests.push({method: "POST", route, values, resolve, reject})),
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    globalThis: windowObj,
    document: {addEventListener() {}, removeEventListener() {}},
    sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    crypto: {randomUUID: () => "uuid-local-img-" + requests.length},
    URL,
    setTimeout: guardTimeout,
    clearTimeout,
    console,
  });
  vm.runInContext(SHELL_SOURCE, ctx);
  vm.runInContext(WORKBENCH_SOURCE, ctx);
  vm.runInContext(MODELS_SOURCE, ctx);
  return {page: windowObj.CompanionModelsPage, windowObj, root, requests, get renderCount() { return renderCount; }};
}

async function openImageTab(h, {comfyui = {}, sd_webui = {}, routes = ["comfyui", "sd_webui"]} = {}) {
  h.page.mount(h.root);
  h.requests.find(r => r.route === "model" && r.method === "GET").resolve({tasks: [], providers: [], host_state: "running"});
  await flush();
  h.root.click("[data-model-tab]", {modelTab: "image"});
  h.requests.find(r => r.route === "model/image-schema").resolve({
    image_provider_group: {
      sd_webui: {
        label: "SD WebUI",
        fields: {
          sampler_name: {kind: "text", group: "sampling", storage: "parameters", label: "采样器"},
          enable_hr: {kind: "boolean", group: "hires", storage: "parameters", label: "开启高清修复", default: false},
          steps: {kind: "integer", group: "sampling", storage: "parameters", label: "步数", default: 28, min: 1, max: 150},
        },
      },
    },
  });
  h.requests.find(r => r.route === "model/image").resolve({
    actions: [
      {action: "image.generate", enabled: true, owner: "image", provider_id: "native", loaded: true, current: true, registered: true, state: "ready"},
      {action: "image.edit", enabled: true, owner: "image", provider_id: "native", loaded: true, current: true, registered: true, state: "ready"},
      {action: "image.mask_edit", enabled: true, owner: "image", provider_id: "native", loaded: true, current: true, registered: true, state: "ready"},
    ],
    enabled: {"image.generate": true, "image.edit": true, "image.mask_edit": true},
    authorization: "checked_for_each_invocation",
    module: {state: "running"},
  });
  await flush();
  h.requests.find(r => r.route === "model/image/output").resolve({
    revision: "a".repeat(64),
    host_registered: true,
    limits: {max_endpoints: 24, comfyui_idle_unload_min: 60, comfyui_idle_unload_max: 3600},
    settings: {
      enabled: true,
      backend: "auto",
      endpoints: [],
      comfyui: {
        base_url: "http://127.0.0.1:8188",
        api_key_set: true,
        timeout_seconds: 300,
        workflows: {
          generate: {
            workflow: {
              "1": {class_type: "CLIPTextEncode", inputs: {text: ""}},
              "2": {class_type: "SaveImage", inputs: {images: ["1", 0]}},
            },
            mapping: {
              fields: {positive_prompt: {node_id: "1", input_name: "text", kind: "prompt", mode: "replace"}},
              output_node: "2",
            },
          },
        },
        ...comfyui,
      },
      sd_webui: {base_url: "http://127.0.0.1:7860", api_key_set: true, timeout_seconds: 300, parameters: {}, ...sd_webui},
      operation_routes: {generate: routes, edit: routes},
    },
  });
  await flush();
}

test("change-only guards prevent focus loss on select input and double file read", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["comfyui"]});
    const beforeRender = h.renderCount;
    // Simulated "input" on select must NOT trigger render().
    h.root.input("[data-img-comfy-mode]", {tagName: "SELECT", imgComfyMode: "generate:positive_prompt", value: "append"});
    h.root.input("[data-img-comfy-output]", {tagName: "SELECT", imgComfyOutput: "generate", value: "2"});
    assert.equal(h.renderCount, beforeRender, "input events on ComfyUI selects must not re-render");

    // Simulated "input" on file input must NOT trigger file.text() / import.
    let fileReads = 0;
    const file = {text: async () => { fileReads += 1; return JSON.stringify({"1": {class_type: "SaveImage", inputs: {}}}); }};
    h.root.input("[data-img-comfy-file]", {imgComfyFile: "generate", files: [file]});
    await flush();
    assert.equal(fileReads, 0, "input event on file input must be ignored");

    h.root.change("[data-img-comfy-file]", {imgComfyFile: "generate", files: [file]});
    await flush();
    assert.equal(fileReads, 1, "change event on file input must read exactly once");
    assert.equal(h.requests.filter(r => r.route === "model/image/comfyui/import-workflow").length, 1);
  } finally {
    h.page.unmount();
  }
});

test("clear_api_key explicitly clears saved credentials across probe, free-vram, and comfyui import", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["comfyui"]});
    h.root.change("[data-img-config-field]", {imgConfigField: "comfyui.clear_api_key", type: "checkbox", checked: true});
    h.root.click("[data-img-local-probe]", {imgLocalProbe: "comfyui"});
    const probeReq = h.requests.filter(r => r.route === "model/image/local/probe").at(-1);
    assert.equal(probeReq.values.clear_api_key, true);
    assert.equal(probeReq.values.api_key, undefined);
    probeReq.resolve({ok: true, backend: "comfyui", capabilities: {}});
    await flush();

    h.root.click("[data-img-local-free-vram]", {imgLocalFreeVram: "comfyui"});
    const freeReq = h.requests.filter(r => r.route === "model/image/local/free-vram").at(-1);
    assert.equal(freeReq.values.clear_api_key, true);
    assert.equal(freeReq.values.api_key, undefined);
    freeReq.resolve({ok: true, backend: "comfyui", message: "ok"});
    await flush();

    h.root.click("[data-img-comfy-import]", {imgComfyImport: "generate"});
    const impReq = h.requests.filter(r => r.route === "model/image/comfyui/import-workflow").at(-1);
    assert.equal(impReq.values.clear_api_key, true);
    assert.equal(impReq.values.api_key, undefined);
  } finally {
    h.page.unmount();
  }
});

test("SD checkpoint selection syncs configText['sd.' + op] and clears override_settings cleanly", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["sd_webui"]});
    h.root.click("[data-img-local-probe]", {imgLocalProbe: "sd_webui"});
    h.requests.filter(r => r.route === "model/image/local/probe").at(-1).resolve({
      ok: true, backend: "sd_webui", flavor: "a1111",
      capabilities: {
        models: [{title: "modelA.safetensors", model_name: "modelA", family_hint: "sdxl"}],
        samplers: ["Euler a"], schedulers: ["Karras"], upscalers: ["Latent"],
      },
    });
    await flush();

    // Unsaved custom JSON keys in 高级 JSON 参数 must survive checkpoint changes.
    h.root.input("[data-img-config-json]", {imgConfigJson: "sd.generate", value: JSON.stringify({custom_extra: 42, steps: 32}, null, 2)});
    h.root.change("[data-img-sd-checkpoint]", {tagName: "SELECT", imgSdCheckpoint: "generate", value: "modelA.safetensors"});
    const jsonMatch = h.root.innerHTML.match(/data-img-config-json="sd\.generate"[^>]*>([\s\S]*?)<\/textarea>/);
    assert.ok(jsonMatch);
    assert.match(jsonMatch[1], /modelA\.safetensors/);
    assert.match(jsonMatch[1], /&quot;custom_extra&quot;: 42/);

    // Clearing checkpoint back to "" clears override_settings from configText["sd." + op] while keeping custom_extra.
    h.root.change("[data-img-sd-checkpoint]", {tagName: "SELECT", imgSdCheckpoint: "generate", value: ""});
    const clearedMatch = h.root.innerHTML.match(/data-img-config-json="sd\.generate"[^>]*>([\s\S]*?)<\/textarea>/);
    assert.ok(clearedMatch);
    assert.doesNotMatch(clearedMatch[1], /modelA\.safetensors/);
    assert.match(clearedMatch[1], /&quot;custom_extra&quot;: 42/);

    // Subpanel <details class="model-img-subpanel"> persists open state across control re-renders.
    assert.match(h.root.innerHTML, /class="model-img-subpanel" data-collapsible-id="models\.image-sd-subpanel:generate:hires"/);
    const subpanelEl = {
      tagName: "DETAILS",
      open: true,
      dataset: {collapsibleId: "models.image-sd-subpanel:generate:hires"},
      getAttribute: k => (k === "data-collapsible-id" ? "models.image-sd-subpanel:generate:hires" : null),
      matches: () => true,
      classList: {add() {}, remove() {}},
    };
    h.root.dispatch("toggle", subpanelEl);
    h.root.change("[data-img-config-field]", {imgConfigField: "sd_webui.parameters.generate.enable_hr", type: "checkbox", checked: true});
    assert.match(h.root.innerHTML, /class="model-img-subpanel" data-collapsible-id="models\.image-sd-subpanel:generate:hires" open/);

    // Also verify schema controls carry disabled while saving.
    h.root.change("[data-img-sd-checkpoint]", {tagName: "SELECT", imgSdCheckpoint: "generate", value: "modelA.safetensors"});
    h.root.click("[data-img-config-save]");
    assert.match(h.root.innerHTML, /data-img-config-field="sd_webui\.parameters\.generate\.enable_hr"[^>]*disabled/);
    assert.match(h.root.innerHTML, /data-img-config-field="sd_webui\.parameters\.generate\.sampler_name"[^>]*disabled/);
    assert.match(h.root.innerHTML, /data-img-config-field="sd_webui\.parameters\.generate\.steps"[^>]*disabled/);
  } finally {
    h.page.unmount();
  }
});

test("dragleave ignores internal child transitions and CSS exposes :focus-within", () => {
  const h = makeHarness();
  try {
    const classList = new Set(["is-dragover"]);
    const child = {};
    const zone = {
      dataset: {imgComfyDropzone: "generate"},
      contains: el => el === child || el === zone,
      classList: {add: c => classList.add(c), remove: c => classList.delete(c)},
    };
    const insideTarget = {closest: s => s === "[data-img-comfy-dropzone]" ? zone : null};
    h.page.mount(h.root);
    h.requests.find(r => r.route === "model" && r.method === "GET").resolve({tasks: [], providers: [], host_state: "running"});
    h.root.click("[data-model-tab]", {modelTab: "image"});

    h.root.dispatch("dragleave", insideTarget, {relatedTarget: child});
    assert.equal(classList.has("is-dragover"), true, "moving onto a child must not clear is-dragover");

    h.root.dispatch("dragleave", insideTarget, {relatedTarget: {outside: true}});
    assert.equal(classList.has("is-dragover"), false, "leaving dropzone must clear is-dragover");

    const css = readPage("models-page.css");
    const bundleCss = readPage("subpages-bundle.css");
    assert.match(css, /\.model-img-file-btn:focus-within\s*\{[^}]*outline:/);
    assert.match(bundleCss, /\.model-img-file-btn:focus-within\s*\{[^}]*outline:/);
  } finally {
    h.page.unmount();
  }
});

test("Playwright Chromium verifies keyboard focus, select focus preservation, :focus-within, and >=44px mobile touch targets", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const server = http.createServer(async (req, res) => {
    const pathname = decodeURIComponent(new URL(req.url, "http://test").pathname);
    if (pathname === "/test-models.html") {
      res.setHeader("Content-Type", "text/html; charset=utf-8");
      res.end(`<!doctype html><html lang="zh-CN" data-theme="dawn" data-theme-ready="1" data-room-ready="1"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
        <link rel="stylesheet" href="/home-bundle.css"><link rel="stylesheet" href="/subpages-bundle.css">
      </head><body><main id="host" class="model-workspace"></main></body></html>`);
      return;
    }
    const file = pathname.slice(1);
    const types = {".js": "application/javascript", ".css": "text/css", ".html": "text/html"};
    try {
      const content = fs.readFileSync(path.join(PAGES_DIR, file));
      res.setHeader("Content-Type", types[path.extname(file)] || "application/octet-stream");
      res.end(content);
    } catch (_) {
      res.writeHead(404);
      res.end();
    }
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const launchOpts = {headless: true, args: ["--disable-dev-shm-usage"]};
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE) launchOpts.executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;
  const browser = await chromium.launch(launchOpts);
  t.after(async () => {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  });

  const page = await browser.newPage({viewport: {width: 1280, height: 900}});
  const port = server.address().port;
  await page.goto(`http://127.0.0.1:${port}/test-models.html`);
  await page.addScriptTag({content: `
    window.CompanionProduct = {
      hosted: () => true,
      identity: () => ({installation_id: "pw-local-img", operator_id: "op-pw"}),
      role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model"}),
      roleTarget: () => ({scope_kind: "private", roles: [{role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model"}]}),
      selection: () => ({target_id: "target-1", role_id: "role-1"}),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => Promise.resolve(window.AstrBotPluginPage),
    };
    window.AstrBotPluginPage = {
      async apiGet(route) {
        if (route === "model") return {tasks: [], providers: [], host_state: "running"};
        if (route === "model/image-schema") return {
          image_provider_group: {
            sd_webui: {
              label: "SD WebUI",
              fields: {
                enable_hr: {kind: "boolean", group: "hires", storage: "parameters", label: "开启高清修复", default: false},
              },
            },
          },
        };
        if (route === "model/image") return {
          actions: [
            {action: "image.generate", enabled: true, owner: "image", provider_id: "native", loaded: true, current: true, registered: true, state: "ready"},
            {action: "image.edit", enabled: true, owner: "image", provider_id: "native", loaded: true, current: true, registered: true, state: "ready"},
            {action: "image.mask_edit", enabled: true, owner: "image", provider_id: "native", loaded: true, current: true, registered: true, state: "ready"},
          ],
          enabled: {"image.generate": true, "image.edit": true, "image.mask_edit": true},
          authorization: "checked_for_each_invocation", module: {state: "running"},
        };
        if (route === "model/image/output") return {
          revision: "${"a".repeat(64)}", host_registered: true, limits: {max_endpoints: 24, comfyui_idle_unload_min: 60, comfyui_idle_unload_max: 3600},
          settings: {
            enabled: true, backend: "auto", endpoints: [],
            comfyui: {base_url: "http://127.0.0.1:8188", timeout_seconds: 300, workflows: {
              generate: {
                workflow: {"1": {class_type: "CLIPTextEncode", inputs: {text: ""}}, "2": {class_type: "SaveImage", inputs: {images: ["1", 0]}}},
                mapping: {fields: {positive_prompt: {node_id: "1", input_name: "text", kind: "prompt", mode: "replace"}}, output_node: "2"},
              },
            }},
            sd_webui: {base_url: "http://127.0.0.1:7860", timeout_seconds: 300, parameters: {}},
            operation_routes: {generate: ["comfyui", "sd_webui"], edit: ["comfyui", "sd_webui"]},
          },
        };
        return {};
      },
      async apiPost() { return {ok: true}; },
    };
  `});
  await page.addScriptTag({url: `http://127.0.0.1:${port}/shell.js`});
  await page.addScriptTag({url: `http://127.0.0.1:${port}/workbench-page.js`});
  await page.addScriptTag({url: `http://127.0.0.1:${port}/models-page.js`});
  await page.evaluate(() => {
    window.CompanionModelsPage.mount(document.getElementById("host"), {initialTab: "image"});
  });
  await page.waitForSelector('[data-collapsible-id="models.image-workflow:comfy.generate"]', {state: "attached"});
  await page.evaluate(() => {
    document.querySelectorAll(".model-img-route-details, .model-img-workflow").forEach(d => { d.open = true; });
  });
  await page.waitForSelector('[data-img-comfy-mode="generate:positive_prompt"]', {state: "attached"});

  // 1. Real Chromium :focus-within on hidden <input type="file"> shows visible outline on .model-img-file-btn.
  await page.focus('[data-img-comfy-file="generate"]');
  const outlineStyle = await page.evaluate(() => {
    const btn = document.querySelector(".model-img-file-btn");
    const cs = getComputedStyle(btn);
    return {style: cs.outlineStyle, width: parseFloat(cs.outlineWidth)};
  });
  assert.notEqual(outlineStyle.style, "none");
  assert.ok(outlineStyle.width >= 2);

  // 2. Dispatching synthetic "input" on <select> does NOT destroy activeElement focus.
  await page.focus('[data-img-comfy-mode="generate:positive_prompt"]');
  const keptFocus = await page.evaluate(() => {
    const sel = document.querySelector('[data-img-comfy-mode="generate:positive_prompt"]');
    sel.dispatchEvent(new Event("input", {bubbles: true}));
    return document.activeElement === sel;
  });
  assert.equal(keptFocus, true);

  // 3. SD WebUI Hires.fix subpanel stays open across checkbox interaction (CompanionCollapsibleState).
  await page.click('.model-img-subpanel[data-collapsible-id="models.image-sd-subpanel:generate:hires"] > summary');
  await page.waitForSelector('input[data-img-config-field="sd_webui.parameters.generate.enable_hr"]', {state: "visible"});
  await page.click('input[data-img-config-field="sd_webui.parameters.generate.enable_hr"]');
  const subpanelRemainsOpen = await page.evaluate(() => {
    const det = document.querySelector('.model-img-subpanel[data-collapsible-id="models.image-sd-subpanel:generate:hires"]');
    const box = det?.querySelector('input[data-img-config-field="sd_webui.parameters.generate.enable_hr"]');
    return Boolean(det?.open && box?.checked);
  });
  assert.equal(subpanelRemainsOpen, true, "SD WebUI subpanel must remain open after toggling controls inside it");

  // 4. Mobile viewport >= 44px touch targets for local probe, workflow controls, subpanel summary, and preset cards.
  await page.setViewportSize({width: 390, height: 844});
  const heights = await page.evaluate(() => {
    const probe = document.querySelector('[data-img-local-probe="comfyui"]');
    const file = document.querySelector(".model-img-file-btn");
    const mode = document.querySelector('[data-img-comfy-mode="generate:positive_prompt"]');
    const subSummary = document.querySelector('.model-img-subpanel[data-collapsible-id="models.image-sd-subpanel:generate:hires"] > summary');
    const presetCard = document.querySelector(".model-img-preset-card");
    return {
      probeBtn: Math.round(probe.getBoundingClientRect().height),
      probeOffset: probe.offsetHeight,
      fileBtn: Math.round(file.getBoundingClientRect().height),
      fileOffset: file.offsetHeight,
      modeSelect: Math.round(mode.getBoundingClientRect().height),
      modeOffset: mode.offsetHeight,
      subSummary: Math.round(subSummary.getBoundingClientRect().height),
      subSummaryOffset: subSummary.offsetHeight,
      presetCard: Math.round(presetCard.getBoundingClientRect().height),
      presetCardOffset: presetCard.offsetHeight,
    };
  });
  assert.ok(heights.probeBtn >= 44 && heights.probeOffset >= 44, `probeBtn=${heights.probeBtn}/${heights.probeOffset}`);
  assert.ok(heights.fileBtn >= 44 && heights.fileOffset >= 44, `fileBtn=${heights.fileBtn}/${heights.fileOffset}`);
  assert.ok(heights.modeSelect >= 44 && heights.modeOffset >= 44, `modeSelect=${heights.modeSelect}/${heights.modeOffset}`);
  assert.ok(heights.subSummary >= 44 && heights.subSummaryOffset >= 44, `subSummary=${heights.subSummary}/${heights.subSummaryOffset}`);
  assert.ok(heights.presetCard >= 44 && heights.presetCardOffset >= 44, `presetCard=${heights.presetCard}/${heights.presetCardOffset}`);
});
