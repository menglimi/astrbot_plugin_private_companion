"use strict";
window.CompanionHostOptionsPage = (() => {
  const errors = {
    bridge_unavailable: "页面连接尚未就绪，请稍后重试。",
    bridge_timeout: "插件暂时没有响应，请稍后重试。",
    dashboard_identity_required: "请登录 AstrBot Dashboard 后再修改插件设置。",
    staging_not_initialized: "先在「账号与会话」完成初始化，再修改这些设置。",
    staging_host_terminated: "陪伴插件已停止运行，请重新启用后再试。",
    host_options_conflict: "设置已在别处更新。请重新读取后再编辑。",
    host_options_invalid: "设置值不符合范围要求，请检查后重试。",
    host_options_request_invalid: "请求参数包含不支持的字段，请刷新页面后重试。",
    host_options_save_unavailable: "当前 AstrBot 环境不支持从页面保存插件设置。",
    host_options_save_failed: "设置未能写入，请检查插件配置权限。",
    host_options_unavailable: "插件设置暂时不可读取。",
    weather_settings_invalid: "天气配置参数格式有误，请检查后重试。",
    balance_unavailable: "余额查询配置暂时不可用，请稍后重试。",
  };
  const state = {voice: null, poke: null, qqPreReplyReaction: null, qqEmojiReact: null, forwardIntake: null, forwardBounds: {},
    groupToolBudget: null, groupToolBudgetBounds: {max_steps: 256}, groupBanterFastPath: null,
    kvCompaction: null, modelRuntime: null, layaRuntime: null,
    editTokens: {}, draftTokens: {}, applyModes: {}, loading: false,
    error: "", notices: {}, roots: [], extraRoots: [], generation: 0, saving: ""};
  let listeners = [];
  let onStatus = null;

  const esc = value => String(value ?? "").replace(/[&<>"']/g,
    ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]));
  const percent = value => Math.round(Number(value || 0) * 100);
  const unwrap = response => {
    const wrapped = ["ok", "error"].includes(response?.status) && response?.data !== undefined ? response
      : ["ok", "error"].includes(response?.data?.status) && response?.data?.data !== undefined ? response.data : null;
    if (wrapped?.status === "error") {
      const code = wrapped.data?.code || (/^[a-z][a-z0-9_]{2,60}$/.test(wrapped.message || "")
        ? wrapped.message : "host_options_unavailable");
      const error = new Error(errors[code] || errors.host_options_unavailable);
      error.code = code;
      throw error;
    }
    const value = wrapped ? wrapped.data : response;
    if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error(errors.host_options_unavailable);
    return value;
  };
  async function api(method, endpoint, body) {
    const product = window.CompanionProduct;
    const bridge = product?.bridgeNow?.() || (product?.bridgeFor ? await product.bridgeFor() : window.AstrBotPluginPage);
    if (!bridge?.apiGet || !bridge?.apiPost) {
      const error = new Error(errors.bridge_unavailable);error.code = "bridge_unavailable";throw error;
    }
    let timer;
    try {
      const call = method === "GET" ? bridge.apiGet(endpoint) : bridge.apiPost(endpoint, body);
      const response = await Promise.race([call, new Promise((_, reject) => {
        timer = setTimeout(() => {const error = new Error(errors.bridge_timeout);error.code = "bridge_timeout";reject(error);}, 15000);
      })]);
      const value = unwrap(response);
      if (method !== "GET" && !/\/test$/.test(String(endpoint || ""))) {
        const ep = String(endpoint || "");
        const isVoice = ep.includes("/voice");
        const domain = isVoice ? "voice" : ep.includes("/laya") ? "laya" : ep.includes("/model") ? "fn" : "";
        const detail = { source: "host-options", domain, voice: isVoice, endpoint: ep };
        if (typeof product?.emitConfigChanged === "function") product.emitConfigChanged(detail);
        else {
          product?.invalidateGetCache?.();
          window.CompanionWorkbench?.invalidateCache?.();
        }
      }
      return value;
    } finally { clearTimeout(timer); }
  }

  function messageMarkup(group) {
    const notice = state.notices[group] || "";
    return `<p class="host-options-message" role="status" data-host-options-message ${notice ? "" : "hidden"}>${esc(notice)}</p>`;
  }

  function renderVoice() {
    const value = state.voice;
    if (state.loading && !value) return '<p class="host-options-empty" role="status">正在读取语音默认值…</p>';
    if (!value) return `<div class="host-options-empty" role="status"><p>${esc(state.error || "语音设置暂时不可用。")}</p>
      <button type="button" class="button small" data-host-reload>重新读取</button></div>`;
    const base = percent(value.probability);
    const override = (field, title, help) => {
      const inherited = Number(value[field]) < 0;
      const own = inherited ? base : percent(value[field]);
      return `<div class="host-options-row" data-override-row="${field}">
        <div class="host-options-copy"><strong>${title}</strong><small>${help}</small></div>
        <div class="host-options-control">
          <label class="host-options-inherit"><input type="checkbox" name="${field}_inherit" data-inherit-field="${field}"
            data-wb-field="${field}" ${inherited ? "checked" : ""}>继承基础概率（${base}%）</label>
          <label class="host-options-percent" data-value-field="${field}" ${inherited ? "hidden" : ""}>
            <input type="number" name="${field}" min="0" max="100" step="1" inputmode="numeric"
              data-wb-field="${field}" value="${own}" ${inherited ? "disabled" : ""}>
            <span>%</span>
          </label>
        </div>
      </div>`;
    };
    const voiceOpenAttr = window.CompanionCollapsibleState?.openAttr?.("host-options.voice-global", false) || "";
    return `<details class="host-options-panel voice-global" data-collapsible-id="host-options.voice-global" aria-label="全局语音默认值"${voiceOpenAttr}>
      <summary class="voice-global-summary">
        <span class="voice-global-title"><strong>全局语音默认值</strong>
          <small>所有对象共用；保存后需重载陪伴插件才会应用到新回复。</small></span>
        <span class="voice-global-state${value.enabled ? " is-on" : " is-off"}">${value.enabled
          ? `总开关已开启 · 基础概率 ${base}%` : "总开关已关闭"}</span>
      </summary>
      <div class="voice-global-body">
      <nav class="host-options-jumps" aria-label="语音的其他配置位置">
        <a class="button small" href="#manage/models/voice">发音人与音色 · 模型与连接</a>
        <a class="button small" href="#manage/models/voice">试听与语种 · 同上（语音配置）</a>
        <a class="button small" href="#manage/expression/text">分段与发送位置 · 表达 / 文本</a>
      </nav>
      ${!value.enabled ? '<p class="host-options-warning" role="note">语音总开关关闭时，本页窗口设置开启也不会合成。</p>' : ""}
      <form data-host-form="voice" novalidate>
        <div class="host-options-row"><div class="host-options-copy"><strong>允许语音回复</strong>
          <small>全局总开关。对象的「启用语音」也需要打开。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="enabled" data-wb-field="enabled" ${value.enabled ? "checked" : ""}>
            <span>${value.enabled ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>普通回复自主唱歌</strong>
          <small>须通过本轮语音准入，只支持已选的 Fish Audio Drama 3。请保持 AstrBot 与本会话的 TTS 开启，并在 AstrBot 将该会话所用预设的自动转语音概率设为 0；此处不会修改 AstrBot 设置。替代使用时请关闭独立的 SingSing 插件。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="singsing_enabled" data-wb-field="singsing_enabled" ${value.singsing_enabled ? "checked" : ""}>
            <span>${value.singsing_enabled ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>基础触发概率</strong>
          <small>私聊或群聊没有覆盖值时使用。</small></div>
          <label class="host-options-percent"><input type="number" name="probability" min="0" max="100" step="1"
            inputmode="numeric" data-wb-field="probability" value="${base}"><span>%</span></label></div>
        ${override("private_probability", "私聊默认概率", "仅作为未单独设置的私聊对象默认值。")}
        ${override("group_probability", "群聊默认概率", "仅作为未单独设置的群聊对象默认值。")}
        <footer class="host-options-footer">${messageMarkup("voice")}
          <button type="submit" class="button small primary" ${state.saving === "voice" ? "disabled" : ""}>${state.saving === "voice" ? "正在保存…" : "保存语音默认值"}</button>
        </footer>
      </form>
      </div>
    </details>`;
  }

  const POKE_RESPONSE_MODE_OPTIONS = [
    ["independent", "独立判定回复与回戳"],
    ["weighted_pool", "权重随机池"],
    ["after_reply_legacy", "仅回复后再回戳"],
  ];
  const POKE_DECISION_ENGINE_OPTIONS = [
    ["auto_jev", "自动优先 Laya JEV"],
    ["llm", "轻量 LLM 辅助"],
    ["rules_only", "仅概率规则"],
  ];
  const SUPER_POKE_TRIGGER_MODE_OPTIONS = [
    ["laya_semantic", "Laya 语义识别（推荐）"],
    ["hybrid", "语义 + 概率混合"],
    ["probability", "仅固定概率"],
  ];
  const activePokeFields = [
    ["tool_max_times", "主动单次最大连戳（0=不限）", 0, 50, "下"],
    ["tool_rate_limit_per_min", "主动每分钟限频（0=不限）", 0, 300, "次/分"],
    ["poke_pacing_min_ms", "连戳最小节拍", 100, 2000, "毫秒"],
    ["poke_pacing_max_ms", "连戳最大节拍", 100, 3000, "毫秒"],
  ];

  function renderSelectOptions(options, current) {
    return options.map(([val, label]) =>
      `<option value="${esc(val)}" ${current === val ? "selected" : ""}>${esc(label)}</option>`
    ).join("");
  }

  const eggFields = [
    ["super_poke_probability", "彩蛋触发概率", 0, 100, "%"],
    ["super_poke_times", "彩蛋回戳总次数", 2, 5, "下"],
    ["super_poke_cooldown_seconds", "同一人彩蛋间隔", 0, 86400, "秒"],
  ];

  function renderEggControls(values) {
    const fields = eggFields.filter(([key]) => Number.isFinite(values[key]));
    if (!fields.length) return "";
    return `<section class="host-options-subblock" role="group" aria-label="收到戳一戳 · 五连戳彩蛋参数">
      <div class="host-options-subhead"><strong>收到戳一戳 · 彩蛋参数</strong><small>控制彩蛋触发概率、回戳次数与单人冷却间隔</small></div>
      <div class="host-options-metrics-grid">${fields.map(([key, label, low, high, unit]) => {
        const decimal = unit === "%";
        const shown = decimal ? Number((values[key] * 100).toFixed(8)) : values[key];
        return `<label class="host-options-metric-field">
          <strong>${label}</strong>
          <span class="host-options-unit-input">
            <input class="host-options-number" type="number" name="${key}" min="${low}" max="${high}"
              inputmode="${decimal ? "decimal" : "numeric"}" step="${decimal ? "any" : "1"}" value="${shown}"
              data-wb-field="${key}" data-search-key="poke.${key}">
            <span class="host-options-unit">${unit}</span>
          </span>
        </label>`;
      }).join("")}</div>
    </section>`;
  }

  function renderActivePokeControls(values) {
    const fields = activePokeFields.filter(([key]) => Number.isFinite(values[key]));
    if (!fields.length) return "";
    return `<section class="host-options-subblock" role="group" aria-label="主动戳对方 · 连戳与手指节拍参数">
      <div class="host-options-subhead"><strong>主动戳对方 · 连戳与节拍</strong><small>控制单次连戳上限、限频与连戳最小 / 最大节奏间隔</small></div>
      <div class="host-options-metrics-grid is-two-col">${fields.map(([key, label, low, high, unit]) => `<label class="host-options-metric-field">
          <strong>${label}</strong>
          <span class="host-options-unit-input">
            <input class="host-options-number" type="number" name="${key}" min="${low}" max="${high}"
              inputmode="numeric" step="1" value="${values[key]}"
              data-wb-field="${key}" data-search-key="poke.${key}">
            <span class="host-options-unit">${unit}</span>
          </span>
        </label>`).join("")}</div>
    </section>`;
  }

  function pokeHint(value) {
    const seconds = Number(value.super_poke_cooldown_seconds ?? 300);
    const interval = seconds % 60 ? seconds + " 秒" : seconds / 60 + " 分钟";
    const chance = Number(((value.super_poke_probability ?? 0.01) * 100).toFixed(8));
    const count = Number(value.super_poke_times ?? 5);
    if (seconds < 0 || seconds > 86400 || !Number.isInteger(seconds)
        || count < 2 || count > 5 || !Number.isInteger(count) || chance < 0 || chance > 100)
      return "请检查彩蛋的概率、次数和间隔。";
    const when = value.super_poke_back_only_enabled ? "决定回戳时" : "同时回复文字和回戳时";
    if (!value.enabled) return "先开启戳一戳回应。关闭期间保留彩蛋设置。";
    if (!value.trigger_probability || !value.back_probability || !chance)
      return "回复、回戳或彩蛋概率为 0 时，彩蛋不会触发。";
    if (value.back_times >= count) return "常规回戳次数已达到彩蛋次数，保持原次数。";
    return when + "有 " + chance + "% 的机会共戳 " + count + " 下。同一会话间隔 1 分钟。"
      + (seconds > 60 ? "同一个人间隔 " + interval + "。" : "");
  }
  function renderPoke() {
    const value = state.poke;
    if (state.loading && !value) return '<p class="host-options-empty" role="status">正在读取戳一戳回应设置…</p>';
    if (!value) return `<div class="host-options-empty" role="status"><p>${esc(state.error || "戳一戳回应设置暂时不可用。")}</p>
      <button type="button" class="button small" data-host-reload>重新读取</button></div>`;
    const replies = value.replies.map(esc).join("\n");
    const responseMode = POKE_RESPONSE_MODE_OPTIONS.some(([val]) => val === value.poke_response_mode)
      ? value.poke_response_mode : "independent";
    const decisionEngine = POKE_DECISION_ENGINE_OPTIONS.some(([val]) => val === value.poke_decision_engine)
      ? value.poke_decision_engine : "auto_jev";
    return `<section id="pokePolicySection" class="host-options-panel" aria-label="收到戳一戳回应">
      <header class="host-options-heading"><div><h3>收到戳一戳</h3>
        <p>仅响应已配置目标发给当前 Bot 的 OneBot 戳一戳。保存后立即生效。</p></div></header>
      <aside class="laya-hub-jump-banner is-compact" role="note" aria-label="Laya 决策控制中心入口"><span class="laya-hub-jump-copy"><span>所有 Laya / JEV 开关（含戳一戳决策与 QQ 回复前表情）现已汇总至「决策 → Laya 控制中心」，可一键统调</span></span><button type="button" class="laya-hub-jump-btn" data-laya-hub-jump data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">前往控制中心 ›</button></aside>
      <form data-host-form="poke" novalidate>
        <div class="host-options-row"><div class="host-options-copy"><strong>回应收到的戳一戳</strong>
          <small>关闭后仍可单独保留下方短句和概率设置。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="enabled" data-wb-field="enabled" ${value.enabled ? "checked" : ""}>
            <span>${value.enabled ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>戳一戳响应模式</strong>
          <small>独立判定支持纯回戳不发文字、仅回文字、双响应或忽略；权重随机池按回复/回戳概率分配四类结果；旧模式仅在决定文字回复后再判定是否回戳。</small></div>
          <select class="host-options-select" name="poke_response_mode" data-wb-field="poke_response_mode">${renderSelectOptions(POKE_RESPONSE_MODE_OPTIONS, responseMode)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>戳一戳智能决策引擎</strong>
          <small>自动优先 Laya JEV 时结合当前状态与场景做四选一及流 B 前置门控（不可用时静默回退本地概率规则）；轻量 LLM 复用任务模型路由；仅概率规则全程零模型开销。</small></div>
          <select class="host-options-select" name="poke_decision_engine" data-wb-field="poke_decision_engine">${renderSelectOptions(POKE_DECISION_ENGINE_OPTIONS, decisionEngine)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>回复概率</strong>
          <small>决定收到戳一戳后是否发送文字回复（独立判定与权重随机池下与回戳概率相互解耦）。</small></div>
          <label class="host-options-percent"><input type="number" name="trigger_probability" min="0" max="100" step="1"
            inputmode="numeric" data-wb-field="trigger_probability" value="${percent(value.trigger_probability)}"><span>%</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>回戳概率</strong>
          <small>平台支持时，按响应模式决定是否戳回去；独立判定与权重随机池下支持「仅回戳不发文字」。</small></div>
          <label class="host-options-percent"><input type="number" name="back_probability" min="0" max="100" step="1"
            inputmode="numeric" data-wb-field="back_probability" value="${percent(value.back_probability)}"><span>%</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>连续回戳次数</strong>
          <small>命中回戳后连续戳回对方的次数。</small></div>
          <input class="host-options-number" type="number" name="back_times" min="1" max="5" step="1"
            inputmode="numeric" data-wb-field="back_times" value="${value.back_times}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>五连戳彩蛋</strong>
          <small>同时命中文字回复与回戳时有小概率触发。群聊和同一发起人各有触发间隔。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="super_poke_enabled" data-wb-field="super_poke_enabled" data-search-key="poke.super_poke_enabled" aria-label="五连戳彩蛋" ${value.super_poke_enabled ? "checked" : ""}>
            <span>${value.super_poke_enabled ? "已开启" : "已关闭"}</span></label></div>
        ${typeof value.super_poke_back_only_enabled === "boolean" ? `
        <div class="host-options-row"><div class="host-options-copy"><strong>只回戳也能触发彩蛋</strong>
          <small>开启五连戳后生效。原本只回戳时，抽中也不加文字。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="super_poke_back_only_enabled"
            data-wb-field="super_poke_back_only_enabled" data-search-key="poke.super_poke_back_only_enabled"
            aria-label="只回戳也能触发彩蛋" ${value.super_poke_back_only_enabled ? "checked" : ""}>
            <span>${value.super_poke_back_only_enabled ? "已开启" : "已关闭"}</span></label></div>` : ""}
        ${typeof value.super_poke_trigger_mode === "string" ? `
        <div class="host-options-row"><div class="host-options-copy"><strong>五连戳彩蛋触发方式</strong>
          <small>Laya 语义识别会在撒娇或调皮气氛下自然触发五连戳；混合模式同时保留小概率彩蛋；仅固定概率完全按上方百分比抽取。</small></div>
          <select class="host-options-select" name="super_poke_trigger_mode" data-wb-field="super_poke_trigger_mode" data-search-key="poke.super_poke_trigger_mode">${renderSelectOptions(SUPER_POKE_TRIGGER_MODE_OPTIONS, SUPER_POKE_TRIGGER_MODE_OPTIONS.some(([v]) => v === value.super_poke_trigger_mode) ? value.super_poke_trigger_mode : "laya_semantic")}</select></div>` : ""}
        ${renderEggControls(value)}
        ${renderActivePokeControls(value)}
        <div class="host-options-row"><div class="host-options-copy"><strong>模型即兴回复</strong>
          <small>开启后由戳一戳专用模型生成短回复，生成失败时使用预设短句。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="model_reply_enabled" data-wb-field="model_reply_enabled" ${value.model_reply_enabled ? "checked" : ""}>
            <span>${value.model_reply_enabled ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>模型回复概率</strong>
          <small>在已决定回应的戳一戳中，命中后使用模型生成。</small></div>
          <label class="host-options-percent"><input type="number" name="model_reply_probability" min="0" max="100" step="1"
            inputmode="numeric" data-wb-field="model_reply_probability" value="${percent(value.model_reply_probability)}"><span>%</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>拍一拍上下文接话</strong>
          <small>默认关闭，仅群聊生效：拍一拍发生数秒后，模型查看最近几条群消息，有需要接的话题才回一句，否则保持安静。与上面的拍一拍回应相互独立。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="context_reply_enabled" data-wb-field="context_reply_enabled" ${value.context_reply_enabled ? "checked" : ""}>
            <span>${value.context_reply_enabled ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>上下文接话延迟秒数</strong>
          <small>拍一拍后等待多少秒再查看群消息。0 = 瞬时快照（立即读取，先拍后说的话来不及进入上下文）；1–30 秒 = 等待后读取。</small></div>
          <input class="host-options-number" type="number" name="context_delay_seconds" min="0" max="30" step="1"
            inputmode="numeric" data-wb-field="context_delay_seconds" value="${value.context_delay_seconds}"></div>
        <label class="host-options-replies"><span><strong>可选回复</strong><small>每行一句，1–20 句；每句最多 120 字。</small></span>
          <textarea name="replies" rows="4" maxlength="2500" data-wb-field="replies">${replies}</textarea></label>
        <footer class="host-options-footer">${messageMarkup("poke")}
          <button type="submit" class="button small primary" ${state.saving === "poke" ? "disabled" : ""}>${state.saving === "poke" ? "正在保存…" : "保存戳一戳设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  function renderForwardIntake() {
    const value = state.forwardIntake;
    if (state.loading && !value) return '<p class="host-options-empty" role="status">正在读取合并转发设置…</p>';
    if (!value) return `<div class="host-options-empty" role="status"><p>${esc(state.error || "合并转发设置暂时不可用。")}</p>
      <button type="button" class="button small" data-host-reload>重新读取</button></div>`;
    const fields = [
      ["max_forwards", "单条消息最大转发数", "条"],
      ["max_nodes", "单次最多展开节点数", "个节点"],
      ["max_depth", "最大嵌套深度", "层"],
    ];
    return `<section class="host-options-panel host-options-panel-forwards" aria-label="合并转发全局解析上限">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">全局解析上限</span>
          <h3>合并转发理解</h3>
          <p>保护上下文长度与解析耗时；以下数值对所有会话统一生效，保存后应用于下一条合并转发消息。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 立即生效</span>
      </header>
      <form data-host-form="forward_intake" novalidate>
        <div class="host-options-metrics-grid">
          ${fields.map(([name, title, unit]) => `<label class="host-options-metric-field">
            <span class="host-options-copy"><strong>${title}</strong><small>范围 1–${state.forwardBounds[name]} ${unit}</small></span>
            <span class="host-options-unit-input">
              <input class="host-options-number" type="number" name="${name}" min="1" max="${state.forwardBounds[name]}"
                step="1" inputmode="numeric" data-wb-field="${name}" value="${value[name]}">
              <span class="host-options-unit">${unit}</span>
            </span>
          </label>`).join("")}
        </div>
        <div class="host-options-row host-options-row-switch"><div class="host-options-copy"><strong>展开嵌套合并转发</strong>
          <small>关闭时保留未展开提示，不读取内部节点。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="parse_nested" data-wb-field="parse_nested" ${value.parse_nested ? "checked" : ""}>
            <span>${value.parse_nested ? "已开启" : "已关闭"}</span></label></div>
        <footer class="host-options-footer">${messageMarkup("forward_intake")}
          <button type="submit" class="button small primary" ${state.saving === "forward_intake" ? "disabled" : ""}>
            ${state.saving === "forward_intake" ? "正在保存…" : "保存合并转发设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  const QQ_REACTION_PICKER_OPTIONS = [
    ["auto_jev", "优先 Laya 动态选表情"],
    ["hybrid", "向量匹配 + Laya"],
    ["embedding", "仅向量匹配"],
    ["static", "固定表情编号"],
  ];
  const QQ_REACTION_SEMANTICS_OPTIONS = [
    ["auto", "自动区分处理状态与情感"],
    ["processing_ack", "处理中提示"],
    ["emotional_keep", "保留情感表情"],
  ];
  const QQ_REACTION_CHANNEL_OPTIONS = [
    ["group_only", "仅群聊"],
    ["all", "群聊与私聊"],
  ];
  const QQ_REACTION_SCOPE_OPTIONS = [
    ["all", "所有会话"],
    ["companion", "仅陪伴对象"],
  ];

  function renderQqReaction() {
    const value = state.qqPreReplyReaction;
    if (!value) return "";
    const selectedMode = value.picker_mode === "fixed" ? "static" : value.picker_mode;
    const pickerOptions = QQ_REACTION_PICKER_OPTIONS.filter(([mode]) =>
      ["auto_jev", "static", selectedMode].includes(mode) || value.supported_picker_modes?.includes(mode));
    const pickerMode = pickerOptions.some(([mode]) => mode === selectedMode) ? selectedMode : "auto_jev";
    const scope = value.scope === "companion" ? "companion" : "all";
    const semantics = value.semantics_mode || "auto";
    const channels = value.channel_scope || "group_only";
    const emojiId = Number.isInteger(Number(value.emoji_id)) ? Number(value.emoji_id) : 212;
    return `<section id="qqReactionPolicySection" class="host-options-panel" aria-label="QQ 消息气泡贴回应（回复前）">
      <header class="host-options-heading"><div><h3>QQ 消息气泡贴回应（回复前）</h3>
        <p>NapCat / OneBot v11 确认进入回复后先在原消息上贴表情，保存后立即生效。</p></div></header>
      <form data-host-form="qq_pre_reply_reaction" novalidate>
        <div class="host-options-row"><div class="host-options-copy"><strong>开启回复前气泡贴表情</strong>
          <small>关闭后回复前不再贴表情。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="enabled" data-wb-field="enabled" ${value.enabled ? "checked" : ""}>
            <span>${value.enabled ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>贴表情用途</strong>
          <small>处理中提示使用固定表情。情感表情贴上后会保留。</small></div>
          <select class="host-options-select" name="semantics_mode" data-wb-field="semantics_mode">${renderSelectOptions(QQ_REACTION_SEMANTICS_OPTIONS, semantics)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>贴表情选择方式</strong>
          <small>向量模式使用语义服务配置的向量模型。混合模式在向量服务不可用时使用 Laya。</small></div>
          <select class="host-options-select" name="picker_mode" data-wb-field="picker_mode">${renderSelectOptions(pickerOptions, pickerMode)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>固定 / 兜底 QQ 表情编号</strong>
          <small>常用编号有 212（托腮）和 76（赞）。</small></div>
          <input class="host-options-number" type="number" name="emoji_id" min="0" max="1114111" step="1"
            inputmode="numeric" data-wb-field="emoji_id" value="${emojiId}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>生效范围</strong>
          <small>控制全部会话生效还是仅对陪伴对象生效。</small></div>
          <select class="host-options-select" name="scope" data-wb-field="scope">${renderSelectOptions(QQ_REACTION_SCOPE_OPTIONS, scope)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>适用会话渠道</strong>
          <small>部分 QQ 适配器只支持在群聊贴表情。</small></div>
          <select class="host-options-select" name="channel_scope" data-wb-field="channel_scope">${renderSelectOptions(QQ_REACTION_CHANNEL_OPTIONS, channels)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>回复后撤回处理中表情</strong>
          <small>发送回复后移除处理中提示。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="clear_after_reply" data-wb-field="clear_after_reply" ${value.clear_after_reply ? "checked" : ""}>
            <span>${value.clear_after_reply ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>告知模型已贴的情感表情</strong>
          <small>贴表情成功后，在当轮上下文中记录表情，方便模型自然接话。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="turn_note_enabled" data-wb-field="turn_note_enabled" ${value.turn_note_enabled !== false ? "checked" : ""}>
            <span>${value.turn_note_enabled !== false ? "已开启" : "已关闭"}</span></label></div>
        <footer class="host-options-footer">${messageMarkup("qq_pre_reply_reaction")}
          <button type="submit" class="button small primary" ${state.saving === "qq_pre_reply_reaction" ? "disabled" : ""}>${state.saving === "qq_pre_reply_reaction" ? "正在保存…" : "保存贴回应设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  function renderQqEmojiReact() {
    const value = state.qqEmojiReact;
    if (!value) return "";
    const intVal = (key, fallback) => Number.isInteger(Number(value[key])) ? Number(value[key]) : fallback;
    const maxPerTurn = intVal("max_per_turn", 0);
    const maxPerMessage = intVal("max_per_message", 0);
    const maxMessagesPerTurn = intVal("max_messages_per_turn", 0);
    const rateLimit = intVal("group_rate_limit_per_min", 40);
    const pacingMin = intVal("pacing_min_ms", 220);
    const pacingMax = intVal("pacing_max_ms", 450);
    const allowPrivate = Boolean(value.allow_private);
    return `<section id="qqEmojiReactPolicySection" class="host-options-panel" aria-label="QQ 主动贴表情（工具）">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">气泡互动工具</span>
          <h3>QQ 主动贴表情（工具）</h3>
          <p>控制角色调用 qq_emoji_react 给消息气泡贴表情的上限、防风控限频与连贴节奏；多项上限设为 0 即不限制，贴满 QQ 单条消息真实上限（约 20 枚，65001）后自动优雅收口。保存后立即生效。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 立即生效</span>
      </header>
      <form data-host-form="qq_emoji_react" novalidate>
        <div class="host-options-row"><div class="host-options-copy"><strong>单轮最多贴表情数</strong>
          <small>范围 0–200；默认 0 表示不限制，随角色心意与 QQ 协议自然上限。</small></div>
          <input class="host-options-number" type="number" name="max_per_turn" min="0" max="200" step="1"
            inputmode="numeric" data-wb-field="max_per_turn" value="${maxPerTurn}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>单条消息最多贴表情数</strong>
          <small>范围 0–50；默认 0 表示跟随 QQ 协议真实上限（约 20 枚，触发 65001 后自动收口）。</small></div>
          <input class="host-options-number" type="number" name="max_per_message" min="0" max="50" step="1"
            inputmode="numeric" data-wb-field="max_per_message" value="${maxPerMessage}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>单轮最多跨消息数</strong>
          <small>范围 0–20；默认 0 表示不限制（自然受同群最近 12 条消息白名单约束）。</small></div>
          <input class="host-options-number" type="number" name="max_messages_per_turn" min="0" max="20" step="1"
            inputmode="numeric" data-wb-field="max_messages_per_turn" value="${maxMessagesPerTurn}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>同群每分钟防风控上限</strong>
          <small>范围 0–240；默认 40 次/分（足够一次贴满单条消息并兼顾日常互动），0 表示关闭插件侧限频。</small></div>
          <input class="host-options-number" type="number" name="group_rate_limit_per_min" min="0" max="240" step="1"
            inputmode="numeric" data-wb-field="group_rate_limit_per_min" value="${rateLimit}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>连贴最小点击间隔（毫秒）</strong>
          <small>范围 0–2000 ms；默认 220，长连贴（≥10 枚）自动温和退避保护账号。</small></div>
          <input class="host-options-number" type="number" name="pacing_min_ms" min="0" max="2000" step="10"
            inputmode="numeric" data-wb-field="pacing_min_ms" value="${pacingMin}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>连贴最大点击间隔（毫秒）</strong>
          <small>范围 0–2000 ms；默认 450，须大于等于最小间隔，均设为 0 可关闭人工停顿。</small></div>
          <input class="host-options-number" type="number" name="pacing_max_ms" min="0" max="2000" step="10"
            inputmode="numeric" data-wb-field="pacing_max_ms" value="${pacingMax}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>允许私聊贴表情</strong>
          <small>默认关闭。多数 OneBot v11 / NapCat 实现的 set_msg_emoji_like 仅支持群聊，私聊调用会触发报错；适配器支持时可按需开启。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="allow_private" data-wb-field="allow_private" ${allowPrivate ? "checked" : ""}>
            <span>${allowPrivate ? "已开启" : "已关闭"}</span></label></div>
        <footer class="host-options-footer">${messageMarkup("qq_emoji_react")}
          <button type="submit" class="button small primary" ${state.saving === "qq_emoji_react" ? "disabled" : ""}>${state.saving === "qq_emoji_react" ? "正在保存…" : "保存主动贴表情设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  function renderGroupToolBudget() {
    const value = state.groupToolBudget;
    if (state.loading && !value) return '<p class="host-options-empty" role="status">正在读取群聊工具步数设置…</p>';
    if (!value) return `<div class="host-options-empty" role="status"><p>${esc(state.error || "群聊工具步数设置暂时不可用。")}</p>
      <button type="button" class="button small" data-host-reload>重新读取</button></div>`;
    const maxSteps = Number.isInteger(Number(state.groupToolBudgetBounds?.max_steps))
      ? Number(state.groupToolBudgetBounds.max_steps) : 256;
    const current = Number.isInteger(Number(value.group_max_tool_steps)) ? Number(value.group_max_tool_steps) : 0;
    return `<section id="groupToolBudgetSection" class="host-options-panel" aria-label="群聊单轮工具步数上限">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">群聊运行保护</span>
          <h3>群聊单轮工具步数上限</h3>
          <p>可选限制群聊单轮最多执行几轮工具调用，避免单次问答反复查工具长时间占用群聊队列。私聊与后台子代理不受此项影响。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 下轮生效</span>
      </header>
      <form data-host-form="group_tool_budget" novalidate>
        <div class="host-options-row">
          <div class="host-options-copy">
            <strong>群聊单轮工具步数上限</strong>
            <small>默认 0（跟随 AstrBot 全局上限，不额外限制）；填写 1–${maxSteps} 时仅对群聊普通回复生效，达到上限后自动引导模型直接收敛作答。</small>
          </div>
          <span class="host-options-unit-input">
            <input class="host-options-number" type="number" name="group_max_tool_steps" min="0" max="${maxSteps}"
              step="1" inputmode="numeric" data-wb-field="group_max_tool_steps" value="${current}">
            <span class="host-options-unit">步</span>
          </span>
        </div>
        <footer class="host-options-footer">${messageMarkup("group_tool_budget")}
          <button type="submit" class="button small primary" ${state.saving === "group_tool_budget" ? "disabled" : ""}>
            ${state.saving === "group_tool_budget" ? "正在保存…" : "保存群聊步数上限"}</button>
        </footer>
      </form>
    </section>`;
  }

  const BANTER_THINKING_OPTIONS = [
    ["inherit", "沿用模型默认思考档位"],
    ["low", "低思考档（推荐，兼顾灵动与延迟）"],
    ["minimal", "极简思考档"],
    ["off", "关闭思考（纯直出）"],
  ];

  function renderGroupBanterFastPath() {
    const value = state.groupBanterFastPath;
    if (state.loading && !value) return '<p class="host-options-empty" role="status">正在读取群聊轻快纯聊通道设置…</p>';
    if (!value) return "";
    const enabled = value.group_banter_fast_path_enabled === true;
    const providerId = String(value.group_banter_fast_path_provider_id || "");
    const thinkingMode = String(value.group_banter_fast_path_thinking_mode || "inherit");
    const maxTurns = Number.isInteger(Number(value.group_banter_fast_path_max_turns))
      ? Number(value.group_banter_fast_path_max_turns) : 30;
    return `<section id="groupBanterFastPathSection" class="host-options-panel" aria-label="群聊轻快纯聊通道">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">群聊低延迟纯聊</span>
          <h3>群聊轻快纯聊通道</h3>
          <p>仅对 Laya 判定为轻松闲聊/玩梗、且完全无需查记忆或调用工具的群聊轮次生效：留空沿用主模型时只调整思考强度，保留原有提示词和工具；指定独立快模型时自动启用零工具极简纯聊模式。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 下轮生效</span>
      </header>
      <form data-host-form="group_banter_fast_path" novalidate>
        <label class="host-options-row">
          <span class="host-options-copy">
            <strong>启用群聊轻快纯聊通道</strong>
            <small>默认关闭；留空沿用主模型时仅下调思考档位不改提示词与工具，填写独立快模型时启用只读出站零工具极简纯聊；严肃、求助、情绪低落或需查记忆时自动回退完整通道。</small>
          </span>
          <span class="host-options-switch">
            <input type="checkbox" role="switch" name="group_banter_fast_path_enabled"
              data-wb-field="group_banter_fast_path_enabled" data-search-key="runtime.group_banter_fast_path_enabled"
              ${enabled ? "checked" : ""}>
            <span>${enabled ? "已开启" : "已关闭"}</span>
          </span>
        </label>
        <label class="host-options-row">
          <span class="host-options-copy">
            <strong>纯聊通道思考强度档位</strong>
            <small>控制纯聊轮次的推理思考深度；留空沿用主模型时推荐「低思考档（low）」，在不破坏前缀缓存的前提下更快接梗。</small>
          </span>
          <select class="host-options-select" name="group_banter_fast_path_thinking_mode"
            data-wb-field="group_banter_fast_path_thinking_mode" data-search-key="runtime.group_banter_fast_path_thinking_mode">
            ${BANTER_THINKING_OPTIONS.map(([val, label]) => `<option value="${esc(val)}" ${thinkingMode === val ? "selected" : ""}>${esc(label)}</option>`).join("")}
          </select>
        </label>
        <label class="host-options-row">
          <span class="host-options-copy">
            <strong>纯聊通道保留历史轮数</strong>
            <small>仅在指定独立快模型进入零工具纯聊模式时生效：在只读出站投影中保留最近 N 轮纯对话上下文（12–60 轮，默认 30），绝不改动持久化聊天记录。</small>
          </span>
          <span class="host-options-unit-input">
            <input class="host-options-number" type="number" name="group_banter_fast_path_max_turns" min="12" max="60"
              step="1" inputmode="numeric" data-wb-field="group_banter_fast_path_max_turns"
              data-search-key="runtime.group_banter_fast_path_max_turns" value="${maxTurns}">
            <span class="host-options-unit">轮</span>
          </span>
        </label>
        <label class="host-options-row">
          <span class="host-options-copy">
            <strong>独立快模型 Provider ID（可选）</strong>
            <small>留空沿用当前主模型（推荐，只调整思考强度，便于复用前缀缓存）；填写已配置的轻量 Provider ID 时自动启用零工具极简纯聊模式。</small>
          </span>
          <input class="host-options-text" type="text" name="group_banter_fast_path_provider_id" maxlength="256"
            placeholder="留空沿用主模型" data-wb-field="group_banter_fast_path_provider_id"
            data-search-key="runtime.group_banter_fast_path_provider_id" value="${esc(providerId)}">
        </label>
        <footer class="host-options-footer">${messageMarkup("group_banter_fast_path")}
          <button type="submit" class="button small primary" ${state.saving === "group_banter_fast_path" ? "disabled" : ""}>
            ${state.saving === "group_banter_fast_path" ? "正在保存…" : "保存纯聊通道设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  const KV_COMPACTION_MODE_OPTIONS = [
    ["warm_llm", "后台生成语义摘要（推荐）"],
    ["extractive", "零调用快速截断（纯本地规则）"],
  ];

  const KV_COMPACTION_PRIMARY_FIELDS = [
    {field: "kv_history_compaction_group_enabled", label: "群聊热缓存异步对话压缩", kind: "bool",
      help: "群聊长对话触达触发比例后，在后台利用热缓存异步提炼滚动摘要，下一轮原地无缝切换且绝不改动持久化聊天记录。"},
    {field: "kv_history_compaction_private_enabled", label: "私聊热缓存异步对话压缩", kind: "bool",
      help: "私聊独立开关，按需开启；默认关闭以保留完整私聊上下文细节。"},
    {field: "kv_history_compaction_mode", label: "对话压缩摘要方式", kind: "enum", choices: KV_COMPACTION_MODE_OPTIONS,
      help: "热缓存语义摘要复用主模型相同静态前缀命中热缓存；快速截断不发起额外模型调用。"},
    {field: "kv_history_compaction_trigger_ratio", label: "按模型上限自动触发比例", kind: "float", min: 0.3, max: 0.95, step: "any",
      help: "自动读取当前对话模型的真实上下文上限（0.30–0.95，默认 0.75 即 75% 时后台预热压缩）。"},
    {field: "kv_history_compaction_provider_id", label: "压缩摘要独立模型 Provider ID（可选）", kind: "str", placeholder: "留空复用主模型（享热缓存，推荐）",
      help: "留空时复用当前主模型并保持 KV 缓存热读；填写指定 Provider ID 时改由该模型独立生成摘要。"},
    {field: "kv_history_compaction_timeout_seconds", label: "后台异步压缩超时上限", kind: "float", min: 5, max: 180, step: "any", unit: "秒",
      help: "单次后台压缩任务最长等待秒数（5–180 秒，默认 45 秒），超时安全回退不阻塞回复。"},
  ];

  const KV_COMPACTION_ADVANCED_FIELDS = [
    {field: "kv_history_compaction_private_max_messages", label: "私聊手动消息数上限（可选）", kind: "int", min: 0, max: 2000, unit: "条",
      help: "默认 0（自动跟随当前模型真实上下文上限，推荐）；填写正整数时作为额外上限。"},
    {field: "kv_history_compaction_private_max_chars", label: "私聊手动字符数上限（可选）", kind: "int", min: 0, max: 4000000, unit: "字",
      help: "默认 0（自动跟随当前模型真实上下文上限，推荐）；填写正整数时作为额外上限。"},
    {field: "kv_history_compaction_group_max_messages", label: "群聊手动消息数上限（可选）", kind: "int", min: 0, max: 2000, unit: "条",
      help: "默认 0（自动跟随当前模型真实上下文上限，推荐）；填写正整数时作为额外上限。"},
    {field: "kv_history_compaction_group_max_chars", label: "群聊手动字符数上限（可选）", kind: "int", min: 0, max: 4000000, unit: "字",
      help: "默认 0（自动跟随当前模型真实上下文上限，推荐）；填写正整数时作为额外上限。"},
    {field: "kv_history_compaction_enabled", label: "旧版历史阶梯压缩总开关（兼容）", kind: "bool",
      help: "切换上方私聊/群聊独立开关时会自动同步此项；旧版配置仅开启此项时双渠道同步生效。"},
    {field: "kv_history_compaction_max_messages", label: "快速截断兜底最大消息数", kind: "int", min: 2, max: 500, unit: "条",
      help: "extractive 快速截断或未提供模型上限时的消息条数阈值（2–500，默认 40）。"},
    {field: "kv_history_compaction_max_chars", label: "快速截断兜底最大字符数", kind: "int", min: 500, max: 500000, unit: "字",
      help: "extractive 快速截断或未提供模型上限时的字符数阈值（500–500000，默认 24000）。"},
    {field: "kv_history_compaction_step_ratio", label: "快速截断每步保留比例", kind: "float", min: 0.05, max: 0.8, step: "any",
      help: "每次压缩保留的最近原文占比（0.05–0.80，默认 0.20）。"},
  ];

  function kvFieldMarkup(spec, value) {
    const raw = value[spec.field];
    const attrs = `name="${spec.field}" data-wb-field="${spec.field}" data-search-key="runtime.${spec.field}" aria-label="${esc(spec.label)}"`;
    let control = "";
    if (spec.kind === "bool") {
      const checked = raw === true;
      control = `<span class="host-options-switch"><input type="checkbox" role="switch" ${attrs} ${checked ? "checked" : ""}><span>${checked ? "已开启" : "已关闭"}</span></span>`;
    } else if (spec.kind === "enum") {
      control = `<select class="host-options-select" ${attrs}>${spec.choices.map(([val, text]) => `<option value="${esc(val)}" ${String(raw) === val ? "selected" : ""}>${esc(text)}</option>`).join("")}</select>`;
    } else if (spec.kind === "str") {
      control = `<input class="host-options-text" type="text" ${attrs} maxlength="256" placeholder="${esc(spec.placeholder || "")}" value="${esc(raw ?? "")}">`;
    } else {
      const step = spec.step ?? "1";
      const input = `<input class="host-options-number" type="number" ${attrs} min="${spec.min}" max="${spec.max}" step="${step}" inputmode="${spec.kind === "int" ? "numeric" : "decimal"}" value="${esc(raw ?? 0)}">`;
      control = spec.unit ? `<span class="host-options-unit-input">${input}<span class="host-options-unit">${esc(spec.unit)}</span></span>` : input;
    }
    return `<label class="host-options-row"><span class="host-options-copy"><strong>${esc(spec.label)}</strong><small>${esc(spec.help)}</small></span>${control}</label>`;
  }

  function renderKvCompaction() {
    const value = state.kvCompaction;
    if (state.loading && !value) return '<p class="host-options-empty" role="status">正在读取热缓存异步对话压缩设置…</p>';
    if (!value) return `<div class="host-options-empty" role="status"><p>${esc(state.error || "热缓存异步对话压缩设置暂时不可用。")}</p>
      <button type="button" class="button small" data-host-reload>重新读取</button></div>`;
    return `<section id="kvCompactionSection" class="host-options-panel" aria-label="热缓存异步对话压缩">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">缓存治理 / 长对话保鲜</span>
          <h3>热缓存异步对话压缩</h3>
          <p>按当前对话模型真实上下文上限自动触发（默认 75%），在后台利用热缓存异步提炼滚动摘要，不阻塞当轮回复、不破坏前缀缓存、不改动持久化历史。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 下轮生效</span>
      </header>
      <form data-host-form="kv_history_compaction" novalidate>
        ${(value.kv_history_compaction_group_enabled || value.kv_history_compaction_private_enabled)
          ? '<p class="host-options-callout" role="note">已启用热缓存异步压缩：触发后将在 75%（或下方手动字符上限）先于 AstrBot 核心 82% 压缩生效；1M 超长上下文模型建议按需设置手动字符上限（如 60,000–100,000）以免长上下文膨胀。</p>'
          : ""}
        ${KV_COMPACTION_PRIMARY_FIELDS.map(spec => kvFieldMarkup(spec, value)).join("")}
        <details class="host-options-advanced" data-collapsible-id="kv-compaction-manual-caps"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr("kv-compaction-manual-caps", false) : ""}>
          <summary>高级手动上限与旧版兼容参数（默认 0 自动跟随模型窗口）</summary>
          <div class="host-options-advanced-body">
            ${KV_COMPACTION_ADVANCED_FIELDS.map(spec => kvFieldMarkup(spec, value)).join("")}
          </div>
        </details>
        <footer class="host-options-footer">${messageMarkup("kv_history_compaction")}
          <button type="submit" class="button small primary" ${state.saving === "kv_history_compaction" ? "disabled" : ""}>
            ${state.saving === "kv_history_compaction" ? "正在保存…" : "保存热缓存压缩设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  const ASYNC_SUBAGENT_FIELDS = [
    {field: "pre_first_token_steering_enabled", searchKey: "runtime.pre_first_token_steering_enabled",
      label: "首字发出前实时补话打断", kind: "bool",
      help: "模型开始吐字前若用户补发新消息或撤回，优雅收口并合并最新话头，不再回复过时内容。"},
    {field: "async_subagent_research_enabled", searchKey: "runtime.async_subagent_research_enabled",
      label: "重检索异步后台协查", kind: "bool",
      help: "允许复杂网页/长文检索转入后台协查线程并行完成，前台先自然搭话不干等。"},
    {field: "async_subagent_max_concurrent", searchKey: "runtime.async_subagent_max_concurrent",
      label: "后台协查每角色并发上限", kind: "int", min: 1, max: 8, unit: "个",
      help: "同一角色同时运行的异步后台协查任务数上限（1–8，默认 3）。"},
    {field: "async_subagent_timeout_seconds", searchKey: "runtime.async_subagent_timeout_seconds",
      label: "异步后台协查总超时", kind: "int", min: 15, max: 600, unit: "秒",
      help: "单次后台协查的最长等待秒数（15–600 秒，默认 180 秒），超时后自动收口。"},
    {field: "async_subagent_max_steps", searchKey: "runtime.async_subagent_max_steps",
      label: "异步后台协查最大步数", kind: "int", min: 1, max: 20, unit: "步",
      help: "限制单个后台协查任务最多调用多少步工具（1–20 步，默认 8 步），避免无效空转。"},
  ];

  const SEMANTIC_DEBOUNCE_FIELDS = [
    {field: "semantic_debounce_threshold", searchKey: "private_debounce_semantic.threshold",
      label: "私聊语义防抖完整性阈值", kind: "open_unit", min: 0.05, max: 1.0, step: "0.05",
      help: "判定对方已经说完的语义置信度阈值（0.05–1.00，默认 0.80）；越高越倾向多等一句。"},
    {field: "semantic_debounce_maximum_wait_ms", searchKey: "private_debounce_semantic.maximum_wait_ms",
      label: "未说完时最长等待时间", kind: "int", min: 10, max: 120000, unit: "毫秒",
      help: "判定尚未说完时最多额外等待的毫秒数（10–120000 毫秒，默认 15000）。"},
    {field: "semantic_debounce_inference_timeout_ms", searchKey: "private_debounce_semantic.inference_timeout_ms",
      label: "本地语义推理超时上限", kind: "int", min: 10, max: 10000, unit: "毫秒",
      help: "语义完整性判断的超时保护（10–10000 毫秒，默认 1500），超时安全回退普通防抖。"},
    {field: "semantic_debounce_model_dir", searchKey: "private_debounce_semantic.model_dir",
      label: "本地 ONNX 模型目录（可选）", kind: "str", maxLen: 512, placeholder: "留空使用默认模型目录或 Laya 语义判定",
      help: "仅在防抖模式选择本地 ONNX 时填写；填写包含模型权重的本地目录路径。"},
  ];

  const REASONING_TRIM_FIELDS = [
    {field: "trim_historical_reasoning", searchKey: "trim_historical_reasoning",
      label: "裁剪历史轮次的未签名思考", kind: "bool",
      help: "在出站请求投影中移除已完成历史轮次的未签名思考过程，显著节省上下文并保持前缀缓存稳定。"},
    {field: "trim_signed_historical_reasoning", searchKey: "trim_signed_historical_reasoning",
      label: "裁剪已完成的签名思考（实验性）", kind: "bool",
      help: "需先开启未签名思考裁剪；仅在模型适配器明确支持时裁剪已完成的纯文字历史签名思考块。"},
    {field: "keep_recent_reasoning_turns", searchKey: "keep_recent_reasoning_turns",
      label: "保留最近几轮历史思考", kind: "int", min: 0, max: 20, unit: "轮",
      help: "开启历史思考裁剪时，保留紧邻当前轮次的最近 N 个已完成对话轮次的思考块（0–20 轮；默认 0 保持最佳前缀缓存稳定，>0 按滑动窗口保留近期思考示例）。"},
  ];

  const LAYERED_IMAGE_FIELDS = [
    {field: "layered_image_decay_enabled", searchKey: "media.layered_image_decay_enabled",
      label: "多图分层清晰度衰减与图文互斥", kind: "bool",
      help: "近轮图片保留高清细节、较远历史图片按分层逐步降低分辨率并避免重复带图，显著省 Token。"},
    {field: "layered_image_active_max_edge", searchKey: "media.layered_image_active_max_edge",
      label: "近期活跃图片高清最长边", kind: "int", min: 256, max: 1024, unit: "px",
      help: "近轮活跃图片缩放后的最长边像素上限（256–1024 px，默认 640 px）。"},
  ];

  const MODEL_RESILIENCE_FIELDS = [
    {field: "thinking_empty_reply_continuation_enabled", searchKey: "model.thinking_empty_reply_continuation_enabled",
      label: "推理模型纯思考空回复原地自愈", kind: "bool",
      help: "当推理模型耗尽思考预算却未吐出可见正文时，原地续写补出自然回复，不丢消息、不污染记录。"},
  ];

  function runtimeSpecFieldMarkup(spec, value) {
    const raw = value[spec.field];
    const searchKey = spec.searchKey || spec.field;
    const attrs = `name="${spec.field}" data-wb-field="${spec.field}" data-search-key="${esc(searchKey)}" aria-label="${esc(spec.label)}"`;
    let control = "";
    if (spec.kind === "bool") {
      const checked = raw === true;
      control = `<span class="host-options-switch"><input type="checkbox" role="switch" ${attrs} ${checked ? "checked" : ""}><span>${checked ? "已开启" : "已关闭"}</span></span>`;
    } else if (spec.kind === "str") {
      control = `<input class="host-options-text" type="text" ${attrs} maxlength="${spec.maxLen || 256}" placeholder="${esc(spec.placeholder || "")}" value="${esc(raw ?? "")}">`;
    } else {
      const step = spec.step ?? "1";
      const input = `<input class="host-options-number" type="number" ${attrs} min="${spec.min}" max="${spec.max}" step="${step}" inputmode="${spec.kind === "int" ? "numeric" : "decimal"}" value="${esc(raw ?? 0)}">`;
      control = spec.unit ? `<span class="host-options-unit-input">${input}<span class="host-options-unit">${esc(spec.unit)}</span></span>` : input;
    }
    return `<label class="host-options-row"><span class="host-options-copy"><strong>${esc(spec.label)}</strong><small>${esc(spec.help)}</small></span>${control}</label>`;
  }

  function renderAsyncSubagentAndSteering() {
    const value = state.modelRuntime;
    if (!value) return "";
    return `<section id="asyncSubagentWorkspaceSection" class="host-options-panel" aria-label="首字前打断与异步后台协查">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">实时打断与后台协查</span>
          <h3>首字前补话打断与异步后台协查</h3>
          <p>控制回复吐字前的实时补话打断，以及复杂检索转入异步后台协查的并发、超时与最大步数。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 下轮生效</span>
      </header>
      <form data-host-form="model_runtime" data-host-subcard="async_subagent" novalidate>
        ${ASYNC_SUBAGENT_FIELDS.map(spec => runtimeSpecFieldMarkup(spec, value)).join("")}
        <footer class="host-options-footer">${messageMarkup("model_runtime:async_subagent")}
          <button type="submit" class="button small primary" ${state.saving === "model_runtime:async_subagent" ? "disabled" : ""}>
            ${state.saving === "model_runtime:async_subagent" ? "正在保存…" : "保存打断与协查设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  function renderSemanticDebounce() {
    const value = state.layaRuntime;
    if (!value) return "";
    return `<section id="semanticDebounceHostSection" class="host-options-panel" aria-label="私聊语义防抖参数">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">私聊语义防抖</span>
          <h3>私聊语义防抖阈值与模型目录</h3>
          <p>调节私聊补话完整性判定阈值、最长等待时长、推理超时与可选本地 ONNX 模型目录；保存后即时同步到防抖器。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 下轮生效</span>
      </header>
      <form data-host-form="laya_runtime" data-host-subcard="semantic_debounce" novalidate>
        ${SEMANTIC_DEBOUNCE_FIELDS.map(spec => runtimeSpecFieldMarkup(spec, value)).join("")}
        <footer class="host-options-footer">${messageMarkup("laya_runtime:semantic_debounce")}
          <button type="submit" class="button small primary" ${state.saving === "laya_runtime:semantic_debounce" ? "disabled" : ""}>
            ${state.saving === "laya_runtime:semantic_debounce" ? "正在保存…" : "保存语义防抖参数"}</button>
        </footer>
      </form>
    </section>`;
  }

  function renderReasoningTrim() {
    const value = state.modelRuntime;
    if (!value) return "";
    return `<section id="reasoningTrimSection" class="host-options-panel" aria-label="历史思考裁剪">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">上下文瘦身</span>
          <h3>历史思考过程裁剪</h3>
          <p>仅在发送给模型前做只读裁剪，保留完整聊天记录，同时减少历史推理链占用的 Token。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 下轮生效</span>
      </header>
      <form data-host-form="model_runtime" data-host-subcard="reasoning_trim" novalidate>
        ${REASONING_TRIM_FIELDS.map(spec => runtimeSpecFieldMarkup(spec, value)).join("")}
        <footer class="host-options-footer">${messageMarkup("model_runtime:reasoning_trim")}
          <button type="submit" class="button small primary" ${state.saving === "model_runtime:reasoning_trim" ? "disabled" : ""}>
            ${state.saving === "model_runtime:reasoning_trim" ? "正在保存…" : "保存思考裁剪设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  function renderLayeredImage() {
    const value = state.modelRuntime;
    if (state.loading && !value) return '<p class="host-options-empty" role="status">正在读取多图分层清晰度设置…</p>';
    if (!value) return "";
    return `<section id="layeredImageSection" class="host-options-panel" aria-label="多图分层清晰度预算">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">图片视觉预算</span>
          <h3>多图分层清晰度衰减与图文互斥</h3>
          <p>自动平衡近期图片高清识别与历史轮次视觉 Token 开销，无需手动清理对话中的旧图。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 下轮生效</span>
      </header>
      <form data-host-form="model_runtime" data-host-subcard="layered_image" novalidate>
        ${LAYERED_IMAGE_FIELDS.map(spec => runtimeSpecFieldMarkup(spec, value)).join("")}
        <footer class="host-options-footer">${messageMarkup("model_runtime:layered_image")}
          <button type="submit" class="button small primary" ${state.saving === "model_runtime:layered_image" ? "disabled" : ""}>
            ${state.saving === "model_runtime:layered_image" ? "正在保存…" : "保存图片分层设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  function renderModelResilience() {
    const value = state.modelRuntime;
    if (state.loading && !value) return '<p class="host-options-empty" role="status">正在读取推理回复容错设置…</p>';
    if (!value) return "";
    return `<section id="modelResilienceSection" class="host-options-panel" aria-label="推理模型纯思考空回复自愈">
      <header class="host-options-heading">
        <div>
          <span class="host-options-eyebrow">推理模型回复容错</span>
          <h3>纯思考空回复原地自愈</h3>
          <p>适配深度思考模型偶尔把输出预算全部用在思考块的情况，自动原地续写补回自然正文。</p>
        </div>
        <span class="host-options-scope-badge">全局设置 · 下轮生效</span>
      </header>
      <form data-host-form="model_runtime" data-host-subcard="model_resilience" novalidate>
        ${MODEL_RESILIENCE_FIELDS.map(spec => runtimeSpecFieldMarkup(spec, value)).join("")}
        <footer class="host-options-footer">${messageMarkup("model_runtime:model_resilience")}
          <button type="submit" class="button small primary" ${state.saving === "model_runtime:model_resilience" ? "disabled" : ""}>
            ${state.saving === "model_runtime:model_resilience" ? "正在保存…" : "保存回复容错设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  function fieldValues(form, initial = false) {
    const values = new Map();
    for (const field of form.elements || []) {
      if (!field.name) continue;
      const value = field.type === "checkbox" ? (initial ? field.defaultChecked : field.checked)
        : !initial ? field.value : field.options
          ? ([...field.options].find(option => option.defaultSelected) || field.options[0])?.value
          : field.defaultValue;
      values.set(field.name, value);
    }
    return values;
  }

  function editedFields(form, before = fieldValues(form, true)) {
    return new Map([...fieldValues(form)].filter(([name, value]) => before.get(name) !== value));
  }

  function formNoticeKey(form) {
    const group = form?.dataset?.hostForm || "";
    const subcard = form?.dataset?.hostSubcard || "";
    return subcard ? `${group}:${subcard}` : group;
  }

  function allActiveRoots() {
    return [...new Set([...state.roots, ...state.extraRoots.filter(el => el?.isConnected)])];
  }

  function showDraft(form) {
    const group = form.dataset.hostForm;
    const nKey = formNoticeKey(form);
    if (group === "poke") {
      const hint = form.querySelector("[data-poke-hint]");
      const raw = Object.fromEntries(fieldValues(form));
      if (raw.super_poke_probability !== undefined) raw.super_poke_probability = Number(raw.super_poke_probability) / 100;
      if (hint) hint.textContent = pokeHint({...state.poke, ...raw,
        trigger_probability: Number(raw.trigger_probability), back_probability: Number(raw.back_probability)});
    }
    if (state.saving === nKey || state.saving === group) return;
    const message = form.querySelector("[data-host-options-message]");
    if (message) {
      const persistedNotice = state.notices[nKey] || (nKey === group ? state.notices[group] : "") || "";
      message.textContent = editedFields(form).size ? "待保存" : persistedNotice;
      message.hidden = !message.textContent;
    }
  }

  function paintRoot(root, savedForm) {
    if (!root) return;
    const drafts = new Map();
    for (const form of root.querySelectorAll?.("form[data-host-form]") || []) {
      if (form === savedForm) continue;
      const delta = editedFields(form);
      if (delta.size) drafts.set(formNoticeKey(form), delta);
    }
    if (root.id === "voiceReplyPolicyWorkspace") root.innerHTML = renderVoice();
    if (root.id === "pokePolicyWorkspace") root.innerHTML = renderPoke() + renderQqReaction() + renderQqEmojiReact();
    if (root.id === "forwardIntakeWorkspace") root.innerHTML = renderForwardIntake();
    if (root.id === "groupToolBudgetWorkspace") root.innerHTML = renderGroupToolBudget() + renderGroupBanterFastPath() + renderAsyncSubagentAndSteering() + renderSemanticDebounce();
    if (root.id === "kvCompactionWorkspace") root.innerHTML = renderKvCompaction() + renderReasoningTrim();
    if (root.id === "layeredImageHostWorkspace") root.innerHTML = renderLayeredImage();
    if (root.id === "modelRuntimeHostWorkspace") root.innerHTML = renderModelResilience();
    for (const [key, fields] of drafts) {
      const [group, subcard] = key.split(":");
      const selector = subcard ? `form[data-host-form="${group}"][data-host-subcard="${subcard}"]` : `form[data-host-form="${group}"]`;
      const form = root.querySelector(selector);
      if (!form) continue;
      for (const [name, value] of fields) {
        const field = formElement(form, name);
        if (!field) continue;
        if (field.type === "checkbox") field.checked = value;
        else field.value = value;
        if (field.type === "checkbox") onChange({target: field});
      }
      showDraft(form);
    }
    ensureDraftTokensForRoot(root);
  }

  function ensureDraftTokensForRoot(root) {
    if (!root?.querySelectorAll) return;
    for (const form of root.querySelectorAll("form[data-host-form]") || []) {
      const group = form.dataset?.hostForm;
      const key = formNoticeKey(form);
      if (key && !state.draftTokens[key] && group && state.editTokens[group]) {
        state.draftTokens[key] = state.editTokens[group];
      }
    }
  }

  function paint(savedForm) {
    for (const root of allActiveRoots()) paintRoot(root, savedForm);
  }

  function syncDraftTokens(incomingTokens, {preserveKeys = new Set()} = {}) {
    const tokens = incomingTokens || {};
    const next = {};
    for (const root of allActiveRoots()) {
      for (const form of root.querySelectorAll?.("form[data-host-form]") || []) {
        const group = form.dataset.hostForm;
        const key = formNoticeKey(form);
        if (preserveKeys.has(key) && state.draftTokens[key]) {
          next[key] = state.draftTokens[key];
        } else if (tokens[group]) {
          next[key] = tokens[group];
        }
      }
    }
    for (const [key, tok] of Object.entries(state.draftTokens)) {
      if (preserveKeys.has(key) && tok && !next[key]) next[key] = tok;
    }
    state.draftTokens = next;
  }

  function adopt(value, {preserveKeys = new Set()} = {}) {
    state.voice = value.voice_reply || null;
    state.poke = value.poke || null;
    state.qqPreReplyReaction = value.qq_pre_reply_reaction || null;
    state.qqEmojiReact = value.qq_emoji_react || null;
    state.forwardIntake = value.forward_intake || null;
    state.forwardBounds = value.forward_bounds || {};
    state.groupToolBudget = value.group_tool_budget || null;
    state.groupToolBudgetBounds = value.group_tool_budget_bounds || {max_steps: 256};
    state.groupBanterFastPath = value.group_banter_fast_path || null;
    state.kvCompaction = value.kv_history_compaction || null;
    state.modelRuntime = value.model_runtime || null;
    state.layaRuntime = value.laya_runtime || null;
    state.editTokens = value.edit_tokens || {};
    syncDraftTokens(state.editTokens, {preserveKeys});
    state.applyModes = value.apply_modes || {};
    onStatus?.(state);
  }

  async function read() {
    const ticket = ++state.generation;
    state.loading = true;state.error = "";paint();
    try {
      const value = await api("GET", "host-options");
      if (ticket !== state.generation) return;
      adopt(value);
    } catch (error) {
      if (ticket !== state.generation) return;
      const code = error.code || error.message;
      state.error = errors[code] || (error.code ? errors.host_options_unavailable : error.message)
        || errors.host_options_unavailable;
      for (const root of allActiveRoots()) {
        for (const form of root.querySelectorAll?.("form[data-host-form]") || [])
          state.notices[formNoticeKey(form)] = state.error;
      }
    } finally {
      if (ticket === state.generation) {state.loading = false;paint();}
    }
  }

  const formElement = (form, name) => form.querySelector(`[name="${name}"]`);
  function fraction(form, name, inheritName = "") {
    if (inheritName && formElement(form, inheritName)?.checked) return -1;
    const raw = formElement(form, name)?.value ?? "";
    const value = Number(raw);
    if (!Number.isFinite(value) || value < 0 || value > 100 || raw.trim() === "")
      throw new Error("概率请填写 0 到 100 之间的整数。");
    if (!Number.isInteger(value)) throw new Error("概率请填写整数百分比。");
    return value / 100;
  }

  async function save(group, form) {
    const noticeKey = formNoticeKey(form);
    const activeToken = state.draftTokens[noticeKey] || state.editTokens[group];
    if (!activeToken || state.saving) return;
    let changes;
    try {
      if (group === "voice") {
        changes = {enabled: !!formElement(form, "enabled")?.checked,
          singsing_enabled: !!formElement(form, "singsing_enabled")?.checked,
          probability: fraction(form, "probability"),
          private_probability: fraction(form, "private_probability", "private_probability_inherit"),
          group_probability: fraction(form, "group_probability", "group_probability_inherit")};
      } else if (group === "poke") {
        const replies = String(formElement(form, "replies")?.value || "").split(/\r?\n/).map(item => item.trim()).filter(Boolean);
        if (replies.length < 1 || replies.length > 20 || replies.some(item => item.length > 120))
          throw new Error("请填写 1 到 20 句回复，每句不超过 120 字。");
        const backTimesRaw = String(formElement(form, "back_times")?.value ?? "");
        const backTimes = Number(backTimesRaw);
        if (!Number.isInteger(backTimes) || backTimes < 1 || backTimes > 5)
          throw new Error("连续回戳次数请输入 1 到 5 之间的整数。");
        const delayRaw = String(formElement(form, "context_delay_seconds")?.value ?? "");
        const delaySeconds = Number(delayRaw);
        if (!Number.isInteger(delaySeconds) || delaySeconds < 0 || delaySeconds > 30)
          throw new Error("上下文接话延迟请输入 0 到 30 之间的整数。");
        const modeControl = formElement(form, "poke_response_mode");
        const engineControl = formElement(form, "poke_decision_engine");
        changes = {enabled: !!formElement(form, "enabled")?.checked,
          trigger_probability: fraction(form, "trigger_probability"),
          back_probability: fraction(form, "back_probability"), back_times: backTimes,
          model_reply_enabled: !!formElement(form, "model_reply_enabled")?.checked,
          model_reply_probability: fraction(form, "model_reply_probability"), replies,
          context_reply_enabled: !!formElement(form, "context_reply_enabled")?.checked,
          context_delay_seconds: delaySeconds};
        const superPokeControl = formElement(form, "super_poke_enabled");
        if (superPokeControl) changes.super_poke_enabled = superPokeControl.checked;
        if (modeControl) {
          const responseMode = String(modeControl.value || "").trim();
          if (!POKE_RESPONSE_MODE_OPTIONS.some(([val]) => val === responseMode))
            throw new Error("请选择有效的戳一戳响应模式。");
          changes.poke_response_mode = responseMode;
        }
        if (engineControl) {
          const decisionEngine = String(engineControl.value || "").trim();
          if (!POKE_DECISION_ENGINE_OPTIONS.some(([val]) => val === decisionEngine))
            throw new Error("请选择有效的戳一戳智能决策引擎。");
          changes.poke_decision_engine = decisionEngine;
        }
        const triggerModeControl = formElement(form, "super_poke_trigger_mode");
        if (triggerModeControl) {
          const triggerMode = String(triggerModeControl.value || "").trim();
          if (!SUPER_POKE_TRIGGER_MODE_OPTIONS.some(([val]) => val === triggerMode))
            throw new Error("请选择有效的五连戳彩蛋触发方式。");
          changes.super_poke_trigger_mode = triggerMode;
        }
        for (const [key, label, low, high, unit] of activePokeFields) {
          const field = formElement(form, key);
          if (!field) continue;
          const value = Number(field.value);
          if (!String(field.value ?? "").trim() || !Number.isInteger(value) || value < low || value > high) {
            field.focus?.();
            throw new Error(`${label}请填写 ${low} 到 ${high} ${unit}之间的整数。`);
          }
          changes[key] = value;
        }
        if (Number.isInteger(changes.poke_pacing_min_ms) && Number.isInteger(changes.poke_pacing_max_ms)
            && changes.poke_pacing_min_ms > changes.poke_pacing_max_ms) {
          throw new Error("连戳最小节拍不能大于最大节拍。");
        }
      } else if (group === "qq_pre_reply_reaction") {
        const emojiRaw = String(formElement(form, "emoji_id")?.value ?? "");
        const emojiId = Number(emojiRaw);
        if (!emojiRaw.trim() || !Number.isInteger(emojiId) || emojiId < 0 || emojiId > 0x10FFFF)
          throw new Error("QQ 表情编号请输入 0 到 1114111 之间的整数。");
        const pickerMode = String(formElement(form, "picker_mode")?.value || "auto_jev").trim();
        if (!QQ_REACTION_PICKER_OPTIONS.some(([mode]) => mode === pickerMode))
          throw new Error("请选择有效的贴表情选择方式。");
        const scope = String(formElement(form, "scope")?.value || "all").trim();
        if (!["all", "companion"].includes(scope))
          throw new Error("请选择有效的生效范围。");
        const semantics = String(formElement(form, "semantics_mode")?.value || "auto");
        const channels = String(formElement(form, "channel_scope")?.value || "group_only");
        if (!QQ_REACTION_SEMANTICS_OPTIONS.some(([mode]) => mode === semantics)
            || !QQ_REACTION_CHANNEL_OPTIONS.some(([mode]) => mode === channels))
          throw new Error("请选择有效的贴表情用途和会话渠道。");
        changes = {
          enabled: !!formElement(form, "enabled")?.checked,
          picker_mode: pickerMode,
          emoji_id: emojiId,
          scope,
          semantics_mode: semantics,
          channel_scope: channels,
          clear_after_reply: !!formElement(form, "clear_after_reply")?.checked,
          turn_note_enabled: formElement(form, "turn_note_enabled")?.checked !== false,
        };
      } else if (group === "qq_emoji_react") {
        const bounds = [
          ["max_per_turn", "单轮最多贴表情数", 0, 200],
          ["max_per_message", "单条消息最多贴表情数", 0, 50],
          ["max_messages_per_turn", "单轮最多跨消息数", 0, 20],
          ["group_rate_limit_per_min", "同群每分钟防风控上限", 0, 240],
          ["pacing_min_ms", "连贴最小点击间隔", 0, 2000],
          ["pacing_max_ms", "连贴最大点击间隔", 0, 2000],
        ];
        changes = {};
        for (const [name, label, low, high] of bounds) {
          const raw = String(formElement(form, name)?.value ?? "").trim();
          const num = Number(raw);
          if (!raw || !Number.isInteger(num) || num < low || num > high)
            throw new Error(`${label}请输入 ${low} 到 ${high} 之间的整数。`);
          changes[name] = num;
        }
        if (changes.pacing_min_ms > changes.pacing_max_ms)
          throw new Error("连贴最小点击间隔不能大于最大点击间隔。");
        changes.allow_private = !!formElement(form, "allow_private")?.checked;
      } else if (group === "group_tool_budget") {
        const maxSteps = Number.isInteger(Number(state.groupToolBudgetBounds?.max_steps))
          ? Number(state.groupToolBudgetBounds.max_steps) : 256;
        const raw = String(formElement(form, "group_max_tool_steps")?.value ?? "").trim();
        const value = raw === "" ? NaN : Number(raw);
        if (!Number.isInteger(value) || value < 0 || value > maxSteps)
          throw new Error(`群聊单轮工具步数上限请输入 0 到 ${maxSteps} 之间的整数（0 表示跟随全局上限）。`);
        changes = {group_max_tool_steps: value};
      } else if (group === "group_banter_fast_path") {
        const mode = String(formElement(form, "group_banter_fast_path_thinking_mode")?.value || "inherit").trim();
        if (!BANTER_THINKING_OPTIONS.some(([val]) => val === mode))
          throw new Error("请选择有效的纯聊通道思考档位。");
        const rawTurns = String(formElement(form, "group_banter_fast_path_max_turns")?.value ?? "").trim();
        const turns = rawTurns === "" ? NaN : Number(rawTurns);
        if (!Number.isInteger(turns) || turns < 12 || turns > 60)
          throw new Error("纯聊通道保留轮数请输入 12 到 60 之间的整数。");
        const providerId = String(formElement(form, "group_banter_fast_path_provider_id")?.value || "").trim();
        if (providerId.length > 256)
          throw new Error("独立快模型 Provider ID 长度不能超过 256 个字符。");
        changes = {
          group_banter_fast_path_enabled: !!formElement(form, "group_banter_fast_path_enabled")?.checked,
          group_banter_fast_path_thinking_mode: mode,
          group_banter_fast_path_max_turns: turns,
          group_banter_fast_path_provider_id: providerId,
        };
      } else if (group === "kv_history_compaction") {
        changes = {};
        for (const spec of [...KV_COMPACTION_PRIMARY_FIELDS, ...KV_COMPACTION_ADVANCED_FIELDS]) {
          const el = formElement(form, spec.field);
          if (!el) continue;
          if (spec.kind === "bool") {
            if (el.checked !== state.kvCompaction?.[spec.field]) changes[spec.field] = el.checked;
          } else if (spec.kind === "enum") {
            const v = String(el.value || "").trim();
            if (!spec.choices.some(([opt]) => opt === v)) throw new Error(`请选择有效的${spec.label}。`);
            changes[spec.field] = v;
          } else if (spec.kind === "str") {
            const v = String(el.value || "").trim();
            if (v.length > 256) throw new Error(`${spec.label}长度不能超过 256 个字符。`);
            changes[spec.field] = v;
          } else {
            const rawVal = String(el.value ?? "").trim();
            const num = rawVal === "" ? NaN : Number(rawVal);
            if (!Number.isFinite(num) || num < spec.min || num > spec.max || (spec.kind === "int" && !Number.isInteger(num))) {
              el.focus?.();
              throw new Error(`${spec.label}请输入 ${spec.min} 到 ${spec.max} 之间的${spec.kind === "int" ? "整数" : "有效数值"}。`);
            }
            changes[spec.field] = num;
          }
        }
      } else if (group === "model_runtime" || group === "laya_runtime") {
        const specs = group === "laya_runtime"
          ? SEMANTIC_DEBOUNCE_FIELDS
          : [...ASYNC_SUBAGENT_FIELDS, ...REASONING_TRIM_FIELDS, ...LAYERED_IMAGE_FIELDS, ...MODEL_RESILIENCE_FIELDS];
        changes = {};
        for (const spec of specs) {
          const el = formElement(form, spec.field);
          if (!el) continue;
          if (spec.kind === "bool") {
            changes[spec.field] = !!el.checked;
          } else if (spec.kind === "str") {
            const v = String(el.value || "").trim();
            const maxLen = spec.maxLen || 256;
            if (v.length > maxLen) throw new Error(`${spec.label}长度不能超过 ${maxLen} 个字符。`);
            changes[spec.field] = v;
          } else {
            const rawVal = String(el.value ?? "").trim();
            const num = rawVal === "" ? NaN : Number(rawVal);
            const ok = spec.kind === "open_unit"
              ? (Number.isFinite(num) && num > 0 && num <= spec.max)
              : (Number.isFinite(num) && num >= spec.min && num <= spec.max && (spec.kind !== "int" || Number.isInteger(num)));
            if (!ok) {
              el.focus?.();
              throw new Error(`${spec.label}请输入 ${spec.min} 到 ${spec.max} 之间的${spec.kind === "int" ? "整数" : "有效数值"}。`);
            }
            changes[spec.field] = num;
          }
        }
      } else {
        changes = {};
        const labels = {max_forwards: "每条消息中的转发数", max_nodes: "节点数", max_depth: "嵌套深度"};
        for (const name of ["max_forwards", "max_nodes", "max_depth"]) {
          const raw = String(formElement(form, name)?.value ?? "");
          const value = Number(raw);
          if (!Number.isInteger(value) || value < 1 || value > state.forwardBounds[name])
            throw new Error(`${labels[name]}请输入 1 到 ${state.forwardBounds[name]} 之间的整数。`);
          changes[name] = value;
        }
        changes.parse_nested = !!formElement(form, "parse_nested")?.checked;
      }
    } catch (error) {
      const message = form.querySelector("[data-host-options-message]");
      if (message) {message.textContent = error.message;message.hidden = false;}
      return;
    }

    const submitted = fieldValues(form);
    if (submitted.size) {
      const changed = editedFields(form);
      for (const name of Object.keys(changes)) {
        if (!changed.has(name) && !changed.has(name + "_inherit")) delete changes[name];
      }
      if (!Object.keys(changes).length) {showDraft(form);return;}
    }
    const ticket = ++state.generation;
    state.loading = false;
    state.saving = noticeKey;
    const button = form.querySelector('button[type="submit"]');
    const message = form.querySelector("[data-host-options-message]");
    if (button) {button.disabled = true;button.textContent = "正在保存…";}
    if (message) {message.textContent = "";message.hidden = true;}
    let saved = false;
    try {
      const value = await api("POST", `host-options/${group}`, {edit_token: activeToken, changes});
      if (ticket !== state.generation) return;
      // Preserve the original revision token for edited forms belonging to OTHER groups
      // while allowing sibling disjoint subcards within the same group (e.g. model_runtime's
      // 4 independent subcards) to advance cleanly onto our own newly returned group token.
      const preserveKeys = new Set();
      for (const root of allActiveRoots()) {
        for (const other of root.querySelectorAll?.("form[data-host-form]") || []) {
          const otherGroup = other.dataset.hostForm;
          const otherKey = formNoticeKey(other);
          if (otherKey === noticeKey) continue;
          if (!editedFields(other).size) continue;
          if (otherGroup !== group) {
            preserveKeys.add(otherKey);
          }
        }
      }
      adopt(value, {preserveKeys});
      const savedText = group === "voice" ? "已保存。插件重启后应用到新回复。"
        : group === "poke" ? "已保存，收到戳一戳的回应设置已生效。"
          : group === "qq_pre_reply_reaction" ? "已保存，QQ 消息气泡贴回应设置已生效。"
            : group === "qq_emoji_react" ? "已保存，QQ 主动贴表情设置已立即生效。"
              : group === "group_tool_budget" ? "已保存，群聊单轮工具步数上限将于下一条群消息生效。"
                : group === "group_banter_fast_path" ? "已保存，群聊轻快纯聊通道将于下一条群消息生效。"
                  : group === "kv_history_compaction" ? "已保存，热缓存异步对话压缩设置将于下一轮对话生效。"
                    : group === "model_runtime" ? "已保存，全局运行设置将于下一轮生效。"
                      : group === "laya_runtime" ? "已保存，语义防抖参数已实时同步生效。" : "已保存";
      state.notices[noticeKey] = savedText;
      saved = true;
    } catch (error) {
      const code = error.code || error.message;
      const text = errors[code] || error.message || errors.host_options_save_failed;
      if (message) {message.textContent = text + (code === "host_options_conflict" ? " 请先重新读取。" : "");message.hidden = false;}
    } finally {
      state.saving = "";
      if (saved) paint(form);
      else if (button) {
        const subcard = form.dataset.hostSubcard || "";
        button.disabled = false;button.textContent = group === "voice" ? "保存语音默认值"
        : group === "poke" ? "保存戳一戳设置"
          : group === "qq_pre_reply_reaction" ? "保存贴回应设置"
            : group === "qq_emoji_react" ? "保存主动贴表情设置"
              : group === "group_tool_budget" ? "保存群聊步数上限"
                : group === "group_banter_fast_path" ? "保存纯聊通道设置"
                  : group === "kv_history_compaction" ? "保存热缓存压缩设置"
                    : subcard === "async_subagent" ? "保存打断与协查设置"
                      : subcard === "semantic_debounce" ? "保存语义防抖参数"
                        : subcard === "reasoning_trim" ? "保存思考裁剪设置"
                          : subcard === "layered_image" ? "保存图片分层设置"
                            : subcard === "model_resilience" ? "保存回复容错设置" : "保存合并转发设置";}
    }
  }

  function onChange(event) {
    const toggle = event.target?.closest?.(".host-options-switch input[type=\"checkbox\"]");
    if (toggle) {
      const labelSpan = toggle.parentElement?.querySelector?.("span");
      if (labelSpan) labelSpan.textContent = toggle.checked ? "已开启" : "已关闭";
    }
    const input = event.target?.closest?.("[data-inherit-field]");
    if (!input) return;
    const field = input.dataset.inheritField;
    const root = input.closest("[data-host-options-root]");
    const wrapper = root?.querySelector(`[data-value-field="${field}"]`);
    const number = wrapper?.querySelector("input");
    if (wrapper) wrapper.hidden = input.checked;
    if (number) number.disabled = input.checked;
  }

  function onSubmit(event) {
    const form = event.target?.closest?.("form[data-host-form]");
    if (!form) return;
    event.preventDefault();
    const ancestorDetails = form.closest?.("details[data-collapsible-id]");
    if (ancestorDetails) window.CompanionCollapsibleState?.syncElement?.(ancestorDetails);
    for (const nestedDetails of form.querySelectorAll?.("details[data-collapsible-id]") || []) {
      window.CompanionCollapsibleState?.syncElement?.(nestedDetails);
    }
    void save(form.dataset.hostForm, form);
  }

  function onClick(event) {
    if (event.target?.closest?.("[data-host-reload]")) {
      event.preventDefault();void read();
    }
  }

  function bindRootListeners(root) {
    if (!root || listeners.some(([el]) => el === root)) return;
    root.dataset.hostOptionsRoot = "";
    for (const [type, handler] of [["change", onChange], ["submit", onSubmit], ["click", onClick]]) {
      root.addEventListener(type, handler);listeners.push([root, type, handler]);
    }
  }

  function unbindRootListeners(root) {
    if (!root) return;
    listeners = listeners.filter(([el, type, handler]) => {
      if (el !== root) return true;
      el.removeEventListener(type, handler);
      return false;
    });
  }

  function attachExtraRoot(root) {
    if (!root) return;
    state.extraRoots = state.extraRoots.filter(el => el && el.isConnected && el !== root);
    state.extraRoots.push(root);
    bindRootListeners(root);
    if (state.modelRuntime || state.layaRuntime) paintRoot(root);
    else if (!state.loading) void read();
  }

  function detachExtraRoot(root) {
    if (!root) {
      for (const el of state.extraRoots) unbindRootListeners(el);
      state.extraRoots = [];
      return;
    }
    unbindRootListeners(root);
    state.extraRoots = state.extraRoots.filter(el => el !== root);
  }

  function unmount() {
    state.generation += 1;
    for (const [root, type, handler] of listeners) root.removeEventListener(type, handler);
    listeners = [];state.roots = [];state.extraRoots = [];
    onStatus = null;
  }

  function mount({voiceRoot = null, pokeRoot = null, forwardRoot = null, groupToolBudgetRoot = null, kvCompactionRoot = null, layeredImageRoot = null, onStatus: statusCallback = null} = {}) {
    unmount();
    onStatus = typeof statusCallback === "function" ? statusCallback : null;
    state.roots = [voiceRoot, pokeRoot, forwardRoot, groupToolBudgetRoot, kvCompactionRoot, layeredImageRoot].filter(Boolean);
    state.voice = state.poke = state.qqPreReplyReaction = state.qqEmojiReact = null;
    state.forwardIntake = state.groupToolBudget = state.groupBanterFastPath = state.kvCompaction = null;
    state.modelRuntime = state.layaRuntime = null;
    state.notices = {};state.editTokens = {};state.draftTokens = {};
    for (const root of state.roots) bindRootListeners(root);
    void read();
  }

  function searchEntries() {
    const voice = [
      ["enabled", "允许语音回复", "全局总开关", ["TTS", "语音总开关"]],
      ["singsing_enabled", "普通回复自主唱歌", "语音默认值", ["SingSing", "语音", "唱歌"]],
      ["probability", "基础触发概率", "语音默认值", ["TTS", "默认概率"]],
      ["private_probability", "私聊默认概率", "语音默认值", ["TTS", "私聊覆盖"]],
      ["group_probability", "群聊默认概率", "语音默认值", ["TTS", "群聊覆盖"]],
    ].map(([field, label, sectionTitle, aliases]) => ({group: "voice_reply", groupTitle: "语音默认值",
      field, label, help: "", section: "defaults", sectionTitle, sectionCount: 1, aliases}));
    const poke = [
      ["enabled", "回应收到的戳一戳", "收到戳一戳", ["戳一戳", "戳戳"]],
      ["poke_response_mode", "戳一戳响应模式", "收到戳一戳", ["独立判定回复与回戳", "权重随机池", "仅回复后再回戳", "纯回戳", "只回戳", "解耦", "拍一拍"]],
      ["poke_decision_engine", "戳一戳智能决策引擎", "收到戳一戳", ["自动优先 Laya JEV", "轻量 LLM 辅助", "仅概率规则", "Laya", "JEV", "智能门控", "流B门控", "拍一拍"]],
      ["trigger_probability", "回复概率", "收到戳一戳", ["回应概率", "戳一戳"]],
      ["back_probability", "回戳概率", "收到戳一戳", ["戳一戳", "纯回戳", "反戳"]],
      ["back_times", "连续回戳次数", "收到戳一戳", ["连戳", "回戳次数"]],
      ["super_poke_enabled", "五连戳彩蛋", "收到戳一戳", ["五连戳", "五连戳彩蛋", "彩蛋", "超级戳一戳", "连戳彩蛋", "super_poke_enabled", "poke.super_poke_enabled"]],
      ["super_poke_trigger_mode", "五连戳彩蛋触发方式", "收到戳一戳", ["五连戳语义触发", "彩蛋触发方式", "Laya语义五连戳", "laya_semantic", "super_poke_trigger_mode", "poke.super_poke_trigger_mode"]],
      ...eggFields.map(([key, label]) => [key, label, "收到戳一戳", ["五连戳", "连戳彩蛋", "poke." + key]]),
      ...activePokeFields.map(([key, label]) => [key, label, "收到戳一戳", ["主动连戳", "主动戳一戳", "连戳节拍", key, "poke." + key]]),
      ["super_poke_back_only_enabled", "只回戳也能触发彩蛋", "收到戳一戳", ["五连戳", "只回戳", "纯回戳", "连戳彩蛋"]],
      ["model_reply_enabled", "模型即兴回复", "收到戳一戳", ["模型", "即兴回复"]],
      ["model_reply_probability", "模型回复概率", "收到戳一戳", ["模型", "即兴回复"]],
      ["context_reply_enabled", "拍一拍上下文接话", "收到戳一戳", ["拍一拍", "戳一戳", "群聊接话", "上下文"]],
      ["context_delay_seconds", "上下文接话延迟秒数", "收到戳一戳", ["拍一拍", "戳一戳", "延迟", "群聊接话"]],
      ["replies", "可选回复", "收到戳一戳", ["戳戳文案", "预设短句"]],
    ].map(([field, label, sectionTitle, aliases]) => ({group: "poke", groupTitle: "平台动作",
      field, label, help: "", section: "received", sectionTitle, sectionCount: 1, aliases}));
    const forward = [
      ["max_forwards", "每条消息中的转发数", "每次摄取的数量上限", ["合并转发", "上限"]],
      ["max_nodes", "单次最多展开节点数", "转发节点上限", ["合并转发", "节点", "300"]],
      ["max_depth", "嵌套深度", "转发嵌套层数", ["合并转发", "深度"]],
      ["parse_nested", "展开嵌套合并转发", "关闭时保留未展开提示", ["嵌套", "开关"]],
    ].map(([field, label, sectionTitle, aliases]) => ({group: "forward_intake", groupTitle: "合并转发理解",
      field, label, help: "", section: "intake", sectionTitle, sectionCount: 1, aliases}));
    const groupToolBudget = [
      ["group_max_tool_steps", "群聊单轮工具步数上限", "群聊运行保护",
        ["群聊工具步数", "群聊步数上限", "工具步数上限", "群聊工具上限", "防死循环", "group_max_tool_steps"]],
    ].map(([field, label, sectionTitle, aliases]) => ({group: "group_tool_budget", groupTitle: "群聊单轮工具步数上限",
      field, label, help: "默认 0 跟随 AstrBot 全局上限；>0 仅限制群聊单轮工具步数，不影响私聊与子代理。",
      section: "tempo", sectionTitle, sectionCount: 1, aliases}));
    const groupBanterFastPath = [
      ["group_banter_fast_path_enabled", "启用群聊轻快纯聊通道", "群聊低延迟纯聊",
        ["群聊轻快纯聊通道", "轻快纯聊", "纯聊通道", "群聊纯聊加速", "零工具闲聊通道", "runtime.group_banter_fast_path_enabled"]],
      ["group_banter_fast_path_thinking_mode", "纯聊通道思考强度档位", "群聊低延迟纯聊",
        ["群聊轻快纯聊思考档位", "纯聊思考档位", "纯聊低思考", "low", "minimal", "runtime.group_banter_fast_path_thinking_mode"]],
      ["group_banter_fast_path_max_turns", "纯聊通道保留历史轮数", "群聊低延迟纯聊",
        ["群聊轻快纯聊保留轮数", "纯聊保留轮数", "纯聊历史窗口", "runtime.group_banter_fast_path_max_turns"]],
      ["group_banter_fast_path_provider_id", "纯聊通道独立快模型 Provider ID", "群聊低延迟纯聊",
        ["群聊轻快纯聊独立模型", "纯聊独立快模型", "轻快纯聊模型", "runtime.group_banter_fast_path_provider_id"]],
    ].map(([field, label, sectionTitle, aliases]) => ({group: "group_banter_fast_path", groupTitle: "群聊轻快纯聊通道",
      field, label, help: "留空沿用主模型时只调整思考强度，便于复用前缀缓存；指定独立快模型时自动启用只读出站零工具极简纯聊模式。",
      section: "tempo", sectionTitle, sectionCount: 1, paths: [`runtime.${field}`], aliases}));
    const kvCompactionAliases = {
      kv_history_compaction_group_enabled: ["群聊热缓存异步对话压缩", "群聊热缓存压缩", "群聊对话压缩", "群聊长对话压缩"],
      kv_history_compaction_private_enabled: ["私聊热缓存异步对话压缩", "私聊热缓存压缩", "私聊对话压缩", "私聊长对话压缩"],
      kv_history_compaction_mode: ["对话压缩摘要方式", "热缓存语义摘要", "快速截断压缩", "warm_llm", "extractive"],
      kv_history_compaction_trigger_ratio: ["按模型上限自动触发比例", "热缓存压缩触发比例", "对话压缩触发比例", "75%"],
      kv_history_compaction_provider_id: ["对话压缩摘要独立模型", "热缓存压缩模型", "压缩独立模型ID"],
      kv_history_compaction_timeout_seconds: ["后台异步压缩超时上限", "热缓存压缩超时"],
      kv_history_compaction_private_max_messages: ["私聊对话压缩手动消息上限", "私聊手动消息上限"],
      kv_history_compaction_private_max_chars: ["私聊对话压缩手动字符上限", "私聊手动字符上限"],
      kv_history_compaction_group_max_messages: ["群聊对话压缩手动消息上限", "群聊手动消息上限"],
      kv_history_compaction_group_max_chars: ["群聊对话压缩手动字符上限", "群聊手动字符上限"],
      kv_history_compaction_enabled: ["历史阶梯压缩", "热缓存异步对话压缩总开关", "KV缓存安全压缩"],
      kv_history_compaction_max_messages: ["历史压缩消息上限", "阶梯压缩消息数"],
      kv_history_compaction_max_chars: ["历史压缩字符上限", "阶梯压缩字符数"],
      kv_history_compaction_step_ratio: ["历史压缩保留比例", "阶梯压缩保留比例"],
    };
    const kvCompaction = [...KV_COMPACTION_PRIMARY_FIELDS, ...KV_COMPACTION_ADVANCED_FIELDS].map(spec => ({
      group: "kv_history_compaction",
      groupTitle: "热缓存异步对话压缩",
      field: spec.field,
      label: spec.label,
      help: spec.help,
      section: "cache",
      sectionTitle: "缓存治理",
      sectionCount: 1,
      paths: [`runtime.${spec.field}`],
      aliases: [...(kvCompactionAliases[spec.field] || []), spec.field, `runtime.${spec.field}`],
    }));
    const runtimeExtras = [
      ...ASYNC_SUBAGENT_FIELDS.map(spec => ({
        group: "host.model_runtime", groupTitle: "首字前打断与后台协查", field: spec.field,
        label: spec.label, help: spec.help, section: "tempo", sectionTitle: "运行节奏", sectionCount: 1,
        paths: [spec.searchKey],
        aliases: [spec.field, spec.searchKey, spec.label,
          ...(spec.field === "pre_first_token_steering_enabled" ? ["首字前打断", "实时补话打断", "steering"] : ["后台协查", "异步协查", "async_subagent"])],
      })),
      ...REASONING_TRIM_FIELDS.map(spec => ({
        group: "host.reasoning_trim", groupTitle: "历史思考裁剪", field: spec.field,
        label: spec.label, help: spec.help, section: "cache", sectionTitle: "缓存治理", sectionCount: 1,
        paths: [spec.searchKey],
        aliases: [spec.field, spec.searchKey, spec.label, "清理历史思考", "思考过程剥离", "省 Token"],
      })),
      ...LAYERED_IMAGE_FIELDS.map(spec => ({
        group: "host.layered_image", groupTitle: "图片视觉预算", field: spec.field,
        label: spec.label, help: spec.help, section: "image", sectionTitle: "图片理解", sectionCount: 1,
        paths: [spec.searchKey],
        aliases: [spec.field, spec.searchKey, spec.label, "多图分层", "分层清晰度", "图片高清边长"],
      })),
      ...MODEL_RESILIENCE_FIELDS.map(spec => ({
        group: "host.model_resilience", groupTitle: "推理回复容错", field: spec.field,
        label: spec.label, help: spec.help, section: "cfg", sectionTitle: "高级配置", sectionCount: 1,
        paths: [spec.searchKey],
        aliases: [spec.field, spec.searchKey, spec.label, "空回复自愈", "纯思考空回复", "思考截断自愈"],
      })),
    ];
    return [...voice, ...poke, ...forward, ...groupToolBudget, ...groupBanterFastPath, ...kvCompaction, ...runtimeExtras];
  }

  return {mount, unmount, attachExtraRoot, detachExtraRoot, searchEntries, get state() {return state;}};
})();
