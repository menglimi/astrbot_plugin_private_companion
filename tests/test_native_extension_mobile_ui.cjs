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
  assert.match(root.innerHTML, /亮度已调至 35/);
  assert.match(root.innerHTML, /data-native-mihome-prop="brightness" value="35"/);
  manager.stop();
});

test("MiHome shows model-specific units, retains a draft through other adjustments and labels numeric modes", async () => {
  const {manager, calls, root} = mihomePanel(action => {
    if (action === "mihome_device_profile") return {writable_properties:[
      {key:"mode", name:"模式", kind:"select", options:["制冷", "制热"], value_labels:{"0":"制冷", "1":"制热"}},
      {key:"target_temperature", name:"温度", kind:"number", minimum:16, maximum:31, step:0.5, unit:"°C"},
    ]};
    if (action === "mihome_device_status") return {available:true, properties:{on:true, mode:0, target_temperature:26}};
    return {confirmed:true, value:1};
  });
  await manager.toggleMihomeCard("lamp");
  assert.match(root.innerHTML, /aria-pressed="true" class="is-active" data-native-mihome-set="mode"[^>]*>制冷/);
  assert.match(root.innerHTML, /min="16" max="31" step="0.5"/);
  const editor = {value:"26", dataset:{nativeMihomeProp:"target_temperature"}};
  const slider = {value:"25.5", closest:() => ({
    closest:() => ({dataset:{nativeMihomeAlias:"lamp"}}),
    querySelector:selector => selector.includes("range") ? slider : editor,
  })};
  manager.mihomeInput(slider);
  assert.equal(editor.value, "25.5");
  assert.equal(calls.length, 2);
  await manager.applyMihomeProperty("lamp", "mode", "制热");
  assert.match(root.innerHTML, /模式已调至 制热/);
  assert.match(root.innerHTML, /data-native-mihome-prop="target_temperature" value="25.5"/);
  manager.stop();
});

test("MiHome filters locally by room or alias without dropping other aliases when saving", async () => {
  const {window} = context(), record = extensionRecord(), root = fakeRoot();
  const mi = record.management.mihome;
  mi.tool_settings.control_tool.allowed_devices = ["音箱"];
  mi.devices = [{did:"123", name:"小爱音箱", aliases:["音箱","小爱"], room_name:"书房",
                 power_supported:false, adjustable:true}];
  mi.mappings = mi.devices[0].aliases.map(alias => ({did:"123", alias, category:"音箱类别"}));
  const requests = [];
  window.CompanionProduct = {request:async (_method, _url, body) => {
    requests.push(structuredClone(body));
    return structuredClone(record);
  }};
  const manager = window.CompanionNativeExtensionManagement.mount(root, {
    extensionId:"reality", device:"mihome", record,
  });
  assert.doesNotMatch(root.innerHTML, /data-native-mihome-power-toggle|0 台在线/);
  assert.match(root.innerHTML, /data-native-mihome-detail="音箱"/);
  const row = {dataset:{nativeMihomeAlias:"音箱", did:"123", search:"小爱 书房", allowed:"true", tone:"unknown"},
    querySelector:selector => ({value:selector.includes("alias-input") ? "音箱" : "音箱类别"})};
  const group = {querySelectorAll:() => [row], querySelector:() => ({})};
  root.querySelector = selector => selector === "[data-mihome-no-results]" ? {} : null;
  root.querySelectorAll = selector => ({".mihome-room":[group], "[data-native-mihome-row]":[row]})[selector] || [];
  for (const [query, hidden] of [["小爱",false], ["客厅",true], ["书房",false]]) {
    manager.mihomeInput({hasAttribute:() => true, value:query});
    assert.equal(group.hidden, hidden);
  }
  manager.mihomeFilter = "on";
  manager.filterMihome();
  assert.equal(row.hidden, true);
  assert.equal(requests.length, 0);
  manager.toggleMihomeManage();
  await manager.saveMihomeMappings();
  assert.deepEqual(requests[0].payload.mappings, mi.mappings);
  manager.stop();
});

test("MiHome management stages only visible aliases and drops drafts on cancel", async () => {
  const {window} = context(), record = extensionRecord(), root = fakeRoot();
  const mi = record.management.mihome;
  mi.mapping_revision = "original";
  mi.devices = [{did:"1", aliases:["主灯","吊灯"], room_name:"客厅"}, {did:"2", aliases:["卧室灯"], room_name:"卧室"}];
  mi.mappings = mi.devices.flatMap(device => device.aliases.map(alias => ({alias, did:device.did, category:"灯"})));
  mi.categories = ["无类别", "灯"];
  mi.tool_settings.control_tool.allowed_devices = ["主灯"];
  const saves = [];
  window.CompanionProduct = {request:async (_method, _route, body) => {
    saves.push(structuredClone(body));
    return structuredClone(record);
  }};
  const manager = window.CompanionNativeExtensionManagement.mount(root, {extensionId:"reality", device:"mihome", record});
  assert.match(root.innerHTML, /data-mihome-room/);
  assert.match(root.innerHTML, /data-mihome-view="list"/);
  manager.toggleMihomeManage();
  assert.equal((root.innerHTML.match(/data-mihome-grant/g) || []).length, 3);
  assert.doesNotMatch(root.innerHTML, /data-native-mihome-power-toggle/);
  const rows = mi.mappings.map(({did, alias, category}) => {
    const grant = {checked:alias === "主灯"};
    const input = {value:alias};
    return {dataset:{did, nativeMihomeAlias:alias, originalCategory:category, allowed:String(grant.checked), canGrant:"true"},
      hidden:did === "2", querySelector:selector => selector === "[data-mihome-grant]" ? grant
        : selector === "[data-native-mihome-alias-input]" ? input : {value:category}};
  });
  root.querySelectorAll = selector => selector === ".mihome-edit" ? rows : [];
  manager.batchMihomeAccess(true);
  assert.equal(manager.mihomeEdits.size, 1);
  manager.toggleMihomeManage();
  assert.equal(manager.mihomeEdits.size, 0);
  assert.equal(saves.length, 0);
  manager.toggleMihomeManage();
  rows[1].querySelector("[data-mihome-grant]").checked = false;
  manager.batchMihomeAccess(true);
  rows[0].querySelector("[data-native-mihome-alias-input]").value = "主灯新别名";
  manager.editMihomeRow(rows[0]);
  assert.equal(rows[0].querySelector("[data-mihome-grant]").checked, false);
  await manager.saveMihomeMappings();
  assert.deepEqual(saves, [{extension_id:"reality", action:"mihome_save_mappings", payload:{
    mapping_revision:"original", mappings:[{...mi.mappings[0], alias:"主灯新别名"},
      {...mi.mappings[1], allowed:true}, mi.mappings[2]],
  }}]);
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

test("MiHome records observedAt after power confirmation and status read so stale polls cannot roll back", async () => {
  const {window} = context(), record = extensionRecord(), root = fakeRoot();
  const mi = record.management.mihome;
  mi.devices = [{did:"123", name:"灯", online:true, aliases:["lamp"]}];
  record.settings.mihome.control_tool.allowed_devices = ["lamp"];
  mi.tool_settings.control_tool.allowed_devices = ["lamp"];
  const staleAt = Date.now() / 1000 - 30;
  window.CompanionProduct = {
    request: async (_method, _endpoint, body) => {
      const response = structuredClone(record);
      if (body.action === "mihome_device_status") {
        response.management.mihome.devices[0].power_state = {on:false, observed_at:staleAt};
        return {...response, result:{available:true, properties:{on:true}}};
      }
      if (body.action === "mihome_control_power") {
        response.management.mihome.devices[0].power_state = {on:!body.payload.is_on, observed_at:staleAt};
        return {...response, result:{confirmed:true, is_on:body.payload.is_on}};
      }
      return response;
    },
  };
  const manager = window.CompanionNativeExtensionManagement.mount(root, {
    extensionId:"reality", device:"mihome", record:structuredClone(record),
  });
  try {
    await manager.run("mihome_device_status", {alias:"lamp"});
    assert.equal(manager.mihomeStatus.lamp.properties.on, true);
    assert.equal(typeof manager.mihomeStatus.lamp.observedAt, "number");
    assert.match(root.innerHTML, /aria-checked="true"/);

    await manager.run("mihome_control_power", {alias:"lamp", is_on:false});
    assert.equal(manager.mihomeStatus.lamp.properties.on, false);
    assert.equal(typeof manager.mihomeStatus.lamp.observedAt, "number");
    assert.match(root.innerHTML, /aria-checked="false"/);

    // An older polling snapshot arriving afterwards must not revert the confirmed state.
    const stalePoll = structuredClone(record);
    stalePoll.management.mihome.devices[0].power_state = {on:true, observed_at:staleAt};
    manager.update(stalePoll);
    assert.equal(manager.mihomeStatus.lamp.properties.on, false);
    assert.match(root.innerHTML, /aria-checked="false"/);

    // A genuinely newer polling snapshot still updates the switch normally.
    const freshPoll = structuredClone(record);
    freshPoll.management.mihome.devices[0].power_state = {on:true, observed_at:(Date.now() + 5000) / 1000};
    manager.update(freshPoll);
    assert.equal(manager.mihomeStatus.lamp.properties.on, true);
    assert.match(root.innerHTML, /aria-checked="true"/);
  } finally {
    manager.stop();
  }
});

test("MiHome adopts server observed_at so HTTP RTT and clock skew preserve stale flags and physical toggles", async () => {
  const {window} = context(), record = extensionRecord(), root = fakeRoot();
  const mi = record.management.mihome;
  mi.devices = [{did:"123", name:"灯", online:true, aliases:["lamp"]}];
  record.settings.mihome.control_tool.allowed_devices = ["lamp"];
  mi.tool_settings.control_tool.allowed_devices = ["lamp"];
  // Simulate a server clock 10 seconds behind the browser (covers both 50ms RTT and cross-host skew).
  const serverT0 = Date.now() / 1000 - 10;
  window.CompanionProduct = {
    request: async (_method, _endpoint, body) => {
      const response = structuredClone(record);
      response.management.mihome.devices[0].power_state = {on:body.payload.is_on, observed_at:serverT0, stale:false};
      return {...response, result:{confirmed:true, is_on:body.payload.is_on}};
    },
  };
  const manager = window.CompanionNativeExtensionManagement.mount(root, {
    extensionId:"reality", device:"mihome", record:structuredClone(record),
  });
  try {
    await manager.run("mihome_control_power", {alias:"lamp", is_on:true});
    assert.equal(manager.mihomeStatus.lamp.observedAt, serverT0 * 1000);
    assert.equal(manager.mihomeStatus.lamp.observedSource, "server");
    assert.equal(manager.mihomeStatus.lamp.stale, false);

    // Partial refresh failure returns the same server observed_at with stale:true; must not be swallowed.
    const partialFail = structuredClone(record);
    partialFail.management.mihome.devices[0].power_state = {on:true, observed_at:serverT0, stale:true};
    manager.update(partialFail);
    assert.equal(manager.mihomeStatus.lamp.stale, true);
    assert.match(root.innerHTML, /上次开/);

    // Physical toggle at serverT0 + 5s (still 5s behind client Date.now()) must be accepted.
    const physicalToggle = structuredClone(record);
    physicalToggle.management.mihome.devices[0].power_state = {on:false, observed_at:serverT0 + 5, stale:false};
    manager.update(physicalToggle);
    assert.equal(manager.mihomeStatus.lamp.properties.on, false);
    assert.equal(manager.mihomeStatus.lamp.stale, false);
    assert.match(root.innerHTML, /aria-checked="false"/);
  } finally {
    manager.stop();
  }
});

test("MiHome 30s refresh patches switch controls in place and skips unchanged unreadable controls", async () => {
  const {window, sandbox} = context(), record = extensionRecord(), root = fakeRoot();
  let timer;
  sandbox.setTimeout = (run, delay) => (timer = {run, delay});
  sandbox.clearTimeout = handle => { if (handle === timer) timer = undefined; };
  const mi = record.management.mihome;
  mi.devices = [
    {did:"1", name:"客厅灯", online:true, aliases:["lamp"],
     power_state:{on:true, observed_at:Date.now() / 1000}},
    {did:"2", name:"老插座", online:true, aliases:["plug"],
     power_state:{readable:false, writable:true, stale:true}},
  ];
  record.settings.mihome.control_tool.allowed_devices = ["lamp", "plug"];
  mi.tool_settings.control_tool.allowed_devices = ["lamp", "plug"];

  let pollStep = 0;
  window.CompanionProduct = {
    request: async () => {
      pollStep++;
      const response = structuredClone(record);
      const nextOn = pollStep === 1;
      response.management.mihome.devices[0].power_state = {
        on:nextOn, observed_at:(Date.now() + pollStep * 1000) / 1000,
        ...(pollStep === 3 ? {writable:false} : {}),
      };
      response.management.mihome.devices[1].power_state = {readable:false, writable:true, stale:true};
      return {...response, result:{updated:1}};
    },
  };

  let lampRebuilds = 0, plugRebuilds = 0;
  const lampText = {textContent:"开"};
  const lampBtn = {
    attrs:{"aria-checked":"true"},
    setAttribute(name, value) { this.attrs[name] = value; },
    querySelector: sel => sel === ".mihome-switch-text" ? lampText : null,
  };
  const lampControl = {
    dataset:{powerSig:"switch:true:0"},
    querySelector: sel => sel.includes('role="switch"') ? lampBtn : null,
    get innerHTML() { return ""; },
    set innerHTML(_v) { lampRebuilds++; },
  };
  const plugControl = {
    dataset:{powerSig:"segment"},
    querySelector: () => null,
    get innerHTML() { return ""; },
    set innerHTML(_v) { plugRebuilds++; },
  };
  const lampCard = {
    dataset:{tone:"on", nativeMihomeAlias:"lamp", power:"true"},
    querySelector: sel => sel === ".mihome-readout" ? {innerHTML:""} : sel === "[data-native-mihome-switch]" ? lampControl : null,
  };
  const plugCard = {
    dataset:{tone:"unknown", nativeMihomeAlias:"plug", power:"true"},
    querySelector: sel => sel === ".mihome-readout" ? {innerHTML:""} : sel === "[data-native-mihome-switch]" ? plugControl : null,
  };
  root.querySelector = sel => sel === ".mihome-home" ? {getClientRects:() => [{}]} : null;
  root.querySelectorAll = sel => sel === "[data-native-mihome-row]" ? [lampCard, plugCard] : [];

  const manager = window.CompanionNativeExtensionManagement.mount(root, {
    extensionId:"reality", device:"mihome", record:structuredClone(record),
  });
  try {
    await timer.run();
    assert.equal(lampRebuilds, 0);
    assert.equal(plugRebuilds, 0);
    assert.equal(lampBtn.attrs["aria-checked"], "true");

    await timer.run();
    assert.equal(lampRebuilds, 0, "switch flip should patch aria-checked in place");
    assert.equal(plugRebuilds, 0, "unreadable power device should never rebuild segmented buttons");
    assert.equal(lampBtn.attrs["aria-checked"], "false");
    assert.equal(lampText.textContent, "关");
    assert.equal(lampControl.dataset.powerSig, "switch:false:0");

    // If a device becomes non-writable while still having a boolean power state, rebuild to clear switch control.
    lampControl.dataset.powerSig = "switch:false:0";
    let clearedHtml = null;
    Object.defineProperty(lampControl, "innerHTML", {
      get() { return ""; },
      set(v) { lampRebuilds++; clearedHtml = v; },
    });
    await timer.run();
    assert.equal(lampRebuilds, 1);
    assert.equal(clearedHtml, "");
    assert.equal(lampControl.dataset.powerSig, "none");
  } finally {
    manager.stop();
  }
});
