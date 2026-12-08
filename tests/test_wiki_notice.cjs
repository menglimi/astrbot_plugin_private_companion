/* 陪伴小屋首次使用 / 升级 Wiki 阅读提示弹窗（先打开或复制 Wiki，再进入 10 秒不可跳过倒计时 + 服务端持久化）回归测试。
 *
 * 覆盖：
 *   1. 首次安装（wikiNotice: false）等待 data-room-ready 后进入 waiting_action：不自动倒计时，60 秒不操作仍保持待开始；
 *   2. 点击「打开插件 Wiki」（含中键 auxclick）或「复制 Wiki 地址」立即进入 10 秒倒计时，重复点击不重置倒计时；
 *   3. 切标签页阅读后返回（visibilitychange）按墙钟 Date.now() 立即同步真实剩余时间并解锁；
 *   4. 旧版升级（dismissedHints 缺失 wikiNotice）触发一次；已关闭用户（wikiNotice: true）绝不弹窗、零闪现；
 *   5. waiting_action 与 counting 两阶段下 Esc / cancel / 遮罩点击 / 合成点击 / 意外 close() / Ctrl+K / `/` 均不可绕过，且分别给出明确提示与卡片高亮引导；
 *   6. 10 秒后解锁确认按钮，点击立即关闭并 POST /page/hint-preferences { key: "wikiNotice", dismissed: true }；
 *   7. 沙盒 opaque-origin iframe（localStorage 抛 SecurityError）全程零异常；宿主 API 不可用时安全降级；
 *   8. 一键复制 Wiki 地址（Clipboard API + textarea execCommand 回退 + 双失败友好文案）；
 *   9. 外观与设置页「提示与引导」集成 wikiNotice 开关；
 *  10. index.html / css-sources.json / app.js / wiki-notice.css 静态与零硬编码色值契约。
 */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

const WIKI_NOTICE_JS = readPage("wiki-notice.js");
const WIKI_NOTICE_CSS = readPage("wiki-notice.css");
const APPEARANCE_JS = readPage("appearance-page.js");
const INDEX_HTML = readPage("index.html");
const APP_JS = readPage("app.js");
const CSS_SOURCES = JSON.parse(readPage("css-sources.json"));

function makeFakeClock() {
  let now = 1_700_000_000_000;
  let nextId = 1;
  const timers = new Map();

  function setTimeoutFake(fn, delay = 0) {
    const id = nextId++;
    timers.set(id, { fn, at: now + Math.max(0, Number(delay) || 0), interval: null });
    return id;
  }
  function clearTimeoutFake(id) {
    timers.delete(id);
  }
  function setIntervalFake(fn, interval = 0) {
    const id = nextId++;
    const step = Math.max(1, Number(interval) || 1);
    timers.set(id, { fn, at: now + step, interval: step });
    return id;
  }
  function clearIntervalFake(id) {
    timers.delete(id);
  }
  function advance(ms) {
    const target = now + ms;
    while (true) {
      let earliestId = null;
      let earliest = null;
      for (const [id, entry] of timers.entries()) {
        if (entry.at <= target && (!earliest || entry.at < earliest.at)) {
          earliest = entry;
          earliestId = id;
        }
      }
      if (!earliest) break;
      now = earliest.at;
      if (earliest.interval !== null) {
        earliest.at = now + earliest.interval;
      } else {
        timers.delete(earliestId);
      }
      earliest.fn();
    }
    now = target;
  }
  /* 模拟后台标签页定时器节流：仅推进墙钟 Date.now()，不触发 setInterval 回调。 */
  function jumpWallClock(ms) {
    now += ms;
  }

  class FakeDate extends Date {
    constructor(...args) {
      if (args.length === 0) super(now);
      else super(...args);
    }
    static now() { return now; }
  }

  return {
    Date: FakeDate,
    setTimeout: setTimeoutFake,
    clearTimeout: clearTimeoutFake,
    setInterval: setIntervalFake,
    clearInterval: clearIntervalFake,
    advance,
    jumpWallClock,
    activeTimerCount: () => timers.size,
  };
}

function makeElement(tagName, attrs = {}) {
  const listeners = new Map();
  const attrMap = new Map(Object.entries(attrs));
  const styleProps = {};
  const el = {
    tagName: String(tagName).toUpperCase(),
    id: attrs.id || "",
    className: attrs.class || "",
    dataset: {},
    disabled: false,
    open: false,
    returnValue: "",
    textContent: "",
    value: "",
    isConnected: true,
    children: [],
    offsetWidth: 560,
    style: {
      setProperty(k, v) { styleProps[k] = String(v); },
      getPropertyValue(k) { return styleProps[k] || ""; },
      _props: styleProps,
    },
    classList: {
      _set: new Set(String(attrs.class || "").split(/\s+/).filter(Boolean)),
      add(c) { this._set.add(c); },
      remove(c) { this._set.delete(c); },
      toggle(c, on) {
        if (on === undefined) this._set.has(c) ? this._set.delete(c) : this._set.add(c);
        else if (on) this._set.add(c);
        else this._set.delete(c);
      },
      contains(c) { return this._set.has(c); },
    },
    setAttribute(k, v) {
      attrMap.set(k, String(v));
      if (k === "id") this.id = String(v);
      if (k === "open") this.open = true;
    },
    getAttribute(k) { return attrMap.has(k) ? attrMap.get(k) : null; },
    hasAttribute(k) { return attrMap.has(k); },
    removeAttribute(k) {
      attrMap.delete(k);
      if (k === "open") this.open = false;
    },
    appendChild(child) {
      this.children.push(child);
      child.parentElement = this;
      return child;
    },
    remove() {
      this.isConnected = false;
      if (this.parentElement) {
        this.parentElement.children = this.parentElement.children.filter(c => c !== this);
      }
    },
    addEventListener(type, fn, capture = false) {
      const key = `${type}:${Boolean(capture)}`;
      if (!listeners.has(key)) listeners.set(key, []);
      listeners.get(key).push(fn);
    },
    removeEventListener(type, fn, capture = false) {
      const key = `${type}:${Boolean(capture)}`;
      const list = listeners.get(key);
      if (!list) return;
      const idx = list.indexOf(fn);
      if (idx >= 0) list.splice(idx, 1);
    },
    dispatch(type, event = {}, capture = false) {
      const key = `${type}:${Boolean(capture)}`;
      for (const fn of [...(listeners.get(key) || [])]) fn(event);
    },
    closest(selector) {
      if (selector === "[data-wiki-notice-link]" && this._role === "link") return this;
      if (selector === "[data-wiki-notice-copy]" && this._role === "copy") return this;
      if (selector === "[data-wiki-notice-confirm]" && this._role === "confirm") return this;
      return null;
    },
    focus() { this._focused = true; },
    select() { this._selected = true; },
  };
  return el;
}

function createHarness({
  roomReady = true,
  motion = "full",
  opaqueStorage = false,
  initialStorage = {},
  requestHandler = null,
  clipboardWrite = null,
  execCommandResult = false,
  includeStaticDialog = true,
} = {}) {
  const clock = makeFakeClock();
  const requests = [];
  const docListeners = new Map();
  const winListeners = new Map();
  const observerCallbacks = [];

  const rootEl = makeElement("html");
  if (roomReady) {
    rootEl.setAttribute("data-room-ready", "");
    rootEl.dataset.roomReady = "";
  }
  rootEl.dataset.motion = motion;

  const bodyEl = makeElement("body");
  let activeElement = bodyEl;
  let docHidden = false;

  let dialog = null;
  const subEls = {};

  function populateDialogChildren(dlg) {
    subEls.step1 = makeElement("li");
    subEls.step2 = makeElement("li");
    subEls.step1Num = makeElement("span");
    subEls.step2Num = makeElement("span");
    subEls.step1Label = makeElement("span");
    subEls.step2Label = makeElement("span");
    subEls.linkCard = makeElement("section");
    subEls.cardBadge = makeElement("span");
    subEls.link = makeElement("a");
    subEls.link._role = "link";
    subEls.link.setAttribute("href", "https://vue.syuan.org");
    subEls.copy = makeElement("button");
    subEls.copy._role = "copy";
    subEls.copyLabel = makeElement("span");
    subEls.copySvg = makeElement("svg");
    subEls.copy.innerHTML = "<svg></svg><span>复制 Wiki 地址</span>";
    subEls.copy.querySelector = sel => {
      if (sel === "[data-wiki-notice-copy-label]") return subEls.copyLabel;
      if (sel === "svg") return subEls.copySvg;
      return null;
    };
    subEls.status = makeElement("p");
    subEls.phase = makeElement("span");
    subEls.timer = makeElement("span");
    subEls.progress = makeElement("div");
    subEls.confirm = makeElement("button", { id: "wikiNoticeConfirm" });
    subEls.confirm._role = "confirm";
    subEls.confirm.disabled = true;

    dlg.showModalCalls = 0;
    dlg.closeCalls = 0;
    dlg.showModal = function showModal() {
      this.showModalCalls += 1;
      this.open = true;
      this.setAttribute("open", "");
    };
    dlg.close = function close(val = "") {
      this.closeCalls += 1;
      this.open = false;
      this.removeAttribute("open");
      this.returnValue = val;
      this.dispatch("close", { target: this });
    };
    dlg.querySelector = sel => ({
      '[data-wiki-step="1"]': subEls.step1,
      '[data-wiki-step="2"]': subEls.step2,
      "[data-wiki-step-1-num]": subEls.step1Num,
      "[data-wiki-step-2-num]": subEls.step2Num,
      "[data-wiki-step-1-label]": subEls.step1Label,
      "[data-wiki-step-2-label]": subEls.step2Label,
      "[data-wiki-link-card]": subEls.linkCard,
      "[data-wiki-card-badge]": subEls.cardBadge,
      "[data-wiki-notice-link]": subEls.link,
      "[data-wiki-notice-copy]": subEls.copy,
      "[data-wiki-notice-status]": subEls.status,
      "[data-wiki-notice-phase]": subEls.phase,
      "[data-wiki-notice-timer]": subEls.timer,
      "[data-wiki-notice-progress]": subEls.progress,
      "[data-wiki-notice-confirm]": subEls.confirm,
    }[sel] || null);
    let htmlStore = "";
    Object.defineProperty(dlg, "innerHTML", {
      get: () => htmlStore,
      set: value => {
        htmlStore = String(value);
        dlg._populated = true;
      },
      configurable: true,
    });
  }

  if (includeStaticDialog) {
    dialog = makeElement("dialog", { id: "wikiNoticeDialog", class: "wiki-notice-dialog" });
    populateDialogChildren(dialog);
    bodyEl.appendChild(dialog);
  }

  const createdTextareas = [];
  const documentObj = {
    documentElement: rootEl,
    body: bodyEl,
    get hidden() { return docHidden; },
    set hidden(v) { docHidden = Boolean(v); },
    get activeElement() { return activeElement; },
    set activeElement(v) { activeElement = v; },
    getElementById: id => (id === "wikiNoticeDialog" ? dialog : null),
    querySelector: sel => (sel === "#wikiNoticeDialog" ? dialog : null),
    createElement(tag) {
      const el = makeElement(tag);
      if (String(tag).toLowerCase() === "dialog") {
        dialog = el;
        populateDialogChildren(el);
      }
      if (String(tag).toLowerCase() === "textarea") {
        createdTextareas.push(el);
      }
      return el;
    },
    execCommand(cmd) {
      documentObj._lastExecCommand = cmd;
      return execCommandResult;
    },
    addEventListener(type, fn, capture = false) {
      const key = `${type}:${Boolean(capture)}`;
      if (!docListeners.has(key)) docListeners.set(key, []);
      docListeners.get(key).push(fn);
    },
    removeEventListener(type, fn, capture = false) {
      const key = `${type}:${Boolean(capture)}`;
      const list = docListeners.get(key);
      if (!list) return;
      const idx = list.indexOf(fn);
      if (idx >= 0) list.splice(idx, 1);
    },
    dispatch(type, event = {}, capture = false) {
      const key = `${type}:${Boolean(capture)}`;
      for (const fn of [...(docListeners.get(key) || [])]) fn(event);
    },
  };

  class FakeMutationObserver {
    constructor(cb) {
      this._cb = cb;
      this.disconnected = false;
      observerCallbacks.push(this);
    }
    observe() {}
    disconnect() { this.disconnected = true; }
  }

  const storageMap = new Map(Object.entries(initialStorage));
  const storageObj = {
    getItem: k => (storageMap.has(k) ? storageMap.get(k) : null),
    setItem: (k, v) => { storageMap.set(k, String(v)); },
    removeItem: k => { storageMap.delete(k); },
  };

  const windowObj = {
    document: documentObj,
    console,
    navigator: clipboardWrite === null
      ? {}
      : { clipboard: { writeText: clipboardWrite } },
    addEventListener(type, fn) {
      if (!winListeners.has(type)) winListeners.set(type, []);
      winListeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = winListeners.get(type);
      if (!list) return;
      const idx = list.indexOf(fn);
      if (idx >= 0) list.splice(idx, 1);
    },
  };

  if (opaqueStorage) {
    Object.defineProperty(windowObj, "localStorage", {
      get() {
        const err = new Error("Failed to read the 'localStorage' property from 'Window': Access is denied for this document.");
        err.name = "SecurityError";
        throw err;
      },
      configurable: true,
    });
  } else {
    windowObj.localStorage = storageObj;
  }

  if (requestHandler !== null) {
    windowObj.CompanionProduct = {
      async request(method, route, body) {
        requests.push({ method, route, body: body ? JSON.parse(JSON.stringify(body)) : undefined });
        return await requestHandler(method, route, body);
      },
    };
  }

  const sandbox = {
    window: windowObj,
    document: documentObj,
    navigator: windowObj.navigator,
    console,
    Date: clock.Date,
    setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    setInterval: clock.setInterval,
    clearInterval: clock.clearInterval,
    MutationObserver: FakeMutationObserver,
  };
  if (opaqueStorage) {
    Object.defineProperty(sandbox, "localStorage", {
      get() {
        const err = new Error("SecurityError: opaque origin");
        err.name = "SecurityError";
        throw err;
      },
      configurable: true,
    });
  } else {
    sandbox.localStorage = storageObj;
  }

  const ctx = vm.createContext(sandbox);
  vm.runInContext(WIKI_NOTICE_JS, ctx, { filename: "wiki-notice.js" });

  function markRoomReady() {
    rootEl.setAttribute("data-room-ready", "");
    rootEl.dataset.roomReady = "";
    for (const obs of observerCallbacks) {
      if (!obs.disconnected) obs._cb([]);
    }
  }

  return {
    api: ctx.window.CompanionWikiNotice,
    clock,
    requests,
    get dialog() { return dialog; },
    subEls,
    rootEl,
    documentObj,
    storageMap,
    createdTextareas,
    markRoomReady,
  };
}

const flush = () => new Promise(resolve => setImmediate(resolve));

test("首次安装（wikiNotice: false）：先进入 waiting_action 不自动倒计时，点击打开 Wiki 后走完 10 秒并持久化", async () => {
  const serverState = { memoryCompanion: false, wikiNotice: false };
  const h = createHarness({
    roomReady: false,
    requestHandler: async (method, route, body) => {
      assert.equal(route, "page/hint-preferences");
      if (method === "GET") return { dismissedHints: { ...serverState } };
      if (method === "POST") {
        assert.deepEqual(Object.keys(body).sort(), ["dismissed", "key"]);
        serverState[body.key] = body.dismissed;
        return { dismissedHints: { ...serverState } };
      }
      throw new Error(`unexpected ${method}`);
    },
  });

  const boot = h.api.checkAndOpen();
  await flush();

  // data-room-ready 尚未就绪，不得抢在启动幕前弹出
  assert.equal(h.requests.length, 1);
  assert.equal(h.requests[0].method, "GET");
  assert.equal(h.api.isOpen(), false);
  assert.equal(h.dialog.showModalCalls, 0);

  // 小屋就绪后弹出并进入 waiting_action（不自动启动倒计时）
  h.markRoomReady();
  await flush();

  assert.equal(h.api.isOpen(), true);
  assert.equal(h.api.stage(), "waiting_action");
  assert.equal(h.api.isLocked(), true);
  assert.equal(h.dialog.dataset.stage, "waiting_action");
  assert.equal(h.subEls.step1.dataset.stepState, "active");
  assert.equal(h.subEls.step1Label.textContent, "打开或复制 Wiki");
  assert.equal(h.subEls.step2.dataset.stepState, "pending");
  assert.equal(h.subEls.step2Label.textContent, "等待 10 秒后关闭");
  assert.equal(h.subEls.cardBadge.textContent, "第 1 步 · 点击任一按钮开始倒计时");
  assert.equal(h.subEls.timer.textContent, "待开始");
  assert.equal(h.subEls.confirm.disabled, true);
  assert.equal(h.subEls.confirm.getAttribute("aria-disabled"), "true");
  assert.equal(h.subEls.confirm.textContent, "请先打开或复制 Wiki");
  assert.equal(h.subEls.progress.style.getPropertyValue("--wiki-notice-progress"), "0.0000");
  assert.equal(h.clock.activeTimerCount(), 0, "未点击打开或复制前不应启动倒计时定时器");

  // 即使空等 60 秒也不得自动倒计时或解锁
  h.clock.advance(60_000);
  assert.equal(h.api.stage(), "waiting_action");
  assert.equal(h.api.isLocked(), true);
  assert.equal(h.subEls.timer.textContent, "待开始");
  assert.equal(h.subEls.confirm.disabled, true);

  // 点击「打开插件 Wiki」：立即转入 counting（10s -> 1s）
  h.dialog.dispatch("click", { target: h.subEls.link });
  assert.equal(h.api.stage(), "counting");
  assert.equal(h.api.isLocked(), true);
  assert.equal(h.api.remainingSeconds(), 10);
  assert.equal(h.subEls.step1.dataset.stepState, "done");
  assert.equal(h.subEls.step1Num.textContent, "✓");
  assert.equal(h.subEls.step1Label.textContent, "已获取 Wiki");
  assert.equal(h.subEls.step2.dataset.stepState, "active");
  assert.equal(h.subEls.step2Label.textContent, "倒计时 10s");
  assert.equal(h.subEls.cardBadge.textContent, "✓ 已触发倒计时");
  assert.equal(h.subEls.timer.textContent, "10s");
  assert.equal(h.subEls.confirm.disabled, true);
  assert.equal(h.subEls.confirm.textContent, "请阅读 Wiki（10s）");
  assert.match(h.subEls.status.textContent, /已打开插件 Wiki.*10 秒倒计时/);

  // 走 5 秒：仍保持锁定且显示 5s
  h.clock.advance(5000);
  assert.equal(h.api.stage(), "counting");
  assert.equal(h.api.remainingSeconds(), 5);
  assert.equal(h.subEls.step2Label.textContent, "倒计时 5s");
  assert.equal(h.subEls.confirm.textContent, "请阅读 Wiki（5s）");
  assert.equal(h.subEls.progress.style.getPropertyValue("--wiki-notice-progress"), "0.5000");

  // 走完剩余 5 秒：进入 unlocked、清理定时器、启用确认按钮
  h.clock.advance(5000);
  assert.equal(h.api.stage(), "unlocked");
  assert.equal(h.api.isLocked(), false);
  assert.equal(h.api.remainingSeconds(), 0);
  assert.equal(h.subEls.step2.dataset.stepState, "done");
  assert.equal(h.subEls.step2Num.textContent, "✓");
  assert.equal(h.subEls.step2Label.textContent, "已可关闭");
  assert.equal(h.subEls.timer.textContent, "已解锁");
  assert.equal(h.subEls.confirm.disabled, false);
  assert.equal(h.subEls.confirm.getAttribute("aria-disabled"), "false");
  assert.equal(h.subEls.confirm.textContent, "我已阅读并了解，进入陪伴小屋");
  assert.equal(h.dialog.dataset.unlocked, "true");
  assert.equal(h.subEls.progress.style.getPropertyValue("--wiki-notice-progress"), "1.0000");
  assert.equal(h.clock.activeTimerCount(), 0, "解锁后应立即清理倒计时定时器");

  // 点击确认关闭按钮：立即关闭并持久化 wikiNotice: true
  h.dialog.dispatch("click", { target: h.subEls.confirm, preventDefault() {} });
  assert.equal(h.api.isOpen(), false);
  assert.equal(h.api.stage(), "idle");
  const outcome = await boot;
  await h.api.lastPersistPromise();

  assert.equal(outcome.opened, true);
  assert.equal(outcome.dismissed, true);
  assert.equal(serverState.wikiNotice, true);
  assert.equal(h.requests.length, 2);
  assert.deepEqual(h.requests[1], {
    method: "POST",
    route: "page/hint-preferences",
    body: { key: "wikiNotice", dismissed: true },
  });

  // 再次打开（模拟刷新重载）：服务端已记录 wikiNotice: true，不再弹窗
  const second = await h.api.checkAndOpen({ forceLoad: true });
  assert.equal(second.opened, false);
  assert.equal(second.dismissed, true);
  assert.equal(h.dialog.showModalCalls, 1);
});

test("点击「复制 Wiki 地址」或中键点击链接启动倒计时，重复点击绝不重置倒计时", async () => {
  let copyCount = 0;
  const h = createHarness({
    roomReady: true,
    clipboardWrite: async text => {
      assert.equal(text, "https://vue.syuan.org");
      copyCount += 1;
    },
    requestHandler: async () => ({ dismissedHints: { memoryCompanion: false, wikiNotice: false } }),
  });

  const boot = h.api.checkAndOpen();
  await flush();
  assert.equal(h.api.stage(), "waiting_action");

  // 点击「复制 Wiki 地址」立即进入 counting 并完成复制
  h.dialog.dispatch("click", { target: h.subEls.copy, preventDefault() {} });
  assert.equal(h.api.stage(), "counting", "点击复制应同步立即启动倒计时");
  await flush();
  assert.equal(copyCount, 1);
  assert.match(h.subEls.status.textContent, /已复制 Wiki 地址.*10 秒倒计时/);

  // 走 6 秒后剩余 4 秒
  h.clock.advance(6000);
  assert.equal(h.api.remainingSeconds(), 4);

  // 倒计时途中重复点击「打开插件 Wiki」与「复制 Wiki 地址」均不得重置倒计时
  h.dialog.dispatch("click", { target: h.subEls.link });
  assert.equal(h.api.remainingSeconds(), 4, "重复点击打开 Wiki 不得重置倒计时");
  h.dialog.dispatch("click", { target: h.subEls.copy, preventDefault() {} });
  await flush();
  assert.equal(copyCount, 2, "重复点击复制仍正常复制地址");
  assert.equal(h.api.remainingSeconds(), 4, "重复点击复制 Wiki 不得重置倒计时");

  // 走完剩余 4 秒后解锁；解锁后再次点击 Open/Copy 不得重新锁定
  h.clock.advance(4000);
  assert.equal(h.api.stage(), "unlocked");
  assert.equal(h.api.isLocked(), false);
  h.dialog.dispatch("click", { target: h.subEls.link });
  assert.equal(h.api.stage(), "unlocked");
  assert.equal(h.subEls.confirm.disabled, false);

  h.api.confirmAndClose();
  await boot;

  // 验证中键 auxclick（button === 1）同样触发倒计时
  const hMid = createHarness({
    roomReady: true,
    requestHandler: async () => ({ dismissedHints: { wikiNotice: false } }),
  });
  const bootMid = hMid.api.checkAndOpen();
  await flush();
  assert.equal(hMid.api.stage(), "waiting_action");
  hMid.dialog.dispatch("auxclick", { button: 0, target: hMid.subEls.link });
  assert.equal(hMid.api.stage(), "waiting_action", "非中键 auxclick 不触发");
  hMid.dialog.dispatch("auxclick", { button: 1, target: hMid.subEls.link });
  assert.equal(hMid.api.stage(), "counting", "中键点击打开 Wiki 应触发倒计时");
  hMid.api.destroy();
  await bootMid;
});

test("切换标签页阅读 Wiki 后返回（visibilitychange）按墙钟实时补齐进度并解锁", async () => {
  const h = createHarness({
    roomReady: true,
    requestHandler: async () => ({ dismissedHints: { wikiNotice: false } }),
  });

  const boot = h.api.checkAndOpen();
  await flush();

  h.dialog.dispatch("click", { target: h.subEls.link });
  assert.equal(h.api.stage(), "counting");
  assert.equal(h.api.remainingSeconds(), 10);

  // 模拟浏览器切到后台阅读 Wiki 12 秒，期间 setInterval 被节流未回调
  h.documentObj.hidden = true;
  h.clock.jumpWallClock(12_000);
  assert.equal(h.api.stage(), "counting");

  // 返回 AstrBot 标签页触发 visibilitychange -> 按 Date.now() 立即解锁
  h.documentObj.hidden = false;
  h.documentObj.dispatch("visibilitychange", {}, false);

  assert.equal(h.api.stage(), "unlocked");
  assert.equal(h.api.isLocked(), false);
  assert.equal(h.api.remainingSeconds(), 0);
  assert.equal(h.subEls.confirm.disabled, false);
  assert.equal(h.subEls.confirm.textContent, "我已阅读并了解，进入陪伴小屋");
  assert.equal(h.clock.activeTimerCount(), 0);

  h.api.confirmAndClose();
  await boot;
});

test("旧版升级（dismissedHints 含 memoryCompanion: true 但缺 wikiNotice）会触发一次弹窗", async () => {
  const h = createHarness({
    roomReady: true,
    requestHandler: async (method) => {
      if (method === "GET") return { dismissedHints: { memoryCompanion: true } };
      return { dismissedHints: { memoryCompanion: true, wikiNotice: true } };
    },
  });

  const boot = h.api.checkAndOpen();
  await flush();

  assert.equal(h.api.isOpen(), true);
  assert.equal(h.api.stage(), "waiting_action");
  assert.equal(h.api.isLocked(), true);

  h.dialog.dispatch("click", { target: h.subEls.link });
  assert.equal(h.api.stage(), "counting");
  h.clock.advance(10_000);
  assert.equal(h.api.stage(), "unlocked");
  h.api.confirmAndClose();
  await boot;
  await h.api.lastPersistPromise();
  assert.equal(h.api.isOpen(), false);
  assert.equal(h.api.isDismissed(), true);
});

test("已关闭用户（wikiNotice: true）绝不弹窗且零闪现", async () => {
  const h = createHarness({
    roomReady: true,
    requestHandler: async () => ({ dismissedHints: { memoryCompanion: false, wikiNotice: true } }),
  });

  const outcome = await h.api.checkAndOpen();
  assert.equal(outcome.opened, false);
  assert.equal(outcome.dismissed, true);
  assert.equal(h.api.isOpen(), false);
  assert.equal(h.dialog.showModalCalls, 0);
  assert.equal(h.clock.activeTimerCount(), 0);
});

test("waiting_action 与 counting 两阶段均不可绕过（Esc、cancel、遮罩、合成点击、意外 close()、Ctrl+K、/），且提示区分清晰", async () => {
  const h = createHarness({
    roomReady: true,
    requestHandler: async () => ({ dismissedHints: { memoryCompanion: false, wikiNotice: false } }),
  });

  const boot = h.api.checkAndOpen();
  await flush();
  assert.equal(h.api.stage(), "waiting_action");

  // --- 阶段 A：waiting_action ---
  // 1. 强行合成点击确认按钮
  h.subEls.confirm.disabled = false;
  h.dialog.dispatch("click", { target: h.subEls.confirm, preventDefault() {} });
  assert.equal(h.api.isOpen(), true);
  assert.equal(h.api.stage(), "waiting_action");
  assert.equal(h.subEls.confirm.disabled, true);
  assert.equal(h.subEls.linkCard.dataset.nudge, "true", "waiting_action 尝试关闭应高亮引导 Wiki 卡片");
  assert.match(h.subEls.status.textContent, /请先点击上方「打开插件 Wiki」或「复制 Wiki 地址」/);

  // 2. dialog cancel 事件（原生 Esc）
  let cancelPrevented = false;
  h.dialog.dispatch("cancel", { preventDefault() { cancelPrevented = true; }, stopPropagation() {} });
  assert.equal(cancelPrevented, true);
  assert.equal(h.api.isOpen(), true);
  assert.equal(h.api.stage(), "waiting_action");

  // 3. 全局快捷键拦截 Escape / Ctrl+K / Meta+K / `/`
  for (const keyEvt of [
    { key: "Escape" },
    { key: "k", ctrlKey: true },
    { key: "K", metaKey: true },
    { key: "/" },
  ]) {
    let prevented = false;
    let stoppedImmediate = false;
    h.documentObj.dispatch("keydown", {
      ...keyEvt,
      preventDefault() { prevented = true; },
      stopPropagation() {},
      stopImmediatePropagation() { stoppedImmediate = true; },
    }, true);
    assert.equal(prevented, true, `${JSON.stringify(keyEvt)} 应被阻止`);
    assert.equal(stoppedImmediate, true, `${JSON.stringify(keyEvt)} 应阻断后续全局快捷键`);
  }

  // 4. 点击遮罩区域 + 意外 close()
  h.dialog.dispatch("click", { target: h.dialog, preventDefault() {} });
  assert.equal(h.api.stage(), "waiting_action");
  const opensBeforeA = h.dialog.showModalCalls;
  h.dialog.close("bypass-waiting");
  assert.equal(h.dialog.open, true, "waiting_action 意外 close() 必须立即重开");
  assert.equal(h.dialog.showModalCalls, opensBeforeA + 1);
  assert.equal(h.api.stage(), "waiting_action");

  // --- 阶段 B：counting ---
  h.dialog.dispatch("click", { target: h.subEls.link });
  assert.equal(h.api.stage(), "counting");
  h.clock.advance(3000);
  assert.equal(h.api.remainingSeconds(), 7);

  let cancelPreventedB = false;
  h.dialog.dispatch("cancel", { preventDefault() { cancelPreventedB = true; }, stopPropagation() {} });
  assert.equal(cancelPreventedB, true);
  assert.match(h.subEls.status.textContent, /7 秒后即可关闭/);

  h.dialog.dispatch("click", { target: h.dialog, preventDefault() {} });
  assert.equal(h.api.isOpen(), true);

  const opensBeforeB = h.dialog.showModalCalls;
  h.dialog.close("bypass-counting");
  assert.equal(h.dialog.open, true, "counting 意外 close() 必须立即重开");
  assert.equal(h.dialog.showModalCalls, opensBeforeB + 1);
  assert.equal(h.requests.filter(r => r.method === "POST").length, 0);

  // 走完剩余 7 秒后可正常关闭
  h.clock.advance(7000);
  assert.equal(h.api.stage(), "unlocked");
  h.dialog.dispatch("click", { target: h.subEls.confirm, preventDefault() {} });
  await boot;
  assert.equal(h.api.isOpen(), false);
});

test("沙盒 opaque-origin iframe（localStorage 抛 SecurityError）下完整流程与降级均零异常", async () => {
  // 场景 A：有服务端 API + localStorage 抛 SecurityError
  const hServer = createHarness({
    roomReady: true,
    opaqueStorage: true,
    requestHandler: async (method, route, body) => {
      if (method === "GET") return { dismissedHints: { memoryCompanion: false, wikiNotice: false } };
      return { dismissedHints: { memoryCompanion: false, wikiNotice: Boolean(body?.dismissed) } };
    },
  });
  const bootA = hServer.api.checkAndOpen();
  await flush();
  assert.equal(hServer.api.isOpen(), true);
  hServer.dialog.dispatch("click", { target: hServer.subEls.link });
  hServer.clock.advance(10_000);
  hServer.api.confirmAndClose();
  await bootA;
  await hServer.api.lastPersistPromise();
  assert.equal(hServer.api.isDismissed(), true);

  // 场景 B：宿主 API 不可用（bridge_unavailable）且 localStorage 抛 SecurityError -> 不崩
  const hOfflineOpaque = createHarness({
    roomReady: true,
    opaqueStorage: true,
    requestHandler: async () => {
      throw Object.assign(new Error("bridge unavailable"), { code: "bridge_unavailable" });
    },
  });
  const bootB = hOfflineOpaque.api.checkAndOpen();
  await flush();
  assert.equal(hOfflineOpaque.api.isOpen(), true);
  hOfflineOpaque.dialog.dispatch("click", { target: hOfflineOpaque.subEls.link });
  hOfflineOpaque.clock.advance(10_000);
  hOfflineOpaque.api.confirmAndClose();
  await bootB;
  await hOfflineOpaque.api.lastPersistPromise();
  assert.equal(hOfflineOpaque.api.isOpen(), false);

  // 场景 C：无宿主 API 且 localStorage 可写 -> 走本地存储降级，第二次不再弹出
  const hLocal = createHarness({
    roomReady: true,
    opaqueStorage: false,
    requestHandler: null,
  });
  const bootC = hLocal.api.checkAndOpen();
  await flush();
  assert.equal(hLocal.api.isOpen(), true);
  hLocal.dialog.dispatch("click", { target: hLocal.subEls.link });
  hLocal.clock.advance(10_000);
  hLocal.api.confirmAndClose();
  await bootC;
  await hLocal.api.lastPersistPromise();
  assert.equal(hLocal.storageMap.get(hLocal.api.LOCAL_STORAGE_KEY), "1");

  const secondLocal = await hLocal.api.checkAndOpen({ forceLoad: true });
  assert.equal(secondLocal.opened, false);
  assert.equal(secondLocal.dismissed, true);
});

test("一键复制 Wiki 地址：支持 Clipboard API、textarea execCommand 回退与双失败提示", async () => {
  // 1. Clipboard API 成功（同时触发倒计时）
  let copiedText = "";
  const hClip = createHarness({
    clipboardWrite: async text => { copiedText = text; },
    requestHandler: async () => ({ dismissedHints: { wikiNotice: false } }),
  });
  const boot1 = hClip.api.checkAndOpen();
  await flush();
  const ok1 = await hClip.api.copyWikiUrl();
  assert.equal(ok1, true);
  assert.equal(copiedText, "https://vue.syuan.org");
  assert.equal(hClip.api.stage(), "counting");
  assert.equal(hClip.subEls.copy.dataset.copied, "true");
  assert.match(hClip.subEls.status.textContent, /已复制 Wiki 地址.*10 秒倒计时/);
  hClip.api.destroy();
  await boot1;

  // 2. Clipboard API 抛错 -> 自动回退 textarea + execCommand("copy") 并移除临时节点
  const hFallback = createHarness({
    clipboardWrite: async () => { throw new Error("NotAllowedError"); },
    execCommandResult: true,
    requestHandler: async () => ({ dismissedHints: { wikiNotice: false } }),
  });
  const boot2 = hFallback.api.checkAndOpen();
  await flush();
  const ok2 = await hFallback.api.copyWikiUrl();
  assert.equal(ok2, true);
  assert.equal(hFallback.api.stage(), "counting");
  assert.equal(hFallback.createdTextareas.length, 1);
  assert.equal(hFallback.createdTextareas[0].value, "https://vue.syuan.org");
  assert.equal(hFallback.createdTextareas[0].isConnected, false, "临时 textarea 复制后应立即移除");
  assert.equal(hFallback.documentObj._lastExecCommand, "copy");
  hFallback.api.destroy();
  await boot2;

  // 3. 两种方式均失败 -> 仍启动倒计时并给出手动复制提示
  const hFail = createHarness({
    clipboardWrite: null,
    execCommandResult: false,
    requestHandler: async () => ({ dismissedHints: { wikiNotice: false } }),
  });
  const boot3 = hFail.api.checkAndOpen();
  await flush();
  const ok3 = await hFail.api.copyWikiUrl();
  assert.equal(ok3, false);
  assert.equal(hFail.api.stage(), "counting");
  assert.match(hFail.subEls.status.textContent, /手动复制.*https:\/\/vue\.syuan\.org/);
  hFail.api.destroy();
  await boot3;
});

test("外观与设置页「提示与引导」集成 wikiNotice 开关，支持读取与恢复提示", async () => {
  let wikiDismissed = true;
  const setCalls = [];
  const handlers = {};
  const switches = {};
  const root = {
    innerHTML: "",
    addEventListener(type, fn) { handlers[type] = fn; },
    removeEventListener(type) { delete handlers[type]; },
    querySelector(sel) {
      if (sel === "[data-ap-hint='wikiNotice']") return switches.wiki || null;
      return null;
    },
    querySelectorAll: () => [],
  };
  const win = {
    CompanionTheme: { THEMES: [{ id: "courtyard", label: "庭院", note: "清新", light: "day", mode: "light" }], label: () => "庭院" },
    CompanionDisplayPreferences: { largeText: () => false, setLargeText: () => false },
    CompanionProduct: {
      appearance: () => ({ theme: "courtyard", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      setAppearance: (_, v) => v,
      resetAppearance: () => ({ theme: "courtyard", density: "standard", radius: "standard", typeScale: "m", motion: "full" }),
      followLight: () => false,
      setFollowLight: v => v,
    },
    CompanionWikiNotice: {
      isDismissed: () => wikiDismissed,
      load: async () => ({ dismissed: wikiDismissed, source: "server" }),
      setDismissed: async flag => {
        setCalls.push(flag);
        wikiDismissed = Boolean(flag);
        return wikiDismissed;
      },
    },
    matchMedia: () => ({ matches: false }),
    setTimeout, clearTimeout,
  };
  const ctx = vm.createContext({ window: win, matchMedia: win.matchMedia, setTimeout, clearTimeout, console });
  vm.runInContext(APPEARANCE_JS, ctx, { filename: "appearance-page.js" });

  ctx.window.CompanionAppearancePage.mount(root);
  await flush();
  assert.match(root.innerHTML, /aria-checked="false" data-ap-hint="wikiNotice"/);
  assert.match(root.innerHTML, /首次打开时显示插件 Wiki 阅读提示/);

  const attrs = { "data-ap-hint": "wikiNotice", "aria-checked": "false" };
  const sw = {
    dataset: { apHint: "wikiNotice" },
    classList: { toggle() {} },
    setAttribute(k, v) { attrs[k] = v; },
    getAttribute: k => attrs[k],
    closest: sel => (sel === "[data-ap-hint]" ? sw : null),
  };
  switches.wiki = sw;
  handlers.click({ target: sw });
  await flush();

  assert.deepEqual(setCalls, [false]);
  assert.equal(attrs["aria-checked"], "true");
  ctx.window.CompanionAppearancePage.unmount();
});

test("静态接入契约：css-sources.json、index.html 脚本顺序、app.js 快捷键拦截与零硬编码色值", () => {
  assert.ok(CSS_SOURCES.includes("wiki-notice.css"), "css-sources.json 必须包含 wiki-notice.css");
  assert.doesNotMatch(INDEX_HTML, /<link[^>]+href="wiki-notice\.css/, "不得在 index.html 单独外链 wiki-notice.css");

  const scripts = [...INDEX_HTML.matchAll(/<script(?![^>]*\btype=)[^>]*\ssrc="([^"?]+)[^"]*"[^>]*>/g)]
    .map(m => m[1])
    .filter(name => !name.startsWith("assets/") && !name.startsWith("workspace-bundles/"));
  const wikiIdx = scripts.indexOf("wiki-notice.js");
  const readyIdx = scripts.indexOf("module-ready.js");
  assert.ok(wikiIdx >= 0, "index.html 必须加载 wiki-notice.js");
  assert.ok(wikiIdx < readyIdx, "wiki-notice.js 必须在 module-ready.js 之前加载");
  assert.equal(scripts.at(-1), "module-ready.js", "module-ready.js 必须保持为最后一个非工作区脚本");
  assert.match(INDEX_HTML, /<dialog id="wikiNoticeDialog" class="wiki-notice-dialog"/, "index.html 应包含原生 #wikiNoticeDialog");

  assert.match(APP_JS, /CompanionWikiNotice\?\.checkAndOpen/, "app.js 启动探测应接入 CompanionWikiNotice.checkAndOpen");
  assert.match(APP_JS, /CompanionWikiNotice\?\.isOpen\?\.\(\)/, "app.js 全局 keydown 应在 Wiki 提示打开时让位");

  const cssNoComments = WIKI_NOTICE_CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  assert.doesNotMatch(cssNoComments, /#[0-9a-fA-F]{3,8}\b/, "wiki-notice.css 不得包含硬编码十六进制色值");
  assert.doesNotMatch(cssNoComments, /\b(?:rgba?|hsla?)\(/, "wiki-notice.css 不得包含硬编码 rgb/hsl 色值");
  assert.match(cssNoComments, /\.wiki-notice-dialog\[open\]\s*\{[^}]*visibility:\s*visible/, "打开态必须有防御性 visibility: visible");
  assert.match(WIKI_NOTICE_JS, /https:\/\/vue\.syuan\.org/, "弹窗必须指向官方 Wiki 地址");
  assert.match(WIKI_NOTICE_JS, /二次开发/, "弹窗文案必须涵盖二次开发与源码修改提示");
  assert.match(WIKI_NOTICE_JS, /visibilitychange/, "弹窗必须监听 visibilitychange 同步后台阅读墙钟时间");
});
