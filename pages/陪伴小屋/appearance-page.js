/* 外观与设置。
 *
 * 主题、密度、圆角、字号、动效先写到 :root 的 data-* 属性并立即生效，
 * 真实色源是 tokens.css 的六套色板与 product-page.js 的 setAppearance()。
 * 页面运行在 AstrBot 的 opaque-origin iframe 里，localStorage 不可用，
 * 所以 product-page.js 会通过桥接 API 把偏好按 Dashboard 账号保存。
 * 这一页仍然**不能**用「读取 → 草稿 → 保存」那套规格——它的正确形状是
 * 「改一下，立刻看到」：没有保存按钮，没有未保存草稿。这一点是刻意的，
 * 把即时生效的东西做成两步会让人以为还需要再点一次。
 *
 * 与 app.js 里那份旧内联面板的关系：旧面板按「一组一行的选项列表」排版，
 * 六个主题平铺成两列，选了之后除了色卡上的小方块变色，屏幕上没有任何
 * 别的反馈——密度、圆角、字号三项更是完全看不到效果，只能选中后去别处
 * 看整页变没变。这一页把它重做成「预览窗 + 控件」，四个维度都作用在同一块
 * 样板上，改一下就能看见。
 */
"use strict";
window.CompanionAppearancePage = (() => {
  const catalog = () => window.CompanionTheme;
  const product = () => window.CompanionProduct;

  /* 六个主题、四组维度。分组来自 theme.js 的 mode（明/暗），
     与色板本身的注释一致：浅色四套按一天的光线顺序，深色两套按陈设风格。 */
  const LIGHT_ORDER = ["dawn", "courtyard", "dusk", "contrast"];
  const DARK_ORDER = ["night", "walnut"];

  const DIMENSIONS = [
    ["density", "显示密度", [["compact", "紧凑"], ["standard", "标准"], ["roomy", "宽松"]],
     "改变卡片内边距与区块之间的距离，字号不动。"],
    ["radius", "圆角", [["sharp", "方正"], ["standard", "标准"], ["round", "圆润"]],
     "卡片、按钮与输入框的边角。方正适合信息密集，圆润更柔和。"],
    ["typeScale", "字号", [["s", "小"], ["m", "标准"], ["l", "大"], ["xl", "特大"]],
     "整体缩放正文与说明文字。与密度相乘，所以「字号调小 + 宽松排版」也是对的。"],
    ["motion", "动效", [["full", "完整"], ["low", "减弱"], ["off", "关闭"]],
     "减弱只缩短时长，关闭还会停掉入场与循环动画。"],
  ];

  /* 预览窗展示一段完整的工作区结构，让表面、排版与控件状态一起参与主题比较。 */
  const PREVIEW = `
    <div class="apv-shell" aria-hidden="true">
      <aside class="apv-rail">
        <div class="apv-brand"><span class="apv-brand-mark">屋</span><strong>陪伴小屋</strong></div>
        <span class="apv-nav active">今日空间</span>
        <span class="apv-nav">状态记录</span>
        <span class="apv-nav">事实与经历</span>
        <span class="apv-nav-rule"></span>
        <span class="apv-nav">外观设置</span>
      </aside>
      <div class="apv-main">
        <div class="apv-topbar"><span>小屋 / 今日</span><span>显示主题示例</span></div>
        <div class="apv-content">
          <div class="apv-heading">
            <span><small>星期四 · 慢一点也没关系</small><strong>今天的生活</strong></span>
            <span class="apv-tag">状态平稳</span>
          </div>
          <div class="apv-card">
            <div class="apv-head">
              <span class="apv-dot"></span>
              <strong>此刻的感受</strong>
              <span class="apv-status">刚刚记录</span>
            </div>
            <p class="apv-line">午后的光落在窗边，适合喝杯茶、读一会儿书。</p>
            <div class="apv-row">
              <span class="apv-chip">核心记忆</span>
              <span class="apv-chip quiet">来源可追溯</span>
            </div>
            <div class="apv-actions">
              <button type="button" class="button small" tabindex="-1">查看详情</button>
              <button type="button" class="button small primary" tabindex="-1">记下一刻</button>
            </div>
          </div>
          <div class="apv-card apv-task-card">
            <div class="apv-head">
              <span class="apv-dot"></span>
              <strong>今天的三件事</strong>
              <span class="apv-status">1 / 3 已完成</span>
            </div>
            <div class="apv-row"><span class="apv-chip">散步 30 分钟</span><span class="apv-chip quiet">已完成</span></div>
            <div class="apv-row"><span class="apv-chip">采购周末食材</span><span class="apv-chip quiet">待确认</span></div>
          </div>
          <div class="apv-card apv-record-card">
            <div class="apv-head">
              <span class="apv-dot"></span>
              <strong>最近的记录</strong>
              <span class="apv-status">今天 · 2 条</span>
            </div>
            <ul class="apv-record-list">
              <li><time>09:20</time><span>在阳台给薄荷浇了水，晒了会儿太阳</span></li>
              <li><time>13:05</time><span>午饭后散步 30 分钟，路过花店</span></li>
            </ul>
          </div>
          <div class="apv-field">
            <label>留一句给小屋</label>
            <input type="text" value="今晚早点休息" readonly tabindex="-1">
          </div>
        </div>
      </div>
    </div>
  `;

  let root = null, state = null, version = 0, unsubBrandIcon = null, unsubExperience = null, onConfigTierEvent = null;

  const esc = value => String(value ?? "").replace(/[&<>"']/g,
    ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));

  function blank() {
    return { ready: false, theme: "courtyard", density: "standard", radius: "standard",
             typeScale: "m", motion: "full", followLight: false, largeText: false,
             liteRoom3D: false, simplePrivate: false, simplePrivateShowGroup: false, railHidden: [], railOrder: {},
             systemReduced: false, memoryCompanionHintDismissed: false, notice: "" };
  }

  /* 读当前外观。product 还没就绪时（宿主注入比页面脚本晚）用默认值，
     并在挂载时补一次读取——不能因此整页空白。 */
  function read() {
    const next = blank();
    const api = product();
    const current = api && typeof api.appearance === "function" ? api.appearance() : null;
    if (current && typeof current === "object") Object.assign(next, {
      theme: current.theme || next.theme, density: current.density || next.density,
      radius: current.radius || next.radius, typeScale: current.typeScale || next.typeScale,
      motion: current.motion || next.motion });
    if (api && typeof api.followLight === "function") next.followLight = !!api.followLight();
    next.simplePrivate = api?.viewMode?.() === "simple_private";
    next.simplePrivateShowGroup = api?.simplePrivateShowGroup?.() === true;
    next.largeText = !!window.CompanionDisplayPreferences?.largeText?.();
    next.liteRoom3D = !!(
      typeof window.CompanionDisplayPreferences?.liteRoom3D === "function"
        ? window.CompanionDisplayPreferences.liteRoom3D()
        : (typeof document !== "undefined" && document.documentElement?.dataset?.performanceMode === "lite")
    );
    next.systemReduced = !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    /* 左栏布局由外壳持有（CompanionDisplayPreferences.railLayout）。旧版外壳没有
       这个 API 时留空数组/空对象，下方区块按「全部显示、内建顺序」渲染。 */
    const layout = typeof window.CompanionDisplayPreferences?.railLayout === "function"
      ? window.CompanionDisplayPreferences.railLayout() : null;
    if (layout && typeof layout === "object") {
      next.railHidden = Array.isArray(layout.hidden) ? layout.hidden.filter(id => typeof id === "string") : [];
      next.railOrder = layout.order && typeof layout.order === "object" ? { ...layout.order } : {};
    }
    const hintState = window.CompanionMemoryCompanionHint?.current?.();
    if (hintState && typeof hintState.hint_dismissed === "boolean") {
      next.memoryCompanionHintDismissed = hintState.hint_dismissed;
    }
    next.ready = !!current;
    return next;
  }

  /* 生效中的主题可能是色板里的任意一套；theme.js 负责把旧名字与坏值收敛。 */
  const themeInfo = id => (catalog()?.THEMES || []).find(item => item.id === id) || null;
  const themeLabel = id => themeInfo(id)?.label || id;

  function themeCard(item) {
    const active = state.theme === item.id;
    /* 色卡里的颜色不传内联色值：给预览元素带上 data-theme，
       tokens.css 的 [data-theme=...] 生效范围选择器就会把那套色板的真实令牌
       喂给它。于是「色卡里画出来的」就是「选中后真实的」，
       不需要另抄一份色值——抄一份就会在两处之间漂移。 */
    return `<button type="button" class="ap-theme${active ? " active" : ""}"
      data-ap-theme="${esc(item.id)}" aria-pressed="${active}">
      <span class="ap-theme-swatch" data-theme="${esc(item.id)}" aria-hidden="true">
        <i class="ap-sw-bar"></i><i class="ap-sw-panel"></i><i class="ap-sw-line"></i><i class="ap-sw-line short"></i>
        <i class="ap-sw-dot"></i>
      </span>
      <span class="ap-theme-copy"><strong>${esc(item.label)}</strong><small>${esc(item.note)}</small></span>
      <span class="ap-theme-meta"><span class="ap-theme-current">当前</span></span>
    </button>`;
  }

  function themeSection() {
    const themes = catalog()?.THEMES || [];
    const group = (label, note, ids) => {
      const items = ids.map(id => themes.find(item => item.id === id)).filter(Boolean);
      if (!items.length) return "";
      return `<div class="ap-theme-group"><div class="ap-group-label"><strong>${label} · ${items.length} 套</strong><small>${note}</small></div>
        <div class="ap-theme-grid">${items.map(themeCard).join("")}</div></div>`;
    };
    const lightCount = themes.filter(item => item.mode !== "dark").length;
    const darkCount = themes.filter(item => item.mode === "dark").length;
    return `<section class="ap-surface ap-theme-panel" aria-label="主题">
      <header class="ap-panel-head"><div class="ap-panel-title"><h2>主题</h2><p>色卡里的颜色就是主题令牌原色。</p></div>
        <span class="ap-count-badge">日间 ${lightCount} · 夜间 ${darkCount}</span></header>
      ${group("日间", "按一天的光线顺序", LIGHT_ORDER)}${group("夜间", "按陈设风格", DARK_ORDER)}
      <div class="ap-switch-row">
        <span><b>跟随小屋光照</b><small>小屋昼夜变化时自动切换主题。</small></span>
        <button type="button" class="ap-switch${state.followLight ? " on" : ""}" role="switch"
          aria-checked="${state.followLight}" data-ap-follow aria-label="跟随小屋光照"></button>
      </div>
    </section>`;
  }

  function dimensionSection() {
    return `<section class="ap-surface ap-dimension-panel" aria-label="显示维度">
      <header class="ap-panel-head"><div class="ap-panel-title"><h2>显示维度</h2>
        <p>改动后当前页面与上方预览同步更新。</p></div></header>
      <div class="ap-dimension-grid">
      ${DIMENSIONS.map(([name, label, options, hint]) => `
        <div class="ap-dim">
          <div class="ap-dim-copy"><b>${label}</b><small>${hint}</small></div>
          <div class="ap-seg" role="group" aria-label="${label}">
            ${options.map(([value, text]) => `<button type="button" data-ap-dim="${name}"
              data-ap-value="${value}" aria-pressed="${state[name] === value}"
              class="${state[name] === value ? "active" : ""}">${text}</button>`).join("")}
          </div>
        </div>`).join("")}
      </div>
    </section>`;
  }

  function assistSection() {
    return `<section class="ap-surface ap-assist-panel" aria-label="可读性">
      <header class="ap-panel-head"><div class="ap-panel-title"><h2>可读性</h2>
        <p>辅助说明文字；系统状态只读取，不在这里修改。</p></div></header>
      <div class="ap-assist-grid">
      <div class="ap-switch-row">
        <span><b>精简私聊视图</b><small>收起群聊、手机和高阶设置入口。可在这里切回完整视图。</small></span>
        <button type="button" class="ap-switch${state.simplePrivate ? " on" : ""}" role="switch"
          aria-checked="${state.simplePrivate}" data-ap-simple-private aria-label="精简私聊视图"></button>
      </div>
      <div class="ap-switch-row">
        <span><b>精简视图保留群聊总开关</b><small>开启精简私聊视图时，仍在左侧保留「决策（含群聊自主参与总开关）」与「群聊」入口。</small></span>
        <button type="button" class="ap-switch${state.simplePrivateShowGroup ? " on" : ""}" role="switch"
          aria-checked="${state.simplePrivateShowGroup}" data-ap-simple-private-group aria-label="精简视图保留群聊总开关"></button>
      </div>
      <div class="ap-switch-row">
        <span><b>放大辅助文字</b><small>放大说明与详情文字。</small></span>
        <button type="button" class="ap-switch${state.largeText ? " on" : ""}" role="switch"
          aria-checked="${state.largeText}" data-ap-large aria-label="放大辅助文字"></button>
      </div>
      <div class="ap-switch-row">
        <span><b>小屋角色动画</b><small>角色功能尚处于探索阶段，目前效果不佳。</small></span>
        <button type="button" class="button small" data-room-animation>角色工作台</button>
      </div>
      <div class="ap-switch-row">
        <span><b>关闭 3D 小屋场景渲染（仅保留轻量文字入口）</b><small>仅在当前浏览器关闭首页 3D 画布，全部设置页与管理接口照常可用，随时可恢复、无需重载插件。</small></span>
        <button type="button" class="ap-switch${state.liteRoom3D ? " on" : ""}" role="switch"
          aria-checked="${state.liteRoom3D}" data-ap-lite-3d aria-label="关闭 3D 小屋场景渲染（仅保留轻量文字入口）"></button>
      </div>
      <div class="ap-switch-row">
        <span><b>可选模块</b><small>下载、更新或移除角色动画工作台和 MiSans 字体。</small></span>
        <button type="button" class="button small" data-ap-modules>管理模块</button>
      </div>
      <div class="ap-switch-row static">
        <span><b>尊重系统减少动态效果</b><small>与动效设置取更严格的一项。</small></span>
        <span class="ap-pill${state.systemReduced ? " on" : ""}">${state.systemReduced ? "系统已开启" : "系统未开启"}</span>
      </div>
      </div>
    </section>`;
  }

  function countHiddenRailSections() {
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return 0;
    const nav = document.getElementById("shellNav");
    if (!nav || typeof nav.querySelectorAll !== "function") return 0;
    return nav.querySelectorAll("[data-shell-section][hidden]").length;
  }

  function configTierBarMarkup() {
    const tiers = window.CompanionConfigTiers;
    if (!tiers || typeof tiers.renderTierBar !== "function") return "";
    const dirtyCount = typeof tiers.collectDirtyCount === "function" ? tiers.collectDirtyCount() : 0;
    return tiers.renderTierBar({
      activeSection: "appearance",
      dirtyCount,
      hiddenNavCount: countHiddenRailSections(),
      showCoreHub: true,
    });
  }

  function configTierSection() {
    const markup = configTierBarMarkup();
    return `<section class="ap-surface ap-config-tier-panel" aria-label="配置视图"${markup ? "" : " hidden"}>
      <header class="ap-panel-head"><div class="ap-panel-title"><h2>配置视图层级</h2>
        <p>按使用深度控制左侧导航与各配置页的参数展示密度；你修改过的设置始终自动保留可见。</p></div>
        <span class="ap-count-badge">全站即时生效</span></header>
      <div class="ap-config-tier-slot" data-ap-config-tier-slot>${markup}</div>
    </section>`;
  }

  function hydrateConfigTierIcons(scope) {
    if (!scope || typeof scope.querySelectorAll !== "function") return;
    const nodes = scope.querySelectorAll("[data-lucide]");
    if (nodes && nodes.length && typeof window.lucide?.createIcons === "function") {
      window.lucide.createIcons({ nodes: [...nodes], attrs: { "aria-hidden": "true" } });
    }
  }

  function captureConfigTierFocus(slot) {
    if (typeof document === "undefined" || !slot || typeof slot.contains !== "function") return "";
    const active = document.activeElement;
    if (!active || !slot.contains(active)) return "";
    if (active.dataset?.cfgTier) return `[data-cfg-tier="${active.dataset.cfgTier}"]`;
    if (active.hasAttribute?.("data-cfg-core-hub-toggle")) return "[data-cfg-core-hub-toggle]";
    if (active.hasAttribute?.("data-cfg-tier-clear-penetration")) return "[data-cfg-tier-clear-penetration]";
    if (active.dataset?.cfgCoreJump) return `[data-cfg-core-jump="${active.dataset.cfgCoreJump}"]`;
    return "";
  }

  function syncConfigTierSlot() {
    if (!root) return;
    const slot = root.querySelector?.("[data-ap-config-tier-slot]");
    if (!slot) return;
    const focusSelector = captureConfigTierFocus(slot);
    const markup = configTierBarMarkup();
    const panel = slot.closest?.(".ap-config-tier-panel");
    if (panel) panel.hidden = !markup;
    /* 原地覆盖独立槽位 innerHTML，确保外观与设置页内 [data-cfg-tier-shell] 严格恒为 1 份。 */
    slot.innerHTML = markup;
    hydrateConfigTierIcons(slot);
    if (focusSelector && typeof slot.querySelector === "function") {
      slot.querySelector(focusSelector)?.focus?.({ preventScroll: true });
    }
  }

  function countHiddenRailSections() {
    if (typeof document === "undefined" || typeof document.getElementById !== "function") return 0;
    const nav = document.getElementById("shellNav");
    if (!nav || typeof nav.querySelectorAll !== "function") return 0;
    return nav.querySelectorAll("[data-shell-section][hidden]").length;
  }

  function configTierBarMarkup() {
    const tiers = window.CompanionConfigTiers;
    if (!tiers || typeof tiers.renderTierBar !== "function") return "";
    const dirtyCount = typeof tiers.collectDirtyCount === "function" ? tiers.collectDirtyCount() : 0;
    return tiers.renderTierBar({
      activeSection: "appearance",
      dirtyCount,
      hiddenNavCount: countHiddenRailSections(),
      showCoreHub: true,
    });
  }

  function configTierSection() {
    const markup = configTierBarMarkup();
    return `<section class="ap-surface ap-config-tier-panel" aria-label="配置视图"${markup ? "" : " hidden"}>
      <header class="ap-panel-head"><div class="ap-panel-title"><h2>配置视图层级</h2>
        <p>按使用深度控制左侧导航与各配置页的参数展示密度；你修改过的设置始终自动保留可见。</p></div>
        <span class="ap-count-badge">全站即时生效</span></header>
      <div class="ap-config-tier-slot" data-ap-config-tier-slot>${markup}</div>
    </section>`;
  }

  function hydrateConfigTierIcons(scope) {
    if (!scope || typeof scope.querySelectorAll !== "function") return;
    const nodes = scope.querySelectorAll("[data-lucide]");
    if (nodes && nodes.length && typeof window.lucide?.createIcons === "function") {
      window.lucide.createIcons({ nodes: [...nodes], attrs: { "aria-hidden": "true" } });
    }
  }

  function captureConfigTierFocus(slot) {
    if (typeof document === "undefined" || !slot || typeof slot.contains !== "function") return "";
    const active = document.activeElement;
    if (!active || !slot.contains(active)) return "";
    if (active.dataset?.cfgTier) return `[data-cfg-tier="${active.dataset.cfgTier}"]`;
    if (active.hasAttribute?.("data-cfg-core-hub-toggle")) return "[data-cfg-core-hub-toggle]";
    if (active.hasAttribute?.("data-cfg-tier-clear-penetration")) return "[data-cfg-tier-clear-penetration]";
    if (active.dataset?.cfgCoreJump) return `[data-cfg-core-jump="${active.dataset.cfgCoreJump}"]`;
    return "";
  }

  function syncConfigTierSlot() {
    if (!root) return;
    const slot = root.querySelector?.("[data-ap-config-tier-slot]");
    if (!slot) return;
    const focusSelector = captureConfigTierFocus(slot);
    const markup = configTierBarMarkup();
    const panel = slot.closest?.(".ap-config-tier-panel");
    if (panel) panel.hidden = !markup;
    slot.innerHTML = markup;
    hydrateConfigTierIcons(slot);
    if (focusSelector && typeof slot.querySelector === "function") {
      slot.querySelector(focusSelector)?.focus?.({ preventScroll: true });
    }
  }

  function onKeydown(event) {
    if (event.key !== " " && event.key !== "Enter") return;
    const switcher = event.target.closest?.("[data-ap-follow],[data-ap-large],[data-ap-hint]");
    if (!switcher) return;
    event.preventDefault();
    switcher.click();
  }

  function hintsSection() {
    const showHint = !state.memoryCompanionHintDismissed;
    return `<div class="ap-surface ap-guidance-panel" aria-label="导览与提醒">
      <div class="ap-assist-grid">
      <div class="ap-switch-row static">
        <span><b>新手交互导览</b>
          <small>30 秒高光带你熟悉陪伴小屋、全局搜索与三层配置范围。</small></span>
        <button type="button" class="button small" data-ap-start-tour>重新观看导览</button>
      </div>
      <div class="ap-switch-row">
        <span><b>显示「我会牢牢记住你」记忆搭档安装提醒</b>
          <small>未安装或未启用配合记忆插件时，在陪伴小屋首页顶部提醒你补齐长期记忆。</small></span>
        <button type="button" class="ap-switch${showHint ? " on" : ""}" role="switch"
          aria-checked="${showHint}" data-ap-hint="memoryCompanion" aria-label="显示「我会牢牢记住你」记忆搭档安装提醒"></button>
      </div>
      </div>
    </div>`;
  }

  function previewSection() {
    /* 预览窗是这一页的核心：四个维度都作用在它身上。
       它按当前设置渲染内外两套属性，所以「改了会怎样」当场可见，
       不必切出去看整页变没变。 */
    return `<section class="ap-surface ap-preview-panel" aria-label="预览">
      <header class="ap-panel-head"><div class="ap-panel-title"><h2>预览</h2>
        <p>五个维度作用在这块样板上，结构为示意，不是真实数据。</p></div>
        <span class="ap-preview-badge">按当前设置渲染</span></header>
      <div class="ap-preview" data-theme="${esc(state.theme)}"
        data-density="${esc(state.density)}" data-radius="${esc(state.radius)}"
        data-type-scale="${esc(state.typeScale)}" data-motion="${esc(state.motion)}">
        <div class="ap-preview-inner">${PREVIEW}</div>
      </div>
      <p class="ap-preview-note">
        当前：<b>${esc(themeLabel(state.theme))}</b> · ${esc(dimText("density"))} · ${esc(dimText("radius"))}
        · ${esc(dimText("typeScale"))} · ${esc(dimText("motion"))}${state.largeText ? " · 辅助文字已放大" : ""}
      </p>
    </section>`;
  }

  function dimText(name) {
    const spec = DIMENSIONS.find(([key]) => key === name);
    if (!spec) return "";
    const found = spec[2].find(([value]) => value === state[name]);
    return found ? `${spec[1]}：${found[1]}` : "";
  }

  function brandIconRow() {
    const api = window.CompanionBrandIcon;
    const info = api?.state?.() || { loaded: true, hydratedFromCache: false, custom: false, updated_at: "", size: 0, data_url: "" };
    const isColdLoading = Boolean(api && !info.loaded && !info.hydratedFromCache && !info.custom);
    const hasCustom = Boolean(info.custom && info.data_url);
    const thumbClass = hasCustom ? " has-custom" : isColdLoading ? " is-brand-loading" : "";
    const thumbHtml = hasCustom
      ? `<img src="${esc(info.data_url)}" alt="当前自定义图标">`
      : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>';
    const updatedText = hasCustom && info.updated_at && typeof api?.formatLocalTime === "function"
      ? ` · 更新于 ${api.formatLocalTime(info.updated_at)}` : "";
    const sizeText = hasCustom && info.size && typeof api?.formatSize === "function"
      ? ` · ${api.formatSize(info.size)}` : "";
    const desc = hasCustom
      ? `已启用自定义品牌图标${updatedText}${sizeText}；也可以直接点击左上角图标更换。`
      : isColdLoading
        ? "正在读取已保存的品牌图标状态…"
        : "当前使用默认陪伴小屋图标；支持上传 PNG / JPG / WebP / GIF 并自由平移缩放裁剪。";
    return `<div class="ap-brand-row" id="apBrandIconCard" data-ap-brand-card>
      <div class="ap-brand-row-lead">
        <span class="ap-brand-thumb${thumbClass}" aria-hidden="true">${thumbHtml}</span>
        <span class="ap-brand-copy"><b>自定义左上角图标</b><small>${esc(desc)}</small></span>
      </div>
      <div class="ap-brand-actions">
        <button type="button" class="button small primary" data-ap-brand-icon>${hasCustom ? "更换图标" : "自定义图标"}</button>
        ${hasCustom ? '<button type="button" class="button small" data-ap-brand-icon-reset>恢复默认</button>' : ""}
      </div>
    </div>`;
  }

  /* 左栏导航的自定义：逐项显示/隐藏 + 组内上下移。
     顺序与隐藏都只存「偏离」——用户没动过的项按内建顺序排在后面、默认可见，
     所以以后再新增一个导航项，不会被旧配置吞掉。
     面板列出全部项（含已隐藏的），否则用户就没有地方把它们改回来。 */
  function railSection() {
    const shell = window.CompanionShell;
    const catalog = typeof shell?.railCatalog === "function"
      ? shell.railCatalog({ order: state.railOrder }) : [];
    const anchors = new Set(shell?.RAIL_ANCHORS || []);
    const hidden = new Set(state.railHidden);
    const groups = catalog.map(group => {
      const shown = group.items.filter(item => !hidden.has(item.id)).length;
      const rows = group.items.map((item, index) => {
        const isHidden = hidden.has(item.id);
        const locked = anchors.has(item.id);
        /* 锚点项不渲染开关：禁用态的开关会显示成「关」，看起来像已被隐藏。 */
        const control = locked
          ? `<span class="ap-rail-locked" title="这一项不能隐藏">固定</span>`
          : `<button type="button" class="ap-switch${isHidden ? "" : " on"}" role="switch"
              aria-checked="${String(!isHidden)}" data-ap-rail-toggle="${esc(item.id)}"
              aria-label="${isHidden ? "显示" : "隐藏"}${esc(item.label)}"></button>`;
        return `<div class="ap-rail-row${isHidden ? " is-hidden" : ""}" data-ap-rail-row="${esc(item.id)}">
          <span class="ap-rail-label">${esc(item.label)}</span>
          <span class="ap-rail-move">
            <button type="button" class="ap-rail-step" data-ap-rail-move="up" data-ap-rail-item="${esc(item.id)}"
              aria-label="上移${esc(item.label)}"${index === 0 ? " disabled" : ""}>↑</button>
            <button type="button" class="ap-rail-step" data-ap-rail-move="down" data-ap-rail-item="${esc(item.id)}"
              aria-label="下移${esc(item.label)}"${index === group.items.length - 1 ? " disabled" : ""}>↓</button>
          </span>
          ${control}
        </div>`;
      }).join("");
      return `<div class="ap-rail-group" data-ap-rail-group="${esc(group.id)}">
        <div class="ap-rail-head"><b>${esc(group.label)}</b>
          <span class="ap-rail-count">${shown} / ${group.items.length}</span></div>
        ${rows}
      </div>`;
    }).join("");
    return `<section class="ap-surface ap-rail-panel" aria-label="左栏导航">
      <header class="ap-panel-head"><div class="ap-panel-title"><h2>左栏导航</h2>
        <p>只改左栏的显示与顺序；被隐藏的页面仍可从搜索或「全部功能」打开。</p></div>
        <button type="button" class="button small" data-ap-rail-reset>恢复默认</button></header>
      <div class="ap-rail-groups">${groups || `<p class="ap-rail-empty" role="status">导航目录还没读取到，稍后重试。</p>`}</div>
    </section>`;
  }

  /* 布局写回外壳：外壳持有真源、负责落盘，并在变化时重绘左栏。 */
  function applyRailLayout(hidden, order) {
    const preferences = window.CompanionDisplayPreferences;
    const applied = typeof preferences?.setRailLayout === "function"
      ? preferences.setRailLayout({ hidden, order })
      : { hidden, order };
    state.railHidden = Array.isArray(applied?.hidden) ? applied.hidden.slice() : hidden.slice();
    state.railOrder = applied?.order && typeof applied.order === "object" ? { ...applied.order } : { ...order };
    render();
  }

  function applyRailHidden(id, hide) {
    if (!id) return;
    const hidden = state.railHidden.filter(item => item !== id);
    if (hide) hidden.push(id);
    applyRailLayout(hidden, state.railOrder);
  }

  /* 上下移：先把当前顺序整组落成显式顺序，再交换相邻两项——
     这样第一次点「上移」也能落到确定位置，而不是只存一条相对偏离。 */
  function applyRailMove(id, direction) {
    if (!id || (direction !== "up" && direction !== "down")) return;
    const shell = window.CompanionShell;
    const catalog = typeof shell?.railCatalog === "function"
      ? shell.railCatalog({ order: state.railOrder }) : [];
    const group = catalog.find(entry => entry.items.some(item => item.id === id));
    if (!group) return;
    const ids = group.items.map(item => item.id);
    const index = ids.indexOf(id);
    const target = direction === "up" ? index - 1 : index + 1;
    if (index < 0 || target < 0 || target >= ids.length) return;
    [ids[index], ids[target]] = [ids[target], ids[index]];
    applyRailLayout(state.railHidden, { ...state.railOrder, [group.id]: ids });
  }

  function render() {
    if (!root) return;
    const ticket = version;
    if (!state) state = blank();
    root.innerHTML = `<div class="ap-page">
      <p class="ap-intro">这些偏好会按当前 Dashboard 账号保存到插件数据，点击后立即生效。主题、密度、圆角、字号与动效都会同步反映在下方预览中。</p>
      ${window.CompanionExperiencePresets?.renderCard({variant:"compact", surface:"appearance"}) || ""}
      <section class="ap-section" aria-labelledby="ap-section-preview-title">
        <header class="ap-section-head">
          <span class="ap-section-number">01</span>
          <span class="ap-section-copy"><h2 id="ap-section-preview-title">预览与主题</h2>
            <small>左窗按当前设置实时渲染工作区结构，右侧选主题后也会立即反映在左窗。</small></span>
          <span class="ap-section-badge">选一套 · 左窗即刻变</span>
        </header>
        <div class="ap-reset-row">
          <span><b>显示偏好</b><small>保存到当前账号 · 同一账号换设备也会同步</small></span>
          <button type="button" class="button small" data-ap-reset>恢复默认外观</button>
        </div>
        ${brandIconRow()}
        <div class="ap-top-grid">${previewSection()}${themeSection()}</div>
      </section>
      <section class="ap-section" aria-labelledby="ap-section-dimensions-title">
        <header class="ap-section-head">
          <span class="ap-section-number amber">02</span>
          <span class="ap-section-copy"><h2 id="ap-section-dimensions-title">显示维度与可读性</h2>
            <small>四个显示维度共同决定排版；可读性辅助项与配置视图层级让你自由掌控界面简洁度。</small></span>
          <span class="ap-section-badge amber">全部即时生效</span>
        </header>
        ${dimensionSection()}
        ${assistSection()}
        ${configTierSection()}
      </section>
      <section class="ap-section" aria-labelledby="ap-section-hints-title">
        <header class="ap-section-head">
          <span class="ap-section-number">03</span>
          <span class="ap-section-copy"><h2 id="ap-section-hints-title">提示与引导</h2>
            <small>随时重看新手交互导览，或管理可关闭的首页友好提醒。</small></span>
          <span class="ap-section-badge">按账号保存</span>
        </header>
        ${hintsSection()}
      </section>
      <section class="ap-section" aria-labelledby="ap-section-rail-title">
        <header class="ap-section-head">
          <span class="ap-section-number amber">04</span>
          <span class="ap-section-copy"><h2 id="ap-section-rail-title">左栏导航</h2>
            <small>隐藏不常用的入口、调整它们的先后；被隐藏的项仍可从搜索进入。</small></span>
          <span class="ap-section-badge amber">按账号保存</span>
        </header>
        ${railSection()}
      </section>
      <p class="ap-footer-note">主题、密度、圆角、字号、动效与辅助文字保存在当前 AstrBot 账号下；使用同一 Dashboard 账号登录其他设备时会同步。</p>
    </div>${state.notice ? `<div class="ap-notice" role="status">${esc(state.notice)}</div>` : ""}`;
    if (!ticket || ticket !== version) return;
    window.CompanionBrandIcon?.applyToDom?.();
    hydrateConfigTierIcons(root.querySelector?.("[data-ap-config-tier-slot]"));
  }

  /* 改一项：交给 product 落盘与广播，然后只更新受影响的部分。
     整页重渲染会打断主题叠化（覆层是整页快照，重排会让它盖在已经变过的
     内容上），所以主题切换只同步按下态，不重渲染。 */
  function apply(name, value) {
    const api = product();
    if (!api || typeof api.setAppearance !== "function") {
      state.notice = "页面连接尚未就绪，请稍后重新读取外观设置。";
      render();
      return;
    }
    const applied = api.setAppearance(name, value);
    state[name] = applied || value;
    if (name === "theme") {
      syncPressed("[data-ap-theme]", "apTheme", state.theme);
      refreshPreview();
      refreshSummary();
      return;
    }
    /* 非主题维度不触发叠化，可以整页重渲染保持一致性。 */
    render();
  }

  function syncPressed(selector, dataKey, active) {
    root.querySelectorAll(selector).forEach(node => {
      const on = node.dataset[dataKey] === active;
      node.classList.toggle("active", on);
      node.setAttribute("aria-pressed", String(on));
    });
  }

  /* 预览窗只换属性，不动 DOM 结构——重建会让输入框失焦、让过渡重新开始。 */
  function refreshPreview() {
    const box = root.querySelector(".ap-preview");
    if (box) box.dataset.theme = state.theme;
  }

  function refreshSummary() {
    const note = root.querySelector(".ap-preview-note");
    if (note) note.innerHTML = `当前：<b>${esc(themeLabel(state.theme))}</b> · `
      + `${esc(dimText("density"))} · ${esc(dimText("radius"))} · ${esc(dimText("typeScale"))} `
      + `· ${esc(dimText("motion"))}${state.largeText ? " · 辅助文字已放大" : ""}`;
  }

  function setSwitch(node, on) {
    node.classList.toggle("on", on);
    node.setAttribute("aria-checked", String(on));
  }

  /* 大字模式。它在外壳里实现为 body 上的一個类（见 app.js 的 state.largeText
     与 updateAppearance 的 classList.toggle('large-text')），不在 product 的
     外观维度里——那个维度只管主题与四个显示维度。
     设置通过外壳 API 落盘并同步全局样式。 */
  function toggleLargeText() {
    const preferences = window.CompanionDisplayPreferences;
    if (preferences && typeof preferences.setLargeText === "function") {
      state.largeText = !!preferences.setLargeText(!state.largeText);
      return true;
    }
    const node = document.querySelector("[data-display='largeText']");
    if (node) { node.click(); return true; }
    return true;
  }

  /* 由 app.js 在小屋光照换了主题之后调用（跟随光照那一跳）。
     保留节点、只重读——重挂会重建叠化覆层，看着像闪了一下。 */
  function refresh() {
    if (!root) return;
    const next = read();
    if (!next.ready) return;
    Object.assign(state, next);
    render();
  }

  function onClick(event) {
    if (window.CompanionExperiencePresets?.handleActionClick(event, {onRefresh: render})) return;
    const target = event.target;
    if (target && typeof target.closest === "function" && target.closest("[data-ap-config-tier-slot]")
        && window.CompanionConfigTiers?.handleTierInteraction?.(target)) {
      event.preventDefault?.();
      event.stopPropagation?.();
      return;
    }
    const brandBtn = target.closest("[data-ap-brand-icon]");
    if (brandBtn) { window.CompanionBrandIcon?.openModal?.(brandBtn); return; }
    if (target.closest("[data-ap-brand-icon-reset]")) { void window.CompanionBrandIcon?.resetToDefault?.(); return; }
    const theme = target.closest("[data-ap-theme]");
    if (theme) { apply("theme", theme.dataset.apTheme); return; }
    const dim = target.closest("[data-ap-dim]");
    if (dim) { apply(dim.dataset.apDim, dim.dataset.apValue); return; }
    if (target.closest("[data-ap-reset]")) {
      const api = product();
      if (!api || typeof api.resetAppearance !== "function") return;
      const restored = api.resetAppearance();
      Object.assign(state, restored);
      render();
      return;
    }
    const follow = target.closest("[data-ap-follow]");
    if (follow) {
      const api = product();
      if (!api || typeof api.setFollowLight !== "function") return;
      state.followLight = !!api.setFollowLight(!state.followLight);
      setSwitch(follow, state.followLight);
      return;
    }
    const privateView = target.closest("[data-ap-simple-private]");
    if (privateView) {
      product()?.setViewMode?.(state.simplePrivate ? "full" : "simple_private");
      syncViewMode();
      return;
    }
    const privateGroup = target.closest("[data-ap-simple-private-group]");
    if (privateGroup) {
      product()?.setSimplePrivateShowGroup?.(!state.simplePrivateShowGroup);
      syncViewMode();
      return;
    }
    if (target.closest("[data-ap-large]")) {
      /* 外壳持有该偏好，页面只同步它的值与开关状态。 */
      toggleLargeText();
      if (!window.CompanionDisplayPreferences?.setLargeText) state.largeText = !state.largeText;
      setSwitch(target.closest("[data-ap-large]"), state.largeText);
      refreshSummary();
      return;
    }
    if (target.closest("[data-ap-modules]")) {
      window.CompanionOptionalModules.open();
      return;
    }
    const lite3dSwitch = target.closest("[data-ap-lite-3d]");
    if (lite3dSwitch) {
      const next = !state.liteRoom3D;
      if (typeof window.CompanionDisplayPreferences?.setLiteRoom3D === "function") {
        state.liteRoom3D = !!window.CompanionDisplayPreferences.setLiteRoom3D(next);
      } else {
        state.liteRoom3D = next;
        if (typeof document !== "undefined" && document.documentElement?.dataset) {
          if (next) document.documentElement.dataset.performanceMode = "lite";
          else delete document.documentElement.dataset.performanceMode;
        }
      }
      setSwitch(lite3dSwitch, state.liteRoom3D);
      return;
    }
    const railToggle = target.closest("[data-ap-rail-toggle]");
    if (railToggle) {
      const railId = railToggle.dataset.apRailToggle;
      applyRailHidden(railId, !state.railHidden.includes(railId));
      return;
    }
    const railMove = target.closest("[data-ap-rail-move]");
    if (railMove) {
      applyRailMove(railMove.dataset.apRailItem, railMove.dataset.apRailMove);
      return;
    }
    if (target.closest("[data-ap-rail-reset]")) {
      applyRailLayout([], {});
      return;
    }
    if (target.closest("[data-ap-start-tour]")) {
      window.CompanionTour?.start?.(0);
      return;
    }
    const hintSwitch = target.closest("[data-ap-hint]");
    if (hintSwitch && hintSwitch.dataset.apHint === "memoryCompanion") {
      const nextDismissed = !state.memoryCompanionHintDismissed;
      const hintApi = window.CompanionMemoryCompanionHint;
      const api = product();
      const savePromise = typeof hintApi?.setDismissed === "function"
        ? hintApi.setDismissed(nextDismissed)
        : typeof api?.request === "function"
        ? api.request("POST", "page/hint-preferences", {key: "memoryCompanion", dismissed: nextDismissed})
          .then(res => Boolean(res?.dismissedHints?.memoryCompanion ?? nextDismissed))
        : null;
      if (!savePromise) {
        state.notice = "页面连接尚未就绪，请稍后重新读取提示偏好。";
        render();
        return;
      }
      state.memoryCompanionHintDismissed = nextDismissed;
      setSwitch(hintSwitch, !nextDismissed);
      void savePromise.then(saved => {
        if (!state) return;
        state.memoryCompanionHintDismissed = Boolean(saved);
        setSwitch(hintSwitch, !state.memoryCompanionHintDismissed);
      }).catch(() => {
        if (!state) return;
        state.memoryCompanionHintDismissed = !nextDismissed;
        state.notice = "提示偏好保存未完成，请检查连接后重试。";
        render();
      });
      return;
    }
  }

  function syncHintPreference(ticket) {
    const hintApi = window.CompanionMemoryCompanionHint;
    const api = product();
    const loader = typeof hintApi?.load === "function"
      ? hintApi.load().then(info => (info && typeof info.hint_dismissed === "boolean" ? info.hint_dismissed : null))
      : typeof api?.request === "function"
      ? api.request("GET", "page/hint-preferences").then(res => (typeof res?.dismissedHints?.memoryCompanion === "boolean"
        ? res.dismissedHints.memoryCompanion : null))
      : null;
    if (!loader) return;
    void loader.then(dismissed => {
      if (dismissed === null || ticket !== version || !root || !state) return;
      state.memoryCompanionHintDismissed = dismissed;
      const node = root.querySelector?.("[data-ap-hint='memoryCompanion']");
      if (node) setSwitch(node, !dismissed);
    }).catch(() => {});
  }

  function syncViewMode() {
    if (!state || !root) return;
    state.simplePrivate = product()?.viewMode?.() === "simple_private";
    state.simplePrivateShowGroup = product()?.simplePrivateShowGroup?.() === true;
    const node = root.querySelector("[data-ap-simple-private]");
    if (node) setSwitch(node, state.simplePrivate);
    const groupNode = root.querySelector("[data-ap-simple-private-group]");
    if (groupNode) setSwitch(groupNode, state.simplePrivateShowGroup);
  }

  function mount(node) {
    if (!node) return;
    unmount();
    root = node;
    state = read();
    const ticket = ++version;
    render();
    root.addEventListener("click", onClick);
    window.addEventListener?.("companion:view-mode-changed", syncViewMode);
    root.addEventListener("keydown", onKeydown);
    syncConfigTierSlot();
    onConfigTierEvent = () => {
      if (ticket !== version || !root) return;
      syncConfigTierSlot();
    };
    window.addEventListener?.("companion:config-tier-changed", onConfigTierEvent);
    window.addEventListener?.("companion:workbench-state", onConfigTierEvent);
    window.addEventListener?.("companion:scope-changed", onConfigTierEvent);
    window.addEventListener?.("companion:modules-ready", onConfigTierEvent);
    syncHintPreference(ticket);
    if (typeof window.CompanionBrandIcon?.subscribe === "function") {
      let initial = true;
      unsubBrandIcon = window.CompanionBrandIcon.subscribe(() => {
        if (initial) { initial = false; return; }
        if (ticket === version && root) render();
      });
    }
    if (typeof window.CompanionExperiencePresets?.subscribe === "function") {
      unsubExperience = window.CompanionExperiencePresets.subscribe(() => {
        if (ticket === version && root) window.CompanionExperiencePresets?.syncHost?.(root);
      });
    }
    void window.CompanionExperiencePresets?.refreshLiveStatus?.();
    /* product.appearance() 在宿主注入完成前读不到值。挂载时如果不是 ready，
       补一次读取——不轮询，只补一拍，避免在预览环境里空转。 */
    if (!state.ready) setTimeout(() => {
      if (ticket !== version || !root) return;
      const next = read();
      if (!next.ready) return;
      Object.assign(state, next);
      render();
    }, 400);
  }

  function unmount() {
    if (onConfigTierEvent) {
      window.removeEventListener?.("companion:config-tier-changed", onConfigTierEvent);
      window.removeEventListener?.("companion:workbench-state", onConfigTierEvent);
      window.removeEventListener?.("companion:scope-changed", onConfigTierEvent);
      window.removeEventListener?.("companion:modules-ready", onConfigTierEvent);
      onConfigTierEvent = null;
    }
    if (unsubBrandIcon) { try { unsubBrandIcon(); } catch (_) {} unsubBrandIcon = null; }
    if (unsubExperience) { try { unsubExperience(); } catch (_) {} unsubExperience = null; }
    root?.removeEventListener("click", onClick);
    root?.removeEventListener("keydown", onKeydown);
    window.removeEventListener?.("companion:view-mode-changed", syncViewMode);
    root = null; state = null;
    ++version;
  }

  window.CompanionSearchRegistry?.register?.("module.appearance", () => [
    {
      group: "appearance.surface", groupTitle: "外观与设置 · 可读性",
      section: "readability", sectionTitle: "精简私聊视图",
      field: "appearance_simple_private", label: "精简私聊视图",
      help: "收起群聊、手机和高阶设置入口。",
      aliases: ["精简私聊", "最小配置", "完整视图"],
      inlineAction: "simple_private",
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-simple-private]" },
    },
    {
      group: "appearance.surface", groupTitle: "外观与设置 · 可读性",
      section: "readability", sectionTitle: "精简视图保留群聊总开关",
      field: "appearance_simple_private_group", label: "精简视图保留群聊总开关",
      help: "开启精简私聊视图时，仍在左侧保留「决策（含群聊自主参与总开关）」与「群聊」入口。",
      aliases: ["精简视图保留群聊", "保留群聊总开关", "群聊总开关", "simplePrivateShowGroup"],
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-simple-private-group]" },
    },
    {
      group: "appearance.surface",
      groupTitle: "外观与设置 · 可读性",
      section: "readability",
      sectionTitle: "辅助文字放大",
      field: "appearance_large_text",
      label: "放大辅助文字（提升说明与详情字号）",
      help: "开启后同步放大陪伴小屋与嵌入式工作区中的辅助说明与详情文本。",
      aliases: ["放大辅助文字", "辅助文字", "大字辅助", "可读性"],
      inlineAction: "large_text",
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-large]" },
    },
    {
      group: "appearance.surface",
      groupTitle: "外观与设置 · 可读性",
      section: "readability",
      sectionTitle: "关闭 3D 场景渲染",
      field: "appearance_lite_room_3d",
      label: "关闭 3D 小屋场景渲染（仅保留轻量文字入口）",
      help: "仅在当前浏览器关闭首页 3D 画布，全部设置页与管理接口照常可用，随时可恢复、无需重载插件。",
      aliases: ["关闭 3D", "关闭3D", "3D 小屋", "3D 渲染", "轻量文字入口", "轻量模式", "无损 3D 开关", "liteRoom3D", "lite_3d"],
      inlineAction: "lite_3d",
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-lite-3d]" },
    },
    {
      group: "appearance.surface",
      groupTitle: "外观与设置 · 可读性",
      section: "readability",
      sectionTitle: "系统动效偏好",
      field: "appearance_system_reduced_motion",
      label: "尊重系统减少动态效果（无障碍动效偏好）",
      help: "读取操作系统 prefers-reduced-motion 设置，与页内动效选项取更严格的一项。",
      aliases: ["尊重系统减少动态效果", "系统减少动效", "无障碍动效", "prefers-reduced-motion"],
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: '.ap-assist-panel, [data-ap-dim="motion"], #appearanceWorkspace' },
    },
    {
      group: "appearance.surface",
      groupTitle: "外观与设置 · 提示与引导",
      section: "hints",
      sectionTitle: "记忆搭档提醒",
      field: "appearance_memory_hint",
      label: "显示记忆搭档安装提醒（我会牢牢记住你）",
      help: "控制是否在记忆与管理面板中展示记忆搭档扩展的引导提示条。",
      aliases: ["记忆搭档提醒", "我会牢牢记住你", "提示与引导", "memoryCompanion"],
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: '[data-ap-hint="memoryCompanion"]' },
    },
    {
      group: "appearance.surface",
      groupTitle: "外观与设置 · 提示与引导",
      section: "hints",
      sectionTitle: "新手交互导览",
      field: "appearance_onboarding_tour",
      label: "重新观看新手交互导览",
      help: "30 秒交互式高光引导，快速熟悉陪伴小屋、全局搜索与三层配置范围。",
      aliases: ["新手导览", "新手引导", "交互导览", "重看导览", "onboarding"],
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-ap-start-tour], .ap-guidance-panel" },
    },
    {
      group: "appearance.surface",
      groupTitle: "外观与设置 · 左栏导航",
      section: "rail",
      sectionTitle: "自定义左侧导航栏",
      field: "appearance_rail_layout",
      label: "自定义左侧导航栏（隐藏条目与调整顺序）",
      help: "按账号自定义左侧导航栏的显示/隐藏与分组排序；被隐藏的页面仍可通过全局搜索直达。",
      aliases: ["左栏导航", "自定义导航栏", "隐藏导航项", "调整导航顺序", "railHidden", "railOrder"],
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: ".ap-rail-panel, [data-ap-rail-reset]" },
    },
  ]);

  window.CompanionSearchRegistry?.register?.("module.appearance.config_tier", () => [
    {
      group: "appearance.page",
      groupTitle: "外观与设置",
      section: "config_tier",
      sectionTitle: "配置视图层级",
      field: "appearance_config_tier",
      label: "配置视图（新手核心 6 项 / 常用进阶 / 专家实验室）",
      help: "在外观与设置切换三层渐进配置视图，控制左侧导航与各配置页的参数展示密度；修改过的项始终自动保留可见。",
      aliases: ["配置视图", "新手核心", "新手核心 6 项", "核心 6 项", "常用进阶", "专家实验室", "分层配置", "分级配置", "配置层级", "config_tier"],
      location: { next: "manage", tab: "appearance", root: "#appearanceWorkspace", selector: "[data-cfg-tier-shell]" },
    },
  ]);

  return {mount, unmount, refresh};
})();
