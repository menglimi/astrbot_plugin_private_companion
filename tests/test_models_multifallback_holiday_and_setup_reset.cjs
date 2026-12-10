const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const workbenchScript = fs.readFileSync(
  path.join(__dirname, '..', 'pages', '陪伴小屋', 'workbench-page.js'),
  'utf8',
);
const modelsScript = fs.readFileSync(
  path.join(__dirname, '..', 'pages', '陪伴小屋', 'models-page.js'),
  'utf8',
);
const pricingScript = fs.readFileSync(
  path.join(__dirname, '..', 'pages', '陪伴小屋', 'pricing-workbench.js'),
  'utf8',
);
const modelsCss = fs.readFileSync(
  path.join(__dirname, '..', 'pages', '陪伴小屋', 'models-page.css'),
  'utf8',
);

const flush = () => new Promise(resolve => setImmediate(resolve));

function createHarness() {
  const requests = [];
  const docHandlers = {};
  const winHandlers = {};
  const store = new Map();
  let externalModals = [];
  let activeEl = null;
  const document = {
    addEventListener(type, fn) { docHandlers[type] = fn; },
    removeEventListener(type) { delete docHandlers[type]; },
    querySelectorAll(sel) {
      if (!sel) return [];
      return externalModals.filter(m => !m.selectors || m.selectors.some(s => sel.includes(s)));
    },
    querySelector(sel) {
      return this.querySelectorAll(sel)[0] || null;
    },
    get activeElement() { return activeEl; },
    documentElement: { dataset: {} },
    body: { classList: { contains: () => false } },
  };
  const window = {
    document,
    location: { origin: 'http://localhost:6185' },
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    sessionStorage: {
      getItem: key => (store.has(key) ? store.get(key) : null),
      setItem: (key, value) => store.set(key, value),
      removeItem: key => store.delete(key),
    },
    addEventListener(type, fn) { winHandlers[type] = fn; },
    removeEventListener(type) { delete winHandlers[type]; },
    CompanionProduct: {
      hosted: () => true,
      identity: () => ({ installation_id: 'inst-1', operator_id: 'admin' }),
      role: () => ({ role_id: 'role-1', model_api: '/astrbot_plugin_private_companion/model' }),
      roleTarget: () => ({ scope_kind: 'private', roles: [{ role_id: 'role-1', model_api: '/astrbot_plugin_private_companion/model' }] }),
      selection: () => ({ target_id: 'target-1' }),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({ then: resolve => resolve(window.AstrBotPluginPage) }),
    },
    AstrBotPluginPage: {
      apiGet: (route, params, options) => new Promise((resolve, reject) => {
        requests.push({ method: 'GET', route, params, options, resolve, reject });
      }),
      apiPost: (route, values, options) => new Promise((resolve, reject) => {
        requests.push({ method: 'POST', route, values, options, resolve, reject });
      }),
    },
    crypto: { randomUUID: () => 'op-uuid-' + requests.length },
  };
  vm.runInNewContext(workbenchScript, { window, document, setTimeout, clearTimeout });
  vm.runInNewContext(pricingScript, { window, document, console, setTimeout, clearTimeout, Intl, Date, URLSearchParams });
  vm.runInNewContext(modelsScript, {
    window,
    document,
    console,
    AbortController,
    setTimeout,
    clearTimeout,
    Intl,
    Date,
    URLSearchParams,
    crypto: window.crypto,
  });

  function makeRoot() {
    const handlers = {};
    const focused = [];
    let htmlValue = '';
    let domGen = 0;
    let renderCount = 0;
    const node = {
      isConnected: true,
      get innerHTML() { return htmlValue; },
      set innerHTML(val) {
        htmlValue = String(val ?? '');
        domGen++;
        renderCount++;
      },
      get renderCount() { return renderCount; },
      focused,
      addEventListener(type, fn) { handlers[type] = fn; },
      removeEventListener(type) { delete handlers[type]; },
      querySelector(sel) {
        if (sel && sel.includes('data-fb-pop-open')) {
          return { focus() { focused.push(sel); } };
        }
        return null;
      },
      querySelectorAll() { return []; },
      contains(target) {
        return Boolean(target && target._inRoot && target.isConnected === true);
      },
      fire(type, selector, dataset = {}, extraEvent = {}) {
        const capturedGen = domGen;
        const target = {
          _inRoot: true,
          get isConnected() { return capturedGen === domGen; },
          tagName: dataset.tagName || 'BUTTON',
          type: dataset.inputType || '',
          dataset,
          value: dataset.value,
          checked: dataset.checked,
          valueAsNumber: dataset.valueAsNumber,
          matches: candidate => candidate === selector,
          closest: candidate => {
            if (candidate === selector) return target;
            if (candidate.includes('button') && (dataset.isButton || selector.includes('save') || selector.includes('apply'))) {
              return target;
            }
            if (candidate === '[data-fallback-chain]' && dataset.scope) {
              return { dataset: { fallbackChain: dataset.scope } };
            }
            if (candidate.includes('[data-fb-picker]') && dataset.inPicker) {
              return { dataset: { fbPicker: dataset.scope || 'global' } };
            }
            if (candidate.includes('[data-fb-popover]') && dataset.inPopover) {
              return { dataset: { fbPopover: dataset.scope || 'global' } };
            }
            return null;
          },
        };
        const event = { type, target, ...extraEvent };
        handlers[type]?.(event);
        // Simulate real browser bubbling from root -> document (including detached target after innerHTML rebuild!)
        if (type === 'click') {
          docHandlers.click?.(event);
        } else if (type === 'pointerup') {
          docHandlers.pointerup?.(event);
        }
      },
      click(selector, dataset, extraEvent) { this.fire('click', selector, dataset, extraEvent); },
      pointerdown(selector, dataset, extraEvent) { this.fire('pointerdown', selector, dataset, extraEvent); },
      pointerup(selector, dataset, extraEvent) { this.fire('pointerup', selector, dataset, extraEvent); },
      clickOutside() {
        const outsideTarget = { _inRoot: false, isConnected: true, matches: () => false, closest: () => null };
        docHandlers.click?.({ type: 'click', target: outsideTarget });
      },
      input(selector, dataset) { this.fire('input', selector, dataset); },
      change(selector, dataset) { this.fire('change', selector, dataset); },
      keydown(key, extra = {}) {
        let prevented = false;
        docHandlers.keydown?.({
          key,
          preventDefault() { prevented = true; },
          ...extra,
        });
        return prevented;
      },
    };
    return node;
  }

  return {
    page: window.CompanionModelsPage,
    requests,
    makeRoot,
    docHandlers,
    winHandlers,
    setExternalModals(list) { externalModals = list; },
    setActiveElement(el) { activeEl = el; },
  };
}

function makeField(value, extra = {}) {
  return {
    value,
    inherited_value: value,
    source: 'default',
    inherited_source: 'default',
    explicit: false,
    ...extra,
  };
}

function makeTask(kind, overrides = {}) {
  return {
    kind,
    lane: kind === 'conversation.reply' ? 'foreground' : 'background',
    capabilities: ['text'],
    default_prompt: '',
    prompt_version: 'v1',
    prompt_layers: [],
    prompt_sections: [],
    edit_token: 'a'.repeat(64),
    application_state: 'applied',
    apply_mode: 'next_task',
    revision: 1,
    active_rule: null,
    fields: {
      provider: makeField('openai/gpt-5'),
      fallback: makeField('anthropic/claude-4'),
      timeout_seconds: makeField(60),
      max_output_tokens: makeField(2048),
      prompt: makeField(''),
      replacement_rules: makeField('[]'),
      replacement_scope: makeField('all'),
      fallback_on_refusal: makeField(false),
      refusal_terms: makeField(''),
    },
    ...overrides,
  };
}

function makeStatus(overrides = {}) {
  return {
    configuration_layer: 'role',
    host_state: 'running',
    providers: [
      { id: 'openai/gpt-5', model: 'gpt-5', capabilities: ['text', 'image'], max_output_tokens: 16384 },
      { id: 'anthropic/claude-4', model: 'claude-sonnet-4', capabilities: ['text', 'image'], max_output_tokens: 8192 },
      { id: 'deepseek/chat', model: 'deepseek-chat', capabilities: ['text'], max_output_tokens: 8192 },
      { id: 'google/gemini-pro', model: 'gemini-2.5-pro', capabilities: ['text', 'image'], max_output_tokens: 32768 },
    ],
    global_defaults: {
      provider_id: 'openai/gpt-5',
      effective_provider_id: 'openai/gpt-5',
      fallback_provider_id: 'anthropic/claude-4',
      fallback_provider_ids: ['anthropic/claude-4'],
      effective_fallback_provider_id: 'anthropic/claude-4',
      effective_fallback_provider_ids: ['anthropic/claude-4'],
      editable: true,
    },
    calendar_context: {
      evaluated_at: '2026-10-01T02:00:00+00:00', // 10:00 CST National Day
      timezone: 'Asia/Shanghai',
      local_date: '2026-10-01',
      weekday: 3,
      holiday_kind: 'holiday',
      holiday_label: '国庆节',
      is_cn_workday: false,
      is_cn_holiday: true,
    },
    tasks: [
      makeTask('conversation.reply', { core_reply: true }),
      makeTask('memory.reflect'),
    ],
    ...overrides,
  };
}

test('searchable provider popover filters catalog, toggles ordered fallbacks, reorders, and closes on Escape', async () => {
  const { page, requests, makeRoot } = createHarness();
  const root = makeRoot();
  page.mount(root);
  requests[0].resolve(makeStatus());
  await flush();

  // Trigger button replaces flat dropdown in global fallback editor.
  assert.match(root.innerHTML, /data-fb-pop-open="global"/);
  assert.match(root.innerHTML, /已选 1 个备用 · anthropic\/claude-4/);
  assert.doesNotMatch(root.innerHTML, /data-fb-popover="global"/);

  // Open popover -> shows search input, source filter, pinned list, and grouped catalog.
  root.click('[data-fb-pop-open]', { fbPopOpen: 'global', scope: 'global', inPicker: true });
  assert.match(root.innerHTML, /data-fb-popover="global"/);
  assert.match(root.innerHTML, /data-fb-pop-search/);
  assert.match(root.innerHTML, /data-fb-pop-source/);
  assert.match(root.innerHTML, /deepseek\/chat/);
  assert.match(root.innerHTML, /google\/gemini-pro/);

  // Search narrows catalog to matching model/provider.
  root.input('[data-fb-pop-search]', { value: 'gemini' });
  assert.match(root.innerHTML, /google\/gemini-pro/);
  assert.doesNotMatch(root.innerHTML, /data-fb-pop-toggle="deepseek\/chat"/);

  // Toggle adds google/gemini-pro as #2 backup.
  root.click('[data-fb-pop-toggle]', { fbPopToggle: 'google/gemini-pro', scope: 'global', inPicker: true });
  assert.match(root.innerHTML, /已选 2 \/ 8 个备用模型/);

  // Reorder #2 up to #1 via canonical data-fallback-chain-action.
  root.click('[data-fallback-chain-action]', {
    scope: 'global',
    fallbackChainAction: 'up',
    fallbackChainIndex: '1',
    inPicker: true,
  });

  // Escape closes the popover cleanly.
  root.keydown('Escape');
  assert.doesNotMatch(root.innerHTML, /data-fb-popover="global"/);

  // Save global defaults -> sends ordered fallback_provider_ids array.
  root.click('[data-global-default-save]');
  const saveReq = requests.find(r => r.method === 'POST' && r.route === 'model/defaults');
  assert.ok(saveReq);
  assert.deepEqual(Array.from(saveReq.values.fallback_provider_ids), ['google/gemini-pro', 'anthropic/claude-4']);
  saveReq.resolve({ saved: true, global_defaults: { ...makeStatus().global_defaults, fallback_provider_ids: ['google/gemini-pro', 'anthropic/claude-4'] } });
  await flush();
  const refreshReq = requests.at(-1);
  if (refreshReq && refreshReq !== saveReq) refreshReq.resolve(makeStatus());
  await flush();
  page.unmount();
});

test('searchable provider popover supports fuzzy search and full keyboard navigation (ArrowDown/ArrowUp/Enter/Escape)', async () => {
  const { page, requests, makeRoot } = createHarness();
  const root = makeRoot();
  page.mount(root);
  requests[0].resolve(makeStatus());
  await flush();

  // Open task inspector first, then open global popover (verifies Escape closes popover without closing inspector)
  root.click('[data-model-open]', { modelOpen: 'memory.reflect' });
  assert.match(root.innerHTML, /data-fncard="memory\.reflect"/);

  // Open task-scoped popover inside inspector
  const scope = 'task:memory.reflect';
  root.click('[data-fb-pop-open]', { fbPopOpen: scope, scope, inPicker: true });
  assert.match(root.innerHTML, /data-fb-popover="task:memory\.reflect"/);

  // Fuzzy multi-token search: "google 2.5" matches google/gemini-pro (model: gemini-2.5-pro)
  root.input('[data-fb-pop-search]', { value: 'google 2.5' });
  assert.match(root.innerHTML, /data-fb-pop-toggle="google\/gemini-pro"/);
  assert.doesNotMatch(root.innerHTML, /data-fb-pop-toggle="deepseek\/chat"/);

  // Fuzzy token-boundary subsequence: "ggp" matches google/gemini-pro
  root.input('[data-fb-pop-search]', { value: 'ggp' });
  assert.match(root.innerHTML, /data-fb-pop-toggle="google\/gemini-pro"/);
  assert.doesNotMatch(root.innerHTML, /data-fb-pop-toggle="deepseek\/chat"/);

  // Clear search -> selectable order (sorted by source): anthropic/claude-4 (0), deepseek/chat (1), google/gemini-pro (2)
  root.input('[data-fb-pop-search]', { value: '' });
  assert.match(root.innerHTML, /id="fb-pop-opt-0"[^>]*is-active[^>]*data-fb-pop-toggle="anthropic\/claude-4"/);

  // ArrowDown moves highlight to deepseek/chat (index 1)
  assert.equal(root.keydown('ArrowDown'), true);
  assert.match(root.innerHTML, /id="fb-pop-opt-1"[^>]*is-active[^>]*data-fb-pop-toggle="deepseek\/chat"/);

  // ArrowDown again moves highlight to google/gemini-pro (index 2)
  assert.equal(root.keydown('ArrowDown'), true);
  assert.match(root.innerHTML, /id="fb-pop-opt-2"[^>]*is-active[^>]*data-fb-pop-toggle="google\/gemini-pro"/);

  // ArrowUp moves highlight back to deepseek/chat (index 1)
  assert.equal(root.keydown('ArrowUp'), true);
  assert.match(root.innerHTML, /id="fb-pop-opt-1"[^>]*is-active[^>]*data-fb-pop-toggle="deepseek\/chat"/);

  // Enter toggles the highlighted candidate (deepseek/chat) into the fallback chain!
  assert.equal(root.keydown('Enter'), true);
  assert.match(root.innerHTML, /已选 2 \/ 8 个备用模型/);
  assert.match(root.innerHTML, /data-fb-pop-slot="1"[\s\S]*deepseek\/chat/);

  // Escape closes ONLY the popover, keeps the task inspector open, and restores focus to trigger!
  assert.equal(root.keydown('Escape'), true);
  assert.doesNotMatch(root.innerHTML, /data-fb-popover="task:memory\.reflect"/);
  assert.match(root.innerHTML, /data-fncard="memory\.reflect"/);
  assert.ok(root.focused.some(sel => sel.includes('data-fb-pop-open')));

  page.unmount();
});

test('peak policy day_scope selector supports holidays_only all-day rules and live active-rule badge updates', async () => {
  const { page, requests, makeRoot } = createHarness();
  const root = makeRoot();
  const holidayRules = JSON.stringify([
    {
      id: 'holiday-peak',
      enabled: true,
      provider_id: 'deepseek/chat',
      priority: 10,
      keywords: [],
      time_window: {
        timezone: 'Asia/Shanghai',
        start: '09:00',
        end: '18:00',
        weekdays: [0, 1, 2, 3, 4, 5, 6],
        day_scope: 'holidays_only',
        holiday_country: 'CN',
        workdays_only: false,
      },
    },
  ]);
  const st = makeStatus();
  st.tasks[1].fields.replacement_rules = makeField(holidayRules, { explicit: true, source: 'role' });
  st.tasks[1].active_rule = {
    rule_id: 'holiday-peak',
    provider_id: 'deepseek/chat',
    model: '',
    reason: 'time',
    day_scope: 'holidays_only',
    holiday_country: 'CN',
  };

  page.mount(root);
  requests[0].resolve(st);
  await flush();

  // Task row displays active rule badge immediately.
  assert.match(root.innerHTML, /data-row-active-rule="memory\.reflect"/);
  assert.match(root.innerHTML, /命中：deepseek\/chat/);

  // Opening inspector displays active-rule hit bar.
  root.click('[data-model-open]', { modelOpen: 'memory.reflect' });
  assert.match(root.innerHTML, /data-inspector-active-rule="memory\.reflect"/);
  assert.match(root.innerHTML, /holiday-peak/);

  // Switch to Policy tab on memory.reflect -> shows live status bar + CN calendar label + rule hit badge.
  root.click('[data-open-policy]', { openPolicy: 'memory.reflect' });
  assert.match(root.innerHTML, /data-active-rule-badge="memory\.reflect"/);
  assert.match(root.innerHTML, /2026-10-01 · 国庆节/);
  assert.match(root.innerHTML, /data-rule-active-badge="memory\.reflect:0"/);
  assert.match(root.innerHTML, /data-rule-day-scope="memory\.reflect:0"/);
  assert.match(root.innerHTML, /已保存来源 角色默认/);
  root.click('[data-model-scope]', { modelScope: 'conversation' });
  assert.match(root.innerHTML, /作用范围未包含此任务/);
  assert.match(root.innerHTML, /草稿试算/);
  assert.doesNotMatch(root.innerHTML, /data-rule-active-badge="memory\.reflect:0"/);
  root.click('[data-model-scope]', { modelScope: 'all' });

  // Switch to peak mode, pick holidays_only + clear windows -> applies all-day holiday rule cleanly.
  root.click('[data-model-pm]', { modelPm: 'peak' });
  root.change('[data-peak-provider]', { value: 'google/gemini-pro' });
  root.click('[data-peak-clear]');
  root.click('[data-peak-day-scope]', { peakDayScope: 'holidays_only' });
  root.click('[data-peak-apply]');
  // Draft preview updates live active-rule badge to the newly written unsaved rule!
  assert.match(root.innerHTML, /peak-holidays_only → google\/gemini-pro/);

  root.click('[data-policy-save]', { policySave: 'memory.reflect' });
  const post = requests.find(r => r.method === 'POST');
  assert.ok(post);
  const savedRules = JSON.parse(post.values.changes.replacement_rules);
  assert.equal(savedRules.length, 1);
  assert.equal(savedRules[0].time_window.day_scope, 'holidays_only');
  assert.equal(savedRules[0].time_window.holiday_country, 'CN');
  assert.equal(savedRules[0].time_window.workdays_only, false);
  post.resolve({ replayed: false, task: st.tasks[1] });
  await flush();
  page.unmount();
});

test('models-page.css gates popover z-index on tokens and honors prefers-reduced-motion', () => {
  assert.match(modelsCss, /\.model-fb-popover[\s\S]*?z-index:\s*var\(--z-popover,\s*60\)/);
  assert.match(modelsCss, /@media\s*\(\s*prefers-reduced-motion:\s*reduce\s*\)/);
  assert.match(modelsCss, /\.model-fb-popover[\s\S]*?animation:\s*none\s*!important/);
  assert.match(modelsCss, /\.model-fb-pop-opt\.is-active/);
});

test('real bubbling with detached target keeps popover open across open, ensure-open, toggle, reorder, and closes on real outside click', async () => {
  const { page, requests, makeRoot } = createHarness();
  const root = makeRoot();
  page.mount(root);
  requests[0].resolve(makeStatus());
  await flush();

  // Open via trigger (causes innerHTML rebuild -> original target detached -> bubbles to document.click)
  root.click('[data-fb-pop-open]', { fbPopOpen: 'global', scope: 'global', inPicker: true });
  assert.match(root.innerHTML, /data-fb-popover="global"/, 'popover must survive detached-target document click bubble');

  // Ensure-open mode ("+ 添加备选") keeps popover open instead of toggling closed
  root.click('[data-fb-pop-open]', { fbPopOpen: 'global', fbPopMode: 'ensure', scope: 'global', inPicker: true });
  assert.match(root.innerHTML, /data-fb-popover="global"/, '+ 添加备选 must be idempotent ensure-open');

  // Toggle option + reorder + clear inside popover must NOT trigger false outside close
  root.click('[data-fb-pop-toggle]', { fbPopToggle: 'deepseek/chat', scope: 'global', inPicker: true, inPopover: true });
  assert.match(root.innerHTML, /data-fb-popover="global"/);
  assert.match(root.innerHTML, /已选 2 \/ 8 个备用模型/);

  root.click('[data-fallback-chain-action]', { scope: 'global', fallbackChainAction: 'up', fallbackChainIndex: '1', inPicker: true, inPopover: true });
  assert.match(root.innerHTML, /data-fb-popover="global"/);

  // Genuine outside click closes popover
  root.clickOutside();
  assert.doesNotMatch(root.innerHTML, /data-fb-popover="global"/);
  page.unmount();
});

test('global popover keyboard Enter never injects embedding or rerank providers', async () => {
  const { page, requests, makeRoot } = createHarness();
  const root = makeRoot();
  const st = makeStatus();
  st.providers.unshift(
    { id: 'embed/bge-m3', model: 'bge-m3', capabilities: ['embedding'], max_output_tokens: 2048 },
    { id: 'rerank/bge-v2', model: 'bge-reranker', capabilities: ['rerank'], max_output_tokens: 2048 },
  );
  st.global_defaults.fallback_provider_id = '';
  st.global_defaults.fallback_provider_ids = [];
  st.global_defaults.effective_fallback_provider_id = '';
  st.global_defaults.effective_fallback_provider_ids = [];

  page.mount(root);
  requests[0].resolve(st);
  await flush();

  root.click('[data-fb-pop-open]', { fbPopOpen: 'global', scope: 'global', inPicker: true });
  assert.doesNotMatch(root.innerHTML, /data-fb-pop-toggle="embed\/bge-m3"/);
  assert.doesNotMatch(root.innerHTML, /data-fb-pop-toggle="rerank\/bge-v2"/);

  // IME composing Enter/Escape must be ignored
  assert.equal(root.keydown('Enter', { isComposing: true }), false);
  assert.equal(root.keydown('Escape', { keyCode: 229 }), false);
  assert.match(root.innerHTML, /data-fb-popover="global"/);

  // Real keyboard ArrowDown + Enter selects only text provider
  assert.equal(root.keydown('ArrowDown'), true);
  assert.equal(root.keydown('Enter'), true);
  root.keydown('Escape');

  root.click('[data-global-default-save]');
  const saveReq = requests.find(r => r.method === 'POST' && r.route === 'model/defaults');
  assert.ok(saveReq);
  assert.deepEqual(Array.from(saveReq.values.fallback_provider_ids), ['deepseek/chat']);
  saveReq.resolve({ saved: true, global_defaults: { ...st.global_defaults, fallback_provider_ids: ['deepseek/chat'] } });
  await flush();
  const refreshReq = requests.filter(r => r.method === 'GET' && r.route === 'model').at(-1);
  if (refreshReq && refreshReq !== requests[0]) refreshReq.resolve(st);
  await flush();
  page.unmount();
});

test('policy rule typing avoids re-render, coreReply normalizes mode, global collision scrubs fallback, selectTab clears drawer, and pricing currency posts once', async () => {
  const { page, requests, makeRoot } = createHarness();
  const root = makeRoot();
  const st = makeStatus();
  st.tasks[0] = makeTask('conversation.reply', { execution_path: 'astrbot_core' });
  page.mount(root);
  requests[0].resolve(st);
  await flush();

  // Changing global primary to current fallback scrubs fallback immediately and never posts duplicate
  root.change('[data-global-default-field]', { globalDefaultField: 'provider_id', value: 'anthropic/claude-4' });
  assert.match(root.innerHTML, /已从全局备用列表移除当前主模型/);
  root.click('[data-global-default-save]');
  const defPost = requests.find(r => r.method === 'POST' && r.route === 'model/defaults');
  assert.ok(defPost);
  assert.equal(defPost.values.provider_id, 'anthropic/claude-4');
  assert.deepEqual(Array.from(defPost.values.fallback_provider_ids), []);
  defPost.resolve({ saved: true, global_defaults: { ...st.global_defaults, provider_id: 'anthropic/claude-4', fallback_provider_ids: [] } });
  await flush();
  const reloadReq = requests.filter(r => r.method === 'GET' && r.route === 'model').at(-1);
  if (reloadReq && reloadReq !== requests[0]) reloadReq.resolve(st);
  await flush();

  // Provider drawer & fbPop cleared cleanly when switching tabs
  root.click('[data-provider-pill]', { providerPill: 'openai/gpt-5' });
  assert.match(root.innerHTML, /在任务路由中筛选此提供方/);
  page.selectTab('voice');
  assert.doesNotMatch(root.innerHTML, /在任务路由中筛选此提供方/);
  const voiceGet = requests.filter(r => r.method === 'GET' && r.route === 'model/voice').at(-1);
  if (voiceGet) voiceGet.resolve({ edit_token: 'a'.repeat(64), voice_enabled: true, timeout_seconds: 30, languages: [{ k: 'ja', n: '日语', bind: '' }], channels: [], providers: [] });
  await flush();
  page.selectTab('fn');

  // Switching from refuse mode to coreReply normalizes s.pm to kw
  root.click('[data-model-sub]', { modelSub: 'pol' });
  root.change('[data-model-pol-task]', { value: 'memory.reflect' });
  root.click('[data-model-pm]', { modelPm: 'refuse' });
  root.change('[data-model-pol-task]', { value: 'conversation.reply' });
  assert.match(root.innerHTML, /data-model-pm="kw"[^>]*aria-pressed="true"/);

  // Typing in rule start/end/zone/priority does NOT rebuild DOM, and pointerdown defers change render so save clicks on 1st try
  root.change('[data-model-pol-task]', { value: 'memory.reflect' });
  root.click('[data-rule-add]');
  root.change('[data-rule-window]', { ruleWindow: 'memory.reflect:0', checked: true });
  const rendersBeforeTyping = root.renderCount;
  root.input('[data-rule-start]', { ruleStart: 'memory.reflect:0', value: '08:30' });
  root.input('[data-rule-end]', { ruleEnd: 'memory.reflect:0', value: '17:30' });
  root.input('[data-rule-zone]', { ruleZone: 'memory.reflect:0', value: 'Asia/Tokyo' });
  root.input('[data-rule-priority]', { rulePriority: 'memory.reflect:0', valueAsNumber: 9 });
  assert.equal(root.renderCount, rendersBeforeTyping, 'typing in rule start/end/zone/priority must not trigger full render');

  root.pointerdown('[data-policy-save]', { policySave: 'memory.reflect', isButton: true });
  root.change('[data-rule-start]', { ruleStart: 'memory.reflect:0', value: '08:30' });
  assert.equal(root.renderCount, rendersBeforeTyping, 'blur change while pressing save button must defer render');
  root.click('[data-policy-save]', { policySave: 'memory.reflect', isButton: true });
  const cfgPost = requests.find(r => r.method === 'POST' && r.route === 'model/configure');
  assert.ok(cfgPost, 'deferred blur render must allow 1st-click policy save POST');
  cfgPost.resolve({ replayed: false, task: st.tasks[1] });
  await flush();

  // Pricing source currency fires ONLY on change (never double-POST on input+change)
  page.selectTab('pricing');
  const pricingGet = requests.filter(r => r.method === 'GET' && r.route === 'model/pricing').at(-1);
  assert.ok(pricingGet);
  pricingGet.resolve({
    revision: 'rev-1',
    use_builtin_presets: true,
    exchange_rate: { effective_usd_cny: 7.2, manual_usd_cny: '', synced_usd_cny: 7.2, source: 'auto' },
    price_sync: { auto_daily: true },
    pricing_rules: {},
    pricing_schedules: {},
    pricing_multipliers: {},
    sources: [{ source_id: 'newapi:relay-1', label: 'Relay 1', kind: 'newapi', enabled: true, currency: 'USD', currency_override: 'auto', status: 'ok' }],
    clusters: [],
    deleted_providers: [],
    unpriced_providers: [],
    builtin_presets: [],
  });
  await flush();
  root.input('[data-pricing-source-currency]', { pricingSourceCurrency: 'newapi:relay-1', value: 'CNY' });
  root.change('[data-pricing-source-currency]', { pricingSourceCurrency: 'newapi:relay-1', value: 'CNY' });
  const curPosts = requests.filter(r => r.method === 'POST' && r.route === 'model/pricing/sources/currency');
  assert.equal(curPosts.length, 1, 'pricing source currency select must issue exactly 1 POST for input+change');
  curPosts[0].resolve({
    revision: 'rev-2',
    use_builtin_presets: true,
    exchange_rate: { effective_usd_cny: 7.2, manual_usd_cny: '', synced_usd_cny: 7.2, source: 'auto' },
    price_sync: { auto_daily: true },
    pricing_rules: {},
    pricing_schedules: {},
    pricing_multipliers: {},
    sources: [{ source_id: 'newapi:relay-1', label: 'Relay 1', kind: 'newapi', enabled: true, currency: 'CNY', currency_override: 'CNY', status: 'ok' }],
    clusters: [],
    deleted_providers: [],
    unpriced_providers: [],
    builtin_presets: [],
  });
  await flush();

  page.unmount();
});

test('handleKeydown releases all keys to open dialog/non-dialog modals and external inputs, and Enter on Tab-focused option activates that item instead of stale activeIndex', async () => {
  const { page, requests, makeRoot, setExternalModals, setActiveElement } = createHarness();
  const root = makeRoot();
  page.mount(root);
  requests[0].resolve(makeStatus());
  await flush();

  // Open task inspector and global popover
  root.click('[data-model-open]', { modelOpen: 'memory.reflect' });
  root.click('[data-fb-pop-open]', { fbPopOpen: 'global', scope: 'global', inPicker: true });
  assert.match(root.innerHTML, /data-fb-popover="global"/);
  assert.match(root.innerHTML, /已选 1 个备用 · anthropic\/claude-4/);

  // 1) Open native <dialog open> (e.g. Ctrl+K #searchDialog): ArrowDown, ArrowUp, Enter, Escape must all pass through untouched
  setExternalModals([{ selectors: ['dialog[open]'], hidden: false, getAttribute: () => null }]);
  for (const key of ['ArrowDown', 'ArrowUp', 'Enter', 'Escape']) {
    assert.equal(root.keydown(key), false, `<dialog open> must not have ${key} hijacked`);
  }
  assert.match(root.innerHTML, /data-fb-popover="global"/, '<dialog open> Escape must not close underlying popover');
  assert.match(root.innerHTML, /已选 1 个备用 · anthropic\/claude-4/, '<dialog open> Enter must not mutate fallback chain');

  // 2) Visible non-<dialog> modal layer (.ctour-layer / #outputAlbumLightbox / [role="dialog"][aria-modal="true"])
  setExternalModals([{ selectors: ['[role="dialog"][aria-modal="true"]', '.ctour-layer', '#outputAlbumLightbox'], hidden: false, getAttribute: () => null }]);
  for (const key of ['ArrowDown', 'Enter', 'Escape']) {
    assert.equal(root.keydown(key), false, `non-dialog aria-modal overlay must not have ${key} hijacked`);
  }
  assert.match(root.innerHTML, /data-fb-popover="global"/);
  assert.match(root.innerHTML, /data-fncard="memory\.reflect"/);

  // Hidden modal must NOT block models-page keyboard navigation
  setExternalModals([{ selectors: ['#outputAlbumLightbox'], hidden: true, getAttribute: () => null }]);

  // 3) Focus in an external input outside root & popover must release all keys
  const externalInput = {
    _inRoot: false,
    tagName: 'INPUT',
    matches: () => false,
    closest: () => null,
  };
  setActiveElement(externalInput);
  for (const key of ['ArrowDown', 'Enter', 'Escape']) {
    assert.equal(root.keydown(key, { target: externalInput }), false, `external input must not have ${key} hijacked`);
  }
  assert.match(root.innerHTML, /已选 1 个备用 · anthropic\/claude-4/);

  // 4) Tab-focused [data-fb-pop-toggle] inside popover activates that specific option (NOT stale activeIndex=0)
  const focusedThirdOption = {
    _inRoot: true,
    isConnected: true,
    tagName: 'BUTTON',
    disabled: false,
    dataset: { fbPopToggle: 'google/gemini-pro' },
    matches: sel => sel.includes('[data-fb-pop-toggle]'),
    closest: sel => {
      if (sel.includes('[data-fb-pop-toggle]')) return focusedThirdOption;
      if (sel.includes('[data-fb-popover]')) return { dataset: { fbPopover: 'global' } };
      return null;
    },
    hasAttribute: () => false,
  };
  setActiveElement(focusedThirdOption);
  assert.equal(root.keydown('Enter', { target: focusedThirdOption }), true);
  assert.match(root.innerHTML, /已选 2 \/ 8 个备用模型/, 'Tab-focused option Enter must toggle google/gemini-pro without removing activeIndex=0');
  assert.match(root.innerHTML, /data-fb-pop-slot="0"[\s\S]*anthropic\/claude-4/);
  assert.match(root.innerHTML, /data-fb-pop-slot="1"[\s\S]*google\/gemini-pro/);

  // 5) Explicit action button ("清空全部") inside popover is exempted on Enter so native button click runs
  const clearAllBtn = {
    _inRoot: true,
    isConnected: true,
    tagName: 'BUTTON',
    dataset: { fallbackChainAction: 'clear', fallbackChainIndex: '-1' },
    matches: sel => sel.includes('[data-fallback-chain-action]'),
    closest: sel => {
      if (sel.includes('[data-fallback-chain-action]')) return clearAllBtn;
      if (sel.includes('[data-fb-popover]')) return { dataset: { fbPopover: 'global' } };
      return null;
    },
  };
  setActiveElement(clearAllBtn);
  assert.equal(root.keydown('Enter', { target: clearAllBtn }), false, 'Enter on explicit clear-all button must not be hijacked by activeIndex');
  assert.match(root.innerHTML, /已选 2 \/ 8 个备用模型/);

  setActiveElement(null);
  setExternalModals([]);
  page.unmount();
});

test('non-primary pointerdown never freezes deferChangeRender or fbPointerDownInside, window blur/contextmenu resets pending render, and unmount clears cached fbPop', async () => {
  const { page, requests, makeRoot, docHandlers, winHandlers } = createHarness();
  const root = makeRoot();
  page.mount(root);
  requests[0].resolve(makeStatus());
  await flush();

  // 1) Right-click (button=2) inside popover must NOT lock fbPointerDownInside (1st outside click closes immediately)
  root.click('[data-fb-pop-open]', { fbPopOpen: 'global', scope: 'global', inPicker: true });
  assert.match(root.innerHTML, /data-fb-popover="global"/);
  root.pointerdown('[data-fb-pop-toggle]', { fbPopToggle: 'deepseek/chat', scope: 'global', inPicker: true, inPopover: true }, { button: 2 });
  root.clickOutside();
  assert.doesNotMatch(root.innerHTML, /data-fb-popover="global"/, 'right-click inside popover must not block 1st outside click close');

  // 2) unmount() clears cached state.fbPop and removes window/document listeners; remounting never resurrects ghost popover
  root.click('[data-fb-pop-open]', { fbPopOpen: 'global', scope: 'global', inPicker: true });
  assert.match(root.innerHTML, /data-fb-popover="global"/);
  page.unmount();
  assert.equal(winHandlers.blur, undefined, 'unmount must remove window blur listener');
  assert.equal(winHandlers.pointerup, undefined, 'unmount must remove window pointerup listener');
  assert.equal(winHandlers.contextmenu, undefined, 'unmount must remove window contextmenu listener');
  assert.equal(docHandlers.contextmenu, undefined, 'unmount must remove document contextmenu listener');

  page.mount(root);
  assert.doesNotMatch(root.innerHTML, /data-fb-popover="global"/, 'remounting cached state must never resurrect ghost popover');
  const remountGet = requests.filter(r => r.method === 'GET' && r.route === 'model').at(-1);
  if (remountGet && remountGet !== requests[0]) remountGet.resolve(makeStatus());
  await flush();

  // 3) Right-click (button=2) and middle-click (button=1) on button must NOT lock deferChangeRender
  root.click('[data-model-sub]', { modelSub: 'pol' });
  root.change('[data-model-pol-task]', { value: 'memory.reflect' });
  root.click('[data-rule-add]');
  root.change('[data-rule-window]', { ruleWindow: 'memory.reflect:0', checked: true });

  root.pointerdown('[data-policy-save]', { policySave: 'memory.reflect', isButton: true }, { button: 2 });
  const beforeRightClickChange = root.renderCount;
  root.change('[data-rule-start]', { ruleStart: 'memory.reflect:0', value: '09:15' });
  assert.ok(root.renderCount > beforeRightClickChange, 'right-click pointerdown must NOT freeze subsequent change render');

  root.pointerdown('[data-policy-save]', { policySave: 'memory.reflect', isButton: true }, { button: 1 });
  const beforeMidClickChange = root.renderCount;
  root.change('[data-rule-end]', { ruleEnd: 'memory.reflect:0', value: '18:15' });
  assert.ok(root.renderCount > beforeMidClickChange, 'middle-click pointerdown must NOT freeze subsequent change render');

  // 4) Primary pointerdown followed by window blur or contextmenu flushes deferred change render instead of hanging
  root.pointerdown('[data-policy-save]', { policySave: 'memory.reflect', isButton: true }, { button: 0 });
  const beforeDeferred = root.renderCount;
  root.change('[data-rule-start]', { ruleStart: 'memory.reflect:0', value: '10:00' });
  assert.equal(root.renderCount, beforeDeferred, 'primary pointerdown defers blur change render');
  winHandlers.blur?.();
  assert.ok(root.renderCount > beforeDeferred, 'window blur must reset deferChangeRender and flush deferred render');

  root.pointerdown('[data-policy-save]', { policySave: 'memory.reflect', isButton: true }, { button: 0 });
  const beforeCtxDeferred = root.renderCount;
  root.change('[data-rule-end]', { ruleEnd: 'memory.reflect:0', value: '19:00' });
  assert.equal(root.renderCount, beforeCtxDeferred);
  docHandlers.contextmenu?.();
  assert.ok(root.renderCount > beforeCtxDeferred, 'contextmenu must reset deferChangeRender and flush deferred render');

  page.unmount();
});

test('providerLabel smart suffix deduplication avoids duplicate model tails while keeping distinct model names, and unchanged search blur-change skips rebuild', async () => {
  const { page, requests, makeRoot } = createHarness();
  const root = makeRoot();
  const st = makeStatus();
  st.providers.push(
    { id: 'sta1n/[ASP]gemini-4-hydrogen', model: '[ASP]gemini-4-hydrogen', source: 'sta1n', capabilities: ['text'], max_output_tokens: 65536 },
    { id: 'relay-vision', model: 'gpt-4o-video-relay', source: 'relay', capabilities: ['text', 'image'], max_output_tokens: 16384 },
    { id: 'openrouter:deepseek-r1', model: 'deepseek-r1', source: 'openrouter', capabilities: ['text'], max_output_tokens: 16384 },
    { id: 'local_qwen-3', model: 'qwen-3', source: 'local', capabilities: ['text'], max_output_tokens: 16384 },
  );
  st.global_defaults.fallback_provider_id = 'sta1n/[ASP]gemini-4-hydrogen\nrelay-vision\nopenrouter:deepseek-r1\nlocal_qwen-3';
  st.global_defaults.fallback_provider_ids = ['sta1n/[ASP]gemini-4-hydrogen', 'relay-vision', 'openrouter:deepseek-r1', 'local_qwen-3'];
  page.mount(root);
  requests[0].resolve(st);
  await flush();

  assert.match(root.innerHTML, />sta1n\/\[ASP\]gemini-4-hydrogen<\/span>/, 'slash-suffixed model must not duplicate model tail');
  assert.doesNotMatch(root.innerHTML, /sta1n\/\[ASP\]gemini-4-hydrogen · \[ASP\]gemini-4-hydrogen/);
  assert.match(root.innerHTML, />relay-vision · gpt-4o-video-relay<\/span>/, 'distinct model suffix must be preserved');
  assert.match(root.innerHTML, />openrouter:deepseek-r1<\/span>/, 'colon-suffixed model must not duplicate');
  assert.match(root.innerHTML, />local_qwen-3<\/span>/, 'underscore-suffixed model must not duplicate');

  // Unchanged search input change events (blur) must NOT trigger redundant DOM rebuild
  const rendersBefore = root.renderCount;
  root.change('[data-model-search]', { value: '' });
  assert.equal(root.renderCount, rendersBefore, 'unchanged [data-model-search] change must skip render');

  root.click('[data-fb-pop-open]', { fbPopOpen: 'global', scope: 'global', inPicker: true });
  assert.match(root.innerHTML, /placeholder="搜索提供方或模型名…"/);
  const rendersBeforePopSearch = root.renderCount;
  root.change('[data-fb-pop-search]', { value: '' });
  assert.equal(root.renderCount, rendersBeforePopSearch, 'unchanged [data-fb-pop-search] change must skip render');

  page.unmount();
});
