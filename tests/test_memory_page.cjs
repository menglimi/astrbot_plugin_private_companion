/* 事实与经历页（档案库）测试。
 *
 * 这一页的行动逻辑、幂等键与待确认台账都跑在模块私有状态上，
 * 只能靠 vm 跑真实文件 + 假桥来驱动。夹具的职责是让「第一个请求真的发出去」，
 * 因为历史上有过一次票号取错位置、整页在读到目录前就返回的静默失败。
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/memory-page.js'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));
const settle = async () => { for (let i = 0; i < 8; i++) await flush(); };

/* 后端 / 列表下发的事实条目：只带列表页会给的字段。
   context_mode 是「核心记忆」的来源，/detail 不重复下发它。 */
function fact(atomId, revision, state = 'active', contextMode = 'default', predicate = '喜欢的东西') {
  return {
    atom_id: atomId, revision, state, context_mode: contextMode, predicate,
    representation: `${atomId} 的展示表述`, object: '某个对象',
  };
}

function targets() {
  return {
    installation_id: 'inst', operator_id: 'operator',
    targets: [{
      target_id: 'target-1', scope_kind: 'private', participant_id: 'user-1', platform_id: 'aiocqhttp', account_id: 'bot-1',
      roles: [{role_id: 'role-1', memory_api: '/astrbot_plugin_private_companion/memory'}],
    }],
  };
}

/* 归属判定下发的文档：字段名就是后端 ``MemoryOwnership.document()`` 的那几个。
   页面只按这些字段说话，不写死伙伴名字——所以夹具也必须走同一个形状。 */
function ownership(owner = 'self', reason = 'owner_module_absent', displayName = '') {
  return { owner, reason, module: '', provider: '', display_name: displayName };
}

/* 挂过的页面实例，供 test.after 收尾卸载（见文件末尾）。
   必须声明在使用它的 harness() **之前**：const 有暂时性死区，
   写在后面会在首次调用 harness 时抛 ReferenceError。 */
const HANDLES = [];

/* 按路由分发响应。routes 是 route 后缀 -> 值或函数(请求) 的映射。 */
function harness(routes, ownerDocument) {
  /* 归属是静态读数：默认给「V2 自己来」。想测让位或读不到，用第二个参数覆盖。 */
  const ownershipDocument = ownerDocument === undefined ? ownership() : ownerDocument;
  const requests = [];
  const store = new Map();
  const timers = realTimers();
  const window = {
    CompanionProduct: {
      hosted: () => true,
      selection: () => null,
      choose: () => {},
      bridgeNow: () => window.AstrBotPluginPage,
      bridgeFor: () => ({then: resolve => resolve(window.AstrBotPluginPage)}),
    },
    AstrBotPluginPage: {
      ready: () => Promise.resolve({pluginName: 'astrbot_plugin_private_companion'}),
      /* 归属是静态读数，随手回答掉。若让它排队，用例里那些「手动回答目录、
         再 settle() 若干拍」的写法会卡在这一条上：目录请求根本还没发出去，
         测试就把 settle 走完了。 */
      apiGet: (route, values) => new Promise((resolve, reject) => {
        if (route === 'page/ownership') { resolve(ownershipDocument); return; }
        requests.push({method: 'GET', route, values, resolve, reject});
      }),
      apiPost: (route, values) => new Promise((resolve, reject) => requests.push({method: 'POST', route, values, resolve, reject})),
    },
    localStorage: {
      getItem: key => (store.has(key) ? store.get(key) : null),
      setItem: (key, value) => store.set(key, String(value)),
      removeItem: key => store.delete(key),
    },
    crypto: {randomUUID: () => 'key-' + requests.length},
    matchMedia: () => ({matches: false}),
    requestAnimationFrame: () => 0,
    performance: {now: () => 0},
    /* setChrome 会在挂载与卸载各写一次顶栏徽标与面包屑，并且给 body 挂一个
       memory-connected 类。这几样给它空实现即可——本测试断言的是页面主体，不是外壳。 */
    document: {
      addEventListener: () => {},
      querySelector: () => null,
      querySelectorAll: () => [],
      body: {classList: {add: () => {}, remove: () => {}, toggle: () => {}}},
      title: '',
    },
    console,
    Intl, Date, JSON, Math, Number, Object, Array, String, Set, Map, Boolean, Error, Promise,
  };
  vm.runInNewContext(source, {
    window, crypto: window.crypto, document: window.document,
    setTimeout: timers.setTimeout, clearTimeout: timers.clearTimeout,
    URL, Blob, console, Intl, Date, JSON, Math, Number, Object, Array, String, Set, Map, Boolean, Error, Promise,
    CSS: {escape: value => value},
  });

  /* 宿主会整块重写 innerHTML，所以这个桩只需要记住最近一次写入的标记。
     __handlers 让测试能从真实注册的事件入口驱动，而不是绕开接线直接调私有函数。 */
  function root() {
    const handlers = {};
    /* click 处理器里有一条 `root.contains(el)` 守卫：元素已经不在当前树里就丢弃这次点击。
       真实 DOM 里这是防「重绘后点到旧节点」，桩里必须让它通过，否则整条点击链测不到。 */
    const inside = new Set();
    const node = {
      isConnected: true, innerHTML: '',
      __handlers: handlers, __inside: inside,
      addEventListener(type, handler) { handlers[type] = handler; },
      removeEventListener() {},
      contains(el) { return inside.has(el); },
      querySelector() { return null; },
      querySelectorAll() { return []; },
      getElementsByClassName() { return []; },
      dispatch(type, event) { return handlers[type]?.(event); },
    };
    return node;
  }

  const page = window.CompanionMemoryPage;
  const element = root();

  /* 回答一个在飞请求。route 是插件相对路径，如 'memory' 或 'memory/reflections'。
     响应形状照 memory_api 的信封：{status:'ok', data:{...}}。 */
  function reply(request, payload) {
    request.resolve({status: 'ok', data: payload});
  }
  function fail(request, code) {
    request.resolve({status: 'error', message: code, data: {code}});
  }
  /* 真实计时器：这里只是让出事件循环，不动时钟。 */
  const tick = async () => { for (let i = 0; i < 8; i++) await flush(); };

  /* 登记实例以便收尾卸载。页面在「整理与修复」视图里有 8 秒轮询（schedule()），
     在浏览器里是对的，在 Node 里却会把事件循环撑住——表现是测试全绿、
     进程不退出，CI 上就是"跑完了但一直不返回"。卸载会 stopTimer()。 */
  HANDLES.push(page);
  return {page, element, requests, reply, fail, settle: tick, window, timers};
}

/* 把目录 + 事实流这两步一次跑完：这是「页面真的活了」的最小证据。
 *
 * 事实流的预读是**串行**的（发一页、等确认、再决定要不要发下一页），
 * 所以夹具不能一次把所有分页请求都答应——那一刻后面几页还没发出来。
 * 这里做成「谁在飞就答谁」的循环，直到没有未决请求为止。 */
async function boot(h, facts, extra = {}) {
  const mounted = h.page.mount(h.element);
  await h.settle();

  const answered = new Set();
  let factsServed = 0;
  for (let round = 0; round < 30; round++) {
    const pending = h.requests.filter(r => !answered.has(r));
    if (!pending.length) break;
    for (const request of pending) {
      answered.add(request);
      /* 归属是挂载后的第一个请求（它必须在目录之前，这样目录失败时页面仍能说出
         记忆由谁提供）。夹具必须认识这条路由，否则它会带着一个未回答的请求卡在
         队列里，把后面所有用例的响应顺序错开。 */
      if (request.route === 'page/ownership') { h.reply(request, ownership()); continue; }
      if (request.route === 'page/targets') { h.reply(request, targets()); continue; }
      if (request.route === 'memory' && request.method === 'GET') {
        const page = facts.slice(factsServed * 50, factsServed * 50 + 50);
        factsServed += 1;
        h.reply(request, {
          items: page, next_cursor: page.length === 50 ? page[page.length - 1].atom_id : null,
          operator_id: 'operator', subject_id: 'subject',
          supported_visibility: ['private'], physical_erasure: 'not_supported',
        });
        continue;
      }
      const payload = extra[request.route.slice('memory'.length)];
      if (payload === undefined) { h.reply(request, {}); continue; }
      h.reply(request, typeof payload === 'function' ? payload(request) : payload);
    }
    await h.settle();
  }
  assert.ok(answered.size, '挂载后必须至少发出一个请求');
  assert.ok(h.requests.some(r => r.route === 'page/targets'), '挂载后必须请求目标目录');
  assert.ok(h.requests.some(r => r.route === 'memory' && r.method === 'GET'), '选到目标后必须读取事实列表');
  await mounted;
  return {factsServed};
}

test('挂载先拿归属，再读目录，再读事实流', async () => {
  const h = harness();
  await boot(h, [fact('a-1', 1)]);
  /* 归属是静态读数，夹具在 apiGet 里直接答掉，所以它不进队列——这也是可断言的
     契约：它不该占住队列、更不该让目录等它。顺序上它必须最先（它决定顶上那句
     话，而目录可能失败）；目录没读到就不知道要读哪个对象的记忆，所以目录又在
     事实流之前。 */
  assert.equal(h.requests.some(r => r.route === 'page/ownership'), false,
    '归属不该进队列：它是静态读数，让目录等它没有道理');
  const routes = h.requests.map(r => r.method + ' ' + r.route);
  assert.equal(routes[0], 'GET page/targets');
  assert.equal(routes[1], 'GET memory');
  assert.equal(h.page.state.data.ownership.owner, 'self');
  /* 跨 realm 陷阱：vm 里创建的数组原型与本 realm 不同，
     deepStrictEqual 会把内容相同的两个数组判成不等。转成字符串比。 */
  assert.equal(h.page.state.data.corpus.map(item => item.atom_id).join(","), 'a-1');
  assert.equal(h.page.state.data.ready, true);
});
test('事实流预读多页，直到后端不再给游标', async () => {
  const many = Array.from({length: 120}, (_, i) => fact('a-' + String(i).padStart(3, '0'), 1));
  const h = harness();
  await boot(h, many);
  /* 每页 50：120 条要三页，最后一页不再给游标就停，不会白读第四页。 */
  assert.equal(h.requests.filter(r => r.route === 'memory' && r.method === 'GET').length, 3);
  assert.equal(h.page.state.data.corpus.length, 120);
  assert.equal(h.page.state.data.hasMore, false);
});

test('超出预读窗口时留一个游标继续读更早的事实', async () => {
  const many = Array.from({length: 250}, (_, i) => fact('a-' + String(i).padStart(3, '0'), 1));
  const h = harness();
  await boot(h, many);
  /* 预读上限 4 页 = 200 条；剩下的靠游标，而不是一次读完。 */
  assert.equal(h.page.state.data.corpus.length, 200);
  assert.equal(h.page.state.data.hasMore, true);
  assert.equal(h.page.state.data.next, 'a-199');
});

test('语料比例带按生命周期统计，未知状态不算进有效', async () => {
  const h = harness();
  await boot(h, [
    fact('a-1', 1, 'active'), fact('a-2', 1, 'active'),
    fact('a-3', 1, 'superseded'), fact('a-4', 1, 'retracted'),
    fact('a-5', 1, 'something-new-from-a-later-backend'),
  ]);
  const markup = h.element.innerHTML;
  /* 有效 2 / 被取代 1 / 已撤回 1 / 未知归入已取代 => 2 */
  assert.match(markup, /data-count="5"/);
  assert.match(markup, /mem-state-active/);
  assert.match(markup, /mem-state-retracted/);
  /* 未知状态不能被说成「有效」——那是把后端的新取值伪装成正常数据 */
  const band = markup.slice(markup.indexOf('mem-band'), markup.indexOf('mem-legend'));
  assert.equal((band.match(/mem-state-active/g) || []).length, 1);
  assert.equal((band.match(/mem-state-superseded/g) || []).length, 1);
});

test('事实页读取全量统计并展示已授权的外部记忆分类计数', async () => {
  const h = harness();
  await boot(h, [fact('a-1', 1)], {'/overview': {
    local: {
      facts: {total: 13, active: 9, by_state: {active: 9, superseded: 2, retracted: 1, forgotten: 1}},
      experiences: {total: 4, active: 3}, sources: {available_messages: 27},
      reflections: {total: 12, by_state: {complete: 3, empty: 4, failed: 2, running: 3}},
    },
    linkage: {state: 'ready', display_name: '记忆插件', counts: {profile: 2, preference: 3,
      relationship: 1, private_conversation: 5, other: 0, total: 11}, categories: [
      {key: 'profile', count: 2}, {key: 'preference', count: 3}, {key: 'relationship', count: 1},
      {key: 'private_conversation', count: 5}, {key: 'other', count: 0},
    ]},
  }});
  const markup = h.element.innerHTML.replace(/<[^>]*>/g, '');
  assert.match(markup, /9 \/ 13/);
  assert.match(markup, /3 \/ 4/);
  assert.match(markup, /27/);
  assert.match(markup, /整理完成 3/);
  assert.match(markup, /已接通/);
  assert.match(markup, /个人资料/);
  assert.match(markup, /私聊内容/);
  assert.equal(h.page.state.data.overview.linkage.counts.total, 11);
});

test('已登记的记忆插件缺少当前窗口授权时提示核对人格', async () => {
  const h = harness();
  await boot(h, [], {'/overview': {
    local: {}, linkage: {state: 'unavailable', reason: 'account_link_memory_scope_unavailable'},
  }});
  assert.match(h.element.innerHTML, /当前窗口摘要暂不可用/);
  assert.match(h.element.innerHTML, /人格映射/);
  assert.doesNotMatch(h.element.innerHTML, /未接通/);
});

test('整理视图可切到全部批次并请求完成与无新增记录', async () => {
  const h = harness();
  await boot(h, []);
  const area = {disabled: false, id: 'memory-area-reflections', dataset: {}};
  area.closest = () => area;
  h.element.__inside.add(area);
  h.element.dispatch('click', {target: area});
  await h.settle();
  const pending = h.requests.find(item => item.route === 'memory/reflections');
  assert.equal(pending.values.history, '0');
  h.reply(pending, {items: [], next_cursor: null});
  const firstOverview = h.requests.filter(item => item.route === 'memory/overview').at(-1);
  h.reply(firstOverview, {local: {reflections: {total: 2, by_state: {complete: 1, empty: 1}}}, linkage: {state: 'not_owner'}});
  await h.settle();

  const toggle = {disabled: false, id: '', dataset: {reflectionView: 'history'}};
  toggle.closest = () => toggle;
  h.element.__inside.add(toggle);
  h.element.dispatch('click', {target: toggle});
  await h.settle();
  const history = h.requests.filter(item => item.route === 'memory/reflections').at(-1);
  assert.equal(history.values.history, '1');
  h.reply(history, {items: [{batch_id: 'complete-batch', state: 'complete', state_label: '整理完成',
    summary: '已保存结果', receipts: {}, remaining_sources: 0}], next_cursor: null});
  const secondOverview = h.requests.filter(item => item.route === 'memory/overview').at(-1);
  h.reply(secondOverview, {local: {reflections: {total: 2, by_state: {complete: 1, empty: 1}}}, linkage: {state: 'not_owner'}});
  await h.settle();
  assert.equal(h.page.state.data.history, true);
  assert.match(h.element.innerHTML, /全部批次/);
  assert.match(h.element.innerHTML, /整理完成/);
});

test('筛选与搜索都在本地完成，不再发请求', async () => {
  const h = harness();
  await boot(h, [
    fact('a-1', 1, 'active', 'default', '喜欢的食物'),
    fact('a-2', 1, 'retracted', 'default', '害怕的东西'),
  ]);
  const before = h.requests.length;
  /* 筛选与搜索是纯本地派生：语料已在内存里，切状态或敲搜索词不该再打后端。
     这两条路径不发请求，所以计数不变就是断言。 */
  h.page.state.data.filter = 'retracted';
  h.page.state.data.search = '害怕';
  await h.settle();
  assert.equal(h.requests.length, before);
  /* 语料没被筛选动过——筛选只影响渲染，不改数据。 */
  assert.equal(h.page.state.data.corpus.length, 2);
});

test('选中事实会读详情，并顺手带出版本历史', async () => {
  const h = harness();
  /* 必须先 boot 才能点得动卡片：列表没加载时页面上根本没有那条卡片，
     直接调 click 测到的是「没有卡片」而不是「卡片点不开」。 */
  await boot(h, [fact('a-1', 3, 'active', 'pinned')]);
  assert.equal(h.page.state.data.corpus.length, 1);

  /* 走事件入口而不是直接调私有函数：点击处理器里 el.dataset.factId 的分支
     正是列表卡片的接线，跳过去就测不到「卡片能不能点开」。
     click 处理器先 closest("button") 再读 dataset，所以这里两处都要给。 */
  const click = h.element.__handlers.click;
  assert.ok(click, '挂载时应当注册 click 处理器');
  /* 造一个「在树里的卡片节点」：id 为空（避开按 id 分派的那些分支），
     dataset.factId 指向列表里那条事实。 */
  const card = {disabled: false, id: '', dataset: {factId: 'a-1'}};
  card.closest = () => card;
  h.element.__inside.add(card);
  click({target: {closest: () => card}});
  await h.settle();

  const detail = h.requests.find(r => r.route === 'memory/detail');
  assert.ok(detail, '点开事实后必须请求详情');
  assert.equal(detail.values.atom_id, 'a-1');
  assert.equal(detail.values.revision, 3);
  h.reply(detail, {item: {atom_id: 'a-1', revision: 3, state: 'active', representation: '展示表述', object: '某个对象'},
    sources: [{handle: 'internal-source', source_kind: 'human_message'}], session_id: 's-1'});
  await h.settle();

  /* 版本历史是这一页的核心信息，打开一条事实就该带出来，不该再点一次。 */
  const revisions = h.requests.find(r => r.route === 'memory/revisions');
  assert.ok(revisions, '打开详情后应当顺手请求版本历史');
  h.reply(revisions, {items: [{revision: 1, state: 'active', representation: '第一版'}, {revision: 3, state: 'active', representation: '第三版'}]});
  await h.settle();

  assert.equal(h.page.state.data.revisions.length, 2);
  /* pinned 由列表项带过来：/detail 不重复下发 context_mode，
     但「是不是核心记忆」是详情要显示的东西，漏了这条详情上就少一个徽章。 */
  assert.equal(h.page.state.data.factDetail.item.context_mode, 'pinned');
  assert.match(h.element.innerHTML, /核心事实/);
  assert.match(h.element.innerHTML, /第三版/);
  assert.match(h.element.innerHTML, /对方消息/);
  assert.doesNotMatch(h.element.innerHTML.replace(/<[^>]*>/g, ''), /human_message|internal-source/);
  assert.match(h.element.innerHTML, /data-source-handle="internal-source"/);
});

test('归档恢复显示可读记录并提交原始标识', async () => {
  const h = harness();
  await boot(h, []);
  h.window.CompanionConfirm = () => Promise.resolve(true);
  const area = {disabled: false, id: 'memory-area-archive', dataset: {}};
  area.closest = () => area;
  h.element.__inside.add(area);
  h.element.dispatch('click', {target: area});
  await h.settle();
  const preview = {counts: {eligible: 1, already_archived: 1, retained: 1}, idle_days: 180,
    archive_token: 'internal-token', scope: 'durable_relationship_facts', erasure: 'none',
    items: [{atom_id: 'internal-eligible', predicate: '饮用偏好', representation: '喜欢茶', idle_since: '2026-01-01T00:00:00Z'}],
    archived_items: [{atom_id: 'internal-archived', predicate: '阅读偏好', representation: '喜欢诗歌'}]};
  h.reply(h.requests.find(request => request.route === 'memory/archive/preview'), preview);
  await h.settle();
  const visible = h.element.innerHTML.replace(/<[^>]*>/g, '');
  assert.match(visible, /饮用偏好|喜欢诗歌/);
  assert.doesNotMatch(visible, /internal-|atom_id|durable_relationship_facts/);
  assert.match(h.element.innerHTML, /data-archive-restore="internal-archived"/);
  h.element.querySelectorAll = selector => selector === '[data-archive-restore]:checked'
    ? [{dataset: {archiveRestore: 'internal-archived'}}] : [];
  const restore = {disabled: false, id: 'memory-archive-restore-submit', dataset: {}};
  restore.closest = () => restore;
  h.element.__inside.add(restore);
  h.element.dispatch('click', {target: restore});
  await h.settle();
  const request = h.requests.find(item => item.route === 'memory/archive/restore');
  assert.equal(request.values.atom_ids.join(','), 'internal-archived');
  h.reply(request, {items: [{atom_id: 'internal-archived'}]});
  await h.settle();
  h.reply(h.requests.filter(item => item.route === 'memory/archive/preview').at(-1), {...preview, archived_items: []});
  await h.settle();
  assert.match(h.element.innerHTML, /当前没有已归档的事实/);
});

test('群聊目标不给 memory_api 时，整页给一条说明而不是空表', async () => {
  const h = harness();
  const mounted = h.page.mount(h.element);
  await h.settle();
  h.reply(h.requests.find(r => r.route === 'page/targets'), {
    installation_id: 'inst', operator_id: 'operator',
    targets: [{
      target_id: 'g-1', scope_kind: 'group', group_id: 'group-1', platform_id: 'aiocqhttp', account_id: 'bot-1',
      roles: [{role_id: 'role-1'}],
    }],
  });
  await h.settle();
  await mounted;
  assert.match(h.element.innerHTML, /群聊记录独立管理/);
  assert.equal(h.requests.filter(r => r.route === 'memory').length, 0);
});

test('目录失败时给一句人话，不留旧内容', async () => {
  const h = harness();
  const mounted = h.page.mount(h.element);
  await h.settle();
  h.fail(h.requests.find(r => r.route === 'page/targets'), 'core_access_required');
  await h.settle();
  await mounted;
  assert.match(h.element.innerHTML, /没有 事实管理权限/);
  assert.equal(h.page.state.data.ready, false);
  assert.equal(h.page.state.data.catalog, null);
});

/* 计时器一律用真实的。
 *
 * 试过压缩：把页面里的长等待折短。但这一页有两处按时间互相牵制的东西——
 * whenBridgeReady 的 10 秒放弃，和 bounded() 包裹每个请求的 15 秒竞速。
 * 压缩任一个都会改变两者的相对关系，于是「桥读到了但请求被判超时」这种
 * 只存在于夹具里的失败就会出现。测页面就不要动它的时钟。
 *
 * 代价是「桥连不上」那个用例要真的等十秒。只有一个，接受。 */
function realTimers() {
  return {setTimeout: (fn, ms, ...rest) => setTimeout(fn, ms, ...rest), clearTimeout: id => clearTimeout(id)};
}

test('桥连不上时报 bridge_unavailable，不伪装成内容', async () => {
  const h = harness();
  /* 把桥和 product 一起摘掉：这时页面只能靠自己轮询，十秒后必须落到
     bridge_unavailable，而不是退回一份示例记录。 */
  h.window.AstrBotPluginPage = undefined;
  h.window.CompanionProduct = {hosted: () => false, bridgeNow: () => null, bridgeFor: () => null};
  const mounted = h.page.mount(h.element);
  await h.settle();
  await mounted;
  assert.match(h.element.innerHTML, /还没有接上 AstrBot/);
  assert.doesNotMatch(h.element.innerHTML, /展示表述/);
  assert.equal(h.page.state.data.ready, false);
});

test('unmount 之后迟到的响应不会写回页面', async () => {
  const h = harness();
  const mounted = h.page.mount(h.element);
  await h.settle();
  const directory = h.requests.find(r => r.route === 'page/targets');
  h.page.unmount();
  h.reply(directory, targets());
  await h.settle();
  await mounted;
  assert.equal(h.page.state.data, null);
});

/* ── 归属文案（记忆由谁提供） ────────────────────────────────────────
   这三条钉的是「页面按后端判定说话」：让位时点名伙伴，自己来时说明原因，
   读不到时不假装知道。名字只能来自 display_name，页面不许写死。 */

test('让位时只标外部提供方，不写长提示', async () => {
  const h = harness(undefined, ownership('external', 'external_owner_active', '某个记忆插件'));
  await boot(h, [fact('a-1', 1)]);
  const text = h.element.innerHTML;
  assert.match(text, /长期记录：〈某个记忆插件〉（外部）/);
  /* 名字来自 display_name：换一个名字，页面说的就得跟着换。 */
  assert.doesNotMatch(text, /我会牢牢记住你/);
});

test('自己来时只标本插件事实库', async () => {
  const h = harness(undefined, ownership('self', 'owner_handle_disabled', '某个记忆插件'));
  await boot(h, [fact('a-1', 1)]);
  assert.match(h.element.innerHTML, /长期记录：本插件事实库/);
});

test('归属读不到时按「V2 自己来」说，不留空也不假装知道', async () => {
  /* owner 不是字符串 = 后端没给出可用判定（路由缺失、响应残缺）。
     这时页面必须说「读不出来」并给出兜底口径，而不是留空让人猜。 */
  const h = harness(undefined, {owner: null, reason: ''});
  await boot(h, [fact('a-1', 1)]);
  assert.match(h.element.innerHTML, /记录归属暂时读不出来/);
  assert.match(h.element.innerHTML, /注入与工具都会照常出现/);
});

test('归属形状能读但取值不认识时，仍按「V2 自己来」说清口径', async () => {
  /* owner 是字符串但不在允许集合里：页面不该崩，也不该假装知道伙伴是谁，
     而是走「自己来」那一支，用兜底原因说明。 */
  const h = harness(undefined, {owner: 'nonsense', reason: 'nonsense', display_name: ''});
  await boot(h, [fact('a-1', 1)]);
  assert.match(h.element.innerHTML, /长期记录：本插件事实库/);
});


/* 收尾：把所有挂过的页面卸掉，让进程能自然退出。
   放在 after() 里而不是每个用例末尾——用例中途失败时也该清理，
   否则失败现场会被一个不退出的进程盖住。 */
test.after(() => {
  for (const page of HANDLES) { try { page.unmount(); } catch (error) { /* 没挂干净就算了 */ } }
  HANDLES.length = 0;
});

test('事实与经历跟随小屋的 Bot 和角色，未选窗口不借私聊读取', async () => {
  const h = harness(), product = h.window.CompanionProduct;
  product.selection = () => ({bot_id: 'bot-a', role_id: 'same-role', target_id: null});
  product.roleSelection = () => ({bot_id: 'bot-a', role_id: 'same-role', target_id: 'private-a'});
  const catalog = {installation_id: 'inst', operator_id: 'operator', targets: [
    {bot_id: 'bot-a', target_id: 'private-a', display_name: '甲的窗口', scope_kind: 'private', roles: [{role_id: 'same-role', memory_api: '/astrbot_plugin_private_companion/memory'}]},
    {bot_id: 'bot-b', target_id: 'private-b', display_name: '乙的窗口', scope_kind: 'private', roles: [{role_id: 'same-role', memory_api: '/astrbot_plugin_private_companion/other-memory'}]},
    {bot_id: 'bot-a', target_id: 'private-c', display_name: '另一角色的窗口', scope_kind: 'private', roles: [{role_id: 'other-role', memory_api: '/astrbot_plugin_private_companion/other-memory'}]},
  ]};
  const mounted = h.page.mount(h.element); await h.settle();
  h.reply(h.requests.find(request => request.route === 'page/targets'), catalog);
  await mounted;
  assert.match(h.element.innerHTML, /未选择记忆窗口/);
  assert.doesNotMatch(h.element.innerHTML, /memory-target|<select/);
  assert.doesNotMatch(h.element.innerHTML, /乙的窗口|另一角色的窗口/);
  assert.equal(h.requests.some(request => request.route === 'memory'), false);
  h.page.unmount();
  product.selection = () => ({bot_id: 'bot-a', role_id: 'same-role', target_id: 'private-a'});
  const remounted = h.page.mount(h.element); await h.settle();
  h.reply(h.requests.filter(request => request.route === 'page/targets').at(-1), catalog);
  await h.settle();
  assert.equal(h.requests.some(request => request.route === 'memory'), true);
  assert.equal(h.requests.some(request => request.route === 'other-memory'), false);
  h.page.unmount();
  for (const request of h.requests) request.resolve({});
});

test('桥接 reject 机器错误码时映射为业务提示，且单卡详情失败不清空语料列表', async () => {
  const h = harness();
  const inactive = {
    atom_id: 'a-old', revision: 2, state: 'invalidated', context_mode: 'default',
    predicate: '旧偏好', representation: null, unavailable_reason: 'memory_inactive',
  };
  const archived = {
    atom_id: 'a-arc', revision: 1, state: 'archived', context_mode: 'default',
    predicate: '归档偏好', representation: null, unavailable_reason: 'memory_inactive',
  };
  await boot(h, [fact('a-1', 1), inactive, archived]);
  assert.match(h.element.innerHTML, /已失效/, 'invalidated 状态必须显示为已失效而非被取代');
  assert.match(h.element.innerHTML, /已归档/, 'archived 状态必须显示为已归档而非被取代');

  /* 模拟宿主桥直接 reject Error("memory_inactive")（无 error.code 属性） */
  const card = {disabled: false, id: '', dataset: {factId: 'a-old'}};
  card.closest = () => card;
  h.element.__inside.add(card);
  h.element.dispatch('click', {target: {closest: () => card}});
  await h.settle();
  const detailReq = h.requests.find(r => r.route === 'memory/detail');
  assert.ok(detailReq, '点击事实卡片应请求 memory/detail');
  detailReq.reject(new Error('memory_inactive'));
  await h.settle();

  assert.equal(h.page.state.data.corpus.length, 3, '单卡详情失败绝不能清空左侧语料列表');
  assert.match(h.page.state.data.notice, /不再有效|只读/);
  assert.doesNotMatch(h.page.state.data.notice, /连接中断/);
});

test('只读降级详情渲染不可读原因并自动加载版本历史', async () => {
  const h = harness();
  const degraded = {
    atom_id: 'a-old', revision: 2, state: 'superseded', context_mode: 'default',
    predicate: '旧偏好', representation: null, unavailable_reason: 'memory_inactive',
  };
  await boot(h, [degraded]);
  const card = {disabled: false, id: '', dataset: {factId: 'a-old'}};
  card.closest = () => card;
  h.element.__inside.add(card);
  h.element.dispatch('click', {target: {closest: () => card}});
  await h.settle();
  const detailReq = h.requests.find(r => r.route === 'memory/detail');
  h.reply(detailReq, {
    item: {
      atom_id: 'a-old', revision: 2, state: 'superseded',
      representation: null, object: null, unavailable_reason: 'memory_inactive', read_only: true,
    },
    sources: [],
    session_id: null,
  });
  await h.settle();
  const revReq = h.requests.find(r => r.route === 'memory/revisions');
  assert.ok(revReq, '只读降级详情仍应加载版本历史');
  h.reply(revReq, {items: [{revision: 1, state: 'active', representation: '第一版内容'}, {revision: 2, state: 'superseded', unavailable_reason: 'memory_inactive'}]});
  await h.settle();
  assert.match(h.element.innerHTML, /不再有效|只读/);
  assert.match(h.element.innerHTML, /第一版内容/);
});

test('active 但 read_only 降级事实不渲染变更按钮与修正表单，且子请求失败不清空语料列表', async () => {
  const h = harness();
  const activeDegraded = {
    atom_id: 'a-revoked', revision: 1, state: 'active', context_mode: 'default',
    predicate: '来源已撤回的事实', representation: null, unavailable_reason: 'source_revoked',
  };
  await boot(h, [fact('a-1', 1), activeDegraded]);
  const card = {disabled: false, id: '', dataset: {factId: 'a-revoked'}};
  card.closest = () => card;
  h.element.__inside.add(card);
  h.element.dispatch('click', {target: {closest: () => card}});
  await h.settle();
  const detailReq = h.requests.find(r => r.route === 'memory/detail');
  h.reply(detailReq, {
    item: {
      atom_id: 'a-revoked', revision: 1, state: 'active',
      representation: null, object: null, unavailable_reason: 'source_revoked', read_only: true,
    },
    sources: [],
    session_id: null,
  });
  await h.settle();
  const revReq = h.requests.find(r => r.route === 'memory/revisions');
  h.reply(revReq, {items: []});
  await h.settle();

  assert.doesNotMatch(h.element.innerHTML, /memory-fact-pin|memory-fact-retract|memory-fact-forget|memory-correction-form/,
    '只读降级事实即使 state 为 active 也不得渲染变更按钮与修正表单');
  assert.match(h.element.innerHTML, /原来源已撤回/);

  /* 手动点击查看版本历史失败时，不能清空左侧语料列表 */
  const revBtn = {disabled: false, id: 'memory-revisions', dataset: {}};
  revBtn.closest = () => revBtn;
  h.element.__inside.add(revBtn);
  h.element.dispatch('click', {target: {closest: () => revBtn}});
  await h.settle();
  const manualRevReq = h.requests.filter(r => r.route === 'memory/revisions').at(-1);
  assert.ok(manualRevReq && manualRevReq !== revReq, '手动点击应再次请求版本历史');
  manualRevReq.reject(new Error('memory_unavailable'));
  await h.settle();
  assert.equal(h.page.state.data.corpus.length, 2, '查看版本历史失败绝不能清空左侧语料列表');
  assert.doesNotMatch(h.page.state.data.notice, /连接中断/);
});

test('事实治理与整理与修复视觉契约：玉露柔边页签、高对比已遗忘、对称4列子卡、去孤立竖线与独立编辑卡', async () => {
  const css = fs.readFileSync(path.resolve(__dirname, '../pages/陪伴小屋/memory-page.css'), 'utf8');
  /* 顶部二级页签升级为玉露柔边体系，去除悬空绿下划线 */
  assert.match(css, /\.memory-route-tabs\s*\{[^}]*border-radius:\s*var\(--r-md\)/);
  assert.match(css, /\.memory-route-tab\s*\{[^}]*border-radius:\s*var\(--r-sm\)/);
  assert.doesNotMatch(css, /\.memory-route-tab\s*\{[^}]*border-bottom:\s*2px/);
  /* 已遗忘图例与状态走清晰语义色而非透明分割线 */
  assert.match(css, /\.mem-state-forgotten\s*\{[^}]*color:\s*var\(--t-text-faint\)/);
  /* 4 列对称指标网格 + 窄容器 2x2 折叠 */
  assert.match(css, /\.mem-meta-grid\s*\{[^}]*repeat\(\s*4\s*,\s*minmax\(\s*0\s*,\s*1fr\s*\)\)/);
  assert.match(css, /@container\s*\(\s*max-width:\s*390px\s*\)[\s\S]*?\.mem-meta-grid\s*\{[^}]*repeat\(\s*2\s*,\s*minmax\(\s*0\s*,\s*1fr\s*\)\)/);
  /* 受阻后台任务使用语义风险色而非成功绿 */
  assert.match(css, /\.mem-job\.is-blocked\s*\{[^}]*var\(--t-risk/);
  /* 所有动作按钮统一 --r-sm 圆角 */
  assert.match(css, /\.mem-actions\s+\.mem-btn\s*\{[^}]*border-radius:\s*var\(--r-sm\)/);
  /* 进度细线收进页头底边，不再悬空浮在标题上方 */
  assert.match(css, /\.mem-progress\s*\{[^}]*position:\s*absolute[^}]*bottom:\s*-1px/);

  /* 事实治理 DOM 契约：统一工具栏、中文归属映射、摘要卡与独立编辑卡 */
  const h = harness();
  await boot(h, [{
    atom_id: 'a-1', revision: 1, state: 'active', context_mode: 'default',
    predicate: '常用昵称', representation: '用户常用昵称为小羽。', object: '小羽', subject: 'self', retention: 'durable',
  }], {'/overview': {
    local: {facts: {total: 1, active: 1}, experiences: {total: 0, active: 0}, sources: {available_messages: 3}, reflections: {total: 1, by_state: {failed: 1}}},
    linkage: {state: 'ready', display_name: '记忆搭档', counts: {total: 5}, categories: [{key: 'profile', count: 0}, {key: 'private_conversation', count: 5}]},
  }});
  assert.match(h.element.innerHTML, /mem-workbench-bar/);
  assert.match(h.element.innerHTML, /mem-linkage-total/);
  assert.doesNotMatch(h.element.innerHTML, /mem-add-row/);

  const card = {disabled: false, id: '', dataset: {factId: 'a-1'}};
  card.closest = () => card;
  h.element.__inside.add(card);
  h.element.dispatch('click', {target: {closest: () => card}});
  await h.settle();
  h.reply(h.requests.find(r => r.route === 'memory/detail'), {
    item: {atom_id: 'a-1', revision: 1, state: 'active', predicate: '常用昵称',
      representation: '用户常用昵称为小羽。', object: '小羽', subject: 'self', retention: 'durable', confidence: 0.95},
    sources: [{handle: 'src-1', source_kind: 'human_message', start: 0, end: 12}], session_id: 's-1',
  });
  await h.settle();
  h.reply(h.requests.find(r => r.route === 'memory/revisions'), {items: []});
  await h.settle();
  assert.match(h.element.innerHTML, /mem-summary-card/);
  assert.match(h.element.innerHTML, /mem-meta-grid/);
  assert.match(h.element.innerHTML, /当前对象/);
  assert.match(h.element.innerHTML, /mem-edit-card/);
  assert.match(h.element.innerHTML, /编辑并保存为新版本/);
  assert.doesNotMatch(h.element.innerHTML, /mem-quote/);
});

test('整理与修复：失败态不画孤立红点、单页隐藏冗余翻页、点击刷新状态走原地无闪烁刷新且防重入', async () => {
  const h = harness();
  await boot(h, []);
  const area = {disabled: false, id: 'memory-area-reflections', dataset: {}};
  area.closest = () => area;
  h.element.__inside.add(area);
  h.element.dispatch('click', {target: area});
  await h.settle();

  const failedBatch = {
    batch_id: 'b-1', state: 'failed', state_label: '整理失败',
    summary: '模型原始输出未通过校验，可修复未完成项。',
    captured: true, resumable: false, retryable: true,
    receipts: {}, remaining_sources: 23, deferred_sources: 0, unavailable_sources: 0,
    selection: {phase: 'ready', examined: 23},
    continuation: {state: 'blocked', updated_at: '2026-11-26T15:54:51Z', result_code: 'model_response_contract_rejected'},
    issues: [{code: 'output_invalid'}],
  };
  const firstList = h.requests.filter(r => r.route === 'memory/reflections').at(-1);
  h.reply(firstList, {items: [failedBatch], next_cursor: null});
  const firstOv = h.requests.filter(r => r.route === 'memory/overview').at(-1);
  h.reply(firstOv, {local: {reflections: {total: 1, by_state: {failed: 1}}}, linkage: {state: 'not_owner'}});
  await h.settle();

  /* 失败态不渲染单点 .mem-stages；单页不显示无意义的上一页/下一页；受阻任务用 is-blocked 语义色 */
  assert.doesNotMatch(h.element.innerHTML, /mem-stages/, '失败态不得渲染孤立红点阶段轨');
  assert.doesNotMatch(h.element.innerHTML, /memory-previous|memory-next/, '仅一页时隐藏冗余禁用翻页条');
  assert.match(h.element.innerHTML, /mem-job is-blocked/, '受阻任务必须使用风险语义样式而非成功绿');
  assert.match(h.element.innerHTML, /mem-meta-grid mem-refl-stats/);

  /* 点击「刷新状态」：进入原地刷新态，绝不清空 detail，绝不闪现「选择一个批次」，且防重复点击 */
  const refreshCountBefore = h.requests.length;
  const refreshBtn = {disabled: false, id: 'memory-detail-refresh', dataset: {}};
  refreshBtn.closest = () => refreshBtn;
  h.element.__inside.add(refreshBtn);
  h.element.dispatch('click', {target: refreshBtn});
  await h.settle();

  assert.equal(h.page.state.data.refreshing, true, '请求在途时 refreshing 应为 true');
  assert.equal(h.page.state.data.loading, false, '原地刷新不得触发整页 loading 与顶部进度条');
  assert.equal(h.page.state.data.detail?.batch_id, 'b-1', '原地刷新在途时绝不能清空已选中的批次详情');
  assert.doesNotMatch(h.element.innerHTML, /选择一个批次/, '原地刷新期间绝不能闪退回空占位');

  /* 在途再次点击刷新状态：防重入，不得重复发请求 */
  const inFlightRequests = h.requests.length;
  h.element.dispatch('click', {target: refreshBtn});
  await h.settle();
  assert.equal(h.requests.length, inFlightRequests, '刷新在途时重复点击不得再次发起请求');

  /* 新响应到达：保留选中批次并原地更新变化字段与刷新时间 */
  const newRequests = h.requests.slice(refreshCountBefore);
  const listReq = newRequests.find(r => r.route === 'memory/reflections' && !r.values?.batch_id);
  const detailReq = newRequests.find(r => r.route === 'memory/reflections' && r.values?.batch_id === 'b-1');
  const ovReq = newRequests.find(r => r.route === 'memory/overview');
  assert.ok(listReq && detailReq && ovReq, '原地刷新应并发拉取列表、详情与概况');

  const updatedBatch = {
    ...failedBatch,
    remaining_sources: 18,
    continuation: {state: 'queued', updated_at: '2026-11-27T09:10:00Z', next_at: '2026-11-27T09:15:00Z'},
  };
  h.reply(listReq, {items: [updatedBatch], next_cursor: null});
  h.reply(detailReq, updatedBatch);
  h.reply(ovReq, {local: {reflections: {total: 1, by_state: {failed: 1}}}, linkage: {state: 'not_owner'}});
  await h.settle();

  assert.equal(h.page.state.data.refreshing, false);
  assert.equal(h.page.state.data.detailId, 'b-1', '刷新完成后保持当前选中批次不变');
  assert.equal(h.page.state.data.detail.remaining_sources, 18);
  assert.ok(h.page.state.data.lastRefreshedAt > 0, '刷新完成后记录最近刷新时间');
  assert.match(h.element.innerHTML, /已刷新 /);
  assert.match(h.element.innerHTML, /mem-job is-queued/);

  /* 瞬时网络失败：原地刷新保留已有内容不白屏 */
  const beforeErr = h.requests.length;
  h.element.dispatch('click', {target: refreshBtn});
  await h.settle();
  const errReqs = h.requests.slice(beforeErr);
  errReqs.forEach(req => req.reject(new Error('network_down')));
  await h.settle();
  assert.equal(h.page.state.data.refreshing, false);
  assert.equal(h.page.state.data.detail?.batch_id, 'b-1', '刷新失败时保留当前批次内容不清空');
  assert.equal(h.page.state.data.items.length, 1, '刷新失败时保留批次列表不清空');
  assert.match(h.page.state.data.notice, /已保留当前显示内容/);
});

test('刷新在途被切换批次或切换视图打断时立即解除 refreshing 锁且过期响应不覆盖现态', async () => {
  const h = harness();
  await boot(h, []);
  const area = {disabled: false, id: 'memory-area-reflections', dataset: {}};
  area.closest = () => area;
  h.element.__inside.add(area);
  h.element.dispatch('click', {target: area});
  await h.settle();

  const b1 = {batch_id: 'b-1', state: 'failed', state_label: '整理失败', summary: '批次一', receipts: {}, remaining_sources: 12, retryable: true};
  const b2 = {batch_id: 'b-2', state: 'partial', state_label: '部分已保存', summary: '批次二', receipts: {}, remaining_sources: 4, retryable: true};
  h.reply(h.requests.filter(r => r.route === 'memory/reflections').at(-1), {items: [b1, b2], next_cursor: null});
  h.reply(h.requests.filter(r => r.route === 'memory/overview').at(-1), {local: {reflections: {total: 2, by_state: {failed: 1, partial: 1}}}, linkage: {state: 'not_owner'}});
  await h.settle();

  /* 发起原地刷新并让请求悬停在途 */
  const beforeRefresh = h.requests.length;
  const refreshBtn = {disabled: false, id: 'memory-detail-refresh', dataset: {}};
  refreshBtn.closest = () => refreshBtn;
  h.element.__inside.add(refreshBtn);
  h.element.dispatch('click', {target: refreshBtn});
  await h.settle();
  const staleRefreshReqs = h.requests.slice(beforeRefresh);
  assert.equal(h.page.state.data.refreshing, true);

  /* 在途点击第二个批次 b-2 打断刷新 */
  const batch2Btn = {disabled: false, id: '', dataset: {batchIndex: '1'}};
  batch2Btn.closest = () => batch2Btn;
  h.element.__inside.add(batch2Btn);
  h.element.dispatch('click', {target: batch2Btn});
  await h.settle();
  assert.equal(h.page.state.data.refreshing, false, '切换批次必须立即清理 refreshing 状态防止锁死');

  /* 完成 b-2 读取，随后让迟到的旧刷新响应回来 */
  const b2Req = h.requests.filter(r => r.route === 'memory/reflections' && r.values?.batch_id === 'b-2').at(-1);
  assert.ok(b2Req);
  h.reply(b2Req, {...b2, remaining_sources: 3});
  await h.settle();
  for (const stale of staleRefreshReqs) {
    if (stale.route === 'memory/reflections' && stale.values?.batch_id) h.reply(stale, {...b1, remaining_sources: 99});
    else if (stale.route === 'memory/reflections') h.reply(stale, {items: [b1, b2], next_cursor: null});
    else h.reply(stale, {local: {reflections: {total: 2, by_state: {failed: 1, partial: 1}}}, linkage: {state: 'not_owner'}});
  }
  await h.settle();
  assert.equal(h.page.state.data.refreshing, false, '旧刷新结束后 refreshing 仍应为 false');
  assert.equal(h.page.state.data.detailId, 'b-2', '过期刷新响应不得覆盖已切换的 b-2');

  /* 验证刷新按钮未锁死：再次点击可正常发起新刷新，并在途切到 query 视图也能立刻清理 */
  const beforeSecond = h.requests.length;
  h.element.dispatch('click', {target: refreshBtn});
  await h.settle();
  assert.equal(h.page.state.data.refreshing, true);
  assert.ok(h.requests.length > beforeSecond, '解除锁后应能正常再次发起原地刷新');
  const queryArea = {disabled: false, id: 'memory-area-query', dataset: {}};
  queryArea.closest = () => queryArea;
  h.element.__inside.add(queryArea);
  h.element.dispatch('click', {target: queryArea});
  await h.settle();
  assert.equal(h.page.state.data.refreshing, false, '切换到来源与经历视图必须立即清理 refreshing');
  assert.equal(h.page.state.data.area, 'query');
});

test('queue() 超时进入 uncertain 及同批次登记成功时，局部刷新同步更新 #memory-recovery-slot 不死锁', async () => {
  const h = harness();
  await boot(h, []);

  /* 挂载带真实局部槽位的 querySelector 桩，强制命中 patchReflectionsDom() 局部更新路径 */
  const makeSlot = () => ({
    innerHTML: '', textContent: '', hidden: false, scrollTop: 0,
    classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
    setAttribute() {}, removeAttribute() {}, querySelectorAll: () => [],
  });
  const slots = {
    '.mem-detail': makeSlot(),
    '.mem-corpus': makeSlot(),
    '.mem-reflection-views': makeSlot(),
    '.mem-refl-list-bar': makeSlot(),
    '.mem-rail-count': makeSlot(),
    '#memory-notice-slot': makeSlot(),
    '#memory-recovery-slot': makeSlot(),
  };
  h.element.querySelector = sel => slots[sel] || null;

  const area = {disabled: false, id: 'memory-area-reflections', dataset: {}};
  area.closest = () => area;
  h.element.__inside.add(area);
  h.element.dispatch('click', {target: area});
  await h.settle();

  const b1 = {
    batch_id: 'b-1', state: 'failed', state_label: '整理失败',
    summary: '需要修复未完成项', retryable: true, resumable: false,
    receipts: {}, remaining_sources: 9,
    continuation: {state: 'blocked', updated_at: '2026-11-26T15:54:51Z'},
  };
  h.reply(h.requests.filter(r => r.route === 'memory/reflections').at(-1), {items: [b1], next_cursor: null});
  h.reply(h.requests.filter(r => r.route === 'memory/overview').at(-1), {local: {reflections: {total: 1, by_state: {failed: 1}}}, linkage: {state: 'not_owner'}});
  await h.settle();

  /* 点击「再次修复未完成项」并模拟桥接超时（bridge_timeout） */
  const queueBtn = {disabled: false, id: 'memory-queue', dataset: {}};
  queueBtn.closest = () => queueBtn;
  h.element.__inside.add(queueBtn);
  h.element.dispatch('click', {target: queueBtn});
  await h.settle();
  const queueReq = h.requests.filter(r => r.route === 'memory/reflections/queue').at(-1);
  assert.ok(queueReq, '应发起 reflections/queue 提交');
  queueReq.reject(Object.assign(new Error('timeout'), {code: 'bridge_timeout'}));
  await h.settle();

  assert.equal(h.page.state.data.pending?.uncertain, true);
  assert.match(slots['#memory-notice-slot'].innerHTML, /核对上次提交/);
  assert.match(slots['#memory-recovery-slot'].innerHTML, /id="memory-recover"/, '局部刷新必须把「核对上次提交」按钮同步进 #memory-recovery-slot');
  assert.match(slots['#memory-recovery-slot'].innerHTML, /核对上次提交/);

  /* 点击「核对上次提交」恢复并沿用原 operation_key 成功登记同批次 */
  const recoverBtn = {disabled: false, id: 'memory-recover', dataset: {}};
  recoverBtn.closest = () => recoverBtn;
  h.element.__inside.add(recoverBtn);
  h.element.dispatch('click', {target: recoverBtn});
  await h.settle();
  const retryQueueReq = h.requests.filter(r => r.route === 'memory/reflections/queue').at(-1);
  assert.equal(retryQueueReq.values.operation_key, queueReq.values.operation_key, '恢复提交必须复用原幂等键');
  h.reply(retryQueueReq, {batch_id: 'b-1', state: 'queued'});
  await h.settle();

  const queuedB1 = {...b1, continuation: {state: 'queued', updated_at: '2026-11-27T09:30:00Z'}};
  const listAfter = h.requests.filter(r => r.route === 'memory/reflections' && !r.values?.batch_id).at(-1);
  const detailAfter = h.requests.filter(r => r.route === 'memory/reflections' && r.values?.batch_id === 'b-1').at(-1);
  const ovAfter = h.requests.filter(r => r.route === 'memory/overview').at(-1);
  h.reply(listAfter, {items: [queuedB1], next_cursor: null});
  h.reply(detailAfter, queuedB1);
  h.reply(ovAfter, {local: {reflections: {total: 1, by_state: {failed: 1}}}, linkage: {state: 'not_owner'}});
  await h.settle();

  assert.equal(h.page.state.data.pending?.uncertain, false);
  assert.match(slots['#memory-recovery-slot'].innerHTML, /查看上次提交/, '登记成功后 #memory-recovery-slot 必须同步切换为「查看上次提交」');
});

test('abandoned 终态不计入待处理数，/overview 失败时待处理与全部批次标签不失真', async () => {
  const h = harness();
  await boot(h, []);
  const area = {disabled: false, id: 'memory-area-reflections', dataset: {}};
  area.closest = () => area;
  h.element.__inside.add(area);
  h.element.dispatch('click', {target: area});
  await h.settle();

  // 1) by_state 仅有 complete/empty/abandoned 时，待处理计数必须为 0（不误报 2）
  h.reply(h.requests.filter(r => r.route === 'memory/reflections').at(-1), {items: [], next_cursor: null});
  h.reply(h.requests.filter(r => r.route === 'memory/overview').at(-1), {
    local: {reflections: {total: 12, by_state: {complete: 8, empty: 2, abandoned: 2}}},
    linkage: {state: 'not_owner'},
  });
  await h.settle();
  assert.equal(h.page.state.data.pendingCount, 0, 'abandoned 终态不得计入待处理批次');
  assert.match(h.element.innerHTML, /data-reflection-view="pending"[^>]*>待处理 <b>0<\/b>/);
  assert.match(h.element.innerHTML, /data-reflection-view="history"[^>]*>全部批次 <b>12<\/b>/);

  // 2) 当 /overview 请求失败但待处理列表返回 3 批时，待处理标签应保留 3，全部批次显示 —
  const historyBtn = {disabled: false, id: '', dataset: {reflectionView: 'history'}};
  historyBtn.closest = () => historyBtn;
  h.element.__inside.add(historyBtn);
  h.element.dispatch('click', {target: historyBtn});
  await h.settle();
  h.reply(h.requests.filter(r => r.route === 'memory/reflections').at(-1), {items: [{batch_id: 'done-1', state: 'complete', receipts: {}}], next_cursor: null});
  h.reply(h.requests.filter(r => r.route === 'memory/overview').at(-1), {local: {reflections: {total: 12, by_state: {complete: 8, empty: 2, abandoned: 2}}}, linkage: {state: 'not_owner'}});
  await h.settle();

  const pendingBtn = {disabled: false, id: '', dataset: {reflectionView: 'pending'}};
  pendingBtn.closest = () => pendingBtn;
  h.element.__inside.add(pendingBtn);
  h.element.dispatch('click', {target: pendingBtn});
  await h.settle();
  const pendingItems = [1, 2, 3].map(n => ({batch_id: 'p-' + n, state: 'failed', state_label: '整理失败', summary: '失败 ' + n, receipts: {}, remaining_sources: 2}));
  h.reply(h.requests.filter(r => r.route === 'memory/reflections').at(-1), {items: pendingItems, next_cursor: null});
  h.requests.filter(r => r.route === 'memory/overview').at(-1).reject(new Error('overview_unavailable'));
  await h.settle();
  assert.equal(h.page.state.data.pendingCount, 3);
  assert.match(h.element.innerHTML, /data-reflection-view="pending"[^>]*>待处理 <b>3<\/b>/, 'overview 失败时待处理标签应复用真实 pendingCount');
  assert.match(h.element.innerHTML, /data-reflection-view="history"[^>]*>全部批次 <b>—<\/b>/, 'overview 失败时全部批次应显示 — 而非 0');
});

test('移动端 <=880px 进入整理与修复及切换全部批次时不自动撑开全屏详情覆层', async () => {
  const h = harness();
  h.window.matchMedia = query => ({matches: String(query).includes('880px')});
  await boot(h, []);
  const area = {disabled: false, id: 'memory-area-reflections', dataset: {}};
  area.closest = () => area;
  h.element.__inside.add(area);
  h.element.dispatch('click', {target: area});
  await h.settle();

  const b1 = {batch_id: 'm-1', state: 'failed', state_label: '整理失败', summary: '移动端批次一', receipts: {}, remaining_sources: 5};
  h.reply(h.requests.filter(r => r.route === 'memory/reflections').at(-1), {items: [b1], next_cursor: null});
  h.reply(h.requests.filter(r => r.route === 'memory/overview').at(-1), {local: {reflections: {total: 1, by_state: {failed: 1}}}, linkage: {state: 'not_owner'}});
  await h.settle();

  assert.equal(h.page.state.data.detailId, null, '窄屏首次进入整理与修复不应自动选中首个批次劫持全屏');
  assert.equal(h.page.state.data.detail, null);
  assert.doesNotMatch(h.element.innerHTML, /class="mem-detail is-open"/);

  // 切换到全部批次时同样不得自动弹出全屏覆层
  const historyBtn = {disabled: false, id: '', dataset: {reflectionView: 'history'}};
  historyBtn.closest = () => historyBtn;
  h.element.__inside.add(historyBtn);
  h.element.dispatch('click', {target: historyBtn});
  await h.settle();
  h.reply(h.requests.filter(r => r.route === 'memory/reflections').at(-1), {items: [{batch_id: 'h-1', state: 'complete', state_label: '已完成', summary: '历史一', receipts: {}}], next_cursor: null});
  h.reply(h.requests.filter(r => r.route === 'memory/overview').at(-1), {local: {reflections: {total: 12, by_state: {complete: 12}}}, linkage: {state: 'not_owner'}});
  await h.settle();
  assert.equal(h.page.state.data.detailId, null, '窄屏切换到全部批次也不得自动弹出全屏详情');
  assert.doesNotMatch(h.element.innerHTML, /class="mem-detail is-open"/);

  // 仅在用户显式点击某个批次后才打开详情抽屉
  const batchBtn = {disabled: false, id: '', dataset: {batchIndex: '0'}};
  batchBtn.closest = () => batchBtn;
  h.element.__inside.add(batchBtn);
  h.element.dispatch('click', {target: batchBtn});
  await h.settle();
  const detailReq = h.requests.filter(r => r.route === 'memory/reflections' && r.values?.batch_id === 'h-1').at(-1);
  assert.ok(detailReq);
  h.reply(detailReq, {batch_id: 'h-1', state: 'complete', state_label: '已完成', summary: '历史一', receipts: {}});
  await h.settle();
  assert.equal(h.page.state.data.detailId, 'h-1');
  assert.match(h.element.innerHTML, /class="mem-detail is-open"/);
});
