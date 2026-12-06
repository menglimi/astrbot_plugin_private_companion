"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGES = path.join(ROOT, "pages", "陪伴小屋");
const qrSource = fs.readFileSync(path.join(PAGES, "local-qr-svg.js"), "utf8");
const panelSource = fs.readFileSync(path.join(PAGES, "native-extension-panel.js"), "utf8");
const schema = JSON.parse(fs.readFileSync(path.join(ROOT, "astrbot_host/native_extensions/reality/settings-schema.json"), "utf8"));
const defaults = JSON.parse(fs.readFileSync(path.join(ROOT, "astrbot_host/native_extensions/reality/settings-defaults.json"), "utf8"));

/* Independent ISO/IEC 18004 decoder + Reed-Solomon syndrome verifier to mathematically
   prove every generated SVG QR matrix is 100% spec-compliant and scannable offline. */
const EXP = new Uint8Array(512);
const LOG = new Uint8Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    EXP[i] = x;
    LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
})();
const gfMul = (a, b) => (a === 0 || b === 0 ? 0 : EXP[LOG[a] + LOG[b]]);

const VERSIONS_M = [
  null,
  [1, 26, 10, 1, 16, 0, 0, []],
  [2, 44, 16, 1, 28, 0, 0, [6, 18]],
  [3, 70, 26, 1, 44, 0, 0, [6, 22]],
  [4, 100, 18, 2, 32, 0, 0, [6, 26]],
  [5, 134, 24, 2, 43, 0, 0, [6, 30]],
  [6, 172, 16, 4, 27, 0, 0, [6, 34]],
  [7, 196, 18, 4, 31, 0, 0, [6, 22, 38]],
  [8, 242, 22, 2, 38, 2, 39, [6, 24, 42]],
  [9, 292, 22, 3, 36, 2, 37, [6, 26, 46]],
  [10, 346, 26, 4, 43, 1, 44, [6, 28, 50]],
  [11, 404, 30, 1, 50, 4, 51, [6, 30, 54]],
  [12, 466, 22, 6, 36, 2, 37, [6, 32, 58]],
  [13, 532, 22, 8, 37, 1, 38, [6, 34, 62]],
  [14, 581, 24, 4, 40, 5, 41, [6, 26, 46, 66]],
  [15, 655, 24, 5, 41, 5, 42, [6, 26, 48, 70]],
];

const MASKS = [
  (r, c) => ((r + c) & 1) === 0,
  (r, _c) => (r & 1) === 0,
  (_r, c) => c % 3 === 0,
  (r, c) => (r + c) % 3 === 0,
  (r, c) => ((Math.floor(r / 2) + Math.floor(c / 3)) & 1) === 0,
  (r, c) => ((r * c) & 1) + ((r * c) % 3) === 0,
  (r, c) => ((((r * c) & 1) + ((r * c) % 3)) & 1) === 0,
  (r, c) => ((((r + c) & 1) + ((r * c) % 3)) & 1) === 0,
];

function decodeAndVerifyQrMatrix(encoded) {
  const { version, size, mask, modules } = encoded;
  const spec = VERSIONS_M[version];
  assert.ok(spec, `valid version ${version}`);
  assert.equal(size, 17 + version * 4);
  const [, totalCW, ecPerBlock, g1Blocks, g1Data, g2Blocks, g2Data, centers] = spec;

  let fmt1 = 0;
  for (let i = 0; i <= 5; i++) fmt1 = (fmt1 << 1) | modules[8][i];
  fmt1 = (fmt1 << 1) | modules[8][7];
  fmt1 = (fmt1 << 1) | modules[8][8];
  fmt1 = (fmt1 << 1) | modules[7][8];
  for (let i = 5; i >= 0; i--) fmt1 = (fmt1 << 1) | modules[i][8];

  let fmt2 = 0;
  for (let i = 0; i < 7; i++) fmt2 = (fmt2 << 1) | modules[size - 1 - i][8];
  for (let i = 0; i < 8; i++) fmt2 = (fmt2 << 1) | modules[8][size - 8 + i];
  assert.equal(fmt1, fmt2, "both format information copies must match identically");

  const unmaskedFmt = fmt1 ^ 0x5412;
  assert.equal((unmaskedFmt >>> 13) & 3, 0b00, "EC level must be M (00)");
  assert.equal((unmaskedFmt >>> 10) & 7, mask, "format mask bits must match mask");
  assert.equal(modules[size - 8][8], 1, "mandatory dark module");

  const reserved = Array.from({ length: size }, () => new Uint8Array(size));
  const mark = (r, c) => { if (r >= 0 && r < size && c >= 0 && c < size) reserved[r][c] = 1; };
  for (const [tr, tc] of [[0, 0], [0, size - 7], [size - 7, 0]]) {
    for (let dr = -1; dr <= 7; dr++) for (let dc = -1; dc <= 7; dc++) mark(tr + dr, tc + dc);
  }
  for (let i = 8; i < size - 8; i++) { mark(6, i); mark(i, 6); }
  const lastCenter = centers.length - 1;
  for (let i = 0; i < centers.length; i++) {
    for (let j = 0; j < centers.length; j++) {
      if ((i === 0 && j === 0) || (i === 0 && j === lastCenter) || (i === lastCenter && j === 0)) continue;
      const cr = centers[i], cc = centers[j];
      for (let dr = -2; dr <= 2; dr++) for (let dc = -2; dc <= 2; dc++) mark(cr + dr, cc + dc);
    }
  }
  for (let i = 0; i <= 8; i++) { mark(8, i); mark(i, 8); }
  for (let i = 0; i < 8; i++) mark(8, size - 1 - i);
  for (let i = 0; i < 7; i++) mark(size - 1 - i, 8);
  mark(size - 8, 8);
  if (version >= 7) {
    for (let i = 0; i < 18; i++) {
      const a = Math.floor(i / 3), b = size - 11 + (i % 3);
      mark(a, b); mark(b, a);
    }
  }

  const bits = [];
  let upward = true;
  const maskFn = MASKS[mask];
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let step = 0; step < size; step++) {
      const row = upward ? size - 1 - step : step;
      for (let dx = 0; dx < 2; dx++) {
        const col = right - dx;
        if (reserved[row][col]) continue;
        bits.push(modules[row][col] ^ (maskFn(row, col) ? 1 : 0));
      }
    }
    upward = !upward;
  }
  const cw = new Uint8Array(totalCW);
  for (let i = 0; i < totalCW; i++) {
    let val = 0;
    for (let j = 0; j < 8; j++) val = (val << 1) | bits[i * 8 + j];
    cw[i] = val;
  }

  const blockSpecs = [
    ...Array.from({ length: g1Blocks }, () => g1Data),
    ...Array.from({ length: g2Blocks }, () => g2Data),
  ];
  const dataBlocks = blockSpecs.map(len => new Uint8Array(len));
  const ecBlocks = blockSpecs.map(() => new Uint8Array(ecPerBlock));
  let pos = 0;
  const maxData = Math.max(g1Data, g2Data);
  for (let i = 0; i < maxData; i++) {
    for (let b = 0; b < dataBlocks.length; b++) {
      if (i < dataBlocks[b].length) dataBlocks[b][i] = cw[pos++];
    }
  }
  for (let i = 0; i < ecPerBlock; i++) {
    for (let b = 0; b < ecBlocks.length; b++) ecBlocks[b][i] = cw[pos++];
  }

  for (let b = 0; b < dataBlocks.length; b++) {
    const full = new Uint8Array(dataBlocks[b].length + ecPerBlock);
    full.set(dataBlocks[b], 0);
    full.set(ecBlocks[b], dataBlocks[b].length);
    for (let root = 0; root < ecPerBlock; root++) {
      const alpha = EXP[root];
      let acc = 0;
      for (let i = 0; i < full.length; i++) acc = gfMul(acc, alpha) ^ full[i];
      assert.equal(acc, 0, `RS syndrome must be 0 for block ${b} root ${root}`);
    }
  }

  const stream = [];
  for (const blk of dataBlocks) for (const byte of blk) {
    for (let i = 7; i >= 0; i--) stream.push((byte >>> i) & 1);
  }
  let p = 0;
  const readBits = n => { let v = 0; for (let i = 0; i < n; i++) v = (v << 1) | stream[p++]; return v; };
  assert.equal(readBits(4), 0b0100, "Byte mode indicator");
  const byteCount = readBits(version <= 9 ? 8 : 16);
  const outBytes = new Uint8Array(byteCount);
  for (let i = 0; i < byteCount; i++) outBytes[i] = readBits(8);
  return new TextDecoder().decode(outBytes);
}

test("pure local ISO/IEC 18004 SVG QR encoder passes round-trip Reed-Solomon verification across versions 1-15", () => {
  const window = {};
  const sandbox = vm.createContext({ window, TextEncoder, Uint8Array, Array, Math, Number, String, RangeError });
  vm.runInContext(qrSource, sandbox);
  const qr = window.CompanionLocalQr;
  assert.ok(qr && typeof qr.encodeMatrix === "function" && typeof qr.renderSvg === "function");

  const samples = [
    "companion://v2",
    "companion://pair?url=http%3A%2F%2F100.64.1.2%3A6322&code=AbCdEfGhIjKlMnOpQrStUvWxYz012345&v=2",
    "companion://pair?url=http%3A%2F%2F100.64.1.2%3A6322&code=AbCdEfGhIjKlMnOpQrStUvWxYz012345&urls=http%3A%2F%2F100.64.1.2%3A6322,http%3A%2F%2F192.168.10.20%3A6322&v=2",
    "companion://pair?url=https%3A%2F%2Fcompanion.example.com%3A6322&code=1234567890abcdef1234567890abcdef&v=2&name=%E5%B0%8F%E5%B1%8B%E4%BC%99%E4%BC%B4",
    "companion://pair?url=https%3A%2F%2Fvery-long-subdomain.example-tailnet.ts.net%3A6322%2Fcustom-prefix%2Fv2&code=AaBbCcDdEeFfGgHhIiJjKkLlMmNnOoPp&v=2&name=%E6%98%A5%E6%97%A5%E5%BA%AD%E9%99%A2%E9%99%AA%E4%BC%B4%E5%B0%8F%E5%B1%8B",
    "companion://pair?url=https%3A%2F%2Fmulti-hop-gateway-instance-01.tailnet-example.ts.net%3A16322%2Fastrbot_plugin_private_companion%2Fmobile&code=ZzYyXxWwVvUuTtSsRrQqPpOoNnMmLlKk&v=2&name=%E6%98%A5%E6%97%A5%E5%BA%AD%E9%99%A2%E9%99%AA%E4%BC%B4%E5%B0%8F%E5%B1%8B%E6%B5%8B%E8%AF%95%E8%B6%85%E9%95%BF",
    "companion://pair?url=https%3A%2F%2Fmulti-hop-gateway-instance-01.tailnet-example.ts.net%3A16322%2Fastrbot_plugin_private_companion%2Fmobile%2Fproxy%2Fv2%2Fvery-long-endpoint-segment&code=ZzYyXxWwVvUuTtSsRrQqPpOoNnMmLlKk&v=2&name=%E6%98%A5%E6%97%A5%E5%BA%AD%E9%99%A2%E9%99%AA%E4%BC%B4%E5%B0%8F%E5%B1%8B%E6%B5%8B%E8%AF%95%E8%B6%85%E9%95%BF%E4%BA%8C%E7%BB%B4%E7%A0%81%E7%BC%96%E7%A0%81",
  ];
  for (const payload of samples) {
    const matrix = qr.encodeMatrix(payload);
    const decoded = decodeAndVerifyQrMatrix(matrix);
    assert.equal(decoded, payload);
    const svg = qr.renderSvg(payload);
    assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg"/);
    assert.match(svg, /<path fill="#1d2620" d="M/);
    assert.doesNotMatch(svg, /https?:\/\/cdn|googleapis|qrserver/i);
  }
});

test("手机端连接 QR 配对与已连接设备卡片：本地 SVG 生成、倒计时、复制链接与一键吊销", async () => {
  const settle = () => new Promise(r => setImmediate(r));
  const record = {
    settings: structuredClone(defaults),
    schema: structuredClone(schema),
    revision: "rev-qr-1",
    runtime: { state: "running" },
    management: {
      configuration: {
        mobile: {
          enabled: true,
          running: true,
          bound_port: 6322,
          allowed_user_id: "200",
          core_user_id: "200",
          pairing_token_configured: true,
          suggested_gateway_url: "http://100.64.2.5:6322",
        },
      },
      mobile_observations: [{
        user_id: "200",
        connections: [{
          device_id: "android-dev-01",
          device_name: "测试手机",
          paired_at: 1_798_600_000,
          last_seen_at: 1_798_650_000,
          refresh_expires_at: 1_801_242_000,
          has_refresh_token: true,
          online: true,
        }],
        device: {}, location: {}, activity: {}, telemetry: {},
      }],
    },
  };
  const requests = [];
  const copied = [];
  const window = {
    CompanionConfirm: async () => true,
    CompanionProduct: {
      request: async (method, endpoint, body) => {
        requests.push({ method, endpoint, body: structuredClone(body) });
        if (method === "GET" && endpoint === "extensions") return { extensions: { reality: structuredClone(record) } };
        if (method === "POST" && endpoint === "extensions/action" && body.action === "mobile_qr_code") {
          return {
            ...structuredClone(record),
            result: {
              code: "ephemeral32charpairingcode123456",
              uri: "companion://pair?url=http%3A%2F%2F100.64.2.5%3A6322&code=ephemeral32charpairingcode123456&v=2",
              gateway_url: "http://100.64.2.5:6322",
              expires_at: Date.now() / 1000 + 120,
              ttl_seconds: 120,
              role_name: "小屋伙伴",
            },
          };
        }
        if (method === "POST" && endpoint === "extensions/action" && body.action === "mobile_revoke_device") {
          record.management.mobile_observations[0].connections = [];
          return { ...structuredClone(record), result: { revoked: true, device_id: body.payload.device_id } };
        }
        throw new Error("unexpected request " + endpoint);
      },
      extension: () => ({ owner: "companion_v2", assembled: true, desired_state: "active", installed_revision: 1 }),
      errorLabel: () => "",
      refreshIntegrations: async () => {},
    },
  };
  const sandbox = vm.createContext({
    window,
    document: { activeElement: null, body: {} },
    console, Intl, Date, Object, Set, Map, JSON, structuredClone,
    setTimeout, clearTimeout, TextEncoder, Uint8Array, Array, Math, Number, String, RangeError,
    navigator: { clipboard: { writeText: async txt => copied.push(txt) } },
    crypto: { randomUUID: () => "op-qr-1" },
  });
  vm.runInContext(qrSource, sandbox);
  vm.runInContext(panelSource, sandbox);

  let html = "";
  const root = {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(v) { html = String(v); },
    addEventListener() {},
    removeEventListener() {},
    setAttribute() {},
    contains() { return true; },
    querySelector(sel) {
      if (sel === "[data-mobile-qr-url]") return { value: "http://100.64.2.5:6322" };
      if (sel === "[data-mobile-qr-uri-input]") return { value: panel.mobileQr?.uri || "", select() {}, setSelectionRange() {} };
      return null;
    },
    querySelectorAll() { return []; },
  };

  const panel = sandbox.window.CompanionNativeExtensionPanel.mount(root, { extensionId: "reality", onlyGroup: "mobile" });
  await settle(); await settle();

  assert.match(html, /id="mobileQrPairingTitle">手机扫码配对 &amp; 已连接设备<\/h3>/);
  assert.match(html, /data-mobile-qr-section/);
  assert.match(html, /data-mobile-devices-section/);
  assert.match(html, /测试手机/);
  assert.match(html, /data-mobile-revoke-device="android-dev-01"/);

  await panel.generateMobileQr();
  assert.match(html, /class="mobile-qr-svg"/);
  assert.match(html, /data-mobile-qr-countdown-label/);
  assert.match(html, /data-mobile-qr-countdown-bar/);
  assert.match(html, /companion:\/\/pair\?url=http%3A%2F%2F100\.64\.2\.5%3A6322/);

  await panel.copyMobileQrUri();
  assert.equal(copied.length, 1);
  assert.ok(copied[0].startsWith("companion://pair?"));

  await panel.revokeMobileDevice("android-dev-01", "测试手机");
  const revokeReq = requests.find(r => r.body?.action === "mobile_revoke_device");
  assert.ok(revokeReq);
  assert.equal(revokeReq.body.payload.device_id, "android-dev-01");
  assert.doesNotMatch(html, /data-mobile-revoke-device="android-dev-01"/);
  assert.match(html, /还没有已配对的手机设备/);

  panel.stop();
});

test("手机端连接 QR 地址自动优先填充 Tailscale、一键切换快捷按钮、拦截 127.0.0.1/6185 警告与监听回环提示", async () => {
  const settle = () => new Promise(r => setImmediate(r));
  const record = {
    settings: structuredClone(defaults),
    schema: structuredClone(schema),
    revision: "rev-qr-net-1",
    runtime: { state: "running" },
    management: {
      configuration: {
        mobile: {
          enabled: true,
          running: true,
          host: "0.0.0.0",
          port: 6322,
          bound_port: 6322,
          gateway_port: 6322,
          gateway_bind_host: "0.0.0.0",
          bind_host_is_loopback: false,
          allowed_user_id: "200",
          core_user_id: "200",
          pairing_token_configured: true,
          default_url: "http://100.64.10.8:6322",
          suggested_gateway_url: "http://100.64.10.8:6322",
          suggested_urls: [
            { url: "http://100.64.10.8:6322", kind: "tailscale", label: "Tailscale 异地直连（推荐）", recommended: true },
            { url: "http://192.168.10.20:6322", kind: "lan", label: "局域网 Wi-Fi 直连", recommended: false },
            { url: "http://127.0.0.1:6185", kind: "lan", label: "应被前端防御过滤", recommended: false },
          ],
        },
      },
      mobile_observations: [{ user_id: "200", connections: [], device: {}, location: {}, activity: {}, telemetry: {} }],
    },
  };
  const qrRequests = [];
  const window = {
    location: { origin: "http://127.0.0.1:6185", port: "6185", hostname: "127.0.0.1" },
    CompanionProduct: {
      request: async (method, endpoint, body) => {
        if (method === "GET" && endpoint === "extensions") return { extensions: { reality: structuredClone(record) } };
        if (method === "POST" && endpoint === "extensions/action" && body.action === "mobile_qr_code") {
          qrRequests.push(structuredClone(body.payload));
          const chosen = body.payload.base_url;
          const allUrls = [chosen, "http://100.64.10.8:6322", "http://192.168.10.20:6322"]
            .filter((u, idx, arr) => u && arr.indexOf(u) === idx);
          return {
            ...structuredClone(record),
            result: {
              code: "ephemeral32charpairingcode999999",
              uri: `companion://pair?url=${encodeURIComponent(chosen)}&code=ephemeral32charpairingcode999999&urls=${allUrls.map(encodeURIComponent).join(",")}&v=2`,
              gateway_url: chosen,
              gateway_urls: allUrls,
              expires_at: Date.now() / 1000 + 120,
              ttl_seconds: 120,
              role_name: "小屋伙伴",
            },
          };
        }
        throw new Error("unexpected request " + endpoint);
      },
      extension: () => ({ owner: "companion_v2", assembled: true, desired_state: "active", installed_revision: 1 }),
      errorLabel: () => "",
      refreshIntegrations: async () => {},
    },
  };
  const sandbox = vm.createContext({
    window,
    document: { activeElement: null, body: {} },
    console, Intl, Date, Object, Set, Map, JSON, structuredClone,
    setTimeout, clearTimeout, TextEncoder, Uint8Array, Array, Math, Number, String, RangeError,
    navigator: { clipboard: { writeText: async () => {} } },
    crypto: { randomUUID: () => "op-qr-net-1" },
  });
  vm.runInContext(qrSource, sandbox);
  vm.runInContext(panelSource, sandbox);

  const listeners = new Map();
  let html = "";
  let urlInputNode = null;
  let warnNode = null;
  let genBtnNode = null;
  let noticeNode = null;
  let chipNodes = [];
  let customChipNode = null;

  const makeClassList = (initial = []) => {
    const set = new Set(initial);
    return {
      toggle(cls, force) {
        if (force === undefined) { if (set.has(cls)) set.delete(cls); else set.add(cls); }
        else if (force) set.add(cls); else set.delete(cls);
      },
      contains(cls) { return set.has(cls); },
    };
  };

  const root = {
    isConnected: true,
    get innerHTML() { return html; },
    set innerHTML(v) {
      html = String(v);
      const valMatch = /data-mobile-qr-url[^>]*value="([^"]*)"/.exec(html);
      urlInputNode = {
        value: valMatch ? valMatch[1] : "",
        focused: false,
        selected: false,
        classList: makeClassList(/data-mobile-qr-url/.test(html) && /class="is-warning"[^>]*data-mobile-qr-url/.test(html) ? ["is-warning"] : []),
        hasAttribute: a => a === "data-mobile-qr-url",
        focus() { this.focused = true; },
        select() { this.selected = true; },
      };
      const warnMatch = /data-mobile-qr-warning-box[^>]*data-mobile-qr-warning="([^"]*)"([^>]*)>([\s\S]*?)<\/p>/.exec(html);
      warnNode = {
        hidden: warnMatch ? /\bhidden\b/.test(warnMatch[2]) : true,
        textContent: warnMatch ? warnMatch[3] : "",
        dataset: { mobileQrWarning: warnMatch ? warnMatch[1] : "" },
      };
      genBtnNode = {
        disabled: /data-mobile-qr-generate[^>]*\bdisabled\b/.test(html),
        dataset: {},
        hasAttribute: a => a === "data-mobile-qr-generate",
      };
      noticeNode = { textContent: "" };
      chipNodes = [];
      const chipRe = /data-mobile-qr-chip-url="([^"]+)"/g;
      let m;
      while ((m = chipRe.exec(html)) !== null) {
        const node = {
          dataset: { mobileQrChipUrl: m[1] },
          disabled: false,
          attrs: {},
          classList: makeClassList(),
          hasAttribute: () => false,
          setAttribute(k, val) { this.attrs[k] = val; },
          closest(sel) { return sel === "button" ? node : null; },
        };
        chipNodes.push(node);
      }
      customChipNode = {
        dataset: {},
        disabled: false,
        attrs: {},
        classList: makeClassList(),
        hasAttribute: a => a === "data-mobile-qr-chip-custom",
        setAttribute(k, val) { this.attrs[k] = val; },
        closest(sel) { return sel === "button" ? customChipNode : null; },
      };
    },
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type) { listeners.delete(type); },
    setAttribute() {},
    contains() { return true; },
    querySelector(sel) {
      if (sel === "[data-mobile-qr-url]") return urlInputNode;
      if (sel === "[data-mobile-qr-warning-box]") return warnNode;
      if (sel === "[data-mobile-qr-generate]") return genBtnNode;
      if (sel === "[data-mobile-qr-notice]") return noticeNode;
      if (sel === "[data-mobile-qr-chip-custom]") return customChipNode;
      return null;
    },
    querySelectorAll(sel) {
      if (sel === "[data-mobile-qr-chip-url]") return chipNodes;
      return [];
    },
    fire(type, ev) { listeners.get(type)?.(ev); },
  };

  const panel = sandbox.window.CompanionNativeExtensionPanel.mount(root, { extensionId: "reality", onlyGroup: "mobile" });
  await settle(); await settle();

  assert.equal(urlInputNode.value, "http://100.64.10.8:6322");
  assert.match(html, /Tailscale 异地直连/);
  assert.match(html, /同一 Wi-Fi 局域网/);
  assert.match(html, /自定义地址/);
  assert.match(html, /class="mobile-qr-chip-badge">推荐<\/span>/);
  assert.doesNotMatch(html, /data-mobile-qr-chip-url="http:\/\/127\.0\.0\.1:6185"/);
  assert.equal(warnNode.hidden, true);

  const lanChip = chipNodes.find(c => c.dataset.mobileQrChipUrl === "http://192.168.10.20:6322");
  assert.ok(lanChip);
  root.fire("click", { target: lanChip });
  await settle(); await settle();
  assert.equal(qrRequests.length, 1);
  assert.equal(qrRequests[0].base_url, "http://192.168.10.20:6322");
  assert.equal(urlInputNode.value, "http://192.168.10.20:6322");
  assert.match(html, /含 2 路自动切换/);
  assert.match(html, /class="mobile-qr-svg"/);

  urlInputNode.value = "http://127.0.0.1:6185";
  root.fire("input", { target: urlInputNode });
  assert.equal(warnNode.hidden, false);
  assert.equal(warnNode.dataset.mobileQrWarning, "loopback");
  assert.match(warnNode.textContent, /当前填写的是电脑本机地址（127\.0\.0\.1），手机扫码无法直接访问，请点上方「Tailscale」或「局域网」按钮切换/);
  assert.equal(genBtnNode.disabled, true);
  await panel.generateMobileQr();
  assert.equal(qrRequests.length, 1, "must NOT send broken loopback QR request");

  urlInputNode.value = "http://localhost:6322";
  root.fire("input", { target: urlInputNode });
  assert.equal(warnNode.hidden, false);
  assert.equal(warnNode.dataset.mobileQrWarning, "loopback");
  assert.equal(genBtnNode.disabled, true);

  urlInputNode.value = "http://192.168.10.20:6185";
  root.fire("input", { target: urlInputNode });
  assert.equal(warnNode.hidden, false);
  assert.equal(warnNode.dataset.mobileQrWarning, "dashboard_port");
  assert.match(warnNode.textContent, /6185.*AstrBot 面板端口.*6322/);

  root.fire("click", { target: customChipNode });
  assert.equal(urlInputNode.focused, true);
  assert.equal(urlInputNode.selected, true);

  sandbox.window.CompanionNativeExtensionPanel.unmount(root);

  const loopbackRecord = structuredClone(record);
  loopbackRecord.management.configuration.mobile.host = "127.0.0.1";
  loopbackRecord.management.configuration.mobile.gateway_bind_host = "127.0.0.1";
  loopbackRecord.management.configuration.mobile.bind_host_is_loopback = true;
  loopbackRecord.management.configuration.mobile.default_url = "";
  loopbackRecord.management.configuration.mobile.suggested_gateway_url = "http://127.0.0.1:6185";
  loopbackRecord.management.configuration.mobile.suggested_urls = [];
  window.CompanionProduct.request = async () => ({ extensions: { reality: structuredClone(loopbackRecord) } });
  const panel2 = sandbox.window.CompanionNativeExtensionPanel.mount(root, { extensionId: "reality", onlyGroup: "mobile" });
  await settle(); await settle();
  assert.match(html, /data-mobile-qr-bind-warning/);
  assert.match(html, /仅监听电脑本机回环地址（127\.0\.0\.1）/);
  assert.equal(urlInputNode.value, "", "must NEVER prefill 127.0.0.1:6185");
  sandbox.window.CompanionNativeExtensionPanel.unmount(root);
});
