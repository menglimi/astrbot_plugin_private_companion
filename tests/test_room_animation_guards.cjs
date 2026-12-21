"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE = path.join(__dirname, "..", "pages", "陪伴小屋");
const ROOM_ANIMATION = fs.readFileSync(path.join(PAGE, "room-animation.js"), "utf8");
const OPTIONAL_MODULES = fs.readFileSync(path.join(PAGE, "optional-modules.js"), "utf8");

class FakeElement {
  constructor(tag) {
    this.tagName = String(tag || "div").toUpperCase();
    this.className = "";
    this.classList = {add() {}, remove() {}, toggle() {}};
    this.textContent = "";
    this.dataset = {};
    this.attributes = {};
    this.children = [];
    this.parentNode = null;
    this.listeners = new Map();
    this.open = false;
    this.disabled = false;
    this.contentWindow = {};
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  getAttribute(name) {
    return Object.hasOwn(this.attributes, name) ? this.attributes[name] : null;
  }
  append(...nodes) {
    for (const node of nodes) {
      if (!node) continue;
      if (node.parentNode) node.remove();
      node.parentNode = this;
      this.children.push(node);
    }
  }
  replaceChildren(...nodes) {
    for (const child of this.children) child.parentNode = null;
    this.children = [];
    this.append(...nodes);
  }
  after(node) {
    if (!this.parentNode || !node) return;
    if (node.parentNode) node.remove();
    const index = this.parentNode.children.indexOf(this);
    node.parentNode = this.parentNode;
    this.parentNode.children.splice(index + 1, 0, node);
  }
  replaceWith(node) {
    if (!this.parentNode || !node) return;
    const index = this.parentNode.children.indexOf(this);
    if (index >= 0) {
      node.parentNode = this.parentNode;
      this.parentNode.children.splice(index, 1, node);
      this.parentNode = null;
    }
  }
  remove() {
    if (!this.parentNode) return;
    const index = this.parentNode.children.indexOf(this);
    if (index >= 0) this.parentNode.children.splice(index, 1);
    this.parentNode = null;
  }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  async click() {
    const handlers = this.listeners.get("click") || [];
    for (const fn of handlers) {
      await fn({target: this});
    }
  }
  showModal() {
    this.open = true;
  }
  close() {
    this.open = false;
    const handlers = this.listeners.get("close") || [];
    for (const fn of handlers) fn();
  }
  focus() {}
  scrollIntoView() {}
  buttonByLabel(label) {
    if (this.tagName === "BUTTON" && this.textContent === label) return this;
    for (const child of this.children) {
      const match = child.buttonByLabel(label);
      if (match) return match;
    }
    return null;
  }
  querySelector(selector) {
    const attrMatch = /^\[data-([a-z0-9-]+)(?:="([^"]+)")?\]$/i.exec(selector);
    const camel = attrMatch ? attrMatch[1].replace(/-([a-z])/g, (_, ch) => ch.toUpperCase()) : "";
    const queue = [...this.children];
    while (queue.length) {
      const node = queue.shift();
      if (attrMatch && Object.hasOwn(node.dataset, camel)) {
        if (!attrMatch[2] || node.dataset[camel] === attrMatch[2]) return node;
      }
      if (selector === "button" && node.tagName === "BUTTON") return node;
      queue.push(...node.children);
    }
    return null;
  }
}

function makeRoomHarness({requestImpl, optionalModules, imageMaterialApi = "/api/gallery"}) {
  const windowListeners = new Map();
  const body = new FakeElement("body");
  const document = {
    body,
    hidden: false,
    createElement: tag => new FakeElement(tag),
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
    addEventListener: () => {},
  };
  const window = {
    CompanionOptionalModules: optionalModules,
    addEventListener(type, fn) {
      if (!windowListeners.has(type)) windowListeners.set(type, []);
      windowListeners.get(type).push(fn);
    },
  };
  const ports = [];
  class FakeMessageChannel {
    constructor() {
      const port1 = {
        onmessage: null,
        closed: false,
        posted: [],
        postMessage(msg) { this.posted.push(msg); },
        close() { this.closed = true; },
      };
      const port2 = {};
      this.port1 = port1;
      this.port2 = port2;
      ports.push(port1);
    }
  }
  const toasts = [];
  const context = {
    window,
    document,
    MessageChannel: FakeMessageChannel,
    voxelController: {setActive() {}, setResident() {}},
    litePerformanceMode: false,
    route: "home",
    lifeTab: "",
    lifeWorkspaceTab: "",
    toast: msg => toasts.push(msg),
    product: {
      roomLayoutScope: () => "scope-1",
      role: () => ({image_material_api: imageMaterialApi, model_api: "/api/models"}),
      roleLabel: () => "小禾",
      relative: p => p,
      request: requestImpl,
    },
  };
  vm.runInNewContext(ROOM_ANIMATION, context);
  return {window, document, windowListeners, ports, toasts};
}

test("room-animation references handler guards missing, null, or non-array inventory.references", async () => {
  const inventories = [{}, {references: null}, {references: "disabled"}, null];
  let idx = 0;
  const harness = makeRoomHarness({
    optionalModules: {
      buildStudioDocument: async () => "<!doctype html><html><body></body></html>",
      checkUpdate: async () => ({updateAvailable: false}),
    },
    requestImpl: async (_method, path) => {
      if (path === "page/room-animation") return {value: null, version: ""};
      return inventories[idx++];
    },
  });

  await harness.window.CompanionRoomAnimation.open();
  const dialog = harness.document.body.children[0];
  const openBtn = dialog.buttonByLabel("打开模板库");
  assert.ok(openBtn);
  await openBtn.click();
  await new Promise(resolve => setTimeout(resolve, 10));

  const frame = dialog.children[0];
  assert.equal(frame.tagName, "IFRAME");
  const receivedPorts = [];
  frame.contentWindow.postMessage = (_msg, _origin, transfer) => receivedPorts.push(...transfer);
  for (const fn of harness.windowListeners.get("message") || []) {
    fn({source: frame.contentWindow, data: "animation-ready"});
  }
  assert.equal(harness.ports.length, 1);
  const port1 = harness.ports[0];

  for (let i = 0; i < inventories.length; i++) {
    await port1.onmessage({data: {id: i + 1, action: "references"}});
  }
  assert.equal(port1.posted.length, inventories.length);
  for (const reply of port1.posted) {
    assert.equal(reply.error, undefined);
    assert.deepEqual(JSON.parse(JSON.stringify(reply.result)), []);
  }
});

test("room-animation references handler safely skips null entries and keeps only active references", async () => {
  const harness = makeRoomHarness({
    optionalModules: {
      buildStudioDocument: async () => "<!doctype html><html><body></body></html>",
      checkUpdate: async () => ({updateAvailable: false}),
    },
    requestImpl: async (_method, path) => {
      if (path === "page/room-animation") return {value: null, version: ""};
      return {
        references: [
          null,
          {asset_id: "a1", state: "archived", label: "旧图", roles: ["r1"]},
          {asset_id: "a2", state: "active", label: "", roles: ["r1"]},
        ],
      };
    },
  });

  await harness.window.CompanionRoomAnimation.open();
  const dialog = harness.document.body.children[0];
  const openBtn = dialog.buttonByLabel("打开模板库");
  assert.ok(openBtn);
  await openBtn.click();
  await new Promise(resolve => setTimeout(resolve, 10));

  const frame = dialog.children[0];
  frame.contentWindow.postMessage = () => {};
  for (const fn of harness.windowListeners.get("message") || []) {
    fn({source: frame.contentWindow, data: "animation-ready"});
  }
  const port1 = harness.ports[0];
  await port1.onmessage({data: {id: 1, action: "references"}});
  assert.deepEqual(JSON.parse(JSON.stringify(port1.posted[0])), {
    id: 1,
    result: [{asset_id: "a2", label: "参考图", roles: ["r1"], role: "小禾"}],
  });
});

test("optional-modules checkUpdate detects newer studio version and stays silent offline", async () => {
  const calls = [];
  let mode = "outdated";
  const context = {
    window: {addEventListener() {}},
    product: {
      async request(method, reqPath, params) {
        calls.push([method, reqPath, params]);
        if (mode === "not_installed") return {installed: {}};
        if (mode === "offline" && params.refresh) throw Object.assign(Error("offline"), {code: "module_unreachable"});
        if (!params.refresh) {
          return {installed: {"role-animation-studio": {version: mode === "current" ? "1.0.3" : "1.0.1"}}};
        }
        return {
          installed: {"role-animation-studio": {version: mode === "current" ? "1.0.3" : "1.0.1"}},
          available: {"role-animation-studio": {version: "1.0.3", total_size: 2048000}},
        };
      },
    },
  };
  vm.runInNewContext(OPTIONAL_MODULES, context);
  const api = context.window.CompanionOptionalModules;

  const outdated = await api.checkUpdate("role-animation-studio", {force: true});
  assert.equal(outdated.updateAvailable, true);
  assert.equal(outdated.installedVersion, "1.0.1");
  assert.equal(outdated.availableVersion, "1.0.3");

  mode = "current";
  const current = await api.checkUpdate("role-animation-studio", {force: true});
  assert.equal(current.updateAvailable, false);

  calls.length = 0;
  mode = "not_installed";
  const notInstalled = await api.checkUpdate("role-animation-studio", {force: true});
  assert.equal(notInstalled.updateAvailable, false);
  assert.equal(calls.length, 1);

  mode = "offline";
  const offline = await api.checkUpdate("role-animation-studio", {force: true});
  assert.equal(offline, null);
});

test("role hub renders non-blocking update banner and removes it after one-click upgrade", async () => {
  const openCalls = [];
  const harness = makeRoomHarness({
    optionalModules: {
      checkUpdate: async () => ({
        id: "role-animation-studio",
        installedVersion: "1.0.1",
        availableVersion: "1.0.3",
        updateAvailable: true,
      }),
      open: async opts => {
        openCalls.push(opts);
        return {installedId: "role-animation-studio"};
      },
    },
    requestImpl: async () => ({value: null, version: ""}),
  });

  await harness.window.CompanionRoomAnimation.open();
  await new Promise(resolve => setImmediate(resolve));

  const dialog = harness.document.body.children[0];
  const banner = dialog.querySelector('[data-role-studio-update="1.0.3"]');
  assert.ok(banner, "expected non-blocking update banner for v1.0.3");
  const upgradeBtn = banner.querySelector("button");
  assert.equal(upgradeBtn.textContent, "更新到 v1.0.3");

  await upgradeBtn.click();
  assert.deepEqual(JSON.parse(JSON.stringify(openCalls)), [{focusId: "role-animation-studio"}]);
  assert.equal(dialog.querySelector('[data-role-studio-update="1.0.3"]'), null);
});
