"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

let chromium;
try { ({chromium} = require("playwright")); } catch {}

const HOUSE_DIR = path.resolve(__dirname, "../pages/陪伴小屋");
const IMAGE_MATERIALS_JS = fs.readFileSync(path.join(HOUSE_DIR, "image-materials-page.js"), "utf8");
const OUTPUT_PAGE_JS = fs.readFileSync(path.join(HOUSE_DIR, "output-page.js"), "utf8");
const SEARCH_ENGINE_JS = fs.readFileSync(path.join(HOUSE_DIR, "search-engine.js"), "utf8");

const SAMPLE_THUMB = "data:image/svg+xml;base64," + Buffer.from(
  '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="100"><rect width="80" height="100" fill="#d9e4d7"/></svg>',
  "utf8",
).toString("base64");

test("合约校验：关联人物用途、LightBox 标注与全局搜索直达注册一致", () => {
  assert.match(IMAGE_MATERIALS_JS, /\["co_character",\s*"关联人物"\]/);
  assert.match(IMAGE_MATERIALS_JS, /co_character:\s*\["co_character"\]/);
  assert.match(OUTPUT_PAGE_JS, /\["co_character",\s*"关联人物"\]/);
  assert.match(OUTPUT_PAGE_JS, /关联人物 · /);

  const ctx = {
    window: {},
    console, AbortController, setTimeout, clearTimeout, Promise, Math, Date, Error,
    Object, String, Array, Set, Map, JSON, Number, RegExp,
  };
  vm.runInNewContext(SEARCH_ENGINE_JS, ctx, {filename: "search-engine.js"});
  const registered = [];
  const origRegister = ctx.window.CompanionSearchRegistry.register.bind(ctx.window.CompanionSearchRegistry);
  ctx.window.CompanionSearchRegistry.register = (name, factory) => {
    registered.push({name, items: factory()});
    return origRegister(name, factory);
  };
  vm.runInNewContext(IMAGE_MATERIALS_JS, ctx, {filename: "image-materials-page.js"});

  const engine = ctx.window.CompanionSearchEngine;
  const registry = ctx.window.CompanionSearchRegistry;
  assert.ok(engine, "CompanionSearchEngine 应成功加载");
  const modItems = registered.flatMap(entry => entry.items);
  const coEntry = modItems.find(item => item.field === "materials_co_character_ref");
  assert.ok(coEntry, "image-materials-page 应注册 materials_co_character_ref 搜索条目");
  assert.equal(coEntry.location.outputTab, "materials");
  assert.match(coEntry.location.selector, /data-im-section="references"/);

  const prepared = engine.prepare(registry.collectSettings(), {
    getTitle: item => item.label,
    getDesc: item => item.help,
    getKey: item => item.field,
    getAliases: item => item.aliases || [],
    getGroup: item => `${item.groupTitle || ""} ${item.sectionTitle || ""}`.trim(),
  });
  for (const query of ["关联人物", "co_character", "双人合照参考", "配角参考图"]) {
    const hits = engine.search(prepared, query);
    assert.ok(hits.length > 0, `全局搜索 "${query}" 应有命中`);
    assert.equal(
      hits[0].item?.field,
      "materials_co_character_ref",
      `全局搜索 "${query}" 应首位命中关联人物参考图入口，实际首位=${hits[0].item?.field}`,
    );
  }
});

test("Playwright 实机渲染：关联人物展开表单、base_identity 隔离、卡片徽章与桌面/移动零溢出", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    } : {}),
  });
  t.after(() => browser.close());

  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  page.setDefaultTimeout(8000);
  const consoleErrors = [];
  const pageErrors = [];
  page.on("console", msg => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", err => pageErrors.push(String(err)));

  await page.setContent(`<!doctype html>
<html data-theme="courtyard" data-theme-ready data-room-ready>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:16px;background:var(--t-canvas);color:var(--t-text)">
  <main class="output-page" style="container:output-page / inline-size;max-width:1200px;margin:0 auto">
    <div id="imageMaterialsWorkspace" class="image-materials-workspace"></div>
  </main>
</body>
</html>`);
  await page.addStyleTag({path: path.join(HOUSE_DIR, "home-bundle.css")});
  await page.addStyleTag({path: path.join(HOUSE_DIR, "subpages-bundle.css")});

  await page.evaluate(thumb => {
    window.__posted = [];
    window.__inventory = {
      settings: {
        references: {enabled: true, daily_outfit_enabled: false},
        wardrobe: {enabled: true},
      },
      references: [
        {
          asset_id: "asset-main",
          label: "林小满日常立绘",
          roles: ["identity"],
          state: "active",
          mime_type: "image/png",
          size_bytes: 184320,
          width: 768,
          height: 1024,
          revision: 1,
          thumbnail: thumb,
          usage: {
            base_identity: true,
            outfit_category: "daily",
            outfit_lock: "request",
            preferred_scene: "",
            scenes: [],
            times: [],
            excluded_scenes: [],
            excluded_times: [],
            subject_name: "林小满",
            subject_aliases: [],
            subject_relation: "",
          },
        },
        {
          asset_id: "asset-co-1",
          label: "陆沉舟站姿",
          roles: ["co_character"],
          state: "active",
          mime_type: "image/png",
          size_bytes: 163840,
          width: 512,
          height: 896,
          revision: 2,
          thumbnail: thumb,
          usage: {
            base_identity: false,
            outfit_category: "",
            outfit_lock: "request",
            preferred_scene: "",
            scenes: [],
            times: [],
            excluded_scenes: [],
            excluded_times: [],
            subject_name: "陆沉舟",
            subject_aliases: ["阿舟", "沉舟"],
            subject_relation: "挚友",
          },
        },
      ],
      wardrobe: [],
      daily_outfit: null,
      scene_presets: [],
    };

    const bridge = {
      async apiGet(pathname) {
        if (pathname.endsWith("/album")) return {status: "ok", data: {items: [], next_cursor: null}};
        if (pathname.endsWith("/daily-outfit/photo")) return {status: "ok", data: {local_date: "2026-10-12", state: "empty"}};
        return {status: "ok", data: JSON.parse(JSON.stringify(window.__inventory))};
      },
      async apiPost(pathname, body) {
        window.__posted.push({pathname, body});
        if (pathname.endsWith("/references/update")) {
          const target = window.__inventory.references.find(r => r.asset_id === body.asset_id);
          if (target) {
            target.label = body.label;
            target.roles = body.roles;
            target.usage = body.usage;
            target.revision += 1;
          }
          return {status: "ok", data: target || {}};
        }
        return {status: "ok", data: {}};
      },
    };

    window.CompanionProduct = {
      scopeKey: () => "scope-cochar-test",
      role: () => ({image_material_api: "image-materials"}),
      relative: p => p,
      bridgeNow: () => bridge,
    };
  }, SAMPLE_THUMB);

  await page.addScriptTag({path: path.join(HOUSE_DIR, "image-materials-page.js")});
  await page.evaluate(() => {
    window.CompanionImageMaterialsPage.mount(document.getElementById("imageMaterialsWorkspace"));
  });

  // Wait for gallery cards to render.
  await page.locator('[data-im-reference-card="asset-co-1"]').waitFor();

  // 1. Base identity row strictly binds main character identity, not co_character.
  const baseRowText = await page.locator(".image-materials-base-reference").innerText();
  assert.match(baseRowText, /基础身份参考 · 林小满日常立绘/);

  // 2. Co-character card shows crisp "关联人物 · 陆沉舟" badge & relation tag; main card does not.
  const coBadge = page.locator('[data-im-reference-card="asset-co-1"] [data-im-cochar-badge]');
  assert.equal(await coBadge.count(), 1);
  assert.match(await coBadge.innerText(), /关联人物 · 陆沉舟/);
  assert.match(await coBadge.innerText(), /挚友/);
  assert.equal(await page.locator('[data-im-reference-card="asset-main"] [data-im-cochar-badge]').count(), 0);

  // 3. Initial edit panel is on main identity card -> co-character fields are hidden (zero interference).
  assert.equal(await page.locator("[data-im-cochar-fields]").count(), 0);
  const baseCheckboxOnMain = page.locator('[data-im-edit-usage="base_identity"]');
  assert.equal(await baseCheckboxOnMain.isDisabled(), false);
  assert.equal(await baseCheckboxOnMain.isChecked(), true);

  // 4. Open edit panel on co_character card -> co-character fields expand and base_identity is locked disabled.
  await page.locator('[data-im-edit-ref="asset-co-1"]').click();
  await page.locator("[data-im-cochar-fields]").waitFor();
  const baseCheckboxOnCo = page.locator('[data-im-edit-usage="base_identity"]');
  assert.equal(await baseCheckboxOnCo.isDisabled(), true);
  assert.equal(await baseCheckboxOnCo.isChecked(), false);
  assert.equal(await page.locator('[data-im-edit-usage="subject_name"]').inputValue(), "陆沉舟");
  assert.equal(await page.locator('[data-im-edit-usage="subject_aliases"]').inputValue(), "阿舟，沉舟");
  assert.equal(await page.locator('[data-im-edit-usage="subject_relation"]').inputValue(), "挚友");

  // 5. Desktop (1440x900) layout & zero horizontal overflow check.
  const checkZeroOverflow = async label => {
    const metrics = await page.evaluate(() => {
      const doc = document.documentElement;
      const targets = [
        ".image-materials-card",
        ".image-materials-cochar-panel",
        ".image-materials-cochar-grid",
        ".image-materials-gallery-grid",
      ];
      const overflows = [];
      if (doc.scrollWidth > doc.clientWidth + 1) {
        overflows.push(`documentElement:${doc.scrollWidth}>${doc.clientWidth}`);
      }
      for (const sel of targets) {
        const el = document.querySelector(sel);
        if (el && el.scrollWidth > el.clientWidth + 1) {
          overflows.push(`${sel}:${el.scrollWidth}>${el.clientWidth}`);
        }
      }
      const grid = document.querySelector(".image-materials-cochar-grid");
      const cols = grid ? getComputedStyle(grid).gridTemplateColumns.split(" ").filter(Boolean).length : 0;
      return {overflows, cols};
    });
    assert.deepEqual(metrics.overflows, [], `${label} 不得出现水平溢出`);
    return metrics;
  };
  const desktopMetrics = await checkZeroOverflow("桌面 1440x900");
  assert.equal(desktopMetrics.cols, 3, "桌面端关联人物三字段应并排展示");

  // 6. Edit subject fields, save, and verify POST payload + updated card badge.
  await page.locator('[data-im-edit-usage="subject_name"]').fill("沈知行");
  await page.locator('[data-im-edit-usage="subject_aliases"]').fill("知行、老沈，Zhixing");
  await page.locator('[data-im-edit-usage="subject_relation"]').fill("学长");
  await page.locator('[data-im-save-ref="asset-co-1"]').click();
  await page.waitForFunction(() => window.__posted.length === 1);

  const saved = await page.evaluate(() => window.__posted[0]);
  assert.equal(saved.pathname, "image-materials/references/update");
  assert.deepEqual(saved.body.roles, ["co_character"]);
  assert.equal(saved.body.usage.base_identity, false);
  assert.equal(saved.body.usage.subject_name, "沈知行");
  assert.deepEqual(saved.body.usage.subject_aliases, ["知行", "老沈", "Zhixing"]);
  assert.equal(saved.body.usage.subject_relation, "学长");
  assert.match(await coBadge.innerText(), /关联人物 · 沈知行/);
  assert.match(await coBadge.innerText(), /学长/);

  // 7. Quick-role button on main card switches cleanly to co_character and locks base_identity.
  await page.locator('[data-im-reference-card="asset-main"] [data-im-edit-ref="asset-main"]').click();
  assert.equal(await page.locator("[data-im-cochar-fields]").count(), 0);
  await page.locator('[data-im-quick-roles="co_character"]').click();
  await page.locator("[data-im-cochar-fields]").waitFor();
  assert.equal(await page.locator('[data-im-edit-usage="base_identity"]').isDisabled(), true);
  assert.equal(await page.locator('[data-im-edit-usage="base_identity"]').isChecked(), false);
  assert.equal(await page.locator('[data-im-edit-role="identity"]').isChecked(), false);
  assert.equal(await page.locator('[data-im-edit-role="co_character"]').isChecked(), true);

  // 8. Local gallery search matches subject_aliases ("老沈") and role filter works.
  await page.locator("[data-im-search]").fill("老沈");
  assert.equal(await page.locator('[data-im-reference-card="asset-co-1"]').count(), 1);
  assert.equal(await page.locator('[data-im-reference-card="asset-main"]').count(), 0);
  await page.locator("[data-im-search]").fill("");

  // 9. Mobile (390x844) layout & zero overflow check (including expanded co-character editor).
  await page.setViewportSize({width: 390, height: 844});
  await page.locator('[data-im-edit-ref="asset-co-1"]').click();
  await page.locator("[data-im-cochar-fields]").waitFor();
  const mobileMetrics = await checkZeroOverflow("移动端 390x844");
  assert.equal(mobileMetrics.cols, 1, "移动端关联人物表单应平滑折叠为单列");

  // 10. Verify co_character-only library NEVER populates baseRow.
  await page.evaluate(() => {
    window.__inventory.references = window.__inventory.references.filter(r => r.asset_id === "asset-co-1");
    window.CompanionImageMaterialsPage.refresh();
  });
  await page.waitForFunction(() => document.querySelectorAll("[data-im-reference-card]").length === 1);
  const coOnlyBaseRow = await page.locator(".image-materials-base-reference").innerText();
  assert.match(coOnlyBaseRow, /基础身份参考未设置/);
  assert.equal(await page.locator(".image-materials-base-reference button").isDisabled(), true);

  assert.deepEqual(consoleErrors, [], `不应产生 console.error: ${consoleErrors.join("; ")}`);
  assert.deepEqual(pageErrors, [], `不应产生未捕获 pageerror: ${pageErrors.join("; ")}`);
});
