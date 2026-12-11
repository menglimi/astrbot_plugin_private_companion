const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.listeners = new Map();
    this.children = [];
    this.dataset = {};
    this.value = "";
    this.textContent = "";
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.open = false;
    this.className = "";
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

function collectText(el) {
  return [el.textContent || "", ...(el.children || []).map(collectText)].filter(Boolean).join("\n");
}

function findButtons(el) {
  const out = [];
  if (el.tagName === "BUTTON") out.push(el);
  for (const child of el.children || []) out.push(...findButtons(child));
  return out;
}

function mountLifeApp(journals) {
  const sourcePath = path.join(__dirname, "..", "pages", "日记与生活", "app.js");
  const source = fs.readFileSync(sourcePath, "utf8");
  const ids = new Set([...source.matchAll(/\$\("([^"]+)"\)/g)].map((m) => m[1]));
  const elements = new Map([...ids].map((id) => [id, new Element()]));
  const document = {
    hidden: false,
    getElementById: (id) => elements.get(id) || new Element(),
    createElement: (tag) => new Element(tag),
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
    journals, activities: [], receipts: [], running: [],
    next_diary_at: null, next_sleep_at: null, next_date: null, next_activity: null,
    view_token: "view-test", edit_token: "edit-test", sleep_schedule: null,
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
  const webCrypto = { getRandomValues(bytes) { bytes.fill(11); return bytes; } };
  const sandbox = {
    window: {crypto: webCrypto, AstrBotPluginPage: bridge},
    document,
    Option: class extends Element {
      constructor(label, value) { super("option"); this.textContent = label; this.value = value; }
    },
    setTimeout,
    clearTimeout,
  };
  vm.runInNewContext(source, sandbox, {filename: sourcePath});
  return {elements, requests};
}

test("life UI preserves edit impact warning and exposes one-click realign only when can_realign is true", async () => {
  const {elements, requests} = mountLifeApp([
    {
      kind: "diary", local_date: "2026-09-20", revision: 2, state: "active",
      body: "第一天正文。", afterglow: "", summary: null, dream_fragments: [],
      unavailable_reason: null, unavailable_details: {},
      dependent_journals: [{local_date: "2026-09-21", kind: "diary"}],
      dependent_journal_count: 1, view_token: "vt-d1",
    },
    {
      kind: "diary", local_date: "2026-09-21", revision: 1, state: "active",
      body: null, afterglow: null, summary: null, dream_fragments: [],
      unavailable_reason: "journal_dependency_changed",
      unavailable_details: {
        dependency: {kind: "diary", local_date: "2026-09-20", expected_revision: 1, current_revision: 2},
        can_realign: true,
      },
      dependent_journals: [], dependent_journal_count: 0, view_token: "vt-d2",
    },
    {
      kind: "diary", local_date: "2026-09-22", revision: 1, state: "active",
      body: null, afterglow: null, summary: null, dream_fragments: [],
      unavailable_reason: "source_revoked",
      unavailable_details: {can_realign: false},
      dependent_journals: [], dependent_journal_count: 0, view_token: "vt-d3",
    },
    {
      kind: "diary", local_date: "2026-09-23", revision: 1, state: "active",
      body: null, afterglow: null, summary: null, dream_fragments: [],
      unavailable_reason: "journal_dependency_changed",
      unavailable_details: {
        dependency: {kind: "diary", local_date: "2026-09-21", expected_revision: 1, current_revision: 1},
        can_realign: false,
      },
      dependent_journals: [], dependent_journal_count: 0, view_token: "vt-d4",
    },
  ]);
  await new Promise(setImmediate);
  await new Promise(setImmediate);

  // 1. Editing day1 shows dependent warning mentioning realign recovery
  const editBtn = findButtons(elements.get("journal-detail")).find(b => b.textContent === "更正正文");
  assert.ok(editBtn, "expected edit button on day1");
  editBtn.click();
  assert.match(elements.get("dialog-description").textContent, /1 篇后续日记/);
  assert.match(elements.get("dialog-description").textContent, /2026-09-21 日记/);
  assert.match(elements.get("dialog-description").textContent, /重新对齐依赖版本/);

  // 2. Selecting day2 displays upstream dependency message and one-click realign button
  const listButtons = findButtons(elements.get("journal-list"));
  listButtons[1].click();
  const detailText2 = collectText(elements.get("journal-detail"));
  assert.match(detailText2, /2026-09-20 日记.*版本 1.*版本 2/);
  const realignBtn = findButtons(elements.get("journal-detail")).find(b => b.textContent === "重新对齐依赖版本");
  assert.ok(realignBtn, "expected realign button when can_realign is true");
  realignBtn.click();
  await new Promise(setImmediate);
  assert.equal(requests.length, 1);
  assert.equal(requests[0].endpoint, "life/command");
  assert.equal(requests[0].body.action, "realign_journal_dependencies");
  assert.equal(requests[0].body.local_date, "2026-09-21");

  // 3. Selecting day3 (source_revoked) MUST NOT offer realign button
  listButtons[2].click();
  assert.equal(
    findButtons(elements.get("journal-detail")).find(b => b.textContent === "重新对齐依赖版本"),
    undefined,
    "revoked source must never offer realign button",
  );

  // 4. Selecting day4 (journal_dependency_changed with can_realign=false) MUST NOT offer realign button
  listButtons[3].click();
  assert.equal(
    findButtons(elements.get("journal-detail")).find(b => b.textContent === "重新对齐依赖版本"),
    undefined,
    "blocked dependency must not offer realign button",
  );
});
