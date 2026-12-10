"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const pageRoot = path.join(__dirname, "..", "pages", "陪伴小屋");
const read = name => fs.readFileSync(path.join(pageRoot, name), "utf8");
const { cookiePreferences } = require("./fixtures/browser_preferences_server.cjs");

const TOKEN = "a".repeat(64);
const PREFIX = "/astrbot_plugin_private_companion/";

function buildMockBackend() {
  const calls = [];
  const posts = [];
  const base = `${PREFIX}host/targets/private-a/roles/shared-role/`;
  const target = {
    target_id: "private-a",
    bot_id: "bot-a",
    account_id: "10001",
    account_name: "测试账号",
    platform_id: "qq_official",
    scope_kind: "private",
    display_name: "测试用户",
    participant_id: "user-a",
    roles: [{
      role_id: "shared-role",
      role_name: "测试角色",
      persona_ids: ["测试角色"],
      ...Object.fromEntries(["life", "state", "growth", "memory", "relationships", "reply", "model", "config"].map(name => [name + "_api", base + name])),
    }],
  };
  const field = (value, extra = {}) => ({
    value,
    inherited_value: value,
    source: "role",
    inherited_source: "installation",
    explicit: false,
    ...extra,
  });
  let globalDefaults = {
    provider_id: "alpha/gpt-5",
    effective_provider_id: "alpha/gpt-5",
    fallback_provider_id: "beta/claude-4",
    fallback_provider_ids: ["beta/claude-4"],
    effective_fallback_provider_id: "beta/claude-4",
    effective_fallback_provider_ids: ["beta/claude-4"],
    editable: true,
  };
  const providers = [
    { id: "alpha/gpt-5", model: "gpt-5", source: "alpha", capabilities: ["text", "image"], max_output_tokens: 16384 },
    { id: "beta/claude-4", model: "claude-sonnet-4", source: "beta", capabilities: ["text", "image"], max_output_tokens: 8192 },
    { id: "gamma/deepseek-chat", model: "deepseek-chat", source: "gamma", capabilities: ["text"], max_output_tokens: 8192 },
    { id: "delta/gemini-2.5-pro", model: "gemini-2.5-pro", source: "delta", capabilities: ["text", "image"], max_output_tokens: 32768 },
    { id: "embed/bge-m3", model: "bge-m3", source: "embed", capabilities: ["embedding"], max_output_tokens: 2048 },
    { id: "rerank/bge-v2", model: "bge-reranker-v2", source: "rerank", capabilities: ["rerank"], max_output_tokens: 2048 },
  ];
  const makeTask = (kind, extra = {}) => ({
    kind,
    lane: kind === "conversation.reply" ? "foreground" : "background",
    capabilities: ["text"],
    default_prompt: "",
    prompt_version: "v1",
    prompt_layers: [],
    prompt_sections: [],
    edit_token: TOKEN,
    application_state: "applied",
    apply_mode: "next_task",
    revision: 1,
    active_rule: null,
    configuration_layer: "role",
    fields: {
      provider: field("alpha/gpt-5"),
      fallback: field("beta/claude-4"),
      timeout_seconds: field(60),
      max_output_tokens: field(4096),
      prompt: field(""),
      replacement_rules: field("[]"),
      replacement_scope: field("all"),
      fallback_on_refusal: field(false),
      refusal_terms: field("很抱歉，我无法"),
    },
    ...extra,
  });
  let tasks = [
    makeTask("conversation.reply", { execution_path: "astrbot_core" }),
    makeTask("memory.reflect"),
    makeTask("proactive.plan"),
  ];
  let voiceData = {
    edit_token: TOKEN,
    voice_enabled: true,
    timeout_seconds: 30,
    languages: [
      { k: "ja", n: "日语", label: "日语", bind: "tts-ja" },
      { k: "zh", n: "中文", label: "中文", bind: "" },
    ],
    channels: [],
    providers: [{ id: "tts-ja", model: "fish", voice: "v1" }],
  };
  let imageData = {
    edit_token: TOKEN,
    actions: [
      { action: "image.generate", label: "文生图", available: true },
      { action: "image.edit", label: "参考图改图", available: false },
      { action: "image.mask_edit", label: "蒙版局部改图", available: false },
    ],
    enabled: { "image.generate": true, "image.edit": false, "image.mask_edit": false },
    available: { "image.generate": true, "image.edit": false, "image.mask_edit": false },
    diagnostics: {},
  };
  let imageConfig = {
    revision: "img-rev-1",
    settings: {
      enabled: true,
      backend: "online",
      endpoints: [{
        id: "ep-1",
        name: "默认在线生图",
        platform: "openai_images",
        base_url: "https://example.invalid/v1",
        model: "gpt-image-1",
        api_key: "",
        has_api_key: true,
        timeout_seconds: 60,
        width: 1024,
        height: 1024,
        enabled: true,
      }],
      operation_routes: { generate: ["online:ep-1"], edit: [], mask_edit: [] },
      comfyui: { enabled: false, base_url: "", idle_unload_seconds: 0 },
      sd_webui: { enabled: false, base_url: "" },
      network: { download_proxy: "", use_environment_proxy: false },
    },
  };
  let layaData = {
    revision: 1,
    enabled: true,
    mode: "remote",
    astrbot_provider_id: "",
    request_format: "native",
    remote_model: "laya-v1",
    endpoint: "https://example.invalid/laya",
    local_model_path: "",
    proxy: "",
    timeout_seconds: 20,
    followup_confidence_threshold: 45,
    turn_intent_bundle_enabled: false,
    decision_fields: { turn_state: true, action: true, reply_intent: true, reply_style: true, reply_form: true, segment_mode: true, tool_need: true },
    available_astrbot_providers: [],
  };
  let pricingData = {
    version: 2,
    revision: "rev-1",
    display_currency: "CNY",
    use_builtin_presets: true,
    pricing_timezone: "Asia/Shanghai",
    available_timezones: ["Asia/Shanghai", "UTC"],
    exchange_rate: { mode: "manual", effective_usd_cny: 7.2, manual_usd_cny: 7.2, cached_usd_cny: 7.2, fallback_usd_cny: 7.2, source: "manual", effective_source: "manual", stale: false, ttl_hours: 12 },
    price_sync: { auto_daily: true, last_auto_sync_at: "" },
    provider_tariffs: {},
    pricing_rules: {},
    pricing_schedules: {},
    pricing_multipliers: {},
    price_selections: {},
    presets: [],
    sources: [{
      source_id: "newapi:relay-main",
      label: "Relay Main",
      kind: "newapi",
      url: "https://example.invalid/api/pricing",
      enabled: true,
      currency: "USD",
      currency_override: "auto",
      status: "ok",
      model_count: 2,
      provider_id: "alpha/gpt-5",
      site_meta: { group_ratio: { default: 1, vip: 0.8 } },
    }],
    clusters: [{
      cluster_id: "relay-main",
      name: "Relay Main",
      provider_source_id: "relay-main",
      multiplier: 1,
      has_custom_multiplier: false,
      has_bound: true,
      active_count: 1,
      provider_count: 1,
      cluster_total_tokens: 1000,
      providers: [{
        id: "alpha/gpt-5",
        model: "gpt-5",
        candidates: ["gpt-5"],
        configured: true,
        enabled: true,
        loaded: true,
        bound: true,
        cluster_id: "relay-main",
        supplier_name: "Relay Main",
        has_api_base: true,
        newapi_source_id: "newapi:relay-main",
        total_tokens: 1000,
        calls: 10,
        requests: 10,
        effective_source: "catalog_auto",
        effective_mode: "per_token",
        effective_rule: { mode: "per_token", currency: "USD", input: 1.5, output: 6 },
      }],
    }],
    deleted_providers: [],
    unpriced_providers: [],
  };

  function rpc(method, endpoint, params = {}) {
    params ||= {};
    calls.push({ method, endpoint, params });
    if (method === "POST") posts.push({ endpoint, params });

    if (endpoint === "host/performance") return { enabled: false, mode: "standard" };
    if (endpoint === "page/display-preferences") return { preferences: { theme: "courtyard", motion: "full" } };
    if (endpoint === "page/targets") return { installation_id: "inst-e2e", operator_id: "dashboard:e2e", operator_name: "测试管理员", targets: [target] };
    if (endpoint === "integration/manifest") return { product: { version: "test" }, host: { enabled: true }, core: [], extensions: [], providers: [], summary: {} };
    if (endpoint === "page/ownership") return { owner: "self", reason: "owner_module_absent" };
    if (endpoint === "host/status") return { enabled: true, state: "running", mode: "multi", targets: [target] };
    if (endpoint === "accounts") return { accounts: [], personas: [], groups: [], sessions: [target], discovered: { targets: [target] } };

    if (endpoint.endsWith("/model/defaults") && method === "POST") {
      const fbIds = Array.isArray(params.fallback_provider_ids)
        ? params.fallback_provider_ids
        : (params.fallback_provider_id ? [params.fallback_provider_id] : []);
      globalDefaults = {
        ...globalDefaults,
        provider_id: params.provider_id || "",
        effective_provider_id: params.provider_id || "alpha/gpt-5",
        fallback_provider_id: fbIds.join("\n"),
        fallback_provider_ids: fbIds,
        effective_fallback_provider_id: fbIds.join("\n"),
        effective_fallback_provider_ids: fbIds,
      };
      return { saved: true, restart_required: false, global_defaults: globalDefaults };
    }
    if (endpoint.endsWith("/model/configure") && method === "POST") {
      const targetTask = tasks.find(t => t.kind === params.task_kind) || tasks[1];
      if (params.changes) {
        for (const [k, v] of Object.entries(params.changes)) {
          if (targetTask.fields[k]) targetTask.fields[k] = { ...targetTask.fields[k], value: v, explicit: true };
        }
      }
      return { replayed: false, task: targetTask };
    }
    if (endpoint.endsWith("/model")) {
      return {
        configuration_layer: params.layer || "role",
        host_state: "running",
        providers,
        global_defaults: globalDefaults,
        tasks,
      };
    }
    if (endpoint.endsWith("/model/voice/save") && method === "POST") {
      voiceData = { ...voiceData, timeout_seconds: params.changes?.voice_timeout_seconds ?? voiceData.timeout_seconds };
      return voiceData;
    }
    if (endpoint.endsWith("/model/voice")) return voiceData;
    if (endpoint.endsWith("/model/image/output/save") && method === "POST") {
      imageConfig = { ...imageConfig, revision: "img-rev-" + (posts.length + 1), settings: params.changes || imageConfig.settings };
      return imageConfig;
    }
    if (endpoint.endsWith("/model/image/output")) return imageConfig;
    if (endpoint.endsWith("/model/image-schema")) return { image_provider_group: null };
    if (endpoint.endsWith("/model/image")) return imageData;
    if (endpoint.endsWith("/model/laya/save") && method === "POST") {
      layaData = { ...layaData, revision: layaData.revision + 1, ...(params.changes || {}) };
      return layaData;
    }
    if (endpoint.endsWith("/model/laya/logs")) return { items: [] };
    if (endpoint.endsWith("/model/laya")) return layaData;
    if (endpoint.endsWith("/model/pricing/sources/currency") && method === "POST") {
      pricingData = {
        ...pricingData,
        revision: "rev-cur-" + posts.length,
        sources: pricingData.sources.map(s => s.source_id === params.source_id ? { ...s, currency: params.currency_override === "CNY" ? "CNY" : "USD", currency_override: params.currency_override } : s),
      };
      return pricingData;
    }
    if (endpoint.endsWith("/model/pricing") && method === "POST") {
      pricingData = {
        ...pricingData,
        revision: "rev-save-" + posts.length,
        exchange_rate: {
          ...pricingData.exchange_rate,
          mode: params.changes?.exchange_rate_mode ?? pricingData.exchange_rate.mode,
          manual_usd_cny: params.changes?.manual_usd_cny ?? pricingData.exchange_rate.manual_usd_cny,
          effective_usd_cny: params.changes?.manual_usd_cny ?? pricingData.exchange_rate.effective_usd_cny,
        },
      };
      return pricingData;
    }
    if (endpoint.endsWith("/model/pricing")) return pricingData;
    if (endpoint.endsWith("/model/search")) return { revision: 1, deepseek_provider_id: "", source_priority: "auto", providers: [] };
    if (endpoint.endsWith("/config")) return { sections: {} };
    return { items: [], events: [], candidates: [], signals: [], next_cursor: null, settings: {}, revision: 1 };
  }

  return { calls, posts, rpc };
}

function intersectionArea(a, b) {
  if (!a || !b) return 0;
  const xOverlap = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
  const yOverlap = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
  return xOverlap * yOverlap;
}

test("模型与连接备选弹窗、Portal 避让与跨页签交互稳定性真实浏览器全链路验收", { skip: chromium ? false : "未安装 playwright" }, async t => {
  const backend = buildMockBackend();
  const server = http.createServer(async (request, response) => {
    const pathname = decodeURIComponent(new URL(request.url, "http://test").pathname);
    if (pathname === "/rpc") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const { method, endpoint, params } = JSON.parse(raw);
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify(endpoint === "page/browser-preferences"
        ? cookiePreferences(request, response, method, params)
        : backend.rpc(method, endpoint, params)));
      return;
    }
    const file = pathname === "/" ? "index.html" : pathname.slice(1);
    const types = {
      ".js": "application/javascript",
      ".css": "text/css",
      ".html": "text/html",
      ".webp": "image/webp",
      ".json": "application/json",
      ".svg": "image/svg+xml",
    };
    try {
      const content = fs.readFileSync(path.join(pageRoot, file));
      response.setHeader("Content-Type", types[path.extname(file)] || "application/octet-stream");
      response.end(content);
    } catch (_) {
      response.writeHead(404);
      response.end();
    }
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));

  const launchOpts = { headless: true, args: ["--disable-dev-shm-usage"] };
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE) {
    launchOpts.executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;
  }
  const browser = await chromium.launch(launchOpts);
  t.after(async () => {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  });

  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);

  const pageErrors = [];
  const consoleErrors = [];
  page.on("pageerror", err => pageErrors.push(err.stack || err.message));
  page.on("console", msg => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  await page.addInitScript(() => {
    const request = (method, endpoint, params) => fetch("/rpc", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ method, endpoint, params }),
    }).then(r => r.json());
    window.AstrBotPluginPage = {
      ready: async () => ({ pluginName: "astrbot_plugin_private_companion", pageName: "陪伴小屋" }),
      apiGet: (endpoint, params) => request("GET", endpoint, params),
      apiPost: (endpoint, params) => request("POST", endpoint, params),
      onContext: () => () => {},
    };
  });

  const url = `http://127.0.0.1:${server.address().port}/`;
  await page.goto(url + "#manage/models");
  await page.locator('[data-fb-pop-open="global"]').first().waitFor({ state: "visible" });
  await page.evaluate(() => {
    document.documentElement.dataset.themeReady = "1";
    document.documentElement.dataset.roomReady = "1";
  });

  const waitFrames = () => page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));

  await t.test("全局备选「点击管理」「+ 添加备选」「<label>」一击即开且原地 Patch 无闪烁", async () => {
    const trigger = page.locator('.model-fb-trigger[data-fb-pop-open="global"]');
    await trigger.click();
    await waitFrames();

    const pop = page.locator('.model-fb-portal [data-fb-popover="global"]');
    assert.equal(await pop.isVisible(), true, "点击管理后弹窗必须稳定保持可见");
    const box = await pop.boundingBox();
    assert.ok(box && box.height >= 160, `弹窗高度应正常渲染: ${JSON.stringify(box)}`);
    assert.equal(await page.evaluate(() => document.activeElement?.matches("[data-fb-pop-search]")), true, "打开后应聚焦搜索框");

    // Verify primary model is marked and disabled
    const primaryOpt = pop.locator('[data-fb-pop-toggle="alpha/gpt-5"]');
    assert.equal(await primaryOpt.isDisabled(), true, "当前主模型必须禁选避重");
    assert.match(await primaryOpt.textContent(), /主模型/);

    // Capture DOM node identities to prove Patch-in-Place (zero rebuild, zero animation replay)
    await page.evaluate(() => {
      window.__popNode = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
      window.__searchNode = document.querySelector('.model-fb-portal [data-fb-pop-search]');
    });

    // Type query and edit in middle -> same DOM input node & preserved focus
    const search = pop.locator("[data-fb-pop-search]");
    await search.fill("gemini");
    assert.equal(await pop.locator('[data-fb-pop-toggle="delta/gemini-2.5-pro"]').count(), 1);
    assert.equal(await pop.locator('[data-fb-pop-toggle="gamma/deepseek-chat"]').count(), 0);
    const sameNodesAfterSearch = await page.evaluate(() => (
      window.__popNode === document.querySelector('.model-fb-portal [data-fb-popover="global"]')
      && window.__searchNode === document.querySelector('.model-fb-portal [data-fb-pop-search]')
      && document.activeElement === window.__searchNode
    ));
    assert.equal(sameNodesAfterSearch, true, "搜索打字必须原地 Patch，绝不销毁弹窗或搜索框节点");

    // Clear search button restores full list and keeps focus
    await pop.locator("[data-fb-pop-search-clear]").click();
    assert.equal(await pop.locator('[data-fb-pop-toggle="gamma/deepseek-chat"]').count(), 1);

    // Toggle two items -> popover MUST stay open and keep exact same shell node
    await pop.locator('[data-fb-pop-toggle="gamma/deepseek-chat"]').click();
    await waitFrames();
    assert.equal(await pop.isVisible(), true, "点选第 1 个候选后弹窗不得关闭");
    await pop.locator('[data-fb-pop-toggle="delta/gemini-2.5-pro"]').click();
    await waitFrames();
    assert.equal(await pop.isVisible(), true, "点选第 2 个候选后弹窗不得关闭");
    assert.equal(await page.evaluate(() => window.__popNode === document.querySelector('.model-fb-portal [data-fb-popover="global"]')), true, "勾选操作不得重建弹窗壳体");

    // Reorder inside popover (up/down/remove) -> popover MUST stay open
    await pop.locator('[data-fb-pop-slot="2"] [data-fallback-chain-action="up"]').click();
    await waitFrames();
    assert.equal(await pop.isVisible(), true, "弹窗内上移操作不得误关弹窗");
    await pop.locator('[data-fb-pop-slot="1"] [data-fallback-chain-action="remove"]').click();
    await waitFrames();
    assert.equal(await pop.isVisible(), true, "弹窗内移除操作不得误关弹窗");

    // Click "完成" closes popover and returns focus to trigger
    await pop.locator("[data-fb-pop-close]").click();
    await waitFrames();
    assert.equal(await pop.count(), 0, "点击完成应关闭弹窗");
    assert.equal(await page.evaluate(() => document.activeElement?.matches('.model-fb-trigger[data-fb-pop-open="global"]')), true, "关闭后焦点应归还原触发器");

    // Clicking "+ 添加备选" opens popover AND clicking it again keeps popover open (idempotent ensure)
    const addBtn = page.locator('.model-fb-chip-add[data-fb-pop-open="global"]');
    await addBtn.click();
    await waitFrames();
    assert.equal(await pop.isVisible(), true, "+ 添加备选一击打开");
    await addBtn.click();
    await waitFrames();
    assert.equal(await pop.isVisible(), true, "弹窗已开时再点 + 添加备选应保持打开（幂等）");

    // Clicking <label for="global-fallback-add"> toggles cleanly without double-toggling
    const label = page.locator('label[for="global-fallback-add"]');
    await label.click();
    await waitFrames();
    assert.equal(await pop.count(), 0, "展开态点击关联 <label> 应收起弹窗");
    await label.click();
    await waitFrames();
    assert.equal(await pop.isVisible(), true, "收起态点击关联 <label> 应展开弹窗");

    // Escape closes popover and restores focus
    await page.keyboard.press("Escape");
    await waitFrames();
    assert.equal(await pop.count(), 0);
  });

  await t.test("键盘 ↑↓ + Enter 绝不向全局文本备用链注入 embedding / rerank 非文本模型", async () => {
    const trigger = page.locator('.model-fb-trigger[data-fb-pop-open="global"]');
    await trigger.click();
    await waitFrames();
    const pop = page.locator('.model-fb-portal [data-fb-popover="global"]');
    assert.equal(await pop.locator('[data-fb-pop-toggle="embed/bge-m3"]').count(), 0);
    assert.equal(await pop.locator('[data-fb-pop-toggle="rerank/bge-v2"]').count(), 0);

    // Clear all, then use keyboard ArrowDown + Enter across multiple positions
    if (await pop.locator('[data-fallback-chain-action="clear"]').count() > 0) {
      await pop.locator('[data-fallback-chain-action="clear"]').click();
    }
    await pop.locator("[data-fb-pop-search]").focus();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await page.keyboard.press("Escape");
    await waitFrames();

    const saveBefore = backend.posts.filter(p => p.endpoint.endsWith("/model/defaults")).length;
    await page.locator("[data-global-default-save]").click();
    await page.waitForFunction((prev) => window.__savedCheck || true, saveBefore);
    await waitFrames();
    const lastDefaultPost = backend.posts.filter(p => p.endpoint.endsWith("/model/defaults")).at(-1);
    assert.ok(lastDefaultPost, "应发出保存全局默认 POST");
    const ids = lastDefaultPost.params.fallback_provider_ids || [];
    assert.ok(ids.length > 0, "键盘应成功选入文本备用模型");
    assert.equal(ids.includes("embed/bge-m3"), false, "绝不可注入 embedding 模型");
    assert.equal(ids.includes("rerank/bge-v2"), false, "绝不可注入 rerank 模型");
  });

  await t.test("切换全局主模型与备用撞车时双向严格去重，绝不提交脏冲突项", async () => {
    const primarySelect = page.locator('select[data-global-default-field="provider_id"]');
    const beforeChain = await page.locator('[data-fb-picker="global"] .model-fb-chip .model-fb-name').allTextContents();
    const targetCollision = beforeChain.some(t => t.includes("delta/gemini-2.5-pro")) ? "delta/gemini-2.5-pro" : "gamma/deepseek-chat";
    await primarySelect.selectOption(targetCollision);
    await waitFrames();
    await page.locator("[data-global-default-save]").click();
    await waitFrames();
    const lastDefaultPost = backend.posts.filter(p => p.endpoint.endsWith("/model/defaults")).at(-1);
    assert.equal(lastDefaultPost.params.provider_id, targetCollision);
    assert.equal((lastDefaultPost.params.fallback_provider_ids || []).includes(targetCollision), false, "提交载荷绝不可包含与主模型撞车的备用 ID");
  });

  await t.test("任务详情抽屉与替换策略拒答备用弹窗及对话回复策略归一化", async () => {
    // 1) Task inspector drawer fallback popover
    await page.locator('[data-model-open="memory.reflect"]').first().click();
    await page.locator('[data-fncard="memory.reflect"]').waitFor({ state: "visible" });
    await page.locator('.model-fb-trigger[data-fb-pop-open="task:memory.reflect"]').click();
    await waitFrames();
    const taskPop = page.locator('.model-fb-portal [data-fb-popover="task:memory.reflect"]');
    assert.equal(await taskPop.isVisible(), true, "右侧任务抽屉备选弹窗应正常弹出");
    await taskPop.locator('[data-fb-pop-toggle="gamma/deepseek-chat"]').click();
    await waitFrames();
    assert.equal(await taskPop.isVisible(), true, "任务抽屉弹窗内勾选不得误关");
    await page.keyboard.press("Escape");
    await waitFrames();
    assert.equal(await taskPop.count(), 0, "Esc 应关闭任务备选弹窗");
    assert.equal(await page.locator('[data-fncard="memory.reflect"]').isVisible(), true, "Esc 不得误关任务详情抽屉");
    await page.locator("button[data-inspector-close]").click();
    await waitFrames();

    // 2) Refusal policy fallback popover + core_reply policy mode normalization
    await page.locator('[data-model-sub="pol"]').click();
    await page.locator("[data-model-pol-task]").selectOption("memory.reflect");
    await page.locator('[data-model-pm="refuse"]').click();
    await page.locator('label.model-switch:has([data-refusal-switch])').click();
    await page.locator('.model-fb-trigger[data-fb-pop-open="refusal:memory.reflect"]').click();
    await waitFrames();
    const refPop = page.locator('.model-fb-portal [data-fb-popover="refusal:memory.reflect"]');
    assert.equal(await refPop.isVisible(), true, "拒答替代备选弹窗应正常弹出");
    await page.keyboard.press("Escape");
    await waitFrames();

    // Switch from refuse mode to conversation.reply -> kw tab MUST be highlighted
    await page.locator("[data-model-pol-task]").selectOption("conversation.reply");
    await waitFrames();
    assert.equal(await page.locator('[data-model-pm="kw"]').evaluate(el => el.classList.contains("on") && el.getAttribute("aria-pressed") === "true"), true, "切至对话回复后关键词换模页签必须高亮");
  });

  await t.test("关键词规则连续输入不丢焦点且跨 6 页签直点保存第 1 下必中与币种单次提交", async () => {
    // 1) Replacement policy: keyword rule start/end/zone/priority/keywords -> 0 focus drop + instant save unlock + 1st-click save
    await page.locator("[data-model-pol-task]").selectOption("memory.reflect");
    await page.locator('[data-model-pm="kw"]').click();
    await page.locator("[data-rule-add]").click();
    await page.locator('[data-rule-window="memory.reflect:0"]').check();
    for (const [sel, val] of [
      ['[data-rule-start="memory.reflect:0"]', "08:30"],
      ['[data-rule-end="memory.reflect:0"]', "17:45"],
      ['[data-rule-zone="memory.reflect:0"]', "Asia/Tokyo"],
      ['[data-rule-priority="memory.reflect:0"]', "25"],
    ]) {
      const inp = page.locator(sel);
      await inp.click();
      await inp.fill("");
      await inp.pressSequentially(val);
      const stillFocused = await inp.evaluate(el => document.activeElement === el);
      assert.equal(stillFocused, true, `连续键入 ${sel} 时绝不可丢失焦点到 BODY`);
    }
    const kwArea = page.locator('[data-rule-keywords="memory.reflect:0"]');
    await kwArea.click();
    await kwArea.pressSequentially("写代码");
    const savePolBtn = page.locator('[data-policy-save="memory.reflect"]');
    assert.equal(await savePolBtn.isDisabled(), false, "编辑关键词后保存按钮应即时解锁");
    const polBefore = backend.posts.filter(p => p.endpoint.endsWith("/model/configure")).length;
    await savePolBtn.click();
    await waitFrames();
    assert.equal(backend.posts.filter(p => p.endpoint.endsWith("/model/configure")).length, polBefore + 1, "关键词规则编辑后直点保存必须第 1 下命中");

    // 2) Peak policy: edit peak start then direct click apply
    await page.locator('[data-model-pm="peak"]').click();
    await page.locator("[data-peak-provider]").selectOption("gamma/deepseek-chat");
    const peakStart = page.locator("[data-peak-start]");
    await peakStart.click();
    await peakStart.fill("10:00");
    await page.locator("[data-peak-apply]").click();
    await waitFrames();
    assert.match(await page.locator(".model-notice").first().textContent(), /替换规则已改动/, "高价时段改完时间直点写入必须第 1 下命中");

    // 3) Refusal terms: edit textarea then direct click save
    await page.locator('[data-model-pm="refuse"]').click();
    const refTerms = page.locator("[data-refusal-terms]");
    await refTerms.click();
    await refTerms.pressSequentially("\n抱歉无法回答");
    const refBefore = backend.posts.filter(p => p.endpoint.endsWith("/model/configure")).length;
    await page.locator('[data-policy-save="memory.reflect"]').click();
    await waitFrames();
    assert.equal(backend.posts.filter(p => p.endpoint.endsWith("/model/configure")).length, refBefore + 1, "拒答匹配词改完直点保存必须第 1 下命中");

    // Provider drawer must NOT leak when switching tabs via selectTab
    await page.locator('[data-model-sub="cfg"]').click();
    await page.locator("[data-provider-pill]").first().click();
    await page.locator(".model-drawer.on").waitFor({ state: "visible" });
    await page.evaluate(() => window.CompanionModelsPage.selectTab("voice"));
    await page.locator("[data-voice-timeout]").waitFor({ state: "visible" });
    assert.equal(await page.locator(".model-drawer.on").count(), 0, "切至语音页签后提供方抽屉不得泄漏残留");

    // 4) Voice tab: instant unlock + 1st-click save
    const voiceTimeout = page.locator("[data-voice-timeout]");
    await voiceTimeout.click();
    await voiceTimeout.fill("45");
    const voiceSaveBtn = page.locator("[data-voice-save]");
    assert.equal(await voiceSaveBtn.isDisabled(), false, "输入语音超时后保存按钮应即时解锁");
    const voiceBefore = backend.posts.filter(p => p.endpoint.endsWith("/model/voice/save")).length;
    await voiceSaveBtn.click();
    await waitFrames();
    assert.equal(backend.posts.filter(p => p.endpoint.endsWith("/model/voice/save")).length, voiceBefore + 1, "语音超时改完直点保存必须第 1 下命中");

    // 5) Image tab: edit field then direct click save
    await page.locator('[data-model-tab="image"]').click();
    const imgModelInput = page.locator('[data-img-config-field="endpoints.0.model"]');
    await imgModelInput.waitFor({ state: "visible" });
    await imgModelInput.click();
    await imgModelInput.fill("gpt-image-2");
    const imgBefore = backend.posts.filter(p => p.endpoint.endsWith("/model/image/output/save")).length;
    await page.locator("[data-img-config-save]").first().click();
    await waitFrames();
    assert.equal(backend.posts.filter(p => p.endpoint.endsWith("/model/image/output/save")).length, imgBefore + 1, "生图配置改完直点保存必须第 1 下命中");

    // 6) Laya tab: edit remote_model then direct click save
    await page.locator('[data-model-tab="laya"]').click();
    const layaModel = page.locator('[data-laya-field="remote_model"]');
    await layaModel.waitFor({ state: "visible" });
    await layaModel.click();
    await layaModel.fill("laya-v2");
    const layaBefore = backend.posts.filter(p => p.endpoint.endsWith("/model/laya/save")).length;
    await page.locator("[data-laya-save]").click();
    await waitFrames();
    assert.equal(backend.posts.filter(p => p.endpoint.endsWith("/model/laya/save")).length, layaBefore + 1, "Laya 配置改完直点保存必须第 1 下命中");

    // 7) Pricing tab: 1st-click save + single currency POST
    await page.locator('[data-model-tab="pricing"]').click();
    const rateInput = page.locator("[data-pricing-manual-rate]");
    await rateInput.waitFor({ state: "visible" });
    await rateInput.click();
    await rateInput.fill("7.35");
    const prSaveBefore = backend.posts.filter(p => p.endpoint.endsWith("/model/pricing")).length;
    await page.locator("[data-pricing-save]").first().click();
    await waitFrames();
    assert.equal(backend.posts.filter(p => p.endpoint.endsWith("/model/pricing")).length, prSaveBefore + 1, "计价汇率改完直点保存必须第 1 下命中");

    const curSelect = page.locator('[data-pricing-source-currency="newapi:relay-main"]');
    const curBefore = backend.posts.filter(p => p.endpoint.endsWith("/model/pricing/sources/currency")).length;
    await curSelect.selectOption("CNY");
    await waitFrames();
    assert.equal(
      backend.posts.filter(p => p.endpoint.endsWith("/model/pricing/sources/currency")).length,
      curBefore + 1,
      "切换价格源币种下拉绝不可双发 POST",
    );
  });

  await t.test("弹窗视口几何、.stage-region AABB===0、4 视口零溢出、6 套主题与减弱动画", async () => {
    await page.locator('[data-model-tab="fn"]').click();
    if (await page.locator('[data-model-sub="cfg"]').count() > 0) {
      await page.locator('[data-model-sub="cfg"]').click();
    }
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').waitFor({ state: "visible" });

    // Ensure #homeShell[data-away="true"] and floating .stage-region are visible
    await page.evaluate(() => {
      const shell = document.getElementById("homeShell");
      if (shell) shell.dataset.away = "true";
      const stage = document.querySelector("#homeShell .stage-region");
      if (stage) {
        delete stage.dataset.roleCardDocked;
        delete stage.dataset.roleCardCollapsed;
      }
    });

    for (const vp of [
      { width: 1440, height: 900 },
      { width: 1280, height: 800 },
      { width: 390, height: 844 },
      { width: 360, height: 780 },
    ]) {
      await page.setViewportSize(vp);
      await waitFrames();
      const trigger = page.locator('.model-fb-trigger[data-fb-pop-open="global"]');
      await trigger.scrollIntoViewIfNeeded();
      await trigger.click();
      await waitFrames();

      const metrics = await page.evaluate(() => {
        const pop = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
        const trig = document.querySelector('.model-fb-trigger[data-fb-pop-open="global"]');
        const stage = document.querySelector('#homeShell[data-away="true"] .stage-region');
        const pr = pop?.getBoundingClientRect();
        const tr = trig?.getBoundingClientRect();
        const sr = stage?.getBoundingClientRect();
        return {
          vw: window.innerWidth,
          vh: window.innerHeight,
          scrollW: document.documentElement.scrollWidth,
          popStyle: pop ? { left: pop.style.left, top: pop.style.top, width: pop.style.width, maxH: pop.style.maxHeight, cls: pop.className } : null,
          trigRect: tr ? { left: tr.left, top: tr.top, right: tr.right, bottom: tr.bottom } : null,
          popRect: pr ? { left: pr.left, top: pr.top, right: pr.right, bottom: pr.bottom, width: pr.width, height: pr.height } : null,
          pipRect: sr && sr.width > 0 && sr.height > 0 ? { left: sr.left, top: sr.top, right: sr.right, bottom: sr.bottom, width: sr.width, height: sr.height } : null,
          popScrollH: pop?.scrollHeight || 0,
          popClientH: pop?.clientHeight || 0,
        };
      });
      assert.ok(metrics.popRect, `视口 ${vp.width}x${vp.height} 弹窗应可见`);
      assert.ok(metrics.scrollW <= metrics.vw, `视口 ${vp.width}x${vp.height} 不应横向溢出: ${metrics.scrollW} > ${metrics.vw}`);
      assert.ok(metrics.popRect.left >= 0 && metrics.popRect.top >= 0 && metrics.popRect.right <= metrics.vw + 1 && metrics.popRect.bottom <= metrics.vh + 1,
        `视口 ${vp.width}x${vp.height} 弹窗越界: ${JSON.stringify(metrics)}`);
      assert.ok(metrics.popScrollH <= metrics.popClientH + 2,
        `视口 ${vp.width}x${vp.height} 弹窗外部不应被裁切: scrollH=${metrics.popScrollH} clientH=${metrics.popClientH}`);
      if (metrics.pipRect) {
        const overlap = intersectionArea(metrics.popRect, metrics.pipRect);
        assert.equal(overlap, 0, `视口 ${vp.width}x${vp.height} 弹窗与右下角浮动小人 AABB 交集面积必须 === 0，实际=${overlap} (${JSON.stringify(metrics)})`);
      }

      await page.keyboard.press("Escape");
      await waitFrames();
    }

    // 6 themes + reduced motion
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
    await waitFrames();
    for (const theme of ["dawn", "courtyard", "dusk", "night", "walnut", "contrast"]) {
      const style = await page.evaluate(name => {
        document.documentElement.dataset.theme = name;
        const pop = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
        const cs = getComputedStyle(pop);
        return { bg: cs.backgroundColor, zIndex: cs.zIndex };
      }, theme);
      assert.notEqual(style.bg, "rgba(0, 0, 0, 0)", `主题 ${theme} 弹窗背景令牌不得失效透明`);
      assert.equal(style.zIndex, "60", `主题 ${theme} 弹窗 z-index 应为 --z-popover (60)`);
    }

    const motionOff = await page.evaluate(() => {
      document.documentElement.dataset.motion = "off";
      const pop = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
      const cs = getComputedStyle(pop);
      return { anim: cs.animationName, trans: cs.transitionDuration };
    });
    assert.equal(motionOff.anim, "none", 'data-motion="off" 时弹窗 animationName 必须为 none');
    assert.equal(motionOff.trans, "0s", 'data-motion="off" 时弹窗 transitionDuration 必须为 0s');

    await page.emulateMedia({ reducedMotion: "reduce" });
    const mediaReduced = await page.evaluate(() => {
      delete document.documentElement.dataset.motion;
      const pop = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
      const cs = getComputedStyle(pop);
      return { anim: cs.animationName, trans: cs.transitionDuration };
    });
    assert.equal(mediaReduced.anim, "none", "prefers-reduced-motion: reduce 时弹窗 animationName 必须为 none");
    assert.equal(mediaReduced.trans, "0s", "prefers-reduced-motion: reduce 时弹窗 transitionDuration 必须为 0s");
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.keyboard.press("Escape");
    await waitFrames();
  });

  await t.test("Ctrl+K 与非 <dialog> 模态层全按键零劫持，且 Tab 聚焦条目按 Enter 精准切换目标", async () => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').waitFor({ state: "visible" });
    // Ensure a clean known global primary + fallback baseline before testing keyboard isolation
    await page.locator('select[data-global-default-field="provider_id"]').selectOption("alpha/gpt-5");
    await waitFrames();
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
    await waitFrames();
    const pop = page.locator('.model-fb-portal [data-fb-popover="global"]');
    if (await pop.locator('[data-fallback-chain-action="clear"]').count() > 0) {
      await pop.locator('[data-fallback-chain-action="clear"]').click();
      await waitFrames();
    }
    await pop.locator('[data-fb-pop-toggle="beta/claude-4"]').click();
    await waitFrames();
    const initialSlots = await pop.locator("[data-fb-pop-slot] .model-fb-pop-sel-name").allTextContents();
    assert.equal(initialSlots.length, 1);
    assert.match(initialSlots[0], /beta\/claude-4/);

    // 1) Open Ctrl+K #searchDialog (<dialog open>) while fallback popover is open
    await page.keyboard.press("Control+k");
    await page.locator("#searchDialog[open]").waitFor({ state: "visible" });
    await page.locator("#globalSearch").fill("模型");
    await waitFrames();
    await page.keyboard.press("ArrowDown");
    await waitFrames();
    // Also test Enter on non-matching query inside #searchDialog (must never mutate fallback chain behind the modal)
    await page.locator("#globalSearch").fill("__nomatch_xyz__");
    await waitFrames();
    await page.keyboard.press("Enter");
    await waitFrames();
    // #searchDialog uses 2-step Escape: 1st Escape clears non-empty query, 2nd Escape closes dialog (with 190ms animation)
    await page.keyboard.press("Escape");
    await waitFrames();
    assert.equal(await page.locator("#globalSearch").inputValue(), "", "第 1 次 Esc 必须直达 #searchDialog 清空搜索词");
    await page.keyboard.press("Escape");
    await page.locator("#searchDialog[open]").waitFor({ state: "hidden" });
    await waitFrames();
    assert.equal(await page.locator("#searchDialog[open]").count(), 0, "第 2 次 Esc 必须正常关闭 #searchDialog");
    assert.equal(await pop.isVisible(), true, "#searchDialog 打开期间按 Esc 不得关闭底层备选弹窗");
    const slotsAfterSearch = await pop.locator("[data-fb-pop-slot] .model-fb-pop-sel-name").allTextContents();
    assert.deepEqual(slotsAfterSearch, initialSlots, "#searchDialog 内按 ArrowDown/Enter/Esc 绝不可后台改写备选链");

    // 2) Visible non-<dialog> modal overlays:
    // 2a) Real #outputAlbumLightbox ([role="dialog"][aria-modal="true"]) receives ArrowDown/Enter/Escape without being hijacked by capture handleKeydown
    await page.evaluate(() => {
      window.__lightboxKeys = [];
      const box = document.createElement("div");
      box.id = "outputAlbumLightbox";
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-modal", "true");
      box.tabIndex = -1;
      box.style.cssText = "position:fixed;inset:0;z-index:999;background:rgba(0,0,0,0.2);";
      box.addEventListener("keydown", ev => {
        window.__lightboxKeys.push(ev.key);
        if (ev.key === "Escape") {
          ev.preventDefault();
          ev.stopPropagation();
          box.hidden = true;
          box.remove();
        }
      });
      document.body.appendChild(box);
      box.focus();
    });
    await page.locator("#outputAlbumLightbox").waitFor({ state: "visible" });
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await page.keyboard.press("Escape");
    await waitFrames();
    const lightboxKeys = await page.evaluate(() => window.__lightboxKeys);
    assert.deepEqual(lightboxKeys, ["ArrowDown", "Enter", "Escape"], "非 <dialog> aria-modal 模态层必须原样收到 ArrowDown/Enter/Escape");
    assert.equal(await page.locator("#outputAlbumLightbox").count(), 0, "Esc 必须直达非 <dialog> 模态层完成关闭");
    assert.equal(await pop.isVisible(), true, "非 <dialog> 模态层打开期间按 Esc 不得误关底层备选弹窗");
    assert.deepEqual(
      await pop.locator("[data-fb-pop-slot] .model-fb-pop-sel-name").allTextContents(),
      initialSlots,
      "非 <dialog> 模态层打开期间按 ArrowDown/Enter/Esc 绝不可改写备选链",
    );

    // 2b) Visible CompanionTour (.ctour-layer) also blocks models-page capture ArrowDown/Enter
    const tourStarted = await page.evaluate(() => Boolean(window.CompanionTour?.start?.(0)));
    assert.equal(tourStarted, true, "应能启动新手导览非 <dialog> 模态层");
    await page.locator('.ctour-layer [role="dialog"][aria-modal="true"]').waitFor({ state: "visible" });
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await waitFrames();
    await page.evaluate(() => window.CompanionTour?.stop?.(true));
    await waitFrames();
    assert.equal(await pop.isVisible(), true, "导览打开期间底层备选弹窗保持不变");
    assert.deepEqual(
      await pop.locator("[data-fb-pop-slot] .model-fb-pop-sel-name").allTextContents(),
      initialSlots,
      "导览打开期间按 ArrowDown/Enter 绝不可改写备选链",
    );

    // 3) Tab-focused specific [data-fb-pop-toggle] option + Enter toggles THAT option (NOT stale activeIndex=0)
    await pop.locator("[data-fb-pop-search]").focus();
    await waitFrames();
    const targetOpt = pop.locator('[data-fb-pop-toggle="delta/gemini-2.5-pro"]');
    await targetOpt.focus();
    assert.equal(await targetOpt.evaluate(el => document.activeElement === el), true);
    await page.keyboard.press("Enter");
    await waitFrames();
    const slotsAfterToggleOn = await pop.locator("[data-fb-pop-slot] .model-fb-pop-sel-name").allTextContents();
    assert.equal(slotsAfterToggleOn.length, 2, "聚焦第 3 项按 Enter 应新增该项而非删掉 activeIndex=0");
    assert.equal(slotsAfterToggleOn.some(t => t.includes("beta/claude-4")), true, "旧 activeIndex=0 不得被误切");
    assert.equal(slotsAfterToggleOn.some(t => t.includes("delta/gemini-2.5-pro")), true, "当前焦点项 delta/gemini-2.5-pro 必须被精准选中");
    assert.equal(
      await page.evaluate(() => document.activeElement?.getAttribute("data-fb-pop-toggle")),
      "delta/gemini-2.5-pro",
      "键盘 Enter 切换具体条目后焦点应保持在当前条目上",
    );

    // Pressing Enter again cleanly toggles it back off (proving zero double-toggle)
    await page.keyboard.press("Enter");
    await waitFrames();
    const slotsAfterToggleOff = await pop.locator("[data-fb-pop-slot] .model-fb-pop-sel-name").allTextContents();
    assert.equal(slotsAfterToggleOff.length, 1, "再次按 Enter 应精准取消该项");
    assert.equal(slotsAfterToggleOff.some(t => t.includes("delta/gemini-2.5-pro")), false);

    // Focusing explicit "清空全部" button and pressing Enter activates clear-all instead of activeIndex
    await pop.locator('[data-fallback-chain-action="clear"]').focus();
    await page.keyboard.press("Enter");
    await waitFrames();
    assert.equal(await pop.locator("[data-fb-pop-slot]").count(), 0, "聚焦清空全部按 Enter 必须清空全部备用");

    await page.keyboard.press("Escape");
    await waitFrames();
  });

  await t.test("右键不卡死外部点击与 change 重绘、切页再返页 0 幽灵弹窗、抽屉滚出安全收起", async () => {
    // 1) Right-click inside Portal must NOT lock fbPointerDownInside -> 1st outside click closes immediately
    const trigger = page.locator('.model-fb-trigger[data-fb-pop-open="global"]');
    await trigger.click();
    await waitFrames();
    const pop = page.locator('.model-fb-portal [data-fb-popover="global"]');
    assert.equal(await pop.isVisible(), true);
    await pop.locator("[data-fb-pop-search]").click({ button: "right" });
    await waitFrames();
    // Single left-click outside portal & models root (non-interactive panel header) must close popover on 1st try
    const outsidePoint = await page.evaluate(() => {
      const target = document.querySelector("#shellPanel h1, #shellPanel h2, #shellPanel .panel-title, #shellPanel .panel-head, .rail-foot");
      const r = target?.getBoundingClientRect();
      return r ? { x: Math.round(r.left + 12), y: Math.round(r.top + Math.min(12, r.height / 2)) } : { x: 300, y: 16 };
    });
    await page.mouse.click(outsidePoint.x, outsidePoint.y);
    await waitFrames();
    assert.equal(await pop.count(), 0, "弹窗内右键后，单次左键点击外部必须立即收起弹窗");

    // 2) Right-click on a button in root must NOT lock deferChangeRender for subsequent input blur/change
    await page.locator('[data-model-sub="pol"]').click();
    await page.locator("[data-model-pol-task]").selectOption("memory.reflect");
    await page.locator('[data-model-pm="kw"]').click();
    const savePolBtn = page.locator('[data-policy-save="memory.reflect"]');
    await savePolBtn.click({ button: "right", force: true });
    await waitFrames();
    // Edit rule start & blur -> change must render immediately (not frozen by stuck deferChangeRender)
    const startInp = page.locator('[data-rule-start="memory.reflect:0"]');
    if (await startInp.count() === 0) {
      await page.locator("[data-rule-add]").click();
      await page.locator('[data-rule-window="memory.reflect:0"]').check();
    }
    const rendersCheck = await page.evaluate(() => {
      const inp = document.querySelector('[data-rule-start="memory.reflect:0"]');
      if (!inp) return false;
      window.__beforeRuleNode = inp;
      inp.value = "11:15";
      inp.dispatchEvent(new Event("change", { bubbles: true }));
      return document.querySelector('[data-rule-start="memory.reflect:0"]') !== window.__beforeRuleNode;
    });
    assert.equal(rendersCheck, true, "右键按钮后不得卡死 deferChangeRender，后续 change 必须立即触发重绘");

    // Save dirty policy draft & reset dirty global draft so hash navigation doesn't trigger unsaved-changes confirm
    if (!(await page.locator('[data-policy-save="memory.reflect"]').isDisabled())) {
      await page.locator('[data-policy-save="memory.reflect"]').click();
      await waitFrames();
    }
    await page.locator('[data-model-sub="cfg"]').click();
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').waitFor({ state: "visible" });
    const resetGlobalBtn = page.locator("[data-global-default-reset]");
    if (await resetGlobalBtn.count() > 0 && !(await resetGlobalBtn.isDisabled())) {
      await resetGlobalBtn.click();
      await waitFrames();
    }

    // 3) Navigate away from Models page (unmount) while popover is open -> return -> ZERO ghost popover
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
    await waitFrames();
    assert.equal(await page.locator('.model-fb-portal [data-fb-popover="global"]').isVisible(), true);
    // Leave Models page to another manage page -> triggers CompanionModelsPage.unmount()
    await page.evaluate(() => { window.location.hash = "#manage/host"; });
    await waitFrames();
    assert.equal(await page.locator(".model-fb-portal").count(), 0, "切离模型与连接页面后 Portal 必须彻底卸载");
    // Return to Models page -> reuses cached state -> must NOT auto-open ghost popover
    await page.evaluate(() => { window.location.hash = "#manage/models"; });
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').waitFor({ state: "visible" });
    await waitFrames();
    assert.equal(await page.locator('.model-fb-portal [data-fb-popover]').count(), 0, "切离再返回模型与连接页面绝不可幽灵自弹旧备选弹窗");

    // 4) Task drawer internal scroll container (.model-insp-body): scrolling trigger behind header closes Portal cleanly
    await page.setViewportSize({ width: 1280, height: 680 });
    await waitFrames();
    await page.locator('[data-model-open="memory.reflect"]').first().click();
    await page.locator('[data-fncard="memory.reflect"]').waitFor({ state: "visible" });
    // Expand advanced section so .model-insp-body definitely has ample vertical scroll room
    const advBtn = page.locator('[data-fncard="memory.reflect"] [data-adv-toggle]');
    if (await advBtn.count() > 0 && await advBtn.getAttribute("aria-expanded") !== "true") {
      await advBtn.click();
      await waitFrames();
    }
    const taskTrigger = page.locator('.model-fb-trigger[data-fb-pop-open="task:memory.reflect"]');
    await taskTrigger.scrollIntoViewIfNeeded();
    await taskTrigger.click();
    await waitFrames();
    const taskPop = page.locator('.model-fb-portal [data-fb-popover="task:memory.reflect"]');
    assert.equal(await taskPop.isVisible(), true, "任务抽屉备选弹窗应正常打开");

    // Scroll .model-insp-body far enough so trigger scrolls behind .model-insp-head (still possibly > 0 in viewport, but clipped by .model-insp-body!)
    const clipInfo = await page.evaluate(() => {
      const body = document.querySelector(".model-insp-body");
      const trig = document.querySelector('.model-fb-trigger[data-fb-pop-open="task:memory.reflect"]');
      if (!body || !trig) return null;
      // Add temporary spacer if needed to guarantee scroll overflow past trigger even on tall layouts
      const spacer = document.createElement("div");
      spacer.style.height = "900px";
      spacer.dataset.testSpacer = "1";
      body.appendChild(spacer);
      const bodyRect = body.getBoundingClientRect();
      const trigRectBefore = trig.getBoundingClientRect();
      const scrollDelta = Math.max(40, Math.ceil(trigRectBefore.bottom - bodyRect.top + 12));
      body.scrollTop += scrollDelta;
      body.dispatchEvent(new Event("scroll"));
      const trigRectAfter = trig.getBoundingClientRect();
      return {
        bodyTop: bodyRect.top,
        trigBottomAfter: trigRectAfter.bottom,
        portalOpenCount: document.querySelectorAll('.model-fb-portal [data-fb-popover="task:memory.reflect"]').length,
      };
    });
    await waitFrames();
    assert.ok(clipInfo, "应获取到抽屉滚动容器几何信息");
    assert.ok(clipInfo.trigBottomAfter <= clipInfo.bodyTop, `触发器应已滚出 .model-insp-body 上边界: ${JSON.stringify(clipInfo)}`);
    assert.equal(await taskPop.count(), 0, "触发器滚出 .model-insp-body 可视区域后 Portal 必须立即收起，绝不孤立悬浮");

    await page.locator("button[data-inspector-close]").click();
    await waitFrames();
  });

  assert.deepEqual(pageErrors, [], `不应产生运行时 pageerror: ${pageErrors.join("\n")}`);
  assert.deepEqual(consoleErrors, [], `不应产生 console.error: ${consoleErrors.join("\n")}`);
});

function buildRichCatalogBackend() {
  const base = `${PREFIX}host/targets/private-a/roles/shared-role/`;
  const target = {
    target_id: "private-a",
    bot_id: "bot-a",
    account_id: "10001",
    account_name: "测试账号",
    platform_id: "qq_official",
    scope_kind: "private",
    display_name: "测试用户",
    participant_id: "user-a",
    roles: [{
      role_id: "shared-role",
      role_name: "测试角色",
      persona_ids: ["测试角色"],
      ...Object.fromEntries(["life", "state", "growth", "memory", "relationships", "reply", "model", "config"].map(name => [name + "_api", base + name])),
    }],
  };
  const field = value => ({
    value,
    inherited_value: value,
    source: "role",
    inherited_source: "installation",
    explicit: false,
  });
  const richCaps = ["text", "tool_call", "image", "audio", "video"];
  const providers = [
    { id: "sta1n/[ASP]gemini-4-hydrogen", model: "[ASP]gemini-4-hydrogen", source: "sta1n", capabilities: richCaps, max_output_tokens: 65536 },
    { id: "sta1n/gemini-2.5-flash", model: "gemini-2.5-flash", source: "sta1n", capabilities: richCaps, max_output_tokens: 65536 },
    { id: "sta1n/gpt-5-mini", model: "gpt-5-mini", source: "sta1n", capabilities: ["text", "tool_call", "image"], max_output_tokens: 32768 },
    { id: "sta1n/claude-sonnet-4", model: "claude-sonnet-4", source: "sta1n", capabilities: ["text", "tool_call", "image"], max_output_tokens: 16384 },
    { id: "sta1n/o3-mini", model: "o3-mini", source: "sta1n", capabilities: ["text", "tool_call"], max_output_tokens: 32768 },
    { id: "syuan_破甲/gemini-3.8-flash-high", model: "gemini-3.8-flash-high", source: "syuan_破甲", capabilities: richCaps, max_output_tokens: 65536 },
    { id: "syuan_破甲/gemini-3.1-pro", model: "gemini-3.1-pro", source: "syuan_破甲", capabilities: richCaps, max_output_tokens: 65536 },
    { id: "syuan_破甲/gemini-3.5-ultra", model: "gemini-3.5-ultra", source: "syuan_破甲", capabilities: richCaps, max_output_tokens: 65536 },
    { id: "syuan_破甲/claude-opus-4", model: "claude-opus-4", source: "syuan_破甲", capabilities: ["text", "tool_call", "image"], max_output_tokens: 32768 },
    { id: "syuan_破甲/deepseek-r1-0528", model: "deepseek-r1-0528", source: "syuan_破甲", capabilities: ["text", "tool_call"], max_output_tokens: 16384 },
    { id: "南北绿豆4/gpt-5", model: "gpt-5", source: "南北绿豆4", capabilities: richCaps, max_output_tokens: 65536 },
    { id: "南北绿豆4/gpt-4.1", model: "gpt-4.1", source: "南北绿豆4", capabilities: ["text", "tool_call", "image"], max_output_tokens: 32768 },
    { id: "南北绿豆4/deepseek-chat-v3", model: "deepseek-chat-v3", source: "南北绿豆4", capabilities: ["text", "tool_call"], max_output_tokens: 16384 },
    { id: "南北绿豆4/qwen-max-latest", model: "qwen-max-latest", source: "南北绿豆4", capabilities: ["text", "tool_call", "image"], max_output_tokens: 32768 },
    { id: "南北绿豆4/kimi-k2", model: "kimi-k2", source: "南北绿豆4", capabilities: ["text", "tool_call"], max_output_tokens: 32768 },
    { id: "relay-vision", model: "gpt-4o-video-relay", source: "relay", capabilities: ["text", "image", "video"], max_output_tokens: 16384 },
    { id: "relay:deepseek-reasoner", model: "deepseek-reasoner", source: "relay", capabilities: ["text", "tool_call"], max_output_tokens: 16384 },
    { id: "relay_qwen3-coder", model: "qwen3-coder", source: "relay", capabilities: ["text", "tool_call"], max_output_tokens: 32768 },
    { id: "relay/llama-4-maverick", model: "llama-4-maverick", source: "relay", capabilities: ["text", "image"], max_output_tokens: 16384 },
    { id: "relay/mistral-large", model: "mistral-large", source: "relay", capabilities: ["text", "tool_call"], max_output_tokens: 16384 },
    { id: "cloud-hub/gemini-2.5-pro", model: "gemini-2.5-pro", source: "cloud-hub", capabilities: richCaps, max_output_tokens: 65536 },
    { id: "cloud-hub/claude-3.7-sonnet", model: "claude-3.7-sonnet", source: "cloud-hub", capabilities: ["text", "tool_call", "image"], max_output_tokens: 32768 },
    { id: "cloud-hub/grok-3", model: "grok-3", source: "cloud-hub", capabilities: ["text", "tool_call"], max_output_tokens: 32768 },
    { id: "cloud-hub/glm-4.5", model: "glm-4.5", source: "cloud-hub", capabilities: ["text", "tool_call"], max_output_tokens: 16384 },
    { id: "cloud-hub/minimax-m1", model: "minimax-m1", source: "cloud-hub", capabilities: ["text", "tool_call"], max_output_tokens: 32768 },
    { id: "cloud-hub/step-2-16k", model: "step-2-16k", source: "cloud-hub", capabilities: ["text", "image"], max_output_tokens: 16384 },
  ];
  const globalDefaults = {
    provider_id: "sta1n/gemini-2.5-flash",
    effective_provider_id: "sta1n/gemini-2.5-flash",
    fallback_provider_id: "sta1n/[ASP]gemini-4-hydrogen",
    fallback_provider_ids: ["sta1n/[ASP]gemini-4-hydrogen"],
    effective_fallback_provider_id: "sta1n/[ASP]gemini-4-hydrogen",
    effective_fallback_provider_ids: ["sta1n/[ASP]gemini-4-hydrogen"],
    editable: true,
  };
  const tasks = [
    {
      kind: "memory.reflect",
      lane: "background",
      capabilities: ["text"],
      default_prompt: "",
      prompt_version: "v1",
      prompt_layers: [],
      prompt_sections: [],
      edit_token: TOKEN,
      application_state: "applied",
      apply_mode: "next_task",
      revision: 1,
      active_rule: null,
      configuration_layer: "role",
      fields: {
        provider: field("sta1n/gemini-2.5-flash"),
        fallback: field("sta1n/[ASP]gemini-4-hydrogen"),
        timeout_seconds: field(60),
        max_output_tokens: field(4096),
        prompt: field(""),
        replacement_rules: field("[]"),
        replacement_scope: field("all"),
        fallback_on_refusal: field(false),
        refusal_terms: field(""),
      },
    },
  ];
  return {
    rpc(method, endpoint, params = {}) {
      if (endpoint === "host/performance") return { enabled: false, mode: "standard" };
      if (endpoint === "page/display-preferences") return { preferences: { theme: "courtyard", motion: "full" } };
      if (endpoint === "page/targets") return { installation_id: "inst-pixel", operator_id: "dashboard:pixel", operator_name: "测试管理员", targets: [target] };
      if (endpoint === "integration/manifest") return { product: { version: "test" }, host: { enabled: true }, core: [], extensions: [], providers: [], summary: {} };
      if (endpoint === "page/ownership") return { owner: "self", reason: "owner_module_absent" };
      if (endpoint === "host/status") return { enabled: true, state: "running", mode: "multi", targets: [target] };
      if (endpoint === "accounts") return { accounts: [], personas: [], groups: [], sessions: [target], discovered: { targets: [target] } };
      if (endpoint.endsWith("/model")) {
        return { configuration_layer: params?.layer || "role", host_state: "running", providers, global_defaults: globalDefaults, tasks };
      }
      if (endpoint.endsWith("/config")) return { sections: {} };
      return { items: [], events: [], candidates: [], signals: [], next_cursor: null, settings: {}, revision: 1 };
    },
  };
}

test("备选弹窗像素级零穿帮、ArrowUp 零遮挡、占位零截断、芯片去重与短屏/is-above 稳定性回归", { skip: chromium ? false : "未安装 playwright" }, async t => {
  const backend = buildRichCatalogBackend();
  const server = http.createServer(async (request, response) => {
    const pathname = decodeURIComponent(new URL(request.url, "http://test").pathname);
    if (pathname === "/rpc") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const { method, endpoint, params } = JSON.parse(raw);
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify(endpoint === "page/browser-preferences"
        ? cookiePreferences(request, response, method, params)
        : backend.rpc(method, endpoint, params)));
      return;
    }
    const file = pathname === "/" ? "index.html" : pathname.slice(1);
    const types = {
      ".js": "application/javascript",
      ".css": "text/css",
      ".html": "text/html",
      ".webp": "image/webp",
      ".json": "application/json",
      ".svg": "image/svg+xml",
    };
    try {
      const content = fs.readFileSync(path.join(pageRoot, file));
      response.setHeader("Content-Type", types[path.extname(file)] || "application/octet-stream");
      response.end(content);
    } catch (_) {
      response.writeHead(404);
      response.end();
    }
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));

  const launchOpts = { headless: true, args: ["--disable-dev-shm-usage"] };
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE) {
    launchOpts.executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;
  }
  const browser = await chromium.launch(launchOpts);
  t.after(async () => {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  });

  const url = `http://127.0.0.1:${server.address().port}/`;
  const mountPage = async (viewport, deviceScaleFactor = 1) => {
    const ctx = await browser.newContext({ viewport, deviceScaleFactor });
    const p = await ctx.newPage();
    p.setDefaultTimeout(12000);
    await p.addInitScript(() => {
      const request = (method, endpoint, params) => fetch("/rpc", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ method, endpoint, params }),
      }).then(r => r.json());
      window.AstrBotPluginPage = {
        ready: async () => ({ pluginName: "astrbot_plugin_private_companion", pageName: "陪伴小屋" }),
        apiGet: (endpoint, params) => request("GET", endpoint, params),
        apiPost: (endpoint, params) => request("POST", endpoint, params),
        onContext: () => () => {},
      };
    });
    await p.goto(url + "#manage/models");
    await p.locator('[data-fb-pop-open="global"]').first().waitFor({ state: "visible" });
    await p.evaluate(() => {
      document.documentElement.dataset.themeReady = "1";
      document.documentElement.dataset.roomReady = "1";
    });
    return { ctx, p };
  };

  const { ctx: mainCtx, p: page } = await mountPage({ width: 1440, height: 900 }, 1);
  t.after(async () => { await mainCtx.close(); });
  const pageErrors = [];
  const consoleErrors = [];
  page.on("pageerror", err => pageErrors.push(err.stack || err.message));
  page.on("console", msg => { if (msg.type() === "error") consoleErrors.push(msg.text()); });
  const waitFrames = (p = page) => p.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));

  await t.test("像素断言1：8px 顶部穿帮天窗 === 0（6主题×3密度×DPI×全范围8px步进及scrollTop=508）", async () => {
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
    await waitFrames();

    const scanZeroPeek = async (targetPage, theme, density) => targetPage.evaluate(({ themeName, densityName }) => {
      document.documentElement.dataset.theme = themeName;
      if (densityName === "default") delete document.documentElement.dataset.density;
      else document.documentElement.dataset.density = densityName;
      const catalog = document.querySelector('.model-fb-portal [data-fb-pop-catalog]');
      const cs = getComputedStyle(catalog);
      const borderTop = parseFloat(cs.borderTopWidth) || 0;
      const maxScroll = Math.max(0, catalog.scrollHeight - catalog.clientHeight);
      const probes = [];
      for (let st = 0; st <= maxScroll; st += 8) probes.push(st);
      if (maxScroll >= 508 && !probes.includes(508)) probes.push(508);
      if (!probes.includes(maxScroll)) probes.push(maxScroll);

      let maxPeekAboveH = 0;
      let maxStickyGapPx = 0;
      let peekHits = 0;
      let paintedLeakHits = 0;

      for (const st of probes) {
        catalog.scrollTop = st;
        const catRect = catalog.getBoundingClientRect();
        const catTop = catRect.top + borderTop;
        const heads = Array.from(catalog.querySelectorAll(".model-fb-pop-group-head"));
        const opts = Array.from(catalog.querySelectorAll(".model-fb-pop-opt"));
        for (const head of heads) {
          const hr = head.getBoundingClientRect();
          const groupRect = head.parentElement.getBoundingClientRect();
          // While group is scrolled past top and still tall enough to pin its sticky head, head must sit flush at catTop
          if (groupRect.top < catTop - 1 && groupRect.bottom > catTop + hr.height + 1) {
            const gap = Math.max(0, hr.top - catTop);
            if (gap > maxStickyGapPx) maxStickyGapPx = gap;
            // Verify elementsFromPoint right inside top 2px strip hits sticky head (never leaked dot/cap/plus)
            const sampleX = Math.round(catRect.left + Math.min(40, catRect.width * 0.25));
            const stack = document.elementsFromPoint(sampleX, catTop + 2);
            const topEl = stack[0];
            if (topEl && topEl.closest(".model-fb-pop-opt")) paintedLeakHits++;
          }
          // Check whether any option peeks into [catTop, hr.top] above a visible sticky head
          if (hr.top > catTop + 0.5 && hr.top < catRect.bottom) {
            for (const opt of opts) {
              const or = opt.getBoundingClientRect();
              const overlap = Math.max(0, Math.min(or.bottom, hr.top) - Math.max(or.top, catTop));
              // An option genuinely belonging to an earlier group above a non-stuck lower head is normal;
              // only count a stuck head's own group options or options clipped behind a stuck head
              if (overlap > 0.5 && groupRect.top < catTop - 1) {
                peekHits++;
                if (overlap > maxPeekAboveH) maxPeekAboveH = overlap;
              }
            }
          }
        }
      }
      catalog.scrollTop = 0;
      return {
        paddingTop: cs.paddingTop,
        overscrollY: cs.overscrollBehaviorY,
        maxScroll,
        probeCount: probes.length,
        maxPeekAboveH: Number(maxPeekAboveH.toFixed(2)),
        maxStickyGapPx: Number(maxStickyGapPx.toFixed(2)),
        peekHits,
        paintedLeakHits,
      };
    }, { themeName: theme, densityName: density });

    for (const theme of ["dawn", "courtyard", "dusk", "night", "walnut", "contrast"]) {
      const res = await scanZeroPeek(page, theme, "default");
      assert.equal(res.paddingTop, "0px", `主题 ${theme} 目录 padding-top 必须为 0px`);
      assert.equal(res.overscrollY, "contain", `主题 ${theme} 目录必须隔离滚动链 overscroll-behavior: contain`);
      assert.ok(res.maxScroll >= 508, `多分组目录应足够长以覆盖 scrollTop=508: maxScroll=${res.maxScroll}`);
      assert.equal(res.peekHits, 0, `主题 ${theme} 穿帮事件必须为 0: ${JSON.stringify(res)}`);
      assert.equal(res.maxPeekAboveH, 0, `主题 ${theme} 顶部穿帮高度必须为 0: ${JSON.stringify(res)}`);
      assert.ok(res.maxStickyGapPx <= 0.6, `主题 ${theme} 吸顶缝隙必须为 0px: ${JSON.stringify(res)}`);
      assert.equal(res.paintedLeakHits, 0, `主题 ${theme} 顶边 2px 采样不得穿透到选项节点: ${JSON.stringify(res)}`);
    }
    for (const density of ["compact", "roomy"]) {
      const res = await scanZeroPeek(page, "courtyard", density);
      assert.equal(res.peekHits, 0, `密度 ${density} 穿帮事件必须为 0: ${JSON.stringify(res)}`);
      assert.ok(res.maxStickyGapPx <= 0.6, `密度 ${density} 吸顶缝隙必须为 0px: ${JSON.stringify(res)}`);
      assert.equal(res.paintedLeakHits, 0, `密度 ${density} 顶边采样不得漏出选项: ${JSON.stringify(res)}`);
    }
    // Reset density and test fractional DPI (1.25x & 1.5x)
    await page.evaluate(() => { delete document.documentElement.dataset.density; document.documentElement.dataset.theme = "courtyard"; });
    for (const dpr of [1.25, 1.5, 2]) {
      const { ctx: dprCtx, p: dprPage } = await mountPage({ width: 1280, height: 720 }, dpr);
      try {
        await dprPage.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
        await waitFrames(dprPage);
        const res = await scanZeroPeek(dprPage, dpr === 1.5 ? "walnut" : "night", "default");
        assert.equal(res.peekHits, 0, `DPI ${dpr}x 穿帮事件必须为 0: ${JSON.stringify(res)}`);
        assert.ok(res.maxStickyGapPx <= 0.6, `DPI ${dpr}x 吸顶缝隙必须为 0px: ${JSON.stringify(res)}`);
        assert.equal(res.paintedLeakHits, 0, `DPI ${dpr}x 顶边采样不得穿透到选项: ${JSON.stringify(res)}`);
      } finally {
        await dprCtx.close();
      }
    }
  });

  await t.test("像素断言2：键盘 ArrowDown / ArrowUp 跨组导航高亮项零遮挡且左焦点环不被裁切", async () => {
    const pop = page.locator('.model-fb-portal [data-fb-popover="global"]');
    if (await pop.count() === 0) {
      await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
      await waitFrames();
    }
    await pop.locator("[data-fb-pop-search]").focus();
    const measureActiveOcclusion = () => page.evaluate(() => {
      const catalog = document.querySelector('.model-fb-portal [data-fb-pop-catalog]');
      const active = catalog.querySelector('[data-fb-pop-active="true"]');
      const catRect = catalog.getBoundingClientRect();
      const borderTop = parseFloat(getComputedStyle(catalog).borderTopWidth) || 0;
      const catTop = catRect.top + borderTop;
      const ar = active.getBoundingClientRect();
      let maxHeadOverlap = 0;
      for (const head of catalog.querySelectorAll(".model-fb-pop-group-head")) {
        const hr = head.getBoundingClientRect();
        const ov = Math.max(0, Math.min(ar.bottom, hr.bottom) - Math.max(ar.top, hr.top));
        if (ov > maxHeadOverlap) maxHeadOverlap = ov;
      }
      return {
        id: active.dataset.fbPopToggle,
        maxHeadOverlap: Number(maxHeadOverlap.toFixed(2)),
        leftInsetPx: Number((ar.left - catRect.left).toFixed(2)),
        topInCatalog: Number((ar.top - catTop).toFixed(2)),
        bottomMargin: Number((catRect.bottom - ar.bottom).toFixed(2)),
      };
    });

    for (let i = 0; i < 14; i++) {
      await page.keyboard.press("ArrowDown");
      const m = await measureActiveOcclusion();
      assert.equal(m.maxHeadOverlap, 0, `ArrowDown 第 ${i + 1} 步激活项不得被粘性组头遮挡: ${JSON.stringify(m)}`);
      assert.ok(m.leftInsetPx >= 2, `ArrowDown 第 ${i + 1} 步左侧 2px 焦点阴影环不得被滚动盒裁切: ${JSON.stringify(m)}`);
    }
    for (let i = 0; i < 11; i++) {
      await page.keyboard.press("ArrowUp");
      const m = await measureActiveOcclusion();
      assert.equal(m.maxHeadOverlap, 0, `ArrowUp 第 ${i + 1} 步跨组回滚激活项必须 0px 遮挡: ${JSON.stringify(m)}`);
      assert.ok(m.topInCatalog >= -0.5 && m.bottomMargin >= -0.5, `ArrowUp 第 ${i + 1} 步激活项必须完整处于目录视口内: ${JSON.stringify(m)}`);
      assert.ok(m.leftInsetPx >= 2, `ArrowUp 第 ${i + 1} 步左侧焦点环不得被裁切: ${JSON.stringify(m)}`);
    }
    await page.keyboard.press("Escape");
    await waitFrames();
  });

  await t.test("像素断言3：搜索框 placeholder 440px 与 360px 零截断溢出，且未改动失焦不重建 DOM", async () => {
    const measurePlaceholder = async (vp, density = "default") => {
      await page.setViewportSize(vp);
      await page.evaluate(d => {
        if (d === "default") delete document.documentElement.dataset.density;
        else document.documentElement.dataset.density = d;
      }, density);
      await waitFrames();
      await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
      await waitFrames();
      const info = await page.evaluate(() => {
        const inp = document.querySelector('.model-fb-portal [data-fb-pop-search]');
        const pop = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
        const bar = pop.querySelector(".model-fb-pop-bar");
        const src = pop.querySelector(".model-fb-pop-source");
        const cs = getComputedStyle(inp);
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");
        ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
        const textWidth = ctx.measureText(inp.placeholder).width;
        const padLeft = parseFloat(cs.paddingLeft) || 0;
        const emptyPadRight = parseFloat(cs.paddingRight) || 0;
        const borderX = (parseFloat(cs.borderLeftWidth) || 0) + (parseFloat(cs.borderRightWidth) || 0);
        const innerWidth = inp.getBoundingClientRect().width - borderX - padLeft - emptyPadRight;
        inp.value = "a";
        const filledPadRight = parseFloat(getComputedStyle(inp).paddingRight) || 0;
        inp.value = "";
        return {
          placeholder: inp.placeholder,
          textWidth: Number(textWidth.toFixed(2)),
          innerWidth: Number(innerWidth.toFixed(2)),
          emptyPadRight,
          filledPadRight,
          padLeft,
          popW: pop.offsetWidth,
          barW: bar.offsetWidth,
          srcW: src?.offsetWidth || 0,
          inpW: inp.clientWidth,
        };
      });
      await page.keyboard.press("Escape");
      await waitFrames();
      return info;
    };

    for (const [vp, density] of [
      [{ width: 1440, height: 900 }, "default"],
      [{ width: 1440, height: 900 }, "compact"],
      [{ width: 1440, height: 900 }, "roomy"],
      [{ width: 360, height: 780 }, "default"],
    ]) {
      const info = await measurePlaceholder(vp, density);
      assert.equal(info.placeholder, "搜索提供方或模型名…");
      assert.ok(info.emptyPadRight < info.filledPadRight, `空输入 :placeholder-shown 应释放右侧清空按钮留白: ${JSON.stringify(info)}`);
      assert.ok(info.textWidth <= info.innerWidth, `视口 ${vp.width}x${vp.height} (${density}) placeholder 不得溢出截断: ${JSON.stringify(info)}`);
    }

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.evaluate(() => { delete document.documentElement.dataset.density; });
    await waitFrames();

    // Verify 8a72bfb6 blur-change guard: unchanged [data-model-search] & [data-fb-pop-search] do not rebuild DOM on change
    const unchangedModelSearch = await page.evaluate(() => {
      const inp = document.querySelector("[data-model-search]");
      if (!inp) return false;
      const before = inp;
      inp.dispatchEvent(new Event("change", { bubbles: true }));
      return document.querySelector("[data-model-search]") === before;
    });
    assert.equal(unchangedModelSearch, true, "未改动的模型任务搜索框触发 change 时不得触发冗余 DOM 重建");

    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
    await waitFrames();
    const unchangedPopSearch = await page.evaluate(() => {
      const inp = document.querySelector('.model-fb-portal [data-fb-pop-search]');
      const firstOpt = document.querySelector('.model-fb-portal [data-fb-pop-opt], .model-fb-portal .model-fb-pop-opt');
      inp.dispatchEvent(new Event("change", { bubbles: true }));
      return document.querySelector('.model-fb-portal .model-fb-pop-opt') === firstOpt;
    });
    assert.equal(unchangedPopSearch, true, "未改动的备选弹窗搜索框失焦触发 change 时不得重建目录节点");
    await page.keyboard.press("Escape");
    await waitFrames();
  });

  await t.test("像素断言4：#1 芯片与顺位行智能去重，无重复 · [ASP]... 尾巴且保留异名模型", async () => {
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click();
    await waitFrames();
    const pop = page.locator('.model-fb-portal [data-fb-popover="global"]');
    // Add a provider whose model differs from id (relay-vision) and one whose id ends with :model
    await pop.locator('[data-fb-pop-toggle="relay-vision"]').click();
    await pop.locator('[data-fb-pop-toggle="relay:deepseek-reasoner"]').click();
    await pop.locator('[data-fb-pop-toggle="relay_qwen3-coder"]').click();
    await waitFrames();

    const pinnedNames = await pop.locator("[data-fb-pop-slot] .model-fb-pop-sel-name").allTextContents();
    assert.deepEqual(pinnedNames, [
      "sta1n/[ASP]gemini-4-hydrogen",
      "relay-vision · gpt-4o-video-relay",
      "relay:deepseek-reasoner",
      "relay_qwen3-coder",
    ], `弹窗顺位行应智能去重且保留异名模型后缀: ${JSON.stringify(pinnedNames)}`);

    const chipNames = await page.locator('[data-fb-picker="global"] .model-fb-chip .model-fb-name').allTextContents();
    assert.deepEqual(chipNames, pinnedNames, "外层芯片条文案应与弹窗顺位行一致且无重复后缀");
    assert.equal(pinnedNames[0].includes(" · [ASP]"), false, "#1 芯片绝不可重复拼接 · [ASP]");

    // Clean back to 1 item for next test
    await pop.locator('[data-fallback-chain-action="clear"]').click();
    await pop.locator('[data-fb-pop-toggle="sta1n/[ASP]gemini-4-hydrogen"]').click();
    await page.keyboard.press("Escape");
    await waitFrames();
  });

  await t.test("像素断言5：短视口 (1280x440 / 1280x560) 目录不塌缩且 is-above 增删项零上跳抖动", async () => {
    // Part A: Short viewports must keep catalog >= 96px and foot unclipped
    for (const vp of [{ width: 1280, height: 440 }, { width: 1280, height: 560 }]) {
      await page.setViewportSize(vp);
      await waitFrames();
      const trigger = page.locator('.model-fb-trigger[data-fb-pop-open="global"]');
      await trigger.scrollIntoViewIfNeeded();
      await trigger.click();
      await waitFrames();

      const m = await page.evaluate(() => {
        const pop = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
        const cat = pop.querySelector("[data-fb-pop-catalog]");
        const foot = pop.querySelector(".model-fb-pop-foot");
        const pr = pop.getBoundingClientRect();
        const fr = foot.getBoundingClientRect();
        return {
          vh: window.innerHeight,
          popTop: Number(pr.top.toFixed(1)),
          popBottom: Number(pr.bottom.toFixed(1)),
          popHeight: Number(pr.height.toFixed(1)),
          popScrollH: pop.scrollHeight,
          popClientH: pop.clientHeight,
          catClientH: cat.clientHeight,
          footBottom: Number(fr.bottom.toFixed(1)),
          footHeight: Number(fr.height.toFixed(1)),
        };
      });
      assert.ok(m.catClientH >= 96, `短视口 ${vp.width}x${vp.height} 目录高度必须 >= 96px: ${JSON.stringify(m)}`);
      assert.ok(m.footHeight > 0 && m.footBottom <= m.popBottom + 1.5, `短视口 ${vp.width}x${vp.height} 底栏不得被裁出弹窗底边: ${JSON.stringify(m)}`);
      assert.ok(m.popScrollH <= m.popClientH + 2, `短视口 ${vp.width}x${vp.height} 弹窗内部不得溢出裁切: ${JSON.stringify(m)}`);
      assert.ok(m.popTop >= 0 && m.popBottom <= m.vh + 1, `短视口 ${vp.width}x${vp.height} 弹窗必须在视口内: ${JSON.stringify(m)}`);

      await page.keyboard.press("Escape");
      await waitFrames();
    }

    // Part B: is-above mode add/remove items must keep bottom anchor & top edge rock-solid (zero upward jump)
    await page.setViewportSize({ width: 1440, height: 900 });
    await waitFrames();
    // Reset scroll containers back to top so global trigger returns to its natural lower-half position (y ~ 557px -> is-above)
    const trigPos = await page.evaluate(() => {
      window.scrollTo(0, 0);
      document.documentElement.scrollTop = 0;
      const trig = document.querySelector('.model-fb-trigger[data-fb-pop-open="global"]');
      for (let el = trig?.parentElement; el; el = el.parentElement) {
        if (el.scrollTop) el.scrollTop = 0;
      }
      const nextRect = trig?.getBoundingClientRect();
      return nextRect ? { top: Math.round(nextRect.top), bottom: Math.round(nextRect.bottom) } : null;
    });
    await waitFrames();
    assert.ok(trigPos && trigPos.top >= 500 && trigPos.bottom <= 860, `触发器应位于下半屏以触发 is-above: ${JSON.stringify(trigPos)}`);
    // Click directly at trigger center without auto-scrolling it back to top of viewport
    await page.locator('.model-fb-trigger[data-fb-pop-open="global"]').click({ force: true });
    await waitFrames();
    // Wait for initial open animation (model-pop-in-above) to finish before recording baseline box
    await page.evaluate(async () => {
      const pop = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
      if (pop?.getAnimations) await Promise.all(pop.getAnimations().map(a => a.finished.catch(() => {})));
    });
    await waitFrames();

    const readPopBox = () => page.evaluate(() => {
      const pop = document.querySelector('.model-fb-portal [data-fb-popover="global"]');
      const r = pop.getBoundingClientRect();
      return {
        isAbove: pop.classList.contains("is-above"),
        top: Number(r.top.toFixed(1)),
        bottom: Number(r.bottom.toFixed(1)),
        height: Number(r.height.toFixed(1)),
        scrollH: pop.scrollHeight,
        clientH: pop.clientHeight,
      };
    });

    const baseBox = await readPopBox();
    assert.equal(baseBox.isAbove, true, `下方空间不足时应进入 is-above 模式: ${JSON.stringify(baseBox)}`);
    const pop = page.locator('.model-fb-portal [data-fb-popover="global"]');
    for (const pid of ["syuan_破甲/gemini-3.8-flash-high", "syuan_破甲/gemini-3.1-pro", "南北绿豆4/gpt-5"]) {
      await pop.locator(`[data-fb-pop-toggle="${pid}"]`).click();
      const immediate = await readPopBox();
      await waitFrames();
      const settled = await readPopBox();
      for (const snap of [immediate, settled]) {
        assert.equal(snap.isAbove, true, `增选 ${pid} 不得翻转脱离 is-above: ${JSON.stringify(snap)}`);
        assert.ok(Math.abs(snap.bottom - baseBox.bottom) <= 1, `is-above 增选 ${pid} 底边锚定不得抖动: base=${baseBox.bottom} cur=${snap.bottom}`);
        assert.ok(Math.abs(snap.top - baseBox.top) <= 1, `is-above 增选 ${pid} 顶边不得上跳抖动: base=${baseBox.top} cur=${snap.top}`);
        assert.ok(snap.scrollH <= snap.clientH + 2, `is-above 增选 ${pid} 不得产生裁切溢出: ${JSON.stringify(snap)}`);
      }
    }
    for (let i = 0; i < 3; i++) {
      await pop.locator('[data-fb-pop-slot="1"] [data-fallback-chain-action="remove"]').click();
      const immediate = await readPopBox();
      await waitFrames();
      const settled = await readPopBox();
      for (const snap of [immediate, settled]) {
        assert.equal(snap.isAbove, true, `删项第 ${i + 1} 次不得翻转脱离 is-above: ${JSON.stringify(snap)}`);
        assert.ok(Math.abs(snap.bottom - baseBox.bottom) <= 1, `is-above 删项第 ${i + 1} 次底边锚定不得抖动: base=${baseBox.bottom} cur=${snap.bottom}`);
        assert.ok(Math.abs(snap.top - baseBox.top) <= 1, `is-above 删项第 ${i + 1} 次顶边不得跳动: base=${baseBox.top} cur=${snap.top}`);
      }
    }

    await page.keyboard.press("Escape");
    await waitFrames();
  });

  assert.deepEqual(pageErrors, [], `像素回归套件不应产生 pageerror: ${pageErrors.join("\n")}`);
  assert.deepEqual(consoleErrors, [], `像素回归套件不应产生 console.error: ${consoleErrors.join("\n")}`);
});
