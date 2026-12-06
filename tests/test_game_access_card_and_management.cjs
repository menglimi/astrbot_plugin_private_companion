"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const pageDir = path.resolve(__dirname, "../pages/陪伴小屋");
const readPage = name => fs.readFileSync(path.join(pageDir, name), "utf8");
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, "");

test("game-access renders Botanical Warm Paper layered card and preserves all interactive controls", async () => {
  const gameAccessSrc = readPage("game-access.js");
  let html = "";
  const root = {
    isConnected: true,
    addEventListener() {},
    removeEventListener() {},
    set innerHTML(v) { html = v; },
    get innerHTML() { return html; },
  };
  const windowObj = {
    CompanionProduct: {
      hosted: () => true,
      scopeKey: () => "t1:r1",
      scopeLabel: () => "青岚",
      target: () => ({ target_id: "t1", scope_kind: "private", bot_id: "b1", roles: [{ role_id: "r1" }] }),
      targets: () => [{ target_id: "t1", scope_kind: "private", bot_id: "b1", roles: [{ role_id: "r1" }] }],
      selection: () => ({ role_id: "r1", bot_id: "b1" }),
      accountLabel: () => "主账号",
      targetLabel: () => "私聊对象",
      role: () => ({ game_access_api: "/astrbot_plugin_private_companion/game-access" }),
      relative: p => p,
      request: async () => ({
        edit_token: "tok-1",
        can_manage: true,
        games: [
          { game_type: "gomoku", consented: true, invokable: true },
          { game_type: "xiangqi", consented: true, invokable: false },
          { game_type: "turtle_soup", consented: false, invokable: false },
        ],
      }),
    },
  };
  vm.runInContext(gameAccessSrc, vm.createContext({ window: windowObj, crypto: { randomUUID: () => "u1" }, console }));
  windowObj.CompanionGameAccess.mount(root);
  for (let i = 0; i < 8; i += 1) await new Promise(resolve => setImmediate(resolve));

  assert.match(html, /class="extension-live-panel game-access-card"/);
  assert.match(html, /class="game-access-head"/);
  assert.match(html, /class="game-access-kicker">私聊授权范围<\/span>/);
  assert.match(html, /class="game-access-scope">青岚 · 主账号 · 私聊对象<\/span>/);
  assert.match(html, /class="game-access-target"/);
  assert.match(html, /class="game-access-desc"/);
  assert.match(html, /class="game-access-list"/);
  assert.match(html, /class="game-access-pill is-ready">可调用<\/span>/);
  assert.match(html, /class="game-access-pill is-warn">已允许 · 待就绪<\/span>/);
  assert.match(html, /class="game-access-pill is-idle">未允许<\/span>/);
  assert.match(html, /class="button small" type="button" data-game-access="gomoku"/);
  assert.match(html, /class="button small primary" type="button" data-game-access="turtle_soup"/);
  assert.match(html, /class="game-access-foot"/);
  assert.match(html, /class="game-access-notice"/);
  assert.match(html, /data-game-access-target/);
  assert.match(html, /data-game-access="refresh"/);
  windowObj.CompanionGameAccess.unmount();
});

test("native-extension-management renders grouped Warm Paper game management cards", () => {
  const mgmtSrc = readPage("native-extension-management.js");
  let html = "";
  const root = {
    isConnected: true,
    addEventListener() {},
    removeEventListener() {},
    setAttribute() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    set innerHTML(v) { html = v; },
    get innerHTML() { return html; },
  };
  const windowObj = {
    CompanionProduct: {
      errorLabel: () => "",
      request: async () => ({ extensions: {} }),
    },
  };
  vm.runInNewContext(mgmtSrc, {
    window: windowObj, setTimeout, clearTimeout, Promise, Map, Set, Array, Object, String, Number, Boolean, JSON, RegExp, Error,
  });
  const instance = windowObj.CompanionNativeExtensionManagement.mount(root, {
    extensionId: "game",
    instance: 1,
    record: {
      runtime: { state: "running" },
      management: {
        server: { enabled: true, running: true, host: "127.0.0.1", port: 8765, local_base_url: "http://127.0.0.1:8765" },
        xiangqi_engine: { available: true, managed: true, version: "2026-09-06", path: "/data/pikafish", nnue_path: "/data/pikafish.nnue" },
        tunnel: { installed: false, configured_missing: true, configured_path: "/missing/cloudflared", error: "path not found" },
        native_games: [{ id: "g1" }],
        rooms: [{ id: "r1" }],
        actions: ["xiangqi_install", "xiangqi_check", "cloudflared_install", "cloudflared_check", "tunnel_start", "tunnel_stop"],
      },
    },
  });

  assert.match(html, /class="native-management native-management-game"/);
  assert.match(html, /class="native-management-summary-title">中国象棋引擎（Pikafish）<\/span><span class="native-management-badge is-ready">/);
  assert.match(html, /class="native-management-summary-title">网页房间与临时公网（cloudflared）<\/span><span class="native-management-badge is-warn">/);
  assert.match(html, /class="native-management-meta"/);
  assert.match(html, /class="native-management-meta-tag">神经网络文件已就绪<\/span>/);
  assert.match(html, /class="native-management-path"/);
  assert.match(html, /class="native-management-game-foot"/);
  assert.match(html, /class="native-management-stat-pill">当前活动对局：<strong>2<\/strong> 局<\/span>/);
  instance.stop();
});

test("native-extension-panel.css uses pure design tokens, syncs to bundle.css, and updates 12-char cache hashes", () => {
  const css = stripComments(readPage("native-extension-panel.css"));
  const bundle = readPage("bundle.css");
  const html = readPage("index.html");
  const manifest = JSON.parse(readPage("page-build.json"));

  assert.match(css, /\.game-access-card\s*\{[^}]*background:\s*var\(--t-surface-raised\)/);
  assert.match(css, /\.game-access-pill\.is-ready\s*\{[^}]*var\(--t-ok-quiet\)/);
  assert.match(css, /\.game-access-pill\.is-warn\s*\{[^}]*var\(--t-warn-quiet\)/);
  assert.match(css, /\.native-management\.native-management-game\s+details\s*\{[^}]*background:\s*var\(--t-surface-raised\)/);
  assert.match(css, /\.game-access-card\s+\.button\s*\{\s*min-height:\s*44px/);
  assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/, "no hardcoded hex colors in native-extension-panel.css");
  assert.doesNotMatch(css, /\brgba?\s*\(/i, "no hardcoded rgb/rgba in native-extension-panel.css");

  assert.match(bundle, /\.game-access-card\s*\{/);
  assert.match(bundle, /\.native-management\.native-management-game\s*\{/);

  for (const asset of ["game-access.js", "native-extension-management.js"]) {
    const expected = manifest.files[asset]?.slice(0, 12);
    assert.ok(expected && /^[0-9a-f]{12}$/.test(expected), `page-build.json tracks 12-char hash for ${asset}`);
    assert.match(html, new RegExp(`src="${asset.replace(".", "\\.")}\\?v=${expected}"`), `index.html busts cache for ${asset}`);
  }
});
