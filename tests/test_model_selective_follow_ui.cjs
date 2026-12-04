"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const flush = () => new Promise(resolve => setImmediate(resolve));
const unrefTimeout = (fn, ms) => { const t = setTimeout(fn, ms); t.unref?.(); return t; };
const TOKEN = "b".repeat(64);

/* ==================== 1. Host Management (账号与会话) ==================== */

function hostHarness(model, saveResult = null, status = null) {
  const source = fs.readFileSync(path.join(ROOT, "pages", "宿主管理", "app.js"), "utf8");
  const functions = source.slice(source.indexOf("  function modelProviderName"),
    source.indexOf("  function editorRow"));
  const nodes = new Map(), calls = {api: [], notices: [], reads: 0};
  const $ = id => {
    if (!nodes.has(id)) nodes.set(id, {id, innerHTML: "", value: "", textContent: "", disabled: false,
      dataset: {}, hidden: false});
    return nodes.get(id);
  };
  const sandbox = {
    __$: $,
    __escape: value => String(value ?? "").replace(/[&<>"']/g, ch =>
      ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch])),
    __notice: (message, kind) => calls.notices.push({message, kind}),
    __api: async (method, endpoint, body) => { calls.api.push({method, endpoint, body}); return saveResult; },
    __busy: value => { calls.busy = value; },
    __read: () => { calls.reads++; },
  };
  const preamble = `let busy = false, modelSaving = false, modelRestartRequired = false;
    let status = ${JSON.stringify(status)};
    let modelConfig = ${JSON.stringify(model)};
    const accountApi = "accounts";
    const $ = globalThis.__$;
    const escapeHTML = globalThis.__escape;
    function notice(message, kind) { globalThis.__notice(message, kind); }
    async function api(method, endpoint, body) { return globalThis.__api(method, endpoint, body); }
    function setLoading() {}
    function setBusy(value) { busy = value; globalThis.__busy(value); }
    async function readStatus() { globalThis.__read(); }
    function failureMessage(code) { return code; }
    function publicError(error) { return error?.message || String(error); }
    ${functions}
    globalThis.renderSharedModel = renderSharedModel;
    globalThis.saveSharedModel = saveSharedModel;`;
  vm.createContext(sandbox);
  vm.runInContext(preamble, sandbox);
  return {sandbox, nodes, calls};
}

test("host shared model panel allows switching from pinned provider back to follow-parent empty id", async () => {
  const pinned = {
    provider_id: "p1",
    configured_provider_id: "p1",
    fallback_provider_id: "p2",
    provider_source: "configured",
    providers: [
      {id: "p1", name: "Primary One"},
      {id: "p2", name: "Backup Two"},
    ],
  };
  const after = {...pinned, configured_provider_id: "", provider_source: "auto"};
  const h = hostHarness(pinned, {model: after, prepared: true});
  h.sandbox.renderSharedModel();

  const select = h.nodes.get("shared-model-provider");
  const save = h.nodes.get("save-shared-model");
  assert.match(select.innerHTML, /始终跟随上级（AstrBot 当前模型：p1）/);
  assert.equal(select.value, "p1");

  // Switch select to "" (follow parent)
  select.dataset.touched = "1";
  select.value = "";
  h.sandbox.renderSharedModel();
  assert.equal(select.value, "");
  assert.equal(save.disabled, false, "switching pinned -> follow-parent must enable save");
  assert.equal(save.textContent, "改回跟随上级");

  await h.sandbox.saveSharedModel();
  assert.equal(JSON.stringify(h.calls.api[0]), JSON.stringify({
    method: "POST",
    endpoint: "accounts/model-provider",
    body: {provider_id: ""},
  }));
  assert.equal(select.dataset.touched, undefined);
});

test("host shared model panel saves fallback change while remaining in follow-parent mode", async () => {
  const auto = {
    provider_id: "p1",
    configured_provider_id: "",
    fallback_provider_id: "",
    provider_source: "auto",
    providers: [
      {id: "p1", name: "Primary One"},
      {id: "p2", name: "Backup Two"},
    ],
  };
  const h = hostHarness(auto, {model: {...auto, fallback_provider_id: "p2"}, prepared: true});
  h.sandbox.renderSharedModel();

  const select = h.nodes.get("shared-model-provider");
  const fb = h.nodes.get("shared-model-fallback");
  const save = h.nodes.get("save-shared-model");
  assert.equal(select.value, "");
  assert.equal(save.disabled, true, "untouched auto follow-parent does not need redundant save");
  assert.doesNotMatch(fb.innerHTML, /value="p1"/, "fallback excludes effective auto primary");

  fb.dataset.touched = "1";
  fb.value = "p2";
  h.sandbox.renderSharedModel();
  assert.equal(save.disabled, false, "changing fallback in auto mode must enable save");

  await h.sandbox.saveSharedModel();
  assert.equal(JSON.stringify(h.calls.api[0]), JSON.stringify({
    method: "POST",
    endpoint: "accounts/model-provider",
    body: {provider_id: "", fallback_provider_id: "p2"},
  }));

  const html = fs.readFileSync(path.join(ROOT, "pages", "宿主管理", "workspace.html"), "utf8");
  assert.match(html, /模型与连接/);
});

/* ==================== 2. Setup Guide (开始使用 / 快速配置) ==================== */

function setupHarness(statusDoc, modelTasksDoc) {
  const source = fs.readFileSync(path.join(ROOT, "pages", "陪伴小屋", "setup-guide.js"), "utf8");
  const calls = [];
  const handlers = {};
  const rootNode = {
    isConnected: true,
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener(type) { delete handlers[type]; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
  const window = {
    CompanionProduct: {
      hosted: () => true,
      relative: route => String(route || "").replace(/^\/astrbot_plugin_private_companion\//, ""),
      role: () => ({role_id: "role-1", model_api: "/astrbot_plugin_private_companion/model"}),
      roleTarget: () => ({target_id: "t-1", scope_kind: "private"}),
      selection: () => ({target_id: "t-1", role_id: "role-1"}),
      request: async (method, route, body) => {
        calls.push({method, route, body});
        if (method === "GET" && route.endsWith("/status")) return structuredClone(statusDoc);
        if (method === "GET" && (route === "model" || route.endsWith("/model") || route.endsWith("/model/tasks"))) return structuredClone(modelTasksDoc);
        if (method === "POST" && (route === "accounts/model-provider" || route.endsWith("/model"))) {
          statusDoc.model.configured_provider_id = body.provider_id;
          statusDoc.model.provider_source = body.provider_id ? "configured" : "auto";
          if (body.provider_id) statusDoc.model.provider_id = body.provider_id;
          return {provider_id: body.provider_id, prepared: true, restart_required: false, status: structuredClone(statusDoc)};
        }
        if (method === "POST" && route.endsWith("/configure")) {
          const updated = structuredClone(modelTasksDoc.tasks.find(t => t.kind === body.kind));
          if (body.reset.includes("provider")) {
            updated.fields.provider.explicit = false;
            updated.fields.provider.value = updated.fields.provider.inherited_value;
          } else if (Object.hasOwn(body.changes, "provider")) {
            updated.fields.provider.explicit = true;
            updated.fields.provider.value = body.changes.provider;
          }
          return {replayed: false, task: updated};
        }
        return {ok: true};
      },
      refreshDirectory: async () => {},
      errorLabel: code => code,
    },
    crypto: {randomUUID: () => "op-" + calls.length},
    setTimeout,
    clearTimeout,
  };
  vm.runInNewContext(source, {window, crypto: window.crypto, setTimeout: unrefTimeout, clearTimeout, document: {}});
  return {
    guide: window.CompanionSetup,
    rootNode,
    calls,
    change(target) { handlers.change?.({target}); },
    click(action) {
      handlers.click?.({
        target: {closest: sel => (sel === "[data-setup-action]" ? {dataset: {setupAction: action}} : null)},
      });
    },
  };
}

test("setup guide offers follow-parent option on setup-provider and reset-to-inherit on 4 quick tasks", async () => {
  const statusDoc = {
    step: "complete",
    binding_confirmed: true,
    prepared: true,
    ready: true,
    completed: ["binding", "model"],
    skipped: [],
    binding: {bound: true, pending: false, persona_id: "default"},
    model: {
      provider_id: "p1",
      configured_provider_id: "p1",
      fallback_provider_id: "",
      provider_source: "configured",
      providers: [
        {id: "p1", name: "Primary", capabilities: ["text"]},
        {id: "p2", name: "Backup", capabilities: ["text"]},
      ],
    },
    host: {state: "running", accepting: true},
  };
  const mkTask = (kind, explicit) => ({
    kind,
    lane: "background",
    capabilities: ["text"],
    edit_token: TOKEN,
    fields: {
      provider: {value: explicit ? "p2" : "p1", inherited_value: "p1", source: explicit ? "role" : "default", inherited_source: "default", explicit},
      fallback: {value: "", inherited_value: "", source: "default", inherited_source: "default", explicit: false},
    },
  });
  const modelTasksDoc = {
    providers: [{id: "p1", name: "Primary", capabilities: ["text"]}, {id: "p2", name: "Backup", capabilities: ["text"]}],
    tasks: [
      mkTask("proactive.compose", true),
      mkTask("calendar.plan", false),
      mkTask("role.state.maintain", false),
      mkTask("role.self_review", false),
    ],
  };

  const h = setupHarness(statusDoc, modelTasksDoc);
  h.guide.mount(h.rootNode);
  await flush();
  await flush();
  h.guide.openQuickBlock("runtime");
  await flush();
  await flush();

  assert.match(h.rootNode.innerHTML, /始终跟随上级（AstrBot 当前模型：p1）/);
  assert.match(h.rootNode.innerHTML, /value="__inherit__"[^>]*>跟随陪伴通用模型/);

  // 1. Switch setup-provider to "" (follow parent) and save
  h.change({name: "setup-provider", value: ""});
  h.click("save-model");
  await flush();
  await flush();
  const modelSave = h.calls.find(c => c.method === "POST" && c.route.endsWith("/model"));
  assert.ok(modelSave, "saving follow-parent must POST model endpoint");
  assert.equal(modelSave.body.provider_id, "");

  // 2. Switch pinned quick-task proactive.compose back to "__inherit__" -> sends reset: ["provider"]
  h.change({dataset: {setupModelTask: "proactive.compose", setupModelField: "provider"}, value: "__inherit__"});
  h.click("save-task:proactive.compose");
  await flush();
  await flush();
  const taskSave = h.calls.find(c => c.method === "POST" && c.route.endsWith("/configure"));
  assert.ok(taskSave, "saving quick-task inherit must POST configure");
  assert.equal(taskSave.body.kind, "proactive.compose");
  assert.ok(taskSave.body.reset.includes("provider"), "must send reset: ['provider']");
  assert.equal(Object.hasOwn(taskSave.body.changes, "provider"), false, "must not send explicit provider in changes");
  h.guide.unmount();
});

/* ==================== 3. Models Page (陪伴小屋 → 模型与连接) ==================== */

function makeTask(kind, {
  provider = "p1",
  inheritedProvider = "p1",
  providerExplicit = false,
  fallback = "p2",
  inheritedFallback = "p2",
  fallbackExplicit = false,
  prompt = "",
  promptExplicit = false,
  timeout = 60,
  timeoutExplicit = false,
  maxTokens = 4096,
  maxTokensExplicit = false,
  rules = "[]",
  rulesExplicit = false,
  refusal = false,
  refusalExplicit = false,
  inheritedSource = "installation",
  capabilities = ["text"],
  lane = "background",
  executionPath = "",
} = {}) {
  return {
    kind,
    lane,
    capabilities,
    edit_token: TOKEN,
    application_state: "applied",
    ...(executionPath ? {execution_path: executionPath} : {}),
    fields: {
      provider: {value: provider, inherited_value: inheritedProvider, source: providerExplicit ? "role" : inheritedSource, inherited_source: inheritedSource, explicit: providerExplicit},
      fallback: {value: fallback, inherited_value: inheritedFallback, source: fallbackExplicit ? "role" : inheritedSource, inherited_source: inheritedSource, explicit: fallbackExplicit},
      prompt: {value: prompt, inherited_value: "", source: promptExplicit ? "role" : "default", inherited_source: "default", explicit: promptExplicit},
      max_output_tokens: {value: maxTokens, inherited_value: 4096, source: maxTokensExplicit ? "role" : "default", inherited_source: "default", explicit: maxTokensExplicit},
      timeout_seconds: {value: timeout, inherited_value: 60, source: timeoutExplicit ? "role" : "default", inherited_source: "default", explicit: timeoutExplicit},
      replacement_rules: {value: rules, inherited_value: "[]", source: rulesExplicit ? "role" : "default", inherited_source: "default", explicit: rulesExplicit},
      fallback_on_refusal: {value: refusal, inherited_value: false, source: refusalExplicit ? "role" : "default", inherited_source: "default", explicit: refusalExplicit},
      refusal_terms: {value: "很抱歉，我无法", inherited_value: "很抱歉，我无法", source: "default", inherited_source: "default", explicit: false},
      replacement_scope: {value: "all", inherited_value: "all", source: "default", inherited_source: "default", explicit: false},
    },
  };
}

function modelsHarness() {
  const workbench = fs.readFileSync(path.join(ROOT, "pages", "陪伴小屋", "workbench-page.js"), "utf8");
  const source = fs.readFileSync(path.join(ROOT, "pages", "陪伴小屋", "models-page.js"), "utf8");
  const requests = [];
  const store = new Map();
  const window = {
    CompanionProduct: {
      hosted: () => true,
      role: () => ({model_api: "/astrbot_plugin_private_companion/model"}),
      identity: () => ({installation_id: "inst", operator_id: "op"}),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(window.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      apiGet: (route, params, options) => new Promise((resolve, reject) =>
        requests.push({method: "GET", route, params, options, resolve, reject})),
      apiPost: (route, values, options) => new Promise((resolve, reject) =>
        requests.push({method: "POST", route, values, options, resolve, reject})),
    },
    sessionStorage: {
      getItem: k => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, v),
      removeItem: k => store.delete(k),
    },
    crypto: {randomUUID: () => "uuid-" + requests.length},
  };
  vm.runInNewContext(workbench, {window, setTimeout: unrefTimeout, clearTimeout});
  vm.runInNewContext(source, {window, crypto: window.crypto, AbortController, setTimeout: unrefTimeout, clearTimeout});
  function createRoot() {
    const handlers = {};
    return {
      isConnected: true,
      innerHTML: "",
      addEventListener(type, fn) { handlers[type] = fn; },
      removeEventListener(type) { delete handlers[type]; },
      querySelector() { return null; },
      querySelectorAll() { return []; },
      fire(type, selector, dataset) {
        handlers[type]({
          type,
          target: {
            dataset: dataset || {},
            value: dataset?.value,
            checked: dataset?.checked,
            matches: candidate => candidate === selector,
            closest: candidate => (candidate === selector ? {dataset} : null),
          },
        });
      },
      click(selector, dataset) { this.fire("click", selector, dataset); },
      change(selector, dataset) { this.fire("change", selector, dataset); },
    };
  }
  return {page: window.CompanionModelsPage, requests, createRoot};
}

function richStatus() {
  const customRules = JSON.stringify([{id: "r1", enabled: true, provider_id: "p2", keywords: ["写诗"]}]);
  return {
    host_state: "running",
    global_defaults: {
      provider_id: "",
      fallback_provider_id: "p2",
      effective_provider_id: "p1",
      effective_fallback_provider_id: "p2",
      editable: true,
    },
    providers: [
      {id: "p1", capabilities: ["text"], max_output_tokens: 8192},
      {id: "p2", capabilities: ["text"], max_output_tokens: 8192},
      {id: "p3", capabilities: ["text"], max_output_tokens: 4096},
    ],
    tasks: [
      makeTask("conversation.reply", {executionPath: "astrbot_core", lane: "foreground"}),
      makeTask("memory.reflect", {
        provider: "p3", providerExplicit: true,
        fallback: "p2", fallbackExplicit: true,
        prompt: "保持温和克制的总结语气", promptExplicit: true,
        timeout: 120, timeoutExplicit: true,
        maxTokens: 3000, maxTokensExplicit: true,
        rules: customRules, rulesExplicit: true,
        refusal: true, refusalExplicit: true,
      }),
      makeTask("calendar.plan", {provider: "p1", providerExplicit: false, fallback: "p2", fallbackExplicit: false}),
      makeTask("role.state.maintain", {provider: "p3", providerExplicit: true, fallback: "p2", fallbackExplicit: false}),
    ],
  };
}

test("taskRow inline follow-parent button restores ONLY provider/fallback and preserves custom prompt, timeout, max_output_tokens, rules and refusal", async () => {
  const h = modelsHarness(), node = h.createRoot();
  h.page.mount(node);
  try {
    h.requests[0].resolve(richStatus());
    await flush();

    // Verify live follow stats in globalDefaultsCard (calendar.plan follows; memory.reflect & role.state.maintain pinned)
    assert.match(node.innerHTML, /已跟随通用模型 <b>1 \/ 3<\/b> 项 · 单独固定 <b>2<\/b> 项/);
    assert.match(node.innerHTML, /data-route-follow-badge="follow">跟随上级/);
    assert.match(node.innerHTML, /data-route-follow-badge="pinned">固定路由/);
    assert.match(node.innerHTML, /data-model-route-follow="memory\.reflect"/);

    // Click inline ↺ 跟随上级 on memory.reflect
    node.click("[data-model-route-follow]", {modelRouteFollow: "memory.reflect"});
    assert.match(node.innerHTML, /保留自定义提示词与参数/);

    // Save all -> inspect exact POST payload for memory.reflect
    node.click("[data-model-action]", {modelAction: "save-all"});
    const post = h.requests.find(r => r.method === "POST" && r.route === "model/configure");
    assert.ok(post, "save-all must POST model/configure");
    assert.equal(post.values.kind, "memory.reflect");
    assert.equal(JSON.stringify([...post.values.reset].sort()), JSON.stringify(["fallback", "provider"]));
    assert.equal(JSON.stringify(post.values.changes), "{}");
    // Custom prompt, timeout, max_output_tokens, rules, refusal must NOT be in reset!
    for (const preserved of ["prompt", "timeout_seconds", "max_output_tokens", "replacement_rules", "fallback_on_refusal"]) {
      assert.equal(post.values.reset.includes(preserved), false, `${preserved} must never be wiped by route follow restore`);
    }
    post.resolve({replayed: false, task: makeTask("memory.reflect", {provider: "p1", fallback: "p2", prompt: "保持温和克制的总结语气", promptExplicit: true})});
    await flush();
  } finally {
    h.page.unmount();
  }
});

test("selective follow-parent checklist matrix supports group select-all and apply-and-save without wiping custom fields", async () => {
  const h = modelsHarness(), node = h.createRoot();
  h.page.mount(node);
  try {
    h.requests[0].resolve(richStatus());
    await flush();

    // Open collapsible follow matrix
    node.click("[data-follow-matrix-toggle]");
    assert.match(node.innerHTML, /选择哪些任务默认跟随「陪伴通用模型」/);
    assert.match(node.innerHTML, /data-follow-group-all="主动与整理"/);
    assert.match(node.innerHTML, /data-follow-task="memory\.reflect"/);

    // Check memory.reflect (pinned -> follow) AND uncheck calendar.plan (follow -> pin)
    node.change("[data-follow-task]", {followTask: "memory.reflect", checked: true});
    node.change("[data-follow-task]", {followTask: "calendar.plan", checked: false});
    assert.match(node.innerHTML, /待调整 2 项/);

    // Click 应用并保存 -> saves memory.reflect (reset provider/fallback) AND calendar.plan (pin provider="p1")
    node.click("[data-follow-matrix-apply]");
    await flush();
    const firstPost = h.requests.find(r => r.method === "POST" && r.route === "model/configure");
    assert.ok(firstPost);
    assert.equal(firstPost.values.kind, "memory.reflect");
    assert.equal(JSON.stringify([...firstPost.values.reset].sort()), JSON.stringify(["fallback", "provider"]));
    firstPost.resolve({replayed: false, task: makeTask("memory.reflect", {provider: "p1", fallback: "p2", prompt: "保持温和克制的总结语气", promptExplicit: true})});
    await flush();

    const secondPost = h.requests.filter(r => r.method === "POST" && r.route === "model/configure")[1];
    assert.ok(secondPost, "second task (calendar.plan pin) must be saved in sequence");
    assert.equal(secondPost.values.kind, "calendar.plan");
    assert.equal(JSON.stringify(secondPost.values.changes), JSON.stringify({provider: "p1"}));
    assert.equal(JSON.stringify(secondPost.values.reset), "[]");
    secondPost.resolve({replayed: false, task: makeTask("calendar.plan", {provider: "p1", providerExplicit: true, fallback: "p2"})});
    await flush();

    // Matrix auto-closes on clean save!
    assert.doesNotMatch(node.innerHTML, /data-follow-matrix-apply/);
  } finally {
    h.page.unmount();
  }
});

test("batch selection dock supports __inherit__ on primary assign and safe inherit-route alongside full inherit", async () => {
  const h = modelsHarness(), node = h.createRoot();
  h.page.mount(node);
  try {
    h.requests[0].resolve(richStatus());
    await flush();

    // Pick memory.reflect and role.state.maintain
    node.click("[data-model-pick]", {modelPick: "memory.reflect"});
    node.click("[data-model-pick]", {modelPick: "role.state.maintain"});

    assert.match(node.innerHTML, /<option value="__inherit__">始终跟随上级（陪伴通用模型）<\/option>/);
    assert.match(node.innerHTML, /data-model-action="inherit-route"[^>]*>主备跟随上级/);
    assert.match(node.innerHTML, /data-model-action="inherit"[^>]*>全部恢复继承/);

    // Batch assign primary to "__inherit__" -> only resets provider, NOT fallback or prompt!
    node.change("[data-model-assign]", {value: "__inherit__"});
    node.click("[data-model-action]", {modelAction: "save-all"});
    const post = h.requests.find(r => r.method === "POST" && r.route === "model/configure");
    assert.ok(post);
    assert.equal(post.values.kind, "memory.reflect");
    assert.equal(JSON.stringify(post.values.reset), JSON.stringify(["provider"]), "batch primary __inherit__ must only reset provider");
    assert.equal(JSON.stringify(post.values.changes), "{}");
    post.resolve({replayed: false, task: makeTask("memory.reflect", {provider: "p1", fallback: "p2", fallbackExplicit: true, prompt: "保持温和克制的总结语气", promptExplicit: true})});
    await flush();
    const secondPost = h.requests.filter(r => r.method === "POST" && r.route === "model/configure")[1];
    if (secondPost) {
      secondPost.resolve({replayed: false, task: makeTask("role.state.maintain", {provider: "p1", fallback: "p2"})});
      await flush();
    }
  } finally {
    h.page.unmount();
  }
});

test("one-click global follow-all button safely resets only provider/fallback on all pinned tasks", async () => {
  const h = modelsHarness(), node = h.createRoot();
  h.page.mount(node);
  try {
    h.requests[0].resolve(richStatus());
    await flush();

    node.click("[data-global-follow-all]");
    assert.match(node.innerHTML, /已将 2 项任务的主\/备模型改回跟随上级（保留自定义提示词与参数）/);
    assert.match(node.innerHTML, /已跟随通用模型 <b>3 \/ 3<\/b> 项 · 单独固定 <b>0<\/b> 项/);
  } finally {
    h.page.unmount();
  }
});

test("restoreRouteInherit respects unfollowableParent and re-fits explicit max_output_tokens", async () => {
  const h = modelsHarness(), node = h.createRoot();
  const data = {
    host_state: "running",
    global_defaults: {provider_id: "p_small", fallback_provider_id: "", effective_provider_id: "p_small", effective_fallback_provider_id: "", editable: true},
    providers: [
      {id: "p_small", capabilities: ["text"], max_output_tokens: 2048},
      {id: "p_big", capabilities: ["text"], max_output_tokens: 8192},
    ],
    tasks: [
      makeTask("memory.reflect", {
        provider: "p_big", providerExplicit: true,
        inheritedProvider: "", inheritedSource: "role",
        fallback: "", fallbackExplicit: false,
      }),
      makeTask("calendar.plan", {
        provider: "p_big", providerExplicit: true,
        inheritedProvider: "p_small", inheritedSource: "installation",
        fallback: "", fallbackExplicit: false,
        maxTokens: 6000, maxTokensExplicit: true,
        prompt: "自定义日程提示词", promptExplicit: true,
      }),
    ],
  };
  h.page.mount(node);
  try {
    h.requests[0].resolve(data);
    await flush();

    // Pick both and click batch 主备跟随上级 (inherit-route)
    node.click("[data-model-pick]", {modelPick: "memory.reflect"});
    node.click("[data-model-pick]", {modelPick: "calendar.plan"});
    node.click("[data-model-action]", {modelAction: "inherit-route"});

    // memory.reflect must be skipped due to blank role parent; calendar.plan resets provider AND re-fits max_output_tokens to 2048 while preserving prompt!
    assert.match(node.innerHTML, /1 项已跳过：事实整理（上级主模型为空）/);
    assert.match(node.innerHTML, /日程规划 的输出上限已调整为 2048/);

    node.click("[data-model-action]", {modelAction: "save-all"});
    const post = h.requests.find(r => r.method === "POST" && r.route === "model/configure");
    assert.ok(post);
    assert.equal(post.values.kind, "calendar.plan");
    assert.equal(JSON.stringify(post.values.reset), JSON.stringify(["provider"]));
    assert.equal(JSON.stringify(post.values.changes), JSON.stringify({max_output_tokens: 2048}));
    assert.equal(post.values.reset.includes("prompt"), false, "custom prompt must stay untouched");
    post.resolve({replayed: false, task: makeTask("calendar.plan", {provider: "p_small", inheritedProvider: "p_small", maxTokens: 2048, maxTokensExplicit: true, prompt: "自定义日程提示词", promptExplicit: true})});
    await flush();
  } finally {
    h.page.unmount();
  }
});

test("follow checklist matrix per-group select-all toggles every followable task in that category", async () => {
  const h = modelsHarness(), node = h.createRoot();
  h.page.mount(node);
  try {
    h.requests[0].resolve(richStatus());
    await flush();

    node.click("[data-follow-matrix-toggle]");
    // Group "生活与成长" has calendar.plan (following) and role.state.maintain (pinned)
    node.change("[data-follow-group-all]", {followGroupAll: "生活与成长", checked: true});
    assert.match(node.innerHTML, /待调整 1 项（1 项改为跟随上级）/);
    node.change("[data-follow-group-all]", {followGroupAll: "生活与成长", checked: false});
    assert.match(node.innerHTML, /待调整 1 项（1 项保持单独固定）/);
  } finally {
    h.page.unmount();
  }
});
