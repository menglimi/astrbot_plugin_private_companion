/* Flagship Token & KV-Cache Dashboard UI Verification Suite
 * Covers:
 *  1. Static architecture & strict placement contracts (0 hardcoded colors,
 *     strictly mounted in #manage/maintenance, NEVER in experience-presets.js).
 *  2. Real Headless Chromium Playwright E2E:
 *     - Friendly empty state
 *     - Rich populated state + 24h / 7d / 30d range switch + race safety
 *     - One-click Chinese cache-miss diagnostics & fingerprint diff expansion
 *     - Task filter interaction
 *     - ALL 6 themes (courtyard, night, dawn, dusk, walnut, contrast)
 *       real rendered WCAG AA >= 4.5:1 contrast audit
 *     - Mobile 390x844 viewport: 0px horizontal overflow & >=44px touch targets
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const test = require("node:test");

let chromium;
try {
  ({chromium} = require("playwright"));
} catch (_) {}

const ROOT = path.resolve(__dirname, "..");
const COTTAGE = path.join(ROOT, "pages", "陪伴小屋");

const ALL_THEMES = ["courtyard", "night", "dawn", "dusk", "walnut", "contrast"];

const EMPTY_SUMMARY = {
  range: "24h",
  totals: {
    calls: 0,
    cache_reported_calls: 0,
    cache_telemetry_coverage: 0,
    input_tokens: 0,
    output_tokens: 0,
    cached_input_tokens: 0,
    cache_creation_tokens: 0,
    reasoning_tokens: 0,
    total_tokens: 0,
    cache_hit_rate: null,
    estimated_saved_input_tokens: 0,
    avg_ttft_ms: null,
    p50_ttft_ms: null,
    p95_ttft_ms: null,
    avg_latency_ms: null,
    p50_latency_ms: null,
    p95_latency_ms: null,
  },
  protocols: [],
  by_task: [],
  by_model: [],
  trend: [],
};

const POPULATED_SUMMARIES = {
  "24h": {
    range: "24h",
    totals: {
      calls: 42,
      cache_reported_calls: 40,
      cache_telemetry_coverage: 95.2,
      input_tokens: 184000,
      output_tokens: 16400,
      cached_input_tokens: 147200,
      cache_creation_tokens: 9600,
      reasoning_tokens: 4200,
      total_tokens: 200400,
      cache_hit_rate: 80.0,
      estimated_saved_input_tokens: 147200,
      avg_ttft_ms: 412,
      p50_ttft_ms: 380,
      p95_ttft_ms: 820,
      avg_latency_ms: 1420,
      p50_latency_ms: 1290,
      p95_latency_ms: 2850,
    },
    protocols: [
      {protocol: "openai", label: "OpenAI 协议", calls: 26},
      {protocol: "anthropic", label: "Anthropic 协议", calls: 10},
      {protocol: "deepseek", label: "DeepSeek 协议", calls: 4},
      {protocol: "gemini", label: "Gemini 协议", calls: 2},
    ],
    by_task: [
      {task_kind: "main_chat", label: "主对话聊天", calls: 24, input_tokens: 132000, output_tokens: 11200, cached_input_tokens: 110880, total_tokens: 143200, cache_hit_rate: 84.0, avg_ttft_ms: 390},
      {task_kind: "decision_laya", label: "Laya 判断决策", calls: 9, input_tokens: 22000, output_tokens: 1400, cached_input_tokens: 16500, total_tokens: 23400, cache_hit_rate: 75.0, avg_ttft_ms: 210},
      {task_kind: "vision", label: "视觉看图理解", calls: 4, input_tokens: 16000, output_tokens: 1800, cached_input_tokens: 9600, total_tokens: 17800, cache_hit_rate: 60.0, avg_ttft_ms: 680},
      {task_kind: "proactive", label: "主动联系与生活", calls: 3, input_tokens: 9000, output_tokens: 1200, cached_input_tokens: 7200, total_tokens: 10200, cache_hit_rate: 80.0, avg_ttft_ms: 450},
      {task_kind: "background", label: "后台任务", calls: 2, input_tokens: 5000, output_tokens: 800, cached_input_tokens: 3020, total_tokens: 5800, cache_hit_rate: 60.4, avg_ttft_ms: 520},
    ],
    by_model: [
      {provider_id: "openai-relay", model_id: "gpt-5.2", protocol: "openai", calls: 26, input_tokens: 130000, output_tokens: 10800, cached_input_tokens: 109200, cache_hit_rate: 84.0, avg_ttft_ms: 380, p95_latency_ms: 2400},
      {provider_id: "claude-direct", model_id: "claude-sonnet-4", protocol: "anthropic", calls: 10, input_tokens: 36000, output_tokens: 3800, cached_input_tokens: 25920, cache_hit_rate: 72.0, avg_ttft_ms: 490, p95_latency_ms: 3100},
      {provider_id: "ds-chat", model_id: "deepseek-chat", protocol: "deepseek", calls: 4, input_tokens: 12000, output_tokens: 1200, cached_input_tokens: 9000, cache_hit_rate: 75.0, avg_ttft_ms: 360, p95_latency_ms: 1900},
      {provider_id: "gem-flash", model_id: "gemini-2.5-flash", protocol: "gemini", calls: 2, input_tokens: 6000, output_tokens: 600, cached_input_tokens: 3080, cache_hit_rate: 51.3, avg_ttft_ms: 420, p95_latency_ms: 1750},
    ],
  },
  "7d": {
    range: "7d",
    totals: {
      calls: 190,
      cache_reported_calls: 178,
      cache_telemetry_coverage: 93.7,
      input_tokens: 820000,
      output_tokens: 72000,
      cached_input_tokens: 451000,
      cache_creation_tokens: 48000,
      reasoning_tokens: 15000,
      total_tokens: 892000,
      cache_hit_rate: 55.0,
      estimated_saved_input_tokens: 451000,
      avg_ttft_ms: 465,
      p50_ttft_ms: 430,
      p95_ttft_ms: 980,
      avg_latency_ms: 1640,
      p50_latency_ms: 1510,
      p95_latency_ms: 3300,
    },
    protocols: [{protocol: "openai", label: "OpenAI 协议", calls: 190}],
    by_task: [
      {task_kind: "main_chat", label: "主对话聊天", calls: 140, input_tokens: 640000, output_tokens: 55000, cached_input_tokens: 364800, total_tokens: 695000, cache_hit_rate: 57.0, avg_ttft_ms: 450},
    ],
    by_model: [
      {provider_id: "openai-relay", model_id: "gpt-5.2", protocol: "openai", calls: 190, input_tokens: 820000, output_tokens: 72000, cached_input_tokens: 451000, cache_hit_rate: 55.0, avg_ttft_ms: 465, p95_latency_ms: 3300},
    ],
  },
  "30d": {
    range: "30d",
    totals: {
      calls: 610,
      cache_reported_calls: 580,
      cache_telemetry_coverage: 95.1,
      input_tokens: 2400000,
      output_tokens: 210000,
      cached_input_tokens: 768000,
      cache_creation_tokens: 120000,
      reasoning_tokens: 34000,
      total_tokens: 2610000,
      cache_hit_rate: 32.0,
      estimated_saved_input_tokens: 768000,
      avg_ttft_ms: 540,
      p50_ttft_ms: 495,
      p95_ttft_ms: 1200,
      avg_latency_ms: 1890,
      p50_latency_ms: 1720,
      p95_latency_ms: 3900,
    },
    protocols: [{protocol: "openai", label: "OpenAI 协议", calls: 610}],
    by_task: [
      {task_kind: "main_chat", label: "主对话聊天", calls: 500, input_tokens: 2000000, output_tokens: 180000, cached_input_tokens: 640000, total_tokens: 2180000, cache_hit_rate: 32.0, avg_ttft_ms: 530},
    ],
    by_model: [
      {provider_id: "openai-relay", model_id: "gpt-5.2", protocol: "openai", calls: 610, input_tokens: 2400000, output_tokens: 210000, cached_input_tokens: 768000, cache_hit_rate: 32.0, avg_ttft_ms: 540, p95_latency_ms: 3900},
    ],
  },
};

const POPULATED_DIAGNOSE = {
  inspected_calls: 30,
  cache_reported_calls: 28,
  healthy_hit_calls: 24,
  miss_count: 3,
  overall_cache_hit_rate: 62.5,
  ttl_seconds: 300,
  health: {
    status: "watch",
    score: 63,
    verdict: "缓存命中率居中（62.5%），主要波动来自「系统提示词（Zone A）前缀变动」",
    summary_hint: "检测到系统提示词前缀哈希发生变化，建议将动态片段移至消息末尾，保持系统前缀字节级稳定。",
  },
  cause_counts: [
    {code: "zone_a_changed", label: "系统提示词（Zone A）前缀变动", severity: "high", count: 1},
    {code: "tools_changed", label: "工具声明列表发生抖动", severity: "high", count: 1},
    {code: "ttl_expired", label: "间隔超过缓存 TTL 自然冷却过期", severity: "info", count: 1},
  ],
  events: [
    {
      event_id: "ev-miss-1",
      ts: "2026-12-26T13:55:00Z",
      session_key: "sess-a",
      task_kind: "main_chat",
      task_label: "主对话聊天",
      provider_id: "openai-relay",
      model_id: "gpt-5.2",
      protocol: "openai",
      input_tokens: 5400,
      cached_input_tokens: 320,
      cache_hit_rate: 5.9,
      prev_cache_hit_rate: 84.0,
      hit_rate_delta: -78.1,
      gap_seconds: 22.4,
      causes: [
        {
          code: "zone_a_changed",
          label: "系统提示词（Zone A）前缀变动",
          severity: "high",
          hint: "检测到系统提示词前缀哈希发生变化，建议将动态片段移至消息末尾，保持系统前缀字节级稳定。",
        },
        {
          code: "tools_changed",
          label: "工具声明列表发生抖动",
          severity: "high",
          hint: "发送给模型的工具声明集合或顺序发生了增删重排，建议保持固定工具表与稳定排序。",
        },
      ],
      primary_cause: {
        code: "zone_a_changed",
        label: "系统提示词（Zone A）前缀变动",
        severity: "high",
        hint: "检测到系统提示词前缀哈希发生变化，建议将动态片段移至消息末尾，保持系统前缀字节级稳定。",
      },
      fingerprints: {
        has_prev: true,
        changed_fields: ["zone_a_hash", "tools_hash"],
        prev: {
          zone_a_hash: "1111aaaa2222bbbb",
          tools_hash: "3333cccc4444dddd",
          zone_b_prefix_hash: "5555eeee6666ffff",
          provider_id: "openai-relay",
          model_id: "gpt-5.2",
          prompt_cache_key_present: true,
        },
        curr: {
          zone_a_hash: "9999aaaa8888bbbb",
          tools_hash: "7777cccc6666dddd",
          zone_b_prefix_hash: "5555eeee6666ffff",
          provider_id: "openai-relay",
          model_id: "gpt-5.2",
          prompt_cache_key_present: true,
        },
      },
    },
    {
      event_id: "ev-miss-2",
      ts: "2026-12-26T13:30:00Z",
      session_key: "sess-a",
      task_kind: "main_chat",
      task_label: "主对话聊天",
      provider_id: "openai-relay",
      model_id: "gpt-5.2",
      protocol: "openai",
      input_tokens: 4800,
      cached_input_tokens: 0,
      cache_hit_rate: 0.0,
      prev_cache_hit_rate: 82.0,
      hit_rate_delta: -82.0,
      gap_seconds: 640.0,
      causes: [
        {
          code: "ttl_expired",
          label: "间隔超过缓存 TTL 自然冷却过期",
          severity: "info",
          hint: "距离上一轮调用已超过服务端 KV 缓存保活窗口，属于正常的自然冷却；连续对话的下一轮将自动恢复命中。",
        },
      ],
      primary_cause: {
        code: "ttl_expired",
        label: "间隔超过缓存 TTL 自然冷却过期",
        severity: "info",
        hint: "距离上一轮调用已超过服务端 KV 缓存保活窗口，属于正常的自然冷却；连续对话的下一轮将自动恢复命中。",
      },
      fingerprints: {
        has_prev: true,
        changed_fields: [],
        prev: {
          zone_a_hash: "1111aaaa2222bbbb",
          tools_hash: "3333cccc4444dddd",
          zone_b_prefix_hash: "5555eeee6666ffff",
          provider_id: "openai-relay",
          model_id: "gpt-5.2",
          prompt_cache_key_present: true,
        },
        curr: {
          zone_a_hash: "1111aaaa2222bbbb",
          tools_hash: "3333cccc4444dddd",
          zone_b_prefix_hash: "5555eeee6666ffff",
          provider_id: "openai-relay",
          model_id: "gpt-5.2",
          prompt_cache_key_present: true,
        },
      },
    },
  ],
};

const POPULATED_RECENT = {
  all: {
    task: "all",
    total: 3,
    items: [
      {event_id: "r1", ts: "2026-12-26T13:58:00Z", task_kind: "main_chat", task_label: "主对话聊天", provider_id: "openai-relay", model_id: "gpt-5.2", protocol: "openai", input_tokens: 5100, output_tokens: 340, cached_input_tokens: 4300, cache_hit_rate: 84.3, ttft_ms: 360},
      {event_id: "r2", ts: "2026-12-26T13:57:00Z", task_kind: "decision_laya", task_label: "Laya 判断决策", provider_id: "openai-relay", model_id: "gpt-5.2", protocol: "openai", input_tokens: 2400, output_tokens: 110, cached_input_tokens: 1800, cache_hit_rate: 75.0, ttft_ms: 195},
      {event_id: "r3", ts: "2026-12-26T13:55:00Z", task_kind: "vision", task_label: "视觉看图理解", provider_id: "gem-flash", model_id: "gemini-2.5-flash", protocol: "gemini", input_tokens: 3200, output_tokens: 280, cached_input_tokens: 1920, cache_hit_rate: 60.0, ttft_ms: 610},
    ],
  },
  decision_laya: {
    task: "decision_laya",
    total: 1,
    items: [
      {event_id: "r2", ts: "2026-12-26T13:57:00Z", task_kind: "decision_laya", task_label: "Laya 判断决策", provider_id: "openai-relay", model_id: "gpt-5.2", protocol: "openai", input_tokens: 2400, output_tokens: 110, cached_input_tokens: 1800, cache_hit_rate: 75.0, ttft_ms: 195},
    ],
  },
};

function startFixtureServer() {
  const tokensCss = fs.readFileSync(path.join(COTTAGE, "tokens.css"), "utf8");
  const themeSkinsCss = fs.readFileSync(path.join(COTTAGE, "theme-skins.css"), "utf8");
  const panelCss = fs.readFileSync(path.join(COTTAGE, "token-cache-panel.css"), "utf8");
  const panelJs = fs.readFileSync(path.join(COTTAGE, "token-cache-panel.js"), "utf8");

  const html = `<!doctype html>
<html lang="zh-CN" data-theme="courtyard" data-theme-ready="" data-room-ready="" data-radius="standard" data-density="standard" data-type-scale="m" data-motion="full">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Token Cache Dashboard Fixture</title>
  <style>
    ${tokensCss}
    ${themeSkinsCss}
    body { margin: 0; padding: 12px; background: var(--t-canvas); color: var(--t-text); font-family: system-ui, "Microsoft YaHei", sans-serif; }
    .maintenance-page { max-width: 1080px; margin: 0 auto; min-width: 0; }
    ${panelCss}
  </style>
</head>
<body>
  <main class="maintenance-page" data-cache-surface="telemetry">
    <div id="cacheSurfaceSwitch" class="tcd-surface-switch" role="group" aria-label="缓存诊断视图切换">
      <button type="button" class="tcd-surface-btn" data-cache-surface-btn="telemetry" aria-pressed="true">四协议全链路缓存体检</button>
      <button type="button" class="tcd-surface-btn" data-cache-surface-btn="ledger" aria-pressed="false">V2 角色缓存账本</button>
    </div>
    <section id="tokenCacheDashboardWorkspace" class="maint-token-cache-workspace" aria-label="Token 与缓存诊断仪表盘"></section>
  </main>
  <script>${panelJs}</script>
</body>
</html>`;

  const server = http.createServer((req, res) => {
    res.writeHead(200, {"Content-Type": "text/html; charset=utf-8"});
    res.end(html);
  });

  return new Promise(resolve => {
    server.listen(0, "127.0.0.1", () => {
      const {port} = server.address();
      resolve({
        url: `http://127.0.0.1:${port}/`,
        close: () => new Promise(done => server.close(done)),
      });
    });
  });
}

test("静态契约：零硬编码色值、严格挂载在 #manage/maintenance 且绝不进入 experience-presets.js", () => {
  const cssRaw = fs.readFileSync(path.join(COTTAGE, "token-cache-panel.css"), "utf8");
  const css = cssRaw.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/, "token-cache-panel.css 不得包含硬编码 hex 色值");
  assert.doesNotMatch(css, /\b(?:rgba?|hsla?)\(/, "token-cache-panel.css 不得包含硬编码 rgb/hsl 色值");
  assert.doesNotMatch(css, /\.tcd-notice-info\b/, "不得保留未使用的死 CSS .tcd-notice-info");

  const js = fs.readFileSync(path.join(COTTAGE, "token-cache-panel.js"), "utf8");
  assert.doesNotMatch(js, /#[0-9a-fA-F]{3,8}\b/, "token-cache-panel.js 不得硬编码色值");

  const expPresetsJs = fs.readFileSync(path.join(COTTAGE, "experience-presets.js"), "utf8");
  assert.doesNotMatch(expPresetsJs, /tokenCache|token-cache|TokenCache/i, "不得挂载到灵动升级 (experience-presets.js)");

  const indexHtml = fs.readFileSync(path.join(COTTAGE, "index.html"), "utf8");
  assert.match(indexHtml, /data-route-bundle="maintenance"[^>]*>[^<]*.*token-cache-panel\.js\?v=[0-9a-f]{12}/);

  const cssSources = JSON.parse(fs.readFileSync(path.join(COTTAGE, "css-sources.json"), "utf8"));
  assert.ok(cssSources.includes("token-cache-panel.css"));

  const appJs = fs.readFileSync(path.join(COTTAGE, "app.js"), "utf8");
  assert.match(appJs, /id="tokenCacheDashboardWorkspace"/);
  assert.match(appJs, /id="cacheSurfaceSwitch"/);
  assert.match(appJs, /CompanionTokenCachePanel\?\.mount/);
  assert.match(appJs, /CompanionTokenCachePanel\?\.setView/);
  assert.doesNotMatch(appJs, /tokenCacheHost\.hidden=!\(view==='cache'\|\|view==='efficiency'\)/, "efficiency 子视图不得堆叠无关的 Token 与缓存仪表盘");

  const searchEngineJs = fs.readFileSync(path.join(COTTAGE, "search-engine.js"), "utf8");
  assert.match(searchEngineJs, /maintenance_token_cache_dashboard/, "search-engine.js 必须注册冷启动搜索条目");

  const productJs = fs.readFileSync(path.join(COTTAGE, "product-page.js"), "utf8");
  assert.match(productJs, /token_cache_request_invalid:/);
  assert.match(productJs, /token_cache_unavailable:/);
});

test("真实 Chromium Playwright：空态 + 富数据 + 24h/7d/30d 切换 + 一键缓存体检 + 六套主题 WCAG AA >=4.5:1 + 390x844 零溢出与 >=44px 触控", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const fixture = await startFixtureServer();
  t.after(fixture.close);

  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
  });
  t.after(() => browser.close());

  const page = await browser.newPage({viewport: {width: 1280, height: 900}});
  page.setDefaultTimeout(10000);
  const pageErrors = [];
  page.on("pageerror", err => pageErrors.push(err.message));

  await page.goto(fixture.url, {waitUntil: "domcontentloaded"});

  // --- 1. Empty State ---
  await page.evaluate(emptySummary => {
    window.__requests = [];
    window.CompanionProduct = {
      async request(method, reqPath, query) {
        window.__requests.push({method, reqPath, query: query || {}});
        if (reqPath === "maintenance/token-cache/summary") return emptySummary;
        if (reqPath === "maintenance/token-cache/recent") return {task: "all", total: 0, items: []};
        if (reqPath === "maintenance/token-cache/diagnose") return {inspected_calls: 0, miss_count: 0, health: {status: "idle", verdict: "尚未采集到可体检的调用样本", summary_hint: "发一条消息后即可体检"}, cause_counts: [], events: []};
        throw new Error("unexpected " + reqPath);
      },
    };
    window.CompanionTokenCachePanel.mount(document.getElementById("tokenCacheDashboardWorkspace"), {view: "cache"});
  }, EMPTY_SUMMARY);

  await page.locator("[data-tcd-empty]").waitFor();
  const emptyText = await page.locator("[data-tcd-empty]").innerText();
  assert.match(emptyText, /还没有新的调用记录，发一条消息后这里会自动亮起/);

  // --- 2. Rich Populated State + 24h / 7d / 30d + Diagnose + Task Filter ---
  await page.evaluate(({summaries, diag, recent}) => {
    window.__requests = [];
    window.CompanionProduct = {
      async request(method, reqPath, query) {
        window.__requests.push({method, reqPath, query: query || {}});
        if (reqPath === "maintenance/token-cache/summary") return summaries[query?.range || "24h"];
        if (reqPath === "maintenance/token-cache/diagnose") return diag;
        if (reqPath === "maintenance/token-cache/recent") return recent[query?.task || "all"] || recent.all;
        throw new Error("unexpected " + reqPath);
      },
    };
    window.CompanionTokenCachePanel.mount(document.getElementById("tokenCacheDashboardWorkspace"), {view: "cache"});
  }, {summaries: POPULATED_SUMMARIES, diag: POPULATED_DIAGNOSE, recent: POPULATED_RECENT});

  await page.locator("[data-tcd-hero]").waitFor();
  assert.equal(await page.locator("[data-tcd-hit-rate]").innerText(), "80.0%");
  assert.equal(await page.locator("[data-tcd-ring-card]").getAttribute("data-tier"), "high");

  const panelText = await page.locator("[data-tcd-panel]").innerText();
  assert.match(panelText, /主对话聊天/);
  assert.match(panelText, /Laya 判断决策/);
  assert.match(panelText, /视觉看图理解/);
  assert.equal(await page.locator(".tcd-metric-sep").first().getAttribute("aria-hidden"), "true", "装饰性分隔符 / 必须标注 aria-hidden=\"true\"");
  assert.match(panelText, /主动联系与生活/);
  assert.match(panelText, /后台任务/);
  assert.match(panelText, /gpt-5\.2/);
  assert.match(panelText, /claude-sonnet-4/);

  // Switch to 7d (medium tier 55.0%) & verify range-scoped recent request
  await page.locator('[data-tcd-range="7d"]').click();
  await page.waitForFunction(() => document.querySelector("[data-tcd-hit-rate]")?.textContent?.trim() === "55.0%");
  assert.equal(await page.locator("[data-tcd-ring-card]").getAttribute("data-tier"), "medium");
  const recent7dReq = await page.evaluate(() =>
    (window.__requests || []).find(r => r.reqPath === "maintenance/token-cache/recent" && r.query.range === "7d")
  );
  assert.ok(recent7dReq, "recent 请求必须随 7d 窗口同步传递 range 参数");
  assert.equal(recent7dReq.query.limit, 15, "recent 请求条数应与展示上限一致");

  // Verify WAI-ARIA APG tablist keyboard navigation (ArrowRight -> 30d, Home -> 24h)
  const tab7d = page.locator('[role="tab"][data-tcd-range="7d"]');
  assert.equal(await tab7d.getAttribute("aria-controls"), "tcd-range-tabpanel");
  assert.equal(await tab7d.getAttribute("tabindex"), "0");
  await tab7d.focus();
  await page.keyboard.press("ArrowRight");
  await page.waitForFunction(() => document.querySelector("[data-tcd-hit-rate]")?.textContent?.trim() === "32.0%");
  assert.equal(await page.locator("[data-tcd-ring-card]").getAttribute("data-tier"), "low");
  assert.equal(await page.locator('#tcd-range-tabpanel[role="tabpanel"]').getAttribute("aria-labelledby"), "tcd-range-tab-30d");

  // Switch back to 24h via Home key (high tier 80.0%)
  await page.locator('[role="tab"][data-tcd-range="30d"]').focus();
  await page.keyboard.press("Home");
  await page.waitForFunction(() => document.querySelector("[data-tcd-hit-rate]")?.textContent?.trim() === "80.0%");
  const covText = await page.locator("[data-tcd-coverage-note]").innerText();
  assert.match(covText, /未上报 4\.8%/, "未达到 100% 覆盖时应清晰标出未上报缓存占比而不稀释真实命中率");

  // One-click diagnose
  await page.locator("[data-tcd-diagnose]").click();
  await page.locator("[data-tcd-verdict]").waitFor();
  const diagText = await page.locator("[data-tcd-diag-card]").innerText();
  assert.match(diagText, /系统提示词（Zone A）前缀变动/);
  assert.match(diagText, /工具声明列表发生抖动/);
  assert.match(diagText, /间隔超过缓存 TTL 自然冷却过期/);

  // Expand fingerprint diff <details>
  const firstSummary = page.locator(".tcd-fp-details summary").first();
  await firstSummary.click();
  const fpGridText = await page.locator(".tcd-fp-grid").first().innerText();
  assert.match(fpGridText, /1111aaaa2222bbbb → 9999aaaa8888bbbb/);
  assert.match(fpGridText, /3333cccc4444dddd → 7777cccc6666dddd/);

  // Filter recent by task & verify stale error recovery clears .tcd-notice
  await page.evaluate(() => {
    window.__failNextRecent = true;
    const orig = window.CompanionProduct.request;
    window.CompanionProduct.request = async function (method, reqPath, query) {
      if (reqPath === "maintenance/token-cache/recent" && window.__failNextRecent) {
        window.__failNextRecent = false;
        throw Object.assign(new Error("temporary error"), {code: "token_cache_unavailable"});
      }
      return orig.call(this, method, reqPath, query);
    };
  });
  await page.locator('[data-tcd-recent-task="vision"]').click();
  await page.locator("[data-tcd-notice]").waitFor();

  // Recovery on next filter click MUST clear stale error notice
  await page.locator('[data-tcd-recent-task="decision_laya"]').click();
  await page.waitForFunction(() => {
    const reqs = window.__requests || [];
    return (
      !document.querySelector("[data-tcd-notice]")
      && reqs.some(r => r.reqPath === "maintenance/token-cache/recent" && r.query.task === "decision_laya" && r.query.range === "24h")
    );
  });

  // --- 3. ALL 6 Themes Real Rendered WCAG AA (>= 4.5:1) Contrast Audit ---
  // Audit BOTH primary populated state AND degraded/low/medium/error-notice states!
  const runContrastAudit = async (extraSelectors = []) => page.evaluate(({themes, extra}) => {
    function parseRgba(str) {
      const m = String(str || "").match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
      if (!m) return null;
      return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
    }
    function blend(fg, bg) {
      const a = fg[3];
      return [
        fg[0] * a + bg[0] * (1 - a),
        fg[1] * a + bg[1] * (1 - a),
        fg[2] * a + bg[2] * (1 - a),
        1,
      ];
    }
    function effectiveBg(el) {
      const layers = [];
      let cur = el;
      while (cur && cur.nodeType === 1) {
        const bg = parseRgba(getComputedStyle(cur).backgroundColor);
        if (bg && bg[3] > 0) layers.push(bg);
        cur = cur.parentElement;
      }
      let acc = [255, 255, 255, 1];
      for (let i = layers.length - 1; i >= 0; i--) acc = blend(layers[i], acc);
      return acc;
    }
    function luminance([r, g, b]) {
      const ch = v => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      };
      return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
    }
    function ratio(fg, bg) {
      const l1 = luminance(fg);
      const l2 = luminance(bg);
      return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    }

    const baseSelectors = [
      ".tcd-surface-btn[aria-pressed='true']",
      ".tcd-surface-btn[aria-pressed='false']",
      ".tcd-eyebrow",
      ".tcd-title",
      ".tcd-subtitle",
      ".tcd-range-btn[aria-selected='true']",
      ".tcd-btn.is-primary",
      ".tcd-ring-value",
      ".tcd-tier-pill",
      ".tcd-kpi-label",
      ".tcd-kpi-badge",
      ".tcd-kpi-value",
      ".tcd-hit-pill[data-tier='high']",
      ".tcd-hit-pill[data-tier='medium']",
      ".tcd-task-chip",
      ".tcd-task-filter",
      ".tcd-task-filter[aria-pressed='true']",
      ".tcd-task-filter[data-empty='true']",
      ".tcd-filter-count",
      ".tcd-recent-proto",
      ".tcd-metric-sep",
      ".tcd-verdict strong",
      ".tcd-cause-chip[data-severity='high']",
      ".tcd-cause-chip[data-severity='info']",
      ".tcd-fp-details summary",
      ".tcd-fp-cell.is-changed code",
    ];
    const selectors = extra.length ? extra : baseSelectors;

    const failures = [];
    const checked = {};
    document.documentElement.classList.add("is-theme-switching");
    for (const theme of themes) {
      document.documentElement.dataset.theme = theme;
      void document.body.offsetHeight;
      checked[theme] = 0;
      for (const sel of selectors) {
        const el = document.querySelector(sel);
        if (!el) continue;
        const fgRaw = parseRgba(getComputedStyle(el).color);
        if (!fgRaw) continue;
        const bg = effectiveBg(el);
        const fg = fgRaw[3] < 1 ? blend(fgRaw, bg) : fgRaw;
        const cr = ratio(fg, bg);
        checked[theme] += 1;
        if (cr < 4.5) {
          failures.push(`${theme} | ${sel} -> ${cr.toFixed(2)}:1 (fg=${fgRaw.join(",")}, bg=${bg.map(Math.round).join(",")})`);
        }
      }
    }
    document.documentElement.dataset.theme = "courtyard";
    document.documentElement.classList.remove("is-theme-switching");
    return {failures, checked};
  }, {themes: ALL_THEMES, extra: extraSelectors});

  const contrastAudit = await runContrastAudit();
  for (const theme of ALL_THEMES) {
    assert.ok(contrastAudit.checked[theme] >= 14, `theme ${theme} checked too few elements`);
  }
  assert.deepEqual(contrastAudit.failures, [], "WCAG AA >= 4.5:1 对比度失败:\n" + contrastAudit.failures.join("\n"));

  // Audit low tier (30d) + degraded verdict + medium severity chip + error notice across ALL 6 themes
  await page.evaluate(summary30d => {
    let failRecent = false;
    window.CompanionProduct = {
      async request(method, reqPath) {
        if (reqPath === "maintenance/token-cache/summary") return summary30d;
        if (reqPath === "maintenance/token-cache/recent") {
          if (failRecent) throw Object.assign(new Error("offline"), {code: "token_cache_unavailable"});
          return {task: "all", total: 1, items: [{event_id: "r-low", ts: "2026-12-28T10:00:00Z", task_kind: "main_chat", model_id: "gpt-5.2", protocol: "openai", input_tokens: 5000, output_tokens: 200, cached_input_tokens: 500, cache_hit_rate: 10.0}]};
        }
        if (reqPath === "maintenance/token-cache/diagnose") {
          failRecent = true;
          return {
            inspected_calls: 20,
            cache_reported_calls: 18,
            healthy_hit_calls: 2,
            miss_count: 1,
            overall_cache_hit_rate: 22.0,
            ttl_seconds: 300,
            health: {
              status: "degraded",
              score: 22,
              verdict: "缓存命中率偏低（22.0%），首要根因：未传递或未启用 prompt_cache_key",
              summary_hint: "请确认 OpenAI 渠道已启用 prompt_cache_key。",
            },
            cause_counts: [
              {code: "missing_prompt_cache_key", label: "未传递或未启用 prompt_cache_key", severity: "medium", count: 5},
            ],
            events: [
              {
                event_id: "ev-low-1",
                ts: "2026-12-28T10:00:00Z",
                session_key: "sess-low",
                task_kind: "main_chat",
                task_label: "主对话聊天",
                provider_id: "oai-relay",
                model_id: "gpt-5.2",
                protocol: "openai",
                input_tokens: 5000,
                cached_input_tokens: 500,
                cache_hit_rate: 10.0,
                causes: [
                  {code: "missing_prompt_cache_key", label: "未传递或未启用 prompt_cache_key", severity: "medium", hint: "建议开启 prompt_cache_key。"},
                ],
                primary_cause: {code: "missing_prompt_cache_key", label: "未传递或未启用 prompt_cache_key", severity: "medium", hint: "建议开启 prompt_cache_key。"},
                fingerprints: {has_prev: true, changed_fields: ["prompt_cache_key_present"], prev: {}, curr: {}},
              },
            ],
          };
        }
        throw new Error("unexpected " + reqPath);
      },
    };
    window.CompanionTokenCachePanel.mount(document.getElementById("tokenCacheDashboardWorkspace"), {view: "cache"});
  }, POPULATED_SUMMARIES["30d"]);
  await page.waitForFunction(() => document.querySelector("[data-tcd-ring-card]")?.getAttribute("data-tier") === "low");
  await page.locator("[data-tcd-diagnose]").click();
  await page.locator('.tcd-verdict[data-status="degraded"]').waitFor();
  await page.locator('[data-tcd-recent-task="main_chat"]').click();
  await page.locator("[data-tcd-notice]").waitFor();

  const degradedSelectors = [
    ".tcd-ring-card[data-tier='low'] .tcd-ring-value",
    ".tcd-tier-pill[data-tier='low']",
    ".tcd-hit-pill[data-tier='low']",
    ".tcd-cause-chip[data-severity='medium']",
    ".tcd-verdict[data-status='degraded'] strong",
    ".tcd-verdict[data-status='degraded'] p",
    ".tcd-notice",
  ];
  const degradedAudit = await runContrastAudit(degradedSelectors);
  for (const theme of ALL_THEMES) {
    assert.equal(degradedAudit.checked[theme], degradedSelectors.length, `theme ${theme} must audit all low/medium/degraded/notice selectors`);
  }
  assert.deepEqual(degradedAudit.failures, [], "low/medium/degraded/.tcd-notice WCAG AA >= 4.5:1 对比度失败:\n" + degradedAudit.failures.join("\n"));

  // Restore populated 24h view for layout & touch-target audit
  await page.evaluate(({summaries, diag, recent}) => {
    window.CompanionProduct = {
      async request(method, reqPath, query) {
        if (reqPath === "maintenance/token-cache/summary") return summaries[query?.range || "24h"];
        if (reqPath === "maintenance/token-cache/diagnose") return diag;
        if (reqPath === "maintenance/token-cache/recent") return recent[query?.task || "all"] || recent.all;
        throw new Error("unexpected " + reqPath);
      },
    };
    window.CompanionTokenCachePanel.mount(document.getElementById("tokenCacheDashboardWorkspace"), {view: "cache"});
  }, {summaries: POPULATED_SUMMARIES, diag: POPULATED_DIAGNOSE, recent: POPULATED_RECENT});
  await page.waitForFunction(() => document.querySelector("[data-tcd-hit-rate]")?.textContent?.trim() === "80.0%");
  await page.locator("[data-tcd-diagnose]").click();
  await page.locator("[data-tcd-verdict]").waitFor();

  // --- 4. Dual Desktop (1440x900 & 1920x1080) + Mobile (360x800 & 390x844) Layout & Zero-Void Audit ---
  const medianBadgeText = await page.locator(".tcd-kpi-badge").first().innerText();
  assert.equal(medianBadgeText.trim(), "中位", "模型往返耗时 KPI 必须显式标注「中位」");

  for (const vp of [
    {width: 1440, height: 900, mobile: false},
    {width: 1920, height: 1080, mobile: false},
    {width: 390, height: 844, mobile: true},
    {width: 360, height: 800, mobile: true},
  ]) {
    await page.setViewportSize({width: vp.width, height: vp.height});
    await page.waitForTimeout(40);

    const metrics = await page.evaluate(isMobile => {
      const overflow = document.documentElement.scrollWidth - window.innerWidth;
      const headCopy = document.querySelector(".tcd-head-copy")?.getBoundingClientRect();
      const controls = document.querySelector(".tcd-controls")?.getBoundingClientRect();
      const diagCopy = document.querySelector(".tcd-diag-head-copy")?.getBoundingClientRect();
      const diagBtn = document.querySelector("[data-tcd-diagnose]")?.getBoundingClientRect();
      const filterBtns = Array.from(document.querySelectorAll(".tcd-task-filter"));
      const filterTops = [...new Set(filterBtns.map(b => Math.round(b.getBoundingClientRect().top)))];
      const headGap = headCopy && controls ? Math.round(controls.top - headCopy.bottom) : 0;
      const diagGap = diagCopy && diagBtn ? Math.round(diagBtn.top - diagCopy.bottom) : 0;
      const interactiveSelectors = [
        ".tcd-range-btn",
        "[data-tcd-refresh]",
        "[data-tcd-diagnose]",
        ".tcd-task-row",
        ".tcd-task-filter",
        ".tcd-fp-details summary",
      ];
      const undersized = [];
      let count = 0;
      for (const sel of interactiveSelectors) {
        for (const el of document.querySelectorAll(sel)) {
          const rect = el.getBoundingClientRect();
          if (rect.width === 0 && rect.height === 0) continue;
          count += 1;
          if (rect.height < 43.5) {
            undersized.push(`${sel} (${el.textContent.trim().slice(0, 20)}) height=${rect.height.toFixed(1)}px`);
          }
        }
      }
      return {
        isMobile,
        overflow,
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
        headCopyH: headCopy ? Math.round(headCopy.height) : 0,
        headGap,
        diagCopyH: diagCopy ? Math.round(diagCopy.height) : 0,
        diagGap,
        filterRowCount: filterTops.length,
        count,
        undersized,
      };
    }, vp.mobile);

    assert.equal(metrics.overflow, 0, `${vp.width}x${vp.height} horizontal overflow: scrollWidth=${metrics.scrollWidth} > innerWidth=${metrics.innerWidth}`);
    assert.equal(metrics.filterRowCount, 1, `${vp.width}x${vp.height} filter pill rail must stay single-row, got ${metrics.filterRowCount} rows`);
    assert.ok(metrics.count >= 10, "Should verify >=10 interactive touch controls");
    assert.deepEqual(metrics.undersized, [], `${vp.width}x${vp.height} touch targets < 44px:\n` + metrics.undersized.join("\n"));
    if (vp.mobile) {
      assert.ok(metrics.headGap <= 32, `Mobile ${vp.width}x${vp.height} hero header vertical void detected: headGap=${metrics.headGap}px`);
      assert.ok(metrics.headCopyH <= 165, `Mobile ${vp.width}x${vp.height} hero header copy stretched: headCopyH=${metrics.headCopyH}px`);
      assert.ok(metrics.diagGap <= 32, `Mobile ${vp.width}x${vp.height} diagnose card vertical void detected: diagGap=${metrics.diagGap}px`);
      assert.ok(metrics.diagCopyH <= 130, `Mobile ${vp.width}x${vp.height} diagnose copy stretched: diagCopyH=${metrics.diagCopyH}px`);
    }
  }

  assert.deepEqual(pageErrors, [], "Unexpected runtime pageerrors: " + pageErrors.join("; "));
});
