"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const flush = () => new Promise(resolve => setImmediate(resolve));

/* Proper JS lexer scan for uninterpolated `${...}` inside single/double quotes. */
function findQuotedTemplateBugs(filePath) {
  const code = fs.readFileSync(filePath, "utf8");
  const hits = [];
  let line = 1, i = 0, state = "code";
  const tplStack = [];
  let strQuote = "", strStartLine = 1, strBuf = "";
  const prevNonWs = idx => {
    for (let k = idx - 1; k >= 0; k--) {
      if (!/\s/.test(code[k])) return code[k];
    }
    return "";
  };
  while (i < code.length) {
    const ch = code[i], next = code[i + 1];
    if (ch === "\n") line++;
    if (state === "code") {
      if (ch === "/" && next === "/") { state = "line_comment"; i += 2; continue; }
      if (ch === "/" && next === "*") { state = "block_comment"; i += 2; continue; }
      if (ch === "'" || ch === '"') {
        state = "string"; strQuote = ch; strStartLine = line; strBuf = ""; i++; continue;
      }
      if (ch === "`") { state = "template"; i++; continue; }
      if (ch === "}" && tplStack.length) {
        const top = tplStack[tplStack.length - 1];
        if (top.braces === 0) { tplStack.pop(); state = "template"; i++; continue; }
        top.braces--; i++; continue;
      }
      if (ch === "{" && tplStack.length) { tplStack[tplStack.length - 1].braces++; i++; continue; }
      if (ch === "/") {
        const p = prevNonWs(i);
        if (!p || "([{:;,=!?&|+-*~%^<>".includes(p)) {
          state = "regex"; i++; continue;
        }
      }
      i++;
    } else if (state === "line_comment") {
      if (ch === "\n") state = "code";
      i++;
    } else if (state === "block_comment") {
      if (ch === "*" && next === "/") { state = "code"; i += 2; continue; }
      i++;
    } else if (state === "regex") {
      if (ch === "\\") { i += 2; continue; }
      if (ch === "[") { state = "regex_class"; i++; continue; }
      if (ch === "/") { state = "code"; i++; continue; }
      if (ch === "\n") { state = "code"; i++; continue; }
      i++;
    } else if (state === "regex_class") {
      if (ch === "\\") { i += 2; continue; }
      if (ch === "]") { state = "regex"; i++; continue; }
      i++;
    } else if (state === "string") {
      if (ch === "\\") { strBuf += ch + (next || ""); i += 2; continue; }
      if (ch === strQuote) {
        if (/\$\{[A-Za-z_$][\w$.?()\[\]]*\}/.test(strBuf)) {
          hits.push({line: strStartLine, text: strBuf});
        }
        state = "code"; i++; continue;
      }
      strBuf += ch; i++;
    } else if (state === "template") {
      if (ch === "\\") { i += 2; continue; }
      if (ch === "`") { state = "code"; i++; continue; }
      if (ch === "$" && next === "{") {
        tplStack.push({braces: 0});
        state = "code";
        i += 2;
        continue;
      }
      i++;
    }
  }
  return hits;
}

function collectJsFiles(dir, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, {withFileTypes: true})) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (["assets", "workspace-bundles", "workspaces", "node_modules"].includes(entry.name)) continue;
      collectJsFiles(full, out);
    } else if (entry.name.endsWith(".js") && !entry.name.endsWith(".min.js")) {
      out.push(full);
    }
  }
  return out;
}

test("全站前端 JS 零双引号/单引号未插值 ${...} 模板字面量缺陷", () => {
  const files = [
    ...collectJsFiles(path.join(ROOT, "pages")),
    ...collectJsFiles(path.join(ROOT, "astrbot_host", "native_extensions")),
  ];
  assert.ok(files.length > 20, `expected >20 frontend js files, got ${files.length}`);
  const bugs = [];
  for (const file of files) {
    for (const hit of findQuotedTemplateBugs(file)) {
      bugs.push(`${path.relative(ROOT, file)}:${hit.line}: ${hit.text}`);
    }
  }
  assert.deepEqual(bugs, [], `found uninterpolated quoted template strings:\n${bugs.join("\n")}`);
});

test("models-page 渲染策略下拉真实规则条数、路由真相条，并支持一键暂停全部分流", async () => {
  const workbenchSrc = fs.readFileSync(path.join(PAGE_DIR, "workbench-page.js"), "utf8");
  const modelsSrc = fs.readFileSync(path.join(PAGE_DIR, "models-page.js"), "utf8");
  const TOKEN = "a".repeat(64);
  const peakRules = [
    {id: "peak-1", enabled: true, keywords: [], match_mode: "contains", keyword_logic: "any", priority: 10,
      provider_id: "cheap", model: "", time_window: {timezone: "Asia/Shanghai", start: "09:00", end: "12:00", weekdays: [0,1,2,3,4,5,6], workdays_only: true}},
    {id: "kw-1", enabled: true, keywords: ["写代码"], match_mode: "contains", keyword_logic: "any", priority: 5,
      provider_id: "coder", model: ""},
  ];
  const makeFields = (rules) => ({
    provider: {value: "primary", inherited_value: "primary", source: "role", inherited_source: "installation", explicit: false},
    fallback: {value: "cheap", inherited_value: "cheap", source: "role", inherited_source: "installation", explicit: false},
    prompt: {value: "", inherited_value: "", source: "default", inherited_source: "default", explicit: false},
    max_output_tokens: {value: 4096, inherited_value: 4096, source: "role", inherited_source: "installation", explicit: false},
    timeout_seconds: {value: 60, inherited_value: 60, source: "default", inherited_source: "default", explicit: false},
    replacement_rules: {value: JSON.stringify(rules), inherited_value: "[]", source: "role", inherited_source: "default", explicit: true},
    fallback_on_refusal: {value: false, inherited_value: false, source: "default", inherited_source: "default", explicit: false},
    refusal_terms: {value: "", inherited_value: "", source: "default", inherited_source: "default", explicit: false},
    replacement_scope: {value: "all", inherited_value: "all", source: "default", inherited_source: "default", explicit: false},
  });
  let currentRules = peakRules;
  const posts = [];
  const bridge = {
    apiGet: async (route) => {
      if (route === "model" || route.includes("status")) {
        return {
          status: "ok",
          data: {
            configuration_layer: "role",
            host_state: "running",
            host_route: {provider: "primary", model: "gpt-main"},
            global_defaults: {provider_id: "primary", effective_provider_id: "primary", effective_fallback_provider_ids: ["cheap"], editable: true},
            providers: [
              {id: "primary", capabilities: ["text"], max_output_tokens: 8192, model: "gpt-main"},
              {id: "cheap", capabilities: ["text"], max_output_tokens: 8192, model: "gpt-mini"},
              {id: "coder", capabilities: ["text"], max_output_tokens: 8192, model: "gpt-code"},
            ],
            tasks: [{
              kind: "conversation.reply", lane: "foreground", capabilities: ["text"],
              edit_token: TOKEN, application_state: "applied", fields: makeFields(currentRules),
            }],
            routing_truth: {
              local_time: "10:15",
              cn_calendar: {kind: "workday", label: "中国工作日", is_workday: true},
              main_conversation: {provider_id: "primary", model: "gpt-main", source: "host_conversation"},
              background_default: {provider_id: "primary", effective_provider_id: "primary", fallback_provider_ids: ["cheap"], source_layer: "installation"},
              time_rules_total: 1, time_rules_enabled: 1, time_rules_paused: 0,
              layers_with_rules: [{layer: "role", label: "角色默认", task_count: 1, rule_count: 2, time_rule_count: 1}],
              active_time_hits: [{
                kind: "conversation.reply", rule_id: "peak-1", provider_id: "cheap", model: "",
                source_layer: "role", source_label: "角色默认", workdays_only: true,
                window: "09:00-12:00", reason: "中国工作日高峰时段命中（09:00-12:00）",
              }],
            },
          },
        };
      }
      return {status: "ok", data: {}};
    },
    apiPost: async (route, values) => {
      posts.push({route, values});
      if (values?.changes?.replacement_rules) {
        currentRules = JSON.parse(values.changes.replacement_rules);
      }
      return {
        status: "ok",
        data: {
          replayed: false,
          task: {
            kind: "conversation.reply", lane: "foreground", capabilities: ["text"],
            edit_token: "b".repeat(64), application_state: "applied", fields: makeFields(currentRules),
          },
        },
      };
    },
  };
  const listeners = new Map();
  const root = {
    isConnected: true, innerHTML: "",
    addEventListener: (type, fn) => listeners.set(type, fn),
    removeEventListener: (type) => listeners.delete(type),
    querySelector: () => null, querySelectorAll: () => [],
  };
  const window = {
    CompanionProduct: {
      hosted: () => true,
      role: () => ({model_api: "/astrbot_plugin_private_companion/model"}),
      identity: () => ({installation_id: "inst", operator_id: "op"}),
      bridgeNow: () => bridge,
      bridgeFor: async () => bridge,
    },
    AstrBotPluginPage: bridge,
    sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    crypto: {randomUUID: () => "op-" + posts.length},
  };
  vm.runInNewContext(workbenchSrc, {window, setTimeout, clearTimeout});
  vm.runInNewContext(modelsSrc, {window, crypto: window.crypto, AbortController, setTimeout, clearTimeout});
  window.CompanionModelsPage.mount(root, {sub: "pol"});
  await flush(); await flush();

  // 1. Policy dropdown must interpolate rule count (zero literal `${count}`).
  assert.ok(!root.innerHTML.includes("${count}"), "policy dropdown must not contain literal ${count}");
  assert.match(root.innerHTML, /· 2 条规则/);

  // 2. Routing truth banner renders live hit + source layer + one-click pause button.
  assert.match(root.innerHTML, /data-routing-truth/);
  assert.match(root.innerHTML, /中国工作日高峰时段命中（09:00-12:00）/);
  assert.match(root.innerHTML, /角色默认/);
  assert.match(root.innerHTML, /data-truth-pause-all/);

  // 3. Clicking one-click pause persists disabled pure-time rule & switches to resume button.
  listeners.get("click")({
    target: {closest: sel => (sel === "[data-truth-pause-all]" ? {dataset: {}} : null)},
  });
  await flush(); await flush(); await flush();
  assert.equal(posts.length, 1);
  const savedRules = JSON.parse(posts[0].values.changes.replacement_rules);
  assert.equal(savedRules.find(r => r.id === "peak-1").enabled, false);
  assert.equal(savedRules.find(r => r.id === "kw-1").enabled, true, "keyword rule must stay enabled");
  assert.match(root.innerHTML, /data-truth-resume-all/);
  assert.match(root.innerHTML, /一键恢复全部分流/);
  window.CompanionModelsPage.unmount();
});

test("self-relationship 收到服务端 field_errors 时精准标红出错字段并保留其他草稿", async () => {
  const src = fs.readFileSync(path.join(PAGE_DIR, "self-relationship.js"), "utf8");
  const listeners = new Map();
  const root = {
    isConnected: true, innerHTML: "",
    addEventListener: (type, fn) => listeners.set(type, fn),
    querySelector: () => null, querySelectorAll: () => [],
  };
  const person = {
    subject_id: "sub-1", platform: "aiocqhttp", bot_id: "bot-1",
    account_id: "bot-1", role_id: "role-1", private_target: true,
    identity_tier: "core", settings_available: true, display_name: "核心用户",
  };
  const window = {
    CompanionWorkbench: {scopeHintMarkup: () => "", scopeHintClick: () => false, scopeHintReset() {}, scopeHintKeydown() {}},
    CompanionProduct: {
      role: () => ({role_id: "role-1", name: "林小满"}),
      roleTarget: () => ({bot_id: "bot-1"}),
      roleLabel: () => "林小满",
      platformLabel: () => "OneBot",
      errorLabel: code => code,
      acquaintanceDirectory: async () => ({persons: [person]}),
      request: async (method) => {
        if (method === "GET") {
          return {
            sections: {
              profile: {edit_token: "t".repeat(64), settings: {default_nickname: "", role_relation: ""}},
              contact: null,
            },
          };
        }
        const err = new Error("relationship_profile_configuration_invalid");
        err.code = "relationship_profile_configuration_invalid";
        err.confirmed = true;
        err.details = {field_errors: {default_nickname: "对用户的称呼最多填写 100 个字（当前 120 字）"}};
        throw err;
      },
    },
    crypto: {randomUUID: () => "rel-op-1"},
  };
  const document = {addEventListener() {}};
  vm.runInNewContext(src, {window, document, Promise, setTimeout, clearTimeout});
  window.CompanionSelfRelationship.mount(root);
  await flush(); await flush();

  // Edit two fields; save fails on default_nickname only.
  listeners.get("input")({
    target: {
      dataset: {selfRelationshipField: "default_nickname"},
      value: "长".repeat(120),
      closest: sel => (sel === "[data-self-relationship-field]" ? {dataset: {selfRelationshipField: "default_nickname"}, value: "长".repeat(120)} : null),
    },
  });
  listeners.get("input")({
    target: {
      dataset: {selfRelationshipField: "role_relation"},
      value: "最好的搭档",
      closest: sel => (sel === "[data-self-relationship-field]" ? {dataset: {selfRelationshipField: "role_relation"}, value: "最好的搭档"} : null),
    },
  });
  listeners.get("click")({
    target: {closest: sel => (sel === "[data-self-relationship-action]" ? {dataset: {selfRelationshipAction: "save"}} : null)},
  });
  await flush(); await flush();

  assert.match(root.innerHTML, /self-relationship-field[^"]*is-invalid/);
  assert.match(root.innerHTML, /对用户的称呼最多填写 100 个字/);
  assert.match(root.innerHTML, /最好的搭档/, "unrelated valid user input must be preserved");
});

test("shell.railHTML 在精简私聊视图下无损折叠群聊与高阶分区，默认保持完整视图", () => {
  const src = fs.readFileSync(path.join(PAGE_DIR, "shell.js"), "utf8");
  const window = {};
  vm.runInNewContext(src, {window, document: {}, console});
  const shell = window.CompanionShell;

  const fullHtml = shell.railHTML();
  assert.match(fullHtml, /data-shell-section="decision"/);
  assert.match(fullHtml, /data-shell-section="phone"/);
  assert.match(fullHtml, /data-shell-section="models"/);

  const simpleHtml = shell.railHTML({simplePrivate: true});
  for (const hidden of shell.SIMPLE_PRIVATE_HIDDEN_SECTIONS) {
    assert.ok(!simpleHtml.includes(`data-shell-section="${hidden}"`), `${hidden} must be hidden in simple private view`);
  }
  for (const kept of ["identity", "contact", "memory", "models", "maintenance", "expression", "governance", "setup", "appearance", "host", "data"]) {
    assert.ok(simpleHtml.includes(`data-shell-section="${kept}"`), `${kept} must remain visible in simple private view`);
  }
});

test("state-page 渲染 4 态全站能力健康矩阵，点击卡片精准跳转到对应配置锚点", async () => {
  const src = fs.readFileSync(path.join(PAGE_DIR, "state-page.js"), "utf8");
  const navigated = [];
  const listeners = new Map();
  const targets = [{
    target_id: "selected", bot_id: "bot-1", scope_kind: "private",
    roles: [{role_id: "role-1", state_api: "/astrbot_plugin_private_companion/state/selected"}],
  }];
  const status = {
    state: {values: {energy: 82}},
    settings: {enabled: true, energy_enabled: true},
    sleep_schedule: {},
    capability_health: {
      total: 4,
      counts: {ready: 1, attention: 1, disabled: 1, unconfigured: 1},
      items: [
        {id: "platform", label: "平台连接", icon: "plug-zap", state: "ready", state_label: "已就绪", summary: "已连接", hint: "查看账号", route: {section: "manage", tab: "host", subtab: ""}},
        {id: "text_model", label: "通用文本模型", icon: "cpu", state: "attention", state_label: "需关注", summary: "模型未加载", hint: "去替换", route: {section: "manage", tab: "models", subtab: ""}},
        {id: "voice", label: "语音合成 TTS", icon: "volume-2", state: "disabled", state_label: "未启用", summary: "未开启", hint: "去开启", route: {section: "manage", tab: "models", subtab: "voice"}},
        {id: "memory_companion", label: "长期记忆搭档", icon: "orbit", state: "unconfigured", state_label: "待配置", summary: "待安装", hint: "去了解", route: {section: "manage", tab: "memory", subtab: ""}},
      ],
    },
  };
  const bridge = {
    ready: async () => ({pluginName: "astrbot_plugin_private_companion"}),
    apiGet: async () => ({status: "ok", data: status}),
  };
  const window = {
    navigate: (...args) => navigated.push(args),
    CompanionProduct: {
      hosted: () => true, scopeKey: () => "private:role-1", bridgeNow: () => bridge,
      directory: () => ({installation_id: "inst", operator_id: "op", targets}),
      selection: () => ({target_id: "selected", bot_id: "bot-1", role_id: "role-1"}),
      roleTarget: () => targets[0],
    },
    CompanionStateEditor: {
      create: () => ({setScope() {}, setStatus() {}, invalidate() {}, markup: () => "", destroy() {}, discardIfPristine: () => true, interacting: false}),
    },
  };
  const document = {addEventListener() {}, querySelector: () => null, body: {classList: {toggle() {}}}, hidden: false};
  const root = {
    isConnected: true, innerHTML: "",
    addEventListener: (type, fn) => listeners.set(type, fn),
    removeEventListener: (type) => listeners.delete(type),
    querySelector: () => null, querySelectorAll: () => [], contains: () => false,
  };
  vm.runInNewContext(src, {window, document, Promise, Intl, Date, console, setTimeout: () => 1, clearTimeout() {}});
  await window.CompanionStatePage.mount(root, {section: "state"});

  assert.match(root.innerHTML, /data-capability-health-matrix/);
  assert.match(root.innerHTML, /已就绪 <b>1<\/b>/);
  assert.match(root.innerHTML, /需关注 <b>1<\/b>/);
  assert.match(root.innerHTML, /未启用 <b>1<\/b>/);
  assert.match(root.innerHTML, /待配置 <b>1<\/b>/);

  listeners.get("click")({
    target: {
      closest: sel => (sel === "[data-cap-section]"
        ? {dataset: {capSection: "manage", capTab: "models", capSubtab: "voice"}}
        : null),
    },
  });
  assert.deepEqual(navigated, [["manage", "models", "voice"]]);
  window.CompanionStatePage.unmount();
});

test("setup-guide 不把控制字段误算为已保存，并对空档案弹出站内确认防假完成", async () => {
  const src = fs.readFileSync(path.join(PAGE_DIR, "setup-guide.js"), "utf8");
  const listeners = new Map();
  const posts = [];
  const confirms = [];
  let confirmAnswer = false;
  const root = {
    isConnected: true, innerHTML: "",
    addEventListener: (type, fn) => listeners.set(type, fn),
    removeEventListener: (type) => listeners.delete(type),
    querySelector: () => null, querySelectorAll: () => [],
  };
  const window = {
    CompanionConfirm: async (opts) => { confirms.push(opts); return confirmAnswer; },
    CompanionProduct: {
      hosted: () => true,
      errorLabel: code => code,
      request: async (method, route, body) => {
        if (method === "GET" && route === "setup/status") {
          return {
            step: "knowledge", ready: false, prepared: true, binding_confirmed: true,
            completed: ["binding", "model"], skipped: [],
            binding: {persona_id: "测试人格", platform_id: "aiocqhttp", account_id: "bot-1", participant_id: "u-1"},
          };
        }
        if (method === "GET" && route === "setup/profile") {
          return {
            role_profile: {
              edit_token: "e".repeat(64),
              settings: {
                name: "",
                main_companion_subject: "u-1",
                expression_private_source_mode: "owner",
                expression_private_source_subject_ids: "[]",
                expression_private_application_mode: "all",
                expression_private_application_subject_ids: "[]",
              },
            },
            relationship_profile: {edit_token: "f".repeat(64), settings: {default_nickname: ""}},
          };
        }
        if (method === "POST" && route === "setup/complete") {
          posts.push(body);
          return {step: "relationships", completed: ["binding", "model"], skipped: ["knowledge"]};
        }
        return {};
      },
    },
  };
  const document = {addEventListener() {}, removeEventListener() {}, querySelector: () => null};
  vm.runInNewContext(src, {window, document, Promise, setTimeout, clearTimeout, crypto: {randomUUID: () => "u-1"}});
  window.CompanionSetup.mount(root);
  await flush(); await flush(); await flush();

  // Control fields must NOT be counted as saved role profile items.
  assert.match(root.innerHTML, /已保存 <b>0<\/b> 项/);

  // Clicking complete-step when 0 items saved prompts CompanionConfirm; cancel blocks completion.
  confirmAnswer = false;
  listeners.get("click")({
    target: {closest: sel => (sel === "[data-setup-action]" ? {dataset: {setupAction: "complete-step"}} : null)},
  });
  await flush(); await flush();
  assert.equal(confirms.length, 1);
  assert.equal(posts.length, 0, "canceling confirm must not post complete");

  // Confirming switches honestly to skipped=true (never fake completed).
  confirmAnswer = true;
  listeners.get("click")({
    target: {closest: sel => (sel === "[data-setup-action]" ? {dataset: {setupAction: "complete-step"}} : null)},
  });
  await flush(); await flush();
  assert.equal(posts.length, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(posts[0])), {step: "knowledge", skipped: true});
  window.CompanionSetup.unmount();
});
