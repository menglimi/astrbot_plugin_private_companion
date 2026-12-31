/* CEP v2.5 Dynamic Declarative Slot Renderer & Honest Extension Diagnostics Test Suite.
 *
 * Covers:
 *   1. Static hygiene: ZERO hardcoded plugin IDs in production renderer/CSS/auth,
 *      ZERO hardcoded hex/rgb/hsl colors, ZERO backdrop-filter, 5-tier concentric radii,
 *      css-sources.json / subpages-bundle.css / index.html / page-build.json exact sync;
 *   2. Node VM unit tests: forward-compatible schema normalization, secret field defense,
 *      graceful 404/501 degradation, empty-slot invisibility, diagnostics worst-status sorting;
 *   3. Real Headless Chromium Playwright E2E:
 *      - installed = false (empty [] & 404): host.hidden === true, innerHTML === "", 0px height,
 *        0 ghost controls across laya_center, smart_upgrade, performance_tuning, and diagnostics;
 *      - installed = true (mocked ext_demo_alpha & ext_demo_beta extensions): renders bool,
 *        enum, select, number (bounded slider+input & unbounded wide input), text, tags, Laya head
 *        tags, version badges, optimistic POST cep/contributions/patch save, clean rollback +
 *        Chinese error toast on server error, honest values_error alert;
 *      - Honest Extension Health & Diagnostics badges inside #cepAuthorizationWorkspace:
 *        ready (sage green), needs_authorization (amber + Chinese missing caps + 1-click grant),
 *        error & incompatible (crimson + exact Chinese reason, never fake green), and HTTP 500 error banner;
 *      - Contrast & Mobile Checks: WCAG AA >= 4.5:1 across courtyard (light) & night (dark)
 *        (plus dawn, dusk, walnut, contrast), 390x844 mobile 0px overflow & >= 44px touch targets.
 */
"use strict";

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");

const RENDERER_JS = readPage("cep-slot-renderer.js");
const RENDERER_CSS = readPage("cep-slot-renderer.css");
const AUTH_JS = readPage("cep-authorization.js");
const CAP_SLOTS_JS = readPage("cep-capability-slots.js");
const APP_JS = readPage("app.js");
const LAYA_JS = readPage("laya-control-center.js");
const EXP_JS = readPage("experience-presets.js");
const SETUP_JS = readPage("setup-guide.js");
const MAINT_JS = readPage("maintenance-page.js");
const TUNING_JS = readPage("tuning-page.js");
const INDEX_HTML = readPage("index.html");
const CSS_SOURCES = JSON.parse(readPage("css-sources.json"));
const PAGE_BUILD = JSON.parse(readPage("page-build.json"));

let chromium;
try { ({ chromium } = require("playwright")); }
catch (err) { if (err.code !== "MODULE_NOT_FOUND") throw err; }

function buildSampleContributions() {
  return {
    laya_center: [
      {
        contribution_id: "ext_demo_alpha:laya_center:game_decisions",
        schema_version: "cep.contribution.v2.5",
        extension_id: "ext_demo_alpha",
        display_name: "示例扩展甲",
        slot: "laya_center",
        section_id: "game_decisions",
        title: "对局语义决策与主动邀玩",
        description: "复用小屋统一 Laya 决策代理，控制游戏内搭话与主动邀玩门槛。",
        order: 10,
        version: "0.20.1",
        icon: "gamepad-2",
        laya_heads: ["game_proactive_gate", "game_banter_tone"],
        tags: ["107 款桌游", "共享 Laya"],
        readonly: false,
        values_error: false,
        error_message_zh: "",
        future_unknown_meta: { keep_ignoring: true },
        fields: [
          {
            key: "proactive_invite_laya",
            type: "bool",
            label: "启用 Laya 主动邀玩门控",
            description: "结合当前作息与聊天气氛，仅在合适时机发出开局邀请。",
            default: true,
            laya_head: "game_proactive_gate",
            badge: "推荐",
          },
          {
            key: "decision_engine",
            type: "enum",
            label: "对局决策引擎",
            description: "选择由小屋 Laya 代理判定，或回退至零延迟本地规则。",
            default: "auto_jev",
            options: [
              { value: "auto_jev", label: "优先 Laya 代理", description: "通过 CEP v2.5 decision.infer 复用小屋 Laya 连接。" },
              { value: "rules_only", label: "仅本地规则", description: "零模型调用，仅按规则判定。" },
            ],
          },
          {
            key: "commentary_style",
            type: "select",
            label: "观战解说风格",
            description: "控制对局中角色的解说与吐槽语气。",
            default: "warm",
            options: [
              { value: "warm", label: "温柔鼓励" },
              { value: "playful", label: "轻快调侃" },
              { value: "calm", label: "沉稳复盘" },
            ],
          },
          {
            key: "invite_cooldown_minutes",
            type: "number",
            label: "主动邀玩冷却间隔",
            description: "支持宽范围自定义，设为 0 表示不额外限制冷却。",
            default: 45,
            min: 0,
            max: 720,
            step: 5,
            integer: true,
            unit: "分钟",
          },
          {
            key: "custom_note",
            type: "text",
            label: "对局氛围补充说明",
            description: "会附带给决策头的简短偏好提示。",
            default: "轻松休闲为主",
            max_length: 80,
            placeholder: "例如：下班后偏好轻松解谜类",
          },
          {
            key: "favorite_genres",
            type: "tags",
            label: "优先推荐玩法标签",
            description: "主动邀玩时优先挑选这些标签对应的桌游。",
            default: ["解谜", "棋类"],
            max_items: 6,
            max_item_length: 16,
            suggestions: ["海龟汤", "文字冒险"],
          },
          // Defense-in-depth & forward compatibility checks:
          { key: "api_key", type: "text", label: "严禁渲染的密钥" },
          { key: "future_quantum_widget", type: "quantum_v9", label: "未来未知字段类型" },
        ],
        values: {
          proactive_invite_laya: true,
          decision_engine: "auto_jev",
          commentary_style: "warm",
          invite_cooldown_minutes: 45,
          custom_note: "轻松休闲为主",
          favorite_genres: ["解谜", "棋类"],
          api_key: "SHOULD_NEVER_RENDER",
        },
      },
      {
        contribution_id: "ext_demo_beta:laya_center:memory_gates",
        schema_version: "cep.contribution.v2.5",
        extension_id: "ext_demo_beta",
        display_name: "示例扩展乙",
        slot: "laya_center",
        section_id: "memory_gates",
        title: "长期记忆召回与写入微门控",
        description: "通过统一 Laya 代理筛查回忆触发时机与写入显著度。",
        order: 20,
        version: "2.4.0",
        icon: "brain",
        laya_heads: ["memory_recall_gate", "memory_write_salience"],
        tags: ["长期记忆"],
        readonly: false,
        values_error: false,
        error_message_zh: "",
        fields: [
          {
            key: "recall_gate_mode",
            type: "enum",
            label: "回忆检索触发方式",
            default: "auto",
            options: [
              { value: "auto", label: "智能自动" },
              { value: "laya_only", label: "仅 Laya 判定" },
              { value: "rules_only", label: "仅本地规则" },
            ],
          },
          {
            key: "write_gate_timeout_s",
            type: "number",
            label: "写入门控等待上限",
            default: 4.5,
            min: 0.5,
            max: 30,
            step: 0.5,
            integer: false,
            unit: "秒",
          },
        ],
        values: {
          recall_gate_mode: "auto",
          write_gate_timeout_s: 4.5,
        },
      },
    ],
    smart_upgrade: [
      {
        contribution_id: "ext_demo_beta:smart_upgrade:chat_recall",
        schema_version: "cep.contribution.v2.5",
        extension_id: "ext_demo_beta",
        display_name: "示例扩展乙",
        slot: "smart_upgrade",
        section_id: "chat_recall",
        title: "对话自然联想与纠错升级",
        description: "面向聊天陪伴体验的增强开关，让旧事自然浮现且支持口语更正记忆。",
        order: 10,
        version: "2.4.0",
        icon: "sparkles",
        laya_heads: [],
        tags: ["聊天体验"],
        readonly: false,
        values_error: false,
        error_message_zh: "",
        fields: [
          {
            key: "multi_turn_window_enabled",
            type: "bool",
            label: "结合最近几条短消息自然联想",
            description: "把连发短句合起来理解后再检索回忆，减少漏想起。",
            default: true,
            badge: "推荐",
          },
          {
            key: "fuzzy_correction_mode",
            type: "enum",
            label: "自然语言更正旧记忆",
            default: "confirm",
            options: [
              { value: "confirm", label: "口头确认后更新" },
              { value: "auto", label: "直接静默更新" },
              { value: "off", label: "关闭" },
            ],
          },
        ],
        values: {
          multi_turn_window_enabled: true,
          fuzzy_correction_mode: "confirm",
        },
      },
    ],
    performance_tuning: [
      {
        contribution_id: "ext_demo_beta:performance_tuning:recall_budget",
        schema_version: "cep.contribution.v2.5",
        extension_id: "ext_demo_beta",
        display_name: "示例扩展乙",
        slot: "performance_tuning",
        section_id: "recall_budget",
        title: "检索耗时预算与缓存上限",
        description: "按本机算力调节单轮记忆检索耗时上限（0 表示不限，充分尊重用户自定范围）。",
        order: 10,
        version: "2.4.0",
        icon: "gauge",
        laya_heads: [],
        tags: ["性能调优"],
        readonly: false,
        values_error: false,
        error_message_zh: "",
        fields: [
          {
            key: "turn_engine_budget_ms",
            type: "number",
            label: "单轮检索总预算（0 = 不限）",
            description: "无上限约束的宽范围毫秒数，适合按硬件自由调大或关闭限流。",
            default: 60000,
            min: 0,
            max: null,
            step: 1000,
            integer: true,
            unit: "毫秒",
          },
          {
            key: "vector_cache_policy",
            type: "select",
            label: "向量缓存驻留策略",
            default: "balanced",
            options: [
              { value: "compact", label: "低内存紧凑" },
              { value: "balanced", label: "均衡驻留" },
              { value: "hot", label: "全量热缓存" },
            ],
          },
        ],
        values: {
          turn_engine_budget_ms: 60000,
          vector_cache_policy: "balanced",
        },
      },
    ],
  };
}

function buildSampleDiagnostics() {
  return {
    ok: true,
    schema_version: "cep.diagnostics.v2.5",
    protocol_version: "2.5",
    diagnostics: [],
    extensions: [
      {
        extension_id: "ext_demo_alpha",
        display_name: "示例扩展甲",
        status: "ready",
        code: "ok",
        message_zh: "CEP v2.5 握手完成，活动租约与 Laya 代理运行正常。",
        missing_capabilities: [],
        method_name: "",
        protocol_version: "2.5",
        updated_at: 1735200000,
        issues: [],
      },
      {
        extension_id: "ext_demo_gamma",
        display_name: "示例扩展丙",
        status: "needs_authorization",
        code: "missing_window_authorization",
        message_zh: "当前私聊窗口尚未开启以下 3 项联动权限，开启后即可实时同步足迹与画面。",
        missing_capabilities: ["role_context.read", "decision.infer", "media.vision.read"],
        method_name: "decision_infer",
        protocol_version: "2.5",
        updated_at: 1735200010,
        issues: [],
      },
      {
        extension_id: "ext_legacy_video",
        display_name: "旧版视频助手",
        status: "error",
        code: "signature_mismatch",
        message_zh: "调用 register_proactive_ability 时缺少必填参数 ability_id，已安全降级未影响主对话。",
        missing_capabilities: [],
        method_name: "register_proactive_ability",
        protocol_version: "2.0",
        updated_at: 1735200020,
        issues: [
          {
            status: "error",
            code: "signature_mismatch",
            message_zh: "调用 register_proactive_ability 时缺少必填参数 ability_id，已安全降级未影响主对话。",
            method_name: "register_proactive_ability",
          },
          {
            status: "error",
            code: "afterglow_failed",
            message_zh: "上次 record_external_afterglow 传入无效时间戳格式。",
            method_name: "record_external_afterglow",
          },
        ],
      },
      {
        extension_id: "ext_future_v9",
        display_name: "实验性场景扩展",
        status: "incompatible",
        code: "protocol_version_unsupported",
        message_zh: "该扩展要求 CEP v4.0 协议接口，请升级陪伴小屋或切换兼容模式。",
        missing_capabilities: [],
        method_name: "register_contribution",
        protocol_version: "4.0",
        updated_at: 1735200030,
        issues: [],
      },
    ],
    summary: {
      total: 4,
      ready: 1,
      needs_authorization: 1,
      error: 1,
      incompatible: 1,
    },
  };
}

test("静态卫生与构建同步：零插件名硬编码、零硬编码色值、零 backdrop-filter、五级同心圆角、构建产物完全对齐", () => {
  const hardcodedPluginIdRe = /\bastrbot_plugin_[a-z0-9_]+\b/i;
  for (const [name, content] of [
    ["cep-slot-renderer.js", RENDERER_JS],
    ["cep-slot-renderer.css", RENDERER_CSS],
    ["cep-authorization.js", AUTH_JS],
  ]) {
    assert.equal(hardcodedPluginIdRe.test(content), false, `${name} 不得包含任何硬编码插件 ID`);
  }

  const cleanCss = stripComments(RENDERER_CSS);
  assert.doesNotMatch(cleanCss, /#[0-9a-fA-F]{3,8}\b/, "cep-slot-renderer.css 不得包含硬编码 hex 色值");
  assert.doesNotMatch(cleanCss, /\b(?:rgba?|hsla?)\(/, "cep-slot-renderer.css 不得包含硬编码 rgb/hsl 色值");
  assert.doesNotMatch(cleanCss, /backdrop-filter\s*:/i, "cep-slot-renderer.css 不得使用 backdrop-filter");
  assert.doesNotMatch(
    cleanCss,
    /repeat\(\s*auto-(?:fit|fill)\s*,\s*minmax\(\s*\d+(?:\.\d+)?px\s*,/,
    "auto-fit 网格必须使用 min(100%, ...) 防窄屏横向溢出",
  );

  for (const token of ["--r-lg", "--r-md", "--r-sm", "--r-xs", "--r-2xs"]) {
    assert.ok(cleanCss.includes(`var(${token})`), `cep-slot-renderer.css 应使用同心圆角令牌 ${token}`);
  }

  assert.ok(CSS_SOURCES.includes("cep-slot-renderer.css"), "css-sources.json 应注册 cep-slot-renderer.css");
  assert.match(readPage("subpages-bundle.css"), /\/\* cep-slot-renderer\.css \*\//, "subpages-bundle.css 应包含 cep-slot-renderer.css");

  const expectedHash = PAGE_BUILD.files["cep-slot-renderer.js"];
  assert.ok(expectedHash, "page-build.json 应记录 cep-slot-renderer.js 哈希");
  assert.match(INDEX_HTML, new RegExp(`cep-slot-renderer\\.js\\?v=${expectedHash.slice(0, 12)}`), "index.html 版本参数应与 page-build.json 对齐");
  const actualNormalized = RENDERER_JS.replace(/\r\n/g, "\n").replace(/\r/g, "\n").replace(/\n+$/, "") + "\n";
  assert.equal(crypto.createHash("sha256").update(actualNormalized, "utf8").digest("hex"), expectedHash);
  assert.match(readPage("maintenance-page.js"), /data-cep-contrib-slot="maintenance"/, "maintenance-page.js 应挂载 maintenance 插槽宿主");

  const scripts = [...INDEX_HTML.matchAll(/<script[^>]*\ssrc="([^"?]+)[^"]*"/g)].map(m => m[1]);
  assert.ok(scripts.indexOf("cep-slot-renderer.js") > scripts.indexOf("search-engine.js"));
  assert.ok(scripts.indexOf("cep-slot-renderer.js") < scripts.indexOf("experience-presets.js"));
  assert.ok(scripts.indexOf("cep-slot-renderer.js") < scripts.indexOf("laya-control-center.js"));
  assert.ok(scripts.indexOf("cep-slot-renderer.js") < scripts.indexOf("tuning-page.js"));
  assert.ok(scripts.indexOf("cep-slot-renderer.js") < scripts.indexOf("cep-authorization.js"));
});

test("Node VM 协议契约：404 静默降级、前向兼容未知字段、敏感键防御与诊断最重态聚合", async () => {
  const win = {};
  vm.runInNewContext(RENDERER_JS, {
    window: win,
    AbortController,
    setTimeout,
    clearTimeout,
    Date,
    Object,
    Array,
    String,
    Number,
    Boolean,
    Map,
    WeakMap,
    Set,
    Error,
    Promise,
    Math,
  });
  const renderer = win.CompanionCepSlotRenderer;
  assert.ok(renderer, "window.CompanionCepSlotRenderer 应成功导出");
  assert.deepEqual({ ...renderer.ROUTES }, {
    manifest: "cep/manifest",
    contributions: "cep/contributions",
    patch: "cep/contributions/patch",
    diagnostics: "cep/diagnostics",
  });

  // 1. Secret keys & unknown field types are cleanly dropped while valid fields survive
  const sample = buildSampleContributions();
  const normalized = renderer._normalizeContributionsPayload({ contributions: sample.laya_center }, "laya_center");
  assert.equal(normalized.length, 2);
  const gameFields = normalized[0].fields.map(f => f.key);
  assert.equal(gameFields.includes("api_key"), false, "敏感键 api_key 必须被前端纵深过滤");
  assert.equal(gameFields.includes("future_quantum_widget"), false, "未知未来字段类型应被安全跳过而非崩溃");
  assert.deepEqual(gameFields, [
    "proactive_invite_laya",
    "decision_engine",
    "commentary_style",
    "invite_cooldown_minutes",
    "custom_note",
    "favorite_genres",
  ]);

  // 2. 404 / 501 graceful fallback returns [] with zero thrown errors
  const empty404 = await renderer.fetchContributions("laya_center", {
    force: true,
    api: async () => { throw Object.assign(new Error("404 Not Found"), { status: 404 }); },
  });
  assert.deepEqual([...empty404], []);

  // 3. Diagnostics synthesis from flat diagnostics[] sorts incompatible > error > needs_authorization > ready
  const diag = renderer._normalizeDiagnosticsPayload({
    diagnostics: [
      { extension_id: "b_ready", display_name: "就绪扩展", status: "ready", message_zh: "正常" },
      { extension_id: "a_err", display_name: "异常扩展", status: "needs_authorization", missing_capabilities: ["decision.infer"], message_zh: "缺权" },
      { extension_id: "a_err", display_name: "异常扩展", status: "error", code: "bad_sig", message_zh: "签名不匹配" },
    ],
  });
  assert.equal(diag.extensions.length, 2);
  assert.equal(diag.extensions[0].extension_id, "a_err");
  assert.equal(diag.extensions[0].status, "error", "同一扩展的多条诊断必须按最重态聚合（error 优先于 needs_authorization）");
  assert.deepEqual([...diag.extensions[0].missing_capabilities], ["decision.infer"]);
  assert.equal(diag.summary.error, 1);
  assert.equal(diag.summary.ready, 1);

  // 4. Narrowed secret-key filter allows LLM tuning keys (token_budget / max_token) while blocking credential tokens
  const tokenFilterNorm = renderer._normalizeContributionsPayload({
    contributions: [{
      extension_id: "tuning_ext",
      slot: "performance_tuning",
      section_id: "budgets",
      title: "Token 预算",
      fields: [
        { key: "token_budget", type: "number", label: "Token 预算", default: 4096 },
        { key: "max_token", type: "number", label: "最大 Token", default: 8192 },
        { key: "summary_token_limit", type: "number", label: "摘要上限", default: 1024 },
        { key: "auth_token", type: "text", label: "Forbidden Auth Token" },
        { key: "access_token", type: "text", label: "Forbidden Access Token" },
        { key: "bot_token", type: "text", label: "Forbidden Bot Token" },
        { key: "extension_token", type: "text", label: "Forbidden Extension Token" },
        { key: "token_secret", type: "text", label: "Forbidden Token Secret" },
        { key: "apiKey", type: "text", label: "Forbidden camelCase apiKey" },
        { key: "authToken", type: "text", label: "Forbidden camelCase authToken" },
        { key: "secretKey", type: "text", label: "Forbidden camelCase secretKey" },
        { key: "proxy_url", type: "text", label: "Forbidden proxy_url" },
        { key: "http_proxy", type: "text", label: "Forbidden http_proxy" },
        { key: "allowed_users", type: "text", label: "Forbidden allowed_users" },
        { key: "user_whitelist", type: "text", label: "Forbidden user_whitelist" },
        { key: "data_path", type: "text", label: "Forbidden data_path" },
        { key: "cache_dir", type: "text", label: "Forbidden cache_dir" },
        { key: "client_cert", type: "text", label: "Forbidden client_cert" },
        { key: "shell_cmd", type: "text", label: "Forbidden shell_cmd" },
        { key: "binary_path", type: "text", label: "Forbidden binary_path" },
        { key: "enable_eval", type: "bool", label: "Forbidden enable_eval" },
        { key: "enable_evaluate", type: "bool", label: "Forbidden enable_evaluate" },
        { key: "block_private_network", type: "bool", label: "Forbidden block_private_network" },
        { key: "admin_only", type: "bool", label: "Forbidden admin_only" },
      ],
      values: { token_budget: 4096, max_token: 8192, summary_token_limit: 1024 },
    }],
  }, "performance_tuning");
  assert.deepEqual(
    tokenFilterNorm[0].fields.map(f => f.key),
    ["token_budget", "max_token", "summary_token_limit"],
  );

  // 4b. Negative-max number field resolves default to max (never violating max with 0)
  const negNumNorm = renderer._normalizeContributionsPayload({
    contributions: [{
      extension_id: "neg_ext",
      slot: "performance_tuning",
      section_id: "neg_sec",
      title: "负区间数值",
      fields: [{ key: "db_offset", type: "number", label: "增益偏移", max: -5 }],
      values: {},
    }],
  }, "performance_tuning");
  assert.equal(negNumNorm[0].values.db_offset, -5);

  // 4c. Error-code extraction maps backend error codes even when bridge puts code into err.message
  assert.match(renderer._extractErrorMessage(new Error("invalid_field_value")), /参数值超出允许范围/);
  assert.match(renderer._extractErrorMessage(new Error("contribution_not_found")), /未找到对应的扩展配置项/);
  assert.match(renderer._extractErrorMessage(new Error("contribution_readonly")), /只读/);
  assert.match(renderer._extractErrorMessage(new Error("readonly_field")), /只读/);
  assert.match(renderer._extractErrorMessage(new Error("unknown_field")), /不受此扩展支持/);
  assert.match(renderer._extractErrorMessage(new Error("host_stopped")), /未运行/);
  assert.match(renderer._extractErrorMessage(new Error("extension_credential_mismatch")), /凭证校验未通过/);

  // 4d. HTTP 500 diagnostics failure surfaces explicit fetch_error instead of silently hiding
  const diag500 = await renderer.fetchDiagnostics({
    force: true,
    api: async () => { throw Object.assign(new Error("Internal Server Error"), { status: 500 }); },
  });
  assert.equal(diag500.extensions.length, 0);
  assert.ok(diag500.fetch_error, "HTTP 500 必须保留 fetch_error 供界面提示重试");
  const diag404 = await renderer.fetchDiagnostics({
    force: true,
    api: async () => { throw Object.assign(new Error("404 Not Found"), { status: 404 }); },
  });
  assert.equal(diag404.extensions.length, 0);
  assert.equal(diag404.fetch_error, undefined, "HTTP 404 旧版宿主应静默隐藏");

  // 4e. Custom options.api MUST benefit from per-API WeakMap 404 caching, TTL caching, in-flight dedup,
  //     AND invalidateCache(slot) MUST invalidate per-API WeakMap caches (both TTL & cached 404/501)!
  let custom404Calls = 0;
  let api404Recovered = false;
  const api404 = async () => {
    custom404Calls += 1;
    if (!api404Recovered) {
      throw Object.assign(new Error("404 Not Found"), { status: 404, code: "route_not_found" });
    }
    return { status: "ok", data: { contributions: sample.laya_center } };
  };
  await renderer.fetchContributions("laya_center", { api: api404 });
  await renderer.fetchContributions("laya_center", { api: api404 });
  assert.equal(custom404Calls, 1, "自定义 options.api 命中 404 降级缓存后不得重复发起请求");
  // Reloading laya_center clears the per-API cached 404 state and recovers when endpoint returns 200!
  api404Recovered = true;
  renderer.invalidateCache("laya_center");
  const recoveredLaya = await renderer.fetchContributions("laya_center", { api: api404 });
  assert.equal(custom404Calls, 2, "invalidateCache('laya_center') 必须清除自定义 options.api 的 404 缓存并重新拉取");
  assert.equal(recoveredLaya.length, 2, "刷新恢复后应拿到最新 laya_center 贡献列表");

  let diag404Calls = 0;
  let diag404Recovered = false;
  const diagApi404 = async () => {
    diag404Calls += 1;
    if (!diag404Recovered) {
      throw Object.assign(new Error("501 Not Implemented"), { status: 501 });
    }
    return {
      status: "ok",
      data: { extensions: [{ extension_id: "ext_rec", display_name: "恢复扩展", status: "ready", message_zh: "正常" }] },
    };
  };
  await renderer.fetchDiagnostics({ api: diagApi404 });
  await renderer.fetchDiagnostics({ api: diagApi404, target: { bot_id: "b1", target_id: "t1", role_id: "r1" } });
  assert.equal(diag404Calls, 1, "自定义 options.api 诊断 501 降级必须跨窗口缓存，防止重复风暴");
  diag404Recovered = true;
  renderer.invalidateCache("diagnostics");
  const recoveredDiag = await renderer.fetchDiagnostics({ api: diagApi404 });
  assert.equal(diag404Calls, 2, "invalidateCache('diagnostics') 必须清除自定义 options.api 的 501 诊断降级缓存");
  assert.equal(recoveredDiag.extensions.length, 1);

  let customSlotCalls = 0;
  let releaseCustomSlot;
  const slowSlotApi = async (_method, _route, payload) => {
    customSlotCalls += 1;
    if (releaseCustomSlot === undefined) {
      await new Promise(resolve => { releaseCustomSlot = resolve; });
    }
    const targetSlot = payload?.slot || "smart_upgrade";
    return { status: "ok", data: { contributions: sample[targetSlot] || [] } };
  };
  const pSlot1 = renderer.fetchContributions("smart_upgrade", { api: slowSlotApi });
  const pSlot2 = renderer.fetchContributions("smart_upgrade", { api: slowSlotApi });
  releaseCustomSlot();
  const [rSlot1, rSlot2] = await Promise.all([pSlot1, pSlot2]);
  assert.equal(customSlotCalls, 1, "自定义 options.api 并发读取同一槽位必须合并在途请求");
  assert.equal(rSlot1.length, 1);
  assert.equal(rSlot2.length, 1);
  const rSlot3 = await renderer.fetchContributions("smart_upgrade", { api: slowSlotApi });
  assert.equal(customSlotCalls, 1, "自定义 options.api TTL 期内复用缓存，不重复请求");
  assert.equal(rSlot3.length, 1);

  // Also cache performance_tuning on the same custom API, then invalidate ONLY performance_tuning
  await renderer.fetchContributions("performance_tuning", { api: slowSlotApi });
  assert.equal(customSlotCalls, 2);
  renderer.invalidateCache("performance_tuning");
  await renderer.fetchContributions("performance_tuning", { api: slowSlotApi });
  assert.equal(customSlotCalls, 3, "invalidateCache('performance_tuning') 必须令自定义 options.api 重新拉取该槽位");
  await renderer.fetchContributions("smart_upgrade", { api: slowSlotApi });
  assert.equal(customSlotCalls, 3, "按槽位失效不得误清其他未失效槽位的缓存");

  let customDiagCalls = 0;
  const customDiagApi = async () => {
    customDiagCalls += 1;
    return {
      status: "ok",
      data: {
        extensions: [{ extension_id: "ext_cached", display_name: "缓存扩展", status: "ready", message_zh: "正常" }],
      },
    };
  };
  await renderer.fetchDiagnostics({ api: customDiagApi, target: { bot_id: "b1", target_id: "t1", role_id: "r1" } });
  await renderer.fetchDiagnostics({ api: customDiagApi, target: { bot_id: "b1", target_id: "t1", role_id: "r1" } });
  assert.equal(customDiagCalls, 1, "自定义 options.api 诊断同目标 TTL 期内命中缓存");

  // 4f. Window-grant reconciliation clears stale global needs_authorization back to ready once grants are saved,
  //     and strips already-granted capabilities on partial grants
  const staleNeedAuthApi = async () => ({
    status: "ok",
    data: {
      protocol_version: "2.5",
      scope: "global",
      extensions: [{
        extension_id: "ext_reconcile_ui",
        display_name: "回绿校验扩展",
        status: "needs_authorization",
        code: "account_not_authorized",
        message_zh: "历史缺权",
        missing_capabilities: ["decision.infer", "image.generate"],
        issues: [{
          status: "needs_authorization",
          code: "account_not_authorized",
          message_zh: "历史缺权",
          method_name: "decision_infer",
          missing_capabilities: ["decision.infer", "image.generate"],
        }],
      }],
    },
  });
  const partialReconciled = await renderer.fetchDiagnostics({
    force: true,
    api: staleNeedAuthApi,
    target: { bot_id: "b1", target_id: "t1", role_id: "r1" },
    windowGrants: {
      extensions: [{
        extension_id: "ext_reconcile_ui",
        requested: ["decision.infer", "image.generate"],
        granted: ["decision.infer"],
        needs_review: true,
      }],
    },
  });
  assert.equal(partialReconciled.extensions[0].status, "needs_authorization");
  assert.deepEqual([...partialReconciled.extensions[0].missing_capabilities], ["image.generate"]);

  const fullReconciled = await renderer.fetchDiagnostics({
    force: true,
    api: staleNeedAuthApi,
    target: { bot_id: "b1", target_id: "t1", role_id: "r1" },
    windowGrants: {
      extensions: [{
        extension_id: "ext_reconcile_ui",
        requested: ["decision.infer", "image.generate"],
        granted: ["decision.infer", "image.generate"],
        needs_review: false,
      }],
    },
  });
  assert.equal(fullReconciled.extensions[0].status, "ready", "授权保存后前端应立即将历史 needs_authorization 恢复为 ready");
  assert.deepEqual([...fullReconciled.extensions[0].missing_capabilities], []);

  // 5. Successful patchContribution invalidates global diagCache so cleared errors disappear immediately
  let diagCalls = 0;
  win.CompanionProduct = {
    hosted: () => true,
    request: async (method, route) => {
      if (method === "GET" && route === "cep/diagnostics") {
        diagCalls += 1;
        return {
          status: "ok",
          data: {
            extensions: [{
              extension_id: "tuning_ext",
              display_name: "调优扩展",
              status: diagCalls === 1 ? "error" : "ready",
              message_zh: diagCalls === 1 ? "保存失败" : "已就绪",
            }],
          },
        };
      }
      if (method === "POST" && route === "cep/contributions/patch") {
        return { status: "ok", data: { ok: true, values: { token_budget: 6000 } } };
      }
      return { status: "ok", data: {} };
    },
  };
  const diagBefore = await renderer.fetchDiagnostics();
  assert.equal(diagBefore.extensions[0].status, "error");
  assert.equal(diagCalls, 1);
  // Cached within TTL before patch
  const diagCached = await renderer.fetchDiagnostics();
  assert.equal(diagCached.extensions[0].status, "error");
  assert.equal(diagCalls, 1);
  // Patch invalidates diagCache immediately
  await renderer.patchContribution({
    extension_id: "tuning_ext",
    slot: "performance_tuning",
    section_id: "budgets",
    patch: { token_budget: 6000 },
  });
  const diagAfter = await renderer.fetchDiagnostics();
  assert.equal(diagAfter.extensions[0].status, "ready");
  assert.equal(diagCalls, 2);

  // 6. Double-wrapped bridge envelopes ({data: {status: "ok"|"error", data}}, {status: "ok", data: {status: "error"}})
  const doubleOkContribs = await renderer.fetchContributions("laya_center", {
    force: true,
    api: async () => ({
      data: {
        status: "ok",
        data: { contributions: sample.laya_center },
      },
    }),
  });
  assert.equal(doubleOkContribs.length, 2, "双层桥接 {data:{status:'ok',data:{contributions}}} 必须正确解包");

  await assert.rejects(
    () => renderer.patchContribution({
      extension_id: "tuning_ext",
      slot: "performance_tuning",
      section_id: "budgets",
      patch: { token_budget: 999999 },
    }, {
      api: async () => ({
        data: {
          status: "error",
          data: { code: "invalid_field_value", message_zh: "双层桥接报错：超出上限" },
        },
      }),
    }),
    /双层桥接报错：超出上限/,
    "双层桥接 {data:{status:'error'}} 必须抛错触发回滚，不得静默成功",
  );

  await assert.rejects(
    () => renderer.patchContribution({
      extension_id: "tuning_ext",
      slot: "performance_tuning",
      section_id: "budgets",
      patch: { token_budget: 999999 },
    }, {
      api: async () => ({
        status: "ok",
        data: { status: "error", message_zh: "内层业务拒绝保存" },
      }),
    }),
    /内层业务拒绝保存/,
    "外层 ok 内层 status:'error' 必须抛错，不得静默成功",
  );

  // 7. Top-level host_account_grant_required / extension_credential_required MUST NOT be reconciled to ready
  const topLevelNonWindow = await renderer.fetchDiagnostics({
    force: true,
    api: async () => ({
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "window",
        extensions: [{
          extension_id: "ext_host_only_auth",
          display_name: "需宿主账号授权扩展",
          status: "needs_authorization",
          code: "host_account_grant_required",
          message_zh: "缺少宿主账号授权",
          missing_capabilities: ["decision.infer"],
          issues: [],
        }],
      },
    }),
    target: { bot_id: "b1", target_id: "t1", role_id: "r1" },
    windowGrants: {
      extensions: [{
        extension_id: "ext_host_only_auth",
        requested: ["decision.infer"],
        granted: ["decision.infer"],
        needs_review: false,
      }],
    },
  });
  assert.equal(
    topLevelNonWindow.extensions[0].status,
    "needs_authorization",
    "顶层 item.code=host_account_grant_required 即使 issues 为空也绝不能被前端误洗绿为 ready",
  );

  // 8. invalidateCache() forwards invalidation to CompanionProduct.invalidateGetCache
  const invalidatedPrefixes = [];
  win.CompanionProduct.invalidateGetCache = prefix => invalidatedPrefixes.push(prefix);
  renderer.invalidateCache("maintenance");
  renderer.invalidateCache("diagnostics");
  assert.deepEqual(invalidatedPrefixes, ["cep/", "cep/diagnostics"]);

  // 9. Credential *_token keys are blocked while LLM token metrics remain allowed,
  //    AND concurrent fetchDiagnostics shares raw base response while applying caller-specific windowGrants!
  assert.equal(renderer._isForbiddenFieldKey("token"), true);
  assert.equal(renderer._isForbiddenFieldKey("Token"), true);
  assert.equal(renderer._isForbiddenFieldKey("webhook_token"), true);
  assert.equal(renderer._isForbiddenFieldKey("discord_token"), true);
  assert.equal(renderer._isForbiddenFieldKey("github_token"), true);
  assert.equal(renderer._isForbiddenFieldKey("token_budget"), false);
  assert.equal(renderer._isForbiddenFieldKey("max_token"), false);
  assert.equal(renderer._isForbiddenFieldKey("max_tokens"), false);
  assert.equal(renderer._isForbiddenFieldKey("prompt_tokens"), false);
  assert.equal(renderer._isForbiddenFieldKey("completion_tokens"), false);
  assert.equal(renderer._isForbiddenFieldKey("cache_tokens"), false);
  assert.equal(renderer._isForbiddenFieldKey("summary_token_limit"), false);

  let releaseConcurrentDiag;
  let concurrentDiagHits = 0;
  const concurrentDiagApi = async () => {
    concurrentDiagHits += 1;
    await new Promise(resolve => { releaseConcurrentDiag = resolve; });
    return {
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "global",
        extensions: [{
          extension_id: "ext_race_diag",
          display_name: "并发诊断扩展",
          status: "needs_authorization",
          code: "account_not_authorized",
          message_zh: "历史缺权",
          missing_capabilities: ["decision.infer"],
          issues: [],
        }],
      },
    };
  };
  const targetRace = { bot_id: "b9", target_id: "t9", role_id: "r9" };
  const pDiagNoGrant = renderer.fetchDiagnostics({ api: concurrentDiagApi, target: targetRace, windowGrants: null });
  const pDiagWithGrant = renderer.fetchDiagnostics({
    api: concurrentDiagApi,
    target: targetRace,
    windowGrants: {
      extensions: [{
        extension_id: "ext_race_diag",
        requested: ["decision.infer"],
        granted: ["decision.infer"],
        needs_review: false,
      }],
    },
  });
  releaseConcurrentDiag();
  const [rDiagNoGrant, rDiagWithGrant] = await Promise.all([pDiagNoGrant, pDiagWithGrant]);
  assert.equal(concurrentDiagHits, 1, "并发 fetchDiagnostics 应复用同一次网络请求");
  assert.equal(rDiagNoGrant.extensions[0].status, "needs_authorization");
  assert.equal(rDiagWithGrant.extensions[0].status, "ready", "全局诊断在携带最新 windowGrants 时可完成窗口授权对账");

  // 10. Server-authoritative scope="window" needs_authorization MUST NEVER be painted false-green by a stale windowGrants snapshot!
  const authWindowRevoked = await renderer.fetchDiagnostics({
    force: true,
    api: async () => ({
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "window",
        extensions: [{
          extension_id: "ext_revoked_elsewhere",
          display_name: "外部撤权扩展",
          status: "needs_authorization",
          code: "account_not_authorized",
          message_zh: "该私聊窗口授权已被撤销",
          missing_capabilities: ["decision.infer"],
          issues: [],
        }],
      },
    }),
    target: targetRace,
    windowGrants: {
      extensions: [{
        extension_id: "ext_revoked_elsewhere",
        requested: ["decision.infer"],
        granted: ["decision.infer"],
        needs_review: false,
      }],
    },
  });
  assert.equal(
    authWindowRevoked.extensions[0].status,
    "needs_authorization",
    "服务端已返回权威 scope='window' 缺权诊断时，陈旧的客户端 windowGrants 快照绝不能将其洗绿为 ready",
  );
  assert.deepEqual([...authWindowRevoked.extensions[0].missing_capabilities], ["decision.infer"]);

  // 11. media.image.generate alias canonicalizes to image.generate in global diagnostics reconciliation
  const aliasReconciled = await renderer.fetchDiagnostics({
    force: true,
    api: async () => ({
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "global",
        extensions: [{
          extension_id: "ext_alias_diag",
          display_name: "别名校验扩展",
          status: "needs_authorization",
          code: "account_not_authorized",
          message_zh: "缺少生图能力",
          missing_capabilities: ["media.image.generate"],
          issues: [],
        }],
      },
    }),
    target: targetRace,
    windowGrants: {
      extensions: [{
        extension_id: "ext_alias_diag",
        requested: ["image.generate"],
        granted: ["image.generate"],
        needs_review: false,
      }],
    },
  });
  assert.equal(aliasReconciled.extensions[0].status, "ready", "media.image.generate 别名应与已授权 image.generate 对齐");
  assert.deepEqual([...aliasReconciled.extensions[0].missing_capabilities], []);
});

function parseColorRgba(raw) {
  const s = String(raw || "").trim();
  const rgb = s.match(/rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*([0-9.]+))?\s*\)/i);
  if (rgb) {
    return { r: Number(rgb[1]), g: Number(rgb[2]), b: Number(rgb[3]), a: rgb[4] === undefined ? 1 : Number(rgb[4]) };
  }
  const srgb = s.match(/color\(\s*srgb\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)(?:\s*\/\s*([0-9.]+))?\s*\)/i);
  if (srgb) {
    return { r: Number(srgb[1]) * 255, g: Number(srgb[2]) * 255, b: Number(srgb[3]) * 255, a: srgb[4] === undefined ? 1 : Number(srgb[4]) };
  }
  return null;
}

function blendOver(fg, bg) {
  const a = fg.a ?? 1;
  return {
    r: fg.r * a + bg.r * (1 - a),
    g: fg.g * a + bg.g * (1 - a),
    b: fg.b * a + bg.b * (1 - a),
    a: 1,
  };
}

function relLuminance({ r, g, b }) {
  const ch = v => {
    const n = v / 255;
    return n <= 0.03928 ? n / 12.92 : Math.pow((n + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
}

function contrastRatio(fg, bg) {
  const l1 = relLuminance(fg);
  const l2 = relLuminance(bg);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

test("Real Chromium Playwright: installed=false 零幽灵控件、installed=true 全字段读写/回滚、诚实诊断徽章、双主题 WCAG AA 与 390x844 移动端门禁", { skip: !chromium }, async t => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
    args: [
      "--disable-background-networking",
      "--disable-component-update",
      "--disable-sync",
      "--host-resolver-rules=MAP * ~NOTFOUND",
      "--disable-gpu",
    ],
  });
  t.after(() => browser.close());

  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, reducedMotion: "no-preference" });
  page.setDefaultTimeout(6000);
  const consoleErrors = [];
  page.on("console", msg => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", err => consoleErrors.push(String(err)));

  await page.route("**/*", route => route.abort());
  await page.setContent(`<!doctype html>
    <html lang="zh-CN" data-theme="courtyard" data-radius="standard" data-density="standard" data-type-scale="m" data-motion="full" data-theme-ready data-room-ready>
    <body style="margin:0;padding:16px;background:var(--t-canvas);color:var(--t-text);">
      <div id="toast" class="toast"></div>
      <main style="display:grid;gap:24px;max-width:1120px;margin:0 auto;">
        <section id="layaControlCenter"></section>
        <section id="smartUpgradeSection"></section>
        <section id="tuningWorkspace"></section>
        <section id="cepAuthorizationWorkspace"></section>
      </main>
    </body></html>`);

  for (const cssFile of ["home-bundle.css", "subpages-bundle.css"]) {
    await page.addStyleTag({ path: path.join(PAGE_DIR, cssFile) });
  }
  await page.addScriptTag({ content: RENDERER_JS });
  await page.addScriptTag({ content: LAYA_JS });
  await page.addScriptTag({ content: EXP_JS });
  await page.addScriptTag({ content: TUNING_JS });
  await page.addScriptTag({ content: MAINT_JS });
  await page.addScriptTag({ content: AUTH_JS });

  const sampleContribs = buildSampleContributions();
  const sampleDiag = buildSampleDiagnostics();

  // Set up mock CompanionProduct / AstrBotPluginPage backend toggled by window.__mockState
  await page.evaluate(({ initialContribs, initialDiag }) => {
    window.__toasts = [];
    window.toast = msg => {
      window.__toasts.push(String(msg));
      const el = document.getElementById("toast");
      if (el) el.textContent = String(msg);
    };

    window.__mockState = {
      installed: false,
      return404: false,
      failNextPatch: false,
      failPatchMessage: "后端拒绝保存：触发阈值超出安全区间",
      patchCalls: [],
      contribs: structuredClone(initialContribs),
      diag: structuredClone(initialDiag),
      permissions: {
        context_key: "win-1",
        pending_count: 1,
        extensions: [
          {
            extension_id: "ext_demo_gamma",
            display_name: "示例扩展丙",
            connected: true,
            requested: ["role_identity.read", "role_context.read", "external_state.write", "room_state.sync"],
            granted: [],
            needs_review: true,
            edit_token: "tok-1",
          },
          {
            extension_id: "ext_demo_alpha",
            display_name: "示例扩展甲",
            connected: true,
            requested: ["role_identity.read", "role_context.read"],
            granted: ["role_identity.read", "role_context.read"],
            needs_review: false,
            edit_token: "tok-2",
          },
        ],
      },
    };

    async function handleApi(method, route, payload) {
      const m = String(method || "GET").toUpperCase();
      if (route === "cep/contributions") {
        if (window.__mockState.return404) {
          throw Object.assign(new Error("404 Not Found"), { status: 404, code: "route_not_found" });
        }
        const slot = payload?.slot || "";
        const items = window.__mockState.installed
          ? structuredClone(window.__mockState.contribs[slot] || [])
          : [];
        return {
          status: "ok",
          message: "",
          data: { ok: true, schema_version: "cep.contributions.v2.5", protocol_version: "2.5", slot, contributions: items },
        };
      }
      if (route === "cep/contributions/patch") {
        window.__mockState.patchCalls.push(structuredClone(payload));
        if (window.__mockState.failNextPatch) {
          window.__mockState.failNextPatch = false;
          return {
            status: "error",
            message: "validation_error",
            reason: window.__mockState.failPatchMessage,
            data: { code: "validation_error", message_zh: window.__mockState.failPatchMessage },
          };
        }
        const list = window.__mockState.contribs[payload.slot] || [];
        const target = list.find(c => c.extension_id === payload.extension_id && c.section_id === payload.section_id);
        if (target && payload.patch) {
          Object.assign(target.values, payload.patch);
        }
        return {
          status: "ok",
          message: "",
          data: {
            ok: true,
            schema_version: "cep.contribution_patch.v2.5",
            extension_id: payload.extension_id,
            slot: payload.slot,
            section_id: payload.section_id,
            values: target ? structuredClone(target.values) : { ...(payload.patch || {}) },
            message: "已同步",
          },
        };
      }
      if (route === "cep/diagnostics") {
        if (window.__mockState.return404) {
          throw Object.assign(new Error("404 Not Found"), { status: 404, code: "route_not_found" });
        }
        if (!window.__mockState.installed) {
          return {
            status: "ok",
            message: "",
            data: {
              ok: true,
              schema_version: "cep.diagnostics.v2.5",
              protocol_version: "2.5",
              diagnostics: [],
              extensions: [],
              summary: { total: 0, ready: 0, needs_authorization: 0, error: 0, incompatible: 0 },
            },
          };
        }
        return { status: "ok", message: "", data: structuredClone(window.__mockState.diag) };
      }
      if (route === "performance/tuning") {
        return {
          status: "ok",
          data: {
            profile: "auto",
            resolved_profile: "balanced",
            resolved_profile_label: "均衡推荐",
            overrides: {},
            baseline: { reader_pool_size: 4, telemetry_ttl_days: 14 },
            baselines: { auto: { reader_pool_size: 4, telemetry_ttl_days: 14 }, balanced: { reader_pool_size: 4, telemetry_ttl_days: 14 } },
            values: { reader_pool_size: 4, telemetry_ttl_days: 14 },
            runtime: { reader_pool_size: 4 },
            hardware: { effective_memory_gib: 16, cpu_count: 8, recommended_profile: "balanced", recommended_profile_label: "均衡推荐" },
            profiles: [
              { id: "auto", label: "自动推荐", badge: "推荐", summary: "自动适配硬件", recommended_for: "大多数环境", preview_cache: "适中", preview_concurrency: "均衡", preview_disk: "稳妥" },
            ],
            groups: [],
            fields: [],
            clamped_fields: [],
          },
        };
      }
      if (route === "integration/permissions") {
        if (m === "POST") {
          const ext = window.__mockState.permissions.extensions.find(e => e.extension_id === payload.extension_id);
          if (ext) {
            ext.granted = [...payload.capabilities];
            ext.needs_review = false;
            ext.edit_token = "tok-saved";
            // Simulate diagnostics clearing to ready once authorized
            const diagExt = window.__mockState.diag.extensions.find(d => d.extension_id === payload.extension_id);
            if (diagExt && ext.granted.length > 0) {
              diagExt.status = "ready";
              diagExt.missing_capabilities = [];
              diagExt.message_zh = "能力授权已生效，地图联动运行正常。";
              window.__mockState.diag.summary.ready += 1;
              window.__mockState.diag.summary.needs_authorization = Math.max(0, window.__mockState.diag.summary.needs_authorization - 1);
            }
          }
        }
        return structuredClone(window.__mockState.permissions);
      }
      if (route.endsWith("/model/laya")) {
        return {
          status: "ok",
          data: {
            enabled: true, mode: "gemini_decision", remote_model: "gemini-decision-2",
            endpoint_configured: true, breaker: { state: "closed" },
            health_24h: { window_hours: 24, total_calls: 12, ok_calls: 12, error_rate: 0, p50_ms: 90, p95_ms: 180, top_modules: [] },
            revision: 1,
          },
        };
      }
      if (route.includes("/reply")) {
        return { status: "ok", data: { edit_token: "tok", settings: { private_debounce_enabled: true } } };
      }
      if (route === "host-options") {
        return { status: "ok", data: { poke: { enabled: true }, qq_pre_reply_reaction: { enabled: true }, edit_tokens: {} } };
      }
      if (route.startsWith("config")) {
        return { status: "ok", data: { sections: {} } };
      }
      return { status: "ok", data: {} };
    }

    const bridge = {
      ready: async () => ({ pluginName: "astrbot_plugin_private_companion" }),
      apiGet: (route, query) => handleApi("GET", route, query),
      apiPost: (route, body) => handleApi("POST", route, body),
    };
    window.AstrBotPluginPage = bridge;
    window.CompanionProduct = {
      hosted: () => true,
      bridgeNow: () => bridge,
      bridgeFor: async () => bridge,
      request: (method, route, payload) => handleApi(method, route, payload).then(res => (res && res.status === "ok" && res.data !== undefined ? res.data : res)),
      scopeKey: () => "win-1",
      identity: () => ({ installation_id: "i1", operator_id: "op1" }),
      target: () => ({ target_id: "t1", scope_kind: "private", display_name: "测试私聊" }),
      targetLabel: t => t.display_name || "测试私聊",
      selection: () => ({ bot_id: "b1", target_id: "t1", role_id: "r1" }),
      role: () => ({
        model_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/model",
        reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply",
        config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config",
        state_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/state",
      }),
      relative: p => String(p || "").replace(/^\/astrbot_plugin_private_companion\//, ""),
    };

    window.mountAllSurfaces = async () => {
      window.CompanionCepSlotRenderer.resetForTesting();
      window.CompanionLayaControlCenter.mount(document.getElementById("layaControlCenter"), { scopeKind: "private" });
      document.getElementById("smartUpgradeSection").innerHTML = window.CompanionExperiencePresets.renderCard({ variant: "hero", surface: "setup" });
      window.CompanionExperiencePresets.hydrateDynamicSlots(document.getElementById("smartUpgradeSection"));
      window.CompanionTuningPage.mount(document.getElementById("tuningWorkspace"));
      await window.CompanionCepAuthorization.mount(document.getElementById("cepAuthorizationWorkspace"), {
        getTarget: () => ({ bot_id: "b1", target_id: "t1", role_id: "r1" }),
        api: (method, path, body) => handleApi(method, path, body),
        diagnosticsApi: (method, path, body) => handleApi(method, path, body),
      });
    };
  }, { initialContribs: sampleContribs, initialDiag: sampleDiag });

  // 1. installed = false (empty contributions) -> ZERO ghost settings
  await page.evaluate(() => window.mountAllSurfaces());
  await page.waitForTimeout(180);

  const emptyAudit = await page.evaluate(() => {
    const slots = ["laya_center", "smart_upgrade", "performance_tuning"].map(slot => {
      const host = document.querySelector(`[data-cep-contrib-slot="${slot}"]`);
      return {
        slot,
        exists: Boolean(host),
        hidden: Boolean(host?.hidden),
        innerHTML: host?.innerHTML ?? "",
        height: host ? Math.round(host.getBoundingClientRect().height) : -1,
        cards: host ? host.querySelectorAll(".cep-v25-card").length : -1,
      };
    });
    const diagHost = document.querySelector("[data-cep-diagnostics-host]");
    return {
      slots,
      diag: {
        exists: Boolean(diagHost),
        hidden: Boolean(diagHost?.hidden),
        innerHTML: diagHost?.innerHTML ?? "",
        height: diagHost ? Math.round(diagHost.getBoundingClientRect().height) : -1,
      },
    };
  });

  for (const s of emptyAudit.slots) {
    assert.equal(s.exists, true, `${s.slot} 插槽宿主节点应存在`);
    assert.equal(s.hidden, true, `installed=false 时 ${s.slot} 必须设置 host.hidden = true`);
    assert.equal(s.innerHTML, "", `installed=false 时 ${s.slot} 必须保持 innerHTML === ""（零幽灵 DOM）`);
    assert.equal(s.height, 0, `installed=false 时 ${s.slot} 渲染高度必须为 0px`);
    assert.equal(s.cards, 0, `installed=false 时 ${s.slot} 不得渲染任何扩展卡片`);
  }
  assert.equal(emptyAudit.diag.hidden, true, "无诊断记录时 diagnostics 宿主必须隐藏");
  assert.equal(emptyAudit.diag.innerHTML, "", "无诊断记录时 diagnostics 必须为空");
  assert.equal(emptyAudit.diag.height, 0, "无诊断记录时 diagnostics 高度必须为 0px");

  // Also test graceful 404 backend (older Companion House without CEP v2.5 routes)
  await page.evaluate(async () => {
    window.__mockState.return404 = true;
    await window.mountAllSurfaces();
  });
  await page.waitForTimeout(150);
  const after404Cards = await page.locator(".cep-v25-card, .cep-diag-strip").count();
  assert.equal(after404Cards, 0, "旧版后端 404 时必须静默隐藏且渲染 0 个扩展卡片");
  assert.equal(consoleErrors.length, 0, "空插槽与 404 优雅降级期间控制台不得有任何报错");

  // 2. installed = true -> Render all slots, fields, save, rollback & honest diagnostics
  await page.evaluate(async () => {
    window.__mockState.return404 = false;
    window.__mockState.installed = true;
    await window.mountAllSurfaces();
  });
  await page.waitForSelector('[data-cep-contrib-slot="laya_center"] .cep-v25-card');
  await page.waitForSelector('[data-cep-contrib-slot="smart_upgrade"] .cep-v25-card');
  await page.waitForSelector('[data-cep-contrib-slot="performance_tuning"] .cep-v25-card');
  await page.waitForSelector('[data-cep-diagnostics-host] .cep-diag-strip');

  // Verify Laya Center rendered both mocked extensions, Laya head tags, version pills, and all field types (zero secret fields!)
  const layaRendered = await page.evaluate(() => {
    const host = document.querySelector('[data-cep-contrib-slot="laya_center"]');
    return {
      hidden: host.hidden,
      cardCount: host.querySelectorAll(".cep-v25-card").length,
      extBadges: [...host.querySelectorAll(".cep-v25-ext-badge")].map(el => el.textContent.trim()),
      versions: [...host.querySelectorAll(".cep-v25-version")].map(el => el.textContent.trim()),
      layaHeads: [...host.querySelectorAll("[data-cep-laya-head]")].map(el => el.dataset.cepLayaHead),
      fieldTypes: [...host.querySelectorAll("[data-cep-field-type]")].map(el => el.dataset.cepFieldType),
      hasSecret: host.textContent.includes("SHOULD_NEVER_RENDER") || Boolean(host.querySelector('[data-cep-field="api_key"]')),
    };
  });
  assert.equal(layaRendered.hidden, false);
  assert.equal(layaRendered.cardCount, 2);
  assert.deepEqual(layaRendered.extBadges, ["示例扩展甲", "示例扩展乙"]);
  assert.deepEqual(layaRendered.versions, ["v0.20.1", "v2.4.0"]);
  assert.ok(layaRendered.layaHeads.includes("game_proactive_gate"));
  assert.ok(layaRendered.layaHeads.includes("memory_recall_gate"));
  for (const ft of ["bool", "enum", "select", "number", "text", "tags"]) {
    assert.ok(layaRendered.fieldTypes.includes(ft), `laya_center 应成功渲染字段类型 ${ft}`);
  }
  assert.equal(layaRendered.hasSecret, false, "敏感密钥字段绝不可渲染");

  // Test live optimistic save on bool switch
  const gameSwitch = page.locator('[data-cep-contrib-slot="laya_center"] [data-cep-field="proactive_invite_laya"] [role="switch"]');
  assert.equal(await gameSwitch.getAttribute("aria-checked"), "true");
  await gameSwitch.click();
  await page.waitForTimeout(80);
  assert.equal(await gameSwitch.getAttribute("aria-checked"), "false");

  // Test enum segmented pill save
  const rulesRadio = page.locator('[data-cep-contrib-slot="laya_center"] [data-cep-field="decision_engine"] [data-cep-option-value="rules_only"]');
  await rulesRadio.click();
  await page.waitForTimeout(80);
  assert.equal(await rulesRadio.getAttribute("aria-checked"), "true");

  // Test select save
  const styleSelect = page.locator('[data-cep-contrib-slot="laya_center"] [data-cep-field="commentary_style"] select');
  await styleSelect.selectOption("playful");
  await page.waitForTimeout(80);
  assert.equal(await styleSelect.inputValue(), "playful");

  // Test number input save (bounded + unbounded in performance_tuning)
  const budgetInput = page.locator('[data-cep-contrib-slot="performance_tuning"] [data-cep-field="turn_engine_budget_ms"] input[type="number"]');
  await budgetInput.fill("90000");
  await budgetInput.press("Enter");
  await page.waitForTimeout(80);

  const patchLog = await page.evaluate(() => window.__mockState.patchCalls);
  assert.equal(patchLog.length, 4);
  assert.deepEqual(patchLog[0], {
    schema_version: "cep.contribution_patch.v2.5",
    extension_id: "ext_demo_alpha",
    slot: "laya_center",
    section_id: "game_decisions",
    patch: { proactive_invite_laya: false },
  });
  assert.deepEqual(patchLog[1].patch, { decision_engine: "rules_only" });
  assert.deepEqual(patchLog[2].patch, { commentary_style: "playful" });
  assert.deepEqual(patchLog[3], {
    schema_version: "cep.contribution_patch.v2.5",
    extension_id: "ext_demo_beta",
    slot: "performance_tuning",
    section_id: "recall_budget",
    patch: { turn_engine_budget_ms: 90000 },
  });

  // Test server error -> clean rollback + Chinese error toast + inline alert!
  await page.evaluate(() => {
    window.__mockState.failNextPatch = true;
    window.__toasts = [];
  });
  await gameSwitch.click(); // attempts false -> true, backend fails
  await page.waitForTimeout(100);
  assert.equal(await gameSwitch.getAttribute("aria-checked"), "false", "保存失败后 switch 必须干净回滚到原值 false");
  const rollbackFeedback = await page.evaluate(() => ({
    toasts: window.__toasts,
    alertText: document.querySelector('[data-cep-contrib-slot="laya_center"] [data-cep-card-alert]')?.textContent?.trim() || "",
  }));
  assert.ok(rollbackFeedback.toasts.some(t => t.includes("触发阈值超出安全区间")), "保存失败必须弹出清晰中文错误 Toast");
  assert.ok(rollbackFeedback.alertText.includes("触发阈值超出安全区间"), "卡片内联警报应显示具体中文失败原因");

  // Test smart_upgrade slot mounted inside ExperiencePresets Hero AND dialog
  const smartToggle = page.locator('[data-cep-contrib-slot="smart_upgrade"] [data-cep-field="multi_turn_window_enabled"] [role="switch"]');
  assert.equal(await smartToggle.count(), 1);
  await smartToggle.click();
  await page.waitForTimeout(80);
  assert.equal(await smartToggle.getAttribute("aria-checked"), "false");

  // Test text & tags fields in laya_center (text Enter save + tag suggestion add + tag remove)
  const noteInput = page.locator('[data-cep-contrib-slot="laya_center"] [data-cep-field="custom_note"] input[type="text"]');
  await noteInput.fill("周末喜欢轻解谜");
  await noteInput.press("Enter");
  await page.waitForTimeout(80);
  await page.locator('[data-cep-contrib-slot="laya_center"] [data-cep-field="favorite_genres"] .cep-v25-tag-sug:has-text("海龟汤")').click();
  await page.waitForTimeout(80);
  const recentPatches = await page.evaluate(() => window.__mockState.patchCalls.slice(-2));
  assert.deepEqual(recentPatches[0].patch, { custom_note: "周末喜欢轻解谜" });
  assert.deepEqual(recentPatches[1].patch, { favorite_genres: ["解谜", "棋类", "海龟汤"] });

  // Test values_error: true honest crimson alert rendering (never fake green!)
  const valuesErrCheck = await page.evaluate(async () => {
    const tmpHost = document.createElement("div");
    tmpHost.className = "cep-contrib-slot-host";
    tmpHost.hidden = true;
    document.body.append(tmpHost);
    await window.CompanionCepSlotRenderer.mountSlot(tmpHost, "maintenance", {
      force: true,
      api: async () => ({
        status: "ok",
        data: {
          ok: true,
          contributions: [{
            extension_id: "broken_ext",
            display_name: "诊断异常扩展",
            slot: "maintenance",
            section_id: "health_opts",
            title: "缓存维护项",
            version: "1.0.0",
            values_error: true,
            error_message_zh: "无法读取扩展配置文件：磁盘权限不足",
            fields: [{ key: "auto_gc", type: "bool", label: "自动清理" }],
            values: {},
          }],
        },
      }),
    });
    const alertText = tmpHost.querySelector("[data-cep-card-alert]")?.textContent?.trim() || "";
    const switchDisabled = Boolean(tmpHost.querySelector('[role="switch"]')?.disabled);
    window.CompanionCepSlotRenderer.unmountSlot(tmpHost);
    tmpHost.remove();
    return { alertText, switchDisabled };
  });
  assert.ok(valuesErrCheck.alertText.includes("磁盘权限不足"), "values_error=true 必须如实展示中文错误警报");
  assert.equal(valuesErrCheck.switchDisabled, true, "values_error=true 时字段应禁用避免误写");

  // Test smart_upgrade inside 「✨ 灵动升级」 dialog (both installed=true and installed=false)
  const dialogSlotCheck = await page.evaluate(async () => {
    const markupInstalled = window.CompanionExperiencePresets.experienceDiffDialogMarkup(
      { id: "natural_upgraded", icon: "✨", title: "灵动升级", modalTitle: "灵动升级", badge: "推荐", summary: "升级预览" },
      { allRows: [], matchedRows: [], preservedRows: [], blockedRows: [], optionalAddons: [], hints: [], writeLayer: "role" },
      { routes: { isGroup: false, concreteWindow: true }, selectedKeys: new Set() },
    );
    const box = document.createElement("div");
    box.innerHTML = markupInstalled;
    document.body.append(box);
    window.CompanionExperiencePresets.hydrateDynamicSlots(box);
    await new Promise(r => setTimeout(r, 80));
    const slotHost = box.querySelector('[data-cep-contrib-slot="smart_upgrade"]');
    const renderedCards = slotHost ? slotHost.querySelectorAll(".cep-v25-card").length : -1;
    const isVisible = Boolean(slotHost && !slotHost.hidden);
    window.CompanionCepSlotRenderer.unmountSlot(slotHost);
    box.remove();
    return { renderedCards, isVisible };
  });
  assert.equal(dialogSlotCheck.isVisible, true, "灵动升级弹窗在已安装扩展时应展示 smart_upgrade 插槽");
  assert.equal(dialogSlotCheck.renderedCards, 1, "灵动升级弹窗应渲染已安装扩展的聊天升级卡片");

  // 3. Honest Extension Diagnostics Badges & 1-Click Grant Flow
  const diagSnapshot = await page.evaluate(() => {
    const items = [...document.querySelectorAll("[data-cep-diag-extension]")].map(el => ({
      id: el.dataset.cepDiagExtension,
      status: el.dataset.cepDiagStatus,
      badgeClass: el.querySelector("[data-cep-diag-badge]")?.className || "",
      badgeText: el.querySelector("[data-cep-diag-badge]")?.textContent?.trim() || "",
      reason: el.querySelector(".cep-diag-reason")?.textContent?.trim() || "",
      missingCaps: [...el.querySelectorAll("[data-cep-missing-cap]")].map(p => p.textContent.trim()),
      hasGrantBtn: Boolean(el.querySelector("[data-cep-diag-grant]")),
    }));
    return items;
  });
  assert.equal(diagSnapshot.length, 4);
  // Worst-status first: incompatible -> error -> needs_authorization -> ready
  assert.deepEqual(diagSnapshot.map(d => d.status), ["incompatible", "error", "needs_authorization", "ready"]);
  assert.match(diagSnapshot[0].badgeClass, /cep-diag-badge--risk/, "incompatible 必须使用醒目 crimson 徽章，绝不可假绿");
  assert.equal(diagSnapshot[0].badgeText, "协议不兼容");
  assert.match(diagSnapshot[1].badgeClass, /cep-diag-badge--risk/, "error 必须使用 crimson 徽章，绝不可假绿");
  assert.equal(diagSnapshot[1].badgeText, "运行异常");
  assert.ok(diagSnapshot[1].reason.includes("ability_id"));
  assert.match(diagSnapshot[2].badgeClass, /cep-diag-badge--warn/, "needs_authorization 必须使用暖琥珀色徽章");
  assert.equal(diagSnapshot[2].badgeText, "待授权");
  assert.ok(diagSnapshot[2].missingCaps.includes("统一 Laya 决策代理"));
  assert.ok(diagSnapshot[2].missingCaps.includes("生活、日程与实况天气"));
  assert.equal(diagSnapshot[2].hasGrantBtn, true, "待授权诊断卡必须提供一键前往授权按钮");
  assert.match(diagSnapshot[3].badgeClass, /cep-diag-badge--ok/, "ready 必须使用柔和草绿徽章");
  assert.equal(diagSnapshot[3].badgeText, "已就绪");

  // Click 1-click grant button -> pre-checks requested missing capability & allows 1-click save to turn green
  await page.locator('[data-cep-diag-grant="ext_demo_gamma"]').click();
  await page.waitForTimeout(80);
  const preChecked = await page.locator('#cepAuthorizationWorkspace [data-cep-permission="role_context.read"]').getAttribute("aria-checked");
  assert.equal(preChecked, "true", "一键前往授权应自动勾选该扩展已申请的缺失能力");
  await page.locator('#cepAuthorizationWorkspace button:has-text("保存授权")').click();
  await page.waitForTimeout(120);
  const gammaDiagAfterSave = await page.locator('[data-cep-diag-extension="ext_demo_gamma"]').getAttribute("data-cep-diag-status");
  assert.equal(gammaDiagAfterSave, "ready", "授权保存后诊断条应自动刷新并更新为 ready");

  // Restore needs_authorization on ext_demo_gamma so WCAG AA audit checks ALL badge tones (ok / warn / risk)
  await page.evaluate(async () => {
    window.__mockState.diag = structuredClone(window.__mockState.diag);
    const gammaExt = window.__mockState.diag.extensions.find(e => e.extension_id === "ext_demo_gamma");
    if (gammaExt) {
      gammaExt.status = "needs_authorization";
      gammaExt.missing_capabilities = ["role_context.read", "decision.infer"];
      gammaExt.message_zh = "当前私聊窗口尚缺部分能力授权。";
    }
    await window.CompanionCepSlotRenderer.mountDiagnostics(
      document.querySelector("[data-cep-diagnostics-host]"),
      {
        force: true,
        target: { bot_id: "bot_1", target_id: "user_1", role_id: "role_1" },
        api: (m, r, p) => window.AstrBotPluginPage.apiGet(r, p),
        onGrantAction: () => {},
      },
    );
  });
  await page.waitForTimeout(80);

  // 4. Contrast & accessibility audit across all 6 themes (courtyard, night, dawn, dusk, walnut, contrast)
  for (const theme of ["courtyard", "night", "dawn", "dusk", "walnut", "contrast"]) {
    await page.evaluate(t => {
      document.documentElement.classList.add("is-theme-switching");
      document.documentElement.dataset.theme = t;
      void document.documentElement.offsetWidth;
      document.documentElement.classList.remove("is-theme-switching");
    }, theme);
    await page.waitForTimeout(30);

    const contrastSamples = await page.evaluate(() => {
      const parseRgb = raw => {
        const s = String(raw || "").trim();
        const m = s.match(/rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*([0-9.]+))?\s*\)/i);
        if (m) return { r: +m[1], g: +m[2], b: +m[3], a: m[4] === undefined ? 1 : +m[4] };
        const srgb = s.match(/color\(\s*srgb\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)(?:\s*\/\s*([0-9.]+))?\s*\)/i);
        if (srgb) return { r: +srgb[1] * 255, g: +srgb[2] * 255, b: +srgb[3] * 255, a: srgb[4] === undefined ? 1 : +srgb[4] };
        return null;
      };
      const blend = (fg, bg) => {
        const a = fg.a ?? 1;
        return { r: fg.r * a + bg.r * (1 - a), g: fg.g * a + bg.g * (1 - a), b: fg.b * a + bg.b * (1 - a), a: 1 };
      };
      const effectiveBg = el => {
        const layers = [];
        let cur = el;
        while (cur && cur.nodeType === 1) {
          const bg = parseRgb(getComputedStyle(cur).backgroundColor);
          if (bg && bg.a > 0) layers.push(bg);
          if (bg && bg.a >= 0.999) break;
          cur = cur.parentElement;
        }
        let acc = parseRgb(getComputedStyle(document.body).backgroundColor) || { r: 255, g: 255, b: 255, a: 1 };
        for (let i = layers.length - 1; i >= 0; i -= 1) {
          acc = blend(layers[i], acc);
        }
        return acc;
      };

      const selectors = [
        ".cep-v25-eyebrow",
        ".cep-v25-slot-title",
        ".cep-v25-slot-subtitle",
        ".cep-v25-slot-count",
        ".cep-v25-card-title",
        ".cep-v25-ext-badge",
        ".cep-v25-version",
        ".cep-v25-card-desc",
        ".cep-v25-head-tag",
        ".cep-v25-meta-tag",
        ".cep-v25-card-alert:not([hidden])",
        ".cep-v25-field-label",
        ".cep-v25-field-badge",
        ".cep-v25-field-desc",
        ".cep-v25-switch-btn",
        ".cep-v25-seg-btn",
        ".cep-v25-select",
        ".cep-v25-input",
        ".cep-v25-unit",
        ".cep-v25-bounds-hint",
        ".cep-v25-tag-chip",
        ".cep-v25-btn",
        ".cep-diag-title",
        ".cep-diag-subtitle",
        ".cep-diag-stat",
        ".cep-diag-item-name",
        ".cep-diag-badge",
        ".cep-diag-reason",
        ".cep-diag-missing-label",
        ".cep-diag-cap-pill",
        ".cep-diag-meta-chip",
      ];
      const out = [];
      for (const sel of selectors) {
        const nodes = [...document.querySelectorAll(sel)].filter(el => {
          const r = el.getBoundingClientRect();
          return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
        });
        for (const el of nodes) {
          const cs = getComputedStyle(el);
          const fg = parseRgb(cs.color);
          const bg = effectiveBg(el);
          if (fg && bg) {
            out.push({ sel, text: (el.textContent || el.value || "").trim().slice(0, 24), fg, bg });
          }
        }
      }
      return out;
    });

    assert.ok(contrastSamples.length >= 25, `${theme} 应采样到至少 25 个可见元素做对比度校验`);
    const failures = [];
    for (const sample of contrastSamples) {
      const fg = sample.fg.a < 1 ? blendOver(sample.fg, sample.bg) : sample.fg;
      const ratio = contrastRatio(fg, sample.bg);
      if (ratio < 4.5) {
        failures.push(`${theme} ${sample.sel} ("${sample.text}") ratio=${ratio.toFixed(2)}`);
      }
    }
    assert.deepEqual(failures, [], `WCAG AA (>=4.5:1) 对比度未通过：\n${failures.join("\n")}`);
  }

  // 5. 390x844 Mobile Ergonomics (0px overflow & >= 44px touch targets)
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => {
    document.documentElement.dataset.theme = "courtyard";
    document.documentElement.dataset.motion = "off";
  });
  await page.waitForTimeout(80);

  const mobileAudit = await page.evaluate(() => {
    const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
    const clippedCards = [...document.querySelectorAll(".cep-v25-card, .cep-diag-strip")]
      .map(el => ({ cls: el.className, right: Math.round(el.getBoundingClientRect().right * 10) / 10 }))
      .filter(r => r.right > window.innerWidth + 0.5);

    const interactiveSel = [
      ".cep-v25-slot-shell button",
      ".cep-v25-slot-shell select",
      ".cep-v25-slot-shell input[type='number']",
      ".cep-v25-slot-shell input[type='text']",
      ".cep-v25-slot-shell input[type='range']",
      ".cep-diag-strip button",
    ].join(", ");

    const smallTargets = [...document.querySelectorAll(interactiveSel)]
      .filter(el => {
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      })
      .map(el => {
        const r = el.getBoundingClientRect();
        return {
          tag: el.tagName,
          cls: el.className,
          text: (el.textContent || "").trim().slice(0, 20),
          w: Math.round(r.width * 10) / 10,
          h: Math.round(r.height * 10) / 10,
        };
      })
      .filter(item => item.h < 43.5);

    const cardAnim = getComputedStyle(document.querySelector(".cep-v25-card")).animationName;
    return { docOverflow, clippedCards, smallTargets, cardAnim };
  });

  assert.ok(mobileAudit.docOverflow <= 0, `390x844 移动端文档横向溢出必须为 0px，实际 ${mobileAudit.docOverflow}px`);
  assert.deepEqual(mobileAudit.clippedCards, [], "390x844 移动端卡片不得超出视口右边界");
  assert.deepEqual(mobileAudit.smallTargets, [], `390x844 移动端全部交互控件高度必须 >= 44px：${JSON.stringify(mobileAudit.smallTargets)}`);
  assert.equal(mobileAudit.cardAnim, "none", "data-motion='off' 时必须彻底关闭卡片入场动画");

  // 6. Empty-window deduplication + Honest awaiting-window diagnostics + HTTP 500 error banner + special-char CSS escaping
  const emptyWindowCheck = await page.evaluate(async () => {
    const tmp = document.createElement("div");
    tmp.className = "action-page";
    document.body.append(tmp);
    const host = document.createElement("div");
    tmp.append(host);
    await window.CompanionCepAuthorization.mount(host, {
      getTarget: () => null,
      api: async () => ({}),
      diagnosticsApi: async () => ({
        status: "ok",
        data: {
          ok: true,
          scope: "global",
          protocol_version: "2.5",
          extensions: [
            { extension_id: "ext_a", display_name: "扩展甲", status: "ready", code: "ok", message_zh: "拓展已接入并就绪", protocol_version: "2.5", requires_window_grant: true, auth_scope: "window_unselected", missing_capabilities: [], issues: [] },
            { extension_id: "ext_b", display_name: "扩展乙", status: "ready", code: "ok", message_zh: "扩展已注册并就绪", protocol_version: "2.5", requires_window_grant: true, auth_scope: "window_unselected", missing_capabilities: [], issues: [] },
          ],
        },
      }),
    });
    await new Promise(r => setTimeout(r, 80));
    const toolbarHidden = Boolean(host.querySelector(".cep-toolbar")?.hidden);
    const emptyMsgCount = host.querySelectorAll(".cep-picker-empty:not([hidden]), .cep-message[data-empty-window='true']").length;
    const visibleEmptyNotices = [...host.querySelectorAll(".cep-picker-empty, .cep-message")]
      .filter(el => el.getBoundingClientRect().height > 0).length;
    const badges = [...host.querySelectorAll("[data-cep-diag-badge]")].map(el => ({
      key: el.dataset.cepDiagBadge,
      text: el.textContent.trim(),
      cls: el.className,
    }));
    const reasons = [...host.querySelectorAll(".cep-diag-reason")].map(el => el.textContent.trim());
    const mobileCols = getComputedStyle(host.querySelector(".cep-diag-list")).gridTemplateColumns.split(" ").filter(Boolean).length;
    window.CompanionCepAuthorization.unmount(host);
    tmp.remove();

    // Verify 1-click grant when target === null displays clear Chinese guidance AND focuses real top-bar picker!
    const topWindowTrigger = document.createElement("button");
    topWindowTrigger.type = "button";
    topWindowTrigger.setAttribute("data-role-window-trigger", "");
    topWindowTrigger.textContent = "选择私聊窗口";
    document.body.prepend(topWindowTrigger);
    const noTargetWrap = document.createElement("div");
    noTargetWrap.className = "action-page";
    document.body.append(noTargetWrap);
    const noTargetHost = document.createElement("div");
    noTargetWrap.append(noTargetHost);
    window.__toasts = [];
    await window.CompanionCepAuthorization.mount(noTargetHost, {
      getTarget: () => null,
      api: async () => ({}),
      diagnosticsApi: async () => ({
        status: "ok",
        data: {
          ok: true,
          scope: "global",
          protocol_version: "2.5",
          extensions: [{
            extension_id: "ext_need_win",
            display_name: "待选窗扩展",
            status: "needs_authorization",
            code: "account_not_authorized",
            message_zh: "请先授予窗口权限",
            missing_capabilities: ["decision.infer"],
            protocol_version: "2.5",
            issues: [],
          }],
        },
      }),
    });
    await new Promise(r => setTimeout(r, 80));
    noTargetHost.querySelector('[data-cep-diag-grant="ext_need_win"]')?.click();
    const noTargetGuidance = noTargetHost.querySelector(".cep-message")?.textContent?.trim() || "";
    const noTargetFocusedRealPicker = document.activeElement === topWindowTrigger;
    const noTargetToasts = [...window.__toasts];
    window.CompanionCepAuthorization.unmount(noTargetHost);
    noTargetWrap.remove();
    topWindowTrigger.remove();

    // Verify HTTP 500 diagnostics failure renders visible error banner + retry button (never silently hides)
    const errHost = document.createElement("div");
    errHost.hidden = true;
    document.body.append(errHost);
    await window.CompanionCepSlotRenderer.mountDiagnostics(errHost, {
      force: true,
      api: async () => { throw Object.assign(new Error("后端诊断服务异常"), { status: 500 }); },
    });
    const diag500Visible = !errHost.hidden && Boolean(errHost.querySelector("[data-cep-diag-error-banner]"));
    const diag500Text = errHost.querySelector("[data-cep-diag-error-banner]")?.textContent?.trim() || "";
    const diag500Retry = Boolean(errHost.querySelector("[data-cep-diag-refresh]"));
    window.CompanionCepSlotRenderer.unmountDiagnostics(errHost);
    errHost.remove();

    // Verify special-character contribution_id / field key does not break querySelector
    const escHost = document.createElement("div");
    escHost.hidden = true;
    document.body.append(escHost);
    await window.CompanionCepSlotRenderer.mountSlot(escHost, "maintenance", {
      force: true,
      api: async (method, route, payload) => {
        if (route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              ok: true,
              contributions: [{
                contribution_id: 'ext.special:maintenance:"quoted"',
                extension_id: "ext.special",
                slot: "maintenance",
                section_id: "sec.1",
                title: "特殊字符标识",
                fields: [{ key: "cfg.flag", type: "bool", label: "开关", default: false }],
                values: { "cfg.flag": false },
              }],
            },
          };
        }
        return { status: "ok", data: { ok: true, values: payload.patch, message: "已同步" } };
      },
    });
    escHost.querySelector('[role="switch"]')?.click();
    await new Promise(r => setTimeout(r, 80));
    const escSynced = escHost.querySelector("[data-cep-card-status]")?.textContent?.trim() || "";
    window.CompanionCepSlotRenderer.unmountSlot(escHost);
    escHost.remove();

    // Verify 2 rapid failing edits (A -> B -> C while #1 is in flight) roll back to last server-confirmed value A (NEVER rejected B)!
    const rapidHost = document.createElement("div");
    rapidHost.hidden = true;
    document.body.append(rapidHost);
    const pendingResolvers = [];
    await window.CompanionCepSlotRenderer.mountSlot(rapidHost, "performance_tuning", {
      force: true,
      api: async (_method, route, payload) => {
        if (route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              ok: true,
              contributions: [{
                contribution_id: "ext.rapid:performance_tuning:sec",
                extension_id: "ext.rapid",
                slot: "performance_tuning",
                section_id: "sec",
                title: "并发回滚校验",
                fields: [{
                  key: "mode",
                  type: "enum",
                  label: "运行模式",
                  default: "A",
                  options: [
                    { value: "A", label: "模式A" },
                    { value: "B", label: "模式B" },
                    { value: "C", label: "模式C" },
                  ],
                }],
                values: { mode: "A" },
              }],
            },
          };
        }
        return new Promise((resolve, reject) => {
          pendingResolvers.push({ patch: payload.patch, resolve, reject });
        });
      },
    });
    const modeBBtn = rapidHost.querySelector('[data-cep-option-value="B"]');
    const modeCBtn = rapidHost.querySelector('[data-cep-option-value="C"]');
    modeBBtn?.click();
    modeCBtn?.click();
    await new Promise(r => setTimeout(r, 20));
    const rapidCalls = pendingResolvers.length;
    // Reject BOTH in-flight edits -> must roll back cleanly to server-confirmed "A" (NOT rejected "B")!
    pendingResolvers[0]?.reject(new Error("first failed"));
    pendingResolvers[1]?.reject(new Error("second failed"));
    await new Promise(r => setTimeout(r, 40));
    const activeAfterDoubleFail = rapidHost.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";

    // Now test edit #1 SUCCEEDS (A -> B), while edit #2 FAILS (B -> C) -> must roll back to server-confirmed "B"!
    pendingResolvers.length = 0;
    modeBBtn?.click();
    modeCBtn?.click();
    await new Promise(r => setTimeout(r, 20));
    pendingResolvers[0]?.resolve({ status: "ok", data: { ok: true, values: { mode: "B" } } });
    await new Promise(r => setTimeout(r, 10));
    pendingResolvers[1]?.reject(new Error("second failed after first committed"));
    await new Promise(r => setTimeout(r, 40));
    const activeAfterFirstOkSecondFail = rapidHost.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";

    window.CompanionCepSlotRenderer.unmountSlot(rapidHost);
    rapidHost.remove();

    // Verify cross-field out-of-order PATCH (slow field A returns stale {a:true, b:false} AFTER fast field B saved {b:true})
    const crossHost = document.createElement("div");
    crossHost.hidden = true;
    document.body.append(crossHost);
    const crossPending = [];
    await window.CompanionCepSlotRenderer.mountSlot(crossHost, "performance_tuning", {
      force: true,
      api: async (_method, route, payload) => {
        if (route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              ok: true,
              contributions: [{
                contribution_id: "ext.cross:performance_tuning:sec",
                extension_id: "ext.cross",
                slot: "performance_tuning",
                section_id: "sec",
                title: "跨字段并发防覆盖",
                fields: [
                  { key: "flag_a", type: "bool", label: "开关A", default: false },
                  { key: "flag_b", type: "bool", label: "开关B", default: false },
                ],
                values: { flag_a: false, flag_b: false },
              }],
            },
          };
        }
        return new Promise(resolve => {
          crossPending.push({ patch: payload.patch, resolve });
        });
      },
    });
    const swA = crossHost.querySelector('[data-cep-field="flag_a"] [role="switch"]');
    const swB = crossHost.querySelector('[data-cep-field="flag_b"] [role="switch"]');
    swA?.click();
    swB?.click();
    await new Promise(r => setTimeout(r, 20));
    // Resolve fast B first with stale A=false, then slow A with stale B=false!
    crossPending[1]?.resolve({ status: "ok", data: { ok: true, values: { flag_a: false, flag_b: true } } });
    await new Promise(r => setTimeout(r, 15));
    crossPending[0]?.resolve({ status: "ok", data: { ok: true, values: { flag_a: true, flag_b: false } } });
    await new Promise(r => setTimeout(r, 30));
    const crossFlagA = swA?.getAttribute("aria-checked");
    const crossFlagB = swB?.getAttribute("aria-checked");
    window.CompanionCepSlotRenderer.unmountSlot(crossHost);
    crossHost.remove();

    // Verify invalid input immediately cancels pending debounce timer for BOTH number and text fields
    const debounceHost = document.createElement("div");
    debounceHost.hidden = true;
    document.body.append(debounceHost);
    const debouncePatches = [];
    await window.CompanionCepSlotRenderer.mountSlot(debounceHost, "performance_tuning", {
      force: true,
      api: async (_method, route, payload) => {
        if (route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              ok: true,
              contributions: [{
                contribution_id: "ext.deb:performance_tuning:sec",
                extension_id: "ext.deb",
                slot: "performance_tuning",
                section_id: "sec",
                title: "防抖取消校验",
                fields: [
                  { key: "limit", type: "number", label: "上限", default: 50, min: 1, max: 100 },
                  { key: "tag", type: "text", label: "短名", default: "init", max_length: 6 },
                ],
                values: { limit: 50, tag: "init" },
              }],
            },
          };
        }
        debouncePatches.push(payload.patch);
        return { status: "ok", data: { ok: true, values: payload.patch } };
      },
    });
    const numEl = debounceHost.querySelector('[data-cep-input="limit"]');
    const txtEl = debounceHost.querySelector('[data-cep-input="tag"]');
    // Valid value schedules debounce, immediate invalid value MUST cancel pending timer!
    numEl.value = "99";
    numEl.dispatchEvent(new Event("input", { bubbles: true }));
    numEl.value = "999";
    numEl.dispatchEvent(new Event("input", { bubbles: true }));
    txtEl.value = "ok";
    txtEl.dispatchEvent(new Event("input", { bubbles: true }));
    txtEl.value = "too_long_value";
    txtEl.dispatchEvent(new Event("input", { bubbles: true }));
    await new Promise(r => setTimeout(r, 520));
    const debouncePatchCount = debouncePatches.length;
    const debounceNumVal = numEl.value;
    const debounceTxtVal = txtEl.value;
    window.CompanionCepSlotRenderer.unmountSlot(debounceHost);
    debounceHost.remove();

    // Verify warm-cache mountSlot does not redundantly tear down DOM & drop focus
    const warmHost = document.createElement("div");
    warmHost.hidden = true;
    document.body.append(warmHost);
    const warmApi = async (_method, route) => {
      if (route === "cep/contributions") {
        return {
          status: "ok",
          data: {
            ok: true,
            contributions: [{
              contribution_id: "ext.warm:maintenance:sec",
              extension_id: "ext.warm",
              slot: "maintenance",
              section_id: "sec",
              title: "热缓存保焦点",
              fields: [{ key: "note", type: "text", label: "备注", default: "hello" }],
              values: { note: "hello" },
            }],
          },
        };
      }
      return { status: "ok", data: { ok: true, values: {} } };
    };
    await window.CompanionCepSlotRenderer.mountSlot(warmHost, "maintenance", { api: warmApi });
    // Second mount hits warm cache synchronously; focus the painted input before microtask resolves!
    const mount2Promise = window.CompanionCepSlotRenderer.mountSlot(warmHost, "maintenance", { api: warmApi });
    const paintedInput = warmHost.querySelector('[data-cep-input="note"]');
    paintedInput?.focus();
    await mount2Promise;
    const warmSameNode = warmHost.querySelector('[data-cep-input="note"]') === paintedInput;
    const warmKeptFocus = document.activeElement === paintedInput;
    window.CompanionCepSlotRenderer.unmountSlot(warmHost);
    warmHost.remove();

    // Verify dual-mounted smart_upgrade hosts (hero + dialog simultaneously mounted):
    // 1) ZERO duplicate DOM IDs across both hosts
    // 2) Isolated per-host state (failed/rolled-back edit in dialog never corrupts hero)
    // 3) Committed toggle in dialog immediately syncs hero DOM + internal values, so clicking hero next sends false (not duplicate true) and syncs dialog back!
    // 4) Unmounting dialog leaves hero functional & synced cleanly.
    const dualHero = document.createElement("div");
    const dualDialog = document.createElement("div");
    dualHero.dataset.cepSlotVariant = "hero";
    dualDialog.dataset.cepSlotVariant = "dialog";
    dualHero.hidden = true;
    dualDialog.hidden = true;
    document.body.append(dualHero, dualDialog);
    const dualPatches = [];
    const dualServerState = { enabled: false, note: "init", tags: ["alpha"] };
    let dualFailNext = false;
    const dualApi = async (_method, route, payload) => {
      if (route === "cep/contributions") {
        return {
          status: "ok",
          data: {
            ok: true,
            contributions: [{
              contribution_id: "ext.dual:smart_upgrade:sec",
              extension_id: "ext.dual",
              slot: "smart_upgrade",
              section_id: "sec",
              title: "双挂载同步校验",
              fields: [
                { key: "enabled", type: "bool", label: "开启联动", description: "同时在主页与弹窗渲染", default: false },
                { key: "note", type: "text", label: "短备注", default: "init", max_length: 20 },
                { key: "tags", type: "tags", label: "关键词", default: ["alpha"] },
              ],
              values: { enabled: dualServerState.enabled, note: dualServerState.note, tags: [...dualServerState.tags] },
            }],
          },
        };
      }
      dualPatches.push(structuredClone(payload.patch));
      if (dualFailNext) {
        dualFailNext = false;
        throw Object.assign(new Error("dual rollback"), { data: { message_zh: "模拟保存失败" } });
      }
      if (Object.prototype.hasOwnProperty.call(payload.patch, "enabled")) dualServerState.enabled = Boolean(payload.patch.enabled);
      if (Object.prototype.hasOwnProperty.call(payload.patch, "note")) dualServerState.note = String(payload.patch.note);
      if (Object.prototype.hasOwnProperty.call(payload.patch, "tags")) dualServerState.tags = [...payload.patch.tags];
      return {
        status: "ok",
        data: {
          ok: true,
          values: { enabled: dualServerState.enabled, note: dualServerState.note, tags: [...dualServerState.tags] },
        },
      };
    };
    await window.CompanionCepSlotRenderer.mountSlot(dualHero, "smart_upgrade", { api: dualApi });
    await window.CompanionCepSlotRenderer.mountSlot(dualDialog, "smart_upgrade", { api: dualApi });

    const dualAllIds = [
      ...Array.from(dualHero.querySelectorAll("[id]")).map(el => el.id),
      ...Array.from(dualDialog.querySelectorAll("[id]")).map(el => el.id),
    ];
    const dualUniqueIdCount = new Set(dualAllIds).size;
    const dualTotalIdCount = dualAllIds.length;

    const heroSw = dualHero.querySelector('[data-cep-input="enabled"]');
    const dialogSw = dualDialog.querySelector('[data-cep-input="enabled"]');
    const heroNote = dualHero.querySelector('[data-cep-input="note"]');
    const dialogNote = dualDialog.querySelector('[data-cep-input="note"]');

    // Failed toggle in dialog must roll back dialog and leave hero completely untouched
    dualFailNext = true;
    dialogSw.click();
    await new Promise(r => setTimeout(r, 40));
    const dualHeroAfterDialogFail = heroSw.getAttribute("aria-checked");
    const dualDialogAfterDialogFail = dialogSw.getAttribute("aria-checked");

    // Successful toggle OFF -> ON in dialog must sync hero DOM + internal state
    dialogSw.click();
    await new Promise(r => setTimeout(r, 40));
    const dualHeroAfterDialogOn = heroSw.getAttribute("aria-checked");
    const dualDialogAfterDialogOn = dialogSw.getAttribute("aria-checked");

    // Next click on hero must toggle ON -> OFF (sending enabled: false!) and sync dialog back to false
    heroSw.click();
    await new Promise(r => setTimeout(r, 40));
    const dualHeroAfterHeroOff = heroSw.getAttribute("aria-checked");
    const dualDialogAfterHeroOff = dialogSw.getAttribute("aria-checked");

    // Text update in dialog + blur must also sync hero input value
    dialogNote.value = "synced_note";
    dialogNote.dispatchEvent(new Event("blur", { bubbles: true }));
    await new Promise(r => setTimeout(r, 40));
    const dualHeroNoteAfterDialog = heroNote.value;

    // Unmount dialog, verify hero remains intact and can still toggle ON
    window.CompanionCepSlotRenderer.unmountSlot(dualDialog);
    dualDialog.remove();
    heroSw.click();
    await new Promise(r => setTimeout(r, 40));
    const dualHeroAfterDialogUnmount = heroSw.getAttribute("aria-checked");
    window.CompanionCepSlotRenderer.unmountSlot(dualHero);
    dualHero.remove();

    // Verify clicking "刷新诊断" after external revocation stays amber needs_authorization (ZERO false green!)
    const refreshDiagHost = document.createElement("div");
    refreshDiagHost.hidden = true;
    document.body.append(refreshDiagHost);
    let serverRevokedNow = false;
    let diagOnRefreshCalls = 0;
    const staleFrozenGrants = {
      extensions: [{
        extension_id: "ext_live_revoke",
        requested: ["decision.infer"],
        granted: ["decision.infer"],
        needs_review: false,
      }],
    };
    const revokeDiagApi = async () => ({
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "window",
        extensions: [serverRevokedNow
          ? {
              extension_id: "ext_live_revoke",
              display_name: "实时撤权校验扩展",
              status: "needs_authorization",
              code: "account_not_authorized",
              message_zh: "授权已在另一端撤销",
              missing_capabilities: ["decision.infer"],
              issues: [],
            }
          : {
              extension_id: "ext_live_revoke",
              display_name: "实时撤权校验扩展",
              status: "ready",
              code: "ok",
              message_zh: "当前窗口授权正常",
              missing_capabilities: [],
              issues: [],
            }],
      },
    });
    await window.CompanionCepSlotRenderer.mountDiagnostics(refreshDiagHost, {
      api: revokeDiagApi,
      target: { bot_id: "b1", target_id: "t1", role_id: "r1" },
      windowGrants: staleFrozenGrants,
      onRefresh: async () => { diagOnRefreshCalls += 1; },
    });
    const diagBadgeBeforeRevoke = refreshDiagHost.querySelector('[data-cep-diag-badge]')?.dataset?.cepDiagBadge || "";
    serverRevokedNow = true;
    refreshDiagHost.querySelector('[data-cep-diag-refresh]')?.click();
    await new Promise(r => setTimeout(r, 40));
    const diagBadgeAfterRevoke = refreshDiagHost.querySelector('[data-cep-diag-badge]')?.dataset?.cepDiagBadge || "";
    window.CompanionCepSlotRenderer.unmountDiagnostics(refreshDiagHost);
    refreshDiagHost.remove();

    // Verify syncHost(document) honors focus-safe defer inside [data-cep-contrib-slot="smart_upgrade"]
    // without clobbering focused draft inputs, detaching sibling slots, or getting stuck in deferredHosts!
    const syncWrap = document.createElement("div");
    syncWrap.id = "expSyncDeferWrap";
    syncWrap.innerHTML = window.CompanionExperiencePresets.renderCard({ variant: "hero", surface: "test" });
    const siblingDialogWrap = document.createElement("div");
    siblingDialogWrap.innerHTML = '<div class="cep-contrib-slot-host" data-cep-contrib-slot="smart_upgrade" data-cep-slot-variant="dialog" hidden></div>';
    document.body.append(syncWrap, siblingDialogWrap);
    window.__mockState.installed = true;
    window.__mockState.contribs.smart_upgrade = [{
      contribution_id: "ext.defer:smart_upgrade:sec",
      extension_id: "ext.defer",
      slot: "smart_upgrade",
      section_id: "sec",
      title: "焦点保护测试",
      fields: [{ key: "draft_note", type: "text", label: "草稿输入", default: "initial", max_length: 40 }],
      values: { draft_note: "initial" },
    }];
    window.CompanionCepSlotRenderer.invalidateCache("smart_upgrade");
    window.CompanionExperiencePresets.hydrateDynamicSlots(syncWrap);
    window.CompanionExperiencePresets.hydrateDynamicSlots(siblingDialogWrap);
    await new Promise(r => setTimeout(r, 60));

    const heroHostBefore = syncWrap.querySelector("[data-experience-presets-host]");
    const focusedInput = syncWrap.querySelector('[data-cep-input="draft_note"]');
    const siblingDialogInput = siblingDialogWrap.querySelector('[data-cep-input="draft_note"]');
    focusedInput.focus();
    focusedInput.value = "unsaved-typing";
    focusedInput.dispatchEvent(new Event("input", { bubbles: true }));

    // Call syncHost(syncWrap) AND syncHost(document) while focused -> MUST defer syncWrap, preserve exact node, focus, draft text, AND sibling dialog node!
    const syncWhileFocusedReturned = window.CompanionExperiencePresets.syncHost(syncWrap);
    window.CompanionExperiencePresets.syncHost(document);
    await new Promise(r => setTimeout(r, 40));
    const deferSameNode = syncWrap.querySelector('[data-cep-input="draft_note"]') === focusedInput;
    const deferKeptFocus = document.activeElement === focusedInput;
    const deferKeptDraft = focusedInput.value === "unsaved-typing";
    const deferConnected = focusedInput.isConnected === true;
    const deferSiblingUntouched = siblingDialogWrap.querySelector('[data-cep-input="draft_note"]') === siblingDialogInput;

    // Blur focused input -> deferred host MUST cleanly resume (in-place hero patch or replacement, never stuck in deferredHosts!)
    // Also sibling dialog slot outside syncWrap must STILL not be remounted!
    const syncSeqBeforeBlur = Number(heroHostBefore?.dataset?.expSyncSeq || 0);
    focusedInput.blur();
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 60))));
    const heroHostAfterBlur = syncWrap.querySelector("[data-experience-presets-host]");
    const deferResumedAndReplaced = heroHostAfterBlur !== null
      && (heroHostAfterBlur !== heroHostBefore || Number(heroHostAfterBlur.dataset?.expSyncSeq || 0) > syncSeqBeforeBlur);
    const deferRehydratedInput = Boolean(syncWrap.querySelector('[data-cep-input="draft_note"]'));
    const deferSiblingStillUntouched = siblingDialogWrap.querySelector('[data-cep-input="draft_note"]') === siblingDialogInput;

    for (const s of [...syncWrap.querySelectorAll("[data-cep-contrib-slot]"), ...siblingDialogWrap.querySelectorAll("[data-cep-contrib-slot]")]) {
      window.CompanionCepSlotRenderer.unmountSlot(s);
    }
    syncWrap.remove();
    siblingDialogWrap.remove();

    return { toolbarHidden, emptyMsgCount, visibleEmptyNotices, badges, reasons, mobileCols, noTargetGuidance, noTargetFocusedRealPicker, noTargetToasts, diag500Visible, diag500Text, diag500Retry, escSynced, rapidCalls, activeAfterDoubleFail, activeAfterFirstOkSecondFail, crossFlagA, crossFlagB, debouncePatchCount, debounceNumVal, debounceTxtVal, warmSameNode, warmKeptFocus, dualUniqueIdCount, dualTotalIdCount, dualPatches, dualHeroAfterDialogFail, dualDialogAfterDialogFail, dualHeroAfterDialogOn, dualDialogAfterDialogOn, dualHeroAfterHeroOff, dualDialogAfterHeroOff, dualHeroNoteAfterDialog, dualHeroAfterDialogUnmount, diagBadgeBeforeRevoke, diagBadgeAfterRevoke, diagOnRefreshCalls, syncWhileFocusedReturned, deferSameNode, deferKeptFocus, deferKeptDraft, deferConnected, deferSiblingUntouched, deferResumedAndReplaced, deferRehydratedInput, deferSiblingStillUntouched };
  });
  assert.equal(emptyWindowCheck.syncWhileFocusedReturned, false, "焦点在 smart_upgrade 槽位输入框内时 syncHost(document) 必须推迟刷新并返回 false");
  assert.equal(emptyWindowCheck.deferSameNode, true, "推迟刷新期间不得卸载或重建已聚焦的输入框 DOM 节点");
  assert.equal(emptyWindowCheck.deferKeptFocus, true, "推迟刷新期间必须保持输入框焦点");
  assert.equal(emptyWindowCheck.deferKeptDraft, true, "推迟刷新期间必须保留用户未保存的草稿内容");
  assert.equal(emptyWindowCheck.deferConnected, true, "推迟刷新期间聚焦节点必须保持挂载在 DOM 中");
  assert.equal(emptyWindowCheck.deferSiblingUntouched, true, "syncHost(document) 不得重挂无关兄弟/弹窗 smart_upgrade 槽位");
  assert.equal(emptyWindowCheck.deferResumedAndReplaced, true, "输入框失焦后被推迟的 host 必须干净恢复刷新而非永久卡在 deferredHosts");
  assert.equal(emptyWindowCheck.deferRehydratedInput, true, "恢复刷新后的新 host 必须自动重新挂载 smart_upgrade 动态槽位");
  assert.equal(emptyWindowCheck.deferSiblingStillUntouched, true, "host 恢复刷新后仍不得触碰父级外的兄弟/弹窗 smart_upgrade 槽位");
  assert.equal(emptyWindowCheck.diagBadgeBeforeRevoke, "ready", "撤权前诊断应为 ready");
  assert.equal(emptyWindowCheck.diagOnRefreshCalls, 1, "点击刷新诊断应触发 onRefresh 同步权限快照");
  assert.equal(emptyWindowCheck.diagBadgeAfterRevoke, "needs_authorization", "外部撤权后点击刷新诊断必须呈现琥珀待授权，绝不能被陈旧 windowGrants 洗绿为 ready");
  assert.ok(emptyWindowCheck.dualTotalIdCount >= 10, `双挂载应渲染完整 label/desc/input ID，实际 ${emptyWindowCheck.dualTotalIdCount}`);
  assert.equal(emptyWindowCheck.dualUniqueIdCount, emptyWindowCheck.dualTotalIdCount, "同槽双挂载（hero + dialog）绝不能产生任何重复 DOM id");
  assert.equal(emptyWindowCheck.dualHeroAfterDialogFail, "false", "dialog 保存失败回滚不得污染 hero 状态");
  assert.equal(emptyWindowCheck.dualDialogAfterDialogFail, "false", "dialog 保存失败应干净回滚到 false");
  assert.equal(emptyWindowCheck.dualHeroAfterDialogOn, "true", "dialog 开启开关保存成功后，同槽 hero DOM 必须实时同步为 true");
  assert.equal(emptyWindowCheck.dualDialogAfterDialogOn, "true");
  assert.equal(emptyWindowCheck.dualHeroAfterHeroOff, "false", "点击已同步的 hero 开关必须正常切换为 false，而非发出重复 true");
  assert.equal(emptyWindowCheck.dualDialogAfterHeroOff, "false", "hero 保存成功后，同槽 dialog DOM 必须实时同步为 false");
  assert.equal(emptyWindowCheck.dualHeroNoteAfterDialog, "synced_note", "dialog 修改文本并保存后，hero 文本框必须实时同步");
  assert.equal(emptyWindowCheck.dualHeroAfterDialogUnmount, "true", "卸载 dialog 后 hero 必须继续正常交互");
  assert.deepEqual(
    emptyWindowCheck.dualPatches,
    [
      { enabled: true }, // failed attempt in dialog
      { enabled: true }, // succeeded in dialog -> synced hero
      { enabled: false }, // toggled cleanly from hero -> synced dialog
      { note: "synced_note" }, // text sync
      { enabled: true }, // hero toggle after dialog unmounted
    ],
    "双挂载交互序列的 PATCH 载荷必须严格按真实状态演进，绝不重复提交旧值",
  );
  assert.equal(emptyWindowCheck.crossFlagA, "true", "跨字段乱序响应中，快字段 B 的旧快照绝不能覆盖慢字段 A");
  assert.equal(emptyWindowCheck.crossFlagB, "true", "跨字段乱序响应中，慢字段 A 的旧快照绝不能把快字段 B 覆盖回 false");
  assert.equal(emptyWindowCheck.debouncePatchCount, 0, "输入合法值后紧跟非法值必须立即取消待发防抖定时器，零错误 PATCH");
  assert.equal(emptyWindowCheck.debounceNumVal, "999", "非法数字草稿不得被已取消的旧防抖覆盖");
  assert.equal(emptyWindowCheck.debounceTxtVal, "too_long_value", "非法文本草稿不得被已取消的旧防抖覆盖");
  assert.equal(emptyWindowCheck.warmSameNode, true, "命中热缓存的 mountSlot 不得重复重建 DOM 节点");
  assert.equal(emptyWindowCheck.warmKeptFocus, true, "命中热缓存的 mountSlot 必须保持当前输入框焦点");
  assert.equal(emptyWindowCheck.rapidCalls, 2, "两次连续点击应发起 2 次在途请求");
  assert.equal(emptyWindowCheck.activeAfterDoubleFail, "A", "连续两次在途编辑均失败时必须回滚到服务端已确认原值 A，绝不能回滚到首次被拒的乐观值 B");
  assert.equal(emptyWindowCheck.activeAfterFirstOkSecondFail, "B", "首次提交成功而二次提交失败时必须回滚到最新服务端已确认值 B");
  assert.ok(emptyWindowCheck.noTargetGuidance.includes("选择对应的私聊窗口"), "未选窗口点击一键前往授权应给出清晰中文引导而非静默无响应");
  assert.equal(emptyWindowCheck.noTargetFocusedRealPicker, true, "未选窗口点击一键前往授权必须聚焦顶部真实私聊窗口选择器 [data-role-window-trigger]");
  assert.equal(emptyWindowCheck.noTargetToasts.some(t => t.includes("待选窗扩展")), true, "未选窗口点击一键前往授权应同步触发提示");
  assert.equal(emptyWindowCheck.diag500Visible, true, "HTTP 500 诊断失败必须渲染错误提示条而非静默隐藏");
  assert.ok(emptyWindowCheck.diag500Text.includes("后端诊断服务异常"));
  assert.equal(emptyWindowCheck.diag500Retry, true, "HTTP 500 诊断失败必须提供重试按钮");
  assert.equal(emptyWindowCheck.escSynced, "已同步", "含特殊字符的 contribution_id 与 field key 必须安全转义并完成保存");
  assert.equal(emptyWindowCheck.toolbarHidden, true, "未选择私聊窗口时必须隐藏冗余的扩展选择器与禁用重新读取按钮");
  assert.equal(emptyWindowCheck.visibleEmptyNotices, 1, "未选择私聊窗口时仅允许展示一条干净空态提示，禁止重复提示");
  assert.equal(emptyWindowCheck.mobileCols, 1, "390px 移动端诊断卡片必须干净收起为单列");
  assert.ok(emptyWindowCheck.badges.every(b => b.key === "awaiting_window" && b.text === "已接入 · 待选窗口" && !b.cls.includes("cep-diag-badge--ok")),
    `未选择私聊窗口时，需要窗口授权的扩展绝不能假冒绿灯已就绪：${JSON.stringify(emptyWindowCheck.badges)}`);
  assert.equal(new Set(emptyWindowCheck.reasons).size, 1, "未选择窗口时的诊断说明文案必须统一一致");
  assert.ok(emptyWindowCheck.reasons[0].includes("选择私聊窗口"), "未选择窗口时的诊断说明应引导选择私聊窗口核验授权");

  // ── Deferred blur-PATCH survival, Tab focus protection, maintenance guard, IME composition, non-window auth CTA & reload sequencing ──
  const lifecycleCheck = await page.evaluate(async () => {
    window.CompanionCepSlotRenderer.resetForTesting();

    // 1. Delayed blur-flushed PATCH (80ms) during deferred experience-presets syncHost + Tab between fields
    let serverA = "initial_a";
    let serverB = "initial_b";
    let serverTags = ["默认"];
    const patchLog = [];
    const toastLog = [];
    let patchDelayMs = 80;
    let rejectNextPatch = false;

    const delayedApi = async (method, route, payload) => {
      if (method === "GET" && route === "cep/contributions") {
        return {
          status: "ok",
          data: {
            slot: payload?.slot || "smart_upgrade",
            contributions: [{
              contribution_id: "ext_lifecycle:slot:sec",
              extension_id: "ext_lifecycle",
              display_name: "生命周期校验扩展",
              slot: payload?.slot || "smart_upgrade",
              section_id: "sec",
              title: "编辑保护测试",
              fields: [
                { key: "draft_a", type: "text", label: "草稿 A", default: "initial_a", max_length: 40 },
                { key: "draft_b", type: "text", label: "草稿 B", default: "initial_b", max_length: 40 },
                { key: "draft_tags", type: "tags", label: "标签列表", default: ["默认"], max_items: 6, max_item_length: 20 },
              ],
              values: { draft_a: serverA, draft_b: serverB, draft_tags: [...serverTags] },
            }],
          },
        };
      }
      if (method === "POST" && route === "cep/contributions/patch") {
        patchLog.push({ ...payload.patch });
        if (patchDelayMs > 0) await new Promise(r => setTimeout(r, patchDelayMs));
        if (rejectNextPatch) {
          rejectNextPatch = false;
          const err = new Error("服务端拒绝保存草稿");
          err.status = 400;
          throw err;
        }
        if (Object.prototype.hasOwnProperty.call(payload.patch, "draft_a")) serverA = payload.patch.draft_a;
        if (Object.prototype.hasOwnProperty.call(payload.patch, "draft_b")) serverB = payload.patch.draft_b;
        if (Object.prototype.hasOwnProperty.call(payload.patch, "draft_tags")) serverTags = [...payload.patch.draft_tags];
        return {
          status: "ok",
          data: {
            ok: true,
            values: { draft_a: serverA, draft_b: serverB, draft_tags: [...serverTags] },
          },
        };
      }
      return { status: "ok", data: {} };
    };

    const origProductRequest = window.CompanionProduct.request;
    window.CompanionProduct.request = delayedApi;
    try {
      const wrap = document.createElement("div");
      wrap.innerHTML = window.CompanionExperiencePresets.renderCard({ variant: "hero" });
      document.body.appendChild(wrap);
      window.CompanionExperiencePresets.hydrateDynamicSlots(wrap);
      await new Promise(r => setTimeout(r, 40));

      const hostBefore = wrap.querySelector("[data-experience-presets-host]");
      const inputA = wrap.querySelector('[data-cep-input="draft_a"]');
      const inputB = wrap.querySelector('[data-cep-input="draft_b"]');

      // 1a. Tabbing from inputA -> inputB while syncHost is deferred MUST NOT tear down host or drop focus from inputB
      inputA.focus();
      const syncReturnedWhileFocused = window.CompanionExperiencePresets.syncHost(wrap);
      inputB.focus();
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 40))));
      const tabSameHost = wrap.querySelector("[data-experience-presets-host]") === hostBefore;
      const tabKeptInputB = wrap.querySelector('[data-cep-input="draft_b"]') === inputB;
      const tabKeptFocusOnB = document.activeElement === inputB;
      const tabSlotStillBusy = window.CompanionCepSlotRenderer.isSlotBusy(wrap);

      // 1b. Type in inputB, then blur -> triggers 80ms PATCH -> host MUST NOT replace at ~16ms rAF!
      inputB.value = "saved-on-blur";
      inputB.dispatchEvent(new Event("input", { bubbles: true }));
      inputB.blur();
      // Check at ~25ms (past first 16ms rAF, while 80ms PATCH is STILL in flight!)
      await new Promise(r => setTimeout(r, 25));
      const stillAliveMidPatch = wrap.querySelector("[data-experience-presets-host]") === hostBefore;
      const busyMidPatch = window.CompanionCepSlotRenderer.isSlotBusy(wrap);

      // Wait for 80ms PATCH to finish + rAF resume
      const syncSeqBeforeSettle = Number(hostBefore?.dataset?.expSyncSeq || 0);
      await new Promise(r => setTimeout(r, 120));
      const hostAfterSettle = wrap.querySelector("[data-experience-presets-host]");
      const replacedAfterSettle = hostAfterSettle !== null
        && (hostAfterSettle !== hostBefore || Number(hostAfterSettle.dataset?.expSyncSeq || 0) > syncSeqBeforeSettle);
      const inputBAfterSettle = wrap.querySelector('[data-cep-input="draft_b"]')?.value || "";

      // 2. Maintenance slot busy guard + whenSlotIdle
      const maintHost = document.createElement("div");
      maintHost.dataset.cepContribSlot = "maintenance";
      document.body.appendChild(maintHost);
      await window.CompanionCepSlotRenderer.mountSlot(maintHost, "maintenance", {
        api: delayedApi,
        onToast: msg => { toastLog.push(msg); return true; },
      });
      let maintIdleFired = 0;
      const maintInputA = maintHost.querySelector('[data-cep-input="draft_a"]');
      maintInputA.focus();
      const maintBusyOnFocus = window.CompanionCepSlotRenderer.isSlotBusy(maintHost);
      window.CompanionCepSlotRenderer.whenSlotIdle(maintHost, () => { maintIdleFired += 1; });
      maintInputA.value = "maint-saved";
      maintInputA.dispatchEvent(new Event("input", { bubbles: true }));
      maintInputA.blur();
      await new Promise(r => setTimeout(r, 25));
      const maintFiredMidPatch = maintIdleFired;
      await new Promise(r => setTimeout(r, 120));
      const maintFiredAfterPatch = maintIdleFired;

      // 3. Aborted host mid-flight belt-and-suspenders:
      // 3a. Succeeding PATCH after explicit unmountSlot STILL updates cache so next mount sees saved value!
      const abortHost = document.createElement("div");
      abortHost.dataset.cepContribSlot = "performance_tuning";
      document.body.appendChild(abortHost);
      await window.CompanionCepSlotRenderer.mountSlot(abortHost, "performance_tuning", {
        api: delayedApi,
        onToast: msg => { toastLog.push(msg); return true; },
      });
      const abortInputA = abortHost.querySelector('[data-cep-input="draft_a"]');
      abortInputA.value = "confirmed-after-unmount";
      abortInputA.dispatchEvent(new Event("blur"));
      // Unmount immediately while 80ms PATCH is in flight!
      window.CompanionCepSlotRenderer.unmountSlot(abortHost);
      await new Promise(r => setTimeout(r, 120));
      await window.CompanionCepSlotRenderer.mountSlot(abortHost, "performance_tuning", {
        api: delayedApi,
        onToast: msg => { toastLog.push(msg); return true; },
      });
      const remountedValueAfterMidFlightUnmount = abortHost.querySelector('[data-cep-input="draft_a"]')?.value || "";

      // 3b. Failing PATCH after explicit unmountSlot STILL emits error toast (never silently swallowed!)
      rejectNextPatch = true;
      const toastsBeforeAbortFail = toastLog.length;
      const abortInputA2 = abortHost.querySelector('[data-cep-input="draft_a"]');
      abortInputA2.value = "will-fail-after-unmount";
      abortInputA2.dispatchEvent(new Event("blur"));
      window.CompanionCepSlotRenderer.unmountSlot(abortHost);
      await new Promise(r => setTimeout(r, 120));
      const abortFailToast = toastLog.slice(toastsBeforeAbortFail);

      // 4. Chinese Pinyin IME isComposing guard on BOTH text & tags inputs
      patchDelayMs = 0;
      const imeHost = document.createElement("div");
      imeHost.dataset.cepContribSlot = "laya_center";
      document.body.appendChild(imeHost);
      await window.CompanionCepSlotRenderer.mountSlot(imeHost, "laya_center", { api: delayedApi });
      const patchesBeforeIme = patchLog.length;
      const imeText = imeHost.querySelector('[data-cep-input="draft_a"]');
      const imeTags = imeHost.querySelector('[data-cep-input="draft_tags"]');

      // Simulate Pinyin composition on text input: compositionstart -> input -> Enter(229) -> wait >450ms
      imeText.dispatchEvent(new CompositionEvent("compositionstart", { data: "nihao" }));
      imeText.value = "ni'hao";
      imeText.dispatchEvent(new Event("input", { bubbles: true }));
      const imeTextEnter = new KeyboardEvent("keydown", { key: "Enter", keyCode: 229, isComposing: true, bubbles: true, cancelable: true });
      imeText.dispatchEvent(imeTextEnter);
      // Simulate Pinyin composition on tags input: compositionstart -> Enter(229)
      imeTags.dispatchEvent(new CompositionEvent("compositionstart", { data: "pinyin" }));
      imeTags.value = "pin'yin";
      const imeTagsEnter = new KeyboardEvent("keydown", { key: "Enter", keyCode: 229, isComposing: true, bubbles: true, cancelable: true });
      imeTags.dispatchEvent(imeTagsEnter);
      await new Promise(r => setTimeout(r, 520));
      const patchesDuringIme = patchLog.length - patchesBeforeIme;
      const tagsDraftIntactDuringIme = imeTags.value;

      // Finish composition and commit real Chinese text + tag
      imeText.value = "你好世界";
      imeText.dispatchEvent(new CompositionEvent("compositionend", { data: "你好世界" }));
      imeText.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      imeTags.value = "中文标签";
      imeTags.dispatchEvent(new CompositionEvent("compositionend", { data: "中文标签" }));
      imeTags.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 50));
      const patchesAfterIme = patchLog.slice(patchesBeforeIme);

      // 5. Non-window auth diagnostics hides misleading window-grant CTA & shows host/credential guidance
      const nonWinDiagHost = document.createElement("div");
      document.body.appendChild(nonWinDiagHost);
      await window.CompanionCepSlotRenderer.mountDiagnostics(nonWinDiagHost, {
        force: true,
        api: async () => ({
          status: "ok",
          data: {
            protocol_version: "2.5",
            scope: "window",
            extensions: [{
              extension_id: "ext_cred_only",
              display_name: "宿主凭据扩展",
              status: "needs_authorization",
              code: "host_account_grant_required",
              message_zh: "请在宿主配置中绑定账号凭据",
              missing_capabilities: [],
              issues: [],
            }],
          },
        }),
        onGrantAction: () => {},
      });
      const nonWinHasGrantBtn = Boolean(nonWinDiagHost.querySelector("[data-cep-diag-grant]"));
      const nonWinGuidanceText = nonWinDiagHost.querySelector("[data-cep-diag-non-window-auth]")?.textContent || "";

      // 5b. Non-window auth diagnostics with POPULATED missing_capabilities MUST STILL hide window-grant CTA
      const nonWinPopulatedHost = document.createElement("div");
      document.body.appendChild(nonWinPopulatedHost);
      await window.CompanionCepSlotRenderer.mountDiagnostics(nonWinPopulatedHost, {
        force: true,
        api: async () => ({
          status: "ok",
          data: {
            protocol_version: "2.5",
            scope: "window",
            extensions: [{
              extension_id: "ext_cred_with_caps",
              display_name: "含缺项的宿主凭据扩展",
              status: "needs_authorization",
              code: "host_account_grant_required",
              message_zh: "请先在宿主配置中完成账号授权",
              missing_capabilities: ["decision.infer"],
              issues: [{
                status: "needs_authorization",
                code: "host_account_grant_required",
                message_zh: "请先在宿主配置中完成账号授权",
                missing_capabilities: ["decision.infer"],
              }],
            }],
          },
        }),
        onGrantAction: () => {},
      });
      const nonWinPopulatedHasGrantBtn = Boolean(nonWinPopulatedHost.querySelector("[data-cep-diag-grant]"));
      const nonWinPopulatedGuidance = nonWinPopulatedHost.querySelector("[data-cep-diag-non-window-auth]")?.textContent || "";
      window.CompanionCepSlotRenderer.unmountDiagnostics(nonWinPopulatedHost);
      nonWinPopulatedHost.remove();

      // 5c. Debounced early-return deadlock guard: number edit 50 -> 99 -> 50 + blur before 360ms MUST still settle whenSlotIdle
      const numDeadlockWrap = document.createElement("div");
      numDeadlockWrap.innerHTML = window.CompanionExperiencePresets.renderCard({ variant: "hero" });
      document.body.appendChild(numDeadlockWrap);
      const numApi = async (method, route) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_num_revert:smart_upgrade:sec",
                extension_id: "ext_num_revert",
                display_name: "数值回退防死锁测试",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "数值防抖测试",
                fields: [{ key: "threshold", type: "number", label: "阈值", default: 50, min: 0, max: 100 }],
                values: { threshold: 50 },
              }],
            },
          };
        }
        return { status: "ok", data: { ok: true, values: { threshold: 50 } } };
      };
      window.CompanionProduct.request = numApi;
      window.CompanionCepSlotRenderer.invalidateCache("smart_upgrade");
      window.CompanionExperiencePresets.hydrateDynamicSlots(numDeadlockWrap);
      await new Promise(r => setTimeout(r, 40));
      const numHostBefore = numDeadlockWrap.querySelector("[data-experience-presets-host]");
      const numInput = numDeadlockWrap.querySelector('input[type="number"]');
      numInput.focus();
      numInput.value = "99";
      numInput.dispatchEvent(new Event("input", { bubbles: true }));
      numInput.value = "50";
      numInput.dispatchEvent(new Event("input", { bubbles: true }));
      const numDeferredReturn = window.CompanionExperiencePresets.syncHost(numDeadlockWrap);
      numInput.blur();
      // Wait past 360ms debounce + rAF resume
      const numSyncSeqBefore = Number(numHostBefore?.dataset?.expSyncSeq || 0);
      await new Promise(r => setTimeout(r, 460));
      const numHostAfter = numDeadlockWrap.querySelector("[data-experience-presets-host]");
      const numDeadlockResolved = numHostAfter !== null
        && (numHostAfter !== numHostBefore || Number(numHostAfter.dataset?.expSyncSeq || 0) > numSyncSeqBefore);
      const numSubsequentSyncReturned = window.CompanionExperiencePresets.syncHost(numDeadlockWrap);
      for (const h of numDeadlockWrap.querySelectorAll("[data-cep-contrib-slot]")) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
      }
      numDeadlockWrap.remove();

      // 5d. Overlapping same-field edits across dual-mounted hosts: A->B commits while B->C is in flight and later rejects -> hero & cache sync to B!
      const dualWrap1 = document.createElement("div");
      const dualWrap2 = document.createElement("div");
      dualWrap1.dataset.cepContribSlot = "smart_upgrade";
      dualWrap2.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(dualWrap1, dualWrap2);
      let overlapCallCount = 0;
      let resolveFirstOverlap;
      let rejectSecondOverlap;
      const overlapApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_overlap:smart_upgrade:sec",
                extension_id: "ext_overlap",
                display_name: "并发双挂同步测试",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "双挂重叠编辑",
                fields: [{
                  key: "mode",
                  type: "enum",
                  label: "模式",
                  default: "A",
                  options: [
                    { value: "A", label: "A" },
                    { value: "B", label: "B" },
                    { value: "C", label: "C" },
                  ],
                }],
                values: { mode: "A" },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          overlapCallCount += 1;
          if (overlapCallCount === 1) {
            await new Promise(r => { resolveFirstOverlap = r; });
            return { status: "ok", data: { ok: true, values: { mode: payload.patch.mode } } };
          }
          await new Promise((_, rej) => { rejectSecondOverlap = rej; });
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(dualWrap1, "smart_upgrade", { api: overlapApi });
      await window.CompanionCepSlotRenderer.mountSlot(dualWrap2, "smart_upgrade", { api: overlapApi });
      const btnB = dualWrap1.querySelector('[data-cep-option-value="B"]');
      const btnC = dualWrap1.querySelector('[data-cep-option-value="C"]');
      btnB.click();
      await new Promise(r => setTimeout(r, 10));
      btnC.click();
      await new Promise(r => setTimeout(r, 10));
      resolveFirstOverlap();
      await new Promise(r => setTimeout(r, 20));
      rejectSecondOverlap(Object.assign(new Error("C rejected"), { status: 400 }));
      await new Promise(r => setTimeout(r, 30));
      const overlapOriginVal = dualWrap1.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";
      const overlapSiblingVal = dualWrap2.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";
      const dualWrap3 = document.createElement("div");
      dualWrap3.dataset.cepContribSlot = "smart_upgrade";
      document.body.appendChild(dualWrap3);
      await window.CompanionCepSlotRenderer.mountSlot(dualWrap3, "smart_upgrade", { api: overlapApi });
      const overlapCachedVal = dualWrap3.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";
      for (const h of [dualWrap1, dualWrap2, dualWrap3]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 5e. mountSlot background refresh on expired cache MUST NOT wipe an actively focused input!
      const bgFocusHost = document.createElement("div");
      bgFocusHost.dataset.cepContribSlot = "maintenance";
      document.body.appendChild(bgFocusHost);
      let bgFetchNum = 0;
      let releaseBgFetch;
      const bgFocusApi = async (method, route) => {
        if (method === "GET" && route === "cep/contributions") {
          bgFetchNum += 1;
          if (bgFetchNum >= 2) {
            await new Promise(r => { releaseBgFetch = r; });
          }
          return {
            status: "ok",
            data: {
              slot: "maintenance",
              contributions: [{
                contribution_id: "ext_bg_focus:maintenance:sec",
                extension_id: "ext_bg_focus",
                display_name: "背景刷新焦点保护",
                slot: "maintenance",
                section_id: "sec",
                title: "过期缓存背景刷新",
                fields: [{ key: "memo", type: "text", label: "备注", default: `v${bgFetchNum}`, max_length: 40 }],
                values: { memo: `v${bgFetchNum}` },
              }],
            },
          };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(bgFocusHost, "maintenance", { api: bgFocusApi });
      // Force background GET while cache still exists (simulating TTL expiry): force:true still paints initial cached items synchronously
      const bgRemountPromise = window.CompanionCepSlotRenderer.mountSlot(bgFocusHost, "maintenance", { api: bgFocusApi, force: true });
      const bgFocusedInput = bgFocusHost.querySelector('[data-cep-input="memo"]');
      bgFocusedInput.focus();
      await new Promise(r => setTimeout(r, 15));
      releaseBgFetch();
      await bgRemountPromise;
      const bgPreservedSameInput = bgFocusHost.querySelector('[data-cep-input="memo"]') === bgFocusedInput;
      const bgPreservedFocus = document.activeElement === bgFocusedInput;
      window.CompanionCepSlotRenderer.unmountSlot(bgFocusHost);
      bgFocusHost.remove();
      window.CompanionProduct.request = delayedApi;

      // 6. cep-authorization reload sequences sync -> single diagnostics refresh (no stale race / double mount)
      const authWrap = document.createElement("div");
      document.body.appendChild(authWrap);
      let grantFetchCount = 0;
      let diagFetchCount = 0;
      const reloadOrder = [];
      const authTarget = { bot_id: "b1", target_id: "t1", role_id: "r1" };
      const authGrantsApi = async () => {
        grantFetchCount += 1;
        await new Promise(r => setTimeout(r, 40));
        reloadOrder.push(`grants#${grantFetchCount}`);
        return {
          context_key: "ctx_reload",
          extensions: [{
            extension_id: "ext_reload_test",
            display_name: "重载顺序测试",
            connected: true,
            requested: ["decision.infer"],
            granted: ["decision.infer"],
            needs_review: false,
            edit_token: `tok_${grantFetchCount}`,
          }],
        };
      };
      const authDiagApi = async () => {
        diagFetchCount += 1;
        reloadOrder.push(`diag#${diagFetchCount}`);
        return {
          status: "ok",
          data: {
            protocol_version: "2.5",
            scope: "window",
            extensions: [{
              extension_id: "ext_reload_test",
              display_name: "重载顺序测试",
              status: "ready",
              code: "ok",
              message_zh: "连接正常",
            }],
          },
        };
      };
      window.CompanionCepAuthorization.mount(authWrap, {
        api: authGrantsApi,
        diagnosticsApi: authDiagApi,
        getTarget: () => authTarget,
      });
      await new Promise(r => setTimeout(r, 90));
      const orderBeforeReload = reloadOrder.length;
      const diagBeforeReload = diagFetchCount;
      const reloadBtn = Array.from(authWrap.querySelectorAll("button")).find(b => b.textContent.trim() === "重新读取");
      reloadBtn.click();
      await new Promise(r => setTimeout(r, 110));
      const orderAfterReload = reloadOrder.slice(orderBeforeReload);
      const diagDeltaOnReload = diagFetchCount - diagBeforeReload;
      window.CompanionCepAuthorization.unmount();

      // 7. Stale background GET MUST NEVER revert live UI after a newer confirmed PATCH + blur
      const raceHost = document.createElement("div");
      raceHost.dataset.cepContribSlot = "laya_center";
      document.body.appendChild(raceHost);
      let raceGetNum = 0;
      let releaseSlowStaleGet;
      const staleGetVsPatchApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          raceGetNum += 1;
          if (raceGetNum === 2) {
            await new Promise(r => { releaseSlowStaleGet = r; });
          }
          return {
            status: "ok",
            data: {
              slot: "laya_center",
              contributions: [{
                contribution_id: "ext_stale_vs_patch:laya_center:sec",
                extension_id: "ext_stale_vs_patch",
                display_name: "慢速读防回滚测试",
                slot: "laya_center",
                section_id: "sec",
                title: "并发读写一致性",
                fields: [
                  { key: "flag", type: "bool", label: "联动开关", default: false },
                  { key: "limit", type: "number", label: "上限", default: 10, min: 1, max: 100 },
                ],
                values: { flag: false, limit: 10 },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          return {
            status: "ok",
            data: {
              ok: true,
              values: { flag: Boolean(payload.patch.flag), limit: 10 },
            },
          };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(raceHost, "laya_center", { api: staleGetVsPatchApi });
      const slowRemountPromise = window.CompanionCepSlotRenderer.mountSlot(raceHost, "laya_center", {
        api: staleGetVsPatchApi,
        force: true,
      });
      await new Promise(r => setTimeout(r, 15));
      // Enter invalid 999 in sibling field `limit` to trigger `.is-error` before toggling `flag`
      const siblingLimitInput = raceHost.querySelector('[data-cep-input="limit"]');
      const siblingLimitRow = raceHost.querySelector('[data-cep-field="limit"]');
      const siblingLimitErr = siblingLimitRow.querySelector('[data-cep-field-error="limit"]');
      siblingLimitInput.value = "999";
      siblingLimitInput.dispatchEvent(new Event("input", { bubbles: true }));
      const errBeforeToggle = siblingLimitErr.textContent;
      const errClassBeforeToggle = siblingLimitRow.classList.contains("is-error");
      // Now toggle `flag` while slow GET #2 is still in flight; PATCH confirms flag=true & limit=10
      const raceSwitch = raceHost.querySelector('[data-cep-input="flag"]');
      raceSwitch.click();
      await new Promise(r => setTimeout(r, 25));
      const afterPatchChecked = raceHost.querySelector('[data-cep-input="flag"]')?.getAttribute("aria-checked") || "";
      const errHiddenAfterToggle = siblingLimitErr.hidden;
      const errTextAfterToggle = siblingLimitErr.textContent;
      const errClassAfterToggle = siblingLimitRow.classList.contains("is-error");
      const limitValAfterToggle = siblingLimitInput.value;
      // Blur switch so isSingleSlotBusy(raceHost) becomes false BEFORE slow GET resolves
      raceSwitch.blur();
      if (document.activeElement && typeof document.activeElement.blur === "function") document.activeElement.blur();
      await new Promise(r => setTimeout(r, 15));
      releaseSlowStaleGet();
      const slowRemountReturned = await slowRemountPromise;
      const afterSlowGetChecked = raceHost.querySelector('[data-cep-input="flag"]')?.getAttribute("aria-checked") || "";
      const cachedFlagAfterSlowGet = (await window.CompanionCepSlotRenderer.fetchContributions("laya_center", { api: staleGetVsPatchApi }))[0]?.values?.flag;
      const slowRemountFlag = slowRemountReturned?.[0]?.values?.flag;
      window.CompanionCepSlotRenderer.unmountSlot(raceHost);
      raceHost.remove();

      // 8. Delegated tags chip removal works across multiple tag mutations
      const delTagsHost = document.createElement("div");
      delTagsHost.dataset.cepContribSlot = "performance_tuning";
      document.body.appendChild(delTagsHost);
      let delServerTags = ["甲", "乙", "丙"];
      const delTagsApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "performance_tuning",
              contributions: [{
                contribution_id: "ext_del_tags:performance_tuning:sec",
                extension_id: "ext_del_tags",
                display_name: "标签委托测试",
                slot: "performance_tuning",
                section_id: "sec",
                title: "事件委托测试",
                fields: [{ key: "labels", type: "tags", label: "标签", default: ["甲", "乙", "丙"], max_items: 8 }],
                values: { labels: [...delServerTags] },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          delServerTags = [...payload.patch.labels];
          return { status: "ok", data: { ok: true, values: { labels: [...delServerTags] } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(delTagsHost, "performance_tuning", { api: delTagsApi });
      delTagsHost.querySelector('.cep-v25-tag-remove[data-cep-tag-value="乙"]').click();
      await new Promise(r => setTimeout(r, 25));
      delTagsHost.querySelector('.cep-v25-tag-remove[data-cep-tag-value="甲"]').click();
      await new Promise(r => setTimeout(r, 25));
      const delegatedTagsRemaining = [...delServerTags];
      window.CompanionCepSlotRenderer.unmountSlot(delTagsHost);
      delTagsHost.remove();

      // 9. Mixed non-window auth + missing window grants STILL shows window-grant CTA;
      //    and scope:"invalid_selection" + selection_error shows accurate window-verification guidance!
      const mixedAuthHost = document.createElement("div");
      document.body.appendChild(mixedAuthHost);
      await window.CompanionCepSlotRenderer.mountDiagnostics(mixedAuthHost, {
        force: true,
        target: { bot_id: "b1", target_id: "t1", role_id: "r1" },
        windowGrants: {
          extensions: [{
            extension_id: "ext_mixed_auth",
            requested: ["decision.infer"],
            granted: [],
            needs_review: true,
          }],
        },
        api: async () => ({
          status: "ok",
          data: {
            protocol_version: "2.5",
            scope: "window",
            extensions: [{
              extension_id: "ext_mixed_auth",
              display_name: "混合授权扩展",
              status: "needs_authorization",
              code: "host_account_grant_required",
              message_zh: "缺少宿主凭据与窗口授权",
              missing_capabilities: [],
              issues: [{
                status: "needs_authorization",
                code: "host_account_grant_required",
                message_zh: "缺少宿主凭据",
              }],
            }],
          },
        }),
        onGrantAction: () => {},
      });
      const mixedAuthHasGrantBtn = Boolean(mixedAuthHost.querySelector("[data-cep-diag-grant]"));
      window.CompanionCepSlotRenderer.unmountDiagnostics(mixedAuthHost);
      mixedAuthHost.remove();

      const invalidSelHost = document.createElement("div");
      document.body.appendChild(invalidSelHost);
      await window.CompanionCepSlotRenderer.mountDiagnostics(invalidSelHost, {
        force: true,
        target: { bot_id: "b1", target_id: "t_unconfirmed", role_id: "r_new" },
        api: async () => ({
          status: "ok",
          data: {
            protocol_version: "2.5",
            scope: "invalid_selection",
            selection_error: {
              code: "persona_not_resolved",
              message: "Role not resolved yet",
            },
            extensions: [{
              extension_id: "ext_sel_err",
              display_name: "新角色窗口测试扩展",
              status: "ready",
              code: "ok",
              requires_window_grant: true,
              message_zh: "扩展已注册并就绪",
            }],
          },
        }),
      });
      const invalidSelSubtitle = invalidSelHost.querySelector(".cep-diag-subtitle")?.textContent || "";
      const invalidSelBadge = invalidSelHost.querySelector("[data-cep-diag-badge]")?.textContent?.trim() || "";
      const invalidSelScopeAttr = invalidSelHost.querySelector("[data-cep-diagnostics-strip]")?.dataset?.cepDiagnosticsScope || "";
      window.CompanionCepSlotRenderer.unmountDiagnostics(invalidSelHost);
      invalidSelHost.remove();

      // 10. In-flight PATCH MUST NOT clobber active user typing, invalid number error, or newer draft on resolve/reject;
      //     AND enum radiogroup supports ArrowRight/ArrowLeft keyboard navigation!
      const liveTypeHost = document.createElement("div");
      liveTypeHost.dataset.cepContribSlot = "smart_upgrade";
      document.body.appendChild(liveTypeHost);
      const livePatches = [];
      let releaseTextPatch1;
      let releaseNumPatch1;
      let rejectFailPatch1;
      const liveTypeApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_live_type:smart_upgrade:sec",
                extension_id: "ext_live_type",
                display_name: "在途防覆盖测试",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "防抖输入防回弹",
                fields: [
                  { key: "note", type: "text", label: "说明", default: "init", max_length: 40 },
                  { key: "fail_note", type: "text", label: "失败回滚测试", default: "orig", max_length: 40 },
                  { key: "score", type: "number", label: "分数", default: 50, min: 0, max: 100 },
                  {
                    key: "level",
                    type: "enum",
                    label: "档位",
                    default: "low",
                    options: [
                      { value: "low", label: "低" },
                      { value: "mid", label: "中" },
                      { value: "high", label: "高" },
                    ],
                  },
                ],
                values: { note: "init", fail_note: "orig", score: 50, level: "low" },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          livePatches.push({ ...payload.patch });
          if (payload.patch.note === "abcd") {
            await new Promise(r => { releaseTextPatch1 = r; });
            return { status: "ok", data: { ok: true, values: { note: "abcd", fail_note: "orig", score: 50, level: "low" } } };
          }
          if (payload.patch.score === 60) {
            await new Promise(r => { releaseNumPatch1 = r; });
            return { status: "ok", data: { ok: true, values: { note: "abcd", fail_note: "orig", score: 60, level: "low" } } };
          }
          if (payload.patch.fail_note === "fail1") {
            await new Promise((_, rej) => { rejectFailPatch1 = rej; });
          }
          return { status: "ok", data: { ok: true, values: { ...payload.patch } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(liveTypeHost, "smart_upgrade", { api: liveTypeApi });
      const liveNoteInput = liveTypeHost.querySelector('[data-cep-input="note"]');
      const liveNoteRow = liveTypeHost.querySelector('[data-cep-field="note"]');
      const liveFailInput = liveTypeHost.querySelector('[data-cep-input="fail_note"]');
      const liveScoreInput = liveTypeHost.querySelector('input[type="number"][data-cep-input="score"]');
      const liveScoreRow = liveTypeHost.querySelector('[data-cep-field="score"]');
      const liveScoreErr = liveScoreRow.querySelector('[data-cep-field-error="score"]');

      // 10a. Typing "abcd" -> Enter triggers in-flight PATCH #1 -> user types "abcde" -> PATCH #1 resolves -> MUST keep "abcde" & clear is-saving!
      liveNoteInput.focus();
      liveNoteInput.value = "abcd";
      liveNoteInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      liveNoteInput.value = "abcde";
      liveNoteInput.dispatchEvent(new Event("input", { bubbles: true }));
      releaseTextPatch1();
      await new Promise(r => setTimeout(r, 25));
      const noteAfterPatch1Resolve = liveNoteInput.value;
      const noteSavingAfterResolve = liveNoteRow.classList.contains("is-saving");

      // 10b. Entering 60 -> Enter triggers in-flight PATCH #1 -> user types invalid "999" -> PATCH #1 resolves -> MUST keep "999" + error!
      liveScoreInput.focus();
      liveScoreInput.value = "60";
      liveScoreInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      liveScoreInput.value = "999";
      liveScoreInput.dispatchEvent(new Event("input", { bubbles: true }));
      releaseNumPatch1();
      await new Promise(r => setTimeout(r, 25));
      const scoreAfterPatch1Resolve = liveScoreInput.value;
      const scoreErrAfterPatch1Resolve = liveScoreErr.textContent;
      const scoreIsErrAfterPatch1Resolve = liveScoreRow.classList.contains("is-error");
      const scoreSavingAfterResolve = liveScoreRow.classList.contains("is-saving");

      // 10c. Mid-typing failure: "fail1" PATCH rejects while user already typed "fail1_next" -> MUST keep "fail1_next" and still send it on flush!
      liveFailInput.focus();
      liveFailInput.value = "fail1";
      liveFailInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      liveFailInput.value = "fail1_next";
      liveFailInput.dispatchEvent(new Event("input", { bubbles: true }));
      rejectFailPatch1(Object.assign(new Error("temporary fail"), { status: 500 }));
      await new Promise(r => setTimeout(r, 25));
      const failNoteAfterReject = liveFailInput.value;
      liveFailInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      const failNextPatchSent = livePatches.some(p => p.fail_note === "fail1_next");

      // 10d. Enum radiogroup ArrowRight / Home / End keyboard navigation + WAI-ARIA roving tabindex
      const lowRadio = liveTypeHost.querySelector('[data-cep-option-value="low"]');
      const midRadio = liveTypeHost.querySelector('[data-cep-option-value="mid"]');
      const rovingBefore = [lowRadio.tabIndex, midRadio.tabIndex];
      lowRadio.focus();
      lowRadio.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 20));
      const enumAfterArrowRight = liveTypeHost.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";
      const focusedAfterArrowRight = document.activeElement?.dataset?.cepOptionValue || "";
      const rovingAfter = [lowRadio.tabIndex, midRadio.tabIndex];
      midRadio.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 20));
      const enumAfterEnd = liveTypeHost.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";
      const focusedAfterEnd = document.activeElement?.dataset?.cepOptionValue || "";
      const highRadio = liveTypeHost.querySelector('[data-cep-option-value="high"]');
      highRadio.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 20));
      const enumAfterHome = liveTypeHost.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";
      const focusedAfterHome = document.activeElement?.dataset?.cepOptionValue || "";

      // 10e. Card status pill NEVER sticks on "正在保存…" across invalid mid-flight (success & fail), 60->6->60 revert, and 2-field concurrent PATCH
      const pillHost = document.createElement("div");
      pillHost.dataset.cepContribSlot = "maintenance";
      document.body.appendChild(pillHost);
      let releasePillScoreOk;
      let rejectPillScoreFail;
      let releasePillRevert;
      let releaseConcurrentSlow;
      let pillScoreCalls = 0;
      const pillApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "maintenance",
              contributions: [{
                contribution_id: "ext_pill_sm:maintenance:sec",
                extension_id: "ext_pill_sm",
                display_name: "卡片状态机测试",
                slot: "maintenance",
                section_id: "sec",
                title: "保存状态防卡死",
                fields: [
                  { key: "score", type: "number", label: "阈值", default: 10, min: 1, max: 100 },
                  { key: "note", type: "text", label: "说明", default: "a", max_length: 40 },
                  { key: "flag", type: "bool", label: "开关", default: false },
                ],
                values: { score: 10, note: "a", flag: false },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (Object.prototype.hasOwnProperty.call(payload.patch, "score")) {
            pillScoreCalls += 1;
            if (pillScoreCalls === 1) {
              await new Promise(r => { releasePillScoreOk = r; });
              return { status: "ok", data: { ok: true, values: { score: 20, note: "a", flag: false } } };
            }
            if (pillScoreCalls === 2) {
              await new Promise((_, rej) => { rejectPillScoreFail = rej; });
            }
            if (pillScoreCalls === 3) {
              await new Promise(r => { releasePillRevert = r; });
              return { status: "ok", data: { ok: true, values: { score: 60, note: "a", flag: false } } };
            }
          }
          if (Object.prototype.hasOwnProperty.call(payload.patch, "note")) {
            await new Promise(r => { releaseConcurrentSlow = r; });
            return { status: "ok", data: { ok: true, values: { score: 60, note: payload.patch.note, flag: true } } };
          }
          return { status: "ok", data: { ok: true, values: { ...payload.patch } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(pillHost, "maintenance", { api: pillApi });
      const pillEl = pillHost.querySelector("[data-cep-card-status]");
      const pillScoreInput = pillHost.querySelector('input[type="number"][data-cep-input="score"]');
      const pillNoteInput = pillHost.querySelector('[data-cep-input="note"]');
      const pillFlagSwitch = pillHost.querySelector('[data-cep-input="flag"]');

      // Invalid edit mid-flight (success): commit 20 -> enter invalid 999 while in flight -> PATCH(20) resolves -> pill MUST NOT stay "saving"!
      pillScoreInput.value = "20";
      pillScoreInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      pillScoreInput.value = "999";
      pillScoreInput.dispatchEvent(new Event("input", { bubbles: true }));
      releasePillScoreOk();
      await new Promise(r => setTimeout(r, 25));
      const pillAfterInvalidSuccess = { hidden: pillEl.hidden, tone: pillEl.dataset.tone, text: pillEl.textContent };

      // Invalid edit mid-flight (failure): commit 40 -> enter invalid 999 while in flight -> PATCH(40) rejects -> pill shows risk "保存失败", NOT "saving"!
      pillScoreInput.value = "40";
      pillScoreInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      pillScoreInput.value = "999";
      pillScoreInput.dispatchEvent(new Event("input", { bubbles: true }));
      rejectPillScoreFail(Object.assign(new Error("save rejected"), { status: 400 }));
      await new Promise(r => setTimeout(r, 25));
      const pillAfterInvalidFail = { hidden: pillEl.hidden, tone: pillEl.dataset.tone, text: pillEl.textContent };

      // Same-value revert (60 -> 6 -> 60) during in-flight PATCH(60): pill clears cleanly and never sticks on "saving"!
      pillScoreInput.value = "60";
      pillScoreInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      pillScoreInput.value = "6";
      pillScoreInput.dispatchEvent(new Event("input", { bubbles: true }));
      pillScoreInput.value = "60";
      pillScoreInput.dispatchEvent(new Event("input", { bubbles: true }));
      releasePillRevert();
      await new Promise(r => setTimeout(r, 420));
      const pillAfterRevertSameValue = { hidden: pillEl.hidden, tone: pillEl.dataset.tone, text: pillEl.textContent };

      // Two-field concurrent PATCH on same card: fast field B resolves while slow field A is in flight -> stays "saving" until A finishes!
      pillNoteInput.value = "slow_val";
      pillNoteInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      pillFlagSwitch.click();
      await new Promise(r => setTimeout(r, 25));
      const pillWhileOtherInFlight = { hidden: pillEl.hidden, tone: pillEl.dataset.tone, text: pillEl.textContent };
      releaseConcurrentSlow();
      await new Promise(r => setTimeout(r, 25));
      const pillAfterAllSettled = { hidden: pillEl.hidden, tone: pillEl.dataset.tone, text: pillEl.textContent };

      window.CompanionCepSlotRenderer.unmountSlot(pillHost);
      pillHost.remove();

      // 10f. Dual-mount sibling sync MUST NOT wipe an active validation error on sibling host B
      const sibA = document.createElement("div");
      const sibB = document.createElement("div");
      sibA.dataset.cepContribSlot = "smart_upgrade";
      sibB.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(sibA, sibB);
      let sibServerVal = 10;
      const sibErrApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_sib_err:smart_upgrade:sec",
                extension_id: "ext_sib_err",
                display_name: "兄弟校验保护",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "双挂校验保护",
                fields: [{ key: "limit", type: "number", label: "上限", default: 10, min: 1, max: 100 }],
                values: { limit: sibServerVal },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          sibServerVal = payload.patch.limit;
          return { status: "ok", data: { ok: true, values: { limit: sibServerVal } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(sibA, "smart_upgrade", { api: sibErrApi });
      await window.CompanionCepSlotRenderer.mountSlot(sibB, "smart_upgrade", { api: sibErrApi });
      const sibBInput = sibB.querySelector('input[type="number"][data-cep-input="limit"]');
      const sibBRow = sibB.querySelector('[data-cep-field="limit"]');
      sibBInput.value = "999";
      sibBInput.dispatchEvent(new Event("input", { bubbles: true }));
      const sibAInput = sibA.querySelector('input[type="number"][data-cep-input="limit"]');
      sibAInput.value = "25";
      sibAInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 30));
      const sibBValAfterASave = sibBInput.value;
      const sibBErrAfterASave = sibBRow.classList.contains("is-error");
      for (const h of [sibA, sibB]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10g. cep-authorization handleDiagnosticGrant MUST guard blocked state (keep draft intact, focus reload, never direct to disabled Save)
      const blockedAuthWrap = document.createElement("div");
      document.body.appendChild(blockedAuthWrap);
      const blockedTarget = { bot_id: "b1", target_id: "t1", role_id: "r1" };
      const blockedAuthApi = async (method) => {
        if (method === "POST") {
          throw Object.assign(new Error("authorization_changed"), { code: "authorization_changed" });
        }
        return {
          context_key: "ctx_blocked_test",
          extensions: [{
            extension_id: "ext_blocked_grant",
            display_name: "冲突扩展甲",
            connected: true,
            requested: ["decision.infer"],
            granted: [],
            needs_review: true,
            edit_token: "tok_old",
          }],
        };
      };
      const blockedDiagApi = async () => ({
        status: "ok",
        data: {
          protocol_version: "2.5",
          scope: "window",
          extensions: [{
            extension_id: "ext_blocked_grant",
            display_name: "冲突扩展甲",
            status: "needs_authorization",
            code: "missing_window_authorization",
            missing_capabilities: ["decision.infer"],
            message_zh: "当前私聊窗口尚未授权",
          }],
        },
      });
      window.CompanionCepAuthorization.mount(blockedAuthWrap, {
        api: blockedAuthApi,
        diagnosticsApi: blockedDiagApi,
        getTarget: () => blockedTarget,
      });
      await new Promise(r => setTimeout(r, 60));
      // Trigger save -> rejects with authorization_changed -> blocked=true & save.disabled=true
      const blockedPermSwitch = blockedAuthWrap.querySelector('[data-cep-permission="decision.infer"]');
      blockedPermSwitch.click();
      await new Promise(r => setTimeout(r, 20));
      const blockedSaveBtn = Array.from(blockedAuthWrap.querySelectorAll("button")).find(b => b.textContent.trim() === "保存授权");
      blockedSaveBtn.click();
      await new Promise(r => setTimeout(r, 40));
      // Reset local switch off visually? Actually switch was checked; let's check clicking grant button while blocked:
      const blockedGrantBtn = blockedAuthWrap.querySelector('[data-cep-diag-grant="ext_blocked_grant"]');
      blockedGrantBtn.click();
      await new Promise(r => setTimeout(r, 25));
      const blockedStatusText = blockedAuthWrap.querySelector(".cep-message")?.textContent || "";
      const blockedSaveStillDisabled = Boolean(blockedSaveBtn?.disabled);
      const blockedReloadFocused = document.activeElement?.textContent?.trim() === "重新读取";
      window.CompanionCepAuthorization.unmount();
      blockedAuthWrap.remove();

      // 10h. Out-of-order concurrent PATCH on bool switch: POST #1 (true, slow) vs POST #2 (false, fast reject)
      //      MUST converge DOM + model cleanly to true, clear server error, and next click sends false (not inverted)!
      const oooBool1 = document.createElement("div");
      const oooBool2 = document.createElement("div");
      oooBool1.dataset.cepContribSlot = "laya_center";
      oooBool2.dataset.cepContribSlot = "laya_center";
      document.body.append(oooBool1, oooBool2);
      const oooBoolPatches = [];
      let releaseBool1;
      let rejectBool2;
      let oooBoolServer = false;
      const oooBoolApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "laya_center",
              contributions: [{
                contribution_id: "ext_ooo_bool:laya_center:sec",
                extension_id: "ext_ooo_bool",
                display_name: "开关乱序一致性",
                slot: "laya_center",
                section_id: "sec",
                title: "模型与 DOM 锁步测试",
                fields: [{ key: "flag", type: "bool", label: "主开关", default: false }],
                values: { flag: oooBoolServer },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          oooBoolPatches.push(Boolean(payload.patch.flag));
          if (oooBoolPatches.length === 1) {
            await new Promise(r => { releaseBool1 = r; });
            oooBoolServer = true;
            return { status: "ok", data: { ok: true, values: { flag: true } } };
          }
          if (oooBoolPatches.length === 2) {
            await new Promise((_, rej) => { rejectBool2 = rej; });
          }
          oooBoolServer = Boolean(payload.patch.flag);
          return { status: "ok", data: { ok: true, values: { flag: oooBoolServer } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(oooBool1, "laya_center", { api: oooBoolApi });
      await window.CompanionCepSlotRenderer.mountSlot(oooBool2, "laya_center", { api: oooBoolApi });
      const oooSw1 = oooBool1.querySelector('[data-cep-input="flag"]');
      const oooRow1 = oooBool1.querySelector('[data-cep-field="flag"]');
      oooSw1.focus();
      oooSw1.click(); // POST #1: true (slow)
      await new Promise(r => setTimeout(r, 10));
      oooSw1.click(); // POST #2: false (fast reject)
      await new Promise(r => setTimeout(r, 10));
      rejectBool2(Object.assign(new Error("fast reject"), { status: 400 }));
      await new Promise(r => setTimeout(r, 20));
      const oooErrSourceAfterFail2 = oooRow1.dataset.cepErrorSource || "";
      releaseBool1(); // POST #1 resolves true!
      await new Promise(r => setTimeout(r, 30));
      const oooDomAfterResolve1 = oooSw1.getAttribute("aria-checked") || "";
      const oooErrClearedAfterResolve1 = !oooRow1.classList.contains("is-error");
      oooSw1.click(); // Next click on visibly-ON switch MUST send false (not split-brain)!
      await new Promise(r => setTimeout(r, 25));
      const oooBoolPatchesSnapshot = [...oooBoolPatches];
      for (const h of [oooBool1, oooBool2]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10i. Dual-mount sibling sync after prior server rollback + focused-without-typing blur MUST NOT revert server!
      const sibSync1 = document.createElement("div");
      const sibSync2 = document.createElement("div");
      sibSync1.dataset.cepContribSlot = "smart_upgrade";
      sibSync2.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(sibSync1, sibSync2);
      let sibSyncServer = "A";
      const sibSyncPatches = [];
      const sibSyncApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_sib_lockstep:smart_upgrade:sec",
                extension_id: "ext_sib_lockstep",
                display_name: "双挂锁步校验",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "双挂回滚收敛",
                fields: [{ key: "note", type: "text", label: "说明", description: "用于描述当前备注", default: "A", max_length: 40 }],
                values: { note: sibSyncServer },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          sibSyncPatches.push(payload.patch.note);
          if (payload.patch.note === "BAD") {
            throw Object.assign(new Error("rejected bad"), { status: 400 });
          }
          sibSyncServer = payload.patch.note;
          return { status: "ok", data: { ok: true, values: { note: sibSyncServer } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(sibSync1, "smart_upgrade", { api: sibSyncApi });
      await window.CompanionCepSlotRenderer.mountSlot(sibSync2, "smart_upgrade", { api: sibSyncApi });
      const sibIn1 = sibSync1.querySelector('[data-cep-input="note"]');
      const sibRow1 = sibSync1.querySelector('[data-cep-field="note"]');
      const sibIn2 = sibSync2.querySelector('[data-cep-input="note"]');
      const sibDescribedByAttr = sibIn1.getAttribute("aria-describedby") || "";
      // Step 1: host1 fails BAD -> rolls DOM back to "A" with server rollback error, blurs
      sibIn1.focus();
      sibIn1.value = "BAD";
      sibIn1.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      sibIn1.blur();
      // Step 2: host2 saves "GOOD" -> host1 MUST clear stale server error AND converge DOM to "GOOD"
      sibIn2.focus();
      sibIn2.value = "GOOD";
      sibIn2.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      const sib1ValAfterGood = sibIn1.value;
      const sib1ErrClearedAfterGood = !sibRow1.classList.contains("is-error");
      // Step 3: Focus + blur host1 without typing -> MUST send 0 revert PATCHes!
      const patchCountBeforeBlur1 = sibSyncPatches.length;
      sibIn1.focus();
      sibIn1.blur();
      await new Promise(r => setTimeout(r, 25));
      const revertPatchesAfterRollbackSync = sibSyncPatches.length - patchCountBeforeBlur1;
      // Step 4: Now keep host1 focused on "GOOD" (no typing) while host2 saves "NEWER" ->
      //         host1 preserves focused DOM "GOOD" while focused, then on clean blur converges to "NEWER"
      //         with 0 revert PATCHes and allows subsequent intentional edits back to "GOOD"!
      sibIn1.focus();
      sibIn2.value = "NEWER";
      sibIn2.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      const sib1ValWhileFocused = sibIn1.value;
      const patchCountBeforeFocusedBlur = sibSyncPatches.length;
      sibIn1.blur();
      await new Promise(r => setTimeout(r, 25));
      const revertPatchesAfterFocusedBlur = sibSyncPatches.length - patchCountBeforeFocusedBlur;
      const sibSyncServerFinal = sibSyncServer;
      const sib1ValAfterFocusedBlur = sibIn1.value;
      sibIn1.focus();
      sibIn1.value = "GOOD";
      sibIn1.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      const sibSyncServerAfterFollowup = sibSyncServer;
      for (const h of [sibSync1, sibSync2]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10k. Dual-mount tags live sync while addInput is focused with an unsaved draft
      const tagsSib1 = document.createElement("div");
      const tagsSib2 = document.createElement("div");
      tagsSib1.dataset.cepContribSlot = "smart_upgrade";
      tagsSib2.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(tagsSib1, tagsSib2);
      let tagsSibServer = ["alpha"];
      const tagsSibPatches = [];
      const tagsSibApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_tags_sib:smart_upgrade:sec",
                extension_id: "ext_tags_sib",
                display_name: "标签双挂实时同步",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "标签并发同步",
                fields: [{ key: "labels", type: "tags", label: "关键词", default: ["alpha"], max_items: 8 }],
                values: { labels: [...tagsSibServer] },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          tagsSibServer = [...payload.patch.labels];
          tagsSibPatches.push([...tagsSibServer]);
          return { status: "ok", data: { ok: true, values: { labels: [...tagsSibServer] } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(tagsSib1, "smart_upgrade", { api: tagsSibApi });
      await window.CompanionCepSlotRenderer.mountSlot(tagsSib2, "smart_upgrade", { api: tagsSibApi });
      const tagsInput1 = tagsSib1.querySelector(".cep-v25-tags-input");
      const tagsInput2 = tagsSib2.querySelector(".cep-v25-tags-input");
      tagsInput1.focus();
      tagsInput1.value = "gam";
      // In sibling host2, remove "alpha" and add "beta"
      tagsSib2.querySelector('.cep-v25-tag-remove[data-cep-tag-value="alpha"]').click();
      await new Promise(r => setTimeout(r, 25));
      tagsInput2.value = "beta";
      tagsInput2.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      const tags1ChipsAfterSibUpdate = Array.from(tagsSib1.querySelectorAll(".cep-v25-tag-remove")).map(b => b.dataset.cepTagValue);
      const tags1DraftPreserved = tagsInput1.value;
      const tags1StillFocused = document.activeElement === tagsInput1;
      // Finish typing "gamma" in host1 and press Enter -> MUST append onto ["beta"], not stale ["alpha"]!
      tagsInput1.value = "gamma";
      tagsInput1.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      const tagsFinalServer = [...tagsSibServer];
      const tagsLastPatch = tagsSibPatches[tagsSibPatches.length - 1] || [];
      for (const h of [tagsSib1, tagsSib2]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10l. Mid-flight detour back to attempted value (A -> B in flight -> C -> backspace B + blur):
      //      reject MUST execute full rollback to A (with server error + pill), resolve MUST show synced!
      const detourHost = document.createElement("div");
      detourHost.dataset.cepContribSlot = "maintenance";
      document.body.appendChild(detourHost);
      let rejectDetour1;
      let resolveDetour2;
      const detourApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "maintenance",
              contributions: [{
                contribution_id: "ext_detour:maintenance:sec",
                extension_id: "ext_detour",
                display_name: "在途折返校验",
                slot: "maintenance",
                section_id: "sec",
                title: "在途编辑回滚收敛",
                fields: [{ key: "note", type: "text", label: "说明", default: "A", max_length: 40 }],
                values: { note: "A" },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (payload.patch.note === "B") {
            await new Promise((_, rej) => { rejectDetour1 = rej; });
          }
          if (payload.patch.note === "D") {
            await new Promise(r => { resolveDetour2 = r; });
            return { status: "ok", data: { ok: true, values: { note: "D" } } };
          }
          return { status: "ok", data: { ok: true, values: { ...payload.patch } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(detourHost, "maintenance", { api: detourApi });
      const detourIn = detourHost.querySelector('[data-cep-input="note"]');
      const detourRow = detourHost.querySelector('[data-cep-field="note"]');
      const detourPill = detourHost.querySelector("[data-cep-card-status]");
      // Reject case: A -> B (in flight) -> type C -> backspace B -> blur -> PATCH(B) rejects
      detourIn.focus();
      detourIn.value = "B";
      detourIn.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      detourIn.value = "C";
      detourIn.dispatchEvent(new Event("input", { bubbles: true }));
      detourIn.value = "B";
      detourIn.dispatchEvent(new Event("input", { bubbles: true }));
      detourIn.blur();
      await new Promise(r => setTimeout(r, 15));
      rejectDetour1(Object.assign(new Error("server rejected B"), { status: 400 }));
      await new Promise(r => setTimeout(r, 30));
      const detourRejectVal = detourIn.value;
      const detourRejectIsErr = detourRow.classList.contains("is-error");
      const detourRejectErrSrc = detourRow.dataset.cepErrorSource || "";
      const detourRejectPill = { tone: detourPill.dataset.tone, text: detourPill.textContent };
      // Resolve case: A -> D (in flight) -> type E -> backspace D -> blur -> PATCH(D) resolves
      detourIn.focus();
      detourIn.value = "D";
      detourIn.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 15));
      detourIn.value = "E";
      detourIn.dispatchEvent(new Event("input", { bubbles: true }));
      detourIn.value = "D";
      detourIn.dispatchEvent(new Event("input", { bubbles: true }));
      detourIn.blur();
      await new Promise(r => setTimeout(r, 15));
      resolveDetour2();
      await new Promise(r => setTimeout(r, 30));
      const detourResolveVal = detourIn.value;
      const detourResolvePill = { tone: detourPill.dataset.tone, text: detourPill.textContent };
      window.CompanionCepSlotRenderer.unmountSlot(detourHost);
      detourHost.remove();

      // 10m. Identical payload background refresh (force:true returning fresh clone) preserves exact DOM node without rebuild,
      //      while an actually changed payload cleanly updates the rendered DOM
      const sigHost = document.createElement("div");
      sigHost.dataset.cepContribSlot = "performance_tuning";
      document.body.appendChild(sigHost);
      let sigMemoValue = "stable";
      const sigApi = async () => ({
        status: "ok",
        data: {
          slot: "performance_tuning",
          contributions: [{
            contribution_id: "ext_sig:performance_tuning:sec",
            extension_id: "ext_sig",
            display_name: "同负载免重建",
            slot: "performance_tuning",
            section_id: "sec",
            title: "静默后台刷新",
            fields: [{ key: "memo", type: "text", label: "说明", default: "stable", max_length: 40 }],
            values: { memo: sigMemoValue },
          }],
        },
      });
      await window.CompanionCepSlotRenderer.mountSlot(sigHost, "performance_tuning", { api: sigApi });
      const sigInputBefore = sigHost.querySelector('[data-cep-input="memo"]');
      await window.CompanionCepSlotRenderer.mountSlot(sigHost, "performance_tuning", { api: sigApi, force: true });
      const sigSameInputNode = sigHost.querySelector('[data-cep-input="memo"]') === sigInputBefore;
      sigMemoValue = "updated_from_server";
      await window.CompanionCepSlotRenderer.mountSlot(sigHost, "performance_tuning", { api: sigApi, force: true });
      const sigUpdatedVal = sigHost.querySelector('[data-cep-input="memo"]')?.value || "";
      window.CompanionCepSlotRenderer.unmountSlot(sigHost);
      sigHost.remove();

      // 10n. Out-of-order focused text PATCHes: PATCH #2 ("v2") fails first while focused -> PATCH #1 ("v1") succeeds second while focused
      //      MUST immediately reconcile Host A to "v1" when no new draft diverged, AND converge cleanly on blur if a draft was typed & reverted!
      const oooTxtA = document.createElement("div");
      const oooTxtB = document.createElement("div");
      oooTxtA.dataset.cepContribSlot = "smart_upgrade";
      oooTxtB.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(oooTxtA, oooTxtB);
      let oooTxtServer = "v0";
      let releaseOooTxt1;
      let rejectOooTxt2;
      let releaseOooTxt3;
      let rejectOooTxt4;
      const oooTxtApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_ooo_txt:smart_upgrade:sec",
                extension_id: "ext_ooo_txt",
                display_name: "文本乱序收敛测试",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "乱序收敛校验",
                fields: [{ key: "note", type: "text", label: "说明", default: "v0", max_length: 40 }],
                values: { note: oooTxtServer },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          const val = payload.patch.note;
          if (val === "v1") {
            await new Promise(r => { releaseOooTxt1 = r; });
            oooTxtServer = "v1";
            return { status: "ok", data: { ok: true, values: { note: "v1" } } };
          }
          if (val === "v2") {
            await new Promise((_, rej) => { rejectOooTxt2 = rej; });
          }
          if (val === "v3") {
            await new Promise(r => { releaseOooTxt3 = r; });
            oooTxtServer = "v3";
            return { status: "ok", data: { ok: true, values: { note: "v3" } } };
          }
          if (val === "v4") {
            await new Promise((_, rej) => { rejectOooTxt4 = rej; });
          }
          oooTxtServer = val;
          return { status: "ok", data: { ok: true, values: { note: oooTxtServer } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(oooTxtA, "smart_upgrade", { api: oooTxtApi });
      await window.CompanionCepSlotRenderer.mountSlot(oooTxtB, "smart_upgrade", { api: oooTxtApi });
      const oooInA = oooTxtA.querySelector('[data-cep-input="note"]');
      const oooRowA = oooTxtA.querySelector('[data-cep-field="note"]');
      const oooInB = oooTxtB.querySelector('[data-cep-input="note"]');
      // Variant 1: focused without typing after PATCH #2 rollback -> PATCH #1 wins -> reconciles immediately while focused & stays synced on blur
      oooInA.focus();
      oooInA.value = "v1";
      oooInA.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 10));
      oooInA.value = "v2";
      oooInA.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 10));
      rejectOooTxt2(Object.assign(new Error("v2 rejected"), { status: 400 }));
      await new Promise(r => setTimeout(r, 20));
      releaseOooTxt1();
      await new Promise(r => setTimeout(r, 25));
      const oooTxtAValWhileFocused = oooInA.value;
      const oooTxtBValWhileFocused = oooInB.value;
      const oooTxtAErrCleared = !oooRowA.classList.contains("is-error");
      const oooCardAlertHidden = Boolean(oooTxtA.querySelector("[data-cep-card-alert]")?.hidden);
      oooInA.blur();
      await new Promise(r => setTimeout(r, 20));
      const oooTxtAValAfterBlur = oooInA.value;

      // Variant 2: after PATCH #4 ("v4") fails and rolls back to "v1", user starts typing "draft" (timer pending) BEFORE PATCH #3 ("v3") wins ->
      //            keeps "draft" while typing, then backspaces back to "v1" and blurs -> converges cleanly to "v3"!
      oooInA.focus();
      oooInA.value = "v3";
      oooInA.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 10));
      oooInA.value = "v4";
      oooInA.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 10));
      rejectOooTxt4(Object.assign(new Error("v4 rejected"), { status: 400 }));
      await new Promise(r => setTimeout(r, 20));
      oooInA.value = "draft_mid";
      oooInA.dispatchEvent(new Event("input", { bubbles: true }));
      releaseOooTxt3();
      await new Promise(r => setTimeout(r, 25));
      const oooTxtDraftProtected = oooInA.value;
      oooInA.value = "v1";
      oooInA.dispatchEvent(new Event("input", { bubbles: true }));
      oooInA.blur();
      await new Promise(r => setTimeout(r, 25));
      const oooTxtRevertedDraftConverged = oooInA.value;
      for (const h of [oooTxtA, oooTxtB]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10o. Bounded number <input type="range"> blur drains deferredSiblingSync for BOTH dual-mount and single-host side-effects
      const rangeHostA = document.createElement("div");
      const rangeHostB = document.createElement("div");
      const outsideFocusBtn = document.createElement("button");
      outsideFocusBtn.type = "button";
      outsideFocusBtn.textContent = "outside";
      rangeHostA.dataset.cepContribSlot = "smart_upgrade";
      rangeHostB.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(rangeHostA, rangeHostB, outsideFocusBtn);
      let rangeLimitServer = 10;
      let rangeTurboServer = false;
      const rangeApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_range_blur:smart_upgrade:sec",
                extension_id: "ext_range_blur",
                display_name: "滑块失焦收敛测试",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "滑块与副作用收敛",
                fields: [
                  { key: "limit", type: "number", label: "上限", description: "控制最大并发数量", default: 10, min: 0, max: 100 },
                  { key: "turbo", type: "bool", label: "加速档", default: false },
                ],
                values: { limit: rangeLimitServer, turbo: rangeTurboServer },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (Object.prototype.hasOwnProperty.call(payload.patch, "limit")) {
            rangeLimitServer = Number(payload.patch.limit);
          }
          if (Object.prototype.hasOwnProperty.call(payload.patch, "turbo")) {
            rangeTurboServer = Boolean(payload.patch.turbo);
            if (rangeTurboServer) rangeLimitServer = 75;
          }
          return { status: "ok", data: { ok: true, values: { limit: rangeLimitServer, turbo: rangeTurboServer } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(rangeHostA, "smart_upgrade", { api: rangeApi });
      await window.CompanionCepSlotRenderer.mountSlot(rangeHostB, "smart_upgrade", { api: rangeApi });
      const rangeNumA = rangeHostA.querySelector('input[type="number"][data-cep-input="limit"]');
      const rangeSliderA = rangeHostA.querySelector('input[type="range"][data-cep-range="limit"]');
      const rangeSliderDescribedBy = rangeSliderA.getAttribute("aria-describedby") || "";
      const rangeTurboA = rangeHostA.querySelector('[data-cep-input="turbo"]');
      const rangeNumB = rangeHostB.querySelector('input[type="number"][data-cep-input="limit"]');
      const rangeSliderB = rangeHostB.querySelector('input[type="range"][data-cep-range="limit"]');
      // Dual-mount: focus slider on B while A saves 50 -> blur slider B -> B converges cleanly to 50
      rangeSliderB.focus();
      rangeNumA.value = "50";
      rangeNumA.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      outsideFocusBtn.focus();
      await new Promise(r => setTimeout(r, 25));
      const rangeDualNumB = rangeNumB.value;
      const rangeDualSliderB = rangeSliderB.value;
      // Single-host side-effect: focus slider on A -> toggle turbo on A (server returns limit: 75) -> blur slider A -> A converges cleanly to 75
      rangeSliderA.focus();
      rangeTurboA.click();
      await new Promise(r => setTimeout(r, 25));
      outsideFocusBtn.focus();
      await new Promise(r => setTimeout(r, 25));
      const rangeSideEffectNumA = rangeNumA.value;
      const rangeSideEffectSliderA = rangeSliderA.value;
      for (const h of [rangeHostA, rangeHostB]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }
      outsideFocusBtn.remove();

      // 10p. Concurrent sibling save while Host B has in-flight PATCH (rejects -> rolls back to v_good!)
      //      AND while Host B has pending debounce timer (reverts draft back to v0 + blurs -> converges to v_good!)
      const concA = document.createElement("div");
      const concB = document.createElement("div");
      concA.dataset.cepContribSlot = "smart_upgrade";
      concB.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(concA, concB);
      let concServer = "v0";
      let rejectConcBad;
      const concApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_conc_sib:smart_upgrade:sec",
                extension_id: "ext_conc_sib",
                display_name: "并发双挂回滚收敛",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "双挂并发一致性",
                fields: [{ key: "note", type: "text", label: "说明", default: "v0", max_length: 40 }],
                values: { note: concServer },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (payload.patch.note === "v_bad") {
            await new Promise((_, rej) => { rejectConcBad = rej; });
          }
          concServer = payload.patch.note;
          return { status: "ok", data: { ok: true, values: { note: concServer } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(concA, "smart_upgrade", { api: concApi });
      await window.CompanionCepSlotRenderer.mountSlot(concB, "smart_upgrade", { api: concApi });
      const concInA = concA.querySelector('[data-cep-input="note"]');
      const concInB = concB.querySelector('[data-cep-input="note"]');
      // Sub-case (a): Host B starts slow failing PATCH "v_bad" -> Host A commits "v_good" -> Host B rejects -> rolls back to "v_good"
      concInB.focus();
      concInB.value = "v_bad";
      concInB.blur();
      await new Promise(r => setTimeout(r, 15));
      concInA.focus();
      concInA.value = "v_good";
      concInA.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      rejectConcBad(Object.assign(new Error("v_bad rejected"), { status: 400 }));
      await new Promise(r => setTimeout(r, 30));
      const concBValAfterFail = concInB.value;
      // Sub-case (b): Host B starts typing "v_tmp" (pending debounce) -> Host A commits "v_final" -> Host B reverts draft to "v_good" and blurs -> converges to "v_final"
      concInB.focus();
      concInB.value = "v_tmp";
      concInB.dispatchEvent(new Event("input", { bubbles: true }));
      concInA.value = "v_final";
      concInA.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      concInB.value = "v_good";
      concInB.dispatchEvent(new Event("input", { bubbles: true }));
      concInB.blur();
      await new Promise(r => setTimeout(r, 30));
      const concBValAfterTimerRevert = concInB.value;
      const concServerAfterTimerRevert = concServer;
      for (const h of [concA, concB]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10q. Tag suggestion click (duplicate or new) preserves unrelated draft text in addInput
      const sugHost = document.createElement("div");
      sugHost.dataset.cepContribSlot = "maintenance";
      document.body.appendChild(sugHost);
      let sugServerTags = ["alpha"];
      const sugApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "maintenance",
              contributions: [{
                contribution_id: "ext_tag_sug:maintenance:sec",
                extension_id: "ext_tag_sug",
                display_name: "推荐标签保留草稿",
                slot: "maintenance",
                section_id: "sec",
                title: "推荐标签交互",
                fields: [{ key: "labels", type: "tags", label: "标签", default: ["alpha"], suggestions: ["alpha", "beta"], max_items: 6 }],
                values: { labels: [...sugServerTags] },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          sugServerTags = [...payload.patch.labels];
          return { status: "ok", data: { ok: true, values: { labels: [...sugServerTags] } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(sugHost, "maintenance", { api: sugApi });
      const sugInput = sugHost.querySelector(".cep-v25-tags-input");
      const sugBtns = Array.from(sugHost.querySelectorAll(".cep-v25-tag-sug"));
      sugInput.value = "custom_draft";
      sugBtns[0].click(); // "+ alpha" (already present)
      await new Promise(r => setTimeout(r, 15));
      const sugDraftAfterDup = sugInput.value;
      sugBtns[1].click(); // "+ beta" (new)
      await new Promise(r => setTimeout(r, 25));
      const sugDraftAfterNew = sugInput.value;
      const sugServerFinal = [...sugServerTags];
      window.CompanionCepSlotRenderer.unmountSlot(sugHost);
      sugHost.remove();

      // 10r. Same-card 2-field concurrent PATCH: flag_b starts first, flag_a starts while flag_b is in flight;
      //      PATCH-B resolves first ({flag_a:true, flag_b:true}) then delayed PATCH-A returns stale ({flag_a:true, flag_b:false})
      //      MUST NOT overwrite flag_b back to false in DOM, cache, or sibling host!
      const mfHost1 = document.createElement("div");
      const mfHost2 = document.createElement("div");
      mfHost1.dataset.cepContribSlot = "performance_tuning";
      mfHost2.dataset.cepContribSlot = "performance_tuning";
      document.body.append(mfHost1, mfHost2);
      let resolveMfA;
      let resolveMfB;
      const mfApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "performance_tuning",
              contributions: [{
                contribution_id: "ext_mf_conc:performance_tuning:sec",
                extension_id: "ext_mf_conc",
                display_name: "同卡双字段并发防覆盖",
                slot: "performance_tuning",
                section_id: "sec",
                title: "多字段并发安全",
                fields: [
                  { key: "flag_a", type: "bool", label: "开关甲", default: false },
                  { key: "flag_b", type: "bool", label: "开关乙", default: false },
                ],
                values: { flag_a: false, flag_b: false },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (Object.prototype.hasOwnProperty.call(payload.patch, "flag_b")) {
            await new Promise(r => { resolveMfB = r; });
            return { status: "ok", data: { ok: true, values: { flag_a: true, flag_b: true } } };
          }
          if (Object.prototype.hasOwnProperty.call(payload.patch, "flag_a")) {
            await new Promise(r => { resolveMfA = r; });
            return { status: "ok", data: { ok: true, values: { flag_a: true, flag_b: false } } };
          }
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(mfHost1, "performance_tuning", { api: mfApi });
      await window.CompanionCepSlotRenderer.mountSlot(mfHost2, "performance_tuning", { api: mfApi });
      const mfSwA1 = mfHost1.querySelector('[data-cep-input="flag_a"]');
      const mfSwB1 = mfHost1.querySelector('[data-cep-input="flag_b"]');
      const mfSwB2 = mfHost2.querySelector('[data-cep-input="flag_b"]');
      mfSwB1.click(); // PATCH-B starts first
      await new Promise(r => setTimeout(r, 10));
      mfSwA1.click(); // PATCH-A starts while PATCH-B is in flight
      await new Promise(r => setTimeout(r, 10));
      resolveMfB(); // PATCH-B settles first -> flag_b = true
      await new Promise(r => setTimeout(r, 20));
      resolveMfA(); // delayed PATCH-A settles second with stale flag_b = false
      await new Promise(r => setTimeout(r, 25));
      const mfFinalB1 = mfSwB1.getAttribute("aria-checked") || "";
      const mfFinalB2 = mfSwB2.getAttribute("aria-checked") || "";
      const mfCachedB = (await window.CompanionCepSlotRenderer.fetchContributions("performance_tuning", { api: mfApi }))[0]?.values?.flag_b;
      for (const h of [mfHost1, mfHost2]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10s. Dual-mount sibling sync during local client-error draft + concurrent other-field PATCH:
      //      Host 1 holds invalid 999 on limit_n and starts slow PATCH-A on flag_a; Host 2 saves limit_n=80;
      //      delayed PATCH-A returning stale limit_n=10 MUST NOT overwrite Host 2 back to 10 or regress Host 1's deferred sync!
      const dsHost1 = document.createElement("div");
      const dsHost2 = document.createElement("div");
      dsHost1.dataset.cepContribSlot = "smart_upgrade";
      dsHost2.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(dsHost1, dsHost2);
      let releaseDsFlagA;
      let dsLimitServer = 10;
      const dsApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_ds_conc:smart_upgrade:sec",
                extension_id: "ext_ds_conc",
                display_name: "双挂草稿与跨字段防回退",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "并发兄弟同步保护",
                fields: [
                  { key: "flag_a", type: "bool", label: "开关", default: false },
                  { key: "limit_n", type: "number", label: "阈值", default: 10, min: 0, max: 100 },
                ],
                values: { flag_a: false, limit_n: dsLimitServer },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (Object.prototype.hasOwnProperty.call(payload.patch, "flag_a")) {
            await new Promise(r => { releaseDsFlagA = r; });
            return { status: "ok", data: { ok: true, values: { flag_a: true, limit_n: 10 } } };
          }
          if (Object.prototype.hasOwnProperty.call(payload.patch, "limit_n")) {
            dsLimitServer = Number(payload.patch.limit_n);
            return { status: "ok", data: { ok: true, values: { flag_a: false, limit_n: dsLimitServer } } };
          }
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(dsHost1, "smart_upgrade", { api: dsApi });
      await window.CompanionCepSlotRenderer.mountSlot(dsHost2, "smart_upgrade", { api: dsApi });
      const dsFlag1 = dsHost1.querySelector('[data-cep-input="flag_a"]');
      const dsLimit1 = dsHost1.querySelector('input[type="number"][data-cep-input="limit_n"]');
      const dsLimit2 = dsHost2.querySelector('input[type="number"][data-cep-input="limit_n"]');
      dsLimit1.focus();
      dsLimit1.value = "999";
      dsLimit1.dispatchEvent(new Event("input", { bubbles: true }));
      dsFlag1.click(); // slow PATCH-A starts while limit_n has invalid draft
      await new Promise(r => setTimeout(r, 15));
      dsLimit2.focus();
      dsLimit2.value = "80";
      dsLimit2.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      releaseDsFlagA(); // delayed PATCH-A resolves with stale limit_n=10
      await new Promise(r => setTimeout(r, 25));
      const dsHost2AfterStaleA = dsLimit2.value;
      const dsCachedAfterStaleA = (await window.CompanionCepSlotRenderer.fetchContributions("smart_upgrade", { api: dsApi }))[0]?.values?.limit_n;
      // Now revert Host 1 from 999 back to 10 and blur -> must converge cleanly to 80!
      dsLimit1.focus();
      dsLimit1.value = "10";
      dsLimit1.dispatchEvent(new Event("input", { bubbles: true }));
      dsLimit1.blur();
      await new Promise(r => setTimeout(r, 25));
      const dsHost1AfterRevertBlur = dsLimit1.value;
      for (const h of [dsHost1, dsHost2]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10t. mountDiagnostics slow initial/remount fetch vs fast manual "刷新诊断" click:
      //      neither a late HTTP 500 nor a late stale payload from Request #1 may overwrite Request #2's healthy ready state!
      const diagRaceHost = document.createElement("div");
      document.body.appendChild(diagRaceHost);
      const diagRaceTarget = { bot_id: "b1", target_id: "t1", role_id: "r1" };
      let diagRaceCall = 0;
      let rejectSlowMountDiag;
      let resolveSlowStaleDiag;
      const diagRaceApi = async () => {
        diagRaceCall += 1;
        if (diagRaceCall === 1) {
          return {
            status: "ok",
            data: {
              protocol_version: "2.5",
              scope: "window",
              extensions: [{
                extension_id: "ext_diag_race2",
                display_name: "诊断刷新竞态扩展",
                status: "needs_authorization",
                code: "missing_window_authorization",
                missing_capabilities: ["decision.infer"],
                message_zh: "等待授权",
              }],
            },
          };
        }
        if (diagRaceCall === 2) {
          await new Promise((_, rej) => { rejectSlowMountDiag = rej; });
        }
        if (diagRaceCall === 4) {
          await new Promise(r => { resolveSlowStaleDiag = r; });
          return {
            status: "ok",
            data: {
              protocol_version: "2.5",
              scope: "window",
              extensions: [{
                extension_id: "ext_diag_race2",
                display_name: "诊断刷新竞态扩展",
                status: "needs_authorization",
                code: "missing_window_authorization",
                missing_capabilities: ["decision.infer"],
                message_zh: "旧快照状态",
              }],
            },
          };
        }
        return {
          status: "ok",
          data: {
            protocol_version: "2.5",
            scope: "window",
            extensions: [{
              extension_id: "ext_diag_race2",
              display_name: "诊断刷新竞态扩展",
              status: "ready",
              code: "ok",
              message_zh: "当前窗口授权正常",
            }],
          },
        };
      };
      // Prime cache with call #1
      await window.CompanionCepSlotRenderer.mountDiagnostics(diagRaceHost, { api: diagRaceApi, target: diagRaceTarget });
      // Case A: force remount (call #2 hangs & later fails 500) while user clicks manual refresh (call #3 -> ready)
      const slowMountErrPromise = window.CompanionCepSlotRenderer.mountDiagnostics(diagRaceHost, { api: diagRaceApi, target: diagRaceTarget, force: true });
      await new Promise(r => setTimeout(r, 15));
      diagRaceHost.querySelector("[data-cep-diag-refresh]")?.click();
      await new Promise(r => setTimeout(r, 25));
      rejectSlowMountDiag(Object.assign(new Error("late 500 error"), { status: 500 }));
      await slowMountErrPromise;
      await new Promise(r => setTimeout(r, 20));
      const diagRaceErrBannerAfter500 = Boolean(diagRaceHost.querySelector("[data-cep-diag-error-banner]"));
      const diagRaceBadgeAfter500 = diagRaceHost.querySelector("[data-cep-diag-badge]")?.dataset?.cepDiagBadge || "";
      const diagRaceCountAfter500 = diagRaceHost.querySelectorAll("[data-cep-diag-extension]").length;
      // Case B: force remount (call #4 hangs & later returns stale needs_authorization) while user clicks manual refresh (call #5 -> ready)
      const slowMountStalePromise = window.CompanionCepSlotRenderer.mountDiagnostics(diagRaceHost, { api: diagRaceApi, target: diagRaceTarget, force: true });
      await new Promise(r => setTimeout(r, 15));
      diagRaceHost.querySelector("[data-cep-diag-refresh]")?.click();
      await new Promise(r => setTimeout(r, 25));
      resolveSlowStaleDiag();
      await slowMountStalePromise;
      await new Promise(r => setTimeout(r, 20));
      const diagRaceBadgeAfterStale = diagRaceHost.querySelector("[data-cep-diag-badge]")?.dataset?.cepDiagBadge || "";
      window.CompanionCepSlotRenderer.unmountDiagnostics(diagRaceHost);
      diagRaceHost.remove();

      // 10u. Stale out-of-order PATCH finally drain across dual-mount resolve, reject, dual-reject, and tags non-resurrection
      const drainHost1 = document.createElement("div");
      const drainHost2 = document.createElement("div");
      drainHost1.dataset.cepContribSlot = "smart_upgrade";
      drainHost2.dataset.cepContribSlot = "smart_upgrade";
      document.body.append(drainHost1, drainHost2);
      let drainModeServer = "A";
      let drainTagsServer = ["a"];
      const drainResolvers = [];
      const drainTagPatches = [];
      let holdNextEnumPatch = false;
      let rejectNextEnumPatch = false;
      let holdNextTagPatch = false;
      const drainApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "smart_upgrade",
              contributions: [{
                contribution_id: "ext_drain_sib:smart_upgrade:sec",
                extension_id: "ext_drain_sib",
                display_name: "延迟兄弟同步收敛",
                slot: "smart_upgrade",
                section_id: "sec",
                title: "乱序终止收敛校验",
                fields: [
                  {
                    key: "mode",
                    type: "enum",
                    label: "运行档位",
                    default: "A",
                    options: [
                      { value: "A", label: "甲" },
                      { value: "B", label: "乙" },
                      { value: "C", label: "丙" },
                      { value: "D", label: "丁" },
                    ],
                  },
                  { key: "labels", type: "tags", label: "关键词", default: ["a"], max_items: 8 },
                ],
                values: { mode: drainModeServer, labels: [...drainTagsServer] },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (Object.prototype.hasOwnProperty.call(payload.patch, "mode")) {
            const val = payload.patch.mode;
            if (holdNextEnumPatch) {
              holdNextEnumPatch = false;
              return new Promise((resolve, reject) => {
                drainResolvers.push({ val, resolve, reject });
              });
            }
            if (rejectNextEnumPatch) {
              rejectNextEnumPatch = false;
              throw Object.assign(new Error("enum rejected"), { status: 400 });
            }
            drainModeServer = val;
            return { status: "ok", data: { ok: true, values: { mode: drainModeServer } } };
          }
          if (Object.prototype.hasOwnProperty.call(payload.patch, "labels")) {
            const list = [...payload.patch.labels];
            drainTagPatches.push(list);
            if (holdNextTagPatch) {
              holdNextTagPatch = false;
              return new Promise(resolve => {
                drainResolvers.push({ labels: list, resolve });
              });
            }
            drainTagsServer = list;
            return { status: "ok", data: { ok: true, values: { labels: [...drainTagsServer] } } };
          }
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(drainHost1, "smart_upgrade", { api: drainApi });
      await window.CompanionCepSlotRenderer.mountSlot(drainHost2, "smart_upgrade", { api: drainApi });
      const getCheckedMode = h => h.querySelector('[data-cep-option-value][aria-checked="true"]')?.dataset?.cepOptionValue || "";
      const clickMode = (h, v) => h.querySelector(`[data-cep-option-value="${v}"]`).click();

      // Sub-case 1: stale #1 resolves after #2 resolved and host1 saved "D"
      holdNextEnumPatch = true;
      clickMode(drainHost2, "B"); // #1 slow
      await new Promise(r => setTimeout(r, 10));
      clickMode(drainHost2, "C"); // #2 fast resolves
      await new Promise(r => setTimeout(r, 20));
      clickMode(drainHost1, "D"); // sibling host1 saves "D" while #1 still in flight
      await new Promise(r => setTimeout(r, 20));
      drainResolvers.shift().resolve({ status: "ok", data: { ok: true, values: { mode: "B" } } });
      await new Promise(r => setTimeout(r, 25));
      const drainModeAfterStaleResolve = getCheckedMode(drainHost2);

      // Sub-case 2: stale #3 rejects after #4 resolved and host1 saved "C"
      holdNextEnumPatch = true;
      clickMode(drainHost2, "A"); // #3 slow
      await new Promise(r => setTimeout(r, 10));
      clickMode(drainHost2, "B"); // #4 fast resolves
      await new Promise(r => setTimeout(r, 20));
      clickMode(drainHost1, "C"); // sibling host1 saves "C" while #3 still in flight
      await new Promise(r => setTimeout(r, 20));
      drainResolvers.shift().reject(Object.assign(new Error("stale #3 fail"), { status: 400 }));
      await new Promise(r => setTimeout(r, 25));
      const drainModeAfterStaleReject = getCheckedMode(drainHost2);

      // Sub-case 3: dual-reject (#6 rejects -> rollback with server error -> host1 saves "D" -> stale #5 rejects)
      holdNextEnumPatch = true;
      clickMode(drainHost2, "A"); // #5 slow
      await new Promise(r => setTimeout(r, 10));
      rejectNextEnumPatch = true;
      clickMode(drainHost2, "B"); // #6 rejects -> rolls back to "C" with error + alert
      await new Promise(r => setTimeout(r, 20));
      clickMode(drainHost1, "D"); // sibling host1 saves "D"
      await new Promise(r => setTimeout(r, 20));
      drainResolvers.shift().reject(Object.assign(new Error("stale #5 fail"), { status: 400 }));
      await new Promise(r => setTimeout(r, 25));
      const drainModeAfterDualReject = getCheckedMode(drainHost2);
      const drainErrClearedAfterDualReject = !drainHost2.querySelector('[data-cep-field="mode"]').classList.contains("is-error");
      const drainAlertClearedAfterDualReject = Boolean(drainHost2.querySelector("[data-cep-card-alert]")?.hidden);

      // Sub-case 4: tags non-resurrection (host2 adds "b" slow #1 then "c" fast #2 -> host1 removes "a" -> stale #1 resolves -> host2 removes "c")
      const drainTagIn2 = drainHost2.querySelector(".cep-v25-tags-input");
      holdNextTagPatch = true;
      drainTagIn2.value = "b";
      drainTagIn2.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 10));
      drainTagIn2.value = "c";
      drainTagIn2.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 20));
      // Now server & host1 have ["a", "b", "c"]; host1 removes "a" -> ["b", "c"]
      drainHost1.querySelector('.cep-v25-tag-remove[data-cep-tag-value="a"]').click();
      await new Promise(r => setTimeout(r, 20));
      // Stale #1 resolves -> host2 MUST drain deferredSiblingSync and converge to ["b", "c"]
      drainResolvers.shift().resolve({ status: "ok", data: { ok: true, values: { labels: ["a", "b"] } } });
      await new Promise(r => setTimeout(r, 25));
      const drainTagsHost2AfterStale = Array.from(drainHost2.querySelectorAll(".cep-v25-tag-remove")).map(b => b.dataset.cepTagValue);
      // Now remove "c" in host2 -> MUST send ["b"], NEVER resurrecting deleted "a"!
      drainHost2.querySelector('.cep-v25-tag-remove[data-cep-tag-value="c"]').click();
      await new Promise(r => setTimeout(r, 25));
      const drainTagsLastPatch = drainTagPatches[drainTagPatches.length - 1] || [];
      const drainTagsFinalServer = [...drainTagsServer];
      for (const h of [drainHost1, drainHost2]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
        h.remove();
      }

      // 10v. mountSlot() busy-skip MUST NOT poison state.sourceCacheItems, so subsequent idle mountSlot renders newer cached payload
      const busyCacheHost = document.createElement("div");
      busyCacheHost.dataset.cepContribSlot = "maintenance";
      document.body.appendChild(busyCacheHost);
      let busyCacheExtra = "srv_1";
      let releaseBusyCacheFetch;
      let busyCacheCalls = 0;
      const busyCacheApi = async () => {
        busyCacheCalls += 1;
        if (busyCacheCalls === 2) {
          await new Promise(r => { releaseBusyCacheFetch = r; });
        }
        return {
          status: "ok",
          data: {
            slot: "maintenance",
            contributions: [{
              contribution_id: "ext_busy_cache:maintenance:sec",
              extension_id: "ext_busy_cache",
              display_name: "忙时跳过防缓存毒化",
              slot: "maintenance",
              section_id: "sec",
              title: "空闲重挂更新",
              fields: [
                { key: "memo", type: "text", label: "备注", default: "m0", max_length: 40 },
                { key: "extra", type: "text", label: "附加字段", default: "srv_1", max_length: 40 },
              ],
              values: { memo: "m0", extra: busyCacheExtra },
            }],
          },
        };
      };
      await window.CompanionCepSlotRenderer.mountSlot(busyCacheHost, "maintenance", { api: busyCacheApi });
      busyCacheExtra = "srv_2";
      const busyRemountPromise = window.CompanionCepSlotRenderer.mountSlot(busyCacheHost, "maintenance", { api: busyCacheApi, force: true });
      const busyMemoInput = busyCacheHost.querySelector('[data-cep-input="memo"]');
      busyMemoInput.focus();
      await new Promise(r => setTimeout(r, 15));
      releaseBusyCacheFetch();
      await busyRemountPromise;
      const busyExtraWhileFocused = busyCacheHost.querySelector('[data-cep-input="extra"]')?.value || "";
      busyMemoInput.blur();
      await new Promise(r => setTimeout(r, 15));
      // Subsequent idle mountSlot within TTL hits cached "srv_2" and MUST render it cleanly!
      await window.CompanionCepSlotRenderer.mountSlot(busyCacheHost, "maintenance", { api: busyCacheApi });
      const busyExtraAfterIdleMount = busyCacheHost.querySelector('[data-cep-input="extra"]')?.value || "";
      window.CompanionCepSlotRenderer.unmountSlot(busyCacheHost);
      busyCacheHost.remove();

      // 10w. bool <label> click toggles switch (htmlFor), enum uses <span> (not orphan <label>), & valuesEqual revert clears stale cardAlert
      const a11yHost = document.createElement("div");
      a11yHost.dataset.cepContribSlot = "performance_tuning";
      document.body.appendChild(a11yHost);
      let failA11yNumOnce = true;
      const a11yApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "performance_tuning",
              contributions: [{
                contribution_id: "ext_a11y_lbl:performance_tuning:sec",
                extension_id: "ext_a11y_lbl",
                display_name: "标签语义与横幅清理",
                slot: "performance_tuning",
                section_id: "sec",
                title: "交互细节验证",
                fields: [
                  { key: "enabled", type: "bool", label: "点击标签切换", default: false },
                  {
                    key: "tier",
                    type: "enum",
                    label: "档位组",
                    default: "a",
                    options: [
                      { value: "a", label: "档甲" },
                      { value: "b", label: "档乙" },
                    ],
                  },
                  { key: "limit", type: "number", label: "上限", default: 50, min: 1, max: 100 },
                ],
                values: { enabled: false, tier: "a", limit: 50 },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (Object.prototype.hasOwnProperty.call(payload.patch, "limit") && failA11yNumOnce) {
            failA11yNumOnce = false;
            await new Promise(r => setTimeout(r, 25));
            throw Object.assign(new Error("limit fail"), { status: 400 });
          }
          return { status: "ok", data: { ok: true, values: { ...payload.patch } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(a11yHost, "performance_tuning", { api: a11yApi });
      const boolLabel = a11yHost.querySelector('[data-cep-field="enabled"] .cep-v25-field-label');
      const boolSw = a11yHost.querySelector('[data-cep-input="enabled"]');
      const boolLabelHtmlForMatches = boolLabel.tagName === "LABEL" && boolLabel.htmlFor === boolSw.id && Boolean(boolSw.id);
      boolLabel.click();
      await new Promise(r => setTimeout(r, 25));
      const boolCheckedAfterLabelClick = boolSw.getAttribute("aria-checked") || "";
      const enumLabelTag = a11yHost.querySelector('[data-cep-field="tier"] .cep-v25-field-label')?.tagName || "";
      // Trigger failure while user holds invalid 999 draft -> cardAlert visible -> revert back to 50 (valuesEqual fast path) -> cardAlert clears!
      const a11yLimitIn = a11yHost.querySelector('input[type="number"][data-cep-input="limit"]');
      a11yLimitIn.focus();
      a11yLimitIn.value = "60";
      a11yLimitIn.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 5));
      a11yLimitIn.value = "999";
      a11yLimitIn.dispatchEvent(new Event("input", { bubbles: true }));
      await new Promise(r => setTimeout(r, 40));
      const a11yAlertVisibleOnFail = !a11yHost.querySelector("[data-cep-card-alert]")?.hidden;
      a11yLimitIn.value = "50";
      a11yLimitIn.dispatchEvent(new Event("input", { bubbles: true }));
      a11yLimitIn.blur();
      await new Promise(r => setTimeout(r, 20));
      const a11yAlertHiddenAfterRevert = Boolean(a11yHost.querySelector("[data-cep-card-alert]")?.hidden);
      window.CompanionCepSlotRenderer.unmountSlot(a11yHost);
      a11yHost.remove();

      // 10x. Clean blur after server-rejected text Enter or range change MUST preserve server rollback error & card alert until next real edit
      const srvErrHost = document.createElement("div");
      const srvErrOutside = document.createElement("button");
      srvErrOutside.type = "button";
      srvErrOutside.textContent = "blur target";
      srvErrHost.dataset.cepContribSlot = "maintenance";
      document.body.append(srvErrHost, srvErrOutside);
      let srvErrRejectMode = true;
      const srvErrApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "maintenance",
              contributions: [{
                contribution_id: "ext_srv_err_blur:maintenance:sec",
                extension_id: "ext_srv_err_blur",
                display_name: "回滚错误失焦保留",
                slot: "maintenance",
                section_id: "sec",
                title: "失焦不抹除回滚错误",
                fields: [
                  { key: "note", type: "text", label: "说明", default: "orig", max_length: 40 },
                  { key: "limit", type: "number", label: "上限", default: 50, min: 0, max: 100 },
                ],
                values: { note: "orig", limit: 50 },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          if (srvErrRejectMode) {
            throw Object.assign(new Error("server rejected"), { data: { message_zh: "服务端拒绝此值，已回滚。" } });
          }
          return { status: "ok", data: { ok: true, values: { ...payload.patch } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(srvErrHost, "maintenance", { api: srvErrApi });
      const srvErrTxt = srvErrHost.querySelector('[data-cep-input="note"]');
      const srvErrTxtMsg = srvErrHost.querySelector('[data-cep-field-error="note"]');
      const srvErrRange = srvErrHost.querySelector('input[type="range"][data-cep-range="limit"]');
      const srvErrRangeMsg = srvErrHost.querySelector('[data-cep-field-error="limit"]');
      const srvErrAlert = srvErrHost.querySelector("[data-cep-card-alert]");
      // Text Enter reject -> blur outside -> error & alert MUST stay visible!
      srvErrTxt.focus();
      srvErrTxt.value = "bad_val";
      srvErrTxt.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      srvErrOutside.focus();
      await new Promise(r => setTimeout(r, 25));
      const srvErrTxtKeptAfterBlur = !srvErrTxtMsg.hidden && srvErrTxtMsg.textContent.includes("服务端拒绝此值");
      const srvErrAlertKeptAfterTxtBlur = !srvErrAlert.hidden && srvErrAlert.textContent.includes("服务端拒绝此值");
      // Range change reject -> blur outside -> error & alert MUST stay visible!
      srvErrRange.focus();
      srvErrRange.value = "80";
      srvErrRange.dispatchEvent(new Event("change", { bubbles: true }));
      await new Promise(r => setTimeout(r, 25));
      srvErrOutside.focus();
      await new Promise(r => setTimeout(r, 25));
      const srvErrRangeKeptAfterBlur = !srvErrRangeMsg.hidden && srvErrRangeMsg.textContent.includes("服务端拒绝此值");
      const srvErrAlertKeptAfterRangeBlur = !srvErrAlert.hidden && srvErrAlert.textContent.includes("服务端拒绝此值");
      // Next valid edit clears the error & alert cleanly
      srvErrRejectMode = false;
      srvErrTxt.focus();
      srvErrTxt.value = "accepted_val";
      srvErrTxt.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      await new Promise(r => setTimeout(r, 25));
      const srvErrClearedOnValidEdit = srvErrTxtMsg.hidden && srvErrAlert.hidden;
      window.CompanionCepSlotRenderer.unmountSlot(srvErrHost);
      srvErrHost.remove();
      srvErrOutside.remove();

      // 10y. Per-render renderAbort cycles cleanly across repeated "刷新诊断" clicks and in-place mountSlot refreshes (0 retained detached listeners)
      const origAddListener = EventTarget.prototype.addEventListener;
      const capturedDiagSignals = [];
      const capturedSlotSignals = [];
      EventTarget.prototype.addEventListener = function patchedAdd(type, listener, opts) {
        if (opts && typeof opts === "object" && opts.signal) {
          if (this?.dataset?.cepDiagRefresh === "true" && type === "click") {
            capturedDiagSignals.push(opts.signal);
          } else if (this?.dataset?.cepInput === "leak_probe" && type === "blur") {
            capturedSlotSignals.push(opts.signal);
          }
        }
        return origAddListener.call(this, type, listener, opts);
      };
      let diagPrevSignalsAborted = false;
      let diagDistinctSignals = 0;
      let diagLastSignalAbortedOnUnmount = false;
      let slotPrevSignalAbortedOnInPlace = false;
      let slotLastSignalAbortedOnUnmount = false;
      try {
        const leakDiagHost = document.createElement("div");
        document.body.appendChild(leakDiagHost);
        const leakDiagApi = async () => ({
          status: "ok",
          data: {
            protocol_version: "2.5",
            scope: "global",
            extensions: [{
              extension_id: "ext_leak_diag",
              display_name: "诊断监听释放测试",
              status: "ready",
              code: "ok",
              requires_window_grant: false,
              message_zh: "正常",
            }],
          },
        });
        await window.CompanionCepSlotRenderer.mountDiagnostics(leakDiagHost, { api: leakDiagApi });
        for (let i = 0; i < 3; i += 1) {
          leakDiagHost.querySelector("[data-cep-diag-refresh]")?.click();
          await new Promise(r => setTimeout(r, 25));
        }
        diagDistinctSignals = new Set(capturedDiagSignals).size;
        diagPrevSignalsAborted = capturedDiagSignals.length >= 4
          && capturedDiagSignals.slice(0, -1).every(s => s.aborted === true)
          && capturedDiagSignals[capturedDiagSignals.length - 1].aborted === false;
        window.CompanionCepSlotRenderer.unmountDiagnostics(leakDiagHost);
        diagLastSignalAbortedOnUnmount = capturedDiagSignals[capturedDiagSignals.length - 1]?.aborted === true;
        leakDiagHost.remove();

        const leakSlotHost = document.createElement("div");
        leakSlotHost.dataset.cepContribSlot = "maintenance";
        document.body.appendChild(leakSlotHost);
        let leakVal = "v1";
        const leakSlotApi = async () => ({
          status: "ok",
          data: {
            slot: "maintenance",
            contributions: [{
              contribution_id: "ext_leak_slot:maintenance:sec",
              extension_id: "ext_leak_slot",
              display_name: "槽位监听释放测试",
              slot: "maintenance",
              section_id: "sec",
              title: "原地刷新不泄漏监听",
              fields: [{ key: "leak_probe", type: "text", label: "探针", default: "v1", max_length: 40 }],
              values: { leak_probe: leakVal },
            }],
          },
        });
        await window.CompanionCepSlotRenderer.mountSlot(leakSlotHost, "maintenance", { api: leakSlotApi });
        leakVal = "v2";
        await window.CompanionCepSlotRenderer.mountSlot(leakSlotHost, "maintenance", { api: leakSlotApi, force: true });
        slotPrevSignalAbortedOnInPlace = capturedSlotSignals.length === 2
          && capturedSlotSignals[0] !== capturedSlotSignals[1]
          && capturedSlotSignals[0].aborted === true
          && capturedSlotSignals[1].aborted === false;
        window.CompanionCepSlotRenderer.unmountSlot(leakSlotHost);
        slotLastSignalAbortedOnUnmount = capturedSlotSignals[1]?.aborted === true;
        leakSlotHost.remove();
      } finally {
        EventTarget.prototype.addEventListener = origAddListener;
      }

      // 10z. Keyboard focus retention on tags chip removal + extension_credential_mismatch hides window-grant CTA
      const tagFocusHost = document.createElement("div");
      tagFocusHost.dataset.cepContribSlot = "maintenance";
      document.body.appendChild(tagFocusHost);
      let tagFocusServer = ["one", "two"];
      const tagFocusApi = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return {
            status: "ok",
            data: {
              slot: "maintenance",
              contributions: [{
                contribution_id: "ext_tag_focus:maintenance:sec",
                extension_id: "ext_tag_focus",
                display_name: "标签移除焦点保留",
                slot: "maintenance",
                section_id: "sec",
                title: "键盘焦点连续性",
                fields: [{ key: "labels", type: "tags", label: "标签", default: ["one", "two"], max_items: 6 }],
                values: { labels: [...tagFocusServer] },
              }],
            },
          };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          tagFocusServer = [...payload.patch.labels];
          return { status: "ok", data: { ok: true, values: { labels: [...tagFocusServer] } } };
        }
        return { status: "ok", data: {} };
      };
      await window.CompanionCepSlotRenderer.mountSlot(tagFocusHost, "maintenance", { api: tagFocusApi });
      const rmOne = tagFocusHost.querySelector('.cep-v25-tag-remove[data-cep-tag-value="one"]');
      rmOne.focus();
      rmOne.click();
      const focusAfterRemoveOne = document.activeElement?.dataset?.cepTagValue || "";
      const rmTwo = tagFocusHost.querySelector('.cep-v25-tag-remove[data-cep-tag-value="two"]');
      rmTwo.click();
      const focusAfterRemoveLast = document.activeElement?.classList?.contains?.("cep-v25-tags-input") === true;
      window.CompanionCepSlotRenderer.unmountSlot(tagFocusHost);
      tagFocusHost.remove();

      const credMismatchHost = document.createElement("div");
      document.body.appendChild(credMismatchHost);
      await window.CompanionCepSlotRenderer.mountDiagnostics(credMismatchHost, {
        force: true,
        api: async () => ({
          status: "ok",
          data: {
            protocol_version: "2.5",
            scope: "window",
            extensions: [{
              extension_id: "ext_cred_mismatch",
              display_name: "凭据不匹配扩展",
              status: "needs_authorization",
              code: "extension_credential_mismatch",
              message_zh: "扩展凭据不匹配，请重新核验配置",
              missing_capabilities: [],
              issues: [],
            }],
          },
        }),
        onGrantAction: () => {},
      });
      const credMismatchHasGrantBtn = Boolean(credMismatchHost.querySelector("[data-cep-diag-grant]"));
      const credMismatchHasNonWinHint = Boolean(credMismatchHost.querySelector("[data-cep-diag-non-window-auth]"));
      window.CompanionCepSlotRenderer.unmountDiagnostics(credMismatchHost);
      credMismatchHost.remove();

      // 10aa. Returning to Maintenance with warm cache: non-silent refresh() MUST defer via renderWhenSlotIdle
      //       while a maintenance CEP slot input is focused/dirty, then resume cleanly after blur!
      const maintReturnWrap = document.createElement("div");
      document.body.appendChild(maintReturnWrap);
      let maintFetchRound = 0;
      let releaseSecondMaintRefresh;
      const maintPagePayload = round => ({
        generated_at: `2026-12-28T12:0${round}:00+08:00`,
        summary: { total_tokens: 100 * round, total_calls: round, input_tokens: 60 * round, output_tokens: 40 * round },
        daily: [{ date: "2026-12-28", total_tokens: 100 * round, calls: round }],
        providers: [],
      });
      const savedProductProps = {
        request: window.CompanionProduct.request,
        connection: window.CompanionProduct.connection,
        role: window.CompanionProduct.role,
        scopeKey: window.CompanionProduct.scopeKey,
        bridgeNow: window.CompanionProduct.bridgeNow,
      };
      const maintSlotItems = [{
        contribution_id: "ext_maint_warm:maintenance:sec",
        extension_id: "ext_maint_warm",
        display_name: "维护热缓存测试",
        slot: "maintenance",
        section_id: "sec",
        title: "维护插槽焦点保护",
        fields: [{ key: "draft_k", type: "text", label: "草稿项", default: "v1", max_length: 40 }],
        values: { draft_k: "v1" },
      }];
      const maintMockBridge = {
        apiGet: async route => {
          if (String(route).endsWith("/maintenance")) {
            maintFetchRound += 1;
            if (maintFetchRound === 2) {
              await new Promise(r => { releaseSecondMaintRefresh = r; });
            }
            return { status: "ok", data: maintPagePayload(maintFetchRound) };
          }
          if (String(route).endsWith("/voice") || String(route).endsWith("/image")) {
            return { status: "ok", data: { providers: [], actions: [] } };
          }
          if (String(route).includes("/balance")) {
            return { status: "ok", data: { stations: [] } };
          }
          return { status: "ok", data: { provider_id: "p1", configured: true } };
        },
        apiPost: async () => ({ status: "ok", data: {} }),
      };
      window.CompanionProduct.connection = () => ({ state: "ready" });
      window.CompanionProduct.role = () => ({
        role_id: "r_maint_warm",
        model_api: "/astrbot_plugin_private_companion/models/r_maint_warm",
      });
      window.CompanionProduct.scopeKey = () => "maint-warm-scope";
      window.CompanionProduct.bridgeNow = () => maintMockBridge;
      window.CompanionProduct.request = async (method, route, payload) => {
        if (method === "GET" && route === "cep/contributions") {
          return { status: "ok", data: { slot: "maintenance", contributions: structuredClone(maintSlotItems) } };
        }
        if (method === "POST" && route === "cep/contributions/patch") {
          maintSlotItems[0].values.draft_k = payload.patch.draft_k;
          return { status: "ok", data: { ok: true, values: { draft_k: payload.patch.draft_k } } };
        }
        return { status: "ok", data: {} };
      };
      let maintSameInputAfterNonSilentRefresh = false;
      let maintFocusedAfterNonSilentRefresh = false;
      let maintDraftKeptAfterNonSilentRefresh = "";
      let maintResumedAfterBlur = false;
      try {
        window.CompanionCepSlotRenderer.invalidateCache("maintenance");
        // First mount warms maintenanceCache & CEP maintenance slot cache
        window.CompanionMaintenancePage.mount(maintReturnWrap);
        await new Promise(r => setTimeout(r, 80));
        window.CompanionMaintenancePage.unmount();
        // Second mount restores warm cache, paints immediately, mounts CEP slot, and fires slow non-silent refresh()
        window.CompanionMaintenancePage.mount(maintReturnWrap);
        await new Promise(r => setTimeout(r, 40));
        const warmMaintInput = maintReturnWrap.querySelector('[data-cep-contrib-slot="maintenance"] [data-cep-input="draft_k"]');
        warmMaintInput.focus();
        warmMaintInput.value = "unsaved_typing";
        warmMaintInput.dispatchEvent(new Event("input", { bubbles: true }));
        releaseSecondMaintRefresh?.();
        await new Promise(r => setTimeout(r, 60));
        const afterRefreshInput = maintReturnWrap.querySelector('[data-cep-contrib-slot="maintenance"] [data-cep-input="draft_k"]');
        maintSameInputAfterNonSilentRefresh = afterRefreshInput === warmMaintInput;
        maintFocusedAfterNonSilentRefresh = document.activeElement === warmMaintInput;
        maintDraftKeptAfterNonSilentRefresh = warmMaintInput.value;
        // Blur input -> PATCH saves "unsaved_typing" -> deferred maintenance render resumes cleanly!
        warmMaintInput.blur();
        await new Promise(r => setTimeout(r, 120));
        maintResumedAfterBlur = maintReturnWrap.querySelector('[data-cep-contrib-slot="maintenance"] [data-cep-input="draft_k"]')?.value === "unsaved_typing";
      } finally {
        window.CompanionMaintenancePage.unmount();
        maintReturnWrap.remove();
        Object.assign(window.CompanionProduct, savedProductProps);
      }

      // 10j. Warm-cache mountDiagnostics skips redundant DOM rebuild (no animation replay) + invalid_selection card body aligns with badge
      const warmDiagHost = document.createElement("div");
      document.body.appendChild(warmDiagHost);
      const warmDiagTarget = { bot_id: "b1", target_id: "t1", role_id: "r1" };
      const warmDiagApi = async () => ({
        status: "ok",
        data: {
          protocol_version: "2.5",
          scope: "invalid_selection",
          selection_error: { code: "persona_not_resolved", message: "Role not resolved" },
          extensions: [{
            extension_id: "ext_warm_diag",
            display_name: "热缓存诊断扩展",
            status: "ready",
            code: "ok",
            requires_window_grant: true,
            message_zh: "协议已接入，请在顶部选择私聊窗口以核验该窗口授权",
          }],
        },
      });
      await window.CompanionCepSlotRenderer.mountDiagnostics(warmDiagHost, { api: warmDiagApi, target: warmDiagTarget });
      const invalidSelCardReason = warmDiagHost.querySelector(".cep-diag-reason")?.textContent || "";
      const warmDiagMount2 = window.CompanionCepSlotRenderer.mountDiagnostics(warmDiagHost, { api: warmDiagApi, target: warmDiagTarget });
      const stripNodeDuringWarmMount = warmDiagHost.querySelector("[data-cep-diagnostics-strip]");
      await warmDiagMount2;
      const warmDiagReusedStripNode = warmDiagHost.querySelector("[data-cep-diagnostics-strip]") === stripNodeDuringWarmMount;
      window.CompanionCepSlotRenderer.unmountDiagnostics(warmDiagHost);
      warmDiagHost.remove();

      window.CompanionCepSlotRenderer.unmountSlot(liveTypeHost);
      liveTypeHost.remove();

      for (const h of [maintHost, abortHost, imeHost, ...wrap.querySelectorAll("[data-cep-contrib-slot]")]) {
        window.CompanionCepSlotRenderer.unmountSlot(h);
      }
      window.CompanionCepSlotRenderer.unmountDiagnostics(nonWinDiagHost);
      wrap.remove();
      maintHost.remove();
      abortHost.remove();
      imeHost.remove();
      nonWinDiagHost.remove();
      authWrap.remove();

      return {
        syncReturnedWhileFocused,
        tabSameHost,
        tabKeptInputB,
        tabKeptFocusOnB,
        tabSlotStillBusy,
        stillAliveMidPatch,
        busyMidPatch,
        replacedAfterSettle,
        inputBAfterSettle,
        maintBusyOnFocus,
        maintFiredMidPatch,
        maintFiredAfterPatch,
        remountedValueAfterMidFlightUnmount,
        abortFailToast,
        patchesDuringIme,
        tagsDraftIntactDuringIme,
        patchesAfterIme,
        nonWinHasGrantBtn,
        nonWinGuidanceText,
        nonWinPopulatedHasGrantBtn,
        nonWinPopulatedGuidance,
        numDeferredReturn,
        numDeadlockResolved,
        numSubsequentSyncReturned,
        overlapOriginVal,
        overlapSiblingVal,
        overlapCachedVal,
        bgPreservedSameInput,
        bgPreservedFocus,
        orderAfterReload,
        diagDeltaOnReload,
        errBeforeToggle,
        errClassBeforeToggle,
        afterPatchChecked,
        afterSlowGetChecked,
        cachedFlagAfterSlowGet,
        slowRemountFlag,
        errHiddenAfterToggle,
        errTextAfterToggle,
        errClassAfterToggle,
        limitValAfterToggle,
        delegatedTagsRemaining,
        mixedAuthHasGrantBtn,
        invalidSelSubtitle,
        invalidSelBadge,
        invalidSelScopeAttr,
        noteAfterPatch1Resolve,
        noteSavingAfterResolve,
        scoreAfterPatch1Resolve,
        scoreErrAfterPatch1Resolve,
        scoreIsErrAfterPatch1Resolve,
        scoreSavingAfterResolve,
        failNoteAfterReject,
        failNextPatchSent,
        enumAfterArrowRight,
        focusedAfterArrowRight,
        rovingBefore,
        rovingAfter,
        enumAfterEnd,
        focusedAfterEnd,
        enumAfterHome,
        focusedAfterHome,
        pillAfterInvalidSuccess,
        pillAfterInvalidFail,
        pillAfterRevertSameValue,
        pillWhileOtherInFlight,
        pillAfterAllSettled,
        sibBValAfterASave,
        sibBErrAfterASave,
        blockedStatusText,
        blockedSaveStillDisabled,
        blockedReloadFocused,
        oooErrSourceAfterFail2,
        oooDomAfterResolve1,
        oooErrClearedAfterResolve1,
        oooBoolPatchesSnapshot,
        sibDescribedByAttr,
        sib1ValAfterGood,
        sib1ErrClearedAfterGood,
        revertPatchesAfterRollbackSync,
        sib1ValWhileFocused,
        revertPatchesAfterFocusedBlur,
        sibSyncServerFinal,
        sib1ValAfterFocusedBlur,
        sibSyncServerAfterFollowup,
        tags1ChipsAfterSibUpdate,
        tags1DraftPreserved,
        tags1StillFocused,
        tagsFinalServer,
        tagsLastPatch,
        detourRejectVal,
        detourRejectIsErr,
        detourRejectErrSrc,
        detourRejectPill,
        detourResolveVal,
        detourResolvePill,
        sigSameInputNode,
        sigUpdatedVal,
        oooTxtAValWhileFocused,
        oooTxtBValWhileFocused,
        oooTxtAErrCleared,
        oooCardAlertHidden,
        oooTxtAValAfterBlur,
        oooTxtDraftProtected,
        oooTxtRevertedDraftConverged,
        rangeSliderDescribedBy,
        rangeDualNumB,
        rangeDualSliderB,
        rangeSideEffectNumA,
        rangeSideEffectSliderA,
        concBValAfterFail,
        concBValAfterTimerRevert,
        concServerAfterTimerRevert,
        sugDraftAfterDup,
        sugDraftAfterNew,
        sugServerFinal,
        mfFinalB1,
        mfFinalB2,
        mfCachedB,
        dsHost2AfterStaleA,
        dsCachedAfterStaleA,
        dsHost1AfterRevertBlur,
        diagRaceErrBannerAfter500,
        diagRaceBadgeAfter500,
        diagRaceCountAfter500,
        diagRaceBadgeAfterStale,
        drainModeAfterStaleResolve,
        drainModeAfterStaleReject,
        drainModeAfterDualReject,
        drainErrClearedAfterDualReject,
        drainAlertClearedAfterDualReject,
        drainTagsHost2AfterStale,
        drainTagsLastPatch,
        drainTagsFinalServer,
        busyExtraWhileFocused,
        busyExtraAfterIdleMount,
        boolLabelHtmlForMatches,
        boolCheckedAfterLabelClick,
        enumLabelTag,
        a11yAlertVisibleOnFail,
        a11yAlertHiddenAfterRevert,
        srvErrTxtKeptAfterBlur,
        srvErrAlertKeptAfterTxtBlur,
        srvErrRangeKeptAfterBlur,
        srvErrAlertKeptAfterRangeBlur,
        srvErrClearedOnValidEdit,
        diagDistinctSignals,
        diagPrevSignalsAborted,
        diagLastSignalAbortedOnUnmount,
        slotPrevSignalAbortedOnInPlace,
        slotLastSignalAbortedOnUnmount,
        focusAfterRemoveOne,
        focusAfterRemoveLast,
        credMismatchHasGrantBtn,
        credMismatchHasNonWinHint,
        maintSameInputAfterNonSilentRefresh,
        maintFocusedAfterNonSilentRefresh,
        maintDraftKeptAfterNonSilentRefresh,
        maintResumedAfterBlur,
        invalidSelCardReason,
        warmDiagReusedStripNode,
      };
    } finally {
      window.CompanionProduct.request = origProductRequest;
    }
  });

  assert.equal(lifecycleCheck.syncReturnedWhileFocused, false, "焦点在 smart_upgrade 输入框内时 syncHost 必须推迟");
  assert.equal(lifecycleCheck.tabSameHost, true, "Tab 切换至同槽下一个输入框时绝不能销毁重建宿主节点");
  assert.equal(lifecycleCheck.tabKeptInputB, true, "Tab 切换后第二个输入框 DOM 节点必须保持原实例");
  assert.equal(lifecycleCheck.tabKeptFocusOnB, true, "Tab 切换后焦点必须留在第二个输入框上，绝不丢失");
  assert.equal(lifecycleCheck.tabSlotStillBusy, true, "Tab 切入第二个输入框后 isSlotBusy 必须继续返回 true");
  assert.equal(lifecycleCheck.stillAliveMidPatch, true, "blur 触发 80ms 在途 PATCH 期间，16ms rAF 绝不能提前销毁宿主");
  assert.equal(lifecycleCheck.busyMidPatch, true, "blur 后只要 PATCH 仍在途，isSlotBusy 必须返回 true");
  assert.equal(lifecycleCheck.replacedAfterSettle, true, "80ms PATCH 完成并落盘后，被推迟的 host 必须干净完成刷新");
  assert.equal(lifecycleCheck.inputBAfterSettle, "saved-on-blur", "延迟刷新重建后的输入框必须呈现最新已保存值，绝不能回弹旧缓存");
  assert.equal(lifecycleCheck.maintBusyOnFocus, true, "maintenance 槽位聚焦时 isSlotBusy 必须返回 true");
  assert.equal(lifecycleCheck.maintFiredMidPatch, 0, "maintenance 槽位 blur 在途 PATCH 未完成前，whenSlotIdle 不得提前触发重绘");
  assert.equal(lifecycleCheck.maintFiredAfterPatch, 1, "maintenance 槽位在途 PATCH 完成后，whenSlotIdle 必须准确触发一次");
  assert.equal(lifecycleCheck.remountedValueAfterMidFlightUnmount, "confirmed-after-unmount", "即便宿主在 PATCH 途中被显式卸载，服务端确认后仍须更新缓存避免重挂回弹旧值");
  assert.ok(lifecycleCheck.abortFailToast.some(m => m.includes("服务端拒绝保存草稿")), "即便宿主在 PATCH 途中被卸载，服务端拒绝保存时仍须弹出错误提示而非静默吞错");
  assert.equal(lifecycleCheck.patchesDuringIme, 0, "中文拼音 IME 组合输入期间（含 229 回车与超 450ms 停顿）绝不能提前发送未完成拼音 PATCH");
  assert.equal(lifecycleCheck.tagsDraftIntactDuringIme, "pin'yin", "中文 IME 组合回车选词时，tags 输入框不得把未完成拼音误添加为标签");
  assert.deepEqual(
    lifecycleCheck.patchesAfterIme,
    [{ draft_a: "你好世界" }, { draft_tags: ["默认", "中文标签"] }],
    "IME 组合结束（compositionend）后的真实回车必须正常提交中文文本与标签",
  );
  assert.equal(lifecycleCheck.nonWinHasGrantBtn, false, "非窗口级授权码（host_account_grant_required）不得误显示窗口一键前往授权按钮");
  assert.ok(lifecycleCheck.nonWinGuidanceText.includes("宿主账号") || lifecycleCheck.nonWinGuidanceText.includes("凭据"), "非窗口级授权缺失应展示清晰宿主/凭据引导");
  assert.equal(lifecycleCheck.nonWinPopulatedHasGrantBtn, false, "即使后端在 host_account_grant_required 上带出 missing_capabilities，也绝不能误显示窗口一键前往授权按钮");
  assert.ok(lifecycleCheck.nonWinPopulatedGuidance.includes("宿主账号") || lifecycleCheck.nonWinPopulatedGuidance.includes("凭据"));
  assert.equal(lifecycleCheck.numDeferredReturn, false, "数值输入防抖期间 syncHost 必须先推迟");
  assert.equal(lifecycleCheck.numDeadlockResolved, true, "数值 50->99->50 并在 360ms 前失焦走 valuesEqual 早退时，whenSlotIdle 仍必须唤醒完成刷新，绝不永久死锁");
  assert.equal(lifecycleCheck.numSubsequentSyncReturned, true, "防抖早退解除推迟后，宿主绝不能卡在 deferredHosts 导致后续 syncHost 永久失效");
  assert.equal(lifecycleCheck.overlapOriginVal, "B", "重叠编辑 A->B 成功且 B->C 失败时，原宿主应回滚到 B");
  assert.equal(lifecycleCheck.overlapSiblingVal, "B", "重叠编辑 A->B 成功且 B->C 失败时，兄弟双挂宿主也必须同步为 B，不得滞留 A");
  assert.equal(lifecycleCheck.overlapCachedVal, "B", "重叠编辑 A->B 成功且 B->C 失败时，缓存必须同步为 B，新挂宿主读取到 B");
  assert.equal(lifecycleCheck.bgPreservedSameInput, true, "缓存过期后台 GET 返回时，若用户已聚焦输入框绝不能销毁重建 DOM");
  assert.equal(lifecycleCheck.bgPreservedFocus, true, "缓存过期后台 GET 返回时必须保住用户输入框焦点");
  assert.equal(lifecycleCheck.diagDeltaOnReload, 1, "点击重新读取时应仅挂载刷新一次诊断，禁止并发双挂");
  assert.deepEqual(lifecycleCheck.orderAfterReload, ["grants#2", "diag#2"], "点击重新读取必须先拉取最新窗口授权快照，再顺序刷新诊断，消除陈旧快照竞态");
  assert.equal(lifecycleCheck.errClassBeforeToggle, true, "非法数值 999 应标记 .is-error");
  assert.match(lifecycleCheck.errBeforeToggle, /100/);
  assert.equal(lifecycleCheck.afterPatchChecked, "true", "快速 PATCH 提交后开关应为 true");
  assert.equal(lifecycleCheck.afterSlowGetChecked, "true", "慢速旧 GET 在快速 PATCH 并失焦后晚到时，绝不能将实时 DOM 翻转回 false");
  assert.equal(lifecycleCheck.cachedFlagAfterSlowGet, true, "慢速旧 GET 晚到后缓存必须仍保持 true");
  assert.equal(lifecycleCheck.slowRemountFlag, true, "fetchContributions 在 !isFreshWrite 时应回落返回更新后的缓存值");
  assert.equal(lifecycleCheck.limitValAfterToggle, "999", "带校验错误的兄弟字段在别的字段保存回写时绝不能被意外清空或覆盖");
  assert.equal(lifecycleCheck.errClassAfterToggle, true, "带校验错误的兄弟字段被保留草稿时应继续保持 .is-error 样式一致");
  assert.equal(lifecycleCheck.errHiddenAfterToggle, false, "带校验错误的兄弟字段未被覆盖时应保持对应校验错误可见");
  assert.match(lifecycleCheck.errTextAfterToggle, /100/);
  assert.equal(lifecycleCheck.noteAfterPatch1Resolve, "abcde", "文本字段在途 PATCH #1 返回时绝不能将用户继续输入的 'abcde' 覆盖回 'abcd'");
  assert.equal(lifecycleCheck.noteSavingAfterResolve, false, "在途 PATCH #1 完成后必须清除 is-saving 状态类");
  assert.equal(lifecycleCheck.scoreAfterPatch1Resolve, "999", "数值字段在途 PATCH #1 返回时绝不能覆盖用户新输入的非法草稿 '999'");
  assert.match(lifecycleCheck.scoreErrAfterPatch1Resolve, /100/, "数值字段在途 PATCH #1 返回时绝不能抹掉用户当前活跃的校验报错");
  assert.equal(lifecycleCheck.scoreIsErrAfterPatch1Resolve, true);
  assert.equal(lifecycleCheck.scoreSavingAfterResolve, false);
  assert.equal(lifecycleCheck.failNoteAfterReject, "fail1_next", "在途 PATCH #1 失败回滚时绝不能覆盖用户已经继续输入的 'fail1_next'");
  assert.equal(lifecycleCheck.failNextPatchSent, true, "PATCH #1 失败后，本地状态回滚应允许用户后续草稿 'fail1_next' 正常提交");
  assert.equal(lifecycleCheck.enumAfterArrowRight, "mid", "enum 单选组按 ArrowRight 应切换至下一项");
  assert.equal(lifecycleCheck.focusedAfterArrowRight, "mid", "enum 单选组按 ArrowRight 应同步移动焦点至下一项");
  assert.deepEqual(lifecycleCheck.rovingBefore, [0, -1], "enum 单选组初始应使用 WAI-ARIA roving tabindex (0 / -1)");
  assert.deepEqual(lifecycleCheck.rovingAfter, [-1, 0], "enum 单选组切换后 roving tabindex 应同步更新为 (-1 / 0)");
  assert.equal(lifecycleCheck.enumAfterEnd, "high", "enum 单选组按 End 应跳至末项");
  assert.equal(lifecycleCheck.focusedAfterEnd, "high", "enum 单选组按 End 应同步移动焦点至末项");
  assert.equal(lifecycleCheck.enumAfterHome, "low", "enum 单选组按 Home 应跳至首项");
  assert.equal(lifecycleCheck.focusedAfterHome, "low", "enum 单选组按 Home 应同步移动焦点至首项");
  assert.equal(lifecycleCheck.pillAfterInvalidSuccess.hidden, true, "在途 PATCH 期间输入非法值后，PATCH 成功结束时状态胶囊不得永久卡在『正在保存…』");
  assert.notEqual(lifecycleCheck.pillAfterInvalidSuccess.tone, "saving");
  assert.equal(lifecycleCheck.pillAfterInvalidFail.tone, "risk", "在途 PATCH 期间输入非法值后，PATCH 失败时状态胶囊应切换为 risk『保存失败』而非卡在『正在保存…』");
  assert.equal(lifecycleCheck.pillAfterInvalidFail.text, "保存失败");
  assert.equal(lifecycleCheck.pillAfterRevertSameValue.hidden, true, "60->6->60 改回原值走 valuesEqual 早退后，状态胶囊必须清空而非卡在『正在保存…』");
  assert.notEqual(lifecycleCheck.pillAfterRevertSameValue.tone, "saving");
  assert.equal(lifecycleCheck.pillWhileOtherInFlight.tone, "saving", "同卡片多字段并发保存时，快字段先返回不得在慢字段仍在途期间提前翻绿为『已同步』");
  assert.equal(lifecycleCheck.pillAfterAllSettled.tone, "ok", "同卡片最后一个在途字段完成后，状态胶囊应正常切换为『已同步』");
  assert.equal(lifecycleCheck.pillAfterAllSettled.text, "已同步");
  assert.equal(lifecycleCheck.sibBValAfterASave, "999", "双挂兄弟宿主 B 带有校验错误草稿时，宿主 A 保存不得覆盖 B 的输入框草稿");
  assert.equal(lifecycleCheck.sibBErrAfterASave, true, "双挂兄弟宿主 B 的校验错误状态不得被宿主 A 同步清除");
  assert.match(lifecycleCheck.blockedStatusText, /重新读取/, "blocked 状态下点击『一键前往授权』必须引导用户先点击『重新读取』");
  assert.ok(!lifecycleCheck.blockedStatusText.includes("点击「保存授权」"), "blocked 状态下 save 按钮禁用，绝不能误导用户点击『保存授权』");
  assert.equal(lifecycleCheck.blockedSaveStillDisabled, true);
  assert.equal(lifecycleCheck.blockedReloadFocused, true, "blocked 状态下点击『一键前往授权』应自动聚焦『重新读取』按钮");
  assert.equal(lifecycleCheck.oooErrSourceAfterFail2, "server", "服务端拒绝回滚应标记 data-cep-error-source='server'");
  assert.equal(lifecycleCheck.oooDomAfterResolve1, "true", "乱序并发开关：POST #2 拒绝回滚后 POST #1 成功落盘时，DOM 开关必须收敛为 true 并与模型锁步");
  assert.equal(lifecycleCheck.oooErrClearedAfterResolve1, true, "乱序收敛到最新服务端已确认值后，陈旧的服务端回滚错误标记必须清除");
  assert.deepEqual(lifecycleCheck.oooBoolPatchesSnapshot, [true, false, false], "乱序收敛为已开启后，用户再次点击开关必须正确发送 false（绝不能模型/DOM 分裂）");
  assert.match(lifecycleCheck.sibDescribedByAttr, /-desc$/, "带 description 的文本字段应绑定 aria-describedby 指向说明段落");
  assert.equal(lifecycleCheck.sib1ValAfterGood, "GOOD", "双挂兄弟宿主曾有服务端回滚错误时，另一宿主保存新值后必须清除陈旧错误并同步为 'GOOD'");
  assert.equal(lifecycleCheck.sib1ErrClearedAfterGood, true);
  assert.equal(lifecycleCheck.revertPatchesAfterRollbackSync, 0, "同步收敛后再次聚焦并失焦不得向服务端发送回退 PATCH");
  assert.equal(lifecycleCheck.sib1ValWhileFocused, "GOOD", "兄弟宿主输入框正处于聚焦状态时，外部保存不得打断当前输入 DOM");
  assert.equal(lifecycleCheck.revertPatchesAfterFocusedBlur, 0, "聚焦未改动的输入框失焦时，由于 model 与 DOM 保持锁步，绝不能悄悄把服务端新值回退为旧值");
  assert.equal(lifecycleCheck.sibSyncServerFinal, "NEWER", "服务端最新值 'NEWER' 不得被未改动失焦静默覆盖");
  assert.equal(lifecycleCheck.sib1ValAfterFocusedBlur, "NEWER", "此前因聚焦而延后的兄弟同步值，应在用户干净失焦后收敛至服务端最新值 'NEWER'");
  assert.equal(lifecycleCheck.sibSyncServerAfterFollowup, "GOOD", "失焦收敛至 'NEWER' 后，用户若再次主动输入旧值 'GOOD' 并回车，应正常提交而非被误判无变化");
  assert.deepEqual(lifecycleCheck.tags1ChipsAfterSibUpdate, ["beta"], "双挂标签字段在宿主 1 聚焦输入新标签草稿期间，宿主 2 删除/新增标签必须立即同步宿主 1 的已选标签片与模型");
  assert.equal(lifecycleCheck.tags1DraftPreserved, "gam", "双挂标签同步更新芯片列表时，不得清空宿主 1 输入框中正在键入的草稿");
  assert.equal(lifecycleCheck.tags1StillFocused, true, "双挂标签同步更新芯片列表时，不得丢失宿主 1 输入框焦点");
  assert.deepEqual(lifecycleCheck.tagsLastPatch, ["beta", "gamma"], "双挂标签同步后在宿主 1 完成添加时，提交列表必须基于最新 ['beta'] 追加，绝不能复活已删除的 'alpha'");
  assert.deepEqual(lifecycleCheck.tagsFinalServer, ["beta", "gamma"]);
  assert.equal(lifecycleCheck.detourRejectVal, "A", "在途 PATCH(B) 期间先键入 C 再退格回 B 并失焦，若 PATCH(B) 被服务端拒绝，DOM 必须完整回滚至服务端确认值 'A'");
  assert.equal(lifecycleCheck.detourRejectIsErr, true, "折返失焦遇拒绝时必须展示字段错误态");
  assert.equal(lifecycleCheck.detourRejectErrSrc, "server", "折返失焦遇拒绝时应标记 data-cep-error-source='server'");
  assert.equal(lifecycleCheck.detourRejectPill.tone, "risk");
  assert.equal(lifecycleCheck.detourRejectPill.text, "已回滚");
  assert.equal(lifecycleCheck.detourResolveVal, "D", "在途 PATCH(D) 期间折返 D 并失焦，成功落盘时应保留 D");
  assert.equal(lifecycleCheck.detourResolvePill.tone, "ok");
  assert.equal(lifecycleCheck.detourResolvePill.text, "已同步");
  assert.equal(lifecycleCheck.sigSameInputNode, true, "强制后台刷新返回相同数据时，必须复用既有 DOM 节点，避免不必要重建与动画重播");
  assert.equal(lifecycleCheck.sigUpdatedVal, "updated_from_server", "强制后台刷新返回变化后的新数据时，必须正常更新 DOM");
  assert.equal(lifecycleCheck.oooTxtAValWhileFocused, "v1", "聚焦状态下乱序提交 PATCH #2 失败回滚后 PATCH #1 成功，无新草稿分叉时宿主 A 必须立即收敛至 'v1'");
  assert.equal(lifecycleCheck.oooTxtBValWhileFocused, "v1");
  assert.equal(lifecycleCheck.oooTxtAErrCleared, true, "乱序收敛至最新确认值 'v1' 后，陈旧的 PATCH #2 服务端回滚报错必须清除");
  assert.equal(lifecycleCheck.oooCardAlertHidden, true, "乱序收敛清空字段错误后，无残留错误时卡片级旧失败横幅应一并收起");
  assert.equal(lifecycleCheck.oooTxtAValAfterBlur, "v1", "聚焦收敛后失焦，宿主 A 必须保持 'v1'");
  assert.equal(lifecycleCheck.oooTxtDraftProtected, "draft_mid", "PATCH #4 失败后若用户已开始键入新草稿，迟到的 PATCH #3 成功不得覆盖该草稿");
  assert.equal(lifecycleCheck.oooTxtRevertedDraftConverged, "v3", "延迟同步期间用户若将草稿退回原值并失焦，必须经由 deferredSiblingSync 收敛至最新服务端值 'v3'");
  assert.match(lifecycleCheck.rangeSliderDescribedBy, /-desc$/, "带 description 的有界数值滑块应同步绑定 aria-describedby");
  assert.equal(lifecycleCheck.rangeDualNumB, "50", "双挂场景下滑块聚焦时延后的兄弟同步值，必须在滑块失焦后同步更新数字框");
  assert.equal(lifecycleCheck.rangeDualSliderB, "50", "双挂场景下滑块失焦后，滑块自身也必须同步更新至 '50'");
  assert.equal(lifecycleCheck.rangeSideEffectNumA, "75", "单宿主场景下滑块聚焦时触发服务端联动副作用更新，滑块失焦后数字框必须收敛至 '75'");
  assert.equal(lifecycleCheck.rangeSideEffectSliderA, "75", "单宿主场景下滑块失焦后，滑块自身也必须收敛至 '75'");
  assert.equal(lifecycleCheck.concBValAfterFail, "v_good", "宿主 B 有在途 PATCH 期间宿主 A 提交 'v_good'，若宿主 B 随后失败，必须回滚至最新已确认值 'v_good' 而非陈旧 'v0'");
  assert.equal(lifecycleCheck.concBValAfterTimerRevert, "v_final", "宿主 B 防抖期间宿主 A 提交 'v_final'，若宿主 B 退回旧值并失焦，必须收敛至 'v_final'");
  assert.equal(lifecycleCheck.concServerAfterTimerRevert, "v_final", "宿主 B 退回旧值失焦收敛时绝不能把服务端 'v_final' 覆写回旧值");
  assert.equal(lifecycleCheck.sugDraftAfterDup, "custom_draft", "点击已存在的推荐标签按钮不得清空输入框中无关草稿");
  assert.equal(lifecycleCheck.sugDraftAfterNew, "custom_draft", "点击新增推荐标签按钮不得清空输入框中无关草稿");
  assert.deepEqual(lifecycleCheck.sugServerFinal, ["alpha", "beta"]);
  assert.equal(lifecycleCheck.mfFinalB1, "true", "同卡片双字段并发切换：先开始的 flag_b 提交成功后，后开始的慢速 flag_a 携带旧快照绝不能把 flag_b 覆写回 false");
  assert.equal(lifecycleCheck.mfFinalB2, "true", "同卡片双字段并发切换：兄弟宿主上的 flag_b 也必须保持 true");
  assert.equal(lifecycleCheck.mfCachedB, true, "同卡片双字段并发切换：缓存中的 flag_b 必须保持 true");
  assert.equal(lifecycleCheck.dsHost2AfterStaleA, "80", "宿主 1 存在本地校验错误草稿期间，宿主 2 保存 80 后，宿主 1 迟到的另一字段旧快照绝不能把宿主 2 回退为 10");
  assert.equal(lifecycleCheck.dsCachedAfterStaleA, 80, "双挂并发回写保护：缓存中的 limit_n 必须保持 80");
  assert.equal(lifecycleCheck.dsHost1AfterRevertBlur, "80", "宿主 1 将非法草稿改回原值并失焦后，应经由 deferredSiblingSync 收敛至宿主 2 已保存的 80");
  assert.equal(lifecycleCheck.diagRaceErrBannerAfter500, false, "慢速初次挂载诊断请求晚到并报 500 时，绝不能用错误横幅冲掉用户手动『刷新诊断』拉回的健康列表");
  assert.equal(lifecycleCheck.diagRaceBadgeAfter500, "ready");
  assert.equal(lifecycleCheck.diagRaceCountAfter500, 1);
  assert.equal(lifecycleCheck.diagRaceBadgeAfterStale, "ready", "慢速初次挂载诊断请求晚到返回旧快照时，绝不能覆盖手动『刷新诊断』的 ready 结果");
  assert.equal(lifecycleCheck.drainModeAfterStaleResolve, "D", "乱序旧请求 #1 晚到成功退出 finally 时，必须排空 deferredSiblingSync 使宿主 2 收敛至兄弟保存的 'D'");
  assert.equal(lifecycleCheck.drainModeAfterStaleReject, "C", "乱序旧请求 #3 晚到失败退出 finally 时，必须排空 deferredSiblingSync 使宿主 2 收敛至兄弟保存的 'C'");
  assert.equal(lifecycleCheck.drainModeAfterDualReject, "D", "双拒绝后兄弟宿主已保存 'D'，旧请求 #5 晚到退出 finally 时宿主 2 必须收敛至 'D'");
  assert.equal(lifecycleCheck.drainErrClearedAfterDualReject, true, "双拒绝后经 deferredSiblingSync 收敛，陈旧回滚行错误必须清除");
  assert.equal(lifecycleCheck.drainAlertClearedAfterDualReject, true, "双拒绝后经 deferredSiblingSync 收敛，陈旧卡片失败横幅必须清除");
  assert.deepEqual(lifecycleCheck.drainTagsHost2AfterStale, ["b", "c"], "双挂标签在乱序旧请求退出 finally 后必须立即收敛至兄弟最新 ['b', 'c']");
  assert.deepEqual(lifecycleCheck.drainTagsLastPatch, ["b"], "收敛后移除 'c' 提交的标签列表必须为 ['b']，绝不能复活兄弟已删除的 'a'");
  assert.deepEqual(lifecycleCheck.drainTagsFinalServer, ["b"]);
  assert.equal(lifecycleCheck.busyExtraWhileFocused, "srv_1", "焦点在输入框内时后台刷新应推迟重绘保护编辑态");
  assert.equal(lifecycleCheck.busyExtraAfterIdleMount, "srv_2", "忙时跳过的刷新不得毒化 sourceCacheItems，失焦空闲后再次 mountSlot 必须正常呈现新缓存值 'srv_2'");
  assert.equal(lifecycleCheck.boolLabelHtmlForMatches, true, "布尔开关标签应通过 htmlFor 关联按钮 id");
  assert.equal(lifecycleCheck.boolCheckedAfterLabelClick, "true", "点击布尔开关标签文本应直接切换开关状态");
  assert.equal(lifecycleCheck.enumLabelTag, "SPAN", "enum 单选组标题应使用 <span> 而非无关联控件的孤立 <label>");
  assert.equal(lifecycleCheck.a11yAlertVisibleOnFail, true, "在途保存失败时卡片级告警横幅应展示");
  assert.equal(lifecycleCheck.a11yAlertHiddenAfterRevert, true, "将非法草稿改回原值走 valuesEqual 快路径清空行错误后，无残留错误时卡片告警横幅应自动收起");
  assert.equal(lifecycleCheck.srvErrTxtKeptAfterBlur, true, "服务端拒绝文本保存并回滚后，用户点击页面空白失焦不得悄悄抹除行内回滚错误");
  assert.equal(lifecycleCheck.srvErrAlertKeptAfterTxtBlur, true, "服务端拒绝文本保存并回滚后，失焦不得悄悄抹除卡片级失败横幅");
  assert.equal(lifecycleCheck.srvErrRangeKeptAfterBlur, true, "服务端拒绝滑块保存并回滚后，滑块失焦不得悄悄抹除行内回滚错误");
  assert.equal(lifecycleCheck.srvErrAlertKeptAfterRangeBlur, true, "服务端拒绝滑块保存并回滚后，滑块失焦不得悄悄抹除卡片级失败横幅");
  assert.equal(lifecycleCheck.srvErrClearedOnValidEdit, true, "后续真实有效编辑成功后应正常清除历史回滚错误与卡片横幅");
  assert.ok(lifecycleCheck.diagDistinctSignals >= 4, `每次『刷新诊断』应使用独立的每帧 renderAbort 信号，实际 ${lifecycleCheck.diagDistinctSignals}`);
  assert.equal(lifecycleCheck.diagPrevSignalsAborted, true, "『刷新诊断』重绘后，此前所有已分离按钮的 renderAbort 信号必须立即 abort 释放引用");
  assert.equal(lifecycleCheck.diagLastSignalAbortedOnUnmount, true, "unmountDiagnostics 必须同时 abort 当前 renderAbort");
  assert.equal(lifecycleCheck.slotPrevSignalAbortedOnInPlace, true, "mountSlot 原地重绘后，旧 DOM 的 renderAbort 信号必须立即 abort 释放旧监听闭包");
  assert.equal(lifecycleCheck.slotLastSignalAbortedOnUnmount, true, "unmountSlot 必须同时 abort 当前 renderAbort");
  assert.equal(lifecycleCheck.focusAfterRemoveOne, "two", "键盘激活移除标签按钮后，焦点应平滑移至相邻标签的移除按钮");
  assert.equal(lifecycleCheck.focusAfterRemoveLast, true, "移除最后一个标签后，焦点应回落至新增标签输入框而非掉回 document.body");
  assert.equal(lifecycleCheck.credMismatchHasGrantBtn, false, "extension_credential_mismatch 属于非窗口级凭据错误，不得误显窗口授权按钮");
  assert.equal(lifecycleCheck.credMismatchHasNonWinHint, true, "extension_credential_mismatch 应展示宿主/扩展凭据配置引导");
  assert.equal(lifecycleCheck.maintSameInputAfterNonSilentRefresh, true, "维护页带热缓存返回挂载时，非静默 refresh() 完成不得销毁已聚焦的 maintenance 槽位输入框 DOM 节点");
  assert.equal(lifecycleCheck.maintFocusedAfterNonSilentRefresh, true, "维护页非静默 refresh() 完成期间必须保持 maintenance 槽位输入框焦点");
  assert.equal(lifecycleCheck.maintDraftKeptAfterNonSilentRefresh, "unsaved_typing", "维护页非静默 refresh() 完成期间不得丢弃用户未保存的草稿");
  assert.equal(lifecycleCheck.maintResumedAfterBlur, true, "维护页输入框失焦且 PATCH 落盘后，被推迟的非静默 refresh() 重绘应干净恢复并保留最新值");
  assert.ok(!lifecycleCheck.invalidSelCardReason.includes("请在顶部选择私聊窗口"), "scope=invalid_selection 下卡片正文不得继续提示『请在顶部选择私聊窗口』");
  assert.match(lifecycleCheck.invalidSelCardReason, /角色核验|授权状态/);
  assert.equal(lifecycleCheck.warmDiagReusedStripNode, true, "热缓存命中且数据未变化时，mountDiagnostics 不得重复重建 DOM 重播入场动画");
  assert.deepEqual(lifecycleCheck.delegatedTagsRemaining, ["丙"], "事件委托移除标签在多次连续操作后必须准确生效");
  assert.equal(lifecycleCheck.mixedAuthHasGrantBtn, true, "非窗口级授权与未授权窗口能力并存时，必须保留一键前往授权按钮");
  assert.equal(lifecycleCheck.invalidSelScopeAttr, "invalid_selection");
  assert.match(lifecycleCheck.invalidSelSubtitle, /无法确认角色|完成一次对话/, "scope=invalid_selection 不得误报为未选择私聊窗口");
  assert.equal(lifecycleCheck.invalidSelBadge, "已接入 · 窗口待核验", "scope=invalid_selection 应显示准确的待核验窗口状态徽章");

  assert.equal(consoleErrors.length, 0, `Chromium 全流程控制台必须零报错：${consoleErrors.join("; ")}`);
});

test("CEP v2.5 static & WeakMap caching: module-scoped requesters, busy guards, and 404 suppression", async () => {
  // 1. app.js hoists cepDiagnosticsRequest to module scope (never redefined inside mountPanelWorkspaces)
  assert.match(APP_JS, /^const cepDiagnosticsRequest\s*=/m, "app.js 必须在模块顶层声明 cepDiagnosticsRequest 以复用 WeakMap 缓存");
  const mountWorkspacesIdx = APP_JS.indexOf("function mountPanelWorkspaces");
  assert.ok(mountWorkspacesIdx > 0);
  const mountWorkspacesSlice = APP_JS.slice(mountWorkspacesIdx, mountWorkspacesIdx + 2500);
  assert.ok(!/const\s+cepDiagnosticsRequest\s*=/.test(mountWorkspacesSlice), "mountPanelWorkspaces 内部不得每次重建 cepDiagnosticsRequest 闭包");

  // 2. laya-control-center.js hoists cepLayaSlotApi to module scope & avoids conversation.presentation broadcast
  assert.match(LAYA_JS, /async function cepLayaSlotApi\s*\(/, "laya-control-center.js 必须在模块级声明稳定引用 cepLayaSlotApi");
  assert.ok(!LAYA_JS.includes("state._cepSlotApi"), "laya-control-center.js 不得按次挂载在 state._cepSlotApi 上重建闭包");
  assert.match(LAYA_JS, /mountSlot\(cepLayaHost,\s*"laya_center",\s*\{\s*api:\s*cepLayaSlotApi\b/s);

  // 3. tuning-page.js hoists cepTuningSlotApi to module scope
  assert.match(TUNING_JS, /async function cepTuningSlotApi\s*\(/, "tuning-page.js 必须在模块级声明稳定引用 cepTuningSlotApi");
  assert.ok(!TUNING_JS.includes("state._cepSlotApi"), "tuning-page.js 不得按次挂载在 state._cepSlotApi 上重建闭包");
  assert.match(TUNING_JS, /mountSlot\(cepTuningHost,\s*"performance_tuning",\s*\{\s*api:\s*cepTuningSlotApi\b/s);

  // 4. maintenance-page.js, setup-guide.js, laya-control-center.js, and experience-presets.js guard ALL async renders behind isSlotBusy + whenSlotIdle
  assert.match(MAINT_JS, /function renderWhenSlotIdle\(/, "maintenance-page.js 必须提取共享 renderWhenSlotIdle 守护所有异步重绘");
  const refreshBalanceMatch = MAINT_JS.match(/async function refreshBalance\(\)[\s\S]*?\n  \}/);
  assert.ok(refreshBalanceMatch, "maintenance-page.js 应包含 refreshBalance");
  assert.ok(!/\brender\(\);/.test(refreshBalanceMatch[0]), "refreshBalance() 不得绕过 renderWhenSlotIdle 直接调用 render()");
  assert.match(refreshBalanceMatch[0], /renderWhenSlotIdle\(/, "refreshBalance() 必须经由 renderWhenSlotIdle 保护 maintenance 插槽焦点与在途 PATCH");
  assert.match(SETUP_JS, /function renderWhenSlotIdle\(/, "setup-guide.js 必须提取 renderWhenSlotIdle 守护所有异步重绘");
  const discoverInstallIdx = SETUP_JS.indexOf("discoverInstall().then");
  assert.ok(discoverInstallIdx > 0);
  assert.match(SETUP_JS.slice(discoverInstallIdx, discoverInstallIdx + 240), /renderWhenSlotIdle\(/, "discoverInstall() 异步回调必须走 renderWhenSlotIdle");
  assert.match(LAYA_JS, /function paintWhenSlotIdle\(/, "laya-control-center.js 必须用 paintWhenSlotIdle 保护异步事件重绘");
  assert.match(EXP_JS, /whenSlotIdle/, "experience-presets.js refreshHost 必须复用 whenSlotIdle 等待在途 PATCH 落盘");

  // 5. cep-authorization.js reload sequences sync(false, { forceDiagnostics: true })
  assert.match(AUTH_JS, /sync\(false,\s*\{\s*forceDiagnostics:\s*true\s*\}\)/, "cep-authorization.js 重新读取必须顺序执行 sync 与诊断刷新");

  // 6. Runtime WeakMap verification: stable module-scoped requester preserves 404/501 short-circuit & warm cache across calls
  const win = {};
  vm.runInNewContext(RENDERER_JS, {
    window: win,
    AbortController,
    setTimeout,
    clearTimeout,
    Date,
    Object,
    Array,
    String,
    Number,
    Boolean,
    Map,
    WeakMap,
    Set,
    Error,
    Promise,
    Math,
  });
  const renderer = win.CompanionCepSlotRenderer;
  let slot404Calls = 0;
  let diag404Calls = 0;
  const stableLegacyApi = async (method, route) => {
    if (route === "cep/contributions") slot404Calls += 1;
    if (route === "cep/diagnostics") diag404Calls += 1;
    const err = new Error("Not Found");
    err.status = 404;
    throw err;
  };
  await renderer.fetchContributions("laya_center", { api: stableLegacyApi });
  await renderer.fetchContributions("laya_center", { api: stableLegacyApi });
  await renderer.fetchContributions("laya_center", { api: stableLegacyApi });
  await renderer.fetchDiagnostics({ api: stableLegacyApi });
  await renderer.fetchDiagnostics({ api: stableLegacyApi });
  assert.equal(slot404Calls, 1, "共享稳定 requester 函数引用时，404 槽位降级熔断必须在跨重挂间持续生效（仅请求 1 次）");
  assert.equal(diag404Calls, 1, "共享稳定 requester 函数引用时，404 诊断降级熔断必须在跨窗口切换间持续生效（仅请求 1 次）");

  // 7. Stale in-flight GET responses (pre-invalidation or pre-force:true, including stale 404) MUST NOT poison fresh cache
  let releaseSlowSlotReq;
  let slotSeqCalls = 0;
  const raceSlotApi = async () => {
    slotSeqCalls += 1;
    if (slotSeqCalls === 1) {
      await new Promise(r => { releaseSlowSlotReq = r; });
      return {
        status: "ok",
        data: {
          slot: "laya_center",
          contributions: [{
            contribution_id: "ext_race:laya_center:s1",
            extension_id: "ext_race",
            slot: "laya_center",
            section_id: "s1",
            title: "竞态测试",
            fields: [{ key: "flag", type: "bool", label: "开关", default: false }],
            values: { flag: false },
          }],
        },
      };
    }
    return {
      status: "ok",
      data: {
        slot: "laya_center",
        contributions: [{
          contribution_id: "ext_race:laya_center:s1",
          extension_id: "ext_race",
          slot: "laya_center",
          section_id: "s1",
          title: "竞态测试",
          fields: [{ key: "flag", type: "bool", label: "开关", default: false }],
          values: { flag: true },
        }],
      },
    };
  };
  const slowSlotPromise = renderer.fetchContributions("laya_center", { api: raceSlotApi });
  const fastSlotRes = await renderer.fetchContributions("laya_center", { api: raceSlotApi, force: true });
  assert.equal(fastSlotRes[0].values.flag, true);
  releaseSlowSlotReq();
  await slowSlotPromise;
  const cachedAfterRace = await renderer.fetchContributions("laya_center", { api: raceSlotApi });
  assert.equal(cachedAfterRace[0].values.flag, true, "慢速旧 GET 在 force:true 新响应之后返回时，绝不能用旧值 flag=false 污染槽位缓存");

  // 7b. Stale 404 in-flight diagnostics GET after invalidate + fresh ready response MUST NOT poison diagCache / diagUnsupported
  let rejectSlowDiag404;
  let diagRaceCalls = 0;
  const raceDiagApi = async () => {
    diagRaceCalls += 1;
    if (diagRaceCalls === 1) {
      await new Promise((_, rej) => { rejectSlowDiag404 = rej; });
    }
    return {
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "global",
        extensions: [{
          extension_id: "ext_diag_race",
          display_name: "诊断竞态扩展",
          status: "ready",
          code: "ok",
          message_zh: "运行正常",
        }],
      },
    };
  };
  const slowDiagPromise = renderer.fetchDiagnostics({ api: raceDiagApi });
  renderer.invalidateCache("diagnostics");
  const fastDiagRes = await renderer.fetchDiagnostics({ api: raceDiagApi, force: true });
  assert.equal(fastDiagRes.extensions[0].status, "ready");
  rejectSlowDiag404(Object.assign(new Error("Not Found"), { status: 404 }));
  await slowDiagPromise;
  const cachedDiagAfterRace = await renderer.fetchDiagnostics({ api: raceDiagApi });
  assert.equal(cachedDiagAfterRace.extensions.length, 1, "旧的慢速 404 诊断响应晚到时，绝不能把新缓存置空或置位 diagUnsupported");
  assert.equal(cachedDiagAfterRace.extensions[0].status, "ready");

  // 8. extractErrorMessage prefers specific CEP ERROR_CODE_MESSAGES[code] over generic bridge fallback message
  const genericBridgeErr = Object.assign(new Error("操作未能完成，请刷新核对后重试。"), { code: "invalid_field_value" });
  assert.match(
    renderer._extractErrorMessage(genericBridgeErr),
    /参数值超出允许范围/,
    "当桥接层丢失 detail 仅保留机器错误码与泛化兜底文案时，应优先返回精确的 CEP 错误码中文提示",
  );
  const explicitZhErr = Object.assign(new Error("操作未能完成，请刷新核对后重试。"), {
    code: "invalid_field_value",
    data: { message_zh: "具体字段校验失败：端口需大于 1024" },
  });
  assert.equal(renderer._extractErrorMessage(explicitZhErr), "具体字段校验失败：端口需大于 1024");

  // 9. CompanionCepCapabilitySlots exports getPanels() AND app.js nativePluginTitles / resolveCrossPluginPanelTarget resolve live panels
  const capWin = {};
  vm.runInNewContext(CAP_SLOTS_JS, {
    window: capWin,
    document: { createElement: () => ({}) },
    setTimeout,
    clearTimeout,
    Date,
    Object,
    Array,
    String,
    Number,
    Boolean,
    Map,
    Set,
    Error,
    Promise,
    Math,
  });
  assert.equal(typeof capWin.CompanionCepCapabilitySlots?.getPanels, "function", "CompanionCepCapabilitySlots 必须导出 getPanels()");
  assert.equal(typeof capWin.CompanionCepCapabilitySlots?.getSnapshot, "function");
  const mockPanels = [{
    panel_id: "demo_panel",
    plugin_id: "ext_panel_demo",
    title: "演示协作面板",
    config_route: "/plugin-view/ext_panel_demo/%E6%BC%94%E7%A4%BA%E9%A1%B5%E9%9D%A2",
    slot: "action.capabilities",
  }];
  await capWin.CompanionCepCapabilitySlots.refresh({
    api: async (_m, route) => {
      if (route === "integration/panels") return { panels: mockPanels, services: [] };
      return {};
    },
    force: true,
  });
  const exportedPanels = capWin.CompanionCepCapabilitySlots.getPanels();
  assert.equal(exportedPanels.length, 1);
  assert.equal(exportedPanels[0].plugin_id, "ext_panel_demo");
  // Evaluate nativePluginTitles & resolveCrossPluginPanelTarget directly from app.js with live CompanionCepCapabilitySlots
  const titlesStart = APP_JS.indexOf("function nativePluginTitles()");
  const titlesEnd = APP_JS.indexOf("const CONFIG_PATH_PATTERN=");
  assert.ok(titlesStart > 0 && titlesEnd > titlesStart);
  const appHelperSandbox = {
    window: { CompanionCepCapabilitySlots: capWin.CompanionCepCapabilitySlots, CompanionExperiencePresets: null },
    product: { extensionCards: () => [], manifest: {} },
    integrationSnapshot: {},
    Object,
    Array,
    String,
    decodeURIComponent,
  };
  vm.runInNewContext(APP_JS.slice(titlesStart, titlesEnd), appHelperSandbox);
  const resolvedTitles = appHelperSandbox.nativePluginTitles();
  assert.equal(resolvedTitles.ext_panel_demo, "演示协作面板", "nativePluginTitles() 必须从 CompanionCepCapabilitySlots 动态解析扩展面板标题");
  const resolvedPanelTarget = appHelperSandbox.resolveCrossPluginPanelTarget("ext_panel_demo");
  assert.deepEqual(
    { ...resolvedPanelTarget },
    { page: "演示页面", title: "演示协作面板" },
    "resolveCrossPluginPanelTarget() 必须从 CompanionCepCapabilitySlots 动态解析跨插件面板深链目标",
  );

  // 10. reconcileDiagnosticsWithWindow preserves non-window requires_window_grant / auth_scope when requested=[]
  const nonWinReconciled = await renderer.fetchDiagnostics({
    force: true,
    target: { bot_id: "b1", target_id: "t1", role_id: "r1" },
    windowGrants: {
      extensions: [{
        extension_id: "ext_global_cred_only",
        requested: [],
        granted: [],
        needs_review: false,
      }],
    },
    api: async () => ({
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "window",
        extensions: [{
          extension_id: "ext_global_cred_only",
          display_name: "纯凭据扩展",
          status: "needs_authorization",
          code: "extension_credential_required",
          requires_window_grant: false,
          auth_scope: "host",
          message_zh: "需配置扩展凭据",
        }],
      },
    }),
  });
  assert.equal(nonWinReconciled.extensions[0].requires_window_grant, false, "requested=[] 时不得将纯凭据扩展的 requires_window_grant 误改为 true");
  assert.equal(nonWinReconciled.extensions[0].auth_scope, "host", "requested=[] 时不得将纯凭据扩展的 auth_scope 误改为 window");

  // 11. normalizeDiagnosticsPayload preserves selection_error when scope === "invalid_selection",
  //     AND reconcileDiagnosticsWithWindow NEVER upgrades invalid_selection to false-green ready even with stale windowGrants!
  const normInvalidSel = renderer._normalizeDiagnosticsPayload({
    protocol_version: "2.5",
    scope: "invalid_selection",
    selection_error: { code: "target_not_found", message: "窗口尚未建立" },
    extensions: [],
  });
  assert.equal(normInvalidSel.scope, "invalid_selection");
  assert.deepEqual({ ...normInvalidSel.selection_error }, { code: "target_not_found", message: "窗口尚未建立" });

  const invalidSelWithStaleGrants = await renderer.fetchDiagnostics({
    force: true,
    target: { bot_id: "b1", target_id: "t_stale", role_id: "r1" },
    windowGrants: {
      extensions: [{
        extension_id: "ext_stale_grant_test",
        requested: ["decision.infer"],
        granted: ["decision.infer"],
        needs_review: false,
      }],
    },
    api: async () => ({
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "invalid_selection",
        selection_error: { code: "target_not_found", message: "私聊窗口不存在" },
        extensions: [{
          extension_id: "ext_stale_grant_test",
          display_name: "陈旧快照防洗绿测试",
          status: "needs_authorization",
          code: "missing_window_authorization",
          missing_capabilities: ["decision.infer"],
          message_zh: "请确认当前窗口授权",
        }],
      },
    }),
  });
  assert.equal(invalidSelWithStaleGrants.scope, "invalid_selection", "scope=invalid_selection 绝不能被陈旧 windowGrants 改写为 window");
  assert.equal(invalidSelWithStaleGrants.extensions[0].status, "needs_authorization", "scope=invalid_selection 绝不能被陈旧 windowGrants 洗绿为 ready");

  // 12. Static hygiene: blocked-state snapshot guard, CompanionToast priority, loadAll paintWhenSlotIdle, trailing-slash strip, openPluginConfig parity
  assert.match(AUTH_JS, /windowGrants:\s*blocked\s*\?\s*null\s*:\s*snapshot/, "cep-authorization.js 在 sync 失败 blocked=true 时不得透传陈旧 snapshot 给诊断");
  assert.match(AUTH_JS, /CompanionToast\s*\|\|\s*window\.toast/, "cep-authorization.js 应优先调用 window.CompanionToast");
  assert.match(EXP_JS, /CompanionToast\s*\|\|\s*window\.toast/, "experience-presets.js 应优先调用 window.CompanionToast 以便自动收起提示");
  assert.match(LAYA_JS, /paintWhenSlotIdle\(currentGeneration,\s*paint\)/, "laya-control-center.js loadAll 完成后必须走 paintWhenSlotIdle 保护活跃槽位编辑");
  assert.match(APP_JS, /ensureRouteAssets\(\['search','shared'\],\{styles:false\}\)/, "openPluginConfig 应加载 shared 包以便解析能力面板");
  assert.match(APP_JS, /resolveCrossPluginPanelTarget\(cleanPlugin\)/, "openPluginConfig 应与 openNativeConfig 对齐动态面板解析");
  assert.equal(appHelperSandbox.parsePluginViewRoute("/plugin-view/ext_panel_demo/%E6%BC%94%E7%A4%BA%E9%A1%B5%E9%9D%A2/")?.page, "演示页面", "parsePluginViewRoute 应去除路径末尾斜杠");

  // 13. Transient bridge_unavailable & non-route 'target not found' MUST NOT permanently latch unsupported / diagUnsupported
  let bridgeDown = true;
  let recoverySlotCalls = 0;
  let recoveryDiagCalls = 0;
  const recoveringBridgeApi = async (method, route) => {
    if (route === "cep/contributions") recoverySlotCalls += 1;
    if (route === "cep/diagnostics") recoveryDiagCalls += 1;
    if (bridgeDown) {
      throw Object.assign(new Error("页面连接尚未就绪，请稍后重试。"), { code: "bridge_unavailable" });
    }
    if (route === "cep/contributions") {
      return {
        status: "ok",
        data: {
          slot: "laya_center",
          contributions: [{
            contribution_id: "ext_recover:laya_center:s1",
            extension_id: "ext_recover",
            slot: "laya_center",
            section_id: "s1",
            title: "桥接恢复后正常读取",
            fields: [{ key: "ok_flag", type: "bool", label: "开关", default: true }],
            values: { ok_flag: true },
          }],
        },
      };
    }
    return {
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "global",
        extensions: [{
          extension_id: "ext_recover",
          display_name: "恢复后可见扩展",
          status: "ready",
          code: "ok",
          message_zh: "已就绪",
        }],
      },
    };
  };
  const slotWhileDown = await renderer.fetchContributions("laya_center", { api: recoveringBridgeApi });
  const diagWhileDown = await renderer.fetchDiagnostics({ api: recoveringBridgeApi });
  assert.equal(slotWhileDown.length, 0);
  assert.equal(diagWhileDown.extensions.length, 0);
  assert.equal(diagWhileDown.fetch_error, undefined, "瞬时 bridge_unavailable 应温和空降级而非报红错误条");
  bridgeDown = false;
  const slotAfterRecover = await renderer.fetchContributions("laya_center", { api: recoveringBridgeApi });
  const diagAfterRecover = await renderer.fetchDiagnostics({ api: recoveringBridgeApi });
  assert.equal(slotAfterRecover.length, 1, "瞬时 bridge_unavailable 绝不能永久锁死 slotCache.unsupported，桥接恢复后非强制调用必须恢复拉取");
  assert.equal(diagAfterRecover.extensions.length, 1, "瞬时 bridge_unavailable 绝不能永久锁死 store.diagUnsupported，桥接恢复后非强制调用必须恢复拉取");
  assert.equal(recoverySlotCalls, 2);
  assert.equal(recoveryDiagCalls, 2);

  // Non-route domain 'target not found' message (no 404/501 status) must NOT latch unsupported either
  let domainErrFirst = true;
  const domainNotFoundApi = async () => {
    if (domainErrFirst) {
      domainErrFirst = false;
      throw Object.assign(new Error("target not found"), { code: "target_not_found" });
    }
    return {
      status: "ok",
      data: {
        slot: "smart_upgrade",
        contributions: [{
          contribution_id: "ext_dom:smart_upgrade:s1",
          extension_id: "ext_dom",
          slot: "smart_upgrade",
          section_id: "s1",
          title: "业务错误不锁死",
          fields: [{ key: "enabled", type: "bool", label: "启用", default: true }],
          values: { enabled: true },
        }],
      },
    };
  };
  await renderer.fetchContributions("smart_upgrade", { api: domainNotFoundApi });
  const recoveredFromDomainErr = await renderer.fetchContributions("smart_upgrade", { api: domainNotFoundApi });
  assert.equal(recoveredFromDomainErr.length, 1, "普通业务错误文案含 'not found' 不得误触发 404 路由永久熔断");

  // 14. Read-only diagnostics timeout uses read wording (never write/rollback copy) & setup-guide routes watchProactive/check-health via renderWhenSlotIdle
  const diagTimeoutRes = await renderer.fetchDiagnostics({
    force: true,
    api: async () => {
      throw Object.assign(new Error("bridge_timeout"), { code: "bridge_timeout" });
    },
  });
  assert.ok(diagTimeoutRes.fetch_error, "只读诊断超时应返回可读错误提示");
  assert.ok(!diagTimeoutRes.fetch_error.includes("保存") && !diagTimeoutRes.fetch_error.includes("恢复原值"),
    `只读诊断超时不得复用写操作回滚文案：${diagTimeoutRes.fetch_error}`);
  assert.match(SETUP_JS, /if \(action === "check-health"\)[\s\S]{0,120}renderWhenSlotIdle/, "setup-guide.js check-health 应经由 renderWhenSlotIdle");

  // 15. unwrapEnvelope forwards cur.error codes and read-vs-write wording accurately
  await assert.rejects(
    () => renderer.patchContribution(
      { extension_id: "ext_ro", slot: "maintenance", section_id: "sec", patch: { flag: true } },
      { api: async () => ({ status: "ok", data: { ok: false, error: "readonly_field" } }) },
    ),
    err => err?.code === "readonly_field" && /只读/.test(err?.message || ""),
    "后端返回 { ok: false, error: 'readonly_field' } 时应透传机器码并映射为只读中文提示",
  );
  const diagEnvelopeTimeout = await renderer.fetchDiagnostics({
    force: true,
    api: async () => ({ status: "ok", data: { ok: false, code: "bridge_timeout" } }),
  });
  assert.ok(diagEnvelopeTimeout.fetch_error, "信封返回 bridge_timeout 时应暴露只读错误提示");
  assert.ok(!diagEnvelopeTimeout.fetch_error.includes("保存") && !diagEnvelopeTimeout.fetch_error.includes("恢复原值"),
    `信封返回的只读诊断超时不得使用写操作回滚文案：${diagEnvelopeTimeout.fetch_error}`);

  // 16. reconcileDiagnosticsWithWindow deduplicates aliased missing capabilities (media.image.generate vs image.generate)
  const dedupAliasDiag = await renderer.fetchDiagnostics({
    force: true,
    target: { bot_id: "b1", target_id: "t1", role_id: "r1" },
    windowGrants: {
      extensions: [{
        extension_id: "ext_img_alias",
        requested: ["image.generate"],
        granted: [],
        needs_review: true,
      }],
    },
    api: async () => ({
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "window",
        extensions: [{
          extension_id: "ext_img_alias",
          display_name: "生图别名去重扩展",
          status: "needs_authorization",
          code: "missing_window_authorization",
          missing_capabilities: ["media.image.generate"],
          message_zh: "当前窗口尚未授予生图权限",
        }],
      },
    }),
  });
  assert.deepEqual(
    [...dedupAliasDiag.extensions[0].missing_capabilities],
    ["image.generate"],
    "服务端返回别名 media.image.generate 且本地快照缺 image.generate 时，必须规范化去重避免出现两个重复生图徽章",
  );

  // 17. Direct AstrBotPluginPage bridge fallback guards hangs with bridge_timeout + unref, and no-target grant sets warn tone
  assert.match(AUTH_JS, /if \(!target\)[\s\S]{0,160}status\.dataset\.tone = 'warn'/, "未选窗口点击一键前往授权应显式设置 status.dataset.tone = 'warn'");
  assert.match(RENDERER_JS, /bridge_timeout[\s\S]{0,80}timer\?\.unref\?\.\(\)/, "直连 AstrBotPluginPage 兜底请求应具备超时熔断与 timer.unref()");

  // 18. Global-scope normalizeDiagnosticsPayload deduplicates media.image.generate -> image.generate;
  //     maintenance-page system-prompts/live-injection route redraws via renderWhenSlotIdle;
  //     setup-guide onChange ignores bubbled slot events before busy guard
  const globalAliasNorm = renderer._normalizeDiagnosticsPayload({
    protocol_version: "2.5",
    scope: "global",
    extensions: [{
      extension_id: "ext_global_alias",
      display_name: "全局别名去重扩展",
      status: "needs_authorization",
      code: "missing_window_authorization",
      missing_capabilities: ["media.image.generate", "image.generate"],
      issues: [{
        status: "needs_authorization",
        code: "missing_window_authorization",
        missing_capabilities: ["media.image.generate", "image.generate"],
      }],
    }],
  });
  assert.deepEqual([...globalAliasNorm.extensions[0].missing_capabilities], ["image.generate"]);
  assert.deepEqual([...globalAliasNorm.extensions[0].issues[0].missing_capabilities], ["image.generate"]);
  const liveInjMatch = MAINT_JS.match(/async function loadLiveInjection\(\)[\s\S]*?\n  \}/);
  const sysPromptsMatch = MAINT_JS.match(/async function loadSystemPrompts\(\)[\s\S]*?\n  \}/);
  assert.ok(liveInjMatch && !/\brender\(\);/.test(liveInjMatch[0]) && liveInjMatch[0].includes("renderWhenSlotIdle("),
    "maintenance-page.js loadLiveInjection 必须经由 renderWhenSlotIdle 守护维护插槽");
  assert.ok(sysPromptsMatch && !/\brender\(\);/.test(sysPromptsMatch[0]) && sysPromptsMatch[0].includes("renderWhenSlotIdle("),
    "maintenance-page.js loadSystemPrompts 必须经由 renderWhenSlotIdle 守护维护插槽");
  assert.match(SETUP_JS, /function onChange\(event\)\s*\{\s*const input = event\.target;\s*if \(input\?\.closest\?\.\("\[data-cep-contrib-slot\]"\)\) return;/,
    "setup-guide.js onChange 必须在 busy 判断前忽略来自动态槽位的冒泡 change 事件");

  // 19. Client MAX_NUMBER_ABS bound parity, fetchDiagnostics stale-response return fallback, & tuning-page renderWhenSlotIdle alignment
  const unboundedNumField = { type: "number", integer: false, min: null, max: null, unit: "" };
  const hugeCheck = renderer._validateFieldValue(unboundedNumField, 1e10);
  assert.equal(hugeCheck.ok, false, "无界数值字段前端校验应与后端 MAX_NUMBER_ABS (1e9) 上限保持一致");
  assert.equal(renderer._validateFieldValue(unboundedNumField, 1e9).ok, true);

  let rejectStaleDiag500;
  let diagFallbackCalls = 0;
  const diagFallbackApi = async () => {
    diagFallbackCalls += 1;
    if (diagFallbackCalls === 1) {
      await new Promise((_, rej) => { rejectStaleDiag500 = rej; });
    }
    return {
      status: "ok",
      data: {
        protocol_version: "2.5",
        scope: "global",
        extensions: [{
          extension_id: "ext_diag_fresher",
          display_name: "最新诊断优先扩展",
          status: "ready",
          code: "ok",
          message_zh: "正常",
        }],
      },
    };
  };
  const staleDiagPromise = renderer.fetchDiagnostics({ api: diagFallbackApi, force: true });
  const newerDiagResult = await renderer.fetchDiagnostics({ api: diagFallbackApi, force: true });
  assert.equal(newerDiagResult.extensions[0].status, "ready");
  rejectStaleDiag500(Object.assign(new Error("late 500"), { status: 500 }));
  const staleDiagResolved = await staleDiagPromise;
  assert.equal(staleDiagResolved.fetch_error, undefined, "被更新请求取代的旧诊断 500 失败应回落返回更新后的缓存快照，而非返回陈旧 fetch_error");
  assert.equal(staleDiagResolved.extensions[0].status, "ready");

  assert.match(TUNING_JS, /function renderWhenSlotIdle\(/, "tuning-page.js 应提供 renderWhenSlotIdle 守护性能调优插槽");
  const tuningLoadMatch = TUNING_JS.match(/async function load\([\s\S]*?\n  \}/);
  const tuningSaveMatch = TUNING_JS.match(/async function save\([\s\S]*?\n  \}/);
  assert.ok(tuningLoadMatch && !/\brender\(\);/.test(tuningLoadMatch[0]) && tuningLoadMatch[0].includes("renderWhenSlotIdle("),
    "tuning-page.js load() 应经由 renderWhenSlotIdle 重绘");
  assert.ok(tuningSaveMatch && !/\brender\(\);/.test(tuningSaveMatch[0]) && tuningSaveMatch[0].includes("renderWhenSlotIdle("),
    "tuning-page.js save() 应经由 renderWhenSlotIdle 重绘");

  // 20. maintenance-page loadLogs/loadUpstreamLogs defer via renderWhenSlotIdle, tuning-page render() clears deferred watcher,
  //     and cep-authorization refreshes diagnostics on failed write sync
  const loadLogsMatch = MAINT_JS.match(/async function loadLogs\(\)[\s\S]*?\n  \}/);
  const loadUpLogsMatch = MAINT_JS.match(/async function loadUpstreamLogs\([\s\S]*?\n  \}/);
  assert.ok(loadLogsMatch && !/\brender\(\);/.test(loadLogsMatch[0]) && loadLogsMatch[0].includes("renderWhenSlotIdle("),
    "maintenance-page.js loadLogs() 必须经由 renderWhenSlotIdle 守护维护插槽");
  assert.ok(loadUpLogsMatch && !/\brender\(\);/.test(loadUpLogsMatch[0]) && loadUpLogsMatch[0].includes("renderWhenSlotIdle("),
    "maintenance-page.js loadUpstreamLogs() 必须经由 renderWhenSlotIdle 守护维护插槽");
  assert.match(TUNING_JS, /function render\(\)\s*\{\s*if \(!root\) return;\s*clearDeferredSlotRender\(\);/,
    "tuning-page.js render() 入口应清理挂起的 deferred slot watcher");
  assert.match(AUTH_JS, /if \(!skipDiagnostics && \(forceDiagnostics \|\| write\)\) refreshDiagnostics\(true\);/,
    "cep-authorization.js 写入授权失败进入 blocked 态时应同步刷新诊断避免旧状态残留");

  // 21. maintenance-page non-silent refresh() uses renderWhenSlotIdle, all slot hosts recursively re-arm *WhenSlotIdle,
  //     and experience-presets dialog change listener ignores bubbled slot events
  const maintRefreshMatch = MAINT_JS.match(/async function refresh\(\{silent = false\} = \{\}\)[\s\S]*?\n  \}/);
  assert.ok(maintRefreshMatch && !/\brender\(\);/.test(maintRefreshMatch[0]) && maintRefreshMatch[0].includes("renderWhenSlotIdle("),
    "maintenance-page.js refresh()（含非静默热缓存返回刷新）必须统一经由 renderWhenSlotIdle 守护维护插槽");
  assert.match(MAINT_JS, /whenSlotIdle\(slotHost,\s*\(\)\s*=>\s*\{[\s\S]{0,160}renderWhenSlotIdle\(ticket,\s*current,\s*onAfterRender\)/,
    "maintenance-page.js renderWhenSlotIdle 应在空闲回调中递归重检，避免同帧二次聚焦被撕毁");
  assert.match(LAYA_JS, /whenSlotIdle\(slotHost,\s*\(\)\s*=>\s*\{[\s\S]{0,160}paintWhenSlotIdle\(ticket,\s*action\)/,
    "laya-control-center.js paintWhenSlotIdle 应在空闲回调中递归重检");
  assert.match(TUNING_JS, /whenSlotIdle\(slotHost,\s*\(\)\s*=>\s*\{[\s\S]{0,160}renderWhenSlotIdle\(ticket,\s*onAfterRender\)/,
    "tuning-page.js renderWhenSlotIdle 应在空闲回调中递归重检");
  assert.match(EXP_JS, /dialog\.addEventListener\("change",\s*event\s*=>\s*\{\s*if \(event\.target\?\.closest\?\.\("\[data-cep-contrib-slot\]"\)\) return;/,
    "experience-presets.js 弹窗 change 监听必须忽略来自 smart_upgrade 动态槽位的冒泡事件");
});
