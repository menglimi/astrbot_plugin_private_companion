/* Real browser regression checks for MiHome switch state protection and in-place refresh patching. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {test, before, after} = require("node:test");

let chromium = null;
try { ({chromium} = require("playwright")); } catch (error) { chromium = null; }
if (!chromium) {
  test("米家管理面板浏览器回归检查", {skip: "未安装 playwright，跳过真实渲染检查"}, () => {});
  return;
}

const root = path.resolve(__dirname, "..");
const pageRoot = path.join(root, "pages/陪伴小屋");
const managementSource = fs.readFileSync(path.join(pageRoot, "native-extension-management.js"), "utf8");
const css = ["tokens.css", "tokens-bridge.css", "styles.css", "native-extension-panel.css"]
  .map(name => fs.readFileSync(path.join(pageRoot, name), "utf8")).join("\n");

let browser;
before(async () => {
  browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? {executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH} : {}),
  });
});
after(async () => { await browser?.close(); });

async function mountMihomePage(initialDevices, handlerCode) {
  const page = await browser.newPage({viewport: {width: 1180, height: 820}});
  page.setDefaultTimeout(5000);
  await page.setContent('<!doctype html><html data-theme="courtyard" data-theme-ready="true" data-room-ready="true"><body><div id="mihome-root"></div></body></html>');
  await page.addStyleTag({content: css});
  await page.addScriptTag({content: managementSource});
  await page.evaluate(({initialDevices, handlerCode}) => {
    const allowed = initialDevices.flatMap(device => device.aliases || []);
    window.mihomeRecord = {
      revision: "rev-1",
      settings: {mihome: {enabled: true, enable_readonly_tool: true, control_tool: {enable: true, admin_only: false, allowed_devices: allowed}}},
      management: {
        mihome: {
          available: true,
          auth: {logged_in: true, last_login_at: "2026-12-29 10:00:00"},
          login: {status: "success", running: false},
          snapshot_at: "2026-12-29 10:00:00",
          categories: ["无类别", "灯", "开关类别"],
          mappings: initialDevices.flatMap(device => (device.aliases || []).map(alias => ({did: device.did, alias, category: "灯"}))),
          tool_settings: {enable_readonly_tool: true, control_tool: {enable: true, admin_only: false, allowed_devices: allowed}},
          devices: initialDevices,
        },
      },
    };
    window.pollCount = 0;
    const customHandler = new Function("method", "endpoint", "body", handlerCode);
    window.CompanionProduct = {
      scopeKey: () => "test",
      errorLabel: () => "",
      request: async (method, endpoint, body) => customHandler(method, endpoint, body),
    };
    window.manager = window.CompanionNativeExtensionManagement.mount(
      document.getElementById("mihome-root"),
      {extensionId: "reality", device: "mihome", record: structuredClone(window.mihomeRecord)},
    );
    clearTimeout(window.manager.mihomeTimer);
    window.manager.mihomeTimer = null;
    window.manager.scheduleMihomeRefresh = () => {};
  }, {initialDevices, handlerCode});
  await page.locator(".mihome-home").waitFor();
  return page;
}

test("confirmed power toggle sets observedAt and resists stale poll rollback in real DOM", async () => {
  const nowSec = Date.now() / 1000;
  const page = await mountMihomePage(
    [{did: "100", name: "书房灯", model: "lemesh.light.wy0c24", room_name: "书房", online: true,
      aliases: ["书房灯"], power_state: {on: false, observed_at: nowSec - 20}}],
    `
      const resp = structuredClone(window.mihomeRecord);
      if (body.action === "mihome_control_power") {
        resp.management.mihome.devices[0].power_state = {on: false, observed_at: Date.now() / 1000 - 15};
        return {...resp, result: {confirmed: true, is_on: body.payload.is_on}};
      }
      if (body.action === "mihome_refresh_states") {
        window.pollCount++;
        resp.management.mihome.devices[0].power_state = {on: false, observed_at: Date.now() / 1000 - 15};
        return {...resp, result: {updated: 1}};
      }
      return resp;
    `,
  );
  try {
    const toggle = page.locator('[data-native-mihome-power-toggle="书房灯"]');
    assert.equal(await toggle.getAttribute("aria-checked"), "false");
    await toggle.click();
    await page.waitForFunction(() => document.querySelector('[data-native-mihome-power-toggle="书房灯"]')?.getAttribute("aria-checked") === "true");
    const observedAt = await page.evaluate(() => window.manager.mihomeStatus["书房灯"].observedAt);
    assert.equal(typeof observedAt, "number");
    assert.ok(observedAt > 0);
    await page.evaluate(() => window.manager.refreshMihomeStates(false));
    assert.equal(await page.evaluate(() => window.pollCount), 1);
    assert.equal(await toggle.getAttribute("aria-checked"), "true");
  } finally {
    await page.close();
  }
});

test("30s refresh preserves DOM node identity and keyboard focus for unreadable and switchable devices", async () => {
  const nowSec = Date.now() / 1000;
  const page = await mountMihomePage(
    [
      {did: "100", name: "客厅灯", model: "lemesh.light.wy0c24", room_name: "客厅", online: true,
       aliases: ["客厅灯"], power_state: {on: true, observed_at: nowSec}},
      {did: "200", name: "阳台插座", model: "ouxim.switch.sw1a02", room_name: "阳台", online: true,
       aliases: ["阳台插座"], power_state: {readable: false, writable: true, stale: true}},
    ],
    `
      window.pollCount++;
      const resp = structuredClone(window.mihomeRecord);
      const nextOn = window.pollCount === 1;
      resp.management.mihome.devices[0].power_state = {on: nextOn, observed_at: (Date.now() + window.pollCount * 1000) / 1000};
      resp.management.mihome.devices[1].power_state = {readable: false, writable: true, stale: true};
      return {...resp, result: {updated: 1}};
    `,
  );
  try {
    await page.evaluate(() => {
      window.plugBtn = document.querySelector('[data-native-mihome-alias="阳台插座"][data-native-mihome-power="true"]');
      window.lampBtn = document.querySelector('[data-native-mihome-power-toggle="客厅灯"]');
      window.plugBtn.focus();
    });
    assert.equal(await page.evaluate(() => document.activeElement === window.plugBtn), true);

    await page.evaluate(() => window.manager.refreshMihomeStates(false));
    const afterFirst = await page.evaluate(() => ({
      plugSameNode: document.querySelector('[data-native-mihome-alias="阳台插座"][data-native-mihome-power="true"]') === window.plugBtn,
      plugFocused: document.activeElement === window.plugBtn,
      lampSameNode: document.querySelector('[data-native-mihome-power-toggle="客厅灯"]') === window.lampBtn,
      lampChecked: window.lampBtn.getAttribute("aria-checked"),
    }));
    assert.deepEqual(afterFirst, {plugSameNode: true, plugFocused: true, lampSameNode: true, lampChecked: "true"});

    // Move focus to the switch button and flip its state via the second poll.
    await page.evaluate(() => window.lampBtn.focus());
    await page.evaluate(() => window.manager.refreshMihomeStates(false));
    const afterSecond = await page.evaluate(() => ({
      plugSameNode: document.querySelector('[data-native-mihome-alias="阳台插座"][data-native-mihome-power="true"]') === window.plugBtn,
      lampSameNode: document.querySelector('[data-native-mihome-power-toggle="客厅灯"]') === window.lampBtn,
      lampFocused: document.activeElement === window.lampBtn,
      lampChecked: window.lampBtn.getAttribute("aria-checked"),
      lampText: window.lampBtn.querySelector(".mihome-switch-text").textContent,
    }));
    assert.deepEqual(afterSecond, {
      plugSameNode: true,
      lampSameNode: true,
      lampFocused: true,
      lampChecked: "false",
      lampText: "关",
    });
  } finally {
    await page.close();
  }
});

test("server observed_at prevents HTTP RTT from swallowing stale degradation in real DOM", async () => {
  const serverT0 = Date.now() / 1000 - 0.05;
  const page = await mountMihomePage(
    [{did: "100", name: "书房灯", model: "lemesh.light.wy0c24", room_name: "书房", online: true,
      aliases: ["书房灯"], power_state: {on: false, observed_at: serverT0 - 10}}],
    `
      const resp = structuredClone(window.mihomeRecord);
      if (body.action === "mihome_control_power") {
        resp.management.mihome.devices[0].power_state = {on: body.payload.is_on, observed_at: ${serverT0}, stale: false};
        return {...resp, result: {confirmed: true, is_on: body.payload.is_on}};
      }
      if (body.action === "mihome_refresh_states") {
        resp.management.mihome.devices[0].power_state = {on: true, observed_at: ${serverT0}, stale: true};
        return {...resp, result: {updated: 0}};
      }
      return resp;
    `,
  );
  try {
    const toggle = page.locator('[data-native-mihome-power-toggle="书房灯"]');
    await toggle.click();
    await page.waitForFunction(() => document.querySelector('[data-native-mihome-power-toggle="书房灯"]')?.getAttribute("aria-checked") === "true");
    await page.evaluate(() => window.manager.refreshMihomeStates(false));
    const readout = await page.locator(".mihome-readout").textContent();
    assert.match(readout, /上次开/);
    assert.equal(await page.evaluate(() => window.manager.mihomeStatus["书房灯"].stale), true);
  } finally {
    await page.close();
  }
});
