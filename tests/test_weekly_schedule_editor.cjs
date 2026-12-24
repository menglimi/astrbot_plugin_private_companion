"use strict";

const assert = require("node:assert/strict");
const path = require("node:path");
const test = require("node:test");

let chromium;
try { ({chromium} = require("playwright")); } catch {}

test("the weekly schedule editor preserves imports and saves visual slot and date changes", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const house = path.join(__dirname, "../pages/陪伴小屋");
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    } : {}),
  });
  t.after(() => browser.close());
  const page = await browser.newPage({viewport: {width: 920, height: 800}});
  page.setDefaultTimeout(7000);
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await page.route("http://weekly-schedule.test/", route => route.fulfill({
    contentType: "text/html; charset=UTF-8",
    body: '<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready><body><main class="state-config-page"></main></body></html>',
  }));
  await page.goto("http://weekly-schedule.test/");
  await page.addStyleTag({path: path.join(house, "home-bundle.css")});
  await page.addStyleTag({path: path.join(house, "subpages-bundle.css")});
  for (const name of ["state-weekly-schedule", "state-maintenance", "state-editor"])
    await page.addScriptTag({path: path.join(house, name + ".js")});
  await page.evaluate(() => {
    const root = document.querySelector("main");
    const changed = () => {root.innerHTML = editor.markup({section: "state", feature: "planning"});};
    const editor = CompanionStateEditor.create({
      changed,
      api: async (method, route, command) => { window.savedCommand = command; return {operation_id: "saved"}; },
      refresh: async () => null,
      failed: error => { throw error; },
    });
    editor.setScope({installation_id: "demo", operator_id: "admin", path: "role/state", window_selected: false});
    editor.setStatus({
      role_edit_token: "role-draft-token",
      settings: {
        calendar_enabled: true, schedule_simulation_mode: "orchestrated", planning_enabled: true,
        planning_outfit_prompt_enabled: false, planning_timezone: "Asia/Shanghai", planning_horizon_days: 90,
        planning_refine_minutes: 15, planning_max_items: 32, planning_annual_calendars: "", planning_prompt: "",
      },
      state: {values: {}}, calendar: {items: []},
    });
    root.addEventListener("click", event => editor.click(event));
    root.addEventListener("change", event => editor.input(event));
    root.addEventListener("input", event => editor.input(event));
    root.addEventListener("submit", event => editor.submit(event));
    changed();
  });

  const planningButton = page.locator('[data-state-edit="planning"]');
  assert.equal(await planningButton.isEnabled(), true, await planningButton.getAttribute("title"));
  await planningButton.press("Enter");
  assert.deepEqual(pageErrors, []);
  assert.equal(await page.locator("[data-weekly-import]").count(), 1, await page.locator("main").innerText());
  const imported = {
    schema: "companion.weekly-schedule.v1",
    term_start: "2026-12-07",
    slots: {"上午班": {start: "08:00", end: "10:00"}},
    entries: [{weekday: 1, title: "上课", slot: "上午班"}],
    overrides: {"2026-12-14": {action: "cancel", reason: "调休"}},
  };
  await page.locator("[data-weekly-import]").setInputFiles({
    name: "旧课表.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(imported)),
  });
  await page.getByText("已导入课表，保存后生效。").first().waitFor();
  await page.locator("#state-weekly-day-2").press("Enter");
  await page.locator('[data-weekly-action="add"]').press("Enter");
  const title = page.getByLabel("安排名称", {exact: true});
  await title.pressSequentially("晚班");
  assert.equal(await title.evaluate(node => document.activeElement === node), true);
  await page.getByLabel("开始时间", {exact: true}).fill("18:00");
  await page.getByLabel("结束时间", {exact: true}).fill("17:00");
  assert.match(await page.locator("[data-weekly-problem]").innerText(), /起止时间无效/);
  await page.getByLabel("结束时间", {exact: true}).fill("20:00");
  await page.getByLabel("重复周期").selectOption("odd");
  await page.getByLabel("起始周").fill("1");
  await page.getByLabel("结束周").fill("9");

  await page.locator("#state-weekly-slots").press("Enter");
  const originalSlot = page.getByLabel("节次名称", {exact: true});
  await originalSlot.fill("上午课");
  await originalSlot.press("Tab");
  assert.equal(await page.locator("[data-weekly-panel=slots]").evaluate(panel => panel.open), true);
  await page.getByRole("button", {name: "添加节次"}).press("Enter");
  await page.getByLabel("节次开始时间").nth(1).fill("14:00");
  await page.getByLabel("节次结束时间").nth(1).fill("15:00");

  await page.locator("#state-weekly-overrides").press("Enter");
  await page.getByLabel("新增调整日期").fill("2026-12-16");
  await page.getByRole("button", {name: "添加当天调整"}).press("Enter");
  const override = page.locator("#state-weekly-override-1-action");
  await override.selectOption("replace");
  await page.getByRole("button", {name: "添加临时安排"}).press("Enter");
  await page.getByLabel("临时安排名称").fill("补课");
  await page.locator("#state-weekly-override-1-0-slot").selectOption("节次 1");
  await override.selectOption("cancel");
  await override.selectOption("replace");
  assert.equal(await page.getByLabel("临时安排名称").inputValue(), "补课");
  await page.locator("#state-weekly-remove-slot-1").press("Enter");
  assert.equal(await page.locator("#state-weekly-override-1-0-start").inputValue(), "14:00");
  assert.equal(await page.locator("#state-weekly-override-1-0-end").inputValue(), "15:00");
  assert.equal(await page.locator("[data-weekly-problem]").isVisible(), false);

  for (const width of [920, 360]) {
    await page.setViewportSize({width, height: 800});
    const layout = await page.locator(".state-weekly-grid").evaluate(grid => ({
      columns: grid.getBoundingClientRect().width,
      last: grid.lastElementChild.getBoundingClientRect().right - grid.getBoundingClientRect().left,
    }));
    assert.ok(layout.last <= layout.columns + 1, "all weekdays should fit in the viewport");
    const panel = page.locator("[data-weekly-panel=overrides]");
    assert.equal(await panel.evaluate(node => node.scrollWidth <= node.clientWidth + 1), true);
    if (process.env.COMPANION_WEEKLY_SCREENSHOTS)
      await panel.screenshot({path: path.join(
        process.env.COMPANION_WEEKLY_SCREENSHOTS, `weekly-schedule-${width}.png`)});
  }
  const download = page.waitForEvent("download");
  await page.locator('[data-weekly-action="export"]').press("Enter");
  assert.equal((await download).suggestedFilename(), "weekly-schedule.json");
  await page.locator('#state-edit-form button[type="submit"]').press("Enter");
  const result = await page.waitForFunction(() => window.savedCommand);
  const command = await result.jsonValue();
  assert.deepEqual(pageErrors, []);
  assert.equal(command.action, "configure_role");
  assert.equal(command.role_edit_token, "role-draft-token");
  assert.deepEqual(Object.keys(command.changes), ["planning_weekly_schedule"]);
  assert.deepEqual(JSON.parse(command.changes.planning_weekly_schedule), {
    ...imported,
    slots: {"上午课": imported.slots["上午班"]},
    entries: [{...imported.entries[0], slot: "上午课"},
      {weekday: 2, title: "晚班", start: "18:00", end: "20:00", parity: "odd", weeks: [1, 9]}],
    overrides: {...imported.overrides, "2026-12-16": {
      action: "replace", entries: [{title: "补课", start: "14:00", end: "15:00"}],
    }},
  });
});
