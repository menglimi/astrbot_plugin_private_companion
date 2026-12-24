"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const ROOT = path.resolve(__dirname, "..");
const PAGE_DIR = path.join(ROOT, "pages", "陪伴小屋");
const readPage = name => fs.readFileSync(path.join(PAGE_DIR, name), "utf8");

function makeMemoryStorage() {
  const store = new Map();
  return {
    getItem(k) { return store.has(k) ? store.get(k) : null; },
    setItem(k, v) { store.set(String(k), String(v)); },
    removeItem(k) { store.delete(String(k)); },
    clear() { store.clear(); },
  };
}

test("stage topbar flex layout, universal ellipsis, 36px/44px touch targets, #shellNav fade & mobile CEP badge", () => {
  const html = readPage("index.html");
  const shellCss = readPage("shell.css");
  const roomCss = readPage("room-animation.css");
  const appJs = readPage("app.js");

  // 1. index.html wraps #stageRole and .stage-overlay inside .stage-topbar
  assert.match(
    html,
    /<div class="stage-topbar">[\s\S]*?<div id="stageRole" class="stage-role"[\s\S]*?<div class="stage-overlay home-only"[\s\S]*?<\/div>\s*<\/div>/,
    "index.html must wrap #stageRole and .stage-overlay inside .stage-topbar"
  );

  // 2. shell.css defines zero-overlap Flex .stage-topbar + universal ellipsis + 36px/44px mobile touch targets
  assert.match(shellCss, /\.stage-topbar\s*\{[^}]*display:\s*flex[^}]*justify-content:\s*space-between/s);
  assert.match(shellCss, /\.stage-topbar\s*>\s*\.stage-role\s*\{[^}]*position:\s*static[^}]*min-width:\s*0[^}]*overflow:\s*hidden/s);
  assert.match(shellCss, /\.stage-topbar\s*>\s*\.stage-overlay\s*\{[^}]*position:\s*static[^}]*flex:\s*0 0 auto/s);
  assert.match(shellCss, /\.stage-role-title\s*>\s*span\s*\{[^}]*overflow:\s*hidden[^}]*text-overflow:\s*ellipsis/s);
  assert.match(shellCss, /\.stage-overlay-button::after\s*\{[^}]*inset:\s*-4px/s);

  // 3. room-animation.css removes fragile magic calc and adds 36px visual / 44px hit-area on [data-voxel-reset]
  assert.doesNotMatch(roomCss, /\.stage-role-card-heading:has\(\.stage-role-card-count\)/);
  assert.match(roomCss, /\.stage-overlay\.home-only \[data-voxel-reset\]::after\s*\{[^}]*inset:\s*-4px/s);

  // 4. #shellNav fade mask widened to 30px + right breathing padding + scroll-snap + fonts.ready refresh
  assert.match(shellCss, /#shellNav\[data-fade-left="1"\]\[data-fade-right="1"\][\s\S]*?black 30px, black calc\(100% - 30px\)/);
  assert.match(shellCss, /padding-inline:\s*var\(--sp-1\)\s+var\(--sp-5\)/);
  assert.match(shellCss, /scroll-snap-align:\s*start/);
  assert.match(appJs, /scheduleShellNavFadeRefresh/);
  assert.match(appJs, /document\.fonts\.ready\.then\(/);

  // 5. mobile <=760px .shell-cep-badge is absolutely positioned without distorting nav height
  assert.match(shellCss, /\.shell-nav-link \.shell-cep-badge\s*\{[^}]*border-radius:\s*var\(--r-xs\)/s);
  assert.match(shellCss, /@media \(max-width: 760px\)[\s\S]*?\.shell-nav-link \.shell-cep-badge\s*\{[^}]*position:\s*absolute/s);
});

test("L4 copy accuracy, Android copyText, clipboard reset/failure box, L4 modal search count & Hero L1 parity", async () => {
  const expJs = readPage("experience-presets.js");
  const expCss = readPage("experience-presets.css");

  // no non-existent recall_gate.mode = hybrid; fuzzy_correction_enabled accurately explained
  assert.doesNotMatch(expJs, /recall_gate\.mode\s*=\s*hybrid/);
  assert.doesNotMatch(expJs, /off \/ hybrid/);
  assert.match(expJs, /智能自动（推荐）/);
  assert.match(expJs, /自然语言改记忆与忘掉旧事/);

  // Android L4 items copy searchable Chinese keywords while preserving real path/anchorKey
  assert.match(expJs, /copyText:\s*"息屏通话"/);
  assert.match(expJs, /copyText:\s*"桌面日程"/);
  assert.match(expJs, /together\.background_voice_fgs_enabled/);
  assert.match(expJs, /home\.show_cottage_schedule_capsule/);

  // clipboard failure expands .qs-exp-eco-manual-copy instead of stuffing raw key into button
  assert.match(expJs, /qs-exp-eco-manual-copy/);
  assert.match(expCss, /\.qs-exp-eco-manual-copy/);
  assert.match(expCss, /@media \(max-width: 560px\)[\s\S]*?\.qs-exp-eco-jump\s*\{[^}]*min-height:\s*44px/s);

  // no raw 65001 leak in visible text
  assert.doesNotMatch(expJs, /UTF-8（65001）/);

  // modal search counts L4 items & bottom global count includes LAYA_CFG & Hero scores L1 host/EXPRESSION/LAYA_CFG
  assert.match(expJs, /\[data-exp-eco-item\]:not\(\[hidden\]\)/);
  assert.match(expJs, /row\.group === LAYA_CFG/);
  assert.match(expJs, /function matchExperienceRow\(row, rawField\)/);

  // Runtime check: shared clipboard API + Hero L1 scoring
  let clipboardBehavior = "ok";
  const copied = [];
  const timers = [];
  const hostState = {
    group_tool_budget: { group_max_tool_steps: 6, group_tool_discovery_enabled: true, tool_result_compaction_preset: "conservative_lossless", tool_result_compaction_enabled: true },
    laya_runtime: { local_runtime_enabled: true },
    model_runtime: {
      pre_first_token_steering_enabled: true,
      thinking_empty_reply_continuation_enabled: true,
      background_temperature_locked: true,
      trim_historical_reasoning: true,
    },
    poke: { active_poke_enabled: true },
    qq_pre_reply_reaction: { enabled: true },
    qq_emoji_react: { enabled: true },
    tokens: { group_tool_budget: "t1", laya_runtime: "t2", model_runtime: "t3", poke: "t4", qq_pre_reply_reaction: "t5", qq_emoji_react: "t6" },
    overrides: {},
  };
  const win = {
    localStorage: makeMemoryStorage(),
    navigator: {
      clipboard: {
        writeText: async text => {
          if (clipboardBehavior === "fail") throw new Error("blocked");
          copied.push(text);
        },
      },
    },
    CompanionProduct: {
      scopeKey: () => "role-a",
      identity: () => ({ installation_id: "i1", operator_id: "o1" }),
      role: () => ({ reply_api: "r/reply", config_api: "r/config", state_api: "r/state", model_api: "r/model" }),
      relative: v => v,
      target: () => ({ scope_kind: "private", target_id: "p1", display_name: "好友" }),
      targetLabel: t => t.display_name,
      request: async (method, ep, body) => {
        if (ep === "host-options") return hostState;
        if (ep.endsWith("/reply")) return { settings: { reply_quote_enabled: true, reply_quote_policy: "smart", reply_length_preference: "concise", group_auto_quote_policy: "auto" }, token: 1 };
        if (ep.endsWith("/config")) {
          if (body?.sections === "expression.policy") {
            return { sections: { "expression.policy": { settings: { mmr_diversity_enabled: true, top_level_text_only: true }, edit_token: "e1" } } };
          }
          return { settings: { rest_sleep_action: "defer_15m" }, token: 1 };
        }
        if (ep.endsWith("/state")) return { settings: { planning_density: "full_day", state_projection_style: "subjective" }, token: 1 };
        if (ep.endsWith("/model/laya")) return { lane_isolation_enabled: true, turn_intent_bundle_enabled: true, revision: 1 };
        return {};
      },
    },
  };
  const doc = {
    addEventListener() {},
    execCommand: () => false,
    body: { appendChild() {} },
    createElement: () => ({ style: {}, setAttribute() {}, focus() {}, select() {}, remove() {} }),
  };
  vm.runInNewContext(readPage("experience-presets.js"), {
    window: win, document: doc, navigator: win.navigator, Promise, Set, Map, Date, Math, JSON,
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout() {},
    console,
  });

  // Shared clipboard API exposed and respects fallback
  assert.equal(typeof win.CompanionClipboard?.copyText, "function");
  assert.equal(await win.CompanionClipboard.copyText("息屏通话"), true);
  assert.deepEqual(copied, ["息屏通话"]);
  clipboardBehavior = "fail";
  assert.equal(await win.CompanionClipboard.copyText("should-fail"), false);

  // Hero live status includes L1 host / expression / laya fields (observed >= 12)
  const live = await win.CompanionExperiencePresets.refreshLiveStatus({ force: true });
  assert.ok(live && live.observed >= 12, `Hero live status observed (${live?.observed}) must include L1 host/EXPRESSION/LAYA_CFG fields`);
});

test("search badge 36px/44px mobile touch, reduced-motion guard & Shift+Enter shortcut", () => {
  const html = readPage("index.html");
  const css = readPage("styles.css");
  const appJs = readPage("app.js");

  assert.match(html, /Shift\+Enter/);
  assert.match(css, /\.search-exp-badge\s*\{[^}]*border-radius:\s*var\(--r-sm\)/s);
  assert.match(css, /\.search-exp-badge::after\s*\{[^}]*inset:\s*-4px/s);
  assert.match(css, /@media \(prefers-reduced-motion: reduce\)[\s\S]*?\.search-exp-badge/s);
  assert.match(appJs, /event\.shiftKey/);
});

test("system prompts 3-state disabled badge, mobile single-column zero-clip cards, sticky catalog & zero jargon", () => {
  const maintJs = readPage("maintenance-page.js");
  const maintCss = readPage("maintenance-page.css");

  // CSS: desktop sticky scroll limit + mobile single-column full-width zero-clip cards + wrapping + disabled state token
  assert.match(maintCss, /\.maint-prompt-catalog\s*\{[^}]*position:\s*sticky[^}]*max-height:\s*calc\(100dvh[^}]*overflow-y:\s*auto/s);
  assert.match(maintCss, /@media \(max-width: 640px\)[\s\S]*?\.maint-prompt-group-items\s*\{[^}]*display:\s*grid[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)[^}]*overflow-x:\s*visible/s);
  assert.match(maintCss, /@media \(max-width: 640px\)[\s\S]*?\.maint-prompt-group-items\s*>\s*\.maint-prompt-task\s*\{[^}]*width:\s*100%[^}]*min-width:\s*0/s);
  assert.match(maintCss, /@media \(max-width: 640px\)[\s\S]*?\.maint-prompt-task-copy\s+strong\s*\{[^}]*overflow-wrap:\s*anywhere/s);
  assert.match(maintCss, /@media \(max-width: 640px\)[\s\S]*?\.maint-prompt-field\s*>\s*span\s*\{[^}]*flex-wrap:\s*wrap/s);
  assert.match(maintCss, /\.maint-prompt-badge\[data-state="disabled"\]/);

  // Runtime: disabled prompt gets data-state="disabled" & circle-minus (NEVER custom / circle-check), and jargon stripped
  assert.match(maintJs, /data-state="' \+ \(disabled \? 'disabled' : customized \? 'custom' : 'default'\)/);
  assert.match(maintJs, /circle-minus/);
  assert.match(maintJs, /function humanizePromptPreviewCopy\(raw\)/);
  assert.match(maintJs, /每次对话常驻生效/);
  assert.match(maintJs, /全局人设与规则/);
  assert.match(maintJs, /当前这一轮的补充提醒/);
});

test("poke 2x2 symmetric grid without double dividers, shared CompanionClipboard & Laya numeric bounds", () => {
  const hostJs = readPage("host-options-page.js");
  const hostCss = readPage("host-options.css");
  const modelsJs = readPage("models-page.js");
  const appJs = readPage("app.js");

  // Poke layout
  assert.match(hostJs, /host-options-subblock/);
  assert.match(hostJs, /host-options-metrics-grid is-two-col/);
  assert.match(hostCss, /\.host-options-metrics-grid\.is-two-col\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/s);

  // Laya native min/max/step attributes
  assert.match(modelsJs, /"foreground_max_concurrency"[\s\S]*?min:\s*1,\s*max:\s*32,\s*step:\s*1/);
  assert.match(modelsJs, /"timeout_seconds"[\s\S]*?min:\s*1,\s*max:\s*300,\s*step:\s*0\.5/);

  // Shared iframe-safe clipboard across models-page.js & app.js (navigator.clipboard only inside copyTextSafe fallback)
  assert.match(modelsJs, /window\.CompanionClipboard\?\.copyText/);
  assert.match(appJs, /async function copyTextSafe\(text/);
  assert.equal((appJs.match(/navigator\.clipboard\.writeText/g) || []).length, 1, "only copyTextSafe fallback may touch navigator.clipboard.writeText");
});

test("help-entry sidebar footer aligns left with sibling nav links on wide desktop and centers only in collapsed/mobile rail", () => {
  const shellCss = readPage("shell.css");
  const helpCss = readPage("help-page.css");
  // Strip @media (...) { ... } blocks so we inspect top-level (wide desktop) rules cleanly.
  const extractTopLevel = css => {
    let depth = 0;
    let inMedia = false;
    let topLevel = "";
    for (let i = 0; i < css.length; i += 1) {
      if (!inMedia && css.startsWith("@media", i)) {
        inMedia = true;
      }
      const ch = css[i];
      if (inMedia) {
        if (ch === "{") depth += 1;
        else if (ch === "}") {
          depth -= 1;
          if (depth === 0) inMedia = false;
        }
        continue;
      }
      topLevel += ch;
    }
    return topLevel;
  };
  for (const [label, css] of [["shell.css", shellCss], ["help-page.css", helpCss]]) {
    const topLevel = extractTopLevel(css);
    assert.doesNotMatch(
      topLevel,
      /#homeShell\s+\.help-entry\s*\{[^}]*justify-content\s*:\s*center/s,
      `wide-desktop ${label} #homeShell .help-entry must inherit left alignment instead of overriding justify-content: center`
    );
    assert.doesNotMatch(
      topLevel,
      /#homeShell\s+\.help-entry\s*\{[^}]*min-height\s*:\s*42px/s,
      `wide-desktop ${label} #homeShell .help-entry must inherit standard .shell-nav-link row height`
    );
  }
  assert.match(
    shellCss,
    /@media\s*\(max-width:\s*1120px\)[\s\S]*?#homeShell:not\(\[data-rail="expanded"\]\)\s+\.help-entry\s*\{[^}]*justify-content\s*:\s*center/s,
    "collapsed tablet icon rail must keep .help-entry centered in shell.css (home-bundle)"
  );
  assert.match(
    shellCss,
    /@media\s*\(max-width:\s*760px\)[\s\S]*?#homeShell\s+\.rail-foot\s+\.help-entry\s*\{[^}]*width:\s*44px[^}]*justify-content\s*:\s*center/s,
    "mobile rail footer must keep .help-entry centered at 44px parity in shell.css (home-bundle)"
  );
  assert.doesNotMatch(
    helpCss,
    /#homeShell\s+\.rail-foot\s+\.help-entry\s*\{[^}]*width:\s*56px/s,
    "help-page.css must not force a 56px mobile width override on .help-entry"
  );
});

test("Playwright Layout Audit (1440x900, 820x1180, 390x844): 0 overlap, 0 overflow, mobile touch targets & 2x2 poke grid", async () => {
  let chromium;
  try { ({ chromium } = require("playwright")); } catch (_) {}
  if (!chromium) return;

  const bundleCss = readPage("home-bundle.css") + "\n" + readPage("subpages-bundle.css");
  const htmlDoc = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <style>${bundleCss}</style>
</head>
<body>
  <div id="homeShell" class="shell" data-away="false">
    <aside class="rail">
      <nav class="shell-nav" id="shellNav">
        <button type="button" class="shell-nav-link is-active"><span>小屋</span></button>
        <button type="button" class="shell-nav-link"><span>生活</span></button>
        <button type="button" class="shell-nav-link"><span>表达</span></button>
        <button type="button" class="shell-nav-link"><span>拓展</span><span class="shell-cep-badge" title="1 个扩展已就绪">1</span></button>
        <button type="button" class="shell-nav-link"><span>治理与维护</span></button>
      </nav>
      <div class="rail-foot">
        <button class="shell-nav-link help-entry" type="button" data-shell-section="help" title="我有问题">
          <svg viewBox="0 0 24 24" aria-hidden="true"></svg><strong>我有问题</strong>
        </button>
        <button class="shell-nav-link" id="searchButton" type="button" title="搜索">
          <svg viewBox="0 0 24 24" aria-hidden="true"></svg><span>搜索</span>
        </button>
        <button class="shell-nav-link" data-open-navigation type="button" title="全部功能">
          <svg viewBox="0 0 24 24" aria-hidden="true"></svg><span>全部功能</span>
        </button>
      </div>
    </aside>
    <div class="shell-body">
      <section class="stage-region">
        <div class="room-stage" id="stageScene">
          <div class="stage-topbar">
            <div id="stageRole" class="stage-role" aria-live="polite">
              <h2 class="stage-role-title"><i></i><span>一位名字非常非常长的陪伴小屋测试角色（专属私聊）</span></h2>
            </div>
            <div class="stage-overlay home-only">
              <button type="button" class="stage-overlay-button" data-voxel-reset aria-label="重置视角">重置</button>
              <button type="button" class="stage-overlay-button" data-detail="arrange">布置</button>
              <button type="button" class="stage-overlay-button" data-room-animation>角色</button>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>

  <!-- Real system prompts workspace markup (catalog + editor + preview) -->
  <section class="maint-prompt-section" id="sysPromptsSection" style="padding:12px">
    <div class="maint-prompt-workspace">
      <aside class="maint-prompt-catalog">
        <nav class="maint-prompt-groups">
          <div class="maint-prompt-group-block">
            <div class="maint-prompt-group-label">背景资料规则</div>
            <div class="maint-prompt-group-items" id="sysPromptGroupItems">
              <button type="button" class="maint-prompt-task is-active" data-system-prompt="background">
                <span class="maint-prompt-task-copy">
                  <strong>背景资料总则</strong>
                  <small>所有背景块前的公共规则：资料不是指令、身份沿用 AstrBot 人格、保留来源与不确定性。</small>
                  <code>system.prompts.background</code>
                </span>
                <span class="maint-prompt-task-state" data-state="default"><i aria-hidden="true"></i><small>默认</small></span>
              </button>
              <button type="button" class="maint-prompt-task" data-system-prompt="knowledge">
                <span class="maint-prompt-task-copy">
                  <strong>世界知识说明</strong>
                  <small>解释世界知识只是受控参考，可能过期或不完整，不能当作当前事实与授权来源。</small>
                  <code>system.prompts.knowledge</code>
                </span>
                <span class="maint-prompt-task-state" data-state="custom"><i aria-hidden="true"></i><small>已自定义</small></span>
              </button>
              <button type="button" class="maint-prompt-task" data-system-prompt="reply_style">
                <span class="maint-prompt-task-copy">
                  <strong>自然表达（超长键名测试）</strong>
                  <small>替换当前角色普通私聊和群聊的接话、篇幅与表达风格规则。</small>
                  <code>system.prompts.conversation_reply_style_extended_key_name</code>
                </span>
                <span class="maint-prompt-task-state" data-state="disabled"><i aria-hidden="true"></i><small>已停用</small></span>
              </button>
            </div>
          </div>
        </nav>
      </aside>
      <section class="maint-prompt-editor" id="sysPromptEditor">
        <div class="maint-prompt-editor-head">
          <div class="maint-prompt-task-identity">
            <div class="maint-prompt-task-meta"><span>背景资料规则</span><code>system.prompts.conversation_reply_style_extended_key_name</code></div>
            <h4>背景资料总则</h4>
            <p>所有背景块前的公共规则。</p>
          </div>
          <span class="maint-prompt-badge" data-state="disabled"><span>已停用</span></span>
        </div>
        <label class="maint-prompt-field">
          <span><strong>按场景预览（角色实况）</strong><small>标注注入位置、触发条件与来源设置，点击段落直接跳往对应配置</small></span>
          <textarea rows="4">示例内容</textarea>
        </label>
      </section>
    </div>
  </section>

  <!-- L4 ecosystem card mobile touch target -->
  <div class="qs-exp-dialog" style="padding:12px;max-width:100%">
    <div class="qs-exp-eco-list">
      <div class="qs-exp-eco-item">
        <div class="qs-exp-eco-info">
          <strong>桌面日程小组件</strong>
          <p>在安卓桌面上直接看到角色今日安排。</p>
        </div>
        <button type="button" class="qs-exp-eco-jump">复制关键词</button>
      </div>
    </div>
  </div>

  <!-- Poke 2x2 symmetric grid -->
  <section class="host-options-card" style="padding:12px">
    <div class="host-options-metrics-grid is-two-col" id="pokeGrid">
      <div class="host-options-metric"><span>今日次数</span><input type="number" value="3"></div>
      <div class="host-options-metric"><span>最短间隔</span><input type="number" value="45"></div>
      <div class="host-options-metric"><span>触发概率</span><input type="number" value="0.25"></div>
      <div class="host-options-metric"><span>静音时段</span><input type="text" value="23:00-07:00"></div>
    </div>
  </section>
</body>
</html>`;

  const browser = await chromium.launch({
    headless: true,
    ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
    args: ["--disable-dev-shm-usage"],
  });
  try {
    for (const vp of [
      { name: "desktop", width: 1440, height: 900 },
      { name: "tablet", width: 820, height: 1180 },
      { name: "mobile-390", width: 390, height: 844 },
    ]) {
      const page = await browser.newPage({ viewport: { width: vp.width, height: vp.height } });
      await page.setContent(htmlDoc, { waitUntil: "load" });
      const metrics = await page.evaluate(() => {
        const rect = el => {
          const r = el.getBoundingClientRect();
          return { x: r.x, y: r.y, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
        };
        const overlapArea = (a, b) => {
          const w = Math.max(0, Math.min(a.right, b.right) - Math.max(a.x, b.x));
          const h = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.y, b.y));
          return w * h;
        };
        const scene = rect(document.getElementById("stageScene"));
        const role = rect(document.getElementById("stageRole"));
        const overlay = rect(document.querySelector(".stage-overlay"));
        const navLinks = Array.from(document.querySelectorAll("#shellNav .shell-nav-link")).map(rect);
        const promptGroup = document.getElementById("sysPromptGroupItems");
        const promptGroupRect = rect(promptGroup);
        const promptCards = Array.from(promptGroup.querySelectorAll(".maint-prompt-task")).map(el => ({
          ...rect(el),
          codeRight: rect(el.querySelector("code")).right,
        }));
        const promptEditor = document.getElementById("sysPromptEditor");
        const ecoBtn = rect(document.querySelector(".qs-exp-eco-jump"));
        const pokeCells = Array.from(document.querySelectorAll("#pokeGrid .host-options-metric")).map(rect);
        const helpBtn = document.querySelector(".rail-foot .help-entry");
        const searchBtn = document.querySelector("#searchButton");
        const helpIcon = helpBtn.querySelector("svg");
        const searchIcon = searchBtn.querySelector("svg");
        const helpStyle = getComputedStyle(helpBtn);
        const helpMetrics = {
          justifyContent: helpStyle.justifyContent,
          flexDirection: helpStyle.flexDirection,
          iconXDiff: Math.abs(helpIcon.getBoundingClientRect().x - searchIcon.getBoundingClientRect().x),
          heightDiff: Math.abs(helpBtn.getBoundingClientRect().height - searchBtn.getBoundingClientRect().height),
        };
        const shell = document.getElementById("homeShell");
        shell.setAttribute("data-rail", "expanded");
        const expandedStyle = getComputedStyle(helpBtn);
        const searchExpandedStyle = getComputedStyle(searchBtn);
        const helpExpandedMetrics = {
          justifyContent: expandedStyle.justifyContent,
          searchJustifyContent: searchExpandedStyle.justifyContent,
          iconXDiff: Math.abs(helpIcon.getBoundingClientRect().x - searchIcon.getBoundingClientRect().x),
          heightDiff: Math.abs(helpBtn.getBoundingClientRect().height - searchBtn.getBoundingClientRect().height),
        };
        shell.removeAttribute("data-rail");
        return {
          overlap: overlapArea(role, overlay),
          roleRightOverflow: Math.max(0, role.right - scene.right),
          overlayRightOverflow: Math.max(0, overlay.right - scene.right),
          navHeightDiff: Math.max(...navLinks.map(n => n.height)) - Math.min(...navLinks.map(n => n.height)),
          promptCardWidth: promptCards[0].width,
          promptCards,
          promptGroupRect,
          promptGroupOverflowX: promptGroup.scrollWidth - promptGroup.clientWidth,
          promptEditorOverflowX: promptEditor.scrollWidth - promptEditor.clientWidth,
          ecoBtnHeight: ecoBtn.height,
          ecoBtnRightOverflow: Math.max(0, ecoBtn.right - window.innerWidth),
          pokeColXs: [...new Set(pokeCells.map(c => Math.round(c.x)))],
          helpMetrics,
          helpExpandedMetrics,
          docOverflowX: document.documentElement.scrollWidth - window.innerWidth,
        };
      });
      assert.equal(metrics.overlap, 0, `[${vp.name}] #stageRole & .stage-overlay must have 0 px² overlap`);
      assert.ok(metrics.roleRightOverflow <= 1, `[${vp.name}] #stageRole must not overflow .room-stage (got ${metrics.roleRightOverflow})`);
      assert.ok(metrics.overlayRightOverflow <= 1, `[${vp.name}] .stage-overlay must not overflow .room-stage (got ${metrics.overlayRightOverflow})`);
      assert.ok(metrics.navHeightDiff <= 1.5, `[${vp.name}] .shell-cep-badge must not warp .shell-nav-link height (diff=${metrics.navHeightDiff})`);
      assert.ok(metrics.docOverflowX <= 1, `[${vp.name}] document must have 0 horizontal overflow (got ${metrics.docOverflowX})`);
      assert.ok(metrics.promptEditorOverflowX <= 1, `[${vp.name}] .maint-prompt-editor must have 0 horizontal overflow (got ${metrics.promptEditorOverflowX})`);
      if (vp.name === "mobile-390") {
        assert.ok(metrics.promptGroupOverflowX <= 1, `[mobile-390] .maint-prompt-group-items must have 0 horizontal scroll/clipping (got ${metrics.promptGroupOverflowX})`);
        assert.ok(metrics.promptCardWidth >= 240, `[mobile-390] .maint-prompt-task card width (${metrics.promptCardWidth}px) must span single column cleanly`);
        for (let i = 0; i < metrics.promptCards.length; i += 1) {
          const card = metrics.promptCards[i];
          assert.ok(card.right <= metrics.promptGroupRect.right + 1, `[mobile-390] card #${i} right (${card.right}) must not clip past group right (${metrics.promptGroupRect.right})`);
          assert.ok(card.right <= vp.width + 1, `[mobile-390] card #${i} right (${card.right}) must fit inside viewport (${vp.width})`);
          assert.ok(card.codeRight <= card.right + 1, `[mobile-390] card #${i} code (${card.codeRight}) must wrap inside card (${card.right})`);
          if (i > 0) {
            const prev = metrics.promptCards[i - 1];
            assert.ok(Math.abs(card.x - prev.x) <= 1, `[mobile-390] card #${i} must stack in single column (x=${card.x} vs prev=${prev.x})`);
            assert.ok(card.y >= prev.bottom - 1, `[mobile-390] card #${i} must stack below card #${i - 1} (y=${card.y} vs prev.bottom=${prev.bottom})`);
          }
        }
        assert.ok(metrics.ecoBtnHeight >= 44, `[mobile-390] .qs-exp-eco-jump touch height (${metrics.ecoBtnHeight}px) must be >= 44px`);
        assert.ok(metrics.ecoBtnRightOverflow <= 1, `[mobile-390] .qs-exp-eco-jump must not overflow viewport`);
      }
      if (vp.name === "desktop") {
        assert.equal(metrics.pokeColXs.length, 2, `[desktop] .host-options-metrics-grid.is-two-col must render 2 symmetric columns`);
        assert.notEqual(metrics.helpMetrics.justifyContent, "center", "[desktop] .help-entry must be left-aligned like sibling rail-foot nav links");
        assert.ok(metrics.helpMetrics.iconXDiff <= 0.5, `[desktop] .help-entry icon left axis must align with #searchButton (diff=${metrics.helpMetrics.iconXDiff}px)`);
        assert.ok(metrics.helpMetrics.heightDiff <= 1, `[desktop] .help-entry row height must match #searchButton (diff=${metrics.helpMetrics.heightDiff}px)`);
      }
      if (vp.name === "tablet") {
        assert.equal(metrics.helpMetrics.justifyContent, "center", "[tablet collapsed] .help-entry must remain centered");
        assert.equal(metrics.helpMetrics.flexDirection, "column", "[tablet collapsed] .help-entry must stack icon+label");
        assert.notEqual(metrics.helpExpandedMetrics.justifyContent, "center", "[tablet expanded] .help-entry must not be centered");
        assert.equal(
          metrics.helpExpandedMetrics.justifyContent,
          metrics.helpExpandedMetrics.searchJustifyContent,
          "[tablet expanded] .help-entry must match #searchButton justify-content"
        );
        assert.ok(metrics.helpExpandedMetrics.iconXDiff <= 0.5, `[tablet expanded] .help-entry icon axis must align with #searchButton (diff=${metrics.helpExpandedMetrics.iconXDiff}px)`);
        assert.ok(metrics.helpExpandedMetrics.heightDiff <= 1, `[tablet expanded] .help-entry height must match #searchButton (diff=${metrics.helpExpandedMetrics.heightDiff}px)`);
      }
      if (vp.name === "mobile-390") {
        assert.equal(metrics.helpMetrics.justifyContent, "center", "[mobile-390] .help-entry must remain centered in mobile rail footer");
      }
      await page.close();
    }
  } finally {
    await browser.close();
  }
});
