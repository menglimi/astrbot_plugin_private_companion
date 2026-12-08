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

test("顶层「经典原味 ↔ 灵动升级」一键预设：纯中文差异零裸英文键、逐组乐观锁保存与一键撤销保护", async () => {
  const tokens = {
    reply: "tok-reply-1",
    life: "tok-life-1",
    state: "tok-state-1",
  };
  const live = {
    reply: {
      group_debounce_preset: "standard",
      group_air_guard_mode: "prompt_hint",
      reply_quote_policy: "classic",
      strip_action_brackets_enabled: false,
      reply_length_preference: "balanced",
      attention_drift_level: "off",
    },
    life: { rest_sleep_action: "defer_15m" },
    state: { planning_density: "sparse", state_projection_style: "structured" },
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
                  fields: { rest_sleep_action: { kind: "text" } },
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
            writes.push({ group: "reply", body });
            Object.assign(live.reply, body.changes);
            tokens.reply = `tok-reply-${writes.length + 1}`;
            return { status: { edit_token: tokens.reply, settings: { ...live.reply } } };
          }
          if (method === "POST" && route.endsWith("/config/configure")) {
            assert.equal(body.section, "life");
            assert.equal(body.edit_token, tokens.life);
            writes.push({ group: "life", body });
            Object.assign(live.life, body.changes);
            tokens.life = `tok-life-${writes.length + 1}`;
            return { status: { sections: { life: { edit_token: tokens.life, settings: { ...live.life } } } } };
          }
          if (method === "POST" && route.endsWith("/state")) {
            assert.equal(body.action, "configure_role");
            assert.equal(body.role_edit_token, tokens.state);
            writes.push({ group: "state", body });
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
  vm.runInNewContext(readCottage("quickstart-wizard.js"), sandbox, { filename: "quickstart-wizard.js" });
  const qs = sandbox.window.CompanionQuickstartWizard;

  assert.equal(qs.EXPERIENCE_PRESETS.length, 2);
  const classic = qs.EXPERIENCE_PRESETS.find(p => p.id === "classic_original");
  const natural = qs.EXPERIENCE_PRESETS.find(p => p.id === "natural_upgraded");
  assert.ok(classic && natural);

  // 验证纯中文 Diff 计算与 0 裸英文键
  const diff = qs.computeExperienceDiff(natural, {
    groups: {
      "conversation.presentation": { available: true, settings: { ...live.reply }, fields: Object.fromEntries(Object.keys(live.reply).map(k => [k, {}])), token: tokens.reply },
      life: { available: true, settings: { ...live.life }, fields: { rest_sleep_action: {} }, token: tokens.life },
      "role.state": { available: true, settings: { ...live.state }, fields: null, token: tokens.state },
    },
  });
  assert.equal(diff.totalChanges, 8, "自然适中篇幅未变，其余 8 项全部进入变更清单");
  assert.equal(diff.includesTrueSleep, true);
  for (const g of diff.groups) {
    assert.match(g.groupLabel, /[\u4e00-\u9fff]/);
    for (const row of g.rows) {
      assert.doesNotMatch(row.label, /[a-z_]{4,}/, `标签不应暴露英文键: ${row.label}`);
      assert.doesNotMatch(row.before, /[a-z_]{4,}/, `旧值不应暴露英文键: ${row.before}`);
      assert.doesNotMatch(row.after, /[a-z_]{4,}/, `新值不应暴露英文键: ${row.after}`);
    }
  }

  // 应用「灵动升级」：3 组逐组带 token 写入
  const res = await qs.applyExperiencePreset("natural_upgraded");
  assert.equal(res.ok, true);
  assert.equal(res.appliedCount, 8);
  assert.equal(writes.length, 3);
  assert.equal(live.reply.group_debounce_preset, "smart_natural");
  assert.equal(live.reply.group_air_guard_mode, "hard_debt");
  assert.equal(live.reply.reply_quote_policy, "smart_gap");
  assert.equal(live.reply.strip_action_brackets_enabled, true);
  assert.equal(live.reply.attention_drift_level, "subtle");
  assert.equal(live.life.rest_sleep_action, "hold_until_wake");
  assert.equal(live.state.planning_density, "balanced");
  assert.equal(live.state.state_projection_style, "embodied_prose");

  // 模拟外部修改了 life 组（edit_token 变化）：一键撤销应保护跳过 life，精准恢复 reply 与 state
  tokens.life = "tok-life-external-edit";
  live.life.rest_sleep_action = "defer_15m";
  const undoRes = await qs.undoLastExperiencePreset();
  assert.equal(undoRes.ok, true);
  assert.equal(undoRes.restoredGroups.length, 2);
  assert.equal(undoRes.skippedGroups.length, 1);
  assert.match(undoRes.skippedGroups[0], /期间已被单独修改，已保护跳过/);
  assert.equal(live.reply.group_debounce_preset, "standard");
  assert.equal(live.reply.reply_quote_policy, "classic");
  assert.equal(live.state.planning_density, "sparse");
  assert.equal(live.state.state_projection_style, "structured");
  assert.equal(qs.getLastExperienceUndo(), null);
});

test("美学红线门禁：本 PR 涉及的 CSS 文件 0 transition:all、0 新增圆角 border-left>=2px 切角", () => {
  const cssFiles = [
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
  const addedBlocks = [
    readCottage("quickstart-wizard.css").slice(readCottage("quickstart-wizard.css").indexOf(".qs-exp-section")),
    readCottage("product-page.css").slice(readCottage("product-page.css").indexOf(".workspace-host-modal")),
    readCottage("contact-page.css").slice(readCottage("contact-page.css").indexOf(".ct-tz-override")),
    readCottage("text-page.css").slice(readCottage("text-page.css").indexOf(".text-exp-strip")),
  ];
  for (const snippet of addedBlocks) {
    assert.doesNotMatch(snippet, /border-left(?:-width)?\s*:\s*(?:[2-9]|\d{2,})px/i, "新增圆角卡片/弹窗不得叠加 border-left >= 2px");
  }
});
