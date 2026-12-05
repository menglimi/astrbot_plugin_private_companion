"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const {cookiePreferences} = require("./fixtures/browser_preferences_server.cjs");

let chromium;
try { ({chromium} = require("playwright")); } catch (_) {}

const source = path.join(__dirname, "..", "pages", "陪伴小屋");
const read = filename => fs.readFileSync(path.join(source, filename), "utf8");
const stage = read("index.html").match(/<section class="stage-region"[\s\S]*?<\/section>/)[0];
const css = ["tokens.css", "styles.css", "shell.css"].map(read).join("\n");
const html = `<!doctype html><html data-theme-ready data-room-ready><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>${css}</style></head><body>
<div id="homeShell" data-away="true"><nav class="rail" aria-label="插件导航">导航</nav><div class="shell-body">${stage}<section class="shell-panel">配置内容</section></div></div>
<script>
(async()=>{
const request=async(method,patch)=>{
  const response=await fetch("/preferences",{method,headers:{"Content-Type":"application/json"},...(method==="POST"?{body:JSON.stringify(patch)}:{})});
  return (await response.json()).preferences;
};
let preferences=await request("GET");
const choices = [
  {target:{bot_id:"bot-a",account_name:"账号甲"},role:{role_id:"shared-role",role_name:"角色甲"}},
  {target:{bot_id:"bot-b",account_name:"账号乙"},role:{role_id:"shared-role",role_name:"角色乙"}}
];
let current = 0;
window.roleGuard = true;
window.homeClicks = 0;
window.CompanionShell = {section:"expression",onChange:handler => {window.shellChanged=handler;}};
window.CompanionProduct = {
  role:() => choices[current].role, roleTarget:() => choices[current].target,
  roleChoices:() => choices,
  roleChoiceKey:choice => JSON.stringify([choice.target.bot_id,choice.role.role_id]),
  roleLabel:role => role.role_name, accountLabel:target => target.account_name,
  browserPreferences:() => preferences,
  browserPreferencesIdentity:() => "card-test",
  browserPreferencesNotice:() => "",
  saveBrowserPreferences:async patch => {preferences={...preferences,...patch};await request("POST",patch);return true;},
  chooseRoleKey:async key => {
    if (!window.roleGuard) return false;
    current=choices.findIndex(choice=>CompanionProduct.roleChoiceKey(choice)===key);
    window.dispatchEvent(new CustomEvent("companion:scope-changed"));
  }
};

${read("role-card.js")}

document.querySelector("#stageScene").addEventListener("click",event=>{
  if(event.target.closest("button, a, select, input, label"))return;
  window.homeClicks++;
});
})();
</script></body></html>`;

test("小屋角色卡片浏览器交互", {skip: chromium ? false : "未安装 playwright"}, async t => {
  const server = http.createServer(async (request, response) => {
    if (request.url === "/preferences") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify(cookiePreferences(request,response,request.method,raw ? JSON.parse(raw) : {})));
      return;
    }
    response.setHeader("Content-Type", "text/html; charset=utf-8");
    response.end(html);
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const browser = await chromium.launch({headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE} : {}),
    args: ["--disable-dev-shm-usage"]});
  t.after(async () => { await browser.close(); await new Promise(resolve => server.close(resolve)); });
  const context = await browser.newContext({viewport: {width: 1000, height: 700}});
  const page = await context.newPage();
  const url = `http://127.0.0.1:${server.address().port}/`;
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(url);
  await page.locator("[data-role-card-name]").getByText("角色甲",{exact:true}).waitFor();

  await t.test("常显角色名，悬停和键盘聚焦显示切换入口，按账号区分同名角色", async () => {
    assert.equal(await page.locator("[data-role-card-name]").textContent(), "角色甲");
    assert.equal(await page.locator("[data-role-card-name]").isVisible(), true);
    const toggle = page.locator("[data-role-card-switch]");
    assert.equal(await toggle.evaluate(node => getComputedStyle(node).opacity), "0");
    await toggle.focus();
    await page.waitForFunction(() => getComputedStyle(document.querySelector("[data-role-card-switch]")).opacity === "1");
    await toggle.press("Enter");
    assert.equal(await page.locator("#roleCardMenu").isVisible(), true);
    assert.deepEqual(await page.locator("[data-role-card-choice] option").allTextContents(), ["账号甲 · 角色甲", "账号乙 · 角色乙"]);
    await page.locator("[data-role-card-choice]").selectOption(JSON.stringify(["bot-b", "shared-role"]));
    assert.equal(await page.locator("[data-role-card-name]").textContent(), "角色乙");
    assert.equal(await page.locator("#roleCardMenu").isVisible(), false);
    assert.equal(await page.evaluate(() => window.homeClicks), 0);
  });

  await t.test("取消切换保留当前角色，外部切换同步卡片，Escape仅关闭菜单", async () => {
    await page.locator("[data-role-card-switch]").click();
    await page.evaluate(() => { window.roleGuard = false; });
    await page.locator("[data-role-card-choice]").selectOption(JSON.stringify(["bot-a", "shared-role"]));
    assert.equal(await page.locator("[data-role-card-name]").textContent(), "角色乙");
    assert.equal(await page.locator("[data-role-card-choice]").inputValue(), JSON.stringify(["bot-b", "shared-role"]));
    await page.locator("[data-role-card-choice]").press("Escape");
    assert.equal(await page.locator("#roleCardMenu").isVisible(), false);
    await page.evaluate(async () => {
      window.roleGuard = true;
      await CompanionProduct.chooseRoleKey(JSON.stringify(["bot-a", "shared-role"]));
    });
    assert.equal(await page.locator("[data-role-card-name]").textContent(), "角色甲");
    assert.equal(await page.evaluate(() => window.homeClicks), 0);
  });

  await t.test("从切换按钮拖开不会移动卡片或触发返回", async () => {
    const before = await page.locator("#stageScene").boundingBox();
    const button = await page.locator("[data-role-card-switch]").boundingBox();
    await page.mouse.move(button.x + button.width / 2, button.y + button.height / 2);
    await page.mouse.down();
    await page.mouse.move(before.x + 50, before.y + 70, {steps: 4});
    await page.mouse.up();
    const after = await page.locator("#stageScene").boundingBox();
    assert.deepEqual(after, before);
    assert.equal(await page.evaluate(() => window.homeClicks), 0);
    assert.equal(await page.locator("#roleCardMenu").isVisible(), false);
  });

  await t.test("鼠标切换和恢复位置后移开即隐藏入口，键盘关闭保留可见焦点", async () => {
    const toggle = page.locator("[data-role-card-switch]");
    const hiddenToggle = async () => {
      await page.mouse.move(400, 50);
      await page.waitForFunction(() => getComputedStyle(document.querySelector("[data-role-card-switch]")).opacity === "0");
    };
    await page.locator("#stageScene").hover();
    await toggle.click();
    await page.locator("[data-role-card-choice]").selectOption(JSON.stringify(["bot-b", "shared-role"]));
    assert.equal(await page.locator("#roleCardMenu").isVisible(), false);
    await hiddenToggle();
    await page.locator("#stageScene").hover();
    await toggle.click();
    await page.locator("[data-role-card-reset]").click();
    await hiddenToggle();
    await page.locator("#stageScene").hover();
    await toggle.click();
    await toggle.click();
    await hiddenToggle();
    await toggle.focus();
    await toggle.press("Enter");
    await page.locator("[data-role-card-choice]").press("Escape");
    assert.equal(await toggle.evaluate(node => document.activeElement === node), true);
    await page.waitForFunction(() => getComputedStyle(document.querySelector("[data-role-card-switch]")).opacity === "1");
    assert.equal(await page.evaluate(() => window.homeClicks), 0);
  });

  await t.test("点击页面空白或嵌入工作区关闭菜单，不被冒泡拦截影响", async () => {
    const toggle = page.locator("[data-role-card-switch]");
    await page.evaluate(() => {
      const panel = document.querySelector(".shell-panel");
      panel.addEventListener("pointerdown", event => event.stopPropagation());
      const frame = document.createElement("iframe");
      frame.id = "outsideWorkspace";
      frame.setAttribute("sandbox", "allow-scripts");
      frame.srcdoc = '<body style="margin:0;min-height:120px">工作区空白</body>';
      frame.style.cssText = "position:fixed;left:300px;top:100px;width:240px;height:140px";
      panel.append(frame);
    });
    await page.locator("#stageScene").hover();
    await toggle.click();
    await page.mouse.click(400, 50);
    assert.equal(await page.locator("#roleCardMenu").isVisible(), false);
    for (let attempt = 0; attempt < 2; attempt++) {
      await page.locator("#stageScene").hover();
      await toggle.click();
      await page.frameLocator("#outsideWorkspace").locator("body").click();
      await page.locator("#roleCardMenu").waitFor({state:"hidden"});
    }
    assert.equal(await page.evaluate(() => window.homeClicks), 0);
    await page.locator("#outsideWorkspace").evaluate(node => node.remove());
  });

  await t.test("普通点击返回，拖动不误返回且保留位置", async () => {
    let box = await page.locator("#stageScene").boundingBox();
    await page.mouse.click(box.x + 50, box.y + 70);
    assert.equal(await page.evaluate(() => window.homeClicks), 1);
    await page.mouse.move(box.x + 50, box.y + 70);
    await page.mouse.down();
    await page.mouse.move(box.x - 150, box.y - 130, {steps: 5});
    await page.mouse.up();
    assert.equal(await page.evaluate(() => window.homeClicks), 1);
    box = await page.locator("#stageScene").boundingBox();
    const stored = await page.evaluate(() => CompanionProduct.browserPreferences().room_card_position);
    await page.waitForFunction(async expected => {
      const {preferences}=await (await fetch("/preferences")).json();
      return JSON.stringify(preferences.room_card_position)===JSON.stringify(expected);
    },stored);
    const bounds = await page.locator(".shell-body").boundingBox();
    assert.ok(Math.abs(stored.right - (bounds.x + bounds.width - box.x - box.width)) < 1);
    assert.ok(Math.abs(stored.bottom - (bounds.y + bounds.height - box.y - box.height)) < 1);
    await page.reload();
    await page.waitForFunction(()=>window.CompanionProduct?.browserPreferences().room_card_position);
    const restored = await page.locator("#stageScene").boundingBox();
    assert.ok(Math.abs(restored.x - box.x) < 1);
    assert.ok(Math.abs(restored.y - box.y) < 1);
    await page.mouse.click(restored.x + 50, restored.y + 70);
    assert.equal(await page.evaluate(() => window.homeClicks), 1);
  });

  await t.test("缩放保持主区右下角距离，窄屏限位后放大和刷新恢复锚点", async () => {
    const saved = await page.evaluate(() => CompanionProduct.browserPreferences().room_card_position);
    const expectAnchor = async () => page.waitForFunction(expected => {
      const card = document.querySelector("#stageScene").getBoundingClientRect();
      const main = document.querySelector(".shell-body").getBoundingClientRect();
      return Math.abs(Math.min(innerWidth, main.right) - card.right - expected.right) < 1
        && Math.abs(Math.min(innerHeight, main.bottom) - card.bottom - expected.bottom) < 1;
    }, saved);
    await page.setViewportSize({width:1200, height:900});
    await expectAnchor();
    await page.setViewportSize({width:600, height:600});
    await expectAnchor();
    await page.setViewportSize({width:180, height:180});
    await page.waitForFunction(() => {
      const card = document.querySelector("#stageScene").getBoundingClientRect();
      const rail = document.querySelector(".rail").getBoundingClientRect();
      return card.left >= 8 && card.right <= innerWidth - 8
        && card.top >= rail.bottom + 8 && card.bottom <= innerHeight - 8;
    });
    assert.deepEqual(await page.evaluate(() => CompanionProduct.browserPreferences().room_card_position), saved);
    await page.setViewportSize({width:1100, height:800});
    await expectAnchor();
    await page.reload();
    await page.waitForFunction(() => window.CompanionRoleCard);
    await expectAnchor();
    await page.setViewportSize({width:1000, height:700});
    await expectAnchor();
  });

  await t.test("拖动限位，缩小视口后仍可见，支持恢复默认位置", async () => {
    let box = await page.locator("#stageScene").boundingBox();
    const mainLeft = await page.locator(".shell-body").evaluate(node => node.getBoundingClientRect().left);
    await page.mouse.move(box.x + 50, box.y + 70);
    await page.mouse.down();
    await page.mouse.move(mainLeft + 50, 0, {steps: 5});
    await page.mouse.up();
    await page.waitForFunction(() => !document.querySelector(".stage-region").hasAttribute("data-role-card-settling"));
    box = await page.locator("#stageScene").boundingBox();
    assert.equal(box.x, mainLeft + 8);
    assert.equal(box.y, 8);
    await page.evaluate(() => { document.querySelector("#homeShell").dataset.rail = "expanded"; });
    await page.waitForFunction(() => document.querySelector("#stageScene").getBoundingClientRect().left >= document.querySelector(".rail").getBoundingClientRect().right + 8);
    box = await page.locator("#stageScene").boundingBox();
    assert.ok(box.x > mainLeft + 8);
    await page.evaluate(() => { delete document.querySelector("#homeShell").dataset.rail; });
    await page.waitForFunction(left => document.querySelector("#stageScene").getBoundingClientRect().left === left + 8, mainLeft);
    box = await page.locator("#stageScene").boundingBox();
    await page.mouse.move(box.x + 50, box.y + 70);
    await page.mouse.down();
    await page.mouse.move(850, 695, {steps: 5});
    await page.mouse.up();
    await page.setViewportSize({width: 400, height: 500});
    await page.waitForFunction(() => {
      const card = document.querySelector("#stageScene").getBoundingClientRect();
      return card.left >= 0 && card.right <= innerWidth && card.top >= 0 && card.bottom <= innerHeight;
    });
    box = await page.locator("#stageScene").boundingBox();
    assert.ok(box.x >= 0 && box.x + box.width <= 400);
    assert.ok(box.y >= 0 && box.y + box.height <= 500);
    await page.locator("#stageScene").hover();
    await page.locator("[data-role-card-switch]").click();
    await page.locator("[data-role-card-reset]").click();
    assert.equal(await page.evaluate(() => CompanionProduct.browserPreferences().room_card_position), null);
    assert.equal(await page.evaluate(() => document.querySelector(".stage-region").style.getPropertyValue("--role-card-left")), "");
    await page.setViewportSize({width: 160, height: 150});
    await page.waitForFunction(() => {
      const card = document.querySelector("#stageScene").getBoundingClientRect();
      const navigation = document.querySelector(".rail").getBoundingClientRect();
      return card.left >= 8 && card.right <= innerWidth - 8
        && card.top >= navigation.bottom + 8 && card.bottom <= innerHeight - 8;
    });
    box = await page.locator("#stageScene").boundingBox();
    assert.ok(box.width < 176 && box.height < 104);
  });

  await t.test("左半区保存左下角距离，缩放和侧栏变化保持锚点，跨中线改用右下角", async () => {
    await page.setViewportSize({width:1000, height:700});
    await page.reload();
    await page.waitForFunction(() => window.CompanionRoleCard);
    const moveCard = async side => {
      const box = await page.locator("#stageScene").boundingBox();
      const main = await page.locator(".shell-body").boundingBox();
      const left = side === "left" ? main.x + 70 : main.x + main.width - box.width - 70;
      const top = main.y + main.height - box.height - 90;
      await page.mouse.move(box.x + 50, box.y + 70);
      await page.mouse.down();
      await page.mouse.move(left + 50, top + 70, {steps:5});
      await page.mouse.up();
      await page.waitForFunction(() => !document.querySelector(".stage-region").hasAttribute("data-role-card-settling"));
    };
    await moveCard("left");
    const saved = await page.evaluate(() => CompanionProduct.browserPreferences().room_card_position);
    assert.deepEqual(saved, {left:70, bottom:90});
    const expectLeft = () => page.waitForFunction(expected => {
      const card = document.querySelector("#stageScene").getBoundingClientRect();
      const main = document.querySelector(".shell-body").getBoundingClientRect();
      return Math.abs(card.left - main.left - expected.left) < 1
        && Math.abs(Math.min(innerHeight, main.bottom) - card.bottom - expected.bottom) < 1;
    }, saved);
    await page.setViewportSize({width:1250, height:850});
    await expectLeft();
    await page.evaluate(() => { document.querySelector("#homeShell").dataset.rail = "expanded"; });
    await expectLeft();
    await page.setViewportSize({width:600, height:600});
    await expectLeft();
    assert.deepEqual(await page.evaluate(() => CompanionProduct.browserPreferences().room_card_position), saved);
    await page.reload();
    await page.waitForFunction(() => window.CompanionRoleCard);
    await page.locator("[data-role-card-pill]").click();
    await page.waitForFunction(() => !document.querySelector(".stage-region").hasAttribute("data-role-card-settling"));
    await expectLeft();
    await page.evaluate(() => { try { sessionStorage.removeItem("companion-mobile-pip-state.v1"); } catch (_) {} });
    await page.setViewportSize({width:1000, height:700});
    await expectLeft();
    await moveCard("right");
    assert.deepEqual(await page.evaluate(() => CompanionProduct.browserPreferences().room_card_position), {right:70, bottom:90});
  });

  await t.test("旧坐标不恢复也不转换，重新拖动才保存底部锚点距离", async () => {
    await page.setViewportSize({width: 1000, height: 700});
    for (const position of [{left: 0, top: 0}, {left: 1800, top: 1200}]) {
      await page.evaluate(async position => {
        await CompanionProduct.saveBrowserPreferences({room_card_position:position});
      }, position);
      await page.reload();
      await page.waitForFunction(() => {
        const card = document.querySelector("#stageScene").getBoundingClientRect();
        const main = document.querySelector(".shell-body").getBoundingClientRect();
        return window.CompanionRoleCard && card.left >= main.left + 8 && card.right <= innerWidth - 8
          && card.top >= 8 && card.bottom <= innerHeight - 8;
      });
      const card = await page.locator("#stageScene").boundingBox();
      assert.deepEqual(await page.evaluate(async () => (await (await fetch("/preferences")).json()).preferences.room_card_position), position);
      await page.mouse.move(card.x + 50, card.y + 70);
      await page.mouse.down();
      await page.mouse.move(card.x + 80, card.y + 40, {steps: 3});
      await page.mouse.up();
      await page.waitForFunction(async () => {
        const {preferences} = await (await fetch("/preferences")).json();
        return "bottom" in preferences.room_card_position && !("top" in preferences.room_card_position);
      });
      assert.equal(await page.evaluate(() => window.homeClicks), 0);
    }
  });

  const settled = async target => {
    await target.waitForFunction(() => !document.querySelector(".stage-region").hasAttribute("data-role-card-settling"));
  };
  const dragToRight = async (target, overflow) => {
    const box = await target.locator("#stageScene").boundingBox();
    const right = await target.locator(".shell-body").evaluate(node => Math.min(innerWidth, node.getBoundingClientRect().right));
    await target.mouse.move(box.x + 20, box.y + 70);
    await target.mouse.down();
    await target.mouse.move(right - box.width + overflow + 20, box.y + 70, {steps: 5});
  };
  const dragToLeft = async (target, overflow) => {
    const box = await target.locator("#stageScene").boundingBox();
    const left = await target.locator(".shell-body").evaluate(node => Math.max(0, node.getBoundingClientRect().left));
    await target.mouse.move(box.x + box.width - 20, box.y + 70);
    await target.mouse.down();
    await target.mouse.move(left + box.width - overflow - 20, box.y + 70, {steps:5});
  };

  await t.test("右侧越过一半收起，未过一半回到主区，隐藏卡片不遮挡内容", async () => {
    await page.reload();
    await page.waitForFunction(() => window.CompanionRoleCard);
    const clicks = await page.evaluate(() => window.homeClicks);
    const width = (await page.locator("#stageScene").boundingBox()).width;
    await dragToRight(page, width / 2 - 10);
    await page.mouse.up();
    await settled(page);
    assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-docked"), "false");
    let card = await page.locator("#stageScene").boundingBox();
    assert.ok(card.x + card.width <= 992);
    await dragToRight(page, width / 2);
    await page.mouse.up();
    await settled(page);
    assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-docked"), "true");
    assert.equal(await page.locator("[data-role-card-handle]").isVisible(), true);
    const handleBox = await page.locator("[data-role-card-handle]").boundingBox();
    const arrowBox = await page.locator("[data-role-card-handle] svg").boundingBox();
    assert.ok(Math.abs(arrowBox.y + arrowBox.height / 2 - handleBox.y - handleBox.height / 2) < 1);
    assert.ok(Math.abs(arrowBox.x + arrowBox.width / 2 - handleBox.x - handleBox.width / 2) < 1);
    assert.equal(await page.locator("#stageScene").evaluate(node => node.inert), true);
    assert.equal(await page.evaluate(() => window.homeClicks), clicks);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.equal(await page.evaluate(() => {
      const card = document.querySelector("#stageScene").getBoundingClientRect();
      const node = document.elementFromPoint(innerWidth - card.width / 2, card.top + card.height / 2);
      return !node.closest(".stage-region");
    }), true);
    const stored = await page.evaluate(() => CompanionProduct.browserPreferences().room_card_position);
    assert.ok(stored.right >= 8);
    await page.locator("[data-role-card-handle]").click();
    await settled(page);
    assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-docked"), "false");
    assert.equal(await page.locator("[data-role-card-handle]").isVisible(), false);
    assert.equal(await page.evaluate(() => window.homeClicks), clicks);
    card = await page.locator("#stageScene").boundingBox();
    await page.mouse.click(card.x + 50, card.y + 70);
    assert.equal(await page.evaluate(() => window.homeClicks), clicks + 1);
    await dragToRight(page, width / 2 + 10);
    await page.mouse.up();
    await settled(page);
    await page.locator("[data-role-card-handle]").focus();
    await page.locator("[data-role-card-handle]").press("Enter");
    await settled(page);
    assert.equal(await page.locator("[data-role-card-handle]").isVisible(), false);
    assert.equal(await page.evaluate(() => window.homeClicks), clicks + 1);
    await dragToRight(page, width / 2 + 10);
    await page.mouse.up();
    await settled(page);
    await page.evaluate(() => {
      CompanionShell.section = "";
      document.querySelector("#homeShell").dataset.away = "false";
      window.shellChanged();
    });
    await page.waitForFunction(() => !document.querySelector("#stageScene").inert);
    assert.equal(await page.locator("[data-role-card-handle]").isVisible(), false);
    await page.evaluate(() => {
      CompanionShell.section = "expression";
      document.querySelector("#homeShell").dataset.away = "true";
      window.shellChanged();
    });
    await page.waitForFunction(() => document.querySelector("#stageScene").getBoundingClientRect().right <= innerWidth);
  });

  await t.test("把手向左拖动恢复且不误返回，收起时缩放仍可操作，刷新恢复展开位置", async () => {
    const width = (await page.locator("#stageScene").boundingBox()).width;
    await dragToRight(page, width / 2 + 10);
    await page.mouse.up();
    await settled(page);
    await page.setViewportSize({width: 400, height: 500});
    await page.waitForFunction(() => {
      const rect = document.querySelector("[data-role-card-handle]").getBoundingClientRect();
      return rect.right <= innerWidth && rect.bottom <= innerHeight;
    });
    const handle = await page.locator("[data-role-card-handle]").boundingBox();
    assert.ok(handle.x >= 0 && handle.x + handle.width <= 400);
    assert.ok(handle.y >= 0 && handle.y + handle.height <= 500);
    const clicks = await page.evaluate(() => window.homeClicks);
    await page.mouse.move(handle.x + handle.width / 2, handle.y + handle.height / 2);
    await page.mouse.down();
    await page.mouse.move(handle.x + handle.width / 2 - 12, handle.y + handle.height / 2, {steps: 3});
    await page.mouse.up();
    await settled(page);
    assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-docked"), "false");
    assert.equal(await page.evaluate(() => window.homeClicks), clicks);
    await dragToRight(page, (await page.locator("#stageScene").boundingBox()).width / 2 + 10);
    await page.mouse.up();
    await settled(page);
    await page.reload();
    await page.waitForFunction(() => window.CompanionRoleCard);
    assert.equal(await page.locator("[data-role-card-handle]").isVisible(), false);
    assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-collapsed"), "true");
    assert.equal(await page.locator("[data-role-card-pill]").isVisible(), true);
    await page.locator("[data-role-card-pill]").click();
    await settled(page);
    const card = await page.locator("#stageScene").boundingBox();
    assert.ok(card.x >= 8 && card.x + card.width <= 392);
    await page.setViewportSize({width: 1000, height: 700});
  });

  await t.test("拖动中取消或失去捕获不会误收起", async () => {
    await page.setViewportSize({width: 1000, height: 700});
    await page.reload();
    await page.waitForFunction(() => window.CompanionRoleCard);
    for (const mode of ["pointercancel", "lostpointercapture"]) {
      const before = await page.locator("#stageScene").boundingBox();
      await page.locator("#stageScene").evaluate(node => {
        node.addEventListener("pointerdown", event => { window.activeDragPointer = event.pointerId; }, {once:true});
      });
      await dragToRight(page, before.width / 2 + 10);
      await page.locator("#stageScene").evaluate((node, mode) => {
        if (mode === "pointercancel") node.dispatchEvent(new PointerEvent(mode, {pointerId:window.activeDragPointer}));
        else node.releasePointerCapture(window.activeDragPointer);
      }, mode);
      await page.mouse.up();
      await settled(page);
      assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-docked"), "false");
      const after = await page.locator("#stageScene").boundingBox();
      assert.ok(Math.abs(after.x - before.x) < 1);
      assert.ok(Math.abs(after.y - before.y) < 1);
    }
  });

  await t.test("左侧半幅收起为朝右把手，避开侧栏，点击或向右拖出恢复", async () => {
    await page.setViewportSize({width:1000, height:700});
    await page.reload();
    await page.waitForFunction(() => window.CompanionRoleCard);
    const clicks = await page.evaluate(() => window.homeClicks);
    const width = (await page.locator("#stageScene").boundingBox()).width;
    await dragToLeft(page, width / 2 - 10);
    await page.mouse.up();
    await settled(page);
    assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-docked"), "false");
    await dragToLeft(page, width / 2);
    await page.mouse.up();
    await settled(page);
    assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-docked"), "true");
    assert.equal(await page.locator(".stage-region").getAttribute("data-role-card-dock-side"), "left");
    assert.equal(await page.locator("[data-role-card-handle]").getAttribute("title"), "点击展开，或向右拖出小屋卡片");
    assert.equal(await page.locator("[data-role-card-handle] svg").evaluate(node => getComputedStyle(node).transform), "matrix(-1, 0, 0, -1, 0, 0)");
    const mainLeft = await page.locator(".shell-body").evaluate(node => node.getBoundingClientRect().left);
    const handle = await page.locator("[data-role-card-handle]").boundingBox();
    assert.equal(handle.x, mainLeft);
    assert.equal(await page.evaluate(() => {
      const main = document.querySelector(".shell-body").getBoundingClientRect();
      const handle = document.querySelector("[data-role-card-handle]").getBoundingClientRect();
      return !document.elementFromPoint(main.left - 1, handle.top + handle.height / 2).closest(".stage-region");
    }), true);
    await page.locator("[data-role-card-handle]").click();
    await settled(page);
    assert.equal(await page.locator("[data-role-card-handle]").isVisible(), false);
    assert.equal(await page.evaluate(() => window.homeClicks), clicks);
    await dragToLeft(page, width / 2 + 10);
    await page.mouse.up();
    await settled(page);
    await page.evaluate(() => { document.querySelector("#homeShell").dataset.rail = "expanded"; });
    await page.waitForFunction(() => document.querySelector("[data-role-card-handle]").getBoundingClientRect().left >= document.querySelector(".rail").getBoundingClientRect().right);
    await page.setViewportSize({width:400, height:500});
    await page.waitForFunction(() => {
      const handle = document.querySelector("[data-role-card-handle]").getBoundingClientRect();
      return handle.left === 0 && handle.top >= document.querySelector(".rail").getBoundingClientRect().bottom && handle.bottom <= innerHeight;
    });
    const movedHandle = await page.locator("[data-role-card-handle]").boundingBox();
    await page.mouse.move(movedHandle.x + movedHandle.width / 2, movedHandle.y + movedHandle.height / 2);
    await page.mouse.down();
    await page.mouse.move(movedHandle.x + movedHandle.width / 2 + 12, movedHandle.y + movedHandle.height / 2, {steps:3});
    await page.mouse.up();
    await settled(page);
    assert.equal(await page.locator("[data-role-card-handle]").isVisible(), false);
    assert.equal(await page.evaluate(() => window.homeClicks), clicks);
    await page.setViewportSize({width:1000, height:700});
  });

  await t.test("触摸设备默认迷你胶囊不挡内容，点击展开 160×104 与 44×44 收起/切换键，拖动停靠正常", async () => {
    const mobile = await browser.newContext({viewport: {width: 390, height: 700}, isMobile: true, hasTouch: true});
    const phone = await mobile.newPage();
    await phone.goto(url);
    await phone.locator("[data-role-card-pill]").waitFor({state: "visible"});
    await phone.waitForFunction(() => document.querySelector("[data-role-card-pill-initial]")?.textContent === "角");
    assert.equal(await phone.locator(".stage-region").getAttribute("data-role-card-collapsed"), "true");
    assert.equal(await phone.locator("#homeShell").getAttribute("data-pip-collapsed"), "true");
    assert.equal(await phone.locator("[data-role-card-pill]").isVisible(), true);
    assert.equal(await phone.locator("[data-role-card-pill-initial]").textContent(), "角");
    const pillBox = await phone.locator("[data-role-card-pill]").boundingBox();
    assert.ok(pillBox.height >= 44, `迷你胶囊高度应 >= 44px，实际 ${pillBox.height}`);
    assert.equal(await phone.evaluate(() => getComputedStyle(document.querySelector("#homeShell")).getPropertyValue("--shell-pip-h").trim()), "0px");
    assert.equal(await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);

    await phone.locator("[data-role-card-pill]").tap();
    await settled(phone);
    await phone.locator("[data-role-card-name]").getByText("角色甲",{exact:true}).waitFor();
    assert.equal(await phone.locator(".stage-region").getAttribute("data-role-card-collapsed"), "false");
    assert.equal(await phone.locator("#homeShell").getAttribute("data-pip-collapsed"), "false");
    assert.equal(await phone.locator("#stageScene").isVisible(), true);
    const collapseBox = await phone.locator("[data-role-card-collapse]").boundingBox();
    const switchBox = await phone.locator("[data-role-card-switch]").boundingBox();
    assert.ok(collapseBox.width >= 44 && collapseBox.height >= 44, "收起按钮热区应 >= 44×44px");
    assert.ok(switchBox.width >= 44 && switchBox.height >= 44, "切换按钮热区应 >= 44×44px");
    let box = await phone.locator("#stageScene").boundingBox();
    assert.ok(Math.abs(box.width - 160) <= 1 && Math.abs(box.height - 104) <= 1, `手机展开预览应为 160×104，实际 ${box.width}×${box.height}`);

    await phone.mouse.move(box.x + 50, box.y + 70);
    await phone.mouse.down();
    await phone.mouse.move(0, 0, {steps: 5});
    await phone.mouse.up();
    await settled(phone);
    box = await phone.locator("#stageScene").boundingBox();
    const navigationBottom = await phone.locator(".rail").evaluate(node => node.getBoundingClientRect().bottom);
    assert.ok(box.y >= navigationBottom + 8);
    assert.equal(box.x, 8);
    assert.equal(await phone.locator("[data-role-card-switch]").evaluate(node => getComputedStyle(node).opacity), "1");
    await phone.locator("[data-role-card-switch]").tap();
    assert.equal(await phone.locator("#roleCardMenu").isVisible(), true);
    await phone.locator("[data-role-card-choice]").selectOption(JSON.stringify(["bot-b", "shared-role"]));
    assert.equal(await phone.locator("[data-role-card-name]").textContent(), "角色乙");
    assert.equal(await phone.evaluate(() => window.homeClicks), 0);
    const client = await mobile.newCDPSession(phone);
    const touch = async (type, x, y) => client.send("Input.dispatchTouchEvent", {
      type, touchPoints: type === "touchEnd" ? [] : [{x, y, id:1}],
    });
    box = await phone.locator("#stageScene").boundingBox();
    await touch("touchStart", box.x + 20, box.y + 70);
    await touch("touchMove", 390 - box.width / 2 + 30, box.y + 70);
    await touch("touchEnd");
    await settled(phone);
    assert.equal(await phone.locator(".stage-region").getAttribute("data-role-card-docked"), "true");
    const handle = await phone.locator("[data-role-card-handle]").boundingBox();
    await touch("touchStart", handle.x + handle.width / 2, handle.y + handle.height / 2);
    await touch("touchMove", handle.x + handle.width / 2 - 30, handle.y + handle.height / 2);
    await touch("touchEnd");
    await settled(phone);
    assert.equal(await phone.locator(".stage-region").getAttribute("data-role-card-docked"), "false");
    assert.equal(await phone.evaluate(() => window.homeClicks), 0);
    box = await phone.locator("#stageScene").boundingBox();
    await touch("touchStart", box.x + box.width - 20, box.y + 70);
    await touch("touchMove", box.width / 2 - 30, box.y + 70);
    await touch("touchEnd");
    await settled(phone);
    assert.equal(await phone.locator(".stage-region").getAttribute("data-role-card-dock-side"), "left");
    assert.equal(await phone.locator(".stage-region").getAttribute("data-role-card-docked"), "true");
    await phone.locator("[data-role-card-handle]").tap();
    await phone.locator("[data-role-card-handle]").waitFor({state:"hidden",timeout:5000});
    await settled(phone);
    assert.equal(await phone.locator("[data-role-card-handle]").isVisible(), false);

    await phone.locator("[data-role-card-collapse]").tap();
    assert.equal(await phone.locator(".stage-region").getAttribute("data-role-card-collapsed"), "true");
    assert.equal(await phone.locator("[data-role-card-pill]").isVisible(), true);
    assert.equal(await phone.locator("[data-role-card-pill-initial]").textContent(), "角");
    assert.equal(await phone.evaluate(() => window.homeClicks), 0);
    await mobile.close();
  });

  assert.deepEqual(errors, []);
});

test("收起态角色真实头像、防竞态切换、沙箱偏好持久与 44px 桌面浮标零遮挡", {skip: chromium ? false : "未安装 playwright"}, async t => {
  const PNG_A = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAEklEQVR42mP8z8BQz0AEYBxVSF+FABJADveWkH6oAAAAAElFTkSuQmCC";
  const PNG_B = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAEklEQVR42mNk+M9QzwAEjDAGNzYAAIoaB/5t8d8AAAAASUVORK5CYII=";
  const PNG_C = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAEklEQVR42mNgYGBg+M8ABYwMDBAAAD+QAf9K1bUAAAAASUVORK5CYII=";
  const layaCss = ["tokens.css", "styles.css", "shell.css", "laya-control-center.css"].map(read).join("\n");
  const avatarPageHtml = `<!doctype html><html data-theme="courtyard" data-density="standard" data-theme-ready data-room-ready>
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>${layaCss}</style></head>
<body>
<div id="homeShell" data-away="true">
  <nav class="rail" aria-label="插件导航">导航</nav>
  <div class="shell-body">
    ${stage}
    <section class="shell-panel" id="shellPanel">
      <div class="shell-panel-body">
        <div class="laya-hub">
          <div class="laya-hub-group">
            <div class="laya-hub-rows">
              ${Array.from({length: 14}, (_, i) => `
              <article class="laya-hub-row">
                <div class="laya-hub-row-copy">
                  <div class="laya-hub-row-title"><strong>测试决策项 ${i + 1}</strong></div>
                  <p>验证右侧分段按钮与右下角 44px 角色头像浮标严格零遮挡。</p>
                </div>
                <div class="laya-hub-row-control">
                  <div class="laya-hub-seg">
                    <button type="button" class="laya-hub-seg-btn is-active">开启</button>
                    <button type="button" class="laya-hub-seg-btn" data-close-btn="${i}">关闭</button>
                  </div>
                </div>
              </article>`).join("")}
            </div>
          </div>
          <footer class="laya-hub-dirty-bar" data-laya-hub-dirty-bar>
            <span>已调整 <strong>1</strong> 项模块策略</span>
            <div class="laya-hub-dirty-actions">
              <button type="button" class="button small" data-laya-hub-discard>撤销更改</button>
              <button type="button" class="button small primary" data-laya-hub-save>保存全部改动</button>
            </div>
          </footer>
        </div>
      </div>
    </section>
  </div>
</div>
<script>
(async()=>{
  if (location.search.includes("block-storage=1")) {
    const blocked = () => { throw new DOMException("Storage blocked in sandbox", "SecurityError"); };
    Object.defineProperty(window, "localStorage", {configurable: true, get: blocked});
  }
  const prefRequest = async (method, patch) => {
    const res = await fetch("/preferences", {
      method,
      headers: {"Content-Type": "application/json"},
      ...(method === "POST" ? {body: JSON.stringify(patch)} : {}),
    });
    return (await res.json()).preferences;
  };
  let preferences = await prefRequest("GET");
  const PREFIX = "/astrbot_plugin_private_companion/";
  const choices = [
    {
      target: {bot_id: "bot-a", account_name: "账号甲", scope_kind: "private"},
      role: {role_id: "role-a", role_name: "Kiana", config_api: PREFIX + "targets/t-a/roles/role-a/config"},
    },
    {
      target: {bot_id: "bot-b", account_name: "账号乙", scope_kind: "private"},
      role: {role_id: "role-b", role_name: "Mei", config_api: PREFIX + "targets/t-b/roles/role-b/config"},
    },
    {
      target: {bot_id: "bot-c", account_name: "账号丙", scope_kind: "private"},
      role: {role_id: "role-no-avatar", role_name: "Bronya", config_api: PREFIX + "targets/t-c/roles/role-no-avatar/config"},
    },
    {
      target: {bot_id: "bot-g", account_name: "群聊账号", scope_kind: "group"},
      role: {
        role_id: "role-group-only",
        role_name: "GroupOnly",
        config_api: PREFIX + "targets/t-g/roles/role-group-only/config",
        role_config_api: PREFIX + "targets/t-g/roles/role-group-only/config",
      },
    },
  ];
  let current = 0;
  window.avatarRequests = [];
  window.avatarPayloads = {
    "targets/t-a/roles/role-a/config": {sections: {role_profile: {settings: {name: "琪亚娜", avatar_data_url: "${PNG_A}"}}}},
    "targets/t-b/roles/role-b/config": {sections: {role_profile: {settings: {name: "芽衣", avatar_data_url: "${PNG_B}"}}}},
    "targets/t-c/roles/role-no-avatar/config": {sections: {role_profile: {settings: {name: "布洛妮娅", avatar_data_url: ""}}}},
  };
  window.deferredResolvers = {};
  window.deferRoutes = new Set();
  window.CompanionShell = {section: "decision", onChange: () => {}};
  window.CompanionProduct = {
    identity: () => ({installation_id: "inst-avatar-test"}),
    role: () => choices[current].role,
    roleTarget: () => choices[current].target,
    roleChoices: () => choices,
    roleChoiceKey: c => JSON.stringify([c.target.bot_id, c.role.role_id]),
    roleLabel: r => r.role_name,
    accountLabel: t => t.account_name,
    relative: p => p.startsWith(PREFIX) ? p.slice(PREFIX.length) : p.replace(/^\\/+/, ""),
    request: async (method, route, query) => {
      window.avatarRequests.push({method, route, query});
      if (window.deferRoutes.has(route)) {
        return new Promise(resolve => { window.deferredResolvers[route] = resolve; });
      }
      return structuredClone(window.avatarPayloads[route] || {sections: {role_profile: {settings: {}}}});
    },
    browserPreferences: () => preferences,
    browserPreferencesIdentity: () => "avatar-test-id",
    browserPreferencesNotice: () => "",
    saveBrowserPreferences: async patch => {
      preferences = {...preferences, ...patch};
      await prefRequest("POST", patch);
      return true;
    },
    chooseRoleKey: async key => {
      current = choices.findIndex(c => CompanionProduct.roleChoiceKey(c) === key);
      window.dispatchEvent(new CustomEvent("companion:scope-changed"));
    },
  };
  window.setRoleIndex = idx => {
    current = idx;
    window.dispatchEvent(new CustomEvent("companion:scope-changed"));
  };
  ${read("role-card.js")}
})();
</script></body></html>`;

  const server = http.createServer(async (request, response) => {
    const pathname = new URL(request.url, "http://127.0.0.1").pathname;
    if (pathname === "/preferences") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      response.setHeader("Content-Type", "application/json");
      response.end(JSON.stringify(cookiePreferences(request, response, request.method, raw ? JSON.parse(raw) : {})));
      return;
    }
    response.setHeader("Content-Type", "text/html; charset=utf-8");
    response.end(avatarPageHtml);
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE} : {}),
    args: ["--disable-dev-shm-usage"],
  });
  t.after(async () => {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  });

  const baseUrl = `http://127.0.0.1:${server.address().port}/`;
  const context = await browser.newContext({viewport: {width: 1280, height: 800}});
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", err => errors.push(err.message));

  await page.goto(baseUrl);
  await page.locator("[data-role-card-collapse]").click();
  await page.locator("[data-role-card-pill]").waitFor({state: "visible"});

  await t.test("真实头像优先渲染且在线绿点位于裁剪盒外不被裁切", async () => {
    await page.waitForFunction(() => {
      const img = document.querySelector("[data-role-card-pill-img]");
      return img && !img.hidden && img.complete && img.naturalWidth > 0;
    });
    const state = await page.evaluate(() => {
      const avatar = document.querySelector("[data-role-card-pill-avatar]");
      const media = document.querySelector(".stage-role-card-pill-media");
      const img = document.querySelector("[data-role-card-pill-img]");
      const initial = document.querySelector("[data-role-card-pill-initial]");
      const dot = document.querySelector(".stage-role-card-pill-dot");
      return {
        hasAvatar: avatar.classList.contains("has-avatar"),
        imgVisible: !img.hidden && img.naturalWidth > 0,
        objectFit: getComputedStyle(img).objectFit,
        initialHidden: initial.hidden,
        dotOutsideMedia: !media.contains(dot) && avatar.contains(dot),
        dotZIndex: getComputedStyle(dot).zIndex,
        pipMode: document.querySelector("#homeShell").dataset.pipMode,
      };
    });
    assert.equal(state.hasAvatar, true);
    assert.equal(state.imgVisible, true);
    assert.equal(state.objectFit, "cover");
    assert.equal(state.initialHidden, true);
    assert.equal(state.dotOutsideMedia, true, "在线绿点必须位于裁剪层 .stage-role-card-pill-media 之外防裁切");
    assert.equal(state.dotZIndex, "2");
    assert.equal(state.pipMode, "collapsed");
  });

  await t.test("桌面 44×44 贴边浮标与右侧关闭按钮、吸底保存条全视口全密度 0 px² 碰撞", async () => {
    const viewports = [{width: 1280, height: 800}, {width: 1440, height: 900}, {width: 1920, height: 1080}];
    const densities = ["compact", "standard", "roomy"];
    for (const vp of viewports) {
      await page.setViewportSize(vp);
      for (const density of densities) {
        await page.evaluate(d => {
          document.documentElement.dataset.density = d;
          window.scrollTo(0, 0);
        }, density);
        // Move pointer away so pill is in resting 44x44 state
        await page.mouse.move(10, 10);
        await page.waitForFunction(() => {
          const rect = document.querySelector("[data-role-card-pill]").getBoundingClientRect();
          return Math.abs(rect.width - 44) <= 1.5 && Math.abs(rect.height - 44) <= 1.5;
        });
        const metrics = await page.evaluate(() => {
          const overlapArea = (a, b) => {
            const x = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
            const y = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
            return x * y;
          };
          const pillRect = document.querySelector("[data-role-card-pill]").getBoundingClientRect();
          const closeOverlap = Array.from(document.querySelectorAll("[data-close-btn]"))
            .reduce((max, btn) => Math.max(max, overlapArea(pillRect, btn.getBoundingClientRect())), 0);
          const dirtyBar = document.querySelector("[data-laya-hub-dirty-bar]");
          const dirtyBtnOverlap = Array.from(dirtyBar.querySelectorAll("button"))
            .reduce((max, btn) => Math.max(max, overlapArea(pillRect, btn.getBoundingClientRect())), 0);
          const dirtyZ = Number(getComputedStyle(dirtyBar).zIndex);
          const stageRegion = document.querySelector(".stage-region");
          const stageStyle = getComputedStyle(stageRegion);
          const stageZ = Number(stageStyle.zIndex);

          window.scrollTo(0, document.documentElement.scrollHeight);
          const lastRowRect = document.querySelectorAll(".laya-hub-row");
          const bottomRow = lastRowRect[lastRowRect.length - 1].getBoundingClientRect();
          const pillAfterScroll = document.querySelector("[data-role-card-pill]").getBoundingClientRect();
          return {
            width: Math.round(pillRect.width),
            height: Math.round(pillRect.height),
            computedRight: stageStyle.right,
            computedBottom: stageStyle.bottom,
            closeOverlap,
            dirtyBtnOverlap,
            dirtyZ,
            stageZ,
            bottomClearance: Math.round(pillAfterScroll.top - bottomRow.bottom),
          };
        });
        assert.ok(Math.abs(metrics.width - 44) <= 1, `${vp.width}/${density} pill width=${metrics.width}`);
        assert.ok(Math.abs(metrics.height - 44) <= 1, `${vp.width}/${density} pill height=${metrics.height}`);
        assert.equal(metrics.computedRight, "8px", `${vp.width}/${density} computed right must be 8px`);
        assert.equal(metrics.computedBottom, "12px", `${vp.width}/${density} computed bottom must be 12px`);
        assert.equal(metrics.closeOverlap, 0, `${vp.width}/${density} 关闭按钮重叠必须为 0 px²`);
        assert.equal(metrics.dirtyBtnOverlap, 0, `${vp.width}/${density} 吸底保存条按钮重叠必须为 0 px²`);
        assert.ok(metrics.dirtyZ < metrics.stageZ, `吸底保存条 z-index(${metrics.dirtyZ}) 应低于浮标层级(${metrics.stageZ})`);
        assert.ok(metrics.bottomClearance >= 12, `${vp.width}/${density} 滚底间距应 >= 12px，实际 ${metrics.bottomClearance}`);
      }
    }
    // Hover reveals label smoothly & works across all 6 themes + reduced motion
    await page.setViewportSize({width: 1280, height: 800});
    await page.evaluate(() => { document.documentElement.dataset.density = "standard"; });
    await page.locator("[data-role-card-pill]").hover();
    await page.waitForFunction(() => getComputedStyle(document.querySelector(".stage-role-card-pill-label")).opacity === "1");
    for (const theme of ["courtyard", "dawn", "dusk", "night", "walnut", "contrast"]) {
      await page.evaluate(name => { document.documentElement.dataset.theme = name; }, theme);
      const bg = await page.evaluate(() => getComputedStyle(document.querySelector("[data-role-card-pill]")).backgroundColor);
      assert.ok(bg && bg !== "rgba(0, 0, 0, 0)", `theme ${theme} pill background must resolve`);
    }
    await page.evaluate(() => { document.documentElement.dataset.motion = "off"; });
    assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector(".stage-role-card-pill-label")).transitionDuration), "0s");
    await page.evaluate(() => { delete document.documentElement.dataset.motion; document.documentElement.dataset.theme = "courtyard"; });
  });

  await t.test("无图、图片 onerror 解码失败与纯群聊角色优雅回退首字母且零报错", async () => {
    // 1. 无头像角色回退首字母
    await page.evaluate(() => window.setRoleIndex(2));
    await page.waitForFunction(() => document.querySelector("[data-role-card-pill-initial]")?.textContent === "布");
    assert.equal(await page.evaluate(() => document.querySelector("[data-role-card-pill-img]").hidden), true);
    assert.equal(await page.evaluate(() => document.querySelector("[data-role-card-pill-initial]").hidden), false);

    // 2. 纯群聊角色跳过 role_profile 请求
    const beforeGroupReqs = await page.evaluate(() => window.avatarRequests.length);
    await page.evaluate(() => window.setRoleIndex(3));
    await page.waitForFunction(() => document.querySelector("[data-role-card-pill-initial]")?.textContent === "G");
    const afterGroupReqs = await page.evaluate(() => window.avatarRequests.length);
    assert.equal(afterGroupReqs, beforeGroupReqs, "纯群聊角色不得发起 role_profile 请求");

    // 3. 图片 error 事件触发零裂图回退
    await page.evaluate(() => window.setRoleIndex(0));
    await page.waitForFunction(() => !document.querySelector("[data-role-card-pill-img]").hidden);
    await page.evaluate(() => {
      document.querySelector("[data-role-card-pill-img]").dispatchEvent(new Event("error"));
    });
    const afterErr = await page.evaluate(() => ({
      imgHidden: document.querySelector("[data-role-card-pill-img]").hidden,
      hasSrc: document.querySelector("[data-role-card-pill-img]").hasAttribute("src"),
      initialHidden: document.querySelector("[data-role-card-pill-initial]").hidden,
      hasAvatar: document.querySelector("[data-role-card-pill-avatar]").classList.contains("has-avatar"),
    }));
    assert.deepEqual(afterErr, {imgHidden: true, hasSrc: false, initialHidden: false, hasAvatar: false});
  });

  await t.test("快速切角色防竞态串图 + role-profile-updated / role-avatar-sync 实时同步", async () => {
    // 1. role-profile-updated 强制失效缓存并重新拉取
    await page.evaluate(newUrl => {
      window.avatarPayloads["targets/t-a/roles/role-a/config"].sections.role_profile.settings.avatar_data_url = newUrl;
      document.dispatchEvent(new Event("companion:role-profile-updated"));
    }, PNG_C);
    await page.waitForFunction(expected => document.querySelector("[data-role-card-pill-img]")?.getAttribute("src") === expected, PNG_C);

    // 2. 防竞态：切回 A（慢请求）后立刻切到 B（快请求），随后慢请求 A 返回不得覆盖 B
    await page.evaluate(newUrlA => {
      window.deferRoutes.add("targets/t-a/roles/role-a/config");
      window.avatarPayloads["targets/t-a/roles/role-a/config"].sections.role_profile.settings.avatar_data_url = newUrlA;
      document.dispatchEvent(new Event("companion:role-profile-updated"));
    }, PNG_A);
    await page.waitForFunction(() => typeof window.deferredResolvers["targets/t-a/roles/role-a/config"] === "function");
    await page.evaluate(() => window.setRoleIndex(1));
    await page.waitForFunction(expected => document.querySelector("[data-role-card-pill-img]")?.getAttribute("src") === expected, PNG_B);
    await page.evaluate(staleUrl => {
      window.deferRoutes.delete("targets/t-a/roles/role-a/config");
      window.deferredResolvers["targets/t-a/roles/role-a/config"]({
        sections: {role_profile: {settings: {name: "过期A", avatar_data_url: staleUrl}}},
      });
    }, PNG_A);
    await page.waitForTimeout(60);
    assert.equal(await page.evaluate(() => document.querySelector("[data-role-card-pill-img]").getAttribute("src")), PNG_B, "慢响应 A 不得回写覆盖当前角色 B");

    // 3. companion:role-avatar-sync 0 额外请求直写同步
    const reqsBeforeSync = await page.evaluate(() => window.avatarRequests.length);
    await page.evaluate(url => {
      window.dispatchEvent(new CustomEvent("companion:role-avatar-sync", {detail: {avatar_data_url: url, name: "新芽衣"}}));
    }, PNG_C);
    assert.equal(await page.evaluate(() => document.querySelector("[data-role-card-pill-img]").getAttribute("src")), PNG_C);
    assert.equal(await page.evaluate(() => window.avatarRequests.length), reqsBeforeSync, "role-avatar-sync 不得发起额外网络请求");
  });

  await t.test("沙箱禁用 localStorage 时通过 browserPreferences Cookie 持久保留桌面收起态", async () => {
    const sandboxCtx = await browser.newContext({viewport: {width: 1280, height: 800}});
    const sandboxPage = await sandboxCtx.newPage();
    sandboxPage.on("pageerror", err => errors.push(err.message));
    await sandboxPage.goto(`${baseUrl}?block-storage=1`);
    await sandboxPage.waitForFunction(() => Boolean(window.CompanionRoleCard) && document.querySelector("#homeShell")?.dataset.pipMode === "expanded");
    assert.equal(await sandboxPage.evaluate(() => {
      try { return Boolean(window.localStorage); } catch (e) { return e.name; }
    }), "SecurityError");
    assert.equal(await sandboxPage.locator(".stage-region").getAttribute("data-role-card-collapsed"), "false");
    await sandboxPage.locator("[data-role-card-collapse]").click();
    await sandboxPage.locator("[data-role-card-pill]").waitFor({state: "visible"});
    await sandboxPage.waitForFunction(async () => {
      const res = await fetch("/preferences");
      return (await res.json()).preferences.room_card_collapsed === true;
    });
    await sandboxPage.reload();
    await sandboxPage.locator("[data-role-card-pill]").waitFor({state: "visible"});
    assert.equal(await sandboxPage.locator(".stage-region").getAttribute("data-role-card-collapsed"), "true");
    assert.equal(await sandboxPage.locator("#homeShell").getAttribute("data-pip-mode"), "collapsed");
    await sandboxCtx.close();
  });

  assert.deepEqual(errors, []);
});
