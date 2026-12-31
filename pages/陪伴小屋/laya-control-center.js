"use strict";
/* Laya 决策控制中心：将分散在各功能页的 Laya / JEV 决策开关与进阶阈值统一到一屏管理。
 *
 * 三层结构：
 *   1. 全局状态、近 24h 健康脉搏、作用域指示、试测沙盒与一键预设（含分层变更确认）；
 *   2. 全部模块决策矩阵（按后端动态探测模块开关 + 内置自动联动门控 + 意图包下游子系统）；
 *   3. 可折叠「进阶阈值与分类维度」抽屉，统一收口防骚扰灵敏度、私聊接话 3 参数、7 维核心分类与连续接话阈值。
 */
window.CompanionLayaControlCenter = (() => {
  const PREFIX = "/astrbot_plugin_private_companion/";

  const THREE_MODE_OPTIONS = Object.freeze([
    { value: "auto_jev", label: "优先 Laya", title: "自动优先 Laya / JEV，未配置或离线时静默回退本地规则" },
    { value: "llm", label: "轻量 LLM", title: "复用任务路由里的轻量模型辅助判断" },
    { value: "rules_only", label: "仅本地规则", title: "仅运行 0ms 本地规则，零额外模型调用" },
  ]);

  const DEBOUNCE_OPTIONS = Object.freeze([
    { value: "laya", label: "复用 Laya", title: "使用 Laya 判断对方是否还没说完" },
    { value: "onnx", label: "本地 ONNX", title: "使用本地 ONNX 轻量模型判断连续输入" },
    { value: "off", label: "仅静默计时", title: "关闭语义判断，仅按静默等待秒数合并" },
  ]);

  const PICKER_OPTIONS_LEGACY = Object.freeze([
    { value: "auto_jev", label: "优先 Laya 选", title: "Laya 启用时按消息语气动态挑选表情或跳过，不可用时回落固定表情" },
    { value: "static", label: "固定表情", title: "始终使用固定配置的 QQ 表情编号" },
  ]);

  const PICKER_OPTIONS_HYBRID = Object.freeze([
    { value: "auto_jev", label: "优先 Laya 选", title: "优先复用本轮 Laya 意图，可回退到单次 Laya 分类" },
    { value: "hybrid", label: "向量+Laya 混合", title: "向量匹配不确定时跳过，向量服务不可用时回退到 Laya" },
    { value: "embedding", label: "仅向量匹配", title: "使用向量挑选表情，无法确定时跳过" },
    { value: "static", label: "固定表情", title: "始终使用固定配置的 QQ 表情编号" },
  ]);

  const QQ_SEMANTICS_OPTIONS = Object.freeze([
    { value: "auto", label: "自动判定", title: "根据语境自动决定情感保留或轻量处理提示" },
    { value: "emotional_keep", label: "情感保留", title: "按语气贴情感气泡表情并在回复后保留" },
    { value: "processing_ack", label: "处理中提示", title: "始终贴固定表情并在回复后撤回（屏蔽动态选表情）" },
  ]);

  const GROUP_TALK_VALUE_OPTIONS = Object.freeze([
    { value: 0, label: "仅点名 (0)", title: "仅在被 @、引用或直接点名时回复" },
    { value: 0.15, label: "安静 (0.15)", title: "安静旁听 · 偶尔搭话" },
    { value: 0.35, label: "自然适中 (0.35)", title: "自然适中 · 推荐" },
    { value: 0.6, label: "热心活跃 (0.60)", title: "热心活跃参与群聊" },
  ]);

  const GROUP_INTERJECT_STYLE_OPTIONS = Object.freeze([
    { value: "classic", label: "经典静态", title: "沿用固定最短间隔与硬上限（旧默认）" },
    { value: "tsundere_restrained", label: "傲娇克制", title: "傲娇高冷克制档：约 10 次/天软上限 · 18 分钟基准冷却 · 动态衰减 + reply_now 自然度门槛" },
    { value: "natural_peer", label: "自然群友", title: "约 18 次/天软上限 · 8 分钟基准冷却 · 动态衰减" },
    { value: "lively_peer", label: "活跃接梗", title: "约 32 次/天软上限 · 3 分钟基准冷却 · 动态衰减" },
    { value: "custom", label: "自定义", title: "完全遵循群聊参与里的自由参数" },
  ]);

  const GROUP_REPEAT_ENGINE_OPTIONS = Object.freeze([
    { value: "probability", label: "固定概率", title: "完全按群复读固定概率触发，不额外调用 Laya" },
    { value: "auto_jev", label: "自动优先 Laya", title: "优先由 Laya 语义评估复读玩梗与打断时机，离线时平滑回退概率" },
    { value: "laya_only", label: "仅 Laya 语义", title: "仅在 Laya 语义确认合适时才跟读或打断，彻底屏蔽纯概率随机触发" },
  ]);

  const PICKER_OPTIONS = PICKER_OPTIONS_LEGACY;

  const VOICE_ASMR_MODE_LABELS = Object.freeze({
    auto: "自动感知",
    always: "始终贴耳",
    manual: "仅显式请求",
  });

  const QQ_CHANNEL_SCOPE_LABELS = Object.freeze({
    group_only: "仅群聊",
    all: "群聊与私聊",
  });

  const POKE_RESPONSE_MODE_LABELS = Object.freeze({
    independent: "独立判定",
    weighted_pool: "按权重抽取",
    after_reply_legacy: "先回再戳",
  });

  const MC_RECALL_MODE_LABELS = Object.freeze({
    auto: "自动（优先 Laya，超时降级规则）",
    laya_only: "仅 Laya 语义判定",
    rules_only: "仅本地 0ms 规则",
    off: "已关闭",
  });

  const MC_WRITE_GATE_LABELS = Object.freeze({
    auto_jev: "优先 Laya 轻量筛选",
    rules_only: "仅本地 0ms 规则",
  });

  const VIDEO_WATCH_SCENE_LABELS = Object.freeze({
    comment_reply: "评论回复",
    topic_switch: "切题判断",
    pause_check: "暂停确认",
    danmaku_react: "弹幕互动",
    danmaku_reply: "弹幕回应",
    reaction: "观看反应",
    watch_reaction: "观看反应",
    proactive_comment: "主动插话",
    scene_change: "画面切换",
    clip_highlight: "高能片段",
    summary: "观后总结",
    followup: "观后追问",
    mute_check: "静默确认",
    skip_check: "跳过判断",
    recommend: "选片推荐",
    role_gate: "作息与状态门禁",
    candidate_triage: "候选批排与封面预审",
    taste_and_gate: "喜好校准与记忆门禁",
    comment_gate: "评论前置分流",
    memory_recall: "看片记忆召回",
    digest_refresh: "历史摘要刷新选优",
  });

  function localizeVideoWatchScene(key) {
    const clean = String(key || "").trim();
    if (!clean) return "";
    return VIDEO_WATCH_SCENE_LABELS[clean.toLowerCase()] || clean.replace(/_/g, " ");
  }

  function localizeEcoGate(raw) {
    const clean = String(raw || "").trim();
    if (!clean) return "优先 Laya 轻量筛选";
    const lower = clean.toLowerCase();
    return MC_WRITE_GATE_LABELS[lower] || MC_RECALL_MODE_LABELS[lower] || ENGINE_LABELS[lower] || clean;
  }

  function localizeEcoAdapter(raw) {
    const clean = String(raw || "").trim();
    if (!clean) return "";
    const lower = clean.toLowerCase();
    return MODE_LABELS[lower] || ENGINE_LABELS[lower] || MC_WRITE_GATE_LABELS[lower] || clean;
  }

  const LAYA_TIER_PROFILES = Object.freeze({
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
  });

  function resolveActiveLayaTier(layaData) {
    if (!layaData || typeof layaData !== "object") return LAYA_TIER_PROFILES.compact_4b;
    if (layaData.capability_tier && LAYA_TIER_PROFILES[layaData.capability_tier]) {
      return LAYA_TIER_PROFILES[layaData.capability_tier];
    }
    const mode = String(layaData.mode || "local").trim().toLowerCase();
    const fmt = String(layaData.request_format || "native").trim().toLowerCase();
    const endpoint = String(layaData.endpoint || "").trim().toLowerCase();
    const pid = String(layaData.astrbot_provider_id || "").trim();
    let model = String(layaData.remote_model || "").trim();
    let prov = null;
    if (mode === "astrbot") {
      const providers = Array.isArray(layaData.astrbot_decision?.providers) ? layaData.astrbot_decision.providers : [];
      const targetId = pid || String(layaData.astrbot_decision?.default_provider_id || "").trim();
      prov = providers.find(p => String(p?.id || "") === targetId) || providers.find(p => p?.is_default) || providers[0] || null;
      if (prov) model = String(prov.model || prov.model_name || model || "").trim();
    }
    const modelLower = model.toLowerCase();
    const tail = modelLower.split("/").pop() || "";
    const pType = String(prov?.type || prov?.provider_type || "").toLowerCase();
    const origin = `${endpoint} ${String(prov?.api_base || prov?.endpoint || "").toLowerCase()} ${pid.toLowerCase()} ${String(prov?.id || "").toLowerCase()}`;
    if (mode === "local" || mode === "workers_ai" || fmt === "cloudflare") return LAYA_TIER_PROFILES.compact_4b;
    if (origin.includes("tokenrhythm") || modelLower.includes("tokenrhythm") || modelLower.includes("neohorse") || modelLower.includes("4b")) {
      return LAYA_TIER_PROFILES.compact_4b;
    }
    if (mode === "gemini_decision" || modelLower.includes("gemini-decision") || modelLower.includes("gemini_decision") || pType.includes("gemini_decision") || prov?.supports_multimodal === true) {
      return LAYA_TIER_PROFILES.gemini_decision;
    }
    const isOfficialJev = Boolean(tail) && !modelLower.includes("local") && !modelLower.includes("onnx") && tail !== "multilingual"
      && (tail === "jev" || tail.startsWith("jev-") || tail === "decider" || tail.startsWith("decider-"));
    if ((mode === "remote" || mode === "jev" || mode === "astrbot") && isOfficialJev) {
      return LAYA_TIER_PROFILES.official_jev;
    }
    return LAYA_TIER_PROFILES.compact_4b;
  }

  function advancedReadoutText(spec, value) {
    if (!spec) return "";
    if (!spec.unit) return formatAdvancedValue(spec, value);
    const num = Number(value);
    if (Number.isFinite(num) && num === 0) {
      if (spec.autoTierKey) {
        const layaData = state?.snapshots?.laya?.phase === "ready" ? state.snapshots.laya.data : null;
        const profile = resolveActiveLayaTier(layaData);
        const autoVal = profile[spec.autoTierKey];
        if (Number.isFinite(Number(autoVal))) return `自动（${profile.shortLabel} ${autoVal} 条）`;
        return "自动";
      }
      if (spec.id === "followup_confidence_threshold") return "已关闭";
    }
    return "";
  }

  const DEFAULT_INTENT_HEAD_COUNT = 22;

  const BOOL_OPTIONS = Object.freeze([
    { value: true, label: "开启", title: "启用该项 Laya 语义判断" },
    { value: false, label: "关闭", title: "关闭该项语义判断，仅走本地规则" },
  ]);

  const LAYER_META = Object.freeze({
    global: { id: "global", layer: "global", label: "全局", summaryLabel: "全局", tone: "global" },
    role: { id: "role", layer: "role", label: "角色默认", summaryLabel: "角色默认", tone: "role" },
    window: { id: "window", layer: "window", label: "本会话覆盖", summaryLabel: "本会话", tone: "window" },
  });

  const LAYA_SOURCE_LABELS = Object.freeze({
    conversation: "实际对话",
    dashboard_preview: "页面预览",
    probe: "连接测试",
    dry_run: "试测沙盒",
    dry_run_bundle: "试测沙盒（意图汇总）",
    dry_run_harassment: "试测沙盒（防骚扰分诊）",
    dry_run_qq_reaction: "试测沙盒（QQ 贴表情）",
    dry_run_private_closing: "试测沙盒（私聊收尾）",
    dry_run_private_reply_decision: "试测沙盒（私聊接话判断）",
    dry_run_group_repeat: "试测沙盒（群复读跟风）",
    dry_run_compare_bundled: "试测沙盒（合并对比）",
    dry_run_group_view_rhythm: "试测沙盒（群聊观望节奏）",
    dry_run_post_reply_sticker: "试测沙盒（回复后表情补片）",
    dry_run_temporal_recall_scope: "试测沙盒（时间回溯识别）",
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
    group_view_rhythm: "群聊自然看群观望节奏",
    post_reply_sticker: "回复后极速表情补片护栏",
    temporal_recall_scope: "时间回溯跨度识别",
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
    "memory_companion.summary_worthiness_gate": "记忆摘要价值筛查（外部记忆插件）",
    "memory_companion.temporal_recall_scope": "记忆时间回溯判定（外部记忆插件）",
    "memory_companion.write_gate": "记忆写入微门控（外部记忆插件）",
    "memory_companion.write_gates": "记忆写入微门控（外部记忆插件）",
    "memory_companion.write_gate.summary_narrative_frame": "记忆摘要叙事框架门控（外部记忆插件）",
    "memory_companion.write_gate.write_salience": "记忆写入显著度门控（外部记忆插件）",
    "memory_companion.write_gate.scar_scene_policy": "敏感心事留痕门控（外部记忆插件）",
    external_plugin: "跨插件语义总线",
    laya_gate: "通用 Laya 门控",
  });

  const REASON_LABELS = Object.freeze({
    laya_disabled: "全局 Laya 未开启",
    laya_not_configured: "Laya 服务地址未配置",
    laya_endpoint_missing: "未填写 Laya 远程服务地址",
    laya_endpoint_invalid: "Laya 服务地址格式无效",
    endpoint_missing: "未填写远程服务地址",
    laya_circuit_open: "熔断冷却中（已自动跳过）",
    circuit_open: "熔断冷却中（已自动跳过）",
    breaker_open: "熔断冷却中（已自动跳过）",
    turn_intent_bundle_disabled: "单次意图汇总加速未开启",
    laya_inference_timeout: "Laya 推理超时，已安全回退",
    laya_transport_failed: "Laya 网络连接失败，已安全回退",
    laya_auth_failed: "Laya 密钥鉴权失败，请核对凭据",
    laya_http_error: "Laya 远端服务返回异常状态",
    laya_skipped: "本轮已按规则跳过 Laya 调用",
    laya_response_invalid: "Laya 响应格式无效，已安全降级",
    laya_contract_invalid: "Laya 返回选项超出约定范围，已安全降级",
    laya_facts_invalid: "输入上下文格式不符合要求",
    laya_gpu_unavailable: "当前环境无可用 CUDA 显卡",
    laya_package_missing: "未安装本地 Laya 依赖包",
    laya_model_path_invalid: "本地 Laya 模型目录不完整",
    laya_initialization_failed: "本地 Laya 模型初始化失败",
    laya_inference_failed: "Laya 本地推理异常，已安全回退",
    laya_astrbot_provider_error: "AstrBot 判断模型调用异常",
    laya_unavailable: "Laya 服务暂不可用",
    laya_custom_questions_unsupported: "当前后端暂不支持自定义语义提问",
    onnx_unavailable: "本地 ONNX 模型未就绪",
    model_dir_missing: "未配置本地 ONNX 模型目录",
    dependencies_missing: "缺少 ONNX 运行依赖",
    gpu_unavailable: "当前环境无 CUDA 支持",
    package_missing: "未安装本地 Laya 依赖包",
    rules_only: "已配置为仅本地规则",
    private_only: "仅私聊场景适用",
    group_only: "仅群聊场景适用",
    parent_disabled: "对应父功能未开启",
    timeout: "请求超时，已安全回退",
    TimeoutError: "请求超时，已安全回退",
    CancelledError: "请求已取消",
    ConnectionError: "网络连接异常，已安全回退",
    dry_run_unavailable: "后端未开启试测接口",
    group_only_role_unavailable: "纯群聊角色不适用空间配置",
    user_text_only_request: "用户明确要求纯文字，抑制多媒体",
    explicit_voice_request: "用户明确要求发送语音",
    explicit_sticker_request: "用户明确要求发送表情包",
    singing_override: "唱歌场景保持语音发送",
    diagnostic_bypass: "诊断模式直通",
    code_block: "包含代码块，抑制表情包",
    stack_trace: "包含报错堆栈，抑制表情包",
    technical_troubleshooting: "技术排查语境，抑制表情包",
    serious_conflict: "严肃或冲突语境，抑制表情包",
    lengthy_structured_explanation: "长篇结构化说明，抑制表情包",
    budget_too_short: "剩余等待预算较短，直接放行",
    empty: "消息为空",
    terminal_punctuation: "句末带完整标点，直接放行",
    long_complete: "文本较长且完整，直接放行",
    dialogue_needs_reply: "语境需要回应，安全回落直接回复",
    explicit_or_non_text: "明确提问、请求或非纯文本，直通回复",
    low_confidence: "置信度低于阈值，保守直接回复",
    group_talk_value_disabled: "群聊自然活跃度当前为 0（未开启自然看群）",
    post_reply_sticker_disabled: "群聊回复后顺手配表情包未开启",
    temporal_recall_scope_unavailable: "当前后端暂未开启时间回溯跨度识别",
  });

  const STATUS_LABELS = Object.freeze({
    ok: "正常完成",
    skipped: "已跳过",
    failed: "已降级失败",
    error: "请求异常",
    timeout: "超时回退",
    fallback: "已降级",
  });

  const VERDICT_LABELS = Object.freeze({
    // 私聊防抖
    complete: "已说完",
    unfinished: "待补话",
    uncertain: "语意未明",
    // 防骚扰语义分诊
    safe: "正常放行",
    playful: "友好玩笑",
    boundary_push: "边界试探",
    harassment: "拦截骚扰",
    // 日常防单调节奏
    casual_banter: "轻松闲聊",
    emotional_comfort: "情绪陪伴",
    practical_task: "务实问答",
    brief_ack: "简短附和",
    // 多模态门控
    appropriate: "适合附带媒体",
    inappropriate: "建议抑制媒体",
    // QQ 预回应贴表情
    static: "固定表情",
    thinking: "贴思考表情",
    ok: "贴收到表情",
    thumbs_up: "贴赞同表情",
    celebrate: "贴庆祝表情",
    surprised: "贴惊讶表情",
    smile: "贴微笑表情",
    skip: "跳过贴表情",
    // 私聊收尾守卫
    continue_chat: "继续对话",
    natural_close: "自然收尾",
    soft_ack_close: "轻声收尾",
    // 群聊提问与兴趣复核
    reply: "正常回应",
    interject: "轻量插话",
    clarify: "确认对象",
    wait: "继续等待",
    silent: "保持旁听",
    reply_now: "自然合适（此刻接话）",
    stay_silent: "保持旁听（暂不插话）",
    // 群聊复读跟风
    join_meme: "可跟风玩梗",
    interrupt_playful: "俏皮打断",
    skip_serious: "严肃不跟风",
    // 通用与单次意图汇总头
    skipped: "已跳过",
    fallback: "已降级",
    failed: "已降级失败",
    casual: "日常闲聊",
    serious: "严肃认真",
    distressed: "情绪低落",
    hostile: "明显排斥",
    warm: "亲近温和",
    neutral: "平和客观",
    stressed: "紧绷压力",
    upset: "委屈烦躁",
    distant: "偏冷疏离",
    none: "无需求",
    light: "轻量回忆",
    deep: "深度回忆",
    "recall:none": "无需回忆",
    "recall:light": "轻量回忆",
    "recall:deep": "深度回忆",
    text_only: "仅文字",
    voice: "语音",
    voice_sing: "唱歌语音",
    image_gen: "画图配图",
    image_edit: "改图",
    sticker: "表情包",
    qq_bubble_react: "气泡贴表情",
    opt_out: "停用表情包",
    opt_in: "恢复表情包",
    explicit_request: "明确请求",
    normal: "常规",
    urgent: "紧急",
    quiet_respect: "安静不打扰",
    continue: "继续对话",
    closing: "自然收尾",
    playful_goodnight: "调皮道晚安",
    calm: "平和",
    playful_tease: "轻松打趣",
    heated: "讨论热烈",
    help_request: "明确求助",
    // 群聊观望节奏 / 回复后表情补片 / 时间回溯跨度
    natural_view: "允许自然看群",
    wait_observe: "观望等待（12s）",
    skip_quiet: "安静跳过",
    allow_sticker: "允许顺手补表情",
    suppress_sticker: "护栏抑制补发",
    disabled: "未启用",
    recent: "近期（刚才/今天）",
    recent_moments: "刚刚片刻前",
    today_morning: "今天早上",
    today_noon: "今天中午",
    today_afternoon: "今天下午",
    today_evening: "今天晚上",
    today_all: "今天全天",
    yesterday: "昨天",
    recent_days: "最近几天",
    last_week: "近一周",
    last_month: "近一月",
    specific_past: "更早特定往事",
    long_ago: "较早以前",
    any: "全时段检索",
    no_time_cue: "无明确时间跨度",
  });

  const CLOSING_CATEGORY_LABELS = Object.freeze({
    goodnight: "晚安道别",
    farewell: "告别辞",
    thanks: "致谢收尾",
    ack: "简短应答",
    morning: "早安问候",
    affection: "亲昵道别",
  });

  const ENGINE_LABELS = Object.freeze({
    laya: "Laya",
    onnx: "本地 ONNX",
    rules: "本地规则",
    llm: "轻量 LLM",
    skipped: "已跳过",
    none: "未触发",
  });

  const SANDBOX_EXAMPLES = Object.freeze([
    { text: "等下我再发个图", tag: "补话防抖", scope: "private" },
    { text: "晚安啦明天见", tag: "私聊收尾", scope: "private" },
    { text: "哈哈哈哈笑死我了", tag: "轻松氛围", scope: "group" },
    { text: "别发表情包了", tag: "多模态边界", scope: "private" },
  ]);

  const SUPER_POKE_TRIGGER_OPTIONS = Object.freeze([
    { value: "laya_semantic", label: "Laya 语义", title: "Laya 语义识别撒娇/调皮气氛时自然触发五连戳" },
    { value: "hybrid", label: "语义 + 概率", title: "Laya 语义识别与固定彩蛋概率同时生效" },
    { value: "probability", label: "仅固定概率", title: "完全按彩蛋百分比概率触发" },
  ]);
  const BANTER_THINKING_LABELS = Object.freeze({
    inherit: "跟随默认",
    low: "低思考",
    minimal: "极简思考",
    off: "关闭思考",
  });
  const BANTER_THINKING_ORDER = Object.freeze(["inherit", "low", "minimal", "off"]);

  // Engine selection must not change how often the role speaks or sends media.
  const PRESERVE_BEHAVIOR = Object.freeze({
    group_talk_value: undefined,
    group_natural_view_without_laya_enabled: undefined,
    group_laya_peer_framing_enabled: undefined,
    group_eavesdrop_non_recipient_framing_enabled: undefined,
    group_post_gen_freshness_gate_enabled: undefined,
    group_voluntary_silence_enabled: undefined,
    group_interject_style_preset: undefined,
    group_interject_dynamic_decay_enabled: undefined,
    "runtime.group_banter_fast_path_enabled": undefined,
    "runtime.post_reply_sticker_enabled": undefined,
    "qq_pre_reply_reaction.semantics_mode": undefined,
    enable_llm_proactive_persona_judge: undefined,
    busy_reply_gate_enabled: undefined,
    "poke.context_reply_enabled": undefined,
    "poke.super_poke_enabled": undefined,
    "poke.super_poke_trigger_mode": undefined,
  });
  const PRESETS = Object.freeze([
    {
      id: "auto_laya",
      label: "全链路自动优先 Laya（推荐）",
      shortLabel: "自动优先 Laya",
      badge: "推荐",
      description: "所有支持模块优先走 Laya / JEV 毫秒判断，并开启单次意图汇总加速；离线时静默回退本地规则。",
      targets: Object.freeze({
        ...PRESERVE_BEHAVIOR,
        turn_intent_bundle_enabled: true,
        private_debounce_semantic_mode: "laya",
        private_reply_decision_enabled: true,
        group_wakeup_semantic_review_enabled: true,
        group_repeat_decision_engine: "auto_jev",
        judge_enabled: true,
        passive_cadence_engine: "auto_jev",
        multimodal_gate_engine: "auto_jev",
        voice_gate_engine: "auto_jev",
        sticker_gate_engine: "auto_jev",
        visual_gate_engine: "auto_jev",
        "qq_pre_reply_reaction.picker_mode": "auto_jev",
        proactive_cadence_engine: "auto_jev",
        qzone_gate_engine: "auto_jev",
        background_gate_engine: "auto_jev",
        "poke.poke_decision_engine": "auto_jev",
      }),
    },
    {
      id: "light_llm",
      label: "全链路轻量 LLM 辅助",
      shortLabel: "轻量 LLM 辅助",
      badge: "通用模型",
      description: "多模式门控切到任务路由轻量 LLM，防骚扰开启语义分诊；无需部署独立 Laya 服务。",
      targets: Object.freeze({
        ...PRESERVE_BEHAVIOR,
        turn_intent_bundle_enabled: false,
        private_debounce_semantic_mode: "off",
        private_reply_decision_enabled: false,
        group_wakeup_semantic_review_enabled: false,
        group_repeat_decision_engine: "probability",
        judge_enabled: true,
        passive_cadence_engine: "llm",
        multimodal_gate_engine: "llm",
        voice_gate_engine: "llm",
        sticker_gate_engine: "llm",
        visual_gate_engine: "llm",
        "qq_pre_reply_reaction.picker_mode": "static",
        proactive_cadence_engine: "llm",
        qzone_gate_engine: "llm",
        background_gate_engine: "llm",
        "poke.poke_decision_engine": "llm",
      }),
    },
    {
      id: "rules_only",
      label: "全链路仅本地 0ms 规则",
      shortLabel: "仅本地 0ms 规则",
      badge: "零外部调用",
      description: "全部切为本地规则或固定行为，彻底关闭包括私聊接话判断在内的 Laya / 轻量 LLM 辅助决策调用。",
      targets: Object.freeze({
        ...PRESERVE_BEHAVIOR,
        turn_intent_bundle_enabled: false,
        private_debounce_semantic_mode: "off",
        private_reply_decision_enabled: false,
        group_wakeup_semantic_review_enabled: false,
        group_repeat_decision_engine: "probability",
        judge_enabled: false,
        passive_cadence_engine: "rules_only",
        multimodal_gate_engine: "rules_only",
        voice_gate_engine: "rules_only",
        sticker_gate_engine: "rules_only",
        visual_gate_engine: "rules_only",
        "qq_pre_reply_reaction.picker_mode": "static",
        proactive_cadence_engine: "rules_only",
        qzone_gate_engine: "rules_only",
        background_gate_engine: "rules_only",
        "poke.poke_decision_engine": "rules_only",
      }),
    },
  ]);

  const MEDIA_GATE_FIELDS = new Set(["voice_gate_engine", "sticker_gate_engine", "visual_gate_engine"]);
  const SWITCH_GROUPS = Object.freeze([
    {
      id: "dialogue",
      icon: "messages-square",
      title: "对话与防抖",
      subtitle: "控制单次意图汇总加速、私聊连续输入合并、私聊接话判断、群聊候选复核与防骚扰边界分诊",
      switches: Object.freeze([
        {
          id: "turn_intent_bundle_enabled",
          source: "laya",
          field: "turn_intent_bundle_enabled",
          scopeType: "global",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "单次意图汇总加速",
          codeLabel: "turn_intent_bundle_enabled",
          tooltip: "按场景一次合并完成多项轻量语义判断，供下游十余处能力直接复用，省去重复请求；防抖、图审等不同阶段门控仍按各自时机独立执行。",
          description: "同阶段多头合并单次推理，并行输出语气、姿态、记忆与收尾等全部语义判断维度，显著降低多次往返延迟。",
          jump: { next: "manage", tab: "models", subtab: "laya", label: "连接与调优", dualReason: "检查单次意图汇总连接、批量预算与调用日志" },
        },
        {
          id: "private_debounce_semantic_mode",
          source: "reply",
          field: "private_debounce_semantic_mode",
          scopeType: "reply_private",
          kind: "enum",
          options: DEBOUNCE_OPTIONS,
          title: "私聊连续输入语义补话",
          description: "对方分多条发消息时，判断这句是否还没说完，避免抢话打断。",
          jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
        },
        {
          id: "private_reply_decision_enabled",
          source: "reply",
          field: "private_reply_decision_enabled",
          scopeType: "reply_private",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "私聊决定是否回复 / 等待",
          description: "收到纯文本私聊时由 Laya 判断立即回复、短暂等待补充还是礼貌静默，减少抢话与无意义刷屏。",
          jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
        },
        {
          id: "group_wakeup_semantic_review_enabled",
          source: "reply",
          field: "group_wakeup_semantic_review_enabled",
          scopeType: "reply_group",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "群聊提问与兴趣复核",
          description: "对灰区群聊提问和兴趣候选做 Laya 二次复核，减少误插话。",
          jump: { next: "manage", tab: "decision", subtab: "response", label: "回应判断" },
        },
        {
          id: "group_talk_value",
          source: "reply",
          field: "group_talk_value",
          scopeType: "reply_group",
          kind: "talk_value",
          options: GROUP_TALK_VALUE_OPTIONS,
          min: 0,
          max: 1,
          step: 0.05,
          title: "群聊自然旁听与搭话活跃度",
          codeLabel: "group_talk_value",
          description: "没人专门 @ 她时，她有多大兴致顺便看一眼群里在聊什么、遇到合适话头随口接一句；自带轮数冷却，不会连着抢话刷屏。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        },
        {
          id: "group_natural_view_without_laya_enabled",
          source: "reply",
          field: "group_natural_view_without_laya_enabled",
          scopeType: "reply_group",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "未开 Laya 时也保留低频自然看群",
          codeLabel: "group_natural_view_without_laya_enabled",
          description: "默认关闭。只在未启用 Laya 时允许低频旁听，活跃度上限为 0.15。已启用但本轮判断失败时，仅由自然旁听触发的消息会保持静默。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        },
        {
          id: "group_laya_peer_framing_enabled",
          source: "reply",
          field: "group_laya_peer_framing_enabled",
          scopeType: "reply_group",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "Laya 群友同辈视角（去助手审题感）",
          codeLabel: "group_laya_peer_framing_enabled",
          description: "让 Laya 以同群群友而非后台客服的视角理解上下文与接话时机，与「灵动升级」和「群聊参与」双向同步。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        },
        {
          id: "group_eavesdrop_non_recipient_framing_enabled",
          source: "reply",
          field: "group_eavesdrop_non_recipient_framing_enabled",
          scopeType: "reply_group",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "群聊非点名旁听防误认护栏（Zone C）",
          codeLabel: "group_eavesdrop_non_recipient_framing_enabled",
          description: "仅在未点名主动群聊插话时在用户侧注明原句是对群友说的而非质问你，自然接梗吐槽而不防御自证；零前缀缓存影响。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        },
        {
          id: "group_post_gen_freshness_gate_enabled",
          source: "reply",
          field: "group_post_gen_freshness_gate_enabled",
          scopeType: "reply_group",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "群聊生成后时效新鲜度复核（预 TTS 首泡门控）",
          codeLabel: "group_post_gen_freshness_gate_enabled",
          description: "未点名群聊回复在发送首泡与合成语音前由 Laya 复核原话题是否已刷走；过时则 0 文字 0 语音静默放弃，直接 @ 零延迟直通。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        },
        {
          id: "group_voluntary_silence_enabled",
          source: "reply",
          field: "group_voluntary_silence_enabled",
          scopeType: "reply_group",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "群聊主模型主动安静旁听",
          codeLabel: "group_voluntary_silence_enabled",
          description: "允许非点名被唤醒后，若发现当下不适合强行尬聊则主动安静旁听，避免硬接话。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        },
        {
          id: "group_interject_style_preset",
          source: "group_participation",
          field: "group_interject_style_preset",
          scopeType: "role",
          kind: "enum",
          options: GROUP_INTERJECT_STYLE_OPTIONS,
          title: "群聊主动插话风格档位（傲娇高冷克制档）",
          codeLabel: "group_interject_style_preset",
          description: "选择主动插话风格预设：支持「傲娇高冷克制档」（约 10 次/天软上限 + 18 分钟基准冷却 + 动态衰减 + reply_now 自然度评估），告别死板 2 次/天锁死。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        },
        {
          id: "group_interject_dynamic_decay_enabled",
          source: "group_participation",
          field: "group_interject_dynamic_decay_enabled",
          scopeType: "role",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "群聊主动插话动态衰减冷却与软上限",
          codeLabel: "group_interject_dynamic_decay_enabled",
          description: "开启后配合 Laya reply_now 自然度评估按近期频次指数拉长冷却，超过软上限后平滑提高自然度门槛而非硬封死。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        },
        {
          id: "group_repeat_decision_engine",
          source: "group_participation",
          field: "group_repeat_decision_engine",
          scopeType: "role",
          kind: "enum",
          options: GROUP_REPEAT_ENGINE_OPTIONS,
          title: "群复读触发决策方式",
          codeLabel: "group_repeat_decision_engine",
          description: "在固定概率、自动优先 Laya 与仅 Laya 语义间切换，纳入全链路一键预设并与「群聊参与 → 复读」实时同步。",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与 · 复读" },
        },
        {
          id: "runtime.group_banter_fast_path_enabled",
          source: "group_banter_fast_path",
          field: "group_banter_fast_path_enabled",
          scopeType: "global",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "群聊轻快纯聊通道（Laya 意图分流）",
          codeLabel: "runtime.group_banter_fast_path_enabled",
          description: "Laya 单次意图汇总判定为轻松闲聊且无需查记忆或调用工具时，自动下调思考深度或走轻量纯聊通道提速接梗；严肃/求助场景自动回退完整通道。",
          jump: { next: "manage", tab: "decision", subtab: "tempo", pageAnchor: "groupBanterFastPathSection", fallbackAnchor: "groupToolBudgetWorkspace", label: "纯聊通道" },
        },
        {
          id: "judge_enabled",
          source: "harassment",
          field: "judge_enabled",
          scopeType: "role",
          kind: "bool",
          options: BOOL_OPTIONS,
          privateOnly: true,
          title: "防骚扰边界语义分诊",
          description: "私聊入站四类边界分诊（友好玩笑不误拦，越界与骚扰按阶梯处置）。",
          jump: { next: "manage", tab: "decision", subtab: "guard", label: "防骚扰" },
        },
      ]),
    },
    {
      id: "expression",
      icon: "sliders-horizontal",
      title: "表达与多模态",
      subtitle: "统一调节日常节奏防单调、语音/配图触发门控与 QQ 预回应表情",
      switches: Object.freeze([
        {
          id: "passive_cadence_engine",
          source: "reply",
          field: "passive_cadence_engine",
          scopeType: "reply_both",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "日常对话防单调节奏",
          description: "避免连续反问、模板客服腔或机械开头，让日常回复节奏更自然。",
          jump: { next: "manage", tab: "expression", subtab: "style", label: "表达风格" },
        },
        {
          id: "multimodal_gate_engine",
          source: "reply",
          field: "multimodal_gate_engine",
          scopeType: "reply_both",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "语音 / 表情包 / 配图触发门控",
          description: "使用同一个引擎判断语音、表情包和配图的触发时机。",
          jump: { next: "manage", tab: "expression", subtab: "voice", label: "语音与触发" },
        },
        {
          id: "voice_gate_engine",
          source: "reply",
          field: "voice_gate_engine",
          scopeType: "reply_both",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "语音触发门控",
          description: "在合成语音前判断当下语境是否合适。",
          jump: { next: "manage", tab: "expression", subtab: "voice", label: "语音与触发" },
        },
        {
          id: "sticker_gate_engine",
          source: "reply",
          field: "sticker_gate_engine",
          scopeType: "reply_both",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "表情包触发门控",
          description: "在检索、复核并发送表情包前判断当下语境是否合适。",
          jump: { next: "manage", tab: "expression", subtab: "voice", label: "语音与触发" },
        },
        {
          id: "runtime.post_reply_sticker_enabled",
          source: "laya_runtime",
          field: "post_reply_sticker_enabled",
          scopeType: "global",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "群聊回复后顺手配表情包",
          codeLabel: "runtime.post_reply_sticker_enabled",
          description: "群里发完文字回复后，用本地表情库瞬间挑一张契合语气的表情包跟在后面（不额外调大模型；遇严肃安慰或对方不喜欢发表情时自动收手）。",
          jump: { next: "manage", tab: "expression", subtab: "voice", label: "语音与触发" },
        },
        {
          id: "visual_gate_engine",
          source: "reply",
          field: "visual_gate_engine",
          scopeType: "reply_both",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "配图触发门控",
          description: "在主动配图或生图前判断语义场景是否值得出图。",
          jump: { next: "manage", tab: "expression", subtab: "voice", label: "语音与触发" },
        },
        {
          id: "qq_pre_reply_reaction.picker_mode",
          source: "qq_reaction",
          field: "picker_mode",
          scopeType: "global",
          kind: "enum",
          options: PICKER_OPTIONS,
          title: "QQ 消息气泡贴回应（回复前）",
          description: "回复生成前按入站消息语气动态挑选贴表情（严肃语境自动跳过），或始终用固定表情。",
          jump: {
            next: "manage",
            tab: "expression",
            subtab: "platform",
            pageAnchor: "qqReactionPolicySection",
            fallbackAnchor: "pokePolicyWorkspace",
            label: "平台动作",
          },
        },
        {
          id: "qq_pre_reply_reaction.semantics_mode",
          source: "qq_reaction",
          field: "semantics_mode",
          scopeType: "global",
          kind: "enum",
          options: QQ_SEMANTICS_OPTIONS,
          title: "回复前贴表情语义模式",
          codeLabel: "qq_pre_reply_reaction.semantics_mode",
          description: "控制回复前气泡贴表情按情感保留还是仅作「处理中提示」并在回复后撤回（选处理中提示时会屏蔽动态挑表情）。",
          jump: {
            next: "manage",
            tab: "expression",
            subtab: "platform",
            pageAnchor: "qqReactionPolicySection",
            fallbackAnchor: "pokePolicyWorkspace",
            label: "平台动作",
          },
        },
      ]),
    },
    {
      id: "proactive",
      icon: "sun",
      title: "主动与生活",
      subtitle: "统一管理主动联系去 AI 味、QQ 空间动态分流与后台状态预筛",
      switches: Object.freeze([
        {
          id: "proactive_cadence_engine",
          source: "proactive",
          field: "proactive_cadence_engine",
          scopeType: "global",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "主动联系开场与去 AI 味节奏",
          description: "挑选更自然的开场姿态，筛查生硬模板感与重复套话。",
          jump: { next: "manage", tab: "contact", subtab: "", contactView: "sources", label: "主动联系" },
        },
        {
          id: "enable_llm_proactive_persona_judge",
          source: "proactive",
          field: "enable_llm_proactive_persona_judge",
          scopeType: "global",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "主动消息人格审校与 Laya 预筛总开关",
          codeLabel: "proactive.contact.enable_llm_proactive_persona_judge",
          description: "发主动消息前先做 Laya 毫秒预筛与人格自评，过滤生硬客服腔（豁免用途与缓存时长可在下方进阶抽屉微调）。",
          jump: { next: "manage", tab: "contact", subtab: "", contactView: "sources", label: "开口自评" },
        },
        {
          id: "busy_reply_gate_enabled",
          source: "busy_gate",
          field: "busy_reply_gate_enabled",
          scopeType: "role",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "忙碌延迟回复门控（消费 wake_urgency 意图头）",
          codeLabel: "conversation.busy_gate.busy_reply_gate_enabled",
          description: "角色处于忙碌日程时延迟回复，并借助 Laya wake_urgency 意图头放行紧急或重要消息。",
          jump: { next: "manage", tab: "contact", subtab: "", contactView: "gates", label: "忙碌门控" },
        },
        {
          id: "qzone_gate_engine",
          source: "qzone",
          field: "qzone_gate_engine",
          scopeType: "role",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "QQ 空间说说与评论分流",
          description: "控制生活说说发布前筛查、防小作文收短与低信息评论分流。",
          jump: { next: "manage", tab: "action", subtab: "", label: "行动与空间" },
        },
        {
          id: "background_gate_engine",
          source: "state",
          field: "background_gate_engine",
          scopeType: "role",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "后台状态维护预筛",
          description: "过滤寒暄与低价值对话，决定是否值得触发后台状态刷新（日记选材为 0ms 本地去重，不调用 Laya）。",
          jump: { next: "life", tab: "state", stateView: "home", stateField: "background_gate_engine", label: "状态设置" },
        },
      ]),
    },
    {
      id: "interaction",
      icon: "zap",
      title: "互动与自动联动",
      subtitle: "收到戳一戳的智能决策，以及随全局 Laya 自动联动的内置门控与意图包下游子系统",
      switches: Object.freeze([
        {
          id: "poke.poke_decision_engine",
          source: "poke",
          field: "poke_decision_engine",
          scopeType: "global",
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "收到戳一戳智能决策",
          description: "判断收到戳一戳时直接回戳、短句回应、即兴回复还是保持安静。",
          jump: {
            next: "manage",
            tab: "expression",
            subtab: "platform",
            pageAnchor: "pokePolicySection",
            fallbackAnchor: "pokePolicyWorkspace",
            label: "收到戳一戳",
          },
        },
        {
          id: "poke.context_reply_enabled",
          source: "poke",
          field: "context_reply_enabled",
          scopeType: "global",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "群聊拍一拍上下文接话",
          codeLabel: "poke.context_reply_enabled",
          description: "开启后，群里被拍一拍时 Laya 会结合最近几条群聊语境（poke_context_gate）决定要不要顺口接一句；关闭则只做基础拍一拍回应。",
          jump: {
            next: "manage",
            tab: "expression",
            subtab: "platform",
            pageAnchor: "pokePolicySection",
            fallbackAnchor: "pokePolicyWorkspace",
            label: "收到戳一戳",
          },
        },
        {
          id: "poke.super_poke_enabled",
          source: "poke",
          field: "super_poke_enabled",
          scopeType: "global",
          kind: "bool",
          options: BOOL_OPTIONS,
          title: "五连戳彩蛋反击",
          codeLabel: "poke.super_poke_enabled",
          description: "开启后，收到戳一戳时可根据氛围或概率触发俏皮五连反戳彩蛋（关闭时保留彩蛋参数）。",
          jump: {
            next: "manage",
            tab: "expression",
            subtab: "platform",
            pageAnchor: "pokePolicySection",
            fallbackAnchor: "pokePolicyWorkspace",
            label: "收到戳一戳",
          },
        },
        {
          id: "poke.super_poke_trigger_mode",
          source: "poke",
          field: "super_poke_trigger_mode",
          scopeType: "global",
          kind: "enum",
          options: SUPER_POKE_TRIGGER_OPTIONS,
          title: "五连戳彩蛋触发方式",
          codeLabel: "poke.super_poke_trigger_mode",
          description: "选择由 Laya 双头语义判断（poke_back_intensity）自然触发、语义加概率混合触发，或仅按固定彩蛋概率触发。",
          jump: {
            next: "manage",
            tab: "expression",
            subtab: "platform",
            pageAnchor: "pokePolicySection",
            fallbackAnchor: "pokePolicyWorkspace",
            label: "收到戳一戳",
          },
        },
      ]),
    },
  ]);

  const ALL_SWITCHES = Object.freeze(SWITCH_GROUPS.flatMap(group => group.switches));
  const SWITCH_BY_ID = Object.freeze(Object.fromEntries(ALL_SWITCHES.map(item => [item.id, item])));

  const COMPANION_SUB_SPECS = Object.freeze({
    "qq_pre_reply_reaction.enabled": Object.freeze({
      id: "qq_pre_reply_reaction.enabled",
      source: "qq_reaction",
      field: "enabled",
      scopeType: "global",
      kind: "bool",
      title: "启用回复前气泡贴表情",
      normalize: raw => raw === true,
    }),
    "qq_pre_reply_reaction.clear_after_reply": Object.freeze({
      id: "qq_pre_reply_reaction.clear_after_reply",
      source: "qq_reaction",
      field: "clear_after_reply",
      scopeType: "global",
      kind: "bool",
      title: "回复后自动撤回处理中表情",
      normalize: raw => raw === true,
    }),
    "qq_pre_reply_reaction.channel_scope": Object.freeze({
      id: "qq_pre_reply_reaction.channel_scope",
      source: "qq_reaction",
      field: "channel_scope",
      scopeType: "global",
      kind: "enum",
      title: "回复前贴表情适用渠道",
      normalize: raw => (String(raw || "").trim().toLowerCase() === "all" ? "all" : "group_only"),
    }),
    "qq_pre_reply_reaction.turn_note_enabled": Object.freeze({
      id: "qq_pre_reply_reaction.turn_note_enabled",
      source: "qq_reaction",
      field: "turn_note_enabled",
      scopeType: "global",
      kind: "bool",
      title: "向主模型告知已贴情感表情",
      normalize: raw => raw !== false,
    }),
    "group_banter_fast_path.thinking_mode": Object.freeze({
      id: "group_banter_fast_path.thinking_mode",
      source: "group_banter_fast_path",
      field: "group_banter_fast_path_thinking_mode",
      scopeType: "global",
      kind: "enum",
      title: "纯聊通道思考强度档位",
      normalize: raw => {
        const text = String(raw || "").trim().toLowerCase();
        return BANTER_THINKING_ORDER.includes(text) ? text : "inherit";
      },
    }),
    "group_wakeup_question_enabled": Object.freeze({
      id: "group_wakeup_question_enabled",
      source: "reply",
      field: "group_wakeup_question_enabled",
      scopeType: "reply_group",
      kind: "bool",
      title: "群聊提问前置唤醒",
      normalize: raw => raw === true,
    }),
    "group_wakeup_image_enabled": Object.freeze({
      id: "group_wakeup_image_enabled",
      source: "reply",
      field: "group_wakeup_image_enabled",
      scopeType: "reply_group",
      kind: "bool",
      title: "群聊图片前置唤醒",
      normalize: raw => raw === true,
    }),
    "group_wakeup_cold_group_enabled": Object.freeze({
      id: "group_wakeup_cold_group_enabled",
      source: "reply",
      field: "group_wakeup_cold_group_enabled",
      scopeType: "reply_group",
      kind: "bool",
      title: "冷群氛围前置唤醒",
      normalize: raw => raw === true,
    }),
    "private_closing_guard_enabled": Object.freeze({
      id: "private_closing_guard_enabled",
      source: "reply",
      field: "private_closing_guard_enabled",
      scopeType: "reply_private",
      kind: "bool",
      title: "启用私聊收尾沉默",
      normalize: raw => raw === true,
    }),
    "enable_group_repeat_follow": Object.freeze({
      id: "enable_group_repeat_follow",
      source: "group_participation",
      field: "enable_group_repeat_follow",
      scopeType: "role",
      kind: "bool",
      title: "启用群聊复读跟读",
      normalize: raw => raw === true,
    }),
    "enable_group_nsfw_private_fallback": Object.freeze({
      id: "enable_group_nsfw_private_fallback",
      source: "image_review",
      field: "enable_group_nsfw_private_fallback",
      scopeType: "role",
      kind: "bool",
      title: "启用群聊成图审核",
      normalize: raw => raw === true,
    }),
    "runtime.post_reply_sticker_placement_mode": Object.freeze({
      id: "runtime.post_reply_sticker_placement_mode",
      source: "laya_runtime",
      field: "post_reply_sticker_placement_mode",
      scopeType: "global",
      kind: "enum",
      title: "回复后表情插入位置",
      normalize: raw => (String(raw || "").trim().toLowerCase() === "natural_mixed" ? "natural_mixed" : "after_text"),
    }),
    "runtime.post_reply_sticker_inline_after_text": Object.freeze({
      id: "runtime.post_reply_sticker_inline_after_text",
      source: "laya_runtime",
      field: "post_reply_sticker_inline_after_text",
      scopeType: "global",
      kind: "bool",
      title: "回复后表情与文字同气泡发送",
      normalize: raw => raw === true,
    }),
    "runtime.post_reply_sticker_context_borrow_enabled": Object.freeze({
      id: "runtime.post_reply_sticker_context_borrow_enabled",
      source: "laya_runtime",
      field: "post_reply_sticker_context_borrow_enabled",
      scopeType: "global",
      kind: "bool",
      title: "回复后顺手借用近期群表情（偷图）",
      normalize: raw => raw === true,
    }),
    "runtime.post_reply_sticker_aesthetic_gate_enabled": Object.freeze({
      id: "runtime.post_reply_sticker_aesthetic_gate_enabled",
      source: "laya_runtime",
      field: "post_reply_sticker_aesthetic_gate_enabled",
      scopeType: "global",
      kind: "bool",
      title: "群聊借用表情画风美学把关",
      normalize: raw => raw !== false,
    }),
  });

  const DECISION_FIELD_SPECS = Object.freeze([
    { id: "decision_fields.turn_state", key: "turn_state", label: "判断是否说完", hint: "区分完整表达、明确补充中或暂不确定" },
    { id: "decision_fields.action", key: "action", label: "判断对话行为", hint: "决定回复、等待、静默、澄清或群聊插话（影响群前置门控）" },
    { id: "decision_fields.reply_intent", key: "reply_intent", label: "判断回复意图", hint: "区分回答、确认、追问、安慰、解释或总结（影响表达风格预判）" },
    { id: "decision_fields.reply_style", key: "reply_style", label: "判断表达风格", hint: "判断简洁、自然、详细、认真或轻松（影响风格预判与多模态）" },
    { id: "decision_fields.reply_form", key: "reply_form", label: "判断回复形式", hint: "决定文字、语音、文字加语音或图片倾向" },
    { id: "decision_fields.segment_mode", key: "segment_mode", label: "判断分段倾向", hint: "选择单条输出、自然分段或保持完整" },
    { id: "decision_fields.tool_need", key: "tool_need", label: "判断能力需求", hint: "仅提供能力需求提示，不负责授权或直接发起工具" },
  ]);

  const ADVANCED_CONTROLS = Object.freeze([
    {
      id: "harassment.judge_threshold",
      section: "harassment",
      source: "harassment",
      field: "judge_threshold",
      scopeType: "role",
      privateOnly: true,
      kind: "float",
      min: 0.05,
      max: 0.99,
      step: 0.01,
      decimals: 2,
      defaultValue: 0.7,
      unit: "",
      title: "防骚扰判定灵敏度",
      description: "Laya 边界语义分诊达到该置信度后才触发越界/骚扰拦截；数值越低越敏感，越高越保守（默认 0.70）。",
      jump: { next: "manage", tab: "decision", subtab: "guard", label: "防骚扰" },
    },
    {
      id: "private_reply_decision_min_confidence",
      section: "private_reply_decision",
      source: "reply",
      field: "private_reply_decision_min_confidence",
      scopeType: "reply_private",
      kind: "float",
      min: 0.5,
      max: 1.0,
      step: 0.05,
      decimals: 2,
      defaultValue: 0.7,
      unit: "",
      title: "私聊接话 · 最低把握",
      description: "判定等待或静默所需的最低置信把握，低于此值将保守直接回复（0.50–1.00，默认 0.70）。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "private_reply_decision_wait_seconds",
      section: "private_reply_decision",
      source: "reply",
      field: "private_reply_decision_wait_seconds",
      scopeType: "reply_private",
      kind: "int",
      min: 1,
      max: 90,
      step: 1,
      decimals: 0,
      defaultValue: 8,
      unit: "秒",
      title: "私聊接话 · 等待秒数",
      description: "判断对方尚未说完时额外等待补句的秒数，到期自动恢复回复（1–90 秒，默认 8 秒）。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "private_reply_decision_max_silent_per_hour",
      section: "private_reply_decision",
      source: "reply",
      field: "private_reply_decision_max_silent_per_hour",
      scopeType: "reply_private",
      kind: "int",
      min: 1,
      max: 12,
      step: 1,
      decimals: 0,
      defaultValue: 3,
      unit: "次/时",
      title: "私聊接话 · 每小时最多沉默",
      description: "单个私聊窗口每小时最多因简短附和而自动静默的次数上限（1–12 次，默认 3 次）。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "followup_confidence_threshold",
      section: "followup",
      source: "laya",
      field: "followup_confidence_threshold",
      scopeType: "global",
      kind: "int",
      min: 0,
      max: 100,
      step: 5,
      decimals: 0,
      defaultValue: 0,
      unit: "%",
      title: "群聊连续接话置信阈值",
      description: "0% 为关闭；仅约束非点名群聊续接。Laya 行动概率低于此阈值时自动改为旁听，建议从 40–55% 起校准。",
      jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
    },
    {
      id: "laya.decision_private_context_messages",
      section: "laya_context_windows",
      source: "laya",
      field: "decision_private_context_messages",
      scopeType: "global",
      kind: "int",
      min: 0,
      max: 40,
      zeroAsAutoMin: 4,
      autoTierKey: "privateMsgs",
      step: 1,
      decimals: 0,
      defaultValue: 0,
      unit: "条",
      title: "私聊决策历史条数上限",
      description: "0 = 自动按模型能力档位适配（Gemini Decision 16 条 / 官方原研 Jev 12 条 / 本地 4B 6 条）；手动范围 4–40 条，仅控制私聊主决策上下文。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "laya.decision_group_context_messages",
      section: "laya_context_windows",
      source: "laya",
      field: "decision_group_context_messages",
      scopeType: "global",
      kind: "int",
      min: 0,
      max: 60,
      zeroAsAutoMin: 8,
      autoTierKey: "groupMsgs",
      step: 1,
      decimals: 0,
      defaultValue: 0,
      unit: "条",
      title: "群聊决策历史条数上限",
      description: "0 = 自动按模型能力档位适配（Gemini Decision 28 条 / 官方原研 Jev 24 条 / 本地 4B 18 条）；手动范围 8–60 条，仅控制群聊主决策上下文。",
      jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
    },
    {
      id: "laya.decision_debounce_context_messages",
      section: "laya_subscene_context",
      source: "laya",
      field: "decision_debounce_context_messages",
      scopeType: "global",
      kind: "int",
      min: 0,
      max: 12,
      zeroAsAutoMin: 2,
      autoTierKey: "debounceMsgs",
      step: 1,
      decimals: 0,
      defaultValue: 0,
      unit: "条",
      title: "私聊防抖补话上下文条数",
      description: "0 = 自动（Gemini Decision 4 条 / 官方原研 Jev 4 条 / 本地 4B 2 条）；手动范围 2–12 条，独立覆盖不随私聊主旋钮联动。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "laya.decision_proactive_context_messages",
      section: "laya_subscene_context",
      source: "laya",
      field: "decision_proactive_context_messages",
      scopeType: "global",
      kind: "int",
      min: 0,
      max: 24,
      zeroAsAutoMin: 4,
      autoTierKey: "proactiveMsgs",
      step: 1,
      decimals: 0,
      defaultValue: 0,
      unit: "条",
      title: "主动消息预筛上下文条数",
      description: "0 = 自动（Gemini Decision 12 条 / 官方原研 Jev 10 条 / 本地 4B 6 条）；手动范围 4–24 条，独立覆盖不随私聊主旋钮联动。",
      jump: { next: "manage", tab: "contact", contactView: "sources", label: "主动联系" },
    },
    {
      id: "laya.decision_background_context_messages",
      section: "laya_subscene_context",
      source: "laya",
      field: "decision_background_context_messages",
      scopeType: "global",
      kind: "int",
      min: 0,
      max: 40,
      zeroAsAutoMin: 6,
      autoTierKey: "backgroundMsgs",
      step: 1,
      decimals: 0,
      defaultValue: 0,
      unit: "条",
      title: "后台状态与干预上下文条数",
      description: "0 = 自动（Gemini Decision 20 条 / 官方原研 Jev 16 条 / 本地 4B 12 条）；手动范围 6–40 条，独立覆盖后台状态预筛与角色干预窗口。",
      jump: { next: "life", tab: "state", stateView: "home", label: "状态设置" },
    },
    {
      id: "private_debounce_semantic.maximum_wait_ms",
      section: "semantic_debounce",
      source: "laya_runtime",
      field: "semantic_debounce_maximum_wait_ms",
      scopeType: "global",
      kind: "int",
      min: 10,
      max: 120000,
      step: 500,
      decimals: 0,
      defaultValue: 15000,
      unit: "毫秒",
      title: "语义补话最长等待时长",
      description: "同时作用于 Laya 与本地 ONNX 语义防抖：判定「对方还没说完」时累计最多等待的毫秒数（10–120000 毫秒，默认 15000）。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "private_debounce_semantic.threshold",
      section: "semantic_debounce",
      source: "laya_runtime",
      field: "semantic_debounce_threshold",
      scopeType: "global",
      kind: "float",
      min: 0.05,
      max: 1.0,
      step: 0.05,
      decimals: 2,
      defaultValue: 0.8,
      unit: "",
      title: "ONNX 语义防抖完整性门槛",
      description: "仅在切换为「本地 ONNX」防抖模式时生效：完整性打分低于此值认为话未说完并继续等待（0.05–1.00，默认 0.80）。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "private_debounce_semantic.inference_timeout_ms",
      section: "semantic_debounce",
      source: "laya_runtime",
      field: "semantic_debounce_inference_timeout_ms",
      scopeType: "global",
      kind: "int",
      min: 10,
      max: 10000,
      step: 100,
      decimals: 0,
      defaultValue: 1500,
      unit: "毫秒",
      title: "ONNX 语义防抖推理超时",
      description: "仅在「本地 ONNX」模式下生效：单次本地推理超过该毫秒数即放弃并回退普通静默防抖（10–10000 毫秒，默认 1500）。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "runtime.group_banter_fast_path_max_turns",
      section: "followup",
      source: "group_banter_fast_path",
      field: "group_banter_fast_path_max_turns",
      scopeType: "global",
      kind: "int",
      min: 12,
      max: 60,
      step: 1,
      decimals: 0,
      defaultValue: 30,
      unit: "轮",
      title: "群聊纯聊通道保留上下文轮数",
      description: "与「群聊轻快纯聊通道」联动：走轻量纯聊通道时最多保留的近景群聊轮数（12–60 轮，默认 30 轮）。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", pageAnchor: "groupBanterFastPathSection", fallbackAnchor: "groupToolBudgetWorkspace", label: "纯聊通道" },
    },
    {
      id: "group_conversation_followup_enabled",
      section: "followup",
      source: "reply",
      field: "group_conversation_followup_enabled",
      scopeType: "reply_group",
      kind: "bool",
      defaultValue: true,
      title: "群聊允许非点名连续续接",
      description: "与「群聊连续接话置信阈值」联动：开启后允许 Laya 在上一轮互动后的窗口期内判断自然续接。",
      jump: { next: "manage", tab: "decision", subtab: "response", label: "回应判断" },
    },
    {
      id: "group_conversation_followup_seconds",
      section: "followup",
      source: "reply",
      field: "group_conversation_followup_seconds",
      scopeType: "reply_group",
      kind: "int",
      min: 15,
      max: 1800,
      step: 5,
      decimals: 0,
      defaultValue: 120,
      unit: "秒",
      title: "群聊非点名续接有效时间",
      description: "距上次实际回复多少秒内仍允许非点名续接（15–1800 秒，默认 120 秒）。",
      jump: { next: "manage", tab: "decision", subtab: "response", label: "回应判断" },
    },
    {
      id: "group_conversation_followup_max_turns",
      section: "followup",
      source: "reply",
      field: "group_conversation_followup_max_turns",
      scopeType: "reply_group",
      kind: "int",
      min: 1,
      max: 12,
      step: 1,
      decimals: 0,
      defaultValue: 3,
      unit: "轮",
      title: "每次唤醒最多自动续接轮数",
      description: "单次被唤醒后允许自动非点名续接的最大轮数上限（1–12 轮，默认 3 轮）。",
      jump: { next: "manage", tab: "decision", subtab: "response", label: "回应判断" },
    },
    {
      id: "group_wakeup_debounce_pending_penalty",
      section: "followup",
      source: "reply",
      field: "group_wakeup_debounce_pending_penalty",
      scopeType: "reply_group",
      kind: "int",
      min: 0,
      max: 100,
      step: 5,
      decimals: 0,
      defaultValue: 65,
      unit: "%",
      title: "待回复期间兴趣降权比例",
      description: "群聊已有消息在等待回复期间，对新冒出兴趣话题的参与倾向降权百分比（0–100%，默认 65%）。",
      jump: { next: "manage", tab: "decision", subtab: "tempo", label: "参与节奏" },
    },
    {
      id: "runtime.post_reply_sticker_min_score",
      section: "post_reply_sticker",
      source: "laya_runtime",
      field: "post_reply_sticker_min_score",
      scopeType: "global",
      kind: "float",
      min: 0.0,
      max: 1.0,
      step: 0.02,
      decimals: 2,
      defaultValue: 0.74,
      unit: "",
      title: "顺手配表情最低契合度",
      description: "群聊文字回复与本地表情包的语义相似度达到此分数才允许补发；数值越低越容易配图，越高越克制（0.00–1.00，默认 0.74）。",
      jump: { next: "manage", tab: "expression", subtab: "voice", label: "语音与触发" },
    },
    {
      id: "runtime.post_reply_sticker_probability",
      section: "post_reply_sticker",
      source: "laya_runtime",
      field: "post_reply_sticker_probability",
      scopeType: "global",
      kind: "float",
      min: 0.0,
      max: 1.0,
      step: 0.02,
      decimals: 2,
      defaultValue: 0.38,
      unit: "",
      title: "顺手配表情触发概率",
      description: "语义契合度达标后按此概率补发表情包，避免每条文字回复都跟表情刷屏（0.00–1.00，默认 0.38）。",
      jump: { next: "manage", tab: "expression", subtab: "voice", label: "语音与触发" },
    },
    {
      id: "runtime.post_reply_sticker_aesthetic_min_alignment",
      section: "post_reply_sticker",
      source: "laya_runtime",
      field: "post_reply_sticker_aesthetic_min_alignment",
      scopeType: "global",
      kind: "float",
      min: 0.0,
      max: 1.0,
      step: 0.02,
      decimals: 2,
      defaultValue: 0.32,
      unit: "",
      title: "借用表情画风美学契合下限",
      description: "群聊顺手借用表情开启美学门禁时，借用表情与角色自有表情质心及当前语境的最低契合度（0.00–1.00，默认 0.32）。",
      jump: { next: "manage", tab: "decision", subtab: "laya", label: "Laya 控制中心" },
    },
    {
      id: "proactive_persona_judge_threshold",
      section: "proactive_image",
      source: "proactive",
      field: "proactive_persona_judge_threshold",
      scopeType: "global",
      kind: "int",
      min: 0,
      max: 100,
      step: 1,
      decimals: 0,
      defaultValue: 62,
      unit: "分",
      title: "主动开场人格自检及格分",
      description: "主动草稿经 Laya 预筛打分达到此分数即直接放行，跳过重型自评大模型（0–100 分，默认 62 分）。",
      jump: { next: "manage", tab: "contact", contactView: "sources", label: "开口自评" },
    },
    {
      id: "proactive_persona_judge_exempt_purposes",
      section: "proactive_image",
      source: "proactive",
      field: "proactive_persona_judge_exempt_purposes",
      scopeType: "global",
      kind: "str",
      maxLen: 256,
      defaultValue: "",
      placeholder: "例如 greeting,reminder,meal（留空不豁免）",
      title: "主动人格审校豁免用途",
      description: "逗号分隔的主动联系契机键（可选 affection、care、play、repair、chat、greeting、life、creation、news、followup、invitation、reminder、environment、meal、screen）；命中清单的草稿直接放行，不再重复走人格审校。",
      jump: { next: "manage", tab: "contact", contactView: "sources", label: "开口自评" },
    },
    {
      id: "proactive_persona_judge_cache_minutes",
      section: "proactive_image",
      source: "proactive",
      field: "proactive_persona_judge_cache_minutes",
      scopeType: "global",
      kind: "int",
      min: 0,
      max: 720,
      step: 15,
      decimals: 0,
      defaultValue: 180,
      unit: "分钟",
      title: "主动人格审校结果缓存时长",
      description: "相似主动开场审校结论的缓存有效分钟数（0–720 分钟，默认 180 分钟；0 关闭缓存）。",
      jump: { next: "manage", tab: "contact", contactView: "sources", label: "开口自评" },
    },
    {
      id: "group_nsfw_image_review_min_confidence",
      section: "proactive_image",
      source: "image_review",
      field: "group_nsfw_image_review_min_confidence",
      scopeType: "role",
      kind: "float",
      min: 0.0,
      max: 1.0,
      step: 0.05,
      decimals: 2,
      defaultValue: 0.7,
      unit: "",
      title: "群聊敏感图审核最低置信度",
      description: "多模态审图门控的安全判定最低把握，低于此值按未知或不安全保守处理（0.00–1.00，默认 0.70）。",
      jump: { next: "manage", tab: "output", outputTab: "visual", pageAnchor: "imageControlWorkspace", label: "成图审核" },
    },
    {
      id: "group_nsfw_image_review_timeout_seconds",
      section: "proactive_image",
      source: "image_review",
      field: "group_nsfw_image_review_timeout_seconds",
      scopeType: "role",
      kind: "float",
      min: 3.0,
      max: 30.0,
      step: 0.5,
      decimals: 1,
      defaultValue: 8.0,
      unit: "秒",
      title: "群聊敏感图审核超时上限",
      description: "多模态审图门控等待超时后按安全兜底策略转私聊或拦截（3.0–30.0 秒，默认 8.0 秒）。",
      jump: { next: "manage", tab: "output", outputTab: "visual", pageAnchor: "imageControlWorkspace", label: "成图审核" },
    },
    {
      id: "group_repeat_laya_confidence_threshold",
      section: "group_repeat",
      source: "group_participation",
      field: "group_repeat_laya_confidence_threshold",
      scopeType: "role",
      kind: "float",
      min: 0.30,
      max: 0.95,
      step: 0.05,
      decimals: 2,
      defaultValue: 0.60,
      unit: "",
      title: "群复读 Laya 触发置信门槛",
      description: "Laya 判定把握达到该门槛才允许跟读或打断，保持自然克制（0.30–0.95，默认 0.60）。",
      jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与 · 复读" },
    },
    {
      id: "group_repeat_interrupt_cooldown_minutes",
      section: "group_repeat",
      source: "group_participation",
      field: "group_repeat_interrupt_cooldown_minutes",
      scopeType: "role",
      kind: "int",
      min: 0,
      max: 60,
      step: 1,
      decimals: 0,
      defaultValue: 5,
      unit: "分钟",
      title: "群复读打断冷却间隔",
      description: "本群刚打断过一次复读后，至少间隔多少分钟才允许再次打断（0–60 分钟，0 为不限冷却，默认 5 分钟）。",
      jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与 · 复读" },
    },
    {
      id: "group_interject_reply_now_threshold",
      section: "group_repeat",
      source: "group_participation",
      field: "group_interject_reply_now_threshold",
      scopeType: "role",
      kind: "float",
      min: 0.15,
      max: 0.95,
      step: 0.02,
      decimals: 2,
      defaultValue: 0.58,
      unit: "",
      title: "群聊此刻插话自然度门槛（reply_now）",
      description: "Laya 评估此刻自然插话的最低自然度门槛（0.15–0.95，默认 0.58；傲娇高冷克制档建议 0.62）。",
      jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与 · 主动插话" },
    },
    ...DECISION_FIELD_SPECS.map(dim => ({
      id: dim.id,
      section: "decision_fields",
      source: "laya_decision_field",
      field: dim.key,
      scopeType: "global",
      kind: "bool",
      defaultValue: true,
      title: dim.label,
      description: dim.hint,
    })),
  ]);
  const ADVANCED_BY_ID = Object.freeze(Object.fromEntries(ADVANCED_CONTROLS.map(item => [item.id, item])));

  const AUTO_PIGGYBACK_GATES = Object.freeze([
    {
      id: "private_closing",
      label: "私聊收尾守卫",
      requirement: "Laya + 私聊收尾沉默",
      detail: "识别口语化道别与自然收尾，避免无休止来回道别。",
      jump: { next: "manage", tab: "decision", subtab: "safety", label: "沉默与安全" },
    },
    {
      id: "followup_guard",
      label: "中间追问分流",
      requirement: "随 Laya 自动启用",
      detail: "区分回复在途时的补充说明、新话题与单纯道别。",
    },
    {
      id: "group_repeat",
      label: "群聊复读跟风",
      requirement: "Laya + 群聊复读跟读",
      detail: "过滤哀悼、故障或严肃通知类刷屏，不合时宜时不跟风。",
      jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
    },
    {
      id: "image_review_gate",
      label: "成图内容审核",
      requirement: "多模态 Laya + 群聊成图审核",
      detail: "配置 Gemini Decision 等多模态后端时先走毫秒零输出预审。",
      jump: { next: "manage", tab: "output", outputTab: "visual", pageAnchor: "imageControlWorkspace", label: "成图审核" },
      multimodalJump: { next: "manage", tab: "models", subtab: "laya", label: "切换多模态 Laya", dualReason: "配置支持图文多模态判断的 Laya 接入方式", dualFocus: '[data-laya-field="mode"]' },
    },
    {
      id: "proactive_judge_prescreen",
      label: "主动开场与情绪余温预筛",
      requirement: "Laya + 主动联系与自评（软信号不硬 drop + 两段式余温 4 分类 JEV）",
      detail: "主动草稿先走快速软信号预筛，两段式情绪余温追问结合 JEV 4 分类识别接茬意图。",
      jump: { next: "manage", tab: "contact", contactView: "sources", label: "开口自评" },
      masterJump: { next: "manage", tab: "contact", contactView: "dial", label: "主动联系总开关" },
    },
    {
      id: "role_intervention",
      label: "角色维护路由",
      requirement: "Laya + 状态或日程维护",
      detail: "在后台维护路由与对话判断链路间复用全局 Laya 能力。",
      jump: { next: "life", tab: "state", stateView: "home", stateField: "enabled", label: "状态设置" },
    },
    {
      id: "conversation",
      label: "群聊核心 7 维接话决策",
      requirement: "Laya + 核心分类维度（decision_fields）",
      detail: "群聊按需并行输出是否说完、对话行为、回复意图、表达风格、回复形式、分段与能力需求 7 维判断。",
      openDrawer: "advanced_thresholds",
    },
    {
      id: "expression_style_preseal",
      label: "表达风格前置分类与向量召回",
      requirement: "Laya + 回复意图 / 表达风格维度（含 style_laya_selected_ids 精选钩子）",
      detail: "私聊与群聊预先判别意图与表达风格，驱动语义风格向量召回与多模态抑制；支持下游风格样本精选钩子。",
      openDrawer: "advanced_thresholds",
    },
    {
      id: "dsh_completion",
      label: "DSH 任务完成判断",
      requirement: "Laya + DSH 任务桥接（实验性）",
      detail: "开启 DSH 任务桥接后自动识别协作任务完成信号，驱动自然汇报。",
    },
    {
      id: "group_view_rhythm",
      label: "群聊观望节奏与自然看群",
      requirement: "Laya + 群聊自然活跃度（group_talk_value > 0）",
      detail: "开启自然看群后，Laya 返回 wait 时进入 12 秒观望计时（最多连等 3 次），无 Laya 时可按配置降级为低频自然看群。",
      scrollRow: "group_talk_value",
    },
    {
      id: "post_reply_sticker_guard",
      label: "回复后表情补片防踩雷护栏",
      requirement: "Laya 意图包 + 群聊回复后顺手配表情包",
      detail: "补发表情前实时消费 sticker_pref_signal 与 turn_posture，对方拒收或严肃语境下自动收手。",
      scrollRow: "runtime.post_reply_sticker_enabled",
    },
    {
      id: "memory_companion_gates",
      label: "记忆伴侣摘要与写入微门控",
      requirement: "Laya + 记忆伴侣（recall_gate / summary_worthiness / write_gates）",
      detail: "联动记忆伴侣的回忆门控、摘要价值筛查（batch_memory_worthy）与 4 项写入微门控，省下无效大模型总结调用。",
      scrollCard: "memory_companion_laya",
    },
    {
      id: "external_plugin",
      label: "跨插件决策总线（LayaDecisionPort）",
      requirement: "随 Laya 自动共享（recall_gate / summary_worthiness_gate / write_gates）",
      detail: "向记忆伴侣等兄弟插件零配置暴露共享推理端口，统一复用熔断保护与调用账本。",
    },
  ]);

  const TURN_INTENT_SUBSYSTEMS = Object.freeze([
    { id: "rest_wake_urgency", label: "睡眠 / 休息叫醒紧迫度", head: "wake_urgency" },
    { id: "busy_bypass", label: "忙碌延期绕过门控", head: "wake_urgency" },
    { id: "sticker_preference", label: "表情包退订 / 恢复 / 索取识别", head: "sticker_pref_signal" },
    { id: "post_reply_sticker", label: "群聊回复后极速表情补片护栏", head: "sticker_pref_signal · turn_posture · sticker_appropriate" },
    { id: "voice_lang_protect", label: "语音语种切换与纯文字保护", head: "voice_lang · media_request" },
    { id: "voice_asmr", label: "ASMR / 轻哄语音显式意图保护", head: "media_request" },
    { id: "image_explicit_protect", label: "显式生图 / 改图与求图防沉默", head: "media_request" },
    { id: "group_image_reference", label: "群聊 @ 追问近期图片指代", head: "group_image_reference" },
    { id: "group_social_fold", label: "群氛围、玩笑边界与关系网折叠", head: "group_mood · turn_posture · turn_tone" },
    { id: "reply_intent_style", label: "表达意图与语气风格预判（质心平滑向量召回）", head: "reply_intent · reply_style · expression_intent" },
    { id: "group_reply_now_naturalness", label: "群聊此刻插话自然度与动态衰减冷却", head: "reply_now · action" },
    { id: "affect_dynamics", label: "关系情感动力学互动信号", head: "affect_interaction_cue" },
    { id: "memory_cep_bus", label: "外部记忆召回桥与 CEP 语义总线", head: "memory_recall_need" },
    { id: "temporal_recall_scope", label: "时间回溯跨度识别（昨天 / 上周 / 很久以前）", head: "temporal_recall_scope" },
    { id: "memory_query_focus", label: "记忆检索焦点识别（事件 / 偏好 / 关系 / 约定）", head: "memory_query_focus" },
    { id: "host_tool_hints", label: "5 类宿主动作提示（撤回/递话/相机/闹钟/地图）", head: "host_tool_hint" },
    { id: "active_ext_control", label: "活跃扩展直觉控制（DSH 等原生扩展）", head: "active_extension_control" },
    { id: "screen_closing", label: "晚安后屏幕观察收尾识别", head: "private_closing_intent" },
    { id: "harassment_triage", label: "防骚扰边界语义分诊（顺带判断）", head: "harassment_triage" },
    { id: "qq_reaction_emoji", label: "QQ 预贴表情情绪择优（顺带判断）", head: "qq_reaction_emoji" },
    { id: "group_repeat_worthy", label: "群聊复读 / 凑热闹值得度（顺带判断）", head: "group_repeat_worthy" },
  ]);

  const PROACTIVE_EXEMPT_PURPOSE_KEYS = new Set([
    "affection", "care", "play", "repair", "chat", "greeting", "life",
    "creation", "news", "followup", "invitation", "reminder", "environment", "meal", "screen",
  ]);

  function validateProactiveExemptPurposes(raw) {
    const text = String(raw ?? "").trim();
    if (!text) return { ok: true, normalized: "" };
    if (text.length > 256) return { ok: false, error: "主动人格审校豁免用途长度不能超过 256 个字符。" };
    const parts = text.toLowerCase().split(/[,，;；\s]+/).filter(Boolean);
    const seen = new Set();
    const unknown = [];
    const dup = [];
    for (const part of parts) {
      if (!PROACTIVE_EXEMPT_PURPOSE_KEYS.has(part)) unknown.push(part);
      else if (seen.has(part)) dup.push(part);
      else seen.add(part);
    }
    if (unknown.length) {
      return {
        ok: false,
        error: `主动人格审校豁免用途包含未知契机键「${unknown.join("、")}」；允许值：greeting、reminder、meal、care、chat 等 15 项（早晚问候请填 greeting）。`,
      };
    }
    if (dup.length) {
      return { ok: false, error: `主动人格审校豁免用途包含重复契机键「${dup.join("、")}」，请去重后再保存。` };
    }
    return { ok: true, normalized: parts.join(",") };
  }

  function intentHeadCountFromSnapshots(snapshots) {
    const manifest = snapshots?.laya?.data?.intent_bundle_manifest;
    if (manifest && typeof manifest === "object") {
      if (Number.isFinite(Number(manifest.head_count)) && Number(manifest.head_count) > 0) {
        return Math.round(Number(manifest.head_count));
      }
      const coreLen = Array.isArray(manifest.core_heads) ? manifest.core_heads.length : 0;
      const condLen = Array.isArray(manifest.conditional_heads) ? manifest.conditional_heads.length : 0;
      if (coreLen + condLen > 0) return coreLen + condLen;
    }
    return DEFAULT_INTENT_HEAD_COUNT;
  }

  function summaryCounts() {
    return {
      switches: ALL_SWITCHES.filter(spec => spec.id !== "multimodal_gate_engine").length,
      legacySwitches: ALL_SWITCHES.filter(spec => !MEDIA_GATE_FIELDS.has(spec.id)).length,
      autoGates: AUTO_PIGGYBACK_GATES.length,
      bundleSubsystems: TURN_INTENT_SUBSYSTEMS.length,
      intentHeads: DEFAULT_INTENT_HEAD_COUNT,
      advancedControls: ADVANCED_CONTROLS.length,
    };
  }

  const MODE_LABELS = Object.freeze({
    gemini_decision: "Google Gemini Decision",
    jev: "OpenAI 兼容网关",
    remote: "远程 HTTP · SystemOne",
    workers_ai: "Cloudflare Workers AI",
    astrbot: "AstrBot 判断提供商",
    local: "本地 Python 包",
  });

  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
  const icon = name => `<i data-lucide="${name}" aria-hidden="true"></i>`;

  const relativePath = endpoint => {
    if (typeof endpoint !== "string" || !endpoint) return "";
    if (endpoint.startsWith(PREFIX)) return endpoint.slice(PREFIX.length);
    return endpoint.replace(/^\/+/, "");
  };

  function sourceLabel(key) {
    const clean = String(key || "").trim();
    if (!clean) return "未知来源";
    if (LAYA_SOURCE_LABELS[clean]) return LAYA_SOURCE_LABELS[clean];
    if (clean.startsWith("memory_companion.write_gate.")) return "记忆写入微门控（外部记忆插件）";
    return clean;
  }

  function translateReason(code, fallback = "") {
    const clean = String(code || "").trim();
    if (!clean) return fallback;
    if (REASON_LABELS[clean]) return REASON_LABELS[clean];
    const lowered = clean.toLowerCase();
    if (REASON_LABELS[lowered]) return REASON_LABELS[lowered];
    if (/unknown configuration section/i.test(clean)) return "纯群聊角色未开放此扩展配置";
    if (/route (?:was )?not found|no matching route|未找到该路由|not found/i.test(clean)) return "当前后端暂未开放此接口";
    if (/timeout/i.test(clean)) return "请求超时，已安全回退";
    return clean;
  }

  function translateStatus(status) {
    const clean = String(status || "").trim();
    if (!clean) return "—";
    return STATUS_LABELS[clean] || STATUS_LABELS[clean.toLowerCase()] || translateReason(clean, clean);
  }

  function translateVerdictToken(token) {
    const clean = String(token || "").trim();
    if (!clean) return "";
    if (VERDICT_LABELS[clean]) return VERDICT_LABELS[clean];
    const lowered = clean.toLowerCase();
    if (VERDICT_LABELS[lowered]) return VERDICT_LABELS[lowered];
    const colon = clean.indexOf(":");
    if (colon > 0) {
      const key = clean.slice(0, colon).trim().toLowerCase();
      const val = clean.slice(colon + 1).trim();
      const combined = `${key}:${val.toLowerCase()}`;
      if (VERDICT_LABELS[combined]) return VERDICT_LABELS[combined];
      const valLabel = VERDICT_LABELS[val] || VERDICT_LABELS[val.toLowerCase()] || val;
      const keyLabel = key === "recall" ? "记忆" : key;
      return `${keyLabel}：${valLabel}`;
    }
    return REASON_LABELS[clean] || REASON_LABELS[lowered] || clean;
  }

  function translateVerdict(verdict) {
    const clean = String(verdict || "").trim();
    if (!clean) return "—";
    if (VERDICT_LABELS[clean]) return VERDICT_LABELS[clean];
    if (VERDICT_LABELS[clean.toLowerCase()]) return VERDICT_LABELS[clean.toLowerCase()];
    if (clean.includes("·")) {
      return clean.split("·").map(part => translateVerdictToken(part)).filter(Boolean).join(" · ");
    }
    return translateVerdictToken(clean);
  }

  function translateSandboxSummary(summary) {
    const raw = String(summary || "").trim();
    if (!raw) return "";
    let text = raw;
    // 1. 0ms 规则抑制：<reason_code>
    text = text.replace(/(0ms\s*规则抑制[：:]\s*)([a-z][a-z0-9_.-]*)/gi, (_, prefix, code) =>
      `${prefix}${translateReason(code, code)}`
    );
    // 2. 0ms 快速规则直通（<fast_reason>）
    text = text.replace(/(0ms\s*快速规则直通[（(])([a-z][a-z0-9_.-]*)([）)])/gi, (_, open, code, close) =>
      `${open}${translateReason(code, code)}${close}`
    );
    // 3. 本地规则命中收尾词（goodnight,farewell）
    text = text.replace(/(命中收尾词[（(])([a-z_,\s]+)([）)])/gi, (_, open, list, close) => {
      const labels = list.split(",").map(item => {
        const key = item.trim().toLowerCase();
        return CLOSING_CATEGORY_LABELS[key] || item.trim();
      }).filter(Boolean);
      return `${open}${labels.join("、")}${close}`;
    });
    // 4. 单次意图汇总中文模板中的英文枚举（姿态=xxx，语气=xxx，媒体=xxx，记忆=xxx）
    text = text.replace(/(姿态|语气|媒体|记忆)=([a-z][a-z0-9_]*)/gi, (_, field, val) => {
      const key = val.toLowerCase();
      if (field === "媒体" && key === "none") return `${field}=无媒体需求`;
      if (field === "记忆") return `${field}=${VERDICT_LABELS[`recall:${key}`] || translateVerdictToken(key)}`;
      return `${field}=${translateVerdictToken(key)}`;
    });
    // 5. 纯英文单码回退
    if (/^[a-z][a-z0-9_.:-]*$/i.test(text)) {
      return VERDICT_LABELS[text] || VERDICT_LABELS[text.toLowerCase()] || translateReason(text, text);
    }
    return text;
  }

  function createOperationKey(prefix) {
    try {
      if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
        return `${prefix}:${globalThis.crypto.randomUUID()}`;
      }
    } catch {}
    return `${prefix}:${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
  }

  function supportsHybridQqPicker(snapshots) {
    const qq = snapshots?.hostOptions?.qq_pre_reply_reaction;
    if (!qq || typeof qq !== "object") return false;
    const declared = Array.isArray(qq.supported_picker_modes)
      ? qq.supported_picker_modes
      : Array.isArray(qq.picker_modes)
        ? qq.picker_modes
        : Array.isArray(snapshots?.hostOptions?.capabilities?.qq_pre_reply_reaction_picker_modes)
          ? snapshots.hostOptions.capabilities.qq_pre_reply_reaction_picker_modes
          : null;
    if (declared) {
      return declared.some(m => ["hybrid", "embedding", "laya_only"].includes(String(m || "").trim().toLowerCase()));
    }
    const mode = String(qq.picker_mode || "").trim().toLowerCase();
    if (["hybrid", "embedding", "laya_only"].includes(mode)) return true;
    if (qq.hybrid_picker_supported === true
      || Object.hasOwn(qq, "embedding_provider_id")
      || Object.hasOwn(qq, "embedding_threshold")
      || Object.hasOwn(qq, "prototype_embedding_enabled")) {
      return true;
    }
    if (mode !== "auto_jev" && typeof window !== "undefined") {
      try {
        const hostEntries = window.CompanionHostOptionsPage?.searchEntries?.();
        if (Array.isArray(hostEntries) && hostEntries.some(e =>
          e && e.group === "qq_pre_reply_reaction" && e.field === "picker_mode"
          && Array.isArray(e.aliases) && e.aliases.includes("hybrid")
        )) {
          return true;
        }
      } catch {}
    }
    return false;
  }

  function isProcessingAckSemantics(snapshots, draft = null) {
    const qq = snapshots?.hostOptions?.qq_pre_reply_reaction;
    if (!qq || typeof qq !== "object") return false;
    const enabled = draft && Object.hasOwn(draft, "qq_pre_reply_reaction.enabled")
      ? draft["qq_pre_reply_reaction.enabled"] === true
      : qq.enabled !== false;
    if (!enabled) return false;
    const rawSem = draft && Object.hasOwn(draft, "qq_pre_reply_reaction.semantics_mode")
      ? draft["qq_pre_reply_reaction.semantics_mode"]
      : qq.semantics_mode;
    const sem = String(rawSem || "").trim().toLowerCase();
    return sem === "processing_ack" || sem === "ack" || sem === "indicator";
  }

  function normalizeSwitchValue(spec, raw, options = {}) {
    if (!spec) return raw;
    if (spec.kind === "bool") return raw === true;
    if (spec.kind === "talk_value") {
      const num = Number(raw);
      if (!Number.isFinite(num)) return 0;
      return Math.round(Math.min(1, Math.max(0, num)) * 100) / 100;
    }
    const text = String(raw ?? "").trim().toLowerCase();
    if (spec.id === "qq_pre_reply_reaction.picker_mode") {
      if (options.hybridQqPicker) {
        if (text === "static" || text === "fixed") return "static";
        if (text === "embedding" || text === "hybrid") return text;
        return "auto_jev";
      }
      return text === "static" || text === "fixed" ? "static" : "auto_jev";
    }
    if (spec.id === "qq_pre_reply_reaction.semantics_mode") {
      if (text === "emotional_keep" || text === "keep") return "emotional_keep";
      if (text === "processing_ack" || text === "ack" || text === "indicator") return "processing_ack";
      return "auto";
    }
    if (spec.kind === "three_mode") {
      return ["auto_jev", "llm", "rules_only"].includes(text) ? text : "auto_jev";
    }
    if (spec.id === "private_debounce_semantic_mode") {
      return ["off", "laya", "onnx"].includes(text) ? text : "off";
    }
    if (spec.id === "poke.super_poke_trigger_mode") {
      return ["laya_semantic", "hybrid", "probability"].includes(text) ? text : "laya_semantic";
    }
    if (spec.id === "group_repeat_decision_engine") {
      return ["probability", "auto_jev", "laya_only"].includes(text) ? text : "probability";
    }
    if (spec.id === "group_interject_style_preset") {
      return ["classic", "tsundere_restrained", "natural_peer", "lively_peer", "custom"].includes(text) ? text : "classic";
    }
    return text;
  }

  function normalizeAdvancedValue(spec, raw, { snapMin = true } = {}) {
    if (!spec) return raw;
    if (spec.kind === "bool") return raw !== false;
    if (spec.kind === "str") {
      const rawText = String(raw ?? "");
      return (snapMin ? rawText.trim() : rawText).slice(0, spec.maxLen || 512);
    }
    const parsed = Number(raw);
    const fallback = spec.defaultValue;
    const num = Number.isFinite(parsed) ? parsed : fallback;
    if (spec.zeroAsAutoMin && num <= 0) return 0;
    const minBound = (spec.zeroAsAutoMin && snapMin) ? spec.zeroAsAutoMin : spec.min;
    const clamped = Math.min(spec.max, Math.max(minBound, num));
    if (spec.kind === "int") return Math.round(clamped);
    const factor = Math.pow(10, spec.decimals || 2);
    return Math.round(clamped * factor) / factor;
  }

  function formatAdvancedValue(spec, value) {
    if (!spec) return String(value ?? "—");
    if (spec.kind === "bool") return value ? "开启" : "关闭";
    if (spec.kind === "str") return value ? String(value) : "未设置";
    const num = Number(value);
    if (!Number.isFinite(num)) return "—";
    const rendered = spec.decimals > 0 ? num.toFixed(spec.decimals) : String(Math.round(num));
    return spec.unit ? `${rendered}${spec.unit === "%" ? "%" : ` ${spec.unit}`}` : rendered;
  }

  function formatSwitchValue(spec, value, entryOptions = null) {
    if (!spec) return String(value ?? "—");
    if (spec.kind === "talk_value") {
      const num = Number(value);
      const opts = Array.isArray(entryOptions) && entryOptions.length ? entryOptions : (spec.options || []);
      const opt = opts.find(item => Math.abs(Number(item.value) - num) < 1e-6);
      if (opt) return opt.label;
      return Number.isFinite(num) ? num.toFixed(2) : "0";
    }
    const opts = Array.isArray(entryOptions) && entryOptions.length
      ? entryOptions
      : (spec.id === "qq_pre_reply_reaction.picker_mode"
        ? [...PICKER_OPTIONS_HYBRID, ...PICKER_OPTIONS_LEGACY]
        : (spec.options || []));
    const opt = opts.find(item => item.value === value);
    return opt ? opt.label : String(value ?? "—");
  }

  function presetTargetForEntry(preset, entry) {
    if (!preset || !entry?.spec) return undefined;
    const rawTarget = preset.targets[entry.spec.id];
    if (entry.spec.id === "qq_pre_reply_reaction.picker_mode") {
      if (preset.id === "auto_laya") return "auto_jev";
      return "static";
    }
    return rawTarget;
  }

  function collectWindowOverrideFields(snapshots) {
    const out = new Set();
    const roleShadowed = snapshots?.replyRole?.raw?.shadowed_window_fields;
    if (Array.isArray(roleShadowed)) {
      for (const f of roleShadowed) if (typeof f === "string" && f) out.add(f);
    }
    const winExplicit = snapshots?.replyWindow?.raw?.window_override_fields;
    if (Array.isArray(winExplicit)) {
      for (const f of winExplicit) if (typeof f === "string" && f) out.add(f);
    }
    return out;
  }

  function fieldAppliesToWindowScope(spec, scopeKind) {
    if (!spec || spec.source !== "reply") return false;
    if (spec.scopeType === "reply_both") return true;
    if (spec.scopeType === "reply_private") return !scopeKind || scopeKind === "private";
    if (spec.scopeType === "reply_group") return !scopeKind || scopeKind === "group";
    return false;
  }

  /* 严格作用域路由：防止私聊窗口把群聊开关写进死私聊覆盖，或群聊窗口把私聊开关写进死群聊覆盖。 */
  function resolveSwitchLayer(spec, context = {}) {
    const scopeKind = context.scopeKind || "";
    const concreteWindowSelected = Boolean(context.concreteWindowSelected);
    const scopeWriteMode = context.scopeWriteMode === "window" && concreteWindowSelected ? "window" : "role";

    if (!spec || spec.scopeType === "global") {
      return {
        ...LAYER_META.global,
        replySlot: null,
        crossScopeProtected: false,
        hint: "全局生效：对所有角色与会话统一生效",
      };
    }
    if (spec.scopeType === "role") {
      return {
        ...LAYER_META.role,
        replySlot: null,
        crossScopeProtected: false,
        hint: "角色默认：对当前角色下所有适用会话生效",
      };
    }
    if (spec.scopeType === "reply_private") {
      if (scopeWriteMode === "window") {
        if (scopeKind === "private") {
          return {
            ...LAYER_META.window,
            replySlot: "replyWindow",
            crossScopeProtected: false,
            hint: "仅覆盖当前私聊窗口，不影响其他私聊会话",
          };
        }
        return {
          ...LAYER_META.role,
          replySlot: "replyRole",
          crossScopeProtected: true,
          hint: "跨作用域保护：私聊专属开关始终写入「角色默认」，避免写入无效的群聊会话覆盖",
        };
      }
      return {
        ...LAYER_META.role,
        replySlot: "replyRole",
        crossScopeProtected: false,
        hint: "角色默认：对当前角色所有私聊窗口生效",
      };
    }
    if (spec.scopeType === "reply_group") {
      if (scopeWriteMode === "window") {
        if (scopeKind === "group") {
          return {
            ...LAYER_META.window,
            replySlot: "replyWindow",
            crossScopeProtected: false,
            hint: "仅覆盖当前群聊窗口，不影响其他群聊",
          };
        }
        return {
          ...LAYER_META.role,
          replySlot: "replyRole",
          crossScopeProtected: true,
          hint: "跨作用域保护：群聊专属开关始终写入「角色默认」，避免写入无效的私聊会话覆盖",
        };
      }
      return {
        ...LAYER_META.role,
        replySlot: "replyRole",
        crossScopeProtected: false,
        hint: "角色默认：对当前角色所有群聊窗口生效",
      };
    }
    if (spec.scopeType === "reply_both") {
      if (scopeWriteMode === "window") {
        return {
          ...LAYER_META.window,
          replySlot: "replyWindow",
          crossScopeProtected: false,
          hint: "仅覆盖当前会话窗口，不影响当前角色的其他窗口",
        };
      }
      return {
        ...LAYER_META.role,
        replySlot: "replyRole",
        crossScopeProtected: false,
        hint: "角色默认：对当前角色的私聊与群聊默认生效",
      };
    }
    return {
      ...LAYER_META.role,
      replySlot: null,
      crossScopeProtected: false,
      hint: "角色默认设置",
    };
  }

  function resolveReplySnapshotForLayer(snapshots, replySlot) {
    if (replySlot === "replyWindow") {
      if (snapshots.replyWindow && snapshots.replyWindow.phase !== "idle") {
        return snapshots.replyWindow;
      }
      return snapshots.reply || snapshots.replyRole || null;
    }
    return snapshots.replyRole || snapshots.reply || null;
  }

  function isOnnxExplicitlyUnavailable(snapshots, replySnap) {
    const layaData = snapshots.laya?.phase === "ready" ? snapshots.laya.data : null;
    if (layaData && typeof layaData.onnx_available === "boolean") {
      return layaData.onnx_available === false;
    }
    const debounceInfo = replySnap?.raw?.private_debounce_semantic_status
      || snapshots.replyRole?.raw?.private_debounce_semantic_status
      || snapshots.reply?.raw?.private_debounce_semantic_status;
    if (debounceInfo?.onnx && typeof debounceInfo.onnx.ready === "boolean") {
      return debounceInfo.onnx.ready === false;
    }
    return false;
  }

  function resolveParentWarning(spec, snapshots, replySnap) {
    if (!spec) return null;
    if (spec.id === "turn_intent_bundle_enabled") {
      const layaData = snapshots.laya?.phase === "ready" ? snapshots.laya.data : null;
      if (layaData && layaData.enabled === false) {
        return { label: "全局 Laya 未开启 · 去开启", detail: "请先开启全局 Laya 总开关", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "private_debounce_semantic_mode") {
      if (replySnap?.settings?.private_debounce_enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "私聊连续输入防抖总开关未开启，补话判断当前不会触发", jump: spec.jump };
      }
      if (replySnap?.settings?.private_debounce_text_enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "文本消息防抖未开启，语义补话判断当前不会触发", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "group_wakeup_semantic_review_enabled") {
      if (replySnap?.settings?.group_wakeup_enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "群聊回应总闸未开启，语义复核当前不会触发", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "group_natural_view_without_laya_enabled") {
      const talkVal = Number(replySnap?.settings?.group_talk_value ?? 0);
      if (!Number.isFinite(talkVal) || talkVal <= 0) {
        return { label: "需先提高自然活跃度", detail: "群聊自然旁听与搭话活跃度当前为 0，提高后自然看群回退才会触发", scrollRow: "group_talk_value" };
      }
      return null;
    }
    if (spec.id === "qq_pre_reply_reaction.semantics_mode") {
      if (snapshots.hostOptions?.qq_pre_reply_reaction?.enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "QQ 气泡贴回应总开关未开启", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "poke.context_reply_enabled") {
      if (snapshots.hostOptions?.poke?.enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "收到戳一戳总开关未开启", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "judge_enabled") {
      if (snapshots.harassment?.settings?.enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "防骚扰守卫总开关未开启，语义分诊当前不会触发", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "passive_cadence_engine") {
      if (replySnap?.settings?.passive_cadence_enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "日常防单调节奏开关未开启", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "qq_pre_reply_reaction.picker_mode") {
      if (snapshots.hostOptions?.qq_pre_reply_reaction?.enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "QQ 气泡贴回应总开关未开启", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "proactive_cadence_engine" || spec.id === "enable_llm_proactive_persona_judge") {
      if (snapshots.proactive?.settings?.enabled === false) {
        return {
          label: "父功能未开启 · 去开启",
          detail: "主动联系总开关未开启（位于「主动联系 → 节奏刻度」）",
          jump: { next: "manage", tab: "contact", subtab: "", contactView: "dial", label: "主动联系总开关" },
        };
      }
      return null;
    }
    if (spec.id === "group_repeat_decision_engine") {
      if (snapshots.groupParticipation?.settings?.enable_group_repeat_follow === false) {
        return {
          label: "复读跟读未开 · 去开启",
          detail: "需先在「群聊参与」或下方内置门控中开启群聊复读跟读",
          jump: { next: "manage", tab: "decision", subtab: "group", label: "群聊参与" },
        };
      }
      return null;
    }
    if (spec.id === "qzone_gate_engine") {
      if (snapshots.qzone?.settings?.enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "QQ 空间互动总开关未开启", jump: spec.jump };
      }
      return null;
    }
    if (spec.id === "background_gate_engine") {
      if (snapshots.state?.settings?.enabled === false) {
        return {
          label: "父功能未开启 · 去开启",
          detail: "后台状态维护总开关未开启（位于「角色状态 → 状态设置」）",
          jump: { next: "life", tab: "state", stateView: "home", stateField: "enabled", label: "状态设置" },
        };
      }
      return null;
    }
    if (spec.id === "poke.super_poke_enabled" || spec.id === "poke.super_poke_trigger_mode") {
      if (snapshots.hostOptions?.poke?.enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "收到戳一戳总开关未开启", jump: spec.jump };
      }
      if (spec.id === "poke.super_poke_trigger_mode" && snapshots.hostOptions?.poke?.super_poke_enabled === false) {
        return { label: "五连戳彩蛋未开启", detail: "先开启上方「五连戳彩蛋反击」后生效", scrollRow: "poke.super_poke_enabled" };
      }
      return null;
    }
    if (spec.id === "poke.poke_decision_engine") {
      if (snapshots.hostOptions?.poke?.enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "收到戳一戳总开关未开启", jump: spec.jump };
      }
      return null;
    }
    return null;
  }

  function resolveSwitchStates(snapshots, draft = {}, context = {}) {
    const scopeKind = context.scopeKind || "";
    const concreteWindowSelected = Boolean(context.concreteWindowSelected);
    const scopeWriteMode = context.scopeWriteMode === "window" && concreteWindowSelected ? "window" : "role";
    const windowOverrideFields = concreteWindowSelected ? collectWindowOverrideFields(snapshots) : new Set();
    const result = {};
    for (const spec of ALL_SWITCHES) {
      const layerInfo = resolveSwitchLayer(spec, context);
      let baseSettings = null;
      let sourcePhase = "loading";
      let sourceReason = "";
      let activeReplySnap = null;

      if (spec.source === "laya") {
        const snap = snapshots.laya;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.data || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "reply") {
        activeReplySnap = resolveReplySnapshotForLayer(snapshots, layerInfo.replySlot);
        sourcePhase = activeReplySnap?.phase || "loading";
        baseSettings = activeReplySnap?.settings || null;
        sourceReason = activeReplySnap?.reason || "";
        const splitGates = !baseSettings || [...MEDIA_GATE_FIELDS].some(field => Object.hasOwn(baseSettings, field));
        if (spec.id === "multimodal_gate_engine" && splitGates) continue;
        if (MEDIA_GATE_FIELDS.has(spec.id) && !splitGates) continue;
      } else if (spec.source === "harassment") {
        if (scopeKind && scopeKind !== "private") {
          result[spec.id] = {
            spec,
            layerInfo,
            parentWarning: null,
            onnxUnavailable: false,
            shadowedByWindow: false,
            status: "scope_private_only",
            reason: "仅私聊窗口生效",
            savedValue: null,
            value: null,
            dirty: false,
          };
          continue;
        }
        const snap = snapshots.harassment;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "qq_reaction") {
        const snap = snapshots.hostOptions;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.qq_pre_reply_reaction || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "poke") {
        const snap = snapshots.hostOptions;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.poke || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "group_banter_fast_path") {
        const snap = snapshots.hostOptions;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.group_banter_fast_path || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "laya_runtime") {
        const snap = snapshots.hostOptions;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.laya_runtime || null;
        sourceReason = snap?.reason || "";
        if (sourcePhase === "ready" && !baseSettings) {
          result[spec.id] = {
            spec,
            layerInfo,
            parentWarning: null,
            onnxUnavailable: false,
            shadowedByWindow: false,
            status: "not_in_backend",
            reason: "当前后端未开放此扩展运行项",
            savedValue: null,
            value: null,
            dirty: false,
          };
          continue;
        }
      } else if (spec.source === "proactive") {
        const snap = snapshots.proactive;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "qzone") {
        const snap = snapshots.qzone;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "state") {
        const snap = snapshots.state;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "group_participation") {
        const snap = snapshots.groupParticipation;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
      } else if (spec.source === "busy_gate") {
        const snap = snapshots.busyGate;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
      }

      if (sourcePhase === "loading") {
        result[spec.id] = {
          spec,
          layerInfo,
          parentWarning: null,
          onnxUnavailable: false,
          status: "loading",
          reason: "读取中…",
          savedValue: null,
          value: null,
          dirty: false,
        };
        continue;
      }
      if (sourcePhase === "scope_private_only") {
        result[spec.id] = {
          spec,
          layerInfo,
          parentWarning: null,
          onnxUnavailable: false,
          status: "scope_private_only",
          reason: sourceReason || "仅私聊窗口生效",
          savedValue: null,
          value: null,
          dirty: false,
        };
        continue;
      }
      if (sourcePhase !== "ready" || !baseSettings || typeof baseSettings !== "object") {
        result[spec.id] = {
          spec,
          layerInfo,
          parentWarning: null,
          onnxUnavailable: false,
          status: "unavailable",
          reason: translateReason(sourceReason, "当前角色未开放此接口"),
          savedValue: null,
          value: null,
          dirty: false,
        };
        continue;
      }
      if (!Object.hasOwn(baseSettings, spec.field)) {
        result[spec.id] = {
          spec,
          layerInfo,
          parentWarning: null,
          onnxUnavailable: false,
          status: "not_in_backend",
          reason: "当前后端未启用此模块开关",
          savedValue: null,
          value: null,
          dirty: false,
        };
        continue;
      }
      const hybridQqPicker = spec.id === "qq_pre_reply_reaction.picker_mode"
        ? supportsHybridQqPicker(snapshots)
        : false;
      const options = spec.id === "qq_pre_reply_reaction.picker_mode"
        ? (hybridQqPicker ? PICKER_OPTIONS_HYBRID : PICKER_OPTIONS_LEGACY)
        : spec.options;
      const savedValue = normalizeSwitchValue(spec, baseSettings[spec.field], { hybridQqPicker });
      const hasDraft = Object.hasOwn(draft, spec.id);
      const value = hasDraft ? normalizeSwitchValue(spec, draft[spec.id], { hybridQqPicker }) : savedValue;
      const onnxUnavailable = spec.id === "private_debounce_semantic_mode"
        ? isOnnxExplicitlyUnavailable(snapshots, activeReplySnap)
        : false;
      const parentWarning = resolveParentWarning(spec, snapshots, activeReplySnap);
      const semanticsWarning = spec.id === "qq_pre_reply_reaction.picker_mode" && isProcessingAckSemantics(snapshots, draft)
        ? {
            mode: "processing_ack",
            label: "处理中提示已覆盖动态选表情",
            detail: "当前 QQ 贴回应语义模式为「处理中提示（processing_ack）」，回复前会始终贴固定表情并在回复后撤回，不会走动态情感挑选。可直接在下方「回复前贴表情语义模式」切回自动判定或情感保留。",
            jump: spec.jump,
          }
        : null;
      const shadowedByWindow = Boolean(
        concreteWindowSelected
        && scopeWriteMode === "role"
        && layerInfo.id === "role"
        && fieldAppliesToWindowScope(spec, scopeKind)
        && windowOverrideFields.has(spec.field)
      );
      const windowOverrideValue = shadowedByWindow && snapshots?.replyWindow?.settings
        && Object.hasOwn(snapshots.replyWindow.settings, spec.field)
        ? normalizeSwitchValue(spec, snapshots.replyWindow.settings[spec.field], { hybridQqPicker })
        : null;
      result[spec.id] = {
        spec,
        options,
        hybridQqPicker,
        layerInfo,
        parentWarning,
        semanticsWarning,
        onnxUnavailable,
        shadowedByWindow,
        windowOverrideValue,
        status: "available",
        reason: "",
        savedValue,
        value,
        dirty: value !== savedValue,
      };
    }
    return result;
  }

  function resolveAdvancedStates(snapshots, draft = {}, context = {}) {
    const scopeKind = context.scopeKind || "";
    const concreteWindowSelected = Boolean(context.concreteWindowSelected);
    const scopeWriteMode = context.scopeWriteMode === "window" && concreteWindowSelected ? "window" : "role";
    const windowOverrideFields = concreteWindowSelected ? collectWindowOverrideFields(snapshots) : new Set();
    const result = {};
    for (const spec of ADVANCED_CONTROLS) {
      const layerInfo = resolveSwitchLayer(spec, context);
      let sourcePhase = "loading";
      let baseSettings = null;
      let sourceReason = "";
      let fieldPresent = false;
      let rawVal;

      if (spec.source === "harassment") {
        if (scopeKind && scopeKind !== "private") {
          result[spec.id] = {
            spec, layerInfo, shadowedByWindow: false, status: "scope_private_only", reason: "仅私聊窗口生效",
            savedValue: null, value: null, dirty: false,
          };
          continue;
        }
        const snap = snapshots.harassment;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
        if (baseSettings && Object.hasOwn(baseSettings, spec.field)) {
          fieldPresent = true;
          rawVal = baseSettings[spec.field];
        }
      } else if (spec.source === "reply") {
        const activeReplySnap = resolveReplySnapshotForLayer(snapshots, layerInfo.replySlot);
        sourcePhase = activeReplySnap?.phase || "loading";
        baseSettings = activeReplySnap?.settings || null;
        sourceReason = activeReplySnap?.reason || "";
        if (baseSettings && Object.hasOwn(baseSettings, spec.field)) {
          fieldPresent = true;
          rawVal = baseSettings[spec.field];
        }
      } else if (spec.source === "laya") {
        const snap = snapshots.laya;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.data || null;
        sourceReason = snap?.reason || "";
        if (baseSettings && Object.hasOwn(baseSettings, spec.field)) {
          fieldPresent = true;
          rawVal = baseSettings[spec.field];
        }
      } else if (spec.source === "laya_decision_field") {
        const snap = snapshots.laya;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.data || null;
        sourceReason = snap?.reason || "";
        if (baseSettings?.decision_fields && typeof baseSettings.decision_fields === "object") {
          fieldPresent = true;
          rawVal = baseSettings.decision_fields[spec.field] !== false;
        }
      } else if (spec.source === "laya_runtime") {
        const snap = snapshots.hostOptions;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.laya_runtime || null;
        sourceReason = snap?.reason || "";
        if (sourcePhase === "ready" && !baseSettings) {
          result[spec.id] = {
            spec, layerInfo, shadowedByWindow: false, status: "not_in_backend", reason: "当前后端未返回此参数",
            savedValue: null, value: null, dirty: false,
          };
          continue;
        }
        if (baseSettings && Object.hasOwn(baseSettings, spec.field)) {
          fieldPresent = true;
          rawVal = baseSettings[spec.field];
        }
      } else if (spec.source === "proactive") {
        const snap = snapshots.proactive;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
        if (baseSettings && Object.hasOwn(baseSettings, spec.field)) {
          fieldPresent = true;
          rawVal = baseSettings[spec.field];
        }
      } else if (spec.source === "image_review") {
        const snap = snapshots.imageReview;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
        if (baseSettings && Object.hasOwn(baseSettings, spec.field)) {
          fieldPresent = true;
          rawVal = baseSettings[spec.field];
        }
      } else if (spec.source === "group_participation") {
        const snap = snapshots.groupParticipation;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
        sourceReason = snap?.reason || "";
        if (baseSettings && Object.hasOwn(baseSettings, spec.field)) {
          fieldPresent = true;
          rawVal = baseSettings[spec.field];
        }
      } else if (spec.source === "group_banter_fast_path") {
        const snap = snapshots.hostOptions;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.group_banter_fast_path || null;
        sourceReason = snap?.reason || "";
        if (sourcePhase === "ready" && !baseSettings) {
          result[spec.id] = {
            spec, layerInfo, shadowedByWindow: false, status: "not_in_backend", reason: "当前后端未返回此参数",
            savedValue: null, value: null, dirty: false,
          };
          continue;
        }
        if (baseSettings && Object.hasOwn(baseSettings, spec.field)) {
          fieldPresent = true;
          rawVal = baseSettings[spec.field];
        }
      }

      if (sourcePhase === "loading") {
        result[spec.id] = {
          spec, layerInfo, status: "loading", reason: "读取中…",
          savedValue: null, value: null, dirty: false,
        };
        continue;
      }
      if (sourcePhase === "scope_private_only") {
        result[spec.id] = {
          spec, layerInfo, status: "scope_private_only", reason: sourceReason || "仅私聊窗口生效",
          savedValue: null, value: null, dirty: false,
        };
        continue;
      }
      if (sourcePhase !== "ready" || !baseSettings || typeof baseSettings !== "object") {
        result[spec.id] = {
          spec, layerInfo, status: "unavailable", reason: translateReason(sourceReason, "当前角色未开放此接口"),
          savedValue: null, value: null, dirty: false,
        };
        continue;
      }
      if (!fieldPresent) {
        result[spec.id] = {
          spec, layerInfo, status: "not_in_backend", reason: "当前后端未返回此参数",
          savedValue: null, value: null, dirty: false,
        };
        continue;
      }
      const savedValue = normalizeAdvancedValue(spec, rawVal);
      const hasDraft = Object.hasOwn(draft, spec.id);
      const value = hasDraft ? normalizeAdvancedValue(spec, draft[spec.id]) : savedValue;
      const shadowedByWindow = Boolean(
        concreteWindowSelected
        && scopeWriteMode === "role"
        && layerInfo.id === "role"
        && fieldAppliesToWindowScope(spec, scopeKind)
        && windowOverrideFields.has(spec.field)
      );
      result[spec.id] = {
        spec,
        layerInfo,
        shadowedByWindow,
        status: "available",
        reason: "",
        savedValue,
        value,
        dirty: value !== savedValue,
      };
    }
    return result;
  }

  function detectActivePreset(resolvedSwitches) {
    const available = ALL_SWITCHES
      .map(spec => resolvedSwitches[spec.id])
      .filter(entry => entry && entry.status === "available");
    if (!available.length) return "unavailable";

    const matchesPreset = preset => {
      const targeted = available.filter(entry => presetTargetForEntry(preset, entry) !== undefined);
      return targeted.length > 0 && targeted.every(entry => entry.value === presetTargetForEntry(preset, entry));
    };
    const hasLlmCapable = available.some(entry => entry.spec.kind === "three_mode" || entry.spec.id === "judge_enabled");

    const byId = Object.fromEntries(PRESETS.map(p => [p.id, p]));
    if (matchesPreset(byId.auto_laya)) return "auto_laya";
    if (matchesPreset(byId.rules_only)) return "rules_only";
    if (hasLlmCapable && matchesPreset(byId.light_llm)) return "light_llm";
    return "custom";
  }

  function computePresetDiff(presetId, resolvedSwitches) {
    const preset = PRESETS.find(item => item.id === presetId);
    if (!preset) return [];
    const changes = [];
    for (const spec of ALL_SWITCHES) {
      const entry = resolvedSwitches[spec.id];
      if (!entry || entry.status !== "available") continue;
      const target = presetTargetForEntry(preset, entry);
      if (target === undefined) continue;
      if (entry.savedValue !== target) {
        changes.push({
          id: spec.id,
          spec,
          options: entry.options || spec.options,
          layerInfo: entry.layerInfo,
          from: entry.savedValue,
          to: target,
        });
      }
    }
    return changes;
  }

  function summarizeLayerChanges(diff) {
    const counts = { global: 0, role: 0, window: 0 };
    for (const item of diff || []) {
      const layer = item?.layerInfo?.id || "role";
      if (Object.hasOwn(counts, layer)) counts[layer] += 1;
    }
    const parts = [];
    if (counts.global > 0) parts.push(`全局 ${counts.global} 项`);
    if (counts.role > 0) parts.push(`角色默认 ${counts.role} 项`);
    if (counts.window > 0) parts.push(`本会话 ${counts.window} 项`);
    return {
      counts,
      text: parts.length ? `将更新：${parts.join(" · ")}` : "无需更新任何配置项",
    };
  }

  function layaSummaryMeta(layaSnap) {
    if (!layaSnap || layaSnap.phase === "loading") {
      return {
        loaded: false, enabled: false, ready: false, readinessKind: "loading",
        stateLabel: "正在读取连接状态…", mode: "", modeLabel: "—", modelLabel: "—", tierLabel: "", fallbackMode: "", fallbackModelLabel: "", tone: "neutral",
        warnBanner: "", supportsMultimodal: false, endpointConfigured: false,
        onnxAvailable: null, breaker: null, health24h: null,
        timeoutSeconds: null, laneIsolation: true, fgConcurrency: 8, bgConcurrency: 2,
        maxRetries: 0, breakerThreshold: 3, breakerCooldown: 15, maxQuestions: 0, maxBatchTokens: 0,
        multimodalImageEnabled: true,
      };
    }
    if (layaSnap.phase !== "ready" || !layaSnap.data) {
      return {
        loaded: false, enabled: false, ready: false, readinessKind: "error",
        stateLabel: "连接配置暂不可读", mode: "", modeLabel: "—", modelLabel: "—", tierLabel: "", fallbackMode: "", fallbackModelLabel: "", tone: "warn",
        warnBanner: "", supportsMultimodal: false, endpointConfigured: false,
        onnxAvailable: null, breaker: null, health24h: null,
        timeoutSeconds: null, laneIsolation: true, fgConcurrency: 8, bgConcurrency: 2,
        maxRetries: 0, breakerThreshold: 3, breakerCooldown: 15, maxQuestions: 0, maxBatchTokens: 0,
        multimodalImageEnabled: true,
      };
    }
    const d = layaSnap.data;
    const mode = String(d.mode || "local");
    const fmt = String(d.request_format || "native");
    const modeLabel = mode === "remote" && fmt === "cloudflare"
      ? "远程 HTTP · Workers AI"
      : (MODE_LABELS[mode] || mode);
    const modelLabel = mode === "local"
      ? (d.local_model_path ? "自定义检查点" : (d.default_model || "multilingual"))
      : mode === "astrbot"
        ? (d.astrbot_provider_id || d.remote_model || "跟随 AstrBot 默认")
        : String(d.remote_model || d.default_model || (
          mode === "gemini_decision" ? "gemini-decision-1"
            : mode === "jev" ? "jev-latest"
              : mode === "workers_ai" ? "@cf/cloudflare/clef" : "multilingual"
        )).trim();
    const tierLabel = (() => {
      if (typeof resolveActiveLayaTier === "function") {
        const tierProfile = resolveActiveLayaTier(d);
        if (tierProfile?.shortLabel || tierProfile?.label) return tierProfile.shortLabel || tierProfile.label;
      }
      const tierKey = String(d.capability_tier || "").trim().toLowerCase();
      if (tierKey === "gemini_decision") return "Gemini Decision";
      if (tierKey === "large_llm") return "大型模型";
      if (tierKey === "compact_4b") return "轻量 4B";
      if (mode === "gemini_decision") return "Gemini Decision";
      if (mode === "astrbot") return "大型模型";
      return "轻量 4B";
    })();
    const fallbackMode = String(d.fallback_mode || "").trim();
    const fallbackModelLabel = String(d.fallback_remote_model || d.fallback_astrbot_provider_id || "").trim();
    const enabled = d.enabled === true;
    const supportsMultimodal = typeof d.supports_multimodal === "boolean"
      ? d.supports_multimodal
      : mode === "gemini_decision";
    const onnxAvailable = typeof d.onnx_available === "boolean" ? d.onnx_available : null;
    const engineTelemetry = {
      mode,
      fallbackMode,
      timeoutSeconds: Number.isFinite(Number(d.timeout_seconds)) ? Number(d.timeout_seconds) : null,
      laneIsolation: d.lane_isolation_enabled !== false,
      fgConcurrency: Number.isFinite(Number(d.foreground_max_concurrency)) ? Math.round(Number(d.foreground_max_concurrency)) : 8,
      bgConcurrency: Number.isFinite(Number(d.background_max_concurrency)) ? Math.round(Number(d.background_max_concurrency)) : 2,
      maxRetries: Number.isFinite(Number(d.max_retries)) ? Math.round(Number(d.max_retries)) : 0,
      breakerThreshold: Number.isFinite(Number(d.breaker_failure_threshold)) ? Math.round(Number(d.breaker_failure_threshold)) : 3,
      breakerCooldown: Number.isFinite(Number(d.breaker_cooldown_seconds)) ? Math.round(Number(d.breaker_cooldown_seconds)) : 15,
      maxQuestions: Number.isFinite(Number(d.max_questions_per_request)) ? Math.round(Number(d.max_questions_per_request)) : 0,
      maxBatchTokens: Number.isFinite(Number(d.max_batch_tokens)) ? Math.round(Number(d.max_batch_tokens)) : 0,
      multimodalImageEnabled: d.multimodal_image_enabled !== false,
    };
    const gpuUnavailable = mode === "local" && d.local_runtime_state === "gpu_unavailable";
    let endpointConfigured;
    if (typeof d.endpoint_configured === "boolean") {
      endpointConfigured = d.endpoint_configured;
    } else if (mode === "local") {
      endpointConfigured = d.package_installed !== false && !gpuUnavailable;
    } else if (mode === "gemini_decision") {
      endpointConfigured = true;
    } else if (mode === "astrbot") {
      endpointConfigured = d.astrbot_decision ? d.astrbot_decision.available !== false : true;
    } else {
      endpointConfigured = Object.hasOwn(d, "endpoint") ? Boolean(String(d.endpoint || "").trim()) : true;
    }
    const breaker = d.breaker && typeof d.breaker === "object" ? d.breaker : null;
    const breakerState = String(breaker?.state || "closed");
    const cooldownSec = Number.isFinite(Number(breaker?.cooldown_remaining_seconds))
      ? Math.max(0, Math.ceil(Number(breaker.cooldown_remaining_seconds)))
      : 0;
    const health24h = d.health_24h && typeof d.health_24h === "object" ? d.health_24h : null;

    if (!enabled) {
      return {
        ...engineTelemetry,
        loaded: true, enabled: false, ready: false, readinessKind: "disabled",
        stateLabel: "Laya 未启用", modeLabel, modelLabel: modelLabel || "默认模型", tierLabel, fallbackModelLabel, tone: "warn",
        warnBanner: "全局 Laya 尚未开启：此时所有设为「优先 Laya」的模块都会自动静默回退到本地 0ms 规则，不会影响正常对话。",
        supportsMultimodal, endpointConfigured, onnxAvailable, breaker, health24h,
      };
    }
    if (breakerState === "open") {
      const errDetail = breaker?.last_error_code ? `（最近错误：${translateReason(breaker.last_error_code)}）` : "";
      return {
        ...engineTelemetry,
        loaded: true, enabled: true, ready: false, readinessKind: "breaker_open",
        stateLabel: cooldownSec > 0 ? `熔断冷却中 · ${cooldownSec}s` : "熔断冷却中",
        modeLabel, modelLabel: modelLabel || "默认模型", tierLabel, fallbackModelLabel, tone: "warn",
        warnBanner: `Laya 连续异常已触发断路保护${errDetail}，冷却期间自动以 <1ms 快速回退本地规则，绝不阻塞对话。`,
        supportsMultimodal, endpointConfigured, onnxAvailable, breaker, health24h,
      };
    }
    if (gpuUnavailable) {
      return {
        ...engineTelemetry,
        loaded: true, enabled: true, ready: false, readinessKind: "not_ready",
        stateLabel: "本地 CUDA 不可用", modeLabel, modelLabel: modelLabel || "默认模型", tierLabel, fallbackModelLabel, tone: "warn",
        warnBanner: "本地 Laya 需要 CUDA 环境，当前未就绪；建议在「模型与连接 → Laya」切换远程服务、Gemini Decision 或 AstrBot 判断提供商。",
        supportsMultimodal, endpointConfigured: false, onnxAvailable, breaker, health24h,
      };
    }
    if (!endpointConfigured) {
      const missingHint = mode === "local"
        ? "本地 Laya 依赖或模型尚未就绪"
        : mode === "astrbot"
          ? "未检测到可用的 AstrBot 判断提供商"
          : "尚未配置 Laya 远程服务地址";
      return {
        ...engineTelemetry,
        loaded: true, enabled: true, ready: false, readinessKind: "not_ready",
        stateLabel: "Laya 未就绪 · 待配置", modeLabel, modelLabel: modelLabel || "默认模型", tierLabel, fallbackModelLabel, tone: "warn",
        warnBanner: `${missingHint}：虽然总开关已打开，但调用会直接回退本地规则；请前往「模型与连接 → Laya」补齐配置并测试连接。`,
        supportsMultimodal, endpointConfigured: false, onnxAvailable, breaker, health24h,
      };
    }
    if (breakerState === "half_open") {
      return {
        ...engineTelemetry,
        loaded: true, enabled: true, ready: true, readinessKind: "breaker_half_open",
        stateLabel: "熔断恢复探测中", modeLabel, modelLabel: modelLabel || "默认模型", tierLabel, fallbackModelLabel, tone: "warn",
        warnBanner: "Laya 正在执行半开探测以验证服务恢复；探测成功将自动切回正常状态。",
        supportsMultimodal, endpointConfigured: true, onnxAvailable, breaker, health24h,
      };
    }
    return {
      ...engineTelemetry,
      loaded: true, enabled: true, ready: true, readinessKind: "ready",
      stateLabel: "Laya 已就绪", modeLabel, modelLabel: modelLabel || "默认模型", tierLabel, fallbackModelLabel, tone: "ok",
      warnBanner: "",
      supportsMultimodal, endpointConfigured: true, onnxAvailable, breaker, health24h,
    };
  }

  function buildAutoGatesState(snapshots) {
    const meta = layaSummaryMeta(snapshots.laya);
    const layaData = snapshots.laya?.phase === "ready" ? snapshots.laya.data : null;
    const replySettings = (snapshots.replyRole?.phase === "ready" ? snapshots.replyRole.settings : null)
      || (snapshots.reply?.phase === "ready" ? snapshots.reply.settings : null);
    const groupSettings = snapshots.groupParticipation?.phase === "ready" ? snapshots.groupParticipation.settings : null;
    const imageReviewSettings = snapshots.imageReview?.phase === "ready" ? snapshots.imageReview.settings : null;
    const proactiveSettings = snapshots.proactive?.phase === "ready" ? snapshots.proactive.settings : null;
    const stateSettings = snapshots.state?.phase === "ready" ? snapshots.state.settings : null;
    const decisionFields = layaData?.decision_fields && typeof layaData.decision_fields === "object"
      ? layaData.decision_fields
      : null;

    return AUTO_PIGGYBACK_GATES.map(gate => {
      if (!meta.loaded) {
        return { ...gate, state: "unknown", pill: snapshots.laya?.phase === "loading" ? "读取中" : "待连接", actionJump: null };
      }
      if (!meta.enabled) {
        return { ...gate, state: "off", pill: "未启用 Laya", actionJump: null };
      }
      if (meta.readinessKind === "breaker_open") {
        return { ...gate, state: "parent_off", pill: "熔断冷却中", actionJump: null };
      }
      if (meta.readinessKind === "not_ready") {
        return {
          ...gate,
          state: "parent_off",
          pill: "连接未就绪",
          actionJump: { next: "manage", tab: "models", subtab: "laya", label: "检查连接", dualReason: "检查并补齐 Laya 判断模型连接配置", dualFocus: '[data-laya-field="mode"]' },
        };
      }
      if (gate.id === "followup_guard") {
        return { ...gate, state: "active", pill: "自动生效中", actionJump: null };
      }
      if (gate.id === "role_intervention") {
        if (stateSettings && stateSettings.enabled === false) {
          return { ...gate, state: "parent_off", pill: "状态维护未开", actionJump: gate.jump };
        }
        return { ...gate, state: "active", pill: "自动生效中", actionJump: null };
      }
      if (gate.id === "private_closing") {
        if (!replySettings) return { ...gate, state: "unknown", pill: "随主开关联动", actionJump: null };
        const winSec = Number(replySettings.private_closing_guard_window_seconds);
        const winHint = Number.isFinite(winSec) && winSec > 0 ? ` · 窗口 ${Math.round(winSec / 60)} 分钟` : "";
        return replySettings.private_closing_guard_enabled === true
          ? { ...gate, requirement: `${gate.requirement}${winHint}`, state: "active", pill: "自动生效中", actionJump: null }
          : { ...gate, state: "parent_off", pill: "收尾沉默未开", actionJump: gate.jump };
      }
      if (gate.id === "group_repeat") {
        if (!groupSettings) return { ...gate, state: "unknown", pill: "随主开关联动", actionJump: null };
        const engineMap = { probability: "固定概率", auto_jev: "自动优先 Laya", laya_only: "仅 Laya 语义" };
        const engineVal = String(groupSettings.group_repeat_decision_engine || "probability");
        const engineText = engineMap[engineVal] || engineVal;
        const confVal = Number(groupSettings.group_repeat_laya_confidence_threshold);
        const cdVal = Number(groupSettings.group_repeat_interrupt_cooldown_minutes);
        const metaParts = [gate.requirement, engineText];
        if (Number.isFinite(confVal) && engineVal !== "probability") metaParts.push(`门槛 ${confVal.toFixed(2)}`);
        if (Number.isFinite(cdVal)) metaParts.push(`冷却 ${Math.round(cdVal)} 分`);
        return groupSettings.enable_group_repeat_follow === true
          ? { ...gate, requirement: metaParts.join(" · "), state: "active", pill: "自动生效中", actionJump: null }
          : { ...gate, state: "parent_off", pill: "复读跟读未开", actionJump: gate.jump };
      }
      if (gate.id === "image_review_gate") {
        if (!meta.supportsMultimodal) {
          return { ...gate, state: "parent_off", pill: "需多模态后端", actionJump: gate.multimodalJump || null };
        }
        if (!imageReviewSettings) {
          return { ...gate, state: "unknown", pill: "随成图审核联动", actionJump: null };
        }
        if (imageReviewSettings.enable_group_nsfw_private_fallback !== true) {
          return { ...gate, state: "parent_off", pill: "成图审核未开", actionJump: gate.jump };
        }
        const minConf = Number(imageReviewSettings.group_nsfw_image_review_min_confidence);
        const timeoutS = Number(imageReviewSettings.group_nsfw_image_review_timeout_seconds);
        const paramHint = Number.isFinite(minConf) && Number.isFinite(timeoutS)
          ? ` · 把握≥${minConf.toFixed(2)} / ${timeoutS.toFixed(1)}s`
          : "";
        return { ...gate, requirement: `${gate.requirement}${paramHint}`, state: "active", pill: "多模态预审生效", actionJump: null };
      }
      if (gate.id === "proactive_judge_prescreen") {
        if (!proactiveSettings) return { ...gate, state: "unknown", pill: "随主动自评联动", actionJump: null };
        if (proactiveSettings.enabled !== true) {
          return { ...gate, state: "parent_off", pill: "主动联系未开", actionJump: gate.masterJump || gate.jump };
        }
        const judgeScore = Number(proactiveSettings.proactive_persona_judge_threshold);
        const scoreHint = Number.isFinite(judgeScore) ? ` · 及格线 ${Math.round(judgeScore)} 分` : "";
        return proactiveSettings.enable_llm_proactive_persona_judge === true
          ? { ...gate, requirement: `${gate.requirement}${scoreHint}`, state: "active", pill: "自动生效中", actionJump: null }
          : { ...gate, state: "parent_off", pill: "开口自评未开", actionJump: gate.jump };
      }
      if (gate.id === "conversation") {
        if (decisionFields && DECISION_FIELD_SPECS.every(d => decisionFields[d.key] === false)) {
          return { ...gate, state: "parent_off", pill: "分类维度全关", actionJump: null, actionDrawer: gate.openDrawer };
        }
        return { ...gate, state: "active", pill: "自动生效中", actionJump: null };
      }
      if (gate.id === "expression_style_preseal") {
        if (decisionFields && decisionFields.reply_intent === false && decisionFields.reply_style === false) {
          return { ...gate, state: "parent_off", pill: "意图/风格未开", actionJump: null, actionDrawer: gate.openDrawer };
        }
        return { ...gate, state: "active", pill: "自动生效中", actionJump: null };
      }
      if (gate.id === "dsh_completion") {
        if (snapshots.dshTasks?.enabled === true) {
          return { ...gate, state: "active", pill: "随 DSH 联动", actionJump: null };
        }
        if (snapshots.dshTasks?.enabled === false) {
          return { ...gate, state: "parent_off", pill: "DSH 桥接未开", actionJump: null };
        }
        return { ...gate, state: "unknown", pill: "待检测 DSH 状态", actionJump: null };
      }
      if (gate.id === "group_view_rhythm") {
        if (!replySettings || !Object.hasOwn(replySettings, "group_talk_value")) {
          return { ...gate, state: "unknown", pill: "随活跃度联动", actionJump: null };
        }
        const talkVal = Number(replySettings.group_talk_value);
        if (Number.isFinite(talkVal) && talkVal > 0 && replySettings.group_wakeup_enabled !== false) {
          return { ...gate, requirement: `Laya + 自然活跃度 ${talkVal.toFixed(2)}（wait 观望 12s）`, state: "active", pill: "自然观望中", actionJump: null };
        }
        return { ...gate, state: "parent_off", pill: "活跃度为 0", actionJump: null, actionScrollRow: gate.scrollRow };
      }
      if (gate.id === "post_reply_sticker_guard") {
        const rt = snapshots.hostOptions?.laya_runtime;
        if (!rt || !Object.hasOwn(rt, "post_reply_sticker_enabled")) {
          return { ...gate, state: "unknown", pill: "随补片开关联动", actionJump: null };
        }
        return rt.post_reply_sticker_enabled === true
          ? { ...gate, state: "active", pill: "护栏生效中", actionJump: null }
          : { ...gate, state: "parent_off", pill: "表情补片未开", actionJump: null, actionScrollRow: gate.scrollRow };
      }
      if (gate.id === "memory_companion_gates") {
        const mc = layaData?.memory_companion_laya;
        if (!mc || typeof mc !== "object") {
          return { ...gate, state: "unknown", pill: "待探测记忆插件", actionJump: null };
        }
        if (mc.detected !== true) {
          return { ...gate, state: "off", pill: "未检测到记忆插件", actionJump: null };
        }
        const recallOn = mc.recall_gate_mode && mc.recall_gate_mode !== "off" && mc.recall_gate_mode !== "rules_only";
        const writeOn = mc.write_gate_engine === "auto_jev";
        if (recallOn || writeOn) {
          return { ...gate, state: "active", pill: "跨插件联动中", actionJump: null };
        }
        return { ...gate, state: "parent_off", pill: "记忆侧仅本地规则", actionJump: null };
      }
      if (gate.id === "external_plugin") {
        return { ...gate, state: "active", pill: "总线共享中", actionJump: null };
      }
      return { ...gate, state: "unknown", pill: "自动联动", actionJump: null };
    });
  }

  function unwrapResponse(response) {
    const wrapped = response?.status === "error" ? response
      : ["ok", "error"].includes(response?.status) && response?.data !== undefined ? response
        : ["ok", "error"].includes(response?.data?.status) && response?.data?.data !== undefined ? response.data : null;
    if (wrapped?.status === "error") {
      const code = wrapped.data?.code || wrapped.message || "request_failed";
      throw Object.assign(new Error(wrapped.message || code), {
        code,
        reason: wrapped.reason,
        data: wrapped.data,
      });
    }
    if (wrapped?.data?.status === "error") {
      const code = wrapped.data.data?.code || wrapped.data.message || "request_failed";
      throw Object.assign(new Error(wrapped.data.message || code), {
        code,
        reason: wrapped.data.reason,
        data: wrapped.data.data,
      });
    }
    const value = wrapped ? wrapped.data : response;
    if (!value || typeof value !== "object") {
      throw Object.assign(new Error("invalid_response"), { code: "invalid_response" });
    }
    return value;
  }

  const routeMissing = error => error?.status === 404
    || error?.code === "route_not_found"
    || /未找到该路由|route (?:was )?not found|no matching route|not found|404/i.test(
      String(error?.message || error?.code || "")
    );

  const DUAL_ZONE_NAV_TTL_MS = 10 * 60 * 1000;

  function readDualZoneNav(expectedTarget = "") {
    if (typeof window === "undefined") return null;
    const raw = window.__CompanionLayaDualZoneNav;
    if (!raw || typeof raw !== "object") return null;
    if (raw.createdAt && Date.now() - Number(raw.createdAt) > DUAL_ZONE_NAV_TTL_MS) {
      window.__CompanionLayaDualZoneNav = null;
      return null;
    }
    if (expectedTarget && raw.to !== expectedTarget) return null;
    return raw;
  }

  function recordDualZoneJump(payload = {}) {
    if (typeof window === "undefined") return null;
    const record = {
      from: String(payload.from || "hub"),
      fromLabel: String(payload.fromLabel || "Laya 控制中心"),
      to: String(payload.to || "models"),
      focusSelector: String(payload.focusSelector || ""),
      openCollapsible: String(payload.openCollapsible || ""),
      reason: String(payload.reason || ""),
      focused: false,
      createdAt: Date.now(),
    };
    window.__CompanionLayaDualZoneNav = record;
    return record;
  }

  function clearDualZoneNav() {
    if (typeof window !== "undefined") {
      window.__CompanionLayaDualZoneNav = null;
    }
  }

  function renderReturnBreadcrumb() {
    const nav = readDualZoneNav("hub");
    if (!nav) return "";
    return `<nav class="laya-dual-breadcrumb" data-laya-return-breadcrumb aria-label="快捷返回来源页">
      <button type="button" class="laya-dual-breadcrumb-back" data-laya-return-back data-go="manage" data-manage="models" data-manage-subtab="laya">
        ${icon("arrow-left")}<span>返回 ${esc(nav.fromLabel || "Laya 判断（引擎机房）")}</span>
      </button>
      ${nav.reason ? `<span class="laya-dual-breadcrumb-note">${esc(nav.reason)}</span>` : ""}
      <button type="button" class="laya-dual-breadcrumb-dismiss" data-laya-return-dismiss aria-label="关闭返回提示">${icon("x")}</button>
    </nav>`;
  }

  function isReducedMotion() {
    return Boolean(
      (typeof document !== "undefined" && (
        document.body?.classList?.contains?.("reduce-motion")
        || ["low", "off"].includes(document.documentElement?.dataset?.motion)
      ))
      || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
    );
  }

  function focusAndHighlightTarget(target, { block = "center" } = {}) {
    if (!target) return;
    target.scrollIntoView?.({ behavior: isReducedMotion() ? "instant" : "smooth", block });
    if (typeof window.CompanionSearchHighlight === "function") {
      window.CompanionSearchHighlight(target);
    } else {
      target.classList?.add?.("is-search-target");
      const timer = setTimeout(() => target.classList?.remove?.("is-search-target"), 2400);
      timer?.unref?.();
    }
    const focusable = target.matches?.("button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]")
      ? target
      : target.querySelector?.("button:not([disabled]), input:not([disabled]), select:not([disabled]), summary");
    if (focusable) {
      focusable.focus?.({ preventScroll: true });
    } else if (typeof target.setAttribute === "function") {
      if (!target.hasAttribute?.("tabindex")) target.setAttribute("tabindex", "-1");
      target.focus?.({ preventScroll: true });
    }
  }

  function consumeDualZoneFocus() {
    if (!root || root.nodeType !== 1 || root.isConnected === false || state.loading) return false;
    const nav = readDualZoneNav("hub");
    if (!nav || nav.focused) return false;
    if (nav.openCollapsible) {
      openCollapsibleGroup(nav.openCollapsible);
    }
    const sel = String(nav.focusSelector || "").trim();
    if (!sel) {
      nav.focused = true;
      return true;
    }
    const gen = mountGeneration;
    nav.focused = true;
    const applyFocus = () => {
      const isSameNav = readDualZoneNav("hub") === nav;
      if (gen !== mountGeneration || !root || root.nodeType !== 1 || root.isConnected === false || state.loading || !isSameNav) {
        if (isSameNav) nav.focused = false;
        return;
      }
      let target = null;
      for (const part of sel.split(",").map(s => s.trim()).filter(Boolean)) {
        try { target = root.querySelector(part); } catch { target = null; }
        if (target) break;
      }
      if (!target) {
        if (readDualZoneNav("hub") === nav) nav.focused = false;
        return;
      }
      let cur = target.parentElement;
      while (cur && cur !== root) {
        if (cur.tagName === "DETAILS" && !cur.open) cur.open = true;
        cur = cur.parentElement;
      }
      focusAndHighlightTarget(target, { block: "center" });
    };
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(applyFocus);
    else applyFocus();
    return true;
  }

  function jumpBannerMarkup(options = {}) {
    const contextText = typeof options.text === "string" && options.text.trim()
      ? options.text.trim()
      : "所有 Laya / JEV 开关现已汇总至「决策 → Laya 控制中心」，可一键统调";
    const buttonText = typeof options.cta === "string" && options.cta.trim()
      ? options.cta.trim()
      : "前往控制中心 ›";
    const extraClass = options.compact ? " is-compact" : "";
    const dualAttrs = options.fromModels
      ? ` data-laya-dual-jump="hub"${options.openCollapsible ? ` data-laya-dual-collapsible="${esc(options.openCollapsible)}"` : ""}${options.focusSelector ? ` data-laya-dual-focus="${esc(options.focusSelector)}"` : ""}${options.reason ? ` data-laya-dual-reason="${esc(options.reason)}"` : ""}`
      : "";
    return `<aside class="laya-hub-jump-banner${extraClass}" role="note" aria-label="Laya 决策控制中心入口">
      <span class="laya-hub-jump-copy">${icon("cpu")}<span>${esc(contextText)}</span></span>
      <button type="button" class="laya-hub-jump-btn" data-laya-hub-jump${dualAttrs} data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">${esc(buttonText)}</button>
    </aside>`;
  }

  let root = null;
  let mountGeneration = 0;
  let loadTicket = 0;
  let guardUnregister = null;
  let cancelDeferredSlotPaint = null;
  let modalReturnSelector = "";
  let sandboxReturnSelector = "";
  let pendingDualZoneNav = null;
  let detachPendingDualNavWatchers = null;
  let state = createInitialState();

  function clearPendingDualZoneNav() {
    pendingDualZoneNav = null;
    if (typeof detachPendingDualNavWatchers === "function") {
      try { detachPendingDualNavWatchers(); } catch {}
      detachPendingDualNavWatchers = null;
    }
  }

  function hasAnyDirtyGuard(ownDirty) {
    if (ownDirty) return true;
    if (typeof window === "undefined") return false;
    if ((window.CompanionPageGuards?.dirty?.()?.length || 0) > 0) return true;
    if ((window.CompanionWorkbench?.dirtyEditors?.()?.length || 0) > 0) return true;
    if ((window.CompanionProduct?.workspaceDirtyDrafts?.()?.length || 0) > 0) return true;
    return false;
  }

  function attachDualNavCancelWatchers(triggerEvent, onCancel) {
    if (typeof document === "undefined" || typeof document.addEventListener !== "function") return null;
    const dlg = document.querySelector?.("#confirmationDialog");
    const onDocClick = ev => {
      if (ev === triggerEvent) return;
      const activeDlg = dlg || document.querySelector?.("#confirmationDialog");
      if (activeDlg?.open && activeDlg.getAttribute?.("aria-busy") === "true") return;
      if (ev.target?.closest?.("#confirmationAccept, #confirmationSave")) return;
      let inOpenDialog = false;
      if (activeDlg && activeDlg.open && activeDlg.contains?.(ev.target)) {
        if (ev.target !== activeDlg) {
          inOpenDialog = true;
        } else if (typeof activeDlg.getBoundingClientRect === "function") {
          const b = activeDlg.getBoundingClientRect();
          if ((b.width > 0 || b.height > 0)
            && ev.clientX >= b.left && ev.clientX <= b.right
            && ev.clientY >= b.top && ev.clientY <= b.bottom) {
            inOpenDialog = true;
          }
        }
      }
      if (inOpenDialog && !ev.target?.closest?.("#confirmationCancel")) return;
      onCancel();
    };
    const onDocKeydown = ev => {
      if (ev.key !== "Escape") return;
      const activeDlg = dlg || document.querySelector?.("#confirmationDialog");
      if (activeDlg?.open && activeDlg.getAttribute?.("aria-busy") === "true") return;
      onCancel();
    };
    const onDialogClose = () => {
      if (!dlg || dlg.returnValue !== "confirm") onCancel();
    };
    document.addEventListener("click", onDocClick, true);
    document.addEventListener("keydown", onDocKeydown, true);
    dlg?.addEventListener?.("close", onDialogClose);
    return () => {
      document.removeEventListener("click", onDocClick, true);
      document.removeEventListener("keydown", onDocKeydown, true);
      dlg?.removeEventListener?.("close", onDialogClose);
    };
  }

  function stagePendingDualZoneNav(pending, triggerEvent) {
    clearPendingDualZoneNav();
    pendingDualZoneNav = pending;
    detachPendingDualNavWatchers = attachDualNavCancelWatchers(triggerEvent, clearPendingDualZoneNav);
  }

  function createInitialState(options = {}) {
    return {
      scopeKind: typeof options.scopeKind === "string" ? options.scopeKind : "",
      harassmentApi: typeof options.harassmentApi === "string" ? options.harassmentApi : "",
      targetId: typeof options.targetId === "string" ? options.targetId : "",
      roleId: typeof options.roleId === "string" ? options.roleId : "",
      onSaved: typeof options.onSaved === "function" ? options.onSaved : null,
      concreteWindowSelected: false,
      scopeTargetLabel: "",
      scopeWriteMode: "role",
      loading: false,
      busy: false,
      busyLabel: "",
      notice: "",
      bad: false,
      draft: {},
      collapsibleOpen: {
        advanced_thresholds: false,
        bundle_subsystems: false,
        subscene_context: false,
      },
      pendingPreset: null,
      failedChanges: null,
      failedSummary: "",
      sandbox: {
        open: false,
        entering: false,
        text: "",
        scopeKind: typeof options.scopeKind === "string" && options.scopeKind ? options.scopeKind : "private",
        compareBundle: false,
        running: false,
        result: null,
        error: "",
        unsupported: false,
      },
      snapshots: {
        laya: { phase: "loading", data: null, route: "" },
        reply: { phase: "loading", settings: null, raw: null, editToken: "", route: "", layer: "role" },
        replyRole: { phase: "loading", settings: null, raw: null, editToken: "", route: "", layer: "role" },
        replyWindow: { phase: "idle", settings: null, raw: null, editToken: "", route: "", layer: "window" },
        harassment: { phase: "loading", settings: null, editToken: "", route: "" },
        hostOptions: { phase: "loading", poke: null, qq_pre_reply_reaction: null, laya_runtime: null, dsh_tasks: null, editTokens: {} },
        dshTasks: { phase: "loading", enabled: null },
        proactive: { phase: "loading", settings: null, editToken: "", route: "config" },
        qzone: { phase: "loading", settings: null, editToken: "", route: "" },
        groupParticipation: { phase: "loading", settings: null },
        imageReview: { phase: "loading", settings: null, editToken: "", route: "" },
        busyGate: { phase: "loading", settings: null, editToken: "", route: "" },
        state: { phase: "loading", settings: null, roleEditToken: "", route: "" },
      },
    };
  }

  function resolveEndpoints() {
    const product = window.CompanionProduct;
    const role = product?.role?.() || null;
    const target = product?.target?.() || null;
    const selection = product?.selection?.() || null;
    const roleTarget = product?.roleTarget?.() || null;
    const targets = product?.targets?.() || [];
    const ownerRole = role?.model_api
      ? role
      : targets.find(item => item.scope_kind === "private" && item.roles?.some(r => r.role_id === selection?.role_id))
        ?.roles?.find(r => r.role_id === selection?.role_id) || role;

    const concreteWindowSelected = Boolean(
      selection?.target_id
      && target
      && target.target_id === selection.target_id
      && target.participant_id !== "*"
      && target.group_id !== "*"
    );
    const scopeKind = state.scopeKind || target?.scope_kind || roleTarget?.scope_kind || "";
    const windowReplyFull = (concreteWindowSelected && target?.scope_kind === "private"
      ? product?.windowRole?.()?.reply_api : null) || role?.reply_api || "";
    const roleReplyFull = role?.reply_api || windowReplyFull || "";
    const configFull = role?.config_api
      || (roleReplyFull && roleReplyFull.endsWith("/reply") ? roleReplyFull.slice(0, -"/reply".length) + "/config" : "");
    const modelFull = ownerRole?.model_api || role?.model_api || "";
    const stateFull = role?.state_api || ownerRole?.state_api || "";
    const harassmentRoute = state.harassmentApi
      || (scopeKind === "private" && windowReplyFull ? relativePath(windowReplyFull) + "/harassment" : "");
    const scopeTargetLabel = (typeof product?.targetLabel === "function" && target)
      ? product.targetLabel(target)
      : (scopeKind === "group" ? "当前群聊窗口" : scopeKind === "private" ? "当前私聊窗口" : "");

    return {
      scopeKind,
      concreteWindowSelected,
      scopeTargetLabel,
      modelRoute: relativePath(modelFull),
      replyRoleRoute: relativePath(roleReplyFull),
      replyWindowRoute: concreteWindowSelected ? relativePath(windowReplyFull) : "",
      configRoute: relativePath(configFull),
      stateRoute: relativePath(stateFull),
      harassmentRoute: relativePath(harassmentRoute),
      hostOptionsRoute: "host-options",
      proactiveConfigRoute: "config",
      selection: selection || {},
    };
  }

  function currentContext() {
    return {
      scopeKind: state.scopeKind,
      concreteWindowSelected: state.concreteWindowSelected,
      scopeWriteMode: state.scopeWriteMode,
    };
  }

  async function apiRequest(method, route, payload, query) {
    const product = window.CompanionProduct;
    const bridge = product?.bridgeNow?.() || (product?.bridgeFor ? await product.bridgeFor() : window.AstrBotPluginPage);
    if (!bridge || typeof bridge.apiGet !== "function" || typeof bridge.apiPost !== "function") {
      throw Object.assign(new Error("页面连接尚未就绪，请稍后重试。"), { code: "bridge_unavailable" });
    }
    let timer;
    try {
      const call = method === "GET"
        ? (query ? bridge.apiGet(route, query) : bridge.apiGet(route))
        : bridge.apiPost(route, payload);
      const raw = await Promise.race([
        call,
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(Object.assign(new Error("请求超时，请稍后重试。"), { code: "bridge_timeout" })), 15000);
          timer?.unref?.();
        }),
      ]);
      const result = unwrapResponse(raw);
      if (method !== "GET" && !/\/(?:test|decide|dry-run|preview)$/.test(String(route || ""))) {
        const detail = { source: "laya-control-center", domain: "laya", group: "conversation.presentation", route };
        if (typeof product?.emitConfigChanged === "function") product.emitConfigChanged(detail);
        else {
          product?.invalidateGetCache?.();
          window.CompanionWorkbench?.invalidateCache?.();
        }
      }
      return result;
    } finally {
      clearTimeout(timer);
    }
  }

  async function cepLayaSlotApi(method, route, payload, reqOpts) {
    const verb = String(method || "GET").toUpperCase();
    const product = window.CompanionProduct;
    if (product && typeof product.request === "function") {
      if (typeof product.hosted !== "function" || product.hosted()) {
        return product.request(verb, route, payload, reqOpts);
      }
    }
    const bridge = product?.bridgeNow?.() || (product?.bridgeFor ? await product.bridgeFor() : window.AstrBotPluginPage);
    if (!bridge || typeof bridge.apiGet !== "function" || typeof bridge.apiPost !== "function") {
      throw Object.assign(new Error("页面连接尚未就绪，请稍后重试。"), { code: "bridge_unavailable" });
    }
    let timer;
    try {
      const call = verb === "GET"
        ? (payload && Object.keys(payload).length ? bridge.apiGet(route, payload) : bridge.apiGet(route))
        : bridge.apiPost(route, payload);
      const raw = await Promise.race([
        call,
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(Object.assign(new Error("请求超时，请稍后重试。"), { code: "bridge_timeout" })), 15000);
          timer?.unref?.();
        }),
      ]);
      return unwrapResponse(raw);
    } finally {
      clearTimeout(timer);
    }
  }

  function resolveCompanionSubValue(id) {
    const spec = COMPANION_SUB_SPECS[id];
    if (!spec) return { available: false, savedValue: null, value: null, dirty: false };
    let container = null;
    if (spec.source === "laya_runtime") {
      container = state.snapshots.hostOptions?.phase === "ready" ? state.snapshots.hostOptions.laya_runtime : null;
    } else if (spec.source === "qq_reaction") {
      container = state.snapshots.hostOptions?.phase === "ready" ? state.snapshots.hostOptions.qq_pre_reply_reaction : null;
    } else if (spec.source === "group_banter_fast_path") {
      container = state.snapshots.hostOptions?.phase === "ready" ? state.snapshots.hostOptions.group_banter_fast_path : null;
    } else if (spec.source === "reply") {
      const ctx = currentContext();
      const layerInfo = resolveSwitchLayer(spec, ctx);
      container = resolveReplySnapshotForLayer(state.snapshots, layerInfo.replySlot)?.settings
        || state.snapshots.replyRole?.settings || null;
    } else if (spec.source === "group_participation") {
      container = state.snapshots.groupParticipation?.phase === "ready" ? state.snapshots.groupParticipation.settings : null;
    } else if (spec.source === "image_review") {
      container = state.snapshots.imageReview?.phase === "ready" ? state.snapshots.imageReview.settings : null;
    }
    if (!container || !Object.hasOwn(container, spec.field)) {
      return { available: false, savedValue: null, value: null, dirty: false };
    }
    const savedValue = spec.normalize(container[spec.field]);
    const hasDraft = Object.hasOwn(state.draft, id);
    const value = hasDraft ? spec.normalize(state.draft[id]) : savedValue;
    return { available: true, savedValue, value, dirty: value !== savedValue };
  }

  function dirtyIds() {
    const ctx = currentContext();
    const resolved = resolveSwitchStates(state.snapshots, state.draft, ctx);
    const resolvedAdv = resolveAdvancedStates(state.snapshots, state.draft, ctx);
    const companionDirty = Object.keys(COMPANION_SUB_SPECS).filter(id => resolveCompanionSubValue(id).dirty);
    return [
      ...ALL_SWITCHES.filter(spec => resolved[spec.id]?.dirty).map(spec => spec.id),
      ...ADVANCED_CONTROLS.filter(spec => resolvedAdv[spec.id]?.dirty).map(spec => spec.id),
      ...companionDirty,
    ];
  }

  function guardFieldLabels() {
    const ids = dirtyIds();
    if (ids.length) {
      return ids.map(id => SWITCH_BY_ID[id]?.title || ADVANCED_BY_ID[id]?.title || COMPANION_SUB_SPECS[id]?.title || id);
    }
    if (state.busy) {
      return [state.busyLabel || "正在同步 Laya 配置"];
    }
    return [];
  }

  function isDirty() {
    return Boolean(root) && (state.busy || dirtyIds().length > 0);
  }

  function discardDraft({ preservePendingNav = false } = {}) {
    if (!preservePendingNav) clearPendingDualZoneNav();
    state.draft = {};
    state.failedChanges = null;
    state.failedSummary = "";
    state.pendingPreset = null;
    state.notice = "";
    state.bad = false;
    patchDiscardInPlace();
    return true;
  }

  async function saveBeforeLeave() {
    if (state.busy) {
      return { error: "Laya 控制中心正在保存，请等待当前保存完成后再离开。" };
    }
    const ok = await saveDirtyDraft({ preservePendingNav: true });
    if (ok === true && !isDirty()) {
      if (pendingDualZoneNav) pendingDualZoneNav.approved = true;
      return true;
    }
    return ok && typeof ok === "object" && ok.error
      ? ok
      : { error: state.notice || "Laya 控制中心仍有未保存改动，请先核对后再离开。" };
  }

  function discardBeforeLeave() {
    if (state.busy) {
      return { error: "正在保存，请等待结果后再切换。" };
    }
    const ok = discardDraft({ preservePendingNav: true });
    if (ok === true && pendingDualZoneNav) pendingDualZoneNav.approved = true;
    return ok;
  }

  function notifyToast(message) {
    if (!message) return;
    if (typeof window.CompanionToast === "function") {
      window.CompanionToast(message);
    }
  }

  async function loadAll({ preserveDraft = false } = {}) {
    if (!root) return;
    const currentGeneration = mountGeneration;
    const currentTicket = ++loadTicket;
    const endpoints = resolveEndpoints();
    if (!state.scopeKind && endpoints.scopeKind) state.scopeKind = endpoints.scopeKind;
    state.targetId = endpoints.selection?.target_id || state.targetId || "";
    state.roleId = endpoints.selection?.role_id || state.roleId || "";
    state.concreteWindowSelected = endpoints.concreteWindowSelected;
    state.scopeTargetLabel = endpoints.scopeTargetLabel;
    if (!state.concreteWindowSelected && state.scopeWriteMode === "window") {
      state.scopeWriteMode = "role";
    }
    if (!state.sandbox.open && endpoints.scopeKind) {
      state.sandbox.scopeKind = endpoints.scopeKind;
    }
    state.loading = true;
    if (!preserveDraft) {
      state.draft = {};
      state.failedChanges = null;
      state.failedSummary = "";
    }
    paint();

    /* 始终在具体会话选中时并行读取 replyWindow，以侦测窗口覆盖遮蔽并支持一键清除覆盖 */
    const needWindowReply = Boolean(
      state.concreteWindowSelected && endpoints.replyWindowRoute
    );

    const tasks = {
      laya: endpoints.modelRoute
        ? apiRequest("GET", endpoints.modelRoute + "/laya").then(
            data => ({ phase: "ready", data, route: endpoints.modelRoute }),
            error => ({ phase: "error", data: null, route: endpoints.modelRoute, reason: error.message || "无法读取 Laya 配置" })
          )
        : Promise.resolve({ phase: "unavailable", data: null, route: "", reason: "未绑定模型配置接口" }),

      replyRole: endpoints.replyRoleRoute
        ? apiRequest("GET", endpoints.replyRoleRoute, undefined, { layer: "role" }).then(
            data => ({
              phase: "ready",
              settings: data.settings || {},
              raw: data,
              editToken: data.edit_token || "",
              route: endpoints.replyRoleRoute,
              layer: "role",
            }),
            error => ({ phase: "error", settings: null, raw: null, editToken: "", route: endpoints.replyRoleRoute, layer: "role", reason: error.message || "回复配置暂不可读" })
          )
        : Promise.resolve({ phase: "unavailable", settings: null, raw: null, editToken: "", route: "", layer: "role", reason: "请先选择角色会话" }),

      replyWindow: needWindowReply
        ? apiRequest("GET", endpoints.replyWindowRoute, undefined, { layer: "window" }).then(
            data => ({
              phase: "ready",
              settings: data.settings || {},
              raw: data,
              editToken: data.edit_token || "",
              route: endpoints.replyWindowRoute,
              layer: "window",
            }),
            error => ({ phase: "error", settings: null, raw: null, editToken: "", route: endpoints.replyWindowRoute, layer: "window", reason: error.message || "本会话回复覆盖暂不可读" })
          )
        : Promise.resolve({ phase: "idle", settings: null, raw: null, editToken: "", route: endpoints.replyWindowRoute || "", layer: "window" }),

      harassment: endpoints.scopeKind === "private" && endpoints.harassmentRoute
        ? apiRequest("GET", endpoints.harassmentRoute).then(
            data => ({
              phase: "ready",
              settings: data.settings || {},
              editToken: data.edit_token || "",
              route: endpoints.harassmentRoute,
            }),
            error => ({
              phase: routeMissing(error) ? "scope_private_only" : "error",
              settings: null,
              editToken: "",
              route: endpoints.harassmentRoute,
              reason: routeMissing(error) ? "仅私聊窗口生效" : (error.message || "防骚扰设置暂不可读"),
            })
          )
        : Promise.resolve({
            phase: endpoints.scopeKind === "group" ? "scope_private_only" : "unavailable",
            settings: null,
            editToken: "",
            route: endpoints.harassmentRoute,
            reason: endpoints.scopeKind === "group" ? "仅私聊窗口生效" : "请切换到私聊窗口调整",
          }),

      hostOptions: apiRequest("GET", endpoints.hostOptionsRoute).then(
        data => ({
          phase: "ready",
          poke: data.poke || null,
          qq_pre_reply_reaction: data.qq_pre_reply_reaction || null,
          laya_runtime: data.laya_runtime && typeof data.laya_runtime === "object" ? data.laya_runtime : null,
          group_banter_fast_path: data.group_banter_fast_path && typeof data.group_banter_fast_path === "object" ? data.group_banter_fast_path : null,
          dsh_tasks: data.dsh_tasks && typeof data.dsh_tasks === "object" ? data.dsh_tasks : null,
          editTokens: data.edit_tokens || {},
        }),
        error => ({ phase: "error", poke: null, qq_pre_reply_reaction: null, laya_runtime: null, group_banter_fast_path: null, dsh_tasks: null, editTokens: {}, reason: error.message || "宿主选项暂不可读" })
      ),

      proactive: apiRequest("GET", endpoints.proactiveConfigRoute, undefined, { sections: "proactive.contact" }).then(
        data => {
          const sec = data.sections?.["proactive.contact"];
          if (!sec || !sec.settings) {
            return { phase: "unavailable", settings: null, editToken: "", route: endpoints.proactiveConfigRoute, reason: "主动联系配置未就绪" };
          }
          return {
            phase: "ready",
            settings: sec.settings,
            editToken: sec.edit_token || "",
            route: endpoints.proactiveConfigRoute,
          };
        },
        error => ({ phase: "error", settings: null, editToken: "", route: endpoints.proactiveConfigRoute, reason: error.message || "主动联系暂不可读" })
      ),

      roleConfigs: endpoints.configRoute
        ? apiRequest("GET", endpoints.configRoute, undefined, { sections: "qzone,group_participation,image_review" }).then(
            data => ({ phase: "ready", sections: data.sections || {}, route: endpoints.configRoute }),
            error => ({
              phase: /unknown configuration section/i.test(String(error?.message || "")) ? "group_only_limited" : "error",
              sections: {},
              route: endpoints.configRoute,
              reason: translateReason(error?.message, "角色扩展配置暂不可读"),
            })
          )
        : Promise.resolve({ phase: "unavailable", sections: {}, route: "", reason: "当前会话无角色扩展配置接口" }),

      busyGate: endpoints.configRoute
        ? apiRequest("GET", endpoints.configRoute, undefined, { sections: "busy_gate" }).then(
            data => {
              const sec = data.sections?.busy_gate;
              if (sec && sec.available !== false && sec.disabled !== true && sec.settings) {
                return { phase: "ready", settings: sec.settings, editToken: sec.edit_token || "", route: endpoints.configRoute };
              }
              return { phase: "unavailable", settings: null, editToken: "", route: endpoints.configRoute, reason: "忙碌拦截配置未开放" };
            },
            () => ({ phase: "unavailable", settings: null, editToken: "", route: endpoints.configRoute, reason: "当前角色未开放忙碌拦截配置" })
          )
        : Promise.resolve({ phase: "unavailable", settings: null, editToken: "", route: "", reason: "当前会话无忙碌拦截接口" }),

      state: endpoints.stateRoute
        ? apiRequest("GET", endpoints.stateRoute).then(
            data => ({
              phase: "ready",
              settings: data.settings || {},
              roleEditToken: data.role_edit_token || "",
              route: endpoints.stateRoute,
            }),
            error => ({ phase: "error", settings: null, roleEditToken: "", route: endpoints.stateRoute, reason: error.message || "状态维护配置暂不可读" })
          )
        : Promise.resolve({ phase: "unavailable", settings: null, roleEditToken: "", route: "", reason: "当前会话未绑定状态维护" }),
    };

    const [laya, replyRole, replyWindow, harassment, hostOptions, proactive, roleConfigs, busyGateSnap, stateSnap] = await Promise.all([
      tasks.laya,
      tasks.replyRole,
      tasks.replyWindow,
      tasks.harassment,
      tasks.hostOptions,
      tasks.proactive,
      tasks.roleConfigs,
      tasks.busyGate,
      tasks.state,
    ]);
    if (currentGeneration !== mountGeneration || currentTicket !== loadTicket || !root) return;

    const qzoneSec = roleConfigs.sections?.qzone;
    const gpSec = roleConfigs.sections?.group_participation;
    const imgReviewSec = roleConfigs.sections?.image_review;

    const qzoneDisabledForGroupOnly = roleConfigs.phase === "group_only_limited"
      || qzoneSec?.available === false
      || qzoneSec?.disabled === true
      || qzoneSec?.reason === "group_only_role_unavailable";

    let qzoneSnapshot;
    if (qzoneDisabledForGroupOnly) {
      qzoneSnapshot = {
        phase: "scope_private_only",
        settings: null,
        editToken: "",
        route: roleConfigs.route,
        reason: "纯群聊角色不适用空间配置",
      };
    } else if (qzoneSec?.settings && Object.keys(qzoneSec.settings).length > 0) {
      qzoneSnapshot = {
        phase: "ready",
        settings: qzoneSec.settings,
        editToken: qzoneSec.edit_token || "",
        route: roleConfigs.route,
      };
    } else if (qzoneSec?.settings) {
      qzoneSnapshot = {
        phase: "ready",
        settings: qzoneSec.settings,
        editToken: qzoneSec.edit_token || "",
        route: roleConfigs.route,
      };
    } else {
      qzoneSnapshot = {
        phase: roleConfigs.phase === "ready" ? "unavailable" : roleConfigs.phase,
        settings: null,
        editToken: "",
        route: roleConfigs.route,
        reason: translateReason(qzoneSec?.reason || roleConfigs.reason, "空间配置未就绪"),
      };
    }

    const gpReady = gpSec && gpSec.available !== false && gpSec.disabled !== true && gpSec.settings;
    const imgReady = imgReviewSec && imgReviewSec.available !== false && imgReviewSec.disabled !== true && imgReviewSec.settings;

    const dshRaw = hostOptions?.dsh_tasks;
    const dshTasksSnap = dshRaw && typeof dshRaw.enabled === "boolean"
      ? { phase: "ready", enabled: dshRaw.enabled }
      : { phase: hostOptions?.phase === "ready" ? "unknown" : (hostOptions?.phase || "unknown"), enabled: null };

    state.snapshots = {
      laya,
      reply: replyRole,
      replyRole,
      replyWindow,
      harassment,
      hostOptions,
      dshTasks: dshTasksSnap,
      proactive,
      qzone: qzoneSnapshot,
      groupParticipation: gpReady
        ? { phase: "ready", settings: gpSec.settings, editToken: gpSec.edit_token || "", route: roleConfigs.route }
        : { phase: roleConfigs.phase === "ready" ? "unavailable" : roleConfigs.phase, settings: null, editToken: "", route: roleConfigs.route },
      imageReview: imgReady
        ? { phase: "ready", settings: imgReviewSec.settings, editToken: imgReviewSec.edit_token || "", route: roleConfigs.route }
        : { phase: roleConfigs.phase === "ready" ? "unavailable" : roleConfigs.phase, settings: null, editToken: "", route: roleConfigs.route },
      busyGate: busyGateSnap || { phase: "unavailable", settings: null, editToken: "", route: roleConfigs.route },
      state: stateSnap,
    };
    state.loading = false;
    paintWhenSlotIdle(currentGeneration, paint);
  }

  async function saveChangesMap(changeMap, summaryLabel, options = {}) {
    const entries = Object.entries(changeMap || {});
    if (!entries.length) return true;
    if (state.busy) return { error: "Laya 控制中心正在同步配置，请等待当前保存完成后再试。" };
    if (Object.hasOwn(changeMap, "proactive_persona_judge_exempt_purposes")) {
      const check = validateProactiveExemptPurposes(changeMap.proactive_persona_judge_exempt_purposes);
      if (!check.ok) {
        state.bad = true;
        state.notice = check.error;
        notifyToast(check.error);
        if (hasLiveDomRoot()) patchNoticeSlotInPlace();
        else paint();
        return { error: check.error };
      }
      changeMap = { ...changeMap, proactive_persona_judge_exempt_purposes: check.normalized };
    }
    const normalizedEntries = Object.entries(changeMap);
    const currentGeneration = mountGeneration;
    const ctx = options?.contextOverride && typeof options.contextOverride === "object"
      ? options.contextOverride
      : currentContext();
    state.busy = true;
    state.busyLabel = summaryLabel || "正在同步配置…";
    state.notice = "";
    state.bad = false;
    state.pendingPreset = null;
    paint();

    const grouped = new Map();
    const bucketItems = new Map();
    for (const [itemId, nextVal] of normalizedEntries) {
      const spec = SWITCH_BY_ID[itemId] || ADVANCED_BY_ID[itemId] || COMPANION_SUB_SPECS[itemId];
      if (!spec) continue;
      let bucketKey = spec.source === "laya_decision_field" ? "laya" : spec.source;
      if (spec.source === "reply") {
        const layerInfo = resolveSwitchLayer(spec, ctx);
        bucketKey = layerInfo.id === "window" ? "reply_window" : "reply_role";
      }
      const bucket = grouped.get(bucketKey) || {};
      if (spec.source === "laya_decision_field") {
        if (!bucket.decision_fields) {
          const baseFields = state.snapshots.laya?.data?.decision_fields || {};
          bucket.decision_fields = Object.fromEntries(
            DECISION_FIELD_SPECS.map(dim => [dim.key, baseFields[dim.key] !== false])
          );
        }
        bucket.decision_fields[spec.field] = Boolean(nextVal);
      } else {
        bucket[spec.field] = nextVal;
      }
      grouped.set(bucketKey, bucket);
      const list = bucketItems.get(bucketKey) || [];
      list.push([itemId, nextVal]);
      bucketItems.set(bucketKey, list);
    }

    const failures = [];
    const failedChanges = {};
    const succeededIds = [];
    let updatedCount = 0;

    const runBucket = async (bucketKey, fields) => {
      const items = bucketItems.get(bucketKey) || [];
      const count = items.length || Object.keys(fields).length;
      try {
        if (bucketKey === "laya") {
          const snap = state.snapshots.laya;
          if (!snap?.route || !snap.data) throw new Error("Laya 全局配置未就绪");
          const updated = await apiRequest("POST", snap.route + "/laya/save", {
            revision: snap.data.revision,
            changes: fields,
          });
          if (currentGeneration === mountGeneration && root) {
            state.snapshots.laya = { phase: "ready", data: updated, route: snap.route };
          }
          if (typeof window !== "undefined") {
            if (typeof window.CompanionProduct?.emitConfigChanged === "function") {
              window.CompanionProduct.emitConfigChanged({ source: "laya-control-center", domain: "laya", group: "laya" });
            } else {
              window.CompanionProduct?.invalidateGetCache?.();
            }
          }
        } else if (bucketKey === "reply_role") {
          const snap = state.snapshots.replyRole || state.snapshots.reply;
          if (!snap?.route || !snap.editToken) throw new Error("角色默认回复配置令牌未就绪");
          await apiRequest("POST", snap.route + "/configure", {
            operation_key: createOperationKey("laya-hub-reply-role"),
            edit_token: snap.editToken,
            layer: "role",
            changes: fields,
          });
        } else if (bucketKey === "reply_window") {
          let snap = state.snapshots.replyWindow;
          if ((!snap?.route || !snap.editToken) && resolveEndpoints().replyWindowRoute) {
            const route = resolveEndpoints().replyWindowRoute;
            const refreshed = await apiRequest("GET", route, undefined, { layer: "window" });
            snap = {
              phase: "ready",
              settings: refreshed.settings || {},
              raw: refreshed,
              editToken: refreshed.edit_token || "",
              route,
              layer: "window",
            };
            if (currentGeneration === mountGeneration && root) state.snapshots.replyWindow = snap;
          }
          if (!snap?.route || !snap.editToken) throw new Error("本会话回复覆盖令牌未就绪");
          await apiRequest("POST", snap.route + "/configure", {
            operation_key: createOperationKey("laya-hub-reply-window"),
            edit_token: snap.editToken,
            layer: "window",
            changes: fields,
          });
        } else if (bucketKey === "harassment") {
          const snap = state.snapshots.harassment;
          if (!snap?.route || !snap.settings) throw new Error("防骚扰配置未就绪");
          const body = { changes: { ...snap.settings, ...fields } };
          if (snap.editToken) body.edit_token = snap.editToken;
          await apiRequest("POST", snap.route + "/settings", body);
        } else if (bucketKey === "qq_reaction") {
          const snap = state.snapshots.hostOptions;
          const token = snap?.editTokens?.qq_pre_reply_reaction;
          if (!token) throw new Error("QQ 预回应表情令牌未就绪");
          await apiRequest("POST", "host-options/qq_pre_reply_reaction", {
            edit_token: token,
            changes: fields,
          });
        } else if (bucketKey === "poke") {
          const snap = state.snapshots.hostOptions;
          const token = snap?.editTokens?.poke;
          if (!token) throw new Error("戳一戳配置令牌未就绪");
          await apiRequest("POST", "host-options/poke", {
            edit_token: token,
            changes: fields,
          });
        } else if (bucketKey === "laya_runtime") {
          const snap = state.snapshots.hostOptions;
          const token = snap?.editTokens?.laya_runtime;
          if (!token) throw new Error("Laya 扩展运行项令牌未就绪");
          await apiRequest("POST", "host-options/laya_runtime", {
            edit_token: token,
            changes: fields,
          });
        } else if (bucketKey === "group_banter_fast_path") {
          const snap = state.snapshots.hostOptions;
          const token = snap?.editTokens?.group_banter_fast_path;
          if (!token) throw new Error("群聊轻快纯聊通道令牌未就绪");
          await apiRequest("POST", "host-options/group_banter_fast_path", {
            edit_token: token,
            changes: fields,
          });
        } else if (bucketKey === "group_participation") {
          const snap = state.snapshots.groupParticipation;
          if (!snap?.route || !snap.editToken) throw new Error("群聊参与配置令牌未就绪");
          const savedResp = await apiRequest("POST", snap.route + "/configure", {
            section: "group_participation",
            operation_key: createOperationKey("laya-hub-group-part"),
            edit_token: snap.editToken,
            changes: fields,
          });
          if (typeof window.CompanionProduct?.emitConfigChanged === "function") {
            window.CompanionProduct.emitConfigChanged({
              source: "laya-control-center",
              domain: "group_participation",
              group: "group_participation",
              section: "group_participation",
              fields: Object.keys(fields),
              settings: fields,
              editToken: savedResp?.status?.sections?.group_participation?.edit_token || "",
            });
          }
        } else if (bucketKey === "proactive") {
          const snap = state.snapshots.proactive;
          if (!snap?.route || !snap.editToken) throw new Error("主动联系令牌未就绪");
          await apiRequest("POST", snap.route + "/configure", {
            section: "proactive.contact",
            operation_key: createOperationKey("laya-hub-proactive"),
            edit_token: snap.editToken,
            changes: fields,
          });
        } else if (bucketKey === "qzone") {
          const snap = state.snapshots.qzone;
          if (!snap?.route || !snap.editToken) throw new Error("QQ 空间令牌未就绪");
          await apiRequest("POST", snap.route + "/configure", {
            section: "qzone",
            operation_key: createOperationKey("laya-hub-qzone"),
            edit_token: snap.editToken,
            changes: fields,
          });
        } else if (bucketKey === "image_review") {
          const snap = state.snapshots.imageReview;
          if (!snap?.route || !snap.editToken) throw new Error("敏感图审核令牌未就绪");
          await apiRequest("POST", snap.route + "/configure", {
            section: "image_review",
            operation_key: createOperationKey("laya-hub-image-review"),
            edit_token: snap.editToken,
            changes: fields,
          });
        } else if (bucketKey === "busy_gate") {
          const snap = state.snapshots.busyGate;
          if (!snap?.route || !snap.editToken) throw new Error("忙碌拦截令牌未就绪");
          await apiRequest("POST", snap.route + "/configure", {
            section: "busy_gate",
            operation_key: createOperationKey("laya-hub-busy-gate"),
            edit_token: snap.editToken,
            changes: fields,
          });
        } else if (bucketKey === "state") {
          const snap = state.snapshots.state;
          if (!snap?.route || !snap.roleEditToken) throw new Error("状态维护令牌未就绪");
          await apiRequest("POST", snap.route + "/command", {
            action: "configure_role",
            operation_key: createOperationKey("laya-hub-state"),
            role_edit_token: snap.roleEditToken,
            changes: fields,
          });
        }
        updatedCount += count;
        for (const [id] of items) succeededIds.push(id);
      } catch (error) {
        failures.push({ source: bucketKey, message: translateReason(error?.message, "保存失败") });
        for (const [id, val] of items) failedChanges[id] = val;
      }
    };

    const hostKeys = ["qq_reaction", "poke", "laya_runtime", "group_banter_fast_path"].filter(key => grouped.has(key));
    const replyKeys = ["reply_role", "reply_window"].filter(key => grouped.has(key));
    const roleConfigKeys = ["qzone", "group_participation", "image_review", "busy_gate"].filter(key => grouped.has(key));
    const parallelKeys = [...grouped.keys()].filter(
      key => !hostKeys.includes(key) && !replyKeys.includes(key) && !roleConfigKeys.includes(key)
    );

    await Promise.all([
      ...parallelKeys.map(key => runBucket(key, grouped.get(key))),
      (async () => {
        for (const key of roleConfigKeys) {
          await runBucket(key, grouped.get(key));
        }
      })(),
      (async () => {
        for (const key of replyKeys) {
          await runBucket(key, grouped.get(key));
          if (replyKeys.length > 1 && key === "reply_role" && state.snapshots.replyWindow?.route) {
            try {
              const refreshed = await apiRequest("GET", state.snapshots.replyWindow.route, undefined, { layer: "window" });
              if (currentGeneration === mountGeneration && root) {
                state.snapshots.replyWindow = {
                  phase: "ready",
                  settings: refreshed.settings || {},
                  raw: refreshed,
                  editToken: refreshed.edit_token || "",
                  route: state.snapshots.replyWindow.route,
                  layer: "window",
                };
              }
            } catch {}
          }
        }
      })(),
      (async () => {
        for (let idx = 0; idx < hostKeys.length; idx += 1) {
          const key = hostKeys[idx];
          await runBucket(key, grouped.get(key));
          if (idx + 1 < hostKeys.length) {
            try {
              const refreshed = await apiRequest("GET", "host-options");
              if (currentGeneration === mountGeneration && root) {
                state.snapshots.hostOptions = {
                  phase: "ready",
                  poke: refreshed.poke || null,
                  qq_pre_reply_reaction: refreshed.qq_pre_reply_reaction || null,
                  laya_runtime: refreshed.laya_runtime && typeof refreshed.laya_runtime === "object" ? refreshed.laya_runtime : null,
                  group_banter_fast_path: refreshed.group_banter_fast_path && typeof refreshed.group_banter_fast_path === "object" ? refreshed.group_banter_fast_path : null,
                  dsh_tasks: refreshed.dsh_tasks && typeof refreshed.dsh_tasks === "object" ? refreshed.dsh_tasks : null,
                  editTokens: refreshed.edit_tokens || {},
                };
              }
            } catch {}
          }
        }
      })(),
    ]);

    if (currentGeneration !== mountGeneration || !root) return false;
    state.busy = false;
    state.busyLabel = "";

    for (const id of succeededIds) {
      delete state.draft[id];
    }
    if (failures.length > 0) {
      for (const [id, val] of Object.entries(failedChanges)) {
        state.draft[id] = val;
      }
      state.failedChanges = failedChanges;
      state.failedSummary = summaryLabel || "";
    } else {
      state.failedChanges = null;
      state.failedSummary = "";
    }

    await loadAll({ preserveDraft: failures.length > 0 });
    if (currentGeneration !== mountGeneration || !root) return false;

    if (!failures.length) {
      state.draft = {};
      state.bad = false;
      const doneText = summaryLabel
        ? `${summaryLabel}（已同步更新 ${updatedCount} 项）`
        : `已保存 ${updatedCount} 项决策开关。`;
      state.notice = doneText;
      notifyToast(doneText);
      state.onSaved?.();
      paint();
      return true;
    }

    state.bad = true;
    state.notice = updatedCount > 0
      ? `已同步 ${updatedCount} 项，但 ${Object.keys(failedChanges).length} 项保存失败：${failures.map(item => item.message).join("；")}`
      : `保存失败：${failures.map(item => item.message).join("；")}`;
    notifyToast(state.notice);
    if (updatedCount > 0) state.onSaved?.();
    paint();
    return false;
  }

  function layaFieldSpecs() {
    const specs = {};
    for (const spec of ALL_SWITCHES) {
      const choices = {};
      const opts = spec.id === "qq_pre_reply_reaction.picker_mode"
        ? [...PICKER_OPTIONS_HYBRID, ...PICKER_OPTIONS_LEGACY]
        : (spec.options || []);
      for (const opt of opts) {
        choices[String(opt.value)] = opt.label;
      }
      specs[spec.id] = { label: spec.title, choices };
    }
    return specs;
  }

  async function resetWindowOverrideFields(fields) {
    const fieldList = Array.isArray(fields) ? fields.filter(f => typeof f === "string" && f) : [];
    if (!fieldList.length || state.busy) return false;
    const currentGeneration = mountGeneration;
    let snap = state.snapshots.replyWindow;
    const route = snap?.route || resolveEndpoints().replyWindowRoute;
    if (!route) return false;
    state.busy = true;
    state.busyLabel = "正在清除本会话专属覆盖…";
    state.notice = "";
    state.bad = false;
    paint();
    try {
      if (!snap?.editToken) {
        const refreshed = await apiRequest("GET", route, undefined, { layer: "window" });
        if (currentGeneration !== mountGeneration || !root) return false;
        snap = {
          phase: "ready",
          settings: refreshed.settings || {},
          raw: refreshed,
          editToken: refreshed.edit_token || "",
          route,
          layer: "window",
        };
      }
      const body = {
        operation_key: createOperationKey("laya-hub-reset-window"),
        fields: fieldList,
      };
      if (snap?.editToken) body.edit_token = snap.editToken;
      await apiRequest("POST", route + "/reset-window", body);
      if (currentGeneration !== mountGeneration || !root) return false;
      state.busy = false;
      state.busyLabel = "";
      await loadAll({ preserveDraft: false });
      if (currentGeneration !== mountGeneration || !root) return false;
      state.bad = false;
      state.notice = `已清除 ${fieldList.length} 项本会话覆盖，当前会话现已自动继承「角色默认」。`;
      notifyToast(state.notice);
      state.onSaved?.();
      paint();
      return true;
    } catch (error) {
      if (currentGeneration !== mountGeneration || !root) return false;
      state.busy = false;
      state.busyLabel = "";
      state.bad = true;
      state.notice = `清除本会话覆盖失败：${translateReason(error?.message, "请稍后重试")}`;
      notifyToast(state.notice);
      paint();
      return false;
    }
  }

  async function requestPresetApply(presetId) {
    if (state.busy || state.loading) return;
    const preset = PRESETS.find(item => item.id === presetId);
    if (!preset) return;
    const capturedContext = currentContext();
    const resolved = resolveSwitchStates(state.snapshots, {}, capturedContext);
    const availableCount = Object.values(resolved).filter(item => item.status === "available").length;
    if (!availableCount) {
      state.bad = true;
      state.notice = "当前会话暂无可写入的模块配置，请先确认已选择角色或刷新状态。";
      patchNoticeSlotInPlace();
      return;
    }
    const diff = computePresetDiff(presetId, resolved);
    if (!diff.length) {
      state.draft = {};
      state.pendingPreset = null;
      state.bad = false;
      state.notice = `全部可用模块已处于「${preset.label}」状态。`;
      notifyToast(state.notice);
      patchDiscardInPlace();
      return;
    }
    /* 始终走本页 renderPresetModal()：完整保留全局/角色/本会话分层汇总徽章、受遮蔽提醒与无障碍焦点回归 */
    modalReturnSelector = `[data-laya-hub-preset="${preset.id}"]`;
    const shadowedInDiff = diff.filter(item => resolved[item.id]?.shadowedByWindow).map(item => item.spec.title);
    state.pendingPreset = {
      preset,
      diff,
      summary: summarizeLayerChanges(diff),
      capturedContext,
      shadowedInDiff,
    };
    state.notice = "";
    state.bad = false;
    patchModalSlotInPlace();
    patchNoticeSlotInPlace();
    const primary = root?.querySelector?.("[data-laya-hub-preset-confirm]")
      || root?.querySelector?.("[data-laya-hub-preset-cancel]");
    primary?.focus?.({ preventScroll: true });
  }

  function closePresetModal({ restoreFocus = true } = {}) {
    if (!state.pendingPreset) return;
    const selector = modalReturnSelector;
    modalReturnSelector = "";
    state.pendingPreset = null;
    patchModalSlotInPlace();
    if (restoreFocus && selector) {
      root?.querySelector?.(selector)?.focus?.({ preventScroll: true });
    }
  }

  async function confirmPendingPreset() {
    if (!state.pendingPreset || state.busy) return;
    const { preset, diff, capturedContext } = state.pendingPreset;
    const changeMap = Object.fromEntries(diff.map(item => [item.id, item.to]));
    const returnSelector = modalReturnSelector;
    modalReturnSelector = "";
    state.pendingPreset = null;
    const ok = await saveChangesMap(changeMap, `已应用「${preset.label}」`, { contextOverride: capturedContext });
    if (ok === true && window.CompanionPresetDiffUndo?.recordAppliedSnapshot) {
      const undoDiff = diff.map(item => ({
        field: item.id,
        label: item.spec.title,
        before: item.from,
        after: item.to,
        beforeText: formatSwitchValue(item.spec, item.from, item.options),
        afterText: formatSwitchValue(item.spec, item.to, item.options),
      }));
      const restoreContext = { ...capturedContext };
      window.CompanionPresetDiffUndo.recordAppliedSnapshot({
        scope: "laya",
        presetId: preset.id,
        presetLabel: preset.label,
        diff: undoDiff,
        meta: { capturedContext: restoreContext },
        onRestore: async restorePatch => saveChangesMap(
          restorePatch,
          `已撤销「${preset.label}」预设`,
          { contextOverride: restoreContext }
        ),
      });
    }
    if (returnSelector) {
      root?.querySelector?.(returnSelector)?.focus?.({ preventScroll: true });
    }
  }

  async function retryFailedChanges() {
    if (!state.failedChanges || !Object.keys(state.failedChanges).length || state.busy) return;
    const toRetry = { ...state.failedChanges };
    const label = state.failedSummary || "已重试失败项";
    await saveChangesMap(toRetry, label);
  }

  async function toggleMasterLaya(enabled) {
    const snap = state.snapshots.laya;
    if (state.busy || !snap || snap.phase !== "ready" || !snap.data || !snap.route) return;
    const currentGeneration = mountGeneration;
    state.busy = true;
    state.busyLabel = enabled ? "正在启用 Laya…" : "正在关闭 Laya…";
    state.notice = "";
    state.bad = false;
    paint();
    try {
      const updated = await apiRequest("POST", snap.route + "/laya/save", {
        revision: snap.data.revision,
        changes: { enabled: Boolean(enabled) },
      });
      if (currentGeneration !== mountGeneration || !root) return;
      state.snapshots.laya = { phase: "ready", data: updated, route: snap.route };
      if (typeof window !== "undefined") {
        if (typeof window.CompanionProduct?.emitConfigChanged === "function") {
          window.CompanionProduct.emitConfigChanged({ source: "laya-control-center", domain: "laya", group: "laya" });
        } else {
          window.CompanionProduct?.invalidateGetCache?.();
        }
      }
      state.bad = false;
      state.notice = enabled ? "全局 Laya 决策模型已开启。" : "全局 Laya 决策模型已关闭，各模块将自动回退本地规则。";
      notifyToast(state.notice);
    } catch (error) {
      if (currentGeneration !== mountGeneration || !root) return;
      state.bad = true;
      state.notice = `切换 Laya 总开关失败：${error?.message || "请前往「模型与连接 → Laya」核对配置"}`;
    } finally {
      if (currentGeneration === mountGeneration && root) {
        state.busy = false;
        state.busyLabel = "";
        paint();
      }
    }
  }

  async function saveDirtyDraft({ preservePendingNav = false } = {}) {
    if (!preservePendingNav) clearPendingDualZoneNav();
    const ctx = currentContext();
    const resolved = resolveSwitchStates(state.snapshots, state.draft, ctx);
    const resolvedAdv = resolveAdvancedStates(state.snapshots, state.draft, ctx);
    const changeMap = {};
    for (const spec of ALL_SWITCHES) {
      const entry = resolved[spec.id];
      if (entry && entry.status === "available" && entry.dirty) {
        changeMap[spec.id] = entry.value;
      }
    }
    for (const spec of ADVANCED_CONTROLS) {
      const entry = resolvedAdv[spec.id];
      if (entry && entry.status === "available" && entry.dirty) {
        changeMap[spec.id] = entry.value;
      }
    }
    for (const id of Object.keys(COMPANION_SUB_SPECS)) {
      const sub = resolveCompanionSubValue(id);
      if (sub.available && sub.dirty) {
        changeMap[id] = sub.value;
      }
    }
    return saveChangesMap(changeMap, "已保存自定义决策组合");
  }

  async function switchScopeWriteMode(nextMode) {
    const normalized = nextMode === "window" && state.concreteWindowSelected ? "window" : "role";
    if (normalized === state.scopeWriteMode || state.busy) return;
    if (isDirty()) {
      state.bad = true;
      state.notice = "请先保存或撤销当前未保存的改动，再切换写入作用域。";
      paint();
      return;
    }
    state.scopeWriteMode = normalized;
    state.pendingPreset = null;
    state.notice = "";
    state.bad = false;
    await loadAll({ preserveDraft: false });
  }

  function openSandbox() {
    sandboxReturnSelector = "[data-laya-hub-sandbox-open]";
    state.sandbox.open = true;
    state.sandbox.entering = true;
    if (!state.sandbox.scopeKind) {
      state.sandbox.scopeKind = state.scopeKind === "group" ? "group" : "private";
    }
    patchSandboxSlotInPlace();
    state.sandbox.entering = false;
    const backdrop = root?.querySelector?.("[data-laya-sandbox-backdrop]");
    const drawer = root?.querySelector?.("[data-laya-sandbox-drawer]");
    if (backdrop?.addEventListener) {
      backdrop.addEventListener("animationend", () => backdrop.classList?.remove?.("is-entering"), { once: true });
    }
    if (drawer?.addEventListener) {
      drawer.addEventListener("animationend", () => drawer.classList?.remove?.("is-entering"), { once: true });
    }
    const input = root?.querySelector?.("[data-laya-sandbox-input]");
    input?.focus?.({ preventScroll: true });
  }

  function closeSandbox({ restoreFocus = true } = {}) {
    if (!state.sandbox.open) return;
    const selector = sandboxReturnSelector || "[data-laya-hub-sandbox-open]";
    sandboxReturnSelector = "";
    state.sandbox.open = false;
    state.sandbox.entering = false;
    patchSandboxSlotInPlace();
    if (restoreFocus && selector) {
      root?.querySelector?.(selector)?.focus?.({ preventScroll: true });
    }
  }

  function patchSandboxInPlace() {
    const drawer = root?.querySelector?.("[data-laya-sandbox-drawer]");
    const outEl = root?.querySelector?.("[data-laya-sandbox-output]");
    if (!drawer || !outEl || drawer.nodeType !== 1 || outEl.nodeType !== 1) {
      paint();
      return;
    }
    const sb = state.sandbox;
    const inputEl = root.querySelector("[data-laya-sandbox-input]");
    if (inputEl && inputEl.value !== sb.text) inputEl.value = sb.text;
    root.querySelectorAll?.("[data-laya-sandbox-scope]")?.forEach?.(btn => {
      const active = (btn.dataset?.layaSandboxScope === "group") === (sb.scopeKind === "group");
      btn.classList?.toggle?.("is-active", active);
      btn.setAttribute?.("aria-checked", String(active));
    });
    const compareEl = root.querySelector("[data-laya-sandbox-compare]");
    if (compareEl) compareEl.checked = Boolean(sb.compareBundle);
    const canRun = Boolean(String(sb.text || "").trim()) && !sb.running;
    const runBtn = root.querySelector("[data-laya-sandbox-run]");
    if (runBtn) {
      runBtn.disabled = !canRun;
      runBtn.textContent = sb.running ? "正在试测…" : "立即试测";
    }
    const clearBtn = root.querySelector("[data-laya-sandbox-clear]");
    if (clearBtn) clearBtn.disabled = Boolean(sb.running);
    outEl.innerHTML = renderSandboxOutputMarkup(sb);
    hydrateLayaLucide(outEl);
  }

  async function runSandboxDryRun() {
    const text = String(state.sandbox.text || "").trim();
    if (!text || state.sandbox.running) return;
    const modelRoute = state.snapshots.laya?.route || resolveEndpoints().modelRoute;
    if (!modelRoute) {
      state.sandbox.error = "当前会话尚未绑定模型配置接口，无法发起试测。";
      state.sandbox.result = null;
      patchSandboxInPlace();
      return;
    }
    const currentGeneration = mountGeneration;
    state.sandbox.running = true;
    state.sandbox.error = "";
    state.sandbox.unsupported = false;
    patchSandboxInPlace();
    try {
      const data = await apiRequest("POST", modelRoute + "/laya/dry-run", {
        text,
        scope_kind: state.sandbox.scopeKind === "group" ? "group" : "private",
        compare_bundle: Boolean(state.sandbox.compareBundle),
      });
      if (currentGeneration !== mountGeneration || !root) return;
      state.sandbox.result = data;
      state.sandbox.error = "";
      state.sandbox.unsupported = false;
    } catch (error) {
      if (currentGeneration !== mountGeneration || !root) return;
      state.sandbox.result = null;
      if (routeMissing(error)) {
        state.sandbox.unsupported = true;
        state.sandbox.error = "当前后端版本暂未开启「试测一句话」无副作用沙盒接口；重启或更新后端后即可体验。";
      } else {
        state.sandbox.error = translateReason(error?.message, "试测请求失败，请稍后重试。");
      }
    } finally {
      if (currentGeneration === mountGeneration && root) {
        state.sandbox.running = false;
        patchSandboxInPlace();
      }
    }
  }

  function renderJumpButton(jump, overrideLabel = "", extraClass = "") {
    if (!jump) return "";
    const label = overrideLabel || jump.label;
    const isLayaEngineJump = jump.next === "manage" && jump.tab === "models" && jump.subtab === "laya";
    const attrs = [
      `data-go="${esc(jump.next)}"`,
      jump.next === "life" ? `data-life-target="${esc(jump.tab)}"` : `data-manage="${esc(jump.tab)}"`,
      jump.subtab ? `data-manage-subtab="${esc(jump.subtab)}"` : "",
      isLayaEngineJump ? 'data-laya-dual-jump="models"' : "",
      isLayaEngineJump ? `data-laya-dual-reason="${esc(jump.dualReason || label)}"` : "",
      isLayaEngineJump && jump.dualFocus ? `data-laya-dual-focus="${esc(jump.dualFocus)}"` : "",
      isLayaEngineJump && jump.dualCollapsible ? `data-laya-dual-collapsible="${esc(jump.dualCollapsible)}"` : "",
      jump.contactView ? `data-contact-view="${esc(jump.contactView)}"` : "",
      jump.outputTab ? `data-output-target="${esc(jump.outputTab)}"` : "",
      jump.stateView ? `data-state-view="${esc(jump.stateView)}"` : "",
      jump.stateField ? `data-state-field="${esc(jump.stateField)}"` : "",
      jump.pageAnchor ? `data-page-anchor="${esc(jump.pageAnchor)}"` : "",
      jump.fallbackAnchor ? `data-page-anchor-fallback="${esc(jump.fallbackAnchor)}"` : "",
    ].filter(Boolean).join(" ");
    return `<button type="button" class="${esc(extraClass || "laya-hub-origin-link")}" ${attrs} title="打开「${esc(jump.label)}」细调参数">${esc(label)} ${icon("arrow-up-right")}</button>`;
  }

  function renderSwitchControl(entry) {
    const { spec, status, value, reason, onnxUnavailable } = entry;
    const opts = Array.isArray(entry.options) && entry.options.length ? entry.options : spec.options;
    if (status === "loading") {
      return '<span class="laya-hub-pill is-neutral" aria-busy="true">读取中…</span>';
    }
    if (status !== "available") {
      const tone = status === "scope_private_only" ? "is-muted" : "is-neutral";
      return `<span class="laya-hub-pill ${tone}" title="${esc(reason)}">${esc(reason)}</span>`;
    }
    const disabled = state.busy ? "disabled" : "";
    if (spec.kind === "talk_value") {
      const numeric = Number.isFinite(Number(value)) ? Number(value) : 0;
      return `<div class="laya-hub-talk-wrap">
        <div class="laya-hub-seg" role="radiogroup" aria-label="${esc(spec.title)}">${opts.map(opt => {
          const active = Math.abs(numeric - Number(opt.value)) < 1e-6;
          return `<button type="button" role="radio" class="laya-hub-seg-btn${active ? " is-active" : ""}"
            aria-checked="${active}" data-laya-hub-switch="${esc(spec.id)}" data-laya-hub-value="${esc(opt.value)}"
            title="${esc(opt.title)}" ${disabled}>${esc(opt.label)}</button>`;
        }).join("")}</div>
        <label class="laya-hub-talk-num-box" title="自由微调活跃度（0.00–1.00）">
          <input type="number" class="laya-hub-talk-num" min="${esc(spec.min ?? 0)}" max="${esc(spec.max ?? 1)}" step="${esc(spec.step ?? 0.05)}"
            value="${esc(numeric.toFixed(2))}" data-laya-talk-number="${esc(spec.id)}" aria-label="${esc(spec.title)}数值" ${disabled}>
        </label>
      </div>`;
    }
    return `<div class="laya-hub-seg" role="radiogroup" aria-label="${esc(spec.title)}">${opts.map(opt => {
      const active = value === opt.value;
      const serialized = typeof opt.value === "boolean" ? String(opt.value) : opt.value;
      const optionUnready = spec.id === "private_debounce_semantic_mode" && opt.value === "onnx" && onnxUnavailable;
      const optTitle = optionUnready
        ? "本地 ONNX 模型未安装或未配置目录（需在插件配置 private_debounce_semantic.model_dir 中提供 model.onnx 与 tokenizer.json），点击查看原因"
        : opt.title;
      return `<button type="button" role="radio" class="laya-hub-seg-btn${active ? " is-active" : ""}${optionUnready ? " is-unready" : ""}"
        aria-checked="${active}" data-laya-hub-switch="${esc(spec.id)}" data-laya-hub-value="${esc(serialized)}"
        ${optionUnready ? 'data-laya-hub-unready="onnx"' : ""}
        title="${esc(optTitle)}" ${disabled}>${esc(opt.label)}${optionUnready ? ' <em class="laya-hub-unready-mark">未就绪</em>' : ""}</button>`;
    }).join("")}</div>`;
  }

  function renderRowCompanionStrip(entry) {
    const { spec } = entry;
    if (spec.id === "voice_gate_engine") {
      const replySettings = resolveReplySnapshotForLayer(state.snapshots, entry.layerInfo.replySlot)?.settings
        || state.snapshots.replyRole?.settings
        || null;
      if (!replySettings || (!Object.hasOwn(replySettings, "voice_asmr_enabled") && !Object.hasOwn(replySettings, "voice_asmr_mode"))) {
        return "";
      }
      const asmrOn = replySettings.voice_asmr_enabled === true;
      const rawMode = String(replySettings.voice_asmr_mode || "auto").trim().toLowerCase();
      const modeText = VOICE_ASMR_MODE_LABELS[rawMode] || rawMode;
      const badgeText = asmrOn ? `ASMR 贴耳轻语：已开启 · ${modeText}` : `ASMR 贴耳轻语：未开启（默认 ${modeText}）`;
      return `<div class="laya-hub-substrip" data-laya-asmr-card="true">
        <span class="laya-hub-subchip${asmrOn ? " is-ok" : ""}" title="语音回复开启后，遇到深夜轻哄或对方想听耳语/ASMR 时，自动放轻语速、保留完整长语音并切换柔和贴耳听感"><b>${esc(badgeText)}</b></span>
        <span>${renderJumpButton({ next: "manage", tab: "expression", subtab: "voice", label: "前往语音页调整 ASMR" })}</span>
      </div>`;
    }
    if (spec.id === "runtime.post_reply_sticker_enabled") {
      const place = resolveCompanionSubValue("runtime.post_reply_sticker_placement_mode");
      const inlineAfter = resolveCompanionSubValue("runtime.post_reply_sticker_inline_after_text");
      const borrow = resolveCompanionSubValue("runtime.post_reply_sticker_context_borrow_enabled");
      const aesthetic = resolveCompanionSubValue("runtime.post_reply_sticker_aesthetic_gate_enabled");
      if (!place.available && !inlineAfter.available && !borrow.available && !aesthetic.available) return "";
      const disabled = state.busy ? "disabled" : "";
      const parts = [];
      if (place.available) {
        const nextMode = place.value === "natural_mixed" ? "after_text" : "natural_mixed";
        const modeLabel = place.value === "natural_mixed" ? "自然混排" : "文字后补发";
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="runtime.post_reply_sticker_placement_mode" data-laya-sub-next="${esc(nextMode)}" data-search-key="runtime.post_reply_sticker_placement_mode" title="切换回复后表情包插入位置：文字发完后补发或按语义自然混排" ${disabled}><span class="laya-hub-subtoggle-text">插入位置：<b>${esc(modeLabel)}</b>${place.dirty ? " *" : ""}</span></button>`);
      }
      if (inlineAfter.available) {
        const nextInline = !inlineAfter.value;
        const inlineLabel = inlineAfter.value ? "文字同气泡" : "独立延迟纯图";
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="runtime.post_reply_sticker_inline_after_text" data-laya-sub-next="${esc(String(nextInline))}" data-search-key="runtime.post_reply_sticker_inline_after_text" title="默认独立延迟 2.0–5.5 秒补发纯图气泡；点击可切回与文字同气泡发送" ${disabled}><span class="laya-hub-subtoggle-text">发送节奏：<b>${esc(inlineLabel)}</b>${inlineAfter.dirty ? " *" : ""}</span></button>`);
      }
      if (borrow.available) {
        const nextBorrow = !borrow.value;
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="runtime.post_reply_sticker_context_borrow_enabled" data-laya-sub-next="${esc(String(nextBorrow))}" data-search-key="runtime.post_reply_sticker_context_borrow_enabled" title="开启后可顺手借用近期群聊高相关表情包，贴合当下群梗" ${disabled}><span class="laya-hub-subtoggle-text">群聊顺手偷图：<b>${borrow.value ? "开启" : "关闭"}</b>${borrow.dirty ? " *" : ""}</span></button>`);
      }
      if (aesthetic.available) {
        const nextAesthetic = !aesthetic.value;
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="runtime.post_reply_sticker_aesthetic_gate_enabled" data-laya-sub-next="${esc(String(nextAesthetic))}" data-search-key="runtime.post_reply_sticker_aesthetic_gate_enabled" title="开启后按角色自有表情库向量质心自动过滤画风违和的借用梗图" ${disabled}><span class="laya-hub-subtoggle-text">借用画风把关：<b>${aesthetic.value ? "开启" : "关闭"}</b>${aesthetic.dirty ? " *" : ""}</span></button>`);
      }
      return `<div class="laya-hub-substrip" data-laya-sticker-substrip="true">${parts.join("")}</div>`;
    }
    if (spec.id === "qq_pre_reply_reaction.picker_mode") {
      const enabledSub = resolveCompanionSubValue("qq_pre_reply_reaction.enabled");
      const clearSub = resolveCompanionSubValue("qq_pre_reply_reaction.clear_after_reply");
      const ch = resolveCompanionSubValue("qq_pre_reply_reaction.channel_scope");
      const tn = resolveCompanionSubValue("qq_pre_reply_reaction.turn_note_enabled");
      if (!enabledSub.available && !clearSub.available && !ch.available && !tn.available) return "";
      const disabled = state.busy ? "disabled" : "";
      const parts = [];
      if (enabledSub.available) {
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="qq_pre_reply_reaction.enabled" data-laya-sub-next="${esc(String(!enabledSub.value))}" data-search-key="qq_pre_reply_reaction.enabled" title="开关回复前气泡贴表情总开关" ${disabled}><span class="laya-hub-subtoggle-text">回复前贴表情总开关：<b>${enabledSub.value ? "开启" : "关闭"}</b>${enabledSub.dirty ? " *" : ""}</span></button>`);
      }
      if (clearSub.available) {
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="qq_pre_reply_reaction.clear_after_reply" data-laya-sub-next="${esc(String(!clearSub.value))}" data-search-key="qq_pre_reply_reaction.clear_after_reply" title="发送回复后自动撤回临时处理中表情（保留情感表情）" ${disabled}><span class="laya-hub-subtoggle-text">回复后撤回处理中表情：<b>${clearSub.value ? "开启" : "关闭"}</b>${clearSub.dirty ? " *" : ""}</span></button>`);
      }
      if (ch.available) {
        const nextScope = ch.value === "all" ? "group_only" : "all";
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="qq_pre_reply_reaction.channel_scope" data-laya-sub-next="${esc(nextScope)}" data-search-key="qq_pre_reply_reaction.channel_scope" title="切换适用渠道：仅群聊或群聊与私聊通用" ${disabled}><span class="laya-hub-subtoggle-text">适用渠道：<b>${esc(QQ_CHANNEL_SCOPE_LABELS[ch.value] || ch.value)}</b>${ch.dirty ? " *" : ""}</span></button>`);
      }
      if (tn.available) {
        const nextNote = !tn.value;
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="qq_pre_reply_reaction.turn_note_enabled" data-laya-sub-next="${esc(String(nextNote))}" data-search-key="qq_pre_reply_reaction.turn_note_enabled" title="贴上情感气泡表情后，在用户尾注里顺口告知主模型（不破坏缓存）" ${disabled}><span class="laya-hub-subtoggle-text">告知主模型已贴表情：<b>${tn.value ? "开启" : "关闭"}</b>${tn.dirty ? " *" : ""}</span></button>`);
      }
      return `<div class="laya-hub-substrip" data-laya-qq-substrip="true">${parts.join("")}</div>`;
    }
    if (spec.id === "group_wakeup_semantic_review_enabled") {
      const qSub = resolveCompanionSubValue("group_wakeup_question_enabled");
      const imgSub = resolveCompanionSubValue("group_wakeup_image_enabled");
      const coldSub = resolveCompanionSubValue("group_wakeup_cold_group_enabled");
      if (!qSub.available && !imgSub.available && !coldSub.available) return "";
      const disabled = state.busy ? "disabled" : "";
      const parts = [];
      if (qSub.available) {
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="group_wakeup_question_enabled" data-laya-sub-next="${esc(String(!qSub.value))}" data-search-key="group_wakeup_question_enabled" title="开启后非点名提问可进入群聊唤醒复核" ${disabled}><span class="laya-hub-subtoggle-text">提问唤醒：<b>${qSub.value ? "开启" : "关闭"}</b>${qSub.dirty ? " *" : ""}</span></button>`);
      }
      if (imgSub.available) {
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="group_wakeup_image_enabled" data-laya-sub-next="${esc(String(!imgSub.value))}" data-search-key="group_wakeup_image_enabled" title="开启后群内发图可结合语境进入唤醒复核" ${disabled}><span class="laya-hub-subtoggle-text">图片唤醒：<b>${imgSub.value ? "开启" : "关闭"}</b>${imgSub.dirty ? " *" : ""}</span></button>`);
      }
      if (coldSub.available) {
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="group_wakeup_cold_group_enabled" data-laya-sub-next="${esc(String(!coldSub.value))}" data-search-key="group_wakeup_cold_group_enabled" title="开启后冷清群聊更积极参与暖场复核" ${disabled}><span class="laya-hub-subtoggle-text">冷群暖场唤醒：<b>${coldSub.value ? "开启" : "关闭"}</b>${coldSub.dirty ? " *" : ""}</span></button>`);
      }
      return `<div class="laya-hub-substrip" data-laya-wakeup-substrip="true">${parts.join("")}</div>`;
    }
    if (spec.id === "runtime.group_banter_fast_path_enabled") {
      const thinkingSub = resolveCompanionSubValue("group_banter_fast_path.thinking_mode");
      const banterSnap = state.snapshots.hostOptions?.phase === "ready" ? state.snapshots.hostOptions.group_banter_fast_path : null;
      if (!thinkingSub.available && !banterSnap) return "";
      const disabled = state.busy ? "disabled" : "";
      const parts = [];
      if (thinkingSub.available) {
        const idx = BANTER_THINKING_ORDER.indexOf(thinkingSub.value);
        const nextThinking = BANTER_THINKING_ORDER[(idx + 1) % BANTER_THINKING_ORDER.length];
        parts.push(`<button type="button" class="laya-hub-subtoggle" data-laya-sub-toggle="group_banter_fast_path.thinking_mode" data-laya-sub-next="${esc(nextThinking)}" data-search-key="runtime.group_banter_fast_path_thinking_mode" title="点击切换纯聊通道思考强度档位" ${disabled}><span class="laya-hub-subtoggle-text">纯聊思考档位：<b>${esc(BANTER_THINKING_LABELS[thinkingSub.value] || thinkingSub.value)}</b>${thinkingSub.dirty ? " *" : ""}</span></button>`);
      }
      if (banterSnap && Number.isFinite(Number(banterSnap.group_banter_fast_path_max_turns))) {
        parts.push(`<span class="laya-hub-subchip"><span>保留轮数：<b>${esc(banterSnap.group_banter_fast_path_max_turns)} 轮</b></span></span>`);
      }
      return `<div class="laya-hub-substrip" data-laya-banter-substrip="true">${parts.join("")}</div>`;
    }
    if (spec.id === "poke.poke_decision_engine") {
      const poke = state.snapshots.hostOptions?.phase === "ready" ? state.snapshots.hostOptions.poke : null;
      if (!poke || !Object.hasOwn(poke, "poke_response_mode")) return "";
      const modeRaw = String(poke.poke_response_mode || "independent").trim().toLowerCase();
      const modeLabel = POKE_RESPONSE_MODE_LABELS[modeRaw] || modeRaw;
      return `<div class="laya-hub-substrip" data-laya-poke-substrip="true">
        <span class="laya-hub-subchip"><span>响应组合模式：<b>${esc(modeLabel)}</b></span></span>
        <span>${renderJumpButton(spec.jump, "调整响应模式")}</span>
      </div>`;
    }
    if (spec.id === "private_debounce_semantic_mode" && entry.onnxUnavailable && entry.value === "onnx") {
      return `<div class="laya-hub-substrip" data-laya-onnx-substrip="true">
        <p class="laya-hub-subnote" role="note" data-laya-onnx-note="true">本地 ONNX 目录未就绪：请在插件配置 <code>private_debounce_semantic.model_dir</code> 指定含 <code>model.onnx</code> 与 <code>tokenizer.json</code> 的目录，或直接选用「复用 Laya」。 <button type="button" class="laya-hub-origin-link" data-laya-dual-jump="models" data-laya-dual-collapsible="laya-local-onnx-models" data-laya-dual-focus="[data-laya-onnx-dir]" data-laya-dual-reason="配置本地 ONNX 语义防抖模型目录" data-go="manage" data-manage="models" data-manage-subtab="laya">前往引擎机房配置 ${icon("arrow-up-right")}</button></p>
      </div>`;
    }
    return "";
  }

  function renderHealthPulse(meta) {
    if (!meta.loaded) return "";
    const health = meta.health24h;
    const breaker = meta.breaker;
    const breakerState = String(breaker?.state || "closed");
    const cooldownSec = Number.isFinite(Number(breaker?.cooldown_remaining_seconds))
      ? Math.max(0, Math.ceil(Number(breaker.cooldown_remaining_seconds)))
      : 0;
    const breakerTone = breakerState === "open" ? "is-warn" : breakerState === "half_open" ? "is-accent" : "is-ok";
    const breakerText = breakerState === "open"
      ? (cooldownSec > 0 ? `熔断冷却（剩余 ${cooldownSec}s）` : "熔断冷却中")
      : breakerState === "half_open"
        ? "半开探测中"
        : "正常闭合";

    const breakerResetBtn = breakerState !== "closed"
      ? `<button type="button" class="laya-hub-breaker-reset-btn" data-laya-hub-breaker-reset ${state.busy ? "disabled" : ""}>重置熔断</button>`
      : "";
    const logsJumpBtn = `<button type="button" class="laya-hub-origin-link laya-hub-pulse-logs-link" data-laya-dual-jump="models" data-laya-dual-focus=".model-laya-logs-card" data-laya-dual-reason="查看 Laya 详细调用日志与诊断" data-go="manage" data-manage="models" data-manage-subtab="laya" title="前往 Laya 判断（引擎机房）查看详细调用日志与请求诊断">查看详细日志 ${icon("arrow-up-right")}</button>`;
    const mmBadge = meta.supportsMultimodal
      ? '<span class="laya-hub-pulse-stat is-ok">图文多模态 <b>已就绪</b></span>'
      : '<span class="laya-hub-pulse-stat">图文多模态 <b>仅文本</b></span>';

    const totalCalls = Number.isFinite(Number(health?.total_calls)) ? Number(health.total_calls) : 0;
    if (!health || totalCalls <= 0) {
      return `<div class="laya-hub-pulse is-empty" data-laya-hub-pulse aria-label="近 24h 健康脉搏">
        <div class="laya-hub-pulse-head">
          <span class="laya-hub-pulse-title">${icon("heart-pulse")}<strong>近 24h 健康脉搏</strong></span>
          ${mmBadge}
          <span class="laya-hub-pulse-breaker ${breakerTone}"><i></i>${esc(breakerText)}</span>
          ${breakerResetBtn}
          ${logsJumpBtn}
        </div>
        <p class="laya-hub-pulse-empty">近 24h 暂无 Laya 决策调用记录；可点击右上角「试测一句话」体验零副作用实时判定。</p>
      </div>`;
    }

    const okCalls = Number.isFinite(Number(health.ok_calls)) ? Number(health.ok_calls) : totalCalls;
    const errorRate = Number.isFinite(Number(health.error_rate))
      ? Math.min(1, Math.max(0, Number(health.error_rate)))
      : (totalCalls > 0 ? Math.max(0, 1 - okCalls / totalCalls) : 0);
    const successPct = Math.round((1 - errorRate) * 100);
    const rateTone = successPct >= 95 ? "is-ok" : successPct >= 80 ? "is-warn" : "is-risk";
    const p50 = Number.isFinite(Number(health.p50_ms)) ? Math.round(Number(health.p50_ms)) : 0;
    const p95 = Number.isFinite(Number(health.p95_ms)) ? Math.round(Number(health.p95_ms)) : 0;
    const topModules = Array.isArray(health.top_modules) ? health.top_modules.slice(0, 3) : [];
    const totalShownShare = topModules.reduce((acc, item) => acc + Math.max(0, Number(item?.share) || 0), 0);
    const otherShare = Math.max(0, 1 - totalShownShare);

    const barMarkup = topModules.length
      ? `<div class="laya-hub-pulse-modules">
          <div class="laya-hub-pulse-bar" role="img" aria-label="近 24h Top 3 活跃模块占比">
            ${topModules.map((mod, idx) => {
              const pct = Math.max(2, Math.round((Number(mod.share) || 0) * 100));
              return `<span class="laya-hub-pulse-seg is-rank-${idx + 1}" style="flex:${pct} 0 0%" title="${esc(sourceLabel(mod.source))} · ${pct}%（${esc(mod.count)} 次）"></span>`;
            }).join("")}
            ${otherShare > 0.01 ? `<span class="laya-hub-pulse-seg is-other" style="flex:${Math.round(otherShare * 100)} 0 0%" title="其他模块 · ${Math.round(otherShare * 100)}%"></span>` : ""}
          </div>
          <div class="laya-hub-pulse-legend">
            ${topModules.map((mod, idx) => {
              const pct = Math.round((Number(mod.share) || 0) * 100);
              return `<span class="laya-hub-pulse-mod"><i class="is-rank-${idx + 1}"></i><span>${esc(sourceLabel(mod.source))}</span><b>${pct}%</b></span>`;
            }).join("")}
          </div>
        </div>`
      : "";

    return `<div class="laya-hub-pulse" data-laya-hub-pulse aria-label="近 24h 健康脉搏">
      <div class="laya-hub-pulse-metrics">
        <span class="laya-hub-pulse-title">${icon("heart-pulse")}<strong>近 24h 健康脉搏</strong></span>
        <span class="laya-hub-pulse-stat">P50 / P95 耗时 <b>${p50} / ${p95} ms</b></span>
        <span class="laya-hub-pulse-stat ${rateTone}">成功率 <b>${successPct}%</b> <small>(${okCalls}/${totalCalls})</small></span>
        ${mmBadge}
        <span class="laya-hub-pulse-breaker ${breakerTone}"><i></i>熔断：${esc(breakerText)}</span>
        ${breakerResetBtn}
        ${logsJumpBtn}
      </div>
      ${barMarkup}
    </div>`;
  }

  function renderScopeBar(resolvedSwitches, resolvedAdv) {
    const isWindowMode = state.scopeWriteMode === "window" && state.concreteWindowSelected;
    const scopeHint = isWindowMode
      ? `当前处于「仅当前会话覆盖」：仅适用于${state.scopeKind === "group" ? "本群" : "本私聊"}的回复策略写入本会话覆盖，跨作用域与全局模块仍自动写回对应层，绝不产生无效覆盖。`
      : "当前处于「全局与角色默认（推荐）」：所有调整统一写入全局或角色默认层，对当前角色的适用会话即时继承。";
    const toggleMarkup = state.concreteWindowSelected
      ? `<div class="laya-hub-seg laya-hub-scope-seg" role="radiogroup" aria-label="配置写入作用域">
          <button type="button" role="radio" class="laya-hub-seg-btn${!isWindowMode ? " is-active" : ""}" aria-checked="${!isWindowMode}" data-laya-hub-scope-mode="role" ${state.busy ? "disabled" : ""}>全局与角色默认（推荐）</button>
          <button type="button" role="radio" class="laya-hub-seg-btn${isWindowMode ? " is-active" : ""}" aria-checked="${isWindowMode}" data-laya-hub-scope-mode="window" ${state.busy ? "disabled" : ""}>仅当前会话覆盖</button>
        </div>`
      : `<span class="laya-hub-layer-badge is-role">全局与角色默认（推荐）</span>`;

    const shadowedSwitchFields = !isWindowMode && state.concreteWindowSelected
      ? [
          ...ALL_SWITCHES.filter(spec => resolvedSwitches?.[spec.id]?.shadowedByWindow).map(spec => spec.field),
          ...ADVANCED_CONTROLS.filter(spec => resolvedAdv?.[spec.id]?.shadowedByWindow).map(spec => spec.field),
        ]
      : [];
    const uniqueShadowed = [...new Set(shadowedSwitchFields)];
    const shadowBanner = uniqueShadowed.length
      ? `<div class="laya-hub-shadow-banner" role="note" data-laya-hub-shadow-banner data-shadow-count="${uniqueShadowed.length}">
          <span class="laya-hub-shadow-copy">${icon("alert-triangle")}<span>当前会话对 <strong>${uniqueShadowed.length}</strong> 项决策设置留有专属窗口覆盖，会优先盖住「角色默认」的修改。</span></span>
          <span class="laya-hub-shadow-actions">
            <button type="button" class="button small" data-laya-hub-scope-mode="window" ${state.busy ? "disabled" : ""}>切到本会话编辑</button>
            <button type="button" class="laya-hub-shadow-reset" data-laya-hub-reset-all-window="${esc(uniqueShadowed.join(","))}" ${state.busy ? "disabled" : ""}>一键清除本会话覆盖</button>
          </span>
        </div>`
      : "";

    return `<div class="laya-hub-scope-bar" data-laya-hub-scope-bar data-scope-write-mode="${isWindowMode ? "window" : "role"}">
      <div class="laya-hub-scope-copy">
        <span class="laya-hub-scope-label">${icon("layers")}<strong>写入范围</strong>${state.scopeTargetLabel ? `<em>${esc(state.scopeTargetLabel)}</em>` : ""}</span>
        <small>${esc(scopeHint)}</small>
      </div>
      ${toggleMarkup}
    </div>${shadowBanner}`;
  }

  function renderPresetModal() {
    if (!state.pendingPreset) return "";
    const { preset, diff, summary, shadowedInDiff } = state.pendingPreset;
    const shadowNote = Array.isArray(shadowedInDiff) && shadowedInDiff.length
      ? `<p class="laya-hub-shadow-banner" role="note">${icon("alert-triangle")}<span>提醒：其中「${esc(shadowedInDiff.slice(0, 3).join("、"))}${shadowedInDiff.length > 3 ? ` 等 ${shadowedInDiff.length} 项` : ""}」当前存在本会话专属覆盖，写入「角色默认」后需清除窗口覆盖或切到「仅当前会话覆盖」才会对当前窗口生效。</span></p>`
      : "";
    return `<div class="laya-hub-modal-backdrop" data-laya-hub-preset-modal role="dialog" aria-modal="true" aria-labelledby="layaPresetModalTitle">
      <div class="laya-hub-modal-card">
        <header class="laya-hub-modal-head">
          <div>
            <span class="laya-hub-eyebrow">确认一键预设</span>
            <h3 id="layaPresetModalTitle">应用「${esc(preset.label)}」？</h3>
          </div>
          <button type="button" class="laya-hub-icon-close" data-laya-hub-preset-cancel aria-label="关闭确认弹窗">${icon("x")}</button>
        </header>
        <p class="laya-hub-modal-summary" data-laya-hub-preset-summary>${esc(summary.text)}</p>
        ${shadowNote}
        <ul class="laya-hub-modal-diff">
          ${diff.map(item => `<li>
            <span class="laya-hub-modal-diff-name">
              <strong>${esc(item.spec.title)}</strong>
              <span class="laya-hub-layer-badge is-${esc(item.layerInfo.tone)}">${esc(item.layerInfo.label)}</span>
            </span>
            <span class="laya-hub-modal-diff-val"><s>${esc(formatSwitchValue(item.spec, item.from, item.options))}</s> → <b>${esc(formatSwitchValue(item.spec, item.to, item.options))}</b></span>
          </li>`).join("")}
        </ul>
        <footer class="laya-hub-modal-actions">
          <button type="button" class="button small" data-laya-hub-preset-cancel ${state.busy ? "disabled" : ""}>取消</button>
          <button type="button" class="button small primary" data-laya-hub-preset-confirm ${state.busy ? "disabled" : ""}>确认应用（${diff.length} 项）</button>
        </footer>
      </div>
    </div>`;
  }

  function renderSandboxOutputMarkup(sb) {
    const result = sb.result;

    let bodyResult = `<div class="laya-sandbox-empty">
      ${icon("flask-conical")}
      <p>点选上方示例短语或输入一句话，点击「立即试测」即可查看各启用模块的并行判定与耗时。</p>
      <small>全程零副作用：不写入数据库、不修改冷却计时、不触发真实回复。</small>
    </div>`;

    if (sb.running) {
      bodyResult = `<div class="laya-sandbox-empty" role="status" aria-busy="true">
        <p>正在并行模拟各决策模块判定…</p>
      </div>`;
    } else if (sb.error) {
      bodyResult = `<div class="laya-sandbox-alert${sb.unsupported ? " is-warn" : " is-error"}" role="status">
        <strong>${sb.unsupported ? "试测接口暂未就绪" : "试测未能完成"}</strong>
        <p>${esc(sb.error)}</p>
      </div>`;
    } else if (result && typeof result === "object") {
      const modules = Array.isArray(result.modules) ? result.modules : [];
      const modeName = MODE_LABELS[result.mode] || result.mode || "默认";
      const scopeName = result.scope_kind === "group" ? "群聊场景" : "私聊场景";
      const totalMs = Number.isFinite(Number(result.total_latency_ms)) ? Math.round(Number(result.total_latency_ms)) : 0;

      const cardsMarkup = modules.length
        ? `<div class="laya-sandbox-cards">${modules.map(item => {
            const tone = ["allow", "wait", "silence", "warn", "neutral"].includes(item.tone) ? item.tone : "neutral";
            const title = item.label || sourceLabel(item.module);
            const conf = typeof item.confidence === "number" && Number.isFinite(item.confidence)
              ? `${Math.round(item.confidence * 100)}%`
              : "";
            const latency = Number.isFinite(Number(item.latency_ms)) ? `${Math.round(Number(item.latency_ms))} ms` : "";
            const engineLabel = ENGINE_LABELS[item.engine] || item.engine || "—";
            const reason = item.fallback_reason
              ? `回退：${translateReason(item.fallback_reason)}`
              : item.skipped_reason
                ? `跳过：${translateReason(item.skipped_reason)}`
                : "";
            const verdictLabel = translateVerdict(item.verdict);
            const summaryLabel = translateSandboxSummary(item.summary);
            return `<article class="laya-sandbox-card is-${esc(tone)}" data-sandbox-module="${esc(item.module || "")}">
              <div class="laya-sandbox-card-head">
                <strong>${esc(title)}</strong>
                <span class="laya-sandbox-verdict is-${esc(tone)}">${esc(verdictLabel)}</span>
              </div>
              ${summaryLabel ? `<p class="laya-sandbox-summary">${esc(summaryLabel)}</p>` : ""}
              <div class="laya-sandbox-meta">
                <span class="laya-sandbox-tag">引擎：${esc(engineLabel)}</span>
                ${conf ? `<span class="laya-sandbox-tag">置信度 ${esc(conf)}</span>` : ""}
                ${latency ? `<span class="laya-sandbox-tag">${esc(latency)}</span>` : ""}
              </div>
              ${reason ? `<small class="laya-sandbox-reason">${esc(reason)}</small>` : ""}
            </article>`;
          }).join("")}</div>`
        : '<p class="laya-sandbox-empty">当前场景下没有返回可展示的模块判定结果。</p>';

      let compareMarkup = "";
      const cmp = result.bundle_comparison;
      if (cmp && typeof cmp === "object") {
        const bundled = cmp.bundled || {};
        const split = cmp.split || {};
        const savedCalls = Number.isFinite(Number(cmp.saved_calls)) ? Number(cmp.saved_calls) : 0;
        const deltaMs = Number.isFinite(Number(cmp.latency_delta_ms)) ? Math.round(Number(cmp.latency_delta_ms)) : 0;
        const deltaText = deltaMs > 0 ? `减少耗时 ${deltaMs} ms` : deltaMs < 0 ? `耗时多 ${Math.abs(deltaMs)} ms` : "耗时持平";
        compareMarkup = `<section class="laya-sandbox-compare" data-sandbox-compare-result aria-label="合并汇总与逐项拆分对比">
          <div class="laya-sandbox-compare-head">
            <strong>合并汇总 vs 逐项拆分对比</strong>
            <span class="laya-sandbox-compare-badge">节省 ${savedCalls} 次调用 · ${esc(deltaText)}</span>
          </div>
          <div class="laya-sandbox-compare-grid">
            <div class="laya-sandbox-compare-col">
              <b>单次合并汇总</b>
              <small>${esc(bundled.calls ?? 1)} 次调用 · ${esc(bundled.latency_ms ?? 0)} ms · ${esc(translateStatus(bundled.status))}</small>
              ${bundled.fallback_reason ? `<em>${esc(translateReason(bundled.fallback_reason))}</em>` : ""}
            </div>
            <div class="laya-sandbox-compare-col">
              <b>逐项拆分调用</b>
              <small>${esc(split.calls ?? 0)} 次调用 · ${esc(split.latency_ms ?? 0)} ms · ${esc(translateStatus(split.status))}</small>
              ${split.fallback_reason ? `<em>${esc(translateReason(split.fallback_reason))}</em>` : ""}
            </div>
          </div>
        </section>`;
      }

      bodyResult = `<div class="laya-sandbox-result-head">
        <span>${esc(scopeName)} · ${esc(modeName)} · 总耗时 <b>${totalMs} ms</b></span>
        <span class="laya-sandbox-zero-pill">零副作用模拟</span>
      </div>
      ${compareMarkup}
      ${cardsMarkup}`;
    }

    return bodyResult;
  }

  function renderSandboxDrawer() {
    if (!state.sandbox.open) return "";
    const sb = state.sandbox;
    const canRun = Boolean(String(sb.text || "").trim()) && !sb.running;
    const enterCls = sb.entering ? " is-entering" : "";
    const bodyResult = renderSandboxOutputMarkup(sb);

    return `<div class="laya-hub-drawer-backdrop${enterCls}" data-laya-sandbox-backdrop>
      <aside class="laya-hub-drawer${enterCls}" role="dialog" aria-modal="true" aria-labelledby="layaSandboxTitle" data-laya-sandbox-drawer>
        <header class="laya-hub-drawer-head">
          <div>
            <span class="laya-hub-eyebrow">零副作用决策沙盒</span>
            <h3 id="layaSandboxTitle">试测一句话</h3>
          </div>
          <button type="button" class="laya-hub-icon-close" data-laya-sandbox-close aria-label="关闭试测抽屉">${icon("x")}</button>
        </header>
        <div class="laya-hub-drawer-body">
          <div class="laya-sandbox-chips" role="group" aria-label="快捷示例短语">
            ${SANDBOX_EXAMPLES.map(ex => `<button type="button" class="laya-sandbox-chip" data-laya-sandbox-chip="${esc(ex.text)}" data-laya-sandbox-chip-scope="${esc(ex.scope)}">
              <span>「${esc(ex.text)}」</span><em>${esc(ex.tag)}</em>
            </button>`).join("")}
          </div>
          <label class="laya-sandbox-field">
            <span>模拟入站消息</span>
            <textarea rows="3" data-laya-sandbox-input placeholder="输入任意一句消息，查看各决策模块的判定结果与延迟…">${esc(sb.text)}</textarea>
          </label>
          <div class="laya-sandbox-controls">
            <div class="laya-hub-seg" role="radiogroup" aria-label="试测场景">
              <button type="button" role="radio" class="laya-hub-seg-btn${sb.scopeKind !== "group" ? " is-active" : ""}" aria-checked="${sb.scopeKind !== "group"}" data-laya-sandbox-scope="private">私聊</button>
              <button type="button" role="radio" class="laya-hub-seg-btn${sb.scopeKind === "group" ? " is-active" : ""}" aria-checked="${sb.scopeKind === "group"}" data-laya-sandbox-scope="group">群聊</button>
            </div>
            <label class="laya-sandbox-compare-check">
              <input type="checkbox" data-laya-sandbox-compare ${sb.compareBundle ? "checked" : ""}>
              <span>对比合并汇总 vs 逐项拆分</span>
            </label>
          </div>
          <div class="laya-sandbox-actions">
            <button type="button" class="button small primary" data-laya-sandbox-run ${canRun ? "" : "disabled"}>${sb.running ? "正在试测…" : "立即试测"}</button>
            <button type="button" class="button small" data-laya-sandbox-clear ${sb.running ? "disabled" : ""}>清空</button>
          </div>
          <div class="laya-sandbox-output" data-laya-sandbox-output>${bodyResult}</div>
        </div>
      </aside>
    </div>`;
  }

  function renderAdvancedNumericRow(entry) {
    const { spec, layerInfo, status, value, reason, dirty } = entry;
    const layerBadge = `<span class="laya-hub-layer-badge is-${esc(layerInfo.tone)}" title="${esc(layerInfo.hint)}">${esc(layerInfo.label)}</span>`;
    const readoutText = advancedReadoutText(spec, value);
    const controlMarkup = status === "loading"
      ? '<span class="laya-hub-pill is-neutral" aria-busy="true">读取中…</span>'
      : status !== "available"
        ? `<span class="laya-hub-pill ${status === "scope_private_only" ? "is-muted" : "is-neutral"}" title="${esc(reason)}">${esc(reason)}</span>`
        : spec.kind === "bool"
          ? `<label class="laya-hub-adv-switch"><span class="laya-hub-switch"><input type="checkbox" role="switch" class="laya-hub-dim-check" data-laya-adv-bool="${esc(spec.id)}" aria-label="${esc(spec.title)}" ${value === true ? "checked" : ""} ${state.busy ? "disabled" : ""}><i class="laya-hub-switch-track" aria-hidden="true"></i></span><span data-laya-adv-bool-label="${esc(spec.id)}">${value === true ? "已开启" : "已关闭"}</span></label>`
          : spec.kind === "str"
            ? `<input type="text" class="laya-hub-adv-text" maxlength="${esc(spec.maxLen || 512)}" placeholder="${esc(spec.placeholder || "")}" value="${esc(value || "")}" data-laya-adv-text="${esc(spec.id)}" aria-label="${esc(spec.title)}" ${state.busy ? "disabled" : ""}>`
            : `<div class="laya-hub-adv-slider-wrap">
            <input type="range" class="laya-hub-adv-range"
              min="${esc(spec.min)}" max="${esc(spec.max)}" step="${esc(spec.step)}" value="${esc(value)}"
              data-laya-adv-range="${esc(spec.id)}" aria-label="${esc(spec.title)}" ${state.busy ? "disabled" : ""}>
            <label class="laya-hub-adv-num-box">
              <input type="number" class="laya-hub-adv-num"
                min="${esc(spec.min)}" max="${esc(spec.max)}" step="${esc(spec.step)}" value="${esc(value)}"
                data-laya-adv-number="${esc(spec.id)}" aria-label="${esc(spec.title)}数值" ${state.busy ? "disabled" : ""}>
              ${spec.unit ? `<span class="laya-hub-adv-unit">${esc(spec.unit)}</span>` : ""}
            </label>
            <span class="laya-hub-adv-readout" data-laya-adv-display="${esc(spec.id)}"${readoutText ? "" : " hidden"}>${esc(readoutText)}</span>
          </div>`;

    const aliasFieldAttr = spec.field && spec.field !== spec.id ? ` data-laya-adv-field="${esc(spec.field)}"` : "";
    return `<div class="laya-hub-adv-item${dirty ? " is-dirty" : ""}${status !== "available" ? " is-passive" : ""}" data-laya-adv-field="${esc(spec.id)}" data-search-key="${esc(spec.id)}">
      <div class="laya-hub-adv-copy"${aliasFieldAttr}>
        <div class="laya-hub-row-title">
          <strong>${esc(spec.title)}</strong>
          ${layerBadge}
          ${dirty ? '<span class="laya-hub-dirty-dot">待保存</span>' : ""}
          ${entry.shadowedByWindow ? `<span class="laya-hub-shadow-badge" data-laya-hub-shadowed="${esc(spec.field)}">${icon("alert-triangle")}已被本会话覆盖</span><button type="button" class="laya-hub-shadow-reset" data-laya-hub-reset-field="${esc(spec.field)}" ${state.busy ? "disabled" : ""}>清除覆盖</button>` : ""}
          ${renderJumpButton(spec.jump)}
        </div>
        <p>${esc(spec.description)}</p>
      </div>
      <div class="laya-hub-adv-control">${controlMarkup}</div>
    </div>`;
  }

  function renderMemoryCompanionCard(snapshots) {
    const layaData = snapshots.laya?.phase === "ready" ? snapshots.laya.data : null;
    const mc = layaData?.memory_companion_laya;
    const detected = mc?.detected === true;

    const eco = layaData?.ecosystem_laya && typeof layaData.ecosystem_laya === "object" ? layaData.ecosystem_laya : {};
    const mapEco = eco.map_companion || null;
    const vwEco = eco.video_watch || null;
    const gameEco = eco.game_companion || null;
    const liveEco = eco.live_companion || eco.live || null;
    const siblingCards = [
      {
        id: "map_companion",
        plugin: "astrbot_plugin_map_companion",
        title: "陪伴地图 · 场景画图门控",
        detected: mapEco?.detected === true,
        items: mapEco?.detected ? [
          ["autonomy.scene_auto_decision_gate", "场景自动出图去重门控", localizeEcoGate(mapEco.scene_auto_decision_gate || "auto_jev")],
        ] : [],
      },
      {
        id: "video_watch",
        plugin: "astrbot_plugin_video_watch",
        title: "我会陪你刷视频 · 决策场景",
        detected: vwEco?.detected === true,
        items: vwEco?.detected ? [
          ["decision.provider_id", "判断模型提供商", vwEco.provider_id || "未指定（规则/主模型）"],
          ["decision.enabled_scenes", "已启用决策场景", Array.isArray(vwEco.enabled_scenes) && vwEco.enabled_scenes.length ? `${vwEco.enabled_scenes.length} 项（${vwEco.enabled_scenes.map(localizeVideoWatchScene).join("、")}）` : "默认全部场景"],
        ] : [],
      },
      {
        id: "game_companion",
        plugin: "astrbot_plugin_game_companion",
        title: "游戏伴侣 · 独立决策配置",
        detected: gameEco?.detected === true,
        items: gameEco?.detected ? [
          ["decision.enabled", "游戏决策开关", gameEco.enabled === true ? "已开启" : gameEco.enabled === false ? "已关闭" : "默认"],
          ["decision.adapter", "接入适配器与模型", [localizeEcoAdapter(gameEco.adapter), gameEco.provider_id || gameEco.model].filter(Boolean).join(" · ") || "默认配置"],
        ] : [],
      },
      {
        id: "live_companion",
        plugin: "astrbot_plugin_live_companion",
        title: "星光直播伴侣 · 弹幕决策门控",
        detected: liveEco?.detected === true,
        items: liveEco?.detected ? [
          ["decision.enabled", "弹幕决策开关", liveEco.enabled === true ? "已开启" : liveEco.enabled === false ? "已关闭" : "默认"],
          ["decision.provider_id", "判断模型提供商", liveEco.provider_id || liveEco.model || "默认配置"],
        ] : [],
      },
    ];

    const detectedSiblings = siblingCards.filter(card => card.detected);

    // Zero Ghost Settings: hide external extension controls completely when no extension is installed/detected.
    if (!detected && detectedSiblings.length === 0) {
      return "";
    }

    const statusPill = detected
      ? '<span class="laya-hub-auto-pill is-active">已联动 · 只读摘要</span>'
      : `<span class="laya-hub-auto-pill is-active">已检测到 ${detectedSiblings.length} 项扩展 · 只读</span>`;

    const recallModeText = mc?.recall_gate_mode
      ? (MC_RECALL_MODE_LABELS[String(mc.recall_gate_mode).toLowerCase()] || String(mc.recall_gate_mode))
      : "未配置 / 默认";
    const timeoutVal = Number(mc?.recall_gate_timeout_seconds);
    const timeoutText = Number.isFinite(timeoutVal) ? `${timeoutVal.toFixed(1)} 秒` : "默认 1.2 秒";
    const writeGateText = mc?.write_gate_engine
      ? (MC_WRITE_GATE_LABELS[String(mc.write_gate_engine).toLowerCase()] || String(mc.write_gate_engine))
      : "未配置 / 默认";
    const strictTokenText = mc?.enable_p5_b1_recall_gate === true
      ? "严格校验已开启"
      : mc?.enable_p5_b1_recall_gate === false
        ? "默认宽松模式（关闭）"
        : "未配置 / 默认";
    const bridgeGateText = mc?.enable_p5_b1_bridge_gate === true
      ? "严格校验已开启"
      : mc?.enable_p5_b1_bridge_gate === false
        ? "默认宽松模式（关闭）"
        : "未配置 / 默认";
    const summaryGateText = mc?.summary_worthiness_gate_enabled === true
      ? "已开启"
      : mc?.summary_worthiness_gate_enabled === false
        ? "已关闭"
        : "未配置 / 默认";
    const writeTimeoutVal = Number(mc?.write_gate_async_timeout_seconds);
    const writeTimeoutText = Number.isFinite(writeTimeoutVal) ? `${writeTimeoutVal.toFixed(1)} 秒` : "默认 4.5 秒";
    const temporalFallbackText = mc?.temporal_llm_fallback_enabled === true
      ? "已开启"
      : mc?.temporal_llm_fallback_enabled === false
        ? "已关闭"
        : "未配置 / 默认";
    const verifierTimeoutVal = Number(mc?.first_person_verifier_timeout_seconds);
    const verifierTimeoutText = Number.isFinite(verifierTimeoutVal) ? `${verifierTimeoutVal.toFixed(1)} 秒` : "默认 28.0 秒";
    const hasTemporalProvider = Boolean(mc && Object.hasOwn(mc, "temporal_llm_provider_id"));
    const temporalProviderText = hasTemporalProvider
      ? (String(mc.temporal_llm_provider_id || "").trim() || "跟随记忆插件默认模型")
      : "";
    const mcItemCount = 9 + (hasTemporalProvider ? 1 : 0);
    const bodyHtml = detected
      ? `<div class="laya-hub-mc-grid">
          <div class="laya-hub-mc-item" data-laya-mc-key="recall_gate.mode">
            <div class="laya-hub-mc-item-top">
              <strong>回忆检索与摘要筛选模式</strong>
              <span class="laya-hub-auto-pill ${mc.recall_gate_mode === "off" || mc.recall_gate_mode === "rules_only" ? "is-off" : "is-active"}">${esc(recallModeText)}</span>
            </div>
            <small>判断当前对话需不需要翻找过往记忆，并自动跳过纯表情、水群等无需总结的片段</small>
            <code>recall_gate.mode</code>
          </div>
          <div class="laya-hub-mc-item" data-laya-mc-key="recall_gate.timeout_seconds">
            <div class="laya-hub-mc-item-top">
              <strong>记忆判断等待上限</strong>
              <span class="laya-hub-adv-pill">${esc(timeoutText)}</span>
            </div>
            <small>超过该秒数未返回时立即切回本地规则，不拖慢聊天回复</small>
            <code>recall_gate.timeout_seconds</code>
          </div>
          <div class="laya-hub-mc-item" data-laya-mc-key="memory_capture.write_gate_engine">
            <div class="laya-hub-mc-item-top">
              <strong>新记忆入库把关方式</strong>
              <span class="laya-hub-auto-pill ${mc.write_gate_engine === "auto_jev" ? "is-active" : "is-off"}">${esc(writeGateText)}</span>
            </div>
            <small>决定记录新印象与敏感心事时，是否借 Laya 做一层轻量细腻筛选</small>
            <code>memory_capture.write_gate_engine</code>
          </div>
          <div class="laya-hub-mc-item" data-laya-mc-key="private_companion_bridge.enable_p5_b1_recall_gate">
            <div class="laya-hub-mc-item-top">
              <strong>跨插件单轮回忆凭证校验</strong>
              <span class="laya-hub-auto-pill ${mc.enable_p5_b1_recall_gate === true ? "is-active" : "is-unknown"}">${esc(strictTokenText)}</span>
            </div>
            <small>严格核对陪伴小屋每轮下发的回忆信号，避免跨轮误翻旧账</small>
            <code>private_companion_bridge.enable_p5_b1_recall_gate</code>
          </div>
          <div class="laya-hub-mc-item" data-laya-mc-key="private_companion_bridge.enable_p5_b1_bridge_gate">
            <div class="laya-hub-mc-item-top">
              <strong>跨窗口短期桥接门控校验</strong>
              <span class="laya-hub-auto-pill ${mc.enable_p5_b1_bridge_gate === true ? "is-active" : "is-unknown"}">${esc(bridgeGateText)}</span>
            </div>
            <small>核对陪伴小屋跨窗口覆盖度与桥接凭证，防止私聊与群聊短期桥接重复注入</small>
            <code>private_companion_bridge.enable_p5_b1_bridge_gate</code>
          </div>
          <div class="laya-hub-mc-item" data-laya-mc-key="memory_summary.worthiness_gate_enabled">
            <div class="laya-hub-mc-item-top">
              <strong>摘要价值筛查门控</strong>
              <span class="laya-hub-auto-pill ${mc.summary_worthiness_gate_enabled === true ? "is-active" : "is-off"}">${esc(summaryGateText)}</span>
            </div>
            <small>在触发长段记忆总结前先由 Laya 评估信息密度，跳过水群与无营养寒暄</small>
            <code>memory_summary.worthiness_gate_enabled</code>
          </div>
          <div class="laya-hub-mc-item" data-laya-mc-key="memory_capture.write_gate_async_timeout_seconds">
            <div class="laya-hub-mc-item-top">
              <strong>写入把关异步超时</strong>
              <span class="laya-hub-adv-pill">${esc(writeTimeoutText)}</span>
            </div>
            <small>新记忆写入微门控等待 Laya 的超时保护（默认 4.5 秒）</small>
            <code>memory_capture.write_gate_async_timeout_seconds</code>
          </div>
          <div class="laya-hub-mc-item" data-laya-mc-key="retrieval.temporal_llm_fallback_enabled">
            <div class="laya-hub-mc-item-top">
              <strong>时间跨度回溯 LLM 兜底</strong>
              <span class="laya-hub-auto-pill ${mc.temporal_llm_fallback_enabled === true ? "is-active" : "is-off"}">${esc(temporalFallbackText)}</span>
            </div>
            <small>当 Laya 未返回时间回溯跨度（昨天/上周等）时，是否回退轻量 LLM 解析时间范围</small>
            <code>retrieval.temporal_llm_fallback_enabled</code>
          </div>
          <div class="laya-hub-mc-item" data-laya-mc-key="memory_assertions.first_person_verifier_timeout_seconds">
            <div class="laya-hub-mc-item-top">
              <strong>第一人称断言核验超时</strong>
              <span class="laya-hub-adv-pill">${esc(verifierTimeoutText)}</span>
            </div>
            <small>记忆断言核验模型等待超时保护（默认 28.0 秒）</small>
            <code>memory_assertions.first_person_verifier_timeout_seconds</code>
          </div>
          ${hasTemporalProvider ? `<div class="laya-hub-mc-item" data-laya-mc-key="retrieval.temporal_llm_provider_id">
            <div class="laya-hub-mc-item-top">
              <strong>时间跨度回溯兜底提供商</strong>
              <span class="laya-hub-adv-pill">${esc(temporalProviderText)}</span>
            </div>
            <small>当 Laya 未返回时间回溯跨度且开启回溯兜底时，指定使用的轻量模型提供商</small>
            <code>retrieval.temporal_llm_provider_id</code>
          </div>` : ""}
        </div>
        <div class="laya-hub-mc-foot">
          <span>为保持插件解耦，上述 ${mcItemCount} 项参数归属「我会牢牢记住你（memory_companion）」记忆面板管理，此处实时同步只读状态。</span>
          ${renderJumpButton({ next: "manage", tab: "memory", label: "查看记忆设置" })}
        </div>`
      : `<p class="laya-hub-mc-empty">尚未检测到「我会牢牢记住你（astrbot_plugin_memory_companion）」运行实例；安装并启用后，将自动共享本页 Laya 通道，无需重复配置连接。</p>`;

    const siblingHtml = detectedSiblings.length > 0
      ? `<div class="laya-hub-eco-grid" data-laya-eco-grid aria-label="已安装陪伴生态插件决策联动">
      ${detectedSiblings.map(card => `<article class="laya-hub-eco-card is-detected" data-laya-eco-plugin="${esc(card.id)}">
        <div class="laya-hub-mc-item-top">
          <strong>${esc(card.title)}</strong>
          <span class="laya-hub-auto-pill is-active">已检测到 · 只读</span>
        </div>
        <div class="laya-hub-eco-rows">${card.items.map(([k, lbl, val]) => `<div class="laya-hub-eco-row"><span>${esc(lbl)}</span><b>${esc(val)}</b><code>${esc(k)}</code></div>`).join("")}</div>
      </article>`).join("")}
    </div>`
      : "";

    const headTitle = detected
      ? "记忆伴侣（我会牢牢记住你）联动状态与陪伴生态"
      : "已安装陪伴生态插件决策联动状态";

    return `<section class="laya-hub-mc-card" data-laya-mc-card data-search-key="memory_companion_laya" aria-label="跨插件生态决策联动状态">
      <header class="laya-hub-mc-head">
        <div class="laya-hub-mc-head-copy">
          <span class="laya-hub-group-icon">${icon("brain")}</span>
          <div>
            <h3>${esc(headTitle)}</h3>
            <p>集中只读查看已检测到陪伴生态插件的 Laya 轻量决策门控状态（各插件参数仍归属各自面板独立管理）。</p>
          </div>
        </div>
        ${statusPill}
      </header>
      ${bodyHtml}
      ${siblingHtml}
    </section>`;
  }

  function renderAdvancedBadgesMarkup(resolvedAdv, advDirtyCount) {
    const meta = layaSummaryMeta(state.snapshots.laya);
    const harassmentEntry = resolvedAdv["harassment.judge_threshold"];
    const followupEntry = resolvedAdv["followup_confidence_threshold"];
    const dimEntries = DECISION_FIELD_SPECS.map(dim => resolvedAdv[`decision_fields.${dim.key}`]).filter(Boolean);
    const activeDims = dimEntries.filter(entry => entry.status === "available" && entry.value === true).length;
    const readyDims = dimEntries.filter(entry => entry.status === "available").length;
    const previewPills = [
      harassmentEntry?.status === "available" ? `防骚扰 ${formatAdvancedValue(harassmentEntry.spec, harassmentEntry.value)}` : "",
      readyDims > 0 ? `核心维度 ${activeDims}/${readyDims}` : "",
      followupEntry?.status === "available" ? `续接阈值 ${formatAdvancedValue(followupEntry.spec, followupEntry.value)}` : "",
      meta.loaded && meta.timeoutSeconds != null ? `机房超时 ${meta.timeoutSeconds}s` : "",
    ].filter(Boolean);
    return `${previewPills.map(text => `<span class="laya-hub-adv-pill">${esc(text)}</span>`).join("")}
          ${advDirtyCount > 0 ? `<span class="laya-hub-dirty-dot">待保存 ${advDirtyCount}</span>` : ""}
          <span class="laya-hub-chevron" aria-hidden="true">${icon("chevron-down")}</span>`;
  }

  function syncAdvancedBadgesInPlace() {
    const badgeHost = root?.querySelector?.("[data-laya-adv-badges]");
    if (!badgeHost || badgeHost.nodeType !== 1) return;
    const resolvedAdv = resolveAdvancedStates(state.snapshots, state.draft, currentContext());
    const advDirtyCount = ADVANCED_CONTROLS.filter(spec => resolvedAdv[spec.id]?.dirty).length;
    badgeHost.innerHTML = renderAdvancedBadgesMarkup(resolvedAdv, advDirtyCount);
    hydrateLayaLucide(badgeHost);
  }

  function renderEngineRoomSummaryBlock(meta) {
    const pills = meta.loaded
      ? [
          meta.timeoutSeconds != null ? `超时 ${meta.timeoutSeconds}s` : "",
          `车道隔离 ${meta.laneIsolation ? "已开启" : "关闭"}`,
          `前/后台并发 ${meta.fgConcurrency} / ${meta.bgConcurrency}`,
          `熔断 ${meta.breakerThreshold}次 · ${meta.breakerCooldown}s`,
          `瞬时重试 ${meta.maxRetries}次`,
          `多模态直传 ${meta.multimodalImageEnabled ? "允许" : "仅文本"}`,
          `批上限 ${meta.maxQuestions > 0 ? `${meta.maxQuestions}题` : "自动"} / ${meta.maxBatchTokens > 0 ? `${Math.round(meta.maxBatchTokens / 1000)}K` : "自动"}`,
        ].filter(Boolean)
      : ["连接配置读取后展示机房参数摘要"];
    return `<div class="laya-hub-engine-summary" data-laya-engine-summary role="note" aria-label="引擎机房连接与韧性参数摘要">
      <div class="laya-hub-engine-summary-copy">
        <div class="laya-hub-engine-summary-head">
          ${icon("server")}
          <strong>引擎机房连接与韧性参数（只读摘要）</strong>
          <span class="laya-hub-layer-badge is-global">归属 Laya 判断</span>
        </div>
        <p>超时、并发槽位、熔断冷却、重试次数、多模态图文能力与备用容错通道均在「模型与连接 → Laya 判断」统一维护，避免双页重复配置冲突。</p>
        <div class="laya-hub-engine-summary-pills">${pills.map(text => `<span class="laya-hub-adv-pill">${esc(text)}</span>`).join("")}</div>
      </div>
      <button type="button" class="button small laya-hub-engine-jump" data-laya-dual-jump="models" data-laya-dual-collapsible="laya-advanced-resilience" data-laya-dual-focus='[data-laya-field="timeout_seconds"]' data-laya-dual-reason="调整 Laya 引擎超时、并发与熔断参数" data-go="manage" data-manage="models" data-manage-subtab="laya">
        前往 Laya 判断调整 ›
      </button>
    </div>`;
  }

  function renderAdvancedDrawer(resolvedAdv, meta) {
    const isOpen = Boolean(state.collapsibleOpen?.advanced_thresholds);
    const advEntries = ADVANCED_CONTROLS.map(spec => resolvedAdv[spec.id]).filter(Boolean);
    const advDirtyCount = advEntries.filter(entry => entry.status === "available" && entry.dirty).length;
    const harassmentEntry = resolvedAdv["harassment.judge_threshold"];
    const followupEntry = resolvedAdv["followup_confidence_threshold"];
    const ctxPrivateEntry = resolvedAdv["laya.decision_private_context_messages"];
    const ctxGroupEntry = resolvedAdv["laya.decision_group_context_messages"];
    const ctxDebounceEntry = resolvedAdv["laya.decision_debounce_context_messages"];
    const ctxProactiveEntry = resolvedAdv["laya.decision_proactive_context_messages"];
    const ctxBackgroundEntry = resolvedAdv["laya.decision_background_context_messages"];
    const subctxOpen = Boolean(
      state.collapsibleOpen?.subscene_context
      || window.CompanionCollapsibleState?.isOpen?.("laya.hub.subscene_context", false)
    );
    const layaTierProfile = resolveActiveLayaTier(
      state.snapshots.laya?.phase === "ready" ? state.snapshots.laya.data : null
    );
    const debMaxWait = resolvedAdv["private_debounce_semantic.maximum_wait_ms"];
    const debThreshold = resolvedAdv["private_debounce_semantic.threshold"];
    const debTimeout = resolvedAdv["private_debounce_semantic.inference_timeout_ms"];
    const onnxDirRaw = String(state.snapshots.hostOptions?.laya_runtime?.semantic_debounce_model_dir || "").trim();
    const gpFollowupEnabled = resolvedAdv["group_conversation_followup_enabled"];
    const gpFollowupSec = resolvedAdv["group_conversation_followup_seconds"];
    const gpFollowupMax = resolvedAdv["group_conversation_followup_max_turns"];
    const gpPendingPenalty = resolvedAdv["group_wakeup_debounce_pending_penalty"];
    const banterMaxTurns = resolvedAdv["runtime.group_banter_fast_path_max_turns"];
    const stickerMinScore = resolvedAdv["runtime.post_reply_sticker_min_score"];
    const stickerProb = resolvedAdv["runtime.post_reply_sticker_probability"];
    const stickerAestheticMin = resolvedAdv["runtime.post_reply_sticker_aesthetic_min_alignment"];
    const proactiveJudge = resolvedAdv["proactive_persona_judge_threshold"];
    const proactiveExempt = resolvedAdv["proactive_persona_judge_exempt_purposes"];
    const proactiveCacheMin = resolvedAdv["proactive_persona_judge_cache_minutes"];
    const imgMinConf = resolvedAdv["group_nsfw_image_review_min_confidence"];
    const imgTimeout = resolvedAdv["group_nsfw_image_review_timeout_seconds"];
    const repeatConf = resolvedAdv["group_repeat_laya_confidence_threshold"];
    const repeatCooldown = resolvedAdv["group_repeat_interrupt_cooldown_minutes"];
    const interjectReplyNow = resolvedAdv["group_interject_reply_now_threshold"];
    const prdConf = resolvedAdv["private_reply_decision_min_confidence"];
    const prdWait = resolvedAdv["private_reply_decision_wait_seconds"];
    const prdSilent = resolvedAdv["private_reply_decision_max_silent_per_hour"];
    const dimEntries = DECISION_FIELD_SPECS.map(dim => resolvedAdv[`decision_fields.${dim.key}`]).filter(Boolean);
    const badgesMarkup = renderAdvancedBadgesMarkup(resolvedAdv, advDirtyCount);

    const decisionFieldGrid = dimEntries.map(entry => {
      const { spec, status, value, dirty, reason } = entry;
      const disabled = state.busy || status !== "available" ? "disabled" : "";
      return `<label class="laya-hub-dim-tile${dirty ? " is-dirty" : ""}${status !== "available" ? " is-passive" : ""}" data-laya-adv-field="${esc(spec.id)}" data-search-key="${esc(spec.id)}" title="${esc(spec.description)}">
        <span class="laya-hub-dim-copy">
          <strong>${esc(spec.title)}</strong>
          <small>${esc(status === "available" ? spec.description : reason)}</small>
        </span>
        <span class="laya-hub-switch">
          <input type="checkbox" role="switch" class="laya-hub-dim-check"
            data-laya-adv-bool="${esc(spec.id)}" ${value === true ? "checked" : ""} ${disabled}>
          <i class="laya-hub-switch-track" aria-hidden="true"></i>
        </span>
      </label>`;
    }).join("");

    return `<details class="laya-hub-advanced" data-laya-collapsible="advanced_thresholds" data-wb-group="laya_advanced_thresholds"${isOpen ? " open" : ""}>
      <summary class="laya-hub-advanced-summary">
        <span class="laya-hub-advanced-head">
          <span class="laya-hub-group-icon">${icon("sliders-horizontal")}</span>
          <span class="laya-hub-advanced-title">
            <strong>进阶阈值与分类维度</strong>
            <small>按需微调决策上下文条数、语义补话等待、表情补片阈值、防骚扰与审图门槛、主动自评参数、私聊接话 3 参数与 7 维核心分类开关</small>
          </span>
        </span>
        <span class="laya-hub-advanced-badges" data-laya-adv-badges>
          ${badgesMarkup}
        </span>
      </summary>
      <div class="laya-hub-advanced-body">
        ${renderEngineRoomSummaryBlock(meta)}
        <section class="laya-hub-adv-block" aria-label="决策上下文条数与语义补话参数">
          <header class="laya-hub-adv-block-head">
            <h4>决策上下文条数与语义补话参数</h4>
            <small>控制各业务场景送给 Laya 的近期消息条数上限与私聊语义补话等待参数（本地 ONNX 模型目录请前往引擎机房设置）</small>
          </header>
          <div class="laya-hub-adv-list">
            ${ctxPrivateEntry ? renderAdvancedNumericRow(ctxPrivateEntry) : ""}
            ${ctxGroupEntry ? renderAdvancedNumericRow(ctxGroupEntry) : ""}
            <details class="laya-hub-bundle-strip laya-hub-subctx-fold" data-laya-collapsible="subscene_context" data-collapsible-id="laya.hub.subscene_context" data-wb-group="laya_subscene_context"${subctxOpen ? " open" : ""}>
              <summary class="laya-hub-bundle-summary">
                <span class="laya-hub-bundle-copy">
                  ${icon("sliders-horizontal")}
                  <strong>细分场景上下文覆盖（默认按模型自动）</strong>
                  <small>当前档位：${esc(layaTierProfile.label)}（防抖 ${layaTierProfile.debounceMsgs} / 主动 ${layaTierProfile.proactiveMsgs} / 后台 ${layaTierProfile.backgroundMsgs} 条）</small>
                </span>
                <span class="laya-hub-bundle-meta">
                  <span class="laya-hub-chevron" aria-hidden="true">${icon("chevron-down")}</span>
                </span>
              </summary>
              <div class="laya-hub-adv-list laya-hub-subctx-body">
                ${ctxDebounceEntry ? renderAdvancedNumericRow(ctxDebounceEntry) : ""}
                ${ctxProactiveEntry ? renderAdvancedNumericRow(ctxProactiveEntry) : ""}
                ${ctxBackgroundEntry ? renderAdvancedNumericRow(ctxBackgroundEntry) : ""}
              </div>
            </details>
            ${debMaxWait ? renderAdvancedNumericRow(debMaxWait) : ""}
            ${debThreshold ? renderAdvancedNumericRow(debThreshold) : ""}
            ${debTimeout ? renderAdvancedNumericRow(debTimeout) : ""}
            <div class="laya-hub-adv-item is-passive" data-laya-onnx-dir-summary="true">
              <div class="laya-hub-adv-copy">
                <div class="laya-hub-row-title">
                  <strong>本地 ONNX 语义防抖模型目录</strong>
                  <span class="laya-hub-layer-badge is-global">归属 Laya 判断</span>
                </div>
                <p>当前目录：<code>${esc(onnxDirRaw || "自动探测默认目录")}</code>。模型路径属于本地推理资源配置，已归口至引擎机房管理。</p>
              </div>
              <div class="laya-hub-adv-control">
                <button type="button" class="button small" data-laya-dual-jump="models" data-laya-dual-collapsible="laya-local-onnx-models" data-laya-dual-focus="[data-laya-onnx-dir]" data-laya-dual-reason="修改本地 ONNX 语义防抖模型目录" data-go="manage" data-manage="models" data-manage-subtab="laya">前往配置目录 ›</button>
              </div>
            </div>
          </div>
        </section>
        <section class="laya-hub-adv-block" aria-label="边界灵敏度、续接与审图门槛">
          <header class="laya-hub-adv-block-head">
            <h4>边界灵敏度、群聊续接、主动自评与审图门槛</h4>
            <small>统一调节防骚扰分诊、群聊非点名续接与轻快纯聊轮数、主动开场自检参数与敏感图审核置信度/超时</small>
          </header>
          <div class="laya-hub-adv-list">
            ${harassmentEntry ? renderAdvancedNumericRow(harassmentEntry) : ""}
            ${followupEntry ? renderAdvancedNumericRow(followupEntry) : ""}
            ${gpFollowupEnabled ? renderAdvancedNumericRow(gpFollowupEnabled) : ""}
            ${gpFollowupSec ? renderAdvancedNumericRow(gpFollowupSec) : ""}
            ${gpFollowupMax ? renderAdvancedNumericRow(gpFollowupMax) : ""}
            ${gpPendingPenalty ? renderAdvancedNumericRow(gpPendingPenalty) : ""}
            ${banterMaxTurns ? renderAdvancedNumericRow(banterMaxTurns) : ""}
            ${proactiveJudge ? renderAdvancedNumericRow(proactiveJudge) : ""}
            ${proactiveExempt ? renderAdvancedNumericRow(proactiveExempt) : ""}
            ${proactiveCacheMin ? renderAdvancedNumericRow(proactiveCacheMin) : ""}
            ${imgMinConf ? renderAdvancedNumericRow(imgMinConf) : ""}
            ${imgTimeout ? renderAdvancedNumericRow(imgTimeout) : ""}
          </div>
        </section>
        <section class="laya-hub-adv-block" aria-label="回复后表情补片阈值">
          <header class="laya-hub-adv-block-head">
            <h4>群聊回复后表情补片阈值</h4>
            <small>与上方「群聊回复后顺手配表情包」开关联动，控制语义契合度门槛与补发概率</small>
          </header>
          <div class="laya-hub-adv-list">
            ${stickerMinScore ? renderAdvancedNumericRow(stickerMinScore) : ""}
            ${stickerProb ? renderAdvancedNumericRow(stickerProb) : ""}
            ${stickerAestheticMin ? renderAdvancedNumericRow(stickerAestheticMin) : ""}
          </div>
        </section>
        <section class="laya-hub-adv-block" aria-label="私聊接话判断参数">
          <header class="laya-hub-adv-block-head">
            <h4>私聊接话判断参数</h4>
            <small>与上方「私聊决定是否回复 / 等待」开关联动，微调置信门槛、等待时长与每小时静默上限</small>
          </header>
          <div class="laya-hub-adv-list">
            ${prdConf ? renderAdvancedNumericRow(prdConf) : ""}
            ${prdWait ? renderAdvancedNumericRow(prdWait) : ""}
            ${prdSilent ? renderAdvancedNumericRow(prdSilent) : ""}
          </div>
        </section>
        <section class="laya-hub-adv-block" aria-label="群聊复读与插话门槛参数">
          <header class="laya-hub-adv-block-head">
            <h4>群聊复读与主动插话门槛参数</h4>
            <small>与「群聊参与」及「灵动升级」双向同步，控制 Laya 复读置信门槛、打断冷却间隔与主动插话自然度门槛</small>
          </header>
          <div class="laya-hub-adv-list">
            ${repeatConf ? renderAdvancedNumericRow(repeatConf) : ""}
            ${repeatCooldown ? renderAdvancedNumericRow(repeatCooldown) : ""}
            ${interjectReplyNow ? renderAdvancedNumericRow(interjectReplyNow) : ""}
          </div>
        </section>
        <section class="laya-hub-adv-block" aria-label="Laya 7 维核心分类开关">
          <header class="laya-hub-adv-block-head">
            <h4>Laya 核心 7 维分类开关</h4>
            <small>全局开关：关闭某个维度后，对应环节自动退回宿主本地规则，无需逐页修改</small>
          </header>
          <div class="laya-hub-dim-grid">${decisionFieldGrid}</div>
        </section>
      </div>
    </details>`;
  }

  function renderBundleSubsystemsStrip(resolvedSwitches, meta, intentHeadCount) {
    const bundleEntry = resolvedSwitches.turn_intent_bundle_enabled;
    const bundleOn = meta.enabled && meta.ready && bundleEntry?.value === true;
    const statusText = !meta.enabled
      ? "全局 Laya 未开"
      : bundleEntry?.value === false
        ? "单次汇总未开"
        : meta.ready
          ? "单次推理联动中"
          : "连接未就绪";
    const statusTone = bundleOn ? "is-active" : (meta.enabled ? "is-parent_off" : "is-off");
    const isOpen = Boolean(state.collapsibleOpen?.bundle_subsystems);
    const headCount = Number.isFinite(Number(intentHeadCount)) && Number(intentHeadCount) > 0
      ? Math.round(Number(intentHeadCount))
      : DEFAULT_INTENT_HEAD_COUNT;
    return `<details class="laya-hub-bundle-strip" data-laya-collapsible="bundle_subsystems" data-wb-group="laya_bundle_subsystems"${isOpen ? " open" : ""}>
      <summary class="laya-hub-bundle-summary">
        <span class="laya-hub-bundle-copy">
          ${icon("layers")}
          <strong>单次意图汇总下游联动（${TURN_INTENT_SUBSYSTEMS.length} 类内置子系统）</strong>
          <small>开启「单次意图汇总加速」后，同次推理并行输出全部 ${headCount} 个语义判断维度并自动驱动以下子系统</small>
        </span>
        <span class="laya-hub-bundle-meta">
          <span class="laya-hub-auto-pill ${statusTone}" data-laya-bundle-status-pill>${esc(statusText)}</span>
          <span class="laya-hub-chevron" aria-hidden="true">${icon("chevron-down")}</span>
        </span>
      </summary>
      <div class="laya-hub-bundle-grid">
        ${TURN_INTENT_SUBSYSTEMS.map(sub => `<div class="laya-hub-bundle-chip" data-laya-bundle-sub="${esc(sub.id)}">
          <b>${esc(sub.label)}</b>
          <small>${esc(sub.head)}</small>
        </div>`).join("")}
      </div>
    </details>`;
  }

  function paintWhenSlotIdle(ticket = mountGeneration, action = paint) {
    if (ticket !== mountGeneration || !root || root.isConnected === false || !state) return;
    const slotRenderer = typeof window !== "undefined" ? window.CompanionCepSlotRenderer : null;
    const slotHost = root.querySelector?.('[data-cep-contrib-slot="laya_center"]') || null;
    const slotBusy = Boolean(
      slotRenderer?.isSlotBusy?.(slotHost || root)
      || slotHost?.querySelector?.(":focus")
    );
    if (slotBusy && slotHost && typeof slotRenderer?.whenSlotIdle === "function") {
      cancelDeferredSlotPaint?.();
      cancelDeferredSlotPaint = slotRenderer.whenSlotIdle(slotHost, () => {
        cancelDeferredSlotPaint = null;
        if (ticket === mountGeneration && root && root.isConnected !== false && state) {
          paintWhenSlotIdle(ticket, action);
        }
      });
      return;
    }
    action();
  }

  function paint() {
    if (!root) return;
    cancelDeferredSlotPaint?.();
    cancelDeferredSlotPaint = null;
    const prevDrawerBody = root.querySelector?.(".laya-hub-drawer-body");
    const prevDrawerScrollTop = prevDrawerBody && typeof prevDrawerBody.scrollTop === "number"
      ? prevDrawerBody.scrollTop
      : 0;
    const ctx = currentContext();
    const resolved = resolveSwitchStates(state.snapshots, state.draft, ctx);
    const resolvedAdv = resolveAdvancedStates(state.snapshots, state.draft, ctx);
    const activePreset = detectActivePreset(resolved);
    const meta = layaSummaryMeta(state.snapshots.laya);
    const autoGates = buildAutoGatesState(state.snapshots);
    const mcInstalled = state.snapshots.laya?.data?.memory_companion_laya?.detected === true;
    const visibleAutoGates = autoGates.filter(
      gate => !(gate.id === "memory_companion_gates" && !mcInstalled)
    );
    const intentHeadCount = intentHeadCountFromSnapshots(state.snapshots);
    const availableEntries = ALL_SWITCHES.map(spec => resolved[spec.id]).filter(item => item?.status === "available");
    const availableAdvEntries = ADVANCED_CONTROLS.map(spec => resolvedAdv[spec.id]).filter(item => item?.status === "available");
    const companionDirtyCount = Object.keys(COMPANION_SUB_SPECS).filter(id => resolveCompanionSubValue(id).dirty).length;
    const switchCount = Object.keys(resolved).length;
    const dirtyCount = availableEntries.filter(item => item.dirty).length
      + availableAdvEntries.filter(item => item.dirty).length
      + companionDirtyCount;
    const failedCount = state.failedChanges ? Object.keys(state.failedChanges).length : 0;
    const disabled = state.busy || state.loading;

    const presetBadgeText = activePreset === "custom"
      ? "当前：自定义组合"
      : activePreset === "unavailable"
        ? (state.loading ? "正在读取配置…" : "待接入模块")
        : `当前匹配：${PRESETS.find(item => item.id === activePreset)?.shortLabel || ""}`;

    const presetBadgeTone = activePreset === "auto_laya" ? "is-ok"
      : activePreset === "custom" ? "is-accent"
        : activePreset === "rules_only" ? "is-neutral"
          : "is-warn";

    const groupsHtml = SWITCH_GROUPS.map(group => {
      const itemsHtml = group.switches.map(spec => {
        const entry = resolved[spec.id];
        if (!entry) return "";
        const layerBadge = `<span class="laya-hub-layer-badge is-${esc(entry.layerInfo.tone)}" data-laya-hub-layer="${esc(entry.layerInfo.id)}" title="${esc(entry.layerInfo.hint)}">${esc(entry.layerInfo.label)}</span>`;
        const parentBadge = entry.parentWarning
          ? (entry.parentWarning.scrollRow
              ? `<button type="button" class="laya-hub-parent-warn" data-laya-scroll-row="${esc(entry.parentWarning.scrollRow)}" title="${esc(entry.parentWarning.detail)}">${esc(entry.parentWarning.label)}</button>`
              : renderJumpButton(entry.parentWarning.jump, entry.parentWarning.label, "laya-hub-parent-warn"))
          : "";
        const semanticsBadge = entry.semanticsWarning
          ? `<span class="laya-hub-semantics-warn" data-laya-hub-semantics-warn="${esc(entry.semanticsWarning.mode)}" title="${esc(entry.semanticsWarning.detail)}">${icon("alert-triangle")}<span>${esc(entry.semanticsWarning.label)}</span></span>`
          : "";
        const shadowBadge = entry.shadowedByWindow
          ? `<span class="laya-hub-shadow-badge" data-laya-hub-shadowed="${esc(spec.field)}" title="当前会话留有专属窗口覆盖${entry.windowOverrideValue !== null ? `（当前窗口值：${formatSwitchValue(spec, entry.windowOverrideValue, entry.options)}）` : ""}，优先于角色默认生效">${icon("alert-triangle")}已被本会话覆盖</span><button type="button" class="laya-hub-shadow-reset" data-laya-hub-reset-field="${esc(spec.field)}" ${state.busy ? "disabled" : ""}>清除覆盖</button>`
          : "";
        const resolvedTooltip = spec.id === "turn_intent_bundle_enabled"
          ? `按场景一次合并完成最多 ${intentHeadCount} 项轻量语义判断，供下游十余处能力直接复用，省去重复请求；防抖、图审等不同阶段门控仍按各自时机独立执行。`
          : spec.tooltip;
        const tooltipMarkup = resolvedTooltip
          ? `<span class="laya-hub-help-tip" title="${esc(resolvedTooltip)}" aria-label="${esc(resolvedTooltip)}">${icon("info")}</span>`
          : "";
        const companionStrip = renderRowCompanionStrip(entry);
        return `<article class="laya-hub-row${entry.dirty ? " is-dirty" : ""}${entry.status !== "available" ? " is-passive" : ""}" data-laya-hub-row="${esc(spec.id)}" data-search-key="${esc(spec.id)}" data-laya-hub-write-layer="${esc(entry.layerInfo.id)}">
          <div class="laya-hub-row-copy">
            <div class="laya-hub-row-title">
              <strong>${esc(spec.title)}</strong>
              ${tooltipMarkup}
              ${layerBadge}
              ${entry.dirty ? '<span class="laya-hub-dirty-dot">待保存</span>' : ""}
              ${shadowBadge}
              ${parentBadge}
              ${semanticsBadge}
              ${renderJumpButton(spec.jump)}
            </div>
            <p>${esc(spec.description)}</p>
            ${companionStrip}
          </div>
          <div class="laya-hub-row-control">${renderSwitchControl(entry)}</div>
        </article>`;
      }).join("");

      const extraStrip = group.id === "interaction"
        ? `<div class="laya-hub-auto-strip" aria-label="自动随 Laya 启用的 ${visibleAutoGates.length} 项内置门控">
            <div class="laya-hub-auto-head">
              <strong>自动随 Laya 启用的 ${visibleAutoGates.length} 项内置门控</strong>
              <span>无需额外切换，开启全局 Laya 及对应主功能后自动生效</span>
            </div>
            <div class="laya-hub-auto-grid">${visibleAutoGates.map(gate => {
              const inlineSubId = gate.id === "private_closing" ? "private_closing_guard_enabled"
                : gate.id === "group_repeat" ? "enable_group_repeat_follow"
                  : gate.id === "image_review_gate" ? "enable_group_nsfw_private_fallback" : "";
              const inlineSub = inlineSubId ? resolveCompanionSubValue(inlineSubId) : null;
              const inlineTitle = gate.id === "image_review_gate"
                ? "启用群聊成图审核总开关：关闭时跳过审核并按原流程发送群图"
                : (COMPANION_SUB_SPECS[inlineSubId]?.title || "");
              const inlineToggle = inlineSub?.available
                ? `<button type="button" class="laya-hub-subtoggle laya-hub-auto-toggle" data-laya-sub-toggle="${esc(inlineSubId)}" data-laya-sub-next="${esc(String(!inlineSub.value))}" data-search-key="${esc(inlineSubId)}"${inlineTitle ? ` title="${esc(inlineTitle)}"` : ""} ${state.busy ? "disabled" : ""}>${inlineSub.value ? "已开启" : "去开启"}${inlineSub.dirty ? " *" : ""}</button>`
                : "";
              const repeatScrollBtn = gate.id === "group_repeat"
                ? `<button type="button" class="laya-hub-origin-link" data-laya-scroll-row="group_repeat_decision_engine" title="定位到群聊区「群复读触发决策方式」">调整触发方式 ${icon("arrow-up-right")}</button>`
                : "";
              const jumpAction = gate.state === "parent_off"
                ? (gate.actionJump
                    ? renderJumpButton(gate.actionJump, inlineToggle ? "前往原页" : "去开启", "laya-hub-auto-jump")
                    : gate.actionDrawer
                      ? `<button type="button" class="laya-hub-auto-jump" data-laya-open-advanced>查看维度 ${icon("arrow-down-right")}</button>`
                      : gate.actionScrollRow
                        ? `<button type="button" class="laya-hub-auto-jump" data-laya-scroll-row="${esc(gate.actionScrollRow)}">去调整 ${icon("arrow-up-right")}</button>`
                        : "")
                : "";
              const gateAction = `${inlineToggle}${repeatScrollBtn}${jumpAction}`;
              return `<div class="laya-hub-auto-item is-${esc(gate.state)}" data-laya-auto-gate="${esc(gate.id)}" title="${esc(gate.detail)}">
                <div class="laya-hub-auto-top">
                  <b>${esc(gate.label)}</b>
                  <span class="laya-hub-auto-pill is-${esc(gate.state)}">${esc(gate.pill)}</span>
                </div>
                <div class="laya-hub-auto-foot">
                  <small>${esc(gate.requirement)}</small>
                  ${gateAction}
                </div>
              </div>`;
            }).join("")}
            </div>
            ${renderBundleSubsystemsStrip(resolved, meta, intentHeadCount)}
          </div>`
        : "";

      return `<section class="laya-hub-group" data-laya-hub-group="${esc(group.id)}" aria-label="${esc(group.title)}">
        <header class="laya-hub-group-head">
          <span class="laya-hub-group-icon">${icon(group.icon)}</span>
          <div><h3>${esc(group.title)}</h3><p>${esc(group.subtitle)}</p></div>
        </header>
        <div class="laya-hub-rows">${itemsHtml}</div>
        ${extraStrip}
      </section>`;
    }).join("");

    const noticeSlotHtml = renderNoticeSlotMarkup();
    const warnActionLabel = meta.readinessKind === "breaker_open" ? "去修复连接或重置熔断 ↗" : "配置并测试连接 ›";

    window.CompanionCepSlotRenderer?.unmountSlot?.(root.querySelector?.('[data-cep-contrib-slot="laya_center"]'));
    root.innerHTML = `<div class="laya-hub" data-pip-auto-compact="true" data-laya-preset="${esc(activePreset)}" data-laya-readiness="${esc(meta.readinessKind)}" data-laya-intent-heads="${esc(intentHeadCount)}">
      <div class="laya-dual-breadcrumb-slot" data-laya-breadcrumb-slot>${renderReturnBreadcrumb()}</div>
      <section class="laya-hub-hero" aria-label="Laya 全局状态与一键预设">
        <div class="laya-hub-hero-head">
          <div class="laya-hub-hero-copy">
            <span class="laya-hub-eyebrow">统一语义决策调度 · 业务指挥塔</span>
            <h2 tabindex="-1" data-laya-hub-heading>Laya 决策控制中心</h2>
            <p>集中打理全站 ${switchCount} 项决策开关、${visibleAutoGates.length} 项自动联动把关与 ${TURN_INTENT_SUBSYSTEMS.length} 类单轮意图分发（覆盖全部 ${intentHeadCount} 个语义判断维度）；引擎连接与熔断请前往「Laya 判断（引擎机房）」。</p>
          </div>
          <div class="laya-hub-hero-actions">
            ${meta.loaded ? `<label class="laya-hub-master" title="切换全局 Laya 决策总开关">
              <span><strong>全局 Laya</strong><small>${meta.enabled ? "已开启" : "已关闭"}</small></span>
              <span class="laya-hub-switch">
                <input type="checkbox" role="switch" data-laya-hub-master ${meta.enabled ? "checked" : ""} ${state.busy ? "disabled" : ""}>
                <i class="laya-hub-switch-track" aria-hidden="true"></i>
              </span>
            </label>` : ""}
            <button type="button" class="button small laya-hub-sandbox-trigger" data-laya-hub-sandbox-open ${state.busy ? "disabled" : ""}>
              ${icon("flask-conical")}<span>试测一句话</span>
            </button>
            <button type="button" class="button small" data-laya-dual-jump="models" data-laya-dual-reason="管理 Laya 引擎连接、并发、备用与日志" data-go="manage" data-manage="models" data-manage-subtab="laya" data-laya-hub-open-conn ${state.busy ? "disabled" : ""}>
              前往 Laya 判断（引擎机房）›
            </button>
            <button type="button" class="button small" data-laya-hub-refresh ${disabled ? "disabled" : ""}>刷新</button>
          </div>
        </div>
        <div class="laya-hub-status-strip">
          <span class="laya-hub-status-chip is-${esc(meta.tone)}" data-laya-hub-status-chip>${icon("activity")}<b>${esc(meta.stateLabel)}</b></span>
          <span class="laya-hub-status-chip">接入方式：<b>${esc(meta.modeLabel)}</b></span>
          <button type="button" class="laya-hub-status-chip is-link" data-laya-dual-jump="models" data-laya-dual-focus='[data-laya-field="mode"]' data-laya-dual-reason="切换主判断模型或接入方式" data-go="manage" data-manage="models" data-manage-subtab="laya" title="点击前往 Laya 判断（引擎机房）更换当前模型">当前模型：<b>${esc(meta.modelLabel)}</b> ${icon("arrow-up-right")}</button>
          ${meta.tierLabel ? `<span class="laya-hub-status-chip" data-laya-hub-tier-chip>能力档位：<b>${esc(meta.tierLabel)}</b></span>` : ""}
          ${meta.fallbackModelLabel ? `<button type="button" class="laya-hub-status-chip is-link" data-laya-dual-jump="models" data-laya-dual-collapsible="laya-advanced-resilience" data-laya-dual-focus='[data-laya-field="fallback_mode"]' data-laya-dual-reason="查看或修改备用 Laya 容错通道" data-go="manage" data-manage="models" data-manage-subtab="laya" title="点击前往 Laya 判断（引擎机房）调整备用模型" data-laya-hub-fallback-chip>备用模型：<b>${esc(meta.fallbackModelLabel)}</b> ${icon("arrow-up-right")}</button>` : ""}
          <span class="laya-hub-status-chip">本页可控：<b>${availableEntries.length} / ${switchCount} 项</b></span>
          <span class="laya-hub-status-chip ${presetBadgeTone}" data-laya-hub-preset-badge>${esc(presetBadgeText)}</span>
        </div>
        ${renderHealthPulse(meta)}
        ${meta.warnBanner ? `<div class="laya-hub-banner-warn" role="note" data-laya-hub-readiness-warn>
          <span>${esc(meta.warnBanner)}</span>
          <button type="button" class="button small" data-laya-dual-jump="models" data-laya-dual-reason="排查 Laya 连接状态或重置熔断器" data-go="manage" data-manage="models" data-manage-subtab="laya">${esc(warnActionLabel)}</button>
        </div>` : ""}
        ${renderScopeBar(resolved, resolvedAdv)}
        <div class="laya-hub-presets" role="group" aria-label="一键全局预设">
          ${PRESETS.map(preset => {
            const isCurrent = activePreset === preset.id;
            return `<button type="button" class="laya-hub-preset${isCurrent ? " is-active" : ""}"
              data-laya-hub-preset="${esc(preset.id)}" aria-pressed="${isCurrent}" ${disabled ? "disabled" : ""}>
              <span class="laya-hub-preset-top"><strong>${esc(preset.label)}</strong><em>${isCurrent ? "当前生效" : esc(preset.badge)}</em></span>
              <small>${esc(preset.description)}</small>
            </button>`;
          }).join("")}
        </div>
        <div class="laya-hub-notice-slot" data-laya-hub-notice-slot>${noticeSlotHtml}</div>
      </section>

      <div class="laya-hub-matrix" aria-label="全部模块决策矩阵">${groupsHtml}</div>

      <div class="cep-contrib-slot-host" data-cep-contrib-slot="laya_center" hidden></div>

      ${renderMemoryCompanionCard(state.snapshots)}

      ${renderAdvancedDrawer(resolvedAdv, meta)}

      <footer class="laya-hub-dirty-bar" data-laya-hub-dirty-bar data-sticky-action-bar ${dirtyCount ? "" : "hidden"}>
        <span>已调整 <strong data-laya-hub-dirty-count>${dirtyCount}</strong> 项模块策略或阈值，保存后同步写回对应层级配置。</span>
        <div class="laya-hub-dirty-actions">
          <button type="button" class="button small" data-laya-hub-discard ${state.busy ? "disabled" : ""}>撤销更改</button>
          <button type="button" class="button small primary" data-laya-hub-save ${state.busy ? "disabled" : ""}>${state.busy ? "正在保存…" : "保存全部改动"}</button>
        </div>
      </footer>

      <div class="laya-hub-modal-slot" data-laya-modal-slot>${renderPresetModal()}</div>
      <div class="laya-hub-sandbox-slot" data-laya-sandbox-slot>${renderSandboxDrawer()}</div>
    </div>`;

    if (prevDrawerScrollTop > 0) {
      const nextDrawerBody = root.querySelector?.(".laya-hub-drawer-body");
      if (nextDrawerBody) nextDrawerBody.scrollTop = prevDrawerScrollTop;
    }
    hydrateLayaLucide(root);
    const cepLayaHost = root.querySelector?.('[data-cep-contrib-slot="laya_center"]');
    if (cepLayaHost && typeof window.CompanionCepSlotRenderer?.mountSlot === "function") {
      void window.CompanionCepSlotRenderer.mountSlot(cepLayaHost, "laya_center", {
        api: cepLayaSlotApi,
        onToast: msg => {
          if (typeof window.CompanionToast === "function") {
            notifyToast(msg);
            return true;
          }
          return false;
        },
      });
    }
    if (!state.loading) consumeDualZoneFocus();
  }
  function renderNoticeSlotMarkup() {
    const failedCount = state.failedChanges ? Object.keys(state.failedChanges).length : 0;
    const busyMarkup = state.busy && state.busyLabel
      ? `<p class="laya-hub-notice" role="status" aria-busy="true">${esc(state.busyLabel)}</p>`
      : "";
    const noticeMarkup = !state.busy && state.notice
      ? `<div class="laya-hub-notice${state.bad ? " is-error" : ""}" role="status">
          <span>${esc(state.notice)}</span>
          ${failedCount > 0 ? `<button type="button" class="button small laya-hub-retry-btn" data-laya-hub-retry-failed>仅重试失败项（${failedCount}）</button>` : ""}
        </div>`
      : "";
    const undoMarkup = window.CompanionPresetDiffUndo?.renderUndoBanner?.("laya") || "";
    return `${busyMarkup}${noticeMarkup}${undoMarkup}`;
  }

  function hasLiveDomRoot() {
    return Boolean(root && root.nodeType === 1 && root.querySelector?.(".laya-hub")?.nodeType === 1);
  }

  function cssEscapeId(id) {
    return globalThis.CSS?.escape?.(id) || String(id).replace(/["\\]/g, "\\$&");
  }

  function syncDirtyDotOnRow(rowEl, isDirtyNow) {
    if (!rowEl || rowEl.nodeType !== 1) return;
    rowEl.classList?.toggle?.("is-dirty", Boolean(isDirtyNow));
    const titleRow = rowEl.querySelector?.(".laya-hub-row-title");
    if (!titleRow) return;
    let dot = titleRow.querySelector?.(".laya-hub-dirty-dot");
    if (isDirtyNow && !dot && typeof document !== "undefined") {
      dot = document.createElement("span");
      dot.className = "laya-hub-dirty-dot";
      dot.textContent = "待保存";
      const layerBadge = titleRow.querySelector?.(".laya-hub-layer-badge");
      if (layerBadge && layerBadge.nextSibling) titleRow.insertBefore(dot, layerBadge.nextSibling);
      else titleRow.appendChild(dot);
    } else if (!isDirtyNow && dot) {
      dot.remove();
    }
  }

  function patchNoticeSlotInPlace() {
    if (!hasLiveDomRoot()) {
      paint();
      return;
    }
    const slot = root.querySelector("[data-laya-hub-notice-slot]");
    if (!slot || slot.nodeType !== 1) {
      paint();
      return;
    }
    slot.innerHTML = renderNoticeSlotMarkup();
    hydrateLayaLucide(slot);
  }

  function patchBreadcrumbSlotInPlace() {
    if (!hasLiveDomRoot()) return;
    const slot = root.querySelector("[data-laya-breadcrumb-slot]");
    if (!slot || slot.nodeType !== 1) return;
    slot.innerHTML = renderReturnBreadcrumb();
    hydrateLayaLucide(slot);
  }

  function patchModalSlotInPlace() {
    if (!hasLiveDomRoot()) {
      paint();
      return;
    }
    const slot = root.querySelector("[data-laya-modal-slot]");
    if (!slot || slot.nodeType !== 1) {
      paint();
      return;
    }
    slot.innerHTML = renderPresetModal();
    hydrateLayaLucide(slot);
  }

  function patchSandboxSlotInPlace() {
    if (!hasLiveDomRoot()) {
      paint();
      return;
    }
    const slot = root.querySelector("[data-laya-sandbox-slot]");
    if (!slot || slot.nodeType !== 1) {
      paint();
      return;
    }
    slot.innerHTML = renderSandboxDrawer();
    hydrateLayaLucide(slot);
  }

  function patchPresetsAndBadgesInPlace(resolvedInput) {
    if (!hasLiveDomRoot()) return;
    const resolved = resolvedInput || resolveSwitchStates(state.snapshots, state.draft, currentContext());
    const activePreset = detectActivePreset(resolved);
    const hubEl = root.querySelector(".laya-hub");
    if (hubEl) hubEl.dataset.layaPreset = activePreset;
    const presetBadgeText = activePreset === "custom"
      ? "当前：自定义组合"
      : activePreset === "unavailable"
        ? (state.loading ? "正在读取配置…" : "待接入模块")
        : `当前匹配：${PRESETS.find(item => item.id === activePreset)?.shortLabel || ""}`;
    const presetBadgeTone = activePreset === "auto_laya" ? "is-ok"
      : activePreset === "custom" ? "is-accent"
        : activePreset === "rules_only" ? "is-neutral"
          : "is-warn";
    const badgeEl = root.querySelector("[data-laya-hub-preset-badge]");
    if (badgeEl) {
      badgeEl.textContent = presetBadgeText;
      badgeEl.className = `laya-hub-status-chip ${presetBadgeTone}`;
    }
    root.querySelectorAll("[data-laya-hub-preset]")?.forEach?.(btn => {
      const pid = btn.dataset?.layaHubPreset;
      const spec = PRESETS.find(item => item.id === pid);
      const isCurrent = activePreset === pid;
      btn.classList?.toggle?.("is-active", isCurrent);
      btn.setAttribute?.("aria-pressed", String(isCurrent));
      const em = btn.querySelector?.("em");
      if (em && spec) em.textContent = isCurrent ? "当前生效" : spec.badge;
    });
    syncDirtyBarInPlace();
  }

  function syncOneSwitchRowDom(id, entry) {
    const safeId = cssEscapeId(id);
    const row = root?.querySelector?.(`[data-laya-hub-row="${safeId}"]`);
    if (!row || row.nodeType !== 1 || !entry) return false;
    syncDirtyDotOnRow(row, entry.dirty);
    const { spec, value } = entry;
    if (spec.kind === "talk_value") {
      const numeric = Number.isFinite(Number(value)) ? Number(value) : 0;
      row.querySelectorAll(`[data-laya-hub-switch="${safeId}"]`)?.forEach?.(btn => {
        const btnVal = Number(btn.dataset?.layaHubValue);
        const active = Number.isFinite(btnVal) && Math.abs(btnVal - numeric) < 1e-6;
        btn.classList?.toggle?.("is-active", active);
        btn.setAttribute?.("aria-checked", String(active));
      });
      const numEl = row.querySelector(`[data-laya-talk-number="${safeId}"]`);
      if (numEl && String(numEl.value) !== numeric.toFixed(2)) numEl.value = numeric.toFixed(2);
    } else {
      const serialized = typeof value === "boolean" ? String(value) : String(value ?? "");
      row.querySelectorAll(`[data-laya-hub-switch="${safeId}"]`)?.forEach?.(btn => {
        const active = String(btn.dataset?.layaHubValue ?? "") === serialized;
        btn.classList?.toggle?.("is-active", active);
        btn.setAttribute?.("aria-checked", String(active));
      });
    }
    if (spec.id === "private_debounce_semantic_mode") {
      const copyEl = row.querySelector(".laya-hub-row-copy");
      const oldSub = copyEl?.querySelector?.("[data-laya-onnx-substrip]");
      const nextSubHtml = renderRowCompanionStrip(entry);
      if (oldSub && !nextSubHtml) oldSub.remove();
      else if (!oldSub && nextSubHtml && copyEl) {
        copyEl.insertAdjacentHTML("beforeend", nextSubHtml);
        hydrateLayaLucide(copyEl);
      } else if (oldSub && nextSubHtml && oldSub.outerHTML !== nextSubHtml) {
        oldSub.insertAdjacentHTML("afterend", nextSubHtml);
        const nextNode = oldSub.nextElementSibling;
        oldSub.remove();
        if (nextNode) hydrateLayaLucide(nextNode);
      }
    }
    return true;
  }

  function patchBundleStripPillInPlace(resolvedInput) {
    if (!hasLiveDomRoot()) return;
    const pill = root.querySelector("[data-laya-bundle-status-pill]");
    if (!pill || pill.nodeType !== 1) return;
    const resolved = resolvedInput || resolveSwitchStates(state.snapshots, state.draft, currentContext());
    const meta = layaSummaryMeta(state.snapshots.laya);
    const bundleEntry = resolved.turn_intent_bundle_enabled;
    const bundleOn = meta.enabled && meta.ready && bundleEntry?.value === true;
    const statusText = !meta.enabled
      ? "全局 Laya 未开"
      : bundleEntry?.value === false
        ? "单次汇总未开"
        : meta.ready
          ? "单次推理联动中"
          : "连接未就绪";
    const statusTone = bundleOn ? "is-active" : (meta.enabled ? "is-parent_off" : "is-off");
    pill.className = `laya-hub-auto-pill ${statusTone}`;
    pill.textContent = statusText;
  }

  function syncSemanticsWarningInPlace(resolvedInput) {
    if (!hasLiveDomRoot()) return;
    const resolved = resolvedInput || resolveSwitchStates(state.snapshots, state.draft, currentContext());
    const pickerRow = root.querySelector('[data-laya-hub-row="qq_pre_reply_reaction.picker_mode"]');
    const titleEl = pickerRow?.querySelector?.(".laya-hub-row-title");
    if (!titleEl) return;
    const existing = titleEl.querySelector("[data-laya-hub-semantics-warn]");
    const warn = resolved["qq_pre_reply_reaction.picker_mode"]?.semanticsWarning || null;
    if (!warn) {
      existing?.remove?.();
      return;
    }
    const nextHtml = `<span class="laya-hub-semantics-warn" data-laya-hub-semantics-warn="${esc(warn.mode)}" title="${esc(warn.detail)}">${icon("alert-triangle")}<span>${esc(warn.label)}</span></span>`;
    if (existing) {
      if (existing.getAttribute("data-laya-hub-semantics-warn") !== warn.mode) {
        existing.insertAdjacentHTML("afterend", nextHtml);
        const created = existing.nextElementSibling;
        existing.remove();
        if (created) hydrateLayaLucide(created);
      }
      return;
    }
    const jumpBtn = titleEl.querySelector(".laya-hub-origin-link");
    if (jumpBtn) {
      jumpBtn.insertAdjacentHTML("beforebegin", nextHtml);
    } else {
      titleEl.insertAdjacentHTML("beforeend", nextHtml);
    }
    hydrateLayaLucide(titleEl);
  }

  function patchSwitchRowInPlace(id) {
    if (!hasLiveDomRoot()) {
      paint();
      return;
    }
    const resolved = resolveSwitchStates(state.snapshots, state.draft, currentContext());
    const entry = resolved[id];
    if (!syncOneSwitchRowDom(id, entry)) {
      paint();
      return;
    }
    if (id === "turn_intent_bundle_enabled") {
      patchBundleStripPillInPlace(resolved);
    }
    if (id === "qq_pre_reply_reaction.semantics_mode") {
      syncSemanticsWarningInPlace(resolved);
    }
    patchPresetsAndBadgesInPlace(resolved);
    patchNoticeSlotInPlace();
  }

  function syncOneSubToggleDom(id) {
    const safeId = cssEscapeId(id);
    const btn = root?.querySelector?.(`[data-laya-sub-toggle="${safeId}"]`);
    if (!btn || btn.nodeType !== 1) return false;
    const sub = resolveCompanionSubValue(id);
    if (!sub.available) return false;
    const dirtyMark = sub.dirty ? " *" : "";
    const textWrap = btn.querySelector(".laya-hub-subtoggle-text");
    if (id === "runtime.post_reply_sticker_placement_mode") {
      btn.dataset.layaSubNext = sub.value === "natural_mixed" ? "after_text" : "natural_mixed";
      const label = sub.value === "natural_mixed" ? "自然混排" : "文字后补发";
      if (textWrap) textWrap.innerHTML = `插入位置：<b>${esc(label)}</b>${dirtyMark}`;
    } else if (id === "runtime.post_reply_sticker_context_borrow_enabled") {
      btn.dataset.layaSubNext = String(!sub.value);
      if (textWrap) textWrap.innerHTML = `群聊顺手偷图：<b>${sub.value ? "开启" : "关闭"}</b>${dirtyMark}`;
    } else if (id === "runtime.post_reply_sticker_aesthetic_gate_enabled") {
      btn.dataset.layaSubNext = String(!sub.value);
      if (textWrap) textWrap.innerHTML = `借用画风把关：<b>${sub.value ? "开启" : "关闭"}</b>${dirtyMark}`;
    } else if (id === "qq_pre_reply_reaction.enabled") {
      btn.dataset.layaSubNext = String(!sub.value);
      if (textWrap) textWrap.innerHTML = `回复前贴表情总开关：<b>${sub.value ? "开启" : "关闭"}</b>${dirtyMark}`;
    } else if (id === "qq_pre_reply_reaction.clear_after_reply") {
      btn.dataset.layaSubNext = String(!sub.value);
      if (textWrap) textWrap.innerHTML = `回复后撤回处理中表情：<b>${sub.value ? "开启" : "关闭"}</b>${dirtyMark}`;
    } else if (id === "qq_pre_reply_reaction.channel_scope") {
      btn.dataset.layaSubNext = sub.value === "all" ? "group_only" : "all";
      if (textWrap) textWrap.innerHTML = `适用渠道：<b>${esc(QQ_CHANNEL_SCOPE_LABELS[sub.value] || sub.value)}</b>${dirtyMark}`;
    } else if (id === "qq_pre_reply_reaction.turn_note_enabled") {
      btn.dataset.layaSubNext = String(!sub.value);
      if (textWrap) textWrap.innerHTML = `告知主模型已贴表情：<b>${sub.value ? "开启" : "关闭"}</b>${dirtyMark}`;
    } else if (id === "group_banter_fast_path.thinking_mode") {
      const idx = BANTER_THINKING_ORDER.indexOf(sub.value);
      btn.dataset.layaSubNext = BANTER_THINKING_ORDER[(idx + 1) % BANTER_THINKING_ORDER.length];
      if (textWrap) textWrap.innerHTML = `纯聊思考档位：<b>${esc(BANTER_THINKING_LABELS[sub.value] || sub.value)}</b>${dirtyMark}`;
    } else if (id === "group_wakeup_question_enabled") {
      btn.dataset.layaSubNext = String(!sub.value);
      if (textWrap) textWrap.innerHTML = `提问唤醒：<b>${sub.value ? "开启" : "关闭"}</b>${dirtyMark}`;
    } else if (id === "group_wakeup_image_enabled") {
      btn.dataset.layaSubNext = String(!sub.value);
      if (textWrap) textWrap.innerHTML = `图片唤醒：<b>${sub.value ? "开启" : "关闭"}</b>${dirtyMark}`;
    } else if (id === "group_wakeup_cold_group_enabled") {
      btn.dataset.layaSubNext = String(!sub.value);
      if (textWrap) textWrap.innerHTML = `冷群暖场唤醒：<b>${sub.value ? "开启" : "关闭"}</b>${dirtyMark}`;
    } else {
      btn.dataset.layaSubNext = String(!sub.value);
      btn.textContent = `${sub.value ? "已开启" : "去开启"}${dirtyMark}`;
    }
    return true;
  }

  function patchSubToggleInPlace(id) {
    if (!hasLiveDomRoot()) {
      paint();
      return;
    }
    if (!syncOneSubToggleDom(id)) {
      paint();
      return;
    }
    if (id === "qq_pre_reply_reaction.enabled") {
      syncSemanticsWarningInPlace();
    }
    syncDirtyBarInPlace();
    patchNoticeSlotInPlace();
  }

  function patchDiscardInPlace() {
    if (!hasLiveDomRoot()) {
      paint();
      return;
    }
    const ctx = currentContext();
    const resolved = resolveSwitchStates(state.snapshots, state.draft, ctx);
    const resolvedAdv = resolveAdvancedStates(state.snapshots, state.draft, ctx);
    for (const spec of ALL_SWITCHES) {
      if (resolved[spec.id]?.status === "available") syncOneSwitchRowDom(spec.id, resolved[spec.id]);
    }
    for (const id of Object.keys(COMPANION_SUB_SPECS)) {
      syncOneSubToggleDom(id);
    }
    for (const spec of ADVANCED_CONTROLS) {
      const entry = resolvedAdv[spec.id];
      if (!entry || entry.status !== "available") continue;
      const safeId = cssEscapeId(spec.id);
      const val = entry.value;
      const row = root.querySelector(`[data-laya-adv-field="${safeId}"]`);
      if (row) syncDirtyDotOnRow(row, false);
      const rangeInput = root.querySelector(`[data-laya-adv-range="${safeId}"]`);
      if (rangeInput) rangeInput.value = String(val);
      const numInput = root.querySelector(`[data-laya-adv-number="${safeId}"]`);
      if (numInput) numInput.value = String(val);
      const textInput = root.querySelector(`[data-laya-adv-text="${safeId}"]`);
      if (textInput) textInput.value = String(val ?? "");
      const boolInput = root.querySelector(`[data-laya-adv-bool="${safeId}"]`);
      if (boolInput && "checked" in boolInput) boolInput.checked = val === true;
      const boolLabel = root.querySelector(`[data-laya-adv-bool-label="${safeId}"]`);
      if (boolLabel) boolLabel.textContent = val === true ? "已开启" : "已关闭";
      const display = root.querySelector(`[data-laya-adv-display="${safeId}"]`);
      if (display) {
        const nextReadout = advancedReadoutText(spec, val);
        display.textContent = nextReadout;
        if ("hidden" in display) display.hidden = !nextReadout;
      }
    }
    syncAdvancedBadgesInPlace();
    syncSemanticsWarningInPlace(resolved);
    patchBundleStripPillInPlace(resolved);
    patchPresetsAndBadgesInPlace(resolved);
    patchModalSlotInPlace();
    patchNoticeSlotInPlace();
  }

  function hydrateLayaLucide(scope) {
    if (typeof window.lucide?.createIcons !== "function" || !scope?.querySelectorAll) return;
    const nodes = [...scope.querySelectorAll("[data-lucide]:not(svg)")];
    if (!nodes.length) return;
    window.lucide.createIcons({
      nodes,
      root: { querySelectorAll: sel => (sel === "[data-lucide]" ? nodes : []) },
      attrs: { "aria-hidden": "true" },
    });
  }

  function onClick(event) {
    const returnDismissBtn = event.target?.closest?.("[data-laya-return-dismiss]");
    if (returnDismissBtn) {
      clearPendingDualZoneNav();
      clearDualZoneNav();
      patchBreadcrumbSlotInPlace();
      const focusTarget = root?.querySelector?.("[data-laya-hub-heading], [data-laya-hub-master]:not([disabled]), [data-laya-hub-sandbox-open]:not([disabled])");
      focusTarget?.focus?.({ preventScroll: true });
      return;
    }
    const returnBackBtn = event.target?.closest?.("[data-laya-return-back]");
    if (returnBackBtn) {
      const ownDirty = isDirty();
      const anyGuardDirty = hasAnyDirtyGuard(ownDirty);
      if (anyGuardDirty) {
        stagePendingDualZoneNav({ op: "clear", approved: !ownDirty }, event);
      } else {
        clearPendingDualZoneNav();
        clearDualZoneNav();
      }
      return;
    }
    const dualJumpBtn = event.target?.closest?.("[data-laya-dual-jump]");
    if (dualJumpBtn) {
      const targetZone = dualJumpBtn.dataset?.layaDualJump || "models";
      const payload = {
        from: targetZone === "models" ? "hub" : "models",
        fromLabel: targetZone === "models" ? "Laya 控制中心" : "Laya 判断（引擎机房）",
        to: targetZone,
        focusSelector: dualJumpBtn.dataset?.layaDualFocus || "",
        openCollapsible: dualJumpBtn.dataset?.layaDualCollapsible || "",
        reason: dualJumpBtn.dataset?.layaDualReason || "",
      };
      const ownDirty = isDirty();
      const anyGuardDirty = hasAnyDirtyGuard(ownDirty);
      if (anyGuardDirty) {
        stagePendingDualZoneNav({ op: "jump", payload, approved: !ownDirty }, event);
      } else {
        clearPendingDualZoneNav();
        recordDualZoneJump(payload);
      }
      return;
    }
    clearPendingDualZoneNav();
    const presetUndoBtn = event.target?.closest?.("[data-preset-undo]");
    if (presetUndoBtn) {
      const undoScope = presetUndoBtn.dataset?.presetUndo || presetUndoBtn.getAttribute?.("data-preset-undo") || "laya";
      void window.CompanionPresetDiffUndo?.undoLast?.(undoScope);
      return;
    }
    const resetFieldBtn = event.target?.closest?.("[data-laya-hub-reset-field]");
    if (resetFieldBtn) {
      const field = resetFieldBtn.dataset?.layaHubResetField || "";
      if (field) void resetWindowOverrideFields([field]);
      return;
    }
    const resetAllWinBtn = event.target?.closest?.("[data-laya-hub-reset-all-window]");
    if (resetAllWinBtn) {
      const raw = resetAllWinBtn.dataset?.layaHubResetAllWindow || "";
      const fields = raw.split(",").map(s => s.trim()).filter(Boolean);
      if (fields.length) void resetWindowOverrideFields(fields);
      return;
    }
    const subToggleBtn = event.target?.closest?.("[data-laya-sub-toggle]");
    if (subToggleBtn && !state.busy) {
      const id = subToggleBtn.dataset?.layaSubToggle;
      const spec = COMPANION_SUB_SPECS[id];
      if (!spec) return;
      const rawNext = subToggleBtn.dataset?.layaSubNext;
      const parsed = spec.kind === "bool" ? rawNext === "true" : spec.normalize(rawNext);
      const cur = resolveCompanionSubValue(id);
      if (parsed === cur.savedValue) {
        delete state.draft[id];
      } else {
        state.draft[id] = parsed;
      }
      state.failedChanges = null;
      state.notice = "";
      state.bad = false;
      patchSubToggleInPlace(id);
      return;
    }
    const scrollRowBtn = event.target?.closest?.("[data-laya-scroll-row]");
    if (scrollRowBtn) {
      const rowId = scrollRowBtn.dataset?.layaScrollRow || "";
      const safeId = globalThis.CSS?.escape?.(rowId) || String(rowId).replace(/["\\]/g, "\\$&");
      const targetRow = root?.querySelector?.(`[data-laya-hub-row="${safeId}"]`);
      if (targetRow) focusAndHighlightTarget(targetRow, { block: "center" });
      return;
    }
    if (event.target?.closest?.("[data-laya-hub-preset-confirm]")) {
      void confirmPendingPreset();
      return;
    }
    if (event.target?.closest?.("[data-laya-hub-preset-cancel]")
      || event.target === root?.querySelector?.("[data-laya-hub-preset-modal]")) {
      closePresetModal({ restoreFocus: true });
      return;
    }
    if (event.target?.closest?.("[data-laya-hub-retry-failed]")) {
      void retryFailedChanges();
      return;
    }
    if (event.target?.closest?.("[data-laya-hub-sandbox-open]")) {
      openSandbox();
      return;
    }
    if (event.target?.closest?.("[data-laya-sandbox-close]")
      || event.target === root?.querySelector?.("[data-laya-sandbox-backdrop]")) {
      closeSandbox({ restoreFocus: true });
      return;
    }
    const chipBtn = event.target?.closest?.("[data-laya-sandbox-chip]");
    if (chipBtn) {
      state.sandbox.text = chipBtn.dataset.layaSandboxChip || "";
      if (chipBtn.dataset.layaSandboxChipScope) {
        state.sandbox.scopeKind = chipBtn.dataset.layaSandboxChipScope;
      }
      state.sandbox.error = "";
      patchSandboxInPlace();
      root?.querySelector?.("[data-laya-sandbox-input]")?.focus?.({ preventScroll: true });
      return;
    }
    const sandboxScopeBtn = event.target?.closest?.("[data-laya-sandbox-scope]");
    if (sandboxScopeBtn) {
      state.sandbox.scopeKind = sandboxScopeBtn.dataset.layaSandboxScope === "group" ? "group" : "private";
      patchSandboxInPlace();
      return;
    }
    if (event.target?.closest?.("[data-laya-sandbox-run]")) {
      void runSandboxDryRun();
      return;
    }
    if (event.target?.closest?.("[data-laya-sandbox-clear]")) {
      state.sandbox.text = "";
      state.sandbox.result = null;
      state.sandbox.error = "";
      state.sandbox.unsupported = false;
      patchSandboxInPlace();
      return;
    }
    const scopeModeBtn = event.target?.closest?.("[data-laya-hub-scope-mode]");
    if (scopeModeBtn) {
      void switchScopeWriteMode(scopeModeBtn.dataset.layaHubScopeMode);
      return;
    }
    const presetBtn = event.target?.closest?.("[data-laya-hub-preset]");
    if (presetBtn) {
      void requestPresetApply(presetBtn.dataset.layaHubPreset);
      return;
    }
    const switchBtn = event.target?.closest?.("[data-laya-hub-switch]");
    if (switchBtn && !state.busy) {
      const id = switchBtn.dataset.layaHubSwitch;
      const spec = SWITCH_BY_ID[id];
      if (!spec) return;
      const raw = switchBtn.dataset.layaHubValue;
      const parsed = spec.kind === "bool"
        ? raw === "true"
        : spec.kind === "talk_value"
          ? normalizeSwitchValue(spec, raw)
          : raw;
      const resolved = resolveSwitchStates(state.snapshots, {}, currentContext());
      const entry = resolved[id];
      if (switchBtn.dataset.layaHubUnready === "onnx" && entry?.savedValue !== "onnx") {
        state.bad = true;
        state.notice = "本机尚未安装或未配置本地 ONNX 语义防抖模型，已拦截无效切换；建议选择「复用 Laya」或先前往「Laya 判断（引擎机房）」就绪 ONNX 模型目录。";
        notifyToast(state.notice);
        patchNoticeSlotInPlace();
        return;
      }
      const savedValue = entry?.savedValue;
      if (parsed === savedValue) {
        delete state.draft[id];
      } else {
        state.draft[id] = parsed;
      }
      state.failedChanges = null;
      state.notice = "";
      state.bad = false;
      patchSwitchRowInPlace(id);
      return;
    }
    if (event.target?.closest?.("[data-laya-open-advanced]")) {
      openCollapsibleGroup("advanced_thresholds");
      const target = root?.querySelector?.('[data-laya-collapsible="advanced_thresholds"]');
      if (target) focusAndHighlightTarget(target, { block: "start" });
      return;
    }
    if (event.target?.closest?.("[data-laya-hub-save]")) {
      void saveDirtyDraft();
      return;
    }
    if (event.target?.closest?.("[data-laya-hub-discard]")) {
      discardDraft();
      return;
    }
    if (event.target?.closest?.("[data-laya-hub-breaker-reset]")) {
      void resetHubBreaker();
      return;
    }
    if (event.target?.closest?.("[data-laya-hub-refresh]")) {
      state.notice = "";
      state.bad = false;
      state.pendingPreset = null;
      window.CompanionCepSlotRenderer?.invalidateCache?.("laya_center");
      void loadAll({ preserveDraft: false });
    }
  }

  function syncDirtyBarInPlace() {
    if (!root) return;
    const count = dirtyIds().length;
    const bar = root.querySelector?.("[data-laya-hub-dirty-bar]");
    if (bar) bar.hidden = count === 0;
    const countEl = root.querySelector?.("[data-laya-hub-dirty-count]");
    if (countEl) countEl.textContent = String(count);
  }

  function applyAdvancedDraft(id, rawValue, { repaint = false, snapMin = true } = {}) {
    const spec = ADVANCED_BY_ID[id];
    if (!spec || state.busy) return;
    const resolvedAdv = resolveAdvancedStates(state.snapshots, {}, currentContext());
    const entry = resolvedAdv[id];
    if (!entry || entry.status !== "available") return;
    const nextVal = normalizeAdvancedValue(spec, rawValue, { snapMin });
    const persistedVal = normalizeAdvancedValue(spec, rawValue, { snapMin: true });
    if (persistedVal === entry.savedValue) {
      delete state.draft[id];
    } else {
      state.draft[id] = persistedVal;
    }
    state.failedChanges = null;
    state.notice = "";
    state.bad = false;
    if (repaint) {
      paint();
      return;
    }
    const safeId = globalThis.CSS?.escape?.(id) || String(id).replace(/["\\]/g, "\\$&");
    const display = root?.querySelector?.(`[data-laya-adv-display="${safeId}"]`);
    if (display) {
      const nextReadout = advancedReadoutText(spec, nextVal);
      display.textContent = nextReadout;
      if ("hidden" in display) display.hidden = !nextReadout;
    }
    const rangeInput = root?.querySelector?.(`[data-laya-adv-range="${safeId}"]`);
    if (rangeInput && String(rangeInput.value) !== String(nextVal)) rangeInput.value = String(nextVal);
    const numInput = root?.querySelector?.(`[data-laya-adv-number="${safeId}"]`);
    if (numInput && String(numInput.value) !== String(nextVal)) numInput.value = String(nextVal);
    const textInput = root?.querySelector?.(`[data-laya-adv-text="${safeId}"]`);
    if (textInput && (snapMin || String(textInput.value).length > (spec.maxLen || 512)) && String(textInput.value) !== String(nextVal)) {
      textInput.value = String(nextVal);
    }
    const boolInput = root?.querySelector?.(`[data-laya-adv-bool="${safeId}"]`);
    if (boolInput && "checked" in boolInput) boolInput.checked = nextVal === true;
    const boolLabel = root?.querySelector?.(`[data-laya-adv-bool-label="${safeId}"]`);
    if (boolLabel) boolLabel.textContent = nextVal === true ? "已开启" : "已关闭";
    const isDirtyNow = persistedVal !== entry.savedValue;
    const row = root?.querySelector?.(`[data-laya-adv-field="${safeId}"]`);
    row?.classList?.toggle?.("is-dirty", isDirtyNow);
    if (row && row.nodeType === 1) {
      const titleRow = row.querySelector?.(".laya-hub-row-title");
      if (titleRow) {
        let dot = titleRow.querySelector?.(".laya-hub-dirty-dot");
        if (isDirtyNow && !dot && typeof document !== "undefined") {
          dot = document.createElement("span");
          dot.className = "laya-hub-dirty-dot";
          dot.textContent = "待保存";
          const layerBadge = titleRow.querySelector?.(".laya-hub-layer-badge");
          if (layerBadge && layerBadge.nextSibling) titleRow.insertBefore(dot, layerBadge.nextSibling);
          else titleRow.appendChild(dot);
        } else if (!isDirtyNow && dot) {
          dot.remove();
        }
      }
    }
    syncAdvancedBadgesInPlace();
    syncDirtyBarInPlace();
    if (hasLiveDomRoot()) patchNoticeSlotInPlace();
  }

  function onInput(event) {
    clearPendingDualZoneNav();
    const sandboxInput = event.target?.closest?.("[data-laya-sandbox-input]");
    if (sandboxInput) {
      state.sandbox.text = sandboxInput.value ?? "";
      const runBtn = root?.querySelector?.("[data-laya-sandbox-run]");
      if (runBtn) runBtn.disabled = !state.sandbox.text.trim() || state.sandbox.running;
      return;
    }
    const advRange = event.target?.closest?.("[data-laya-adv-range]");
    if (advRange) {
      applyAdvancedDraft(advRange.dataset.layaAdvRange, advRange.value, { repaint: false });
      return;
    }
    const advNumber = event.target?.closest?.("[data-laya-adv-number]");
    if (advNumber && advNumber.value !== "") {
      applyAdvancedDraft(advNumber.dataset.layaAdvNumber, advNumber.value, { repaint: false, snapMin: false });
      return;
    }
    const advText = event.target?.closest?.("[data-laya-adv-text]");
    if (advText && !event.isComposing) {
      applyAdvancedDraft(advText.dataset.layaAdvText, advText.value, { repaint: false, snapMin: false });
      return;
    }
    const talkNumber = event.target?.closest?.("[data-laya-talk-number]");
    if (talkNumber && talkNumber.value !== "" && !state.busy) {
      const id = talkNumber.dataset.layaTalkNumber;
      const spec = SWITCH_BY_ID[id];
      if (!spec) return;
      const resolved = resolveSwitchStates(state.snapshots, {}, currentContext());
      const entry = resolved[id];
      if (!entry || entry.status !== "available") return;
      const nextVal = normalizeSwitchValue(spec, talkNumber.value);
      const isDirtyNow = Math.abs(nextVal - Number(entry.savedValue)) >= 1e-6;
      if (!isDirtyNow) {
        delete state.draft[id];
      } else {
        state.draft[id] = nextVal;
      }
      const safeId = cssEscapeId(id);
      const row = root?.querySelector?.(`[data-laya-hub-row="${safeId}"]`);
      if (row) syncDirtyDotOnRow(row, isDirtyNow);
      syncDirtyBarInPlace();
    }
  }

  function onChange(event) {
    clearPendingDualZoneNav();
    const master = event.target?.closest?.("[data-laya-hub-master]");
    if (master) {
      void toggleMasterLaya(Boolean(master.checked));
      return;
    }
    const compare = event.target?.closest?.("[data-laya-sandbox-compare]");
    if (compare) {
      state.sandbox.compareBundle = Boolean(compare.checked);
      return;
    }
    const talkNumber = event.target?.closest?.("[data-laya-talk-number]");
    if (talkNumber && !state.busy) {
      const id = talkNumber.dataset.layaTalkNumber;
      const spec = SWITCH_BY_ID[id];
      if (!spec) return;
      const resolved = resolveSwitchStates(state.snapshots, {}, currentContext());
      const entry = resolved[id];
      if (!entry || entry.status !== "available") return;
      const nextVal = normalizeSwitchValue(spec, talkNumber.value);
      const isDirtyNow = Math.abs(nextVal - Number(entry.savedValue)) >= 1e-6;
      if (!isDirtyNow) {
        delete state.draft[id];
      } else {
        state.draft[id] = nextVal;
      }
      state.failedChanges = null;
      state.notice = "";
      state.bad = false;
      patchSwitchRowInPlace(id);
      return;
    }
    const advRange = event.target?.closest?.("[data-laya-adv-range]");
    if (advRange) {
      applyAdvancedDraft(advRange.dataset.layaAdvRange, advRange.value, { repaint: false });
      return;
    }
    const advNumber = event.target?.closest?.("[data-laya-adv-number]");
    if (advNumber) {
      applyAdvancedDraft(advNumber.dataset.layaAdvNumber, advNumber.value, { repaint: false });
      return;
    }
    const advBool = event.target?.closest?.("[data-laya-adv-bool]");
    if (advBool) {
      applyAdvancedDraft(advBool.dataset.layaAdvBool, Boolean(advBool.checked), { repaint: false });
      return;
    }
    const advText = event.target?.closest?.("[data-laya-adv-text]");
    if (advText) {
      const advId = advText.dataset.layaAdvText;
      applyAdvancedDraft(advId, advText.value, { repaint: false });
      if (advId === "proactive_persona_judge_exempt_purposes") {
        const check = validateProactiveExemptPurposes(advText.value);
        if (!check.ok) {
          state.bad = true;
          state.notice = check.error;
          if (hasLiveDomRoot()) patchNoticeSlotInPlace();
        }
      }
    }
  }

  async function resetHubBreaker() {
    const snap = state.snapshots.laya;
    if (!snap?.route || state.busy) return;
    const currentGeneration = mountGeneration;
    state.busy = true;
    state.busyLabel = "正在手动重置 Laya 熔断器…";
    state.notice = "正在手动重置 Laya 熔断器…";
    state.bad = false;
    paint();
    try {
      await apiRequest("POST", snap.route + "/laya/breaker/reset", {});
      if (currentGeneration !== mountGeneration || !root) return;
      state.busy = false;
      state.busyLabel = "";
      state.notice = "已重置 Laya 熔断器，后续决策调用将立即恢复正常探测。";
      notifyToast("已重置 Laya 熔断器");
      await loadAll({ preserveDraft: true });
    } catch (error) {
      if (currentGeneration !== mountGeneration || !root) return;
      state.busy = false;
      state.busyLabel = "";
      state.bad = true;
      state.notice = translateReason(error?.message, "重置熔断失败，请稍后重试");
      paint();
    }
  }

  function normalizeCollapsibleKey(groupId) {
    const clean = String(groupId || "").trim();
    if (clean === "advanced_thresholds" || clean === "laya_advanced_thresholds") return "advanced_thresholds";
    if (clean === "bundle_subsystems" || clean === "laya_bundle_subsystems") return "bundle_subsystems";
    if (clean === "subscene_context" || clean === "laya_subscene_context") return "subscene_context";
    return "";
  }

  function openCollapsibleGroup(groupId) {
    const key = normalizeCollapsibleKey(groupId);
    if (!key) return false;
    state.collapsibleOpen = { ...(state.collapsibleOpen || {}), [key]: true };
    if (key === "subscene_context") {
      window.CompanionCollapsibleState?.setOpen?.("laya.hub.subscene_context", true);
    }
    const details = root?.querySelector?.(`[data-laya-collapsible="${key}"]`);
    if (details && !details.open) details.open = true;
    return true;
  }

  function onToggle(event) {
    const details = event?.target;
    const key = normalizeCollapsibleKey(details?.dataset?.layaCollapsible || details?.getAttribute?.("data-laya-collapsible"));
    if (!key) return;
    state.collapsibleOpen = { ...(state.collapsibleOpen || {}), [key]: Boolean(details.open) };
    if (key === "subscene_context") {
      window.CompanionCollapsibleState?.setOpen?.("laya.hub.subscene_context", Boolean(details.open));
    }
  }

  function trapOverlayFocus(event, container) {
    if (!container || typeof container.querySelectorAll !== "function") return;
    const focusables = Array.from(container.querySelectorAll(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )).filter(el => !el.hidden);
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    const active = typeof document !== "undefined" ? document.activeElement : null;
    if (event.shiftKey) {
      if (!active || active === first || !container.contains?.(active)) {
        event.preventDefault?.();
        last.focus?.({ preventScroll: true });
      }
    } else if (!active || active === last || !container.contains?.(active)) {
      event.preventDefault?.();
      first.focus?.({ preventScroll: true });
    }
  }

  function onKeydown(event) {
    if (!root) return;
    if (event.key === "Escape") {
      if (state.pendingPreset) {
        event.preventDefault?.();
        event.stopPropagation?.();
        closePresetModal({ restoreFocus: true });
        return;
      }
      if (state.sandbox.open) {
        event.preventDefault?.();
        event.stopPropagation?.();
        closeSandbox({ restoreFocus: true });
      }
      return;
    }
    if (event.key === "Tab") {
      if (state.pendingPreset) {
        trapOverlayFocus(event, root.querySelector?.("[data-laya-hub-preset-modal]"));
      } else if (state.sandbox.open) {
        trapOverlayFocus(event, root.querySelector?.("[data-laya-sandbox-drawer]"));
      }
    }
  }

  function onLayaUndoChanged(event) {
    if (!root) return;
    if (!event?.detail?.scope || event.detail.scope === "laya") {
      if (hasLiveDomRoot()) patchNoticeSlotInPlace();
      else paintWhenSlotIdle(mountGeneration, paint);
    }
  }

  function emitPipLayoutChange() {
    try {
      if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
        if (typeof CustomEvent === "function") {
          window.dispatchEvent(new CustomEvent("companion:pip-layout-change"));
        } else if (typeof Event === "function") {
          window.dispatchEvent(new Event("companion:pip-layout-change"));
        }
      }
    } catch {}
  }

  function onExternalConfigChanged(event) {
    if (!root?.isConnected || !state) return;
    const detail = event?.detail && typeof event.detail === "object" ? event.detail : {};
    if (detail.source === "laya-control-center") return;
    const relevant = !detail.domain
      || detail.domain === "laya"
      || detail.domain === "group_participation"
      || detail.group === "conversation.presentation"
      || detail.group === "group_participation"
      || detail.group === "conversation.group_participation";
    if (!relevant || isDirty() || state.loading || state.busy) return;
    paintWhenSlotIdle(mountGeneration, () => {
      if (!isDirty() && !state?.loading && !state?.busy) {
        void loadAll({ preserveDraft: false });
      }
    });
  }

  function mount(node, options = {}) {
    if (!node) return;
    const sameNode = root === node;
    const nextScope = typeof options.scopeKind === "string" ? options.scopeKind : "";
    const nextHarassment = typeof options.harassmentApi === "string" ? options.harassmentApi : "";
    const endpointsNow = resolveEndpoints();
    const nextTargetId = typeof options.targetId === "string"
      ? options.targetId
      : String(endpointsNow.selection?.target_id || "");
    const nextRoleId = typeof options.roleId === "string"
      ? options.roleId
      : String(endpointsNow.selection?.role_id || "");
    if (!sameNode) {
      unmount();
      root = node;
      state = createInitialState({ ...options, targetId: nextTargetId, roleId: nextRoleId });
      root.addEventListener?.("click", onClick);
      root.addEventListener?.("input", onInput);
      root.addEventListener?.("change", onChange);
      root.addEventListener?.("toggle", onToggle, true);
      if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
        document.addEventListener("keydown", onKeydown);
      } else {
        root.addEventListener?.("keydown", onKeydown);
      }
      window.addEventListener?.("companion:preset-undo-changed", onLayaUndoChanged);
      window.addEventListener?.("companion:config-changed", onExternalConfigChanged);
      guardUnregister = window.CompanionPageGuards?.register?.(
        "laya-control-center",
        "Laya 决策控制中心",
        isDirty,
        {
          fields: guardFieldLabels,
          save: saveBeforeLeave,
          discard: discardBeforeLeave,
        }
      ) || null;
      paint();
      emitPipLayoutChange();
      void loadAll();
      return;
    }
    const scopeChanged = state.scopeKind !== nextScope
      || state.harassmentApi !== nextHarassment
      || state.targetId !== nextTargetId
      || state.roleId !== nextRoleId;
    state.scopeKind = nextScope;
    state.harassmentApi = nextHarassment;
    state.targetId = nextTargetId;
    state.roleId = nextRoleId;
    if (typeof options.onSaved === "function") state.onSaved = options.onSaved;
    if (scopeChanged) {
      window.CompanionPresetDiffUndo?.clearUndo?.("laya");
      void loadAll({ preserveDraft: false });
      emitPipLayoutChange();
    } else if (options.refreshOnReenter && !isDirty()) {
      void loadAll({ preserveDraft: false });
    } else if (hasLiveDomRoot()) {
      patchBreadcrumbSlotInPlace();
      const cepLayaHost = root.querySelector?.('[data-cep-contrib-slot="laya_center"]');
      if (cepLayaHost && typeof window.CompanionCepSlotRenderer?.mountSlot === "function") {
        void window.CompanionCepSlotRenderer.mountSlot(cepLayaHost, "laya_center", {
          api: cepLayaSlotApi,
          onToast: msg => {
            if (typeof window.CompanionToast === "function") {
              notifyToast(msg);
              return true;
            }
            return false;
          },
        });
      }
      consumeDualZoneFocus();
    } else {
      paint();
    }
  }

  function unmount() {
    if (pendingDualZoneNav) {
      const pending = pendingDualZoneNav;
      clearPendingDualZoneNav();
      if (pending.approved) {
        if (pending.op === "clear") clearDualZoneNav();
        else if (pending.op === "jump") recordDualZoneJump(pending.payload);
      } else if (root && readDualZoneNav("hub")) {
        clearDualZoneNav();
      }
    } else {
      clearPendingDualZoneNav();
      if (root && readDualZoneNav("hub")) {
        clearDualZoneNav();
      }
    }
    mountGeneration += 1;
    loadTicket += 1;
    cancelDeferredSlotPaint?.();
    cancelDeferredSlotPaint = null;
    modalReturnSelector = "";
    sandboxReturnSelector = "";
    if (guardUnregister) {
      try { guardUnregister(); } catch {}
      guardUnregister = null;
    }
    if (typeof document !== "undefined" && typeof document.removeEventListener === "function") {
      document.removeEventListener("keydown", onKeydown);
    }
    if (root) {
      window.CompanionCepSlotRenderer?.unmountSlot?.(root.querySelector?.('[data-cep-contrib-slot="laya_center"]'));
      root.removeEventListener?.("click", onClick);
      root.removeEventListener?.("input", onInput);
      root.removeEventListener?.("change", onChange);
      root.removeEventListener?.("toggle", onToggle, true);
      root.removeEventListener?.("keydown", onKeydown);
    }
    window.removeEventListener?.("companion:preset-undo-changed", onLayaUndoChanged);
    window.removeEventListener?.("companion:config-changed", onExternalConfigChanged);
    window.CompanionPresetDiffUndo?.clearUndo?.("laya");
    root = null;
    state = createInitialState();
    emitPipLayoutChange();
  }

  function guardSearchEntries() {
    return [
      {
        group: "decision.harassment",
        groupTitle: "决策 · 防骚扰",
        section: "detect",
        sectionTitle: "防骚扰守卫",
        field: "enabled",
        label: "启用防骚扰守卫（私聊入站拦截总开关）",
        help: "开启私聊防骚扰总闸，综合强弱关键词、正则、行为频率与可选 Laya 边界语义分诊保护私聊体验。",
        aliases: ["防骚扰", "防骚扰总开关", "骚扰拦截", "拉黑防骚扰", "私聊防骚扰", "harassment"],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "guard",
          decisionView: "guard",
          root: "#decisionWorkspace",
          selector: '[data-guard-field="enabled"], #decision-panel-guard, #decisionWorkspace',
          scopeRequirement: "private",
          scopeHint: "防骚扰守卫仅对私聊窗口生效；请先切换到私聊窗口后编辑。",
        },
      },
      {
        group: "decision.harassment",
        groupTitle: "决策 · 防骚扰",
        section: "detect",
        sectionTitle: "防骚扰边界语义分诊",
        field: "judge_enabled",
        label: "防骚扰边界语义分诊（Laya / JEV）",
        help: "私聊入站四类边界分诊（友好玩笑不误拦，越界试探与明确骚扰按阶梯处置）。",
        aliases: [
          "防骚扰", "防骚扰语义判断", "防骚扰边界语义分诊", "骚扰分诊", "边界语义分诊",
          "judge_enabled", "laya", "jev", "决策模型", "Laya 防骚扰",
        ],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "guard",
          decisionView: "guard",
          root: "#decisionWorkspace",
          guardTab: "detect",
          targetField: "judge_enabled",
          selector: '[data-guard-field="judge_enabled"], [data-search-key="judge_enabled"], [data-laya-hub-row="judge_enabled"], #decision-panel-guard, #decisionWorkspace',
          scopeRequirement: "private",
          scopeHint: "防骚扰设置由所有私聊共用，请切换到私聊窗口后编辑。",
        },
      },
      {
        group: "decision.harassment",
        groupTitle: "决策 · 防骚扰",
        section: "detect",
        sectionTitle: "防骚扰边界语义分诊",
        field: "judge_threshold",
        label: "防骚扰判定灵敏度（语义分诊置信阈值）",
        help: "Laya 边界语义分诊触发拦截的最低置信度（0.05–0.99，默认 0.70）；数值越低越敏感，越高越保守。",
        aliases: [
          "防骚扰", "骚扰阈值", "防骚扰阈值", "防骚扰判定灵敏度", "边界分诊阈值",
          "语义分诊阈值", "judge_threshold", "harassment.judge_threshold",
          "laya", "jev", "决策模型",
        ],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "guard",
          decisionView: "guard",
          root: "#decisionWorkspace",
          guardTab: "detect",
          targetField: "judge_threshold",
          selector: '[data-guard-field="judge_threshold"], [data-search-key="harassment.judge_threshold"], [data-laya-adv-field="harassment.judge_threshold"], #decision-panel-guard, #decisionWorkspace',
          scopeRequirement: "private",
          scopeHint: "防骚扰设置由所有私聊共用，请切换到私聊窗口后编辑。",
        },
      },
    ];
  }

  function searchEntries() {
    const counts = summaryCounts();
    const dedicatedSwitchIds = new Set(["multimodal_gate_engine"]);
    const switchEntries = ALL_SWITCHES
      .filter(spec => !dedicatedSwitchIds.has(spec.id))
      .map(spec => ({
        group: "decision.laya",
        groupTitle: "决策 · Laya 控制中心",
        section: "laya",
        sectionTitle: "模块决策开关",
        field: spec.id,
        ...(spec.id === "turn_intent_bundle_enabled" ? { path: "laya.turn_intent_bundle_enabled" } : {}),
        label: `${spec.title}（Laya 控制中心）`,
        help: spec.description,
        aliases: [
          spec.title,
          spec.id,
          spec.field,
          ...(spec.codeLabel ? [spec.codeLabel] : []),
          ...(spec.id === "judge_enabled" ? ["防骚扰", "防骚扰语义判断", "防骚扰边界语义分诊", "骚扰分诊", "边界语义分诊", "Laya 防骚扰"] : []),
          ...(spec.id === "group_repeat_decision_engine" ? ["触发决策方式", "复读决策方式", "群复读触发决策方式", "群复读判定引擎"] : []),
          ...(spec.id === "group_voluntary_silence_enabled" ? ["群聊主动沉默", "群聊旁听沉默", "voluntary_silence"] : []),
          ...(spec.id === "enable_llm_proactive_persona_judge" ? ["主动开口自评", "主动联系自检", "人设自评", "proactive_persona_judge"] : []),
          ...(spec.id === "busy_reply_gate_enabled" ? ["忙碌状态防打扰", "忙碌门控", "busy_gate", "busy_reply_gate"] : []),
          ...(spec.id === "group_talk_value" ? ["talk_value", "自然看群", "群聊活跃度", "旁听活跃度"] : []),
          ...(spec.id === "runtime.post_reply_sticker_enabled" ? ["回复后表情", "表情补片", "顺手配表情", "post_reply_sticker_enabled"] : []),
          ...(spec.id === "qq_pre_reply_reaction.semantics_mode" ? ["贴表情语义模式", "processing_ack", "emotional_keep"] : []),
          ...(spec.id === "poke.context_reply_enabled" ? ["拍一拍上下文接话", "戳一戳接话", "poke_context_gate"] : []),
          "laya",
          "jev",
          "决策模型",
        ],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: `[data-search-key="${spec.id}"], [data-laya-hub-row="${spec.id}"], #layaControlCenter`,
        },
      }));

    const companionSubSearchEntries = [
      {
        field: "group_wakeup_question_enabled",
        label: "群聊非点名提问语义唤醒（Laya 控制中心）",
        help: "开启后群内非点名提问可进入 Laya 唤醒复核。",
        aliases: ["提问唤醒", "非点名提问唤醒", "group_wakeup_question_enabled"],
      },
      {
        field: "group_wakeup_image_enabled",
        label: "群聊发图语境语义唤醒（Laya 控制中心）",
        help: "开启后群内发图可结合语境进入 Laya 唤醒复核。",
        aliases: ["图片唤醒", "群发图唤醒", "group_wakeup_image_enabled"],
      },
      {
        field: "group_wakeup_cold_group_enabled",
        label: "冷清群聊暖场语义唤醒（Laya 控制中心）",
        help: "开启后冷清群聊在合适时机更积极参与暖场复核。",
        aliases: ["冷群暖场唤醒", "冷群唤醒", "group_wakeup_cold_group_enabled"],
      },
      {
        field: "enable_group_nsfw_private_fallback",
        label: "启用群聊成图审核（Laya 控制中心）",
        help: "群聊成图审核总开关：关闭时跳过审核并按原流程发送群图；开启后仅安全图片留在群内，敏感图则移除并按需转私聊投递。",
        aliases: ["启用群聊成图审核", "群聊成图审核", "成图审核总开关", "敏感图审核", "敏感图转私聊", "enable_group_nsfw_private_fallback"],
      },
      {
        field: "qq_pre_reply_reaction.channel_scope",
        label: "回复前气泡贴表情适用渠道（Laya 控制中心）",
        help: "切换回复前贴表情适用于仅群聊或群聊与私聊通用。",
        aliases: ["贴表情适用渠道", "气泡表情渠道", "channel_scope", "qq_pre_reply_reaction.channel_scope"],
      },
      {
        field: "qq_pre_reply_reaction.turn_note_enabled",
        label: "回复前贴表情后告知主模型（Laya 控制中心）",
        help: "贴上情感气泡表情后在用户尾注里告知主模型，避免重复表达且不破坏缓存。",
        aliases: ["告知主模型已贴表情", "贴表情回传提示", "turn_note_enabled", "qq_pre_reply_reaction.turn_note_enabled"],
      },
      {
        field: "runtime.post_reply_sticker_inline_after_text",
        label: "回复后表情独立延迟纯图气泡 / 同气泡发送（Laya 控制中心）",
        help: "默认关闭：自有表情包在文字发出后延迟 2.0–5.5 秒作为独立纯图气泡补发；开启则附在文字气泡末尾同发。",
        aliases: ["独立延迟表情包", "纯图气泡", "表情延迟发", "同气泡发表情", "post_reply_sticker_inline_after_text", "runtime.post_reply_sticker_inline_after_text"],
      },
    ].map(item => ({
      group: "decision.laya",
      groupTitle: "决策 · Laya 控制中心",
      section: "laya",
      sectionTitle: "模块子开关",
      field: item.field,
      label: item.label,
      help: item.help,
      aliases: [...item.aliases, "laya", "jev", "决策模型"],
      location: {
        next: "manage",
        tab: "decision",
        subtab: "laya",
        decisionView: "laya",
        root: "#layaControlCenter",
        selector: `[data-search-key="${item.field}"], #layaControlCenter`,
      },
    }));

    const dedicatedAdvIds = new Set(["harassment.judge_threshold", "followup_confidence_threshold"]);
    const extraAdvancedEntries = ADVANCED_CONTROLS
      .filter(spec => spec.source !== "laya_decision_field" && !dedicatedAdvIds.has(spec.id))
      .map(spec => ({
        group: "decision.laya",
        groupTitle: "决策 · Laya 控制中心",
        section: "laya",
        sectionTitle: "进阶阈值与分类维度",
        field: spec.id,
        ...(spec.source === "laya" && spec.id.startsWith("laya.") ? { path: spec.id } : {}),
        label: `${spec.title}（Laya 进阶阈值）`,
        help: spec.description,
        aliases: [
          spec.title,
          spec.id,
          spec.field,
          "进阶阈值",
          "laya",
          "jev",
          "决策模型",
        ],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: spec.section === "laya_subscene_context"
            ? `[data-search-key="${spec.id}"], [data-laya-adv-field="${spec.id}"], [data-laya-collapsible="subscene_context"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter`
            : `[data-search-key="${spec.id}"], [data-laya-adv-field="${spec.id}"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter`,
        },
      }));

    return [
      {
        group: "decision.laya",
        groupTitle: "决策",
        section: "laya",
        sectionTitle: "Laya 决策控制中心",
        field: "laya_control_center",
        label: "Laya 决策控制中心（统一管理全部模块开关、进阶阈值与一键预设）",
        help: `一屏查看与切换全部 ${counts.switches} 项 Laya / JEV 模块决策引擎、一键全局预设、${counts.advancedControls} 项进阶阈值维度，以及 ${counts.autoGates} 项内置联动门控与 ${counts.bundleSubsystems} 类意图包下游联动（覆盖 ${counts.intentHeads} 个语义判断维度）。`,
        aliases: [
          "Laya 控制中心", "Laya 决策控制中心", "控制中心", "决策中心", "决策控制中心",
          "统一配置", "Laya 统一配置", "JEV 控制中心", "一键预设", "laya", "jev", "决策模型",
          "单次意图汇总加速", "turn_intent_bundle_enabled",
        ],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: ".laya-hub-presets, #layaControlCenter",
        },
      },
      {
        group: "decision.laya",
        groupTitle: "决策",
        section: "laya",
        sectionTitle: "Laya 决策控制中心",
        field: "laya_health_pulse_and_sandbox",
        label: "Laya 近 24h 健康脉搏与「试测一句话」无副作用沙盒",
        help: "查看近 24 小时 P50/P95 延迟、成功率、熔断器状态与 Top 模块占比，并用真实语料零副作用试测 Laya 决策裁决（含私聊接话判断）。",
        aliases: ["试测一句话", "Laya 沙盒", "决策沙盒", "健康脉搏", "24h 健康脉搏", "Laya 健康脉搏", "无副作用试测", "laya", "jev", "决策模型"],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: "[data-laya-hub-pulse], [data-laya-hub-sandbox-open], #layaControlCenter",
        },
      },
      {
        group: "decision.laya",
        groupTitle: "决策",
        section: "laya",
        sectionTitle: "Laya 决策控制中心",
        field: "memory_companion_laya",
        label: "记忆伴侣（我会牢牢记住你）Laya 联动状态",
        help: "只读查看记忆伴侣的回忆检索与摘要筛选模式、等待上限、新记忆入库把关方式与单轮回忆凭证校验状态。",
        aliases: [
          "记忆插件 Laya 联动", "记忆伴侣", "recall_gate.mode", "recall_gate.timeout_seconds",
          "memory_capture.write_gate_engine", "enable_p5_b1_recall_gate", "summary_worthiness_gate",
          "laya", "jev", "决策模型",
        ],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: '[data-search-key="memory_companion_laya"], [data-laya-mc-card], #layaControlCenter',
        },
      },
      {
        group: "decision.laya",
        groupTitle: "决策",
        section: "laya",
        sectionTitle: "Laya 决策控制中心",
        field: "laya_advanced_thresholds",
        label: "Laya 进阶阈值与分类维度（上下文 / 补话 / 表情补片 / 防骚扰 / 审图 / 7 维分类）",
        help: "折叠抽屉集中调节决策上下文条数、语义补话等待、表情补片阈值、防骚扰与审图门槛、主动自评参数、私聊接话 3 参数与 7 维核心分类开关。",
        aliases: ["进阶阈值", "分类维度", "进阶阈值与分类维度", "Laya 阈值", "JEV 阈值", "决策维度", "laya", "jev", "决策模型"],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: '[data-laya-collapsible="advanced_thresholds"], #layaControlCenter',
        },
      },
      ...switchEntries,
      ...companionSubSearchEntries,
      ...(window.CompanionDecisionPage?.guardSearchEntries ? [] : guardSearchEntries()),
      {
        group: "decision.laya",
        groupTitle: "决策 · Laya 控制中心",
        section: "laya",
        sectionTitle: "进阶阈值与分类维度",
        field: "followup_confidence_threshold",
        path: "laya.followup_confidence_threshold",
        label: "群聊连续接话置信阈值（Laya 控制中心）",
        help: "0–100% 约束非点名群聊续接时的 Laya 行动概率门槛，低于此值时自动改为旁听。",
        aliases: ["群聊连续接话置信阈值", "连续接话阈值", "续接阈值", "followup_confidence_threshold", "laya.followup_confidence_threshold", "laya", "jev", "决策模型"],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: '[data-search-key="followup_confidence_threshold"], [data-laya-adv-field="followup_confidence_threshold"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter',
        },
      },
      ...companionSubSearchEntries,
      ...extraAdvancedEntries,
      ...DECISION_FIELD_SPECS.map(dim => ({
        group: "decision.laya",
        groupTitle: "决策 · Laya 控制中心",
        section: "laya",
        sectionTitle: "核心 7 维分类开关",
        field: `decision_fields.${dim.key}`,
        path: `laya.decision_fields.${dim.key}`,
        label: `Laya 核心分类维度 · ${dim.label}`,
        help: `${dim.hint}（可在「Laya 控制中心 → 进阶阈值与分类维度」快速开关）。`,
        aliases: [
          dim.label,
          dim.key,
          `decision_fields.${dim.key}`,
          "decision_fields",
          "核心分类维度",
          "Laya 分类开关",
          "laya",
          "jev",
          "决策模型",
        ],
        location: {
          next: "manage",
          tab: "decision",
          subtab: "laya",
          decisionView: "laya",
          root: "#layaControlCenter",
          selector: `[data-search-key="decision_fields.${dim.key}"], [data-laya-adv-field="decision_fields.${dim.key}"], [data-laya-collapsible="advanced_thresholds"], #layaControlCenter`,
        },
      })),
    ];
  }

  window.CompanionSearchRegistry?.register?.("laya.control_center", searchEntries);

  return {
    mount,
    unmount,
    refresh: () => loadAll({ preserveDraft: false }),
    isDirty,
    sourceLabel,
    jumpBannerMarkup,
    summaryCounts,
    openCollapsibleGroup,
    recordDualZoneJump,
    readDualZoneNav,
    clearDualZoneNav,
    hasAnyDirtyGuard,
    attachDualNavCancelWatchers,
    searchEntries,
    guardSearchEntries,
    _helpers: {
      PRESETS,
      SWITCH_GROUPS,
      ALL_SWITCHES,
      COMPANION_SUB_SPECS,
      ADVANCED_CONTROLS,
      DECISION_FIELD_SPECS,
      AUTO_PIGGYBACK_GATES,
      TURN_INTENT_SUBSYSTEMS,
      PICKER_OPTIONS_LEGACY,
      PICKER_OPTIONS_HYBRID,
      QQ_SEMANTICS_OPTIONS,
      GROUP_TALK_VALUE_OPTIONS,
      GROUP_REPEAT_ENGINE_OPTIONS,
      LAYA_SOURCE_LABELS,
      VERDICT_LABELS,
      STATUS_LABELS,
      SANDBOX_EXAMPLES,
      supportsHybridQqPicker,
      isProcessingAckSemantics,
      normalizeSwitchValue,
      normalizeAdvancedValue,
      formatAdvancedValue,
      presetTargetForEntry,
      collectWindowOverrideFields,
      intentHeadCountFromSnapshots,
      resolveSwitchLayer,
      resolveParentWarning,
      resolveSwitchStates,
      resolveAdvancedStates,
      detectActivePreset,
      computePresetDiff,
      summarizeLayerChanges,
      buildAutoGatesState,
      layaSummaryMeta,
      summaryCounts,
      sourceLabel,
      translateReason,
      translateStatus,
      translateVerdict,
      translateSandboxSummary,
      routeMissing,
      readDualZoneNav,
      recordDualZoneJump,
      clearDualZoneNav,
    },
  };
})();
