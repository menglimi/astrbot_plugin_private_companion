"use strict";
window.CompanionHostOptionsPage = (() => {
  const errors = {
    bridge_unavailable: "页面连接尚未就绪，请稍后重试。",
    bridge_timeout: "插件暂时没有响应，请稍后重试。",
    dashboard_identity_required: "请登录 AstrBot Dashboard 后再修改插件设置。",
    staging_not_initialized: "先在「账号与会话」完成 V2 初始化，再修改这些设置。",
    host_options_conflict: "设置已在别处更新。请重新读取后再编辑。",
    host_options_invalid: "设置值不符合范围要求，请检查后重试。",
    host_options_save_unavailable: "当前 AstrBot 环境不支持从页面保存插件设置。",
    host_options_save_failed: "设置未能写入，请检查插件配置权限。",
    host_options_unavailable: "插件设置暂时不可读取。",
  };
  const state = {voice: null, poke: null, qqPreReplyReaction: null, forwardIntake: null, forwardBounds: {},
    editTokens: {}, applyModes: {}, loading: false,
    error: "", notices: {}, roots: [], generation: 0, saving: ""};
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
      return unwrap(response);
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
    return `<details class="host-options-panel voice-global" aria-label="全局语音默认值">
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

  function renderSelectOptions(options, current) {
    return options.map(([val, label]) =>
      `<option value="${esc(val)}" ${current === val ? "selected" : ""}>${esc(label)}</option>`
    ).join("");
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
          <label class="host-options-switch"><input type="checkbox" role="switch" name="super_poke_enabled" data-wb-field="super_poke_enabled" aria-label="五连戳彩蛋" ${value.super_poke_enabled ? "checked" : ""}>
            <span>${value.super_poke_enabled ? "已开启" : "已关闭"}</span></label></div>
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
    ["hybrid", "混合智能（Laya 门卫 + 向量选表情，推荐）"],
    ["embedding", "纯向量语义选表情"],
    ["laya_only", "仅 Laya 选表情"],
    ["static", "固定表情编号"],
  ];
  const QQ_REACTION_SEMANTICS_OPTIONS = [
    ["auto", "自动区分（情感保留 / 思考撤回）"],
    ["emotional_keep", "始终作为情感表情保留"],
    ["processing_ack", "仅作思考提示，回复后撤回"],
  ];
  const QQ_REACTION_CHANNEL_OPTIONS = [
    ["group_only", "仅群聊（推荐，防私聊协议不支持）"],
    ["all", "群聊与私聊"],
  ];
  const QQ_REACTION_SCOPE_OPTIONS = [
    ["all", "全部对话"],
    ["companion", "仅陪伴会话"],
  ];
  const QQ_REACTION_MAX_EMOJI_ID = 1114111;

  function normalizeQqPickerMode(raw) {
    const mode = String(raw || "hybrid").trim().toLowerCase();
    if (mode === "static" || mode === "fixed") return "static";
    if (mode === "embedding" || mode === "semantic") return "embedding";
    if (mode === "laya_only" || mode === "laya" || mode === "jev_only") return "laya_only";
    return "hybrid";
  }

  function normalizeQqSemanticsMode(raw) {
    const mode = String(raw || "auto").trim().toLowerCase();
    if (mode === "emotional_keep" || mode === "keep") return "emotional_keep";
    if (mode === "processing_ack" || mode === "ack" || mode === "indicator") return "processing_ack";
    return "auto";
  }

  function renderQqReaction() {
    const value = state.qqPreReplyReaction;
    if (!value) return "";
    const pickerMode = normalizeQqPickerMode(value.picker_mode);
    const semanticsMode = normalizeQqSemanticsMode(value.semantics_mode);
    const channelScope = String(value.channel_scope || "group_only").trim().toLowerCase() === "all" ? "all" : "group_only";
    const scope = value.scope === "companion" ? "companion" : "all";
    const emojiId = Number.isInteger(Number(value.emoji_id)) ? Number(value.emoji_id) : 212;
    const clearAfterReply = value.clear_after_reply !== false;
    const turnNoteEnabled = value.turn_note_enabled !== false;
    return `<section id="qqReactionPolicySection" class="host-options-panel" aria-label="QQ 消息气泡贴回应（回复前）">
      <header class="host-options-heading"><div><h3>QQ 消息气泡贴回应（回复前）</h3>
        <p>NapCat / OneBot v11 确认进入回复后先在原消息上贴气泡表情，支持「Laya 门卫 + 向量精挑」混合智能、纯向量、仅 Laya 或固定表情，并清晰区分情感保留与思考提示双轨，保存后立即生效。</p></div>
        <span class="host-options-scope-badge">全局设置 · 立即生效</span></header>
      <form data-host-form="qq_pre_reply_reaction" novalidate>
        <div class="host-options-row"><div class="host-options-copy"><strong>开启回复前气泡贴表情</strong>
          <small>关闭后回复前不再贴气泡表情。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="enabled" data-wb-field="enabled" ${value.enabled ? "checked" : ""}>
            <span>${value.enabled ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>贴表情挑选模式</strong>
          <small>混合智能先由 Laya 拦截严肃/难过/冲突语境，再由向量模型从 32 枚校验表情池防复读精挑（裸图交由主模型看完图后补贴）；无 Laya 时可切纯向量模式。</small></div>
          <select class="host-options-select" name="picker_mode" data-wb-field="picker_mode">${renderSelectOptions(QQ_REACTION_PICKER_OPTIONS, pickerMode)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>双轨语义模式</strong>
          <small>自动区分下，动态选出的情感表情贴上即永久保留，固定表情或思考兜底作为处理中指示灯回复后撤回。</small></div>
          <select class="host-options-select" name="semantics_mode" data-wb-field="semantics_mode">${renderSelectOptions(QQ_REACTION_SEMANTICS_OPTIONS, semanticsMode)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>适用会话渠道</strong>
          <small>QQNT / NapCat 私聊通常不支持气泡贴表情且已有原生输入状态，推荐保持「仅群聊」。</small></div>
          <select class="host-options-select" name="channel_scope" data-wb-field="channel_scope">${renderSelectOptions(QQ_REACTION_CHANNEL_OPTIONS, channelScope)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>生效对话范围</strong>
          <small>控制全部唤醒对话生效还是仅对陪伴会话生效。</small></div>
          <select class="host-options-select" name="scope" data-wb-field="scope">${renderSelectOptions(QQ_REACTION_SCOPE_OPTIONS, scope)}</select></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>固定 / 兜底 QQ 表情编号</strong>
          <small>0–1114111 整数；&lt;1000 走 QQ 系统表情（如 212 托腮 / 76 赞 / 21 可爱微笑），&gt;=1000 自动走标准 Unicode 码点（如 128064 👀 / 9203 ⏳）。</small></div>
          <input class="host-options-number" type="number" name="emoji_id" min="0" max="${QQ_REACTION_MAX_EMOJI_ID}" step="1"
            inputmode="numeric" data-wb-field="emoji_id" value="${emojiId}"></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>回复后撤回思考提示表情</strong>
          <small>仅撤回「思考提示（processing_ack）」轨道的临时标记（如固定表情或兜底 212）；情感轨道挑出的贴表情贴上即永久保留，不会因回复完成而被撤回。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="clear_after_reply" data-wb-field="clear_after_reply" ${clearAfterReply ? "checked" : ""}>
            <span>${clearAfterReply ? "已开启" : "已关闭"}</span></label></div>
        <div class="host-options-row"><div class="host-options-copy"><strong>告知主模型已保留的贴表情</strong>
          <small>仅在本轮确实贴上并保留情感表情时，在非缓存用户尾注附一行极短状态提示（0 破坏 KV-Cache），避免对方问起贴表情时主模型不知情。</small></div>
          <label class="host-options-switch"><input type="checkbox" role="switch" name="turn_note_enabled" data-wb-field="turn_note_enabled" ${turnNoteEnabled ? "checked" : ""}>
            <span>${turnNoteEnabled ? "已开启" : "已关闭"}</span></label></div>
        <footer class="host-options-footer">${messageMarkup("qq_pre_reply_reaction")}
          <button type="submit" class="button small primary" ${state.saving === "qq_pre_reply_reaction" ? "disabled" : ""}>${state.saving === "qq_pre_reply_reaction" ? "正在保存…" : "保存贴回应设置"}</button>
        </footer>
      </form>
    </section>`;
  }

  function paint() {
    for (const root of state.roots) {
      if (!root) continue;
      if (root.id === "voiceReplyPolicyWorkspace") root.innerHTML = renderVoice();
      if (root.id === "pokePolicyWorkspace") root.innerHTML = renderPoke() + renderQqReaction();
      if (root.id === "forwardIntakeWorkspace") root.innerHTML = renderForwardIntake();
    }
  }

  function adopt(value) {
    state.voice = value.voice_reply || null;
    state.poke = value.poke || null;
    state.qqPreReplyReaction = value.qq_pre_reply_reaction || null;
    state.forwardIntake = value.forward_intake || null;
    state.forwardBounds = value.forward_bounds || {};
    state.editTokens = value.edit_tokens || {};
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
      state.voice = null;state.poke = null;state.qqPreReplyReaction = null;state.forwardIntake = null;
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
    if (!state.editTokens[group] || state.saving) return;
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
      } else if (group === "qq_pre_reply_reaction") {
        const emojiRaw = String(formElement(form, "emoji_id")?.value ?? "").trim();
        const emojiId = Number(emojiRaw);
        if (emojiRaw === "" || !Number.isInteger(emojiId) || emojiId < 0 || emojiId > QQ_REACTION_MAX_EMOJI_ID)
          throw new Error(`QQ 表情编号请输入 0 到 ${QQ_REACTION_MAX_EMOJI_ID} 之间的整数。`);
        const pickerMode = String(formElement(form, "picker_mode")?.value || "hybrid").trim();
        if (!["hybrid", "embedding", "laya_only", "static"].includes(pickerMode))
          throw new Error("请选择有效的贴表情挑选模式。");
        const semanticsMode = String(formElement(form, "semantics_mode")?.value || "auto").trim();
        if (!["auto", "emotional_keep", "processing_ack"].includes(semanticsMode))
          throw new Error("请选择有效的双轨语义模式。");
        const channelScope = String(formElement(form, "channel_scope")?.value || "group_only").trim();
        if (!["group_only", "all"].includes(channelScope))
          throw new Error("请选择有效的适用会话渠道。");
        const scope = String(formElement(form, "scope")?.value || "all").trim();
        if (!["all", "companion"].includes(scope))
          throw new Error("请选择有效的生效对话范围。");
        changes = {
          enabled: !!formElement(form, "enabled")?.checked,
          picker_mode: pickerMode,
          semantics_mode: semanticsMode,
          channel_scope: channelScope,
          scope,
          emoji_id: emojiId,
          clear_after_reply: !!formElement(form, "clear_after_reply")?.checked,
          turn_note_enabled: !!formElement(form, "turn_note_enabled")?.checked,
        };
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

    state.saving = group;
    const button = form.querySelector('button[type="submit"]');
    const message = form.querySelector("[data-host-options-message]");
    if (button) {button.disabled = true;button.textContent = "正在保存…";}
    if (message) {message.textContent = "";message.hidden = true;}
    let saved = false;
    try {
      const value = await api("POST", `host-options/${group}`, {edit_token: state.editTokens[group], changes});
      adopt(value);
      state.notices[group] = group === "voice" ? "已保存。插件重启后应用到新回复。"
        : group === "poke" ? "已保存，收到戳一戳的回应设置已生效。"
          : group === "qq_pre_reply_reaction" ? "已保存，QQ 消息气泡贴回应设置已生效。" : "已保存";
      saved = true;
    } catch (error) {
      const code = error.code || error.message;
      const text = errors[code] || error.message || errors.host_options_save_failed;
      if (message) {message.textContent = text + (code === "host_options_conflict" ? " 请先重新读取。" : "");message.hidden = false;}
    } finally {
      state.saving = "";
      if (saved) paint();
      else if (button) {button.disabled = false;button.textContent = group === "voice" ? "保存语音默认值"
        : group === "poke" ? "保存戳一戳设置"
          : group === "qq_pre_reply_reaction" ? "保存贴回应设置" : "保存合并转发设置";}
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
    void save(form.dataset.hostForm, form);
  }

  function onClick(event) {
    if (event.target?.closest?.("[data-host-reload]")) {
      event.preventDefault();void read();
    }
  }

  function unmount() {
    state.generation += 1;
    for (const [root, type, handler] of listeners) root.removeEventListener(type, handler);
    listeners = [];state.roots = [];
    onStatus = null;
  }

  function mount({voiceRoot = null, pokeRoot = null, forwardRoot = null, onStatus: statusCallback = null} = {}) {
    unmount();
    onStatus = typeof statusCallback === "function" ? statusCallback : null;
    state.roots = [voiceRoot, pokeRoot, forwardRoot].filter(Boolean);
    for (const root of state.roots) {
      root.dataset.hostOptionsRoot = "";
      for (const [type, handler] of [["change", onChange], ["submit", onSubmit], ["click", onClick]]) {
        root.addEventListener(type, handler);listeners.push([root, type, handler]);
      }
    }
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
      ["model_reply_enabled", "模型即兴回复", "收到戳一戳", ["模型", "即兴回复"]],
      ["model_reply_probability", "模型回复概率", "收到戳一戳", ["模型", "即兴回复"]],
      ["context_reply_enabled", "拍一拍上下文接话", "收到戳一戳", ["拍一拍", "戳一戳", "群聊接话", "上下文"]],
      ["context_delay_seconds", "上下文接话延迟秒数", "收到戳一戳", ["拍一拍", "戳一戳", "延迟", "群聊接话"]],
      ["replies", "可选回复", "收到戳一戳", ["戳戳文案", "预设短句"]],
    ].map(([field, label, sectionTitle, aliases]) => ({group: "poke", groupTitle: "平台动作",
      field, label, help: "", section: "received", sectionTitle, sectionCount: 1, aliases}));
    const qqReaction = [
      ["enabled", "开启回复前气泡贴表情", "QQ 消息气泡贴回应（回复前）", ["气泡贴表情", "回复前贴表情", "QQ 表情预回应"]],
      ["picker_mode", "贴表情挑选模式", "QQ 消息气泡贴回应（回复前）", ["混合智能", "纯向量语义选表情", "仅 Laya 选表情", "固定表情编号", "hybrid", "embedding", "laya_only"]],
      ["semantics_mode", "双轨语义模式", "QQ 消息气泡贴回应（回复前）", ["自动区分", "情感保留", "思考提示", "processing_ack", "emotional_keep"]],
      ["channel_scope", "适用会话渠道", "QQ 消息气泡贴回应（回复前）", ["仅群聊", "群聊与私聊", "私聊跳过", "group_only"]],
      ["scope", "生效对话范围", "QQ 消息气泡贴回应（回复前）", ["全部对话", "仅陪伴会话"]],
      ["emoji_id", "固定 / 兜底 QQ 表情编号", "QQ 消息气泡贴回应（回复前）", ["表情编号", "212", "Unicode", "1114111"]],
      ["clear_after_reply", "回复后撤回思考提示表情", "QQ 消息气泡贴回应（回复前）", ["撤回思考提示", "自动撤回", "processing_ack"]],
      ["turn_note_enabled", "告知主模型已保留的贴表情", "QQ 消息气泡贴回应（回复前）", ["尾注提示", "已保留贴表情", "KV-Cache"]],
    ].map(([field, label, sectionTitle, aliases]) => ({group: "qq_pre_reply_reaction", groupTitle: "平台动作",
      field, label, help: "", section: "qq_pre_reply_reaction", sectionTitle, sectionCount: 1, aliases}));
    const forward = [
      ["max_forwards", "每条消息中的转发数", "每次摄取的数量上限", ["合并转发", "上限"]],
      ["max_nodes", "单次最多展开节点数", "转发节点上限", ["合并转发", "节点", "300"]],
      ["max_depth", "嵌套深度", "转发嵌套层数", ["合并转发", "深度"]],
      ["parse_nested", "展开嵌套合并转发", "关闭时保留未展开提示", ["嵌套", "开关"]],
    ].map(([field, label, sectionTitle, aliases]) => ({group: "forward_intake", groupTitle: "合并转发理解",
      field, label, help: "", section: "intake", sectionTitle, sectionCount: 1, aliases}));
    return [...voice, ...poke, ...qqReaction, ...forward];
  }

  return {mount, unmount, searchEntries, get state() {return state;}};
})();
