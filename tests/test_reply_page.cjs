const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const PAGE = '../pages/陪伴小屋/';
const workbench = fs.readFileSync(path.resolve(__dirname, PAGE + 'workbench-page.js'), 'utf8');
const adapter = fs.readFileSync(path.resolve(__dirname, PAGE + 'reply-page.js'), 'utf8');
const appPage = fs.readFileSync(path.resolve(__dirname, PAGE + 'app.js'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));
const drains = async (times = 8) => { for (let index = 0; index < times; index += 1) await flush(); };
const wait = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
const TOKEN = 'a'.repeat(64);
const PREFIX = '/astrbot_plugin_private_companion/';
const plain = value => JSON.parse(JSON.stringify(value));

/* The registered group is window-scoped; these are the fields the page edits. */
const DEFAULTS = {
  enabled: false, llm_controlled: false, rules_enabled: true, rule_mode: 'words',
  split_words: '["。","？","！","~","…","“","\\n"]', match_width_variants: true,
  rule_regex: '.*?[。？！~…\\n]+|.+$', strip_trailing_bubble_comma: true,
  threshold: 500, min_segment_chars: 5, max_segments: 5, prompt: '', streaming: false, streaming_mode: 'buffered',
  part_gap_mode: 'fixed', part_gap_ms: 0, part_gap_min_ms: 1500, part_gap_max_ms: 3500,
  part_gap_log_base: 1.8, t2i_segmentation_mode: 'per_segment', multimodal_gate_engine: 'auto_jev',
  image_position: 'after_text', voice_enabled: false,
  group_wakeup_enabled: true, group_wakeup_direct_words: '[]',
  group_wakeup_context_words: '[]', group_wakeup_interest_keywords: '[]',
  group_wakeup_question_enabled: false, group_wakeup_bot_name: '',
  group_wakeup_primary_member_ids: '[]', group_wakeup_owner_direct_words: '[]', group_tool_profile: 'full',
  private_tool_profile: 'full',
  private_tool_groups: 'agenda、calendar、memory、records、interaction、media、diagnostics、relay、extensions',
  group_wakeup_interest_probability: 0.18, group_wakeup_question_threshold: 65,
  group_wakeup_cold_group_enabled: false, group_wakeup_cold_group_threshold: 65,
  group_wakeup_cold_group_idle_minutes: 25, group_wakeup_cooldown_seconds: 90,
  group_wakeup_fatigue_limit: 5, group_wakeup_fatigue_decay_minutes: 90,
  group_wakeup_bot_name_enabled: true, group_wakeup_generated_keyword_limit: 24,
  group_wakeup_topic_interest_max_boost: 45, group_wakeup_debounce_pending_penalty: 65,
  group_wakeup_image_enabled: false, group_wakeup_image_weight: 0.2,
  group_wakeup_image_default_guidance_enabled: true,
  group_wakeup_short_text_wait_ms: 15000, group_wakeup_log_limit: 80,
  group_air_guard_enabled: true, group_high_intensity_enabled: false,
  group_air_guard_mode: 'prompt_hint',
  group_air_guard_window_seconds: 60,
  recall_silence_enabled: true,
  group_air_guard_max_bot_replies: 3, group_air_guard_cooldown_seconds: 150,
  group_air_guard_polite_loop_limit: 2,
  private_closing_guard_enabled: true, private_closing_guard_window_seconds: 1800,
  private_closing_guard_prompt_enabled: true,
  group_debounce_enabled: true, group_debounce_preset: 'standard',
  group_debounce_min_ms: 800, group_debounce_max_ms: 1600, group_debounce_total_ms: 3000,
  group_burst_enabled: false, group_burst_merge_scope: 'speaker',
  group_burst_window_seconds: 10, group_burst_rate_threshold: 4,
  group_burst_merge_seconds: 6, group_burst_max_messages: 8,
  private_debounce_enabled: true, private_debounce_text_enabled: true,
  private_debounce_preset: 'balanced',
  private_debounce_semantic_enabled: false,
  private_debounce_semantic_mode: 'off', private_debounce_min_ms: 1200,
  private_debounce_max_ms: 3000, private_debounce_total_ms: 10000,
  private_debounce_image_enabled: true, private_debounce_image_mode: 'timed',
  private_debounce_image_wait_ms: 1800,
  group_conversation_followup_enabled: true, group_conversation_followup_seconds: 120,
  group_conversation_followup_max_turns: 3,
  enable_group_injection_guard: true, enable_group_privacy_guard: true,
  enable_group_reality_promise_guard: true, enable_context_image_captioning: false,
  context_image_caption_max_items: 2, enable_private_image_self_recognition: false,
  image_understanding_private_enabled: true, image_understanding_group_enabled: true,
  enable_private_image_vision_cache: true, private_image_vision_cache_max_items: 300,
  private_image_vision_custom_prompt: '', private_image_vision_max_chars: 1200,
  private_image_vision_wait_seconds: 8, private_image_provider_failure_cooldown_seconds: 60,
  video_understanding_enabled: true, video_understanding_max_chars: 2400,
  video_understanding_private_enabled: true, video_understanding_group_enabled: true,
  video_understanding_wait_seconds: 20, video_understanding_target_mb: 10,
  video_understanding_max_duration_seconds: 120, video_understanding_oversize_action: 'compress',
  video_understanding_quoted_enabled: true, video_understanding_qa_enabled: true,
  video_understanding_prompt: '',
  file_understanding_enabled: false, file_understanding_formats: 'text_and_documents',
  file_understanding_format_groups: '["文本","PDF","Word（DOCX）","Excel（XLSX）","PowerPoint（PPTX）"]',
  file_understanding_private_enabled: true, file_understanding_group_enabled: true,
  file_understanding_max_size_mb: 8, file_understanding_max_chars: 24000,
  file_understanding_timeout_seconds: 15, file_understanding_prompt: '',
  style_prompt: '', prompt_style_mode: 'free', content_cleanup_enabled: true, content_cleanup_mode: 'words',
  reply_length_preference: 'balanced', strip_action_brackets_enabled: false, attention_drift_level: 'off',
  content_cleanup_scope: 'trailing', content_cleanup_rule: '[\\n]', content_cleanup_words: '["\\n"]',
  content_replacement_enabled: false, content_replacements: '[]', framework_error_guard_enabled: true,
  framework_guard_replacement: '', model_failure_notice: '',
  enable_forbidden_word_recall: false, recall_forbidden_words: '[]', recall_forbidden_scope: 'bot_and_group',
  recall_forbidden_word_case_sensitive: false, forward_message_adaptation_enabled: true,
  component_order: '[]', reply_quote_enabled: false,
  reply_quote_policy: 'classic',
  reply_quote_group_enabled: true, reply_quote_first_part_only: true, reply_quote_skip_chars: 0,
  reply_mention_speaker_enabled: false, reply_diagnostic_limit: 80,
  voice_trigger_mode: 'always', voice_generation_mode: 'plain', voice_segment_mode: 'each',
  voice_conversion_scope: 'full',
  voice_delivery_mode: 'voice_and_text', voice_position: 'after_media', voice_language: 'zh',
  voice_foreign_text_mode: 'original', voice_probability: 1, voice_cooldown_seconds: 0,
  voice_max_speech_chars: 1800, voice_timeout_seconds: 30, voice_trigger_keywords: '',
  voice_primary_mention_keywords: '', voice_primary_mention_probability: 0.8,
  voice_primary_mention_prompt: '',
  voice_provider_id: '', voice_zh_provider_id: '', voice_ja_provider_id: '',
  voice_en_provider_id: '', voice_fallback_provider_ids: '', voice_ja_fallback_provider_ids: '',
  voice_extra_prompt: '', style_prompt: '',
  voice_asmr_enabled: false, voice_asmr_mode: 'auto', voice_asmr_reference_id: '',
  voice_asmr_dsp_profile: 'close_whisper', voice_asmr_ear_motion: 'auto',
  voice_asmr_qq_stereo_mode: 'voice_bubble_mono_safe', voice_asmr_room_tone: 'off',
  voice_private_zh_provider_id: '', voice_private_ja_provider_id: '',
  voice_private_en_provider_id: '', voice_group_zh_provider_id: '',
  voice_group_ja_provider_id: '', voice_group_en_provider_id: '',
  enable_humanized_expression: false, humanized_expression_prompt: '',
  passive_cadence_enabled: true, passive_cadence_engine: 'auto_jev',
};
const LIMITS = {
  threshold: [1, 65536], min_segment_chars: [1, 65536], max_segments: [1, 64],
  part_gap_ms: [0, 60000], part_gap_min_ms: [100, 60000], part_gap_max_ms: [100, 60000],
  part_gap_log_base: [1.1, 5], voice_cooldown_seconds: [0, 86400], voice_max_speech_chars: [1, 10000],
  voice_timeout_seconds: [1, 300], group_wakeup_question_threshold: [0, 100],
  group_wakeup_cold_group_threshold: [0, 100], group_wakeup_cold_group_idle_minutes: [3, 720],
  group_wakeup_cooldown_seconds: [0, 3600], group_wakeup_fatigue_limit: [1, 20],
  group_wakeup_fatigue_decay_minutes: [5, 720], group_wakeup_generated_keyword_limit: [4, 80],
  group_wakeup_topic_interest_max_boost: [0, 150], group_wakeup_debounce_pending_penalty: [0, 100],
  group_wakeup_short_text_wait_ms: [0, 30000], group_wakeup_log_limit: [10, 300],
  group_air_guard_window_seconds: [30, 1800], group_air_guard_max_bot_replies: [1, 20],
  group_air_guard_cooldown_seconds: [0, 1800],
  group_conversation_followup_seconds: [15, 1800], group_conversation_followup_max_turns: [1, 12],
  group_air_guard_polite_loop_limit: [1, 10], context_image_caption_max_items: [0, 8],
  private_closing_guard_window_seconds: [60, 7200],
  group_debounce_min_ms: [200, 5000], group_debounce_max_ms: [200, 8000],
  group_debounce_total_ms: [500, 15000], group_burst_window_seconds: [2, 60],
  group_burst_rate_threshold: [2, 30], group_burst_merge_seconds: [4, 8],
  group_burst_max_messages: [2, 16],
  private_debounce_min_ms: [10, 120000], private_debounce_max_ms: [10, 120000],
  private_debounce_total_ms: [10, 120000], private_debounce_image_wait_ms: [10, 120000],
  private_image_vision_cache_max_items: [0, 2000], private_image_vision_max_chars: [120, 4000],
  private_image_vision_wait_seconds: [1, 30], private_image_provider_failure_cooldown_seconds: [0, 3600],
  video_understanding_max_chars: [200, 6000], video_understanding_wait_seconds: [1, 60],
  video_understanding_target_mb: [1, 18], video_understanding_max_duration_seconds: [10, 1800],
  file_understanding_max_size_mb: [1, 16], file_understanding_max_chars: [1000, 48000],
  file_understanding_timeout_seconds: [1, 30],
  reply_diagnostic_limit: [10, 300],
};
const GROUP_SCOPE_FIELDS = new Set(['group_wakeup_primary_member_ids', 'group_wakeup_owner_direct_words']);
const FIELDS = Object.fromEntries(Object.entries(DEFAULTS).map(([name, value]) => {
  const kind = name === 'part_gap_log_base' ? 'weight'
    : ['voice_probability', 'voice_primary_mention_probability',
       'group_wakeup_interest_probability', 'group_wakeup_image_weight'].includes(name)
    ? 'probability'
    : typeof value === 'boolean' ? 'boolean' : typeof value === 'string' ? 'text' : 'integer';
  const roleShared = new Set([
    'image_understanding_private_enabled', 'image_understanding_group_enabled',
    'video_understanding_private_enabled', 'video_understanding_group_enabled',
    'file_understanding_private_enabled', 'file_understanding_group_enabled',
    'prompt_style_mode',
    'passive_cadence_enabled', 'passive_cadence_engine',
    'private_closing_guard_enabled', 'private_closing_guard_window_seconds',
    'private_closing_guard_prompt_enabled', 'recall_silence_enabled',
    'group_debounce_enabled', 'group_debounce_preset', 'group_debounce_min_ms',
    'group_debounce_max_ms', 'group_debounce_total_ms', 'group_burst_enabled',
    'group_burst_merge_scope', 'group_burst_window_seconds', 'group_burst_rate_threshold',
    'group_burst_merge_seconds', 'group_burst_max_messages',
    'private_debounce_enabled', 'private_debounce_text_enabled', 'private_debounce_preset',
    'private_debounce_semantic_enabled', 'private_debounce_semantic_mode',
    'private_debounce_min_ms', 'private_debounce_max_ms', 'private_debounce_total_ms',
    'private_debounce_image_enabled', 'private_debounce_image_mode',
    'private_debounce_image_wait_ms', 'multimodal_gate_engine',
    ...Object.keys(DEFAULTS).filter(name => name.startsWith('group_wakeup_') && !GROUP_SCOPE_FIELDS.has(name)),
  ]);
  const entry = {kind, default: value, apply_mode: 'immediate',
    editable_layers: GROUP_SCOPE_FIELDS.has(name) ? ['window']
      : roleShared.has(name) ? ['role', 'window'] : ['window']};
  entry.write_layer = 'window';
  if (LIMITS[name]) [entry.minimum, entry.maximum] = LIMITS[name];
  if (kind === 'probability') Object.assign(entry, {minimum: 0, maximum: 1, decimal_places: 2});
  if (kind === 'weight') entry.decimal_places = 1;
  return [name, entry];
}));

/* This section answers flat (no `sections` wrapper) because it lives on the
   reply route family rather than the config route. */
function status(changes = {}, token = TOKEN) {
  const settings = {...DEFAULTS, ...changes};
  return {
    settings, edit_token: token, revision: 1, configuration_token: 'configuration',
    apply_mode: 'next_sealed_reply', group_id: 'conversation.presentation', scope: 'window',
    layers: ['installation', 'role', 'window'],
    provenance: Object.fromEntries(Object.keys(settings).map(name =>
      [name, {layer: 'window', explicit: true, revision: 1}])),
    fields: FIELDS, recent: [], participation_recent: [], participation_limit: 80,
    tts: {state: 'ready', providers: [{id: 'tts-a', model: 's2.1-pro-free', voice: '示例音色甲'}, {id: 'tts-b'}]},
    private_debounce_semantic_status: {
      onnx: {ready: false, reason: 'model_dir_missing'},
      laya: {ready: true, mode: 'remote', model: 'laya-test-model', reason: 'ready'},
    },
    passive_cadence_status: {
      laya: {ready: true, mode: 'jev', model: 'jev-latest', reason: 'ready'},
      llm: {ready: true, task_kind: 'role.expression.review', task_label: '回复表达复核'},
    },
  };
}

const PREVIEW = {mode: 'offline_preview', parts: ['example'], count: 1, characters: 7,
  minimum_spacing_ms: 0, planned_spacing_ms: 0, part_spacing_ms: [], image_position: 'after_text', instruction: '',
  components: [{speech: '', success_order: ['text'], fallback_order: ['text']}],
  voice: {enabled: false, instruction: ''}};

function harness() {
  const requests = [], store = new Map(), listeners = {}, inner = {}, slots = {};
  const previewInputs = {
    example: {value: '', dataset: {replyPartInput: 'example'}},
    'image-count': {value: '0', valueAsNumber: 0, dataset: {replyPartInput: 'image-count'}},
  };
  const exampleButtons = ['simple', 'complex'].map(replyExample => {
    const classes = new Set(), attributes = {};
    return {dataset: {replyExample}, classes, attributes,
      classList: {toggle(name, enabled) { enabled ? classes.add(name) : classes.delete(name); }},
      setAttribute(name, value) { attributes[name] = value; }};
  });
  const sectionIds = ['segment', 'style', 'cleanup', 'wakeup_direct', 'wakeup_interest', 'wakeup_members',
    'wakeup_cold_group', 'wakeup_fatigue', 'group_continuation', 'group_debounce', 'private_debounce',
    'silence_policy', 'group_air_guard',
    'private_closing', 'group_content_safety',
    'context_image', 'image_narration', 'video_narration', 'file_understanding', 'forwards', 'voice',
    'voice_asmr', 'voice_channels', 'components', 'checks'];
  const sectionTabs = sectionIds.map(id => {
    const tab = {dataset: {wbSection: id}, focus() {}, click() {
      listeners['settings:click']?.({target: {closest: selector => selector === '[data-wb-section]' ? tab : null}});
    }};
    return tab;
  });
  const make = name => {
    const node = {
      dataset: {}, isConnected: true, textContent: '',
      classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
      querySelectorAll: selector => selector === '[data-wb-section]' ? sectionTabs : [], querySelector: () => null,
      scrollIntoView() {},
      addEventListener: (type, handler) => {listeners[name + ':' + type] = handler;},
      removeEventListener: (type, handler) => {
        if (listeners[name + ':' + type] === handler) delete listeners[name + ':' + type];
      },
    };
    Object.defineProperty(node, 'innerHTML', {
      get: () => inner[name] || '',
      set: value => { inner[name] = value; syncSlots(value); },
    });
    return node;
  };
/* Holders are created by the adapter's innerHTML, and the preview section
   resolves through root.querySelector('[data-reply-part="..."]'). */
  const syncSlots = () => {
    for (const part of ['scope', 'settings', 'preview', 'diagnostics']) {
      if (!slots[part]) slots[part] = make(part);
    }
    slots.preview.querySelector = selector => {
      if (selector === '#reply-preview-result') return slots['preview-result'] || (slots['preview-result'] = make('preview-result'));
      const inputMatch = /^\[data-reply-part-input="(.+)"\]$/.exec(selector);
      if (inputMatch) return previewInputs[inputMatch[1]] || null;
      return null;
    };
    slots.preview.querySelectorAll = selector => selector === '[data-reply-example]' ? exampleButtons : [];
  };
  const root = make('root');
  root.querySelectorAll = selector => selector === '[data-wb-section]' ? sectionTabs
    : selector === '[data-reply-example]' ? exampleButtons : [];
  root.querySelector = selector => {
    const match = /^\[data-reply-part="(.+)"\]$/.exec(selector);
    if (match) return slots[match[1]] || null;
    const inputMatch = /^\[data-reply-part-input="(.+)"\]$/.exec(selector);
    if (inputMatch) return previewInputs[inputMatch[1]] || null;
    if (selector === '#reply-preview-result') return slots['preview-result'] || (slots['preview-result'] = make('preview-result'));
    if (selector === '#reply-preview-status') return slots['preview-status'] || (slots['preview-status'] = make('preview-status'));
    return null;
  };
  const sessionStorage = {getItem: key => store.get(key) || null,
    setItem: (key, value) => store.set(key, value), removeItem: key => store.delete(key)};
  const window = {
    addEventListener() {}, removeEventListener() {},
    CompanionProduct: {
      hosted: () => true, role: () => ({reply_api: PREFIX + 'group/reply'}),
      identity: () => ({installation_id: 'inst', operator_id: 'admin'}),
      /* 页面取桥先问 bridgeNow()，没有再 await bridgeFor()。 */
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(window.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      apiGet: (route, body) => new Promise((resolve, reject) =>
        requests.push({method: 'GET', route, body, resolve, reject})),
      apiPost: (route, body) => new Promise((resolve, reject) =>
        requests.push({method: 'POST', route, body, resolve, reject})),
    },
  };
  const sandbox = {window, sessionStorage, crypto: {randomUUID: () => 'save-key'},
    setTimeout, clearTimeout, URLSearchParams, Math, Number, Object, JSON, Array, String};
  vm.runInNewContext(workbench, sandbox);
  vm.runInNewContext(adapter, sandbox);
  return {page: window.CompanionReplyPage, workbench: window.CompanionWorkbench, product: window.CompanionProduct,
    root, slots, requests, store, listeners, previewInputs, exampleButtons,
    get previewHtml() { return inner.preview || ''; }};
}

async function loaded(harnessed, view = 'expression') {
  harnessed.page.mount(harnessed.root, {view});
  await drains();
  assert.equal(harnessed.requests.length, 1, 'mounting reads the settings exactly once');
  harnessed.requests[0].resolve(status());
  await drains();
  return harnessed;
}

const live = harnessed => harnessed.page.state.instance;

test('debounce timing repair uses registered bounds and saves only through the workbench', async () => {
  for (const scope of ['group', 'private']) {
    const h = harness();
    const field = name => `${scope}_debounce_${name}`;
    const original = {[field('min_ms')]: scope === 'group' ? 18000 : 900, [field('max_ms')]: 200, [field('total_ms')]: 500};
    const expected = {
      [field('min_ms')]: 200, [field('max_ms')]: 500, [field('total_ms')]: scope === 'group' ? 15000 : 900,
    };
    h.page.mount(h.root, {view: 'decision'});
    await drains();
    h.requests[0].resolve(status({...original, [field('preset')]: 'custom'}));
    await drains();
    h.page.selectSection(scope + '_debounce');
    assert.match(h.slots.settings.innerHTML, /最短等待（\d+ 毫秒）不能大于最长等待（200 毫秒）/);
    assert.ok(h.slots.settings.innerHTML.includes(`data-reply-debounce-fix="${scope}"`));
    const instance = live(h);
    h.listeners['root:click']({target: {closest: selector => selector === '[data-reply-debounce-fix]'
      ? {dataset: {replyDebounceFix: scope}} : null}});
    assert.deepEqual(Object.fromEntries(Object.keys(expected).map(name => [name, instance.state.draft[name]])), expected);
    assert.doesNotMatch(h.slots.settings.innerHTML, /按顺序修正草稿/);
    assert.equal(instance.dirty(), true);
    assert.equal(h.requests.length, 1);
    const saving = instance.save(false);
    await drains();
    assert.deepEqual(plain(h.requests[1].body.changes), expected);
    h.requests[1].resolve({result: {operation_id: 'debounce-fix', replayed: false},
      status: status({...expected, [field('preset')]: 'custom'}, 'c'.repeat(64))});
    await saving;
    h.page.unmount();
  }
});

test('the settings section reads and saves through the reply route family', async () => {
  const harnessed = harness();
  await loaded(harnessed);
  assert.equal(harnessed.requests[0].route, 'group/reply');
  assert.match(harnessed.root.innerHTML, /日常聊天的表达设置/);
  assert.match(harnessed.root.innerHTML, /语音朗读与消息组件/);
  assert.doesNotMatch(harnessed.root.innerHTML, /普通聊天已使用 AstrBot 核心回复/);
  const instance = live(harnessed);
  instance.state.draft.max_segments = 6;
  assert.ok(harnessed.page.searchEntries().some(item => item.field === 'reply_length_preference'
    && item.section === 'style' && item.aliases.includes('回复长短')));
  instance.state.draft.reply_length_preference = 'concise';
  const saving = instance.save(false);
  await drains();
  assert.equal(harnessed.requests[1].route, 'group/reply/configure');
  assert.deepEqual(plain(harnessed.requests[1].body), {
    operation_key: 'save-key', edit_token: TOKEN,
    changes: {max_segments: 6, reply_length_preference: 'concise'}, reset_to_inherit: [],
  });
  harnessed.requests[1].resolve({result: {operation_id: 'op', replayed: false},
    status: status({max_segments: 6, reply_length_preference: 'concise'}, 'b'.repeat(64))});
  await saving;
  await drains();
  assert.equal(instance.state.base.max_segments, 6);
  assert.equal(instance.state.base.reply_length_preference, 'concise');
  assert.equal(harnessed.store.size, 0);
});

test('legacy all cleanup scope migrates to all three positions before validation', async () => {
  const harnessed = harness();
  harnessed.page.mount(harnessed.root, {view: 'expression'});
  await drains();
  harnessed.requests[0].resolve(status({content_cleanup_scope: 'all'}));
  await drains();
  const instance = live(harnessed);
  const field = instance.state.container.fields.content_cleanup_scope;
  assert.equal(field.input, 'chips');
  assert.equal(field.chipOptions.mode, 'multi');
  assert.deepEqual(plain(field.chipOptions.options), ['leading', 'middle', 'trailing']);
  assert.deepEqual(plain(field.chipOptions.labels), {leading: '句首', middle: '句中', trailing: '句尾'});
  assert.equal(instance.state.base.content_cleanup_scope, 'all');
  assert.equal(instance.state.draft.content_cleanup_scope, 'leading、middle、trailing');
  assert.equal(harnessed.workbench.valid(field, instance.state.draft.content_cleanup_scope), true);
  assert.equal(instance.dirty(), true, 'the legacy value remains as a pending migration');

  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(harnessed.requests[1].body.changes), {content_cleanup_scope: 'leading、middle、trailing'});
  harnessed.requests[1].resolve({result: {operation_id: 'cleanup-scope', replayed: false},
    status: status({content_cleanup_scope: 'leading、middle、trailing'}, 'b'.repeat(64))});
  await saving;
  await drains();
  assert.equal(instance.state.base.content_cleanup_scope, 'leading、middle、trailing');
  assert.equal(instance.state.draft.content_cleanup_scope, 'leading、middle、trailing');
  harnessed.page.unmount();
});

test('prompt style offers free, guided, and constraint modes and saves the role preference', async () => {
  const harnessed = await loaded(harness());
  const instance = live(harnessed);
  const field = instance.state.container.fields.prompt_style_mode;
  assert.equal(instance.state.draft.prompt_style_mode, 'free');
  assert.deepEqual(plain(field.choices), {constraint: '约束', free: '自由', guided: '引导'});
  assert.deepEqual(plain(field.editable), ['role', 'window']);

  instance.state.draft.prompt_style_mode = 'guided';
  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(harnessed.requests[1].body.changes), {prompt_style_mode: 'guided'});
  harnessed.requests[1].resolve({result: {operation_id: 'style-save', replayed: false},
    status: status({prompt_style_mode: 'guided'}, 'c'.repeat(64))});
  await saving;
  await drains();
  assert.equal(instance.state.base.prompt_style_mode, 'guided');
  harnessed.page.unmount();
});

test('group wakeup controls keep the selected group override', async () => {
  const harnessed = await loaded(harness(), 'decision');
  assert.match(harnessed.root.innerHTML, /角色默认供各群继承；选中具体群时编辑本群覆盖/);
  const instance = live(harnessed);
  assert.deepEqual(instance.state.container.fields.group_wakeup_enabled.editable, ['role', 'window']);
  assert.equal(instance.state.container.fields.group_wakeup_enabled.writeLayer, 'window');
  assert.match(harnessed.slots.settings.innerHTML,
    /data-rail="group_wakeup_enabled"[\s\S]*data-layer="window"/);
});

test('a role override can be cleared through the role inheritance control', async () => {
  const overridden = status({style_prompt: '角色自定义表达'});
  overridden.scope = 'role';
  overridden.layers = ['installation', 'role'];
  overridden.fields = {...overridden.fields, style_prompt: {...overridden.fields.style_prompt, write_layer: 'role', editable_layers: ['role', 'window']}};
  overridden.provenance.style_prompt = {layer: 'role', explicit: true, revision: 2};
  overridden.provenance.enabled = {layer: 'installation', explicit: false, revision: 1};
  const harnessed = harness();
  harnessed.page.mount(harnessed.root, {view: 'expression'});
  await drains();
  harnessed.requests[0].resolve(overridden);
  await drains();
  assert.match(harnessed.slots.settings.innerHTML, /data-wb-reset="style_prompt"/);
  assert.doesNotMatch(harnessed.slots.settings.innerHTML, /data-wb-reset="enabled"/);
  const reset = {dataset: {wbReset: 'style_prompt'}};
  harnessed.listeners['settings:click']({target: {closest: selector =>
    selector === '[data-wb-reset]' ? reset : null}});
  const saving = live(harnessed).save(false);
  await drains();
  assert.equal(harnessed.requests[1].route, 'group/reply/configure');
  assert.deepEqual(plain(harnessed.requests[1].body), {
    operation_key: 'save-key', edit_token: TOKEN, changes: {}, reset_to_inherit: ['style_prompt'],
  });
  harnessed.requests[1].resolve({result: {operation_id: 'reset-op', replayed: false},
    status: status({style_prompt: '角色默认表达'}, 'b'.repeat(64))});
  await saving;
});

test('the card is split into labelled groups but keeps one save', async () => {
  const harnessed = harness();
  await loaded(harnessed);
  const instance = live(harnessed);
  /* vm 上下文里的数组与宿主 realm 不同，比较前先过 plain()。 */
  const ids = plain(instance.state.container.groups.map(group => group.id));
  assert.deepEqual(ids, ['segment', 'style', 'cleanup', 'voice', 'voice_render', 'voice_engine',
    'voice_limits', 'voice_primary', 'voice_extra', 'voice_asmr', 'voice_channels', 'components', 'checks']);
  assert.ok(plain(instance.state.container.groups.find(group => group.id === 'voice_engine').fields)
    .includes('voice_provider_id'));
  assert.ok(!ids.some(id => ['wakeup_direct', 'wakeup_interest', 'wakeup_members', 'wakeup_cold_group',
    'wakeup_fatigue', 'silence_policy', 'group_air_guard', 'group_content_safety'].includes(id)));
  assert.deepEqual(Object.keys(plain(instance.state.container.fields.rule_mode.choices)),
    ['words', 'regex', 'sentences', 'paragraphs']);
  assert.equal(instance.state.draft.rule_mode, 'words');
  for (const name of ['style_prompt', 'content_cleanup_enabled', 'content_replacements',
    'component_order', 'reply_quote_enabled', 'reply_mention_speaker_enabled',
    'framework_error_guard_enabled', 'enable_forbidden_word_recall', 'part_gap_ms']) {
    assert.ok(instance.state.container.fields[name], `${name} is available in the editor`);
  }
  assert.equal(instance.state.container.fields.forward_message_adaptation_enabled, undefined);
  /* 段落只是阅读顺序：仍然只有一个 edit_token、一次保存。 */
  assert.equal(instance.state.container.fields.enabled.editable.includes('window'), true);
  assert.equal(instance.state.container.fields.group_tool_profile, undefined);
  assert.equal(instance.state.container.fields.private_tool_profile, undefined);
  assert.equal(instance.state.container.fields.private_tool_groups, undefined);
  assert.ok(plain(instance.state.container.groups.find(group => group.id === 'segment').fields)
    .includes('part_gap_mode'), 'message spacing is part of the segmentation workspace');
  assert.equal(harnessed.page.selectSection('timing'), true, 'the old timing jump resolves to segmentation');
  assert.equal(instance.state.activeGroupId, 'segment');
});

test('segmentation keeps rule choices visible while the legacy rules switch is absent', async () => {
  const harnessed = await loaded(harness());
  const instance = live(harnessed);
  assert.equal(instance.state.draft.rule_mode, 'words');
  assert.equal(instance.state.draft.forward_message_adaptation_enabled, true);
  assert.equal(instance.state.draft.llm_controlled, false);
  assert.equal(instance.state.draft.rules_enabled, true);
  let html = harnessed.slots.settings.innerHTML;
  assert.doesNotMatch(html, /data-wb-row="rules_enabled"|启用规则补充分段/);
  assert.match(html, /value="words" checked><span>词列表<\/span>/);
  assert.match(html, /data-wb-word-list="split_words"/);
  assert.doesNotMatch(html, /data-wb-line-list="split_words"/);
  assert.doesNotMatch(html, /data-wb-row="split_words" hidden/);
  assert.doesNotMatch(html, /data-wb-row="match_width_variants" hidden/);
  assert.match(html, /data-wb-row="rule_regex" hidden/);
  assert.doesNotMatch(html, /data-wb-row="threshold" hidden/);
  assert.doesNotMatch(html, /data-wb-row="min_segment_chars" hidden/);

  const regex = {dataset: {wbField: 'rule_mode'}, tagName: 'INPUT', type: 'radio', value: 'regex',
    closest: () => null};
  harnessed.listeners['settings:input']({type: 'input', target: regex});
  assert.equal(instance.state.draft.rule_mode, 'words', 'radio input does not repaint before change');
  harnessed.listeners['settings:change']({type: 'change', target: regex});
  html = harnessed.slots.settings.innerHTML;
  assert.match(html, /data-wb-row="split_words" hidden/);
  assert.match(html, /data-wb-row="match_width_variants" hidden/);
  assert.doesNotMatch(html, /data-wb-row="rule_regex" hidden/);
});

test('stream delivery mode is editable when model streaming is enabled', async () => {
  const harnessed = await loaded(harness());
  const instance = live(harnessed);
  assert.deepEqual(plain(instance.state.container.fields.streaming_mode.choices),
    {buffered: '收齐后分段发送', incremental: '边生成边分段发送'});
  assert.match(harnessed.slots.settings.innerHTML, /data-wb-row="streaming_mode" hidden/);
  harnessed.listeners['settings:change']({type: 'change', target: {
    dataset: {wbField: 'streaming'}, type: 'checkbox', checked: true, closest: () => null}});
  assert.doesNotMatch(harnessed.slots.settings.innerHTML, /data-wb-row="streaming_mode" hidden/);
  harnessed.listeners['settings:change']({type: 'change', target: {
    dataset: {wbField: 'streaming_mode'}, tagName: 'INPUT', type: 'radio', value: 'incremental', closest: () => null}});
  assert.equal(instance.state.draft.streaming_mode, 'incremental');
  assert.match(harnessed.slots.settings.innerHTML, /边生成边逐条发气泡/);
  assert.match(harnessed.slots.settings.innerHTML, /文字发完后顺手补发/);
  const memberEditor = fs.readFileSync(
    path.resolve(__dirname, '../pages/关系与权限/member-editor.js'),
    'utf8',
  );
  assert.match(memberEditor, /边生成边逐条发气泡/);
  assert.match(memberEditor, /文字发完后顺手补发/);
  const identityBundle = fs.readFileSync(
    path.resolve(__dirname, '../pages/陪伴小屋/workspace-bundles/identity.js'),
    'utf8',
  );
  assert.match(identityBundle, /边生成边逐条发气泡/);
  assert.match(identityBundle, /文字发完后顺手补发/);
});

test('cleanup mode only shows the control used by the selected mode', async () => {
  const harnessed = await loaded(harness());
  const instance = live(harnessed);
  let html = harnessed.slots.settings.innerHTML;
  assert.equal(instance.state.draft.content_cleanup_mode, 'words');
  assert.match(html, /句首/);
  assert.match(html, /句中/);
  assert.match(html, /句尾/);
  assert.doesNotMatch(html, /整段回复/);
  assert.match(html, /data-wb-row="content_cleanup_rule" hidden/);
  assert.doesNotMatch(html, /data-wb-row="content_cleanup_words" hidden/);

  const mode = {dataset: {wbField: 'content_cleanup_mode'}, tagName: 'SELECT', value: 'regex',
    closest: () => null};
  harnessed.listeners['settings:change']({type: 'change', target: mode});
  html = harnessed.slots.settings.innerHTML;
  assert.match(html, /data-wb-row="content_cleanup_rule"/);
  assert.doesNotMatch(html, /data-wb-row="content_cleanup_rule" hidden/);
  assert.match(html, /data-wb-row="content_cleanup_words" hidden/);
});

test('regex and word-list modes both expose editable controls and save their own values', async () => {
  const h = await loaded(harness());
  const instance = live(h);
  const choose = value => h.listeners['settings:change']({type: 'change', target: {
    dataset: {wbField: 'rule_mode'}, tagName: 'INPUT', type: 'radio', value, closest: () => null,
  }});
  choose('regex');
  assert.match(h.slots.settings.innerHTML, /data-wb-row="rule_regex"/);
  assert.doesNotMatch(h.slots.settings.innerHTML, /data-wb-row="rule_regex" hidden/);
  assert.match(h.slots.settings.innerHTML, /data-wb-row="split_words" hidden/);
  assert.match(h.slots.settings.innerHTML, /data-wb-row="match_width_variants" hidden/);
  const regex = {dataset: {wbField: 'rule_regex'}, tagName: 'TEXTAREA', value: '。|！',
    closest: () => null, setAttribute() {}};
  h.listeners['settings:input']({target: regex});
  assert.equal(instance.state.draft.rule_regex, '。|！');

  const regexSave = instance.save(false);
  await drains();
  assert.equal(h.requests[1].body.changes.rule_mode, 'regex');
  assert.equal(h.requests[1].body.changes.rule_regex, '。|！');
  h.requests[1].resolve({result: {operation_id: 'regex-op', replayed: false},
    status: status({rule_mode: 'regex', rule_regex: '。|！'}, 'e'.repeat(64))});
  await regexSave;
  await drains();

  choose('words');
  assert.match(h.slots.settings.innerHTML, /data-wb-word-list="split_words"/);
  assert.doesNotMatch(h.slots.settings.innerHTML, /data-wb-row="split_words" hidden/);
  assert.doesNotMatch(h.slots.settings.innerHTML, /data-wb-row="match_width_variants" hidden/);
  assert.match(h.slots.settings.innerHTML, /data-wb-row="rule_regex" hidden/);
  assert.match(h.slots.settings.innerHTML, /data-wb-word-value="。"/);
  for (const value of ['sentences', 'paragraphs']) {
    choose(value);
    assert.match(h.slots.settings.innerHTML, /data-wb-row="split_words" hidden/);
    assert.match(h.slots.settings.innerHTML, /data-wb-row="match_width_variants" hidden/);
    assert.match(h.slots.settings.innerHTML, /data-wb-row="rule_regex" hidden/);
  }
  h.page.unmount();
});

test('segmentation words use editable chips and save the existing JSON list', async () => {
  const harnessed = await loaded(harness());
  const instance = live(harnessed);
  assert.equal(instance.state.container.fields.split_words.input, 'word-list');
  assert.match(instance.state.container.fields.split_words.help, /回车添加.*换行和空格/);
  assert.match(harnessed.slots.settings.innerHTML, /data-wb-word-list="split_words"/);
  const initialHtml = harnessed.slots.settings.innerHTML;
  const quickLabelIndex = initialHtml.indexOf('class="wb-word-tools-label">常用分段词');
  const quickNewlineIndex = initialHtml.indexOf('data-wb-word-special="newline"');
  assert.ok(quickLabelIndex >= 0 && quickNewlineIndex > quickLabelIndex,
    'newline is grouped under common split words');
  assert.ok(initialHtml.indexOf('data-wb-word-special="space"') > quickLabelIndex,
    'space is grouped under common split words');
  assert.match(harnessed.slots.settings.innerHTML, /data-wb-word-value="。"/);
  const removeNewline = {dataset: {wbWordRemove: 'split_words', wbWordIndex: '6'},
    closest: selector => selector === '[data-wb-word-remove]' ? removeNewline : null};
  harnessed.listeners['settings:click']({target: removeNewline});
  const clickSpecial = special => {
    const button = {dataset: {wbWordSpecial: special, wbWordField: 'split_words'}};
    const target = {closest: selector => selector === '[data-wb-word-special]' ? button : null};
    harnessed.listeners['settings:click']({target});
  };
  clickSpecial('newline');
  clickSpecial('space');
  const input = {value: '，', dataset: {wbWordInput: 'split_words'}, focus() {}};
  const addButton = {dataset: {wbWordAdd: 'split_words'},
    closest: selector => selector === '.wb-field' ? {querySelector: () => input} : null};
  const addTarget = {closest: selector => selector === '[data-wb-word-add]' ? addButton : null};
  harnessed.listeners['settings:click']({target: addTarget});
  assert.deepEqual(plain(JSON.parse(instance.state.draft.split_words)), ['。', '？', '！', '~', '…', '“', '\n', ' ', '，']);

  const saving = instance.save(false);
  await drains();
  assert.equal(harnessed.requests[1].body.changes.split_words, JSON.stringify(['。', '？', '！', '~', '…', '“', '\n', ' ', '，']));
  harnessed.requests[1].resolve({result: {operation_id: 'op', replayed: false},
    status: status({split_words: JSON.stringify(['。', '？', '！', '~', '…', '“', '\n', ' ', '，'])}, 'd'.repeat(64))});
  await saving;
  await drains();
  assert.match(harnessed.slots.settings.innerHTML, /<span>换行<\/span>/);
  assert.match(harnessed.slots.settings.innerHTML, /<span>空格<\/span>/);
});

test('expression modules render only their own navigation and panels after every switch', async () => {
  const h = await loaded(harness());
  const instance = live(h);
  h.page.setExpressionModule('expression-text');
  assert.match(h.slots.scope.innerHTML, /text-hero/);
  assert.match(h.slots.scope.innerHTML, /分段回复已关闭/);
  assert.match(h.slots.scope.innerHTML, /立即预览/);
  let html = h.slots.settings.innerHTML;
  assert.match(html, /data-wb-section="segment"/);
  assert.match(html, /data-wb-section="style"/);
  assert.match(html, /data-wb-section="cleanup"/);
  assert.doesNotMatch(html, /data-wb-section="voice"|data-wb-section="components"|data-wb-section="checks"/);
  assert.doesNotMatch(html, /data-wb-section-panel="voice"|data-wb-section-panel="components"|data-wb-section-panel="checks"/);
  assert.equal(h.page.selectSection('voice'), false, 'hidden modules cannot be selected by a stale jump');

  h.page.setExpressionModule('expression-platform');
  assert.match(h.slots.scope.innerHTML, /消息组件与发送检查/);
  html = h.slots.settings.innerHTML;
  assert.match(html, /data-wb-section="components"/);
  assert.match(html, /data-wb-section="checks"/);
  assert.doesNotMatch(html, /data-wb-section="segment"|data-wb-section="voice"/);
  assert.equal(instance.state.activeGroupId, 'components');
  assert.equal(h.page.selectSection('checks'), true);
  assert.equal(instance.state.activeGroupId, 'checks');

  h.page.setExpressionModule('expression-voice');
  assert.match(h.slots.scope.innerHTML, /voice-hero/);
  assert.match(h.slots.scope.innerHTML, /朗读预览/);
  assert.match(h.slots.scope.innerHTML, /语音朗读已关闭/);
  assert.doesNotMatch(h.slots.scope.innerHTML, /核心回复|历史兼容|群唤醒/);
  html = h.slots.settings.innerHTML;
  for (const id of ['voice', 'voice_render', 'voice_engine', 'voice_limits',
    'voice_primary', 'voice_extra', 'voice_channels']) {
    assert.match(html, new RegExp(`data-wb-group="${id}"`));
  }
  assert.match(html, /data-wb-row="voice_enabled"/);
  assert.match(html, /data-wb-row="voice_private_zh_provider_id"/);
  assert.doesNotMatch(html, /data-wb-section="segment"|data-wb-row="reply_quote_enabled"|data-wb-row="enabled"/);
  h.page.unmount();
});

test('voice hero follows the draft and warns when voice is off', async () => {
  const h = await loaded(harness());
  h.page.setExpressionModule('expression-voice');
  const instance = live(h);
  assert.match(h.slots.scope.innerHTML, /语音朗读已关闭/);
  instance.state.draft.voice_enabled = true;
  instance.state.draft.voice_provider_id = 'tts-a';
  h.listeners['root:input']({target: {dataset: {wbField: 'voice_enabled'}}});
  assert.match(h.slots.scope.innerHTML, /下一轮可能带上朗读/);
  assert.match(h.slots.scope.innerHTML, /tts-a/);
  assert.doesNotMatch(h.slots.scope.innerHTML, /语音朗读已关闭/);
  instance.state.draft.voice_probability = 0;
  h.listeners['root:input']({target: {dataset: {wbField: 'voice_probability'}}});
  assert.match(h.slots.scope.innerHTML, /触发概率为 0/);
  h.page.unmount();
});

test('voice hero surfaces conflict guidance and applies one-click presets', async () => {
  const h = await loaded(harness());
  h.page.setExpressionModule('expression-voice');
  const instance = live(h);
  instance.state.draft.voice_enabled = true;
  instance.state.draft.voice_provider_id = 'tts-a';
  instance.state.draft.voice_probability = 1;

  // 1) plain + partial conflict
  instance.state.draft.voice_generation_mode = 'plain';
  instance.state.draft.voice_conversion_scope = 'partial';
  h.listeners['root:input']({target: {dataset: {wbField: 'voice_conversion_scope'}}});
  assert.match(h.slots.scope.innerHTML, /朗读正文 \+ 部分转语音/);
  assert.match(h.slots.scope.innerHTML, /data-voice-preset="partial_recommended"/);
  h.listeners['root:click']({target: {closest: sel => sel === '[data-voice-preset]' ? {dataset: {voicePreset: 'partial_recommended'}} : null}});
  assert.equal(instance.state.draft.voice_generation_mode, 'model_tag');

  // 2) voice_only + partial conflict
  instance.state.draft.voice_delivery_mode = 'voice_only';
  instance.state.draft.voice_conversion_scope = 'partial';
  h.listeners['root:input']({target: {dataset: {wbField: 'voice_delivery_mode'}}});
  assert.match(h.slots.scope.innerHTML, /仅语音 \+ 部分转语音/);
  assert.match(h.slots.scope.innerHTML, /data-voice-preset="voice_only_full"/);
  h.listeners['root:click']({target: {closest: sel => sel === '[data-voice-preset]' ? {dataset: {voicePreset: 'voice_only_full'}} : null}});
  assert.equal(instance.state.draft.voice_conversion_scope, 'full');

  // 3) voice_only + whole + segmented conflict
  instance.state.draft.enabled = true;
  instance.state.draft.voice_segment_mode = 'whole';
  h.listeners['root:input']({target: {dataset: {wbField: 'voice_segment_mode'}}});
  assert.match(h.slots.scope.innerHTML, /整段回复/);
  assert.match(h.slots.scope.innerHTML, /data-voice-preset="voice_only_segmented"/);
  h.listeners['root:click']({target: {closest: sel => sel === '[data-voice-preset]' ? {dataset: {voicePreset: 'voice_only_segmented'}} : null}});
  assert.equal(instance.state.draft.voice_segment_mode, 'each');

  // 4) voice_max_speech_chars > 600 gentle tip (default is 1800)
  assert.match(h.slots.scope.innerHTML, /1800 字/);
  h.page.unmount();
});

test('voice channel overrides are reachable and save from the voice module', async () => {
  const h = await loaded(harness());
  h.page.setExpressionModule('expression-voice');
  assert.equal(h.page.selectSection('voice_channels'), true);
  const instance = live(h);
  assert.ok(['voice', 'voice_channels'].includes(instance.state.activeGroupId));
  const overrides = ['voice_private_zh_provider_id', 'voice_private_ja_provider_id',
    'voice_private_en_provider_id', 'voice_group_zh_provider_id',
    'voice_group_ja_provider_id', 'voice_group_en_provider_id'];
  for (const name of overrides) {
    assert.ok(instance.state.container.fields[name], `${name} is editable`);
    assert.match(h.slots.settings.innerHTML, new RegExp(`data-wb-field="${name}"`));
    instance.state.draft[name] = 'tts-a';
  }
  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes),
    Object.fromEntries(overrides.map(name => [name, 'tts-a'])));
  h.requests[1].resolve({result: {operation_id: 'voice-channels', replayed: false},
    status: status(Object.fromEntries(overrides.map(name => [name, 'tts-a'])), 'f'.repeat(64))});
  await saving;
  await drains();
  assert.equal(instance.state.base.voice_private_ja_provider_id, 'tts-a');
  h.page.unmount();
});

test('expression voice hides segmentation preview and cancels its pending refresh', async () => {
  const h = await loaded(harness());
  h.page.setExpressionModule('expression-voice');
  assert.equal(h.slots.preview.hidden, true);
  await wait(300);
  assert.equal(h.requests.length, 1, 'the voice tab does not request a segmentation preview');

  h.page.setExpressionModule('expression-text');
  assert.equal(h.slots.preview.hidden, false);
  assert.match(h.slots.preview.innerHTML, /分段效果预览/);
  h.page.unmount();
});

test('word-list chips add and remove entries while saving the existing wire format', async () => {
  const harnessed = await loaded(harness());
  const instance = live(harnessed);
  for (const name of ['content_cleanup_words', 'recall_forbidden_words']) {
    assert.equal(instance.state.container.fields[name].input, 'word-list', name + ' uses the list editor');
    assert.doesNotMatch(instance.state.container.fields[name].help, /JSON/i);
  }
  const decision = await loaded(harness(), 'decision');
  for (const name of ['group_wakeup_direct_words', 'group_wakeup_context_words',
    'group_wakeup_interest_keywords', 'group_wakeup_primary_member_ids', 'group_wakeup_owner_direct_words']) {
    assert.equal(live(decision).state.container.fields[name].input, 'word-list', name + ' uses the list editor');
  }
  const original = JSON.parse(instance.state.draft.content_cleanup_words);
  const input = {value: '♪', dataset: {wbWordInput: 'content_cleanup_words'}, focus() {}};
  const addButton = {dataset: {wbWordAdd: 'content_cleanup_words'},
    closest: selector => selector === '.wb-field' ? {querySelector: () => input} : null};
  const addTarget = {closest: selector => selector === '[data-wb-word-add]' ? addButton : null};
  harnessed.listeners['settings:click']({target: addTarget});
  assert.deepEqual(plain(JSON.parse(instance.state.draft.content_cleanup_words)), [...original, '♪']);

  const saving = instance.save(false);
  await drains();
  assert.equal(harnessed.requests[1].body.changes.content_cleanup_words, JSON.stringify([...original, '♪']));
  harnessed.requests[1].resolve({result: {operation_id: 'op', replayed: false},
    status: status({content_cleanup_words: JSON.stringify([...original, '♪'])}, 'd'.repeat(64))});
  await saving;
  await drains();

  const removeButton = {dataset: {wbWordRemove: 'content_cleanup_words', wbWordIndex: String(original.length)}};
  const removeTarget = {closest: selector => selector === '[data-wb-word-remove]' ? removeButton : null};
  harnessed.listeners['settings:click']({target: removeTarget});
  assert.deepEqual(plain(JSON.parse(instance.state.draft.content_cleanup_words)), original);
});

test('the registered newline default of the file formats opens as entries and saves clean', async () => {
  /* 后端注册默认值是多行文本（companion_v2/conversation/media/understanding.py），
     不是 JSON 数组。编辑器只认 JSON 的话这里会读成 0 个词条、valid=false，
     整张「文件理解」卡连保存都会被拦。 */
  const registered = '文本\nPDF\nWord（DOCX）\nExcel（XLSX）\nPowerPoint（PPTX）';
  const expected = ['文本', 'PDF', 'Word（DOCX）', 'Excel（XLSX）', 'PowerPoint（PPTX）'];
  const harnessed = harness();
  harnessed.page.mount(harnessed.root, {view: 'perception', perceptionModule: 'file'});
  await drains();
  harnessed.requests[0].resolve(status({file_understanding_format_groups: registered}));
  await drains();
  const instance = live(harnessed);
  const field = instance.state.container.fields.file_understanding_format_groups;
  assert.equal(field.input, 'word-list');
  assert.equal(harnessed.workbench.valid(field, instance.state.draft.file_understanding_format_groups),
    true, 'the registered default must parse into entries the editor can validate');
  assert.deepEqual(plain(JSON.parse(instance.state.draft.file_understanding_format_groups)), expected);
  assert.deepEqual(plain(JSON.parse(instance.state.base.file_understanding_format_groups)), expected);
  assert.equal(instance.dirty(), false, 'reading the backend default is not a pending edit');
  assert.match(harnessed.slots.settings.innerHTML,
    /data-wb-word-list="file_understanding_format_groups"/);

  /* 快捷添加从同一份归一化结果起手：删一项再点「文本」加回来，仍是 5 类而不是 1 类。 */
  const removeFirst = {dataset: {wbWordRemove: 'file_understanding_format_groups', wbWordIndex: '0'}};
  harnessed.listeners['settings:click']({target: {closest: selector =>
    selector === '[data-wb-word-remove]' ? removeFirst : null}});
  assert.deepEqual(plain(JSON.parse(instance.state.draft.file_understanding_format_groups)),
    expected.slice(1));
  const quickAdd = {dataset: {wbWordValue: '文本', wbWordField: 'file_understanding_format_groups'}};
  harnessed.listeners['settings:click']({target: {closest: selector =>
    selector === '[data-wb-word-value]' ? quickAdd : null}});
  assert.deepEqual(plain(JSON.parse(instance.state.draft.file_understanding_format_groups)),
    [...expected.slice(1), '文本']);

  /* 只改同段的其他开关：默认的换行串不能被当成新改动重发。 */
  instance.state.draft.file_understanding_format_groups =
    instance.state.base.file_understanding_format_groups;
  instance.state.draft.file_understanding_enabled = true;
  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(harnessed.requests[1].body.changes), {file_understanding_enabled: true});
  harnessed.requests[1].resolve({result: {operation_id: 'word-list', replayed: false},
    status: status({file_understanding_format_groups: registered,
      file_understanding_enabled: true}, 'f'.repeat(64))});
  await saving;
  await drains();
  assert.equal(instance.dirty(), false);
  harnessed.page.unmount();
});

test('replacement pairs and component order are edited without JSON controls', async () => {
  const harnessed = await loaded(harness());
  const instance = live(harnessed);
  const settings = harnessed.slots.settings;
  const from = {value: '旧称', focus() {}};
  const to = {value: '新称', focus() {}};
  const form = {querySelector: selector => selector === '[data-wb-replacement-from]' ? from
    : selector === '[data-wb-replacement-to]' ? to : null};
  settings.querySelector = selector => selector === '[data-wb-replacement-form="content_replacements"]'
    ? form : null;

  assert.equal(instance.state.container.fields.content_replacements.input, 'replacement-list');
  assert.equal(instance.state.container.fields.component_order.input, 'order-list');
  assert.match(settings.innerHTML, /data-wb-replacement-form="content_replacements"/);
  assert.match(settings.innerHTML, /data-wb-order-start="component_order"/);
  assert.doesNotMatch(settings.innerHTML, /<textarea data-wb-field="content_replacements"/);
  assert.match(instance.state.container.fields.content_replacements.help, /逐项填写原词和替换文本/);

  const addPair = {dataset: {wbReplacementAdd: 'content_replacements'}};
  harnessed.listeners['settings:click']({target: {closest: selector =>
    selector === '[data-wb-replacement-add]' ? addPair : null}});
  assert.deepEqual(plain(JSON.parse(instance.state.draft.content_replacements)), [{from: '旧称', to: '新称'}]);
  assert.match(settings.innerHTML, /旧称/);
  assert.match(settings.innerHTML, /新称/);

  const startOrder = {dataset: {wbOrderStart: 'component_order'}};
  harnessed.listeners['settings:click']({target: {closest: selector =>
    selector === '[data-wb-order-start]' ? startOrder : null}});
  const originalOrder = ['voice', 'at', 'text', 'face', 'image'];
  assert.deepEqual(plain(JSON.parse(instance.state.draft.component_order)), originalOrder);
  const moveUp = {dataset: {wbOrderMove: 'up', wbOrderIndex: '2'}};
  harnessed.listeners['settings:click']({target: {closest: selector =>
    selector === '[data-wb-order-move]' ? moveUp : null}});
  assert.deepEqual(plain(JSON.parse(instance.state.draft.component_order)),
    ['voice', 'text', 'at', 'face', 'image']);
  const natural = {dataset: {wbOrderNatural: 'component_order'}};
  harnessed.listeners['settings:click']({target: {closest: selector =>
    selector === '[data-wb-order-natural]' ? natural : null}});
  assert.deepEqual(plain(JSON.parse(instance.state.draft.component_order)), []);
});

test('reply expression, perception, and decision settings partition every field exactly once', async () => {
  const expressionHarness = await loaded(harness());
  const expression = plain(live(expressionHarness).state.container.groups.flatMap(group => group.fields));
  const decisionHarness = await loaded(harness(), 'decision');
  const decisionState = live(decisionHarness).state.container;
  const decision = plain(decisionState.groups.flatMap(group => group.fields));
  assert.ok(decision.includes('group_tool_profile'));
  assert.ok(decision.includes('private_tool_profile'));
  assert.ok(decision.includes('private_tool_groups'));
  assert.deepEqual(plain(decisionState.fields.group_tool_profile.choices),
    {full: '完整工具', standard: '常用工具', lean: '精简工具'});
  assert.deepEqual(plain(decisionState.fields.private_tool_profile.choices),
    {full: '完整工具', lean: '精简工具', custom: '按组自选', none: '关闭陪伴工具'});
  assert.equal(decisionState.fields.private_tool_groups.input, 'chips');
  assert.deepEqual(plain(decisionState.fields.private_tool_groups.chipOptions.options),
    ['agenda', 'calendar', 'memory', 'records', 'interaction', 'media', 'diagnostics', 'relay', 'extensions']);
  assert.deepEqual(plain(decisionState.groups.map(group => group.id)),
    ['wakeup_direct', 'wakeup_interest', 'wakeup_members', 'wakeup_cold_group', 'wakeup_fatigue',
      'group_continuation', 'group_debounce', 'private_debounce', 'silence_policy', 'group_air_guard', 'private_closing', 'group_content_safety']);
  const perceptionHarness = await loaded(harness(), 'perception');
  const perceptionState = live(perceptionHarness).state.container;
  const perception = plain(perceptionState.groups.flatMap(group => group.fields));
  const exposed = [...expression, ...perception, ...decision];
  assert.equal(exposed.length, new Set(exposed).size, 'a setting must not be duplicated across modules');
  assert.deepEqual([...exposed].sort(), Object.keys(DEFAULTS)
    .filter(name => name !== 'rules_enabled' && name !== 'file_understanding_formats'
      && name !== 'private_debounce_semantic_enabled').sort());
  assert.deepEqual(plain(perceptionState.groups.map(group => group.id)),
    ['media_permissions', 'context_image', 'image_narration', 'video_narration', 'file_understanding', 'forwards']);
  assert.deepEqual(perception, ['image_understanding_private_enabled', 'image_understanding_group_enabled',
    'video_understanding_private_enabled', 'video_understanding_group_enabled',
    'file_understanding_private_enabled', 'file_understanding_group_enabled',
    'enable_context_image_captioning', 'context_image_caption_max_items', 'enable_private_image_self_recognition',
    'enable_private_image_vision_cache',
    'private_image_vision_cache_max_items', 'private_image_vision_custom_prompt',
    'private_image_vision_max_chars', 'private_image_vision_wait_seconds',
    'private_image_provider_failure_cooldown_seconds',
    'video_understanding_enabled', 'video_understanding_target_mb',
    'video_understanding_max_duration_seconds', 'video_understanding_oversize_action',
    'video_understanding_quoted_enabled', 'video_understanding_qa_enabled',
    'video_understanding_max_chars', 'video_understanding_wait_seconds',
    'video_understanding_prompt',
    'file_understanding_enabled',
    'file_understanding_format_groups', 'file_understanding_max_size_mb',
    'file_understanding_max_chars', 'file_understanding_timeout_seconds', 'file_understanding_prompt',
    'forward_message_adaptation_enabled']);
  assert.equal(perceptionHarness.page.selectSection('segment'), false);
  assert.equal(perceptionHarness.page.selectSection('context_image'), true);
  assert.equal(perceptionHarness.page.selectSection('forwards'), true);
  perceptionHarness.page.unmount();
});

test('expression view edits segmentation without the reply diagnostics panel', async () => {
  const harnessed = await loaded(harness(), 'expression');
  assert.match(harnessed.root.innerHTML, /data-reply-part="settings"/);
  assert.doesNotMatch(harnessed.root.innerHTML, /data-reply-part="diagnostics"/);
  assert.match(harnessed.root.innerHTML, /data-reply-part="preview"/);
  harnessed.page.unmount();
});

test('decision view edits the same reply route and omits expression-only tools', async () => {
  const harnessed = await loaded(harness(), 'decision');
  assert.equal(harnessed.requests[0].route, 'group/reply');
  assert.match(harnessed.root.innerHTML, /data-reply-part="settings"/);
  assert.doesNotMatch(harnessed.root.innerHTML, /data-reply-part="preview"/);
  assert.match(harnessed.root.innerHTML, /data-reply-part="diagnostics"/);
  assert.equal(harnessed.page.selectSection('voice'), false);
  const instance = live(harnessed);
  instance.state.draft.group_wakeup_enabled = false;
  const saving = instance.save(false);
  await drains();
  assert.equal(harnessed.requests[1].route, 'group/reply/configure');
  assert.deepEqual(plain(harnessed.requests[1].body.changes), {group_wakeup_enabled: false});
  harnessed.requests[1].resolve({result: {operation_id: 'decision-save', replayed: false},
    status: status({group_wakeup_enabled: false}, 'e'.repeat(64))});
  await saving;
  await drains();
  harnessed.page.unmount();
});

test('decision tempo exposes and saves the follow-up fuse settings', async () => {
  const h = await loaded(harness(), 'decision');
  assert.equal(h.page.selectSection('group_continuation'), true);
  assert.match(h.slots.settings.innerHTML, /连续对话与熔断/);
  assert.match(h.slots.settings.innerHTML, /每次唤醒最多自动续接轮数/);
  const instance = live(h);
  instance.state.draft.group_conversation_followup_max_turns = 2;
  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {group_conversation_followup_max_turns: 2});
  h.requests[1].resolve({result: {operation_id: 'followup-save', replayed: false},
    status: status({group_conversation_followup_max_turns: 2}, 'e'.repeat(64))});
  await saving;
  h.page.unmount();
});

test('decision safety exposes silence policy masters and the private closing detail', async () => {
  const h = await loaded(harness(), 'decision');
  assert.equal(h.page.selectSection('silence_policy'), true);
  assert.match(h.slots.settings.innerHTML, /沉默策略/);
  assert.match(h.slots.settings.innerHTML, /启用私聊收尾沉默/);
  assert.match(h.slots.settings.innerHTML, /启用撤回沉默/);
  const instance = live(h);
  for (const name of ['recall_silence_enabled', 'private_closing_guard_enabled',
    'group_air_guard_enabled']) {
    assert.ok(instance.state.container.fields[name], `${name} is available in the decision editor`);
  }
  assert.deepEqual(plain(instance.state.container.fields.private_closing_guard_enabled.editable),
    ['role', 'window']);
  assert.equal(h.page.selectSection('private_closing'), true);
  assert.match(h.slots.settings.innerHTML, /私聊收尾 · 细则/);
  assert.equal(instance.state.container.fields.private_closing_guard_window_seconds.minimum, 60);
  assert.equal(instance.state.container.fields.private_closing_guard_window_seconds.maximum, 7200);
  instance.state.draft.private_closing_guard_window_seconds = 600;
  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {private_closing_guard_window_seconds: 600});
  h.requests[1].resolve({result: {operation_id: 'closing-save', replayed: false},
    status: status({private_closing_guard_window_seconds: 600}, 'f'.repeat(64))});
  await saving;
  h.page.unmount();
});

test('decision tempo exposes private debounce as a role preference', async () => {
  const h = await loaded(harness(), 'decision');
  assert.equal(h.page.selectSection('private_debounce'), true);
  assert.match(h.slots.settings.innerHTML, /私聊节奏 · 连续输入/);
  assert.match(h.slots.settings.innerHTML, /启用私聊连续输入防抖/);
  const instance = live(h);
  for (const name of ['private_debounce_enabled', 'private_debounce_min_ms',
    'private_debounce_max_ms', 'private_debounce_total_ms']) {
    assert.ok(instance.state.container.fields[name], `${name} is available in the decision editor`);
  }
  assert.deepEqual(plain(instance.state.container.fields.private_debounce_enabled.editable),
    ['role', 'window']);
  assert.equal(instance.state.container.fields.private_debounce_min_ms.minimum, 10);
  assert.equal(instance.state.container.fields.private_debounce_max_ms.maximum, 120000);
  assert.equal(instance.state.container.fields.private_debounce_total_ms.maximum, 120000);
  instance.state.draft.private_debounce_min_ms = 2000;
  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {private_debounce_min_ms: 2000});
  h.requests[1].resolve({result: {operation_id: 'debounce-save', replayed: false},
    status: status({private_debounce_min_ms: 2000}, 'e'.repeat(64))});
  await saving;
  h.page.unmount();
});

test('the expression page leaves image and forward understanding to the understanding page', async () => {
  const harnessed = await loaded(harness());
  assert.equal(harnessed.page.selectSection('voice'), true);
  assert.equal(live(harnessed).state.activeGroupId, 'voice');
  assert.equal(harnessed.page.selectSection('context_image'), false);
  assert.equal(harnessed.page.selectSection('image_narration'), false);
  assert.equal(harnessed.page.selectSection('forwards'), false);
  assert.equal(harnessed.page.selectSection('components'), true);
  assert.equal(live(harnessed).state.activeGroupId, 'components');
  assert.equal(harnessed.page.selectSection('unknown'), false);
});

test('a voice tab can select its TTS section before settings finish loading', async () => {
  const h = harness();
  const diversitySwitch = h.page.searchEntries().find(item => item.field === 'enable_humanized_expression');
  const diversityPrompt = h.page.searchEntries().find(item => item.field === 'humanized_expression_prompt');
  assert.equal(diversitySwitch.label, '追加拟人表达提示');
  assert.match(diversitySwitch.help, /与所选风格叠加/);
  assert.match(diversitySwitch.help, /自由模式下关闭即可移除/);
  assert.equal(diversityPrompt.label, '额外表达提示正文');
  assert.match(diversityPrompt.help, /约束模式使用此正文/);
  assert.match(diversityPrompt.help, /自由或引导模式也会额外注入/);
  h.page.mount(h.root, {view: 'expression'});
  await drains();
  assert.equal(h.page.selectSection('voice'), true);
  h.requests[0].resolve(status());
  await drains();
  assert.equal(live(h).state.activeGroupId, 'voice');
  h.page.selectSection('components');
  live(h).attach();
  assert.equal(live(h).state.activeGroupId, 'components', 'a later redraw keeps the user selection');
  h.page.unmount();
});

test('the perception view edits image, native video and file understanding without reply preview or diagnostics', async () => {
  const harnessed = await loaded(harness(), 'perception');
  assert.equal(harnessed.requests[0].route, 'group/reply');
  assert.match(harnessed.root.innerHTML, /data-reply-part="settings"/);
  assert.match(harnessed.root.innerHTML, /普通聊天的视频已由本插件原生理解/);
  assert.match(harnessed.root.innerHTML, /不依赖外部视频插件/);
  assert.doesNotMatch(harnessed.root.innerHTML, /data-reply-part="preview"|data-reply-part="diagnostics"/);
  const instance = live(harnessed);
  assert.deepEqual(plain(instance.state.container.order),
    ['image_understanding_private_enabled', 'image_understanding_group_enabled',
      'video_understanding_private_enabled', 'video_understanding_group_enabled',
      'file_understanding_private_enabled', 'file_understanding_group_enabled',
      'enable_context_image_captioning', 'context_image_caption_max_items',
      'enable_private_image_self_recognition', 'enable_private_image_vision_cache',
      'private_image_vision_cache_max_items', 'private_image_vision_custom_prompt',
      'private_image_vision_max_chars', 'private_image_vision_wait_seconds',
      'private_image_provider_failure_cooldown_seconds',
      'video_understanding_enabled', 'video_understanding_target_mb',
      'video_understanding_max_duration_seconds', 'video_understanding_oversize_action',
      'video_understanding_quoted_enabled', 'video_understanding_qa_enabled',
      'video_understanding_max_chars', 'video_understanding_wait_seconds',
      'video_understanding_prompt',
      'file_understanding_enabled',
      'file_understanding_format_groups', 'file_understanding_max_size_mb',
      'file_understanding_max_chars', 'file_understanding_timeout_seconds', 'file_understanding_prompt',
      'forward_message_adaptation_enabled']);
  assert.equal(harnessed.page.selectSection('image_narration'), true);
  assert.equal(harnessed.page.selectSection('video_narration'), true);
  assert.match(harnessed.slots.settings.innerHTML, /压缩目标上限（MB）/);
  assert.match(harnessed.slots.settings.innerHTML, /处理引用消息中的视频/);
  assert.equal(harnessed.page.selectSection('file_understanding'), true);
  assert.equal(live(harnessed).state.container.fields.file_understanding_format_groups.listPolicy.minItems, 1);
  assert.equal(live(harnessed).state.container.fields.file_understanding_format_groups.listPolicy.quickAddLabel, '支持格式');
  assert.match(harnessed.slots.settings.innerHTML, /支持格式/);
  assert.equal(harnessed.page.selectSection('forwards'), true);
  harnessed.page.unmount();
});

test('expression D1-D6 links reach current settings owners', () => {
  for (const id of ['expression-text', 'expression-voice', 'expression-reaction',
    'expression-platform', 'expression-timing', 'expression-group']) assert.ok(appPage.includes(id), `missing ${id}`);
  for (const id of ['voice', 'components', 'checks', 'timing']) {
    assert.ok(appPage.includes(`data-reply-section="${id}"`) || appPage.includes(`'${id}'`), `missing reply route ${id}`);
  }
  assert.ok(appPage.includes('data-expression-life-tab="${tab}"'));
  assert.ok(appPage.includes("navigate('life',el.dataset.expressionLifeTab)"));
  assert.ok(appPage.includes('settingsJump('));
});

test('expression voice tab hosts the shared reply editor with only TTS settings visible', () => {
  const expressionCss = fs.readFileSync(path.resolve(__dirname, PAGE + 'expression-config.css'), 'utf8');
  const narrowExpressionLayouts = expressionCss.match(/@container expression-modules \(max-width:760px\)\s*\{([\s\S]*?)\n\}/)?.[1] || '';
  assert.ok(appPage.includes('id="expressionVoiceReplyHost"'));
  assert.ok(appPage.includes('function syncExpressionReplyWorkspace'));
  assert.ok(appPage.includes('voiceHost.append(reply)'));
  assert.ok(appPage.includes('syncExpressionReplyWorkspace(expressionModule)'));
  assert.ok(appPage.includes("voice:'expression-voice'"));
  assert.ok(appPage.includes("text:'expression-text'"));
  assert.ok(appPage.includes('activateExpressionModule(module)'));
  assert.ok(adapter.includes('setVisibleGroups'));
  assert.ok(expressionCss.includes('expression-platform-focus .wb-section-sidebar{display:block}'));
  assert.ok(expressionCss.includes('#replyWorkspace.expression-voice-focus>[data-reply-part="preview"]{display:none}'));
  assert.match(expressionCss, /container-name:expression-modules;container-type:inline-size/);
  assert.match(narrowExpressionLayouts, /\.expression-module-nav\{display:flex;flex-wrap:nowrap;overflow-x:auto;/);
  assert.match(narrowExpressionLayouts, /\.expression-module-nav button\{[^}]*min-height:44px/);
  assert.match(narrowExpressionLayouts, /\.expression-platform-workspace\{grid-template-columns:minmax\(0,1fr\)\}/);
  assert.match(narrowExpressionLayouts, /\.semantic-providers\{grid-template-columns:minmax\(0,1fr\)\}/);
  for (const field of ['voice_trigger_mode', 'voice_provider_id', 'voice_delivery_mode',
    'voice_private_ja_provider_id', 'voice_group_ja_provider_id']) {
    assert.ok(adapter.includes(field), `missing TTS setting ${field}`);
  }
  assert.match(adapter, /私聊 \/ 群聊覆盖/);
});

test('the TTS provider catalog comes from the read result, not a page-local list', async () => {
  const harnessed = harness();
  await loaded(harnessed);
  const item = live(harnessed).state.container.fields.voice_provider_id;
  const entries = item.catalog();
  assert.equal(entries[''], '跟随 AstrBot');
  assert.deepEqual(Object.keys(entries).filter(Boolean).sort(), ['tts-a', 'tts-b']);
  assert.equal(entries['tts-a'], 'tts-a · s2.1-pro-free · 示例音色甲');
  const zh = live(harnessed).state.container.fields.voice_zh_provider_id.catalog();
  assert.equal(zh[''], '使用通用扩展');
});

test('offline preview submits the current draft and renders the result', async () => {
  const harnessed = harness();
  await loaded(harnessed);
  const instance = live(harnessed);
  instance.state.draft.max_segments = 3;
  harnessed.listeners['root:click']({target: {closest: () => ({dataset: {replyAction: 'preview'}})}});
  await drains();
  const request = harnessed.requests[1];
  /* 预览按 app 相对路径发（桥接也接受），设置卡则用完整地址。 */
  assert.equal(request.route, 'group/reply/preview');
  assert.equal(request.body.settings.max_segments, 3, 'preview must use the draft, not the saved values');
  assert.equal(request.body.image_count, 0);
  request.resolve(PREVIEW);
  await drains();
  assert.match(harnessed.slots['preview-result'].innerHTML, /预览结果/);
  assert.match(harnessed.slots['preview-status'].textContent, /使用当前窗口的设置草稿/);
});

test('preview identifies components that this private session will not send', async () => {
  const harnessed = await loaded(harness());
  harnessed.listeners['root:click']({target: {closest: () => ({dataset: {replyAction: 'preview'}})}});
  await drains();
  harnessed.requests[1].resolve({...PREVIEW,
    quote: {enabled: true, group_enabled: true, first_part_only: true, skip_chars: 0,
      mention_speaker: true},
    voice: {enabled: false, provider_id: '', instruction: ''}});
  await drains();
  const html = harnessed.slots['preview-result'].innerHTML;
  assert.match(html, /预览会话：私聊/);
  assert.match(html, /引用：私聊不发送/);
  assert.match(html, /@：私聊不发送/);
  assert.match(html, /语音位置：未启用 · 按请求插入/);
  const sequence = html.match(/aria-label="发送顺序">([\s\S]*?)<\/div>/)[1];
  assert.match(sequence, /引用 · 私聊不发送/);
  assert.match(sequence, /@ · 私聊不发送/);
  assert.match(sequence, /语音 · 未启用 · 按请求插入/);
  assert.doesNotMatch(sequence, /引用 · 固定第一段/);
  harnessed.page.unmount();
});

test('offline preview shows each segment component plan and its attachment rules', async () => {
  const harnessed = await loaded(harness());
  harnessed.listeners['root:click']({target: {closest: selector =>
    selector === '[data-reply-preview-session]' ? {dataset: {replyPreviewSession: 'group'}} : null}});
  harnessed.listeners['root:click']({target: {closest: () => ({dataset: {replyAction: 'preview'}})}});
  await drains();
  harnessed.requests[1].resolve({...PREVIEW, parts: ['看这条 https://example.com/notes', '带图的末段'], count: 2,
    image_count: 2, quote: {enabled: true, group_enabled: true, first_part_only: true,
      skip_chars: 8, mention_speaker: true}, component_order: ['face'], image_position: 'after_text',
    components: [
      {speech: '第一段朗读', success_order: ['voice'], fallback_order: ['text'], text_hidden: true},
      {speech: '末段朗读', success_order: ['voice', 'image'], fallback_order: ['text', 'image'], text_hidden: true},
    ], voice: {enabled: true, provider_id: 'tts-a', instruction: ''}});
  await drains();
  const html = harnessed.slots['preview-result'].innerHTML;
  assert.match(html, /朗读成功/);
  assert.match(html, /未触发或合成失败/);
  assert.match(html, /文字由语音替代/);
  assert.match(html, /图片/);
  assert.match(html, /引用 · 固定第一段/);
  assert.match(html, /@ · 跟随第一段/);
  assert.match(html, /平台表情 · 跟随第一段/);
  assert.match(html, /2 张图片 · 文字后/);
  assert.match(html, /语音 · 按请求插入/);
  assert.match(html, /网址保护 · 链接整段保留/);
  assert.match(html, /组件挂载 · 预览模拟/);
  assert.match(html, /预览会话：群聊/);
  assert.match(html, /reply-preview-position-arrow/);
  const sequences = [...html.matchAll(/aria-label="发送顺序">([\s\S]*?)<\/div>/g)]
    .map(match => match[1]);
  assert.equal(sequences.length, 2);
  const firstSequence = sequences[0];
  for (const [before, after] of [['引用 · 固定第一段', '平台表情 · 跟随第一段'],
    ['平台表情 · 跟随第一段', '语音 · 按请求插入'],
    ['语音 · 按请求插入', '@ · 跟随第一段']]) {
    assert.ok(firstSequence.indexOf(before) < firstSequence.indexOf(after),
      `${before} should precede ${after}: ${firstSequence}`);
  }
  assert.ok(sequences[1].indexOf('语音 · 按请求插入') < sequences[1].indexOf('2 张图片 · 文字后'),
    'the successful voice part should place its image after the voice');

  const positionInput = (key, value) => harnessed.listeners['root:input']({target: {
    dataset: {replyPreviewOption: key}, value,
  }});
  positionInput('image', 'first');
  positionInput('mention', 'each');
  positionInput('reaction', 'last');
  positionInput('voice', 'before');
  positionInput('media', 'last');
  const moved = harnessed.previewHtml;
  assert.match(moved, /2 张图片 · 文字后/);
  assert.equal((moved.match(/@ · 每一段/g) || []).length, 2);
  assert.match(moved, /平台表情 · 跟随末段/);
  assert.match(moved, /语音 · 文字前/);
  assert.match(moved, /表情包\/附件：跟随末段/);
  assert.match(moved, /表情包\/附件 · 跟随末段/);
  assert.doesNotMatch(moved, /分段回复后单独发送/);
  assert.equal(harnessed.requests.length, 2, 'preview placement controls only re-render local results');
  positionInput('media', 'single');
  const independent = harnessed.previewHtml;
  assert.match(independent, /表情包\/附件/);
  assert.match(independent, /分段回复后单独发送 · 预览模拟/);
  harnessed.page.unmount();
});

test('the first preview runs automatically with the simple example', async () => {
  const harnessed = await loaded(harness());
  assert.match(harnessed.previewHtml, /data-reply-example="simple" aria-pressed="true"/);
  assert.match(harnessed.previewHtml, /data-reply-example="complex" aria-pressed="false"/);
  assert.match(harnessed.previewHtml, /data-reply-example="marker" aria-pressed="false"/);
  await wait(300);
  assert.equal(harnessed.requests.length, 2);
  assert.equal(harnessed.requests[1].route, 'group/reply/preview');
  assert.match(harnessed.requests[1].body.text, /玻璃上都是细细的水线/);
  assert.equal(harnessed.requests[1].body.settings.enabled, false);
  harnessed.requests[1].resolve(PREVIEW);
  await drains();
  assert.match(harnessed.slots['preview-result'].innerHTML, /预览结果/);
  harnessed.page.unmount();
});

test('editing a draft field schedules an offline preview with the updated value', async () => {
  const harnessed = await loaded(harness());
  const control = {dataset: {wbField: 'max_segments'}, tagName: 'INPUT', valueAsNumber: 3,
    closest: () => null, setAttribute() {}};
  harnessed.listeners['settings:input']({target: control});
  harnessed.listeners['root:input']({target: control});
  await wait(300);
  assert.equal(harnessed.requests.length, 2);
  assert.equal(harnessed.requests[1].body.settings.max_segments, 3);
  harnessed.requests[1].resolve(PREVIEW);
  await drains();
  harnessed.page.unmount();
});

test('the complex example button previews through the V2 offline endpoint', async () => {
  const harnessed = await loaded(harness());
  const button = harnessed.exampleButtons[1];
  harnessed.listeners['root:click']({target: {closest: selector =>
    selector === '[data-reply-example]' ? button : null}});
  assert.match(harnessed.previewInputs.example.value, /https:\/\/example\.com\/notes/);
  assert.equal(button.attributes['aria-pressed'], 'true');
  assert.ok(button.classes.has('is-selected'));
  assert.equal(harnessed.exampleButtons[0].attributes['aria-pressed'], 'false');
  assert.equal(harnessed.exampleButtons[0].classes.has('is-selected'), false);
  harnessed.listeners['root:click']({target: {closest: selector => selector === '[data-reply-action]'
    ? {dataset: {replyAction: 'preview'}} : null}});
  await drains();
  assert.equal(harnessed.requests.length, 2);
  assert.match(harnessed.requests[1].body.text, /https:\/\/example\.com\/notes/);
  harnessed.requests[1].resolve(PREVIEW);
  await drains();
  harnessed.page.unmount();
});

test('typing in the example clears the selected preset state', async () => {
  const harnessed = await loaded(harness());
  const input = harnessed.previewInputs.example;
  input.value = '手动编辑的正文';
  harnessed.listeners['root:input']({target: input});
  assert.equal(harnessed.exampleButtons[0].attributes['aria-pressed'], 'false');
  assert.equal(harnessed.exampleButtons[1].attributes['aria-pressed'], 'false');
  assert.equal(harnessed.exampleButtons[0].classes.has('is-selected'), false);
  assert.equal(harnessed.exampleButtons[1].classes.has('is-selected'), false);
  harnessed.page.unmount();
});

/* 页面桥只转发信封的 message，机器码到前端时没有 code 字段；这类只带码的
   失败必须翻成中文，不能把 staging_not_initialized 这种裸码摆到界面上。 */
test('a machine code delivered only in message is translated on load', async () => {
  const harnessed = harness();
  harnessed.page.mount(harnessed.root);
  await drains();
  harnessed.requests[0].reject(new Error('staging_not_initialized'));
  await drains();
  const html = harnessed.slots.settings.innerHTML;
  assert.match(html, /角色数据尚未加载/);
  assert.doesNotMatch(html, /staging_not_initialized/);
});

test('a machine code delivered only in message is translated on preview failure', async () => {
  const harnessed = harness();
  await loaded(harnessed);
  harnessed.listeners['root:click']({target: {closest: () => ({dataset: {replyAction: 'preview'}})}});
  await drains();
  harnessed.requests[1].reject(new Error('reply_preview_invalid'));
  await drains();
  const message = harnessed.slots['preview-status'].textContent;
  assert.equal(message, '请填写 1–65536 字的有效正文。');
  assert.doesNotMatch(message, /reply_preview_invalid/);
  assert.match(harnessed.slots['preview-result'].innerHTML, /预览失败/);
});

test('an unconfirmed save stays pending and the retry reuses the operation', async () => {
  const harnessed = harness();
  await loaded(harnessed);
  const instance = live(harnessed);
  instance.state.draft.max_segments = 6;
  const saving = instance.save(false);
  await drains();
  const original = plain(harnessed.requests[1].body);
  harnessed.requests[1].reject(Object.assign(new Error('down'), {code: 'bridge_timeout'}));
  await saving;
  await drains();
  assert.equal(harnessed.store.size, 1);
  const retrying = instance.save(true);
  await drains();
  assert.deepEqual(plain(harnessed.requests[2].body), original);
  harnessed.requests[2].resolve({result: {operation_id: 'op', replayed: true},
    status: status({max_segments: 6}, 'c'.repeat(64))});
  await retrying;
  await drains();
  assert.equal(harnessed.store.size, 0);
  assert.match(instance.state.savedState, /is-replayed/);
});

test('an over-long prompt and an out-of-range value never dispatch', async () => {
  const harnessed = harness();
  await loaded(harnessed);
  const instance = live(harnessed);
  /* 提示词长度不在注册表范围里，由后端 validate 判；这里只验单字段越界。 */
  instance.state.draft.max_segments = 65;
  await instance.save(false);
  assert.equal(harnessed.requests.length, 1, 'the invalid draft must not reach the network');
  assert.equal(instance.state.bad, true);
  /* 概率字段在界面按百分比编辑，101% 要拦下。 */
  instance.state.draft.max_segments = 4;
  instance.state.draft.voice_probability = 1.5;
  await instance.save(false);
  assert.equal(harnessed.requests.length, 1);
  assert.equal(instance.state.bad, true);
  instance.state.draft.voice_probability = 1;
  instance.state.draft.voice_primary_mention_probability = 1.5;
  await instance.save(false);
  assert.equal(harnessed.requests.length, 1);
  assert.equal(instance.state.bad, true);
});

test('reply diagnostics show bounded metadata without batch IDs or prompt text', async () => {
  const harnessed = harness();
  harnessed.page.mount(harnessed.root);
  await drains();
  harnessed.requests[0].resolve({...status(),
    recent: [{batch_id: 'batch-internal', created_at: '2026-09-27 10:00', state: 'complete', reason: 'confirmed_delivery',
      captured: {settings: {custom_prompt: 'NEVER-RENDER-PRIVATE-PROMPT'}},
      parts: [{sequence: 1, chars: 8, state: 'unmapped_part_state'}],
      response_type: 'text_or_mixed', group_history_items: 3,
      injected_materials: [{owner: 'conversation.group_context', purpose: 'group_conversation_history', state: 'ready'}],
      offered_tools: ['slang.search'], rounds: [{round_no: 0, state: 'tools', tool_actions: ['slang.search']}],
      tool_calls: [{action: 'slang.search', state: 'succeeded', effect: 'none'}],
      turn_type: 'conversation.reply', current_inputs: 1,
      calls: [{position: 0, state: 'generated', failure_code: 'native_response_parse_failed', actual_tokens: null,
        latency_ms: null, response_diagnostics: {completion_present: true, parse_state: 'native_rejected', finish_reason: 'stop',
          raw: {chars: 2, shape: 'json_array', sha256: 'a'.repeat(64), has_internal_markers: true}, parsed: null, visible: null}}]}]});
  await drains();
  const rendered = harnessed.slots.diagnostics.innerHTML;
  assert.match(rendered, /回复诊断/);
  assert.match(rendered, /group_conversation_history/);
  assert.match(rendered, /slang\.search/);
  assert.match(rendered, /native_response_parse_failed/);
  assert.match(rendered, /conversation\.reply/);
  assert.match(rendered, /有效输入 1 条/);
  assert.match(rendered, /宿主解析失败/);
  assert.match(rendered, /原始 2 字 · JSON 数组/);
  assert.match(rendered, /含标签样式标记/);
  assert.match(rendered, /a{64}/);
  assert.doesNotMatch(rendered, /batch-internal|confirmed_delivery|NEVER-RENDER-PRIVATE-PROMPT/);
  assert.match(rendered, /不含提示词正文与消息原文/);
});

test('diagnostics put the failing model line, fallback and wait time in the summary', async () => {
  const harnessed = harness();
  harnessed.page.mount(harnessed.root);
  await drains();
  const failed = {batch_id: 'turn-failed', created_at: '2026-10-24T05:40:36.918433+00:00',
    execution_path: 'astrbot_core', state: 'completed', response_type: 'no_reply', send_returns: 0,
    delivery_state: 'not_started', turn_type: 'astrbot.core.reply', current_inputs: 1, rounds: [],
    injected_materials: [], offered_tools: [], filtered_tools: [], tool_calls: [],
    calls: [{position: 1, state: 'unknown', provider: 'deepseek/deepseek-v4.1-flash-expires-on-0910',
      failure_code: 'UnprocessableEntityError', response_diagnostics: null}]};
  const recovered = {...failed, batch_id: 'turn-recovered', state: 'complete', response_type: 'native_reply',
    send_returns: 2, delivery_state: 'returned', created_at: '2026-10-24T12:13:32.489373+00:00',
    calls: [{...failed.calls[0], state: 'returned'}, {position: 2, state: 'returned', provider: 'deepseek/deepseek-v4-flash',
      failure_code: null, response_diagnostics: null}]};
  const waiting = {...failed, batch_id: 'turn-waiting', state: 'generating', response_type: 'no_reply',
    created_at: new Date(Date.now() - 3 * 3600 * 1000).toISOString(), calls: []};
  const silent = {...failed, batch_id: 'turn-silent', state: 'completed', send_returns: 0, calls: []};
  harnessed.requests[0].resolve({...status(), recent: [failed, recovered, waiting, silent]});
  await drains();
  const rendered = harnessed.slots.diagnostics.innerHTML;
  /* 摘要行必须自己说明原因，而不是把失败码留在展开后的细节里。 */
  assert.match(rendered, /生成完成<\/span><span>未发送<\/span><span class="reply-record-note is-warn">模型线路拒绝请求 422/);
  assert.match(rendered, /首次请求失败 422 · 已回退/);
  assert.match(rendered, /本轮未发言/);
  assert.match(rendered, /已等待 3 小时/);
  /* 时间按本地时区渲染，不再把 UTC 原样当成当地时间。 */
  assert.match(rendered, /<time>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}<\/time>/);
  assert.doesNotMatch(rendered, /\+\d{2}:\d{2}<\/time>|T\d{2}:\d{2}<\/time>/);
  /* 失败详情保留具体线路，便于对照配置。 */
  assert.match(rendered, /deepseek\/deepseek-v4\.1-flash-expires-on-0910/);
  assert.match(rendered, /发送已返回/);
});

test('a route outside the plugin prefix is refused instead of half-mounting', async () => {
  const requests = [], listeners = {};
  const node = {dataset: {}, isConnected: true, textContent: '', innerHTML: '',
    classList: {add() {}, remove() {}, contains: () => false},
    querySelectorAll: () => [], querySelector: () => null,
    addEventListener: (type, handler) => {listeners[type] = handler;}, removeEventListener() {}};
  const window = {
    CompanionProduct: {hosted: () => true, role: () => ({reply_api: '/elsewhere/reply'}),
      identity: () => ({installation_id: 'inst', operator_id: 'admin'})},
    AstrBotPluginPage: {
      apiGet: route => new Promise(resolve => requests.push({method: 'GET', route, resolve})),
      apiPost: route => new Promise(resolve => requests.push({method: 'POST', route, resolve})),
    },
  };
  const sandbox = {window, sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    crypto: {randomUUID: () => 'k'}, setTimeout, clearTimeout, URLSearchParams,
    Math, Number, Object, JSON, Array, String};
  vm.runInNewContext(workbench, sandbox);
  vm.runInNewContext(adapter, sandbox);
  window.CompanionReplyPage.mount(node);
  await drains();
  assert.equal(requests.length, 0);
  assert.match(node.innerHTML, /没有可用的回复设置工作区/);
});

test('未选窗口时不展示代表私聊的回复诊断', async () => {
  const h = harness();
  h.product.selection = () => ({target_id: null, bot_id: 'bot-a', role_id: 'role-a'});
  h.page.mount(h.root, {view: 'decision'}); await drains();
  const value = status();
  value.recent = [{state: 'failed', failure_code: 'private-window-marker', created_at: '2026-01-01T00:00:00Z'}];
  h.requests[0].resolve(value); await drains();
  assert.match(h.slots.diagnostics.innerHTML, /先选择当前角色的窗口/);
  assert.doesNotMatch(h.slots.diagnostics.innerHTML, /private-window-marker/);
  h.page.unmount();
});


test('text hero follows the segmentation draft', async () => {
  const h = await loaded(harness());
  h.page.setExpressionModule('expression-text');
  const instance = live(h);
  assert.match(h.slots.scope.innerHTML, /分段回复已关闭/);
  instance.state.draft.enabled = true;
  instance.state.draft.streaming = true;
  instance.state.draft.streaming_mode = 'incremental';
  instance.state.draft.llm_controlled = true;
  instance.state.draft.max_segments = 4;
  h.listeners['root:input']({target: {dataset: {wbField: 'enabled'}}});
  assert.match(h.slots.scope.innerHTML, /会先把回复分段再发送/);
  assert.match(h.slots.scope.innerHTML, /模型 \+ 规则/);
  assert.match(h.slots.scope.innerHTML, /最多 4 条/);
  assert.match(h.slots.scope.innerHTML, /边生成边分段发送/);
  h.page.unmount();
});

test('switching between text, voice and platform dynamically toggles navigationLimit without hiding voice groups', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'expression', expressionModule: 'expression-text'});
  await drains();
  h.requests[0].resolve(status());
  await drains();
  const instance = live(h);
  assert.ok(instance.state.container.navigationLimit > 0, 'text module starts with sidebar navigation');
  assert.match(h.slots.settings.innerHTML, /class="wb-section-layout"/);
  assert.match(h.slots.settings.innerHTML, /class="wb-section-sidebar"/);

  h.page.setExpressionModule('expression-voice');
  assert.equal(instance.state.container.navigationLimit, 0, 'voice module clears navigationLimit to expand all groups');
  let html = h.slots.settings.innerHTML;
  assert.doesNotMatch(html, /class="wb-section-layout"/);
  assert.doesNotMatch(html, /class="wb-section-sidebar"/);
  assert.doesNotMatch(html, /data-wb-section-panel/);
  for (const id of ['voice', 'voice_render', 'voice_engine', 'voice_limits',
    'voice_primary', 'voice_extra', 'voice_channels']) {
    assert.match(html, new RegExp(`<section class="wb-group" data-wb-group="${id}">`));
  }

  /* Saving or refreshing while on voice must keep navigationLimit === 0. */
  instance.state.draft.voice_enabled = true;
  const saving = instance.save(false);
  await drains();
  h.requests.at(-1).resolve({
    result: {operation_id: 'voice-keep-flat', replayed: false},
    status: status({voice_enabled: true}, 'e'.repeat(64)),
  });
  await saving;
  await drains();
  assert.equal(instance.state.container.navigationLimit, 0, 'save rebuild keeps voice groups expanded');
  assert.doesNotMatch(h.slots.settings.innerHTML, /class="wb-section-layout"/);

  /* Switching back to text or platform restores section sidebar navigation. */
  h.page.setExpressionModule('expression-platform');
  assert.ok(instance.state.container.navigationLimit > 0, 'platform module restores navigationLimit');
  assert.match(h.slots.settings.innerHTML, /class="wb-section-layout"/);
  assert.match(h.slots.settings.innerHTML, /data-wb-section="components"/);
  assert.match(h.slots.settings.innerHTML, /data-wb-section="checks"/);

  h.page.setExpressionModule('expression-text');
  assert.ok(instance.state.container.navigationLimit > 0, 'text module restores navigationLimit');
  assert.match(h.slots.settings.innerHTML, /class="wb-section-layout"/);
  assert.match(h.slots.settings.innerHTML, /data-wb-section="segment"/);
  h.page.unmount();

  /* Direct deep-link into voice also restores sidebar when switching away to text. */
  const direct = harness();
  direct.page.mount(direct.root, {view: 'expression', expressionModule: 'expression-voice'});
  await drains();
  direct.requests[0].resolve(status());
  await drains();
  assert.equal(live(direct).state.container.navigationLimit, 0);
  assert.doesNotMatch(direct.slots.settings.innerHTML, /class="wb-section-layout"/);
  direct.page.setExpressionModule('expression-text');
  assert.ok(live(direct).state.container.navigationLimit > 0);
  assert.match(direct.slots.settings.innerHTML, /class="wb-section-layout"/);
  direct.page.unmount();
});

test('private debounce semantic mode renders 3 choices, clear copy, live readiness badges, and legacy fallback', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'decision'});
  await drains();
  h.requests[0].resolve(status());
  await drains();
  assert.equal(h.page.selectSection('private_debounce'), true);

  const html = h.slots.settings.innerHTML;
  assert.match(html, /语义补话判断/);
  assert.match(html, /关闭（仅按静默时间）/);
  assert.match(html, /复用 Laya 决策模型/);
  assert.match(html, /本地 ONNX 小模型/);
  assert.match(html, /单轮总上限/);
  assert.match(html, /data-wb-field-note="private_debounce_semantic_mode"/);
  assert.match(html, /仅按上方最短 \/ 最长静默时间等待/);

  /* Readiness meta helper reflects every backend state accurately. */
  const readyPayload = status();
  assert.equal(h.page.debounceSemanticStatusMeta('laya', readyPayload).tone, 'ok');
  assert.match(h.page.debounceSemanticStatusMeta('laya', readyPayload).text, /Laya 已就绪（remote · laya-test-model）/);
  assert.equal(h.page.debounceSemanticStatusMeta('onnx', readyPayload).tone, 'warn');
  assert.match(h.page.debounceSemanticStatusMeta('onnx', readyPayload).text, /未配置本地 ONNX 目录/);

  const unreadyPayload = {
    ...readyPayload,
    private_debounce_semantic_status: {
      onnx: {ready: true, reason: 'ready'},
      laya: {ready: false, mode: 'remote', model: 'laya-test-model', reason: 'disabled'},
    },
  };
  assert.equal(h.page.debounceSemanticStatusMeta('laya', unreadyPayload).tone, 'warn');
  assert.match(h.page.debounceSemanticStatusMeta('laya', unreadyPayload).text, /Laya 尚未启用/);
  assert.equal(h.page.debounceSemanticStatusMeta('onnx', unreadyPayload).tone, 'ok');
  assert.match(h.page.debounceSemanticStatusMeta('onnx', unreadyPayload).text, /本地 ONNX 模型已就绪/);

  /* Switching the dropdown updates draft and note slot live without repainting. */
  const noteSlot = {innerHTML: '', querySelectorAll: () => []};
  const fakeRow = {
    classList: {toggle() {}, contains: () => false},
    querySelector: selector => selector === '[data-wb-field-note]' ? noteSlot : null,
  };
  const fakeSelect = {
    tagName: 'SELECT',
    value: 'laya',
    dataset: {wbField: 'private_debounce_semantic_mode'},
    closest: selector => selector === '.wb-field' ? fakeRow : null,
  };
  h.listeners['settings:change']({target: fakeSelect});
  assert.equal(live(h).state.draft.private_debounce_semantic_mode, 'laya');
  assert.match(noteSlot.innerHTML, /Laya 已就绪（remote · laya-test-model）/);
  assert.match(noteSlot.innerHTML, /data-tone="ok"/);

  fakeSelect.value = 'onnx';
  h.listeners['settings:change']({target: fakeSelect});
  assert.equal(live(h).state.draft.private_debounce_semantic_mode, 'onnx');
  assert.match(noteSlot.innerHTML, /未配置本地 ONNX 目录/);
  assert.match(noteSlot.innerHTML, /data-tone="warn"/);

  /* Saving sends the new semantic mode cleanly. */
  live(h).state.draft.private_debounce_semantic_mode = 'laya';
  const saving = live(h).save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {private_debounce_semantic_mode: 'laya'});
  h.requests[1].resolve({
    result: {operation_id: 'debounce-laya-save', replayed: false},
    status: status({private_debounce_semantic_mode: 'laya'}, 'f'.repeat(64)),
  });
  await saving;
  await drains();
  assert.match(h.slots.settings.innerHTML, /Laya 已就绪（remote · laya-test-model）/);
  h.page.unmount();

  /* Legacy payload carrying only private_debounce_semantic_enabled derives mode cleanly. */
  const legacy = harness();
  legacy.page.mount(legacy.root, {view: 'decision'});
  await drains();
  const oldStatus = status();
  delete oldStatus.settings.private_debounce_semantic_mode;
  oldStatus.settings.private_debounce_semantic_enabled = true;
  legacy.requests[0].resolve(oldStatus);
  await drains();
  assert.equal(live(legacy).state.draft.private_debounce_semantic_mode, 'onnx');
  legacy.page.unmount();
});

test('private debounce presets expose beginner-friendly modes, sync timing/semantic draft, reveal custom sliders, and index search', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'decision'});
  await drains();
  h.requests[0].resolve(status());
  await drains();
  assert.equal(h.page.selectSection('private_debounce'), true);

  const html = h.slots.settings.innerHTML;
  assert.match(html, /防抖节奏预设/);
  assert.match(html, /疾速 0\.9s/);
  assert.match(html, /平衡·推荐 1\.2s\+预热\+首字前合并/);
  assert.match(html, /耐心 1\.8s\+异步语义/);
  assert.match(html, /高级自定义/);
  assert.match(html, /data-wb-field-note="private_debounce_preset"/);
  assert.match(html, /平衡·推荐：完整消息约 1\.2 秒响应/);

  /* Non-custom preset keeps raw millisecond inputs hidden for beginner clarity. */
  assert.match(html, /data-wb-row="private_debounce_min_ms" hidden/);
  assert.match(html, /data-wb-row="private_debounce_max_ms" hidden/);
  assert.match(html, /data-wb-row="private_debounce_total_ms" hidden/);

  /* Switching preset to patient syncs timing & semantic_mode to laya live. */
  const fakePresetSelect = {
    tagName: 'SELECT',
    value: 'patient',
    dataset: {wbField: 'private_debounce_preset'},
    closest: () => null,
  };
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});
  assert.equal(live(h).state.draft.private_debounce_preset, 'patient');
  assert.equal(live(h).state.draft.private_debounce_min_ms, 1800);
  assert.equal(live(h).state.draft.private_debounce_max_ms, 3800);
  assert.equal(live(h).state.draft.private_debounce_total_ms, 12000);
  assert.equal(live(h).state.draft.private_debounce_semantic_mode, 'laya');

  /* Switching to fast syncs to 0.9s + semantic off. */
  fakePresetSelect.value = 'fast';
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});
  assert.equal(live(h).state.draft.private_debounce_min_ms, 900);
  assert.equal(live(h).state.draft.private_debounce_max_ms, 2200);
  assert.equal(live(h).state.draft.private_debounce_total_ms, 6000);
  assert.equal(live(h).state.draft.private_debounce_semantic_mode, 'off');

  /* Switching to custom reveals millisecond inputs cleanly. */
  fakePresetSelect.value = 'custom';
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});
  const customHtml = h.slots.settings.innerHTML;
  assert.doesNotMatch(customHtml, /data-wb-row="private_debounce_min_ms" hidden/);
  assert.doesNotMatch(customHtml, /data-wb-row="private_debounce_max_ms" hidden/);
  assert.doesNotMatch(customHtml, /data-wb-row="private_debounce_total_ms" hidden/);

  /* Search entries index the new preset selector cleanly. */
  const presetEntry = h.page.searchEntries().find(item => item.field === 'private_debounce_preset');
  assert.ok(presetEntry);
  assert.equal(presetEntry.section, 'private_debounce');
  assert.ok(presetEntry.aliases.includes('防抖预设'));

  /* Legacy payload without private_debounce_preset infers preset without marking dirty. */
  const legacy = harness();
  legacy.page.mount(legacy.root, {view: 'decision'});
  await drains();
  const oldStatus = status({private_debounce_min_ms: 1500, private_debounce_max_ms: 4000, private_debounce_total_ms: 8000});
  delete oldStatus.settings.private_debounce_preset;
  legacy.requests[0].resolve(oldStatus);
  await drains();
  assert.equal(live(legacy).state.draft.private_debounce_preset, 'custom');
  assert.equal(live(legacy).state.dirty(), false);

  h.page.unmount();
  legacy.page.unmount();
});

test('private debounce presets bidirectionally sync all 4 DOM controls, badges, row visibility, and dirty bar', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'decision'});
  await drains();
  h.requests[0].resolve(status());
  await drains();
  assert.equal(h.page.selectSection('private_debounce'), true);

  const makeRow = (name, hidden = false) => {
    const classes = new Set();
    const note = {innerHTML: '', querySelectorAll: () => []};
    const row = {
      dataset: {wbRow: name},
      hidden,
      classes,
      note,
      removeAttribute(attr) { if (attr === 'hidden') this.hidden = false; },
      classList: {
        toggle(cls, on) { on ? classes.add(cls) : classes.delete(cls); },
        contains: cls => classes.has(cls),
      },
      querySelector: sel => sel === '[data-wb-field-note]' ? note : null,
    };
    return row;
  };
  const makeControl = (name, tagName, value, row) => ({
    tagName,
    value: String(value),
    get valueAsNumber() { return Number(this.value); },
    dataset: {wbField: name},
    closest: sel => sel === '.wb-field' ? row : null,
  });

  const rows = {
    private_debounce_preset: makeRow('private_debounce_preset', false),
    private_debounce_semantic_mode: makeRow('private_debounce_semantic_mode', false),
    private_debounce_min_ms: makeRow('private_debounce_min_ms', true),
    private_debounce_max_ms: makeRow('private_debounce_max_ms', true),
    private_debounce_total_ms: makeRow('private_debounce_total_ms', true),
  };
  const controls = {
    private_debounce_preset: makeControl('private_debounce_preset', 'SELECT', 'balanced', rows.private_debounce_preset),
    private_debounce_semantic_mode: makeControl('private_debounce_semantic_mode', 'SELECT', 'off', rows.private_debounce_semantic_mode),
    private_debounce_min_ms: makeControl('private_debounce_min_ms', 'INPUT', 1200, rows.private_debounce_min_ms),
    private_debounce_max_ms: makeControl('private_debounce_max_ms', 'INPUT', 3000, rows.private_debounce_max_ms),
    private_debounce_total_ms: makeControl('private_debounce_total_ms', 'INPUT', 10000, rows.private_debounce_total_ms),
  };
  const actionsClasses = new Set();
  const actionsNote = {textContent: '与已保存一致'};
  const actionsReset = {disabled: true};
  const actionsBar = {
    classes: actionsClasses,
    classList: {toggle(cls, on) { on ? actionsClasses.add(cls) : actionsClasses.delete(cls); }},
    querySelector: sel => sel === '.wb-actions-note' ? actionsNote
      : sel === '[data-wb-action="reset"]' ? actionsReset : null,
  };
  const sectionTabClasses = new Set();
  const sectionCount = {
    textContent: '6 项',
    closest: sel => sel === '[data-wb-section]' ? {
      classList: {toggle(cls, on) { on ? sectionTabClasses.add(cls) : sectionTabClasses.delete(cls); }},
    } : null,
  };

  const origRootQs = h.root.querySelector;
  h.root.querySelector = selector => {
    const fieldMatch = /^\[data-wb-field="(.+)"\]$/.exec(selector);
    if (fieldMatch && controls[fieldMatch[1]]) return controls[fieldMatch[1]];
    const rowMatch = /^\[data-wb-row="(.+)"\]$/.exec(selector);
    if (rowMatch && rows[rowMatch[1]]) return rows[rowMatch[1]];
    return origRootQs(selector);
  };
  const origSettingsQs = h.slots.settings.querySelector;
  h.slots.settings.querySelector = selector => {
    if (selector === '.wb-actions') return actionsBar;
    if (selector === '[data-wb-section-count="private_debounce"]') return sectionCount;
    return origSettingsQs(selector);
  };

  /* 1. Switching preset -> patient writes ALL 4 child DOM inputs + semantic badge + dirty bar. */
  controls.private_debounce_preset.value = 'patient';
  h.listeners['settings:change']({target: controls.private_debounce_preset});
  h.listeners['root:change']({target: controls.private_debounce_preset});
  assert.equal(controls.private_debounce_min_ms.value, '1800');
  assert.equal(controls.private_debounce_max_ms.value, '3800');
  assert.equal(controls.private_debounce_total_ms.value, '12000');
  assert.equal(controls.private_debounce_semantic_mode.value, 'laya');
  assert.match(rows.private_debounce_semantic_mode.note.innerHTML, /Laya 已就绪/);
  assert.equal(actionsClasses.has('is-dirty'), true);
  assert.equal(actionsReset.disabled, false);
  assert.match(sectionCount.textContent, /5 项已改/);

  /* 2. Switching preset -> fast writes ALL 4 child DOM inputs back to fast timing & off. */
  controls.private_debounce_preset.value = 'fast';
  h.listeners['settings:change']({target: controls.private_debounce_preset});
  h.listeners['root:change']({target: controls.private_debounce_preset});
  assert.equal(controls.private_debounce_min_ms.value, '900');
  assert.equal(controls.private_debounce_max_ms.value, '2200');
  assert.equal(controls.private_debounce_total_ms.value, '6000');
  assert.equal(controls.private_debounce_semantic_mode.value, 'off');

  /* 3. Manually editing any millisecond input immediately pushes preset dropdown -> custom. */
  controls.private_debounce_min_ms.value = '1500';
  h.listeners['settings:input']({target: controls.private_debounce_min_ms});
  h.listeners['root:input']({target: controls.private_debounce_min_ms});
  assert.equal(live(h).state.draft.private_debounce_min_ms, 1500);
  assert.equal(live(h).state.draft.private_debounce_preset, 'custom');
  assert.equal(controls.private_debounce_preset.value, 'custom');
  assert.match(rows.private_debounce_preset.note.innerHTML, /高级自定义/);
  assert.equal(rows.private_debounce_min_ms.hidden, false);
  assert.equal(rows.private_debounce_max_ms.hidden, false);
  assert.equal(rows.private_debounce_total_ms.hidden, false);

  /* 4. Switching back to balanced then editing semantic_mode -> laya pushes preset -> custom & unhides ms rows. */
  controls.private_debounce_preset.value = 'balanced';
  rows.private_debounce_min_ms.hidden = true;
  rows.private_debounce_max_ms.hidden = true;
  rows.private_debounce_total_ms.hidden = true;
  h.listeners['settings:change']({target: controls.private_debounce_preset});
  h.listeners['root:change']({target: controls.private_debounce_preset});
  assert.equal(controls.private_debounce_min_ms.value, '1200');
  assert.equal(controls.private_debounce_semantic_mode.value, 'off');

  controls.private_debounce_semantic_mode.value = 'laya';
  h.listeners['settings:change']({target: controls.private_debounce_semantic_mode});
  h.listeners['root:change']({target: controls.private_debounce_semantic_mode});
  assert.equal(live(h).state.draft.private_debounce_semantic_mode, 'laya');
  assert.equal(live(h).state.draft.private_debounce_preset, 'custom');
  assert.equal(controls.private_debounce_preset.value, 'custom');
  assert.equal(rows.private_debounce_min_ms.hidden, false);
  assert.equal(actionsClasses.has('is-dirty'), true);

  h.page.unmount();
});

test('passive cadence engine renders in expression style section with 3 modes, readiness badges, toggle, save, and search entries', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'expression', expressionModule: 'expression-text'});
  await drains();
  h.requests[0].resolve(status());
  await drains();
  assert.equal(h.page.selectSection('style'), true);

  const html = h.slots.settings.innerHTML;
  assert.match(html, /启用日常对话防单调节奏守卫/);
  assert.match(html, /日常对话防单调节奏引擎/);
  assert.match(html, /自动优先 Laya JEV/);
  assert.match(html, /轻量 LLM 辅助/);
  assert.match(html, /仅本地规则/);
  assert.match(html, /data-wb-field-note="passive_cadence_engine"/);
  assert.match(html, /Laya JEV 已就绪（jev · jev-latest）/);

  /* Readiness badge reflects all three modes and silent fallback when Laya is disabled. */
  const readyPayload = status();
  assert.equal(h.page.passiveCadenceStatusMeta('auto_jev', readyPayload).tone, 'ok');
  assert.equal(h.page.passiveCadenceStatusMeta('llm', readyPayload).tone, 'ok');
  assert.match(h.page.passiveCadenceStatusMeta('llm', readyPayload).text, /回复表达复核/);
  assert.equal(h.page.passiveCadenceStatusMeta('rules_only', readyPayload).tone, 'muted');
  assert.match(h.page.passiveCadenceStatusMeta('rules_only', readyPayload).text, /0ms 本地连击规则/);

  const unreadyLaya = {
    ...readyPayload,
    passive_cadence_status: {
      laya: {ready: false, mode: 'jev', model: 'jev-latest', reason: 'disabled'},
      llm: {ready: true, task_kind: 'role.expression.review', task_label: '回复表达复核'},
    },
  };
  assert.equal(h.page.passiveCadenceStatusMeta('auto_jev', unreadyLaya).tone, 'muted');
  assert.match(h.page.passiveCadenceStatusMeta('auto_jev', unreadyLaya).text, /静默回退 0ms 本地规则/);

  /* Switching the dropdown updates draft and live readiness badge. */
  const noteSlot = {innerHTML: '', querySelectorAll: () => []};
  const fakeRow = {
    classList: {toggle() {}, contains: () => false},
    querySelector: selector => selector === '[data-wb-field-note]' ? noteSlot : null,
  };
  const fakeSelect = {
    tagName: 'SELECT',
    value: 'llm',
    dataset: {wbField: 'passive_cadence_engine'},
    closest: selector => selector === '.wb-field' ? fakeRow : null,
  };
  h.listeners['settings:change']({target: fakeSelect});
  assert.equal(live(h).state.draft.passive_cadence_engine, 'llm');
  assert.match(noteSlot.innerHTML, /回复表达复核/);
  assert.match(noteSlot.innerHTML, /data-tone="ok"/);

  fakeSelect.value = 'rules_only';
  h.listeners['settings:change']({target: fakeSelect});
  assert.equal(live(h).state.draft.passive_cadence_engine, 'rules_only');
  assert.match(noteSlot.innerHTML, /0ms 本地连击规则/);

  /* Saving persists passive_cadence_engine cleanly. */
  const saving = live(h).save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {passive_cadence_engine: 'rules_only'});
  h.requests[1].resolve({
    result: {operation_id: 'cadence-save', replayed: false},
    status: status({passive_cadence_engine: 'rules_only'}, 'e'.repeat(64)),
  });
  await saving;
  await drains();
  assert.equal(live(h).state.draft.passive_cadence_engine, 'rules_only');

  /* Search entries expose both fields under style section with Chinese aliases. */
  const entries = h.page.searchEntries();
  const enabledEntry = entries.find(item => item.field === 'passive_cadence_enabled');
  const engineEntry = entries.find(item => item.field === 'passive_cadence_engine');
  assert.ok(enabledEntry && enabledEntry.section === 'style');
  assert.ok(engineEntry && engineEntry.section === 'style');
  assert.equal(engineEntry.label, '日常对话防单调节奏引擎');
  assert.ok(engineEntry.aliases.includes('自动优先 Laya JEV'));
  assert.ok(enabledEntry.aliases.includes('防单调'));
});

test('multimodal_gate_engine exposes 3 choices in voice section, saves cleanly, and is indexed by search', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'expression', expressionModule: 'expression-voice'});
  await drains();
  h.requests[0].resolve(status({multimodal_gate_engine: 'auto_jev'}));
  await drains();
  const field = live(h).state.container.fields.multimodal_gate_engine;
  assert.ok(field, 'multimodal_gate_engine field must be mounted in expression-voice');
  assert.equal(field.label, '语音/表情包/配图智能触发门控');
  assert.deepEqual(plain(field.choices), {
    auto_jev: '自动优先 Laya JEV',
    llm: '轻量 LLM 辅助',
    rules_only: '仅本地规则',
  });
  live(h).state.draft.multimodal_gate_engine = 'llm';
  const saving = live(h).save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {multimodal_gate_engine: 'llm'});
  h.requests[1].resolve({
    result: {operation_id: 'multimodal-gate-save', replayed: false},
    status: status({multimodal_gate_engine: 'llm'}, 'e'.repeat(64)),
  });
  await saving;
  await drains();
  const searchEntry = h.page.searchEntries().find(item => item.field === 'multimodal_gate_engine');
  assert.ok(searchEntry, 'multimodal_gate_engine must appear in CompanionReplyPage.searchEntries()');
  assert.equal(searchEntry.label, '语音/表情包/配图智能触发门控');
  assert.equal(searchEntry.section, 'voice');
  assert.ok(searchEntry.aliases.includes('多模态门控'));
  h.page.unmount();
});

test('custom model_failure_notice and framework_guard_replacement render in checks, save cleanly, and are indexed', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'expression'});
  await drains();
  h.requests[0].resolve(status({
    model_failure_notice: '',
    framework_guard_replacement: '',
  }));
  await drains();
  const fields = live(h).state.container.fields;
  assert.equal(fields.model_failure_notice.label, '模型暂时失联兜底文案');
  assert.equal(fields.framework_guard_replacement.label, '触发安全护栏过渡文案');
  live(h).state.draft.model_failure_notice = '信号刚断了一下，等我两秒再回你呀。';
  live(h).state.draft.framework_guard_replacement = '刚刚走神说岔了，我重新理理再说。';
  const saving = live(h).save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {
    model_failure_notice: '信号刚断了一下，等我两秒再回你呀。',
    framework_guard_replacement: '刚刚走神说岔了，我重新理理再说。',
  });
  h.requests[1].resolve({
    result: {operation_id: 'fallback-copy-save', replayed: false},
    status: status({
      model_failure_notice: '信号刚断了一下，等我两秒再回你呀。',
      framework_guard_replacement: '刚刚走神说岔了，我重新理理再说。',
    }, 'f'.repeat(64)),
  });
  await saving;
  await drains();
  const entries = h.page.searchEntries();
  assert.ok(entries.some(item => item.field === 'model_failure_notice' && item.section === 'checks' && item.aliases.includes('防OOC')));
  assert.ok(entries.some(item => item.field === 'framework_guard_replacement' && item.section === 'checks' && item.aliases.includes('安全护栏文案')));
  h.page.unmount();
});

test('group_debounce exposes six presets, progressive visibility, preview and window override', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'decision'});
  await drains();
  h.requests[0].resolve(status());
  await drains();
  assert.equal(h.page.selectSection('group_debounce'), true);

  const html = h.slots.settings.innerHTML;
  assert.match(html, /群聊节奏 · 群聊防抖/);
  assert.match(html, /启用群聊防抖/);
  assert.match(html, /群聊防抖预设档位/);
  assert.match(html, /关闭防抖 · 逐条响应/);
  assert.match(html, /标准合并 · 推荐（默认）/);
  assert.match(html, /智能自然 · 情景防抖/);
  assert.match(html, /活跃群 · 按发言人防抖/);
  assert.match(html, /活跃群 · 同题合并/);
  assert.match(html, /高级自定义/);
  assert.match(html, /data-wb-field-note="group_debounce_enabled"/);
  assert.match(html, /标准合并 · 推荐（默认）。等待/);

  /* Default standard preset keeps all 9 advanced timing & burst fields hidden. */
  for (const hiddenField of [
    'group_debounce_min_ms', 'group_debounce_max_ms', 'group_debounce_total_ms',
    'group_burst_enabled', 'group_burst_merge_scope', 'group_burst_window_seconds',
    'group_burst_rate_threshold', 'group_burst_merge_seconds', 'group_burst_max_messages',
  ]) {
    assert.match(html, new RegExp(`data-wb-row="${hiddenField}" hidden`),
      `${hiddenField} should be hidden under standard preset`);
  }

  /* Verify visibility dependency metadata matches progressive disclosure contract. */
  assert.deepEqual(plain(h.page.dependencyOf('group_debounce_preset').conditions.map(c => c.field)),
    ['group_debounce_enabled']);
  assert.deepEqual(plain(h.page.dependencyOf('group_debounce_min_ms').conditions.map(c => c.field)),
    ['group_debounce_enabled', 'group_debounce_preset']);
  assert.deepEqual(plain(h.page.dependencyOf('group_burst_merge_scope').conditions.map(c => c.field)),
    ['group_debounce_enabled', 'group_debounce_preset', 'group_burst_enabled']);

  /* Switching preset to speaker_burst syncs draft values and updates live plain-Chinese preview. */
  const fakePresetSelect = {
    tagName: 'SELECT',
    value: 'speaker_burst',
    dataset: {wbField: 'group_debounce_preset'},
    closest: () => null,
  };
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});
  assert.equal(live(h).state.draft.group_debounce_preset, 'speaker_burst');
  assert.equal(live(h).state.draft.group_burst_enabled, true);
  assert.equal(live(h).state.draft.group_burst_merge_scope, 'speaker');
  assert.equal(live(h).state.draft.group_burst_window_seconds, 10);
  assert.equal(live(h).state.draft.group_burst_rate_threshold, 4);
  assert.equal(live(h).state.draft.group_burst_merge_seconds, 6);
  assert.equal(live(h).state.draft.group_burst_max_messages, 8);
  assert.match(h.page.groupDebouncePreviewMeta(live(h).state.draft).text, /活跃群 · 按发言人防抖/);
  assert.match(h.page.groupDebouncePreviewMeta(live(h).state.draft).text, /合并同一人的连发/);

  /* Switching preset to group_burst syncs merge_scope to group. */
  fakePresetSelect.value = 'group_burst';
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});
  assert.equal(live(h).state.draft.group_burst_enabled, true);
  assert.equal(live(h).state.draft.group_burst_merge_scope, 'group');
  assert.match(h.page.groupDebouncePreviewMeta(live(h).state.draft).text, /活跃群 · 同题合并/);
  assert.match(h.page.groupDebouncePreviewMeta(live(h).state.draft).text, /合并共用窗口内的群聊讨论/);

  fakePresetSelect.value = 'smart_natural';
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});
  const natural = live(h).state.draft;
  assert.equal(natural.group_debounce_preset, 'smart_natural');
  assert.equal(natural.group_debounce_min_ms, 2000);
  assert.equal(natural.group_debounce_max_ms, 4500);
  assert.equal(natural.group_debounce_total_ms, 10000);
  assert.equal(natural.group_burst_enabled, true);
  assert.equal(natural.group_burst_merge_scope, 'group');
  assert.equal(natural.group_burst_merge_seconds, 5);
  assert.match(h.page.groupDebouncePreviewMeta({...natural, group_debounce_preset: undefined}).text, /等 4 秒收配文/);

  /* Switching preset to off keeps dropdown open and previews 0s immediate pass-through. */
  fakePresetSelect.value = 'off';
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});
  assert.equal(live(h).state.draft.group_debounce_preset, 'off');
  assert.equal(live(h).state.draft.group_debounce_enabled, true);
  assert.equal(live(h).state.draft.group_burst_enabled, false);
  assert.match(h.page.groupDebouncePreviewMeta(live(h).state.draft).text, /每条群消息立即进入回复判定/);

  /* Switching preset to custom reveals base timing + burst switch; burst details stay hidden until burst switch is ON. */
  fakePresetSelect.value = 'custom';
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});
  const customOffBurstHtml = h.slots.settings.innerHTML;
  assert.doesNotMatch(customOffBurstHtml, /data-wb-row="group_debounce_min_ms" hidden/);
  assert.doesNotMatch(customOffBurstHtml, /data-wb-row="group_debounce_max_ms" hidden/);
  assert.doesNotMatch(customOffBurstHtml, /data-wb-row="group_debounce_total_ms" hidden/);
  assert.doesNotMatch(customOffBurstHtml, /data-wb-row="group_burst_enabled" hidden/);
  assert.match(customOffBurstHtml, /data-wb-row="group_burst_merge_scope" hidden/);

  /* Enabling group_burst_enabled inside custom reveals all 5 burst detail fields. */
  const fakeBurstToggle = {
    tagName: 'INPUT',
    type: 'checkbox',
    checked: true,
    dataset: {wbField: 'group_burst_enabled'},
    closest: () => null,
  };
  h.listeners['settings:change']({target: fakeBurstToggle});
  h.listeners['root:change']({target: fakeBurstToggle});
  const customOnBurstHtml = h.slots.settings.innerHTML;
  for (const burstField of [
    'group_burst_merge_scope', 'group_burst_window_seconds',
    'group_burst_rate_threshold', 'group_burst_merge_seconds', 'group_burst_max_messages',
  ]) {
    assert.doesNotMatch(customOnBurstHtml, new RegExp(`data-wb-row="${burstField}" hidden`),
      `${burstField} should expand once group_burst_enabled is checked in custom mode`);
  }

  /* Conflict preview self-check warns when min_ms > max_ms or total_ms < max_ms. */
  assert.equal(
    h.page.groupDebouncePreviewMeta({
      group_debounce_enabled: true, group_debounce_preset: 'custom',
      group_debounce_min_ms: 2000, group_debounce_max_ms: 1200, group_debounce_total_ms: 3000,
    }).tone,
    'warn',
  );
  assert.equal(
    h.page.groupDebouncePreviewMeta({
      group_debounce_enabled: true, group_debounce_preset: 'custom',
      group_debounce_min_ms: 800, group_debounce_max_ms: 4000, group_debounce_total_ms: 3000,
    }).tone,
    'warn',
  );

  /* Turning master switch off hides preset selector and updates preview to disabled. */
  const fakeMasterToggle = {
    tagName: 'INPUT',
    type: 'checkbox',
    checked: false,
    dataset: {wbField: 'group_debounce_enabled'},
    closest: () => null,
  };
  h.listeners['settings:change']({target: fakeMasterToggle});
  h.listeners['root:change']({target: fakeMasterToggle});
  const disabledHtml = h.slots.settings.innerHTML;
  assert.match(disabledHtml, /data-wb-row="group_debounce_preset" hidden/);
  assert.match(disabledHtml, /关闭防抖 · 逐条响应/);

  /* Single-group override save and window reset ("恢复跟随角色") contract. */
  fakeMasterToggle.checked = true;
  h.listeners['settings:change']({target: fakeMasterToggle});
  h.listeners['root:change']({target: fakeMasterToggle});
  fakePresetSelect.value = 'speaker_burst';
  h.listeners['settings:change']({target: fakePresetSelect});
  h.listeners['root:change']({target: fakePresetSelect});

  const saving = live(h).save(false);
  await drains();
  assert.equal(h.requests[1].body.changes.group_debounce_preset, 'speaker_burst');
  assert.equal(h.requests[1].body.changes.group_burst_enabled, true);
  h.requests[1].resolve({
    result: {operation_id: 'group-debounce-save', replayed: false},
    status: status({group_debounce_preset: 'speaker_burst', group_burst_enabled: true}, 'c'.repeat(64)),
  });
  await saving;
  await drains();
  assert.match(h.slots.settings.innerHTML, /data-wb-reset-window="group_debounce_preset"/);
  assert.match(h.slots.settings.innerHTML, /恢复跟随角色/);

  /* Search entries index group_debounce with Chinese aliases. */
  const groupPresetEntry = h.page.searchEntries().find(item => item.field === 'group_debounce_preset');
  assert.ok(groupPresetEntry);
  assert.equal(groupPresetEntry.section, 'group_debounce');
  assert.ok(groupPresetEntry.aliases.includes('群聊防抖'));

  /* Narrow-screen 375px CSS contract: badges and stats wrap cleanly with zero overflow. */
  const replyCss = fs.readFileSync(path.resolve(__dirname, PAGE + 'reply-page.css'), 'utf8');
  const decisionCss = fs.readFileSync(path.resolve(__dirname, PAGE + 'decision-page.css'), 'utf8');
  assert.match(replyCss, /\.reply-debounce-badge\{[^}]*max-width:100%[^}]*min-width:0[^}]*overflow-wrap:anywhere/);
  assert.match(replyCss, /\.reply-debounce-badge>span\{[^}]*min-width:0[^}]*overflow-wrap:anywhere/);
  assert.match(decisionCss, /@media\(max-width:760px\)[\s\S]*?\.decision-current\{[^}]*max-width:100%[^}]*white-space:normal/);
  assert.match(decisionCss, /@media\(max-width:760px\)[\s\S]*?\.decision-stats,\.decision-stats-four,\.decision-stats-three\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)\}/);

  h.page.unmount();
});

test('private_debounce splits text and pure-image controls with progressive depends, live image mode badge, and search aliases', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'decision'});
  await drains();
  h.requests[0].resolve(status());
  await drains();
  assert.equal(h.page.selectSection('private_debounce'), true);

  const instance = live(h);
  const group = instance.state.container.groups.find(item => item.id === 'private_debounce');
  assert.deepEqual(plain(group.fields), [
    'private_debounce_enabled',
    'private_debounce_text_enabled',
    'private_debounce_preset',
    'private_debounce_semantic_mode',
    'private_debounce_min_ms',
    'private_debounce_max_ms',
    'private_debounce_total_ms',
    'private_debounce_image_enabled',
    'private_debounce_image_mode',
    'private_debounce_image_wait_ms',
  ]);

  /* Choices, bounds, and role-shared layers match backend contract. */
  assert.deepEqual(plain(instance.state.container.fields.private_debounce_image_mode.choices), {
    timed: '限时等待（超时后送入对话）',
    infinite: '无限图片防抖（等补文字或凑满 8 张）',
  });
  for (const name of [
    'private_debounce_text_enabled', 'private_debounce_image_enabled',
    'private_debounce_image_mode', 'private_debounce_image_wait_ms',
  ]) {
    assert.deepEqual(plain(instance.state.container.fields[name].editable), ['role', 'window']);
  }
  assert.equal(instance.state.container.fields.private_debounce_image_wait_ms.minimum, 10);
  assert.equal(instance.state.container.fields.private_debounce_image_wait_ms.maximum, 120000);

  /* Progressive visibility dependency metadata. */
  assert.deepEqual(plain(h.page.dependencyOf('private_debounce_text_enabled').conditions.map(c => c.field)),
    ['private_debounce_enabled']);
  assert.deepEqual(plain(h.page.dependencyOf('private_debounce_preset').conditions.map(c => c.field)),
    ['private_debounce_enabled', 'private_debounce_text_enabled']);
  assert.deepEqual(plain(h.page.dependencyOf('private_debounce_semantic_mode').conditions.map(c => c.field)),
    ['private_debounce_enabled', 'private_debounce_text_enabled']);
  assert.deepEqual(plain(h.page.dependencyOf('private_debounce_min_ms').conditions.map(c => c.field)),
    ['private_debounce_enabled', 'private_debounce_text_enabled', 'private_debounce_preset']);
  assert.deepEqual(plain(h.page.dependencyOf('private_debounce_image_enabled').conditions.map(c => c.field)),
    ['private_debounce_enabled']);
  assert.deepEqual(plain(h.page.dependencyOf('private_debounce_image_mode').conditions.map(c => c.field)),
    ['private_debounce_enabled', 'private_debounce_image_enabled']);
  assert.deepEqual(plain(h.page.dependencyOf('private_debounce_image_wait_ms').conditions.map(c => [c.field, c.expected])),
    [['private_debounce_enabled', true], ['private_debounce_image_enabled', true], ['private_debounce_image_mode', 'timed']]);

  /* Default state: text preset/semantic and image mode/wait_ms visible; timed badge active. */
  const initialHtml = h.slots.settings.innerHTML;
  assert.doesNotMatch(initialHtml, /data-wb-row="private_debounce_text_enabled" hidden/);
  assert.doesNotMatch(initialHtml, /data-wb-row="private_debounce_preset" hidden/);
  assert.doesNotMatch(initialHtml, /data-wb-row="private_debounce_image_enabled" hidden/);
  assert.doesNotMatch(initialHtml, /data-wb-row="private_debounce_image_mode" hidden/);
  assert.doesNotMatch(initialHtml, /data-wb-row="private_debounce_image_wait_ms" hidden/);
  assert.match(initialHtml, /data-wb-field-note="private_debounce_image_mode"/);
  assert.match(initialHtml, /data-reply-debounce-image-badge/);
  assert.match(initialHtml, /限时等待：纯静态图独立等待 1\.8 秒（1800 毫秒）/);

  /* Turning text_enabled OFF hides text controls while preserving image controls and preset. */
  const textToggle = {
    tagName: 'INPUT', type: 'checkbox', checked: false,
    dataset: {wbField: 'private_debounce_text_enabled'}, closest: () => null,
  };
  h.listeners['settings:change']({target: textToggle});
  h.listeners['root:change']({target: textToggle});
  const textOffHtml = h.slots.settings.innerHTML;
  assert.match(textOffHtml, /data-wb-row="private_debounce_preset" hidden/);
  assert.match(textOffHtml, /data-wb-row="private_debounce_semantic_mode" hidden/);
  assert.match(textOffHtml, /data-wb-row="private_debounce_min_ms" hidden/);
  assert.doesNotMatch(textOffHtml, /data-wb-row="private_debounce_image_enabled" hidden/);
  assert.doesNotMatch(textOffHtml, /data-wb-row="private_debounce_image_mode" hidden/);
  assert.doesNotMatch(textOffHtml, /data-wb-row="private_debounce_image_wait_ms" hidden/);
  assert.equal(instance.state.draft.private_debounce_preset, 'balanced');

  /* Switching image_mode to infinite hides image_wait_ms, updates badge, and keeps preset untouched. */
  const imageModeSelect = {
    tagName: 'SELECT', value: 'infinite',
    dataset: {wbField: 'private_debounce_image_mode'}, closest: () => null,
  };
  h.listeners['settings:change']({target: imageModeSelect});
  h.listeners['root:change']({target: imageModeSelect});
  const infiniteHtml = h.slots.settings.innerHTML;
  assert.match(infiniteHtml, /data-wb-row="private_debounce_image_wait_ms" hidden/);
  assert.match(infiniteHtml, /无限图片防抖：普通静态图持续暂存/);
  assert.match(infiniteHtml, /表情包、贴纸与 GIF 动图立即直通/);
  assert.match(infiniteHtml, /凑满 8 张/);
  assert.equal(instance.state.draft.private_debounce_preset, 'balanced');

  /* Switching image_mode back to timed reveals image_wait_ms; editing wait_ms refreshes image mode badge live. */
  imageModeSelect.value = 'timed';
  h.listeners['settings:change']({target: imageModeSelect});
  h.listeners['root:change']({target: imageModeSelect});
  assert.doesNotMatch(h.slots.settings.innerHTML, /data-wb-row="private_debounce_image_wait_ms" hidden/);

  const imageBadgeSlot = {innerHTML: '', querySelectorAll: () => []};
  const origRootQs = h.root.querySelector;
  h.root.querySelector = sel => sel === '[data-wb-field-note="private_debounce_image_mode"]'
    ? imageBadgeSlot : origRootQs(sel);
  const waitInput = {
    tagName: 'INPUT', value: '3500', valueAsNumber: 3500,
    dataset: {wbField: 'private_debounce_image_wait_ms'}, closest: () => null,
  };
  h.listeners['settings:input']({target: waitInput});
  h.listeners['root:input']({target: waitInput});
  assert.equal(instance.state.draft.private_debounce_image_wait_ms, 3500);
  assert.match(imageBadgeSlot.innerHTML, /3\.5 秒（3500 毫秒）/);
  assert.equal(instance.state.draft.private_debounce_preset, 'balanced');
  h.root.querySelector = origRootQs;

  /* Saving the split fields sends clean payload without touching preset. */
  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {
    private_debounce_text_enabled: false,
    private_debounce_image_wait_ms: 3500,
  });
  h.requests[1].resolve({
    result: {operation_id: 'private-split-save', replayed: false},
    status: status({private_debounce_text_enabled: false, private_debounce_image_wait_ms: 3500}, 'd'.repeat(64)),
  });
  await saving;
  await drains();

  /* Turning image_enabled OFF hides image_mode and image_wait_ms. */
  const imageToggle = {
    tagName: 'INPUT', type: 'checkbox', checked: false,
    dataset: {wbField: 'private_debounce_image_enabled'}, closest: () => null,
  };
  h.listeners['settings:change']({target: imageToggle});
  h.listeners['root:change']({target: imageToggle});
  const imageOffHtml = h.slots.settings.innerHTML;
  assert.match(imageOffHtml, /data-wb-row="private_debounce_image_mode" hidden/);
  assert.match(imageOffHtml, /data-wb-row="private_debounce_image_wait_ms" hidden/);

  /* Turning master switch OFF hides both text_enabled and image_enabled. */
  const masterToggle = {
    tagName: 'INPUT', type: 'checkbox', checked: false,
    dataset: {wbField: 'private_debounce_enabled'}, closest: () => null,
  };
  h.listeners['settings:change']({target: masterToggle});
  h.listeners['root:change']({target: masterToggle});
  const masterOffHtml = h.slots.settings.innerHTML;
  assert.match(masterOffHtml, /data-wb-row="private_debounce_text_enabled" hidden/);
  assert.match(masterOffHtml, /data-wb-row="private_debounce_image_enabled" hidden/);

  /* Badge helper direct assertions for timed & infinite modes. */
  const timedMeta = h.page.debounceImageModeStatusMeta('timed', {private_debounce_image_wait_ms: 2500});
  assert.equal(timedMeta.tone, 'muted');
  assert.match(timedMeta.text, /2\.5 秒（2500 毫秒）/);
  assert.match(timedMeta.text, /表情包、贴纸与 GIF 动图/);
  const infiniteMeta = h.page.debounceImageModeStatusMeta('infinite', {});
  assert.equal(infiniteMeta.tone, 'ok');
  assert.match(infiniteMeta.text, /凑满 8 张/);
  assert.match(infiniteMeta.text, /撤回或会话重置/);

  /* Search entries index all 4 fields with Chinese aliases and complete help guidance. */
  const entries = h.page.searchEntries();
  const byName = Object.fromEntries(entries.map(item => [item.field, item]));
  assert.equal(byName.private_debounce_text_enabled.section, 'private_debounce');
  assert.ok(byName.private_debounce_text_enabled.aliases.includes('文本消息防抖'));
  assert.equal(byName.private_debounce_image_enabled.section, 'private_debounce');
  assert.ok(byName.private_debounce_image_enabled.aliases.includes('图片防抖'));
  assert.match(byName.private_debounce_image_enabled.help, /表情包.*GIF/);
  assert.equal(byName.private_debounce_image_mode.section, 'private_debounce');
  assert.ok(byName.private_debounce_image_mode.aliases.includes('无限图片防抖'));
  assert.match(byName.private_debounce_image_mode.help, /8 张/);
  assert.match(byName.private_debounce_image_mode.help, /撤回/);
  assert.match(byName.private_debounce_image_mode.help, /\/new/);
  assert.equal(byName.private_debounce_image_wait_ms.section, 'private_debounce');
  assert.ok(byName.private_debounce_image_wait_ms.aliases.includes('图片防抖等待'));

  /* Legacy payload omitting private_debounce_text_enabled keeps text controls visible without dirtying draft. */
  const legacy = harness();
  legacy.page.mount(legacy.root, {view: 'decision'});
  await drains();
  const oldStatus = status();
  delete oldStatus.settings.private_debounce_text_enabled;
  legacy.requests[0].resolve(oldStatus);
  await drains();
  assert.equal(legacy.page.selectSection('private_debounce'), true);
  assert.equal(live(legacy).state.draft.private_debounce_text_enabled, true);
  assert.equal(live(legacy).state.dirty(), false);
  assert.doesNotMatch(legacy.slots.settings.innerHTML, /data-wb-row="private_debounce_preset" hidden/);

  h.page.unmount();
  legacy.page.unmount();
});

test('private text debounce order validation warning is suppressed when private_debounce_text_enabled is false', async () => {
  const h = harness();
  h.page.mount(h.root, {view: 'decision'});
  await drains();
  h.requests[0].resolve(status({
    private_debounce_enabled: true,
    private_debounce_text_enabled: true,
    private_debounce_preset: 'custom',
    private_debounce_min_ms: 900,
    private_debounce_max_ms: 200,
    private_debounce_total_ms: 500,
  }));
  await drains();
  assert.equal(h.page.selectSection('private_debounce'), true);

  assert.match(h.slots.settings.innerHTML, /最短等待（900 毫秒）不能大于最长等待（200 毫秒）/);
  assert.match(h.slots.settings.innerHTML, /data-reply-debounce-fix="private"/);

  const textToggle = {
    tagName: 'INPUT', type: 'checkbox', checked: false,
    dataset: {wbField: 'private_debounce_text_enabled'}, closest: () => null,
  };
  h.listeners['settings:change']({target: textToggle});
  h.listeners['root:change']({target: textToggle});
  assert.doesNotMatch(h.slots.settings.innerHTML, /不能大于最长等待/);
  assert.doesNotMatch(h.slots.settings.innerHTML, /data-reply-debounce-fix="private"/);

  textToggle.checked = true;
  h.listeners['settings:change']({target: textToggle});
  h.listeners['root:change']({target: textToggle});
  assert.match(h.slots.settings.innerHTML, /最短等待（900 毫秒）不能大于最长等待（200 毫秒）/);
  assert.match(h.slots.settings.innerHTML, /data-reply-debounce-fix="private"/);

  h.page.unmount();
});

test('ASMR voice section renders collapsed by default, progressively discloses controls, saves changes, and indexes search aliases', async () => {
  const h = await loaded(harness());
  h.page.setExpressionModule('expression-voice');
  const html = h.slots.settings.innerHTML;

  /* Default: collapsed <details> card with 未启用 pill and all 6 sub-controls hidden. */
  assert.match(html, /<details class="wb-group wb-group-collapsible(?: is-single-field)?" data-wb-group="voice_asmr">/);
  assert.doesNotMatch(html, /<details class="wb-group wb-group-collapsible[^"]*" data-wb-group="voice_asmr" open>/);
  assert.match(html, /ASMR 沉浸语音适配/);
  assert.match(html, /<span class="wb-group-state is-off">未启用<\/span>/);
  for (const field of [
    'voice_asmr_mode',
    'voice_asmr_reference_id',
    'voice_asmr_dsp_profile',
    'voice_asmr_ear_motion',
    'voice_asmr_qq_stereo_mode',
    'voice_asmr_room_tone',
  ]) {
    assert.match(html, new RegExp(`data-wb-row="${field}" hidden`));
  }

  /* Toggling voice_asmr_enabled ON opens the card, updates status pill, and reveals sub-controls. */
  const asmrToggle = {
    tagName: 'INPUT', type: 'checkbox', checked: true,
    dataset: {wbField: 'voice_asmr_enabled'}, closest: () => null,
  };
  h.listeners['settings:change']({target: asmrToggle});
  const onHtml = h.slots.settings.innerHTML;
  assert.match(onHtml, /<details class="wb-group wb-group-collapsible" data-wb-group="voice_asmr" open>/);
  assert.match(onHtml, /<span class="wb-group-state is-on">已启用<\/span>/);
  assert.doesNotMatch(onHtml, /data-wb-row="voice_asmr_dsp_profile" hidden/);
  assert.doesNotMatch(onHtml, /data-wb-row="voice_asmr_qq_stereo_mode" hidden/);

  /* Select binaural profile and stereo MP3 file mode, then save. */
  h.listeners['settings:change']({
    target: {tagName: 'SELECT', value: 'binaural_ear', dataset: {wbField: 'voice_asmr_dsp_profile'}, closest: () => null},
  });
  h.listeners['settings:change']({
    target: {tagName: 'SELECT', value: 'stereo_file', dataset: {wbField: 'voice_asmr_qq_stereo_mode'}, closest: () => null},
  });
  const saving = live(h).save(false);
  await drains();
  assert.equal(h.requests[1].route, 'group/reply/configure');
  assert.deepEqual(plain(h.requests[1].body.changes), {
    voice_asmr_enabled: true,
    voice_asmr_dsp_profile: 'binaural_ear',
    voice_asmr_qq_stereo_mode: 'stereo_file',
  });
  h.requests[1].resolve({
    result: {operation_id: 'asmr-op', replayed: false},
    status: status({
      voice_asmr_enabled: true,
      voice_asmr_dsp_profile: 'binaural_ear',
      voice_asmr_qq_stereo_mode: 'stereo_file',
    }, 'c'.repeat(64)),
  });
  await saving;

  /* Search entries index all 7 ASMR fields with Chinese aliases and section id. */
  const entries = h.page.searchEntries();
  const byName = Object.fromEntries(entries.map(item => [item.field, item]));
  for (const field of [
    'voice_asmr_enabled', 'voice_asmr_mode', 'voice_asmr_reference_id',
    'voice_asmr_dsp_profile', 'voice_asmr_ear_motion',
    'voice_asmr_qq_stereo_mode', 'voice_asmr_room_tone',
  ]) {
    assert.equal(byName[field]?.section, 'voice_asmr', `${field} is indexed under voice_asmr`);
  }
  assert.ok(byName.voice_asmr_enabled.aliases.includes('ASMR'));
  assert.ok(byName.voice_asmr_dsp_profile.aliases.includes('降齿音'));
  assert.ok(byName.voice_asmr_qq_stereo_mode.aliases.includes('立体声 MP3 文件'));

  h.page.unmount();
});

test('legacy TTS chains keep their saved text when another voice field changes', async () => {
  const h = harness();
  h.page.mount(h.root, {expressionModule: 'expression-voice'});
  await drains();
  const legacy = 'tts-a，tts-a;offline\ntts-b';
  h.requests[0].resolve(status({voice_enabled: true, voice_fallback_provider_ids: legacy}));
  await drains();
  const instance = live(h);
  const html = h.slots.settings.innerHTML;
  assert.equal((html.match(/data-wb-tts-fb-id="tts-a"/g) || []).length, 1);
  assert.match(html, /data-wb-tts-fb-id="offline"/);
  const changes = {voice_ja_fallback_provider_ids: 'tts-b, tts-a'};
  assert.equal(instance.stageFields(changes), true);
  const saving = instance.save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1]?.body.changes || {}), changes);
  h.requests[1].resolve({result: {operation_id: 'tts-fallback', replayed: false},
    status: status({voice_enabled: true, voice_fallback_provider_ids: legacy, ...changes}, 'b'.repeat(64))});
  await saving;
  assert.equal(instance.state.base.voice_fallback_provider_ids, legacy);
  h.page.unmount();
});

test('ordered TTS fallback picker manages priority list, dedup, max-5 cap, manual paste, offline IDs, reset, and lossless wire format', async () => {
  const h = harness({expressionModule: 'expression-voice'});
  h.page.mount(h.root, {expressionModule: 'expression-voice'});
  await drains();
  const baseStatus = status({
    voice_enabled: true,
    voice_provider_id: 'SyuanDrama3',
    voice_fallback_provider_ids: 'FishAudio_CN, offline-legacy-id',
    voice_ja_fallback_provider_ids: '',
  });
  baseStatus.tts = {
    state: 'ready',
    providers: [
      {id: 'SyuanDrama3', model: 'drama-3', voice: '可莉'},
      {id: 'FishAudio_CN', model: 's1-mini', voice: '温柔女声'},
      {id: 'FishAudio_JP', model: 's1-jp', voice: '甜美日语'},
      {id: 'Breeze_Warm', model: 'breeze-v2', voice: '清晨轻语'},
      {id: 'EdgeTTS_Alt', model: 'edge-neural', voice: 'Xiaoxiao'},
    ],
  };
  baseStatus.provenance.voice_fallback_provider_ids = {layer: 'role', explicit: true};
  baseStatus.provenance.voice_ja_fallback_provider_ids = {layer: 'role', explicit: false};
  h.requests[0].resolve(baseStatus);
  await drains();

  const inst = live(h);
  let html = h.slots.settings.innerHTML;
  assert.match(html, /data-wb-tts-fallback="voice_fallback_provider_ids"/);
  assert.match(html, /data-wb-tts-fallback="voice_ja_fallback_provider_ids"/);
  assert.match(html, /FishAudio_CN · s1-mini · 温柔女声/);
  assert.match(html, /<code class="wb-tts-fb-id"[^>]*>FishAudio_CN<\/code>/);
  assert.match(html, /offline-legacy-id[\s\S]*未在当前 TTS 列表/);
  assert.match(html, /留空时直接沿用通用备用顺序/);
  assert.match(html, /value="FishAudio_CN" disabled>FishAudio_CN · s1-mini · 温柔女声（已添加）<\/option>/);
  assert.doesNotMatch(html, /<textarea[^>]*data-wb-field="voice_(?:ja_)?fallback_provider_ids"/);

  /* Selecting from dropdown adds immediately and marks field dirty. */
  h.listeners['settings:change']({
    type: 'change',
    target: {tagName: 'SELECT', value: 'Breeze_Warm', dataset: {wbTtsFbSelect: 'voice_fallback_provider_ids'}, closest: () => null},
  });
  assert.equal(inst.state.draft.voice_fallback_provider_ids, 'FishAudio_CN, offline-legacy-id, Breeze_Warm');

  /* Editing inherited Japanese fallback removes is-inherited and marks is-dirty. */
  assert.match(h.slots.settings.innerHTML, /class="wb-field is-inherited[^"]*" data-wb-row="voice_ja_fallback_provider_ids"/);
  h.listeners['settings:change']({
    type: 'change',
    target: {tagName: 'SELECT', value: 'FishAudio_JP', dataset: {wbTtsFbSelect: 'voice_ja_fallback_provider_ids'}, closest: () => null},
  });
  assert.equal(inst.state.draft.voice_ja_fallback_provider_ids, 'FishAudio_JP');
  assert.match(h.slots.settings.innerHTML, /class="wb-field is-dirty[^"]*" data-wb-row="voice_ja_fallback_provider_ids"/);
  assert.doesNotMatch(h.slots.settings.innerHTML, /class="wb-field[^"]*is-inherited[^"]*" data-wb-row="voice_ja_fallback_provider_ids"/);

  /* Move up swaps index 1 and index 0. */
  const clickTarget = attrs => ({
    closest: sel => (attrs[sel] || null),
  });
  h.listeners['settings:click']({
    target: clickTarget({
      '[data-wb-tts-fb-move]': {dataset: {wbTtsFbField: 'voice_fallback_provider_ids', wbTtsFbIndex: '1', wbTtsFbMove: 'up'}},
    }),
  });
  assert.equal(inst.state.draft.voice_fallback_provider_ids, 'offline-legacy-id, FishAudio_CN, Breeze_Warm');

  /* Manual paste splits comma/newline, deduplicates, enforces max 5, and gives calm inline feedback. */
  h.listeners['settings:keydown']({
    key: 'Enter', isComposing: false, preventDefault() {},
    target: clickTarget({
      '[data-wb-tts-fb-manual-input]': {
        dataset: {wbTtsFbManualInput: 'voice_fallback_provider_ids'},
        value: 'FishAudio_CN, EdgeTTS_Alt\ncustom-5, custom-6-overflow',
      },
    }),
  });
  assert.equal(inst.state.draft.voice_fallback_provider_ids, 'offline-legacy-id, FishAudio_CN, Breeze_Warm, EdgeTTS_Alt, custom-5');
  assert.match(h.slots.settings.innerHTML, /data-wb-tts-fb-count="voice_fallback_provider_ids">5 \/ 5<\/span>/);
  assert.match(h.slots.settings.innerHTML, /已忽略 1 个重复项，超出 5 个上限的 1 项已略过/);

  /* Remove index 4 reduces back to 4 items. */
  h.listeners['settings:click']({
    target: clickTarget({
      '[data-wb-tts-fb-remove]': {dataset: {wbTtsFbRemove: 'voice_fallback_provider_ids', wbTtsFbIndex: '4'}},
    }),
  });
  assert.equal(inst.state.draft.voice_fallback_provider_ids, 'offline-legacy-id, FishAudio_CN, Breeze_Warm, EdgeTTS_Alt');

  /* Saving sends lossless comma-separated string wire payload. */
  const saving = inst.save(false);
  await drains();
  assert.deepEqual(plain(h.requests[1].body.changes), {
    voice_fallback_provider_ids: 'offline-legacy-id, FishAudio_CN, Breeze_Warm, EdgeTTS_Alt',
    voice_ja_fallback_provider_ids: 'FishAudio_JP',
  });
  h.requests[1].resolve({
    result: {operation_id: 'fb-op', replayed: false},
    status: {
      ...baseStatus,
      edit_token: 'b'.repeat(64),
      settings: {
        ...baseStatus.settings,
        voice_fallback_provider_ids: 'offline-legacy-id, FishAudio_CN, Breeze_Warm, EdgeTTS_Alt',
        voice_ja_fallback_provider_ids: 'FishAudio_JP',
      },
    },
  });
  await saving;

  /* ↺ 恢复继承 resets field draft and marks reset_to_inherit cleanly. */
  h.listeners['settings:click']({
    target: clickTarget({
      '[data-wb-reset]': {dataset: {wbReset: 'voice_fallback_provider_ids'}},
    }),
  });
  assert.ok(plain(inst.state.resetFields).includes('voice_fallback_provider_ids'));

  /* Search entries index both fallback fields with Chinese aliases. */
  const byField = Object.fromEntries(h.page.searchEntries().map(item => [item.field, item]));
  assert.equal(byField.voice_fallback_provider_ids?.section, 'voice_engine');
  assert.equal(byField.voice_fallback_provider_ids?.label, '语音备用模型顺序');
  assert.equal(byField.voice_ja_fallback_provider_ids?.section, 'voice_engine');
  assert.equal(byField.voice_ja_fallback_provider_ids?.label, '日语语音备用模型顺序');
  h.page.unmount();
});
