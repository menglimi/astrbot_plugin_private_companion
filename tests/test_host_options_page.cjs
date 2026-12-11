"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../pages/陪伴小屋/host-options-page.js"), "utf8");
const styles = fs.readFileSync(path.join(__dirname, "../pages/陪伴小屋/host-options.css"), "utf8");
const flush = () => new Promise(resolve => setImmediate(resolve));
const drain = async (count = 8) => {for (let index = 0; index < count; index += 1) await flush();};

function harness(rootId = "forwardIntakeWorkspace") {
  const calls = [], handlers = {};
  let snapshot = {
    voice_reply: {enabled: false, singsing_enabled: false, probability: 1, private_probability: -1, group_probability: -1},
    poke: {enabled: false, trigger_probability: 0.25, back_probability: 0, back_times: 1,
      model_reply_enabled: false, model_reply_probability: 0.3, replies: ["我在"]},
    forward_intake: {max_forwards: 4, max_nodes: 32, max_depth: 4, parse_nested: true},
    forward_bounds: {max_forwards: 4, max_nodes: 300, max_depth: 4},
    edit_tokens: {voice: "v".repeat(64), poke: "p".repeat(64), forward_intake: "f".repeat(64)},
    apply_modes: {voice: "restart_host", poke: "immediate", forward_intake: "immediate_next_input"},
  };
  const bridge = {
    async apiGet(route) {calls.push({method: "GET", route});return {status: "ok", data: snapshot};},
    async apiPost(route, body) {
      calls.push({method: "POST", route, body});
      const group = route.split("/").at(-1);
      const key = group === "voice" ? "voice_reply" : group;
      snapshot = {...snapshot, [key]: {...snapshot[key], ...body.changes}};
      return {status: "ok", data: {...snapshot, saved: true, apply_mode: snapshot.apply_modes[group]}};
    },
  };
  const window = {CompanionProduct: {bridgeNow: () => bridge}};
  const context = vm.createContext({window, setTimeout, clearTimeout});
  vm.runInContext(source, context);
  const root = {id: rootId, dataset: {}, innerHTML: "",
    addEventListener(type, handler) {handlers[type] = handler;},
    removeEventListener(type) {delete handlers[type];}};
  return {page: window.CompanionHostOptionsPage, root, handlers, calls};
}

test("host option rows adapt to a narrow panel even in a wide viewport", () => {
  assert.match(styles, /container-name:\s*host-options/);
  const narrowRule = styles.match(/@container\s+host-options\s*\(max-width:\s*560px\)\s*\{([\s\S]*?)\n\}/)?.[1] || "";
  assert.match(narrowRule, /\.host-options-row/);
  assert.match(narrowRule, /grid-template-columns:\s*minmax\(0,\s*1fr\)/);
});

test("voice page saves only plugin settings and explains the AstrBot prerequisites", async () => {
  const h = harness("voiceReplyPolicyWorkspace");
  h.page.mount({voiceRoot: h.root});
  await drain();
  assert.match(h.root.innerHTML, /name="singsing_enabled"[^>]*>\s*<span>已关闭/);
  assert.match(h.root.innerHTML, /Fish Audio Drama 3/);
  assert.match(h.root.innerHTML, /自动转语音概率设为 0/);
  assert.match(h.root.innerHTML, /不会修改 AstrBot 设置/);
  assert.equal(h.page.searchEntries().find(item => item.field === "singsing_enabled")?.label, "普通回复自主唱歌");

  const controls = {enabled: {checked: true}, singsing_enabled: {checked: true},
    probability: {value: "100"}, private_probability_inherit: {checked: true},
    group_probability_inherit: {checked: true}};
  const form = {dataset: {hostForm: "voice"},
    querySelector(selector) {
      const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
      return field ? controls[field] : {textContent: "", hidden: true};
    }};
  h.handlers.submit({target: {closest: () => form}, preventDefault() {}});
  await drain();
  const saved = h.calls.find(call => call.method === "POST");
  assert.equal(saved.route, "host-options/voice");
  assert.deepEqual(JSON.parse(JSON.stringify(saved.body.changes)),
    {enabled: true, singsing_enabled: true, probability: 1, private_probability: -1, group_probability: -1});
  assert.match(h.root.innerHTML, /name="singsing_enabled"[^>]*checked/);
});

test("forward intake page renders bounded controls, saves all values and exposes the search owner", async () => {
  const h = harness();
  h.page.mount({forwardRoot: h.root});
  await drain();
  assert.match(h.root.innerHTML, /name="max_forwards" min="1" max="4"/);
  assert.match(h.root.innerHTML, /name="max_nodes" min="1" max="300"/);
  assert.match(h.root.innerHTML, /name="max_depth" min="1" max="4"/);
  assert.match(h.root.innerHTML, /name="parse_nested"/);
  assert.match(h.root.innerHTML, /单条消息最大转发数/);
  assert.equal(h.page.searchEntries().filter(item => item.group === "forward_intake").length, 4);

  const values = {max_forwards: "2", max_nodes: "80", max_depth: "2"};
  const message = {textContent: "", hidden: true};
  const button = {disabled: false, textContent: "保存合并转发上限"};
  const controls = Object.fromEntries(Object.entries(values).map(([name, value]) => [name, {value}]));
  controls.parse_nested = {checked: false};
  const form = {dataset: {hostForm: "forward_intake"},
    querySelector(selector) {
      const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
      return field ? controls[field] : selector.includes("button") ? button : message;
    }};
  let prevented = false;
  h.handlers.submit({target: {closest: () => form}, preventDefault() {prevented = true;}});
  await drain();
  const saved = h.calls.find(call => call.method === "POST");
  assert.equal(prevented, true);
  assert.equal(saved.route, "host-options/forward_intake");
  assert.deepEqual(JSON.parse(JSON.stringify(saved.body.changes)),
    {max_forwards: 2, max_nodes: 80, max_depth: 2, parse_nested: false});
  assert.match(h.root.innerHTML, /已保存/);
});

test("forward intake page rejects a value beyond the host-provided structural bound", async () => {
  const h = harness();
  h.page.mount({forwardRoot: h.root});
  await drain();
  const message = {textContent: "", hidden: true};
  const controls = {max_forwards: {value: "4"}, max_nodes: {value: "301"}, max_depth: {value: "4"},
    parse_nested: {checked: true}};
  const form = {dataset: {hostForm: "forward_intake"}, querySelector(selector) {
    const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
    return field ? controls[field] : message;
  }};
  h.handlers.submit({target: {closest: () => form}, preventDefault() {}});
  await drain();
  assert.equal(h.calls.some(call => call.method === "POST"), false);
  assert.match(message.textContent, /节点数请输入 1 到 300/);
});

test("received-poke page renders and saves a bounded repeated-poke count", async () => {
  const h = harness("pokePolicyWorkspace");
  h.page.mount({pokeRoot: h.root});
  await drain();
  assert.match(h.root.innerHTML, /name="back_times" min="1" max="5" step="1"/);
  assert.match(h.root.innerHTML, /连续回戳次数/);
  assert.equal(h.page.searchEntries().find(item => item.field === "back_times")?.label, "连续回戳次数");
  assert.match(h.root.innerHTML, /name="model_reply_enabled"/);
  assert.match(h.root.innerHTML, /name="model_reply_probability" min="0" max="100" step="1"/);
  assert.equal(h.page.searchEntries().find(item => item.field === "model_reply_probability")?.label, "模型回复概率");

  const message = {textContent: "", hidden: true};
  const button = {disabled: false, textContent: "保存戳一戳设置"};
  const controls = {enabled: {checked: true}, trigger_probability: {value: "25"},
    back_probability: {value: "50"}, back_times: {value: "4"}, model_reply_enabled: {checked: true},
    model_reply_probability: {value: "65"}, replies: {value: "我在"},
    context_reply_enabled: {checked: false}, context_delay_seconds: {value: "3"}};
  const form = {dataset: {hostForm: "poke"}, querySelector(selector) {
    const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
    return field ? controls[field] : selector.includes("button") ? button : message;
  }};
  h.handlers.submit({target: {closest: () => form}, preventDefault() {}});
  await drain();
  const saved = h.calls.find(call => call.method === "POST");
  assert.equal(saved.route, "host-options/poke");
  assert.deepEqual(JSON.parse(JSON.stringify(saved.body.changes)), {enabled: true, trigger_probability: 0.25,
    back_probability: 0.5, back_times: 4, model_reply_enabled: true, model_reply_probability: 0.65,
    context_reply_enabled: false, context_delay_seconds: 3, replies: ["我在"]});
  assert.match(h.root.innerHTML, /value="4"/);
});

test("received-poke page refuses a repeat count outside its supported range", async () => {
  const h = harness("pokePolicyWorkspace");
  h.page.mount({pokeRoot: h.root});
  await drain();
  const message = {textContent: "", hidden: true};
  const controls = {enabled: {checked: true}, trigger_probability: {value: "25"},
    back_probability: {value: "50"}, back_times: {value: "6"}, model_reply_enabled: {checked: false},
    model_reply_probability: {value: "30"}, replies: {value: "我在"}};
  const form = {dataset: {hostForm: "poke"}, querySelector(selector) {
    const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
    return field ? controls[field] : message;
  }};
  h.handlers.submit({target: {closest: () => form}, preventDefault() {}});
  await drain();
  assert.equal(h.calls.some(call => call.method === "POST"), false);
  assert.match(message.textContent, /连续回戳次数请输入 1 到 5/);
});

test("qq emoji react card renders inside #pokePolicyWorkspace, saves valid values, and validates pacing bounds", async () => {
  const calls = [], handlers = {};
  let snapshot = {
    poke: {enabled: false, trigger_probability: 0.25, back_probability: 0, back_times: 1,
      model_reply_enabled: false, model_reply_probability: 0.3, replies: ["我在"],
      context_reply_enabled: false, context_delay_seconds: 0},
    qq_pre_reply_reaction: {enabled: false, emoji_id: 212, scope: "all", clear_after_reply: true, picker_mode: "auto_jev"},
    qq_emoji_react: {max_per_turn: 0, max_per_message: 0, max_messages_per_turn: 0,
      group_rate_limit_per_min: 40, pacing_min_ms: 220, pacing_max_ms: 450, allow_private: false},
    edit_tokens: {poke: "p".repeat(64), qq_pre_reply_reaction: "q".repeat(64), qq_emoji_react: "e".repeat(64)},
    apply_modes: {poke: "immediate", qq_pre_reply_reaction: "immediate", qq_emoji_react: "immediate"},
  };
  const bridge = {
    async apiGet(route) {calls.push({method: "GET", route}); return {status: "ok", data: snapshot};},
    async apiPost(route, body) {
      calls.push({method: "POST", route, body});
      snapshot = {...snapshot, qq_emoji_react: {...snapshot.qq_emoji_react, ...body.changes},
        edit_tokens: {...snapshot.edit_tokens, qq_emoji_react: "E".repeat(64)}};
      return {status: "ok", data: {...snapshot, saved: true, apply_mode: "immediate"}};
    },
  };
  const win = {CompanionProduct: {bridgeNow: () => bridge}};
  vm.runInContext(source, vm.createContext({window: win, setTimeout, clearTimeout}));
  const root = {id: "pokePolicyWorkspace", dataset: {}, innerHTML: "",
    addEventListener(type, handler) {handlers[type] = handler;},
    removeEventListener(type) {delete handlers[type];}};
  win.CompanionHostOptionsPage.mount({pokeRoot: root});
  await drain();

  assert.match(root.innerHTML, /id="qqEmojiReactPolicySection"/);
  assert.match(root.innerHTML, /data-host-form="qq_emoji_react"/);
  assert.match(root.innerHTML, /name="group_rate_limit_per_min" min="0" max="240"/);
  assert.match(root.innerHTML, /data-wb-field="allow_private"/);

  // Reject pacing_min_ms > pacing_max_ms client-side before POST.
  const badMessage = {textContent: "", hidden: true};
  const badControls = {
    max_per_turn: {value: "0"}, max_per_message: {value: "0"}, max_messages_per_turn: {value: "0"},
    group_rate_limit_per_min: {value: "40"}, pacing_min_ms: {value: "600"}, pacing_max_ms: {value: "300"},
    allow_private: {checked: false},
  };
  const badForm = {dataset: {hostForm: "qq_emoji_react"}, querySelector(selector) {
    const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
    return field ? badControls[field] : badMessage;
  }};
  handlers.submit({target: {closest: () => badForm}, preventDefault() {}});
  await drain();
  assert.equal(calls.some(c => c.method === "POST"), false);
  assert.match(badMessage.textContent, /不能大于最大点击间隔/);

  // Save valid unlimited + rate_limit=0 + allow_private=true settings.
  const okMessage = {textContent: "", hidden: true};
  const okButton = {disabled: false, textContent: "保存主动贴表情设置"};
  const okControls = {
    max_per_turn: {value: "0"}, max_per_message: {value: "0"}, max_messages_per_turn: {value: "12"},
    group_rate_limit_per_min: {value: "0"}, pacing_min_ms: {value: "200"}, pacing_max_ms: {value: "400"},
    allow_private: {checked: true},
  };
  const okForm = {dataset: {hostForm: "qq_emoji_react"}, querySelector(selector) {
    const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
    return field ? okControls[field] : selector.includes("button") ? okButton : okMessage;
  }};
  handlers.submit({target: {closest: () => okForm}, preventDefault() {}});
  await drain();
  const saved = calls.find(c => c.method === "POST");
  assert.equal(saved.route, "host-options/qq_emoji_react");
  assert.deepEqual(JSON.parse(JSON.stringify(saved.body.changes)), {
    max_per_turn: 0, max_per_message: 0, max_messages_per_turn: 12,
    group_rate_limit_per_min: 0, pacing_min_ms: 200, pacing_max_ms: 400, allow_private: true,
  });
  assert.match(root.innerHTML, /QQ 主动贴表情设置已立即生效/);
});

test("group tool budget card renders inside #groupToolBudgetWorkspace, validates bounds, and saves", async () => {
  const calls = [], handlers = {};
  let snapshot = {
    group_tool_budget: {group_max_tool_steps: 0},
    group_tool_budget_bounds: {max_steps: 256},
    edit_tokens: {group_tool_budget: "g".repeat(64)},
    apply_modes: {group_tool_budget: "immediate_next_input"},
  };
  const bridge = {
    async apiGet(route) {calls.push({method: "GET", route}); return {status: "ok", data: snapshot};},
    async apiPost(route, body) {
      calls.push({method: "POST", route, body});
      snapshot = {...snapshot, group_tool_budget: {...snapshot.group_tool_budget, ...body.changes},
        edit_tokens: {...snapshot.edit_tokens, group_tool_budget: "G".repeat(64)}};
      return {status: "ok", data: {...snapshot, saved: true, apply_mode: "immediate_next_input"}};
    },
  };
  const win = {CompanionProduct: {bridgeNow: () => bridge}};
  vm.runInContext(source, vm.createContext({window: win, setTimeout, clearTimeout}));
  const root = {id: "groupToolBudgetWorkspace", dataset: {}, innerHTML: "",
    addEventListener(type, handler) {handlers[type] = handler;},
    removeEventListener(type) {delete handlers[type];}};
  win.CompanionHostOptionsPage.mount({groupToolBudgetRoot: root});
  await drain();

  assert.match(root.innerHTML, /id="groupToolBudgetSection"/);
  assert.match(root.innerHTML, /data-host-form="group_tool_budget"/);
  assert.match(root.innerHTML, /name="group_max_tool_steps" min="0" max="256"/);

  // Reject out-of-range value client-side before POST.
  const badMessage = {textContent: "", hidden: true};
  const badForm = {dataset: {hostForm: "group_tool_budget"}, querySelector(selector) {
    return selector === '[name="group_max_tool_steps"]' ? {value: "300"} : badMessage;
  }};
  handlers.submit({target: {closest: () => badForm}, preventDefault() {}});
  await drain();
  assert.equal(calls.some(c => c.method === "POST"), false);
  assert.match(badMessage.textContent, /0 到 256/);

  // Save valid soft cap.
  const okMessage = {textContent: "", hidden: true};
  const okButton = {disabled: false, textContent: "保存群聊步数上限"};
  const okForm = {dataset: {hostForm: "group_tool_budget"}, querySelector(selector) {
    if (selector === '[name="group_max_tool_steps"]') return {value: "8"};
    return selector.includes("button") ? okButton : okMessage;
  }};
  handlers.submit({target: {closest: () => okForm}, preventDefault() {}});
  await drain();
  const saved = calls.find(c => c.method === "POST");
  assert.equal(saved.route, "host-options/group_tool_budget");
  assert.deepEqual(JSON.parse(JSON.stringify(saved.body.changes)), {group_max_tool_steps: 8});
  assert.match(root.innerHTML, /下一条群消息生效/);
});
