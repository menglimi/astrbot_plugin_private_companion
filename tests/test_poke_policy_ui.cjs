"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..");
const HOST_OPTIONS_SRC = fs.readFileSync(path.join(ROOT, "pages/陪伴小屋/host-options-page.js"), "utf8");
const SEARCH_SRC = fs.readFileSync(path.join(ROOT, "pages/陪伴小屋/search-engine.js"), "utf8");

const flush = () => new Promise(resolve => setImmediate(resolve));
const drain = async (count = 8) => {for (let i = 0; i < count; i += 1) await flush();};

function createHostOptionsHarness() {
  const calls = [];
  const handlers = {};
  let snapshot = {
    voice_reply: {enabled: false, singsing_enabled: false, probability: 1, private_probability: -1, group_probability: -1},
    poke: {
      enabled: true,
      trigger_probability: 0.4,
      back_probability: 0.6,
      back_times: 2,
      model_reply_enabled: false,
      model_reply_probability: 0.3,
      context_reply_enabled: true,
      context_delay_seconds: 5,
      poke_response_mode: "independent",
      poke_decision_engine: "auto_jev",
      replies: ["在呢。"],
    },
    forward_intake: {max_forwards: 4, max_nodes: 32, max_depth: 4, parse_nested: true},
    forward_bounds: {max_forwards: 4, max_nodes: 300, max_depth: 4},
    edit_tokens: {voice: "v".repeat(64), poke: "p".repeat(64), forward_intake: "f".repeat(64)},
    apply_modes: {voice: "restart_host", poke: "immediate", forward_intake: "immediate_next_input"},
  };
  const bridge = {
    async apiGet(route) {
      calls.push({method: "GET", route});
      return {status: "ok", data: snapshot};
    },
    async apiPost(route, body) {
      calls.push({method: "POST", route, body});
      const group = route.split("/").at(-1);
      snapshot = {...snapshot, [group]: {...snapshot[group], ...body.changes}};
      return {status: "ok", data: {...snapshot, saved: true, apply_mode: snapshot.apply_modes[group]}};
    },
  };
  const window = {CompanionProduct: {bridgeNow: () => bridge}};
  const context = vm.createContext({window, setTimeout, clearTimeout});
  vm.runInContext(HOST_OPTIONS_SRC, context);
  const root = {
    id: "pokePolicyWorkspace",
    dataset: {},
    innerHTML: "",
    addEventListener(type, handler) {handlers[type] = handler;},
    removeEventListener(type) {delete handlers[type];},
  };
  return {page: window.CompanionHostOptionsPage, root, handlers, calls};
}

test("host-options poke UI exposes decoupled mode, smart decision engine, and accurate copy", async () => {
  const h = createHostOptionsHarness();
  h.page.mount({pokeRoot: h.root});
  await drain();

  assert.match(h.root.innerHTML, /戳一戳响应模式/);
  assert.match(h.root.innerHTML, /独立判定回复与回戳/);
  assert.match(h.root.innerHTML, /权重随机池/);
  assert.match(h.root.innerHTML, /仅回复后再回戳/);
  assert.match(h.root.innerHTML, /name="poke_response_mode"/);

  assert.match(h.root.innerHTML, /戳一戳智能决策引擎/);
  assert.match(h.root.innerHTML, /自动优先 Laya JEV/);
  assert.match(h.root.innerHTML, /轻量 LLM 辅助/);
  assert.match(h.root.innerHTML, /仅概率规则/);
  assert.match(h.root.innerHTML, /name="poke_decision_engine"/);

  // Old misleading copy ("决定回复后是否再戳回去") must be replaced.
  assert.doesNotMatch(h.root.innerHTML, /决定回复后是否再戳回去/);
  assert.match(h.root.innerHTML, /仅回戳不发文字/);

  // Save both new selects cleanly.
  const message = {textContent: "", hidden: true};
  const button = {disabled: false, textContent: "保存戳一戳设置"};
  const controls = {
    enabled: {checked: true},
    poke_response_mode: {value: "weighted_pool"},
    poke_decision_engine: {value: "llm"},
    trigger_probability: {value: "40"},
    back_probability: {value: "60"},
    back_times: {value: "2"},
    model_reply_enabled: {checked: false},
    model_reply_probability: {value: "30"},
    context_reply_enabled: {checked: true},
    context_delay_seconds: {value: "5"},
    replies: {value: "在呢。"},
  };
  const form = {
    dataset: {hostForm: "poke"},
    querySelector(selector) {
      const field = selector.match(/^\[name="(.+)"\]$/)?.[1];
      return field ? controls[field] : selector.includes("button") ? button : message;
    },
  };
  h.handlers.submit({target: {closest: () => form}, preventDefault() {}});
  await drain();

  const saved = h.calls.find(call => call.method === "POST");
  assert.equal(saved.route, "host-options/poke");
  assert.equal(saved.body.changes.poke_response_mode, "weighted_pool");
  assert.equal(saved.body.changes.poke_decision_engine, "llm");
  assert.match(h.root.innerHTML, /value="weighted_pool" selected/);
  assert.match(h.root.innerHTML, /value="llm" selected/);
});

test("global search indexes poke_response_mode and poke_decision_engine to #pokePolicyWorkspace", () => {
  const window = {};
  const ctx = vm.createContext({window});
  vm.runInContext(HOST_OPTIONS_SRC, ctx);
  vm.runInContext(SEARCH_SRC, ctx);

  const entries = window.CompanionHostOptionsPage.searchEntries().filter(e => e.group === "poke");
  const modeEntry = entries.find(e => e.field === "poke_response_mode");
  const engineEntry = entries.find(e => e.field === "poke_decision_engine");
  assert.equal(modeEntry?.label, "戳一戳响应模式");
  assert.equal(engineEntry?.label, "戳一戳智能决策引擎");

  const registry = window.CompanionSearchRegistry;
  for (const field of ["poke_response_mode", "poke_decision_engine"]) {
    const loc = registry.pluginConfigLocation({section: "poke", field, path: `poke.${field}`});
    assert.equal(loc.root, "#pokePolicyWorkspace");
    assert.equal(loc.targetField, field);
  }

  const engine = window.CompanionSearchEngine;
  const prepared = engine.prepare(entries, {
    getTitle: item => item.label,
    getDesc: item => item.help || "",
    getKey: item => item.field,
    getAliases: item => item.aliases || [],
    getGroup: item => `${item.groupTitle || ""} ${item.sectionTitle || ""}`.trim(),
  });
  const r1 = engine.search(prepared, "戳一戳响应模式");
  assert.equal(r1[0]?.item?.field, "poke_response_mode");

  const r2 = engine.search(prepared, "戳一戳智能决策引擎");
  assert.equal(r2[0]?.item?.field, "poke_decision_engine");

  const r3 = engine.search(prepared, "纯回戳");
  assert.ok(r3.slice(0, 3).some(hit => hit.item.field === "poke_response_mode"));

  const r4 = engine.search(prepared, "Laya JEV");
  assert.equal(r4[0]?.item?.field, "poke_decision_engine");
});
