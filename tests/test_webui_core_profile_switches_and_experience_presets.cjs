"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const COTTAGE = path.join(ROOT, "pages", "陪伴小屋");
const LIFE_DIR = path.join(ROOT, "pages", "日记与生活");
const IDENTITY_DIR = path.join(ROOT, "pages", "关系与权限");

const readCottage = name => fs.readFileSync(path.join(COTTAGE, name), "utf8");

test("#1241: state-maintenance.js 展示开关包含 QQ 在线状态与展示优先策略，并支持状态体感投影", () => {
  const ctx = { window: {}, structuredClone, Intl, TextEncoder, Object, Array, Number, String, Set, Map, JSON };
  vm.runInNewContext(readCottage("state-maintenance.js"), ctx, { filename: "state-maintenance.js" });
  const sm = ctx.window.CompanionStateMaintenance;
  const esc = v => String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  // 窗口已选定：全部 5 项控件
  const winHtml = sm.form({
    kind: "settings",
    values: {
      typing_enabled: true,
      presence_enabled: true,
      online_status_enabled: false,
      presence_priority: "custom_first",
      typing_refresh_seconds: 5,
    },
  }, esc);
  assert.match(winHtml, /data-state-field="typing_enabled"/);
  assert.match(winHtml, /data-state-field="presence_enabled"/);
  assert.match(winHtml, /data-state-field="online_status_enabled"/);
  assert.match(winHtml, /启用 QQ 在线状态/);
  assert.match(winHtml, /data-state-field="presence_priority"/);
  assert.match(winHtml, /展示优先策略/);
  assert.match(winHtml, /value="custom_first"[^>]*selected/);
  assert.match(winHtml, /value="online_first"/);
  assert.match(winHtml, /data-state-field="typing_refresh_seconds"/);

  // 角色级（未选私聊窗口）：仍渲染 QQ 在线状态与优先策略，隐藏 typing_*
  const roleHtml = sm.form({
    kind: "settings",
    values: {
      presence_enabled: true,
      online_status_enabled: true,
      presence_priority: "online_first",
    },
  }, esc);
  assert.doesNotMatch(roleHtml, /data-state-field="typing_enabled"/);
  assert.match(roleHtml, /data-state-field="online_status_enabled"[^>]*checked/);
  assert.match(roleHtml, /value="online_first"[^>]*selected/);

  // 状态体感投影控件与统一时区减法
  const homeHtml = sm.form({
    kind: "home",
    values: {
      enabled: true,
      maintenance_grant_scope: "role",
      background_gate_engine: "auto_jev",
      maintenance_minutes: 30,
      reply_state_injection_mode: "full",
      proactive_state_injection_mode: "full",
      state_projection_style: "embodied_prose",
      maintenance_dialogue_lookback_days: 3,
      maintenance_dialogue_limit: 16,
      maintenance_dialogue_max_chars: 4000,
    },
  }, esc);
  assert.match(homeHtml, /data-state-field="state_projection_style"/);
  assert.match(homeHtml, /第一人称体感短语/);

  const dtHtml = sm.form({ kind: "datetime", values: { planning_timezone: "Asia/Tokyo" } }, esc);
  assert.match(dtHtml, /id="state-timezone-presets"/);
  assert.match(dtHtml, /角色统一时区/);

  const planHtml = sm.form({
    kind: "planning",
    values: {
      calendar_enabled: true,
      schedule_simulation_mode: "orchestrated",
      planning_enabled: true,
      planning_density: "balanced",
      planning_outfit_prompt_enabled: false,
      planning_timezone: "Asia/Shanghai",
      planning_horizon_days: 7,
      planning_refine_minutes: 30,
      planning_max_items: 6,
      planning_annual_calendars: "",
      planning_weekly_schedule: "",
      planning_prompt: "",
    },
  }, esc);
  assert.doesNotMatch(planHtml, /data-state-field="planning_timezone"/, "编排范围不再重复渲染时区输入框");
  assert.match(planHtml, /日程时区统一跟随「角色当地时间/);
  assert.match(planHtml, /均衡日常（4–6 项）· 推荐/);
});

test("5b/5c 与时区合并：reply-page / config-editor / contact-page / _conf_schema 契约完整", () => {
  const replySrc = readCottage("reply-page.js");
  assert.match(replySrc, /reply_length_preference:\s*"回复篇幅倾向"/);
  assert.match(replySrc, /concise:\s*"简短聊天感"/);
  assert.match(replySrc, /smart_natural:\s*"智能自然 · 情景防抖（推荐）"/);
  assert.match(replySrc, /group_air_guard_mode:\s*"空气护栏约束方式"/);
  assert.match(replySrc, /hard_debt:\s*"硬节奏防话痨（推荐）"/);
  assert.match(replySrc, /reply_quote_policy:\s*"消息引用触发策略"/);
  assert.match(replySrc, /smart_gap:\s*"智能距离引用（推荐）"/);
  assert.match(replySrc, /strip_action_brackets_enabled:\s*"自动清理动作戏括号"/);
  assert.match(replySrc, /attention_drift_level:\s*"话题联想活泼度"/);
  assert.match(replySrc, /reply_quote_policy:\s*\{reply_quote_enabled:\s*true\}/);
  assert.match(replySrc, /超过上限会自动合并气泡，不会删减字数/);
  assert.match(replySrc, /data-experience-preset-bar/);

  const schema = JSON.parse(fs.readFileSync(path.join(ROOT, "_conf_schema.json"), "utf8"));
  assert.match(schema.segmentation.items.max_segments.hint, /不会删减字数/);
  assert.match(schema.segmentation.items.max_segments.hint, /回复篇幅倾向/);

  const configEditorSrc = readCottage("config-editor.js");
  assert.match(configEditorSrc, /chat_image_enabled:"对话生图总开关"/);
  assert.match(configEditorSrc, /对话热路径直接零开销跳过/);
  assert.match(configEditorSrc, /timezone_mode:\s*"角色时区模式"/);
  assert.match(configEditorSrc, /rest_sleep_action:\s*"睡着后收到消息怎么处理"/);
  assert.match(configEditorSrc, /rest_sleep_action:\s*\{enable_rest_reply_simulation:\s*true\}/);

  const contactSrc = readCottage("contact-page.js");
  assert.match(contactSrc, /data-contact-tz-override/);
  assert.match(contactSrc, /时区默认跟随角色统一设置/);
});

test("#1279: 日记与生活书籍导入弹窗支持宿主顶层居中模态与独立视口居中，且时区统一收敛", async () => {
  const html = fs.readFileSync(path.join(LIFE_DIR, "workspace.html"), "utf8");
  const css = fs.readFileSync(path.join(LIFE_DIR, "style.css"), "utf8");
  const appSrc = fs.readFileSync(path.join(LIFE_DIR, "app.js"), "utf8");
  const bridgeSrc = readCottage("embedded-bridge.js");
  const productSrc = readCottage("product-page.js");

  assert.match(html, /<select id="timezone_mode">/);
  assert.match(html, /<datalist id="life-timezone-presets">/);
  assert.match(html, /id="sleep-timezone-override"/);
  assert.match(html, /<dialog id="editor" class="life-modal"[^>]*aria-modal="true"/);

  assert.match(css, /dialog\s*\{[\s\S]*position:\s*fixed;[\s\S]*inset:\s*0;[\s\S]*margin:\s*auto;/);
  assert.match(css, /dialog::backdrop\s*\{[\s\S]*backdrop-filter:\s*blur\(4px\)/);
  assert.match(bridgeSrc, /openFormDialog:\s*request\s*=>\s*hostFormDialog\(request\)/);
  assert.match(productSrc, /message\.kind\s*===\s*"modal-form"/);
  assert.match(productSrc, /openWorkspaceFormModal/);

  // 模拟嵌入态点击 #add-text：走宿主顶层模态并回传 title + text 发起 add_text 命令
  class MockEl {
    constructor() {
      this.listeners = new Map();
      this.children = [];
      this.dataset = {};
      this.value = "";
      this.textContent = "";
      this.hidden = false;
      this.disabled = false;
      this.checked = false;
      this.open = false;
    }
    addEventListener(name, cb) { this.listeners.set(name, cb); }
    replaceChildren(...items) { this.children = items; }
    append(...items) { this.children.push(...items); }
    querySelectorAll() { return []; }
    setAttribute() {}
    showModal() { this.open = true; }
    close() { this.open = false; }
    click() { return this.listeners.get("click")?.({ preventDefault() {} }); }
  }
  const ids = new Set([...appSrc.matchAll(/\$\("([^"]+)"\)/g)].map(m => m[1]));
  const els = new Map([...ids].map(id => [id, new MockEl()]));
  const modalSpecs = [];
  const posts = [];
  const status = {
    role_id: "role-1",
    host_state: "running",
    config: {
      enabled: true, diary_enabled: true, sleep_enabled: true, reading_enabled: true,
      reading_share_in_group: false, derive_enabled: true, timezone_mode: "follow_user",
      timezone: "Asia/Shanghai", diary_time: "23:50", sleep_time: "00:30",
      sleep_timezone: "Asia/Shanghai", sleep_variation_minutes: 20,
      sleep_window_minutes: 120, sleep_minutes: 480,
    },
    journals: [], activities: [], receipts: [], running: [],
    next_diary_at: null, next_sleep_at: null, next_date: null, next_activity: null,
    view_token: "vt-1", edit_token: "et-1", sleep_schedule: { timezone_mode: "follow_user" },
  };
  const bridge = {
    ready: async () => bridge,
    getContext: () => ({ display: { role_name: "和纱" }, modalForm: true }),
    apiGet: async () => status,
    apiPost: async (route, body) => { posts.push({ route, body }); return status; },
    openFormDialog: async spec => {
      modalSpecs.push(spec);
      return { submitted: true, values: { title: "冬日钢琴随笔", text: "第一章 窗外落雪了。" } };
    },
  };
  vm.runInNewContext(appSrc, {
    window: { crypto: { randomUUID: () => "op-life-1" }, AstrBotPluginPage: bridge },
    document: {
      hidden: false,
      getElementById: id => els.get(id) || new MockEl(),
      createElement: () => new MockEl(),
      querySelectorAll: () => [],
      addEventListener() {},
    },
    Option: class extends MockEl {
      constructor(l, v) { super(); this.textContent = l; this.value = v; }
    },
    setTimeout: () => 0,
    clearTimeout: () => {},
  }, { filename: "pages/日记与生活/app.js" });
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));

  await els.get("add-text").click();
  await new Promise(r => setImmediate(r));

  assert.equal(modalSpecs.length, 1);
  assert.equal(modalSpecs[0].action, "add_text");
  assert.equal(modalSpecs[0].title, "添加阅读原文");
  assert.equal(els.get("editor").open, false, "嵌入态走宿主顶层弹窗，不再撑开内联 dialog");
  assert.equal(posts.length, 1);
  assert.equal(posts[0].body.action, "add_text");
  assert.equal(posts[0].body.title, "冬日钢琴随笔");
  assert.equal(posts[0].body.text, "第一章 窗外落雪了。");
});

test("顶层「经典原味 ↔ 灵动升级」一键预设：POST /state/command 契约、父开关 reply_quote_enabled 联动、纯中文差异零裸英文键与一键撤销保护", async () => {
  const tokens = {
    reply: "tok-reply-1",
    life: "tok-life-1",
    state: "tok-state-1",
  };
  const live = {
    reply: {
      group_debounce_preset: "standard",
      group_air_guard_mode: "prompt_hint",
      reply_quote_enabled: false,
      reply_quote_policy: "classic",
      strip_action_brackets_enabled: false,
      reply_length_preference: "balanced",
      attention_drift_level: "off",
    },
    life: { enable_rest_reply_simulation: true, rest_sleep_action: "defer_15m" },
    state: { enabled: true, planning_density: "sparse", state_projection_style: "structured" },
  };
  const writes = [];
  let opSeq = 0;

  const sandbox = {
    window: {
      CompanionProduct: {
        role: () => ({
          role_id: "r1",
          reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply",
          config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config",
          state_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/state",
        }),
        target: () => ({ target_id: "t1", scope_kind: "private" }),
        scopeKey: () => "t1:r1",
        relative: p => p.replace(/^\/astrbot_plugin_private_companion\//, ""),
        request: async (method, route, body) => {
          if (method === "GET" && route.endsWith("/reply")) {
            return {
              settings: { ...live.reply },
              fields: Object.fromEntries(Object.keys(live.reply).map(k => [k, { kind: "text" }])),
              edit_token: tokens.reply,
            };
          }
          if (method === "GET" && route.endsWith("/config")) {
            return {
              sections: {
                life: {
                  settings: { ...live.life },
                  fields: { enable_rest_reply_simulation: { kind: "bool" }, rest_sleep_action: { kind: "text" } },
                  edit_token: tokens.life,
                },
              },
            };
          }
          if (method === "GET" && route.endsWith("/state")) {
            return { settings: { ...live.state }, role_edit_token: tokens.state };
          }
          if (method === "POST" && route.endsWith("/reply/configure")) {
            assert.equal(body.edit_token, tokens.reply);
            writes.push({ group: "reply", route, body });
            Object.assign(live.reply, body.changes);
            tokens.reply = `tok-reply-${writes.length + 1}`;
            return { status: { edit_token: tokens.reply, settings: { ...live.reply } } };
          }
          if (method === "POST" && route.endsWith("/config/configure")) {
            assert.equal(body.section, "life");
            assert.equal(body.edit_token, tokens.life);
            writes.push({ group: "life", route, body });
            Object.assign(live.life, body.changes);
            tokens.life = `tok-life-${writes.length + 1}`;
            return { status: { sections: { life: { edit_token: tokens.life, settings: { ...live.life } } } } };
          }
          if (method === "POST" && route.endsWith("/state")) {
            throw new Error("405 Method Not Allowed: /state only accepts GET, must POST /state/command");
          }
          if (method === "POST" && route.endsWith("/state/command")) {
            assert.equal(body.action, "configure_role");
            assert.equal(body.role_edit_token, tokens.state);
            writes.push({ group: "state", route, body });
            Object.assign(live.state, body.changes);
            tokens.state = `tok-state-${writes.length + 1}`;
            return { status: { role_edit_token: tokens.state, settings: { ...live.state } } };
          }
          throw new Error("unexpected route: " + method + " " + route);
        },
      },
    },
    crypto: { randomUUID: () => `uuid-${++opSeq}` },
    Promise, Set, Map, Array, Object, String, Number, RegExp, Math, Date, JSON,
  };
  vm.runInNewContext(readCottage("experience-presets.js"), sandbox, { filename: "experience-presets.js" });
  vm.runInNewContext(readCottage("quickstart-wizard.js"), sandbox, { filename: "quickstart-wizard.js" });
  const exp = sandbox.window.CompanionExperiencePresets;
  const qs = sandbox.window.CompanionQuickstartWizard;

  assert.equal(exp.EXPERIENCE_PRESETS.length, 2);
  assert.equal(qs.EXPERIENCE_PRESETS.length, 2, "quickstart-wizard 保持向后兼容只读代理");
  const classic = exp.EXPERIENCE_PRESETS.find(p => p.id === "classic_original");
  const natural = exp.EXPERIENCE_PRESETS.find(p => p.id === "natural_upgraded");
  assert.ok(classic && natural);

  // 验证纯中文 Diff 计算与 0 裸英文键，以及自动联动父开关 reply_quote_enabled: true
  const liveSnap = {
    routes: { reply: "targets/t1/roles/r1/reply", config: "targets/t1/roles/r1/config", state: "targets/t1/roles/r1/state", scopeKind: "private" },
    groups: {
      "conversation.presentation": { available: true, settings: { ...live.reply }, fields: Object.fromEntries(Object.keys(live.reply).map(k => [k, {}])), token: tokens.reply },
      life: { available: true, settings: { ...live.life }, fields: { rest_sleep_action: {} }, token: tokens.life },
      "role.state": { available: true, settings: { ...live.state }, fields: null, token: tokens.state },
    },
  };
  assert.equal(exp.detectActiveExperiencePreset(liveSnap).id, "classic_original");
  const diff = exp.computeExperienceDiff(natural, liveSnap);
  assert.equal(diff.totalChanges, 9, "自然适中篇幅未变，含父开关 reply_quote_enabled 共 9 项进入变更清单");
  assert.equal(diff.includesTrueSleep, true);
  for (const g of diff.groups) {
    assert.match(g.groupLabel, /[\u4e00-\u9fff]/);
    for (const row of g.rows) {
      assert.doesNotMatch(row.label, /[a-z_]{4,}/, `标签不应暴露英文键: ${row.label}`);
      assert.doesNotMatch(row.before, /[a-z_]{4,}/, `旧值不应暴露英文键: ${row.before}`);
      assert.doesNotMatch(row.after, /[a-z_]{4,}/, `新值不应暴露英文键: ${row.after}`);
    }
  }

  // 应用「灵动升级」：3 组逐组带 token 写入，state 严格命中 POST .../state/command，且同步开启 reply_quote_enabled: true
  const res = await exp.applyExperiencePreset("natural_upgraded");
  assert.equal(res.ok, true);
  assert.equal(res.appliedCount, 9);
  assert.equal(writes.length, 3);
  const stateWrite = writes.find(w => w.group === "state");
  assert.ok(stateWrite && stateWrite.route.endsWith("/state/command"), "role.state 必须 POST 到 .../state/command");
  assert.equal(live.reply.group_debounce_preset, "smart_natural");
  assert.equal(live.reply.group_air_guard_mode, "hard_debt");
  assert.equal(live.reply.reply_quote_enabled, true, "灵动升级必须同步开启父开关 reply_quote_enabled");
  assert.equal(live.reply.reply_quote_policy, "smart_gap");
  assert.equal(live.reply.strip_action_brackets_enabled, true);
  assert.equal(live.reply.attention_drift_level, "subtle");
  assert.equal(live.life.rest_sleep_action, "hold_until_wake");
  assert.equal(live.state.planning_density, "balanced");
  assert.equal(live.state.state_projection_style, "embodied_prose");

  // 群聊视图下 state_api 为空时，Diff 给出明确纯中文提示而不是静默丢弃
  const groupDiff = exp.computeExperienceDiff(natural, {
    routes: { reply: "targets/g1/roles/r1/reply", config: "targets/g1/roles/r1/config", state: "", scopeKind: "group" },
    groups: {
      "conversation.presentation": { available: true, settings: { ...live.reply, group_debounce_preset: "standard" }, fields: null, token: "tok-g" },
      life: { available: false, settings: {}, fields: null, token: "" },
      "role.state": { available: false, settings: {}, fields: null, token: "" },
    },
  });
  assert.equal(groupDiff.groupStateSkipped, true);
  assert.ok(groupDiff.hints.some(h => h.includes("群聊窗口") && h.includes("私聊窗口")));

  // 模拟外部修改了 life 组（edit_token 变化）：一键撤销应保护跳过 life，精准恢复 reply（含 reply_quote_enabled: false）与 state（走 /state/command）
  tokens.life = "tok-life-external-edit";
  live.life.rest_sleep_action = "defer_15m";
  const undoRes = await exp.undoLastExperiencePreset();
  assert.equal(undoRes.ok, true);
  assert.equal(undoRes.restoredGroups.length, 2);
  assert.equal(undoRes.skippedGroups.length, 1);
  assert.match(undoRes.skippedGroups[0], /期间已被单独修改，已保护跳过/);
  assert.equal(live.reply.group_debounce_preset, "standard");
  assert.equal(live.reply.reply_quote_enabled, false);
  assert.equal(live.reply.reply_quote_policy, "classic");
  assert.equal(live.state.planning_density, "sparse");
  assert.equal(live.state.state_projection_style, "structured");
  assert.equal(exp.getLastExperienceUndo(), null);
});

test("全局搜索可发现性：搜「灵动」秒排第 1，快捷操作可直达对比窗，且 13 项萌新大白话全命中", () => {
  const windowObj = {
    document: {
      hidden: false,
      head: { appendChild() {} },
      body: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} }, appendChild() {} },
      documentElement: { dataset: {} },
      addEventListener() {},
      removeEventListener() {},
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: () => null,
      createElement: () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {} }, setAttribute() {}, appendChild() {} }),
    },
    location: { hash: "", pathname: "/", search: "" },
    history: { replaceState() {}, pushState() {} },
    addEventListener() {},
    removeEventListener() {},
    scrollTo() {},
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionWorkbench: {
      escapeHTML: s => String(s ?? ""),
    },
    CompanionProduct: {
      scopeKey: () => "test",
      selection: () => ({ target_id: "t1", role_id: "r1", bot_id: "b1" }),
      role: () => ({ role_id: "r1", reply_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/reply" }),
      target: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
      roleTarget: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1" }),
      targets: () => [],
      appearance: () => ({ theme: "courtyard" }),
      followLight: () => false,
      setAppearance: (_, v) => v,
      request: async () => ({}),
    },
  };
  windowObj.window = windowObj;
  const ctx = vm.createContext({
    window: windowObj,
    globalThis: windowObj,
    document: windowObj.document,
    location: windowObj.location,
    history: windowObj.history,
    console, structuredClone, setTimeout, clearTimeout,
    requestAnimationFrame: cb => cb(),
    matchMedia: windowObj.matchMedia,
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    MutationObserver: class { observe() {} disconnect() {} },
    WeakMap, WeakSet, URLSearchParams, RegExp, Intl, Math, Date, JSON, Object, Array, Map, Set, Number, String, Boolean, Promise,
  });
  for (const file of [
    "shell.js", "page-guards.js", "search-engine.js", "experience-presets.js",
    "config-editor.js", "reply-page.js", "state-maintenance.js", "perception-native-page.js",
  ]) {
    vm.runInContext(readCottage(file), ctx, { filename: file });
  }
  const appSrc = readCottage("app.js");
  vm.runInContext(appSrc.slice(0, appSrc.indexOf("document.addEventListener('click'")), ctx, { filename: "app.js" });

  const lingdongHits = vm.runInContext('rankedSearchResults("灵动")', ctx);
  assert.ok(lingdongHits.length > 0, "搜「灵动」必须命中结果");
  assert.equal(lingdongHits[0].kind, "setting");
  assert.equal(lingdongHits[0].entry.field, "experience_preset_natural_upgraded", "搜「灵动」必须稳居第 1 条");

  const lingdongActions = vm.runInContext('rankedSearchActions("灵动")', ctx);
  assert.ok(lingdongActions.some(a => a.action.id === "open_experience_preset_upgraded"), "快捷操作必须命中一键切换灵动升级");

  const classicHits = vm.runInContext('rankedSearchResults("经典原味")', ctx);
  assert.equal(classicHits[0]?.entry?.field, "experience_preset_classic_original", "搜「经典原味」必须稳居第 1 条");

  for (const [q, expectedField] of [
    ["ldsj", "experience_preset_natural_upgraded"],
    ["jdyw", "experience_preset_classic_original"],
    ["书籍导入", "life_reading_import"],
    ["核心用户资料", "core_user_relationship_profile_edit"],
    ["真睡眠", "rest_sleep_action"],
    ["情景防抖", "group_debounce_preset"],
    ["读空气", "group_air_guard_mode"],
    ["智能引用", "reply_quote_policy"],
    ["去括号", "strip_action_brackets_enabled"],
    ["回复篇幅", "reply_length_preference"],
    ["话题联想", "attention_drift_level"],
    ["关闭画图", "chat_image_enabled"],
    ["每日日程密度", "planning_density"],
    ["表达复核", "style_review_enabled"],
    ["状态融入", "state_projection_style"],
  ]) {
    const hits = vm.runInContext(`rankedSearchResults(${JSON.stringify(q)})`, ctx).slice(0, 3);
    assert.ok(
      hits.some(h => h.kind === "setting" && h.entry.field === expectedField),
      `搜「${q}」Top 3 应命中 ${expectedField}，实际：${JSON.stringify(hits.map(h => h.entry?.field || h.data?.[0]))}`,
    );
  }
});

test("老用户「开始使用」首屏双卡 + 「外观与设置」「决策」顶部轻条 + EXPERIENCE_FIELD_TIERS 接线验证", async () => {
  const windowObj = {
    document: {
      hidden: false,
      addEventListener() {},
      removeEventListener() {},
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: () => null,
    },
    addEventListener() {},
    removeEventListener() {},
    matchMedia: () => ({ matches: false }),
    CompanionConfigTiers: {
      FIELD_TIERS: {
        "conversation.presentation": { reply_length_preference: "advanced" },
        "image.output": { chat_image_enabled: "advanced" },
      },
      classifyField: ({ group, field }) => (group === "role.state" && field === "planning_timezone" ? "expert" : "advanced"),
    },
    CompanionProduct: {
      scopeKey: () => "ready-user",
      role: () => ({ role_id: "r1", reply_api: "", config_api: "", state_api: "" }),
      target: () => ({ target_id: "t1", scope_kind: "private" }),
      targets: () => [],
      appearance: () => ({ theme: "courtyard", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      followLight: () => false,
      viewMode: () => "full",
      request: async (_m, route) => {
        if (String(route).includes("/status")) {
          return {
            ready: true,
            prepared: true,
            host: { accepting: true },
            binding: { confirmed: true },
            model: { provider_id: "p1" },
          };
        }
        return {};
      },
    },
  };
  windowObj.window = windowObj;
  const ctx = vm.createContext({
    window: windowObj,
    globalThis: windowObj,
    document: windowObj.document,
    console, setTimeout: () => 0, clearTimeout: () => {},
    Promise, Set, Map, Array, Object, String, Number, RegExp, Math, Date, JSON,
  });
  vm.runInContext(readCottage("experience-presets.js"), ctx, { filename: "experience-presets.js" });
  vm.runInContext(readCottage("setup-guide.js"), ctx, { filename: "setup-guide.js" });
  vm.runInContext(readCottage("appearance-page.js"), ctx, { filename: "appearance-page.js" });
  vm.runInContext(readCottage("decision-page.js"), ctx, { filename: "decision-page.js" });

  // 1. P1 校验：EXPERIENCE_FIELD_TIERS 真正接入 CompanionConfigTiers，新手核心层不再隐藏这 5 项
  const tiers = windowObj.CompanionConfigTiers;
  assert.equal(tiers.classifyField({ group: "conversation.presentation", field: "reply_length_preference" }), "core");
  assert.equal(tiers.classifyField({ group: "image.output", field: "chat_image_enabled" }), "core");
  assert.equal(tiers.classifyField({ group: "conversation.image_output", field: "chat_image_enabled" }), "core");
  assert.equal(tiers.classifyField({ group: "life", field: "timezone_mode" }), "core");
  assert.equal(tiers.classifyField({ group: "life", field: "timezone" }), "core");
  assert.equal(tiers.classifyField({ group: "role.state", field: "planning_timezone" }), "core");

  // 2. 老用户进入「开始使用」总览页（state.ready === true），首屏直接渲染双卡切换区
  const setupHost = { innerHTML: "", addEventListener() {}, removeEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };
  windowObj.CompanionSetup.mount(setupHost);
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  assert.match(setupHost.innerHTML, /id="experiencePresetsHero"/, "老用户开始使用首屏必须置顶渲染体验模式双卡区");
  assert.match(setupHost.innerHTML, /data-experience-preset="classic_original"/);
  assert.match(setupHost.innerHTML, /data-experience-preset="natural_upgraded"/);
  assert.match(setupHost.innerHTML, /🌿 经典原味 ↔ ✨ 灵动升级/);

  // 3. 「外观与设置」顶部渲染紧凑体验模式条
  const apHost = { innerHTML: "", addEventListener() {}, removeEventListener() {}, querySelector: () => null, querySelectorAll: () => [] };
  windowObj.CompanionAppearancePage.mount(apHost);
  assert.match(apHost.innerHTML, /data-experience-presets-host="compact"/);
  assert.match(apHost.innerHTML, /data-exp-surface="appearance"/);

  // 4. 「决策」总览顶部渲染紧凑体验模式条，且正确识别 smart_natural 情景防抖
  const decPanels = new Map();
  const decHost = {
    innerHTML: "",
    dataset: {},
    addEventListener() {},
    removeEventListener() {},
    querySelector: sel => {
      const m = sel.match(/\[data-decision-panel="([^"]+)"\]/);
      if (m) {
        if (!decPanels.has(m[1])) decPanels.set(m[1], { innerHTML: "", dataset: { decisionPanel: m[1] } });
        return decPanels.get(m[1]);
      }
      return null;
    },
    querySelectorAll: () => [],
  };
  windowObj.CompanionDecisionPage.mount(decHost, { scopeKind: "private" });
  windowObj.CompanionDecisionPage.updateReplyStatus({ settings: { group_debounce_enabled: true, group_debounce_preset: "smart_natural" } });
  const overviewHtml = decPanels.get("overview")?.innerHTML || "";
  assert.match(overviewHtml, /data-experience-presets-host="compact"/);
  assert.match(overviewHtml, /data-exp-surface="decision"/);
  assert.match(overviewHtml, /智能自然·情景防抖/, "决策总览必须正确识别 smart_natural 档位");

  windowObj.CompanionSetup.unmount();
  windowObj.CompanionAppearancePage.unmount();
  windowObj.CompanionDecisionPage.unmount();
});

test("文案一致性与美学红线门禁：cache_sharing_proactive 清除过时「默认关闭」、CSS 0 硬编码 hex / 0 transition:all / 0 圆角 border-left 切角", () => {
  const configEditorSrc = readCottage("config-editor.js");
  const contactPageSrc = readCottage("contact-page.js");
  assert.doesNotMatch(configEditorSrc, /主动消息复用前台纯净角色前缀（默认关闭）/);
  assert.doesNotMatch(configEditorSrc, /缓存共享默认关闭/);
  assert.doesNotMatch(configEditorSrc, /cache_sharing_proactive:\s*"默认关闭/);
  assert.doesNotMatch(contactPageSrc, /主动消息复用前台纯净角色前缀（默认关闭）/);

  const cssFiles = [
    path.join(COTTAGE, "experience-presets.css"),
    path.join(COTTAGE, "quickstart-wizard.css"),
    path.join(COTTAGE, "product-page.css"),
    path.join(COTTAGE, "contact-page.css"),
    path.join(COTTAGE, "text-page.css"),
    path.join(COTTAGE, "state-page.css"),
    path.join(LIFE_DIR, "style.css"),
    path.join(IDENTITY_DIR, "style.css"),
  ];
  for (const file of cssFiles) {
    const css = fs.readFileSync(file, "utf8");
    assert.doesNotMatch(css, /transition\s*:\s*all\b/i, `${path.basename(file)} 不得使用 transition: all`);
  }
  const expCss = readCottage("experience-presets.css");
  assert.doesNotMatch(expCss, /#[0-9a-fA-F]{3,8}\b/, "experience-presets.css 不得含硬编码 hex");
  assert.match(expCss, /@media\s*\(prefers-reduced-motion:\s*reduce\)/, "experience-presets.css 必须支持 reduced-motion");

  const addedBlocks = [
    expCss,
    readCottage("quickstart-wizard.css").slice(readCottage("quickstart-wizard.css").indexOf(".qs-exp-section")),
    readCottage("product-page.css").slice(readCottage("product-page.css").indexOf(".workspace-host-modal")),
    readCottage("contact-page.css").slice(readCottage("contact-page.css").indexOf(".ct-tz-override")),
    readCottage("text-page.css").slice(readCottage("text-page.css").indexOf(".text-exp-strip")),
  ];
  for (const snippet of addedBlocks) {
    assert.doesNotMatch(snippet, /border-left(?:-width)?\s*:\s*(?:[2-9]|\d{2,})px/i, "新增圆角卡片/弹窗不得叠加 border-left >= 2px");
  }
});
