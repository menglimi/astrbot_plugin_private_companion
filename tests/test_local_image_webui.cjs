"use strict";

/* Frontend contracts for local image backends (ComfyUI / SD WebUI / Forge):
   - One-click connectivity probe + VRAM / queue / Forge / extension / missing-node diagnostics + error advice
   - Immediate VRAM release button
   - ComfyUI built-in templates, raw API JSON visual workflow import, slot mode & output editing, clear-append quick fix
   - SD WebUI / Forge 4-family one-click presets + live probed sampler/scheduler/upscaler/checkpoint dropdowns */

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const WORKBENCH_SOURCE = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/workbench-page.js"), "utf8");
const MODELS_SOURCE = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/models-page.js"), "utf8");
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
  const root = {
    isConnected: true,
    innerHTML: "",
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter(x => x !== fn));
    },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    dispatch(type, target, extra = {}) {
      const event = {type, target, preventDefault() {}, ...extra};
      for (const fn of [...(listeners.get(type) || [])]) fn(event);
    },
    click(selector, dataset = {}) {
      const el = {
        dataset,
        matches: s => s === selector,
        closest: s => (s === selector ? el : null),
      };
      this.dispatch("click", el);
    },
    change(selector, {value, checked, type = "text", files, ...dataset} = {}) {
      const el = {
        dataset, value, checked, type, files,
        matches: s => s === selector,
        closest: s => (s === selector ? el : null),
      };
      this.dispatch("change", el);
    },
    input(selector, {value, checked, type = "text", files, ...dataset} = {}) {
      const el = {
        dataset, value, checked, type, files,
        matches: s => s === selector,
        closest: s => (s === selector ? el : null),
      };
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
    crypto: {randomUUID: () => "local-img-uuid-" + requests.length},
    URL,
    setTimeout: guardTimeout,
    clearTimeout,
    console,
  });
  vm.runInContext(WORKBENCH_SOURCE, ctx);
  vm.runInContext(MODELS_SOURCE, ctx);
  return {page: windowObj.CompanionModelsPage, root, requests};
}

async function openImageTab(h, {comfyui = {}, sd_webui = {}, routes = ["comfyui", "sd_webui"]} = {}) {
  h.page.mount(h.root);
  h.requests.find(r => r.route === "model" && r.method === "GET").resolve({
    tasks: [],
    providers: [],
    host_state: "running",
  });
  await flush();
  h.root.click("[data-model-tab]", {modelTab: "image"});
  h.requests.find(r => r.route === "model/image-schema").resolve({
    image_provider_group: {
      sd_webui: {
        label: "SD WebUI",
        fields: {
          sampler_name: {kind: "text", group: "sampling", storage: "parameters", label: "采样器"},
          scheduler: {kind: "text", group: "sampling", storage: "parameters", label: "调度器"},
          steps: {kind: "integer", group: "sampling", storage: "parameters", label: "采样步数", default: 28, min: 1, max: 150},
          cfg_scale: {kind: "number", group: "sampling", storage: "parameters", label: "CFG", default: 7, min: 1, max: 30, step: 0.1},
          distilled_cfg_scale: {kind: "number", group: "sampling", storage: "parameters", label: "Distilled CFG（Flux / Forge）", min: 0, max: 30, step: 0.1},
          width: {kind: "integer", group: "sampling", storage: "parameters", label: "宽度", default: 768, min: 64, max: 8192, step: 64},
          height: {kind: "integer", group: "sampling", storage: "parameters", label: "高度", default: 768, min: 64, max: 8192, step: 64},
          enable_hr: {kind: "boolean", group: "hires", storage: "parameters", label: "开启 Hires.fix 高清修复", default: false},
          hr_upscaler: {kind: "text", group: "hires", storage: "parameters", label: "高清放大算法"},
          mask_blur: {kind: "integer", group: "inpaint", storage: "parameters", label: "蒙版羽化像素", default: 4, min: 0, max: 64},
          inpaint_full_res: {kind: "boolean", group: "inpaint", storage: "parameters", label: "仅蒙版区域高分重绘", default: true},
          adetailer_enabled: {kind: "boolean", group: "extensions", storage: "parameters", label: "启用 ADetailer 人脸精修", default: false},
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
      comfyui: {base_url: "http://127.0.0.1:8188", timeout_seconds: 300, idle_unload_seconds: 0, workflows: {}, ...comfyui},
      sd_webui: {base_url: "http://127.0.0.1:7860", timeout_seconds: 300, parameters: {}, ...sd_webui},
      operation_routes: {generate: routes, edit: routes},
    },
  });
  await flush();
}

test("ComfyUI local probe displays version, VRAM bar, missing nodes, error advice, and free-vram", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["comfyui"]});
    assert.match(h.root.innerHTML, /data-img-local-probe="comfyui"/);
    assert.match(h.root.innerHTML, /data-img-local-free-vram="comfyui"/);

    // 1. Failed probe renders beginner Chinese troubleshooting advice.
    h.root.click("[data-img-local-probe]", {imgLocalProbe: "comfyui"});
    const failProbe = h.requests.filter(r => r.route === "model/image/local/probe").at(-1);
    assert.equal(failProbe.values.backend, "comfyui");
    assert.equal(failProbe.values.base_url, "http://127.0.0.1:8188");
    failProbe.resolve({
      ok: false, backend: "comfyui", status: 0, elapsed_ms: 14,
      error: "连接失败：Connection refused",
      advice: ["请确认 ComfyUI 已启动且端口号一致（默认 8188）。", "跨机访问请在启动参数中添加 --listen 0.0.0.0。"],
    });
    await flush();
    assert.match(h.root.innerHTML, /model-img-probe-card is-err/);
    assert.match(h.root.innerHTML, /--listen 0\.0\.0\.0/);

    // 2. Successful probe renders version, VRAM bar, queue, and missing nodes.
    h.root.click("[data-img-local-probe]", {imgLocalProbe: "comfyui"});
    const okProbe = h.requests.filter(r => r.route === "model/image/local/probe").at(-1);
    okProbe.resolve({
      ok: true, backend: "comfyui", elapsed_ms: 35, version: "0.3.26",
      devices: [{name: "RTX 4090", vram_total_mb: 24576, vram_free_mb: 18432, vram_used_pct: 25}],
      queue: {running: 1, pending: 2},
      capabilities: {
        checkpoints: ["illustriousXL_v10.safetensors"],
        unets: ["flux1-dev.safetensors"],
        samplers: ["euler", "euler_ancestral"],
        schedulers: ["normal", "simple"],
        has_native_mask: true,
      },
      missing_nodes: ["CustomAlienNode"],
      advice: ["当前工作流缺少节点：CustomAlienNode。"],
    });
    await flush();
    assert.match(h.root.innerHTML, /ComfyUI v0\.3\.26/);
    assert.match(h.root.innerHTML, /RTX 4090/);
    assert.match(h.root.innerHTML, /可用 18\.0 \/ 24\.0 GB/);
    assert.match(h.root.innerHTML, /原生蒙版 LoadImageMask/);
    assert.match(h.root.innerHTML, /CustomAlienNode/);

    // 3. Free VRAM posts to /image/local/free-vram and renders notice.
    h.root.click("[data-img-local-free-vram]", {imgLocalFreeVram: "comfyui"});
    const freeReq = h.requests.filter(r => r.route === "model/image/local/free-vram").at(-1);
    assert.equal(freeReq.values.backend, "comfyui");
    freeReq.resolve({ok: true, backend: "comfyui", message: "已通知 ComfyUI 卸载模型并释放显存（POST /free）。"});
    await flush();
    assert.match(h.root.innerHTML, /已通知 ComfyUI 卸载模型并释放显存/);
  } finally {
    h.page.unmount();
  }
});

test("ComfyUI built-in templates and raw API JSON import populate visual node mapper and save cleanly", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["comfyui"]});

    // 1. Clicking built-in template fetches /image/comfyui/templates lazily and applies route.
    assert.match(h.root.innerHTML, /data-img-comfy-template="flux_txt2img"/);
    h.root.click("[data-img-comfy-template]", {imgComfyTemplate: "flux_txt2img", imgComfyOp: "generate"});
    const tplReq = h.requests.find(r => r.method === "GET" && r.route === "model/image/comfyui/templates");
    assert.ok(tplReq, "template click lazily loads /image/comfyui/templates");
    tplReq.resolve({
      templates: [{
        id: "flux_txt2img",
        name: "Flux 双编码器文生图模板",
        operation: "generate",
        model_family: "flux",
        node_count: 2,
        route: {
          workflow: {
            "4": {class_type: "CLIPTextEncodeFlux", inputs: {t5xxl: "white background", clip_l: ""}, _meta: {title: "Flux 正向"}},
            "9": {class_type: "SaveImage", inputs: {images: ["4", 0]}, _meta: {title: "保存"}},
          },
          mapping: {
            fields: {
              positive_prompt: {node_id: "4", input_name: "t5xxl", kind: "prompt", mode: "append"},
              positive_prompt_2: {node_id: "4", input_name: "clip_l", kind: "prompt", mode: "replace"},
            },
            output_node: "9",
          },
        },
      }],
    });
    await flush();
    assert.match(h.root.innerHTML, /data-img-comfy-mapper="generate"/);
    assert.match(h.root.innerHTML, /Flux 正向/);
    assert.match(h.root.innerHTML, /清空内嵌词并切为替换/);

    // 2. One-click clear-append removes embedded prompt text and switches mode to replace.
    h.root.click("[data-img-comfy-clear-append]", {imgComfyClearAppend: "generate:positive_prompt"});
    assert.doesNotMatch(h.root.innerHTML, /清空内嵌词并切为替换/);

    // 3. Raw API JSON import posts to /image/comfyui/import-workflow and updates mapper.
    h.root.input("[data-img-config-json]", {
      imgConfigJson: "comfy.generate",
      value: JSON.stringify({"1": {class_type: "CLIPTextEncode", inputs: {text: ""}}, "2": {class_type: "SaveImage", inputs: {images: ["1", 0]}}}),
    });
    h.root.click("[data-img-comfy-import]", {imgComfyImport: "generate"});
    const impReq = h.requests.find(r => r.method === "POST" && r.route === "model/image/comfyui/import-workflow");
    assert.ok(impReq);
    assert.equal(impReq.values.operation, "generate");
    assert.equal(impReq.values.probe_nodes, true);
    impReq.resolve({
      ok: true, operation: "generate", node_count: 2, model_family: "illustrious",
      route: {
        workflow: {
          "1": {class_type: "CLIPTextEncode", inputs: {text: ""}, _meta: {title: "正面提示词"}},
          "2": {class_type: "SaveImage", inputs: {images: ["1", 0]}, _meta: {title: "输出图"}},
        },
        mapping: {
          fields: {positive_prompt: {node_id: "1", input_name: "text", kind: "prompt", mode: "replace"}},
          output_node: "2",
        },
      },
      warnings: [], missing_nodes: [], advice: [],
    });
    await flush();
    assert.match(h.root.innerHTML, /已自动识别 2 个节点/);

    // A native select emits input before change. Only the final event can rebuild the form.
    const before = h.root.innerHTML;
    h.root.input("[data-img-comfy-mode]", {imgComfyMode: "generate:positive_prompt", value: "append"});
    h.root.input("[data-img-comfy-output]", {imgComfyOutput: "generate", value: ""});
    assert.ok(h.root.innerHTML === before);

    // 4. Visual mode selector updates mapping mode & saves cleanly.
    h.root.change("[data-img-comfy-mode]", {imgComfyMode: "generate:positive_prompt", value: "append"});
    h.root.change("[data-img-config-field]", {imgConfigField: "comfyui.auto_free_on_oom", type: "checkbox", checked: true});
    h.root.click("[data-img-config-save]");
    const saveReq = h.requests.filter(r => r.route === "model/image/output/save").at(-1);
    assert.ok(saveReq);
    assert.equal(saveReq.values.changes.comfyui.workflows.generate.mapping.fields.positive_prompt.mode, "append");
    assert.equal(saveReq.values.changes.comfyui.auto_free_on_oom, true);
  } finally {
    h.page.unmount();
  }
});

test("SD WebUI / Forge 4-family presets and live probed dropdowns render and persist cleanly", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["sd_webui"]});

    // 1. All 4 preset cards exist; clicking Flux (Forge) sets parameters & model_family.
    assert.match(h.root.innerHTML, /data-img-sd-preset="illustrious"/);
    assert.match(h.root.innerHTML, /data-img-sd-preset="pony"/);
    assert.match(h.root.innerHTML, /data-img-sd-preset="sdxl"/);
    assert.match(h.root.innerHTML, /data-img-sd-preset="flux"/);

    h.root.click("[data-img-sd-preset]", {imgSdPreset: "flux"});
    assert.match(h.root.innerHTML, /已应用「Flux \(Forge\)」推荐参数/);

    // 2. Probing SD WebUI upgrades sampler_name/scheduler/hr_upscaler to live <select> + checkpoint picker.
    h.root.click("[data-img-local-probe]", {imgLocalProbe: "sd_webui"});
    const probeReq = h.requests.find(r => r.route === "model/image/local/probe" && r.values.backend === "sd_webui");
    assert.ok(probeReq);
    probeReq.resolve({
      ok: true, backend: "sd_webui", flavor: "forge", elapsed_ms: 28,
      active_model: "flux1-dev-fp8.safetensors", active_model_family: "flux",
      devices: [{name: "CUDA GPU", vram_total_mb: 16384, vram_free_mb: 10240, vram_used_pct: 37.5}],
      capabilities: {
        models: [
          {title: "flux1-dev-fp8.safetensors", model_name: "flux1-dev-fp8", family_hint: "flux"},
          {title: "illustriousXL_v10.safetensors", model_name: "illustriousXL_v10", family_hint: "illustrious"},
        ],
        samplers: ["Euler", "Euler a", "DPM++ 2M"],
        schedulers: ["Simple", "Karras", "Automatic"],
        upscalers: ["Latent", "R-ESRGAN 4x+ Anime6B"],
        has_adetailer: true,
        has_controlnet: true,
      },
      advice: [],
    });
    await flush();
    assert.match(h.root.innerHTML, /SD WebUI Forge/);
    assert.match(h.root.innerHTML, /ADetailer/);
    assert.match(h.root.innerHTML, /ControlNet \/ IP-Adapter/);
    assert.match(h.root.innerHTML, /<select data-img-config-field="sd_webui\.parameters\.generate\.sampler_name">/);
    assert.match(h.root.innerHTML, /<select data-img-config-field="sd_webui\.parameters\.generate\.scheduler">/);
    assert.match(h.root.innerHTML, /<select data-img-config-field="sd_webui\.parameters\.generate\.hr_upscaler">/);
    assert.match(h.root.innerHTML, /data-img-sd-checkpoint="generate"/);

    // 3. Picking probed checkpoint + toggling Hires.fix saves cleanly.
    h.root.input("[data-img-sd-checkpoint]", {imgSdCheckpoint: "edit", value: "premature"});
    h.root.change("[data-img-sd-checkpoint]", {imgSdCheckpoint: "generate", value: "flux1-dev-fp8.safetensors"});
    h.root.change("[data-img-config-field]", {imgConfigField: "sd_webui.parameters.generate.enable_hr", type: "checkbox", checked: true});
    h.root.click("[data-img-config-save]");
    const saveReq = h.requests.filter(r => r.route === "model/image/output/save").at(-1);
    assert.ok(saveReq);
    assert.equal(saveReq.values.changes.sd_webui.parameters.edit?.override_settings?.sd_model_checkpoint, undefined);
    const savedGen = saveReq.values.changes.sd_webui.parameters.generate;
    assert.equal(saveReq.values.changes.sd_webui.model_family, "flux");
    assert.equal(savedGen.distilled_cfg_scale, 3.5);
    assert.equal(savedGen.sampler_name, "Euler");
    assert.equal(savedGen.scheduler, "Simple");
    assert.equal(savedGen.enable_hr, true);
    assert.equal(savedGen.override_settings.sd_model_checkpoint, "flux1-dev-fp8.safetensors");
  } finally {
    h.page.unmount();
  }
});

test("ComfyUI ignores stale imports after edits and file reads after unmount", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["comfyui"]});
    const edit = value => h.root.input("[data-img-config-json]", {imgConfigJson: "comfy.generate", value});
    const imports = () => h.requests.filter(r => r.route === "model/image/comfyui/import-workflow");
    edit('{"first":true}');
    h.root.click("[data-img-comfy-import]", {imgComfyImport: "generate"});
    edit('{"newer":true}');
    imports()[0].resolve({ok: true, route: {workflow: {"1": {class_type: "OldWorkflow"}}}});
    await flush();
    h.root.click("[data-img-comfy-import]", {imgComfyImport: "generate"});
    assert.equal(imports()[1].values.workflow, '{"newer":true}');
    imports()[1].resolve({ok: false});
    await flush();

    let finishRead;
    const file = {text: () => new Promise(resolve => { finishRead = resolve; })};
    h.root.input("[data-img-comfy-file]", {imgComfyFile: "generate", files: [file]});
    assert.equal(finishRead, undefined);
    h.root.change("[data-img-comfy-file]", {imgComfyFile: "generate", files: [file]});
    h.page.unmount();
    finishRead('{"late":true}');
    await flush();
    assert.equal(imports().length, 2);
  } finally {
    h.page.unmount();
  }
});

test("Local key clearing applies to unsaved actions and can be undone or replaced", async () => {
  const h = makeHarness();
  try {
    const stored = {api_key_set: true};
    await openImageTab(h, {comfyui: stored, sd_webui: stored});
    const toggle = (backend, checked) => h.root.change("[data-img-config-field]", {
      imgConfigField: backend + ".clear_api_key", type: "checkbox", checked,
    });
    const replace = value => h.root.input("[data-img-config-field]", {imgConfigField: "comfyui.api_key", value});
    toggle("comfyui", true);
    assert.match(h.root.innerHTML, /data-img-config-field="comfyui\.api_key"[^>]* disabled/);
    toggle("comfyui", false);
    assert.doesNotMatch(h.root.innerHTML, /data-img-config-field="comfyui\.api_key"[^>]* disabled/);
    h.root.click("[data-img-config-save]");
    assert.ok(!h.requests.some(r => r.route === "model/image/output/save"));
    replace("example-draft");
    toggle("comfyui", true);
    toggle("sd_webui", true);
    h.root.click("[data-img-local-probe]", {imgLocalProbe: "comfyui"});
    h.root.click("[data-img-local-free-vram]", {imgLocalFreeVram: "sd_webui"});
    h.root.input("[data-img-config-json]", {imgConfigJson: "comfy.generate", value: '{"1":{}}'});
    h.root.click("[data-img-comfy-import]", {imgComfyImport: "generate"});
    for (const path of ["local/probe", "local/free-vram", "comfyui/import-workflow"]) {
      const req = h.requests.find(r => r.route === "model/image/" + path);
      assert.equal(req.values.clear_api_key, true, path);
      assert.equal(req.values.api_key, undefined);
      req.resolve({ok: false});
    }
    await flush();
    toggle("comfyui", false);
    replace("new-example");
    h.root.click("[data-img-config-save]");
    const saved = h.requests.find(r => r.route === "model/image/output/save").values.changes;
    assert.equal(saved.comfyui.api_key, "new-example");
    assert.ok(!saved.comfyui.clear_api_key);
    assert.equal(saved.sd_webui.clear_api_key, true);
    assert.ok(!saved.sd_webui.api_key);
  } finally {
    h.page.unmount();
  }
});

test("SD presets and checkpoint selection preserve advanced JSON and shared VAE settings", async () => {
  const h = makeHarness();
  try {
    const shared = {sd_model_checkpoint: "base.safetensors", sd_vae: "shared.vae"};
    await openImageTab(h, {routes: ["sd_webui"], sd_webui: {parameters: {override_settings: shared}}});
    h.root.click("[data-img-local-probe]", {imgLocalProbe: "sd_webui"});
    h.requests.find(r => r.route === "model/image/local/probe").resolve({
      ok: true, capabilities: {models: [{title: "base.safetensors"}], schedulers: ["Simple", "Karras"]},
    });
    await flush();
    assert.match(h.root.innerHTML, /value="base\.safetensors" selected/);
    const advanced = {seed: 42, override_settings: {...shared, sd_vae: "draft.vae", CLIP_stop_at_last_layers: 2}};
    h.root.input("[data-img-config-json]", {imgConfigJson: "sd.generate", value: JSON.stringify(advanced)});
    h.root.click("[data-img-sd-preset]", {imgSdPreset: "flux"});
    h.root.change("[data-img-sd-checkpoint]", {imgSdCheckpoint: "generate", value: ""});
    h.root.change("[data-img-config-field]", {imgConfigField: "sd_webui.parameters.generate.scheduler", value: ""});
    h.root.click("[data-img-config-save]");
    const {parameters} = h.requests.find(r => r.route === "model/image/output/save").values.changes.sd_webui;
    assert.equal(parameters.generate.seed, 42);
    assert.equal(parameters.generate.steps, 24);
    assert.equal(parameters.generate.scheduler, undefined, "server default must omit the sampler option");
    assert.deepEqual({...parameters.generate.override_settings}, {sd_vae: "draft.vae", CLIP_stop_at_last_layers: 2});
    assert.deepEqual({...parameters.override_settings}, shared);
    assert.equal(parameters.edit, undefined);
  } finally {
    h.page.unmount();
  }
});

test("SD checkpoint changes merge with draft overrides and presets keep malformed edits for correction", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["sd_webui"]});
    const edit = value => h.root.input("[data-img-config-json]", {imgConfigJson: "sd.generate", value});
    edit('{"seed":');
    h.root.click("[data-img-sd-preset]", {imgSdPreset: "sdxl"});
    h.root.click("[data-img-config-save]");
    assert.ok(!h.requests.some(r => r.route === "model/image/output/save"));
    assert.match(h.root.innerHTML, /sd\.generate 必须是 JSON 对象/);
    edit('{"override_settings":{"sd_vae":"draft.vae"}}');
    h.root.change("[data-img-sd-checkpoint]", {imgSdCheckpoint: "generate", value: "new.safetensors"});
    h.root.click("[data-img-config-save]");
    const {parameters} = h.requests.find(r => r.route === "model/image/output/save").values.changes.sd_webui;
    assert.deepEqual({...parameters.generate.override_settings}, {sd_vae: "draft.vae", sd_model_checkpoint: "new.safetensors"});
  } finally {
    h.page.unmount();
  }
});

test("Local diagnostics and workflow imports follow the connection draft that sent them", async () => {
  const h = makeHarness();
  try {
    await openImageTab(h, {routes: ["comfyui", "sd_webui"]});
    const last = path => h.requests.filter(r => r.route === "model/image/" + path).at(-1);
    const setUrl = value => h.root.change("[data-img-config-field]", {imgConfigField: "sd_webui.base_url", value});
    const probe = () => h.root.click("[data-img-local-probe]", {imgLocalProbe: "sd_webui"});
    const free = () => h.root.click("[data-img-local-free-vram]", {imgLocalFreeVram: "sd_webui"});
    const parse = () => h.root.click("[data-img-comfy-import]", {imgComfyImport: "generate"});
    h.root.input("[data-img-config-json]", {imgConfigJson: "comfy.generate", value: '{"draft":1}'});
    parse();
    probe();
    free();
    h.root.input("[data-img-config-field]", {imgConfigField: "comfyui.api_key", value: "changed"});
    setUrl("http://localhost:7862");
    last("comfyui/import-workflow").resolve({ok: true, route: {workflow: {"1": {class_type: "OldGraph"}}}});
    last("local/probe").resolve({ok: true, capabilities: {models: [{title: "old-model"}]}});
    last("local/free-vram").resolve({ok: true, message: "old-result"});
    await flush();
    assert.doesNotMatch(h.root.innerHTML, /old-model|old-result|OldGraph/);
    parse();
    assert.equal(last("comfyui/import-workflow").values.workflow, '{"draft":1}');
    last("comfyui/import-workflow").resolve({ok: false});
    probe();
    last("local/probe").resolve({ok: true, capabilities: {models: [{title: "current-model"}]}});
    await flush();
    assert.match(h.root.innerHTML, /current-model/);
    setUrl("");
    const count = h.requests.length;
    probe();
    free();
    assert.equal(h.requests.length, count);
    assert.doesNotMatch(h.root.innerHTML, /current-model/);
  } finally {
    h.page.unmount();
  }
});
