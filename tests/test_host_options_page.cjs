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
    qq_pre_reply_reaction: {
      enabled: false, picker_mode: "auto_jev", semantics_mode: "auto", channel_scope: "group_only",
      scope: "all", emoji_id: 212, clear_after_reply: true, turn_note_enabled: true,
    },
    forward_intake: {max_forwards: 4, max_nodes: 32, max_depth: 4, parse_nested: true},
    forward_bounds: {max_forwards: 4, max_nodes: 300, max_depth: 4},
    edit_tokens: {voice: "v".repeat(64), poke: "p".repeat(64), qq_pre_reply_reaction: "q".repeat(64), forward_intake: "f".repeat(64)},
    apply_modes: {voice: "restart_host", poke: "immediate", qq_pre_reply_reaction: "immediate", forward_intake: "immediate_next_input"},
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

test("qq_pre_reply_reaction panel renders all 8 fields, normalizes auto_jev->hybrid, enforces 1114111 bound, and keeps >=44px controls", async () => {
  assert.match(styles, /\.host-options-select\s*\{[^}]*min-height:\s*44px/);
  assert.match(styles, /\.host-options-number\s*\{[^}]*min-height:\s*44px/);
  assert.match(styles, /\.host-options-switch\s*\{[^}]*min-height:\s*44px/);

  const h = harness("pokePolicyWorkspace");
  h.page.mount({pokeRoot: h.root});
  await drain();

  const html = h.root.innerHTML;
  // All 8 fields rendered with matching data-wb-field anchors
  for (const field of [
    "enabled", "picker_mode", "semantics_mode", "channel_scope",
    "scope", "emoji_id", "clear_after_reply", "turn_note_enabled",
  ]) {
    assert.match(html, new RegExp(`data-wb-field="${field}"`), `missing field ${field}`);
  }
  // Legacy "auto_jev" from snapshot normalizes cleanly to "hybrid" selected
  assert.match(html, /<option value="hybrid"\s+selected>混合智能（Laya 门卫 \+ 向量选表情，推荐）<\/option>/);
  assert.match(html, /<option value="embedding"\s*>纯向量语义选表情<\/option>/);
  assert.match(html, /<option value="laya_only"\s*>仅 Laya 选表情<\/option>/);
  assert.match(html, /<option value="static"\s*>固定表情编号<\/option>/);
  assert.match(html, /自动区分（情感保留 \/ 思考撤回）/);
  assert.match(html, /始终作为情感表情保留/);
  assert.match(html, /仅作思考提示，回复后撤回/);
  assert.match(html, /仅群聊（推荐，防私聊协议不支持）/);
  assert.match(html, /群聊与私聊/);
  assert.match(html, /全部对话/);
  assert.match(html, /仅陪伴会话/);
  assert.match(html, /name="emoji_id" min="0" max="1114111" step="1"/);
  assert.match(html, /processing_ack/);
  assert.match(html, /告知主模型已保留的贴表情/);

  // searchEntries covers all 8 qq_pre_reply_reaction fields
  const reactionSearch = h.page.searchEntries().filter(item => item.group === "qq_pre_reply_reaction");
  assert.equal(reactionSearch.length, 8);

  // Save all 8 fields cleanly including Unicode emoji_id=128293 (🔥)
  const message = {textContent: "", hidden: true};
  const button = {disabled: false, textContent: "保存贴回应设置"};
  const controls = {
    enabled: {checked: true},
    picker_mode: {value: "embedding"},
    semantics_mode: {value: "emotional_keep"},
    channel_scope: {value: "all"},
    scope: {value: "companion"},
    emoji_id: {value: "128293"},
    clear_after_reply: {checked: false},
    turn_note_enabled: {checked: false},
  };
  const form = {
    dataset: {hostForm: "qq_pre_reply_reaction"},
    querySelector(selector) {
      const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
      return field ? controls[field] : selector.includes("button") ? button : message;
    },
  };
  h.handlers.submit({target: {closest: () => form}, preventDefault() {}});
  await drain();
  const saved = h.calls.find(call => call.method === "POST" && call.route === "host-options/qq_pre_reply_reaction");
  assert.ok(saved, "expected POST host-options/qq_pre_reply_reaction");
  assert.deepEqual(JSON.parse(JSON.stringify(saved.body.changes)), {
    enabled: true,
    picker_mode: "embedding",
    semantics_mode: "emotional_keep",
    channel_scope: "all",
    scope: "companion",
    emoji_id: 128293,
    clear_after_reply: false,
    turn_note_enabled: false,
  });

  // Validation rejects emoji_id > 1114111 (0x10FFFF)
  const postCountBefore = h.calls.filter(c => c.method === "POST").length;
  controls.emoji_id = {value: "1114112"};
  h.handlers.submit({target: {closest: () => form}, preventDefault() {}});
  await drain();
  assert.equal(h.calls.filter(c => c.method === "POST").length, postCountBefore);
  assert.match(message.textContent, /1114111/);
});
