"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/layers-page.js"), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));

function createHarness() {
  const requests = [];
  const listeners = new Map();
  let html = "";
  const root = {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(v) { html = v; },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type) { listeners.delete(type); },
    querySelector() { return null; },
  };
  const downloads = [];
  const window = {
    CompanionProduct: {
      request(method, route, body) {
        return new Promise((resolve, reject) => requests.push({ method, route, body, resolve, reject }));
      },
    },
  };
  const document = {
    body: { appendChild() {} },
    createElement() {
      const el = { href: "", download: "", click() { downloads.push({ download: el.download, href: el.href }); }, remove() {} };
      return el;
    },
  };
  const sandbox = {
    window, document, console, setTimeout, clearTimeout,
    Blob: class FakeBlob { constructor(parts) { this.parts = parts; } },
    URL: { createObjectURL: () => "blob:layer-snap", revokeObjectURL() {} },
    crypto: { randomUUID: () => "op-layers-1" },
    Promise, Object, Array, Map, Set, JSON, Date, Number, String, Boolean, Math, Error,
  };
  vm.runInNewContext(source, sandbox, { filename: "layers-page.js" });
  const click = (selector, dataset = {}) => {
    const node = { dataset, matches: () => false, closest: s => (s === selector ? node : null) };
    listeners.get("click")?.({ target: node });
  };
  return { page: window.CompanionLayersPage, root, requests, downloads, click };
}

test("CompanionLayersPage lists layers, inspects diff, deletes with undo snapshot, and purges ghosts", async () => {
  const h = createHarness();
  h.page.mount(h.root);
  assert.equal(h.requests.length, 1);
  assert.equal(h.requests[0].route, "config/layers");

  h.requests[0].resolve({
    summary: { total: 3, active: 1, orphaned: 1, empty_ghost: 1, legacy_duplicate: 0 },
    layers: [
      {
        target_key: "k-install", layer: "installation", display_name: "全局安装默认",
        field_count: 2, groups: ["budget"], revision: 1, updated_at: "2026-12-01T00:00:00Z",
        protected: true, status: "active", status_reason: "全局默认层受保护",
      },
      {
        target_key: "k-orphan", layer: "window", role_id: "role-a", role_name: "林晚",
        scope_kind: "group", native_scope_id: "99999", display_name: "群聊 99999",
        field_count: 2, groups: ["busy_gate"], revision: 3, updated_at: "2026-12-01T01:00:00Z",
        protected: false, status: "orphaned", status_reason: "该会话窗口当前未绑定到此角色",
      },
      {
        target_key: "k-ghost", layer: "window", role_id: "role-a", role_name: "林晚",
        scope_kind: "private", native_scope_id: "10001", display_name: "私聊 10001",
        field_count: 0, groups: [], revision: 1, updated_at: "2026-12-01T02:00:00Z",
        protected: false, status: "empty_ghost", status_reason: "空壳记录",
      },
    ],
  });
  await flush();

  assert.match(h.root.innerHTML, /一键清理 1 个空壳层/);
  assert.match(h.root.innerHTML, /系统基准层/);
  assert.match(h.root.innerHTML, /已解绑孤儿/);
  assert.match(h.root.innerHTML, /群聊 99999/);

  // Inspect diff
  h.click("[data-layers-diff]", { layersDiff: "k-orphan" });
  const diffReq = h.requests.find(r => r.route === "config/layers/diff");
  assert.equal(diffReq.body.target_key, "k-orphan");
  diffReq.resolve({
    target_key: "k-orphan", layer: "window", revision: 3, field_count: 1,
    fields: [{ field_id: "busy_gate.enabled", value: false, fallback_value: true, fallback_source: "role", registered: true }],
  });
  await flush();
  assert.match(h.root.innerHTML, /busy_gate\.enabled/);
  assert.match(h.root.innerHTML, /角色默认/);

  // Ask delete modal -> shows explicit safety copy
  h.click("[data-layers-delete-ask]", { layersDeleteAsk: "k-orphan" });
  assert.match(h.root.innerHTML, /只删除此层设置并恢复继承上级，绝不删除任何聊天记录、记忆、日记或相册/);
  h.click("[data-layers-delete-confirm]", { layersDeleteConfirm: "k-orphan" });
  const delReq = h.requests.find(r => r.route === "config/layers/delete");
  assert.equal(delReq.body.target_key, "k-orphan");
  assert.equal(delReq.body.expected_revision, 3);
  assert.equal(delReq.body.export_snapshot, true);
  delReq.resolve({ deleted: true, deleted_values: 2, snapshot: { format: "companion_v2.layer_snapshot.v1", values: [] } });
  await flush();
  const refreshReq = h.requests.at(-1);
  assert.equal(refreshReq.route, "config/layers");
  refreshReq.resolve({ summary: { total: 2, active: 1, orphaned: 0, empty_ghost: 1, legacy_duplicate: 0 }, layers: [] });
  await flush();
  assert.equal(h.downloads.length, 1);
  assert.match(h.root.innerHTML, /重新下载撤销快照/);

  // Purge ghosts
  h.click("[data-layers-purge-ghosts]");
  const purgeReq = h.requests.find(r => r.route === "config/layers/purge-ghosts");
  assert.ok(purgeReq);
  purgeReq.resolve({ purged_count: 1, purged_keys: ["k-ghost"] });
  await flush();
  h.requests.at(-1).resolve({ summary: { total: 1, active: 1, orphaned: 0, empty_ghost: 0, legacy_duplicate: 0 }, layers: [] });
  await flush();
  assert.match(h.root.innerHTML, /已清理 1 个空壳设置层/);

  h.page.unmount();
});
