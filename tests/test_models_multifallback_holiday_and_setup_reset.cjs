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
const modelsCss = fs.readFileSync(
  path.join(__dirname, '..', 'pages', '陪伴小屋', 'models-page.css'),
  'utf8',
);

const flush = () => new Promise(resolve => setImmediate(resolve));

function createHarness() {
  const requests = [];
  const docHandlers = {};
  const store = new Map();
  const document = {
    addEventListener(type, fn) { docHandlers[type] = fn; },
    removeEventListener(type) { delete docHandlers[type]; },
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
    addEventListener() {},
    removeEventListener() {},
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
    const node = {
      isConnected: true,
      innerHTML: '',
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
      contains() { return true; },
      fire(type, selector, dataset = {}) {
        const target = {
          dataset,
          value: dataset.value,
          checked: dataset.checked,
          valueAsNumber: dataset.valueAsNumber,
          matches: candidate => candidate === selector,
          closest: candidate => {
            if (candidate === selector) return target;
            if (candidate === '[data-fallback-chain]' && dataset.scope) {
              return { dataset: { fallbackChain: dataset.scope } };
            }
            if (candidate === '[data-fb-picker]' && dataset.inPicker) {
              return { dataset: { fbPicker: dataset.scope || 'global' } };
            }
            return null;
          },
        };
        handlers[type]({ type, target });
      },
      click(selector, dataset) { this.fire('click', selector, dataset); },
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

  return { page: window.CompanionModelsPage, requests, makeRoot };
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
