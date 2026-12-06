/* UI hardening tests: optional video_narration auto-skip, payload-too-large error copy, and manifest hash sync. */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const PAGE_DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

test("maintenance diagnostics gracefully skip optional video_narration for text-only setups and accept video relay", async () => {
  const maintJs = readPage("maintenance-page.js");
  const modelsJs = readPage("models-page.js");
  const setupJs = readPage("setup-guide.js");
  const productJs = readPage("product-page.js");
  const workbenchJs = readPage("workbench-page.js");

  assert.match(modelsJs, /可选任务：无视频模型时留空自动跳过，不影响日常聊天与测试/);
  assert.match(setupJs, /可选任务：无视频模型时留空自动跳过，不影响日常聊天与测试/);
  assert.match(setupJs, /supports_video_relay === true/);
  assert.match(productJs, /configuration_payload_too_large:/);
  assert.match(workbenchJs, /configuration_payload_too_large:/);
  const reqInvalidLine = productJs.split("\n").find(line => line.includes("configuration_request_invalid:"));
  assert.ok(reqInvalidLine && !reqInvalidLine.includes("24 KB"),
    "configuration_request_invalid must not falsely blame 24 KB avatar limit");

  const runMaintWithModels = async (modelStatus) => {
    const root = {
      innerHTML: "",
      isConnected: true,
      addEventListener() {},
      removeEventListener() {},
      querySelectorAll: () => [],
      querySelector: () => null,
    };
    const payload = {
      generated_at: "2026-12-06T10:00:00+08:00",
      summary: { tokens: 100, calls: 1, failures: 0 },
      daily: [], history: [], hourly: [], windows: {},
      totals: { tokens: 100, calls: 1, failures: 0 },
      providers: modelStatus.providers,
      recent: [],
      runtime: { identity_scope: { dashboard_operator: "verified", role_access: "verified", token_ledger: "current_role" } },
    };
    const bridge = {
      apiGet: async (route) => {
        if (String(route).includes("maintenance")) return { status: "ok", data: payload };
        return { status: "ok", data: modelStatus };
      },
      apiPost: async () => ({ status: "ok", data: {} }),
    };
    const sandbox = {
      window: {
        AstrBotPluginPage: bridge,
        CompanionProduct: {
          hosted: () => true,
          scopeKey: () => "scope-video-skip",
          roleLabel: () => "测试角色",
          role: () => ({ role_id: "r1", model_api: "/astrbot_plugin_private_companion/models" }),
          target: () => ({ id: "t1", scope_kind: "private" }),
          roleTarget: () => ({ id: "t1", scope_kind: "private", roles: [{ role_id: "r1", model_api: "/astrbot_plugin_private_companion/models" }] }),
          connection: () => ({ state: "connected" }),
          bridgeNow: () => bridge,
          bridgeFor: async () => bridge,
          request: async (_method, endpoint) => String(endpoint).includes("maintenance") ? payload : modelStatus,
          whenBridgeReady: async () => true,
        },
        lucide: { createIcons() {} },
        addEventListener() {},
        removeEventListener() {},
      },
      document: { documentElement: { dataset: {} }, hidden: false, addEventListener() {}, removeEventListener() {} },
      localStorage: { getItem: () => null, setItem() {} },
      sessionStorage: { getItem: () => null, setItem() {} },
      URLSearchParams, Date, Intl, Math, JSON, Object, Array, Map, Set, Number, String, Boolean, RegExp, Promise,
      setTimeout, clearTimeout, console,
    };
    sandbox.globalThis = sandbox;
    vm.runInNewContext(maintJs, sandbox);
    sandbox.window.CompanionMaintenancePage.mount(root, { activeView: "diagnostics" });
    await new Promise(resolve => setTimeout(resolve, 35));
    const html = root.innerHTML;
    sandbox.window.CompanionMaintenancePage.unmount();
    return html;
  };

  // Case 1: Plain-text-only setup -> graceful info skip, zero blocking capability error
  const textOnlyHtml = await runMaintWithModels({
    providers: [{ id: "deepseek-text", capabilities: ["text", "tools"], supports_video_relay: false, max_output_tokens: 8192 }],
    tasks: [{
      kind: "conversation.video_narration",
      capabilities: ["text", "video"],
      fields: { provider: { value: "deepseek-text" }, fallback: { value: "" }, max_output_tokens: { value: 1024, source: "default" } },
    }],
  });
  assert.doesNotMatch(textOnlyHtml, /原生视频转述路由能力不匹配/);
  assert.match(textOnlyHtml, /可选 · 自动跳过|原生视频转述已自动跳过/);

  // Case 2: OpenAI-compatible vision relay provider -> compatible, zero mismatch error
  const relayHtml = await runMaintWithModels({
    providers: [{ id: "openai-vision", capabilities: ["text", "image"], supports_video_relay: true, max_output_tokens: 8192 }],
    tasks: [{
      kind: "conversation.video_narration",
      capabilities: ["text", "video"],
      fields: { provider: { value: "openai-vision" }, fallback: { value: "" }, max_output_tokens: { value: 1024, source: "default" } },
    }],
  });
  assert.doesNotMatch(relayHtml, /原生视频转述路由能力不匹配/);
  assert.doesNotMatch(relayHtml, /能力或上限不匹配/);

  // Case 3: A capable video provider exists, yet a non-video primary is explicitly assigned -> still flags error
  const mismatchHtml = await runMaintWithModels({
    providers: [
      { id: "deepseek-text", capabilities: ["text"], supports_video_relay: false, max_output_tokens: 8192 },
      { id: "gemini-video", capabilities: ["text", "video"], supports_video_relay: false, max_output_tokens: 8192 },
    ],
    tasks: [{
      kind: "conversation.video_narration",
      capabilities: ["text", "video"],
      fields: { provider: { value: "deepseek-text" }, fallback: { value: "" }, max_output_tokens: { value: 1024, source: "default" } },
    }],
  });
  assert.match(mismatchHtml, /原生视频转述路由能力不匹配/);
});

test("index.html uses 12-hex content hashes matching page-build.json for all modified scripts", () => {
  const indexHtml = readPage("index.html");
  const buildJson = JSON.parse(readPage("page-build.json"));
  const files = buildJson.files || {};
  for (const script of ["maintenance-page.js", "models-page.js", "product-page.js",
                        "setup-guide.js", "workbench-page.js"]) {
    const sha256 = files[script];
    assert.ok(typeof sha256 === "string" && /^[0-9a-f]{64}$/.test(sha256),
      `missing sha256 in page-build.json for ${script}`);
    const expectedHash = sha256.slice(0, 12);
    assert.ok(indexHtml.includes(`${script}?v=${expectedHash}`),
      `index.html must reference ${script}?v=${expectedHash}`);
  }
});
