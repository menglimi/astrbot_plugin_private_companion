"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE = path.join(ROOT, "pages", "陪伴小屋");
const WORKSHOP = path.join(ROOT, "pages", "人物设定工坊");

const transferSrc = fs.readFileSync(path.join(PAGE, "role-profile-transfer.js"), "utf8");
const appSrc = fs.readFileSync(path.join(PAGE, "app.js"), "utf8");
const productSrc = fs.readFileSync(path.join(PAGE, "product-page.js"), "utf8");
const configEditorSrc = fs.readFileSync(path.join(PAGE, "config-editor.js"), "utf8");
const workshopAppSrc = fs.readFileSync(path.join(WORKSHOP, "app.js"), "utf8");
const docCardSrc = fs.readFileSync(path.join(ROOT, "docs", "ROLEPLAY_VS_CHARACTER_CARD.md"), "utf8");
const docIntroSrc = fs.readFileSync(path.join(ROOT, "docs", "ROLEPLAY_INTRODUCTION.md"), "utf8");

function makeMockElement(tagName) {
  const listeners = new Map();
  const children = [];
  const attrs = new Map();
  const classes = new Set();
  const el = {
    tagName: String(tagName || "div").toUpperCase(),
    dataset: {},
    style: {},
    children,
    hidden: false,
    disabled: false,
    checked: false,
    open: false,
    value: "",
    textContent: "",
    _innerHTML: "",
    get firstChild() { return children[0] || null; },
    get nextSibling() { return null; },
    set innerHTML(html) { el._innerHTML = String(html || ""); },
    get innerHTML() { return el._innerHTML; },
    classList: {
      add: (...names) => names.forEach(n => classes.add(n)),
      remove: (...names) => names.forEach(n => classes.delete(n)),
      toggle: (name, force) => {
        if (force === undefined) {
          if (classes.has(name)) { classes.delete(name); return false; }
          classes.add(name); return true;
        }
        if (force) classes.add(name); else classes.delete(name);
        return Boolean(force);
      },
      contains: name => classes.has(name),
    },
    set className(val) {
      classes.clear();
      String(val || "").split(/\s+/).filter(Boolean).forEach(n => classes.add(n));
    },
    get className() { return [...classes].join(" "); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k) ?? null; },
    hasAttribute(k) { return attrs.has(k); },
    appendChild(child) { children.push(child); return child; },
    append(...nodes) { children.push(...nodes); },
    insertBefore(child, ref) {
      const idx = children.indexOf(ref);
      if (idx >= 0) children.splice(idx, 0, child);
      else children.unshift(child);
      return child;
    },
    remove() {},
    focus() {},
    select() {},
    showModal() { el.open = true; },
    close() { el.open = false; },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatchEvent(evt) {
      for (const fn of listeners.get(evt.type) || []) fn(evt);
    },
    matches() { return false; },
    closest() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
  return el;
}

function loadTransferHarness({ role = { role_id: "role-demo", role_name: "林小满", persona_id: "p-demo" }, draft = null, apiExport = null } = {}) {
  const docListeners = new Map();
  const handoffCalls = [];
  const dispatchedEvents = [];
  const head = makeMockElement("head");
  const body = makeMockElement("body");
  const actions = makeMockElement("div");
  actions.className = "self-organizer-actions";
  const alertNode = makeMockElement("span");

  const document = {
    head,
    body,
    createElement: tag => makeMockElement(tag),
    querySelector(selector) {
      if (selector === ".self-organizer-actions") return actions;
      if (selector === "[data-role-profile-transfer-alert]") return alertNode;
      return null;
    },
    querySelectorAll() { return []; },
    addEventListener(type, fn) {
      if (!docListeners.has(type)) docListeners.set(type, []);
      docListeners.get(type).push(fn);
    },
    dispatchEvent(evt) {
      dispatchedEvents.push(evt);
      for (const fn of docListeners.get(evt.type) || []) fn(evt);
    },
    execCommand() { return false; },
  };

  const sandbox = {
    window: null,
    document,
    navigator: { clipboard: { writeText: async () => {} } },
    CustomEvent: class CustomEvent {
      constructor(type, init) { this.type = type; this.detail = init?.detail; }
    },
    Blob,
    URL: { createObjectURL: () => "blob:mock", revokeObjectURL: () => {} },
    setTimeout,
    clearTimeout,
    console,
  };
  sandbox.window = sandbox;
  sandbox.window.CompanionProduct = {
    role: () => role,
    relative: p => p,
    async request(method, url) {
      if (method === "GET" && String(url).endsWith("/profile-export")) {
        return apiExport || { fields: {} };
      }
      throw new Error("unexpected request: " + method + " " + url);
    },
    handoffToPersonaWorkshop(payload) {
      handoffCalls.push(payload);
      document.dispatchEvent(new sandbox.CustomEvent("companion:persona-handoff", { detail: payload }));
      return true;
    },
  };
  const registeredSearch = [];
  sandbox.window.CompanionSearchRegistry = {
    register(id, fn) { registeredSearch.push([id, fn()]); },
  };

  vm.runInNewContext(transferSrc, sandbox, { filename: "role-profile-transfer.js" });
  if (draft) {
    sandbox.window.CompanionRoleProfileTransfer.refresh(() => draft);
  }
  return { sandbox, actions, alertNode, head, body, handoffCalls, dispatchedEvents, registeredSearch };
}

test("compilePersonaText aligns with all 8 Persona Workshop sections and excludes CONTROL_FIELDS", () => {
  const { sandbox } = loadTransferHarness();
  const { compilePersonaText } = sandbox.window.CompanionRoleProfileTransfer;

  const full = compilePersonaText({
    name: "林小满",
    species: "人类",
    gender: "女",
    birthday: "08-05",
    age: "大学生",
    occupation: "乐队吉他手",
    identity: "平时低调，熟悉后很护短",
    appearance_points: "齐肩黑发",
    hair: "黑色短发",
    eyes: "偏暖暗红",
    clothing: "宽松卫衣",
    appearance: "习惯把袖口卷起",
    image_identity_hint: "头像常见黑猫",
    personality: "外冷内热",
    emotional_style: "不喜大吵大闹",
    reaction_patterns: "被夸会移开视线",
    first_person: "我",
    speech_style: "简短自然",
    voice_examples: "「嗯，到了说一声。」\n「别熬太晚。」",
    signature_phrases: "行吧",
    daily_habits: "傍晚去河堤散步",
    hobbies: "逛甜品店",
    core_values: "守约",
    desire: "把每一天过稳当",
    motivations: "保护重要的人",
    social_distance: "初见克制，熟后自然",
    boundaries: "不越界干涉隐私",
    taboos: "讨厌被敷衍敷衍",
    world_name: "现代海滨小城",
    era: "当代",
    tone: "温柔日常",
    rules: "遵循现实物理规律",
    scenes: "甜品店、排练室",
    network: "两位乐队好友",
    world_extra: "梅雨季很长",
    world: "日常节奏缓慢",
    key_lore: "高中时组过乐队",
    character_extra: "怕辣但偶尔硬撑",
    // Control fields MUST NEVER leak:
    avatar_data_url: "data:image/jpeg;base64,SECRET_AVATAR",
    main_companion_subject: "user-999",
    expression_private_source_mode: "selected",
    expression_private_source_subject_ids: '["u1"]',
    expression_private_application_mode: "owner",
    expression_private_application_subject_ids: '["u1"]',
    worldview_adaptation: "modern",
    worldview_custom_note: "SECRET_WORLDVIEW_NOTE",
    persona_inner_voice_prompt: "SECRET_INNER_VOICE",
  });

  const expectedHeadings = [
    "## 基本信息",
    "## 外貌特征",
    "## 性格特质",
    "## 兴趣习惯与表达",
    "## 价值、目标与关系",
    "## 社交距离与边界",
    "## 世界设定",
    "## 长期补充条件",
  ];
  assert.equal(full.section_count, 8);
  assert.deepEqual(Array.from(full.sections, s => "## " + s.title), expectedHeadings);
  for (const heading of expectedHeadings) {
    assert.ok(full.text.includes(heading), `missing heading ${heading}`);
  }
  assert.ok(!full.text.includes("头像常见黑猫"), "image_identity_hint should be excluded by default");
  assert.ok(!full.text.includes("SECRET_AVATAR"));
  assert.ok(!full.text.includes("user-999"));
  assert.ok(!full.text.includes("SECRET_WORLDVIEW_NOTE"));
  assert.ok(!full.text.includes("SECRET_INNER_VOICE"));

  const withHint = compilePersonaText({ appearance_points: "齐肩黑发", image_identity_hint: "头像常见黑猫" }, {
    style: "full",
    includeImageHint: true,
  });
  assert.ok(withHint.text.includes("- 图像识别线索：头像常见黑猫"));

  const concise = compilePersonaText({ name: "林小满", personality: "外冷内热\n重诺" }, { style: "concise" });
  assert.ok(!concise.text.includes("## "));
  assert.ok(concise.text.includes("【基本信息】姓名：林小满。"));
  assert.ok(concise.text.includes("【性格特质】性格描述：外冷内热 / 重诺。"));
});

test("empty profile shows gentle inline hint without opening broken modal, and unsaved draft compiles cleanly", async () => {
  const emptyHarness = loadTransferHarness({
    draft: { fields: { avatar_data_url: "data:image/jpeg;base64,AAA", name: "   " }, dirty: false },
  });
  await emptyHarness.sandbox.window.CompanionRoleProfileTransfer.openPersonaExport();
  assert.match(emptyHarness.alertNode.textContent, /还没有可整理的内容/);
  assert.equal(emptyHarness.body.children.filter(el => el.tagName === "DIALOG").length, 0);

  // Verify the button was injected cleanly in .self-organizer-actions.
  assert.ok(
    emptyHarness.actions.children.some(el => el.hasAttribute("data-role-profile-persona-export")),
    "must inject 「整理为 AstrBot 人格文本」 button",
  );
  // Verify search registry includes persona text export aliases.
  const searchItem = emptyHarness.registeredSearch[0][1][0];
  assert.ok(searchItem.aliases.includes("整理为AstrBot人格文本"));
});

test("persona handoff bus, workshop source label, CSS aesthetics (>=44px, zero hardcoded hex), and docs clarity", () => {
  // 1. product-page.js exposes handoffToPersonaWorkshop & forwards sourceLabel
  assert.match(productSrc, /function handoffToPersonaWorkshop\(/);
  assert.match(productSrc, /sourceLabel:\s*pendingWorkshopHandoff\.sourceLabel/);
  assert.match(productSrc, /handoffToPersonaWorkshop,/);

  // 2. app.js switches selfPane to questionnaire when companion:persona-handoff fires from profile tab
  assert.match(
    appSrc,
    /document\.addEventListener\('companion:persona-handoff',\s*\(\)\s*=>\s*\{[\s\S]*?selfPane='questionnaire'[\s\S]*?switchPersonaMode\('questionnaire'\)/,
  );
  assert.match(appSrc, /window\.CompanionRoleProfileTransfer\?\.refresh\?\.\(\(\)=>\{[\s\S]*?instance\.state\.draft/);

  // 3. 人物设定工坊/app.js respects handoff.sourceLabel instead of hardcoding 「新的她」
  assert.match(workshopAppSrc, /handoff\.sourceLabel/);
  assert.match(workshopAppSrc, /已从「\$\{sourceName\}」带入人设草稿/);

  // 4. CSS hygiene: >=44px touch targets & zero hardcoded hex colors in injected style block
  assert.match(transferSrc, /\.role-profile-persona-seg-btn\{[^}]*min-height:44px/);
  assert.match(transferSrc, /\.role-profile-persona-actions \.button\{min-height:44px/);
  assert.match(transferSrc, /\.role-profile-persona-dialog \.icon-button\{min-width:44px;min-height:44px/);
  const styleBlock = transferSrc.match(/style\.textContent\s*=\s*`([\s\S]*?)`;/)?.[1] || "";
  assert.ok(styleBlock.length > 0);
  assert.doesNotMatch(styleBlock, /#[0-9a-fA-F]{3,8}\b/, "must not hardcode hex colors; use semantic tokens");
  assert.doesNotMatch(styleBlock, /\brgba?\(/i, "must not hardcode rgb/rgba colors; use semantic tokens");

  // 5. Hints & docs explicitly clarify non-duplication into main chat system prompt (only birthday read)
  assert.match(appSrc, /主对话只读取生日用于日期感知，绝不会与 AstrBot「人格设定」重复注入/);
  assert.match(configEditorSrc, /主对话仅读取生日用于日期感知，不会与 AstrBot「人格设定」重复注入/);
  assert.match(docCardSrc, /主对话仅读取其中的 `birthday`/);
  assert.match(docIntroSrc, /整理为 AstrBot 人格文本/);
});

let chromium;
try { ({ chromium } = require("playwright")); } catch {}

test("browser E2E: persona text modal renders unsaved draft, toggles full/concise, copies, and hands off to workshop", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    } : {}),
  });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 960, height: 820 } });
  page.setDefaultTimeout(7000);
  await page.setContent('<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready><body><div class="self-organizer-actions"></div></body></html>');
  await page.addStyleTag({ path: path.join(PAGE, "home-bundle.css") });
  await page.addStyleTag({ path: path.join(PAGE, "subpages-bundle.css") });
  await page.evaluate(() => {
    window.__copied = "";
    window.__handoffs = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async text => { window.__copied = text; } },
    });
    window.CompanionProduct = {
      role: () => ({ persona_api: "roles/role-demo/persona", role_id: "role-demo", role_name: "林小满", persona_id: "p-demo" }),
      relative: p => p,
      async request() { throw new Error("should read live draft directly"); },
      handoffToPersonaWorkshop(payload) {
        window.__handoffs.push(payload);
        document.dispatchEvent(new CustomEvent("companion:persona-handoff", { detail: payload }));
        return true;
      },
    };
  });
  await page.addScriptTag({ path: path.join(PAGE, "role-profile-transfer.js") });
  await page.evaluate(() => {
    window.CompanionRoleProfileTransfer.refresh(() => ({
      dirty: true,
      fields: {
        name: "林小满",
        personality: "冷静护短（未保存修改）",
        image_identity_hint: "黑发红瞳猫耳",
        avatar_data_url: "data:image/jpeg;base64,SECRET",
        worldview_custom_note: "INTERNAL_NOTE",
      },
    }));
  });

  await page.locator("[data-role-profile-persona-export]").click();
  const dialog = page.locator("dialog.role-profile-persona-dialog");
  await dialog.waitFor({ state: "visible" });
  await dialog.locator("[data-persona-export-dirty]").waitFor({ state: "visible" });

  const fullText = await dialog.locator("[data-persona-export-text]").inputValue();
  assert.match(fullText, /## 基本信息/);
  assert.match(fullText, /冷静护短（未保存修改）/);
  assert.doesNotMatch(fullText, /黑发红瞳猫耳/);
  assert.doesNotMatch(fullText, /SECRET|INTERNAL_NOTE/);

  // Verify >=44px touch targets on primary action and segmented toggle once entrance motion settles.
  await dialog.evaluate(el => Promise.all(el.getAnimations({ subtree: true }).map(a => a.finished)).catch(() => {}));
  const copyBox = await dialog.locator("[data-persona-export-copy]").boundingBox();
  const segBox = await dialog.locator('[data-persona-export-style="concise"]').boundingBox();
  assert.ok(copyBox && copyBox.height >= 44, `copy button height ${copyBox?.height} < 44`);
  assert.ok(segBox && segBox.height >= 44, `segment button height ${segBox?.height} < 44`);

  // Audit WCAG AA contrast (>= 4.5:1) in BOTH courtyard (light) and night (dark) themes.
  const measureContrasts = async () => page.evaluate(() => {
    const parseColor = str => {
      const m = String(str || "").match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
      if (!m) return null;
      return { r: Number(m[1]), g: Number(m[2]), b: Number(m[3]), a: m[4] === undefined ? 1 : Number(m[4]) };
    };
    const composite = (fg, bg) => ({
      r: fg.r * fg.a + bg.r * (1 - fg.a),
      g: fg.g * fg.a + bg.g * (1 - fg.a),
      b: fg.b * fg.a + bg.b * (1 - fg.a),
      a: 1,
    });
    const resolveBg = el => {
      const layers = [];
      for (let cur = el; cur; cur = cur.parentElement) {
        const c = parseColor(getComputedStyle(cur).backgroundColor);
        if (c && c.a > 0) layers.push(c);
      }
      const base = document.documentElement.dataset.theme === "night"
        ? { r: 22, g: 20, b: 18, a: 1 }
        : { r: 255, g: 255, b: 255, a: 1 };
      return layers.reverse().reduce((acc, layer) => composite(layer, acc), base);
    };
    const luminance = ({ r, g, b }) => {
      const ch = [r, g, b].map(v => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
    };
    const ratio = (sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const fgRaw = parseColor(getComputedStyle(el).color);
      const bg = resolveBg(el);
      const fg = composite(fgRaw, bg);
      const l1 = luminance(fg);
      const l2 = luminance(bg);
      return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2));
    };
    return {
      title: ratio("#roleProfilePersonaExportTitle"),
      callout: ratio(".role-profile-persona-callout"),
      textarea: ratio(".role-profile-persona-textarea"),
      copyBtn: ratio("[data-persona-export-copy]"),
      activeSeg: ratio('[data-persona-export-style="full"]'),
    };
  });

  for (const theme of ["courtyard", "night"]) {
    await page.evaluate(t => { document.documentElement.dataset.theme = t; }, theme);
    const contrasts = await measureContrasts();
    for (const [label, value] of Object.entries(contrasts)) {
      assert.ok(value !== null && value >= 4.5, `${theme} theme ${label} contrast ${value} < 4.5`);
    }
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = "courtyard"; });

  // Audit 390x844 mobile viewport: zero horizontal overflow, >=44px touch targets,
  // and ALL 4 footer buttons strictly inside the visible dialog & viewport bounds.
  await page.setViewportSize({ width: 390, height: 844 });
  const mobileAudit = await dialog.evaluate(el => {
    const rect = el.getBoundingClientRect();
    const footerSelectors = [
      "[data-persona-export-copy]",
      "[data-persona-export-handoff]",
      "[data-persona-export-download]",
      ".role-profile-persona-actions [data-persona-export-close]",
    ];
    const targets = [...footerSelectors, '[data-persona-export-style="concise"]']
      .map(sel => {
        const b = el.querySelector(sel)?.getBoundingClientRect();
        return {
          sel,
          isFooter: footerSelectors.includes(sel),
          top: b ? b.top : -1,
          bottom: b ? b.bottom : 9999,
          left: b ? b.left : -1,
          right: b ? b.right : 9999,
          h: b ? b.height : 0,
          w: b ? b.width : 0,
        };
      });
    return {
      docOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      dialogOverflow: el.scrollWidth > el.clientWidth + 1,
      dialogTop: rect.top,
      dialogBottom: rect.bottom,
      dialogRight: rect.right,
      targets,
    };
  });
  assert.equal(mobileAudit.docOverflow, false, "mobile 390px document must not horizontally overflow");
  assert.equal(mobileAudit.dialogOverflow, false, "mobile 390px dialog must not horizontally overflow");
  assert.ok(mobileAudit.dialogRight <= 391, `mobile dialog right edge ${mobileAudit.dialogRight} > 390`);
  assert.ok(mobileAudit.dialogTop >= 0 && mobileAudit.dialogBottom <= 845,
    `mobile dialog vertical bounds [${mobileAudit.dialogTop}, ${mobileAudit.dialogBottom}] exceed 844px viewport`);
  for (const tInfo of mobileAudit.targets) {
    assert.ok(tInfo.h >= 44, `mobile ${tInfo.sel} height ${tInfo.h} < 44`);
    if (tInfo.isFooter) {
      assert.ok(
        tInfo.top >= mobileAudit.dialogTop - 1 && tInfo.bottom <= mobileAudit.dialogBottom + 1 && tInfo.bottom <= 844.5,
        `mobile footer button ${tInfo.sel} clipped or offscreen: [${tInfo.top}, ${tInfo.bottom}] vs dialog [${mobileAudit.dialogTop}, ${mobileAudit.dialogBottom}] / viewport 844`,
      );
      assert.ok(
        tInfo.left >= 0 && tInfo.right <= 391,
        `mobile footer button ${tInfo.sel} horizontal bounds [${tInfo.left}, ${tInfo.right}] exceed 390px`,
      );
    }
  }
  await page.setViewportSize({ width: 960, height: 820 });

  // Toggle concise mode & image hint.
  await dialog.locator('[data-persona-export-style="concise"]').click();
  const conciseText = await dialog.locator("[data-persona-export-text]").inputValue();
  assert.doesNotMatch(conciseText, /^## /m);
  assert.match(conciseText, /【基本信息】姓名：林小满。/);
  await dialog.locator("[data-persona-export-image-hint]").check();
  const withHintText = await dialog.locator("[data-persona-export-text]").inputValue();
  assert.match(withHintText, /【外貌特征】图像识别线索：黑发红瞳猫耳。/);

  // 1-click Copy.
  await dialog.locator("[data-persona-export-copy]").click();
  assert.equal(await page.evaluate(() => window.__copied), withHintText);
  assert.match(await dialog.locator("[data-persona-export-feedback]").innerText(), /已复制全文/);

  // 1-click Send to Persona Workshop.
  await dialog.locator("[data-persona-export-handoff]").click();
  assert.equal(await dialog.evaluate(el => el.open), false);
  const handoffs = await page.evaluate(() => window.__handoffs);
  assert.equal(handoffs.length, 1);
  assert.equal(handoffs[0].sourceLabel, "角色档案");
  assert.equal(handoffs[0].text, withHintText);
});
