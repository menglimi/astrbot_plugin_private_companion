/* Model configuration: task routing, voice, image generation and optional Laya decisions. */
"use strict";
window.CompanionModelsPage = (() => {
  const PREFIX = "/astrbot_plugin_private_companion/";
  const MODEL_TABS = new Set(["fn", "voice", "image", "search", "laya", "pricing", "quota"]);
  const routing = ["provider", "fallback", "max_output_tokens"];
  const MAX_MODEL_OUTPUT_TOKENS = 65536;
  const TASK_CONFIG_TIMEOUT_MS = 30000;
  const TASK_CONFIG_RETRY_TIMEOUT_MS = 30000;
  const VOICE_SAVE_TIMEOUT_MS = 30000;
  const fields = ["provider", "fallback", "prompt", "max_output_tokens", "timeout_seconds", "replacement_rules", "fallback_on_refusal", "refusal_terms", "replacement_scope"];
  const fieldLabel = { provider: "主模型提供方", fallback: "备用模型提供方", prompt: "附加提示词",
    max_output_tokens: "输出上限", timeout_seconds: "请求超时", replacement_rules: "替换规则",
    fallback_on_refusal: "拒答替代", refusal_terms: "拒答匹配词", replacement_scope: "替换作用范围" };
  const groups = [
    ["对话", [["conversation.reply", "对话回复", "AstrBot 核心回复与 V2 附加提示"],
      ["conversation.poke_reply", "戳一戳回复", "收到戳一戳时生成简短自然的回应"],
      ["conversation.context_image_caption", "图片摘要", "为已授权的历史图片提取可见内容"],
      ["conversation.image_narration", "当前图片转述", "为本轮已授权图片生成简短文字描述"],
      ["conversation.video_narration", "原生视频转述", "可选任务：无视频模型时留空自动跳过，不影响日常聊天与测试。将原视频或压缩视频交给原生视频（如 Gemini）或 OpenAI 兼容视觉中转模型理解；支持主备降级与外置插件避让"]]],
    ["感知", [["screen.interpretation", "屏幕解读", "分析已授权截图与摄像头单帧，需要支持图片的模型"],
      ["conversation.image_review", "图片审核", "检查群聊成图的可见内容"],
      ["reality.text", "现实提醒文案", "现实提醒、唤醒回执和短回复的文字生成"]]],
    ["主动与整理", [["proactive.plan", "主动联系规划", "双阶段模式下判断时机并整理新回合切口"],
      ["proactive.compose", "主动联系写作", "按所选方式生成主动消息正文"],
      ["proactive.judge", "主动联系复核", "复核主动消息是否符合当前人格与来源"],
      ["memory.reflect", "事实整理", "从已授权素材整理认识"]]],
    ["生活与成长", [["calendar.plan", "日程规划", "基于已有目标规划下一步"], ["role.state.maintain", "角色状态", "维护角色的连续生活状态"], ["role.reading.consume", "阅读理解", "阅读实际提供的原文"], ["role.growth.progress", "成长进展", "根据已完成确认提出进展"]]],
    ["私人书写", [["role.journal.diary", "日记", "保存私人书写"], ["role.journal.dream", "梦境", "保存梦境记录"], ["role.journal.derive", "书写整理", "整理已有文字素材"], ["role.journal.select", "素材选择", "选择本次书写素材"]]],
    ["学习", [["role.expression.learn", "表达学习", "从当前会话的原始素材提炼表达规则"],
      ["role.expression.review", "回复表达复核", "发送前检查规则应用是否自然"],
      ["role.expression.contact_review", "主动表达复核", "主动消息发送前检查表达"],
      ["role.self_review", "每日复盘", "从近期执行记录提炼调整"]]],
    ["内容工作", [["content.authoring.draft", "内容起草", "根据用户要求与已有素材创作或续写作品"],
      ["image.prompt_authoring", "文生图文案与提示词润色", "将场景意图润色为文生图提示词与画面文案，与地图伴侣共用可回退模型槽位"]]],
  ];
  const names = new Map(groups.flatMap(([group, items]) => items.map(([kind, label, description]) => [kind, { group, label, description }])));
  const errors = {
    model_configuration_host_managed: "普通回复模型由 AstrBot 当前会话管理；此处只保存对话附加提示。",
    configuration_revision_conflict: "配置已变化，草稿保留；核对当前值后再保存。", idempotency_key_conflict: "原保存请求与当前内容不一致，请刷新后核对。",
    model_configuration_invalid: "请核对任务配置、模型提供方和输出上限。", model_task_unavailable: "此任务已不再注册，请刷新列表。",
    model_provider_unavailable: "所选 AstrBot 模型未加载或暂不可用于 V2。", model_capability_mismatch: "所选模型提供方不支持这项任务。", model_output_limit: "输出上限超过所选模型提供方能力。",
    model_catalog_unavailable: "无法读取已加载的 AstrBot 文本模型提供方。",
    model_defaults_invalid: "陪伴通用模型参数未通过校验，请重新选择模型提供方。",
    model_defaults_unavailable: "当前环境暂不支持在此修改陪伴通用模型，请到 AstrBot 插件配置页调整。",
    host_provider_unavailable: "所选 AstrBot 文本模型提供方当前不可用或暂不支持 V2。",
    account_config_save_failed: "全局默认模型写入失败，请检查插件配置文件权限。",
    model_fallback_duplicate: "备用模型提供方必须与主模型提供方不同。", core_access_required: "当前账号没有管理权限。", dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开小屋。",
    staging_not_initialized: "角色数据尚未就绪。请先在「账号与会话」完成角色映射并准备启动；共享启动模型会自动跟随 AstrBot 当前模型，也可在账号页固定。", staging_host_terminated: "插件已停止，请重新打开插件。", bridge_timeout: "连接超时，请核对原保存结果。",
    model_route_invalid: "替换规则未通过校验：请检查规则默认模型提供方、匹配方式与时段。",
    model_refused: "所选模型提供方拒绝了这次请求。",
    model_probe_timeout: "测试超时，结果未知。", model_probe_failed: "模型提供方未返回可确认结果。",
    model_provider_changed: "测试期间模型提供方已变化，请重新测试。",
    model_voice_probe_timeout: "语音测试超时，结果未知。", model_voice_probe_failed: "语音合成未返回可确认结果。",
    model_voice_provider_unavailable: "语音服务尚未加载。", model_voice_audio_invalid: "语音服务未返回有效音频。",
    model_voice_audio_read_failed: "语音文件已生成，但读取试听音频失败。",
    model_voice_provider_changed: "测试期间语音服务已变化，请重新测试。",
    model_image_store_failed: "生图开关保存失败，请检查插件数据目录权限。",
    model_image_output_unavailable: "生图扩展尚未提供配置接口。", model_image_output_conflict: "生图配置已在其他页面更新，请重新读取后再保存。",
    model_image_output_busy: "当前有生图任务正在执行，请稍后保存。", model_image_output_invalid: "生图配置未通过校验，请检查模型、地址、参数与优先级。",
    model_image_output_idle_unload_invalid: "ComfyUI 空闲自动释放显存等待秒数仅支持 0（关闭）或 60–3600 秒的整数，请调整后再保存。",
    model_image_output_unconfigured: "还没有可用的生图模型：先添加并启用一个在线模型，或配置 ComfyUI / SD WebUI，再打开总开关。",
    model_image_output_store_failed: "配置已读取，但写不回插件数据目录。请检查目录权限或被其它程序占用后重试。",
    model_image_output_failed: "生图模型配置读取或保存失败。",
    model_image_local_probe_failed: "本地生图后端探测未完成，请检查服务状态与网络连接。",
    staging_session_still_stopping: "V2 当前会话仍在停止，请稍等片刻后再重连。",
    staging_native_reconnect_failed: "V2 执行器重连失败，请查看 AstrBot 日志中的 CompanionV2 错误后再试。",
    model_request_invalid: "请求未通过校验，请刷新后重试。",
    staging_profile_conflict: "当前角色映射已变化，请在账号与会话重新读取。",
    tts_provider_invalid: "语音服务配置未通过校验，请核对必填项。", tts_provider_missing: "语音服务不存在，请刷新列表。",
    tts_provider_exists: "服务标识已存在，请换一个。", tts_provider_unsupported: "当前 AstrBot 版本不支持动态管理语音服务。",
    tts_provider_test_timeout: "连接测试超时，请检查网络、代理和上游服务状态。",
    tts_provider_test_failed: "连接测试未通过，请核对地址、密钥、代理和模型参数。",
    tts_provider_test_unsupported: "该语音服务不支持连接自检，可继续使用测试合成验证。",
    tts_provider_unloaded: "语音服务尚未加载，请先启用并刷新宿主状态。",
    tts_provider_changed: "语音服务在测试期间已变化，请刷新后重试。",
    laya_config_conflict: "Laya 配置已变化，请刷新后再保存。", laya_config_invalid: "Laya 配置未通过校验，请核对接入方式。",
    laya_config_unreadable: "Laya 配置无法读取，请检查插件数据目录。", laya_endpoint_missing: "远程或 OpenAI 兼容网关模式需要填写服务地址。",
    laya_endpoint_invalid: "Laya 服务地址必须是 HTTP(S) 地址。", laya_model_invalid: "Laya 检查点选择无效。",
    laya_mode_invalid: "Laya 接入方式无效。", laya_package_missing: "当前 AstrBot Python 环境未安装 Laya。",
    laya_initialization_failed: "Laya Router 初始化失败，请检查安装和运行环境。", laya_inference_failed: "Laya 本地推理失败，请查看详细日志。",
    laya_initializing: "Laya 本地模型正在预热，请就绪后再测试；聊天继续按原有流程处理。",
    laya_model_path_invalid: "本地检查点目录不完整，请选择含有 Laya 权重、配置和分词器的文件夹。",
    laya_inference_timeout: "Laya 本地判断超过调用超时，本轮继续普通回复流程。",
    laya_transport_failed: "Laya 连接失败，请检查地址、网络和远程服务状态；部分网关会直接断开无效密钥，请同时核对 API Key。", laya_http_error: "Laya HTTP 服务返回错误，详细信息见下方。",
    laya_auth_failed: "判断服务鉴权失败，请核对 API Key 与服务端访问权限。",
    laya_response_invalid: "Laya 返回缺少官方 SystemOne 所需分类。", laya_contract_invalid: "Laya 分类超出插件决策合同，已拒绝采用。",
    laya_rule_skip: "这类事件由程序规则处理，不调用 Laya。", laya_no_decision_fields: "没有启用任何 Laya 决策分类。",
    laya_disabled: "Laya 当前未启用。",
    laya_circuit_open: "Laya 端点熔断冷却中，本轮快速放行。",
    laya_gpu_unavailable: "当前 AstrBot Python 的 PyTorch 未启用 CUDA，本地 Laya 已跳过。",
    laya_astrbot_provider_unavailable: "未检测到可用的 AstrBot 判断提供商，请先在 AstrBot 中新增并启用。",
    laya_astrbot_provider_error: "AstrBot 判断提供商调用失败，请检查模型提供商配置与日志。",
    laya_response_too_large: "Laya 响应体积超过上限，已拒绝解析。",
    laya_multimodal_unsupported: "当前判断后端不支持原生图片输入，已降级为纯文本。",
    search_config_conflict: "搜索配置已变化，请刷新后再保存。", search_config_invalid: "搜索配置无效，请刷新并重新选择 Provider。",
    search_config_unreadable: "搜索配置文件无法读取。", search_config_unavailable: "无法读取搜索服务配置。",
  };
  /* Real dashboard bridges reject failed requests with the error code carried in
     Error.message; the mocked bridge resolves error envelopes with Error.code. */
  const fail = (err, fallback) => errors[err.code] || errors[err.message]
    || window.CompanionPricingWorkbench?.ERRORS?.[err.code]
    || window.CompanionPricingWorkbench?.ERRORS?.[err.message]
    || window.CompanionQuotaWorkbench?.ERRORS?.[err.code]
    || window.CompanionQuotaWorkbench?.ERRORS?.[err.message]
    || err?.reason || fallback;
  /* 后端把机器码放在信封的 message 上（页面桥只转发 message），所以取码要同时
     看 data.code 与 message；reason 里若是人话则原样保留。 */
  const CODE = /^[a-z][a-z0-9_]{2,60}$/;
  const codeOf = wrapped => wrapped?.data?.code
    || (CODE.test(wrapped?.message || "") ? wrapped.message : "") || "";
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const failure = (code, confirmed = false, details = {}) => Object.assign(new Error(code), { code, confirmed, ...details });
  const states = new Map();
  const EXPAND_KEY = "companion-model-expanded.v1";
  function expandStorageKey(scopeKey) { return EXPAND_KEY + ":" + scopeKey; }
  function restoreExpanded(scopeKey) {
    try { const raw = localStorage.getItem(expandStorageKey(scopeKey)); const parsed = raw ? JSON.parse(raw) : null;
      return parsed && typeof parsed === "object" ? parsed : {}; } catch { return {}; }
  }
  function rememberExpanded(state, key) {
    try { const scopeKey = state.__scopeKey; if (!scopeKey) return;
      localStorage.setItem(expandStorageKey(scopeKey), JSON.stringify(state.expOpen || {})); } catch { }
  }
  let root = null, path = null, taskPath = null, key = null, state = null, version = 0, windowAvailable = true, explicitEndpointMode = false, onTabChange = null;
  let deferChangeRender = false, deferredRenderPending = false, pointerResetTimer = null, pointerGuardTimer = null, renderSeq = 0;
  const POINTER_GUARD_MS = 1200;
  const handledInsideClicks = new WeakSet();
  let fbPortal = null, fbPopComposing = false, fbPointerDownInside = false, fbPosRaf = 0, fbDragIndex = -1, fbViewportListening = false;
  let wsShell = null, wsMain = null, wsDock = null, wsMask = null, wsDrawer = null, wsQuotaModalHost = null;
  let overlayCloseTimer = null, overlayWasOpen = false;
  let dockCloseTimer = null, dockWasOpen = false, dockHadReport = false, reportCloseTimer = null;
  let quickCloseTimer = null, advAnimTimer = null;
  const current = (ticket, s) => ticket === version && state === s && root?.isConnected;
  function clearPointerTimers() {
    if (pointerResetTimer) { clearTimeout(pointerResetTimer); pointerResetTimer = null; }
    if (pointerGuardTimer) { clearTimeout(pointerGuardTimer); pointerGuardTimer = null; }
  }
  function resetPointerTransientState({ flushDeferred = true } = {}) {
    clearPointerTimers();
    deferChangeRender = false;
    fbPointerDownInside = false;
    if (flushDeferred && deferredRenderPending) {
      deferredRenderPending = false;
      if (root?.isConnected && state) render();
    } else if (!flushDeferred) {
      deferredRenderPending = false;
    }
  }
  function armPointerGuard() {
    if (pointerGuardTimer) { clearTimeout(pointerGuardTimer); pointerGuardTimer = null; }
    if (typeof setTimeout === "function") {
      pointerGuardTimer = setTimeout(() => {
        pointerGuardTimer = null;
        resetPointerTransientState({ flushDeferred: true });
      }, POINTER_GUARD_MS);
      if (typeof pointerGuardTimer?.unref === "function") pointerGuardTimer.unref();
    }
  }
  function isPrimaryPointerEvent(event) {
    if (!event) return true;
    if (event.button !== undefined && event.button !== 0) return false;
    if (event.isPrimary === false) return false;
    return true;
  }
  const SECRET_EYE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></svg>';
  const SECRET_EYE_OFF_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/></svg>';

  function secretPillState({ saved = false, hint = "", draft = "", clear = false, kind = "key" } = {}) {
    if (clear) {
      return {
        cls: "is-warn",
        text: kind === "proxy" ? "⚠ 保存后清除代理" : "⚠ 保存后清除",
      };
    }
    if (String(draft || "").trim()) {
      return {
        cls: "is-pending",
        text: kind === "proxy" ? "● 待保存新配置 · 点击保存生效" : "● 待保存新密钥 · 点击保存生效",
      };
    }
    if (saved) {
      const cleanHint = String(hint || "").trim();
      return {
        cls: "is-saved",
        text: cleanHint ? `✓ 已保存 · ${cleanHint}` : "✓ 已保存",
      };
    }
    return { cls: "is-empty", text: "未配置" };
  }
  function secretPillMarkup(opts, pillId, extraClass = "") {
    const st = secretPillState(opts);
    const cls = ["model-secret-pill", extraClass, st.cls].filter(Boolean).join(" ");
    return `<span class="${cls}" data-secret-pill="${esc(pillId)}">${esc(st.text)}</span>`;
  }
  function secretPlaceholderText({ saved = false, hint = "", emptyText = "请输入" } = {}) {
    if (!saved) return emptyText;
    const cleanHint = String(hint || "").trim();
    return cleanHint ? `已保存（${cleanHint}）· 留空保留` : "已保存 · 留空保留";
  }
  function secretEyeMarkup(eyeId, { hasDraft = false, revealed = false, disabled = false } = {}) {
    const isShown = Boolean(revealed && hasDraft && !disabled);
    const hideAttr = (!hasDraft || disabled) ? " hidden" : "";
    return `<button type="button" class="model-secret-eye" data-secret-eye="${esc(eyeId)}" aria-label="${isShown ? "隐藏刚输入的密钥" : "显示刚输入的密钥"}" aria-pressed="${isShown ? "true" : "false"}" title="${isShown ? "隐藏草稿" : "核对刚输入的密钥"}"${hideAttr}>${isShown ? SECRET_EYE_OFF_ICON : SECRET_EYE_ICON}</button>`;
  }
  function secretRevealedSet(s) {
    if (!s) return new Set();
    if (!(s.revealedSecrets instanceof Set)) s.revealedSecrets = new Set();
    return s.revealedSecrets;
  }
  function syncSecretLiveUi(s, pillId, opts, { eyeId = "", inputEl = null } = {}) {
    const st = secretPillState(opts);
    const hasDraft = String(opts?.draft || "").length > 0;
    const pillNode = root?.querySelector?.(`[data-secret-pill="${cssEscape(pillId)}"]`);
    if (pillNode) {
      pillNode.classList.remove("is-empty", "is-saved", "is-pending", "is-warn");
      pillNode.classList.add(st.cls);
      pillNode.textContent = st.text;
    }
    if (eyeId) {
      const revealed = secretRevealedSet(s);
      if (!hasDraft && revealed.has(eyeId)) {
        revealed.delete(eyeId);
        if (inputEl && inputEl.type !== "password") inputEl.type = "password";
      }
      const eyeBtn = root?.querySelector?.(`[data-secret-eye="${cssEscape(eyeId)}"]`);
      if (eyeBtn) {
        const isShown = Boolean(revealed.has(eyeId) && hasDraft && !inputEl?.disabled);
        eyeBtn.hidden = !hasDraft || Boolean(inputEl?.disabled);
        const nextFlag = String(isShown);
        if (eyeBtn.dataset.eyeShown !== nextFlag) {
          eyeBtn.dataset.eyeShown = nextFlag;
          eyeBtn.setAttribute("aria-pressed", nextFlag);
          eyeBtn.setAttribute("aria-label", isShown ? "隐藏刚输入的密钥" : "显示刚输入的密钥");
          eyeBtn.title = isShown ? "隐藏草稿" : "核对刚输入的密钥";
          eyeBtn.innerHTML = isShown ? SECRET_EYE_OFF_ICON : SECRET_EYE_ICON;
        }
      }
    }
    return Boolean(pillNode);
  }
  function toggleSecretEye(s, eyeBtn) {
    const eyeId = eyeBtn?.dataset?.secretEye;
    if (!eyeId || eyeBtn.hidden || eyeBtn.disabled) return false;
    const wrap = eyeBtn.closest?.(".model-secret-input-wrap");
    const inputEl = wrap?.querySelector?.("input");
    if (!inputEl || !inputEl.value) return false;
    const revealed = secretRevealedSet(s);
    const nextShown = !revealed.has(eyeId);
    if (nextShown) revealed.add(eyeId);
    else revealed.delete(eyeId);
    inputEl.type = nextShown ? "text" : "password";
    eyeBtn.dataset.eyeShown = String(nextShown);
    eyeBtn.setAttribute("aria-pressed", String(nextShown));
    eyeBtn.setAttribute("aria-label", nextShown ? "隐藏刚输入的密钥" : "显示刚输入的密钥");
    eyeBtn.title = nextShown ? "隐藏草稿" : "核对刚输入的密钥";
    eyeBtn.innerHTML = nextShown ? SECRET_EYE_OFF_ICON : SECRET_EYE_ICON;
    inputEl.focus?.({ preventScroll: true });
    return true;
  }
  function imageOpenAiBareUrlHint(item) {
    if (!item || imageEffectivePlatform(item) !== "openai") return "";
    const raw = String(item.base_url || "").trim();
    if (!raw) return "";
    try {
      const parsed = new URL(raw);
      if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) return "";
      if (parsed.pathname === "" || parsed.pathname === "/") {
        return `多数中转站 OpenAI 兼容地址需包含 /v1，如 ${parsed.origin}/v1（未带路径时会直接请求 /images/generations）`;
      }
    } catch {}
    return "";
  }
  function syncImageUrlHintLive(base, item) {
    const slot = root?.querySelector?.(`[data-img-url-hint="${cssEscape(base)}"]`);
    if (!slot) return false;
    const hint = imageOpenAiBareUrlHint(item);
    slot.textContent = hint;
    slot.hidden = !hint;
    const format = root.querySelector('[data-img-format-help="' + cssEscape(base) + '"]');
    if (format) format.textContent = imageResponseFormatHelp(item);
    const legacy = root.querySelector('[data-img-legacy-note="' + cssEscape(base) + '"]');
    if (legacy) {
      legacy.textContent = imageLegacyQualityNote(item);
      legacy.hidden = !legacy.textContent;
    }
    return true;
  }
  function syncImageRouteMetaLive(i, ref, item) {
    const card = root?.querySelector?.(`[data-img-route-card="${cssEscape(ref)}"]`);
    if (!card) return false;
    const host = card.querySelector(".model-img-route-host");
    if (host) {
      host.textContent = imageRouteHost(item?.base_url);
      host.title = String(item?.base_url || "");
    }
    const supportEl = card.querySelector(".model-img-route-support");
    if (supportEl && i.configDraft) {
      const support = imageRouteAvailable(i.configDraft, ref, imageCurrentOperation(i));
      supportEl.textContent = support;
      supportEl.className = `model-img-route-support ${imageRouteSupportTone(support)}`;
    }
    return true;
  }

  function renderAfterChange() {
    if (deferChangeRender) {
      deferredRenderPending = true;
      return;
    }
    render();
  }
  const taskOf = (s, kind) => s.status?.tasks.find(task => task.kind === kind) || null;
  const configSource = source => ({ default: "插件默认", host_conversation: "AstrBot 会话", installation: "全局默认", role: "角色默认", window: "会话设置" }[source] || "上级配置");
  const windowLabel = () => "仅此会话";
  function modelScopeHint(s, task = null, draft = null) {
    const workbench = window.CompanionWorkbench;
    const object = workbench.scopeObjectForEndpoint(PREFIX + taskPath);
    const layer = draft?.layer || s.layer;
    const lines = [`保存到：${workbench.saveScopeLabel(layer, object)}`];
    if (task && draft) {
      for (const name of fields) {
        const field = task.fields[name];
        if (field && draft.inherited[name]) lines.push(`${fieldLabel[name]}继承自：${configSource(field.inherited_source || "default")}`);
      }
    }
    lines.push("下一次任务生效");
    return workbench.scopeHintMarkup(lines.join("\n"));
  }
  const adoption = state => ({ applied: "已采用", next_task: "下次任务", consumer_not_started: "尚未运行", failed: "采用失败", pending: "等待采用", restart_required: "需重启" }[state] || state);
  const taskName = kind => names.get(kind) || { group: "其他任务", label: "其他模型任务", description: "V2 注册任务" };
  const taskGroups = s => {
    const registered = new Set(snapshot(s).map(task => task.kind));
    const known = groups.map(([group, items]) => [group, items.filter(([kind]) => registered.has(kind))])
      .filter(([, items]) => items.length);
    const other = snapshot(s).filter(task => !names.has(task.kind))
      .map(task => [task.kind, taskName(task.kind).label, taskName(task.kind).description]);
    return other.length ? [...known, ["其他任务", other]] : known;
  };
  const snapshot = s => s?.status?.tasks || [];
  const fallbackList = value => [...new Set((Array.isArray(value) ? value : String(value || "").split("\n")).filter(Boolean))];
  const fallbackText = value => fallbackList(value).join("\n");
  const routeBackups = (value, primary) => fallbackList(value).filter(id => id !== primary);
  const supportsFallbackChain = s => Array.isArray(s.status?.global_defaults?.fallback_provider_ids);
  const coreReply = task => task?.execution_path === "astrbot_core";
  const nonCoreTasks = s => snapshot(s).filter(task => !coreReply(task));
  const taskFields = task => coreReply(task) ? ["prompt", "replacement_rules"] : fields;
  /* A cleared field still has a row saved on this layer, so it counts as
     "configured here" exactly like an explicit one; the editor card already
     treats it that way (its draft is not inherited). */
  const ownsField = (task, name) => !!(task.fields[name]?.explicit
    || task.fields[name]?.cleared || task.fields[name]?.replaced);
  const isRouteFollowing = (task, draft) => {
    if (coreReply(task)) return true;
    if (draft) return Boolean(draft.inherited.provider && draft.inherited.fallback);
    return !ownsField(task, "provider") && !ownsField(task, "fallback");
  };
  const isPrimaryFollowing = (task, draft) => {
    if (coreReply(task)) return true;
    return draft ? Boolean(draft.inherited.provider) : !ownsField(task, "provider");
  };
  function followStats(s) {
    const list = nonCoreTasks(s);
    let following = 0;
    for (const task of list) {
      if (isRouteFollowing(task, s.drafts.get(task.kind))) following++;
    }
    return { total: list.length, following, pinned: list.length - following };
  }
  function seedFollowMatrixDraft(s) {
    const map = {};
    for (const task of nonCoreTasks(s)) {
      map[task.kind] = isRouteFollowing(task, s.drafts.get(task.kind));
    }
    return map;
  }
  function followMatrixChoice(s, task) {
    if (s.followMatrixDraft && Object.hasOwn(s.followMatrixDraft, task.kind)) {
      return Boolean(s.followMatrixDraft[task.kind]);
    }
    return isRouteFollowing(task, s.drafts.get(task.kind));
  }
  function followMatrixChanges(s) {
    const toFollow = [], toPin = [];
    for (const task of nonCoreTasks(s)) {
      const draft = s.drafts.get(task.kind);
      if (!draft || draft.pending || draft.stale) continue;
      const currentFollowing = isRouteFollowing(task, draft);
      const desiredFollowing = followMatrixChoice(s, task);
      if (desiredFollowing && !currentFollowing) toFollow.push(task.kind);
      else if (!desiredFollowing && currentFollowing) toPin.push(task.kind);
    }
    return { toFollow, toPin };
  }
  const fallbackFor = task => {
    if (coreReply(task)) return "";
    const field = task.fields.fallback;
    /* Recovery cleared a stored fallback that duplicated the primary; the task
       really has no fallback even though the inherited value is still visible.
       ``emptied`` covers rows inherited from another layer, which are not the
       editor's own choice but are just as unusable. */
    if (field?.cleared || field?.emptied) return "";
    if (field?.explicit) return field.value || "";
    return field?.value || field?.inherited_value || task.fields.provider?.inherited_value
      || task.fields.provider?.value || "";
  };
  const providerSupportsTask = (task, provider) => Boolean(provider) && (
    task.capabilities.every(cap => provider.capabilities.includes(cap))
    || (task.kind === "conversation.video_narration"
        && provider.supports_video_relay === true
        && provider.capabilities.includes("text"))
  );
  const available = (s, task) => s.status.providers.filter(p => providerSupportsTask(task, p));
  /* The inherited value is computed for the parent layer alone, so with a local
     primary override it can differ from the fallback this route actually runs.
     The projected value already reflects the real route; prefer it and fall back
     to the inherited value only when it is empty. */
  /* Output use of a field. An emptied fallback is not a fallback even though the
     parent view still carries a value for it, and for a settled primary the
     inherited value can be a route this layer will never try. */
  const effective = (task, draft, name) => {
    if (!draft.inherited[name]) return draft.values[name];
    if (name === "fallback") return fallbackShown(task, draft);
    return task.fields[name].inherited_value;
  };
  const providerFor = (task, draft) => coreReply(task) ? "" : effective(task, draft, "provider");
  /* The primary this draft would save: a local value, or the parent value when
     the user switches back to following it. */
  const draftedProvider = (task, draft) => draft.inherited.provider
    ? task.fields.provider.inherited_value : draft.values.provider;
  /* Recovery emptied an inherited fallback only because it collided with the
     primary this layer inherits. Moving the primary here — explicitly or by
     following the parent instead — makes it live again, so the draft has to
     account for it before saving. */
  const primaryMoved = (task, draft) =>
    draftedProvider(task, draft) !== task.fields.provider.value;
  /* Recovery emptied an inherited fallback because it collided with the primary
     this layer inherits. Moving the primary makes it live again as the profile's
     fallback default — unless that default is the new primary, which collides
     again. Returns null when the field is not an emptied inherited fallback. */
  const emptiedFallback = (task, draft, name) => {
    const field = task.fields[name];
    if (!field.emptied || field.cleared) return null;
    if (!primaryMoved(task, draft)) return "";
    const value = field.recovered_value || field.stored_value || "";
    return value === draftedProvider(task, draft) ? "" : value;
  };
  /* True when the draft resets a local fallback row but routing may still
     resolve it to something this page cannot name (stale parent row, changed
     primary). The host validates the save against the real route. */
  const fallbackUnknown = (task, draft) => {
    const field = task.fields.fallback;
    if (!draft.inherited.fallback) return false;
    if (field.explicit || field.replaced || field.cleared) {
      /* The draft decides the primary, not the saved snapshot: switching it to
         follow the parent is just as much a change as picking a value. */
      const primarySettledHere = !draft.inherited.provider;
      return !(primarySettledHere && field.parent_stored_usable);
    }
    if (primaryMoved(task, draft) && field.parent_stored && field.parent_stored_usable) {
      const parentPrimaryStable = ["role", "window"].includes(task.fields.provider.inherited_source);
      return draft.inherited.provider && !parentPrimaryStable;
    }
    return false;
  };
  /* The fallback the card should show and validate for this draft. A local row
     that is being reset gives way to the parent's *stored* value when that row
     is usable as-is; otherwise it is left unnamed rather than guessed. */
  const fallbackShown = (task, draft) => {
    if (!draft.inherited.fallback) return draft.values.fallback;
    const field = task.fields.fallback;
    const emptied = emptiedFallback(task, draft, "fallback");
    if (emptied !== null) return emptied;
    if (field.explicit || field.replaced || field.cleared) {
      return fallbackUnknown(task, draft) ? "" : field.parent_stored;
    }
    /* An inherited row can be repointed by recovery too; once this draft moves
       the primary, the parent's stored row is what runs again — unless that row
       is stale, in which case recovery keeps the value already projected. */
    if (primaryMoved(task, draft) && field.parent_stored) {
      if (!field.parent_stored_usable) return field.value || "";
      /* Following the parent re-runs recovery for the parent's primary. If that
         primary itself came back from recovery, the stored fallback may collide
         with it and be dropped; don't name a value the host will discard. */
      const parentPrimaryStable = ["role", "window"].includes(task.fields.provider.inherited_source);
      if (draft.inherited.provider && !parentPrimaryStable) return "";
      return field.parent_stored;
    }
    return field.value || field.inherited_value;
  };
  /* The routing ceiling of one draft: the strictest output capability among the
     providers this task can be sent to. Replacement-rule targets count too,
     because routing may pick one of them for the same task. */
  const limitProviders = (s, task, draft) => [...new Set([
      effective(task, draft, "provider"), ...fallbackList(effective(task, draft, "fallback")),
      ...ruleOf(s, task.kind).map(rule => String(rule.provider_id || ""))])]
    .filter(Boolean)
    .map(id => s.status.providers.find(provider => provider.id === id) || null);
  const providerLimit = provider => provider?.max_output_tokens || MAX_MODEL_OUTPUT_TOKENS;
  const limitFor = (s, task, draft) => Math.min(MAX_MODEL_OUTPUT_TOKENS,
    ...limitProviders(s, task, draft).map(providerLimit));
  /* The provider that actually caps this draft, so the hint can say where the
     number came from instead of naming every routed provider. */
  const limitOwner = (s, task, draft) => limitProviders(s, task, draft)
    .reduce((owner, provider) => !owner || providerLimit(provider) < providerLimit(owner) ? provider : owner, null);
  const limitExcess = (s, task, draft) => { const limit = limitFor(s, task, draft);
    const value = effective(task, draft, "max_output_tokens");
    return value > limit ? {value, limit, owner: limitOwner(s, task, draft)} : null; };
  /* A registry default is clamped by routing at send time, so a task may keep
     following it even when the ceiling is lower. */
  const limitIsDefault = task => (task.fields.max_output_tokens.inherited_source || "default") === "default";
  /* 回复任务的上限来自插件自己的「最大输出 Token」，不是 Provider 自报的能力：
     Provider 设置里根本没有这个数字，改那里也调不动它。提示必须指向插件配置，
     否则用户只会去模型提供方里找一个不存在的上限。旧后端没有 basis 字段时按
     Provider 处理，保留原有措辞。 */
  const pluginOutputSetting = "「配置 → 插件 → 我会永远陪着你 → 最大输出 Token」";
  const limitIsPluginGlobal = excess => excess.owner?.max_output_tokens_basis === "plugin_global";
  const limitOrigin = excess => limitIsPluginGlobal(excess)
    ? `插件全局『最大输出 Token』（当前 ${excess.owner.plugin_global_max_output_tokens}）`
    : `所选模型提供方的 ${excess.limit}`;
  /* 全局值低于结构任务的下限时，插件按地板值上报；不解释一句，界面上的数字
     就像凭空冒出来的。 */
  const limitFloorNote = excess => limitIsPluginGlobal(excess) && excess.owner.floor_applied
    ? `该任务至少需要 ${excess.owner.floor_applied}，插件按 ${excess.owner.floor_applied} 上报。` : "";
  const sentence = (...parts) => parts.filter(Boolean).join("");
  /* Only a value the user saved explicitly is clamped to the ceiling. An
     inherited value keeps following its source: pinning it would silently turn
     "follow the default" into a saved number, which is exactly what the larger
     registry defaults must not cause. */
  function fitLimit(s, task, draft) { const excess = limitExcess(s, task, draft);
    if (!excess) return null;
    if (draft.inherited.max_output_tokens) return {basis: "inherited", ...excess};
    draft.values.max_output_tokens = excess.limit; draft.inherited.max_output_tokens = false;
    return {basis: "adjusted", ...excess}; }
  function limitNotice(task, draft, fit) { const label = taskName(task.kind).label;
    if (fit.basis === "adjusted")
      return sentence(`${label} 的输出上限已调整为 ${fit.limit}，请核对后保存。`, limitFloorNote(fit));
    const from = limitOrigin(fit);
    return sentence(limitIsDefault(task)
      ? `${label}：继承的默认输出上限 ${fit.value} 高于${from}，发送时会按 ${fit.limit} 生效。`
      : `${label}：继承的输出上限 ${fit.value} 超过${from}；跟随上级不会被改写，请显式设置上限或改回上级。`,
      limitFloorNote(fit)); }
  function limitHint(s, task, draft) { const excess = limitExcess(s, task, draft); if (!excess) return "";
    const from = limitOrigin(excess), floor = limitFloorNote(excess);
    if (!draft.inherited.max_output_tokens)
      return limitIsPluginGlobal(excess)
        ? sentence(`输出上限 ${excess.value} 超过${from}。`,
          `请先把${pluginOutputSetting}调高，或把本任务上限调到 ${excess.limit}。`, floor)
        : `输出上限 ${excess.value} 超过${from}，保存会被拒绝。`;
    return sentence(limitIsDefault(task)
      ? `继承的默认输出上限 ${excess.value} 高于${from}，发送时会按 ${excess.limit} 生效。`
      : `继承的输出上限 ${excess.value} 超过${from}，发出时会被拒绝；请显式设置上限或改回上级。`, floor); }
  function limitProblem(s, task, draft) { const excess = limitExcess(s, task, draft); if (!excess) return "";
    const from = limitOrigin(excess);
    if (!draft.inherited.max_output_tokens)
      return limitIsPluginGlobal(excess)
        ? `输出上限 ${excess.value} 超过${from}，请先调高插件全局设置或把本任务上限调到 ${excess.limit}`
        : `输出上限 ${excess.value} 超过${from}，请调低后再保存`;
    return limitIsDefault(task) ? ""
      : `继承的输出上限 ${excess.value} 超过${from}，请显式设置上限或改回上级`; }
  const rowFallback = (task, draft) => {
    if (coreReply(task)) return "";
    if (draft && (!draft.inherited.fallback || draft.touched)) return effective(task, draft, "fallback");
    return fallbackFor(task);
  };
  const storageKey = kind => key + ":" + kind;
  const shown = (s, task) => { const info = taskName(task.kind), draft = s.drafts.get(task.kind);
    const custom = draft ? taskFields(task).some(name => !draft.inherited[name]) : taskFields(task).some(name => ownsField(task, name));
    const fb = rowFallback(task, draft);
    return (!s.providerFilter || s.providerFilter === providerFor(task, draft) || fallbackList(fb).includes(s.providerFilter))
      && (!s.lane || s.lane === "all" || s.lane === task.lane)
      && (!s.custom
        || (s.custom === "custom" && custom)
        || (s.custom === "inherited" && !custom)
        || (s.custom === "nofb" && !coreReply(task) && !fb))
      && (info.label + info.group + info.description + task.kind).toLocaleLowerCase().includes(s.query.toLocaleLowerCase()); };
  const visible = s => snapshot(s).filter(task => shown(s, task));
  const selected = s => s.selection.filter(kind => taskOf(s, kind) && !coreReply(taskOf(s, kind)));
  const pendingCount = s => snapshot(s).reduce((count, task) => { const draft = s.drafts.get(task.kind); return count + (draft && !draft.pending && dirty(task, draft) ? 1 : 0); }, 0);
  const pendingSaveCount = s => snapshot(s).reduce((count, task) => count + (s.drafts.get(task.kind)?.pending ? 1 : 0), 0);
  function readPending(kind) { try { const p = JSON.parse(sessionStorage.getItem(storageKey(kind)));
    if (!p || p.kind !== kind || typeof p.operation_key !== "string" || typeof p.edit_token !== "string" || !p.changes || !Array.isArray(p.reset)) return null;
    if (p.layer === undefined) p.layer = "window";
    return p; } catch { return null; } }
  function storePending(kind, p) { try { if (p) sessionStorage.setItem(storageKey(kind), JSON.stringify(p)); else sessionStorage.removeItem(storageKey(kind)); } catch { } }
  const newDraft = task => ({ layer: task.configuration_layer || "role", token: task.edit_token,
    base: Object.fromEntries(Object.entries(task.fields).map(([name, field]) => [name, {...field}])),
    values: Object.fromEntries(fields.map(name => [name, task.fields[name].value])),
    /* ``cleared`` marks a stored value recovery stopped using: still in the
       layer, but not what dispatch runs, so it is not "following the parent". */
    inherited: Object.fromEntries(fields.map(name => [name, !task.fields[name].explicit
      && !task.fields[name].cleared && !task.fields[name].replaced])),
    /* Fields the user picked explicitly even though the value equals the
       projection (a cleared fallback reset to "no fallback"): patchFor must
       send them, otherwise the stored row survives untouched. */
    chosen: {}, touched: false, stale: false, conflicts: [], pending: readPending(task.kind) });
  /* The replacement fields are optional in the payload: newer hosts expose them,
     older ones only ship the routing fields. Missing ones degrade to inherited. */
  const plainField = value => ({ value, inherited_value: value, source: "default", inherited_source: "default", explicit: false });
  function normalize(data) { const tasks = Array.isArray(data?.tasks) ? data.tasks : [];
    for (const task of tasks) { if (!task || typeof task !== "object") continue;
      task.configuration_layer = task.configuration_layer || data.configuration_layer || "role";
      task.fields = task.fields && typeof task.fields === "object" ? task.fields : {};
      if (task.fields.replacement_rules === undefined) task.fields.replacement_rules = plainField("[]");
      if (task.fields.fallback_on_refusal === undefined) task.fields.fallback_on_refusal = plainField(false);
      if (task.fields.refusal_terms === undefined) task.fields.refusal_terms = plainField("");
      if (task.fields.timeout_seconds === undefined) task.fields.timeout_seconds = plainField(60);
      if (task.fields.replacement_scope === undefined) task.fields.replacement_scope = plainField("all"); }
    return data; }
  function patchFor(task, draft) { const changes = {}, reset = [];
    for (const name of taskFields(task)) { const field = task.fields[name];
      /* A cleared field still has a stored row even though the projection marks
         it non-explicit: following the parent must reset it, and leaving it
         alone must not rewrite the row with the routed placeholder. */
      const stored = !!field.explicit || !!field.cleared || !!field.replaced;
      if (draft.inherited[name]) { if (stored) reset.push(name); }
      else if (!stored || draft.values[name] !== field.value || draft.chosen?.[name]) changes[name] = draft.values[name]; }
    /* A cleared row is only rewritten when this draft moves the primary: an
       untouched card must not report itself dirty and rewrite the row on the
       next navigation. */
    const primaryTouched = Object.hasOwn(changes, "provider") || reset.includes("provider");
    if (primaryTouched) for (const name of taskFields(task)) { const field = task.fields[name];
      if (!(field.cleared || field.replaced) || draft.inherited[name] || draft.chosen?.[name]) continue;
      if (draft.values[name] !== field.value) continue;
      /* An emptied row stays off; a substituted row is written back as the
         value the card shows, so changing the primary does not silently
         disable a fallback the operator can see. */
      changes[name] = field.replaced && field.value ? field.value : ""; }
    // A fallback identical to the primary provider is not a fallback.  Keeping
    // it explicit makes every later edit fail the page's duplicate check and
    // the host's model_fallback_duplicate guard; normalize it to "no fallback".
    const primary = draft.inherited.provider ? task.fields.provider.inherited_value : draft.values.provider;
    const fallback = draft.inherited.fallback ? task.fields.fallback.inherited_value : draft.values.fallback;
    if (!draft.inherited.fallback && fallbackList(fallback).includes(primary))
      changes.fallback = routeBackups(fallback, primary).join("\n");
    return { changes, reset }; }
  const dirty = (task, draft) => { const p = patchFor(task, draft); return Object.keys(p.changes).length > 0 || p.reset.length > 0; };
  const sameField = (a, b) => JSON.stringify([a?.value, !!a?.explicit, a?.inherited_value, a?.source, a?.inherited_source])
    === JSON.stringify([b?.value, !!b?.explicit, b?.inherited_value, b?.source, b?.inherited_source]);
  function reconcileDraft(task, draft) {
    // Unknown saves keep their exact operation and baseline until reconciled.
    if (draft.pending) { draft.stale ||= draft.token !== task.edit_token; return draft; }
    const base = draft.base || task.fields, patch = patchFor({...task, fields: base}, draft);
    const edited = [...Object.keys(patch.changes), ...patch.reset], next = newDraft(task);
    for (const name of edited) {
      next.values[name] = draft.values[name]; next.inherited[name] = draft.inherited[name];
      /* Keep an explicit choice (clearing a recovered-away fallback): without it
         the rebuilt draft matches the projection and the save would drop it. */
      if (draft.chosen?.[name]) next.chosen[name] = true;
      const alreadyCurrent = draft.inherited[name] ? !task.fields[name].explicit
        : task.fields[name].explicit && draft.values[name] === task.fields[name].value;
      if ((!sameField(base[name], task.fields[name]) || draft.conflicts?.includes(name)) && !alreadyCurrent) next.conflicts.push(name);
    }
    next.touched = edited.length > 0;
    if (next.conflicts.length || next.layer !== draft.layer) {
      next.token = draft.token; next.stale = true;
    }
    return next;
  }
  /* The Dashboard bridge normally returns the inner ``data`` object.  Some
     older bridges and tests still return the complete response envelope.  A
     voice probe's inner result also has ``status: "ok"``; only treat a value
     as an envelope when its shape is actually envelope-shaped, otherwise the
     successful audio result would be reduced to ``undefined``. */
  const ENVELOPE_KEYS = new Set(["status", "message", "reason", "data", "error", "code"]);
  const hasOwn = (value, name) => !!value && typeof value === "object"
    && Object.prototype.hasOwnProperty.call(value, name);
  const isEnvelope = value => !!value && typeof value === "object" && !Array.isArray(value)
    && ["ok", "error"].includes(value.status) && hasOwn(value, "data")
    && Object.keys(value).every(name => ENVELOPE_KEYS.has(name));
  const responseContent = response => {
    if (isEnvelope(response)) return {wrapped: response, value: response.data};
    if (isEnvelope(response?.data)) return {wrapped: response.data, value: response.data.data};
    /* A few bridge shims preserve one anonymous `data` layer without the
       envelope fields.  Unwrap it only when it is the whole response. */
    if (response && typeof response === "object" && !Array.isArray(response)
        && !hasOwn(response, "status") && hasOwn(response, "data")
        && response.data && typeof response.data === "object" && !Array.isArray(response.data)) {
      return {wrapped: null, value: response.data};
    }
    return {wrapped: null, value: response};
  };
  const productMutationEpoch = () => Number(window.CompanionProduct?.getMutationEpoch?.() || 0);
  function modelsEmitConfigChanged(detail = {}) {
    const payload = { source: "models", ...detail };
    if (typeof window.CompanionProduct?.emitConfigChanged === "function") {
      window.CompanionProduct.emitConfigChanged(payload);
    } else {
      window.CompanionProduct?.invalidateGetCache?.();
      window.CompanionWorkbench?.invalidateCache?.(payload.group || "");
      try {
        if (typeof window.dispatchEvent === "function") {
          const mk = name => (typeof window.CustomEvent === "function"
            ? new window.CustomEvent(name, { detail: payload })
            : Object.assign(new Event(name), { detail: payload }));
          window.dispatchEvent(mk("companion:config-changed"));
          if (payload.voice || payload.domain === "voice") window.dispatchEvent(mk("companion:voice-config-changed"));
        }
      } catch {}
    }
  }
  const READ_ONLY_POST_SUFFIX = /\/(?:test|probe|decide|dry-run|validate|detect|import-workflow|detail)$/;
  async function api(method, endpoint, body, timeout = 30000) { let timer;
    try { const bridge = window.CompanionProduct.bridgeNow() || await window.CompanionProduct.bridgeFor();
      /* 页面桥自带一个较短的默认超时（18 秒），长任务必须把调用方的超时透传给它；
         本地竞速比桥晚 5 秒，让桥先决定结果，避免两边同时超时后互相覆盖。 */
      const options = {timeoutMs: timeout};
      const response = await Promise.race([method === "GET" ? bridge.apiGet(endpoint, body, options) : bridge.apiPost(endpoint, body, options), new Promise((_, reject) => { timer = setTimeout(() => reject(failure("bridge_timeout")), timeout + 5000); })]);
      const {wrapped, value} = responseContent(response);
      if (wrapped?.status === "error") {
        const code = codeOf(wrapped) || "invalid_response";
        throw failure(code, true, {reason: wrapped.reason || "", error: wrapped.reason || ""});
      }
      if (!value || typeof value !== "object" || Array.isArray(value)) throw failure("invalid_response");
      if (String(method || "GET").toUpperCase() !== "GET" && !READ_ONLY_POST_SUFFIX.test(String(endpoint || ""))) {
        window.CompanionProduct?.invalidateGetCache?.();
        window.CompanionWorkbench?.invalidateCache?.();
      }
      return value;
    } finally { clearTimeout(timer); } }
  const isBridgeTimeout = err => (err?.code || err?.message) === "bridge_timeout";
  async function configureTask(payload) {
    // The host makes configure idempotent by operation_key. A bridge timeout
    // is therefore an unknown result, not a failed write: re-send that exact
    // operation once before asking the user to reconcile it manually.
    try { return await api("POST", taskPath + "/configure", payload, TASK_CONFIG_TIMEOUT_MS); }
    catch (err) {
      if (!isBridgeTimeout(err)) throw err;
      return api("POST", taskPath + "/configure", payload, TASK_CONFIG_RETRY_TIMEOUT_MS);
    }
  }
  function validateStatus(data) { if (!Array.isArray(data.tasks) || !Array.isArray(data.providers) || data.tasks.some(task =>
    typeof task.kind !== "string" || typeof task.edit_token !== "string" || task.edit_token.length !== 64
    || !task.fields || routing.some(name => !task.fields[name]) || routing.some(name => !Object.hasOwn(task.fields[name], "value")))) throw failure("invalid_response"); return data; }
  const globalTextProviders = s => (s?.status?.providers || []).filter(p => (p.capabilities || []).includes("text"));
  const REASONING_POLICY_OPTIONS = [
    {
      value: "inherit",
      label: "跟随模型提供商设置",
      badge: "推荐 · 默认",
      badgeTone: "g",
      desc: "后台任务完全沿用 AstrBot 模型提供商页面配置，绝不擅自降低或修改思考强度，也不重排用户指定的思考模型优先级。",
    },
    {
      value: "smart",
      label: "智能省流",
      badge: "尊重显式配置",
      badgeTone: "",
      desc: "仅当后台任务自动复用主对话模型、且提供商页未显式手配思考键时才轻度降低思考强度；单独指定后台模型或手配思考参数的 100% 尊重绝不覆盖。",
    },
    {
      value: "low",
      label: "低思考省流",
      badge: "覆盖提供商页",
      badgeTone: "a",
      desc: "后台结构化任务统一低思考（Gemini LOW / OpenAI low），显著降低后台延迟与 Token 消耗。",
    },
    {
      value: "off",
      label: "尽量关闭思考",
      badge: "覆盖提供商页",
      badgeTone: "a",
      desc: "后台结构化任务尽量关闭或降至最低思考以节省 Token 与延迟（日记、梦境、写作等创作型任务仍沿用原配置）。",
    },
  ];
  const REASONING_POLICY_SET = new Set(REASONING_POLICY_OPTIONS.map(o => o.value));
  const normalizeReasoningPolicy = value => {
    const raw = String(value ?? "").trim().toLowerCase();
    if (raw === "minimal") return "low";
    return REASONING_POLICY_SET.has(raw) ? raw : "inherit";
  };
  const reasoningPolicyOption = value => REASONING_POLICY_OPTIONS.find(o => o.value === normalizeReasoningPolicy(value)) || REASONING_POLICY_OPTIONS[0];
  const STREAMING_POLICY_OPTIONS = [
    {
      value: "inherit",
      label: "跟随主配置（推荐）",
      badge: "默认",
      badgeTone: "g",
      desc: "跟随当前 Provider 与主配置流式传输策略，保持原生流式与前缀缓存命中。",
    },
    {
      value: "on",
      label: "开启后台流式",
      badge: "防长连接超时",
      badgeTone: "a",
      desc: "对必须走 SSE 流式或长生成容易被代理 524 断开的兼容中转站，统一强制后台任务走流式接收。",
    },
    {
      value: "off",
      label: "关闭后台流式（非流式）",
      badge: "按需可选",
      badgeTone: "",
      desc: "将非交互后台结构化 JSON 任务显式切为非流式请求，仅在个别不支持 SSE 的中转站按需选用。",
    },
  ];
  const STREAMING_POLICY_SET = new Set(STREAMING_POLICY_OPTIONS.map(o => o.value));
  const normalizeStreamingPolicy = value => {
    const raw = String(value ?? "").trim().toLowerCase();
    return STREAMING_POLICY_SET.has(raw) ? raw : "inherit";
  };
  const streamingPolicyOption = value => STREAMING_POLICY_OPTIONS.find(o => o.value === normalizeStreamingPolicy(value)) || STREAMING_POLICY_OPTIONS[0];
  const GROUP_REPEAT_CONFIG_GROUP = "group_participation";
  const GROUP_REPEAT_THINKING_OPTIONS = [
    { value: "follow", label: "跟随模型默认" },
    { value: "off", label: "关闭" },
    { value: "minimal", label: "极低" },
    { value: "low", label: "低" },
    { value: "medium", label: "中" },
    { value: "high", label: "高" },
  ];
  const GROUP_REPEAT_THINKING_SET = new Set(GROUP_REPEAT_THINKING_OPTIONS.map(o => o.value));
  const GROUP_REPEAT_MODE_LABELS = {
    pool: "多句轮换",
    llm: "人设即兴",
    hybrid: "混合模式",
  };
  const normalizeGroupRepeatThinking = value => {
    const raw = String(value ?? "").trim().toLowerCase();
    return GROUP_REPEAT_THINKING_SET.has(raw) ? raw : "follow";
  };
  function createGroupRepeatState() {
    return {
      data: null,
      draft: null,
      loaded: false,
      loading: false,
      busy: false,
      bad: false,
      notice: "",
      _epoch: undefined,
    };
  }
  function repeatConfigPath() {
    if (explicitEndpointMode) return "";
    const role = window.CompanionProduct?.role?.();
    if (!role || typeof role !== "object") return "";
    const replyDerived = typeof role.reply_api === "string" && role.reply_api.startsWith(PREFIX) && role.reply_api.endsWith("/reply")
      ? role.reply_api.slice(0, -"/reply".length) + "/config"
      : "";
    for (const raw of [role.config_api, role.role_config_api, replyDerived]) {
      if (typeof raw === "string" && raw.startsWith(PREFIX) && !/[?#%\\:]/.test(raw)
          && !raw.split("/").slice(1).some(part => !part || part === "." || part === "..")) {
        return raw.slice(PREFIX.length);
      }
    }
    return "";
  }
  function groupRepeatDraftFrom(settings) {
    return {
      group_repeat_interrupt_provider_id: String(settings?.group_repeat_interrupt_provider_id ?? "").trim(),
      group_repeat_interrupt_thinking_effort: normalizeGroupRepeatThinking(settings?.group_repeat_interrupt_thinking_effort),
    };
  }
  function groupRepeatDirty(gr) {
    if (!gr?.data?.settings || !gr?.draft) return false;
    const base = groupRepeatDraftFrom(gr.data.settings);
    return gr.draft.group_repeat_interrupt_provider_id !== base.group_repeat_interrupt_provider_id
      || gr.draft.group_repeat_interrupt_thinking_effort !== base.group_repeat_interrupt_thinking_effort;
  }
  function groupRepeatChanges(gr) {
    const changes = {};
    if (!gr?.data?.settings || !gr?.draft) return changes;
    const base = groupRepeatDraftFrom(gr.data.settings);
    if (gr.draft.group_repeat_interrupt_provider_id !== base.group_repeat_interrupt_provider_id) {
      changes.group_repeat_interrupt_provider_id = gr.draft.group_repeat_interrupt_provider_id;
    }
    if (gr.draft.group_repeat_interrupt_thinking_effort !== base.group_repeat_interrupt_thinking_effort) {
      changes.group_repeat_interrupt_thinking_effort = gr.draft.group_repeat_interrupt_thinking_effort;
    }
    return changes;
  }
  function applyGroupRepeatSection(s, sec, ep, { force = false } = {}) {
    if (!s || !sec || typeof sec !== "object" || !sec.settings) return;
    s.groupRepeat ||= createGroupRepeatState();
    const gr = s.groupRepeat;
    const keepDraft = !force && groupRepeatDirty(gr);
    gr.data = {
      settings: { ...sec.settings },
      edit_token: typeof sec.edit_token === "string" ? sec.edit_token : (gr.data?.edit_token || ""),
      chat_providers: Array.isArray(sec.chat_providers) ? sec.chat_providers : (gr.data?.chat_providers || []),
      endpoint: ep || gr.data?.endpoint || "",
    };
    if (!keepDraft) gr.draft = groupRepeatDraftFrom(gr.data.settings);
    gr.loaded = true;
    gr._epoch = productMutationEpoch();
    gr.bad = false;
  }
  async function groupRepeatRefresh(s, { silent = false, force = false } = {}) {
    if (!s) return;
    const ep = repeatConfigPath();
    if (!ep) return;
    s.groupRepeat ||= createGroupRepeatState();
    const gr = s.groupRepeat;
    if (gr.loading || gr.busy) return;
    const ticket = version;
    gr.loading = true;
    if (!silent) { gr.bad = false; gr.notice = ""; render(); }
    try {
      const res = await api("GET", ep, { sections: GROUP_REPEAT_CONFIG_GROUP }, TASK_CONFIG_TIMEOUT_MS);
      if (!current(ticket, s)) return;
      const sec = res?.sections?.[GROUP_REPEAT_CONFIG_GROUP] || (res?.settings ? res : null);
      if (!sec?.settings) throw failure("invalid_response");
      applyGroupRepeatSection(s, sec, ep, { force });
      if (!silent) gr.notice = "";
    } catch (err) {
      if (!current(ticket, s)) return;
      gr.loaded = true;
      gr._epoch = productMutationEpoch();
      if (!silent) {
        gr.bad = true;
        gr.notice = fail(err, "无法读取群复读打断模型设置，请稍后重试。");
      }
    } finally {
      gr.loading = false;
      if (current(ticket, s)) {
        render();
        maybeFlushPendingRepeatCardFocus(s);
      }
    }
  }
  async function saveGroupRepeat(s) {
    if (!s) return;
    s.groupRepeat ||= createGroupRepeatState();
    const gr = s.groupRepeat;
    const ep = gr.data?.endpoint || repeatConfigPath();
    if (!ep || gr.busy || gr.loading || !gr.data?.settings || !gr.draft) return;
    const changes = groupRepeatChanges(gr);
    if (!Object.keys(changes).length) return;
    if (!gr.data.edit_token) {
      gr.bad = true;
      gr.notice = "当前缺少配置令牌，请重新读取后再保存。";
      render();
      return;
    }
    const ticket = version;
    gr.busy = true;
    gr.bad = false;
    gr.notice = "正在保存群复读打断模型设置…";
    render();
    try {
      const payload = {
        section: GROUP_REPEAT_CONFIG_GROUP,
        operation_key: crypto.randomUUID(),
        edit_token: gr.data.edit_token,
        changes,
      };
      const res = await api("POST", ep + "/configure", payload, TASK_CONFIG_TIMEOUT_MS);
      if (!current(ticket, s)) return;
      const freshSec = res?.status?.sections?.[GROUP_REPEAT_CONFIG_GROUP]
        || (res?.status?.settings ? res.status : null);
      const nextToken = res?.result?.edit_token || res?.edit_token || freshSec?.edit_token || gr.data.edit_token;
      const mergedSettings = freshSec?.settings
        ? { ...freshSec.settings }
        : { ...gr.data.settings, ...changes };
      gr.data = {
        ...gr.data,
        settings: mergedSettings,
        edit_token: nextToken,
        chat_providers: Array.isArray(freshSec?.chat_providers) ? freshSec.chat_providers : gr.data.chat_providers,
      };
      gr.draft = groupRepeatDraftFrom(mergedSettings);
      gr.loaded = true;
      gr._epoch = productMutationEpoch();
      gr.bad = false;
      gr.notice = "群复读打断模型已保存，下次触发立即生效（已与「群聊参与 → 复读」同步）。";
      modelsEmitConfigChanged({
        domain: "fn",
        group: GROUP_REPEAT_CONFIG_GROUP,
        changedFields: Object.keys(changes),
        settings: { ...mergedSettings },
        editToken: nextToken || "",
      });
      if (!freshSec?.settings) {
        void groupRepeatRefresh(s, { silent: true, force: true });
      }
    } catch (err) {
      if (!current(ticket, s)) return;
      gr.bad = true;
      gr.notice = fail(err, "群复读打断模型保存失败，请核对后重试。");
    } finally {
      gr.busy = false;
      if (current(ticket, s)) render();
    }
  }
  function groupRepeatModelCard(s) {
    if (!s.status || !repeatConfigPath()) return "";
    s.groupRepeat ||= createGroupRepeatState();
    const gr = s.groupRepeat;
    const locked = gr.busy || gr.loading || s.loading || s.denied;
    const dirty = groupRepeatDirty(gr);
    const settings = gr.data?.settings || null;
    const draft = gr.draft || groupRepeatDraftFrom(settings);
    const followEnabled = settings ? settings.enable_group_repeat_follow !== false : true;
    const mode = String(settings?.group_repeat_interrupt_mode || "pool");
    const modeLabel = GROUP_REPEAT_MODE_LABELS[mode] || mode;
    const statusBadge = dirty
      ? '<span class="model-tag a">有未保存改动</span>'
      : !settings
        ? (gr.loading ? '<span class="model-tag n">正在读取…</span>' : '<span class="model-tag n">暂未读取</span>')
        : !followEnabled
          ? '<span class="model-tag n">复读参与未开启</span>'
          : (mode === "hybrid" || mode === "llm")
            ? `<span class="model-tag g">${esc(modeLabel)} · 已启用</span>`
            : `<span class="model-tag n">${esc(modeLabel)}（未调用模型）</span>`;
    const rawCatalog = Array.isArray(gr.data?.chat_providers) && gr.data.chat_providers.length
      ? gr.data.chat_providers
      : (s.status?.providers || [])
          .filter(p => (p.capabilities || []).includes("text"))
          .map(p => ({ id: p.id, label: providerLabel(p) }));
    const seen = new Set();
    const catalog = [];
    for (const item of rawCatalog) {
      if (!item || typeof item.id !== "string" || !item.id || seen.has(item.id)) continue;
      seen.add(item.id);
      catalog.push({ id: item.id, label: item.label || item.id });
    }
    const selProvider = draft.group_repeat_interrupt_provider_id;
    const providerOpts = [
      `<option value="" ${!selProvider ? "selected" : ""}>跟随默认（快聊/主聊）</option>`,
      ...catalog.map(p => `<option value="${esc(p.id)}" ${selProvider === p.id ? "selected" : ""}>${esc(p.label)}</option>`),
      ...(selProvider && !seen.has(selProvider)
        ? [`<option value="${esc(selProvider)}" selected>${esc(selProvider)} · 当前未加载</option>`] : []),
    ].join("");
    const selThinking = normalizeGroupRepeatThinking(draft.group_repeat_interrupt_thinking_effort);
    const thinkingOpts = GROUP_REPEAT_THINKING_OPTIONS.map(opt =>
      `<option value="${esc(opt.value)}" ${selThinking === opt.value ? "selected" : ""}>${esc(opt.label)}</option>`
    ).join("");
    const modeHint = !settings
      ? ""
      : !followEnabled
        ? '<div class="model-alert" role="note">当前「开启复读参与」处于关闭状态；此处保存的模型与思考强度会预先保留，前往「群聊参与 → 复读」开启复读并切换为「人设即兴」或「混合模式」后生效。</div>'
        : mode === "pool"
          ? '<div class="model-alert" role="note">当前打断方式为「多句轮换」（零模型消耗）；此处保存的模型与思考强度会预先保留，在「群聊参与 → 复读」或「✨ 灵动升级」切为「人设即兴」或「混合模式」后立即生效。</div>'
          : "";
    return `<section class="model-global-card model-repeat-card" data-repeat-model-card aria-label="群复读打断模型设置">
      <div class="model-global-head">
        <div class="model-grow">
          <div class="model-eb">群聊互动 · 复读打断专用模型<span class="st">${statusBadge}</span></div>
          <h3>群复读打断模型</h3>
          <p class="model-global-desc">自由指定群聊复读「人设即兴 / 混合模式」打断时使用的聊天模型与思考强度；与「群聊参与 → 复读」共用同一份配置并双向实时同步。</p>
        </div>
        <div class="model-global-actions">
          <button type="button" class="button small" data-repeat-jump-group data-go="manage" data-manage="decision" data-decision-view="group" data-page-anchor="groupParticipationConfigWorkspace">群聊参与 → 复读 ↗</button>
          ${settings ? `<button type="button" class="button small" data-repeat-model-reset ${locked || !dirty ? "disabled" : ""}>重置</button>
          <button type="button" class="button small primary" data-repeat-model-save ${locked || !dirty ? "disabled" : ""}>${gr.busy ? "保存中…" : "保存打断模型"}</button>`
          : `<button type="button" class="button small" data-repeat-model-retry ${locked ? "disabled" : ""}>${gr.loading ? "读取中…" : "重新读取"}</button>`}
        </div>
      </div>
      ${settings ? `<div class="model-global-grid">
        <label class="model-fd"><span class="model-cap">打断专用模型 <em>留空默认依次跟随：群聊快聊模型 → 戳一戳模型 → 主对话模型</em></span>
          <span class="model-msel"><i style="background:${pillColor(selProvider)}"></i><select data-repeat-model-field="group_repeat_interrupt_provider_id" data-search-key="models.group_repeat_interrupt_provider_id" aria-label="群复读打断专用模型" ${locked ? "disabled" : ""}>${providerOpts}</select></span></label>
        <label class="model-fd"><span class="model-cap">打断思考强度 <em>「跟随模型默认」不改写模型原有思考设置；其余档位按需显式指定</em></span>
          <select data-repeat-model-field="group_repeat_interrupt_thinking_effort" data-search-key="models.group_repeat_interrupt_thinking_effort" aria-label="群复读打断思考强度" ${locked ? "disabled" : ""}>${thinkingOpts}</select></label>
      </div>` : `<div class="model-note">${gr.loading ? "正在读取群聊参与复读配置…" : "尚未读取到群聊参与复读配置，可点击右上角「重新读取」或前往「群聊参与 → 复读」查看。"}</div>`}
      ${modeHint}
      ${gr.notice ? `<div class="model-notice ${gr.bad ? "error" : ""}" role="status">${esc(gr.notice)}</div>` : ""}
    </section>`;
  }
  /* 温度输入框是字符串，后端收到的是 null 或数字：统一成同一个比较基准，
     否则"留空"与 null、"-1"与 null 会被判成一直有未保存改动。 */
  const temperatureDraft = value => {
    const text = String(value ?? "").trim();
    if (text === "" || text === "-1") return null;
    const parsed = Number(text);
    return Number.isFinite(parsed) && parsed >= 0 && parsed <= 2 ? parsed : null;
  };
  function globalDefaultsInfo(s) {
    const raw = s.status?.global_defaults;
    if (raw && typeof raw === "object") {
      return {
        provider_id: String(raw.provider_id || ""),
        fallback_provider_id: fallbackText(raw.fallback_provider_ids ?? raw.fallback_provider_id),
        effective_provider_id: String(raw.effective_provider_id || raw.provider_id || ""),
        effective_fallback_provider_id: fallbackText(raw.effective_fallback_provider_ids
          ?? (raw.effective_fallback_provider_id || raw.fallback_provider_id)),
        /* null 表示留空：不写 temperature，沿用 Provider 默认（后端 -1 与 null 同义）。 */
        conversation_temperature: temperatureDraft(raw.conversation_temperature),
        background_temperature_locked: raw.background_temperature_locked === true,
        background_reasoning_policy: normalizeReasoningPolicy(raw.background_reasoning_policy),
        background_thinking_max_output_tokens: normalizeThinkingOutputCap(raw.background_thinking_max_output_tokens),
        background_streaming_policy: normalizeStreamingPolicy(raw.background_streaming_policy),
        editable: raw.editable === true,
      };
    }
    const sample = snapshot(s).find(t => !coreReply(t) && t.fields.provider?.inherited_source === "installation");
    const inferred = sample?.fields?.provider?.inherited_value || "";
    const inferredFb = sample?.fields?.fallback?.inherited_source === "installation" ? (sample.fields.fallback.inherited_value || "") : "";
    return {
      provider_id: inferred,
      fallback_provider_id: inferredFb,
      effective_provider_id: inferred,
      effective_fallback_provider_id: inferredFb === inferred ? "" : inferredFb,
      conversation_temperature: null,
      background_temperature_locked: false,
      background_reasoning_policy: "inherit",
      background_thinking_max_output_tokens: null,
      background_streaming_policy: "inherit",
      editable: false,
    };
  }
  function globalDefaultsDirty(s) {
    const g = globalDefaultsInfo(s);
    if (!g.editable || !s.globalDraft) return false;
    return s.globalDraft.provider_id !== g.provider_id || s.globalDraft.fallback_provider_id !== g.fallback_provider_id;
  }
  /* 温度卡有自己的未保存状态：只改温度时不该让"全局默认"那张卡也亮起来。 */
  function temperatureDirty(s) {
    const g = globalDefaultsInfo(s);
    if (!g.editable || !s.globalDraft) return false;
    return temperatureDraft(s.globalDraft.conversation_temperature) !== g.conversation_temperature
      || Boolean(s.globalDraft.background_temperature_locked) !== g.background_temperature_locked;
  }
  const THINKING_OUTPUT_CAP_MIN = 256;
  const THINKING_OUTPUT_CAP_MAX = 1048576;
  function parseThinkingOutputCap(value) {
    if (value === null || value === undefined) return { valid: true, value: null, error: "" };
    if (typeof value === "boolean") {
      return { valid: false, value: null, error: "请留空、填 0（自动），或填写 256–1048576 之间的正整数。" };
    }
    const text = String(value).trim();
    if (text === "" || text === "0") return { valid: true, value: null, error: "" };
    if (!/^\d+$/.test(text)) {
      return { valid: false, value: null, error: "请留空、填 0（自动），或填写 256–1048576 之间的正整数。" };
    }
    const parsed = Number(text);
    if (!Number.isSafeInteger(parsed) || parsed < THINKING_OUTPUT_CAP_MIN || parsed > THINKING_OUTPUT_CAP_MAX) {
      return {
        valid: false,
        value: null,
        error: `自定义封顶需在 ${THINKING_OUTPUT_CAP_MIN}–${THINKING_OUTPUT_CAP_MAX} 之间，或留空/填 0 自动沿用提供商上限。`,
      };
    }
    return { valid: true, value: parsed, error: "" };
  }
  function normalizeThinkingOutputCap(value) {
    const res = parseThinkingOutputCap(value);
    return res.valid ? res.value : null;
  }
  function thinkingOutputCapState(s) {
    const g = globalDefaultsInfo(s);
    const raw = s.globalDraft
      ? s.globalDraft.background_thinking_max_output_tokens
      : (g.background_thinking_max_output_tokens === null ? "" : String(g.background_thinking_max_output_tokens));
    return parseThinkingOutputCap(raw);
  }
  function thinkingOutputCapDirty(s) {
    const g = globalDefaultsInfo(s);
    if (!g.editable || !s.globalDraft) return false;
    const parsed = thinkingOutputCapState(s);
    if (!parsed.valid) return true;
    return parsed.value !== g.background_thinking_max_output_tokens;
  }
  function reasoningPolicyOnlyDirty(s) {
    const g = globalDefaultsInfo(s);
    if (!g.editable || !s.globalDraft) return false;
    return normalizeReasoningPolicy(s.globalDraft.background_reasoning_policy) !== g.background_reasoning_policy;
  }
  /* 后台思考强度卡也有独立未保存状态，避免与全局默认或温度互相干扰。 */
  function reasoningPolicyDirty(s) {
    return reasoningPolicyOnlyDirty(s) || thinkingOutputCapDirty(s);
  }
  /* 后台流式策略卡也有独立未保存状态，避免与其他卡片互相干扰。 */
  function streamingPolicyDirty(s) {
    const g = globalDefaultsInfo(s);
    if (!g.editable || !s.globalDraft) return false;
    return normalizeStreamingPolicy(s.globalDraft.background_streaming_policy) !== g.background_streaming_policy;
  }
  function makeGlobalDraft(g) {
    return {
      provider_id: g.provider_id,
      fallback_provider_id: g.fallback_provider_id,
      conversation_temperature: g.conversation_temperature === null ? "" : String(g.conversation_temperature),
      background_temperature_locked: g.background_temperature_locked,
      background_reasoning_policy: g.background_reasoning_policy,
      background_thinking_max_output_tokens: g.background_thinking_max_output_tokens === null
        ? ""
        : String(g.background_thinking_max_output_tokens),
      background_streaming_policy: g.background_streaming_policy,
    };
  }
  function syncGlobalDraft(s, force = false) {
    const g = globalDefaultsInfo(s);
    if (force || !s.globalDraft || (!globalDefaultsDirty(s) && !temperatureDirty(s) && !reasoningPolicyDirty(s) && !streamingPolicyDirty(s))) {
      s.globalDraft = makeGlobalDraft(g);
    }
  }
  function setStatus(s, data) { s.status = validateStatus(normalize(data));
    s._fnEpoch = productMutationEpoch();
    s._fnStale = false;
    for (const task of data.tasks) { const draft = s.drafts.get(task.kind);
      if (!draft) { s.drafts.set(task.kind, newDraft(task)); continue; }
      s.drafts.set(task.kind, reconcileDraft(task, draft)); }
    syncGlobalDraft(s);
    if (data?.stale_report && typeof data.stale_report === "object") s.staleReport = data.stale_report;
    const kinds = new Set(data.tasks.map(task => task.kind)); s.selection = s.selection.filter(kind => kinds.has(kind));
    if (s.expanded && !kinds.has(s.expanded)) s.expanded = null; }
  const projected = (task, patch, name) => Object.hasOwn(patch.changes, name) ? patch.changes[name]
    : (patch.reset.includes(name) ? task.fields[name].inherited_value : task.fields[name].value);
  function validatePatch(task, draft, p) { if (!Object.keys(p.changes).length && !p.reset.length) return false;
    if (Object.hasOwn(p.changes, "prompt") && (typeof p.changes.prompt !== "string" || p.changes.prompt.length > 8000)) return false;
    if (Object.hasOwn(p.changes, "max_output_tokens") && (!Number.isInteger(p.changes.max_output_tokens) || p.changes.max_output_tokens < 1 || p.changes.max_output_tokens > MAX_MODEL_OUTPUT_TOKENS)) return false;
    if (Object.hasOwn(p.changes, "timeout_seconds") && (!Number.isInteger(p.changes.timeout_seconds) || p.changes.timeout_seconds < 1 || p.changes.timeout_seconds > 600)) return false;
    if (Object.hasOwn(p.changes, "replacement_scope") && !["plugin", "conversation", "all"].includes(p.changes.replacement_scope)) return false;
    if (Object.hasOwn(p.changes, "fallback_on_refusal") && typeof p.changes.fallback_on_refusal !== "boolean") return false;
    if (Object.hasOwn(p.changes, "replacement_rules") && (typeof p.changes.replacement_rules !== "string" || p.changes.replacement_rules.length > 24000)) return false;
    if (Object.hasOwn(p.changes, "refusal_terms") && (typeof p.changes.refusal_terms !== "string" || p.changes.refusal_terms.length > 4096)) return false;
    if (coreReply(task)) return Object.keys(p.changes).concat(p.reset).every(name => name === "prompt" || name === "replacement_rules");
    const primary = projected(task, p, "provider"), fallback = projected(task, p, "fallback"), limit = projected(task, p, "max_output_tokens");
    const backups = fallbackList(fallback);
    const picked = [primary, ...routeBackups(backups, primary)];
    const providers = picked.map(id => state.status.providers.find(provider => provider.id === id));
    const fallbackExplicit = Object.hasOwn(p.changes, "fallback")
      || (!p.reset.includes("fallback")
        && (task.fields.fallback.explicit || task.fields.fallback.replaced));
    /* A registry default is clamped by routing at send time, so a task may keep
       following it even when the selected provider is smaller: the save only
       carries the provider, and the sent envelope fits. */
    const limitDefault = !Object.hasOwn(p.changes, "max_output_tokens")
      && (p.reset.includes("max_output_tokens") || !task.fields.max_output_tokens.explicit)
      && limitIsDefault(task);
    return (!fallbackExplicit || !backups.includes(primary))
      && providers.every(provider => providerSupportsTask(task, provider))
      && (limitDefault || limit <= limitFor(state, task, draft)); }
  /* ---------- functional markup (design alignment: MODEL_CONFIG_UI_UX_DESIGN_20260926) ---------- */
  /* Stable per-provider hue for the colored routing pills and map dots. */
  const hue = id => { let h = 0; for (const ch of String(id || "")) h = (h * 31 + ch.charCodeAt(0)) % 360; return h; };
  const pillColor = id => id ? `hsl(${hue(id)} 52% 46%)` : "var(--m-line2)";
  const icon = (paths, extra = "") => `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${paths}</svg>${extra}`;
  const ICONS = {
    fn: '<path d="M4 6h16M4 12h10M4 18h7"/><circle cx="18" cy="17" r="3"/>',
    voice: '<path d="M12 3a3 3 0 0 1 3 3v6a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3Z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    image: '<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="10" r="1.6"/><path d="m4 18 5-5 3 3 3-3 5 5"/>',
    search: '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/>',
    map: '<circle cx="12" cy="12" r="2.2"/><path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 7a5 5 0 1 0 5 5"/>',
    cfg: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    pol: '<path d="M4 7h4l3 10h4M14 7h6M17 4l3 3-3 3M8 17H4M5 14l-3 3 3 3"/>',
    reply: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2Z"/>',
    memory: '<circle cx="12" cy="12" r="9"/><path d="M12 8v4l2.5 2.5"/>',
    life: '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M8 2v4M16 2v4M3 10h18"/>',
    write: '<path d="M4 20l4-1 10-10-3-3L5 16l-1 4Z"/>',
    lane: '<path d="M4 6h16M4 12h16M4 18h16"/>',
    decision: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4"/><circle cx="12" cy="12" r="5"/><path d="m8.5 8.5 7 7M15.5 8.5l-7 7"/>',
    pricing: '<circle cx="12" cy="12" r="9"/><path d="M9 8.5 12 12l3-3.5M8.5 12.5h7M8.5 15.5h7M12 12v6"/>',
    quota: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3 10h18"/><path d="M15 14.5h3.5"/>' };
  const groupIcon = name => ({ "对话": ICONS.reply, "主动与整理": ICONS.memory, "生活与成长": ICONS.life, "私人书写": ICONS.write }[name] || ICONS.lane);
  const CAP_SHORT = { text: "文", image: "图", audio: "音", video: "视", tools: "具", embedding: "向", vision: "视", video_relay: "转视" };
  function topbar(s) {
    const layerTrail = s.layer === "window"
      ? `全局 → 角色 → ${windowLabel(s)}`
      : "全局 → 角色通用默认";
    return `<div class="model-topbar"><span class="model-topbar-t">任务模型</span>${window.CompanionWorkbench.scopeHintMarkup(Object.entries(window.CompanionWorkbench.scopeObjectForEndpoint(PREFIX + taskPath)).filter(([name,value]) => value && (name !== "target" || windowAvailable)).map(([,value]) => value).join(" · ") || "当前配置", "查看任务模型配置对象")}
      <span class="model-pill ${s.status?.host_state === "running" ? "ok" : "warn"}">${esc(s.status?.host_state === "running" ? "运行中" : s.status?.host_state || "未连接")}</span>
      <span class="model-grow"></span>
      <span class="model-layer-pill is-${esc(s.layer)}" data-model-active-layer="${esc(s.layer)}" title="由页面顶部「配置范围」栏统一驱动；全局默认 → 角色通用默认 → 具体会话专属覆盖">${esc(layerTrail)}</span>${modelScopeHint(s)}
      <button type="button" class="button small" data-stale-scan ${s.loading || s.busy || s.staleBusy ? "disabled" : ""} title="全站扫描已删除或未加载的模型引用">${s.staleBusy ? "体检中…" : "全站模型体检"}</button>
      <button type="button" class="button small" data-model-action="refresh" ${s.loading || s.busy || s.staleBusy ? "disabled" : ""}>刷新配置</button></div>`; }

  /* ---------- stale model detection & 1-click replace (A -> B, SSOT) ---------- */
  const loadedProviderIds = s => new Set((s.status?.providers || []).map(p => p.id));
  const staleApiBase = () => path || "model";
  const STALE_BANNER_PREF_KEY = "companion-model-stale-banner.v1";
  const isRouteMissingErr = err => err?.code === "not_found" || err?.code === "route_not_found" || err?.code === "plugin_route_missing"
    || err?.status === 404 || /404|not found|未找到该路由/i.test(String(err?.message || ""));
  const STALE_ACTION_LABELS = {
    replaced: "已替换",
    deleted_to_inherit: "已恢复跟随上级",
    disabled_rule: "已停用规则",
    runtime_rebound: "已立即生效",
    removed_duplicate: "已去重清理",
  };
  const STALE_DOMAIN_LABELS = {
    tts: "语音合成 TTS",
    stt: "语音识别 STT",
    embedding: "向量模型",
    rerank: "重排模型",
    decision: "Laya 决策",
  };
  function readStaleBannerPref() {
    try {
      if (typeof localStorage === "undefined") return null;
      const raw = localStorage.getItem(STALE_BANNER_PREF_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || (parsed.mode !== "collapsed" && parsed.mode !== "expanded")) return null;
      return {
        mode: parsed.mode,
        seenWritableSig: typeof parsed.seenWritableSig === "string" ? parsed.seenWritableSig : "",
      };
    } catch {
      return null;
    }
  }
  function writeStaleBannerPref(pref) {
    try {
      if (typeof localStorage === "undefined") return;
      localStorage.setItem(STALE_BANNER_PREF_KEY, JSON.stringify(pref));
    } catch { }
  }
  function staleWritableSig(entries) {
    return [...new Set((entries || []).map(e => String(e?.provider_id || "").trim()).filter(Boolean))].sort().join("|");
  }
  function isStaleBannerExpanded(s, entries, hasReadOnlyAlerts) {
    const pref = s.staleBannerPref !== undefined ? s.staleBannerPref : (s.staleBannerPref = readStaleBannerPref());
    if (entries.length > 0) {
      const seen = new Set(String(pref?.seenWritableSig || "").split("|").filter(Boolean));
      if (entries.some(e => !seen.has(String(e?.provider_id || "").trim()))) return true;
      return pref?.mode !== "collapsed";
    }
    if (s.staleBannerManual) return pref?.mode === "expanded";
    if (s.staleReceipt || s.staleBad) return true;
    if (pref?.mode === "expanded") return true;
    if (pref?.mode === "collapsed") return false;
    // Healthy text models with only read-only alerts (or clean scan notice): collapse into a sleek single-row bar by default.
    return false;
  }
  function toggleStaleBanner(s) {
    if (!s) return;
    const report = activeStaleReport(s);
    const entries = collectStaleModelEntries(s);
    const nonTextItems = Array.isArray(report?.non_text_items) ? report.non_text_items : [];
    const metaAdvisories = Array.isArray(report?.metadata_advisories) ? report.metadata_advisories : [];
    const advisories = Array.isArray(report?.astrbot_advisories) ? report.astrbot_advisories : [];
    const hasReadOnlyAlerts = nonTextItems.length > 0 || metaAdvisories.length > 0 || advisories.length > 0;
    const currentlyOpen = isStaleBannerExpanded(s, entries, hasReadOnlyAlerts);
    const nextPref = {
      mode: currentlyOpen ? "collapsed" : "expanded",
      seenWritableSig: staleWritableSig(entries),
    };
    s.staleBannerPref = nextPref;
    s.staleBannerManual = true;
    writeStaleBannerPref(nextPref);
    render();
  }
  function staleNonTextJumpHtml(item) {
    const scope = String(item?.scope || "");
    const descId = String(item?.descriptor_id || "");
    const domain = String(item?.domain || "");
    const nav = String(item?.nav_target || "");
    if (scope === "together_speech" || descId.startsWith("ext.together.") || nav.startsWith("ext:together:")) {
      const field = nav.startsWith("ext:together:")
        ? nav.slice("ext:together:".length)
        : (String(item?.field_id || "").replace(/^together\./, "") || (domain === "stt" ? "speech.stt_provider_id" : "speech.tts_provider_id"));
      return `<button type="button" class="model-stale-locate" data-detail="cap-together" data-stale-ext-focus="together" data-stale-ext-field="${esc(field)}">去「一起房间」调整 ↗</button>`;
    }
    if (scope === "voice_tts" || domain === "tts" || nav === "model_tab:voice") {
      return `<button type="button" class="model-stale-locate" data-model-tab="voice">去「语音模型」调整 ↗</button>`;
    }
    if (scope === "semantic_non_text" || domain === "embedding" || domain === "rerank" || nav === "manage:learning:semantic") {
      return `<button type="button" class="model-stale-locate" data-go="manage" data-manage="learning" data-manage-subtab="semantic">去「语义目录」调整 ↗</button>`;
    }
    if (scope === "decision" || domain === "decision" || nav === "model_tab:laya") {
      return `<button type="button" class="model-stale-locate" data-model-tab="laya">去「Laya 决策」调整 ↗</button>`;
    }
    return "";
  }
  function staleMetaJumpHtml(adv) {
    if (!adv || typeof adv !== "object") return "";
    const scope = String(adv.scope || "");
    const nav = String(adv.nav_target || "");
    if (scope === "pricing" || nav === "model_tab:pricing") {
      return `<button type="button" class="model-stale-locate" data-model-tab="pricing">去「计价与汇率」查看 ↗</button>`;
    }
    if (scope === "quota" || scope === "service_balance" || nav === "model_tab:quota") {
      return `<button type="button" class="model-stale-locate" data-model-tab="quota">去「额度与余额」查看 ↗</button>`;
    }
    return "";
  }
  async function requestStaleApi(method, suffix, body) {
    const base = staleApiBase();
    try {
      return await api(method, base + suffix, body, TASK_CONFIG_TIMEOUT_MS);
    } catch (err) {
      if (base !== "model" && isRouteMissingErr(err)) {
        return await api(method, "model" + suffix, body, TASK_CONFIG_TIMEOUT_MS);
      }
      throw err;
    }
  }
  function formatStaleLocation(loc) {
    if (!loc) return "";
    if (typeof loc === "string") return loc;
    if (typeof loc.display_label === "string" && loc.display_label.trim()) return loc.display_label.trim();
    const primary = loc.location || loc.scope_label || loc.scope || loc.layer_label || loc.layer || "";
    const detail = loc.task_label || loc.task_kind || loc.field_id || loc.field || "";
    if (primary && detail && !String(primary).includes(String(detail))) return `${primary} · ${detail}`;
    return String(primary || detail || "");
  }
  function activeStaleReport(s) {
    if (s?.staleReport && typeof s.staleReport === "object") return s.staleReport;
    if (s?.status?.stale_report && typeof s.status.stale_report === "object") return s.status.stale_report;
    return null;
  }
  function collectStaleModelEntries(s) {
    const byId = new Map();
    const ensure = id => {
      if (!byId.has(id)) {
        byId.set(id, { provider_id: id, count: 0, locations: [], refs: [], fromBackend: false, hasVisionOrVideo: false });
      }
      return byId.get(id);
    };
    const recordRef = (pid, item, { fromBackend }) => {
      if (!pid) return;
      const entry = ensure(pid);
      if (fromBackend) entry.fromBackend = true;
      const label = formatStaleLocation(item);
      const reqCaps = Array.isArray(item?.required_capabilities) ? item.required_capabilities : [];
      if (reqCaps.includes("image") || reqCaps.includes("video")) entry.hasVisionOrVideo = true;
      entry.count += 1;
      entry.refs.push({
        label,
        layer_label: item?.layer_label || "",
        task_kind: item?.task_kind || "",
        scope: item?.scope || "",
        storage_kind: item?.storage_kind || "",
      });
      if (label && !entry.locations.includes(label)) entry.locations.push(label);
    };
    const report = activeStaleReport(s);
    if (report) {
      // Backend SSOT report is authoritative: never synthesize phantom entries from in-memory task projections.
      if (Array.isArray(report.items)) {
        for (const item of report.items) {
          if (item?.provider_id && item.writable !== false) recordRef(item.provider_id, item, { fromBackend: true });
        }
      } else if (report.by_provider && typeof report.by_provider === "object" && !Array.isArray(report.by_provider)) {
        for (const [pid, list] of Object.entries(report.by_provider)) {
          if (!pid || !Array.isArray(list)) continue;
          for (const loc of list) recordRef(pid, loc, { fromBackend: true });
        }
      } else if (Array.isArray(report.remaining_stale)) {
        for (const item of report.remaining_stale) {
          if (!item?.provider_id) continue;
          if (Array.isArray(item.locations) || typeof item.count === "number") {
            const entry = ensure(item.provider_id);
            entry.fromBackend = true;
            const locs = Array.isArray(item.locations) ? item.locations : [];
            const n = Math.max(Number(item.count) || 0, locs.length || 1);
            entry.count += n;
            for (const loc of locs) {
              const text = formatStaleLocation(loc);
              if (text && !entry.locations.includes(text)) entry.locations.push(text);
            }
          } else {
            recordRef(item.provider_id, item, { fromBackend: true });
          }
        }
      } else if (Array.isArray(report.stale_providers)) {
        for (const item of report.stale_providers) {
          if (!item?.provider_id) continue;
          if (Array.isArray(item.locations) || typeof item.count === "number") {
            const entry = ensure(item.provider_id);
            entry.fromBackend = true;
            const locs = Array.isArray(item.locations) ? item.locations : [];
            const n = Math.max(Number(item.count) || 0, locs.length || 1);
            entry.count += n;
            for (const loc of locs) {
              const text = formatStaleLocation(loc);
              if (text && !entry.locations.includes(text)) entry.locations.push(text);
            }
          } else {
            recordRef(item.provider_id, item, { fromBackend: true });
          }
        }
      }
      return [...byId.values()];
    }
    // Legacy compatibility fallback only when backend has not returned a stale_report yet:
    // inspect persisted explicit overrides (never read unsaved drafts or default-inherited rows).
    if (s?.status) {
      const loaded = loadedProviderIds(s);
      const seenKey = new Set();
      const addLegacy = (pid, key, label, taskKind = "") => {
        if (!pid || loaded.has(pid) || seenKey.has(`${pid}|${key}`)) return;
        seenKey.add(`${pid}|${key}`);
        recordRef(pid, { display_label: label, task_kind: taskKind }, { fromBackend: false });
      };
      const g = globalDefaultsInfo(s);
      if (g.provider_id) addLegacy(g.provider_id, "global:provider", "插件全局默认 · 主模型");
      for (const fb of fallbackList(g.fallback_provider_id)) {
        addLegacy(fb, `global:fallback:${fb}`, "插件全局默认 · 备用模型");
      }
      for (const task of snapshot(s)) {
        if (coreReply(task)) continue;
        const label = taskName(task.kind).label;
        const pField = task.fields?.provider;
        if (pField?.value && (pField.explicit || (pField.source && pField.source !== "default" && pField.source !== "host_conversation"))) {
          addLegacy(pField.value, `task:${task.kind}:provider`, `${label} · 主模型`, task.kind);
        }
        const fField = task.fields?.fallback;
        if (fField?.value && (fField.explicit || (fField.source && fField.source !== "default" && fField.source !== "host_conversation"))) {
          for (const fb of fallbackList(fField.value)) {
            addLegacy(fb, `task:${task.kind}:fallback:${fb}`, `${label} · 备用模型`, task.kind);
          }
        }
      }
    }
    return [...byId.values()];
  }
  async function scanStaleModels(s) {
    if (!s || s.staleBusy || s.loading) return;
    const ticket = version;
    s.staleBusy = true;
    s.staleNotice = "";
    s.staleBad = false;
    render();
    try {
      const data = await requestStaleApi("GET", "/stale-report", undefined);
      if (!current(ticket, s)) return;
      s.staleReport = data || { items: [], by_provider: {}, stale_provider_ids: [], stale_count: 0, non_text_items: [], metadata_advisories: [], astrbot_advisories: [] };
      s.staleScanned = true;
      const entries = collectStaleModelEntries(s);
      const nonTextCount = (s.staleReport.non_text_items || []).length;
      const metaCount = (s.staleReport.metadata_advisories || []).length;
      const advCount = (s.staleReport.astrbot_advisories || []).length;
      const readOnlyTotal = nonTextCount + metaCount + advCount;
      if (!entries.length && !readOnlyTotal) {
        s.staleNotice = "扫描完成：未发现已失效或未加载的模型引用。";
      } else if (entries.length) {
        const total = entries.reduce((sum, e) => sum + (e.count || 0), 0);
        s.staleNotice = `扫描完成：发现 ${total} 处已失效模型引用（涉及 ${entries.length} 个模型）。`;
      } else {
        s.staleNotice = `扫描完成：文本模型全部正常，另有 ${readOnlyTotal} 条只读提示。`;
      }
    } catch (err) {
      if (!current(ticket, s)) return;
      s.staleScanned = true;
      const localEntries = collectStaleModelEntries(s);
      if (isRouteMissingErr(err)) {
        s.staleNotice = localEntries.length
          ? `当前后端暂未提供全站扫描接口，已在当前作用域检测到 ${localEntries.length} 个未加载模型引用。`
          : "当前作用域未发现未加载模型引用。";
      } else {
        s.staleBad = true;
        s.staleBannerManual = false;
        s.staleNotice = fail(err, "全站模型体检暂不可用，请稍后重试。");
      }
    } finally {
      s.staleBusy = false;
      if (current(ticket, s)) render();
    }
  }
  async function replaceStaleModel(s) {
    if (!s || s.staleBusy || s.busy || s.loading) return;
    const entries = collectStaleModelEntries(s);
    const fromId = (entries.some(e => e.provider_id === s.staleFrom) ? s.staleFrom : entries[0]?.provider_id) || "";
    const toId = s.staleTo || "";
    if (!fromId) return;
    if (!toId) {
      s.staleBad = true;
      s.staleBannerManual = false;
      s.staleNotice = "请先选择要替换成的目标模型提供方，或选择「清空失效项 / 恢复跟随上级」。";
      render();
      return;
    }
    const targetProvider = toId === "__clear__" ? "" : toId;
    const ticket = version;
    s.staleBusy = true;
    s.staleBad = false;
    s.staleBannerManual = false;
    s.staleReceipt = null;
    s.staleNotice = `正在替换「${fromId}」→「${targetProvider || "清空 / 恢复跟随上级"}」并复检…`;
    render();
    try {
      const result = await requestStaleApi("POST", "/replace-stale", {
        from_provider_id: fromId,
        to_provider_id: targetProvider,
      });
      if (!current(ticket, s)) return;
      const count = Number(result?.updated_count ?? result?.replaced_count) || 0;
      const details = Array.isArray(result?.updated_details)
        ? result.updated_details
        : (Array.isArray(result?.details) ? result.details : []);
      const skipped = Array.isArray(result?.skipped_details)
        ? result.skipped_details
        : (Array.isArray(result?.skipped) ? result.skipped : []);
      const remaining = Array.isArray(result?.remaining_stale) ? result.remaining_stale : [];
      const nextReport = result?.stale_report && typeof result.stale_report === "object"
        ? result.stale_report
        : {
            items: remaining,
            remaining_stale: remaining,
            stale_provider_ids: Array.isArray(result?.remaining_stale_provider_ids) ? result.remaining_stale_provider_ids : [],
            non_text_items: Array.isArray(result?.non_text_items) ? result.non_text_items : (activeStaleReport(s)?.non_text_items || []),
            metadata_advisories: Array.isArray(result?.metadata_advisories) ? result.metadata_advisories : (activeStaleReport(s)?.metadata_advisories || []),
            astrbot_advisories: Array.isArray(result?.astrbot_advisories) ? result.astrbot_advisories : (activeStaleReport(s)?.astrbot_advisories || []),
          };
      s.staleReport = nextReport;
      s.staleScanned = true;
      modelsEmitConfigChanged({ domain: "fn", voice: true, group: VOICE_CONFIG_GROUP });
      s.staleReceipt = {
        from_provider_id: fromId,
        to_provider_id: targetProvider,
        updated_count: count,
        updated_details: details,
        skipped_details: skipped,
        runtime_rebound_count: Number(result?.runtime_rebound_count) || 0,
        diagnostic_code: String(result?.diagnostic_code || ""),
        diagnostic_message: String(result?.diagnostic_message || ""),
      };
      s.staleReceiptOpen = details.length > 0 || skipped.length > 0;
      if (count > 0) {
        s.staleFrom = "";
        s.staleBad = false;
        s.staleNotice = skipped.length
          ? `已完成全站替换：共更新 ${count} 处引用，另有 ${skipped.length} 处因能力或只读约束跳过。`
          : `已完成全站替换：共更新 ${count} 处引用。`;
      } else {
        // Never pretend success when 0 references were updated.
        s.staleBad = true;
        s.staleNotice = String(result?.diagnostic_message || "").trim()
          || (skipped.length
            ? `未写入任何变更（更新 0 处）：共 ${skipped.length} 处因目标模型能力不符或只读限制跳过。`
            : `未写入任何变更（更新 0 处）：当前插件配置中未匹配到「${fromId}」，请点击「重新扫描」核对最新状态。`);
      }
      await refresh({ allowStaleBusy: true });
    } catch (err) {
      if (!current(ticket, s)) return;
      if (!isRouteMissingErr(err)) {
        s.staleBad = true;
        s.staleNotice = fail(err, "替换未完成：已保留原配置，请检查目标模型状态后重试。");
        return;
      }
      // Graceful fallback when older backend does not expose /replace-stale:
      // apply replacement cleanly to current scope drafts without auto-saving.
      let touched = 0;
      const skipped = [];
      const toObj = targetProvider ? (s.status?.providers || []).find(p => p.id === targetProvider) : null;
      for (const task of snapshot(s)) {
        if (coreReply(task)) continue;
        const draft = s.drafts.get(task.kind);
        if (!draft || draft.pending || draft.stale) continue;
        const curMain = providerFor(task, draft);
        const curFb = rowFallback(task, draft);
        let changed = false;
        if (curMain === fromId) {
          if (!targetProvider) {
            draft.inherited.provider = true; delete draft.chosen.provider; changed = true;
          } else if (providerSupportsTask(task, toObj)) {
            draft.inherited.provider = false; draft.values.provider = targetProvider; changed = true;
          } else {
            skipped.push(`${taskName(task.kind).label}（主模型能力不符）`);
          }
        }
        const curFbList = fallbackList(curFb);
        if (curFbList.includes(fromId)) {
          const nextMain = providerFor(task, draft);
          if (!targetProvider || nextMain === targetProvider) {
            draft.inherited.fallback = false;
            draft.values.fallback = fallbackText(curFbList.filter(id => id !== fromId));
            changed = true;
          } else if (providerSupportsTask(task, toObj)) {
            draft.inherited.fallback = false;
            draft.values.fallback = fallbackText(curFbList.map(id => (id === fromId ? targetProvider : id)).filter(id => id !== nextMain));
            changed = true;
          } else {
            skipped.push(`${taskName(task.kind).label}（备用能力不符）`);
          }
        }
        if (changed) { draft.touched = true; fitLimit(s, task, draft); touched++; }
      }
      if (touched > 0) {
        s.staleBad = false;
        s.staleNotice = `已在当前作用域草稿中替换 ${touched} 项任务${skipped.length ? `（跳过 ${skipped.length} 项：${skipped.join("、")}）` : ""}，请点击「全部保存」使改动生效。`;
      } else {
        s.staleBad = true;
        s.staleNotice = fail(err, skipped.length ? `替换受阻：${skipped.join("、")}。` : "一键替换接口暂不可用，请手动修改后保存。");
      }
    } finally {
      s.staleBusy = false;
      if (current(ticket, s)) render();
    }
  }
  function staleReceiptMarkup(s) {
    const rec = s.staleReceipt;
    if (!rec) return "";
    const updated = Array.isArray(rec.updated_details) ? rec.updated_details : [];
    const skipped = Array.isArray(rec.skipped_details) ? rec.skipped_details : [];
    const isZero = rec.updated_count === 0;
    const toneClass = isZero ? " is-diag" : (skipped.length ? " is-warn" : " is-ok");
    const targetText = rec.to_provider_id || "清空 / 恢复跟随上级";
    const summaryTitle = isZero
      ? "未写入任何变更（更新 0 处）"
      : (skipped.length
        ? `替换完成：已更新 ${rec.updated_count} 处，跳过 ${skipped.length} 处`
        : `替换完成：已更新 ${rec.updated_count} 处${rec.runtime_rebound_count ? `（立即生效 ${rec.runtime_rebound_count} 处）` : ""}`);
    const hasList = updated.length > 0 || skipped.length > 0;
    const expanded = s.staleReceiptOpen !== false;
    return `<div class="model-stale-receipt${toneClass}" data-stale-receipt role="status" aria-live="polite">
      <div class="model-stale-receipt-head">
        <strong>${esc(summaryTitle)}</strong>
        <div class="model-stale-receipt-actions">
          ${rec.diagnostic_code && isZero ? `<span class="model-stale-badge is-warn">${esc(rec.diagnostic_code)}</span>` : ""}
          ${hasList ? `<button type="button" class="model-stale-locate" data-stale-receipt-toggle aria-expanded="${expanded ? "true" : "false"}">${expanded ? "收起明细" : `展开明细（${updated.length + skipped.length}）`}</button>` : ""}
          ${isZero ? `<button type="button" class="model-stale-locate" data-stale-scan ${s.staleBusy ? "disabled" : ""}>重新扫描</button>` : ""}
        </div>
      </div>
      ${isZero && rec.diagnostic_message ? `<p class="model-stale-diag-copy">${esc(rec.diagnostic_message)}</p>` : ""}
      ${hasList && expanded ? `<div class="model-stale-receipt-body">
        ${updated.length ? `<ul class="model-stale-detail-list">${updated.map(item => {
          const act = STALE_ACTION_LABELS[item.action] || "已更新";
          const label = formatStaleLocation(item);
          const locate = item.task_kind && taskOf(s, item.task_kind)
            ? `<button type="button" class="model-stale-locate" data-stale-locate="${esc(item.task_kind)}">定位 ↗</button>` : "";
          return `<li class="model-stale-detail-item">
            <span class="model-stale-badge is-ok">${esc(act)}</span>
            ${item.layer_label ? `<span class="model-stale-badge">${esc(item.layer_label)}</span>` : ""}
            <span class="model-stale-detail-label">${esc(label)}</span>
            <span class="model-stale-detail-diff">${esc(item.from_provider_id || rec.from_provider_id)} → ${esc(item.to_provider_id || targetText)}</span>
            ${locate}
          </li>`;
        }).join("")}</ul>` : ""}
        ${skipped.length ? `<div class="model-stale-skipped-block">
          <span class="model-stale-subhead">已跳过项（保护配置不被破坏）：</span>
          <ul class="model-stale-detail-list">${skipped.map(item => {
            const label = formatStaleLocation(item);
            const locate = item.task_kind && taskOf(s, item.task_kind)
              ? `<button type="button" class="model-stale-locate" data-stale-locate="${esc(item.task_kind)}">定位调整 ↗</button>` : "";
            return `<li class="model-stale-detail-item is-skip">
              <span class="model-stale-badge is-warn">已跳过</span>
              <span class="model-stale-detail-label">${esc(label)}</span>
              <span class="model-stale-detail-reason">${esc(item.reason_label || item.reason || "受能力或只读约束跳过")}</span>
              ${locate}
            </li>`;
          }).join("")}</ul>
        </div>` : ""}
      </div>` : ""}
    </div>`;
  }
  function staleHealthBanner(s) {
    const report = activeStaleReport(s);
    const entries = collectStaleModelEntries(s);
    const nonTextItems = Array.isArray(report?.non_text_items) ? report.non_text_items : [];
    const metaAdvisories = Array.isArray(report?.metadata_advisories) ? report.metadata_advisories : [];
    const advisories = Array.isArray(report?.astrbot_advisories) ? report.astrbot_advisories : [];
    if (!entries.length && !nonTextItems.length && !metaAdvisories.length && !advisories.length && !s.staleNotice && !s.staleReceipt) return "";
    const loadedProviders = (s.status?.providers || []).filter(p => !Array.isArray(p.capabilities) || !p.capabilities.length || p.capabilities.includes("text"));
    const selectedFrom = entries.some(e => e.provider_id === s.staleFrom) ? s.staleFrom : (entries[0]?.provider_id || "");
    const selectedEntry = entries.find(e => e.provider_id === selectedFrom) || null;
    const selectedTo = s.staleTo || "";
    const disabled = s.busy || s.loading || s.staleBusy;
    const totalRefs = entries.reduce((sum, e) => sum + (e.count || 1), 0);
    const readOnlyCount = nonTextItems.length + metaAdvisories.length + advisories.length;
    const hasReadOnlyAlerts = readOnlyCount > 0;
    const hasDetails = entries.length > 0 || hasReadOnlyAlerts || Boolean(s.staleReceipt) || s.staleBad;
    const expanded = hasDetails && isStaleBannerExpanded(s, entries, hasReadOnlyAlerts);
    const bannerClass = (entries.length ? " is-warn" : (s.staleBad ? " is-diag" : " is-ok")) + (expanded ? "" : " is-collapsed");
    const headline = entries.length
      ? `发现 ${totalRefs} 处已失效模型引用`
      : (hasReadOnlyAlerts ? `文本模型配置正常（含 ${readOnlyCount} 条只读提示）` : "全部模型配置正常");
    const previewHint = selectedEntry && selectedTo
      ? (selectedTo === "__clear__"
        ? `将清理 ${selectedEntry.count} 处失效设置（单独改过的任务会自动恢复为跟随上级默认）。`
        : `将统一替换为新模型共 ${selectedEntry.count} 处并立即生效${selectedEntry.hasVisionOrVideo ? "（涉及识图或视频的任务会自动核对能力支持）" : ""}。`)
      : "";
    const scanButton = `<button type="button" class="button small" data-stale-scan ${disabled ? "disabled" : ""}>${s.staleBusy ? `<span class="model-stale-spin" aria-hidden="true"></span>扫描中…` : "重新扫描"}</button>`;

    if (!expanded) {
      const compactSummary = entries.length
        ? `发现 ${totalRefs} 处已失效模型引用`
        : (hasReadOnlyAlerts ? "文本模型全部正常" : (s.staleNotice || "文本模型全部正常"));
      const toggleLabel = entries.length ? "展开修复" : "展开详情";
      return `<section class="model-stale-banner${bannerClass}" data-model-stale-banner data-stale-collapsed="true" role="region" aria-label="模型健康巡检">
        <div class="model-stale-bar">
          <div class="model-stale-bar-main">
            <span class="model-stale-bar-label">模型健康巡检</span>
            <span class="model-stale-bar-sep" aria-hidden="true">·</span>
            <span class="model-stale-bar-summary">${esc(compactSummary)}</span>
            ${hasReadOnlyAlerts ? `<span class="model-stale-bar-sep" aria-hidden="true">·</span><span class="model-stale-bar-count">含 ${readOnlyCount} 条只读提示</span>` : ""}
            ${hasReadOnlyAlerts && s.staleScanned && !s.staleBad ? `<span class="model-stale-badge is-ok">刚刚复检</span>` : ""}
          </div>
          <div class="model-stale-head-actions">
            ${hasDetails ? `<button type="button" class="button small model-stale-toggle" data-stale-banner-toggle aria-expanded="false">${esc(toggleLabel)} <span class="model-stale-chev" aria-hidden="true">▾</span></button>` : ""}
            ${scanButton}
          </div>
        </div>
      </section>`;
    }

    return `<section class="model-stale-banner${bannerClass}" data-model-stale-banner data-stale-collapsed="false" role="region" aria-label="模型健康巡检">
      <div class="model-stale-head">
        <div class="model-grow">
          <span class="model-eb">模型健康巡检</span>
          <h4>${esc(headline)}</h4>
        </div>
        <div class="model-stale-head-actions">
          ${hasDetails ? `<button type="button" class="button small model-stale-toggle" data-stale-banner-toggle aria-expanded="true">收起 <span class="model-stale-chev is-open" aria-hidden="true">▴</span></button>` : ""}
          ${scanButton}
        </div>
      </div>
      <div class="model-stale-body" data-stale-body>
        ${entries.length ? `<div class="model-stale-section" data-stale-writable-section>
          <div class="model-stale-section-title">
            <strong>可一键替换的模型设置</strong>
            <span class="model-stale-badge is-warn">共 ${totalRefs} 处</span>
          </div>
          <ul class="model-stale-list">${entries.map(item => {
            const firstTask = (item.refs || []).find(r => r.task_kind && taskOf(s, r.task_kind))?.task_kind || "";
            return `<li class="model-stale-row">
              <span class="model-tag r">${esc(item.provider_id)}</span>
              <span class="model-stale-locs">${esc(item.locations.slice(0, 4).join("、"))}${item.locations.length > 4 ? ` 等 ${item.locations.length} 处` : ""}</span>
              ${firstTask ? `<button type="button" class="model-stale-locate" data-stale-locate="${esc(firstTask)}" title="定位到受影响任务">定位 ↗</button>` : ""}
              <em>${item.count} 处</em>
            </li>`;
          }).join("")}</ul>
          <div class="model-stale-replace-bar">
            <label class="model-stale-field"><span>失效模型 A</span><select data-stale-from aria-label="选择要替换的失效模型" ${disabled ? "disabled" : ""}>${entries.map(item =>
              `<option value="${esc(item.provider_id)}" ${item.provider_id === selectedFrom ? "selected" : ""}>${esc(item.provider_id)}（${item.count} 处）</option>`).join("")}</select></label>
            <span class="model-rrow-arrow" aria-hidden="true">→</span>
            <label class="model-stale-field"><span>替换为可用模型 B</span><select data-stale-to aria-label="选择目标可用模型提供方" ${disabled ? "disabled" : ""}>
              <option value="" ${!selectedTo ? "selected" : ""}>请选择替换目标…</option>
              <option value="__clear__" ${selectedTo === "__clear__" ? "selected" : ""}>清空失效项 / 恢复跟随上级</option>
              ${loadedProviders.map(p => `<option value="${esc(p.id)}" ${p.id === selectedTo ? "selected" : ""}>${esc(providerLabel(p))}</option>`).join("")}
            </select></label>
            <button type="button" class="button small primary" data-stale-replace ${disabled || !selectedFrom || !selectedTo ? "disabled" : ""}>${s.staleBusy ? `<span class="model-stale-spin" aria-hidden="true"></span>正在替换并复检…` : "一键全部替换并清理"}</button>
          </div>
          ${previewHint ? `<p class="model-stale-preview">${esc(previewHint)}</p>` : ""}
        </div>` : ""}
        ${staleReceiptMarkup(s)}
        ${s.staleNotice ? `<div class="model-notice${s.staleBad ? " error" : ""}" role="status">${esc(s.staleNotice)}</div>` : ""}
        ${nonTextItems.length ? `<div class="model-stale-subblock is-domain" data-stale-non-text-section>
          <strong>语音 / 检索 / 决策专用模型提醒（不参与上方文本模型一键替换，请按项前往调整）：</strong>
          <ul class="model-stale-alert-list">${nonTextItems.map(item => `<li class="model-stale-alert-row">
            <div class="model-stale-alert-main">
              <span class="model-stale-badge">${esc(STALE_DOMAIN_LABELS[item.domain] || item.domain_label || item.domain || "专用模型")}</span>
              <span class="model-tag r">${esc(item.provider_id)}</span>
              <span class="model-stale-alert-loc">${esc(formatStaleLocation(item))}</span>
              ${item.detail ? `<span class="model-stale-alert-detail">${esc(item.detail)}</span>` : ""}
            </div>
            ${staleNonTextJumpHtml(item)}
          </li>`).join("")}</ul>
        </div>` : ""}
        ${metaAdvisories.length ? `<div class="model-stale-subblock is-meta" data-stale-metadata-section>
          <strong>计价与额度绑定提醒（涉及站点计费归属，请前往对应页核对）：</strong>
          <ul class="model-stale-alert-list">${metaAdvisories.map(adv => `<li class="model-stale-alert-row">
            <div class="model-stale-alert-main">${esc(typeof adv === "string" ? adv : adv.message || `${adv.display_label || adv.location}：${adv.provider_id}`)}</div>
            ${staleMetaJumpHtml(adv)}
          </li>`).join("")}</ul>
        </div>` : ""}
        ${advisories.length ? `<div class="model-stale-advisories" data-stale-host-advisories>
          <strong>AstrBot 主程序设置提醒（需在左侧「配置文件」手动修改，插件不代改主配置）：</strong>
          <ul class="model-stale-alert-list">${advisories.map(adv => {
            const text = typeof adv === "string" ? adv : adv.message || adv.detail || JSON.stringify(adv);
            const guide = adv && typeof adv === "object" && adv.guide ? String(adv.guide) : "";
            return `<li class="model-stale-alert-row">
              <div class="model-stale-alert-main">${esc(text)}</div>
              ${guide ? `<span class="model-stale-guide-pill">${esc(guide)}</span>` : ""}
            </li>`;
          }).join("")}</ul>
        </div>` : ""}
      </div>
    </section>`;
  }
  function notice(s) { const text = s.notice || (s.loading ? "正在读取任务配置…" : "点击任意任务行即可在右侧抽屉精调；改动保存后在下一次任务生效。");
    return `<div class="model-notice ${s.bad ? "error" : ""}" role="status" aria-live="polite">${esc(text)}</div>`; }
  const MAX_FALLBACK_CHAIN = 8;
  const providerSourceOf = provider => {
    if (!provider) return "默认来源";
    const explicit = String(provider.source || provider.provider_source || provider.provider_type || "").trim();
    if (explicit) return explicit;
    const id = String(provider.id || "");
    const slash = id.indexOf("/");
    return slash > 0 ? id.slice(0, slash) : "默认来源";
  };
  const formatCompactTokens = value => {
    const n = Number(value);
    if (!Number.isFinite(n) || n <= 0) return "";
    if (n >= 1000000) return `${Math.round(n / 100000) / 10}M`;
    if (n >= 1000) return `${Math.round(n / 1000)}K`;
    return String(n);
  };
  function fuzzyTokenBoundaryMatch(target, needle) {
    if (!needle || needle.length > target.length) return false;
    let qi = 0;
    let lastMatch = -2;
    for (let ti = 0; ti < target.length && qi < needle.length; ti++) {
      if (target[ti] !== needle[qi]) continue;
      const prev = ti > 0 ? target[ti - 1] : "";
      const isBoundary = ti === 0 || prev === "/" || prev === "-" || prev === "_" || prev === "." || prev === ":" || prev === " "
        || (/[a-z]/.test(prev) && /[0-9]/.test(target[ti]))
        || (/[0-9]/.test(prev) && /[a-z]/.test(target[ti]));
      if (ti === lastMatch + 1 || isBoundary) {
        lastMatch = ti;
        qi++;
      }
    }
    return qi === needle.length;
  }
  function matchesProviderQuery(provider, rawQuery) {
    const query = String(rawQuery || "").trim().toLowerCase();
    if (!query) return true;
    const hay = `${provider.id || ""} ${provider.model || ""} ${provider.name || ""} ${providerSourceOf(provider)}`.toLowerCase();
    const tokens = query.split(/\s+/).filter(Boolean);
    if (tokens.every(tok => hay.includes(tok))) return true;
    if (tokens.length === 1 && query.length >= 2) {
      const compactTarget = `${provider.id || ""} ${provider.model || ""}`.toLowerCase();
      return fuzzyTokenBoundaryMatch(compactTarget, query);
    }
    return false;
  }
  const cssEscape = value => globalThis.CSS?.escape?.(value) || String(value).replace(/["\\]/g, "\\$&");
  function fbPopoverContext(s, scope) {
    if (!s || !s.status || !scope) return null;
    if (scope === "global") {
      const g = globalDefaultsInfo(s);
      const providers = globalTextProviders(s);
      const primary = s.globalDraft?.provider_id ?? g.provider_id;
      const value = s.globalDraft?.fallback_provider_id ?? g.fallback_provider_id;
      const disabled = s.busy || s.loading || s.denied || s.globalBusy || !g.editable;
      return { scope, inline: false, kind: "", providers, primary, current: routeBackups(value, primary), disabled };
    }
    const colon = scope.indexOf(":");
    const kind = colon >= 0 ? scope.slice(colon + 1) : "";
    const task = kind ? taskOf(s, kind) : null, draft = task && s.drafts.get(kind);
    if (!task || !draft) return null;
    const primary = providerFor(task, draft);
    const value = effective(task, draft, "fallback");
    const disabled = s.busy || s.loading || s.denied || !!draft.pending;
    return { scope, inline: true, kind, task, draft, providers: available(s, task), primary, current: routeBackups(value, primary), disabled };
  }
  function fbPopoverSelectable(providers, primary, current, disabled, sourceFilter, query) {
    const sources = Array.from(new Set(providers.map(providerSourceOf))).sort((a, b) => a.localeCompare(b));
    const activeSource = sourceFilter && sources.includes(sourceFilter) ? sourceFilter : "";
    const filtered = providers.filter(p => {
      if (activeSource && providerSourceOf(p) !== activeSource) return false;
      return matchesProviderQuery(p, query);
    });
    const grouped = new Map();
    for (const p of filtered) {
      const src = providerSourceOf(p);
      if (!grouped.has(src)) grouped.set(src, []);
      grouped.get(src).push(p);
    }
    const selectableIds = [];
    for (const items of grouped.values()) {
      for (const p of items) {
        const isSelected = current.includes(p.id);
        const isPrimary = Boolean(primary) && p.id === primary;
        const atLimit = !isSelected && current.length >= MAX_FALLBACK_CHAIN;
        if (!(disabled || isPrimary || atLimit)) selectableIds.push(p.id);
      }
    }
    return { sources, activeSource, filtered, grouped, selectableIds };
  }
  function fbOpButton(action, index, label, shown, disabled = false, blocked = false, extraClass = "") {
    return `<button type="button" class="model-fb-op${extraClass ? " " + extraClass : ""}" data-fallback-chain-action="${action}" data-fallback-chain-index="${index}" aria-label="${esc(label)}" title="${esc(label)}" ${disabled || blocked ? "disabled" : ""}>${shown}</button>`;
  }
  function fbSummaryMeta(scope, current, providers) {
    const first = current[0] || "";
    const firstProvider = first ? providers.find(item => item.id === first) : null;
    const emptyLabel = scope === "global" ? "不使用全局备用模型" : "未设置备用模型";
    const summaryText = current.length === 0
      ? emptyLabel
      : current.length === 1
        ? `已选 1 个备用 · ${firstProvider ? firstProvider.id : first}`
        : `已选 ${current.length} / ${MAX_FALLBACK_CHAIN} 个备用模型`;
    const dotColor = first ? pillColor(first) : "var(--m-line2)";
    return { summaryText, dotColor };
  }
  function fbPinnedRowsHtml(current, providers, disabled) {
    if (!current.length) {
      return '<li class="model-fb-pop-empty-sel">尚未选择备用模型，点击下方目录或按 ↑↓ / Enter 加入</li>';
    }
    const canDrag = !disabled && current.length > 1;
    return current.map((pid, idx) => {
      const provider = providers.find(item => item.id === pid);
      const name = provider ? providerLabel(provider) : `${pid} · 当前不可用`;
      return `<li class="model-fb-pop-sel-row${!provider ? " is-warn" : ""}" data-fb-pop-slot="${idx}"${canDrag ? ' draggable="true"' : ""}>
        ${canDrag ? '<span class="model-fb-drag-handle" aria-hidden="true" title="拖拽调整顺位">⠿</span>' : ""}
        <span class="model-fb-rank">#${idx + 1}</span>
        <i class="model-fb-dot" style="background:${pillColor(pid)}"></i>
        <span class="model-fb-pop-sel-name" title="${esc(name)}">${esc(name)}</span>
        <span class="model-fb-ops">
          ${fbOpButton("up", idx, `提高 ${name} 的优先级`, "↑", disabled, idx === 0)}
          ${fbOpButton("down", idx, `降低 ${name} 的优先级`, "↓", disabled, idx === current.length - 1)}
          ${fbOpButton("remove", idx, `移除 ${name}`, "×", disabled, false, "danger")}
        </span></li>`;
    }).join("");
  }
  function fbCatalogGroupsHtml(grouped, sources, current, primary, disabled, selectableIds, activeProviderId, query) {
    if (!grouped.size) {
      return `<div class="model-fb-pop-empty"><span>未找到匹配的模型提供方</span>${query ? '<button type="button" class="model-fb-pop-clear" data-fb-pop-search-clear>清空搜索</button>' : ""}</div>`;
    }
    return Array.from(grouped.entries()).map(([src, items]) => `<div class="model-fb-pop-group">
      ${sources.length > 1 || src !== "默认来源" ? `<div class="model-fb-pop-group-head">${esc(src)}</div>` : ""}
      <div class="model-fb-pop-group-list" role="listbox" aria-label="备选模型目录">${items.map(p => {
        const rankIdx = current.indexOf(p.id);
        const isSelected = rankIdx >= 0;
        const isPrimary = Boolean(primary) && p.id === primary;
        const atLimit = !isSelected && current.length >= MAX_FALLBACK_CHAIN;
        const optDisabled = disabled || isPrimary || atLimit;
        const navIdx = optDisabled ? -1 : selectableIds.indexOf(p.id);
        const isActive = !optDisabled && p.id === activeProviderId;
        const capChips = (p.capabilities || []).filter(cap => cap !== "text").map(cap =>
          `<span class="model-fb-pop-cap">${esc(CAP_SHORT[cap] || capabilityLabel(cap))}</span>`).join("");
        const tok = formatCompactTokens(p.max_output_tokens);
        const optTitle = isPrimary
          ? "已选作主模型，无需重复添加为备用"
          : atLimit
            ? `已达 ${MAX_FALLBACK_CHAIN} 个备用上限，可先取消任一项再换选`
            : "";
        return `<button type="button"${navIdx >= 0 ? ` id="fb-pop-opt-${navIdx}"` : ""} class="model-fb-pop-opt${isSelected ? " is-selected" : ""}${isPrimary ? " is-primary" : ""}${isActive ? " is-active" : ""}" data-fb-pop-toggle="${esc(p.id)}" role="option" aria-selected="${isSelected ? "true" : "false"}" aria-pressed="${isSelected ? "true" : "false"}"${isActive ? ' data-fb-pop-active="true"' : ""}${optTitle ? ` title="${esc(optTitle)}"` : ""} ${optDisabled ? "disabled" : ""}>
          <i class="model-fb-dot" style="background:${pillColor(p.id)}"></i>
          <span class="model-fb-pop-opt-copy">
            <strong>${esc(p.id)}</strong>
            <small>${p.model ? `<span class="model-fb-pop-model">${esc(p.model)}</span>` : ""}${capChips}${tok ? `<span class="model-fb-pop-tok">${esc(tok)}</span>` : ""}</small>
          </span>
          <span class="model-fb-pop-opt-end">${isPrimary ? '<span class="model-fb-pop-badge">主模型</span>' : isSelected ? `<span class="model-fb-pop-rank">#${rankIdx + 1}</span><span class="model-fb-pop-check" aria-hidden="true">✓</span>` : '<span class="model-fb-pop-plus" aria-hidden="true">+</span>'}</span>
        </button>`;
      }).join("")}</div></div>`).join("");
  }
  function fbPopoverStateMeta(s, providers, primary, current, disabled) {
    const query = s?.fbPop?.query || "";
    const source = s?.fbPop?.source || "";
    const info = fbPopoverSelectable(providers, primary, current, disabled, source, query);
    let activeIdx = Number.isInteger(s?.fbPop?.activeIndex) ? s.fbPop.activeIndex : 0;
    if (!info.selectableIds.length) activeIdx = -1;
    else activeIdx = ((activeIdx % info.selectableIds.length) + info.selectableIds.length) % info.selectableIds.length;
    if (s?.fbPop) s.fbPop.activeIndex = activeIdx;
    const activeProviderId = activeIdx >= 0 ? info.selectableIds[activeIdx] : "";
    const activeDomId = activeIdx >= 0 ? `fb-pop-opt-${activeIdx}` : "";
    return { ...info, query, activeIdx, activeProviderId, activeDomId };
  }
  function fbPopoverShellHtml(s, { scope, providers, primary, current, disabled, inline, portal = false }) {
    const meta = fbPopoverStateMeta(s, providers, primary, current, disabled);
    const pinnedRows = fbPinnedRowsHtml(current, providers, disabled);
    const catalogGroups = fbCatalogGroupsHtml(
      meta.grouped, meta.sources, current, primary, disabled, meta.selectableIds, meta.activeProviderId, meta.query,
    );
    const limitReached = current.length >= MAX_FALLBACK_CHAIN;
    const headAction = current.length
      ? '<button type="button" class="model-fb-pop-clear" data-fallback-chain-action="clear" data-fallback-chain-index="-1">清空全部</button>'
      : "";
    return `<div class="model-fb-popover${portal ? " is-portal" : (inline ? " is-inline" : "")}" role="dialog" aria-label="选择备用模型提供方" data-fb-popover="${esc(scope)}" data-fallback-chain="${esc(scope)}">
      <div class="model-fb-pop-bar">
        ${meta.sources.length > 1
          ? `<select class="model-fb-pop-source" data-fb-pop-source aria-label="按来源筛选"><option value="">全部来源</option>${meta.sources.map(src => `<option value="${esc(src)}" ${meta.activeSource === src ? "selected" : ""}>${esc(src)}</option>`).join("")}</select>`
          : '<span class="model-fb-pop-source-pill">已加载目录</span>'}
        <span class="model-fb-pop-search-wrap">
          <span class="model-fb-pop-search-ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg></span>
          <input type="search" class="model-fb-pop-search" data-fb-pop-search role="combobox" aria-autocomplete="list" aria-expanded="true"${meta.activeDomId ? ` aria-activedescendant="${esc(meta.activeDomId)}"` : ""} value="${esc(meta.query)}" placeholder="搜索提供方或模型名…" aria-label="搜索备用模型提供方">
          <button type="button" class="model-fb-pop-search-clear${meta.query ? "" : " is-hidden"}" data-fb-pop-search-clear aria-label="清空搜索" title="清空搜索">×</button>
        </span>
      </div>
      <div class="model-fb-pop-selected-head" data-fb-pop-selected-head>
        <span>已选顺位 <b>${current.length} / ${MAX_FALLBACK_CHAIN}</b>${limitReached ? '<em class="model-fb-pop-limit-note"> · 已达上限</em>' : ""}</span>
        ${headAction}
      </div>
      <ol class="model-fb-pop-pinned" data-fb-pop-pinned>${pinnedRows}</ol>
      <div class="model-fb-pop-catalog" data-fb-pop-catalog>${catalogGroups}</div>
      <div class="model-fb-pop-foot">
        <span class="model-fb-pop-foot-count" data-fb-pop-foot-count>共 ${meta.filtered.length} / ${providers.length} 个可用提供方</span>
        <span class="model-fb-pop-foot-end">
          <span class="model-fb-pop-kbd">Esc 收起 · ↑↓ 切换 · Enter 勾选</span>
          <button type="button" class="button small" data-fb-pop-close>完成</button>
        </span>
      </div>
    </div>`;
  }
  function fbChipRailHtml({ scope, current, providers, disabled, inline }) {
    if (!current.length) return "";
    return `<div class="model-fb-rail${inline ? " is-compact" : ""}" data-fb-rail>
      ${!inline ? '<span class="model-fb-rail-label">回退顺位</span>' : ""}
      <ol class="model-fb-chips">${current.map((providerId, index) => {
        const provider = providers.find(item => item.id === providerId);
        const name = provider ? providerLabel(provider) : `${providerId} · 当前不可用`;
        return `<li class="model-fb-chip${!provider ? " is-warn" : ""}"><span class="model-fb-rank">#${index + 1}</span>
          <i class="model-fb-dot" style="background:${pillColor(providerId)}"></i>
          <span class="model-fb-name" title="${esc(name)}">${esc(name)}</span>
          <span class="model-fb-ops">
            ${fbOpButton("up", index, `提高 ${name} 的优先级`, "↑", disabled, index === 0)}
            ${fbOpButton("down", index, `降低 ${name} 的优先级`, "↓", disabled, index === current.length - 1)}
            ${fbOpButton("remove", index, `移除 ${name}`, "×", disabled, false, "danger")}
          </span></li>`;
      }).join("")}</ol>
      ${!disabled && current.length < MAX_FALLBACK_CHAIN ? `<button type="button" class="model-fb-chip-add" data-fb-pop-open="${esc(scope)}" data-fb-pop-mode="ensure">+ 添加备选</button>` : ""}
    </div>`;
  }
  function fallbackEditor({scope, value, providers, primary, disabled, id = ""}) {
    const s = state;
    const current = routeBackups(value, primary);
    const isOpen = Boolean(s?.fbPop && s.fbPop.key === scope && !disabled);
    const inline = scope !== "global";
    const { summaryText, dotColor } = fbSummaryMeta(scope, current, providers);
    const popoverMarkup = isOpen && !useLiveDom()
      ? fbPopoverShellHtml(s, { scope, providers, primary, current, disabled, inline, portal: false })
      : "";
    const chipRail = fbChipRailHtml({ scope, current, providers, disabled, inline });
    return `<div class="model-fallback-chain model-fb-picker${isOpen ? " is-open" : ""}" data-fallback-chain="${esc(scope)}" data-fb-picker="${esc(scope)}">
      <div class="model-fb-anchor">
        <button type="button"${id ? ` id="${esc(id)}"` : ""} class="model-fb-trigger${current.length ? " has-items" : ""}" data-fb-pop-open="${esc(scope)}" aria-haspopup="dialog" aria-expanded="${isOpen ? "true" : "false"}" ${disabled ? "disabled" : ""}>
          <i class="model-fb-dot" style="background:${dotColor}"></i>
          <span class="model-fb-trigger-text" title="${esc(summaryText)}">${esc(summaryText)}</span>
          <span class="model-fb-trigger-cta">${isOpen ? "收起" : "点击管理"}<span class="model-fb-chev" aria-hidden="true">▾</span></span>
        </button>
        ${popoverMarkup}
      </div>
      ${chipRail}
    </div>`;
  }
  function findFbPickerEl(scope) {
    if (!root || !scope) return null;
    const sel = `[data-fb-picker="${cssEscape(scope)}"]`;
    return wsDrawer?.querySelector?.(sel) || wsMain?.querySelector?.(sel) || root.querySelector?.(sel) || null;
  }
  function findFbTriggerEl(scope) {
    const picker = findFbPickerEl(scope);
    return picker?.querySelector?.(".model-fb-trigger") || null;
  }
  function syncFbTriggerOpenState(scope, isOpen) {
    if (!useLiveDom() || !root) return;
    const picker = findFbPickerEl(scope);
    if (!picker) return;
    picker.classList.toggle("is-open", isOpen);
    const trigger = picker.querySelector?.(".model-fb-trigger");
    if (trigger) {
      trigger.setAttribute("aria-expanded", isOpen ? "true" : "false");
      const cta = trigger.querySelector?.(".model-fb-trigger-cta");
      if (cta) cta.innerHTML = `${isOpen ? "收起" : "点击管理"}<span class="model-fb-chev" aria-hidden="true">▾</span>`;
    }
  }
  function syncAllFbTriggersClosed(exceptScope = "") {
    if (!useLiveDom() || !root?.querySelectorAll) return;
    root.querySelectorAll("[data-fb-picker].is-open").forEach(picker => {
      const sc = picker.dataset?.fbPicker || "";
      if (exceptScope && sc === exceptScope) return;
      picker.classList.remove("is-open");
      const trigger = picker.querySelector?.(".model-fb-trigger");
      if (trigger) {
        trigger.setAttribute("aria-expanded", "false");
        const cta = trigger.querySelector?.(".model-fb-trigger-cta");
        if (cta) cta.innerHTML = '点击管理<span class="model-fb-chev" aria-hidden="true">▾</span>';
      }
    });
  }
  function getFloatingPipRect() {
    if (typeof document === "undefined") return null;
    const shell = document.getElementById?.("homeShell");
    if (shell && shell.dataset?.away !== "true") return null;
    const stage = document.querySelector?.('#homeShell[data-away="true"] .stage-region');
    if (!stage) return null;
    if (stage.dataset?.roleCardDocked === "true") return null;
    const cs = typeof getComputedStyle === "function" ? getComputedStyle(stage) : null;
    if (cs && (cs.display === "none" || cs.visibility === "hidden" || Number(cs.opacity) === 0)) return null;
    const rect = stage.getBoundingClientRect?.();
    if (!rect || rect.width <= 0 || rect.height <= 0) return null;
    return { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom, width: rect.width, height: rect.height };
  }
  function rectsOverlap(a, b, pad = 0) {
    if (!a || !b) return false;
    return a.left < (b.right + pad) && a.right > (b.left - pad)
      && a.top < (b.bottom + pad) && a.bottom > (b.top - pad);
  }
  function measurePopoverChrome(pop) {
    const bar = pop.querySelector?.(".model-fb-pop-bar");
    const head = pop.querySelector?.("[data-fb-pop-selected-head]");
    const foot = pop.querySelector?.(".model-fb-pop-foot");
    const cs = typeof getComputedStyle === "function" ? getComputedStyle(pop) : null;
    const padTop = cs ? (parseFloat(cs.paddingTop) || 0) : 12;
    const padBottom = cs ? (parseFloat(cs.paddingBottom) || 0) : 12;
    const borderTop = cs ? (parseFloat(cs.borderTopWidth) || 0) : 1;
    const borderBottom = cs ? (parseFloat(cs.borderBottomWidth) || 0) : 1;
    const rowGap = cs ? (parseFloat(cs.rowGap) || parseFloat(cs.gap) || 0) : 8;
    const boxFrame = Math.ceil(padTop + padBottom + borderTop + borderBottom + rowGap * 4);
    const fixedH = Math.ceil((bar?.offsetHeight || 34) + (head?.offsetHeight || 22) + (foot?.offsetHeight || 38) + boxFrame);
    return { fixedH, boxFrame };
  }
  function clampCatalogMaxHeight(pop, maxPopH) {
    const catalog = pop.querySelector?.("[data-fb-pop-catalog]");
    if (!catalog) return;
    const pinned = pop.querySelector?.("[data-fb-pop-pinned]");
    const { fixedH } = measurePopoverChrome(pop);
    const availForLists = Math.max(96, Math.floor(maxPopH - fixedH));
    const minCatTarget = Math.min(116, Math.max(72, Math.floor(availForLists * 0.58)));
    const pinnedMax = Math.max(44, Math.min(136, Math.floor(availForLists - minCatTarget), Math.floor(availForLists * 0.42)));
    if (pinned) pinned.style.maxHeight = `${pinnedMax}px`;
    const pinnedCs = pinned && typeof getComputedStyle === "function" ? getComputedStyle(pinned) : null;
    const pinnedBorder = pinnedCs ? Math.ceil((parseFloat(pinnedCs.borderTopWidth) || 0) + (parseFloat(pinnedCs.borderBottomWidth) || 0)) : 2;
    const pinnedH = pinned ? Math.min((pinned.scrollHeight || 0) + pinnedBorder, pinnedMax) : 0;
    const catMax = Math.max(48, Math.floor(availForLists - pinnedH));
    catalog.style.maxHeight = `${catMax}px`;
  }
  function getFbClipContainers(trigger, scrollTarget = null) {
    const containers = [];
    const inspBody = trigger?.closest?.(".model-insp-body");
    if (inspBody) containers.push(inspBody);
    if (scrollTarget
        && scrollTarget !== document
        && scrollTarget !== document.documentElement
        && scrollTarget !== document.body
        && scrollTarget !== inspBody
        && typeof scrollTarget.getBoundingClientRect === "function"
        && scrollTarget.contains?.(trigger)) {
      containers.push(scrollTarget);
    }
    return containers;
  }
  function isFbTriggerClippedOut(trigger, scrollTarget = null) {
    if (!trigger || !trigger.isConnected) return true;
    const tr = trigger.getBoundingClientRect?.();
    if (!tr || (tr.width <= 0 && tr.height <= 0)) return false;
    const vw = window.visualViewport?.width || window.innerWidth || 1280;
    const vh = window.visualViewport?.height || window.innerHeight || 800;
    const pad = 4;
    if (tr.bottom < -pad || tr.top > vh + pad || tr.right < -pad || tr.left > vw + pad) {
      return true;
    }
    for (const box of getFbClipContainers(trigger, scrollTarget)) {
      const cr = box.getBoundingClientRect?.();
      if (!cr || cr.width <= 0 || cr.height <= 0) continue;
      if (tr.bottom <= cr.top + pad || tr.top >= cr.bottom - pad
          || tr.right <= cr.left + pad || tr.left >= cr.right - pad) {
        return true;
      }
    }
    return false;
  }
  function positionFallbackPopover() {
    if (!fbPortal || !state?.fbPop || !root?.isConnected) return;
    const pop = fbPortal.querySelector?.("[data-fb-popover]");
    const trigger = findFbTriggerEl(state.fbPop.key);
    if (!pop || !trigger || !trigger.isConnected || isFbTriggerClippedOut(trigger)) {
      closeFallbackPopover(state, { restoreFocus: false, silent: true });
      return;
    }
    const vw = window.visualViewport?.width || window.innerWidth || 1280;
    const vh = window.visualViewport?.height || window.innerHeight || 800;
    const layoutVh = window.innerHeight || vh;
    const margin = 8, gap = 6, pipPad = 8;
    const rawTr = trigger.getBoundingClientRect();
    let tr = { left: rawTr.left, top: rawTr.top, right: rawTr.right, bottom: rawTr.bottom };
    const inspBody = trigger.closest?.(".model-insp-body");
    if (inspBody && (rawTr.width > 0 || rawTr.height > 0)) {
      const cr = inspBody.getBoundingClientRect?.();
      if (cr && cr.width > 0 && cr.height > 0) {
        const clampedLeft = Math.max(tr.left, cr.left);
        const clampedTop = Math.max(tr.top, cr.top);
        const clampedRight = Math.min(tr.right, cr.right);
        const clampedBottom = Math.min(tr.bottom, cr.bottom);
        if (clampedRight > clampedLeft && clampedBottom > clampedTop) {
          tr = { left: clampedLeft, top: clampedTop, right: clampedRight, bottom: clampedBottom };
        }
      }
    }
    const pip = getFloatingPipRect();
    const isSheet = vw <= 640;
    fbPortal.classList.toggle("is-sheet", isSheet);
    pop.classList.toggle("is-sheet", isSheet);
    if (isSheet) {
      pop.classList.remove("is-above");
      state.fbPop.placedSide = "";
      const sheetW = Math.max(240, vw - margin * 2);
      pop.style.width = `${sheetW}px`;
      pop.style.left = `${margin}px`;
      pop.style.right = "auto";
      let maxH = Math.min(Math.max(Math.round(vh * 0.72), Math.min(340, vh - margin * 2)), vh - margin * 2);
      let topPos = null;
      let bottomPos = margin;
      if (pip) {
        if (pip.top >= vh * 0.45 && (pip.top - pipPad - margin) >= 180) {
          bottomPos = Math.max(margin, Math.ceil(layoutVh - pip.top + pipPad));
          maxH = Math.min(maxH, Math.floor(pip.top - pipPad - margin));
        } else if ((vh - pip.bottom - pipPad - margin) >= 180) {
          topPos = Math.ceil(pip.bottom + pipPad);
          bottomPos = null;
          maxH = Math.min(maxH, Math.floor(vh - topPos - margin));
        } else {
          bottomPos = Math.max(margin, Math.ceil(layoutVh - pip.top + pipPad));
          maxH = Math.max(140, Math.floor(pip.top - pipPad - margin));
        }
      }
      pop.style.maxHeight = `${Math.max(140, maxH)}px`;
      if (topPos !== null) {
        pop.style.top = `${topPos}px`;
        pop.style.bottom = "auto";
      } else {
        pop.style.top = "auto";
        pop.style.bottom = `${bottomPos}px`;
      }
      clampCatalogMaxHeight(pop, Math.max(140, maxH));
      return;
    }
    const popW = Math.min(440, Math.max(280, vw - margin * 2));
    pop.style.width = `${popW}px`;
    pop.style.right = "auto";
    pop.style.bottom = "auto";
    const clampLeft = x => Math.max(margin, Math.min(x, vw - popW - margin));
    const prefLeft = clampLeft(tr.right >= popW + margin ? tr.right - popW : tr.left);
    const maxCap = Math.min(480, vh - margin * 2);
    clampCatalogMaxHeight(pop, maxCap);
    pop.style.maxHeight = `${maxCap}px`;
    const { fixedH } = measurePopoverChrome(pop);
    const pinnedEl = pop.querySelector?.("[data-fb-pop-pinned]");
    const pinnedBaseH = pinnedEl ? Math.min((pinnedEl.scrollHeight || 40) + 2, 80) : 40;
    const minUsablePopH = Math.min(maxCap, Math.max(280, fixedH + pinnedBaseH + 116));
    const naturalH = Math.min(maxCap, Math.max(220, pop.scrollHeight || 360));
    const evaluatePlacement = (side, leftVal) => {
      const lx = clampLeft(leftVal);
      if (side === "below") {
        let top = Math.max(margin, Math.round(tr.bottom + gap));
        let avail = Math.floor(vh - margin - top);
        if (pip && lx < pip.right + pipPad && (lx + popW) > pip.left - pipPad) {
          if (top < pip.bottom + pipPad && (top + Math.min(naturalH, Math.max(0, avail))) > pip.top - pipPad) {
            if (pip.top - pipPad > top + 120) avail = Math.min(avail, Math.floor(pip.top - pipPad - top));
            else avail = 0;
          }
        }
        const h = Math.min(naturalH, Math.max(0, avail));
        return { side, left: lx, top, anchorBottom: null, maxH: Math.max(0, avail), height: h, fits: avail >= naturalH };
      }
      let safeBottom = tr.top - gap;
      if (pip && lx < pip.right + pipPad && (lx + popW) > pip.left - pipPad) {
        const estTop = Math.max(margin, Math.round(safeBottom - Math.min(naturalH, Math.max(0, Math.floor(safeBottom - margin)))));
        if (estTop < pip.bottom + pipPad && safeBottom > pip.top - pipPad) {
          if (pip.top - pipPad > margin + 120) safeBottom = Math.min(safeBottom, pip.top - pipPad);
          else safeBottom = margin;
        }
      }
      const avail = Math.max(0, Math.floor(safeBottom - margin));
      const h = Math.min(naturalH, avail);
      const top = Math.max(margin, Math.round(safeBottom - h));
      return { side, left: lx, top, anchorBottom: Math.round(safeBottom), maxH: avail, height: h, fits: avail >= naturalH };
    };
    const placedSide = state.fbPop.placedSide;
    const sideOrder = placedSide === "above" ? ["above", "below"] : ["below", "above"];
    const candidates = [evaluatePlacement(sideOrder[0], prefLeft), evaluatePlacement(sideOrder[1], prefLeft)];
    if (pip) {
      const leftOfPip = pip.left - popW - pipPad;
      if (leftOfPip >= margin) {
        candidates.push(evaluatePlacement(sideOrder[0], leftOfPip));
        candidates.push(evaluatePlacement(sideOrder[1], leftOfPip));
      }
      const rightOfPip = pip.right + pipPad;
      if (rightOfPip + popW <= vw - margin) {
        candidates.push(evaluatePlacement(sideOrder[0], rightOfPip));
        candidates.push(evaluatePlacement(sideOrder[1], rightOfPip));
      }
    }
    let chosen = candidates.find(c => c.fits)
      || (placedSide ? candidates.find(c => c.side === placedSide && c.height >= minUsablePopH) : null)
      || candidates.reduce((best, cur) => (cur.height > best.height ? cur : best), candidates[0]);
    if (!chosen || chosen.height < minUsablePopH) {
      let safeLeft = prefLeft;
      if (pip && safeLeft < pip.right + pipPad && (safeLeft + popW) > pip.left - pipPad) {
        if (pip.left - popW - pipPad >= margin) safeLeft = clampLeft(pip.left - popW - pipPad);
        else if (pip.right + pipPad + popW <= vw - margin) safeLeft = clampLeft(pip.right + pipPad);
      }
      const overlapsPipX = Boolean(pip && safeLeft < pip.right + pipPad && (safeLeft + popW) > pip.left - pipPad);
      let safeMax = maxCap;
      let floatTop = margin;
      if (overlapsPipX) {
        const abovePip = Math.floor(pip.top - pipPad - margin);
        const belowPip = Math.floor(vh - margin - (pip.bottom + pipPad));
        if (abovePip >= belowPip) {
          safeMax = Math.max(140, Math.min(maxCap, abovePip));
          floatTop = margin;
        } else {
          safeMax = Math.max(140, Math.min(maxCap, belowPip));
          floatTop = Math.ceil(pip.bottom + pipPad);
        }
      } else {
        const estH = Math.min(naturalH, safeMax);
        const trigMid = (tr.top + tr.bottom) / 2;
        floatTop = Math.max(margin, Math.min(Math.round(trigMid - estH / 2), Math.round(vh - margin - estH)));
      }
      chosen = { side: "float", left: safeLeft, top: floatTop, anchorBottom: null, maxH: Math.min(maxCap, safeMax), height: Math.min(naturalH, safeMax) };
    }
    const finalMaxH = Math.max(140, Math.min(maxCap, chosen.maxH));
    const isAbove = chosen.side === "above";
    state.fbPop.placedSide = isAbove ? "above" : (chosen.side === "below" ? "below" : "");
    pop.classList.toggle("is-above", isAbove);
    let layoutLeft = Math.round(chosen.left);
    pop.style.left = `${layoutLeft}px`;
    pop.style.maxHeight = `${finalMaxH}px`;
    clampCatalogMaxHeight(pop, finalMaxH);
    if (isAbove) {
      const anchorBottom = Math.min(vh - margin, Math.max(margin + finalMaxH, Math.round(chosen.anchorBottom ?? (tr.top - gap))));
      pop.style.top = "auto";
      pop.style.bottom = `${Math.max(margin, Math.round(layoutVh - anchorBottom))}px`;
    } else {
      pop.style.bottom = "auto";
      const renderedH = Math.min(finalMaxH, Math.ceil(pop.offsetHeight || chosen.height));
      const finalTop = Math.max(margin, Math.min(Math.round(chosen.top), Math.round(vh - margin - renderedH)));
      pop.style.top = `${finalTop}px`;
    }
    if (pip) {
      const pr = pop.getBoundingClientRect?.();
      const resting = pr && pr.width > 0 && pr.height > 0
        ? { left: pr.left, top: pr.top, right: pr.right, bottom: pr.bottom }
        : { left: layoutLeft, top: margin, right: layoutLeft + popW, bottom: margin + finalMaxH };
      if (rectsOverlap(resting, pip, 2)) {
        if (pip.left - popW - pipPad >= margin) {
          layoutLeft = Math.round(pip.left - popW - pipPad);
          pop.style.left = `${layoutLeft}px`;
        } else if (pip.right + pipPad + popW <= vw - margin) {
          layoutLeft = Math.round(pip.right + pipPad);
          pop.style.left = `${layoutLeft}px`;
        } else if (pip.top - pipPad - margin >= 140) {
          const safeH = Math.min(finalMaxH, Math.floor(pip.top - pipPad - margin));
          pop.style.maxHeight = `${safeH}px`;
          clampCatalogMaxHeight(pop, safeH);
          pop.style.top = "auto";
          pop.style.bottom = `${Math.max(margin, Math.ceil(layoutVh - (pip.top - pipPad)))}px`;
        } else {
          const top2 = Math.ceil(pip.bottom + pipPad);
          const safeH = Math.max(140, Math.floor(vh - margin - top2));
          pop.style.bottom = "auto";
          pop.style.top = `${top2}px`;
          pop.style.maxHeight = `${safeH}px`;
          clampCatalogMaxHeight(pop, safeH);
        }
      }
    }
  }
  function scheduleFbPosition() {
    if (fbPosRaf) { cancelAnimationFrame(fbPosRaf); fbPosRaf = 0; }
    if (typeof requestAnimationFrame === "function") {
      fbPosRaf = requestAnimationFrame(() => {
        fbPosRaf = 0;
        positionFallbackPopover();
      });
    } else {
      positionFallbackPopover();
    }
  }
  function handleFbViewportChange(event) {
    if (!state?.fbPop || !fbPortal) return;
    if (event?.type === "scroll" && event.target && fbPortal.contains?.(event.target)) return;
    if (event?.type === "scroll") {
      const trigger = findFbTriggerEl(state.fbPop.key);
      if (trigger && isFbTriggerClippedOut(trigger, event.target)) {
        closeFallbackPopover(state, { restoreFocus: false });
        return;
      }
    }
    scheduleFbPosition();
  }
  function setFbViewportListeners(active) {
    if (typeof window === "undefined" || typeof window.addEventListener !== "function") return;
    if (active && !fbViewportListening) {
      window.addEventListener("resize", handleFbViewportChange, { passive: true });
      window.addEventListener("scroll", handleFbViewportChange, true);
      fbViewportListening = true;
    } else if (!active && fbViewportListening) {
      window.removeEventListener("resize", handleFbViewportChange);
      window.removeEventListener("scroll", handleFbViewportChange, true);
      fbViewportListening = false;
    }
  }
  function clearFbDropClasses() {
    fbPortal?.querySelectorAll?.(".is-dragging, .is-drop-before, .is-drop-after").forEach(el => {
      el.classList.remove("is-dragging", "is-drop-before", "is-drop-after");
    });
  }
  function handleFbPortalPointerDown(event) {
    if (!isPrimaryPointerEvent(event)) return;
    fbPointerDownInside = true;
    if (pointerResetTimer) { clearTimeout(pointerResetTimer); pointerResetTimer = null; }
    if (event.target?.closest?.(POINTER_DEFER_SELECTOR)) {
      deferChangeRender = true;
    }
    armPointerGuard();
  }
  function handleFbPortalClick(event) {
    handledInsideClicks.add(event);
    clearPointerTimers();
    const wasDeferred = deferredRenderPending;
    const seqBefore = renderSeq;
    deferChangeRender = false;
    deferredRenderPending = false;
    fbPointerDownInside = false;
    const s = state;
    if (!s || !s.fbPop || !root?.isConnected) return;
    const t = event.target;
    if (t.matches?.("[data-fb-backdrop]")) {
      closeFallbackPopover(s, { restoreFocus: true });
    } else if (t.closest?.("[data-fb-pop-close]")) {
      closeFallbackPopover(s, { restoreFocus: true });
    } else if (t.closest?.("[data-fb-pop-search-clear]")) {
      s.fbPop.query = "";
      s.fbPop.activeIndex = 0;
      const searchEl = fbPortal?.querySelector?.("[data-fb-pop-search]");
      if (searchEl) searchEl.value = "";
      patchFbPopoverInPlace(s);
      searchEl?.focus?.({ preventScroll: true });
    } else {
      const popToggle = t.closest?.("[data-fb-pop-toggle]");
      if (popToggle) {
        const viaKeyboard = event.detail === 0;
        const toggleId = popToggle.dataset.fbPopToggle;
        if (viaKeyboard && toggleId && s.fbPop) {
          const ctx = fbPopoverContext(s, s.fbPop.key);
          if (ctx && !ctx.disabled) {
            const { selectableIds } = fbPopoverSelectable(
              ctx.providers, ctx.primary, ctx.current, ctx.disabled, s.fbPop.source || "", s.fbPop.query || "",
            );
            const matchIdx = selectableIds.indexOf(toggleId);
            if (matchIdx >= 0) s.fbPop.activeIndex = matchIdx;
          }
        }
        fallbackChainInput(s, popToggle, "toggle", toggleId, s.fbPop.key, {
          fromPopover: true,
          preserveToggleFocus: viaKeyboard ? toggleId : "",
        });
      } else {
        const backupAction = t.closest?.("[data-fallback-chain-action]");
        if (backupAction) {
          fallbackChainInput(s, backupAction, backupAction.dataset.fallbackChainAction, backupAction.dataset.fallbackChainIndex, s.fbPop.key, { fromPopover: true });
        }
      }
    }
    if (wasDeferred && renderSeq === seqBefore && root?.isConnected && state === s) {
      render();
    }
  }
  function handleFbPortalInput(event) {
    const s = state;
    if (!s || !s.fbPop || !root?.isConnected) return;
    const target = event.target;
    if (target.matches?.("[data-fb-pop-search]")) {
      if (fbPopComposing) return;
      if (event.type === "change" && target.value === (s.fbPop.query || "")) return;
      s.fbPop.query = target.value;
      s.fbPop.activeIndex = 0;
      patchFbPopoverInPlace(s);
      return;
    }
    if (target.matches?.("[data-fb-pop-source]")) {
      if (event.type !== "change") return;
      s.fbPop.source = target.value;
      s.fbPop.activeIndex = 0;
      patchFbPopoverInPlace(s);
    }
  }
  function handleFbPortalCompositionStart(event) {
    if (event.target?.matches?.("[data-fb-pop-search]")) fbPopComposing = true;
  }
  function handleFbPortalCompositionEnd(event) {
    if (!event.target?.matches?.("[data-fb-pop-search]")) return;
    fbPopComposing = false;
    const s = state;
    if (!s || !s.fbPop) return;
    s.fbPop.query = event.target.value;
    s.fbPop.activeIndex = 0;
    patchFbPopoverInPlace(s);
  }
  function handleFbPortalDragStart(event) {
    const row = event.target?.closest?.(".model-fb-pop-sel-row[draggable='true']");
    if (!row) return;
    fbDragIndex = Number(row.dataset.fbPopSlot);
    if (!Number.isInteger(fbDragIndex) || fbDragIndex < 0) { fbDragIndex = -1; return; }
    row.classList.add("is-dragging");
    try {
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", String(fbDragIndex));
    } catch {}
  }
  function handleFbPortalDragOver(event) {
    if (fbDragIndex < 0) return;
    const row = event.target?.closest?.(".model-fb-pop-sel-row");
    if (!row) return;
    event.preventDefault();
    try { event.dataTransfer.dropEffect = "move"; } catch {}
    const rect = row.getBoundingClientRect();
    const after = (event.clientY - rect.top) > rect.height / 2;
    fbPortal?.querySelectorAll?.(".is-drop-before, .is-drop-after").forEach(el => {
      if (el !== row) el.classList.remove("is-drop-before", "is-drop-after");
    });
    row.classList.toggle("is-drop-before", !after);
    row.classList.toggle("is-drop-after", after);
  }
  function handleFbPortalDragLeave(event) {
    const row = event.target?.closest?.(".model-fb-pop-sel-row");
    if (row && !row.contains(event.relatedTarget)) {
      row.classList.remove("is-drop-before", "is-drop-after");
    }
  }
  function handleFbPortalDrop(event) {
    if (fbDragIndex < 0) return;
    const row = event.target?.closest?.(".model-fb-pop-sel-row");
    const from = fbDragIndex;
    fbDragIndex = -1;
    clearFbDropClasses();
    if (!row || !state?.fbPop) return;
    event.preventDefault();
    const rawTarget = Number(row.dataset.fbPopSlot);
    if (!Number.isInteger(rawTarget) || rawTarget < 0) return;
    const rect = row.getBoundingClientRect();
    const after = (event.clientY - rect.top) > rect.height / 2;
    let to = after ? rawTarget + 1 : rawTarget;
    if (from < to) to -= 1;
    if (to !== from) {
      fallbackChainInput(state, null, "move", { from, to }, state.fbPop.key, { fromPopover: true });
    }
  }
  function handleFbPortalDragEnd() {
    fbDragIndex = -1;
    clearFbDropClasses();
  }
  function ensureFbPortal() {
    if (!useLiveDom() || typeof document === "undefined" || !document.body) return null;
    if (fbPortal && fbPortal.isConnected) return fbPortal;
    fbPortal = document.createElement("div");
    fbPortal.className = "model-fb-portal";
    fbPortal.setAttribute("data-model-fb-portal", "");
    fbPortal.setAttribute("aria-hidden", "true");
    fbPortal.addEventListener("pointerdown", handleFbPortalPointerDown);
    fbPortal.addEventListener("click", handleFbPortalClick);
    fbPortal.addEventListener("input", handleFbPortalInput);
    fbPortal.addEventListener("change", handleFbPortalInput);
    fbPortal.addEventListener("compositionstart", handleFbPortalCompositionStart);
    fbPortal.addEventListener("compositionend", handleFbPortalCompositionEnd);
    fbPortal.addEventListener("dragstart", handleFbPortalDragStart);
    fbPortal.addEventListener("dragover", handleFbPortalDragOver);
    fbPortal.addEventListener("dragleave", handleFbPortalDragLeave);
    fbPortal.addEventListener("drop", handleFbPortalDrop);
    fbPortal.addEventListener("dragend", handleFbPortalDragEnd);
    document.body.appendChild(fbPortal);
    return fbPortal;
  }
  function destroyFbPortal() {
    if (fbPosRaf) { cancelAnimationFrame(fbPosRaf); fbPosRaf = 0; }
    setFbViewportListeners(false);
    fbPopComposing = false;
    fbPointerDownInside = false;
    fbDragIndex = -1;
    if (fbPortal) {
      fbPortal.removeEventListener("pointerdown", handleFbPortalPointerDown);
      fbPortal.removeEventListener("click", handleFbPortalClick);
      fbPortal.removeEventListener("input", handleFbPortalInput);
      fbPortal.removeEventListener("change", handleFbPortalInput);
      fbPortal.removeEventListener("compositionstart", handleFbPortalCompositionStart);
      fbPortal.removeEventListener("compositionend", handleFbPortalCompositionEnd);
      fbPortal.removeEventListener("dragstart", handleFbPortalDragStart);
      fbPortal.removeEventListener("dragover", handleFbPortalDragOver);
      fbPortal.removeEventListener("dragleave", handleFbPortalDragLeave);
      fbPortal.removeEventListener("drop", handleFbPortalDrop);
      fbPortal.removeEventListener("dragend", handleFbPortalDragEnd);
      fbPortal.remove?.();
      fbPortal = null;
    }
  }
  function syncFbActiveOptionInPlace(s, { focusOption = false } = {}) {
    if (!useLiveDom() || !fbPortal || !s?.fbPop) return false;
    const pop = fbPortal.querySelector?.("[data-fb-popover]");
    if (!pop) return false;
    const prev = pop.querySelector?.('[data-fb-pop-active="true"]');
    if (prev) {
      prev.classList.remove("is-active");
      prev.removeAttribute("data-fb-pop-active");
    }
    const idx = Number.isInteger(s.fbPop.activeIndex) ? s.fbPop.activeIndex : -1;
    const next = idx >= 0 ? pop.querySelector?.(`#fb-pop-opt-${idx}`) : null;
    const searchEl = pop.querySelector?.("[data-fb-pop-search]");
    if (next) {
      next.classList.add("is-active");
      next.setAttribute("data-fb-pop-active", "true");
      if (searchEl) searchEl.setAttribute("aria-activedescendant", next.id);
      next.scrollIntoView?.({ block: "nearest" });
      if (focusOption) next.focus?.({ preventScroll: true });
    } else if (searchEl) {
      searchEl.removeAttribute("aria-activedescendant");
    }
    return true;
  }
  function patchFbPopoverInPlace(s) {
    if (!useLiveDom() || !fbPortal || !s?.fbPop) return false;
    const pop = fbPortal.querySelector?.(`[data-fb-popover="${cssEscape(s.fbPop.key)}"]`);
    if (!pop) return false;
    const ctx = fbPopoverContext(s, s.fbPop.key);
    if (!ctx || ctx.disabled) {
      closeFallbackPopover(s, { restoreFocus: false });
      return true;
    }
    const meta = fbPopoverStateMeta(s, ctx.providers, ctx.primary, ctx.current, ctx.disabled);
    const catalog = pop.querySelector?.("[data-fb-pop-catalog]");
    const pinned = pop.querySelector?.("[data-fb-pop-pinned]");
    const prevCatScroll = catalog?.scrollTop || 0;
    const prevPinScroll = pinned?.scrollTop || 0;
    const head = pop.querySelector?.("[data-fb-pop-selected-head]");
    if (head) {
      const limitReached = ctx.current.length >= MAX_FALLBACK_CHAIN;
      head.innerHTML = `<span>已选顺位 <b>${ctx.current.length} / ${MAX_FALLBACK_CHAIN}</b>${limitReached ? '<em class="model-fb-pop-limit-note"> · 已达上限</em>' : ""}</span>${ctx.current.length ? '<button type="button" class="model-fb-pop-clear" data-fallback-chain-action="clear" data-fallback-chain-index="-1">清空全部</button>' : ""}`;
    }
    if (pinned) {
      pinned.innerHTML = fbPinnedRowsHtml(ctx.current, ctx.providers, ctx.disabled);
      pinned.scrollTop = prevPinScroll;
    }
    if (catalog) {
      catalog.innerHTML = fbCatalogGroupsHtml(
        meta.grouped, meta.sources, ctx.current, ctx.primary, ctx.disabled, meta.selectableIds, meta.activeProviderId, meta.query,
      );
      catalog.scrollTop = prevCatScroll;
    }
    const footCount = pop.querySelector?.("[data-fb-pop-foot-count]");
    if (footCount) footCount.textContent = `共 ${meta.filtered.length} / ${ctx.providers.length} 个可用提供方`;
    const clearBtn = pop.querySelector?.("[data-fb-pop-search-clear]");
    if (clearBtn) clearBtn.classList.toggle("is-hidden", !meta.query);
    const searchEl = pop.querySelector?.("[data-fb-pop-search]");
    if (searchEl) {
      if (meta.activeDomId) searchEl.setAttribute("aria-activedescendant", meta.activeDomId);
      else searchEl.removeAttribute("aria-activedescendant");
    }
    positionFallbackPopover();
    if (pinned) pinned.scrollTop = prevPinScroll;
    if (catalog) catalog.scrollTop = prevCatScroll;
    return true;
  }
  function syncGlobalCardActionsInPlace(s) {
    if (!root || !s?.status) return;
    const card = root.querySelector?.(".model-global-card");
    if (!card) return;
    const g = globalDefaultsInfo(s);
    const dirtyGlobal = globalDefaultsDirty(s);
    const locked = s.globalBusy || s.loading || s.denied;
    const resetBtn = card.querySelector?.("[data-global-default-reset]");
    const saveBtn = card.querySelector?.("[data-global-default-save]");
    if (resetBtn) resetBtn.disabled = locked || !dirtyGlobal;
    if (saveBtn) saveBtn.disabled = locked || !dirtyGlobal;
    const badgeHost = card.querySelector?.(".model-eb .st");
    if (badgeHost) {
      badgeHost.innerHTML = s.globalRestartRequired
        ? '<span class="model-tag a">已保存 · 重启插件后完全生效</span>'
        : dirtyGlobal
          ? '<span class="model-tag a">有未保存改动</span>'
          : g.editable
            ? '<span class="model-tag g">全局同步</span>'
            : '<span class="model-tag n">只读预览</span>';
    }
  }
  function patchFallbackPickerSummaryInPlace(s, scope) {
    if (!useLiveDom() || !root) return false;
    const picker = findFbPickerEl(scope);
    const ctx = fbPopoverContext(s, scope);
    if (!picker || !ctx) return false;
    const { summaryText, dotColor } = fbSummaryMeta(scope, ctx.current, ctx.providers);
    const trigger = picker.querySelector?.(".model-fb-trigger");
    if (trigger) {
      trigger.classList.toggle("has-items", ctx.current.length > 0);
      const dot = trigger.querySelector?.(".model-fb-dot");
      if (dot) dot.style.background = dotColor;
      const text = trigger.querySelector?.(".model-fb-trigger-text");
      if (text) { text.textContent = summaryText; text.title = summaryText; }
    }
    const existingRail = picker.querySelector?.("[data-fb-rail], .model-fb-rail");
    const nextRailHtml = fbChipRailHtml({ scope, current: ctx.current, providers: ctx.providers, disabled: ctx.disabled, inline: ctx.inline });
    if (nextRailHtml) {
      const tpl = document.createElement("div");
      tpl.innerHTML = nextRailHtml;
      const nextRail = tpl.firstElementChild;
      if (existingRail) existingRail.replaceWith(nextRail);
      else picker.appendChild(nextRail);
    } else if (existingRail) {
      existingRail.remove();
    }
    if (scope === "global") {
      syncGlobalCardActionsInPlace(s);
    } else if (ctx.kind) {
      syncInput(ctx.kind);
      syncPolicySaveButton(s, ctx.kind);
      const preview = wsDrawer?.querySelector?.(".model-insp-route-preview .model-mono");
      if (preview && s.expanded === ctx.kind) {
        preview.textContent = [ctx.primary || "未设置", ...ctx.current].join(" → ");
      }
      if (scope.startsWith("refusal:")) {
        const refTag = root.querySelector?.(".model-pol-card .model-st2 .model-tag");
        if (refTag) {
          const hasFb = ctx.current.length > 0;
          refTag.className = `model-tag ${hasFb ? "g" : "a"}`;
          refTag.textContent = hasFb ? "已启用" : "已开启 · 没有备用链路";
        }
      }
    }
    return true;
  }
  function syncFbPortal(s, { focusSearch = false, forceRebuild = false } = {}) {
    if (!useLiveDom()) return false;
    if (!s || !s.fbPop || s.tab !== "fn" || !root?.isConnected) {
      setFbViewportListeners(false);
      if (fbPosRaf) { cancelAnimationFrame(fbPosRaf); fbPosRaf = 0; }
      if (fbPortal) {
        fbPortal.innerHTML = "";
        fbPortal.classList.remove("is-open", "is-sheet");
        fbPortal.setAttribute("aria-hidden", "true");
      }
      syncAllFbTriggersClosed();
      return true;
    }
    const scope = s.fbPop.key;
    const ctx = fbPopoverContext(s, scope);
    const trigger = findFbTriggerEl(scope);
    if (!ctx || ctx.disabled || !trigger) {
      s.fbPop = null;
      return syncFbPortal(s);
    }
    syncAllFbTriggersClosed(scope);
    syncFbTriggerOpenState(scope, true);
    const portal = ensureFbPortal();
    if (!portal) return false;
    const existing = portal.querySelector?.(`[data-fb-popover="${cssEscape(scope)}"]`);
    if (existing && !forceRebuild) {
      patchFbPopoverInPlace(s);
      if (focusSearch) portal.querySelector?.("[data-fb-pop-search]")?.focus?.({ preventScroll: true });
      return true;
    }
    portal.innerHTML = `<div class="model-fb-backdrop" data-fb-backdrop aria-hidden="true"></div>${fbPopoverShellHtml(s, { ...ctx, portal: true })}`;
    portal.classList.add("is-open");
    portal.setAttribute("aria-hidden", "false");
    setFbViewportListeners(true);
    positionFallbackPopover();
    scheduleFbPosition();
    if (focusSearch) portal.querySelector?.("[data-fb-pop-search]")?.focus?.({ preventScroll: true });
    return true;
  }
  function openFallbackPopover(s, scope, { mode = "toggle" } = {}) {
    if (!s || !scope) return;
    const ctx = fbPopoverContext(s, scope);
    if (!ctx || ctx.disabled) return;
    if (s.fbPop?.key === scope) {
      if (mode === "ensure") {
        const searchEl = (useLiveDom() ? fbPortal : root)?.querySelector?.("[data-fb-pop-search]");
        if (searchEl) {
          searchEl.focus?.({ preventScroll: true });
          if (!isReducedMotion()) {
            searchEl.classList.remove("is-focus-pulse");
            void searchEl.offsetWidth;
            searchEl.classList.add("is-focus-pulse");
          }
        }
        return;
      }
      closeFallbackPopover(s, { restoreFocus: true });
      return;
    }
    s.fbPop = { key: scope, query: "", source: "", activeIndex: 0, placedSide: "" };
    if (useLiveDom()) {
      syncFbPortal(s, { focusSearch: true, forceRebuild: true });
    } else {
      render();
      root.querySelector?.("[data-fb-pop-search]")?.focus?.();
    }
  }
  function closeFallbackPopover(s, { restoreFocus = false, silent = false } = {}) {
    if (!s || !s.fbPop) return;
    const prevKey = s.fbPop.key || "";
    s.fbPop = null;
    fbPopComposing = false;
    if (useLiveDom()) {
      syncFbPortal(s);
    } else if (!silent) {
      render();
    }
    if (restoreFocus && prevKey) {
      (findFbTriggerEl(prevKey) || root?.querySelector?.(`[data-fb-pop-open="${cssEscape(prevKey)}"]`))?.focus?.({ preventScroll: true });
    }
  }
  function fallbackChainInput(s, target, action, value, explicitScope = "", options = {}) {
    const container = target?.closest?.("[data-fallback-chain]");
    const scope = explicitScope || container?.dataset?.fallbackChain || "";
    if (!scope || s.busy || s.loading || s.denied) return;
    const global = scope === "global";
    const kind = global ? "" : scope.slice(scope.indexOf(":") + 1);
    const task = kind ? taskOf(s, kind) : null, draft = task && s.drafts.get(kind);
    if (global ? s.globalBusy || !s.globalDraft : !draft || draft.pending) return;
    const primary = global ? s.globalDraft.provider_id : providerFor(task, draft);
    const current = routeBackups(global ? s.globalDraft.fallback_provider_id : effective(task, draft, "fallback"), primary);
    let focusIndex = Number(value);
    if (action === "toggle") {
      if (!value || value === primary) return;
      const existing = current.indexOf(value);
      if (existing >= 0) current.splice(existing, 1);
      else if (current.length < MAX_FALLBACK_CHAIN) current.push(value);
      else return;
    } else if (action === "add") {
      if (!value || value === primary || current.includes(value) || current.length >= MAX_FALLBACK_CHAIN) return;
      current.push(value);
    } else if (action === "clear") {
      current.length = 0;
    } else if (action === "move" && value && Number.isInteger(value.from) && Number.isInteger(value.to)) {
      if (value.from < 0 || value.from >= current.length || value.to < 0 || value.to >= current.length || value.from === value.to) return;
      const [moved] = current.splice(value.from, 1);
      current.splice(value.to, 0, moved);
      focusIndex = value.to;
    } else if (focusIndex >= 0 && focusIndex < current.length) {
      if (action === "remove") current.splice(focusIndex, 1);
      else {
        const next = focusIndex + (action === "up" ? -1 : 1);
        if (next < 0 || next >= current.length) return;
        [current[focusIndex], current[next]] = [current[next], current[focusIndex]];
        focusIndex = next;
      }
    } else return;
    const encoded = current.join("\n");
    let adjusted = null;
    if (global) {
      s.globalDraft.fallback_provider_id = encoded;
      s.globalNotice = ""; s.globalBad = false;
    } else {
      draft.values.fallback = encoded;
      draft.inherited.fallback = false;
      draft.chosen.fallback = true;
      draft.touched = true;
      adjusted = fitLimit(s, task, draft);
      if (adjusted) { s.notice = limitNotice(task, draft, adjusted); s.bad = false; }
    }
    if (useLiveDom() && !adjusted && patchFallbackPickerSummaryInPlace(s, scope)) {
      const popOpenSame = s.fbPop?.key === scope;
      if (popOpenSame) patchFbPopoverInPlace(s);
      if (options.fromKeyboard) {
        fbPortal?.querySelector?.("[data-fb-pop-search]")?.focus?.({ preventScroll: true });
      } else if (options.preserveToggleFocus && popOpenSame && fbPortal) {
        const focusedOpt = fbPortal.querySelector?.(`[data-fb-pop-toggle="${cssEscape(options.preserveToggleFocus)}"]:not([disabled])`);
        (focusedOpt || fbPortal.querySelector?.("[data-fb-pop-search]"))?.focus?.({ preventScroll: true });
      } else if (options.fromPopover && popOpenSame && fbPortal) {
        if (action === "up" || action === "down" || action === "remove") {
          const ordered = fbPortal.querySelector?.(`[data-fallback-chain-action="${action}"][data-fallback-chain-index="${focusIndex}"]:not([disabled])`);
          const alt = fbPortal.querySelector?.(`[data-fallback-chain-index="${focusIndex}"]:not([disabled])`);
          (ordered || alt || fbPortal.querySelector?.("[data-fb-pop-search]"))?.focus?.({ preventScroll: true });
        } else if (action === "clear") {
          fbPortal.querySelector?.("[data-fb-pop-search]")?.focus?.({ preventScroll: true });
        }
      } else if (!options.fromPopover) {
        const next = findFbPickerEl(scope);
        const ordered = next?.querySelector?.(`[data-fallback-chain-action="${action}"][data-fallback-chain-index="${focusIndex}"]:not([disabled])`);
        const alt = next?.querySelector?.(`[data-fallback-chain-index="${focusIndex}"]:not([disabled])`);
        (ordered || alt || next?.querySelector?.("[data-fb-pop-open], [data-fallback-add]"))?.focus?.({ preventScroll: true });
      }
      return;
    }
    render();
    const next = root.querySelector(`[data-fallback-chain="${scope}"]`);
    const ordered = next?.querySelector(`[data-fallback-chain-action="${action}"][data-fallback-chain-index="${focusIndex}"]:not([disabled])`);
    const alternative = next?.querySelector(`[data-fallback-chain-index="${focusIndex}"]:not([disabled])`);
    (ordered || alternative || next?.querySelector("[data-fb-pop-search], [data-fb-pop-open], [data-fallback-add]"))?.focus();
  }
  function followMatrixPanel(s, locked) {
    if (!s.followMatrixOpen) return "";
    const grouped = taskGroups(s)
      .map(([group, items]) => [group, items.map(([kind]) => taskOf(s, kind)).filter(t => t && !coreReply(t))])
      .filter(([, list]) => list.length > 0);
    if (!grouped.length) return "";
    const { toFollow, toPin } = followMatrixChanges(s);
    const diffCount = toFollow.length + toPin.length;
    const groupsHtml = grouped.map(([group, list]) => {
      const checkedCount = list.filter(task => followMatrixChoice(s, task)).length;
      const followable = list.filter(task => {
        const draft = s.drafts.get(task.kind);
        return draft && !draft.pending && !draft.stale && (!unfollowableParent(s, task) || followMatrixChoice(s, task));
      });
      const allChecked = list.length > 0 && checkedCount === list.length;
      const itemsHtml = list.map(task => {
        const draft = s.drafts.get(task.kind);
        const info = taskName(task.kind);
        const checked = followMatrixChoice(s, task);
        const blocked = unfollowableParent(s, task);
        const main = providerFor(task, draft);
        const hasCustomExtra = draft
          ? taskFields(task).some(name => name !== "provider" && name !== "fallback" && !draft.inherited[name])
          : taskFields(task).some(name => name !== "provider" && name !== "fallback" && ownsField(task, name));
        const itemDisabled = locked || !draft || draft.pending || draft.stale || (Boolean(blocked) && !checked);
        const routeHint = blocked && !checked
          ? "上级不可用"
          : checked
            ? `跟随上级${main ? ` · ${main}` : ""}`
            : `单独固定${main ? ` · ${main}` : ""}`;
        return `<label class="model-follow-item${checked ? " is-following" : " is-pinned"}${blocked && !checked ? " is-blocked" : ""}">
          <input type="checkbox" data-follow-task="${esc(task.kind)}" ${checked ? "checked" : ""} ${itemDisabled ? "disabled" : ""}>
          <span class="model-follow-copy">
            <b>${esc(info.label)}</b>
            <small>${esc(routeHint)}${hasCustomExtra ? " · 保留自定义参数" : ""}</small>
          </span>
        </label>`;
      }).join("");
      return `<div class="model-follow-group" data-follow-group="${esc(group)}">
        <div class="model-follow-ghead">
          <label class="model-follow-gall"><input type="checkbox" data-follow-group-all="${esc(group)}" ${allChecked ? "checked" : ""} ${locked || !followable.length ? "disabled" : ""}><b>${esc(group)}</b></label>
          <span class="model-follow-gcount">${checkedCount} / ${list.length} 项跟随</span>
        </div>
        <div class="model-follow-grid">${itemsHtml}</div>
      </div>`;
    }).join("");
    const diffSummary = diffCount
      ? `待调整 ${diffCount} 项（${[toFollow.length ? `${toFollow.length} 项改为跟随上级` : "", toPin.length ? `${toPin.length} 项保持单独固定` : ""].filter(Boolean).join(" · ")}）`
      : "当前勾选与已生效路由一致";
    return `<div class="model-follow-matrix" role="region" aria-label="选择跟随任务">
      <div class="model-follow-head">
        <div class="model-grow">
          <b>选择哪些任务默认跟随「陪伴通用模型」</b>
          <p>勾选的任务主/备模型将始终随通用模型联动；取消勾选则固定为当前模型。应用仅调整主/备路由，绝不覆盖自定义提示词、超时、输出上限或替换规则。</p>
        </div>
        <div class="model-follow-quick">
          <button type="button" class="button small" data-follow-matrix-all="1" ${locked ? "disabled" : ""}>全部勾选</button>
          <button type="button" class="button small" data-follow-matrix-all="0" ${locked ? "disabled" : ""}>全部取消</button>
        </div>
      </div>
      <div class="model-follow-groups">${groupsHtml}</div>
      <div class="model-follow-foot">
        <span class="model-follow-diff">${esc(diffSummary)}</span>
        <div class="model-follow-foot-actions">
          <button type="button" class="button small" data-follow-matrix-cancel ${locked ? "disabled" : ""}>收起</button>
          <button type="button" class="button small primary" data-follow-matrix-apply ${locked || !diffCount ? "disabled" : ""}>${s.busy ? "应用中…" : "应用并保存"}</button>
        </div>
      </div>
    </div>`;
  }
  function globalDefaultsCard(s) {
    if (!s.status) return "";
    const g = globalDefaultsInfo(s);
    const providers = (s.status.providers || []).filter(p => (p.capabilities || []).includes("text"));
    const draft = s.globalDraft || makeGlobalDraft(g);
    const dirtyGlobal = globalDefaultsDirty(s);
    const effPrimary = draft.provider_id || g.effective_provider_id;
    const chain = supportsFallbackChain(s);
    const hardCollide = !chain && !!draft.provider_id && draft.fallback_provider_id === draft.provider_id;
    const softCollide = !draft.provider_id && !!effPrimary && fallbackList(draft.fallback_provider_id).includes(effPrimary);
    const locked = s.globalBusy || s.loading || s.denied;
    const taskLocked = s.busy || s.loading || s.denied;
    const stats = followStats(s);
    const providerOpt = (selectedId, emptyLabel) => [
      `<option value="" ${!selectedId ? "selected" : ""}>${esc(emptyLabel)}</option>`,
      ...providers.map(p => `<option value="${esc(p.id)}" ${selectedId === p.id ? "selected" : ""}>${esc(providerLabel(p))}</option>`),
      ...(selectedId && !providers.some(p => p.id === selectedId)
        ? [`<option value="${esc(selectedId)}" selected>${esc(selectedId)} · 当前未加载</option>`] : []),
    ].join("");
    const statusBadge = s.globalRestartRequired
      ? '<span class="model-tag a">已保存 · 重启插件后完全生效</span>'
      : dirtyGlobal
        ? '<span class="model-tag a">有未保存改动</span>'
        : g.editable
          ? '<span class="model-tag g">全局同步</span>'
          : '<span class="model-tag n">只读预览</span>';
    return `<section class="model-global-card" aria-label="陪伴通用模型全局默认">
      <div class="model-global-head">
        <div class="model-grow">
          <div class="model-eb">全局默认 · 陪伴通用模型<span class="st">${statusBadge}</span></div>
          <h3>陪伴通用模型（全局默认）</h3>
          <p class="model-global-desc">所有保持「跟随上级」且角色/会话层未单独覆写的任务，都会自动走这里配置的主模型与备用模型；保存会同步写入插件全局配置。</p>
        </div>
        ${g.editable ? `<div class="model-global-actions">
          <button type="button" class="button small" data-global-default-reset ${locked || !dirtyGlobal ? "disabled" : ""}>重置</button>
          <button type="button" class="button small primary" data-global-default-save ${locked || !dirtyGlobal || hardCollide ? "disabled" : ""}>${s.globalBusy ? "保存中…" : "保存全局默认"}</button>
        </div>` : `<div class="model-global-actions"><button type="button" class="button small" data-go="manage" data-manage="host">账号与会话 ↗</button></div>`}
      </div>
      ${g.editable ? `<div class="model-global-grid">
        <label class="model-fd"><span class="model-cap">全局主模型提供方 <em>留空则始终跟随 AstrBot 当前对话模型</em></span>
          <span class="model-msel"><i style="background:${pillColor(effPrimary)}"></i><select data-global-default-field="provider_id" aria-label="全局主模型提供方" ${locked ? "disabled" : ""}>${providerOpt(draft.provider_id, g.effective_provider_id ? `始终跟随上级（AstrBot 当前模型：${g.effective_provider_id}）` : "始终跟随上级（AstrBot 当前模型）")}</select></span></label>
        ${chain ? `<div class="model-fd"><label class="model-cap" for="global-fallback-add">全局备用模型 <em>按从上到下的顺序尝试</em></label>
          ${fallbackEditor({scope:"global", value:draft.fallback_provider_id, providers, primary:draft.provider_id, disabled:locked, id:"global-fallback-add"})}</div>`
          : `<label class="model-fd"><span class="model-cap">全局备用模型提供方 <em>主模型失败、超时或拒答时的兜底链路</em></span>
          <span class="model-msel"><i style="background:${pillColor(draft.fallback_provider_id)}"></i><select data-global-default-field="fallback_provider_id" aria-label="全局备用模型提供方" ${locked ? "disabled" : ""}>${providerOpt(draft.fallback_provider_id, "不使用全局备用模型")}</select></span></label>`}
      </div>` : `<div class="model-global-readonly">
        <span class="model-global-ro-item"><i>主模型</i>${providerPill(g.effective_provider_id, "跟随 AstrBot 当前模型", s.hoverProvider)}</span>
        <span class="model-rrow-arrow" aria-hidden="true">→</span>
        <span class="model-global-ro-item"><i>备用模型</i>${fallbackPills(g.effective_fallback_provider_id, g.effective_provider_id, "无全局备用", s.hoverProvider)}</span>
      </div>`}
      ${stats.total ? `<div class="model-global-follow-bar" data-follow-summary>
        <span class="model-global-follow-stat">已跟随通用模型 <b>${stats.following} / ${stats.total}</b> 项 · 单独固定 <b>${stats.pinned}</b> 项</span>
        <div class="model-global-follow-actions">
          <button type="button" class="button small" data-follow-matrix-toggle aria-expanded="${!!s.followMatrixOpen}" ${taskLocked ? "disabled" : ""}>${s.followMatrixOpen ? "收起跟随任务" : "选择跟随任务"}</button>
          <button type="button" class="button small" data-global-follow-all ${taskLocked || stats.pinned === 0 ? "disabled" : ""} title="仅把所有单独固定路由的任务改回主/备跟随上级，保留自定义提示词与参数">一键全部主备跟随上级</button>
        </div>
      </div>` : ""}
      ${followMatrixPanel(s, taskLocked)}
      ${hardCollide ? '<div class="model-alert" role="alert">全局备用模型不能与全局主模型相同，请更换备用模型或选择「不使用全局备用模型」。</div>' : ""}
      ${softCollide ? '<div class="model-alert" role="alert">所选全局备用模型与当前生效的主模型相同，建议选择其他模型作为备用。</div>' : ""}
      ${s.globalNotice ? `<div class="model-notice ${s.globalBad ? "error" : ""}" role="status">${esc(s.globalNotice)}</div>` : ""}
    </section>`;
  }
  /* 滑动条与数字框是同一个值的两个入口：拖的时候只改草稿并镜像到另一个，
     不整页重绘——否则拖动过程中元素被替换，手指会掉出滑块。 */
  function syncTemperatureInputs(s) {
    const draft = s?.globalDraft;
    if (!draft) return;
    const text = draft.conversation_temperature == null ? "" : String(draft.conversation_temperature);
    const numeric = temperatureDraft(text);
    const range = root?.querySelector?.("[data-temp-range]");
    const number = root?.querySelector?.('[data-global-default-field="conversation_temperature"]');
    if (range && numeric !== null && String(range.value) !== String(numeric)) range.value = String(numeric);
    if (number && number.value !== text) number.value = text;
  }
  /* 温度是进阶旋钮：单独一张卡片，开关在左，说明在下。
     默认全部关闭——不填就等于完全不碰 Provider 的温度。 */
  function temperatureCard(s) {
    if (!s.status) return "";
    const g = globalDefaultsInfo(s);
    const draft = s.globalDraft || makeGlobalDraft(g);
    const locked = s.globalBusy || s.loading || s.denied;
    const dirty = temperatureDirty(s);
    const value = draft.conversation_temperature == null ? "" : String(draft.conversation_temperature);
    const lockedOn = Boolean(draft.background_temperature_locked);
    const summary = lockedOn ? "后台任务固定 temperature=0" : "后台任务不写温度，沿用 Provider 默认";
    const conversation = temperatureDraft(value) === null
      ? "对话不写温度，沿用 Provider 默认" : `对话按 ${temperatureDraft(value)} 发送`;
    return `<section class="model-global-card model-temp-card" aria-label="模型温度高级设置">
      <div class="model-global-head">
        <div class="model-grow">
          <div class="model-eb">高级设置 · 温度<span class="st">${dirty
            ? '<span class="model-tag a">有未保存改动</span>'
            : '<span class="model-tag g">跟随 Provider 默认</span>'}</span></div>
          <h3>温度</h3>
          <p class="model-global-desc">温度决定模型输出的随机程度：越低越稳定、越可复现，越高越发散。
          这台实例当前：${esc(summary)}，${esc(conversation)}。</p>
        </div>
        ${g.editable ? `<div class="model-global-actions">
          <button type="button" class="button small" data-temp-reset ${locked || !dirty ? "disabled" : ""}>重置</button>
          <button type="button" class="button small primary" data-temp-save ${locked || !dirty ? "disabled" : ""}>${s.globalBusy ? "保存中…" : "保存温度"}</button>
        </div>` : ""}
      </div>
      ${g.editable ? `<div class="model-temp-list">
        <div class="model-temp-line"><label class="model-switch"><input type="checkbox"
          data-global-default-field="background_temperature_locked" aria-label="后台任务温度锁 0"
          ${lockedOn ? "checked" : ""} ${locked ? "disabled" : ""}><i></i></label>
          <span class="model-cap">后台任务温度锁 0 <em>开启后，记忆总结、日程规划与 JSON 抽取等任务固定使用 temperature=0。日记、主动消息和角色状态等创作任务沿用模型默认温度。默认关闭。</em></span></div>
        <div class="model-temp-line"><label class="model-switch"><input type="checkbox"
          data-conversation-temperature-switch aria-label="启用对话温度"
          ${temperatureDraft(value) === null ? "" : "checked"} ${locked ? "disabled" : ""}><i></i></label>
          <div class="model-temp-body">
            <span class="model-cap">对话温度 <em>只作用于对话回复。</em></span>
            <div class="model-laya-slider-row">
              <div class="model-laya-range-wrap">
                <input type="range" class="model-laya-range" min="0" max="2" step="0.05" data-temp-range
                  aria-label="对话温度滑动条" value="${esc(value === "" ? "0.75" : value)}"
                  ${locked || temperatureDraft(value) === null ? "disabled" : ""}>
                <div class="model-laya-range-scale" aria-hidden="true"><span>0 更稳定</span>
                  <span class="is-rec">0.6–0.9 推荐</span><span>2 更发散</span></div>
              </div>
              <span class="model-unit"><input type="number" step="any" min="0" max="2"
                data-global-default-field="conversation_temperature" aria-label="对话温度数值"
                value="${esc(value)}" placeholder="0.75"
                ${locked || temperatureDraft(value) === null ? "disabled" : ""}></span>
            </div>
          </div></div>
      </div>` : `<div class="model-global-readonly">
        <span class="model-global-ro-item"><i>后台任务温度锁 0</i><span class="model-global-ro-val">${lockedOn ? "已开启" : "已关闭"}</span></span>
        <span class="model-global-ro-item"><i>对话温度</i><span class="model-global-ro-val">${temperatureDraft(value) === null ? "沿用 Provider 默认" : esc(String(temperatureDraft(value)))}</span></span>
      </div>`}
      <div class="model-alert" role="note">不确定这是什么，就保持现在的默认，不要动。
        <small>这里留空、开关关闭时，插件完全不向请求里写 temperature，用 Provider 自己的默认值，行为与升级前一致；
        只有确实想调输出风格（更稳定 / 更随机）时才需要打开。Provider 配置里的「自定义请求体参数」优先级更高，会把这里的值覆盖掉。</small></div>
    </section>`;
  }
  function reasoningPolicyCard(s) {
    if (!s.status) return "";
    const g = globalDefaultsInfo(s);
    const draft = s.globalDraft || makeGlobalDraft(g);
    const locked = s.globalBusy || s.loading || s.denied;
    const dirty = reasoningPolicyDirty(s);
    const activeVal = normalizeReasoningPolicy(draft.background_reasoning_policy);
    const activeOpt = reasoningPolicyOption(activeVal);
    const capText = draft.background_thinking_max_output_tokens == null
      ? ""
      : String(draft.background_thinking_max_output_tokens);
    const capParsed = parseThinkingOutputCap(capText);
    const capBadge = !capParsed.valid
      ? '<span class="model-tag r">数值超出范围</span>'
      : (capParsed.value === null
        ? '<span class="model-tag g">自动沿用提供商上限</span>'
        : `<span class="model-tag a">封顶 ${esc(String(capParsed.value))} token</span>`);
    const statusBadge = dirty
      ? '<span class="model-tag a">有未保存改动</span>'
      : `<span class="model-tag${activeOpt.badgeTone ? " " + activeOpt.badgeTone : ""}">${esc(activeOpt.label)}</span>`;
    return `<section class="model-global-card model-reasoning-card" data-reasoning-policy-card aria-label="后台任务思考强度">
      <div class="model-global-head">
        <div class="model-grow">
          <div class="model-eb">高级设置 · 后台任务思考强度<span class="st">${statusBadge}</span></div>
          <h3>后台任务思考强度</h3>
          <p class="model-global-desc">控制状态维护、日常安排、主动判定与后台整理等结构化任务的模型思考强度；主对话与日记、梦境、写作等创作型任务始终沿用模型提供商原配置。</p>
        </div>
        ${g.editable ? `<div class="model-global-actions">
          <button type="button" class="button small" data-reasoning-reset ${locked || !dirty ? "disabled" : ""}>重置</button>
          <button type="button" class="button small primary" data-reasoning-save ${locked || !dirty || !capParsed.valid ? "disabled" : ""}>${s.globalBusy ? "保存中…" : "保存思考设置"}</button>
        </div>` : ""}
      </div>
      ${g.editable ? `<div class="model-reasoning-grid" role="radiogroup" aria-label="后台任务思考强度模式">
        ${REASONING_POLICY_OPTIONS.map(opt => {
          const selected = activeVal === opt.value;
          return `<label class="model-reasoning-opt${selected ? " is-selected" : ""}" data-reasoning-opt="${esc(opt.value)}">
            <input type="radio" name="background_reasoning_policy" value="${esc(opt.value)}"
              data-global-default-field="background_reasoning_policy"
              data-config-field="model.background_reasoning_policy"
              aria-label="${esc(opt.label)}" ${selected ? "checked" : ""} ${locked ? "disabled" : ""}>
            <span class="model-reasoning-copy">
              <span class="model-reasoning-title">
                <strong>${esc(opt.label)}</strong>
                <span class="model-tag${opt.badgeTone ? " " + opt.badgeTone : ""}">${esc(opt.badge)}</span>
              </span>
              <small>${esc(opt.desc)}</small>
            </span>
          </label>`;
        }).join("")}
      </div>
      <div class="model-reasoning-cap-box" data-reasoning-cap-box>
        <div class="model-reasoning-cap-head">
          <label class="model-reasoning-cap-label" for="bgThinkingMaxOutputTokens">
            <strong>后台思考模型输出上限覆盖</strong>
            ${capBadge}
          </label>
          <div class="model-reasoning-cap-input">
            <span class="model-unit"><input id="bgThinkingMaxOutputTokens" type="number" min="0" max="${THINKING_OUTPUT_CAP_MAX}" step="1" inputmode="numeric"
              data-global-default-field="background_thinking_max_output_tokens"
              data-config-field="model.background_thinking_max_output_tokens"
              aria-label="后台思考模型输出上限覆盖"
              placeholder="留空或 0 = 自动"
              value="${esc(capText)}" ${locked ? "disabled" : ""}></span>
            ${capText.trim() !== "" && capText.trim() !== "0"
              ? `<button type="button" class="button small" data-thinking-cap-clear ${locked ? "disabled" : ""}>恢复自动</button>`
              : ""}
          </div>
        </div>
        <p class="model-reasoning-cap-hint">留空或填 0（推荐）：后台辅助任务命中思考模型时，自动沿用模型提供商自身的输出上限（未声明上限时保底 16384，且不低于已配思考预算 + 正文余量），避免思考过程被中途截断导致空回复浪费 Token。仅当需要硬性封顶单次后台总输出（思考 + 正文）时填写正整数（如 4096 / 8192）。</p>
        ${!capParsed.valid ? `<div class="model-notice error" role="alert">${esc(capParsed.error)}</div>` : ""}
      </div>` : `<div class="model-global-readonly">
        <span class="model-global-ro-item"><i>当前策略</i><span class="model-global-ro-val">${esc(activeOpt.label)}（${esc(activeOpt.value)}）</span></span>
        <span class="model-global-ro-item"><i>后台思考模型输出上限覆盖</i><span class="model-global-ro-val">${capParsed.value === null ? "自动沿用提供商上限" : `${esc(String(capParsed.value))} token`}</span></span>
      </div>`}
      <div class="model-alert" role="note">默认「跟随模型提供商设置」，100% 尊重你在 AstrBot 模型提供商页面的思考强度配置。
        <small>如果后台任务全部复用了一个高思考主对话模型、觉得响应慢或 Token 消耗高，可一键切为「智能省流」或「低思考省流」；保存后下一次后台任务立即生效，无需重启插件。</small></div>
    </section>`;
  }
  function streamingPolicyCard(s) {
    if (!s.status) return "";
    const g = globalDefaultsInfo(s);
    const draft = s.globalDraft || makeGlobalDraft(g);
    const locked = s.globalBusy || s.loading || s.denied;
    const dirty = streamingPolicyDirty(s);
    const activeVal = normalizeStreamingPolicy(draft.background_streaming_policy);
    const activeOpt = streamingPolicyOption(activeVal);
    const statusBadge = dirty
      ? '<span class="model-tag a">有未保存改动</span>'
      : `<span class="model-tag${activeOpt.badgeTone ? " " + activeOpt.badgeTone : ""}">${esc(activeOpt.label)}</span>`;
    return `<section class="model-global-card model-reasoning-card model-streaming-card" data-streaming-policy-card data-search-key="model.background_streaming_policy" aria-label="后台任务流式策略">
      <div class="model-global-head">
        <div class="model-grow">
          <div class="model-eb">高级设置 · 后台任务流式策略<span class="st">${statusBadge}</span></div>
          <h3>后台任务流式传输策略</h3>
          <p class="model-global-desc">统一控制非交互后台结构化任务的流式开关（如事实总结、周期整理与判定任务）；主对话流式设置仍在「回复与表达 → 分段回复」独立控制。</p>
        </div>
        ${g.editable ? `<div class="model-global-actions">
          <button type="button" class="button small" data-streaming-reset ${locked || !dirty ? "disabled" : ""}>重置</button>
          <button type="button" class="button small primary" data-streaming-save ${locked || !dirty ? "disabled" : ""}>${s.globalBusy ? "保存中…" : "保存流式策略"}</button>
        </div>` : ""}
      </div>
      ${g.editable ? `<div class="model-reasoning-grid" role="radiogroup" aria-label="后台任务流式策略模式">
        ${STREAMING_POLICY_OPTIONS.map(opt => {
          const selected = activeVal === opt.value;
          return `<label class="model-reasoning-opt${selected ? " is-selected" : ""}" data-streaming-opt="${esc(opt.value)}">
            <input type="radio" name="background_streaming_policy" value="${esc(opt.value)}"
              data-global-default-field="background_streaming_policy"
              aria-label="${esc(opt.label)}" ${selected ? "checked" : ""} ${locked ? "disabled" : ""}>
            <span class="model-reasoning-copy">
              <span class="model-reasoning-title">
                <strong>${esc(opt.label)}</strong>
                <span class="model-tag${opt.badgeTone ? " " + opt.badgeTone : ""}">${esc(opt.badge)}</span>
              </span>
              <small>${esc(opt.desc)}</small>
            </span>
          </label>`;
        }).join("")}
      </div>` : `<div class="model-global-readonly">
        <span class="model-global-ro-item"><i>当前策略</i>${esc(activeOpt.label)}（${esc(activeOpt.value)}）</span>
      </div>`}
      <div class="model-alert" role="note">默认「跟随任务默认」：按各后台任务的最佳默认值执行；高级分任务细粒度流式覆盖（<code>model.streaming_policies</code>）可在 AstrBot 插件配置中微调。</div>
    </section>`;
  }
  function fallbackPills(value, primary, empty, hover) {
    const ids = routeBackups(value, primary);
    return (ids.length ? ids : [""]).map(id => providerPill(id, empty, hover)).join('<span class="model-rrow-arrow" aria-hidden="true">→</span>');
  }
  function toolbar(s) {
    const srcItems = [["all", "全部"], ["custom", "单独设置"], ["inherited", "跟随上级"], ["nofb", "仅无备用"]];
    const groupSeg = s.view === "tasks"
      ? `<div class="model-filters" role="group" aria-label="分组方式">${[["slot", "按业务分组"], ["lane", "按前台 / 后台"]]
          .map(([id, label]) => `<button type="button" data-model-av="${id}" aria-pressed="${s.av === id}" class="${s.av === id ? "active" : ""}">${label}</button>`).join("")}</div>`
      : "";
    return `<div class="model-toolbar"><label class="model-search"><span>搜索任务</span>
        <input type="search" data-model-search value="${esc(s.query)}" placeholder="搜索任务名称、用途或任务键"></label>
      <label class="model-provider-filter"><span>模型提供方</span><select data-model-provider-filter aria-label="按模型提供方筛选">
        <option value="" ${s.providerFilter ? "" : "selected"}>全部提供方</option>${(s.status?.providers || []).map(provider => `<option value="${esc(provider.id)}" ${s.providerFilter === provider.id ? "selected" : ""}>${esc(providerLabel(provider))}</option>`).join("")}</select></label>
      <div class="model-switches" role="group" aria-label="视图">${[["tasks", "按任务"], ["providers", "按提供方"]].map(([id, label]) => `<button type="button" data-model-view="${id}" aria-pressed="${s.view === id}" class="${s.view === id ? "active" : ""}">${label}</button>`).join("")}</div>
      ${groupSeg}
      <div class="model-filters" role="group" aria-label="状态筛选">${srcItems
        .map(([id, label]) => { const on = (id === "all" && !s.custom) || s.custom === id; return `<button type="button" data-model-custom="${id}" aria-pressed="${on}" class="${on ? "active" : ""}">${label}</button>`; }).join("")}</div>
      <div class="model-filters" role="group" aria-label="通道筛选">${[["all", "全部通道"], ["foreground", "前台"], ["background", "后台"]]
        .map(([id, label]) => `<button type="button" data-model-lane="${id}" aria-pressed="${s.lane === id}" class="${s.lane === id ? "active" : ""}">${label}</button>`).join("")}</div></div>`; }
  function queue(s) { const count = pendingCount(s), pending = pendingSaveCount(s); if (!count && !pending) return "";
    const status = [count ? `<b>${count}</b> 项改动待保存` : "",
      pending ? `<b>${pending}</b> 项保存结果待核对` : ""].filter(Boolean).join(" · ");
    return `<div class="model-queue ${s.busy ? "busy" : ""}" role="status">
      <span>${status}${count ? " · 保存前不影响正在进行的任务" : " · 可重试原操作，服务端会按操作键去重"}</span>
      <button type="button" class="button primary small" data-model-action="save-all" ${s.busy || s.loading ? "disabled" : ""}>${pending ? (count ? "核对并保存" : "核对保存") : "全部保存"}</button>
      ${count ? `<button type="button" class="button small" data-model-action="discard-all" ${s.busy || s.loading ? "disabled" : ""}>全部放弃</button>` : ""}</div>`; }
  /* Provider 的显示名：`id · 模型名`。
     只写 id 时，同一个 AstrBot 上挂两个同类型 Provider（很常见：一个便宜一个强）
     在下拉里是两行一模一样的字，选错只能靠试。模型名才是区分它们的信息。
     模型名允许为空（本地测试适配器没有这个概念），所以后缀是可选的而不是拼死的。 */
  const providerLabel = provider => {
    if (!provider) return "";
    const id = String(provider.id || "");
    const model = String(provider.model || "").trim();
    if (!model) return id;
    const idLow = id.toLowerCase();
    const modLow = model.toLowerCase();
    if (
      idLow === modLow
      || idLow.endsWith("/" + modLow)
      || idLow.endsWith(":" + modLow)
      || idLow.endsWith("_" + modLow)
    ) {
      return id;
    }
    return `${id} · ${model}`;
  };
  /* "上级"不是一个抽象层级：一个任务可能继承窗口、角色或安装级配置，也可能
     落到 AstrBot 当前会话模型。标签必须说清是哪一层，否则用户无法判断自己
     到底在跟随谁。失效的旧值会被后端替换成宿主模型，这里无需特判。
     层名复用 configSource：同一来源在同一张卡片上只能有一种说法。 */
  const parentRoute = field => {
    const layer = configSource(field?.inherited_source || "default");
    return field?.inherited_value ? `${layer}：${field.inherited_value}` : `${layer}（未设置）`;
  };
  /* The backend keeps a blank or unavailable provider on editable layers (role
     and window) as a live failure and only recovers installation-layer values,
     so following one produces a draft that cannot be saved. Mirror only that
     layer distinction: projection already fills default/host blanks. Every
     follow-parent entry point refuses it the same way. */
  const unfollowableParent = (s, task) => {
    const field = task.fields.provider;
    if (field.inherited_source !== "role" && field.inherited_source !== "window") return null;
    if (!field.inherited_value) return field;
    /* Same capability filter the preview and the save path use: a provider that
       exists but cannot serve this task is just as unusable as a removed one. */
    return available(s, task).some(provider => provider.id === field.inherited_value) ? null : field;
  };
  const unfollowableNotice = field => !field.inherited_value
    ? `上级（${configSource(field.inherited_source)}）保存的主模型是空值，跟随它无法路由；请先到上级修复。`
    : `上级（${configSource(field.inherited_source)}）保存的主模型 ${field.inherited_value} 当前不可用，跟随它无法保存；请先到上级修复。`;
  const capabilityLabel = capability => ({
    text: "文本生成", image: "图片输入", audio: "音频输入", tools: "工具调用",
    embedding: "向量嵌入", video: "视频理解", video_relay: "视觉转接视频", vision: "图像理解", "conversation.reply": "对话回复",
  }[capability] || capability);
  function providerOptions(s, task, draft, name) { const providers = available(s, task);
    const inherited = draft.inherited[name];
    /* The primary select carries an explicit "follow the parent" option so a
       task can leave its own value without hunting for the checkbox below.
       Its value is a sentinel, not the empty string: a legacy converter may
       have stored an explicit empty provider, and that broken state must not
       render as if it followed the parent. */
    /* A stored value recovery stopped using (it collided with the recovered
       primary) is neither an explicit nor an inherited value. Show it as a
       disabled marker so the user can see and replace the row that is still
       saved. It only applies while the draft still holds the routed value: the
       moment the user picks a provider, that choice must win in the select. */
    const cleared = !!task.fields[name]?.cleared && !inherited && !draft.chosen?.[name]
      && draft.values[name] === task.fields[name].value;
    const selected = cleared ? "__cleared__"
      : name === "provider"
        ? (inherited ? "__inherit__" : draft.values[name])
        : (inherited ? fallbackShown(task, draft) : draft.values[name]);
    let empty;
    if (name === "fallback") empty =
      (cleared ? '<option value="__cleared__" selected disabled>已停用（本层保存的备用与主模型重复）</option>' : "")
      /* Recovery may substitute a usable default; the stored row is still there
         and must stay visible so it can be removed. */
      + (task.fields[name].replaced
        ? `<option value="__replaced__" disabled>本层保存的 ${esc(task.fields[name].stored_value)} 已被恢复替换</option>` : "")
      + (fallbackUnknown(task, draft)
        ? '<option value="" selected disabled>跟随上级（保存后按当前主模型解析）</option>'
        : '<option value="">不使用备用模型</option>');
    else {
      const inheritedValue = task.fields.provider.inherited_value;
      const unavailable = !!inheritedValue && !providers.some(provider => provider.id === inheritedValue);
      empty = `${cleared ? '<option value="__cleared__" selected disabled>已停用（本层保存的主模型与备用冲突）</option>' : ""}`
        + `<option value="__inherit__" ${selected === "__inherit__" ? "selected" : ""}>跟随上级（${esc(parentRoute(task.fields.provider))}${unavailable ? " · 当前不可用" : ""}）</option>`;
    }
    const blank = name === "provider" && !inherited && selected === ""
      ? '<option value="" selected>未设置（本层保存为空值）· 当前不可用</option>' : "";
    return `${empty}${blank}${providers.map(provider => `<option value="${esc(provider.id)}" ${selected === provider.id ? "selected" : ""}>${esc(providerLabel(provider))}</option>`).join("")}
      ${selected && selected !== "__inherit__" && selected !== "__cleared__" && !providers.some(p => p.id === selected) ? `<option value="${esc(selected)}" selected>${esc(selected)} · 当前不可用</option>` : ""}`; }
  function conflictNotice(task, draft) {
    if (!draft.stale) return "";
    const value = field => String(field ?? "").slice(0, 200) || "空";
    const details = (draft.conflicts || []).map(name => `<p><b>${esc(fieldLabel[name] || name)}</b>：当前值「${esc(value(task.fields[name].value))}」；草稿「${esc(draft.inherited[name] ? "跟随上级" : value(draft.values[name]))}」</p>`).join("");
    return `<div class="model-alert" role="alert">${details ? "以下字段也在别处改过，请核对后选择保留草稿或放弃。" : "配置已更新，请重新读取后核对草稿。"}${details}</div>`;
  }
  /* ---------- compact routing list & right-side slide-over inspector drawer ---------- */
  const fieldDomId = (kind, name) => `mf-${String(kind || "").replace(/[^a-zA-Z0-9_-]/g, "_")}-${String(name || "").replace(/[^a-zA-Z0-9_-]/g, "_")}`;
  function fieldHeader(label, hint, inherited, name, kind, fieldLocked) {
    const controlId = fieldDomId(kind, name);
    const stateBadge = inherited
      ? `<span class="model-field-state" data-field-state="${esc(name)}" data-inherited="true">跟随上级</span>`
      : `<button type="button" class="model-inh-btn" data-model-inherit-reset="${esc(name)}" data-model-kind="${esc(kind)}" ${fieldLocked ? "disabled" : ""} title="清除本层覆写并改回跟随上级">↺ 恢复继承</button>`;
    return `<div class="model-cap-wrap"><div class="model-cap"><label class="model-cap-main" for="${esc(controlId)}"><b>${esc(label)}</b></label>${stateBadge}</div>${hint ? `<span class="model-cap-hint">${esc(hint)}</span>` : ""}</div>`;
  }
  const scopeLabelText = scope => ({ plugin: "仅插件调用", conversation: "仅普通对话模型", all: "全部生效" }[scope] || "全部生效");
  function taskDiffChips(s, task, draft) {
    const chips = [];
    if (draft?.pending) chips.push('<span class="model-tag a">待核对</span>');
    else if (draft?.stale) chips.push('<span class="model-tag r">有冲突</span>');
    else if (draft && dirty(task, draft)) chips.push('<span class="model-tag a">待保存</span>');
    if (coreReply(task)) {
      if (draft && !draft.inherited.prompt && String(effective(task, draft, "prompt") || "").trim()) chips.push('<span class="model-tag">自定义提示词</span>');
      const rules = ruleOf(s, task.kind).length;
      if (rules) chips.push(`<span class="model-tag n">${rules} 规则</span>`);
      const activeHit = evaluateActiveRule(s, task);
      if (activeHit) chips.push(`<span class="model-tag g" data-row-active-rule="${esc(task.kind)}" title="当前命中替换规则 ${esc(activeHit.rule_id)} → ${esc(activeHit.provider_id)}">命中：${esc(activeHit.provider_id)}</span>`);
      return chips;
    }
    if (draft && limitHint(s, task, draft)) chips.push('<span class="model-tag a">上限提示</span>');
    const routeFollow = isRouteFollowing(task, draft);
    const primaryFollow = isPrimaryFollowing(task, draft);
    if (routeFollow) {
      chips.push('<span class="model-tag g" data-route-follow-badge="follow">跟随上级</span>');
    } else {
      const routeLocked = s.busy || s.loading || s.denied || !!draft?.pending;
      chips.push(`<span class="model-tag a" data-route-follow-badge="pinned">${primaryFollow ? "备用固定" : "固定路由"}</span>`);
      chips.push(`<button type="button" class="model-rrow-follow" data-model-route-follow="${esc(task.kind)}" ${routeLocked ? "disabled" : ""} title="仅恢复主/备模型跟随上级，保留自定义提示词与参数">↺ 跟随上级</button>`);
    }
    const own = draft ? taskFields(task).some(name => !draft.inherited[name]) : taskFields(task).some(name => ownsField(task, name));
    if (own) chips.push('<span class="model-tag">单独设置</span>');
    if (draft && !draft.inherited.timeout_seconds) chips.push(`<span class="model-tag n">超时 ${esc(effective(task, draft, "timeout_seconds"))}s</span>`);
    if (draft && !draft.inherited.max_output_tokens) chips.push(`<span class="model-tag n">上限 ${esc(effective(task, draft, "max_output_tokens"))}</span>`);
    if (draft && !draft.inherited.prompt && String(effective(task, draft, "prompt") || "").trim()) chips.push('<span class="model-tag n">自定义提示词</span>');
    const rules = ruleOf(s, task.kind).length;
    if (rules) chips.push(`<span class="model-tag n">${rules} 规则</span>`);
    const activeHit = evaluateActiveRule(s, task);
    if (activeHit) chips.push(`<span class="model-tag g" data-row-active-rule="${esc(task.kind)}" title="当前命中替换规则 ${esc(activeHit.rule_id)} → ${esc(activeHit.provider_id)}">命中：${esc(activeHit.provider_id)}</span>`);
    const refusal = draft
      ? (draft.inherited.fallback_on_refusal ? !!task.fields.fallback_on_refusal.inherited_value : !!draft.values.fallback_on_refusal)
      : task.fields.fallback_on_refusal.value === true;
    if (refusal) chips.push('<span class="model-tag a">拒答替代</span>');
    return chips;
  }
  function taskRow(s, task) {
    const info = taskName(task.kind), draft = s.drafts.get(task.kind);
    const isCore = coreReply(task);
    const picked = !isCore && s.selection.includes(task.kind);
    const active = s.expanded === task.kind;
    const waiting = draft && dirty(task, draft) && !draft.pending;
    const main = isCore ? "" : providerFor(task, draft);
    const fb = rowFallback(task, draft);
    const chips = taskDiffChips(s, task, draft);
    const capBadges = (task.capabilities || []).map(cap =>
      `<span class="model-cap-mini" title="${esc(capabilityLabel(cap))}">${esc(CAP_SHORT[cap] || capabilityLabel(cap))}</span>`).join("");
    return `<li class="model-rrow${active ? " is-active" : ""}${picked ? " is-picked" : ""}${waiting ? " is-dirty" : ""}" data-task-row="${esc(task.kind)}">
      <label class="model-rrow-ck"><input type="checkbox" data-model-pick="${esc(task.kind)}" ${picked ? "checked" : ""} ${isCore ? "disabled" : ""} aria-label="选择 ${esc(info.label)}"></label>
      <button type="button" class="model-rrow-main" data-model-open="${esc(task.kind)}" aria-label="编辑 ${esc(info.label)}">
        <span class="model-rrow-head"><b>${esc(info.label)}</b><span class="model-tag ${task.lane === "foreground" ? "g" : "n"}">${task.lane === "foreground" ? "前台" : "后台"}</span>${capBadges ? `<span class="model-cap-badges">${capBadges}</span>` : ""}</span>
        <small class="model-rrow-desc">${esc(info.description)}</small>
      </button>
      <div class="model-rrow-route">${isCore
        ? '<span class="model-tag g">AstrBot 核心</span><span class="model-rrow-core-note">当前会话模型 · 附加提示与策略</span>'
        : `${providerPill(main, "未设置", s.hoverProvider)}<span class="model-rrow-fb"><span class="model-rrow-arrow" aria-hidden="true">→</span>${supportsFallbackChain(s)
          ? fallbackPills(fb, main, "无回退", s.hoverProvider) : providerPill(fb, "无回退", s.hoverProvider)}</span>`}</div>
      <div class="model-diff-chips">${chips.join("")}</div>
      <button type="button" class="model-rrow-edit" data-model-open="${esc(task.kind)}" aria-label="精调 ${esc(info.label)}">精调 ›</button>
    </li>`;
  }
  function routingList(s) {
    const tasks = snapshot(s);
    const groups2 = s.av === "lane"
      ? [["前台 · 用户可见", tasks.filter(t => t.lane === "foreground")], ["后台 · 静默运行", tasks.filter(t => t.lane === "background")]]
      : taskGroups(s).map(([g, items]) => [g, items.map(([kind]) => taskOf(s, kind)).filter(Boolean)]);
    let matchedTotal = 0;
    const sections = groups2.map(([g, ts]) => {
      const shownTasks = ts.filter(t => shown(s, t));
      if (!shownTasks.length) return "";
      matchedTotal += shownTasks.length;
      const gkey = s.av === "lane" ? "lane:" + (g.startsWith("前台") ? "foreground" : "background") : g;
      const selectable = shownTasks.filter(t => !coreReply(t));
      const selCount = selectable.filter(t => s.selection.includes(t.kind)).length;
      const allSel = selectable.length > 0 && selCount === selectable.length;
      const ownCount = shownTasks.filter(t => { const d = s.drafts.get(t.kind); return d && taskFields(t).some(nm => !d.inherited[nm]); }).length;
      const collapsed = !!s.groupCollapsed[gkey];
      const canBatch = s.av !== "lane" && selectable.length > 0;
      return `<section class="model-rgroup${collapsed ? " is-collapsed" : ""}${selCount ? " has-picked" : ""}" data-route-group="${esc(gkey)}">
        <header class="model-rgroup-head">
          <input type="checkbox" class="model-gck" data-model-gpick="${esc(gkey)}" ${allSel ? "checked" : ""} ${!selectable.length ? "disabled" : ""} aria-label="全选 ${esc(g)}">
          <button type="button" class="model-rgroup-toggle" data-model-group-toggle="${esc(gkey)}" aria-expanded="${!collapsed}">
            <span class="model-rgroup-chev" aria-hidden="true">▾</span>
            ${icon(groupIcon(g))}
            <b>${esc(g)}</b>
            <span class="model-rgroup-meta" data-group-base="${shownTasks.length} 项${ownCount ? ` · ${ownCount} 项已改` : ""}">${shownTasks.length} 项${ownCount ? ` · ${ownCount} 项已改` : ""}${selCount ? ` · 已选 ${selCount}` : ""}</span>
          </button>
          ${canBatch ? `<button type="button" class="model-lk" data-quick-group="${esc(g)}">本组批改</button>` : ""}
        </header>
        <div class="model-rgroup-body"><div class="model-rgroup-inner"${collapsed ? ' aria-hidden="true" inert' : ""}><ul class="model-rlist">${shownTasks.map(task => taskRow(s, task)).join("")}</ul></div></div>
      </section>`;
    }).filter(Boolean);
    if (!matchedTotal) return '<p class="model-empty">没有匹配的任务。</p>';
    return `<div class="model-route-groups">${sections.join("")}</div>`;
  }
  function inspectorHeader(s, task, info, draft, badgeMarkup) {
    const list = visible(s);
    const idx = list.findIndex(item => item.kind === task.kind);
    const prevDisabled = idx <= 0;
    const nextDisabled = idx < 0 || idx >= list.length - 1;
    const stepText = idx >= 0 ? `${idx + 1} / ${list.length}` : "";
    return `<header class="model-insp-head">
      <div class="model-insp-top">
        <div class="model-insp-crumb">
          <span class="model-eb">${draft.layer === "role" ? "角色默认" : windowLabel(s)} · ${esc(info.group)}</span>
          ${badgeMarkup}
        </div>
        <div class="model-insp-controls">
          <div class="model-insp-nav" role="group" aria-label="切换上下任务">
            <button type="button" class="model-insp-step" data-inspector-step="-1" ${prevDisabled ? "disabled" : ""} title="上一个任务 (↑)" aria-label="上一个任务">‹</button>
            ${stepText ? `<span class="model-insp-pos">${stepText}</span>` : ""}
            <button type="button" class="model-insp-step" data-inspector-step="1" ${nextDisabled ? "disabled" : ""} title="下一个任务 (↓)" aria-label="下一个任务">›</button>
          </div>
          <button type="button" class="x" data-inspector-close title="${dirty(task, draft) && !draft.pending ? "收起抽屉（未保存草稿会保留）" : "关闭抽屉 (Esc)"}" aria-label="关闭任务配置抽屉">×</button>
        </div>
      </div>
      <div class="model-insp-title">${icon(coreReply(task) ? ICONS.reply : groupIcon(info.group))}<h3>${esc(info.label)}</h3><span class="model-tag ${task.lane === "foreground" ? "g" : "n"}">${task.lane === "foreground" ? "前台" : "后台"}</span></div>
      <p class="model-insp-desc">${esc(coreReply(task) ? (task.routing_note || "普通回复采用 AstrBot 当前会话模型。") : info.description)}</p>
      <div class="model-insp-meta">
        <code>${esc(task.kind)}</code>
        ${!coreReply(task) ? `<div class="model-rl">${task.capabilities.map(cap => `<span>${esc(capabilityLabel(cap))}</span>`).join("") || "<span>无能力声明</span>"}</div>` : ""}
      </div>
    </header>`;
  }
  function coreReplyInspectorSpec(s, task) {
    const info = taskName(task.kind), draft = s.drafts.get(task.kind), locked = s.loading || s.busy || s.denied;
    const fieldLocked = locked || !!draft.pending;
    const waiting = dirty(task, draft) && !draft.pending;
    const promptValue = effective(task, draft, "prompt") || "";
    const rules = ruleOf(s, task.kind).length;
    const badge = '<span class="model-tag g">AstrBot 核心</span>';
    return {
      mode: "inspector",
      kind: task.kind,
      label: `配置 ${info.label}`,
      closeAttr: "data-inspector-close",
      extraClass: "model-inspector",
      html: `<article class="model-fncard open model-inspector-card${waiting ? " dirty" : ""}" data-fncard="${esc(task.kind)}">
          ${inspectorHeader(s, task, info, draft, badge)}
          <div class="model-insp-body">
            ${conflictNotice(task, draft)}
            ${draft.pending ? '<div class="model-alert">上次保存结果未确认，请核对原保存。</div>' : ""}
            <section class="model-insp-sec">
              <div class="model-insp-sec-h"><b>对话附加提示</b><span class="model-char-count" data-model-prompt-count="${esc(task.kind)}">${promptValue.length} / 8000</span></div>
              <div class="model-fd">${fieldHeader("对话附加提示", "直接注入核心回复 · 最多 8000 字", draft.inherited.prompt, "prompt", task.kind, fieldLocked)}
                <textarea id="${esc(fieldDomId(task.kind, "prompt"))}" rows="6" maxlength="8000" data-model-field="prompt" data-model-kind="${esc(task.kind)}" ${fieldLocked ? "disabled" : ""}>${esc(promptValue)}</textarea></div>
            </section>
            <div class="model-sc-rf">
              <div class="r"><b>模型与呈现</b><span>AstrBot 当前会话的模型、工具往返、流式、分段和插件装饰</span></div>
              <div class="r"><b>提示组成</b><span>在「治理与维护 → 任务提示词」查看 V2 附加层与背景规则；人格与历史在 AstrBot 管理。</span></div>
            </div>
            <div class="model-policy-link">
              <div><b>替换策略（时段换模）</b><small>当前已配置 ${rules} 条替换规则</small></div>
              <button type="button" class="button small" data-open-policy="${esc(task.kind)}">前往替换策略 ↗</button>
            </div>
          </div>
          <footer class="model-insp-foot">
            <button type="button" class="button small" data-model-action="discard" data-model-kind="${esc(task.kind)}" ${locked || draft.pending ? "disabled" : ""}>放弃</button>
            <span class="model-grow"></span>
            ${draft.stale && !draft.pending ? `<button type="button" class="button small" data-model-action="rebase" data-model-kind="${esc(task.kind)}">已核对，保留草稿</button>` : ""}
            <span class="wb-save-context"><button type="button" class="button small primary" data-model-action="save-one" data-model-kind="${esc(task.kind)}" ${locked || (!draft.pending && (draft.stale || !dirty(task, draft))) ? "disabled" : ""}>${draft.pending ? "核对保存" : "保存"}</button>${modelScopeHint(s, task, draft)}</span>
          </footer>
        </article>`,
    };
  }
  function taskInspectorSpec(s) {
    if (!s.expanded || !s.status) return null;
    const task = taskOf(s, s.expanded);
    if (!task) return null;
    if (coreReply(task)) return coreReplyInspectorSpec(s, task);
    const info = taskName(task.kind), draft = s.drafts.get(task.kind), locked = s.loading || s.busy || s.denied;
    if (!draft) return null;
    const fieldLocked = locked || !!draft.pending;
    const picked = s.selection.includes(task.kind), waiting = dirty(task, draft) && !draft.pending;
    const limit = limitFor(s, task, draft), limitMessage = limitHint(s, task, draft);
    const main = providerFor(task, draft), fallback = effective(task, draft, "fallback");
    const activeHit = evaluateActiveRule(s, task);
    const own = fields.some(name => !draft.inherited[name]);
    const testing = main && s.testing.has(main), result = main ? s.providerTests[main] : null;
    const timeoutVal = effective(task, draft, "timeout_seconds");
    const maxTokensVal = effective(task, draft, "max_output_tokens");
    const promptVal = draft.inherited.prompt ? task.fields.prompt.inherited_value : draft.values.prompt;
    const rules = ruleOf(s, task.kind).length;
    const refusalOn = draft.inherited.fallback_on_refusal ? !!task.fields.fallback_on_refusal.inherited_value : !!draft.values.fallback_on_refusal;
    const scopeVal = effective(task, draft, "replacement_scope");
    const advConflict = (draft.conflicts || []).some(name => ["timeout_seconds", "max_output_tokens", "prompt"].includes(name));
    const advOpen = Boolean(s.advOpen[task.kind] || limitMessage || advConflict);
    const badge = waiting ? '<span class="model-tag a">待保存</span>'
      : own ? '<span class="model-tag">单独设置</span>'
      : '<span class="model-tag n">跟随上级</span>';
    return {
      mode: "inspector",
      kind: task.kind,
      label: `配置 ${info.label}`,
      closeAttr: "data-inspector-close",
      extraClass: "model-inspector",
      html: `<article class="model-fncard open model-inspector-card${waiting ? " dirty" : ""}${picked ? " picked" : ""}" data-fncard="${esc(task.kind)}">
          ${inspectorHeader(s, task, info, draft, badge)}
          <div class="model-insp-body">
            ${conflictNotice(task, draft)}
            ${draft.pending ? '<div class="model-alert">上次保存结果未确认。请核对原操作，避免重复提交。</div>' : ""}
            <section class="model-insp-sec">
              <div class="model-insp-sec-h"><b>核心路由</b><span class="model-state ${draft.pending ? "warn" : ""}">${esc(draft.pending ? "待核对原保存" : adoption(task.application_state))}</span></div>
              <div class="model-fd">${fieldHeader("主模型提供方", `跟随上级时为 ${parentRoute(task.fields.provider)}`, draft.inherited.provider, "provider", task.kind, fieldLocked)}
                <span class="model-msel"><i style="background:${pillColor(main)}"></i><select id="${esc(fieldDomId(task.kind, "provider"))}" data-model-field="provider" data-model-kind="${esc(task.kind)}" aria-label="${esc(info.label)} 主模型提供方" ${fieldLocked ? "disabled" : ""}>${providerOptions(s, task, draft, "provider")}</select></span></div>
              <div class="model-fd">${fieldHeader("备用模型提供方", "主模型需要切换时按顺序尝试", draft.inherited.fallback, "fallback", task.kind, fieldLocked)}
                ${supportsFallbackChain(s) ? fallbackEditor({scope:"task:" + task.kind, value:fallback, providers:available(s, task), primary:main, disabled:fieldLocked, id:fieldDomId(task.kind, "fallback")})
                : `<span class="model-msel"><i style="background:${pillColor(fallback)}"></i><select id="${esc(fieldDomId(task.kind, "fallback"))}" data-model-field="fallback" data-model-kind="${esc(task.kind)}" aria-label="${esc(info.label)} 备用模型提供方" ${fieldLocked ? "disabled" : ""}>${providerOptions(s, task, draft, "fallback")}</select></span>`}</div>
              ${activeHit ? `<div class="model-active-hit-bar" data-inspector-active-rule="${esc(task.kind)}"><span class="model-tag g">● 当前命中规则</span><span class="model-active-hit-copy">${esc(activeHit.rule_id)} → <b>${esc(activeHit.provider_id)}</b>${activeHit.model ? ` (${esc(activeHit.model)})` : ""}${activeHit.day_scope && activeHit.day_scope !== "all" ? ` · ${esc(DAY_SCOPE_SHORT[activeHit.day_scope] || activeHit.day_scope)}` : ""}</span></div>` : ""}
              <div class="model-insp-probe">
                <div class="model-insp-route-preview"><span class="model-mono">${esc([main || "未设置", ...routeBackups(fallback, main)].join(" → "))}</span></div>
                <span class="model-res">${result ? `<span class="model-resk ${result.status === "ok" ? "ok" : "bad"}">${result.status === "ok" ? "✓" : "！"}</span>${esc(probeLabel(result))}` : testing ? '<span class="model-sp"></span>测试中' : ""}</span>
                <button type="button" class="button small" data-provider-test="${esc(main)}" ${!main || testing ? "disabled" : ""}>测试连接</button>
              </div>
            </section>
            <div class="model-adv${advOpen ? " is-open" : ""}"${advOpen ? " open" : ""}>
              <button type="button" class="model-adv-sum" data-adv-toggle="${esc(task.kind)}" aria-expanded="${advOpen}">
                <span class="model-adv-title"><span class="model-adv-chev" aria-hidden="true">▸</span><b>高级参数与附加提示词</b></span>
                <span class="model-adv-chips">
                  <span>超时 ${esc(timeoutVal)}s</span>
                  <span>上限 ${esc(maxTokensVal)}</span>
                  <span>${promptVal ? `提示词 ${promptVal.length} 字` : "提示词默认"}</span>
                  ${limitMessage ? '<span class="warn">上限提示</span>' : ""}
                </span>
              </button>
              <div class="model-adv-shell"><div class="model-adv-inner"${advOpen ? "" : ' aria-hidden="true" inert'}>
                <div class="model-adv-body">
                  <div class="model-duo">
                    <div class="model-fd">${fieldHeader("请求超时", "", draft.inherited.timeout_seconds, "timeout_seconds", task.kind, fieldLocked)}
                      <span class="model-unit"><input id="${esc(fieldDomId(task.kind, "timeout_seconds"))}" type="number" min="1" max="600" step="1" data-model-field="timeout_seconds" data-model-kind="${esc(task.kind)}" value="${esc(timeoutVal)}" ${fieldLocked ? "disabled" : ""}><i>秒</i></span></div>
                    <div class="model-fd">${fieldHeader("单次输出上限", "", draft.inherited.max_output_tokens, "max_output_tokens", task.kind, fieldLocked)}
                      <span class="model-unit"><input id="${esc(fieldDomId(task.kind, "max_output_tokens"))}" type="number" min="1" max="${limit}" step="1" data-model-field="max_output_tokens" data-model-kind="${esc(task.kind)}" value="${esc(maxTokensVal)}" ${fieldLocked ? "disabled" : ""}><i>令牌</i></span></div>
                  </div>
                  ${limitMessage ? `<div class="model-alert" role="alert">${esc(limitMessage)}</div>` : ""}
                  <div class="model-fd">${fieldHeader("任务附加提示词", `最多 8000 字`, draft.inherited.prompt, "prompt", task.kind, fieldLocked)}
                    <textarea id="${esc(fieldDomId(task.kind, "prompt"))}" rows="6" maxlength="8000" data-model-field="prompt" data-model-kind="${esc(task.kind)}" ${fieldLocked ? "disabled" : ""}>${esc(promptVal || "")}</textarea>
                    <span class="model-char-count" data-model-prompt-count="${esc(task.kind)}">${(promptVal || "").length} / 8000</span></div>
                </div>
              </div></div>
            </div>
            <div class="model-policy-link">
              <div><b>替换与拒答策略</b><small>替换规则 ${rules} 条 · 拒答替代 ${refusalOn ? "已开启" : "未开启"} · ${esc(scopeLabelText(scopeVal))}</small></div>
              <button type="button" class="button small" data-open-policy="${esc(task.kind)}">前往替换策略 ↗</button>
            </div>
          </div>
          <footer class="model-insp-foot">
            <button type="button" class="button small" data-model-action="discard" data-model-kind="${esc(task.kind)}" ${locked || draft.pending ? "disabled" : ""}>放弃</button>
            ${own && !draft.pending ? `<button type="button" class="button small" data-model-action="restore-one" data-model-kind="${esc(task.kind)}" ${locked ? "disabled" : ""}>全部恢复继承</button>` : ""}
            <span class="model-grow"></span>
            ${draft.stale && !draft.pending ? `<button type="button" class="button small" data-model-action="rebase" data-model-kind="${esc(task.kind)}">已核对，保留草稿</button>` : ""}
            <span class="wb-save-context"><button type="button" class="button small primary" data-model-action="save-one" data-model-kind="${esc(task.kind)}" ${locked || (!draft.pending && (draft.stale || !dirty(task, draft))) ? "disabled" : ""}>${draft.pending ? "核对保存" : "保存"}</button>${modelScopeHint(s, task, draft)}</span>
          </footer>
        </article>`,
    };
  }
  function providerView(s) { const providers = s.status?.providers || []; if (!providers.length) return '<p class="model-empty">尚未读取到模型提供方。</p>';
    const tasks = visible(s).filter(task => !coreReply(task)), filtered = !!(s.query || s.custom || s.lane !== "all" || s.providerFilter);
    const panels = providers.filter(provider => !s.providerFilter || s.providerFilter === provider.id).map(provider => {
      const capable = tasks.filter(task => providerSupportsTask(task, provider));
      const routed = tasks.filter(task => providerFor(task, s.drafts.get(task.kind)) === provider.id);
      if (filtered && !routed.length && s.providerFilter !== provider.id) return "";
      const caps = provider.supports_video_relay && !provider.capabilities.includes("video")
        ? [...provider.capabilities, "video_relay"] : provider.capabilities;
      return `<article class="model-provider-panel"><header><span><strong>${esc(provider.id)}</strong><em>${routed.length} / ${capable.length} 项任务走这里</em></span>
          <span class="model-state">上限 ${provider.max_output_tokens}</span></header>
        ${provider.model ? `<p class="model-provider-model">${esc(provider.model)}</p>` : ""}
        <p class="model-provider-caps">${caps.map(cap => `<small>${esc(capabilityLabel(cap))}</small>`).join("") || "<small>无能力声明</small>"}</p>
         <ul class="model-provider-tasks">${routed.map(task => { const info = taskName(task.kind);
           return `<li><button type="button" data-model-open="${esc(task.kind)}" aria-label="编辑 ${esc(info.label)} 的模型配置">${esc(info.label)}</button></li>`; }).join("") || '<li class="model-empty">还没有任务走这个模型提供方。</li>'}</ul>
         ${capable.length > routed.length ? `<p class="model-provider-note">还有 ${capable.length - routed.length} 项能力相符的任务由其他模型提供方承担。</p>` : ""}</article>`; }).filter(Boolean);
    return panels.length ? `<div class="model-providers">${panels.join("")}</div>` : '<p class="model-empty">没有匹配的任务。</p>'; }
  function body(s) { if (!s.status) return s.bad
    ? `<div class="model-empty" role="status"><p>任务配置尚未读取成功，请重新读取。</p><button type="button" class="button primary small" data-model-action="refresh" ${s.loading || s.busy ? "disabled" : ""}>重新读取</button></div>`
    : '<p class="model-empty">角色就绪后显示可用模型任务。</p>';
    if (!snapshot(s).length) return '<p class="model-empty">当前没有可用的模型任务。</p>';
    return s.view === "providers" ? providerView(s) : routingList(s); }
  function syncInput(kind) { const s = state; if (!root || !s) return;
    const slot = root.querySelector(".model-queue-slot");
    if (slot) {
      const hadQueue = Boolean(slot.querySelector?.(".model-queue"));
      const nextQueue = queue(s);
      slot.innerHTML = nextQueue;
      if (!hadQueue && nextQueue && useLiveDom() && !isReducedMotion()) {
        slot.querySelector?.(".model-queue")?.classList.add("is-entering");
      }
    }
    const task = taskOf(s, kind), draft = s.drafts.get(kind);
    const counter = root.querySelector(`[data-model-prompt-count="${kind}"]`);
    if (counter && task && draft) counter.textContent = `${String(effective(task, draft, "prompt") || "").length} / 8000`;
    const save = [...root.querySelectorAll('[data-model-action="save-one"]')].find(button => button.dataset.modelKind === kind);
    if (save && task && draft) { save.disabled = !draft.pending && (draft.stale || !dirty(task, draft)); save.textContent = draft.pending ? "核对保存" : "保存"; } }
  /* ---------- functional actions ---------- */
  async function refresh(options = {}) { const s = state, ticket = version; if (!s || s.loading || s.busy || (s.staleBusy && !options?.allowStaleBusy)) return; s.loading = true; s.notice = "正在读取任务配置…"; render();
    try { const data = await api("GET", taskPath, {layer: s.layer || "role"}, TASK_CONFIG_TIMEOUT_MS); if (!current(ticket, s)) return; setStatus(s, data); s.bad = false; s.denied = false; s.notice = "已读取当前任务配置。"; }
    catch (err) { if (!current(ticket, s)) return;
      /* 失败后的页面只能显示错误与重试入口，不能把上一次的任务路由、Provider
         和可编辑草稿继续当成当前真实配置。未提交草稿和待核对保存仍保留，
         下一次成功读取会由 setStatus() 按令牌重新核对。 */
      s.status = null;
      s.selection = [];
      s.expanded = null;
      for (const draft of s.drafts.values()) {
        if (draft && (draft.touched || draft.pending)) draft.stale = true;
      }
      s.bad = true; s.denied = false; s.notice = fail(err, "无法读取任务配置，请点击重新读取。"); }
    finally {
      s.loading = false;
      if (current(ticket, s)) {
        render();
        if (pendingTaskFocus && s.status) {
          const queued = pendingTaskFocus;
          pendingTaskFocus = null;
          focusTask(queued.kind, { openInspector: queued.openInspector });
        }
        maybeFlushPendingRepeatCardFocus(s);
      }
    } }
  async function reloadConflict(s, ticket) {
    const data = await api("GET", taskPath, {layer: s.layer || "role"}, TASK_CONFIG_TIMEOUT_MS);
    if (!current(ticket, s)) return false;
    setStatus(s, data); s.denied = false;
    const conflict = snapshot(s).find(task => s.drafts.get(task.kind)?.stale && !s.drafts.get(task.kind)?.pending);
    if (conflict) {
      s.sub = "cfg"; s.view = "tasks"; s.drawer = null; s.expanded = conflict.kind;
      s.query = ""; s.providerFilter = null; s.custom = null; s.lane = "all";
    }
    return true;
  }
  async function rebase(s, kind) {
    const ticket = version; s.busy = true; s.notice = "正在核对最新配置…"; render();
    try {
      if (!await reloadConflict(s, ticket)) return;
      const task = taskOf(s, kind), draft = s.drafts.get(kind);
      if (!task || !draft || draft.pending || draft.layer !== (task.configuration_layer || "role")) return;
      draft.token = task.edit_token; draft.base = newDraft(task).base; draft.stale = false; draft.conflicts = [];
      s.notice = "已读取最新配置并保留草稿，点击保存后生效。"; s.bad = false;
    } catch (err) { if (current(ticket, s)) { s.bad = true; s.notice = fail(err, "未能读取最新配置，请重新读取后再核对。"); } }
    finally { s.busy = false; if (current(ticket, s)) render(); }
  }
  async function saveTasks(s, kinds) {
    if (s.busy || s.loading) return;
    if (s.denied) { s.bad = true; s.notice = "当前尚未读取到任务配置，请先点击重新读取。"; render(); return; }
    const entries = kinds.map(kind => ({kind, task: taskOf(s, kind), draft: s.drafts.get(kind)}))
      .filter(item => item.task && item.draft);
    const pending = entries.filter(item => item.draft.pending);
    const unsaved = entries.filter(item => !item.draft.pending && !item.draft.stale && dirty(item.task, item.draft));
    const stale = entries.filter(item => !item.draft.pending && item.draft.stale);
    if (!pending.length && !unsaved.length) {
      s.bad = true;
      s.notice = stale.length ? `${stale.length} 项草稿已过期，请核对最新配置后再保存。`
        : "这些任务没有待保存的改动。";
      render(); return;
    }
    const ticket = version; s.busy = true; s.bad = false;
    s.notice = pending.length && !unsaved.length ? `正在核对 ${pending.length} 项原保存结果…`
      : `正在保存 ${pending.length + unsaved.length} 项任务路由…`;
    render();
    const failed = []; let saved = 0, confirmed = 0, conflict = false, layerChanged = false;
    for (const kind of pending.concat(unsaved).map(item => item.kind)) {
      if (ticket !== version) return;
      const task = taskOf(s, kind), draft = s.drafts.get(kind); if (!task || !draft) continue;
      let payload = draft.pending;
      if (!payload) {
        const patch = patchFor(task, draft);
        if (!validatePatch(task, draft, patch)) { failed.push(`${taskName(kind).label}：${limitProblem(s, task, draft) || "字段校验未通过"}`); continue; }
        payload = {kind, layer: draft.layer, operation_key: crypto.randomUUID(), edit_token: draft.token, ...patch};
        draft.pending = payload; storePending(kind, payload); render();
      }
      try { const result = await configureTask(payload);
        if (ticket !== version) return;
        if (result?.task?.kind !== kind || typeof result.replayed !== "boolean") throw failure("invalid_response");
        storePending(kind, null); draft.pending = null;
        if (result.task.configuration_layer && result.task.configuration_layer !== s.layer) {
          layerChanged = true;
        } else {
          const index = s.status.tasks.findIndex(t => t.kind === kind); if (index >= 0) s.status.tasks[index] = result.task;
          s.drafts.set(kind, newDraft(result.task));
        }
        saved++; if (result.replayed) confirmed++;
      } catch (err) { if (ticket !== version) return;
        if (err.confirmed) { storePending(kind, null); draft.pending = null;
          if ((err.code || err.message) === "configuration_revision_conflict") { draft.stale = true; conflict = true; } }
        failed.push(`${taskName(kind).label}：${fail(err, "保存未通过")}`); }
      render();
    }
    if (ticket !== version) return;
    if (conflict) { try { await reloadConflict(s, ticket); } catch { /* Keep the draft locked until a successful read. */ } }
    if (ticket !== version) return;
    if (layerChanged) { s.busy = false; await refresh(); if (!s.bad) s.notice = "当前作用域已重新读取，请核对保留的草稿。"; return; }
    s.busy = false; s.bad = failed.length > 0;
    const leftPending = kinds.reduce((count, kind) => count + (s.drafts.get(kind)?.pending ? 1 : 0), 0);
    const recovery = leftPending
      ? `其中 ${leftPending} 项保存结果仍待核对；可再次点击全部保存复用原操作键重试。`
      : conflict ? "有冲突的字段已标出，请核对后继续保存。"
      : "改动仍保留，可修改后继续保存。";
    if (failed.length) {
      s.notice = `已保存 ${saved} 项；${failed.length} 项未通过：${failed.join("；")} ${recovery}`;
    } else {
      s.notice = confirmed && saved === confirmed
        ? `原保存已确认（${confirmed} 项）。下一次任务会采用当前配置。`
        : `已保存 ${saved} 项。下一次启动的任务会采用当前配置。`;
      s.bad = false;
    }
    if (saved > 0) modelsEmitConfigChanged({ domain: "fn" });
    render(); }
  async function retry(s, kind) { return saveTasks(s, [kind]); }
  async function saveGlobalDefaults(s) {
    const g = globalDefaultsInfo(s);
    /* 全局默认 / 后台思考强度 / 后台流式策略 / 温度卡共用同一个保存接口，合并判断是否有未保存改动。 */
    if (!g.editable || s.globalBusy || s.loading || s.denied) return;
    if (!globalDefaultsDirty(s) && !temperatureDirty(s) && !reasoningPolicyDirty(s) && !streamingPolicyDirty(s)) return;
    const draft = s.globalDraft || makeGlobalDraft(g);
    if (!supportsFallbackChain(s) && draft.provider_id && draft.fallback_provider_id === draft.provider_id) {
      s.globalBad = true;
      s.globalNotice = "全局备用模型不能与全局主模型相同，请更换备用模型或清空。";
      render();
      return;
    }
    const capState = parseThinkingOutputCap(draft.background_thinking_max_output_tokens);
    if (!capState.valid) {
      s.globalBad = true;
      s.globalNotice = capState.error;
      render();
      return;
    }
    const ticket = version;
    s.globalBusy = true; s.globalBad = false; s.globalNotice = "正在保存陪伴通用模型…"; render();
    try {
      const result = await api("POST", taskPath + "/defaults", {
        provider_id: draft.provider_id,
        ...(supportsFallbackChain(s)
          ? {fallback_provider_ids: routeBackups(draft.fallback_provider_id, draft.provider_id)}
          : {fallback_provider_id: draft.fallback_provider_id}),
        /* 留空/无效一律按"沿用 Provider 默认"清除，避免把 NaN 送进配置。 */
        conversation_temperature: temperatureDraft(draft.conversation_temperature) ?? "",
        background_temperature_locked: Boolean(draft.background_temperature_locked),
        background_reasoning_policy: normalizeReasoningPolicy(draft.background_reasoning_policy),
        background_thinking_max_output_tokens: capState.value ?? 0,
        background_streaming_policy: normalizeStreamingPolicy(draft.background_streaming_policy),
      }, TASK_CONFIG_TIMEOUT_MS);
      if (!current(ticket, s)) return;
      if (result?.global_defaults && s.status) s.status.global_defaults = result.global_defaults;
      syncGlobalDraft(s, true);
      s.globalRestartRequired = Boolean(result?.restart_required);
      s.globalBad = false;
      const notes = [result?.restart_required
        ? "陪伴通用模型已保存；当前插件正在运行，重启插件后新全局默认将完全生效。"
        : "陪伴通用模型已保存，所有保持「跟随上级」的任务将采用新的全局默认。"];
      if (result?.fallback_cleared_duplicate) notes.push("已从备用列表移除当前主模型。");
      s.globalNotice = notes.join(" ");
      try {
        const fresh = await api("GET", taskPath, { layer: s.layer || "role" }, TASK_CONFIG_TIMEOUT_MS);
        if (!current(ticket, s)) return;
        setStatus(s, fresh);
        if (result?.global_defaults && (!s.status.global_defaults || !s.status.global_defaults.editable)) {
          s.status.global_defaults = result.global_defaults;
        }
        syncGlobalDraft(s, true);
        modelsEmitConfigChanged({ domain: "fn" });
      } catch {
        modelsEmitConfigChanged({ domain: "fn" });
        // 保存已成功；静默刷新失败时保留已保存的全局默认与成功提示
      }
    } catch (err) {
      if (!current(ticket, s)) return;
      s.globalBad = true;
      s.globalNotice = fail(err, "陪伴通用模型保存失败，请检查配置后重试。");
    } finally {
      s.globalBusy = false;
      if (current(ticket, s)) render();
    }
  }
  const slotDraftOf = (s, g) => {
    const raw = s.slotDraft[g];
    if (typeof raw === "string") return { provider: raw || "__keep__", fallback: "__keep__" };
    if (raw && typeof raw === "object") return { provider: raw.provider || "__keep__", fallback: raw.fallback || "__keep__" };
    return { provider: "__keep__", fallback: "__keep__" };
  };
  function assign(s, providerId) { const kinds = selected(s); if (!providerId || !kinds.length) return;
    if (providerId === "__inherit__") { restoreRouteInherit(s, kinds, ["provider"]); return; }
    const skipped = [], clearedStale = [], shadowed = [];
    const loaded = loadedProviderIds(s);
    const clearStale = s.clearStaleFallback !== false;
    let changed = 0;
    for (const kind of kinds) { const task = taskOf(s, kind), draft = s.drafts.get(kind); if (!task || !draft || draft.pending || draft.stale) continue;
      if (!providerSupportsTask(task, s.status.providers.find(p => p.id === providerId))) { skipped.push(`${taskName(kind).label}（能力不符）`); continue; }
      let taskChanged = false;
      if (draft.values.provider !== providerId || draft.inherited.provider) {
        draft.inherited.provider = false; draft.values.provider = providerId; taskChanged = true;
      }
      if (clearStale) {
        const curFbList = fallbackList(rowFallback(task, draft));
        const nextFbList = curFbList.filter(id => loaded.has(id) && id !== providerId);
        if (nextFbList.length !== curFbList.length) {
          draft.inherited.fallback = false; draft.values.fallback = fallbackText(nextFbList);
          if (task.fields.fallback?.cleared || task.fields.fallback?.replaced) draft.chosen.fallback = true;
          clearedStale.push(taskName(kind).label);
          taskChanged = true;
        }
      }
      if (s.layer === "role" && Array.isArray(task.shadowed_windows) && task.shadowed_windows.length) {
        shadowed.push(taskName(kind).label);
      }
      if (taskChanged) { draft.touched = true; fitLimit(s, task, draft); changed++; }
    }
    const notes = [];
    if (changed) notes.push(`已把 ${changed} 项任务指派给 ${providerId}`);
    if (clearedStale.length) notes.push(`同时清理了 ${clearedStale.length} 项指向失效或冲突模型的备用设置（${clearedStale.join("、")}）`);
    if (skipped.length) notes.push(`${skipped.length} 项已跳过：${skipped.join("、")}`);
    if (shadowed.length) notes.push(`提示：${shadowed.join("、")} 在具体会话层存在覆盖，对应会话将继续优先使用会话覆盖值`);
    s.bad = skipped.length > 0 && changed === 0;
    s.notice = notes.length ? `${notes.join("；")}。${changed ? "记得保存。" : ""}` : "没有任务被改动。";
    render(); }
  function assignFallback(s, choice) { const kinds = selected(s); if (!choice || !kinds.length) return;
    const skipped = [], providerObj = !choice.startsWith("__") ? s.status.providers.find(p => p.id === choice) : null;
    let changed = 0;
    for (const kind of kinds) {
      const task = taskOf(s, kind), draft = s.drafts.get(kind);
      if (!task || !draft || draft.pending || draft.stale) continue;
      if (choice === "__inherit__") {
        if (draft.inherited.fallback) continue;
        draft.inherited.fallback = true; delete draft.chosen.fallback; draft.touched = true; fitLimit(s, task, draft); changed++;
      } else if (choice === "__none__") {
        if (!draft.inherited.fallback && draft.values.fallback === "" && !task.fields.fallback?.cleared && !task.fields.fallback?.replaced) continue;
        draft.inherited.fallback = false; draft.values.fallback = "";
        if (task.fields.fallback?.cleared || task.fields.fallback?.replaced) draft.chosen.fallback = true;
        draft.touched = true; fitLimit(s, task, draft); changed++;
      } else {
        if (!providerSupportsTask(task, providerObj)) { skipped.push(`${taskName(kind).label}（能力不符）`); continue; }
        const curPrimary = providerFor(task, draft);
        if (curPrimary && curPrimary === choice) { skipped.push(`${taskName(kind).label}（与主模型相同）`); continue; }
        if (!draft.inherited.fallback && draft.values.fallback === choice && !task.fields.fallback?.replaced && !task.fields.fallback?.cleared) continue;
        draft.inherited.fallback = false; draft.values.fallback = choice;
        if (task.fields.fallback?.cleared || task.fields.fallback?.replaced) draft.chosen.fallback = true;
        draft.touched = true; fitLimit(s, task, draft); changed++;
      }
    }
    const label = choice === "__inherit__" ? "跟随上级默认" : choice === "__none__" ? "不使用备用模型" : choice;
    s.bad = skipped.length > 0 && changed === 0;
    s.notice = changed
      ? `已将 ${changed} 项任务的备用模型设为「${label}」${skipped.length ? `；${skipped.length} 项已跳过：${skipped.join("、")}` : ""}。记得保存。`
      : (skipped.length ? `没有任务被改动；已跳过：${skipped.join("、")}。` : "没有任务被改动。");
    render(); }
  function setFieldInherit(s, kind, inheritName, checked) {
    const draft = s.drafts.get(kind), task = taskOf(s, kind);
    if (!draft || draft.pending || !task || !taskFields(task).includes(inheritName)) return;
    if (checked && inheritName === "provider" && unfollowableParent(s, task)) {
      s.notice = unfollowableNotice(unfollowableParent(s, task));
      s.bad = false; render(); return;
    }
    draft.inherited[inheritName] = checked;
    if (checked) delete draft.chosen[inheritName];
    draft.touched = true;
    if (checked && (inheritName === "provider" || inheritName === "fallback")) {
      const adjusted = fitLimit(s, task, draft);
      if (adjusted) { s.notice = limitNotice(task, draft, adjusted); s.bad = false; }
    }
    render();
  }
  function discard(s, kinds) { let count = 0;
    for (const kind of kinds) { const task = taskOf(s, kind), draft = s.drafts.get(kind); if (!task || !draft || draft.pending) continue;
      s.drafts.set(kind, newDraft(task)); count++; }
    s.bad = false; s.notice = count ? `已放弃 ${count} 项任务的草稿。` : '没有可放弃的草稿。'; render(); }
  function restoreRouteInherit(s, kinds, routeFields = ["provider", "fallback"], { silent = false } = {}) {
    let count = 0;
    const blocked = [], changedKinds = [];
    let lastFitNotice = "";
    const fieldsToReset = Array.isArray(routeFields) && routeFields.length ? routeFields : ["provider", "fallback"];
    for (const kind of kinds) {
      const task = taskOf(s, kind), draft = s.drafts.get(kind);
      if (!task || !draft || draft.pending || draft.stale || coreReply(task)) continue;
      const allowed = fieldsToReset.filter(name => taskFields(task).includes(name));
      if (!allowed.length) continue;
      if (allowed.includes("provider")) {
        const blockedParent = unfollowableParent(s, task);
        if (blockedParent) {
          blocked.push(`${taskName(kind).label}（${blockedParent.inherited_value ? "上级模型不可用" : "上级主模型为空"}）`);
          continue;
        }
      }
      if (allowed.every(name => draft.inherited[name])) continue;
      for (const name of allowed) {
        draft.inherited[name] = true;
        delete draft.chosen[name];
      }
      draft.touched = true;
      const adjusted = fitLimit(s, task, draft);
      if (adjusted) lastFitNotice = limitNotice(task, draft, adjusted);
      changedKinds.push(kind);
      count++;
    }
    if (!silent) {
      const label = fieldsToReset.length === 1 && fieldsToReset[0] === "provider"
        ? "主模型" : fieldsToReset.length === 1 && fieldsToReset[0] === "fallback" ? "备用模型" : "主/备模型";
      s.bad = blocked.length > 0 && count === 0;
      const baseMsg = count
        ? `已将 ${count} 项任务的${label}改回跟随上级（保留自定义提示词与参数），保存后生效。`
        : "没有需要恢复跟随上级的任务路由。";
      const extra = [
        blocked.length ? `${blocked.length} 项已跳过：${blocked.join("、")}。` : "",
        lastFitNotice,
      ].filter(Boolean).join(" ");
      s.notice = extra ? `${baseMsg} ${extra}` : baseMsg;
      render();
    }
    return { count, blocked, changedKinds };
  }
  async function applyFollowMatrix(s) {
    if (s.busy || s.loading || s.denied) return;
    const { toFollow, toPin } = followMatrixChanges(s);
    if (!toFollow.length && !toPin.length) {
      s.followMatrixOpen = false; s.followMatrixDraft = {};
      s.bad = false; s.notice = "跟随任务配置没有变化。";
      render(); return;
    }
    const followRes = restoreRouteInherit(s, toFollow, ["provider", "fallback"], { silent: true });
    const pinnedKinds = [];
    for (const kind of toPin) {
      const task = taskOf(s, kind), draft = s.drafts.get(kind);
      if (!task || !draft || draft.pending || draft.stale || coreReply(task)) continue;
      const currentPrimary = providerFor(task, draft);
      if (!currentPrimary) continue;
      draft.inherited.provider = false;
      draft.values.provider = currentPrimary;
      draft.touched = true;
      fitLimit(s, task, draft);
      pinnedKinds.push(kind);
    }
    const saveKinds = [...followRes.changedKinds, ...pinnedKinds];
    if (!saveKinds.length) {
      s.bad = followRes.blocked.length > 0;
      s.notice = followRes.blocked.length
        ? `未调整，${followRes.blocked.length} 项已跳过：${followRes.blocked.join("、")}。`
        : "没有可保存的跟随路由改动。";
      render(); return;
    }
    await saveTasks(s, saveKinds);
    const stillDirty = saveKinds.some(kind => {
      const t = taskOf(s, kind), d = s.drafts.get(kind);
      return t && d && (d.pending || dirty(t, d));
    });
    if (!stillDirty) {
      s.followMatrixOpen = false;
      s.followMatrixDraft = {};
      if (followRes.blocked.length) {
        s.notice = `${s.notice} ${followRes.blocked.length} 项已跳过：${followRes.blocked.join("、")}。`;
      }
      render();
    }
  }
  function restoreInherit(s, kinds) { let count = 0; const blocked = [];
    for (const kind of kinds) { const task = taskOf(s, kind), draft = s.drafts.get(kind); if (!task || !draft || draft.pending) continue;
      /* Same guard as the per-field entry points: a blank parent provider keeps
         its failure, so following it would only produce an unsaveable draft. */
      const blockedParent = unfollowableParent(s, task);
      if (blockedParent) {
        blocked.push(`${taskName(kind).label}（${blockedParent.inherited_value ? "上级模型不可用" : "上级主模型为空"}）`);
        continue;
      }
      /* Every field, the output limit included, follows the parent again, so
         there is nothing to re-fit: the ceiling comes from the same layer. */
      for (const name of taskFields(task)) { draft.inherited[name] = true; delete draft.chosen[name]; }
      draft.touched = true; count++; }
    s.bad = false;
    s.notice = (count ? `已把 ${count} 项任务改为跟随上级配置，保存后生效。` : '没有可调整的任务。')
      + (blocked.length ? `${count ? "" : " "}${blocked.length} 项已跳过：${blocked.join("、")}。` : "");
    render(); }
  function stepInspector(s, delta) {
    if (!s.expanded) return;
    const list = visible(s);
    const idx = list.findIndex(item => item.kind === s.expanded);
    const next = list[idx + delta];
    if (next) {
      closeFallbackPopover(s, { restoreFocus: false, silent: true });
      s.expanded = next.kind;
      render();
    }
  }
  /* ---------- functional events ---------- */
  function fnInput(event) { const s = state; if (!s || s.busy || s.loading || s.denied) return; const target = event.target;
    if (target.matches("[data-fb-pop-search]")) {
      if (!s.fbPop) return;
      if (event.type === "change" && target.value === (s.fbPop.query || "")) return;
      s.fbPop.query = target.value;
      if (event.isComposing) return;
      s.fbPop.activeIndex = 0;
      if (useLiveDom() && patchFbPopoverInPlace(s)) return;
      const selStart = typeof target.selectionStart === "number" ? target.selectionStart : target.value.length;
      const selEnd = typeof target.selectionEnd === "number" ? target.selectionEnd : selStart;
      render();
      const next = root.querySelector("[data-fb-pop-search]");
      if (next) { next.focus(); try { next.setSelectionRange(selStart, selEnd); } catch {} }
      return;
    }
    if (target.matches("[data-fb-pop-source]")) {
      if (event.type !== "change" || !s.fbPop) return;
      s.fbPop.source = target.value;
      s.fbPop.activeIndex = 0;
      if (useLiveDom() && patchFbPopoverInPlace(s)) return;
      render();
      root.querySelector("[data-fb-pop-source]")?.focus();
      return;
    }
    if (target.matches("[data-fallback-add]")) {
      if (event.type === "change") fallbackChainInput(s, target, "add", target.value);
      return;
    }
    /* The policy pane owns toggles and selects, so it gets every input event. */
    if (s.sub === "pol") { event.type === "change" ? ruleChange(s, event) : ruleInput(s, event); return; }
    if (target.matches("[data-temp-range]")) {
      if (s.globalBusy) return;
      const g = globalDefaultsInfo(s);
      s.globalDraft ||= makeGlobalDraft(g);
      s.globalDraft.conversation_temperature = String(target.value);
      s.globalNotice = ""; s.globalBad = false;
      syncTemperatureInputs(s);
      /* 松手（change）才重绘，拖动过程保持 DOM 不变。 */
      if (event.type === "change") render();
      return;
    }
    if (target.matches("[data-repeat-model-field]")) {
      if (event.type !== "change") return;
      s.groupRepeat ||= createGroupRepeatState();
      const gr = s.groupRepeat;
      if (gr.busy || gr.loading || !gr.data?.settings) return;
      gr.draft ||= groupRepeatDraftFrom(gr.data.settings);
      const field = target.dataset.repeatModelField;
      if (field === "group_repeat_interrupt_provider_id") {
        gr.draft.group_repeat_interrupt_provider_id = String(target.value ?? "").trim();
      } else if (field === "group_repeat_interrupt_thinking_effort") {
        gr.draft.group_repeat_interrupt_thinking_effort = normalizeGroupRepeatThinking(target.value);
      } else {
        return;
      }
      gr.notice = "";
      gr.bad = false;
      render();
      return;
    }
    if (target.matches("[data-global-default-field]")) {
      if (event.type !== "change" || s.globalBusy) return;
      const g = globalDefaultsInfo(s);
      s.globalDraft ||= makeGlobalDraft(g);
      /* 开关读 checked，其余读 value：两者混用会把 false 写成字符串 "on"。 */
      const field = target.dataset.globalDefaultField;
      const isSwitch = field === "background_temperature_locked" || target.type === "checkbox";
      s.globalDraft[field] = isSwitch
        ? Boolean(target.checked)
        : (field === "background_reasoning_policy"
          ? normalizeReasoningPolicy(target.value)
          : (field === "background_streaming_policy" ? normalizeStreamingPolicy(target.value) : target.value));
      s.globalNotice = ""; s.globalBad = false;
      if (field === "conversation_temperature" && event.type === "input") { syncTemperatureInputs(s); return; }
      if (field === "provider_id" && supportsFallbackChain(s) && target.value) {
        const prevBackups = fallbackList(s.globalDraft.fallback_provider_id);
        const nextBackups = routeBackups(prevBackups, target.value);
        if (nextBackups.length !== prevBackups.length) {
          s.globalDraft.fallback_provider_id = fallbackText(nextBackups);
          s.globalNotice = "已从全局备用列表移除当前主模型。";
        }
      }
      render(); return;
    }
    if (target.matches("[data-follow-task]")) {
      if (event.type !== "change") return;
      const followKind = target.dataset.followTask;
      s.followMatrixDraft ||= seedFollowMatrixDraft(s);
      s.followMatrixDraft[followKind] = Boolean(target.checked);
      render(); return;
    }
    if (target.matches("[data-follow-group-all]")) {
      if (event.type !== "change") return;
      const groupName = target.dataset.followGroupAll;
      const entry = taskGroups(s).find(([name]) => name === groupName);
      if (!entry) return;
      s.followMatrixDraft ||= seedFollowMatrixDraft(s);
      const nextChecked = Boolean(target.checked);
      for (const [itemKind] of entry[1]) {
        const task = taskOf(s, itemKind), draft = s.drafts.get(itemKind);
        if (!task || coreReply(task) || !draft || draft.pending || draft.stale) continue;
        if (nextChecked && unfollowableParent(s, task)) continue;
        s.followMatrixDraft[itemKind] = nextChecked;
      }
      render(); return;
    }
    if (target.matches("[data-model-search]")) {
      if (event.isComposing) return;
      if (event.type === "change" && target.value === (s.query || "")) return;
      const selStart = typeof target.selectionStart === "number" ? target.selectionStart : target.value.length;
      const selEnd = typeof target.selectionEnd === "number" ? target.selectionEnd : selStart;
      s.query = target.value; render();
      const next = root.querySelector("[data-model-search]");
      if (next) { next.focus(); try { next.setSelectionRange(selStart, selEnd); } catch {} } return;
    }
    if (target.matches("[data-model-provider-filter]")) { if (event.type !== "change") return; s.providerFilter = target.value || null; render(); return; }
    if (target.matches("[data-model-slot]")) {
      if (event.type !== "change") return;
      const slot = slotDraftOf(s, target.dataset.modelSlot);
      s.slotDraft[target.dataset.modelSlot] = { ...slot, provider: target.value || "__keep__" };
      render(); return;
    }
    if (target.matches("[data-model-slot-fallback]")) {
      if (event.type !== "change") return;
      const slot = slotDraftOf(s, target.dataset.modelSlotFallback);
      s.slotDraft[target.dataset.modelSlotFallback] = { ...slot, fallback: target.value || "__keep__" };
      render(); return;
    }
    if (target.matches("[data-stale-from]")) { if (event.type !== "change") return; s.staleFrom = target.value; render(); return; }
    if (target.matches("[data-stale-to]")) { if (event.type !== "change") return; s.staleTo = target.value; render(); return; }
    if (target.matches("[data-model-clear-stale-fb]")) { s.clearStaleFallback = Boolean(target.checked); return; }
    if (target.matches("[data-model-assign]")) { if (event.type !== "change") return; assign(s, target.value); target.value = ""; return; }
    if (target.matches("[data-model-assign-fallback]")) { if (event.type !== "change") return; assignFallback(s, target.value); target.value = ""; return; }
    const kind = target.dataset.modelKind;
    if (!kind) return;
    const inheritName = target.dataset.modelInherit;
    if (inheritName) { if (event.type !== "change") return; setFieldInherit(s, kind, inheritName, Boolean(target.checked)); return; }
    const name = target.dataset.modelField; if (!name || !fields.includes(name)) return;
    const draft = s.drafts.get(kind), task = taskOf(s, kind); if (!draft || !task || draft.pending) return;
    if (!taskFields(task).includes(name)) return;
    if ((name === "provider" || name === "fallback") && event.type !== "change") return;
    if (name === "provider" && target.value === "__inherit__") {
      setFieldInherit(s, kind, "provider", true); return;
    }
    draft.values[name] = ["max_output_tokens", "timeout_seconds"].includes(name)
      ? (Number.isFinite(target.valueAsNumber) ? target.valueAsNumber : draft.values[name]) : target.value;
    draft.inherited[name] = false;
    /* The user may deliberately choose the same value the projection shows
       (clearing or confirming a recovered row); remember it so the save emits
       it instead of leaving the old stored row in place. */
    if ((task.fields[name]?.cleared || task.fields[name]?.replaced)
        && draft.values[name] === task.fields[name].value) draft.chosen[name] = true;
    const adjusted = (name === "provider" || name === "fallback") && fitLimit(s, task, draft);
    if (adjusted) { s.notice = limitNotice(task, draft, adjusted); s.bad = false; }
    draft.touched = true;
    if (event.type === "change") {
      if (["prompt", "timeout_seconds", "max_output_tokens"].includes(name)) {
        syncInput(kind);
        renderAfterChange();
      } else {
        render();
      }
    } else syncInput(kind); }
  function fnClick(event) { const s = state; if (!s) return;
    const popOpen = event.target.closest("[data-fb-pop-open]");
    if (popOpen) {
      const popKey = popOpen.dataset.fbPopOpen || "";
      if (!popKey) return;
      const mode = popOpen.dataset.fbPopMode === "ensure" ? "ensure" : "toggle";
      openFallbackPopover(s, popKey, { mode });
      return;
    }
    if (event.target.closest("[data-fb-pop-close]")) {
      closeFallbackPopover(s, { restoreFocus: true });
      return;
    }
    if (event.target.closest("[data-fb-pop-search-clear]")) {
      if (!s.fbPop) return;
      s.fbPop.query = "";
      s.fbPop.activeIndex = 0;
      if (useLiveDom() && patchFbPopoverInPlace(s)) return;
      render();
      root.querySelector?.("[data-fb-pop-search]")?.focus?.();
      return;
    }
    const popToggle = event.target.closest("[data-fb-pop-toggle]");
    if (popToggle) {
      fallbackChainInput(s, popToggle, "toggle", popToggle.dataset.fbPopToggle, s.fbPop?.key || "", { fromPopover: true });
      return;
    }
    const backupAction = event.target.closest("[data-fallback-chain-action]");
    if (backupAction) { fallbackChainInput(s, backupAction, backupAction.dataset.fallbackChainAction, backupAction.dataset.fallbackChainIndex); return; }
    if (s.fbPop && !event.target.closest("[data-fb-picker]") && !event.target.closest("[data-fb-popover]")) {
      const labelEl = event.target.closest("label[for]");
      const labelFor = labelEl?.htmlFor || labelEl?.getAttribute?.("for") || "";
      const openTrigger = findFbTriggerEl(s.fbPop.key);
      if (labelFor && openTrigger && openTrigger.id === labelFor) return;
      closeFallbackPopover(s, { restoreFocus: false, silent: true });
      if (!event.target.closest("button, a, input, select, textarea, label, [data-model-open], [data-provider-pill]")) {
        if (!useLiveDom()) render();
        return;
      }
    }
    if (event.target.closest("[data-drawer-close]")) { clearTransientOverlays(s, { drawer: true, fbPop: true }); render(); return; }
    if (event.target.closest("[data-inspector-close]")) { clearTransientOverlays(s, { drawer: false, expanded: true, fbPop: true }); render(); return; }
    const step = event.target.closest("[data-inspector-step]");
    if (step) { stepInspector(s, Number(step.dataset.inspectorStep) || 0); return; }
    const openPol = event.target.closest("[data-open-policy]");
    if (openPol) { clearTransientOverlays(s, { drawer: true, expanded: true, fbPop: true }); s.pol = openPol.dataset.openPolicy; normalizePolicyMode(s); s.sub = "pol"; render(); return; }
    const pill = event.target.closest("[data-provider-pill]");
    if (pill) { closeFallbackPopover(s, { restoreFocus: false, silent: true }); s.expanded = null; s.drawer = s.drawer === pill.dataset.providerPill ? null : pill.dataset.providerPill; render(); return; }
    const goto = event.target.closest("[data-drawer-goto]");
    if (goto) { clearTransientOverlays(s, { drawer: true, fbPop: true }); s.sub = "cfg"; s.view = "tasks"; s.providerFilter = goto.dataset.drawerGoto; render(); return; }
    const sub = event.target.closest("[data-model-sub]");
    if (sub) { clearTransientOverlays(s, { drawer: false, expanded: true, fbPop: true }); s.sub = sub.dataset.modelSub === "map" ? "cfg" : sub.dataset.modelSub; if (s.sub === "pol") normalizePolicyMode(s); render(); return; }
    const layer = event.target.closest("[data-model-layer]");
    if (layer) {
      if (s.staleBusy) return;
      const selectedLayer = layer.dataset.modelLayer;
      if (selectedLayer === s.layer || selectedLayer === "window" && !windowAvailable) return;
      const pending = [...s.drafts.entries()].some(([kind, draft]) => draft.pending || taskOf(s, kind) && dirty(taskOf(s, kind), draft));
      if (pending) { s.bad = true; s.notice = "请先保存或放弃当前范围的改动，再切换配置作用域。"; render(); return; }
      clearTransientOverlays(s, { drawer: true, expanded: true, fbPop: true });
      s.layer = selectedLayer; s.status = null; s.drafts.clear(); s.selection = []; s.followMatrixOpen = false; s.followMatrixDraft = {}; s.pausedRuleSnapshot = null; refresh(); return;
    }
    const policyMode = event.target.closest("[data-model-pm]");
    if (policyMode) { closeFallbackPopover(s, { restoreFocus: false, silent: true }); s.pm = policyMode.dataset.modelPm; normalizePolicyMode(s); render(); return; }
    if (event.target.closest("[data-stale-scan]")) { void scanStaleModels(s); return; }
    if (event.target.closest("[data-stale-replace]")) { void replaceStaleModel(s); return; }
    if (event.target.closest("[data-stale-banner-toggle]")) { toggleStaleBanner(s); return; }
    if (event.target.closest("[data-stale-receipt-toggle]")) { s.staleReceiptOpen = !(s.staleReceiptOpen !== false); render(); return; }
    const staleLocate = event.target.closest("[data-stale-locate]");
    if (staleLocate) { focusTask(staleLocate.dataset.staleLocate, { openInspector: true }); return; }
    const staleExtFocus = event.target.closest("[data-stale-ext-focus]");
    if (staleExtFocus) {
      window.CompanionNativeExtensionPanel?.focusField?.(
        staleExtFocus.dataset.staleExtFocus,
        staleExtFocus.dataset.staleExtField || "",
        { onlyGroup: "" },
      );
      return;
    }
    const topAction = event.target.closest("[data-model-action]")?.dataset.modelAction;
    if (topAction === "refresh") {
      refresh();
      if (repeatConfigPath() && !groupRepeatDirty(s.groupRepeat)) void groupRepeatRefresh(s, { silent: true });
      return;
    }
    const openOverviewPol = event.target.closest("[data-model-open-pol]");
    if (openOverviewPol) {
      clearTransientOverlays(s, { drawer: true, expanded: true, fbPop: true });
      if (openOverviewPol.dataset.modelOpenPol) s.pol = openOverviewPol.dataset.modelOpenPol;
      normalizePolicyMode(s);
      s.sub = "pol";
      render();
      return;
    }
    if (event.target.closest("[data-model-rules-pause-all]")) { void toggleAllReplacementRules(s, true); return; }
    if (event.target.closest("[data-model-rules-resume-all]")) { void toggleAllReplacementRules(s, false); return; }
    if (s.sub === "pol") { ruleClick(s, event); return; }
    if (event.target.closest("[data-repeat-jump-group]")) {
      if (typeof window.CompanionSettings?.openPath === "function") {
        event.stopPropagation?.();
        void window.CompanionSettings.openPath(["conversation", GROUP_REPEAT_CONFIG_GROUP, "group_repeat_interrupt_mode"].join("."));
      }
      return;
    }
    if (event.target.closest("[data-repeat-model-save]")) { void saveGroupRepeat(s); return; }
    if (event.target.closest("[data-repeat-model-retry]")) { void groupRepeatRefresh(s, { force: true }); return; }
    if (event.target.closest("[data-repeat-model-reset]")) {
      if (s.groupRepeat?.data?.settings) {
        s.groupRepeat.draft = groupRepeatDraftFrom(s.groupRepeat.data.settings);
        s.groupRepeat.notice = "";
        s.groupRepeat.bad = false;
        render();
      }
      return;
    }
    if (event.target.closest("[data-global-default-save]")) { void saveGlobalDefaults(s); return; }
    if (event.target.closest("[data-global-default-reset]")) {
      const g = globalDefaultsInfo(s);
      s.globalDraft ||= makeGlobalDraft(g);
      s.globalDraft.provider_id = g.provider_id;
      s.globalDraft.fallback_provider_id = g.fallback_provider_id;
      s.globalNotice = ""; s.globalBad = false; render(); return;
    }
    /* 后台思考强度卡独立保存/重置：重置只恢复思考强度与输出上限覆盖，不动全局默认与温度草稿。 */
    if (event.target.closest("[data-reasoning-save]")) { void saveGlobalDefaults(s); return; }
    if (event.target.closest("[data-reasoning-reset]")) {
      const g = globalDefaultsInfo(s);
      s.globalDraft ||= makeGlobalDraft(g);
      s.globalDraft.background_reasoning_policy = g.background_reasoning_policy;
      s.globalDraft.background_thinking_max_output_tokens = g.background_thinking_max_output_tokens === null
        ? ""
        : String(g.background_thinking_max_output_tokens);
      s.globalNotice = ""; s.globalBad = false; render(); return;
    }
    if (event.target.closest("[data-thinking-cap-clear]")) {
      const g = globalDefaultsInfo(s);
      s.globalDraft ||= makeGlobalDraft(g);
      s.globalDraft.background_thinking_max_output_tokens = "";
      s.globalNotice = ""; s.globalBad = false; render(); return;
    }
    /* 后台流式策略卡独立保存/重置：重置只恢复后台流式策略。 */
    if (event.target.closest("[data-streaming-save]")) { void saveGlobalDefaults(s); return; }
    if (event.target.closest("[data-streaming-reset]")) {
      const g = globalDefaultsInfo(s);
      s.globalDraft ||= makeGlobalDraft(g);
      s.globalDraft.background_streaming_policy = g.background_streaming_policy;
      s.globalNotice = ""; s.globalBad = false; render(); return;
    }
    /* 温度卡自己的保存/重置：重置只丢弃温度改动，不动已选好的主/备用模型与思考强度。 */
    if (event.target.closest("[data-temp-save]")) { void saveGlobalDefaults(s); return; }
    if (event.target.closest("[data-temp-reset]")) {
      const g = globalDefaultsInfo(s);
      s.globalDraft ||= makeGlobalDraft(g);
      s.globalDraft.conversation_temperature = g.conversation_temperature === null ? "" : String(g.conversation_temperature);
      s.globalDraft.background_temperature_locked = g.background_temperature_locked;
      s.globalNotice = ""; s.globalBad = false; render(); return;
    }
    /* 对话温度的开关只切换"要不要写这个键"，数值留在输入框里不丢。 */
    if (event.target.closest("[data-conversation-temperature-switch]")) {
      const g = globalDefaultsInfo(s);
      s.globalDraft ||= makeGlobalDraft(g);
      if (event.target.checked) {
        const kept = s.globalDraft.conversation_temperature == null ? "" : String(s.globalDraft.conversation_temperature);
        s.globalDraft.conversation_temperature = temperatureDraft(kept) === null ? "0.75" : kept;
      } else {
        s.globalDraft.conversation_temperature = "";
      }
      render(); return;
    }
    if (event.target.closest("[data-follow-matrix-toggle]")) {
      s.followMatrixOpen = !s.followMatrixOpen;
      s.followMatrixDraft = s.followMatrixOpen ? seedFollowMatrixDraft(s) : {};
      render(); return;
    }
    if (event.target.closest("[data-follow-matrix-cancel]")) {
      s.followMatrixOpen = false; s.followMatrixDraft = {};
      render(); return;
    }
    const followAllToggle = event.target.closest("[data-follow-matrix-all]");
    if (followAllToggle) {
      const nextChecked = followAllToggle.dataset.followMatrixAll === "1";
      s.followMatrixDraft ||= seedFollowMatrixDraft(s);
      for (const task of nonCoreTasks(s)) {
        const draft = s.drafts.get(task.kind);
        if (!draft || draft.pending || draft.stale) continue;
        if (nextChecked && unfollowableParent(s, task)) continue;
        s.followMatrixDraft[task.kind] = nextChecked;
      }
      render(); return;
    }
    if (event.target.closest("[data-follow-matrix-apply]")) { void applyFollowMatrix(s); return; }
    if (event.target.closest("[data-global-follow-all]")) {
      restoreRouteInherit(s, nonCoreTasks(s).map(task => task.kind));
      return;
    }
    const rowFollow = event.target.closest("[data-model-route-follow]");
    if (rowFollow) {
      if (s.busy || s.loading || s.denied) return;
      restoreRouteInherit(s, [rowFollow.dataset.modelRouteFollow]);
      return;
    }
    if (event.target.closest("[data-model-quick-toggle]")) {
      const opening = !s.quickOpen;
      s.quickOpen = opening;
      if (!toggleQuickBoxLive(s, opening)) render();
      return;
    }
    const quickGroup = event.target.closest("[data-quick-group]");
    if (quickGroup) {
      const g = quickGroup.dataset.quickGroup;
      const wasOpen = s.quickOpen;
      s.quickOpen = true;
      s.expOpen[g] = true;
      if (!wasOpen && toggleQuickBoxLive(s, true, g)) return;
      render();
      flashQuickCard(g);
      return;
    }
    if (event.target.closest("[data-model-legend-toggle]")) {
      s.legendOpen = !s.legendOpen;
      if (!toggleLegendLive(s)) render();
      return;
    }
    const groupToggle = event.target.closest("[data-model-group-toggle]");
    if (groupToggle) {
      const gk = groupToggle.dataset.modelGroupToggle;
      s.groupCollapsed[gk] = !s.groupCollapsed[gk];
      if (!toggleRouteGroupLive(s, gk)) render();
      return;
    }
    const advToggle = event.target.closest("[data-adv-toggle]");
    if (advToggle) {
      event.preventDefault?.();
      const k = advToggle.dataset.advToggle;
      const opening = !s.advOpen[k];
      s.advOpen[k] = opening;
      if (!toggleAdvLive(s, k, opening)) {
        render();
        if (opening) scrollAdvIntoView();
      }
      return;
    }
    const resetInherit = event.target.closest("[data-model-inherit-reset]");
    if (resetInherit) { setFieldInherit(s, resetInherit.dataset.modelKind, resetInherit.dataset.modelInheritReset, true); return; }
    const exp = event.target.closest("[data-model-exp]");
    if (exp) {
      const k = exp.dataset.modelExp;
      s.expOpen[k] = !s.expOpen[k];
      rememberExpanded(s, k);
      if (!toggleQuickExpLive(s, k)) render();
      return;
    }
    const gpick = event.target.closest("[data-model-gpick]");
    if (gpick) { const k = gpick.dataset.modelGpick;
      const kinds = (k.startsWith("lane:") ? snapshot(s).filter(t => t.lane === k.slice(5))
        : (taskGroups(s).find(([name]) => name === k) || [null, []])[1].map(([kind]) => taskOf(s, kind)).filter(Boolean))
        .filter(t => !coreReply(t) && shown(s, t)).map(t => t.kind);
      if (kinds.length) { const all = kinds.every(kind => s.selection.includes(kind));
        s.selection = all ? s.selection.filter(kind => !kinds.includes(kind)) : Array.from(new Set(s.selection.concat(kinds)));
        s.rule.report = null;
        if (!syncSelectionInPlace(s)) render(); } return; }
    const mapPick = event.target.closest("[data-map-pick]");
    if (mapPick) { const kind = mapPick.dataset.mapPick;
      s.selection = s.selection.includes(kind) ? s.selection.filter(item => item !== kind) : s.selection.concat(kind);
      s.rule.report = null; if (!syncSelectionInPlace(s)) render(); return; }
    /* Clicking any task opens its right-side Inspector Drawer cleanly. */
    const openTask = event.target.closest("[data-model-open]");
    if (openTask) { const kind = openTask.dataset.modelOpen, wasTaskList = s.sub === "cfg" && s.view === "tasks";
      closeFallbackPopover(s, { restoreFocus: false, silent: true });
      s.sub = "cfg"; s.view = "tasks"; s.drawer = null; s.expanded = wasTaskList && s.expanded === kind ? null : kind; render();
      return; }
    const mapClear = event.target.closest("[data-map-clear]");
    if (mapClear) { s.selection = []; s.rule.report = null; if (!syncSelectionInPlace(s)) render(); return; }
    const reportClose = event.target.closest("[data-map-report-close]");
    if (reportClose) { if (!closeReportLive(s)) { s.rule.report = null; render(); } return; }
    const mapTest = event.target.closest("[data-map-test]"); if (mapTest) { runMapTest(s); return; }
    const providerTest = event.target.closest("[data-provider-test]");
    if (providerTest) { probeProvider(s, providerTest.dataset.providerTest); return; }
    const cm = event.target.closest("[data-model-cm]"); if (cm) { s.quickOpen = cm.dataset.modelCm === "quick"; render(); return; }
    const av = event.target.closest("[data-model-av]"); if (av) { s.av = av.dataset.modelAv; render(); return; }
    const af = event.target.closest("[data-model-af]");
    if (af) { const id = af.dataset.modelAf; s.custom = id === "all" ? null : id === "own" ? "custom" : id; render(); return; }
    const slotApply = event.target.closest("[data-model-slot-apply]"); if (slotApply) { applySlot(s, slotApply.dataset.modelSlotApply); return; }
    const pick = event.target.closest("[data-model-pick]");
    if (pick) { const kind = pick.dataset.modelPick; s.selection = s.selection.includes(kind) ? s.selection.filter(item => item !== kind) : s.selection.concat(kind); s.rule.report = null; if (!syncSelectionInPlace(s)) render(); return; }
    const custom = event.target.closest("[data-model-custom]");
    if (custom) { const id = custom.dataset.modelCustom; s.custom = id === "all" ? null : id; render(); return; }
    const lane = event.target.closest("[data-model-lane]");
    if (lane) { s.lane = lane.dataset.modelLane; render(); return; }
    const view = event.target.closest("[data-model-view]");
    if (view) { s.view = view.dataset.modelView; render(); return; }
    const action = topAction; if (!action || s.busy) return;
    if (action === "clear-selection") { s.selection = []; s.rule.report = null; if (!syncSelectionInPlace(s)) render(); return; }
    if (action === "inherit-route") { restoreRouteInherit(s, selected(s)); return; }
    if (action === "inherit") { restoreInherit(s, selected(s)); return; }
    if (action === "discard-all") { discard(s, selected(s).length ? selected(s) : snapshot(s).map(task => task.kind)); return; }
    if (action === "save-all") { const kinds = snapshot(s).map(task => task.kind); saveTasks(s, kinds); return; }
    const kind = event.target.closest("[data-model-action]")?.dataset.modelKind; if (!kind || s.busy || s.loading) return;
    const draft = s.drafts.get(kind); if (!draft) return;
    if (action === "save-one") { saveTasks(s, [kind]); return; }
    if (action === "restore-one") { restoreInherit(s, [kind]); return; }
    if (action === "discard") { s.drafts.set(kind, newDraft(taskOf(s, kind))); s.notice = "草稿已放弃。"; s.bad = false; render(); }
    if (action === "rebase") { rebase(s, kind); return; }
    if (action === "retry") { retry(s, kind); return; } }
  /* ---------- voice model (SSOT single editing center + dual-scope) ---------- */
  const VOICE_CONFIG_GROUP = "conversation" + ".presentation";
  const VOICE_MAX_FALLBACKS = 5;
  const VOICE_FIELD_LABELS = {
    voice_provider_id: "通用 TTS 扩展",
    voice_zh_provider_id: "中文 TTS 扩展",
    voice_ja_provider_id: "日语 TTS 扩展",
    voice_en_provider_id: "英语 TTS 扩展",
    voice_fallback_provider_ids: "语音备用模型顺序",
    voice_zh_fallback_provider_ids: "中文语音备用模型顺序",
    voice_ja_fallback_provider_ids: "日语语音备用模型顺序",
    voice_en_fallback_provider_ids: "英语语音备用模型顺序",
    voice_private_zh_provider_id: "私聊 · 中文 TTS",
    voice_private_ja_provider_id: "私聊 · 日语 TTS",
    voice_private_en_provider_id: "私聊 · 英语 TTS",
    voice_group_zh_provider_id: "群聊 · 中文 TTS",
    voice_group_ja_provider_id: "群聊 · 日语 TTS",
    voice_group_en_provider_id: "群聊 · 英语 TTS",
    voice_timeout_seconds: "合成超时（秒）",
  };
  const VOICE_FALLBACK_LANGS = ["zh", "ja", "en"];
  const VOICE_FALLBACK_KEYS = ["general", "zh", "ja", "en"];
  const voiceFallbackFieldName = which => (
    VOICE_FALLBACK_LANGS.includes(which) ? `voice_${which}_fallback_provider_ids` : "voice_fallback_provider_ids"
  );
  const voiceFallbackDraftKey = which => (
    VOICE_FALLBACK_LANGS.includes(which) ? `${which}_fallback_provider_ids` : "fallback_provider_ids"
  );
  const voiceFallbackChainKey = which => (
    VOICE_FALLBACK_LANGS.includes(which) ? `${which}_fallback_chain` : "fallback_chain"
  );
  const makeVoiceFallbackUiMap = fill => ({ general: fill, zh: fill, ja: fill, en: fill });
  let voiceFbDragState = null;
  const parseVoiceFallbackChain = raw => {
    const items = Array.isArray(raw)
      ? raw
      : String(raw ?? "").split(/[,，;；\r\n]+/);
    const seen = new Set(), out = [];
    for (const part of items) {
      const id = String(part ?? "").trim();
      if (!id || seen.has(id)) continue;
      seen.add(id);
      out.push(id);
      if (out.length >= VOICE_MAX_FALLBACKS) break;
    }
    return out;
  };
  const formatVoiceFallbackChain = list => parseVoiceFallbackChain(list).join(", ");
  const voiceProviderDisplay = (providers, id) => {
    const clean = String(id ?? "").trim();
    if (!clean) return "";
    const item = (providers || []).find(p => p.id === clean);
    return item ? [item.id, item.model, item.voice].filter(Boolean).join(" · ") : clean;
  };
  const concreteVoiceWindowSelected = () => {
    const prod = window.CompanionProduct;
    if (!prod || typeof prod.selection !== "function") return false;
    const sel = prod.selection();
    const target = typeof prod.target === "function" ? prod.target() : null;
    return Boolean(
      sel?.target_id
      && target
      && target.target_id === sel.target_id
      && target.participant_id !== "*"
      && target.group_id !== "*"
    );
  };
  const voiceWindowScopeLabel = () => {
    const prod = window.CompanionProduct;
    const target = typeof prod?.target === "function" ? prod.target() : null;
    if (!target) return "当前选中窗口";
    const kind = target.scope_kind === "group" ? "群聊" : "私聊";
    const label = typeof prod?.targetLabel === "function" ? String(prod.targetLabel(target) || "").trim() : "";
    if (!label) return `当前${kind}窗口`;
    return label.startsWith(kind) ? label : `${kind} · ${label}`;
  };
  const voiceEndpointPath = s => {
    const layer = s?.voice?.layer || "role";
    if (layer === "window" && concreteVoiceWindowSelected()) return taskPath || path;
    return path || taskPath;
  };
  const voiceCurrent = v => {
    const langs = v.data?.languages || [];
    return langs.find(l => l.k === v.ui.lang) || langs[0] || { k: "zh", n: "中文", bind: "" };
  };
  const voiceDefaultBinding = v => String(v.draft?.default_provider_id ?? "");
  const voiceBinding = (v, lang) => String(v.draft?.bindings?.[lang.k] ?? "");
  const voiceChannelBinding = (v, channel, lang) => String(v.draft?.channels?.[channel]?.[lang.k] ?? "");
  const voiceFallbackList = (v, which) => parseVoiceFallbackChain(
    v.draft?.[voiceFallbackDraftKey(which)] ?? ""
  );
  const voiceEffectiveForLang = (v, langKey) => {
    const providers = v.data?.providers || [];
    const loadedIds = new Set(providers.map(p => p.id));
    const langBind = String(v.draft?.bindings?.[langKey] ?? "").trim();
    const defaultBind = String(v.draft?.default_provider_id ?? "").trim();
    const primary = langBind || defaultBind;
    const source = langBind ? "language" : (defaultBind ? "default" : "session");
    const langFallbacks = VOICE_FALLBACK_LANGS.includes(langKey) ? voiceFallbackList(v, langKey) : [];
    const genFb = voiceFallbackList(v, "general");
    const rawFb = parseVoiceFallbackChain([...langFallbacks, ...genFb]);
    const duplicateFallbacks = primary ? rawFb.filter(id => id === primary) : [];
    const fallbacks = primary ? rawFb.filter(id => id !== primary) : rawFb;
    const chain = parseVoiceFallbackChain([...(primary ? [primary] : []), ...rawFb]);
    const loaded = Boolean(primary && loadedIds.has(primary));
    const anyChainLoaded = chain.some(id => loadedIds.has(id));
    const canTest = Boolean(providers.length > 0 && (anyChainLoaded || source === "session"));
    return { primary, source, langBind, defaultBind, langFallbacks, fallbacks, duplicateFallbacks, chain, loaded, anyChainLoaded, canTest };
  };
  const voiceSavedDefault = data => String(data?.voice_provider_id ?? data?.default_provider_id ?? "");
  const voiceSavedFallback = (data, which) => formatVoiceFallbackChain(
    data?.[voiceFallbackDraftKey(which)] ?? data?.[voiceFallbackChainKey(which)] ?? ""
  );
  const voiceChanges = v => { const changes = {};
    if (!v.data || !v.draft) return changes;
    const savedDefault = voiceSavedDefault(v.data);
    if (voiceDefaultBinding(v) !== savedDefault) changes.voice_provider_id = voiceDefaultBinding(v);
    for (const lang of v.data.languages || []) { const name = `voice_${lang.k}_provider_id`;
      const current = voiceBinding(v, lang), saved = String(lang.bind ?? "");
      if (current !== saved) changes[name] = current; }
    for (const channel of v.data.channels || []) for (const lang of v.data.languages || []) {
      const name = `voice_${channel.k}_${lang.k}_provider_id`;
      const current = voiceChannelBinding(v, channel.k, lang), saved = String(channel.bindings?.[lang.k] ?? "");
      if (current !== saved) changes[name] = current;
    }
    for (const which of VOICE_FALLBACK_KEYS) {
      const curFb = formatVoiceFallbackChain(v.draft[voiceFallbackDraftKey(which)]);
      if (curFb !== voiceSavedFallback(v.data, which)) changes[voiceFallbackFieldName(which)] = curFb;
    }
    if (v.draft.timeout_seconds !== v.data.timeout_seconds) changes.voice_timeout_seconds = v.draft.timeout_seconds;
    return changes; };
  const voiceDirty = v => !!v.data && !!v.draft && Object.keys(voiceChanges(v)).length > 0;
  const voiceDraft = data => ({
    default_provider_id: voiceSavedDefault(data),
    bindings: Object.fromEntries((data.languages || []).map(lang => [lang.k, String(lang.bind ?? "")])),
    channels: Object.fromEntries((data.channels || []).map(channel => [
      channel.k,
      Object.fromEntries(Object.entries(channel.bindings || {}).map(([k, val]) => [k, String(val ?? "")])),
    ])),
    fallback_provider_ids: voiceSavedFallback(data, "general"),
    zh_fallback_provider_ids: voiceSavedFallback(data, "zh"),
    ja_fallback_provider_ids: voiceSavedFallback(data, "ja"),
    en_fallback_provider_ids: voiceSavedFallback(data, "en"),
    timeout_seconds: data.timeout_seconds,
  });
  function syncVoiceInitialLanguage(v, data) {
    const langs = data?.languages || [];
    if (!langs.length) return;
    const serverLang = String(data?.active_language || data?.voice_language || "").trim().toLowerCase();
    if (!v.ui.userPickedLang) {
      if (serverLang && langs.some(l => l.k === serverLang)) {
        v.ui.lang = serverLang;
      } else if (!v.ui.lang || !langs.some(l => l.k === v.ui.lang)) {
        v.ui.lang = langs.some(l => l.k === "ja") ? "ja" : langs[0].k;
      }
    } else if (!langs.some(l => l.k === v.ui.lang)) {
      v.ui.lang = serverLang && langs.some(l => l.k === serverLang) ? serverLang : langs[0].k;
    }
    if (!v.ui.fbLang || !langs.some(l => l.k === v.ui.fbLang)) {
      v.ui.fbLang = v.ui.lang;
    } else if (!v.ui.userPickedFbLang && !v.ui.userPickedLang) {
      v.ui.fbLang = v.ui.lang;
    }
  }
  async function voiceRefresh(s, { silent = false } = {}) {
    const v = s.voice, ticket = version;
    const base = voiceEndpointPath(s);
    if (!base || v.loading) return;
    if (v.layer === "window" && !concreteVoiceWindowSelected()) v.layer = "role";
    v.loading = true;
    if (!silent) v.notice = "正在读取语音配置…";
    render();
    try {
      const query = v.layer === "window" ? { layer: "window" } : undefined;
      const data = await api("GET", base + "/voice", query);
      if (!current(ticket, s)) return;
      if (!Array.isArray(data.languages) || !Array.isArray(data.providers) || typeof data.edit_token !== "string") throw failure("invalid_response");
      if (v.draft && voiceDirty(v)) v.stale = v.data.edit_token !== data.edit_token;
      else {
        v.draft = voiceDraft(data);
        v.ui.pinPrompt = null;
      }
      v.data = data;
      v.loaded = true;
      v._epoch = productMutationEpoch();
      v.bad = false;
      syncVoiceInitialLanguage(v, data);
      if (!silent) v.notice = "已读取当前语音服务绑定。";
    }
    catch (err) { if (!current(ticket, s)) return; v.bad = true; v.notice = fail(err, "无法读取语音配置。"); }
    finally { v.loading = false; if (current(ticket, s)) render(); } }
  async function voiceSave(s, retry = false, extraOptions = {}) { const v = s.voice;
    const base = voiceEndpointPath(s);
    const resetFields = Array.isArray(extraOptions.reset_to_inherit) ? extraOptions.reset_to_inherit.filter(Boolean) : [];
    const isResetOp = resetFields.length > 0;
    if (!base || v.busy || v.loading || !v.data || v.stale || (!retry && !isResetOp && !voiceDirty(v))) return;
    if (!isResetOp && (!Number.isInteger(v.draft.timeout_seconds) || v.draft.timeout_seconds < 1 || v.draft.timeout_seconds > 300)) {
      v.bad = true; v.notice = "语音超时需要设置为 1–300 秒。"; render(); return; }
    const buildCommand = () => {
      const cmd = {
        operation_key: crypto.randomUUID(),
        edit_token: v.data.edit_token,
        changes: isResetOp ? {} : voiceChanges(v),
      };
      if (isResetOp) cmd.reset_to_inherit = resetFields;
      if (v.layer === "window") cmd.layer = "window";
      return cmd;
    };
    const ticket = version, command = retry ? v.pending : buildCommand();
    if (!command) return; v.pending = command; v.busy = true; v.bad = false;
    v.notice = isResetOp ? "正在恢复跟随角色通用默认…" : "正在保存语音配置…"; render();
    let uncertain = retry;
    try {
      let data;
      try { data = await api("POST", base + "/voice/save", command, VOICE_SAVE_TIMEOUT_MS); }
      catch (err) {
        if (err?.code !== "bridge_timeout" || retry || !current(ticket, s)) throw err;
        uncertain = true;
        v.notice = "保存超时，正在核对原保存结果…"; render();
        data = await api("POST", base + "/voice/save", command, VOICE_SAVE_TIMEOUT_MS);
      }
      if (!current(ticket, s)) return;
      if (!Array.isArray(data.languages) || typeof data.edit_token !== "string") throw failure("invalid_response");
      v.data = data; v.draft = voiceDraft(data); v.pending = null; v.stale = false; v.ui.pinPrompt = null;
      v.loaded = true;
      v.notice = data.replayed
        ? "原保存已确认。"
        : isResetOp
          ? "已恢复跟随角色通用默认，下一次语音回复生效。"
          : "语音配置已保存，下一次语音回复生效。";
      modelsEmitConfigChanged({
        domain: "voice",
        group: VOICE_CONFIG_GROUP,
        voice: true,
        layer: v.layer,
        editToken: data.edit_token,
        changedFields: Array.isArray(data.changed_fields) ? data.changed_fields : Object.keys(command.changes || {}),
      });
      v._epoch = productMutationEpoch();
    }
    catch (err) { if (!current(ticket, s)) return; v.bad = true;
      if (err.code === "host_busy") {
        /* 核对请求没写入不代表最初的超时请求没写入，仍保留原操作。 */
        if (!uncertain) { v.pending = null; v.stale = false; }
        v.notice = uncertain ? "宿主正忙，原保存结果仍待核对，请稍后核对原保存结果。"
          : "宿主正在启动或切换，请稍后重试；本次没有写入，草稿已保留。";
      } else {
        if (err.confirmed) { v.pending = null; v.stale = true; }
        v.notice = err.confirmed ? (fail(err, "保存未通过，请刷新核对配置。")) : "保存结果未确认，可重试同一请求核对结果。";
      } }
    finally { v.busy = false; if (current(ticket, s)) render(); } }
  function clearVoiceTest(v) { if (v.lastTest?.audioUrl && typeof window.URL?.revokeObjectURL === "function") window.URL.revokeObjectURL(v.lastTest.audioUrl); v.lastTest = null; }
  function voiceAudioUrl(result) {
    if (result.status !== "ok" || typeof result.audio_base64 !== "string" || !result.audio_base64
        || typeof window.atob !== "function" || typeof window.Blob !== "function"
        || typeof window.URL?.createObjectURL !== "function") return "";
    const binary = window.atob(result.audio_base64), bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index);
    const mime = /^audio\/[a-z0-9.+-]+$/i.test(result.audio_mime_type || "") ? result.audio_mime_type : "";
    return window.URL.createObjectURL(new window.Blob([bytes], {type: mime}));
  }
  async function voiceTest(s) {
    const v = s.voice, base = voiceEndpointPath(s);
    if (!base || !v.data || !v.draft || v.testing) return;
    const lang = voiceCurrent(v);
    const explicitBind = voiceBinding(v, lang);
    const eff = voiceEffectiveForLang(v, lang.k);
    if (!eff.canTest) return;
    const ticket = version; v.testing = true; clearVoiceTest(v); v.notice = ""; render();
    try {
      const payload = explicitBind
        ? { provider_id: explicitBind, language: lang.k }
        : {
            provider_id: "",
            language: lang.k,
            ...(v.layer === "window" ? { layer: "window" } : {}),
            draft_overrides: {
              voice_provider_id: voiceDefaultBinding(v),
              [`voice_${lang.k}_provider_id`]: explicitBind,
              voice_fallback_provider_ids: formatVoiceFallbackChain(v.draft.fallback_provider_ids),
              voice_zh_fallback_provider_ids: formatVoiceFallbackChain(v.draft.zh_fallback_provider_ids),
              voice_ja_fallback_provider_ids: formatVoiceFallbackChain(v.draft.ja_fallback_provider_ids),
              voice_en_fallback_provider_ids: formatVoiceFallbackChain(v.draft.en_fallback_provider_ids),
            },
          };
      const result = await api("POST", base + "/voice/test", payload, 125000);
      if (!current(ticket, s)) return;
      const audioUrl = voiceAudioUrl(result);
      const status = result.status === "ok" && !audioUrl ? "unavailable" : result.status || "unknown";
      const safeResult = {...result};
      delete safeResult.audio_base64; delete safeResult.audio_mime_type;
      v.lastTest = {...safeResult, status,
        code: result.code || (status === "unavailable" ? "model_voice_audio_invalid" : ""), audioUrl}; }
    catch (err) { if (!current(ticket, s)) return;
      const rawError = [err?.error, err?.reason, err?.message]
        .map(item => String(item || "").trim())
        .find(item => item && !CODE.test(item)) || "";
      v.lastTest = {status: "unknown", code: err?.code || (CODE.test(err?.message || "") ? err.message : "") || "model_voice_probe_failed",
        stage: "request", exception_type: err?.name || "Error", error: rawError || fail(err, ""),
        suggestion: "刷新语音配置并确认 Provider 状态后重试。", request_id: err?.request_id || ""}; }
    finally { v.testing = false; if (current(ticket, s)) render(); } }
  /* V1-parity diagnostics: the outcome names the failure stage instead of a bare error. */
  const VOICE_SAMPLES = {"zh": "你好。", "ja": "こんにちは。", "en": "Hello."};
  const voiceStage = {provider_lookup: "Provider 查找", synthesis: "调用 Provider 合成", audio_read: "读取音频", provider_recheck: "Provider 复核", request: "请求"};
  const voiceSourceTag = { language: "专用覆盖", default: "跟随通用 TTS", channel: "渠道覆盖", session: "AstrBot 会话", explicit: "指定服务" };
  const voiceTestLabel = r => {
    if (r.status === "ok") {
      const via = r.fallback_used && r.provider_id ? ` · 已由备用 ${r.provider_id} 合成`
        : r.resolved_source && r.resolved_source !== "explicit" && r.provider_id
          ? ` · ${r.provider_id}（${voiceSourceTag[r.resolved_source] || r.resolved_source}）`
          : "";
      return `语音合成成功 · ${r.latency_ms} ms${via}`;
    }
    return r.code ? (errors[r.code] || "语音合成结果未知。") : "语音合成结果未知。";
  };
  const voiceTestDiagnostic = r => r.status === "ok" ? "" : `<span class="model-voice-diagnostic">
    ${r.stage ? `<b>阶段：${esc(voiceStage[r.stage] || r.stage)}</b>` : ""}
    ${r.exception_type ? `<span>异常：${esc(r.exception_type)}</span>` : ""}
    ${r.error ? `<span>错误：${esc(r.error)}</span>` : ""}
    ${r.suggestion ? `<span>建议：${esc(r.suggestion)}</span>` : ""}
    ${r.request_id ? `<span>诊断号：${esc(r.request_id)}</span>` : ""}
  </span>`;
  /* ---------- TTS provider management (V1 parity; AstrBot owns provider configs) ---------- */
  async function ttsCatalogLoad(s) { const v = s.voice; if (v.catalogLoading || !path) return;
    const ticket = version; v.catalogLoading = true; render();
    try { const data = await api("GET", path + "/tts/providers"); if (!current(ticket, s)) return;
      v.catalog = data; }
    catch (err) { if (!current(ticket, s)) return; v.catalog = { items: [], templates: [], error: fail(err, "无法读取语音服务配置列表。") }; }
    finally { v.catalogLoading = false; if (current(ticket, s)) render(); } }

  const ttsSelected = v => (v.catalog && v.catalog.items || []).find(item => item.id === v.editorId) || null;
  // 同一 Provider 类型可以有多个模板（Breeze 云端 / 本地），用 type+variant 作为下拉值。
  const ttsTemplateKey = template => `${template.type}::${template.variant || ""}`;
  function ttsValues(v, item) { if (!v.editorValues[item.id]) { const values = {};
      for (const field of item.fields) values[field.key] = field.secret ? "" : (field.value === null || field.value === undefined ? "" : field.value);
      values.enable = item.enable; v.editorValues[item.id] = values; }
    return v.editorValues[item.id]; }

  const ttsFieldRank = field => {
    const key = String(field?.key || "").toLowerCase();
    const exact = {api_base: 0, api_key: 1, proxy: 2, timeout: 3, model: 0,
      "fishaudio-tts-character": 1, "fishaudio-tts-reference-id": 2};
    if (Object.hasOwn(exact, key)) return exact[key];
    if (key.includes("model")) return 4;
    if (key.includes("voice") || key.includes("character")) return 5;
    if (key.includes("reference")) return 6;
    return 20;
  };
  const ttsFieldValue = (field, value) => {
    if (field.type === "object" || field.type === "list") {
      if (typeof value === "string") return value;
      try { return JSON.stringify(value ?? (field.type === "object" ? {} : []), null, 2); }
      catch { return String(value ?? ""); }
    }
    return value === undefined || value === null ? "" : value;
  };
  const ttsField = (field, values, itemId = "", v = null) => {
    const attr = `data-tts-field="${esc(field.key)}"`;
    if (field.type === "bool") return `<label class="model-fd"><span class="model-cap">${esc(field.label)}</span>
      <label class="model-switch"><input type="checkbox" ${attr} ${values[field.key] ? "checked" : ""}><i></i></label></label>`;
    if (field.options.length) {
      const current = String(values[field.key] ?? "");
      const known = field.options.some(option => String(option.value) === current);
      return `<label class="model-fd"><span class="model-cap">${esc(field.label)}${field.hint ? ` <em>${esc(field.hint)}</em>` : ""}</span>
        <select ${attr}>${field.options.map(option => `<option value="${esc(option.value)}" ${String(option.value) === current ? "selected" : ""}>${esc(option.label)}</option>`).join("")}${current && !known ? `<option value="${esc(current)}" selected>${esc(current)} · 当前值</option>` : ""}</select></label>`;
    }
    if (field.secret) {
      const draftVal = String(values[field.key] || "");
      const clearFlag = Boolean(values["clear_" + field.key]);
      const pillId = `tts.${itemId}.${field.key}`;
      const revealed = secretRevealedSet(state).has(pillId) && Boolean(draftVal) && !clearFlag;
      const hint = String(field.secret_hint || "");
      const placeholder = secretPlaceholderText({ saved: Boolean(field.set), hint, emptyText: "请输入" });
      const pill = secretPillMarkup({ saved: Boolean(field.set), hint, draft: draftVal, clear: clearFlag }, pillId);
      const disabled = Boolean(v?.ttsBusy || clearFlag);
      return `<div class="model-fd model-secret-fd"><label class="model-secret-label" for="tts-secret-${esc(itemId)}-${esc(field.key)}"><span class="model-cap">${esc(field.label)}</span>${pill}</label>
        <div class="model-secret-input-wrap"><input id="tts-secret-${esc(itemId)}-${esc(field.key)}" type="${revealed ? "text" : "password"}" ${attr} value="${esc(draftVal)}" placeholder="${esc(placeholder)}" autocomplete="new-password"${disabled ? " disabled" : ""}>${secretEyeMarkup(pillId, { hasDraft: Boolean(draftVal), revealed, disabled })}</div>
        ${field.set ? `<label class="model-secret-clear-row"><input type="checkbox" data-tts-clear-secret="${esc(field.key)}"${clearFlag ? " checked" : ""}${v?.ttsBusy ? " disabled" : ""}><span>保存后清除已保存密钥</span></label>` : ""}
      </div>`;
    }
    const hint = field.hint ? ` <em>${esc(field.hint)}</em>` : "";
    if (field.type === "object" || field.type === "list") return `<label class="model-fd"><span class="model-cap">${esc(field.label)}${hint}</span>
      <textarea ${attr} rows="6" spellcheck="false">${esc(ttsFieldValue(field, values[field.key]))}</textarea></label>`;
    const type = field.type === "int" || field.type === "float" ? "number" : "text";
    const numeric = type === "number";
    const attrs = numeric ? ` step="${esc(field.step ?? (field.type === "int" ? "1" : "any"))}"${field.min !== null && field.min !== undefined ? ` min="${esc(field.min)}"` : ""}${field.max !== null && field.max !== undefined ? ` max="${esc(field.max)}"` : ""}` : "";
    return `<label class="model-fd"><span class="model-cap">${esc(field.label)}${hint}</span>
      <input type="${type}" ${attr} value="${esc(ttsFieldValue(field, values[field.key]))}"${attrs}></label>`; };

  function ttsEditor(s) { const v = s.voice;
    if (!v.editorOpen) return "";
    if (v.catalogLoading) return '<div class="model-card"><p class="model-empty">正在读取语音服务配置…</p></div>';
    if (!v.catalog) return "";
    if (v.catalog.error) return `<div class="model-card"><p class="model-notice error">${esc(v.catalog.error)}</p></div>`;
    const items = v.catalog.items || [];
    const item = ttsSelected(v) || items[0] || null;
    if (item) v.editorId = item.id;
     const creating = v.creating;
     const templates = v.catalog.templates || [];
     const createKey = v.createDraft.key || (templates[0] ? ttsTemplateKey(templates[0]) : "");
     const fields = item && item.fields ? [...item.fields].sort((left, right) => ttsFieldRank(left) - ttsFieldRank(right)) : [];
     const values = item ? ttsValues(v, item) : null;
     const fieldGroups = [["connection", "连接与凭据"], ["voice", "模型与音色"], ["advanced", "高级参数"]];
     const fieldMarkup = fieldGroups.map(([group, label]) => {
       const groupFields = fields.filter(field => (field.group || "advanced") === group);
       return groupFields.length ? `<section class="model-tts-group"><h4>${label}</h4><div class="model-tts-fields">${groupFields.map(field => ttsField(field, values, item?.id || "", v)).join("")}</div></section>` : "";
     }).join("");
     const testResult = item ? v.ttsTestResults?.[item.id] : null;
     return `<div class="model-card tts-editor"><div class="model-phead"><div class="model-grow"><span class="model-eb">连接管理</span><h3>语音服务配置</h3></div>
        <button type="button" class="button small" data-tts-create-toggle ${v.ttsBusy ? "disabled" : ""}>${creating ? "收起新建" : "+ 新建语音服务"}</button></div>
      ${creating ? `<div class="model-vcreate">
          <label class="model-fd"><span class="model-cap">提供商类型</span>
            <select data-tts-type>${templates.map(template => `<option value="${esc(ttsTemplateKey(template))}" ${ttsTemplateKey(template) === createKey ? "selected" : ""}>${esc(template.label)}</option>`).join("")}</select></label>
          <label class="model-fd"><span class="model-cap">服务标识 <em>字母、数字、点、下划线、冒号、短横线</em></span>
            <input data-tts-id value="${esc(v.createDraft.id)}" placeholder="例如 fishaudio-ja"></label>
          <div class="model-editor-actions"><button type="button" class="button small primary" data-tts-create ${v.ttsBusy || !createKey ? "disabled" : ""}>创建（默认停用）</button></div>
        </div>` : ""}
      ${items.length ? `<label class="model-fd"><span class="model-cap">编辑对象</span>
          <select data-tts-pick>${items.map(option => `<option value="${esc(option.id)}" ${option.id === (item && item.id) ? "selected" : ""}>${esc(option.id)} · ${esc(option.label)}${option.enable ? " · 已启用" : " · 停用"}${option.loaded ? "" : " · 未加载"}</option>`).join("")}</select></label>` : '<p class="model-empty">还没有可管理的语音服务。</p>'}
      ${item && values ? `<div class="model-tts-fields">
          <div class="model-fd"><span class="model-cap">启用 <em>停用的语音服务不能被语种绑定使用</em></span>
            <label class="model-switch"><input type="checkbox" aria-label="启用语音服务" data-tts-enable ${values.enable ? "checked" : ""}><i></i></label></div>
           ${fieldMarkup}
        </div>
         <div class="model-editor-actions">
           <button type="button" class="button primary" data-tts-save ${v.ttsBusy ? "disabled" : ""}>保存语音服务配置</button>
           <button type="button" class="button" data-tts-clone ${v.ttsBusy ? "disabled" : ""}>克隆为${esc(voiceCurrent(v).n)}专用</button>
           <button type="button" class="button" data-tts-test ${v.ttsBusy || !item.loaded ? "disabled" : ""}>${v.ttsBusy && v.ttsTesting ? "测试中…" : "测试连接"}</button></div>
         ${testResult ? `<div class="model-tts-test-result ${testResult.status === "ok" ? "ok" : "error"}"><b>${testResult.status === "ok" ? "连接测试通过" : "连接测试未通过"}</b><span>${esc(testResult.error || testResult.detail || (testResult.code && errors[testResult.code]) || (testResult.status === "ok" ? "Provider 自检完成" : "连接测试未完成，请核对配置后重试。"))}</span>${testResult.suggestion ? `<small>${esc(testResult.suggestion)}</small>` : ""}</div>` : ""}
         <p class="model-note">新建或克隆后需启用。保存对所有会话生效。</p>` : ""}
    </div>`; }

  async function ttsCreate(s) { const v = s.voice; if (v.ttsBusy) return;
    const templates = v.catalog && v.catalog.templates || [];
    const template = templates.find(item => ttsTemplateKey(item) === v.createDraft.key) || templates[0] || null;
    const providerType = template ? template.type : "";
    const providerId = String(v.createDraft.id || "").trim();
    if (!providerType || !providerId) { v.bad = true; v.notice = "先选择模板并填写服务标识。"; render(); return; }
    const ticket = version; v.ttsBusy = true; v.notice = "正在创建语音服务…"; render();
    try { const body = {type: providerType, id: providerId};
      if (template && template.variant) body.variant = template.variant;
      const data = await api("POST", path + "/tts/providers/create", body, 30000);
      if (!current(ticket, s)) return;
      v.catalog = data; v.editorValues = {}; v.editorId = providerId; v.creating = false;
      v.createDraft = { key: "", id: "" }; v.bad = false; v.notice = "语音服务已创建（默认停用），填写连接并启用。";
      modelsEmitConfigChanged({ domain: "voice", group: VOICE_CONFIG_GROUP, voice: true, catalogUpdated: true });
      try { window.dispatchEvent?.(new Event("companion:catalogs-updated")); } catch {} }
    catch (err) { if (!current(ticket, s)) return; v.bad = true; v.notice = fail(err, "语音服务创建未完成。"); }
    finally { v.ttsBusy = false; if (current(ticket, s)) render(); } }

  async function ttsSave(s) { const v = s.voice, item = ttsSelected(v); if (!item || v.ttsBusy) return;
    const values = ttsValues(v, item), lang = voiceCurrent(v), binding = voiceBinding(v, lang);
    const shared = binding === item.id && v.data.languages.some(other => other.k !== lang.k && voiceBinding(v, other) === item.id);
    const ticket = version; v.ttsBusy = true; v.notice = shared ? "检测到多个语种共用此服务，正在拆分当前语种配置…" : "正在保存语音服务配置…"; render();
    try {
      let data;
      if (shared) {
        data = await api("POST", path + "/tts/providers/clone", {
          provider_id: item.id, language: lang.k,
          config: {enable: Boolean(values.enable), values: {...values}},
        }, 30000);
        const cloneId = data.created_id || data.provider_id;
        if (!cloneId) throw failure("invalid_response");
        v.catalog = data; v.editorValues = {}; v.editorId = cloneId;
        v.draft.bindings[lang.k] = cloneId;
        /* The provider clone and language binding are one user action.  Keep
           the same edit-token/retry semantics as the ordinary voice save. */
        await voiceSave(s);
        v.notice = `已将 ${lang.n} 拆分为 ${cloneId}，其他语种仍使用原服务。`;
      } else {
        data = await api("POST", path + "/tts/providers/update", {provider_id: item.id, values}, 30000);
        if (!current(ticket, s)) return;
        v.catalog = data; delete v.editorValues[item.id];
        for (const key of [...secretRevealedSet(s)]) {
          if (key.startsWith(`tts.${item.id}.`)) secretRevealedSet(s).delete(key);
        }
        v.bad = false; v.notice = "语音服务配置已保存，并已写入 AstrBot。";
        modelsEmitConfigChanged({ domain: "voice", group: VOICE_CONFIG_GROUP, voice: true, catalogUpdated: true });
        try { window.dispatchEvent?.(new Event("companion:catalogs-updated")); } catch {}
      }
      if (!current(ticket, s)) return;
      if (!shared) v.bad = false;
      }
    catch (err) { if (!current(ticket, s)) return; v.bad = true; v.notice = fail(err, "语音服务配置保存未完成。"); }
    finally { v.ttsBusy = false; if (current(ticket, s)) render(); } }

  async function ttsClone(s) { const v = s.voice, item = ttsSelected(v); if (!item || v.ttsBusy) return;
    const lang = voiceCurrent(v), values = ttsValues(v, item), ticket = version; v.ttsBusy = true; v.notice = "正在克隆语音服务…"; render();
    try { const data = await api("POST", path + "/tts/providers/clone", {provider_id: item.id, language: lang.k,
        config: {enable: Boolean(values.enable), values: {...values}}}, 30000);
      if (!current(ticket, s)) return;
      v.catalog = data; v.editorValues = {}; v.editorId = data.created_id || v.editorId;
      if (v.draft) v.draft.bindings[lang.k] = data.created_id || "";
      v.bad = false; v.notice = `已克隆为 ${v.editorId}（默认停用），当前语种草稿已指向它；启用并保存语种绑定后生效。`;
      modelsEmitConfigChanged({ domain: "voice", group: VOICE_CONFIG_GROUP, voice: true, catalogUpdated: true });
      try { window.dispatchEvent?.(new Event("companion:catalogs-updated")); } catch {} }
    catch (err) { if (!current(ticket, s)) return; v.bad = true; v.notice = fail(err, "语音服务克隆未完成。"); }
    finally { v.ttsBusy = false; if (current(ticket, s)) render(); } }

  async function ttsTest(s) { const v = s.voice, item = ttsSelected(v); if (!item || v.ttsBusy || !item.loaded) return;
    const ticket = version; v.ttsBusy = true; v.ttsTesting = true; v.notice = "正在测试语音服务连接…"; render();
    try { const result = await api("POST", path + "/tts/providers/test", {provider_id: item.id}, 95000);
      if (!current(ticket, s)) return;
      v.ttsTestResults = {...(v.ttsTestResults || {}), [item.id]: result};
      v.bad = result.status !== "ok";
      v.notice = result.status === "ok" ? "语音服务连接测试通过。" : (result.error || (result.code && errors[result.code]) || "语音服务连接测试未通过。");
    } catch (err) { if (!current(ticket, s)) return;
      const errText = fail(err, "语音服务连接测试未完成。");
      v.ttsTestResults = {...(v.ttsTestResults || {}), [item.id]: {status: "unknown", code: err.code || err.message || "", error: errText}};
      v.bad = true; v.notice = errText;
    } finally { v.ttsBusy = false; v.ttsTesting = false; if (current(ticket, s)) render(); } }

  const VOICE_FB_ICONS = {
    grip: '<svg class="model-voice-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="9" cy="5" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="9" cy="19" r="1"/><circle cx="15" cy="5" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="15" cy="19" r="1"/></svg>',
    up: '<svg class="model-voice-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 19V5"/><path d="m5 12 7-7 7 7"/></svg>',
    down: '<svg class="model-voice-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5v14"/><path d="m19 12-7 7-7-7"/></svg>',
    remove: '<svg class="model-voice-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
    warn: '<svg class="model-voice-ic is-warn" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>',
  };

  function voiceFallbackInnerMarkup(v, which, { title, emptyText }) {
    const isLang = VOICE_FALLBACK_LANGS.includes(which);
    const list = voiceFallbackList(v, which);
    const providers = v.data?.providers || [];
    const loadedMap = new Map(providers.map(p => [p.id, p]));
    const disabled = v.busy || v.loading || v.pending;
    const atLimit = list.length >= VOICE_MAX_FALLBACKS;
    const primaryIds = new Set(
      isLang
        ? [voiceEffectiveForLang(v, which).primary].filter(Boolean)
        : [
            voiceDefaultBinding(v),
            ...(v.data?.languages || []).map(l => voiceEffectiveForLang(v, l.k).primary),
          ].filter(Boolean)
    );
    const manualOpen = Boolean(v.ui.fbManualOpen?.[which]);
    const manualText = String(v.ui.fbManualText?.[which] ?? "");
    const feedback = String(v.ui.fbFeedback?.[which] ?? "");
    const rowsMarkup = list.length
      ? `<ol class="model-voice-fb-list" data-voice-fb-list="${esc(which)}">${list.map((pid, idx) => {
          const item = loadedMap.get(pid);
          const display = item ? [item.id, item.model, item.voice].filter(Boolean).join(" · ") : pid;
          const dupPrimary = primaryIds.has(pid);
          const canDrag = !disabled && list.length > 1;
          const isFlash = Boolean(v.ui.fbFlash && v.ui.fbFlash.which === which && v.ui.fbFlash.pid === pid);
          return `<li class="model-voice-fb-row${dupPrimary ? " is-dup" : ""}${isFlash ? " is-flash" : ""}" draggable="${disabled ? "false" : "true"}" data-voice-fb-row="${esc(which)}" data-voice-fb-index="${idx}">
            <div class="model-voice-fb-main">
              <span class="model-voice-fb-handle${canDrag ? "" : " is-static"}" aria-hidden="true" title="${canDrag ? "拖拽调整顺序" : ""}">${VOICE_FB_ICONS.grip}</span>
              <span class="model-voice-fb-rank" aria-hidden="true">${idx + 1}</span>
              <span class="model-voice-fb-info">
                <strong title="${esc(display)}">${esc(display)}</strong>
                <small>${esc(pid)}${item ? "" : " · 未在当前 TTS 列表"}</small>
              </span>
              <span class="model-voice-fb-ops">
                <button type="button" class="model-voice-fb-op" data-voice-fb-move="up" data-voice-fb-which="${esc(which)}" data-voice-fb-index="${idx}" aria-label="上移" title="上移" ${disabled || idx === 0 ? "disabled" : ""}>${VOICE_FB_ICONS.up}</button>
                <button type="button" class="model-voice-fb-op" data-voice-fb-move="down" data-voice-fb-which="${esc(which)}" data-voice-fb-index="${idx}" aria-label="下移" title="下移" ${disabled || idx === list.length - 1 ? "disabled" : ""}>${VOICE_FB_ICONS.down}</button>
                <button type="button" class="model-voice-fb-op is-remove" data-voice-fb-remove="${esc(which)}" data-voice-fb-index="${idx}" aria-label="移除" title="移除" ${disabled ? "disabled" : ""}>${VOICE_FB_ICONS.remove}</button>
              </span>
            </div>
            ${dupPrimary ? `<div class="model-voice-fb-dupbar">
              <em class="model-voice-fb-dupwarn">${VOICE_FB_ICONS.warn}<span>与当前主模型相同，故障时会自动跳过</span></em>
              <button type="button" class="model-voice-inline-link" data-voice-fb-remove="${esc(which)}" data-voice-fb-index="${idx}" ${disabled ? "disabled" : ""}>移除重复</button>
            </div>` : ""}
          </li>`;
        }).join("")}</ol>`
      : `<p class="model-voice-fb-empty">${esc(emptyText)}</p>`;
    const addOptions = [
      `<option value="">${atLimit ? "已达 5 个上限" : "+ 添加已加载语音服务…"}</option>`,
      ...providers.map(p => {
        const added = list.includes(p.id);
        const label = [p.id, p.model, p.voice].filter(Boolean).join(" · ");
        return `<option value="${esc(p.id)}" ${added ? "disabled" : ""}>${esc(label)}${added ? "（已添加）" : ""}</option>`;
      }),
    ].join("");
    return `${rowsMarkup}
      <div class="model-voice-fb-addbar">
        <select data-voice-fb-add="${esc(which)}" aria-label="添加${esc(title)}" ${disabled || atLimit ? "disabled" : ""}>${addOptions}</select>
        <button type="button" class="button small" data-voice-fb-manual-toggle="${esc(which)}" ${disabled || atLimit ? "disabled" : ""}>${manualOpen ? "收起手动输入" : "手动填 ID"}</button>
      </div>
      ${manualOpen ? `<div class="model-voice-fb-manual">
        <input type="text" data-voice-fb-manual-input="${esc(which)}" value="${esc(manualText)}" placeholder="输入一个或多个 TTS ID（逗号分隔），回车添加" ${disabled || atLimit ? "disabled" : ""}>
        <button type="button" class="button small" data-voice-fb-manual-commit="${esc(which)}" ${disabled || atLimit ? "disabled" : ""}>添加</button>
      </div>` : ""}
      ${feedback ? `<p class="model-voice-fb-feedback" role="status">${esc(feedback)}</p>` : ""}`;
  }

  function voiceFallbackCardMarkup(v, which) {
    const fieldName = voiceFallbackFieldName(which);
    const title = "通用语音备用模型顺序";
    const help = "主引擎失败或超时时依次尝试；若语种专属备用未配置或全部失败，则顺次接管（最多 5 个）。";
    const list = voiceFallbackList(v, which);
    const disabled = v.busy || v.loading || v.pending;
    const windowOverrides = new Set(v.data?.window_override_fields || []);
    const isWinOverridden = v.layer === "window" && windowOverrides.has(fieldName);
    return `<section class="model-voice-fb-box" data-voice-fb-picker="general" data-voice-field="${fieldName}">
      <div class="model-voice-fb-head">
        <h4>通用备用顺位</h4>
        <div class="model-voice-fb-head-meta">
          <span class="model-voice-fb-count" data-voice-fb-count="general">${list.length} / ${VOICE_MAX_FALLBACKS}</span>
        </div>
      </div>
      <div class="model-voice-fb-desc-wrap">
        ${isWinOverridden ? `<div class="model-voice-fb-override-row"><span class="model-tag a">窗口覆盖</span><button type="button" class="button small" data-voice-reset-field="${fieldName}" ${disabled ? "disabled" : ""}>恢复跟随角色</button></div>` : ""}
        <p class="model-voice-fb-desc">${help}</p>
      </div>
      <div class="model-voice-fb-panel">
        ${voiceFallbackInnerMarkup(v, "general", {
          title,
          emptyText: "暂未配置备用模型，主引擎失败时将直接退回文字",
        })}
      </div>
    </section>`;
  }

  function voiceLangFallbackCardMarkup(v) {
    const langs = (v.data?.languages || []).length
      ? v.data.languages
      : [{ k: "zh", n: "中文" }, { k: "ja", n: "日语" }, { k: "en", n: "英语" }];
    const activeLang = langs.find(item => item.k === v.ui.fbLang) || voiceCurrent(v);
    const which = VOICE_FALLBACK_LANGS.includes(activeLang.k) ? activeLang.k : "zh";
    const langName = activeLang.n || ({ zh: "中文", ja: "日语", en: "英语" }[which] || which);
    const fieldName = voiceFallbackFieldName(which);
    const disabled = v.busy || v.loading || v.pending;
    const windowOverrides = new Set(v.data?.window_override_fields || []);
    const isWinOverridden = v.layer === "window" && windowOverrides.has(fieldName);
    const tabsMarkup = `<div class="model-voice-fb-tabs" role="tablist" aria-label="分语种备用模型切换" data-voice-fb-tabs>${langs.map(item => {
      const cnt = voiceFallbackList(v, item.k).length;
      const isActive = item.k === which;
      const hasWinOv = v.layer === "window" && windowOverrides.has(voiceFallbackFieldName(item.k));
      return `<button type="button" role="tab" class="model-voice-fb-tab${isActive ? " is-active" : ""}${cnt > 0 ? " has-items" : ""}" data-voice-fb-tab="${esc(item.k)}" aria-selected="${isActive ? "true" : "false"}" title="${esc(item.n)}专属备用（已配置 ${cnt}/${VOICE_MAX_FALLBACKS}${hasWinOv ? " · 窗口覆盖" : ""}）">
        <span class="model-voice-fb-tab-name">${esc(item.n)}</span>
        <span class="model-voice-fb-tab-badge" data-voice-fb-tab-count="${esc(item.k)}">${cnt}/${VOICE_MAX_FALLBACKS}</span>
      </button>`;
    }).join("")}</div>`;
    return `<section class="model-voice-fb-box model-voice-fb-lang-box" data-voice-fb-lang-panel data-voice-fb-picker="${esc(which)}" data-voice-field="${esc(fieldName)}">
      <div class="model-voice-fb-head">
        <h4>分语种专属备用</h4>
        <div class="model-voice-fb-head-meta">
          ${tabsMarkup}
        </div>
      </div>
      <div class="model-voice-fb-desc-wrap">
        ${isWinOverridden ? `<div class="model-voice-fb-override-row"><span class="model-tag a">窗口覆盖</span><button type="button" class="button small" data-voice-reset-field="${esc(fieldName)}" ${disabled ? "disabled" : ""}>恢复跟随角色</button></div>` : ""}
        <p class="model-voice-fb-desc">${esc(langName)}主模型失败时优先按此顺位尝试，全部失败后再回落左侧通用备用（每语种最多 ${VOICE_MAX_FALLBACKS} 个）。</p>
      </div>
      <div class="model-voice-fb-panel" role="tabpanel" data-voice-fb-tabpanel="${esc(which)}">
        ${voiceFallbackInnerMarkup(v, which, {
          title: `${langName}语音备用模型顺序`,
          emptyText: `${langName}留空时直接沿用通用备用顺序`,
        })}
      </div>
    </section>`;
  }

  function voicePane(s) { const v = s.voice; if (!v.data || !v.draft) return `<p class="model-empty">${esc(v.notice || "正在读取语音配置…")}</p>`;
    const lang = voiceCurrent(v), binding = voiceBinding(v, lang);
    const defaultBind = voiceDefaultBinding(v);
    const providers = v.data.providers || [];
    const providerLabel = item => [item?.id, item?.model, item?.voice].filter(Boolean).join(" · ");
    const defaultLabel = voiceProviderDisplay(providers, defaultBind);
    const defaultLoaded = !defaultBind || providers.some(p => p.id === defaultBind);
    const eff = voiceEffectiveForLang(v, lang.k);
    const boundLangs = (v.data.languages || []).filter(item => voiceBinding(v, item));
    const bound = boundLangs.length;
    const totalLangs = (v.data.languages || []).length || 3;
    const missing = Boolean(eff.primary && !eff.loaded);
    const shared = binding ? (v.data.languages || []).filter(item => item.k !== lang.k && voiceBinding(v, item) === binding) : [];
    const disabled = v.busy || v.loading || v.pending;
    const dirtyCount = Object.keys(voiceChanges(v)).length;
    const isDirtyNow = dirtyCount > 0;
    const canWindow = concreteVoiceWindowSelected();
    const windowOverrides = new Set(v.data.window_override_fields || []);
    const windowOverrideCount = windowOverrides.size;
    const shadowedFields = Array.isArray(v.data.shadowed_window_fields) ? v.data.shadowed_window_fields : [];
    const shadowedWindows = Array.isArray(v.data.shadowed_windows) ? v.data.shadowed_windows : [];
    const currentWindowShadowed = shadowedWindows.some(w => w.is_current_window);
    const roleLangKey = String(v.data.active_language || v.data.voice_language || "").trim().toLowerCase();

    const dot = item => {
      const e = voiceEffectiveForLang(v, item.k);
      if (!e.primary) return "var(--m-line2)";
      return e.loaded ? "var(--m-green)" : "var(--m-red)";
    };
    const pillBadge = item => {
      const e = voiceEffectiveForLang(v, item.k);
      if (e.source === "language") return '<span class="model-voice-pill-tag is-override">专用覆盖</span>';
      if (e.source === "default") return '<span class="model-voice-pill-tag is-follow">跟随通用</span>';
      return '<span class="model-voice-pill-tag">会话默认</span>';
    };
    const sub = item => {
      const e = voiceEffectiveForLang(v, item.k);
      if (e.source === "language") {
        const provider = providers.find(p => p.id === e.primary);
        return esc(provider ? providerLabel(provider) : e.primary) + (provider ? " · 已加载" : " · 未加载");
      }
      if (e.source === "default") {
        const provider = providers.find(p => p.id === e.primary);
        return esc(provider ? providerLabel(provider) : e.primary);
      }
      return "跟随 AstrBot 当前会话的语音服务";
    };

    const blankLangOptionText = defaultBind
      ? `跟随通用 TTS（${defaultBind}）`
      : "跟随 AstrBot 会话默认";
    const test = v.lastTest;
    const channels = v.data.channels || [];
    const channelOverrideCount = channels.reduce((sum, ch) =>
      sum + (v.data.languages || []).filter(item => Boolean(voiceChannelBinding(v, ch.k, item))).length, 0);
    const voiceChannelOptions = (item, selected) => {
      const baseEff = voiceEffectiveForLang(v, item.k);
      const followLabel = baseEff.primary
        ? `跟随${item.n}（${baseEff.primary}）`
        : `跟随${item.n}（会话默认）`;
      return [
        `<option value="">${esc(followLabel)}</option>`,
        ...providers.map(p => `<option value="${esc(p.id)}" ${p.id === selected ? "selected" : ""}>${esc(providerLabel(p))}</option>`),
        ...(selected && !providers.some(p => p.id === selected)
          ? [`<option value="${esc(selected)}" selected>${esc(selected)} · 未加载</option>`] : []),
      ].join("");
    };

    const stickyBar = `<div class="model-voice-stickybar${isDirtyNow ? " is-dirty" : ""}" data-voice-stickybar>
      <div class="model-voice-scope-group">
        <div class="model-switches model-voice-scope-switch" role="group" aria-label="语音配置作用域" data-voice-scope-bar>
          <button type="button" class="${v.layer === "role" ? "active" : ""}" data-voice-layer="role" aria-pressed="${v.layer === "role" ? "true" : "false"}" ${v.busy || v.loading ? "disabled" : ""}>角色通用默认</button>
          <button type="button" class="${v.layer === "window" ? "active" : ""}" data-voice-layer="window" aria-pressed="${v.layer === "window" ? "true" : "false"}" title="${canWindow ? `仅为「${esc(voiceWindowScopeLabel())}」单独覆盖语音配置` : "在顶栏选择具体私聊或群聊窗口后可单独覆盖"}" ${!canWindow || v.busy || v.loading ? "disabled" : ""}>当前选中窗口覆盖${v.layer === "window" && windowOverrideCount ? ` (${windowOverrideCount})` : ""}</button>
        </div>
        <span class="model-voice-status-pill ${v.stale ? "is-warn" : isDirtyNow ? "is-dirty" : "is-clean"}" data-voice-status-pill>
          ${v.pending ? "保存待核对" : v.stale ? "版本已变化" : isDirtyNow ? `${dirtyCount} 项未保存` : "已与服务端同步"}
        </span>
      </div>
      <div class="model-voice-sticky-actions">
        ${v.layer === "window" && windowOverrideCount > 0 ? `<button type="button" class="button small" data-voice-reset-window ${disabled ? "disabled" : ""}>恢复跟随角色默认</button>` : ""}
        ${isDirtyNow && !v.pending ? `<button type="button" class="button small" data-voice-discard ${disabled ? "disabled" : ""}>放弃改动</button>` : ""}
        ${v.pending ? '<button type="button" class="button small" data-voice-retry>核对原保存结果</button>' : ""}
        ${v.stale ? '<button type="button" class="button small" data-voice-rebase>按当前版本继续</button>' : ""}
        <button type="button" class="button small" data-go="manage" data-manage="expression" data-manage-subtab="voice">语音朗读策略 ↗</button>
        <button type="button" class="button small" data-voice-refresh ${v.loading || v.busy ? "disabled" : ""}>刷新</button>
        <button type="button" class="button small primary" data-voice-save ${disabled || v.stale || !isDirtyNow ? "disabled" : ""}>保存语音配置</button>
      </div>
    </div>`;

    const shadowBanner = v.layer === "role" && shadowedFields.length > 0
      ? `<div class="model-voice-shadow-banner" role="alert" data-voice-shadow-banner>
          <div class="model-voice-shadow-copy">
            <strong>有 ${shadowedWindows.length || 1} 个会话窗口单独覆盖了语音引擎</strong>
            <span>修改「角色通用默认」不会覆盖已单独设置的窗口。受影响字段：${esc(shadowedFields.map(f => VOICE_FIELD_LABELS[f] || f).join("、"))}。</span>
          </div>
          ${currentWindowShadowed && canWindow ? `<button type="button" class="button small" data-voice-layer="window">查看当前窗口覆盖</button>` : ""}
        </div>`
      : (v.layer === "window"
        ? `<div class="model-voice-window-note" role="note" data-voice-window-note>
            <span>当前仅编辑「<b>${esc(voiceWindowScopeLabel())}</b>」的窗口覆盖；留空或未覆盖的项目自动跟随「角色通用默认」。</span>
          </div>`
        : "");

    const pinPrompt = v.ui.pinPrompt;
    const pinSyncBanner = pinPrompt
      ? `<div class="model-voice-pin-banner" role="region" aria-label="同步语种覆盖" data-voice-pin-sync-banner>
          <div class="model-voice-pin-copy">
            <strong>当前有 ${pinPrompt.pinnedLangs.length}/${totalLangs} 个语种单独固定在旧服务</strong>
            <span>${esc(pinPrompt.pinnedLangs.map(item => `${item.n}（${item.bind}）`).join("、"))} 不会随「通用 TTS」自动切换。是否同步改为跟随新默认？</span>
          </div>
          <div class="model-voice-pin-actions">
            <button type="button" class="button small primary" data-voice-sync-all-langs ${disabled ? "disabled" : ""}>同步让全部语种跟随新默认</button>
            <button type="button" class="button small" data-voice-keep-lang-pins ${disabled ? "disabled" : ""}>仅改通用默认</button>
          </div>
        </div>`
      : (defaultBind && bound === totalLangs
        ? `<div class="model-voice-pin-banner is-subtle" data-voice-all-pinned-hint>
            <div class="model-voice-pin-copy">
              <strong>全部 ${totalLangs}/${totalLangs} 个语种均已单独指定，当前「通用 TTS 扩展」被语种覆盖屏蔽</strong>
              <span>若希望以后只需改一次通用默认就能全语种生效，可一键清空语种覆盖让全部语种跟随通用。</span>
            </div>
            <div class="model-voice-pin-actions">
              <button type="button" class="button small" data-voice-follow-default-all ${disabled ? "disabled" : ""}>让全部语种跟随通用</button>
            </div>
          </div>`
        : "");

    const langFbSet = new Set(eff.langFallbacks || []);
    const effectiveChainMarkup = `<div class="model-voice-chain-bar" data-voice-effective-chain>
      <span class="model-voice-chain-label">${esc(lang.n)}当前实际生效</span>
      <span class="model-voice-chain-node is-primary${missing ? " is-miss" : ""}">
        ${eff.primary ? esc(voiceProviderDisplay(providers, eff.primary)) : "AstrBot 当前会话默认"}
        <em>${esc(voiceSourceTag[eff.source] || "")}</em>
      </span>
      ${eff.fallbacks.length ? `<span class="model-voice-chain-arrow">→</span><span class="model-voice-chain-label">备用</span>${eff.fallbacks.map((id, i) => {
        const isLangSpecific = langFbSet.has(id);
        return `<span class="model-voice-chain-node${isLangSpecific ? " is-lang-fb" : ""}" title="${isLangSpecific ? `${esc(lang.n)}专属备用` : "通用备用"}">${i + 1}. ${esc(voiceProviderDisplay(providers, id))}${isLangSpecific ? ` <em>${esc(lang.n)}专属</em>` : ""}</span>`;
      }).join("")}` : '<span class="model-voice-chain-none">无备用容灾</span>'}
    </div>`;

    const channelMatrix = channels.length ? `<div class="model-card model-vmatrix-card${v.ui.matrixOpen ? " is-open" : ""}" data-voice-matrix-card>
      <button type="button" class="model-voice-collapse-head" data-voice-matrix-toggle aria-expanded="${v.ui.matrixOpen ? "true" : "false"}">
        <span class="model-voice-collapse-chev" aria-hidden="true">▸</span>
        <span class="model-voice-collapse-copy">
          <span class="model-eb">按渠道指定语音合成（高级覆盖）</span>
          <strong>私聊 / 群聊 TTS 总览</strong>
        </span>
        <span class="model-tag ${channelOverrideCount ? "a" : "n"}">${channelOverrideCount ? `已配置 ${channelOverrideCount} 项覆盖` : "未配置 · 全部沿用语种/通用"}</span>
      </button>
      <div class="model-collapse-shell${v.ui.matrixOpen ? " is-open" : ""}" data-voice-matrix-body>
        <div class="model-collapse-inner">
          <div class="model-voice-matrix-inner">
            <p class="model-voice-fb-desc">仅当私聊与群聊需要使用不同声线时才需在此覆写；留空自动沿用上方语种或通用默认。</p>
            <div class="model-vmatrix" style="--voice-channels:${channels.length}">
              <div class="model-vmatrix-head"><span>语种</span>${channels.map(channel => `<span>${esc(channel.n)}
                <button type="button" class="model-vmatrix-clear" data-voice-clear-channel="${esc(channel.k)}" ${disabled ? "disabled" : ""}>全部跟随</button></span>`).join("")}</div>
              ${(v.data.languages || []).map(item => `<div class="model-vmatrix-row"><b>${esc(item.n)}</b>${channels.map(channel => {
                const chVal = voiceChannelBinding(v, channel.k, item);
                const chField = `voice_${channel.k}_${item.k}_provider_id`;
                return `<label class="model-vmatrix-cell">
                  <em class="model-vmatrix-channel">${esc(channel.n)} · ${esc(item.n)}</em>
                  <select data-voice-channel="${esc(channel.k)}" data-voice-matrix-lang="${esc(item.k)}" data-voice-field="${chField}" ${disabled ? "disabled" : ""}>${voiceChannelOptions(item, chVal)}</select>
                  <small>${chVal ? "渠道覆盖" : `跟随${esc(item.n)}生效设置`}</small></label>`;
              }).join("")}</div>`).join("")}
            </div>
          </div>
        </div>
      </div>
    </div>` : "";

    return `<div class="model-voice" data-voice-center>
      ${stickyBar}
      ${shadowBanner}
      <div class="model-card">
        <div class="model-phead"><div class="model-grow"><span class="model-eb">唯一语音引擎配置中心</span><h3>语音模型</h3></div>
          <button type="button" class="button small" data-voice-editor ${v.loading || v.busy || !path ? "disabled" : ""}>${v.editorOpen ? "收起连接管理" : "新建 / 编辑 TTS 连接"}</button></div>
        <div class="model-kpis">
          ${kpi(v.data.voice_enabled ? "已开启" : "未开启", "语音回复")}
          ${kpi(defaultBind ? (defaultLabel.split(" · ")[0] || defaultBind) : "跟随会话", "通用默认 TTS")}
          ${kpi(`${bound}/${totalLangs}`, bound === 0 ? "专用语种覆盖 · 全跟随通用" : "专用语种覆盖")}
          ${kpi(providers.length, "已加载语音服务")}
          ${kpi(v.data?.timeout_seconds != null && v.data.timeout_seconds !== "" && Number.isFinite(Number(v.data.timeout_seconds)) ? `${v.data.timeout_seconds}s` : "—", "当前合成超时")}
        </div>
      </div>
      <div class="model-card model-voice-default-card" data-voice-default-card>
        <div class="model-phead">
          <div class="model-grow"><span class="model-eb">全局默认入口 · 推荐优先配置</span><h3>通用 TTS 扩展</h3></div>
          <span class="model-tag ${!defaultLoaded ? "r" : defaultBind ? "g" : "n"}">${!defaultLoaded ? "未加载" : defaultBind ? "已配置" : "跟随 AstrBot 会话"}</span>
          ${v.layer === "window" && windowOverrides.has("voice_provider_id") ? `<button type="button" class="button small" data-voice-reset-field="voice_provider_id" ${disabled ? "disabled" : ""}>恢复跟随角色</button>` : ""}
        </div>
        <p class="model-voice-fb-desc">中、日、英留空时都会自动继承这里的通用 TTS 扩展；平时换声线只需改这里一处，无需逐个语种重复修改。</p>
        <div class="model-vbar"><label class="model-fd"><span class="model-cap">通用 TTS 扩展 <em>当各语种未单独指定时生效</em></span>
          <select data-voice-default-provider data-voice-field="voice_provider_id" ${disabled ? "disabled" : ""}>
            <option value="">跟随 AstrBot 当前会话的语音服务</option>
            ${providers.map(p => `<option value="${esc(p.id)}" ${p.id === defaultBind ? "selected" : ""}>${esc(providerLabel(p))}</option>`).join("")}
            ${defaultBind && !defaultLoaded ? `<option value="${esc(defaultBind)}" selected>${esc(defaultBind)} · 未加载</option>` : ""}
          </select></label></div>
        ${pinSyncBanner}
      </div>
      <div class="model-card" data-voice-lang-card>
        <div class="model-phead"><div class="model-grow"><span class="model-eb">按语种配置语音合成</span><h3>${esc(lang.n)}${lang.k === roleLangKey ? ' <span class="model-tag g">当前角色默认语种</span>' : ""}</h3></div>
          <span class="model-tag ${missing ? "r" : eff.source === "language" ? "g" : eff.source === "default" ? "b" : "n"}">${missing ? "绑定未加载" : eff.source === "language" ? "专用覆盖" : eff.source === "default" ? "跟随通用 TTS" : "跟随会话"}</span>
          ${bound > 0 ? `<button type="button" class="button small" data-voice-follow-default-all ${disabled ? "disabled" : ""}>全部跟随通用</button>` : ""}
        </div>
        <div class="model-vtabs">${(v.data.languages || []).map(item => `<button type="button" data-voice-lang="${esc(item.k)}" class="${item.k === lang.k ? "on" : ""}" title="${sub(item)}">
          <span class="model-vtab-top"><b><i class="d" style="background:${dot(item)}"></i>${esc(item.n)}</b>${pillBadge(item)}</span>
          <small>${sub(item)}</small></button>`).join("")}</div>
        ${shared.length ? `<div class="model-sharewarn"><span style="flex:1">该语音服务同时绑定到${shared.map(item => item.n).join("、")}。如希望共用同一服务，更推荐直接设为「通用 TTS」并将语种留空跟随。</span>
          <button type="button" class="button small" data-voice-unbind ${disabled ? "disabled" : ""}>解除${shared.map(item => item.n).join("、")}绑定</button></div>` : ""}
        <div class="model-vbar"><label class="model-fd"><span class="model-cap">${esc(lang.n)} 专用语音服务 <em>留空自动继承上方通用 TTS；连接、凭据和声音由 AstrBot 管理</em></span>
          <select data-voice-provider data-voice-field="voice_${esc(lang.k)}_provider_id" ${disabled ? "disabled" : ""}>
            <option value="">${esc(blankLangOptionText)}</option>
            ${providers.map(p => `<option value="${esc(p.id)}" ${p.id === binding ? "selected" : ""}>${esc(providerLabel(p))}</option>`).join("")}
            ${binding && !providers.some(p => p.id === binding) ? `<option value="${esc(binding)}" selected>${esc(binding)} · 未加载</option>` : ""}
          </select></label>
          ${v.layer === "window" && windowOverrides.has(`voice_${lang.k}_provider_id`) ? `<button type="button" class="button small" data-voice-reset-field="voice_${esc(lang.k)}_provider_id" ${disabled ? "disabled" : ""}>恢复跟随角色</button>` : ""}
        </div>
        ${effectiveChainMarkup}
        <div class="model-vfoot">
          ${v.testing || test ? `<div class="model-vfoot-result">
            <span class="model-res">${v.testing ? '<span class="model-sp"></span>测试中'
              : test ? `<span class="model-resk ${test.status === "ok" ? "ok" : "bad"}">${test.status === "ok" ? "✓" : "！"}</span>${esc(voiceTestLabel(test))}` : ""}</span>
            ${test ? voiceTestDiagnostic(test) : ""}
            ${test?.audioUrl ? `<span class="model-vfoot-audio"><span class="model-audio-label">本次结果 · 试听</span><audio class="model-test-audio" controls preload="none" src="${esc(test.audioUrl)}" aria-label="${esc(lang.n)}语音合成结果试听"></audio></span>` : ""}
          </div>` : ""}
          <div class="model-vfoot-bar">
            <div class="model-vfoot-meta">
              <span class="model-sample">合成样句：${esc(VOICE_SAMPLES[lang.k] || "")}</span>
              <span class="model-note">${eff.primary ? "按当前实际生效引擎链试听，音频仅在此处播放，不会发送到聊天。" : (eff.canTest ? "将使用 AstrBot 当前会话默认语音服务试听。" : "当前没有已加载的语音服务可供试听。")}</span>
            </div>
            <button type="button" class="button small primary" data-ve-test ${!eff.canTest || v.testing ? "disabled" : ""}>${v.testing ? "测试中…" : "测试合成"}</button>
          </div>
        </div>
      </div>
      <div class="model-card model-voice-fallback-card" data-voice-fallback-card>
        <div class="model-phead"><div class="model-grow"><span class="model-eb">故障转移与容灾</span><h3>语音备用模型顺序</h3></div>
          <span class="model-tag n model-voice-drag-tag">${VOICE_FB_ICONS.grip}<span>支持拖拽与上下排序</span></span></div>
        <div class="model-voice-fb-grid">
          ${voiceFallbackCardMarkup(v, "general")}
          ${voiceLangFallbackCardMarkup(v)}
        </div>
      </div>
      ${channelMatrix}
      ${v.editorOpen ? ttsEditor(s) : ""}
      <div class="model-card"><div class="model-phead"><div class="model-grow"><span class="model-eb">语音请求</span><h3>合成超时与保存</h3></div></div>
        <div class="model-fd"><span class="model-cap">合成超时（秒）</span>
          <span class="model-unit"><input type="number" min="1" max="300" data-voice-field="voice_timeout_seconds" data-voice-timeout value="${esc(v.draft.timeout_seconds)}" ${disabled ? "disabled" : ""}><i>秒</i></span></div>
        <p class="model-voice-fb-desc">${!v.data.voice_enabled ? "语音回复未开启，请到「能力配置 → 表达 → 语音朗读」启用。" : "触发时机、概率、长度与 ASMR 策略在「能力配置 → 表达 → 语音朗读」配置。"}</p>
        <div class="model-editor-actions"><button type="button" class="button primary" data-voice-save ${disabled || v.stale || !isDirtyNow ? "disabled" : ""}>保存语音配置</button>
          ${v.pending ? '<button type="button" class="button" data-voice-retry>核对原保存结果</button>' : ""}
          ${v.stale ? '<button type="button" class="button" data-voice-rebase>核对后用当前版本保存</button>' : ""}</div></div>
      ${v.notice ? `<div class="model-notice ${v.bad ? "error" : ""}" role="status">${esc(v.notice)}</div>` : ""}
      <div class="cep-slot-host" data-cep-slot="models.voice" data-cep-compact="1" hidden></div></div>`; }
  function voiceSyncSaveButton(v) {
    const dirtyCount = v.data && v.draft ? Object.keys(voiceChanges(v)).length : 0;
    const isDirtyNow = dirtyCount > 0;
    const dis = v.busy || v.loading || v.pending || v.stale || !isDirtyNow;
    root?.querySelectorAll?.("[data-voice-save]")?.forEach?.(btn => { btn.disabled = dis; });
    const stickyBar = root?.querySelector?.("[data-voice-stickybar]");
    stickyBar?.classList?.toggle?.("is-dirty", isDirtyNow);
    const statusPill = root?.querySelector?.("[data-voice-status-pill]");
    if (statusPill) {
      statusPill.className = `model-voice-status-pill ${v.stale ? "is-warn" : isDirtyNow ? "is-dirty" : "is-clean"}`;
      statusPill.textContent = v.pending ? "保存待核对" : v.stale ? "版本已变化" : isDirtyNow ? `${dirtyCount} 项未保存` : "已与服务端同步";
    }
  }
  function voiceMarkFallbackFlash(v, which, pid) {
    if (!pid) return;
    v.ui.fbFlash = { which, pid };
    setTimeout(() => {
      if (v.ui.fbFlash && v.ui.fbFlash.which === which && v.ui.fbFlash.pid === pid) {
        v.ui.fbFlash = null;
      }
    }, 260);
  }
  function voiceSetFallbackList(v, which, nextList, feedback = "") {
    const formatted = formatVoiceFallbackChain(nextList);
    v.draft[voiceFallbackDraftKey(which)] = formatted;
    v.ui.fbFeedback ||= makeVoiceFallbackUiMap("");
    v.ui.fbFeedback[which] = feedback;
    clearVoiceTest(v);
  }
  function voiceAddFallbackTokens(v, which, rawText) {
    const current = voiceFallbackList(v, which);
    const incoming = String(rawText ?? "").split(/[,，;；\r\n]+/).map(x => x.trim()).filter(Boolean);
    if (!incoming.length) return;
    const next = [...current];
    let dup = 0, overflow = 0, lastAdded = "";
    for (const token of incoming) {
      if (next.includes(token)) { dup += 1; continue; }
      if (next.length >= VOICE_MAX_FALLBACKS) { overflow += 1; continue; }
      next.push(token);
      lastAdded = token;
    }
    const notes = [];
    if (dup) notes.push(`已忽略 ${dup} 个重复项`);
    if (overflow) notes.push(`超出 ${VOICE_MAX_FALLBACKS} 个上限的 ${overflow} 项未添加`);
    voiceSetFallbackList(v, which, next, notes.join("；"));
    if (lastAdded) voiceMarkFallbackFlash(v, which, lastAdded);
  }
  function voiceInput(s, event) { const v = s.voice; if (v.loading || v.busy) return; const t = event.target;
    if (t.matches("[data-voice-default-provider]")) {
      if (event.type !== "change" || !v.draft || v.pending) return;
      const nextDefault = t.value;
      v.draft.default_provider_id = nextDefault;
      const pinnedLangs = (v.data?.languages || [])
        .map(item => ({ k: item.k, n: item.n, bind: voiceBinding(v, item) }))
        .filter(item => Boolean(item.bind) && item.bind !== nextDefault);
      v.ui.pinPrompt = pinnedLangs.length ? { newDefault: nextDefault, pinnedLangs } : null;
      clearVoiceTest(v); render(); return;
    }
    if (t.matches("[data-voice-provider]")) { if (event.type !== "change" || !v.draft || v.pending) return;
      v.draft.bindings[voiceCurrent(v).k] = t.value; v.ui.pinPrompt = null; clearVoiceTest(v); render(); return; }
    if (t.matches("[data-voice-channel]")) { if (event.type !== "change" || !v.draft || v.pending) return;
      const channel = t.dataset.voiceChannel; if (!v.draft.channels[channel]) v.draft.channels[channel] = {};
      const lang = t.dataset.voiceMatrixLang || voiceCurrent(v).k;
      v.draft.channels[channel][lang] = t.value; clearVoiceTest(v); render(); return; }
    if (t.matches("[data-voice-fb-add]")) {
      if (event.type !== "change" || !v.draft || v.pending) return;
      const which = t.dataset.voiceFbAdd;
      if (t.value) voiceAddFallbackTokens(v, which, t.value);
      render(); return;
    }
    if (t.matches("[data-voice-fb-manual-input]")) {
      const which = t.dataset.voiceFbManualInput;
      v.ui.fbManualText ||= makeVoiceFallbackUiMap("");
      v.ui.fbManualText[which] = t.value;
      return;
    }
    if (t.matches("[data-voice-timeout]")) { if (!v.draft || v.pending) return; v.draft.timeout_seconds = t.valueAsNumber; voiceSyncSaveButton(v); if (event.type === "change") renderAfterChange(); return; }
    if (t.matches("[data-tts-clear-secret]")) { const item = ttsSelected(v); if (!item || v.ttsBusy) return;
      const values = ttsValues(v, item), key = t.dataset.ttsClearSecret;
      values["clear_" + key] = t.checked;
      if (t.checked) {
        values[key] = "";
        secretRevealedSet(s).delete(`tts.${item.id}.${key}`);
      }
      if (event.type === "change") renderAfterChange();
      return; }
    if (t.matches("[data-tts-field]")) { const item = ttsSelected(v); if (!item || v.ttsBusy) return;
      const values = ttsValues(v, item), key = t.dataset.ttsField;
      const fieldDef = (item.fields || []).find(f => f.key === key);
      values[key] = t.type === "checkbox" ? t.checked : (t.type === "number" && Number.isFinite(t.valueAsNumber) ? t.valueAsNumber : t.value);
      if (fieldDef?.secret) {
        if (String(values[key] || "").trim()) values["clear_" + key] = false;
        const pillId = `tts.${item.id}.${key}`;
        const updated = syncSecretLiveUi(s, pillId, {
          saved: Boolean(fieldDef.set),
          hint: fieldDef.secret_hint || "",
          draft: values[key],
          clear: Boolean(values["clear_" + key]),
        }, { eyeId: pillId, inputEl: t });
        if (event.type === "change" && !updated) renderAfterChange();
        return;
      }
      if (event.type === "change") renderAfterChange(); return; }
    if (t.matches("[data-tts-enable]")) { const item = ttsSelected(v); if (!item || v.ttsBusy) return;
      ttsValues(v, item).enable = t.checked; if (event.type === "change") renderAfterChange(); return; }
    if (t.matches("[data-tts-type]")) { if (event.type !== "change") return; v.createDraft.key = t.value; render(); return; }
    if (t.matches("[data-tts-id]")) { v.createDraft.id = t.value; return; }
    if (t.matches("[data-tts-pick]")) { v.editorId = t.value; if (event.type === "change") render(); return; } }
  function voiceClick(s, event) { const v = s.voice, t = event.target;
    const layerBtn = t.closest("[data-voice-layer]");
    if (layerBtn) {
      const nextLayer = layerBtn.dataset.voiceLayer;
      if (!["role", "window"].includes(nextLayer) || nextLayer === v.layer || v.loading || v.busy) return;
      if (nextLayer === "window" && !concreteVoiceWindowSelected()) return;
      if (voiceDirty(v) || v.pending) {
        v.bad = true;
        v.notice = "请先保存或放弃当前作用域的未保存改动，再切换作用域。";
        render(); return;
      }
      v.layer = nextLayer;
      v.loaded = false;
      v.ui.pinPrompt = null;
      clearVoiceTest(v);
      void voiceRefresh(s);
      return;
    }
    if (t.closest("[data-voice-discard]")) {
      if (v.busy || v.loading || !v.data || v.pending) return;
      v.draft = voiceDraft(v.data);
      v.ui.pinPrompt = null;
      v.ui.fbFeedback = makeVoiceFallbackUiMap("");
      v.bad = false; v.notice = "已放弃未保存的语音改动。";
      clearVoiceTest(v); render(); return;
    }
    if (t.closest("[data-voice-reset-window]")) {
      const fields = Array.isArray(v.data?.window_override_fields) ? v.data.window_override_fields : [];
      if (v.layer === "window" && fields.length) void voiceSave(s, false, { reset_to_inherit: fields });
      return;
    }
    const resetField = t.closest("[data-voice-reset-field]");
    if (resetField) {
      const fname = resetField.dataset.voiceResetField;
      if (v.layer === "window" && fname) void voiceSave(s, false, { reset_to_inherit: [fname] });
      return;
    }
    if (t.closest("[data-voice-sync-all-langs]") || t.closest("[data-voice-follow-default-all]")) {
      if (v.busy || v.loading || v.pending || !v.draft) return;
      for (const item of v.data?.languages || []) v.draft.bindings[item.k] = "";
      v.ui.pinPrompt = null;
      clearVoiceTest(v);
      v.bad = false;
      v.notice = "已将中文、日语、英语全部改为跟随通用 TTS，点击「保存语音配置」后生效。";
      render(); return;
    }
    if (t.closest("[data-voice-keep-lang-pins]")) {
      v.ui.pinPrompt = null;
      render(); return;
    }
    const matrixToggle = t.closest("[data-voice-matrix-toggle]");
    if (matrixToggle) {
      v.ui.matrixOpen = !v.ui.matrixOpen;
      v.ui.matrixTouched = true;
      const card = root?.querySelector?.("[data-voice-matrix-card]");
      const body = root?.querySelector?.("[data-voice-matrix-body]");
      if (card && body && card.nodeType === 1 && body.nodeType === 1) {
        card.classList.toggle("is-open", v.ui.matrixOpen);
        body.classList.toggle("is-open", v.ui.matrixOpen);
        matrixToggle.setAttribute("aria-expanded", v.ui.matrixOpen ? "true" : "false");
        return;
      }
      render(); return;
    }
    const fbMove = t.closest("[data-voice-fb-move]");
    if (fbMove) {
      if (v.busy || v.loading || v.pending || !v.draft) return;
      const which = fbMove.dataset.voiceFbWhich;
      const dir = fbMove.dataset.voiceFbMove;
      const idx = Number(fbMove.dataset.voiceFbIndex);
      const list = voiceFallbackList(v, which);
      const nextIdx = dir === "up" ? idx - 1 : idx + 1;
      if (Number.isInteger(idx) && idx >= 0 && nextIdx >= 0 && nextIdx < list.length) {
        [list[idx], list[nextIdx]] = [list[nextIdx], list[idx]];
        voiceSetFallbackList(v, which, list);
        voiceMarkFallbackFlash(v, which, list[nextIdx]);
        render();
        const picker = root?.querySelector?.(`[data-voice-fb-picker="${which}"]`);
        const sameDirBtn = picker?.querySelector?.(`[data-voice-fb-move="${dir}"][data-voice-fb-index="${nextIdx}"]`);
        const altDir = dir === "up" ? "down" : "up";
        const fallbackBtn = (sameDirBtn && !sameDirBtn.disabled)
          ? sameDirBtn
          : (picker?.querySelector?.(`[data-voice-fb-move="${altDir}"][data-voice-fb-index="${nextIdx}"]`)
            || picker?.querySelector?.(`[data-voice-fb-remove="${which}"][data-voice-fb-index="${nextIdx}"]`));
        fallbackBtn?.focus?.({ preventScroll: true });
      }
      return;
    }
    const fbRemove = t.closest("[data-voice-fb-remove]");
    if (fbRemove) {
      if (v.busy || v.loading || v.pending || !v.draft) return;
      const which = fbRemove.dataset.voiceFbRemove;
      const idx = Number(fbRemove.dataset.voiceFbIndex);
      const list = voiceFallbackList(v, which);
      if (Number.isInteger(idx) && idx >= 0 && idx < list.length) {
        list.splice(idx, 1);
        voiceSetFallbackList(v, which, list);
        render();
      }
      return;
    }
    const fbTab = t.closest("[data-voice-fb-tab]");
    if (fbTab) {
      const nextLang = fbTab.dataset.voiceFbTab;
      if (VOICE_FALLBACK_LANGS.includes(nextLang) && v.ui.fbLang !== nextLang) {
        v.ui.fbLang = nextLang;
        v.ui.userPickedFbLang = true;
        render();
      }
      return;
    }
    const fbManualToggle = t.closest("[data-voice-fb-manual-toggle]");
    if (fbManualToggle) {
      const which = fbManualToggle.dataset.voiceFbManualToggle;
      v.ui.fbManualOpen ||= makeVoiceFallbackUiMap(false);
      v.ui.fbManualOpen[which] = !v.ui.fbManualOpen[which];
      render();
      if (v.ui.fbManualOpen[which]) {
        root?.querySelector?.(`[data-voice-fb-manual-input="${which}"]`)?.focus?.({ preventScroll: true });
      }
      return;
    }
    const fbManualCommit = t.closest("[data-voice-fb-manual-commit]");
    if (fbManualCommit) {
      if (v.busy || v.loading || v.pending || !v.draft) return;
      const which = fbManualCommit.dataset.voiceFbManualCommit;
      const text = String(v.ui.fbManualText?.[which] ?? "").trim();
      if (text) {
        voiceAddFallbackTokens(v, which, text);
        v.ui.fbManualText[which] = "";
        render();
      }
      return;
    }
    const clearChannel = t.closest("[data-voice-clear-channel]");
    if (clearChannel) {
      if (v.busy || v.loading || v.pending || !v.draft) return;
      const channel = clearChannel.dataset.voiceClearChannel;
      if (!v.draft.channels[channel]) v.draft.channels[channel] = {};
      for (const item of v.data.languages) v.draft.channels[channel][item.k] = "";
      clearVoiceTest(v); render(); return;
    }
    const lang = t.closest("[data-voice-lang]"); if (lang) {
      if (v.ui.lang !== lang.dataset.voiceLang) clearVoiceTest(v);
      v.ui.lang = lang.dataset.voiceLang;
      v.ui.userPickedLang = true;
      if (VOICE_FALLBACK_LANGS.includes(v.ui.lang)) v.ui.fbLang = v.ui.lang;
      render(); return;
    }
    if (t.closest("[data-voice-editor]")) { v.editorOpen = !v.editorOpen; if (v.editorOpen && !v.catalog) ttsCatalogLoad(s); render(); return; }
    if (t.closest("[data-tts-create-toggle]")) { v.creating = !v.creating; render(); return; }
    if (t.closest("[data-tts-create]")) { ttsCreate(s); return; }
    if (t.closest("[data-tts-save]")) { ttsSave(s); return; }
    if (t.closest("[data-tts-clone]")) { ttsClone(s); return; }
    if (t.closest("[data-tts-test]")) { ttsTest(s); return; }
    const unbind = t.closest("[data-voice-unbind]");
    if (unbind) { const current = voiceBinding(v, voiceCurrent(v));
      if (current) v.data.languages.forEach(item => { if (item.k !== v.ui.lang && voiceBinding(v, item) === current) v.draft.bindings[item.k] = ""; });
      clearVoiceTest(v); v.bad = false; v.notice = "已解除其他语种的同一服务绑定，保存语音配置后生效。"; render(); return; }
    if (t.closest("[data-voice-refresh]")) { voiceRefresh(s); return; }
    if (t.closest("[data-voice-save]")) { voiceSave(s); return; }
    if (t.closest("[data-voice-retry]")) { voiceSave(s, true); return; }
    if (t.closest("[data-voice-rebase]")) { v.stale = false; render(); return; }
    if (t.closest("[data-ve-test]")) voiceTest(s); }
  function voiceDragDrop(s, event) {
    const v = s.voice;
    if (!v || !v.draft || v.busy || v.loading || v.pending) return;
    const row = event.target?.closest?.("[data-voice-fb-row]");
    if (event.type === "dragstart") {
      if (!row) return;
      voiceFbDragState = { which: row.dataset.voiceFbRow, index: Number(row.dataset.voiceFbIndex) };
      try { event.dataTransfer?.setData?.("text/plain", String(voiceFbDragState.index)); } catch {}
      row.classList?.add?.("is-dragging");
      return;
    }
    if (event.type === "dragend") {
      voiceFbDragState = null;
      root?.querySelectorAll?.(".model-voice-fb-row.is-dragging, .model-voice-fb-row.is-drop-before, .model-voice-fb-row.is-drop-after")
        ?.forEach?.(el => el.classList?.remove?.("is-dragging", "is-drop-before", "is-drop-after"));
      return;
    }
    if (!voiceFbDragState || !row || row.dataset.voiceFbRow !== voiceFbDragState.which) return;
    if (event.type === "dragover") {
      event.preventDefault?.();
      const rect = row.getBoundingClientRect?.();
      const after = rect ? event.clientY > rect.top + rect.height / 2 : false;
      row.classList?.toggle?.("is-drop-before", !after);
      row.classList?.toggle?.("is-drop-after", after);
      return;
    }
    if (event.type === "dragleave") {
      row.classList?.remove?.("is-drop-before", "is-drop-after");
      return;
    }
    if (event.type === "drop") {
      event.preventDefault?.();
      const targetIdx = Number(row.dataset.voiceFbIndex);
      const rect = row.getBoundingClientRect?.();
      const after = rect ? event.clientY > rect.top + rect.height / 2 : false;
      const fromIdx = voiceFbDragState.index;
      const which = voiceFbDragState.which;
      voiceFbDragState = null;
      const list = voiceFallbackList(v, which);
      if (Number.isInteger(fromIdx) && Number.isInteger(targetIdx) && fromIdx !== targetIdx && fromIdx >= 0 && fromIdx < list.length) {
        const [moved] = list.splice(fromIdx, 1);
        let insertAt = targetIdx + (after ? 1 : 0);
        if (fromIdx < insertAt) insertAt -= 1;
        list.splice(Math.max(0, Math.min(list.length, insertAt)), 0, moved);
        voiceSetFallbackList(v, which, list);
        voiceMarkFallbackFlash(v, which, moved);
        render();
      }
    }
  }
  /* ---------- optional Laya decision model (Engine Room) ---------- */
  const LAYA_DEFAULT_INTENT_HEAD_COUNT = 22;
  const LAYA_DUAL_ZONE_NAV_TTL_MS = 10 * 60 * 1000;
  function layaIntentHeadCount(data) {
    const manifest = data?.intent_bundle_manifest;
    if (manifest && typeof manifest === "object") {
      const manifestCount = Number(manifest.head_count);
      if (Number.isFinite(manifestCount) && manifestCount > 0) return Math.round(manifestCount);
      const coreLen = Array.isArray(manifest.core_heads) ? manifest.core_heads.length : 0;
      const condLen = Array.isArray(manifest.conditional_heads) ? manifest.conditional_heads.length : 0;
      if (coreLen + condLen > 0) return coreLen + condLen;
    }
    const n = Number(data?.turn_intent_head_count ?? data?.intent_head_count);
    return Number.isFinite(n) && n > 0 ? Math.round(n) : LAYA_DEFAULT_INTENT_HEAD_COUNT;
  }
  function layaHasAnyDirtyGuard(ownDirty) {
    if (typeof window !== "undefined" && typeof window.CompanionLayaControlCenter?.hasAnyDirtyGuard === "function") {
      return window.CompanionLayaControlCenter.hasAnyDirtyGuard(ownDirty);
    }
    if (ownDirty) return true;
    return typeof window !== "undefined" && Boolean(
      window.CompanionPageGuards?.dirty?.()?.length
      || window.CompanionWorkbench?.dirtyEditors?.()?.length
      || window.CompanionProduct?.workspaceDirtyDrafts?.()?.length
    );
  }
  let layaPendingDualNav = null;
  let layaDetachPendingDualNavWatchers = null;
  function layaClearPendingDualNav() {
    layaPendingDualNav = null;
    if (typeof layaDetachPendingDualNavWatchers === "function") {
      try { layaDetachPendingDualNavWatchers(); } catch {}
      layaDetachPendingDualNavWatchers = null;
    }
  }
  function layaAttachStandaloneDualNavCancelWatchers(triggerEvent, onCancel) {
    if (typeof document === "undefined" || typeof document.addEventListener !== "function") return null;
    const dlg = document.querySelector?.("#confirmationDialog");
    const isBusy = d => Boolean(d?.open && d.getAttribute?.("aria-busy") === "true");
    const onDocClick = ev => {
      if (ev === triggerEvent) return;
      const d = dlg || document.querySelector?.("#confirmationDialog");
      if (isBusy(d) || ev.target?.closest?.("#confirmationAccept, #confirmationSave")) return;
      const b = d && ev.target === d && typeof d.getBoundingClientRect === "function" ? d.getBoundingClientRect() : null;
      const inDlg = Boolean(d?.open && d.contains?.(ev.target) && (ev.target !== d || (b && (b.width > 0 || b.height > 0) && ev.clientX >= b.left && ev.clientX <= b.right && ev.clientY >= b.top && ev.clientY <= b.bottom)));
      if (inDlg && !ev.target?.closest?.("#confirmationCancel")) return;
      onCancel();
    };
    const onDocKeydown = ev => { if (ev.key === "Escape" && !isBusy(dlg || document.querySelector?.("#confirmationDialog"))) onCancel(); };
    const onDialogClose = () => { if (!dlg || dlg.returnValue !== "confirm") onCancel(); };
    document.addEventListener("click", onDocClick, true);
    document.addEventListener("keydown", onDocKeydown, true);
    dlg?.addEventListener?.("close", onDialogClose);
    return () => { document.removeEventListener("click", onDocClick, true); document.removeEventListener("keydown", onDocKeydown, true); dlg?.removeEventListener?.("close", onDialogClose); };
  }
  function layaStagePendingDualNav(pending, triggerEvent) {
    layaClearPendingDualNav();
    layaPendingDualNav = pending;
    const attach = typeof window !== "undefined" && typeof window.CompanionLayaControlCenter?.attachDualNavCancelWatchers === "function"
      ? window.CompanionLayaControlCenter.attachDualNavCancelWatchers
      : layaAttachStandaloneDualNavCancelWatchers;
    layaDetachPendingDualNavWatchers = attach(triggerEvent, layaClearPendingDualNav);
  }
  function layaDualReadNav(expectedTarget = "models") {
    if (typeof window === "undefined") return null;
    if (typeof window.CompanionLayaControlCenter?.readDualZoneNav === "function") {
      return window.CompanionLayaControlCenter.readDualZoneNav(expectedTarget);
    }
    const raw = window.__CompanionLayaDualZoneNav;
    if (!raw || typeof raw !== "object") return null;
    if (raw.createdAt && Date.now() - Number(raw.createdAt) > LAYA_DUAL_ZONE_NAV_TTL_MS) {
      window.__CompanionLayaDualZoneNav = null;
      return null;
    }
    if (expectedTarget && raw.to !== expectedTarget) return null;
    return raw;
  }
  function layaDualRecordJump(payload = {}) {
    if (typeof window === "undefined") return null;
    if (typeof window.CompanionLayaControlCenter?.recordDualZoneJump === "function") {
      return window.CompanionLayaControlCenter.recordDualZoneJump(payload);
    }
    const record = {
      from: String(payload.from || "models"),
      fromLabel: String(payload.fromLabel || "Laya 判断（引擎机房）"),
      to: String(payload.to || "hub"),
      focusSelector: String(payload.focusSelector || ""),
      openCollapsible: String(payload.openCollapsible || ""),
      reason: String(payload.reason || ""),
      focused: false,
      createdAt: Date.now(),
    };
    window.__CompanionLayaDualZoneNav = record;
    return record;
  }
  function layaDualClearNav() {
    if (typeof window === "undefined") return;
    if (typeof window.CompanionLayaControlCenter?.clearDualZoneNav === "function") {
      window.CompanionLayaControlCenter.clearDualZoneNav();
    } else {
      window.__CompanionLayaDualZoneNav = null;
    }
  }
  function layaReturnBreadcrumbMarkup() {
    const nav = layaDualReadNav("models");
    if (!nav) return "";
    return `<nav class="laya-dual-breadcrumb" data-laya-return-breadcrumb aria-label="快捷返回来源页">
      <button type="button" class="laya-dual-breadcrumb-back" data-laya-return-back data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">
        <i data-lucide="arrow-left" aria-hidden="true"></i><span>返回 ${esc(nav.fromLabel || "Laya 控制中心")}</span>
      </button>
      ${nav.reason ? `<span class="laya-dual-breadcrumb-note">${esc(nav.reason)}</span>` : ""}
      <button type="button" class="laya-dual-breadcrumb-dismiss" data-laya-return-dismiss aria-label="关闭返回提示"><i data-lucide="x" aria-hidden="true"></i></button>
    </nav>`;
  }
  function layaConsumeDualZoneFocus(s) {
    if (!s || s.tab !== "laya" || !s.laya?.data || s.laya.loading || !useLiveDom() || !root?.isConnected) return false;
    const nav = layaDualReadNav("models");
    if (!nav || nav.focused) return false;
    const openId = String(nav.openCollapsible || "").trim();
    if (openId) {
      window.CompanionCollapsibleState?.setOpen?.(openId, true);
      const safeOpen = globalThis.CSS?.escape?.(openId) || openId.replace(/["\\]/g, "\\$&");
      const details = root.querySelector(`[data-collapsible-id="${safeOpen}"]`);
      if (details && details.tagName === "DETAILS") details.open = true;
    }
    const sel = String(nav.focusSelector || "").trim();
    if (!sel) {
      nav.focused = true;
      return true;
    }
    const targetsOnnxInput = sel.includes("data-laya-onnx-dir");
    if (targetsOnnxInput && s.laya.onnxLoaded !== true) {
      if (useLiveDom() && !s.laya.onnxLoading) void layaLoadOnnxModelDir(s, version);
      return false;
    }
    const ticket = version;
    nav.focused = true;
    const applyFocus = () => {
      const isSameNav = layaDualReadNav("models") === nav;
      if (!current(ticket, s) || s.tab !== "laya" || s.laya?.loading || !isSameNav) {
        if (isSameNav) nav.focused = false;
        return;
      }
      let target = null;
      for (const part of sel.split(",").map(x => x.trim()).filter(Boolean)) {
        try { target = root.querySelector(part); } catch { target = null; }
        if (target) break;
      }
      if (!target) {
        if (layaDualReadNav("models") === nav) nav.focused = false;
        return;
      }
      let cur = target.parentElement;
      while (cur && cur !== root) {
        if (cur.tagName === "DETAILS" && !cur.open) {
          cur.open = true;
          const cid = cur.dataset?.collapsibleId || cur.getAttribute?.("data-collapsible-id");
          if (cid) window.CompanionCollapsibleState?.setOpen?.(cid, true);
        }
        cur = cur.parentElement;
      }
      target.scrollIntoView?.({ behavior: isReducedMotion() ? "instant" : "smooth", block: "center" });
      if (typeof window.CompanionSearchHighlight === "function") {
        window.CompanionSearchHighlight(target);
      } else {
        target.classList?.add?.("is-search-target");
        const timer = setTimeout(() => target.classList?.remove?.("is-search-target"), 2400);
        timer?.unref?.();
      }
      const isDirectEnabledControl = target.matches?.("button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary");
      const focusable = isDirectEnabledControl
        ? target
        : target.querySelector?.("button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary");
      if (focusable) {
        focusable.focus?.({ preventScroll: true });
      } else {
        const container = target.disabled
          ? (target.closest?.(".model-laya-onnx-box, .model-laya-fd, .model-laya-section, .model-card") || target)
          : target;
        if (!container.hasAttribute?.("tabindex")) container.setAttribute?.("tabindex", "-1");
        container.focus?.({ preventScroll: true });
      }
    };
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(applyFocus);
    else applyFocus();
    return true;
  }
  const LAYA_DECISION_FIELDS = [
    ["turn_state", "判断是否说完", "完整表达、明确补充中或暂不确定"],
    ["action", "判断对话行为", "回复、等待、静默、澄清或群聊插话"],
    ["reply_intent", "判断回复意图", "回答、确认、追问、安慰、解释或总结"],
    ["reply_style", "判断表达风格", "简洁、自然、详细、认真或轻松"],
    ["reply_form", "判断回复形式", "文字、语音、文字加语音或图片"],
    ["segment_mode", "判断分段倾向", "单条、自然分段或保持内容完整"],
    ["tool_need", "判断能力需求", "只提供能力提示，不负责授权或发起工具"],
  ];
  const layaCustomHeadersText = raw => {
    if (typeof raw === "string") return raw.trim();
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return "";
    const entries = Object.entries(raw).filter(([k, v]) => String(k || "").trim() && typeof v === "string");
    return entries.length ? JSON.stringify(Object.fromEntries(entries), null, 2) : "";
  };
  const layaParseCustomHeaders = text => {
    const clean = String(text ?? "").trim();
    if (!clean) return { ok: true, value: {} };
    try {
      const parsed = JSON.parse(clean);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        return { ok: false, error: "自定义请求头需填写 JSON 键值对对象，例如 {\"X-Token\": \"...\"}。" };
      }
      const out = {};
      for (const [k, v] of Object.entries(parsed)) {
        const key = String(k || "").trim();
        if (!key || typeof v !== "string") {
          return { ok: false, error: "自定义请求头的键与值均须为字符串。" };
        }
        out[key] = v;
      }
      return { ok: true, value: out };
    } catch {
      return { ok: false, error: "自定义请求头 JSON 格式无效，请检查引号与逗号。" };
    }
  };
  const LAYA_TIER_PROFILES = {
    gemini_decision: {
      tier: "gemini_decision", label: "Gemini Decision 2", shortLabel: "Gemini Decision",
      maxQuestions: 128, maxBatchTokens: 64000,
      privateMsgs: 16, groupMsgs: 28, debounceMsgs: 4, proactiveMsgs: 12, backgroundMsgs: 20,
    },
    official_jev: {
      tier: "official_jev", label: "官方原研 Jev", shortLabel: "官方原研 Jev",
      maxQuestions: 64, maxBatchTokens: 32000,
      privateMsgs: 12, groupMsgs: 24, debounceMsgs: 4, proactiveMsgs: 10, backgroundMsgs: 16,
    },
    compact_4b: {
      tier: "compact_4b", label: "紧凑 4B / 本地", shortLabel: "本地 4B",
      maxQuestions: 16, maxBatchTokens: 24000,
      privateMsgs: 6, groupMsgs: 18, debounceMsgs: 2, proactiveMsgs: 6, backgroundMsgs: 12,
    },
  };
  const layaDecisionFieldsFrom = data => Object.fromEntries(
    LAYA_DECISION_FIELDS.map(([key]) => [key, data?.decision_fields?.[key] !== false])
  );
  const layaOnnxDirty = l => Boolean(
    l && l.onnxAvailable === true && l.onnxDirDraft != null
    && String(l.onnxDirDraft).trim() !== String(l.onnxDirSaved ?? "").trim()
  );
  const layaOnnxHelpText = l => {
    if (l?.onnxAvailable === true) {
      if (!l?.onnxEditToken) {
        return "当前本地 ONNX 目录处于只读状态（编辑令牌未就绪），请点击「刷新」后重试。";
      }
      return "用于私聊语义补话选择「本地 ONNX」模式时的离线推理权重目录（对应 private_debounce_semantic.model_dir）。";
    }
    if (l?.onnxLoading === true || (useLiveDom() && l?.onnxLoaded !== true && l?.onnxAvailable !== false)) {
      return "正在读取本地 ONNX 目录配置…";
    }
    return "当前后端暂未暴露本地 ONNX 目录字段，可直接使用「复用 Laya」模式。";
  };
  const layaResolveTierProfile = (draft, data) => {
    const mode = String(draft?.mode || data?.mode || "local").trim().toLowerCase();
    const fmt = String(draft?.request_format || data?.request_format || "native").trim().toLowerCase();
    const endpoint = String(draft?.endpoint || data?.endpoint || "").trim().toLowerCase();
    const pid = String(draft?.astrbot_provider_id || data?.astrbot_provider_id || "").trim();
    let model = String(draft?.remote_model || "").trim();
    let prov = null;
    if (mode === "astrbot") {
      const providers = Array.isArray(data?.astrbot_decision?.providers) ? data.astrbot_decision.providers : [];
      const targetId = pid || String(data?.astrbot_decision?.default_provider_id || "").trim();
      prov = providers.find(p => String(p?.id || "") === targetId) || providers.find(p => p?.is_default) || providers[0] || null;
      if (prov) model = String(prov.model || prov.model_name || model || "").trim();
    }
    const modelLower = model.toLowerCase();
    const tail = modelLower.split("/").pop() || "";
    const pType = String(prov?.type || prov?.provider_type || "").toLowerCase();
    const origin = `${endpoint} ${String(prov?.api_base || prov?.endpoint || "").toLowerCase()} ${pid.toLowerCase()} ${String(prov?.id || "").toLowerCase()}`;
    if (mode === "local" || mode === "workers_ai" || fmt === "cloudflare") return LAYA_TIER_PROFILES.compact_4b;
    if (origin.includes("tokenrhythm") || modelLower.includes("tokenrhythm")) return LAYA_TIER_PROFILES.compact_4b;
    if (modelLower.includes("neohorse") || modelLower.includes("4b")) return LAYA_TIER_PROFILES.compact_4b;
    if (mode === "gemini_decision" || modelLower.includes("gemini-decision") || modelLower.includes("gemini_decision") || pType.includes("gemini_decision")) {
      return LAYA_TIER_PROFILES.gemini_decision;
    }
    const isOfficialJev = Boolean(tail) && !modelLower.includes("local") && !modelLower.includes("onnx") && tail !== "multilingual"
      && (tail === "jev" || tail.startsWith("jev-") || tail === "decider" || tail.startsWith("decider-"));
    if (prov?.supports_multimodal === true || prov?.supports_image_decisions === true) {
      return LAYA_TIER_PROFILES.gemini_decision;
    }
    const provMaxQ = Number(prov?.max_questions || 0);
    if (Number.isFinite(provMaxQ) && provMaxQ >= 64) {
      if (isOfficialJev && pType.includes("system_one") && provMaxQ <= 64) return LAYA_TIER_PROFILES.official_jev;
      return LAYA_TIER_PROFILES.gemini_decision;
    }
    if ((mode === "remote" || mode === "jev" || mode === "astrbot") && isOfficialJev) {
      return LAYA_TIER_PROFILES.official_jev;
    }
    if (mode === String(data?.mode || "").toLowerCase() && !draft?.remote_model && data?.capability_tier && LAYA_TIER_PROFILES[data.capability_tier]) {
      return LAYA_TIER_PROFILES[data.capability_tier];
    }
    return LAYA_TIER_PROFILES.compact_4b;
  };
  const layaDraftFrom = data => ({enabled: !!data.enabled, mode: data.mode || "local",
    astrbot_provider_id: String(data.astrbot_provider_id ?? ""),
    request_format: data.request_format || "native", remote_model: String(data.remote_model ?? ""),
    endpoint: String(data.endpoint ?? ""), local_model_path: String(data.local_model_path ?? ""),
    api_key: "", clear_api_key: false, proxy: String(data.proxy ?? ""),
    timeout_seconds: Number.isFinite(Number(data.timeout_seconds)) ? Math.max(1, Math.min(300, Number(data.timeout_seconds))) : 20,
    lane_isolation_enabled: data.lane_isolation_enabled !== false,
    foreground_max_concurrency: Math.max(1, Math.min(32, Number.isFinite(Number(data.foreground_max_concurrency)) ? Math.round(Number(data.foreground_max_concurrency)) : 8)),
    background_max_concurrency: Math.max(1, Math.min(8, Number.isFinite(Number(data.background_max_concurrency)) ? Math.round(Number(data.background_max_concurrency)) : 2)),
    max_questions_per_request: Math.max(0, Math.min(256, Number.isFinite(Number(data.max_questions_per_request)) ? Math.round(Number(data.max_questions_per_request)) : 0)),
    max_batch_tokens: Math.max(0, Math.min(1000000, Number.isFinite(Number(data.max_batch_tokens)) ? Math.round(Number(data.max_batch_tokens)) : 0)),
    multimodal_image_enabled: data.multimodal_image_enabled !== false,
    breaker_failure_threshold: Math.max(2, Math.min(10, Number.isFinite(Number(data.breaker_failure_threshold)) ? Math.round(Number(data.breaker_failure_threshold)) : 3)),
    breaker_cooldown_seconds: Math.max(5, Math.min(120, Number.isFinite(Number(data.breaker_cooldown_seconds)) ? Math.round(Number(data.breaker_cooldown_seconds)) : 15)),
    max_retries: Math.max(0, Math.min(2, Number.isFinite(Number(data.max_retries)) ? Math.round(Number(data.max_retries)) : 0)),
    fallback_mode: String(data.fallback_mode ?? ""),
    fallback_astrbot_provider_id: String(data.fallback_astrbot_provider_id ?? ""),
    fallback_endpoint: String(data.fallback_endpoint ?? ""),
    fallback_api_key: "",
    clear_fallback_api_key: false,
    fallback_remote_model: String(data.fallback_remote_model ?? ""),
    custom_headers_text: layaCustomHeadersText(data.custom_headers)});
  const layaProxyValue = l => String(l.draft?.proxy ?? "").trim();
  const layaChanges = l => { const changes = {};
    if (!l.data || !l.draft) return changes;
    const saved = layaDraftFrom(l.data);
    [
      "enabled", "mode", "astrbot_provider_id", "request_format", "remote_model", "endpoint",
      "timeout_seconds", "local_model_path",
      "lane_isolation_enabled", "foreground_max_concurrency",
      "background_max_concurrency", "max_questions_per_request", "max_batch_tokens",
      "multimodal_image_enabled", "breaker_failure_threshold", "breaker_cooldown_seconds",
      "max_retries", "fallback_mode", "fallback_astrbot_provider_id",
      "fallback_endpoint", "fallback_remote_model",
    ].forEach(key => {
      if (l.draft[key] !== saved[key]) changes[key] = l.draft[key];
    });
    if (l.draft.api_key) changes.api_key = l.draft.api_key;
    else if (l.draft.clear_api_key && l.data.api_key_set) changes.clear_api_key = true;
    if (l.draft.fallback_api_key) changes.fallback_api_key = l.draft.fallback_api_key;
    else if (l.draft.clear_fallback_api_key && l.data.fallback_api_key_set) changes.clear_fallback_api_key = true;
    if (String(l.draft.custom_headers_text ?? "").trim() !== saved.custom_headers_text) {
      const parsed = layaParseCustomHeaders(l.draft.custom_headers_text);
      if (parsed.ok) changes.custom_headers = parsed.value;
      else changes.__custom_headers_error = parsed.error;
    }
    /* 代理不是密钥：清空输入框就是「直连」，所以空串也要能提交；只有与已保存地址
       不同才算改动，否则保存按钮会一直亮着。 */
    if (layaProxyValue(l) !== String(l.data.proxy ?? "").trim()) changes.proxy = layaProxyValue(l);
    return changes; };
  const layaDirty = l => !!l.data && !!l.draft && Object.keys(layaChanges(l)).length > 0;
  const layaEndpointPath = value => String(value || "").trim().split(/[?#]/)[0].replace(/\/+$/, "");
  /* 两种官方服务都使用 SystemOne；按钮只填草稿，API Key 与保存仍由用户确认。 */
  const LAYA_PRESETS = {
    laya: {label: "Laya 官方", endpoint: "http://127.0.0.1:8000/v1/systemone", remote_model: "multilingual"},
    typesafe: {label: "TypeSafe Jev 官方", endpoint: "https://api.typesafe.ai/v1/systemone", remote_model: "jev-latest"},
    gemini_decision: {label: "Google Gemini Decision 官方", endpoint: "https://generativelanguage.googleapis.com/v1beta/decisions", remote_model: "gemini-decision-1"},
  };
  function layaApplyPreset(s, name) { const l = s.laya, preset = LAYA_PRESETS[name];
    if (!preset || !l.draft || l.loading || l.busy || l.onnxBusy) return;
    l.draft.endpoint = preset.endpoint; l.draft.remote_model = preset.remote_model; l.draft.request_format = "native";
    const protoName = name === "gemini_decision" ? "Gemini Decision" : "SystemOne";
    l.bad = false; l.notice = `已填入「${preset.label}」的 ${protoName} 地址与模型名，请填写 API Key 后保存。`; render(); }
  function layaProtocolAlert(l, mode) { const path = layaEndpointPath(l.draft?.endpoint);
    if (mode === "jev" && path.endsWith("/v1/systemone"))
      return '<div class="model-alert">当前接入方式是「OpenAI 兼容网关」，但地址以 <code>/v1/systemone</code> 结尾。TypeSafe 官方 Jev 请切换到「远程 HTTP 服务」；只有提供 <code>/v1/chat/completions</code> 的第三方中转才使用此方式。</div>';
    if (mode === "remote" && path.endsWith("/v1/chat/completions"))
      return '<div class="model-alert">当前接入方式是「远程 HTTP 服务」，但地址以 <code>/v1/chat/completions</code> 结尾。请改为 <code>/v1/systemone</code>，或切换到「OpenAI 兼容网关」；后端会拒绝这种跨协议配置。</div>';
    if (mode === "gemini_decision" && (path.endsWith("/v1/systemone") || path.endsWith("/v1/chat/completions")))
      return '<div class="model-alert">当前接入方式是「Google Gemini Decision (gemini-decision-1)」，协议路径为 <code>/v1beta/decisions</code>，不能填写 <code>/v1/systemone</code> 或 <code>/v1/chat/completions</code>。</div>';
    return ""; }
  const isGroupLaya = s => s?.status?.scope_kind === "group" || s?.laya?.logsScopeKind === "group" || s?.laya?.logsUnavailable === true;
  const layaLogsParams = s => (isGroupLaya(s) ? undefined : {scope: s?.laya?.logsScope || "all"});
  async function layaLoadOnnxModelDir(s, ticket = version) {
    const l = s?.laya;
    if (!l || l.onnxLoading || l.onnxBusy || l.onnxLoaded) return;
    const reqId = (l._onnxReqId = (l._onnxReqId || 0) + 1);
    l.onnxLoading = true;
    const syncOnnxDom = (dirDirty = false) => {
      if (!useLiveDom() || !root?.isConnected || s.tab !== "laya") return;
      const inputEl = root.querySelector("[data-laya-onnx-dir]");
      const saveBtn = root.querySelector("[data-laya-onnx-save]");
      const helpEl = root.querySelector("[data-laya-onnx-help]");
      if (inputEl && !dirDirty) inputEl.value = String(l.onnxDirDraft ?? "");
      if (inputEl) inputEl.disabled = Boolean(l.loading || l.busy || l.onnxBusy || !l.onnxAvailable || !l.onnxEditToken);
      if (saveBtn) {
        saveBtn.disabled = Boolean(l.loading || l.busy || l.onnxBusy || !l.onnxAvailable || !l.onnxEditToken || !layaOnnxDirty(l));
      }
      if (helpEl) helpEl.textContent = layaOnnxHelpText(l);
    };
    try {
      const hostOpts = await api("GET", "host-options");
      if (!current(ticket, s) || l._onnxReqId !== reqId || !hostOpts || typeof hostOpts !== "object") return;
      const lr = hostOpts.laya_runtime && typeof hostOpts.laya_runtime === "object" ? hostOpts.laya_runtime : null;
      const savedDir = String(lr?.semantic_debounce_model_dir ?? "");
      const prevSaved = String(l.onnxDirSaved ?? "");
      const dirDirty = l.onnxDirDraft != null && String(l.onnxDirDraft).trim() !== prevSaved.trim();
      l.onnxDirSaved = savedDir;
      if (!dirDirty) l.onnxDirDraft = savedDir;
      l.onnxEditToken = String(hostOpts.edit_tokens?.laya_runtime || "");
      l.onnxAvailable = lr != null && Object.hasOwn(lr, "semantic_debounce_model_dir");
      l.onnxLoaded = true;
      l.onnxLoading = false;
      syncOnnxDom(dirDirty);
      layaConsumeDualZoneFocus(s);
    } catch {
      if (current(ticket, s) && l._onnxReqId === reqId) {
        l.onnxAvailable = false;
        l.onnxLoaded = true;
        l.onnxLoading = false;
        syncOnnxDom(false);
        layaConsumeDualZoneFocus(s);
      }
    } finally {
      if (l._onnxReqId === reqId) {
        l.onnxLoading = false;
      }
    }
  }
  async function layaRefresh(s) { const l = s.laya, ticket = version; if (l.loading || l.busy || l.onnxBusy) return; const reqId = (l._layaRefreshReqId = (l._layaRefreshReqId || 0) + 1); l.loading = true; l.notice = "正在读取 Laya 配置…"; render();
    try { const [config, history] = await Promise.allSettled([api("GET", path + "/laya"), api("GET", path + "/laya/logs", layaLogsParams(s))]); if (!current(ticket, s) || l._layaRefreshReqId !== reqId) return;
      if (config.status === "rejected") throw config.reason;
      const data = config.value;
      if (!layaDirty(l) || l.stale) l.draft = layaDraftFrom(data); l.data = {...data, decision_fields: layaDecisionFieldsFrom(data)};
      l.logs = history.status === "fulfilled" ? history.value.events || [] : [];
      l.logsUnavailable = history.status === "fulfilled" && history.value.available === false;
      l.logsScopeKind = history.status === "fulfilled" ? history.value.scope_kind || "" : "";
      if (history.status === "fulfilled" && !isGroupLaya(s) && ["all", "current"].includes(history.value.scope)) l.logsScope = history.value.scope;
      l.logsError = history.status === "rejected";
      l.loaded = true; l._epoch = productMutationEpoch(); l.stale = false; l.bad = false; l.justReady = false; l.onnxLoaded = false; l.onnxLoading = false; l._onnxReqId = (l._onnxReqId || 0) + 1;
      l.notice = l.logsError ? "Laya 配置已读取；近期记录暂不可用。" : "已读取 Laya 接入状态。"; }
    catch (err) { if (!current(ticket, s) || l._layaRefreshReqId !== reqId) return; l.bad = true; l.notice = fail(err, "无法读取 Laya 配置。"); }
    finally { if (l._layaRefreshReqId === reqId) l.loading = false; if (current(ticket, s) && l._layaRefreshReqId === reqId) { render(); layaConsumeDualZoneFocus(s); if (useLiveDom()) void layaLoadOnnxModelDir(s, ticket); } } }
  async function layaSaveOnnxModelDir(s) {
    const l = s.laya;
    if (l.busy || l.onnxBusy || l.loading || !l.onnxEditToken) return;
    const nextDir = String(l.onnxDirDraft ?? "").trim();
    const ticket = version;
    const reqId = (l._onnxBusyReqId = (l._onnxBusyReqId || 0) + 1);
    l._onnxReqId = (l._onnxReqId || 0) + 1;
    l.onnxLoading = false;
    l.onnxBusy = true;
    l.onnxBad = false;
    l.onnxNotice = "正在保存本地 ONNX 模型目录…";
    render();
    try {
      const savedResp = await api("POST", "host-options/laya_runtime", {
        edit_token: l.onnxEditToken,
        changes: { semantic_debounce_model_dir: nextDir },
      });
      if (!current(ticket, s) || l._onnxBusyReqId !== reqId) return;
      l._onnxReqId = (l._onnxReqId || 0) + 1;
      l.onnxLoading = false;
      const nextToken = savedResp?.edit_tokens?.laya_runtime;
      if (nextToken) {
        l.onnxEditToken = String(nextToken);
      }
      l.onnxDirSaved = nextDir;
      l.onnxDirDraft = nextDir;
      l.onnxBad = false;
      l.onnxNotice = nextDir ? "已保存本地 ONNX 模型目录。" : "已清空自定义目录，将自动探测默认 ONNX 路径。";
      modelsEmitConfigChanged({ domain: "laya", group: "laya" });
      l._epoch = productMutationEpoch();
      if (!nextToken) {
        try {
          const refreshed = await api("GET", "host-options");
          if (current(ticket, s) && l._onnxBusyReqId === reqId && refreshed?.edit_tokens?.laya_runtime) {
            l.onnxEditToken = String(refreshed.edit_tokens.laya_runtime);
          }
        } catch {}
      }
      if (!current(ticket, s) || l._onnxBusyReqId !== reqId) return;
      try {
        await layaRefreshQuiet(s, ticket, { preserveDraft: true });
      } catch {}
    } catch (err) {
      if (!current(ticket, s) || l._onnxBusyReqId !== reqId) return;
      l.onnxBad = true;
      l.onnxNotice = fail(err, "保存本地 ONNX 模型目录失败，请刷新后重试。");
    } finally {
      if (l._onnxBusyReqId === reqId) l.onnxBusy = false;
      if (current(ticket, s) && l._onnxBusyReqId === reqId) render();
    }
  }
  async function layaSwitchLogsScope(s, nextScope) {
    const l = s.laya;
    if (!["all", "current"].includes(nextScope) || l.logsScope === nextScope || l.loading || isGroupLaya(s)) return;
    const ticket = version;
    l.logsScope = nextScope;
    l.logsError = false;
    l.logsLoading = true;
    render();
    try {
      const history = await api("GET", path + "/laya/logs", {scope: nextScope});
      if (!current(ticket, s) || l.logsScope !== nextScope) return;
      l.logs = history.events || [];
      l.logsUnavailable = history.available === false;
      l.logsScopeKind = history.scope_kind || "";
      l.logsError = false;
    } catch {
      if (!current(ticket, s) || l.logsScope !== nextScope) return;
      l.logsError = true;
    } finally {
      if (current(ticket, s) && l.logsScope === nextScope) { l.logsLoading = false; render(); }
    }
  }
  async function layaSave(s) { const l = s.laya; if (l.busy || l.onnxBusy || l.loading || !l.data || l.stale || !layaDirty(l)) return;
    const rawChanges = layaChanges(l);
    if (rawChanges.__custom_headers_error) {
      l.bad = true; l.notice = rawChanges.__custom_headers_error; render(); return;
    }
    /* 保存时总是带上代理地址（含空串）：空串就是直连，不能让「没提交」被误读成
       「保持原值」。 */
    const ticket = version, reqId = (l._layaBusyReqId = (l._layaBusyReqId || 0) + 1), changes = {...rawChanges, proxy: layaProxyValue(l)}; l.busy = true; l.notice = "正在保存 Laya 配置…"; render();
    try { const data = await api("POST", path + "/laya/save", {revision: l.data.revision, changes}); if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
      l.data = {...data, decision_fields: layaDecisionFieldsFrom(data)}; l.draft = layaDraftFrom(data);
      secretRevealedSet(s).delete("laya.api_key");
      secretRevealedSet(s).delete("laya.fallback_api_key");
      l.stale = false; l.bad = false; l.justReady = Boolean(data?.enabled && data?.endpoint_configured !== false && data?.breaker?.state !== "open"); l.notice = "Laya 配置已保存。";
      modelsEmitConfigChanged({ domain: "laya", group: "laya" });
      l._epoch = productMutationEpoch(); }
    catch (err) { if (!current(ticket, s) || l._layaBusyReqId !== reqId) return; l.bad = true; l.notice = fail(err, "Laya 配置保存未完成。"); }
    finally { if (l._layaBusyReqId === reqId) l.busy = false; if (current(ticket, s) && l._layaBusyReqId === reqId) render(); } }
  async function layaResetBreaker(s) {
    const l = s.laya; if (l.busy || l.onnxBusy || l.loading || !l.data) return;
    const ticket = version, reqId = (l._layaBusyReqId = (l._layaBusyReqId || 0) + 1); l.busy = true; l.notice = "正在重置 Laya 熔断器…"; render();
    try {
      const data = await api("POST", path + "/laya/breaker/reset", {});
      if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
      if (data && typeof data === "object" && Object.hasOwn(data, "enabled")) {
        const keepDraft = layaDirty(l);
        l.data = {...data, decision_fields: layaDecisionFieldsFrom(data)};
        if (!keepDraft) l.draft = layaDraftFrom(data);
      }
      l.bad = false; l.notice = "已手动重置 Laya 熔断器，后续请求将立即恢复探测。";
      modelsEmitConfigChanged({ domain: "laya", group: "laya" });
      await layaRefreshQuiet(s, ticket, { preserveDraft: true });
      if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
    } catch (err) {
      if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
      l.bad = true; l.notice = layaErrorText(err, "重置熔断失败，请确认后端已升级支持手动重置。");
    } finally { if (l._layaBusyReqId === reqId) l.busy = false; if (current(ticket, s) && l._layaBusyReqId === reqId) render(); }
  }
  async function layaResetMultimodalCache(s) {
    const l = s.laya; if (l.busy || l.onnxBusy || l.loading || !l.data) return;
    const ticket = version, reqId = (l._layaBusyReqId = (l._layaBusyReqId || 0) + 1); l.busy = true; l.notice = "正在清除多模态图文负向冷却缓存…"; render();
    try {
      const data = await api("POST", path + "/laya/multimodal/reset", {});
      if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
      if (data && typeof data === "object" && Object.hasOwn(data, "enabled")) {
        const keepDraft = layaDirty(l);
        l.data = {...data, decision_fields: layaDecisionFieldsFrom(data)};
        if (!keepDraft) l.draft = layaDraftFrom(data);
      }
      l.bad = false; l.notice = "已清除 30 分钟多模态负向缓存，下次图文判断将重新探测端点能力。";
      modelsEmitConfigChanged({ domain: "laya", group: "laya" });
      await layaRefreshQuiet(s, ticket, { preserveDraft: true });
      if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
    } catch (err) {
      if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
      l.bad = true; l.notice = layaErrorText(err, "清除多模态缓存失败，请确认后端已升级支持重置接口。");
    } finally { if (l._layaBusyReqId === reqId) l.busy = false; if (current(ticket, s) && l._layaBusyReqId === reqId) render(); }
  }
  /* 远程服务返回的 reason 已由后端脱敏，比 codes 里的通用文案更有诊断价值；
     状态码解释只在 Laya 这里使用，避免影响其他配置页的错误提示。 */
  const LAYA_HTTP_HINTS = {
    401: "鉴权失败（401 Unauthorized），请核对 API Key 是否有效或已过期",
    403: "服务端拒绝访问（403 Forbidden），请核对 API Key、访问权限或服务端白名单",
    404: "接口路径不存在（404 Not Found），请核对服务地址是否带有正确的接口前缀",
    407: "代理要求先完成鉴权（407 Proxy Authentication Required），请核对代理账号与密码",
    429: "请求过于频繁或额度已用尽（429 Too Many Requests），请稍后重试或检查服务配额",
    451: "服务端按地区或法律限制拒绝（451 Unavailable For Legal Reasons），不是插件故障；可更换网络出口，或填写「代理地址」后重试",
  };
  function layaHttpHint(status) {
    if (LAYA_HTTP_HINTS[status]) return LAYA_HTTP_HINTS[status];
    if (status === 500) return "服务端内部错误（500 Internal Server Error），请稍后重试或联系服务提供方";
    if (status === 502) return "网关未能从上游取得有效响应（502 Bad Gateway），请稍后重试";
    if (status === 503) return "服务暂时不可用（503 Service Unavailable），请稍后重试";
    if (status === 504) return "网关等待上游响应超时（504 Gateway Timeout），请稍后重试";
    if (status >= 500) return `服务端返回服务器错误（${status}），请稍后重试或联系服务提供方`;
    return `服务端返回 HTTP ${status}，请核对服务地址、凭据与网络出口`;
  }
  function layaErrorText(err, fallback) {
    const detail = String(err?.reason || "").trim();
    const http = /^Laya HTTP (\d{3})/.exec(detail);
    if (http) {
      const status = Number(http[1]);
      const body = detail.slice(http[0].length).replace(/^[：:\s·]+/, "").slice(0, 200);
      return `Laya HTTP ${status} · ${layaHttpHint(status)}${body ? `；服务端原文：${body}` : ""}`;
    }
    if (detail && !CODE.test(detail)) return detail;
    return errors[err?.code] || errors[err?.message] || fallback;
  }
  async function layaTest(s) { const l = s.laya; if (l.busy || l.onnxBusy || l.loading || !l.data) return;
    if (layaDirty(l)) { l.bad = true; l.notice = "请先保存当前 Laya 配置，再执行连接或模型下载测试。"; render(); return; }
    if ((l.draft?.mode || l.data.mode) === "local" && l.data.local_runtime_state === "gpu_unavailable") {
      l.bad = true;
      l.notice = "本地 Laya 无法测试：当前 AstrBot Python 的 PyTorch 不支持 CUDA。请安装 CUDA 版 PyTorch 并重启，或切换到远程 HTTP 服务。";
      render(); return;
    }
    const ticket = version, reqId = (l._layaBusyReqId = (l._layaBusyReqId || 0) + 1); l.busy = true; l.test = {status: "testing"}; l.notice = l.data.mode === "astrbot" ? "正在通过 AstrBot 判断提供商执行测试…" : l.data.mode === "local" ? "正在调用官方 Router；首次测试会自动下载检查点…" : l.data.mode === "jev" ? "正在调用 OpenAI 兼容网关…" : l.data.mode === "workers_ai" ? "正在调用 Cloudflare Workers AI…" : l.data.mode === "gemini_decision" ? "正在调用 Google Gemini Decision 接口…" : "正在调用官方 SystemOne HTTP 接口…"; render();
    try { const result = await api("POST", path + "/laya/test", {}, 600000); if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
      if (result?.status === "failed") {
        l.test = result; l.bad = true; l.notice = layaErrorText(result, "Laya 连接测试未完成。");
        render(); await layaRefreshQuiet(s, ticket); return;
      }
      l.test = result; l.justReady = true; l.notice = "Laya 调用完成；当前模式和检查点已验证。"; l.bad = false; await layaRefreshQuiet(s, ticket); }
    catch (err) { if (!current(ticket, s) || l._layaBusyReqId !== reqId) return; l.test = {status: "unknown", code: err.code || err.message, reason: err.reason || ""}; l.bad = true; l.notice = layaErrorText(err, "Laya 连接测试未完成。");
      /* 先把失败原因画出来，再补拉运行记录；日志读取慢时用户也不会一直停在等待态。 */
      render(); await layaRefreshQuiet(s, ticket); }
    finally { if (l._layaBusyReqId === reqId) l.busy = false; if (current(ticket, s) && l._layaBusyReqId === reqId) render(); } }
  async function layaRefreshQuiet(s, ticket, { preserveDraft = false } = {}) { const [config, history] = await Promise.allSettled([api("GET", path + "/laya"), api("GET", path + "/laya/logs", layaLogsParams(s))]);
    if (!current(ticket, s)) return;
    if (config.status === "fulfilled") {
      const keepDraft = preserveDraft && layaDirty(s.laya);
      s.laya.data = {...config.value, decision_fields: layaDecisionFieldsFrom(config.value)};
      if (!keepDraft) s.laya.draft = layaDraftFrom(config.value);
      s.laya._epoch = productMutationEpoch();
    }
    if (history.status === "fulfilled") {
      s.laya.logs = history.value.events || [];
      s.laya.logsUnavailable = history.value.available === false;
      s.laya.logsScopeKind = history.value.scope_kind || "";
      if (!isGroupLaya(s) && ["all", "current"].includes(history.value.scope)) s.laya.logsScope = history.value.scope;
      s.laya.logsError = false;
    }
    else s.laya.logsError = true; }
  /* ---------- DeepSeek search binding ---------- */
  const searchDirty = x => !!x.data && !!x.draft
    && (String(x.draft.deepseek_provider_id ?? "") !== String(x.data.deepseek_provider_id ?? "")
        || String(x.draft.source_priority || "auto") !== String(x.data.source_priority || "auto"));
  async function searchRefresh(s) { const x = s.search, ticket = version; if (x.loading || x.busy) return;
    x.loading = true; x.notice = "正在读取搜索服务配置…"; render();
    try { const data = await api("GET", path + "/search"); if (!current(ticket, s)) return;
      if (!searchDirty(x) || x.stale) x.draft = {deepseek_provider_id: String(data.deepseek_provider_id ?? ""), source_priority: data.source_priority || "auto"};
      x.data = data; x.loaded = true; x._epoch = productMutationEpoch(); x.stale = false; x.bad = false;
      x.notice = data.provider_available ? "已读取 DeepSeek 搜索 Provider。" : "当前选择的 Provider 未加载或已失效；搜索会改用 AstrBot 里配置的搜索服务。";
    } catch (err) { if (!current(ticket, s)) return; x.bad = true; x.notice = fail(err, "无法读取搜索服务配置。"); }
    finally { x.loading = false; if (current(ticket, s)) render(); } }
  async function searchSave(s) { const x = s.search; if (x.busy || x.loading || !x.data || x.stale || !searchDirty(x)) return;
    const ticket = version, changes = {deepseek_provider_id: String(x.draft.deepseek_provider_id ?? ""),
      source_priority: x.draft.source_priority || "auto"};
    x.busy = true; x.notice = "正在保存搜索服务配置…"; render();
    try { const data = await api("POST", path + "/search/save", {revision: x.data.revision, changes}); if (!current(ticket, s)) return;
      x.data = data; x.draft = {deepseek_provider_id: String(data.deepseek_provider_id ?? ""), source_priority: data.source_priority || "auto"}; x.stale = false; x.bad = false;
      x.notice = data.provider_available ? "搜索 Provider 已保存，后续搜索立即生效。" : "配置已保存，但 Provider 当前不可用；搜索会改用 AstrBot 里配置的搜索服务。";
      modelsEmitConfigChanged({ domain: "search" });
      x._epoch = productMutationEpoch();
    } catch (err) { if (!current(ticket, s)) return; x.bad = true; x.notice = fail(err, "搜索服务配置保存未完成。"); }
    finally { x.busy = false; if (current(ticket, s)) render(); } }
  function searchPane(s) { const x = s.search, data = x.data, draft = x.draft || {deepseek_provider_id: "", source_priority: "auto"};
    const providers = data?.providers || [], selected = draft.deepseek_provider_id || "";
    const unavailable = selected && !providers.some(item => item.id === selected);
    return `<div class="model-subpane model-laya-pane">
      <div class="model-card"><div class="model-phead"><div class="model-grow"><span class="model-eb">网页搜索与内容抓取</span><h3>DeepSeek 搜索服务</h3><p class="model-note">搜索使用 DeepSeek 官方 Search / Fetch API，不对应聊天模型任务。API 密钥由 AstrBot Provider 管理；V2 只保存 Provider 标识。优先级决定两条来源谁先试：自动＝优先 DeepSeek Provider（未选则 AstrBot 网页搜索）、优先 AstrBot＝先 AstrBot 网页搜索、优先 DeepSeek＝先 DeepSeek Provider。首选不可用时自动改用另一条。</p></div><button type="button" class="button small" data-search-refresh ${x.loading || x.busy ? "disabled" : ""}>刷新</button></div>
        <label class="model-fd"><span class="model-cap">DeepSeek API 凭据来源<em>只列出已加载且配置了 api.deepseek.com 的 Provider</em></span><select data-search-provider ${x.loading || x.busy || !data ? "disabled" : ""}>
          <option value="" ${selected ? "" : "selected"}>自动选择</option>${providers.map(item => `<option value="${esc(item.id)}" ${selected === item.id ? "selected" : ""}>${esc(item.name)} · ${esc(item.id)}</option>`).join("")}
          ${unavailable ? `<option value="${esc(selected)}" selected>${esc(selected)} · 当前不可用</option>` : ""}</select></label>
        ${data && !providers.length ? '<p class="model-note">未发现可用的 DeepSeek Provider。可在 AstrBot 模型提供方中配置官方 API，再刷新此页。</p>' : ""}
        ${unavailable ? '<div class="model-alert">已选 Provider 当前不可用；若 AstrBot 网页搜索已配置，搜索会改用它。</div>' : ""}
        <label class="model-fd"><span class="model-cap">搜索来源优先级<em>只影响“先试谁”，首选不可用时自动改用另一条</em></span><select data-search-priority ${x.loading || x.busy || !data ? "disabled" : ""}>
          ${[["auto","自动"],["astrbot","优先 AstrBot 网页搜索"],["deepseek","优先 DeepSeek Provider"]].map(([value,label])=>`<option value="${value}" ${(draft.source_priority || "auto") === value ? "selected" : ""}>${label}</option>`).join("")}</select></label>
        <div class="model-editor-actions"><button type="button" class="button primary" data-search-save ${!data || !searchDirty(x) || x.busy || x.loading || x.stale ? "disabled" : ""}>保存搜索配置</button></div>
        ${x.stale ? '<div class="model-alert">配置已在别处变化，请刷新后核对。</div>' : ""}${x.notice ? `<div class="model-notice${x.bad || unavailable ? " error" : ""}">${esc(x.notice)}</div>` : ""}
      </div>
      <div class="cep-slot-host" data-cep-slot="models.search" data-cep-compact="1" hidden></div>
    </div>`; }
  function searchInput(s, event) { const x = s.search, target = event.target;
    if (!x.draft || x.loading || x.busy) return;
    if (target.matches("[data-search-provider]")) x.draft.deepseek_provider_id = target.value;
    else if (target.matches("[data-search-priority]")) x.draft.source_priority = target.value;
    else return;
    x.bad = false; x.notice = "";
    if (event.type === "change") render(); }
  function searchClick(s, event) { const target = event.target;
    if (target.closest("[data-search-refresh]")) { searchRefresh(s); return; }
    if (target.closest("[data-search-save]")) searchSave(s); }
  /* ---------- Pricing v2 workbench delegation ---------- */
  const pricingWorkbench = () => window.CompanionPricingWorkbench || null;
  function pricingCtx(s) {
    const wb = pricingWorkbench();
    s.pricing ||= wb?.createState?.() || {loaded: false, loading: false, busy: false, data: null, draft: null};
    return {
      state: s, p: s.pricing, path, api, render, renderAfterChange,
      isCurrent: ticket => current(ticket, s), ticket: () => version, root: () => root, fail,
    };
  }
  /* ---------- Multi-station Quota Dashboard delegation ---------- */
  const quotaWorkbench = () => window.CompanionQuotaWorkbench || null;
  function syncQuotaTabBadge(s) {
    if (!useLiveDom() || !wsMain) return;
    const btn = wsMain.querySelector?.('[data-model-tab="quota"]');
    if (!btn) return;
    const badge = quotaWorkbench()?.tabBadge?.(s.quota) || "";
    let pill = btn.querySelector?.(".c");
    if (badge) {
      if (!pill) {
        pill = document.createElement("span");
        pill.className = "c";
        btn.appendChild(pill);
      }
      pill.textContent = badge;
    } else if (pill) {
      pill.remove?.();
    }
  }
  function quotaCtx(s) {
    const wb = quotaWorkbench();
    s.quota ||= wb?.createState?.() || {loaded: false, loading: false, busy: false, data: null, wizard: null};
    return {
      state: s, q: s.quota, path, api, render,
      syncTabBadge: () => syncQuotaTabBadge(s),
      isCurrent: ticket => current(ticket, s), ticket: () => version, root: () => root, fail,
    };
  }
  async function layaDecide(s) { const l = s.laya; if (l.busy || l.onnxBusy || l.loading || !l.data) return;
    if (layaDirty(l)) { l.bad = true; l.notice = "请先保存当前 Laya 配置，再执行决策预览。"; render(); return; }
    if ((l.draft?.mode || l.data.mode) === "local" && l.data.local_runtime_state === "gpu_unavailable") {
      l.bad = true;
      l.notice = "本地 Laya 无法调用：当前 AstrBot Python 的 PyTorch 不支持 CUDA。请安装 CUDA 版 PyTorch 并重启，或切换到远程 HTTP 服务。";
      render(); return;
    }
    const text = String(l.previewText || "").trim(); if (!text) { l.bad = true; l.notice = "先输入一段测试消息。"; render(); return; }
    const ticket = version, reqId = (l._layaBusyReqId = (l._layaBusyReqId || 0) + 1); l.busy = true; l.preview = {status: "testing"}; l.notice = "正在请求 Laya 进行语义分类…"; render();
    try { const result = await api("POST", path + "/laya/decide", {facts: {message_kind: "text", user_text: text}}, 125000); if (!current(ticket, s) || l._layaBusyReqId !== reqId) return;
      if (result?.status === "failed") {
        l.preview = result; l.bad = true; l.notice = layaErrorText(result, "Laya 决策调用未完成。");
        render(); await layaRefreshQuiet(s, ticket); return;
      }
      l.preview = result; l.notice = result.status === "skipped" ? "这条测试消息被规则跳过。" : "已收到 Laya 决策。"; l.bad = false; await layaRefreshQuiet(s, ticket); }
    catch (err) { if (!current(ticket, s) || l._layaBusyReqId !== reqId) return; l.preview = {status: "unknown", code: err.code || err.message, reason: err.reason || ""}; l.bad = true; l.notice = layaErrorText(err, "Laya 决策调用未完成。");
      /* 先让失败原因可见，再补拉运行记录，避免日志读取拖住错误提示。 */
      render(); await layaRefreshQuiet(s, ticket); }
    finally { if (l._layaBusyReqId === reqId) l.busy = false; if (current(ticket, s) && l._layaBusyReqId === reqId) render(); } }
  function layaField(l, key, label, hint, type = "text", badge = "", extraClass = "", attrs = null) {
    const value = l.draft?.[key] ?? "", disabled = l.loading || l.busy || l.onnxBusy;
    const cls = `model-fd model-laya-fd${extraClass ? " " + extraClass : ""}`;
    if (type === "bool") return `<label class="${cls}"><span class="model-laya-label"><span>${label}</span>${badge}</span><div class="model-laya-control"><span class="model-switch"><input type="checkbox" data-laya-field="${key}" ${value ? "checked" : ""} ${disabled ? "disabled" : ""}><i></i></span></div>${hint ? `<small class="model-laya-help">${hint}</small>` : ""}</label>`;
    const attrStr = attrs && typeof attrs === "object"
      ? Object.entries(attrs).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => ` ${k}="${esc(v)}"`).join("")
      : typeof attrs === "string" && attrs.trim() ? ` ${attrs.trim()}` : "";
    return `<label class="${cls}"><span class="model-laya-label"><span>${label}</span>${badge}</span><div class="model-laya-control"><input type="${type}" data-laya-field="${key}" value="${esc(value)}"${attrStr} ${disabled ? "disabled" : ""}></div>${hint ? `<small class="model-laya-help">${hint}</small>` : ""}</label>`;
  }
  function layaSelect(l, key, label, hint, options, extraClass = "") { const value = l.draft?.[key] || "", disabled = l.loading || l.busy || l.onnxBusy;
    const cls = `model-fd model-laya-fd${extraClass ? " " + extraClass : ""}`;
    return `<label class="${cls}"><span class="model-laya-label"><span>${label}</span></span><div class="model-laya-control"><select data-laya-field="${key}" ${disabled ? "disabled" : ""}>${options.map(([id, name]) => `<option value="${id}" ${value === id ? "selected" : ""}>${name}</option>`).join("")}</select></div>${hint ? `<small class="model-laya-help">${hint}</small>` : ""}</label>`; }
  function layaSanitizeCommand(value) {
    return String(value ?? "").replace(/\\\\\?\\UNC\\/g, "\\\\").replace(/\\\\\?\\/g, "");
  }
  function layaDeployExpanded(l, mode) {
    if (typeof l.deployOpen === "boolean") return l.deployOpen;
    return mode === "local" && !l.data?.package_installed;
  }
  function layaCommandBox(title, subtitle, field, command, buttonLabel, disabled) {
    const clean = layaSanitizeCommand(command || "");
    return `<div class="model-laya-codebox"><div class="model-laya-codehead"><span class="model-laya-codetitle"><strong>${title}</strong>${subtitle ? `<small>${subtitle}</small>` : ""}</span><button type="button" class="button small model-laya-copybtn" data-laya-copy="${field}" ${disabled ? "disabled" : ""}>${buttonLabel}</button></div><pre class="model-laya-code"><code>${esc(clean)}</code></pre></div>`;
  }
  function layaDeployDrawer(l, mode, disabled) {
    const open = layaDeployExpanded(l, mode);
    const pythonPath = layaSanitizeCommand(l.data.python_executable || "未知");
    const cachePath = layaSanitizeCommand(l.data.model_cache_path || "由 Hugging Face 默认配置决定");
    let eyebrow = "官方依赖与权重缓存", title = "本地安装命令与环境路径", summary = "Python 环境与权重缓存 · 首次本地推理自动拉取权重", countText = "1 条命令", body = "";
    if (mode === "astrbot") {
      eyebrow = "宿主原生复用";
      title = "AstrBot 判断提供商";
      summary = "直接复用 AstrBot 已配置的提供商与鉴权，无需重复填写地址与 API Key";
      countText = "接入说明";
      body = `<p class="model-note">选择「AstrBot 判断提供商」后，Laya 会直接调用 AstrBot 自身管理的模型提供方来执行群聊语义判断，无需单独填写服务端地址、代理或 API Key；判断失败只影响本轮判断，不会阻塞正常回复。</p>
        <div class="model-laya-envbar">
          <div class="model-state">默认提供商：<code>${esc(l.data.astrbot_decision?.default_provider_id || "跟随 AstrBot 当前默认")}</code> · 已识别候选提供商：<code>${(l.data.astrbot_decision?.providers || []).length}</code> 个</div>
          <div class="model-state">如需新增或修改提供商凭据，请前往 AstrBot 管理面板 → 模型提供商，完成后返回此页点击刷新。</div>
        </div>`;
    } else if (mode === "gemini_decision") {
      eyebrow = "Google 原生判断服务";
      title = "Google Gemini Decision (gemini-decision-1)";
      summary = "/v1beta/decisions 协议、鉴权头自动切换与原生图片多模态判断说明";
      countText = "接口说明";
      body = `<p class="model-note">Google Gemini Decision 使用原生 <code>/v1beta/decisions</code> 接口，支持 <code>choice</code>、<code>noul</code>（布尔概率）与 <code>score</code>（分档评分），零输出 Token 消耗，且支持直接传入内联 base64 图片执行高速群聊图片预审。官方域名 <code>generativelanguage.googleapis.com</code> 自动携带 <code>x-goog-api-key</code>，自定义中转或 OpenRouter 地址自动切换为 <code>Authorization: Bearer</code>。</p>
        <div class="model-laya-envbar">
          <div class="model-state">判断模型：<code>${esc(l.data.default_model || "gemini-decision-1")}</code> · 请求路径：<code>/v1beta/decisions</code> · 请求体：<code>{"model": ..., "input": ..., "questions": {...}}</code></div>
          <div class="model-state">留空服务地址时默认直连 Google 官方端点；需要代理出口时可在上方填写仅对 Laya 生效的代理地址。</div>
        </div>`;
    } else if (mode === "workers_ai") {
      eyebrow = "外部判断服务";
      title = "Cloudflare Workers AI";
      summary = "请求体外壳、模型标识与每日免费神经元额度说明";
      countText = "接口说明";
      body = `<p class="model-note">Cloudflare Workers AI 把模型判断放在 <code>/ai/run</code>：模型名写在请求体里，<code>state</code> 与 <code>questions</code> 需要嵌进 <code>input</code> 对象，而不是与 <code>model</code> 平级。插件会按这个外壳发送，并把返回的 <code>result</code> 解包成同一份 <code>answers</code> 决策合同；判断失败只影响本轮判断，不会阻塞正常回复。</p>
        <div class="model-laya-envbar">
          <div class="model-state">判断模型：<code>${esc(l.data.default_model || "@cf/cloudflare/clef")}</code> · 请求路径：<code>/ai/run</code> · 请求体：<code>{"model": ..., "input": {"state": ..., "questions": ...}}</code></div>
          <div class="model-state"><code>@cf/cloudflare/clef</code> 与 <code>clef-flash</code> 使用 Workers AI 每日免费神经元额度；<code>typesafe/jev-1.14.0</code> 等第三方模型不共享该额度，额度不足时 Cloudflare 返回 402，原因显示在上方运行记录里。</div>
        </div>`;
    } else if (mode === "jev") {
      eyebrow = "第三方中转";
      title = "OpenAI 兼容网关";
      summary = "chat/completions 合同封装口径与官方 SystemOne 区分";
      countText = "接口说明";
      body = `<p class="model-note">这种接入方式把判断请求包进一次 OpenAI 兼容的 <code>chat/completions</code> 调用，只适用于只提供该接口的第三方中转：模型按 state 与分类问题返回每个分类的概率，answers 沿用同一份决策合同。官方 TypeSafe Jev 不提供 <code>chat/completions</code>，请使用「远程 HTTP 服务」并填写 <code>/v1/systemone</code> 地址。判断失败只影响本轮判断，不会阻塞正常回复，也不需要本地 Python 包或权重缓存。</p>
        <div class="model-laya-envbar">
          <div class="model-state">判断模型：<code>${esc(l.data.default_model || "jev-latest")}</code> · 请求路径：<code>/v1/chat/completions</code> · 决策合同：<code>state + questions → answers</code></div>
          <div class="model-state">官方 TypeSafe Jev 走 SystemOne，不使用此接入方式。密钥只保存在插件数据目录的决策配置里，不写入调用日志；失败原因显示在上方运行记录。</div>
        </div>`;
    } else if (mode === "remote") {
      eyebrow = "官方依赖与远程部署";
      title = "本地安装与远程服务端部署命令";
      summary = "Python 环境与权重缓存 · 自建 SystemOne 服务端部署参考";
      countText = "3 条命令";
      body = `<div class="model-laya-deploy-grid is-two-col">
          <div class="model-laya-deploy-col">
            <p class="model-note">插件发行包不包含 Laya 包或检查点权重。若需在本机调试，可将命令复制到 AstrBot 所在环境执行；本地首次推理会由官方 Router 自动从 Hugging Face 下载所选检查点。</p>
            ${layaCommandBox("本机 Python 环境安装", "不覆盖已有 CUDA 版 PyTorch", "install_command", l.data.install_command, "复制安装命令", disabled)}
          </div>
          <div class="model-laya-deploy-col">
            <p class="model-note">远程服务端使用 Laya 官方 SystemOne 接口，地址以 <code>/v1/systemone</code> 结尾；服务端需单独部署，以下命令以本机 AstrBot Python 为示例。</p>
            ${layaCommandBox("远程服务端依赖安装", "含 FastAPI 与 Uvicorn 运行时", "remote_install_command", l.data.remote_install_command, "复制服务端安装命令", disabled)}
            ${layaCommandBox("启动 SystemOne 服务", "默认加载 multilingual 检查点", "remote_start_command", l.data.remote_start_command, "复制服务启动命令", disabled)}
          </div>
        </div>
        <div class="model-laya-envbar">
          <div class="model-state">Python：<code>${esc(pythonPath)}</code> · 权重缓存：<code>${esc(cachePath)}</code></div>
          <div class="model-state">上游源码与版本：<a href="https://github.com/NandhaKishorM/laya" target="_blank" rel="noreferrer">NandhaKishorM/laya</a> · <a href="https://huggingface.co/convaiinnovations/laya-multilingual" target="_blank" rel="noreferrer">Multilingual 权重</a></div>
        </div>`;
    } else {
      body = `<div class="model-laya-deploy-grid">
          <div class="model-laya-deploy-col">
            <p class="model-note">插件发行包不包含 Laya 包或检查点权重。将下方命令复制到 AstrBot 所在环境执行；本地首次推理会由官方 Router 自动从 Hugging Face 下载所选检查点。</p>
            ${layaCommandBox("安装 Laya Python 包", "本地使用 Classic 0.4.0 · multilingual 文本判断。Vega 需要独立的 Reader 和推理接口。保留现有 PyTorch。", "install_command", l.data.install_command, "复制安装命令", disabled)}
          </div>
        </div>
        <div class="model-laya-envbar">
          <div class="model-state">Python：<code>${esc(pythonPath)}</code> · 权重缓存：<code>${esc(cachePath)}</code></div>
          <div class="model-state">上游源码与版本：<a href="https://github.com/NandhaKishorM/laya" target="_blank" rel="noreferrer">NandhaKishorM/laya</a> · <a href="https://huggingface.co/convaiinnovations/laya-multilingual" target="_blank" rel="noreferrer">Multilingual 权重</a></div>
        </div>`;
    }
    const stateLabel = open ? "收起" : `展开查看 ${countText}`;
    return `<section class="model-card model-laya-deploy-card${open ? " is-open" : ""}" aria-label="${esc(title)}">
      <button type="button" class="model-laya-deploy-toggle" data-laya-deploy-toggle aria-expanded="${open ? "true" : "false"}">
        <span class="model-laya-deploy-copy">
          <span class="model-eb">${eyebrow}</span>
          <h3>${title}</h3>
          <small>${summary}</small>
        </span>
        <span class="model-laya-deploy-state"><span>${stateLabel}</span><i class="model-laya-deploy-chev" aria-hidden="true">▾</i></span>
      </button>
      <div class="model-laya-deploy-shell"${open ? "" : ' inert aria-hidden="true"'}><div class="model-laya-deploy-inner"><div class="model-laya-deploy-body">${body}</div></div></div>
    </section>`;
  }
  async function layaCopyInstall(s, field) { const command = layaSanitizeCommand(s.laya.data?.[field || "install_command"] || ""); if (!command) return;
    let copied = false;
    if (typeof window !== "undefined" && typeof window.CompanionClipboard?.copyText === "function") {
      copied = await window.CompanionClipboard.copyText(command);
    } else if (typeof navigator !== "undefined" && typeof navigator?.clipboard?.writeText === "function") {
      try { await navigator.clipboard.writeText(command); copied = true; } catch { copied = false; }
    }
    if (copied) { s.laya.notice = field === "torch_install_command" ? "已复制 CUDA 版 PyTorch 安装命令；请按驱动确认 cu128 是否兼容，安装后重启 AstrBot。" : field === "remote_start_command" ? "已复制 Laya 服务启动命令。" : field === "remote_install_command" ? "已复制远程 Laya 服务依赖安装命令。" : "已复制当前 AstrBot Python 环境的安装命令。安装后重启 AstrBot，再刷新状态。"; s.laya.bad = false; }
    else { s.laya.notice = "无法访问剪贴板，请选中并复制下方命令。"; s.laya.bad = false; } render(); }
  function layaResult(result) { if (!result) return ""; if (result.status === "testing") return '<div class="model-notice">正在等待 Laya…</div>'; if (result.status === "skipped") return `<div class="model-notice">本次未调用 Laya：${esc(layaErrorText({code: result.reason, reason: result.reason}, "程序规则已处理"))}</div>`;
    if (result.status !== "ok") return `<div class="model-notice error">${esc(layaErrorText(result, "Laya 结果未知。"))}</div>`;
    const decision = result.decision; if (!decision) return "";
    const meta = [];
    if (typeof result.action_confidence === "number" && Number.isFinite(result.action_confidence))
      meta.push(`行动置信度 ${(result.action_confidence * 100).toFixed(1)}%`);
    if (result.confidence_gate?.status === "below_threshold")
      meta.push(`低于连续接话阈值 ${result.confidence_gate.threshold_percent}%，已改为旁听`);
    else if (result.confidence_gate?.status === "confidence_unavailable")
      meta.push("当前服务未返回行动概率，阈值未强制执行");
    return `<div class="model-laya-result"><b>决策结果${meta.length ? ` · ${esc(meta.join(" · "))}` : ""}</b><code>${esc(JSON.stringify(decision, null, 2))}</code></div>`; }
  function layaMaskScopeId(id) {
    const text = String(id || "").trim();
    if (text.length <= 6) return text;
    return text.slice(0, 3) + "…" + text.slice(-3);
  }
  function layaScopeLabel(event) {
    const scopeKind = event.scope_info?.kind || (event.source === "probe" ? "test" : "");
    const nativeId = String(event.scope_info?.native_scope_id || "").trim();
    const shortId = nativeId ? layaMaskScopeId(nativeId) : "";
    if (scopeKind === "group") return shortId ? `群聊 ${shortId}` : "群聊";
    if (scopeKind === "private") return shortId ? `私聊 ${shortId}` : "私聊";
    if (scopeKind === "test") return "连接测试";
    return scopeKind || "";
  }
  function layaHistoryMarkup(l) { const events = Array.isArray(l.logs) ? l.logs : [];
    if (l.logsError) return '<p class="model-laya-history-empty">近期记录暂不可用；Laya 配置仍可查看和保存。</p>';
    if (l.logsUnavailable) return '<p class="model-laya-history-empty">当前群聊的近期决策记录暂不能按会话汇总；全局 Laya 配置仍可在此管理。</p>';
    if (!events.length) return '<p class="model-laya-history-empty">暂无 Laya 调用记录。</p>';
    const labels = {ok: "成功", skipped: "跳过", failed: "失败"},
      sources = {
        conversation: "实际对话",
        dashboard_preview: "页面预览",
        probe: "连接测试",
        dry_run: "试测沙盒",
        role_intervention: "角色维护路由",
        private_debounce: "私聊补话判断",
        private_reply_decision: "私聊接话判断",
        harassment_guard: "防骚扰语义分诊",
        harassment_triage: "防骚扰边界语义分诊",
        image_review_gate: "图片多模态预审",
        proactive_judge_prescreen: "主动开场预筛",
        proactive_cadence: "主动联系节奏",
        qq_pre_reply_reaction: "QQ 预回应选表情",
        private_closing: "私聊自然收尾",
        followup_guard: "追发语义判断",
        group_repeat: "群复读玩梗判断",
        group_admission: "群聊准入复核",
        group_wakeup_review: "群聊提问与兴趣复核",
        expression_style_preseal: "表达风格预判",
        passive_cadence: "日常防单调节奏",
        multimodal_gate: "多模态触发门控",
        state_background_gate: "后台状态维护预筛",
        qzone_gate: "QQ 空间动态分流",
        poke: "戳一戳智能决策",
        poke_decision: "戳一戳智能决策",
        poke_action: "戳一戳动作选择",
        poke_context_gate: "戳一戳语境门控",
        turn_intent_bundle: "单次意图汇总加速",
        dsh_completion: "DSH 任务完成判断",
        recall_gate: "记忆召回门控",
        "memory_companion.recall_gate": "记忆召回门控（外部记忆插件）",
        external_plugin: "跨插件语义总线",
        laya_gate: "通用 Laya 门控",
      };
    const diagnostic = (label, value, empty) => `<div><small>${label}</small><code>${value == null ? empty : esc(JSON.stringify(value, null, 2))}</code></div>`;
    return `<ol class="model-laya-history">${events.map((event, idx) => {
      const reasonLabel = event.reason_code ? (errors[event.reason_code] || event.reason_code) : "分类结果";
      const detail = event.decision
        ? JSON.stringify(event.decision, null, 2)
        : (event.reason && !CODE.test(event.reason)
            ? event.reason
            : layaErrorText({code: event.reason_code || event.reason, reason: event.reason || event.reason_code}, event.reason || event.reason_code || "无附加信息"));
      const enabled = event.enabled_fields && typeof event.enabled_fields === "object"
        ? LAYA_DECISION_FIELDS.filter(([key]) => event.enabled_fields[key] === true).map(([, label]) => label) : null;
      const time = event.observed_at ? new Date(event.observed_at).toLocaleString() : "时间未知";
      const enabledMarkup = enabled ? `<small>当时启用：${enabled.length ? enabled.map(esc).join(" · ") : "无决策分类"}</small>` : "";
      const hasDiagnostics = event.request || event.response || event.processing;
      const diagnostics = hasDiagnostics
        ? `<div class="model-laya-diagnostics">${diagnostic("模型输入 · state 与分类问题", event.request, "未记录请求")}${diagnostic("模型原始响应", event.response, "未收到模型响应")}${diagnostic("处理结果 · 合同解析、范围修正与实际应用", event.processing, "未记录处理过程")}</div>`
        : '<small>该记录生成于详细诊断字段启用前。</small>';
      const sourceLabel = sources[event.source] || window.CompanionLayaControlCenter?.sourceLabel?.(event.source) || event.source || "未知来源";
      const scopeLabel = layaScopeLabel(event);
      const metaParts = [scopeLabel, scopeLabel === sourceLabel ? "" : sourceLabel, event.mode].filter(Boolean);
      const action = event.decision && typeof event.decision === "object" && event.decision.action ? String(event.decision.action) : "";
      const turnState = !action && event.decision && typeof event.decision === "object" && event.decision.turn_state ? String(event.decision.turn_state) : "";
      const conf = event.processing?.action_confidence;
      const confText = typeof conf === "number" && Number.isFinite(conf) ? ` (${(conf * 100).toFixed(1)}%)` : "";
      const actionTag = action
        ? ` <span class="model-tag ${action === "silent" ? "n" : action === "wait" ? "a" : "g"}">action=${esc(action)}${esc(confText)}</span>`
        : turnState
          ? ` <span class="model-tag ${turnState === "unfinished" ? "a" : turnState === "complete" ? "g" : "n"}">turn_state=${esc(turnState)}</span>`
          : "";
      const logDetailId = `models.laya-log:${event.id || event.event_id || event.observed_at || idx}`;
      return `<li data-state="${esc(event.status)}"><details data-collapsible-id="${esc(logDetailId)}"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr(logDetailId, false) : ""}><summary><span><strong>${esc(labels[event.status] || event.status)}${actionTag}</strong><small>${esc(time)} · ${esc(metaParts.join(" · "))}</small></span><b>${event.elapsed_ms == null ? "—" : esc(event.elapsed_ms) + " ms"}</b></summary><div><small>${esc(reasonLabel)}</small>${enabledMarkup}<code>${esc(detail)}</code>${diagnostics}</div></details></li>`;
    }).join("")}</ol>`; }
  function layaContextMarkup() { const product = window.CompanionProduct, currentTarget = product?.target?.();
    if (!currentTarget) return "";
    const selection = product.selection?.(), choices = (product.targets?.() || []).filter(item =>
      item.roles?.some(role => role.role_id === selection?.role_id));
    const label = product.targetLabel?.(currentTarget) || "当前会话";
    return `<div class="model-laya-context"><span>当前会话</span>${choices.length > 1
      ? `<select data-laya-target aria-label="切换查看会话">${choices.map(item => `<option value="${esc(item.target_id)}" ${item.target_id === currentTarget.target_id ? "selected" : ""}>${esc(product.targetLabel(item))}</option>`).join("")}</select>`
      : `<strong>${esc(label)}</strong>`}</div>`; }
  function layaRecentPerf(l) {
    const events = Array.isArray(l.logs) ? l.logs : [];
    const executed = events.filter(ev => ev && (ev.status === "ok" || ev.status === "failed"));
    if (!executed.length) {
      return {
        value: l.logsError ? "暂不可用" : "待调用",
        label: l.logsUnavailable ? "近期表现 · 群聊未汇总" : "近期表现",
        tone: "",
      };
    }
    const okCount = executed.filter(ev => ev.status === "ok").length;
    const rate = Math.round((okCount * 100) / executed.length);
    const msList = executed.map(ev => ev.elapsed_ms).filter(v => typeof v === "number" && Number.isFinite(v) && v >= 0);
    const avgMs = msList.length ? Math.round(msList.reduce((sum, n) => sum + n, 0) / msList.length) : null;
    return {
      value: avgMs != null ? `${rate}% · ${avgMs} ms` : `${rate}%`,
      label: `近期成功率（${okCount}/${executed.length}）`,
      tone: rate >= 90 ? "g" : rate >= 60 ? "a" : "r",
    };
  }
  function layaAstrbotProviderOptions(l, selectedId = "") {
    const astrbotDecision = l.data?.astrbot_decision || null;
    const astrbotProviders = Array.isArray(astrbotDecision?.providers) ? astrbotDecision.providers : [];
    const astrbotDefaultId = astrbotDecision?.default_provider_id || "";
    const chosen = String(selectedId || "").trim();
    const astrbotMissing = Boolean(chosen && astrbotProviders.length && !astrbotProviders.some(p => p.id === chosen));
    return [
      ["", astrbotDefaultId ? `跟随 AstrBot 默认提供商（当前：${astrbotDefaultId}）` : "跟随 AstrBot 默认提供商"],
      ...astrbotProviders.map(p => [p.id, `${p.id}${p.model ? " · " + p.model : ""}${p.is_default ? "（默认）" : ""}`]),
      ...(astrbotMissing ? [[chosen, `${chosen} · 当前未加载`]] : []),
    ];
  }
  function layaSecretField(l, key, label, emptyHint, emptyPlaceholder = "按服务端要求填写") {
    const clearKey = `clear_${key}`;
    const saved = Boolean(l.data?.[`${key}_set`]);
    const hint = String(l.data?.[`${key}_hint`] || "");
    const draftVal = String(l.draft?.[key] ?? "");
    const clearFlag = Boolean(l.draft?.[clearKey]);
    const disabled = Boolean(l.loading || l.busy || l.onnxBusy);
    const inputDisabled = disabled || clearFlag;
    const pillId = `laya.${key}`;
    const revealed = secretRevealedSet(state).has(pillId) && Boolean(draftVal) && !inputDisabled;
    const pill = secretPillMarkup({ saved, hint, draft: draftVal, clear: clearFlag }, pillId);
    const placeholder = secretPlaceholderText({ saved, hint, emptyText: emptyPlaceholder });
    const helpText = saved
      ? "输入新密钥会替换当前密钥，留空保留原密钥。"
      : emptyHint;
    return `<div class="model-fd model-laya-fd model-secret-fd"><span class="model-laya-label"><label for="laya-secret-${esc(key)}">${esc(label)}</label>${pill}</span><div class="model-laya-control"><div class="model-secret-input-wrap"><input id="laya-secret-${esc(key)}" type="${revealed ? "text" : "password"}" data-laya-field="${esc(key)}" value="${esc(draftVal)}" placeholder="${esc(placeholder)}" autocomplete="new-password"${inputDisabled ? " disabled" : ""}>${secretEyeMarkup(pillId, { hasDraft: Boolean(draftVal), revealed, disabled: inputDisabled })}</div></div>${helpText ? `<small class="model-laya-help">${esc(helpText)}</small>` : ""}${saved ? `<label class="model-secret-clear-row"><input type="checkbox" data-laya-field="${esc(clearKey)}"${clearFlag ? " checked" : ""}${disabled ? " disabled" : ""}><span>保存后清除已保存密钥</span></label>` : ""}</div>`;
  }
  function layaFallbackConnFieldsMarkup(l) {
    const fallbackMode = String(l.draft?.fallback_mode || "");
    if (fallbackMode === "astrbot") {
      return layaSelect(
        l,
        "fallback_astrbot_provider_id",
        "备用 AstrBot 判断提供商",
        "主通道触发熔断或超时时自动切换到此判断提供商",
        layaAstrbotProviderOptions(l, l.draft?.fallback_astrbot_provider_id || ""),
      );
    }
    if (fallbackMode) {
      return `${layaField(l, "fallback_endpoint", "备用服务地址", "主通道故障时自动接管；同样支持末尾 / 原路径直连")}${layaSecretField(l, "fallback_api_key", "备用 API Key", "按备用服务端要求填写；留空表示不鉴权", "按备用服务端要求填写")}${layaField(l, "fallback_remote_model", "备用判断模型名", "留空沿用该协议默认模型名")}`;
    }
    return "";
  }
  function layaProxyBadgeMarkup(l) {
    return layaProxyValue(l) ? '<span class="model-pill ok">经代理</span>' : '<span class="model-pill">直连</span>';
  }
  function layaBusinessHandoffCardMarkup(l, tierProfile) {
    const d = l.data || {};
    const fieldsObj = d.decision_fields && typeof d.decision_fields === "object" ? d.decision_fields : {};
    const activeDims = LAYA_DECISION_FIELDS.filter(([k]) => fieldsObj[k] !== false);
    const bundleOn = d.turn_intent_bundle_enabled === true;
    const followupPct = Number.isFinite(Number(d.followup_confidence_threshold)) ? Math.round(Number(d.followup_confidence_threshold)) : 0;
    const privCtx = Number(d.decision_private_context_messages) > 0 ? `${Math.round(Number(d.decision_private_context_messages))} 条` : `自动 ${tierProfile.privateMsgs} 条`;
    const grpCtx = Number(d.decision_group_context_messages) > 0 ? `${Math.round(Number(d.decision_group_context_messages))} 条` : `自动 ${tierProfile.groupMsgs} 条`;
    const dimChips = LAYA_DECISION_FIELDS.map(([key, label]) => {
      const on = fieldsObj[key] !== false;
      return `<span class="model-laya-handoff-dim${on ? " is-on" : ""}" data-laya-decision="${esc(key)}" data-readonly-summary="1">${esc(label)}<em>${on ? "开" : "关"}</em></span>`;
    }).join("");
    return `<section class="model-laya-section model-laya-handoff-card" data-laya-business-handoff aria-label="业务策略与 7 维分类摘要（已收归 Laya 控制中心）">
      <header class="model-laya-section-head">
        <div>
          <h4>业务开关、7 维分类与灵敏度阈值 <span class="model-tag n">已收归 Laya 控制中心</span></h4>
          <span>本页专责引擎连接、并发、备用与日志；全部场景开关、连续接话阈值、上下文条数与 7 维分类已统一由「决策 → Laya 控制中心」单源维护（下方为实时只读摘要）。</span>
        </div>
        <div class="model-laya-handoff-actions">
          <button type="button" class="button small" data-laya-dual-jump="hub" data-laya-dual-collapsible="advanced_thresholds" data-laya-dual-focus='[data-laya-adv-field="decision_fields.turn_state"]' data-laya-dual-reason="调整 7 维核心分类、上下文条数与灵敏度阈值" data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">配置 7 维分类与阈值 ›</button>
          <button type="button" class="button small primary" data-laya-dual-jump="hub" data-laya-dual-reason="在 Laya 控制中心开启或切换各业务模块开关" data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">前往 Laya 控制中心 ›</button>
        </div>
      </header>
      <div class="model-laya-handoff-pills">
        <span class="model-laya-handoff-pill">单次意图汇总：<b>${bundleOn ? "已开启" : "已关闭"}</b></span>
        <span class="model-laya-handoff-pill">群聊续接阈值：<b>${followupPct > 0 ? `${followupPct}%` : "关闭"}</b></span>
        <span class="model-laya-handoff-pill">决策上下文：<b>私聊 ${esc(privCtx)} · 群聊 ${esc(grpCtx)}</b></span>
        <span class="model-laya-handoff-pill">核心分类维度：<b>${activeDims.length} / ${LAYA_DECISION_FIELDS.length} 已开启</b></span>
      </div>
      <div class="model-laya-decision-summary" aria-label="核心 7 维分类只读状态">${dimChips}</div>
    </section>`;
  }
  function layaLocalOnnxAndProvidersSectionMarkup(l, disabled) {
    const onnxReady = l.data?.onnx_available === true;
    const onnxDirty = layaOnnxDirty(l);
    const onnxInputVal = l.onnxDirDraft != null ? l.onnxDirDraft : String(l.onnxDirSaved ?? "");
    const onnxBlock = `<div class="model-laya-onnx-box">
      <div class="model-laya-onnx-head">
        <label class="model-laya-onnx-label" for="laya-onnx-dir-input">本地 ONNX 语义防抖模型目录</label>
        <span class="model-tag ${onnxReady ? "g" : "n"}">${onnxReady ? "ONNX 模型已就绪" : "未探测到 ONNX 模型"}</span>
      </div>
      <div class="model-laya-onnx-row">
        <input id="laya-onnx-dir-input" type="text" class="model-laya-onnx-input" data-laya-onnx-dir data-search-key="private_debounce_semantic.model_dir" aria-describedby="laya-onnx-dir-help" value="${esc(onnxInputVal)}" maxlength="512" placeholder="留空自动探测默认目录；或填写含 model.onnx 与 tokenizer.json 的本地路径" ${disabled || l.onnxBusy || !l.onnxAvailable || !l.onnxEditToken ? "disabled" : ""}>
        <button type="button" class="button small primary" data-laya-onnx-save ${disabled || l.onnxBusy || !l.onnxAvailable || !l.onnxEditToken || !onnxDirty ? "disabled" : ""}>${l.onnxBusy ? "保存中…" : "保存目录"}</button>
      </div>
      <small id="laya-onnx-dir-help" class="model-laya-help" data-laya-onnx-help>${esc(layaOnnxHelpText(l))}</small>
      ${l.onnxNotice ? `<div class="model-notice${l.onnxBad ? " error" : ""}">${esc(l.onnxNotice)}</div>` : ""}
    </div>`;

    const relatedProviders = [
      {
        title: "主动开口人设自评模型（全量 LLM）",
        key: "proactive.judge",
        desc: "在 Laya 毫秒级前置预筛之后，由完整语言模型按角色人设深度审核是否适合主动发消息（与 Laya 预筛分属两道关卡）。",
        action: '<button type="button" class="button small" data-laya-focus-task="proactive.judge">前往功能模型配置 ›</button>',
      },
      {
        title: "群复读打断专用模型",
        key: "group_repeat_interrupt_provider_id",
        desc: "群聊复读触发人设即兴打断时使用的专用 Provider 与思考强度。",
        action: '<button type="button" class="button small" data-laya-focus-card="group_repeat">前往功能模型配置 ›</button>',
      },
      {
        title: "视觉理解与成图质检模型",
        key: "conversation.image_review · conversation.image_narration · screen.interpretation",
        desc: "除 Laya 多模态极速预审外，复杂图像深度理解与成图质检仍由功能模型队列承担。",
        action: '<button type="button" class="button small" data-laya-focus-task="conversation.image_review">前往视觉任务 ›</button>',
      },
      {
        title: "状态维护与对话摘要模型",
        key: "role.state.maintain · memory.reflect",
        desc: "通过 Laya 后台预筛后的状态推演、日程规划与长对话整理均按功能模型路由执行。",
        action: '<button type="button" class="button small" data-laya-focus-task="role.state.maintain">前往后台任务 ›</button>',
      },
      {
        title: "语义向量与热词分析模型",
        key: "semantic.embedding · semantic.analysis",
        desc: "词条检索、黑话挖掘与向量匹配所用 Embedding / 分析模型提供方。",
        action: '<button type="button" class="button small" data-go="manage" data-manage="learning" data-manage-subtab="semantic">前往语义页 ›</button>',
      },
      {
        title: "联网搜索与网页抓取服务",
        key: "search.deepseek_provider_id",
        desc: "Laya 判断需要联网查证后，实际执行的 DeepSeek Search / AstrBot 网页搜索凭据与优先级。",
        action: '<button type="button" class="button small" data-model-tab="search">切换至联网搜索 ›</button>',
      },
    ];

    const mc = l.data?.memory_companion_laya;
    const eco = l.data?.ecosystem_laya && typeof l.data.ecosystem_laya === "object" ? l.data.ecosystem_laya : {};
    const ecoRows = [];
    if (mc?.detected === true) {
      const hasTemporalProv = Object.hasOwn(mc, "temporal_llm_provider_id");
      const mcDetails = [
        ...(hasTemporalProv ? [`时间跨度回溯兜底模型：${String(mc.temporal_llm_provider_id || "").trim() || "跟随记忆插件默认"}`] : []),
        `回忆门控：${mc.recall_gate_mode || "默认"}`,
        `写入门控：${mc.write_gate_engine || "默认"}`,
        ...(mc.temporal_llm_fallback_enabled != null ? [`时间回溯兜底：${mc.temporal_llm_fallback_enabled ? "已开启" : "已关闭"}`] : []),
      ];
      ecoRows.push({
        plugin: "记忆伴侣（我会牢牢记住你）",
        detail: mcDetails.join(" · "),
        code: hasTemporalProv
          ? "recall_gate.mode / memory_capture.write_gate_engine / retrieval.temporal_llm_provider_id"
          : "recall_gate.mode / memory_capture.write_gate_engine / retrieval.temporal_llm_fallback_enabled",
      });
    }
    if (eco.video_watch?.detected === true) {
      ecoRows.push({
        plugin: "我会陪你刷视频",
        detail: `判断模型提供商：${eco.video_watch.provider_id || "未指定（规则/主模型）"}`,
        code: "decision.provider_id",
      });
    }
    if (eco.game_companion?.detected === true) {
      ecoRows.push({
        plugin: "星光游戏伴侣",
        detail: `独立决策模型：${[eco.game_companion.adapter, eco.game_companion.provider_id || eco.game_companion.model].filter(Boolean).join(" · ") || "默认配置"}`,
        code: "decision.adapter / provider_id",
      });
    }
    if (eco.map_companion?.detected === true) {
      ecoRows.push({
        plugin: "陪伴地图",
        detail: `场景出图去重门控：${eco.map_companion.scene_auto_decision_gate || "auto_jev"}`,
        code: "autonomy.scene_auto_decision_gate",
      });
    }
    if (eco.live_companion?.detected === true || eco.live?.detected === true) {
      const liveData = eco.live_companion || eco.live;
      ecoRows.push({
        plugin: "星光直播伴侣",
        detail: `弹幕决策提供商：${liveData.provider_id || liveData.model || "默认配置"}`,
        code: "decision.provider_id",
      });
    }
    const ecoBlock = ecoRows.length
      ? `<div class="model-laya-eco-topology" data-laya-eco-topology aria-label="生态判断模型拓扑（只读）">
          <div class="model-laya-onnx-head"><strong>已安装生态插件判断模型拓扑（只读）</strong><span class="model-tag g">检测到 ${ecoRows.length} 项</span></div>
          <div class="model-laya-eco-list">${ecoRows.map(row => `<div class="model-laya-eco-row"><strong>${esc(row.plugin)}</strong><span>${esc(row.detail)}</span><code>${esc(row.code)}</code></div>`).join("")}</div>
        </div>`
      : "";

    return `<details class="model-laya-advanced-fold" data-collapsible-id="laya-local-onnx-models"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr("laya-local-onnx-models", false) : ""}>
      <summary class="model-laya-advanced-summary"><span>本地 ONNX 模型目录与全站关联判断模型导航</span><span class="model-laya-fold-chev" aria-hidden="true">▾</span></summary>
      <div class="model-laya-advanced-grid model-laya-engine-extras">
        ${onnxBlock}
        <div class="model-laya-related-wrap" data-laya-related-providers aria-label="全站关联判断与门控模型导航矩阵">
          <div class="model-laya-onnx-head"><strong>站内关联判断与门控模型导航</strong><span class="model-tag n">${relatedProviders.length} 项入口</span></div>
          <div class="model-laya-provider-grid">${relatedProviders.map(item => `<article class="model-laya-provider-card">
            <div class="model-laya-provider-copy">
              <strong>${esc(item.title)}</strong>
              <code>${esc(item.key)}</code>
              <small>${esc(item.desc)}</small>
            </div>
            <div class="model-laya-provider-act">${item.action}</div>
          </article>`).join("")}</div>
        </div>
        ${ecoBlock}
      </div>
    </details>`;
  }
  function layaPane(s) { const l = s.laya, context = layaContextMarkup(); if (!l.data) return `<div class="model-subpane model-laya-pane">${layaReturnBreadcrumbMarkup()}${context}<div class="model-card"><p class="model-empty">${esc(l.notice || "正在读取 Laya 配置…")}</p></div></div>`;
    const dirty = layaDirty(l), installed = l.data.package_installed, mode = l.draft?.mode || l.data.mode;
    const fmt = l.draft?.request_format || l.data.request_format;
    const disabled = l.loading || l.busy || l.onnxBusy;
    const astrbotDecision = l.data.astrbot_decision || null;
    const astrbotSupported = astrbotDecision?.supported === true || mode === "astrbot";
    const astrbotProviders = Array.isArray(astrbotDecision?.providers) ? astrbotDecision.providers : [];
    const astrbotDefaultId = astrbotDecision?.default_provider_id || "";
    const selectedAstrbotId = l.draft?.astrbot_provider_id || "";
    const astrbotMissing = Boolean(selectedAstrbotId && astrbotProviders.length && !astrbotProviders.some(p => p.id === selectedAstrbotId));
    const gpuUnavailable = mode === "local" && l.data.local_runtime_state === "gpu_unavailable";
    const modeKpi = gpuUnavailable ? "CUDA 不可用"
      : mode === "astrbot" ? "AstrBot 判断提供商"
      : mode === "local" ? (installed ? `本地 Python${l.data.package_version ? " " + l.data.package_version : ""}` : "本地 Python · 待安装")
      : mode === "remote" ? (fmt === "cloudflare" ? "远程 HTTP · Workers AI" : "远程 HTTP · SystemOne")
      : mode === "jev" ? "OpenAI 兼容网关"
      : mode === "gemini_decision" ? "Google Gemini Decision"
      : "Cloudflare Workers AI";
    /* 三段式：用途 / 留空=直连 / 示例，旁边再给一个一眼可见的状态徽章。 */
    const proxyHint = "可选，仅 Laya 判断请求使用；留空表示直连；示例 http://127.0.0.1:7890";
    const proxyBadge = `<span data-laya-proxy-badge style="display:contents">${layaProxyBadgeMarkup(l)}</span>`;
    const activeAstrbotObj = astrbotProviders.find(p => p.id === (selectedAstrbotId || astrbotDefaultId));
    const activeModelKpi = mode === "astrbot"
      ? (activeAstrbotObj ? (activeAstrbotObj.model || activeAstrbotObj.id) : (selectedAstrbotId || astrbotDefaultId || "跟随 AstrBot 默认"))
      : mode === "local"
        ? (l.data.local_model_path ? "自定义检查点" : (l.data.default_model || "multilingual"))
        : (String(l.draft?.remote_model || l.data.remote_model || l.data.default_model || (mode === "jev" ? "jev-latest" : mode === "workers_ai" ? "@cf/cloudflare/clef" : mode === "gemini_decision" ? "gemini-decision-1" : "multilingual")).trim());
    const activeModelLabel = mode === "astrbot"
      ? (selectedAstrbotId ? "已选 AstrBot 提供商" : "跟随 AstrBot 默认提供商")
      : mode === "local"
        ? (l.data.model_cache_ready ? "当前生效模型 · 已缓存" : "当前生效模型 · 首次调用下载")
        : "当前生效模型";
    const perfKpi = layaRecentPerf(l);
    const torchText = [l.data.torch_version, l.data.cuda_version ? `CUDA ${l.data.cuda_version}` : "无 CUDA"]
      .filter(Boolean).join(" · ");
    const enabledNow = Boolean(l.draft?.enabled);
    const modeOptions = [
      ...(astrbotSupported ? [["astrbot", "AstrBot 判断提供商（推荐）"]] : []),
      ["local", "本地 Python 包"],
      ["remote", "远程 HTTP 服务"],
      ["jev", "OpenAI 兼容网关"],
      ["workers_ai", "Cloudflare Workers AI"],
      ["gemini_decision", "Gemini Decision (Google)"],
    ];
    const astrbotProviderOptions = layaAstrbotProviderOptions(l, selectedAstrbotId);
    const astrbotField = mode === "astrbot"
      ? layaSelect(l, "astrbot_provider_id", "AstrBot 判断提供商", "复用 AstrBot 已管理的模型提供方与鉴权，无需重复填写地址和 API Key", astrbotProviderOptions)
      : "";
    const endpointField = mode === "remote"
      ? layaField(l, "endpoint", "SystemOne 服务地址", fmt === "cloudflare" ? "填到 /ai/run；请求会包 input，返回的 result 会自动拆开" : "填写基础地址（根地址或 /v1）自动补全 /v1/systemone；填写星桥等自定义完整路径（如 /v1/decisions/，以 / 结尾或以 /decisions 结尾）则按原路径直连")
      : mode === "jev"
        ? layaField(l, "endpoint", "网关地址", "仅用于只提供 /v1/chat/completions 的第三方中转；基础地址自动补全 /v1/chat/completions，以 / 结尾的自定义路径按原路径直连")
        : mode === "workers_ai"
          ? layaField(l, "endpoint", "Workers AI 地址", "填 accounts/<ACCOUNT_ID>/ai/run，或只填 accounts/<ACCOUNT_ID>；模型写在请求体里")
          : mode === "gemini_decision"
            ? layaField(l, "endpoint", "Gemini Decision 服务地址", "留空默认使用 https://generativelanguage.googleapis.com/v1beta/decisions；中转/OpenRouter 可填根地址或完整 /v1beta/decisions（以 / 结尾按原路径直连）")
            : "";
    const mmCaps = l.data.multimodal_capabilities && typeof l.data.multimodal_capabilities === "object"
      ? l.data.multimodal_capabilities : null;
    const mmSupported = mmCaps ? mmCaps.supported === true : l.data.supports_multimodal === true;
    const mmNegCached = Boolean(mmCaps?.negative_cached);
    const mmNegRemainSec = Number.isFinite(Number(mmCaps?.negative_cache_remaining_seconds))
      ? Math.max(0, Math.ceil(Number(mmCaps.negative_cache_remaining_seconds))) : 0;
    const mmNegText = mmNegRemainSec >= 60 ? `${Math.ceil(mmNegRemainSec / 60)} 分钟` : `${mmNegRemainSec} 秒`;
    const mmMaxImages = Number.isFinite(Number(mmCaps?.max_images)) && Number(mmCaps.max_images) > 0
      ? Number(mmCaps.max_images) : null;
    const mmStatusBadge = mmNegCached
      ? `<span class="model-tag a">图文负向冷却中 · 剩余 ${esc(mmNegText)}</span>`
      : mmSupported
        ? `<span class="model-tag g">支持原生图文判断${mmMaxImages ? ` · 最多 ${mmMaxImages} 张` : ""}</span>`
        : '<span class="model-tag n">当前仅文本判断</span>';
    const breakerObj = l.data.breaker && typeof l.data.breaker === "object" ? l.data.breaker : null;
    const breakerState = String(breakerObj?.state || "closed");
    const breakerCooldownSec = Number.isFinite(Number(breakerObj?.cooldown_remaining_seconds))
      ? Math.max(0, Math.ceil(Number(breakerObj.cooldown_remaining_seconds))) : 0;
    const breakerFails = Number.isFinite(Number(breakerObj?.consecutive_failures ?? breakerObj?.failure_count))
      ? Number(breakerObj.consecutive_failures ?? breakerObj.failure_count) : 0;
    const breakerBadge = breakerState === "open"
      ? `<span class="model-tag r">熔断冷却中${breakerCooldownSec ? ` · ${breakerCooldownSec}s` : ""}</span>`
      : breakerState === "half_open"
        ? '<span class="model-tag a">半开恢复探测中</span>'
        : `<span class="model-tag g">正常闭合${breakerFails > 0 ? ` · 已记录 ${breakerFails} 次失败` : ""}</span>`;
    const fallbackModeOptions = [
      ["", "未启用备用（回退本地规则）"],
      ...(astrbotSupported ? [["astrbot", "备用 AstrBot 提供商"]] : []),
      ["remote", "备用远程 SystemOne"],
      ["jev", "备用 OpenAI 兼容网关"],
      ["gemini_decision", "备用 Gemini Decision"],
    ];
    const fallbackConnFields = layaFallbackConnFieldsMarkup(l);
    const modelField = mode === "astrbot"
      ? ""
      : mode === "local"
      ? layaField(l, "local_model_path", "本地检查点目录", "可选择微调模型；留空使用官方多语言模型。所有会话共用此选择。")
      : layaField(l, "remote_model", "判断模型名", mode === "jev" ? "留空使用 jev-latest；网关上的模型名可在此覆盖" : mode === "workers_ai" ? "留空使用 @cf/cloudflare/clef（吃每日免费神经元额度）；更快可用 @cf/cloudflare/clef-flash，第三方模型如 typesafe/jev-1.14.0 需单独付费" : mode === "gemini_decision" ? "留空使用 gemini-decision-1；支持原生文本与内联图片多模态判断" : "留空使用官方 multilingual；仅自建服务改名时才需要填写");
    const needsManualConn = mode !== "local" && mode !== "astrbot";
    const intentHeadCount = layaIntentHeadCount(l.data);
    const tierProfile = layaResolveTierProfile(l.draft, l.data);
    const tierTone = tierProfile.tier === "gemini_decision" ? "g" : tierProfile.tier === "official_jev" ? "a" : "n";
    const tierSummary = `${tierProfile.label} · 自动 ${tierProfile.maxQuestions} 题 / ${Math.round(tierProfile.maxBatchTokens / 1000)}K`;
    const isConnectionReadyNow = Boolean(l.data.enabled && l.data.endpoint_configured !== false && l.data.breaker?.state !== "open");
    return `<div class="model-subpane model-laya-pane">${layaReturnBreadcrumbMarkup()}${context}
      <div class="model-card model-laya-main-card">
        <div class="model-phead model-laya-head">
          <div class="model-grow">
            <span class="model-eb">可选能力 · 引擎机房</span>
            <h3 tabindex="-1" data-laya-engine-heading>Laya 判断（引擎机房）</h3>
            <p class="model-laya-lead">专责 Laya 决策模型连接、认证、并发隔离、备用容错、熔断恢复与调用日志；业务场景开关、7 维分类与灵敏度阈值请前往「决策 → Laya 控制中心」按需开启。</p>
            <details class="model-laya-guide" data-collapsible-id="models.laya-guide"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr("models.laya-guide", false) : ""}><summary>了解工作原理与生效范围</summary><p>配置全局生效，统一服务于群聊接话与观望节奏、私聊连续输入补话防抖、私聊回复/等待决策、防骚扰边界语义分诊、私聊自然收尾、单轮并行意图打包（覆盖全部 ${intentHeadCount} 个语义判断维度）、多模态触发门控与记忆伴侣跨插件门控。模型不输出时间、段数等数值；执行始终遵循宿主配置和权限。接入方式支持本地 Laya 包、远程 HTTP 服务、OpenAI 兼容网关、Cloudflare Workers AI、AstrBot 判断提供商与 Google Gemini Decision (gemini-decision-1)，共用同一份决策合同；Laya 与 TypeSafe 官方 Jev 都走 SystemOne。</p></details>
          </div>
          <div class="model-laya-head-actions">
            <label class="model-laya-master" data-enabled="${enabledNow ? "1" : "0"}" title="关闭时所有 Laya 判断调用将跳过">
              <span class="model-laya-master-copy"><strong>启用 Laya</strong><small>${enabledNow ? "已开启" : "已关闭"}</small></span>
              <span class="model-switch"><input type="checkbox" data-laya-field="enabled" ${enabledNow ? "checked" : ""} ${disabled ? "disabled" : ""}><i></i></span>
            </label>
            <button type="button" class="button small" data-laya-refresh ${disabled ? "disabled" : ""}>刷新</button>
          </div>
        </div>
        <div class="model-kpis model-laya-kpis">${kpi(
          !l.data.enabled ? "未启用"
            : l.data.breaker?.state === "open" ? "熔断冷却中"
            : l.data.endpoint_configured === false ? "未就绪 · 待配置"
            : mode === "local" && l.data.local_runtime_state === "warming" ? "正在预热"
            : "已启用",
          "运行状态",
          l.data.enabled && l.data.breaker?.state !== "open" && l.data.endpoint_configured !== false ? "g" : "a"
        )}${kpi(esc(modeKpi), "接入模式", gpuUnavailable ? "r" : "")}${kpi(esc(activeModelKpi), activeModelLabel)}${kpi(esc(perfKpi.value), perfKpi.label, perfKpi.tone)}</div>
        ${window.CompanionLayaControlCenter?.jumpBannerMarkup?.({
          text: "此处为引擎机房（连接、并发、备用、熔断与日志）；全站业务开关、7 维分类与灵敏度阈值已汇总至「决策 → Laya 控制中心」",
          cta: "前往控制中心 ›",
          fromModels: true,
          reason: "查看或开启全站 Laya 业务开关与一键预设",
        }) || '<aside class="laya-hub-jump-banner" role="note"><span class="laya-hub-jump-copy"><span>此处为引擎机房（连接、并发、备用、熔断与日志）；全站业务开关、7 维分类与灵敏度阈值已汇总至「决策 → Laya 控制中心」</span></span><button type="button" class="laya-hub-jump-btn" data-laya-hub-jump data-laya-dual-jump="hub" data-laya-dual-reason="查看或开启全站 Laya 业务开关与一键预设" data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">前往控制中心 ›</button></aside>'}
        ${gpuUnavailable ? `<div class="model-alert"><b>本地 Laya 当前不可用：</b>当前 AstrBot Python 使用的是 CPU 版 PyTorch${torchText ? `（${esc(torchText)}）` : ""}。Laya 本地模式需要 CUDA；请安装与驱动匹配的 CUDA 版 PyTorch 后重启 AstrBot，或在上方把接入方式切到「远程 HTTP 服务」或「OpenAI 兼容网关」。
          <div class="model-editor-actions"><button type="button" class="button small" data-laya-copy="torch_install_command">复制 CUDA PyTorch 安装命令</button></div>
          ${l.data.torch_install_command ? `<code class="model-laya-cmd">${esc(layaSanitizeCommand(l.data.torch_install_command))}</code><small>命令默认使用 cu128；请按显卡驱动把 cu128 换成 cu126 等兼容版本。安装会替换当前 CPU 版 torch，但不会改动已安装的 laya。</small>` : ""}</div>` : ""}
        <section class="model-laya-section" aria-label="服务连接">
          <header class="model-laya-section-head">
            <div><h4>服务连接</h4><span>选择接入协议并填写端点、鉴权与判断模型</span></div>
            ${mode === "remote" ? `<div class="model-laya-presets"><button type="button" class="button small" data-laya-preset="laya" ${disabled ? "disabled" : ""}>填入 Laya 官方</button><button type="button" class="button small" data-laya-preset="typesafe" ${disabled ? "disabled" : ""}>填入 TypeSafe Jev 官方</button></div>` : mode === "gemini_decision" ? `<div class="model-laya-presets"><button type="button" class="button small" data-laya-preset="gemini_decision" ${disabled ? "disabled" : ""}>填入 Google Gemini 官方</button></div>` : ""}
          </header>
          <div class="model-laya-fields">${layaSelect(l, "mode", "接入方式", astrbotSupported ? "推荐直接复用 AstrBot 判断提供商；也可选择本地 Python 包、远程 HTTP 服务（SystemOne / 星桥 /v1/decisions/）、OpenAI 兼容网关、Workers AI 或 Google Gemini Decision" : "远程 HTTP 服务走 SystemOne（支持末尾 / 原路径直连，如星桥 /v1/decisions/）与 Google Gemini Decision；OpenAI 兼容网关仅用于只提供 /v1/chat/completions 的第三方中转，TypeSafe 官方 Jev 请选「远程 HTTP 服务」", modeOptions)}${astrbotField}${mode === "remote" ? layaSelect(l, "request_format", "接口格式", "官方 SystemOne 平铺，或 Cloudflare Workers AI 的 input 包装", [["native", "Laya 官方 SystemOne"], ["cloudflare", "Cloudflare Workers AI"]]) : ""}${endpointField}${needsManualConn ? layaSecretField(l, "api_key", "API Key", mode === "gemini_decision" ? "Google 官方自动走 x-goog-api-key，中转站自动走 Bearer" : "按服务端要求填写；留空表示不鉴权", "按服务端要求填写") : ""}${modelField}</div>
          ${mode === "astrbot" && !astrbotProviders.length ? '<div class="model-alert">当前未检测到可用的 AstrBot 判断提供商。请先在 AstrBot 管理面板添加并启用模型提供商，然后点击上方「刷新」；或改用其他接入方式。</div>' : ""}
          <div data-laya-protocol-alert-slot style="display:contents">${layaProtocolAlert(l, mode)}</div>
          ${mode === "remote" && fmt === "cloudflare" ? '<p class="model-note">Cloudflare Workers AI：服务地址填到 <code>/ai/run</code>；请求体会自动包成 <code>{"model": "...", "input": {"state": "...", "questions": {...}}}</code>，HTTP 200 的 <code>result</code> 会自动拆开。模型名按 Workers AI 的模型标识填写。</p>' : ""}
        </section>
        <section class="model-laya-section model-laya-resilience-bar" aria-label="多模态图文与熔断韧性状态">
          <div class="model-laya-resilience-item">
            <div class="model-laya-resilience-copy">
              <div class="model-laya-resilience-head"><strong>多模态图文能力</strong>${mmStatusBadge}</div>
              <small>${mmNegCached ? "此前图文探测失败已进入 30 分钟冷却，更换端点或模型后可立即清除缓存重测。" : mmSupported ? "可在群聊成图预审与图文语境判断中直传内联图片（零输出 Token）。" : "切换 Google Gemini Decision 或支持原生图文的判断端点即可启用毫秒图文预审。"}</small>
            </div>
            <button type="button" class="button small" data-laya-mm-reset ${disabled ? "disabled" : ""}>${mmNegCached ? "清除 30m 冷却并重测" : "重测多模态缓存"}</button>
          </div>
          <div class="model-laya-resilience-item">
            <div class="model-laya-resilience-copy">
              <div class="model-laya-resilience-head"><strong>熔断器保护</strong>${breakerBadge}</div>
              <small>${breakerObj?.last_error_code ? `最近异常：${esc(breakerObj.last_error_code)}` : "连续失败达阈值时自动短暂熔断并零延迟回退本地规则，绝不阻塞聊天。"}</small>
            </div>
            <button type="button" class="button small" data-laya-breaker-reset ${disabled ? "disabled" : ""}>重置熔断</button>
          </div>
        </section>
        <section class="model-laya-section" aria-label="运行与引擎容量调优">
          <header class="model-laya-section-head">
            <div><h4>运行与引擎容量调优</h4><span>设置请求超时、可选代理、多模态直传、并发隔离与单批容量上限（零输出 Token 分类批处理，不涉及生成温度）</span></div>
            <span class="model-tag ${tierTone}" data-laya-tier-badge="${esc(tierProfile.tier)}">${esc(tierSummary)}</span>
          </header>
          <div class="model-laya-fields">${layaField(l, "timeout_seconds", "调用超时（秒）", "用于本地推理或远程连接（1–300 秒，支持 0.5 秒步进；远程模式保底 5.0 秒，Gemini Decision 保底 6.5 秒，均不超过此处上限），不参与语义判断", "number", "", "", {min: 1, max: 300, step: 0.5, inputmode: "decimal"})}${needsManualConn ? layaField(l, "proxy", "代理地址", proxyHint, "text", proxyBadge) : ""}${layaField(l, "multimodal_image_enabled", "允许原生图片多模态判断", "端点支持图文判断时启用原生内联图片预审；关闭则强制仅发文本特征", "bool")}${layaField(l, "lane_isolation_enabled", "前后台车道硬隔离", "默认开启（推荐）。将前台实时聊天与后台批量任务隔离开来，后台重活绝不阻塞前台秒回", "bool")}${layaField(l, "foreground_max_concurrency", "前台并行决策槽位上限", "前台实时聊天车道允许同时发起的决策并发数（1–32，默认 8）", "number", "", "", {min: 1, max: 32, step: 1, inputmode: "numeric"})}${layaField(l, "max_questions_per_request", "单次判断问题数上限", "0 = 按三档模型自动适配（Gemini Decision 128 题 / 官方原研 Jev 64 题 / 本地与 4B 16 题）；超限时自动并行拆批不丢问题，可手动自定义 0–256", "number", "", "", {min: 0, max: 256, step: 1, inputmode: "numeric"})}${layaField(l, "max_batch_tokens", "单次判断批量总 Token 预算", "0 = 按三档模型自动适配（Gemini Decision 64K / 官方原研 Jev 32K 共享前缀 / 本地与 4B 24K 防 422）；可按端点实际容量自定义 0–1000000", "number", "", "", {min: 0, max: 1000000, step: 1, inputmode: "numeric"})}</div>
          <details class="model-laya-advanced-fold" data-collapsible-id="laya-advanced-resilience"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr("laya-advanced-resilience", false) : ""}>
            <summary class="model-laya-advanced-summary"><span>进阶传输、熔断阈值、并发与备用 Laya 容错通道</span><span class="model-laya-fold-chev" aria-hidden="true">▾</span></summary>
            <div class="model-laya-fields model-laya-advanced-grid">
              ${layaSelect(l, "fallback_mode", "备用 Laya 容错通道", "主通道熔断或超时时自动无缝切至备用通道，保障群聊与记忆门控不掉线", fallbackModeOptions, !l.draft?.fallback_mode ? "model-laya-fd-wide" : "")}
              <div class="model-laya-fallback-slot" data-laya-fallback-slot style="display:contents">${fallbackConnFields}</div>
              ${layaField(l, "breaker_failure_threshold", "熔断触发连续失败次数", "连续失败达到此次数后进入熔断冷却（2–10 次，默认 3）", "number", "", "", {min: 2, max: 10, step: 1, inputmode: "numeric"})}
              ${layaField(l, "breaker_cooldown_seconds", "熔断初始冷却秒数", "触发熔断后的首轮退避冷却时长（5–120 秒，默认 15）", "number", "", "", {min: 5, max: 120, step: 1, inputmode: "numeric"})}
              ${layaField(l, "max_retries", "瞬时故障重试次数", "仅对网络抖动/5xx/429 在总超时内重试（0–2 次，默认 0）", "number", "", "", {min: 0, max: 2, step: 1, inputmode: "numeric"})}
              ${layaField(l, "background_max_concurrency", "后台车道最大并发", "记忆摘要/状态预筛等后台判定最大并发槽位（1–8，默认 2）", "number", "", "", {min: 1, max: 8, step: 1, inputmode: "numeric"})}
              <label class="model-fd model-laya-fd model-laya-fd-wide">
                <span class="model-laya-label"><span>自定义 HTTP 请求头（JSON，可选）</span></span>
                <div class="model-laya-control"><textarea class="model-laya-textarea" rows="2" data-laya-field="custom_headers_text" placeholder='例如 {"X-Relay-Group": "companion"}' ${disabled ? "disabled" : ""}>${esc(l.draft?.custom_headers_text || "")}</textarea></div>
                <small class="model-laya-help">适用于需要附加自定义鉴权头或路由标识的中转站（仅 remote / jev / gemini_decision 模式生效）；留空表示不附加。</small>
              </label>
            </div>
          </details>
          ${layaLocalOnnxAndProvidersSectionMarkup(l, disabled)}
        </section>
        ${layaBusinessHandoffCardMarkup(l, tierProfile)}
        <div class="model-editor-actions"><button type="button" class="button primary" data-laya-save ${!dirty || disabled || l.stale ? "disabled" : ""}>保存 Laya 配置</button><button type="button" class="button" data-laya-test ${disabled || gpuUnavailable ? "disabled" : ""}>${mode === "local" && installed && !l.data.model_cache_ready ? "下载并验证模型" : "测试 Laya 调用"}</button></div>
        ${l.stale ? '<div class="model-alert">配置已在别处变化，请刷新后核对。</div>' : ""}${(() => {
          const testErr = l.test && l.test.status !== "ok" ? layaErrorText(l.test, "Laya 结果未知。") : "";
          const showNotice = Boolean(l.notice) && !(l.bad && testErr && String(l.notice).trim() === String(testErr).trim());
          const readyCta = !l.bad && l.justReady && isConnectionReadyNow
            ? ' <button type="button" class="model-laya-notice-cta" data-laya-dual-jump="hub" data-laya-dual-reason="连接已验证就绪，开启业务模块开关" data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">连接已就绪 · 去控制中心开启模块 ›</button>'
            : "";
          return `${showNotice ? `<div class="model-notice${l.bad ? " error" : ""}"><span>${esc(l.notice)}</span>${readyCta}</div>` : ""}${l.test ? layaResult(l.test) : ""}`;
        })()}
      </div>
      <div class="model-laya-workbench">
        <div class="model-card model-laya-test-card">
          <div class="model-phead"><div class="model-grow"><span class="model-eb">调用预览</span><h3>测试一次语义决策</h3></div></div>
          <label class="model-fd model-laya-preview-fd"><span class="model-cap">测试消息<em>只提交这段文字与固定的文本类型事实</em></span><textarea data-laya-preview rows="5" placeholder="输入一句群聊消息，模拟 Laya 的接话 / 等待 / 沉默判断…" ${disabled ? "disabled" : ""}>${esc(l.previewText || "")}</textarea></label>
          <div class="model-editor-actions model-laya-test-actions"><button type="button" class="button primary" data-laya-decide ${disabled || !l.data.enabled ? "disabled" : ""}>调用 Laya</button>${!l.data.enabled ? '<span class="model-laya-disabled-hint">请先在上方开启并保存「启用 Laya」</span>' : ""}</div>
          ${l.preview ? layaResult(l.preview) : '<div class="model-laya-preview-empty">点击「调用 Laya」后，这里会展示动作分类与置信度结果。</div>'}
        </div>
        <div class="model-card model-laya-logs-card">
          <div class="model-phead"><div class="model-grow"><span class="model-eb">${l.logsUnavailable ? "当前会话" : isGroupLaya(s) ? "本群运行记录 · 最近 50 条" : l.logsScope === "current" ? "当前会话 · 最近 50 条" : "全部来源 · 最近 50 条"}</span><h3>Laya 调用日志</h3></div>${isGroupLaya(s) ? "" : `<div class="model-st2"><div class="model-seg" role="group" aria-label="日志来源筛选"><button type="button" class="${(l.logsScope || "all") === "all" ? "on" : ""}" data-laya-logs-scope="all" aria-pressed="${(l.logsScope || "all") === "all"}" ${l.loading || l.logsLoading ? "disabled" : ""}>全部来源</button><button type="button" class="${l.logsScope === "current" ? "on" : ""}" data-laya-logs-scope="current" aria-pressed="${l.logsScope === "current"}" ${l.loading || l.logsLoading ? "disabled" : ""}>仅当前会话</button></div></div>`}</div>
          ${layaHistoryMarkup(l)}
        </div>
      </div>
      ${layaDeployDrawer(l, mode, disabled)}
    </div>`; }
  function layaSyncSaveButton(l) {
    const saveBtn = root?.querySelector?.("[data-laya-save]");
    if (saveBtn) saveBtn.disabled = !layaDirty(l) || l.loading || l.busy || l.onnxBusy || l.stale;
  }
  function layaInput(s, event) { const l = s.laya, t = event.target;
    if (event.type === "change" && t.matches("[data-laya-target]")) {
      const product = window.CompanionProduct, roleId = product?.selection?.()?.role_id;
      if (roleId) void product.choose(t.value, roleId);
      return; }
    if (t.matches("[data-laya-preview]")) { l.previewText = t.value; return; }
    if (t.matches("[data-laya-onnx-dir]")) {
      if (l.loading || l.busy || l.onnxBusy || !l.onnxAvailable || !l.onnxEditToken) return;
      layaClearPendingDualNav();
      l.onnxDirDraft = t.value;
      l.onnxBad = false;
      l.onnxNotice = "";
      const saveOnnxBtn = root?.querySelector?.("[data-laya-onnx-save]");
      if (saveOnnxBtn) {
        saveOnnxBtn.disabled = Boolean(l.loading || l.busy || l.onnxBusy || !l.onnxAvailable || !l.onnxEditToken || !layaOnnxDirty(l));
      }
      return;
    }
    const key = t.dataset.layaField; if (!key || !l.draft || l.loading || l.busy || l.onnxBusy) return;
    layaClearPendingDualNav();
    if (t.tagName === "SELECT" && event.type !== "change") return;
    const value = t.type === "checkbox" ? t.checked : t.type === "number" ? t.valueAsNumber : t.value;
    l.draft[key] = key === "timeout_seconds"
        ? (Number.isFinite(Number(value)) ? Math.max(1, Math.min(300, Math.round(Number(value) * 2) / 2)) : 20)
      : key === "foreground_max_concurrency"
        ? Math.max(1, Math.min(32, Number.isFinite(Number(value)) ? Math.round(Number(value)) : 8))
      : key === "background_max_concurrency"
        ? Math.max(1, Math.min(8, Number.isFinite(Number(value)) ? Math.round(Number(value)) : 2))
      : key === "breaker_failure_threshold"
        ? Math.max(2, Math.min(10, Number.isFinite(Number(value)) ? Math.round(Number(value)) : 3))
      : key === "breaker_cooldown_seconds"
        ? Math.max(5, Math.min(120, Number.isFinite(Number(value)) ? Math.round(Number(value)) : 15))
      : key === "max_retries"
        ? Math.max(0, Math.min(2, Number.isFinite(Number(value)) ? Math.round(Number(value)) : 0))
      : key === "max_questions_per_request"
        ? Math.max(0, Math.min(256, Number.isFinite(Number(value)) ? Math.round(Number(value)) : 0))
      : key === "max_batch_tokens"
        ? Math.max(0, Math.min(1000000, Number.isFinite(Number(value)) ? Math.round(Number(value)) : 0))
      : value;
    if (key === "api_key" || key === "fallback_api_key") {
      const clearKey = `clear_${key}`;
      if (String(value || "").trim()) l.draft[clearKey] = false;
      const pillId = `laya.${key}`;
      syncSecretLiveUi(s, pillId, {
        saved: Boolean(l.data?.[`${key}_set`]),
        hint: l.data?.[`${key}_hint`] || "",
        draft: l.draft[key],
        clear: Boolean(l.draft[clearKey]),
      }, { eyeId: pillId, inputEl: t });
      layaSyncSaveButton(l);
      return;
    }
    if (key === "clear_api_key" || key === "clear_fallback_api_key") {
      const targetKey = key.slice(6);
      if (value) {
        l.draft[targetKey] = "";
        secretRevealedSet(s).delete(`laya.${targetKey}`);
      }
      layaSyncSaveButton(l);
      if (event.type === "change") renderAfterChange();
      return;
    }
    // request_format only applies to the remote slot; a hidden cloudflare
    // value would otherwise follow the user into the next mode.
    if (key === "mode" && value !== "remote") l.draft.request_format = "native";
    layaSyncSaveButton(l);
    if (event.type !== "change") return;
    l.bad = false;
    if (key === "fallback_mode") {
      t.closest?.(".model-laya-fd")?.classList?.toggle?.("model-laya-fd-wide", !l.draft.fallback_mode);
      const slot = root?.querySelector?.("[data-laya-fallback-slot]");
      if (slot) {
        slot.innerHTML = layaFallbackConnFieldsMarkup(l);
        layaSyncSaveButton(l);
        return;
      }
      renderAfterChange();
      return;
    }
    if (key === "proxy") {
      const badgeSlot = root?.querySelector?.("[data-laya-proxy-badge]");
      if (badgeSlot) {
        badgeSlot.innerHTML = layaProxyBadgeMarkup(l);
        return;
      }
      renderAfterChange();
      return;
    }
    if (key === "endpoint") {
      const alertSlot = root?.querySelector?.("[data-laya-protocol-alert-slot]");
      if (alertSlot) {
        alertSlot.innerHTML = layaProtocolAlert(l, l.draft.mode || l.data?.mode || "local");
      }
      const tierBadge = root?.querySelector?.("[data-laya-tier-badge]");
      if (tierBadge) {
        const tp = layaResolveTierProfile(l.draft, l.data);
        tierBadge.dataset.layaTierBadge = tp.tier;
        tierBadge.className = `model-tag ${tp.tier === "gemini_decision" ? "g" : tp.tier === "official_jev" ? "a" : "n"}`;
        tierBadge.textContent = `${tp.label} · 自动 ${tp.maxQuestions} 题 / ${Math.round(tp.maxBatchTokens / 1000)}K`;
      }
      if (alertSlot) return;
      renderAfterChange();
      return;
    }
    if (key === "remote_model" || key === "astrbot_provider_id") {
      const tierBadge = root?.querySelector?.("[data-laya-tier-badge]");
      if (tierBadge) {
        const tp = layaResolveTierProfile(l.draft, l.data);
        tierBadge.dataset.layaTierBadge = tp.tier;
        tierBadge.className = `model-tag ${tp.tier === "gemini_decision" ? "g" : tp.tier === "official_jev" ? "a" : "n"}`;
        tierBadge.textContent = `${tp.label} · 自动 ${tp.maxQuestions} 题 / ${Math.round(tp.maxBatchTokens / 1000)}K`;
      }
      return;
    }
    if (key === "enabled") {
      if (useLiveDom()) {
        const masterLabel = t.closest?.(".model-laya-master");
        if (masterLabel) {
          masterLabel.dataset.enabled = l.draft.enabled ? "1" : "0";
          const sm = masterLabel.querySelector?.("small");
          if (sm) sm.textContent = l.draft.enabled ? "已开启" : "已关闭";
          layaSyncSaveButton(l);
          return;
        }
      }
      renderAfterChange();
      return;
    }
    if (key === "mode" || key === "request_format") {
      renderAfterChange();
    } }
  function layaClick(s, event) { const t = event.target;
    if (t.closest("[data-laya-return-dismiss]")) {
      layaClearPendingDualNav();
      layaDualClearNav();
      const bc = root?.querySelector?.("[data-laya-return-breadcrumb]");
      if (bc && bc.nodeType === 1) {
        bc.remove();
      } else {
        render();
      }
      const focusTarget = root?.querySelector?.('[data-laya-engine-heading], [data-laya-field="enabled"]:not([disabled]), [data-laya-refresh]:not([disabled])');
      focusTarget?.focus?.({ preventScroll: true });
      return;
    }
    if (t.closest("[data-laya-return-back]")) {
      const ownDirty = isDirty();
      const anyGuardDirty = layaHasAnyDirtyGuard(ownDirty);
      if (anyGuardDirty) {
        layaStagePendingDualNav({ op: "clear", approved: !ownDirty }, event);
      } else {
        layaClearPendingDualNav();
        layaDualClearNav();
      }
      return;
    }
    const dualJump = t.closest("[data-laya-dual-jump]");
    if (dualJump) {
      const payload = {
        from: "models",
        fromLabel: "Laya 判断（引擎机房）",
        to: dualJump.dataset?.layaDualJump || "hub",
        focusSelector: dualJump.dataset?.layaDualFocus || "",
        openCollapsible: dualJump.dataset?.layaDualCollapsible || "",
        reason: dualJump.dataset?.layaDualReason || "",
      };
      const ownDirty = isDirty();
      const anyGuardDirty = layaHasAnyDirtyGuard(ownDirty);
      if (anyGuardDirty) {
        layaStagePendingDualNav({ op: "jump", payload, approved: !ownDirty }, event);
      } else {
        layaClearPendingDualNav();
        layaDualRecordJump(payload);
      }
      return;
    }
    layaClearPendingDualNav();
    const focusCardBtn = t.closest("[data-laya-focus-card]");
    if (focusCardBtn) {
      const cardId = focusCardBtn.dataset?.layaFocusCard || "";
      if (cardId === "group_repeat") {
        pendingRepeatCardFocus = true;
        selectTab("fn", { notify: true });
        s.sub = "cfg";
        s.view = "tasks";
        render();
        maybeFlushPendingRepeatCardFocus(s);
      }
      return;
    }
    const focusTaskBtn = t.closest("[data-laya-focus-task]");
    if (focusTaskBtn) {
      const kind = focusTaskBtn.dataset?.layaFocusTask || "";
      if (kind) focusTask(kind, { openInspector: true, notify: true });
      return;
    }
    if (t.closest("[data-laya-onnx-save]")) { void layaSaveOnnxModelDir(s); return; }
    if (t.closest("[data-laya-refresh]")) { layaRefresh(s); return; }
    if (t.closest("[data-laya-deploy-toggle]")) {
      const mode = s.laya.draft?.mode || s.laya.data?.mode || "local";
      const nextOpen = !layaDeployExpanded(s.laya, mode);
      s.laya.deployOpen = nextOpen;
      if (useLiveDom()) {
        const card = t.closest(".model-laya-deploy-card");
        const btn = card?.querySelector?.("[data-laya-deploy-toggle]");
        const shell = card?.querySelector?.(".model-laya-deploy-shell");
        if (card && btn && shell) {
          card.classList.toggle("is-open", nextOpen);
          btn.setAttribute("aria-expanded", nextOpen ? "true" : "false");
          shell.inert = !nextOpen;
          shell.setAttribute("aria-hidden", nextOpen ? "false" : "true");
          const stateSpan = btn.querySelector?.(".model-laya-deploy-state > span");
          if (stateSpan) {
            const countText = mode === "astrbot" ? "接入说明"
              : (mode === "gemini_decision" || mode === "workers_ai" || mode === "jev") ? "接口说明"
                : mode === "remote" ? "3 条命令" : "1 条命令";
            stateSpan.textContent = nextOpen ? "收起" : `展开查看 ${countText}`;
          }
          return;
        }
      }
      render();
      return;
    }
    const logsScope = t.closest("[data-laya-logs-scope]"); if (logsScope) { layaSwitchLogsScope(s, logsScope.dataset.layaLogsScope); return; }
    if (t.closest("[data-laya-save]")) { layaSave(s); return; }
    const preset = t.closest("[data-laya-preset]"); if (preset) { layaApplyPreset(s, preset.dataset.layaPreset); return; }
    const copy = t.closest("[data-laya-copy]"); if (copy) { layaCopyInstall(s, copy.dataset.layaCopy); return; }
    if (t.closest("[data-laya-test]")) { layaTest(s); return; }
    if (t.closest("[data-laya-breaker-reset]")) { layaResetBreaker(s); return; }
    if (t.closest("[data-laya-mm-reset]")) { layaResetMultimodalCache(s); return; }
    if (t.closest("[data-laya-decide]")) { layaDecide(s); return; } }
  /* ---------- image model ---------- */
  const IMAGE_LABELS = {"image.generate": "文生图", "image.edit": "参考图改图", "image.mask_edit": "蒙版局部改图"};
  const IMAGE_VIEWS = {generate: {label: "文生图", operation: "generate", actions: ["image.generate"]},
    edit: {label: "改图", operation: "edit", actions: ["image.edit", "image.mask_edit"]}};
  const IMAGE_LOCAL_LABELS = {comfyui: "ComfyUI", sd_webui: "SD WebUI", nai: "NAI 生图插件"};
  const IMAGE_DIAGNOSTICS = {native_registry_unavailable: "V2 原生能力注册表尚未就绪",
    native_extension_unavailable: "Image 模块未创建，启动过程未提供具体错误码",
    native_provider_unavailable: "Image 模块没有创建生图 Provider",
    native_configuration_invalid: "Image 模块配置文件无效",
    native_image_declaration_missing: "当前会话没有发现 Image 能力声明",
    native_image_operation_unavailable: "当前生图模型队列未提供此操作",
    native_declaration_stale: "Image 能力声明已失效",
    native_host_registration_missing: "AstrBot 尚未注册该生图动作",
    capability_descriptor_conflict: "Image 能力目录与现有声明冲突",
    capability_identity_conflict: "Image 能力身份与现有记录冲突"};
  const imageDiagnostic = code => IMAGE_DIAGNOSTICS[code] || (code ? `诊断码：${code}` : "请刷新状态并检查 V2 模块启动记录");
  function imageModuleNotice(data) {
    const unresolved = data?.actions?.find(item => item.enabled && !["ready", "unsupported"].includes(item.state));
    if (!unresolved) return "";
    const module = data.module || {}, code = module.issue_code || module.error_code ||
      unresolved.diagnostic_code || (module.state === "unavailable" ? "native_extension_unavailable" : "native_image_declaration_missing");
    const state = module.state === "failed" ? "启动失败" : module.state === "inactive" ? "尚未启动" :
      module.state === "running" ? "运行中" : "不可用";
    return `Image 模块${state}：${imageDiagnostic(code)}。刷新仍未恢复时，请查看 V2 模块启动日志。`;
  }
  const imageDirty = i => i.data && i.draft && Object.keys(IMAGE_LABELS).some(action => i.draft[action] !== i.data.enabled[action]);
  const imageConfigDirty = i => !!i.configBase && !!i.configDraft
    && (JSON.stringify(i.configDraft) !== JSON.stringify(i.configBase)
      || JSON.stringify(i.configText || {}) !== JSON.stringify(i.configTextBase || {}));
  const imageDefaultRoutes = config => {
    const selected = config.backend || "auto", routes = [];
    if (["auto", "online_api"].includes(selected)) routes.push(...(config.endpoints || []).map(item => `online:${item.id}`));
    if (["auto", "comfyui"].includes(selected)) routes.push("comfyui");
    if (["auto", "sd_webui"].includes(selected)) routes.push("sd_webui");
    if (selected === "nai") routes.push("nai");
    return {generate: [...routes], edit: [...routes]};
  };
  const IMAGE_PLATFORMS = {auto: "自动识别", openai: "OpenAI 兼容", openrouter: "OpenRouter", xai: "xAI Grok Imagine", agnes: "Agnes", sensenova: "商汤日日新", minimax: "MiniMax", bailian: "阿里云百炼", modelscope: "魔搭社区", doubao: "火山引擎 / 豆包", gemini: "Google Gemini"};
  const IMAGE_PROTOCOL_SUPPORT = {auto: "根据地址识别协议", openai: "文生图 · 改图", openrouter: "文生图 · 改图", xai: "文生图 · 改图（最多 5 张参考图）", agnes: "文生图 · 改图", sensenova: "文生图 · 改图", minimax: "仅文生图", doubao: "文生图 · 改图", bailian: "已保留配置 · 需异步协议适配", modelscope: "已保留配置 · 需协议适配", gemini: "已保留配置 · 需协议适配"};
  const imageModelFamily = model => {
    const parts = String(model || "").trim().toLowerCase().split(/[/:]+/).filter(Boolean);
    return parts.some(part => part.startsWith("gpt-image-") || part.startsWith("chatgpt-image-")) ? "gpt-image"
      : parts.some(part => part.startsWith("dall-e") || part.startsWith("dalle")) ? "dall-e" : "";
  };
  const imageQualityHelp = item => imageEffectivePlatform(item) === "xai"
    ? "xAI 仅 grok-imagine-image-2.0 接受 quality（自动/低/中）；1.0 或其它取值不会发送。"
    : imageModelFamily(item.model) === "gpt-image"
    ? "GPT Image 只接受自动/低/中/高。升级前保存的「标准/高清」在请求中采用服务端默认质量。"
    : "默认不发送 quality；standard/hd 只对 dall-e 系列有效。";
  function imageEndpointHostname(endpoint) {
    try { return new URL(String(endpoint?.base_url || "")).hostname.toLowerCase(); }
    catch { return ""; }
  }
  const imageOfficialGptEndpoint = item =>
    imageModelFamily(item.model) === "gpt-image" && imageEndpointHostname(item) === "api.openai.com";
  function imageResponseFormatHelp(item) {
    if (imageEffectivePlatform(item) === "xai") return "xAI 默认返回图片 URL，也可选 b64_json 内联返回。";
    if (imageOfficialGptEndpoint(item)) {
      return "OpenAI 官方 GPT Image 始终采用服务端默认格式。保存时会清除已选的 b64_json。";
    }
    return imageModelFamily(item.model) === "gpt-image"
      ? "留空使用服务端默认格式。选择 b64_json 会向兼容网关请求 Base64 图片（若中转站严格按 OpenAI 新版协议返回 400/422，请保持留空）。"
      : "留空使用服务端默认格式。可以读取 Base64 图片或图片 URL。";
  }
  const imageLegacyQualityNote = item => item.legacy_protocol_defaults && imageOfficialGptEndpoint(item)
    ? "已按官方接口规则调整旧版参数。保存后将采用当前显示的设置。"
    : "";
  function imageEffectivePlatform(endpoint) {
    if (endpoint?.platform !== "auto") return endpoint?.platform;
    const url = String(endpoint?.base_url || "").toLowerCase(), model = String(endpoint?.model || "").toLowerCase();
    const host = imageEndpointHostname(endpoint);
    if (host === "x.ai" || host.endsWith(".x.ai")) return "xai";
    if (url.includes("minimax") || ["image-01", "image-01-live"].includes(model)) return "minimax";
    if (url.includes("openrouter.ai")) return "openrouter";
    if (url.includes("agnes-ai.com") || model.startsWith("agnes-image-")) return "agnes";
    if (url.includes("sensenova.cn") || model.startsWith("senova-")) return "sensenova";
    if (url.includes("volces.com") || url.includes("volcengine")) return "doubao";
    if (url.includes("dashscope.aliyuncs.com")) return "bailian";
    if (url.includes("modelscope.cn")) return "modelscope";
    if (url.includes("generativelanguage.googleapis.com")) return "gemini";
    return "openai";
  }
  const imageNormalized = config => {
    const value = JSON.parse(JSON.stringify(config));
    value.endpoints = Array.isArray(value.endpoints) ? value.endpoints : [];
    for (const endpoint of value.endpoints) {
      endpoint.quality ??= "";
      endpoint.response_format ??= "";
      endpoint.max_reference_images ??= 16;
      endpoint.size_label ??= `${endpoint.width || 1024}x${endpoint.height || 1024}`;
    }
    value.comfyui = value.comfyui && typeof value.comfyui === "object" ? value.comfyui : {};
    value.sd_webui = value.sd_webui && typeof value.sd_webui === "object" ? value.sd_webui : {};
    value.content_policy_fallback = value.content_policy_fallback === true;
    value.timeout_failover = value.timeout_failover === true;
    if (!value.operation_routes || typeof value.operation_routes !== "object") value.operation_routes = imageDefaultRoutes(value);
    for (const operation of ["generate", "edit"]) {
      if (!Array.isArray(value.operation_routes[operation])) value.operation_routes[operation] = imageDefaultRoutes(value)[operation];
    }
    return value;
  };
  function imageConfigText(config) {
    const stringify = value => JSON.stringify(value && typeof value === "object" ? value : {}, null, 2);
    const sd = config.sd_webui?.parameters || {}, shared = Object.fromEntries(Object.entries(sd)
      .filter(([key]) => !["generate", "edit", "mask_edit"].includes(key)));
    const opParams = operation => sd[operation] && typeof sd[operation] === "object" ? sd[operation] : shared;
    const workflows = config.comfyui?.workflows || {};
    return {"sd.generate": stringify(opParams("generate")), "sd.edit": stringify(opParams("edit")),
      "comfy.generate": stringify(workflows.generate), "comfy.edit": stringify(workflows.edit),
      "comfy.mask_edit": stringify(workflows.mask_edit), "legacy.options": stringify(config.legacy_options),
      ...Object.fromEntries((config.endpoints || []).map(item => [`headers.${item.id}`, ""]))};
  }
  function imageConfigSet(s, data) {
    const i = s.image, normalized = imageNormalized(data.settings);
    if (i.config?.revision !== data.revision) {
      /* A new revision invalidates the results and the keys: the stored request
         fingerprint only carries endpoint_id, not base_url/api_key, so replaying
         an old key would show the previous result instead of testing this one. */
      const previous = !!i.config;
      i.endpointTests = {}; i.endpointTestKeys = {};
      if (previous) imageTestPersist(i);
    } else {
      const known = new Set((normalized.endpoints || []).map(item => item.id));
      for (const id of Object.keys(i.endpointTestKeys || {})) if (!known.has(id)) delete i.endpointTestKeys[id];
    }
    i.endpointTesting = null;
    if (s?.revealedSecrets instanceof Set) {
      for (const k of [...s.revealedSecrets]) {
        if (k.startsWith("img.")) s.revealedSecrets.delete(k);
      }
    }
    for (const backend of ["comfyui", "sd_webui"]) imageInvalidateLocalResults(i, backend);
    i.config = data; i.configBase = JSON.parse(JSON.stringify(normalized));
    i.configDraft = JSON.parse(JSON.stringify(normalized));
    i.configTextBase = imageConfigText(normalized); i.configText = {...i.configTextBase};
    imageTestRestore(i);
  }
  async function imageConfigRefresh(s) {
    const i = s.image;
    if (i.configLoading || i.configSaving || i.endpointTesting) return;
    if (imageConfigDirty(i)) {
      i.configBad = false;
      i.configNotice = "当前有未保存的生图配置草稿，已保留本地修改未覆盖；如需重新读取请先保存或放弃修改。";
      render();
      return;
    }
    const ticket = version; i.configLoading = true; i.configNotice = "正在读取各功能的模型配置…"; i.configBad = false; render();
    try {
      const data = await api("GET", path + "/image/output");
      if (!current(ticket, s)) return;
      if (!data?.settings || typeof data.revision !== "string") throw failure("invalid_response");
      imageConfigSet(s, data); i._epoch = productMutationEpoch(); i.configNotice = "模型配置已读取。";
    } catch (err) { if (!current(ticket, s)) return; i.configBad = true; i.configNotice = fail(err, "无法读取生图模型配置。"); }
    finally { i.configLoading = false; if (current(ticket, s)) render(); }
  }
  async function imageRefresh(s) { const i = s.image, ticket = version; if (i.loading) return; void loadImageSchema(s); i.loading = true; i.noticeTone = "info"; i.notice = "正在读取内置生图能力…"; render();
    try { const data = await api("GET", path + "/image"); if (!current(ticket, s)) return;
      if (!Array.isArray(data.actions) || !data.enabled || Object.keys(IMAGE_LABELS).some(action => typeof data.enabled[action] !== "boolean")) throw failure("invalid_response");
      if (!imageDirty(i)) i.draft = {...data.enabled}; i.data = data; i.loaded = true; i._epoch = productMutationEpoch(); i.bad = false; i.noticeTone = "info"; i.notice = "已读取当前内置动作状态。"; }
    catch (err) { if (!current(ticket, s)) return; i.bad = true; i.noticeTone = "error"; i.notice = fail(err, "无法读取生图能力。"); }
    finally { i.loading = false; if (current(ticket, s)) { render(); void imageConfigRefresh(s); } } }
  async function imageReconnect(s) {
    const i = s.image, ticket = version;
    if (i.reconnecting || i.loading || i.busy) return;
    i.reconnecting = true; i.bad = false; i.noticeTone = "info"; i.notice = "正在重连 V2 执行器…"; render();
    try {
      const data = await api("POST", path + "/image/output/reconnect", {}, 30000);
      if (!current(ticket, s)) return;
      const hostRegistered = Boolean(data?.reconnected && data?.host_registered);
      if (i.config) i.config.host_registered = hostRegistered;
      const isNoOps = data?.status === "reconnected_no_ops"
        || (Boolean(data?.reconnected) && !hostRegistered && data?.status !== "reconnect_registration_incomplete");
      if (hostRegistered) {
        i.bad = false; i.noticeTone = "info";
        i.notice = data?.message || "V2 执行器已重连，图片能力已接入当前会话。";
      } else if (isNoOps) {
        i.bad = false; i.noticeTone = "neutral";
        i.notice = data?.message || "V2 执行器已成功重连；当前尚未配置或启用可用的生图后端，请先在下方添加在线模型或配置本地后端。";
      } else {
        i.bad = true; i.noticeTone = "error";
        i.notice = data?.message || "V2 会话已重连，但生图能力尚未完成注册，请稍后刷新或查看 CompanionV2 日志。";
      }
      modelsEmitConfigChanged({ domain: "image" });
      i._epoch = productMutationEpoch();
    } catch (err) {
      if (!current(ticket, s)) return;
      i.bad = true; i.noticeTone = "error";
      i.notice = fail(err, "V2 执行器重连失败，请查看 AstrBot 日志中的 CompanionV2 错误后再试。");
    } finally {
      i.reconnecting = false;
      if (current(ticket, s)) render();
    }
  }
  async function imageSave(s) { const i = s.image; if (i.busy || i.loading || !imageDirty(i)) return;
    const ticket = version; i.busy = true; i.bad = false; i.notice = "正在保存内置生图开关…"; render();
    try { const data = await api("POST", path + "/image/save", {enabled: {...i.draft}}); if (!current(ticket, s)) return;
      if (!Array.isArray(data.actions) || !data.enabled) throw failure("invalid_response");
      i.data = data; i.draft = {...data.enabled}; i.notice = "生图开关已保存，后续调用会采用当前设置。";
      modelsEmitConfigChanged({ domain: "image" });
      i._epoch = productMutationEpoch(); }
    catch (err) { if (!current(ticket, s)) return; i.bad = true; i.notice = fail(err, "生图开关保存结果未确认，请刷新核对。"); }
    finally { i.busy = false; if (current(ticket, s)) render(); } }
  async function imageTest(s, action) { const i = s.image, ticket = version; if (i.testing || !IMAGE_LABELS[action]) return;
    i.testing = action; i.notice = `正在检查${IMAGE_LABELS[action]}注册状态…`; render();
    try { const result = await api("POST", path + "/image/test", {action}); if (!current(ticket, s)) return;
      i.bad = result.state !== "ready"; i.notice = result.state === "ready" ? `${IMAGE_LABELS[action]}已注册，可由后续真实任务调用。`
        : result.state === "disabled" ? `${IMAGE_LABELS[action]}当前已关闭。`
        : `${IMAGE_LABELS[action]}未就绪：${imageDiagnostic(result.diagnostic_code)}。`; }
    catch (err) { if (!current(ticket, s)) return; i.bad = true; i.notice = fail(err, "注册检查未完成。"); }
    finally { i.testing = null; if (current(ticket, s)) render(); } }
  /* Endpoint tests are idempotent by operation key: the service stores one
     operation per (scope, request_id=operation_key), replays it when the
     fingerprint matches, and never dispatches a duplicate.  A key therefore
     belongs to one endpoint and one configuration revision, and may only be
     reused while the result is still unsettled.  A settled result or a changed
     revision allocates a new key: the stored request fingerprint carries only
     endpoint_id (not base_url/api_key), so an old key would replay the previous
     result instead of testing the saved configuration. */
  const IMAGE_TEST_PENDING = new Set(["pending", "prepared", "dispatching"]);
  const IMAGE_TEST_TERMINAL = new Set(["succeeded", "failed", "stopped"]);
  const IMAGE_TEST_STORAGE = "companion-model-image-tests.v1";
  const IMAGE_TEST_DIAG_MAX = 4;
  const IMAGE_TEST_DIAG_DETAIL_MAX = 200;
  const IMAGE_TEST_ERRORS = {
    native_endpoint_rejected: "端点拒绝了生图请求",
    native_endpoints_rejected: "已配置的生图端点均拒绝了请求",
    backend_rate_limited: "触发服务商限流，请稍后再试",
    backend_request_invalid: "请求参数或参考图配置不被该服务商接受",
    backend_result_unconfirmed: "服务商未返回可确认结果，请核对原测试",
    backend_result_failed: "上游异步生图任务执行失败",
    backend_result_invalid: "服务商返回内容格式异常",
    backend_response_too_large: "服务商返回图片体积超过安全上限",
    backend_rejected: "生图后端拒绝了本次请求",
    backend_image_url_invalid: "服务商返回的图片下载地址无效或被安全策略拦截",
    native_endpoint_unconfigured: "该模型未启用或缺少接口地址与模型 ID",
    native_backend_unconfigured: "尚未配置可用的生图后端",
    native_endpoint_invalid: "生图端点配置无效",
    unsupported_image_operation: "当前模型协议不支持该生图操作",
    unsupported_image_platform: "暂不支持当前所选的生图协议",
    unsupported_image_parameter: "当前模型不支持所填生图参数",
    unsupported_image_characters: "当前后端不支持多角色定位参数",
    comfyui_rejected: "ComfyUI 拒绝了工作流请求",
    sd_webui_rejected: "SD WebUI 拒绝了生图请求",
    comfyui_oom: "本地 ComfyUI 显存不足（CUDA OOM）",
    comfyui_execution_failed: "本地 ComfyUI 工作流执行失败",
    comfyui_execution_interrupted: "本地 ComfyUI 任务已被中断",
    nai_plugin_unavailable: "NAI 生图插件当前不可用",
    nai_generation_failed: "NAI 生图调用失败",
    nai_generation_timed_out: "等待 NAI 生图结果超时",
    nai_output_unavailable: "无法读取 NAI 生成的图片文件",
    local_artifact_persist_failed: "图片已返回但写入本地目录失败",
    image_authority_revoked: "生图测试授权已失效，请刷新页面后重试",
    image_provider_stopped: "生图服务已停止，请重新连接后再试",
    runtime_restarted: "服务重启导致测试中断，请核对原测试",
    execution_interrupted: "生图测试被中断，结果待确认",
    provider_generation_changed: "生图配置实例已更新，请核对或重试",
    backend_missing_dispatch_fence: "生图调度状态异常，结果待确认",
  };
  const IMAGE_TEST_DIAG_REASONS = {
    transport_error: "上游网络连接异常或请求超时",
    upload_transport_error: "参考图上传阶段网络异常",
    download_transport_error: "下载返回图片时网络异常",
    download_http_error: "下载返回图片时服务端返回异常状态",
    download_redirect_failed: "图片下载重定向次数过多或地址无效",
    poll_transport_error: "轮询异步生图任务时网络中断",
    task_failed: "上游异步生图任务执行失败",
    task_status_unknown: "上游异步任务返回了无法识别的状态",
    task_timeout: "等待上游异步生图任务超时",
    reference_limit: "参考图数量超出当前模型上限",
    endpoint_unavailable: "生图端点暂不可用",
    unparsable_body: "服务商返回了非 JSON 响应内容（请核对接口路径与协议）",
    image_entries_missing: "服务商返回 200 但未包含图片数据",
    image_entry_invalid: "服务商返回的图片字段结构无法解析",
    invalid_base64: "服务商返回的 Base64 图片数据无法解码",
    image_entry_missing_data: "服务商返回项缺少图片地址或 Base64 内容",
    image_failed: "服务商返回单图生成失败",
  };
  const IMAGE_TEST_DIAG_STAGES = { execute: "执行生图请求", persist: "保存本地结果" };
  const redactImageDiagText = (value, maxChars = IMAGE_TEST_DIAG_DETAIL_MAX) => {
    let text = String(value ?? "").replace(/[\u0000-\u001f\u007f-\u009f]+/g, " ").replace(/\s+/g, " ").trim();
    if (!text) return "";
    text = text
      .replace(/\bBearer\s+[^\s,;'"&]+/gi, "Bearer ***")
      .replace(/\b([a-z][a-z0-9+.-]*:\/\/)[^/?#\s@]+@/gi, "$1***@")
      .replace(/\b(?:sk|pk|rk|key|token)[_-][A-Za-z0-9._-]{8,}\b/gi, "***")
      .replace(/\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{16,}\b/g, "***")
      .replace(/\bAIza[0-9A-Za-z_-]{20,}\b/g, "***")
      .replace(/\b(api[_-]?key|access[_-]?token|authorization|auth[_-]?token|secret|password|cookie)\s*([=:])\s*[^\s,;'"&]+/gi, "$1$2***");
    if (text.length > maxChars) return text.slice(0, Math.max(1, maxChars - 1)).trimEnd() + "…";
    return text;
  };
  function sanitizeImageDiagnostics(raw) {
    if (!Array.isArray(raw) || !raw.length) return [];
    const list = [];
    for (const item of raw) {
      if (list.length >= IMAGE_TEST_DIAG_MAX) break;
      if (!item || typeof item !== "object" || Array.isArray(item)) continue;
      const statusNum = Number(item.status);
      const status = Number.isInteger(statusNum) && statusNum >= 0 && statusNum <= 599 ? statusNum : 0;
      const reason = typeof item.reason === "string" ? item.reason.trim().slice(0, 64) : "";
      const scope = typeof item.scope === "string" ? item.scope.trim().slice(0, 32) : "";
      const retryRaw = typeof item.retry_after === "string" || typeof item.retry_after === "number"
        ? String(item.retry_after).trim() : "";
      const retry_after = /^\d{1,6}$/.test(retryRaw) ? retryRaw : "";
      const detail = redactImageDiagText(item.detail, IMAGE_TEST_DIAG_DETAIL_MAX);
      const stage = typeof item.stage === "string" ? item.stage.trim().slice(0, 32) : "";
      const error_type = typeof item.error_type === "string" ? redactImageDiagText(item.error_type, 64) : "";
      if (!status && !reason && !detail && !error_type) continue;
      const entry = {status, reason, detail, scope, retry_after};
      if (stage) entry.stage = stage;
      if (error_type) entry.error_type = error_type;
      list.push(entry);
    }
    return list;
  }
  function imageTestErrorText(code, fallback) {
    const raw = String(code ?? "").trim();
    if (!raw) return fallback;
    if (IMAGE_TEST_ERRORS[raw]) return IMAGE_TEST_ERRORS[raw];
    if (errors[raw]) return errors[raw];
    if (CODE.test(raw)) return fallback;
    return redactImageDiagText(raw, 160) || fallback;
  }
  function imageTestHttpCategory(diag) {
    const status = Number(diag?.status) || 0;
    if (status === 401) return "401 鉴权失败（请检查 API Key）";
    if (status === 402) return "402 余额不足";
    if (status === 403) return "403 无权访问该模型或分组";
    if (status === 400 || status === 422) return `${status} 请求参数被拒（可检查返回格式/尺寸/协议）`;
    if (status === 404) return "404 接口路径不存在";
    if (status === 405) return "405 请求方法不被支持（请核对接口路径与协议）";
    if (status === 408) return "408 上游请求超时";
    if (status === 409) return "409 请求冲突，结果待确认";
    if (status === 413) return "413 请求体过大（请检查提示词或图片体积）";
    if (status === 429) return diag.retry_after ? `429 触发限流（建议 ${diag.retry_after} 秒后重试）` : "429 触发限流";
    if (status >= 500 && status < 600) return `${status} 服务商临时异常`;
    if (status > 0) return `HTTP ${status} 上游返回异常状态`;
    if (diag?.reason && IMAGE_TEST_DIAG_REASONS[diag.reason]) return IMAGE_TEST_DIAG_REASONS[diag.reason];
    if (diag?.stage === "persist") return "图片已返回但写入本地目录失败";
    return "上游连接或响应异常";
  }
  function imageEndpointDiagMarkup(endpointId, test) {
    if (!test || !["failed", "unknown"].includes(test.status)) return "";
    const diagnostics = sanitizeImageDiagnostics(test.diagnostics);
    if (!diagnostics.length) return "";
    const toneClass = test.status === "failed" ? "is-err" : "is-warn";
    const items = diagnostics.map(diag => {
      const category = imageTestHttpCategory(diag);
      const tags = [];
      if (diag.scope === "content") tags.push("内容审核拦截");
      else if (diag.scope === "account" && ![401, 402].includes(diag.status)) tags.push("账号或密钥受限");
      else if (diag.scope === "rate" && diag.status !== 429) tags.push("触发限流");
      if (diag.status === 0 && diag.reason && IMAGE_TEST_DIAG_REASONS[diag.reason] && diag.detail) {
        tags.push("已脱敏详情");
      }
      const tagsMarkup = tags.length
        ? `<span class="model-img-diag-tags">${tags.map(tag => `<span class="model-img-diag-tag">${esc(tag)}</span>`).join("")}</span>`
        : "";
      const fallbackMeta = !diag.detail && (diag.stage || diag.error_type)
        ? [diag.stage ? `阶段：${IMAGE_TEST_DIAG_STAGES[diag.stage] || diag.stage}` : "",
            diag.error_type ? `异常：${diag.error_type}` : ""].filter(Boolean).join(" · ")
        : "";
      const detailText = diag.detail || fallbackMeta;
      const detailMarkup = detailText
        ? `<div class="model-img-diag-detail"><span>${diag.detail ? "上游说明（已脱敏）：" : "异常详情："}</span><code>${esc(detailText)}</code></div>`
        : "";
      return `<div class="model-img-diag-item"><div class="model-img-diag-head"><strong>${esc(category)}</strong>${tagsMarkup}</div>${detailMarkup}</div>`;
    }).join("");
    return `<div class="model-img-diag-card ${toneClass}" data-img-endpoint-diag="${esc(endpointId)}" role="note" aria-label="生图测试诊断详情">${items}</div>`;
  }
  const imageTestUnsettled = status => status === "unknown" || IMAGE_TEST_PENDING.has(status);
  const imageTestStorage = () => key ? `${IMAGE_TEST_STORAGE}:${key}` : "";
  const imageTestElapsed = test => test?.recheck && Number(test.elapsed_ms) < 50
    ? "沿用上次结果" : `${Number(test?.elapsed_ms) || 0} ms`;
  function imageEndpointTestStatus(value) {
    const status = typeof value === "string" ? value : "";
    if (IMAGE_TEST_TERMINAL.has(status) || status === "unknown") return status;
    return IMAGE_TEST_PENDING.has(status) ? "pending" : "";
  }
  function imageEndpointTestKey(i, endpointId) {
    const revision = typeof i.config?.revision === "string" ? i.config.revision : "";
    const previous = i.endpointTests?.[endpointId];
    const settled = !previous || IMAGE_TEST_TERMINAL.has(previous.status);
    const slots = (i.endpointTestKeys ||= {});
    if (!slots[endpointId] || slots[endpointId].revision !== revision || settled)
      slots[endpointId] = {revision, key: crypto.randomUUID()};
    return slots[endpointId].key;
  }
  /* Only an unsettled test survives a reload.  Persisting a settled result
     would make the next "generate" click replay it instead of generating. */
  function imageTestPersist(i, storage = imageTestStorage()) {
    if (!storage) return;
    const revision = typeof i.config?.revision === "string" ? i.config.revision : "";
    const records = {};
    for (const [id, test] of Object.entries(i.endpointTests || {})) {
      const slot = i.endpointTestKeys?.[id];
      if (!slot || typeof slot.key !== "string" || !slot.key || slot.revision !== revision
          || !imageTestUnsettled(test?.status)) continue;
      const diagnostics = sanitizeImageDiagnostics(test.diagnostics);
      records[id] = {revision: slot.revision, key: slot.key, status: test.status,
        error: test.error || "", elapsed_ms: test.elapsed_ms,
        ...(diagnostics.length ? {diagnostics} : {})};
    }
    try {
      if (Object.keys(records).length) sessionStorage.setItem(storage, JSON.stringify(records));
      else sessionStorage.removeItem(storage);
    } catch { }
  }
  function imageTestRestore(i) {
    const storage = imageTestStorage();
    if (!storage) return;
    let records = null;
    try { records = JSON.parse(sessionStorage.getItem(storage) || "null"); } catch { return; }
    if (!records || typeof records !== "object" || Array.isArray(records)) return;
    const revision = typeof i.config?.revision === "string" ? i.config.revision : "";
    const known = new Set((i.configDraft?.endpoints || []).map(item => item.id));
    for (const [id, record] of Object.entries(records)) {
      if (!known.has(id) || !record || record.revision !== revision || typeof record.key !== "string"
          || !record.key || !imageTestUnsettled(record.status) || i.endpointTests?.[id]) continue;
      (i.endpointTestKeys ||= {})[id] = {revision, key: record.key};
      (i.endpointTests ||= {})[id] = {status: record.status, error: record.error || "",
        elapsed_ms: record.elapsed_ms, diagnostics: sanitizeImageDiagnostics(record.diagnostics), recheck: true};
    }
    /* Drop entries that no longer match this revision or endpoint set. */
    imageTestPersist(i, storage);
  }
  async function imageEndpointTest(s, endpointId) {
    const i = s.image, endpoint = i.config?.settings?.endpoints?.find(item => item.id === endpointId);
    if (!endpoint || !endpoint.enabled || i.endpointTesting || imageConfigDirty(i)) return;
    const ticket = version, storage = imageTestStorage();
    const recheck = imageTestUnsettled(i.endpointTests?.[endpointId]?.status);
    const operationKey = imageEndpointTestKey(i, endpointId);
    i.endpointTests ||= {}; i.endpointTests[endpointId] = {status: "testing", recheck};
    i.endpointTesting = endpointId; render();
    try {
      const timeout = Math.max(30000, (Number(endpoint.timeout_seconds) || 180) * 1000 + 10000);
      const result = await api("POST", path + "/image/output/test",
        {endpoint_id: endpointId, operation_key: operationKey}, timeout);
      const status = imageEndpointTestStatus(result?.status);
      const diagnostics = sanitizeImageDiagnostics(result?.diagnostics);
      /* prepared/dispatching are the same unsettled operation as pending;
         stopped means it never left the queue.  Anything unrecognised stays
         unknown: the request may already have reached the provider, and a
         fresh key would submit (and bill) a second generation. */
      i.endpointTests[endpointId] = status
        ? {status, elapsed_ms: result.elapsed_ms, error: result.error || "", diagnostics, recheck}
        : {status: "unknown", error: "返回状态无法识别，请核对原测试", diagnostics, recheck};
    } catch (err) {
      /* A bridge timeout/transport failure is not an error state: the service
         may have accepted the request.  Keeping the same key makes the next
         click a read-only recheck instead of a second paid generation. */
      i.endpointTests[endpointId] = {status: "unknown", recheck, diagnostics: [],
        error: `${err?.code === "bridge_timeout" ? "请求可能已被受理" : "测试结果未确认"}，请核对原测试`};
    } finally {
      i.endpointTesting = null; imageTestPersist(i, storage);
      if (current(ticket, s)) render();
    }
  }
  const COMFYUI_IDLE_UNLOAD_MIN = 60, COMFYUI_IDLE_UNLOAD_MAX = 3600;
  const LOCAL_MODEL_FAMILY_CHOICES = [
    ["auto", "自动识别（推荐）"],
    ["illustrious", "Illustrious / NoobAI"],
    ["pony", "Pony Diffusion XL"],
    ["sdxl", "SDXL 通用"],
    ["flux", "Flux (Dev / Schnell)"],
    ["sd3", "SD3 / SD3.5"],
    ["sd15", "SD 1.5"],
  ];
  const SD_WEBUI_PRESETS = [
    {
      id: "illustrious", label: "Illustrious / NoobAI",
      summary: "832×1216 · 28 步 · CFG 5.5 · Euler a",
      params: {width: 832, height: 1216, steps: 28, cfg_scale: 5.5, sampler_name: "Euler a", scheduler: "Automatic"},
    },
    {
      id: "pony", label: "Pony XL",
      summary: "832×1216 · 28 步 · CFG 6.5 · Euler a",
      params: {width: 832, height: 1216, steps: 28, cfg_scale: 6.5, sampler_name: "Euler a", scheduler: "Automatic"},
    },
    {
      id: "sdxl", label: "SDXL 通用",
      summary: "1024×1024 · 28 步 · CFG 6.5 · DPM++ 2M",
      params: {width: 1024, height: 1024, steps: 28, cfg_scale: 6.5, sampler_name: "DPM++ 2M", scheduler: "Karras"},
    },
    {
      id: "flux", label: "Flux (Forge)",
      summary: "1024×1024 · 24 步 · CFG 1.0 · Distilled 3.5",
      params: {width: 1024, height: 1024, steps: 24, cfg_scale: 1, distilled_cfg_scale: 3.5, sampler_name: "Euler", scheduler: "Simple"},
    },
  ];
  const COMFYUI_TEMPLATE_CATALOG = {
    generate: [
      {id: "sdxl_illustrious", label: "SDXL / Illustrious 文生图", badge: "零插件"},
      {id: "flux_txt2img", label: "Flux 双编码器文生图", badge: "CLIP-L + T5"},
    ],
    edit: [
      {id: "native_img2img", label: "原生图生图改图", badge: "LoadImage"},
    ],
    mask_edit: [
      {id: "native_inpaint", label: "原生局部重绘模板", badge: "LoadImageMask"},
    ],
  };
  const COMFYUI_SLOT_LABELS = {
    positive_prompt: "正面提示词",
    positive_prompt_2: "正面提示词（副槽 / CLIP-L）",
    positive_prompt_3: "正面提示词（三槽）",
    negative_prompt: "负面提示词",
    negative_prompt_2: "负面提示词（副槽）",
    width: "画布宽度",
    height: "画布高度",
    seed: "随机种子",
    steps: "采样步数",
    cfg: "CFG 引导",
    guidance: "Flux Guidance",
    denoise: "重绘幅度",
    reference_image_1: "参考图 / 底图",
    reference_image_2: "参考图 2",
    edit_mask: "局部重绘蒙版",
  };
  function comfyuiParseRoute(rawText, fallbackFlow) {
    let cfg = fallbackFlow;
    if (typeof rawText === "string") {
      const trimmed = rawText.trim();
      if (!trimmed || trimmed === "{}") return null;
      try { cfg = JSON.parse(trimmed); } catch { return null; }
    }
    if (!cfg || typeof cfg !== "object" || Array.isArray(cfg)) return null;
    if (!cfg.workflow || typeof cfg.workflow !== "object" || Array.isArray(cfg.workflow) || !Object.keys(cfg.workflow).length) return null;
    return cfg;
  }
  function comfyuiApplyRoute(i, operation, route, {detectedFamily = ""} = {}) {
    if (!i.configDraft || !route || typeof route !== "object") return;
    i.configDraft.comfyui ||= {};
    i.configDraft.comfyui.workflows ||= {};
    i.configDraft.comfyui.workflows[operation] = JSON.parse(JSON.stringify(route));
    i.configText ||= {};
    i.configText[`comfy.${operation}`] = JSON.stringify(route, null, 2);
    if (detectedFamily && detectedFamily !== "auto" && (!i.configDraft.comfyui.model_family || i.configDraft.comfyui.model_family === "auto")) {
      i.configDraft.comfyui.model_family = detectedFamily;
    }
    i.configBad = false;
  }
  function imageLocalDraftWorkflows(i) {
    const out = {};
    for (const op of ["generate", "edit", "mask_edit"]) {
      const parsed = comfyuiParseRoute(i.configText?.[`comfy.${op}`], i.configDraft?.comfyui?.workflows?.[op]);
      if (parsed) out[op] = parsed;
    }
    return out;
  }
  function imageLocalConnection(draft = {}) {
    const connection = {};
    if (typeof draft.base_url === "string" && draft.base_url.trim()) connection.base_url = draft.base_url.trim();
    if (draft.clear_api_key) connection.clear_api_key = true;
    else if (typeof draft.api_key === "string" && draft.api_key.trim()) connection.api_key = draft.api_key.trim();
    return connection;
  }
  function imageInvalidateLocalResults(i, backend) {
    delete i.localProbes[backend];
    delete i.localVramNotice[backend];
    delete i.localProbing[backend];
    delete i.localFreeing[backend];
    if (backend === "comfyui") {
      i.comfyImports = {};
      i.comfyImporting = {};
    }
  }
  async function imageLocalAction(s, backend, action) {
    const i = s.image, probing = action === "probe";
    const pending = probing ? i.localProbing : i.localFreeing;
    if (!["comfyui", "sd_webui"].includes(backend) || pending[backend] || i.configSaving || i.configLoading) return;
    const body = {backend, ...imageLocalConnection(i.configDraft?.[backend])};
    if (!body.base_url) {
      i.configBad = true;
      i.configNotice = "请先填写本地绘图服务的 API 地址。";
      render();
      return;
    }
    if (probing && backend === "comfyui") body.workflows = imageLocalDraftWorkflows(i);
    const ticket = version, request = {};
    pending[backend] = request;
    const active = () => current(ticket, s) && pending[backend] === request;
    render();
    try {
      const result = await api("POST", path + "/image/local/" + action, body, probing ? 20000 : 15000);
      if (!active()) return;
      if (probing) i.localProbes[backend] = result;
      else i.localVramNotice[backend] = result;
    } catch (err) {
      if (!active()) return;
      if (probing) {
        i.localProbes[backend] = {
          ok: false, backend,
          error: fail(err, "本地绘图服务探测未能完成。"),
          advice: ["请确认 AstrBot 后端运行正常，且本地生图服务已启动。"],
        };
      } else {
        i.localVramNotice[backend] = {ok: false, message: fail(err, "释放显存请求未完成。")};
      }
    } finally {
      if (pending[backend] === request) {
        delete pending[backend];
        if (current(ticket, s)) render();
      }
    }
  }
  function imageWorkflowPending(i) {
    return i.comfyTemplateLoading || Object.values(i.comfyImporting || {}).some(Boolean);
  }
  function workflowStillCurrent(s, operation) {
    const ticket = version, i = s.image, draft = i.configDraft;
    const key = "comfy." + operation, text = i.configText?.[key];
    return () => current(ticket, s) && s.image === i && i.configDraft === draft
      && !i.configLoading && !i.configSaving && i.configText?.[key] === text;
  }
  async function imageComfyApplyTemplate(s, operation, templateId) {
    const i = s.image;
    if (!i.configDraft || i.configSaving || i.configLoading || imageWorkflowPending(i)) return;
    const canApply = workflowStillCurrent(s, operation);
    if (!i.comfyTemplates) {
      i.comfyTemplateLoading = true;
      i.configBad = false;
      i.configNotice = "正在读取内置 ComfyUI 模板…";
      render();
      try {
        const data = await api("GET", path + "/image/comfyui/templates", null, 15000);
        if (!canApply()) return;
        i.comfyTemplates = data;
      } catch (err) {
        if (!canApply()) return;
        i.configBad = true;
        i.configNotice = fail(err, "无法读取内置 ComfyUI 模板。");
        return;
      } finally {
        i.comfyTemplateLoading = false;
        if (state === s && !i.comfyTemplates) render();
      }
    }
    const tpl = (i.comfyTemplates?.templates || []).find(item => item.id === templateId);
    if (!tpl?.route) {
      i.configBad = true;
      i.configNotice = "未找到对应的内置工作流模板。";
      render();
      return;
    }
    comfyuiApplyRoute(i, operation, tpl.route, {detectedFamily: tpl.model_family || ""});
    i.comfyImports = {
      ...(i.comfyImports || {}),
      [operation]: {
        ok: true,
        source: "template",
        message: `已套用内置「${tpl.name}」（${tpl.node_count || Object.keys(tpl.route.workflow || {}).length} 个节点），保存后生效。`,
        warnings: [],
        slot_warnings: [],
        missing_nodes: [],
        advice: [],
      },
    };
    i.configNotice = `已套用「${tpl.name}」，请核对底模文件名并点击「保存模型配置」。`;
    render();
  }
  async function imageComfyImportWorkflow(s, operation, file) {
    const i = s.image;
    if (!i.configDraft || i.configSaving || i.configLoading || imageWorkflowPending(i)) return;
    const ticket = version, importing = i.comfyImporting;
    const currentWorkflow = workflowStillCurrent(s, operation);
    const canApply = () => i.comfyImporting === importing && currentWorkflow();
    importing[operation] = true;
    render();
    try {
      const source = file ? await file.text() : (i.configText?.["comfy." + operation] || "");
      if (!canApply()) return;
      if (!source.trim() || source.trim() === "{}") {
        i.comfyImports[operation] = {ok: false, error: "请先拖入 .json 文件或在下方粘贴 ComfyUI API 格式工作流 JSON。"};
        return;
      }
      const connection = imageLocalConnection(i.configDraft.comfyui);
      const body = {workflow: source, operation, probe_nodes: Boolean(connection.base_url), ...connection};
      const result = await api("POST", path + "/image/comfyui/import-workflow", body, 20000);
      if (!canApply()) return;
      if (result?.ok && result.route) {
        comfyuiApplyRoute(i, operation, result.route, {detectedFamily: result.model_family || ""});
        i.comfyImports = {
          ...(i.comfyImports || {}),
          [operation]: {
            ...result,
            message: `已自动识别 ${result.node_count || 0} 个节点与 ${Object.keys(result.route.mapping?.fields || {}).length} 个可编辑槽位${result.model_family && result.model_family !== "auto" ? `（底模识别：${result.model_family}）` : ""}。`,
          },
        };
        i.configNotice = "ComfyUI 工作流节点映射已自动生成，确认无误后点击保存。";
      } else {
        i.comfyImports = {...(i.comfyImports || {}), [operation]: result || {ok: false, error: "无法解析该工作流 JSON。"}};
      }
    } catch (err) {
      if (!canApply()) return;
      i.comfyImports[operation] = {ok: false, error: fail(err, "工作流读取或解析未完成。")};
    } finally {
      delete importing[operation];
      if (current(ticket, s)) render();
    }
  }
  function imageParseConfigObject(i, name) {
    try {
      const parsed = JSON.parse(i.configText[name] || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw Error();
      return parsed;
    } catch { throw failure("model_image_output_invalid", false, {reason: `${name} 必须是 JSON 对象。`}); }
  }
  function imageSdParameters(i, op) {
    const key = "sd." + op;
    const edited = i.configDraft.sd_webui.parameters?.[op] || {};
    if (i.configText[key] === i.configTextBase[key]) return {...edited};
    const parsed = imageParseConfigObject(i, key);
    const baseline = i.configBase.sd_webui.parameters?.[op] || {};
    for (const name of Object.keys(imageSchema?.sd_webui?.fields || {})) {
      if (Object.hasOwn(edited, name) && edited[name] !== baseline[name]) parsed[name] = edited[name];
    }
    if (Object.hasOwn(parsed, "override_settings") && (!parsed.override_settings
        || typeof parsed.override_settings !== "object" || Array.isArray(parsed.override_settings))) {
      throw failure("model_image_output_invalid", false, {reason: key + ".override_settings 必须是 JSON 对象。"});
    }
    return parsed;
  }
  function imageSdEdit(i, op, update) {
    let params;
    try { params = imageSdParameters(i, op); }
    catch (error) {
      i.configBad = true;
      i.configNotice = error.reason || "生图参数 JSON 格式不正确。";
      render();
      return false;
    }
    update(params);
    i.configDraft.sd_webui.parameters ||= {};
    i.configDraft.sd_webui.parameters[op] = params;
    i.configText["sd." + op] = JSON.stringify(params, null, 2);
    return true;
  }
  function imageSdApplyPreset(s, presetId) {
    const i = s.image;
    const preset = SD_WEBUI_PRESETS.find(item => item.id === presetId);
    if (!preset || !i.configDraft || i.configSaving) return;
    const applied = imageSdEdit(i, imageCurrentOperation(i), params => {
      Object.assign(params, preset.params);
      if (preset.id !== "flux") delete params.distilled_cfg_scale;
    });
    if (!applied) return;
    i.configDraft.sd_webui.model_family = preset.id;
    i.configBad = false;
    i.configNotice = `已应用「${preset.label}」推荐参数（${preset.summary}），点击保存后生效。`;
    render();
  }
  function comfyuiIdleUnloadError(raw) {
    if (raw === undefined || raw === null || raw === "" || raw === 0) return "";
    const n = typeof raw === "number" ? raw : Number(raw);
    if (!Number.isInteger(n) || (n !== 0 && (n < COMFYUI_IDLE_UNLOAD_MIN || n > COMFYUI_IDLE_UNLOAD_MAX))) {
      return "仅支持 0（关闭）或 60–3600 之间的整数秒。";
    }
    return "";
  }
  function comfyuiSlotMismatchWarnings(operation, rawText, fallbackFlow) {
    let cfg = fallbackFlow;
    if (typeof rawText === "string") {
      const trimmed = rawText.trim();
      if (!trimmed || trimmed === "{}") return [];
      try { cfg = JSON.parse(trimmed); } catch { return []; }
    }
    if (!cfg || typeof cfg !== "object" || Array.isArray(cfg)) return [];
    const graph = cfg.workflow && typeof cfg.workflow === "object" ? cfg.workflow : null;
    const fields = cfg.mapping?.fields && typeof cfg.mapping.fields === "object" ? cfg.mapping.fields : null;
    if (!graph || !Object.keys(graph).length) return [];
    const graphNodes = Object.values(graph).filter(v => v && typeof v === "object");
    const fieldValues = fields ? Object.values(fields).filter(v => v && typeof v === "object") : [];
    const hasImageNode = graphNodes.some(n => ["LoadImage", "ETN_LoadImageBase64"].includes(n.class_type))
      || fieldValues.some(f => f.kind === "image");
    const hasMaskNode = graphNodes.some(n => ["ETN_LoadMaskBase64", "LoadImageMask"].includes(n.class_type))
      || fieldValues.some(f => f.kind === "mask");
    const out = [];
    if (operation === "generate" && (hasImageNode || hasMaskNode)) {
      out.push("文生图槽位（generate）检测到图片或蒙版输入节点，与文生图互斥：带参考图的编辑工作流请切换到「改图」页签导入 edit / mask_edit 槽位。");
    }
    if (operation === "edit") {
      if (!hasImageNode) {
        out.push("普通改图槽位（edit）未检测到图片输入节点（LoadImage / ETN_LoadImageBase64）：纯文生图工作流请切换到「文生图」页签导入 generate 槽位。");
      }
      if (hasMaskNode) {
        out.push("普通改图槽位（edit）检测到蒙版节点（LoadImageMask / ETN_LoadMaskBase64）：蒙版局部改图请导入下方的 mask_edit 槽位。");
      }
    }
    if (operation === "mask_edit" && (!hasImageNode || !hasMaskNode)) {
      out.push("蒙版局部改图槽位（mask_edit）需同时包含底图输入（LoadImage / ETN_LoadImageBase64）与蒙版输入（LoadImageMask / LoadImage Alpha / ETN_LoadMaskBase64）。");
    }
    return out;
  }
  function imageConfigSaveValue(i) {
    const value = JSON.parse(JSON.stringify(i.configDraft));
    if (value.comfyui && Object.hasOwn(value.comfyui, "idle_unload_seconds")) {
      const rawIdle = value.comfyui.idle_unload_seconds;
      if (rawIdle === "" || rawIdle === null) {
        value.comfyui.idle_unload_seconds = 0;
      } else {
        const idleErr = comfyuiIdleUnloadError(rawIdle);
        if (idleErr) {
          throw failure("model_image_output_idle_unload_invalid", false, {
            reason: "ComfyUI 空闲自动释放显存等待秒数" + idleErr,
          });
        }
        value.comfyui.idle_unload_seconds = Number(rawIdle);
      }
    }
    const parse = name => imageParseConfigObject(i, name);
    const baseText = i.configTextBase || {};
    for (const operation of ["generate", "edit"]) {
      if (i.configText[`sd.${operation}`] !== baseText[`sd.${operation}`]) {
        value.sd_webui.parameters ||= {};
        value.sd_webui.parameters[operation] = imageSdParameters(i, operation);
      }
      // The transport expects omitted options for defaults and rejects empty strings.
      const params = value.sd_webui.parameters?.[operation];
      for (const name of ["sampler_name", "scheduler", "hr_upscaler"]) {
        if (params?.[name] === "") delete params[name];
      }
    }
    for (const key of ["generate", "edit", "mask_edit"]) {
      const name = `comfy.${key}`;
      if (i.configText[name] !== baseText[name]) {
        value.comfyui.workflows ||= {}; value.comfyui.workflows[key] = parse(name);
      }
    }
    if (i.configText["legacy.options"] !== baseText["legacy.options"])
      value.legacy_options = parse("legacy.options");
    for (const endpoint of value.endpoints || []) {
      endpoint.name = String(endpoint.name || "").trim();
      const key = `headers.${endpoint.id}`;
      if (i.configText[key] !== baseText[key] && i.configText[key]?.trim()) {
        const parsed = parse(key);
        endpoint.custom_headers = parsed;
        endpoint.clear_custom_headers = false;
      }
    }
    return value;
  }
  async function imageConfigSave(s) {
    const i = s.image;
    if (!imageConfigDirty(i) || i.configSaving || i.configLoading || imageWorkflowPending(i)) return;
    let changes;
    try { changes = imageConfigSaveValue(i); }
    catch (error) { i.configBad = true; i.configNotice = error.reason || "生图参数 JSON 格式不正确。"; render(); return; }
    const ticket = version; i.configSaving = true; i.configBad = false; i.configNotice = "正在保存生图模型配置…"; render();
    try {
      const data = await api("POST", path + "/image/output/save", {revision: i.config.revision, changes}, 45000);
      if (!current(ticket, s)) return;
      imageConfigSet(s, data);
      modelsEmitConfigChanged({ domain: "image" });
      i._epoch = productMutationEpoch();
      i.configNotice = "生图模型与优先级已保存，后续任务将按各自队列尝试。";
    } catch (err) { if (!current(ticket, s)) return; i.configBad = true; i.configNotice = fail(err, "生图模型配置保存结果未确认，请重新读取核对。"); }
    finally { i.configSaving = false; if (current(ticket, s)) render(); }
  }
  const imageCurrentOperation = i => IMAGE_VIEWS[i.view || "generate"].operation;
  const imageEndpointLabel = (item, fallback = "未命名图片模型") =>
    String(item?.name || "").trim() || String(item?.model || "").trim() || fallback;
  function imageRouteAvailable(config, route, operation, nai = null) {
    if (route === "nai") return !nai?.available ? "NAI 插件未就绪" :
      !config.enabled ? "生图后端已关闭" : nai.operations?.includes(operation) ?
        (operation === "generate" ? "可用于文生图" : "可用于参考图改图") : "当前接入方式不支持";
    if (route.startsWith("online:")) {
      const endpoint = config.endpoints.find(item => item.id === route.slice(7));
      if (!endpoint) return "模型配置缺失";
      const platform = imageEffectivePlatform(endpoint);
      if (["bailian", "modelscope", "gemini"].includes(platform)) return "协议未接入 · 当前不可调用";
      if (operation === "edit" && platform === "minimax") return "仅支持文生图";
      if (operation === "edit" && Number(endpoint.max_reference_images) < 1) return "未启用参考图改图";
      if (!endpoint.base_url || !endpoint.model) return "待补齐连接";
      if (!endpoint.enabled) return "模型已停用";
      if (!config.enabled) return "生图后端已关闭";
      return operation === "generate" ? "可用于文生图" : "可用于改图";
    }
    if (route === "sd_webui") return !config.sd_webui?.base_url ? "待配置地址" :
      config.enabled ? "可用于文生图 · 改图 · 蒙版局部改图" : "生图后端已关闭";
    if (route === "comfyui") {
      const flows = config.comfyui?.workflows || {};
      if (!config.comfyui?.base_url) return "待配置地址";
      const support = operation === "generate" ? (flows.generate ? ["文生图"] : [])
        : [flows.edit ? "改图" : "", flows.mask_edit ? "蒙版局部改图" : ""].filter(Boolean);
      return !support.length ? "此功能未绑定工作流" : config.enabled ? "可用于" + support.join(" · ") : "生图后端已关闭";
    }
    return "";
  }
  function imageConfigField(label, field, value, type = "text", attrs = "", help = "", disabled = false) {
    const disable = disabled ? " disabled" : "";
    return `<label class="model-img-field"><span>${label}</span><input type="${type}" data-img-config-field="${esc(field)}" value="${esc(value ?? "")}" ${attrs}${disable}>${help ? `<small>${help}</small>` : ""}</label>`;
  }
  function imageApiKeyStatus(item, pillId = "") {
    return secretPillMarkup({
      saved: Boolean(item?.api_key_set),
      hint: item?.api_key_hint || "",
      draft: item?.api_key || "",
      clear: Boolean(item?.clear_api_key),
      kind: "key",
    }, pillId || "img.api_key", "model-img-key-status");
  }
  function imageApiKeyPlaceholder(item, emptyText) {
    return secretPlaceholderText({
      saved: Boolean(item?.api_key_set),
      hint: item?.api_key_hint || "",
      emptyText,
    });
  }
  function imageSecretKeyField(label, fieldPath, item, emptyPlaceholder, emptyHelp, disabled = false) {
    const draftVal = String(item?.api_key || "");
    const clearFlag = Boolean(item?.clear_api_key);
    const inputDisabled = Boolean(disabled || clearFlag);
    const pillId = `img.${fieldPath}`;
    const revealed = secretRevealedSet(state).has(pillId) && Boolean(draftVal) && !inputDisabled;
    const pill = imageApiKeyStatus(item, pillId);
    const placeholder = imageApiKeyPlaceholder(item, emptyPlaceholder);
    const help = item?.api_key_set ? "输入新密钥会替换当前密钥，留空保留原密钥。" : emptyHelp;
    return `<div class="model-img-field model-secret-fd"><span class="model-secret-label-row"><label for="img-secret-${esc(fieldPath)}">${esc(label)}</label>${pill}</span><div class="model-secret-input-wrap"><input id="img-secret-${esc(fieldPath)}" type="${revealed ? "text" : "password"}" data-img-config-field="${esc(fieldPath)}" value="${esc(draftVal)}" autocomplete="new-password" placeholder="${esc(placeholder)}"${inputDisabled ? " disabled" : ""}>${secretEyeMarkup(pillId, { hasDraft: Boolean(draftVal), revealed, disabled: inputDisabled })}</div>${help ? `<small>${help}</small>` : ""}</div>`;
  }
  function imageSwitchField(title, desc, fieldPath, checked, disabled = false) {
    const copy = desc
      ? `<span class="model-img-inline-copy"><strong>${esc(title)}</strong><small>${desc}</small></span>`
      : `<span class="model-img-inline-copy"><strong>${esc(title)}</strong></span>`;
    return `<label class="model-img-field model-img-inline">${copy}<span class="model-switch"><input type="checkbox" data-img-config-field="${esc(fieldPath)}"${checked ? " checked" : ""}${disabled ? " disabled" : ""}><i></i></span></label>`;
  }
  function imageEndpointConnectionFields(i, item, base, disabled) {
    const option = value => `<option value="${value}"${item.platform === value ? " selected" : ""}>${IMAGE_PLATFORMS[value]}</option>`;
    const options = `<optgroup label="已接入协议">${["auto", "openai", "openrouter", "xai", "agnes", "sensenova", "minimax", "doubao"].map(option).join("")}</optgroup><optgroup label="待适配 · 可保留原配置">${["bailian", "modelscope", "gemini"].map(option).join("")}</optgroup>`;
    const headerKey = `headers.${item.id}`;
    const headerCount = item.custom_header_names?.length || 0;
    const headerPlaceholder = item.custom_headers_set ? `已保存 ${headerCount} 个请求头 · 留空保留` : "可选：填写服务商要求的自定义请求头";
    const bareUrlHint = imageOpenAiBareUrlHint(item);
    const urlField = `<label class="model-img-field"><span>API 根地址</span><input type="url" data-img-config-field="${esc(base)}.base_url" value="${esc(item.base_url ?? "")}" placeholder="https://api.example.com/v1"${disabled ? " disabled" : ""}><small>可填根地址或完整 images 地址；查询参数会保留，不会重复拼接路径。</small><small class="model-img-url-hint" data-img-url-hint="${esc(base)}" role="note"${bareUrlHint ? "" : " hidden"}>${esc(bareUrlHint)}</small></label>`;
    const keyField = `${imageSecretKeyField("API Key", `${base}.api_key`, item, "按服务商要求填写", "不要求鉴权时可留空。", disabled)}${item.api_key_set ?
      imageSwitchField("清除已保存密钥", "保存时移除当前密钥", `${base}.clear_api_key`, item.clear_api_key, disabled) : ""}`;
    const headersField = `<label class="model-img-field model-img-json"><span>自定义请求头（JSON）</span><textarea rows="3" spellcheck="false" data-img-config-json="${esc(headerKey)}" data-img-headers-for="${base}" placeholder="${esc(headerPlaceholder)}"${disabled ? " disabled" : ""}>${esc(i.configText?.[headerKey] || "")}</textarea><small>${item.custom_headers_set ? `已保存：${esc((item.custom_header_names || []).join("、"))}。` : "可留空。"}填写新对象会替换现有自定义请求头。</small></label>${item.custom_headers_set ?
      imageSwitchField("清除已保存请求头", "保存时移除自定义请求头", `${base}.clear_custom_headers`, item.clear_custom_headers, disabled) : ""}`;
    return `<label class="model-img-field"><span>协议</span><select data-img-config-field="${base}.platform"${disabled ? " disabled" : ""}>${options}</select><small>${esc(IMAGE_PROTOCOL_SUPPORT[item.platform] || "请按服务商文档选择")}</small></label>${urlField}${imageConfigField("超时秒数", `${base}.timeout_seconds`, item.timeout_seconds, "number", 'min="1" max="1800" step="1"', "本模型请求按此超时；任务等待预算取所有启用模型中的最长值（1–1800 秒），保存后下一次任务生效，正在执行的任务保持原时限。", disabled)}${keyField}${headersField}`;
  }
  const IMAGE_ROUTE_TONES = ["#4f7f64", "#5b70a6", "#9a6a3d", "#795b96", "#a65353", "#3f7b89"];
  function imageRouteHost(value) {
    try { return new URL(String(value || "")).host || "未配置地址"; }
    catch { return String(value || "").replace(/^https?:\/\//, "").split("/")[0] || "未配置地址"; }
  }
  function imageRouteSupportTone(value) {
    return /可用于|可调用|就绪|可用/.test(String(value || "")) ? "is-ready" : "is-off";
  }
  function imageRouteToggle(ref, expanded, label) {
    return `<summary data-img-route-expand="${esc(ref)}" class="model-img-route-toggle" aria-expanded="${expanded}"><span class="model-img-route-toggle-mark"><i data-lucide="${expanded ? "chevron-up" : "chevron-down"}" aria-hidden="true"></i></span><span class="model-img-route-toggle-copy"><b>${expanded ? "收起配置" : "展开配置"}</b><small>${esc(label)}</small></span><span class="model-img-route-toggle-state">${expanded ? "收起" : "展开"}</span></summary>`;
  }
  function imageLocalProbeMarkup(i, ref) {
    const probing = Boolean(i.localProbing?.[ref]);
    const freeing = Boolean(i.localFreeing?.[ref]);
    const probe = i.localProbes?.[ref] || null;
    const vramNotice = i.localVramNotice?.[ref] || null;
    const disabled = i.configSaving || i.configLoading || !!i.endpointTesting;
    const actionBar = `<div class="model-img-local-bar">
      <button type="button" class="button small primary" data-img-local-probe="${esc(ref)}"${disabled || probing ? " disabled" : ""}>${probing ? "探测中…" : "测试连通并探测能力"}</button>
      <button type="button" class="button small" data-img-local-free-vram="${esc(ref)}"${disabled || freeing ? " disabled" : ""}>${freeing ? "释放中…" : "释放显存"}</button>
      ${vramNotice ? `<span class="model-img-vram-note ${vramNotice.ok ? "is-ok" : "is-err"}" role="status">${esc(vramNotice.message || "")}</span>` : ""}
    </div>`;
    if (!probe) return actionBar;
    if (!probe.ok) {
      const adviceList = Array.isArray(probe.advice) && probe.advice.length
        ? `<ul class="model-img-probe-advice">${probe.advice.map(tip => `<li>${esc(tip)}</li>`).join("")}</ul>`
        : "";
      return `${actionBar}<div class="model-img-probe-card is-err" data-img-local-probe-result="${esc(ref)}" role="status">
        <div class="model-img-probe-head"><strong>连接失败</strong><span class="model-tag r">${probe.status ? `HTTP ${esc(probe.status)}` : "未连通"}</span>${probe.elapsed_ms ? `<small>${esc(probe.elapsed_ms)} ms</small>` : ""}</div>
        <p class="model-img-probe-err">${esc(probe.error || "未能连接到本地生图服务")}</p>
        ${adviceList}
      </div>`;
    }
    const devices = Array.isArray(probe.devices) ? probe.devices : [];
    const vramHtml = devices.map(dev => {
      const totalGb = dev.vram_total_mb ? (dev.vram_total_mb / 1024).toFixed(1) : "0.0";
      const freeGb = dev.vram_free_mb ? (dev.vram_free_mb / 1024).toFixed(1) : "0.0";
      const pct = Math.max(0, Math.min(100, Number(dev.vram_used_pct) || 0));
      const tone = pct >= 88 ? "is-high" : pct >= 68 ? "is-mid" : "is-low";
      return `<div class="model-img-vram-row"><div class="model-img-vram-meta"><span>${esc(dev.name || "GPU")}</span><small>可用 ${freeGb} / ${totalGb} GB（已用 ${pct}%）</small></div><div class="model-img-vram-bar"><i class="model-img-vram-fill ${tone}" style="width:${pct}%"></i></div></div>`;
    }).join("");
    const caps = probe.capabilities || {};
    const badges = [];
    if (ref === "comfyui") {
      if (probe.version) badges.push(`<span class="model-tag g">ComfyUI v${esc(probe.version)}</span>`);
      if (probe.queue) badges.push(`<span class="model-tag n">队列 运行 ${esc(probe.queue.running ?? 0)} / 等待 ${esc(probe.queue.pending ?? 0)}</span>`);
      if (caps.has_native_mask) badges.push('<span class="model-tag g">原生蒙版 LoadImageMask</span>');
    } else {
      badges.push(`<span class="model-tag g">${probe.flavor === "forge" ? "SD WebUI Forge" : "SD WebUI (A1111)"}</span>`);
      if (caps.has_adetailer) badges.push('<span class="model-tag g">ADetailer</span>');
      if (caps.has_controlnet) badges.push('<span class="model-tag g">ControlNet / IP-Adapter</span>');
    }
    const summary = ref === "comfyui"
      ? `已探测 ${caps.checkpoints?.length || 0} 个 Checkpoint · ${caps.unets?.length || 0} 个 UNET · ${caps.samplers?.length || 0} 个采样器 · ${caps.schedulers?.length || 0} 个调度器`
      : `${probe.active_model ? `当前底模：${probe.active_model}${probe.active_model_family && probe.active_model_family !== "auto" ? `（${probe.active_model_family}）` : ""} · ` : ""}已探测 ${caps.models?.length || 0} 个底模 · ${caps.samplers?.length || 0} 个采样器 · ${caps.schedulers?.length || 0} 个调度器 · ${caps.upscalers?.length || 0} 个放大算法`;
    const missing = Array.isArray(probe.missing_nodes) && probe.missing_nodes.length
      ? `<div class="model-img-probe-missing"><strong>缺少节点（${probe.missing_nodes.length}）：</strong><span>${esc(probe.missing_nodes.join("、"))}</span></div>`
      : "";
    const adviceList = Array.isArray(probe.advice) && probe.advice.length
      ? `<ul class="model-img-probe-advice">${probe.advice.map(tip => `<li>${esc(tip)}</li>`).join("")}</ul>`
      : "";
    return `${actionBar}<div class="model-img-probe-card is-ok" data-img-local-probe-result="${esc(ref)}" role="status">
      <div class="model-img-probe-head"><strong>已连通</strong>${badges.join("")}${probe.elapsed_ms ? `<small>${esc(probe.elapsed_ms)} ms</small>` : ""}</div>
      ${vramHtml}
      <p class="model-img-probe-summary">${esc(summary)}</p>
      ${missing}${adviceList}
    </div>`;
  }
  function comfyuiVisualMapperMarkup(i, operation, rawText, fallbackFlow, disabled) {
    const templates = COMFYUI_TEMPLATE_CATALOG[operation] || [];
    const importing = imageWorkflowPending(i);
    const importInfo = i.comfyImports?.[operation] || null;
    const tplBar = templates.length ? `<div class="model-img-tpl-bar"><span class="model-img-tpl-label">一键套用内置模板</span><div class="model-img-tpl-list">${templates.map(tpl => `<button type="button" class="button small" data-img-comfy-template="${esc(tpl.id)}" data-img-comfy-op="${esc(operation)}"${disabled || importing ? " disabled" : ""}>${esc(tpl.label)}<em>${esc(tpl.badge)}</em></button>`).join("")}</div></div>` : "";
    const dropzone = `<div class="model-img-dropzone" data-img-comfy-dropzone="${esc(operation)}">
      <div class="model-img-dropzone-copy"><strong>拖放 ComfyUI API 格式 .json 文件到此处</strong><span>支持直接解析原始 API JSON，无需手写 mapping 包装</span></div>
      <div class="model-img-dropzone-actions">
        <label class="button small model-img-file-btn${disabled || importing ? " is-disabled" : ""}">选择 JSON 文件<input type="file" accept=".json,application/json" data-img-comfy-file="${esc(operation)}"${disabled || importing ? " disabled" : ""}></label>
        <button type="button" class="button small" data-img-comfy-import="${esc(operation)}"${disabled || importing ? " disabled" : ""}>${importing ? "解析中…" : "自动解析下方 JSON"}</button>
      </div>
    </div>`;
    let importBanner = "";
    if (importInfo) {
      if (!importInfo.ok) {
        const tips = Array.isArray(importInfo.advice) && importInfo.advice.length
          ? `<ul>${importInfo.advice.map(t => `<li>${esc(t)}</li>`).join("")}</ul>` : "";
        importBanner = `<div class="model-img-import-status is-err" data-img-comfy-import-status="${esc(operation)}" role="status"><strong>导入解析失败：</strong><span>${esc(importInfo.error || "")}</span>${tips}</div>`;
      } else {
        const missing = Array.isArray(importInfo.missing_nodes) && importInfo.missing_nodes.length
          ? `<div class="model-img-import-warn">缺失节点：${esc(importInfo.missing_nodes.join("、"))}</div>` : "";
        const warns = Array.isArray(importInfo.warnings) && importInfo.warnings.length
          ? `<div class="model-img-import-warn">${importInfo.warnings.map(w => `<span>${esc(w)}</span>`).join("")}</div>` : "";
        importBanner = `<div class="model-img-import-status is-ok" data-img-comfy-import-status="${esc(operation)}" role="status"><span>${esc(importInfo.message || "工作流映射已解析。")}</span>${missing}${warns}</div>`;
      }
    }
    const route = comfyuiParseRoute(rawText, fallbackFlow);
    let mapperTable = "";
    if (route) {
      const wf = route.workflow || {};
      const fields = route.mapping?.fields && typeof route.mapping.fields === "object" ? route.mapping.fields : {};
      const outputNode = String(route.mapping?.output_node || "");
      const outputCandidates = Object.entries(wf).map(([nid, node]) => {
        const cls = node?.class_type || "";
        const title = node?._meta?.title || cls;
        return [nid, `#${nid} · ${title} (${cls})`];
      });
      const rows = Object.entries(fields).map(([slotName, spec]) => {
        if (!spec || typeof spec !== "object") return "";
        const nid = String(spec.node_id || "");
        const inp = String(spec.input_name || "");
        const kind = String(spec.kind || "prompt");
        const mode = String(spec.mode || "replace");
        const node = wf[nid] || {};
        const nodeTitle = node?._meta?.title || node?.class_type || "未知节点";
        const modeChoices = kind === "prompt"
          ? [["replace", "替换 (replace)"], ["append", "追加 (append)"], ["preserve", "保留原值 (preserve)"]]
          : kind === "number"
            ? [["replace", "替换 (replace)"], ["preserve", "保留原值 (preserve)"]]
            : [["replace", "替换 (replace)"]];
        const embeddedText = kind === "prompt" && typeof node?.inputs?.[inp] === "string" ? node.inputs[inp].trim() : "";
        const showClearAppend = kind === "prompt" && mode === "append" && embeddedText && !slotName.startsWith("negative_prompt");
        return `<div class="model-img-map-row" data-img-comfy-slot="${esc(operation)}:${esc(slotName)}">
          <div class="model-img-map-slot"><strong>${esc(COMFYUI_SLOT_LABELS[slotName] || spec.description || slotName)}</strong><code>${esc(slotName)}</code></div>
          <div class="model-img-map-node"><span>#${esc(nid)} · ${esc(nodeTitle)}</span><code>.${esc(inp)}</code>${showClearAppend ? `<button type="button" class="model-img-map-fix" data-img-comfy-clear-append="${esc(operation)}:${esc(slotName)}"${disabled ? " disabled" : ""}>清空内嵌词并切为替换</button>` : ""}</div>
          <div class="model-img-map-mode"><select data-img-comfy-mode="${esc(operation)}:${esc(slotName)}" aria-label="${esc(slotName)} 写入方式"${disabled || modeChoices.length === 1 ? " disabled" : ""}>${modeChoices.map(([val, lbl]) => `<option value="${val}"${mode === val ? " selected" : ""}>${lbl}</option>`).join("")}</select></div>
        </div>`;
      }).join("");
      mapperTable = `<div class="model-img-map-box" data-img-comfy-mapper="${esc(operation)}">
        <div class="model-img-map-head">
          <strong>可视化节点映射（${Object.keys(fields).length} 槽位）</strong>
          <label class="model-img-map-out"><span>最终输出节点</span><select data-img-comfy-output="${esc(operation)}"${disabled ? " disabled" : ""}><option value="">请选择输出节点</option>${outputCandidates.map(([nid, lbl]) => `<option value="${esc(nid)}"${outputNode === nid ? " selected" : ""}>${esc(lbl)}</option>`).join("")}</select></label>
        </div>
        ${rows ? `<div class="model-img-map-list">${rows}</div>` : '<p class="model-note">当前工作流尚未识别到映射槽位，请点击「自动解析下方 JSON」。</p>'}
      </div>`;
    }
    return `${tplBar}${dropzone}${importBanner}${mapperTable}`;
  }
  function sdWebuiPresetsAndCheckpointMarkup(i, config, op, disabled) {
    const activeFamily = config.sd_webui?.model_family || "auto";
    const presetButtons = SD_WEBUI_PRESETS.map(p => `<button type="button" class="model-img-preset-card${activeFamily === p.id ? " is-active" : ""}" data-img-sd-preset="${esc(p.id)}"${disabled ? " disabled" : ""}><strong>${esc(p.label)}</strong><small>${esc(p.summary)}</small></button>`).join("");
    const probe = i.localProbes?.sd_webui;
    const models = probe?.ok && Array.isArray(probe.capabilities?.models) ? probe.capabilities.models : [];
    const sd = config.sd_webui.parameters || {};
    let params = sd[op];
    try { params = imageSdParameters(i, op); } catch { /* Retain the draft while JSON is incomplete. */ }
    const curCkpt = (params?.override_settings ?? sd.override_settings)?.sd_model_checkpoint || "";
    const ckptOptions = models.length ? [
      '<option value="">跟随 WebUI 当前加载底模</option>',
      ...models.map(m => `<option value="${esc(m.title)}"${curCkpt === m.title ? " selected" : ""}>${esc(m.title)}${m.family_hint && m.family_hint !== "auto" ? ` [${esc(m.family_hint)}]` : ""}</option>`),
      ...(curCkpt && !models.some(m => m.title === curCkpt) ? [`<option value="${esc(curCkpt)}" selected>${esc(curCkpt)}（自定义）</option>`] : []),
    ].join("") : "";
    const checkpointPicker = models.length
      ? `<label class="model-img-field model-img-json"><span>实时探测 · 指定底模（override_settings）</span><select data-img-sd-checkpoint="${esc(op)}"${disabled ? " disabled" : ""}>${ckptOptions}</select><small>选择后会在每次生成时自动切换至该底模；留空则沿用 WebUI 当前加载的模型。</small></label>`
      : "";
    return `<div class="model-img-preset-wrap" data-img-sd-presets>
      <div class="model-img-preset-head"><strong>4 档底模一键预设</strong><span>自动填充推荐尺寸、步数、CFG / Distilled CFG 与采样器</span></div>
      <div class="model-img-preset-grid">${presetButtons}</div>
      ${checkpointPicker}
    </div>`;
  }
  function imageRouteCard(i, ref, index, config) {
    const disabled = i.configSaving || i.configLoading || !!i.endpointTesting;
    const expanded = i.expandedImageRoutes?.[ref] ?? index === 0;
    const controls = `<div class="model-img-route-tools"><button type="button" class="output-icon-button" data-img-route-move="up" data-img-route-index="${index}" aria-label="上移优先级"${disabled || index === 0 ? " disabled" : ""}><i data-lucide="arrow-up" aria-hidden="true"></i></button><button type="button" class="output-icon-button" data-img-route-move="down" data-img-route-index="${index}" aria-label="下移优先级"${disabled || index === (config.operation_routes[imageCurrentOperation(i)] || []).length - 1 ? " disabled" : ""}><i data-lucide="arrow-down" aria-hidden="true"></i></button><button type="button" class="output-icon-button" data-img-route-remove="${esc(ref)}" aria-label="从当前功能移除" title="从当前功能移除"${disabled ? " disabled" : ""}><i data-lucide="x" aria-hidden="true"></i></button></div>`;
    if (ref === "nai") {
      const status = i.config?.nai || {}, support = imageRouteAvailable(config, ref, imageCurrentOperation(i), status);
      const service = status.call_mode === "openai" ? (status.api_profile === "starbridge" ? "星桥（Almoon）" : "OpenAI 兼容接口") : "nai.sta1n.cn 直连";
      return `<article class="model-img-route" data-img-route-card="nai"><header><span class="model-img-priority">${index + 1}</span><div class="model-img-route-title"><strong>NAI 生图插件</strong><div class="model-img-route-meta"><span>${esc(status.default_model || service)}</span></div></div><span class="model-img-route-support ${imageRouteSupportTone(support)}">${esc(support)}</span>${controls}</header><div class="model-note">配置来源：NAI 生图插件 · ${esc(service)}${status.default_size ? ` · ${esc(status.default_size)}` : ""}</div></article>`;
    }
    if (ref.startsWith("online:")) {
      const endpointId = ref.slice(7), endpointIndex = config.endpoints.findIndex(item => item.id === endpointId), item = config.endpoints[endpointIndex];
      if (!item) return `<article class="model-img-route"><header><span class="model-img-priority">${index + 1}</span><strong>模型配置缺失</strong>${controls}</header></article>`;
      const base = `endpoints.${endpointIndex}`;
      const test = i.endpointTests?.[item.id], testing = i.endpointTesting === item.id;
      const recheckable = !!test && imageTestUnsettled(test.status);
      const recheckMode = recheckable || (testing && !!test?.recheck);
      const testLabel = test?.status === "succeeded" ? `测试成功 · ${imageTestElapsed(test)}`
        : test?.status === "failed" ? `生成失败 · ${imageTestErrorText(test.error, "服务商拒绝请求")}`
        : test?.status === "unknown" ? `结果未知 · ${imageTestErrorText(test.error, "请核对原测试")}`
        : test?.status === "pending" ? "请求已提交，结果待确认 · 请核对原测试"
        : test?.status === "stopped" ? "测试已中断 · 未发出生成请求，可重新测试" : "";
      const testDiagMarkup = imageEndpointDiagMarkup(item.id, test);
      const testDisabled = disabled || imageConfigDirty(i) || !config.enabled || !item.enabled ||
        ["bailian", "modelscope", "gemini"].includes(imageEffectivePlatform(item));
      const connectionFields = imageEndpointConnectionFields(i, item, base, disabled);
      const effectivePlatform = imageEffectivePlatform(item);
      const xaiProtocol = effectivePlatform === "xai";
      const qualityChoices = xaiProtocol
        ? [["", "服务端默认（不发送）"], ["auto", "自动"], ["low", "低"], ["medium", "中"]]
        : [["", "服务端默认（不发送）"], ["auto", "自动"], ["low", "低"], ["medium", "中"], ["high", "高"], ["standard", "标准（dall-e 专用）"], ["hd", "高清（dall-e 专用）"]];
      const sizeLabelHelp = xaiProtocol
        ? "xAI 可填 1k、1.5k、2k 控制分辨率；宽高用于换算 aspect_ratio，画布不能整除时不发送尺寸参数。"
        : imageModelFamily(item.model) === "gpt-image" && ["openai", "openrouter"].includes(effectivePlatform)
        ? (imageOfficialGptEndpoint(item)
          ? "GPT Image 支持填 auto 由服务端自适应尺寸；未指定比例时优先发送 auto，其余按下方宽高发送。"
          : "兼容中转支持填 auto 或 1k/2k/4k 等尺寸标签；未指定比例时优先保留标签，其余按下方宽高发送。")
        : "服务商接受标签时保留原值；宽高用于通用协议";
      const referenceHelp = xaiProtocol
        ? "0 = 仅文生图；xAI 改图最多 5 张参考图。"
        : "0 = 仅文生图；GPT Image 最多 16 张，按服务商实际上限填写";
      const formatChoices = [["", "按服务端默认（推荐）"], ["b64_json", "b64_json（内联 Base64 图片）"]];
      const qualityField = effectivePlatform === "minimax" ? "" : `<label class="model-img-field"><span>图片质量</span><select data-img-config-field="${base}.quality"${disabled ? " disabled" : ""}>${qualityChoices.map(([value, label]) => `<option value="${value}"${item.quality === value ? " selected" : ""}>${label}</option>`).join("")}</select><small>${esc(imageQualityHelp(item))}</small><small class="model-img-legacy-note" data-img-legacy-note="${base}"${imageLegacyQualityNote(item) ? "" : " hidden"}>${esc(imageLegacyQualityNote(item))}</small></label><label class="model-img-field"><span>返回格式</span><select data-img-config-field="${base}.response_format"${disabled ? " disabled" : ""}>${formatChoices.map(([value, label]) => `<option value="${value}"${item.response_format === value ? " selected" : ""}>${label}</option>`).join("")}</select><small data-img-format-help="${esc(base)}">${esc(imageResponseFormatHelp(item))}</small></label>`;
      const modelFields = `${imageConfigField("模型 ID", `${base}.model`, item.model, "text", 'maxlength="240" placeholder="服务商提供的模型 ID"', "")}${imageConfigField("尺寸标签", `${base}.size_label`, item.size_label || `${item.width}x${item.height}`, "text", 'maxlength="64" placeholder="如 1024x1024、1k、2k、auto"', sizeLabelHelp)}${imageConfigField("宽度", `${base}.width`, item.width, "number", 'min="64" max="8192" step="64"', "像素")}${imageConfigField("高度", `${base}.height`, item.height, "number", 'min="64" max="8192" step="64"', "像素")}${qualityField}${imageConfigField("最多参考图", `${base}.max_reference_images`, item.max_reference_images, "number", 'min="0" max="16" step="1"', referenceHelp)}<label class="model-img-field model-img-inline"><span>启用模型</span><input type="checkbox" data-img-config-field="${base}.enabled"${item.enabled ? " checked" : ""}${disabled ? " disabled" : ""}></label>`;
      const tone = IMAGE_ROUTE_TONES[index % IMAGE_ROUTE_TONES.length];
      const support = imageRouteAvailable(config, ref, imageCurrentOperation(i));
      return `<article class="model-img-route" data-img-route-card="${esc(ref)}" style="--route-tone:${tone}"><header><span class="model-img-priority">${index + 1}</span><div class="model-img-route-title"><span class="model-img-route-name-wrap" title="点击修改模型显示名称；留空时显示模型 ID"><input type="text" class="model-img-route-name" data-img-config-field="${base}.name" value="${esc(item.name || "")}" maxlength="240" placeholder="${esc(imageEndpointLabel(item, "自定义名称"))}" aria-label="自定义模型名称"${disabled ? " disabled" : ""}><i data-lucide="pencil" aria-hidden="true"></i></span><div class="model-img-route-meta"><span class="model-img-route-id" title="${esc(item.model || "")}">${esc(item.model || "未设置模型 ID")}</span><span class="model-img-route-kind">${esc(IMAGE_PLATFORMS[item.platform] || "自动识别")}</span><span class="model-img-route-host" title="${esc(item.base_url || "")}">${esc(imageRouteHost(item.base_url))}</span></div></div><span class="model-img-route-support ${imageRouteSupportTone(support)}">${esc(support)}</span>${controls}</header>
        <details class="model-img-route-details"${expanded ? " open" : ""}>${imageRouteToggle(ref, expanded, "连接、测试与生图参数")}
        <div class="model-img-endpoint-test"><button type="button" class="button small" data-img-endpoint-test="${esc(item.id)}" title="${recheckMode ? "核对同一次测试，不会再次提交生成请求" : "真实生成一张图片，可能产生费用"}"${testDisabled ? " disabled" : ""}>${testing ? (test?.recheck ? "核对中…" : "生成中…") : recheckable ? "核对原测试" : "生成测试图"}</button><span role="status" data-state="${esc(test?.status || "")}">${esc(testLabel)}</span></div>${testDiagMarkup}
        <fieldset class="model-schema-group"><legend>连接</legend><div class="model-img-route-grid">${connectionFields}</div></fieldset>
        <fieldset class="model-schema-group"><legend>生图参数</legend><div class="model-img-route-grid">${modelFields}</div></fieldset><div class="model-img-route-delete"><button type="button" class="button small danger" data-img-endpoint-remove="${esc(item.id)}"${disabled ? " disabled" : ""}>删除此模型</button></div></details></article>`;
    }
    const name = IMAGE_LOCAL_LABELS[ref], item = config[ref] || {}, workflows = item.workflows || {};
    const op = imageCurrentOperation(i), disable = disabled;
    const comfySlotGuide = ref === "comfyui"
      ? (op === "generate"
        ? `<div class="model-img-slot-guide" data-img-comfyui-slot-guide><strong>文生图槽位（generate）与改图槽位互斥</strong><span>此处仅导入纯文生图 API 格式工作流，不能包含 LoadImage / ETN_LoadImageBase64 等参考图或蒙版输入节点；含参考图的工作流请切到上方「改图」页签导入 edit / mask_edit。若工作流内嵌了静态背景词（如 white background）且为 append 模式，可能会覆盖画面背景，请按需清理或改为 replace。</span></div>`
        : `<div class="model-img-slot-guide" data-img-comfyui-slot-guide><strong>改图槽位（edit / mask_edit）与文生图槽位互斥</strong><span>普通改图（edit）必须包含参考图输入节点（LoadImage / ETN_LoadImageBase64）且不含蒙版节点；蒙版局部改图（mask_edit）支持原生 LoadImageMask、LoadImage Alpha 通道或 ETN_LoadMaskBase64。纯文生图工作流请切到上方「文生图」页签导入 generate。</span></div>`)
      : "";
    const flowFields = ref === "comfyui" ? comfySlotGuide + (op === "generate" ? ["generate"] : ["edit", "mask_edit"]).map(operation => {
      const title = operation === "mask_edit" ? "蒙版局部改图工作流" : operation === "edit" ? "普通改图工作流" : "文生图工作流";
      const key = `comfy.${operation}`;
      const flow = workflows[operation], parsedRoute = comfyuiParseRoute(i.configText?.[key], flow);
      const nodes = parsedRoute?.workflow ? Object.keys(parsedRoute.workflow).length : 0;
      const summary = nodes ? `已绑定 · ${nodes} 个节点` : "未绑定";
      const slotWarnings = comfyuiSlotMismatchWarnings(operation, i.configText?.[key], flow);
      const mapperHtml = comfyuiVisualMapperMarkup(i, operation, i.configText?.[key], flow, disable);
      return `<details class="model-img-workflow" data-collapsible-id="${esc(`models.image-workflow:${key}`)}"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr(`models.image-workflow:${key}`, false) : ""}><summary><span>${title}</span><small>${summary}</small></summary>${slotWarnings.length ? `<div class="model-img-slot-warn" data-img-comfyui-slot-warn="${operation}" role="status">${slotWarnings.map(w => `<span>${esc(w)}</span>`).join("")}</div>` : ""}<div class="model-img-workflow-body">${mapperHtml}<label class="model-img-field model-img-json"><span>工作流图与输入映射（原始 JSON）</span><textarea rows="8" spellcheck="false" data-img-config-json="${key}"${disable ? " disabled" : ""}>${esc(i.configText?.[key] || JSON.stringify(flow || {}, null, 2))}</textarea></label></div></details>`;
    }).join("") : `${sdWebuiPresetsAndCheckpointMarkup(i, config, op, disable)}<details class="model-img-field model-img-json model-img-advanced" data-collapsible-id="${esc(`models.image-sd-json:${op}`)}"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr(`models.image-sd-json:${op}`, false) : ""}><summary>高级 JSON 参数</summary><textarea rows="6" spellcheck="false" data-img-config-json="sd.${op}"${disable ? " disabled" : ""}>${esc(i.configText?.[`sd.${op}`] || "{}")}</textarea></details>`;
    const idleUnloadErr = ref === "comfyui" ? comfyuiIdleUnloadError(item.idle_unload_seconds) : "";
    const idleUnloadField = ref === "comfyui"
      ? `<label class="model-img-field"><span>ComfyUI 空闲自动释放显存等待秒数</span><input type="number" data-img-config-field="comfyui.idle_unload_seconds" value="${esc(item.idle_unload_seconds ?? 0)}" min="0" max="3600" step="1" placeholder="0（关闭）"${disabled ? " disabled" : ""}><small>0 为关闭（默认）；开启填 60–3600 秒。出图完成后空闲满该时长且队列为空，自动调用 ComfyUI 官方 POST /free 释放显存，不中断队列、不杀进程。</small>${idleUnloadErr ? `<small class="model-img-field-error" data-img-idle-unload-error role="alert">${esc(idleUnloadErr)}</small>` : ""}</label>`
      : "";
    const modelFamilyField = `<label class="model-img-field"><span>底模生态适配</span><select data-img-config-field="${ref}.model_family"${disabled ? " disabled" : ""}>${LOCAL_MODEL_FAMILY_CHOICES.map(([val, lbl]) => `<option value="${val}"${(item.model_family || "auto") === val ? " selected" : ""}>${lbl}</option>`).join("")}</select><small>自动适配 SDXL / Illustrious / Pony / Flux / SD3 权重语法与双槽编码器。</small></label>`;
    const extraLocalFlags = ref === "comfyui"
      ? `<label class="model-img-field model-img-inline"><span>OOM 自动释放显存</span><span><input type="checkbox" data-img-config-field="comfyui.auto_free_on_oom"${item.auto_free_on_oom !== false ? " checked" : ""}${disabled ? " disabled" : ""}>显存不足立即 /free</span></label><label class="model-img-field model-img-inline"><span>WebSocket 实时监听</span><span><input type="checkbox" data-img-config-field="comfyui.use_websocket"${item.use_websocket !== false ? " checked" : ""}${disabled ? " disabled" : ""}>断连自动降级轮询</span></label>`
      : `<label class="model-img-field model-img-inline"><span>底模质量起手式</span><span><input type="checkbox" data-img-config-field="sd_webui.apply_quality_preset"${item.apply_quality_preset ? " checked" : ""}${disabled ? " disabled" : ""}>按底模自动补齐质量词与负向默认</span></label>`;
    const connectionFields = `${imageConfigField("API 地址", `${ref}.base_url`, item.base_url, "url", `placeholder="${ref === "comfyui" ? "http://127.0.0.1:8188" : "http://127.0.0.1:7860"}"`, "")}${imageConfigField("超时秒数", `${ref}.timeout_seconds`, item.timeout_seconds || 300, "number", 'min="1" max="1800" step="1"', "")}${modelFamilyField}${idleUnloadField}${extraLocalFlags}${imageSecretKeyField("API Key", `${ref}.api_key`, item, "可选", "", disabled)}${item.api_key_set ? imageSwitchField("清除已保存密钥", "保存时移除当前密钥", `${ref}.clear_api_key`, item.clear_api_key, disabled) : ""}`;
    const localProbeSection = imageLocalProbeMarkup(i, ref);
    const workflowSection = ref === "comfyui"
      ? `<fieldset class="model-schema-group"><legend>工作流</legend><div class="model-img-route-grid">${flowFields}</div></fieldset>`
      : flowFields;
    const tone = IMAGE_ROUTE_TONES[index % IMAGE_ROUTE_TONES.length];
    const support = imageRouteAvailable(config, ref, op);
    return `<article class="model-img-route" data-img-route-card="${esc(ref)}" style="--route-tone:${tone}"><header><span class="model-img-priority">${index + 1}</span><div class="model-img-route-title"><strong>${name}</strong><div class="model-img-route-meta"><span class="model-img-route-kind">${ref === "comfyui" ? "ComfyUI" : "SD WebUI"}</span><span class="model-img-route-host" title="${esc(item.base_url || "")}">${esc(imageRouteHost(item.base_url))}</span></div></div><span class="model-img-route-support ${imageRouteSupportTone(support)}">${esc(support)}</span>${controls}</header><details class="model-img-route-details"${expanded ? " open" : ""}>${imageRouteToggle(ref, expanded, "连接与工作流")}${localProbeSection}<fieldset class="model-schema-group"><legend>连接</legend><div class="model-img-route-grid">${connectionFields}</div></fieldset>${workflowSection}</details></article>`;
  }
  function imageConfigEditor(s) {
    const i = s.image, config = i.configDraft;
    if (i.configLoading) return '<div class="model-img-loading" role="status">正在读取文生图与改图配置…</div>';
    if (!config) return `<div class="model-img-loading" role="status">${esc(i.configNotice || "尚未读取生图模型配置。")}<button type="button" class="button small" data-img-config-refresh>读取模型配置</button></div>`;
    const operation = imageCurrentOperation(i), routes = config.operation_routes[operation] || [], current = new Set(routes);
    const choices = [...config.endpoints.filter(item => !current.has(`online:${item.id}`)).map(item => [`online:${item.id}`, `${imageEndpointLabel(item, "图片模型")} · ${item.model || item.id}`]),
      ...Object.entries(IMAGE_LOCAL_LABELS).filter(([key]) => !current.has(key)
        && (key !== "nai" || i.config.nai?.available && i.config.nai?.operations?.includes(operation))).map(([key, label]) => [key, label])];
    const dirty = imageConfigDirty(i), locked = i.configSaving || i.configLoading || !!i.endpointTesting;
    const nai = i.config.nai, naiSupported = nai?.available && nai.operations?.includes(operation);
    const naiState = !nai ? "状态暂不可读" : !nai.available ? "插件尚未就绪" :
      !naiSupported ? "当前接入方式不支持此功能" : [nai.default_model, nai.default_size].filter(Boolean).join(" · ") || "已就绪";
    const naiSource = current.has("nai") || nai?.installed === false ? "" : `<div class="model-img-nai-source" data-img-nai-source><div><strong>NAI 生图插件</strong><span>${esc(naiState)}</span></div><button type="button" class="button small" data-img-nai-add${locked || !naiSupported ? " disabled" : ""}><i data-lucide="plus" aria-hidden="true"></i>加入${IMAGE_VIEWS[i.view || "generate"].label}队列</button></div>`;
    const legacyOptions = config.legacy_options || {}, selectedWorkflows = legacyOptions.image_companion_selected_workflows || {};
    const extraWorkflows = legacyOptions.image_companion_extra_workflows || [];
    const workflowLabels = {generate: "文生图", edit: "改图", mask_edit: "蒙版局部改图"};
    const legacyWorkflows = Object.entries(selectedWorkflows).map(([key, name]) =>
      `<span><b>${workflowLabels[key] || esc(key)}</b>${esc(name)}</span>`).join("");
    const legacySummary = legacyWorkflows || extraWorkflows.length
      ? `<div class="model-img-legacy-list">${legacyWorkflows}${extraWorkflows.length ? `<span><b>其他工作流</b>${esc(extraWorkflows.join("、"))}</span>` : ""}</div>` : "";
    const legacyLabels = {sdgen: "SDGen", tool_call: "自定义工具", nai: "NovelAI", anima_master: "Anima Master"};
    const legacyLabel = legacyLabels[config.legacy_backend];
    const migrationBanner = legacyLabel && !config.enabled && !routes.length
      ? `<div class="model-img-migration" role="status"><strong>${legacyLabel} 方式待接入</strong><span>原配置已保留。请在下方添加可用模型并补齐连接，再启用生图后端。</span></div>`
      : "";
    return `<section class="model-img-route-editor" aria-label="生图模型与优先级">
      ${migrationBanner}
      <header class="model-imgconfig-head"><div><span class="model-eb">${operation === "generate" ? "文本提示生成图片" : "参考图片编辑"}</span><h3>${IMAGE_VIEWS[i.view || "generate"].label}模型与优先级</h3><p>${operation === "generate" ? "按列表顺序选择文生图模型；首个成功执行的模型结束本次尝试。" : "普通改图与蒙版局部改图共用模型队列；不支持当前操作的模型会跳过。"}</p></div><label class="model-img-enable"><input type="checkbox" data-img-config-field="enabled"${config.enabled ? " checked" : ""}${locked ? " disabled" : ""}>启用 V2 生图后端</label></header>
      ${naiSource}
      <div class="model-img-main"><div class="model-img-sectionhead"><div><b>当前功能的模型顺序</b><span>数字越小越先尝试 · 使用上下移按钮调整优先级</span></div><span class="model-tag">${routes.length} 个模型</span></div>
        <div class="model-img-routes">${routes.map((route, index) => imageRouteCard(i, route, index, config)).join("") || '<div class="model-img-empty">此功能尚未配置模型。添加在线图片模型或本地后端后，调用会按此列表顺序尝试。</div>'}</div>
        <div class="model-img-addbar"><label><span>添加已配置模型</span><select data-img-route-choice aria-label="选择要加入当前功能的模型"${locked || !choices.length ? " disabled" : ""}><option value="">选择模型或后端</option>${choices.map(([value, label]) => `<option value="${esc(value)}">${esc(label)}</option>`).join("")}</select></label><button type="button" class="button small" data-img-route-add${locked || !choices.length ? " disabled" : ""}>添加</button><button type="button" class="button small primary" data-img-model-add${locked || config.endpoints.length >= (i.config.limits?.max_endpoints || 24) ? " disabled" : ""}>新增在线模型</button></div>
        <div class="model-img-policy-card" data-img-policy-card><label class="model-img-policy-row"><span class="model-switch"><input type="checkbox" data-img-config-field="content_policy_fallback"${config.content_policy_fallback ? " checked" : ""}${locked ? " disabled" : ""} aria-label="内容审核退回时自动切换异构备用路线"><i></i></span><span class="model-img-policy-copy"><strong>内容审核退回时自动切换异构备用路线</strong><small>开启后，当主路线触发上游内容审核误杀时，自动跳过同型号中转并尝试其他模型家族或 NAI 备用路线，默认关闭。</small></span></label></div>
        <div class="model-img-policy-card" data-img-timeout-failover-card><label class="model-img-policy-row"><span class="model-switch"><input type="checkbox" data-img-config-field="timeout_failover"${config.timeout_failover ? " checked" : ""}${locked ? " disabled" : ""} aria-label="超时自动切换备用线路"><i></i></span><span class="model-img-policy-copy"><strong>超时自动切换备用线路</strong><small>极少数上游超时可能已扣费，默认关闭；开启后将冷却超时端点并自动切下一条不同备用线路。</small></span></label></div>
        <details class="model-img-advanced" data-collapsible-id="models.image-advanced"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr("models.image-advanced", false) : ""}><summary>工作流与网络选项</summary>${legacySummary}<div class="model-img-route-grid">${(() => {
          const net = config.network || {};
          const draftProxy = String(net.download_proxy || "");
          const clearProxy = Boolean(net.clear_download_proxy);
          const proxyDisabled = Boolean(locked || clearProxy);
          const proxyPill = secretPillMarkup({
            saved: Boolean(net.download_proxy_set),
            hint: net.download_proxy_hint || "",
            draft: draftProxy,
            clear: clearProxy,
            kind: "proxy",
          }, "img.network.download_proxy", "model-img-key-status");
          const proxyPlaceholder = secretPlaceholderText({
            saved: Boolean(net.download_proxy_set),
            hint: net.download_proxy_hint || "",
            emptyText: "可选，例如 http://127.0.0.1:7890",
          });
          return `<div class="model-img-field model-secret-fd"><span class="model-secret-label-row"><label for="img-network-download-proxy">图片下载代理</label>${proxyPill}</span><input id="img-network-download-proxy" type="url" data-img-config-field="network.download_proxy" value="${esc(draftProxy)}" placeholder="${esc(proxyPlaceholder)}" autocomplete="off"${proxyDisabled ? " disabled" : ""}><small>${net.download_proxy_set ? "输入新代理会替换当前代理，留空保留已保存代理。" : "可选，支持 http:// 或 https:// 代理地址。"}</small></div>`;
        })()}${imageSwitchField("继承环境代理", "", "network.use_environment_proxy", config.network?.use_environment_proxy, locked)}
          ${imageSwitchField("生图提交也使用图片代理", "", "network.proxy_api_requests", config.network?.proxy_api_requests, locked)}
          ${config.network?.download_proxy_set ? imageSwitchField("清除已保存代理", "保存时移除图片下载代理", "network.clear_download_proxy", config.network?.clear_download_proxy, locked) : ""}</div>${config.legacy_backend ? `<p class="model-note">已保存的生图方式：${esc(legacyLabel || config.legacy_backend)}</p>` : ""}${Object.keys(legacyOptions).length ? `<details class="model-img-workflow model-img-legacy-raw" data-collapsible-id="models.image-legacy-raw"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr("models.image-legacy-raw", false) : ""}><summary><span>查看兼容参数</span></summary><pre>${esc(JSON.stringify(legacyOptions, null, 2))}</pre></details>` : ""}</details>
        <div class="model-img-savebar"><span role="status" class="${i.configBad ? "is-error" : ""}">${esc(i.configNotice || (dirty ? "有未保存的改动" : "已保存"))}</span><div><button type="button" class="button small" data-img-config-refresh${locked || dirty ? " disabled" : ""}>重新读取</button><button type="button" class="button small primary" data-img-config-save${locked || imageWorkflowPending(i) || !dirty ? " disabled" : ""}>${i.configSaving ? "保存中…" : "保存模型配置"}</button></div></div>
        <p class="model-note">普通改图与蒙版局部改图共用此模型顺序；不支持当前操作的模型会跳过。密钥留空保留原值。测试会发送真实文生图请求，可能产生费用；结果只显示状态，不会发到聊天。</p>${imageSchemaBlock(i, i.configDraft)}</div></section>`;
  }
  function imageActionRow(i, action, index) {
    const item = i.data.actions.find(value => value.action === action);
    if (!item) return "";
    const enabled = !!i.draft[action], changed = enabled !== i.data.enabled[action];
    const stateLabel = !enabled ? "已关闭" : item.state === "ready" ? "已注册"
      : item.state === "unsupported" ? "当前队列未提供" : item.loaded ? "注册未就绪" : "扩展未加载";
    const diag = (item.state === "unsupported"
      ? [["已加载", item.loaded], ["队列可用", false]]
      : [["已加载", item.loaded], ["声明一致", item.current], ["已注册", item.registered]])
      .map(([label, ok]) => `<span class="model-diag ${ok ? "ok" : "no"}"><i>${ok ? "✓" : "—"}</i>${label}</span>`).join("");
    const unsupportedText = action === "image.mask_edit" && item.diagnostic_code === "native_image_operation_unavailable"
      ? "当前生图模型队列未提供此操作（目前支持 SD WebUI、已配蒙版工作流的 ComfyUI，或支持 mask 的 OpenAI 改图模型；暂不需要时可关闭右侧开关）"
      : imageDiagnostic(item.diagnostic_code);
    const route = !enabled ? "V2 不会调用此动作" : item.state === "ready" ? "可调用 · 每次调用前校验授权"
      : item.state === "unsupported" ? unsupportedText
      : item.loaded ? `声明与注册不一致 · ${imageDiagnostic(item.diagnostic_code)}`
      : `扩展未加载 · ${imageDiagnostic(item.diagnostic_code)}`;
    return `<li class="model-pv${enabled && item.state === "ready" ? " main" : ""}${enabled ? "" : " off"}"><span class="ix">${index + 1}</span><span class="nm"><strong>${esc(IMAGE_LABELS[action])}</strong><small>${esc(action)} · ${esc(item.owner || "尚无扩展提供")}${item.provider_id ? " · " + esc(item.provider_id) : ""}</small><span class="caps"><span class="model-tag ${enabled && item.state === "ready" ? "g" : enabled ? "a" : "n"}">${esc(stateLabel)}${changed ? " · 待保存" : ""}</span>${diag}</span><small class="rt">${esc(route)}</small></span><span class="mt"><label class="model-switch"><input type="checkbox" data-img-toggle="${esc(action)}"${enabled ? " checked" : ""}${i.loading || i.busy ? " disabled" : ""} aria-label="启用${esc(IMAGE_LABELS[action])}"><i></i></label><button type="button" class="button small" data-img-test="${esc(action)}"${i.testing ? " disabled" : ""}>${i.testing === action ? "检查中…" : "检查注册"}</button></span></li>`;
  }
  function imagePane(s) {
    const i = s.image;
    if (!i.data) return '<p class="model-empty">正在读取生图模型配置…</p>';
    const actions = i.data.actions, loaded = actions.filter(item => item.loaded).length, ready = actions.filter(item => item.state === "ready").length;
    const view = i.view || "generate", active = IMAGE_VIEWS[view];
    const configState = i.configLoading ? "读取配置中" : i.configDraft ? (i.configDraft.enabled ? "生图后端已启用" : "生图后端未启用") : "配置未读取";
    const configTone = i.configDraft?.enabled ? "is-ready" : "is-off";
    return `<div class="model-image">
      <section class="model-img-overview" aria-label="生图模型概览">
        <div class="model-img-overview-copy"><span class="model-eb">模型与连接</span><div class="model-img-overview-title"><h3>生图模型</h3><span class="model-img-backend-state ${configTone}">${configState}</span></div><p>文生图与改图各自维护模型队列。队列顺序决定优先尝试的模型，失败时按顺序继续。</p></div>
        <div class="model-img-overview-side"><div class="model-img-statusline"><span><b>${actions.length}</b>内置动作</span><span><b>${loaded}/${actions.length}</b>已加载</span><span><b>${ready}/${actions.length}</b>可调用</span><span><b>${i.data.authorization === "checked_for_each_invocation" ? "逐次" : "待确认"}</b>调用授权</span></div><button type="button" class="button small" data-img-refresh${i.loading || i.busy ? " disabled" : ""}>刷新状态</button></div>
      </section>
      ${imageModuleNotice(i.data) ? `<p class="model-img-module-note" role="status">${esc(imageModuleNotice(i.data))}</p>` : ""}
      ${i.config?.host_registered === false ? `<div class="model-img-reconnect-bar" data-img-reconnect-bar role="status"><span>当前 V2 工具目录尚未接入图片提供方；配置好后端后可点击重连刷新。</span><button type="button" class="button small" data-img-reconnect${i.reconnecting || i.loading || i.busy ? " disabled" : ""}>${i.reconnecting ? "重连中…" : "重连 V2 执行器"}</button></div>` : ""}
      <section class="model-imgconfig"><header class="model-imgconfig-head"><div><span class="model-eb">按功能独立设置模型</span><h3>文生图与改图</h3><p>两个功能分别维护模型、连接参数与优先级；改图包含普通改图和蒙版局部改图。</p></div><span class="model-tag">${active.label}</span></header><div class="model-img-workbench"><nav class="model-img-nav" role="tablist" aria-label="生图功能">${Object.entries(IMAGE_VIEWS).map(([id, item], index) => `<button type="button" role="tab" data-img-view="${id}" aria-selected="${view === id}" class="${view === id ? "on" : ""}"><span class="model-img-nav-no">0${index + 1}</span><span><b>${item.label}</b><small>${id === "generate" ? "文本生成图片" : "普通与局部改图 · 共用模型顺序"}</small></span><i>›</i></button>`).join("")}</nav><div class="model-img-main"><section class="model-img-view model-img-capabilities"><div class="model-img-sectionhead"><div><b>${active.label}能力</b><span>${view === "generate" ? "检查文生图动作是否已注册并开启。" : "参考图改图与蒙版局部改图分别检查能力，模型队列共用。"}</span></div><span class="model-tag">${active.actions.length} 个动作</span></div><ul class="model-pvl">${active.actions.map((action, index) => imageActionRow(i, action, index)).join("")}</ul><div class="model-editor-actions"><button type="button" class="button primary" data-img-save${i.busy || i.loading || !imageDirty(i) ? " disabled" : ""}>保存能力开关</button></div>${imageConfigEditor(s)}</section></div></div></section>
      ${i.bad ? `<div class="model-notice error" data-img-notice data-tone="error" role="status">${esc(i.notice)}</div>` : i.notice ? `<div class="model-notice${i.noticeTone === "neutral" ? " is-neutral" : ""}" data-img-notice data-tone="${i.noticeTone === "neutral" ? "neutral" : "info"}" role="status">${esc(i.notice)}</div>` : ""}
    </div>`;
  }
  function imageInput(s, event) {
    const i = s.image, t = event.target;
    if (t.matches("[data-img-toggle]") && IMAGE_LABELS[t.dataset.imgToggle] && !i.loading && !i.busy) {
      if (event.type !== "change") return;
      i.draft[t.dataset.imgToggle] = t.checked; render(); return;
    }
    if (t.matches("[data-img-config-field]") && i.configDraft && !i.configSaving) {
      if ((t.tagName === "SELECT" || t.type === "checkbox") && event.type !== "change") return;
      const keys = t.dataset.imgConfigField.split("."); let target = i.configDraft;
      for (const key of keys.slice(0, -1)) { target[key] ??= {}; target = target[key]; }
      const key = keys.at(-1), value = t.type === "checkbox" ? t.checked : t.type === "number" ? (t.value === "" ? "" : Number(t.value)) : t.value;
      const localConnection = keys.length === 2 && ["comfyui", "sd_webui"].includes(keys[0])
        && ["base_url", "api_key", "clear_api_key"].includes(key);
      if (localConnection && target[key] !== value) imageInvalidateLocalResults(i, keys[0]);
      target[key] = value;
      i.configBad = false; i.configNotice = "";
      const fieldPath = t.dataset.imgConfigField;
      if (key === "clear_api_key" && value) {
        delete target.api_key;
        secretRevealedSet(s).delete(`img.${keys.slice(0, -1).join(".")}.api_key`);
      }
      if (key === "clear_api_key" && !value) delete target.clear_api_key;
      if (key === "api_key") {
        if (value) delete target.clear_api_key;
        else delete target.api_key;
      }
      if (key === "clear_download_proxy" && value) target.download_proxy = "";
      if (key === "download_proxy" && value) target.clear_download_proxy = false;
      if (key === "api_key" || key === "download_proxy") {
        const pillId = `img.${fieldPath}`;
        const updated = syncSecretLiveUi(s, pillId, {
          saved: Boolean(key === "api_key" ? target.api_key_set : target.download_proxy_set),
          hint: (key === "api_key" ? target.api_key_hint : target.download_proxy_hint) || "",
          draft: target[key] || "",
          clear: Boolean(key === "api_key" ? target.clear_api_key : target.clear_download_proxy),
          kind: key === "download_proxy" ? "proxy" : "key",
        }, { eyeId: key === "api_key" ? pillId : "", inputEl: t });
        imageConfigSaveState(i);
        if (event.type === "change" && (localConnection || !updated)) renderAfterChange();
        return;
      }
      if (keys[0] === "endpoints" && key === "base_url") {
        const updated = syncImageUrlHintLive(keys.slice(0, -1).join("."), target);
        if (target?.id) syncImageRouteMetaLive(i, `online:${target.id}`, target);
        imageConfigSaveState(i);
        if (event.type === "change" && !updated) renderAfterChange();
        return;
      }
      if (event.type === "change") { imageConfigSaveState(i); renderAfterChange(); } else imageConfigSaveState(i);
      return;
    }
    if (t.matches("[data-img-config-json]") && i.configText && !i.configSaving) {
      i.configText[t.dataset.imgConfigJson] = t.value;
      if (t.dataset.imgConfigJson.startsWith("comfy.")) delete i.comfyImports[t.dataset.imgConfigJson.slice(6)];
      i.configBad = false; i.configNotice = "";
      imageConfigSaveState(i);
      if (event.type === "change" && /^(comfy|sd)\./.test(t.dataset.imgConfigJson)) renderAfterChange();
      return;
    }
    // Selects and file inputs also fire input before change. Rebuilding the
    // form on input detaches the control before its committed value arrives.
    if (event.type !== "change") return;
    if (t.matches("[data-img-sd-checkpoint]") && i.configDraft && !i.configSaving) {
      const op = t.dataset.imgSdCheckpoint;
      const shared = i.configDraft.sd_webui.parameters?.override_settings;
      const applied = imageSdEdit(i, op, params => {
        const overrides = {...(params.override_settings ?? shared)};
        if (t.value) overrides.sd_model_checkpoint = t.value;
        else delete overrides.sd_model_checkpoint;
        // An empty per-operation object suppresses a legacy shared checkpoint.
        if (shared || Object.keys(overrides).length) params.override_settings = overrides;
        else delete params.override_settings;
      });
      if (!applied) return;
      i.configBad = false; i.configNotice = "";
      render();
      return;
    }
    if (t.matches("[data-img-comfy-mode]") && i.configDraft && !i.configSaving) {
      const [op, slotName] = String(t.dataset.imgComfyMode || "").split(":");
      const route = comfyuiParseRoute(i.configText?.[`comfy.${op}`], i.configDraft.comfyui?.workflows?.[op]);
      if (route?.mapping?.fields?.[slotName]) {
        route.mapping.fields[slotName].mode = t.value;
        comfyuiApplyRoute(i, op, route);
        render();
      }
      return;
    }
    if (t.matches("[data-img-comfy-output]") && i.configDraft && !i.configSaving) {
      const op = t.dataset.imgComfyOutput;
      const route = comfyuiParseRoute(i.configText?.[`comfy.${op}`], i.configDraft.comfyui?.workflows?.[op]);
      if (route?.mapping) {
        route.mapping.output_node = t.value;
        comfyuiApplyRoute(i, op, route);
        render();
      }
      return;
    }
    if (t.matches("[data-img-comfy-file]") && i.configDraft && !i.configSaving) {
      const op = t.dataset.imgComfyFile;
      const file = t.files?.[0];
      if (file && typeof file.text === "function") {
        void imageComfyImportWorkflow(s, op, file);
      }
      return;
    }
  }
  function imageConfigSaveState(i) {
    const dirty = imageConfigDirty(i);
    root?.querySelectorAll("[data-img-config-save]").forEach(button => { button.disabled = i.configSaving || i.configLoading || imageWorkflowPending(i) || !dirty; });
    root?.querySelectorAll(".model-img-savebar [role=status]").forEach(node => { node.textContent = i.configNotice || (dirty ? "有未保存的改动" : "已保存"); });
  }
  let imageSchema = null, imageSchemaState = "idle";
  async function loadImageSchema(s) {
    if (imageSchemaState === "loading" || imageSchemaState === "done") return;
    imageSchemaState = "loading";
    try {
      const data = await api("GET", path + "/image-schema");
      imageSchema = data?.image_provider_group || null;
    } catch { imageSchema = null; }
    imageSchemaState = imageSchema ? "done" : "failed";
    if (imageSchema && s) render();
  }

  /* 生图参数表单直接写入已有配置草稿；高级 JSON 用于声明外参数。 */
  function imageSchemaKinds(i) {
    const config = i?.configDraft;
    if (!config) return [];
    const operation = imageCurrentOperation(i);
    const routes = config.operation_routes?.[operation] || [];
    const kinds = [];
    for (const ref of routes) {
      if (IMAGE_LOCAL_LABELS[ref]) kinds.push(ref);
      else if (ref.startsWith("online:")) kinds.push("openai_images");
    }
    return [...new Set(kinds)];
  }
  function imageSchemaBlock(i, config = null) {
    if (!imageSchema?.sd_webui || !config?.sd_webui) return "";
    const disabled = Boolean(i.configSaving || i.configLoading || i.endpointTesting);
    const active = imageSchemaKinds(i);
    const ordered = active.includes("sd_webui") ? ["sd_webui"] : [];
    const probe = i.localProbes?.sd_webui;
    const probedLists = probe?.ok ? {
      sampler_name: Array.isArray(probe.capabilities?.samplers) ? probe.capabilities.samplers : [],
      scheduler: Array.isArray(probe.capabilities?.schedulers) ? probe.capabilities.schedulers : [],
      hr_upscaler: Array.isArray(probe.capabilities?.upscalers) ? probe.capabilities.upscalers : [],
    } : {};
    const rows = ordered.map(kind => {
      const entry = imageSchema[kind];
      const groups = new Map();
      for (const [name, spec] of Object.entries(entry.fields || {})) {
        if (spec.storage !== "parameters" || !["integer", "number", "text", "select", "boolean"].includes(spec.kind)) continue;
        const group = spec.group || "sampling";
        if (!groups.has(group)) groups.set(group, []);
        groups.get(group).push([name, spec]);
      }
      const groupLabels = {
        connection: "连接", workflow: "工作流", sampling: "采样参数",
        hires: "Hires.fix 高清修复", inpaint: "局部重绘与蒙版羽化", extensions: "一致性与人脸精修扩展",
      };
      const operation = imageCurrentOperation(i);
      const renderField = ([name, spec]) => {
        const fieldPath = `sd_webui.parameters.${operation}.${name}`;
        const current = config.sd_webui.parameters?.[operation]?.[name]
          ?? config.sd_webui.parameters?.[name] ?? spec.default ?? "";
        const attrs = `${spec.min !== undefined ? ` min="${spec.min}"` : ""}${spec.max !== undefined ? ` max="${spec.max}"` : ""}${spec.step !== undefined ? ` step="${spec.step}"` : spec.kind === "integer" ? ' step="1"' : ""}`;
        if (spec.kind === "boolean") {
          return `<label class="model-img-field model-img-inline"><span>${esc(spec.label || name)}</span><span><input type="checkbox" data-img-config-field="${esc(fieldPath)}"${disabled ? " disabled" : ""}${current ? " checked" : ""}><code>${esc(name)}</code></span></label>`;
        }
        const liveChoices = probedLists[name];
        if (Array.isArray(liveChoices) && liveChoices.length) {
          const curStr = String(config.sd_webui.parameters?.[operation]?.[name] ?? "");
          const shared = config.sd_webui.parameters?.[name];
          const hasCur = curStr && liveChoices.includes(curStr);
          const opts = [
            '<option value="">' + (shared ? "沿用共享参数 · " + esc(shared) : "按服务端默认") + '</option>',
            ...liveChoices.map(choice => `<option value="${esc(choice)}"${curStr === choice ? " selected" : ""}>${esc(choice)}</option>`),
            ...(curStr && !hasCur ? [`<option value="${esc(curStr)}" selected>${esc(curStr)}（已填）</option>`] : []),
          ].join("");
          return `<label class="model-img-field"><span>${esc(spec.label || name)} <em class="model-img-probed-pill">实时探测</em></span><select data-img-config-field="${esc(fieldPath)}"${disabled ? " disabled" : ""}>${opts}</select><small><code>${esc(name)}</code></small></label>`;
        }
        if (spec.kind === "select") return `<label class="model-img-field"><span>${esc(spec.label || name)}</span><select data-img-config-field="${esc(fieldPath)}"${disabled ? " disabled" : ""}>${(spec.choices || []).map(choice => `<option value="${esc(choice)}"${current === choice ? " selected" : ""}>${esc(choice)}</option>`).join("")}</select><code>${esc(name)}</code></label>`;
        const type = spec.kind === "integer" || spec.kind === "number" ? "number" : "text";
        return imageConfigField(spec.label || name, fieldPath, current, type, attrs, `<code>${esc(name)}</code>`, disabled);
      };
      const forms = [...groups].map(([group, fields]) => {
        const content = `<div class="model-img-route-grid">${fields.map(renderField).join("")}</div>`;
        if (["hires", "inpaint", "extensions"].includes(group)) {
          const subId = `models.image-sd-subpanel:${operation}:${group}`;
          const openAttr = window.CompanionCollapsibleState?.openAttr
            ? window.CompanionCollapsibleState.openAttr(subId, false)
            : "";
          return `<details class="model-img-subpanel" data-collapsible-id="${esc(subId)}"${openAttr}><summary>${esc(groupLabels[group] || group)}</summary>${content}</details>`;
        }
        return `<fieldset class="model-schema-group"><legend>${esc(groupLabels[group] || group)}</legend>${content}</fieldset>`;
      }).join("");
      return forms ? `<section class="model-schema-provider"><h4>${esc(entry.label || kind)}</h4>${forms}</section>` : "";
    }).join("");
    return rows ? `<section class="model-schema" aria-label="生图参数">${rows}</section>` : "";
  }

  function imageClick(s, event) {
    const i = s.image, t = event.target;
    const view = t.closest("[data-img-view]");
    if (view && IMAGE_VIEWS[view.dataset.imgView]) {
      i.view = view.dataset.imgView;
      render(); return;
    }
    const expand = t.closest("[data-img-route-expand]");
    if (expand) {
      event.preventDefault?.();
      const ref = expand.dataset.imgRouteExpand;
      const index = i.configDraft?.operation_routes?.[imageCurrentOperation(i)]?.indexOf(ref) ?? -1;
      i.expandedImageRoutes ||= {};
      const nextOpen = !(i.expandedImageRoutes[ref] ?? (index === 0));
      i.expandedImageRoutes[ref] = nextOpen;
      if (nextOpen) i.justOpenedRoute = ref;
      render();
      if (nextOpen) {
        const det = root?.querySelector?.(`[data-img-route-card="${cssEscape(ref)}"] .model-img-route-details`);
        if (det && det.open) {
          det.classList?.add?.("is-just-opened");
          setTimeout(() => det.classList?.remove?.("is-just-opened"), 260);
        }
        i.justOpenedRoute = "";
      }
      return;
    }
    if (t.closest("[data-img-refresh]")) { imageRefresh(s); return; }
    if (t.closest("[data-img-reconnect]")) { void imageReconnect(s); return; }
    if (t.closest("[data-img-save]")) { imageSave(s); return; }
    if (t.closest("[data-img-config-refresh]")) { void imageConfigRefresh(s); return; }
    if (t.closest("[data-img-config-save]")) { void imageConfigSave(s); return; }
    const endpointTest = t.closest("[data-img-endpoint-test]");
    if (endpointTest) { void imageEndpointTest(s, endpointTest.dataset.imgEndpointTest); return; }
    const localProbe = t.closest("[data-img-local-probe]");
    if (localProbe) { void imageLocalAction(s, localProbe.dataset.imgLocalProbe, "probe"); return; }
    const localFree = t.closest("[data-img-local-free-vram]");
    if (localFree) { void imageLocalAction(s, localFree.dataset.imgLocalFreeVram, "free-vram"); return; }
    const comfyTpl = t.closest("[data-img-comfy-template]");
    if (comfyTpl) { void imageComfyApplyTemplate(s, comfyTpl.dataset.imgComfyOp || imageCurrentOperation(i), comfyTpl.dataset.imgComfyTemplate); return; }
    const comfyImp = t.closest("[data-img-comfy-import]");
    if (comfyImp) { void imageComfyImportWorkflow(s, comfyImp.dataset.imgComfyImport); return; }
    const comfyClearAppend = t.closest("[data-img-comfy-clear-append]");
    if (comfyClearAppend && i.configDraft && !i.configSaving) {
      const [op, slotName] = String(comfyClearAppend.dataset.imgComfyClearAppend || "").split(":");
      const route = comfyuiParseRoute(i.configText?.[`comfy.${op}`], i.configDraft.comfyui?.workflows?.[op]);
      const spec = route?.mapping?.fields?.[slotName];
      if (spec && route.workflow?.[spec.node_id]?.inputs) {
        route.workflow[spec.node_id].inputs[spec.input_name] = "";
        spec.mode = "replace";
        comfyuiApplyRoute(i, op, route);
        i.configNotice = `已清空节点 #${spec.node_id} 内嵌提示词并切换为替换模式。`;
        render();
      }
      return;
    }
    const sdPreset = t.closest("[data-img-sd-preset]");
    if (sdPreset) { imageSdApplyPreset(s, sdPreset.dataset.imgSdPreset); return; }
    const move = t.closest("[data-img-route-move]");
    if (move && i.configDraft && !i.configSaving) {
      const queue = i.configDraft.operation_routes[imageCurrentOperation(i)], index = Number(move.dataset.imgRouteIndex), next = index + (move.dataset.imgRouteMove === "up" ? -1 : 1);
      if (next >= 0 && next < queue.length) [queue[index], queue[next]] = [queue[next], queue[index]];
      render(); return;
    }
    const removeRoute = t.closest("[data-img-route-remove]");
    if (removeRoute && i.configDraft && !i.configSaving) {
      const queue = i.configDraft.operation_routes[imageCurrentOperation(i)]; queue.splice(queue.indexOf(removeRoute.dataset.imgRouteRemove), 1); render(); return;
    }
    const removeEndpoint = t.closest("[data-img-endpoint-remove]");
    if (removeEndpoint && i.configDraft && !i.configSaving) {
      const id = removeEndpoint.dataset.imgEndpointRemove;
      i.configDraft.endpoints = i.configDraft.endpoints.filter(item => item.id !== id);
      for (const operation of ["generate", "edit"]) i.configDraft.operation_routes[operation] = i.configDraft.operation_routes[operation].filter(route => route !== `online:${id}`);
      render(); return;
    }
    if (t.closest("[data-img-route-add]") && i.configDraft && !i.configSaving) {
      const choice = root?.querySelector("[data-img-route-choice]")?.value, queue = i.configDraft.operation_routes[imageCurrentOperation(i)];
      if (choice && !queue.includes(choice)) {
        queue.push(choice);
        if (choice === "nai") i.configDraft.enabled = true;
      }
      render(); return;
    }
    if (t.closest("[data-img-nai-add]") && i.configDraft && !i.configSaving && !i.configLoading && !i.endpointTesting) {
      const operation = imageCurrentOperation(i), nai = i.config?.nai;
      if (!nai?.available || !nai.operations?.includes(operation)) return;
      const queue = i.configDraft.operation_routes[operation];
      if (!queue.includes("nai")) queue.push("nai");
      i.configDraft.enabled = true;
      render(); return;
    }
    if (t.closest("[data-img-model-add]") && i.configDraft && !i.configSaving) {
      const max = i.config.limits?.max_endpoints || 24;
      if (i.configDraft.endpoints.length >= max) return;
      const id = `image-${crypto.randomUUID().replace(/-/g, "").slice(0, 16)}`;
      i.configDraft.endpoints.push({id, name: "", enabled: true,
        platform: "openai", model: "", width: 1024, height: 1024, base_url: "", api_key_set: false, api_key_hint: "",
        timeout_seconds: 180, quality: "", response_format: ""});
      i.configDraft.enabled = true;
      i.configBad = false;
      i.configNotice = "已新增在线生图模型并开启生图后端总开关。填写 API 地址、模型 ID 和密钥后保存生效。";
      i.expandedImageRoutes ||= {};
      i.expandedImageRoutes["online:" + id] = true;
      i.configDraft.operation_routes[imageCurrentOperation(i)].push(`online:${id}`); render(); return;
    }
    const testBtn = t.closest("[data-img-test]"); if (testBtn) imageTest(s, testBtn.dataset.imgTest);
  }
  /* ---------- top-level render & routing ---------- */
  function semanticBanner() {
    return `<div class="model-note cfg"><span>向量嵌入、候选重排和视觉分析不在任务路由里，而在「学习与反思 → 语义目录」统一配置；列表为空时先在 AstrBot 模型服务中加载对应模型。</span><button type="button" class="button small" data-go="manage" data-manage="learning" data-manage-subtab="semantic">打开向量模型配置</button></div>`;
  }
  function layaDotState(s, badges) {
    const layaBadge = badges?.laya && typeof badges.laya === "object" ? badges.laya : null;
    if (s.laya.data) {
      if (!s.laya.data.enabled) return "";
      const recentEvents = Array.isArray(s.laya.logs) ? s.laya.logs.slice(0, 3) : [];
      const allRecentFailed = recentEvents.length >= 2 && recentEvents.every(ev => ev && (ev.ok === false || ev.error || ev.status === "failed" || ev.status === "error"));
      const badgeUnhealthy = layaBadge ? (layaBadge.healthy === false || layaBadge.status === "degraded") : badges?.laya_healthy === false;
      const unhealthy = s.laya.data.healthy === false
        || Boolean(s.laya.data.recent_error)
        || (s.laya.test && s.laya.test.ok === false)
        || allRecentFailed
        || (badgeUnhealthy && !s.laya.test?.ok);
      return unhealthy
        ? { label: "Laya 决策已开启，但近期连接异常", tone: "warn" }
        : { label: "Laya 决策已开启（运行正常）", tone: "ok" };
    }
    if (layaBadge) {
      if (!layaBadge.enabled || layaBadge.status === "off") return "";
      const unhealthy = layaBadge.healthy === false || layaBadge.status === "degraded";
      return unhealthy
        ? { label: layaBadge.label || "Laya 决策已开启，但近期连接异常", tone: "warn" }
        : { label: layaBadge.label || "Laya 决策已开启（运行正常）", tone: "ok" };
    }
    if (badges?.laya_enabled === true) {
      return badges.laya_healthy === false
        ? { label: "Laya 决策已开启，但近期连接异常", tone: "warn" }
        : { label: "Laya 决策已开启（运行正常）", tone: "ok" };
    }
    return "";
  }
  function badgeCount(nested, flatVal) {
    if (typeof nested === "number") return nested;
    if (nested && typeof nested === "object") {
      if (typeof nested.count === "number") return nested.count;
      if (typeof nested.providers === "number") return nested.providers;
      if (typeof nested.actions === "number") return nested.actions;
      if (typeof nested.ready === "number") return nested.ready;
    }
    return typeof flatVal === "number" ? flatVal : "";
  }
  function statusDotBadge(nested, flatBool, okLabel, warnLabel) {
    if (nested && typeof nested === "object") {
      if (nested.status === "off" || (nested.enabled === false && nested.bound !== true)) return "";
      if (nested.healthy === false || nested.status === "degraded") {
        return { kind: "dot", label: nested.label || warnLabel, tone: "warn" };
      }
      if (nested.enabled === true || nested.bound === true || nested.status === "ok") {
        return { kind: "dot", label: nested.label || okLabel, tone: "ok" };
      }
      return "";
    }
    if (nested === true || flatBool === true) {
      return { kind: "dot", label: okLabel, tone: "ok" };
    }
    return "";
  }
  function countOrStatusBadge(nested, flatCount, okLabel, warnLabel) {
    const count = badgeCount(nested, flatCount);
    if (count !== "") return count;
    return statusDotBadge(nested, false, okLabel, warnLabel);
  }
  function tabBar(s) {
    const badges = s.status?.tab_badges && typeof s.status.tab_badges === "object" ? s.status.tab_badges : null;
    const voiceBadge = s.voice.data
      ? s.voice.data.providers.length
      : countOrStatusBadge(badges?.voice, badges?.voice_providers, "语音模型已就绪", "语音模型近期异常");
    const imageBadge = s.image.data
      ? s.image.data.actions.length
      : countOrStatusBadge(badges?.image, badges?.image_actions, "生图模型已就绪", "生图模型暂不可用");
    const searchBadge = s.search?.data
      ? (s.search.data.deepseek_provider_id ? { kind: "dot", label: "已绑定", tone: "ok" } : "")
      : statusDotBadge(badges?.search, badges?.search_bound, "已绑定", "搜索 Provider 不可用");
    const layaBadge = layaDotState(s, badges);
    const primaryTabs = [
      ["fn", "功能模型", ICONS.fn, snapshot(s).length, false],
      ["voice", "语音模型", ICONS.voice, voiceBadge, false],
      ["image", "生图模型", ICONS.image, imageBadge, false],
      ["search", "搜索服务", ICONS.search, searchBadge, true],
      ["laya", "Laya 决策", ICONS.decision, layaBadge, true],
    ];
    const opsTabs = [
      ["pricing", "计价与汇率", ICONS.pricing, pricingWorkbench()?.tabBadge?.(s.pricing) || "", false],
      ["quota", "额度看板", ICONS.quota, quotaWorkbench()?.tabBadge?.(s.quota) || "", false],
    ];
    const renderTab = ([id, label, ic, count, isDot]) => {
      let badgeHtml = "";
      const asDot = Boolean(count) && (isDot || (typeof count === "object" && count.kind === "dot"));
      if (asDot) {
        const dotLabel = typeof count === "object" ? count.label : count;
        const dotTone = typeof count === "object" && count.tone === "warn" ? " is-warn" : "";
        badgeHtml = `<span class="c-dot${dotTone}" title="${esc(dotLabel)}" aria-label="${esc(dotLabel)}"></span>`;
      } else if (!isDot && count !== "" && count != null) {
        badgeHtml = `<span class="c">${esc(count)}</span>`;
      }
      return `<button type="button" role="tab" data-model-tab="${id}" aria-selected="${s.tab === id}" class="${s.tab === id ? "on" : ""}">${icon(ic)}<span>${label}</span>${badgeHtml}</button>`;
    };
    return `<div class="model-tabs-wrap" data-model-tabs-wrap><div class="model-tabs" role="tablist" aria-label="模型配置分类"><div class="model-tabs-group is-primary">${primaryTabs.map(renderTab).join("")}</div><div class="model-tabs-group is-ops">${opsTabs.map(renderTab).join("")}</div></div></div>`;
  }
  function syncModelTabsOverflow() {
    if (!root?.querySelector) return;
    const wrap = root.querySelector("[data-model-tabs-wrap]");
    const bar = wrap?.querySelector?.(".model-tabs");
    if (!wrap || !bar) return;
    const updateFade = () => {
      const maxScroll = Math.max(0, (bar.scrollWidth || 0) - (bar.clientWidth || 0));
      const left = bar.scrollLeft || 0;
      wrap.dataset.fadeLeft = left > 4 ? "1" : "0";
      wrap.dataset.fadeRight = maxScroll - left > 4 ? "1" : "0";
    };
    if (!bar._fadeBound && typeof bar.addEventListener === "function") {
      bar._fadeBound = true;
      bar.addEventListener("scroll", updateFade, { passive: true });
    }
    updateFade();
  }
  function handleModelTabsResize() {
    if (!root?.isConnected) return;
    syncModelTabsOverflow();
  }
  /* ---------- functional subtabs (2-level flattened IA) ---------- */
  function subtabBar(s) { const tabs = [
      ["cfg", "任务路由", "cfg", "统一查看主备链路，点击任意任务在右侧抽屉精调"],
      ["pol", "替换策略", "pol", "管理关键词换模、高价时段替代与拒答兜底"],
    ];
    return `<div class="model-subtabs" role="tablist" aria-label="功能模型视图">${tabs.map(([id, label, ic, desc]) => `<button type="button" role="tab" data-model-sub="${id}" aria-selected="${s.sub === id}" class="${s.sub === id ? "on" : ""}"><span class="model-subtab-icon">${icon(ICONS[ic])}</span><span class="model-subtab-copy"><b>${label}</b><small>${desc}</small></span></button>`).join("")}</div>`; }
  function kpi(n, label, tone = "") {
    const plain = String(n ?? "").replace(/<[^>]*>/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
    const titleAttr = plain.length > 4 ? ` title="${esc(plain)}"` : "";
    return `<div class="model-kpi ${tone}"><b${titleAttr}>${n}</b><span>${esc(label)}</span></div>`;
  }
  function fnKpis(s) { const tasks = snapshot(s); const total = tasks.length; const providers = s.status?.providers.length || 0;
    const withFb = tasks.filter(fallbackFor).length; const own = tasks.filter(t => taskFields(t).some(nm => ownsField(t, nm))).length;
    return kpi(total, "需要模型的功能") + kpi(providers, "可用模型") + kpi(withFb, "已设回退", "g")
      + kpi(total - withFb, "暂无回退", "a") + kpi(own, "单独设置"); }
  const providerPill = (id, missing, hovered) => id
    ? `<button type="button" class="model-pill m${hovered === id ? " is-hovered" : ""}" data-provider-pill="${esc(id)}" style="--mc:${pillColor(id)}" title="查看 ${esc(id)} 的路由分工">${esc(id)}</button>`
    : `<span class="model-pill m none">${missing || "无回退"}</span>`;
  const probeLabel = result => result.status === "ok" ? `连接成功 · ${result.latency_ms} ms`
    : result.status === "testing" ? "测试中…" : errors[result.code] || "结果未知";
  async function probeProvider(s, provider) {
    if (!provider || s.testing.has(provider) || !s.status?.providers.some(item => item.id === provider)) return;
    const ticket = version, endpoint = path + "/test";
    s.testing.add(provider); s.providerTests[provider] = {status: "testing"}; render();
    try { const result = await api("POST", endpoint, {provider_id: provider}, 35000);
      if (!current(ticket, s)) return;
      if (result.provider_id !== provider || !["ok", "unknown", "unavailable"].includes(result.status)) throw failure("invalid_response");
      s.providerTests[provider] = result;
    } catch (err) { if (!current(ticket, s)) return; s.providerTests[provider] = {status: "unknown", code: err.code || err.message}; }
    finally { s.testing.delete(provider); if (current(ticket, s)) render(); }
  }
  function selectionDockInner(s) {
    if (!s || s.tab !== "fn" || s.sub === "pol") return { hasDock: false, hasReport: false, html: "" };
    const picked = selected(s);
    if (!picked.length && !s.rule.report) return { hasDock: false, hasReport: false, html: "" };
    const providers = new Set();
    picked.forEach(kind => { const task = taskOf(s, kind), draft = s.drafts.get(kind);
      const primary = providerFor(task, draft); if (primary) providers.add(primary);
      for (const backup of routeBackups(effective(task, draft, "fallback"), primary)) providers.add(backup); });
    const rows = (s.rule.report || []).map(line => { const st = line.provider ? s.providerTests[line.provider] : null;
      const running = s.rule.testing && (!st || st.status === "testing");
      const cls = running ? "run" : st && st.status === "ok" ? "ok" : "bad";
      const tail = !line.provider ? "无模型提供方"
        : running ? '<span class="model-sp"></span>测试中'
        : st ? esc(probeLabel(st)) : "结果未知";
      return `<div class="model-trow ${cls}"><span class="dotm" style="background:${pillColor(line.provider)}"></span><span class="mno">${esc(line.provider || "—")}</span>
        <span class="u">${esc(line.role)} · ${esc(line.label)}</span><span class="tr">${tail}</span></div>`; }).join("");
    const total = (s.rule.report || []).length;
    const done = (s.rule.report || []).filter(line => { const st = line.provider && s.providerTests[line.provider]; return st && st.status !== "testing"; }).length;
    const okCount = (s.rule.report || []).filter(line => s.providerTests[line.provider]?.status === "ok").length;
    const disabled = s.busy || s.loading || s.denied || s.rule.testing;
    const providerOpts = (s.status?.providers || []).map(provider => `<option value="${esc(provider.id)}">${esc(provider.id)}</option>`).join("");
    const html = `${picked.length ? `<div class="model-selbar" role="status">
      <span class="model-sel-count">已选 <strong>${picked.length}</strong> 项任务 · 涉及 <b>${providers.size}</b> 个提供方</span>
      ${total ? `<span class="model-bar${done === total && okCount === total ? " full" : ""}"><i style="width:${Math.round(done / total * 100)}%"></i></span>` : ""}
      <select data-model-assign aria-label="批量指派主模型提供方" ${disabled ? "disabled" : ""}><option value="">批量指派主模型…</option><option value="__inherit__">始终跟随上级（陪伴通用模型）</option>${providerOpts}</select>
      <select data-model-assign-fallback aria-label="批量指派备用模型提供方" ${disabled ? "disabled" : ""}><option value="">批量指派备用模型…</option><option value="__inherit__">跟随上级默认</option><option value="__none__">不使用备用模型</option>${providerOpts}</select>
      <label class="model-sel-opt" title="批量指派主模型时，自动清理指向已失效或与新主模型冲突的备用模型"><input type="checkbox" data-model-clear-stale-fb ${s.clearStaleFallback !== false ? "checked" : ""} ${disabled ? "disabled" : ""}><span>同步清理失效备用（推荐）</span></label>
      <span class="model-grow"></span>
      <button type="button" class="button small" data-model-action="inherit-route" ${disabled ? "disabled" : ""} title="仅恢复主/备模型跟随上级，保留自定义提示词与参数">主备跟随上级</button>
      <button type="button" class="button small" data-model-action="inherit" ${disabled ? "disabled" : ""} title="将主备模型、提示词、超时与全部字段重置为跟随上级">全部恢复继承</button>
      <button type="button" class="button small primary" data-map-test ${s.rule.testing ? "disabled" : ""}>${s.rule.testing ? "测试中…" : "批量测试"}</button>
      <button type="button" class="button small" data-model-action="clear-selection" data-map-clear ${s.rule.testing ? "disabled" : ""}>取消选择</button>
    </div>` : ""}
      ${s.rule.report ? `<div class="model-tres"><div class="th"><b>连通性测试</b><span class="s">${s.rule.testing ? `正在测试 ${picked.length} 项` : `${total} 项完成 · ${okCount} 通过${okCount < total ? " · " + (total - okCount) + " 失败" : ""}`}</span><span class="model-grow"></span><button type="button" class="model-lk" data-map-report-close ${s.rule.testing ? "disabled" : ""}>收起结果</button></div>
        <div class="tbody">${rows}</div></div>` : ""}`;
    return { hasDock: true, hasReport: Boolean(s.rule.report), html };
  }
  function selectionDock(s) {
    const info = selectionDockInner(s);
    return info.hasDock ? `<div class="model-dock is-open" role="region" aria-label="已选任务批量操作">${info.html}</div>` : "";
  }
  async function runMapTest(s) { if (s.rule.testing) return; const ticket = version, picked = selected(s);
    if (!picked.length) return;
    const report = [];
    picked.forEach(kind => { const task = taskOf(s, kind), draft = s.drafts.get(kind), info = taskName(kind);
      const primary = providerFor(task, draft), fallback = effective(task, draft, "fallback");
      report.push({ provider: primary, role: "主模型提供方", label: info.label });
      routeBackups(fallback, primary).forEach((provider, index) =>
        report.push({provider, role: `备用模型 ${index + 1}`, label: info.label})); });
    s.rule.report = report; s.rule.testing = true; s.bad = false; render();
    for (const provider of new Set(report.map(line => line.provider).filter(Boolean))) {
      await probeProvider(s, provider); if (!current(ticket, s)) return;
    }
    s.rule.testing = false;
    s.bad = report.some(line => !line.provider || s.providerTests[line.provider]?.status !== "ok");
    s.notice = s.bad ? "部分模型提供方未通过测试，请核对结果。" : "所选任务涉及的模型提供方均已通过测试。"; render(); }
  function quickExpListHtml(s, kinds) {
    return `<div class="model-exp"><ul>${kinds.map(k => { const t = taskOf(s, k), d = s.drafts.get(k);
      const isOwn = d && fields.some(name => !d.inherited[name]);
      const m = t ? providerFor(t, d) || "未设置" : "未注册";
      const f = t ? rowFallback(t, d) : "";
      return `<li><button type="button" class="model-lk" data-model-open="${esc(k)}">${esc(taskName(k)?.label || k)}</button><span>${esc([m, ...routeBackups(f, m)].join(" → "))}${!routeBackups(f, m).length ? " · 无备用" : ""}${isOwn ? " · 已改" : ""}</span></li>`; }).join("")}</ul></div>`;
  }
  function quickBodyMarkup(s) {
    if (!s.status || !snapshot(s).length) return "";
    const providers = s.status.providers || [];
    const primaryOpts = val => [
      `<option value="__keep__" ${val === "__keep__" ? "selected" : ""}>保持各任务现有主模型不变</option>`,
      `<option value="__inherit__" ${val === "__inherit__" ? "selected" : ""}>跟随上级默认（清除本层覆写）</option>`,
      ...providers.map(p => `<option value="${esc(p.id)}" ${val === p.id ? "selected" : ""}>${esc(providerLabel(p))}</option>`),
    ].join("");
    const fallbackOpts = val => [
      `<option value="__keep__" ${val === "__keep__" ? "selected" : ""}>保持各任务现有备用不变（默认安全）</option>`,
      `<option value="__inherit__" ${val === "__inherit__" ? "selected" : ""}>跟随上级默认（清除本层覆写）</option>`,
      `<option value="__none__" ${val === "__none__" ? "selected" : ""}>不使用备用模型（清空备用）</option>`,
      ...providers.map(p => `<option value="${esc(p.id)}" ${val === p.id ? "selected" : ""}>${esc(providerLabel(p))}</option>`),
    ].join("");
    const cards = taskGroups(s).filter(([, entries]) => entries.some(([kind]) => !coreReply(taskOf(s, kind))))
      .map(([g, entries]) => { const items = entries.filter(([kind]) => !coreReply(taskOf(s, kind))); const kinds = items.map(([kind]) => kind);
      const slot = slotDraftOf(s, g);
      const curMain = kinds.map(k => { const t = taskOf(s, k), d = s.drafts.get(k); return t && d ? providerFor(t, d) : ""; });
      const distinctMain = [...new Set(curMain.filter(Boolean))];
      const sameMain = curMain.length && curMain.every(v => v && v === curMain[0]) ? curMain[0] : "";
      const curFb = kinds.map(k => { const t = taskOf(s, k), d = s.drafts.get(k); return t && d ? rowFallback(t, d) : ""; });
      const nonEmptyFb = curFb.filter(Boolean);
      const distinctFb = [...new Set(nonEmptyFb)];
      const sameFb = nonEmptyFb.length === curFb.length && curFb.every(v => v === curFb[0]) ? curFb[0] : "";
      const allNoFb = nonEmptyFb.length === 0;
      const own = kinds.filter(k => { const d = s.drafts.get(k); return d && fields.some(name => !d.inherited[name]); }).length;
      const routed = kinds.map(k => { const t = taskOf(s, k); return t ? parseRules(t.fields.replacement_rules.value).length : 0; }).reduce((a, b) => a + b, 0);
      const refusal = kinds.filter(k => { const t = taskOf(s, k); return t && t.fields.fallback_on_refusal.value === true; }).length;
      const open = !!s.expOpen[g];
      const mainChanged = slot.provider !== "__keep__";
      const fbChanged = slot.fallback !== "__keep__";
      const collide = !slot.provider.startsWith("__") && slot.fallback === slot.provider;
      const applyLabel = mainChanged && fbChanged ? "应用主备到本组" : mainChanged ? "仅应用主模型" : fbChanged ? "仅应用备用模型" : "应用到本组";
      return `<article class="model-sc" data-quick-card="${esc(g)}">
        <div class="model-sc-tp">
          <div class="model-eb">快速分组指派<span class="st">${own ? `<span class="model-tag a">${own} 项单独设置</span>` : '<span class="model-tag n">默认统一</span>'}</span></div>
          <div class="model-ti">${icon(groupIcon(g))}<b>${esc(g)}</b></div>
          <div class="model-ds">${esc(items.map(([, label]) => label).join("、"))}</div>
          <div class="model-rl"><span>${items.length} 项任务</span><span>替换规则 ${routed} 条</span>${refusal ? `<span>拒答替代 ${refusal} 项</span>` : ""}</div>
        </div>
        <div class="model-sc-bd">
          <div class="model-cur-grid">
            <div class="model-cur-item"><span>当前主路由</span><div class="model-cur${sameMain ? "" : " miss"}" title="${esc(sameMain || (distinctMain.length > 1 ? distinctMain.join("、") : "跟随上级"))}">${esc(sameMain || (distinctMain.length > 1 ? `混合（${distinctMain.length} 个模型）` : "跟随上级"))}</div></div>
            <div class="model-cur-item"><span>当前备用路由</span><div class="model-cur${sameFb ? "" : " miss"}" title="${esc(sameFb || (allNoFb ? "均无备用" : distinctFb.filter(Boolean).join("、") || "混合 / 部分无备用"))}">${esc(sameFb || (allNoFb ? "均无备用" : "混合 / 部分无备用"))}</div></div>
          </div>
          <label class="model-fd"><span class="model-cap">统一指派主模型 <em>选「保持不变」时不动各任务主模型</em></span>
            <select data-model-slot="${esc(g)}" aria-label="${esc(g)} 统一指派主模型" ${s.busy || s.loading || s.denied ? "disabled" : ""}>${primaryOpts(slot.provider)}</select></label>
          <label class="model-fd"><span class="model-cap">统一指派备用模型 <em>默认保持现有备用不变，防止误覆盖精细设置</em></span>
            <select data-model-slot-fallback="${esc(g)}" aria-label="${esc(g)} 统一指派备用模型" ${s.busy || s.loading || s.denied ? "disabled" : ""}>${fallbackOpts(slot.fallback)}</select></label>
          ${collide ? '<div class="model-alert" role="alert">主模型与备用模型不能相同，请调整其中一项。</div>' : ""}
        </div>
        <div class="model-sc-ft"><code>${esc(g)}</code><span class="model-grow"></span>
          <button type="button" class="model-lk" data-model-exp="${esc(g)}" aria-expanded="${open}"><span>${open ? "收起" : "覆盖"} ${items.length} 项${own ? ` · ${own} 项单独设置` : ""}</span><span class="model-exp-chev" aria-hidden="true">▾</span></button>
          <button type="button" class="button small primary" data-model-slot-apply="${esc(g)}" ${s.busy || s.loading || s.denied || (!mainChanged && !fbChanged) || collide ? "disabled" : ""}>${applyLabel}</button></div>
        <div class="model-collapse-shell${open ? " is-open" : ""}" data-model-exp-shell="${esc(g)}"><div class="model-collapse-inner"${open ? "" : ' aria-hidden="true" inert'}>${open ? quickExpListHtml(s, kinds) : ""}</div></div>
      </article>`; }).join("");
    const core = snapshot(s).find(coreReply);
    return `<div class="model-quick-body">${core ? '<p class="model-note">普通对话由 AstrBot 当前会话管理；快速分组指派仅作用于插件任务，对话附加提示请点击「对话回复」在右侧抽屉编辑。</p>' : ""}<div class="model-qgrid">${cards}</div></div>`;
  }
  function quickConfig(s) {
    if (!s.status || !snapshot(s).length) return "";
    return `<section class="model-quick-box${s.quickOpen ? " is-open" : ""}" aria-label="快速分组批量指派">
      <button type="button" class="model-quick-toggle" data-model-quick-toggle aria-expanded="${s.quickOpen}">
        <span class="model-quick-toggle-copy"><b>快速分组指派（批量主备路由）</b><small>按业务分组批量指定主模型或备用模型；备用默认「保持不变」，避免误覆盖已精调任务</small></span>
        <span class="model-quick-toggle-state"><span class="model-quick-state-txt">${s.quickOpen ? "收起" : "展开批量指派"}</span><span class="model-quick-chev" aria-hidden="true">▾</span></span>
      </button>
      <div class="model-collapse-shell"><div class="model-collapse-inner"${s.quickOpen ? "" : ' aria-hidden="true" inert'}>${s.quickOpen ? quickBodyMarkup(s) : ""}</div></div>
    </section>`; }
  async function applySlot(s, slotId) {
    const gp = taskGroups(s).find(([g]) => g === slotId); if (!gp) return;
    const slot = slotDraftOf(s, slotId);
    const pChoice = slot.provider, fChoice = slot.fallback;
    if (pChoice === "__keep__" && fChoice === "__keep__") return;
    if (!pChoice.startsWith("__") && pChoice === fChoice) {
      s.bad = true; s.notice = "主模型与备用模型不能相同，请调整其中一项。"; render(); return;
    }
    const pObj = !pChoice.startsWith("__") ? s.status.providers.find(p => p.id === pChoice) : null;
    const fObj = !fChoice.startsWith("__") ? s.status.providers.find(p => p.id === fChoice) : null;
    const loaded = loadedProviderIds(s);
    const clearStale = s.clearStaleFallback !== false;
    const kinds = [], skipped = [], clearedStale = [];
    for (const [kind] of gp[1]) {
      const task = taskOf(s, kind), draft = s.drafts.get(kind);
      if (!task || coreReply(task) || !draft) continue;
      if (draft.pending || draft.stale) { skipped.push(`${taskName(kind).label}（存在待核对/冲突草稿）`); continue; }
      let touched = false;
      if (pChoice !== "__keep__") {
        if (pChoice === "__inherit__") {
          const blockedParent = unfollowableParent(s, task);
          if (blockedParent) {
            skipped.push(`${taskName(kind).label}（${blockedParent.inherited_value ? "上级主模型不可用" : "上级主模型为空"}）`);
          } else {
            draft.inherited.provider = true; delete draft.chosen.provider; touched = true;
          }
        } else if (!providerSupportsTask(task, pObj)) {
          skipped.push(`${taskName(kind).label}（主模型能力不符）`);
        } else {
          draft.inherited.provider = false; draft.values.provider = pChoice; touched = true;
          if (fChoice === "__keep__" && clearStale) {
            const curFbList = fallbackList(rowFallback(task, draft));
            const nextFbList = curFbList.filter(id => loaded.has(id) && id !== pChoice);
            if (nextFbList.length !== curFbList.length) {
              draft.inherited.fallback = false; draft.values.fallback = fallbackText(nextFbList);
              if (task.fields.fallback?.cleared || task.fields.fallback?.replaced) draft.chosen.fallback = true;
              clearedStale.push(taskName(kind).label);
            }
          }
        }
      }
      if (fChoice !== "__keep__") {
        if (fChoice === "__inherit__") {
          draft.inherited.fallback = true; delete draft.chosen.fallback; touched = true;
        } else if (fChoice === "__none__") {
          draft.inherited.fallback = false; draft.values.fallback = "";
          if (task.fields.fallback?.cleared || task.fields.fallback?.replaced) draft.chosen.fallback = true;
          touched = true;
        } else if (!providerSupportsTask(task, fObj)) {
          skipped.push(`${taskName(kind).label}（备用模型能力不符）`);
        } else {
          const nextPrimary = providerFor(task, draft);
          if (nextPrimary && nextPrimary === fChoice) {
            skipped.push(`${taskName(kind).label}（备用与主模型 ${nextPrimary} 相同）`);
          } else {
            draft.inherited.fallback = false; draft.values.fallback = fChoice;
            if (task.fields.fallback?.cleared || task.fields.fallback?.replaced) draft.chosen.fallback = true;
            touched = true;
          }
        }
      }
      if (touched) {
        draft.touched = true;
        fitLimit(s, task, draft);
        if (dirty(task, draft)) kinds.push(kind);
      }
    }
    if (!kinds.length) {
      s.bad = skipped.length > 0;
      s.notice = skipped.length
        ? `没有任务可应用；已跳过 ${skipped.length} 项：${skipped.join("、")}。`
        : `「${slotId}」组内所有任务已与所选路由一致，无需保存。`;
      render(); return;
    }
    s.notice = `正在批量更新「${slotId}」组中 ${kinds.length} 项任务…`; render();
    await saveTasks(s, kinds);
    if (!s.bad) s.slotDraft[slotId] = { provider: "__keep__", fallback: "__keep__" };
    if (clearedStale.length) {
      s.notice = `${s.notice} 已同步清理 ${clearedStale.length} 项失效或冲突备用（${clearedStale.join("、")}）。`;
    }
    if (skipped.length) {
      s.notice = `${s.notice} 已跳过 ${skipped.length} 项：${skipped.join("、")}。`;
    }
    render();
  }
  /* ---------- replacement policy (keyword / time-window rules, refusal retry) ---------- */
  /* Rules live in one JSON string per task; the gateway's replacement_rules.build_rules
     reads the same keys, so the editor round-trips them verbatim. */
  const RULE_SEED = { id: "rule-1", provider_id: "", model: "", priority: 0, keywords: [], match_mode: "contains", keyword_logic: "any", case_sensitive: false, enabled: true };
  const MATCH_MODES = [["contains", "包含"], ["exact", "精确"], ["regex", "正则"]];
  const LOGICS = [["any", "任一"], ["all", "全部"]];
  const DAY_SCOPES = [
    ["all", "每天（不区分节假日）"],
    ["workdays_only", "仅工作日（含调休上班日）"],
    ["holidays_only", "仅节假日与周末"],
  ];
  const DAY_SCOPE_SHORT = {
    all: "每天",
    workdays_only: "仅工作日",
    holidays_only: "仅节假日/周末",
  };
  const HOLIDAY_COUNTRIES = [
    ["CN", "中国法定节假日与调休"],
    ["WEEKEND_ONLY", "仅按周六日"],
  ];
  const WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
  const DEFAULT_WINDOW = "09:00-12:00\n14:00-18:00";
  const ruleDayScope = rule => {
    const tw = rule?.time_window && typeof rule.time_window === "object" ? rule.time_window : null;
    const raw = tw ? (tw.day_scope ?? rule.day_scope) : rule?.day_scope;
    if (DAY_SCOPE_SHORT[raw]) return raw;
    if (tw?.workdays_only === true) return "workdays_only";
    return "all";
  };
  const ruleHolidayCountry = rule => {
    const raw = rule?.time_window && typeof rule.time_window === "object"
      ? (rule.time_window.holiday_country ?? rule.holiday_country)
      : rule?.holiday_country;
    return raw === "WEEKEND_ONLY" ? "WEEKEND_ONLY" : "CN";
  };
  const parseMinuteOfDay = text => {
    if (!timeValid(String(text || ""))) return null;
    const [h, m] = String(text).split(":").map(Number);
    return h * 60 + m;
  };
  function localTimeParts(date, timeZone) {
    try {
      const parts = new Intl.DateTimeFormat("en-US", {
        timeZone: timeZone || "Asia/Shanghai",
        hour12: false,
        weekday: "short",
        hour: "2-digit",
        minute: "2-digit",
      }).formatToParts(date);
      const map = Object.fromEntries(parts.map(p => [p.type, p.value]));
      const wdMap = { Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6 };
      const hour = Number(map.hour) % 24;
      const minute = Number(map.minute) || 0;
      return { weekday: wdMap[map.weekday] ?? ((date.getDay() + 6) % 7), minuteOfDay: hour * 60 + minute };
    } catch {
      return { weekday: (date.getDay() + 6) % 7, minuteOfDay: date.getHours() * 60 + date.getMinutes() };
    }
  }
  function matchesDayScope(dayScope, holidayCountry, weekday, cal, shiftedPrevDay) {
    if (dayScope === "all") return true;
    if (holidayCountry === "CN" && cal && !shiftedPrevDay) {
      if (dayScope === "workdays_only" && typeof cal.is_cn_workday === "boolean") return cal.is_cn_workday;
      if (dayScope === "holidays_only" && typeof cal.is_cn_holiday === "boolean") return cal.is_cn_holiday;
    }
    const isWeekend = weekday >= 5;
    return dayScope === "workdays_only" ? !isWeekend : isWeekend;
  }
  function replacementApplies(scope, kind) {
    return scope === "all" || scope === (kind === "conversation.reply" ? "conversation" : "plugin");
  }
  function hasRoutingDraft(task, draft) {
    if (!draft) return false;
    const patch = patchFor(task, draft);
    return ["replacement_rules", "replacement_scope"].some(
      field => Object.hasOwn(patch.changes, field) || patch.reset.includes(field));
  }
  function evaluateActiveRule(s, task) {
    if (!task) return null;
    const draft = s.drafts.get(task.kind);
    const scope = draft ? effective(task, draft, "replacement_scope") : task.fields.replacement_scope?.value;
    if (!replacementApplies(scope || "all", task.kind)) return null;
    if (!hasRoutingDraft(task, draft) && Object.hasOwn(task, "active_rule")) {
      return task.active_rule || null;
    }
    const rules = ruleOf(s, task.kind);
    if (!rules.length) return null;
    const cal = s.status?.calendar_context || null;
    const now = cal?.evaluated_at ? new Date(cal.evaluated_at) : new Date();
    if (Number.isNaN(now.getTime())) return null;
    const ordered = rules.map((rule, order) => ({ rule, order }))
      .sort((a, b) => ((Number.isInteger(b.rule.priority) ? b.rule.priority : 0)
        - (Number.isInteger(a.rule.priority) ? a.rule.priority : 0)) || (a.order - b.order));
    for (const { rule } of ordered) {
      if (rule.enabled === false || !rule.provider_id) continue;
      if (Array.isArray(rule.keywords) && rule.keywords.length > 0) continue;
      const dayScope = ruleDayScope(rule);
      const holidayCountry = ruleHolidayCountry(rule);
      const tw = rule.time_window && typeof rule.time_window === "object" ? rule.time_window : null;
      if (!tw && dayScope === "all") continue;
      const tz = tw?.timezone || rule.timezone || "Asia/Shanghai";
      const { weekday, minuteOfDay } = localTimeParts(now, tz);
      const weekdays = Array.isArray(tw?.weekdays) && tw.weekdays.length ? tw.weekdays : [0, 1, 2, 3, 4, 5, 6];
      const start = tw ? parseMinuteOfDay(tw.start) : null;
      const end = tw ? parseMinuteOfDay(tw.end) : null;
      let hit = false;
      if (start === null || end === null) {
        hit = dayScope !== "all" ? matchesDayScope(dayScope, holidayCountry, weekday, cal, false) : false;
      } else if (start < end) {
        const inRange = minuteOfDay >= start && minuteOfDay < end;
        hit = inRange && (dayScope !== "all" ? matchesDayScope(dayScope, holidayCountry, weekday, cal, false) : weekdays.includes(weekday));
      } else if (start > end) {
        if (minuteOfDay >= start) {
          hit = dayScope !== "all" ? matchesDayScope(dayScope, holidayCountry, weekday, cal, false) : weekdays.includes(weekday);
        } else if (minuteOfDay < end) {
          const prevDay = (weekday + 6) % 7;
          hit = dayScope !== "all" ? matchesDayScope(dayScope, holidayCountry, prevDay, cal, true) : weekdays.includes(prevDay);
        }
      }
      if (hit) {
        return {
          rule_id: String(rule.id || ""),
          provider_id: String(rule.provider_id),
          model: String(rule.model || ""),
          day_scope: dayScope,
          holiday_country: holidayCountry,
          reason: "time",
        };
      }
    }
    return null;
  }
  const refusalTerms = text => { const seen = new Set();
    return String(text || "").replace(/\r\n?/g, "\n").split(/[\n;；]+/).map(term => term.trim()).filter(term => {
      const key = term.toLocaleLowerCase(); if (!key || seen.has(key)) return false; seen.add(key); return true; }); };
  const ruleMode = rule => MATCH_MODES.some(([id]) => id === rule.match_mode) ? rule.match_mode : "contains";
  const ruleKeywordText = rule => Array.isArray(rule.keywords) ? rule.keywords.join("，") : "";
  function parseRules(text) { if (typeof text !== "string" || !text.trim()) return [];
    try { const parsed = JSON.parse(text); const list = Array.isArray(parsed) ? parsed : parsed && typeof parsed === "object" ? [parsed] : [];
      return list.filter(item => item && typeof item === "object" && !Array.isArray(item)); }
    catch { return []; } }
  const serializeRules = rules => JSON.stringify(rules, null, 2);
  const keywordChips = text => String(text || "").split(/[,，;；\n]+/).map(word => word.trim()).filter(Boolean);
  function parseWindows(text) { const cells = new Set();
    String(text || "").split(/[\n,;，；]+/).map(part => part.trim()).filter(Boolean).forEach(part => {
      const match = part.match(/^(\d{1,2}):(\d{2})\s*[-–~至]\s*(\d{1,2}):(\d{2})$/); if (!match) return;
      let start = Number(match[1]), end = Number(match[3]);
      if (!Number.isInteger(start) || !Number.isInteger(end) || start > 23 || end > 24) return;
      if (end <= start) end += 24;
      for (let hour = start; hour < end; hour++) cells.add(hour % 24); });
    return cells; }
  function formatWindows(cells) { if (!cells.size) return "";
    const hours = [...cells].sort((a, b) => a - b), spans = [];
    let start = hours[0], previous = hours[0];
    for (let index = 1; index <= hours.length; index++) { const current = hours[index];
      if (current === previous + 1) { previous = current; continue; }
      spans.push(String(start).padStart(2, "0") + ":00-" + String((previous + 1) % 24).padStart(2, "0") + ":00");
      start = previous = current; }
    if (spans.length === 1 && spans[0] === "00:00-00:00") return "00:00-12:00\n12:00-00:00";
    return spans.join("\n"); }
  const peakWindows = peak => parseWindows(peak.windows);
  const timeValid = value => /^\d{2}:\d{2}$/.test(value) && Number(value.slice(0, 2)) < 24 && Number(value.slice(3)) < 60;
  const peakSegments = text => String(text || "").split(/\n+/).map(span => span.trim()).filter(Boolean)
    .map(span => span.split("-")).filter(parts => parts.length === 2 && parts.every(timeValid) && parts[0] !== parts[1]);
  const ruleOf = (s, kind) => { const task = taskOf(s, kind); if (!task || !s.drafts.has(kind)) return [];
    const draft = s.drafts.get(kind);
    return parseRules(draft.inherited.replacement_rules ? task.fields.replacement_rules.inherited_value : draft.values.replacement_rules); };
  const dayLabel = days => Array.isArray(days) && days.length === 7 ? "每天"
    : Array.isArray(days) && days.length ? days.map(day => WEEKDAYS[day] || day).join(" ") : "每天";
  function timeText(rule) { const window = rule.time_window; if (!window || typeof window !== "object") return "";
    return `${window.start || ""}-${window.end || ""}`; }
  /* ---------- replacement policy: markup ---------- */
  /* The policy pane always has an active task: the explicit pick, else the first.
     对话回复也在列表里：纯时段规则由宿主在核心管线按轮临时切换 Provider。 */
  const policyTask = s => snapshot(s).find(task => task.kind === s.pol)
    || snapshot(s)[0] || null;
  function ruleCard(s, task, rule, index, activeHit = null) {
    const info = taskName(task.kind), draft = s.drafts.get(task.kind), locked = s.loading || s.busy || s.denied || draft?.pending;
    const providers = available(s, task), picked = typeof rule.provider_id === "string" ? rule.provider_id : "";
    const extra = providers.some(provider => provider.id === picked) ? "" : picked ? `<option value="${esc(picked)}" selected>${esc(picked)} · 当前不可用</option>` : "";
    const window = rule.time_window && typeof rule.time_window === "object" ? rule.time_window : null;
    const dayScope = ruleDayScope(rule), holidayCountry = ruleHolidayCountry(rule);
    const isHit = Boolean(activeHit && rule.enabled !== false && activeHit.rule_id === rule.id);
    const ref = `${esc(task.kind)}:${index}`;
    return `<li class="model-kw${rule.enabled === false ? " off" : ""}${isHit ? " is-hit" : ""}" data-rule-card="${ref}">
      <div class="model-kwh">
        <span class="model-ix">#${index + 1}</span>
        <input class="model-kn" value="${esc(rule.id || "")}" data-rule-id="${ref}" aria-label="规则名" ${locked ? "disabled" : ""}>
        ${isHit ? `<span class="model-tag g model-rule-hit-badge" data-rule-active-badge="${ref}">● 当前生效</span>` : ""}
        <label class="model-switch sm"><input type="checkbox" data-rule-enabled="${ref}" ${rule.enabled === false ? "" : "checked"} ${locked ? "disabled" : ""}><i></i></label>
        <button type="button" class="button small danger" data-rule-del="${ref}" ${locked ? "disabled" : ""}>删除</button>
      </div>
      <div class="model-kwc">
        <span class="model-cap">关键词</span>
        <textarea class="model-kk" rows="1" data-rule-keywords="${ref}" placeholder="写代码，代码报错（逗号或换行分隔）" ${locked ? "disabled" : ""}>${esc(ruleKeywordText(rule))}</textarea>
        <span class="model-arw">→</span>
        <select data-rule-provider="${ref}" aria-label="规则目标模型提供方" ${locked ? "disabled" : ""}><option value="">未选择 · 规则不生效</option>${providers.map(provider => `<option value="${esc(provider.id)}" ${provider.id === picked ? "selected" : ""}>${esc(provider.id)}</option>`).join("")}${extra}</select>
      </div>
      <div class="model-kwc">
        <span class="model-cap">匹配</span>
        <select data-rule-match="${ref}" aria-label="匹配方式" ${locked ? "disabled" : ""}>${MATCH_MODES.map(([id, label]) => `<option value="${id}" ${ruleMode(rule) === id ? "selected" : ""}>${label}</option>`).join("")}</select>
        <span class="model-cap">条件</span>
        <select data-rule-logic="${ref}" aria-label="条件" ${locked ? "disabled" : ""}>${LOGICS.map(([id, label]) => `<option value="${id}" ${(rule.keyword_logic === "all" ? "all" : "any") === id ? "selected" : ""}>${label}</option>`).join("")}</select>
        <span class="model-cap">优先级</span>
        <input class="model-num" type="number" step="1" data-rule-priority="${ref}" value="${esc(Number.isInteger(rule.priority) ? rule.priority : 0)}" ${locked ? "disabled" : ""}>
        <span class="model-cap">模型覆盖</span>
        <input class="model-mo" data-rule-model="${ref}" value="${esc(rule.model || "")}" placeholder="${esc(picked && providers.find(provider => provider.id === picked)?.supports_model_override ? "该模型提供方支持覆盖" : "留空沿用默认")}" ${locked ? "disabled" : ""}>
      </div>
      <div class="model-rule-time">
        <div class="model-rule-time-head">
          <label class="model-cap"><input type="checkbox" data-rule-window="${ref}" ${window ? "checked" : ""} ${locked ? "disabled" : ""}> 限定生效时段</label>
          <div class="model-rule-day-controls">
            <span class="model-cap">日期范围</span>
            <select data-rule-day-scope="${ref}" aria-label="规则生效日期范围" ${locked ? "disabled" : ""}>${DAY_SCOPES.map(([id, label]) => `<option value="${id}" ${dayScope === id ? "selected" : ""}>${label}</option>`).join("")}</select>
            ${dayScope !== "all" ? `<select data-rule-holiday-country="${ref}" aria-label="节假日日历口径" ${locked ? "disabled" : ""}>${HOLIDAY_COUNTRIES.map(([id, label]) => `<option value="${id}" ${holidayCountry === id ? "selected" : ""}>${label}</option>`).join("")}</select>` : ""}
          </div>
        </div>
        ${window ? `<div class="model-band" role="img" aria-label="${esc(timeText(rule))}">${Array.from({ length: 24 }, (_, hour) =>
          `<span class="model-band-cell${parseWindows(timeText(rule)).has(hour) ? " on" : ""}${hour % 3 === 0 ? " tick" : ""}" data-hour="${String(hour).padStart(2, "0")}" title="${hour}:00">${hour % 3 === 0 ? hour : ""}</span>`).join("")}</div>
        <div class="model-kwc">
          <span class="model-cap">开始</span><input class="model-num" data-rule-start="${ref}" value="${esc(window.start || "")}" maxlength="5" placeholder="09:00" ${locked ? "disabled" : ""}>
          <span class="model-cap">结束</span><input class="model-num" data-rule-end="${ref}" value="${esc(window.end || "")}" maxlength="5" placeholder="18:00" ${locked ? "disabled" : ""}>
          <span class="model-cap">时区</span><input class="model-mo" data-rule-zone="${ref}" value="${esc(window.timezone || "Asia/Shanghai")}" ${locked ? "disabled" : ""}>
        </div>
        <p class="model-note">${dayScope !== "all" ? `${esc(DAY_SCOPE_SHORT[dayScope])}（${holidayCountry === "WEEKEND_ONLY" ? "仅按周六日" : "中国法定节假日与调休"}）` : esc(dayLabel(window.weekdays))} · 未选关键词时整段生效</p>` : (dayScope !== "all" ? `<p class="model-note">整天按日期范围生效：${esc(DAY_SCOPE_SHORT[dayScope])}（${holidayCountry === "WEEKEND_ONLY" ? "仅按周六日" : "中国法定节假日与调休"}）</p>` : ``)}
      </div>
      ${Array.isArray(rule.keywords) && rule.keywords.length ? `<div class="model-chips">${rule.keywords.map(word => `<span class="model-kchip">${esc(word)}</span>`).join("")}</div>` : ""}
      <p class="model-rule-src">${esc(info.label)} · ${esc(task.kind)}</p></li>`; }
  function policyTaskOptions(s, picked) { return snapshot(s).map(task => {
    const info = taskName(task.kind), count = ruleOf(s, task.kind).length;
    return `<option value="${esc(task.kind)}" ${task.kind === picked?.kind ? "selected" : ""}>${esc(info.label)} · ${esc(task.kind)}${count ? ` · ${count} 条规则` : ""}</option>`;
  }).join(""); }
  function keywordPolicy(s) { const task = policyTask(s); if (!task) return '<p class="model-empty">当前没有可用的模型任务。</p>';
    const draft = s.drafts.get(task.kind), locked = s.loading || s.busy || s.denied || draft?.pending;
    const rules = ruleOf(s, task.kind), custom = !draft.inherited.replacement_rules;
    const inherited = task.fields.replacement_rules.inherited_value || "[]";
    const savedSource = configSource(task.fields.replacement_rules.source);
    const activeHit = evaluateActiveRule(s, task);
    return `<article class="model-pol-card"><header class="model-rule-title"><div><h3>关键词替换规则</h3>
        <p class="model-note">命中时使用目标模型提供方；支持结合时段与节假日/调休工作日范围。</p></div>
        <div class="model-rule-actions"><button type="button" class="button small" data-rule-add ${locked ? "disabled" : ""}>+ 新增规则</button></div></header>
      <ul class="model-rules">${rules.length ? rules.map((rule, index) => ruleCard(s, task, rule, index, activeHit)).join("") : '<li class="model-empty">这项任务还没有替换规则。</li>'}</ul>
      <p class="model-note">已保存规则来自${esc(savedSource)} · 上级默认规则 ${parseRules(inherited).length} 条 · 当前任务 ${rules.length} 条 · ${custom ? "单独设置" : "跟随上级"}</p>
      <details class="model-rule-json" data-collapsible-id="${esc(`models.rule-json:${task.kind}`)}"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr(`models.rule-json:${task.kind}`, false) : ""}><summary>JSON 源码</summary>
        <textarea rows="7" spellcheck="false" data-model-pol-json ${locked ? "disabled" : ""}>${esc(serializeRules(rules))}</textarea>
        <p class="model-note">失焦后提交；格式错误时保留原值。</p></details></article>`; }
  function peakPolicy(s) { const task = policyTask(s); if (!task) return '<p class="model-empty">当前没有可用的模型任务。</p>';
    const draft = s.drafts.get(task.kind), locked = s.loading || s.busy || s.denied || draft?.pending;
    const rules = ruleOf(s, task.kind), windows = rules.filter(rule => !ruleKeywordText(rule) && (rule.time_window || ruleDayScope(rule) !== "all"));
    const saved = parseRules(task.fields.replacement_rules.value)
      .filter(rule => !ruleKeywordText(rule) && (rule.time_window || ruleDayScope(rule) !== "all") && rule.enabled !== false);
    const providers = available(s, task), alternative = s.peak.provider;
    const peakDayScope = DAY_SCOPE_SHORT[s.peak.day_scope] ? s.peak.day_scope : (s.peak.workdaysOnly ? "workdays_only" : "all");
    const peakHolidayCountry = s.peak.holiday_country === "WEEKEND_ONLY" ? "WEEKEND_ONLY" : "CN";
    const activeHit = evaluateActiveRule(s, task);
    const extra = providers.some(provider => provider.id === alternative) ? "" : alternative ? `<option value="${esc(alternative)}" selected>${esc(alternative)} · 当前不可用</option>` : "";
    return `<article class="model-pol-card">
      <div class="model-phead"><div class="model-grow"><h3>高价时段替代</h3>
        <p class="model-note">${esc(configSource(task.fields.replacement_rules.source))}已启用 ${saved.length} 条纯时段规则</p></div>
        <div class="model-st2">${windows.some(rule => rule.enabled !== false) ? `<button type="button" class="button small" data-peak-pause ${locked ? "disabled" : ""}>暂停时段规则</button>` : ""}
          <label class="model-switch"><input type="checkbox" data-peak-switch ${s.peak.on ? "checked" : ""} ${locked ? "disabled" : ""} aria-label="显示时段规则编辑器"><i></i></label></div></div>
      ${s.peak.on ? `<div class="model-pol-body">
        <label class="model-fd"><span class="model-cap">高价时段替代模型提供方 <em>时段内整体改走这里</em></span>
          <select data-peak-provider ${locked ? "disabled" : ""}><option value="">请选择替代模型提供方</option>${providers.map(provider => `<option value="${esc(provider.id)}" ${provider.id === alternative ? "selected" : ""}>${esc(provider.id)}</option>`).join("")}${extra}</select></label>
        <div class="model-fd"><span class="model-cap">日期范围 <em>支持自动识别中国法定节假日与周末调休上班日</em></span>
          <div class="model-peak-scope-row">
            <div class="model-seg model-day-scope-seg" role="group" aria-label="高价时段生效日期范围">${[["all", "每天"], ["workdays_only", "仅工作日（含调休）"], ["holidays_only", "仅节假日与周末"]].map(([id, label]) =>
              `<button type="button" data-peak-day-scope="${id}" aria-pressed="${peakDayScope === id}" class="${peakDayScope === id ? "on" : ""}" ${locked ? "disabled" : ""}>${label}</button>`).join("")}</div>
            ${peakDayScope !== "all" ? `<select class="model-peak-country" data-peak-holiday-country aria-label="节假日日历口径" ${locked ? "disabled" : ""}>${HOLIDAY_COUNTRIES.map(([id, label]) => `<option value="${id}" ${peakHolidayCountry === id ? "selected" : ""}>${label}</option>`).join("")}</select>` : ""}
          </div></div>
        <div class="model-fd"><span class="model-cap">高价时段 <em>点击格子切换 · 每行一个区间 · 支持跨午夜</em></span>
          <div class="model-band" data-peak-band>${Array.from({ length: 24 }, (_, hour) => {
            const on = peakWindows(s.peak).has(hour);
            return `<button type="button" class="model-band-cell${on ? " on" : ""}${hour % 3 === 0 ? " tick" : ""}" data-peak-hour="${hour}" data-hour="${String(hour).padStart(2, "0")}" title="${hour}:00" aria-label="${hour}:00–${(hour + 1) % 24}:00" aria-pressed="${on}" ${locked ? "disabled" : ""}>${hour % 3 === 0 ? hour : ""}</button>`; }).join("")}</div>
          <div class="model-hrs">${Array.from({ length: 24 }, (_, hour) => `<span>${hour % 3 === 0 ? hour : ""}</span>`).join("")}</div>
          <div class="model-hrl">
            <span class="lg"><i class="hi"></i>高价时段</span><span class="lg"><i class="lo"></i>默认路由</span>
            <span class="model-grow"></span>
            <button type="button" class="button small" data-peak-preset ${locked ? "disabled" : ""}>默认 09–12 / 14–18</button>
            <button type="button" class="button small" data-peak-clear ${locked ? "disabled" : ""}>清空时段</button></div>
        </div>
        <div class="model-kwc">
          <span class="model-cap">开始</span><input class="model-num" data-peak-start value="${esc(s.peak.start)}" maxlength="5" placeholder="09:00" ${locked ? "disabled" : ""}>
          <span class="model-cap">结束</span><input class="model-num" data-peak-end value="${esc(s.peak.end)}" maxlength="5" placeholder="18:00" ${locked ? "disabled" : ""}>
          <span class="model-grow"></span>
          <button type="button" class="button small primary" data-peak-apply ${locked ? "disabled" : ""}>写入这项任务的时段规则</button></div>
        <div class="model-runstat">
          <div class="rs"><span>当前选择</span><b>${esc(s.peak.windows.replaceAll(String.fromCharCode(10), " · ") || "无")} · ${esc(DAY_SCOPE_SHORT[peakDayScope])}</b></div>
          <div class="rs"><span>已配置时段规则</span><b>${windows.length} 条</b></div>
          <div class="rs"><span>当前命中状态</span><b>${activeHit ? `命中 ${esc(activeHit.rule_id)} → ${esc(activeHit.provider_id)}` : "当前走默认主路由"}</b></div>
        </div></div>` : ""}
      </article>`; }
  function refusalPolicy(s) { const task = policyTask(s); if (!task) return '<p class="model-empty">当前没有可用的模型任务。</p>';
    const draft = s.drafts.get(task.kind), locked = s.loading || s.busy || s.denied || draft?.pending;
    const on = draft.inherited.fallback_on_refusal ? !!task.fields.fallback_on_refusal.inherited_value : !!draft.values.fallback_on_refusal;
    const fallback = effective(task, draft, "fallback"), providers = available(s, task);
    const termsText = effective(task, draft, "refusal_terms") || "", terms = refusalTerms(termsText);
    return `<article class="model-pol-card">
      <div class="model-phead"><div class="model-grow"><span class="model-eb">安全兜底</span><h3>拒答替代</h3></div>
        <div class="model-st2"><span class="model-tag ${on ? (fallback ? "g" : "a") : "n"}">${on ? (fallback ? "已启用" : "已开启 · 没有备用链路") : "未启用"}</span>
          <label class="model-switch"><input type="checkbox" data-refusal-switch ${on ? "checked" : ""} ${locked ? "disabled" : ""}><i></i></label></div></div>
      ${on ? `<div class="model-pol-body"><div class="model-rf2">
        ${supportsFallbackChain(s) ? `<div class="model-fd model-refusal-provider"><label class="model-cap" for="refusal-fallback-add">拒答备用模型</label>
          ${fallbackEditor({scope:"refusal:" + task.kind, value:fallback, providers, primary:providerFor(task, draft), disabled:locked, id:"refusal-fallback-add"})}</div>`
          : `<label class="model-fd model-refusal-provider"><span class="model-cap">拒答替代模型</span>
          <select data-refusal-provider aria-label="拒答替代模型" ${locked ? "disabled" : ""}><option value="">不使用备用模型</option>${providers.map(provider => `<option value="${esc(provider.id)}" ${provider.id === fallback ? "selected" : ""}>${esc(providerLabel(provider))}</option>`).join("")}${fallback && !providers.some(provider => provider.id === fallback) ? `<option value="${esc(fallback)}" selected>${esc(fallback)} · 当前不可用</option>` : ""}</select></label>`}
        <label class="model-fd"><span class="model-cap">拒答匹配词 <em>每行或用分号分隔</em></span>
          <textarea rows="6" maxlength="4096" spellcheck="false" data-refusal-terms ${locked ? "disabled" : ""}>${esc(termsText)}</textarea></label>
        <div class="model-fd"><span class="model-cap">已识别 <b data-refusal-count>${terms.length}</b> 条</span>
          <div class="model-rfchips" data-refusal-chips>${terms.map(term => `<span class="model-kchip">${esc(term)}</span>`).join("")}</div></div>
      </div></div>` : ""}
      <div class="model-policy-foot">命中后按本任务的备用模型顺序重试</div></article>`; }
  function normalizePolicyMode(s, task = policyTask(s)) {
    if (task && coreReply(task) && s.pm === "refuse") s.pm = "kw";
    return s.pm;
  }
  function syncPolicySaveButton(s, kind) {
    if (!root || !s || !kind) return;
    const task = taskOf(s, kind), draft = s.drafts.get(kind);
    if (!task || !draft) return;
    const save = [...root.querySelectorAll("[data-policy-save]")].find(button => button.dataset.policySave === kind);
    if (save) save.disabled = s.busy || s.loading || s.denied || draft.stale || draft.pending || !dirty(task, draft);
  }
  function effectiveRoutingOverview(s) {
    const tasks = snapshot(s);
    if (!tasks.length) return "";
    let totalRules = 0, enabledRules = 0, enabledTasks = 0;
    const activeHits = [];
    let firstRuleKind = "";
    for (const task of tasks) {
      const rules = ruleOf(s, task.kind);
      if (!rules.length) continue;
      if (!firstRuleKind) firstRuleKind = task.kind;
      totalRules += rules.length;
      const enabledInTask = rules.filter(rule => rule.enabled !== false).length;
      enabledRules += enabledInTask;
      if (enabledInTask > 0) enabledTasks += 1;
      const hit = evaluateActiveRule(s, task);
      if (hit) activeHits.push({ task, hit });
    }
    if (!totalRules) return "";
    const pausedRules = totalRules - enabledRules;
    const locked = s.busy || s.loading || s.denied;
    const targetKind = activeHits[0]?.task?.kind || firstRuleKind || tasks[0]?.kind || "";
    const snapshotCount = Array.isArray(s.pausedRuleSnapshot) ? s.pausedRuleSnapshot.length : 0;
    let tone = "is-standby", tagTone = "n", tagLabel = "替换规则待命", headline = "", detail = "";
    if (activeHits.length > 0) {
      tone = "is-active";
      tagTone = "g";
      tagLabel = "替换规则生效中";
      const first = activeHits[0];
      const firstInfo = taskName(first.task.kind);
      const modelSuffix = first.hit.model && !coreReply(first.task) ? ` (${first.hit.model})` : "";
      headline = activeHits.length === 1
        ? `当前命中「${first.hit.rule_id || "替换规则"}」：${firstInfo.label} → ${first.hit.provider_id}${modelSuffix}`
        : `当前共 ${activeHits.length} 项任务命中替换规则（如 ${firstInfo.label} → ${first.hit.provider_id}${modelSuffix}）`;
      detail = `共 ${totalRules} 条规则（${enabledRules} 条已启用${pausedRules ? ` · ${pausedRules} 条已暂停` : ""}）· 临时不想走替换规则时可一键全部暂停。`;
    } else if (enabledRules > 0) {
      headline = "当前未命中时段替换规则，全部任务沿用默认模型路由";
      detail = `已启用 ${enabledRules} / ${totalRules} 条替换规则（覆盖 ${enabledTasks} 项任务），命中关键词或时段时自动切模。`;
    } else {
      tone = "is-paused";
      tagTone = "a";
      tagLabel = "替换规则已暂停";
      headline = `全部 ${totalRules} 条替换规则已暂停，所有任务按默认模型路由运行`;
      detail = snapshotCount
        ? `可一键恢复刚才暂停的 ${snapshotCount} 条规则，或前往策略页逐条开启。`
        : "需要时可一键恢复全部规则，或前往策略页逐条开启。";
    }
    const toggleBtn = enabledRules > 0
      ? `<button type="button" class="button small" data-model-rules-pause-all ${locked ? "disabled" : ""}>${s.busy ? "处理中…" : "一键暂停全部替换"}</button>`
      : `<button type="button" class="button small primary" data-model-rules-resume-all ${locked ? "disabled" : ""}>${s.busy ? "恢复中…" : "一键恢复替换规则"}</button>`;
    const manageBtn = s.sub !== "pol"
      ? `<button type="button" class="button small" data-model-open-pol="${esc(targetKind)}" ${locked ? "disabled" : ""}>管理策略 ›</button>`
      : "";
    return `<section class="model-routing-overview ${tone}" data-model-routing-overview role="status" aria-live="polite" aria-label="替换规则总览">
      <div class="model-routing-overview-copy">
        <div class="model-routing-overview-head">
          <span class="model-tag ${tagTone}">${tagLabel}</span>
          <strong>${esc(headline)}</strong>
        </div>
        <p>${esc(detail)}</p>
      </div>
      <div class="model-routing-overview-actions">${toggleBtn}${manageBtn}</div>
    </section>`;
  }
  async function toggleAllReplacementRules(s, pause) {
    if (!s || s.busy || s.loading || s.denied) return;
    const touchedKinds = [], captured = [];
    let changedCount = 0;
    const restoreTargets = !pause && Array.isArray(s.pausedRuleSnapshot) && s.pausedRuleSnapshot.length
      ? s.pausedRuleSnapshot : null;
    for (const task of snapshot(s)) {
      const draft = s.drafts.get(task.kind);
      if (!draft || draft.pending || draft.stale) continue;
      const rules = ruleOf(s, task.kind).map(rule => ({ ...rule }));
      if (!rules.length) continue;
      let taskChanged = false;
      rules.forEach((rule, index) => {
        if (pause) {
          if (rule.enabled !== false) {
            rule.enabled = false;
            captured.push({ kind: task.kind, index, id: String(rule.id || "") });
            changedCount += 1;
            taskChanged = true;
          }
        } else if (rule.enabled === false) {
          const matched = !restoreTargets || restoreTargets.some(item =>
            item.kind === task.kind && ((item.id && item.id === String(rule.id || "")) || (!item.id && item.index === index)));
          if (matched) {
            rule.enabled = true;
            changedCount += 1;
            taskChanged = true;
          }
        }
      });
      if (taskChanged) {
        draft.values.replacement_rules = serializeRules(rules);
        draft.inherited.replacement_rules = false;
        draft.touched = true;
        touchedKinds.push(task.kind);
      }
    }
    if (!touchedKinds.length) {
      s.bad = false;
      s.notice = pause ? "当前没有正在启用的替换规则。" : "没有需要恢复的替换规则。";
      render();
      return;
    }
    if (pause) s.pausedRuleSnapshot = captured;
    await saveTasks(s, touchedKinds);
    if (!s.bad) {
      if (!pause) s.pausedRuleSnapshot = null;
      s.notice = pause
        ? `已一键暂停 ${changedCount} 条替换规则（涉及 ${touchedKinds.length} 项任务），现已按默认路由运行。`
        : `已恢复 ${changedCount} 条替换规则（涉及 ${touchedKinds.length} 项任务）。`;
      render();
    }
  }
  function replacementPolicy(s) { const task = policyTask(s), draft = task && s.drafts.get(task.kind);
    normalizePolicyMode(s, task);
    const rules = task ? ruleOf(s, task.kind) : [];
    const modes = coreReply(task) ? [["kw", "关键词换模"], ["peak", "高价时段替代"]]
      : [["kw", "关键词换模"], ["peak", "高价时段替代"], ["refuse", "拒答替代"]];
    const scope = task && draft ? effective(task, draft, "replacement_scope") : "all";
    const locked = !task || s.busy || s.loading || s.denied || draft?.pending;
    const scopes = [["plugin", "仅插件调用"], ["conversation", "仅普通对话模型"], ["all", "全部生效"]];
    const panel = s.pm === "peak" ? peakPolicy(s) : s.pm === "refuse" && !coreReply(task) ? refusalPolicy(s) : keywordPolicy(s);
    const status = s.loading || (s.notice && s.notice !== "已读取当前任务配置。") ? notice(s) : "";
    const activeHit = task ? evaluateActiveRule(s, task) : null;
    const cal = s.status?.calendar_context || null;
    const mainRoute = task && draft ? (coreReply(task) ? "AstrBot 当前会话模型" : (providerFor(task, draft) || "未设置")) : "";
    const rulesField = task?.fields.replacement_rules;
    const routeDraft = task && hasRoutingDraft(task, draft);
    const previewLabel = routeDraft ? "草稿试算" : "已保存规则";
    const sourceLabel = rulesField ? configSource(rulesField.source) : "";
    const activeLabel = routeDraft ? "草稿命中规则" : "当前命中规则";
    const defaultLabel = !replacementApplies(scope || "all", task?.kind)
      ? "作用范围未包含此任务"
      : routeDraft ? "草稿未命中时段规则" : "当前未命中时段规则";
    const liveStatusBar = task ? `<div class="model-policy-live" role="status" aria-live="polite">
      ${activeHit
        ? `<span class="model-tag g model-hit-pill" data-active-rule-badge="${esc(task.kind)}">${activeLabel}：${esc(activeHit.rule_id)} → ${esc(activeHit.provider_id)}${activeHit.model && !coreReply(task) ? ` (${esc(activeHit.model)})` : ""}${activeHit.day_scope && activeHit.day_scope !== "all" ? ` · ${esc(DAY_SCOPE_SHORT[activeHit.day_scope] || activeHit.day_scope)}` : ""}</span>`
        : `<span class="model-tag n model-hit-pill" data-active-rule-badge="${esc(task.kind)}">${defaultLabel} · 默认路由（${esc(mainRoute)}）</span>`}
      <span class="model-policy-cal">${previewLabel} · ${s.layer === "window" ? "当前会话" : "角色视图"} · 已保存来源 ${esc(sourceLabel)}</span>
      ${cal ? `<span class="model-policy-cal">今日日历：${esc(cal.local_date)} · ${esc(cal.holiday_label)}</span>` : ""}
    </div>` : "";
    return `<div class="model-subpane model-policy">
      <div class="model-policy-bar">
        <div class="model-seg model-policy-modes" role="group" aria-label="替换策略">${modes.map(([id, label]) =>
          `<button type="button" data-model-pm="${id}" aria-pressed="${s.pm === id}" class="${s.pm === id ? "on" : ""}">${label}</button>`).join("")}</div>
        <label class="model-policy-task"><span>任务</span><select data-model-pol-task aria-label="当前编辑任务" ${s.loading || s.busy ? "disabled" : ""}>${policyTaskOptions(s, task)}</select></label>
        <div class="model-policy-scope-group"><span class="model-policy-scope-label">作用范围</span><div class="model-seg model-policy-scope" role="group" aria-label="替换策略作用范围">${scopes.map(([id, label]) =>
          `<button type="button" data-model-scope="${id}" aria-pressed="${scope === id}" class="${scope === id ? "on" : ""}" ${locked ? "disabled" : ""}>${label}</button>`).join("")}</div></div>
        ${task ? `<div class="model-pol-actions"><button type="button" class="button primary" data-policy-save="${esc(task.kind)}" ${s.busy || s.loading || s.denied || draft.stale || !dirty(task, draft) ? "disabled" : ""}>保存</button>
          <button type="button" class="button" data-policy-discard="${esc(task.kind)}" ${s.busy || s.loading || draft.pending ? "disabled" : ""}>放弃草稿</button></div>` : ""}
      </div>
      ${effectiveRoutingOverview(s)}
      ${liveStatusBar}
      ${status}
      <div class="model-policy-editor">${task ? panel : '<div class="model-empty">当前没有可用的模型任务。</div>'}</div>
    </div>`; }
  function cfgPane(s) {
    const legend = (s.status?.providers || []).map(p => `<span><i style="background:${pillColor(p.id)}"></i><em>${esc(p.id)}</em></span>`).join("");
    const legendBox = (s.status?.providers || []).length
      ? `<section class="model-mlgd-box${s.legendOpen ? " is-open" : ""}"${s.legendOpen ? " open" : ""}><button type="button" class="model-mlgd-toggle" data-model-legend-toggle aria-expanded="${!!s.legendOpen}"><span class="model-mlgd-chev" aria-hidden="true">▸</span><span>模型提供方图例</span><small>${s.status.providers.length} 个 · ${s.legendOpen ? "收起" : "点击展开"}</small></button><div class="model-collapse-shell"><div class="model-collapse-inner"${s.legendOpen ? "" : ' aria-hidden="true" inert'}><div class="model-mlgd legend">${legend}</div></div></div></section>`
      : "";
    const inlineDock = useLiveDom() ? "" : selectionDock(s);
    return `<div class="model-subpane">${globalDefaultsCard(s)}${reasoningPolicyCard(s)}${streamingPolicyCard(s)}${temperatureCard(s)}${groupRepeatModelCard(s)}<section id="modelRuntimeHostWorkspace" class="models-host-runtime-workspace" aria-label="推理回复容错设置"></section>${staleHealthBanner(s)}${effectiveRoutingOverview(s)}<div class="model-kpis">${fnKpis(s)}</div>${!(s.bad || s.denied) ? notice(s) : ""}<div class="model-queue-slot">${queue(s)}</div>${quickConfig(s)}${toolbar(s)}${legendBox}${body(s)}${inlineDock}</div>`; }
  /* ---------- replacement policy: mutations ---------- */
  const ruleTarget = ref => { const [kind, index] = String(ref || "").split(":"); return { kind, index: Number(index) }; };
  /* Every rule edit funnels through here so the JSON the gateway reads stays canonical. */
  function editRules(s, kind, mutate, { defer = false } = {}) { const task = taskOf(s, kind), draft = s.drafts.get(kind);
    if (!task || !draft || draft.pending || s.busy || s.loading) return;
    const rules = ruleOf(s, kind).slice(); if (mutate(rules) === false) return;
    draft.values.replacement_rules = serializeRules(rules); draft.inherited.replacement_rules = false; draft.touched = true;
    s.bad = false; s.notice = `${taskName(kind).label} 的替换规则已改动，保存本任务后生效。`;
    if (defer) { syncPolicySaveButton(s, kind); renderAfterChange(); } else render(); }
  function rulePatch(rule, patch) { Object.assign(rule, patch); }
  function applyRuleWindowField(rule, t, value) {
    if (!rule.time_window || typeof rule.time_window !== "object") {
      rule.time_window = { timezone: "Asia/Shanghai", start: "09:00", end: "18:00", weekdays: [0, 1, 2, 3, 4, 5, 6] };
    }
    if (t.matches("[data-rule-start]")) rule.time_window.start = value;
    else if (t.matches("[data-rule-end]")) rule.time_window.end = value;
    else rule.time_window.timezone = value || "Asia/Shanghai";
  }
  function ruleInput(s, event) { const t = event.target;
    if (t.matches("[data-model-pol-search]")) {
      if (event.isComposing) return;
      if (event.type === "change" && t.value === (s.rule.query || "")) return;
      const selStart = typeof t.selectionStart === "number" ? t.selectionStart : t.value.length;
      const selEnd = typeof t.selectionEnd === "number" ? t.selectionEnd : selStart;
      s.rule.query = t.value; render();
      const next = root.querySelector("[data-model-pol-search]");
      if (next) { next.focus(); try { next.setSelectionRange(selStart, selEnd); } catch {} } return; }
    if (t.matches("[data-model-pol-json]")) { if (event.type !== "change") return; const task = policyTask(s); if (!task) return;
      const parsed = parseRules(t.value);
      try { JSON.parse(t.value || "[]"); } catch { s.bad = true; s.notice = "JSON 解析失败，已保留原有规则。"; renderAfterChange(); return; }
      editRules(s, task.kind, rules => { rules.length = 0; parsed.forEach(rule => rules.push(rule)); }, { defer: true }); return; }
    if (t.matches("[data-peak-provider]")) { if (event.type !== "change") return; s.peak.provider = t.value; render(); return; }
    if (t.matches("[data-peak-holiday-country]")) {
      if (event.type !== "change") return;
      s.peak.holiday_country = t.value === "WEEKEND_ONLY" ? "WEEKEND_ONLY" : "CN";
      s.peak.workdaysOnly = s.peak.day_scope === "workdays_only" && s.peak.holiday_country === "CN";
      render(); return;
    }
    if (t.matches("[data-refusal-provider]")) { if (event.type !== "change") return; const task = policyTask(s), draft = task && s.drafts.get(task.kind);
      if (!task || !draft || draft.pending || s.busy || s.loading || s.denied) return;
      draft.values.fallback = t.value; draft.inherited.fallback = false;
      const adjusted = fitLimit(s, task, draft); draft.touched = true; s.bad = false;
      s.notice = adjusted ? limitNotice(task, draft, adjusted)
        : `${taskName(task.kind).label} 的拒答备用模型已改动，保存本任务后生效。`;
      render(); return; }
    if (t.matches("[data-peak-start]") || t.matches("[data-peak-end]")) { s.peak[t.matches("[data-peak-start]") ? "start" : "end"] = t.value;
      if (timeValid(s.peak.start) && timeValid(s.peak.end) && s.peak.start !== s.peak.end) {
        s.peak.windows = `${s.peak.start}-${s.peak.end}`;
      }
      if (event.type === "change") renderAfterChange(); return; }
    if (t.matches("[data-refusal-terms]")) { const task = policyTask(s), draft = task && s.drafts.get(task.kind);
      if (!task || !draft || draft.pending || s.busy || s.loading || s.denied) return;
      draft.values.refusal_terms = t.value; draft.inherited.refusal_terms = false; draft.touched = true;
      s.bad = false; s.notice = `${taskName(task.kind).label} 的拒答匹配词已改动，保存本任务后生效。`;
      const terms = refusalTerms(t.value), count = root.querySelector("[data-refusal-count]"), chips = root.querySelector("[data-refusal-chips]");
      if (count) count.textContent = String(terms.length);
      if (chips) chips.innerHTML = terms.length ? terms.map(term => `<span class="model-kchip">${esc(term)}</span>`).join("")
        : '<span class="model-empty">未填写词条 · 仍识别模型提供方的明确拒答标记</span>';
      syncPolicySaveButton(s, task.kind);
      if (event.type === "change") renderAfterChange(); return; }
    const idRef = t.dataset.ruleId, kwRef = t.dataset.ruleKeywords, matchRef = t.dataset.ruleMatch, logicRef = t.dataset.ruleLogic,
      prioRef = t.dataset.rulePriority, provRef = t.dataset.ruleProvider, modelRef = t.dataset.ruleModel,
      startRef = t.dataset.ruleStart, endRef = t.dataset.ruleEnd, zoneRef = t.dataset.ruleZone,
      dayScopeRef = t.dataset.ruleDayScope, holidayCountryRef = t.dataset.ruleHolidayCountry;
    const ref = idRef || kwRef || matchRef || logicRef || prioRef || provRef || modelRef || startRef || endRef || zoneRef || dayScopeRef || holidayCountryRef;
    if (!ref) return;
    const { kind, index } = ruleTarget(ref);
    const name = t.matches("[data-rule-id]") ? "id" : t.matches("[data-rule-keywords]") ? "keywords" : t.matches("[data-rule-match]") ? "match_mode"
      : t.matches("[data-rule-logic]") ? "keyword_logic" : t.matches("[data-rule-priority]") ? "priority" : t.matches("[data-rule-provider]") ? "provider_id"
      : t.matches("[data-rule-model]") ? "model"
      : t.matches("[data-rule-day-scope]") ? "day_scope"
      : t.matches("[data-rule-holiday-country]") ? "holiday_country" : "window";
    const isTextLike = ["id", "keywords", "model", "priority", "window"].includes(name);
    if (!isTextLike && event.type !== "change") return;
    const value = name === "keywords" ? keywordChips(t.value) : name === "priority" ? (Number.isFinite(t.valueAsNumber) ? t.valueAsNumber : 0) : t.value;
    /* Free-text and numeric rule fields must not re-render on every keystroke or focus/caret is lost. */
    const typing = isTextLike && event.type === "input";
    if (typing) { const task = taskOf(s, kind), draft = s.drafts.get(kind);
      if (!task || !draft || draft.pending) return;
      const rules = ruleOf(s, kind).slice(); if (!rules[index]) return;
      if (name === "window") applyRuleWindowField(rules[index], t, value);
      else rules[index][name] = value;
      draft.values.replacement_rules = serializeRules(rules); draft.inherited.replacement_rules = false; draft.touched = true;
      syncPolicySaveButton(s, kind);
      return; }
    editRules(s, kind, rules => { const rule = rules[index]; if (!rule) return false;
      if (name === "day_scope") {
        const nextScope = DAY_SCOPE_SHORT[value] ? value : "all";
        if (rule.time_window && typeof rule.time_window === "object") {
          const nextCountry = rule.time_window.holiday_country || "CN";
          if (nextScope === "all") {
            delete rule.time_window.day_scope; delete rule.time_window.holiday_country; delete rule.time_window.workdays_only;
          } else {
            rule.time_window.day_scope = nextScope;
            rule.time_window.holiday_country = nextCountry;
            rule.time_window.workdays_only = nextScope === "workdays_only" && nextCountry === "CN";
          }
          delete rule.day_scope; delete rule.holiday_country;
        } else {
          if (nextScope === "all") { delete rule.day_scope; delete rule.holiday_country; }
          else { rule.day_scope = nextScope; rule.holiday_country = rule.holiday_country || "CN"; }
        }
        return;
      }
      if (name === "holiday_country") {
        const nextCountry = value === "WEEKEND_ONLY" ? "WEEKEND_ONLY" : "CN";
        if (rule.time_window && typeof rule.time_window === "object") {
          rule.time_window.holiday_country = nextCountry;
          rule.time_window.workdays_only = ruleDayScope(rule) === "workdays_only" && nextCountry === "CN";
        } else {
          rule.holiday_country = nextCountry;
        }
        return;
      }
      if (name !== "window") { rulePatch(rule, { [name]: value }); return; }
      applyRuleWindowField(rule, t, value); }, { defer: isTextLike }); }
  function ruleClick(s, event) { const t = event.target;
    const save = t.closest("[data-policy-save]"); if (save) { saveTasks(s, [save.dataset.policySave]); return; }
    const discardButton = t.closest("[data-policy-discard]"); if (discardButton) { discard(s, [discardButton.dataset.policyDiscard]); return; }
    const add = t.closest("[data-rule-add]"); if (add) { const task = policyTask(s); if (!task) return;
      const providers = available(s, task), rules = ruleOf(s, task.kind);
      const used = new Set(rules.map(rule => rule.id));
      let seed = 1; while (used.has("rule-" + seed)) seed++;
      editRules(s, task.kind, list => list.push({ ...RULE_SEED, id: "rule-" + seed, provider_id: providers[0]?.id || "" })); return; }
    const del = t.closest("[data-rule-del]"); if (del) { const { kind, index } = ruleTarget(del.dataset.ruleDel);
      editRules(s, kind, rules => { if (!rules[index]) return false; rules.splice(index, 1); }); return; }
    const hour = t.closest("[data-peak-hour]"); if (hour) { const cells = peakWindows(s.peak);
      const value = Number(hour.dataset.peakHour); cells.has(value) ? cells.delete(value) : cells.add(value);
      s.peak.windows = formatWindows(cells); const first = peakSegments(s.peak.windows)[0];
      s.peak.start = first?.[0] || ""; s.peak.end = first?.[1] || "";
      render(); return; }
    const peakScope = t.closest("[data-peak-day-scope]");
    if (peakScope) {
      const nextScope = DAY_SCOPE_SHORT[peakScope.dataset.peakDayScope] ? peakScope.dataset.peakDayScope : "all";
      s.peak.day_scope = nextScope;
      s.peak.workdaysOnly = nextScope === "workdays_only" && (s.peak.holiday_country || "CN") === "CN";
      render(); return;
    }
    const preset = t.closest("[data-peak-preset]"); if (preset) { s.peak.windows = "09:00-12:00\n14:00-18:00"; s.peak.start = "09:00"; s.peak.end = "12:00"; s.peak.workdaysOnly = true; s.peak.day_scope = "workdays_only"; s.peak.holiday_country = "CN"; render(); return; }
    const clear = t.closest("[data-peak-clear]"); if (clear) { s.peak.windows = ""; s.peak.start = ""; s.peak.end = ""; render(); return; }
    const pause = t.closest("[data-peak-pause]"); if (pause) { const task = policyTask(s); if (!task) return;
      editRules(s, task.kind, rules => {
        for (const rule of rules) {
          if (!ruleKeywordText(rule) && (rule.time_window || ruleDayScope(rule) !== "all")) rule.enabled = false;
        }
      }); return; }
    const apply = t.closest("[data-peak-apply]"); if (apply) { const task = policyTask(s); if (!task) return;
      if (s.peak.on && !s.peak.provider) { s.bad = true; s.notice = "先选择时段替代的模型提供方。"; render(); return; }
      const segments = peakSegments(s.peak.windows);
      const peakDayScope = DAY_SCOPE_SHORT[s.peak.day_scope] ? s.peak.day_scope : (s.peak.workdaysOnly ? "workdays_only" : "all");
      const peakHolidayCountry = s.peak.holiday_country === "WEEKEND_ONLY" ? "WEEKEND_ONLY" : "CN";
      if (s.peak.on && !segments.length && peakDayScope === "all") { s.bad = true; s.notice = "先设置至少一个有效时段，或选择工作日/节假日范围。"; render(); return; }
      editRules(s, task.kind, rules => { for (let index = rules.length - 1; index >= 0; index--)
        if (!ruleKeywordText(rules[index]) && (rules[index].time_window || ruleDayScope(rules[index]) !== "all")) rules.splice(index, 1);
        if (s.peak.on) {
          if (segments.length) {
            segments.forEach(([start, end]) => {
              const tw = { timezone: "Asia/Shanghai", start, end, weekdays: [0, 1, 2, 3, 4, 5, 6],
                workdays_only: peakDayScope === "workdays_only" && peakHolidayCountry === "CN" };
              if (peakDayScope !== "all") { tw.day_scope = peakDayScope; tw.holiday_country = peakHolidayCountry; }
              rules.push({ ...RULE_SEED, id: "peak-" + start.replace(":", "") + "-" + end.replace(":", ""), provider_id: s.peak.provider, time_window: tw });
            });
          } else if (peakDayScope !== "all") {
            rules.push({ ...RULE_SEED, id: "peak-" + peakDayScope, provider_id: s.peak.provider,
              time_window: { timezone: "Asia/Shanghai", weekdays: [0, 1, 2, 3, 4, 5, 6], day_scope: peakDayScope, holiday_country: peakHolidayCountry,
                workdays_only: peakDayScope === "workdays_only" && peakHolidayCountry === "CN" } });
          }
        } }); return; }
    const scope = t.closest("[data-model-scope]"); if (scope) { const task = policyTask(s), draft = task && s.drafts.get(task.kind);
      if (!draft || draft.pending || s.busy || s.loading || s.denied) return;
      draft.values.replacement_scope = scope.dataset.modelScope; draft.inherited.replacement_scope = false; draft.touched = true;
      s.notice = `${taskName(task.kind).label} 的替换范围已改动，保存本任务后生效。`; s.bad = false; render(); return; } }
  function ruleChange(s, event) { const t = event.target;
    if (t.matches("[data-model-pol-task]")) { closeFallbackPopover(s, { restoreFocus: false, silent: true }); s.pol = t.value; normalizePolicyMode(s); render(); return; }
    if (t.matches("[data-peak-switch]")) { s.peak.on = t.checked; render(); return; }
    if (t.matches("[data-peak-workdays]")) { s.peak.workdaysOnly = t.checked; s.peak.day_scope = t.checked ? "workdays_only" : "all"; render(); return; }
    if (t.matches("[data-refusal-switch]")) { const task = policyTask(s); const draft = task && s.drafts.get(task.kind);
      if (!task || !draft || draft.pending || s.busy || s.loading) return;
      draft.values.fallback_on_refusal = t.checked; draft.inherited.fallback_on_refusal = false; draft.touched = true;
      s.bad = false; s.notice = t.checked ? `${taskName(task.kind).label} 已开启拒答替代，保存本任务后生效。` : `${taskName(task.kind).label} 已关闭拒答替代，保存本任务后生效。`;
      render(); return; }
    const enabled = t.dataset.ruleEnabled, window = t.dataset.ruleWindow, workdays = t.dataset.ruleWorkdays;
    if (enabled) { const { kind, index } = ruleTarget(enabled);
      editRules(s, kind, rules => { const rule = rules[index]; if (!rule) return false; rule.enabled = t.checked; }); return; }
    if (workdays) { const { kind, index } = ruleTarget(workdays);
      editRules(s, kind, rules => {
        if (!rules[index]?.time_window) return false;
        rules[index].time_window = {
          ...rules[index].time_window,
          workdays_only: t.checked,
          ...(t.checked ? { day_scope: "workdays_only", holiday_country: "CN" } : { day_scope: "all" }),
        };
      }); return; }
    if (window) { const { kind, index } = ruleTarget(window);
      editRules(s, kind, rules => { const rule = rules[index]; if (!rule) return false;
        if (t.checked) {
          const nextTw = { timezone: "Asia/Shanghai", start: "09:00", end: "18:00", weekdays: [0, 1, 2, 3, 4, 5, 6] };
          if (rule.day_scope && rule.day_scope !== "all") {
            nextTw.day_scope = rule.day_scope;
            nextTw.holiday_country = rule.holiday_country || "CN";
            nextTw.workdays_only = rule.day_scope === "workdays_only" && nextTw.holiday_country === "CN";
            delete rule.day_scope; delete rule.holiday_country;
          }
          rule.time_window = nextTw;
        } else {
          if (rule.time_window?.day_scope && rule.time_window.day_scope !== "all") {
            rule.day_scope = rule.time_window.day_scope;
            rule.holiday_country = rule.time_window.holiday_country || "CN";
          } else if (rule.time_window?.workdays_only === true) {
            rule.day_scope = "workdays_only";
            rule.holiday_country = "CN";
          }
          delete rule.time_window;
        } }); return; }
    ruleInput(s, event); }
  function fnPane(s) { const sub = s.sub === "pol" ? replacementPolicy(s) : cfgPane(s);
    return `${semanticBanner()}${topbar(s)}${subtabBar(s)}${sub}`; }
  function pane(s) {
    if (s.tab === "voice") return voiceEndpointPath(s) ? voicePane(s) : `<p class="model-empty">当前角色没有可用的语音模型入口。</p>`;
    if (s.tab !== "fn" && !path) return `<p class="model-empty">当前角色只有群聊模型入口，此处的模型连接服务暂不可用。功能模型仍可设置角色默认与本群覆盖。</p>`;
    if (s.tab === "image") return imagePane(s); if (s.tab === "search") return searchPane(s); if (s.tab === "laya") return layaPane(s); if (s.tab === "pricing") return pricingWorkbench()?.renderPane?.(pricingCtx(s)) || '<p class="model-empty">计价模块未加载。</p>'; if (s.tab === "quota") return quotaWorkbench()?.renderPane?.(quotaCtx(s)) || '<p class="model-empty">额度看板模块未加载。</p>'; return fnPane(s); }
  function providerDrawerSpec(s) { const id = s.drawer; if (!id) return null;
    const provider = s.status?.providers.find(p => p.id === id); if (!provider) return null;
    const tasks = snapshot(s), asMain = tasks.filter(t => providerFor(t, s.drafts.get(t.kind)) === id);
    const asFb = tasks.filter(t => fallbackList(rowFallback(t, s.drafts.get(t.kind))).includes(id));
    return {
      mode: "provider",
      kind: id,
      label: `模型提供方 ${id}`,
      closeAttr: "data-drawer-close",
      extraClass: "",
      html: `<div class="dh"><div><h3>${esc(id)}</h3><p>${esc(provider.capabilities.map(capabilityLabel).join(" · ") || "无能力声明")}</p></div>
        <button type="button" class="x" data-drawer-close aria-label="关闭">×</button></div>
      <dl class="model-kv"><dt>单次输出上限</dt><dd>${provider.max_output_tokens}</dd>
        <dt>承担任务</dt><dd>${asMain.length} 项主路由 · ${asFb.length} 项备用</dd></dl>
      <div class="model-sec"><h4>作为主模型 · ${asMain.length} 项</h4>${asMain.map(t => `<div class="li"><button type="button" class="model-lk" data-model-open="${esc(t.kind)}">${esc(taskName(t.kind).label)}</button><span>${esc(taskName(t.kind).description)}</span></div>`).join("") || '<span class="model-mono">无</span>'}</div>
      <div class="model-sec"><h4>作为备用 · ${asFb.length} 项</h4>${asFb.map(t => `<div class="li"><button type="button" class="model-lk" data-model-open="${esc(t.kind)}">${esc(taskName(t.kind).label)}</button><span>${esc(taskName(t.kind).description)}</span></div>`).join("") || '<span class="model-mono">无</span>'}</div>
      <div class="model-sec"><button type="button" class="button primary" style="width:100%" data-drawer-goto="${esc(id)}">在任务路由中筛选此提供方</button></div>`,
    }; }
  function activeOverlaySpec(s) {
    if (s.tab !== "fn") return null;
    const providerSpec = providerDrawerSpec(s);
    if (providerSpec) return providerSpec;
    if (s.sub !== "pol") return taskInspectorSpec(s);
    return null;
  }
  function overlayMarkup(spec) {
    if (!spec) return "";
    const cls = spec.extraClass ? `model-drawer ${spec.extraClass} on` : "model-drawer on";
    return `<div class="model-mask on" ${spec.closeAttr}></div><aside class="${cls}" role="dialog" aria-modal="true" aria-label="${esc(spec.label)}">${spec.html}</aside>`;
  }
  function isReducedMotion() {
    if (typeof document === "undefined") return true;
    const motion = document.documentElement?.dataset?.motion;
    if (motion === "off") return true;
    if (motion !== "low" && document.body?.classList?.contains?.("reduce-motion")) return true;
    return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  }
  function clearClosedDrawerContent() {
    if (overlayCloseTimer) { clearTimeout(overlayCloseTimer); overlayCloseTimer = null; }
    if (!overlayWasOpen && wsDrawer && !wsDrawer.classList.contains("on")) {
      wsDrawer.innerHTML = "";
      wsDrawer.className = "model-drawer";
      wsDrawer.removeAttribute("aria-label");
    }
  }
  function handleDrawerTransitionEnd(event) {
    if (event.target !== wsDrawer) return;
    if (event.propertyName === "transform" || event.propertyName === "opacity") {
      clearClosedDrawerContent();
    }
  }
  function clearClosedDockContent() {
    if (dockCloseTimer) { clearTimeout(dockCloseTimer); dockCloseTimer = null; }
    if (!dockWasOpen && wsDock && !wsDock.classList.contains("is-open")) {
      wsDock.innerHTML = "";
    }
  }
  function handleDockTransitionEnd(event) {
    if (event.target !== wsDock) return;
    if (event.propertyName === "transform" || event.propertyName === "opacity") {
      clearClosedDockContent();
    }
  }
  function syncLiveDock(s) {
    if (!wsDock) return;
    const info = selectionDockInner(s);
    if (info.hasDock) {
      if (dockCloseTimer) { clearTimeout(dockCloseTimer); dockCloseTimer = null; }
      if (reportCloseTimer) { clearTimeout(reportCloseTimer); reportCloseTimer = null; }
      const wasOpen = dockWasOpen && wsDock.classList.contains("is-open");
      const prevHadReport = dockHadReport;
      if (!wasOpen) {
        wsDock.className = "model-dock";
        wsDock.innerHTML = info.html;
        wsDock.setAttribute("aria-hidden", "false");
        wsDock.inert = false;
        void wsDock.offsetHeight;
        wsDock.classList.add("is-open");
      } else {
        wsDock.innerHTML = info.html;
        wsDock.classList.add("is-open");
        wsDock.setAttribute("aria-hidden", "false");
        wsDock.inert = false;
        if (!prevHadReport && info.hasReport && !isReducedMotion()) {
          wsDock.querySelector?.(".model-tres")?.classList.add("is-entering");
        }
      }
      dockWasOpen = true;
      dockHadReport = info.hasReport;
      return;
    }
    dockHadReport = false;
    if (dockWasOpen || wsDock.classList.contains("is-open")) {
      dockWasOpen = false;
      if (typeof document !== "undefined" && wsDock.contains(document.activeElement)) {
        try { document.activeElement.blur(); } catch { }
      }
      wsDock.classList.remove("is-open");
      wsDock.setAttribute("aria-hidden", "true");
      wsDock.inert = true;
      if (dockCloseTimer) clearTimeout(dockCloseTimer);
      if (isReducedMotion()) {
        clearClosedDockContent();
      } else {
        dockCloseTimer = setTimeout(clearClosedDockContent, 240);
      }
    }
  }
  function closeReportLive(s) {
    if (!useLiveDom() || !wsDock) return false;
    if (!selected(s).length || isReducedMotion()) {
      s.rule.report = null;
      syncLiveDock(s);
      return true;
    }
    const tres = wsDock.querySelector?.(".model-tres");
    if (!tres) {
      s.rule.report = null;
      syncLiveDock(s);
      return true;
    }
    tres.classList.remove("is-entering");
    tres.classList.add("is-leaving");
    if (reportCloseTimer) clearTimeout(reportCloseTimer);
    reportCloseTimer = setTimeout(() => {
      reportCloseTimer = null;
      if (state === s) {
        s.rule.report = null;
        syncLiveDock(s);
      }
    }, 180);
    return true;
  }
  function syncSelectionInPlace(s) {
    if (!useLiveDom() || !wsMain || s.tab !== "fn" || s.sub === "pol" || s.view !== "tasks") return false;
    const pickedSet = new Set(s.selection);
    wsMain.querySelectorAll("[data-task-row]").forEach(row => {
      const kind = row.dataset.taskRow;
      const picked = pickedSet.has(kind);
      row.classList.toggle("is-picked", picked);
      const ck = row.querySelector("[data-model-pick]");
      if (ck) ck.checked = picked;
    });
    wsMain.querySelectorAll("[data-route-group]").forEach(sec => {
      const cks = [...sec.querySelectorAll("[data-model-pick]:not(:disabled)")];
      const selCount = cks.filter(ck => ck.checked).length;
      const allSel = cks.length > 0 && selCount === cks.length;
      sec.classList.toggle("has-picked", selCount > 0);
      const gck = sec.querySelector("[data-model-gpick]");
      if (gck) gck.checked = allSel;
      const meta = sec.querySelector(".model-rgroup-meta");
      if (meta && meta.dataset.groupBase) {
        meta.textContent = selCount ? `${meta.dataset.groupBase} · 已选 ${selCount}` : meta.dataset.groupBase;
      }
    });
    const openCard = wsDrawer?.querySelector?.("[data-fncard]");
    if (openCard) openCard.classList.toggle("picked", pickedSet.has(openCard.dataset.fncard));
    syncLiveDock(s);
    return true;
  }
  function toggleRouteGroupLive(s, gk) {
    if (!useLiveDom() || !wsMain) return false;
    const sec = [...wsMain.querySelectorAll("[data-route-group]")].find(el => el.dataset.routeGroup === gk);
    if (!sec) return false;
    const collapsed = !!s.groupCollapsed[gk];
    sec.classList.toggle("is-collapsed", collapsed);
    sec.querySelector("[data-model-group-toggle]")?.setAttribute("aria-expanded", String(!collapsed));
    const inner = sec.querySelector(".model-rgroup-inner");
    if (inner) { inner.setAttribute("aria-hidden", String(collapsed)); inner.inert = collapsed; }
    return true;
  }
  function toggleLegendLive(s) {
    if (!useLiveDom() || !wsMain) return false;
    const box = wsMain.querySelector(".model-mlgd-box");
    if (!box) return false;
    const open = !!s.legendOpen;
    box.classList.toggle("is-open", open);
    if (open) box.setAttribute("open", ""); else box.removeAttribute("open");
    const btn = box.querySelector("[data-model-legend-toggle]");
    btn?.setAttribute("aria-expanded", String(open));
    const sm = btn?.querySelector("small");
    if (sm) sm.textContent = `${(s.status?.providers || []).length} 个 · ${open ? "收起" : "点击展开"}`;
    const inner = box.querySelector(".model-collapse-inner");
    if (inner) { inner.setAttribute("aria-hidden", String(!open)); inner.inert = !open; }
    return true;
  }
  function flashQuickCard(g) {
    try {
      const card = [...(root?.querySelectorAll?.("[data-quick-card]") || [])].find(el => el.dataset.quickCard === g);
      if (!card) return;
      card.scrollIntoView?.({ block: "nearest", behavior: isReducedMotion() ? "auto" : "smooth" });
      if (!isReducedMotion()) {
        card.classList.remove("is-flash");
        void card.offsetWidth;
        card.classList.add("is-flash");
      }
    } catch { }
  }
  function toggleQuickBoxLive(s, opening, flashGroup = "") {
    if (!useLiveDom() || !wsMain) return false;
    const box = wsMain.querySelector(".model-quick-box");
    const inner = box?.querySelector(":scope > .model-collapse-shell > .model-collapse-inner");
    if (!box || !inner) return false;
    if (quickCloseTimer) { clearTimeout(quickCloseTimer); quickCloseTimer = null; }
    const btn = box.querySelector("[data-model-quick-toggle]");
    btn?.setAttribute("aria-expanded", String(opening));
    const txt = btn?.querySelector(".model-quick-state-txt");
    if (txt) txt.textContent = opening ? "收起" : "展开批量指派";
    if (opening) {
      inner.innerHTML = quickBodyMarkup(s);
      inner.setAttribute("aria-hidden", "false");
      inner.inert = false;
      void box.offsetHeight;
      box.classList.add("is-open");
      hydrateModelIcons(box);
      if (flashGroup) setTimeout(() => flashQuickCard(flashGroup), isReducedMotion() ? 0 : 120);
    } else {
      box.classList.remove("is-open");
      inner.setAttribute("aria-hidden", "true");
      inner.inert = true;
      const cleanup = () => {
        quickCloseTimer = null;
        if (state === s && !s.quickOpen && !box.classList.contains("is-open")) inner.innerHTML = "";
      };
      if (isReducedMotion()) cleanup();
      else quickCloseTimer = setTimeout(cleanup, 260);
    }
    return true;
  }
  function toggleQuickExpLive(s, g) {
    if (!useLiveDom() || !wsMain) return false;
    const card = [...wsMain.querySelectorAll("[data-quick-card]")].find(el => el.dataset.quickCard === g);
    const shell = card?.querySelector("[data-model-exp-shell]");
    const inner = shell?.querySelector(".model-collapse-inner");
    const btn = card?.querySelector("[data-model-exp]");
    if (!card || !shell || !inner || !btn) return false;
    const open = !!s.expOpen[g];
    const gp = taskGroups(s).find(([name]) => name === g);
    const kinds = (gp?.[1] || []).map(([k]) => k).filter(k => !coreReply(taskOf(s, k)));
    const own = kinds.filter(k => { const d = s.drafts.get(k); return d && fields.some(name => !d.inherited[name]); }).length;
    btn.setAttribute("aria-expanded", String(open));
    const lbl = btn.querySelector("span");
    if (lbl) lbl.textContent = `${open ? "收起" : "覆盖"} ${kinds.length} 项${own ? ` · ${own} 项单独设置` : ""}`;
    if (open) {
      inner.innerHTML = quickExpListHtml(s, kinds);
      inner.setAttribute("aria-hidden", "false");
      inner.inert = false;
      void shell.offsetHeight;
      shell.classList.add("is-open");
    } else {
      shell.classList.remove("is-open");
      inner.setAttribute("aria-hidden", "true");
      inner.inert = true;
      const finish = () => {
        if (state === s && !s.expOpen[g] && !shell.classList.contains("is-open")) inner.innerHTML = "";
      };
      if (isReducedMotion()) finish();
      else setTimeout(finish, 240);
    }
    return true;
  }
  function scrollAdvIntoView() {
    try {
      const advEl = (wsDrawer || root)?.querySelector?.(".model-adv");
      advEl?.scrollIntoView?.({ block: "nearest", behavior: isReducedMotion() ? "auto" : "smooth" });
    } catch { }
  }
  function toggleAdvLive(s, kind, opening) {
    if (!useLiveDom() || !wsDrawer) return false;
    const adv = wsDrawer.querySelector(".model-adv");
    const btn = adv?.querySelector("[data-adv-toggle]");
    const inner = adv?.querySelector(".model-adv-inner");
    if (!adv || !btn || !inner) return false;
    if (advAnimTimer) { clearTimeout(advAnimTimer); advAnimTimer = null; }
    btn.setAttribute("aria-expanded", String(opening));
    if (opening) {
      inner.setAttribute("aria-hidden", "false");
      inner.inert = false;
      adv.setAttribute("open", "");
      if (isReducedMotion()) {
        adv.classList.remove("is-animating");
        adv.classList.add("is-open");
        scrollAdvIntoView();
      } else {
        adv.classList.add("is-animating");
        void adv.offsetHeight;
        adv.classList.add("is-open");
        advAnimTimer = setTimeout(() => {
          advAnimTimer = null;
          adv.classList.remove("is-animating");
          scrollAdvIntoView();
        }, 270);
      }
    } else {
      adv.classList.add("is-animating");
      adv.classList.remove("is-open");
      adv.removeAttribute("open");
      inner.setAttribute("aria-hidden", "true");
      inner.inert = true;
      if (isReducedMotion()) {
        adv.classList.remove("is-animating");
      } else {
        advAnimTimer = setTimeout(() => {
          advAnimTimer = null;
          adv.classList.remove("is-animating");
        }, 220);
      }
    }
    return true;
  }
  const useLiveDom = () => Boolean(root && typeof document !== "undefined" && typeof document.createElement === "function" && typeof root.appendChild === "function");
  function ensureLiveShell() {
    if (wsShell && wsShell.parentNode === root && wsMain && wsDock && wsMask && wsDrawer && wsQuotaModalHost) return;
    if (wsDrawer) wsDrawer.removeEventListener("transitionend", handleDrawerTransitionEnd);
    if (wsDock) wsDock.removeEventListener("transitionend", handleDockTransitionEnd);
    root.innerHTML = "";
    wsShell = document.createElement("div");
    wsShell.className = "model-workspace";
    wsMain = document.createElement("div");
    wsMain.className = "model-workspace-main";
    wsDock = document.createElement("div");
    wsDock.className = "model-dock";
    wsDock.setAttribute("role", "region");
    wsDock.setAttribute("aria-label", "已选任务批量操作");
    wsDock.setAttribute("aria-hidden", "true");
    wsDock.inert = true;
    wsDock.addEventListener("transitionend", handleDockTransitionEnd);
    wsMask = document.createElement("div");
    wsMask.className = "model-mask";
    wsMask.setAttribute("aria-hidden", "true");
    wsDrawer = document.createElement("aside");
    wsDrawer.className = "model-drawer";
    wsDrawer.setAttribute("role", "dialog");
    wsDrawer.setAttribute("aria-modal", "true");
    wsDrawer.setAttribute("aria-hidden", "true");
    wsDrawer.inert = true;
    wsDrawer.addEventListener("transitionend", handleDrawerTransitionEnd);
    wsQuotaModalHost = document.createElement("div");
    wsQuotaModalHost.className = "qw-modal-host";
    wsQuotaModalHost.setAttribute("data-qw-modal-host", "");
    wsQuotaModalHost.setAttribute("aria-hidden", "true");
    wsShell.appendChild(wsMain);
    wsShell.appendChild(wsDock);
    wsShell.appendChild(wsMask);
    wsShell.appendChild(wsDrawer);
    wsShell.appendChild(wsQuotaModalHost);
    root.appendChild(wsShell);
    overlayWasOpen = false;
    dockWasOpen = false;
    dockHadReport = false;
  }
  function syncLiveOverlay(spec) {
    if (!wsMask || !wsDrawer) return;
    if (spec) {
      if (overlayCloseTimer) { clearTimeout(overlayCloseTimer); overlayCloseTimer = null; }
      const prevCard = wsDrawer.querySelector?.("[data-fncard]");
      const prevKind = prevCard?.dataset?.fncard || prevCard?.getAttribute?.("data-fncard") || "";
      const prevInspScroll = prevKind ? (wsDrawer.querySelector?.(".model-insp-body")?.scrollTop || 0) : 0;
      if (spec.closeAttr === "data-drawer-close") {
        wsMask.setAttribute("data-drawer-close", "");
        wsMask.removeAttribute("data-inspector-close");
      } else {
        wsMask.setAttribute("data-inspector-close", "");
        wsMask.removeAttribute("data-drawer-close");
      }
      const wasOpen = overlayWasOpen && wsDrawer.classList.contains("on");
      const targetClass = spec.extraClass ? `model-drawer ${spec.extraClass}` : "model-drawer";
      if (!wasOpen) {
        wsDrawer.className = targetClass;
        wsDrawer.setAttribute("aria-label", spec.label);
        wsDrawer.innerHTML = spec.html;
        wsDrawer.setAttribute("aria-hidden", "false");
        wsDrawer.inert = false;
        wsMask.setAttribute("aria-hidden", "false");
        void wsDrawer.offsetWidth;
        wsMask.classList.add("on");
        wsDrawer.classList.add("on");
      } else {
        wsDrawer.className = `${targetClass} on`;
        wsDrawer.setAttribute("aria-label", spec.label);
        wsDrawer.innerHTML = spec.html;
        wsDrawer.setAttribute("aria-hidden", "false");
        wsDrawer.inert = false;
        wsMask.classList.add("on");
        wsMask.setAttribute("aria-hidden", "false");
        if (spec.mode === "inspector" && prevKind === spec.kind && prevInspScroll > 0) {
          const nextBody = wsDrawer.querySelector?.(".model-insp-body");
          if (nextBody) nextBody.scrollTop = prevInspScroll;
        }
      }
      overlayWasOpen = true;
      return;
    }
    if (overlayWasOpen || wsDrawer.classList.contains("on") || wsMask.classList.contains("on")) {
      overlayWasOpen = false;
      if (typeof document !== "undefined" && wsDrawer.contains(document.activeElement)) {
        try { document.activeElement.blur(); } catch { }
      }
      wsMask.classList.remove("on");
      wsMask.setAttribute("aria-hidden", "true");
      wsDrawer.classList.remove("on");
      wsDrawer.setAttribute("aria-hidden", "true");
      wsDrawer.inert = true;
      if (overlayCloseTimer) clearTimeout(overlayCloseTimer);
      if (isReducedMotion()) {
        clearClosedDrawerContent();
      } else {
        overlayCloseTimer = setTimeout(clearClosedDrawerContent, 300);
      }
    }
  }
  function render() { if (!root || !state) return; const s = state;
    renderSeq++;
    const spec = activeOverlaySpec(s);
    const mainHtml = `${tabBar(s)}${(s.bad || s.denied) ? notice(s) : ""}${pane(s)}`;
    if (useLiveDom()) {
      ensureLiveShell();
      const qwb = s.tab === "quota" && path ? quotaWorkbench() : null;
      if (qwb && typeof qwb.syncDom === "function") {
        let tabsHost = wsMain.querySelector?.("[data-quota-tabs-host]");
        let noticeHost = wsMain.querySelector?.("[data-quota-notice-host]");
        let mountHost = wsMain.querySelector?.("[data-quota-mount]");
        if (!tabsHost || !noticeHost || !mountHost) {
          wsMain.innerHTML = "";
          tabsHost = document.createElement("div");
          tabsHost.setAttribute("data-quota-tabs-host", "");
          noticeHost = document.createElement("div");
          noticeHost.setAttribute("data-quota-notice-host", "");
          mountHost = document.createElement("div");
          mountHost.setAttribute("data-quota-mount", "");
          wsMain.appendChild(tabsHost);
          wsMain.appendChild(noticeHost);
          wsMain.appendChild(mountHost);
          tabsHost.innerHTML = tabBar(s);
        } else {
          syncQuotaTabBadge(s);
        }
        const noticeHtml = (s.bad || s.denied) ? notice(s) : "";
        if (noticeHost.innerHTML !== noticeHtml) noticeHost.innerHTML = noticeHtml;
        qwb.syncDom(quotaCtx(s), mountHost, wsQuotaModalHost);
      } else {
        if (wsMain.querySelector?.("[data-quota-mount]")) {
          quotaWorkbench()?.detachDom?.(s.quota);
          if (wsQuotaModalHost) {
            wsQuotaModalHost.innerHTML = "";
            wsQuotaModalHost.setAttribute("aria-hidden", "true");
          }
        }
        wsMain.innerHTML = mainHtml;
      }
      syncLiveDock(s);
      syncLiveOverlay(spec);
      syncFbPortal(s);
      syncModelTabsOverflow();
    } else {
      const prevCard = root.querySelector?.("[data-fncard]");
      const prevKind = prevCard?.dataset?.fncard || prevCard?.getAttribute?.("data-fncard") || "";
      const prevInspScroll = prevKind ? (root.querySelector?.(".model-insp-body")?.scrollTop || 0) : 0;
      root.innerHTML = `<div class="model-workspace">${mainHtml}${overlayMarkup(spec)}</div>`;
      if (spec?.mode === "inspector" && prevKind === spec.kind && prevInspScroll > 0) {
        const nextBody = root.querySelector?.(".model-insp-body");
        if (nextBody) nextBody.scrollTop = prevInspScroll;
      }
    }
    if (s.tab === "fn" && s.sub === "cfg") {
      const runtimeHost = root.querySelector?.("#modelRuntimeHostWorkspace");
      if (runtimeHost) window.CompanionHostOptionsPage?.attachExtraRoot?.(runtimeHost);
    }
    hydrateModelIcons(root);
    if (s.tab === "search" || s.tab === "voice") {
      window.CompanionCepCapabilitySlots?.hydrate?.(root);
    }
  }
  const EXTERNAL_MODAL_SELECTORS = [
    "dialog[open]",
    ".companion-tour",
    ".ctour-layer",
    '[data-companion-tour="active"]',
    "#outputAlbumLightbox",
    '[role="dialog"][aria-modal="true"]',
  ];
  const EXTERNAL_MODAL_QUERY = EXTERNAL_MODAL_SELECTORS.join(", ");
  const hydrateModelIcons = scope => {
    if (typeof window.lucide?.createIcons !== "function") return;
    const host = scope && typeof scope.querySelectorAll === "function"
      ? scope
      : (typeof document !== "undefined" ? document : null);
    const nodes = host?.querySelectorAll ? [...host.querySelectorAll("[data-lucide]:not(svg)")] : [];
    window.lucide.createIcons({
      nodes,
      root: { querySelectorAll: sel => (sel === "[data-lucide]" ? nodes : []) },
      attrs: { "aria-hidden": "true" },
    });
  };
  const DETAILS_REVEAL_SELECTOR = ".model-imgr-ext, .model-img-route-details, .model-img-workflow, .model-img-advanced, .model-task-policies, .model-img-subpanel, .model-laya-advanced-fold";
  function handleDetailsToggle(event) {
    const el = event?.target;
    if (!el || String(el.tagName || "").toUpperCase() !== "DETAILS") return;
    if (!el.matches?.(DETAILS_REVEAL_SELECTOR)) return;
    if (el.dataset?.collapsibleId || el.getAttribute?.("data-collapsible-id")) {
      window.CompanionCollapsibleState?.syncElement?.(el);
    }
    if (el.open) {
      el.classList?.add?.("is-just-opened");
    } else {
      el.classList?.remove?.("is-just-opened");
    }
  }
  function handleDetailsAnimationEnd(event) {
    const det = event?.target?.closest?.("details.is-just-opened");
    if (det) det.classList?.remove?.("is-just-opened");
  }
  function isVisibleOverlayElement(el) {
    if (!el) return false;
    if (el.hidden === true || el.inert === true) return false;
    if (el.getAttribute?.("aria-hidden") === "true") return false;
    if (el.closest?.('[hidden], [aria-hidden="true"]')) return false;
    if (typeof getComputedStyle === "function") {
      try {
        const cs = getComputedStyle(el);
        if (cs && (cs.display === "none" || cs.visibility === "hidden")) return false;
      } catch { }
    }
    return true;
  }
  function isOwnModelsOverlay(el) {
    if (!el) return false;
    return el === wsDrawer
      || el === fbPortal
      || Boolean(root?.contains?.(el))
      || Boolean(fbPortal?.contains?.(el))
      || Boolean(el.contains?.(root))
      || Boolean(el.dataset?.fbPopover || el.dataset?.fbPicker)
      || Boolean(el.matches?.("[data-fb-popover], [data-fb-picker], .model-drawer"))
      || Boolean(el.closest?.("[data-fb-popover], [data-fb-picker], .model-drawer"));
  }
  function hasExternalModalOpen() {
    if (typeof document === "undefined") return false;
    if (typeof document.querySelectorAll === "function") {
      const nodes = document.querySelectorAll(EXTERNAL_MODAL_QUERY);
      for (const el of nodes) {
        if (isOwnModelsOverlay(el)) continue;
        if (isVisibleOverlayElement(el)) return true;
      }
      return false;
    }
    if (typeof document.querySelector === "function") {
      for (const sel of EXTERNAL_MODAL_SELECTORS) {
        const el = document.querySelector(sel);
        if (el && !isOwnModelsOverlay(el) && isVisibleOverlayElement(el)) return true;
      }
    }
    return false;
  }
  function isEditableElement(el) {
    if (!el) return false;
    const tag = String(el.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(el.isContentEditable);
  }
  function resolveKeyFocusNode(event) {
    const doc = typeof document !== "undefined" ? document : null;
    const isDocRoot = node => !node || node === doc || node === doc?.body || node === doc?.documentElement;
    if (!isDocRoot(event?.target)) return event.target;
    if (!isDocRoot(doc?.activeElement)) return doc.activeElement;
    return null;
  }
  function isFocusOutsideOwnInteractiveSurface(focusNode) {
    if (!focusNode) return false;
    const externalDialog = focusNode.closest?.(
      'dialog[open], .companion-tour, .ctour-layer, [data-companion-tour="active"], #outputAlbumLightbox, [role="dialog"], [role="alertdialog"], [role="menu"]',
    );
    if (externalDialog && !isOwnModelsOverlay(externalDialog) && isVisibleOverlayElement(externalDialog)) {
      return true;
    }
    if (isEditableElement(focusNode) && !isOwnModelsOverlay(focusNode)) {
      return true;
    }
    return false;
  }
  function handleKeydown(event) {
    if (event.isComposing || event.keyCode === 229) return;
    if (hasExternalModalOpen()) return;
    const focusNode = resolveKeyFocusNode(event);
    if (isFocusOutsideOwnInteractiveSurface(focusNode)) return;
    const s = state; if (!s || !root?.isConnected) return;
    const consumeKey = () => {
      event.preventDefault?.();
      event.stopPropagation?.();
      event.stopImmediatePropagation?.();
    };
    if (s.tab === "quota") {
      if (quotaWorkbench()?.handleKeydown?.(quotaCtx(s), event)) consumeKey();
      return;
    }
    if (s.tab !== "fn") return;
    if (s.fbPop) {
      if (event.key === "Escape") {
        closeFallbackPopover(s, { restoreFocus: true });
        consumeKey();
        return;
      }
      const inFbScope = !focusNode
        || Boolean(fbPortal?.contains?.(focusNode))
        || Boolean(focusNode.closest?.("[data-fb-popover], [data-fb-picker]"));
      if (inFbScope && (event.key === "ArrowDown" || event.key === "ArrowUp")
          && !(event.altKey || event.ctrlKey || event.metaKey || event.shiftKey)) {
        if (String(focusNode?.tagName || "").toUpperCase() === "SELECT") return;
        const ctx = fbPopoverContext(s, s.fbPop.key);
        if (ctx && !ctx.disabled) {
          const { selectableIds } = fbPopoverSelectable(
            ctx.providers, ctx.primary, ctx.current, ctx.disabled, s.fbPop.source || "", s.fbPop.query || "",
          );
          if (selectableIds.length) {
            const focusedToggle = focusNode?.closest?.("[data-fb-pop-toggle]");
            const focusedId = focusedToggle?.dataset?.fbPopToggle || "";
            const focusedIdx = focusedId ? selectableIds.indexOf(focusedId) : -1;
            const cur = focusedIdx >= 0
              ? focusedIdx
              : (Number.isInteger(s.fbPop.activeIndex) ? s.fbPop.activeIndex : 0);
            const delta = event.key === "ArrowDown" ? 1 : -1;
            s.fbPop.activeIndex = ((cur + delta) % selectableIds.length + selectableIds.length) % selectableIds.length;
            if (!useLiveDom() || !syncFbActiveOptionInPlace(s, { focusOption: Boolean(focusedToggle) })) {
              render();
              const searchEl = root.querySelector("[data-fb-pop-search]");
              searchEl?.focus?.();
              root.querySelector('[data-fb-pop-active="true"]')?.scrollIntoView?.({ block: "nearest" });
            }
          }
          event.preventDefault?.();
          return;
        }
      }
      if (inFbScope && event.key === "Enter" && !(event.altKey || event.ctrlKey || event.metaKey || event.shiftKey)) {
        const focusedToggle = focusNode?.closest?.("[data-fb-pop-toggle]");
        if (focusedToggle) {
          const toggleId = focusedToggle.dataset?.fbPopToggle || "";
          if (toggleId && !focusedToggle.disabled && !focusedToggle.hasAttribute?.("disabled")) {
            const ctx = fbPopoverContext(s, s.fbPop.key);
            if (ctx && !ctx.disabled) {
              const { selectableIds } = fbPopoverSelectable(
                ctx.providers, ctx.primary, ctx.current, ctx.disabled, s.fbPop.source || "", s.fbPop.query || "",
              );
              const matchIdx = selectableIds.indexOf(toggleId);
              if (matchIdx >= 0) s.fbPop.activeIndex = matchIdx;
              fallbackChainInput(s, focusedToggle, "toggle", toggleId, s.fbPop.key, {
                fromPopover: true,
                preserveToggleFocus: toggleId,
              });
              event.preventDefault?.();
              event.stopPropagation?.();
            }
          }
          return;
        }
        const isActionBtn = Boolean(
          focusNode?.closest?.(
            "[data-fb-pop-open], [data-fb-pop-close], [data-fallback-chain-action], [data-fb-pop-source], [data-fb-pop-search-clear], button, a[href], select",
          ),
        );
        if (!isActionBtn) {
          const ctx = fbPopoverContext(s, s.fbPop.key);
          if (ctx && !ctx.disabled) {
            const { selectableIds } = fbPopoverSelectable(
              ctx.providers, ctx.primary, ctx.current, ctx.disabled, s.fbPop.source || "", s.fbPop.query || "",
            );
            const idx = Number.isInteger(s.fbPop.activeIndex) ? s.fbPop.activeIndex : 0;
            const chosenId = selectableIds[idx];
            if (chosenId) {
              fallbackChainInput(s, null, "toggle", chosenId, s.fbPop.key, { fromPopover: true, fromKeyboard: true });
              event.preventDefault?.();
              return;
            }
          }
        }
      }
    }
    if (event.key === "Escape") {
      if (s.drawer) { s.drawer = null; render(); consumeKey(); return; }
      if (s.expanded) { s.expanded = null; render(); consumeKey(); return; }
    }
    if ((event.key === "ArrowUp" || event.key === "ArrowDown") && s.sub === "cfg" && s.expanded && !s.drawer) {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const tag = String(event.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || event.target?.isContentEditable) return;
      stepInspector(s, event.key === "ArrowUp" ? -1 : 1);
      event.preventDefault?.();
    }
  }
  function input(event) { const s = state; if (!s || !root?.isConnected) return;
    if (s.tab === "voice") { voiceInput(s, event); return; }
    if (s.tab === "image") { imageInput(s, event); return; }
    if (s.tab === "search") { searchInput(s, event); return; }
    if (s.tab === "laya") { layaInput(s, event); return; }
    if (s.tab === "pricing") { pricingWorkbench()?.handleInput?.(pricingCtx(s), event); return; }
    if (s.tab === "quota") { quotaWorkbench()?.handleInput?.(quotaCtx(s), event); return; }
    fnInput(event); }
  function loadTabData(s, id) {
    if (!s) return;
    const epoch = productMutationEpoch();
    if (id === "fn") {
      const staleFn = !s.status || s._fnStale || (s._fnEpoch !== undefined && s._fnEpoch !== epoch);
      if (staleFn && !s.loading && !s.busy) {
        const hasDirtyTasks = snapshot(s).some(t => { const d = s.drafts.get(t.kind); return d && (d.pending || dirty(t, d)); });
        if (!hasDirtyTasks && !globalDefaultsDirty(s)) refresh().catch(() => {});
      }
      if (repeatConfigPath()) {
        s.groupRepeat ||= createGroupRepeatState();
        const gr = s.groupRepeat;
        const staleRepeat = !gr.loaded || (gr._epoch !== undefined && gr._epoch !== epoch);
        if (staleRepeat && !gr.loading && !gr.busy && !groupRepeatDirty(gr)) {
          void groupRepeatRefresh(s, { silent: Boolean(gr.data) });
        }
      }
      return;
    }
    if (id === "voice") {
      if (!voiceEndpointPath(s)) return;
      const v = s.voice;
      const staleVoice = !v.loaded || (v._epoch !== undefined && v._epoch !== epoch);
      if (staleVoice && !v.loading && !v.busy && !v.pending && !voiceDirty(v)) voiceRefresh(s, { silent: Boolean(v.data) });
      return;
    }
    if (!path) return;
    if (id === "image") {
      const staleImage = !s.image.loaded || (s.image._epoch !== undefined && s.image._epoch !== epoch);
      if (staleImage && !s.image.loading && !s.image.busy && !imageDirty(s.image) && !imageConfigDirty(s.image)) imageRefresh(s);
    } else if (id === "search") {
      const staleSearch = !s.search.loaded || (s.search._epoch !== undefined && s.search._epoch !== epoch);
      if (staleSearch && !s.search.loading && !s.search.busy && !searchDirty(s.search)) searchRefresh(s);
    } else if (id === "laya") {
      const staleLaya = !s.laya.loaded || (s.laya._epoch !== undefined && s.laya._epoch !== epoch);
      if (staleLaya && !s.laya.loading && !s.laya.busy && !s.laya.onnxBusy && !layaDirty(s.laya) && !layaOnnxDirty(s.laya)) layaRefresh(s);
      else if (s.laya.loaded && !s.laya.loading && !s.laya.onnxBusy && !s.laya.onnxLoaded && !s.laya.onnxLoading && useLiveDom()) void layaLoadOnnxModelDir(s, version);
    } else if (id === "pricing") {
      const stalePricing = !s.pricing?.loaded || (s._pricingEpoch !== undefined && s._pricingEpoch !== epoch);
      if (stalePricing) { s._pricingEpoch = epoch; pricingWorkbench()?.refresh?.(pricingCtx(s)); }
    } else if (id === "quota") {
      const staleQuota = !s.quota?.loaded || (s._quotaEpoch !== undefined && s._quotaEpoch !== epoch);
      if (staleQuota) { s._quotaEpoch = epoch; quotaWorkbench()?.refresh?.(quotaCtx(s)); }
    }
  }
  let externalConfigListenerBound = false;
  function handleExternalConfigChanged(event) {
    const detail = event?.detail && typeof event.detail === "object" ? event.detail : {};
    if (detail.source === "models") return;
    const domain = String(detail.domain || "");
    const group = String(detail.group || "");
    const touchesVoice = detail.voice === true || domain === "voice" || group === VOICE_CONFIG_GROUP || (!domain && !group);
    const touchesLaya = domain === "laya" || group === "laya" || (!domain && !group);
    const touchesImage = domain === "image" || group === "image" || (!domain && !group);
    const touchesSearch = domain === "search" || (!domain && !group);
    const touchesFn = domain === "fn" || group === "model" || (!domain && !group);
    const touchesRepeat = domain === "fn" || group === GROUP_REPEAT_CONFIG_GROUP || (!domain && !group);
    let instantRepeatSync = false;
    for (const st of states.values()) {
      if (touchesVoice && st.voice) {
        st.voice.loaded = false;
        if (detail.catalogUpdated) st.voice.catalog = null;
      }
      if (touchesLaya && st.laya) st.laya.loaded = false;
      if (touchesImage && st.image) st.image.loaded = false;
      if (touchesSearch && st.search) st.search.loaded = false;
      if (touchesFn) st._fnStale = true;
      if (touchesRepeat && st.groupRepeat) {
        if (detail.settings && typeof detail.settings === "object" && st.groupRepeat.data && !groupRepeatDirty(st.groupRepeat)) {
          const merged = { ...st.groupRepeat.data.settings, ...detail.settings };
          st.groupRepeat.data = {
            ...st.groupRepeat.data,
            settings: merged,
            ...(typeof detail.editToken === "string" && detail.editToken ? { edit_token: detail.editToken } : {}),
          };
          st.groupRepeat.draft = groupRepeatDraftFrom(merged);
          st.groupRepeat.notice = "";
          st.groupRepeat.bad = false;
          if (st === state) instantRepeatSync = true;
        }
        st.groupRepeat.loaded = false;
      }
    }
    if (root?.isConnected && state) {
      if (instantRepeatSync && state.tab === "fn") render();
      loadTabData(state, state.tab);
    }
  }
  function focusVoiceField(field) {
    if (!state || !root?.isConnected || !voiceEndpointPath(state)) return false;
    const s = state, v = s.voice;
    const fname = String(field || "").trim();
    selectTab("voice", { notify: false });
    const langMatch = /^voice_(zh|ja|en)_provider_id$/.exec(fname);
    const fbLangMatch = /^voice_(zh|ja|en)_fallback_provider_ids$/.exec(fname);
    if (langMatch) {
      v.ui.lang = langMatch[1];
      v.ui.userPickedLang = true;
      v.ui.fbLang = langMatch[1];
    } else if (fbLangMatch) {
      v.ui.fbLang = fbLangMatch[1];
      v.ui.userPickedFbLang = true;
    }
    if (/^voice_(?:private|group)_(?:zh|ja|en)_provider_id$/.test(fname)) {
      v.ui.matrixOpen = true;
      v.ui.matrixTouched = true;
    }
    render();
    const locate = () => {
      if (!root?.isConnected || state !== s || s.tab !== "voice") return;
      const safe = globalThis.CSS?.escape?.(fname) || fname.replace(/["\\]/g, "\\$&");
      const target = (fname ? root.querySelector(`[data-voice-field="${safe}"]`) : null)
        || root.querySelector("[data-voice-center]");
      if (!target) return;
      target.scrollIntoView?.({ block: "center", behavior: isReducedMotion() ? "instant" : "smooth" });
      if (typeof target.focus === "function") target.focus({ preventScroll: true });
      window.CompanionSearchHighlight?.(target.closest?.(".model-card, .model-voice-fb-box, .model-vmatrix-cell") || target);
    };
    if (v.loaded && v.data) {
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(locate);
      else locate();
    } else {
      const ticket = version;
      const deadline = Date.now() + 8000;
      const poll = () => {
        if (!current(ticket, s) || s.tab !== "voice") return;
        if (v.loaded && v.data) {
          if (/^voice_(?:private|group)_/.test(fname)) v.ui.matrixOpen = true;
          if (langMatch) { v.ui.lang = langMatch[1]; v.ui.userPickedLang = true; v.ui.fbLang = langMatch[1]; }
          else if (fbLangMatch) { v.ui.fbLang = fbLangMatch[1]; v.ui.userPickedFbLang = true; }
          render();
          locate();
          return;
        }
        if (Date.now() < deadline && v.loading) setTimeout(poll, 80);
      };
      setTimeout(poll, 60);
    }
    return true;
  }
  function clearTransientOverlays(s, { drawer = true, expanded = false, fbPop = true } = {}) {
    if (!s) return;
    if (fbPop && s.fbPop) closeFallbackPopover(s, { restoreFocus: false, silent: true });
    if (drawer) s.drawer = null;
    if (expanded) s.expanded = null;
  }
  function selectTab(id, { notify = true } = {}) {
    if (!MODEL_TABS.has(id) || !state || !root?.isConnected) return false;
    if (state.tab !== id) {
      if (state.tab === "laya" && id !== "laya") {
        layaClearPendingDualNav();
        layaDualClearNav();
      }
      if (state.tab === "fn" && id !== "fn") pendingRepeatCardFocus = false;
      clearTransientOverlays(state, { drawer: true, expanded: false, fbPop: true });
      state.tab = id;
      if (notify) onTabChange?.(id);
      loadTabData(state, id);
      render();
      if (id === "laya") layaConsumeDualZoneFocus(state);
      const activeTab = root.querySelector?.(`.model-tabs [data-model-tab="${id}"]`);
      activeTab?.scrollIntoView?.({ inline: "nearest", block: "nearest" });
      syncModelTabsOverflow();
    } else {
      loadTabData(state, id);
      if (id === "laya") {
        if (layaDualReadNav("models") && !root.querySelector?.("[data-laya-return-breadcrumb]")) {
          render();
        }
        layaConsumeDualZoneFocus(state);
      }
    }
    return true;
  }
  let pendingTaskFocus = null;
  let pendingRepeatCardFocus = false;
  function locateRepeatModelCard(s, ticket = version) {
    if (!current(ticket, s) || s.tab !== "fn") return false;
    const card = root.querySelector("[data-repeat-model-card]");
    if (!card) return false;
    const focusEl = card.querySelector?.('[data-repeat-model-field="group_repeat_interrupt_provider_id"]:not([disabled]), select:not([disabled]), button:not([disabled]), input:not([disabled])') || card;
    if (focusEl === card && !card.hasAttribute("tabindex")) card.setAttribute("tabindex", "-1");
    card.scrollIntoView?.({ behavior: isReducedMotion() ? "instant" : "smooth", block: "center" });
    focusEl.focus?.({ preventScroll: true });
    window.CompanionSearchHighlight?.(card);
    return true;
  }
  function maybeFlushPendingRepeatCardFocus(s) {
    if (!pendingRepeatCardFocus || !s || state !== s || s.tab !== "fn" || !root?.isConnected) return false;
    const fnReady = Boolean(s.status && !s.loading);
    const needRepeat = Boolean(repeatConfigPath());
    const repeatReady = !needRepeat || Boolean(s.groupRepeat?.loaded && !s.groupRepeat?.loading);
    if (!fnReady || !repeatReady) return false;
    pendingRepeatCardFocus = false;
    const ticket = version;
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(() => locateRepeatModelCard(s, ticket));
    else locateRepeatModelCard(s, ticket);
    return true;
  }
  function selectSub(sub, options = {}) {
    if (!state || !root?.isConnected || !["cfg", "pol"].includes(sub)) return false;
    selectTab("fn", { notify: false });
    const nextMode = options && ["kw", "peak", "refuse"].includes(options.mode) ? options.mode : "";
    let changed = false;
    if (state.sub !== sub) {
      clearTransientOverlays(state, { drawer: true, expanded: true, fbPop: true });
      state.sub = sub;
      changed = true;
    }
    if (sub === "pol" && nextMode) {
      if (state.pm !== nextMode) {
        closeFallbackPopover(state, { restoreFocus: false, silent: true });
        state.pm = nextMode;
        changed = true;
      }
      if (nextMode === "peak" && state.peak && !state.peak.on) {
        state.peak.on = true;
        changed = true;
      }
    }
    if (sub === "pol") normalizePolicyMode(state);
    if (changed) render();
    return true;
  }
  function focusTask(kind, { openInspector = false, field = "", notify = false } = {}) {
    if (!kind || !state || !root?.isConnected) return false;
    const s = state;
    selectTab("fn", { notify });
    clearTransientOverlays(s, { drawer: true, expanded: false, fbPop: true });
    s.sub = "cfg";
    s.view = "tasks";
    s.providerFilter = null;
    s.query = "";
    s.custom = null;
    s.lane = "all";
    if (!s.status || s.loading) {
      pendingTaskFocus = { kind, openInspector };
      render();
      return true;
    }
    pendingTaskFocus = null;
    const task = taskOf(s, kind);
    if (task) {
      const laneKey = "lane:" + (task.lane === "foreground" ? "foreground" : "background");
      if (s.groupCollapsed[laneKey]) s.groupCollapsed[laneKey] = false;
      const ownerGroup = taskGroups(s).find(([, items]) => items.some(([k]) => k === kind));
      if (ownerGroup && s.groupCollapsed[ownerGroup[0]]) s.groupCollapsed[ownerGroup[0]] = false;
    }
    if (openInspector) s.expanded = kind;
    render();
    const ticket = version;
    const locate = () => {
      if (!current(ticket, s) || s.tab !== "fn" || (field && s.focusField !== field)) return;
      const safe = globalThis.CSS?.escape?.(kind) || String(kind).replace(/["\\]/g, "\\$&");
      const row = root.querySelector(`[data-task-row="${safe}"]`) || root.querySelector(`[data-model-open="${safe}"]`);
      if (!row) return;
      const reduced = Boolean(
        document.body?.classList?.contains?.("reduce-motion")
        || ["low", "off"].includes(document.documentElement?.dataset?.motion)
        || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
      );
      row.scrollIntoView?.({ behavior: reduced ? "instant" : "smooth", block: "center" });
      const trigger = row.matches?.("[data-model-open]") ? row : row.querySelector?.(`[data-model-open="${safe}"]`);
      trigger?.focus?.({ preventScroll: true });
      window.CompanionSearchHighlight?.(row);
    };
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(locate);
    else locate();
    return true;
  }
  function focusQuota(section = "awareness", field = "") {
    if (!state || !root?.isConnected) return false;
    selectTab("quota", { notify: false });
    if (section === "awareness") quotaWorkbench()?.openAwareness?.(quotaCtx(state), field);
    return true;
  }
  const POINTER_DEFER_SELECTOR = 'button, a, label, summary, [role="button"], [role="tab"], [data-inspector-close], [data-drawer-close], [data-adv-toggle], .model-mask';
  function handleDocumentClick(event) {
    const s = state;
    const startedInsideFb = fbPointerDownInside;
    fbPointerDownInside = false;
    if (!s || !s.fbPop || !root?.isConnected) return;
    if (handledInsideClicks.has(event) || startedInsideFb) return;
    const path = typeof event.composedPath === "function" ? event.composedPath() : null;
    if (path) {
      if (path.includes(root) || (fbPortal && path.includes(fbPortal))) return;
    } else {
      if (root.contains?.(event.target) || fbPortal?.contains?.(event.target)) return;
    }
    if (event.target && event.target.isConnected === false) return;
    closeFallbackPopover(s, { restoreFocus: false });
  }
  function handlePointerDown(event) {
    if (!isPrimaryPointerEvent(event)) return;
    if (event.target?.closest?.("[data-fb-picker], [data-fb-popover]")) {
      fbPointerDownInside = true;
      armPointerGuard();
    } else {
      fbPointerDownInside = false;
    }
    if (event.target?.closest?.(POINTER_DEFER_SELECTOR)) {
      if (pointerResetTimer) { clearTimeout(pointerResetTimer); pointerResetTimer = null; }
      deferChangeRender = true;
      armPointerGuard();
    }
  }
  function handlePointerUp() {
    if (!deferChangeRender && !fbPointerDownInside) return;
    if (pointerResetTimer) clearTimeout(pointerResetTimer);
    pointerResetTimer = setTimeout(() => {
      resetPointerTransientState({ flushDeferred: true });
    }, 0);
  }
  function handlePointerAbort() {
    if (!deferChangeRender && !fbPointerDownInside && !deferredRenderPending && !pointerResetTimer && !pointerGuardTimer) return;
    resetPointerTransientState({ flushDeferred: true });
  }
  function click(event) {
    handledInsideClicks.add(event);
    fbPointerDownInside = false;
    clearPointerTimers();
    const wasDeferred = deferredRenderPending;
    const seqBefore = renderSeq;
    deferChangeRender = false;
    deferredRenderPending = false;
    if (window.CompanionWorkbench.scopeHintClick(event)) return;
    const s = state; if (!s || !root?.isConnected) return;
    const eyeBtn = event.target.closest?.("[data-secret-eye]");
    if (eyeBtn) { toggleSecretEye(s, eyeBtn); return; }
    const tab = event.target.closest("[data-model-tab]");
    if (tab) { selectTab(tab.dataset.modelTab); return; }
    if (s.tab === "voice") voiceClick(s, event);
    else if (s.tab === "image") imageClick(s, event);
    else if (s.tab === "search") searchClick(s, event);
    else if (s.tab === "laya") layaClick(s, event);
    else if (s.tab === "pricing") pricingWorkbench()?.handleClick?.(pricingCtx(s), event);
    else if (s.tab === "quota") quotaWorkbench()?.handleClick?.(quotaCtx(s), event);
    else fnClick(event);
    if (wasDeferred && renderSeq === seqBefore && root?.isConnected && state === s) {
      render();
    }
  }
  function providerHover(event) {
    window.CompanionWorkbench.scopeHintReset(event);
    const s = state; if (!s || !root?.isConnected) return;
    const pill = event.target.closest?.("[data-provider-pill]");
    if (event.type === "pointerover") {
      if (!pill) return;
      s.hoverProvider = pill.dataset.providerPill;
    } else {
      if (!pill || s.hoverProvider !== pill.dataset.providerPill) return;
      const next = event.relatedTarget?.closest?.("[data-provider-pill]");
      if (next?.dataset.providerPill === s.hoverProvider) return;
      s.hoverProvider = "";
    }
    root.querySelectorAll("[data-provider-pill]").forEach(item =>
      item.classList.toggle("is-hovered", !!s.hoverProvider && item.dataset.providerPill === s.hoverProvider));
  }
  function voiceDragHandler(event) {
    const s = state;
    if (!s || s.tab !== "voice" || !root?.isConnected) return;
    voiceDragDrop(s, event);
  }
  function voiceManualKeydown(event) {
    const s = state;
    if (!s || s.tab !== "voice" || !root?.isConnected) return;
    if (event.key !== "Enter" || event.isComposing || event.keyCode === 229) return;
    const inputEl = event.target?.closest?.("[data-voice-fb-manual-input]");
    if (!inputEl) return;
    event.preventDefault?.();
    const which = inputEl.dataset.voiceFbManualInput;
    const v = s.voice;
    if (v.busy || v.loading || v.pending || !v.draft) return;
    const text = String(inputEl.value ?? "").trim();
    if (text) {
      voiceAddFallbackTokens(v, which, text);
      v.ui.fbManualText ||= makeVoiceFallbackUiMap("");
      v.ui.fbManualText[which] = "";
      render();
    }
  }
  function voiceManualPaste(event) {
    const s = state;
    if (!s || s.tab !== "voice" || !root?.isConnected) return;
    const inputEl = event.target?.closest?.("[data-voice-fb-manual-input]");
    if (!inputEl) return;
    const raw = event.clipboardData?.getData?.("text/plain") ?? "";
    if (!/[\r\n]/.test(raw)) return;
    event.preventDefault?.();
    const normalized = raw.replace(/\r?\n+/g, ", ");
    const start = typeof inputEl.selectionStart === "number" ? inputEl.selectionStart : inputEl.value.length;
    const end = typeof inputEl.selectionEnd === "number" ? inputEl.selectionEnd : start;
    inputEl.value = inputEl.value.slice(0, start) + normalized + inputEl.value.slice(end);
    const which = inputEl.dataset.voiceFbManualInput;
    s.voice.ui.fbManualText ||= makeVoiceFallbackUiMap("");
    s.voice.ui.fbManualText[which] = inputEl.value;
  }
  function imageDragDrop(event) {
    const s = state;
    if (!s || s.tab !== "image" || !root?.isConnected) return;
    const zone = event.target?.closest?.("[data-img-comfy-dropzone]");
    if (!zone) return;
    if (event.type === "dragover") {
      event.preventDefault?.();
      zone.classList?.add?.("is-dragover");
      return;
    }
    if (event.type === "dragleave") {
      if (event.relatedTarget && zone.contains?.(event.relatedTarget)) return;
      zone.classList?.remove?.("is-dragover");
      return;
    }
    if (event.type === "drop") {
      event.preventDefault?.();
      zone.classList?.remove?.("is-dragover");
      const op = zone.dataset?.imgComfyDropzone;
      const file = event.dataTransfer?.files?.[0];
      if (op && file && typeof file.text === "function") {
        void imageComfyImportWorkflow(s, op, file);
      }
    }
  }
  /* ---------- lifecycle ---------- */
  function unmount() {
    if (layaPendingDualNav) {
      const pending = layaPendingDualNav;
      layaClearPendingDualNav();
      if (pending.approved) {
        if (pending.op === "clear") layaDualClearNav();
        else if (pending.op === "jump") layaDualRecordJump(pending.payload);
      } else if (root && layaDualReadNav("models")) {
        layaDualClearNav();
      }
    } else {
      layaClearPendingDualNav();
      if (root && layaDualReadNav("models")) {
        layaDualClearNav();
      }
    }
    version++;
    clearPointerTimers();
    if (overlayCloseTimer) { clearTimeout(overlayCloseTimer); overlayCloseTimer = null; }
    if (dockCloseTimer) { clearTimeout(dockCloseTimer); dockCloseTimer = null; }
    if (reportCloseTimer) { clearTimeout(reportCloseTimer); reportCloseTimer = null; }
    if (quickCloseTimer) { clearTimeout(quickCloseTimer); quickCloseTimer = null; }
    if (advAnimTimer) { clearTimeout(advAnimTimer); advAnimTimer = null; }
    if (wsDrawer) wsDrawer.removeEventListener("transitionend", handleDrawerTransitionEnd);
    if (wsDock) wsDock.removeEventListener("transitionend", handleDockTransitionEnd);
    destroyFbPortal();
    wsShell = wsMain = wsDock = wsMask = wsDrawer = wsQuotaModalHost = null; overlayWasOpen = false; dockWasOpen = false; dockHadReport = false;
    deferChangeRender = false; deferredRenderPending = false; fbPointerDownInside = false; fbPopComposing = false; fbDragIndex = -1;
    if (root) { window.CompanionWorkbench.dismissScopeHints(root); root.removeEventListener("input", input); root.removeEventListener("change", input); root.removeEventListener("compositionend", input); root.removeEventListener("click", click); root.removeEventListener("toggle", handleDetailsToggle, true); root.removeEventListener("animationend", handleDetailsAnimationEnd, true); root.removeEventListener("dragstart", voiceDragHandler); root.removeEventListener("dragend", voiceDragHandler); root.removeEventListener("dragover", voiceDragHandler); root.removeEventListener("dragleave", voiceDragHandler); root.removeEventListener("drop", voiceDragHandler); root.removeEventListener("dragover", imageDragDrop); root.removeEventListener("dragleave", imageDragDrop); root.removeEventListener("drop", imageDragDrop); root.removeEventListener("keydown", voiceManualKeydown); root.removeEventListener("paste", voiceManualPaste); root.removeEventListener("pointerdown", handlePointerDown); root.removeEventListener("pointerover", providerHover); root.removeEventListener("pointerout", providerHover); root.removeEventListener("keydown", window.CompanionWorkbench.scopeHintKeydown); root.removeEventListener("focusin", window.CompanionWorkbench.scopeHintReset); root.removeEventListener("focusout", window.CompanionWorkbench.scopeHintReset); }
    if (typeof document !== "undefined" && typeof document.removeEventListener === "function") { document.removeEventListener("keydown", handleKeydown, true); document.removeEventListener("pointerup", handlePointerUp); document.removeEventListener("pointercancel", handlePointerUp); document.removeEventListener("contextmenu", handlePointerAbort); document.removeEventListener("click", handleDocumentClick); }
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") { window.removeEventListener("resize", handleModelTabsResize); window.removeEventListener("pointerup", handlePointerUp); window.removeEventListener("pointercancel", handlePointerUp); window.removeEventListener("blur", handlePointerAbort); window.removeEventListener("contextmenu", handlePointerAbort); }
    if (state) {
      quotaWorkbench()?.unmount?.(state.quota);
      state.fbPop = null; state.loading = false; state.busy = false; state.globalBusy = false;
      if (state.voice) { state.voice.loading = false; state.voice.catalogLoading = false; }
      if (state.image) { state.image.loading = false; state.image.configLoading = false; state.image.comfyTemplateLoading = false; }
      if (state.laya) {
        state.laya.loading = false;
        state.laya.logsLoading = false;
        state.laya.busy = false;
        state.laya.onnxLoading = false;
        state.laya.onnxBusy = false;
        state.laya._layaRefreshReqId = (state.laya._layaRefreshReqId || 0) + 1;
        state.laya._layaBusyReqId = (state.laya._layaBusyReqId || 0) + 1;
        state.laya._onnxReqId = (state.laya._onnxReqId || 0) + 1;
        state.laya._onnxBusyReqId = (state.laya._onnxBusyReqId || 0) + 1;
      }
      if (state.search) state.search.loading = false;
      if (state.pricing) state.pricing.loading = false;
      if (state.quota) state.quota.loading = false;
      if (state.groupRepeat) { state.groupRepeat.loading = false; state.groupRepeat.busy = false; }
    }
    window.CompanionHostOptionsPage?.detachExtraRoot?.();
    pendingTaskFocus = null;
    pendingRepeatCardFocus = false;
    explicitEndpointMode = false;
    root = null; state = null; path = taskPath = key = null; onTabChange = null; }
  function mount(element, options = {}) { unmount(); root = element; if (!root) return; onTabChange = typeof options.onTabChange === "function" ? options.onTabChange : null; const product = window.CompanionProduct;
    /* 这里原先先判断 hosted()，桥还没注入时直接写「从 AstrBot 管理界面打开陪伴小屋后…」。
       桥的注入晚于脚本执行是正常时序，所以那句话在正经的拓展页里也出现过。
       现在改成读不到就说读不到，并给一个重新读取的入口——刷新之后桥通常就在了。 */
    const identity = product.identity();
    explicitEndpointMode = Object.hasOwn(options, "endpoint");
    const endpoint = explicitEndpointMode ? options.endpoint : product.role()?.model_api;
    if (!product.hosted() || typeof endpoint !== "string" || !endpoint.startsWith(PREFIX) || /[?#%\\:]/.test(endpoint) || endpoint.split("/").slice(1).some(p => !p || p === "." || p === "..") || !identity.operator_id) {
      const hint = product.workspaceHint?.() || "";
      const message = product.hosted() ? (hint || "当前对象没有模型配置工作区。请选择已关联角色的私聊窗口。")
        : "角色与会话目录暂未读到，请稍后重新读取。";
      root.innerHTML = `<div class="model-empty">${message}<div class="dialog-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button><button class="button small" type="button" data-go="manage" data-manage="host">账号与会话</button></div></div>`; return;
    }
    /* 任务配置跟随显式窗口；其他模型服务使用当前角色提供的完整接口。 */
    taskPath = endpoint.slice(PREFIX.length);
    const owner=product.roleTarget?.(),selected=product.role?.();
    const roleEndpoint=owner?.roles?.find(item=>item.role_id===selected?.role_id)?.model_api;
    path = !Object.hasOwn(options,"endpoint") && owner?.scope_kind === "group" ? null
      : !Object.hasOwn(options,"endpoint") && roleEndpoint?.startsWith(PREFIX)
        ? roleEndpoint.slice(PREFIX.length) : taskPath;
    windowAvailable=Object.hasOwn(options,"endpoint") || !product.selection || Boolean(product.selection()?.target_id);
    const derivedLayer = options.layer
      ? options.layer
      : (!Object.hasOwn(options, "endpoint") && typeof product.selection === "function" && Boolean(product.selection()?.target_id))
        ? "window"
        : "role";
    key = "companion-model-edit.v2:" + JSON.stringify([identity.installation_id, identity.operator_id, taskPath, windowAvailable, derivedLayer]);
    state = states.get(key) || { status: null, drafts: new Map(), selection: [], expanded: null, layer: derivedLayer, view: "tasks", custom: null, lane: "all", providerFilter: null, query: "", sub: "cfg", av: "slot", pm: "kw", slotDraft: {}, quickOpen: false, legendOpen: false, groupCollapsed: {}, advOpen: {}, providerTests: {}, testing: new Set(),
      globalDraft: null, globalBusy: false, globalNotice: "", globalBad: false, globalRestartRequired: false, followMatrixOpen: false, followMatrixDraft: {}, fbPop: null,
      staleReport: null, staleScanned: false, staleBusy: false, staleFrom: "", staleTo: "", staleNotice: "", staleBad: false, staleReceipt: null, staleReceiptOpen: true, staleBannerPref: undefined, staleBannerManual: false, clearStaleFallback: true,
      drawer: null, expOpen: {}, pol: null, pausedRuleSnapshot: null, rule: { query: "", picked: [], report: null, testing: false }, peak: { on: true, provider: "", start: "09:00", end: "12:00", windows: "09:00-12:00\n14:00-18:00", workdaysOnly: true, day_scope: "workdays_only", holiday_country: "CN" },
      tab: "fn",
      voice: { data: null, draft: null, loaded: false, loading: false, busy: false, testing: false, bad: false, notice: "", pending: null, stale: false, layer: concreteVoiceWindowSelected() ? "window" : "role",
        ui: { lang: "", userPickedLang: false, fbLang: "", userPickedFbLang: false, matrixOpen: false, matrixTouched: false, pinPrompt: null, fbManualOpen: makeVoiceFallbackUiMap(false), fbManualText: makeVoiceFallbackUiMap(""), fbFeedback: makeVoiceFallbackUiMap("") },
        editorOpen: false, catalog: null, catalogLoading: false, editorId: null, editorValues: {}, creating: false, ttsBusy: false, ttsTesting: false, ttsTestResults: {}, createDraft: { key: "", id: "" } },
      image: { data: null, draft: null, loaded: false, loading: false, busy: false, testing: null, endpointTesting: null, endpointTests: {}, endpointTestKeys: {}, bad: false, notice: "",
        view: "generate", config: null, configBase: null, configDraft: null, configText: null, configTextBase: null,
        configLoading: false, configSaving: false, configBad: false, configNotice: "",
        localProbes: {}, localProbing: {}, localFreeing: {}, localVramNotice: {},
        comfyTemplates: null, comfyTemplateLoading: false, comfyImporting: {}, comfyImports: {},
      },
      laya: { data: null, draft: null, logs: [], logsScope: "all", logsScopeKind: "", logsLoading: false, loaded: false, loading: false, busy: false, stale: false, bad: false, notice: "", test: null, preview: null, previewText: "", deployOpen: null },
      search: { data: null, draft: null, loaded: false, loading: false, busy: false, stale: false, bad: false, notice: "" },
      pricing: pricingWorkbench()?.createState?.() || { loaded: false, loading: false, busy: false, data: null, draft: null },
      quota: quotaWorkbench()?.createState?.() || { loaded: false, loading: false, busy: false, data: null, wizard: null },
      groupRepeat: createGroupRepeatState(),
      loading: false, busy: false, bad: false, denied: false, notice: "" };
    state.layer = windowAvailable ? derivedLayer : "role"; state.providerTests ||= {}; state.testing ||= new Set();
    state.staleReport ??= null; state.staleScanned = Boolean(state.staleScanned); state.staleBusy = false; state.staleFrom ||= ""; state.staleTo ||= ""; state.staleNotice ||= ""; state.staleBad = Boolean(state.staleBad); state.staleReceipt ??= null; state.staleReceiptOpen = state.staleReceiptOpen !== false; if (state.staleBannerPref === undefined) state.staleBannerPref = readStaleBannerPref(); state.staleBannerManual = Boolean(state.staleBannerManual); state.clearStaleFallback ??= true;
    state.quickOpen = Boolean(state.quickOpen); state.legendOpen = Boolean(state.legendOpen); state.groupCollapsed ||= {}; state.advOpen ||= {};
    state.globalDraft ??= null; state.globalBusy = false; state.globalNotice ||= ""; state.globalBad = Boolean(state.globalBad); state.globalRestartRequired = Boolean(state.globalRestartRequired); state.followMatrixOpen = Boolean(state.followMatrixOpen); state.followMatrixDraft ||= {}; state.pausedRuleSnapshot ??= null;
    /* 展开状态按对象保存：刷新、切任务、切页回来都保持上次展开的分组，
       不再每次回到“全收起”或“全展开”。 */
    state.expOpen = { ...restoreExpanded(key), ...(state.expOpen || {}) };
    state.voice.layer = concreteVoiceWindowSelected() ? (state.voice.layer || "window") : "role";
    state.voice.ui ||= { lang: "", userPickedLang: false, fbLang: "", userPickedFbLang: false, matrixOpen: false, matrixTouched: false, pinPrompt: null, fbManualOpen: makeVoiceFallbackUiMap(false), fbManualText: makeVoiceFallbackUiMap(""), fbFeedback: makeVoiceFallbackUiMap("") };
    state.voice.ui.fbLang ||= "";
    state.voice.ui.fbManualOpen ||= makeVoiceFallbackUiMap(false);
    state.voice.ui.fbManualText ||= makeVoiceFallbackUiMap("");
    state.voice.ui.fbFeedback ||= makeVoiceFallbackUiMap("");
    state.voice.lastTest ||= null; state.voice.editorValues ||= {}; state.voice.ttsTestResults ||= {}; state.voice.ttsTesting ||= false; state.voice.createDraft ||= { key: "", id: "" }; state.image.endpointTests ||= {}; state.image.endpointTestKeys ||= {}; state.image.endpointTesting ||= null; state.image.localProbes ||= {}; state.image.localProbing ||= {}; state.image.localFreeing ||= {}; state.image.localVramNotice ||= {}; state.image.comfyImporting ||= {}; state.image.comfyImports ||= {}; state.configDraft ||= null; state.peak ||= { on: true, provider: "", start: "09:00", end: "12:00" }; state.testing ||= new Set(); state.peak.windows ||= "09:00-12:00\n14:00-18:00"; state.laya ||= { data: null, draft: null, logs: [], logsScope: "all", logsScopeKind: "", logsLoading: false, loaded: false, loading: false, busy: false, stale: false, bad: false, notice: "", test: null, preview: null, previewText: "", deployOpen: null }; state.laya.logsScope ||= "all"; state.laya.logsScopeKind ||= ""; state.laya.deployOpen ??= null; state.search ||= { data: null, draft: null, loaded: false, loading: false, busy: false, stale: false, bad: false, notice: "" }; state.pricing ||= pricingWorkbench()?.createState?.() || { loaded: false, loading: false, busy: false, data: null, draft: null }; state.quota ||= quotaWorkbench()?.createState?.() || { loaded: false, loading: false, busy: false, data: null, wizard: null }; state.groupRepeat ||= createGroupRepeatState(); state.hoverProvider = "";
    const requestedTab = typeof options.initialTab === "string" && MODEL_TABS.has(options.initialTab) ? options.initialTab : "";
    state.peak.workdaysOnly ??= true;
    state.peak.day_scope ||= (state.peak.workdaysOnly ? "workdays_only" : "all");
    state.peak.holiday_country ||= "CN";
    state.fbPop = null;
    if (requestedTab) {
      state.tab = requestedTab;
      pricingWorkbench()?.consumePendingTab?.();
      quotaWorkbench()?.consumePendingTab?.();
    } else if (pricingWorkbench()?.consumePendingTab?.()) {
      state.tab = "pricing";
    } else if (quotaWorkbench()?.consumePendingTab?.()) {
      state.tab = "quota";
    } else if (!MODEL_TABS.has(state.tab)) {
      state.tab = "fn";
    }
    states.set(key, state);
    state.sub = options.sub === "pol" ? "pol" : "cfg";
    root.addEventListener("input", input); root.addEventListener("change", input); root.addEventListener("compositionend", input); root.addEventListener("click", click); root.addEventListener("toggle", handleDetailsToggle, true); root.addEventListener("animationend", handleDetailsAnimationEnd, true); root.addEventListener("dragstart", voiceDragHandler); root.addEventListener("dragend", voiceDragHandler); root.addEventListener("dragover", voiceDragHandler); root.addEventListener("dragleave", voiceDragHandler); root.addEventListener("drop", voiceDragHandler); root.addEventListener("dragover", imageDragDrop); root.addEventListener("dragleave", imageDragDrop); root.addEventListener("drop", imageDragDrop); root.addEventListener("keydown", voiceManualKeydown); root.addEventListener("paste", voiceManualPaste); root.addEventListener("pointerdown", handlePointerDown); root.addEventListener("pointerover", providerHover); root.addEventListener("pointerout", providerHover); root.addEventListener("keydown", window.CompanionWorkbench.scopeHintKeydown); root.addEventListener("focusin", window.CompanionWorkbench.scopeHintReset); root.addEventListener("focusout", window.CompanionWorkbench.scopeHintReset);
    if (!externalConfigListenerBound && typeof window !== "undefined" && typeof window.addEventListener === "function") {
      externalConfigListenerBound = true;
      window.addEventListener("companion:config-changed", handleExternalConfigChanged);
      window.addEventListener("companion:voice-config-changed", handleExternalConfigChanged);
    }
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") { document.addEventListener("keydown", handleKeydown, true); document.addEventListener("pointerup", handlePointerUp); document.addEventListener("pointercancel", handlePointerUp); document.addEventListener("contextmenu", handlePointerAbort); document.addEventListener("click", handleDocumentClick); }
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") { window.addEventListener("resize", handleModelTabsResize, { passive: true }); window.addEventListener("pointerup", handlePointerUp); window.addEventListener("pointercancel", handlePointerUp); window.addEventListener("blur", handlePointerAbort); window.addEventListener("contextmenu", handlePointerAbort); }
    render();
    loadTabData(state, state.tab);
    if (state.tab === "laya") layaConsumeDualZoneFocus(state); }
  /* Only the mounted scope can block navigation. Retained drafts belonging to
     another role or a closed page must not trigger a warning on every route. */
  function imageChangedFields(i) {
    const changed = [], same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
    const labels = {enabled:'启用开关', backend:'后端模式', base_url:'API 地址', model:'模型 ID', name:'自定义名称',
      platform:'协议', timeout_seconds:'超时秒数', idle_unload_seconds:'空闲自动释放显存等待秒数',
      model_family:'底模生态适配', auto_free_on_oom:'OOM 自动释放显存', use_websocket:'WebSocket 实时监听',
      apply_quality_preset:'底模质量起手式', override_settings:'模型覆盖设置',
      api_key:'API Key', clear_api_key:'清除已保存密钥',
      custom_headers:'自定义请求头', clear_custom_headers:'清除已保存请求头', quality:'图片质量',
      response_format:'返回格式',
      size_label:'尺寸标签', width:'宽度', height:'高度', max_reference_images:'最多参考图',
      comfyui:'ComfyUI', sd_webui:'SD WebUI', network:'下载网络', download_proxy:'下载代理',
      clear_download_proxy:'清除已保存代理', use_environment_proxy:'使用系统代理',
      proxy_api_requests:'生图提交也使用图片代理',
      content_policy_fallback:'内容审核退回时自动切换异构备用路线',
      timeout_failover:'超时自动切换备用线路',
      parameters:'生图参数', operation_routes:'调用顺序', generate:'文生图', edit:'改图',
      mask_edit:'蒙版局部改图', workflows:'工作流', legacy_options:'兼容参数'};
    const compare = (base, draft, prefix) => {
      for (const name of new Set([...Object.keys(base || {}), ...Object.keys(draft || {})])) {
        if (same(base?.[name], draft?.[name])) continue;
        const label = `${prefix} · ${labels[name] || imageSchema?.sd_webui?.fields?.[name]?.label || name}`;
        if (['network','comfyui','sd_webui','parameters','operation_routes','generate','edit'].includes(name)
            && !Array.isArray(base?.[name]) && !Array.isArray(draft?.[name])) compare(base?.[name], draft?.[name], label);
        else changed.push(label);
      }
    };
    const {endpoints: before = [], ...base} = i.configBase;
    const {endpoints: after = [], ...draft} = i.configDraft;
    compare(base, draft, '生图模型');
    for (const id of new Set([...before.map(item => item.id), ...after.map(item => item.id)])) {
      const old = before.find(item => item.id === id), value = after.find(item => item.id === id);
      const label = `生图模型 · ${imageEndpointLabel(value || old, '图片模型')}`;
      if (!old || !value) changed.push(`${label}（${value ? '新增' : '删除'}）`);
      else compare(old, value, label);
    }
    const textLabels = {'sd.generate':'SD WebUI · 文生图高级参数', 'sd.edit':'SD WebUI · 改图高级参数',
      'comfy.generate':'ComfyUI · 文生图工作流', 'comfy.edit':'ComfyUI · 改图工作流',
      'comfy.mask_edit':'ComfyUI · 蒙版局部改图工作流', 'legacy.options':'兼容参数'};
    for (const name of new Set([...Object.keys(i.configTextBase || {}), ...Object.keys(i.configText || {})])) {
      if (same(i.configTextBase?.[name], i.configText?.[name])) continue;
      const endpoint = name.startsWith('headers.') && [...after, ...before].find(item => item.id === name.slice(8));
      if (endpoint && !after.some(item => item.id === endpoint.id)) continue;
      changed.push(`生图模型 · ${endpoint ? `${imageEndpointLabel(endpoint, '图片模型')} · 自定义请求头` : textLabels[name] || name}`);
    }
    return [...new Set(changed)];
  }
  function changedFields() {
    const s = state;
    if (!root || !s) return [];
    const changed = [];
    if (globalDefaultsDirty(s)) {
      const g = globalDefaultsInfo(s);
      if (s.globalDraft.provider_id !== g.provider_id) changed.push('陪伴通用模型 · 全局主模型提供方');
      if (s.globalDraft.fallback_provider_id !== g.fallback_provider_id) changed.push('陪伴通用模型 · 全局备用模型提供方');
    }
    if (reasoningPolicyOnlyDirty(s)) {
      changed.push('陪伴通用模型 · 后台任务思考强度');
    }
    if (thinkingOutputCapDirty(s)) {
      changed.push('陪伴通用模型 · 后台思考模型输出上限覆盖');
    }
    if (streamingPolicyDirty(s)) {
      changed.push('陪伴通用模型 · 后台任务流式策略');
    }
    /* 温度卡是独立的框，未保存项也单列：只改温度时上面那组不该出现。 */
    if (temperatureDirty(s)) {
      const g = globalDefaultsInfo(s);
      if (temperatureDraft(s.globalDraft.conversation_temperature) !== g.conversation_temperature) {
        changed.push('陪伴通用模型 · 对话温度');
      }
      if (Boolean(s.globalDraft.background_temperature_locked) !== g.background_temperature_locked) {
        changed.push('陪伴通用模型 · 后台任务温度锁 0');
      }
    }
    if (s.groupRepeat && groupRepeatDirty(s.groupRepeat)) {
      const repChanges = groupRepeatChanges(s.groupRepeat);
      if (Object.hasOwn(repChanges, 'group_repeat_interrupt_provider_id')) changed.push('群复读打断模型 · 打断专用模型');
      if (Object.hasOwn(repChanges, 'group_repeat_interrupt_thinking_effort')) changed.push('群复读打断模型 · 打断思考强度');
    }
    for (const task of snapshot(s)) {
      const draft = s.drafts.get(task.kind);
      if (!draft) continue;
      const patch = patchFor(task, draft);
      for (const field of new Set([...Object.keys(patch.changes), ...patch.reset]))
        changed.push(`${taskName(task.kind).label} · ${fieldLabel[field] || field}`);
      if (draft.pending) changed.push(`${taskName(task.kind).label} · 保存结果待核对`);
    }
    if (s.voice && voiceDirty(s.voice)) {
      changed.push(...Object.keys(voiceChanges(s.voice)).map(name => VOICE_FIELD_LABELS[name] || name));
    }
    if (s.image && imageDirty(s.image)) for (const [action, label] of Object.entries(IMAGE_LABELS)) {
      if (s.image.draft[action] !== s.image.data.enabled[action]) changed.push(`${label}能力开关`);
    }
    if (s.image && imageConfigDirty(s.image)) changed.push(...imageChangedFields(s.image));
    if (s.laya && layaDirty(s.laya)) {
      const labels = {
        enabled: "启用决策", mode: "运行方式", astrbot_provider_id: "AstrBot 判断提供商",
        request_format: "接口格式", endpoint: "服务地址", local_model_path: "本地模型路径",
        remote_model: "判断模型名", api_key: "API Key", clear_api_key: "清除 API Key",
        proxy: "代理地址", timeout_seconds: "请求超时",
        multimodal_image_enabled: "允许原生图片多模态判断",
        lane_isolation_enabled: "前后台车道硬隔离",
        foreground_max_concurrency: "前台并行决策槽位上限",
        background_max_concurrency: "后台车道最大并发",
        max_questions_per_request: "单次判断问题数上限",
        max_batch_tokens: "单次判断批量总 Token 预算",
        breaker_failure_threshold: "熔断触发连续失败次数",
        breaker_cooldown_seconds: "熔断初始冷却秒数",
        max_retries: "瞬时故障重试次数",
        fallback_mode: "备用 Laya 容错通道",
        fallback_astrbot_provider_id: "备用 AstrBot 判断提供商",
        fallback_endpoint: "备用服务地址",
        fallback_api_key: "备用 API Key",
        clear_fallback_api_key: "清除备用 API Key",
        fallback_remote_model: "备用判断模型名",
        custom_headers: "自定义 HTTP 请求头",
      };
      for (const name of Object.keys(layaChanges(s.laya))) {
        if (name === "__custom_headers_error") changed.push("Laya · 自定义 HTTP 请求头");
        else changed.push(`Laya · ${labels[name] || name}`);
      }
    }
    if (s.laya && layaOnnxDirty(s.laya)) changed.push("Laya · 本地 ONNX 语义防抖模型目录");
    if (s.laya && (s.laya.busy || s.laya.onnxBusy) && !layaDirty(s.laya) && !layaOnnxDirty(s.laya)) {
      changed.push(s.laya.onnxBusy ? "Laya · 正在保存本地 ONNX 目录" : (s.laya.notice || "Laya · 正在执行引擎操作"));
    }
    if (s.search && searchDirty(s.search)) changed.push('联网搜索凭据来源');
    if (s.pricing && pricingWorkbench()?.changedFields) changed.push(...pricingWorkbench().changedFields(s.pricing));
    if (s.quota && quotaWorkbench()?.changedFields) changed.push(...quotaWorkbench().changedFields(s.quota));
    return changed;
  }
  function isDirty() {
    return changedFields().length > 0;
  }
  async function saveBeforeLeave() {
    const s = state;
    if (!s || !root) return true;
    if (s.busy || s.globalBusy || s.groupRepeat?.busy || s.loading || s.voice?.busy || s.image?.busy || s.image?.configSaving || s.laya?.busy || s.laya?.onnxBusy || s.search?.busy || pricingWorkbench()?.isBusy?.(s.pricing) || quotaWorkbench()?.isBusy?.(s.quota))
      return {error:'模型配置正在处理，请稍后保存。'};
    if ([...s.drafts.values()].some(draft => draft.pending) || s.voice?.pending)
      return {error:'上次保存结果待核对，请回到模型配置中核对原请求。'};
    if (globalDefaultsDirty(s) || reasoningPolicyDirty(s) || streamingPolicyDirty(s) || temperatureDirty(s)) {
      await saveGlobalDefaults(s);
      if (globalDefaultsDirty(s) || reasoningPolicyDirty(s) || streamingPolicyDirty(s) || temperatureDirty(s)) {
        return {error:s.globalNotice || '陪伴通用模型尚未保存。'};
      }
    }
    const kinds = snapshot(s).filter(task => {const draft = s.drafts.get(task.kind); return draft && dirty(task, draft);}).map(task => task.kind);
    if (kinds.length) {
      await saveTasks(s, kinds);
      if (kinds.some(kind => dirty(taskOf(s, kind), s.drafts.get(kind)))) return {error:s.notice || '任务路由尚未保存。'};
    }
    if (s.groupRepeat && groupRepeatDirty(s.groupRepeat)) {
      await saveGroupRepeat(s);
      if (groupRepeatDirty(s.groupRepeat)) return {error:s.groupRepeat.notice || '群复读打断模型尚未保存。'};
    }
    for (const [needed, action, remaining, message] of [
      [s.voice && voiceDirty(s.voice), voiceSave, () => voiceDirty(s.voice) || s.voice.pending, () => s.voice.notice],
      [s.image && imageDirty(s.image), imageSave, () => imageDirty(s.image), () => s.image.notice],
      [s.image && imageConfigDirty(s.image), imageConfigSave, () => imageConfigDirty(s.image), () => s.image.configNotice],
      [s.laya && layaDirty(s.laya), layaSave, () => layaDirty(s.laya), () => s.laya.notice],
      [s.laya && layaOnnxDirty(s.laya), layaSaveOnnxModelDir, () => layaOnnxDirty(s.laya), () => s.laya.onnxNotice],
      [s.search && searchDirty(s.search), searchSave, () => searchDirty(s.search), () => s.search.notice],
      [s.pricing && pricingWorkbench()?.isDirty?.(s.pricing), () => pricingWorkbench().save(pricingCtx(s)), () => pricingWorkbench().isDirty(s.pricing), () => s.pricing.notice],
      [s.quota && quotaWorkbench()?.isDirty?.(s.quota), () => quotaWorkbench().save(quotaCtx(s)), () => quotaWorkbench().isDirty(s.quota), () => s.quota.wizard?.error || s.quota.notice],
    ]) {
      if (!needed) continue;
      await action(s);
      if (remaining())
        return {error:message() || '保存尚未确认，请回到配置中检查。'};
    }
    if (!isDirty()) {
      if (layaPendingDualNav) layaPendingDualNav.approved = true;
      return true;
    }
    return {error:'还有配置未保存，改动仍保留。'};
  }
  function discardChanges() {
    if (state?.busy || state?.globalBusy || state?.groupRepeat?.busy || state?.voice?.busy || state?.image?.busy || state?.image?.configSaving || state?.laya?.busy || state?.laya?.onnxBusy || state?.search?.busy || pricingWorkbench()?.isBusy?.(state?.pricing) || quotaWorkbench()?.isBusy?.(state?.quota))
      return {error:'正在保存，请等待结果后再切换。'};
    const s = state;
    if (s) {
      if (s.status) syncGlobalDraft(s, true);
      else s.globalDraft = null;
      s.taskPolicyEdits = {};
      if (s.groupRepeat) {
        s.groupRepeat.draft = s.groupRepeat.data?.settings ? groupRepeatDraftFrom(s.groupRepeat.data.settings) : null;
        s.groupRepeat.notice = "";
        s.groupRepeat.bad = false;
      }
      s.drafts = new Map();
      for (const task of snapshot(s)) s.drafts.set(task.kind, newDraft(task));
      if (s.voice) {
        s.voice.draft = s.voice.data ? voiceDraft(s.voice.data) : null;
        s.voice.pending = null;
        s.voice.stale = false;
        if (s.voice.ui) s.voice.ui.pinPrompt = null;
      }
      if (s.image) {
        s.image.draft = s.image.data?.enabled ? { ...s.image.data.enabled } : null;
        if (s.image.config) imageConfigSet(s, s.image.config);
        else { s.image.configDraft = null; s.image.configBase = null; s.image.configText = null; s.image.configTextBase = null; }
      }
      if (s.laya) {
        s.laya.draft = s.laya.data ? layaDraftFrom(s.laya.data) : null;
        s.laya.stale = false;
        s.laya.onnxDirDraft = String(s.laya.onnxDirSaved ?? "");
        s.laya.onnxNotice = "";
        s.laya.onnxBad = false;
      }
      if (s.search) {
        s.search.draft = s.search.data
          ? { deepseek_provider_id: String(s.search.data.deepseek_provider_id ?? ""), source_priority: s.search.data.source_priority || "auto" }
          : null;
        s.search.stale = false;
      }
      if (s.pricing?.data && pricingWorkbench()?.discard) {
        pricingWorkbench().discard({ ...pricingCtx(s), render: () => {} });
        s.pricing.notice = "";
      } else if (s.pricing) {
        s.pricing.draft = null;
      }
      if (s.quota) {
        s.quota.wizard = null;
        s.quota.awarenessOpen = false;
        s.quota.awarenessDraft = null;
      }
    }
    if (layaPendingDualNav) layaPendingDualNav.approved = true;
    if (key) states.delete(key);
    if (root && s) render();
    return true;
  }
  const isBusy = () => Boolean(state && (state.busy || state.globalBusy || state.groupRepeat?.busy || state.voice?.busy || state.voice?.ttsBusy
    || state.voice?.ttsTesting || state.image?.busy || state.image?.configSaving || state.laya?.busy || state.laya?.onnxBusy || state.search?.busy || pricingWorkbench()?.isBusy?.(state.pricing) || quotaWorkbench()?.isBusy?.(state.quota)));
  window.CompanionSearchRegistry?.register?.("module.models", () => [
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 功能模型",
      section: "reasoning",
      sectionTitle: "后台任务思考强度",
      field: "background_reasoning_policy",
      label: "后台任务思考强度（跟随提供商 / 智能省流 / 低思考 / 关闭）",
      help: "控制后台结构化任务的思考强度：默认跟随 AstrBot 模型提供商页配置，也可按需切为智能省流、低思考或尽量关闭思考。",
      aliases: [
        "思考强度", "后台思考", "后台任务思考强度", "后台思考强度", "推理强度",
        "reasoning", "reasoning_policy", "background_reasoning_policy",
        "跟随模型提供商", "智能省流", "低思考省流", "关闭思考",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
        root: "#modelWorkspace",
        selector: '[data-reasoning-policy-card], [data-global-default-field="background_reasoning_policy"]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 功能模型",
      section: "reasoning",
      sectionTitle: "后台思考模型输出上限覆盖",
      field: "background_thinking_max_output_tokens",
      label: "后台思考模型输出上限覆盖（留空/0 自动沿用提供商上限）",
      help: "留空或填 0（推荐）自动沿用模型提供商输出上限，避免思考过程被中途截断导致空回复；仅需硬性封顶单次后台输出时填写正整数。",
      aliases: [
        "思考模型输出上限", "后台思考输出上限", "输出上限覆盖", "思考截断", "空回复",
        "thinking_output_cap", "background_thinking_max_output_tokens", "max_output_tokens",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
        root: "#modelWorkspace",
        selector: '[data-global-default-field="background_thinking_max_output_tokens"], [data-reasoning-cap-box], [data-reasoning-policy-card]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 功能模型",
      section: "streaming",
      sectionTitle: "后台任务流式策略",
      field: "background_streaming_policy",
      label: "后台任务流式传输策略（跟随任务默认 / 关闭后台流式 / 开启后台流式）",
      help: "统一控制记忆整理、日程规划、状态维护等非交互后台任务的流式开关，兼容要求 SSE 流式或易断流的中转站。",
      aliases: [
        "后台流式", "后台任务流式", "后台流式策略", "后台流式传输", "非交互流式",
        "model.background_streaming_policy", "background_streaming_policy",
        "跟随任务默认", "关闭后台流式", "开启后台流式",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
        root: "#modelWorkspace",
        selector: '[data-global-default-field="background_streaming_policy"], [data-streaming-policy-card]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 功能模型",
      section: "streaming",
      sectionTitle: "按任务流式策略",
      field: "streaming_policies",
      label: "按任务流式策略覆盖（model.streaming_policies）",
      help: "高级分任务流式覆盖映射，配合后台任务流式传输策略为特定任务单独开启或关闭流式。",
      aliases: [
        "按任务流式", "分任务流式", "任务流式策略", "streaming_policies", "model.streaming_policies",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
        root: "#modelWorkspace",
        selector: '[data-streaming-policy-card], [data-global-default-field="background_streaming_policy"]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 功能模型",
      section: "temperature",
      sectionTitle: "模型温度",
      field: "conversation_temperature",
      label: "对话温度（conversation_temperature）",
      help: "控制日常对话回复的模型随机度（0–2）；开关关闭并留空时完全沿用 Provider 默认温度。",
      aliases: [
        "对话温度", "回复温度", "模型温度", "temperature", "conversation_temperature", "model.conversation_temperature",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
        root: "#modelWorkspace",
        selector: '[data-global-default-field="conversation_temperature"], .model-temp-card',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 功能模型",
      section: "temperature",
      sectionTitle: "模型温度",
      field: "background_temperature_locked",
      label: "后台任务温度锁 0（background_temperature_locked）",
      help: "开启后，记忆总结、日程规划与 JSON 抽取等任务固定使用 temperature=0。日记、主动消息和角色状态等创作任务沿用模型默认温度。",
      aliases: [
        "后台温度锁0", "后台任务温度锁 0", "后台温度锁定", "temperature=0", "background_temperature_locked", "model.background_temperature_locked",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
        root: "#modelWorkspace",
        selector: '[data-global-default-field="background_temperature_locked"], .model-temp-card',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 功能模型",
      section: "group_repeat",
      sectionTitle: "群复读打断模型",
      field: "group_repeat_interrupt_model",
      label: "群复读打断模型（打断专用模型 / 思考强度）",
      help: "为群聊复读的「人设即兴 / 混合模式」单独指定打断模型提供方与思考强度，与「群聊参与 → 复读」共用配置实时同步。",
      aliases: [
        "群复读打断模型", "复读打断专用模型", "打断专用模型", "复读模型",
        "打断思考强度", "群复读思考强度", "group_repeat_interrupt_provider_id", "group_repeat_interrupt_thinking_effort",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "fn", modelsSub: "cfg",
        root: "#modelWorkspace",
        selector: '[data-repeat-model-card], [data-repeat-model-field="group_repeat_interrupt_provider_id"]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 生图模型",
      section: "image_network",
      sectionTitle: "生图网络与代理选项",
      field: "network.download_proxy",
      label: "图片下载代理（生图结果拉取代理地址）",
      help: "配置拉取在线生图结果图片时使用的 HTTP / SOCKS 代理地址；留空保留已保存代理。",
      aliases: ["生图下载代理", "图片下载代理", "生图代理", "download_proxy", "network.download_proxy"],
      location: {
        next: "manage", tab: "models", modelsTab: "image",
        root: "#modelWorkspace",
        selector: '[data-img-config-field="network.download_proxy"], [data-collapsible-id="models.image-advanced"]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 生图模型",
      section: "image_network",
      sectionTitle: "生图网络与代理选项",
      field: "network.use_environment_proxy",
      label: "生图继承系统环境代理（HTTP_PROXY / HTTPS_PROXY）",
      help: "允许生图请求与图片下载自动继承宿主进程的环境变量代理设置。",
      aliases: ["继承环境代理", "生图环境代理", "系统代理生图", "use_environment_proxy", "network.use_environment_proxy"],
      location: {
        next: "manage", tab: "models", modelsTab: "image",
        root: "#modelWorkspace",
        selector: '[data-img-config-field="network.use_environment_proxy"], [data-collapsible-id="models.image-advanced"]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 生图模型",
      section: "image_network",
      sectionTitle: "生图网络与代理选项",
      field: "network.proxy_api_requests",
      label: "生图 API 提交也使用图片代理",
      help: "开启后提交生图接口请求与下载生成图片均通过已配置的图片代理转发。",
      aliases: ["生图提交代理", "生图API代理", "生图提交也使用图片代理", "proxy_api_requests", "network.proxy_api_requests"],
      location: {
        next: "manage", tab: "models", modelsTab: "image",
        root: "#modelWorkspace",
        selector: '[data-img-config-field="network.proxy_api_requests"], [data-collapsible-id="models.image-advanced"]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 生图模型",
      section: "image_routing",
      sectionTitle: "生图容灾与审核回退",
      field: "content_policy_fallback",
      label: "内容审核退回时自动切换异构备用路线",
      help: "开启后，当主路线触发上游内容审核误杀时，自动跳过同型号中转并尝试其他模型家族或 NAI 备用路线，默认关闭。",
      aliases: [
        "内容审核退回", "内容审核退回时自动切换异构备用路线", "审核误杀回退",
        "内容审核自动切换", "异构备用路线", "生图审核回退", "安全审核切换备用",
        "content_policy_fallback", "native_v2.output.content_policy_fallback",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "image",
        root: "#modelWorkspace",
        selector: '[data-img-config-field="content_policy_fallback"], [data-img-policy-card]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 生图模型",
      section: "image_routing",
      sectionTitle: "生图容灾与审核回退",
      field: "timeout_failover",
      label: "超时自动切换备用线路",
      help: "极少数上游超时可能已扣费，默认关闭；开启后将冷却超时端点并自动切下一条不同备用线路。",
      aliases: [
        "超时自动切换", "超时自动切换备用线路", "生图超时切源", "超时容灾",
        "timeout_failover", "native_v2.output.timeout_failover",
      ],
      location: {
        next: "manage", tab: "models", modelsTab: "image",
        root: "#modelWorkspace",
        selector: '[data-img-config-field="timeout_failover"], [data-img-timeout-failover-card]',
      },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 功能模型",
      section: "pol",
      sectionTitle: "替换策略",
      field: "models_replacement_policy",
      label: "模型替换策略（关键词换模 / 高价时段替代 / 拒答兜底）",
      help: "按关键词、高价高峰时段或模型拒答自动切换备选模型路由，保护体验与成本。",
      aliases: ["替换策略", "关键词换模", "高价时段", "高价时段替代", "拒答兜底", "多备选模型链", "闲时省钱替代"],
      location: { next: "manage", tab: "models", modelsTab: "fn", modelsSub: "pol", root: "#modelWorkspace", selector: '[data-model-pm="peak"], .model-pol-card, #modelWorkspace' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 模型体检",
      section: "stale",
      sectionTitle: "失效模型体检与一键替换",
      field: "models_stale_health_replace",
      label: "失效模型体检与一键全局替换（A → B）",
      help: "自动检测已下线或失效的模型 Provider 绑定，支持显式选择新模型一键跨层替换，绝不静默降级。",
      aliases: ["失效模型替换", "失效模型体检", "一键替换失效模型", "模型体检", "失效模型", "一键全局替换", "批量替换模型", "全站模型体检"],
      location: { next: "manage", tab: "models", modelsTab: "fn", root: "#modelWorkspace", selector: "[data-stale-scan], #modelWorkspace" },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 决策模型",
      section: "laya",
      sectionTitle: "AstrBot 原生判断模型",
      field: "laya_astrbot_provider_mode",
      label: "Laya 接入 AstrBot 原生判断提供商（mode=astrbot）",
      help: "无需独立部署 Laya 服务，直接复用 AstrBot 已配置的轻量判断模型提供方。",
      aliases: ["AstrBot判断", "AstrBot判断提供商", "AstrBot原生判断", "Laya原生判断", "astrbot_provider_id"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="mode"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "备用容错与自定义请求头",
      field: "laya.fallback_mode",
      label: "Laya 备用容错通道模式（fallback_mode）",
      help: "主通道触发熔断或超时时无缝切换至备用通道（AstrBot / SystemOne / OpenAI 兼容 / Gemini Decision）。",
      aliases: ["备用通道", "备用Laya", "Laya备用通道", "备用容错通道", "故障转移", "fallback_mode", "laya.fallback_mode", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "备用容错与自定义请求头",
      field: "laya.fallback_astrbot_provider_id",
      label: "Laya 备用 AstrBot 判断提供商（fallback_astrbot_provider_id）",
      help: "备用通道选择 AstrBot 时，指定用于主通道故障接管的 AstrBot 判断提供商。",
      aliases: ["备用AstrBot提供商", "备用判断提供商", "fallback_astrbot_provider_id", "laya.fallback_astrbot_provider_id", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_astrbot_provider_id"], [data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "备用容错与自定义请求头",
      field: "laya.fallback_endpoint",
      label: "Laya 备用服务地址（fallback_endpoint）",
      help: "主通道熔断或超时时自动接管的备用服务端点地址（支持末尾 / 原路径直连）。",
      aliases: ["备用服务地址", "Laya备用地址", "备用端点", "fallback_endpoint", "laya.fallback_endpoint", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_endpoint"], [data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "备用容错与自定义请求头",
      field: "laya.fallback_api_key",
      label: "Laya 备用 API Key（fallback_api_key）",
      help: "备用 Laya 服务通道使用的鉴权密钥，留空表示不鉴权。",
      aliases: ["备用API Key", "备用密钥", "Laya备用密钥", "fallback_api_key", "laya.fallback_api_key", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_api_key"], [data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "备用容错与自定义请求头",
      field: "laya.fallback_remote_model",
      label: "Laya 备用判断模型名（fallback_remote_model）",
      help: "备用通道覆盖的判断模型名称，留空则沿用该协议默认模型名。",
      aliases: ["备用模型名", "备用判断模型", "Laya备用模型", "fallback_remote_model", "laya.fallback_remote_model", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="fallback_remote_model"], [data-laya-field="fallback_mode"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "备用容错与自定义请求头",
      field: "laya.custom_headers",
      label: "Laya 自定义 HTTP 请求头（custom_headers）",
      help: "为需要附加自定义鉴权头或路由标识的中转站配置 JSON 键值对请求头。",
      aliases: ["自定义请求头", "Laya请求头", "HTTP请求头", "custom_headers", "custom_headers_text", "laya.custom_headers", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="custom_headers_text"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "运行韧性与多模态能力",
      field: "laya.multimodal_image_enabled",
      label: "Laya 允许原生图片多模态判断（multimodal_image_enabled）",
      help: "端点支持图文判断时启用原生内联图片预审；关闭则强制仅发送文本特征。",
      aliases: ["多模态图片判断", "原生图文判断", "允许图片多模态", "multimodal_image_enabled", "laya.multimodal_image_enabled", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="multimodal_image_enabled"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "运行韧性与多模态能力",
      field: "laya.breaker_failure_threshold",
      label: "Laya 熔断触发连续失败次数（breaker_failure_threshold）",
      help: "连续失败达到此次数后进入熔断冷却（2–10 次，默认 3），防止持续超时拖慢聊天。",
      aliases: ["熔断阈值", "连续失败次数", "Laya熔断次数", "breaker_failure_threshold", "laya.breaker_failure_threshold", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="breaker_failure_threshold"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "运行韧性与多模态能力",
      field: "laya.breaker_cooldown_seconds",
      label: "Laya 熔断初始冷却秒数（breaker_cooldown_seconds）",
      help: "触发熔断后的首轮退避冷却时长（5–120 秒，默认 15）。",
      aliases: ["熔断冷却", "熔断冷却秒数", "Laya熔断冷却", "breaker_cooldown_seconds", "laya.breaker_cooldown_seconds", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="breaker_cooldown_seconds"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "运行韧性与多模态能力",
      field: "laya.max_retries",
      label: "Laya 瞬时故障重试次数（max_retries）",
      help: "仅对网络抖动/5xx/429 在总超时预算内重试（0–2 次，默认 0）。",
      aliases: ["重试次数", "瞬时故障重试", "Laya重试", "max_retries", "laya.max_retries", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="max_retries"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "运行韧性与多模态能力",
      field: "laya.background_max_concurrency",
      label: "Laya 后台车道最大并发（background_max_concurrency）",
      help: "记忆摘要、状态预筛等后台判定最大并发槽位（1–8，默认 2）。",
      aliases: ["后台并发", "后台车道并发", "Laya后台并发", "background_max_concurrency", "laya.background_max_concurrency", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-field="background_max_concurrency"], [data-collapsible-id="laya-advanced-resilience"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "本地模型与关联判断提供商",
      field: "laya.local_onnx_model_dir",
      label: "本地 ONNX 语义防抖模型目录（Laya 判断）",
      help: "配置私聊语义补话「本地 ONNX」模式读取 model.onnx 与 tokenizer.json 的本地目录路径。",
      aliases: ["ONNX模型目录", "本地ONNX目录", "语义防抖模型目录", "semantic_debounce_model_dir", "private_debounce_semantic.model_dir", "laya"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-onnx-dir], [data-collapsible-id="laya-local-onnx-models"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "本地模型与关联判断提供商",
      field: "laya.related_judgment_providers",
      label: "全站关联判断与门控模型导航（主动自评 / 复读打断 / 视觉 / 语义 / 生态）",
      help: "一屏索引并直达全站其他判断模型 Provider 配置，含主动开口人设自评、群复读打断、视觉理解、语义分析与已安装生态插件拓扑。",
      aliases: ["关联判断模型", "判断模型导航", "生态判断拓扑", "proactive.judge", "laya", "jev"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-related-providers], [data-collapsible-id="laya-local-onnx-models"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "声线与 TTS 引擎",
      field: "voice_provider_id",
      label: "通用 TTS 扩展",
      help: "默认语音合成提供方；中、日、英语种留空时自动跟随通用 TTS，支持角色默认与单窗口覆盖。",
      paths: [`${VOICE_CONFIG_GROUP}.voice_provider_id`, "voice_reply.provider_id"],
      aliases: ["通用 TTS", "通用 TTS 扩展", "默认 TTS", "默认语音模型", "voice_provider_id", "voice_reply.provider_id"],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: "voice_provider_id", selector: '[data-voice-field="voice_provider_id"], #modelWorkspace' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "声线与 TTS 引擎",
      field: "voice_zh_provider_id",
      label: "中文 TTS 扩展",
      help: "中文朗读专用 TTS 覆盖；留空时自动跟随通用 TTS 扩展。",
      paths: [`${VOICE_CONFIG_GROUP}.voice_zh_provider_id`, "voice_reply.zh_provider_id"],
      aliases: ["中文 TTS", "中文语音模型", "中文声线", "voice_zh_provider_id", "voice_reply.zh_provider_id"],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: "voice_zh_provider_id", selector: '[data-voice-field="voice_zh_provider_id"], #modelWorkspace' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "声线与 TTS 引擎",
      field: "voice_ja_provider_id",
      label: "日语 TTS 扩展",
      help: "日语朗读专用 TTS 覆盖；留空时自动跟随通用 TTS 扩展。",
      paths: [`${VOICE_CONFIG_GROUP}.voice_ja_provider_id`, "voice_reply.ja_provider_id"],
      aliases: ["日语 TTS", "日语语音模型", "日语声线", "voice_ja_provider_id", "voice_reply.ja_provider_id"],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: "voice_ja_provider_id", selector: '[data-voice-field="voice_ja_provider_id"], #modelWorkspace' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "声线与 TTS 引擎",
      field: "voice_en_provider_id",
      label: "英语 TTS 扩展",
      help: "英语朗读专用 TTS 覆盖；留空时自动跟随通用 TTS 扩展。",
      paths: [`${VOICE_CONFIG_GROUP}.voice_en_provider_id`, "voice_reply.en_provider_id"],
      aliases: ["英语 TTS", "英语语音模型", "英语声线", "voice_en_provider_id", "voice_reply.en_provider_id"],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: "voice_en_provider_id", selector: '[data-voice-field="voice_en_provider_id"], #modelWorkspace' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "语音备用模型顺序",
      field: "voice_fallback_provider_ids",
      label: "语音备用模型顺序",
      help: "主 TTS 失败或超时时依次尝试。主模型和备用模型合计最多尝试 5 个不同的 ID。",
      paths: [`${VOICE_CONFIG_GROUP}.voice_fallback_provider_ids`, "voice_reply.fallback_provider_ids"],
      aliases: [
        "语音备用模型顺序", "语音备用链", "多TTS故障转移", "TTS故障转移", "语音失败备用",
        "TTS容灾", "备用语音切换", "voice_fallback_provider_ids", "voice_reply.fallback_provider_ids", "fallback_provider_ids",
      ],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: "voice_fallback_provider_ids", selector: '[data-voice-field="voice_fallback_provider_ids"], #modelWorkspace' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "语音备用模型顺序",
      field: "voice_zh_fallback_provider_ids",
      label: "中文语音备用模型顺序",
      help: "中文主模型失败时先尝试这里的模型，再按通用备用顺序尝试（最多 5 个）。",
      paths: [`${VOICE_CONFIG_GROUP}.voice_zh_fallback_provider_ids`, "voice_reply.zh_fallback_provider_ids"],
      aliases: [
        "中文语音备用模型顺序", "中文TTS故障转移", "中文语音备用链", "中文多TTS容灾",
        "中文语音失败备用", "voice_zh_fallback_provider_ids", "voice_reply.zh_fallback_provider_ids", "zh_fallback_provider_ids",
      ],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: "voice_zh_fallback_provider_ids", selector: '[data-voice-field="voice_zh_fallback_provider_ids"], #modelWorkspace' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "语音备用模型顺序",
      field: "voice_ja_fallback_provider_ids",
      label: "日语语音备用模型顺序",
      help: "日语主模型失败时先尝试这里的模型，再按通用备用顺序尝试（最多 5 个）。",
      paths: [`${VOICE_CONFIG_GROUP}.voice_ja_fallback_provider_ids`, "voice_reply.ja_fallback_provider_ids"],
      aliases: [
        "日语语音备用模型顺序", "日语TTS故障转移", "日语语音备用链", "日语多TTS容灾",
        "日语语音失败备用", "voice_ja_fallback_provider_ids", "voice_reply.ja_fallback_provider_ids", "ja_fallback_provider_ids",
      ],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: "voice_ja_fallback_provider_ids", selector: '[data-voice-field="voice_ja_fallback_provider_ids"], #modelWorkspace' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "语音备用模型顺序",
      field: "voice_en_fallback_provider_ids",
      label: "英语语音备用模型顺序",
      help: "英语主模型失败时先尝试这里的模型，再按通用备用顺序尝试（最多 5 个）。",
      paths: [`${VOICE_CONFIG_GROUP}.voice_en_fallback_provider_ids`, "voice_reply.en_fallback_provider_ids"],
      aliases: [
        "英语语音备用模型顺序", "英语TTS故障转移", "英语语音备用链", "英语多TTS容灾",
        "英语语音失败备用", "英文语音备用链", "voice_en_fallback_provider_ids", "voice_reply.en_fallback_provider_ids", "en_fallback_provider_ids",
      ],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: "voice_en_fallback_provider_ids", selector: '[data-voice-field="voice_en_fallback_provider_ids"], #modelWorkspace' },
    },
    ...[
      ["private", "私聊", "zh", "中文"], ["private", "私聊", "ja", "日语"], ["private", "私聊", "en", "英语"],
      ["group", "群聊", "zh", "中文"], ["group", "群聊", "ja", "日语"], ["group", "群聊", "en", "英语"],
    ].map(([ch, chLabel, lang, langLabel]) => {
      const f = `voice_${ch}_${lang}_provider_id`;
      const shortKey = `${ch}_${lang}_provider_id`;
      return {
        group: "models.surface",
        groupTitle: "模型与连接 · 语音模型",
        section: "voice",
        sectionTitle: "私聊 / 群聊覆盖",
        field: f,
        label: `${chLabel} · ${langLabel} TTS`,
        help: `可选，为${chLabel}的${langLabel}朗读单独指定 TTS；留空自动沿用语种与通用默认。`,
        paths: [`${VOICE_CONFIG_GROUP}.${f}`, `voice_reply.${shortKey}`],
        aliases: [`${chLabel}${langLabel}语音`, `${chLabel}${langLabel}TTS`, f, `voice_reply.${shortKey}`],
        location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", targetField: f, selector: `[data-voice-field="${f}"], #modelWorkspace` },
      };
    }),
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 语音模型",
      section: "voice",
      sectionTitle: "语音分渠道覆盖",
      field: "voice_channel_overrides",
      label: "语音分渠道覆盖（私聊 / 群聊按语种独立指定 TTS）",
      help: "为私聊或群聊场景及不同语种单独指定朗读语音提供方与发音人。",
      aliases: ["语音渠道覆盖", "语音分渠道覆盖", "分语种语音", "渠道 TTS 覆盖"],
      location: { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace" },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · Laya 判断（引擎机房）",
      section: "laya",
      sectionTitle: "本地模型与关联判断提供商",
      field: "laya.local_onnx_model_dir",
      label: "本地 ONNX 语义防抖模型目录（Laya 判断）",
      help: "配置私聊语义补话「本地 ONNX」模式读取 model.onnx 与 tokenizer.json 的本地目录路径。",
      aliases: ["ONNX模型目录", "本地ONNX目录", "语义防抖模型目录", "semantic_debounce_model_dir", "private_debounce_semantic.model_dir", "laya"],
      location: { next: "manage", tab: "models", modelsTab: "laya", root: "#modelWorkspace", selector: '[data-laya-onnx-dir], [data-collapsible-id="laya-local-onnx-models"]' },
    },
    {
      group: "models.surface",
      groupTitle: "模型与连接 · 计价与汇率",
      section: "pricing",
      sectionTitle: "阶梯定价与按次计价",
      field: "pricing_tier_and_turn_rules",
      label: "模型阶梯定价、按调用轮次计价与缓存费率细项",
      help: "按上下文长度分阶梯单价、固定按次计费以及提示词缓存读写费率精确核算费用。",
      aliases: ["阶梯定价", "按调用轮次计价", "按次计价", "缓存费率", "阶梯费率"],
      location: { next: "manage", tab: "models", modelsTab: "pricing", root: "#modelWorkspace" },
    },
  ]);

  const MODEL_SUBS = Object.freeze(["cfg", "pol"]);
  const MODEL_POL_MODES = Object.freeze(["kw", "peak", "refuse"]);
  return {
    mount, unmount, selectTab, selectSub, focusTask, focusQuota, focusVoiceField, isDirty, isBusy, changedFields, saveBeforeLeave, discardChanges,
    MODEL_TABS: Object.freeze([...MODEL_TABS]),
    MODEL_SUBS,
    MODEL_POL_MODES,
  };
})();
