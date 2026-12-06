"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const pageDir = path.resolve(__dirname, "../pages/陪伴小屋");
const selfRelSource = fs.readFileSync(path.join(pageDir, "self-relationship.js"), "utf8");
const selfCssSource = fs.readFileSync(path.join(pageDir, "self-page.css"), "utf8");
const configEditorSource = fs.readFileSync(path.join(pageDir, "config-editor.js"), "utf8");
const appSource = fs.readFileSync(path.join(pageDir, "app.js"), "utf8");
const indexHtmlSource = fs.readFileSync(path.join(pageDir, "index.html"), "utf8");
const pageBuildManifest = JSON.parse(fs.readFileSync(path.join(pageDir, "page-build.json"), "utf8"));

const settle = async () => {
  for (let i = 0; i < 8; i++) await new Promise(resolve => setImmediate(resolve));
};

function makeAffectHarness({ initialSettings, confirmResult = true } = {}) {
  const calls = [];
  const confirmCalls = [];
  let nextConfirm = confirmResult;
  let opSeq = 0;
  let tokenSeq = 0;
  const profile = {
    edit_token: "profile-v1",
    settings: {
      default_nickname: "阿澈",
      role_relation: "好友",
      user_gender: "",
      user_birthday: "",
      user_occupation: "",
      interaction: "",
      extra: "",
    },
  };
  const contact = {
    edit_token: "contact-v1",
    scope: "window",
    settings: { enabled: true, automatic_enabled: false, quiet_enabled: false, note: "", style_prompt: "" },
    provenance: {
      enabled: { explicit: false },
      automatic_enabled: { explicit: false },
      quiet_enabled: { explicit: false },
      note: { explicit: false },
      style_prompt: { explicit: false },
    },
  };
  let affect = {
    edit_token: "a".repeat(64),
    scope: "relationship",
    settings: initialSettings !== undefined ? { ...initialSettings } : {
      enabled: true,
      positive_half_life_minutes: 90,
      negative_half_life_minutes: 120,
      show_milestone: true,
      emotional_spill_enabled: false,
      emotional_spill_cooldown_minutes: 180,
    },
    state: {
      affect_label: "warm",
      affect_label_zh: "温和",
      positive_tier: "warm",
      positive_level: 2.6,
      avoidant_level: 0,
      hurt_level: 0,
      turn_count: 18,
      recent_repair_turns: 0,
    },
    temperature: {
      tier: "warm",
      tier_label: "温和亲近",
      hint: "【本轮情绪底色】当下氛围轻松温和，语气温润自然，可以多带一点熟稔笑意。",
    },
    milestone: {
      stage_index: 4,
      stage_id: "friendly",
      title: "合得来",
      tone_hint: "可以自然打趣，多一点熟人间的默契",
      affinity_score: 260,
      next_threshold: 360,
      progress: 0.286,
    },
    spill: { active: false, kind: "none" },
  };

  const saveAffectBtn = { disabled: true };
  const affectCount = { textContent: "" };
  const root = {
    innerHTML: "",
    handlers: {},
    addEventListener(type, cb) { this.handlers[type] = cb; },
    querySelector(selector) {
      if (selector === '[data-self-relationship-action="save-affect"]') return saveAffectBtn;
      if (selector === ".self-affect-settings .self-relationship-actions>span") return affectCount;
      return null;
    },
  };
  const person = {
    subject_id: "core-1",
    native_account_id: "10001",
    display_name: "阿澈",
    platform: "qq-main",
    bot_id: "bot-a",
    account_id: "account-a",
    role_id: "role-a",
    private_target: true,
    settings_available: true,
    identity_tier: "core",
  };
  const product = {
    role: () => ({ role_id: "role-a" }),
    roleTarget: () => ({ bot_id: "bot-a" }),
    roleLabel: () => "云汐",
    platformLabel: () => "QQ · OneBot",
    acquaintanceDirectory: async () => ({ persons: [person] }),
    errorLabel: () => "读取失败。",
    request: async (method, route, body) => {
      calls.push({ method, route, body });
      if (method === "GET") return { sections: { profile, contact, affect } };
      if (body.sections?.affect) {
        const changes = { ...body.sections.affect.changes };
        const resetRequested = changes.reset_state === true;
        delete changes.reset_state;
        tokenSeq += 1;
        const tokenChar = String.fromCharCode("a".charCodeAt(0) + tokenSeq);
        affect = {
          ...affect,
          edit_token: tokenChar.repeat(64),
          settings: { ...affect.settings, ...changes },
          state: resetRequested
            ? { ...affect.state, affect_label: "baseline", affect_label_zh: "平稳", positive_level: 0, hurt_level: 0 }
            : affect.state,
          temperature: resetRequested
            ? { tier: "neutral", tier_label: "平稳自然", hint: "" }
            : affect.temperature,
        };
      }
      return { sections: { profile, contact, affect } };
    },
  };
  const window = {
    CompanionProduct: product,
    crypto: { randomUUID: () => `op-affect-ui-${++opSeq}` },
    CompanionWorkbench: {
      scopeHintMarkup: (text, label) => `<span aria-label="${label}">${text}</span>`,
      scopeHintClick: () => false,
      scopeHintKeydown() {},
      scopeHintReset() {},
    },
    CompanionConfirm: async (opts) => {
      confirmCalls.push(opts);
      return nextConfirm;
    },
  };
  const document = { addEventListener() {} };
  vm.runInNewContext(selfRelSource, {
    window,
    document,
    Promise,
    Date,
    Math,
    JSON,
    Object,
    Boolean,
    String,
    Number,
    Map,
    Set,
    Array,
    Error,
  });
  return {
    root,
    calls,
    confirmCalls,
    setConfirmResult(val) { nextConfirm = val; },
    saveAffectBtn,
    affectCount,
    editor: window.CompanionSelfRelationship,
  };
}

test("角色稳定档案 UI 包含世界观时代适配选项与内心独白声线字段", () => {
  assert.match(configEditorSource, /worldview_adaptation:\s*"世界观时代适配"/);
  assert.match(configEditorSource, /worldview_custom_note:\s*"自定义世界观说明"/);
  assert.match(configEditorSource, /persona_inner_voice_prompt:\s*"内心独白声线"/);
  assert.match(configEditorSource, /auto:\s*"自动识别"/);
  assert.match(configEditorSource, /modern:\s*"现代日常"/);
  assert.match(configEditorSource, /ancient:\s*"古风架空"/);
  assert.match(configEditorSource, /fantasy:\s*"奇幻异世"/);
  assert.match(configEditorSource, /custom:\s*"自定义"/);
  assert.match(configEditorSource, /segmentedChoices:\s*\["worldview_adaptation"/);
  assert.match(appSource, /'persona_inner_voice_prompt'/);
  assert.match(appSource, /'worldview_adaptation','worldview_custom_note'/);
  assert.match(appSource, /\[data-self-affect-field\]/);
  assert.match(appSource, /SEARCH_EXTENDED_FIELD_DATA_KEYS=\[[^\]]*'selfAffectField'/);
  assert.match(selfCssSource, /\.self-contact-fields,\.self-affect-fields\{grid-template-columns:minmax\(0,1fr\)\}/);
});

test("相处资料页渲染互动情绪与关系弧光卡片并支持切换、保存与抚平情绪", async () => {
  const h = makeAffectHarness();
  h.editor.mount(h.root);
  await settle();

  // Renders temperature tier, affect label, 9-stage milestone badge, and plain Chinese controls.
  assert.match(h.root.innerHTML, /互动情绪与关系弧光/);
  assert.match(h.root.innerHTML, /温和亲近/);
  assert.match(h.root.innerHTML, /温和/);
  assert.match(h.root.innerHTML, /第 4 阶 · 合得来/);
  assert.match(h.root.innerHTML, /开启互动情绪温度/);
  assert.match(h.root.innerHTML, /轻柔情绪外溢/);
  assert.match(h.root.innerHTML, /情绪自然回落节奏/);

  // Toggle emotional spill + change half-life to 120 minutes.
  h.root.handlers.change({
    target: {
      type: "checkbox",
      checked: true,
      dataset: { selfAffectField: "emotional_spill_enabled" },
      closest(selector) { return selector === "[data-self-affect-field]" ? this : null; },
    },
  });
  h.root.handlers.change({
    target: {
      type: "select-one",
      value: "120",
      dataset: { selfAffectField: "positive_half_life_minutes" },
      closest(selector) { return selector === "[data-self-affect-field]" ? this : null; },
    },
  });
  assert.equal(h.editor.isDirty(), true);
  assert.equal(h.saveAffectBtn.disabled, false);
  assert.equal(h.affectCount.textContent, "2 项未保存");

  // Save affect settings.
  h.root.handlers.click({
    target: {
      dataset: { selfRelationshipAction: "save-affect" },
      closest(selector) { return selector === "[data-self-relationship-action]" ? this : null; },
    },
  });
  await settle();

  const saveCall = h.calls.find(c => c.method === "POST");
  assert.ok(saveCall);
  assert.equal(saveCall.route, "acquaintance/settings");
  assert.equal(saveCall.body.sections.affect.changes.emotional_spill_enabled, true);
  assert.equal(saveCall.body.sections.affect.changes.positive_half_life_minutes, 120);
  assert.equal(saveCall.body.sections.affect.changes.negative_half_life_minutes, 160);
  assert.equal(h.editor.isDirty(), false);
  assert.match(h.root.innerHTML, /互动情绪与关系弧光设置已保存/);

  // Reset transient affect back to baseline while preserving milestone badge.
  h.root.handlers.click({
    target: {
      dataset: { selfRelationshipAction: "reset-affect" },
      closest(selector) { return selector === "[data-self-relationship-action]" ? this : null; },
    },
  });
  await settle();

  const resetCall = h.calls.at(-1);
  assert.equal(resetCall.method, "POST");
  assert.equal(resetCall.body.sections.affect.changes.reset_state, true);
  assert.match(h.root.innerHTML, /当前互动情绪已抚平回平稳状态/);
  assert.match(h.root.innerHTML, /平稳自然/);
  assert.match(h.root.innerHTML, /第 4 阶 · 合得来/);
  assert.equal(h.confirmCalls.length, 1);
});

test("新角色空 settings 基线关闭互动情绪与里程碑开关可正确标脏并保存", async () => {
  const h = makeAffectHarness({ initialSettings: {} });
  h.editor.mount(h.root);
  await settle();

  // Default-true toggles render checked even when backend settings object is empty.
  assert.match(h.root.innerHTML, /data-self-affect-field="enabled" checked/);
  assert.match(h.root.innerHTML, /data-self-affect-field="show_milestone" checked/);
  assert.doesNotMatch(h.root.innerHTML, /data-self-affect-field="emotional_spill_enabled" checked/);

  // Turning off enabled and show_milestone marks dirty and unlocks Save.
  h.root.handlers.change({
    target: {
      type: "checkbox",
      checked: false,
      dataset: { selfAffectField: "enabled" },
      closest(selector) { return selector === "[data-self-affect-field]" ? this : null; },
    },
  });
  assert.equal(h.editor.isDirty(), true);
  assert.equal(h.saveAffectBtn.disabled, false);
  assert.equal(h.affectCount.textContent, "1 项未保存");

  h.root.handlers.change({
    target: {
      type: "checkbox",
      checked: false,
      dataset: { selfAffectField: "show_milestone" },
      closest(selector) { return selector === "[data-self-affect-field]" ? this : null; },
    },
  });
  assert.equal(h.affectCount.textContent, "2 项未保存");

  h.root.handlers.click({
    target: {
      dataset: { selfRelationshipAction: "save-affect" },
      closest(selector) { return selector === "[data-self-relationship-action]" ? this : null; },
    },
  });
  await settle();

  const post = h.calls.find(c => c.method === "POST");
  assert.ok(post);
  assert.deepEqual({ ...post.body.sections.affect.changes }, {
    enabled: false,
    show_milestone: false,
  });
  assert.equal(h.editor.isDirty(), false);
});

test("抚平当前情绪须经弹窗确认，取消不提交，确认仅发 reset_state 且保留未保存草稿", async () => {
  const h = makeAffectHarness({ confirmResult: false });
  h.editor.mount(h.root);
  await settle();

  // Edit emotional_spill_enabled without saving.
  h.root.handlers.change({
    target: {
      type: "checkbox",
      checked: true,
      dataset: { selfAffectField: "emotional_spill_enabled" },
      closest(selector) { return selector === "[data-self-affect-field]" ? this : null; },
    },
  });
  assert.equal(h.editor.isDirty(), true);

  // Cancel confirmation -> 0 POST calls.
  h.root.handlers.click({
    target: {
      dataset: { selfRelationshipAction: "reset-affect" },
      closest(selector) { return selector === "[data-self-relationship-action]" ? this : null; },
    },
  });
  await settle();
  assert.equal(h.confirmCalls.length, 1);
  assert.equal(h.calls.filter(c => c.method === "POST").length, 0);

  // Confirm reset -> submits ONLY {reset_state: true}, preserves unsaved draft, updates edit_token.
  h.setConfirmResult(true);
  h.root.handlers.click({
    target: {
      dataset: { selfRelationshipAction: "reset-affect" },
      closest(selector) { return selector === "[data-self-relationship-action]" ? this : null; },
    },
  });
  await settle();
  assert.equal(h.confirmCalls.length, 2);
  const postsAfterReset = h.calls.filter(c => c.method === "POST");
  assert.equal(postsAfterReset.length, 1);
  assert.deepEqual({ ...postsAfterReset[0].body.sections.affect.changes }, { reset_state: true });
  assert.equal(h.editor.isDirty(), true);
  assert.match(h.root.innerHTML, /data-self-affect-field="emotional_spill_enabled" checked/);

  // Saving draft afterwards uses the fresh edit_token returned by reset.
  h.root.handlers.click({
    target: {
      dataset: { selfRelationshipAction: "save-affect" },
      closest(selector) { return selector === "[data-self-relationship-action]" ? this : null; },
    },
  });
  await settle();
  const postsAfterSave = h.calls.filter(c => c.method === "POST");
  assert.equal(postsAfterSave.length, 2);
  assert.equal(postsAfterSave[1].body.sections.affect.edit_token, "b".repeat(64));
  assert.deepEqual({ ...postsAfterSave[1].body.sections.affect.changes }, { emotional_spill_enabled: true });
  assert.equal(h.editor.isDirty(), false);
});

test("self-relationship.js 禁原生 confirm/alert 且 index.html 使用 12 位内容哈希同步缓存", () => {
  assert.doesNotMatch(selfRelSource, /\b(?:window\.)?(?:confirm|alert)\s*\(/);
  for (const scriptName of ["self-relationship.js", "search-engine.js"]) {
    const expectedHash = String(pageBuildManifest.files[scriptName] || "").slice(0, 12);
    assert.equal(expectedHash.length, 12);
    assert.ok(
      indexHtmlSource.includes(`${scriptName}?v=${expectedHash}`),
      `index.html must reference ${scriptName}?v=${expectedHash}`,
    );
  }
});
