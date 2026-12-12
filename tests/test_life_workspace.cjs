const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element {
  constructor() {
    this.listeners = new Map();
    this.children = [];
    this.dataset = {};
    this.value = "";
    this.textContent = "";
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.open = false;
  }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  replaceChildren(...children) { this.children = children; }
  append(...children) { this.children.push(...children); }
  querySelectorAll() { return this.children; }
  setAttribute() {}
  showModal() { this.open = true; }
  close() { this.open = false; }
  click() { this.listeners.get("click")?.({preventDefault() {}}); }
  submit() { this.listeners.get("submit")?.({preventDefault() {}}); }
}

test("life workspace sends with getRandomValues and localizes command errors", async () => {
  const sourcePath = path.join(__dirname, "..", "pages", "日记与生活", "app.js");
  const source = fs.readFileSync(sourcePath, "utf8");
  const ids = new Set([...source.matchAll(/\$\("([^"]+)"\)/g)].map((match) => match[1]));
  const elements = new Map([...ids].map((id) => [id, new Element()]));
  const document = {
    hidden: false,
    getElementById: (id) => elements.get(id) || new Element(),
    createElement: () => new Element(),
    querySelectorAll: () => [],
    addEventListener() {},
  };
  const requests = [];
  const status = {
    role_id: "role-test",
    host_state: "running",
    config: {
      enabled: true, diary_enabled: true, sleep_enabled: true, reading_enabled: false,
      derive_enabled: false, timezone: "UTC", diary_time: "22:00", sleep_time: "23:00",
      sleep_timezone: "UTC", sleep_variation_minutes: 0, sleep_window_minutes: 60,
      sleep_minutes: 480,
    },
    journals: [{
      kind: "diary", local_date: "2026-09-21", state: "active", revision: 2, view_token: "journal-view",
      unavailable_reason: "journal_dependency_changed", unavailable_details: {realign_token: "dependency-check"},
    }], activities: [], receipts: [], running: [],
    next_diary_at: null, next_sleep_at: null, next_date: null, next_activity: null,
    view_token: "view-test", edit_token: "edit-test", sleep_schedule: null,
  };
  const bridge = {
    ready: async () => bridge,
    getContext: () => ({display: {role_name: "测试角色"}}),
    apiGet: async () => status,
    apiPost: async (endpoint, body) => {
      requests.push({endpoint, body});
      return {status: "error", data: {code: "life_command_invalid"}};
    },
  };
  const webCrypto = {
    getRandomValues(bytes) {
      bytes.fill(10);
      return bytes;
    },
  };
  const sandbox = {
    window: {crypto: webCrypto, AstrBotPluginPage: bridge},
    document,
    Option: class extends Element {
      constructor(label, value) { super(); this.textContent = label; this.value = value; }
    },
    setTimeout,
    clearTimeout,
  };
  vm.runInNewContext(source, sandbox, {filename: sourcePath});
  await new Promise(setImmediate);
  await new Promise(setImmediate);

  elements.get("start-sleep").click();
  elements.get("editor-form").submit();
  await new Promise(setImmediate);

  assert.equal(requests.length, 1);
  assert.equal(requests[0].endpoint, "life/command");
  assert.match(requests[0].body.operation_key, /^(?:[0-9a-f]{32}|life-[0-9]+-[a-z0-9]+)$/);
  assert.equal(elements.get("notice").textContent, "生活记录或操作信息已变化，请刷新后重新尝试。");

  const realign = elements.get("journal-detail").children.at(-1).children.find(b => b.textContent === "重新对齐依赖版本");
  realign.click();
  assert.equal(elements.get("editor").open, true);
  assert.equal(elements.get("dialog-title").textContent, "重新对齐依赖版本");
  assert.equal(requests.length, 1);
  elements.get("editor-form").submit();
  await new Promise(setImmediate);

  assert.equal(requests.length, 2);
  assert.equal(requests[1].body.action, "realign_journal_dependencies");
  assert.equal(requests[1].body.expected_revision, 2);
  assert.equal(requests[1].body.dependency_token, "dependency-check");
});

test("reading source dialog refreshes the book list after a host save", async () => {
  const sourcePath = path.join(__dirname, "..", "pages", "日记与生活", "app.js");
  const source = fs.readFileSync(sourcePath, "utf8");
  const ids = new Set([...source.matchAll(/\$\("([^"]+)"\)/g)].map(match => match[1]));
  ids.add("reading-list");
  const elements = new Map([...ids].map(id => [id, new Element()]));
  const status = {
    role_id: "role-modal", host_state: "running", view_token: "view-test",
    reading_shelf: {page: 1, pages: 2, titles: ["长篇", "书二", "书三", "书四"],
      books: [{title: "长篇", parts: ["part1", "part2"]}]},
    reading_activities: [1, 2].map(n => ({activity_id: "part" + n, kind: "reading", state: "completed",
      start_offset: (n - 1) * 10, end_offset: n * 10, title: "长篇", reflection: "读后感" + n})),
    config: {enabled: true, sleep_minutes: 480, timezone: "UTC", diary_time: "22:00", sleep_time: "23:00"},
    journals: [], activities: [], receipts: [], running: [],
  };
  const tokens = [];
  let reads = 0;
  let saved = true;
  const bridge = {
    ready: async () => bridge,
    getContext: () => ({display: {role_name: "测试角色"}}),
    apiGet: async () => { reads += 1; return status; },
    apiPost: async () => assert.fail("the cottage already saved the reading source"),
    addReadingSource: async (token, titles) => {
      assert.deepEqual(titles, status.reading_shelf.titles);
      tokens.push(token);
      return saved;
    },
  };
  const sandbox = {
    window: {AstrBotPluginPage: bridge},
    document: {hidden: false, getElementById: id => elements.get(id) || new Element(),
      createElement: () => new Element(), querySelectorAll: () => [], addEventListener() {}},
    Option: class extends Element { constructor(label, value) { super(); this.textContent = label; this.value = value; } },
    setTimeout, clearTimeout,
  };
  vm.runInNewContext(source, sandbox, {filename: sourcePath});
  await new Promise(setImmediate);

  const shelf = elements.get("reading-list");
  assert.equal(shelf.children.length, 1);
  const selector = shelf.children[0].children.find(child => child.className === "reading-part");
  selector.value = "part2";
  selector.listeners.get("change")();
  assert.ok(shelf.children[0].children.some(child => child.textContent === "读后感2"));
  assert.equal(elements.get("shelf-prev").disabled, true);
  assert.equal(elements.get("shelf-next").disabled, false);
  const addSource = elements.get("add-text").listeners.get("click");
  await addSource();
  assert.deepEqual(tokens, ["view-test"]);
  assert.equal(reads, 2);
  assert.equal(elements.get("editor").open, false);

  saved = false;
  await addSource();
  assert.equal(reads, 2);
  assert.equal(elements.get("editor").open, false);

  saved = null;
  await addSource();
  assert.equal(elements.get("editor").open, true);
});

test("life workspace mobile compact spacing overrides roomy density in cascade order", () => {
  const cssPath = path.join(__dirname, "..", "pages", "日记与生活", "style.css");
  const css = fs.readFileSync(cssPath, "utf8");
  const densityMainIdx = css.indexOf(":root[data-density] main { padding: var(--pad); }");
  const embeddedRoomyIdx = css.indexOf(':root[data-embedded="true"][data-density="roomy"] main');
  assert.ok(densityMainIdx > 0, "density main rule should exist");
  assert.ok(embeddedRoomyIdx > densityMainIdx, "embedded roomy density rule should follow density main");

  const tail = css.slice(embeddedRoomyIdx);
  const mobileBlockMatch = tail.match(/@media\s*\(max-width:\s*640px\)\s*\{([\s\S]*?)\n\}/);
  assert.ok(mobileBlockMatch, "mobile <=640px media block should appear after density rules");
  const mobileBlock = mobileBlockMatch[1];
  assert.match(
    mobileBlock,
    /:root\[data-density\]\s+main\s*\{\s*padding:\s*14px\s+14px\b/,
    "mobile <=640px must re-assert compact standalone main padding after density rules",
  );
  assert.match(
    mobileBlock,
    /:root\[data-embedded="true"\]\[data-density\]\s+main\s*\{\s*padding:\s*10px\s+12px\s+16px\s*;/,
    "mobile <=640px must re-assert compact embedded main padding after embedded density rules",
  );
  assert.match(
    mobileBlock,
    /:root\[data-density\]\s+:is\(\.activity,\s*\.retry-form\)\s*\{\s*padding:\s*14px\s+15px\s*;/,
    "mobile <=640px must re-assert compact card padding after density rules",
  );
});

test("life workspace displays effective legacy role_city mode and omits unchanged timezone_mode on unrelated save", async () => {
  const sourcePath = path.join(__dirname, "..", "pages", "日记与生活", "app.js");
  const source = fs.readFileSync(sourcePath, "utf8");
  const ids = new Set([...source.matchAll(/\$\("([^"]+)"\)/g)].map((match) => match[1]));
  const configFieldIds = [
    "enabled", "diary_enabled", "sleep_enabled", "reading_enabled", "derive_enabled",
    "timezone_mode", "timezone", "diary_time", "sleep_time", "sleep_timezone",
    "sleep_variation_minutes", "sleep_window_minutes", "sleep_minutes",
  ];
  for (const id of configFieldIds) ids.add(id);
  const elements = new Map([...ids].map((id) => [id, new Element()]));
  const document = {
    hidden: false,
    getElementById: (id) => elements.get(id) || new Element(),
    createElement: () => new Element(),
    querySelectorAll: () => [],
    addEventListener() {},
  };
  const requests = [];
  const status = {
    role_id: "role-legacy-tz",
    host_state: "running",
    config: {
      enabled: true, diary_enabled: true, sleep_enabled: true, reading_enabled: false,
      derive_enabled: false, timezone_mode: "follow_user", timezone: "Asia/Shanghai",
      diary_time: "22:00", sleep_time: "23:30", sleep_timezone: "Europe/Berlin",
      sleep_variation_minutes: 0, sleep_window_minutes: 60, sleep_minutes: 480,
    },
    journals: [], activities: [], receipts: [], running: [],
    next_diary_at: null, next_sleep_at: null, next_date: null, next_activity: null,
    view_token: "view-legacy", edit_token: "edit-legacy",
    sleep_schedule: {
      timezone_mode: "role_city",
      effective_role_timezone: "Europe/Berlin",
      user_timezone: "Asia/Shanghai",
      is_cross_timezone: true,
      next_sleep_at: null,
    },
  };
  const bridge = {
    ready: async () => bridge,
    getContext: () => ({display: {role_name: "测试角色"}}),
    apiGet: async () => status,
    apiPost: async (endpoint, body) => {
      requests.push({endpoint, body});
      return {status: "ok", data: {state: "completed"}};
    },
  };
  const webCrypto = {
    getRandomValues(bytes) {
      bytes.fill(7);
      return bytes;
    },
  };
  const sandbox = {
    window: {crypto: webCrypto, AstrBotPluginPage: bridge},
    document,
    Option: class extends Element {
      constructor(label, value) { super(); this.textContent = label; this.value = value; }
    },
    setTimeout,
    clearTimeout,
  };
  vm.runInNewContext(source, sandbox, {filename: sourcePath});
  await new Promise(setImmediate);
  await new Promise(setImmediate);

  // 1. Legacy cross-timezone users must see their active effective mode ("role_city"), not default "follow_user".
  assert.equal(elements.get("timezone_mode").value, "role_city");

  // 2. Saving an unrelated setting must NOT emit timezone_mode in changes.
  elements.get("diary_time").value = "23:15";
  elements.get("config-form").submit();
  await new Promise(setImmediate);
  await new Promise(setImmediate);

  assert.equal(requests.length, 1);
  assert.equal(requests[0].endpoint, "life/command");
  assert.equal(requests[0].body.action, "configure");
  assert.equal(requests[0].body.changes.diary_time, "23:15");
  assert.equal("timezone_mode" in requests[0].body.changes, false,
    "unchanged timezone_mode must be omitted so legacy auto-inferred role_city is not overwritten");

  // 3. Explicitly changing timezone_mode MUST persist the new selection.
  elements.get("timezone_mode").value = "follow_user";
  elements.get("config-form").submit();
  await new Promise(setImmediate);
  await new Promise(setImmediate);

  assert.equal(requests.length, 2);
  assert.equal(requests[1].body.changes.timezone_mode, "follow_user");
});
