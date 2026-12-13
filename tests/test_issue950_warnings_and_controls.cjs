const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const PAGE_DIR = path.resolve(__dirname, '..', 'pages', '陪伴小屋');
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), 'utf8');

const flush = () => new Promise(resolve => setImmediate(resolve));
const settle = async (n = 10) => { for (let i = 0; i < n; i += 1) await flush(); };
const TOKEN = ch => ch.repeat(64);
const safeTimeout = (fn, ms, ...args) => { const t = setTimeout(fn, ms, ...args); t.unref?.(); return t; };

test('setup-guide renders data_warnings banner and jumps to profile/relationship pages', async () => {
  const listeners = {};
  const navigation = [];
  let html = '';
  const node = {
    addEventListener: (name, fn) => { listeners[name] = fn; },
    removeEventListener: name => { delete listeners[name]; },
    querySelector: () => null,
    get innerHTML() { return html; },
    set innerHTML(v) { html = v; },
  };
  const status = {
    ready: true,
    prepared: true,
    configured: true,
    steps: [
      { id: 'binding', title: '连接账号', status: 'done', summary: '已连接' },
      { id: 'knowledge', title: '角色资料', status: 'done', summary: '已配置' },
      { id: 'relationships', title: '关系档案', status: 'done', summary: '已配置' },
    ],
    data_warnings: [
      { code: 'role_profile_empty', step: 'knowledge', message: '角色资料尚未填写，建议补充基础设定。' },
      { code: 'relationship_profile_empty', step: 'relationships', message: '关系档案为空，尚未记录彼此称呼。' },
    ],
  };
  const product = {
    request: async (method, route) => (method === 'GET' && route === 'setup/status' ? status : {}),
    platformLabel: () => 'QQ · OneBot',
    targets: () => [],
    accounts: () => [],
    personas: () => [],
    refreshDirectory: async () => {},
    role: () => ({ reply_api: '/astrbot_plugin_private_companion/reply', model_api: '/astrbot_plugin_private_companion/model' }),
    scopeKey: () => 'inst:target:role',
    unwrap: r => r,
    relative: addr => addr.slice('/astrbot_plugin_private_companion/'.length),
  };
  const sandbox = {
    window: {
      CompanionProduct: product,
      CompanionConfigEditors: null,
      navigate: (...args) => navigation.push(args),
      CompanionConfirm: async () => true,
      CompanionWorkbench: null,
      AstrBotPluginPage: { apiPost: async () => ({}) },
      CompanionReplyPage: { mount() {}, unmount() {} },
      CompanionStatePage: { mount() {}, unmount() {} },
      CompanionModelsPage: { mount() {}, unmount() {}, isDirty: () => false, isBusy: () => false },
    },
    document: { querySelector: () => null },
    Promise, Set, Map, String, Number, Object, Array, RegExp, Error, Date, JSON, Math, setTimeout: safeTimeout, clearTimeout,
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  };
  vm.runInNewContext(readPage('migration-config-review.js'), sandbox);
  vm.runInNewContext(readPage('migration-config-table.js'), sandbox);
  vm.runInNewContext(readPage('legacy-migration-wizard.js'), sandbox);
  vm.runInNewContext(readPage('setup-guide.js'), sandbox);

  sandbox.window.CompanionSetup.mount(node, {});
  try {
    await settle();

    assert.match(html, /setup-data-warnings/);
    assert.match(html, /角色资料尚未填写/);
    assert.match(html, /关系档案为空/);
    assert.match(html, /data-setup-warning-jump="role_profile_empty"/);
    assert.match(html, /data-setup-warning-jump="relationship_profile_empty"/);

    listeners.click({
      target: {
        closest(sel) {
          if (sel === '[data-setup-warning-jump]') {
            return { dataset: { setupWarningJump: 'role_profile_empty', setupWarningStep: 'knowledge' } };
          }
          return null;
        },
      },
    });
    listeners.click({
      target: {
        closest(sel) {
          if (sel === '[data-setup-warning-jump]') {
            return { dataset: { setupWarningJump: 'relationship_profile_empty', setupWarningStep: 'relationships' } };
          }
          return null;
        },
      },
    });
    assert.deepEqual(navigation[0], ['manage', 'governance', 'profile']);
    assert.deepEqual(navigation[1], ['manage', 'governance', 'relationship']);
  } finally {
    sandbox.window.CompanionSetup.unmount?.();
  }
});

test('config-editor enables allowPartial on role_profile and relationship_profile and workbench handles partial save + field_errors', async () => {
  const requests = [];
  const store = new Map();
  const holders = {};
  const fieldElements = new Map();
  const makeFieldEl = name => ({
    name,
    value: '',
    dataset: { wbField: name },
    attrs: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    removeAttribute(k) { delete this.attrs[k]; },
    focus() { this.focused = true; },
    scrollIntoView() {},
    closest: () => null,
  });
  for (const k of ['display_name', 'personality']) fieldElements.set(k, makeFieldEl(k));

  const root = {
    isConnected: true,
    dataset: {},
    textContent: '',
    classList: { add() {}, remove() {}, toggle() {} },
    appendChild(child) {
      holders[child.dataset.configHost] = child;
    },
    querySelector(sel) {
      const m = /^\[data-config-host="(.+)"\]$/.exec(sel);
      return m ? holders[m[1]] || null : null;
    },
  };

  const sandbox = {
    window: {
      addEventListener() {},
      removeEventListener() {},
      dispatchEvent() {},
      Event: class { constructor(type) { this.type = type; } },
      CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
      AstrBotPluginPage: {
        apiGet: (route, params) => new Promise((resolve, reject) => {
          requests.push({ method: 'GET', route, params, resolve, reject });
        }),
        apiPost: (route, body) => new Promise((resolve, reject) => {
          requests.push({ method: 'POST', route, body, resolve, reject });
        }),
      },
      CompanionProduct: {
        hosted: () => true,
        role: () => ({ role_id: 'role-a', config_api: '/astrbot_plugin_private_companion/config' }),
        roleTarget: () => ({ bot_id: 'bot-a', scope_kind: 'private' }),
        selection: () => ({ target_id: 'target-1' }),
        identity: () => ({ installation_id: 'inst-1', operator_id: 'op-1' }),
        scopeKey: () => 'inst-1:target-1:role-1',
        request: (method, route, body) => new Promise((resolve, reject) => {
          requests.push({ method, route, body, resolve, reject });
        }),
      },
    },
    document: {
      hidden: false,
      dispatchEvent() {},
      querySelector: () => null,
      querySelectorAll: () => [],
      createElement: () => ({
        isConnected: true,
        dataset: {},
        className: '',
        _html: '',
        get innerHTML() { return this._html; },
        set innerHTML(v) { this._html = String(v ?? ''); },
        setAttribute() {},
        appendChild() {},
        addEventListener() {},
        removeEventListener() {},
        querySelector(sel) {
          const m = sel.match(/\[data-wb-field="([^"]+)"\]/);
          return m ? fieldElements.get(m[1]) || null : null;
        },
        querySelectorAll(sel) {
          return sel === '[data-wb-field]' ? [...fieldElements.values()] : [];
        },
      }),
    },
    sessionStorage: {
      getItem: k => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, v),
      removeItem: k => store.delete(k),
    },
    crypto: { randomUUID: () => 'op-partial-1' },
    Event: class { constructor(type) { this.type = type; } },
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
    setTimeout: safeTimeout, clearTimeout,
  };
  sandbox.globalThis = sandbox.window;

  vm.runInNewContext(readPage('workbench-page.js'), sandbox);
  vm.runInNewContext(readPage('config-editor.js'), sandbox);

  assert.equal(sandbox.window.CompanionConfigEditors.spec.role_profile.allowPartial, true);
  assert.equal(sandbox.window.CompanionConfigEditors.spec.relationship_profile.allowPartial, true);

  const editor = sandbox.window.CompanionConfigEditors.create(['role_profile'], () => root, {}, '');
  try {
    editor.paint();
    const readPromise = editor.read();
    await settle();

    const statusPayload = {
      sections: {
        role_profile: {
          section: 'role_profile',
          group_id: 'role.profile',
          configuration_token: 'configuration',
          scope: 'role',
          apply_mode: 'immediate',
          layers: ['role'],
          revision: 1,
          edit_token: TOKEN('a'),
          settings: { display_name: '旧名字', personality: '温和' },
          provenance: {
            display_name: { layer: 'role', explicit: true, revision: 1 },
            personality: { layer: 'role', explicit: true, revision: 1 },
          },
          fields: {
            display_name: { kind: 'text', default: '', max_length: 20, apply_mode: 'immediate', editable_layers: ['role'] },
            personality: { kind: 'text', default: '', max_length: 10, apply_mode: 'immediate', editable_layers: ['role'] },
          },
        },
      },
    };
    requests[0].resolve(statusPayload);
    await readPromise;
    await settle();

    const inst = editor.state.instances[0];
    assert.ok(inst.state.draft, 'workbench draft should be hydrated after read');
    // Mixed batch: display_name is valid, personality exceeds max_length (10)
    inst.state.draft.display_name = '林晚';
    inst.state.draft.personality = '超过十个字的性格描述文本啦啦啦';

    const savePromise = inst.save();
    await settle();
    const postReq = requests.find(r => r.method === 'POST');
    assert.ok(postReq, 'partial-capable workbench should dispatch mixed-batch save');
    assert.equal(postReq.body.allow_partial, true);
    assert.deepEqual(JSON.parse(JSON.stringify(postReq.body.changes)), {
      display_name: '林晚',
      personality: '超过十个字的性格描述文本啦啦啦',
    });

    postReq.resolve({
      result: {
        operation_id: 'op-partial-1',
        replayed: false,
        partial: true,
        saved_fields: ['display_name'],
        skipped_fields: ['personality'],
        field_errors: [{ field: 'personality', code: 'max_length_exceeded', limit: 10, actual: 15 }],
        edit_token: TOKEN('b'),
      },
    });
    await savePromise;
    await settle();

    const paintedHtml = holders.role_profile.innerHTML;
    assert.equal(inst.state.base.display_name, '林晚');
    assert.equal(inst.state.base.personality, '温和');
    assert.equal(inst.state.draft.personality, '超过十个字的性格描述文本啦啦啦');
    assert.equal(inst.state.status.edit_token, TOKEN('b'));
    assert.equal(inst.state.partial, true);
    assert.match(paintedHtml, /wb-notice is-partial/);
    assert.match(paintedHtml, /已保存 1 项/);
    assert.match(paintedHtml, /is-invalid/);
    assert.match(paintedHtml, /超过了 10 字上限（当前 15 字）/);
  } finally {
    editor.unmount();
  }
});

test('models-page renders consolidated effective replacement-rule overview and one-click pause/resume', async () => {
  const requests = [];
  const store = new Map();
  let html = '';
  const listeners = {};
  const root = {
    isConnected: true,
    addEventListener: (t, fn) => { listeners[t] = fn; },
    removeEventListener: t => { delete listeners[t]; },
    querySelector: () => null,
    querySelectorAll: () => [],
    get innerHTML() { return html; },
    set innerHTML(v) { html = v; },
  };
  const doc = {
    addEventListener() {}, removeEventListener() {},
    querySelector: () => null, querySelectorAll: () => [],
    documentElement: { dataset: {} },
    body: { classList: { contains: () => false } },
  };
  const win = {
    document: doc,
    location: { origin: 'http://localhost:6185' },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    sessionStorage: {
      getItem: k => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, v),
      removeItem: k => store.delete(k),
    },
    addEventListener() {}, removeEventListener() {},
    CompanionProduct: {
      hosted: () => true,
      identity: () => ({ installation_id: 'inst-1', operator_id: 'admin' }),
      role: () => ({ role_id: 'role-1', model_api: '/astrbot_plugin_private_companion/model' }),
      roleTarget: () => ({ scope_kind: 'private', roles: [{ role_id: 'role-1', model_api: '/astrbot_plugin_private_companion/model' }] }),
      selection: () => ({ target_id: 'target-1' }),
      bridgeNow: () => win.AstrBotPluginPage,
      bridgeFor: () => ({ then: cb => cb(win.AstrBotPluginPage) }),
    },
    AstrBotPluginPage: {
      apiGet: (route, params) => new Promise((resolve, reject) => {
        requests.push({ method: 'GET', route, params, resolve, reject });
      }),
      apiPost: (route, values) => new Promise((resolve, reject) => {
        requests.push({ method: 'POST', route, values, resolve, reject });
      }),
    },
    crypto: { randomUUID: () => 'op-model-' + requests.length },
  };
  vm.runInNewContext(readPage('workbench-page.js'), { window: win, document: doc, setTimeout: safeTimeout, clearTimeout });
  vm.runInNewContext(readPage('pricing-workbench.js'), { window: win, document: doc, console, setTimeout: safeTimeout, clearTimeout, Intl, Date, URLSearchParams });
  vm.runInNewContext(readPage('models-page.js'), {
    window: win, document: doc, console, AbortController, setTimeout: safeTimeout, clearTimeout, Intl, Date, URLSearchParams, crypto: win.crypto,
  });

  const makeField = (value, source = 'default') => ({
    value, inherited_value: value, source, inherited_source: 'default', explicit: source !== 'default',
  });
  const makeTask = (kind, rules, activeRule = null) => ({
    kind,
    lane: kind === 'conversation.reply' ? 'foreground' : 'background',
    capabilities: ['text'],
    default_prompt: '',
    prompt_version: 'v1',
    prompt_layers: [],
    prompt_sections: [],
    configuration_layer: 'role',
    edit_token: TOKEN('c'),
    application_state: 'applied',
    apply_mode: 'next_task',
    revision: 1,
    active_rule: activeRule,
    fields: {
      provider: makeField('p1'),
      fallback: makeField(''),
      timeout_seconds: makeField(60),
      max_output_tokens: makeField(2048),
      prompt: makeField(''),
      replacement_rules: { value: JSON.stringify(rules), inherited_value: '[]', source: 'role', inherited_source: 'default', explicit: true },
      replacement_scope: makeField('all'),
      fallback_on_refusal: makeField(false),
      refusal_terms: makeField(''),
    },
  });

  const initialRules = [{ id: 'workday-cheap', enabled: true, provider_id: 'p2', time_window: { start: '09:00', end: '18:00', timezone: 'Asia/Shanghai', weekdays: [0, 1, 2, 3, 4, 5, 6] } }];
  win.CompanionModelsPage.mount(root, { layer: 'role' });
  try {
    await settle();
    requests[0].resolve({
      layer: 'role',
      providers: [
        { id: 'p1', model: 'gpt-main', capabilities: ['text'], max_output_tokens: 8192 },
        { id: 'p2', model: 'gpt-mini', capabilities: ['text'], max_output_tokens: 8192 },
      ],
      tasks: [
        makeTask('conversation.reply', initialRules, { rule_id: 'workday-cheap', provider_id: 'p2', model: '', day_scope: 'all', reason: 'time' }),
      ],
    });
    await settle();

    assert.match(html, /model-routing-overview is-active/);
    assert.match(html, /替换规则生效中/);
    assert.match(html, /workday-cheap/);
    assert.match(html, /data-model-rules-pause-all/);

    // Click one-click pause all replacement rules
    listeners.click({ target: { closest: sel => (sel === '[data-model-rules-pause-all]' ? {} : null) } });
    await settle();
    const pauseReq = requests.find(r => r.method === 'POST');
    assert.ok(pauseReq, 'clicking pause-all should persist paused rules');
    const sentRules = JSON.parse(pauseReq.values.changes.replacement_rules);
    assert.equal(sentRules[0].enabled, false);
    pauseReq.resolve({
      replayed: false,
      task: makeTask('conversation.reply', sentRules, null),
    });
    await settle();

    assert.match(html, /model-routing-overview is-paused/);
    assert.match(html, /替换规则已暂停/);
    assert.match(html, /data-model-rules-resume-all/);

    // Click one-click resume replacement rules
    listeners.click({ target: { closest: sel => (sel === '[data-model-rules-resume-all]' ? {} : null) } });
    await settle();
    const resumeReq = requests.filter(r => r.method === 'POST')[1];
    assert.ok(resumeReq, 'clicking resume-all should persist restored rules');
    const restoredRules = JSON.parse(resumeReq.values.changes.replacement_rules);
    assert.equal(restoredRules[0].enabled, true);
    resumeReq.resolve({
      replayed: false,
      task: makeTask('conversation.reply', restoredRules, { rule_id: 'workday-cheap', provider_id: 'p2', model: '', day_scope: 'all', reason: 'time' }),
    });
    await settle();
  } finally {
    win.CompanionModelsPage.unmount();
  }
});

test('decision-page renders group autonomous participation master switch and toggles role + window instances cleanly', async () => {
  const savedCalls = [];
  const makeInstance = (label, settings, fieldNames) => {
    const inst = {
      group: 'group_participation',
      state: {
        status: { settings: { ...settings } },
        draft: { ...settings },
        base: { ...settings },
        loading: false, denied: false, bad: false, pending: null, notice: '',
        container: {
          writeLayer: label,
          fields: Object.fromEntries(fieldNames.map(k => [k, { kind: 'boolean', writeLayer: label, editable: [label] }])),
        },
      },
      stageFields(changes) {
        Object.assign(inst.state.draft, changes);
        return true;
      },
      async save() {
        savedCalls.push({ label, snapshot: { ...inst.state.draft } });
        Object.assign(inst.state.base, inst.state.draft);
        return true;
      },
    };
    return inst;
  };
  const roleInst = makeInstance('role', {
    enable_group_topic_threads: true,
    enable_group_social_context: true,
    enable_group_repeat_follow: false,
  }, ['enable_group_topic_threads', 'enable_group_social_context', 'enable_group_repeat_follow']);
  const winInst = makeInstance('window', {
    enable_group_interjection: true,
  }, ['enable_group_interjection']);

  const panels = new Map(['overview', 'response', 'tempo', 'safety', 'guard', 'group']
    .map(v => [v, { dataset: { decisionPanel: v }, innerHTML: '', hidden: false }]));
  const listeners = new Map();
  const root = {
    innerHTML: '',
    dataset: {},
    querySelector(sel) {
      if (sel === '#groupParticipationConfigWorkspace') return { companionConfigEditor: { state: { instances: [roleInst] } } };
      if (sel === '#groupInterjectionConfigWorkspace') return { companionConfigEditor: { state: { instances: [winInst] } } };
      const m = sel.match(/^\[data-decision-panel="([^"]+)"\]$/);
      return m ? panels.get(m[1]) || null : null;
    },
    querySelectorAll: sel => (sel === '[data-decision-panel]' ? [...panels.values()] : []),
    addEventListener(type, fn) { listeners.set(type, [...(listeners.get(type) || []), fn]); },
    removeEventListener(type, fn) { listeners.set(type, (listeners.get(type) || []).filter(x => x !== fn)); },
  };
  const win = { lucide: { createIcons() {} } };
  vm.runInNewContext(readPage('decision-page.js'), { window: win });

  win.CompanionDecisionPage.mount(root, { scopeKind: 'group', groupSettingsMarkup: '' });
  win.CompanionDecisionPage.setView('group');

  const groupPanel = panels.get('group');
  assert.match(groupPanel.innerHTML, /decision-group-master is-on/);
  assert.match(groupPanel.innerHTML, /自主参与已开启 · 3 \/ 4 项/);
  assert.match(groupPanel.innerHTML, /群友 @ 或直接点名时仍正常回复/);

  // Click master switch to pause autonomous participation
  for (const fn of listeners.get('click') || []) {
    fn({ target: { closest: sel => (sel === '[data-decision-group-master]' ? {} : null) } });
  }
  await settle();

  assert.equal(roleInst.state.base.enable_group_topic_threads, false);
  assert.equal(roleInst.state.base.enable_group_social_context, false);
  assert.equal(roleInst.state.base.enable_group_repeat_follow, false);
  assert.equal(winInst.state.base.enable_group_interjection, false);
  assert.match(groupPanel.innerHTML, /decision-group-master is-paused/);
  assert.match(groupPanel.innerHTML, /自主参与已暂停 · 仅回应 @ 与点名/);

  // Click master switch again: restores ONLY the previously enabled switches (repeat_follow stays false!)
  for (const fn of listeners.get('click') || []) {
    fn({ target: { closest: sel => (sel === '[data-decision-group-master]' ? {} : null) } });
  }
  await settle();

  assert.equal(roleInst.state.base.enable_group_topic_threads, true);
  assert.equal(roleInst.state.base.enable_group_social_context, true);
  assert.equal(roleInst.state.base.enable_group_repeat_follow, false);
  assert.equal(winInst.state.base.enable_group_interjection, true);
  assert.match(groupPanel.innerHTML, /decision-group-master is-on/);
});

test('shell and appearance-page support simplePrivateShowGroup default-false opt-in keeping group controls accessible', () => {
  const shellWin = {};
  vm.runInNewContext(readPage('shell.js'), { window: shellWin, console });
  const shell = shellWin.CompanionShell;

  // Default (simplePrivate=true, simplePrivateShowGroup=false): decision is hidden
  const hiddenIds = shell.railGroups({ simplePrivate: true }).flatMap(([, items]) => items.map(i => i.id));
  assert.equal(hiddenIds.includes('decision'), false);
  assert.equal(hiddenIds.includes('phone'), false);

  // Opt-in (simplePrivate=true, simplePrivateShowGroup=true): decision returns while phone/mobile stay hidden
  const keptIds = shell.railGroups({ simplePrivate: true, simplePrivateShowGroup: true }).flatMap(([, items]) => items.map(i => i.id));
  assert.equal(keptIds.includes('decision'), true);
  assert.equal(keptIds.includes('phone'), false);
  assert.equal(keptIds.includes('mobile'), false);

  // Appearance page renders and toggles [data-ap-simple-private-group]
  let simplePrivate = true;
  let showGroup = false;
  let html = '';
  const listeners = {};
  const node = {
    addEventListener: (t, fn) => { listeners[t] = fn; },
    removeEventListener: t => { delete listeners[t]; },
    querySelector: () => null,
    querySelectorAll: () => [],
    get innerHTML() { return html; },
    set innerHTML(v) { html = v; },
  };
  const appWin = {
    CompanionTheme: { THEMES: [{ id: 'courtyard', label: '庭院', mode: 'light', note: '' }] },
    CompanionProduct: {
      appearance: () => ({ theme: 'courtyard', density: 'standard', radius: 'standard', typeScale: 'm', motion: 'full' }),
      followLight: () => false,
      viewMode: () => (simplePrivate ? 'simple_private' : 'full'),
      setViewMode: m => { simplePrivate = m === 'simple_private'; return m; },
      simplePrivateShowGroup: () => showGroup,
      setSimplePrivateShowGroup: v => { showGroup = Boolean(v); return showGroup; },
    },
    addEventListener() {},
    removeEventListener() {},
    matchMedia: () => ({ matches: false }),
  };
  vm.runInNewContext(readPage('appearance-page.js'), { window: appWin, document: { getElementById: () => null }, setTimeout: safeTimeout, clearTimeout });
  appWin.CompanionAppearancePage.mount(node);
  assert.match(html, /data-ap-simple-private-group/);
  assert.match(html, /精简视图保留群聊总开关/);

  listeners.click({ target: { closest: sel => (sel === '[data-ap-simple-private-group]' ? { dataset: {} } : null) } });
  assert.equal(showGroup, true);
});
