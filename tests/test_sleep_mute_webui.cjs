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
const searchSrc = readPage('search-engine.js');
const appSrc = readPage('app.js');
const workbenchCss = readPage('workbench.css');

const PREFIX = '/astrbot_plugin_private_companion/';
const TOKEN = ch => ch.repeat(64);
const flush = () => new Promise(resolve => setImmediate(resolve));
const drains = async (times = 6) => { for (let i = 0; i < times; i += 1) await flush(); };

function makeStatus(kind, settings, fieldsSpec, overrides = {}) {
  const layers = overrides.layers || ['installation', 'role', 'window'];
  const scope = overrides.scope || 'window';
  const fields = Object.fromEntries(Object.entries(fieldsSpec).map(([name, [type, low, high]]) => {
    const entry = {
      kind: type,
      default: settings[name],
      apply_mode: 'immediate',
      editable_layers: overrides.editable?.[name] || layers,
    };
    if (overrides.writeLayer?.[name]) entry.write_layer = overrides.writeLayer[name];
    if (low !== undefined) Object.assign(entry, {minimum: low, maximum: high});
    return [name, entry];
  }));
  return {
    settings,
    edit_token: TOKEN('a'),
    revision: 1,
    configuration_token: 'configuration',
    group_id: overrides.groupId || kind,
    scope,
    apply_mode: 'immediate',
    layers,
    provenance: Object.fromEntries(Object.keys(settings).map(name => [
      name,
      {layer: scope, explicit: false, revision: 1},
    ])),
    fields,
    section: kind,
  };
}

function createWorkbenchSandbox(options = {}) {
  const requests = [];
  const holders = {};
  const painted = {};
  const listeners = new Map();
  const focusCalls = [];
  const scrollCalls = [];

  function makeHolder(kind) {
    const cls = new Set();
    const holder = {
      isConnected: true,
      dataset: {configHost: kind},
      _html: '',
      _listeners: new Map(),
      classList: {
        add(c) { cls.add(c); },
        remove(c) { cls.delete(c); },
        contains(c) { return cls.has(c); },
        toggle(c, on) { if (on === undefined ? !cls.has(c) : on) cls.add(c); else cls.delete(c); },
      },
      addEventListener(type, fn) {
        if (!this._listeners.has(type)) this._listeners.set(type, new Set());
        this._listeners.get(type).add(fn);
      },
      removeEventListener(type, fn) { this._listeners.get(type)?.delete(fn); },
      dispatchClick(target) {
        const event = {target, preventDefault() {}, stopPropagation() {}};
        for (const fn of this._listeners.get('click') || []) fn(event);
      },
      dispatchChange(target) {
        const event = {target, type: 'change', preventDefault() {}, stopPropagation() {}};
        for (const fn of this._listeners.get('change') || []) fn(event);
      },
      querySelector(sel) {
        if (sel === '[data-wb-field-note="sleep_mute_group_enabled"]') {
          return {
            _slot: true,
            get innerHTML() { return holder._noteHtml || ''; },
            set innerHTML(v) {
              holder._noteHtml = v;
              holder._html = holder._html.replace(
                /(<div class="wb-field-note" data-wb-field-note="sleep_mute_group_enabled">)[\s\S]*?(<\/div>)/,
                `$1${v}$2`
              );
              painted[kind] = holder._html;
            },
            querySelectorAll: () => [],
          };
        }
        if (sel === '[data-wb-card="group_participation"]' && kind === 'group_participation') {
          return holder._cardProxy;
        }
        if (sel === '[data-wb-field="sleep_mute_group_enabled"]' && kind === 'group_participation') {
          return {
            focus(opts) { focusCalls.push({field: 'sleep_mute_group_enabled', opts}); },
          };
        }
        return null;
      },
      querySelectorAll: () => [],
      closest: () => null,
    };
    const cardCls = new Set();
    holder._cardProxy = {
      classList: {
        add(c) { cardCls.add(c); },
        remove(c) { cardCls.delete(c); },
        contains(c) { return cardCls.has(c); },
      },
      offsetWidth: 320,
      scrollIntoView(opts) { scrollCalls.push({kind, opts}); },
      querySelector(sel) {
        if (sel === '[data-wb-field="sleep_mute_group_enabled"]') {
          return {
            focus(opts) { focusCalls.push({field: 'sleep_mute_group_enabled', opts}); },
          };
        }
        return null;
      },
    };
    Object.defineProperty(holder, 'innerHTML', {
      get: () => holder._html,
      set: value => {
        holder._html = value;
        painted[kind] = value;
      },
    });
    return holder;
  }

  const root = {
    isConnected: true,
    dataset: {},
    textContent: '',
    classList: {add() {}, remove() {}},
    appendChild(node) { holders[node.dataset.configHost] = node; },
    querySelector(sel) {
      let match = /^\[data-config-host="([^"]+)"\]$/.exec(sel);
      if (match) return holders[match[1]] || null;
      if (sel === '[data-config-host="group_participation"] [data-wb-card="group_participation"]') {
        return holders.group_participation?._cardProxy || null;
      }
      return null;
    },
    querySelectorAll: () => [],
  };

  const document = {
    createElement(tag) {
      if (tag === 'div') {
        const stub = {dataset: {}};
        return new Proxy(stub, {
          set(target, prop, value) {
            if (prop === 'dataset') { target.dataset = value; return true; }
            target[prop] = value;
            return true;
          },
        });
      }
      return {className: '', setAttribute() {}, innerHTML: ''};
    },
    querySelector(sel) { return root.querySelector(sel); },
    querySelectorAll: () => [],
  };

  const realAppend = root.appendChild;
  root.appendChild = node => {
    const holder = makeHolder(node.dataset.configHost);
    realAppend(holder);
  };

  const windowObj = {
    document,
    matchMedia: () => ({matches: Boolean(options.reducedMotion)}),
    addEventListener(name, fn) {
      if (!listeners.has(name)) listeners.set(name, new Set());
      listeners.get(name).add(fn);
    },
    removeEventListener(name, fn) { listeners.get(name)?.delete(fn); },
    dispatchEvent(ev) { for (const fn of listeners.get(ev.type) || []) fn(ev); },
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
        role_id: 'role-a',
        reply_api: options.replyApi || `${PREFIX}targets/t-priv/roles/role-a/reply`,
        config_api: options.configApi || `${PREFIX}targets/t-priv/roles/role-a/config`,
      }),
      roleTarget: () => ({bot_id: 'bot-a', scope_kind: options.roleScope || 'private'}),
      selection: () => options.selection || {target_id: 't-priv', role_id: 'role-a'},
      identity: () => ({installation_id: 'inst', operator_id: 'admin'}),
      scopeKey: () => 'scope-a',
    },
  };

  const store = new Map();
  const ctx = vm.createContext({
    window: windowObj,
    document,
    globalThis: windowObj,
    sessionStorage: {
      getItem: k => store.get(k) || null,
      setItem: (k, v) => store.set(k, v),
      removeItem: k => store.delete(k),
    },
    crypto: {randomUUID: () => 'op-uuid-1'},
    Event: class { constructor(type) { this.type = type; } },
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
    setTimeout,
    clearTimeout,
    console,
    JSON,
    Object,
    Array,
    Map,
    Set,
    Number,
    String,
    Boolean,
    Promise,
    Date,
    Intl,
    Math,
    RegExp,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(workbenchSrc, ctx, {filename: 'workbench-page.js'});
  vm.runInContext(adapterSrc, ctx, {filename: 'config-editor.js'});

  return {window: windowObj, root, holders, painted, requests, focusCalls, scrollCalls};
}

const plain = v => JSON.parse(JSON.stringify(v));

test('spec defines group sleep mute fields, progressive visibility, anti-confusion copy, and dependency metadata', () => {
  const {window: win} = createWorkbenchSandbox();
  const {spec, dependencyOf} = win.CompanionConfigEditors;

  const gp = spec.group_participation;
  assert.equal(gp.labels.sleep_mute_group_enabled, '进入睡眠时自动静默群聊');
  assert.equal(gp.labels.sleep_mute_group_allow_wake, '睡眠静默期间允许破冰');
  assert.deepEqual(plain(gp.choices.sleep_mute_group_allow_wake), {
    none: '完全屏蔽（连 @ 也不回）',
    mention: '仅允许 @ 我 破冰',
    urgent_mention: '仅允许 @ 我 且紧急唤醒',
  });
  assert.deepEqual(plain(gp.visibility.sleep_mute_group_allow_wake), {sleep_mute_group_enabled: true});
  const sleepMuteSec = gp.sections.find(s => s.id === 'sleep_mute');
  assert.ok(sleepMuteSec, 'group_participation must declare sleep_mute section');
  assert.equal(sleepMuteSec.title, '群聊睡眠静默');
  assert.deepEqual(plain(sleepMuteSec.fields), ['sleep_mute_group_enabled', 'sleep_mute_group_allow_wake']);

  const lifeRestSec = spec.life.sections.find(s => s.id === 'rest');
  assert.equal(lifeRestSec.title, '私聊休息时段回复判定（仅作用于私聊）');

  assert.match(spec.busy_gate.note, /仅作用于私聊与主动联系，不会屏蔽群聊/);
  assert.match(spec.busy_gate.note, /休息时的回复与补看 → 群聊睡眠静默/);

  const dep = dependencyOf('sleep_mute_group_allow_wake');
  assert.ok(dep);
  assert.equal(dep.conditions[0].field, 'sleep_mute_group_enabled');
  assert.equal(dep.conditions[0].expected, true);
});

test('progressive disclosure, scope capsule, and live auto-sleep linkage banner work end-to-end', async () => {
  const env = createWorkbenchSandbox();
  const {CompanionConfigEditors} = env.window;
  let autoSleep = false;
  let mount = null;

  mount = CompanionConfigEditors.create(
    ['busy_gate', 'group_participation', 'life'],
    () => env.root,
    {
      busy_gate: {
        sectionIds: ['reply', 'contact'],
        title: '忙碌时的回复与主动联系',
        note: CompanionConfigEditors.spec.busy_gate.note,
      },
      group_participation: {
        sectionIds: ['sleep_mute'],
        title: '群聊睡眠静默',
        scopeBadge: '仅作用于群聊 · 层级 安装 · 角色 · 窗口',
        navigationLimit: 0,
        fieldNotes: {
          sleep_mute_group_enabled: value => CompanionConfigEditors.sleepMuteBannerMarkup(value, autoSleep),
        },
      },
      life: {
        sectionIds: ['rest', 'backlog'],
        title: '休息时的回复与补看',
        onStatus: status => {
          autoSleep = Boolean(status?.settings?.sleep_enabled);
          mount?.refreshFieldNotes?.('group_participation');
        },
      },
    }
  );
  assert.ok(mount);
  mount.paint();
  mount.read();
  await drains();

  // Resolve the 3 GET requests (busy_gate, group_participation, life)
  for (const req of env.requests) {
    if (req.query?.sections === 'busy_gate') {
      req.resolve({
        status: 'ok',
        data: {
          sections: {
            busy_gate: makeStatus(
              'busy_gate',
              {
                busy_reply_gate_enabled: false,
                busy_reply_min_delay_seconds: 15,
                busy_reply_max_delay_seconds: 60,
                busy_reply_proactive_resume_buffer_minutes: 10,
                busy_activity_keywords: '',
                busy_exclude_keywords: '',
                busy_urgent_keywords: '',
              },
              {
                busy_reply_gate_enabled: ['boolean'],
                busy_reply_min_delay_seconds: ['integer', 0, 900],
                busy_reply_max_delay_seconds: ['integer', 0, 900],
                busy_reply_proactive_resume_buffer_minutes: ['integer', 0, 240],
                busy_activity_keywords: ['text'],
                busy_exclude_keywords: ['text'],
                busy_urgent_keywords: ['text'],
              },
              {layers: ['installation', 'role'], scope: 'role'}
            ),
          },
        },
      });
    } else if (req.query?.sections === 'group_participation') {
      req.resolve({
        status: 'ok',
        data: {
          sections: {
            group_participation: makeStatus(
              'group_participation',
              {sleep_mute_group_enabled: false, sleep_mute_group_allow_wake: 'none'},
              {sleep_mute_group_enabled: ['boolean'], sleep_mute_group_allow_wake: ['text']},
              {layers: ['installation', 'role', 'window'], scope: 'role'}
            ),
          },
        },
      });
    } else if (req.query?.sections === 'life') {
      req.resolve({
        status: 'ok',
        data: {
          sections: {
            life: makeStatus(
              'life',
              {
                sleep_enabled: false,
                enable_rest_reply_simulation: false,
                rest_reply_mode: 'probability',
                rest_reply_probability: 18,
                rest_reply_llm_threshold: 65,
                rest_reply_active_windows: '23:00-08:30',
                rest_reply_awake_grace_minutes: 30,
                enable_rest_backlog_reply: true,
                rest_backlog_max_messages: 4,
              },
              {
                sleep_enabled: ['boolean'],
                enable_rest_reply_simulation: ['boolean'],
                rest_reply_mode: ['text'],
                rest_reply_probability: ['integer', 0, 100],
                rest_reply_llm_threshold: ['integer', 0, 100],
                rest_reply_active_windows: ['text'],
                rest_reply_awake_grace_minutes: ['integer', 0, 240],
                enable_rest_backlog_reply: ['boolean'],
                rest_backlog_max_messages: ['integer', 1, 32],
              },
              {layers: ['role', 'window'], scope: 'window'}
            ),
          },
        },
      });
    }
  }
  await drains();

  // 1. Scope capsule pill and renamed life rest section title
  assert.match(env.painted.group_participation, /class="wb-scope-pill">仅作用于群聊 · 层级 安装 · 角色 · 窗口</);
  assert.match(env.painted.life, /私聊休息时段回复判定（仅作用于私聊）/);

  // 2. Progressive disclosure: allow_wake is hidden when master switch is OFF, and no banner yet
  assert.match(env.painted.group_participation, /data-wb-row="sleep_mute_group_allow_wake"[^>]*\bhidden\b/);
  assert.doesNotMatch(env.painted.group_participation, /data-sleep-mute-status=/);

  // 3. Toggle master switch ON -> reveals allow_wake (default "完全屏蔽（连 @ 也不回）") + amber banner (autoSleep=false)
  env.holders.group_participation.dispatchChange({
    dataset: {wbField: 'sleep_mute_group_enabled'},
    type: 'checkbox',
    checked: true,
    closest: () => null,
  });
  await drains();
  assert.doesNotMatch(env.painted.group_participation, /data-wb-row="sleep_mute_group_allow_wake"[^>]*\bhidden\b/);
  assert.match(env.painted.group_participation, /完全屏蔽（连 @ 也不回）/);
  assert.match(env.painted.group_participation, /data-sleep-mute-status="auto-sleep-off"/);
  assert.match(env.painted.group_participation, /当前角色尚未开启「按角色作息自动入睡」/);
  assert.match(env.painted.group_participation, /data-sleep-schedule-jump/);

  // 4. When auto-sleep becomes enabled -> live status bar switches to soft green linked banner
  autoSleep = true;
  mount.refreshFieldNotes('group_participation');
  assert.match(env.painted.group_participation, /data-sleep-mute-status="linked"/);
  assert.match(env.painted.group_participation, /已自动联动角色实时睡眠状态：睡着自动闭麦静听，醒来立即恢复/);
});

test('busy_gate group-window mismatch shows secondary button that scrolls and pulses sleep_mute card', async () => {
  const env = createWorkbenchSandbox({
    configApi: `${PREFIX}targets/t-priv/roles/role-a/config`,
    selection: {target_id: 'group-a', role_id: 'role-a'},
  });
  const {CompanionConfigEditors} = env.window;

  const mount = CompanionConfigEditors.create(
    ['busy_gate', 'group_participation'],
    () => env.root,
    {
      busy_gate: {
        sectionIds: ['reply', 'contact'],
        title: '忙碌时的回复与主动联系',
        note: CompanionConfigEditors.spec.busy_gate.note,
        restrictionAction: {
          code: 'configuration_window_selection_mismatch',
          label: '前往群聊睡眠静默',
          onClick: () => CompanionConfigEditors.focusSleepMuteCard(env.root),
        },
      },
      group_participation: {
        sectionIds: ['sleep_mute'],
        title: '群聊睡眠静默',
        scopeBadge: '仅作用于群聊 · 层级 安装 · 角色 · 窗口',
        navigationLimit: 0,
      },
    }
  );
  mount.paint();
  mount.read();
  await drains();

  for (const req of env.requests) {
    if (req.query?.sections === 'busy_gate') {
      req.resolve({
        status: 'ok',
        data: {
          sections: {
            busy_gate: makeStatus(
              'busy_gate',
              {
                busy_reply_gate_enabled: false,
                busy_reply_min_delay_seconds: 15,
                busy_reply_max_delay_seconds: 60,
                busy_reply_proactive_resume_buffer_minutes: 10,
                busy_activity_keywords: '',
                busy_exclude_keywords: '',
                busy_urgent_keywords: '',
              },
              {
                busy_reply_gate_enabled: ['boolean'],
                busy_reply_min_delay_seconds: ['integer', 0, 900],
                busy_reply_max_delay_seconds: ['integer', 0, 900],
                busy_reply_proactive_resume_buffer_minutes: ['integer', 0, 240],
                busy_activity_keywords: ['text'],
                busy_exclude_keywords: ['text'],
                busy_urgent_keywords: ['text'],
              },
              {layers: ['installation', 'role', 'window'], scope: 'window'}
            ),
          },
        },
      });
    } else if (req.query?.sections === 'group_participation') {
      req.resolve({
        status: 'ok',
        data: {
          sections: {
            group_participation: makeStatus(
              'group_participation',
              {sleep_mute_group_enabled: false, sleep_mute_group_allow_wake: 'none'},
              {sleep_mute_group_enabled: ['boolean'], sleep_mute_group_allow_wake: ['text']},
              {layers: ['installation', 'role', 'window'], scope: 'role'}
            ),
          },
        },
      });
    }
  }
  await drains();

  assert.match(env.painted.busy_gate, /此设置对应的私聊与所选窗口不同/);
  assert.match(env.painted.busy_gate, /data-wb-action="pick-window">选择窗口</);
  assert.match(env.painted.busy_gate, /data-wb-action="restriction-secondary">前往群聊睡眠静默</);

  // Click the secondary button -> scrolls smoothly, pulses card, focuses sleep_mute_group_enabled
  env.holders.busy_gate.dispatchClick({
    closest(sel) {
      if (sel === '[data-wb-action]') return {dataset: {wbAction: 'restriction-secondary'}};
      return null;
    },
  });
  assert.equal(env.scrollCalls.length, 1);
  assert.equal(env.scrollCalls[0].kind, 'group_participation');
  assert.equal(env.scrollCalls[0].opts.behavior, 'smooth');
  assert.ok(env.holders.group_participation._cardProxy.classList.contains('is-sleep-mute-pulse'));
  assert.equal(env.focusCalls.length, 1);
  assert.equal(env.focusCalls[0].field, 'sleep_mute_group_enabled');
});

test('search-engine and app.js route 群聊睡眠静默 cleanly without private-only lock', () => {
  const windowObj = {
    addEventListener() {},
    removeEventListener() {},
    document: {
      hidden: false,
      head: {appendChild() {}},
      body: {classList: {contains: () => false, add() {}, remove() {}, toggle() {}}, appendChild() {}},
      documentElement: {dataset: {}},
      addEventListener() {},
      removeEventListener() {},
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: () => null,
      createElement: () => ({style: {}, classList: {add() {}, remove() {}, toggle() {}}, setAttribute() {}, appendChild() {}}),
    },
    location: {hash: '', pathname: '/', search: ''},
    history: {replaceState() {}, pushState() {}},
    scrollTo() {},
    matchMedia: () => ({matches: false, addEventListener() {}}),
    CompanionWorkbench: {escapeHTML: s => String(s ?? '')},
    CompanionProduct: {
      role: () => ({role_id: 'r1', reply_api: `${PREFIX}targets/t1/roles/r1/reply`, config_api: `${PREFIX}targets/t1/roles/r1/config`}),
      target: () => ({target_id: 't1', scope_kind: 'private', bot_id: 'b1'}),
      roleTarget: () => ({target_id: 't1', scope_kind: 'private', bot_id: 'b1'}),
      targets: () => [],
      connection: () => ({state: 'connected', label: '已连接'}),
      manifest: {extensions: [], providers: []},
      appearance: () => ({theme: 'warm', density: 'standard', radius: 'standard', typeScale: 'm', motion: 'full'}),
      followLight: () => false,
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document: windowObj.document,
    globalThis: windowObj,
    location: windowObj.location,
    history: windowObj.history,
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    MutationObserver: class { observe() {} disconnect() {} },
    URLSearchParams,
    structuredClone,
    setTimeout,
    clearTimeout,
    requestAnimationFrame: cb => cb(),
    console,
    Math,
    Date,
    JSON,
    Object,
    Array,
    Map,
    Set,
    Number,
    String,
    Boolean,
    Promise,
    RegExp,
    Intl,
    WeakMap,
    WeakSet,
  });
  ctx.window = windowObj;
  windowObj.window = windowObj;
  vm.runInContext(searchSrc, ctx, {filename: 'search-engine.js'});
  vm.runInContext(adapterSrc, ctx, {filename: 'config-editor.js'});
  const cutoff = appSrc.indexOf("document.addEventListener('click'");
  vm.runInContext(appSrc.slice(0, cutoff), ctx, {filename: 'app.js'});

  const loc = vm.runInContext(
    "configSearchLocation({group:'group_participation', section:'sleep_mute', field:'sleep_mute_group_enabled'})",
    ctx
  );
  assert.equal(loc.next, 'manage');
  assert.equal(loc.tab, 'contact');
  assert.equal(loc.contactView, 'gates');
  assert.equal(loc.root, '#replyGateConfigWorkspace');
  assert.equal(loc.focusSection, 'sleep_mute');
  assert.equal(loc.scopeRequirement, undefined);

  for (const query of ['群聊睡眠静默', '睡着屏蔽群聊', 'qlsmjm']) {
    const hits = vm.runInContext(`rankedSearchResults(${JSON.stringify(query)})`, ctx).slice(0, 3);
    assert.ok(
      hits.some(h => h.kind === 'setting' && h.entry.field === 'sleep_mute_group_enabled'),
      `expected "${query}" to rank sleep_mute_group_enabled in top 3, got ${JSON.stringify(hits.map(h => h.entry?.field || h.data?.[0]))}`
    );
  }
});

test('375px narrow-screen CSS contract guarantees zero horizontal overflow and reduced-motion safety', () => {
  assert.match(workbenchCss, /\.wb-card-title-row\{[^}]*flex-wrap:wrap[^}]*min-width:0/);
  assert.match(workbenchCss, /\.wb-scope-pill\{[^}]*max-width:100%[^}]*overflow-wrap:anywhere/);
  assert.match(workbenchCss, /\.wb-sleep-mute-banner\{[^}]*flex-wrap:wrap[^}]*min-width:0;max-width:100%[^}]*overflow-wrap:anywhere/);
  assert.match(workbenchCss, /\.wb-sleep-mute-jump\{[^}]*max-width:100%[^}]*overflow-wrap:anywhere/);
  assert.match(workbenchCss, /@media\(max-width:480px\)\{[\s\S]*?\.wb-notice>span\{min-width:0;flex-basis:100%\}/);
  assert.match(workbenchCss, /@media\(prefers-reduced-motion:reduce\)\{[\s\S]*?\.wb-card\.is-sleep-mute-pulse \.wb-group\{animation:none/);
});
