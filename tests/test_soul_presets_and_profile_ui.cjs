/* 陪伴小屋 UI 测试：三档灵魂预设、角色灵魂画像白盒编辑/锁定、群角色隔离、脏保护、原生弹窗确认与插件相对路径校验。
 * 用 node --test tests/test_soul_presets_and_profile_ui.cjs 运行。
 */
"use strict";

const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const JS_PATH = path.join(PAGE, "soul-panel.js");
const CSS_PATH = path.join(PAGE, "soul-panel.css");
const HTML_PATH = path.join(PAGE, "index.html");
const BUILD_PATH = path.join(PAGE, "page-build.json");
const PRODUCT_PATH = path.join(PAGE, "product-page.js");

function createStubHost() {
  const listeners = new Map();
  let html = "";
  const badges = new Map();
  const previewStrip = {innerHTML: ""};
  const dirtyPill = {hidden: true};
  const metaphorBadge = {textContent: ""};
  const styleBadge = {textContent: ""};
  return {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(val) {
      html = String(val);
      badges.clear();
      dirtyPill.hidden = html.includes("data-soul-dirty-pill hidden");
    },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter(f => f !== fn));
    },
    emit(type, event) {
      for (const fn of listeners.get(type) || []) fn(event);
    },
    querySelector(sel) {
      if (sel === "[data-soul-behavior-preview]") return previewStrip;
      if (sel === "[data-soul-dirty-pill]") return dirtyPill;
      if (sel === "[data-soul-metaphor-badge]") return metaphorBadge;
      if (sel === "[data-soul-style-badge]") return styleBadge;
      const m = sel.match(/^\[data-soul-value-for="([^"]+)"\]$/);
      if (m) {
        if (!badges.has(m[1])) badges.set(m[1], {textContent: ""});
        return badges.get(m[1]);
      }
      return null;
    },
    _badges: badges,
    _previewStrip: () => previewStrip,
    _dirtyPill: dirtyPill,
    _metaphorBadge: metaphorBadge,
    _styleBadge: styleBadge,
  };
}

function loadSoulPage({
  roleObj = {role_id: "role-lin"},
  targetObj = {target_id: "t-priv", scope_kind: "private"},
  targets = [],
  handler,
  confirmResponder = async () => true,
}) {
  const calls = [];
  const confirms = [];
  let summaryRefreshCount = 0;
  const guards = new Map();

  const product = {
    role: () => roleObj,
    target: () => targetObj,
    targets: () => targets,
    refreshSummary: async () => { summaryRefreshCount += 1; },
    relative: raw => {
      const prefix = "/astrbot_plugin_private_companion/";
      if (!raw.startsWith(prefix)) throw new Error("invalid_response");
      return raw.slice(prefix.length);
    },
    whenBridgeReady: async () => true,
    request: async (method, endpoint, body) => {
      calls.push({method, endpoint, body});
      assert.strictEqual(endpoint.startsWith("/"), false,
        `CompanionProduct.request 禁止前导斜杠：收到 "${endpoint}"`);
      assert.strictEqual(endpoint.startsWith("astrbot_plugin_private_companion/"), false,
        `CompanionProduct.request 禁止重复拼接插件目录名：收到 "${endpoint}"`);
      return handler(method, endpoint, body);
    },
  };

  const pageGuards = {
    register(id, title, dirty, actions) {
      guards.set(id, {id, title, dirty, actions});
      return () => {
        if (guards.get(id)?.dirty === dirty) guards.delete(id);
      };
    },
    dirty() {
      const pending = [];
      for (const item of guards.values()) {
        if (item.dirty()) pending.push(item);
      }
      return pending;
    },
  };

  const windowObj = {
    CompanionProduct: product,
    CompanionPageGuards: pageGuards,
    CompanionConfirm: async opts => {
      confirms.push(opts);
      return confirmResponder(opts);
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    globalThis: {crypto: {randomUUID: () => "00000000-0000-4000-8000-000000000001"}},
    console,
    setTimeout,
    clearTimeout,
    Promise,
    Number,
    String,
    Boolean,
    Array,
    Object,
    Math,
    Date,
  });
  vm.runInContext(fs.readFileSync(JS_PATH, "utf8"), ctx);
  return {
    page: ctx.window.CompanionSoulPage,
    calls,
    confirms,
    guards,
    pageGuards,
    getSummaryRefreshCount: () => summaryRefreshCount,
  };
}

const SAMPLE_PRESETS = {
  active_preset: "natural_daily",
  edit_token: "preset-tok-1",
  presets: [
    {
      preset_id: "quiet_light",
      title: "安静轻伴",
      tagline: "省 Token · 温柔留白",
      description: "降低后台轮询与主动打扰。",
      recommended: false,
      highlights: ["每日主动上限 2 次"],
    },
    {
      preset_id: "natural_daily",
      title: "自然日常",
      tagline: "鲜活有度 · 贴近真人节奏",
      description: "均衡陪伴体验。",
      recommended: true,
      highlights: ["早午晚问候 + 深夜失眠轻聊"],
    },
    {
      preset_id: "affectionate_clingy",
      title: "热恋高黏",
      tagline: "满满仪式感 · 黏人互动",
      description: "高频陪伴与全套生活感。",
      recommended: false,
      highlights: ["每日最多 9 条 + 连发短气泡"],
    },
  ],
};

const SAMPLE_PROFILE = {
  edit_token: "profile-tok-1",
  revision: 1,
  profile: {
    owner_key: "inst:role-lin",
    role_id: "role-lin",
    clinginess: 0.72,
    tsundere: 0.35,
    night_owl: 0.65,
    humor_edge: 0.55,
    voice_affinity: 0.45,
    poke_affinity: 0.60,
    worldview_era: "modern",
    allowance_metaphor: "零花钱",
    persona_hash: "abcdef1234567890",
    manual_override_lock: false,
    source: "heuristic",
  },
  style: "expressive",
  behavior_preview: {
    allows_unanswered_afterglow: true,
    afterglow_pre_poke_chance: 0.51,
    delivery_auto_voice_chance: 0.098,
    unanswered_cadence_multiplier: 0.80,
  },
  worldview_eras: [
    {id: "modern", label: "现代日常", default_metaphor: "零花钱"},
    {id: "campus", label: "校园青春", default_metaphor: "饭卡"},
    {id: "ancient", label: "古风江湖", default_metaphor: "银两"},
    {id: "fantasy", label: "奇幻异界", default_metaphor: "金币"},
    {id: "scifi", label: "科幻星际", default_metaphor: "星币"},
  ],
};

test("群专属角色 soul_api=null 时 0 API 请求，绝不静默回退到全局路由", async () => {
  const {page, calls} = loadSoulPage({
    roleObj: {role_id: "role-group-only", soul_api: null},
    targetObj: {target_id: "t-grp", scope_kind: "group"},
    targets: [
      {
        target_id: "t-priv",
        scope_kind: "private",
        roles: [{role_id: "role-a", role_name: "林小满", soul_api: "/astrbot_plugin_private_companion/host/targets/t-priv/roles/r-a/soul"}],
      },
      {
        target_id: "t-grp",
        scope_kind: "group",
        roles: [{role_id: "role-group-only", soul_api: null}],
      },
    ],
    handler: async () => {
      throw new Error("群专属角色禁止发送任何 soul API 请求");
    },
  });

  const presetsHost = createStubHost();
  const profileHost = createStubHost();
  page.mountPresets(presetsHost);
  page.mountProfile(profileHost);
  await new Promise(r => setTimeout(r, 20));

  assert.strictEqual(calls.length, 0, "群专属角色必须发出 0 次 API 请求");
  assert.ok(presetsHost.innerHTML.includes("群聊专属角色"));
  assert.ok(presetsHost.innerHTML.includes("切换到私聊角色"));
  assert.ok(profileHost.innerHTML.includes("群聊专属角色"));
  assert.strictEqual(page._helpers.soulEndpoint("profile"), null);

  page.unmountPresets();
  page.unmountProfile();
});

test("三档预设差异预览 0 英文裸键、标注全局影响、经 CompanionConfirm 确认并刷新摘要", async () => {
  let active = "natural_daily";
  let confirmAnswer = false;
  let appliedEvent = null;

  const {page, calls, confirms, getSummaryRefreshCount} = loadSoulPage({
    confirmResponder: async () => confirmAnswer,
    handler: async (method, endpoint, body) => {
      if (method === "GET" && endpoint === "soul/presets") {
        return {...SAMPLE_PRESETS, active_preset: active};
      }
      if (method === "POST" && endpoint === "soul/presets/preview") {
        return {
          preset_id: body.preset_id,
          title: "热恋高黏",
          edit_token: "preset-tok-preview",
          total_keys: 23,
          changed_count: 3,
          global_changed_count: 2,
          has_global_changes: true,
          changes: [
            {group: "proactive.contact", group_label: "主动与联系", layer: "installation", layer_label: "全局生效（影响全部角色）", affects_all_roles: true, key: "automatic_enabled", label: "自动主动联系", before: false, after: true},
            {group: "proactive.contact", group_label: "主动与联系", layer: "installation", layer_label: "全局生效（影响全部角色）", affects_all_roles: true, key: "max_contacts_24h", label: "24 小时主动上限", before: 5, after: 9},
            {group: "wardrobe", group_label: "衣柜与日常分享", layer: "role", layer_label: "当前角色生效", affects_all_roles: false, key: "enabled", label: "角色衣柜开关", before: false, after: true},
          ],
        };
      }
      if (method === "POST" && endpoint === "soul/presets/apply") {
        assert.strictEqual(body.edit_token, "preset-tok-preview");
        active = body.preset_id;
        return {preset_id: body.preset_id, title: "热恋高黏", changed_count: 3, edit_token: "preset-tok-2"};
      }
      throw new Error(`Unexpected call: ${method} ${endpoint}`);
    },
  });

  const host = createStubHost();
  page.mountPresets(host, {onApplied: info => { appliedEvent = info; }});
  await new Promise(r => setTimeout(r, 15));

  // 点击预览改动
  host.emit("click", {
    target: {closest: sel => sel === "[data-soul-action]"
      ? {dataset: {soulAction: "preview-preset", presetId: "affectionate_clingy"}} : null},
  });
  await new Promise(r => setTimeout(r, 15));
  assert.ok(host.innerHTML.includes("自动主动联系"));
  assert.ok(host.innerHTML.includes("24 小时主动上限"));
  assert.ok(host.innerHTML.includes("全局生效"));
  // 预设差异预览表 0 英文裸键！
  assert.strictEqual(host.innerHTML.includes("automatic_enabled"), false);
  assert.strictEqual(host.innerHTML.includes("max_contacts_24h"), false);
  assert.strictEqual(host.innerHTML.includes("proactive.contact"), false);

  // 点击应用 -> 弹窗取消 -> 0 次 apply POST
  confirmAnswer = false;
  host.emit("click", {
    target: {closest: sel => sel === "[data-soul-action]"
      ? {dataset: {soulAction: "apply-preset", presetId: "affectionate_clingy"}} : null},
  });
  await new Promise(r => setTimeout(r, 20));
  assert.strictEqual(confirms.length, 1);
  assert.ok(confirms[0].message.includes("全局安装级配置"));
  assert.strictEqual(calls.filter(c => c.endpoint === "soul/presets/apply").length, 0);

  // 再次点击应用 -> 弹窗确认 -> 发送 edit_token 并调用 refreshSummary
  confirmAnswer = true;
  host.emit("click", {
    target: {closest: sel => sel === "[data-soul-action]"
      ? {dataset: {soulAction: "apply-preset", presetId: "affectionate_clingy"}} : null},
  });
  await new Promise(r => setTimeout(r, 20));
  const applyCall = calls.find(c => c.endpoint === "soul/presets/apply");
  assert.ok(applyCall);
  assert.strictEqual(applyCall.body.edit_token, "preset-tok-preview");
  assert.ok(applyCall.body.operation_key.startsWith("soul-preset:affectionate_clingy:"));
  assert.strictEqual(appliedEvent?.preset_id, "affectionate_clingy");
  assert.strictEqual(getSummaryRefreshCount(), 1);
  page.unmountPresets();
});

test("灵魂画像滑块实时更新脏徽标、接入 CompanionPageGuards、force-refresh 弹窗确认并刷新摘要", async () => {
  let stored = JSON.parse(JSON.stringify(SAMPLE_PROFILE.profile));
  let tokenSeq = 1;
  let confirmAnswer = false;

  const {page, calls, confirms, pageGuards, getSummaryRefreshCount} = loadSoulPage({
    confirmResponder: async () => confirmAnswer,
    handler: async (method, endpoint, body) => {
      if (method === "GET" && endpoint === "soul/profile") {
        return {...SAMPLE_PROFILE, edit_token: `tok-${tokenSeq}`, profile: {...stored}};
      }
      if (method === "POST" && endpoint === "soul/profile") {
        assert.strictEqual(body.edit_token, `tok-${tokenSeq}`);
        tokenSeq += 1;
        stored = {...stored, ...body, source: "manual"};
        return {...SAMPLE_PROFILE, edit_token: `tok-${tokenSeq}`, profile: {...stored}};
      }
      if (method === "POST" && endpoint === "soul/profile/refresh") {
        assert.strictEqual(body.edit_token, `tok-${tokenSeq}`);
        if (stored.manual_override_lock && !body.force) {
          return {...SAMPLE_PROFILE, edit_token: `tok-${tokenSeq}`, profile: {...stored}, refreshed: false};
        }
        tokenSeq += 1;
        stored = {...stored, manual_override_lock: false, source: "heuristic", clinginess: 0.55};
        return {...SAMPLE_PROFILE, edit_token: `tok-${tokenSeq}`, profile: {...stored}, refreshed: true};
      }
      throw new Error(`Unexpected call: ${method} ${endpoint}`);
    },
  });

  const host = createStubHost();
  page.mountProfile(host);
  await new Promise(r => setTimeout(r, 15));

  assert.strictEqual(page.isDirty(), false);
  assert.strictEqual(pageGuards.dirty().length, 0);
  assert.strictEqual(host._dirtyPill.hidden, true);

  // 拖动滑块：实时显露脏徽标 + 接入 CompanionPageGuards + 更新行为预览条
  host.emit("input", {target: {dataset: {soulSlider: "clinginess"}, value: "92"}});
  assert.strictEqual(page.isDirty(), true);
  assert.strictEqual(host._dirtyPill.hidden, false);
  assert.strictEqual(pageGuards.dirty().length, 1);
  assert.ok(page.changedFields().includes("黏人度"));
  assert.ok(host._previewStrip().innerHTML.includes("×0.80"));

  // 编辑称呼输入框：实时更新头部称呼徽标
  host.emit("input", {target: {dataset: {soulMetaphorInput: ""}, value: "奶茶钱"}});
  assert.strictEqual(host._metaphorBadge.textContent, "零花钱称呼：奶茶钱");

  // 保存并锁定 -> 携带 edit_token + 清除脏态 + 调用 refreshSummary
  host.emit("click", {
    target: {closest: sel => sel === "[data-soul-profile-action]"
      ? {dataset: {soulProfileAction: "save-lock"}} : null},
  });
  await new Promise(r => setTimeout(r, 15));
  assert.strictEqual(page.isDirty(), false);
  assert.strictEqual(pageGuards.dirty().length, 0);
  assert.strictEqual(getSummaryRefreshCount(), 1);

  // 点击「解锁并重新识别」-> 弹窗取消 -> 0 次 refresh POST
  confirmAnswer = false;
  host.emit("click", {
    target: {closest: sel => sel === "[data-soul-profile-action]"
      ? {dataset: {soulProfileAction: "force-refresh"}} : null},
  });
  await new Promise(r => setTimeout(r, 15));
  assert.strictEqual(confirms.length, 1);
  assert.strictEqual(confirms[0].danger, true);
  assert.strictEqual(calls.filter(c => c.endpoint === "soul/profile/refresh").length, 0);

  // 弹窗确认 -> 发送 force=true + edit_token + 刷新摘要
  confirmAnswer = true;
  host.emit("click", {
    target: {closest: sel => sel === "[data-soul-profile-action]"
      ? {dataset: {soulProfileAction: "force-refresh"}} : null},
  });
  await new Promise(r => setTimeout(r, 15));
  const forceCall = calls.find(c => c.endpoint === "soul/profile/refresh" && c.body?.force === true);
  assert.ok(forceCall);
  assert.strictEqual(forceCall.body.edit_token, "tok-2");
  assert.strictEqual(getSummaryRefreshCount(), 2);

  page.unmountProfile();
  assert.strictEqual(pageGuards.dirty().length, 0);
});

test("多角色私聊路由使用插件相对路径（无前导斜杠）", async () => {
  const {page, calls} = loadSoulPage({
    roleObj: {role_id: "role-lin", soul_api: "/astrbot_plugin_private_companion/host/targets/t-1/roles/abc123/soul"},
    targetObj: {target_id: "t-1", scope_kind: "private"},
    targets: [{target_id: "t-1", scope_kind: "private", roles: [{role_id: "role-lin", soul_api: "/astrbot_plugin_private_companion/host/targets/t-1/roles/abc123/soul"}]}],
    handler: async () => SAMPLE_PRESETS,
  });
  const host = createStubHost();
  page.mountPresets(host);
  await new Promise(r => setTimeout(r, 15));
  assert.strictEqual(calls[0].endpoint, "host/targets/t-1/roles/abc123/soul/presets");
  assert.strictEqual(calls[0].endpoint.startsWith("/"), false);
  page.unmountPresets();
});

test("静态守卫：零原生 alert/confirm、零硬编码色值、12 位哈希同步与中文错误码完整", () => {
  const jsSource = fs.readFileSync(JS_PATH, "utf8");
  assert.strictEqual(/\b(?:window\.)?(?:alert|confirm|prompt)\s*\(/.test(jsSource), false,
    "soul-panel.js 禁止调用原生 alert/confirm/prompt");
  assert.strictEqual(/CompanionProduct\.request\s*\(\s*["'][A-Z]+["']\s*,\s*["']\//.test(jsSource), false);
  assert.strictEqual(/requestSoul\s*\(\s*["'][A-Z]+["']\s*,\s*["']\//.test(jsSource), false);
  assert.strictEqual(jsSource.includes("只喊名字开场"), false, "不应包含未接线的只喊名字开场指标");

  const cssSource = fs.readFileSync(CSS_PATH, "utf8");
  const withoutComments = cssSource.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.strictEqual(/#[0-9a-fA-F]{3,8}\b/.test(withoutComments), false);
  assert.strictEqual(/\b(?:rgba?|hsla?)\s*\(/.test(withoutComments), false);
  assert.ok(cssSource.includes("@media (prefers-reduced-motion: reduce)"));

  // 验证 index.html 中 soul-panel.js / app.js / product-page.js 均为 12 位真实 SHA-256 哈希
  const html = fs.readFileSync(HTML_PATH, "utf8");
  const build = JSON.parse(fs.readFileSync(BUILD_PATH, "utf8"));
  for (const name of ["soul-panel.js", "app.js", "product-page.js"]) {
    const expected = build.files[name].slice(0, 12);
    assert.ok(html.includes(`${name}?v=${expected}`), `${name} 缺少 12 位内容哈希 ?v=${expected}`);
  }

  // 验证 product-page.js 注册了全部 soul_* 中文错误码
  const productSource = fs.readFileSync(PRODUCT_PATH, "utf8");
  for (const code of [
    "soul_context_unavailable",
    "soul_scope_unsupported",
    "soul_target_changed",
    "soul_profile_update_invalid",
    "soul_preset_apply_invalid",
  ]) {
    assert.ok(productSource.includes(`${code}:`), `product-page.js 缺少中文错误码 ${code}`);
  }
});

test("前端白盒预览公式与后端 PersonaSoulProfile 1-to-1 对齐", () => {
  const {page} = loadSoulPage({handler: async () => SAMPLE_PROFILE});
  const {computeBehaviorPreview, WORLDVIEW_ERAS, KEY_LABELS} = page._helpers;

  assert.strictEqual(KEY_LABELS.automatic_enabled, "自动主动联系");
  assert.strictEqual(WORLDVIEW_ERAS.find(e => e.id === "fantasy")?.default_metaphor, "金币");

  const warm = computeBehaviorPreview({
    clinginess: 0.50, tsundere: 0.25, humor_edge: 0.45,
    voice_affinity: 0.35, poke_affinity: 0.30,
  });
  assert.strictEqual(warm.style, "warm");
  assert.strictEqual(warm.allowsAfterglow, true);
  assert.strictEqual(warm.prePoke, 0);
  assert.strictEqual(warm.autoVoice, 0);
  assert.strictEqual(warm.cadenceMultiplier, 1.0);

  const reserved = computeBehaviorPreview({
    clinginess: 0.20, tsundere: 0.20, humor_edge: 0.40,
    voice_affinity: 0.20, poke_affinity: 0.80,
  });
  assert.strictEqual(reserved.style, "reserved");
  assert.strictEqual(reserved.allowsAfterglow, false);
  assert.strictEqual(reserved.prePoke, 0);
  assert.strictEqual(reserved.cadenceMultiplier, 1.30);

  const expressive = computeBehaviorPreview({
    clinginess: 0.80, tsundere: 0.60, humor_edge: 0.70,
    voice_affinity: 0.80, poke_affinity: 0.70,
  });
  assert.strictEqual(expressive.style, "expressive");
  assert.strictEqual(expressive.allowsAfterglow, true);
  assert.strictEqual(expressive.prePoke, 0.608);
  assert.strictEqual(expressive.autoVoice, 0.325);
  assert.strictEqual(expressive.cadenceMultiplier, 0.80);
});

test("全局搜索注册覆盖灵魂预设、六维滑块与世界观时代称呼", () => {
  const registered = new Map();
  const windowObj = {
    CompanionSearchRegistry: {
      register(id, provider) {
        registered.set(id, provider);
      },
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    globalThis: {},
    console,
    setTimeout,
    clearTimeout,
    Promise,
    Number,
    String,
    Boolean,
    Array,
    Object,
    Math,
    Date,
  });
  vm.runInContext(fs.readFileSync(JS_PATH, "utf8"), ctx);
  assert.ok(registered.has("module.soulPanel"), "soul-panel.js 必须向 CompanionSearchRegistry 注册 module.soulPanel");
  const entries = registered.get("module.soulPanel")();
  const fields = new Set(entries.map(item => item.field));
  for (const requiredField of [
    "soul_presets",
    "role.soul.profile_enabled",
    "soul_profile.clinginess",
    "soul_profile.tsundere",
    "soul_profile.night_owl",
    "soul_profile.humor_edge",
    "soul_profile.voice_affinity",
    "soul_profile.poke_affinity",
    "soul_profile.worldview_era",
  ]) {
    assert.ok(fields.has(requiredField), `缺少全局搜索条目：${requiredField}`);
  }
  const presetEntry = entries.find(item => item.field === "soul_presets");
  assert.strictEqual(presetEntry.location.root, "#soulPresetsWorkspace");
  const clingyEntry = entries.find(item => item.field === "soul_profile.clinginess");
  assert.strictEqual(clingyEntry.location.root, "#soulProfileWorkspace");
  assert.strictEqual(clingyEntry.location.selector, '[data-soul-slider="clinginess"]');
});

test("灵魂画像行为联动总开关默认关闭（role.soul.profile_enabled = false），显式勾选才提交开启并复用稳定 operation_key", async () => {
  let failOnce = true;
  const {page, calls} = loadSoulPage({
    handler: async (method, endpoint, body) => {
      if (method === "GET" && endpoint === "soul/profile") {
        return {
          ...SAMPLE_PROFILE,
          profile_enabled: false,
          profile_enabled_field: "role.soul.profile_enabled",
        };
      }
      if (method === "POST" && endpoint === "soul/profile") {
        if (failOnce) {
          failOnce = false;
          throw new Error("transient network error");
        }
        return {
          ...SAMPLE_PROFILE,
          profile_enabled: Boolean(body.profile_enabled),
          edit_token: "tok-profile-optin-2",
        };
      }
      return SAMPLE_PROFILE;
    },
  });
  const host = createStubHost();
  page.mountProfile(host);
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));

  assert.ok(host.innerHTML.includes("data-soul-profile-enabled"), "必须渲染行为联动总开关");
  assert.ok(host.innerHTML.includes("默认关闭 · 仅预览"), "默认关闭时必须展示显式状态徽标");
  assert.ok(!host.innerHTML.includes("data-soul-profile-enabled checked"), "总开关默认不可勾选");
  assert.strictEqual(page.isDirty(), false);

  host.emit("change", {target: {dataset: {soulProfileEnabled: ""}, checked: true}});
  assert.strictEqual(page.isDirty(), true);
  assert.ok(host.innerHTML.includes("联动已开启"));

  // First save fails transiently; retry MUST reuse the exact same operation_key!
  host.emit("click", {target: {closest: sel => (sel === "[data-soul-profile-action]" ? {dataset: {soulProfileAction: "save"}} : null)}});
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  host.emit("click", {target: {closest: sel => (sel === "[data-soul-profile-action]" ? {dataset: {soulProfileAction: "save"}} : null)}});
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));

  const postCalls = calls.filter(c => c.method === "POST" && c.endpoint === "soul/profile");
  assert.strictEqual(postCalls.length, 2);
  assert.strictEqual(postCalls[0].body.profile_enabled, true);
  assert.strictEqual(postCalls[1].body.profile_enabled, true);
  assert.ok(postCalls[0].body.operation_key, "POST /soul/profile 必须携带稳定 operation_key");
  assert.strictEqual(postCalls[0].body.operation_key, postCalls[1].body.operation_key, "同草稿重试必须复用相同 operation_key");
  page.unmountProfile();
});
