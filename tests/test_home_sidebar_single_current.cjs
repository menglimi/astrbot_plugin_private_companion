"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/home-sidebar.js"), "utf8");

function loadSidebar() {
  const windowObj = {};
  vm.runInNewContext(source, {
    window: windowObj,
    Date, Intl, Math, Number, String, Array, Object, Set, Map, RegExp, JSON,
  });
  return windowObj.CompanionHomeSidebar;
}

test("renderSchedule renders at most 1 [进行中] badge, 1 data-current row, and 1 current progress dot when items overlap", () => {
  const sidebar = loadSidebar();
  const now = Date.parse("2026-12-04T02:58:00Z"); // 10:58 Asia/Shanghai
  const html = sidebar.renderSchedule({
    now,
    state: {
      timezone_policy: {effective_role_timezone: "Asia/Shanghai", timezone_mode: "follow_user"},
      occurrences: {
        items: [
          {
            id: "planned-slot1",
            sequence: 0,
            kind: "role_plan",
            state: "accepted",
            title: "上午开手热身与主曲目慢练",
            start: "2026-12-04T01:45:00Z", // 09:45 CST
            end: "2026-12-04T04:00:00Z",   // 12:00 CST
          },
          {
            id: "planned-slot2",
            sequence: 0,
            kind: "role_plan",
            state: "accepted",
            title: "上午开手与独奏曲目慢练",
            start: "2026-12-04T02:50:00Z", // 10:50 CST (latest start!)
            end: "2026-12-04T04:10:00Z",   // 12:10 CST
          },
          {
            id: "planned-lunch",
            sequence: 0,
            kind: "role_plan",
            state: "accepted",
            title: "午餐与午间小憩",
            start: "2026-12-04T04:25:00Z", // 12:25 CST
            end: "2026-12-04T05:55:00Z",   // 13:55 CST
          },
        ],
      },
      planning: {enabled: true, calendar_enabled: true},
    },
    life: {activities: [], config: {diary_enabled: false}},
  });

  const nowBadges = html.match(/<span class="home-agenda-now-badge">进行中<\/span>/g) || [];
  const currentRows = html.match(/data-current="true"/g) || [];
  const currentDots = html.match(/class="home-agenda-progress-node" data-tone="current"/g) || [];

  assert.equal(nowBadges.length, 1, "must render at most 1 [进行中] badge");
  assert.equal(currentRows.length, 1, "must mark at most 1 row as data-current=true");
  assert.equal(currentDots.length, 1, "must render at most 1 active progress dot");
  // Latest start (10:50) wins over earlier overlapping start (09:45)
  assert.match(html, /class="home-agenda-status"[^>]*data-tone="current"[\s\S]*?<strong>上午开手与独奏曲目慢练<\/strong>/);
});

test("selectCurrentItem tie-break order: order===0 -> latest start DESC -> shortest duration ASC -> temporary -> key DESC", () => {
  const sidebar = loadSidebar();
  const base = Date.parse("2026-12-04T02:00:00Z");

  // 1. Live confirmed activity (order === 0) beats later calendar item (order === 1)
  const live = {key: "activity:live", order: 0, tone: "current", start: base, end: base + 7200e3};
  const cal = {key: "calendar:1", order: 1, tone: "current", start: base + 1800e3, end: base + 2400e3};
  assert.equal(sidebar.selectCurrentItem([cal, live]), live);

  // 2. Latest start DESC wins among calendar items
  const earlier = {key: "calendar:a", order: 1, tone: "current", start: base, end: base + 3600e3};
  const later = {key: "calendar:b", order: 1, tone: "current", start: base + 600e3, end: base + 4200e3};
  assert.equal(sidebar.selectCurrentItem([earlier, later]), later);

  // 3. Same start -> shortest duration ASC wins
  const longer = {key: "calendar:long", order: 1, tone: "current", start: base, end: base + 7200e3};
  const shorter = {key: "calendar:short", order: 1, tone: "current", start: base, end: base + 1800e3};
  assert.equal(sidebar.selectCurrentItem([longer, shorter]), shorter);

  // 4. Same start & duration -> temporary === true wins
  const plan = {key: "calendar:z", order: 1, tone: "current", start: base, end: base + 1800e3, temporary: false};
  const adhoc = {key: "calendar:a", order: 1, tone: "current", start: base, end: base + 1800e3, temporary: true};
  assert.equal(sidebar.selectCurrentItem([plan, adhoc]), adhoc);

  // 5. Same start, duration, temporary -> key DESC deterministic tie-break
  const k1 = {key: "calendar:001", order: 1, tone: "current", start: base, end: base + 1800e3, temporary: false};
  const k2 = {key: "calendar:002", order: 1, tone: "current", start: base, end: base + 1800e3, temporary: false};
  assert.equal(sidebar.selectCurrentItem([k1, k2]), k2);
});
