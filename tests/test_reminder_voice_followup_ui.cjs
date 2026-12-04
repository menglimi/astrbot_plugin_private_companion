"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const REPO_ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(REPO_ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function makeUiContext() {
  const windowObj = {
    document: {
      hidden: false,
      body: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} } },
      documentElement: { dataset: {} },
      addEventListener() {},
      removeEventListener() {},
      querySelector: () => null,
      querySelectorAll: () => [],
      getElementById: () => null,
    },
    location: { hash: "", pathname: "/", search: "" },
    history: { replaceState() {}, pushState() {} },
    addEventListener() {},
    removeEventListener() {},
    CompanionWorkbench: {
      escapeHTML: s => String(s ?? ""),
    },
  };
  const ctx = vm.createContext({
    window: windowObj,
    document: windowObj.document,
    globalThis: windowObj,
    location: windowObj.location,
    history: windowObj.history,
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    console,
    setTimeout,
    clearTimeout,
    Intl,
    Math,
    Date,
    JSON,
    Object,
    Array,
    Map,
    Set,
    Number,
    String,
    Boolean,
    RegExp,
    URLSearchParams,
  });
  windowObj.window = windowObj;
  for (const file of ["workbench-page.js", "search-engine.js", "config-editor.js", "contact-page.js"]) {
    vm.runInContext(readPage(file), ctx, { filename: file });
  }
  return ctx;
}

test("config-editor exposes all 4 natural reminder & follow-up fields with labels and helps", () => {
  const ctx = makeUiContext();
  const spec = ctx.window.CompanionConfigEditors.spec["proactive.contact"];
  const appointment = spec.sections.find(s => s.id === "appointment");
  assert.ok(appointment, "appointment section must exist");

  const expectedFields = [
    "reminder_persona_voice_enabled",
    "reminder_followup_enabled",
    "reminder_followup_interval_minutes",
    "reminder_followup_max_count",
  ];
  for (const field of expectedFields) {
    assert.ok(appointment.fields.includes(field), `${field} missing from appointment section`);
    assert.ok(spec.order.includes(field), `${field} missing from order`);
    assert.ok(typeof spec.labels[field] === "string" && spec.labels[field].length > 0, `${field} missing label`);
    assert.ok(typeof spec.helps[field] === "string" && spec.helps[field].length > 0, `${field} missing help`);
  }

  assert.equal(ctx.window.CompanionContactPage.viewForField("reminder_persona_voice_enabled", "appointment"), "sources");
  assert.equal(ctx.window.CompanionContactPage.viewForField("reminder_followup_enabled", "appointment"), "sources");
  assert.equal(ctx.window.CompanionContactPage.viewForField("reminder_followup_interval_minutes", "appointment"), "sources");
  assert.equal(ctx.window.CompanionContactPage.viewForField("reminder_followup_max_count", "appointment"), "sources");
});

test("contact-page sources view renders all 4 reminder controls with strict bounds", () => {
  const contactSource = readPage("contact-page.js");
  assert.match(contactSource, /srcToggle\("reminder_persona_voice_enabled"/);
  assert.match(contactSource, /srcToggle\("reminder_followup_enabled"/);
  assert.match(contactSource, /srcNumber\("reminder_followup_interval_minutes"[^)]*3,\s*120/);
  assert.match(contactSource, /srcNumber\("reminder_followup_max_count"[^)]*1,\s*5/);
});

test("search-engine ranks all reminder voice and follow-up search aliases in top 3", () => {
  const ctx = makeUiContext();
  const engine = ctx.window.CompanionSearchEngine;
  const entries = ctx.window.CompanionConfigEditors.searchEntries()
    .filter(item => item.group === "proactive.contact");
  const prepared = engine.prepare(entries);

  const probes = [
    ["自然提醒", "reminder_persona_voice_enabled"],
    ["主动提醒", "reminder_persona_voice_enabled"],
    ["提醒追催", "reminder_followup_enabled"],
    ["未回复追催", "reminder_followup_enabled"],
    ["追催间隔", "reminder_followup_interval_minutes"],
    ["追催次数", "reminder_followup_max_count"],
  ];
  for (const [query, expectedField] of probes) {
    const hits = engine.search(prepared, query);
    const top3 = hits.slice(0, 3).map(item => item.item.field);
    assert.ok(
      top3.includes(expectedField),
      `query "${query}" should rank ${expectedField} in top 3, got ${JSON.stringify(hits.slice(0, 5).map(h => ({ field: h.item.field, score: h.score })))}`,
    );
  }
});
