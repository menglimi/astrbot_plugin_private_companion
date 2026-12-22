/* #310 QQ 空间配置编辑器的挂载时序：首次进入时它到底挂没挂上。
 *
 * 用户看到的是「QQ 空间设置」那一块永远停在「正在读取设置…」，或者干脆没有。
 * 这不是编辑器本身的问题（config-editor.js 有自己的 test_config_editor.cjs），
 * 而是**谁在什么时候把编辑器挂到挂载点上**的问题：
 *
 *   paintPanel()                     整块画面板。此刻状态还没读到，qzoneBody()
 *                                    只画一句「正在读取…」，#qzoneConfigWorkspace
 *                                    **还不存在**；
 *   mountPanelWorkspaces()           「配置分区」那一趟按容器探测 → 什么都没得挂；
 *                                    同一趟最后才 mountQzoneSection() 发起异步读状态；
 *   异步读到状态                      qzoneRun 的 finally 调 paintQzone()，
 *                                    整块重写 #actionQzoneBody —— 这时
 *                                    #qzoneConfigWorkspace 才出现，而没有任何人
 *                                    再挂一次编辑器。
 *
 * 于是挂载点里留着 configEditors() 的初始内容（consoleLoading('正在读取设置…')），
 * 一句永远等不到的假话。同理，paintQzone() 每次重画（切刷空间范围、点赞/回复完成、
 * 停用二次确认…）都会把已挂好的编辑器连同旧节点一起丢掉。
 *
 * 本文件**真跑** app.js：把它装进一个「只认 id」的极简 DOM，用真实的
 * paintPanel()/paintQzone()/mountPanelWorkspaces() 复现时序，不用浏览器、不用 jsdom。
 * CompanionConfigEditors 用替身顶替——它是有独立测试的协作者模块，这里要验的是
 * 「何时挂、挂几次、卸没卸」，替身只做真模块的合同：create(kinds, getRoot, views,
 * endpoint) 返回带 restore/paint/read/unmount 的句柄，接管 root 的内容，并模拟
 * 工作台对未保存草稿的保存与恢复。
 *
 * 用 node --test 运行。
 *
 * 同一个「真跑 app.js」的装置也用来验凭据行：它是面板上另一处曾经说假话的
 * 地方（「尚未使用 / 没有可用来源」）。刷新凭据的响应可能带着请求开始时的
 * 旧快照，所以页面必须在成功之后重读一次状态，并且 unknown 只能说「尚未检查」。
 */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const DIR = path.join(__dirname, "..", "pages", "陪伴小屋");
const APP = fs.readFileSync(path.join(DIR, "app.js"), "utf8");
const INDEX = fs.readFileSync(path.join(DIR, "index.html"), "utf8");
const STATIC_IDS = [...INDEX.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);

/* 取一段 HTML 里某个 id 元素的内层 HTML（标签配平）。生成出来的标记都是规整的
   开闭标签，够用；不追求通用，只为能断言「挂载点里现在是什么」。 */
function innerHtmlOf(html, id) {
  const open = new RegExp(`<([a-z][\\w-]*)\\b[^>]*\\bid="${id}"[^>]*>`).exec(html);
  if (!open) return null;
  const rest = html.slice(open.index + open[0].length);
  const closing = new RegExp(`<(/?)${open[1]}\\b[^>]*>`, "g");
  let depth = 1;
  let match;
  while ((match = closing.exec(rest))) {
    depth += match[1] ? -1 : 1;
    if (depth === 0) return rest.slice(0, match.index);
  }
  return rest;
}

/* 一个「只认 id」的 DOM 替身。真实浏览器里 innerHTML 一换，里面的节点就是**新节点**；
   这里照这个语义办：谁被重新渲染，谁整棵子树里的旧节点就作废，id 指向新节点。
   节点身份是新是旧正是本文件要验的东西，所以不能把同一个对象一直复用。 */
function createDom({omitStatic = []} = {}) {
  const nodes = new Map();
  function makeElement(id) {
    const element = {
      id: id || "", dataset: {}, style: {}, hidden: false, open: false,
      value: "", textContent: "", className: "", src: "", tabIndex: 0,
      classList: {add() {}, remove() {}, toggle() {}, contains: () => false},
      _html: "", _live: true, _descendants: new Set(),
      addEventListener() {}, removeEventListener() {}, dispatchEvent() {},
      setAttribute() {}, removeAttribute() {}, getAttribute: () => null, hasAttribute: () => false,
      appendChild() {}, removeChild() {}, insertBefore() {}, replaceChildren() {},
      insertAdjacentHTML(position, value) {
        assert.ok(["afterbegin", "beforeend"].includes(position));
        const html = String(value);
        element._html = position === "afterbegin" ? html + element._html : element._html + html;
        for (const match of html.matchAll(/\bid="([^"]+)"/g)) {
          const childId = match[1];
          const fresh = makeElement(childId);
          fresh._html = innerHtmlOf(html, childId) ?? "";
          fresh._descendants = new Set([...fresh._html.matchAll(/\bid="([^"]+)"/g)].map(item => item[1]));
          nodes.set(childId, fresh);
          element._descendants.add(childId);
        }
      },
      querySelector: () => null, querySelectorAll: () => [], closest: () => null, contains: () => false,
      focus() {}, blur() {}, click() {}, remove() {}, scrollIntoView() {},
      replaceWith(next) {
        element._live = false;
        if (next && next.id) { nodes.set(next.id, next); next._live = true; }
      },
      getBoundingClientRect: () => ({width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0}),
      get isConnected() { return element._live; },
      get innerHTML() { return element._html; },
      set innerHTML(value) {
        element._html = String(value ?? "");
        const doomed = new Set();
        const collect = ids => {
          for (const id of ids) {
            if (doomed.has(id)) continue;
            doomed.add(id);
            const node = nodes.get(id);
            if (node) collect(node._descendants);
          }
        };
        collect(element._descendants);
        for (const id of doomed) {
          const stale = nodes.get(id);
          if (stale) stale._live = false;
        }
        const ids = [...element._html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
        element._descendants = new Set(ids);
        for (const childId of ids) {
          const fresh = makeElement(childId);
          fresh._html = innerHtmlOf(element._html, childId) ?? "";
          fresh._descendants = new Set([...fresh._html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]));
          nodes.set(childId, fresh);
        }
      },
    };
    return element;
  }
  for (const id of STATIC_IDS) {
    if (!omitStatic.includes(id)) nodes.set(id, makeElement(id));
  }
  const document = {
    readyState: "complete", hidden: false,
    documentElement: makeElement(""), head: makeElement(""), body: makeElement(""), title: "",
    addEventListener() {}, removeEventListener() {},
    getElementById(id) {
      const element = nodes.get(id);
      return element && element._live ? element : null;
    },
    querySelector(selector) {
      const id = /^#([\w-]+)$/.exec(String(selector).trim());
      return id ? document.getElementById(id[1]) : null;
    },
    querySelectorAll: () => [],
    createElement: () => makeElement(""),
    createTextNode: () => makeElement(""),
    createComment: () => makeElement(""),
    createDocumentFragment: () => makeElement(""),
  };
  return {document};
}

test("插入范围提示保留已有编辑器节点，整体重画仍使旧节点失效", () => {
  const {document} = createDom();
  const host = document.getElementById("shellPanel");
  host.innerHTML = '<div id="editor"><input id="draft"></div>';
  const editor = document.getElementById("editor");
  const draft = document.getElementById("draft");
  draft.value = "未保存内容";
  host.insertAdjacentHTML("afterbegin", '<section id="scope">会话</section>');
  host.insertAdjacentHTML("beforeend", '<div id="footer">说明</div>');
  assert.equal(document.getElementById("editor"), editor);
  assert.equal(document.getElementById("draft"), draft);
  assert.equal(draft.value, "未保存内容");
  assert.equal(document.getElementById("scope").innerHTML, "会话");
  assert.equal(document.getElementById("footer").innerHTML, "说明");
  host.innerHTML = "";
  assert.equal(editor.isConnected, false);
  assert.equal(document.getElementById("scope"), null);
  assert.equal(document.getElementById("footer"), null);
});

const ROLE = {
  role_id: "role-first", role_name: "小伴",
  config_api: "/astrbot_plugin_private_companion/targets/first/roles/role-first/config",
  reply_api: "/astrbot_plugin_private_companion/targets/first/roles/role-first/reply",
  state_api: "/astrbot_plugin_private_companion/targets/first/roles/role-first/state",
  life_api: "/astrbot_plugin_private_companion/targets/first/roles/role-first/life",
  growth_api: "/astrbot_plugin_private_companion/targets/first/roles/role-first/growth",
  memory_api: "/astrbot_plugin_private_companion/targets/first/roles/role-first/memory",
  relationships_api: "/astrbot_plugin_private_companion/targets/first/roles/role-first/relationships",
};

function qzoneStatus() {
  return {
    installed: true, active: true, role_enabled: true, package_version: "1.0.0",
    /* 进程刚启动、还没取过一次凭据时的真实初值：unknown 只表示「还没检查」，
       不是「没有可用来源」。 */
    credential: {state: "unknown", source: "none", uin_masked: "", reason: ""},
    consent: {feed: true, like: true, comment: true, publish: true},
    runtime: {settings: {enabled: true, like_enabled: true, comment_enabled: true, publish_enabled: true}},
    catalogue: {scenes: {}, topics: []},
  };
}

/* 装页面脚本。app.js 是页面脚本，最后三行（probeHost/syncFromHash/armHomeAgendaClock）
   会把整页真正跑起来；本文件只验面板挂载时序，所以让加载停在启动段之前：缺
   #globalSearch 时它在 $('#globalSearch').addEventListener 处抛 TypeError。这与
   tests/test_app_globals.cjs 里「加载期缺宿主 API 不算缺陷」是同一处理，只是这里
   抛点必须落在启动段——若哪天顶层代码更早中断，下面的 paintPanel 取不到，测试会
   立刻以另一种方式失败，不会被静默放过。 */
/* configEditorsCreatable=false 模拟 create() 返回 null：缺 endpoint、缺
   CompanionWorkbench，或请求的分区没有声明。qzone 目前在 config-editor.js 的
   spec 里已经声明，所以这里模拟的是「创建失败」，不是「spec 里少了 qzone」。 */
function harness({configEditorsCreatable = true} = {}) {
  const {document} = createDom({omitStatic: ["globalSearch"]});
  const editors = [];
  /* 真工作台会把未保存的草稿按分区写进 sessionStorage，重挂时再恢复。这里用
     一张 Map 做同样的事：这样「卸载后重挂」的实现也能通过草稿断言，而不是只有
     「把节点搬回新位置」那一种实现能过。 */
  const savedEditorState = new Map();
  const requests = [];
  const status = qzoneStatus();
  const shell = {section: "action", furniture: null, view: null,
    selectSection() {}, selectView() {}, selectFurniture() {}};
  const product = {
    role: () => ROLE, roleLabel: () => "小伴", scopeKey: () => "first|role-first",
    appearance: () => ({motion: "full"}), targets: () => [], manifest: null,
    connect: () => new Promise(() => {}),
    bridgeNow: () => true, bridgeFor: async () => {},
    request: async (method, route, body) => { requests.push({method, route, body}); return status; },
    relative: route => route, workspace: name => `<p>${name}</p>`, workspaceHint: () => "",
    syncLight: () => null, lightOf: () => null, capability: () => ({assembled: false}),
    unmountWorkspace() {},
    statusLabel: () => "", stateLabel: () => "", errorLabel: () => "",
    extension: () => null, providerDetail: () => null, followLight: () => null,
    setFollowLight() {}, setAppearance() {}, mountWorkspace() {}, refreshSummary() {},
    unavailableReason: () => "", when: () => "", data: () => null,
    connection: () => null, hosted: () => false, target: () => null, roleTarget: () => null,
    targetLabel: () => "", subjectLabel: () => "", workspaceAddress: () => "",
    stateValues: () => null, lifeActivities: () => null, lifeJournals: () => null,
  };
  const window = {
    document, console, navigator: {language: "zh-CN"},
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
    addEventListener() {}, removeEventListener() {},
    matchMedia: () => ({matches: false, addEventListener() {}, removeEventListener() {}}),
    location: {hash: "", href: "http://localhost/", search: "", pathname: "/"},
    history: {replaceState() {}, pushState() {}},
    innerWidth: 1440, innerHeight: 900, devicePixelRatio: 1, scrollY: 0,
    getComputedStyle: () => ({getPropertyValue: () => ""}),
    requestAnimationFrame: callback => { callback(0); return 0; }, cancelAnimationFrame() {},
    setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
    CompanionProduct: product,
    CompanionShell: shell,
    CompanionConfigEditors: {
      create(kinds, getRoot, views, endpoint) {
        void views;
        if (!configEditorsCreatable) return null;
        const root = getRoot();
        const isQzone = kinds.includes("qzone");
        const stateKey = `${endpoint}|${kinds.join(",")}`;
        const saved = savedEditorState.get(stateKey) || {draft: "", token: ""};
        const record = {kinds, endpoint, root, unmounts: 0, reads: 0, draft: saved.draft, token: saved.token, __testQzone: isQzone};
        editors.push(record);
        if (root) root.innerHTML = `<div data-config-host="${kinds.join(",")}"></div>`;
        return {
          __testQzone: isQzone,
          restore() {}, paint() {},
          read() { record.reads += 1; },
          unmount() {
            record.unmounts += 1;
            savedEditorState.set(stateKey, {draft: record.draft, token: record.token});
          },
        };
      },
    },
  };
  const context = vm.createContext({
    window, document, console, navigator: window.navigator,
    localStorage: window.localStorage, sessionStorage: window.sessionStorage,
    location: window.location, history: window.history,
    setTimeout: window.setTimeout, clearTimeout: window.clearTimeout,
    setInterval: window.setInterval, clearInterval: window.clearInterval,
    queueMicrotask, structuredClone,
    requestAnimationFrame: window.requestAnimationFrame, cancelAnimationFrame() {},
    matchMedia: window.matchMedia, getComputedStyle: window.getComputedStyle,
    Intl, URL, URLSearchParams, TextEncoder, TextDecoder, crypto: require("node:crypto").webcrypto,
  });
  let loadFailure = null;
  try { vm.runInContext(APP, context, {filename: "app.js"}); }
  catch (error) { loadFailure = error; }

  const run = code => vm.runInContext(code, context);
  const host = () => document.getElementById("qzoneConfigWorkspace");
  const qzoneEditors = () => editors.filter(record => record.__testQzone);
  const live = () => qzoneEditors().filter(record => record.unmounts === 0);
  const mounted = () => [...run("configEditorMounts")].filter(mount => mount?.__testQzone);
  const settle = async () => {
    for (let round = 0; round < 4; round += 1) await new Promise(resolve => setImmediate(resolve));
  };
  return {context, document, run, host, live, mounted, qzoneEditors, settle, editors, requests, status, shell, product,
    loadFailure};
}

/* 加载期那一抛必须是启动段的那一抛：函数都在，页面还没开始跑。 */
function loadPage(options) {
  const page = harness(options);
  assert.ok(page.loadFailure === null || /addEventListener/.test(page.loadFailure.message),
    `app.js 加载在预期之外的地方中断：${page.loadFailure?.message}`);
  for (const name of ["paintPanel", "paintQzone", "mountPanelWorkspaces", "renderConfigEditors"]) {
    assert.equal(typeof page.context[name], "function", `app.js 里取不到 ${name}()`);
  }
  assert.equal(page.run("qzoneState.phase"), "idle", "QQ 空间状态初始应为 idle");
  return page;
}

/* 进入行动页并等异步状态读完——这正是缺陷发生的那条路。 */
async function enterActionPage(page, {warm = false} = {}) {
  page.run("paintPanel()");
  await page.settle();
  assert.equal(page.run("qzoneState.phase"), "ready", "异步状态没有读完，后面的事件顺序就不是要验的那个了");
  if (warm) {
    page.run("paintPanel()");
    await page.settle();
  }
}

test("每日次数关闭时概览显示无限，旧设置仍显示原上限", () => {
  const page = loadPage();
  assert.match(page.run("qzoneLimitsMarkup({publish_max_daily:1})"), /每日最多说说 1 条/);
  assert.match(page.run("qzoneLimitsMarkup({daily_limits_enabled:true,publish_max_daily:2})"), /每日最多说说 2 条/);
  const unlimited = page.run("qzoneLimitsMarkup({daily_limits_enabled:false,publish_max_daily:1,action_min_interval_minutes:30})");
  assert.match(unlimited, /每日说说次数 无限/);
  assert.match(unlimited, /同类动作最短间隔 30 分钟/);
  assert.doesNotMatch(unlimited, /每日最多说说/);
  assert.match(page.run("qzoneLimitsMarkup({daily_limits_enabled:false})"), /每日说说次数 无限/);
});

test("显示复核结果与定时浏览，并在授权撤销后清空自动动态", async () => {
  const page = loadPage();
  page.status.invoke_granted = true;
  page.status.consented = {"qzone.feed.read": true};
  Object.assign(page.status.runtime.settings, {auto_feed_enabled: true, life_publish_enabled: true});
  const at = "2026-12-16T03:00:00Z";
  page.status.runtime.life_gate = {at, tier: "review", choice: "skip", reason: "duplicate"};
  page.status.runtime.auto_feed = {at, count: 1, items: [{post_ref:"only",author:"朋友",excerpt:"刚逛完花市"}]};
  await enterActionPage(page);
  assert.match(page.run("qzoneBody()"), /轻量复核 · 跳过 · 和近期说说重复/);
  assert.match(page.run("qzoneBody()"), /刚逛完花市/);
  page.status.consented["qzone.feed.read"] = false;
  await page.run("qzoneLoadStatus()");
  assert.equal(page.run("qzoneFeed()"), null);
});

test("已安装但尚未授权时显示授权入口，并阻止读取和发布动作", async () => {
  const page = loadPage();
  await enterActionPage(page);

  const body = page.document.getElementById("actionQzoneBody").innerHTML;
  assert.match(body, /data-qzone-action="authorize"/);
  assert.match(body, /授权四项能力/);
  assert.equal(page.run("qzoneGate('feed').ok"), false);
  assert.equal(page.run("qzoneGate('publish').ok"), false);
  assert.match(page.run("qzoneGate('feed').reason"), /尚未授权/);
});

test("对话变化时显示为当前对话重新授权的入口", async () => {
  const page = loadPage();
  page.status.reason = "qzone_conversation_changed";
  await enterActionPage(page);

  const body = page.document.getElementById("actionQzoneBody").innerHTML;
  assert.match(body, /授权属于此私聊的另一个对话/);
  assert.match(body, /为当前对话重新授权/);
  assert.equal(page.run("qzoneGate('publish').ok"), false);
});

test("仅缺少发布身份授权时仍可读取，并可重新授权", async () => {
  const page = loadPage();
  Object.assign(page.status, {
    reason: "qzone_grant_missing", invoke_granted: true, publish_granted: false,
    consented: {
      "qzone.feed.read": true, "qzone.post.like": true,
      "qzone.post.comment": true, "qzone.post.publish": true,
    },
  });
  await enterActionPage(page);

  const body = page.document.getElementById("actionQzoneBody").innerHTML;
  assert.match(body, /缺少发布授权/);
  assert.match(body, /data-qzone-action="authorize"/);
  assert.equal(page.run("qzoneGate('feed').ok"), true);
  assert.equal(page.run("qzoneGate('publish').ok"), false);
});

function assertSingleEditorOnCurrentHost(page) {
  const host = page.host();
  assert.ok(host, "当前应当有 QQ 空间配置挂载点");
  const live = page.live();
  assert.equal(live.length, 1, `应当恰好有一个活着的 QQ 空间配置编辑器，实际 ${live.length} 个`);
  assert.equal(live[0].root.isConnected, true, "活着的编辑器挂在已经从文档里被换掉的节点上");
  assert.ok(live[0].root === host, "活着的编辑器不是当前这个挂载点节点");
  assert.deepEqual([...live[0].kinds], ["qzone"]);
  assert.equal(page.qzoneEditors().filter(record => record.root === host).length, 1,
    "同一个挂载点节点上建出了第二个编辑器");
  assert.equal(page.mounted().length, 1, "configEditorMounts 里应当恰好留一个 QQ 空间挂载");
}
function assertNoEditorOnDeadNode(page) {
  for (const record of page.qzoneEditors()) {
    if (record.unmounts === 0) {
      assert.ok(record.root === page.host(), "有挂载被留在了已经丢弃的节点上（监听不会有人摘）");
    } else {
      assert.equal(record.unmounts, 1, "同一个挂载被卸载了不止一次");
    }
  }
}

test("首次进入：异步读到状态后，配置编辑器要挂到刚出现的挂载点上", async () => {
  const page = loadPage();
  page.run("paintPanel()");
  /* 这一刻状态还没读完。当前实现在状态未就绪时根本画不出挂载点；以后若改成
     先画配置区骨架，这里也不该判失败——真正要验的是读完状态之后的结果。 */
  assert.notEqual(page.run("qzoneState.phase"), "ready",
    "paintPanel() 之后状态已经读完，验的就不是首次进入的时序了");

  await page.settle();
  assert.equal(page.run("qzoneState.phase"), "ready");
  assert.ok(page.requests.some(call => call.method === "GET" && call.route === "qzone-extension/status"),
    "状态应当是通过 qzone-extension/status 这条桥路由异步读到的");
  const host = page.host();
  assert.ok(host, "读到状态后 qzoneBody() 应该画出 #qzoneConfigWorkspace");
  assert.doesNotMatch(host.innerHTML, /正在读取设置/,
    "配置区停在「正在读取设置…」：挂载点出现了，但没有人把编辑器挂上去");
  assertSingleEditorOnCurrentHost(page);
});

test("重复重画：每次都只有一个编辑器，且挂在当前节点上，旧节点上不留活挂载", async () => {
  const page = loadPage();
  await enterActionPage(page, {warm: true});
  assertSingleEditorOnCurrentHost(page);

  page.run("paintQzone()");
  assertSingleEditorOnCurrentHost(page);
  assertNoEditorOnDeadNode(page);

  /* 两次重画挤在同一轮里（中间没有等异步）：第二次换掉的正是第一次刚建好的
     节点。这一趟同时覆盖原来的「并发两次重画」用例。 */
  page.run("paintQzone();paintQzone()");
  assertSingleEditorOnCurrentHost(page);
  assertNoEditorOnDeadNode(page);
});

test("重画不丢草稿与已读令牌：用户正在改的内容留在原地", async () => {
  const page = loadPage();
  await enterActionPage(page, {warm: true});
  const editor = page.live()[0];
  /* 模拟用户正在编辑器里改：草稿与「已读到的 edit_token」都只存在实例里。 */
  editor.draft = "改到一半的草稿";
  editor.token = "a".repeat(64);

  /* 例：用户点了「刷新凭据」——qzoneRun 的 finally 会走一次 paintQzone()。 */
  page.run("paintQzone()");

  const host = page.host();
  assert.ok(host, "重画之后挂载点应当还在");
  assert.equal(page.live().length, 1, "重画之后应当还是一个活着的编辑器");
  const kept = page.live()[0];
  /* 这里只认用户能看到的结果：草稿和已读取的令牌还在，编辑器挂在当前挂载点上。
     搬节点、或卸载后重挂（替身会像工作台那样恢复草稿与令牌），两种实现都应当
     通过；不要求必须是同一个实例或同一个 DOM 节点。 */
  assert.ok(kept.root === host, "活着的编辑器不在当前挂载点上");
  assert.equal(kept.draft, "改到一半的草稿", "重画把未保存的草稿丢了");
  assert.equal(kept.token, "a".repeat(64), "重画把已读到的 edit_token 丢了");
});

test("离开再进入：离开时卸载，回来时挂在当前节点上", async () => {
  const page = loadPage();
  await enterActionPage(page, {warm: true});
  assertSingleEditorOnCurrentHost(page);

  page.shell.section = "output";
  page.run("paintPanel()");
  await page.settle();
  assert.equal(page.host(), null, "离开行动页后不该还有 QQ 空间挂载点");
  assert.equal(page.live().length, 0, "挂载点没了，编辑器必须卸载，不能挂在已丢弃的节点上");
  assert.equal(page.mounted().length, 0);

  page.shell.section = "action";
  page.run("paintPanel()");
  await page.settle();
  assert.ok(page.host(), "回到行动页且状态已缓存时，面板应直接画出挂载点");
  assertSingleEditorOnCurrentHost(page);
  assertNoEditorOnDeadNode(page);
});

test("挂载点消失（停用扩展）：编辑器跟着卸载，不留在死节点上", async () => {
  const page = loadPage();
  await enterActionPage(page, {warm: true});
  assertSingleEditorOnCurrentHost(page);

  page.status.installed = false;
  page.run("paintQzone()");
  assert.equal(page.host(), null, "未安装时不该再画配置挂载点");
  assert.equal(page.live().length, 0, "挂载点消失时必须卸载编辑器");
  assert.equal(page.mounted().length, 0);

  const before = page.qzoneEditors().length;
  page.run("paintQzone()");
  assert.equal(page.qzoneEditors().length, before, "没有挂载点时重画不该凭空建编辑器");
  assert.equal(page.live().length, 0);
});

test("配置编辑器创建失败时，挂载点换成一句实话而不是转圈", async () => {
  const page = loadPage({configEditorsCreatable: false});
  await enterActionPage(page);
  const host = page.host();
  assert.ok(host, "挂载点仍然应该存在——状态已经读到、扩展已安装");
  assert.doesNotMatch(host.innerHTML, /正在读取设置/,
    "挂不上编辑器时不能留一句「正在读取设置…」，那是在撒谎");
  /* 不断言具体文案：只要求挂载点里是一条 config-editors-hint 说明。文案以后
     可以改，但不能再回到永久加载态。 */
  assert.match(host.innerHTML, /class="config-editors-hint"/,
    "挂不上时应当显示一条说明，而不是一直停在加载态");
  assert.equal(page.live().length, 0);
  assert.equal(page.mounted().length, 0);

  page.run("paintQzone()");
  assert.equal(page.live().length, 0, "创建失败时重画也不该建出空壳编辑器");
  assert.match(page.host().innerHTML, /class="config-editors-hint"/);
});

/* ---- 凭据行：说「尚未检查」，还是「没有可用来源」 ---------------------------- */

test("凭据还没读过：显示「尚未检查」，只有失败才说「没有可用来源」", async () => {
  const page = loadPage();
  await enterActionPage(page);

  const row = page.run("qzoneCredentialMarkup(qzoneStatus().credential)");
  assert.match(row, /尚未检查/, "unknown 不该被写成「尚未使用」");
  assert.match(row, /刷新凭据或读一次空间即可确认/, "unknown 要告诉用户下一步怎么做");
  assert.doesNotMatch(row, /没有可用来源/, "还没检查过不能断言没有来源");
  assert.match(page.document.getElementById("actionQzoneBody").innerHTML, /尚未检查/,
    "状态行里应当直接显示这句实话");

  /* 真的失败（比如没有可用的 OneBot 连接）才有资格说「没有可用来源」。 */
  const failed = page.run(
    "qzoneCredentialMarkup({state:'failed',source:'none',reason:'没有可用的 OneBot 连接'})");
  assert.match(failed, /读取失败/);
  assert.match(failed, /没有可用来源/);
  assert.match(failed, /没有可用的 OneBot 连接/);
});

test("刷新凭据：响应带的是刷新前快照，也必须重读状态并按新结果说话", async () => {
  const page = loadPage();
  await enterActionPage(page);
  const stale = {...page.status,
    credential: {state: "unknown", source: "none", uin_masked: "", reason: ""}};
  const fresh = {...page.status,
    credential: {state: "ready", source: "runtime", uin_masked: "1******89", reason: ""}};
  const calls = [];
  page.product.request = async (method, route) => {
    calls.push({method, route});
    /* 模拟修复前的宿主：refresh 的成功响应里还带着刷新前的凭据状态。 */
    return method === "POST" && /refresh-credentials$/.test(route) ? stale : fresh;
  };

  await page.run("qzoneRefreshCredentials()");

  assert.deepEqual(calls.map(call => `${call.method} ${call.route}`),
    ["POST qzone-extension/refresh-credentials", "GET qzone-extension/status"],
    "刷新凭据之后必须再读一次状态");
  assert.equal(page.run("qzoneState.status.credential.state"), "ready",
    "页面采用了响应里的旧快照，而不是重读到的状态");
  const notice = page.run("qzoneState.notice");
  assert.equal(notice.error, false);
  assert.match(notice.text, /凭据已刷新/);
  const row = page.run("qzoneCredentialMarkup(qzoneStatus().credential)");
  assert.match(row, /已就绪/);
  assert.match(row, /取自当前 Bot 登录/);
  assert.doesNotMatch(row, /尚未检查|没有可用来源/);
});

test("刷新后仍是 unknown：提示语不冒充「已刷新」", async () => {
  const page = loadPage();
  await enterActionPage(page);
  const unknown = {...page.status,
    credential: {state: "unknown", source: "none", uin_masked: "", reason: ""}};
  page.product.request = async () => unknown;

  await page.run("qzoneRefreshCredentials()");

  const notice = page.run("qzoneState.notice");
  assert.equal(notice.error, true);
  assert.match(notice.text, /还没有被读取/);
  assert.doesNotMatch(notice.text, /凭据已刷新/);
});

for (const wrapped of [true, false]) {
  for (const outcome of ["done", "accepted", "unknown"]) {
    test(`发布回执 ${outcome}（${wrapped ? "receipt 包装" : "旧版直接返回"}）决定提示与草稿保留`, async () => {
      const page = loadPage();
      page.status.catalogue = {topics: [{id: "casual", label: "随笔", scenes: ["conversation"]}], scenes: {}};
      await enterActionPage(page);
      page.run("qzoneState.publishDraft = '测试正文'");
      const calls = [];
      page.product.request = async (method, route) => {
        calls.push({method, route});
        const receipt = {status: outcome, verified: outcome === "done", operation_id: "test-publish"};
        return method === "POST" ? (wrapped ? {candidate_id: "", source_refs: [], receipt} : receipt) : page.status;
      };

      await page.run("qzonePublish()");

      assert.equal(calls.filter(call => call.method === "POST").length, 1);
      assert.equal(page.run("qzoneState.publishDraft"), outcome === "unknown" ? "测试正文" : "");
      assert.equal(page.run("qzoneState.notice.text"), {done: "已发布", accepted: "待同步", unknown: "结果未知"}[outcome]);
      assert.equal(calls.filter(call => call.method === "GET").length, outcome === "unknown" ? 0 : 1);
    });
  }
}

test("本人动态回读评论详情并渲染返回评论，不发送公开动作", async () => {
  const page=loadPage();
  await enterActionPage(page);
  const calls=[];
  page.product.request=async(method,route,body)=>{
    calls.push({method,route,body});
    return {scope:'own',items:[{post_ref:'post',author:'我',excerpt:'测试动态',comments:[{author:'我',text:'测试评论'}]}]};
  };
  await page.run("qzoneScan('own')");
  assert.equal(calls.length,1);
  assert.equal(calls[0].method,'GET');
  assert.equal(calls[0].body.detail,1);
  assert.match(page.run("qzonePostMarkup(qzoneState.feeds.own.items[0],0)"),/测试评论/);
});

test("带图发布保留选择顺序，纯图片可提交，结果未知不会丢草稿或自动重发", async () => {
  const page=loadPage();
  page.status.invoke_granted=true;
  page.status.publish_granted=true;
  page.status.consented={'qzone.post.publish':true};
  page.status.catalogue={topics:[{id:'casual',label:'随笔',scenes:['conversation']}],scenes:{}};
  await enterActionPage(page);
  page.run("qzoneState.publishImages=[{image_id:'generated-image:one:0',thumbnail:'data:image/png;base64,AA=='},{data_url:'data:image/png;base64,BB==',name:'test.png'}]");
  assert.doesNotMatch(page.run("qzonePublishBlockMarkup({ok:true})").match(/<button[^>]*data-qzone-action="publish"[^>]*>/)[0],/disabled/);
  const calls=[];
  page.product.request=async(method,route,body,options)=>{
    calls.push({method,route,body,options});
    if(method==='POST')throw Object.assign(new Error('timeout'),{code:'bridge_timeout'});
    return page.status;
  };
  await page.run('qzonePublish()');
  assert.equal(calls.length,1);
  assert.equal(calls[0].options.timeoutMs,300000);
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0].body.images)),[
    {image_id:'generated-image:one:0'},{data_url:'data:image/png;base64,BB==',name:'test.png'}]);
  assert.equal(page.run('qzoneState.publishImages.length'),2);
  assert.equal(page.run('qzoneState.notice.error'),true);
});

test("选择本地图片只预览，移除和切换角色会清掉图片，动态渲染拒绝脚本URL", async () => {
  const page=loadPage();
  await enterActionPage(page);
  page.context.FileReader=class {
    readAsDataURL(){this.result='data:image/png;base64,AA==';this.onload();}
  };
  const before=page.requests.length;
  await page.run("qzoneChooseImages([{type:'image/png',name:'test.png',size:100}])");
  assert.equal(page.requests.length,before,'选图不能触发上传');
  assert.equal(page.run('qzoneState.publishImages.length'),1);
  assert.match(page.run('qzoneImagePickerMarkup()'),/移除第 1 张图片/);
  page.run("qzoneClick({dataset:{qzoneAction:'image-remove',qzoneImage:'0'}})");
  assert.equal(page.run('qzoneState.publishImages.length'),0);
  await page.run("qzoneChooseImages([{type:'image/png',name:'test.png',size:100}])");
  page.product.role=()=>({...ROLE,qzone_extension_api:'/astrbot_plugin_private_companion/targets/other/qzone-extension'});
  page.run('qzoneImageScope()');
  assert.equal(page.run('qzoneState.publishImages.length'),0);
  const markup=page.run("qzonePhotosMarkup([{url:'javascript:alert(1)'},{url:'https://photo.store.qq.com/a/photo'}])");
  assert.doesNotMatch(markup,/javascript:/);
  assert.match(markup,/referrerpolicy="no-referrer"/);
  assert.match(markup,/动态配图 2/);
});
