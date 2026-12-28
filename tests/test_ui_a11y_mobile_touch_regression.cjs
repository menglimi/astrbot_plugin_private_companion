"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const test = require("node:test");

let chromium;
try {
  ({chromium} = require("playwright"));
} catch (_) {}

const ROOT = path.resolve(__dirname, "..");
const COTTAGE = path.join(ROOT, "pages", "陪伴小屋");
const ALL_THEMES = ["courtyard", "night", "dawn", "dusk", "walnut", "contrast"];

function startStaticServer() {
  const homeBundle = fs.readFileSync(path.join(COTTAGE, "home-bundle.css"), "utf8");
  const subpagesBundle = fs.readFileSync(path.join(COTTAGE, "subpages-bundle.css"), "utf8");

  const html = `<!doctype html>
<html lang="zh-CN" data-theme="courtyard" data-theme-ready="" data-room-ready="" data-radius="standard" data-density="standard" data-type-scale="m" data-motion="full">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>UI A11y & Mobile Touch Regression</title>
  <link rel="stylesheet" href="/home-bundle.css">
  <link rel="stylesheet" href="/subpages-bundle.css">
</head>
<body>
  <div id="homeShell" data-away="true">
    <aside class="rail" aria-label="主导航">
      <a id="railBrand" class="rail-brand" href="#home" title="陪伴小屋，回到小屋">
        <span class="brand-symbol" role="button" tabindex="0" aria-label="点击自定义陪伴小屋左上角图标">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10l9-7 9 7v10H3z"/></svg>
        </span>
        <span>陪伴小屋</span>
      </a>
      <nav id="shellNav">
        <div class="shell-nav-group">
          <a class="shell-nav-link" href="#manage/setup"><span>引导</span></a>
          <a class="shell-nav-link" href="#manage/memory"><span>记忆</span></a>
          <a class="shell-nav-link" href="#manage/decision"><span>决策</span></a>
        </div>
      </nav>
      <div class="rail-foot">
        <button class="shell-nav-link" type="button" aria-label="搜索"><span>搜索</span></button>
        <a class="shell-nav-link help-entry" href="#manage/help" aria-label="帮助"><span>帮助</span></a>
      </div>
    </aside>

    <main class="shell-body">
      <section id="shellPanel" class="shell-panel">
        <header class="shell-panel-head">
          <div class="shell-panel-copy">
            <h2>决策与引导</h2>
            <p>回归检查顶栏链接与移动端触控热区</p>
          </div>
          <div class="shell-panel-actions">
            <a class="text-button reply-diagnostics-link" href="#manage/maintenance/reply-diagnostics">查看本会话回复诊断</a>
            <button class="button small shell-panel-secondary-action" type="button">每日巡视设置</button>
          </div>
        </header>

        <div class="role-context">
          <div><strong>示例角色</strong><span class="role-context-scope is-role">角色设置</span></div>
          <a class="role-context-layers-link" href="#manage/data/layers">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2L2 7l10 5 10-5z"/></svg>
            <span>管理设置层</span>
          </a>
        </div>

        <div class="shell-panel-body">
          <div class="memory-route">
            <div class="memory-route-tabs" role="tablist">
              <button id="memory-route-records" type="button" class="memory-route-tab is-active" role="tab" aria-selected="true">事实与经历</button>
              <button id="memory-route-settings" type="button" class="memory-route-tab" role="tab" aria-selected="false">整理策略</button>
            </div>
          </div>

          <div class="setup-guide-host">
            <div class="setup-shell">
              <ol class="setup-progress">
                <li class="setup-progress-group current">
                  <strong>第一步</strong>
                  <ol class="setup-progress-steps">
                    <li class="setup-progress-step current">
                      <button type="button" class="setup-progress-btn">
                        <span class="setup-progress-marker">01</span>
                        <span>核心管理员窗口</span>
                      </button>
                    </li>
                    <li class="setup-progress-step complete">
                      <button type="button" class="setup-progress-btn">
                        <span class="setup-progress-marker">02</span>
                        <span>基础模型配置</span>
                      </button>
                    </li>
                  </ol>
                </li>
              </ol>
            </div>
          </div>
        </div>
      </section>
    </main>
  </div>

  <dialog id="searchDialog" class="search-dialog" open aria-label="搜索功能与设置">
    <div class="search-field">
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="8"/></svg>
      <input id="globalSearch" type="search" placeholder="搜索设置名称、别名、拼音或字段键…" aria-label="搜索功能与设置">
      <button class="button small search-clear" type="button">清空</button>
      <button class="icon-button search-close" type="button" aria-label="关闭搜索">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>
      </button>
    </div>
  </dialog>
</body>
</html>`;

  const server = http.createServer((req, res) => {
    if (req.url === "/home-bundle.css") {
      res.writeHead(200, {"Content-Type": "text/css; charset=utf-8"});
      res.end(homeBundle);
      return;
    }
    if (req.url === "/subpages-bundle.css") {
      res.writeHead(200, {"Content-Type": "text/css; charset=utf-8"});
      res.end(subpagesBundle);
      return;
    }
    res.writeHead(200, {"Content-Type": "text/html; charset=utf-8"});
    res.end(html);
  });

  return new Promise(resolve => {
    server.listen(0, "127.0.0.1", () => {
      const {port} = server.address();
      resolve({
        url: `http://127.0.0.1:${port}/`,
        close: () => new Promise(done => server.close(done)),
      });
    });
  });
}

test("CSS 源码契约：零硬编码色值、零 transition: all 且移动端触控规则位于基线规则之后", () => {
  const setupCss = fs.readFileSync(path.join(COTTAGE, "setup-guide.css"), "utf8");
  assert.match(setupCss, /\.setup-progress\s+li\.setup-progress-step\.current\s+\.setup-progress-marker\s*\{[^}]*color:\s*var\(--t-accent-ink\)/);
  assert.match(setupCss, /@media\s*\(max-width:\s*760px\)\s*,\s*\(pointer:\s*coarse\)\s*\{[^}]*\.setup-progress-btn\s*\{[^}]*min-height:\s*44px/);

  const layersCss = fs.readFileSync(path.join(COTTAGE, "layers-page.css"), "utf8");
  const baseIdx = layersCss.indexOf("\n.role-context-layers-link{");
  const mediaIdx = layersCss.lastIndexOf("@media (max-width:760px),(pointer:coarse)");
  assert.ok(baseIdx >= 0 && mediaIdx > baseIdx, "layers-page.css 移动端 .role-context-layers-link 规则必须排在基础规则之后");
  assert.match(layersCss.slice(mediaIdx), /min-height:\s*44px/);

  const shellCss = fs.readFileSync(path.join(COTTAGE, "shell.css"), "utf8");
  const diagBaseIdx = shellCss.indexOf(".shell-panel-head .reply-diagnostics-link {");
  const diagMediaIdx = shellCss.lastIndexOf("@media (max-width: 760px), (pointer: coarse)");
  assert.ok(diagMediaIdx > diagBaseIdx, "shell.css 移动端 .reply-diagnostics-link 规则必须排在基础规则之后");
  assert.match(shellCss.slice(diagMediaIdx), /min-height:\s*44px/);

  for (const name of ["setup-guide.css", "memory-page.css", "layers-page.css", "brand-icon.css"]) {
    const raw = fs.readFileSync(path.join(COTTAGE, name), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    assert.doesNotMatch(raw, /transition\s*:\s*all\b/i, `${name} 不得使用 transition: all`);
  }
});

test("真实 Chromium Playwright：6 主题 .setup-progress-marker WCAG AA >= 4.5:1 + 360/390 移动端 6 类触控目标 >= 44px 与零溢出", {
  skip: chromium ? false : "未安装 playwright",
}, async t => {
  const fixture = await startStaticServer();
  t.after(fixture.close);

  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
  });
  t.after(() => browser.close());

  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  page.setDefaultTimeout(10000);
  await page.goto(fixture.url, {waitUntil: "load"});
  await page.evaluate(() => Promise.all(document.querySelector("#searchDialog").getAnimations().map(a => a.finished)));

  // 1. Verify active .setup-progress-marker WCAG AA >= 4.5:1 across ALL 6 themes
  const contrastReport = await page.evaluate(themes => {
    function parseRgba(str) {
      const m = String(str || "").match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
      if (!m) return null;
      return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
    }
    function blend(fg, bg) {
      const a = fg[3];
      return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a), 1];
    }
    function effectiveBg(el) {
      const layers = [];
      let cur = el;
      while (cur && cur.nodeType === 1) {
        const bg = parseRgba(getComputedStyle(cur).backgroundColor);
        if (bg && bg[3] > 0) layers.push(bg);
        cur = cur.parentElement;
      }
      let acc = [255, 255, 255, 1];
      for (let i = layers.length - 1; i >= 0; i--) acc = blend(layers[i], acc);
      return acc;
    }
    function luminance([r, g, b]) {
      const ch = v => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
      };
      return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
    }
    function ratio(fg, bg) {
      const l1 = luminance(fg);
      const l2 = luminance(bg);
      return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    }

    const marker = document.querySelector(".setup-progress li.setup-progress-step.current .setup-progress-marker");
    const out = {};
    document.documentElement.classList.add("is-theme-switching");
    for (const theme of themes) {
      document.documentElement.dataset.theme = theme;
      void document.body.offsetHeight;
      const fgRaw = parseRgba(getComputedStyle(marker).color);
      const bg = effectiveBg(marker);
      const fg = fgRaw[3] < 1 ? blend(fgRaw, bg) : fgRaw;
      out[theme] = Number(ratio(fg, bg).toFixed(2));
    }
    document.documentElement.dataset.theme = "courtyard";
    document.documentElement.classList.remove("is-theme-switching");
    return out;
  }, ALL_THEMES);

  for (const theme of ALL_THEMES) {
    assert.ok(contrastReport[theme] >= 4.5, `Theme ${theme} active .setup-progress-marker contrast ${contrastReport[theme]}:1 < 4.5:1`);
  }

  // 2. Desktop layout stays crisp (brand-symbol 37x37, zero overflow)
  const desktop = await page.evaluate(() => {
    const brand = document.querySelector("#homeShell .rail-brand .brand-symbol").getBoundingClientRect();
    return {
      overflow: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth),
      brandW: Math.round(brand.width),
      brandH: Math.round(brand.height),
    };
  });
  assert.equal(desktop.overflow, 0, "Desktop 1440x900 horizontal overflow");
  assert.equal(desktop.brandW, 37, "Desktop brand-symbol width should stay 37px");
  assert.equal(desktop.brandH, 37, "Desktop brand-symbol height should stay 37px");

  // 3. Mobile 390x844 and 360x800: all 6 targets >= 44px & zero horizontal overflow
  for (const vp of [{width: 390, height: 844}, {width: 360, height: 800}]) {
    await page.setViewportSize(vp);
    await page.waitForTimeout(30);
    const metrics = await page.evaluate(() => {
      const box = sel => {
        const el = document.querySelector(sel);
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        return {w: Number(r.width.toFixed(1)), h: Number(r.height.toFixed(1)), display: cs.display, alignItems: cs.alignItems};
      };
      const rail = document.querySelector("#homeShell .rail");
      return {
        overflow: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth),
        railOverflow: rail.scrollWidth - rail.clientWidth,
        globalSearch: box("#globalSearch"),
        setupBtn: box(".setup-progress-btn"),
        memoryTab: box("#memory-route-records"),
        layersLink: box("a.role-context-layers-link"),
        diagLink: box("a.text-button.reply-diagnostics-link"),
        secondaryAction: box(".shell-panel-head .shell-panel-secondary-action"),
        brandSymbol: box("#homeShell .rail-brand .brand-symbol"),
      };
    });

    assert.equal(metrics.overflow, 0, `${vp.width}x${vp.height} page overflow=${metrics.overflow}`);
    assert.equal(metrics.railOverflow, 0, `${vp.width}x${vp.height} rail header overflow=${metrics.railOverflow}`);
    assert.ok(metrics.globalSearch.h >= 44, `${vp.width}: #globalSearch h=${metrics.globalSearch.h}`);
    assert.ok(metrics.setupBtn.h >= 44, `${vp.width}: .setup-progress-btn h=${metrics.setupBtn.h}`);
    assert.ok(metrics.memoryTab.h >= 44, `${vp.width}: .memory-route-tab h=${metrics.memoryTab.h}`);
    assert.ok(metrics.layersLink.h >= 44, `${vp.width}: .role-context-layers-link h=${metrics.layersLink.h}`);
    assert.ok(["flex", "inline-flex"].includes(metrics.layersLink.display), `layersLink display=${metrics.layersLink.display}`);
    assert.equal(metrics.layersLink.alignItems, "center");
    assert.ok(metrics.diagLink.h >= 44, `${vp.width}: .reply-diagnostics-link h=${metrics.diagLink.h}`);
    assert.ok(["flex", "inline-flex"].includes(metrics.diagLink.display), `diagLink display=${metrics.diagLink.display}`);
    assert.equal(metrics.diagLink.alignItems, "center");
    assert.ok(metrics.secondaryAction.h >= 44, `${vp.width}: .shell-panel-secondary-action h=${metrics.secondaryAction.h}`);
    assert.ok(metrics.brandSymbol.w >= 44 && metrics.brandSymbol.h >= 44, `${vp.width}: .brand-symbol ${metrics.brandSymbol.w}x${metrics.brandSymbol.h}`);
  }
});
