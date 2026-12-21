/* 陪伴小屋 · 灵魂预设 & 角色灵魂画像
 *
 * 1. 「开箱即活 · 灵魂预设」（quiet_light / natural_daily / affectionate_clingy）：
 *    先预览将改动的真实配置项（明确区分全局安装级与单角色级影响），再经原生 <dialog> 二次确认后原子写入。
 * 2. 「角色灵魂画像」（PersonaSoulProfile）：
 *    100% 白盒可查看、可拖动滑块编辑、可锁定（manual_override_lock）；
 *    接入 CompanionPageGuards 离开保护，并强制使用 edit_token 乐观并发锁；
 *    仅作用于程序侧节奏与词汇策略，绝不向模型提示词注入扁平数值标签。
 * 3. 严格作用域隔离：群聊专属角色（soul_api=null）直接渲染空态引导卡，0 API 请求，绝不回退到无参 soul/... 串写其他角色。
 *
 * 所有请求均通过 CompanionProduct.request(...) 发送插件相对路径（不带前导 /）。
 */
"use strict";

window.CompanionSoulPage = (() => {
  const esc = value => String(value ?? "").replace(/[&<>"']/g,
    ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]));

  const TRAIT_SPECS = [
    {key: "clinginess", label: "黏人度", low: "清淡克制", high: "爱黏着你",
      hint: "影响未回应后的自然追问意愿与未回间隔倍率"},
    {key: "tsundere", label: "傲娇度", low: "直球温柔", high: "嘴硬心软",
      hint: "影响别扭却关心你的追问风格与轻微反戳倾向"},
    {key: "night_owl", label: "夜猫子", low: "早睡早起", high: "深夜清醒",
      hint: "在深夜（22:00–04:00）温和调节未回追问间隔"},
    {key: "humor_edge", label: "吐槽锋芒", low: "软糯温和", high: "毒舌爱逗",
      hint: "区分俏皮逗趣、温暖直率与克制清冷的互动节奏"},
    {key: "voice_affinity", label: "语音亲和", low: "偏好文字", high: "爱发语音",
      hint: "控制投递层自动转语音的比例（与写作提示词解耦）"},
    {key: "poke_affinity", label: "戳戳亲和", low: "安静少戳", high: "爱戳一戳",
      hint: "控制未回追问前轻戳一下的触发概率"},
  ];

  const WORLDVIEW_ERAS = [
    {id: "modern", label: "现代日常", default_metaphor: "零花钱", worldview_adaptation: "modern"},
    {id: "campus", label: "校园青春", default_metaphor: "饭卡", worldview_adaptation: "modern"},
    {id: "ancient", label: "古风江湖", default_metaphor: "银两", worldview_adaptation: "ancient"},
    {id: "fantasy", label: "奇幻异界", default_metaphor: "金币", worldview_adaptation: "fantasy"},
    {id: "scifi", label: "科幻星际", default_metaphor: "星币", worldview_adaptation: "fantasy"},
  ];

  const METAPHOR_SUGGESTIONS = ["零花钱", "饭卡", "钱包", "银两", "金币", "星币"];

  const SOURCE_LABELS = {
    heuristic: "自动分析",
    llm: "模型提取",
    manual: "手动微调",
  };

  const STYLE_LABELS = {
    expressive: "活泼鲜明",
    warm: "温暖直率",
    reserved: "克制清冷",
  };

  const GROUP_LABELS = {
    "proactive.contact": "主动与联系",
    "role.state": "状态与日程",
    "role.life": "作息与日记",
    wardrobe: "衣柜与日常分享",
  };

  const LAYER_LABELS = {
    installation: "全局生效（影响全部角色）",
    role: "当前角色生效",
    window: "当前私聊窗口生效",
  };

  const KEY_LABELS = {
    enabled: "开启模块",
    automatic_enabled: "自动主动联系",
    proactive_intensity_preset: "主动节律档位",
    enable_proactive_burst: "连发短句气泡",
    proactive_burst_max_messages: "单轮最多连发条数",
    max_contacts_24h: "24 小时主动上限",
    interval_seconds: "主动基础间隔（秒）",
    idle_seconds: "回复后静默等待（秒）",
    unanswered_slowdown_start: "未回减速起点",
    unanswered_pause_after: "连续未回暂停阈值",
    proactive_share_probability: "生活分享概率（%）",
    enable_daily_greetings: "每日早午晚问候",
    allow_insomnia_night_message: "深夜失眠轻聊",
    morning_chain_enabled: "晨间起床问候链",
    poke_action_enabled: "主动戳一戳",
    poke_action_daily_limit: "每日戳一戳上限",
    voice_action_enabled: "主动语音合成",
    mood_enabled: "情绪自然起伏",
    planning_enabled: "日常日程与作息规划",
    planning_density: "日程安排密度",
    affect_enabled: "情感状态演化",
    circadian_enabled: "昼夜节律",
    schedule_enabled: "日常作息计划",
    sleep_enabled: "昼夜睡眠作息",
    diary_enabled: "每日私人日记",
    prompt_enabled: "日常穿搭融入对话",
    share_with_user_enabled: "向你分享日常",
    voice_reply_enabled: "语音回复开关",
  };

  function firstPrivateSwitchOption(product) {
    const targets = typeof product?.targets === "function" ? product.targets() : [];
    if (!Array.isArray(targets)) return null;
    for (const target of targets) {
      if (!target || target.scope_kind === "group") continue;
      const roles = Array.isArray(target.roles) ? target.roles : [];
      for (const item of roles) {
        if (item && typeof item.soul_api === "string" && item.soul_api) {
          return {
            targetId: target.target_id || "",
            roleId: item.role_id || "",
            label: item.role_name || item.role_id || "私聊角色",
          };
        }
      }
    }
    return null;
  }

  function resolveSoulScope() {
    const product = window.CompanionProduct;
    const role = typeof product?.role === "function" ? product.role() : null;
    const currentTarget = typeof product?.target === "function" ? product.target() : null;
    const targets = typeof product?.targets === "function" ? product.targets() : [];
    const hasMultiCatalog = Array.isArray(targets) && targets.length > 0;

    if (role && typeof role.soul_api === "string" && role.soul_api) {
      let base = role.soul_api;
      if (typeof product?.relative === "function") {
        try { base = product.relative(role.soul_api); } catch {}
      }
      base = String(base || "").replace(/^\/+|\/+$/g, "");
      if (base) {
        return {
          supported: true,
          base,
          roleId: String(role.role_id || ""),
          targetId: String(currentTarget?.target_id || ""),
        };
      }
    }

    const explicitlyGroupOrMissing = (
      currentTarget?.scope_kind === "group"
      || (role && role.soul_api === null)
      || (role && hasMultiCatalog)
    );
    if (explicitlyGroupOrMissing) {
      return {
        supported: false,
        reason: "当前选中的是群聊专属角色，灵魂画像与主动联系预设仅对私聊角色生效；请先切换至私聊角色后再配置。",
        switchOption: firstPrivateSwitchOption(product),
      };
    }
    return {
      supported: true,
      base: "soul",
      roleId: String(role?.role_id || ""),
      targetId: String(currentTarget?.target_id || ""),
    };
  }

  function soulEndpoint(suffix) {
    const scope = resolveSoulScope();
    if (!scope.supported) return null;
    const cleanSuffix = String(suffix || "").replace(/^\/+/, "");
    return cleanSuffix ? `${scope.base}/${cleanSuffix}` : scope.base;
  }

  async function requestSoul(method, suffix, body) {
    const scope = resolveSoulScope();
    if (!scope.supported) {
      const err = new Error(scope.reason);
      err.code = "soul_scope_unsupported";
      throw err;
    }
    const product = window.CompanionProduct;
    if (!product || typeof product.request !== "function") {
      throw new Error("陪伴小屋桥接尚未就绪，请稍后刷新重试。");
    }
    if (typeof product.whenBridgeReady === "function") {
      try { await product.whenBridgeReady(); } catch {}
    }
    const cleanSuffix = String(suffix || "").replace(/^\/+/, "");
    const endpoint = (cleanSuffix ? `${scope.base}/${cleanSuffix}` : scope.base).replace(/^\/+/, "");
    return product.request(method, endpoint, body);
  }

  async function askConfirm(options) {
    if (typeof window.CompanionConfirm === "function") {
      try {
        return (await window.CompanionConfirm(options)) === true;
      } catch {
        return false;
      }
    }
    return false;
  }

  function triggerSummaryRefresh() {
    const product = window.CompanionProduct;
    if (typeof product?.refreshSummary === "function") {
      try { void product.refreshSummary(); } catch {}
    }
  }

  function switchToPrivateRole(targetId, roleId) {
    const product = window.CompanionProduct;
    if (!product) return;
    if (typeof product.chooseRoleKey === "function" && targetId && roleId) {
      const key = typeof product.roleChoiceKey === "function"
        ? product.roleChoiceKey(targetId, roleId)
        : `${targetId}::${roleId}`;
      void product.chooseRoleKey(key);
      return;
    }
    if (typeof product.choose === "function" && targetId) {
      void product.choose(targetId, roleId || undefined);
    }
  }

  function newOpKey(prefix) {
    const rand = globalThis.crypto?.randomUUID?.()
      || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    return `${prefix}:${rand}`;
  }

  function clamp01(value, fallback = 0.5) {
    const num = Number(value);
    if (!Number.isFinite(num)) return fallback;
    return Math.max(0, Math.min(1, Math.round(num * 100) / 100));
  }

  function pct(value) {
    return `${Math.round(clamp01(value, 0) * 100)}%`;
  }

  function formatMultiplier(value) {
    const num = Number(value);
    const safe = Number.isFinite(num) && num > 0 ? num : 1.0;
    return `×${safe.toFixed(2)}`;
  }

  function formatValue(value) {
    if (value === true) return "开启";
    if (value === false) return "关闭";
    if (value === null || value === undefined || value === "") return "（空）";
    const presetLabels = {
      off: "关闭",
      custom: "自定义",
      balanced: "均衡",
      high_private: "私聊更主动",
      quiet: "安静",
      gentle: "轻柔",
      active: "活跃",
    };
    if (typeof value === "string" && presetLabels[value]) return presetLabels[value];
    return String(value);
  }

  function formatChangeLabel(change) {
    if (typeof change?.label === "string" && change.label.trim() && change.label !== change.key) {
      return change.label.trim();
    }
    if (change?.key && KEY_LABELS[change.key]) return KEY_LABELS[change.key];
    return "配置项";
  }

  function formatGroupLabel(change) {
    if (typeof change?.group_label === "string" && change.group_label.trim()) {
      return change.group_label.trim();
    }
    return GROUP_LABELS[change?.group] || "配置分组";
  }

  function formatLayerLabel(change) {
    if (typeof change?.layer_label === "string" && change.layer_label.trim()) {
      return change.layer_label.trim();
    }
    if (change?.affects_all_roles || change?.group === "proactive.contact") {
      return LAYER_LABELS.installation;
    }
    if (change?.layer && LAYER_LABELS[change.layer]) return LAYER_LABELS[change.layer];
    return LAYER_LABELS.role;
  }

  function isGlobalChange(change) {
    return Boolean(
      change?.affects_all_roles
      || change?.layer === "installation"
      || change?.group === "proactive.contact"
    );
  }

  function formatErrorMessage(error, fallback) {
    const code = error?.code || error?.message || "";
    const translated = typeof window.CompanionProduct?.errorLabel === "function" && code
      ? window.CompanionProduct.errorLabel(code)
      : "";
    if (code === "configuration_revision_conflict") {
      return "配置或画像刚刚在其他地方被更新，你的草稿已保留；请点击「刷新」同步最新版本后再保存。";
    }
    if (code === "soul_target_changed") {
      return "当前角色路由已切换，为防止误写其他角色已拦截本次操作，请刷新页面核对。";
    }
    if (code === "soul_scope_unsupported") {
      return "当前选中的是群聊专属角色，灵魂画像与预设仅对私聊角色生效。";
    }
    if (translated && !translated.includes("请刷新并核对账号、人格与模型")) {
      return translated;
    }
    if (error?.message && !/^[a-z0-9_]+$/.test(error.message)) {
      return error.message;
    }
    return fallback;
  }

  function computeBehaviorPreview(draft, serverData = null) {
    /* 1-to-1 aligned with companion_v2/role_work/soul_profile.py.
       When serverData is supplied (clean non-dirty state), prefer server behavior_preview directly. */
    if (serverData && typeof serverData === "object" && serverData.behavior_preview) {
      const bp = serverData.behavior_preview;
      const style = String(serverData.style || "warm");
      const bounded = v => Math.max(0, Math.min(1, Number.isFinite(Number(v)) ? Number(v) : 0));
      const multRaw = Number(bp.unanswered_cadence_multiplier);
      const cadenceMultiplier = Number.isFinite(multRaw) && multRaw > 0
        ? Math.round(multRaw * 100) / 100
        : 1.0;
      return {
        style,
        styleLabel: STYLE_LABELS[style] || STYLE_LABELS.warm,
        allowsAfterglow: Boolean(bp.allows_unanswered_afterglow),
        prePoke: bounded(bp.afterglow_pre_poke_chance),
        autoVoice: bounded(bp.delivery_auto_voice_chance),
        cadenceMultiplier,
      };
    }
    const cling = clamp01(draft.clinginess, 0.5);
    const tsun = clamp01(draft.tsundere, 0.25);
    const humor = clamp01(draft.humor_edge, 0.45);
    const voice = clamp01(draft.voice_affinity, 0.35);
    const poke = clamp01(draft.poke_affinity, 0.40);

    let style = "warm";
    if (cling >= 0.62 || tsun >= 0.52 || humor >= 0.66) style = "expressive";
    else if (cling <= 0.24 && tsun <= 0.24 && humor <= 0.45) style = "reserved";

    const allowsAfterglow = style !== "reserved";

    let prePoke = 0;
    if (poke >= 0.35 && allowsAfterglow) {
      let base = poke * 0.60 + cling * 0.16 + tsun * 0.10;
      if (style === "warm") base *= 0.45;
      prePoke = Math.round(Math.max(0, Math.min(0.75, base)) * 1000) / 1000;
    }

    let autoVoice = 0;
    if (voice >= 0.40) {
      autoVoice = Math.round(Math.max(0, Math.min(0.45, (voice - 0.30) * 0.65)) * 1000) / 1000;
    }

    let cadenceMultiplier = 1.0;
    if (cling >= 0.70) cadenceMultiplier = 0.80;
    else if (cling <= 0.25) cadenceMultiplier = 1.30;
    else cadenceMultiplier = Math.round((1.0 + (0.50 - cling) * 0.45) * 100) / 100;

    return {
      style,
      styleLabel: STYLE_LABELS[style] || STYLE_LABELS.warm,
      allowsAfterglow,
      prePoke,
      autoVoice,
      cadenceMultiplier,
    };
  }

  function renderUnsupportedScopeCard(title, scope) {
    const switchBtn = scope.switchOption
      ? `<button type="button" class="soul-btn is-primary" data-soul-switch-target="${esc(scope.switchOption.targetId)}" data-soul-switch-role="${esc(scope.switchOption.roleId)}">切换到私聊角色「${esc(scope.switchOption.label)}」</button>`
      : "";
    return `
      <div class="soul-card soul-empty-card" data-soul-unsupported="true">
        <div class="soul-head">
          <div class="soul-head-copy">
            <div class="soul-eyebrow-row">
              <span class="soul-eyebrow">仅私聊角色生效</span>
            </div>
            <h3 class="soul-title">${esc(title)}</h3>
            <p class="soul-subtitle">${esc(scope.reason)}</p>
          </div>
          ${switchBtn}
        </div>
      </div>
    `;
  }

  /* =====================================================================
   * 1. 「开箱即活 · 灵魂预设」面板（挂载于 #soulPresetsWorkspace）
   * ===================================================================== */
  const presets = {
    root: null,
    version: 0,
    loading: false,
    busy: false,
    feedback: "",
    feedbackError: false,
    data: null,
    editToken: "",
    preview: null,
    previewPresetId: "",
    onApplied: null,
    listeners: [],
  };

  function bindEvents(owner, host, handlers) {
    unbindEvents(owner);
    if (!host || typeof host.addEventListener !== "function") return;
    for (const [type, fn] of handlers) {
      host.addEventListener(type, fn);
      owner.listeners.push([host, type, fn]);
    }
  }

  function unbindEvents(owner) {
    for (const [host, type, fn] of owner.listeners) {
      try { host?.removeEventListener?.(type, fn); } catch {}
    }
    owner.listeners = [];
  }

  function renderPresets() {
    const host = presets.root;
    if (!host) return;
    const scope = resolveSoulScope();
    if (!scope.supported) {
      host.innerHTML = renderUnsupportedScopeCard("灵魂预设 · 三档一键调校", scope);
      return;
    }
    if (presets.loading && !presets.data) {
      host.innerHTML = `<div class="soul-loading">正在读取开箱即活 · 灵魂预设…</div>`;
      return;
    }
    const list = Array.isArray(presets.data?.presets) ? presets.data.presets : [];
    const activeId = presets.data?.active_preset || null;
    const activeItem = list.find(item => (item.preset_id || item.id) === activeId);
    const activeBadge = activeItem
      ? `<span class="soul-badge is-ok">当前匹配：${esc(activeItem.title || activeItem.label || activeId)}</span>`
      : `<span class="soul-badge">当前状态：自定义微调</span>`;

    const feedbackHtml = presets.feedback
      ? `<div class="soul-feedback ${presets.feedbackError ? "is-err" : "is-ok"}" role="status">${esc(presets.feedback)}</div>`
      : "";

    const cardsHtml = list.map(item => {
      const pid = item.preset_id || item.id || "";
      const ptitle = item.title || item.label || pid;
      const isActive = activeId === pid;
      const isRec = Boolean(item.recommended);
      const cls = [
        "soul-preset-item",
        isRec ? "is-recommended" : "",
        isActive ? "is-active" : "",
      ].filter(Boolean).join(" ");
      const highlights = (item.highlights || []).map(h => `<li>${esc(h)}</li>`).join("");
      return `
        <article class="${cls}" data-soul-preset="${esc(pid)}">
          <div class="soul-preset-top">
            <div class="soul-preset-title-row">
              <h4>${esc(ptitle)}</h4>
              <span class="soul-preset-badges">
                ${isRec ? `<span class="soul-badge is-accent">推荐</span>` : ""}
                ${isActive ? `<span class="soul-badge is-ok">当前生效</span>` : ""}
              </span>
            </div>
            <p class="soul-preset-tagline">${esc(item.tagline || "")}</p>
            <p class="soul-preset-desc">${esc(item.description || "")}</p>
            <ul class="soul-preset-highlights">${highlights}</ul>
          </div>
          <div class="soul-preset-actions">
            <button type="button" class="soul-btn" data-soul-action="preview-preset" data-preset-id="${esc(pid)}"${presets.busy ? " disabled" : ""}>预览改动</button>
            <button type="button" class="soul-btn ${isRec || !isActive ? "is-primary" : ""}" data-soul-action="apply-preset" data-preset-id="${esc(pid)}"${presets.busy ? " disabled" : ""}>${isActive ? "重新应用" : "一键应用"}</button>
          </div>
        </article>
      `;
    }).join("");

    let previewHtml = "";
    if (presets.preview) {
      const pv = presets.preview;
      const changes = Array.isArray(pv.changes) ? pv.changes : [];
      const globalChanges = changes.filter(isGlobalChange);
      const globalNotice = globalChanges.length
        ? `<div class="soul-global-callout" role="note"><strong>注意 · 包含 ${globalChanges.length} 项全局生效设置</strong><span>「主动与联系」属于安装级全局配置，确认应用后将同步影响全部私聊角色。</span></div>`
        : "";
      const rows = changes.length
        ? changes.map(ch => {
            const globalRow = isGlobalChange(ch);
            return `
              <tr>
                <td>
                  <div>${esc(formatGroupLabel(ch))}</div>
                  <span class="soul-scope-tag${globalRow ? " is-global" : ""}">${esc(formatLayerLabel(ch))}</span>
                </td>
                <td>${esc(formatChangeLabel(ch))}</td>
                <td class="soul-diff-before">${esc(formatValue(ch.before))}</td>
                <td class="soul-diff-after">${esc(formatValue(ch.after))}</td>
              </tr>
            `;
          }).join("")
        : `<tr><td colspan="4">当前所有设置已与「${esc(pv.title)}」完全一致，无需变更。</td></tr>`;
      previewHtml = `
        <div class="soul-preview-box" data-soul-preview="${esc(pv.preset_id)}">
          <div class="soul-preview-head">
            <h5>预览「${esc(pv.title)}」 · 共 ${changes.length} 项改动</h5>
            <span class="soul-badge">覆盖 ${Number(pv.total_keys || 0)} 项真实设置</span>
          </div>
          ${globalNotice}
          <div class="soul-diff-scroll">
            <table class="soul-diff-table">
              <thead>
                <tr><th>配置分区与范围</th><th>设置项</th><th>当前值</th><th>预设值</th></tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
          <div class="soul-preview-foot">
            <button type="button" class="soul-btn is-ghost" data-soul-action="close-preview"${presets.busy ? " disabled" : ""}>收起预览</button>
            <button type="button" class="soul-btn is-primary" data-soul-action="apply-preset" data-preset-id="${esc(pv.preset_id)}"${presets.busy ? " disabled" : ""}>确认应用「${esc(pv.title)}」</button>
          </div>
        </div>
      `;
    }

    host.innerHTML = `
      <div class="soul-card soul-presets-card">
        <div class="soul-head">
          <div class="soul-head-copy">
            <div class="soul-eyebrow-row">
              <span class="soul-eyebrow">开箱即活</span>
              ${activeBadge}
            </div>
            <h3 class="soul-title">灵魂预设 · 三档一键调校</h3>
            <p class="soul-subtitle">直接组合真实的联系节奏、问候、昼夜作息、状态与衣橱设置；先预览精确差异与生效范围，再确认一键原子生效。</p>
          </div>
          <button type="button" class="soul-btn is-ghost" data-soul-action="reload-presets"${presets.busy ? " disabled" : ""}>刷新状态</button>
        </div>
        ${feedbackHtml}
        <div class="soul-preset-grid">${cardsHtml || `<div class="soul-loading">暂未读取到预设列表。</div>`}</div>
        ${previewHtml}
      </div>
    `;
  }

  async function loadPresets(ticket) {
    const scope = resolveSoulScope();
    if (!scope.supported) {
      presets.loading = false;
      presets.data = null;
      presets.preview = null;
      renderPresets();
      return;
    }
    presets.loading = true;
    presets.feedback = "";
    presets.feedbackError = false;
    renderPresets();
    try {
      const data = await requestSoul("GET", "presets");
      if (ticket !== presets.version) return;
      presets.data = data;
      presets.editToken = String(data?.edit_token || "");
      presets.loading = false;
      renderPresets();
    } catch (error) {
      if (ticket !== presets.version) return;
      presets.loading = false;
      presets.feedback = formatErrorMessage(error, "暂时读不到灵魂预设状态，请确认角色已就绪后重试。");
      presets.feedbackError = true;
      renderPresets();
    }
  }

  async function handlePreviewPreset(presetId) {
    if (!presetId || presets.busy) return;
    const ticket = presets.version;
    presets.busy = true;
    presets.feedback = "";
    presets.feedbackError = false;
    renderPresets();
    try {
      const result = await requestSoul("POST", "presets/preview", {preset_id: presetId});
      if (ticket !== presets.version) return;
      presets.preview = result;
      presets.previewPresetId = presetId;
      if (result?.edit_token) presets.editToken = String(result.edit_token);
      presets.busy = false;
      renderPresets();
    } catch (error) {
      if (ticket !== presets.version) return;
      presets.busy = false;
      presets.feedback = formatErrorMessage(error, "预设差异预览失败，请稍后重试。");
      presets.feedbackError = true;
      renderPresets();
    }
  }

  function buildPresetConfirmDetails(previewData) {
    const changes = Array.isArray(previewData?.changes) ? previewData.changes : [];
    const globalItems = [];
    const localItems = [];
    for (const ch of changes) {
      const line = `${formatGroupLabel(ch)} · ${formatChangeLabel(ch)}：${formatValue(ch.before)} → ${formatValue(ch.after)}`;
      if (isGlobalChange(ch)) globalItems.push(line);
      else localItems.push(line);
    }
    const details = [];
    if (globalItems.length) {
      details.push({title: `全局生效（影响全部私聊角色 · ${globalItems.length} 项）`, fields: globalItems});
    }
    if (localItems.length) {
      details.push({title: `仅当前角色 / 窗口生效（${localItems.length} 项）`, fields: localItems});
    }
    return {details, globalCount: globalItems.length, localCount: localItems.length};
  }

  async function handleApplyPreset(presetId) {
    if (!presetId || presets.busy) return;
    const ticket = presets.version;
    presets.busy = true;
    presets.feedback = "";
    presets.feedbackError = false;
    renderPresets();
    try {
      let previewData = presets.preview && presets.previewPresetId === presetId ? presets.preview : null;
      if (!previewData) {
        previewData = await requestSoul("POST", "presets/preview", {preset_id: presetId});
        if (ticket !== presets.version) return;
        presets.preview = previewData;
        presets.previewPresetId = presetId;
        if (previewData?.edit_token) presets.editToken = String(previewData.edit_token);
        renderPresets();
      }
      const changes = Array.isArray(previewData?.changes) ? previewData.changes : [];
      const titleText = previewData?.title || presetId;
      const {details, globalCount} = buildPresetConfirmDetails(previewData);
      const turnsOffWardrobe = changes.some(ch => ch.group === "wardrobe" && ch.key === "enabled" && ch.before === true && ch.after === false);
      const summaryParts = [
        changes.length
          ? `即将应用「${titleText}」，共更新 ${changes.length} 项真实设置。`
          : `当前设置已与「${titleText}」一致，是否仍重新校验应用？`,
      ];
      if (globalCount > 0) {
        summaryParts.push(`其中 ${globalCount} 项「主动与联系」为全局安装级配置，将同步影响全部私聊角色。`);
      }
      if (turnsOffWardrobe) {
        summaryParts.push("该档位会关闭当前角色的衣柜开关。");
      }
      const confirmed = await askConfirm({
        title: `确认应用「${titleText}」？`,
        message: summaryParts.join(""),
        details,
        confirmText: `确认应用「${titleText}」`,
        cancelText: "取消",
        danger: globalCount > 0 || turnsOffWardrobe,
      });
      if (ticket !== presets.version) return;
      if (!confirmed) {
        presets.busy = false;
        renderPresets();
        return;
      }

      const applied = await requestSoul("POST", "presets/apply", {
        preset_id: presetId,
        operation_key: newOpKey(`soul-preset:${presetId}`),
        edit_token: String(previewData?.edit_token || presets.editToken || ""),
      });
      if (ticket !== presets.version) return;
      presets.preview = null;
      presets.previewPresetId = "";
      if (applied?.edit_token) presets.editToken = String(applied.edit_token);
      presets.feedback = `已应用「${applied?.title || titleText}」（实际更新 ${Number(applied?.changed_count || 0)} 项设置）。`;
      presets.feedbackError = false;
      const fresh = await requestSoul("GET", "presets");
      if (ticket !== presets.version) return;
      presets.data = fresh;
      if (fresh?.edit_token) presets.editToken = String(fresh.edit_token);
      presets.busy = false;
      renderPresets();
      triggerSummaryRefresh();
      if (typeof presets.onApplied === "function") {
        try { presets.onApplied(applied); } catch {}
      }
    } catch (error) {
      if (ticket !== presets.version) return;
      presets.busy = false;
      presets.feedback = formatErrorMessage(error, "预设应用失败，原有设置未被修改。");
      presets.feedbackError = true;
      renderPresets();
    }
  }

  function onPresetsClick(event) {
    const switchBtn = event.target?.closest?.("[data-soul-switch-target]");
    if (switchBtn) {
      switchToPrivateRole(switchBtn.dataset.soulSwitchTarget, switchBtn.dataset.soulSwitchRole);
      return;
    }
    const btn = event.target?.closest?.("[data-soul-action]");
    if (!btn) return;
    const action = btn.dataset.soulAction;
    if (action === "preview-preset") {
      void handlePreviewPreset(btn.dataset.presetId);
    } else if (action === "apply-preset") {
      void handleApplyPreset(btn.dataset.presetId);
    } else if (action === "close-preview") {
      presets.preview = null;
      presets.previewPresetId = "";
      renderPresets();
    } else if (action === "reload-presets") {
      void loadPresets(presets.version);
    }
  }

  function mountPresets(host, options = {}) {
    if (!host) return;
    presets.version += 1;
    presets.root = host;
    presets.preview = null;
    presets.previewPresetId = "";
    presets.onApplied = typeof options.onApplied === "function" ? options.onApplied : null;
    bindEvents(presets, host, [["click", onPresetsClick]]);
    void loadPresets(presets.version);
  }

  function unmountPresets() {
    presets.version += 1;
    unbindEvents(presets);
    presets.root = null;
    presets.onApplied = null;
  }

  /* =====================================================================
   * 2. 「角色灵魂画像」白盒面板（挂载于 #soulProfileWorkspace）
   * ===================================================================== */
  const profile = {
    root: null,
    version: 0,
    loading: false,
    busy: false,
    dirty: false,
    feedback: "",
    feedbackError: false,
    data: null,
    editToken: "",
    pendingSaveOpKey: "",
    pendingSaveSignature: "",
    baseline: null,
    draft: null,
    listeners: [],
    guardUnregister: null,
  };

  const DRAFT_COMPARE_FIELDS = [
    "profile_enabled",
    ...TRAIT_SPECS.map(s => s.key),
    "worldview_era",
    "allowance_metaphor",
    "manual_override_lock",
  ];

  const DRAFT_FIELD_LABELS = {
    profile_enabled: "灵魂画像行为联动总开关",
    clinginess: "黏人度",
    tsundere: "傲娇度",
    night_owl: "夜猫子",
    humor_edge: "吐槽锋芒",
    voice_affinity: "语音亲和",
    poke_affinity: "戳戳亲和",
    worldview_era: "世界观语境",
    allowance_metaphor: "额度自然称呼",
    manual_override_lock: "手动微调锁定",
  };

  function makeDraftFromData(data) {
    const p = data?.profile || {};
    return {
      profile_enabled: Boolean(data?.profile_enabled === true),
      clinginess: clamp01(p.clinginess, 0.5),
      tsundere: clamp01(p.tsundere, 0.25),
      night_owl: clamp01(p.night_owl, 0.4),
      humor_edge: clamp01(p.humor_edge, 0.45),
      voice_affinity: clamp01(p.voice_affinity, 0.35),
      poke_affinity: clamp01(p.poke_affinity, 0.40),
      worldview_era: String(p.worldview_era || "modern"),
      allowance_metaphor: String(p.allowance_metaphor || "零花钱"),
      manual_override_lock: Boolean(p.manual_override_lock),
      source: String(p.source || "heuristic"),
      persona_hash: String(p.persona_hash || ""),
    };
  }

  function computeChangedFields() {
    if (!profile.root || !profile.draft || !profile.baseline) return [];
    const changed = [];
    for (const key of DRAFT_COMPARE_FIELDS) {
      if (profile.draft[key] !== profile.baseline[key]) {
        changed.push(DRAFT_FIELD_LABELS[key] || key);
      }
    }
    return changed;
  }

  function isDirty() {
    if (!profile.root || !profile.draft) return false;
    if (profile.baseline) return computeChangedFields().length > 0;
    return Boolean(profile.dirty);
  }

  function syncDirtyIndicators() {
    const dirtyNow = isDirty();
    profile.dirty = dirtyNow;
    const host = profile.root;
    if (!host) return;
    const dirtyPill = host.querySelector?.("[data-soul-dirty-pill]");
    if (dirtyPill) dirtyPill.hidden = !dirtyNow;
    if (profile.draft) {
      const metaphorBadge = host.querySelector?.("[data-soul-metaphor-badge]");
      if (metaphorBadge) {
        const displayWord = String(profile.draft.allowance_metaphor || "").trim() || "零花钱";
        metaphorBadge.textContent = `零花钱称呼：${displayWord}`;
      }
      const preview = computeBehaviorPreview(profile.draft, dirtyNow ? null : profile.data);
      const styleBadge = host.querySelector?.("[data-soul-style-badge]");
      if (styleBadge) styleBadge.textContent = `当前气质：${preview.styleLabel}`;
    }
  }

  function renderProfile() {
    const host = profile.root;
    if (!host) return;
    const scope = resolveSoulScope();
    if (!scope.supported) {
      host.innerHTML = renderUnsupportedScopeCard("角色灵魂画像", scope);
      return;
    }
    if (profile.loading && !profile.draft) {
      host.innerHTML = `<div class="soul-loading">正在读取角色灵魂画像…</div>`;
      return;
    }
    if (!profile.draft) {
      host.innerHTML = `
        <div class="soul-card">
          <div class="soul-head">
            <div class="soul-head-copy">
              <h3 class="soul-title">角色灵魂画像</h3>
              <p class="soul-subtitle">${esc(profile.feedback || "请先选择已初始化的私聊角色。")}</p>
            </div>
            <button type="button" class="soul-btn" data-soul-profile-action="reload">重新读取</button>
          </div>
        </div>
      `;
      return;
    }

    const d = profile.draft;
    const dirtyNow = isDirty();
    profile.dirty = dirtyNow;
    const preview = computeBehaviorPreview(d, dirtyNow ? null : profile.data);
    const sourceLabel = SOURCE_LABELS[d.source] || "自动分析";
    const shortHash = d.persona_hash ? d.persona_hash.slice(0, 8) : "未计算";
    const feedbackHtml = profile.feedback
      ? `<div class="soul-feedback ${profile.feedbackError ? "is-err" : "is-ok"}" role="status">${esc(profile.feedback)}</div>`
      : "";

    const slidersHtml = TRAIT_SPECS.map(spec => {
      const value = clamp01(d[spec.key], 0.5);
      const intVal = Math.round(value * 100);
      return `
        <div class="soul-slider-card" data-soul-trait="${esc(spec.key)}">
          <div class="soul-slider-head">
            <label for="soul-trait-${esc(spec.key)}">${esc(spec.label)}</label>
            <span class="soul-slider-value" data-soul-value-for="${esc(spec.key)}">${intVal}%</span>
          </div>
          <input
            id="soul-trait-${esc(spec.key)}"
            class="soul-slider-input"
            type="range"
            min="0"
            max="100"
            step="1"
            value="${intVal}"
            data-soul-slider="${esc(spec.key)}"
            aria-label="${esc(spec.label)}"
          >
          <div class="soul-slider-poles">
            <span>${esc(spec.low)}</span>
            <span>${esc(spec.high)}</span>
          </div>
          <p class="soul-slider-hint">${esc(spec.hint)}</p>
        </div>
      `;
    }).join("");

    const eras = Array.isArray(profile.data?.worldview_eras) && profile.data.worldview_eras.length
      ? profile.data.worldview_eras
      : WORLDVIEW_ERAS;
    const eraChipsHtml = eras.map(era => `
      <button
        type="button"
        class="soul-chip${d.worldview_era === era.id ? " is-selected" : ""}"
        data-soul-era="${esc(era.id)}"
        data-default-metaphor="${esc(era.default_metaphor || "零花钱")}"
        aria-pressed="${d.worldview_era === era.id}"
      >${esc(era.label)}</button>
    `).join("");

    const metaphorPillsHtml = METAPHOR_SUGGESTIONS.map(word => `
      <button
        type="button"
        class="soul-chip${d.allowance_metaphor === word ? " is-selected" : ""}"
        data-soul-metaphor-pill="${esc(word)}"
      >${esc(word)}</button>
    `).join("");

    host.innerHTML = `
      <div class="soul-card soul-profile-card">
        <div class="soul-head">
          <div class="soul-head-copy">
            <div class="soul-eyebrow-row">
              <span class="soul-eyebrow">白盒行为画像</span>
              <span class="soul-badge ${d.profile_enabled ? "is-ok" : "is-warn"}" data-soul-enabled-badge>${d.profile_enabled ? "联动已开启" : "默认关闭 · 仅预览"}</span>
              <span class="soul-badge is-accent" data-soul-source>${esc(sourceLabel)}</span>
              <span class="soul-badge is-mono" title="当前宿主人设 SHA-256 指纹">指纹 #${esc(shortHash)}</span>
              ${d.manual_override_lock ? `<span class="soul-badge is-warn">已锁定手动微调</span>` : ""}
              <span class="soul-badge is-warn" data-soul-dirty-pill${dirtyNow ? "" : " hidden"}>有未保存修改</span>
            </div>
            <h3 class="soul-title">角色灵魂画像</h3>
            <p class="soul-subtitle">一次离线识别人设气质并持久化保存；默认仅白盒预览，显式开启总开关后才参与调节主动语感与联系节奏。</p>
          </div>
          <button type="button" class="soul-btn is-ghost" data-soul-profile-action="reload"${profile.busy ? " disabled" : ""}>刷新</button>
        </div>

        <label class="soul-optin-card${d.profile_enabled ? " is-enabled" : ""}" data-soul-optin-card>
          <input type="checkbox" data-soul-profile-enabled${d.profile_enabled ? " checked" : ""}>
          <span class="soul-optin-copy">
            <strong>启用灵魂画像行为联动（默认关闭）</strong>
            <small>${d.profile_enabled
              ? "已显式开启：当前私聊角色将按下方参数温和调节未回追问间隔、发前轻戳与投递层自动语音比例。"
              : "当前关闭（role.soul.profile_enabled = false）：可自由查看、识别与微调画像草稿，但绝不自动改动主动语音、拍一拍或联系节奏。"}</small>
          </span>
        </label>

        <div class="soul-redline-note">
          <strong>只驱动程序节奏 · 绝不向对话提示词注入扁平数值</strong>
          <span>这里的滑块只控制未回应追问节奏、发消息前轻戳概率、投递层自动转语音比例与零花钱比喻词，不会把「黏人度=0.8」之类的标签拼进聊天系统提示词。</span>
        </div>

        ${feedbackHtml}

        <div class="soul-meta-bar">
          <div class="soul-meta-tags">
            <span class="soul-badge" data-soul-style-badge>当前气质：${esc(preview.styleLabel)}</span>
            <span class="soul-badge" data-soul-metaphor-badge>零花钱称呼：${esc(d.allowance_metaphor)}</span>
          </div>
          <label class="soul-lock-toggle">
            <input type="checkbox" data-soul-lock${d.manual_override_lock ? " checked" : ""}>
            <span>锁定手动微调（更换人设时不自动覆盖）</span>
          </label>
        </div>

        <div class="soul-slider-grid">${slidersHtml}</div>

        <div class="soul-era-grid">
          <div class="soul-subbox">
            <h4 class="soul-subbox-title">世界观语境</h4>
            <p class="soul-subbox-hint">与角色世界观适配保持统一，用于匹配契合设定的日常比喻与默认称呼。</p>
            <div class="soul-chip-row">${eraChipsHtml}</div>
          </div>
          <div class="soul-subbox">
            <h4 class="soul-subbox-title">额度 / 经费自然称呼</h4>
            <p class="soul-subbox-hint">额度见底或充裕时，用生活化的口吻替换运维术语。</p>
            <div class="soul-chip-row">${metaphorPillsHtml}</div>
            <input
              type="text"
              class="soul-text-input"
              maxlength="16"
              value="${esc(d.allowance_metaphor)}"
              placeholder="例如：零花钱、饭卡、钱包、银两"
              data-soul-metaphor-input
              aria-label="额度自然称呼"
            >
          </div>
        </div>

        <div class="soul-behavior-strip" data-soul-behavior-preview>
          <span class="soul-behavior-pill">互动气质 <strong>${esc(preview.styleLabel)}</strong></span>
          <span class="soul-behavior-pill">未回追问 <strong>${preview.allowsAfterglow ? "允许轻追问" : "克制等待"}</strong></span>
          <span class="soul-behavior-pill">未回间隔倍率 <strong>${formatMultiplier(preview.cadenceMultiplier)}</strong></span>
          <span class="soul-behavior-pill">发前轻戳 <strong>${pct(preview.prePoke)}</strong></span>
          <span class="soul-behavior-pill">自动语音比例 <strong>${pct(preview.autoVoice)}</strong></span>
        </div>

        <div class="soul-actions-foot">
          <div class="soul-actions-group">
            <button type="button" class="soul-btn" data-soul-profile-action="refresh"${profile.busy ? " disabled" : ""}>按当前人设重新识别</button>
            ${d.manual_override_lock
              ? `<button type="button" class="soul-btn is-ghost" data-soul-profile-action="force-refresh"${profile.busy ? " disabled" : ""}>解锁并重新识别</button>`
              : ""}
          </div>
          <div class="soul-actions-group">
            <button type="button" class="soul-btn" data-soul-profile-action="save"${profile.busy ? " disabled" : ""}>保存画像</button>
            <button type="button" class="soul-btn is-primary" data-soul-profile-action="save-lock"${profile.busy ? " disabled" : ""}>保存并锁定</button>
          </div>
        </div>
      </div>
    `;
  }

  function updateBehaviorStripLive() {
    const host = profile.root;
    if (!host || !profile.draft) return;
    const strip = host.querySelector?.("[data-soul-behavior-preview]");
    if (!strip) return;
    const preview = computeBehaviorPreview(profile.draft);
    strip.innerHTML = `
      <span class="soul-behavior-pill">互动气质 <strong>${esc(preview.styleLabel)}</strong></span>
      <span class="soul-behavior-pill">未回追问 <strong>${preview.allowsAfterglow ? "允许轻追问" : "克制等待"}</strong></span>
      <span class="soul-behavior-pill">未回间隔倍率 <strong>${formatMultiplier(preview.cadenceMultiplier)}</strong></span>
      <span class="soul-behavior-pill">发前轻戳 <strong>${pct(preview.prePoke)}</strong></span>
      <span class="soul-behavior-pill">自动语音比例 <strong>${pct(preview.autoVoice)}</strong></span>
    `;
  }

  async function loadProfile(ticket) {
    const scope = resolveSoulScope();
    if (!scope.supported) {
      profile.loading = false;
      profile.data = null;
      profile.draft = null;
      profile.baseline = null;
      profile.dirty = false;
      renderProfile();
      return;
    }
    profile.loading = true;
    profile.feedback = "";
    profile.feedbackError = false;
    renderProfile();
    try {
      const data = await requestSoul("GET", "profile");
      if (ticket !== profile.version) return;
      profile.data = data;
      profile.editToken = String(data?.edit_token || "");
      profile.pendingSaveOpKey = "";
      profile.pendingSaveSignature = "";
      profile.draft = makeDraftFromData(data);
      profile.baseline = makeDraftFromData(data);
      profile.dirty = false;
      profile.loading = false;
      renderProfile();
    } catch (error) {
      if (ticket !== profile.version) return;
      profile.loading = false;
      profile.feedback = formatErrorMessage(error, "暂时读不到角色灵魂画像，请确认角色已就绪。");
      profile.feedbackError = true;
      renderProfile();
    }
  }

  async function saveProfile(forceLock) {
    if (!profile.draft || profile.busy) return {error: "当前正在保存中，请稍候。"};
    const ticket = profile.version;
    profile.busy = true;
    profile.feedback = "";
    profile.feedbackError = false;
    const lockFlag = forceLock === true ? true : Boolean(profile.draft.manual_override_lock);
    const editToken = String(profile.editToken || profile.data?.edit_token || "");
    const payload = {
      profile_enabled: Boolean(profile.draft.profile_enabled),
      clinginess: clamp01(profile.draft.clinginess, 0.5),
      tsundere: clamp01(profile.draft.tsundere, 0.25),
      night_owl: clamp01(profile.draft.night_owl, 0.4),
      humor_edge: clamp01(profile.draft.humor_edge, 0.45),
      voice_affinity: clamp01(profile.draft.voice_affinity, 0.35),
      poke_affinity: clamp01(profile.draft.poke_affinity, 0.40),
      worldview_era: profile.draft.worldview_era || "modern",
      allowance_metaphor: String(profile.draft.allowance_metaphor || "").trim() || "零花钱",
      manual_override_lock: lockFlag,
      edit_token: editToken,
    };
    const signature = JSON.stringify(payload);
    if (!profile.pendingSaveOpKey || profile.pendingSaveSignature !== signature) {
      profile.pendingSaveSignature = signature;
      profile.pendingSaveOpKey = `soul-profile-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    }
    payload.operation_key = profile.pendingSaveOpKey;
    renderProfile();
    try {
      const saved = await requestSoul("POST", "profile", payload);
      if (ticket !== profile.version) return true;
      profile.data = saved;
      profile.editToken = String(saved?.edit_token || "");
      profile.pendingSaveOpKey = "";
      profile.pendingSaveSignature = "";
      profile.draft = makeDraftFromData(saved);
      profile.baseline = makeDraftFromData(saved);
      profile.dirty = false;
      profile.busy = false;
      profile.feedback = lockFlag
        ? "灵魂画像已保存并锁定，切换人设时不会自动覆盖你的微调。"
        : "灵魂画像已保存，所有参数仅驱动程序侧互动节奏。";
      profile.feedbackError = false;
      renderProfile();
      triggerSummaryRefresh();
      return true;
    } catch (error) {
      if (ticket !== profile.version) return {error: "页面已切换，请重试。"};
      profile.busy = false;
      const msg = formatErrorMessage(error, "保存灵魂画像失败，你的草稿已保留。");
      profile.feedback = msg;
      profile.feedbackError = true;
      renderProfile();
      return {error: msg};
    }
  }

  async function refreshProfileFromPersona(force) {
    if (profile.busy) return;
    const ticket = profile.version;
    if (force) {
      const confirmed = await askConfirm({
        title: "解锁并重新识别灵魂画像？",
        message: "将解除当前手动微调锁定，并按宿主人设原文重新识别全部维度；未保存的草稿也会被覆盖。",
        confirmText: "确认解锁并识别",
        cancelText: "取消",
        danger: true,
      });
      if (ticket !== profile.version || !confirmed) return;
    } else if (isDirty()) {
      const confirmed = await askConfirm({
        title: "放弃未保存修改并重新识别？",
        message: "当前灵魂画像还有未保存的微调草稿，重新识别将替换当前草稿。",
        confirmText: "放弃草稿并识别",
        cancelText: "继续编辑",
        danger: true,
      });
      if (ticket !== profile.version || !confirmed) return;
    }

    profile.busy = true;
    profile.feedback = "";
    profile.feedbackError = false;
    renderProfile();
    try {
      const result = await requestSoul("POST", "profile/refresh", {
        force: Boolean(force),
        edit_token: String(profile.editToken || profile.data?.edit_token || ""),
      });
      if (ticket !== profile.version) return;
      profile.data = result;
      profile.editToken = String(result?.edit_token || "");
      profile.draft = makeDraftFromData(result);
      profile.baseline = makeDraftFromData(result);
      profile.dirty = false;
      profile.busy = false;
      if (result?.refreshed === false && result?.profile?.manual_override_lock) {
        profile.feedback = "当前画像处于锁定状态，保留你的手动微调未覆盖；如需重置请点「解锁并重新识别」。";
        profile.feedbackError = false;
      } else {
        profile.feedback = "已按当前宿主人设重新识别灵魂画像。";
        profile.feedbackError = false;
      }
      renderProfile();
      triggerSummaryRefresh();
    } catch (error) {
      if (ticket !== profile.version) return;
      profile.busy = false;
      profile.feedback = formatErrorMessage(error, "重新识别灵魂画像失败，请稍后重试。");
      profile.feedbackError = true;
      renderProfile();
    }
  }

  async function handleReloadProfile() {
    if (profile.busy) return;
    const ticket = profile.version;
    if (isDirty()) {
      const confirmed = await askConfirm({
        title: "放弃未保存修改并刷新？",
        message: "刷新将重新读取服务端最新灵魂画像，当前未保存的滑块与称呼修改会丢失。",
        confirmText: "放弃修改并刷新",
        cancelText: "继续编辑",
        danger: true,
      });
      if (ticket !== profile.version || !confirmed) return;
    }
    await loadProfile(ticket);
  }

  function onProfileInput(event) {
    if (!profile.draft) return;
    const target = event.target;
    const sliderKey = target?.dataset?.soulSlider;
    if (sliderKey) {
      const next = clamp01(Number(target.value) / 100, 0.5);
      profile.draft[sliderKey] = next;
      const badge = profile.root?.querySelector?.(`[data-soul-value-for="${sliderKey}"]`);
      if (badge) badge.textContent = `${Math.round(next * 100)}%`;
      syncDirtyIndicators();
      updateBehaviorStripLive();
      return;
    }
    if (target?.dataset && "soulMetaphorInput" in target.dataset) {
      profile.draft.allowance_metaphor = String(target.value || "").slice(0, 16);
      syncDirtyIndicators();
    }
  }

  function onProfileChange(event) {
    if (!profile.draft) return;
    const target = event.target;
    if (target?.dataset && "soulProfileEnabled" in target.dataset) {
      profile.draft.profile_enabled = Boolean(target.checked);
      syncDirtyIndicators();
      renderProfile();
      return;
    }
    if (target?.dataset && "soulLock" in target.dataset) {
      profile.draft.manual_override_lock = Boolean(target.checked);
      syncDirtyIndicators();
      renderProfile();
    }
  }

  function onProfileClick(event) {
    const switchBtn = event.target?.closest?.("[data-soul-switch-target]");
    if (switchBtn) {
      switchToPrivateRole(switchBtn.dataset.soulSwitchTarget, switchBtn.dataset.soulSwitchRole);
      return;
    }
    const eraBtn = event.target?.closest?.("[data-soul-era]");
    if (eraBtn && profile.draft) {
      const nextEra = eraBtn.dataset.soulEra;
      const prevEraMeta = WORLDVIEW_ERAS.find(e => e.id === profile.draft.worldview_era);
      const nextDefault = eraBtn.dataset.defaultMetaphor || "零花钱";
      if (!profile.draft.allowance_metaphor
          || (prevEraMeta && profile.draft.allowance_metaphor === prevEraMeta.default_metaphor)) {
        profile.draft.allowance_metaphor = nextDefault;
      }
      profile.draft.worldview_era = nextEra;
      syncDirtyIndicators();
      renderProfile();
      return;
    }
    const pillBtn = event.target?.closest?.("[data-soul-metaphor-pill]");
    if (pillBtn && profile.draft) {
      profile.draft.allowance_metaphor = pillBtn.dataset.soulMetaphorPill || "零花钱";
      syncDirtyIndicators();
      renderProfile();
      return;
    }
    const actionBtn = event.target?.closest?.("[data-soul-profile-action]");
    if (!actionBtn) return;
    const action = actionBtn.dataset.soulProfileAction;
    if (action === "reload") void handleReloadProfile();
    else if (action === "save") void saveProfile(false);
    else if (action === "save-lock") void saveProfile(true);
    else if (action === "refresh") void refreshProfileFromPersona(false);
    else if (action === "force-refresh") void refreshProfileFromPersona(true);
  }

  async function saveBeforeLeave() {
    if (!isDirty()) return true;
    return saveProfile(false);
  }

  function discardChanges() {
    if (profile.data) {
      profile.draft = makeDraftFromData(profile.data);
      profile.baseline = makeDraftFromData(profile.data);
    }
    profile.dirty = false;
    if (profile.root) renderProfile();
    return true;
  }

  function mountProfile(host) {
    if (!host) return;
    if (typeof profile.guardUnregister === "function") {
      try { profile.guardUnregister(); } catch {}
      profile.guardUnregister = null;
    }
    profile.version += 1;
    profile.root = host;
    bindEvents(profile, host, [
      ["input", onProfileInput],
      ["change", onProfileChange],
      ["click", onProfileClick],
    ]);
    profile.guardUnregister = window.CompanionPageGuards?.register?.(
      "soul-profile",
      "角色灵魂画像",
      isDirty,
      {
        fields: computeChangedFields,
        save: saveBeforeLeave,
        discard: discardChanges,
      },
    ) || null;
    void loadProfile(profile.version);
  }

  function unmountProfile() {
    profile.version += 1;
    if (typeof profile.guardUnregister === "function") {
      try { profile.guardUnregister(); } catch {}
      profile.guardUnregister = null;
    }
    unbindEvents(profile);
    profile.root = null;
    profile.dirty = false;
  }

  function mount(host, options = {}) {
    if (options.mode === "profile") return mountProfile(host, options);
    return mountPresets(host, options);
  }

  function unmount() {
    unmountPresets();
    unmountProfile();
  }

  window.CompanionSearchRegistry?.register?.("module.soulPanel", () => [
    {
      group: "soul.presets",
      groupTitle: "主动与联系 · 灵魂预设",
      section: "presets",
      sectionTitle: "开箱即活 · 灵魂预设",
      field: "soul_presets",
      label: "灵魂预设（安静轻伴 / 自然日常 / 热恋高黏）",
      help: "一键预览并原子应用三档主动联系、状态日程、作息日记与衣柜穿搭预设。",
      aliases: ["开箱即活", "三档预设", "安静轻伴", "自然日常", "热恋高黏", "灵魂预设", "lhys"],
      location: {
        next: "manage", tab: "contact",
        root: "#soulPresetsWorkspace",
        selector: "#soulPresetsWorkspace",
        scopeRequirement: "private",
        scopeHint: "灵魂预设为私聊角色专属设置；请切换到私聊窗口后配置。",
      },
    },
    {
      group: "soul.profile",
      groupTitle: "自我 · 角色灵魂画像",
      section: "optin",
      sectionTitle: "行为联动总开关",
      field: "role.soul.profile_enabled",
      label: "角色灵魂画像 · 行为联动总开关（默认关闭）",
      help: "显式控制当前私聊角色是否启用灵魂画像联动主动语音、拍一拍与未回追问节奏；默认关闭，零隐式改写。",
      aliases: ["role.soul.profile_enabled", "灵魂画像总开关", "灵魂画像开关", "行为联动开关", "白盒灵魂开关"],
      location: {
        next: "manage", tab: "governance", subtab: "profile",
        root: "#soulProfileWorkspace",
        selector: "[data-soul-profile-enabled]",
        scopeRequirement: "private",
        scopeHint: "角色灵魂画像总开关仅对私聊角色生效；请切换到私聊窗口后配置。",
      },
    },
    ...TRAIT_SPECS.map(spec => ({
      group: "soul.profile",
      groupTitle: "自我 · 角色灵魂画像",
      section: "traits",
      sectionTitle: "白盒行为参数",
      field: `soul_profile.${spec.key}`,
      label: `角色灵魂画像 · ${spec.label}`,
      help: `${spec.hint}（仅作用于程序节奏与投递策略，绝不向模型提示词注入数值标签）。`,
      aliases: ["灵魂画像", "白盒灵魂", spec.label, spec.low, spec.high, spec.key],
      location: {
        next: "manage", tab: "governance", subtab: "profile",
        root: "#soulProfileWorkspace",
        selector: `[data-soul-slider="${spec.key}"]`,
        scopeRequirement: "private",
        scopeHint: "角色灵魂画像仅对私聊角色生效；请切换到私聊窗口后编辑。",
      },
    })),
    {
      group: "soul.profile",
      groupTitle: "自我 · 角色灵魂画像",
      section: "worldview",
      sectionTitle: "时代与经费称呼",
      field: "soul_profile.worldview_era",
      label: "角色灵魂画像 · 世界观时代",
      help: "配置角色的现代日常、校园青春、古风江湖、奇幻异界或科幻星际时代标签。",
      aliases: ["soul_profile.worldview_era", "worldview_era", "世界观时代", "世界观语境"],
      paths: ["soul_profile.worldview_era"],
      location: {
        next: "manage", tab: "governance", subtab: "profile",
        root: "#soulProfileWorkspace",
        selector: "[data-soul-era-pill], [data-soul-metaphor-input]",
        scopeRequirement: "private",
        scopeHint: "角色灵魂画像仅对私聊角色生效；请切换到私聊窗口后编辑。",
      },
    },
    {
      group: "soul.profile",
      groupTitle: "自我 · 角色灵魂画像",
      section: "worldview",
      sectionTitle: "时代与经费称呼",
      field: "soul_profile.allowance_metaphor",
      label: "角色灵魂画像 · 额度自然称呼",
      help: "额度见底或充裕时，用更贴近角色口吻的生活化称呼（如零花钱、饭卡、银两、金币、星币）替换运维术语。",
      aliases: ["soul_profile.allowance_metaphor", "allowance_metaphor", "额度自然称呼", "零花钱称呼", "经费称呼", "余额称呼", "饭卡", "银两", "金币", "星币"],
      paths: ["soul_profile.allowance_metaphor"],
      location: {
        next: "manage", tab: "governance", subtab: "profile",
        root: "#soulProfileWorkspace",
        selector: "[data-soul-metaphor-input]",
        scopeRequirement: "private",
        scopeHint: "角色灵魂画像仅对私聊角色生效；请切换到私聊窗口后编辑。",
      },
    },
    {
      group: "soul.profile",
      groupTitle: "自我 · 角色灵魂画像",
      section: "worldview",
      sectionTitle: "时代与经费称呼",
      field: "soul_profile.manual_override_lock",
      label: "角色灵魂画像 · 手动微调锁定",
      help: "锁定手动微调后的灵魂画像参数，避免切换或重识人设时被自动覆盖。",
      aliases: ["soul_profile.manual_override_lock", "manual_override_lock", "手动微调锁定", "灵魂锁定", "锁定灵魂画像"],
      paths: ["soul_profile.manual_override_lock"],
      location: {
        next: "manage", tab: "governance", subtab: "profile",
        root: "#soulProfileWorkspace",
        selector: "[data-soul-lock]",
        scopeRequirement: "private",
        scopeHint: "角色灵魂画像仅对私聊角色生效；请切换到私聊窗口后编辑。",
      },
    },
  ]);

  return {
    mount,
    unmount,
    mountPresets,
    unmountPresets,
    mountProfile,
    unmountProfile,
    isDirty,
    changedFields: computeChangedFields,
    saveBeforeLeave,
    discardChanges,
    _helpers: {
      resolveSoulScope,
      soulEndpoint,
      computeBehaviorPreview,
      formatValue,
      formatChangeLabel,
      formatGroupLabel,
      formatLayerLabel,
      TRAIT_SPECS,
      WORLDVIEW_ERAS,
      METAPHOR_SUGGESTIONS,
      KEY_LABELS,
    },
  };
})();
