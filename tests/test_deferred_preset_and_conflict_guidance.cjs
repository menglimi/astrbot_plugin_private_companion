/* 待绑定预设自动暂存前端交互 + 声明式配置冲突前置体检条回归测试。
 * 运行：node --test tests/test_deferred_preset_and_conflict_guidance.cjs */
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const PAGE = path.join(__dirname, "..", "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE, name), "utf8");
const plain = value => JSON.parse(JSON.stringify(value));
const flush = () => new Promise(resolve => setImmediate(resolve));
const drains = async (times = 8) => { for (let i = 0; i < times; i++) await flush(); };

function extractConflictStackInner(html) {
  const marker = '<div class="wb-conflict-stack" data-wb-conflict-stack>';
  const start = html.indexOf(marker);
  if (start < 0) return "";
  let index = start + marker.length;
  let depth = 1;
  while (index < html.length && depth > 0) {
    const nextOpen = html.indexOf("<div", index);
    const nextClose = html.indexOf("</div>", index);
    if (nextClose < 0) break;
    if (nextOpen >= 0 && nextOpen < nextClose) {
      depth++;
      index = nextOpen + 4;
    } else {
      depth--;
      if (depth === 0) return html.slice(start + marker.length, nextClose);
      index = nextClose + 6;
    }
  }
  return "";
}

function makeEventHost() {
  const listeners = new Map();
  let html = "";
  return {
    isConnected: true,
    dataset: {},
    classList: {
      _set: new Set(),
      add(name) { this._set.add(name); },
      remove(name) { this._set.delete(name); },
      toggle(name, on) { if (on) this._set.add(name); else this._set.delete(name); },
      contains(name) { return this._set.has(name); },
    },
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    get textContent() { return html; },
    set textContent(v) { html = String(v); },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter(item => item !== fn));
    },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    fire(type, event) {
      for (const fn of [...(listeners.get(type) || [])]) fn(event);
    },
  };
}

test("极速向导：未绑定窗口选「群聊活宝」时自动暂存 group_participation 并给出真实温柔提示", async () => {
  const calls = [];
  const statusPayload = {
    step: "binding",
    ready: false,
    binding_confirmed: false,
    binding: { bound: false, confirmed: false, pending: false },
    pending_preset_count: 0,
    pending_preset_sections: [],
    replayed_preset_sections: [],
    model: { provider_id: "claude-main", providers: [{ id: "claude-main", model: "claude-sonnet" }] },
    profile_summary: { loaded: false },
    preset_summary: { loaded: false },
    memory_companion: { state: "not_installed" },
    capabilities: {},
  };

  const sandbox = {
    window: {
      CompanionProduct: {
        role: () => null,
        relative: p => p,
        request: async (method, route, body) => {
          calls.push({ method, route, body });
          if (route === "setup/status") return statusPayload;
          if (method === "GET" && route === "setup/config") {
            if (body?.sections === "proactive.contact") {
              return {
                sections: {
                  "proactive.contact": {
                    edit_token: "a".repeat(64),
                    fields: {
                      enabled: {}, automatic_enabled: {}, proactive_intensity_preset: {},
                      max_contacts_24h: {}, quiet_enabled: {},
                    },
                  },
                },
              };
            }
            if (body?.sections === "group_participation") {
              throw Object.assign(new Error("confirm the core administrator private window first"), {
                code: "setup_binding_confirmation_required",
              });
            }
          }
          if (method === "POST" && route === "setup/config/configure") {
            return { result: { replayed: false } };
          }
          if (method === "POST" && route === "setup/preset/defer") {
            return {
              deferred: true,
              deferred_sections: body.patches.map(p => p.section),
              pending_preset_count: body.patches.length,
              pending_preset_sections: body.patches.map(p => p.section),
            };
          }
          return { ok: true };
        },
      },
    },
    crypto: { randomUUID: () => "uuid-qs-defer" },
    Promise, Set, Map, Array, Object, String, Number, RegExp, Math, Date, JSON, Error,
  };
  vm.runInNewContext(readPage("quickstart-wizard.js"), sandbox);
  const api = sandbox.window.CompanionQuickstartWizard;
  const host = makeEventHost();
  api.mount(host);
  await drains();

  // Go to step 3, pick group_spark, click apply-preset.
  host.fire("click", { target: { closest: s => (s === "[data-qs-step]" ? { dataset: { qsStep: "3" } } : null) } });
  host.fire("click", { target: { closest: s => (s === "[data-qs-preset]" ? { dataset: { qsPreset: "group_spark" } } : null) } });
  host.fire("click", { target: { closest: s => (s === "[data-qs-action]" ? { dataset: { qsAction: "apply-preset" } } : null) } });
  await drains();

  const proactiveWrite = calls.find(c => c.route === "setup/config/configure");
  assert.equal(proactiveWrite?.body?.section, "proactive.contact");
  const deferCall = calls.find(c => c.route === "setup/preset/defer");
  assert.ok(deferCall, "应调用 setup/preset/defer 暂存群聊分区补丁");
  assert.equal(deferCall.body.preset_id, "group_spark");
  assert.deepEqual(plain(deferCall.body.patches), [
    {
      section: "group_participation",
      changes: { enable_group_social_context: true, enable_group_interjection: true },
    },
  ]);

  // Notice is warm and truthful — never claims fake full success!
  assert.match(host.innerHTML, /基础节奏已生效，群聊开关会在你首次绑定窗口后自动补齐/);
  assert.doesNotMatch(host.innerHTML, /已应用「群聊活宝」预设/);

  // Returning to step 3 displays pending preset banner & deferred card badge.
  host.fire("click", { target: { closest: s => (s === "[data-qs-step]" ? { dataset: { qsStep: "3" } } : null) } });
  assert.match(host.innerHTML, /data-qs-pending-presets/);
  assert.match(host.innerHTML, /已有 1 项预设配置已暂存/);
  assert.match(host.innerHTML, /待绑定补齐/);
  api.unmount();
});

test("极速向导：所有分区均返回 setup_binding_confirmation_required 时整套暂存并提示", async () => {
  const calls = [];
  const sandbox = {
    window: {
      CompanionProduct: {
        role: () => null,
        relative: p => p,
        request: async (method, route, body) => {
          calls.push({ method, route, body });
          if (route === "setup/status") {
            return { step: "binding", binding: { confirmed: false }, pending_preset_count: 0 };
          }
          if (method === "GET" && route === "setup/config") {
            throw Object.assign(new Error("setup_binding_confirmation_required"), {
              code: "setup_binding_confirmation_required",
            });
          }
          if (method === "POST" && route === "setup/preset/defer") {
            return {
              deferred: true,
              pending_preset_count: body.patches.length,
              pending_preset_sections: body.patches.map(p => p.section),
            };
          }
          return {};
        },
      },
    },
    crypto: { randomUUID: () => "uuid-qs-all-defer" },
    Promise, Set, Map, Array, Object, String, Number, RegExp, Math, Date, JSON, Error,
  };
  vm.runInNewContext(readPage("quickstart-wizard.js"), sandbox);
  const api = sandbox.window.CompanionQuickstartWizard;
  const host = makeEventHost();
  api.mount(host);
  await drains();

  host.fire("click", { target: { closest: s => (s === "[data-qs-step]" ? { dataset: { qsStep: "3" } } : null) } });
  host.fire("click", { target: { closest: s => (s === "[data-qs-preset]" ? { dataset: { qsPreset: "group_spark" } } : null) } });
  host.fire("click", { target: { closest: s => (s === "[data-qs-action]" ? { dataset: { qsAction: "apply-preset" } } : null) } });
  await drains();

  const deferCall = calls.find(c => c.route === "setup/preset/defer");
  assert.ok(deferCall);
  assert.deepEqual(
    plain(deferCall.body.patches.map(item => item.section)),
    ["proactive.contact", "group_participation"],
  );
  assert.match(host.innerHTML, /已暂存「群聊活宝」预设；基础节奏与群聊开关会在你首次绑定窗口后自动补齐/);
  api.unmount();
});

function loadWorkbenchBundle() {
  const navCalls = [];
  const sandbox = {
    window: {
      navigate: (...args) => navCalls.push(args),
      matchMedia: () => ({ matches: false }),
      addEventListener() {},
      removeEventListener() {},
      dispatchEvent() {},
      CompanionProduct: {
        hosted: () => true,
        role: () => ({ role_id: "r1", config_api: "/astrbot_plugin_private_companion/config", reply_api: "/astrbot_plugin_private_companion/reply" }),
        selection: () => ({ target_id: "t1", role_id: "r1" }),
        target: () => ({ target_id: "t1", scope_kind: "private", participant_id: "u1" }),
        identity: () => ({ operator_id: "admin" }),
        data: {},
      },
    },
    document: {
      documentElement: { dataset: {} },
      querySelector: () => null,
      createElement: () => ({ classList: { add() {} }, dataset: {}, setAttribute() {}, appendChild() {} }),
    },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    crypto: { randomUUID: () => "uuid-wb" },
    Event: class Event { constructor(type) { this.type = type; } },
    setTimeout, clearTimeout,
    Promise, Set, Map, Array, Object, String, Number, RegExp, Math, Date, JSON, Error,
  };
  vm.runInNewContext(readPage("workbench-page.js"), sandbox);
  vm.runInNewContext(readPage("reply-page.js"), sandbox);
  vm.runInNewContext(readPage("config-editor.js"), sandbox);
  return { sandbox, navCalls };
}

test("声明式冲突自检：向后兼容缺失字段零报错，精准检出群聊/私聊防抖顺序冲突与自动修正补丁", () => {
  const { sandbox } = loadWorkbenchBundle();
  const wb = sandbox.window.CompanionWorkbench;
  const replyPage = sandbox.window.CompanionReplyPage;

  // 1. Backward compatibility: baseline draft without group_debounce_* fields -> zero conflicts, zero throw.
  assert.deepEqual(plain(wb.evaluateDebounceConflicts({ enabled: true, max_segments: 5 })), []);
  assert.deepEqual(plain(replyPage.debounceConflictGuidance({ private_debounce_enabled: true, private_debounce_min_ms: 1200, private_debounce_max_ms: 3000, private_debounce_total_ms: 10000 })), []);

  // 2. Group debounce disabled or preset off -> silent even if values are out of order.
  assert.deepEqual(plain(wb.evaluateDebounceConflicts({
    group_debounce_enabled: false,
    group_debounce_min_ms: 4000,
    group_debounce_max_ms: 800,
    group_debounce_total_ms: 500,
  })), []);
  assert.deepEqual(plain(wb.evaluateDebounceConflicts({
    group_debounce_enabled: true,
    group_debounce_preset: "off",
    group_debounce_min_ms: 4000,
    group_debounce_max_ms: 800,
  })), []);

  // 3. min_ms > max_ms conflict -> clear Chinese guidance + ascending auto-fix patch.
  const minGtMax = replyPage.debounceConflictGuidance({
    group_debounce_enabled: true,
    group_debounce_preset: "custom",
    group_debounce_min_ms: 2400,
    group_debounce_max_ms: 800,
    group_debounce_total_ms: 3000,
  });
  assert.equal(minGtMax.length, 1);
  assert.equal(minGtMax[0].id, "group_debounce_order");
  assert.match(minGtMax[0].message, /群聊防抖参数顺序冲突/);
  assert.match(minGtMax[0].message, /2400ms/);
  assert.match(minGtMax[0].message, /800ms/);
  assert.deepEqual(plain(minGtMax[0].patch), {
    group_debounce_min_ms: 800,
    group_debounce_max_ms: 2400,
  });
  assert.equal(minGtMax[0].actions[0].label, "一键按顺序修正草稿");

  // 4. max_ms > total_ms conflict -> swaps into valid ascending order.
  const maxGtTotal = wb.evaluateDebounceConflicts({
    group_debounce_enabled: true,
    group_debounce_preset: "custom",
    group_debounce_min_ms: 800,
    group_debounce_max_ms: 4500,
    group_debounce_total_ms: 3000,
  });
  assert.equal(maxGtTotal.length, 1);
  assert.deepEqual(plain(maxGtTotal[0].patch), {
    group_debounce_max_ms: 3000,
    group_debounce_total_ms: 4500,
  });

  // 5. Triple inversion with field bounds clamping -> respects registered limits and min <= max <= total.
  const bounds = {
    group_debounce_min_ms: { minimum: 200, maximum: 5000 },
    group_debounce_max_ms: { minimum: 200, maximum: 8000 },
    group_debounce_total_ms: { minimum: 500, maximum: 15000 },
  };
  const triple = wb.evaluateDebounceConflicts({
    group_debounce_enabled: true,
    group_debounce_preset: "custom",
    group_debounce_min_ms: 6000,
    group_debounce_max_ms: 2000,
    group_debounce_total_ms: 400,
  }, bounds);
  assert.equal(triple.length, 1);
  assert.deepEqual(plain(triple[0].patch), {
    group_debounce_min_ms: 400,
    group_debounce_total_ms: 6000,
  });

  // 6. Markup reuses voice-hero-alert & voice-hero-actions visual classes and escapes XSS safely.
  const markup = wb.formatConflictGuidanceMarkup(minGtMax);
  assert.match(markup, /class="wb-conflict-bar voice-hero-alert"/);
  assert.match(markup, /class="wb-conflict-actions voice-hero-actions"/);
  assert.match(markup, /data-wb-guidance-id="group_debounce_order"/);
  assert.match(markup, /data-wb-guidance-action="fix-order"/);
});

test("声明式冲突自检：群聊睡眠静默未开自动作息睡眠时给出温柔提示与一键跳转/一键开启", () => {
  const { sandbox, navCalls } = loadWorkbenchBundle();
  const wb = sandbox.window.CompanionWorkbench;
  const cfgEditors = sandbox.window.CompanionConfigEditors;

  // 1. Absent or false sleep_mute_group_enabled -> null, zero errors.
  assert.equal(cfgEditors.sleepMuteConflictGuidance({ enable_group_interjection: true }), null);
  assert.equal(cfgEditors.sleepMuteConflictGuidance({ sleep_mute_group_enabled: false }), null);

  // 2. sleep_mute_group_enabled=true when product.data.life has sleep_enabled=false -> warns & offers jump.
  sandbox.window.CompanionProduct.data.life = { config: { enabled: true, sleep_enabled: false } };
  const conflict = cfgEditors.sleepMuteConflictGuidance({ sleep_mute_group_enabled: true });
  assert.ok(conflict);
  assert.equal(conflict.id, "sleep_mute_requires_auto_sleep");
  assert.match(conflict.message, /群聊睡眠静默/);
  assert.match(conflict.message, /按角色作息自动入睡/);
  const jumpAction = conflict.actions.find(a => a.id === "jump-sleep");
  assert.ok(jumpAction);
  assert.deepEqual(plain(jumpAction.navigateArgs), ["life", "diary", "sleep"]);

  // 3. When explicit onEnableAutoSleep hook is provided -> offers both one-click enable and jump.
  let enabledCalls = 0;
  const withEnable = wb.evaluateSleepMuteConflict(
    { sleep_mute_group_enabled: true },
    { life: { enabled: false, sleep_enabled: false }, onEnableAutoSleep: () => { enabledCalls++; } },
  );
  assert.match(withEnable.message, /生活日程总开关/);
  assert.ok(withEnable.actions.find(a => a.id === "enable-sleep"));
  withEnable.actions.find(a => a.id === "enable-sleep").run();
  assert.equal(enabledCalls, 1);

  // 4. When both routine and auto-sleep are enabled -> zero conflict!
  assert.equal(
    wb.evaluateSleepMuteConflict(
      { sleep_mute_group_enabled: true },
      { life: { enabled: true, sleep_enabled: true } },
    ),
    null,
  );
  assert.equal(navCalls.length, 0);
});

test("工作台端到端交互：点击一键按顺序修正草稿按钮修正防抖草稿并消除冲突条，点击前往睡眠作息跳转", async () => {
  const { sandbox, navCalls } = loadWorkbenchBundle();
  const wb = sandbox.window.CompanionWorkbench;
  const stackNodes = new Map();

  function makeMountRoot(id) {
    const listeners = new Map();
    let html = "";
    const stackNode = {
      _html: "",
      get innerHTML() { return this._html; },
      set innerHTML(v) { this._html = String(v); },
      querySelectorAll: () => [],
    };
    stackNodes.set(id, stackNode);
    const controls = new Map();
    return {
      isConnected: true,
      controls,
      get innerHTML() { return html; },
      set innerHTML(v) {
        html = String(v);
        stackNode._html = extractConflictStackInner(html);
      },
      addEventListener(type, fn) {
        if (!listeners.has(type)) listeners.set(type, []);
        listeners.get(type).push(fn);
      },
      removeEventListener(type, fn) {
        listeners.set(type, (listeners.get(type) || []).filter(item => item !== fn));
      },
      querySelector(sel) {
        if (sel === "[data-wb-conflict-stack]") return stackNode;
        const fieldMatch = sel.match(/^\[data-wb-field="([^"]+)"\]$/);
        if (fieldMatch) return controls.get(fieldMatch[1]) || null;
        return null;
      },
      querySelectorAll() { return []; },
      closest() { return null; },
      fire(type, event) {
        for (const fn of [...(listeners.get(type) || [])]) fn(event);
      },
    };
  }

  // Case A: Debounce order conflict -> click fix-order -> draft fixed & conflict bar cleared!
  const debounceRoot = makeMountRoot("debounce");
  debounceRoot.controls.set("group_debounce_min_ms", { value: "2600", closest: () => null });
  debounceRoot.controls.set("group_debounce_max_ms", { value: "1000", closest: () => null });
  debounceRoot.controls.set("group_debounce_total_ms", { value: "3000", closest: () => null });

  const bridge = {
    apiGet: async route => {
      if (route.includes("reply")) {
        return {
          status: "ok",
          data: {
            settings: {
              group_debounce_enabled: true,
              group_debounce_preset: "custom",
              group_debounce_min_ms: 2600,
              group_debounce_max_ms: 1000,
              group_debounce_total_ms: 3000,
            },
            edit_token: "b".repeat(64),
            layers: ["role", "window"],
            scope: "window",
            fields: {
              group_debounce_enabled: { kind: "boolean", default: true },
              group_debounce_preset: { kind: "text", default: "standard" },
              group_debounce_min_ms: { kind: "integer", default: 800, minimum: 200, maximum: 5000 },
              group_debounce_max_ms: { kind: "integer", default: 1600, minimum: 200, maximum: 8000 },
              group_debounce_total_ms: { kind: "integer", default: 3000, minimum: 500, maximum: 15000 },
            },
          },
        };
      }
      return {
        status: "ok",
        data: {
          sections: {
            group_participation: {
              settings: { sleep_mute_group_enabled: true },
              edit_token: "c".repeat(64),
              layers: ["installation", "role", "window"],
              scope: "window",
              fields: { sleep_mute_group_enabled: { kind: "boolean", default: false } },
            },
          },
        },
      };
    },
    apiPost: async () => ({ status: "ok", data: {} }),
  };
  sandbox.window.CompanionProduct.bridgeNow = () => bridge;
  sandbox.window.CompanionProduct.bridgeFor = async () => bridge;
  sandbox.window.CompanionProduct.data.life = { config: { enabled: true, sleep_enabled: false } };

  const debounceInst = wb.create({
    group: "conversation.presentation",
    title: "群聊回应决策",
    endpoint: "/astrbot_plugin_private_companion/reply",
    conflictGuidance: (draft, ctx) => wb.evaluateDebounceConflicts(draft, ctx.fields),
    mount: () => debounceRoot,
  });
  debounceInst.mount();
  await drains();

  assert.match(stackNodes.get("debounce").innerHTML, /群聊防抖参数顺序冲突/);
  assert.match(stackNodes.get("debounce").innerHTML, /一键按顺序修正草稿/);

  // Click one-click fix button.
  debounceRoot.fire("click", {
    target: {
      closest: sel => (sel === "[data-wb-guidance-action]"
        ? { dataset: { wbGuidanceId: "group_debounce_order", wbGuidanceAction: "fix-order" } }
        : null),
    },
  });
  assert.equal(debounceInst.state.draft.group_debounce_min_ms, 1000);
  assert.equal(debounceInst.state.draft.group_debounce_max_ms, 2600);
  assert.equal(debounceInst.state.draft.group_debounce_total_ms, 3000);
  assert.equal(debounceRoot.controls.get("group_debounce_min_ms").value, "1000");
  assert.equal(debounceRoot.controls.get("group_debounce_max_ms").value, "2600");
  assert.equal(stackNodes.get("debounce").innerHTML, "", "修正后冲突条应立即消失");
  debounceInst.unmount();

  // Case B: Sleep mute conflict -> click jump-sleep -> navigates to life/diary/sleep!
  const sleepRoot = makeMountRoot("sleep");
  const sleepInst = wb.create({
    group: "group_participation",
    title: "群聊参与",
    endpoint: "/astrbot_plugin_private_companion/config",
    query: { sections: "group_participation" },
    conflictGuidance: (draft, ctx) => wb.evaluateSleepMuteConflict(draft, ctx),
    mount: () => sleepRoot,
  });
  sleepInst.mount();
  await drains();

  assert.match(stackNodes.get("sleep").innerHTML, /群聊睡眠静默/);
  assert.match(stackNodes.get("sleep").innerHTML, /前往睡眠作息/);

  sleepRoot.fire("click", {
    target: {
      closest: sel => (sel === "[data-wb-guidance-action]"
        ? { dataset: { wbGuidanceId: "sleep_mute_requires_auto_sleep", wbGuidanceAction: "jump-sleep" } }
        : null),
    },
  });
  assert.deepEqual(plain(navCalls), [["life", "diary", "sleep"]]);

  // Case C: Live sibling `life` editor mounted alongside -> offers one-click enable & clears conflict immediately!
  const lifeRoot = makeMountRoot("life");
  const lifeBridge = {
    apiGet: async () => ({
      status: "ok",
      data: {
        sections: {
          life: {
            settings: { enabled: false, sleep_enabled: false },
            edit_token: "d".repeat(64),
            layers: ["role"],
            scope: "role",
            fields: {
              enabled: { kind: "boolean", default: false },
              sleep_enabled: { kind: "boolean", default: false },
            },
          },
        },
      },
    }),
    apiPost: async () => ({ status: "ok", data: {} }),
  };
  sandbox.window.CompanionProduct.bridgeNow = () => lifeBridge;
  sandbox.window.CompanionProduct.bridgeFor = async () => lifeBridge;
  const lifeInst = wb.create({
    group: "life",
    title: "生活例程与写作",
    endpoint: "/astrbot_plugin_private_companion/config",
    query: { sections: "life" },
    mount: () => lifeRoot,
  });
  lifeInst.mount();
  await drains();

  assert.match(stackNodes.get("sleep").innerHTML, /一键开启自动入睡/);
  sleepRoot.fire("click", {
    target: {
      closest: sel => (sel === "[data-wb-guidance-action]"
        ? { dataset: { wbGuidanceId: "sleep_mute_requires_auto_sleep", wbGuidanceAction: "enable-sleep" } }
        : null),
    },
  });
  assert.equal(lifeInst.state.draft.enabled, true);
  assert.equal(lifeInst.state.draft.sleep_enabled, true);
  assert.equal(stackNodes.get("sleep").innerHTML, "", "一键开启自动入睡后睡眠静默冲突条应立即消失");
  lifeInst.unmount();
  sleepInst.unmount();
});
