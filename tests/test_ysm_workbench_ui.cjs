"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const ROOM_YSM_JS = fs.readFileSync(path.join(PAGE_DIR, "room-ysm.js"), "utf8");
const ROOM_CSS = fs.readFileSync(path.join(PAGE_DIR, "room-animation.css"), "utf8");
const TOKENS_CSS = fs.readFileSync(path.join(PAGE_DIR, "tokens.css"), "utf8");
const HOME_BUNDLE_CSS = fs.readFileSync(path.join(PAGE_DIR, "home-bundle.css"), "utf8");
const RIG_SOURCE = fs.readFileSync(
  path.join(PAGE_DIR, "assets", "voxel-source", "panels", "home-room-ysm-rig.source.js"),
  "utf8"
);
const VOXEL_BUNDLE = fs.readFileSync(path.join(PAGE_DIR, "assets", "voxel-room.js"), "utf8");

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, "");
}

function makeFakeElement(tag, attrs = {}) {
  const listeners = new Map();
  const classes = new Set();
  const el = {
    tagName: tag.toUpperCase(),
    attributes: {...attrs},
    dataset: {},
    children: [],
    hidden: false,
    disabled: false,
    value: "",
    textContent: "",
    scrollTop: 0,
    open: true,
    classList: {
      add: name => classes.add(name),
      remove: name => classes.delete(name),
      contains: name => classes.has(name),
      toggle: (name, flag) => {
        if (flag === undefined) {
          if (classes.has(name)) classes.delete(name);
          else classes.add(name);
        } else if (flag) classes.add(name);
        else classes.delete(name);
      },
    },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type);
      if (!list) return;
      const idx = list.indexOf(fn);
      if (idx >= 0) list.splice(idx, 1);
    },
    dispatch(type, event = {}) {
      for (const fn of [...(listeners.get(type) || [])]) fn(event);
    },
    click() {
      this.dispatch("click", {preventDefault() {}});
    },
    setAttribute(key, val) {
      this.attributes[key] = String(val);
    },
    removeAttribute(key) {
      delete this.attributes[key];
    },
    append(...nodes) {
      this.children.push(...nodes);
    },
    replaceChildren(...nodes) {
      this.children = [...nodes];
    },
    closest() { return null; },
    contains() { return false; },
    focus() {},
    select() {},
  };
  for (const [key, val] of Object.entries(attrs)) {
    if (key.startsWith("data-")) {
      const camel = key.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      el.dataset[camel] = val;
    }
  }
  return el;
}

function studioHarness({decodeImage, processHandler}) {
  const keys = [
    "role", "close", "alert", "problem", "retry", "form", "body",
    "sheet-panel", "drop-sheet", "sheet", "sheet-figure", "sheet-image",
    "replace-sheet", "download-sheet", "sheet-intro", "sheet-check",
    "direction", "head", "rough", "generator-title", "generator-link",
    "generator", "drop-source", "input", "source-figure", "source",
    "replace-source", "gallery", "model", "appearance", "prompt",
    "image-info", "generate", "reset", "copy-image",
    "agent", "agent-figure", "agent-image", "need-sheet", "handoff",
    "export-label", "instructions", "copy-task",
    "import-panel", "drop-pack", "pack", "preview", "stage", "canvas",
    "loading", "preview-info", "enable", "reload", "camera", "actions",
    "state", "name", "stats", "current", "toggle", "rename", "editor",
    "title", "replace-tip", "trial-tip", "save", "cancel", "exports",
    "zip", "bb", "replace-pack", "other-pack", "status",
  ];
  const byKey = new Map();
  for (const key of keys) byKey.set(key, makeFakeElement("div", {[`data-ysm-${key}`]: ""}));
  const routeButtons = ["home", "sheet", "agent", "import"].map(r =>
    makeFakeElement("button", {"data-ysm-route": r})
  );
  const dialog = makeFakeElement("dialog");
  dialog.querySelector = selector => {
    const m = selector.match(/^\[data-ysm-([a-z-]+)(?:="([^"]+)")?\]$/);
    if (!m) return null;
    if (m[1] === "route" && m[2]) return routeButtons.find(b => b.dataset.ysmRoute === m[2]) || null;
    return byKey.get(m[1]) || null;
  };
  dialog.querySelectorAll = selector => {
    if (selector === "[data-ysm-route]") return routeButtons;
    if (selector.includes("[data-ysm-go]")) return [];
    return [];
  };

  class FakeImage {
    set src(val) { this._src = val; }
    get src() { return this._src; }
    async decode() {
      if (decodeImage) return decodeImage(this._src);
    }
  }

  const windowObj = {AstrBotPluginPage: {download: async () => {}}};
  const documentObj = {
    createElement(tag) { return makeFakeElement(tag); },
  };
  const sandbox = {
    window: windowObj,
    document: documentObj,
    Image: FakeImage,
    crypto: {getRandomValues: arr => arr.fill(7)},
    requestAnimationFrame: cb => { cb(); return 1; },
    copyTextSafe: async () => true,
    icons() {},
    loadRoomEngine: async () => {},
  };
  vm.runInNewContext(ROOM_YSM_JS, sandbox);

  const room = {actor: {value: null, version: ""}, draft: {}, error: ""};
  let isOpen = false;
  let openToken = 0;
  let dispose = null;

  function openDialog() {
    isOpen = true;
    const token = ++openToken;
    for (const key of keys) byKey.set(key, makeFakeElement("div", {[`data-ysm-${key}`]: ""}));
    byKey.get("model").value = "img-model-1";
    dispose = windowObj.CompanionYsmStudio.open(dialog, {
      room,
      role: "测试角色",
      lite: true,
      current: () => isOpen && token === openToken,
      close: () => { isOpen = false; dispose?.(); },
      retry: async () => {},
      build: async () => ({}),
      save: async () => {},
      process: msg => processHandler(msg),
    });
  }

  return {
    room,
    byKey,
    openDialog,
    closeDialog() { isOpen = false; dispose?.(); },
    async flush() {
      for (let i = 0; i < 8; i++) await new Promise(resolve => setImmediate(resolve));
    },
  };
}

test("closing the studio while image generation is pending or confirmed-failed resets draft state cleanly", async () => {
  let resolveGenerate;
  let generateCalls = 0;
  const validPng = "data:image/png;base64,iVBORw0KGgo=";
  const h = studioHarness({
    processHandler(msg) {
      if (msg.action === "references") return Promise.resolve([]);
      if (msg.action === "image-models") return Promise.resolve({models: [{id: "img-model-1", name: "测试改图"}]});
      if (msg.action === "image-generate") {
        generateCalls++;
        return new Promise((resolve, reject) => { resolveGenerate = {resolve, reject}; });
      }
      return Promise.resolve({});
    },
  });

  // Case 1: Dialog closes while in flight, then server responds `pending`.
  h.room.draft.source = validPng;
  h.room.draft.modelId = "img-model-1";
  h.room.draft.request = {request_id: "ysm-req-1", model_id: "img-model-1", prompt: "p", images: []};
  h.openDialog();
  await h.flush();
  h.byKey.get("generate").click();
  await h.flush();
  assert.equal(generateCalls, 1);
  assert.ok(h.room.draft.inFlight);

  h.closeDialog();
  resolveGenerate.resolve({status: "pending", error: "仍在生成"});
  await h.flush();
  assert.equal(h.room.draft.inFlight, null, "closing dialog must still clear resolved pending inFlight handle");
  assert.ok(h.room.draft.request, "pending request_id stays resumable");

  // Reopening and clicking once immediately polls the server instead of replaying stale pending promise.
  h.openDialog();
  await h.flush();
  h.byKey.get("generate").click();
  await h.flush();
  assert.equal(generateCalls, 2);

  // Case 2: Dialog closes while in flight, then server rejects with confirmed=true.
  h.closeDialog();
  resolveGenerate.reject(Object.assign(Error("模型拒绝请求"), {confirmed: true}));
  await h.flush();
  assert.equal(h.room.draft.inFlight, null);
  assert.equal(h.room.draft.request, null, "confirmed failure after dialog close must clear dead request");
});

test("corrupt generated image unlocks draft controls and never freezes studio in query mode", async () => {
  const validPng = "data:image/png;base64,iVBORw0KGgo=";
  const corruptPng = "data:image/png;base64,CORRUPT";
  const h = studioHarness({
    decodeImage(src) {
      if (src === corruptPng) return Promise.reject(Error("decode failed"));
      return Promise.resolve();
    },
    processHandler(msg) {
      if (msg.action === "references") return Promise.resolve([]);
      if (msg.action === "image-models") return Promise.resolve({models: [{id: "img-model-1", name: "测试改图"}]});
      if (msg.action === "image-generate") {
        return Promise.resolve({status: "succeeded", data_url: corruptPng});
      }
      return Promise.resolve({});
    },
  });

  h.room.draft.source = validPng;
  h.room.draft.modelId = "img-model-1";
  h.room.draft.request = {request_id: "ysm-broken", model_id: "img-model-1", prompt: "p", images: []};
  h.openDialog();
  await h.flush();

  h.byKey.get("generate").click();
  await h.flush();

  assert.equal(h.room.draft.request, null, "corrupt image must clear draft.request instead of locking UI");
  assert.equal(h.room.draft.inFlight, null);
  assert.equal(h.byKey.get("generate").textContent, "生成三视图");
  assert.equal(h.byKey.get("model").disabled, false);
  assert.equal(h.byKey.get("gallery").disabled, false);
  assert.equal(h.byKey.get("status").classList.contains("is-error"), true);
  assert.match(h.byKey.get("status").textContent, /无法显示这张图片/);
});

test("slow decode mid-flight keeps draft locked, prevents stale clobber after reset, and handles null response", async () => {
  const validPng = "data:image/png;base64,iVBORw0KGgo=";
  const generatedPng = "data:image/png;base64,GENERATED";
  const manualPng = "data:image/png;base64,MANUAL";
  let resolveDecode;
  let nextResponse = {status: "succeeded", data_url: generatedPng};

  const h = studioHarness({
    decodeImage(src) {
      if (src === generatedPng) return new Promise(resolve => { resolveDecode = resolve; });
      return Promise.resolve();
    },
    processHandler(msg) {
      if (msg.action === "references") return Promise.resolve([]);
      if (msg.action === "image-models") return Promise.resolve({models: [{id: "img-model-1", name: "测试改图"}]});
      if (msg.action === "image-generate") return Promise.resolve(nextResponse);
      return Promise.resolve({});
    },
  });

  // 1. Mid-decode window: draft.request and draft.inFlight stay active until image decode finishes.
  h.room.draft.source = validPng;
  h.room.draft.modelId = "img-model-1";
  h.room.draft.request = {request_id: "ysm-slow-1", model_id: "img-model-1", prompt: "p", images: []};
  h.openDialog();
  await h.flush();
  h.byKey.get("generate").click();
  await h.flush();
  assert.ok(h.room.draft.request, "request must stay set while generated image is still decoding");
  assert.ok(h.room.draft.inFlight, "inFlight must stay set until image decode finishes");

  // User closes dialog, reopens it mid-decode, clicks reset, and uploads a manual sheet;
  // stale decode settling later must NOT clobber the user's manual sheet.
  h.closeDialog();
  h.openDialog();
  await h.flush();
  assert.ok(h.room.draft.request, "reopened dialog mid-decode still sees active request");
  assert.equal(h.byKey.get("generator").hidden, false, "reopened dialog mid-decode stays on generate view");
  h.byKey.get("reset").click();
  await h.flush();
  assert.equal(h.room.draft.request, null);
  h.room.draft.sheet = manualPng;
  resolveDecode();
  await h.flush();
  assert.equal(h.room.draft.sheet, manualPng, "stale decode after reset must not overwrite manual sheet");

  // 2. Background completion while reopened dialog waits on generate page transitions cleanly to sheet with notice.
  h.room.draft.sheet = "";
  h.room.draft.request = {request_id: "ysm-bg-2", model_id: "img-model-1", prompt: "p", images: []};
  h.byKey.get("generate").click();
  await h.flush();
  h.closeDialog();
  h.openDialog();
  await h.flush();
  assert.equal(h.byKey.get("generator").hidden, false);
  resolveDecode();
  await h.flush();
  assert.equal(h.room.draft.request, null);
  assert.equal(h.room.draft.inFlight, null);
  assert.equal(h.room.draft.sheet, generatedPng);
  assert.equal(h.byKey.get("sheet-panel").hidden, false, "completed background task should advance reopened generate view to sheet");
  assert.equal(h.byKey.get("status").hidden, false);

  // 3. Unexpected null response clears draft.request and draft.inFlight without throwing uncaught TypeError.
  nextResponse = null;
  h.room.draft.request = {request_id: "ysm-null-3", model_id: "img-model-1", prompt: "p", images: []};
  h.openDialog();
  await h.flush();
  h.byKey.get("generate").click();
  await h.flush();
  assert.equal(h.room.draft.request, null, "null response must clear draft.request instead of locking UI");
  assert.equal(h.room.draft.inFlight, null);
  assert.equal(h.byKey.get("status").classList.contains("is-error"), true);
});

test("reopened generate view shows background failure feedback and slow loadCatalog never wipes status notices", async () => {
  const validPng = "data:image/png;base64,iVBORw0KGgo=";
  const generatedPng = "data:image/png;base64,GENERATED";
  let resolveGenerate;
  let resolveCatalog;
  let deferCatalog = false;

  const h = studioHarness({
    processHandler(msg) {
      if (msg.action === "references") {
        if (!deferCatalog) return Promise.resolve([]);
        return new Promise(resolve => { resolveCatalog = () => resolve([]); });
      }
      if (msg.action === "image-models") return Promise.resolve({models: [{id: "img-model-1", name: "测试改图"}]});
      if (msg.action === "image-generate") {
        return new Promise((resolve, reject) => { resolveGenerate = {resolve, reject}; });
      }
      return Promise.resolve({});
    },
  });

  // 1. Background failure while reopened dialog waits on generate page must display error feedback.
  h.room.draft.source = validPng;
  h.room.draft.modelId = "img-model-1";
  h.room.draft.request = {request_id: "ysm-bg-fail", model_id: "img-model-1", prompt: "p", images: []};
  h.openDialog();
  await h.flush();
  h.byKey.get("generate").click();
  await h.flush();
  h.closeDialog();

  deferCatalog = true;
  h.openDialog();
  await h.flush();
  resolveGenerate.resolve({status: "failed", error: "上游改图服务拒绝该图片"});
  await h.flush();
  assert.equal(h.room.draft.request, null);
  assert.equal(h.byKey.get("status").hidden, false, "background failure must show error notice on reopened dialog");
  assert.equal(h.byKey.get("status").classList.contains("is-error"), true);
  assert.match(h.byKey.get("status").textContent, /上游改图服务拒绝该图片/);

  // Slow loadCatalog resolving afterwards must NOT clear the error notice.
  resolveCatalog();
  await h.flush();
  assert.equal(h.byKey.get("status").hidden, false, "slow loadCatalog must preserve background error notice");
  assert.match(h.byKey.get("status").textContent, /上游改图服务拒绝该图片/);

  // 2. Slow loadCatalog resolving after background success must NOT clear the success notice.
  deferCatalog = false;
  h.room.draft.sheet = "";
  h.room.draft.request = {request_id: "ysm-bg-ok", model_id: "img-model-1", prompt: "p", images: []};
  h.openDialog();
  await h.flush();
  h.byKey.get("generate").click();
  await h.flush();
  h.closeDialog();

  deferCatalog = true;
  h.openDialog();
  await h.flush();
  resolveGenerate.resolve({status: "succeeded", data_url: generatedPng});
  await h.flush();
  assert.equal(h.byKey.get("sheet-panel").hidden, false);
  assert.match(h.byKey.get("status").textContent, /三视图已生成/);
  resolveCatalog();
  await h.flush();
  assert.equal(h.byKey.get("status").hidden, false, "slow loadCatalog must preserve background success notice");
  assert.match(h.byKey.get("status").textContent, /三视图已生成/);

  // 3. Clicking reset to abandon an in-flight request: a late rejection must NOT clobber the reset notice.
  deferCatalog = false;
  h.room.draft.request = {request_id: "ysm-abandoned", model_id: "img-model-1", prompt: "p", images: []};
  h.openDialog();
  await h.flush();
  h.byKey.get("generate").click();
  await h.flush();
  h.closeDialog();
  h.openDialog();
  await h.flush();
  h.byKey.get("reset").click();
  await h.flush();
  assert.equal(h.room.draft.request, null);
  assert.equal(h.byKey.get("status").classList.contains("is-error"), false);
  assert.match(h.byKey.get("status").textContent, /重新提交前请核对生图记录/);

  resolveGenerate.reject(Error("ABANDONED_TIMEOUT"));
  await h.flush();
  assert.equal(h.byKey.get("status").classList.contains("is-error"), false, "abandoned rejection after reset must not clobber status");
  assert.match(h.byKey.get("status").textContent, /重新提交前请核对生图记录/);
});

test("previewYsm pauses requestAnimationFrame when hidden, dialog-closed, offscreen, or reduced-motion idle", () => {
  let textureOnLoad;
  const rafQueue = new Map();
  let nextRafId = 1;
  let renderCount = 0;
  let ioCallback = null;
  let docListeners = {};
  let dialogListeners = {};
  let controlListeners = {};

  const mockDialog = {
    open: true,
    addEventListener(type, fn) { (dialogListeners[type] ||= []).push(fn); },
    removeEventListener(type, fn) {
      dialogListeners[type] = (dialogListeners[type] || []).filter(cb => cb !== fn);
    },
  };
  const mockCanvas = {
    clientWidth: 320,
    clientHeight: 320,
    isConnected: true,
    closest: sel => (sel === "dialog" ? mockDialog : null),
  };
  const mockDocument = {
    hidden: false,
    documentElement: {dataset: {motion: "full"}},
    addEventListener(type, fn) { (docListeners[type] ||= []).push(fn); },
    removeEventListener(type, fn) {
      docListeners[type] = (docListeners[type] || []).filter(cb => cb !== fn);
    },
  };
  let reducedMotion = false;
  const mockWindow = {
    devicePixelRatio: 1,
    matchMedia: () => ({matches: reducedMotion}),
  };

  class Vec3 {
    constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
    set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
    copy(v) { this.x = v.x; this.y = v.y; this.z = v.z; return this; }
    sub(v) { this.x -= v.x; this.y -= v.y; this.z -= v.z; return this; }
    add(v) { this.x += v.x; this.y += v.y; this.z += v.z; return this; }
    applyQuaternion() { return this; }
  }
  class Euler {
    constructor(x = 0, y = 0, z = 0, order = "XYZ") { Object.assign(this, {x, y, z, order}); }
    copy(e) { Object.assign(this, e); return this; }
    set(x, y, z, order) { Object.assign(this, {x, y, z, order}); return this; }
  }
  class Group {
    constructor() {
      this.position = new Vec3();
      this.rotation = new Euler();
      this.scale = {setScalar() {}};
      this.children = [];
      this.visible = true;
    }
    add(...items) { this.children.push(...items); }
    removeFromParent() {}
    getWorldPosition(target) { return target.set(0, 1, 0); }
  }
  const THREE = {
    Vector3: Vec3,
    Euler,
    Quaternion: class { setFromEuler() { return this; } },
    BufferGeometry: class {
      setAttribute() {}
      setIndex() {}
      computeVertexNormals() {}
      dispose() {}
    },
    Float32BufferAttribute: class {},
    MeshLambertMaterial: class { dispose() {} },
    Mesh: class extends Group { constructor(geo) { super(); this.geometry = geo; this.userData = {}; } },
    Group,
    Scene: Group,
    Box3: class {
      constructor() { this.min = new Vec3(0, 0, 0); this.max = new Vec3(1, 2, 1); }
      setFromObject() { return this; }
    },
    OrthographicCamera: class {
      constructor() { this.position = new Vec3(); this.zoom = 1; }
      updateProjectionMatrix() {}
    },
    DirectionalLight: class { constructor() { this.position = new Vec3(); } },
    HemisphereLight: class {},
    WebGLRenderer: class {
      setPixelRatio() {}
      setSize() {}
      render() { renderCount++; }
      dispose() {}
      forceContextLoss() {}
    },
    TextureLoader: class {
      load(_url, onLoad) {
        textureOnLoad = onLoad;
        return {dispose() {}};
      }
    },
    MathUtils: {clamp: (v, lo, hi) => Math.max(lo, Math.min(hi, v))},
    SRGBColorSpace: "srgb",
    NearestFilter: 1,
  };
  class OrbitControls {
    constructor() { this.target = new Vec3(); }
    update() {}
    addEventListener(type, fn) { (controlListeners[type] ||= []).push(fn); }
    removeEventListener(type, fn) {
      controlListeners[type] = (controlListeners[type] || []).filter(cb => cb !== fn);
    }
    dispose() {}
  }

  const stripped = RIG_SOURCE
    .split("\n")
    .filter(line => !line.startsWith("import "))
    .join("\n")
    .replace(/export function /g, "function ");
  const sandbox = {
    THREE,
    OrbitControls,
    window: mockWindow,
    document: mockDocument,
    ResizeObserver: class { observe() {} disconnect() {} },
    IntersectionObserver: class {
      constructor(cb) { ioCallback = cb; }
      observe() {}
      disconnect() {}
    },
    requestAnimationFrame(cb) {
      const id = nextRafId++;
      rafQueue.set(id, cb);
      return id;
    },
    cancelAnimationFrame(id) {
      rafQueue.delete(id);
    },
  };
  vm.runInNewContext(stripped + "\nthis.previewYsm = previewYsm;", sandbox);

  const module = {
    atlas: "data:image/png;base64,AA==",
    geometry: {
      description: {texture_width: 16, texture_height: 16},
      bones: [{
        name: "Waist",
        cubes: [{origin: [0, 0, 0], size: [1, 1, 1], uv: {north: {uv: [0, 0], uv_size: [1, 1]}}}],
      }],
    },
  };
  let loadedOk = null;
  const controller = sandbox.previewYsm(mockCanvas, module, ok => { loadedOk = ok; });
  // Before texture load settles, a tick while !rig.ready must not spin rAF polling.
  stepFrame(50);
  assert.equal(rafQueue.size, 0, "must not poll rAF while texture is still loading");
  textureOnLoad({});
  assert.equal(rafQueue.size, 1, "onStatus texture load schedules render");

  function stepFrame(now) {
    const entries = [...rafQueue.entries()];
    rafQueue.clear();
    for (const [, cb] of entries) cb(now);
  }

  // Normal visible idle renders and schedules next frame.
  stepFrame(100);
  assert.equal(loadedOk, true);
  assert.equal(renderCount, 1);
  assert.equal(rafQueue.size, 1);

  // 1. Tab hidden pauses rAF completely.
  mockDocument.hidden = true;
  for (const fn of docListeners.visibilitychange || []) fn();
  assert.equal(rafQueue.size, 0, "hidden tab must cancel rAF immediately");

  // Returning to foreground resumes rendering.
  mockDocument.hidden = false;
  for (const fn of docListeners.visibilitychange || []) fn();
  assert.equal(rafQueue.size, 1);
  stepFrame(200);
  assert.equal(renderCount, 2);

  // 2. Canvas scrolling out of viewport pauses rAF.
  ioCallback([{isIntersecting: false}]);
  assert.equal(rafQueue.size, 0, "offscreen canvas must pause rAF");
  ioCallback([{isIntersecting: true}]);
  assert.equal(rafQueue.size, 1);

  // 3. Reduced-motion + idle stops scheduling continuous 30FPS frames after rendering.
  reducedMotion = true;
  stepFrame(300);
  assert.equal(renderCount, 3);
  assert.equal(rafQueue.size, 0, "reduced-motion idle must not spin 30FPS rAF");

  // User orbiting camera triggers one on-demand render and goes back to zero idle frames.
  for (const fn of controlListeners.change || []) fn();
  assert.equal(rafQueue.size, 1);
  stepFrame(350);
  assert.equal(renderCount, 4);
  assert.equal(rafQueue.size, 0);

  // Switching to walk animates while visible, then stops when parent dialog closes.
  controller.setAction("walk");
  stepFrame(400);
  assert.equal(rafQueue.size, 1);
  mockDialog.open = false;
  for (const fn of dialogListeners.close || []) fn();
  assert.equal(rafQueue.size, 0, "closing dialog must pause rAF immediately");

  controller.dispose();
  assert.equal((docListeners.visibilitychange || []).length, 0);
  assert.equal((dialogListeners.close || []).length, 0);

  // Rebuilt voxel-room.js bundle includes the visibility and intersection pause guards.
  assert.match(VOXEL_BUNDLE, /visibilitychange/);
  assert.match(VOXEL_BUNDLE, /IntersectionObserver/);
});

test("room-animation.css uses semantic theme tokens with zero hardcoded colors and >=44px touch targets", () => {
  const clean = stripComments(ROOM_CSS);
  assert.doesNotMatch(clean, /#[0-9a-fA-F]{3,8}\b/, "room-animation.css must not hardcode hex colors");
  assert.doesNotMatch(clean, /\b(?:rgba?|hsla?)\(/i, "room-animation.css must not hardcode rgb/hsl colors");
  assert.doesNotMatch(clean, /:\s*white\b/i, "room-animation.css must not hardcode white");
  assert.doesNotMatch(clean, /color-scheme\s*:\s*light/i, "dialog.cottage-ysm must inherit theme color-scheme");
  assert.match(clean, /\.cottage-ysm\s+\.ysm-camera\s+button\s*\{[^}]*min-height:\s*44px[^}]*min-width:\s*44px/s);
  assert.match(clean, /\.cottage-ysm\s+\.ysm-camera\s+button:enabled:hover\s*\{[^}]*background:\s*var\(--ysm-pale\)/s);
  assert.match(clean, /\.cottage-ysm\s+\.ysm-icon\s*\{[^}]*width:\s*44px;\s*height:\s*44px/s);
  assert.match(HOME_BUNDLE_CSS, /\/\* room-animation\.css \*\//);
  assert.match(HOME_BUNDLE_CSS, /--ysm-surface:\s*var\(--t-surface\)/);
});

function loadPlaywright() {
  for (const candidate of [
    "playwright",
    path.join(ROOT, "node_modules", "playwright"),
  ]) {
    try {
      return require(candidate);
    } catch {
      // try next
    }
  }
  return null;
}

const playwright = loadPlaywright();

test(
  "Playwright 6-theme WCAG AA contrast and >=44px touch target audit for YSM & module dialogs",
  {skip: !playwright},
  async () => {
    const browser = await playwright.chromium.launch({
      headless: true,
      ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
        ? {executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}
        : {}),
      args: ["--disable-dev-shm-usage"],
    });
    try {
      const page = await browser.newPage({viewport: {width: 1280, height: 800}});
      const html = `<!doctype html>
      <html data-theme="courtyard" data-theme-ready data-room-ready>
        <head>
          <meta charset="utf-8">
          <style>${TOKENS_CSS}\n${ROOM_CSS}</style>
        </head>
        <body>
          <dialog id="ysm" class="cottage-ysm" open>
            <header class="ysm-top">
              <div class="ysm-brand"><h1>YSM 角色</h1><span>测试角色</span></div>
              <button type="button" data-ysm-close class="ysm-icon" aria-label="关闭工作台">×</button>
            </header>
            <div class="ysm-alert" data-ysm-alert><p data-ysm-problem>示例错误提示</p><button type="button">重新读取</button></div>
            <fieldset class="ysm-form">
              <nav>
                <button data-ysm-route="home" aria-current="page">当前角色</button>
                <button data-ysm-route="sheet">准备三视图</button>
              </nav>
              <div class="ysm-body">
                <section class="ysm-grid">
                  <div class="ysm-view">
                    <div class="ysm-art ysm-stage">
                      <div class="ysm-camera">
                        <button data-ysm-view="front">正面</button>
                        <button data-ysm-view="side">侧面</button>
                        <button data-ysm-view="back">背面</button>
                        <button data-ysm-view="reset">↺</button>
                      </div>
                    </div>
                    <div class="ysm-actions">
                      <button data-ysm-pose="idle" aria-pressed="true">站立</button>
                      <button data-ysm-pose="walk" aria-pressed="false">走路</button>
                      <button data-ysm-pose="sit" aria-pressed="false">坐下</button>
                      <button data-ysm-pose="wave" aria-pressed="false">挥手</button>
                    </div>
                  </div>
                  <div class="ysm-stack">
                    <h2>试住预览</h2>
                    <p>检查 <code>delivery/resident.zip</code> 与动作效果。</p>
                    <div class="ysm-note">
                      <h3>操作说明</h3>
                      <p>次要说明文字保持清晰对比度。</p>
                      <details><summary>先用本地粗模试动作</summary><p>折叠说明内容</p></details>
                      <button class="primary">确认入屋</button>
                    </div>
                  </div>
                </section>
              </div>
            </fieldset>
            <div class="ysm-feedback">状态反馈提示</div>
          </dialog>
          <dialog id="mod" class="cottage-module-dialog" open>
            <div class="cottage-module-shell">
              <header class="cottage-module-header">
                <div><h2>小屋字体</h2><p>说明文字</p></div>
                <button type="button" class="cottage-module-close">×</button>
              </header>
              <div class="cottage-module-card">
                <div>
                  <h3>MiSans</h3>
                  <p>字重说明</p>
                  <p class="cottage-module-status">已安装 v1.0</p>
                </div>
                <div class="cottage-module-actions">
                  <button type="button" class="cottage-module-action">下载字体</button>
                  <button type="button" class="cottage-module-action is-muted">移除</button>
                </div>
              </div>
              <p class="cottage-module-feedback is-error">模块检查失败提示</p>
              <footer class="cottage-module-footer">
                <small>移除后使用系统字体。</small>
                <button type="button" class="cottage-module-refresh">检查更新</button>
              </footer>
            </div>
          </dialog>
        </body>
      </html>`;
      await page.setContent(html);

      const themes = ["dawn", "courtyard", "dusk", "night", "walnut", "contrast"];
      for (const theme of themes) {
        await page.evaluate(name => {
          document.documentElement.dataset.theme = name;
        }, theme);
        const metrics = await page.evaluate(() => {
          const parseRgb = str => {
            const m = str.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
            return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : [0, 0, 0];
          };
          const lum = ([r, g, b]) => {
            const c = v => {
              const s = v / 255;
              return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
            };
            return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b);
          };
          const ratio = (fg, bg) => {
            const l1 = lum(parseRgb(fg));
            const l2 = lum(parseRgb(bg));
            return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
          };
          const dialog = document.getElementById("ysm");
          const dialogBg = getComputedStyle(dialog).backgroundColor;
          const noteBg = getComputedStyle(dialog.querySelector(".ysm-note")).backgroundColor;
          const primaryBtn = dialog.querySelector("button.primary");
          const feedback = dialog.querySelector(".ysm-feedback");
          const alertBox = dialog.querySelector(".ysm-alert");
          const alertText = dialog.querySelector("[data-ysm-problem]");
          const summaryRect = dialog.querySelector("summary").getBoundingClientRect();
          const sizes = [...dialog.querySelectorAll("button")].map(btn => {
            const rect = btn.getBoundingClientRect();
            return {label: btn.textContent.trim(), width: rect.width, height: rect.height};
          });
          const mod = document.getElementById("mod");
          const modBg = getComputedStyle(mod).backgroundColor;
          const modCardBg = getComputedStyle(mod.querySelector(".cottage-module-card")).backgroundColor;
          const modPrimary = mod.querySelector(".cottage-module-action:not(.is-muted)");
          const modMuted = mod.querySelector(".cottage-module-action.is-muted");
          const modSizes = [...mod.querySelectorAll("button")].map(btn => {
            const rect = btn.getBoundingClientRect();
            return {label: btn.textContent.trim(), width: rect.width, height: rect.height};
          });
          return {
            colorScheme: getComputedStyle(dialog).colorScheme,
            dialogLuminance: lum(parseRgb(dialogBg)),
            bodyContrast: ratio(getComputedStyle(dialog.querySelector("p")).color, dialogBg),
            headingContrast: ratio(getComputedStyle(dialog.querySelector("h2")).color, dialogBg),
            codeContrast: ratio(getComputedStyle(dialog.querySelector("code")).color, dialogBg),
            noteContrast: ratio(getComputedStyle(dialog.querySelector(".ysm-note p")).color, noteBg),
            primaryContrast: ratio(getComputedStyle(primaryBtn).color, getComputedStyle(primaryBtn).backgroundColor),
            feedbackContrast: ratio(getComputedStyle(feedback).color, getComputedStyle(feedback).backgroundColor),
            alertContrast: ratio(getComputedStyle(alertText).color, getComputedStyle(alertBox).backgroundColor),
            summaryHeight: summaryRect.height,
            sizes,
            modColorScheme: getComputedStyle(mod).colorScheme,
            modLuminance: lum(parseRgb(modBg)),
            modHeadingContrast: ratio(getComputedStyle(mod.querySelector("h2")).color, modBg),
            modDescContrast: ratio(getComputedStyle(mod.querySelector(".cottage-module-header p")).color, modBg),
            modStatusContrast: ratio(getComputedStyle(mod.querySelector(".cottage-module-status")).color, modCardBg),
            modPrimaryContrast: ratio(getComputedStyle(modPrimary).color, getComputedStyle(modPrimary).backgroundColor),
            modMutedContrast: ratio(getComputedStyle(modMuted).color, getComputedStyle(modMuted).backgroundColor),
            modErrorContrast: ratio(getComputedStyle(mod.querySelector(".cottage-module-feedback")).color, modBg),
            modSizes,
          };
        });

        if (theme === "night" || theme === "walnut") {
          assert.equal(metrics.colorScheme, "dark", `${theme} must render dialog in dark color-scheme`);
          assert.ok(metrics.dialogLuminance < 0.08, `${theme} dialog must use dark surface`);
          assert.equal(metrics.modColorScheme, "dark", `${theme} must render module dialog in dark color-scheme`);
          assert.ok(metrics.modLuminance < 0.08, `${theme} module dialog must use dark surface`);
        }
        for (const [label, val] of [
          ["body", metrics.bodyContrast],
          ["heading", metrics.headingContrast],
          ["code", metrics.codeContrast],
          ["note", metrics.noteContrast],
          ["primary", metrics.primaryContrast],
          ["feedback", metrics.feedbackContrast],
          ["alert", metrics.alertContrast],
          ["modHeading", metrics.modHeadingContrast],
          ["modDesc", metrics.modDescContrast],
          ["modStatus", metrics.modStatusContrast],
          ["modPrimary", metrics.modPrimaryContrast],
          ["modMuted", metrics.modMutedContrast],
          ["modError", metrics.modErrorContrast],
        ]) {
          assert.ok(val >= 4.5, `${theme} ${label} contrast ${val.toFixed(2)}:1 < 4.5:1`);
        }
        assert.ok(metrics.summaryHeight >= 44, `${theme} desktop <summary> height ${metrics.summaryHeight}px < 44px`);
        for (const btn of [...metrics.sizes, ...metrics.modSizes]) {
          assert.ok(btn.height >= 44, `${theme} desktop button "${btn.label}" height ${btn.height}px < 44px`);
        }
      }

      // Verify mobile viewport (390x844) touch targets >= 44px including summary, camera, close, and module buttons.
      await page.setViewportSize({width: 390, height: 844});
      const mobileControls = await page.evaluate(() =>
        [...document.querySelectorAll("#ysm button, #ysm summary, #mod button")].map(el => {
          const rect = el.getBoundingClientRect();
          return {
            label: el.textContent.trim(),
            isSquareTarget: el.matches(".ysm-icon, .ysm-camera button, .cottage-module-close"),
            width: rect.width,
            height: rect.height,
          };
        })
      );
      for (const ctrl of mobileControls) {
        assert.ok(ctrl.height >= 44, `mobile control "${ctrl.label}" height ${ctrl.height}px < 44px`);
        if (ctrl.isSquareTarget) {
          assert.ok(ctrl.width >= 44, `mobile square target "${ctrl.label}" width ${ctrl.width}px < 44px`);
        }
      }
    } finally {
      await browser.close();
    }
  }
);
