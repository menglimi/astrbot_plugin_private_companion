"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function buildSearchContext() {
  const win = {
    location: { hash: "", search: "", href: "http://localhost/" },
    history: { replaceState() {}, pushState() {} },
    addEventListener() {},
    removeEventListener() {},
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    CompanionProduct: {
      scopeKey: () => "role-a",
      identity: () => ({ installation_id: "i", operator_id: "o" }),
      role: () => ({ reply_api: "r/reply", config_api: "r/config", state_api: "r/state", model_api: "r/model" }),
      windowRole: () => ({ role_id: "r1", reply_api: "r/reply", config_api: "r/config", state_api: "r/state", model_api: "r/model" }),
      selection: () => ({ target_id: "t1", bot_id: "b1", role_id: "r1" }),
      target: () => ({ target_id: "t1", bot_id: "b1", scope_kind: "group", participant_id: "u1", display_name: "测试群" }),
      relative: v => v,
      request: async () => ({}),
    },
  };
  const doc = {
    readyState: "complete",
    documentElement: { dataset: {}, style: { setProperty() {} } },
    body: { classList: { toggle() {}, add() {}, remove() {} }, append() {} },
    head: { appendChild() {} },
    addEventListener() {},
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => null,
    createElement: () => ({ setAttribute() {}, querySelector: () => null, querySelectorAll: () => [], append() {}, remove() {} }),
  };
  const ctx = vm.createContext({
    window: win, document: doc, globalThis: win, location: win.location, history: win.history,
    console, structuredClone, setTimeout, clearTimeout, requestAnimationFrame: cb => cb(),
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    crypto: { randomUUID: () => "uuid" },
    CSS: { escape: s => String(s) },
    Event: class {},
    CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o?.detail; } },
    MutationObserver: class { observe() {} disconnect() {} },
    WeakMap, WeakSet, URLSearchParams, RegExp, Intl, Math, Date, JSON, Object, Array, Map, Set, Number, String, Boolean, Promise,
  });
  ctx.window = win;
  win.window = win;

  for (const file of [
    "shell.js", "page-guards.js", "search-catalog.generated.js", "search-engine.js",
    "config-tiers.js", "workbench-page.js", "config-editor.js", "reply-page.js",
    "host-options-page.js", "state-maintenance.js", "memory-settings-section.js",
    "perception-native-page.js", "contact-page.js", "appearance-page.js",
    "expression-page.js", "learning-page.js", "quota-workbench.js", "models-page.js",
    "image-materials-page.js", "maintenance-page.js", "laya-control-center.js",
    "decision-page.js", "understanding-page.js", "semantic-page.js",
    "role-profile-transfer.js", "soul-panel.js", "cep-authorization.js", "experience-presets.js",
  ]) {
    if (fs.existsSync(path.join(PAGE_DIR, file))) {
      vm.runInContext(readPage(file), ctx, { filename: file });
    }
  }
  const appSrc = readPage("app.js");
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  vm.runInContext(appSrc.slice(0, cutoff), ctx, { filename: "app.js" });
  return ctx;
}

test("search engine indexes vision_review_engine and vision review provider controls cleanly", () => {
  const ctx = buildSearchContext();
  const rank = q => vm.runInContext(`rankedSearchResults(${JSON.stringify(q)})`, ctx).filter(r => r && r.kind === "setting");

  for (const [query, expectedField] of [
    ["识图复核方式", "vision_review_engine"],
    ["Jev 表情复核", "vision_review_engine"],
    ["视觉复核模型", "vision_review_provider"],
    ["视觉复核备用模型", "vision_review_fallback_provider"],
  ]) {
    const items = rank(query);
    const matched = items.find(
      entry =>
        entry.field === expectedField ||
        String(entry.key || "").endsWith(expectedField) ||
        String(entry.location?.selector || "").includes(expectedField)
    );
    assert.ok(matched, `Expected query "${query}" to resolve "${expectedField}", got: ${items.slice(0, 5).map(i => i.field || i.label).join(", ")}`);
    assert.equal(matched.location.tab, "expression");
    assert.equal(matched.location.expressionModule, "expression-reaction");
    assert.equal(matched.location.root, "#semanticExpressionWorkspace");
    assert.match(matched.location.selector, new RegExp(`data-semantic-field="${expectedField}"`));
  }
});

test("Playwright UI audit: vision_review_engine 4-mode selector mounts, updates hints, and has zero overflow across desktop and mobile", async () => {
  const { chromium } = require("playwright");
  const bundleCss = readPage("home-bundle.css") + "\n" + readPage("subpages-bundle.css");
  const workbenchJs = readPage("workbench-page.js");
  const semanticJs = readPage("semantic-page.js");

  const html = `<!doctype html>
  <html lang="zh-CN" data-theme-ready="1" data-room-ready="1"><head><meta charset="utf-8"><style>${bundleCss}\nbody{margin:0;padding:16px;background:var(--t-surface);color:var(--t-text-strong);}</style></head>
  <body><main><div id="semanticExpressionWorkspace"></div></main></body></html>`;

  const browser = await chromium.launch({ headless: true });
  try {
    for (const vp of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
      const page = await browser.newPage({ viewport: vp });
      const errors = [];
      page.on("pageerror", e => errors.push(String(e)));
      page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
      await page.setContent(html, { waitUntil: "load" });
      await page.addScriptTag({
        content: `
          window.lucide = { createIcons() {} };
          window.CompanionConfirm = () => Promise.resolve(true);
          window.__savedPayloads = [];
          window.AstrBotPluginPage = {
            apiGet: async () => ({
              state: 'ready',
              selection_ready: true,
              reaction_ready: true,
              providers: {
                analysis: [
                  { id: 'vision-primary', name: '主力视觉模型' },
                  { id: 'vision-backup', name: '备用视觉模型' },
                ],
                embedding: [{ id: 'embed-main', name: '向量模型' }],
                rerank: [],
              },
              settings: {
                revision: 2,
                enabled: true,
                memory_enabled: true,
                reactions_enabled: true,
                reactions_private_enabled: true,
                reactions_group_enabled: true,
                reactions_proactive_enabled: false,
                reactions_collection_private_enabled: false,
                reactions_collection_group_enabled: false,
                reactions_collection_private_probability: 0.1,
                reactions_collection_group_probability: 0.1,
                reactions_collection_mode: 'confirm',
                reactions_dedup_mode: 'perceptual',
                reactions_trigger_probability: 0.2,
                reactions_cooldown_seconds: 180,
                reactions_delivery_mode: 'separate_after',
                reactions_image_format: 'qq_emoji',
                slang_enabled: true,
                slang_learning: true,
                slang_web_search_enabled: false,
                vision_review: true,
                vision_review_engine: 'auto',
                analysis_provider: 'vision-primary',
                vision_review_provider: 'vision-primary',
                vision_review_fallback_provider: 'vision-backup',
                analysis_timeout_seconds: 30,
                vision_review_timeout_seconds: 15,
                timeout_seconds: 8,
                batch_size: 24,
                learning_interval_seconds: 21600,
                slang_web_search_candidates: 4,
                slang_web_search_results: 2,
              },
              catalog: { reaction: { enabled: 1, total: 1 }, slang: { enabled: 0 } },
              sessions: [],
              items: [],
              next_after: null,
            }),
            apiPost: async (route, payload) => {
              window.__savedPayloads.push(payload);
              return { status: 'ok' };
            },
          };
          window.CompanionProduct = {
            hosted: () => true,
            scopeKey: () => 'demo-role',
            selection: () => ({ target_id: 'target-1', role_id: 'role-1' }),
            target: () => ({ scope_kind: 'group', group_id: 'g-1' }),
            unwrap: v => v,
            bridgeNow: () => window.AstrBotPluginPage,
            bridgeFor: async () => window.AstrBotPluginPage,
          };
        `,
      });
      await page.addScriptTag({ content: workbenchJs });
      await page.addScriptTag({ content: semanticJs });
      await page.evaluate(() => {
        window.CompanionSemanticPage.mount(document.getElementById("semanticExpressionWorkspace"), { view: "expression" });
      });
      await page.waitForSelector('select[name="vision_review_engine"]', { state: "attached", timeout: 5000 });

      const metrics = await page.evaluate(() => {
        const sel = document.querySelector('select[name="vision_review_engine"]');
        const rect = sel.getBoundingClientRect();
        const style = getComputedStyle(sel);
        const options = Array.from(sel.options).map(o => ({ value: o.value, text: o.textContent.trim() }));
        const hint = document.querySelector("[data-vision-engine-hint]")?.textContent?.trim() || "";
        const fieldTargets = [
          "vision_review_engine",
          "vision_review_provider",
          "vision_review_fallback_provider",
        ].map(f => {
          const el = document.querySelector(`[data-semantic-field="${f}"]`);
          return el ? el.getBoundingClientRect().height > 0 : false;
        });
        return {
          options,
          hint,
          fieldTargets,
          rect: { w: rect.width, h: rect.height },
          display: style.display,
          visibility: style.visibility,
          scrollWidth: document.documentElement.scrollWidth,
          clientWidth: document.documentElement.clientWidth,
        };
      });
      assert.ok(metrics.rect.w > 100 && metrics.rect.h > 20, `Select must be visible and sized: ${JSON.stringify(metrics)}`);
      assert.deepEqual(metrics.options.map(o => o.value), ["auto", "decision_multimodal", "vlm", "decision_text"]);
      assert.ok(metrics.options.every(o => o.text.length >= 6));
      assert.match(metrics.hint, /自动选择/);
      assert.deepEqual(metrics.fieldTargets, [true, true, true]);
      assert.ok(
        metrics.scrollWidth <= metrics.clientWidth + 1,
        `Viewport ${vp.width}x${vp.height} overflowed horizontally: scrollWidth=${metrics.scrollWidth} > clientWidth=${metrics.clientWidth}`
      );

      // Switching modes dynamically updates the Chinese hint without reload and submits cleanly.
      await page.selectOption('select[name="vision_review_engine"]', "decision_multimodal");
      const hintMm = await page.textContent("[data-vision-engine-hint]");
      assert.match(hintMm, /2×2 静态四宫格/);

      await page.selectOption('select[name="vision_review_engine"]', "decision_text");
      const hintTxt = await page.textContent("[data-vision-engine-hint]");
      assert.match(hintTxt, /纯文本判断模型/);

      await page.locator('#semanticSettings').evaluate(form => form.requestSubmit());
      await page.waitForFunction(() => window.__savedPayloads.length >= 1, { timeout: 5000 });
      const saved = await page.evaluate(() => window.__savedPayloads[0]);
      assert.equal(saved.action, "configure");
      assert.equal(saved.changes.vision_review_engine, "decision_text");
      assert.equal(saved.changes.vision_review_provider, "vision-primary");
      assert.equal(saved.changes.vision_review_fallback_provider, "vision-backup");
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    await browser.close();
  }
});
