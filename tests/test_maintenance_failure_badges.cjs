const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/maintenance-page.js'), 'utf8');
const currencySource = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/quota-currency.js'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));

const localDay = value => {
  const date = value || new Date();
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-');
};
const localStamp = value => {
  const date = value || new Date();
  return `${localDay(date)}T${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}:${String(date.getSeconds()).padStart(2, '0')}`;
};

function createHarness(recentCalls) {
  const listeners = {};
  const bridge = {
    apiGet: async rawRoute => {
      const route = (rawRoute || '').split('?')[0];
      if (route.endsWith('/maintenance')) {
        return {
          generated_at: localStamp(),
          summary: {calls: recentCalls.length, tokens: 0, failures: recentCalls.length},
          totals: {calls: recentCalls.length, tokens: 0, failures: recentCalls.length},
          daily: [],
          history: [],
          windows: {},
          providers: [],
          recent: recentCalls,
          budget: {},
          runtime: {},
        };
      }
      if (route.endsWith('/balance')) return {configured: false, available: false, state: 'not_configured'};
      if (route.endsWith('/model')) return {tasks: [], providers: []};
      if (route.endsWith('/voice')) return {providers: []};
      if (route.endsWith('/image')) return {actions: []};
      return {};
    },
    apiPost: async () => ({}),
  };
  const window = {
    navigate() {},
    CompanionProduct: {
      role: () => ({model_api: '/astrbot_plugin_private_companion/model', config_api: '/astrbot_plugin_private_companion/config', role_id: 'role-a'}),
      bridgeNow: () => bridge,
    },
    lucide: {createIcons() {}},
    CompanionConfirm: () => Promise.resolve(true),
    setTimeout: (cb, delay = 0) => { if (!delay) cb(); return 0; },
    clearTimeout() {},
  };
  const root = {
    innerHTML: '',
    addEventListener(type, handler) { listeners[type] = handler; },
    removeEventListener(type) { delete listeners[type]; },
    querySelector() { return null; },
    click(selector, dataset = {}) {
      listeners.click({target: {closest: value => value === selector ? {dataset} : null}});
    },
    input(value, selector = '[data-call-search]') {
      listeners.input({target: {
        value, selectionStart: value.length, selectionEnd: value.length,
        matches: candidate => candidate === selector,
      }});
    },
  };
  const vmCtx = {
    window, document: {createElement: () => ({click() {}})},
    URL: {createObjectURL: () => '', revokeObjectURL() {}},
    Blob: class {}, Intl, Date, Number, Object, String, Math, Array, Set, Map, Promise, URLSearchParams,
  };
  vm.runInNewContext(currencySource, vmCtx);
  vm.runInNewContext(source, vmCtx);
  return {page: window.CompanionMaintenancePage, root};
}

test('maintenance renders transparent timeout, HTTP 502, JSON contract, empty output, and refusal badges', async () => {
  const now = new Date();
  const stampAt = offsetMs => localStamp(new Date(now.getTime() - offsetMs));
  const recent = [
    {
      at: stampAt(1000), kind: 'role.self_review', provider: 'glm-primary', tokens: null, state: 'unknown',
      latency_ms: 60004, failure: 'provider_wait_timed_out',
      response_diagnostics: {
        version: 2, completion_present: false, finish_reason: 'missing', parse_state: 'not_received',
        raw: null, parsed: null, visible: null, failure_code: 'provider_wait_timed_out',
        error_type: 'TimeoutError', error_code: 'timeout_60s', status_code: null,
      },
    },
    {
      at: stampAt(2000), kind: 'memory.reflect', provider: 'relay-gw', tokens: null, state: 'unknown',
      latency_ms: 1200, failure: 'provider_request_failed',
      response_diagnostics: {
        version: 2, completion_present: false, finish_reason: 'missing', parse_state: 'not_received',
        raw: null, parsed: null, visible: null, failure_code: 'provider_request_failed',
        error_type: 'InternalServerError', error_code: null, status_code: 502,
      },
    },
    {
      at: stampAt(3000), kind: 'role.state.maintain', provider: 'glm-primary', tokens: 320, state: 'discarded',
      latency_ms: 4200, failure: 'response_contract_rejected',
      response_diagnostics: {
        version: 2, completion_present: true, finish_reason: 'stop', parse_state: 'contract_rejected',
        raw: {chars: 48, sha256: 'a'.repeat(64), shape: 'text', has_internal_markers: false},
        parsed: null, visible: null, failure_code: 'response_contract_rejected',
        error_type: 'ValueError', error_code: null, status_code: null,
      },
    },
    {
      at: stampAt(4000), kind: 'calendar.plan', provider: 'glm-primary', tokens: null, state: 'unknown',
      latency_ms: 3500, failure: 'native_response_parse_failed',
      response_diagnostics: {
        version: 2, completion_present: true, finish_reason: 'stop', parse_state: 'native_rejected',
        raw: {chars: 0, sha256: 'b'.repeat(64), shape: 'empty', has_internal_markers: false},
        parsed: null, visible: null, failure_code: 'native_response_parse_failed',
        error_type: 'EmptyModelOutputError', error_code: null, status_code: null,
      },
    },
    {
      at: stampAt(5000), kind: 'proactive.compose', provider: 'glm-primary', tokens: 120, state: 'discarded',
      latency_ms: 900, failure: 'provider_refused',
      response_diagnostics: null,
    },
    {
      at: stampAt(6000), kind: 'role.growth.progress', provider: 'glm-primary', tokens: null, state: 'unknown',
      latency_ms: 150000, failure: 'provider_wait_timed_out',
      response_diagnostics: null,
    },
  ];

  const h = createHarness(recent);
  h.page.mount(h.root);
  await flush();

  // Recent calls panel renders exact transparent badges and never opaque "调用异常"
  h.root.click('[data-maint-nav]', {maintNav: 'recent'});
  const recentHtml = h.root.innerHTML;
  assert.match(recentHtml, /<span class="maint-call-failure">等待超时 60s<\/span>/);
  assert.match(recentHtml, /<span class="maint-call-failure">中转 HTTP 502<\/span>/);
  assert.match(recentHtml, /<span class="maint-call-failure">JSON 格式异常<\/span>/);
  assert.match(recentHtml, /<span class="maint-call-failure">响应为空<\/span>/);
  assert.match(recentHtml, /<span class="maint-call-failure">模型拒答<\/span>/);
  assert.match(recentHtml, /<span class="maint-call-failure">等待超时<\/span>/);
  assert.match(recentHtml, /TimeoutError · timeout_60s/);
  assert.doesNotMatch(recentHtml, /<span class="maint-call-failure">调用异常<\/span>/);

  // Search filter matches composite diagnostic badges directly
  const recentPanel = () => h.root.innerHTML.split('data-maint-view="recent"')[1].split('data-maint-view="prompts"')[0];
  h.root.input('等待超时 60s');
  assert.match(recentPanel(), /等待超时 60s/);
  assert.doesNotMatch(recentPanel(), /中转 HTTP 502/);

  h.root.input('中转 HTTP 502');
  assert.match(recentPanel(), /中转 HTTP 502/);
  assert.doesNotMatch(recentPanel(), /等待超时 60s/);

  h.root.input('');
  // Diagnostics timeline also uses transparent failure titles instead of "调用异常"
  h.root.click('[data-maint-nav]', {maintNav: 'diagnostics'});
  const diagHtml = h.root.innerHTML;
  assert.match(diagHtml, /等待超时 60s/);
  assert.match(diagHtml, /中转 HTTP 502/);
  assert.match(diagHtml, /模型拒答/);
  assert.doesNotMatch(diagHtml, />调用异常</);

  h.page.unmount();
});
