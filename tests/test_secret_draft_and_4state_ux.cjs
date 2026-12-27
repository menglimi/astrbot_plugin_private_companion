"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

let chromium = null;
try { ({ chromium } = require("playwright")); } catch (_) { chromium = null; }

function launchBrowser() {
  return chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH } : {}),
    args: ["--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-gpu"],
  });
}

test("Browser: models-page download_proxy & api_key blur retention, 4-state pill, draft eye toggle & /v1 hint", { skip: !chromium }, async t => {
  const browser = await launchBrowser();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 1220, height: 900 }, reducedMotion: "reduce" });
  page.setDefaultTimeout(5000);
  await page.setContent('<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready><body><div id="modelWorkspace"></div></body></html>');
  for (const css of ["tokens.css", "styles.css", "models-page.css"]) {
    await page.addStyleTag({ content: readPage(css) });
  }
  await page.addScriptTag({ content: readPage("workbench-page.js") });
  await page.addScriptTag({ content: readPage("models-page.js") });

  await page.evaluate(async () => {
    window.savedPayloads = [];
    let currentSettings = {
      enabled: true,
      backend: "online_api",
      endpoints: [{
        id: "ep-1",
        name: "中转生图",
        enabled: true,
        platform: "openai",
        model: "gpt-image-1",
        base_url: "https://relay.example.com/v1",
        width: 1024,
        height: 1024,
        timeout_seconds: 180,
        api_key_set: true,
        api_key_hint: "sk-••••1111",
        quality: "",
        response_format: "",
        max_reference_images: 4,
      }],
      comfyui: { base_url: "", timeout_seconds: 300, workflows: {}, api_key_set: false, api_key_hint: "" },
      sd_webui: { base_url: "", timeout_seconds: 300, parameters: {}, api_key_set: false, api_key_hint: "" },
      network: { download_proxy_set: true, download_proxy_hint: "http://127.0.0.1:7890", use_environment_proxy: false },
      operation_routes: { generate: ["online:ep-1"], edit: [] },
    };
    const respond = async (method, route, body) => {
      if (route === "model" || route === "model/status") return { providers: [], tasks: [], host_state: "running" };
      if (route === "model/image") {
        return {
          actions: [{ action: "image.generate", enabled: true, loaded: true, current: true, registered: true, state: "ready", diagnostic_code: "" }],
          enabled: { "image.generate": true, "image.edit": false, "image.mask_edit": false },
          module: { state: "running" },
          authorization: "checked_for_each_invocation",
        };
      }
      if (route === "model/image-schema") return { image_provider_group: {} };
      if (route === "model/image/output") {
        return { revision: "rev-1", host_registered: true, limits: { max_endpoints: 24 }, nai: { installed: false, available: false, operations: [] }, settings: structuredClone(currentSettings) };
      }
      if (route === "model/image/output/save") {
        window.savedPayloads.push(structuredClone(body));
        const next = structuredClone(body.changes);
        const rawKey = next.endpoints?.[0]?.api_key || "";
        const rawProxy = next.network?.download_proxy || "";
        if (rawKey) {
          next.endpoints[0].api_key = "";
          next.endpoints[0].api_key_set = true;
          next.endpoints[0].api_key_hint = "sk-••••" + rawKey.slice(-4);
        }
        if (rawProxy) {
          next.network.download_proxy = "";
          next.network.download_proxy_set = true;
          next.network.download_proxy_hint = rawProxy;
        }
        currentSettings = next;
        return { revision: "rev-2", host_registered: true, auto_reconnected: false, limits: { max_endpoints: 24 }, nai: { installed: false, available: false, operations: [] }, settings: structuredClone(currentSettings) };
      }
      return {};
    };
    window.AstrBotPluginPage = {
      apiGet: r => respond("GET", r, null),
      apiPost: (r, b) => respond("POST", r, b),
    };
    window.CompanionProduct = {
      hosted: () => true,
      role: () => ({ role_id: "r1", model_api: "/astrbot_plugin_private_companion/model" }),
      identity: () => ({ installation_id: "inst", operator_id: "op" }),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => Promise.resolve(window.AstrBotPluginPage),
    };
    window.CompanionModelsPage.mount(document.getElementById("modelWorkspace"), { initialTab: "image" });
  });

  const apiKeyInput = page.locator('[data-img-config-field="endpoints.0.api_key"]');
  await apiKeyInput.waitFor();
  const keyPill = page.locator('[data-secret-pill="img.endpoints.0.api_key"]');
  const eyeBtn = page.locator('[data-secret-eye="img.endpoints.0.api_key"]');
  assert.match(await keyPill.innerText(), /✓ 已保存 · sk-••••1111/);
  assert.equal(await eyeBtn.isHidden(), true, "eye button must stay hidden when draft is empty");

  await apiKeyInput.fill("sk-demo-new-secret-9999");
  assert.match(await keyPill.innerText(), /待保存新密钥/);
  assert.equal(await eyeBtn.isVisible(), true, "eye button appears only for non-empty draft");
  await eyeBtn.click();
  assert.equal(await apiKeyInput.getAttribute("type"), "text");
  await eyeBtn.click();
  assert.equal(await apiKeyInput.getAttribute("type"), "password");
  await page.locator('[data-img-config-field="endpoints.0.model"]').focus();
  assert.equal(await apiKeyInput.inputValue(), "sk-demo-new-secret-9999", "API key MUST NOT wipe on blur!");

  const urlInput = page.locator('[data-img-config-field="endpoints.0.base_url"]');
  const urlHint = page.locator('[data-img-url-hint="endpoints.0"]');
  assert.equal(await urlHint.isHidden(), true);
  await urlInput.fill("https://relay.example.com");
  assert.equal(await urlHint.isVisible(), true);
  assert.match(await urlHint.innerText(), /\/v1/);
  await urlInput.fill("https://relay.example.com/v1");
  assert.equal(await urlHint.isHidden(), true);

  await page.locator('[data-collapsible-id="models.image-advanced"] > summary').click();
  const proxyInput = page.locator('[data-img-config-field="network.download_proxy"]');
  const proxyPill = page.locator('[data-secret-pill="img.network.download_proxy"]');
  assert.match(await proxyPill.innerText(), /✓ 已保存 · http:\/\/127\.0\.0\.1:7890/);
  await urlInput.click();
  await urlInput.fill("https://relay2.example.com/v1");
  await proxyInput.click();
  await proxyInput.type("http://127.0.0.1:7891");
  assert.equal(await page.evaluate(() => document.activeElement?.getAttribute("data-img-config-field")), "network.download_proxy", "clicking from edited base_url to download_proxy must keep focus");
  assert.equal(await proxyInput.inputValue(), "http://127.0.0.1:7891", "base_url change must NOT drop download_proxy input");
  assert.equal(await page.locator('[data-img-route-card="online:ep-1"] .model-img-route-host').innerText(), "relay2.example.com");
  assert.match(await proxyPill.innerText(), /待保存新配置/);
  await page.locator('[data-img-config-field="endpoints.0.model"]').focus();
  assert.equal(await proxyInput.inputValue(), "http://127.0.0.1:7891", "download_proxy MUST NOT wipe on blur!");

  await page.locator("[data-img-config-save]").click();
  await page.waitForFunction(() => window.savedPayloads.length === 1);
  assert.equal(await apiKeyInput.inputValue(), "");
  assert.equal(await eyeBtn.isHidden(), true, "eye button MUST disappear immediately after save");
  assert.match(await keyPill.innerText(), /✓ 已保存 · sk-••••9999/);
  const advDetails = page.locator('[data-collapsible-id="models.image-advanced"]');
  if (!(await advDetails.evaluate(el => el.open))) {
    await page.locator('[data-collapsible-id="models.image-advanced"] > summary').click();
  }
  assert.match(await proxyPill.innerText(), /✓ 已保存 · http:\/\/127\.0\.0\.1:7891/);
});

test("Browser: native-extension-panel retains typed secret across sibling toggle & supports explicit clear", { skip: !chromium }, async t => {
  const browser = await launchBrowser();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 1220, height: 900 }, reducedMotion: "reduce" });
  page.setDefaultTimeout(5000);
  await page.setContent('<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready><body><div id="nativeRoot"></div></body></html>');
  for (const css of ["tokens.css", "styles.css", "native-extension-panel.css"]) {
    await page.addStyleTag({ content: readPage(css) });
  }
  const realityDir = path.join(ROOT, "astrbot_host", "native_extensions", "reality");
  const schema = JSON.parse(fs.readFileSync(path.join(realityDir, "settings-schema.json"), "utf8"));
  const defaults = JSON.parse(fs.readFileSync(path.join(realityDir, "settings-defaults.json"), "utf8"));
  defaults.mobile.enabled = true;
  defaults.mobile.amap_reverse_geocode_enabled = true;
  defaults.mobile.amap_api_key = "";
  defaults.mobile.amap_api_key_configured = false;
  defaults.mobile.amap_api_key_hint = "";
  defaults.mobile.pairing_token = "";
  defaults.mobile.pairing_token_configured = true;
  defaults.mobile.pairing_token_hint = "tok_••••5678";

  await page.evaluate(({ schema, defaults }) => {
    window.configuredUpdates = [];
    window.record = { settings: defaults, schema, revision: "rev-native-1", runtime: { state: "running", error_code: null } };
    window.CompanionProduct = {
      provider: () => ({ capability_id: "reality", extension_id: "reality", owner: "companion_v2", desired_state: "active", assembled: true, installed_revision: 1 }),
      errorLabel: () => "",
      refreshIntegrations: async () => {},
      target: () => ({ scope_kind: "private", participant_id: "42" }),
      request: async (method, endpoint, body) => {
        if (method === "GET") return { extensions: { reality: structuredClone(window.record) } };
        if (endpoint === "extensions/configure") {
          window.configuredUpdates.push(structuredClone(body.updates));
          if (body.updates?.mobile?.clear_pairing_token) {
            window.record.settings.mobile.pairing_token_configured = false;
            window.record.settings.mobile.pairing_token_hint = "";
          }
          if (body.updates?.mobile?.amap_api_key) {
            window.record.settings.mobile.amap_api_key_configured = true;
            window.record.settings.mobile.amap_api_key_hint = "amap_••••" + body.updates.mobile.amap_api_key.slice(-4);
          }
          window.record.revision = "rev-native-2";
          return structuredClone(window.record);
        }
        return {};
      },
    };
  }, { schema, defaults });
  await page.addScriptTag({ content: readPage("native-extension-management.js") });
  await page.addScriptTag({ content: readPage("native-extension-panel.js") });

  await page.evaluate(() => {
    window.panel = window.CompanionNativeExtensionPanel.mount(document.getElementById("nativeRoot"), {
      extensionId: "reality",
      onlyGroup: "mobile",
    });
  });
  await page.locator("[data-native-form]").waitFor();
  await page.locator('[data-mobile-config-section="location"] > summary').click();

  const amapInput = page.locator('[data-field="mobile.amap_api_key"] input[data-native-field]');
  const amapPill = page.locator('[data-field="mobile.amap_api_key"] [data-native-secret-pill]');
  const amapEye = page.locator('[data-field="mobile.amap_api_key"] [data-native-secret-eye]');
  assert.match(await amapPill.innerText(), /未配置/);
  assert.equal(await amapEye.isHidden(), true);

  await amapInput.fill("amap_draft_key_8899");
  assert.match(await amapPill.innerText(), /待保存新密钥/);
  assert.equal(await amapEye.isVisible(), true);

  const geoSwitch = page.locator('[data-field="mobile.amap_reverse_geocode_enabled"] input[type="checkbox"]');
  await geoSwitch.uncheck();
  await geoSwitch.check();
  const amapInputAfter = page.locator('[data-field="mobile.amap_api_key"] input[data-native-field]');
  assert.equal(await amapInputAfter.inputValue(), "amap_draft_key_8899", "sibling toggle re-render MUST retain typed secret!");
  const amapPlaceholder = await amapInputAfter.getAttribute("placeholder");
  assert.equal(amapPlaceholder, "尚未配置", "unsaved draft must NOT falsely flip placeholder to 已配置!");

  const pairPill = page.locator('[data-field="mobile.pairing_token"] [data-native-secret-pill]');
  assert.match(await pairPill.innerText(), /✓ 已保存 · tok_••••5678/);
  const pairClear = page.locator('[data-field="mobile.pairing_token"] [data-native-secret-clear]');
  await pairClear.check();
  assert.match(await pairPill.innerText(), /⚠ 保存后清除/);

  await page.locator("[data-native-save]").click();
  await page.waitForFunction(() => window.configuredUpdates.length === 1);
  const sent = await page.evaluate(() => window.configuredUpdates[0]);
  assert.equal(sent.mobile.amap_api_key, "amap_draft_key_8899");
  assert.equal(sent.mobile.clear_pairing_token, true);
});

test("Lookalike: weather-source-page binds draft.jwt_private_key and screen-access binds draftToken across re-renders", () => {
  const src = readPage("weather-source-page.js");
  assert.match(src, /id="weather-source-jwt-key"[^>]*>\$\{esc\(draft\.jwt_private_key \|\| ""\)\}<\/textarea>/);
  const screenSrc = readPage("screen-access.js");
  assert.match(screenSrc, /name="screen-source-token"[^>]*value="\$\{escapeHTML\(draftToken\)\}"/);
});
