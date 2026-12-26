"use strict";

/* Regression tests for Class 2 UI diagnostics in pages/陪伴小屋/models-page.js:
   - Item 5: Laya status === "skipped" & layaHistoryMarkup translate raw snake_case
     reason codes to natural Chinese, and newly added Laya/local-probe error codes
     resolve cleanly.
   - Item 6: voiceTest() catch branch filters raw snake_case machine codes out of
     the diagnostic box and falls back to translated Chinese copy. */

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const workbenchSource = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/workbench-page.js"), "utf8");
const source = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/models-page.js"), "utf8");
const flush = async () => {
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
};
const TOKEN = "a".repeat(64);

function status() {
  const field = value => ({value, inherited_value: value, source: "default", inherited_source: "default", explicit: false});
  return {
    tasks: [{
      kind: "conversation.reply", lane: "foreground", capabilities: ["text"],
      edit_token: TOKEN, application_state: "applied",
      fields: {
        provider: {value: "primary", inherited_value: "primary", source: "window", inherited_source: "installation", explicit: false},
        fallback: field(""), prompt: field(""), max_output_tokens: field(4096), timeout_seconds: field(60),
        replacement_rules: field("[]"), fallback_on_refusal: field(false),
        refusal_terms: field(""), replacement_scope: field("all"),
      },
    }],
    providers: [{id: "primary", capabilities: ["text"], max_output_tokens: 8192}],
    host_state: "running",
  };
}

function layaStatusPayload(overrides = {}) {
  return {
    configuration_scope: "global",
    enabled: true,
    mode: "remote",
    request_format: "native",
    endpoint: "https://laya.example.test/v1/systemone",
    remote_model: "multilingual",
    default_model: "multilingual",
    api_key_set: true,
    proxy: "",
    proxy_set: false,
    timeout_seconds: 20,
    followup_confidence_threshold: 0,
    decision_fields: {action: true, relevance: true, engagement: true},
    package_installed: false,
    model_cache_ready: false,
    revision: "laya-r1",
    ...overrides,
  };
}

function harness() {
  const requests = [];
  const store = new Map();
  const window = {
    CompanionProduct: {
      hosted: () => true,
      role: () => ({model_api: "/astrbot_plugin_private_companion/model"}),
      identity: () => ({installation_id: "inst", operator_id: "operator"}),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(window.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      apiGet: (route, params, options) => new Promise((resolve, reject) => {
        requests.push({method: "GET", route, params, options, resolve, reject});
      }),
      apiPost: (route, values, options) => new Promise((resolve, reject) => {
        requests.push({method: "POST", route, values, options, resolve, reject});
      }),
    },
    sessionStorage: {
      getItem: key => (store.has(key) ? store.get(key) : null),
      setItem: (key, value) => store.set(key, value),
      removeItem: key => store.delete(key),
    },
    crypto: {randomUUID: () => "key-" + requests.length},
  };
  vm.runInNewContext(workbenchSource, {window, setTimeout, clearTimeout});
  vm.runInNewContext(source, {window, crypto: window.crypto, AbortController, setTimeout, clearTimeout});

  function root() {
    const handlers = {};
    return {
      isConnected: true,
      innerHTML: "",
      addEventListener(type, handler) { handlers[type] = handler; },
      removeEventListener(type) { delete handlers[type]; },
      querySelectorAll() { return []; },
      querySelector() { return null; },
      click(selector, dataset = {}) {
        const target = {
          dataset,
          closest: candidate => (candidate === selector ? {dataset} : null),
        };
        handlers.click?.({target, preventDefault() {}});
      },
    };
  }
  return {page: window.CompanionModelsPage, requests, root};
}

async function openLayaTab(h, node, events = []) {
  h.page.mount(node);
  h.requests[0].resolve(status());
  await flush();
  node.click("[data-model-tab]", {modelTab: "laya"});
  h.requests.find(r => r.method === "GET" && r.route === "model/laya").resolve(layaStatusPayload());
  h.requests.find(r => r.method === "GET" && r.route === "model/laya/logs").resolve({events});
  await flush();
}

test("Laya skipped result and history log translate raw snake_case codes into Chinese", async () => {
  const h = harness();
  const node = h.root();
  const now = new Date().toISOString();
  await openLayaTab(h, node, [
    {id: "e1", status: "failed", source: "probe", mode: "remote", elapsed_ms: 120, reason_code: "laya_auth_failed", reason: "判断服务鉴权失败（HTTP 401）。", observed_at: now},
    {id: "e2", status: "skipped", source: "probe", mode: "local", elapsed_ms: 0, reason_code: "laya_disabled", reason: "", observed_at: now},
    {id: "e3", status: "skipped", source: "probe", mode: "remote", elapsed_ms: 0, reason_code: "laya_circuit_open", reason: "", observed_at: now},
    {id: "e4", status: "skipped", source: "probe", mode: "local", elapsed_ms: 0, reason_code: "laya_gpu_unavailable", reason: "", observed_at: now},
    {id: "e5", status: "failed", source: "probe", mode: "astrbot", elapsed_ms: 42, reason_code: "laya_astrbot_provider_error", reason: "", observed_at: now},
    {id: "e6", status: "failed", source: "probe", mode: "remote", elapsed_ms: 55, reason_code: "laya_response_too_large", reason: "", observed_at: now},
  ]);

  // History log must show translated Chinese labels, never raw snake_case reason codes.
  assert.match(node.innerHTML, /判断服务鉴权失败，请核对 API Key 与服务端访问权限。/);
  assert.match(node.innerHTML, /Laya 当前未启用。/);
  assert.match(node.innerHTML, /Laya 端点熔断冷却中，本轮快速放行。/);
  assert.match(node.innerHTML, /当前 AstrBot Python 的 PyTorch 未启用 CUDA，本地 Laya 已跳过。/);
  assert.match(node.innerHTML, /AstrBot 判断提供商调用失败，请检查模型提供商配置与日志。/);
  assert.match(node.innerHTML, /Laya 响应体积超过上限，已拒绝解析。/);
  for (const rawCode of [
    "laya_auth_failed",
    "laya_disabled",
    "laya_circuit_open",
    "laya_gpu_unavailable",
    "laya_astrbot_provider_error",
    "laya_response_too_large",
  ]) {
    assert.doesNotMatch(node.innerHTML, new RegExp(rawCode), `history leaked raw code ${rawCode}`);
  }

  // Test skipped result returned by POST /laya/test -> translated Chinese in notice box.
  node.click("[data-laya-test]");
  const probe = h.requests.find(r => r.method === "POST" && r.route === "model/laya/test");
  probe.resolve({status: "skipped", reason: "laya_circuit_open"});
  await flush();
  h.requests.filter(r => r.method === "GET" && r.route === "model/laya").at(-1).resolve(layaStatusPayload());
  h.requests.filter(r => r.method === "GET" && r.route === "model/laya/logs").at(-1).resolve({events: []});
  await flush();

  assert.match(node.innerHTML, /本次未调用 Laya：Laya 端点熔断冷却中，本轮快速放行。/);
  assert.doesNotMatch(node.innerHTML, /本次未调用 Laya：laya_circuit_open/);

  // Test unknown snake_case skipped reason falls back to Chinese copy instead of raw code.
  node.click("[data-laya-test]");
  const probe2 = h.requests.filter(r => r.method === "POST" && r.route === "model/laya/test").at(-1);
  probe2.resolve({status: "skipped", reason: "explicit_event_rule"});
  await flush();
  h.requests.filter(r => r.method === "GET" && r.route === "model/laya").at(-1).resolve(layaStatusPayload());
  h.requests.filter(r => r.method === "GET" && r.route === "model/laya/logs").at(-1).resolve({events: []});
  await flush();

  assert.match(node.innerHTML, /本次未调用 Laya：程序规则已处理/);
  assert.doesNotMatch(node.innerHTML, /explicit_event_rule/);
  h.page.unmount();
});

test("voiceTest catch branch translates machine codes and never leaks snake_case into diagnostic box", async () => {
  const h = harness();
  const node = h.root();
  h.page.mount(node);
  h.requests[0].resolve(status());
  await flush();
  node.click("[data-model-tab]", {modelTab: "voice"});
  h.requests.find(r => r.route === "model/voice").resolve({
    languages: [{k: "zh", n: "中文", bind: ""}, {k: "ja", n: "日语", bind: "tts-err"}, {k: "en", n: "英语", bind: ""}],
    providers: [{id: "tts-err"}], timeout_seconds: 30, voice_enabled: true, edit_token: TOKEN,
  });
  await flush();

  // Case 1: rejected error envelope with code === message === model_request_invalid
  node.click("[data-ve-test]");
  h.requests.find(r => r.route === "model/voice/test").resolve({status: "error", message: "model_request_invalid", data: {code: "model_request_invalid"}});
  await flush();
  assert.match(node.innerHTML, /错误：请求未通过校验，请刷新后重试。/);
  assert.doesNotMatch(node.innerHTML, /错误：model_request_invalid/);

  // Case 2: rejected error envelope with model_voice_provider_unavailable
  node.click("[data-ve-test]");
  h.requests.filter(r => r.route === "model/voice/test").at(-1).reject(new Error("model_voice_provider_unavailable"));
  await flush();
  assert.match(node.innerHTML, /错误：语音服务尚未加载。/);
  assert.doesNotMatch(node.innerHTML, /错误：model_voice_provider_unavailable/);

  // Case 3: human/network error message is preserved verbatim
  node.click("[data-ve-test]");
  h.requests.filter(r => r.route === "model/voice/test").at(-1).reject(new Error("Upstream gateway disconnected"));
  await flush();
  assert.match(node.innerHTML, /错误：Upstream gateway disconnected/);
  h.page.unmount();
});

test("model_image_local_probe_failed resolves to Chinese copy in errors map", () => {
  assert.match(source, /model_image_local_probe_failed:\s*"本地生图后端探测未完成/);
});
