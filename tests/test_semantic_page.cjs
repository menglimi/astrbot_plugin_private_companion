const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/semantic-page.js'), 'utf8');
const styles = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/semantic-page.css'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));

function catalog(kind, name) {
  return {
    state: 'ready', selection_ready: true, settings: {revision: 0}, providers: {},
    catalog: {reaction: {enabled: 1}, slang: {enabled: 1}},
    sessions: ['group-1', 'group-2'], session_id: 'group-1', next_after: null,
    items: [{id: kind + '-1', kind, revision: 1, enabled: true,
      payload: kind === 'reaction' ? {name} : {term: name, meaning: name}}],
  };
}

function harness(group = false, extraGlobals = {}) {
  const requests = [];
  let nextTimerId = 1;
  const timers = new Map();
  const fakeSetTimeout = (fn, ms) => {
    const id = nextTimerId++;
    timers.set(id, {id, fn, ms});
    return id;
  };
  const fakeClearTimeout = id => { timers.delete(id); };
  const window = {
    CompanionProduct: {
      hosted: () => true, scopeKey: () => 'same-role',
      selection: () => ({target_id: 'target', role_id: 'role'}),
      target: () => group ? {scope_kind: 'group', group_id: 'group-1'} : {scope_kind: 'private'},
      unwrap: value => value,
      /* 页面统一走 bridgeFor() 取桥，夹具必须提供。刻意返回同步 thenable：
         用 Promise.resolve 会多引入一个微任务，而下面几个用例断言的是
         「mount 之后 requests[0] 立刻可用」——多一拍就取到 undefined。 */
      bridgeFor: () => ({then: resolve => resolve(window.AstrBotPluginPage)}),
      /* 同步取桥。页面先问它，没有再走 bridgeFor()——这样常规路径不发散时序。 */
      bridgeNow: () => window.AstrBotPluginPage,
    },
    AstrBotPluginPage: {
      apiGet: (route, values) => new Promise((resolve, reject) => requests.push({method: 'GET', route, values, resolve, reject})),
      apiPost: (route, values) => new Promise((resolve, reject) => requests.push({method: 'POST', route, values, resolve, reject})),
    },
    lucide: {createIcons() {}},
    CompanionConfirm: () => Promise.resolve(true),
  };
  /* FormData 的替身：page 用 new FormData(form) 读表单，而这里的 form 是
     提交时构造的桩，所以直接用它的 values 映射。 */
  class FormDataStub {
    constructor(form) { this.map = (form && form.values) || {}; }
    has(name) { return Boolean(this.map[name]); }
    get(name) { return name in this.map ? this.map[name] : null; }
  }
  class FileReaderStub {
    readAsDataURL(file) { this.result = file.dataUrl; this.onload?.(); }
  }
  vm.runInNewContext(fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/workbench-page.js"), "utf8"), {window});
  vm.runInNewContext(source, {
    window, AbortController, FormData: FormDataStub, FileReader: FileReaderStub,
    setTimeout: fakeSetTimeout, clearTimeout: fakeClearTimeout,
    ...extraGlobals,
  });
  function root() {
    const handlers = {};
    return {
      isConnected: true, innerHTML: '',
      addEventListener(type, handler) { handlers[type] = handler; },
      querySelectorAll() { return []; },
      querySelector() { return null; },
      click(selector, dataset) {
        return handlers.click({target: {closest: candidate => candidate === selector ? {dataset} : null}});
      },
      change(id, files) { handlers.change({target: {id, files}}); },
      /* 设置表单的提交：values 是 FormData 的替身内容。
         数值保持原类型，否则 Number() 读到字符串会得到 NaN。 */
      submit(id, values) {
        const map = values || {};
        handlers.submit({preventDefault() {}, target: {id, values: map}});
      },
    };
  }
  return {
    page: window.CompanionSemanticPage,
    window,
    requests,
    root,
    timers,
    flushTimers() {
      const pending = Array.from(timers.values());
      timers.clear();
      for (const entry of pending) entry.fn();
    },
  };
}

test('late response from a previous mount cannot overwrite the current catalog', async () => {
  const {page, requests, root} = harness();
  const first = root(), second = root();
  page.mount(first);
  page.unmount();
  page.mount(second);
  requests[1].resolve(catalog('reaction', 'current reaction'));
  await flush();
  requests[0].resolve(catalog('reaction', 'stale reaction'));
  await flush();
  assert.match(second.innerHTML, /current reaction/);
  assert.doesNotMatch(second.innerHTML, /stale reaction/);
});

test('switching catalogs discards an outstanding item detail', async () => {
  const {page, requests, root} = harness(true);
  const node = root();
  page.mount(node);
  requests[0].resolve(catalog('reaction', 'reaction entry'));
  await flush();
  node.click('[data-semantic-open]', {semanticOpen: 'reaction-1'});
  assert.equal(requests[1].values.kind, 'reaction');
  node.click('[data-semantic-kind]', {semanticKind: 'slang'});
  assert.equal(requests[2].values.kind, 'slang');
  requests[2].resolve(catalog('slang', 'current slang'));
  await flush();
  requests[1].resolve({item: {id: 'reaction-1', revision: 1, enabled: true,
    payload: {name: 'stale detail'}}});
  await flush();
  assert.match(node.innerHTML, /current slang/);
  assert.doesNotMatch(node.innerHTML, /stale detail|id="semanticEditor"/);
});

test('late command receipt cannot reload a newly selected catalog', async () => {
  const {page, requests, root} = harness(true);
  const node = root();
  page.mount(node);
  requests[0].resolve(catalog('reaction', 'reaction entry'));
  await flush();
  node.click('[data-semantic]', {semantic: 'reindex'});
  assert.equal(requests[1].method, 'POST');
  node.click('[data-semantic-kind]', {semanticKind: 'slang'});
  requests[2].resolve(catalog('slang', 'current slang'));
  await flush();
  requests[1].resolve({state: 'scheduled'});
  await flush();
  assert.equal(requests.length, 3);
  assert.match(node.innerHTML, /current slang/);
  assert.doesNotMatch(node.innerHTML, /索引重建已安排/);
});

test('initial read failure offers a retry that loads the catalog', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node);
  requests[0].reject(new Error('read failed'));
  await flush();
  assert.match(node.innerHTML, /读取失败，请重试/);
  assert.doesNotMatch(node.innerHTML, /read failed/);
  assert.match(node.innerHTML, /data-semantic="retry"/);
  node.click('[data-semantic]', {semantic: 'retry'});
  requests[1].resolve(catalog('reaction', 'recovered reaction'));
  await flush();
  assert.match(node.innerHTML, /recovered reaction/);
  assert.doesNotMatch(node.innerHTML, /data-semantic="retry"/);
});

/* 设置表单的桩：全部可编辑字段都参与版本冲突与草稿往返。 */
function settingsCatalog(revision = 3, overrides = {}) {
  return {
    state: 'ready', selection_ready: true, providers: {embedding: [], rerank: [], analysis: []},
    settings: {revision, enabled: true, memory_enabled: true, reactions_enabled: true,
      reactions_private_enabled: true, reactions_group_enabled: false,
      reactions_proactive_enabled: false,
      reactions_collection_private_enabled: false, reactions_collection_group_enabled: false,
      reactions_collection_private_probability: 0.1, reactions_collection_group_probability: 0.1,
      reactions_collection_mode: 'automatic',
      reactions_trigger_probability: 0.2, reactions_cooldown_seconds: 180,
      reactions_delivery_mode: 'separate_after', reactions_image_format: 'image',
      slang_enabled: true, slang_learning: true, slang_web_search_enabled: false,
      vision_review: true,
      embedding_provider: '', rerank_provider: '', analysis_provider: '',
      timeout_seconds: 8, batch_size: 24, learning_interval_seconds: 21600,
      slang_web_search_candidates: 4, slang_web_search_results: 2, ...overrides},
    catalog: {reaction: {enabled: 1}, slang: {enabled: 1}},
    sessions: [], session_id: null, items: [], next_after: null,
  };
}

const FORM = {enabled: true, memory_enabled: true, reactions_enabled: true,
  reactions_private_enabled: true, reactions_group_enabled: false,
  reactions_proactive_enabled: true,
  reactions_collection_private_enabled: true, reactions_collection_group_enabled: false,
  reactions_collection_private_probability: 15, reactions_collection_group_probability: 20,
  reactions_collection_mode: 'confirm',
  reactions_trigger_probability: 60, reactions_cooldown_seconds: 120,
  reactions_delivery_mode: 'same_message', reactions_image_format: 'qq_emoji',
  slang_enabled: true, slang_learning: true, slang_web_search_enabled: false,
  vision_review: true,
  embedding_provider: '', rerank_provider: '', analysis_provider: '',
  timeout_seconds: 12, batch_size: 24, learning_interval_seconds: 360,
  slang_web_search_candidates: 6, slang_web_search_results: 3};

test('a revision conflict re-reads and keeps the values the user just entered', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node);
  requests[0].resolve(settingsCatalog(3));
  await flush();
  node.submit('semanticSettings', FORM);
  assert.equal(node.innerHTML.includes('草稿待核对'), false, 'no draft before submitting');
  assert.equal(requests[1].values.action, 'configure');
  assert.equal(requests[1].values.revision, 3);
  assert.equal(requests[1].values.changes.timeout_seconds, 12, 'the submitted numbers must be numbers');
  assert.equal(requests[1].values.changes.learning_interval_seconds, 21600,
    'the minute control must store seconds');
  assert.match(node.innerHTML, /群词义整理间隔 \/ 分钟[\s\S]*value="360"/);
  /* 联网参考的三项：开关必须是布尔，两个计数必须是数字。夹具缺字段时
     values.get() 返回 null，Number(null) 会得到 0，而后端拒绝 0。 */
  assert.equal(requests[1].values.changes.slang_web_search_enabled, false,
    'the search switch must be a boolean, never a missing key');
  assert.equal(requests[1].values.changes.slang_web_search_candidates, 6);
  assert.equal(requests[1].values.changes.slang_web_search_results, 3);
  assert.equal(requests[1].values.changes.reactions_collection_private_probability, 0.15);
  assert.equal(requests[1].values.changes.reactions_collection_group_probability, 0.2);
  assert.equal(requests[1].values.changes.reactions_collection_mode, 'confirm');
  assert.equal(requests[1].values.changes.reactions_trigger_probability, 0.6);
  assert.equal(requests[1].values.changes.reactions_delivery_mode, 'same_message');
  /* 别处先改过：服务端拒绝这次 CAS。 */
  requests[1].reject(new Error('settings changed; refresh before saving'));
  await flush();
  /* 重读一次拿新版本号。 */
  assert.equal(requests[2].method, 'GET');
  /* 重读返回的是服务端旧值（timeout 8），用户填的是 12。 */
  requests[2].resolve(settingsCatalog(4));
  await flush();
  assert.match(node.innerHTML, /已被别处修改/);
  assert.match(node.innerHTML, /value="12"/, 'the user input must survive the reload');
  assert.match(node.innerHTML, /semantic-conflict/);
  /* 再次提交按新版本号写入，且带的仍是用户的草稿。 */
  node.submit('semanticSettings', FORM);
  assert.equal(requests[3].values.revision, 4);
  assert.equal(requests[3].values.changes.timeout_seconds, 12);
});

test('a successful save clears the draft instead of leaving it labelled', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node);
  requests[0].resolve(settingsCatalog(3));
  await flush();
  node.submit('semanticSettings', {...FORM, timeout_seconds: 15});
  requests[1].resolve({});
  await flush();
  /* 保存成功 → reload 显示服务端值（这里仍是 8），且不再标草稿。 */
  assert.equal(requests[2].method, 'GET');
  requests[2].resolve(settingsCatalog(4, {timeout_seconds: 15}));
  await flush();
  assert.doesNotMatch(node.innerHTML, /草稿待核对/);
  assert.match(node.innerHTML, /value="15"/);
});

test('discarding a draft restores the saved values', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node);
  requests[0].resolve(settingsCatalog(3));
  await flush();
  node.submit('semanticSettings', {...FORM, timeout_seconds: 12});
  requests[1].reject(new Error('settings changed; refresh before saving'));
  await flush();
  requests[2].resolve(settingsCatalog(4));
  await flush();
  assert.match(node.innerHTML, /data-semantic="discard"/);
  node.click('[data-semantic]', {semantic: 'discard'});
  assert.doesNotMatch(node.innerHTML, /草稿待核对/);
  assert.match(node.innerHTML, /value="8"/, 'discard shows the saved value again');
});

test('a non-conflict failure does not fabricate a draft or a reload', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node);
  requests[0].resolve(settingsCatalog(3));
  await flush();
  node.submit('semanticSettings', FORM);
  requests[1].reject(new Error('unsupported reaction delivery setting'));
  await flush();
  assert.equal(requests.length, 2, 'a plain failure must not trigger a re-read');
  assert.match(node.innerHTML, /操作失败，请刷新核对/);
  assert.doesNotMatch(node.innerHTML, /unsupported reaction delivery setting/);
  assert.doesNotMatch(node.innerHTML, /草稿待核对/);
});

test('a machine code is translated instead of shown raw', async () => {
  /* 后端把机器码放在信封的 message 上（页面桥只转发 message），共享的
     CompanionProduct.labels 表不含这里用到的多数码。裸码不该出现在页面上。 */
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node);
  requests[0].reject(new Error('staging_not_initialized'));
  await flush();
  assert.doesNotMatch(node.innerHTML, /staging_not_initialized/);
  assert.match(node.innerHTML, /角色数据尚未加载，请重新读取/);
});

test('unloaded role data offers an inline reload', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node);
  requests[0].reject(new Error('staging_not_initialized'));
  await flush();
  assert.match(node.innerHTML, /data-semantic="retry"/);
  assert.doesNotMatch(node.innerHTML, /data-manage="host"/);

  requests[1] = null;
  const other = root();
  page.mount(other);
  requests[2].reject(new Error('read failed'));
  await flush();
  assert.match(other.innerHTML, /data-semantic="retry"/);
  assert.doesNotMatch(other.innerHTML, /data-manage="host"/);
});

test('an unavailable semantic service offers an inline reload', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node);
  requests[0].reject(Object.assign(new Error('unavailable'), {code: 'supervisor_fenced'}));
  await flush();
  assert.match(node.innerHTML, /语义服务暂不可用/);
  assert.match(node.innerHTML, /data-semantic="retry"/);
  assert.doesNotMatch(node.innerHTML, /读取失败|data-manage="host"/);
});

test('unnamed semantic search results keep internal IDs only in action attributes', async () => {
  const {page, requests, root} = harness();
  const node = root();page.mount(node);
  requests[0].resolve(settingsCatalog());await flush();
  node.submit('semanticSearch', {query:'表情'});
  requests[1].resolve({mode:'keyword',embedded:0,eligible:1,
    items:[{id:'internal-material-opaque',payload:{},score:.5}]});await flush();
  assert.match(node.innerHTML, /data-semantic-open="internal-material-opaque">未命名素材 1 · 0.50<\/button>/);
  assert.doesNotMatch(node.innerHTML, />internal-material-opaque/);
});

test('expression settings expose per-scope collection controls and preserve stored probabilities', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve(settingsCatalog());
  await flush();
  assert.match(node.innerHTML, /从私聊自动收录/);
  assert.match(node.innerHTML, /从群聊自动收录/);
  assert.match(node.innerHTML, /允许主动消息带表情包/);
  assert.match(node.innerHTML, /表情包触发概率 \/ %/);
  assert.match(node.innerHTML, /主动联系使用表情包需开启/);
  assert.match(node.innerHTML, /私聊收录概率 \/ %/);
  assert.match(node.innerHTML, /value="10"/);
  assert.match(node.innerHTML, /semantic-catalog-stats/);
  assert.match(node.innerHTML, /自动识别/);
  assert.match(node.innerHTML, /可用 1 \/ 1 项/);
  assert.match(node.innerHTML, /待人工确认/);
  node.submit('semanticSettings', FORM);
  assert.equal(requests[1].values.changes.reactions_collection_private_probability, 0.15);
  assert.equal(requests[1].values.changes.reactions_collection_group_probability, 0.2);
  assert.equal(requests[1].values.changes.reactions_proactive_enabled, true);
  assert.equal(requests[1].values.changes.reactions_delivery_mode, 'same_message');
  assert.equal(requests[1].values.changes.reactions_private_enabled, true);
});

test('reaction editor can delete the current revision and then reload the catalog', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve(catalog('reaction', 'auto-collected sticker'));
  await flush();
  node.click('[data-semantic-open]', {semanticOpen: 'reaction-1'});
  requests[1].resolve({item: {id: 'reaction-1', revision: 4, enabled: true,
    payload: {name: 'auto-collected sticker', description: 'a wave'}}});
  await flush();
  assert.match(node.innerHTML, /data-semantic="delete"/);
  await node.click('[data-semantic]', {semantic: 'delete'});
  assert.equal(requests[2].values.action, 'delete');
  assert.equal(requests[2].values.id, 'reaction-1');
  assert.equal(requests[2].values.revision, 4);
  requests[2].resolve({deleted: true});
  await flush();
  assert.equal(requests[3].method, 'GET');
  requests[3].resolve({...catalog('reaction', ''), items: [], catalog: {reaction: {enabled: 0}}});
  await flush();
  assert.match(node.innerHTML, /表情素材已删除/);
  assert.match(node.innerHTML, /当前没有素材/);
});

test('batch import reports new, duplicate, failed, and out-of-limit files without stopping', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve({...settingsCatalog(), reaction_collection: {totals: {}, recent: []}});
  await flush();
  node.change('semanticFile', [
    {name: 'new.png', size: 10, dataUrl: 'data:image/png;base64,AA=='},
    {name: 'duplicate.png', size: 10, dataUrl: 'data:image/png;base64,AA=='},
    {name: 'large.png', size: 5 * 1024 * 1024 + 1, dataUrl: ''},
  ]);
  await flush();
  assert.equal(requests[1].values.action, 'import');
  requests[1].resolve({created: true});
  await flush();
  assert.equal(requests[2].values.action, 'import');
  requests[2].resolve({created: false});
  await flush();
  assert.equal(requests[3].method, 'GET');
  requests[3].resolve({...settingsCatalog(), reaction_collection: {totals: {}, recent: []}});
  await flush();
  assert.match(node.innerHTML, /新增 1 张，重复跳过 1 张，失败 1 张/);
});

test('one button recognizes every pending reaction card and exposes progress', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  const pending = ['one', 'two'].map((name, index) => ({
    id: 'reaction-' + (index + 1), kind: 'reaction', revision: 1, enabled: true,
    payload: {name, analysis: 'pending'},
  }));
  assert.equal(requests[0].values.collection_filter, 'enabled');
  requests[0].resolve({...settingsCatalog(), catalog: {reaction: {pending: 2}}, items: pending});
  await flush();
  assert.match(node.innerHTML, /批量识别待补全 \(2\)/);

  node.click('[data-semantic]', {semantic: 'analyze-pending'});
  // Default enabled filter triggers an unfiltered page-1 scan so pending awaiting/disabled items are not missed.
  assert.equal(requests[1].method, 'GET');
  assert.equal(requests[1].values.collection_filter, undefined);
  requests[1].resolve({...settingsCatalog(), catalog: {reaction: {pending: 2}}, items: pending, next_after: null});
  await flush();
  assert.equal(requests[2].values.action, 'analyze');
  assert.equal(requests[2].values.id, 'reaction-1');
  requests[2].resolve({item: {...pending[0], payload: {name: 'one', analysis: 'manual'}}});
  await flush();
  assert.equal(requests[3].values.action, 'analyze');
  assert.equal(requests[3].values.id, 'reaction-2');
  requests[3].resolve({item: {...pending[1], payload: {name: 'two', analysis: 'manual'}}});
  await flush();

  assert.equal(requests[4].method, 'GET');
  assert.equal(requests[4].values.collection_filter, 'enabled');
  requests[4].resolve({...settingsCatalog(), items: pending.map(item => ({
    ...item, payload: {...item.payload, analysis: 'manual'},
  }))});
  await flush();
  assert.match(node.innerHTML, /已识别 2 张/);
  assert.match(node.innerHTML, /批量识别待补全<\/button>/);
});

test('batch analysis scans unloaded pages even when the visible page has no pending assets', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  const full = index => ({
    id: 'reaction-' + String(index).padStart(3, '0'), kind: 'reaction', revision: 1,
    enabled: true, payload: {name: 'asset ' + index, analysis: index >= 25 ? 'pending' : 'manual'},
  });
  const first = Array.from({length: 24}, (_, i) => full(i + 1));
  const second = [full(25), full(26)];
  requests[0].resolve({...settingsCatalog(), catalog: {reaction: {total: 26, pending: 2}},
    items: first, next_after: 'reaction-024'});
  await flush();
  // Switch to "all" tab to exercise cursor continuation from loaded page 1.
  node.click('[data-semantic-filter]', {semanticFilter: 'all'});
  assert.equal(requests[1].method, 'GET');
  assert.equal(requests[1].values.collection_filter, undefined);
  requests[1].resolve({...settingsCatalog(), catalog: {reaction: {total: 26, pending: 2}},
    items: first, next_after: 'reaction-024'});
  await flush();
  assert.match(node.innerHTML, /批量识别待补全 \(2\)/);
  node.click('[data-semantic]', {semantic: 'analyze-pending'});
  assert.equal(requests[2].method, 'GET');
  assert.equal(requests[2].values.kind, 'reaction');
  assert.equal(requests[2].values.after, 'reaction-024');
  requests[2].resolve({...settingsCatalog(), items: second, next_after: null});
  await flush();
  assert.equal(requests[3].values.action, 'analyze');
  assert.equal(requests[3].values.id, 'reaction-025');
  requests[3].resolve({item: {...second[0], payload: {...second[0].payload, analysis: 'analyzed'}}});
  await flush();
  assert.equal(requests[4].values.id, 'reaction-026');
  requests[4].resolve({item: {...second[1], payload: {...second[1].payload, analysis: 'analyzed'}}});
  await flush();
  assert.equal(requests[5].method, 'GET');
  requests[5].resolve({...settingsCatalog(), catalog: {reaction: {total: 26, pending: 0}},
    items: first, next_after: 'reaction-024'});
  await flush();
  assert.match(node.innerHTML, /已识别 2 张/);
  assert.match(node.innerHTML, /批量识别待补全<\/button>/);
  assert.equal(requests.filter(item => item.method === 'POST').length, 2);
});

test('batch analysis aborts on failed pagination before calling any vision model', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve({...settingsCatalog(), catalog: {reaction: {total: 30, pending: 5}},
    items: [{id:'reaction-1',kind:'reaction',payload:{analysis:'pending'}}],
    next_after:'reaction-1'});
  await flush();
  node.click('[data-semantic]', {semantic:'analyze-pending'});
  assert.equal(requests[1].method,'GET');
  requests[1].reject(new Error('temporary failure'));
  await flush();
  assert.match(node.innerHTML, /剩余素材读取失败/);
  assert.equal(requests.filter(item => item.method === 'POST').length, 0);
});

test('automatic collection status is visible without exposing event or asset identifiers', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve({...settingsCatalog(),
    catalog: {reaction: {enabled: 2, disabled: 1, total: 3}},
    reaction_collection: {totals: {private_capture: {added: 4, duplicate: 2}}, recent: [
      {scope: 'private_capture', status: 'duplicate', code: null, updated_at: 1790900000,
        item_id: 'private-material-id'},
    ]},
  });
  await flush();
  assert.match(node.innerHTML, /已自动启用 4 · 重复跳过 2/);
  assert.match(node.innerHTML, /重复跳过/);
  assert.match(node.innerHTML, /可用 2 \/ 3 项/);
  assert.doesNotMatch(node.innerHTML, /private-material-id/);
});

test('learning semantic catalog loads group slang and reaction entries and saves its settings', async () => {
  const {page, requests, root} = harness(true);
  const node = root();
  page.mount(node, {view: 'learning'});
  assert.deepEqual(requests.map(request => request.values.kind), ['slang', 'reaction']);
  const slang = {...settingsCatalog(), items: [{id: 'slang-1', kind: 'slang', revision: 2,
    enabled: true, vector_ready: true, source_valid: true,
    payload: {term: '小灯', meaning: '提醒喝水', usage: '群内昵称', collection_source: 'group_capture'}}]};
  const reactions = {...settingsCatalog(), items: [{id: 'reaction-1', kind: 'reaction', revision: 3,
    enabled: false, vector_ready: false, thumbnail_url: 'data:image/jpeg;base64,AA==',
    payload: {name: '挥手', description: '挥手告别'}}]};
  requests[0].resolve(slang);
  requests[1].resolve(reactions);
  await flush();
  assert.match(node.innerHTML, /小灯/);
  assert.match(node.innerHTML, /挥手/);
  assert.match(node.innerHTML, /<img src="data:image\/jpeg;base64,AA==" alt="" loading="lazy">/);
  assert.match(node.innerHTML, /语义目录与提供方/);
  assert.match(node.innerHTML, /语义记忆与群聊黑话/);
  assert.match(node.innerHTML, /语义反应素材/);
  assert.match(node.innerHTML, /向量就绪/);
  assert.match(node.innerHTML, /semantic-learning-links/);

  node.submit('semanticSettings', {enabled: true, vision_review: false, memory_enabled: false,
    slang_enabled: true, slang_learning: false, slang_web_search_enabled: true,
    embedding_provider: 'embed-a', rerank_provider: '', analysis_provider: '',
    timeout_seconds: 12, batch_size: 32, learning_interval_seconds: 30,
    slang_web_search_candidates: 6, slang_web_search_results: 3});
  assert.equal(requests[2].method, 'POST');
  assert.equal(requests[2].values.action, 'configure');
  assert.equal(requests[2].values.changes.memory_enabled, false);
  assert.equal(requests[2].values.changes.slang_learning, false);
  assert.equal(requests[2].values.changes.embedding_provider, 'embed-a');
  assert.equal(requests[2].values.changes.timeout_seconds, 12);
  assert.equal(requests[2].values.changes.learning_interval_seconds, 1800);
  assert.equal(requests[2].values.changes.reactions_trigger_probability, 0.2,
    'settings hidden in this view remain preserved in the full configuration patch');
});

test('global learning settings read and save without a chat target', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view:'learning', globalSettingsOnly:true, scopeKey:'global-semantic-settings'});
  assert.equal(requests[0].method, 'GET');
  assert.equal(requests[0].values.global, true);
  assert.equal(requests[0].values.target_id, undefined);
  assert.equal(requests[0].values.role_id, undefined);
  requests[0].resolve({...settingsCatalog(), selection_ready:false, scope_kind:'global'});
  await flush();
  assert.match(node.innerHTML, /全局语义策略/);
  assert.doesNotMatch(node.innerHTML, /semantic-learning-catalog|重建当前索引/);
  node.submit('semanticSettings', {...FORM, learning_interval_seconds:30});
  assert.equal(requests[1].method, 'POST');
  assert.equal(requests[1].values.global, true);
  assert.equal(requests[1].values.target_id, undefined);
  assert.equal(requests[1].values.role_id, undefined);
  requests[1].resolve({});
  await flush();
  assert.equal(requests[2].method, 'GET');
  assert.equal(requests[2].values.global, true);
  page.unmount();
});

test('learning semantic layout uses theme tokens and collapses cleanly on narrow screens', () => {
  const block = styles.slice(styles.indexOf('/* 学习页语义目录'));
  assert.match(block, /\.semantic-learning-settings\{display:grid;grid-template-columns:minmax\(0,1fr\) minmax\(0,1fr\)/);
  assert.match(block, /@media\(max-width:900px\)\{\.semantic-learning-settings\{grid-template-columns:minmax\(0,1fr\)\}/);
  assert.match(block, /var\(--t-surface-raised\)/);
  assert.match(block, /var\(--t-focus\)/);
  assert.doesNotMatch(block, /#[0-9a-f]{3,8}\b/i);
});

test('a write command keeps the already loaded catalog pages', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  const listPage = (items, nextAfter) => ({...settingsCatalog(), items, next_after: nextAfter});
  const first = {id: 'reaction-1', kind: 'reaction', revision: 1, enabled: true,
    payload: {name: '第一条素材'}};
  const second = {id: 'reaction-2', kind: 'reaction', revision: 1, enabled: true,
    payload: {name: '第二条素材'}};
  requests[0].resolve(listPage([first], 'reaction-1'));
  await flush();
  assert.match(node.innerHTML, /第一条素材/);

  node.click('[data-semantic]', {semantic: 'more'});
  assert.equal(requests[1].values.after, 'reaction-1');
  requests[1].resolve(listPage([second], null));
  await flush();
  assert.match(node.innerHTML, /第二条素材/);

  /* 「重建当前索引」是写操作：成功后页面会重读，不得丢掉已加载的第二页。 */
  node.click('[data-semantic]', {semantic: 'reindex'});
  assert.equal(requests[2].method, 'POST');
  requests[2].resolve({state: 'scheduled'});
  await flush();
  assert.equal(requests[3].method, 'GET');
  assert.equal(requests[3].values.after, undefined, '刷新先重读第一页');
  requests[3].resolve(listPage([first], 'reaction-1'));
  await flush();
  assert.equal(requests.length, 5, '刷新必须继续重读已加载的第二页');
  assert.equal(requests[4].values.after, 'reaction-1');
  requests[4].resolve(listPage([second], null));
  await flush();
  assert.match(node.innerHTML, /第一条素材/);
  assert.match(node.innerHTML, /第二条素材/);
  page.unmount();
});

test('a failed refresh keeps the catalog rows already on screen', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  const listPage = (items, nextAfter) => ({...settingsCatalog(), items, next_after: nextAfter});
  const kept = {id: 'reaction-1', kind: 'reaction', revision: 1, enabled: true,
    payload: {name: '已显示的素材'}};
  requests[0].resolve(listPage([kept], null));
  await flush();
  assert.match(node.innerHTML, /已显示的素材/);

  node.click('[data-semantic]', {semantic: 'reindex'});
  requests[1].resolve({state: 'scheduled'});
  await flush();
  requests[2].reject(new Error('read failed'));
  await flush();
  assert.match(node.innerHTML, /已显示的素材/, '刷新失败时已显示的素材不得消失');
  page.unmount();
});

/* 一个类型读失败、另一个正常：必须提示，且读到的那个照常显示。 */
test('one catalog kind failing keeps the other kind and reports it', async () => {
  const {page, requests, root} = harness(true);
  const node = root();
  page.mount(node, {view: 'learning'});
  assert.deepEqual(requests.map(request => request.values.kind), ['slang', 'reaction']);
  requests[0].resolve(catalog('slang', '群黑话一条'));
  requests[1].reject(Object.assign(new Error('semantic_model_failed'), {code: 'semantic_model_failed'}));
  await flush();
  assert.match(node.innerHTML, /群黑话一条/, '读到的那个类型照常显示');
  assert.match(node.innerHTML, /部分素材读取失败/, '有类型读失败就必须提示，不能静默');
  assert.match(node.innerHTML, /语义模型调用失败/, '提示里保留具体原因');
  page.unmount();
});

/* 语义库被后台写入占住时，提示不能指向嵌入模型（模型本身可能是好的）。 */
test('a busy semantic catalog reports a retry instead of a model failure', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve(settingsCatalog());
  await flush();
  node.click('[data-semantic]', {semantic: 'reindex'});
  requests[1].reject(Object.assign(new Error('semantic catalog is busy'), {code: 'semantic_store_busy'}));
  await flush();
  assert.match(node.innerHTML, /语义库暂时忙/, '忙锁要说清楚是库忙');
  assert.doesNotMatch(node.innerHTML, /语义模型调用失败/, '不能把库忙说成嵌入模型失败');
  page.unmount();
});

/* 刷新时一个类型失败：已显示的内容要保留，同时给出提示。 */
test('a partially failed refresh keeps what is already on screen', async () => {
  const {page, requests, root} = harness(true);
  const node = root();
  page.mount(node, {view: 'learning'});
  const slangPage = {...catalog('slang', '群黑话一条'), items: [{id: 'slang-1', kind: 'slang', revision: 1,
    enabled: true, payload: {term: '群黑话一条', meaning: '已有含义'}}]};
  const reactionPage = {...catalog('reaction', '表情一条'), items: [{id: 'reaction-1', kind: 'reaction',
    revision: 1, enabled: true, payload: {name: '表情一条'}}]};
  requests[0].resolve(slangPage);
  requests[1].resolve(reactionPage);
  await flush();
  assert.match(node.innerHTML, /群黑话一条/);
  assert.match(node.innerHTML, /表情一条/);

  node.click('[data-semantic]', {semantic: 'reindex'});
  requests[2].resolve({state: 'scheduled'});
  await flush();
  assert.equal(requests[3].values.kind, 'slang', '刷新从已加载的类型开始');
  requests[3].reject(new Error('temporary failure'));
  assert.equal(requests[4].values.kind, 'reaction');
  requests[4].resolve(reactionPage);
  await flush();
  assert.match(node.innerHTML, /群黑话一条/, '读失败的类型仍保留已显示内容');
  assert.match(node.innerHTML, /部分素材读取失败/, '部分失败也要提示');
  page.unmount();
});

/* 删除是唯一需要「墓碑」的操作：刷新若把旧数据又返回来，不能把它带回列表。 */
test('a deleted asset is not resurrected by the following refresh', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  const kept = {id: 'reaction-1', kind: 'reaction', revision: 1, enabled: true,
    payload: {name: '待删除素材'}};
  requests[0].resolve({...settingsCatalog(), items: [kept], next_after: null});
  await flush();
  node.click('[data-semantic-open]', {semanticOpen: 'reaction-1'});
  requests[1].resolve({item: {...kept, revision: 2}});
  await flush();
  await node.click('[data-semantic]', {semantic: 'delete'});
  assert.equal(requests[2].values.action, 'delete');
  requests[2].resolve({deleted: true});
  await flush();
  assert.equal(requests[3].method, 'GET');
  /* 服务端缓存/竞态仍把已删除的那条返回来 */
  requests[3].resolve({...settingsCatalog(), items: [kept], next_after: null});
  await flush();
  assert.doesNotMatch(node.innerHTML, /待删除素材/, '已删除的素材不得被刷新合并回来');
  page.unmount();
});

test('batch import sends source_filename without pinning metadata.name and guards 0-byte or empty payloads', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve({...settingsCatalog(), reaction_collection: {totals: {}, recent: []}});
  await flush();

  node.change('semanticFile', [
    {name: 'IMG_001.png', size: 12, dataUrl: 'data:image/png;base64,AA=='},
    {name: 'empty.png', size: 0, dataUrl: 'data:'},
    {name: 'empty-payload.png', size: 10, dataUrl: 'data:image/png;base64,'},
    {name: 'no-comma.png', size: 10, dataUrl: 'data:'},
  ]);
  await flush();
  assert.equal(requests.length, 2, '0-byte and empty data URL files must not issue broken POST requests');
  assert.equal(requests[1].values.action, 'import');
  assert.equal(requests[1].values.content, 'AA==');
  assert.deepEqual({...requests[1].values.metadata}, {source_filename: 'IMG_001.png'});
  assert.equal(requests[1].values.metadata.name, undefined);
  requests[1].resolve({created: true, item: {id: 'new-1'}});
  await flush();
  assert.equal(requests[2].method, 'GET');
  requests[2].resolve({...settingsCatalog(), reaction_collection: {totals: {}, recent: []}});
  await flush();
  assert.match(node.innerHTML, /新增 1 张，失败 3 张/);

  /* 单张 0 字节文件上传时直接给出明确的中文错误，不得回落成接口不匹配。 */
  node.change('semanticFile', [{name: 'zero.png', size: 0, dataUrl: 'data:'}]);
  await flush();
  assert.equal(requests[3].method, 'GET');
  requests[3].resolve({...settingsCatalog(), reaction_collection: {totals: {}, recent: []}});
  await flush();
  assert.match(node.innerHTML, /图片内容无效、为空或已损坏/);
  assert.doesNotMatch(node.innerHTML, /host_image_invalid|接口不匹配/);
  page.unmount();
});

test('image validation and animation limit error codes translate to Chinese messages', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve({...settingsCatalog(), reaction_collection: {totals: {}, recent: []}});
  await flush();

  node.change('semanticFile', [{name: 'too-many-frames.gif', size: 100, dataUrl: 'data:image/gif;base64,AA=='}]);
  await flush();
  requests[1].reject(Object.assign(new Error('too many frames'), {code: 'host_animation_limit'}));
  await flush();
  requests[2].resolve({...settingsCatalog(), reaction_collection: {totals: {}, recent: []}});
  await flush();
  assert.match(node.innerHTML, /动图帧数或像素超过上限/);
  assert.doesNotMatch(node.innerHTML, /host_animation_limit/);

  node.change('semanticFile', [{name: 'broken.gif', size: 100, dataUrl: 'data:image/gif;base64,AA=='}]);
  await flush();
  requests[3].reject(Object.assign(new Error('corrupt'), {code: 'host_image_invalid'}));
  await flush();
  requests[4].resolve({...settingsCatalog(), reaction_collection: {totals: {}, recent: []}});
  await flush();
  assert.match(node.innerHTML, /图片内容无效、为空或已损坏/);
  assert.doesNotMatch(node.innerHTML, /host_image_invalid/);
  page.unmount();
});

test('refresh after import prepends newly uploaded stickers at the top and revives re-uploaded deletions', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  const old2 = {id: 'old-2', kind: 'reaction', revision: 1, enabled: true, payload: {name: '旧表情二'}};
  const old1 = {id: 'old-1', kind: 'reaction', revision: 1, enabled: true, payload: {name: '旧表情一'}};
  const fresh = {id: 'new-3', kind: 'reaction', revision: 1, enabled: true, payload: {name: '新上传表情'}};
  requests[0].resolve({...settingsCatalog(), items: [old2, old1], next_after: 'r:10'});
  await flush();

  node.change('semanticFile', [{name: 'fresh.png', size: 16, dataUrl: 'data:image/png;base64,AA=='}]);
  await flush();
  requests[1].resolve({created: true, item: fresh});
  await flush();
  assert.equal(requests[2].method, 'GET');
  requests[2].resolve({...settingsCatalog(), items: [fresh, old2], next_after: 'r:11'});
  await flush();
  const posNew = node.innerHTML.indexOf('新上传表情');
  const posOld2 = node.innerHTML.indexOf('旧表情二');
  const posOld1 = node.innerHTML.indexOf('旧表情一');
  assert.ok(posNew >= 0 && posOld2 > posNew && posOld1 > posOld2,
    'newly uploaded item must appear before older items without dropping shifted rows');

  /* 删除后重新上传同一哈希原图，不能被前端墓碑 deletedIds 隐藏。 */
  node.click('[data-semantic-open]', {semanticOpen: 'new-3'});
  requests[3].resolve({item: fresh});
  await flush();
  await node.click('[data-semantic]', {semantic: 'delete'});
  requests[4].resolve({deleted: true});
  await flush();
  requests[5].resolve({...settingsCatalog(), items: [old2, old1], next_after: null});
  await flush();
  assert.doesNotMatch(node.innerHTML, /新上传表情/);

  node.change('semanticFile', [{name: 'fresh.png', size: 16, dataUrl: 'data:image/png;base64,AA=='}]);
  await flush();
  requests[6].resolve({created: true, item: fresh});
  await flush();
  requests[7].resolve({...settingsCatalog(), items: [fresh, old2, old1], next_after: null});
  await flush();
  assert.match(node.innerHTML, /新上传表情/, 're-uploading a deleted asset must clear its tombstone');
  page.unmount();
});

test('recognition ratio and pending summary use live catalog state rather than monotonic collection totals', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 10, enabled: 10, pending: 0, recognized: 10, awaiting_confirmation: 0}},
    reaction_collection: {
      totals: {
        private_capture: {pending_confirmation: 42, added: 5},
        group_capture: {pending_confirmation: 18},
      },
      recent: [],
    },
  });
  await flush();
  assert.match(node.innerHTML, /自动识别 100%/);
  assert.match(node.innerHTML, /<strong>10<\/strong><span>已识别<\/span>/);
  assert.match(node.innerHTML, /<strong>0<\/strong><span>待处理<\/span>/);
  assert.match(node.innerHTML, /待人工确认 42/, 'historical scope stats remain visible separately');
  page.unmount();

  /* 兼容未返回 recognized 的旧宿主，同样不把历史累计值计入待处理或拖低识别率。 */
  const fallbackNode = root();
  page.mount(fallbackNode, {view: 'expression'});
  requests[1].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 10, enabled: 8, pending: 2}},
    reaction_collection: {totals: {private_capture: {pending_confirmation: 50}}, recent: []},
  });
  await flush();
  assert.match(fallbackNode.innerHTML, /自动识别 80%/);
  assert.match(fallbackNode.innerHTML, /<strong>8<\/strong><span>已识别<\/span>/);
  assert.match(fallbackNode.innerHTML, /<strong>2<\/strong><span>待处理<\/span>/);
  page.unmount();
});

test('group view enables role-owned reaction management before selection_ready while keeping slang gated', async () => {
  const {page, requests, root} = harness(true);
  const exprNode = root();
  page.mount(exprNode, {view: 'expression'});
  requests[0].resolve({
    ...settingsCatalog(),
    selection_ready: false,
    reaction_ready: true,
    catalog: {reaction: {total: 1, enabled: 1, pending: 0, recognized: 1}},
    items: [{id: 'reaction-1', kind: 'reaction', revision: 1, enabled: true, payload: {name: '群前素材'}}],
  });
  await flush();
  assert.match(exprNode.innerHTML, /id="semanticFile"/);
  assert.match(exprNode.innerHTML, /群前素材/);
  assert.doesNotMatch(exprNode.innerHTML, /当前群会话尚无可验证的成员输入/);
  page.unmount();

  const allNode = root();
  page.mount(allNode, {view: 'all'});
  requests[1].resolve({
    ...settingsCatalog(),
    selection_ready: false,
    reaction_ready: true,
    items: [{id: 'reaction-1', kind: 'reaction', revision: 1, enabled: true, payload: {name: '表情页就绪'}}],
  });
  await flush();
  assert.match(allNode.innerHTML, /id="semanticFile"/);
  assert.match(allNode.innerHTML, /表情页就绪/);

  allNode.click('[data-semantic-kind]', {semanticKind: 'slang'});
  requests[2].resolve({...settingsCatalog(), selection_ready: false, reaction_ready: true, items: []});
  await flush();
  assert.match(allNode.innerHTML, /当前群会话尚无可验证的成员输入/);
  assert.match(allNode.innerHTML, /data-semantic-kind="reaction"/, 'tabs stay accessible to switch back');
  page.unmount();
});

test('expression view exposes vision review model, fallback, timeout controls, Flash hint, and Chinese error localization', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  requests[0].resolve({
    ...settingsCatalog(5, {
      analysis_provider: 'main-vision',
      vision_review_provider: 'flash-vision',
      vision_review_fallback_provider: 'backup-vision',
      analysis_timeout_seconds: 35,
      vision_review_timeout_seconds: 12,
    }),
    providers: {
      analysis: [
        {id: 'main-vision', name: '主视觉'},
        {id: 'flash-vision', name: 'Flash 快速视觉'},
        {id: 'backup-vision', name: '备用视觉'},
      ],
    },
    errors: {
      reaction_collection: 'TimeoutError',
      reaction_vision: 'http_502',
    },
    reaction_collection_circuit: {
      open: true,
      consecutive_failures: 5,
      cooldown_remaining_seconds: 240,
      reason: 'TimeoutError',
      detail: 'upstream timed out',
    },
    reaction_collection: {
      totals: {private_capture: {failed: 5}},
      recent: [
        {scope: 'private_capture', status: 'failed', code: 'TimeoutError', detail: 'timed out', updated_at: 1790900000},
        {scope: 'group_capture', status: 'failed', code: 'http_429', detail: 'rate limited', updated_at: 1790900100},
      ],
    },
  });
  await flush();
  assert.match(node.innerHTML, /name="analysis_provider"/);
  assert.match(node.innerHTML, /name="vision_review_provider"/);
  assert.match(node.innerHTML, /name="vision_review_fallback_provider"/);
  assert.match(node.innerHTML, /name="analysis_timeout_seconds"[^>]*value="35"/);
  assert.match(node.innerHTML, /name="vision_review_timeout_seconds"[^>]*value="12"/);
  assert.match(node.innerHTML, /Flash 等快速非思考视觉模型/);
  assert.match(node.innerHTML, /视觉或语义模型响应超时/);
  assert.match(node.innerHTML, /上游模型网关错误（HTTP 502）/);
  assert.doesNotMatch(node.innerHTML, /最近异常：[^<]*(TimeoutError|http_502)/);
  assert.match(node.innerHTML, /自动收录冷却熔断中/);
  assert.match(node.innerHTML, /semantic-run-badge is-warn[^>]*>超时</);
  assert.match(node.innerHTML, /semantic-run-badge is-warn[^>]*>限流 429</);

  // Submitting saves the new vision provider & timeout settings.
  node.submit('semanticSettings', {
    ...FORM,
    analysis_provider: 'main-vision',
    vision_review_provider: 'flash-vision',
    vision_review_fallback_provider: 'backup-vision',
    analysis_timeout_seconds: 40,
    vision_review_timeout_seconds: 18,
  });
  assert.equal(requests[1].values.changes.vision_review_provider, 'flash-vision');
  assert.equal(requests[1].values.changes.vision_review_fallback_provider, 'backup-vision');
  assert.equal(requests[1].values.changes.analysis_timeout_seconds, 40);
  assert.equal(requests[1].values.changes.vision_review_timeout_seconds, 18);
  requests[1].resolve({});
  await flush();
  requests[2].resolve(settingsCatalog(6));
  await flush();

  // Reset collection failures button triggers reset_collection_failures action.
  node.click('[data-semantic]', {semantic: 'reset-collection-failures'});
  assert.equal(requests[3].values.action, 'reset_collection_failures');
  requests[3].resolve({cleared_runs: 5, reaction_collection_circuit: {open: false}});
  await flush();
  requests[4].resolve(settingsCatalog(6));
  await flush();
  assert.match(node.innerHTML, /已重置自动收录失败统计与熔断冷却/);
  page.unmount();
});

test('reaction confirmation UX supports filter jump, inline approve/reject, batch actions, and drawer primary CTA', async () => {
  const {page, requests, root} = harness();
  const node = root();
  let scrolled = false;
  node.querySelector = selector => selector === '#semanticReactionCatalog'
    ? {scrollIntoView() { scrolled = true; }}
    : null;
  page.mount(node, {view: 'expression'});

  const awaiting1 = {
    id: 'wait-1', kind: 'reaction', revision: 2, enabled: false,
    payload: {name: '待确认笑脸', description: '大笑', analysis: 'auto_reviewed',
      collection_source: 'private_capture', collection_state: 'awaiting_confirmation'},
  };
  const awaiting2 = {
    id: 'wait-2', kind: 'reaction', revision: 3, enabled: false,
    payload: {name: '待确认比心', description: '比心', analysis: 'auto_reviewed',
      collection_source: 'group_capture', collection_state: 'awaiting_confirmation'},
  };
  const initialData = {
    ...settingsCatalog(),
    catalog: {reaction: {total: 4, enabled: 1, disabled: 3, manually_disabled: 1, pending: 0, recognized: 4, awaiting_confirmation: 2}},
    items: [awaiting1, awaiting2],
  };
  requests[0].resolve(initialData);
  await flush();

  // Awaiting cards show 待确认 badge (not 已停用) and inline quick actions.
  assert.match(node.innerHTML, /semantic-row-state is-awaiting">待确认</);
  assert.match(node.innerHTML, /data-semantic-confirm="wait-1"[^>]*>通过启用</);
  assert.match(node.innerHTML, /data-semantic-reject="wait-1"[^>]*>拒绝删除</);
  assert.match(node.innerHTML, /待人工确认 \(2\)/);
  assert.match(node.innerHTML, /已停用 \(1\)/);

  // Clicking 待处理 stat card or 待人工确认 badge jumps to awaiting_confirmation filter and scrolls.
  node.click('[data-semantic-filter-jump]', {semanticFilterJump: 'awaiting_confirmation'});
  assert.equal(scrolled, true);
  assert.equal(requests[1].method, 'GET');
  assert.equal(requests[1].values.collection_filter, 'awaiting_confirmation');
  requests[1].resolve(initialData);
  await flush();

  // Batch bar and checkboxes appear on awaiting_confirmation tab.
  assert.match(node.innerHTML, /semantic-batch-bar/);
  assert.match(node.innerHTML, /data-semantic-select="wait-1"/);
  assert.match(node.innerHTML, /data-semantic-select="wait-2"/);

  // Inline confirm sends confirm_reaction directly.
  node.click('[data-semantic-confirm]', {semanticConfirm: 'wait-1', semanticRevision: '2'});
  assert.equal(requests[2].values.action, 'confirm_reaction');
  assert.equal(requests[2].values.id, 'wait-1');
  assert.equal(requests[2].values.revision, 2);
  requests[2].resolve({item: {...awaiting1, enabled: true, revision: 3}});
  await flush();
  requests[3].resolve({...initialData, items: [awaiting2]});
  await flush();
  assert.match(node.innerHTML, /已通过并启用该表情素材/);

  // Opening an awaiting item in the edit drawer shows 通过并启用 as primary CTA.
  node.click('[data-semantic-open]', {semanticOpen: 'wait-2'});
  assert.equal(requests[4].method, 'GET');
  requests[4].resolve({item: awaiting2});
  await flush();
  assert.match(node.innerHTML, /semantic-editor-pill is-awaiting">待人工确认</);
  assert.match(node.innerHTML, /data-semantic="editor-confirm"[^>]*>通过并启用</);
  assert.match(node.innerHTML, /data-semantic="editor-reject"[^>]*>拒绝删除</);
  node.click('[data-semantic]', {semantic: 'editor-confirm'});
  assert.equal(requests[5].values.action, 'confirm_reaction');
  assert.equal(requests[5].values.id, 'wait-2');
  assert.equal(requests[5].values.revision, 3);
  requests[5].resolve({item: {...awaiting2, enabled: true, revision: 4}});
  await flush();
  requests[6].resolve({...initialData, items: [], catalog: {reaction: {total: 4, enabled: 3, disabled: 1, manually_disabled: 1, awaiting_confirmation: 0}}});
  await flush();
  assert.match(node.innerHTML, /当前没有待人工确认的表情素材/);
  page.unmount();
});

test('batch confirm and batch reject actions submit selected items from awaiting_confirmation tab', async () => {
  const {page, requests, root} = harness();
  const node = root();
  const handlers = {};
  const origAdd = node.addEventListener.bind(node);
  node.addEventListener = (type, handler) => { handlers[type] = handler; return origAdd(type, handler); };
  page.mount(node, {view: 'expression'});

  const rows = [
    {id: 'a-1', kind: 'reaction', revision: 1, enabled: false,
      payload: {name: '表情甲', analysis: 'auto_reviewed', collection_state: 'awaiting_confirmation'}},
    {id: 'a-2', kind: 'reaction', revision: 2, enabled: false,
      payload: {name: '表情乙', analysis: 'auto_reviewed', collection_state: 'awaiting_confirmation'}},
  ];
  const resp = {
    ...settingsCatalog(),
    catalog: {reaction: {total: 2, enabled: 0, disabled: 2, manually_disabled: 0, awaiting_confirmation: 2}},
    items: rows,
  };
  requests[0].resolve(resp);
  await flush();

  // Switch to awaiting_confirmation tab
  node.click('[data-semantic-filter]', {semanticFilter: 'awaiting_confirmation'});
  assert.equal(requests[1].values.collection_filter, 'awaiting_confirmation');
  requests[1].resolve(resp);
  await flush();

  // Select all via checkbox change event -> triggers batch-confirm
  handlers.change({target: {dataset: {semanticSelectAll: ''}, checked: true}});
  assert.match(node.innerHTML, /批量通过所选 \(2\)/);
  node.click('[data-semantic]', {semantic: 'batch-confirm'});
  assert.equal(requests[2].values.action, 'batch_confirm_reactions');
  assert.deepEqual(JSON.parse(JSON.stringify(requests[2].values.items)), [
    {id: 'a-1', revision: 1},
    {id: 'a-2', revision: 2},
  ]);
  requests[2].resolve({confirmed_count: 2, confirmed_ids: ['a-1', 'a-2'], conflicts: []});
  await flush();
  requests[3].resolve({...resp, items: [rows[0]]});
  await flush();
  assert.match(node.innerHTML, /已批量通过并启用 2 张表情素材/);

  // Single select + batch reject
  handlers.change({target: {dataset: {semanticSelect: 'a-1'}, checked: true}});
  await node.click('[data-semantic]', {semantic: 'batch-reject'});
  assert.equal(requests[4].values.action, 'batch_reject_reactions');
  assert.deepEqual(JSON.parse(JSON.stringify(requests[4].values.items)), [{id: 'a-1', revision: 1}]);
  requests[4].resolve({rejected_count: 1, rejected_ids: ['a-1'], conflicts: []});
  await flush();
  requests[5].resolve({...resp, items: []});
  await flush();
  assert.match(node.innerHTML, /已批量拒绝并删除 1 张表情素材/);
  page.unmount();
});

test('batch analysis scans full unfiltered catalog from page 1 when a non-all filter tab is active', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});

  const awaitingItem = {
    id: 'await-1', kind: 'reaction', revision: 1, enabled: false,
    payload: {name: '已审核待确认', analysis: 'auto_reviewed', collection_state: 'awaiting_confirmation'},
  };
  const pending1 = {
    id: 'pending-1', kind: 'reaction', revision: 1, enabled: true,
    payload: {name: '第一页待补全', analysis: 'pending'},
  };
  const pending2 = {
    id: 'pending-2', kind: 'reaction', revision: 1, enabled: true,
    payload: {name: '第二页待补全', analysis: 'pending'},
  };
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 3, enabled: 2, disabled: 1, pending: 2, awaiting_confirmation: 1}},
    items: [awaitingItem],
    next_after: null,
  });
  await flush();

  // Switch to awaiting_confirmation tab (single page, 0 pending items visible, after.reaction is "").
  node.click('[data-semantic-filter]', {semanticFilter: 'awaiting_confirmation'});
  assert.equal(requests[1].values.collection_filter, 'awaiting_confirmation');
  requests[1].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 3, enabled: 2, disabled: 1, pending: 2, awaiting_confirmation: 1}},
    items: [awaitingItem],
    next_after: null,
  });
  await flush();

  // Trigger analyze-pending while filtered: must scan unfiltered catalog from page 1 without collection_filter.
  node.click('[data-semantic]', {semantic: 'analyze-pending'});
  assert.equal(requests[2].method, 'GET');
  assert.equal(requests[2].values.kind, 'reaction');
  assert.equal(requests[2].values.collection_filter, undefined);
  assert.equal(requests[2].values.after, undefined);
  requests[2].resolve({...settingsCatalog(), items: [awaitingItem, pending1], next_after: 'cursor-p2'});
  await flush();

  assert.equal(requests[3].method, 'GET');
  assert.equal(requests[3].values.kind, 'reaction');
  assert.equal(requests[3].values.collection_filter, undefined);
  assert.equal(requests[3].values.after, 'cursor-p2');
  requests[3].resolve({...settingsCatalog(), items: [pending2], next_after: null});
  await flush();

  assert.equal(requests[4].method, 'POST');
  assert.equal(requests[4].values.action, 'analyze');
  assert.equal(requests[4].values.id, 'pending-1');
  requests[4].resolve({item: {...pending1, payload: {...pending1.payload, analysis: 'analyzed'}}});
  await flush();

  assert.equal(requests[5].method, 'POST');
  assert.equal(requests[5].values.action, 'analyze');
  assert.equal(requests[5].values.id, 'pending-2');
  requests[5].resolve({item: {...pending2, payload: {...pending2.payload, analysis: 'analyzed'}}});
  await flush();

  // Final refresh restores the active awaiting_confirmation filter view.
  assert.equal(requests[6].method, 'GET');
  assert.equal(requests[6].values.collection_filter, 'awaiting_confirmation');
  requests[6].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 3, enabled: 2, disabled: 1, pending: 0, awaiting_confirmation: 1}},
    items: [awaitingItem],
    next_after: null,
  });
  await flush();
  assert.match(node.innerHTML, /已识别 2 张/);
  page.unmount();
});

test('expression view exposes dedup policy setting, tombstone reset with edit_token, and similar_items badge', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});

  const token = 'a'.repeat(64);
  requests[0].resolve({
    ...settingsCatalog(5, {reactions_dedup_mode: 'perceptual'}),
    catalog: {
      reaction: {
        total: 2, enabled: 1, disabled: 1, manually_disabled: 0, awaiting_confirmation: 1,
        tombstone_count: 4,
        tombstone_reasons: {manual_reject: 2, manual_delete: 1, vlm_rejected: 1},
        dedup_edit_token: token,
      },
    },
    reaction_collection: {
      totals: {group_capture: {duplicate: 3, cancelled: 1}},
      recent: [
        {scope: 'group_capture', status: 'duplicate', code: 'perceptual_duplicate', detail: '命中视觉去重', updated_at: 1700000000},
        {scope: 'group_capture', status: 'cancelled', code: 'message_withdrawn', detail: '原消息已撤回', updated_at: 1700000001},
      ],
    },
    items: [
      {
        id: 'await-sim', kind: 'reaction', revision: 1, enabled: false,
        payload: {
          name: '换字新图', description: '带新配字', analysis: 'auto_reviewed',
          collection_state: 'awaiting_confirmation',
          similar_items: [{id: 'lib-1', title: '经典原图', similarity: 0.94, kind: 'caption_variant', label: '疑似同底图换字变体'}],
        },
      },
    ],
  });
  await flush();

  assert.match(node.innerHTML, /去重策略/);
  assert.match(node.innerHTML, /智能视觉去重（默认）/);
  assert.match(node.innerHTML, /仅精确字节去重/);
  assert.match(node.innerHTML, /重置拒绝记忆 \(4\)/);
  assert.match(node.innerHTML, /扫描去重/);
  assert.match(node.innerHTML, /与库内《经典原图》相似（换字变体 94%）/);
  assert.match(node.innerHTML, /视觉去重/);
  assert.match(node.innerHTML, /消息已撤回/);

  // Save dedup mode change
  node.submit('semanticSettings', {...FORM, reactions_dedup_mode: 'exact_only'});
  assert.equal(requests[1].values.action, 'configure');
  assert.equal(requests[1].values.changes.reactions_dedup_mode, 'exact_only');
  requests[1].resolve({settings: {...settingsCatalog(6, {reactions_dedup_mode: 'exact_only'}).settings}});
  await flush();
  requests[2].resolve({
    ...settingsCatalog(6, {reactions_dedup_mode: 'exact_only'}),
    catalog: {reaction: {total: 2, enabled: 1, disabled: 1, awaiting_confirmation: 1, tombstone_count: 4, dedup_edit_token: token}},
    items: [],
  });
  await flush();

  // Trigger tombstone reset with edit_token
  await node.click('[data-semantic]', {semantic: 'clear-tombstones'});
  assert.equal(requests[3].values.action, 'clear_reaction_tombstones');
  assert.equal(requests[3].values.edit_token, token);
  requests[3].resolve({cleared: 4, tombstone_stats: {total: 0}, edit_token: 'b'.repeat(64)});
  await flush();
  requests[4].resolve({
    ...settingsCatalog(6, {reactions_dedup_mode: 'exact_only'}),
    catalog: {reaction: {total: 2, enabled: 1, disabled: 1, awaiting_confirmation: 1, tombstone_count: 0, dedup_edit_token: 'b'.repeat(64)}},
    items: [],
  });
  await flush();
  assert.match(node.innerHTML, /已清空 4 条拒绝记忆/);
  page.unmount();
});

test('scan duplicates panel previews pairs, allows keeper swap, and cleans up with edit_token', async () => {
  const {page, requests, root, timers, flushTimers} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});

  const token1 = 'c'.repeat(64);
  const token2 = 'd'.repeat(64);
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 4, enabled: 2, disabled: 2, awaiting_confirmation: 2, dedup_edit_token: token1}},
    items: [],
  });
  await flush();

  // Click "扫描去重"
  node.click('[data-semantic]', {semantic: 'scan-duplicates'});
  assert.equal(requests[1].values.action, 'scan_reaction_duplicates');
  requests[1].resolve({
    edit_token: token1,
    total_scanned: 4,
    backfilled: 4,
    awaiting_duplicates: [
      {
        awaiting: {id: 'a-dup', revision: 1, title: '待确认重复', resolution: '240×160', thumbnail_url: ''},
        matched: {id: 'lib-keep', revision: 2, enabled: true, title: '库内原图', resolution: '240×160', thumbnail_url: ''},
        match_tier: 'perceptual_hard',
        similarity: 0.998,
      },
    ],
    library_duplicate_groups: [
      {
        group_id: 'lib-high',
        keep: {id: 'lib-high', revision: 3, enabled: true, title: '高清主图', resolution: '1080×1368', usage_count: 5, affinity_score: 2},
        remove: [{id: 'lib-low', revision: 1, enabled: true, title: '低清旧图', resolution: '500×633', usage_count: 1, affinity_score: 0, similarity: 0.999}],
      },
    ],
    similar_pairs: [
      {
        left: {id: 'a-var', title: '换字版'},
        right: {id: 'lib-high', title: '高清主图'},
        kind: 'caption_variant',
        label: '疑似同底图换字变体',
        similarity: 0.93,
      },
    ],
    tombstone_stats: {total: 1},
  });
  await flush();

  assert.match(node.innerHTML, /表情库去重审查/);
  assert.match(node.innerHTML, /一键清理待确认重复 \(1\)/);
  assert.match(node.innerHTML, /库内原图/);
  assert.match(node.innerHTML, /高清主图/);
  assert.match(node.innerHTML, /低清旧图/);
  assert.match(node.innerHTML, /疑似同底图换字变体/);

  // Swap keeper inside library group to lib-low, then merge the group (stages non-blocking undo toast)
  node.click('[data-semantic-dedup-keep]', {semanticDedupKeep: 'lib-low', semanticDedupGroup: 'lib-high'});
  await node.click('[data-semantic-merge-group]', {semanticMergeGroup: 'lib-high'});
  assert.equal(timers.size, 1, 'group merge stages non-blocking undo timer');
  assert.match(node.innerHTML, /semantic-dedup-panel/, 'dedup panel stays open');
  assert.match(node.innerHTML, /已合并 1 组/);
  assert.match(node.innerHTML, /保留《低清旧图》，移除 1 项重复素材/);
  assert.match(node.innerHTML, /库内重复 0 组/, 'header badge counts update live');

  // Let undo timer expire -> submits cleanup_reaction_duplicates with swapped keeper and keeps panel open!
  flushTimers();
  assert.equal(requests[2].values.action, 'cleanup_reaction_duplicates');
  assert.equal(requests[2].values.edit_token, token1);
  assert.equal(requests[2].values.mode, 'merge_library');
  assert.deepEqual(JSON.parse(JSON.stringify(requests[2].values.merge_pairs)), [
    {keep_id: 'lib-low', remove_id: 'lib-high', keep_revision: 1, remove_revision: 3},
  ]);
  requests[2].resolve({
    removed_awaiting_ids: [], removed_awaiting_count: 0,
    merged_pairs: [{keep_id: 'lib-low', remove_id: 'lib-high', keep_revision: 2}],
    merged_count: 1, skipped: [], edit_token: token2,
  });
  await flush();
  requests[3].resolve({...settingsCatalog(), catalog: {reaction: {total: 3, enabled: 1, disabled: 2, awaiting_confirmation: 2}}, items: []});
  await flush();
  assert.match(node.innerHTML, /semantic-dedup-panel/, 'dedup panel remains open after merge commit');
  assert.match(node.innerHTML, /已合并 1 项库内重复表情/);
  assert.match(node.innerHTML, /一键清理待确认重复 \(1\)/, 'remaining awaiting duplicate stays visible in place');
  page.unmount();
});

test('soft-match quick merge supports non-blocking undo toast, primary swap, and delayed commit', async () => {
  const {page, requests, root, timers, flushTimers} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});

  const token1 = 'e'.repeat(64);
  const token2 = 'f'.repeat(64);
  const itemPrimary = {id: 'lib-main', kind: 'reaction', revision: 4, enabled: true, payload: {name: '高清原版'}};
  const itemVariant = {id: 'lib-cap', kind: 'reaction', revision: 2, enabled: true, payload: {name: '换字副本'}};
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 2, enabled: 2, disabled: 0, dedup_edit_token: token1}},
    items: [itemPrimary, itemVariant],
  });
  await flush();

  node.click('[data-semantic]', {semantic: 'scan-duplicates'});
  requests[1].resolve({
    edit_token: token1,
    total_scanned: 2,
    backfilled: 0,
    awaiting_duplicates: [],
    library_duplicate_groups: [],
    similar_pairs: [
      {
        left: {id: 'lib-cap', revision: 2, enabled: true, title: '换字副本', width: 256, height: 256, usage_count: 1, affinity_score: 0},
        right: {id: 'lib-main', revision: 4, enabled: true, title: '高清原版', width: 512, height: 512, usage_count: 8, affinity_score: 3},
        kind: 'caption_variant',
        label: '疑似同底图换字变体',
        similarity: 0.94,
      },
    ],
    tombstone_stats: {total: 0},
  });
  await flush();

  assert.match(node.innerHTML, /保留主图合并/);
  assert.match(node.innerHTML, /标记为不同（忽略）/);
  assert.match(node.innerHTML, /切换主图/);
  const pairKey = 'lib-cap::lib-main';

  // 1. Click 「保留主图合并」: opens non-blocking 「已合并 · 撤销」 toast, optimistically hides duplicate, ZERO POST yet!
  await node.click('[data-semantic-soft-merge]', {semanticSoftMerge: pairKey});
  assert.equal(requests.length, 2, 'soft merge must wait for undo window before committing destructive POST');
  assert.equal(timers.size, 1, 'undo window timer must be armed');
  assert.match(node.innerHTML, /semantic-undo-toast/);
  assert.match(node.innerHTML, /已合并/);
  assert.match(node.innerHTML, /保留《高清原版》，移除《换字副本》/);
  assert.match(node.innerHTML, /data-semantic="undo-soft-merge"[^>]*>撤销</);
  assert.doesNotMatch(node.innerHTML, /data-semantic-open="lib-cap"/, 'removed sticker optimistically hidden');

  // 2. Click 「撤销」 within undo window: cancels timer, sends ZERO POST, restores both catalog row and soft pair!
  node.click('[data-semantic]', {semantic: 'undo-soft-merge'});
  assert.equal(timers.size, 0, 'undo must cancel commit timer');
  assert.equal(requests.length, 2, 'undo must never send a merge POST');
  assert.doesNotMatch(node.innerHTML, /semantic-undo-toast/);
  assert.match(node.innerHTML, /已撤销合并/);
  assert.match(node.innerHTML, /data-semantic-open="lib-cap"/, 'removed sticker restored to catalog');
  assert.match(node.innerHTML, /data-semantic-soft-merge="lib-cap::lib-main"/, 'soft pair restored');

  // 3. Swap primary to lib-cap, click 「保留主图合并」, and let undo window timer expire -> commits merge with swapped primary!
  node.click('[data-semantic-soft-swap]', {semanticSoftSwap: pairKey});
  await node.click('[data-semantic-soft-merge]', {semanticSoftMerge: pairKey});
  assert.match(node.innerHTML, /保留《换字副本》，移除《高清原版》/);
  assert.equal(requests.length, 2);

  flushTimers();
  assert.equal(requests.length, 3);
  assert.equal(requests[2].values.action, 'cleanup_reaction_duplicates');
  assert.equal(requests[2].values.edit_token, token1);
  assert.equal(requests[2].values.mode, 'merge_library');
  assert.deepEqual(JSON.parse(JSON.stringify(requests[2].values.merge_pairs)), [
    {keep_id: 'lib-cap', remove_id: 'lib-main', keep_revision: 2, remove_revision: 4},
  ]);
  requests[2].resolve({
    removed_awaiting_ids: [], removed_awaiting_count: 0,
    merged_pairs: [{keep_id: 'lib-cap', remove_id: 'lib-main', keep_revision: 3}],
    merged_count: 1, skipped: [], edit_token: token2,
  });
  await flush();
  assert.equal(requests[3].method, 'GET');
  requests[3].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 1, enabled: 1, disabled: 0, dedup_edit_token: token2}},
    items: [itemVariant],
  });
  await flush();
  assert.doesNotMatch(node.innerHTML, /semantic-undo-toast/);
  assert.match(node.innerHTML, /已合并相似表情：保留《换字副本》/);
  page.unmount();
});

test('soft-match ignore persists via ignore_reaction_similar_pair and flushes any pending soft merge first', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});

  const token1 = '1'.repeat(64);
  const token2 = '2'.repeat(64);
  const token3 = '3'.repeat(64);
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 3, enabled: 3, disabled: 0, dedup_edit_token: token1}},
    items: [
      {id: 'r-a', kind: 'reaction', revision: 1, enabled: true, payload: {name: '主图甲'}},
      {id: 'r-b', kind: 'reaction', revision: 1, enabled: true, payload: {name: '相似乙'}},
      {id: 'r-c', kind: 'reaction', revision: 1, enabled: true, payload: {name: '换字丙'}},
    ],
  });
  await flush();

  node.click('[data-semantic]', {semantic: 'scan-duplicates'});
  requests[1].resolve({
    edit_token: token1,
    total_scanned: 3,
    backfilled: 0,
    awaiting_duplicates: [],
    library_duplicate_groups: [],
    similar_pairs: [
      {
        left: {id: 'r-a', revision: 1, enabled: true, title: '主图甲', usage_count: 5},
        right: {id: 'r-b', revision: 1, enabled: true, title: '相似乙', usage_count: 1},
        kind: 'similar_visual',
        label: '疑似视觉相似',
        similarity: 0.91,
      },
      {
        left: {id: 'r-a', revision: 1, enabled: true, title: '主图甲', usage_count: 5},
        right: {id: 'r-c', revision: 1, enabled: true, title: '换字丙', usage_count: 2},
        kind: 'caption_variant',
        label: '疑似同底图换字变体',
        similarity: 0.90,
      },
    ],
    tombstone_stats: {total: 0},
  });
  await flush();

  // Stage merge on (r-a, r-b), then immediately click 「标记为不同（忽略）」 on (r-a, r-c)
  await node.click('[data-semantic-soft-merge]', {semanticSoftMerge: 'r-a::r-b'});
  assert.equal(requests.length, 2);

  const ignorePromise = node.click('[data-semantic-soft-ignore]', {semanticSoftIgnore: 'r-a::r-c'});
  // Must flush pending merge first using token1
  assert.equal(requests.length, 3);
  assert.equal(requests[2].values.action, 'cleanup_reaction_duplicates');
  assert.equal(requests[2].values.edit_token, token1);
  requests[2].resolve({
    removed_awaiting_ids: [], removed_awaiting_count: 0,
    merged_pairs: [{keep_id: 'r-a', remove_id: 'r-b', keep_revision: 2}],
    merged_count: 1, skipped: [], edit_token: token2,
  });
  await flush();

  // Then submits ignore_reaction_similar_pair with the fresh token2!
  assert.equal(requests.length, 4);
  assert.equal(requests[3].values.action, 'ignore_reaction_similar_pair');
  assert.equal(requests[3].values.edit_token, token2);
  assert.equal(requests[3].values.left_id, 'r-a');
  assert.equal(requests[3].values.right_id, 'r-c');
  requests[3].resolve({ignored: true, left_id: 'r-a', right_id: 'r-c', edit_token: token3});
  await ignorePromise;
  await flush();

  assert.match(node.innerHTML, /已标记为不同，后续扫描将忽略此对/);
  assert.doesNotMatch(node.innerHTML, /data-semantic-soft-ignore="r-a::r-c"/);
  page.unmount();
});

test('dedup group merge supports instant undo, in-place bulk cleanup, celebratory completion banner, and scroll anchor lock', async () => {
  const {page, window, requests, root, timers, flushTimers} = harness();
  const node = root();
  let panelTop = 240;
  const scrollCalls = [];
  window.scrollBy = (dx, dy) => { scrollCalls.push({dx, dy}); panelTop -= dy; };
  node.querySelector = sel => sel === '.semantic-dedup-panel'
    ? {getBoundingClientRect: () => ({top: panelTop})}
    : null;

  page.mount(node, {view: 'expression'});
  const token1 = 'a'.repeat(64);
  const token2 = 'b'.repeat(64);
  const token3 = 'c'.repeat(64);
  const items = [
    {id: 'g1-keep', kind: 'reaction', revision: 2, enabled: true, payload: {name: '猫猫主图'}},
    {id: 'g1-dup', kind: 'reaction', revision: 1, enabled: true, payload: {name: '猫猫副本'}},
    {id: 'aw-dup', kind: 'reaction', revision: 1, enabled: false, payload: {name: '待确认重复', collection_state: 'awaiting_confirmation'}},
    {id: 'sim-left', kind: 'reaction', revision: 1, enabled: true, payload: {name: '换字左图'}},
  ];
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 4, enabled: 3, disabled: 1, awaiting_confirmation: 1, dedup_edit_token: token1}},
    items,
  });
  await flush();

  node.click('[data-semantic]', {semantic: 'scan-duplicates'});
  requests[1].resolve({
    edit_token: token1,
    total_scanned: 4,
    awaiting_duplicates: [
      {
        awaiting: {id: 'aw-dup', revision: 1, title: '待确认重复', resolution: '200×200'},
        matched: {id: 'g1-keep', revision: 2, enabled: true, title: '猫猫主图', resolution: '512×512'},
        match_tier: 'perceptual_hard',
        similarity: 0.99,
      },
    ],
    library_duplicate_groups: [
      {
        group_id: 'g1-keep',
        keep: {id: 'g1-keep', revision: 2, enabled: true, title: '猫猫主图', resolution: '512×512'},
        remove: [{id: 'g1-dup', revision: 1, enabled: true, title: '猫猫副本', resolution: '256×256', similarity: 0.995}],
      },
    ],
    similar_pairs: [
      {
        left: {id: 'sim-left', revision: 1, enabled: true, title: '换字左图'},
        right: {id: 'g1-keep', revision: 2, enabled: true, title: '猫猫主图'},
        kind: 'caption_variant',
        label: '疑似同底图换字变体',
        similarity: 0.91,
      },
    ],
    tombstone_stats: {total: 0},
  });
  await flush();

  // 1. Single-group merge stages undo toast without POST and supports instant undo restoring group + catalog item.
  await node.click('[data-semantic-merge-group]', {semanticMergeGroup: 'g1-keep'});
  assert.equal(requests.length, 2, 'group merge stages undo before POST');
  assert.equal(timers.size, 1);
  assert.match(node.innerHTML, /semantic-undo-toast/);
  assert.doesNotMatch(node.innerHTML, /data-semantic-merge-group="g1-keep"/);
  assert.doesNotMatch(node.innerHTML, /data-semantic-open="g1-dup"/);
  node.click('[data-semantic]', {semantic: 'undo-soft-merge'});
  assert.equal(timers.size, 0);
  assert.equal(requests.length, 2);
  assert.match(node.innerHTML, /data-semantic-merge-group="g1-keep"/, 'group restored on undo');
  assert.match(node.innerHTML, /data-semantic-open="g1-dup"/, 'catalog item restored on undo');

  // 2. Re-merge group and let timer commit -> panel stays open, edit_token updates, scroll anchor locks on layout shift!
  await node.click('[data-semantic-merge-group]', {semanticMergeGroup: 'g1-keep'});
  // Simulate layout height shrinking above/inside panel during re-render.
  const origQuerySelector = node.querySelector;
  let rectCalls = 0;
  node.querySelector = sel => sel === '.semantic-dedup-panel'
    ? {getBoundingClientRect: () => ({top: rectCalls++ % 2 === 0 ? 240 : 180})}
    : origQuerySelector(sel);
  flushTimers();
  assert.equal(requests[2].values.action, 'cleanup_reaction_duplicates');
  assert.equal(requests[2].values.edit_token, token1);
  requests[2].resolve({
    removed_awaiting_ids: [], removed_awaiting_count: 0,
    merged_pairs: [{keep_id: 'g1-keep', remove_id: 'g1-dup', keep_revision: 3}],
    merged_count: 1, skipped: [], edit_token: token2,
  });
  await flush();
  assert.ok(scrollCalls.some(call => call.dy === -60), 'scrollBy locks .semantic-dedup-panel viewport anchor');
  requests[3].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 3, enabled: 2, disabled: 1, awaiting_confirmation: 1, dedup_edit_token: token2}},
    items: items.filter(i => i.id !== 'g1-dup'),
  });
  await flush();
  assert.match(node.innerHTML, /semantic-dedup-panel/);
  assert.match(node.innerHTML, /一键清理待确认重复 \(1\)/);

  // 3. Clean remaining awaiting duplicates using updated token2 -> celebratory completion banner preserving similar_pairs!
  await node.click('[data-semantic]', {semantic: 'cleanup-awaiting-dups'});
  assert.equal(requests[4].values.action, 'cleanup_reaction_duplicates');
  assert.equal(requests[4].values.edit_token, token2);
  requests[4].resolve({
    removed_awaiting_ids: ['aw-dup'], removed_awaiting_count: 1,
    merged_pairs: [], merged_count: 0, skipped: [], edit_token: token3,
  });
  await flush();
  requests[5].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 2, enabled: 2, disabled: 0, awaiting_confirmation: 0, dedup_edit_token: token3}},
    items: items.filter(i => i.id !== 'g1-dup' && i.id !== 'aw-dup'),
  });
  await flush();
  assert.match(node.innerHTML, /semantic-dedup-done/, 'celebratory completion banner shown at 0 remaining');
  assert.match(node.innerHTML, /已全部清理完毕 · 本次共整理 2 项重复素材/);
  assert.match(node.innerHTML, /完成并关闭/);
  assert.match(node.innerHTML, /重新扫描/);
  assert.match(node.innerHTML, /疑似同底图换字变体/, 'remaining similar_pairs preserved below completion banner');

  // 4. Explicit close-dedup closes the panel cleanly.
  await node.click('[data-semantic]', {semantic: 'close-dedup'});
  assert.doesNotMatch(node.innerHTML, /semantic-dedup-panel/);
  page.unmount();
});

test('editing or deleting an item while dedup panel is open patches dedupScan in place and keeps panel open', async () => {
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});

  const token1 = '1'.repeat(64);
  const token2 = '2'.repeat(64);
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 2, enabled: 2, disabled: 0, dedup_edit_token: token1}},
    items: [
      {id: 'r-left', kind: 'reaction', revision: 1, enabled: true, payload: {name: '左图'}},
      {id: 'r-right', kind: 'reaction', revision: 1, enabled: true, payload: {name: '右图'}},
    ],
  });
  await flush();

  node.click('[data-semantic]', {semantic: 'scan-duplicates'});
  requests[1].resolve({
    edit_token: token1,
    total_scanned: 2,
    awaiting_duplicates: [],
    library_duplicate_groups: [],
    similar_pairs: [
      {
        left: {id: 'r-left', revision: 1, enabled: true, title: '左图'},
        right: {id: 'r-right', revision: 1, enabled: true, title: '右图'},
        kind: 'caption_variant',
        label: '疑似同底图换字变体',
        similarity: 0.92,
      },
    ],
    tombstone_stats: {total: 0},
  });
  await flush();

  // Open left item from dedup panel and delete it -> dedup panel stays open and prunes r-left!
  node.click('[data-semantic-open]', {semanticOpen: 'r-left', semanticKind: 'reaction'});
  requests[2].resolve({item: {id: 'r-left', revision: 1, enabled: true, payload: {name: '左图'}}});
  await flush();
  await node.click('[data-semantic]', {semantic: 'delete'});
  assert.equal(requests[3].values.action, 'delete');
  requests[3].resolve({deleted: true});
  await flush();
  requests[4].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 1, enabled: 1, disabled: 0, dedup_edit_token: token2}},
    items: [{id: 'r-right', kind: 'reaction', revision: 1, enabled: true, payload: {name: '右图'}}],
  });
  await flush();
  assert.match(node.innerHTML, /semantic-dedup-panel/, 'dedup panel must stay open after deleting item');
  assert.doesNotMatch(node.innerHTML, /data-semantic-soft-merge="r-left::r-right"/, 'deleted pair pruned in place');
  assert.match(node.innerHTML, /已扫描 1 项/);
  page.unmount();
});

test('reaction tab defaults to enabled in expression view, keeps all in learning view, orders tabs cleanly, and shows awaiting callout', async () => {
  // 1. Expression view defaults to enabled + tab order + amber highlight dot + empty state CTA when enabled==0 && awaiting>0
  const {page, requests, root} = harness();
  const node = root();
  page.mount(node, {view: 'expression'});
  assert.equal(requests[0].method, 'GET');
  assert.equal(requests[0].values.kind, 'reaction');
  assert.equal(requests[0].values.collection_filter, 'enabled');
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 3, enabled: 0, disabled: 3, awaiting_confirmation: 2, manually_disabled: 1}},
    items: [],
  });
  await flush();

  const tabMatches = [...node.innerHTML.matchAll(/data-semantic-filter="([^"]+)"/g)].map(m => m[1]);
  assert.deepEqual(tabMatches.slice(0, 4), ['enabled', 'awaiting_confirmation', 'disabled', 'all']);
  assert.match(node.innerHTML, /data-semantic-filter="enabled"[^>]*>已启用 \(0\)/);
  assert.match(node.innerHTML, /semantic-filter-tab is-highlight"[^>]*data-semantic-filter="awaiting_confirmation"><span class="semantic-filter-dot"[^>]*><\/span>待人工确认 \(2\)/);
  assert.match(node.innerHTML, /当前没有已启用的表情素材（另有 2 项待人工确认）/);
  assert.match(node.innerHTML, /data-semantic-filter="awaiting_confirmation"[^>]*>去查看待人工确认/);

  // 1-click jump from empty state switches filter to awaiting_confirmation
  node.click('[data-semantic-filter]', {semanticFilter: 'awaiting_confirmation'});
  assert.equal(requests[1].method, 'GET');
  assert.equal(requests[1].values.collection_filter, 'awaiting_confirmation');
  requests[1].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 3, enabled: 0, disabled: 3, awaiting_confirmation: 2, manually_disabled: 1}},
    items: [{id: 'aw-1', kind: 'reaction', revision: 1, enabled: false, payload: {name: '待审图', collection_state: 'awaiting_confirmation'}}],
  });
  await flush();
  assert.match(node.innerHTML, /待审图/);
  page.unmount();

  // 2. Learning view must keep collectionFilter="all" (no collection_filter param) so disabled reactions stay visible!
  const learning = harness();
  const lNode = learning.root();
  learning.page.mount(lNode, {view: 'learning'});
  assert.equal(learning.requests[0].method, 'GET');
  assert.equal(learning.requests[0].values.kind, 'reaction');
  assert.equal(learning.requests[0].values.collection_filter, undefined);
  learning.requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 1, enabled: 0, disabled: 1}},
    items: [{id: 'dis-1', kind: 'reaction', revision: 1, enabled: false, payload: {name: '停用学习素材'}}],
  });
  await flush();
  assert.match(lNode.innerHTML, /停用学习素材/);
  learning.page.unmount();
});

test('dedup in-place collapse CSS respects reduced motion and theme tokens', () => {
  assert.match(styles, /\.semantic-dedup-group\.is-merging-out/);
  assert.match(styles, /180ms/);
  assert.match(styles, /@media\(prefers-reduced-motion:reduce\)\{[^}]*\.semantic-dedup-group/);
  assert.match(styles, /:root\[data-motion="off"\]\s+\.semantic-dedup-group/);
  assert.match(styles, /\.semantic-filter-dot\{[^}]*var\(--t-warn\)/);
  assert.match(styles, /\.semantic-dedup-done\{/);
});

test('rapid double-merge during 180ms collapse animation guards concurrent merges and commits sequential merges without drop', async () => {
  const {page, requests, root, timers, flushTimers} = harness(false, {
    document: {
      documentElement: {dataset: {motion: 'full'}},
      body: {classList: {contains: () => false}},
    },
  });
  const node = root();
  const token1 = '1'.repeat(64);
  const token2 = '2'.repeat(64);
  const token3 = '3'.repeat(64);
  const cards = {
    'g1-keep': {classes: new Set(), classList: {add(c) { this.classes.add(c); }}},
    'g2-keep': {classes: new Set(), classList: {add(c) { this.classes.add(c); }}},
  };
  cards['g1-keep'].classList.classes = cards['g1-keep'].classes;
  cards['g2-keep'].classList.classes = cards['g2-keep'].classes;
  node.querySelector = selector => {
    const match = selector.match(/^\[data-semantic-dedup-group-card="([^"]+)"\]$/);
    return match ? (cards[match[1]] || null) : null;
  };

  page.mount(node, {view: 'expression'});
  const items = [
    {id: 'g1-keep', kind: 'reaction', revision: 1, enabled: true, payload: {name: '甲主图'}},
    {id: 'g1-dup', kind: 'reaction', revision: 1, enabled: true, payload: {name: '甲副本'}},
    {id: 'g2-keep', kind: 'reaction', revision: 1, enabled: true, payload: {name: '乙主图'}},
    {id: 'g2-dup', kind: 'reaction', revision: 1, enabled: true, payload: {name: '乙副本'}},
    {id: 's-left', kind: 'reaction', revision: 1, enabled: true, payload: {name: '相似左'}},
    {id: 's-right', kind: 'reaction', revision: 1, enabled: true, payload: {name: '相似右'}},
  ];
  requests[0].resolve({
    ...settingsCatalog(),
    catalog: {reaction: {total: 6, enabled: 6, disabled: 0, dedup_edit_token: token1}},
    items,
  });
  await flush();

  node.click('[data-semantic]', {semantic: 'scan-duplicates'});
  requests[1].resolve({
    edit_token: token1,
    total_scanned: 6,
    awaiting_duplicates: [],
    library_duplicate_groups: [
      {
        group_id: 'g1-keep',
        keep: {id: 'g1-keep', revision: 1, enabled: true, title: '甲主图'},
        remove: [{id: 'g1-dup', revision: 1, enabled: true, title: '甲副本', similarity: 0.99}],
      },
      {
        group_id: 'g2-keep',
        keep: {id: 'g2-keep', revision: 1, enabled: true, title: '乙主图'},
        remove: [{id: 'g2-dup', revision: 1, enabled: true, title: '乙副本', similarity: 0.99}],
      },
    ],
    similar_pairs: [
      {
        left: {id: 's-left', revision: 1, enabled: true, title: '相似左'},
        right: {id: 's-right', revision: 1, enabled: true, title: '相似右'},
        kind: 'caption_variant',
        label: '疑似相似',
        similarity: 0.9,
      },
    ],
    tombstone_stats: {total: 0},
  });
  await flush();

  // Click group 1 -> starts 180ms collapse animation.
  await node.click('[data-semantic-merge-group]', {semanticMergeGroup: 'g1-keep'});
  assert.ok(cards['g1-keep'].classes.has('is-merging-out'));
  assert.equal(timers.size, 1, 'only group 1 collapse timer is scheduled');

  // Rapidly click group 2 and a soft pair before group 1 finishes collapsing -> both must be guarded.
  await node.click('[data-semantic-merge-group]', {semanticMergeGroup: 'g2-keep'});
  await node.click('[data-semantic-soft-merge]', {semanticSoftMerge: 's-left::s-right'});
  assert.equal(cards['g2-keep'].classes.has('is-merging-out'), false, 'group 2 must not collapse concurrently');
  assert.equal(timers.size, 1, 'no second collapse or soft-merge timer should be scheduled');
  assert.equal(requests.length, 2, 'no backend POST yet during collapse');

  // Complete group 1 collapse -> group 1 enters pendingSoftMerge, group 2 stays intact.
  flushTimers();
  assert.match(node.innerHTML, /semantic-undo-toast/);
  assert.match(node.innerHTML, /data-semantic-merge-group="g2-keep"/, 'group 2 must still be available');
  assert.doesNotMatch(node.innerHTML, /data-semantic-merge-group="g1-keep"/);

  // Now click group 2 -> commits group 1 to backend first, then starts collapsing group 2!
  const clickG2 = node.click('[data-semantic-merge-group]', {semanticMergeGroup: 'g2-keep'});
  assert.equal(requests.length, 3, 'group 1 must be committed via POST before staging group 2');
  assert.equal(requests[2].values.action, 'cleanup_reaction_duplicates');
  assert.deepEqual(Array.from(requests[2].values.merge_pairs, p => p.remove_id), ['g1-dup']);
  requests[2].resolve({
    removed_awaiting_ids: [], removed_awaiting_count: 0,
    merged_pairs: [{keep_id: 'g1-keep', remove_id: 'g1-dup', keep_revision: 2}],
    merged_count: 1, skipped: [], edit_token: token2,
  });
  await clickG2;
  await flush();
  assert.ok(cards['g2-keep'].classes.has('is-merging-out'), 'group 2 begins collapsing after group 1 commits');

  // Finish group 2 collapse + commit timer -> group 2 commits with updated token2!
  flushTimers();
  flushTimers();
  assert.equal(requests.length, 4, 'group 2 must also commit via POST');
  assert.equal(requests[3].values.edit_token, token2);
  assert.deepEqual(Array.from(requests[3].values.merge_pairs, p => p.remove_id), ['g2-dup']);
  requests[3].resolve({
    removed_awaiting_ids: [], removed_awaiting_count: 0,
    merged_pairs: [{keep_id: 'g2-keep', remove_id: 'g2-dup', keep_revision: 2}],
    merged_count: 1, skipped: [], edit_token: token3,
  });
  await flush();
  page.unmount();
});
