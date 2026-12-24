"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/output-page.js"), "utf8");
const selectors = [
  '[data-output-content-stat="works"]',
  '[data-output-content-stat="candidates"]',
  '[data-output-content-stat="updated"]',
  "[data-output-content-preview]",
  "[data-output-content-preview-count]",
  "[data-output-content-preview-updated]",
  "[data-output-native-notice]",
];

function fixture(nai = null, album = {}) {
  const nodes = new Map(selectors.map(selector => [selector, [{textContent: "初始值", hidden: false,
    classList: {toggle() {}}}]]));
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);
  const requests = [];
  let observabilityFailure = false;
  let reconnectFailureCode = "";
  let outputFailure = false;
  let manifestFailure = false;
  let observationItems = [];
  const listeners = new Map();
  let outputSettings = {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {},
    operation_routes: {generate: [], edit: []}};
  const role = {role_id: "role-a", model_api: "model", image_material_api: "image-materials"};
  let scope = "role-a";
  const window = {
    CompanionConfirm: album.confirm || (async () => true),
    CompanionProduct: {
      scopeKey: () => scope,
      role: () => role,
      targets: () => album.targets || [],
      relative: value => value,
      async request(method, endpoint, body) {
        requests.push({method, endpoint, body});
        if (album.request && /\/(album|references)(\/|$)/.test(endpoint)) return album.request(method, endpoint, body);
        if (endpoint === "integration/manifest") {
          if (manifestFailure) throw Object.assign(new Error("network failed"), {code: "network_error"});
          return {nai};
        }
        if (endpoint === "model/image/observability") {
          if (observabilityFailure) throw Object.assign(new Error("network failed"), {code: "network_error"});
          return {images: {total: 1, items: observationItems}, content: {available: true, works_count: 2,
            candidate_count: 1, updated_at: "2026-10-12T04:05:00Z"}};
        }
        if (endpoint === "model/image/output/save") outputSettings = body.changes;
        if (endpoint === "model/image/output" && outputFailure) throw new Error("角色配置暂不可读");
        if (endpoint === "model/image/output" || endpoint === "model/image/output/save")
          return {settings: outputSettings, nai, revision: "r1", host_registered: false};
        if (endpoint === "model/image/output/reconnect") {
          if (reconnectFailureCode) throw Object.assign(new Error(reconnectFailureCode), {code: reconnectFailureCode});
          return {reconnected: true, host_registered: true};
        }
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [{image_id: "img-1",
          thumbnail: "data:image/png;base64,AAA", width: 512, height: 512,
          created_at: "2026-10-12T04:05:00Z", action: "image.generate"}], next_cursor: null};
        if (endpoint === "image-materials/album/export") return {filename: "album.zip",
          data_url: "data:application/zip;base64,AAA", count: 1};
        if (endpoint === "image-materials/album/hide") return {hidden: 1, hidden_total: 1};
        if (endpoint === "image-materials/album/open-folder") return {
          path: "C:\\data\\media\\generated-album\\role-a",
          opened: true,
          synced_count: body.sync === false ? 0 : 1,
          total_count: body.sync === false ? null : 1,
        };
        throw new Error(`unexpected request: ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(type, listener) {listeners.set(type, listener);},
    removeEventListener() {},
    contains() {return true;},
    querySelector(selector) {return single.get(selector) || null;},
    querySelectorAll(selector) {return nodes.get(selector) || [];},
  };
  const context = {window, document: window.document, crypto: {randomUUID: () => "synthetic-op"}, console, AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON,
    Object, String, Array, Map, Set, Error};
  vm.runInNewContext(source, context, {filename: "output-page.js"});
  return {page: window.CompanionOutputPage, nodes, single, requests, root,
    changeScope(value) {scope = value;},
    toggleNai(operation, checked) {
      const target = {matches: selector => selector === "[data-output-nai-operation]",
        dataset: {outputNaiOperation: operation}, checked};
      listeners.get("input")({target});
    },
    failObservability(value) {observabilityFailure = value;},
    setObservations(value) {observationItems = value;},
    clearRole() {delete role.model_api; delete role.image_material_api;},
    failOutput(value) {outputFailure = value;},
    failManifest(value) {manifestFailure = value;},
    failReconnect(code) {reconnectFailureCode = code;},
    clickReconnect() {
      const target = {disabled: false, dataset: {outputNativeAction: "reconnect"}};
      listeners.get("click")?.({target: {closest: () => target}});
    },
    clickAlbum(index) {
      const target = {disabled: false, dataset: {outputNativeAction: "album-open",
        outputImageIndex: String(index)}};
      listeners.get("click")?.({target: {closest: () => target}});
    },
    clickAction(action, dataset = {}) {
      const target = {disabled: false, dataset: {outputNativeAction: action, ...dataset}};
      listeners.get("click")?.({target: {closest: () => target}});
    },
    toggleAlbum(imageId, checked = true) {
      const target = {matches: selector => selector === "[data-output-album-select]",
        dataset: {outputAlbumSelect: imageId}, checked};
      listeners.get("change")?.({target});
    }};
}

test("Content summary renders real counts and clears stale values after a failed reread", async () => {
  const state = fixture();
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));

  assert.equal(state.nodes.get('[data-output-content-stat="works"]')[0].textContent, "2");
  assert.equal(state.nodes.get('[data-output-content-stat="candidates"]')[0].textContent, "1");
  assert.match(state.nodes.get("[data-output-content-preview]")[0].textContent, /2 部已关联作品 · 1 份续写候选稿/);
  assert.ok(state.requests.some(request => request.endpoint === "model/image/observability"));

  state.failObservability(true);
  await state.page.refreshObservability();
  assert.equal(state.nodes.get('[data-output-content-stat="works"]')[0].textContent, "—");
  assert.equal(state.nodes.get('[data-output-content-stat="candidates"]')[0].textContent, "—");
  assert.equal(state.nodes.get("[data-output-content-preview]")[0].textContent, "Content 作品数据暂不可用");

  state.page.unmount();
});

test("Reconnect failures show a specific V2 session recovery hint", async () => {
  const state = fixture();
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  state.failReconnect("staging_session_still_stopping");
  state.clickReconnect();
  await new Promise(resolve => setImmediate(resolve));

  assert.equal(state.nodes.get("[data-output-native-notice]")[0].textContent,
    "V2 当前会话仍在停止，请稍等片刻后再重连。");
  state.page.unmount();
});

test("NAI failures in the existing image log show a Chinese explanation", async () => {
  const state = fixture();
  state.setObservations([{action: "image.generate", state: "failed",
    created_at: "2026-11-02T05:00:00Z", error_code: "image_usage_unavailable"}]);
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  const html = state.single.get("#outputObservationWorkspace").innerHTML;
  assert.match(html, /NAI 未提供费用信息，当前金额硬限制下未提交请求/);
  assert.doesNotMatch(html, /image_usage_unavailable/);
  state.page.unmount();
});

test("NAI output controls read plugin status and save independent generation and edit routes", async () => {
  const state = fixture({installed: true, available: true, call_mode: "openai",
    api_profile: "starbridge", default_model: "nai-diffusion-5-full", operations: ["generate", "edit"]});
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  const host = state.single.get("#outputNaiWorkspace");
  assert.match(host.innerHTML, /output-capability-card output-nai-backend/);
  assert.match(host.innerHTML, /采样参数和默认负面提示词均沿用/);
  assert.match(host.innerHTML, /星桥（Almoon）/);
  assert.match(host.innerHTML, /nai-diffusion-5-full/);
  assert.doesNotMatch(host.innerHTML, /data-output-nai-operation="edit"[^>]*disabled/);
  state.toggleNai("generate", true);
  state.toggleNai("edit", true);
  state.toggleNai("edit", false);
  state.clickAction("save");
  await new Promise(resolve => setImmediate(resolve));
  const saved = state.requests.find(item => item.endpoint.endsWith("/save"));
  assert.deepEqual(JSON.parse(JSON.stringify(saved.body.changes.operation_routes)),
    {generate: ["nai"], edit: []});
  assert.equal(saved.body.changes.enabled, true);
  state.page.unmount();
});

test("NAI direct mode keeps unsupported edit controls disabled", async () => {
  const state = fixture({installed: true, available: true, call_mode: "direct", operations: ["generate"]});
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  const html = state.single.get("#outputNaiWorkspace").innerHTML;
  assert.match(html, /data-output-nai-operation="edit" disabled/);
  assert.doesNotMatch(html, /data-output-nai-operation="generate" disabled/);
  assert.match(html, /data-output-nai-multi-char="unavailable"/);
  assert.match(html, /多角色分槽：未就绪（仅官方协议 V4\.5\/V5 可用）/);
  state.page.unmount();
});

test("NAI multi-char status chip shows ready state for supports_multi_char or characters_supported", async () => {
  const readyState = fixture({
    installed: true,
    available: true,
    call_mode: "openai",
    api_profile: "starbridge",
    default_model: "nai-diffusion-4-5-full",
    operations: ["generate", "edit"],
    supports_multi_char: true,
  });
  readyState.page.mount(readyState.root);
  await new Promise(resolve => setImmediate(resolve));
  const readyHtml = readyState.single.get("#outputNaiWorkspace").innerHTML;
  assert.match(readyHtml, /class="output-status-chip is-ready" data-output-nai-multi-char="ready"/);
  assert.match(readyHtml, /多角色分槽：已就绪（V4\.5\/V5 官方协议）/);
  readyState.page.unmount();

  const compatReadyState = fixture({
    installed: true,
    available: true,
    call_mode: "openai",
    default_model: "nai-diffusion-5-full",
    operations: ["generate", "edit"],
    characters_supported: true,
  });
  compatReadyState.page.mount(compatReadyState.root);
  await new Promise(resolve => setImmediate(resolve));
  const compatHtml = compatReadyState.single.get("#outputNaiWorkspace").innerHTML;
  assert.match(compatHtml, /class="output-status-chip is-ready" data-output-nai-multi-char="ready"/);
  assert.match(compatHtml, /多角色分槽：已就绪（V4\.5\/V5 官方协议）/);
  compatReadyState.page.unmount();

  const v3State = fixture({
    installed: true,
    available: true,
    call_mode: "openai",
    default_model: "nai-diffusion-3",
    operations: ["generate", "edit"],
    supports_multi_char: false,
    characters_supported: false,
  });
  v3State.page.mount(v3State.root);
  await new Promise(resolve => setImmediate(resolve));
  const v3Html = v3State.single.get("#outputNaiWorkspace").innerHTML;
  assert.match(v3Html, /class="output-status-chip" data-output-nai-multi-char="unavailable"/);
  assert.match(v3Html, /多角色分槽：未就绪（仅官方协议 V4\.5\/V5 可用）/);
  v3State.page.unmount();
});

test("an uninstalled NAI plugin has no configuration controls or dead links", async () => {
  const state = fixture({installed: false, available: false, operations: []});
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  const host = state.single.get("#outputNaiWorkspace");
  assert.equal(host.hidden, true);
  assert.equal(host.innerHTML, "");
  state.page.unmount();
});

test("an installed but disabled NAI plugin shows the repair action without enabling generation", async () => {
  const state = fixture({installed: true, available: false, reason: "nai_plugin_disabled", operations: []});
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  const host = state.single.get("#outputNaiWorkspace");
  assert.equal(host.hidden, false);
  assert.match(host.innerHTML, /NAI 插件已停用/);
  assert.match(host.innerHTML, /data-output-nai-operation="generate" disabled/);
  assert.doesNotMatch(host.innerHTML, /href=/);
  state.page.unmount();
});

test("a role reread failure clears a previous NAI ready state", async () => {
  const state = fixture({installed: true, available: true, operations: ["generate"]});
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  state.failOutput(true);
  await state.page.refresh();
  assert.match(state.single.get("#outputNaiWorkspace").innerHTML, /NAI 状态暂不可读/);
  assert.doesNotMatch(state.single.get("#outputNaiWorkspace").innerHTML, /已就绪/);
  state.page.unmount();
});

test("NAI remains visible before account and persona setup without saving any routes", async () => {
  const state = fixture({installed: true, available: true, call_mode: "direct",
    default_model: "nai-diffusion-4-5-full", operations: ["generate"]});
  state.clearRole();
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  const html = state.single.get("[data-output-native-selector]").innerHTML
    + state.single.get("#outputNaiWorkspace").innerHTML;
  assert.match(html, /NAI 后端/);
  assert.match(html, /已就绪/);
  assert.match(html, /nai-diffusion-4-5-full/);
  assert.match(html, /配置账号并绑定人格/);
  assert.match(html, /data-manage="host"/);
  assert.match(html, /data-output-nai-operation="generate" disabled/);
  assert.match(html, /data-output-nai-operation="edit" disabled/);
  assert.equal(state.single.get(".output-image-status span").textContent, "选择账号与人格后显示最近产出");
  state.toggleNai("generate", true);
  state.clickAction("save");
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(state.requests.some(item => item.endpoint === "integration/manifest"));
  assert.ok(state.requests.every(item => item.method === "GET"));
  assert.ok(state.requests.every(item => !item.endpoint.startsWith("model/")));
  state.page.unmount();
});

test("a failed role configuration read keeps the NAI section visible with disabled controls", async () => {
  const state = fixture({installed: true, available: true, call_mode: "direct", operations: ["generate"]});
  state.failOutput(true);
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  const html = state.single.get("[data-output-native-selector]").innerHTML
    + state.single.get("#outputNaiWorkspace").innerHTML;
  assert.match(html, /角色配置暂不可读/);
  assert.match(html, /NAI 后端/);
  assert.match(html, /NAI 状态暂不可读/);
  assert.doesNotMatch(html, /未检测到已启用/);
  assert.match(html, /data-output-nai-operation="generate" disabled/);
  state.page.unmount();
});

test("unconfigured NAI rereads do not retain a stale ready state after a detection failure", async () => {
  const state = fixture({installed: true, available: true, call_mode: "direct", operations: ["generate"]});
  state.clearRole();
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));
  state.failManifest(true);
  await state.page.refresh();
  const html = state.single.get("#outputNaiWorkspace").innerHTML;
  assert.match(html, /NAI 状态暂不可读/);
  assert.doesNotMatch(html, /已就绪/);
  assert.match(html, /data-output-nai-operation="generate" disabled/);
  state.page.unmount();
});

test("output page renders the generated image gallery and opens a preview", async () => {
  const state = fixture();
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));

  const gallery = state.single.get("#outputAlbumWorkspace");
  assert.match(gallery.innerHTML, /output-album-card/);
  assert.match(gallery.innerHTML, /data-output-native-action="album-open"/);
  assert.match(gallery.innerHTML, /data:image\/png;base64,AAA/);

  state.clickAlbum(0);
  const lightbox = state.single.get("#outputAlbumLightbox");
  assert.equal(lightbox.hidden, false);
  assert.match(lightbox.innerHTML, /output-album-lightbox-card/);
  assert.match(lightbox.innerHTML, /1 \/ 1/);
  state.page.unmount();
});

test("gallery supports selection, export, hide and open-folder actions", async () => {
  const state = fixture();
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));

  const gallery = state.single.get("#outputAlbumWorkspace");
  assert.match(gallery.innerHTML, /导出选中/);
  assert.match(gallery.innerHTML, /隐藏选中/);
  assert.match(gallery.innerHTML, /打开图库目录/);
  assert.match(gallery.innerHTML, /同步副本并打开/);
  assert.doesNotMatch(gallery.innerHTML, /打开数据目录/);
  assert.doesNotMatch(gallery.innerHTML, /data-output-native-action="album-refresh"/);

  state.toggleAlbum("img-1", true);
  assert.match(gallery.innerHTML, /已选 <b>1<\/b> 张/);

  state.clickAction("album-export");
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(state.requests.some(request => request.method === "POST" &&
    request.endpoint === "image-materials/album/export"));

  state.clickAction("album-hide");
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(state.requests.some(request => request.method === "POST" &&
    request.endpoint === "image-materials/album/hide"));
  assert.doesNotMatch(gallery.innerHTML, /output-album-card/);
  assert.match(gallery.innerHTML, /图库暂无可显示的图片/);
  assert.match(gallery.innerHTML, /已在图库隐藏 1 张图片/);
  assert.match(gallery.innerHTML, /打开图库目录/);
  assert.doesNotMatch(gallery.innerHTML, /同步副本并打开/);
  assert.equal(state.single.get(".output-image-status span").textContent, "暂无可预览的图片");

  state.clickAction("album-open-folder");
  await new Promise(resolve => setImmediate(resolve));
  const open = state.requests.find(request => request.method === "POST" &&
    request.endpoint === "image-materials/album/open-folder");
  assert.equal(open?.body.sync, false);
  assert.match(gallery.innerHTML, /已打开产出图库目录 C:\\data\\media\\generated-album\\role-a/);
  state.page.unmount();
});

test("album hide explains disk use, waits for confirmation and refuses a stale role", async () => {
  let answer;
  const state = fixture(null, {confirm: options => {
    assert.equal(options.danger, true);
    assert.equal(options.title, "隐藏图库图片");
    assert.equal(options.confirmText, "隐藏");
    assert.match(options.message, /从当前图库隐藏选中的 1 张图片/);
    assert.match(options.message, /磁盘空间为 0 字节/);
    return new Promise(resolve => {answer = resolve;});
  }});
  state.page.mount(state.root);
  await settleAlbum();
  state.toggleAlbum("img-1", true);
  state.clickAction("album-hide");
  assert.equal(typeof answer, "function");
  answer(false);
  await settleAlbum();
  state.clickAction("album-hide");
  state.changeScope("role-b");
  answer(true);
  await settleAlbum();
  assert.ok(!state.requests.some(request => request.endpoint.endsWith("/hide")));
  state.page.unmount();
});

test("album copy cleanup previews disk use and applies only the confirmed selection", async () => {
  let answer;
  const state = fixture(null, {
    confirm: options => {
      assert.equal(options.danger, true);
      assert.match(options.message, /1 个与原图内容一致的本机副本（约 2.0 KB）/);
      return new Promise(resolve => {answer = resolve;});
    },
    request: async (method, endpoint, body) => {
      if (method === "GET" && endpoint === "image-materials/album") {
        return {items: [{image_id: "img-1", thumbnail: "data:image/png;base64,AAA",
          created_at: "2026-10-12T04:05:00Z"}], next_cursor: null};
      }
      assert.equal(method, "POST");
      assert.equal(body.image_ids.join(","), "img-1");
      if (endpoint.endsWith("/copies/preview")) {
        return {remove_count: 1, remove_bytes: 2048, confirmation_token: "preview-1"};
      }
      assert.equal(endpoint, "image-materials/album/copies/cleanup");
      assert.equal(body.confirmation_token, "preview-1");
      return {removed_count: 1, removed_bytes: 2048, missed_count: 0};
    },
  });
  state.page.mount(state.root);
  await settleAlbum();
  const start = async () => {
    state.toggleAlbum("img-1");
    state.clickAction("album-cleanup-copies");
    await settleAlbum();
  };
  const cleanups = () => state.requests.filter(request => request.endpoint.endsWith("/copies/cleanup"));

  await start();
  assert.equal(cleanups().length, 0);
  answer(false);
  await settleAlbum();
  assert.equal(cleanups().length, 0);

  await start();
  state.toggleAlbum("img-1", false);
  answer(true);
  await settleAlbum();
  assert.equal(cleanups().length, 0);

  await start();
  answer(true);
  await settleAlbum();
  assert.equal(cleanups().length, 1);
  const markup = state.single.get("#outputAlbumWorkspace").innerHTML;
  assert.match(markup, /已回收 1 个图库副本（2.0 KB）/);
  assert.match(markup, /output-album-card/);
  state.page.unmount();
});

test("only explicit folder sync reports copy counts and both actions map folder errors", async () => {
  let mode = "already-synced";
  const state = fixture(null, {
    request: async (method, endpoint, body) => {
      if (method === "GET" && endpoint === "image-materials/album") {
        return {items: [{image_id: "img-1", thumbnail: "data:image/png;base64,AAA", width: 512, height: 512,
          created_at: "2026-10-12T04:05:00Z", action: "image.generate"}], next_cursor: null};
      }
      if (method === "POST" && endpoint === "image-materials/album/open-folder") {
        assert.equal(body.sync, ["already-synced", "headless"].includes(mode) ? undefined : false);
        if (mode === "older-host") {
          throw Object.assign(new Error("unexpected or missing fields"), {code: "image_material_request_invalid"});
        }
        if (mode === "already-synced") {
          return {path: "C:\\data\\media\\generated-album\\role-a", opened: true, synced_count: 0, total_count: 3};
        }
        if (mode === "headless") {
          return {
            path: "/srv/astrbot/media/generated-album/role-a",
            opened: false,
            reason: "headless_environment",
            synced_count: 2,
            total_count: 5,
          };
        }
        if (mode === "non-interactive") {
          return {
            path: "C:\\data\\media\\generated-album\\role-a",
            opened: false,
            reason: "non_interactive_desktop",
            synced_count: 0,
            total_count: 5,
          };
        }
        throw Object.assign(new Error("failed"), {code: "generated_album_open_failed"});
      }
      throw new Error(`unexpected ${method} ${endpoint}`);
    },
  });
  state.page.mount(state.root);
  await new Promise(resolve => setImmediate(resolve));

  state.clickAction("album-sync-folder");
  await new Promise(resolve => setImmediate(resolve));
  const gallery = state.single.get("#outputAlbumWorkspace");
  assert.match(gallery.innerHTML, /已打开产出图库目录（共 3 张可同步） C:\\data\\media\\generated-album\\role-a/);

  mode = "headless";
  state.clickAction("album-sync-folder");
  await new Promise(resolve => setImmediate(resolve));
  assert.match(gallery.innerHTML, /无桌面\/服务器环境/);
  assert.match(gallery.innerHTML, /已同步 2 张，共 5 张/);
  assert.match(gallery.innerHTML, /\/srv\/astrbot\/media\/generated-album\/role-a/);
  assert.match(gallery.innerHTML, /导出选中/);

  mode = "non-interactive";
  state.clickAction("album-open-folder");
  await new Promise(resolve => setImmediate(resolve));
  assert.match(gallery.innerHTML, /非交互桌面\/后台服务/);
  assert.doesNotMatch(gallery.innerHTML, /图库副本已同步/);
  assert.match(gallery.innerHTML, /C:\\data\\media\\generated-album\\role-a/);

  mode = "error";
  state.clickAction("album-open-folder");
  await new Promise(resolve => setImmediate(resolve));
  assert.match(gallery.innerHTML, /无法打开产出图库目录，请检查运行环境权限。/);

  mode = "older-host";
  state.clickAction("album-open-folder");
  await settleAlbum();
  assert.match(gallery.innerHTML, /请重载陪伴插件后使用「打开图库目录」/);
  const opens = state.requests.filter(request => request.endpoint.endsWith("/open-folder"));
  assert.deepEqual(opens.map(request => request.body.sync), [undefined, undefined, false, false, false]);
  state.page.unmount();
});

function multiAlbum(options = {}) {
  const image = (id, date) => ({image_id:id, thumbnail: `data:image/png;base64,${id}`, created_at:date});
  const targets = [
    {scope_kind: "private", roles:[{role_id: "role-a", image_material_api: "image-materials"}]},
    {scope_kind: "private", roles:[{role_id: "role-a", image_material_api: "wechat-materials"}]},
    {scope_kind: "private", roles:[{role_id: "role-a", image_material_api: "wechat-materials"}]},
    {scope_kind: "private", roles:[{role_id: "other", image_material_api: "other-materials"}]},
    {scope_kind: "group", roles:[{role_id: "role-a", image_material_api: "group-materials"}]},
  ];
  let fail = !!options.fail, failAction = "", hold = null;
  const state = fixture(null, {targets:options.targets||targets, request: async (method, endpoint, body) => {
    const native = endpoint.startsWith("wechat-materials/");
    if (native && (fail || (failAction && endpoint.endsWith(failAction)))) throw new Error("synthetic native unavailable");
    if (method === "GET") {
      if (options.hold && native) return new Promise(resolve => {hold = resolve;});
      if (native) return {items:[image(body?.cursor ? "wx-old" : "wx-new", body?.cursor ? "2026-10-01" : "2026-11-12")], next_cursor:body?.cursor ? null : "wx-cursor"};
      return {items:[image("qq-image", "2026-11-11")],next_cursor:null};
    }
    const expected = native ? ["wx-new", "wx-old"] : ["qq-image"];
    for (const id of body?.image_ids || (body?.image_id ? [body.image_id] : [])) assert.ok(expected.includes(id), `wrong account: ${endpoint}: ${id}`);
    if (endpoint.endsWith("/export")) return {filename:"album.zip", data_url:"data:application/zip;base64,AAA", count:body.image_ids.length};
    if (endpoint.endsWith("/hide")) return {hidden:body.image_ids.length};
    if (endpoint.endsWith("/references")) return {};
    throw new Error(`unexpected ${endpoint}`);
  }});
  return {...state, recover: () => {fail=false;failAction="";}, failAction: action => {failAction=action;}, release: () => hold?.({items:[image("wx-delayed", "2026-11-12")],next_cursor:null})};
}
const settleAlbum = () => new Promise(resolve => setImmediate(resolve));

test("role gallery includes QQ and WeChat in the existing gallery without an account switch", async () => {
  const s=multiAlbum();s.page.mount(s.root);await settleAlbum();
  const html=s.single.get("#outputAlbumWorkspace").innerHTML;
  assert.match(html,/wx-new/);assert.match(html,/qq-image/);
  assert.ok(html.indexOf('base64,wx-new') < html.indexOf('base64,qq-image'));
  assert.equal(s.requests.filter(r=>r.method==="GET"&&r.endpoint==="wechat-materials/album").length,1);
  assert.ok(!s.requests.some(r=>/other-materials|group-materials/.test(r.endpoint)));
  assert.doesNotMatch(html,/<select|account-switch/);
  s.clickAction("album-more");await settleAlbum();
  assert.match(s.single.get("#outputAlbumWorkspace").innerHTML,/wx-old/);
  assert.equal(s.requests.filter(r=>r.method==="GET"&&r.endpoint==="image-materials/album").length,1);
  assert.equal(s.requests.find(r=>r.body?.cursor).body.cursor,"wx-cursor");
  s.page.unmount();
});

test("role gallery sends exports hide and references to each image's original account", async () => {
  const s=multiAlbum();s.page.mount(s.root);await settleAlbum();
  s.toggleAlbum("wx-new");s.clickAction("album-reference");s.clickAction("album-reference-save");await settleAlbum();
  assert.ok(s.requests.some(r=>r.endpoint==="wechat-materials/references"&&r.body.image_id==="wx-new"));
  s.toggleAlbum("qq-image");s.clickAction("album-export");await settleAlbum();
  assert.equal(s.requests.filter(r=>r.endpoint.endsWith("/export")).length,2);
  s.clickAction("album-hide");await settleAlbum();
  assert.equal(s.requests.filter(r=>r.endpoint.endsWith("/hide")).length,2);
  assert.doesNotMatch(s.single.get("#outputAlbumWorkspace").innerHTML,/output-album-card/);s.page.unmount();
});

test("role gallery reports a failed account while retaining successful images and permits retry", async () => {
  const s=multiAlbum({fail:true});s.page.mount(s.root);await settleAlbum();
  let html=s.single.get("#outputAlbumWorkspace").innerHTML;assert.match(html,/qq-image/);assert.match(html,/synthetic native unavailable/);
  s.recover();s.clickAction("album-more");await settleAlbum();
  html=s.single.get("#outputAlbumWorkspace").innerHTML;assert.match(html,/wx-new/);assert.doesNotMatch(html,/synthetic native unavailable/);s.page.unmount();
});

test("role gallery discards late multi account responses after unmount", async () => {
  const s=multiAlbum({hold:true});s.page.mount(s.root);await settleAlbum();s.page.unmount();
  const html=s.single.get("#outputAlbumWorkspace").innerHTML;s.release();await settleAlbum();
  assert.equal(s.single.get("#outputAlbumWorkspace").innerHTML,html);
});

test("role gallery preserves the failed account selection after a partial hide", async () => {
  const s=multiAlbum();s.page.mount(s.root);await settleAlbum();
  s.toggleAlbum("qq-image");s.toggleAlbum("wx-new");s.failAction("/hide");
  s.clickAction("album-hide");await settleAlbum();
  let html=s.single.get("#outputAlbumWorkspace").innerHTML;
  assert.match(html,/wx-new/);assert.doesNotMatch(html,/qq-image/);assert.match(html,/部分隐藏未确认/);
  assert.match(html,/已选 <b>1<\/b> 张/);
  s.recover();s.clickAction("album-hide");await settleAlbum();
  assert.equal(s.requests.filter(r=>r.endpoint==="image-materials/album/hide").length,1);
  assert.equal(s.requests.filter(r=>r.endpoint==="wechat-materials/album/hide").length,2);s.page.unmount();
});

test("role gallery reports partial export failures without automatically resending", async () => {
  const s=multiAlbum();s.page.mount(s.root);await settleAlbum();
  s.toggleAlbum("qq-image");s.toggleAlbum("wx-new");s.failAction("/export");
  s.clickAction("album-export");await settleAlbum();
  const html=s.single.get("#outputAlbumWorkspace").innerHTML;
  assert.match(html,/部分导出失败/);assert.match(html,/wx-new/);assert.match(html,/qq-image/);
  assert.equal(s.requests.filter(r=>r.endpoint.endsWith("/export")).length,2);s.page.unmount();
});

test("role gallery reads one album per account even when the directory lists setup and concrete windows", async () => {
  const role=endpoint=>({role_id:"role-a",image_material_api:endpoint});
  const target=(id,endpoint)=>({scope_kind:"private",platform_id:id,account_id:id,bot_id:`bot-${id}`,roles:[role(endpoint)]});
  const s=multiAlbum({targets:[target("qq","image-materials"),target("wx","wechat-materials"),target("wx","alias-materials")]});
  s.page.mount(s.root);await settleAlbum();
  assert.match(s.single.get("#outputAlbumWorkspace").innerHTML,/wx-new/);
  assert.ok(!s.requests.some(r=>r.endpoint.startsWith("alias-materials")));s.page.unmount();
});

function fullGalleryFixture(options = {}) {
  const nodes = new Map(selectors.map(selector => [selector, [{textContent: "初始值", hidden: false,
    classList: {toggle() {}}}]]));
  const sentinelNode = {dataset: {outputAlbumSentinel: ""}};
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false, scrolled: false, scrollIntoView() { this.scrolled = true; }}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["[data-output-album-sentinel]", sentinelNode],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);
  const requests = [], listeners = new Map(), windowListeners = new Map();
  const createdUrls = [], revokedUrls = [], observedSentinels = [];
  let observerCallback = null, observerDisconnected = 0, blobCounter = 0;
  let clipboardText = "";
  const role = {role_id: "role-a", model_api: "model", image_material_api: "image-materials"};
  const window = {
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => role,
      targets: () => [],
      relative: value => value,
      async request(method, endpoint, body, requestOptions) {
        requests.push({method, endpoint, body, requestOptions});
        if (options.request && /\/album(\/|$)/.test(endpoint)) return options.request(method, endpoint, body, requestOptions);
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: false}};
        if (endpoint === "model/image/output") return {settings: {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: [], edit: []}}, nai: null, revision: "r1", host_registered: false};
        if (endpoint === "model/image/review/providers") return {providers: []};
        throw new Error(`unexpected request: ${method} ${endpoint}`);
      },
    },
    addEventListener(type, fn) { windowListeners.set(type, fn); },
    removeEventListener() {},
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}, select() {}, style: {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(type, listener) { listeners.set(type, listener); },
    removeEventListener() {},
    contains() { return true; },
    querySelector(selector) { return single.get(selector) || null; },
    querySelectorAll(selector) { return nodes.get(selector) || []; },
  };
  class FakeIntersectionObserver {
    constructor(cb, init) { observerCallback = cb; this.init = init; }
    observe(el) { observedSentinels.push(el); }
    disconnect() { observerDisconnected += 1; }
  }
  class FakeBlob { constructor(parts, opts) { this.parts = parts; this.type = opts?.type || ""; } }
  const FakeURL = {
    createObjectURL(blob) { const url = `blob:companion-${++blobCounter}`; createdUrls.push({url, type: blob.type}); return url; },
    revokeObjectURL(url) { revokedUrls.push(url); },
  };
  const context = {
    window, document: window.document,
    navigator: {clipboard: {writeText: async text => { clipboardText = text; }}},
    IntersectionObserver: FakeIntersectionObserver,
    Blob: FakeBlob, URL: FakeURL, atob: str => Buffer.from(str, "base64").toString("binary"), Uint8Array,
    crypto: {randomUUID: () => "synthetic-op"}, console, AbortController, Event, setTimeout, clearTimeout,
    Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error, Number, Boolean,
  };
  vm.runInNewContext(source, context, {filename: "output-page.js"});
  return {
    page: window.CompanionOutputPage,
    single, requests, root, createdUrls, revokedUrls, observedSentinels,
    get clipboardText() { return clipboardText; },
    get observerDisconnected() { return observerDisconnected; },
    triggerSentinel() { observerCallback?.([{isIntersecting: true}]); },
    clickAction(action, dataset = {}) {
      const target = {disabled: false, dataset: {outputNativeAction: action, ...dataset}};
      listeners.get("click")?.({target: {closest: () => target}});
    },
    toggleAutoLoad(checked) {
      const target = {matches: selector => selector === "[data-output-album-autoload]", checked};
      listeners.get("change")?.({target});
    },
    pressKey(key) {
      let prevented = false;
      windowListeners.get("keydown")?.({key, target: {tagName: "BODY"}, preventDefault() { prevented = true; }});
      return prevented;
    },
  };
}

test("gallery top bar renders total count, page sizes, type filter, auto-scroll sentinel, and batch load without dropping lightbox selection", async () => {
  const makeItem = (idx, action = "image.generate") => ({
    image_id: `img-${idx}`,
    filename: `20261012-040506-generate-${String(idx).padStart(12, "0")}.png`,
    mime_type: "image/png",
    size_bytes: 204800,
    width: 1024,
    height: 1536,
    created_at: `2026-10-${String(30 - idx).padStart(2, "0")}T04:05:06Z`,
    action,
    thumbnail: `data:image/jpeg;base64,thumb-${idx}`,
  });
  let pagesServed = 0;
  const s = fullGalleryFixture({
    request: async (method, endpoint, body) => {
      if (method === "GET" && endpoint === "image-materials/album") {
        pagesServed += 1;
        if (!body?.cursor) {
          return {items: [makeItem(1, "image.generate"), makeItem(2, "image.edit")], next_cursor: "cursor-page-2", total: 5};
        }
        if (body.cursor === "cursor-page-2") {
          return {items: [makeItem(3, "image.generate"), makeItem(4, "image.mask_edit")], next_cursor: "cursor-page-3", total: 5};
        }
        return {items: [makeItem(5, "image.generate")], next_cursor: null, total: 5};
      }
      if (method === "GET" && endpoint === "image-materials/album/image") {
        return {
          image_id: body.image_id,
          filename: `full-${body.image_id}.png`,
          mime_type: "image/png",
          width: 1024,
          height: 1536,
          size_bytes: 2500000,
          created_at: "2026-10-29T04:05:06Z",
          action: "image.generate",
          data_url: "data:image/png;base64,iVBORw0KGgo=",
        };
      }
      throw new Error(`unexpected ${method} ${endpoint}`);
    },
  });
  s.page.mount(s.root);
  await settleAlbum();

  const gallery = s.single.get("#outputAlbumWorkspace");
  assert.match(gallery.innerHTML, /已加载 <b>2<\/b> \/ 共 <b>5<\/b> 张/);
  assert.match(gallery.innerHTML, /data-output-album-size="24"/);
  assert.match(gallery.innerHTML, /data-output-album-size="48"/);
  assert.match(gallery.innerHTML, /data-output-album-size="60"/);
  assert.equal(s.requests.find(r => r.endpoint === "image-materials/album").body.limit, 24);
  assert.ok(s.observedSentinels.length >= 1, "auto-scroll observer attaches to sentinel by default");

  // Open Lightbox on image #1, then trigger auto-scroll append: Lightbox MUST stay open on img-1!
  s.clickAction("album-open", {outputImageIndex: "0"});
  await settleAlbum();
  assert.equal(s.single.get("#outputAlbumLightbox").hidden, false);
  assert.match(s.single.get("#outputAlbumLightbox").innerHTML, /1 \/ 2/);

  s.triggerSentinel();
  await settleAlbum();
  assert.match(gallery.innerHTML, /已加载 <b>4<\/b> \/ 共 <b>5<\/b> 张/);
  assert.equal(s.single.get("#outputAlbumLightbox").hidden, false, "appending pages must preserve open lightbox");
  assert.match(s.single.get("#outputAlbumLightbox").innerHTML, /1 \/ 4/);

  // Type filter narrows visible cards without losing loaded items.
  s.clickAction("album-filter", {outputAlbumFilter: "edit"});
  assert.match(gallery.innerHTML, /当前筛选显示 2 张/);
  assert.doesNotMatch(gallery.innerHTML, /thumb-1/);
  assert.match(gallery.innerHTML, /thumb-2/);
  assert.match(gallery.innerHTML, /thumb-4/);
  s.clickAction("album-filter", {outputAlbumFilter: "all"});

  // Batch load fetches remaining page(s) and stops cleanly.
  s.clickAction("album-load-batch");
  await settleAlbum();
  await settleAlbum();
  assert.match(gallery.innerHTML, /已加载 <b>5<\/b> \/ 共 <b>5<\/b> 张/);
  assert.match(gallery.innerHTML, /已全部加载/);

  // Switching page size to 48 reloads with limit=48.
  s.clickAction("album-page-size", {outputAlbumSize: "48"});
  await settleAlbum();
  assert.equal(s.requests.filter(r => r.endpoint === "image-materials/album").at(-1).body.limit, 48);

  // Turning off auto-scroll disconnects IntersectionObserver.
  const beforeDisconnect = s.observerDisconnected;
  s.toggleAutoLoad(false);
  assert.ok(s.observerDisconnected > beforeDisconnect);

  s.page.unmount();
});

test("lightbox loads full-res Blob URL with LRU eviction, zoom, keyboard nav, filename copy, and download link", async () => {
  const items = Array.from({length: 14}, (_, idx) => ({
    image_id: `img-${idx + 1}`,
    filename: `20261012-040506-generate-${String(idx + 1).padStart(12, "0")}.png`,
    mime_type: "image/png",
    size_bytes: 1536000,
    width: 1024,
    height: 1536,
    created_at: `2026-10-${String(28 - idx).padStart(2, "0")}T04:05:06Z`,
    action: "image.generate",
    thumbnail: `data:image/jpeg;base64,thumb-${idx + 1}`,
  }));
  let releaseFirst = null;
  const s = fullGalleryFixture({
    request: async (method, endpoint, body) => {
      if (method === "GET" && endpoint === "image-materials/album") {
        return {items, next_cursor: null, total: items.length};
      }
      if (method === "GET" && endpoint === "image-materials/album/image") {
        const payload = {
          image_id: body.image_id,
          filename: `20261012-040506-generate-${body.image_id}.png`,
          mime_type: "image/png",
          width: 1024,
          height: 1536,
          size_bytes: 2516582,
          created_at: "2026-10-28T04:05:06Z",
          action: "image.generate",
          data_url: "data:image/png;base64,iVBORw0KGgo=",
        };
        if (body.image_id === "img-1" && !releaseFirst) {
          return new Promise(resolve => { releaseFirst = () => resolve(payload); });
        }
        return payload;
      }
      throw new Error(`unexpected ${method} ${endpoint}`);
    },
  });
  s.page.mount(s.root);
  await settleAlbum();

  // Instant open shows thumbnail + loading badge before full image resolves.
  s.clickAction("album-open", {outputImageIndex: "0"});
  const lb = s.single.get("#outputAlbumLightbox");
  assert.equal(lb.hidden, false);
  assert.match(lb.innerHTML, /thumb-1/);
  assert.match(lb.innerHTML, /加载原图中…/);

  // Resolving /album/image upgrades seamlessly to Blob URL, full filename, size, and <a download>.
  releaseFirst();
  await settleAlbum();
  assert.match(lb.innerHTML, /blob:companion-1/);
  assert.match(lb.innerHTML, /高清原图/);
  assert.match(lb.innerHTML, /20261012-040506-generate-img-1\.png/);
  assert.match(lb.innerHTML, /1024 × 1536 · PNG · 2\.40 MB/);
  assert.match(lb.innerHTML, /<a[^>]+href="blob:companion-1"[^>]+download="20261012-040506-generate-img-1\.png"/);

  // Copy filename action copies full filename.
  s.clickAction("album-copy-name", {outputFilename: "20261012-040506-generate-img-1.png"});
  await settleAlbum();
  assert.equal(s.clipboardText, "20261012-040506-generate-img-1.png");

  // Click zoom toggles is-zoomed class.
  s.clickAction("album-zoom");
  assert.match(lb.innerHTML, /output-album-lightbox-stage is-zoomed/);
  s.clickAction("album-zoom");
  assert.doesNotMatch(lb.innerHTML, /is-zoomed/);

  // Keyboard ArrowRight / ArrowLeft steps through images; stepping through 13+ evicts LRU > 12 via revokeObjectURL.
  for (let step = 1; step < 14; step += 1) {
    assert.equal(s.pressKey("ArrowRight"), true);
    await settleAlbum();
  }
  assert.equal(s.createdUrls.length, 14);
  assert.equal(s.revokedUrls.length, 2, "LRU cache capped at 12 revokes oldest 2 Blob URLs");
  assert.equal(s.revokedUrls[0], "blob:companion-1");
  assert.equal(s.revokedUrls[1], "blob:companion-2");

  assert.equal(s.pressKey("ArrowLeft"), true);
  await settleAlbum();
  assert.match(lb.innerHTML, /13 \/ 14/);

  // Escape closes lightbox cleanly.
  assert.equal(s.pressKey("Escape"), true);
  assert.equal(lb.hidden, true);

  // Unmount revokes all remaining cached Blob URLs.
  s.page.unmount();
  assert.equal(s.revokedUrls.length, 14);
});

test("gallery supports daily outfit filter pill and standalone openLightbox relocates host and loads full-res outfit", async () => {
  const outfitId = "wardrobe-outfit:a1b2c3d4:2026-11-22:deadbeef";
  const outfitFile = "20261122-013000-wardrobe-outfit-0123456789ab.png";
  const s = fullGalleryFixture({
    request(method, endpoint, body) {
      if (method === "GET" && endpoint === "image-materials/album") {
        return {
          total: 2,
          next_cursor: null,
          items: [
            {
              image_id: outfitId,
              filename: outfitFile,
              mime_type: "image/png",
              size_bytes: 1_500_000,
              width: 832,
              height: 1216,
              created_at: "2026-11-22T01:30:00Z",
              action: "wardrobe.outfit",
              local_date: "2026-11-22",
              weather: {role_location: "维也纳", condition: "晴", temperature_c: 3},
              activities: ["午间开指热身", "冬季巡演曲目定稿"],
              thumbnail: "data:image/jpeg;base64,outfit-thumb",
            },
            {
              image_id: "img-gen-1",
              filename: "20261121-100000-generate-111111111111.png",
              mime_type: "image/png",
              size_bytes: 500_000,
              width: 768,
              height: 1024,
              created_at: "2026-11-21T10:00:00Z",
              action: "image.generate",
              thumbnail: "data:image/jpeg;base64,gen-thumb",
            },
          ],
        };
      }
      if (method === "GET" && endpoint === "image-materials/album/image") {
        return {
          image_id: body.image_id,
          filename: outfitFile,
          mime_type: "image/png",
          width: 832,
          height: 1216,
          size_bytes: 1_500_000,
          created_at: "2026-11-22T01:30:00Z",
          action: "wardrobe.outfit",
          local_date: "2026-11-22",
          weather: {role_location: "维也纳", condition: "晴", temperature_c: 3},
          activities: ["午间开指热身", "冬季巡演曲目定稿"],
          data_url: "data:image/png;base64,aGVsbG8=",
        };
      }
      throw new Error(`unexpected ${method} ${endpoint}`);
    },
  });
  // Simulate #outputAlbumLightbox starting inside hidden #output-panel-gallery so ensureLightboxHost relocates it.
  const lb = s.single.get("#outputAlbumLightbox");
  lb.parentElement = {id: "output-panel-gallery"};
  let relocatedToRoot = false;
  s.root.appendChild = node => {
    if (node === lb) {
      lb.parentElement = s.root;
      relocatedToRoot = true;
    }
  };

  s.page.mount(s.root);
  await settleAlbum();
  const ws = s.single.get("#outputAlbumWorkspace");
  assert.match(ws.innerHTML, /data-output-album-filter="wardrobe\.outfit"/);
  assert.match(ws.innerHTML, /output-album-card-badge">每日穿搭</);

  // Filter down to daily outfits only.
  s.clickAction("album-filter", {outputAlbumFilter: "wardrobe.outfit"});
  assert.match(ws.innerHTML, /当前筛选显示 1 张/);
  assert.match(ws.innerHTML, /2026-11-22/);
  assert.doesNotMatch(ws.innerHTML, /img-gen-1/);

  // Standalone openLightbox (invoked from daily outfit card in materials tab) relocates host & loads full-res PNG.
  const opened = s.page.openLightbox({
    image_id: outfitId,
    filename: outfitFile,
    mime_type: "image/png",
    width: 832,
    height: 1216,
    size_bytes: 1_500_000,
    created_at: "2026-11-22T01:30:00Z",
    action: "wardrobe.outfit",
    local_date: "2026-11-22",
    weather: {role_location: "维也纳", condition: "晴", temperature_c: 3},
    activities: ["午间开指热身", "冬季巡演曲目定稿"],
    thumbnail: "data:image/jpeg;base64,outfit-thumb",
    _albumEndpoint: "image-materials/album",
  });
  assert.equal(opened, true);
  assert.equal(relocatedToRoot, true, "lightbox must relocate out of hidden gallery panel to .output-page root");
  assert.equal(lb.hidden, false);
  await settleAlbum();
  assert.match(lb.innerHTML, /每日穿搭图/);
  assert.match(lb.innerHTML, /维也纳 · 晴 · 3°C/);
  assert.match(lb.innerHTML, /午间开指热身、冬季巡演曲目定稿/);
  assert.match(lb.innerHTML, /blob:companion-1/);
  assert.match(lb.innerHTML, /<a[^>]+href="blob:companion-1"[^>]+download="20261122-013000-wardrobe-outfit-0123456789ab\.png"/);
  assert.equal(s.pressKey("Escape"), true);
  assert.equal(lb.hidden, true);
  s.page.unmount();
});

test("Switching album filter clears hidden selection so bulk actions cannot affect filtered-out items", async () => {
  const s = fixture(null, {
    request(method, endpoint, body) {
      if (endpoint === "image-materials/album") {
        return {
          items: [
            {
              image_id: "img-gen-1",
              thumbnail: "data:image/png;base64,GEN",
              width: 512,
              height: 512,
              created_at: "2026-11-22T02:00:00Z",
              action: "image.generate",
            },
            {
              image_id: "img-edit-1",
              thumbnail: "data:image/png;base64,EDIT",
              width: 512,
              height: 512,
              created_at: "2026-11-22T01:00:00Z",
              action: "image.edit",
            },
          ],
          next_cursor: null,
          total: 2,
        };
      }
      if (endpoint === "image-materials/album/hide") return {hidden: body.image_ids.length};
      if (endpoint === "image-materials/album/export") {
        return {filename: "album.zip", data_url: "data:application/zip;base64,AAA", count: body.image_ids.length};
      }
      throw new Error(`unexpected ${method} ${endpoint}`);
    },
  });

  s.page.mount(s.root);
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  const ws = s.single.get("#outputAlbumWorkspace");

  // Select a generated image under "all", then switch filter to "edit".
  s.toggleAlbum("img-gen-1", true);
  assert.match(ws.innerHTML, /已选 <b>1<\/b> 张/);

  s.clickAction("album-filter", {outputAlbumFilter: "edit"});
  assert.match(ws.innerHTML, /当前筛选显示 1 张/);
  assert.match(ws.innerHTML, /已选 <b>0<\/b> 张/);

  // Attempting bulk hide/export after filter switch must not send any request for the hidden image.
  s.clickAction("album-hide");
  s.clickAction("album-export");
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(
    s.requests.some(req => req.endpoint.endsWith("/hide") || req.endpoint.endsWith("/export")),
    false,
    "bulk actions must not touch images hidden by the active filter",
  );
  s.page.unmount();
});

test("Album origin filter chips query backend origin_kind & group origin_scope_id and render badges", async () => {
  const allItems = [
    {
      image_id: "img-priv-1",
      thumbnail: "data:image/png;base64,PRIV",
      width: 512,
      height: 512,
      created_at: "2026-11-28T03:00:00Z",
      action: "image.generate",
      origin_kind: "private",
      origin_scope_id: "peer-1",
    },
    {
      image_id: "img-grp-1",
      thumbnail: "data:image/png;base64,GRP1",
      width: 512,
      height: 512,
      created_at: "2026-11-28T02:00:00Z",
      action: "image.generate",
      origin_kind: "group",
      origin_scope_id: "group-101",
    },
    {
      image_id: "img-grp-2",
      thumbnail: "data:image/png;base64,GRP2",
      width: 512,
      height: 512,
      created_at: "2026-11-28T01:30:00Z",
      action: "image.edit",
      origin_kind: "group",
      origin_scope_id: "group-202",
    },
    {
      image_id: "img-qzone-1",
      thumbnail: "data:image/png;base64,QZ",
      width: 512,
      height: 512,
      created_at: "2026-11-28T01:00:00Z",
      action: "qzone.life_image",
      origin_kind: "qzone",
      origin_scope_id: "",
    },
  ];
  const s = fixture(null, {
    targets: [
      {scope_kind: "group", group_id: "group-101", display_name: "测试群一号"},
      {scope_kind: "group", group_id: "group-202", display_name: "测试群二号"},
    ],
    request(method, endpoint, body) {
      if (endpoint === "image-materials/album") {
        let items = allItems;
        if (body?.origin_kind) items = items.filter(item => item.origin_kind === body.origin_kind);
        if (body?.origin_scope_id) items = items.filter(item => item.origin_scope_id === body.origin_scope_id);
        return {items, next_cursor: null, total: items.length};
      }
      throw new Error(`unexpected ${method} ${endpoint}`);
    },
  });

  const settle = async () => {
    await new Promise(resolve => setImmediate(resolve));
    await new Promise(resolve => setImmediate(resolve));
  };

  s.page.mount(s.root);
  await settle();
  const ws = s.single.get("#outputAlbumWorkspace");
  assert.match(ws.innerHTML, /aria-label="按来源筛选"/);
  assert.match(ws.innerHTML, /output-album-card-badge is-group">群聊</);
  assert.match(ws.innerHTML, /output-album-card-badge is-qzone">QQ空间</);

  // Switch to group origin -> queries origin_kind="group" and renders per-group scope chips.
  s.clickAction("album-origin", {outputAlbumOrigin: "group"});
  await settle();
  const groupReq = s.requests.filter(r => r.endpoint === "image-materials/album").at(-1);
  assert.equal(groupReq.body.origin_kind, "group");
  assert.equal(groupReq.body.origin_scope_id, undefined);
  assert.match(ws.innerHTML, /aria-label="按群聊筛选"/);
  assert.match(ws.innerHTML, /测试群一号/);
  assert.match(ws.innerHTML, /测试群二号/);

  // Filter to a specific group scope -> queries origin_kind="group" & origin_scope_id="group-101".
  s.clickAction("album-origin-scope", {outputAlbumScope: "group-101"});
  await settle();
  const scopeReq = s.requests.filter(r => r.endpoint === "image-materials/album").at(-1);
  assert.equal(scopeReq.body.origin_kind, "group");
  assert.equal(scopeReq.body.origin_scope_id, "group-101");
  assert.match(ws.innerHTML, /共 <b>1<\/b> 张/);

  // Switch to qzone -> clears origin_scope_id.
  s.clickAction("album-origin", {outputAlbumOrigin: "qzone"});
  await settle();
  const qzoneReq = s.requests.filter(r => r.endpoint === "image-materials/album").at(-1);
  assert.equal(qzoneReq.body.origin_kind, "qzone");
  assert.equal(qzoneReq.body.origin_scope_id, undefined);
  assert.match(ws.innerHTML, /空间配图/);

  s.page.unmount();
});

test("Album origin filter supports proactive contact images and renders 主动联系 badge & lightbox tag", async () => {
  const allItems = [
    {
      image_id: "generated-image:proactive-img-contact-1:0",
      thumbnail: "data:image/png;base64,PR",
      width: 1024,
      height: 1536,
      created_at: "2026-12-23T16:00:00Z",
      action: "proactive.image",
      origin_kind: "proactive",
      origin_scope_id: "peer-1",
    },
    {
      image_id: "generated-image:priv-1:0",
      thumbnail: "data:image/png;base64,PV",
      width: 512,
      height: 512,
      created_at: "2026-12-23T15:00:00Z",
      action: "image.generate",
      origin_kind: "private",
      origin_scope_id: "peer-1",
    },
  ];
  const s = fixture(null, {
    request(method, endpoint, body) {
      if (endpoint === "image-materials/album") {
        let items = allItems;
        if (body?.origin_kind) items = items.filter(item => item.origin_kind === body.origin_kind);
        return {items, next_cursor: null, total: items.length};
      }
      if (endpoint === "image-materials/album/image") {
        return {
          ...allItems[0],
          filename: "20261223-160000-proactive-image-abc123.png",
          mime_type: "image/png",
          size_bytes: 102400,
          data_url: "data:image/png;base64,PRFULL",
        };
      }
      throw new Error(`unexpected ${method} ${endpoint}`);
    },
  });
  const settle = async () => {
    await new Promise(resolve => setImmediate(resolve));
    await new Promise(resolve => setImmediate(resolve));
  };
  s.page.mount(s.root);
  await settle();

  const ws = s.root.querySelector("#outputAlbumWorkspace");
  assert.match(ws.innerHTML, /data-output-album-origin="proactive"/);
  assert.match(ws.innerHTML, /output-album-card-badge is-proactive">主动联系</);
  assert.match(ws.innerHTML, /主动配图/);

  s.clickAction("album-origin", {outputAlbumOrigin: "proactive"});
  await settle();
  const proactiveReq = s.requests.filter(r => r.endpoint === "image-materials/album").at(-1);
  assert.equal(proactiveReq.body.origin_kind, "proactive");
  assert.match(ws.innerHTML, /共 <b>1<\/b> 张/);

  s.clickAction("album-open", {outputImageIndex: "0"});
  await settle();
  const lb = s.single.get("#outputAlbumLightbox");
  assert.equal(lb.hidden, false);
  assert.match(lb.innerHTML, /output-album-lightbox-origin is-proactive">主动联系</);
  assert.match(lb.innerHTML, /主动配图/);

  s.page.unmount();
});

test("Unified lightbox supports reference gallery lists, prev/next navigation, /references/image fetch, and edit callback", async () => {
  const edited = [];
  const s = fixture(null, {
    request(method, endpoint, body) {
      if (endpoint === "image-materials/album") return {items: [], next_cursor: null, total: 0};
      if (endpoint === "image-materials/references/image") {
        return {
          asset_id: body.asset_id,
          label: body.asset_id === "ref-1" ? "居家立绘" : "雪夜大衣",
          filename: `${body.asset_id}.png`,
          mime_type: "image/png",
          width: 1024,
          height: 1536,
          size_bytes: 230400,
          roles: ["identity", "outfit"],
          usage: {base_identity: true, outfit_category: "home", scenes: ["客厅"], times: ["夜晚"]},
          data_url: "data:image/png;base64,AAAA",
        };
      }
      throw new Error(`unexpected ${method} ${endpoint}`);
    },
  });
  const settle = async () => {
    await new Promise(resolve => setImmediate(resolve));
    await new Promise(resolve => setImmediate(resolve));
  };
  s.page.mount(s.root);
  await settle();

  const opened = s.page.openLightboxList([
    {
      _kind: "reference",
      asset_id: "ref-1",
      _queryId: "ref-1",
      _imageEndpoint: "image-materials/references/image",
      _imageQueryParam: "asset_id",
      label: "居家立绘",
      mime_type: "image/png",
      width: 1024,
      height: 1536,
      size_bytes: 230400,
      roles: ["identity", "outfit"],
      usage: {base_identity: true, outfit_category: "home", scenes: ["客厅"], times: ["夜晚"]},
      thumbnail: "data:image/jpeg;base64,T1==",
      _onEdit: id => edited.push(id),
    },
    {
      _kind: "reference",
      asset_id: "ref-2",
      _queryId: "ref-2",
      _imageEndpoint: "image-materials/references/image",
      _imageQueryParam: "asset_id",
      label: "雪夜大衣",
      mime_type: "image/png",
      width: 1024,
      height: 1536,
      size_bytes: 204800,
      roles: ["outfit"],
      thumbnail: "data:image/jpeg;base64,T2==",
      _onEdit: id => edited.push(id),
    },
  ], 0);
  assert.equal(opened, true);
  await settle();

  const lb = s.single.get("#outputAlbumLightbox");
  assert.equal(lb.hidden, false);
  assert.match(lb.innerHTML, /居家立绘/);
  assert.match(lb.innerHTML, /1 \/ 2/);
  assert.match(lb.innerHTML, /基础身份/);
  assert.match(lb.innerHTML, /高清原图/);
  assert.match(lb.innerHTML, /配置使用方式/);

  s.clickAction("album-next");
  await settle();
  assert.match(lb.innerHTML, /雪夜大衣/);
  assert.match(lb.innerHTML, /2 \/ 2/);

  s.clickAction("album-edit-ref");
  assert.deepEqual(edited, ["ref-2"]);
  assert.equal(lb.hidden, true);

  s.page.unmount();
});

test("Output page redesign: top-anchored 5-tab bar, 88px hero strip, embedded workbench, quota chips, and centered floating save dock", () => {
  const appJs = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/app.js"), "utf8");
  const outputCss = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/output-page.css"), "utf8");
  const workbenchCss = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/workbench.css"), "utf8");
  const workbenchJs = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/workbench-page.js"), "utf8");

  // 5-tab bar sits above .output-overview (full-width, zero layout jump)
  const fnBody = appJs.slice(appJs.indexOf("function renderOutputOriginal()"), appJs.indexOf("function mountOutputPreviewImage()"));
  assert.ok(fnBody.indexOf('class="output-config-tabs"') < fnBody.indexOf('class="output-overview"'),
    "output-config-tabs must be top-anchored above .output-overview");
  assert.match(fnBody, /output-hero-strip/);
  assert.match(fnBody, /data-output-preview-open/);
  assert.match(fnBody, /id="outputVisualSaveDock"/);

  // .wb-card--embedded beats (0,4,0) specificity and hides orphan group header
  assert.match(workbenchCss, /\.wb-card\.wb-card--embedded:not\(\.wb-journal\):not\(\.wb-policy\)\s+\.wb-group\{/);
  assert.match(workbenchCss, /\.wb-card\.wb-card--embedded\s+\.wb-group-header\{display:none\}/);
  assert.match(outputCss, /\.output-page\s+#imageOutputWorkspace\s+\[data-wb-row="max_calls_per_turn"\]\.is-span-full\{grid-column:span 1\}/);
  assert.match(outputCss, /\.output-floating-dock\{/);
  assert.match(outputCss, /#output-panel-visual\s+\.wb-actions\{display:none\}/);

  // Quota chips (∞ 不限 / 禁止 / 自定义) & image_review collapse
  assert.match(workbenchJs, /data-wb-quota-preset="-1"/);
  assert.match(workbenchJs, /∞ 不限/);
  assert.doesNotMatch(workbenchJs, /wb-quota-badge/, "must not render duplicate preset pill below quota chips");
  assert.match(workbenchJs, /data-review-collapsed="true"/);

  // Quota control stacks cleanly without colliding into label; stacked help sits on row 3; local editors pair API Key + timeout cleanly
  assert.match(outputCss, /\.wb-field:has\(\.wb-quota-control\)\s+\.wb-field-main\{grid-template-columns:minmax\(0,1fr\)/);
  assert.match(outputCss, /\.wb-field:has\(\.wb-quota-control\)\s+\.wb-field-main>\.wb-help\{grid-column:1;grid-row:3\}/);
  assert.match(outputCss, /\.wb-field:has\(\.wb-number\):not\(:has\(\.wb-quota-control\)\)/);
  assert.match(outputCss, /\.output-local-editor\s+\.output-local-grid\{grid-template-columns:/);
  assert.match(source, /http:\/\/127\.0\.0\.1:8188/);
  assert.match(source, /http:\/\/127\.0\.0\.1:7860/);
});

test("prompt capture clear uses CompanionConfirm instead of window.confirm and guards stale roles", async () => {
  assert.doesNotMatch(source, /\bwindow\.confirm\s*\(/, "output-page.js must not call window.confirm in sandboxed iframe");
  let confirmCount = 0;
  let clearCount = 0;
  let answer = null;
  const s = fixture(null, {
    confirm(options) {
      confirmCount += 1;
      assert.equal(options.danger, true);
      return new Promise(resolve => { answer = resolve; });
    },
  });
  const baseRequest = s.root;
  const origReq = s.page;
  // Intercept prompt-capture endpoints via a dedicated fixture with custom request wrapper
  const requests = [];
  const promptWorkspace = {innerHTML: ""};
  const listeners = new Map();
  let scope = "role-a";
  let clearCalled = 0;
  let modalAnswer = null;
  let modalOptions = null;
  const win = {
    CompanionConfirm(options) {
      modalOptions = options;
      return new Promise(resolve => { modalAnswer = resolve; });
    },
    CompanionProduct: {
      scopeKey: () => scope,
      role: () => ({role_id: scope, model_api: "model", image_material_api: "image-materials"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint, body) {
        requests.push({method, endpoint, body});
        if (endpoint === "model/image/prompts") {
          return {enabled: true, retention: 40, items: clearCalled ? [] : [{id: "0123456789abcdef01234567", captured_at: "2026-11-28T01:00:00Z", backend: "online:openai", submissions: 1}]};
        }
        if (endpoint === "model/image/prompts/clear") {
          clearCalled += 1;
          return {removed: 1};
        }
        if (endpoint === "model/image/output") return {settings: {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: [], edit: []}}, nai: null, revision: "r1", host_registered: false};
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: false}};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => sel === "#outputPromptCaptureWorkspace" ? promptWorkspace : null,
    querySelectorAll: () => [],
  };
  vm.runInNewContext(source, {window: win, document: win.document, crypto: {randomUUID: () => "op"}, console, AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error}, {filename: "output-page.js"});
  win.CompanionOutputPage.mount(root);
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  assert.match(promptWorkspace.innerHTML, /清空当前角色记录/);

  // 1) Cancelling modal must not clear.
  listeners.get("click")({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "capture-clear"}})}});
  assert.equal(modalOptions.danger, true);
  modalAnswer(false);
  await new Promise(r => setImmediate(r));
  assert.equal(clearCalled, 0);

  // 2) Switching role while modal is open must not clear.
  listeners.get("click")({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "capture-clear"}})}});
  scope = "role-b";
  modalAnswer(true);
  await new Promise(r => setImmediate(r));
  assert.equal(clearCalled, 0);

  // 3) Confirming on the active role clears via POST model/image/prompts/clear.
  scope = "role-a";
  win.CompanionOutputPage.mount(root);
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  listeners.get("click")({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "capture-clear"}})}});
  modalAnswer(true);
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  assert.equal(clearCalled, 1);
  assert.ok(requests.some(r => r.method === "POST" && r.endpoint === "model/image/prompts/clear"));
  win.CompanionOutputPage.unmount();
  s.page.unmount();
});

test("ComfyUI append snapshot warning and cross-backend NAI weight preview warnings render cleanly", async () => {
  const localHost = {innerHTML: ""};
  const captureHost = {innerHTML: ""};
  const styleField = {value: "1.2::artist:demo_artist::, soft lighting"};
  const fixedField = {value: "clean composition"};
  const nodes = new Map(selectors.map(selector => [selector, [{textContent: "", hidden: false, classList: {toggle() {}}}]]));
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputLocalWorkspace", localHost],
    ["#outputPromptCaptureWorkspace", captureHost],
    ["#outputObservationWorkspace", {innerHTML: ""}],
    ['[data-wb-field="style_prompt"]', styleField],
    ['[data-wb-field="text2img_fixed_prompt"]', fixedField],
  ]);
  const listeners = new Map();
  let activeSettings = {
    backend: "comfyui",
    enabled: true,
    endpoints: [],
    operation_routes: {generate: ["comfyui"], edit: []},
    comfyui: {
      base_url: "http://127.0.0.1:8188",
      timeout_seconds: 300,
      workflows: {
        generate: {
          workflow: {
            "2": {class_type: "CLIPTextEncode", inputs: {text: "0.65::artist:stale_tag::, masterpiece"}},
          },
          mapping: {
            fields: {
              positive_prompt: {node_id: "2", input_name: "text", kind: "prompt", mode: "append"},
            },
            output_node: "5",
          },
        },
      },
    },
    sd_webui: {},
  };
  const windowObj = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint, body) {
        if (endpoint === "model/image/output") return {settings: activeSettings, nai: null, revision: "r1", host_registered: true};
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: false}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") {
          return {
            enabled: true,
            retention: 40,
            items: [{
              id: "aaaaaaaaaaaaaaaaaaaaaaaa",
              captured_at: "2026-10-12T04:05:00Z",
              operation: "generate",
              backend: "comfyui",
              submissions: 1,
              warning_count: 1,
            }],
          };
        }
        if (endpoint === "model/image/prompts/detail") {
          return {
            id: "aaaaaaaaaaaaaaaaaaaaaaaa",
            model_prompt: "no humans, cozy desk",
            warnings: [{code: "nai_weight_syntax_on_non_nai_backend", message: "检测到 NovelAI 权重语法（1.2::artist:demo_artist::）"}],
            submissions: [{backend: "comfyui", boundary: "prompt_workflow", prompts: {workflow_text_inputs: {"2": {text: "0.65::artist:stale_tag::"}}}}],
          };
        }
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(t, fn) { listeners.set(t, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: sel => nodes.get(sel) || [],
  };
  const ctx = {window: windowObj, document: windowObj.document, crypto: {randomUUID: () => "op"}, console, AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error};
  vm.runInNewContext(source, ctx, {filename: "output-page.js"});

  const settle = async () => {
    for (let i = 0; i < 4; i++) await new Promise(resolve => setImmediate(resolve));
  };
  windowObj.CompanionOutputPage.mount(root);
  await settle();

  assert.match(localHost.innerHTML, /data-output-comfyui-append-warnings/);
  assert.match(localHost.innerHTML, /generate\.positive_prompt/);
  assert.match(localHost.innerHTML, /0\.65::artist:stale_tag::/);
  assert.match(captureHost.innerHTML, /data-output-nai-weight-preview-warnings/);
  assert.match(captureHost.innerHTML, /1\.2::artist:demo_artist::/);
  assert.match(captureHost.innerHTML, /1 条诊断提示/);

  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "capture-open", captureId: "aaaaaaaaaaaaaaaaaaaaaaaa"}})}});
  await settle();
  assert.match(captureHost.innerHTML, /data-output-capture-warnings/);
  assert.match(captureHost.innerHTML, /检测到 NovelAI 权重语法/);

  // Switching to NAI-only route clears preview warning without breaking NAI workflows.
  activeSettings = {
    backend: "nai",
    enabled: true,
    endpoints: [],
    operation_routes: {generate: ["nai"], edit: ["nai"]},
    comfyui: {base_url: "", workflows: {}},
    sd_webui: {},
  };
  windowObj.CompanionOutputPage.unmount();
  windowObj.CompanionOutputPage.mount(root);
  await settle();
  assert.doesNotMatch(captureHost.innerHTML, /data-output-nai-weight-preview-warnings/);
  assert.doesNotMatch(localHost.innerHTML, /data-output-comfyui-append-warnings/);

  windowObj.CompanionOutputPage.unmount();
});

test("Reconnect with reconnected_no_ops renders neutral notice without red error box, and ComfyUI idle_unload_seconds + slot mutual-exclusion warnings work", async () => {
  const localHost = {innerHTML: ""};
  const noticeClasses = new Set();
  const noticeNode = {
    textContent: "",
    hidden: false,
    dataset: {},
    classList: {
      toggle(name, force) { if (force) noticeClasses.add(name); else noticeClasses.delete(name); },
    },
  };
  const nodes = new Map(selectors.map(selector => [
    selector,
    [selector === "[data-output-native-notice]" ? noticeNode : {textContent: "", hidden: false, classList: {toggle() {}}}],
  ]));
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputLocalWorkspace", localHost],
    ["#outputPromptCaptureWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);
  const listeners = new Map();
  const savedBodies = [];
  const activeSettings = {
    backend: "comfyui",
    enabled: true,
    endpoints: [],
    operation_routes: {generate: ["comfyui"], edit: []},
    comfyui: {
      base_url: "http://127.0.0.1:8188",
      timeout_seconds: 300,
      idle_unload_seconds: 0,
      workflows: {
        generate: {
          workflow: {"1": {class_type: "LoadImage", inputs: {image: "ref.png"}}},
          mapping: {fields: {reference_image_1: {node_id: "1", input_name: "image", kind: "image", mode: "replace"}}, output_node: "1"},
        },
      },
    },
    sd_webui: {},
  };
  const windowObj = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint, body) {
        if (endpoint === "model/image/output") return {settings: activeSettings, nai: null, revision: "r1", host_registered: false};
        if (endpoint === "model/image/output/reconnect") {
          return {
            reconnected: true,
            host_registered: false,
            status: "reconnected_no_ops",
            message: "V2 执行器已成功重连；当前尚未配置或启用可用的生图后端，请先添加模型或启用本地后端。",
          };
        }
        if (endpoint === "model/image/output/save") {
          savedBodies.push(body);
          return {settings: body.changes, nai: null, revision: "r2", host_registered: false};
        }
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: false}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(t, fn) { listeners.set(t, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: sel => nodes.get(sel) || [],
  };
  const ctx = {window: windowObj, document: windowObj.document, crypto: {randomUUID: () => "op"}, console, AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error};
  vm.runInNewContext(source, ctx, {filename: "output-page.js"});
  const settle = async () => { for (let i = 0; i < 4; i++) await new Promise(resolve => setImmediate(resolve)); };

  windowObj.CompanionOutputPage.mount(root);
  await settle();

  // 1. Reconnect returns reconnected_no_ops -> neutral banner, NO is-error class.
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "reconnect"}})}});
  await settle();
  assert.match(noticeNode.textContent, /尚未配置或启用可用的生图后端/);
  assert.equal(noticeClasses.has("is-error"), false, "reconnected_no_ops must NOT render red is-error box");
  assert.equal(noticeClasses.has("is-neutral"), true, "reconnected_no_ops must render calm is-neutral class");
  assert.equal(noticeNode.dataset.tone, "neutral");

  // 2. ComfyUI idle_unload_seconds input + slot guide + live mismatch warning render cleanly.
  assert.match(localHost.innerHTML, /data-output-native-field="comfyui\.idle_unload_seconds"/);
  assert.match(localHost.innerHTML, /data-output-comfyui-slot-guide/);
  assert.match(localHost.innerHTML, /文生图槽位（generate）与改图槽位（edit \/ mask_edit）互斥提醒/);
  assert.match(localHost.innerHTML, /data-output-comfyui-slot-warnings/);
  assert.match(localHost.innerHTML, /generate（文生图槽位）检测到图片或蒙版输入节点/);

  // 3. Out-of-bounds idle_unload_seconds (10s) is blocked client-side before save; valid 240s saves cleanly.
  const fieldTarget = value => ({
    type: "number",
    value: String(value),
    dataset: {outputNativeField: "comfyui.idle_unload_seconds"},
    matches: sel => sel === "[data-output-native-field]",
    closest: () => null,
  });
  listeners.get("change")?.({type: "change", target: fieldTarget(10)});
  assert.match(localHost.innerHTML, /data-output-idle-unload-error/);
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "save"}})}});
  await settle();
  assert.equal(savedBodies.length, 0);
  assert.equal(noticeClasses.has("is-error"), true);

  listeners.get("change")?.({type: "change", target: fieldTarget(240)});
  assert.doesNotMatch(localHost.innerHTML, /data-output-idle-unload-error/);
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "save"}})}});
  await settle();
  assert.equal(savedBodies.length, 1);
  assert.equal(savedBodies[0].changes.comfyui.idle_unload_seconds, 240);

  windowObj.CompanionOutputPage.unmount();
});

test("Work cards and preview dialog render covers cleanly, upgrade full-res over bridge, and auto-hide on error or missing cover", async () => {
  const thumbDataUrl = "data:image/png;base64,iVBORw0KGgo=";
  const fullDataUrl = "data:image/png;base64,R0lGODlhAQABAAAAACw=";
  const candThumbUrl = "data:image/jpeg;base64,/9j/4AAQSkZJRg==";

  function makeImageHarness(container) {
    const imgEvents = new Map();
    const frame = {dataset: {coverState: "loading"}, hidden: false};
    const cardClasses = new Set(["output-work-card", "has-cover"]);
    const card = {classList: {remove(name) { cardClasses.delete(name); }, has: name => cardClasses.has(name)}};
    const img = {
      src: "",
      complete: false,
      naturalWidth: 0,
      addEventListener(type, fn) { imgEvents.set(type, fn); },
      closest(sel) {
        if (sel.includes(".output-work-cover")) return frame;
        if (sel === ".output-work-card") return card;
        if (sel === "[data-output-work-cover]") return container === coverHero ? coverHero : null;
        return null;
      },
    };
    return {img, frame, card, cardClasses, trigger(type) { imgEvents.get(type)?.(); }};
  }

  let cardImgHarness = null;
  let dialogImgHarness = null;
  const worksHost = {
    innerHTML: "",
    textContent: "",
    querySelectorAll(sel) {
      if (sel === "img[data-output-work-cover-img]" && this.innerHTML.includes("data-output-work-cover-img")) {
        cardImgHarness = makeImageHarness(this);
        return [cardImgHarness.img];
      }
      return [];
    },
  };
  const coverHero = {
    hidden: true,
    innerHTML: "",
    querySelectorAll(sel) {
      if (sel === "img[data-output-work-cover-img]" && this.innerHTML.includes("data-output-work-cover-img")) {
        dialogImgHarness = makeImageHarness(this);
        return [dialogImgHarness.img];
      }
      return [];
    },
  };
  const workTitle = {textContent: ""};
  const workActions = {innerHTML: "", querySelector: () => null};
  const workText = {
    textContent: "",
    children: [],
    replaceChildren() { this.children = []; },
    append(el) { this.children.push(el); },
  };
  const dialog = {
    open: false,
    showModal() { this.open = true; },
    close() { this.open = false; },
    querySelector(sel) {
      if (sel === "[data-output-work-cover]") return coverHero;
      if (sel === "[data-output-work-title]") return workTitle;
      if (sel === "[data-output-work-actions]") return workActions;
      if (sel === "[data-output-work-text]") return workText;
      if (sel === "[data-output-work-cover] img[data-output-work-cover-img]") return dialogImgHarness?.img || null;
      return null;
    },
  };

  const listeners = new Map();
  const requests = [];
  const nodes = new Map(selectors.map(selector => [selector, [{textContent: "", hidden: false, classList: {toggle() {}}}]] ));
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["#output-panel-creation", {hidden: false}],
    ["[data-output-works-list]", worksHost],
    ["[data-output-work-dialog]", dialog],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);

  const sampleWorks = [
    {
      work_id: "w-covered",
      title: "海风书信",
      work_type: "短篇小说",
      state: "writing",
      revision: 1,
      head_version: "v-1",
      candidate_version: "v-2",
      created_at: "2026-12-09T10:00:00Z",
      cover: {
        asset_id: "work-cover-aaa",
        version_id: "v-1",
        available: true,
        width: 768,
        height: 1024,
        thumbnail: thumbDataUrl,
        cover_url: "/astrbot_plugin_private_companion/works/cover?work_id=w-covered&version_id=v-1&asset_id=work-cover-aaa",
      },
      cover_url: "/astrbot_plugin_private_companion/works/cover?work_id=w-covered&version_id=v-1&asset_id=work-cover-aaa",
      candidate_cover: {
        asset_id: "work-cover-bbb",
        version_id: "v-2",
        available: true,
        width: 768,
        height: 1024,
        thumbnail: candThumbUrl,
        cover_url: "/astrbot_plugin_private_companion/works/cover?work_id=w-covered&version_id=v-2&asset_id=work-cover-bbb",
      },
    },
    {
      work_id: "w-plain",
      title: "无封面笔记",
      work_type: "随笔",
      state: "finished",
      revision: 1,
      head_version: "v-plain",
      created_at: "2026-12-08T10:00:00Z",
      cover: null,
      cover_url: null,
      covers: [],
    },
    {
      work_id: "w-unsafe",
      title: "不安全封面拦截",
      work_type: "诗歌",
      state: "finished",
      revision: 1,
      head_version: "v-unsafe",
      created_at: "2026-12-07T10:00:00Z",
      cover: {
        asset_id: "bad-svg",
        available: true,
        thumbnail: "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=",
        cover_url: "javascript:alert(1)",
      },
      cover_url: "javascript:alert(1)",
    },
  ];

  const windowObj = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      roleTarget: () => ({target_id: "t-1", scope_kind: "private"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint, body) {
        requests.push({method, endpoint, body});
        if (endpoint === "works/library") return {works: sampleWorks, authoring_status: null};
        if (endpoint === "works/preview") {
          const isCand = body.version_id === "v-2";
          const work = sampleWorks.find(w => w.work_id === body.work_id);
          const cover = work?.work_id === "w-covered" ? (isCand ? work.candidate_cover : work.cover) : null;
          return {chapters: [{title: work?.title || "", text: "正文段落"}], cover, cover_url: cover?.cover_url || null};
        }
        if (endpoint === "works/cover") {
          return {asset_id: body.asset_id, data_url: fullDataUrl, mime_type: "image/png", width: 768, height: 1024};
        }
        if (endpoint === "model/image/output") return {settings: {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: [], edit: []}}, nai: null, revision: "r1", host_registered: false};
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: true, works_count: 3, candidate_count: 1, updated_at: "2026-12-09T10:00:00Z"}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {
      createElement: tag => ({tag, textContent: "", children: [], append(c) { this.children.push(c); }, click() {}, remove() {}}),
      body: {appendChild() {}},
    },
  };
  const root = {
    isConnected: true,
    addEventListener(t, fn) { listeners.set(t, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: sel => nodes.get(sel) || [],
  };
  const ctx = {window: windowObj, document: windowObj.document, crypto: {randomUUID: () => "op"}, console, AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error};
  vm.runInNewContext(source, ctx, {filename: "output-page.js"});
  const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(resolve => setImmediate(resolve)); };

  windowObj.CompanionOutputPage.mount(root);
  await settle();

  // 1. Covered card renders .has-cover + thumbnail; plain & unsafe-cover cards render clean without cover DOM.
  assert.match(worksHost.innerHTML, /class="output-work-card has-cover"[^>]*data-work-index="0"[\s\S]*?海风书信/);
  assert.match(worksHost.innerHTML, new RegExp(thumbDataUrl.replace(/[+/=]/g, "\\$&")));
  assert.match(worksHost.innerHTML, /class="output-work-card"[^>]*data-work-index="1"/);
  assert.match(worksHost.innerHTML, /class="output-work-card"[^>]*data-work-index="2"/);
  assert.equal((worksHost.innerHTML.match(/output-work-cover"/g) || []).length, 1);
  assert.doesNotMatch(worksHost.innerHTML, /javascript:alert/);
  assert.doesNotMatch(worksHost.innerHTML, /svg\+xml/);

  // 2. Load event marks cover ready; error event auto-hides cover frame and removes has-cover cleanly.
  assert.ok(cardImgHarness);
  cardImgHarness.trigger("load");
  assert.equal(cardImgHarness.frame.dataset.coverState, "ready");
  cardImgHarness.trigger("error");
  assert.equal(cardImgHarness.frame.hidden, true);
  assert.equal(cardImgHarness.cardClasses.has("has-cover"), false);

  // 3. Opening covered work with candidate opens candidate cover hero + upgrades full-res via works/cover?format=json.
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "work-preview", workIndex: "0"}})}});
  await settle();
  assert.equal(dialog.open, true);
  assert.equal(coverHero.hidden, false);
  assert.match(coverHero.innerHTML, /续写候选稿封面/);
  assert.match(coverHero.innerHTML, /768 × 1024/);
  const candFullReq = requests.find(r => r.endpoint === "works/cover" && r.body.format === "json" && r.body.asset_id === "work-cover-bbb");
  assert.ok(candFullReq, "should upgrade candidate dialog cover via authenticated works/cover?format=json bridge");
  assert.ok(dialogImgHarness.img.src === fullDataUrl || coverHero.innerHTML.includes(fullDataUrl));

  // Switching to head version renders head cover badge and upgrades head cover cleanly.
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "work-head"}})}});
  await settle();
  assert.equal(coverHero.hidden, false);
  assert.match(coverHero.innerHTML, /当前版本封面/);
  const headFullReq = requests.find(r => r.endpoint === "works/cover" && r.body.format === "json" && r.body.asset_id === "work-cover-aaa");
  assert.ok(headFullReq, "should upgrade head dialog cover via authenticated works/cover?format=json bridge");

  // 4. Switching to plain work hides cover hero cleanly with zero stale cover left over.
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "work-preview", workIndex: "1"}})}});
  await settle();
  assert.equal(coverHero.hidden, true);
  assert.equal(coverHero.innerHTML, "");

  windowObj.CompanionOutputPage.unmount();
});

test("Work preview dialog blocks XSS in cover dimensions, deduplicates in-flight cover upgrades without flicker, and honors reduced motion", async () => {
  const thumbDataUrl = "data:image/png;base64,iVBORw0KGgo=";
  const fullDataUrl = "data:image/png;base64,R0lGODlhAQABAAAAACw=";

  let coverHeroWrites = 0;
  let coverHeroHtml = "";
  let dialogImg = null;
  let dialogFrame = null;
  const coverHero = {
    hidden: true,
    get innerHTML() { return coverHeroHtml; },
    set innerHTML(val) {
      coverHeroWrites += 1;
      coverHeroHtml = val;
    },
    querySelectorAll(sel) {
      if (sel === "img[data-output-work-cover-img]" && coverHeroHtml.includes("data-output-work-cover-img")) {
        dialogFrame = {dataset: {coverState: "loading"}, hidden: false};
        dialogImg = {
          src: "",
          complete: false,
          naturalWidth: 0,
          addEventListener() {},
          closest(s) { return s.includes(".output-work-cover") ? dialogFrame : null; },
        };
        return [dialogImg];
      }
      return [];
    },
  };
  const workTitle = {textContent: ""};
  const workActions = {innerHTML: "", querySelector: () => null};
  const workText = {textContent: "", children: [], replaceChildren() { this.children = []; }, append(el) { this.children.push(el); }};
  const dialog = {
    open: false,
    showModal() { this.open = true; },
    close() { this.open = false; },
    querySelector(sel) {
      if (sel === "[data-output-work-cover]") return coverHero;
      if (sel === "[data-output-work-title]") return workTitle;
      if (sel === "[data-output-work-actions]") return workActions;
      if (sel === "[data-output-work-text]") return workText;
      if (sel === "[data-output-work-cover] img[data-output-work-cover-img]") return dialogImg;
      return null;
    },
  };
  const worksHost = {innerHTML: "", textContent: "", querySelectorAll: () => []};
  const listeners = new Map();
  const nodes = new Map(selectors.map(selector => [selector, [{textContent: "", hidden: false, classList: {toggle() {}}}]] ));
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["#output-panel-creation", {hidden: false}],
    ["[data-output-works-list]", worksHost],
    ["[data-output-work-dialog]", dialog],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);

  let resolveCoverReq = null;
  let coverRequestCount = 0;
  const xssWork = {
    work_id: "w-xss",
    title: "防注入与防重发作品",
    work_type: "短篇",
    state: "finished",
    revision: 1,
    head_version: "v-1",
    created_at: "2026-12-09T10:00:00Z",
    cover: {
      asset_id: "work-cover-dedup",
      version_id: "v-1",
      available: true,
      width: '<img src=x onerror="alert(1)">',
      height: true,
      thumbnail: thumbDataUrl,
      cover_url: "/astrbot_plugin_private_companion/works/cover?work_id=w-xss&version_id=v-1&asset_id=work-cover-dedup",
    },
    cover_url: "/astrbot_plugin_private_companion/works/cover?work_id=w-xss&version_id=v-1&asset_id=work-cover-dedup",
  };

  const windowObj = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      roleTarget: () => ({target_id: "t-1", scope_kind: "private"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint, body) {
        if (endpoint === "works/library") return {works: [xssWork], authoring_status: null};
        if (endpoint === "works/preview") {
          return {chapters: [{title: xssWork.title, text: "正文"}], cover: xssWork.cover, cover_url: xssWork.cover_url};
        }
        if (endpoint === "works/cover") {
          coverRequestCount += 1;
          return await new Promise(resolve => { resolveCoverReq = resolve; });
        }
        if (endpoint === "model/image/output") return {settings: {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: [], edit: []}}, nai: null, revision: "r1", host_registered: false};
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: true, works_count: 1, candidate_count: 0, updated_at: "2026-12-09T10:00:00Z"}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {
      createElement: tag => ({tag, textContent: "", children: [], append(c) { this.children.push(c); }, click() {}, remove() {}}),
      body: {appendChild() {}},
    },
  };
  const root = {
    isConnected: true,
    addEventListener(t, fn) { listeners.set(t, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: sel => nodes.get(sel) || [],
  };
  const ctx = {window: windowObj, document: windowObj.document, crypto: {randomUUID: () => "op"}, console, AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error, Number};
  vm.runInNewContext(source, ctx, {filename: "output-page.js"});
  const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(resolve => setImmediate(resolve)); };

  windowObj.CompanionOutputPage.mount(root);
  await settle();

  // Open work while works/cover is intentionally slower than works/preview.
  coverHeroWrites = 0;
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "work-preview", workIndex: "0"}})}});
  await settle();

  // 1. Malicious width / boolean height are stripped cleanly (zero XSS, no dims badge).
  assert.doesNotMatch(coverHeroHtml, /onerror/i);
  assert.doesNotMatch(coverHeroHtml, /<img src=x/i);
  assert.doesNotMatch(coverHeroHtml, /output-work-cover-dims/);

  // 2. works/preview returned same cover -> coverHero.innerHTML written ONLY ONCE (no flicker),
  //    and works/cover?format=json was requested ONLY ONCE (deduplicated!).
  assert.equal(coverHeroWrites, 1, "same cover from works/preview must not rewrite coverHost.innerHTML");
  assert.equal(coverRequestCount, 1, "must issue exactly one works/cover?format=json request");

  // Even clicking again while the first request is still in flight coalesces via workCoverPending!
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "work-preview", workIndex: "0"}})}});
  await settle();
  assert.equal(coverRequestCount, 1, "in-flight workCoverPending must coalesce duplicate cover requests");

  // Resolving the single in-flight request upgrades the dialog image cleanly.
  resolveCoverReq({asset_id: "work-cover-dedup", data_url: fullDataUrl, mime_type: "image/png", width: 768, height: 1024});
  await settle();
  assert.equal(dialogImg.src, fullDataUrl);
  assert.equal(dialogFrame.dataset.coverState, "ready");

  // 3. Verify output-page.css disables hover cover zoom under reduced-motion and data-motion="off".
  const outputCss = fs.readFileSync(path.join(__dirname, "..", "pages", "陪伴小屋", "output-page.css"), "utf8");
  assert.match(outputCss, /@media \(prefers-reduced-motion:reduce\)\{[^\n]*\.output-work-list button\.has-cover:hover \.output-work-cover img\{transform:none\}/);
  assert.match(outputCss, /:root\[data-motion="off"\] \.output-work-list button\.has-cover:hover \.output-work-cover img\{transform:none\}/);

  windowObj.CompanionOutputPage.unmount();
});

test("Editorial bookshelf: pure-CSS monogram bookplates, spotlight strip, toolbar filters, sort, grid/list toggle, progressive load-more, and error banner", async () => {
  const thumbDataUrl = "data:image/png;base64,iVBORw0KGgo=";
  const worksData = [
    {
      work_id: "w-active",
      title: "海风书信",
      work_type: "短篇小说",
      state: "writing",
      revision: 2,
      head_version: "v-1",
      candidate_version: "v-2",
      candidate_finished: true,
      candidate_at: "2026-12-11T13:00:00Z",
      created_at: "2026-12-10T10:00:00Z",
      excerpt: "海风穿过百叶窗，信纸边角微微卷起。",
      char_count: 1420,
      cover: {asset_id: "cov-1", available: true, thumbnail: thumbDataUrl, width: 768, height: 1024},
      covers: [
        {asset_id: "cov-1", available: true, thumbnail: thumbDataUrl, width: 768, height: 1024},
        {asset_id: "cov-2", available: true, thumbnail: thumbDataUrl, width: 768, height: 1024},
      ],
    },
    ...Array.from({length: 22}, (_, i) => ({
      work_id: `w-fin-${i + 1}`,
      title: i === 0 ? "五度的阳光" : `窗台札记 ${String(i + 1).padStart(2, "0")}`,
      work_type: i % 3 === 0 ? "随笔/散文" : i % 3 === 1 ? "诗歌" : "短篇小说",
      state: "finished",
      revision: 1,
      head_version: `v-fin-${i + 1}`,
      created_at: `2026-11-${String(25 - i).padStart(2, "0")}T10:00:00Z`,
      excerpt: i === 0 ? "冬日午后的阳台上，光影静静停在茶杯边缘。" : `第 ${i + 1} 篇静谧片段`,
      char_count: 680 + i * 35,
      cover: null,
      covers: [],
    })),
  ];

  const worksHost = {innerHTML: "", textContent: "", querySelectorAll: () => []};
  const filterHost = {innerHTML: "", hidden: true};
  const totalBadge = {textContent: "0"};
  const searchClearBtn = {hidden: true};
  const searchInput = {value: "", focus() {}};
  const viewBtns = [
    {dataset: {worksView: "grid"}, classList: {toggle() {}}, setAttribute() {}},
    {dataset: {worksView: "list"}, classList: {toggle() {}}, setAttribute() {}},
  ];
  const listeners = new Map();
  const nodes = new Map([
    ...selectors.map(selector => [selector, [{textContent: "", hidden: false, classList: {toggle() {}}}]]),
    ['[data-output-native-action="works-view"]', viewBtns],
    ['[data-output-content-kpi="candidates"]', [{classList: {toggle() {}}}]],
  ]);
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["#output-panel-creation", {hidden: false}],
    ["[data-output-works-list]", worksHost],
    ["[data-output-works-filters]", filterHost],
    ["[data-output-works-total]", totalBadge],
    ["[data-output-works-search]", searchInput],
    ['[data-output-native-action="works-search-clear"]', searchClearBtn],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);
  const windowObj = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      roleTarget: () => ({target_id: "t-1", scope_kind: "private"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint) {
        if (endpoint === "works/library") {
          return {
            works: worksData,
            authoring_status: {state: "failed", code: "content_authoring_capacity", window_title: "晚间写作", retryable: true},
          };
        }
        if (endpoint === "model/image/output") return {settings: {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: [], edit: []}}, nai: null, revision: "r1", host_registered: false};
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: true, works_count: worksData.length, candidate_count: 1, updated_at: "2026-12-11T13:00:00Z"}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(t, fn) { listeners.set(t, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: sel => nodes.get(sel) || [],
  };
  const ctx = {window: windowObj, document: windowObj.document, crypto: {randomUUID: () => "op"}, console, AbortController, Event, setTimeout, clearTimeout, Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error, Number};
  vm.runInNewContext(source, ctx, {filename: "output-page.js"});
  const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(resolve => setImmediate(resolve)); };
  const fireClick = (action, dataset = {}) => listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: action, ...dataset}})}});

  windowObj.CompanionOutputPage.mount(root);
  await settle();

  // 1. Error banner isolated above spotlight/archive; total count updated; dynamic filters built.
  assert.equal(totalBadge.textContent, "23");
  assert.equal(filterHost.hidden, false);
  assert.match(filterHost.innerHTML, /正在续写<b>1<\/b>/);
  assert.match(filterHost.innerHTML, /待采用<b>1<\/b>/);
  assert.match(filterHost.innerHTML, /随笔\/散文<b>8<\/b>/);
  assert.match(worksHost.innerHTML, /class="output-authoring-alert"/);
  assert.match(worksHost.innerHTML, /class="output-works-section output-works-spotlight"/);
  assert.match(worksHost.innerHTML, /审阅新稿 →/);
  assert.match(worksHost.innerHTML, /output-work-cover-count[^>]*>2<\/span>/);
  assert.match(worksHost.innerHTML, /output-work-bookplate" data-tone=/);
  assert.match(worksHost.innerHTML, /冬日午后的阳台上/);

  // 2. Progressive pagination caps archive at 18 initially, then loads all on works-more.
  assert.match(worksHost.innerHTML, /已展示 18 \/ 22 部作品/);
  fireClick("works-more");
  assert.doesNotMatch(worksHost.innerHTML, /已展示 18 \/ 22 部作品/);

  // 3. Search filters cleanly; no match renders the literary empty state.
  listeners.get("input")?.({target: {matches: s => s === "[data-output-works-search]", value: "五度"}});
  assert.equal(searchClearBtn.hidden, false);
  assert.match(worksHost.innerHTML, /五度的阳光/);
  assert.doesNotMatch(worksHost.innerHTML, /海风书信/);
  listeners.get("input")?.({target: {matches: s => s === "[data-output-works-search]", value: "不存在的篇章"}});
  assert.match(worksHost.innerHTML, /没有找到符合筛选条件的作品/);
  fireClick("works-reset-filters");
  assert.match(worksHost.innerHTML, /海风书信/);

  // 4. Genre filter & Grid/List view toggle update layout cleanly.
  fireClick("works-genre", {worksGenre: "诗歌"});
  assert.doesNotMatch(worksHost.innerHTML, /五度的阳光/);
  assert.match(worksHost.innerHTML, /output-work-bookplate-seal">诗歌/);
  fireClick("works-view", {worksView: "list"});
  assert.match(worksHost.innerHTML, /output-work-grid is-list/);

  windowObj.CompanionOutputPage.unmount();
});

test("3-zone literary reading studio: serif toggle, multi-cover switcher, lightbox zoom, TOC, copy/export, prev/next, keyboard nav, and backdrop close", async () => {
  const thumbA = "data:image/png;base64,iVBORw0KGgo=";
  const thumbB = "data:image/jpeg;base64,/9j/4AAQSkZJRg==";
  const fullB = "data:image/png;base64,R0lGODlhAQABAAAAACw=";
  const storeMap = new Map();
  const localStorageMock = {getItem: k => storeMap.get(k) ?? null, setItem: (k, v) => storeMap.set(k, String(v))};
  const docClasses = new Set();
  const clipboardWrites = [];
  const downloads = [];

  const worksData = [
    {
      work_id: "w-1",
      title: "五度的阳光",
      work_type: "随笔/散文",
      state: "finished",
      revision: 1,
      head_version: "v-1",
      created_at: "2026-12-11T10:00:00Z",
      cover: {asset_id: "cov-a", available: true, width: 832, height: 1216, mime_type: "image/webp", thumbnail: thumbA},
      covers: [
        {asset_id: "cov-a", available: true, width: 832, height: 1216, mime_type: "image/webp", thumbnail: thumbA},
        {asset_id: "cov-b", available: true, width: 1024, height: 1024, mime_type: "image/png", thumbnail: thumbB},
      ],
    },
    {
      work_id: "w-2",
      title: "晚风与茶",
      work_type: "短篇小说",
      state: "finished",
      revision: 1,
      head_version: "v-2",
      created_at: "2026-12-10T10:00:00Z",
      cover: null,
      covers: [],
    },
  ];

  const submeta = {innerHTML: ""};
  const toc = {innerHTML: "", hidden: true};
  const progress = {innerHTML: ""};
  const prevBtn = {disabled: true, title: ""};
  const nextBtn = {disabled: true, title: ""};
  const fontLabel = {textContent: "衬线"};
  const fontBtn = {
    ariaPressed: "false",
    setAttribute(k, v) { if (k === "aria-pressed") this.ariaPressed = v; },
    classList: {toggle() {}},
    querySelector: () => fontLabel,
  };
  const scroller = {scrollTop: 99};
  const coverHero = {hidden: true, innerHTML: "", querySelectorAll: () => []};
  const workTitle = {textContent: ""};
  const workActions = {innerHTML: "", querySelector: () => null};
  const workText = {innerHTML: "", textContent: "", children: [], replaceChildren() { this.children = []; }, append(el) { this.children.push(el); }};
  const lightboxHost = {innerHTML: "", hidden: true, classList: {add() {}, remove() {}, contains: () => false}, removeAttribute() {}};
  const dialog = {
    open: false,
    dataset: {readerFont: "sans"},
    showModal() { this.open = true; },
    close() { this.open = false; },
    addEventListener() {},
    contains: () => false,
    querySelector(sel) {
      if (sel === "[data-output-work-cover]") return coverHero;
      if (sel === "[data-output-work-title]") return workTitle;
      if (sel === "[data-output-work-submeta]") return submeta;
      if (sel === "[data-output-work-toc]") return toc;
      if (sel === "[data-output-work-actions]") return workActions;
      if (sel === "[data-output-work-text]") return workText;
      if (sel === "[data-output-work-scroll]") return scroller;
      if (sel === "[data-output-work-progress]") return progress;
      if (sel === '[data-output-native-action="work-prev"]') return prevBtn;
      if (sel === '[data-output-native-action="work-next"]') return nextBtn;
      if (sel === '[data-output-native-action="work-font-toggle"]') return fontBtn;
      return null;
    },
  };

  const listeners = new Map();
  let keydownHandler = null;
  const requests = [];
  const worksHost = {innerHTML: "", textContent: "", querySelectorAll: () => []};
  const nodes = new Map(selectors.map(selector => [selector, [{textContent: "", hidden: false, classList: {toggle() {}}}]] ));
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", lightboxHost],
    ["#output-panel-creation", {hidden: false}],
    ["[data-output-works-list]", worksHost],
    ["[data-output-work-dialog]", dialog],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);
  const windowObj = {
    addEventListener(type, fn) { if (type === "keydown") keydownHandler = fn; },
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-a",
      role: () => ({role_id: "role-a", model_api: "model", image_material_api: "image-materials"}),
      roleTarget: () => ({target_id: "t-1", scope_kind: "private"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint, body) {
        requests.push({method, endpoint, body});
        if (endpoint === "works/library") return {works: worksData, authoring_status: null};
        if (endpoint === "works/preview") {
          if (body.work_id === "w-1") {
            return {
              chapters: [
                {title: "第一章 窗边微光", text: "第一段文字内容。\n\n第二段慢慢展开。"},
                {title: "第二章 午后余温", text: "第三段温暖的收尾。"},
              ],
              cover: worksData[0].cover,
              covers: worksData[0].covers,
            };
          }
          return {chapters: [{title: "晚风与茶", text: "晚风轻拂茶香。"}], cover: null, covers: []};
        }
        if (endpoint === "works/cover") {
          return {asset_id: body.asset_id, data_url: fullB, mime_type: "image/png", width: 1024, height: 1024};
        }
        if (endpoint === "model/image/output") return {settings: {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: [], edit: []}}, nai: null, revision: "r1", host_registered: false};
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: true, works_count: 2, candidate_count: 0, updated_at: "2026-12-11T10:00:00Z"}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {
      documentElement: {classList: {add: c => docClasses.add(c), remove: c => docClasses.delete(c)}},
      createElement: tag => {
        const el = {tag, textContent: "", href: "", download: "", children: [], setAttribute() {}, append(c) { this.children.push(c); }, click() { if (tag === "a") downloads.push({href: this.href, download: this.download}); }, remove() {}};
        return el;
      },
      body: {appendChild() {}},
    },
  };
  const root = {
    isConnected: true,
    addEventListener(t, fn) { listeners.set(t, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: sel => nodes.get(sel) || [],
  };
  const ctx = {
    window: windowObj, document: windowObj.document, localStorage: localStorageMock,
    navigator: {clipboard: {writeText: async text => { clipboardWrites.push(text); }}},
    crypto: {randomUUID: () => "op"}, console, AbortController, Event, setTimeout, clearTimeout,
    Promise, Math, Date, JSON, Object, String, Array, Map, Set, Error, Number, encodeURIComponent,
  };
  vm.runInNewContext(source, ctx, {filename: "output-page.js"});
  const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(resolve => setImmediate(resolve)); };
  const fireClick = (action, dataset = {}, extra = {}) => listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: action, ...dataset}, ...extra})}});

  windowObj.CompanionOutputPage.mount(root);
  await settle();

  // 1. Open work 1 -> locks body scroll, resets scrollTop, renders multi-chapter TOC, submeta, multi-cover strip & collapsed specs.
  fireClick("work-preview", {workIndex: "0"});
  await settle();
  assert.equal(dialog.open, true);
  assert.equal(docClasses.has("has-work-dialog-open"), true);
  assert.equal(scroller.scrollTop, 0);
  assert.equal(toc.hidden, false);
  assert.match(toc.innerHTML, /第一章 窗边微光/);
  assert.match(toc.innerHTML, /第二章 午后余温/);
  assert.match(submeta.innerHTML, /字/);
  assert.match(submeta.innerHTML, /约 1 分钟读完/);
  assert.match(coverHero.innerHTML, /同版本书封（1\/2）/);
  assert.match(coverHero.innerHTML, /<details class="output-work-cover-details"><summary>书封画面规格<\/summary>/);
  assert.equal(prevBtn.disabled, true);
  assert.equal(nextBtn.disabled, false);
  assert.match(progress.innerHTML, /第 1 \/ 2 篇/);

  // 2. Serif / Sans toggle persists cleanly.
  fireClick("work-font-toggle");
  assert.equal(dialog.dataset.readerFont, "serif");
  assert.equal(localStorageMock.getItem("companion.works.readerFont"), "serif");
  assert.equal(fontLabel.textContent, "无衬线");

  // 3. Multi-cover switcher selects cover 2 and upgrades via works/cover.
  fireClick("work-cover-select", {coverIndex: "1"});
  await settle();
  assert.match(coverHero.innerHTML, /同版本书封（2\/2）/);
  assert.ok(requests.some(r => r.endpoint === "works/cover" && r.body.asset_id === "cov-b"));

  // 4. Clicking cover opens unified HD lightbox with both covers.
  fireClick("work-cover-zoom");
  await settle();
  assert.equal(lightboxHost.hidden, false);
  assert.match(lightboxHost.innerHTML, /五度的阳光/);
  assert.match(lightboxHost.innerHTML, /2 \/ 2/);
  fireClick("album-close");
  await settle();
  assert.equal(lightboxHost.hidden, true);
  assert.equal(dialog.open, true);

  // 5. Copy full text & Export Markdown.
  const copyLabel = {textContent: "复制全文"};
  fireClick("work-copy", {}, {classList: {add() {}, remove() {}}, querySelector: () => copyLabel});
  await settle();
  assert.equal(clipboardWrites.length, 1);
  assert.match(clipboardWrites[0], /^# 五度的阳光/);
  assert.match(clipboardWrites[0], /第一段文字内容/);
  assert.equal(copyLabel.textContent, "✓ 已复制全文");
  fireClick("work-export");
  assert.equal(downloads.length, 1);
  assert.equal(downloads[0].download, "五度的阳光.md");

  // 6. Keyboard ArrowRight steps to next work, backdrop click closes & releases scroll lock.
  keydownHandler?.({key: "ArrowRight", target: {tagName: "BODY"}, preventDefault() {}});
  await settle();
  assert.equal(workTitle.textContent, "晚风与茶");
  assert.equal(prevBtn.disabled, false);
  assert.equal(nextBtn.disabled, true);
  listeners.get("click")?.({target: dialog});
  assert.equal(dialog.open, false);
  assert.equal(docClasses.has("has-work-dialog-open"), false);

  windowObj.CompanionOutputPage.unmount();
});

test("Creation top ribbon, policy authoring card, workbench placeholder/override fix, materials balance, and PiP avoidance CSS contracts", () => {
  const appJs = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/app.js"), "utf8");
  const outputCss = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/output-page.css"), "utf8");
  const workbenchJs = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/workbench-page.js"), "utf8");
  const configEditorJs = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/config-editor.js"), "utf8");

  // 1. outputConfigView no longer wipes helps; save dock covers content.authoring + photo.reference + wardrobe; duplicate route note removed.
  const fnBody = appJs.slice(appJs.indexOf("function renderOutputOriginal()"), appJs.indexOf("function mountOutputPreviewImage()"));
  assert.doesNotMatch(fnBody, /output-route-note/, "duplicate bottom .output-route-note must be removed");
  assert.match(fnBody, /output-content-ribbon/);
  assert.match(fnBody, /data-output-authoring-summary/);
  assert.match(fnBody, /data-output-works-search/);
  assert.match(fnBody, /data-output-work-scroll/);
  assert.match(fnBody, /data-output-work-foot/);
  assert.doesNotMatch(appJs, /helps:Object\.fromEntries\(Object\.keys\(definition\.helps/, "outputConfigView must preserve helps");
  assert.match(appJs, /new Set\(\['image\.output','quota','image_review','content\.authoring','photo\.reference','wardrobe'\]\)/);

  // 2. workbench-page.js supports textarea placeholder + softMaxChars counter and fixes inverted inherited && !locked reset check.
  assert.match(workbenchJs, /const placeholder = item\.placeholder \? ` placeholder="\$\{e\(item\.placeholder\)\}"` : ""/);
  assert.match(workbenchJs, /const counterLimit = item\.maximumChars \?\? item\.softMaxChars/);
  assert.match(workbenchJs, /const layerOverridden = provenance\.explicit === true && provenance\.layer === writeLayer/);
  assert.doesNotMatch(workbenchJs, /: inherited && !locked\s*\n\s*\? `<button type="button" class="wb-reset"/);
  assert.match(configEditorJs, /placeholders:\s*\{[\s\S]*direction_prompt:/);

  // 3. CSS enforces PiP bottom avoidance, tabular non-wrapping KPIs, balanced materials tab, pure-CSS bookplates, 3-zone reader, and mobile bottom sheet.
  assert.match(outputCss, /\.output-page\{[^}]*padding-bottom:calc\(var\(--shell-pip-avoid-h,104px\) \+ var\(--sp-7\)\)/);
  assert.match(outputCss, /\.output-content-kpi strong\{[^}]*font-variant-numeric:tabular-nums;white-space:nowrap/);
  assert.match(outputCss, /\.output-material-settings\{display:grid!important;grid-template-columns:minmax\(0,1fr\)/);
  assert.match(outputCss, /\.output-work-bookplate\{/);
  assert.match(outputCss, /\.output-work-dialog\[open\]\{display:flex;flex-direction:column/);
  assert.match(outputCss, /\.output-work-scroll\{flex:1 1 auto;min-height:0;overflow-y:auto/);
  assert.match(outputCss, /env\(safe-area-inset-bottom,0px\)/);

  // 4. BUG-1 regression guard: works search wrapper must NOT be <label> (multi-labelable breaks clear button click in Chrome),
  //    and clear button SVG must ignore pointer events while [hidden] strictly hides the grid button.
  assert.doesNotMatch(fnBody, /<label\b[^>]*class="output-works-search"/, "works search wrapper must not be <label>");
  assert.match(fnBody, /<div\s+class="output-works-search"\s+role="search">/, "works search wrapper must be <div class=\"output-works-search\" role=\"search\">");
  assert.match(outputCss, /\.output-works-search-clear\[hidden\]\{display:none\}/, "[hidden] must hide .output-works-search-clear");
  assert.match(outputCss, /\.output-works-search-clear\s+svg\{pointer-events:none\}/, "clear button svg must not intercept clicks");
  assert.match(outputCss, /\.output-works-search\s*>\s*svg\{pointer-events:none\}/, "leading search icon svg must not intercept clicks");

  // 5. R2/R3 regression guards: switch fields use 2-row CSS Grid (never row-flex that crushes labels),
  //    #outputVisualSaveDock carries data-sticky-action-bar, and PiP avoidance vars are wired cleanly.
  assert.match(
    outputCss,
    /\.output-page \.wb-field:has\(\.wb-switch\) \.wb-field-main\{display:grid;grid-template-columns:minmax\(0,1fr\) auto;/,
    "switch fields in .output-page must use 2-row CSS Grid",
  );
  assert.match(
    outputCss,
    /\.output-page \.wb-field:has\(\.wb-switch\) \.wb-field-main>\.wb-help\{grid-column:1 \/ -1;grid-row:2\}/,
    "switch field help text must span row 2 full-width",
  );
  assert.doesNotMatch(
    outputCss,
    /\.output-page \.wb-field:has\(\.wb-switch\) \.wb-field-main\{display:flex/,
    "switch fields must never revert to row-flex",
  );
  assert.match(
    fnBody,
    /<div id="outputVisualSaveDock" class="output-floating-dock" data-sticky-action-bar\b/,
    "#outputVisualSaveDock must carry data-sticky-action-bar so shell.css PiP lift fires",
  );
  assert.match(
    outputCss,
    /#homeShell\[data-away="true"\] \.output-floating-dock\{padding-right:calc\(var\(--shell-pip-avoid-w, 0px\) \+ var\(--sp-2\)\)\}/,
    "output floating dock must reserve right PiP clearance when away",
  );
});

test("Sandboxed iframe SecurityError on localStorage/sessionStorage never bricks output-page.js mount, routes, album, or works load-more/expand-all", async () => {
  const worksData = Array.from({length: 32}, (_, i) => ({
    work_id: `w-sb-${i + 1}`,
    title: `沙盒作品 ${String(i + 1).padStart(2, "0")}`,
    work_type: i % 2 === 0 ? "随笔/散文" : "短篇小说",
    state: "finished",
    revision: 1,
    head_version: `v-${i + 1}`,
    created_at: `2026-12-${String(Math.max(1, 31 - i)).padStart(2, "0")}T10:00:00Z`,
    excerpt: `沙盒测试摘录 ${i + 1}`,
    char_count: 520 + i * 10,
    cover: null,
    covers: [],
  }));

  const requests = [];
  const worksHost = {innerHTML: "", textContent: "", querySelectorAll: () => []};
  const albumHost = {innerHTML: "", hidden: false};
  const selectorHost = {innerHTML: ""};
  const localHost = {innerHTML: ""};
  const naiHost = {innerHTML: ""};
  const obsHost = {innerHTML: ""};
  const filterHost = {innerHTML: "", hidden: true};
  const totalBadge = {textContent: "0"};
  const listeners = new Map();
  const nodes = new Map([
    ...selectors.map(selector => [selector, [{textContent: "", hidden: false, classList: {toggle() {}}}]]),
    ['[data-output-native-action="works-view"]', []],
    ['[data-output-content-kpi="candidates"]', [{classList: {toggle() {}}}]],
  ]);
  const single = new Map([
    ["#outputAlbumWorkspace", albumHost],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["#output-panel-creation", {hidden: false}],
    ["[data-output-works-list]", worksHost],
    ["[data-output-works-filters]", filterHost],
    ["[data-output-works-total]", totalBadge],
    ["[data-output-works-search]", {value: "", focus() {}}],
    ['[data-output-native-action="works-search-clear"]', {hidden: true}],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", selectorHost],
    ["#outputLocalWorkspace", localHost],
    ["#outputNaiWorkspace", naiHost],
    ["#outputObservationWorkspace", obsHost],
  ]);

  const windowObj = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-sb",
      role: () => ({role_id: "role-sb", model_api: "model", image_material_api: "image-materials"}),
      roleTarget: () => ({target_id: "t-sb", scope_kind: "private"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint) {
        requests.push(`${method} ${endpoint}`);
        if (endpoint === "works/library") return {works: worksData, authoring_status: null};
        if (endpoint === "model/image/output") {
          return {
            settings: {backend: "local", enabled: true, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: ["local"], edit: []}},
            nai: {installed: false, available: false},
            revision: "r-sb",
            host_registered: true,
          };
        }
        if (endpoint === "model/image/observability") {
          return {images: {total: 1, items: []}, content: {available: true, works_count: worksData.length, candidate_count: 0, updated_at: "2026-12-12T10:00:00Z"}};
        }
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") {
          return {
            items: [{image_id: "img-sb-1", kind: "selfie", created_at: "2026-12-12T10:00:00Z", thumbnail: "data:image/png;base64,iVBORw0KGgo=", width: 512, height: 512}],
            total: 1,
            next_cursor: null,
          };
        }
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    addEventListener() {},
    removeEventListener() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(t, fn) { listeners.set(t, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => single.get(sel) || null,
    querySelectorAll: sel => nodes.get(sel) || [],
  };

  // Exact Chromium sandboxed iframe (missing allow-same-origin) simulation:
  // even evaluating `typeof localStorage` or `globalThis.localStorage` throws DOMException SecurityError!
  const ctx = {
    window: windowObj,
    document: windowObj.document,
    crypto: {randomUUID: () => "op-sb"},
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
    Array,
    Map,
    Set,
    Error,
    Number,
  };
  const throwSecurityError = name => () => {
    const err = new Error(`Failed to read the '${name}' property from 'Window': The document is sandboxed and lacks the 'allow-same-origin' flag.`);
    err.name = "SecurityError";
    throw err;
  };
  Object.defineProperty(ctx, "localStorage", {configurable: true, enumerable: true, get: throwSecurityError("localStorage")});
  Object.defineProperty(ctx, "sessionStorage", {configurable: true, enumerable: true, get: throwSecurityError("sessionStorage")});
  Object.defineProperty(windowObj, "localStorage", {configurable: true, enumerable: true, get: throwSecurityError("localStorage")});
  Object.defineProperty(windowObj, "sessionStorage", {configurable: true, enumerable: true, get: throwSecurityError("sessionStorage")});

  vm.runInNewContext(source, ctx, {filename: "output-page.js"});
  const settle = async () => { for (let i = 0; i < 8; i++) await new Promise(resolve => setImmediate(resolve)); };
  const fireClick = (action, dataset = {}) => listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: action, ...dataset}})}});

  assert.doesNotThrow(() => windowObj.CompanionOutputPage.mount(root));
  await settle();

  // Mount attached listeners & loaded summary, routes, album, and works.
  assert.equal(typeof listeners.get("click"), "function");
  assert.ok(requests.includes("GET model/image/output"), "refresh() must run");
  assert.ok(requests.includes("GET image-materials/album"), "loadAlbum() must run");
  assert.ok(requests.includes("GET model/image/observability"), "refreshObservability() must run");
  assert.ok(requests.includes("GET works/library"), "loadWorks() must run");
  assert.ok(selectorHost.innerHTML.length > 0, "native route selector must render");
  assert.ok(albumHost.innerHTML.length > 0, "album workspace must render");

  // Initial visible count is 18 / 32; clicking works-more advances 18 -> 32 cleanly.
  assert.equal((worksHost.innerHTML.match(/data-output-native-action="work-preview"/g) || []).length, 18);
  assert.match(worksHost.innerHTML, /已展示 18 \/ 32 部作品/);
  assert.doesNotThrow(() => fireClick("works-more"));
  assert.equal((worksHost.innerHTML.match(/data-output-native-action="work-preview"/g) || []).length, 32);

  // Storage-backed click handlers must also never throw under SecurityError.
  assert.doesNotThrow(() => fireClick("authoring-toggle"));
  assert.doesNotThrow(() => fireClick("work-font-toggle"));

  // Re-mount and verify works-more-all also jumps straight 18 -> 32.
  windowObj.CompanionOutputPage.mount(root);
  await settle();
  assert.equal((worksHost.innerHTML.match(/data-output-native-action="work-preview"/g) || []).length, 18);
  assert.doesNotThrow(() => fireClick("works-more-all"));
  assert.equal((worksHost.innerHTML.match(/data-output-native-action="work-preview"/g) || []).length, 32);

  windowObj.CompanionOutputPage.unmount();
});

test("创作与作品 integrates CompanionAutoScroll for automatic infinite scroll, manual load-more/expand-all, filter reset, and tab/unmount cleanup", async () => {
  const autoScrollSource = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/auto-scroll-loader.js"), "utf8");
  const worksData = Array.from({length: 40}, (_, i) => ({
    work_id: `w-auto-${i + 1}`,
    title: `自动滚动篇章 ${String(i + 1).padStart(2, "0")}`,
    work_type: i % 2 === 0 ? "随笔/散文" : "诗歌",
    state: "finished",
    revision: 1,
    head_version: `v-${i + 1}`,
    created_at: `2026-12-${String(Math.max(1, 31 - (i % 28))).padStart(2, "0")}T10:00:00Z`,
    excerpt: `正文摘录 ${i + 1}`,
    char_count: 600 + i * 5,
    cover: null,
    covers: [],
  }));

  let loaderEl = null;
  let lastObserver = null;
  const worksHost = {
    _html: "",
    get innerHTML() { return this._html; },
    set innerHTML(val) {
      this._html = String(val || "");
      if (this._html.includes("data-output-works-loader")) {
        const hostListeners = new Map();
        loaderEl = {
          innerHTML: "",
          addEventListener(type, fn) { hostListeners.set(type, fn); },
          removeEventListener(type) { hostListeners.delete(type); },
          querySelector(sel) {
            if (sel === "[data-casl-sentinel]" && this.innerHTML.includes("data-casl-sentinel")) {
              return {dataset: {caslSentinel: ""}};
            }
            return null;
          },
          _listeners: hostListeners,
        };
      } else {
        loaderEl = null;
      }
    },
    textContent: "",
    querySelectorAll: () => [],
  };

  class FakeIO {
    constructor(cb, opts) {
      this.cb = cb;
      this.opts = opts;
      this.observed = [];
      this.disconnected = false;
      lastObserver = this;
    }
    observe(target) { this.observed.push(target); }
    disconnect() { this.disconnected = true; }
  }

  const listeners = new Map();
  const single = new Map([
    ["#outputAlbumWorkspace", {innerHTML: "", hidden: false}],
    ["#outputAlbumLightbox", {innerHTML: "", hidden: true}],
    ["#output-panel-creation", {hidden: false}],
    ["[data-output-works-list]", worksHost],
    ["[data-output-works-filters]", {innerHTML: "", hidden: true}],
    ["[data-output-works-total]", {textContent: "0"}],
    ["[data-output-works-search]", {value: "", focus() {}}],
    ['[data-output-native-action="works-search-clear"]', {hidden: true}],
    ["[data-output-preview-image]", {hidden: true, src: "", alt: "", removeAttribute() {}}],
    [".output-image-frame", {dataset: {}}],
    [".output-image-status span", {textContent: ""}],
    ["[data-output-native-selector]", {innerHTML: ""}],
    ["#outputNaiWorkspace", {innerHTML: ""}],
    ["#outputObservationWorkspace", {innerHTML: ""}],
  ]);
  const windowObj = {
    IntersectionObserver: FakeIO,
    matchMedia: () => ({matches: false}),
    addEventListener() {},
    removeEventListener() {},
    setTimeout,
    clearTimeout,
    CompanionConfirm: async () => true,
    CompanionProduct: {
      scopeKey: () => "role-auto",
      role: () => ({role_id: "role-auto", model_api: "model", image_material_api: "image-materials"}),
      roleTarget: () => ({target_id: "t-auto", scope_kind: "private"}),
      targets: () => [],
      relative: v => v,
      async request(method, endpoint) {
        if (endpoint === "works/library") return {works: worksData, authoring_status: null};
        if (endpoint === "model/image/output") return {settings: {backend: "auto", enabled: false, endpoints: [], comfyui: {}, sd_webui: {}, operation_routes: {generate: [], edit: []}}, nai: null, revision: "r1", host_registered: false};
        if (endpoint === "model/image/observability") return {images: {total: 0, items: []}, content: {available: true, works_count: worksData.length, candidate_count: 0}};
        if (endpoint === "model/image/review/providers") return {providers: []};
        if (endpoint === "image-materials/album") return {items: [], next_cursor: null};
        if (endpoint === "model/image/prompts") return {enabled: false, retention: 40, items: []};
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
    },
    dispatchEvent() {},
    document: {createElement: () => ({click() {}, remove() {}}), body: {appendChild() {}}},
  };
  const root = {
    isConnected: true,
    addEventListener(t, fn) { listeners.set(t, fn); },
    removeEventListener() {},
    contains: () => true,
    querySelector: sel => sel === "[data-output-works-loader]" ? loaderEl : (single.get(sel) || null),
    querySelectorAll: sel => sel === '[data-output-native-action="works-view"]' ? [] : (selectors.includes(sel) ? [{textContent: "", hidden: false, classList: {toggle() {}}}] : []),
  };
  const ctx = {
    window: windowObj,
    document: windowObj.document,
    IntersectionObserver: FakeIO,
    crypto: {randomUUID: () => "op-auto"},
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
    Array,
    Map,
    Set,
    Error,
    Number,
  };
  Object.defineProperty(windowObj, "localStorage", {configurable: true, get() { throw new Error("SecurityError"); }});
  Object.defineProperty(ctx, "localStorage", {configurable: true, get() { throw new Error("SecurityError"); }});
  Object.defineProperty(ctx, "sessionStorage", {configurable: true, get() { throw new Error("SecurityError"); }});

  vm.runInNewContext(autoScrollSource, ctx, {filename: "auto-scroll-loader.js"});
  vm.runInNewContext(source, ctx, {filename: "output-page.js"});
  const settle = async () => { for (let i = 0; i < 8; i++) await new Promise(resolve => setImmediate(resolve)); };

  windowObj.CompanionOutputPage.mount(root);
  await settle();

  // Loader host mounted with sentinel + manual fallback + 展开全部 button + toggle.
  assert.ok(loaderEl, "works loader host must be created");
  assert.match(loaderEl.innerHTML, /data-output-works-sentinel/);
  assert.match(loaderEl.innerHTML, /data-output-native-action="works-more"/);
  assert.match(loaderEl.innerHTML, /data-output-native-action="works-more-all"/);
  assert.match(loaderEl.innerHTML, /data-casl-toggle/);
  assert.equal((worksHost.innerHTML.match(/data-output-native-action="work-preview"/g) || []).length, 18);
  assert.ok(lastObserver && lastObserver.observed.length === 1, "IntersectionObserver must observe works sentinel");

  // Intersecting sentinel automatically advances 18 -> 36!
  lastObserver.cb([{isIntersecting: true}]);
  await settle();
  assert.equal((worksHost.innerHTML.match(/data-output-native-action="work-preview"/g) || []).length, 36);
  assert.match(loaderEl.innerHTML, /加载更多（\+4）/);

  // Switching away disconnects observer cleanly via hideWorks(), and unmount destroys cleanly.
  const obsBeforeHide = lastObserver;
  windowObj.CompanionOutputPage.hideWorks();
  assert.equal(obsBeforeHide.disconnected, true, "hideWorks() must disconnect IntersectionObserver on tab switch");

  // Re-entering creation tab re-attaches cleanly, then clicking 展开全部 loads all 40 and enters complete state.
  windowObj.CompanionOutputPage.showWorks();
  assert.equal(lastObserver.disconnected, false);
  listeners.get("click")?.({target: {closest: () => ({disabled: false, dataset: {outputNativeAction: "works-more-all"}})}});
  assert.equal((worksHost.innerHTML.match(/data-output-native-action="work-preview"/g) || []).length, 40);
  assert.match(loaderEl.innerHTML, /已加载全部 40 部/);

  const obsFinal = lastObserver;
  windowObj.CompanionOutputPage.unmount();
  assert.equal(obsFinal.disconnected, true);
});

test("Wave 2F polish contracts: P0-3 capabilities overview/CTA/upscaler paths, P1-1 paint/spotlight balance, P1-3 materials switch labels, P1-2 global shell PiP bottom clearance", () => {
  const outputCss = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/output-page.css"), "utf8");
  const outputJs = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/output-page.js"), "utf8");
  const shellCss = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/shell.css"), "utf8");

  // P0-3: .output-native-route-summary uses horizontal 2-column grid with compact right CTA and stacked copy gap
  assert.match(outputCss, /\.output-native-route-summary\{[^}]*grid-template-columns:minmax\(0,1fr\) auto;align-items:center;gap:var\(--sp-3\)/);
  assert.match(outputCss, /\.output-native-route-summary>div\{display:grid;gap:var\(--sp-1\);min-width:0\}/);
  assert.match(outputCss, /\.output-native-route-summary>\.button\{flex:none;justify-self:end;white-space:nowrap\}/);

  // P0-3: .output-backend-overview* editorial styling removes raw browser <dl>/<ul> defaults
  for (const selector of [
    ".output-backend-overview",
    ".output-backend-route-facts",
    ".output-backend-overview-list",
    ".output-backend-overview-item",
    ".output-backend-overview-copy",
    ".output-backend-overview-actions",
  ]) {
    assert.ok(outputCss.includes(selector), `missing CSS rule for ${selector}`);
  }
  assert.match(outputCss, /\.output-backend-overview-list\{[^}]*list-style:none/);
  assert.match(outputCss, /\.output-backend-route-facts\{[^}]*grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/);
  assert.match(outputCss, /\.output-backend-overview-copy\{display:grid;gap:var\(--sp-1\);min-width:0;flex:1 1 auto\}/);

  // P0-3: local upscaler path pair uses equal 2-column .output-local-paths instead of 4fr 1fr .output-endpoint-address
  assert.match(outputJs, /<div class="output-local-paths">\$\{field\("CLI 可执行文件绝对路径","postprocess\.executable"/);
  assert.doesNotMatch(outputJs, /<div class="output-endpoint-address">\$\{field\("CLI 可执行文件绝对路径"/);
  assert.match(outputCss, /\.output-local-paths\{display:grid;grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/);

  // P1-1: no content-visibility:auto on album/work cards; spotlight grid uses auto-fit + data-count="2" balanced 2-col
  assert.doesNotMatch(outputCss, /content-visibility\s*:\s*auto/, "content-visibility:auto must be removed from output cards");
  assert.match(outputCss, /\.output-work-spotlight-grid\{grid-template-columns:repeat\(auto-fit,minmax\(min\(320px,100%\),1fr\)\)\}/);
  assert.match(outputCss, /\.output-work-spotlight-grid\[data-count="2"\]:not\(\.is-list\)\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)\}/);
  assert.match(outputJs, /output-work-spotlight-grid\$\{worksViewMode==="list"\?" is-list":""\}" data-count="\$\{spotlightRows\.length\}"/);

  // P1-3: materials switch cards keep 2-col layout at 1280/1440 (4-col only >=78rem) and .wb-label keeps ⓘ inline (not flex-wrapped orphan)
  assert.match(outputCss, /@container output-materials \(min-width:78rem\)\{/);
  assert.match(outputCss, /\.output-page \.wb-policy \.wb-label\{display:block;/);
  assert.match(outputCss, /\.output-page \.wb-label \.wb-context\{display:inline-flex;align-items:center;vertical-align:middle;margin-left:var\(--sp-1\)\}/);

  // P1-2: global shell scroll-bottom clearance covers .shell-view / .shell-panel-body / #shellPanel with --shell-pip-avoid-h (>=128px + --sp-6) and lifted sticky-bar avoidance
  assert.match(shellCss, /#homeShell\[data-away="true"\] \.shell-view,\s*\r?\n#homeShell\[data-away="true"\] \.shell-panel-body \{[^}]*padding-bottom:\s*calc\(max\(var\(--shell-pip-avoid-h, 128px\), var\(--shell-pip-h, 128px\), 128px\) \+ var\(--sp-6\) \+ var\(--shell-pad\)\)/);
  assert.match(shellCss, /#homeShell\[data-away="true"\] #shellPanel \{[^}]*scroll-padding-bottom:\s*calc\(max\(var\(--shell-pip-avoid-h, 128px\)/);
  assert.match(shellCss, /--shell-dirty-bar-avoid-h, 72px\) \+ var\(--sp-6\) \+ var\(--shell-pad\)/);
});
