const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const workbench = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/workbench-page.js'), 'utf8');
const source = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/models-page.js'), 'utf8');
const cssSource = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/models-page.css'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));
const TOKEN = 'b'.repeat(64);

function makeTask(kind, provider, capabilities = ['text'], { source: src = 'default', explicit = false } = {}) {
  return {
    kind,
    lane: kind === 'conversation.reply' ? 'foreground' : 'background',
    capabilities,
    edit_token: TOKEN,
    application_state: 'applied',
    fields: {
      provider: { value: provider, inherited_value: provider, source: src, inherited_source: src, explicit },
      fallback: { value: '', inherited_value: '', source: 'default', inherited_source: 'default', explicit: false },
      prompt: { value: '', inherited_value: '', source: 'default', inherited_source: 'default', explicit: false },
      max_output_tokens: { value: 4096, inherited_value: 4096, source: 'default', inherited_source: 'default', explicit: false },
      timeout_seconds: { value: 60, inherited_value: 60, source: 'default', inherited_source: 'default', explicit: false },
      replacement_rules: { value: '[]', inherited_value: '[]', source: 'default', inherited_source: 'default', explicit: false },
      fallback_on_refusal: { value: false, inherited_value: false, source: 'default', inherited_source: 'default', explicit: false },
      refusal_terms: { value: '', inherited_value: '', source: 'default', inherited_source: 'default', explicit: false },
      replacement_scope: { value: 'all', inherited_value: 'all', source: 'default', inherited_source: 'default', explicit: false },
    },
  };
}

function makeStatus(extra = {}) {
  return {
    tasks: [
      makeTask('conversation.reply', 'live-text', ['text']),
      makeTask('image.prompt_authoring', 'live-text', ['text']),
      makeTask('conversation.image_narration', 'live-vision', ['text', 'image']),
    ],
    providers: [
      { id: 'live-text', name: 'Text Only', capabilities: ['text'], max_output_tokens: 8192 },
      { id: 'live-vision', name: 'Vision Pro', capabilities: ['text', 'image'], max_output_tokens: 8192 },
      { id: 'embed-1', name: 'Embed Model', capabilities: ['embedding'], max_output_tokens: 1024 },
    ],
    global_defaults: {
      provider_id: 'live-text',
      fallback_provider_id: '',
      fallback_provider_ids: [],
      effective_provider_id: 'live-text',
      effective_fallback_provider_id: '',
      effective_fallback_provider_ids: [],
      editable: true,
    },
    host_state: 'running',
    ...extra,
  };
}

function harness(sharedLocalStore) {
  const requests = [];
  const store = new Map();
  const localStore = sharedLocalStore || new Map();
  const extFocusCalls = [];
  const timers = new Set();
  const trackedSetTimeout = (fn, ms) => {
    const id = setTimeout(() => { timers.delete(id); fn(); }, ms);
    timers.add(id);
    return id;
  };
  const trackedClearTimeout = id => { timers.delete(id); clearTimeout(id); };

  const localStorage = {
    getItem: k => (localStore.has(k) ? localStore.get(k) : null),
    setItem: (k, v) => localStore.set(k, String(v)),
    removeItem: k => localStore.delete(k),
  };

  const window = {
    CompanionProduct: {
      hosted: () => true,
      role: () => ({ model_api: '/astrbot_plugin_private_companion/model' }),
      identity: () => ({ installation_id: 'inst', operator_id: 'operator' }),
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({ then: resolve => resolve(window.AstrBotPluginPage) }),
    },
    CompanionNativeExtensionPanel: {
      focusField: (extId, field, opts) => { extFocusCalls.push({ extId, field, opts }); },
    },
    AstrBotPluginPage: {
      apiGet: (route, params, options) => new Promise((resolve, reject) => {
        requests.push({ method: 'GET', route, params, options, resolve, reject });
      }),
      apiPost: (route, values, options) => new Promise((resolve, reject) => {
        requests.push({ method: 'POST', route, values, options, resolve, reject });
      }),
    },
    sessionStorage: {
      getItem: k => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, v),
      removeItem: k => store.delete(k),
    },
    localStorage,
    crypto: { randomUUID: () => 'op-' + requests.length },
  };
  vm.runInNewContext(workbench, { window, localStorage, setTimeout: trackedSetTimeout, clearTimeout: trackedClearTimeout });
  vm.runInNewContext(source, { window, localStorage, crypto: window.crypto, AbortController, setTimeout: trackedSetTimeout, clearTimeout: trackedClearTimeout });

  function root() {
    const handlers = {};
    return {
      isConnected: true,
      innerHTML: '',
      addEventListener(type, handler) { handlers[type] = handler; },
      removeEventListener(type) { delete handlers[type]; },
      querySelectorAll() { return []; },
      querySelector() { return null; },
      fire(type, selector, dataset) {
        const target = {
          dataset: dataset || {},
          value: dataset?.value,
          checked: dataset?.checked,
          matches: candidate => candidate === selector,
          closest: candidate => candidate === selector ? target : null,
        };
        handlers[type]({ type, target });
      },
      click(selector, dataset) { this.fire('click', selector, dataset); },
      change(selector, dataset) { this.fire('change', selector, dataset); },
    };
  }
  function cleanup() {
    for (const id of timers) clearTimeout(id);
    timers.clear();
  }
  return { page: window.CompanionModelsPage, requests, root, cleanup, localStore, extFocusCalls };
}

test('SSOT report from GET /model prevents phantom client synthesis, defaults to compact collapsed bar on read-only alerts, and toggles cleanly', async () => {
  const h = harness();
  const node = h.root();
  try {
    h.page.mount(node, { sub: 'cfg' });
    const data = makeStatus({
      // Even if a task projection carried a non-loaded default string, backend SSOT stale_report=[] is authoritative
      tasks: [
        makeTask('conversation.reply', 'live-text', ['text']),
        makeTask('image.prompt_authoring', 'ghost-frozen', ['text'], { source: 'default', explicit: false }),
      ],
      stale_report: {
        stale_count: 0,
        writable_count: 0,
        items: [],
        by_provider: {},
        non_text_items: [],
        metadata_advisories: [],
        astrbot_advisories: [
          {
            path: 'provider_settings.default_image_caption_provider_id',
            label: '图片转述模型',
            guide: 'AstrBot「配置文件 → AI → 模型 → 图片转述模型」',
            provider_id: 'ghost-frozen',
            read_only: true,
            message: 'AstrBot「图片转述模型」仍指向已移除的模型「ghost-frozen」',
          },
        ],
      },
    });
    h.requests[0].resolve(data);
    await flush();

    // Must default to COLLAPSED single-row compact bar when writable === 0 and only read-only alerts exist!
    assert.match(node.innerHTML, /data-stale-collapsed="true"/);
    assert.match(node.innerHTML, /model-stale-banner is-ok is-collapsed/);
    assert.match(node.innerHTML, /文本模型全部正常/);
    assert.match(node.innerHTML, /含 1 条只读提示/);
    assert.match(node.innerHTML, /data-stale-banner-toggle/);
    assert.match(node.innerHTML, /展开详情/);
    assert.doesNotMatch(node.innerHTML, /data-stale-host-advisories/);
    assert.doesNotMatch(node.innerHTML, /data-stale-writable-section/);
    assert.doesNotMatch(node.innerHTML, /data-stale-replace/);

    // Click expand -> reveals read-only host advisory with Chinese guide pill, still 0 writable controls
    node.click('[data-stale-banner-toggle]');
    assert.match(node.innerHTML, /data-stale-collapsed="false"/);
    assert.match(node.innerHTML, /收起/);
    assert.doesNotMatch(node.innerHTML, /data-stale-writable-section/);
    assert.doesNotMatch(node.innerHTML, /data-stale-replace/);
    assert.match(node.innerHTML, /data-stale-host-advisories/);
    assert.match(node.innerHTML, /AstrBot「图片转述模型」仍指向已移除的模型「ghost-frozen」/);
    assert.match(node.innerHTML, /model-stale-guide-pill/);
    assert.match(node.innerHTML, /文本模型配置正常（含 1 条只读提示）/);

    // Click collapse again -> back to sleek compact bar
    node.click('[data-stale-banner-toggle]');
    assert.match(node.innerHTML, /data-stale-collapsed="true"/);
    assert.doesNotMatch(node.innerHTML, /data-stale-host-advisories/);
  } finally {
    h.page.unmount();
    h.cleanup();
  }
});

test('Multi-section isolation defaults expanded when writable stale items exist, allows collapse, wires jump CTAs, and blocks double-click', async () => {
  const h = harness();
  const node = h.root();
  try {
    h.page.mount(node, { sub: 'cfg' });
    const data = makeStatus({
      stale_report: {
        stale_count: 1,
        writable_count: 1,
        items: [
          {
            scope: 'model_tasks',
            writable: true,
            layer: 'role',
            layer_label: '角色默认层',
            task_kind: 'image.prompt_authoring',
            field_id: 'model.image.prompt_authoring.provider',
            display_label: '角色默认层 · 文生图文案与提示词润色 · 主模型',
            provider_id: 'old-dead',
            required_capabilities: ['text'],
          },
        ],
        non_text_items: [
          { scope: 'voice_tts', domain: 'tts', provider_id: 'dead-tts', display_label: '语音回复 · provider_id', nav_target: 'model_tab:voice' },
          {
            scope: 'together_speech',
            descriptor_id: 'ext.together.speech.stt_provider_id',
            domain: 'stt',
            field_id: 'together.speech.stt_provider_id',
            provider_id: 'builtin:deepseek_asr',
            display_label: '一起房间 · 语音识别 STT',
            detail: '一起房间内置 DeepSeek 语音识别缺少可用凭证，请检查 DeepSeek 模型或语音配置。',
            nav_target: 'ext:together:speech.stt_provider_id',
          },
          { scope: 'semantic_non_text', domain: 'embedding', provider_id: 'dead-emb', display_label: '语义目录 · 向量模型', nav_target: 'manage:learning:semantic' },
          { scope: 'decision', domain: 'decision', provider_id: 'dead-dec', display_label: 'Laya 决策模型', nav_target: 'model_tab:laya' },
        ],
        metadata_advisories: [
          { scope: 'pricing', provider_id: 'old-dead', nav_target: 'model_tab:pricing', message: '计价源仍引用 old-dead' },
          { scope: 'quota', provider_id: 'old-dead', nav_target: 'model_tab:quota', message: '额度站点仍引用 old-dead' },
        ],
        astrbot_advisories: [
          { path: 'agent.config.compression.provider_id', guide: 'AstrBot「配置文件 → AI → 压缩」', provider_id: 'old-dead', read_only: true, message: 'AstrBot「上下文压缩模型」指向 old-dead' },
        ],
      },
    });
    h.requests[0].resolve(data);
    await flush();

    // Writable > 0 defaults expanded AND still provides collapse button!
    assert.match(node.innerHTML, /data-stale-collapsed="false"/);
    assert.match(node.innerHTML, /data-stale-banner-toggle/);
    assert.match(node.innerHTML, /data-stale-writable-section/);
    assert.match(node.innerHTML, /发现 1 处已失效模型引用/);
    assert.match(node.innerHTML, /data-stale-non-text-section/);
    assert.match(node.innerHTML, /语音合成 TTS/);
    assert.match(node.innerHTML, /一起房间内置 DeepSeek 语音识别缺少可用凭证/);
    assert.match(node.innerHTML, /data-stale-metadata-section/);
    assert.match(node.innerHTML, /data-stale-host-advisories/);

    // Verify 1-click jump CTAs rendered for all alert domains
    assert.match(node.innerHTML, /data-detail="cap-together"[^>]*data-stale-ext-focus="together"[^>]*data-stale-ext-field="speech\.stt_provider_id"/);
    assert.match(node.innerHTML, /data-model-tab="voice"/);
    assert.match(node.innerHTML, /data-go="manage" data-manage="learning" data-manage-subtab="semantic"/);
    assert.match(node.innerHTML, /data-model-tab="laya"/);
    assert.match(node.innerHTML, /data-model-tab="pricing"/);
    assert.match(node.innerHTML, /data-model-tab="quota"/);

    // Clicking together jump button primes CompanionNativeExtensionPanel.focusField
    node.click('[data-stale-ext-focus]', { staleExtFocus: 'together', staleExtField: 'speech.stt_provider_id' });
    assert.deepEqual(
      JSON.parse(JSON.stringify(h.extFocusCalls)),
      [{ extId: 'together', field: 'speech.stt_provider_id', opts: { onlyGroup: '' } }],
    );

    // User can still collapse even when writable > 0, and re-expand
    node.click('[data-stale-banner-toggle]');
    assert.match(node.innerHTML, /data-stale-collapsed="true"/);
    assert.match(node.innerHTML, /展开修复/);
    node.click('[data-stale-banner-toggle]');
    assert.match(node.innerHTML, /data-stale-collapsed="false"/);

    // Embedding provider excluded from text replace target select
    const toSelect = node.innerHTML.split('data-stale-to')[1].split('</select>')[0];
    assert.match(toSelect, /live-text/);
    assert.doesNotMatch(toSelect, /embed-1/);

    // Anti-double-click guard: click replace 3 times while in-flight -> ONLY 1 POST sent!
    node.change('[data-stale-to]', { value: 'live-text' });
    node.click('[data-stale-replace]');
    node.click('[data-stale-replace]');
    node.click('[data-stale-replace]');
    const replacePosts = h.requests.filter(r => r.method === 'POST' && r.route.endsWith('/replace-stale'));
    assert.equal(replacePosts.length, 1, 'rapid double-click must send strictly 1 POST');
    assert.match(node.innerHTML, /model-stale-spin/, 'loading spinner visible while busy');

    // Resolve with rich updated_details + skipped_details
    replacePosts[0].resolve({
      replaced_count: 1,
      updated_count: 1,
      runtime_rebound_count: 1,
      updated_details: [
        {
          layer_label: '角色默认层',
          task_kind: 'image.prompt_authoring',
          display_label: '角色默认层 · 文生图文案与提示词润色 · 主模型',
          from_provider_id: 'old-dead',
          to_provider_id: 'live-text',
          action: 'replaced',
        },
      ],
      skipped_details: [
        {
          task_kind: 'conversation.image_narration',
          display_label: '角色默认层 · 当前图片转述 · 主模型',
          reason: 'capability_mismatch',
          reason_label: '目标模型不支持该槽位所需的视觉识图能力',
        },
      ],
      remaining_stale: [],
      stale_report: {
        items: [],
        non_text_items: [],
        metadata_advisories: [],
        astrbot_advisories: [],
      },
    });
    await flush();
    const reloadReq = h.requests.filter(r => r.method === 'GET' && r.route === 'model').at(-1);
    reloadReq.resolve(makeStatus({ stale_report: { items: [], non_text_items: [], metadata_advisories: [], astrbot_advisories: [] } }));
    await flush();

    assert.match(node.innerHTML, /data-stale-receipt/);
    assert.match(node.innerHTML, /角色默认层 · 文生图文案与提示词润色 · 主模型/);
    assert.match(node.innerHTML, /目标模型不支持该槽位所需的视觉识图能力/);
    assert.match(node.innerHTML, /已完成全站替换：共更新 1 处引用/);
  } finally {
    h.page.unmount();
    h.cleanup();
  }
});

test('Zero-change response NEVER pretends success and renders diagnostic alert with rescan CTA', async () => {
  const h = harness();
  const node = h.root();
  try {
    h.page.mount(node, { sub: 'cfg' });
    h.requests[0].resolve(makeStatus({
      stale_report: {
        items: [
          {
            scope: 'model_tasks',
            writable: true,
            layer: 'role',
            layer_label: '角色默认层',
            task_kind: 'conversation.image_narration',
            field_id: 'model.conversation.image_narration.provider',
            display_label: '角色默认层 · 当前图片转述 · 主模型',
            provider_id: 'dead-vis',
            required_capabilities: ['text', 'image'],
          },
        ],
      },
    }));
    await flush();

    node.change('[data-stale-to]', { value: 'live-text' });
    node.click('[data-stale-replace]');
    const repReq = h.requests.find(r => r.method === 'POST' && r.route.endsWith('/replace-stale'));
    assert.ok(repReq);
    repReq.resolve({
      replaced_count: 0,
      updated_count: 0,
      updated_details: [],
      skipped_details: [
        {
          task_kind: 'conversation.image_narration',
          display_label: '角色默认层 · 当前图片转述 · 主模型',
          reason: 'capability_mismatch',
          reason_label: '目标模型不支持该槽位所需的视觉识图能力',
        },
      ],
      diagnostic_code: 'capability_mismatch_all',
      diagnostic_message: '未写入任何变更（更新 0 处）：目标模型不支持视觉能力，已保护原配置。',
      remaining_stale: [
        {
          scope: 'model_tasks',
          writable: true,
          display_label: '角色默认层 · 当前图片转述 · 主模型',
          provider_id: 'dead-vis',
        },
      ],
    });
    await flush();
    const reloadReq = h.requests.filter(r => r.method === 'GET' && r.route === 'model').at(-1);
    reloadReq.resolve(makeStatus());
    await flush();

    assert.doesNotMatch(node.innerHTML, /已完成全站替换/);
    assert.match(node.innerHTML, /model-stale-receipt is-diag/);
    assert.match(node.innerHTML, /capability_mismatch_all/);
    assert.match(node.innerHTML, /未写入任何变更（更新 0 处）/);
    assert.match(node.innerHTML, /model-notice error/);
  } finally {
    h.page.unmount();
    h.cleanup();
  }
});

test('refresh/setStatus syncs latest stale_report so stale warning clears without manual rescan', async () => {
  const h = harness();
  const node = h.root();
  try {
    h.page.mount(node, { sub: 'cfg' });
    h.requests[0].resolve(makeStatus({ stale_report: { items: [], non_text_items: [], metadata_advisories: [], astrbot_advisories: [] } }));
    await flush();

    // User clicks manual scan -> s.staleReport caches 1 stale item
    node.click('[data-stale-scan]');
    const scanReq = h.requests.find(r => r.method === 'GET' && r.route.endsWith('/stale-report'));
    assert.ok(scanReq);
    scanReq.resolve({
      stale_count: 1,
      writable_count: 1,
      items: [
        {
          scope: 'model_tasks',
          writable: true,
          layer: 'role',
          layer_label: '角色默认层',
          task_kind: 'image.prompt_authoring',
          field_id: 'model.image.prompt_authoring.provider',
          display_label: '角色默认层 · 文生图文案与提示词润色 · 主模型',
          provider_id: 'old-dead',
          required_capabilities: ['text'],
        },
      ],
      non_text_items: [],
      metadata_advisories: [],
      astrbot_advisories: [],
    });
    await flush();
    assert.match(node.innerHTML, /data-stale-writable-section/);

    // User fixes manually and clicks "刷新配置" -> backend returns healthy stale_report (0 items)
    node.click('[data-model-action]', { modelAction: 'refresh' });
    const refreshReq = h.requests.filter(r => r.method === 'GET' && r.route === 'model').at(-1);
    assert.ok(refreshReq);
    refreshReq.resolve(makeStatus({
      stale_report: {
        stale_count: 0,
        writable_count: 0,
        items: [],
        by_provider: {},
        non_text_items: [],
        metadata_advisories: [],
        astrbot_advisories: [],
      },
    }));
    await flush();

    // Cached old s.staleReport MUST be overwritten by the refreshed report!
    assert.doesNotMatch(node.innerHTML, /data-stale-writable-section/);
    assert.doesNotMatch(node.innerHTML, /old-dead/);
  } finally {
    h.page.unmount();
    h.cleanup();
  }
});

test('replaceStaleModel guards refresh/layer while busy and always releases staleBusy in finally on failure', async () => {
  const h = harness();
  const node = h.root();
  try {
    h.page.mount(node, { sub: 'cfg' });
    h.requests[0].resolve(makeStatus({
      stale_report: {
        items: [
          {
            scope: 'model_tasks',
            writable: true,
            layer: 'role',
            layer_label: '角色默认层',
            task_kind: 'image.prompt_authoring',
            field_id: 'model.image.prompt_authoring.provider',
            display_label: '角色默认层 · 文生图文案与提示词润色 · 主模型',
            provider_id: 'old-dead',
            required_capabilities: ['text'],
          },
        ],
      },
    }));
    await flush();

    node.change('[data-stale-to]', { value: 'live-text' });
    node.click('[data-stale-replace]');
    const repReq1 = h.requests.find(r => r.method === 'POST' && r.route.endsWith('/replace-stale'));
    assert.ok(repReq1);
    assert.match(node.innerHTML, /model-stale-spin/);

    // While replace is in-flight, clicking refresh or switching layer MUST be ignored!
    const getCountBefore = h.requests.filter(r => r.method === 'GET').length;
    node.click('[data-model-action]', { modelAction: 'refresh' });
    node.click('[data-model-layer]', { modelLayer: 'window' });
    assert.equal(h.requests.filter(r => r.method === 'GET').length, getCountBefore, 'refresh & layer switch blocked while staleBusy');

    // Simulate network failure/timeout on POST /replace-stale
    repReq1.reject(new Error('network timeout'));
    await flush();

    // finally MUST have released staleBusy: spinner gone, error shown, and retry sends a fresh POST!
    assert.doesNotMatch(node.innerHTML, /model-stale-spin/);
    assert.match(node.innerHTML, /model-notice error/);
    node.click('[data-stale-replace]');
    const replacePosts = h.requests.filter(r => r.method === 'POST' && r.route.endsWith('/replace-stale'));
    assert.equal(replacePosts.length, 2, 'retry after network error must not be permanently locked');
  } finally {
    h.page.unmount();
    h.cleanup();
  }
});

test('Collapse preference persists in localStorage and auto-expands gently when a brand-new broken text model appears', async () => {
  const sharedLocal = new Map();
  // 1) Read-only alerts start collapsed -> user expands -> reload remembers expanded
  {
    const h = harness(sharedLocal);
    const node = h.root();
    try {
      h.page.mount(node, { sub: 'cfg' });
      h.requests[0].resolve(makeStatus({
        stale_report: {
          items: [],
          astrbot_advisories: [{ path: 'provider_settings.default_image_caption_provider_id', provider_id: 'old-cap', read_only: true, message: '图片转述模型提醒' }],
        },
      }));
      await flush();
      assert.match(node.innerHTML, /data-stale-collapsed="true"/);
      node.click('[data-stale-banner-toggle]');
      assert.match(node.innerHTML, /data-stale-collapsed="false"/);
    } finally {
      h.page.unmount();
      h.cleanup();
    }
  }
  {
    const h = harness(sharedLocal);
    const node = h.root();
    try {
      h.page.mount(node, { sub: 'cfg' });
      h.requests[0].resolve(makeStatus({
        stale_report: {
          items: [],
          astrbot_advisories: [{ path: 'provider_settings.default_image_caption_provider_id', provider_id: 'old-cap', read_only: true, message: '图片转述模型提醒' }],
        },
      }));
      await flush();
      assert.match(node.innerHTML, /data-stale-collapsed="false"/, 'expanded preference survives reload');
    } finally {
      h.page.unmount();
      h.cleanup();
    }
  }
  // 2) Writable stale model dead-1 -> user collapses -> reload keeps collapsed; new dead-2 -> auto-expands!
  {
    const h = harness(sharedLocal);
    const node = h.root();
    try {
      h.page.mount(node, { sub: 'cfg' });
      h.requests[0].resolve(makeStatus({
        stale_report: {
          items: [{ scope: 'model_tasks', writable: true, display_label: '任务1', provider_id: 'dead-1' }],
        },
      }));
      await flush();
      assert.match(node.innerHTML, /data-stale-collapsed="false"/);
      node.click('[data-stale-banner-toggle]');
      assert.match(node.innerHTML, /data-stale-collapsed="true"/);
    } finally {
      h.page.unmount();
      h.cleanup();
    }
  }
  {
    const h = harness(sharedLocal);
    const node = h.root();
    try {
      h.page.mount(node, { sub: 'cfg' });
      h.requests[0].resolve(makeStatus({
        stale_report: {
          items: [{ scope: 'model_tasks', writable: true, display_label: '任务1', provider_id: 'dead-1' }],
        },
      }));
      await flush();
      assert.match(node.innerHTML, /data-stale-collapsed="true"/, 'seen dead-1 stays collapsed');

      // Manual rescan discovers a brand-new unseen broken model dead-2 -> gently auto-expands!
      node.click('[data-stale-scan]');
      const scanReq = h.requests.find(r => r.method === 'GET' && r.route.endsWith('/stale-report'));
      scanReq.resolve({
        items: [
          { scope: 'model_tasks', writable: true, display_label: '任务1', provider_id: 'dead-1' },
          { scope: 'model_tasks', writable: true, display_label: '任务2', provider_id: 'dead-2' },
        ],
      });
      await flush();
      assert.match(node.innerHTML, /data-stale-collapsed="false"/, 'new unseen dead-2 triggers gentle auto-expand');
    } finally {
      h.page.unmount();
      h.cleanup();
    }
  }
});

test('Zero engineering jargon and no wrong-direction bottom notice across collapsed, expanded, scan, and receipt views', async () => {
  const h = harness();
  const node = h.root();
  const FORBIDDEN_JARGON = [
    '单一真相源',
    '可写文本引用',
    '可写文本配置',
    '可写引用',
    '可写存储层',
    '热重绑',
    '运行内存',
    '原子更新',
    '稀疏任务层',
    '删行继承',
    '非文本能力域',
    '跨层替换',
    '请留意下方',
    'cmd_config.json',
    '独立隔离',
  ];
  const assertCleanCopy = (html, stage) => {
    for (const term of FORBIDDEN_JARGON) {
      assert.ok(!html.includes(term), `${stage} leaked jargon: ${term}`);
    }
  };
  try {
    h.page.mount(node, { sub: 'cfg' });
    h.requests[0].resolve(makeStatus({
      stale_report: {
        items: [
          {
            scope: 'model_tasks',
            writable: true,
            layer: 'role',
            task_kind: 'image.prompt_authoring',
            display_label: '角色默认层 · 文生图文案与提示词润色 · 主模型',
            provider_id: 'old-dead',
            required_capabilities: ['text', 'image'],
          },
        ],
        non_text_items: [
          { scope: 'voice_tts', domain: 'tts', provider_id: 'dead-tts', display_label: '语音回复' },
        ],
        metadata_advisories: [
          { scope: 'pricing', provider_id: 'old-dead', message: '计价源提示' },
        ],
        astrbot_advisories: [
          { path: 'provider_settings.default_image_caption_provider_id', provider_id: 'old-dead', read_only: true, message: '图片转述模型提示' },
        ],
      },
    }));
    await flush();
    assertCleanCopy(node.innerHTML, 'expanded writable view');

    node.change('[data-stale-to]', { value: 'live-text' });
    assertCleanCopy(node.innerHTML, 'replace preview hint');
    node.change('[data-stale-to]', { value: '__clear__' });
    assertCleanCopy(node.innerHTML, 'clear preview hint');

    // Trigger jump to pricing tab and verify tab switching works cleanly
    node.click('[data-model-tab]', { modelTab: 'pricing' });
    // Switch back to fn tab
    node.click('[data-model-tab]', { modelTab: 'fn' });

    // Rescan returning only read-only alerts -> clean copy, no wrong-direction notice
    node.click('[data-stale-scan]');
    const scanReq = h.requests.find(r => r.method === 'GET' && r.route.endsWith('/stale-report'));
    scanReq.resolve({
      items: [],
      non_text_items: [],
      metadata_advisories: [],
      astrbot_advisories: [
        { path: 'provider_settings.default_image_caption_provider_id', provider_id: 'old-dead', read_only: true, message: '图片转述模型提示' },
      ],
    });
    await flush();
    assertCleanCopy(node.innerHTML, 'read-only collapsed after scan');
    node.click('[data-stale-banner-toggle]');
    assertCleanCopy(node.innerHTML, 'read-only expanded after scan');
  } finally {
    h.page.unmount();
    h.cleanup();
  }
});

test('CSS stale health rules use zero hardcoded colors, inset ::before bars, collapsible styles, and 3-way reduced motion', () => {
  const start = cssSource.indexOf('.model-stale-banner{');
  const end = cssSource.indexOf('.model-sel-opt{');
  assert.ok(start > 0 && end > start, 'locate .model-stale-* CSS section');
  const section = cssSource.slice(start, end);
  assert.doesNotMatch(section, /#[0-9a-fA-F]{3,8}\b/, 'zero #hex colors');
  assert.doesNotMatch(section, /\b(?:rgba?|hsla?)\(/, 'zero rgb/hsl colors');
  assert.doesNotMatch(section, /border-left\s*:/, 'no border-left on rounded cards');
  assert.match(section, /\.model-stale-banner::before\{/);
  assert.match(section, /\.model-stale-banner\.is-collapsed\{/);
  assert.match(section, /\.model-stale-body\{/);
  assert.match(section, /\.model-stale-receipt::before\{/);
  assert.match(section, /:root\[data-motion="off"\][^}]*\.model-stale-body/);
  assert.match(section, /body\.reduce-motion[^}]*\.model-stale-body/);
  assert.match(section, /@media \(prefers-reduced-motion: reduce\)/);
});
