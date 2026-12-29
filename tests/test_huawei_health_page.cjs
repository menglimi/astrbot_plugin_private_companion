"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/huawei-health-page.js"), "utf8");
const flush = async () => { for (let i = 0; i < 8; i += 1) await new Promise(resolve => setImmediate(resolve)); };
let chromium;
try { ({chromium} = require("playwright")); } catch (_) {}

function status() {
  return {
    bound: false,
    cookie: {exists: false, count: 0, mtime: ""},
    token: {cached: false, left: 0, obtained_at: ""},
    credentials: {state: "absent", account_masked: ""},
    login: {state: "IDLE", message: "尚未开始登录", need: {}},
    browser: {found: true, path: "msedge.exe"},
    latest: null,
  };
}

function harness(requestOverride, productOverrides = {}) {
  const requests = [];
  const listeners = new Map();
  const fields = new Map();
  const addField = (selector, kind, initial) => {
    const field = kind === "checkbox"
      ? {kind, checked: initial, defaultChecked: initial, value: ""}
      : {kind, value: initial || ""};
    fields.set(selector, field);
    return field;
  };
  addField("[data-hw-account]", "text", "");
  addField("[data-hw-password]", "text", "");
  addField("[data-hw-cookie-json]", "text", "");
  addField("[data-hw-sms]", "text", "");
  for (const name of ["CASTGC", "sid", "hwid_cas_sid", "HuaweiID_CAS_ISCASLOGIN", "CASLOGINSITE", "LOGINACCSITE"]) {
    addField(`[data-hw-cookie="${name}"]`, "text", "");
  }
  addField("[data-hw-login-auto-trust]", "checkbox", true);
  addField("[data-hw-login-prefer-auto]", "checkbox", false);
  addField("[data-hw-login-visible-fallback]", "checkbox", false);

  const root = {
    isConnected: true,
    _html: "",
    get innerHTML() { return this._html; },
    set innerHTML(value) {
      this._html = String(value);
      for (const field of fields.values()) {
        if (field.kind === "checkbox") field.checked = field.defaultChecked;
        else field.value = "";
      }
    },
    querySelector(selector) { return fields.get(selector) || null; },
    addEventListener(type, handler) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(handler);
    },
    removeEventListener(type, handler) {
      const handlers = listeners.get(type) || [];
      listeners.set(type, handlers.filter(item => item !== handler));
    },
    dispatch(type, event = {}) {
      for (const handler of listeners.get(type) || []) handler(event);
    },
  };
  const product = {
    ...productOverrides,
    request: requestOverride || (async (method, route, body, options) => {
      requests.push({method, route, body, options});
      if (route === "huawei-health/status") return status();
      if (route === "perception-native") return {model: {edit_token: "token", settings: {health_enabled: false}}};
      return {ok: true, status: status()};
    }),
  };
  const window = {CompanionProduct: product};
  vm.runInNewContext(source, {window, crypto, setInterval, clearInterval, setTimeout, clearTimeout, console});
  window.CompanionHuaweiHealthPage.mount(root);
  return {root, requests, page: window.CompanionHuaweiHealthPage, fields};
}

function click(root, data) {
  const button = {
    dataset: data,
    closest(selector) { return selector.includes("data-hw-action") || selector.includes("data-hw-trust") ? this : null; },
  };
  root.dispatch("click", {target: button});
}

test("Huawei binding card renders both cookie and account-password paths", async () => {
  const {root} = harness();
  await flush();
  assert.match(root.innerHTML, /运动健康/);
  assert.match(root.innerHTML, /方式一 · 账号密码登录/);
  assert.match(root.innerHTML, /方式二 · Cookie 导入/);
  assert.match(root.innerHTML, /导入 Cookie/);
  assert.match(root.innerHTML, /打开浏览器登录/);
  assert.match(root.innerHTML, /拉取最新健康数据/);
  assert.match(root.innerHTML, /data-hw-cookie="CASTGC"/);
  assert.match(root.innerHTML, /健康摘要进入当前私聊/);
  assert.match(root.innerHTML, /允许健康事件参与主动联系/);
});

test("expired Huawei access and historical snapshots are not live readings", async () => {
  const {root, page} = harness(async (_method, route, query) => {
    if (route === "huawei-health/status") {
      assert.equal(query.refresh, "1");
      return {...status(), bound: true, token: {cached: true, valid: false, left: 0},
        latest: {observed_at: "2026-10-01T00:00:00Z", summary: "历史记录"}, summary_available: false,
        mobile_snapshots: {available: true, fresh: false, sources: [{source: "healthkit", days: 1}]}};
    }
    return {model: {settings: {health_enabled: false}}};
  });
  await flush();
  assert.match(root.innerHTML, /华为待验证/);
  assert.match(root.innerHTML, /历史摘要 · 已过期/);
  assert.match(root.innerHTML, /快照已过期/);
  assert.doesNotMatch(root.innerHTML, /有效 · 剩余|已连接|手机端已同步/);
  page.unmount();
});

test("mobile health snapshots render without a Huawei account", async () => {
  const {root} = harness(async (_method, route) => {
    if (route === "huawei-health/status") {
      return {...status(), mobile_snapshots: {
        available: true, sources: [{source: "healthkit", days: 1}],
        latest_date: "2026-12-11", latest_captured_at: 1796958000,
      }};
    }
    return {model: {edit_token: "token", settings: {health_enabled: false}}};
  });

  await flush();
  assert.match(root.innerHTML, /手机端已同步/);
  assert.match(root.innerHTML, /Apple 健康（iOS）（1 天）/);
  assert.match(root.innerHTML, /2026-12-11/);
  assert.match(root.innerHTML, /华为运动健康云端直连/);
});

test("buttons dispatch credential and cookie actions instead of doing nothing", async () => {
  const {root, requests, fields} = harness();
  await flush();
  fields.get("[data-hw-account]").value = "13378490269";
  fields.get("[data-hw-password]").value = "secret-pass";
  root.dispatch("input", {});
  click(root, {hwAction: "credential-save"});
  await flush();
  const save = requests.find(item => item.route === "huawei-health/credentials");
  assert.equal(JSON.stringify(save?.body), JSON.stringify({account: "13378490269", password: "secret-pass"}));
  assert.equal(fields.get("[data-hw-password]").value, "");

  fields.get('[data-hw-cookie="CASTGC"]').value = "cookie-value";
  fields.get("[data-hw-cookie-json]").value = '[{"name":"sid","value":"sid-value"}]';
  root.dispatch("input", {});
  click(root, {hwAction: "cookie-import"});
  await flush();
  const imported = requests.find(item => item.route === "huawei-health/cookie/import");
  assert.equal(imported?.body.json, '[{"name":"sid","value":"sid-value"}]');
  assert.equal(imported?.body.fields.CASTGC, "cookie-value");
  assert.equal(imported?.body.fields.sid, "");
});

test("cookie import shows the specific missing-cookie reason", async () => {
  const failure = Object.assign(new Error("huawei_health_cookie_invalid"), {
    data: {code: "huawei_health_cookie_invalid"},
    reason: "缺少必要的 cookie：CASTGC、sid。请把六项都填上，或改用整段 JSON 导出。",
  });
  const {root, fields} = harness(async (method, route) => {
    if (route === "huawei-health/status") return status();
    if (route === "perception-native") return {model: {edit_token: "token", settings: {health_enabled: false}}};
    throw failure;
  });
  await flush();
  assert.match(root.innerHTML, /\.id1\.cloud\.huawei\.com/);
  assert.match(root.innerHTML, /不在 health 域/);
  fields.get("[data-hw-cookie-json]").value = '[{"name":"CASLOGINSITE","value":"1"}]';
  root.dispatch("input", {});
  click(root, {hwAction: "cookie-import"});
  await flush();
  assert.match(root.innerHTML, /Cookie 导入失败：缺少必要的 cookie/);
  assert.match(root.innerHTML, /CASTGC/);
});

test("login actions forward checkbox choices and keep drafts across rerenders", async () => {
  const {root, requests, fields} = harness();
  await flush();
  fields.get("[data-hw-account]").value = "kept-account";
  fields.get("[data-hw-password]").value = "kept-password";
  fields.get("[data-hw-login-prefer-auto]").checked = true;
  fields.get("[data-hw-login-visible-fallback]").checked = true;
  root.dispatch("change", {});
  click(root, {hwAction: "login-start"});
  await flush();
  const started = requests.find(item => item.route === "huawei-health/login/start");
  assert.equal(JSON.stringify(started?.body), JSON.stringify({auto_trust: true, prefer_auto: true, visible_fallback: true}));
  assert.equal(fields.get("[data-hw-account]").value, "kept-account");
  assert.equal(fields.get("[data-hw-password]").value, "kept-password");
});

test("trust choices call the existing backend route", async () => {
  const {root, requests} = harness();
  await flush();
  click(root, {hwTrust: "later"});
  await flush();
  const trust = requests.find(item => item.route === "huawei-health/login/trust");
  assert.equal(JSON.stringify(trust?.body), JSON.stringify({choice: "later"}));
});

test("multi-host switches read and write only the selected private role", async () => {
  const requests = [];
  const scoped = "targets/private/roles/character/perception-native";
  let role;
  const {root, page} = harness(async (method, route, body) => {
    requests.push({method, route, body});
    if (route === "huawei-health/status") return status();
    if (route === scoped) return {model: {edit_token: "role-token", settings: {health_enabled: false}}};
    return {ok: true};
  }, {
    hosted: () => true, role: () => role,
    relative: path => path.replace("/astrbot_plugin_private_companion/", ""),
  });
  await flush();
  assert.deepEqual(requests.map(item => item.route), ["huawei-health/status"]);
  assert.doesNotMatch(root.innerHTML, /data-hw-perception-field/);

  role = {perception_native_api: "/astrbot_plugin_private_companion/" + scoped};
  page.mount(root);
  await flush();
  assert.match(root.innerHTML, /健康摘要进入当前私聊/);
  root.dispatch("change", {target: {dataset: {hwPerceptionField: "health_enabled"}, checked: true}});
  await flush();
  const write = requests.find(item => item.method === "POST");
  assert.equal(write?.route, scoped + "/configure");
  assert.ok(requests.filter(item => item.route === scoped).every(item => item.body.layer === "window"));
  assert.equal(write.body.layer, "window");
  assert.equal(write.body.command.edit_token, "role-token");
  assert.equal(write.body.command.changes.health_enabled, true);
  assert.ok(!requests.some(item => item.route.startsWith("perception-native")));
  page.unmount();
});

function pollingHarness(requestOverride, {hidden = false} = {}) {
  const timers = new Map();
  const scheduledDelays = [];
  let nextTimerId = 1;
  const docListeners = new Map();
  const listeners = new Map();
  const fields = new Map();
  const addField = (selector, kind, initial) => {
    const field = kind === "checkbox"
      ? {kind, checked: initial, defaultChecked: initial, value: ""}
      : {kind, value: initial || ""};
    fields.set(selector, field);
    return field;
  };
  addField("[data-hw-account]", "text", "");
  addField("[data-hw-password]", "text", "");
  addField("[data-hw-cookie-json]", "text", "");
  addField("[data-hw-sms]", "text", "");
  for (const name of ["CASTGC", "sid", "hwid_cas_sid", "HuaweiID_CAS_ISCASLOGIN", "CASLOGINSITE", "LOGINACCSITE"]) {
    addField(`[data-hw-cookie="${name}"]`, "text", "");
  }
  addField("[data-hw-login-auto-trust]", "checkbox", true);
  addField("[data-hw-login-prefer-auto]", "checkbox", false);
  addField("[data-hw-login-visible-fallback]", "checkbox", false);

  const document = {
    hidden,
    addEventListener(type, handler) {
      if (!docListeners.has(type)) docListeners.set(type, []);
      docListeners.get(type).push(handler);
    },
    removeEventListener(type, handler) {
      const list = docListeners.get(type) || [];
      docListeners.set(type, list.filter(item => item !== handler));
    },
    setHidden(nextHidden) {
      this.hidden = Boolean(nextHidden);
      for (const handler of [...(docListeners.get("visibilitychange") || [])]) handler();
    },
    listenerCount(type) {
      return (docListeners.get(type) || []).length;
    },
  };
  const root = {
    isConnected: true,
    _html: "",
    get innerHTML() { return this._html; },
    set innerHTML(value) {
      this._html = String(value);
      for (const field of fields.values()) {
        if (field.kind === "checkbox") field.checked = field.defaultChecked;
        else field.value = "";
      }
    },
    querySelector(selector) { return fields.get(selector) || null; },
    addEventListener(type, handler) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(handler);
    },
    removeEventListener(type, handler) {
      const list = listeners.get(type) || [];
      listeners.set(type, list.filter(item => item !== handler));
    },
    dispatch(type, event = {}) {
      for (const handler of listeners.get(type) || []) handler(event);
    },
  };
  const fakeSetTimeout = (cb, delay) => {
    const id = nextTimerId++;
    scheduledDelays.push(delay);
    timers.set(id, {cb, delay});
    return id;
  };
  const fakeClearTimeout = id => { timers.delete(id); };
  const fireNextTimer = async () => {
    const entry = timers.entries().next();
    if (entry.done) return false;
    const [id, {cb}] = entry.value;
    timers.delete(id);
    cb();
    await flush();
    return true;
  };

  const product = {request: requestOverride};
  const window = {CompanionProduct: product};
  vm.runInNewContext(source, {
    window, document, crypto,
    setInterval, clearInterval,
    setTimeout: fakeSetTimeout,
    clearTimeout: fakeClearTimeout,
    console,
  });
  window.CompanionHuaweiHealthPage.mount(root);
  return {
    root, document, fields, timers, scheduledDelays, fireNextTimer,
    page: window.CompanionHuaweiHealthPage,
  };
}

test("login polling backs off and pauses at the cap with a resume button", async () => {
  let loginState = {state: "IDLE", message: "尚未开始登录", need: {}};
  let tokenState = {cached: false, valid: false, left: 0, obtained_at: ""};
  let statusCalls = 0;
  let refreshCalls = 0;
  const {root, fields, timers, scheduledDelays, fireNextTimer, page} = pollingHarness(async (_method, route) => {
    if (route === "huawei-health/status") {
      statusCalls += 1;
      return {...status(), bound: tokenState.valid, token: tokenState, login: loginState};
    }
    if (route === "huawei-health/login/start") {
      loginState = {state: "NEED_SMS", message: "等待手机验证码", need: {sms: true}};
      return loginState;
    }
    if (route === "huawei-health/refresh") {
      refreshCalls += 1;
      return {
        latest: {observed_at: "2026-12-29T12:00:00Z", summary: "今日心率 60 bpm"},
        status: {...status(), bound: true, token: tokenState, login: loginState},
      };
    }
    if (route === "perception-native") {
      return {model: {edit_token: "tok", settings: {health_enabled: true}}};
    }
    return {ok: true};
  });

  await flush();
  assert.equal(statusCalls, 1);
  click(root, {hwAction: "login-start"});
  await flush();
  assert.equal(timers.size, 1);

  fields.get("[data-hw-sms]").value = "123";
  root.dispatch("input", {});

  let ticks = 0;
  while (timers.size > 0 && ticks < 100) {
    await fireNextTimer();
    ticks += 1;
  }

  assert.equal(timers.size, 0, "polling stops cleanly once the cap is reached");
  assert.equal(ticks, 45, "bounded polling stops after the configured maximum attempts");
  assert.ok(scheduledDelays.includes(2000), "starts with responsive 2s checks");
  assert.ok(scheduledDelays.includes(5000), "backs off to 5s while waiting on user input");
  assert.ok(scheduledDelays.includes(10000), "backs off further to 10s on prolonged input wait");
  assert.match(root.innerHTML, /data-hw-action="poll-resume"/);
  assert.match(root.innerHTML, /继续检查状态/);
  assert.equal(fields.get("[data-hw-sms]").value, "123", "draft SMS code is preserved on limit pause");

  const callsAtCap = statusCalls;
  await flush();
  assert.equal(statusCalls, callsAtCap, "no further background requests occur after pausing");

  // Resume while still pending restarts polling cleanly from 2s.
  scheduledDelays.length = 0;
  click(root, {hwAction: "poll-resume"});
  await flush();
  assert.equal(statusCalls, callsAtCap + 1);
  assert.equal(timers.size, 1);
  assert.equal(scheduledDelays[0], 2000);
  assert.doesNotMatch(root.innerHTML, /data-hw-action="poll-resume"/);

  // Completing login stops polling and triggers summary refresh once.
  loginState = {state: "DONE", message: "登录成功", need: {}};
  tokenState = {cached: true, valid: true, left: 3000, obtained_at: "2026-12-29 20:00:00"};
  await fireNextTimer();
  assert.equal(timers.size, 0);
  assert.equal(refreshCalls, 1);
  page.unmount();
});

test("login polling pauses while document is hidden and resumes when visible again", async () => {
  let loginState = {state: "NEED_TRUST", message: "等待信任选择", need: {trust: true}};
  let statusCalls = 0;
  const {root, document, timers, fireNextTimer, page} = pollingHarness(async (_method, route) => {
    if (route === "huawei-health/status") {
      statusCalls += 1;
      return {...status(), login: loginState};
    }
    if (route === "perception-native") {
      return {model: {edit_token: "tok", settings: {health_enabled: false}}};
    }
    return {ok: true};
  });

  await flush();
  assert.equal(statusCalls, 1);
  assert.equal(timers.size, 1);
  assert.equal(document.listenerCount("visibilitychange"), 1);

  // Hiding the document clears the pending timer and stops polling.
  document.setHidden(true);
  assert.equal(timers.size, 0);
  const callsWhileHidden = statusCalls;
  await flush();
  assert.equal(statusCalls, callsWhileHidden);

  // Returning to the foreground resumes polling immediately and stops once login completes.
  loginState = {state: "DONE", message: "登录成功", need: {}};
  document.setHidden(false);
  assert.equal(timers.size, 1);
  await fireNextTimer();
  assert.equal(statusCalls, callsWhileHidden + 1);
  assert.equal(timers.size, 0);

  // Unmounting removes the visibility listener cleanly.
  page.unmount();
  assert.equal(document.listenerCount("visibilitychange"), 0);
  document.setHidden(true);
  document.setHidden(false);
  assert.equal(timers.size, 0);
});

test("mounting while document is already hidden defers polling until visible", async () => {
  let statusCalls = 0;
  const {document, timers, fireNextTimer, page} = pollingHarness(async (_method, route) => {
    if (route === "huawei-health/status") {
      statusCalls += 1;
      return {...status(), login: {state: "LAUNCHING", message: "正在启动浏览器", need: {}}};
    }
    if (route === "perception-native") {
      return {model: {edit_token: "tok", settings: {health_enabled: false}}};
    }
    return {ok: true};
  }, {hidden: true});

  await flush();
  assert.equal(statusCalls, 1);
  assert.equal(timers.size, 0, "no poll timer is scheduled while mounted in a hidden tab");

  document.setHidden(false);
  assert.equal(timers.size, 1, "polling resumes once the tab becomes visible");
  await fireNextTimer();
  assert.equal(statusCalls, 2);
  page.unmount();
});

test("Chromium renders the resume button at poll cap and pauses polling when hidden", {skip: chromium ? false : "playwright unavailable"}, async t => {
  const options = {
    headless: true,
    args: ["--disable-dev-shm-usage"],
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE} : {}),
  };
  let browser;
  try {
    browser = await chromium.launch(options);
  } catch (error) {
    t.skip(`Chromium unavailable: ${error.message}`);
    return;
  }
  t.after(async () => { await browser?.close(); });

  const page = await browser.newPage();
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await page.setContent('<div id="mount"></div>');
  await page.evaluate(() => {
    let hidden = false;
    Object.defineProperty(document, "hidden", {configurable: true, get: () => hidden});
    window.__setHidden = value => {
      hidden = Boolean(value);
      document.dispatchEvent(new Event("visibilitychange"));
    };
    const timers = new Map();
    let seq = 1;
    window.__delays = [];
    window.__timerCount = () => timers.size;
    window.__fireNextTimer = () => {
      const first = timers.entries().next();
      if (first.done) return false;
      const [id, fn] = first.value;
      timers.delete(id);
      fn();
      return true;
    };
    window.setTimeout = (fn, delay) => {
      const id = seq++;
      window.__delays.push(delay);
      timers.set(id, fn);
      return id;
    };
    window.clearTimeout = id => { timers.delete(id); };
    window.__statusCalls = 0;
    window.__loginState = {state: "NEED_SMS", message: "等待手机验证码", need: {sms: true}};
    window.CompanionProduct = {
      async request(_method, route) {
        if (route === "huawei-health/status") {
          window.__statusCalls += 1;
          return {
            bound: false,
            cookie: {exists: false, count: 0, mtime: ""},
            token: {cached: false, valid: false, left: 0, obtained_at: ""},
            credentials: {state: "absent"},
            login: window.__loginState,
            browser: {found: true, path: "msedge.exe"},
            latest: null,
          };
        }
        return {model: {edit_token: "tok", settings: {health_enabled: false}}};
      },
    };
  });
  await page.addScriptTag({content: source});
  await page.evaluate(() => {
    window.CompanionHuaweiHealthPage.mount(document.getElementById("mount"));
  });
  await page.waitForSelector("[data-hw-login-state]");

  // Hiding pauses polling; showing restores it.
  await page.evaluate(() => window.__setHidden(true));
  assert.equal(await page.evaluate(() => window.__timerCount()), 0);
  await page.evaluate(() => window.__setHidden(false));
  assert.equal(await page.evaluate(() => window.__timerCount()), 1);

  // Exhaust poll cap and verify the resume button renders and works when clicked.
  const fired = await page.evaluate(async () => {
    let count = 0;
    while (window.__timerCount() > 0 && count < 100) {
      window.__fireNextTimer();
      await new Promise(resolve => queueMicrotask(resolve));
      await new Promise(resolve => queueMicrotask(resolve));
      count += 1;
    }
    return count;
  });
  assert.equal(fired, 45);
  assert.equal(await page.evaluate(() => window.__timerCount()), 0);
  const resumeBtn = page.locator('[data-hw-action="poll-resume"]');
  await resumeBtn.waitFor({state: "visible"});
  assert.equal((await resumeBtn.textContent()).trim(), "继续检查状态");

  await resumeBtn.click();
  await page.waitForFunction(() => !document.querySelector('[data-hw-action="poll-resume"]'));
  assert.equal(await page.evaluate(() => window.__timerCount()), 1);
  assert.deepEqual(pageErrors, []);
});

test("hiding the document while the final poll is in flight still pauses cleanly on return", async () => {
  let statusCalls = 0;
  let resolveDeferred = null;
  const {root, document, timers, fireNextTimer, page} = pollingHarness(async (_method, route) => {
    if (route === "huawei-health/status") {
      statusCalls += 1;
      if (statusCalls === 46) {
        return await new Promise(resolve => { resolveDeferred = resolve; });
      }
      return {...status(), login: {state: "NEED_SMS", message: "等待手机验证码", need: {sms: true}}};
    }
    if (route === "perception-native") {
      return {model: {edit_token: "tok", settings: {health_enabled: false}}};
    }
    return {ok: true};
  });

  await flush();
  assert.equal(statusCalls, 1);

  for (let i = 0; i < 44; i += 1) {
    assert.equal(await fireNextTimer(), true);
  }
  assert.equal(statusCalls, 45);
  assert.equal(timers.size, 1);

  // Fire the 45th poll so it is in flight, then hide the document before it resolves.
  const entry = timers.entries().next();
  const [id, {cb}] = entry.value;
  timers.delete(id);
  cb();
  await flush();
  assert.equal(statusCalls, 46);
  assert.ok(typeof resolveDeferred === "function");

  document.setHidden(true);
  resolveDeferred({...status(), login: {state: "NEED_SMS", message: "等待手机验证码", need: {sms: true}}});
  await flush();
  assert.equal(timers.size, 0);

  // Returning to foreground resumes instead of deadlocking, finishes the 45th poll, and shows the resume button.
  document.setHidden(false);
  assert.equal(timers.size, 1);
  await fireNextTimer();
  assert.equal(timers.size, 0);
  assert.match(root.innerHTML, /data-hw-action="poll-resume"/);
  assert.match(root.innerHTML, /继续检查状态/);
  assert.match(root.innerHTML, /已暂停自动检查状态/);
  page.unmount();
});

test("poll-resume displays progress while auto-refreshing DONE status and pauses immediately on error at cap", async () => {
  let statusCalls = 0;
  let failOnCall = 46;
  let loginState = {state: "NEED_SMS", message: "等待手机验证码", need: {sms: true}};
  let tokenState = {cached: false, valid: false, left: 0, obtained_at: ""};
  let resolveRefresh = null;

  const {root, timers, fireNextTimer, page} = pollingHarness(async (_method, route) => {
    if (route === "huawei-health/status") {
      statusCalls += 1;
      if (statusCalls === failOnCall) {
        throw new Error("temporary network blip");
      }
      return {...status(), bound: tokenState.valid, token: tokenState, login: loginState};
    }
    if (route === "huawei-health/login/start") {
      return loginState;
    }
    if (route === "huawei-health/refresh") {
      return await new Promise(resolve => { resolveRefresh = resolve; });
    }
    if (route === "perception-native") {
      return {model: {edit_token: "tok", settings: {health_enabled: true}}};
    }
    return {ok: true};
  });

  await flush();
  click(root, {hwAction: "login-start"});
  await flush();

  for (let i = 0; i < 44; i += 1) {
    assert.equal(await fireNextTimer(), true);
  }
  // 45th poll encounters a single error and immediately pauses at cap without another timer.
  assert.equal(await fireNextTimer(), true);
  assert.equal(timers.size, 0);
  assert.match(root.innerHTML, /data-hw-action="poll-resume"/);

  // When user resumes after login finished, progress notice is displayed while refresh is in flight.
  failOnCall = -1;
  loginState = {state: "DONE", message: "登录成功", need: {}};
  tokenState = {cached: true, valid: true, left: 3000, obtained_at: "2026-12-29 22:00:00"};
  click(root, {hwAction: "poll-resume"});
  await flush();
  assert.match(root.innerHTML, /登录成功，正在拉取运动健康数据/);
  assert.ok(typeof resolveRefresh === "function");

  resolveRefresh({
    latest: {observed_at: "2026-12-29T14:00:00Z", summary: "最新心率 58 bpm"},
    status: {...status(), bound: true, token: tokenState, login: loginState},
  });
  await flush();
  assert.match(root.innerHTML, /最新心率 58 bpm/);
  assert.equal(timers.size, 0);
  page.unmount();
});
