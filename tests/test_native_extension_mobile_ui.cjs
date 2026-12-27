"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const rootPath = path.resolve(__dirname, "..");
const pageRoot = path.join(rootPath, "pages", "陪伴小屋");
const schema = JSON.parse(fs.readFileSync(path.join(rootPath, "astrbot_host/native_extensions/reality/settings-schema.json"), "utf8"));
const settings = JSON.parse(fs.readFileSync(path.join(rootPath, "astrbot_host/native_extensions/reality/settings-defaults.json"), "utf8"));
const sources = {
  panel: fs.readFileSync(path.join(pageRoot, "native-extension-panel.js"), "utf8"),
  management: fs.readFileSync(path.join(pageRoot, "native-extension-management.js"), "utf8"),
};

function fakeRoot() {
  const root = {
    isConnected: true,
    _html: "",
    addEventListener() {},
    removeEventListener() {},
    setAttribute() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
  Object.defineProperty(root, "innerHTML", {
    get() { return root._html; },
    set(value) { root._html = value; },
  });
  return root;
}

function context() {
  const window = {};
  const sandbox = {
    window, document: {}, console, Intl, Date, Object, Set, Map, JSON, structuredClone,
    setTimeout, clearTimeout, navigator: {clipboard: {writeText: async () => {}}},
    crypto: {randomUUID: () => "synthetic-operation"},
  };
  vm.createContext(sandbox);
  vm.runInContext(sources.management, sandbox);
  vm.runInContext(sources.panel, sandbox);
  return {window, sandbox};
}

function extensionRecord(management = {}) {
  return {
    settings: structuredClone(settings), schema, revision: "synthetic-revision",
    runtime: {state: "running"},
    management: {
      configuration: {mobile: {enabled: true, running: true, bound_port: 6322}},
      mihome: {
        available: true, auth: {logged_in: true},
        login: {status: "success", running: false},
        devices: [], tool_settings: {enable_readonly_tool: true,
          control_tool: {enable: true, admin_only: true, allowed_devices: []}},
        snapshot_at: "2026-10-26 20:00:00",
      },
      camera: {devices: []}, audio_output: {devices: []}, users: [],
      ...management,
    },
  };
}

test("mobile connection partitions settings into collapsible cards without dropping fields", async () => {
  const {window} = context(), root = fakeRoot(), record = extensionRecord();
  /* 这几项是 schema 里其它字段的 condition 开关：用例要核对「分组齐全、字段
     一个都不丢」，得先让所有条件成立。关闭时隐藏字段的行为由
     tests/test_native_extension_conditions.cjs 覆盖。 */
  Object.assign(record.settings.mobile,
    {enabled: true, amap_reverse_geocode_enabled: true, activity_enabled: true});
  window.CompanionProduct = {
    request: async () => ({extensions: {reality: record}}),
    extension: () => ({owner: "companion_v2", assembled: true, desired_state: "active", installed_revision: 1}),
    errorLabel: () => "", target: () => ({scope_kind: "private", participant_id: "42"}),
    refreshIntegrations: async () => {},
  };
  const panel = window.CompanionNativeExtensionPanel.mount(root, {extensionId: "reality", onlyGroup: "mobile"});
  await new Promise(resolve => setTimeout(resolve, 0));
  const html = root.innerHTML;
  assert.equal((html.match(/data-mobile-config-section=/g) || []).length, 5);
  assert.match(html, /data-mobile-config-section="gateway" open/);
  for (const [key, field] of Object.entries(schema.mobile.items)) {
    if (["telemetry_enabled", "telemetry_ttl_seconds"].includes(key)) continue;
    assert.ok(html.includes(field.description), "missing mobile field: " + field.description);
  }
  panel.stop();
});

test("mobile connection page displays a paired device from the management snapshot", async () => {
  const {window} = context(), root = fakeRoot(), record = extensionRecord({
    configuration: {mobile: {enabled: true, running: true, bound_port: 6322,
      allowed_user_id: "42", core_user_id: "42", pairing_token_configured: true}},
    mobile_observations: [{user_id: "42", connections: [{device_name: "测试手机",
      last_seen_at: 1_798_650_000, online: true}], device: {}, location: {}, activity: {}, telemetry: {}}],
  });
  window.CompanionProduct = {
    request: async () => ({extensions: {reality: record}}),
    extension: () => ({owner: "companion_v2", assembled: true, desired_state: "active", installed_revision: 1}),
    errorLabel: () => "", target: () => ({scope_kind: "private", participant_id: "42"}),
    refreshIntegrations: async () => {},
  };
  const panel = window.CompanionNativeExtensionPanel.mount(root, {extensionId: "reality", onlyGroup: "mobile"});
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.match(root.innerHTML, /已配对终端/);
  assert.match(root.innerHTML, /测试手机 · 在线/);
  assert.match(root.innerHTML, /data-mobile-refresh/);
  panel.stop();
});

test("mobile health reachability is not presented as an active pairing", async () => {
  for (const activeSessions of [0, 1]) {
    const {window} = context(), root = fakeRoot(), record = extensionRecord({
      configuration: {mobile: {enabled: true, running: true, bound_port: 6322,
        active_sessions: activeSessions, allowed_user_id: "42", core_user_id: "42",
        pairing_token_configured: true}},
      mobile_observations: [{user_id: "42", connections: [], device: {}, location: {}, activity: {}, telemetry: {}}],
    });
    window.CompanionProduct = {
      request: async () => ({extensions: {reality: record}}),
      extension: () => ({owner: "companion_v2", assembled: true, desired_state: "active", installed_revision: 1}),
      errorLabel: () => "", target: () => ({scope_kind: "private", participant_id: "42"}),
      refreshIntegrations: async () => {},
    };
    const panel = window.CompanionNativeExtensionPanel.mount(root, {extensionId: "reality", onlyGroup: "mobile"});
    await new Promise(resolve => setTimeout(resolve, 0));
    assert.match(root.innerHTML, activeSessions ? /会话未匹配当前对象/ : /等待手机配对/);
    assert.match(root.innerHTML, activeSessions ? /核对手机与插件使用的私聊账号/ : /健康检查成功只代表网关在线/);
    panel.stop();
  }
});

test("MiHome device rows expose status and power only after control policy permits the alias", () => {
  function recordWithPolicy(allowed) {
    const record = extensionRecord();
    record.settings.mihome.control_tool.allowed_devices = [...allowed];
    record.management.mihome.tool_settings.control_tool.allowed_devices = [...allowed];
    record.management.mihome.devices = [{name: "书房灯", model: "lamp", online: true, configured: true,
      aliases: ["desk-lamp"], room_name: "书房"}];
    return record;
  }
  function render(record) {
    const {window} = context(), root = fakeRoot();
    window.CompanionProduct = {target: () => ({scope_kind: "private", participant_id: "42"}), errorLabel: () => ""};
    const manager = window.CompanionNativeExtensionManagement.mount(root, {
      extensionId: "reality", record: structuredClone(record), instance: 1,
      getState: () => ({}), onRead: () => {}, onRecord: () => {}, onBusy: () => {},
      onState: () => {}, onUseHotkey: () => {},
    });
    return {manager, html: root.innerHTML};
  }
  const pending = render(recordWithPolicy([]));
  assert.match(pending.html, /允许此设备/);
  assert.doesNotMatch(pending.html, /data-native-mihome-power=/);
  pending.manager.stop();

  const allowed = render(recordWithPolicy(["desk-lamp"]));
  assert.match(allowed.html, /状态可读取|状态未读取/);
  assert.match(allowed.html, /data-native-mihome-power-toggle="desk-lamp"/);
  assert.match(allowed.html, /class="mihome-switch"/);
  assert.doesNotMatch(allowed.html, /允许此设备/);
  allowed.manager.stop();
});

function mihomePanel(reply, readonly = true) {
  const {window} = context(), root = fakeRoot(), record = extensionRecord();
  const calls = [];
  record.settings.mihome.enable_readonly_tool = readonly;
  record.settings.mihome.control_tool.allowed_devices = ["lamp"];
  record.management.mihome.tool_settings.enable_readonly_tool = readonly;
  record.management.mihome.tool_settings.control_tool.allowed_devices = ["lamp"];
  record.management.mihome.devices = [{name:"灯", online:true, aliases:["alias", "lamp"]}];
  window.CompanionProduct = {
    request: async (method, endpoint, body) => {
      assert.equal(endpoint, "extensions/action");
      calls.push(structuredClone(body));
      return {...structuredClone(record), result:reply(body.action, body.payload)};
    },
  };
  const manager = window.CompanionNativeExtensionManagement.mount(root, {
    extensionId:"reality", device:"mihome", record,
  });
  return {manager, calls, root};
}

test("MiHome reads unknown power first and updates the next toggle on confirmation", async () => {
  const {manager, calls, root} = mihomePanel((action, payload) => action === "mihome_device_status"
    ? {available:true, properties:{on:"True"}}
    : {confirmed:true, is_on:payload.is_on});
  assert.match(root.innerHTML, /data-native-mihome-power-toggle="lamp"/);
  await manager.toggleMihomePower("lamp");
  assert.match(root.innerHTML, /aria-checked="false"/);
  await manager.toggleMihomePower("lamp");
  assert.match(root.innerHTML, /aria-checked="true"/);
  assert.deepEqual(calls.map(call => call.payload), [
    {alias:"lamp"}, {alias:"lamp", is_on:false}, {alias:"lamp", is_on:true},
  ]);
  manager.stop();
});

test("MiHome does not guess power when the read fails or the gateway never confirms", async () => {
  const {manager, calls, root} = mihomePanel(() => ({available:false, properties:{}}));
  await manager.toggleMihomePower("lamp");
  assert.deepEqual(calls.map(call => call.action), ["mihome_device_status"]);
  assert.match(root.innerHTML, /data-native-mihome-power="false"/);
  assert.match(root.innerHTML, /data-native-mihome-power="true"/);
  manager.stop();

  const manual = mihomePanel(() => ({confirmed:false}), false);
  assert.match(manual.root.innerHTML, /data-native-mihome-power="false"/);
  await manual.manager.run("mihome_control_power", {alias:"lamp", is_on:true});
  assert.match(manual.root.innerHTML, /暂未确认/);
  assert.doesNotMatch(manual.root.innerHTML, /aria-checked="true"/);
  assert.equal(manual.calls.length, 1);
  manual.manager.stop();
});

test("MiHome adjustments use the property field and retain the confirmed setting", async () => {
  const {manager, calls, root} = mihomePanel((action) => {
    if (action === "mihome_device_profile") return {writable_properties:[{key:"brightness", name:"亮度", kind:"number"}]};
    if (action === "mihome_device_status") return {available:true, properties:{on:false, brightness:20}};
    return {confirmed:true, value:35};
  });
  await manager.toggleMihomeCard("lamp");
  assert.match(root.innerHTML, /aria-checked="false"/);
  await manager.applyMihomeProperty("lamp", "brightness", "35");
  assert.deepEqual(calls.at(-1), {extension_id:"reality", action:"mihome_device_action",
    payload:{alias:"lamp", property:"brightness", value:"35"}});
  assert.match(root.innerHTML, /亮度已确认执行/);
  assert.match(root.innerHTML, /data-native-mihome-prop="brightness" value="35"/);
  manager.stop();
});

test("MiHome restores confirmed power after remount and sync, but drops a rebound alias", async () => {
  const {window} = context(), record = extensionRecord(), root = fakeRoot();
  record.settings.mihome.control_tool.allowed_devices = ["lamp"];
  const mi = record.management.mihome;
  mi.tool_settings.control_tool.allowed_devices = ["lamp"];
  mi.devices = [{did:"123.s2", name:"灯", online:true, aliases:["lamp"],
    power_state:{on:false, observed_at:Date.now() / 1000}}];
  const mount = () => window.CompanionNativeExtensionManagement.mount(root, {
    extensionId:"reality", device:"mihome", record:structuredClone(record),
  });
  window.CompanionProduct = {request:async () => structuredClone(record)};
  let manager = mount();
  assert.match(root.innerHTML, /aria-checked="false"/);
  manager.stop();
  manager = mount();
  delete mi.devices[0].power_state;
  await manager.run("mihome_sync_devices", {});
  assert.match(root.innerHTML, /aria-checked="false"/);
  mi.devices[0].did = "123.s3";
  manager.update(structuredClone(record));
  assert.doesNotMatch(root.innerHTML, /aria-checked=/);
  mi.devices[0].power_state = {on:true, observed_at:Date.now() / 1000 - 100};
  manager.update(structuredClone(record));
  assert.match(root.innerHTML, /上次开/);
  assert.doesNotMatch(root.innerHTML, /aria-checked=/);
  mi.tool_settings.control_tool.allowed_devices = [];
  manager.update(structuredClone(record));
  assert.match(root.innerHTML, /待授权/);
  assert.doesNotMatch(root.innerHTML, /上次开|上次确认/);
  mi.tool_settings.control_tool.allowed_devices = ["lamp"];
  mi.devices[0].power_state = {readable:false, writable:false, stale:true};
  manager.update(structuredClone(record));
  assert.match(root.innerHTML, /设备不支持读取开关状态/);
  assert.doesNotMatch(root.innerHTML, /data-native-mihome-power[=-]/);
  manager.stop();
});

test("MiHome refreshes visible cards, retains the last reading on failure and never toggles from it", async () => {
  const {window, sandbox} = context(), record = extensionRecord(), root = fakeRoot();
  let timer;
  sandbox.setTimeout = (run, delay) => (timer = {run, delay});
  sandbox.clearTimeout = handle => { if (handle === timer) timer = undefined; };
  const mi = record.management.mihome;
  mi.devices = [{did:"123.s2", name:"灯", online:true, aliases:["lamp"]}];
  record.settings.mihome.control_tool.allowed_devices = ["lamp"];
  mi.tool_settings.control_tool.allowed_devices = ["lamp"];
  const calls = [];
  window.CompanionProduct = {request:async (method, _url, body) => {
    calls.push(body?.action ?? method);
    if (method === "GET") return {extensions:{reality:structuredClone(record)}};
    if (calls.length > 1) throw new Error("timeout");
    const response = structuredClone(record);
    response.management.mihome.devices[0].power_state = {on:true, observed_at:Date.now() / 1000};
    return response;
  }};
  const readout = {};
  const card = {dataset:{tone:"unknown", nativeMihomeAlias:"lamp"},
    querySelector:selector => selector === ".mihome-readout" ? readout : null};
  root.querySelector = selector => selector === ".mihome-home" ? {getClientRects:() => [{}]} : null;
  root.querySelectorAll = selector => selector === "[data-native-mihome-row]" ? [card] : [];
  const manager = window.CompanionNativeExtensionManagement.mount(root, {
    extensionId:"reality", device:"mihome", record,
  });
  try {
    assert.equal(timer.delay, 300);
    sandbox.document.hidden = true;
    await timer.run();
    assert.deepEqual(calls, []);
    sandbox.document.hidden = false;
    await timer.run();
    assert.equal(card.dataset.tone, "on");
    assert.match(readout.innerHTML, />开</);
    assert.equal(timer.delay, 30000);
    await timer.run();
    assert.match(readout.innerHTML, /上次开/);
    await manager.toggleMihomePower("lamp");
    assert.deepEqual(calls, ["mihome_refresh_states", "mihome_refresh_states", "mihome_device_status", "GET"]);
    assert.match(root.innerHTML, /上次开/);
  } finally {
    manager.stop();
  }
  assert.equal(timer, undefined);
});

test("MiHome allow button persists the alias and enables control through the settings API", async () => {
  const {window} = context(), root = fakeRoot(), record = extensionRecord();
  record.settings.mihome.control_tool.enable = false;
  record.settings.mihome.control_tool.allowed_devices = [];
  record.management.mihome.tool_settings.control_tool.enable = false;
  record.management.mihome.tool_settings.control_tool.allowed_devices = [];
  record.management.mihome.devices = [{name: "书房灯", model: "lamp", online: true, configured: true,
    aliases: ["desk-lamp"], room_name: "书房"}];
  const requests = [];
  function merge(target, updates) {
    for (const [key, value] of Object.entries(updates)) {
      if (value && typeof value === "object" && !Array.isArray(value)) merge(target[key] ??= {}, value);
      else target[key] = structuredClone(value);
    }
  }
  window.CompanionProduct = {
    target: () => ({scope_kind: "private", participant_id: "42"}), errorLabel: () => "",
    request: async (method, endpoint, body) => {
      requests.push({method, endpoint, body: structuredClone(body)});
      if (method === "POST" && endpoint === "extensions/configure") {
        merge(record.settings, body.updates);
        record.revision = "synthetic-revision-2";
        return structuredClone(record);
      }
      if (method === "GET" && endpoint === "extensions") return {extensions: {reality: structuredClone(record)}};
      throw new Error("unexpected request");
    },
  };
  const manager = window.CompanionNativeExtensionManagement.mount(root, {
    extensionId: "reality", record: structuredClone(record), instance: 2,
    getState: () => ({}), onRead: () => {}, onRecord: () => {}, onBusy: () => {},
    onState: () => {}, onUseHotkey: () => {},
  });
  await manager.allowMihomeAlias("desk-lamp");
  const configure = requests.find(item => item.endpoint === "extensions/configure");
  assert.ok(configure);
  assert.deepEqual(configure.body.updates.mihome.control_tool.allowed_devices, ["desk-lamp"]);
  assert.equal(configure.body.updates.mihome.control_tool.enable, true);
  assert.equal(configure.body.revision, "synthetic-revision");
  manager.stop();
});
