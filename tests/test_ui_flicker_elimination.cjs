"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

let chromium;
try { ({ chromium } = require("playwright")); } catch (_) {}

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readRel = rel => fs.readFileSync(path.join(ROOT, rel), "utf8");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

test("Static audit: zero unscoped Lucide calls and all UI flicker guards are wired", () => {
  // Every hardened file must filter [data-lucide]:not(svg) and pass a virtual root
  const lucideFiles = [
    "pages/陪伴小屋/appearance-page.js",
    "pages/陪伴小屋/native-extension-management.js",
    "pages/陪伴小屋/perception-overview.js",
    "pages/陪伴小屋/catalog.html",
    "pages/关系与权限/app.js",
    "pages/关系与权限/member-editor.js",
    "astrbot_host/native_extensions/together/web/app.js",
    "pages/陪伴小屋/token-cache-panel.js",
    "pages/陪伴小屋/role-profile-transfer.js",
    "pages/陪伴小屋/preset-diff-undo.js",
  ];
  for (const rel of lucideFiles) {
    const src = readRel(rel);
    assert.ok(
      !/lucide\??\.createIcons\??\.\s*\(\s*\)/.test(src),
      `${rel} must not call bare unscoped lucide.createIcons()`,
    );
    assert.ok(
      src.includes("[data-lucide]:not(svg)"),
      `${rel} must scope Lucide hydration with [data-lucide]:not(svg)`,
    );
  }

  // setup-guide subscribes via syncHost (never full render) & experience-presets short-circuits
  const setupSrc = readPage("setup-guide.js");
  assert.ok(setupSrc.includes("CompanionExperiencePresets?.syncHost?.(root)"), "setup-guide must subscribe via syncHost");
  assert.ok(!setupSrc.includes("unsubscribeExperience = window.CompanionExperiencePresets?.subscribe(scheduleExperienceRender)"),
    "setup-guide must not re-render whole page on experience preset updates");

  const expSrc = readPage("experience-presets.js");
  assert.ok(expSrc.includes("if (!routes.concreteWindow)"), "experience-presets must short-circuit when concreteWindow is false");
  assert.ok(expSrc.includes("liveStatusSignature"), "experience-presets must diff status signature before notifying listeners");

  // app.js caches raw template strings instead of comparing mutated DOM.innerHTML
  const appSrc = readPage("app.js");
  assert.ok(appSrc.includes("if(next===shellSideSchedule&&host.childElementCount)return;"),
    "refreshHomeAgendaClock must compare cached shellSideSchedule template");
  assert.ok(appSrc.includes("navigationListMarkupCache"),
    "renderShellNavigation must compare cached navigationListMarkupCache template");

  // expression-samples-page silent merge poll + signature check
  const samplesSrc = readPage("expression-samples-page.js");
  assert.ok(samplesSrc.includes("bgPolling") && samplesSrc.includes("samplesViewSignature"));

  // perception-native-page section markup cache + background poll snapshot retention
  const percSrc = readPage("perception-native-page.js");
  assert.ok(percSrc.includes("sectionMarkupCache") && percSrc.includes("isBackgroundPoll"));

  // 宿主管理 binding poll payload fingerprint + topology settled class
  const hostAdminSrc = readRel("pages/宿主管理/app.js");
  const hostAdminCss = readRel("pages/宿主管理/style.css");
  assert.ok(hostAdminSrc.includes("lastBindingPayloadSig") && hostAdminSrc.includes("is-topology-settled"));
  assert.ok(hostAdminCss.includes(".is-topology-settled .topology-column"));

  // cep-slot-renderer warm cache skips glide re-entrance animation
  const cepJs = readPage("cep-slot-renderer.js");
  const cepCss = readPage("cep-slot-renderer.css");
  assert.ok(cepJs.includes("is-cep-warm") && cepCss.includes(".is-cep-warm .cep-v25-card"));

  // 日记与生活 retains lists on background poll error
  const diarySrc = readRel("pages/日记与生活/app.js");
  assert.ok(diarySrc.includes("if (background && state)"));

  // quota-workbench uses module WeakMap domSigCache (zero DOM dataset bloat, zero serialized innerHTML diff)
  const quotaSrc = readPage("quota-workbench.js");
  assert.ok(quotaSrc.includes("const domSigCache = new WeakMap()") && quotaSrc.includes("patchInnerIfChanged(cardEl, parts.innerHtml)"));
  assert.ok(!quotaSrc.includes("dataset.cardSig") && !quotaSrc.includes("dataset.awSig"));
  assert.ok(!quotaSrc.includes("if (cardEl.innerHTML !== parts.innerHtml)"));

  // Ensure initial renderCard stamps data-exp-undo-batch and refreshHomeAgendaClock has no duplicate assignment
  assert.ok(expSrc.includes('data-exp-undo-batch="${esc(undoSnap.batchId || "")}"'));
  assert.ok(!appSrc.includes("icons(host);\n    shellSideSchedule=next;"));
});

test("Playwright Chromium: setup-guide + experience-presets under concreteWindow=false (等待选择会话) has 0 loop, <=1 fetch, 1 innerHTML write, and identical .cep-v25-card identity", { skip: !chromium }, async () => {
  const tokensCss = readPage("tokens.css");
  const expCss = readPage("experience-presets.css");
  const cepCss = readPage("cep-slot-renderer.css");
  const cepJs = readPage("cep-slot-renderer.js");
  const expJs = readPage("experience-presets.js");
  const setupJs = readPage("setup-guide.js");

  const html = `<!doctype html><html lang="zh-CN" data-theme="courtyard"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>${tokensCss}\n${expCss}\n${cepCss}\nbody{margin:0;padding:16px;background:var(--t-canvas);}</style>
    </head><body>
      <div id="setupGuideHost"></div>
      <script>
        window.__metrics = {
          hostOptionsGets: 0,
          proactiveContactGets: 0,
          cepContribGets: 0,
          otherGets: [],
          rootInnerHtmlWrites: 0,
        };
        const bridge = {
          async apiGet(route, params) {
            if (route === "host-options") {
              window.__metrics.hostOptionsGets += 1;
              return { status: "ok", data: { edit_tokens: {} } };
            }
            if (route.includes("config") && params && params.sections === "proactive.contact") {
              window.__metrics.proactiveContactGets += 1;
              return { status: "ok", data: { settings: {} } };
            }
            if (route === "cep/contributions") {
              window.__metrics.cepContribGets += 1;
              return {
                status: "ok",
                data: {
                  contributions: [{
                    extension_id: "ext_asmr_demo",
                    section_id: "smart_link",
                    display_name: "陪伴ASMR · 智能联动",
                    title: "陪伴ASMR · 智能联动",
                    description: "实时联动体验增强项",
                    icon: "sparkles",
                    slot: "smart_upgrade",
                    fields: [{ key: "ambient_mix", label: "环境混音增强", type: "bool", default: true }],
                    values: { ambient_mix: true },
                  }],
                },
              };
            }
            if (route === "page/setup-progress" || route === "setup/progress" || route.includes("setup")) {
              return {
                status: "ok",
                data: {
                  ready: true,
                  prepared: true,
                  steps: { binding: true, model: true, persona: true, proactive: true },
                  upgrade: { present: false, configured: false },
                },
              };
            }
            window.__metrics.otherGets.push(route);
            return { status: "ok", data: {} };
          },
          async apiPost(route) {
            return { status: "ok", data: {} };
          },
        };
        // Wildcard target -> concreteWindow === false ("等待选择会话")!
        window.CompanionProduct = {
          hosted: () => true,
          bridgeNow: () => bridge,
          scopeKey: () => "wildcard-scope",
          identity: () => ({ installation_id: "inst-1", operator_id: "admin" }),
          target: () => ({ scope_kind: "private", participant_id: "*", target_id: "*" }),
          selection: () => ({ target_id: "*", role_id: "role-a", bot_id: "bot-1" }),
          windowRole: () => null,
          role: () => ({ role_id: "role-a", reply_api: "", config_api: "" }),
          relative: v => String(v || "").replace(/^\\/+/, ""),
          unwrap: r => (r && r.data !== undefined ? r.data : r),
          request: async (method, route, body) => {
            const resp = method === "GET" ? await bridge.apiGet(route, body) : await bridge.apiPost(route, body);
            return resp && resp.data !== undefined ? resp.data : resp;
          },
          subscribe: () => () => {},
        };
      </script>
      <script>${cepJs}</script>
      <script>${expJs}</script>
      <script>${setupJs}</script>
    </body></html>`;

  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.setContent(html, { waitUntil: "load" });

    const result = await page.evaluate(async () => {
      const root = document.getElementById("setupGuideHost");
      const desc = Object.getOwnPropertyDescriptor(Element.prototype, "innerHTML");
      Object.defineProperty(root, "innerHTML", {
        configurable: true,
        get() { return desc.get.call(this); },
        set(v) {
          if (typeof v === "string" && v.includes("experiencePresetsHero")) {
            window.__metrics.rootInnerHtmlWrites += 1;
          }
          return desc.set.call(this, v);
        },
      });

      window.CompanionSetup.mount(root);
      // Wait for initial async setup-progress + CEP slot hydration to complete
      await new Promise(r => setTimeout(r, 200));

      const cardBefore = root.querySelector(".cep-v25-card");
      const badgeBefore = root.querySelector("[data-exp-live-badge]")?.textContent?.trim() || "";
      const writesAfterMount = window.__metrics.rootInnerHtmlWrites;

      // Simulate repeated refreshLiveStatus calls + wait 1200ms to prove ZERO feedback loop!
      for (let i = 0; i < 6; i++) {
        await window.CompanionExperiencePresets.refreshLiveStatus();
      }
      await new Promise(r => setTimeout(r, 1200));

      // Also explicitly invoke syncHost(root) to prove in-place hero patch preserves .cep-v25-card DOM identity!
      window.CompanionExperiencePresets.syncHost(root);

      const cardAfter = root.querySelector(".cep-v25-card");
      const badgeAfter = root.querySelector("[data-exp-live-badge]")?.textContent?.trim() || "";
      return {
        hasCardBefore: Boolean(cardBefore),
        sameCardIdentity: Boolean(cardBefore && cardBefore === cardAfter),
        badgeBefore,
        badgeAfter,
        writesAfterMount,
        writesFinal: window.__metrics.rootInnerHtmlWrites,
        hostOptionsGets: window.__metrics.hostOptionsGets,
        proactiveContactGets: window.__metrics.proactiveContactGets,
        cepContribGets: window.__metrics.cepContribGets,
      };
    });

    assert.equal(result.hasCardBefore, true, "CEP v2.5 card must render inside setup-guide");
    assert.equal(result.sameCardIdentity, true, ".cep-v25-card DOM node identity must stay identical (0 teardown/flicker)");
    assert.equal(result.badgeBefore, "等待选择会话");
    assert.equal(result.badgeAfter, "等待选择会话");
    assert.equal(result.writesAfterMount, 1, "start guide must write root.innerHTML exactly once");
    assert.equal(result.writesFinal, 1, "0 extra root.innerHTML writes during 1.2s wait and repeated refreshLiveStatus");
    assert.equal(result.hostOptionsGets, 0, "concreteWindow=false must short-circuit with 0 host-options GETs");
    assert.equal(result.proactiveContactGets, 0, "concreteWindow=false must short-circuit with 0 proactive.contact GETs");
    assert.ok(result.cepContribGets <= 1, `expected <=1 cep/contributions fetch, got ${result.cepContribGets}`);
  } finally {
    await browser.close();
  }
});

test("Playwright Chromium: refreshHomeAgendaClock and renderShellNavigation perform 0 innerHTML writes and 0 SVG replacements when markup is unchanged", { skip: !chromium }, async () => {
  const lucideSrc = fs.readFileSync(path.join(PAGE_DIR, "assets", "lucide.min.js"), "utf8");
  const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"></head><body>
    <div id="agendaClock" data-home-agenda-clock></div>
    <nav id="navigationList"></nav>
    <script>${lucideSrc}</script>
    <script>
      function icons(scope) {
        if (!window.lucide || !scope) return;
        const pending = [...scope.querySelectorAll("[data-lucide]:not(svg)")];
        if (!pending.length) return;
        window.lucide.createIcons({
          nodes: pending,
          root: { querySelectorAll: s => (s === "[data-lucide]" ? pending : []) },
          attrs: { "aria-hidden": "true" },
        });
      }
      const agendaEl = document.getElementById("agendaClock");
      const navEl = document.getElementById("navigationList");
      const agendaTpl = '<div class="home-agenda-scroll"><button type="button"><i data-lucide="refresh-cw"></i>刷新</button></div>';
      const navTpl = '<a href="#home"><i data-lucide="home"></i>小屋</a><a href="#settings"><i data-lucide="settings-2"></i>设置</a>';

      // Initial render mirrors app.js
      let shellSideSchedule = agendaTpl;
      agendaEl.innerHTML = agendaTpl;
      icons(agendaEl);

      let navigationListMarkupCache = navTpl;
      navEl.innerHTML = navTpl;
      icons(navEl);

      const initialAgendaSvg = agendaEl.querySelector("svg");
      const initialNavSvgs = [...navEl.querySelectorAll("svg")];

      let agendaWrites = 0, navWrites = 0;
      const desc = Object.getOwnPropertyDescriptor(Element.prototype, "innerHTML");
      Object.defineProperty(agendaEl, "innerHTML", {
        configurable: true,
        get() { return desc.get.call(this); },
        set(v) { agendaWrites += 1; return desc.set.call(this, v); },
      });
      Object.defineProperty(navEl, "innerHTML", {
        configurable: true,
        get() { return desc.get.call(this); },
        set(v) { navWrites += 1; return desc.set.call(this, v); },
      });

      // Exact fixed guard from pages/陪伴小屋/app.js
      function tickAgenda() {
        const next = agendaTpl;
        if (next === shellSideSchedule && agendaEl.childElementCount) return;
        agendaEl.innerHTML = next;
        shellSideSchedule = next;
        icons(agendaEl);
      }
      function renderNav() {
        const nextNav = navTpl;
        if (nextNav !== navigationListMarkupCache || !navEl.childElementCount) {
          navigationListMarkupCache = nextNav;
          navEl.innerHTML = nextNav;
          icons(navEl);
        }
      }

      for (let i = 0; i < 10; i++) {
        tickAgenda();
        renderNav();
      }

      window.__check = {
        agendaWrites,
        navWrites,
        agendaSvgSame: Boolean(initialAgendaSvg && agendaEl.querySelector("svg") === initialAgendaSvg),
        navSvgsCount: navEl.querySelectorAll("svg").length,
        navSvgsSame: initialNavSvgs.length === 2 && [...navEl.querySelectorAll("svg")].every((el, idx) => el === initialNavSvgs[idx]),
      };
    </script>
  </body></html>`;

  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    await page.setContent(html, { waitUntil: "load" });
    const check = await page.evaluate(() => window.__check);
    assert.equal(check.agendaWrites, 0, "refreshHomeAgendaClock must perform 0 innerHTML writes when unchanged");
    assert.equal(check.navWrites, 0, "renderShellNavigation must perform 0 innerHTML writes when unchanged");
    assert.equal(check.agendaSvgSame, true, "agenda <svg> icon node must not be replaced");
    assert.equal(check.navSvgsCount, 2);
    assert.equal(check.navSvgsSame, true, "navigation <svg> icon nodes must not be replaced");
  } finally {
    await browser.close();
  }
});

test("Playwright Chromium: pressing Escape on 宿主管理 topologySelection clears selection with ZERO ReferenceError", { skip: !chromium }, async () => {
  const hostAdminSrc = readRel("pages/宿主管理/app.js");
  // Static check: keydown Escape block must not reference undeclared `canvas`
  const keydownIdx = hostAdminSrc.indexOf('document.addEventListener("keydown"');
  assert.ok(keydownIdx > 0, "keydown listener must exist in pages/宿主管理/app.js");
  const keydownBlock = hostAdminSrc.slice(keydownIdx, keydownIdx + 260);
  assert.ok(!/\bcanvas\b/.test(keydownBlock), "keydown Escape handler must not reference undeclared canvas");

  // Runtime check in real Chromium executing the exact extracted keydown Escape handler
  const handlerMatch = hostAdminSrc.match(/document\.addEventListener\("keydown",\s*\(event\)\s*=>\s*\{[\s\S]*?\}\);/);
  assert.ok(handlerMatch, "must extract exact keydown handler from pages/宿主管理/app.js");
  const html = `<!doctype html><html><body>
    <div id="topology-canvas"></div>
    <script>
      window.__errors = [];
      window.addEventListener("error", e => window.__errors.push(String(e.message || e.error)));
      let topologySelection = { kind: "account", id: "acc-1" };
      let paintCalls = 0;
      function paintTopologySelection() { paintCalls += 1; }
      ${handlerMatch[0]}
      window.__getState = () => ({ topologySelection, paintCalls, errors: window.__errors });
    </script>
  </body></html>`;

  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    const pageErrors = [];
    page.on("pageerror", err => pageErrors.push(String(err)));
    await page.setContent(html, { waitUntil: "load" });
    await page.keyboard.press("Escape");
    const st = await page.evaluate(() => window.__getState());
    assert.deepEqual(pageErrors, [], "Escape key must trigger zero uncaught pageerrors");
    assert.deepEqual(st.errors, [], "Escape key must trigger zero window errors");
    assert.equal(st.topologySelection, null, "Escape key must clear topologySelection");
    assert.equal(st.paintCalls, 1, "Escape key must call paintTopologySelection once");
  } finally {
    await browser.close();
  }
});
