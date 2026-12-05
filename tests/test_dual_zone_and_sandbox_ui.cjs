/* Node CJS verification suite for Dual-Zone Prompts bridge contract & Persona Sandbox UI. */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const COTTAGE = path.join(ROOT, "pages", "陪伴小屋");

function makeFakeElement() {
  const listeners = new Map();
  return {
    innerHTML: "",
    isConnected: true,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter(f => f !== fn));
    },
    dispatch(type, event) {
      for (const fn of listeners.get(type) || []) fn(event);
    },
  };
}

async function flush(times = 5) {
  for (let i = 0; i < times; i++) {
    await new Promise(resolve => setImmediate(resolve));
  }
}

async function testMaintenanceSystemPromptsStrictBridgeZeroLeadingSlash() {
  const maintCode = fs.readFileSync(path.join(COTTAGE, "maintenance-page.js"), "utf8");
  const bridgeRequests = [];
  const PREFIX = "/astrbot_plugin_private_companion/";

  const product = {
    relative(p) {
      assert.ok(p.startsWith(PREFIX), "relative() requires plugin prefix: " + p);
      return p.slice(PREFIX.length);
    },
    connection: () => ({state: "connected"}),
    directory: () => ({targets: []}),
    role: () => ({
      role_id: "role-1",
      config_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/config",
      model_api: "/astrbot_plugin_private_companion/targets/t1/roles/role-1/models",
    }),
    roleLabel: () => "测试角色",
    bridgeNow: () => ({
      apiGet: async endpoint => {
        assert.equal(String(endpoint).startsWith("/"), false, "bridge.apiGet must not have leading '/': " + endpoint);
        return {
          status: "ok",
          data: {
            generated_at: "2026-12-06T10:00:00Z",
            summary: {calls: 0, total_tokens: 0, failures: 0},
            totals: {calls: 0, tokens: 0},
            history: [],
            daily: [],
            windows: {},
          },
        };
      },
      apiPost: async endpoint => {
        assert.equal(String(endpoint).startsWith("/"), false, "bridge.apiPost must not have leading '/': " + endpoint);
        return {status: "ok", data: {}};
      },
    }),
    request: async (method, endpoint, payload) => {
      // STRICT AstrBot Plugin Bridge contract: leading "/" MUST FAIL!
      if (String(endpoint).startsWith("/")) {
        throw new Error("Plugin bridge endpoint is invalid: leading slash in " + endpoint);
      }
      bridgeRequests.push({method, endpoint, payload});
      if (method === "GET" && endpoint === "targets/t1/roles/role-1/config") {
        return {
          sections: {
            "system.prompts": {
              edit_token: "tok-sp-1",
              fields: {
                contact_compose: {
                  default: "默认主动联系正文",
                  prompt: {
                    key: "contact_compose",
                    label: "单阶段主动联系",
                    group: "主动联系",
                    description: "管理主动联系表达",
                    risk: "仅影响表达风格",
                    can_disable: true,
                    locked_protocol: '{"decision":"send|skip"}',
                  },
                },
              },
              settings: {
                contact_compose: "默认主动联系正文",
              },
            },
          },
        };
      }
      if (method === "POST" && endpoint === "targets/t1/roles/role-1/config/configure") {
        return {saved: true};
      }
      if (method === "GET" && endpoint.includes("usage")) {
        return {
          generated_at: "2026-12-06T10:00:00Z",
          totals: {calls: 0, tokens: 0},
          history: [],
          daily: [],
          windows: {},
        };
      }
      return {generated_at: "2026-12-06T10:00:00Z", totals: {}, history: [], daily: []};
    },
  };

  const timers = new Map();
  let timerId = 0;
  const doc = {
    body: {classList: {contains: () => false}},
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  const win = {
    document: doc,
    CompanionProduct: product,
    setTimeout: (fn, delay = 0) => {
      const id = ++timerId;
      timers.set(id, {fn, delay: Number(delay) || 0});
      return id;
    },
    clearTimeout: id => { timers.delete(id); },
    addEventListener() {},
    removeEventListener() {},
  };
  const ctx = vm.createContext({
    window: win,
    document: doc,
    globalThis: win,
    console,
    setTimeout: win.setTimeout,
    clearTimeout: win.clearTimeout,
    URLSearchParams,
    Intl,
    Date,
    Math,
    JSON,
    Object,
    Array,
    Map,
    Set,
    Number,
    String,
    Boolean,
    Promise,
    RegExp,
    encodeURIComponent,
  });
  win.window = win;
  vm.runInContext(maintCode, ctx, {filename: "maintenance-page.js"});

  const host = makeFakeElement();
  win.CompanionMaintenancePage.mount(host, {activeView: "system-prompts"});
  await flush(10);
  // Drain zero-delay scheduled timers (e.g. loadSystemPrompts) without firing API timeout guards
  for (const [id, entry] of [...timers.entries()]) {
    if (entry.delay === 0 && typeof entry.fn === "function") {
      timers.delete(id);
      await entry.fn();
    }
  }
  await flush(10);

  const getCall = bridgeRequests.find(r => r.method === "GET" && r.endpoint === "targets/t1/roles/role-1/config");
  assert.ok(getCall, "system.prompts GET must use plugin-relative path without leading '/'");
  assert.match(host.innerHTML, /data-dual-zone-locked-protocol/);
  assert.match(host.innerHTML, /二区 · 程序锁定输出协议（只读）/);

  // Simulate editing draft and saving -> POST must also have ZERO leading '/'!
  host.dispatch("input", {
    target: {
      matches: sel => sel === "[data-system-prompt-draft]",
      value: "自定义温柔主动联系风格",
    },
  });
  host.dispatch("click", {
    target: {
      closest: sel => (sel === "[data-system-prompt-save]" ? {} : null),
    },
  });
  await flush();
  const postCall = bridgeRequests.find(r => r.method === "POST" && r.endpoint === "targets/t1/roles/role-1/config/configure");
  assert.ok(postCall, "system.prompts POST configure must use plugin-relative path without leading '/'");
  assert.equal(postCall.payload.changes.contact_compose, "自定义温柔主动联系风格");

  win.CompanionMaintenancePage.unmount();
}

async function testSoulSandboxVariantARaceAndLocalization() {
  const panel = require(path.join(COTTAGE, "soul-sandbox-panel.js"));

  // Safe conversation key encoding handles "||"
  const ck = panel.encodeConvKey("qq:FriendMessage:a||b", "c||1");
  assert.deepEqual(panel.decodeConvKey(ck), {umo: "qq:FriendMessage:a||b", cid: "c||1"});

  // Pure markup rendering: clean Chinese, zero raw English jargon, XSS escaped
  const html = panel.renderComparisonMarkup({
    history_turns: 2,
    variant_a: {label: "方案 A · 当前角色已保存配置（1 项自定义）", system_hash_short: "aaaa1111", total_chars: 900, estimated_tokens: 520, system_tokens: 450, user_tokens: 70, full_text: "<script>alert(1)</script>"},
    variant_b: {label: "方案 B · 候选提示词", system_hash_short: "aaaa1111", total_chars: 900, estimated_tokens: 520, system_tokens: 450, user_tokens: 70, full_text: "hello"},
    diff: {
      token_delta: 0,
      token_delta_pct: 0,
      kv_cache_status: "preserved",
      kv_cache_summary: "系统稳定前缀完全一致，KV 提示词缓存可直接命中复用。",
      changed_blocks: [],
      diff_lines: [],
    },
  }, {deliveries_sent: 0, variant_a_summary: "方案 A 就绪", variant_b_summary: "方案 B 就绪"});

  assert.match(html, /前缀完全命中/);
  assert.match(html, /静态拼装演练已完成/);
  assert.match(html, /线上历史零改动/);
  assert.doesNotMatch(html, /<script>/);
  assert.doesNotMatch(html, /live_history_untouched|deliveries_sent = 0/);

  // Interactive mount: reads role's saved system.prompts -> sends variant_a_prompts + handles concurrent scene switches!
  const calls = [];
  const pendingCompare = [];
  global.CompanionProduct = {
    relative: p => p.replace(/^\/astrbot_plugin_private_companion\//, ""),
    role: () => ({config_api: "/astrbot_plugin_private_companion/targets/t1/roles/r1/config"}),
    async request(method, reqPath, payload) {
      assert.equal(reqPath.startsWith("/"), false, "bridge path must not start with '/': " + reqPath);
      calls.push({method, reqPath, payload});
      if (reqPath === "soul-sandbox/presets") {
        return {
          presets: [{id: "director_compact", label: "精简导演版"}],
          scenes: [{key: "contact", label: "主动联系 · 单阶段"}, {key: "reply", label: "普通聊天"}],
          conversations: [{umo: "qq:FriendMessage:1", cid: "c1", title: "测试会话", message_count: 3}],
          editable_items: [
            {key: "contact_compose", label: "单阶段主动联系", group: "主动联系"},
            {key: "reply_style", label: "自然表达", group: "普通聊天"},
          ],
          scene_override_keys: {
            contact: ["contact_compose"],
            reply: ["reply_style"],
          },
        };
      }
      if (reqPath === "targets/t1/roles/r1/config") {
        return {
          sections: {
            "system.prompts": {
              fields: {
                contact_compose: {default: "默认主动联系"},
                reply_style: {default: "默认回复风格"},
              },
              settings: {
                contact_compose: "角色已保存的自定义主动联系提示词",
                reply_style: "默认回复风格",
              },
            },
          },
        };
      }
      if (reqPath === "soul-sandbox/compare") {
        return new Promise((resolve, reject) => {
          pendingCompare.push({payload, resolve, reject});
        });
      }
      throw new Error("unexpected path: " + reqPath);
    },
  };

  const host = makeFakeElement();
  panel.mount(host);
  await flush();

  // First compare MUST include saved variant_a_prompts!
  assert.equal(pendingCompare.length, 1);
  assert.equal(
    pendingCompare[0].payload.variant_a_prompts.contact_compose,
    "角色已保存的自定义主动联系提示词",
  );
  assert.match(host.innerHTML, /含 1 项自定义修改/);

  // Switch scene to "reply" while first compare is STILL in flight -> MUST NOT be dropped & auto-aligns overrideKey!
  host.dispatch("change", {target: {matches: sel => sel === "[data-sandbox-scene]", value: "reply"}});
  await flush();
  assert.equal(pendingCompare.length, 2, "scene switch while loading must not be dropped");
  assert.equal(pendingCompare[1].payload.scene_key, "reply");

  // Resolve newer (#2) first, then stale (#1) late -> UI must keep #2!
  pendingCompare[1].resolve({
    history_turns: 0,
    variant_a: {label: "方案 A", system_hash_short: "2222", total_chars: 200, estimated_tokens: 100, system_tokens: 90, user_tokens: 10, full_text: "普通聊天最新结果"},
    variant_b: {label: "方案 B", system_hash_short: "3333", total_chars: 180, estimated_tokens: 90, system_tokens: 80, user_tokens: 10, full_text: "普通聊天候选"},
    diff: {token_delta: -10, token_delta_pct: -10, kv_cache_status: "prefix_changed", kv_cache_summary: "前缀变化", changed_blocks: [], diff_lines: []},
  });
  await flush();
  assert.match(host.innerHTML, /普通聊天最新结果/);

  pendingCompare[0].resolve({
    history_turns: 0,
    variant_a: {label: "方案 A", system_hash_short: "1111", total_chars: 200, estimated_tokens: 100, system_tokens: 90, user_tokens: 10, full_text: "过期主动联系结果"},
    variant_b: {label: "方案 B", system_hash_short: "1111", total_chars: 200, estimated_tokens: 100, system_tokens: 90, user_tokens: 10, full_text: "过期主动联系候选"},
    diff: {token_delta: 0, token_delta_pct: 0, kv_cache_status: "preserved", kv_cache_summary: "一致", changed_blocks: [], diff_lines: []},
  });
  await flush();
  assert.match(host.innerHTML, /普通聊天最新结果/);
  assert.doesNotMatch(host.innerHTML, /过期主动联系结果/);

  // Unmount cleanly
  panel.unmount();
}

function testStaticContracts() {
  const js = fs.readFileSync(path.join(COTTAGE, "soul-sandbox-panel.js"), "utf8");
  const indexHtml = fs.readFileSync(path.join(COTTAGE, "index.html"), "utf8");
  const productJs = fs.readFileSync(path.join(COTTAGE, "product-page.js"), "utf8");

  assert.doesNotMatch(js, /live_history_untouched|deliveries_sent = 0|Soul A\/B Playground/);
  assert.doesNotMatch(js, /\bv7\b/i);
  assert.match(indexHtml, /soul-sandbox-panel\.js\?v=[0-9a-f]{12}/);
  assert.match(productJs, /soul_sandbox_request_invalid:/);
  assert.match(productJs, /soul_sandbox_compare_failed:/);
}

async function main() {
  await testMaintenanceSystemPromptsStrictBridgeZeroLeadingSlash();
  await testSoulSandboxVariantARaceAndLocalization();
  testStaticContracts();
  console.log("ALL Dual-Zone Prompts & Persona Sandbox UI CJS tests passed!");
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
