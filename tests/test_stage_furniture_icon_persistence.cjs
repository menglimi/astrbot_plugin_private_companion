"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

test("renderStageBar hydrates icons on mount and preserves live button DOM + <svg> across press/toggle without innerHTML wipe", () => {
  const appSrc = readPage("app.js");
  // Extract STAGE_BAR_ITEMS, I, icons, and renderStageBar cleanly inside a minimal DOM harness.
  const startIdx = appSrc.indexOf("const STAGE_BAR_ITEMS=[");
  const endIdx = appSrc.indexOf("function liteHomeSuspended()", startIdx);
  assert.ok(startIdx > 0 && endIdx > startIdx, "renderStageBar block must exist in app.js");
  const block = appSrc.slice(startIdx, endIdx);

  let innerHtmlWrites = 0;
  let createIconsCalls = 0;
  let lastCreateIconsOpts = null;
  let buttons = [];

  const stageFurniture = {
    _html: "",
    get innerHTML() {
      return this._html;
    },
    set innerHTML(val) {
      innerHtmlWrites += 1;
      this._html = String(val || "");
      const matches = [...this._html.matchAll(/data-shell-furniture="([^"]+)"[^>]*aria-pressed="([^"]+)"[^>]*><i data-lucide="([^"]+)"/g)];
      buttons = matches.map(([, id, pressed, icon]) => ({
        dataset: { shellFurniture: id },
        attrs: { "aria-pressed": pressed },
        hydrated: false,
        icon,
        getAttribute(k) { return this.attrs[k] ?? null; },
        setAttribute(k, v) { this.attrs[k] = String(v); },
      }));
    },
    get childElementCount() {
      return buttons.length;
    },
    querySelectorAll(sel) {
      if (sel === "button[data-shell-furniture]") return buttons;
      if (sel === "i[data-lucide], span[data-lucide]") return buttons.filter(b => !b.hydrated);
      if (sel === "svg[data-lucide]") return buttons.filter(b => b.hydrated);
      if (sel === "[data-lucide]") return buttons;
      return [];
    },
  };

  const sandbox = {
    $: sel => (sel === "#stageFurniture" ? stageFurniture : null),
    I: name => `<i data-lucide="${name}" aria-hidden="true"></i>`,
    window: {
      CompanionShell: { furniture: null },
      lucide: {
        createIcons(opts) {
          createIconsCalls += 1;
          lastCreateIconsOpts = opts;
          const nodes = opts?.root?.querySelectorAll?.("[data-lucide]") || [];
          nodes.forEach(n => { n.hydrated = true; });
        },
      },
    },
    icons(root) {
      const pending = root?.querySelectorAll?.("i[data-lucide], span[data-lucide]") || [];
      if (!pending.length && root?.querySelectorAll?.("svg[data-lucide]")?.length) return;
      sandbox.window.lucide.createIcons({
        root: { querySelectorAll: sel => (sel === "[data-lucide]" ? pending : []) },
        attrs: { "aria-hidden": "true" },
      });
    },
  };

  vm.runInNewContext(`${block}\nglobalThis.renderStageBar = renderStageBar;`, sandbox);

  // 1. Initial mount renders all 7 buttons and immediately hydrates their Lucide icons.
  sandbox.renderStageBar();
  assert.equal(innerHtmlWrites, 1, "initial mount should write innerHTML once");
  assert.equal(buttons.length, 7, "all 7 stage furniture buttons must render");
  assert.equal(createIconsCalls, 1, "initial mount must hydrate icons immediately");
  assert.ok(buttons.every(b => b.hydrated), "every furniture button leading icon must be hydrated on mount");

  const bedButtonRef = buttons.find(b => b.dataset.shellFurniture === "bed");
  assert.ok(bedButtonRef, "bed (睡眠与梦境) button must exist");
  assert.equal(bedButtonRef.getAttribute("aria-pressed"), "false");

  // 2. Pressing '睡眠与梦境' (bed) must NOT rewrite innerHTML or destroy any button/icon!
  sandbox.window.CompanionShell.furniture = "bed";
  sandbox.renderStageBar();
  assert.equal(innerHtmlWrites, 1, "pressing furniture button must NEVER wipe #stageFurniture.innerHTML");
  assert.equal(createIconsCalls, 1, "already-hydrated icons must NOT be re-created/flickered on press");
  assert.strictEqual(
    buttons.find(b => b.dataset.shellFurniture === "bed"),
    bedButtonRef,
    "clicked button DOM node must keep identity (no focus loss or flash)"
  );
  assert.equal(bedButtonRef.getAttribute("aria-pressed"), "true", "selected button aria-pressed must update in-place");
  assert.ok(buttons.every(b => b.hydrated), "all 7 leading <svg> icons must remain intact after press");

  // 3. Switching to 'desk' then toggling off to null keeps innerHTML writes == 1 and all icons intact.
  sandbox.window.CompanionShell.furniture = "desk";
  sandbox.renderStageBar();
  assert.equal(innerHtmlWrites, 1);
  assert.equal(bedButtonRef.getAttribute("aria-pressed"), "false");
  assert.equal(buttons.find(b => b.dataset.shellFurniture === "desk").getAttribute("aria-pressed"), "true");

  sandbox.window.CompanionShell.furniture = null;
  sandbox.renderStageBar();
  assert.equal(innerHtmlWrites, 1);
  assert.ok(buttons.every(b => b.getAttribute("aria-pressed") === "false"));
  assert.ok(buttons.every(b => b.hydrated));

  // 4. If an unhydrated placeholder somehow reappears, renderStageBar self-heals via icons(host).
  bedButtonRef.hydrated = false;
  sandbox.renderStageBar();
  assert.equal(createIconsCalls, 2, "unhydrated placeholder must be self-healed");
  assert.ok(bedButtonRef.hydrated);
});

test("appearance-page, native-extension-management, and app.js never trigger unscoped document-wide Lucide flicker", () => {
  for (const file of ["appearance-page.js", "native-extension-management.js"]) {
    const src = readPage(file);
    assert.doesNotMatch(
      src,
      /createIcons\s*\(\s*\{\s*nodes\s*:[^}]*attrs\s*:/,
      `${file} must pass scoped root alongside nodes so lucide.min.js does not default root=document`
    );
    assert.match(src, /\[data-lucide\]:not\(svg\)/, `${file} must filter out already-rendered <svg> icons`);
  }
  const appSrc = readPage("app.js");
  assert.match(
    appSrc,
    /navigationList\.innerHTML=nextNav;icons\(navigationList\);/,
    "navigationList update must hydrate its Lucide icons"
  );
  assert.match(
    appSrc,
    /theme-swatch-check/,
    "theme swatch checkmark must stay mounted and toggle hidden in-place instead of vanishing on click"
  );
  const shellCss = readPage("shell.css");
  assert.match(
    shellCss,
    /\.stage-furniture-strip button svg\s*\{[^}]*width:\s*14px;[^}]*height:\s*14px;[^}]*flex:\s*0 0 auto;/s,
    "shell.css must lock stage-furniture-strip leading icon dimensions and flex-shrink"
  );
});

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

test("Playwright Chromium: pressing 睡眠与梦境 preserves all 7 leading <svg> icons in real DOM with zero flicker and 0px overflow", { skip: !chromium }, async () => {
  const appSrc = readPage("app.js");
  const startIdx = appSrc.indexOf("const STAGE_BAR_ITEMS=[");
  const endIdx = appSrc.indexOf("function liteHomeSuspended()", startIdx);
  const stageBarBlock = appSrc.slice(startIdx, endIdx);
  const iconsStart = appSrc.indexOf("const I = name =>");
  const iconsEnd = appSrc.indexOf("const configSnapshot =", iconsStart);
  const iconsBlock = appSrc.slice(iconsStart, iconsEnd);
  const lucideSrc = fs.readFileSync(path.join(PAGE_DIR, "assets", "lucide.min.js"), "utf8");
  const tokensCss = readPage("tokens.css");
  const shellCss = readPage("shell.css");

  const html = `<!doctype html><html lang="zh-CN" data-theme="courtyard"><head><meta charset="utf-8">
    <style>${tokensCss}\n${shellCss}</style></head>
    <body><div id="homeShell" data-away="false"><div class="stage-furniture-strip" id="stageFurniture"></div></div>
    <script>${lucideSrc}</script>
    <script>
      const $ = (s, r = document) => r.querySelector(s);
      window.CompanionShell = { furniture: null };
      ${iconsBlock}
      ${stageBarBlock}
      renderStageBar();
      document.getElementById("stageFurniture").addEventListener("click", ev => {
        const btn = ev.target.closest("[data-shell-furniture]");
        if (!btn) return;
        const id = btn.dataset.shellFurniture;
        window.CompanionShell.furniture = window.CompanionShell.furniture === id ? null : id;
        renderStageBar();
      });
    </script></body></html>`;

  const browser = await chromium.launch({ headless: true });
  try {
    for (const vp of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
      const page = await browser.newPage({ viewport: vp });
      await page.setContent(html, { waitUntil: "load" });
      const result = await page.evaluate(() => {
        const strip = document.getElementById("stageFurniture");
        const beforeSvgs = [...strip.querySelectorAll("button[data-shell-furniture] svg")];
        const beforeCount = beforeSvgs.length;
        const bedBtn = strip.querySelector('button[data-shell-furniture="bed"]');
        bedBtn.click();
        const afterSvgs = [...strip.querySelectorAll("button[data-shell-furniture] svg")];
        const sameIdentity = beforeSvgs.length === afterSvgs.length && beforeSvgs.every((s, i) => s === afterSvgs[i]);
        const boxes = afterSvgs.map(s => {
          const r = s.getBoundingClientRect();
          return { w: Math.round(r.width), h: Math.round(r.height) };
        });
        const bedPressed = bedBtn.getAttribute("aria-pressed");
        const overflowX = document.documentElement.scrollWidth - window.innerWidth;
        return { beforeCount, afterCount: afterSvgs.length, sameIdentity, boxes, bedPressed, overflowX };
      });
      assert.equal(result.beforeCount, 7, `expected 7 SVGs before click at ${vp.width}px`);
      assert.equal(result.afterCount, 7, `expected 7 SVGs after clicking 睡眠与梦境 at ${vp.width}px`);
      assert.equal(result.sameIdentity, true, "every <svg> DOM node must stay identical across press (zero flash/re-create)");
      assert.equal(result.bedPressed, "true");
      assert.ok(result.boxes.every(b => b.w >= 12 && b.h >= 12), `every icon must remain visible >=12px: ${JSON.stringify(result.boxes)}`);
      assert.ok(result.overflowX <= 0, `horizontal overflow must be <= 0px at ${vp.width}px, got ${result.overflowX}`);
      await page.close();
    }
  } finally {
    await browser.close();
  }
});
