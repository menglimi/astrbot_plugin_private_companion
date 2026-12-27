"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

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

test("panelScope('action') restores topbar private-window selector & simple mode shows action when pending", () => {
  const shellSrc = readPage("shell.js");
  const shellWin = {};
  vm.runInNewContext(shellSrc, { window: shellWin, document: { querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {} } });

  const hiddenInSimple = shellWin.CompanionShell.railGroups({ simplePrivate: true, simplePrivateShowAction: false });
  const hiddenIds = hiddenInSimple.flatMap(([, items]) => items.map(i => i.id));
  assert.equal(hiddenIds.includes("action"), false, "simple mode without pending auth hides action");

  const shownInSimple = shellWin.CompanionShell.railGroups({ simplePrivate: true, simplePrivateShowAction: true });
  const shownIds = shownInSimple.flatMap(([, items]) => items.map(i => i.id));
  assert.equal(shownIds.includes("action"), true, "simple mode with pending auth exposes action");

  const appSrc = readPage("app.js");
  const noop = () => {};
  const makeEl = () => ({
    id: "", dataset: {}, style: {}, hidden: false, value: "", textContent: "", innerHTML: "",
    classList: { add: noop, remove: noop, toggle: noop, contains: () => false },
    addEventListener: noop, removeEventListener: noop, setAttribute: noop, removeAttribute: noop,
    getAttribute: () => null, hasAttribute: () => false, querySelector: () => null, querySelectorAll: () => [],
  });
  const doc = {
    readyState: "complete", hidden: false, documentElement: makeEl(), head: makeEl(), body: makeEl(),
    addEventListener: noop, removeEventListener: noop, getElementById: () => null,
    querySelector: () => null, querySelectorAll: () => [], createElement: makeEl,
  };
  const targets = [
    { bot_id: "bot-1", target_id: "priv-wildcard", scope_kind: "private", participant_id: "*", roles: [{ role_id: "r1", role_name: "小夏" }] },
    { bot_id: "bot-1", target_id: "priv-1", scope_kind: "private", participant_id: "10001001", display_name: "小晴", roles: [{ role_id: "r1", role_name: "小夏" }] },
    { bot_id: "bot-1", target_id: "grp-1", scope_kind: "group", group_id: "30001001", display_name: "测试群", roles: [{ role_id: "r1", role_name: "小夏" }] },
  ];
  const win = {
    document: doc, console, navigator: { language: "zh-CN" },
    localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    sessionStorage: { getItem: () => null, setItem: noop, removeItem: noop },
    addEventListener: noop, removeEventListener: noop,
    matchMedia: () => ({ matches: false, addEventListener: noop, removeEventListener: noop }),
    location: { hash: "", href: "http://localhost/", search: "", pathname: "/" },
    history: { replaceState: noop, pushState: noop },
    innerWidth: 1440, innerHeight: 900,
    getComputedStyle: () => ({ getPropertyValue: () => "" }),
    requestAnimationFrame: cb => { cb(0); return 0; }, cancelAnimationFrame: noop,
    setTimeout: () => 0, clearTimeout: noop, setInterval: () => 0, clearInterval: noop,
    CompanionProduct: {
      role: () => ({ role_id: "r1", role_name: "小夏" }),
      roleTarget: () => targets[1],
      roleLabel: () => "小夏",
      targetLabel: t => `私聊 ${t.display_name || t.participant_id}`,
      accountLabel: () => "QQ 20001001",
      selection: () => ({ bot_id: "bot-1", role_id: "r1", target_id: "grp-1" }),
      targets: () => targets,
      scopeKey: () => "bot-1:r1",
      appearance: () => ({ motion: "full" }),
      manifest: null,
      connect: () => new Promise(noop),
      capability: () => null,
      statusLabel: () => "",
    },
    CompanionShell: { section: "action", selectSection: noop, selectView: noop, selectFurniture: noop },
  };
  const ctx = vm.createContext({
    window: win, document: doc, console, navigator: win.navigator,
    localStorage: win.localStorage, sessionStorage: win.sessionStorage,
    location: win.location, history: win.history,
    setTimeout: win.setTimeout, clearTimeout: noop, setInterval: win.setInterval, clearInterval: noop,
    queueMicrotask, structuredClone, requestAnimationFrame: win.requestAnimationFrame, cancelAnimationFrame: noop,
    matchMedia: win.matchMedia, getComputedStyle: win.getComputedStyle,
    Intl, URL, URLSearchParams, TextEncoder, TextDecoder, crypto: require("node:crypto").webcrypto,
  });
  try { vm.runInContext(appSrc, ctx, { filename: "app.js" }); } catch (_) {}

  const actionScope = vm.runInContext("panelScope()", ctx);
  assert.equal(actionScope.kind, "window");
  assert.equal(actionScope.privateOnly, true);
  assert.equal(actionScope.requiresWindow, true);
  assert.equal(actionScope.concreteOnly, true);

  const markup = vm.runInContext("roleContextMarkup()", ctx);
  assert.match(markup, /data-role-window/);
  assert.match(markup, /value="priv-1"/);
  assert.doesNotMatch(markup, /value="priv-wildcard"/, "wildcard target must be excluded from concrete private selector");
  assert.doesNotMatch(markup, /value="grp-1"/, "group target must be excluded from privateOnly selector");
  assert.doesNotMatch(markup, /成长链路仅支持私聊/, "action page must NOT show wrong learning-chain notice");
  assert.match(markup, /外部插件授权与私聊行动/);

  const parsedQuery = vm.runInContext("parseCepDeepLinkParams('?section=action&focus=cep-auth&ext=astrbot_plugin_map_companion')", ctx);
  assert.deepEqual({ ...parsedQuery }, { section: "action", focus: "cep-auth", ext: "astrbot_plugin_map_companion" });
  assert.equal(vm.runInContext("parseCepDeepLinkParams('?section=action&focus=other')", ctx), null);
  assert.equal(vm.runInContext("parseCepDeepLinkParams('?section=phone&focus=cep-auth').section", ctx), "action");

  const parsedMsg = vm.runInContext("parseCepDeepLinkParams({ section: 'action', focus: 'cep-auth', ext: 'astrbot_plugin_map_companion' })", ctx);
  assert.deepEqual({ ...parsedMsg }, { section: "action", focus: "cep-auth", ext: "astrbot_plugin_map_companion" });
});

test("Browser: inline window picker, wildcard host jump, afterglow.record, unknown-cap fallback & deep-link", { skip: !chromium }, async t => {
  const browser = await launchBrowser();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: "reduce" });
  page.setDefaultTimeout(5000);
  await page.setContent('<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready><body><main class="action-page"><div id="cepAuthorizationWorkspace"></div></main></body></html>');
  for (const css of ["tokens.css", "styles.css", "cep-authorization.css"]) {
    await page.addStyleTag({ content: readPage(css) });
  }
  await page.addScriptTag({ content: readPage("cep-authorization.js") });

  // 1. Wildcard-only empty state -> 1-click jump to Settings -> Accounts & Sessions
  await page.evaluate(async () => {
    window.openedHost = 0;
    await window.CompanionCepAuthorization.mount(document.querySelector("#cepAuthorizationWorkspace"), {
      getTarget: () => null,
      getPrivateWindows: () => ({ windows: [], hasWildcardOnly: true }),
      openAccountSettings: () => { window.openedHost++; },
      api: async () => ({ context_key: "never", extensions: [] }),
    });
  });
  const hostBtn = page.locator("[data-cep-open-host]");
  assert.equal(await hostBtn.isVisible(), true);
  assert.ok((await hostBtn.boundingBox()).height >= 44, "mobile 1-click host button must be >= 44px");
  await hostBtn.click();
  assert.equal(await page.evaluate(() => window.openedHost), 1);

  // 2. Concrete private windows empty state -> clickable window cards -> Fail-Closed -> afterglow + unknown caps + deep-link ext
  await page.evaluate(async () => {
    window.selectedWin = null;
    window.writes = [];
    const data = {
      context_key: "ctx-1",
      extensions: [
        {
          extension_id: "other_ext",
          display_name: "其他扩展",
          connected: true,
          needs_review: true,
          requested: ["role_identity.read"],
          granted: [],
          edit_token: "tok-other",
        },
        {
          extension_id: "astrbot_plugin_map_companion",
          display_name: "陪伴地图",
          connected: true,
          needs_review: true,
          requested: [
            "role_identity.read", "role_context.read", "external_state.write", "room_state.sync",
            "afterglow.record", "decision.infer", "media.vision.read", "future.custom.cap",
          ],
          granted: [],
          edit_token: "tok-map",
        },
      ],
    };
    window.mountCep = async () => {
      await window.CompanionCepAuthorization.mount(document.querySelector("#cepAuthorizationWorkspace"), {
        getTarget: () => window.selectedWin,
        getPrivateWindows: () => ({
          windows: [
            { target_id: "priv-1", bot_id: "bot-1", role_id: "r1", label: "私聊 小晴（10001001）", role_name: "小夏", account_label: "QQ 20001001" },
          ],
          hasWildcardOnly: false,
        }),
        selectPrivateWindow: async win => {
          window.selectedWin = { bot_id: win.bot_id, target_id: win.target_id, role_id: win.role_id };
          await window.mountCep();
          return true;
        },
        preferredExtension: "astrbot_plugin_map_companion",
        focusOnMount: true,
        api: async (method, _path, body) => {
          if (method === "POST") {
            window.writes.push(body);
            const row = data.extensions.find(e => e.extension_id === body.extension_id);
            row.granted = [...body.capabilities];
            row.needs_review = false;
            row.edit_token = "tok-saved";
          }
          return structuredClone(data);
        },
      });
    };
    await window.mountCep();
  });

  const winCard = page.locator('[data-cep-window-target="priv-1"]');
  assert.equal(await winCard.isVisible(), true);
  assert.ok((await winCard.boundingBox()).height >= 44, "window card must be >= 44px on mobile");
  await winCard.click();

  assert.equal(await page.locator(".cep-plugin select").inputValue(), "astrbot_plugin_map_companion");
  const afterglowToggle = page.locator('[data-cep-permission="afterglow.record"]');
  assert.equal(await afterglowToggle.getAttribute("aria-checked"), "false");
  const decisionInferToggle = page.locator('[data-cep-permission="decision.infer"]');
  const unknownCapToggle = page.locator('[data-cep-permission="future.custom.cap"]');
  assert.equal(await decisionInferToggle.count(), 1, "decision.infer must render via fallback");
  assert.equal(await unknownCapToggle.count(), 1, "unknown capability future.custom.cap must render via fallback");
  assert.equal(await unknownCapToggle.getAttribute("aria-checked"), "false");

  await afterglowToggle.click();
  await decisionInferToggle.click();
  await unknownCapToggle.click();
  await page.getByRole("button", { name: "保存授权" }).click();
  const savedWrites = await page.evaluate(() => window.writes);
  assert.equal(savedWrites.length, 1);
  assert.deepEqual(savedWrites[0].capabilities, ["afterglow.record", "decision.infer", "future.custom.cap"]);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "0px horizontal overflow on 390px mobile");
});
