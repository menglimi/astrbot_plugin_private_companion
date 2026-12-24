"use strict";

const assert = require("node:assert/strict");
const path = require("node:path");
const test = require("node:test");

let chromium;
try { ({chromium} = require("playwright")); } catch {}

test("archive import shows inline errors and stays tied to the previewed role", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const browser = await chromium.launch({headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    } : {}),
  });
  t.after(() => browser.close());
  const page = await browser.newPage({viewport: {width: 920, height: 800}});
  page.setDefaultTimeout(7000);
  await page.setContent('<!doctype html><html data-theme="courtyard" data-theme-ready data-room-ready><body><div class="self-organizer-actions"></div></body></html>');
  const house = path.join(__dirname, "../pages/陪伴小屋");
  await page.addStyleTag({path: path.join(house, "home-bundle.css")});
  await page.addStyleTag({path: path.join(house, "subpages-bundle.css")});
  await page.evaluate(() => {
    window.role = "first";
    window.calls = [];
    window.CompanionProduct = {
      role: () => ({persona_api: `roles/${window.role}/persona`, role_id: window.role}),
      relative: path => path,
      async request(method, endpoint) {
        calls.push([method, endpoint]);
        if (endpoint.endsWith("/profile-import/preview"))
          return {fields: [{field: "name", current: "原姓名", imported: "新姓名", default_selected: true}]};
        throw new Error(endpoint.endsWith("/profile-export") ? "读取档案失败" : "暂时无法保存档案");
      },
    };
  });
  await page.addScriptTag({path: path.join(house, "role-profile-transfer.js")});
  const alert = page.locator("[data-role-profile-transfer-alert]");
  await page.locator("[data-role-profile-export]").press("Enter");
  await alert.waitFor();
  assert.equal(await alert.innerText(), "读取档案失败");

  await page.locator("[data-role-profile-import]").press("Enter");
  const file = page.locator('input[type="file"]');
  const select = contents => file.setInputFiles({
    name: "档案.json", mimeType: "application/json", buffer: Buffer.from(contents),
  });
  await select("{");
  await page.getByText("文件不是有效的 JSON。").waitFor();
  assert.equal(await alert.innerText(), "文件不是有效的 JSON。");
  await select('{"fields":{"name":"新姓名"}}');
  const dialog = page.getByRole("dialog");
  await dialog.waitFor();

  const apply = dialog.locator("[data-transfer-apply]");
  const feedback = dialog.getByRole("alert");
  await dialog.locator("[data-transfer-none]").press("Enter");
  await apply.press("Enter");
  assert.equal(await feedback.innerText(), "请选择要应用的字段。");
  await dialog.locator("[data-transfer-all]").press("Enter");
  await page.evaluate(() => { window.role = "second"; });
  await page.setViewportSize({width: 360, height: 800});
  await apply.press("Enter");
  assert.match(await feedback.innerText(), /角色已切换/);
  assert.equal(await page.evaluate(() => calls.filter(([, endpoint]) => endpoint.endsWith("/apply")).length), 0);

  await page.evaluate(() => { window.role = "first"; });
  await apply.press("Enter");
  await page.getByText("暂时无法保存档案").waitFor();
  assert.ok(await apply.isEnabled());
  assert.equal(await page.evaluate(() => calls.at(-1)[1]), "roles/first/persona/profile-import/apply");
});
