"use strict";

const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {test} = require("node:test");
const {runInNewContext} = require("node:vm");

const source = join(__dirname, "../pages/陪伴小屋");
const script = readFileSync(join(source, "cep-authorization.js"), "utf8");
const host = {};
runInNewContext(script, {window:host});
const fields = host.CompanionCepAuthorization.searchEntries();

test("每项扩展权限在冷启动时都有唯一的完整键和明确的开关", () => {
  assert.equal(fields.length, 19);
  assert.ok(fields.some(row => row.field === "afterglow.record"), "must include afterglow.record");
  for (const extraCap of ["decision.infer", "media.vision.read", "media.vision.write"]) {
    assert.ok(fields.some(row => row.field === extraCap), `must include CEP v2.5 capability ${extraCap}`);
  }
  assert.equal(fields.some(row => row.field === "media.image.generate"), false, "must not duplicate image.generate");
  const visionEntry = fields.find(row => row.field === "media.vision.read");
  assert.match(visionEntry.help, /视觉摘要/);
  assert.equal(new Set(fields.map(row => row.path)).size, fields.length);
  for (const {path, field, location, label} of fields) {
    assert.equal(path, "cep." + field);
    assert.equal(location.selector, '[data-cep-permission="' + field + '"]');
    assert.equal(location.scopeRequirement, "private");
    assert.ok(label.length > 1);
  }
  assert.doesNotMatch(JSON.stringify(fields), /edit_token|user_id|window_id|target_id|extension_token/);
});

test("推荐同频清单固定为 4 项且导出供导航轻角标使用的摘要接口", async () => {
  const api = host.CompanionCepAuthorization;
  assert.deepEqual([...api.DEFAULT_RECOMMENDED_CAPABILITIES], [
    "role_identity.read",
    "role_context.read",
    "external_state.write",
    "room_state.sync",
  ]);
  for (const sensitive of ["device_context.read", "scene_chat.deliver", "image.generate", "artifacts.read"]) {
    assert.equal(api.DEFAULT_RECOMMENDED_CAPABILITIES.includes(sensitive), false);
  }
  const pendingSummary = api.summarizePermissions({
    context_key: "w1",
    pending_count: 1,
    extensions: [
      {extension_id: "astrbot_plugin_map_companion", connected: true, granted: [], needs_review: true},
    ],
  });
  assert.equal(pendingSummary.needsAttention, true);
  assert.equal(pendingSummary.pendingCount, 1);
  assert.deepEqual(pendingSummary.pendingExtensionIds, ["astrbot_plugin_map_companion"]);
  assert.match(pendingSummary.label, /1/);

  const savedSummary = api.summarizePermissions({
    context_key: "w1",
    pending_count: 0,
    extensions: [
      {extension_id: "astrbot_plugin_map_companion", connected: true, granted: [...api.DEFAULT_RECOMMENDED_CAPABILITIES], needs_review: false},
    ],
  });
  assert.equal(savedSummary.needsAttention, false);
  assert.equal(savedSummary.grantedCount, 4);
  assert.equal(savedSummary.label, "");

  let apiCalls = 0;
  const emptyBadge = await api.readPendingBadge({
    getTarget: () => null,
    api: async () => { apiCalls++; return {}; },
  });
  assert.equal(apiCalls, 0);
  assert.equal(emptyBadge.needsAttention, false);

  const liveBadge = await api.readPendingBadge({
    getTarget: () => ({bot_id: "bot", target_id: "t1", role_id: "r1"}),
    api: async () => {
      apiCalls++;
      return {
        context_key: "w1",
        extensions: [{extension_id: "astrbot_plugin_map_companion", connected: true, granted: [], needs_review: true}],
      };
    },
  });
  assert.equal(apiCalls, 1);
  assert.equal(liveBadge.needsAttention, true);
  assert.equal(liveBadge.pendingCount, 1);
});

let chromium;
try { ({chromium} = require("playwright")); }
catch (err) { if (err.code !== "MODULE_NOT_FOUND") throw err; }

test("窗口切换、按项检索、键盘操作、撤销与过期保存", {skip:!chromium}, async t => {
  const browser = await chromium.launch({
    headless:true, executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
    args:["--disable-background-networking", "--disable-component-update", "--disable-sync",
          "--host-resolver-rules=MAP * ~NOTFOUND", "--disable-gpu"],
  });
  t.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:360,height:820}, reducedMotion:"reduce"});
  page.setDefaultTimeout(5000);
  await page.route("**/*", route => route.abort());
  await page.setContent('<!doctype html><html data-theme-ready data-room-ready><body>' +
    '<main class="action-page"><div id="cepAuthorizationWorkspace"></div></main></body></html>');
  for (const file of ["home-bundle.css","subpages-bundle.css","cep-authorization.css"]) await page.addStyleTag({path:join(source, file)});
  await page.addScriptTag({content:script});
  await page.evaluate(async () => {
    const module = window.CompanionCepAuthorization;
    const requested = module.searchEntries().map(row => row.field);
    const entry = extension_id => ({extension_id, requested, connected:true, granted:[], edit_token:"captured"});
    window.data = {context_key:"window", extensions:[entry("astrbot_plugin_map_companion"), entry("other")]};
    window.writes = [];
    window.calls = 0;
    window.target = null;
    window.mount = () => module.mount(document.querySelector("#cepAuthorizationWorkspace"), {
      getTarget:() => window.target,
      api:async (method, path, body) => {
        window.calls++;
        if (method === "GET") window.readRoute = [path, body];
        if (method === "POST") {
          writes.push(body);
          if (window.stale) throw Object.assign(new Error(), {code:"authorization_changed"});
          data.extensions.find(row => row.extension_id === body.extension_id).granted = body.capabilities;
        }
        if (window.hold) return new Promise(resolve => {window.release = () => resolve(data);});
        return structuredClone(data);
      },
    });
    await mount();
  });
  assert.equal(await page.evaluate(() => calls), 0);
  assert.match(await page.locator(".cep-message").innerText(), /私聊/);
  await page.evaluate(() => {
    window.target = {bot_id:"bot", target_id:"target-a", role_id:"self"};
    return mount();
  });
  const chooser = page.locator(".cep-plugin select");
  assert.deepEqual(await page.evaluate(()=>window.readRoute),["integration/permissions",
    {bot_id:"bot",target_id:"target-a",role_id:"self"}]);
  assert.equal(await chooser.inputValue(), "astrbot_plugin_map_companion");
  await chooser.selectOption("astrbot_plugin_map_companion");
  for (const row of fields) {
    const node = page.locator(row.location.selector);
    assert.equal(await node.count(), 1);
    await node.focus();
    assert.ok(await node.evaluate(el => el === document.activeElement && el.clientWidth >= 44));
    assert.equal(await node.getAttribute("aria-disabled"), "false");
    assert.equal(await node.getAttribute("aria-checked"), "false");
  }
  for (const width of [320,360,1280]) {
    await page.setViewportSize({width, height:820});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  const album = page.locator('[data-cep-permission="album.write"]');
  await album.press("Space");
  await chooser.selectOption("other");
  await page.locator('[data-cep-permission="image.generate"]').press("Enter");
  await chooser.selectOption("astrbot_plugin_map_companion");
  const save = page.getByRole("button", {name:"保存授权"});
  assert.equal(await page.evaluate(() => writes.length), 0);
  await save.click();
  assert.deepEqual(await page.evaluate(() => writes), [{
    bot_id:"bot", target_id:"target-a", role_id:"self", extension_id:"astrbot_plugin_map_companion",
    context_key:"window", edit_token:"captured", capabilities:["album.write"],
  }]);
  await chooser.selectOption("other");
  assert.equal(await page.locator('[data-cep-permission="image.generate"]').getAttribute("aria-checked"), "true");
  await chooser.selectOption("astrbot_plugin_map_companion");
  await page.getByRole("button", {name:"全部取消"}).click();
  assert.equal(await page.evaluate(() => writes.length), 1);
  await save.click();
  assert.deepEqual(await page.evaluate(() => writes[1].capabilities), []);
  await page.evaluate(() => { window.stale = true; });
  await album.click();
  await save.click();
  assert.equal(await save.isDisabled(), true);
  assert.match(await page.locator(".cep-message").innerText(), /变化/);
  await page.evaluate(async () => {
    window.hold = true;
    const loading = mount();
    window.target.target_id = "target-b";
    window.dispatchEvent(new Event("companion:scope-changed"));
    window.release();
    await loading;
  });
  assert.equal(await album.count(), 0);
  assert.equal(await page.evaluate(() => writes.length), 3);
});

test("单扩展自动选中、三组中文卡片、弱化英文键、一键勾选推荐同频与手动保存", {skip:!chromium}, async t => {
  const browser = await chromium.launch({
    headless:true, executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
    args:["--disable-background-networking", "--disable-component-update", "--disable-sync",
          "--host-resolver-rules=MAP * ~NOTFOUND", "--disable-gpu"],
  });
  t.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:360,height:820}, reducedMotion:"reduce"});
  page.setDefaultTimeout(5000);
  await page.route("**/*", route => route.abort());
  await page.setContent('<!doctype html><html data-theme-ready data-room-ready><body>' +
    '<main class="action-page"><div id="cepAuthorizationWorkspace"></div></main></body></html>');
  for (const file of ["home-bundle.css","subpages-bundle.css","cep-authorization.css"]) await page.addStyleTag({path:join(source, file)});
  await page.addScriptTag({content:script});

  await page.evaluate(async () => {
    const module = window.CompanionCepAuthorization;
    const requested = module.searchEntries().map(row => row.field);
    window.permissionEvents = [];
    window.addEventListener("companion:cep-permissions-updated", ev => window.permissionEvents.push(ev.detail));
    window.writes = [];
    window.data = {
      context_key: "solo-win",
      pending_count: 1,
      extensions: [{
        extension_id: "astrbot_plugin_map_companion",
        connected: true,
        requested,
        granted: [],
        recommended: [...module.DEFAULT_RECOMMENDED_CAPABILITIES],
        needs_review: true,
        edit_token: "tok-1",
      }],
    };
    window.target = {bot_id: "bot", target_id: "solo", role_id: "kazusa"};
    await module.mount(document.querySelector("#cepAuthorizationWorkspace"), {
      getTarget: () => window.target,
      api: async (method, _path, body) => {
        if (method === "POST") {
          window.writes.push(body);
          const ext = window.data.extensions[0];
          ext.granted = body.capabilities;
          ext.needs_review = false;
          ext.edit_token = "tok-" + (window.writes.length + 1);
          window.data.pending_count = 0;
        }
        return structuredClone(window.data);
      },
    });
  });

  // 1. Single extension MUST be auto-selected immediately (no blank "请选择扩展").
  const chooser = page.locator(".cep-plugin select");
  assert.equal(await chooser.inputValue(), "astrbot_plugin_map_companion");

  // 2. Three intuitive Chinese groups (4 basic + 8 interactive incl. afterglow.record + 4 sensitive = 16), no raw English field IDs visible.
  const sections = await page.locator(".cep-section").evaluateAll(nodes => nodes.map(node => ({
    group: node.dataset.cepGroup,
    title: node.querySelector("h4")?.textContent?.trim(),
    count: node.querySelectorAll(".cep-control").length,
    visibleText: node.textContent || "",
  })));
  assert.deepEqual(sections.map(s => [s.group, s.title, s.count]), [
    ["basic", "基础生活同频", 4],
    ["interactive", "进阶互动", 8],
    ["sensitive", "定位、外发与付费", 4],
    ["extra", "其他扩展申请能力", 3],
  ]);
  const allVisibleText = sections.map(s => s.visibleText).join("\n");
  for (const rawKey of ["role_identity.read", "role_context.read", "external_state.write", "room_state.sync", "device_context.read", "scene_chat.deliver", "image.generate", "artifacts.read"]) {
    assert.equal(allVisibleText.includes(rawKey), false, `visible text must not expose raw key ${rawKey}`);
  }

  const recommendBtn = page.getByRole("button", {name: "勾选推荐同频"});
  assert.equal(await recommendBtn.isDisabled(), false);
  await recommendBtn.click();
  assert.equal(await recommendBtn.isDisabled(), true);

  for (const cap of ["role_identity.read", "role_context.read", "external_state.write", "room_state.sync"]) {
    assert.equal(await page.locator(`[data-cep-permission="${cap}"]`).getAttribute("aria-checked"), "true");
  }
  for (const sensitive of ["device_context.read", "scene_chat.deliver", "image.generate", "artifacts.read"]) {
    assert.equal(await page.locator(`[data-cep-permission="${sensitive}"]`).getAttribute("aria-checked"), "false");
  }

  // Save persists sorted 4 caps and emits updated summary event.
  await page.getByRole("button", {name: "保存授权"}).click();
  const savedCaps = await page.evaluate(() => window.writes[0].capabilities);
  assert.deepEqual(savedCaps, [
    "external_state.write",
    "role_context.read",
    "role_identity.read",
    "room_state.sync",
  ]);
  const events = await page.evaluate(() => window.permissionEvents);
  assert.equal(events.length >= 2, true);
  assert.equal(events[0].needsAttention, true);
  assert.equal(events[events.length - 1].needsAttention, false);

  assert.match(await page.locator(".cep-summary").innerText(), /已授权 4 项/);
  assert.equal(await page.getByRole("button", {name: "勾选推荐同频"}).isDisabled(), true);

  // Responsive zero horizontal overflow across 320 / 360 / 1280px.
  for (const width of [320, 360, 1280]) {
    await page.setViewportSize({width, height: 820});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
});

test("空扩展（extensions: []）与未选窗口时不渲染 15 个灰掉的开关墙，仅保留空态与能力服务联动", {skip:!chromium}, async t => {
  const browser = await chromium.launch({
    headless:true, executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
    args:["--disable-background-networking", "--disable-component-update", "--disable-sync",
          "--host-resolver-rules=MAP * ~NOTFOUND", "--disable-gpu"],
  });
  t.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:390,height:844}, reducedMotion:"reduce"});
  page.setDefaultTimeout(5000);
  await page.route("**/*", route => route.abort());
  await page.setContent('<!doctype html><html data-theme-ready data-room-ready><body>' +
    '<main class="action-page"><div id="cepAuthorizationWorkspace"></div></main></body></html>');
  for (const file of ["home-bundle.css","subpages-bundle.css","cep-authorization.css"]) await page.addStyleTag({path:join(source, file)});
  await page.addScriptTag({content:script});

  await page.evaluate(async () => {
    const module = window.CompanionCepAuthorization;
    window.target = {bot_id: "bot", target_id: "zero-win", role_id: "kazusa"};
    await module.mount(document.querySelector("#cepAuthorizationWorkspace"), {
      getTarget: () => window.target,
      api: async () => ({
        context_key: "zero-win",
        pending_count: 0,
        extensions: [],
        services: [{service_type: "web_fetch", provider_id: "wf", provider_title: "网页正文抓取", enabled: true}],
      }),
    });
  });

  const state = await page.evaluate(() => {
    const grantsBody = document.querySelector(".cep-grants-body");
    const recommend = document.querySelector('[data-cep-action="recommend"]');
    const empty = document.querySelector(".cep-picker-empty");
    const services = document.querySelector(".cep-services-section");
    return {
      grantsHidden: Boolean(grantsBody?.hidden),
      grantsHeight: grantsBody ? Math.round(grantsBody.getBoundingClientRect().height) : -1,
      recommendHidden: Boolean(recommend?.hidden),
      emptyVisible: Boolean(empty && empty.getBoundingClientRect().height > 0),
      servicesVisible: Boolean(services && !services.hidden && services.getBoundingClientRect().height > 0),
    };
  });
  assert.equal(state.grantsHidden, true, "空扩展时必须隐藏 .cep-grants-body，消除 15 项灰开关墙");
  assert.equal(state.grantsHeight, 0, "隐藏后的 .cep-grants-body 高度必须为 0");
  assert.equal(state.recommendHidden, true, "空扩展时应隐藏「勾选推荐同频」按钮");
  assert.equal(state.emptyVisible, true, "空扩展提示卡必须可见");
  assert.equal(state.servicesVisible, true, "能力服务联动区块必须保持可见");
});
