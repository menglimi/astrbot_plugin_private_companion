"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGES = path.join(ROOT, "pages", "陪伴小屋");
const qrSource = fs.readFileSync(path.join(PAGES, "local-qr-svg.js"), "utf8");
const searchEngineSource = fs.readFileSync(path.join(PAGES, "search-engine.js"), "utf8");
const panelSource = fs.readFileSync(path.join(PAGES, "native-extension-panel.js"), "utf8");
const panelCss = fs.readFileSync(path.join(PAGES, "native-extension-panel.css"), "utf8");
const schema = JSON.parse(fs.readFileSync(path.join(ROOT, "astrbot_host/native_extensions/reality/settings-schema.json"), "utf8"));
const defaults = JSON.parse(fs.readFileSync(path.join(ROOT, "astrbot_host/native_extensions/reality/settings-defaults.json"), "utf8"));

const settle = () => new Promise(resolve => setImmediate(resolve));

function createClassList(initial = []) {
  const set = new Set(initial);
  return {
    add(...names) { names.forEach(n => set.add(n)); },
    remove(...names) { names.forEach(n => set.delete(n)); },
    toggle(name, force) {
      if (force === undefined) {
        if (set.has(name)) { set.delete(name); return false; }
        set.add(name); return true;
      }
      if (force) set.add(name);
      else set.delete(name);
      return Boolean(force);
    },
    contains(name) { return set.has(name); },
  };
}

function createInteractiveDom() {
  const listeners = new Map();
  let html = "";
  const state = {
    searchInput: null,
    clearBtn: null,
    qrUrlInput: null,
    qrWarningBox: null,
    qrGenerateBtn: null,
    qrNotice: null,
    qrPinInline: null,
    qrChips: [],
    qrCustomChip: null,
    topMatchesBanner: null,
    noResults: null,
    statusNotice: null,
    deviceNotice: null,
    tokenResult: null,
    qrSectionTarget: null,
    devicesSectionTarget: null,
    manualTokenDetails: null,
  };

  function makeElement(tag, attrs = {}) {
    const el = {
      tagName: tag.toUpperCase(),
      hidden: Boolean(attrs.hidden),
      disabled: Boolean(attrs.disabled),
      open: Boolean(attrs.open),
      value: attrs.value ?? "",
      textContent: attrs.textContent ?? "",
      innerHTML: attrs.innerHTML ?? "",
      dataset: {...(attrs.dataset || {})},
      classList: createClassList(attrs.classes || []),
      style: {},
      scrolled: false,
      focused: false,
      selected: false,
      parentElement: null,
      focus() { this.focused = true; },
      select() { this.selected = true; },
      scrollIntoView() { this.scrolled = true; },
      hasAttribute(name) { return Boolean(attrs.attrs?.includes(name)); },
      getAttribute(name) { return attrs.attrMap?.[name] ?? null; },
      setAttribute(name, val) {
        attrs.attrMap = attrs.attrMap || {};
        attrs.attrMap[name] = String(val);
      },
      closest(sel) {
        if (sel === "button" && tag.toLowerCase() === "button") return el;
        return null;
      },
      querySelectorAll() { return []; },
    };
    return el;
  }

  const root = {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(value) {
      html = String(value);
      const searchVal = /data-native-search value="([^"]*)"/.exec(html);
      state.searchInput = makeElement("input", {
        value: searchVal ? searchVal[1] : "",
        attrs: ["data-native-search"],
      });
      state.clearBtn = makeElement("button", {
        hidden: /data-mobile-search-clear[^>]*\bhidden\b/.test(html),
        attrs: ["data-mobile-search-clear"],
      });
      const qrUrlMatch = /data-mobile-qr-url value="([^"]*)"/.exec(html);
      state.qrUrlInput = makeElement("input", {
        value: qrUrlMatch ? qrUrlMatch[1] : "",
        attrs: ["data-mobile-qr-url"],
      });
      const warnHidden = /data-mobile-qr-warning-box[^>]*\bhidden\b/.test(html);
      const warnTextMatch = /data-mobile-qr-warning-box[^>]*>([^<]*)</.exec(html);
      state.qrWarningBox = makeElement("p", {
        hidden: warnHidden,
        textContent: warnTextMatch ? warnTextMatch[1] : "",
        classes: /mobile-qr-warning is-error/.test(html) ? ["is-error"] : (/mobile-qr-warning is-warn/.test(html) ? ["is-warn"] : []),
      });
      const genDisabled = /data-mobile-qr-generate[^>]*\bdisabled\b/.test(html);
      state.qrGenerateBtn = makeElement("button", {
        disabled: genDisabled,
        attrs: ["data-mobile-qr-generate"],
      });
      const pinInlineMatch = /class="button small mobile-qr-pin-inline"[^>]*data-mobile-pin-url="([^"]*)"([^>]*)>/.exec(html);
      state.qrPinInline = makeElement("button", {
        hidden: pinInlineMatch ? /\bhidden\b/.test(pinInlineMatch[2]) : true,
        dataset: {mobilePinUrl: pinInlineMatch ? pinInlineMatch[1] : ""},
      });
      state.qrNotice = makeElement("p", {});
      state.statusNotice = makeElement("p", {});
      state.deviceNotice = makeElement("p", {});
      state.tokenResult = makeElement("p", {});
      state.topMatchesBanner = makeElement("div", {hidden: true});
      state.noResults = makeElement("p", {hidden: true});
      state.qrSectionTarget = makeElement("div", {attrs: ["data-mobile-qr-section"]});
      state.devicesSectionTarget = makeElement("section", {attrs: ["data-mobile-devices-section"]});
      state.manualTokenDetails = makeElement("details", {open: false, attrs: ["data-mobile-manual-token"]});
      state.qrChips = [];
      const chipRe = /class="mobile-qr-chip([^"]*)"[^>]*data-mobile-qr-chip-url="([^"]+)"/g;
      let cm;
      while ((cm = chipRe.exec(html)) !== null) {
        state.qrChips.push(makeElement("button", {
          classes: cm[1].includes("is-active") ? ["is-active"] : [],
          dataset: {mobileQrChipUrl: cm[2]},
        }));
      }
      state.qrCustomChip = makeElement("button", {attrs: ["data-mobile-qr-chip-custom"]});
    },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type) { listeners.delete(type); },
    contains() { return true; },
    setAttribute() {},
    querySelector(sel) {
      if (sel === "[data-native-search]") return state.searchInput;
      if (sel === "[data-mobile-search-clear]") return state.clearBtn;
      if (sel === "[data-mobile-qr-url]") return state.qrUrlInput;
      if (sel === "[data-mobile-qr-warning-box]") return state.qrWarningBox;
      if (sel === "[data-mobile-qr-generate]") return state.qrGenerateBtn;
      if (sel === "[data-mobile-qr-notice]") return state.qrNotice;
      if (sel === ".mobile-qr-pin-inline") return state.qrPinInline;
      if (sel === "[data-mobile-qr-chip-custom]") return state.qrCustomChip;
      if (sel === "[data-mobile-search-top-matches]") return state.topMatchesBanner;
      if (sel === ".native-extension-no-results") return state.noResults;
      if (sel === "[data-mobile-status-notice]") return state.statusNotice;
      if (sel === "[data-mobile-device-notice]") return state.deviceNotice;
      if (sel === "[data-mobile-token-result]") return state.tokenResult;
      if (sel === "[data-native-save]") return {disabled: false};
      if (sel === "[data-native-reload]") return {disabled: false, textContent: ""};
      if (sel === "[data-native-notice]") return {textContent: "", classList: createClassList()};
      if (sel === "[data-native-lifecycle]") return {innerHTML: ""};
      if (sel.includes("data-mobile-qr-section")) return state.qrSectionTarget;
      if (sel.includes("data-mobile-devices-section")) return state.devicesSectionTarget;
      if (sel.includes("data-mobile-manual-token")) return state.manualTokenDetails;
      return null;
    },
    querySelectorAll(sel) {
      if (sel === "[data-mobile-qr-chip-url]") return state.qrChips;
      return [];
    },
    fire(type, event) { listeners.get(type)?.(event); },
    state,
  };
  return root;
}

function mountQrPanel({mobileConfig = {}, onRequest, confirmResult = true} = {}) {
  const settings = structuredClone(defaults);
  settings.mobile.enabled = true;
  settings.mobile.pairing_token_configured = true;
  settings.mobile.public_base_url = mobileConfig.public_base_url ?? "";
  const record = {
    settings,
    schema: structuredClone(schema),
    revision: "rev-qr-1",
    runtime: {state: "running", error_code: null},
    management: {
      configuration: {
        mobile: {
          enabled: true,
          running: true,
          bound_port: 6322,
          pairing_token_configured: true,
          core_user_id: "42",
          allowed_user_id: "42",
          public_base_url: "",
          default_url: "http://100.64.0.10:6322",
          suggested_urls: [
            {url: "http://100.64.0.10:6322", ip: "100.64.0.10", kind: "tailscale", label: "Tailscale (100.64.0.10)", priority: 10},
            {url: "http://192.168.1.50:6322", ip: "192.168.1.50", kind: "lan", label: "局域网 (192.168.1.50)", priority: 20},
          ],
          devices: [
            {
              device_id: "dev_android_1",
              device_name: "Pixel 9 Pro",
              user_id: "42",
              online: true,
              last_seen_at: Math.floor(Date.now() / 1000) - 30,
              active_refresh_tokens: 1,
              refresh_expires_at: Math.floor(Date.now() / 1000) + 29 * 86400,
              pending_host_validation: false,
            },
          ],
          ...mobileConfig,
        },
      },
      mobile_observations: [{
        user_id: "42",
        connections: [{device_id: "dev_android_1", device_name: "Pixel 9 Pro", online: true, last_seen_at: Math.floor(Date.now() / 1000) - 30}],
        device: {}, location: {}, activity: {}, telemetry: {},
      }],
    },
  };
  const calls = [];
  const copied = [];
  const highlighted = [];
  const windowObj = {
    CompanionSearchHighlight: target => highlighted.push(target),
    CompanionConfirm: async opts => { calls.push({kind: "confirm", opts}); return confirmResult; },
    CompanionProduct: {
      request: async (method, endpoint, body) => {
        calls.push({method, endpoint, body: body ? structuredClone(body) : null});
        if (onRequest) {
          const custom = await onRequest(method, endpoint, body, record);
          if (custom !== undefined) return custom;
        }
        if (method === "GET" && endpoint === "extensions") {
          return {extensions: {reality: structuredClone(record)}};
        }
        if (method === "POST" && endpoint === "extensions/action" && body?.action === "mobile_qr_code") {
          const base = body.payload?.base_url || "http://100.64.0.10:6322";
          return {
            ok: true,
            result: {
              qr_code: "qr_test_code_1234567890",
              qr_uri: `companion://pair?url=${encodeURIComponent(base)}&code=qr_test_code_1234567890&v=2`,
              base_url: base,
              expires_in: 120,
              expires_at: Math.floor(Date.now() / 1000) + 120,
            },
          };
        }
        if (method === "POST" && endpoint === "extensions/action" && body?.action === "mobile_revoke_device") {
          record.management.configuration.mobile.devices = [];
          return {ok: true, result: {revoked: true, device_id: body.payload?.device_id}};
        }
        if (method === "POST" && endpoint === "extensions/action" && body?.action === "mobile_pairing_token") {
          return {ok: true, result: {pairing_token: "new-rotated-token-abc", running: true}};
        }
        if (method === "POST" && endpoint === "extensions/configure") {
          if (body?.updates?.mobile?.public_base_url !== undefined) {
            record.settings.mobile.public_base_url = body.updates.mobile.public_base_url;
            record.management.configuration.mobile.public_base_url = body.updates.mobile.public_base_url;
          }
          record.revision = "rev-qr-2";
          return structuredClone(record);
        }
        throw new Error(`unexpected ${method} ${endpoint}`);
      },
      extension: () => ({owner: "companion_v2", assembled: true, desired_state: "active", installed_revision: 1}),
      errorLabel: () => "",
      refreshIntegrations: async () => {},
    },
  };
  const sandbox = vm.createContext({
    window: windowObj,
    document: {activeElement: null, body: {}, documentElement: {dataset: {}}},
    console, Intl, Date, Object, Set, Map, JSON, structuredClone, encodeURIComponent,
    setTimeout, clearTimeout,
    navigator: {clipboard: {writeText: async text => { copied.push(text); }}},
    crypto: {randomUUID: () => "op-qr-1"},
  });
  vm.runInContext(qrSource, sandbox);
  vm.runInContext(searchEngineSource, sandbox);
  vm.runInContext(panelSource, sandbox);
  const root = createInteractiveDom();
  const panel = sandbox.window.CompanionNativeExtensionPanel.mount(root, {extensionId: "reality", onlyGroup: "mobile"});
  return {panel, root, calls, copied, highlighted, sandbox, record};
}

test("local-qr-svg renders valid zero-dependency ISO/IEC 18004 SVG with high-contrast quiet zone", () => {
  const sandbox = vm.createContext({window: {}, Uint8Array, Array, Math, String, Number});
  vm.runInContext(qrSource, sandbox);
  const svg = sandbox.window.CompanionLocalQr.renderSvg("companion://pair?url=http%3A%2F%2F100.64.0.10%3A6322&code=abc123&v=2");
  assert.match(svg, /^<svg[^>]*class="mobile-qr-svg"/);
  assert.match(svg, /fill="#ffffff"/);
  assert.match(svg, /fill="#1d2620"/);
  assert.match(svg, /shape-rendering="crispEdges"/);
});

test("首屏扫码配对卡片、Tailscale/LAN 切换、回环与 6185 端口拦截、一键设为固定外部地址", async () => {
  const {panel, root, calls} = mountQrPanel();
  await settle(); await settle();

  // First-screen golden-spot QR card + collapsed manual token fold + paired devices card
  assert.match(root.innerHTML, /<h3 id="mobilePairingTitle">手机扫码配对<\/h3>/);
  assert.match(root.innerHTML, /data-mobile-qr-section/);
  assert.match(root.innerHTML, /<details class="mobile-manual-token-fold" data-mobile-manual-token/);
  assert.match(root.innerHTML, /data-mobile-devices-section/);
  assert.match(root.innerHTML, /自动探测/);
  assert.match(root.innerHTML, /设为固定外部地址/);
  assert.equal(root.state.qrUrlInput.value, "http://100.64.0.10:6322");

  // Switch chip to LAN
  const lanChip = root.state.qrChips.find(c => c.dataset.mobileQrChipUrl === "http://192.168.1.50:6322");
  assert.ok(lanChip);
  root.fire("click", {target: lanChip});
  assert.equal(panel.mobileQrBaseUrl, "http://192.168.1.50:6322");
  assert.equal(root.state.qrGenerateBtn.disabled, false);

  // Loopback URL triggers blocking error
  root.state.qrUrlInput.value = "http://127.0.0.1:6322";
  root.fire("input", {type: "input", target: root.state.qrUrlInput});
  assert.equal(root.state.qrWarningBox.hidden, false);
  assert.match(root.state.qrWarningBox.textContent, /127\.0\.0\.1/);
  assert.equal(root.state.qrGenerateBtn.disabled, true);

  // Dashboard port 6185 triggers blocking error
  root.state.qrUrlInput.value = "http://100.64.0.10:6185";
  root.fire("input", {type: "input", target: root.state.qrUrlInput});
  assert.equal(root.state.qrWarningBox.hidden, false);
  assert.match(root.state.qrWarningBox.textContent, /6185/);
  assert.equal(root.state.qrGenerateBtn.disabled, true);

  // Pin valid Tailscale URL saves mobile.public_base_url via extensions/configure
  await panel.pinMobilePublicBaseUrl("http://100.64.0.10:6322");
  await settle();
  const cfgCall = calls.find(c => c.endpoint === "extensions/configure");
  assert.ok(cfgCall);
  assert.equal(cfgCall.body.updates.mobile.public_base_url, "http://100.64.0.10:6322");
  assert.match(panel.mobileQuickPinNotice, /已设为固定外部地址/);

  panel.stop();
});

test("生成二维码、防截屏遮罩、复制配对链接、轮换主令牌立即作废二维码、单设备吊销", async () => {
  const {panel, root, calls, copied} = mountQrPanel();
  await settle(); await settle();

  // Generate QR
  await panel.generateMobileQr(root.state.qrGenerateBtn);
  await settle();
  assert.ok(panel.mobileQr?.qr_uri.startsWith("companion://pair?"));
  assert.match(root.innerHTML, /<svg[^>]*class="mobile-qr-svg"/);
  assert.match(root.innerHTML, /data-mobile-qr-countdown-label/);
  assert.match(root.innerHTML, /data-mobile-qr-mask-toggle/);

  // Toggle anti-screen-capture mask ON and OFF
  panel.toggleMobileQrMask();
  assert.equal(panel.mobileQrMasked, true);
  assert.match(root.innerHTML, /mobile-qr-stage is-masked/);
  assert.match(root.innerHTML, /防截屏遮罩已开启/);
  panel.toggleMobileQrMask();
  assert.equal(panel.mobileQrMasked, false);

  // Copy companion://pair URI
  await panel.copyMobileQrUri();
  assert.equal(copied.length, 1);
  assert.ok(copied[0].startsWith("companion://pair?"));

  // Paired device card displays 30d refresh remaining & single-device revoke works
  assert.match(root.innerHTML, /Pixel 9 Pro/);
  assert.match(root.innerHTML, /30天续签 · 剩余 \d+ 天/);
  assert.match(root.innerHTML, /data-mobile-revoke-device="dev_android_1"/);
  await panel.revokeMobileDevice("dev_android_1", "Pixel 9 Pro");
  await settle();
  const revokeCall = calls.find(c => c.endpoint === "extensions/action" && c.body?.action === "mobile_revoke_device");
  assert.ok(revokeCall);
  assert.equal(revokeCall.body.payload.device_id, "dev_android_1");

  // Re-generate QR, then rotating master pairing token immediately invalidates active QR
  await panel.generateMobileQr(root.state.qrGenerateBtn);
  assert.ok(panel.mobileQr);
  await panel.mobileToken("rotate");
  await settle();
  assert.equal(panel.mobileQr, null);
  assert.match(panel.mobileQrNotice, /旧二维码.*已失效/);

  panel.stop();
});

test("本页「查找设置项」搜索「二维码」「扫码」「已配对设备」命中顶部功能卡且不误报空结果", async () => {
  const {panel, root, highlighted} = mountQrPanel();
  await settle(); await settle();

  for (const q of ["二维码", "扫码", "扫码配对", "已配对设备", "Tailscale"]) {
    panel.query = q;
    panel.filter();
    assert.equal(root.state.topMatchesBanner.hidden, false, `expected top card match banner for "${q}"`);
    assert.equal(root.state.noResults.hidden, true, `must not show empty-results notice for "${q}"`);
    assert.match(root.state.topMatchesBanner.innerHTML, /data-mobile-search-jump=/);
  }

  // Clicking jump selector scrolls & highlights the target card
  panel.jumpMobileSearchTarget("[data-mobile-qr-section], #mobilePairingTitle");
  assert.equal(root.state.qrSectionTarget.scrolled, true);
  assert.equal(highlighted.includes(root.state.qrSectionTarget), true);

  panel.jumpMobileSearchTarget("[data-mobile-manual-token], #mobilePairingTitle");
  assert.equal(root.state.manualTokenDetails.open, true);

  panel.stop();
});

test("桌面二维码面板每 2 秒轮询 mobile_qr_status，手机扫码后自动收起二维码并刷新设备列表", async () => {
  let pollCount = 0;
  let scheduledPollCallback = null;
  const scheduledDelays = [];
  const origSetTimeout = global.setTimeout;
  const origClearTimeout = global.clearTimeout;
  const fakeTimers = new Map();
  let nextTimerId = 1;
  global.setTimeout = (fn, ms) => {
    const id = nextTimerId++;
    scheduledDelays.push(ms);
    if (ms === 2000) scheduledPollCallback = fn;
    const handle = {id, unref() {}};
    fakeTimers.set(id, fn);
    return handle;
  };
  global.clearTimeout = handle => {
    if (handle && typeof handle === "object") fakeTimers.delete(handle.id);
  };
  try {
    const {panel, root, calls} = mountQrPanel({
      onRequest: async (method, endpoint, body) => {
        if (endpoint === "extensions/action" && body?.action === "mobile_qr_code") {
          return {
            result: {
              qr_id: "qr_poll_test_1",
              uri: "companion://pair?v=2&base=http%3A%2F%2F100.64.0.10%3A6322&code=poll_code_1",
              code: "poll_code_1",
              base_url: "http://100.64.0.10:6322",
              ttl_seconds: 120,
              expires_at: Math.floor(Date.now() / 1000) + 120,
            },
          };
        }
        if (endpoint === "extensions/action" && body?.action === "mobile_qr_status") {
          pollCount += 1;
          if (pollCount === 1) {
            return {result: {qr_id: "qr_poll_test_1", state: "pending"}};
          }
          return {result: {qr_id: "qr_poll_test_1", state: "claimed", device_id: "dev_new_9", device_name: "Xiaomi 15 Ultra"}};
        }
        return undefined;
      },
    });
    await settle(); await settle();
    await panel.generateMobileQr(root.state.qrGenerateBtn);
    await settle();
    assert.ok(panel.mobileQr);
    assert.equal(panel.mobileQr.qr_id, "qr_poll_test_1");
    assert.ok(scheduledDelays.includes(2000), "expected 2000ms QR status poll timer");
    assert.equal(typeof scheduledPollCallback, "function");

    // First poll: pending -> QR stays active and schedules next 2000ms poll.
    const firstPoll = scheduledPollCallback;
    scheduledPollCallback = null;
    await firstPoll();
    assert.ok(panel.mobileQr, "QR should remain open while pending");
    assert.equal(typeof scheduledPollCallback, "function");

    // Second poll: claimed -> QR closes automatically with celebratory notice and reloads devices.
    const loadsBefore = calls.filter(c => c.method === "GET" && c.endpoint === "extensions").length;
    await scheduledPollCallback();
    await settle();
    assert.equal(panel.mobileQr, null, "QR should auto-clear once claimed");
    assert.match(panel.mobileQrNotice, /Xiaomi 15 Ultra.*配对成功/);
    const loadsAfter = calls.filter(c => c.method === "GET" && c.endpoint === "extensions").length;
    assert.ok(loadsAfter > loadsBefore, "expected device list reload after QR claim");
    panel.stop();
  } finally {
    global.setTimeout = origSetTimeout;
    global.clearTimeout = origClearTimeout;
  }
});

test("mobile V2 CSS 严格零 rgba、零硬编码 hex 颜色", () => {
  assert.doesNotMatch(panelCss, /rgba\s*\(/i);
  const startIdx = panelCss.indexOf("/* 移动网关 V2");
  assert.ok(startIdx > 0, "expected mobile V2 CSS block");
  const endIdx = panelCss.indexOf(".mobile-recent-list", startIdx);
  const v2Css = panelCss.slice(startIdx, endIdx > startIdx ? endIdx : undefined);
  assert.doesNotMatch(v2Css, /#[0-9a-f]{3,8}\b/i);
});
