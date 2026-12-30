'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const PAGE_DIR = path.resolve(__dirname, '..', 'pages', '陪伴小屋');
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), 'utf8');

const workbenchSrc = readPage('workbench-page.js');
const adapterSrc = readPage('config-editor.js');
const decisionSrc = readPage('decision-page.js');
const presetSrc = readPage('experience-presets.js');
const modelsSrc = readPage('models-page.js');

const TOKEN = ch => ch.repeat(64);
const flush = () => new Promise(resolve => setImmediate(resolve));
const drains = async (times = 6) => { for (let i = 0; i < times; i += 1) await flush(); };

const REPEAT_SETTINGS = {
  enable_group_repeat_follow: true,
  group_repeat_count_distinct_users_only: false,
  group_repeat_trigger_threshold: 4,
  group_repeat_decision_engine: 'probability',
  group_repeat_laya_confidence_threshold: 0.60,
  group_repeat_interrupt_cooldown_minutes: 5,
  group_repeat_follow_probability: 0.18,
  group_repeat_interrupt_probability: 0.10,
  group_repeat_interrupt_probability_step: 0.12,
  group_repeat_window_seconds: 120,
  group_repeat_interrupt_mode: 'pool',
  group_repeat_interrupt_text: '禁止复读',
  group_repeat_interrupt_provider_id: '',
  group_repeat_interrupt_thinking_effort: 'follow',
  group_repeat_interrupt_timeout_seconds: 8.0,
  group_repeat_interrupt_speculative_prefetch: true,
  group_repeat_interrupt_prewarm_enabled: true,
  group_repeat_interrupt_cancel_after_other_msgs: 2,
  group_repeat_interrupt_quote_on_interleave: true,
  group_repeat_interrupt_images: '[]',
  group_repeat_interrupt_media_strategy: 'image_only',
  group_repeat_interrupt_image_path: '',
};

const REPEAT_FIELDS = {
  enable_group_repeat_follow: {kind: 'boolean', default: true, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_count_distinct_users_only: {kind: 'boolean', default: false, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_trigger_threshold: {kind: 'integer', default: 4, minimum: 3, maximum: 20, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_decision_engine: {kind: 'text', default: 'probability', apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_laya_confidence_threshold: {kind: 'weight', default: 0.60, minimum: 0.30, maximum: 0.95, decimal_places: 2, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_cooldown_minutes: {kind: 'integer', default: 5, minimum: 0, maximum: 60, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_follow_probability: {kind: 'probability', default: 0.18, minimum: 0, maximum: 1, decimal_places: 2, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_probability: {kind: 'probability', default: 0.10, minimum: 0, maximum: 1, decimal_places: 2, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_probability_step: {kind: 'probability', default: 0.12, minimum: 0, maximum: 1, decimal_places: 2, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_window_seconds: {kind: 'integer', default: 120, minimum: 10, maximum: 600, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_mode: {kind: 'text', default: 'pool', apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_text: {kind: 'text', default: '禁止复读', maximum_chars: 1600, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_provider_id: {kind: 'text', default: '', maximum_chars: 128, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_thinking_effort: {kind: 'text', default: 'follow', apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_timeout_seconds: {kind: 'weight', default: 8.0, minimum: 1.0, maximum: 30.0, decimal_places: 2, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_speculative_prefetch: {kind: 'boolean', default: true, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_prewarm_enabled: {kind: 'boolean', default: true, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_cancel_after_other_msgs: {kind: 'integer', default: 2, minimum: 0, maximum: 10, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_quote_on_interleave: {kind: 'boolean', default: true, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_images: {kind: 'text', default: '[]', maximum_chars: 16384, apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_media_strategy: {kind: 'text', default: 'image_only', apply_mode: 'immediate', editable_layers: ['role', 'window']},
  group_repeat_interrupt_image_path: {kind: 'text', default: '', apply_mode: 'immediate', editable_layers: ['role', 'window']},
};

function makeRepeatStatus(overrides = {}) {
  const settings = {...REPEAT_SETTINGS, ...(overrides.settings || {})};
  return {
    settings,
    edit_token: TOKEN('r'),
    revision: 1,
    configuration_token: 'configuration',
    group_id: 'conversation.group_participation',
    scope: 'role',
    apply_mode: 'immediate',
    layers: ['installation', 'role'],
    provenance: Object.fromEntries(Object.keys(settings).map(k => [k, {layer: 'role', explicit: false, revision: 1}])),
    fields: REPEAT_FIELDS,
    chat_providers: overrides.chat_providers || [
      {id: 'gemini-fast', label: 'gemini-fast（gemini-2.5-flash）', model: 'gemini-2.5-flash'},
      {id: 'deepseek-v3', label: 'deepseek-v3', model: 'deepseek-v3'},
    ],
    section: 'group_participation',
  };
}

function mountRepeatEditor(statusOverride = {}) {
  const requests = [];
  let paintedHtml = '';
  const listeners = new Map();
  const holder = {
    isConnected: true,
    dataset: {configHost: 'group_participation'},
    classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) { listeners.get(type)?.delete(fn); },
    querySelector: () => null,
    querySelectorAll: () => [],
    closest: () => null,
    get innerHTML() { return paintedHtml; },
    set innerHTML(v) { paintedHtml = v; },
  };
  const root = {
    isConnected: true,
    textContent: '',
    classList: {add() {}, remove() {}},
    appendChild() {},
    querySelector: sel => sel === '[data-config-host="group_participation"]' ? holder : null,
    querySelectorAll: () => [],
  };
  const document = {
    createElement: () => ({dataset: {}, className: '', setAttribute() {}, innerHTML: ''}),
    querySelector: sel => root.querySelector(sel),
    querySelectorAll: () => [],
  };
  const windowObj = {
    document,
    matchMedia: () => ({matches: false, addEventListener() {}}),
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent() {},
    AstrBotPluginPage: {
      apiGet(route, query) {
        return new Promise((resolve, reject) => requests.push({method: 'GET', route, query, resolve, reject}));
      },
      apiPost(route, body) {
        return new Promise((resolve, reject) => requests.push({method: 'POST', route, body, resolve, reject}));
      },
    },
    CompanionProduct: {
      role: () => ({config_api: '/astrbot_plugin_private_companion/targets/t1/roles/r1/config'}),
      selection: () => ({target_id: 't1'}),
      relative: p => p.replace(/^\/astrbot_plugin_private_companion\//, ''),
      bridgeNow: () => windowObj.AstrBotPluginPage,
      bridgeFor: async () => windowObj.AstrBotPluginPage,
      unwrap: r => r?.data ?? r,
      emitConfigChanged() {},
    },
    lucide: {createIcons() {}},
  };
  const ctx = vm.createContext({
    window: windowObj, document, globalThis: windowObj, console,
    setTimeout, clearTimeout, Promise, Object, Array, Map, Set, Number, String, Boolean, JSON, Math, RegExp, Date,
    Event: class { constructor(type) { this.type = type; } },
    CSS: {escape: s => String(s), supports: () => false},
    crypto: {randomUUID: () => 'repeat-ui-uuid'},
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(workbenchSrc, ctx, {filename: 'workbench-page.js'});
  vm.runInContext(adapterSrc, ctx, {filename: 'config-editor.js'});

  const editor = windowObj.CompanionConfigEditors.create(
    ['group_participation'],
    () => root,
    {group_participation: {sectionIds: ['repeat'], navigationLimit: 0}},
    '',
  );
  editor.paint();
  editor.read();
  return {
    editor,
    requests,
    getHtml: () => paintedHtml,
    async resolveLoad(override = statusOverride) {
      await drains();
      assert.equal(requests.length, 1);
      requests[0].resolve({status: 'ok', data: {sections: {group_participation: makeRepeatStatus(override)}}});
      await drains();
    },
  };
}

test('pool mode hides LLM advanced fields while rendering legacy single-line interrupt text as quotes bubble #1', async () => {
  const env = mountRepeatEditor();
  await env.resolveLoad({settings: {group_repeat_interrupt_mode: 'pool', group_repeat_interrupt_text: '禁止复读'}});
  const html = env.getHtml();

  // Segmented 3-mode choices present
  assert.match(html, /多句轮换/);
  assert.match(html, /人设即兴/);
  assert.match(html, /混合模式/);

  // Quotes widget renders legacy single line as bubble #1 with 1 / 20 句
  assert.match(html, /data-wb-quotes="group_repeat_interrupt_text"/);
  assert.match(html, /<span class="wb-quote-no"[^>]*>1<\/span><textarea data-wb-quote-line="group_repeat_interrupt_text"[^>]*maxlength="80"[^>]*>禁止复读<\/textarea>/);
  assert.match(html, /1 \/ 20 句/);

  // All 7 LLM/hybrid fields are hidden in pool mode
  for (const field of [
    'group_repeat_interrupt_provider_id',
    'group_repeat_interrupt_thinking_effort',
    'group_repeat_interrupt_timeout_seconds',
    'group_repeat_interrupt_speculative_prefetch',
    'group_repeat_interrupt_prewarm_enabled',
    'group_repeat_interrupt_cancel_after_other_msgs',
    'group_repeat_interrupt_quote_on_interleave',
  ]) {
    assert.match(html, new RegExp(`data-wb-row="${field}"[^>]*hidden`), `${field} should be hidden in pool mode`);
  }
});

test('hybrid and llm modes reveal model picker, thinking effort, step=0.5 timeout, and all freshness/prefetch controls', async () => {
  for (const mode of ['llm', 'hybrid']) {
    const env = mountRepeatEditor();
    await env.resolveLoad({
      settings: {
        group_repeat_interrupt_mode: mode,
        group_repeat_interrupt_text: '禁止复读\n队形停一下啦\n别再刷屏了',
      },
    });
    const html = env.getHtml();

    // Multi-line quotes renders 3 bubbles + 3 / 20 句
    assert.match(html, /3 \/ 20 句/);
    assert.match(html, /队形停一下啦/);

    // All 7 advanced fields are visible (NOT hidden)
    for (const field of [
      'group_repeat_interrupt_provider_id',
      'group_repeat_interrupt_thinking_effort',
      'group_repeat_interrupt_timeout_seconds',
      'group_repeat_interrupt_speculative_prefetch',
      'group_repeat_interrupt_prewarm_enabled',
      'group_repeat_interrupt_cancel_after_other_msgs',
      'group_repeat_interrupt_quote_on_interleave',
    ]) {
      const match = html.match(new RegExp(`<div class="wb-field[^"]*" data-wb-row="${field}"[^>]*>`));
      assert.ok(match, `${field} row should exist in ${mode} mode`);
      assert.doesNotMatch(match[0], /\bhidden\b/, `${field} should be visible in ${mode} mode`);
    }

    // Provider picker includes shortened mobile-safe default follow option + loaded AstrBot chat providers
    assert.match(html, /跟随默认（快聊\/主聊）/);
    assert.match(modelsSrc, /跟随默认（快聊\/主聊）/);
    assert.doesNotMatch(modelsSrc, /跟随默认（快聊\/戳一戳\/主聊）/);
    assert.match(html, /gemini-fast（gemini-2\.5-flash）/);
    assert.match(html, /deepseek-v3/);

    // Thinking effort select has all 6 user choices
    for (const label of ['跟随模型默认', '关闭', '极低', '低', '中', '高']) {
      assert.match(html, new RegExp(label));
    }

    // Timeout input respects step="0.5", min="1", max="30", unit "秒"
    assert.match(html, /data-wb-field="group_repeat_interrupt_timeout_seconds"[^>]*min="1" max="30" step="0\.5"/);
  }
});

test('decision-page repeat summary card shows active mode and quote count', () => {
  const panels = new Map(['overview', 'response', 'tempo', 'safety', 'guard', 'group'].map(v => [v, {dataset: {decisionPanel: v}, innerHTML: '', hidden: false}]));
  const root = {
    innerHTML: '',
    dataset: {},
    querySelector: sel => {
      const m = sel.match(/^\[data-decision-panel="([^"]+)"\]$/);
      return m ? panels.get(m[1]) : null;
    },
    querySelectorAll: sel => sel === '[data-decision-panel]' ? [...panels.values()] : [],
    addEventListener() {},
    removeEventListener() {},
  };
  const win = {lucide: {createIcons() {}}};
  vm.runInNewContext(decisionSrc, {window: win});
  win.CompanionDecisionPage.mount(root, {groupSettingsMarkup: '<section id="groupParticipationConfigWorkspace"></section>'});
  win.CompanionDecisionPage.setView('group');
  win.CompanionDecisionPage.updateParticipationStatus({
    scope: 'role',
    settings: {
      enable_group_topic_threads: true,
      group_topic_thread_max: 12,
      enable_group_social_context: false,
      enable_group_repeat_follow: true,
      group_repeat_trigger_threshold: 4,
      group_repeat_follow_probability: 0.18,
      group_repeat_interrupt_mode: 'hybrid',
      group_repeat_interrupt_text: '别刷屏啦\n队形散啦\n歇一歇',
    },
  }, 'role');
  const html = panels.get('group').innerHTML;
  assert.match(html, /阈值 4 人次 · 概率 0\.18 · 混合模式（3 句）/);
  win.CompanionDecisionPage.unmount();
});

test('experience-presets exposes optional hybrid repeat interrupt mode without overriding pool default', () => {
  const win = {};
  vm.runInNewContext(presetSrc, {window: win});
  const preset = win.CompanionExperiencePresets;
  const entry = preset.lookupFieldByPath('conversation.group_participation.group_repeat_interrupt_mode');
  assert.ok(entry, 'group_repeat_interrupt_mode should be registered in experience-presets');
  assert.equal(entry.optional, true);
  assert.equal(entry.natural, 'hybrid');
  assert.equal(entry.classic, undefined);
  assert.ok(Array.isArray(entry.choices) && entry.choices.some(c => c.value === 'hybrid') && entry.choices.some(c => c.value === 'pool'));
  assert.match(entry.note, /多句轮换/);
  assert.match(entry.note, /混合模式/);
  assert.match(presetSrc, /p\.emitConfigChanged\(\{\s*source:\s*"experience-presets",\s*voice:\s*true\s*\}\)/);
  assert.match(presetSrc, /section\.write_layer \|\| section\.configuration_layer \|\| section\.scope \|\| \(routes\.isGroup \? "window" : "role"\)/);
});

test('models-page 功能模型 renders 群复读打断模型 and syncs bidirectionally at 0ms with 群聊参与 → 复读', async () => {
  const requests = [];
  const emitted = [];
  const winListeners = new Map();
  let modelHtml = '';
  let wbHtml = '';
  const modelHandlers = {};
  const wbHandlers = {};
  const openedPaths = [];

  const modelRoot = {
    isConnected: true,
    get innerHTML() { return modelHtml; },
    set innerHTML(v) { modelHtml = v; },
    addEventListener(type, fn) { modelHandlers[type] = fn; },
    removeEventListener(type) { delete modelHandlers[type]; },
    querySelector: () => null,
    querySelectorAll: () => [],
    fire(type, selector, dataset) {
      const target = {
        dataset: dataset || {},
        value: dataset?.value,
        checked: dataset?.checked,
        matches: sel => sel === selector,
        closest: sel => sel === selector ? target : null,
      };
      modelHandlers[type]?.({type, target, stopPropagation() {}});
    },
  };
  const wbHolder = {
    isConnected: true,
    dataset: {configHost: 'group_participation'},
    classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
    addEventListener(type, fn) { wbHandlers[type] = fn; },
    removeEventListener(type) { delete wbHandlers[type]; },
    querySelector: () => null,
    querySelectorAll: () => [],
    closest: () => null,
    get innerHTML() { return wbHtml; },
    set innerHTML(v) { wbHtml = v; },
    fire(type, selector, dataset) {
      const target = {
        dataset: dataset || {},
        value: dataset?.value,
        checked: dataset?.checked,
        matches: sel => sel === selector,
        closest: sel => sel === selector ? target : null,
      };
      wbHandlers[type]?.({type, target, preventDefault() {}});
    },
  };
  const wbRoot = {
    isConnected: true,
    textContent: '',
    classList: {add() {}, remove() {}},
    appendChild() {},
    querySelector: sel => sel === '[data-config-host="group_participation"]' ? wbHolder : null,
    querySelectorAll: () => [],
  };

  const doc = {
    createElement: () => ({dataset: {}, className: '', setAttribute() {}, innerHTML: ''}),
    querySelector: sel => wbRoot.querySelector(sel),
    querySelectorAll: () => [],
    addEventListener() {},
    removeEventListener() {},
  };

  let mutationEpoch = 0;
  const windowObj = {
    document: doc,
    matchMedia: () => ({matches: false, addEventListener() {}}),
    addEventListener(type, fn) {
      if (!winListeners.has(type)) winListeners.set(type, new Set());
      winListeners.get(type).add(fn);
    },
    removeEventListener(type, fn) { winListeners.get(type)?.delete(fn); },
    dispatchEvent(evt) {
      for (const fn of [...(winListeners.get(evt.type) || [])]) fn(evt);
    },
    CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts?.detail; } },
    Event: class { constructor(type) { this.type = type; } },
    AstrBotPluginPage: {
      apiGet(route, query) {
        return new Promise((resolve, reject) => requests.push({method: 'GET', route, query, resolve, reject}));
      },
      apiPost(route, body) {
        return new Promise((resolve, reject) => requests.push({method: 'POST', route, body, resolve, reject}));
      },
    },
    CompanionProduct: {
      hosted: () => true,
      role: () => ({
        model_api: '/astrbot_plugin_private_companion/targets/t1/roles/r1/model',
        config_api: '/astrbot_plugin_private_companion/targets/t1/roles/r1/config',
      }),
      selection: () => ({target_id: 't1'}),
      identity: () => ({installation_id: 'inst', operator_id: 'op'}),
      relative: p => p.replace(/^\/astrbot_plugin_private_companion\//, ''),
      bridgeNow: () => windowObj.AstrBotPluginPage,
      bridgeFor: async () => windowObj.AstrBotPluginPage,
      unwrap: r => r?.data ?? r,
      getMutationEpoch: () => mutationEpoch,
      invalidateGetCache() {},
      emitConfigChanged(detail) {
        mutationEpoch += 1;
        emitted.push(detail);
        windowObj.dispatchEvent(new windowObj.CustomEvent('companion:config-changed', {detail}));
      },
    },
    CompanionSettings: {
      openPath: async p => { openedPaths.push(p); return true; },
    },
    lucide: {createIcons() {}},
  };

  const ctx = vm.createContext({
    window: windowObj, document: doc, globalThis: windowObj, console, AbortController,
    setTimeout, clearTimeout, Promise, Object, Array, Map, Set, Number, String, Boolean, JSON, Math, RegExp, Date,
    Event: windowObj.Event, CustomEvent: windowObj.CustomEvent,
    CSS: {escape: s => String(s), supports: () => false},
    crypto: {randomUUID: () => 'sync-op-' + requests.length},
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(workbenchSrc, ctx, {filename: 'workbench-page.js'});
  vm.runInContext(adapterSrc, ctx, {filename: 'config-editor.js'});
  vm.runInContext(modelsSrc, ctx, {filename: 'models-page.js'});

  // Mount BOTH pages simultaneously to verify 0ms bi-directional sync
  const wbEditor = windowObj.CompanionConfigEditors.create(
    ['group_participation'],
    () => wbRoot,
    {group_participation: {sectionIds: ['repeat'], navigationLimit: 0}},
    '',
  );
  wbEditor.paint();
  wbEditor.read();
  windowObj.CompanionModelsPage.mount(modelRoot);
  await drains();

  // Resolve initial GETs for workbench (group_participation), models tasks, and models group_participation
  const modelStatus = {
    tasks: [{
      kind: 'conversation.reply', lane: 'foreground', capabilities: ['text'], edit_token: TOKEN('m'),
      application_state: 'applied',
      fields: {
        provider: {value: 'gemini-fast', inherited_value: 'gemini-fast', source: 'role', inherited_source: 'installation', explicit: false},
        fallback: {value: '', inherited_value: '', source: 'default', inherited_source: 'default', explicit: false},
        prompt: {value: '', inherited_value: '', source: 'default', inherited_source: 'default', explicit: false},
        max_output_tokens: {value: 4096, inherited_value: 4096, source: 'role', inherited_source: 'installation', explicit: false},
        timeout_seconds: {value: 60, inherited_value: 60, source: 'default', inherited_source: 'default', explicit: false},
        replacement_rules: {value: '[]', inherited_value: '[]', source: 'default', inherited_source: 'default', explicit: false},
        fallback_on_refusal: {value: false, inherited_value: false, source: 'default', inherited_source: 'default', explicit: false},
        refusal_terms: {value: '', inherited_value: '', source: 'default', inherited_source: 'default', explicit: false},
        replacement_scope: {value: 'all', inherited_value: 'all', source: 'default', inherited_source: 'default', explicit: false},
      },
    }],
    providers: [
      {id: 'gemini-fast', capabilities: ['text'], max_output_tokens: 8192},
      {id: 'deepseek-v3', capabilities: ['text'], max_output_tokens: 8192},
    ],
    host_state: 'running',
  };
  let liveRepeat = {
    group_repeat_interrupt_mode: 'hybrid',
    group_repeat_interrupt_provider_id: '',
    group_repeat_interrupt_thinking_effort: 'follow',
  };
  const drainPendingGets = () => {
    for (const req of requests.splice(0, requests.length)) {
      if (req.method === 'GET' && req.route.endsWith('/model')) {
        req.resolve(modelStatus);
      } else if (req.method === 'GET' && req.route.endsWith('/config')) {
        req.resolve({status: 'ok', data: {sections: {group_participation: makeRepeatStatus({settings: liveRepeat})}}});
      } else {
        requests.push(req);
      }
    }
  };
  drainPendingGets();
  await drains();

  // Verify 群复读打断模型 card renders cleanly inside 模型与连接 → 功能模型
  assert.match(modelHtml, /data-repeat-model-card/);
  assert.match(modelHtml, /群复读打断模型/);
  assert.match(modelHtml, /data-repeat-model-field="group_repeat_interrupt_provider_id"/);
  assert.match(modelHtml, /data-repeat-model-field="group_repeat_interrupt_thinking_effort"/);
  assert.match(modelHtml, /data-repeat-jump-group/);

  // Quick link opens 群聊参与 → 复读 directly
  modelRoot.fire('click', '[data-repeat-jump-group]', {});
  assert.deepEqual(openedPaths, ['conversation.group_participation.group_repeat_interrupt_mode']);

  // Direction 1: Edit on 模型与连接 → 功能模型, verify dirty tracking + save + 0ms sync to 群聊参与 → 复读
  modelRoot.fire('change', '[data-repeat-model-field]', {
    repeatModelField: 'group_repeat_interrupt_provider_id',
    value: 'gemini-fast',
  });
  modelRoot.fire('change', '[data-repeat-model-field]', {
    repeatModelField: 'group_repeat_interrupt_thinking_effort',
    value: 'low',
  });
  assert.equal(windowObj.CompanionModelsPage.isDirty(), true);
  assert.ok(windowObj.CompanionModelsPage.changedFields().some(x => x.includes('群复读打断模型')));

  modelRoot.fire('click', '[data-repeat-model-save]', {});
  const saveIdx1 = requests.findIndex(r => r.method === 'POST' && r.route.endsWith('/config/configure'));
  const saveReq1 = saveIdx1 >= 0 ? requests.splice(saveIdx1, 1)[0] : null;
  assert.ok(saveReq1, 'models-page should POST to /config/configure');
  assert.equal(saveReq1.body.section, 'group_participation');
  assert.deepEqual({...saveReq1.body.changes}, {
    group_repeat_interrupt_provider_id: 'gemini-fast',
    group_repeat_interrupt_thinking_effort: 'low',
  });
  liveRepeat = {...liveRepeat, ...saveReq1.body.changes};
  saveReq1.resolve({status: 'ok', data: {result: {operation_id: 'op1', replayed: false, edit_token: TOKEN('s')}}});
  await drains();

  // Synchronously (even before background GET finishes!) 群聊参与 → 复读 already shows gemini-fast + low!
  assert.match(wbHtml, /option value="gemini-fast" selected/);
  assert.match(wbHtml, /option value="low" selected/);
  assert.ok(emitted.some(e => e.source === 'models' && e.group === 'group_participation'));
  drainPendingGets();
  await drains();

  // Direction 2: Edit on 群聊参与 → 复读 and save -> 0ms sync back to 模型与连接 → 功能模型!
  wbHolder.fire('change', '[data-wb-field]', {wbField: 'group_repeat_interrupt_provider_id', value: 'deepseek-v3'});
  wbHolder.fire('change', '[data-wb-field]', {wbField: 'group_repeat_interrupt_thinking_effort', value: 'off'});
  wbHolder.fire('click', '[data-wb-action]', {wbAction: 'save'});
  await drains();
  const saveIdx2 = requests.findIndex(r => r.method === 'POST' && r.route.endsWith('/config/configure'));
  const saveReq2 = saveIdx2 >= 0 ? requests.splice(saveIdx2, 1)[0] : null;
  assert.ok(saveReq2, 'workbench should POST to /config/configure');
  liveRepeat = {...liveRepeat, ...saveReq2.body.changes};
  saveReq2.resolve({status: 'ok', data: {result: {operation_id: 'op2', replayed: false, edit_token: TOKEN('t')}}});
  await drains();

  // Immediately reflects deepseek-v3 + off in 模型与连接 → 功能模型!
  assert.match(modelHtml, /option value="deepseek-v3" selected/);
  assert.match(modelHtml, /option value="off" selected/);
  assert.ok(emitted.some(e => e.source === 'workbench' && e.group === 'group_participation'));
  drainPendingGets();
  await drains();

  windowObj.CompanionModelsPage.unmount();
  wbEditor.unmount?.();
});

test('Wave 7 Group Repeat v2 UI: laya_only hides 3 probability fields, gallery shows thumbnails & media_strategy, legacy path folds cleanly', async () => {
  // 1. laya_only hides all 3 legacy probability fields & shows Laya confidence threshold; empty gallery hides media_strategy
  const envLaya = mountRepeatEditor();
  await envLaya.resolveLoad({
    settings: {
      group_repeat_decision_engine: 'laya_only',
      group_repeat_laya_confidence_threshold: 0.65,
      group_repeat_interrupt_cooldown_minutes: 8,
      group_repeat_interrupt_images: '[]',
      group_repeat_interrupt_image_path: '',
    },
  });
  const htmlLaya = envLaya.getHtml();
  for (const probField of [
    'group_repeat_follow_probability',
    'group_repeat_interrupt_probability',
    'group_repeat_interrupt_probability_step',
  ]) {
    assert.match(htmlLaya, new RegExp(`data-wb-row="${probField}"[^>]*hidden`), `${probField} must be hidden in laya_only`);
  }
  const confRow = htmlLaya.match(/<div class="wb-field[^"]*" data-wb-row="group_repeat_laya_confidence_threshold"[^>]*>/);
  assert.ok(confRow && !/\bhidden\b/.test(confRow[0]), 'confidence threshold must be visible in laya_only');
  assert.match(htmlLaya, /data-wb-row="group_repeat_interrupt_media_strategy"[^>]*hidden/, 'media strategy hides when 0 images configured');
  assert.match(htmlLaya, /data-wb-gallery="group_repeat_interrupt_images"/);
  assert.match(htmlLaya, /上传图片/);
  assert.match(htmlLaya, /从表情包库挑选/);
  assert.match(htmlLaya, /<details class="wb-legacy-path-fold"[^>]*>/);
  assert.match(htmlLaya, /手动填写本机路径（兼容旧配置）/);

  // 2. Populated gallery reveals thumbnails, label inputs, remove button & 3-segment media_strategy!
  const envGallery = mountRepeatEditor();
  await envGallery.resolveLoad({
    settings: {
      group_repeat_decision_engine: 'auto_jev',
      group_repeat_interrupt_images: JSON.stringify([
        {id: 'upload:a.png', path: 'E:/data/a.png', source: 'upload', label: '猫猫无语'},
        {id: 'sticker:s1', path: 'sticker:s1', source: 'sticker', label: '叉腰'},
      ]),
      group_repeat_interrupt_media_strategy: 'mixed',
    },
  });
  const htmlGal = envGallery.getHtml();
  const stratRow = htmlGal.match(/<div class="wb-field[^"]*" data-wb-row="group_repeat_interrupt_media_strategy"[^>]*>/);
  assert.ok(stratRow && !/\bhidden\b/.test(stratRow[0]), 'media strategy must be visible when >= 1 gallery image exists');
  assert.match(htmlGal, /仅发打断图/);
  assert.match(htmlGal, /图文随机混发/);
  assert.match(htmlGal, /先字后图连击/);
  assert.match(htmlGal, /2 \/ 10 张/);
  assert.match(htmlGal, /猫猫无语/);
  assert.match(htmlGal, /data-wb-gallery-remove="group_repeat_interrupt_images"/);
});

test('Wave 7 Group Repeat v2: Laya Control Center & 灵动升级 expose decision_engine, confidence_threshold, and cooldown_minutes', () => {
  const layaSrc = readPage('laya-control-center.js');
  // Laya Control Center wires all 3 fields for bi-directional group_participation sync (decision_engine promoted to first-class switch row)
  assert.match(layaSrc, /id:\s*"group_repeat_decision_engine"/);
  assert.match(layaSrc, /id:\s*"group_repeat_laya_confidence_threshold"/);
  assert.match(layaSrc, /id:\s*"group_repeat_interrupt_cooldown_minutes"/);
  assert.match(layaSrc, /emitConfigChanged\(\{[\s\S]*?domain:\s*"group_participation"/);
  // 灵动升级 exposes all 3 optional settings cleanly
  assert.match(presetSrc, /group_repeat_decision_engine.*auto_jev/);
  assert.match(presetSrc, /group_repeat_laya_confidence_threshold.*0\.6/);
  assert.match(presetSrc, /group_repeat_interrupt_cooldown_minutes/);
  // Narrow mobile <= 480px allows centered wrap on 3-option segmented controls without clipping
  const wbCss = readPage('workbench.css');
  assert.match(wbCss, /@media\(max-width:480px\)\{[\s\S]*?\.wb-segmented:has\(> \.wb-segmented-option:nth-child\(3\):last-child\) \.wb-segmented-option span\{[^}]*white-space:normal;[^}]*text-align:center;[^}]*line-height:1\.25;[^}]*font-size:var\(--fs-micro\);[^}]*padding:var\(--sp-1\);/);
});
