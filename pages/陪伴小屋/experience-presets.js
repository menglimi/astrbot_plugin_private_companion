/* 陪伴小屋体验预设。配置项、作用范围和关联控件由同一份声明生成。 */
"use strict";
window.CompanionExperiencePresets = (() => {
  const esc = v => String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

  const EXPERIENCE_VERSION = 4;
  const REPLY = "conversation.presentation";
  const GROUP_PART = "conversation.group_participation";
  const CONTACT = "proactive.contact";
  const STATE = "role.state";
  const LIFE = "life";
  const EXPRESSION = "expression.learning";
  const AFFECT = "relationship.affect";
  const LAYA_CFG = "laya";
  const BUDGET = "host.group_tool_budget";
  const LAYA = "host.laya_runtime";
  const MODEL_RT = "host.model_runtime";
  const COMPACTION_SWITCHES = [
    "kv_history_compaction_enabled", "kv_history_compaction_private_enabled", "kv_history_compaction_group_enabled",
  ];
  const POKE = "host.poke";
  const QQ_PRE = "host.qq_pre_reply_reaction";
  const QQ_REACT = "host.qq_emoji_react";
  const SEMANTIC = "semantic";
  const HOST_GROUPS = new Set([BUDGET, LAYA, MODEL_RT, POKE, QQ_PRE, QQ_REACT]);

  const TALK_VALUE_OPTIONS = Object.freeze([
    { value: 0.15, label: "安静 0.15" },
    { value: 0.3, label: "自然 0.30（推荐）" },
    { value: 0.35, label: "适中 0.35" },
    { value: 0.6, label: "活跃 0.60" },
  ]);
  const STREAMING_POLICY_OPTIONS = Object.freeze([
    { value: "inherit", label: "跟随主配置（推荐 · 保持流式）" },
    { value: "on", label: "强制流式保活" },
    { value: "off", label: "关闭流式（可选非流式）" },
  ]);
  const PART_GAP_MODE_OPTIONS = Object.freeze([
    { value: "fixed", label: "固定间隔（配合 0ms 即零停顿）" },
    { value: "random", label: "随机自然停顿" },
    { value: "log", label: "按字数长短调节" },
  ]);
  const PART_GAP_MS_OPTIONS = Object.freeze([
    { value: 0, label: "0ms（按模型输出速度零停顿）" },
    { value: 500, label: "500ms（轻快停顿）" },
    { value: 900, label: "900ms（经典停顿）" },
  ]);
  const SUPER_POKE_TRIGGER_OPTIONS = Object.freeze([
    { value: "laya_semantic", label: "Laya 语义识别（推荐）" },
    { value: "hybrid", label: "语义 + 概率混合" },
    { value: "probability", label: "仅固定概率" },
  ]);
  const TOOL_MAX_TIMES_OPTIONS = Object.freeze([
    { value: 0, label: "自然不限（推荐 · 随聊天气氛）" },
    { value: 5, label: "最多 5 连戳" },
    { value: 10, label: "最多 10 连戳" },
    { value: 20, label: "最多 20 连戳" },
  ]);
  const INTERJECT_DAILY_OPTIONS = Object.freeze([
    { value: 2, label: "保守 2 次/天（旧默认）" },
    { value: 4, label: "适中 4 次/天" },
    { value: 6, label: "自然 6 次/天（推荐）" },
    { value: 10, label: "傲娇克制 10 次/天（软上限）" },
    { value: 18, label: "自然群友 18 次/天" },
    { value: 32, label: "活跃接梗 32 次/天" },
  ]);
  const INTERJECT_INTERVAL_OPTIONS = Object.freeze([
    { value: 180, label: "180 分钟（旧默认）" },
    { value: 60, label: "60 分钟（温和）" },
    { value: 45, label: "45 分钟（推荐）" },
    { value: 18, label: "18 分钟（傲娇克制基准）" },
    { value: 20, label: "20 分钟（活跃群）" },
    { value: 8, label: "8 分钟（高频热群）" },
  ]);
  const INTERJECT_STYLE_PRESET_OPTIONS = Object.freeze([
    { value: "tsundere_restrained", label: "傲娇高冷克制档（推荐 · ~10次/天 · 18分钟动态衰减）" },
    { value: "natural_peer", label: "自然群友档（~18次/天 · 8分钟动态衰减）" },
    { value: "lively_peer", label: "活跃接梗档（~32次/天 · 3分钟动态衰减）" },
    { value: "classic", label: "经典静态（旧默认）" },
    { value: "custom", label: "自定义（按自由参数生效）" },
  ]);
  const INFLIGHT_BURST_WINDOW_OPTIONS = Object.freeze([
    { value: 6, label: "6 秒（快速收口）" },
    { value: 10, label: "10 秒（推荐）" },
    { value: 15, label: "15 秒（宽容思考）" },
    { value: 25, label: "25 秒（慢打字）" },
    { value: 45, label: "45 秒（超长补图）" },
  ]);
  const REPLY_NOW_THRESHOLD_OPTIONS = Object.freeze([
    { value: 0.45, label: "0.45（较积极）" },
    { value: 0.58, label: "0.58（均衡标准）" },
    { value: 0.62, label: "0.62（傲娇克制推荐）" },
    { value: 0.72, label: "0.72（高度克制）" },
  ]);
  const REACTION_STYLE_OPTIONS = Object.freeze([
    { value: "natural", label: "自然互动（推荐）" },
    { value: "reserved", label: "克制内敛" },
    { value: "lively", label: "活泼热络" },
    { value: "off", label: "关闭（经典默认）" },
  ]);
  const REPEAT_INTERRUPT_MODE_OPTIONS = Object.freeze([
    { value: "hybrid", label: "混合模式（推荐 · 人设即兴 + 预热池零延迟兜底）" },
    { value: "llm", label: "人设即兴（纯按当前刷屏语境现场发挥）" },
    { value: "pool", label: "多句轮换（零消耗 · 自定义台词去重轮播）" },
  ]);
  const REPEAT_DECISION_ENGINE_OPTIONS = Object.freeze([
    { value: "auto_jev", label: "自动优先 Laya（推荐 · 离线平滑回退概率）" },
    { value: "laya_only", label: "仅 Laya 语义（纯语义克制触发）" },
    { value: "probability", label: "固定概率（经典旧默认）" },
  ]);
  const REPEAT_LAYA_CONFIDENCE_OPTIONS = Object.freeze([
    { value: 0.50, label: "0.50（偏活跃）" },
    { value: 0.60, label: "0.60（推荐均衡）" },
    { value: 0.70, label: "0.70（偏克制）" },
    { value: 0.80, label: "0.80（高度克制）" },
  ]);
  const REPEAT_COOLDOWN_OPTIONS = Object.freeze([
    { value: 0, label: "0 分钟（不限冷却）" },
    { value: 3, label: "3 分钟（活跃群）" },
    { value: 5, label: "5 分钟（推荐）" },
    { value: 10, label: "10 分钟（温和）" },
    { value: 15, label: "15 分钟（克制）" },
  ]);
  const STICKER_PLACEMENT_OPTIONS = Object.freeze([
    { value: "natural_mixed", label: "自然混排（推荐）" },
    { value: "after_text", label: "文字后补发" },
  ]);
  const QQ_PICKER_OPTIONS = Object.freeze([
    { value: "auto_jev", label: "自动优先 Laya（推荐）" },
    { value: "hybrid", label: "语义混合" },
    { value: "embedding", label: "向量匹配" },
    { value: "static", label: "固定表情" },
  ]);
  const QQ_SEMANTICS_OPTIONS = Object.freeze([
    { value: "auto", label: "双轨自动（推荐）" },
    { value: "emotional_keep", label: "情绪贴表情保留" },
    { value: "processing_ack", label: "思考中回执" },
  ]);
  const FOLLOWUP_THRESHOLD_OPTIONS = Object.freeze([
    { value: 0, label: "0%（关闭门槛）" },
    { value: 45, label: "45%（推荐）" },
    { value: 55, label: "55%（偏稳健）" },
  ]);
  const FOREGROUND_CONCURRENCY_OPTIONS = Object.freeze([
    { value: 4, label: "4 槽（轻量）" },
    { value: 8, label: "8 槽（推荐）" },
    { value: 16, label: "16 槽（高并发）" },
  ]);
  const ACTIVE_IMAGE_EDGE_OPTIONS = Object.freeze([
    { value: 640, label: "640px（均衡推荐）" },
    { value: 1024, label: "1024px（高清细节）" },
  ]);
  const BANTER_THINKING_OPTIONS = Object.freeze([
    { value: "low", label: "低思考（推荐）" },
    { value: "inherit", label: "沿用主模型默认" },
    { value: "minimal", label: "极简思考（更快）" },
    { value: "off", label: "关闭思考（纯直出）" },
  ]);
  const COMPACTION_MODE_OPTIONS = Object.freeze([
    { value: "warm_llm", label: "后台生成陪伴摘要（推荐）" },
    { value: "extractive", label: "零成本原文摘录" },
  ]);
  const COMPACTION_TRIGGER_OPTIONS = Object.freeze([
    { value: 0.75, label: "75% 模型上限（推荐 · 自动跟随 1M/128K）" },
    { value: 0.85, label: "85% 模型上限（保留更长原文）" },
  ]);
  const EXPR_POOL_LIMIT_OPTIONS = Object.freeze([
    { value: 120, label: "120 条（轻量）" },
    { value: 200, label: "200 条（推荐）" },
    { value: 320, label: "320 条（大容量）" },
  ]);
  const CROSS_PLATFORM_QUIET_SCOPE_OPTIONS = Object.freeze([
    { value: "linked_only", label: "仅已关联同人账号（推荐 · 多用户安全）" },
    { value: "off", label: "关闭跨平台防打扰" },
  ]);
  const CROSS_PLATFORM_QUIET_SECONDS_OPTIONS = Object.freeze([
    { value: 0, label: "0 秒（跟随对话后等候）" },
    { value: 900, label: "900 秒（15 分钟）" },
    { value: 1800, label: "1800 秒（30 分钟 · 推荐）" },
    { value: 3600, label: "3600 秒（1 小时）" },
  ]);
  const COMPOSE_PROTOCOL_OPTIONS = Object.freeze([
    { value: "reactive_continuation_v2", label: "多轮热续写（推荐·复用前台缓存与语感）" },
    { value: "legacy_json", label: "经典结构化 JSON" },
  ]);
  const GROUP_LURKING_PERSIST_OPTIONS = Object.freeze([
    { value: 300, label: "300 条（省内存）" },
    { value: 700, label: "700 条（均衡推荐）" },
    { value: 1500, label: "1500 条（活跃群）" },
    { value: 2500, label: "2500 条（高性能大内存）" },
  ]);
  const GROUP_LURKING_INJECT_OPTIONS = Object.freeze([
    { value: 120, label: "120 条（轻量）" },
    { value: 300, label: "300 条（均衡推荐）" },
    { value: 600, label: "600 条（长上下文高配）" },
  ]);
  const GROUP_VISION_CAPTION_MODE_OPTIONS = Object.freeze([
    { value: "eager_background", label: "后台预看图（推荐 · 静默提前看懂群图与表情包去重）" },
    { value: "pre_expiry_lazy", label: "先保鲜按需看图（0 闲时消耗 · 引用旧图不瞎）" },
    { value: "off", label: "关闭自管看图（🌿 经典原味默认）" },
  ]);
  const GROUP_VISION_STICKER_POLICY_OPTIONS = Object.freeze([
    { value: "dedup_once", label: "同图只看一次（推荐 · 省 90%+ 费用）" },
    { value: "skip", label: "跳过表情包（仅看照片）" },
    { value: "always", label: "每张都看" },
  ]);
  const GROUP_VISION_COEXISTENCE_OPTIONS = Object.freeze([
    { value: "auto_yield", label: "智能避让（推荐 · 宿主开看图时仅做本地保鲜）" },
    { value: "companion_primary", label: "陪伴主导（全权接管群图理解）" },
  ]);
  const STICKER_DELIVERY_OPTIONS = Object.freeze([
    { value: false, label: "独立延迟纯图气泡（2–5.5秒 · 推荐）" },
    { value: true, label: "附在文字气泡内同发（经典）" },
  ]);
  const REPEAT_INTERRUPT_MEDIA_OPTIONS = Object.freeze([
    { value: "mixed", label: "图文随机混发（推荐）" },
    { value: "text_then_image", label: "先字后图连击" },
    { value: "image_only", label: "仅发打断图" },
  ]);
  const BACKGROUND_REASONING_OPTIONS = Object.freeze([
    { value: "inherit", label: "跟随主模型提供商（推荐）" },
    { value: "smart", label: "智能省流" },
    { value: "low", label: "低思考省流" },
    { value: "off", label: "尽量关闭思考" },
  ]);
  const KEEP_REASONING_TURNS_OPTIONS = Object.freeze([
    { value: 0, label: "0 轮（推荐 · 护 KV 缓存）" },
    { value: 2, label: "保留近 2 轮" },
    { value: 4, label: "保留近 4 轮" },
  ]);
  const VISION_THINKING_OPTIONS = Object.freeze([
    { value: "minimal", label: "极简思考 minimal（推荐）" },
    { value: "low", label: "低思考 low" },
    { value: "off", label: "关闭思考 off" },
    { value: "follow", label: "跟随主模型" },
  ]);
  const EPOCH_MIN_CHARS_OPTIONS = Object.freeze([
    { value: 12000, label: "12,000 字（较积极）" },
    { value: 24000, label: "24,000 字（推荐）" },
    { value: 48000, label: "48,000 字（长上下文）" },
  ]);
  const EPOCH_MIN_ITEMS_OPTIONS = Object.freeze([
    { value: 4, label: "4 条工具结果" },
    { value: 6, label: "6 条工具结果（推荐）" },
    { value: 10, label: "10 条工具结果" },
  ]);
  const PREREVIEW_MODE_OPTIONS = Object.freeze([
    { value: "manual", label: "纯人工逐条审阅（默认 · 最稳妥）" },
    { value: "batch_assisted", label: "批量辅助预审（7 天可回滚）" },
    { value: "safe_auto_trial", label: "安全自动预审试用（7 天可回滚）" },
  ]);

  // The server expands a named preset. These labels also cover hosts that do
  // not yet publish the concrete parameters and their saved overrides.
  const DEBOUNCE_LABELS = Object.freeze({
    group_debounce_enabled: "启用群聊防抖",
    group_debounce_min_ms: "最短等待（毫秒）",
    group_debounce_max_ms: "最长等待（毫秒）",
    group_debounce_total_ms: "整批上限（毫秒）",
    group_burst_enabled: "密集消息合并",
    group_burst_merge_scope: "合并范围",
    group_burst_window_seconds: "活跃度统计窗口（秒）",
    group_burst_rate_threshold: "密集消息门槛（条）",
    group_burst_merge_seconds: "合并等待（秒）",
    group_burst_max_messages: "合并上限（条）",
  });
  const GROUP_DEBOUNCE_CONCRETE_KEYS = Object.freeze(Object.keys(DEBOUNCE_LABELS));
  const MONOTONIC_TIERS = Object.freeze({
    planning_density: { sparse: 1, balanced: 2, full_day: 3 },
    attention_drift_level: { off: 0, subtle: 1, lively: 2, scattered: 3 },
    attention_anchor_policy: { strict: 1, balanced: 2, loose: 3 },
    attention_reaction_style: { off: 0, reserved: 1, natural: 2, lively: 3 },
    reply_quote_policy: { classic: 1, smart_gap: 2, probabilistic: 3, smart_pushed: 4 },
    group_auto_quote_policy: { auto: 1, probabilistic: 2, smart_pushed: 3, always: 4 },
  });

  function defaultCanonicalPath(group, key) {
    if (group === LIFE) return `role.life.${key}`;
    if (group === AFFECT) return `relationship.affect.${key}`;
    if (group === LAYA || group === BUDGET) return `runtime.${key}`;
    if (group === POKE) return `poke.${key}`;
    if (group === QQ_PRE) return `qq_pre_reply_reaction.${key}`;
    if (group === QQ_REACT) return `qq_emoji_react.${key}`;
    if (group === MODEL_RT) return `model.${key}`;
    if (group === LAYA_CFG) return `laya.${key}`;
    return `${group}.${key}`;
  }

  // One entry owns its scope, canonicalPath, tier, suggested values, prerequisites and compound
  // writes. Optional settings never become implicit effects of another row.
  const field = (group, key, label, natural, classic, options = {}) => Object.freeze({
    group,
    field: key,
    label,
    natural,
    classic,
    tier: options.tier || "advanced",
    canonicalPath: options.canonicalPath || defaultCanonicalPath(group, key),
    itemKey: rowItemKey(group, key),
    ...options,
  });
  const extra = (group, key, label, natural, options = {}) =>
    field(group, key, label, natural, undefined, { optional: true, id: key, ...options });
  const EXPERIENCE_FIELDS = Object.freeze([
    // === L1 核心推荐升级（默认勾选，一键可逆） ===
    field(REPLY, "prompt_minimal_persona_mode", "插件规则极简去客服味模式（100% 保留原角色人设）", true, false,
      { tier: "core",
        aliases: ["插件规则极简去客服味模式", "去客服味", "100%保留原角色人设", "极简活人提示词瘦身", "去法典"],
        note: "只撕掉插件官僚条例、合并语音重复协议（完整保留 Drama 3 / S3 Pro 自然语言表演指令），一字不动控制台角色人设与示例对话。" }),
    field(REPLY, "first_person_thinking_monologue_enabled", "思考过程第一人称内心独白引导", true, false,
      { tier: "core",
        aliases: ["第一人称内心独白", "思考第一人称", "内心独白", "去审题感"],
        note: "在静态提示词层引导模型用角色第一人称心流感受对话，告别第三人称审题感。" }),
    field(REPLY, "strip_trailing_bubble_comma", "气泡断句自动去尾逗号", true, false,
      { tier: "core",
        pathAliases: ["segmentation.strip_trailing_bubble_comma"],
        aliases: ["气泡去尾逗号", "去尾逗号", "气泡断句"] }),
    field(REPLY, "allow_short_lead_bubble", "允许首条短反应起手气泡（2–4 字）", true, false,
      { tier: "core",
        pathAliases: ["segmentation.allow_short_lead_bubble"],
        aliases: ["短起手", "首泡短句", "2-4字起手", "短反应起手", "allow_short_lead_bubble"],
        note: "默认开启（可一键关闭）。放行第一条 2–4 字的自然语气起手（如「真的假的？」「哈哈！」），不再硬合并进后文。" }),
    field(REPLY, "streaming_mode", "边生成边分段发送", "incremental", "buffered",
      { tier: "core",
        aliases: ["流式分段", "边生成边发气泡", "incremental"],
        note: "文字边生成边逐条发气泡，整段语音与文字后表情包顺手补发，不再整轮干等。" }),
    field(REPLY, "group_debounce_preset", "群聊防抖预设档位", "smart_natural", "standard",
      { tier: "advanced", compounds: GROUP_DEBOUNCE_CONCRETE_KEYS, groupOnly: true }),
    field(REPLY, "group_air_guard_mode", "空气护栏约束方式", "hard_debt", "prompt_hint",
      { tier: "advanced", requires: ["group_air_guard_enabled"], groupOnly: true }),
    field(REPLY, "reply_quote_enabled", "引用触发消息", true, false, { tier: "advanced" }),
    field(REPLY, "reply_quote_policy", "消息引用触发策略", "probabilistic", "classic",
      { tier: "advanced", requires: ["reply_quote_enabled"], aliases: ["群聊消息引用策略"] }),
    field(REPLY, "group_auto_quote_policy", "群聊自动引用策略", "smart_pushed", "auto",
      { tier: "advanced", requires: ["reply_quote_enabled", "reply_quote_group_enabled"], groupOnly: true,
        pathAliases: ["runtime.group_auto_quote_policy"],
        aliases: ["智能跟楼引用", "smart_pushed", "有人插话自动引用"],
        note: "有人插话把原消息顶走时自动引用对上楼层，紧接上一句时保持干净直回。",
        preserve: ["always", "never"] }),
    field(REPLY, "group_zone_c_temporal_elision_enabled", "群聊热对话轻量时间线（去冗余时间戳）", true, false,
      { tier: "advanced", groupOnly: true,
        aliases: ["轻量时间线", "时间线省略", "Zone-C", "省略时间戳", "去时间戳"],
        note: "密集连发群聊中自动省略短间隔重复时间戳，释放上下文并让读群节奏更像真人。" }),
    field(REPLY, "group_laya_peer_framing_enabled", "Laya 群友同辈视角（去助手审题感）", true, false,
      { tier: "advanced", groupOnly: true,
        aliases: ["群友视角", "同辈视角", "Laya同辈视角", "去审题感", "peer_framing"],
        note: "让 Laya 以同群群友而非后台客服的视角理解上下文与接话时机。" }),
    field(REPLY, "group_eavesdrop_non_recipient_framing_enabled", "群聊非点名旁听防误认护栏（Zone C）", true, false,
      { tier: "advanced", groupOnly: true,
        aliases: ["非点名旁听护栏", "群聊防误认", "似是而非", "防自证", "旁听非收件人"],
        note: "仅在未点名主动群聊插话时注明原句是对群友说的而非质问你，自然接梗吐槽而不防御自证；零前缀缓存影响。" }),
    field(REPLY, "inflight_same_sender_burst_merge_enabled", "10 秒同发送者在途连发取消合并", true, false,
      { tier: "advanced",
        aliases: ["同发送者在途合并", "10秒连发合并", "在途取消合并", "连发补图合并"],
        note: "首条文字与语音发出前，同一人连续补发文字或图片时取消旧草稿并合并为一轮完整回应，告别分叉连回。" }),
    field(REPLY, "same_target_antirepeat_enabled", "同对象二次跟进防复读提醒（Zone C）", true, false,
      { tier: "advanced",
        aliases: ["同对象防复读", "二次跟进防复读", "防复读提醒"],
        note: "短时间再次回应同一人时提醒顺着新信息推进、避免复读刚说过的话，零前缀缓存影响。" }),
    field(REPLY, "passive_cadence_opener_diversity_enabled", "日常回复开场句式自然去重", true, false,
      { tier: "advanced", requires: ["passive_cadence_enabled"],
        aliases: ["开场去重", "防固定开头", "开场句式多样性", "句式去重", "opener_diversity"],
        note: "连续多轮回复时避免反复用同样的语气词或固定开场白起句。" }),
    field(REPLY, "strip_action_brackets_enabled", "自动清理动作戏括号", true, false, { tier: "advanced" }),
    field(REPLY, "attention_drift_level", "话题联想活泼度", "subtle", "off", { tier: "advanced" }),
    field(REPLY, "attention_anchor_policy", "话题联想收束方式", "balanced", undefined, { tier: "advanced" }),
    field(REPLY, "attention_reaction_style", "回应节奏与热络倾向（第 3 漂移轴）", "natural", "off",
      { tier: "advanced", choices: REACTION_STYLE_OPTIONS,
        aliases: ["回应热络倾向", "第3漂移轴", "第三漂移轴", "reaction_style"],
        note: "控制日常回应的情绪投入与互动热络度，与话题联想幅度、回扣策略正交配合。" }),
    field(LIFE, "rest_sleep_action", "睡着后收到消息怎么处理", "hold_until_wake", "defer_15m",
      { tier: "advanced", privateOnly: true, requires: ["enabled", "sleep_enabled", "enable_rest_reply_simulation"] }),
    field(STATE, "state_projection_style", "状态融入对话的方式", "embodied_prose", "structured",
      { tier: "expert", privateOnly: true, requires: ["enabled"], aliases: ["普通私聊状态表达方式"] }),
    field(STATE, "planning_density", "每日日程安排密度", "balanced", "sparse",
      { tier: "advanced", privateOnly: true, roleOnly: true, requires: ["enabled", "calendar_enabled", "planning_enabled"] }),
    field(MODEL_RT, "pre_first_token_steering_enabled", "首字发出前实时补话打断", true, false,
      { tier: "core",
        canonicalPath: "runtime.pre_first_token_steering_enabled",
        pathAliases: ["conversation.runtime.pre_first_token_steering_enabled"],
        aliases: ["首字前打断", "实时补话打断", "思考中补话", "steering"],
        note: "思考时合并同一人的补充消息，开始调用工具或发送回复后顺延处理。" }),
    field(MODEL_RT, "thinking_empty_reply_continuation_enabled", "推理模型纯思考空回复原地自愈", true, false,
      { tier: "core",
        canonicalPath: "model.thinking_empty_reply_continuation_enabled",
        aliases: ["纯思考空回复", "思考空回复自愈", "原地续写"],
        note: "思考模型耗尽额度未吐出正文时，保留思绪原地续写不再白屏。" }),
    extra(MODEL_RT, "background_temperature_locked", "后台任务温度锁 0（仅纯客观任务）", true,
      { tier: "expert", manualOnly: true, riskTier: "manual", classic: false,
        canonicalPath: "model.background_temperature_locked",
        pathAliases: ["models.surface.background_temperature_locked"],
        aliases: ["后台温度锁0", "后台锁温", "temperature=0"],
        note: "默认关闭（保护现代推理模型与真人感）；即使手动开启，也仅对日程、质检、抽取、手机控制等纯客观结构化任务锁温 0，绝不影响日记、梦境、主动消息、戳一戳、表达学习、读书感悟、内心状态等创作与表达任务。" }),
    field(MODEL_RT, "trim_historical_reasoning", "裁剪历史轮次的未签名思考", true, false,
      { tier: "advanced",
        canonicalPath: "trim_historical_reasoning",
        aliases: ["思考裁剪", "历史思考裁剪", "省Token思考裁剪"],
        note: "剥离已完成历史轮次的未签名思考块，节省 Token 且不破坏前缀缓存。" }),
    field(MODEL_RT, "trim_signed_historical_reasoning", "裁剪历史纯聊天中的签名思考（实验性）", true, false,
      { tier: "expert", optional: true, manualOnly: true, riskTier: "manual",
        canonicalPath: "trim_signed_historical_reasoning",
        aliases: ["签名思考裁剪", "带签名的思考", "签名推理", "signed reasoning"],
        note: "需先开启未签名思考裁剪；仅在当前模型适配器明确支持时省略已完成纯文字对话的签名思考，默认关闭。" }),
    extra(MODEL_RT, "keep_recent_reasoning_turns", "保留最近历史思考轮数（0=护缓存）", 0,
      { tier: "expert", choices: KEEP_REASONING_TURNS_OPTIONS,
        canonicalPath: "keep_recent_reasoning_turns",
        aliases: ["保留历史思考", "保留最近思考轮数", "keep_recent_reasoning_turns"],
        note: "推荐保持 0 轮以守护 KV 前缀缓存；仅在确需连续跨轮推理链时手动调高。" }),
    extra(MODEL_RT, "background_reasoning_policy", "后台任务思考强度", "inherit",
      { tier: "advanced", choices: BACKGROUND_REASONING_OPTIONS,
        canonicalPath: "model.background_reasoning_policy",
        pathAliases: ["models.surface.background_reasoning_policy"],
        aliases: ["后台思考强度", "后台任务思考", "background_reasoning_policy"],
        note: "控制后台结构化任务推理强度，不影响主对话与创作任务。" }),
    extra(MODEL_RT, "group_vision_thinking_effort", "群图后台预看图思考档位", "minimal",
      { tier: "advanced", groupOnly: true, choices: VISION_THINKING_OPTIONS,
        canonicalPath: "media.group_vision_thinking_effort",
        aliases: ["群图看图思考", "群图低思考", "后台识图思考", "group_vision_thinking_effort"],
        note: "默认 minimal 极简思考，避免 30 字短图注继承主聊高思考白烧推理 Token。" }),
    extra(MODEL_RT, "tool_result_epoch_min_chars", "工具结果 Epoch 批冻结字符门槛", 24000,
      { tier: "expert", choices: EPOCH_MIN_CHARS_OPTIONS,
        canonicalPath: "runtime.tool_result_epoch_min_chars",
        aliases: ["Epoch冻结", "批量冻结", "工具检查点字符阈值", "tool_result_epoch_min_chars"],
        note: "已内置默认 24,000 字批量冻结检查点，减少频繁改写旧工具输出导致的缓存失效。" }),
    extra(MODEL_RT, "tool_result_epoch_min_items", "工具结果 Epoch 批冻结条数门槛", 6,
      { tier: "expert", choices: EPOCH_MIN_ITEMS_OPTIONS,
        canonicalPath: "runtime.tool_result_epoch_min_items",
        aliases: ["Epoch冻结条数", "工具检查点条数阈值", "tool_result_epoch_min_items"],
        note: "已内置默认满 6 条历史工具结果触发 Epoch 批量冻结。" }),
    extra(MODEL_RT, "self_profile_proactive_enabled", "允许日常心流主动更新 QQ 资料（总开关）", true,
      { tier: "expert", manualOnly: true, riskTier: "manual",
        canonicalPath: "self_profile.proactive_enabled",
        aliases: ["主动换资料", "主动改资料", "自主更新QQ资料", "self_profile_proactive_enabled"],
        note: "需手动确认（默认关闭）。涉及账号外显身份改动，任何顶部场景预设绝不会自动勾选。" }),
    extra(MODEL_RT, "self_profile_allow_avatar", "允许 Bot 主动更换 QQ 头像", true,
      { tier: "expert", manualOnly: true, riskTier: "manual",
        requires: ["self_profile_proactive_enabled"],
        canonicalPath: "self_profile.allow_avatar",
        aliases: ["主动换头像", "QQ头像", "更换QQ头像", "self_profile_allow_avatar"],
        note: "需手动确认（默认关闭）。仅在受控白名单头像来源内自主更换 QQ 头像。" }),
    extra(MODEL_RT, "self_profile_allow_signature", "允许 Bot 主动修改 QQ 个性签名", true,
      { tier: "expert", manualOnly: true, riskTier: "manual",
        requires: ["self_profile_proactive_enabled"],
        canonicalPath: "self_profile.allow_signature",
        aliases: ["改个性签名", "修改QQ签名", "主动改签名", "self_profile_allow_signature"],
        note: "需手动确认（默认关闭）。根据当下心情与日程自主更新 QQ 个性签名。" }),
    extra(MODEL_RT, "self_profile_allow_nickname", "允许 Bot 微调 QQ 昵称", true,
      { tier: "expert", manualOnly: true, riskTier: "manual",
        requires: ["self_profile_proactive_enabled"],
        canonicalPath: "self_profile.allow_nickname",
        aliases: ["改QQ昵称", "修改昵称", "主动改昵称", "self_profile_allow_nickname"],
        note: "需手动确认（默认关闭）。在受控冷却期内微调 QQ 昵称。" }),
    extra(MODEL_RT, "self_profile_allow_group_card", "允许 Bot 修改特定群名片", true,
      { tier: "expert", manualOnly: true, riskTier: "manual",
        requires: ["self_profile_proactive_enabled"],
        canonicalPath: "self_profile.allow_group_card",
        aliases: ["改群名片", "修改群名片", "主动改群名片", "self_profile_allow_group_card"],
        note: "需手动确认（默认关闭）。仅在已授权群聊中修改群名片。" }),
    extra(MODEL_RT, "sqlite_low_io", "低 IO 模式（4C4G VPS 显式关闭 SQLite mmap）", true,
      { tier: "expert", manualOnly: true, riskTier: "manual",
        canonicalPath: "storage.sqlite_low_io",
        aliases: ["低IO", "4C4G", "关闭mmap", "SQLite低IO", "sqlite_low_io"],
        note: "需手动确认（默认关闭；内存低于 6 GiB 主机已自动关闭 mmap）。" }),
    field(BUDGET, "tool_result_compaction_preset", "超长工具结果折叠档位", "conservative_lossless", "off",
      { tier: "advanced", bundle: "group_tool_economy", compounds: ["tool_result_compaction_enabled"],
        aliases: ["工具结果折叠", "保守无损折叠", "conservative_lossless"],
        note: "已设置的独立开关和字数优先；保守无损折叠可随时回查原文。" }),
    field(BUDGET, "tool_result_compaction_enabled", "折叠超长工具结果", true, false,
      { tier: "advanced", bundle: "group_tool_economy",
        aliases: ["启用工具结果折叠", "折叠工具输出"],
        note: "仅处理已完成的轮次，适用于全部会话。" }),
    field(EXPRESSION, "mmr_diversity_enabled", "表达召回 MMR 去同质化", true, false,
      { tier: "advanced",
        aliases: ["MMR", "去同质化", "表达多样性", "防口癖复读"],
        note: "相关性与差异度联合挑选表达习惯，防止近义口癖扎堆复读。" }),
    field(EXPRESSION, "top_level_text_only", "仅采集顶层纯文本净源", true, false,
      { tier: "advanced",
        aliases: ["顶层纯文本", "净源采集", "剔除引用转发"],
        note: "采集表达样本时自动剔除引用、合并转发、OCR 与语音转写，只学本人手打正文。" }),
    field(LAYA_CFG, "lane_isolation_enabled", "Laya 前后台车道硬隔离", true, false,
      { tier: "advanced",
        aliases: ["前后台车道硬隔离", "车道隔离", "前台防阻塞"],
        note: "实时聊天与后台任务隔离到不同车道，后台批处理绝不阻塞前台秒回。" }),
    field(LAYA_CFG, "turn_intent_bundle_enabled", "Laya 单次意图汇总加速", true, false,
      { tier: "advanced",
        aliases: ["单次意图汇总", "意图路由", "TurnIntentBundle"],
        note: "同阶段一次推理并行输出语气、姿态、记忆与贴纸偏好，减少多次往返延迟。" }),
    field(CONTACT, "cross_platform_quiet_scope", "跨平台活跃防打扰范围", "linked_only", "linked_only",
      { tier: "core", privateOnly: true,
        choices: CROSS_PLATFORM_QUIET_SCOPE_OPTIONS,
        aliases: ["跨平台防打扰", "跨平台活跃防打扰", "QQ微信防撞车", "跨端防打扰", "cross_platform_quiet_scope"],
        note: "默认仅对「关系网 → 关联用户」中明确关联的同人账号生效（100% 多用户安全）；绝不自动开启「同角色全部私聊」。" }),
    field(CONTACT, "cross_platform_quiet_seconds", "跨平台活跃静默时长（秒）", 1800, 0,
      { tier: "core", privateOnly: true,
        choices: CROSS_PLATFORM_QUIET_SECONDS_OPTIONS,
        aliases: ["跨平台静默时长", "跨端静默秒数", "跨平台冷却", "cross_platform_quiet_seconds"],
        note: "灵动升级设为 1800 秒（30 分钟）：另一平台刚聊完至少静默 30 分钟；设为 0 表示跟随「对话结束后至少等候」。" }),
    field(CONTACT, "compose_protocol", "主动消息起草协议", "reactive_continuation_v2", "legacy_json",
      { tier: "core", privateOnly: true,
        choices: COMPOSE_PROTOCOL_OPTIONS,
        aliases: ["主动消息起草协议", "多轮热续写", "主动热续写", "纯文本主动", "compose_protocol", "reactive_continuation_v2", "legacy_json"],
        note: "规划通过后直接复用前台完整角色档案与近期多轮对话自然续写纯文本，提升拟人语感与缓存命中；官方预警、余额提醒与管理诊断始终保留结构化协议。" }),
    extra(CONTACT, "enable_proactive_burst", "主动消息自然连发（Burst）", true,
      { tier: "advanced", privateOnly: true,
        aliases: ["主动连发", "主动消息连发", "enable_proactive_burst"],
        note: "允许主动联系时拆成 2–3 条自然短消息依次发出，更接近真人敲门节奏。" }),
    extra(AFFECT, "relationship_slow_burn_enabled", "慢热攻略模式（循序渐进建立信任）", true,
      { tier: "advanced", privateOnly: true, manualOnly: true, riskTier: "manual",
        canonicalPath: "relationship.affect.relationship_slow_burn_enabled",
        aliases: ["慢热攻略", "慢热攻略模式", "慢热模式", "关系慢热", "slow_burn", "relationship_slow_burn_enabled"],
        note: "需手动确认（默认关闭）。开启后初期保持克制礼貌与自然试探，随真实互动逐步建立信任与熟稔。" }),
    extra(REPLY, "strip_trailing_bubble_period", "口语短气泡轻剥末尾句号「。」", true,
      { tier: "advanced", manualOnly: true, riskTier: "manual",
        pathAliases: ["segmentation.strip_trailing_bubble_period"],
        aliases: ["去尾句号", "剥离尾句号", "短气泡去句号", "strip_trailing_bubble_period"],
        note: "需手动确认（默认关闭）。仅对短口语单行气泡去掉末尾单个句号，不触碰代码块、网址或省略号，也绝不改动语音朗读原文。" }),
    extra(EXPRESSION, "prereview_mode", "表达学习安全预审模式", "batch_assisted",
      { tier: "advanced", manualOnly: true, riskTier: "manual",
        choices: PREREVIEW_MODE_OPTIONS,
        aliases: ["表达预审", "安全预审", "批量预审", "表达自动预审", "7天回滚", "prereview_mode"],
        note: "需手动确认（默认纯人工逐条审阅）。仅在你手动切换后启用批量辅助或安全自动预审试用，全程保留 7 天回滚账本。" }),

    // === L2 可选进阶体验（默认保留用户当前选择，可按需勾选/选档） ===
    extra(MODEL_RT, "background_streaming_policy", "后台任务流式传输策略", "inherit",
      { tier: "advanced",
        canonicalPath: "model.background_streaming_policy",
        pathAliases: ["models.surface.background_streaming_policy"],
        choices: STREAMING_POLICY_OPTIONS,
        aliases: ["后台流式", "后台流式传输策略", "关闭流式", "后台非流式", "跟随主配置流式"],
        note: "默认保持「跟随主配置（保持流式）」，兼容依赖流式保活的中转站；仅在确需后台非流式时手动改选「关闭流式」。" }),
    extra(REPLY, "part_gap_mode", "分段气泡间隔方式", "fixed",
      { tier: "advanced",
        choices: PART_GAP_MODE_OPTIONS,
        aliases: ["按模型输出速度", "零间隔", "气泡速度", "打字停顿", "气泡间隔"],
        note: "选「固定间隔」并配合下方 0ms 即可按模型输出速度零停顿直发气泡。" }),
    extra(REPLY, "part_gap_ms", "固定段间隔（毫秒）", 0,
      { tier: "advanced",
        choices: PART_GAP_MS_OPTIONS,
        aliases: ["按模型输出速度", "零间隔", "气泡速度", "0毫秒", "0ms"],
        note: "设为 0 毫秒时按模型输出速度直发，零人为停顿。" }),
    extra(REPLY, "reply_length_preference", "回复篇幅倾向", "balanced",
      { tier: "core", note: "原版灵动的篇幅建议。保留你当前的写作偏好，勾选后才会改为适中。" }),
    extra(REPLY, "group_attention_drift_level", "群聊话题联想幅度（覆盖）", "subtle",
      { tier: "advanced", groupOnly: true, note: "单独调整群聊。留空时跟随通用话题联想幅度。" }),
    extra(REPLY, "group_attention_anchor_policy", "群聊话题回扣策略（覆盖）", "balanced",
      { tier: "advanced", groupOnly: true, note: "单独调整群聊。留空时跟随通用收束方式。" }),
    extra(REPLY, "group_attention_reaction_style", "群聊回应热络倾向（覆盖）", "natural",
      { tier: "advanced", groupOnly: true, choices: REACTION_STYLE_OPTIONS,
        aliases: ["群聊回应热络倾向", "群聊第三漂移轴"],
        note: "单独调整群聊的回应热络倾向；留空时跟随通用设置。" }),
    extra(REPLY, "style_micro_facet_enabled", "轻量化风格微切面（Zone C 零缓存漂移）", true,
      { tier: "advanced",
        aliases: ["风格微切面", "轻量化风格微切面", "Zone C微切面"],
        note: "轻松闲聊轮次按概率于用户侧注入一条简短风格微切面，丰富层次且不破坏前缀缓存；严肃或低落语境自动避让。" }),
    extra(REPLY, "inflight_same_sender_burst_window_seconds", "同发送者在途连发合并窗口（秒）", 10,
      { tier: "expert", choices: INFLIGHT_BURST_WINDOW_OPTIONS,
        requires: ["inflight_same_sender_burst_merge_enabled"],
        aliases: ["连发合并窗口", "在途合并秒数", "10秒连发窗口"],
        note: "允许取消未发草稿并合并同发送者补充的时间窗口（0–60 秒，默认 10 秒）。" }),
    extra(REPLY, "private_burst_probabilistic_quote_enabled", "私聊多条连发概率引用定位", true,
      { tier: "advanced", privateOnly: true, requires: ["reply_quote_enabled"],
        aliases: ["私聊连发引用", "概率引用定位", "私聊多条连发概率引用"],
        note: "私聊对方连发多条消息时，回应较早那一条按概率自动附上引用定位；单问单答几乎不打扰。" }),
    extra(REPLY, "rich_send_orchestrator_enabled", "热前缀并行富媒体编排器（可选高级）", true,
      { tier: "expert", manualOnly: true, riskTier: "manual",
        aliases: ["热前缀并行富媒体编排", "并行富媒体编排器", "rich_send_orchestrator"],
        note: "🌿 经典原味默认关闭。按需开启后正文生成期间并行筹备引用/@/表情编排，绝不改写已生成正文且超时无损降级。" }),
    extra(REPLY, "group_air_guard_enabled", "群聊空气护栏", true, { tier: "advanced", groupOnly: true }),
    extra(REPLY, "reply_quote_group_enabled", "群聊内启用引用", true,
      { tier: "advanced", groupOnly: true, requires: ["reply_quote_enabled"] }),
    extra(REPLY, "reply_quote_first_part_only", "只在第一段引用", true,
      { tier: "advanced", requires: ["reply_quote_enabled"] }),
    extra(REPLY, "reply_quote_skip_chars", "短回复字数门槛", 0,
      { tier: "expert", requires: ["reply_quote_enabled"], note: "设为 0 后不再按字数跳过引用。" }),
    extra(REPLY, "group_talk_value", "群聊自然旁听与搭话活跃度", 0.3,
      { tier: "advanced", choices: TALK_VALUE_OPTIONS, groupOnly: true,
        pathAliases: ["runtime.group_talk_value"],
        note: "每批合格消息进入观察的基础概率为活跃度的平方。能否接话还要看判断与冷却。" }),
    extra(REPLY, "group_natural_view_without_laya_enabled", "未开 Laya 时也保留低频自然看群", true,
      { tier: "expert", groupOnly: true, note: "仅在未开 Laya 时提供备用旁听。活跃度为 0 时没有自然观察机会。" }),
    extra(REPLY, "private_debounce_semantic_mode", "私聊语义补话判断", "laya",
      { tier: "advanced", id: "laya_private_debounce", privateOnly: true, requiresLayaReady: true,
        requires: ["private_debounce_enabled", "private_debounce_text_enabled"],
        compounds: ["private_debounce_semantic_enabled"], note: "Laya 与本地 ONNX 二选一。同步兼容旧的语义补话开关。" }),
    extra(REPLY, "private_reply_decision_enabled", "私聊决定是否回复 / 等待", true,
      { tier: "advanced", privateOnly: true,
        aliases: ["私聊接话判断", "私聊等待静默"],
        note: "收到纯文本私聊时复用 Laya 判断立即回复、短暂等待补充还是礼貌静默，减少抢话。" }),
    extra(REPLY, "passive_cadence_enabled", "日常对话防单调", true, { tier: "advanced" }),
    extra(REPLY, "group_voluntary_silence_enabled", "群聊看懂后允许自主静默", true,
      { tier: "advanced", groupOnly: true,
        aliases: ["自主静默", "群聊不强行接话", "自然静默", "group_stay_silent", "voluntary_silence"],
        note: "模型看懂群聊语境且判断此时不需要插嘴时，可自然保持沉默而不强行尬聊。" }),
    extra(REPLY, "group_post_gen_freshness_gate_enabled", "群聊生成后时效新鲜度复核", true,
      { tier: "advanced", groupOnly: true,
        aliases: ["新鲜度复核", "时效复核", "生成后复核", "still_fits", "防过时回复"],
        note: "长回复生成完毕发出前再次确认原话题是否已被刷走，避免硬发一句已过时的旧答。" }),
    extra(GROUP_PART, "group_interject_style_preset", "群聊主动插话风格档位（傲娇高冷克制档）", "tsundere_restrained",
      { tier: "advanced", groupOnly: true, choices: INTERJECT_STYLE_PRESET_OPTIONS,
        requires: ["enable_group_interjection"],
        aliases: ["主动插话风格档位", "傲娇高冷克制档", "tsundere_restrained", "群聊插话预设", "group_interject_style_preset"],
        note: "默认经典静态兼容旧配置；推荐「傲娇高冷克制档」（约 10 次/天软上限 + 18 分钟基准冷却 + 动态衰减 + reply_now 自然度门槛）。" }),
    extra(GROUP_PART, "group_interject_dynamic_decay_enabled", "群聊主动插话动态衰减冷却", true,
      { tier: "advanced", groupOnly: true,
        requires: ["enable_group_interjection"],
        aliases: ["动态衰减冷却", "插话动态衰减", "软上限", "dynamic_decay", "group_interject_dynamic_decay_enabled"],
        note: "按近期插话频次指数拉长冷却并在超过软上限后平滑抬高自然度门槛，告别死板硬锁死。" }),
    extra(GROUP_PART, "group_interject_reply_now_threshold", "群聊此刻插话自然度门槛（reply_now）", 0.62,
      { tier: "expert", groupOnly: true, choices: REPLY_NOW_THRESHOLD_OPTIONS,
        requires: ["enable_group_interjection"],
        aliases: ["此刻插话自然度门槛", "reply_now", "Laya 插话自然度", "group_interject_reply_now_threshold"],
        note: "Laya 评估当前这句是否适合此刻自然插话的门槛（0.15–0.95，傲娇克制档推荐 0.62）。" }),
    extra(GROUP_PART, "group_interject_max_daily", "群聊每日主动插话额度", 6,
      { tier: "advanced", groupOnly: true, choices: INTERJECT_DAILY_OPTIONS,
        requires: ["enable_group_interjection"],
        aliases: ["每日插话上限", "主动插话额度", "插话次数", "group_interject_max_daily"],
        note: "默认保守 2 次/天；按群活跃度可选 4 / 6 / 10 次/天，不改动现有群默认设置。" }),
    extra(GROUP_PART, "group_interject_min_interval_minutes", "群聊主动插话最短冷却（分钟）", 45,
      { tier: "advanced", groupOnly: true, choices: INTERJECT_INTERVAL_OPTIONS,
        requires: ["enable_group_interjection"],
        aliases: ["插话冷却", "插话最短间隔", "插话间隔", "group_interject_min_interval_minutes"],
        note: "默认保守 180 分钟；勾选后可按群活跃度调至 60 / 45 / 20 分钟。" }),
    extra(GROUP_PART, "group_repeat_interrupt_mode", "群复读打断方式（混合人设即兴）", "hybrid",
      { tier: "advanced", groupOnly: true, choices: REPEAT_INTERRUPT_MODE_OPTIONS,
        requires: ["enable_group_repeat_follow"],
        aliases: ["智能打断复读", "打断复读方式", "多句轮换", "人设即兴打断", "混合模式打断", "group_repeat_interrupt_mode"],
        note: "默认保持「多句轮换」零额外消耗；勾选后开启「混合模式」（N-1 提前抢跑 + 切话题动态取消 + 闲时预热人设打断池，模型/思考强度/超时全由你自由设定）。" }),
    extra(GROUP_PART, "group_repeat_interrupt_media_strategy", "群复读打断有图出招方式", "mixed",
      { tier: "advanced", groupOnly: true, choices: REPEAT_INTERRUPT_MEDIA_OPTIONS,
        requires: ["enable_group_repeat_follow"],
        aliases: ["群复读打断图文混发", "有图出招方式", "图文随机混发", "先字后图连击", "group_repeat_interrupt_media_strategy"],
        note: "配置了打断图时的出招策略：推荐「图文随机混发」或「先字后图连击」。" }),
    extra(GROUP_PART, "group_repeat_decision_engine", "群复读触发决策方式（自动优先 Laya）", "auto_jev",
      { tier: "advanced", groupOnly: true, choices: REPEAT_DECISION_ENGINE_OPTIONS,
        requires: ["enable_group_repeat_follow"],
        aliases: ["复读触发决策方式", "复读 Laya 决策", "固定概率", "自动优先 Laya", "仅 Laya 语义", "group_repeat_decision_engine"],
        note: "默认保持「固定概率」兼容旧配置；勾选后切到「自动优先 Laya」，单次推理同步识别祝福/严肃队形并精选打断语或打断图，离线自动回退概率抽签。" }),
    extra(GROUP_PART, "group_repeat_laya_confidence_threshold", "群复读 Laya 触发置信门槛", 0.60,
      { tier: "expert", groupOnly: true, choices: REPEAT_LAYA_CONFIDENCE_OPTIONS,
        requires: ["enable_group_repeat_follow"],
        aliases: ["Laya 触发置信门槛", "复读置信门槛", "复读 Laya 阈值", "group_repeat_laya_confidence_threshold"],
        note: "控制 Laya 判断把握达到多少才出手跟读或打断，默认 0.60 保持自然克制。" }),
    extra(GROUP_PART, "group_repeat_interrupt_cooldown_minutes", "群复读打断冷却间隔（分钟）", 5,
      { tier: "expert", groupOnly: true, choices: REPEAT_COOLDOWN_OPTIONS,
        requires: ["enable_group_repeat_follow"],
        aliases: ["打断冷却间隔", "复读打断冷却", "防连刷冷却", "group_repeat_interrupt_cooldown_minutes"],
        note: "同一群聊两次打断复读之间至少间隔的分钟数（默认 5 分钟，0 表示不限冷却）。" }),
    extra(GROUP_PART, "group_lurking_history_enabled", "启用陪伴自托管群聊记录（多平台可选升级）", true,
      { tier: "advanced", groupOnly: true, geek: true,
        aliases: ["自托管群历史", "群聊潜水历史", "群潜水持久化", "自托管群聊记录", "group_lurking_history_enabled"],
        note: "🌿 经典原味默认关闭以保持各平台向后兼容；勾选开启后由陪伴自托管 SQLite 无损持久化群聊潜水记录并严格增量注入。兼容 OneBot/Telegram/Discord/webridge/WebChat，无消息 ID 或引用结构的平台自动优雅降级为纯文本与标准附件。" }),
    extra(GROUP_PART, "group_lurking_persist_max_messages", "群聊自托管持久化最大条数", 700,
      { tier: "expert", groupOnly: true, choices: GROUP_LURKING_PERSIST_OPTIONS,
        requires: ["group_lurking_history_enabled"],
        aliases: ["持久化最大消息数量", "群聊持久化条数", "潜水保留条数", "group_lurking_persist_max_messages"],
        note: "单群本地 SQLite 最大保留条数（50–10000 条），支持重启恢复与旧消息引用回查。" }),
    extra(GROUP_PART, "group_lurking_inject_max_messages", "群聊增量注入上下文上限", 300,
      { tier: "expert", groupOnly: true, choices: GROUP_LURKING_INJECT_OPTIONS,
        requires: ["group_lurking_history_enabled"],
        aliases: ["注入上下文最大消息数量", "群聊注入条数", "潜水注入上限", "group_lurking_inject_max_messages"],
        note: "仅增量注入上次回复之后的新群消息（16–2000 条），无隐藏 4,500 字静默截断。" }),
    extra(GROUP_PART, "group_lurking_dedupe_host_icl", "自动去重 AstrBot 重复群聊记录", true,
      { tier: "advanced", groupOnly: true,
        requires: ["group_lurking_history_enabled"],
        aliases: ["去重群历史", "剥离重复群记录", "group_icl 去重", "group_lurking_dedupe_host_icl"],
        note: "若同时开着 AstrBot 内置 group_icl，先抢救提取其中图片摘要再剥离重叠内容，避免双重付 Token。" }),
    extra(GROUP_PART, "group_vision_caption_mode", "群聊图片预看图与防过期保鲜模式", "eager_background",
      { tier: "advanced", groupOnly: true, geek: true, choices: GROUP_VISION_CAPTION_MODE_OPTIONS,
        aliases: ["群图看图模式", "后台预看图", "先保鲜按需看图", "替代 image_caption", "group_vision_caption_mode"],
        note: "🌿 经典原味默认关闭；勾选后推荐「后台预看图」（静默理解并支持未引用直接追问）或「先保鲜按需看图」（0 闲时消耗，7 天 WebP 防链接过期）。兼容多平台标准图片附件，无 rkey/OneBot 接口的平台自动平滑降级。" }),
    extra(GROUP_PART, "group_vision_sticker_policy", "群聊表情包看图去重策略", "dedup_once",
      { tier: "expert", groupOnly: true, choices: GROUP_VISION_STICKER_POLICY_OPTIONS,
        requires: ["group_vision_caption_mode"],
        aliases: ["表情包看图策略", "同图只看一次", "群表情去重", "group_vision_sticker_policy"],
        note: "同图按 SHA-256 全局只看一次永久复用（省 90%+ 费用），也可选跳过表情包或每张都看。" }),
    extra(GROUP_PART, "group_vision_coexistence_mode", "与 AstrBot 看图共存策略", "auto_yield",
      { tier: "expert", groupOnly: true, choices: GROUP_VISION_COEXISTENCE_OPTIONS,
        requires: ["group_vision_caption_mode"],
        aliases: ["看图共存策略", "智能避让 image_caption", "陪伴主导看图", "group_vision_coexistence_mode"],
        note: "智能避让：检测到宿主开启 image_caption 时仅做 0-Token 本地保鲜不重复调用视觉模型。" }),
    extra(LAYA_CFG, "followup_confidence_threshold", "群聊连续接话置信阈值", 45,
      { tier: "expert", choices: FOLLOWUP_THRESHOLD_OPTIONS,
        aliases: ["连续接话阈值", "续接阈值"],
        note: "约束非点名群聊续接时的 Laya 行动概率门槛，建议 40–55%。" }),
    extra(LAYA_CFG, "foreground_max_concurrency", "Laya 前台并行决策槽位上限", 8,
      { tier: "expert", choices: FOREGROUND_CONCURRENCY_OPTIONS,
        aliases: ["前台并发上限", "前台并行决策槽位"],
        note: "前台实时聊天车道允许同时发起的 Laya 决策并发上限（1–32）。" }),
    extra(MODEL_RT, "layered_image_decay_enabled", "多图分层清晰度衰减与图文互斥", true,
      { tier: "advanced", geek: true,
        canonicalPath: "media.layered_image_decay_enabled",
        aliases: ["多图压缩", "图片压缩", "多图清晰度", "视觉压缩", "多图分层衰减", "视觉预算", "图文互斥"],
        note: "远期历史图自动降清并图文互斥，省视觉 Token 不丢近期高清细节。" }),
    extra(MODEL_RT, "layered_image_active_max_edge", "近期活跃图片高清最长边", 640,
      { tier: "expert",
        canonicalPath: "media.layered_image_active_max_edge",
        choices: ACTIVE_IMAGE_EDGE_OPTIONS,
        requires: ["layered_image_decay_enabled"],
        aliases: ["活跃图片分辨率", "高清图片最长边"] }),
    extra(MODEL_RT, "async_subagent_research_enabled", "重检索异步后台协查", true,
      { tier: "advanced", geek: true,
        canonicalPath: "runtime.async_subagent_research_enabled",
        pathAliases: ["conversation.runtime.async_subagent_research_enabled"],
        aliases: ["后台协查", "异步子代理", "后台查资料", "subagent"],
        note: "重检索任务转入异步后台协查，主对话队列零卡顿。" }),
    extra(MODEL_RT, "async_subagent_max_concurrent", "后台协查每角色并发上限", 3,
      { tier: "expert",
        canonicalPath: "runtime.async_subagent_max_concurrent",
        requires: ["async_subagent_research_enabled"],
        aliases: ["后台协查并发上限", "异步子代理并发"] }),
    extra(MODEL_RT, "async_subagent_timeout_seconds", "异步后台协查总超时（秒）", 180,
      { tier: "expert",
        canonicalPath: "runtime.async_subagent_timeout_seconds",
        requires: ["async_subagent_research_enabled"],
        aliases: ["后台协查超时", "异步子代理超时"] }),
    extra(MODEL_RT, "async_subagent_max_steps", "异步后台协查最大步数", 8,
      { tier: "expert",
        canonicalPath: "runtime.async_subagent_max_steps",
        requires: ["async_subagent_research_enabled"],
        aliases: ["后台协查步数", "异步子代理步数"] }),
    extra(MODEL_RT, "group_banter_fast_path_enabled", "群聊轻快纯聊通道", true,
      { tier: "advanced", geek: true,
        canonicalPath: "runtime.group_banter_fast_path_enabled",
        groupOnly: true,
        aliases: ["群聊轻快纯聊通道", "群聊快通道", "纯聊通道", "轻快群聊"],
        note: "Laya 识别群聊轻松闲聊且完全无需查记忆或工具时生效：沿用主模型时只调整思考强度，保留原有提示词和工具；指定独立快模型时启用只读出站零工具极简纯聊。" }),
    extra(MODEL_RT, "group_banter_fast_path_thinking_mode", "群聊纯聊思考强度档位", "low",
      { tier: "advanced", geek: true,
        canonicalPath: "runtime.group_banter_fast_path_thinking_mode",
        choices: BANTER_THINKING_OPTIONS,
        requires: ["group_banter_fast_path_enabled"],
        groupOnly: true,
        aliases: ["群聊纯聊思考档位", "低思考群聊", "群聊关闭思考", "主模型低思考"],
        note: "主模型支持调整思考强度时，可选低思考以缩短等待时间。" }),
    extra(MODEL_RT, "group_banter_fast_path_max_turns", "群聊纯聊保留对话轮数", 30,
      { tier: "expert",
        canonicalPath: "runtime.group_banter_fast_path_max_turns",
        requires: ["group_banter_fast_path_enabled"],
        groupOnly: true,
        aliases: ["纯聊保留轮数", "群聊纯聊历史条数"],
        note: "仅在指定独立快模型进入零工具纯聊模式时生效：在只读出站投影中过滤旧工具调用碎片并保留最近纯对话条数（12–60），绝不改动持久化历史。" }),
    extra(MODEL_RT, "kv_history_compaction_group_enabled", "群聊热缓存异步对话压缩", true,
      { tier: "advanced", geek: true,
        compounds: ["kv_history_compaction_enabled"],
        canonicalPath: "runtime.kv_history_compaction_group_enabled",
        aliases: ["群聊对话压缩", "热缓存异步压缩", "群聊上下文压缩"],
        note: "达到设定比例后在后台整理群聊，原始聊天记录保留。" }),
    extra(MODEL_RT, "kv_history_compaction_private_enabled", "私聊热缓存异步对话压缩", true,
      { tier: "expert", classic: false, manualOnly: true, riskTier: "manual",
        compounds: ["kv_history_compaction_enabled"],
        canonicalPath: "runtime.kv_history_compaction_private_enabled",
        aliases: ["私聊对话压缩", "私聊上下文压缩"],
        note: "按当前模型的上下文上限和设定比例触发，保留原始私聊记录。" }),
    extra(MODEL_RT, "kv_history_compaction_mode", "对话压缩摘要方式", "warm_llm",
      { tier: "advanced",
        canonicalPath: "runtime.kv_history_compaction_mode",
        choices: COMPACTION_MODE_OPTIONS,
        aliases: ["陪伴原生压缩", "热缓存摘要模式", "原文摘录压缩"],
        note: "默认调用主模型在后台生成中文摘要。多次失败或上下文接近上限时改用原文摘录。" }),
    extra(MODEL_RT, "kv_history_compaction_trigger_ratio", "按模型上限自动触发比例", 0.75,
      { tier: "expert",
        canonicalPath: "runtime.kv_history_compaction_trigger_ratio",
        choices: COMPACTION_TRIGGER_OPTIONS,
        aliases: ["压缩触发比例", "模型上下文上限触发"],
        note: "默认在用量达到模型上下文上限的 75% 时触发。" }),
    extra(EXPRESSION, "active_signal_limit", "表达学习规则池容量上限", 200,
      { tier: "advanced",
        choices: EXPR_POOL_LIMIT_OPTIONS,
        aliases: ["表达学习容量", "表达规则池上限", "学习条数上限", "active_signal_limit"],
        note: "默认 200 条（支持 12–480 条自由调节），可配合表达规则页的「置顶锁」常驻留存核心口癖。" }),
    extra(EXPRESSION, "auto_eviction_enabled", "规则库满时自动择优软归档", true,
      { tier: "advanced",
        aliases: ["表达规则软归档", "自动择优淘汰", "满库软归档", "auto_eviction_enabled"],
        note: "规则数达上限时自动将最久未用低分旧规则软归档至「已停用」（可随时一键恢复），已置顶与好评规则永不误删。" }),
    extra(SEMANTIC, "slang_contrast_filter_enabled", "黑话词义对比筛选", true,
      { tier: "advanced", requires: ["enabled", "slang_enabled", "slang_learning"],
        note: "学习时对比常见词义和群内用法，减少误收普通词语。" }),
    extra(SEMANTIC, "slang_statistical_ngrams_enabled", "统计发现群聊新词", true,
      { tier: "advanced", requires: ["enabled", "slang_enabled", "slang_learning"],
        note: "从多次出现的短语中补充候选，不改变自动学习授权。" }),
    extra(SEMANTIC, "slang_auto_context_match_enabled", "按上下文匹配群聊黑话", true,
      { tier: "advanced", requires: ["enabled", "slang_enabled"], note: "用当前群的已确认词义辅助理解，不会开启联网参考。" }),
    extra(LAYA, "post_reply_sticker_enabled", "群聊回复后顺手配表情包", true,
      { tier: "advanced", geek: true, id: "post_reply_sticker", note: "需要有可用向量的表情库。是否发送还取决于语境和对方偏好。" }),
    extra(LAYA, "post_reply_sticker_inline_after_text", "回复后表情与文字同气泡发送（关=独立延迟纯图）", false,
      { tier: "advanced", choices: STICKER_DELIVERY_OPTIONS, requires: ["post_reply_sticker_enabled"],
        aliases: ["独立延迟表情包", "纯图气泡", "表情延迟发", "2-5.5秒纯图", "同气泡发表情", "post_reply_sticker_inline_after_text"],
        note: "默认关闭：自有表情包在文字发出后延迟 2.0–5.5 秒作为独立纯图气泡补发；开启则回退为文字气泡内同发。" }),
    extra(LAYA, "post_reply_sticker_placement_mode", "回复后表情插入位置", "natural_mixed",
      { tier: "advanced", choices: STICKER_PLACEMENT_OPTIONS, requires: ["post_reply_sticker_enabled"],
        aliases: ["表情混排", "自然混排", "文字后补发"],
        note: "自然混排可按语境穿插在合适气泡之间，不再一律堆到句尾。" }),
    extra(LAYA, "post_reply_sticker_context_borrow_enabled", "群聊顺手借用近期表情包（偷图）", true,
      { tier: "advanced", manualOnly: true, riskTier: "manual", requires: ["post_reply_sticker_enabled"],
        aliases: ["顺手偷图", "偷图", "借用群表情"],
        note: "开启后回复群聊时可自然借用近期高相关群聊表情包接梗。" }),
    extra(LAYA, "post_reply_sticker_aesthetic_gate_enabled", "群聊借用表情美学门禁", true,
      { tier: "advanced", requires: ["post_reply_sticker_enabled", "post_reply_sticker_context_borrow_enabled"],
        aliases: ["表情美学门禁", "审美门禁", "防发违和表情", "画风过滤"],
        note: "按角色自有表情库向量美学质心把关，自动过滤画风违和或未经核验的群友梗图，零词表、零额外模型调用。" }),
    extra(LAYA, "post_reply_sticker_aesthetic_min_alignment", "借用表情美学契合下限", 0.32,
      { tier: "expert", requires: ["post_reply_sticker_aesthetic_gate_enabled"],
        aliases: ["美学契合下限", "表情画风门槛"] }),
    extra(LAYA, "post_reply_sticker_min_score", "顺手配表情最低契合度", 0.74,
      { tier: "expert", requires: ["post_reply_sticker_enabled"] }),
    extra(LAYA, "post_reply_sticker_probability", "顺手配表情触发概率", 0.38,
      { tier: "expert", requires: ["post_reply_sticker_enabled"] }),
    extra(BUDGET, "group_tool_discovery_enabled", "群聊工具按需延迟检索", true,
      { tier: "advanced", geek: true, bundle: "group_tool_economy" }),
    extra(BUDGET, "tool_result_compaction_min_chars", "开始折叠的字符数", 3500,
      { tier: "expert", bundle: "group_tool_economy", requires: ["tool_result_compaction_enabled"] }),
    extra(BUDGET, "tool_result_compaction_max_chars", "折叠后最大字符数", 800,
      { tier: "expert", bundle: "group_tool_economy", requires: ["tool_result_compaction_enabled"] }),
    extra(POKE, "super_poke_enabled", "五连戳趣味彩蛋", true,
      { tier: "advanced", geek: true, aliases: ["五连戳", "五连戳彩蛋", "连戳彩蛋"],
        note: "收到戳一戳满足气氛或概率时趣味连戳反击，支持下方 Laya 语义触发。" }),
    extra(POKE, "super_poke_trigger_mode", "五连戳彩蛋触发方式", "laya_semantic",
      { tier: "advanced", geek: true, choices: SUPER_POKE_TRIGGER_OPTIONS, requires: ["super_poke_enabled"],
        aliases: ["五连戳语义触发", "彩蛋触发方式", "laya_semantic"],
        note: "用 Laya 语义识别撒娇与调皮氛围自然触发五连戳，告别纯机械概率。" }),
    extra(POKE, "tool_max_times", "主动戳一戳单次最大连戳次数（0=自然不限）", 0,
      { tier: "expert", choices: TOOL_MAX_TIMES_OPTIONS,
        aliases: ["主动连戳上限", "主动连戳", "无限连戳", "不限连戳"],
        note: "设为 0 表示不设人为低上限，随聊天气氛与指令自然决定连戳次数（支持 0=不限 或 1–50 下）。" }),
    extra(POKE, "tool_rate_limit_per_min", "主动戳一戳每分钟限频上限", 12,
      { tier: "expert", aliases: ["主动戳一戳限频"] }),
    extra(POKE, "poke_pacing_min_ms", "连戳最小手指节拍（毫秒）", 350,
      { tier: "expert", aliases: ["连戳节拍", "手指节拍"] }),
    extra(POKE, "poke_pacing_max_ms", "连戳最大手指节拍（毫秒）", 700,
      { tier: "expert", aliases: ["连戳节拍", "手指节拍"] }),
    extra(QQ_PRE, "enabled", "QQ 回复前消息气泡贴回应", true,
      { tier: "advanced", manualOnly: true, riskTier: "manual", aliases: ["回复前贴表情", "气泡贴回应", "qq_pre_reply_reaction"],
        note: "收到 QQ 消息后先贴一枚应景气泡表情，表达已读或当下情绪。" }),
    extra(QQ_PRE, "picker_mode", "回复前贴表情挑选方式", "auto_jev",
      { tier: "advanced", choices: QQ_PICKER_OPTIONS, requires: ["enabled"],
        aliases: ["贴表情挑选方式", "自动优先Laya贴表情"] }),
    extra(QQ_PRE, "semantics_mode", "回复前贴表情双轨用途", "auto",
      { tier: "advanced", choices: QQ_SEMANTICS_OPTIONS, requires: ["enabled"],
        aliases: ["贴表情用途", "情绪保留", "思考回执"] }),
    extra(QQ_PRE, "clear_after_reply", "回复完成后自动撤回预回应表情", true,
      { tier: "advanced", requires: ["enabled"],
        aliases: ["自动撤回预回应", "回复后清除表情", "clear_after_reply"],
        note: "作为「思考中回执」使用时，回复发出后自动撤回气泡贴表情，保持界面清爽。" }),
    extra(QQ_REACT, "max_per_turn", "主动贴表情单轮上限（0=自然不限）", 0,
      { tier: "expert", aliases: ["单轮贴表情上限", "无限贴表情", "自然多贴"],
        note: "默认 0 表示不设人为低上限，随氛围自然多贴直至 QQ 单条消息原生上限自动收口。" }),
    extra(QQ_REACT, "max_per_message", "单条消息最多贴表情数（0=QQ 原生 20 枚上限）", 0,
      { tier: "expert", aliases: ["单条消息表情上限", "20枚表情", "65001"],
        note: "默认 0 直接跟随 QQ 单条气泡原生上限（约 20 枚），无过度防御低上限。" }),
    extra(QQ_REACT, "group_rate_limit_per_min", "主动贴表情同群每分钟防风控上限", 40,
      { tier: "expert", aliases: ["贴表情限频", "每分钟表情上限"] }),
    extra(QQ_REACT, "pacing_min_ms", "连贴最小点击间隔（毫秒）", 220,
      { tier: "expert", aliases: ["连贴间隔", "点击抖动"] }),
    extra(QQ_REACT, "pacing_max_ms", "连贴最大点击间隔（毫秒）", 450,
      { tier: "expert", aliases: ["连贴间隔", "点击抖动"] }),
  ]);
  const OPTIONAL_ADDONS = EXPERIENCE_FIELDS.filter(item => item.optional);
  const FIELD_INDEX = new Map(EXPERIENCE_FIELDS.map(item => [item.itemKey, item]));
  const FIELD_BY_PATH = new Map();
  for (const item of EXPERIENCE_FIELDS) {
    FIELD_BY_PATH.set(item.canonicalPath, item);
    const groupDotPath = `${item.group}.${item.field}`;
    if (!FIELD_BY_PATH.has(groupDotPath)) FIELD_BY_PATH.set(groupDotPath, item);
    for (const alt of item.pathAliases || []) {
      if (alt && !FIELD_BY_PATH.has(alt)) FIELD_BY_PATH.set(alt, item);
    }
  }

  function lookupFieldByPath(pathOrGroup, maybeKey) {
    if (maybeKey !== undefined && maybeKey !== null && maybeKey !== "") {
      const direct = FIELD_INDEX.get(rowItemKey(pathOrGroup, maybeKey));
      if (direct) return direct;
      const g = String(pathOrGroup || "");
      const k = String(maybeKey || "");
      const candidates = [
        fieldPath(g, k),
        `${g}.${k}`,
        g === "models.surface" ? `model.${k}` : "",
        g === "decision.laya" ? `laya.${k}` : "",
        g === "models.tab" && k.startsWith("laya_") ? `laya.${k.slice(5)}` : "",
        g === "group_tool_budget" ? `runtime.${k}` : "",
        g === "laya_runtime" ? `runtime.${k}` : "",
        g === "model_runtime" ? `model.${k}` : "",
        g === "plugin_config.runtime" ? `runtime.${k}` : "",
        g === "plugin_config.model" ? `model.${k}` : "",
        g === "plugin_config.media" ? `media.${k}` : "",
        g === "plugin_config.poke" ? `poke.${k}` : "",
        g === "plugin_config.qq_pre_reply_reaction" ? `qq_pre_reply_reaction.${k}` : "",
        g === "plugin_config.qq_emoji_react" ? `qq_emoji_react.${k}` : "",
        g === "plugin_config.self_profile" ? `self_profile.${k}` : "",
        g === "plugin_config.storage" ? `storage.${k}` : "",
        g === "relationship.affect" ? `relationship.affect.${k}` : "",
        g === "plugin_config.trim_historical_reasoning" || k === "trim_historical_reasoning" ? "trim_historical_reasoning" : "",
        g === "plugin_config.trim_signed_historical_reasoning" || k === "trim_signed_historical_reasoning" ? "trim_signed_historical_reasoning" : "",
        g === "plugin_config.keep_recent_reasoning_turns" || k === "keep_recent_reasoning_turns" ? "keep_recent_reasoning_turns" : "",
      ];
      for (const cand of candidates) {
        if (cand && FIELD_BY_PATH.has(cand)) return FIELD_BY_PATH.get(cand);
      }
      return null;
    }
    const clean = String(pathOrGroup || "").trim().replace(/^astrbot_plugin_private_companion\./, "");
    return clean ? (FIELD_BY_PATH.get(clean) || null) : null;
  }

  function editorChoices(fieldName) {
    return window.CompanionReplyPage?.choices?.[fieldName]
      || window.CompanionStateMaintenance?.fieldChoices?.(fieldName)
      || window.CompanionConfigEditors?.spec?.life?.choices?.[fieldName]
      || window.CompanionConfigEditors?.spec?.[CONTACT]?.choices?.[fieldName]
      || window.CompanionConfigEditors?.spec?.["expression.learning"]?.choices?.[fieldName];
  }

  function settingAliases(groupOrPath, key) {
    const item = lookupFieldByPath(groupOrPath, key);
    if (!item) return [];
    const names = EXPERIENCE_VALUE_LABELS[item.field] || {};
    return [...new Set([
      item.label,
      item.canonicalPath,
      fieldPath(item.group, item.field),
      ...(item.pathAliases || []),
      ...(item.aliases || []),
      ...Object.keys(names),
      ...Object.values(names),
      ...Object.values(editorChoices(item.field) || {}),
    ].filter(v => typeof v === "string" && v))];
  }
  function presetPatches(value) {
    const groups = new Map();
    const isGeek = value === "geek";
    const fieldProp = isGeek ? "natural" : value;
    for (const item of EXPERIENCE_FIELDS) {
      if (item.manualOnly || item.riskTier === "manual") continue;
      if (!isGeek && item.optional) continue;
      if (isGeek && item.optional && !item.geek) continue;
      if (item[fieldProp] === undefined) continue;
      if (!groups.has(item.group)) groups.set(item.group, {});
      groups.get(item.group)[item.field] = item[fieldProp];
    }
    return Object.freeze(Array.from(groups, ([group, changes]) => Object.freeze({ group, changes: Object.freeze(changes) })));
  }

  const EXPERIENCE_PRESETS = Object.freeze([
    Object.freeze({
      id: "classic_original", icon: "🌿", title: "经典原味", shortTitle: "稳妥经典", subtitle: "Classic · 熟悉稳健",
      badge: "熟悉稳健", tagline: "沿用经典互动节奏与表达风格，少打扰、零意外",
      modalTitle: "切回「经典原味」",
      summary: "只恢复你勾选的经典设置。其他设置和各会话的单独选择会保留。",
      highlights: ["标准群聊防抖 · 温和提示护栏", "经典固定引用 · 保留动作括号", "睡眠延后 15 分钟 · 结构化状态"],
      patches: presetPatches("classic"),
    }),
    Object.freeze({
      id: "natural_upgraded", icon: "✨", title: "灵动升级", shortTitle: "真人灵魂推荐", subtitle: "自然活人体验升级 · 推荐",
      badge: "推荐升级", tagline: "去客服味、自然群聊分寸、真睡眠与余温主动",
      modalTitle: "灵动升级",
      summary: "默认仅勾选推荐安全项，高敏身份与边界项绝不自动勾选；想只改单条可点「只用这项」。",
      highlights: ["2–4 字短起手 · 智能跟楼引用", "群聊情景防抖 · 硬节奏防话痨", "真睡到醒补看 · 多轮热续写主动"],
      patches: presetPatches("natural"),
    }),
    Object.freeze({
      id: "geek_flagship", icon: "⚡", title: "极客高配", shortTitle: "极客高配体验", subtitle: "多模态预看图 · 后台协查 · 全链路加速",
      badge: "高阶性能", tagline: "在真人灵魂推荐之上拉满多模态预看图、异步协查与热缓存压缩",
      modalTitle: "极客高配体验",
      summary: "在推荐升级基础上勾选低风险性能与群聊增强；主动换 QQ 资料、慢热攻略、表达预审与去尾句号仍保持默认关闭需手动开启。",
      highlights: ["自托管群潜水历史 · 后台预看图", "群聊热缓存异步压缩 · 多图衰减", "重检索异步协查 · 纯聊快通道"],
      patches: presetPatches("geek"),
    }),
  ]);
  const SCENE_PRESETS = EXPERIENCE_PRESETS;

  const MENTAL_CATEGORIES = Object.freeze([
    Object.freeze({ id: "voice_cadence", icon: "message-square-heart", label: "说话质感与节奏", shortLabel: "说话质感", subtitle: "她怎么说话、怎么断句、学不学口癖" }),
    Object.freeze({ id: "group_social", icon: "users", label: "群聊分寸与玩梗", shortLabel: "群聊玩梗", subtitle: "在群里什么时候插话、怎么看图、怎么玩梗贴表情" }),
    Object.freeze({ id: "life_proactive", icon: "moon-star", label: "作息、主动与关系", shortLabel: "作息主动", subtitle: "她什么时候睡、怎么主动找你、关系与资料互动" }),
    Object.freeze({ id: "perf_engine", icon: "zap", label: "提速、省流与幕后", shortLabel: "提速幕后", subtitle: "回得更快、更省 Token、后台不卡主聊" }),
    Object.freeze({ id: "ecosystem_shield", icon: "shield-check", label: "生态协同与护航", shortLabel: "生态护航", subtitle: "已默认生效的安心底层 + 记忆/地图/主控/安卓直达", readonly: true }),
  ]);

  const cardDef = (cardId, category, title, plainEffect, primaryField, subFields = [], opts = {}) => Object.freeze({
    cardId,
    category,
    title,
    plainEffect,
    primaryField,
    subFields: Object.freeze([...subFields]),
    riskTier: opts.riskTier || "recommended",
    badge: opts.badge || "",
    scopeHint: opts.scopeHint || "",
    layaHubAnchor: opts.layaHubAnchor || "",
    presets: Object.freeze({
      classic_original: Boolean(opts.presets?.classic_original),
      natural_upgraded: opts.riskTier === "manual" ? false : Boolean(opts.presets?.natural_upgraded),
      geek_flagship: opts.riskTier === "manual" ? false : Boolean(opts.presets?.geek_flagship),
    }),
  });

  const CAPABILITY_CARDS = Object.freeze([
    // === 1. 说话质感与节奏 (14 张) ===
    cardDef("minimal_persona", "voice_cadence", "去客服味极简规则", "撕掉插件官僚条例，100% 完整保留原角色人设与表演指令。",
      "conversation.presentation.prompt_minimal_persona_mode", [],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("first_person_monologue", "voice_cadence", "第一人称内心独白", "引导思考过程使用角色第一人称心流，告别第三人称审题感。",
      "conversation.presentation.first_person_thinking_monologue_enabled", [],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("streaming_cadence", "voice_cadence", "边生成边分段发送", "文字边生成边逐条发气泡，配合 0ms 间隔告别整轮干等。",
      "conversation.presentation.streaming_mode",
      ["conversation.presentation.part_gap_mode", "conversation.presentation.part_gap_ms"],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("short_lead_bubble", "voice_cadence", "2–4 字自然短起手", "默认放行首条「真的假的？」「哈哈！」短反应起手，不硬并后文。",
      "conversation.presentation.allow_short_lead_bubble", [],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("strip_bubble_comma", "voice_cadence", "气泡断句去尾逗号", "分段发出的口语气泡自动去掉末尾逗号，读起来更利落自然。",
      "conversation.presentation.strip_trailing_bubble_comma", [],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("strip_bubble_period", "voice_cadence", "口语短气泡去尾句号", "短单行口语去末尾单个句号，不碰代码网址且绝不改语音朗读。",
      "conversation.presentation.strip_trailing_bubble_period", [],
      { riskTier: "manual", badge: "需手动确认" }),
    cardDef("strip_action_brackets", "voice_cadence", "自动清理动作戏括号", "自动剥离冗余括号旁白与动作戏描述，告别生硬 AI 剧本感。",
      "conversation.presentation.strip_action_brackets_enabled", [],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("reply_length_pref", "voice_cadence", "回复篇幅与风格微切面", "按偏好微调日常字数篇幅，并在闲聊轮次注入轻量风格切面。",
      "conversation.presentation.reply_length_preference",
      ["conversation.presentation.style_micro_facet_enabled"],
      { presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("attention_drift_axes", "voice_cadence", "话题联想与热络三轴", "平衡聊天联想活泼度、回扣收束与热络倾向，支持群聊单独覆盖。",
      "conversation.presentation.attention_drift_level",
      ["conversation.presentation.attention_anchor_policy", "conversation.presentation.attention_reaction_style",
        "conversation.presentation.group_attention_drift_level", "conversation.presentation.group_attention_anchor_policy",
        "conversation.presentation.group_attention_reaction_style"],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("inflight_burst_merge", "voice_cadence", "同人在途连发合并", "首泡发出前同一人连续补字补图时取消旧草稿合并回应，告别分叉。",
      "conversation.presentation.inflight_same_sender_burst_merge_enabled",
      ["conversation.presentation.inflight_same_sender_burst_window_seconds"],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("antirepeat_and_cadence", "voice_cadence", "防复读与开场去重", "短间隔跟进同一人防复读旧话，多轮开头句式自然去重防单调。",
      "conversation.presentation.same_target_antirepeat_enabled",
      ["conversation.presentation.passive_cadence_enabled", "conversation.presentation.passive_cadence_opener_diversity_enabled"],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("reply_quote_suite", "voice_cadence", "智能消息与跟楼引用", "群距 ≥2 或插话顶楼时自动引用对楼层，紧接上一句保持干净直回。",
      "conversation.presentation.reply_quote_enabled",
      ["conversation.presentation.reply_quote_policy", "conversation.presentation.group_auto_quote_policy",
        "conversation.presentation.reply_quote_group_enabled", "conversation.presentation.reply_quote_first_part_only",
        "conversation.presentation.reply_quote_skip_chars", "conversation.presentation.private_burst_probabilistic_quote_enabled"],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("expression_learning_quality", "voice_cadence", "表达学习净源与防复读", "只学本人手打纯文本、MMR 防近义口癖扎堆并支持满库择优软归档。",
      "expression.learning.mmr_diversity_enabled",
      ["expression.learning.top_level_text_only", "expression.learning.active_signal_limit", "expression.learning.auto_eviction_enabled"],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("expression_prereview_mode", "voice_cadence", "表达安全预审模式", "默认纯人工逐条审阅；手动切换后可试用批量或安全预审并 7 天回滚。",
      "expression.learning.prereview_mode", [],
      { riskTier: "manual", badge: "需手动确认" }),

    // === 2. 群聊分寸与玩梗 (15 张) ===
    cardDef("group_debounce", "group_social", "群聊情景防抖", "按群聊活跃节奏智能合并刷屏消息，既不抢话也不漏接。",
      "conversation.presentation.group_debounce_preset", [],
      { badge: "推荐", scopeHint: "group", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("group_air_guard", "group_social", "群聊硬节奏防话痨", "用硬性节奏配额约束密集连发，在热闹群里张弛有度不刷屏。",
      "conversation.presentation.group_air_guard_mode",
      ["conversation.presentation.group_air_guard_enabled"],
      { badge: "推荐", scopeHint: "group", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("group_natural_view", "group_social", "群聊自然旁听活跃度", "按概率静默观察群聊语境，适时自然搭话而不死板等点名。",
      "conversation.presentation.group_talk_value",
      ["conversation.presentation.group_natural_view_without_laya_enabled"],
      { scopeHint: "group", layaHubAnchor: "group_talk_value", presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("group_peer_and_eavesdrop", "group_social", "同辈视角与旁听防误认", "以群友同辈视角读群，未点名插话时不错当质问自己并省略冗余时间戳。",
      "conversation.presentation.group_laya_peer_framing_enabled",
      ["conversation.presentation.group_eavesdrop_non_recipient_framing_enabled",
        "conversation.presentation.group_zone_c_temporal_elision_enabled"],
      { badge: "推荐", scopeHint: "group", layaHubAnchor: "group_laya_peer_framing_enabled",
        presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("group_silence_and_freshness", "group_social", "自主静默与发前时效复检", "看懂不适合插嘴时可自然沉默，长回复发出前复核原话题是否已刷走。",
      "conversation.presentation.group_voluntary_silence_enabled",
      ["conversation.presentation.group_post_gen_freshness_gate_enabled"],
      { scopeHint: "group", layaHubAnchor: "group_voluntary_silence_enabled",
        presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("group_interject_rhythm", "group_social", "群聊主动插话与动态冷却", "支持傲娇克制等风格档位与动态衰减软上限，告别 2 次/天硬锁死。",
      "conversation.group_participation.group_interject_style_preset",
      ["conversation.group_participation.group_interject_dynamic_decay_enabled",
        "conversation.group_participation.group_interject_reply_now_threshold",
        "conversation.group_participation.group_interject_max_daily",
        "conversation.group_participation.group_interject_min_interval_minutes"],
      { scopeHint: "group", layaHubAnchor: "group_interject_style_preset",
        presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("group_repeat_interrupt", "group_social", "群复读跟风与人设打断", "由 Laya 识别队形氛围，自然跟读或用人设即兴图文混合打断复读。",
      "conversation.group_participation.group_repeat_decision_engine",
      ["conversation.group_participation.group_repeat_interrupt_mode",
        "conversation.group_participation.group_repeat_interrupt_media_strategy",
        "conversation.group_participation.group_repeat_laya_confidence_threshold",
        "conversation.group_participation.group_repeat_interrupt_cooldown_minutes"],
      { scopeHint: "group", layaHubAnchor: "group_repeat_decision_engine",
        presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("group_lurking_history", "group_social", "自托管群聊潜水历史", "本地无损持久化群潜水记录并严格增量注入，自动去重宿主重复历史。",
      "conversation.group_participation.group_lurking_history_enabled",
      ["conversation.group_participation.group_lurking_persist_max_messages",
        "conversation.group_participation.group_lurking_inject_max_messages",
        "conversation.group_participation.group_lurking_dedupe_host_icl"],
      { badge: "高感知", scopeHint: "group", presets: { natural_upgraded: false, geek_flagship: true } }),
    cardDef("group_vision_precache", "group_social", "群图预看图与防过期保鲜", "静默预看群图并 7 天 WebP 防链接过期，表情包 SHA-256 去重省费。",
      "conversation.group_participation.group_vision_caption_mode",
      ["conversation.group_participation.group_vision_sticker_policy",
        "conversation.group_participation.group_vision_coexistence_mode",
        "media.group_vision_thinking_effort"],
      { badge: "高感知", scopeHint: "group", presets: { natural_upgraded: false, geek_flagship: true } }),
    cardDef("post_reply_sticker", "group_social", "回复后配表情与独立延迟", "文字回复后 2–5.5 秒独立补发纯图表情气泡，零额外大模型调用。",
      "runtime.post_reply_sticker_enabled",
      ["runtime.post_reply_sticker_inline_after_text", "runtime.post_reply_sticker_placement_mode",
        "runtime.post_reply_sticker_min_score", "runtime.post_reply_sticker_probability"],
      { badge: "高感知", scopeHint: "group", layaHubAnchor: "runtime.post_reply_sticker_enabled",
        presets: { natural_upgraded: false, geek_flagship: true } }),
    cardDef("sticker_context_borrow", "group_social", "群聊顺手偷图与美学门禁", "按需借用近期群友梗图接梗，搭配向量画风美学门禁过滤违和图。",
      "runtime.post_reply_sticker_context_borrow_enabled",
      ["runtime.post_reply_sticker_aesthetic_gate_enabled", "runtime.post_reply_sticker_aesthetic_min_alignment"],
      { riskTier: "manual", badge: "需手动确认", scopeHint: "group", layaHubAnchor: "runtime.post_reply_sticker_enabled" }),
    cardDef("group_slang_context", "group_social", "群聊黑话词义与新词", "按当前群已确认黑话语境辅助理解，统计发现新词并过滤普通词。",
      "semantic.slang_auto_context_match_enabled",
      ["semantic.slang_contrast_filter_enabled", "semantic.slang_statistical_ngrams_enabled"],
      { scopeHint: "group", presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("super_poke_easter_egg", "group_social", "五连戳彩蛋与连戳节拍", "用 Laya 语义识别撒娇气氛触发五连戳彩蛋，自定义手指节奏不限死。",
      "poke.super_poke_enabled",
      ["poke.super_poke_trigger_mode", "poke.tool_max_times", "poke.tool_rate_limit_per_min",
        "poke.poke_pacing_min_ms", "poke.poke_pacing_max_ms"],
      { badge: "高感知", layaHubAnchor: "poke.super_poke_enabled", presets: { natural_upgraded: false, geek_flagship: true } }),
    cardDef("qq_pre_reply_reaction", "group_social", "QQ 回复前气泡贴表情", "收到 QQ 消息先贴应景气泡表情表达情绪或已读回执（依赖协议端）。",
      "qq_pre_reply_reaction.enabled",
      ["qq_pre_reply_reaction.picker_mode", "qq_pre_reply_reaction.semantics_mode", "qq_pre_reply_reaction.clear_after_reply"],
      { riskTier: "manual", badge: "需手动确认", layaHubAnchor: "qq_pre_reply_reaction.picker_mode" }),
    cardDef("qq_emoji_react_limits", "group_social", "QQ 主动贴表情上限与节拍", "默认 0 跟随 QQ 原生 20 枚上限，自由调节防风控频次与点击节拍。",
      "qq_emoji_react.max_per_turn",
      ["qq_emoji_react.max_per_message", "qq_emoji_react.group_rate_limit_per_min",
        "qq_emoji_react.pacing_min_ms", "qq_emoji_react.pacing_max_ms"],
      { presets: { natural_upgraded: false, geek_flagship: false } }),

    // === 3. 作息、主动与关系 (9 张) ===
    cardDef("true_sleep_hold", "life_proactive", "真睡到醒再补看私聊", "入睡后收到的普通私聊安心暂存，醒来后再自然汇总回应。",
      "role.life.rest_sleep_action", [],
      { badge: "推荐", scopeHint: "private", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("daily_planning_density", "life_proactive", "每日日程安排密度", "为角色生成均衡充实的日常安排，聊天更有真实生活流动感。",
      "role.state.planning_density", [],
      { badge: "推荐", scopeHint: "private", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("embodied_state_prose", "life_proactive", "第一人称体感状态融入", "以自然体感短语替代僵硬数值报表，让疲惫与心情自然流露。",
      "role.state.state_projection_style", [],
      { badge: "推荐", scopeHint: "private", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("proactive_compose_v2", "life_proactive", "主动消息多轮热续写", "复用前台完整角色档案与近期多轮缓存自然起草主动消息，支持连发。",
      "proactive.contact.compose_protocol",
      ["proactive.contact.enable_proactive_burst"],
      { badge: "推荐", scopeHint: "private", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("cross_platform_quiet", "life_proactive", "跨平台活跃防打扰", "另一端刚聊完自动静默 30 分钟，默认仅限已关联同人账号多用户安全。",
      "proactive.contact.cross_platform_quiet_seconds",
      ["proactive.contact.cross_platform_quiet_scope"],
      { badge: "推荐", scopeHint: "private", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("private_semantic_debounce", "life_proactive", "私聊语义补话判断", "由 Laya 识别对方话还没说完时短暂等待合并，减少抢话截断。",
      "conversation.presentation.private_debounce_semantic_mode", [],
      { scopeHint: "private", layaHubAnchor: "private_debounce_semantic_mode",
        presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("private_reply_decision", "life_proactive", "私聊接话与礼貌静默", "纯文本私聊时复用 Laya 判断立即回复、等待补充或礼貌收尾。",
      "conversation.presentation.private_reply_decision_enabled", [],
      { scopeHint: "private", layaHubAnchor: "private_reply_decision_enabled",
        presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("relationship_slow_burn", "life_proactive", "慢热攻略模式", "初期保持克制礼貌与自然试探，随真实互动逐步解锁信任与亲近。",
      "relationship.affect.relationship_slow_burn_enabled", [],
      { riskTier: "manual", badge: "需手动确认", scopeHint: "private" }),
    cardDef("self_profile_autonomy", "life_proactive", "Bot 主动更新 QQ 资料", "允许角色自主换 QQ 头像、个性签名、昵称或群名片（每项独立授权）。",
      "self_profile.proactive_enabled",
      ["self_profile.allow_avatar", "self_profile.allow_signature", "self_profile.allow_nickname", "self_profile.allow_group_card"],
      { riskTier: "manual", badge: "需手动确认" }),

    // === 4. 提速、省流与幕后 (12 张) ===
    cardDef("pre_first_token_steering", "perf_engine", "首字发出前实时补话打断", "思考期间同一人发补充消息立即合并重算，不再答非所问。",
      "runtime.pre_first_token_steering_enabled", [],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("thinking_empty_heal", "perf_engine", "纯思考空回复原地自愈", "推理模型耗尽额度未吐正文时保留思绪原地续写，告别白屏。",
      "model.thinking_empty_reply_continuation_enabled", [],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("background_temp_and_stream", "perf_engine", "后台锁温与流式思考策略", "默认关闭温度锁 0 且思考沿用主配置；即便手选锁温 0 也仅限纯客观结构化任务，绝不影响日记、主动与表达创作。",
      "model.background_temperature_locked",
      ["model.background_streaming_policy", "model.background_reasoning_policy"],
      { riskTier: "manual", badge: "需手动确认", presets: { natural_upgraded: false, geek_flagship: false } }),
    cardDef("trim_reasoning_cache", "perf_engine", "裁剪历史未签名思考省流", "剥离已完成历史轮次的未签名思考块，省 Token 且护前缀缓存。",
      "trim_historical_reasoning",
      ["keep_recent_reasoning_turns"],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("trim_signed_reasoning", "perf_engine", "裁剪历史签名思考（实验）", "仅在适配器明确支持时省略已完成纯聊天签名思考，默认关闭。",
      "trim_signed_historical_reasoning", [],
      { riskTier: "manual", badge: "需手动确认" }),
    cardDef("tool_result_compaction", "perf_engine", "工具折叠与 Epoch 批冻结", "按 Epoch 批量无损折叠已完成轮次超长工具输出并按需发现工具。",
      "runtime.tool_result_compaction_preset",
      ["runtime.tool_result_compaction_enabled", "runtime.tool_result_compaction_min_chars",
        "runtime.tool_result_compaction_max_chars", "runtime.tool_result_epoch_min_chars",
        "runtime.tool_result_epoch_min_items", "runtime.group_tool_discovery_enabled"],
      { badge: "推荐", presets: { natural_upgraded: true, geek_flagship: true } }),
    cardDef("kv_compaction_group", "perf_engine", "群聊热缓存异步对话压缩", "用量达模型上限 75% 时后台整理摘要，保留原始记录防爆窗。",
      "runtime.kv_history_compaction_group_enabled",
      ["runtime.kv_history_compaction_mode", "runtime.kv_history_compaction_trigger_ratio"],
      { badge: "高感知", presets: { natural_upgraded: false, geek_flagship: true } }),
    cardDef("kv_compaction_private", "perf_engine", "私聊热缓存异步对话压缩", "默认关闭以保护私聊高保真原文上下文，超长私聊可按需手选开启。",
      "runtime.kv_history_compaction_private_enabled", [],
      { riskTier: "manual", badge: "需手动确认" }),
    cardDef("layered_image_decay", "perf_engine", "多图分层清晰度衰减", "远期历史图片自动降清并图文互斥，大省视觉 Token 不丢近景高清。",
      "media.layered_image_decay_enabled",
      ["media.layered_image_active_max_edge"],
      { badge: "高感知", presets: { natural_upgraded: false, geek_flagship: true } }),
    cardDef("async_subagent_research", "perf_engine", "重检索异步后台协查", "重型联网与资料检索转入异步后台协查，主聊天队列零阻塞卡顿。",
      "runtime.async_subagent_research_enabled",
      ["runtime.async_subagent_max_concurrent", "runtime.async_subagent_timeout_seconds", "runtime.async_subagent_max_steps"],
      { badge: "高感知", presets: { natural_upgraded: false, geek_flagship: true } }),
    cardDef("group_banter_fast_path", "perf_engine", "群聊轻快纯聊与并行编排", "Laya 识别轻松闲聊时走低思考快通道提速接梗，可选并行富媒体编排。",
      "runtime.group_banter_fast_path_enabled",
      ["runtime.group_banter_fast_path_thinking_mode", "runtime.group_banter_fast_path_max_turns",
        "conversation.presentation.rich_send_orchestrator_enabled"],
      { badge: "高感知", scopeHint: "group", layaHubAnchor: "runtime.group_banter_fast_path_enabled",
        presets: { natural_upgraded: false, geek_flagship: true } }),
    cardDef("laya_lanes_and_storage", "perf_engine", "Laya 车道隔离与低 IO 调优", "前后台车道硬隔离 + 单次意图汇总加速，低配机可按需开启低 IO。",
      "laya.lane_isolation_enabled",
      ["laya.turn_intent_bundle_enabled", "laya.foreground_max_concurrency",
        "laya.followup_confidence_threshold", "storage.sqlite_low_io"],
      { badge: "推荐", layaHubAnchor: "turn_intent_bundle_enabled", presets: { natural_upgraded: true, geek_flagship: true } }),
  ]);

  const CARD_BY_ID = new Map(CAPABILITY_CARDS.map(card => [card.cardId, card]));
  const CARD_BY_PATH = new Map();
  for (const card of CAPABILITY_CARDS) {
    const bindCardPath = (rawPath, isSubField) => {
      const spec = lookupFieldByPath(rawPath);
      const canonical = spec?.canonicalPath || rawPath;
      const meta = Object.freeze({ cardId: card.cardId, categoryId: card.category, isSubField, card });
      if (!CARD_BY_PATH.has(canonical)) CARD_BY_PATH.set(canonical, meta);
      if (spec) {
        const groupDot = `${spec.group}.${spec.field}`;
        if (!CARD_BY_PATH.has(groupDot)) CARD_BY_PATH.set(groupDot, meta);
        for (const alt of spec.pathAliases || []) {
          if (alt && !CARD_BY_PATH.has(alt)) CARD_BY_PATH.set(alt, meta);
        }
      }
    };
    bindCardPath(card.primaryField, false);
    for (const sub of card.subFields) bindCardPath(sub, true);
  }

  // These permissions, models and personal preferences belong to their own
  // editors. Readiness cannot be inferred from a preset or from a saved flag.
  const RELATED_SETTINGS = [
    ["conversation.presentation.prompt_style_mode", "提示词风格", "自由、引导和约束各有用途。保留自定义文风与当前选择。"],
    ["conversation.presentation.enable_humanized_expression", "拟人表达提示", "单独控制表达提示，不替换你写的内容。"],
    ["conversation.presentation.group_high_intensity_enabled", "高强度硬收口", "与节奏判断分开。命中连续发言限制时，暂缓主动接话。"],
    ["conversation.presentation.group_air_guard_window_seconds", "群聊节奏观测时间", "统计最近回复次数的时间范围。"],
    ["conversation.presentation.group_air_guard_max_bot_replies", "连续回复参考值", "按群内节奏选择适合的上限。"],
    ["conversation.presentation.group_air_guard_cooldown_seconds", "密集接话收口期", "保留硬收口后的旁听时长。"],
    ["conversation.presentation.group_air_guard_polite_loop_limit", "客套收尾次数", "避免来回重复客套回复。"],
    ["conversation.busy_gate.busy_activity_keywords", "忙碌活动规则", "沿用现有规则，结合日程的可打断状态。"],
    ["expression.learning.group_application_enabled", "群聊表达习惯", "按场景选择已采纳且有权限使用的表达。"],
    ["expression.learning.private_application_enabled", "私聊表达习惯", "向量召回还需要可用的嵌入模型和适用规则。"],
    ["expression.learning.auto_adopt_enabled", "自动采纳表达规则", "决定哪些新规则可以跳过手动审核。应用预设会保留你的选择。"],
    ["expression.learning.auto_adopt_min_confidence", "自动采纳最低置信度", "开启自动采纳后，只有达到这个门槛的新规则才会直接启用。"],
    ["expression.learning.demoted_release_hours", "负反馈冷却期", "冷却结束后还需要新的高置信度样本。手动拒绝或停用的规则仍由你恢复。"],
    ["semantic.embedding_provider", "向量模型（嵌入）", "用于语义检索、词义对比和表情匹配。保留你选用的服务。"],
    ["semantic.slang_learning", "黑话自动学习", "群聊采集由你单独决定，预设不会替你开启。"],
    ["semantic.timeout_seconds", "语义检索超时", "控制可用向量服务的等待时间。"],
    ["semantic.batch_size", "语义索引批次", "按向量服务的容量设置。"],
    ["semantic.analysis_provider", "视觉与词义分析", "支持黑话学习与表情理解。"],
    ["semantic.analysis_timeout_seconds", "视觉分析超时", "保留现有分析时间预算。"],
    ["person.cross_window_awareness_enabled", "跨窗口近况", "按角色和来源权限筛选，不自动扩大共享范围。"],
    ["conversation.group_participation.enable_group_behavior_learning", "学习群聊互动习惯", "只记录本群已认证成员的互动习惯，由你选择是否允许学习。"],
    ["conversation.group_participation.enable_group_behavior_imitation", "允许自然参与互动", "回复群聊时可参考学到的互动习惯。可用范围还取决于群聊工具档位。"],
    ["conversation.group_participation.enable_group_behavior_feedback", "学习互动对象的反馈", "结合发言后的真实反应调整习惯。保留当前授权。"],
    ["conversation.group_participation.group_behavior_guidance", "互动偏好与边界", "按群聊需要填写，保留已有要求。"],
    ["conversation.presentation.group_tool_profile", "群聊工具档位", "按需选择完整、常用或精简工具。精简档会限制可用的外部工具。"],
    ["conversation.group_participation.enable_group_topic_threads", "群聊话题线索", "短编号、话题整理和防重复属于运行逻辑。"],
    ["conversation.presentation.voice_enabled", "语音回复", "需要已配置的语音服务和相应的投递方式。"],
    ["conversation.presentation.passive_cadence_engine", "对话节奏判断", "按本轮实际可用的判断通道运行。"],
    ["expression.reaction.embedding_backfill_enabled", "表情向量与语义匹配", "表情、群聊熟词和黑话理解取决于可用材料与语义服务。"],
    ["cep.role_identity.read", "扩展同频 · 角色公开资料与头像", "CEP 默认 5 项同频之一：同步展示名与公开头像，不读取人设原文。"],
    ["cep.role_context.read", "扩展同频 · 生活、日程与实况天气", "CEP 默认 5 项同频之一：共享今日日程、睡眠与实况天气。"],
    ["cep.external_state.write", "扩展同频 · 同步地图位置足迹", "CEP 默认 5 项同频之一：写入当前位置足迹，过期自动失效。"],
    ["cep.room_state.sync", "扩展同频 · 双向同步室内房间", "CEP 默认 5 项同频之一：小屋与地图间双向同步室内布局与风格。"],
    ["cep.device_context.read", "扩展同频 · 读取手机定位与设备近况", "CEP 默认 5 项同频之一（含手机定位）：共享设备在场与实时位置。"],
    ["decision.harassment.judge_enabled", "防骚扰 4 分类语义分诊", "自动区分正常聊天、熟人玩笑、越界试探与明确骚扰，减少误伤。"],
    ["decision.harassment.judge_threshold", "防骚扰语义判定灵敏度", "按当前私聊场景微调语义边界判定门槛。"],
  ];

  const BUILTIN_SAFEGUARDS = Object.freeze([
    Object.freeze({
      id: "group_vision_and_isolation",
      badge: "已内置生效",
      title: "群聊自然视野与防串人组",
      summary: "Laya 群聊上下文视野扩至 18 条真实昵称时间线、同群焦点流跨发言者共享（私聊仍硬隔离）、跨人打断隔离、跨人插话首泡自动引用、`[mN]` 跨人精准引用及静默窥屏/等待复核闭环。",
    }),
    Object.freeze({
      id: "emotional_and_delivery_care",
      badge: "已内置生效",
      title: "情感护航与断句防截断",
      summary: "低落情绪时不再误静音语音陪伴，流式分段防截断保护与群聊表情包发送记忆回写自动生效，拒绝机械出戏拒答。",
    }),
    Object.freeze({
      id: "expression_pin_and_archive",
      badge: "已内置生效",
      title: "表达规则置顶锁与软归档找回",
      summary: "支持在「表达规则」页为喜爱口癖加置顶星标锁（免自动淘汰），满额软归档规则保留在「已停用」中可随时恢复。",
      nav: "#manage/learning/signals",
      navLabel: "管理表达规则",
    }),
    Object.freeze({
      id: "cache_prefix_and_dedup",
      badge: "已内置生效",
      title: "前缀缓存保护与双装去重省流",
      summary: "工具步数触顶时保持工具清单不变以守护 KV 缓存前缀；双装记忆伴侣时自动收敛重复后台反思，降低无效消耗。",
    }),
    Object.freeze({
      id: "runtime_resilience_and_hygiene",
      badge: "已内置生效",
      title: "作息防卡死、群消息清洗与防死循环",
      summary: "已内置修复睡眠过渡态卡死、群消息字典串外泄、结果感知型工具防死循环熔断，以及 `/reset` 后记忆伴侣残留串台，无需手动开关。",
    }),
    Object.freeze({
      id: "kv_cache_epoch_and_sticky_prefix",
      badge: "已内置生效",
      title: "KV-Cache 底层三件套与静态前缀保护",
      summary: "已完成 Epoch 检查点批量冻结（24,000 字 / 6 条）、QQ 空间 95 字紧凑延迟目录、后台任务共享前台粘性缓存键与群图极简思考解耦，自动大幅提升缓存命中率。",
    }),
    Object.freeze({
      id: "dual_track_homeostasis_and_sleep_guard",
      badge: "已内置生效",
      title: "方案 B 双轨生理稳态与 10 分钟护睡",
      summary: "内置活跃度与应激负荷双轨稳态恢复、午休压力平滑曲线以及活跃私聊 10 分钟聊中护睡守卫，告别“熬夜睡醒压力卡死”与聊到一半突然睡着。",
    }),
    Object.freeze({
      id: "five_axis_micro_emotion_and_expectation",
      badge: "已内置生效",
      title: "5 轴正交混合微情绪与单槽期待闭环",
      summary: "以 5 轴连续微情绪向量替代单调情绪标签，自然承接微情绪起伏与单槽期待，不污染前缀缓存。",
    }),
    Object.freeze({
      id: "proactive_v6_soul_and_group_addressee",
      badge: "已内置生效",
      title: "v6 主动灵魂引擎与群聊认人 / 防互刷",
      summary: "主动联系开启时自动启用三时段预算水库、两段式情绪余温、8–22 分钟微续念与呼吸锚；群聊内置 7 处认人归因修复与 Peer-Bot 防互刷熔断。",
    }),
  ]);

  // L4 Cross-Platform Ecosystem Sync Cards (strictly read-only guidance + deep links, ZERO cross-repo writes).
  const ECOSYSTEM_UPGRADE_LINKS = Object.freeze([
    Object.freeze({
      id: "mc",
      badge: "记忆插件",
      title: "记忆伴侣（我会牢牢记住你）",
      subtitle: "摘要校验超时、短句与切话题不跳过记忆、多轮联想与自然纠错",
      note: "闲时自然想起旧事的后台探针已内置自动运行；点击条目直达记忆插件配置，不跨库写入。",
      plugin: "astrbot_plugin_memory_companion",
      actionType: "plugin_config",
      items: Object.freeze([
        Object.freeze({
          path: "memory_capture.write_gate_async_timeout_seconds",
          label: "后台摘要质量检查等待上限",
          recommended: "4.5 秒（推荐）",
          hint: "兼顾及时入库与抗抖动，降低慢网关超时漏记。",
          keywords: Object.freeze(["写门控", "异步超时", "记忆写入"]),
        }),
        Object.freeze({
          path: "conversation_memory_advanced.suppress_memory_on_low_information",
          label: "短句寒暄时不跳过长期记忆",
          recommended: "关闭跳过（推荐）",
          hint: "解除对「好呀 / 嗯嗯 / 我睡了」等日常短句的过度跳过。",
          keywords: Object.freeze(["低信息", "抑制", "false"]),
        }),
        Object.freeze({
          path: "conversation_memory_advanced.suppress_memory_on_topic_shift",
          label: "切换新话题时不跳过长期记忆",
          recommended: "关闭跳过（推荐）",
          hint: "自然跳转话题时照常检索并提取相关记忆，不会突然失忆。",
          keywords: Object.freeze(["切话题", "抑制", "false"]),
        }),
        Object.freeze({
          path: "retrieval.multi_turn_window_enabled",
          label: "结合最近几条消息自然联想",
          recommended: "建议开启",
          hint: "把连发的几句短消息合起来理解意图，告别碎片漏想起。",
          keywords: Object.freeze(["多消息窗口", "聚合检索", "true"]),
        }),
        Object.freeze({
          path: "retrieval.csls_hubness_enabled",
          label: "防老记忆霸榜",
          recommended: "建议开启",
          hint: "压低泛泛而谈的老印象权重，让贴合当下细节的记忆排在前面。",
          keywords: Object.freeze(["CSLS", "枢纽度", "去偏", "霸榜"]),
        }),
        Object.freeze({
          path: "retrieval.fuzzy_correction_enabled",
          label: "自然语言改记忆与忘掉旧事",
          recommended: "建议开启",
          hint: "直接说「我不爱吃香菜了」或「忘掉那件记错的事」，经你确认后安全更新并刷新画像。",
          keywords: Object.freeze(["模糊纠错", "忘掉旧记忆", "画像联动"]),
        }),
        Object.freeze({
          path: "recall_gate.mode",
          label: "回忆触发方式（协同闲时自然联想）",
          recommended: "智能自动（推荐）",
          hint: "按当下语境智能判断是否触发长期回忆，搭配闲时自然联想保持长程鲜活。",
          keywords: Object.freeze(["EVT", "背景探针", "回忆检索", "auto"]),
        }),
        Object.freeze({
          path: "persona_memory.person_card_render_style",
          label: "记忆一句话活人印象（去报表化人物卡）",
          recommended: "活人印象优先（推荐 · 1 键可切经典）",
          hint: "以一句鲜活自然的人物印象取代冰冷的键值报表卡片，让回忆更有温度。",
          keywords: Object.freeze(["活人印象", "一句话印象", "去报表化", "impression_first", "person_card_render_style"]),
        }),
        Object.freeze({
          path: "memory_injection.group_multi_peer_cards_enabled",
          label: "群聊多参与者人物关系卡片",
          recommended: "建议开启（群聊进阶）",
          hint: "按发言者独立维护群聊关系印象与互动档案，避免多人记忆混成一团。",
          keywords: Object.freeze(["多人卡片", "群聊档案", "group_multi_peer_cards_enabled"]),
        }),
        Object.freeze({
          path: "retrieval_advanced.graph_ppr_hub_debias_enabled",
          label: "知识图谱 PPR 高频中心去偏",
          recommended: "建议开启",
          hint: "个性化 PageRank 压制高频泛化节点霸榜，让细节记忆更精准浮现。",
          keywords: Object.freeze(["PPR", "枢纽去偏", "图谱去偏", "graph_ppr_hub_debias_enabled"]),
        }),
        Object.freeze({
          path: "retrieval_advanced.graph_ppr_synonym_bridges_enabled",
          label: "知识图谱语义近义桥接边",
          recommended: "建议开启",
          hint: "自然桥接昵称、别称与近义说法，换种问法也能准确想起旧事。",
          keywords: Object.freeze(["同义桥接", "同义词联想", "graph_ppr_synonym_bridges_enabled"]),
        }),
        Object.freeze({
          path: "memory_capture.write_time_dedup_enabled",
          label: "写入期极性安全向量去重合并",
          recommended: "建议开启",
          hint: "入库时自动合并近重复表述且严格保护肯定/否定极性不混并。",
          keywords: Object.freeze(["写入去重", "近重复合并", "write_time_dedup_enabled"]),
        }),
        Object.freeze({
          path: "retrieval_advanced.warm_impression_recall_enabled",
          label: "暖摘要印象联想补全",
          recommended: "建议开启",
          hint: "检索时结合暖印象摘要温和补全语境线索，减少断片感。",
          keywords: Object.freeze(["暖印象", "印象联想", "warm_impression_recall_enabled"]),
        }),
        Object.freeze({
          path: "maintenance_decay.semantic_clustering_enabled",
          label: "睡眠衰减向量语义聚类",
          recommended: "建议开启",
          hint: "夜间整理阶段按语义簇归并零散片段，保持长程记忆清晰紧凑。",
          keywords: Object.freeze(["语义聚类", "睡眠衰减", "semantic_clustering_enabled"]),
        }),
        Object.freeze({
          path: "private_companion_bridge.cross_window_emotional_continuity_enabled",
          label: "跨窗口情绪连续性联动",
          recommended: "建议开启",
          hint: "让陪伴插件与记忆插件之间的情绪基调自然衔接不断层。",
          keywords: Object.freeze(["情绪连续性", "跨窗口情绪", "cross_window_emotional_continuity_enabled"]),
        }),
        Object.freeze({
          path: "retrieval_advanced.sq8_quantization_mode",
          label: "2 阶段 SQ8 标量量化检索加速",
          recommended: "自动开启（推荐）",
          hint: "低内存高吞吐向量粗排加速，大幅降低长程记忆库内存占用。",
          keywords: Object.freeze(["SQ8", "标量量化", "磁盘量化", "sq8_quantization_mode"]),
        }),
        Object.freeze({
          path: "memory_summary.window_split_by_day",
          label: "跨自然日自动切分记忆总结",
          recommended: "建议开启",
          hint: "按自然日边界清晰分段总结对话，方便回溯「昨天 / 上周」事件。",
          keywords: Object.freeze(["按日切分", "跨日总结", "window_split_by_day"]),
        }),
        Object.freeze({
          path: "retrieval_advanced.dual_pool_reservation_enabled",
          label: "授权群保底私聊回忆槽",
          recommended: "建议开启",
          hint: "在热闹群聊中保留私聊核心回忆配额，不被群聊高频噪声淹没。",
          keywords: Object.freeze(["双池保底", "私聊槽", "dual_pool_reservation_enabled"]),
        }),
        Object.freeze({
          path: "conversation_memory_advanced.trusted_group_recent_private_mode",
          label: "信任群承接近期私聊（需手动确认）",
          recommended: "默认关闭（按需手动开启）",
          hint: "跨作用域隐私边界开关：仅在明确信任的群聊且开启脱敏护栏时按需开启。",
          keywords: Object.freeze(["信任群", "跨窗私聊", "trusted_group_recent_private_mode"]),
        }),
      ]),
    }),
    Object.freeze({
      id: "map",
      badge: "陪伴地图",
      title: "陪伴地图（Map Companion）",
      subtitle: "跟随小屋主题皮肤、3D 立体建筑、房屋联动与状态同步",
      note: "磨砂玻璃浮层与小屋实况天气同源已默认内置生效；点击直达陪伴地图配置。",
      plugin: "astrbot_plugin_map_companion",
      actionType: "plugin_config",
      items: Object.freeze([
        Object.freeze({
          path: "visual.ui_theme",
          label: "地图界面跟随小屋主题皮肤",
          recommended: "跟随小屋主题",
          hint: "与陪伴小屋亮/暗色和皮肤配色无缝联动。",
          keywords: Object.freeze(["auto_follow_cottage", "主题皮肤"]),
        }),
        Object.freeze({
          path: "visual.default_map_style",
          label: "3D 城市建筑建模视图",
          recommended: "3D 立体建筑",
          hint: "默认展示立体 3D 城市建筑建模与柔和光影。",
          keywords: Object.freeze(["3d_buildings", "建筑建模"]),
        }),
        Object.freeze({
          path: "autonomy.sync_cottage_house_style",
          label: "房屋样式与小屋同步",
          recommended: "建议开启",
          hint: "地图家园外观自动呼应陪伴小屋房间风格。",
          keywords: Object.freeze(["房屋同步", "true"]),
        }),
        Object.freeze({
          path: "advanced_server.enable_companion_bridge",
          label: "开启陪伴小屋联动桥接",
          recommended: "建议开启",
          hint: "共享头像、日程、天气、位置足迹与室内房间状态。",
          keywords: Object.freeze(["CEP", "同频桥接", "true"]),
        }),
        Object.freeze({
          path: "visual.character_avatar_mode",
          label: "角色头像自动同频",
          recommended: "自动同步头像",
          hint: "自动拉取小屋角色公开头像用于地图标记。",
          keywords: Object.freeze(["auto_sync", "头像同频"]),
        }),
      ]),
    }),
    Object.freeze({
      id: "core",
      badge: "主控制台",
      title: "AstrBot 主控制台（知识库）",
      subtitle: "知识库混合检索与自动超时黄金区间",
      note: "属于 AstrBot 核心配置，小屋只提供路径指引与一键复制，不直接改写主控配置。",
      plugin: "",
      actionType: "copy_path",
      items: Object.freeze([
        Object.freeze({
          path: "kb_retrieval_mode",
          copyText: "kb_retrieval_mode",
          label: "知识库混合检索模式",
          recommended: "智能混合检索（推荐）",
          hint: "语义向量 + 关键词双路融合，兼顾专有名词与自然问句。",
          keywords: Object.freeze(["hybrid", "知识库", "混合检索"]),
        }),
        Object.freeze({
          path: "kb_auto_timeout_seconds",
          copyText: "kb_auto_timeout_seconds",
          label: "知识库自动检索超时",
          recommended: "7.0 秒（推荐 6–8 秒）",
          hint: "避免慢速知识库拖垮整轮对话回复响应。",
          keywords: Object.freeze(["知识库超时", "检索超时"]),
        }),
      ]),
    }),
    Object.freeze({
      id: "android",
      badge: "安卓端",
      title: "陪伴空间安卓端（Companion Space）",
      subtitle: "息屏语音通话保活与首页 / 桌面小组件日程胶囊",
      note: "请在「陪伴空间 App → 设置 → 顶部搜索框」粘贴已复制的关键词一键定位。",
      plugin: "",
      actionType: "copy_path",
      items: Object.freeze([
        Object.freeze({
          path: "together.background_voice_fgs_enabled",
          copyText: "息屏通话",
          anchorKey: "APP_CALL_BACKGROUND_SERVICE",
          label: "息屏语音通话前台保活",
          recommended: "建议开启 · App 内搜「息屏通话」",
          hint: "锁屏或切后台时保持一起房间语音通话稳定不断流。",
          keywords: Object.freeze(["息屏通话", "前台保活", "语音保活"]),
        }),
        Object.freeze({
          path: "home.show_cottage_schedule_capsule",
          copyText: "桌面日程",
          anchorKey: "APP_HOME_COTTAGE_SCHEDULE_CAPSULE",
          label: "首页与小组件小屋日程胶囊",
          recommended: "建议开启 · App 内搜「桌面日程」",
          hint: "在手机首页与桌面直观查看角色今日作息与当前活动。",
          keywords: Object.freeze(["桌面日程", "日程胶囊", "小组件日程"]),
        }),
      ]),
    }),
  ]);
  const AUTO_ACTIVE_CAPABILITIES = RELATED_SETTINGS.map(([, label]) => label);
  const EXPERIENCE_GROUP_LABELS = Object.freeze({
    [REPLY]: "对话与表达节奏",
    [GROUP_PART]: "群聊主动插话与参与",
    [CONTACT]: "主动联系与防打扰",
    [LIFE]: "作息与睡眠策略",
    [STATE]: "日程与状态融入",
    [EXPRESSION]: "表达习惯学习",
    [AFFECT]: "互动情绪与慢热关系",
    [LAYA_CFG]: "Laya 决策引擎",
    [MODEL_RT]: "模型容错、视觉与后台协查",
    [BUDGET]: "工具检索与结果折叠",
    [LAYA]: "回复后表情与偷图",
    [POKE]: "戳一戳与五连戳彩蛋",
    [QQ_PRE]: "QQ 回复前气泡回应",
    [QQ_REACT]: "QQ 主动气泡贴表情",
    [SEMANTIC]: "群聊词义与上下文",
  });
  const EXPERIENCE_FIELD_LABELS = Object.freeze({
    ...Object.fromEntries(EXPERIENCE_FIELDS.map(item => [item.field, item.label])),
    ...DEBOUNCE_LABELS,
    private_debounce_enabled: "私聊防抖", private_debounce_text_enabled: "私聊文字防抖",
    private_debounce_semantic_enabled: "启用语义补话（旧版）",
    sleep_enabled: "昼夜睡眠作息", enable_rest_reply_simulation: "私聊休息时段回复判定",
    planning_enabled: "每日日程规划", calendar_enabled: "日历",
    enable_group_interjection: "允许主动插话",
    slang_enabled: "群聊黑话目录", slang_learning: "黑话自动学习",
  });
  const EXPERIENCE_VALUE_LABELS = Object.freeze({
    streaming_mode: Object.freeze({
      incremental: "边生成边分段发送（推荐）",
      buffered: "收齐后分段发送（经典）",
    }),
    background_streaming_policy: Object.freeze({
      inherit: "跟随主配置（推荐 · 保持流式）",
      on: "强制流式保活",
      off: "关闭流式（可选非流式）",
    }),
    background_reasoning_policy: Object.freeze({
      inherit: "跟随主模型提供商（推荐）",
      smart: "智能省流",
      low: "低思考省流",
      off: "尽量关闭思考",
    }),
    group_vision_thinking_effort: Object.freeze({
      minimal: "极简思考 minimal（推荐）",
      low: "低思考 low",
      off: "关闭思考 off",
      follow: "跟随主模型",
      medium: "中等思考 medium",
      high: "高思考 high",
    }),
    prereview_mode: Object.freeze({
      manual: "纯人工逐条审阅（默认 · 最稳妥）",
      batch_assisted: "批量辅助预审（7 天可回滚）",
      safe_auto_trial: "安全自动预审试用（7 天可回滚）",
    }),
    part_gap_mode: Object.freeze({
      fixed: "固定间隔（0ms 即按模型输出速度）",
      random: "随机自然停顿",
      log: "按文本长度调节",
    }),
    super_poke_trigger_mode: Object.freeze({
      laya_semantic: "Laya 语义识别（推荐）",
      hybrid: "语义 + 概率混合",
      probability: "仅固定概率",
    }),
    post_reply_sticker_placement_mode: Object.freeze({
      after_text: "文字后补发",
      natural_mixed: "自然混排（推荐）",
    }),
    group_banter_fast_path_thinking_mode: Object.freeze({
      inherit: "沿用主模型默认",
      low: "低思考（推荐）",
      minimal: "极简思考（更快）",
      off: "关闭思考（纯直出）",
    }),
    group_repeat_interrupt_mode: Object.freeze({
      pool: "多句轮换（零消耗）",
      llm: "人设即兴",
      hybrid: "混合模式（推荐）",
    }),
    group_repeat_decision_engine: Object.freeze({
      probability: "固定概率（旧默认）",
      auto_jev: "自动优先 Laya（推荐）",
      laya_only: "仅 Laya 语义",
    }),
    group_repeat_interrupt_media_strategy: Object.freeze({
      image_only: "仅发打断图",
      mixed: "图文随机混发（推荐）",
      text_then_image: "先字后图连击",
    }),
    kv_history_compaction_mode: Object.freeze({
      warm_llm: "热缓存陪伴摘要（推荐）",
      extractive: "零成本原文摘录",
    }),
    picker_mode: Object.freeze({
      auto_jev: "自动优先 Laya（推荐）",
      hybrid: "语义混合",
      embedding: "向量匹配",
      static: "固定表情",
    }),
    semantics_mode: Object.freeze({
      auto: "双轨自动（推荐）",
      emotional_keep: "情绪贴表情保留",
      processing_ack: "思考中回执",
    }),
    group_debounce_preset: Object.freeze({
      off: "关闭防抖",
      standard: "标准合并（经典）",
      smart_natural: "智能自然（群聊情景防抖）",
      speaker_burst: "按发言人防抖",
      group_burst: "同题合并防抖",
      custom: "高级自定义",
    }),
    group_air_guard_mode: Object.freeze({
      prompt_hint: "温和提示（经典）",
      hard_debt: "硬节奏防话痨",
    }),
    reply_quote_policy: Object.freeze({
      classic: "经典固定",
      smart_gap: "智能距离引用（旧版）",
      probabilistic: "自然距离引用（按楼层与间隔灵动决定）",
      smart_pushed: "智能跟楼引用（有人插话自动引用）",
    }),
    group_auto_quote_policy: Object.freeze({
      auto: "自动（默认）",
      probabilistic: "自然距离引用（按楼层与间隔灵动决定）",
      smart_pushed: "智能跟楼引用（有人插话自动引用）",
      always: "总是引用",
      never: "从不自动引用",
    }),
    reply_length_preference: Object.freeze({
      compact_chat: "碎片短聊",
      concise: "简短聊天感",
      balanced: "自然适中",
      detailed: "细致展开",
      custom: "自定义",
    }),
    attention_drift_level: Object.freeze({
      off: "关闭（稳重直答）",
      subtle: "轻微联想",
      lively: "活泼吐槽",
      scattered: "跳跃联想（思维活跃发散）",
    }),
    attention_anchor_policy: Object.freeze({
      strict: "严谨收束（紧扣原话头）",
      balanced: "自然收束（聊完轻巧拉回）",
      loose: "随性延展（顺着新话头聊开）",
    }),
    attention_reaction_style: Object.freeze({
      off: "关闭（经典默认）",
      reserved: "克制内敛",
      natural: "自然互动",
      lively: "活泼热络",
    }),
    group_interject_style_preset: Object.freeze({
      classic: "经典静态（旧默认）",
      tsundere_restrained: "傲娇高冷克制档",
      natural_peer: "自然群友",
      lively_peer: "活跃接梗",
      custom: "自定义",
    }),
    private_debounce_semantic_mode: Object.freeze({
      off: "关闭",
      onnx: "本地 ONNX 语义防抖",
      laya: "Laya 语义补话",
    }),
    rest_sleep_action: Object.freeze({
      defer_15m: "延后 15 分钟（经典）",
      hold_until_wake: "真睡到醒再补看",
    }),
    planning_density: Object.freeze({
      sparse: "简约留白（1–3 项）",
      balanced: "均衡日常（4–6 项）",
      full_day: "充实全天（6–10 项）",
    }),
    state_projection_style: Object.freeze({
      structured: "结构化状态（默认）",
      embodied_prose: "第一人称体感短语",
    }),
    tool_result_compaction_preset: Object.freeze({
      off: "关闭",
      conservative_lossless: "保守无损折叠（可回查原文）",
    }),
    cross_platform_quiet_scope: Object.freeze({
      off: "关闭跨平台防打扰",
      linked_only: "仅已关联同人账号（推荐 · 多用户安全）",
      same_role_private: "同角色全部私聊（仅限单人自用 Bot）",
    }),
    compose_protocol: Object.freeze({
      reactive_continuation_v2: "多轮热续写（推荐·复用前台缓存与语感）",
      legacy_json: "经典结构化 JSON",
    }),
  });

  /* 三层渐进式视图字段归属：由 EXPERIENCE_FIELDS 单行声明自动派生，杜绝漏登记。 */
  const EXTRA_STATIC_FIELD_TIERS = Object.freeze({
    "conversation.presentation": Object.freeze({
      max_segments: "core",
    }),
    "image.output": Object.freeze({
      chat_image_enabled: "core",
    }),
    life: Object.freeze({
      timezone_mode: "core",
      timezone: "core",
      sleep_timezone: "expert",
    }),
    "proactive.contact": Object.freeze({
      quiet_timezone: "expert",
    }),
    "role.state": Object.freeze({
      planning_timezone: "core",
    }),
  });

  function buildExperienceFieldTiers() {
    const map = {};
    const put = (group, key, tier) => {
      if (!group || !key || !tier) return;
      if (!map[group]) map[group] = {};
      map[group][key] = tier;
    };
    for (const [group, fields] of Object.entries(EXTRA_STATIC_FIELD_TIERS)) {
      for (const [key, tier] of Object.entries(fields)) put(group, key, tier);
    }
    for (const item of EXPERIENCE_FIELDS) {
      const tier = item.tier || "advanced";
      put(item.group, item.field, tier);
      const dot = item.canonicalPath.lastIndexOf(".");
      if (dot > 0) {
        const storageGroup = item.canonicalPath.slice(0, dot);
        const storageKey = item.canonicalPath.slice(dot + 1);
        put(storageGroup, storageKey, tier);
        if (storageGroup === "model") put("models.surface", storageKey, tier);
        if (storageGroup === "laya") put("decision.laya", storageKey, tier);
      } else {
        put("plugin_config", item.canonicalPath, tier);
      }
    }
    return Object.freeze(Object.fromEntries(
      Object.entries(map).map(([group, fields]) => [group, Object.freeze(fields)])
    ));
  }

  const EXPERIENCE_FIELD_TIERS = buildExperienceFieldTiers();

  const GROUP_TIER_ALIASES = Object.freeze({
    "conversation.image_output": "image.output",
    "role.life": "life",
    "host.laya_runtime": "runtime",
    "host.group_tool_budget": "runtime",
    "host.poke": "poke",
    "host.qq_pre_reply_reaction": "qq_pre_reply_reaction",
    "host.qq_emoji_react": "qq_emoji_react",
    "models.surface": "model",
    "decision.laya": "laya",
  });

  function resolveExperienceFieldTier(group, fieldName) {
    if (!group) return "";
    if (!fieldName) {
      const byPath = lookupFieldByPath(group);
      return byPath ? byPath.tier : "";
    }
    const direct = EXPERIENCE_FIELD_TIERS[group];
    if (direct && Object.hasOwn(direct, fieldName)) return direct[fieldName];
    const canonicalGroup = GROUP_TIER_ALIASES[group] || group;
    const table = EXPERIENCE_FIELD_TIERS[canonicalGroup];
    if (table && Object.hasOwn(table, fieldName)) return table[fieldName];
    const byLookup = lookupFieldByPath(group, fieldName);
    return byLookup ? byLookup.tier : "";
  }

  function registerExperienceFieldTiers(tiersApi = (typeof window !== "undefined" ? window.CompanionConfigTiers : null)) {
    if (!tiersApi || typeof tiersApi !== "object") return false;
    if (typeof tiersApi.registerFieldTiers === "function") {
      try {
        tiersApi.registerFieldTiers(EXPERIENCE_FIELD_TIERS);
        return true;
      } catch (_) {}
    }
    if (tiersApi.FIELD_TIERS && typeof tiersApi.FIELD_TIERS === "object" && !Object.isFrozen(tiersApi.FIELD_TIERS)) {
      for (const [group, fields] of Object.entries(EXPERIENCE_FIELD_TIERS)) {
        const existing = tiersApi.FIELD_TIERS[group];
        if (!existing || typeof existing !== "object" || Object.isFrozen(existing)) {
          tiersApi.FIELD_TIERS[group] = { ...(existing || {}), ...fields };
        } else {
          Object.assign(existing, fields);
        }
      }
    }
    if (typeof tiersApi.classifyField === "function" && !tiersApi.classifyField.__companionExperienceTiersBound) {
      const originalClassify = tiersApi.classifyField.bind(tiersApi);
      const wrappedClassify = function classifyFieldWithExperienceTiers(input) {
        if (input && typeof input === "object") {
          const override = resolveExperienceFieldTier(input.group, input.field);
          if (override) return override;
        }
        return originalClassify(input);
      };
      wrappedClassify.__companionExperienceTiersBound = true;
      try { tiersApi.classifyField = wrappedClassify; } catch (_) {}
    }
    return true;
  }

  function isMonotonicHigher(field, currentVal, targetVal) {
    const order = MONOTONIC_TIERS[field];
    if (!order || currentVal == null || targetVal == null) return false;
    const curRank = Object.hasOwn(order, String(currentVal)) ? order[String(currentVal)] : -1;
    const targetRank = Object.hasOwn(order, String(targetVal)) ? order[String(targetVal)] : -1;
    return curRank >= 0 && targetRank >= 0 && curRank > targetRank;
  }

  /* === 撤销快照：内存 + localStorage 双写（跨页面刷新不丢，按实例+操作者+作用域隔离） === */
  const UNDO_STORAGE_PREFIX = `companion.experience.undo.v${EXPERIENCE_VERSION}:`;
  const UNDO_TTL_MS = 24 * 60 * 60 * 1000;
  const undoByScope = new Map();
  let cachedLive = { scopeKey: "", status: null, updatedAt: 0, promise: null, consecutiveUncertain: 0 };
  let lastBroadcastSig = "";
  const listeners = new Set();

  function undoStorageKey(scopeKey) {
    return UNDO_STORAGE_PREFIX + scopeKey;
  }

  function saveUndoSnapshot(scopeKey, snap) {
    if (!scopeKey || !snap?.entries?.length) return;
    const record = { ...snap, version: EXPERIENCE_VERSION, scopeKey, savedAt: snap.savedAt || Date.now() };
    undoByScope.set(scopeKey, record);
    try { window.localStorage?.setItem(undoStorageKey(scopeKey), JSON.stringify(record)); } catch {}
  }

  function deleteUndoSnapshot(scopeKey) {
    undoByScope.delete(scopeKey);
    try { window.localStorage?.removeItem(undoStorageKey(scopeKey)); } catch {}
  }

  // Never interpret browser storage as an arbitrary configuration write.
  const undoKeys = new Set(EXPERIENCE_FIELDS.flatMap(item => [
    item.itemKey, ...(item.compounds || []).map(key => rowItemKey(item.group, key)),
  ]));
  function validUndoEntry(entry) {
    if (!entry?.expectedToken || typeof entry.expectedToken !== "string"
      || !entry.previous || !Array.isArray(entry.reset)) return false;
    const keys = [...Object.keys(entry.previous), ...entry.reset];
    if (!keys.length || new Set(keys).size !== keys.length ||
        !keys.every(key => typeof key === "string" && undoKeys.has(rowItemKey(entry.group, key)))) return false;
    if ((entry.group === "life" || entry.group === AFFECT) && entry.layer !== "window") return false;
    if ((entry.group === STATE || entry.group === REPLY) && !["role", "window"].includes(entry.layer)) return false;
    return Object.values(entry.previous).every(value =>
      typeof value === "boolean" || Number.isFinite(value) || (typeof value === "string" && value.length <= 80));
  }

  function loadUndoSnapshot(scopeKey) {
    if (!scopeKey) return null;
    let record = undoByScope.get(scopeKey);
    if (!record) {
      try { record = JSON.parse(window.localStorage?.getItem(undoStorageKey(scopeKey)) || "null"); } catch {}
    }
    if (!record) return null;
    if (record.version !== EXPERIENCE_VERSION || record.scopeKey !== scopeKey ||
        !Number.isFinite(record.savedAt) || Date.now() - record.savedAt > UNDO_TTL_MS ||
        !Array.isArray(record.entries) || !record.entries.length || !record.entries.every(validUndoEntry)) {
      deleteUndoSnapshot(scopeKey);
      return null;
    }
    undoByScope.set(scopeKey, record);
    return record;
  }
  function liveStatusSignature(scopeKey, status, undo) {
    const s = status || {};
    return JSON.stringify([
      scopeKey || "",
      s.id || "",
      s.label || "",
      s.detail || "",
      Boolean(s.uncertain),
      Number(s.observed || 0),
      Number(s.matchedNatural || 0),
      Number(s.matchedClassic || 0),
      Number(s.higherCount || 0),
      undo?.batchId || "",
      Array.isArray(undo?.entries) ? undo.entries.length : 0,
    ]);
  }

  function notifyListeners({ force = false } = {}) {
    const undo = getLastExperienceUndo();
    const sig = liveStatusSignature(activeScope(), cachedLive.status, undo);
    if (!force && sig === lastBroadcastSig) return false;
    lastBroadcastSig = sig;
    for (const listener of Array.from(listeners)) {
      try { listener({ status: cachedLive.status, undo }); } catch (_) {}
    }
    return true;
  }

  function subscribe(listener) {
    if (typeof listener !== "function") return () => {};
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  const product = () => (typeof window !== "undefined" ? window.CompanionProduct : null);
  const activeScope = () => {
    const p = product();
    const key = p?.scopeKey?.();
    if (!key) return "";
    const identity = p.identity?.();
    const target = p.target?.();
    return JSON.stringify([identity?.installation_id, identity?.operator_id, key, target?.target_id, target?.scope_kind]);
  };
  const req = (method, route, body) => {
    const p = product();
    if (typeof p?.request === "function") return p.request(method, route, body, { bypassCache: method === "GET" });
    const bridge = p?.bridgeNow?.() || (typeof window !== "undefined" ? window.AstrBotPluginPage : null);
    if (!bridge) return Promise.reject(new Error("bridge_unavailable"));
    return method === "GET" ? bridge.apiGet(route, body) : bridge.apiPost(route, body);
  };
  const opKey = prefix => (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? `${prefix}-${crypto.randomUUID()}`
    : `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`);

  function formatExperienceValue(fieldName, value) {
    if (fieldName === "post_reply_sticker_inline_after_text" && typeof value === "boolean") {
      return value ? "附在文字气泡内同发（经典）" : "独立延迟纯图气泡（2–5.5秒 · 推荐）";
    }
    if (typeof value === "boolean") return value ? "开启" : "关闭";
    if (fieldName === "keep_recent_reasoning_turns" && Number.isFinite(value)) {
      return Number(value) === 0 ? "0 轮（推荐 · 护 KV 缓存）" : `保留近 ${value} 轮`;
    }
    if (fieldName === "tool_result_epoch_min_chars" && Number.isFinite(value)) {
      return Number(value) === 0 ? "0 字（即时折叠）" : `${Number(value).toLocaleString("en-US")} 字`;
    }
    if (fieldName === "tool_result_epoch_min_items" && Number.isFinite(value)) {
      return `${value} 条工具结果`;
    }
    if (fieldName === "group_talk_value") {
      const n = Number(value);
      if (!Number.isFinite(n) || n <= 0) return "关闭（仅被叫到时回复）";
      if (n === 0.15) return "安静旁听（0.15）";
      if (n === 0.3) return "自然旁听（0.30 · 推荐）";
      if (n === 0.35) return "自然适中（0.35）";
      if (n === 0.6) return "热心活跃（0.60）";
      return `自然活跃度 ${n}`;
    }
    if (fieldName === "part_gap_ms") {
      const n = Number(value);
      if (Number.isFinite(n)) return n === 0 ? "0 毫秒（按模型输出速度零停顿）" : `${n} 毫秒`;
    }
    if (fieldName === "followup_confidence_threshold" && Number.isFinite(value)) {
      return Number(value) <= 0 ? "0%（关闭）" : `${value}%`;
    }
    if (fieldName === "foreground_max_concurrency" && Number.isFinite(value)) return `${value} 槽`;
    if (fieldName === "layered_image_active_max_edge" && Number.isFinite(value)) return `${value}px`;
    if (fieldName === "async_subagent_timeout_seconds" && Number.isFinite(value)) return `${value} 秒`;
    if (fieldName === "group_banter_fast_path_max_turns" && Number.isFinite(value)) return `${value} 条`;
    if (fieldName === "active_signal_limit" && Number.isFinite(value)) return `${value} 条`;
    if (fieldName === "kv_history_compaction_trigger_ratio" && Number.isFinite(value)) {
      return `${Math.round(Number(value) * 100)}% 模型上限`;
    }
    if (fieldName === "tool_max_times" && Number.isFinite(value)) {
      return Number(value) === 0 ? "0（自然不限）" : `${value} 下`;
    }
    if (fieldName === "group_interject_max_daily" && Number.isFinite(value)) {
      return Number(value) === 0 ? "0（关闭主动插话）" : `每天最多 ${value} 次`;
    }
    if (fieldName === "group_interject_min_interval_minutes" && Number.isFinite(value)) {
      return Number(value) === 0 ? "0 分钟（不限间隔）" : `${value} 分钟`;
    }
    if (fieldName === "cross_platform_quiet_seconds" && Number.isFinite(value)) {
      const sec = Number(value);
      if (sec <= 0) return "0 秒（跟随对话后等候）";
      if (sec % 3600 === 0) return `${sec} 秒（${sec / 3600} 小时）`;
      if (sec % 60 === 0) return `${sec} 秒（${sec / 60} 分钟）`;
      return `${sec} 秒`;
    }
    if (fieldName === "inflight_same_sender_burst_window_seconds" && Number.isFinite(value)) {
      return Number(value) === 0 ? "0 秒（关闭窗口）" : `${value} 秒`;
    }
    if (fieldName === "group_interject_reply_now_threshold" && Number.isFinite(value)) {
      return Number(value).toFixed(2);
    }
    if ((fieldName === "tool_rate_limit_per_min" || fieldName === "group_rate_limit_per_min") && Number.isFinite(value)) {
      return Number(value) === 0 ? "0（不限频）" : `${value} 次/分`;
    }
    if ((fieldName === "max_per_turn" || fieldName === "max_per_message") && Number.isFinite(value)) {
      return Number(value) === 0 ? "0（跟随 QQ 原生上限）" : `${value} 枚`;
    }
    if ((fieldName === "poke_pacing_min_ms" || fieldName === "poke_pacing_max_ms"
      || fieldName === "pacing_min_ms" || fieldName === "pacing_max_ms") && Number.isFinite(value)) {
      return `${value} 毫秒`;
    }
    if (Number.isFinite(value)) return String(value);
    const dict = EXPERIENCE_VALUE_LABELS[fieldName];
    if (dict && Object.hasOwn(dict, String(value))) return dict[String(value)];
    const choices = editorChoices(fieldName);
    if (choices && Object.hasOwn(choices, value)) return choices[value];
    if (fieldName.startsWith("group_attention_")) {
      return value === "" ? "跟随通用设置" : formatExperienceValue(fieldName.slice(6), value);
    }
    if (fieldName === "group_burst_merge_scope") return value === "speaker" ? "同一发言人" : "同群消息";
    if (value == null || value === "") return "默认设置";
    return "自定义档位";
  }

  function unwrapEnvelope(response) {
    if (!response || typeof response !== "object") return response;
    if ((response.status === "ok" || response.status === "error") && response.data !== undefined) {
      if (response.status === "error") {
        throw Object.assign(new Error(response.data?.code || response.message || "request_failed"), {
          code: response.data?.code || "",
          reason: response.data?.reason || response.message || "",
        });
      }
      return response.data;
    }
    return response;
  }

  function roleRoutesForExperience() {
    const p = product();
    const target = p?.target?.();
    const choice = p?.selection?.();
    const selected = p?.windowRole?.() || null;
    const role = selected || p?.role?.() || {};
    const scopeKind = target?.scope_kind || "";
    const isGroup = scopeKind === "group";
    const concreteWindow = Boolean(
      target && target.participant_id !== "*" && target.group_id !== "*"
      && (target.target_id || target.participant_id || target.group_id)
      && (!choice || choice.target_id === target.target_id)
      && (!choice?.role_id || !role.role_id || choice.role_id === role.role_id)
      && (!choice?.bot_id || choice.bot_id === target.bot_id)
      && (typeof p?.windowRole !== "function" || selected),
    );
    const rel = path => {
      if (typeof path !== "string" || !path) return "";
      if (typeof p?.relative === "function") return p.relative(path);
      return path.replace(/^\/astrbot_plugin_private_companion\//, "").replace(/^\/+/, "");
    };
    const configApiBorrowed = Boolean(role.config_api_borrowed || isGroup);
    const accountTitle = concreteWindow && target
      ? String((typeof p?.accountLabel === "function" ? p.accountLabel(target) : "") || target.account_name || "").trim()
      : "";
    const roleTitle = concreteWindow
      ? String((typeof p?.roleLabel === "function" ? p.roleLabel(role) : "") || role.role_name || "").trim()
      : "";
    const replyRel = concreteWindow ? rel(role.reply_api) : "";
    const configRel = concreteWindow && !configApiBorrowed ? rel(role.config_api) : "";
    const groupConfigRel = concreteWindow
      ? (isGroup && replyRel.endsWith("/reply")
        ? replyRel.slice(0, -"/reply".length) + "/config"
        : configRel)
      : "";
    return {
      reply: replyRel,
      config: configRel,
      groupConfig: groupConfigRel,
      state: concreteWindow && !isGroup ? rel(role.state_api) : "",
      model: concreteWindow && role.model_api ? rel(role.model_api) : "",
      hostOptions: "host-options",
      scopeKind, isGroup, configApiBorrowed, concreteWindow, accountTitle, roleTitle,
      windowTitle: concreteWindow ? String(p?.targetLabel?.(target) || target.display_name || "当前会话") : "",
    };
  }

  function defaultWriteLayerFor(routes) {
    return routes?.isGroup && routes?.concreteWindow ? "window" : "role";
  }

  function layerLabelFor(group, writeLayer, routes) {
    if (group.startsWith("host.") || group === SEMANTIC || group === LAYA_CFG || group === CONTACT) return "全局设置";
    if (group === LIFE || group === AFFECT) return "当前私聊";
    if (group === GROUP_PART) return routes?.isGroup ? "当前群聊" : "角色默认";
    if (group === EXPRESSION) return "角色表达";
    if (writeLayer === "window") return routes?.isGroup ? "当前群聊" : "当前私聊";
    return "角色默认";
  }

  function hostGroup(group, raw) {
    const name = group.slice(5);
    const settings = raw?.[name];
    return {
      available: !!settings, settings: settings || {}, token: raw?.edit_tokens?.[name] || "",
      explicitFields: raw?.override_fields?.[name], layer: "",
    };
  }

  async function readExperienceGroup(group, routes, { layer = "" } = {}) {
    const unavailable = { available: false, settings: {}, token: "", layer };
    if (group === REPLY && routes.reply) {
      const raw = unwrapEnvelope(await req("GET", routes.reply, { layer }));
      if (!raw?.settings || (raw.configuration_layer && raw.configuration_layer !== layer)) return unavailable;
      return {
        available: true, settings: raw.settings, fields: raw.fields, token: raw.edit_token || "", layer,
        provenance: raw.provenance, explicitFields: layer === "window" ? raw.window_override_fields : undefined,
        shadowedWindows: raw.shadowed_windows || [], sharedFields: raw.shared_private_fields || [],
        debounceOverrides: raw.debounce_overrides, debouncePresets: raw.group_debounce_presets,
        layaReady: Boolean(raw.private_debounce_semantic_status?.laya?.ready),
      };
    }
    if (group === "life" && routes.config && !routes.configApiBorrowed && !routes.isGroup) {
      const raw = unwrapEnvelope(await req("GET", routes.config, { sections: "life" }));
      const section = raw?.sections?.life;
      if (!section?.settings) return unavailable;
      return {
        available: true, settings: section.settings, fields: section.fields, token: section.edit_token || "",
        provenance: section.provenance, layer: "window",
      };
    }
    if (group === STATE && routes.state && !routes.isGroup) {
      const raw = unwrapEnvelope(await req("GET", routes.state));
      if (!raw?.settings) return unavailable;
      const local = layer === "window";
      return {
        available: true, layer,
        settings: local ? raw.settings : { ...raw.settings, ...raw.shadowed_role_settings },
        token: (local ? raw.edit_token : raw.role_edit_token) || "",
        explicitFields: local ? raw.window_override_fields : raw.role_override_fields,
        revisions: raw.field_revisions?.[layer],
        shadowedFields: local ? [] : Object.keys(raw.shadowed_role_settings || {}),
      };
    }
    if (group === GROUP_PART && routes.groupConfig) {
      const raw = unwrapEnvelope(await req("GET", routes.groupConfig, { sections: "group_participation" }));
      const section = raw?.sections?.group_participation;
      if (!section?.settings) return unavailable;
      return {
        available: true, settings: section.settings, fields: section.fields, token: section.edit_token || "",
        provenance: section.provenance,
        layer: section.write_layer || section.configuration_layer || section.scope || (routes.isGroup ? "window" : "role"),
      };
    }
    if (group === EXPRESSION && routes.config && !routes.configApiBorrowed && !routes.isGroup) {
      const raw = unwrapEnvelope(await req("GET", routes.config, { sections: EXPRESSION }));
      const section = raw?.sections?.[EXPRESSION];
      if (!section?.settings) return unavailable;
      return {
        available: true, settings: section.settings, fields: section.fields, token: section.edit_token || "",
        provenance: section.provenance,
        layer: section.write_layer || section.configuration_layer || section.scope || "role",
      };
    }
    if (group === AFFECT && routes.concreteWindow && !routes.isGroup) {
      const target = product()?.target?.();
      const role = product()?.windowRole?.() || product()?.role?.() || {};
      const subjectId = target?.subject_id || "";
      const platform = target?.platform || target?.platform_id || "";
      const botId = target?.bot_id || "";
      const accountId = target?.account_id || "";
      const roleId = role?.role_id || target?.role_id || "";
      if (!subjectId || !platform || !botId || !accountId || !roleId) return unavailable;
      const raw = unwrapEnvelope(await req("GET", "acquaintance/settings", {
        subject_id: subjectId, platform, bot_id: botId, account_id: accountId, role_id: roleId,
      }));
      const section = raw?.sections?.affect;
      if (!section?.settings) return unavailable;
      return {
        available: true, settings: section.settings, fields: section.fields, token: section.edit_token || "",
        provenance: section.provenance, layer: "window",
        affectTarget: { subject_id: subjectId, platform, bot_id: botId, account_id: accountId, role_id: roleId },
      };
    }
    if (group === CONTACT && !routes.isGroup) {
      const raw = unwrapEnvelope(await req("GET", "config", { sections: CONTACT }));
      const section = raw?.sections?.[CONTACT];
      if (!section?.settings) return unavailable;
      return {
        available: true, settings: section.settings, fields: section.fields, token: section.edit_token || "",
        provenance: section.provenance,
        layer: section.write_layer || section.configuration_layer || section.scope || "installation",
      };
    }
    if (group === LAYA_CFG && routes.model) {
      const raw = unwrapEnvelope(await req("GET", routes.model + "/laya"));
      if (!raw || typeof raw !== "object" || raw.revision == null) return unavailable;
      return { available: true, layer: "", settings: raw, token: String(raw.revision) };
    }
    if (HOST_GROUPS.has(group) && routes.hostOptions) {
      return hostGroup(group, unwrapEnvelope(await req("GET", routes.hostOptions)));
    }
    if (group === SEMANTIC) {
      const raw = unwrapEnvelope(await req("GET", "semantic", { global: "1", settings: "1" }));
      if (!Number.isSafeInteger(raw?.settings?.revision) || !Array.isArray(raw.override_fields)) return unavailable;
      return { available: true, layer: "", settings: raw.settings, explicitFields: raw.override_fields,
        token: String(raw.settings.revision) };
    }
    return unavailable;
  }

  const readGroup = (group, routes, layer) => readExperienceGroup(group, routes, { layer })
    .catch(() => ({ available: false, token: "", settings: {}, layer, failed: true }));
  let scopeEpoch = 0;
  let observedScope;
  function currentScope() {
    const key = activeScope();
    if (observedScope !== key) {
      observedScope = key;
      scopeEpoch += 1;
    }
    return key;
  }
  function sameScope(snapshot) {
    return Boolean(snapshot?.scopeKey && snapshot.scopeKey === currentScope() && snapshot.epoch === scopeEpoch);
  }

  async function readExperienceLiveState({ writeLayer = "", preview = true } = {}) {
    const routes = roleRoutesForExperience();
    const scopeKey = currentScope();
    const epoch = scopeEpoch;
    const layer = ["role", "window"].includes(writeLayer) ? writeLayer : defaultWriteLayerFor(routes);
    // Hero status badge (preview=false) must include all L1 groups (host MODEL_RT/BUDGET,
    // EXPRESSION, LAYA_CFG) so home badge parity matches the diff dialog 100%.
    const [reply, life, state, host, semantic, expression, groupPart, layaCfg, contactCfg, affectCfg] = await Promise.all([
      readGroup(REPLY, routes, layer), readGroup(LIFE, routes, "window"), readGroup(STATE, routes, layer),
      routes.hostOptions ? req("GET", routes.hostOptions).then(unwrapEnvelope).catch(() => null) : null,
      preview ? readGroup(SEMANTIC, routes, "") : null,
      readGroup(EXPRESSION, routes, ""),
      preview && routes.groupConfig ? readGroup(GROUP_PART, routes, "") : null,
      routes.model ? readGroup(LAYA_CFG, routes, "") : null,
      !routes.isGroup ? readGroup(CONTACT, routes, "installation") : null,
      preview && !routes.isGroup ? readGroup(AFFECT, routes, "window") : null,
    ]);
    const groups = {
      [REPLY]: reply,
      [GROUP_PART]: groupPart,
      [CONTACT]: contactCfg,
      [LIFE]: life,
      [STATE]: state,
      [SEMANTIC]: semantic,
      [EXPRESSION]: expression,
      [AFFECT]: affectCfg,
      [LAYA_CFG]: layaCfg,
      [BUDGET]: hostGroup(BUDGET, host),
      [LAYA]: hostGroup(LAYA, host),
      [MODEL_RT]: hostGroup(MODEL_RT, host),
      [POKE]: hostGroup(POKE, host),
      [QQ_PRE]: hostGroup(QQ_PRE, host),
      [QQ_REACT]: hostGroup(QQ_REACT, host),
    };
    const snapshot = { scopeKey, epoch, routes, writeLayer: layer, groups };
    if (preview && layer === "role" && resolveCurrentWindowShadowedFields(reply).length && sameScope(snapshot)) {
      snapshot.windowReply = await readGroup(REPLY, routes, "window");
    }
    return snapshot;
  }
  function detectActiveExperiencePreset(liveState) {
    if (!liveState?.groups) {
      return { id: "unknown", label: "体验模式", detail: "点击可实时比对当前参数", observed: 0 };
    }
    const routes = liveState.routes || null;
    if (routes && routes.concreteWindow === false) {
      return { id: "unknown", label: "等待选择会话", detail: "选中具体会话窗口后自动检测当前模式", observed: 0 };
    }
    const isGroup = Boolean(routes?.isGroup);
    const requiredGroups = routes
      ? [
        ...(routes.reply ? [REPLY] : []),
        ...(!isGroup && routes.config ? [LIFE] : []),
        ...(!isGroup && routes.state ? [STATE] : []),
      ]
      : [REPLY, ...(isGroup ? [] : ["life", STATE])];
    const missingGroups = requiredGroups.filter(group => !liveState.groups[group]?.available);
    const uncertain = missingGroups.length > 0;
    const shadowed = resolveCurrentWindowShadowedFields(liveState.groups[REPLY])
      .some(key => FIELD_INDEX.has(rowItemKey(REPLY, key)))
      || liveState.groups[STATE]?.shadowedFields?.some(key => FIELD_INDEX.has(rowItemKey(STATE, key)));
    const scorePreset = (preset, { monotonic = false } = {}) => {
      let observed = 0;
      let matched = 0;
      let satisfied = 0;
      const higherFields = [];
      for (const patch of preset.patches) {
        if (isGroup && (patch.group === "life" || patch.group === "role.state")) continue;
        const live = liveState.groups[patch.group];
        if (!live?.available) continue;
        const allowed = live.fields && typeof live.fields === "object"
          ? new Set(Object.keys(live.fields))
          : null;
        for (const [key, expected] of Object.entries(patch.changes)) {
          if (allowed && !allowed.has(key)) continue;
          if (!Object.hasOwn(live.settings || {}, key)) continue;
          const curVal = live.settings[key];
          observed += 1;
          if (curVal === expected) {
            matched += 1;
            satisfied += 1;
          } else if (monotonic && isMonotonicHigher(key, curVal, expected)) {
            satisfied += 1;
            higherFields.push({
              field: key,
              label: EXPERIENCE_FIELD_LABELS[key] || key,
              currentLabel: formatExperienceValue(key, curVal),
            });
          }
        }
      }
      return { observed, matched, satisfied, higherFields };
    };
    const classic = scorePreset(EXPERIENCE_PRESETS[0], { monotonic: false });
    const natural = scorePreset(EXPERIENCE_PRESETS[1], { monotonic: true });
    const observed = Math.max(classic.observed, natural.observed);
    if (!observed) {
      return { id: "unknown", label: "等待连接角色", detail: "选中会话窗口后自动检测当前模式", observed: 0 };
    }
    if (uncertain || shadowed) {
      const missingNames = missingGroups.map(group => EXPERIENCE_GROUP_LABELS[group] || group).join("、");
      return {
        id: "custom",
        label: uncertain ? "部分设置未读取" : "本窗口有单独设置",
        uncertain,
        missingGroups,
        observed,
        detail: uncertain
          ? `暂时未读取到${missingNames ? `「${missingNames}」` : "部分设置"}，打开预览可重新核对。`
          : "打开预览核对实际生效范围和版本。",
        matchedNatural: natural.satisfied,
        matchedClassic: classic.matched,
      };
    }
    if (natural.satisfied === natural.observed && natural.satisfied > classic.matched) {
      const higherCount = natural.higherFields.length;
      const higherSummary = higherCount
        ? natural.higherFields.map(item => `${item.label}保持更丰富的「${item.currentLabel}」`).join("；")
        : "已读取的推荐项符合灵动配置，实际效果取决于各项前提。";
      return {
        id: "natural_upgraded",
        label: higherCount
          ? `当前生效：✨ 灵动升级（含 ${higherCount} 项进阶保留）`
          : "当前生效：✨ 灵动升级",
        shortLabel: "当前生效",
        detail: higherSummary,
        observed: natural.observed,
        matchedNatural: natural.satisfied,
        matchedClassic: classic.matched,
        higherCount,
        higherFields: natural.higherFields,
      };
    }
    if (classic.matched === classic.observed && classic.matched > natural.satisfied) {
      return {
        id: "classic_original",
        label: "当前生效：🌿 经典原味",
        shortLabel: "当前生效",
        detail: "当前沿用经典稳健互动与表达节奏",
        observed: classic.observed,
        matchedNatural: natural.satisfied,
        matchedClassic: classic.matched,
        higherCount: 0,
        higherFields: [],
      };
    }
    return {
      id: "custom",
      label: `已自定义组合（已开启 ${natural.satisfied}/${natural.observed} 项灵动体验）`,
      shortLabel: "自定义组合",
      detail: `与灵动升级一致 ${natural.satisfied}/${natural.observed} 项，点选可逐项勾选或调整`,
      observed,
      matchedNatural: natural.satisfied,
      matchedClassic: classic.matched,
      higherCount: natural.higherFields.length,
      higherFields: natural.higherFields,
    };
  }

  async function refreshLiveStatus({ force = false } = {}) {
    const scopeKey = activeScope();
    const routes = roleRoutesForExperience();
    // Deterministic local short-circuit when no concrete chat window is selected:
    // never issue futile host-options / proactive.contact HTTP GETs for an unknown state.
    if (!routes.concreteWindow) {
      const localStatus = {
        id: "unknown",
        label: "等待选择会话",
        detail: "先在顶部选择一个具体私聊或群聊，再检测和切换当前体验模式",
        observed: 0,
      };
      cachedLive = { scopeKey, status: localStatus, updatedAt: Date.now(), promise: null, consecutiveUncertain: 0 };
      notifyListeners();
      return localStatus;
    }
    const now = Date.now();
    const cacheable = cachedLive.status && !cachedLive.status.uncertain && cachedLive.status.id !== "unknown";
    const fresh = cacheable && cachedLive.scopeKey === scopeKey && (now - cachedLive.updatedAt) < 15000;
    if (!force && fresh) return cachedLive.status;
    // Allow one immediate recovery retry after a single transient uncertain read,
    // then enforce a 10s cooldown TTL on repeated consecutive uncertain/error results.
    const uncertainCooling = Boolean(
      !force
      && cachedLive.scopeKey === scopeKey
      && cachedLive.status?.uncertain
      && (cachedLive.consecutiveUncertain || 0) >= 2
      && (now - cachedLive.updatedAt) < 10000,
    );
    if (uncertainCooling) return cachedLive.status;
    if (!force && cachedLive.promise && cachedLive.scopeKey === scopeKey) return cachedLive.promise;
    const prevConsecutive = cachedLive.scopeKey === scopeKey ? (cachedLive.consecutiveUncertain || 0) : 0;
    const pending = readExperienceLiveState({ preview: false }).then(snapshot => {
      if (!sameScope(snapshot) || cachedLive.promise !== pending) return null;
      const nextStatus = detectActiveExperiencePreset(snapshot);
      const nextConsecutive = nextStatus?.uncertain ? prevConsecutive + 1 : 0;
      cachedLive = {
        scopeKey,
        status: nextStatus,
        updatedAt: Date.now(),
        promise: null,
        consecutiveUncertain: nextConsecutive,
      };
      notifyListeners();
      return cachedLive.status;
    }, () => {
      if (cachedLive.promise === pending) {
        cachedLive.promise = null;
        cachedLive.updatedAt = Date.now();
        cachedLive.consecutiveUncertain = prevConsecutive + 1;
      }
      return null;
    });
    cachedLive = {
      scopeKey,
      status: getCachedStatus(),
      updatedAt: cachedLive.updatedAt,
      promise: pending,
      consecutiveUncertain: prevConsecutive,
    };
    return pending;
  }

  function getCachedStatus() {
    const scopeKey = activeScope();
    if (cachedLive.scopeKey !== scopeKey) return null;
    return cachedLive.status;
  }

  function rowItemKey(group, field) {
    return `${group}:${field}`;
  }

  function resolveCurrentWindowShadowedFields(reply) {
    if (reply?.layer !== "role") return [];
    const current = reply.shadowedWindows?.find(w => w?.is_current_window === true);
    return Array.isArray(current?.fields) ? current.fields : [];
  }

  function fieldPath(group, fieldName) {
    const spec = FIELD_INDEX.get(rowItemKey(group, fieldName));
    if (spec?.canonicalPath) return spec.canonicalPath;
    return defaultCanonicalPath(group, fieldName);
  }

  function prerequisiteLabel(group, key) {
    if (group === SEMANTIC && key === "enabled") return "启用语义目录";
    if (group === QQ_PRE && key === "enabled") return "QQ 回复前消息气泡贴回应";
    if (key === "enabled") return group === STATE ? "后台状态维护" : "生活节律";
    return EXPERIENCE_FIELD_LABELS[key] || key;
  }

  function unavailableReason(spec, live, snapshot) {
    const { routes, writeLayer } = snapshot;
    if (spec.privateOnly && routes.isGroup) return "请先切换到私聊。";
    if (spec.groupOnly && !routes.isGroup && writeLayer === "window") return "请切到群聊或编辑角色默认。";
    if (spec.roleOnly && writeLayer === "window") return "仅支持角色默认。";
    if (!routes.concreteWindow && !spec.group.startsWith("host.") && spec.group !== SEMANTIC && spec.group !== LAYA_CFG && spec.group !== CONTACT) {
      return "请先选择具体会话。";
    }
    if (!live?.available || !live.token) {
      return spec.group === AFFECT ? "请在「自我 → 相处资料」选中核心用户后手动开启慢热攻略模式。" : "暂时无法读取，请刷新重试。";
    }
    if (!Object.hasOwn(live.settings, spec.field) || (live.fields && !Object.hasOwn(live.fields, spec.field))) {
      return "当前版本未提供这个设置。";
    }
    const meta = live.fields?.[spec.field];
    if (Array.isArray(meta?.editable_layers) && !meta.editable_layers.includes(live.layer)) {
      return "当前范围不可写。";
    }
    if (live.sharedFields?.includes(spec.field)) return "由关联账号共用，请在对应设置中核对影响范围。";
    if (spec.requiresLayaReady && !live.layaReady) return "Laya 语义补话尚未就绪，请先配置判断服务。";
    return "";
  }

  function isManualCardPath(canonicalPath) {
    const ref = CARD_BY_PATH.get(canonicalPath);
    return Boolean(ref && CARD_BY_ID.get(ref.cardId)?.riskTier === "manual");
  }

  function experienceRow(spec, snapshot, recommended, presetId = "") {
    const { group, field } = spec;
    const live = snapshot.groups[group];
    const settings = live?.settings || {};
    const cur = settings[field];
    const inapplicableInPreset = !recommended && spec.classic === undefined;
    const next = inapplicableInPreset ? cur : (recommended ? spec.natural : spec.classic);
    const isManualOnly = Boolean(spec.manualOnly || spec.riskTier === "manual" || isManualCardPath(spec.canonicalPath));
    const isGeek = presetId === "geek_flagship";
    const label = group === REPLY ? window.CompanionReplyPage?.fieldLabel?.(field)
      : group === GROUP_PART ? window.CompanionConfigEditors?.spec?.group_participation?.labels?.[field]
      : group === STATE ? window.CompanionStateMaintenance?.label?.(field)
      : group === LIFE ? window.CompanionConfigEditors?.spec?.life?.labels?.[field]
      : group === CONTACT ? window.CompanionConfigEditors?.spec?.[CONTACT]?.labels?.[field]
      : group === EXPRESSION ? window.CompanionConfigEditors?.spec?.[EXPRESSION]?.labels?.[field] : null;
    const blocked = unavailableReason(spec, live, snapshot);
    const already = inapplicableInPreset || cur === next;
    const higher = recommended && isMonotonicHigher(field, cur, next);
    const protectedValue = recommended && spec.preserve?.includes(cur);
    const dependencies = (spec.requires || []).filter(key => settings[key] === false).map(key => ({
      key, path: fieldPath(group, key), itemKey: rowItemKey(group, key), label: prerequisiteLabel(group, key),
    }));
    const effects = field === "group_debounce_preset" ? live?.debouncePresets?.[next] : null;
    const shadowed = group === REPLY ? resolveCurrentWindowShadowedFields(live) : live?.shadowedFields || [];
    const shadowedFields = [field, ...(spec.compounds || [])].filter(key => shadowed.includes(key));
    const inherited = live?.provenance?.[field]?.explicit === false
      || (Array.isArray(live?.explicitFields) && !live.explicitFields.includes(field));
    const autoPresetEligible = !inapplicableInPreset && !isManualOnly && (!spec.optional || (isGeek && spec.geek === true));
    return {
      ...spec, label: label || spec.label, path: fieldPath(group, field), groupLabel: EXPERIENCE_GROUP_LABELS[group],
      aliases: settingAliases(group, field),
      layerBadge: layerLabelFor(group, snapshot.writeLayer, snapshot.routes),
      currentValue: cur, nextValue: next, before: cur === undefined ? "未知" : formatExperienceValue(field, cur),
      after: inapplicableInPreset ? (cur === undefined ? "保持原配置" : formatExperienceValue(field, cur)) : formatExperienceValue(field, next),
      available: !blocked, alreadyOn: already, inapplicableInPreset,
      quietHint: blocked, preservedHigher: higher, preservedChoice: protectedValue, inherited,
      manualOnly: isManualOnly,
      riskTier: isManualOnly ? "manual" : (spec.riskTier || "recommended"),
      defaultChecked: autoPresetEligible && !blocked && !already && !higher && !protectedValue,
      dependencies, effects, shadowedFields, currentLabel: formatExperienceValue(field, cur),
      selectedChoice: next,
    };
  }

  function computeExperienceDiff(preset, snapshot) {
    const presetId = preset?.id || "";
    const natural = presetId === "natural_upgraded" || presetId === "geek_flagship";
    const fields = !preset ? [] : EXPERIENCE_FIELDS;
    const allRows = fields.map(spec => experienceRow(spec, snapshot, natural, presetId));
    const optionalAddons = allRows.filter(row => row.optional && !row.inapplicableInPreset);
    const grouped = new Map();
    const preservedRows = [], matchedRows = [], blockedRows = [], hints = new Set(), shadowed = new Set();
    let totalChanges = 0;
    for (const row of allRows) {
      if (row.inapplicableInPreset) continue;
      if (row.group === REPLY) for (const key of row.shadowedFields) shadowed.add(key);
      for (const prerequisite of row.dependencies) {
        hints.add(`「${prerequisite.label}」尚未开启，相关设置将在开启后生效。`);
      }
      if (!row.available) { blockedRows.push(row); continue; }
      if (row.alreadyOn) { matchedRows.push(row); continue; }
      if (row.optional && !row.defaultChecked) continue;
      const { group, field, groupLabel, layerBadge } = row;
      if (!grouped.has(group)) grouped.set(group, {
        group, groupLabel, layerBadge, available: true, rows: [], preservedRows: [], changes: {}, previous: {},
      });
      const entry = grouped.get(group);
      if (row.preservedHigher || row.preservedChoice) {
        entry.preservedRows.push(row);
        preservedRows.push(row);
      } else {
        entry.rows.push(row);
        entry.changes[field] = row.nextValue;
        entry.previous[field] = row.currentValue;
        totalChanges += 1;
      }
    }
    const reply = snapshot?.groups?.[REPLY]?.settings || {};
    return {
      allRows, groups: [...grouped.values()], optionalAddons, preservedRows, matchedRows, blockedRows,
      preservedCount: preservedRows.length, totalChanges, hints: [...hints],
      includesTrueSleep: natural && allRows.some(row => row.field === "rest_sleep_action" && row.defaultChecked),
      shadowedFields: [...shadowed], writeLayer: snapshot?.writeLayer || "role",
      groupStateSkipped: Boolean(snapshot?.routes?.isGroup),
      voiceEnabled: reply.voice_enabled === true, voiceAsmrEnabled: reply.voice_asmr_enabled === true,
    };
  }

  function proposedValue(row, options) {
    const chosen = options?.[row.id]?.value;
    if (chosen === undefined || !row.choices) return row.nextValue;
    const choice = row.choices.find(item => item.value === chosen);
    return choice?.value;
  }

  function selectedRows(diff, selectedKeys, options) {
    return diff.allRows.filter(row => {
      if (!row.available || row.inapplicableInPreset) return false;
      const selected = selectedKeys ? selectedKeys.has(row.itemKey) : row.defaultChecked;
      const explicitOption = Boolean(options?.[row.id]?.enabled || (row.bundle && options?.[row.bundle]?.enabled));
      if (!selected && !explicitOption) return false;
      const next = proposedValue(row, options);
      return next !== undefined && next !== row.currentValue;
    });
  }

  function collectWritePlan(snapshot, diff, selectedKeys, options) {
    const groups = new Map();
    for (const row of selectedRows(diff, selectedKeys, options)) {
      const { group, field } = row;
      if (!groups.has(group)) groups.set(group, { group, live: snapshot.groups[group], changes: {}, rows: [] });
      const item = groups.get(group);
      item.changes[field] = proposedValue(row, options);
      item.rows.push(row);
    }
    return [...groups.values()];
  }
  function extractFreshToken(group, res, layer) {
    if (group === SEMANTIC) return Number.isSafeInteger(res?.settings?.revision) ? String(res.settings.revision) : "";
    if (group === LAYA_CFG) return res?.revision != null ? String(res.revision) : "";
    if (group === REPLY) return res?.status?.edit_token || res?.edit_token || "";
    if (group === LIFE) return res?.result?.edit_token || res?.edit_token || res?.status?.sections?.life?.edit_token || "";
    if (group === GROUP_PART) return res?.result?.edit_token || res?.edit_token || res?.status?.sections?.group_participation?.edit_token || "";
    if (group === EXPRESSION) return res?.result?.edit_token || res?.edit_token || res?.status?.sections?.[EXPRESSION]?.edit_token || "";
    if (group === AFFECT) return res?.result?.edit_token || res?.edit_token || res?.sections?.affect?.edit_token || "";
    if (group === CONTACT) return res?.result?.edit_token || res?.edit_token || res?.status?.sections?.[CONTACT]?.edit_token || "";
    if (group === STATE) {
      const key = layer === "window" ? "edit_token" : "role_edit_token";
      return res?.[key] || res?.status?.[key] || "";
    }
    return res?.edit_tokens?.[group.slice(5)] || "";
  }

  async function writeExperienceGroup(group, routes, live, changes, reset = []) {
    let endpoint;
    const payload = { changes, edit_token: live.token };
    if (!live.token) throw new Error("missing_edit_token");
    if (group === SEMANTIC) {
      endpoint = "semantic";
      delete payload.edit_token;
      payload.global = true;
      payload.action = "configure";
      payload.revision = Number(live.token);
      if (reset.length) payload.reset = reset;
    } else if (group === LAYA_CFG) {
      if (!routes.model) throw new Error("missing_model_target");
      endpoint = routes.model + "/laya/save";
      delete payload.edit_token;
      payload.revision = Number.isFinite(Number(live.token)) ? Number(live.token) : live.token;
    } else if (group === REPLY) {
      if (!routes.reply) throw new Error("missing_reply_target");
      endpoint = routes.reply + "/configure";
      payload.layer = live.layer;
      if (reset.length) payload.reset_to_inherit = reset;
    } else if (group === GROUP_PART) {
      if (!routes.groupConfig) throw new Error("missing_group_config_target");
      endpoint = routes.groupConfig + "/configure";
      payload.section = "group_participation";
      if (reset.length) payload.reset = reset;
    } else if (group === CONTACT) {
      endpoint = "config/configure";
      payload.section = CONTACT;
      if (reset.length) payload.reset = reset;
    } else if (group === LIFE || group === EXPRESSION) {
      if (!routes.config || routes.configApiBorrowed || routes.isGroup) throw new Error("missing_private_target");
      endpoint = routes.config + "/configure";
      payload.section = group;
      if (reset.length) payload.reset = reset;
    } else if (group === AFFECT) {
      if (!live.affectTarget || routes.isGroup) throw new Error("missing_private_target");
      endpoint = "acquaintance/affect-settings";
      Object.assign(payload, live.affectTarget);
      if (reset.length) payload.reset = reset;
    } else if (group === STATE) {
      if (!routes.state || routes.isGroup) throw new Error("missing_state_target");
      endpoint = routes.state.endsWith("/command") ? routes.state : routes.state + "/command";
      payload.action = live.layer === "window" ? "configure_window" : "configure_role";
      if (live.layer === "role") {
        delete payload.edit_token;
        payload.role_edit_token = live.token;
      }
      if (reset.length) payload.reset_to_inherit = reset;
    } else if (HOST_GROUPS.has(group)) {
      endpoint = `${routes.hostOptions}/${group.slice(5)}`;
      if (reset.length) payload.reset = reset;
    } else throw new Error("unknown_group");
    if (!group.startsWith("host.") && group !== SEMANTIC && group !== LAYA_CFG) payload.operation_key = opKey("exp");
    const result = unwrapEnvelope(await req("POST", endpoint, payload));
    if (result?.saved === false || result?.ok === false) throw new Error("write_rejected");
    return { token: extractFreshToken(group, result, live.layer), changed: result?.changed_fields };
  }

  function undoEntry(group, live, keys, expectedToken) {
    const previous = {}, reset = [];
    for (const key of new Set(keys)) {
      if (!undoKeys.has(rowItemKey(group, key))) continue;
      const composite = live.debounceOverrides && (Object.hasOwn(DEBOUNCE_LABELS, key)
        || key === "group_debounce_preset" || key.startsWith("private_debounce_semantic_"));
      const explicit = composite ? Object.hasOwn(live.debounceOverrides, key)
        : live.provenance?.[key]?.explicit ?? (Array.isArray(live.explicitFields)
          ? live.explicitFields.includes(key) : Object.hasOwn(live.settings, key));
      if (!explicit) reset.push(key);
      else previous[key] = composite ? live.debounceOverrides[key] : live.settings[key];
    }
    return { group, layer: live.layer || "", expectedToken, previous, reset };
  }

  function fieldStamp(live, key) {
    const source = live.provenance?.[key];
    const explicit = source?.explicit ?? (Array.isArray(live.explicitFields)
      ? live.explicitFields.includes(key) : undefined);
    if (typeof explicit !== "boolean" || !Object.hasOwn(live.settings, key)) return null;
    const value = live.settings[key];
    if (!(typeof value === "boolean" || Number.isFinite(value) || typeof value === "string" && value.length <= 80)) return null;
    return JSON.stringify([explicit, value, source?.revision ?? live.revisions?.[key] ?? null]);
  }

  function relatedKeys(group, key) {
    if (group === MODEL_RT && COMPACTION_SWITCHES.includes(key)) return COMPACTION_SWITCHES;
    const spec = EXPERIENCE_FIELDS.find(row => row.group === group && (row.field === key || row.compounds?.includes(key)));
    return spec?.compounds ? [spec.field, ...spec.compounds] : [key];
  }

  // Check the post-write version before recording finer-grained undo guards.
  // A later edit to any member of a compound setting protects the entire bundle.
  function captureAppliedFields(entry, live) {
    if (live?.token !== entry.expectedToken) return;
    const keys = [...Object.keys(entry.previous), ...entry.reset];
    const stamps = {};
    for (const key of new Set(keys.flatMap(name => relatedKeys(entry.group, name)))) {
      const stamp = fieldStamp(live, key);
      if (stamp) stamps[key] = stamp;
    }
    if (Object.keys(stamps).length) entry.applied = stamps;
  }

  function restorableFields(entry, live) {
    if (entry.expectedToken === live.token) return { ...entry, skipped: 0 };
    const canRestore = key => relatedKeys(entry.group, key).every(name => {
      const stamp = entry.applied?.[name];
      return typeof stamp === "string" && stamp === fieldStamp(live, name);
    });
    const previous = Object.fromEntries(Object.entries(entry.previous).filter(([key]) => canRestore(key)));
    const reset = entry.reset.filter(canRestore);
    return { previous, reset, skipped: Object.keys(entry.previous).length + entry.reset.length
      - Object.keys(previous).length - reset.length };
  }

  function fieldsToClear(snapshot, plan, requested) {
    if (!Array.isArray(requested) || snapshot.writeLayer !== "role") return [];
    const rows = plan.find(entry => entry.group === REPLY)?.rows || [];
    const allowed = new Set(rows.flatMap(row => row.shadowedFields));
    return [...new Set(requested.filter(name => allowed.has(name)))];
  }

  function matchesWindow(before, current, fields) {
    if (!before?.token || !current?.token) return false;
    return fields.every(key => !current.sharedFields?.includes(key)
      && (!current.explicitFields || current.explicitFields.includes(key))
      && before.settings[key] === current.settings[key]
      && before.provenance?.[key]?.revision === current.provenance?.[key]?.revision);
  }

  async function resetShadowedWindowFields(snapshot, fields) {
    const current = await readGroup(REPLY, snapshot.routes, "window");
    if (!sameScope(snapshot) || !fields.length || !matchesWindow(snapshot.windowReply, current, fields)) {
      throw new Error("window_changed");
    }
    const res = unwrapEnvelope(await req("POST", snapshot.routes.reply + "/reset-window", {
      operation_key: opKey("exp-reset-window"), layer: "window", edit_token: current.token, fields,
    }));
    if (!Array.isArray(res?.reset_fields) || !res?.status?.edit_token) throw new Error("missing_reset_receipt");
    const entry = undoEntry(REPLY, current, res.reset_fields, res.status.edit_token);
    if (res.status.settings) captureAppliedFields(entry, {
      token: res.status.edit_token, settings: res.status.settings, provenance: res.status.provenance,
      explicitFields: res.status.window_override_fields,
    });
    return entry;
  }
  function refreshSurfacesAfterMutation(detail) {
    try {
      const p = product();
      if (typeof p?.emitConfigChanged === "function") {
        p.emitConfigChanged({ source: "experience-presets", voice: true });
      } else {
        p?.invalidateGetCache?.();
        window.CompanionWorkbench?.invalidateCache?.();
      }
    } catch (_) {}
    try { window.CompanionReplyPage?.state?.instance?.refresh?.(); } catch (_) {}
    try {
      if (typeof document !== "undefined") syncHost(document);
    } catch (_) {}
    try {
      if (typeof window !== "undefined" && typeof window.dispatchEvent === "function" && typeof window.CustomEvent === "function") {
        window.dispatchEvent(new window.CustomEvent("companion:experience-preset-applied", { detail }));
      }
    } catch (_) {}
  }

  const mutations = new Set();
  async function withMutation(scopeKey, perform) {
    if (!scopeKey || mutations.has(scopeKey)) return { ok: false, message: "请等当前操作完成。" };
    mutations.add(scopeKey);
    try { return await perform(); }
    finally { mutations.delete(scopeKey); }
  }

  async function applyExperiencePreset(presetId, {
    liveState = null, writeLayer = "", selectedKeys = null, optionalSelections = null,
    clearShadowedFields = null, batchId = opKey("exp-batch"),
  } = {}) {
    const preset = EXPERIENCE_PRESETS.find(item => item.id === presetId);
    if (!preset) return { ok: false, message: "未找到对应的体验预设。" };
    const snapshot = liveState || await readExperienceLiveState({ writeLayer });
    if (!sameScope(snapshot)) return { ok: false, message: "会话已切换，请重新预览。" };
    const diff = computeExperienceDiff(preset, snapshot);
    const plan = collectWritePlan(snapshot, diff, selectedKeys, optionalSelections);
    if (!plan.length) return { ok: true, appliedCount: 0, clearedWindowCount: 0, message: "没有选中需要更改的设置。" };

    return withMutation(snapshot.scopeKey, async () => {
      const clear = fieldsToClear(snapshot, plan, clearShadowedFields);
      const prior = loadUndoSnapshot(snapshot.scopeKey);
      const entries = prior?.batchId === batchId ? [...prior.entries] : [];
      const savedGroups = [];
      let appliedCount = 0, clearedWindowCount = 0;
      const record = entry => {
        if (!validUndoEntry(entry)) throw new Error("invalid_receipt");
        entries.push(entry);
        saveUndoSnapshot(snapshot.scopeKey, {
          batchId, presetId, presetLabel: preset.title, writeLayer: snapshot.writeLayer, entries: [...entries],
        });
      };
      const summary = () => `已保存 ${appliedCount} 项${clearedWindowCount ? `，已恢复 ${clearedWindowCount} 项会话继承` : ""}。`;
      let stage = "";
      try {
        for (const { group, live, changes, rows } of plan) {
          stage = EXPERIENCE_GROUP_LABELS[group];
          if (!sameScope(snapshot)) throw new Error("scope_changed");
          const receipt = await writeExperienceGroup(group, snapshot.routes, live, changes);
          if (!receipt.token) {
            // Only accept legacy receipts after re-reading this exact object.
            if (!sameScope(snapshot)) throw new Error("scope_changed");
            const view = await readGroup(group, snapshot.routes, live.layer);
            if (!view.token || !Object.entries(changes).every(([k, v]) => view.settings[k] === v)) {
              throw new Error("missing_receipt");
            }
            receipt.token = view.token;
          }
          const touched = rows.flatMap(row => [row.field, ...(row.compounds || [])]);
          const changed = Array.isArray(receipt.changed) ? touched.filter(key => receipt.changed.includes(key))
            : touched.filter(key => Object.hasOwn(live.settings, key));
          if (changed.length) {
            const entry = undoEntry(group, live, changed, receipt.token);
            record(entry);
            if (sameScope(snapshot) && (live.provenance || live.explicitFields)) {
              const committed = await readGroup(group, snapshot.routes, live.layer);
              captureAppliedFields(entry, committed);
              if (entry.applied && loadUndoSnapshot(snapshot.scopeKey)?.batchId === batchId) {
                saveUndoSnapshot(snapshot.scopeKey, {
                  batchId, presetId, presetLabel: preset.title, writeLayer: snapshot.writeLayer, entries: [...entries],
                });
              }
            }
            savedGroups.push(stage);
            appliedCount += rows.filter(row => changed.includes(row.field)
              || row.compounds?.some(key => changed.includes(key))).length;
          }
        }
        if (clear.length) {
          stage = "当前会话覆盖";
          if (!sameScope(snapshot)) throw new Error("scope_changed");
          const entry = await resetShadowedWindowFields(snapshot, clear);
          clearedWindowCount = Object.keys(entry.previous).length;
          if (clearedWindowCount) record(entry);
        }
      } catch (error) {
        const changed = !sameScope(snapshot);
        const errText = `${error?.code || ""} ${error?.reason || ""} ${error?.message || ""}`.toLowerCase();
        const stale = /conflict|stale|revision|token|409|version|outdated|mismatch|过期|冲突/.test(errText);
        return {
          ok: false, conflict: true, stale, appliedCount, savedGroups, clearedWindowCount,
          message: summary() + (changed ? "会话已切换，已停止后续操作。"
            : stale ? `「${stage}」配置版本已过期，请先刷新预览后再确认。`
            : `「${stage}」未确认保存，请刷新后核对。`),
        };
      } finally {
        if (sameScope(snapshot)) {
          cachedLive.updatedAt = 0;
          cachedLive.consecutiveUncertain = 0;
          void refreshLiveStatus({ force: true });
        }
      }
      return { ok: true, presetId, appliedCount, clearedWindowCount, savedGroups, message: summary() };
    });
  }

  async function undoLastExperiencePreset() {
    const scopeKey = currentScope();
    const snapshot = loadUndoSnapshot(scopeKey);
    if (!snapshot) return { ok: false, message: "当前没有可撤销的记录。" };
    return withMutation(scopeKey, async () => {
      const identity = { scopeKey, epoch: scopeEpoch };
      const routes = roleRoutesForExperience();
      const restoredGroups = [], skippedGroups = [], retryable = [];
      // Revert window changes before their role defaults, whose edit would
      // otherwise invalidate the dependent window token.
      for (const entry of [...snapshot.entries].reverse()) {
        const label = EXPERIENCE_GROUP_LABELS[entry.group];
        const live = sameScope(identity) ? await readGroup(entry.group, routes, entry.layer) : null;
        if (!sameScope(identity) || !live?.token) {
          skippedGroups.push(label);
          retryable.unshift(entry);
          continue;
        }
        const {previous, reset, skipped} = restorableFields(entry, live);
        if (skipped) skippedGroups.push(`${label}（${skipped} 项之后有修改或缺少版本依据）`);
        if (!Object.keys(previous).length && !reset.length) continue;
        try {
          const receipt = await writeExperienceGroup(entry.group, routes, live, previous, reset);
          if (!receipt.token) throw new Error("missing_receipt");
          restoredGroups.push(label);
        } catch {
          skippedGroups.push(label);
          retryable.unshift(entry);
        }
      }
      if (loadUndoSnapshot(scopeKey)?.batchId === snapshot.batchId) {
        if (retryable.length) saveUndoSnapshot(scopeKey, { ...snapshot, entries: retryable });
        else deleteUndoSnapshot(scopeKey);
      }
      const result = {
        ok: Boolean(restoredGroups.length), restoredGroups, skippedGroups,
        message: `已恢复 ${restoredGroups.length} 组。`
          + (skippedGroups.length ? `已跳过 ${skippedGroups.join("、")}。` : "")
          + (retryable.length ? "未确认的项目可稍后重试。" : ""),
      };
      if (sameScope(identity)) {
        cachedLive.updatedAt = 0;
        cachedLive.consecutiveUncertain = 0;
        void refreshLiveStatus({ force: true });
        if (result.ok) refreshSurfacesAfterMutation({ action: "undo", ...result });
      }
      return result;
    });
  }
  function getLastExperienceUndo() {
    return loadUndoSnapshot(activeScope());
  }

  const ICON_CLOSE = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>';
  const ICON_CHECK = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="7.5"/><path d="M6.8 10.2l2.2 2.2 4.4-4.6"/></svg>';
  const ICON_INFO = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="M8 7.3v3.5M8 5.1h.01"/></svg>';
  const ICON_MOON = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12.9 10.1A5.2 5.2 0 0 1 5.9 3.1a5.4 5.4 0 1 0 7 7Z"/></svg>';
  const ICON_SHIELD = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2.2 13 4.3v3.4c0 3-2.1 5.1-5 6.1-2.9-1-5-3.1-5-6.1V4.3L8 2.2Z"/><path d="m5.8 8.1 1.5 1.5 3-3.1"/></svg>';
  const ICON_CHEVRON = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.2 6.2 8 10l3.8-3.8"/></svg>';
  const ICON_SEARCH = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="7.2" cy="7.2" r="4.6"/><path d="m10.7 10.7 3 3"/></svg>';

  const STATUS_FILTERS = Object.freeze([
    Object.freeze({ id: "all", label: "全部" }),
    Object.freeze({ id: "enabled", label: "已开启" }),
    Object.freeze({ id: "recommended", label: "推荐开启" }),
    Object.freeze({ id: "manual", label: "需手动确认" }),
    Object.freeze({ id: "dirty", label: "待保存" }),
  ]);
  const STATUS_FILTER_LABELS = Object.freeze(Object.fromEntries(STATUS_FILTERS.map(f => [f.id, f.label])));

  function statusToneClass(activeId) {
    if (activeId === "natural_upgraded" || activeId === "geek_flagship") return " is-upgraded";
    if (activeId === "classic_original") return " is-classic";
    if (activeId === "custom") return " is-custom";
    return "";
  }

  function cardRowsFromDiff(card, rowByPath) {
    const primary = rowByPath.get(card.primaryField) || null;
    const subs = card.subFields.map(p => rowByPath.get(p)).filter(Boolean);
    const all = [primary, ...subs].filter(Boolean);
    return { primary, subs, all };
  }

  const INACTIVE_ENUM_VALUES = new Set([
    "off", "none", "disabled", "classic", "standard", "buffered", "fixed",
    "manual", "inherit", "prompt_hint", "defer_15m", "structured", "sparse",
    "legacy_json", "v1", "after_text", "static", "probability", "multi_line",
    "text_only", "skip", "processing_ack", "auto", "auto_yield", "linked_only",
  ]);

  function isRowEnabledValue(row) {
    if (!row || !row.available) return false;
    const val = row.currentValue;
    if (val === undefined || val === null) return false;
    if (row.field === "post_reply_sticker_inline_after_text") return val === false;
    if (typeof val === "boolean") return val === true;
    if (typeof val === "number") {
      if (row.field === "part_gap_ms") return val === 0;
      if (row.field === "tool_max_times" || row.field === "max_per_turn" || row.field === "max_per_message") return val === 0;
      if (row.field === "cross_platform_quiet_seconds" || row.field === "group_talk_value" || row.field === "keep_recent_reasoning_turns") {
        return val > 0;
      }
      return row.natural !== undefined && val === row.natural && val !== row.classic;
    }
    const str = String(val).trim();
    if (!str) return false;
    if (row.classic !== undefined && row.natural !== undefined && row.classic !== row.natural) {
      if (val === row.classic) return false;
      if (val === row.natural) return true;
    }
    return !INACTIVE_ENUM_VALUES.has(str);
  }

  function evaluateCardSnapshot(card, rowByPath, selected, options) {
    const { primary, subs, all } = cardRowsFromDiff(card, rowByPath);
    const availableRows = all.filter(r => r.available);
    const editableRows = all.filter(r => r.available && !r.inapplicableInPreset && r.currentValue !== proposedValue(r, options));
    const selectedInCard = all.filter(r => selected.has(r.itemKey));
    const primaryEditable = Boolean(primary && primary.available && !primary.inapplicableInPreset && primary.currentValue !== proposedValue(primary, options));
    const primaryEnabled = primary ? isRowEnabledValue(primary) : false;
    const primaryProposedEnabled = primary
      ? isRowEnabledValue({ ...primary, currentValue: proposedValue(primary, options) })
      : false;
    const isEnabled = primary ? primaryEnabled : subs.some(r => isRowEnabledValue(r));
    const isDirty = selectedInCard.length > 0;
    const isManual = card.riskTier === "manual";
    const isRecommended = !isManual && (Boolean(card.presets.natural_upgraded) || card.badge === "推荐");
    const primaryAvailable = Boolean(primary && primary.available);
    const switchChecked = primaryEditable
      ? (primaryProposedEnabled !== primaryEnabled
        ? (selected.has(primary.itemKey) ? primaryProposedEnabled : primaryEnabled)
        : selected.has(primary.itemKey))
      : primaryAvailable
        ? primaryEnabled
        : editableRows.length > 0
          ? editableRows.some(r => selected.has(r.itemKey))
          : isDirty;
    const switchDisabled = primaryAvailable ? !primaryEditable : !editableRows.length;
    const prereqs = [];
    const seenPrereq = new Set();
    for (const r of all) {
      for (const dep of r.dependencies || []) {
        if (!seenPrereq.has(dep.itemKey)) {
          seenPrereq.add(dep.itemKey);
          prereqs.push(dep);
        }
      }
    }
    return {
      primary, subs, all, availableRows, editableRows, selectedInCard,
      primaryEditable, primaryAvailable, primaryEnabled, primaryProposedEnabled, isEnabled, isDirty, isManual, isRecommended,
      switchChecked, switchDisabled, prereqs,
    };
  }

  function canEnableDepRow(depRow, options) {
    if (!depRow || !depRow.available || depRow.inapplicableInPreset) return false;
    const depTarget = proposedValue(depRow, options);
    if (depTarget === undefined || depTarget === depRow.currentValue) return false;
    return isRowEnabledValue({ ...depRow, currentValue: depTarget });
  }

  function renderDependencyChip(dep, rowByKey, selected, options, prefix) {
    const depRow = rowByKey?.get(dep.itemKey) || null;
    if (depRow) {
      const canEnable = canEnableDepRow(depRow, options);
      return `<span class="exp-dep-chip" data-exp-dependency="${esc(dep.itemKey)}" ${selected.has(dep.itemKey) ? "hidden" : ""}><span>${prefix}</span><button type="button" class="qs-exp-link exp-dep-locate" data-exp-dep-locate="${esc(dep.itemKey)}">${esc(dep.label)}</button><button type="button" class="exp-dep-enable-btn" data-exp-dep-enable="${esc(dep.itemKey)}"${canEnable ? "" : " hidden"}>一键勾选总开关</button></span>`;
    }
    return `<span data-exp-dependency="${esc(dep.itemKey)}" ${selected.has(dep.itemKey) ? "hidden" : ""}>${prefix}${linkTo(dep.path, dep.label)}</span>`;
  }

  function renderCapabilityCard(card, rowByPath, selected, options, shadowKeys, expandedSet, rowByKey) {
    const snap = evaluateCardSnapshot(card, rowByPath, selected, options);
    const expanded = expandedSet?.has(card.cardId) || false;
    const primaryBadge = card.riskTier === "manual"
      ? `<span class="exp-card-badge is-manual">需手动确认</span>`
      : card.badge === "推荐"
        ? `<span class="exp-card-badge is-recommended">推荐</span>`
        : card.badge === "高感知"
          ? `<span class="exp-card-badge is-flagship">高感知</span>`
          : "";
    const scopeBadge = card.scopeHint === "group"
      ? `<span class="exp-card-badge is-scope">仅群聊</span>`
      : card.scopeHint === "private"
        ? `<span class="exp-card-badge is-scope">仅私聊</span>`
        : "";
    const subCount = snap.subs.length;
    const drawerBtnText = subCount > 0 ? `微调 ${subCount} 项` : "查看详情";
    const statusText = snap.isDirty
      ? `待保存 ${snap.selectedInCard.length} 项`
      : snap.availableRows.length === 0
        ? (snap.primary?.quietHint || "当前范围不可用")
        : snap.isEnabled ? "已开启" : "未开启";
    const prereqBar = snap.prereqs.length
      ? `<div class="exp-card-prereq" data-exp-card-prereq>${snap.prereqs.map(dep =>
        renderDependencyChip(dep, rowByKey, selected, options, "生效前提：需先开启 ")).join("")}</div>`
      : "";
    const layaJump = card.layaHubAnchor
      ? `<div class="exp-card-laya-bar"><button type="button" class="qs-exp-link" data-exp-nav="#manage/decision/laya" data-exp-laya-anchor="${esc(card.layaHubAnchor)}">前往 Laya 控制中心联动查看 ↗</button></div>`
      : "";
    const rowsHtml = snap.all.length
      ? `<ul class="qs-exp-diff-list">${snap.all.map(row => renderExperienceRow(row, selected, options, shadowKeys, rowByKey)).join("")}</ul>`
      : `<p class="exp-card-empty-note">当前场景下该能力保持原配置不变。</p>`;
    return `<article class="exp-card${snap.isDirty ? " is-dirty" : ""}${snap.isManual ? " is-manual" : ""}${snap.isEnabled ? " is-enabled" : ""}${snap.availableRows.length ? "" : " is-unavailable"}"
      data-exp-card-id="${esc(card.cardId)}"
      data-exp-cat="${esc(card.category)}"
      data-risk-tier="${esc(card.riskTier)}"
      data-exp-primary-key="${esc(snap.primary?.itemKey || "")}"
      data-expanded="${expanded ? "true" : "false"}">
      <div class="exp-card-face">
        <div class="exp-card-copy">
          ${(primaryBadge || scopeBadge) ? `<div class="exp-card-badges">${primaryBadge}${scopeBadge}</div>` : ""}
          <h4 class="exp-card-title">${esc(card.title)}</h4>
          <p class="exp-card-effect">${esc(card.plainEffect)}</p>
        </div>
        <div class="exp-card-controls">
          <span class="exp-card-state-pill${snap.isDirty ? " is-dirty" : snap.isEnabled ? " is-on" : ""}" data-exp-card-state>${esc(statusText)}</span>
          <label class="exp-switch-wrap" title="${esc(snap.switchDisabled ? (snap.editableRows.length > 0 ? "主能力已符合当前方案，展开抽屉微调子项" : statusText) : `切换「${card.title}」`)}">
            <input type="checkbox" role="switch" class="exp-switch-input"
              data-exp-card-switch="${esc(card.cardId)}"
              aria-label="${esc(card.title)}"
              ${snap.switchChecked ? "checked" : ""}
              ${snap.switchDisabled ? "disabled" : ""}>
            <span class="exp-switch-track" aria-hidden="true"><span class="exp-switch-thumb"></span></span>
          </label>
          <button type="button" class="exp-drawer-toggle" data-exp-card-toggle="${esc(card.cardId)}"
            aria-expanded="${expanded ? "true" : "false"}"
            aria-controls="expDrawer-${esc(card.cardId)}">
            <span data-exp-drawer-label>${esc(expanded ? "收起" : drawerBtnText)}</span>
            <span class="exp-drawer-chevron" aria-hidden="true">${ICON_CHEVRON}</span>
          </button>
        </div>
      </div>
      <div class="exp-card-drawer" id="expDrawer-${esc(card.cardId)}">
        <div class="exp-card-drawer-inner">
          ${prereqBar}
          ${layaJump}
          ${rowsHtml}
        </div>
      </div>
    </article>`;
  }

  function renderScopeBarMarkup(routes, layer) {
    if (!routes?.concreteWindow) {
      return `<p class="qs-exp-scope-note">${ICON_INFO}请先选择具体会话。标有「全局设置」的项目适用于所有角色。</p>`;
    }
    const scopeParts = [
      routes.accountTitle ? ["目标账号", routes.accountTitle] : null,
      routes.roleTitle ? ["目标角色", routes.roleTitle] : null,
      routes.windowTitle ? [routes.isGroup ? "当前群聊" : "当前私聊", routes.windowTitle] : null,
    ].filter(Boolean);
    const targetSummary = scopeParts.length
      ? `<div class="qs-exp-target-summary" data-exp-target-summary>${scopeParts.map(([k, v]) =>
        `<span class="qs-exp-target-chip"><em>${esc(k)}</em><strong>${esc(v)}</strong></span>`).join("")}</div>`
      : "";
    const options = [
      ["role", "角色默认", "未覆盖的会话继承"],
      ["window", routes.isGroup ? "当前群聊" : "当前私聊", routes.windowTitle],
    ];
    return `<div class="qs-exp-scope-wrap" data-exp-scope-wrap>
      ${targetSummary}
      <div class="qs-exp-scope-bar" role="group" aria-label="应用范围">
        ${options.map(([value, label, note]) => `<button type="button" class="qs-exp-scope-opt${layer === value ? " is-active" : ""}"
          aria-pressed="${layer === value}" data-exp-layer="${value}"><strong>${label}</strong><small>${esc(note)}</small></button>`).join("")}
      </div>
      <p class="qs-exp-scope-subnote">${routes.isGroup ? "群聊不改私聊作息和日程。" : "睡眠回复只改当前私聊。"}全局项影响所有角色。</p>
    </div>`;
  }

  function linkTo(path, text) {
    return `<button type="button" class="qs-exp-link" data-exp-path="${esc(path)}">${esc(text)}</button>`;
  }

  function renderExperienceRow(row, selected, options, shadowKeys, rowByKey) {
    const { itemKey, group, field, currentValue, label } = row;
    const target = proposedValue(row, options);
    const active = selected.has(itemKey);
    const matched = row.available && (row.inapplicableInPreset || currentValue === target);
    const editable = row.available && !matched && !row.inapplicableInPreset;
    const inherited = row.inherited ? `<span class="qs-exp-source">继承</span>` : "";
    const statusText = !row.available ? "暂不可用" : row.inapplicableInPreset ? "经典保持原配置" : matched ? "已符合" : "";
    const preservedText = row.preservedHigher ? "已达更高档 · 自动保留" : row.preservedChoice ? "保留手动选择" : "";
    const shadow = row.shadowedFields.length ? `<div class="qs-exp-row-note" data-exp-shadow-warn>
      ${group === REPLY
        ? `<label class="qs-exp-shadow-check" data-exp-shadow-check-wrap${editable ? "" : " hidden"}>
            <input type="checkbox" data-exp-clear-shadow="${esc(itemKey)}" ${active && shadowKeys.has(itemKey) ? "checked" : ""} ${active && editable ? "" : "disabled"}>
            <span>让本窗口的这 ${row.shadowedFields.length} 项覆盖改为继承角色默认</span>
          </label><span data-exp-shadow-readonly-note${editable ? " hidden" : ""}>本窗口有单独设置，优先于角色默认。切到当前会话可查看。</span>`
        : "本窗口有单独设置，优先于角色默认。切到当前会话可查看。"}
      </div>` : "";
    const depends = row.dependencies?.map(dep =>
      renderDependencyChip(dep, rowByKey, selected, options, "生效需要 ")).join("") || "";
    const effects = row.effects && Object.entries(row.effects);
    const compound = effects?.length ? `<details class="qs-exp-effects"><summary>查看这档涉及的 ${effects.length} 项参数</summary>
      <dl>${effects.map(([key, value]) => `<div><dt>${linkTo(fieldPath(group, key), DEBOUNCE_LABELS[key] || key)}</dt>
        <dd>${esc(formatExperienceValue(key, value))}</dd></div>`).join("")}</dl></details>` : "";
    const choices = row.choices && row.available
      ? `<div class="qs-exp-talk-pills" data-exp-choices-wrap${row.inapplicableInPreset ? " hidden" : ""} role="group" aria-label="${esc(label)}可选档位">${row.choices.map(choice =>
        `<button type="button" data-exp-addon-choice="${esc(row.id)}" data-exp-choice-value="${esc(String(choice.value))}"
          class="qs-exp-talk-pill${choice.value === target ? " is-picked" : ""}" aria-pressed="${choice.value === target}">${esc(choice.label)}</button>`
      ).join("")}</div>` : "";
    const afterLabel = row.inapplicableInPreset
      ? (row.before === "未知" ? "保持原配置" : row.before)
      : formatExperienceValue(field, target);
    return `<li class="qs-exp-check-row${active ? "" : " is-skipped"}${editable ? "" : " is-fixed"}${row.manualOnly ? " is-manual-row" : ""}" data-exp-row="${esc(itemKey)}" data-exp-canonical="${esc(row.canonicalPath)}">
      <div class="qs-exp-row-top">
        <label class="qs-exp-row-check-label">
          <input type="checkbox" class="qs-exp-checkbox" data-exp-item-check="${esc(itemKey)}" ${active ? "checked" : ""}${editable ? "" : " disabled hidden"}>
          <span class="qs-exp-diff-label">${esc(label)}</span>
        </label>
        <button type="button" class="qs-exp-link qs-exp-only" data-exp-only="${esc(itemKey)}" aria-label="只用这项，${esc(label)}"${editable ? "" : " hidden"}>只用这项</button>
      </div>
      <div class="qs-exp-row-info">
        ${inherited}${row.manualOnly ? '<span class="qs-exp-source is-manual-tag">需手动确认</span>' : ""}<span class="qs-exp-source" data-exp-row-status${statusText ? "" : " hidden"}>${esc(statusText)}</span><span class="qs-exp-source" data-exp-row-preserved${preservedText ? "" : " hidden"}>${esc(preservedText)}</span>
        <span class="qs-exp-diff-val" data-exp-diff-val><em${matched ? " hidden" : ""}>${esc(row.before)}</em><span class="qs-exp-diff-arrow" aria-hidden="true"${matched ? " hidden" : ""}>→</span>
          <strong>${esc(afterLabel)}</strong></span>
        ${linkTo(row.path, "定位设置")}
      </div>
      ${choices}
      ${row.quietHint || row.note ? `<small class="qs-exp-row-note">${esc(row.quietHint || row.note)}</small>` : ""}
      ${depends ? `<div class="qs-exp-row-note qs-exp-dependencies">${depends}</div>` : ""}
      ${compound}${shadow}
    </li>`;
  }

  function experienceDiffDialogMarkup(preset, diff, state = {}) {
    const featured = preset.id === "natural_upgraded" || preset.id === "geek_flagship";
    const options = state.optionalSelections || {};
    const checked = selectedRows(diff, state.selectedKeys, options);
    const selected = new Set(checked.map(row => row.itemKey));
    const shadowKeys = state.shadowKeys || new Set();
    const expandedCards = state.expandedCards || new Set();
    const activeCategory = state.activeCategory || MENTAL_CATEGORIES[0].id;
    const statusFilter = state.statusFilter || "all";
    const rowByPath = new Map();
    const rowByKey = new Map();
    for (const row of diff.allRows) {
      rowByPath.set(row.canonicalPath, row);
      if (row.path && !rowByPath.has(row.path)) rowByPath.set(row.path, row);
      rowByKey.set(row.itemKey, row);
    }
    const editable = diff.allRows.filter(row => row.available && !row.inapplicableInPreset && (row.currentValue !== proposedValue(row, options) || row.choices));
    const core = editable.filter(row => row.defaultChecked);
    const optional = editable.filter(row => row.optional);
    const enabledCardCount = CAPABILITY_CARDS.filter(card => evaluateCardSnapshot(card, rowByPath, selected, options).isEnabled).length;
    const catCount = catId => catId === "ecosystem_shield"
      ? BUILTIN_SAFEGUARDS.length + ECOSYSTEM_UPGRADE_LINKS.length
      : CAPABILITY_CARDS.filter(c => c.category === catId).length;
    const scenePillsHtml = `<div class="exp-scene-pills" role="group" aria-label="场景一键预设">${EXPERIENCE_PRESETS.map(p => {
      const isCurrent = p.id === preset.id;
      const isRec = p.id === "natural_upgraded";
      return `<button type="button" class="exp-scene-pill${isCurrent ? " is-active" : ""}${isRec ? " is-recommended" : ""}"
        data-exp-scene-pill="${esc(p.id)}" aria-pressed="${isCurrent}">
        <span class="exp-scene-pill-icon" aria-hidden="true">${p.icon}</span>
        <span class="exp-scene-pill-copy"><strong>${esc(p.shortTitle || p.title)}</strong>${isRec ? '<span class="exp-scene-pill-tag">推荐</span>' : ""}</span>
      </button>`;
    }).join("")}</div>`;
    const categoryTabsHtml = `<div class="exp-cat-tabs" role="tablist" aria-label="能力分类">${MENTAL_CATEGORIES.map(cat => {
      const isSel = cat.id === activeCategory;
      return `<button type="button" role="tab" class="exp-cat-tab${isSel ? " is-active" : ""}"
        id="expTab-${esc(cat.id)}" aria-selected="${isSel}" aria-controls="expPanel-${esc(cat.id)}"
        data-exp-cat-tab="${esc(cat.id)}">
        <span>${esc(cat.label)}</span>
        <span class="exp-cat-tab-count" data-exp-cat-count="${esc(cat.id)}">${catCount(cat.id)}</span>
      </button>`;
    }).join("")}</div>`;
    const statusFilterCounts = {
      all: CAPABILITY_CARDS.length,
      enabled: enabledCardCount,
      recommended: CAPABILITY_CARDS.filter(c => evaluateCardSnapshot(c, rowByPath, selected, options).isRecommended).length,
      manual: CAPABILITY_CARDS.filter(c => evaluateCardSnapshot(c, rowByPath, selected, options).isManual).length,
      dirty: CAPABILITY_CARDS.filter(c => evaluateCardSnapshot(c, rowByPath, selected, options).isDirty).length,
    };
    const statusPillsHtml = `<div class="exp-status-filters" role="group" aria-label="按状态筛选">${STATUS_FILTERS.map(f => {
      const isSel = f.id === statusFilter;
      const hideDirty = f.id === "dirty" && statusFilterCounts.dirty === 0 && !isSel;
      return `<button type="button" class="exp-status-pill${isSel ? " is-active" : ""}${f.id === "manual" ? " is-manual" : ""}${f.id === "dirty" ? " is-dirty" : ""}"
        data-exp-status-filter="${esc(f.id)}" aria-pressed="${isSel}"${hideDirty ? " hidden" : ""}>
        <span>${esc(f.label)}</span>
        <span class="exp-status-pill-count" data-exp-filter-count="${esc(f.id)}">${statusFilterCounts[f.id]}</span>
      </button>`;
    }).join("")}</div>`;

    const safeguards = `<details class="qs-exp-fold qs-exp-safeguards-fold" data-exp-fold="safeguards" open>
      <summary>已内置生效的体验与安全护航<span>${BUILTIN_SAFEGUARDS.length} 项默认开启</span></summary>
      <p class="qs-exp-safeguards-intro">以下底层修复与体验护栏已默认内置生效，无需手动开关，也不会因切换预设被关闭。</p>
      <ul class="qs-exp-safeguards-list">${BUILTIN_SAFEGUARDS.map(item => `
        <li class="qs-exp-safeguard-item" data-exp-safeguard="${esc(item.id)}">
          <div class="qs-exp-safeguard-head">
            <strong>${esc(item.title)}</strong>
            <span class="qs-exp-safeguard-badge">${esc(item.badge)}</span>
          </div>
          <p>${esc(item.summary)}</p>
          ${item.nav ? `<button type="button" class="qs-exp-link" data-exp-nav="${esc(item.nav)}">${esc(item.navLabel || "前往查看")}</button>` : ""}
        </li>`).join("")}</ul>
    </details>`;
    const links = `<details class="qs-exp-fold" data-exp-fold="related">
      <summary>关联能力与前提<span>单独配置</span></summary>
      <p>以下能力按当前权限、服务状态和每轮上下文运行。应用预设不会修改授权、模型或账号。后台智能纠错与省流缓存保护已默认内置自动生效。</p>
      <ul class="qs-exp-related">${RELATED_SETTINGS.map(([path, label, note]) =>
        `<li data-exp-related>${linkTo(path, label)}<span>${esc(note)}</span></li>`).join("")}</ul>
      <button type="button" class="button small" data-exp-nav="#manage/decision">前往 Laya 控制中心</button>
    </details>`;
    const ecosystem = `<details class="qs-exp-fold qs-exp-eco-fold" data-exp-fold="ecosystem" open>
      <summary>跨端生态协同指引<span>只读 · 4 端直达</span></summary>
      <p class="qs-exp-eco-intro">为保持各插件配置边界清晰，小屋绝不跨库修改其他插件或主控制台文件；点击条目即可通过安全深链定位或复制搜索关键词。</p>
      <div class="qs-exp-eco-grid">${ECOSYSTEM_UPGRADE_LINKS.map(card => `
        <article class="qs-exp-eco-card" data-exp-eco-card="${esc(card.id)}">
          <header class="qs-exp-eco-head">
            <span class="qs-exp-eco-badge">${esc(card.badge)}</span>
            <span class="qs-exp-eco-readonly">只读指引</span>
          </header>
          <h4 class="qs-exp-eco-title">${esc(card.title)}</h4>
          <p class="qs-exp-eco-sub">${esc(card.subtitle)}</p>
          <ul class="qs-exp-eco-list">${card.items.map(item => {
            const copyValue = item.copyText || item.path;
            const isKeywordCopy = card.actionType === "copy_path" && Boolean(item.copyText && item.copyText !== item.path);
            const btnLabel = card.actionType === "plugin_config" ? "直达配置 ↗" : (isKeywordCopy ? "复制关键词" : "复制路径");
            const keywords = Array.isArray(item.keywords) ? item.keywords.join(" ") : "";
            return `
            <li class="qs-exp-eco-item" data-exp-eco-item="${esc(item.path)}"${keywords ? ` data-exp-eco-keywords="${esc(keywords)}"` : ""}>
              <div class="qs-exp-eco-item-copy">
                <strong>${esc(item.label)}</strong>
                <span class="qs-exp-eco-rec">${esc(item.recommended)}</span>
                <small>${esc(item.hint)}</small>
              </div>
              <button type="button" class="qs-exp-eco-jump"
                data-exp-eco-action="${esc(card.actionType)}"
                data-exp-eco-plugin="${esc(card.plugin || "")}"
                data-exp-eco-path="${esc(item.path)}"
                data-exp-eco-copy="${esc(copyValue)}"
                data-exp-eco-copy-kind="${isKeywordCopy ? "keyword" : "path"}"
                data-exp-eco-label="${esc(item.label)}"
                data-exp-eco-hint="${esc(item.hint)}">${btnLabel}</button>
            </li>`;
          }).join("")}</ul>
          <p class="qs-exp-eco-note">${esc(card.note)}</p>
        </article>`).join("")}</div>
    </details>`;

    const operableCategoryPanels = MENTAL_CATEGORIES.filter(cat => !cat.readonly).map(cat => {
      const catCards = CAPABILITY_CARDS.filter(c => c.category === cat.id);
      const isHidden = cat.id !== activeCategory;
      const key = `cat:${cat.id}`;
      const catRows = catCards.flatMap(c => cardRowsFromDiff(c, rowByPath).all);
      const changeable = catRows.filter(r => r.available && !r.inapplicableInPreset && r.currentValue !== proposedValue(r, options) && !r.manualOnly);
      const count = changeable.filter(r => selected.has(r.itemKey)).length;
      return `<section class="qs-exp-diff-group" id="expPanel-${esc(cat.id)}" role="tabpanel"
        aria-labelledby="expTab-${esc(cat.id)}" data-exp-cat-panel="${esc(cat.id)}"
        data-exp-group-section="${esc(key)}"${isHidden ? " hidden" : ""}>
        <div class="exp-cat-panel-head">
          <div class="exp-cat-panel-copy">
            <h4>${esc(cat.label)}</h4>
            <p>${esc(cat.subtitle)}</p>
          </div>
          <span class="qs-exp-group-tags" data-exp-group-tags${changeable.length ? "" : " hidden"}>
            <span class="qs-exp-group-count" data-exp-group-count>${count}/${changeable.length} 项</span>
            <button type="button" class="qs-exp-group-toggle" data-exp-toggle-group="${esc(key)}">${changeable.length && count === changeable.length ? "取消本类安全项" : "全选本类安全项"}</button>
          </span>
        </div>
        <div class="exp-card-grid">${catCards.map(c => renderCapabilityCard(c, rowByPath, selected, options, shadowKeys, expandedCards, rowByKey)).join("")}</div>
      </section>`;
    }).join("");

    const ecosystemPanel = `<section class="exp-cat-panel exp-eco-panel" id="expPanel-ecosystem_shield" role="tabpanel"
      aria-labelledby="expTab-ecosystem_shield" data-exp-cat-panel="ecosystem_shield"${activeCategory !== "ecosystem_shield" ? " hidden" : ""}>
      ${safeguards}
      <div class="exp-cep-slot-wrap" data-exp-cep-wrap>
        <div class="cep-contrib-slot-host" data-cep-contrib-slot="smart_upgrade" data-cep-slot-variant="dialog" hidden></div>
      </div>
      ${ecosystem}
      ${links}
    </section>`;

    const preservedBanner = `<div class="exp-preserved-banner" data-exp-preserved-banner${diff.preservedRows.length ? "" : " hidden"}>
          <span data-exp-preserved-head>已达更高档 · 自动保留 ${diff.preservedRows.length} 项：</span>
          <strong data-exp-preserved-list>${esc(diff.preservedRows.map(r => `${r.label}（${r.currentLabel}）`).join("、"))}</strong>
        </div>`;

    return `<form class="qs-exp-dialog-form" data-exp-workbench-form method="dialog" data-exp-active-preset="${esc(preset.id)}" data-exp-searching="false" data-exp-filtered="false">
      <header class="qs-exp-dialog-head">
        <span class="qs-exp-dialog-mark" aria-hidden="true" data-exp-head-icon>${preset.icon}</span>
        <div class="qs-exp-dialog-head-copy">
          <div class="qs-exp-dialog-kicker-row">
            <span class="qs-kicker">体验模式 · 灵动升级工作台</span>
            <span class="qs-exp-dialog-badge${featured ? " is-featured" : ""}" data-exp-head-badge>${esc(preset.badge)}</span>
            <span class="exp-enabled-counter" data-exp-enabled-counter>已开启 ${enabledCardCount} / ${CAPABILITY_CARDS.length} 项能力</span>
          </div>
          <h3 id="qsExpDialogTitle" data-exp-head-title>${esc(preset.modalTitle)}</h3>
        </div>
        <div class="exp-head-tools">
          <button type="button" class="qs-exp-link exp-restore-btn" data-exp-restore-recommended>↻ 恢复推荐</button>
          <button type="button" class="qs-exp-dialog-close" data-exp-close aria-label="关闭弹窗">${ICON_CLOSE}</button>
        </div>
      </header>
      <div class="qs-exp-dialog-toolbar" data-exp-toolbar>
        <div class="qs-exp-picker">
          <div class="qs-exp-search-box">
            <span class="qs-exp-search-icon" aria-hidden="true">${ICON_SEARCH}</span>
            <input type="search" data-exp-filter autocomplete="off" placeholder="搜索 50 项灵动能力或配置键（如：短起手 / 主动换头像 / 表情）" aria-label="查找本方案内的设置">
            <button type="button" class="qs-exp-search-clear" data-exp-clear-query aria-label="清空搜索" hidden>${ICON_CLOSE}</button>
          </div>
        </div>
        <div class="qs-exp-diff-meta" aria-live="polite">
          <div class="qs-exp-diff-meta-main">
            <strong data-exp-count>已选 ${selected.size} 项</strong>
            <span data-exp-stats></span>
            <span class="qs-exp-core-title" data-exp-tier-summary>${featured ? `推荐升级项 ${core.length} · 可选进阶体验 ${optional.length}` : `可恢复经典项 ${core.length}`}</span>
          </div>
          <div class="exp-active-filters" data-exp-active-filters hidden>
            <span class="exp-active-filter-summary" data-exp-active-filter-summary></span>
            <button type="button" class="exp-clear-filters-btn" data-exp-clear-filters>× 清空筛选</button>
          </div>
        </div>
      </div>
      <div class="qs-exp-dialog-body">
        <p class="qs-exp-dialog-lead" data-exp-head-summary>${esc(preset.summary)}</p>
        ${scenePillsHtml}
        ${renderScopeBarMarkup(state.routes, state.writeLayer || diff.writeLayer)}
        ${categoryTabsHtml}
        <div class="exp-body-filters-row">
          ${statusPillsHtml}
          <div class="qs-exp-pick-buttons" role="group" aria-label="批量选择">
            <button type="button" class="qs-exp-link" data-exp-select="recommended">推荐项</button>
            <button type="button" class="qs-exp-link" data-exp-select="all">全选安全项</button>
            <button type="button" class="qs-exp-link" data-exp-select="none">取消全选</button>
          </div>
        </div>
        ${preservedBanner}
        <div class="qs-exp-empty" data-exp-all-matched${!core.length && !selected.size ? "" : " hidden"}><strong>当前已符合所选方案的核心推荐配置（已是当前配置）</strong><span>可切换到各分类按需展开微调，或手动勾选带「需手动确认」标记的高敏能力。</span></div>
        <div data-exp-no-match role="status" hidden>没有符合条件的设置。</div>
        <div class="exp-workbench-panels" data-exp-core>
          ${operableCategoryPanels}
          ${ecosystemPanel}
        </div>
        ${diff.includesTrueSleep ? `<div class="qs-exp-sleep-note" data-exp-sleep>${ICON_MOON}<span>选择「真睡到醒再补看」后，角色会在醒来时再处理睡眠期间的私聊。</span></div>` : ""}
        ${diff.hints.length ? `<details class="qs-exp-fold" data-exp-fold="hints"><summary>生效条件<span>${diff.hints.length} 条</span></summary>
          <div class="exp-dialog-hints">${diff.hints.map(hint => `<p class="exp-dialog-hint">${esc(hint)}</p>`).join("")}</div></details>` : ""}
      </div>
      <footer class="qs-exp-dialog-actions">
        <div class="exp-outside-bar" data-exp-outside-bar role="region" aria-label="筛选外已选项处理" hidden>
          <span class="exp-outside-bar-copy" data-exp-outside-copy></span>
          <div class="exp-outside-bar-actions">
            <button type="button" class="exp-foot-action-btn is-primary-soft" data-exp-view-selected>清空筛选查看已选</button>
            <button type="button" class="exp-foot-action-btn" data-exp-keep-visible-only>仅保留当前可见已选</button>
          </div>
        </div>
        <div class="qs-exp-dialog-actions-row">
          <div class="qs-exp-feedback">
            <p class="qs-exp-dialog-status" data-exp-status role="status" hidden></p>
            <span class="qs-exp-dialog-foot-hint" data-exp-foot-hint>只写入已选项 · 红档需手动确认</span>
          </div>
          <div class="qs-exp-dialog-btns">
            <button type="button" class="button" data-exp-close>取消</button>
            <button type="button" class="button primary" data-exp-confirm ${selected.size ? "" : "disabled"}>${selected.size
              ? `确认应用（${selected.size} 项）` : core.length ? "未选择变更项" : "已是当前配置"}</button>
          </div>
        </div>
      </footer>
    </form>`;
  }

  async function copyExperiencePath(text, container = null) {
    const value = String(text ?? "");
    if (!value) return false;
    // 1. Prefer temporary <textarea> + document.execCommand("copy") inside the active
    //    container (e.g. modal <dialog> top layer), which avoids Chromium's iframe
    //    Permissions Policy console error when allow="clipboard-write" is not set.
    const doc = typeof document !== "undefined" ? document : null;
    const host = (container && typeof container.appendChild === "function")
      ? container
      : doc?.body;
    if (host && typeof doc?.createElement === "function" && typeof doc?.execCommand === "function") {
      const prevFocus = doc.activeElement;
      let area = null;
      try {
        area = doc.createElement("textarea");
        area.value = value;
        area.setAttribute?.("readonly", "");
        area.setAttribute?.("aria-hidden", "true");
        area.tabIndex = -1;
        if (area.style) {
          area.style.cssText = "position:fixed;left:-9999px;top:0;opacity:0;pointer-events:none";
        }
        host.appendChild(area);
        area.focus?.({ preventScroll: true });
        area.select?.();
        area.setSelectionRange?.(0, value.length);
        if (doc.execCommand("copy")) return true;
      } catch {
        /* fall through to guarded Clipboard API check */
      } finally {
        try {
          if (typeof area?.remove === "function") area.remove();
          else if (area && typeof host.removeChild === "function") host.removeChild(area);
        } catch {}
        try {
          if (prevFocus && prevFocus !== area && typeof prevFocus.focus === "function") {
            prevFocus.focus({ preventScroll: true });
          }
        } catch {}
      }
    }
    // 2. Fallback to Async Clipboard API only when not blocked by iframe Permissions Policy.
    if (typeof navigator === "undefined" || typeof navigator?.clipboard?.writeText !== "function") {
      return false;
    }
    const policy = doc?.permissionsPolicy || doc?.featurePolicy;
    if (typeof policy?.allowsFeature === "function") {
      try {
        if (!policy.allowsFeature("clipboard-write")) return false;
      } catch {
        return false;
      }
    }
    let inIframe = false;
    try {
      inIframe = typeof window !== "undefined" && window.self !== window.top;
    } catch {
      inIframe = true;
    }
    if (inIframe) {
      let allowed = false;
      try {
        const allowAttr = window.frameElement?.getAttribute?.("allow");
        if (typeof allowAttr === "string" && /\bclipboard-write\b/i.test(allowAttr)) {
          allowed = true;
        }
      } catch {
        /* cross-origin frameElement throws; stay conservative */
      }
      if (!allowed && typeof navigator?.permissions?.query === "function") {
        try {
          const perm = await navigator.permissions.query({ name: "clipboard-write" });
          allowed = perm?.state === "granted";
        } catch {
          allowed = false;
        }
      }
      if (!allowed) return false;
    } else if (typeof navigator?.permissions?.query === "function") {
      try {
        const perm = await navigator.permissions.query({ name: "clipboard-write" });
        if (perm?.state === "denied") return false;
      } catch {
        /* some browsers reject "clipboard-write" permission queries */
      }
    }
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      return false;
    }
  }
  if (typeof window !== "undefined") {
    window.CompanionClipboard = { copyText: copyExperiencePath };
  }

  function matchExperienceRow(row, rawField) {
    const cleanField = String(rawField || "").trim().replace(/^astrbot_plugin_private_companion\./, "");
    if (!cleanField || !row) return false;
    return row.path === cleanField || row.canonicalPath === cleanField
      || (Array.isArray(row.pathAliases) && row.pathAliases.includes(cleanField));
  }

  let activeWorkbenchController = null;

  function prefersReducedMotionNow() {
    if (typeof document === "undefined") return false;
    const motion = document.documentElement?.dataset?.motion || "";
    if (motion === "low" || motion === "off" || document.body?.classList?.contains?.("reduce-motion")) return true;
    try {
      return Boolean(typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
    } catch { return false; }
  }

  async function openExperiencePresetDialog(presetId, { onApplied = null, field = "" } = {}) {
    let activePreset = EXPERIENCE_PRESETS.find(item => item.id === presetId);
    if (!activePreset) return { ok: false, message: "未找到对应的体验预设。" };
    const dialog = document.createElement?.("dialog");
    if (typeof dialog?.showModal !== "function" || !document.body) {
      return { ok: false, message: "暂时无法打开确认窗口，请刷新后重试。" };
    }
    const opener = document.activeElement;
    let live = await readExperienceLiveState();
    if (!sameScope(live)) return { ok: false, message: "会话已切换，请重新预览。" };
    cachedLive = { scopeKey: live.scopeKey, status: detectActiveExperiencePreset(live), updatedAt: Date.now(), promise: null };
    notifyListeners();
    let diff = computeExperienceDiff(activePreset, live);
    const defaults = () => new Set(diff.allRows.filter(row => row.defaultChecked && !row.manualOnly).map(row => row.itemKey));
    const batchId = opKey("exp-batch");
    let selected = defaults(), choices = {}, shadowKeys = new Set();
    let activeCategory = MENTAL_CATEGORIES[0].id;
    let statusFilter = "all";
    const expandedCards = new Set();
    const collapsedCards = new Set();
    let lastQuery = "";
    let foldOpenBeforeSearch = null;
    let currentOutsideCount = 0;
    let retry = false, busy = false;
    if (field) {
      const targetRow = diff.allRows.find(row => matchExperienceRow(row, field));
      selected = new Set(targetRow && targetRow.available ? [targetRow.itemKey] : []);
      const cardMeta = CARD_BY_PATH.get(targetRow?.canonicalPath || String(field).trim());
      if (cardMeta) {
        activeCategory = cardMeta.categoryId;
        expandedCards.add(cardMeta.cardId);
      }
    }
    return new Promise(resolve => {
      const one = selector => dialog.querySelector?.(selector);
      const all = selector => Array.from(dialog.querySelectorAll?.(selector) || []);
      const activeRows = () => selectedRows(diff, selected, choices);
      const copyTimers = new Set();
      let filteredKeys = null;
      const visible = row => !filteredKeys || filteredKeys.has(row.itemKey);
      const rowByPathMap = () => {
        const m = new Map();
        for (const r of diff.allRows) {
          m.set(r.canonicalPath, r);
          if (r.path && !m.has(r.path)) m.set(r.path, r);
        }
        return m;
      };
      const visibleSafeGroupBoxes = (section, rMap) => {
        if (!section) return [];
        return [...section.querySelectorAll("[data-exp-item-check]")].filter(b => {
          const cardEl = b.closest?.("[data-exp-card-id]");
          const rowEl = b.closest?.("[data-exp-row]");
          if (cardEl?.hidden || rowEl?.hidden) return false;
          const r = rMap.get(b.dataset.expItemCheck);
          const isManual = Boolean(r && (r.manualOnly || r.riskTier === "manual" || isManualCardPath(r.canonicalPath)));
          return r && r.available && !r.inapplicableInPreset && !isManual && !b.disabled;
        });
      };
      const updateCounts = checked => {
        const applicable = diff.allRows.filter(row => !row.inapplicableInPreset);
        const subset = applicable.filter(visible);
        const editableAll = applicable.filter(row => row.available && (row.currentValue !== proposedValue(row, choices) || row.choices));
        const coreAll = editableAll.filter(row => row.defaultChecked);
        const optionalAll = editableAll.filter(row => row.optional);
        const featured = activePreset.id === "natural_upgraded" || activePreset.id === "geek_flagship";
        const queryActive = Boolean(String(one("[data-exp-filter]")?.value || "").trim());
        const ecoPanelVisible = Boolean(queryActive && !one('[data-exp-cat-panel="ecosystem_shield"]')?.hidden);
        const safeguards = ecoPanelVisible ? all("[data-exp-safeguard]:not([hidden])").length : 0;
        const cepCount = ecoPanelVisible && !one("[data-exp-cep-wrap]")?.hidden
          ? all('[data-cep-contrib-slot="smart_upgrade"] .cep-v25-card:not([hidden])').length : 0;
        const related = ecoPanelVisible ? all("[data-exp-related]:not([hidden])").length : 0;
        const eco = ecoPanelVisible ? all("[data-exp-eco-item]:not([hidden])").length : 0;
        const outside = filteredKeys ? [...checked].filter(key => !filteredKeys.has(key)).length : 0;
        const inside = Math.max(0, checked.size - outside);
        currentOutsideCount = outside;
        const sleep = one("[data-exp-sleep]");
        const sleepKey = "life:rest_sleep_action";
        if (sleep) sleep.hidden = !checked.has(sleepKey) || Boolean(filteredKeys && !filteredKeys.has(sleepKey));
        const count = one("[data-exp-count]");
        if (count) count.textContent = `已选 ${checked.size} 项` + (outside ? `（含筛选外 ${outside} 项）` : "");
        const tierSummary = one("[data-exp-tier-summary]");
        if (tierSummary) {
          tierSummary.textContent = featured
            ? `推荐升级项 ${coreAll.length} · 可选进阶体验 ${optionalAll.length}`
            : `可恢复经典项 ${coreAll.length}`;
        }
        const allMatched = one("[data-exp-all-matched]");
        if (allMatched) allMatched.hidden = Boolean(coreAll.length || checked.size);
        const preservedBanner = one("[data-exp-preserved-banner]");
        if (preservedBanner) {
          preservedBanner.hidden = !diff.preservedRows.length;
          const pHead = preservedBanner.querySelector?.("[data-exp-preserved-head]");
          const pList = preservedBanner.querySelector?.("[data-exp-preserved-list]");
          if (pHead) pHead.textContent = `已达更高档 · 自动保留 ${diff.preservedRows.length} 项：`;
          if (pList) pList.textContent = diff.preservedRows.map(r => `${r.label}（${r.currentLabel}）`).join("、");
        }
        const stats = one("[data-exp-stats]");
        if (stats) {
          const matching = subset.filter(row => row.available && row.currentValue === proposedValue(row, choices)).length;
          const blocked = subset.filter(row => !row.available).length;
          const pending = subset.length - matching - blocked;
          const totalFound = subset.length + safeguards + cepCount + related + eco;
          stats.textContent = [filteredKeys ? `找到 ${totalFound} 项` : `共 ${subset.length} 项`,
            subset.length ? `${pending} 可改` : "", subset.length ? `${matching} 已符合` : "",
            blocked ? `${blocked} 暂不可用` : "", safeguards ? `${safeguards} 护航` : "",
            cepCount ? `${cepCount} 扩展` : "", related ? `${related} 单独配置` : "",
            eco ? `${eco} 跨端指引` : ""].filter(Boolean).join(" · ");
        }
        const outsideBar = one("[data-exp-outside-bar]");
        if (outsideBar) {
          outsideBar.hidden = outside === 0;
          if (outside > 0) {
            const copyEl = outsideBar.querySelector?.("[data-exp-outside-copy]");
            const viewBtn = outsideBar.querySelector?.("[data-exp-view-selected]");
            const keepBtn = outsideBar.querySelector?.("[data-exp-keep-visible-only]");
            if (copyEl) {
              copyEl.textContent = inside > 0
                ? `当前可见已选 ${inside} 项，另有 ${outside} 项在筛选外（请先核对或仅保留当前项）`
                : `另有 ${outside} 项已选在当前筛选外`;
            }
            if (viewBtn) viewBtn.textContent = `清空筛选查看已选(${checked.size})`;
            if (keepBtn) keepBtn.textContent = "仅保留当前可见已选";
          }
        }
        const button = one("[data-exp-confirm]");
        if (button && !busy) {
          const hiddenSelection = outside > 0 && inside === 0;
          const mixedOutside = outside > 0 && inside > 0;
          button.disabled = !checked.size || hiddenSelection;
          if (button.dataset) button.dataset.expReviewNeeded = mixedOutside ? "true" : "";
          button.textContent = hiddenSelection ? "已选项均在筛选外"
            : mixedOutside ? `核对全部 ${checked.size} 项`
            : retry ? "重新拉取并重试"
            : checked.size ? `确认应用（${checked.size} 项）` : coreAll.length ? "未选择变更项" : "已是当前配置";
        }
        const selectAll = one('[data-exp-select="all"]');
        if (selectAll) {
          selectAll.textContent = filteredKeys ? "只选安全结果" : "全选安全项";
          selectAll.disabled = !subset.some(row => row.available && !row.manualOnly && !row.inapplicableInPreset && row.currentValue !== proposedValue(row, choices));
        }
        const hint = one("[data-exp-foot-hint]");
        const global = activeRows().filter(row => row.group.startsWith("host.") || row.group === SEMANTIC || row.group === LAYA_CFG || row.group === CONTACT).length;
        if (hint) {
          hint.textContent = outside
            ? (inside > 0 ? `可见 ${inside} 项 + 筛选外 ${outside} 项 · 核对后写入` : `另有 ${outside} 项在筛选外`)
            : global ? `含 ${global} 项全局设置` : "只写入已选项 · 红档需手动确认";
          hint.classList.toggle("is-important", !!(outside || global));
        }
      };
      const setStatus = (text, error = false) => {
        const status = one("[data-exp-status]");
        if (!status) return;
        status.hidden = !text;
        status.classList?.toggle?.("is-error", error);
        status.textContent = text;
      };
      const finish = result => {
        if (activeWorkbenchController?.dialog === dialog) activeWorkbenchController = null;
        for (const id of copyTimers) clearTimeout(id);
        copyTimers.clear();
        window.CompanionCepSlotRenderer?.unmountSlot?.(one('[data-cep-contrib-slot="smart_upgrade"]'));
        if (dialog.open) dialog.close();
        dialog.remove();
        if (opener?.isConnected) opener.focus({ preventScroll: true });
        resolve(result);
      };
      const patchInPlace = () => {
        const rows = activeRows();
        const checked = new Set(rows.map(row => row.itemKey));
        const rMap = new Map(diff.allRows.map(r => [r.itemKey, r]));
        const byPath = rowByPathMap();
        const rawQuery = String(one("[data-exp-filter]")?.value || "");
        const query = rawQuery.toLowerCase().trim();
        if (query !== lastQuery) {
          collapsedCards.clear();
          lastQuery = query;
        }
        const hasStatusFilter = statusFilter !== "all";
        const hasAnyFilter = Boolean(query || hasStatusFilter);
        filteredKeys = hasAnyFilter ? new Set() : null;
        const directMatchedRowKeys = new Set();

        // 1. Header, Toolbar & 3 Scene Pills (in-place)
        const formEl = one(".qs-exp-dialog-form");
        if (formEl?.dataset) {
          formEl.dataset.expActivePreset = activePreset.id;
          formEl.dataset.expSearching = query ? "true" : "false";
          formEl.dataset.expFiltered = hasAnyFilter ? "true" : "false";
        }
        const clearQueryBtn = one("[data-exp-clear-query]");
        if (clearQueryBtn) clearQueryBtn.hidden = !rawQuery;
        const activeFilterBar = one("[data-exp-active-filters]");
        if (activeFilterBar) {
          activeFilterBar.hidden = !hasAnyFilter;
          if (hasAnyFilter) {
            const summaryEl = activeFilterBar.querySelector?.("[data-exp-active-filter-summary]");
            if (summaryEl) {
              const parts = [];
              if (query) parts.push(`关键词「${rawQuery.trim()}」`);
              if (hasStatusFilter) parts.push(`状态「${STATUS_FILTER_LABELS[statusFilter] || statusFilter}」`);
              summaryEl.textContent = `筛选中：${parts.join(" · ")}`;
            }
          }
        }
        const headIcon = one("[data-exp-head-icon]");
        if (headIcon) headIcon.textContent = activePreset.icon;
        const headTitle = one("[data-exp-head-title]");
        if (headTitle) headTitle.textContent = activePreset.modalTitle;
        const headBadge = one("[data-exp-head-badge]");
        if (headBadge) {
          headBadge.textContent = activePreset.badge;
          headBadge.classList?.toggle?.("is-featured", activePreset.id !== "classic_original");
        }
        const headSummary = one("[data-exp-head-summary]");
        if (headSummary) headSummary.textContent = activePreset.summary;
        for (const pill of all("[data-exp-scene-pill]")) {
          const on = pill.dataset.expScenePill === activePreset.id;
          pill.classList?.toggle?.("is-active", on);
          pill.setAttribute?.("aria-pressed", String(on));
        }

        // 2. Patch every row (checkbox, only-button, status, diff text, choice pills, dependencies, shadow check) in-place
        for (const rowEl of all("[data-exp-row]")) {
          const itemKey = rowEl.dataset.expRow;
          const row = rMap.get(itemKey);
          if (!row) { rowEl.hidden = true; continue; }
          const target = proposedValue(row, choices);
          const matched = row.available && (row.inapplicableInPreset || row.currentValue === target);
          const editable = row.available && !matched && !row.inapplicableInPreset;
          const isChecked = checked.has(itemKey);
          const box = rowEl.querySelector?.("[data-exp-item-check]");
          if (box) {
            box.checked = isChecked;
            box.disabled = !editable;
            box.hidden = !editable;
          }
          const onlyBtn = rowEl.querySelector?.("[data-exp-only]");
          if (onlyBtn) onlyBtn.hidden = !editable;
          const statusEl = rowEl.querySelector?.("[data-exp-row-status]");
          if (statusEl) {
            const nextStatus = !row.available ? "暂不可用" : row.inapplicableInPreset ? "经典保持原配置" : matched ? "已符合" : "";
            statusEl.textContent = nextStatus;
            statusEl.hidden = !nextStatus;
          }
          const preservedEl = rowEl.querySelector?.("[data-exp-row-preserved]");
          if (preservedEl) {
            const nextPreserved = row.preservedHigher ? "已达更高档 · 自动保留" : row.preservedChoice ? "保留手动选择" : "";
            preservedEl.textContent = nextPreserved;
            preservedEl.hidden = !nextPreserved;
          }
          rowEl.classList?.toggle?.("is-skipped", !isChecked);
          rowEl.classList?.toggle?.("is-fixed", !editable);
          const diffValEl = rowEl.querySelector?.("[data-exp-diff-val]");
          if (diffValEl) {
            const strong = diffValEl.querySelector?.("strong");
            const nextText = row.inapplicableInPreset
              ? (row.before === "未知" ? "保持原配置" : row.before)
              : formatExperienceValue(row.field, target);
            if (strong && strong.textContent !== nextText) strong.textContent = nextText;
            const em = diffValEl.querySelector?.("em");
            const arrow = diffValEl.querySelector?.(".qs-exp-diff-arrow");
            if (em) {
              if (em.textContent !== row.before) em.textContent = row.before;
              em.hidden = matched;
            }
            if (arrow) arrow.hidden = matched;
          }
          const choicesWrap = rowEl.querySelector?.("[data-exp-choices-wrap]");
          if (choicesWrap) choicesWrap.hidden = Boolean(row.inapplicableInPreset);
          for (const cp of rowEl.querySelectorAll?.("[data-exp-addon-choice]") || []) {
            const picked = String(cp.dataset.expChoiceValue) === String(target);
            cp.classList?.toggle?.("is-picked", picked);
            cp.setAttribute?.("aria-pressed", String(picked));
          }
          const shadowWrap = rowEl.querySelector?.("[data-exp-shadow-check-wrap]");
          if (shadowWrap) shadowWrap.hidden = !editable;
          const shadowNote = rowEl.querySelector?.("[data-exp-shadow-readonly-note]");
          if (shadowNote) shadowNote.hidden = editable;
          const info = [row.label, row.path, row.groupLabel, row.before, row.after, row.nextValue,
            ...(row.aliases || []), ...(row.compounds || []).flatMap(k => [k, DEBOUNCE_LABELS[k]])];
          const textMatch = !query || info.join(" ").toLowerCase().includes(query);
          if (query && textMatch) directMatchedRowKeys.add(itemKey);
        }
        for (const box of all("[data-exp-clear-shadow]")) {
          const key = box.dataset.expClearShadow;
          const row = rMap.get(key);
          const rowEditable = Boolean(row && row.available && !row.inapplicableInPreset && row.currentValue !== proposedValue(row, choices));
          if (!checked.has(key) || !rowEditable) shadowKeys.delete(key);
          box.checked = shadowKeys.has(key);
          box.disabled = !checked.has(key) || !rowEditable;
        }
        for (const node of all("[data-exp-dependency]")) {
          const depKey = node.dataset.expDependency;
          node.hidden = checked.has(depKey);
          const enableBtn = node.querySelector?.("[data-exp-dep-enable]");
          if (enableBtn) {
            const depRow = rMap.get(depKey);
            enableBtn.hidden = !canEnableDepRow(depRow, choices);
          }
        }

        // 3. Patch all 50 Capability Cards, 5 Category Tabs, and 4+1 Status Filter Pills in-place
        const filterTotals = { all: 0, enabled: 0, recommended: 0, manual: 0, dirty: 0 };
        const catVisibleCounts = new Map(MENTAL_CATEGORIES.map(c => [c.id, 0]));
        let visibleCardsTotal = 0;
        for (const cardEl of all("[data-exp-card-id]")) {
          const card = CARD_BY_ID.get(cardEl.dataset.expCardId);
          if (!card) continue;
          const snap = evaluateCardSnapshot(card, byPath, checked, choices);
          filterTotals.all += 1;
          if (snap.isEnabled) filterTotals.enabled += 1;
          if (snap.isRecommended) filterTotals.recommended += 1;
          if (snap.isManual) filterTotals.manual += 1;
          if (snap.isDirty) filterTotals.dirty += 1;

          cardEl.classList?.toggle?.("is-dirty", snap.isDirty);
          cardEl.classList?.toggle?.("is-enabled", snap.isEnabled);
          cardEl.classList?.toggle?.("is-unavailable", snap.availableRows.length === 0);
          const sw = cardEl.querySelector?.("[data-exp-card-switch]");
          if (sw) {
            sw.checked = snap.switchChecked;
            sw.disabled = snap.switchDisabled;
            const swWrap = sw.closest?.(".exp-switch-wrap");
            if (swWrap) {
              const fallbackStatus = snap.isDirty
                ? `待保存 ${snap.selectedInCard.length} 项`
                : snap.availableRows.length === 0
                  ? (snap.primary?.quietHint || "当前范围不可用")
                  : snap.isEnabled ? "已开启" : "未开启";
              swWrap.title = snap.switchDisabled
                ? (snap.editableRows.length > 0 ? "主能力已符合当前方案，展开抽屉微调子项" : fallbackStatus)
                : `切换「${card.title}」`;
            }
          }
          const statePill = cardEl.querySelector?.("[data-exp-card-state]");
          if (statePill) {
            statePill.textContent = snap.isDirty
              ? `待保存 ${snap.selectedInCard.length} 项`
              : snap.availableRows.length === 0
                ? (snap.primary?.quietHint || "当前范围不可用")
                : snap.isEnabled ? "已开启" : "未开启";
            statePill.classList?.toggle?.("is-dirty", snap.isDirty);
            statePill.classList?.toggle?.("is-on", !snap.isDirty && snap.isEnabled);
          }
          const cardTextMatch = !query
            || [card.title, card.plainEffect, card.cardId].join(" ").toLowerCase().includes(query)
            || snap.all.some(r => directMatchedRowKeys.has(r.itemKey));
          const statusMatch = statusFilter === "all"
            || (statusFilter === "enabled" && snap.isEnabled)
            || (statusFilter === "recommended" && snap.isRecommended)
            || (statusFilter === "manual" && snap.isManual)
            || (statusFilter === "dirty" && snap.isDirty);
          const showCard = cardTextMatch && statusMatch;
          const subHit = Boolean(query && snap.subs.some(r => directMatchedRowKeys.has(r.itemKey)));
          const expanded = !collapsedCards.has(card.cardId) && (expandedCards.has(card.cardId) || subHit);
          cardEl.dataset.expanded = expanded ? "true" : "false";
          const toggleBtn = cardEl.querySelector?.("[data-exp-card-toggle]");
          if (toggleBtn) {
            toggleBtn.setAttribute?.("aria-expanded", String(expanded));
            const lbl = toggleBtn.querySelector?.("[data-exp-drawer-label]");
            if (lbl) lbl.textContent = expanded ? "收起" : (snap.subs.length > 0 ? `微调 ${snap.subs.length} 项` : "查看详情");
          }
          cardEl.hidden = !showCard;
          // Show all rows inside every visible matching card (including master switch context) and highlight direct hits.
          for (const rEl of cardEl.querySelectorAll?.("[data-exp-row]") || []) {
            const rKey = rEl.dataset.expRow;
            const inCard = snap.all.some(r => r.itemKey === rKey);
            if (showCard && inCard) {
              rEl.hidden = false;
              rEl.classList?.toggle?.("is-search-hit", Boolean(query && directMatchedRowKeys.has(rKey)));
              filteredKeys?.add(rKey);
            } else {
              rEl.hidden = !showCard || !inCard;
              rEl.classList?.remove?.("is-search-hit");
            }
          }
          if (showCard) {
            visibleCardsTotal += 1;
            catVisibleCounts.set(card.category, (catVisibleCounts.get(card.category) || 0) + 1);
          }
        }
        const enabledCounter = one("[data-exp-enabled-counter]");
        if (enabledCounter) enabledCounter.textContent = `已开启 ${filterTotals.enabled} / ${CAPABILITY_CARDS.length} 项能力`;

        // 4. Filter safeguards, CEP v2.5 slot, ecosystem & related folds uniformly in Category 5
        const safeguardsFold = one('[data-exp-fold="safeguards"]');
        const ecosystemFold = one('[data-exp-fold="ecosystem"]');
        const relatedFold = one('[data-exp-fold="related"]');
        const cepWrap = one("[data-exp-cep-wrap]");
        const cepSlot = one('[data-cep-contrib-slot="smart_upgrade"]');
        let relatedHits = 0;
        let ecoItemHits = 0;
        let safeguardHits = 0;
        let cepHits = 0;
        for (const node of all("[data-exp-related]")) {
          const link = node.querySelector("[data-exp-path]");
          node.hidden = Boolean(query && ![link?.dataset?.expPath || "", node.textContent].join(" ").toLowerCase().includes(query));
          if (!node.hidden) relatedHits += 1;
        }
        for (const node of all("[data-exp-eco-item]")) {
          const pathText = node.dataset.expEcoItem || "";
          const keywordsText = node.dataset.expEcoKeywords || "";
          const cardEl = node.closest("[data-exp-eco-card]");
          const cardText = [
            cardEl?.querySelector(".qs-exp-eco-title")?.textContent || "",
            cardEl?.querySelector(".qs-exp-eco-badge")?.textContent || "",
            cardEl?.querySelector(".qs-exp-eco-sub")?.textContent || "",
          ].join(" ");
          node.hidden = Boolean(query && ![pathText, keywordsText, cardText, node.textContent].join(" ").toLowerCase().includes(query));
          if (!node.hidden) ecoItemHits += 1;
        }
        for (const card of all("[data-exp-eco-card]")) {
          card.hidden = Boolean(query && !card.querySelector("[data-exp-eco-item]:not([hidden])"));
        }
        for (const sg of all("[data-exp-safeguard]")) {
          sg.hidden = Boolean(query && !sg.textContent.toLowerCase().includes(query));
          if (!sg.hidden) safeguardHits += 1;
        }
        const cepCards = cepSlot ? Array.from(cepSlot.querySelectorAll?.(".cep-v25-card") || []) : [];
        if (query) {
          if (!foldOpenBeforeSearch) {
            foldOpenBeforeSearch = {
              safeguards: Boolean(safeguardsFold?.open),
              ecosystem: Boolean(ecosystemFold?.open),
              related: Boolean(relatedFold?.open),
            };
          }
          for (const cepCard of cepCards) {
            const match = String(cepCard.textContent || "").toLowerCase().includes(query);
            cepCard.hidden = !match;
            if (match) cepHits += 1;
          }
          if (cepWrap) cepWrap.hidden = cepHits === 0;
          if (cepSlot?.dataset) cepSlot.dataset.expSearchHidden = cepHits === 0 ? "true" : "";
          if (safeguardsFold) {
            safeguardsFold.hidden = safeguardHits === 0;
            if (safeguardHits > 0) safeguardsFold.open = true;
          }
          if (ecosystemFold) {
            ecosystemFold.hidden = ecoItemHits === 0;
            if (ecoItemHits > 0) ecosystemFold.open = true;
          }
          if (relatedFold) {
            relatedFold.hidden = relatedHits === 0;
            if (relatedHits > 0) relatedFold.open = true;
          }
        } else {
          if (foldOpenBeforeSearch) {
            if (safeguardsFold) safeguardsFold.open = foldOpenBeforeSearch.safeguards;
            if (ecosystemFold) ecosystemFold.open = foldOpenBeforeSearch.ecosystem;
            if (relatedFold) relatedFold.open = foldOpenBeforeSearch.related;
            foldOpenBeforeSearch = null;
          }
          if (safeguardsFold) safeguardsFold.hidden = false;
          if (ecosystemFold) ecosystemFold.hidden = false;
          if (relatedFold) relatedFold.hidden = false;
          if (cepWrap) cepWrap.hidden = false;
          if (cepSlot?.dataset) cepSlot.dataset.expSearchHidden = "";
          for (const cepCard of cepCards) cepCard.hidden = false;
        }
        const ecoHits = hasStatusFilter
          ? 0
          : (query ? (safeguardHits + cepHits + ecoItemHits + relatedHits) : (BUILTIN_SAFEGUARDS.length + ECOSYSTEM_UPGRADE_LINKS.length));
        catVisibleCounts.set("ecosystem_shield", ecoHits);

        // 5. Category Tabs & Panel Visibility (during search or dirty review show all categories with hits!)
        const showMultiPanels = Boolean(query || statusFilter === "dirty");
        for (const tabBtn of all("[data-exp-cat-tab]")) {
          const cid = tabBtn.dataset.expCatTab;
          const isSel = cid === activeCategory;
          tabBtn.classList?.toggle?.("is-active", isSel);
          tabBtn.setAttribute?.("aria-selected", String(isSel));
          const cntEl = tabBtn.querySelector?.("[data-exp-cat-count]");
          if (cntEl) cntEl.textContent = String(catVisibleCounts.get(cid) || 0);
        }
        for (const panel of all("[data-exp-cat-panel]")) {
          const cid = panel.dataset.expCatPanel;
          if (showMultiPanels) {
            panel.hidden = (catVisibleCounts.get(cid) || 0) === 0;
          } else {
            panel.hidden = cid !== activeCategory;
          }
        }
        for (const fBtn of all("[data-exp-status-filter]")) {
          const fid = fBtn.dataset.expStatusFilter;
          const isSel = fid === statusFilter;
          fBtn.classList?.toggle?.("is-active", isSel);
          fBtn.setAttribute?.("aria-pressed", String(isSel));
          if (fid === "dirty") fBtn.hidden = filterTotals.dirty === 0 && !isSel;
          const cEl = fBtn.querySelector?.("[data-exp-filter-count]");
          if (cEl) cEl.textContent = String(filterTotals[fid] || 0);
        }
        for (const group of all("[data-exp-group-section]")) {
          const toggle = group.querySelector("[data-exp-toggle-group]");
          if (!toggle) continue;
          const boxes = visibleSafeGroupBoxes(group, rMap);
          const tagsWrap = group.querySelector("[data-exp-group-tags]");
          if (tagsWrap) tagsWrap.hidden = boxes.length === 0;
          const cnt = boxes.filter(b => b.checked).length;
          const cntEl = group.querySelector("[data-exp-group-count]");
          if (cntEl) cntEl.textContent = `${cnt}/${boxes.length} 项`;
          toggle.textContent = boxes.length && cnt === boxes.length ? "取消本类安全项" : "全选本类安全项";
        }
        const empty = one("[data-exp-no-match]");
        const currentTabHasContent = showMultiPanels
          ? (visibleCardsTotal + ecoHits > 0)
          : ((activeCategory === "ecosystem_shield" && !hasStatusFilter) || (catVisibleCounts.get(activeCategory) || 0) > 0);
        if (empty) empty.hidden = currentTabHasContent;
        updateCounts(checked);
      };

      const mountFresh = () => {
        const query = one("[data-exp-filter]")?.value || "";
        const scroll = one(".qs-exp-dialog-body")?.scrollTop || 0;
        if (typeof window !== "undefined" && typeof window.CompanionCepSlotRenderer?.unmountSlot === "function") {
          dialog.querySelectorAll?.("[data-cep-contrib-slot]")?.forEach(slotEl => {
            window.CompanionCepSlotRenderer.unmountSlot(slotEl);
          });
        }
        dialog.innerHTML = experienceDiffDialogMarkup(activePreset, diff, {
          routes: live.routes, writeLayer: live.writeLayer, selectedKeys: selected,
          optionalSelections: choices, shadowKeys, expandedCards, activeCategory, statusFilter,
        });
        const input = one("[data-exp-filter]");
        if (input) input.value = query;
        patchInPlace();
        hydrateDynamicSlots(dialog, {
          onHydrated: () => {
            if (dialog.isConnected) patchInPlace();
          },
        });
        const body = one(".qs-exp-dialog-body");
        if (body) body.scrollTop = scroll;
      };

      const clearAllFilters = () => {
        const filterInput = one("[data-exp-filter]");
        if (filterInput) filterInput.value = "";
        statusFilter = "all";
        collapsedCards.clear();
        if (!retry) setStatus("");
        patchInPlace();
        const body = one(".qs-exp-dialog-body");
        if (body) body.scrollTop = 0;
      };

      const openSelectedReview = () => {
        const filterInput = one("[data-exp-filter]");
        if (filterInput) filterInput.value = "";
        collapsedCards.clear();
        statusFilter = "dirty";
        const byPath = rowByPathMap();
        const checkedSet = new Set(activeRows().map(r => r.itemKey));
        const firstDirtyCard = CAPABILITY_CARDS.find(c => evaluateCardSnapshot(c, byPath, checkedSet, choices).isDirty);
        if (firstDirtyCard) activeCategory = firstDirtyCard.category;
        patchInPlace();
        const body = one(".qs-exp-dialog-body");
        if (body) body.scrollTop = 0;
        setStatus(`已清空筛选并展示全部 ${checkedSet.size} 项已选设置，核对无误后点击「确认应用」即可保存。`);
      };

      const focusRowInDialog = (itemKey, { keepFilter = true } = {}) => {
        const row = diff.allRows.find(item => item.itemKey === itemKey);
        if (!row) return false;
        const cardMeta = CARD_BY_PATH.get(row.canonicalPath) || CARD_BY_PATH.get(row.path);
        if (cardMeta) {
          collapsedCards.delete(cardMeta.cardId);
          expandedCards.add(cardMeta.cardId);
        }
        patchInPlace();
        let node = one(`[data-exp-row="${row.itemKey}"]`);
        let cardEl = node?.closest?.("[data-exp-card-id]") || null;
        const panelEl = cardEl?.closest?.("[data-exp-cat-panel]") || null;
        let resetNotice = false;
        if (!node || cardEl?.hidden || panelEl?.hidden || !keepFilter) {
          if (cardMeta) activeCategory = cardMeta.categoryId;
          const filterInput = one("[data-exp-filter]");
          if (cardEl?.hidden || !keepFilter) {
            if (statusFilter !== "all" || (filterInput && filterInput.value)) {
              statusFilter = "all";
              if (filterInput) filterInput.value = "";
              resetNotice = true;
            }
          }
          patchInPlace();
          node = one(`[data-exp-row="${row.itemKey}"]`);
          cardEl = node?.closest?.("[data-exp-card-id]") || null;
        }
        if (resetNotice) setStatus("已切换至「全部」以展示目标设置。");
        if (!node) return false;
        if (cardEl?.dataset) cardEl.dataset.expanded = "true";
        const details = node.closest?.("details") || null;
        if (details) details.open = true;
        node.classList?.add?.("is-search-focus");
        node.classList?.add?.("is-search-target");
        cardEl?.classList?.add?.("is-search-target");
        const glowTimer = setTimeout(() => {
          copyTimers.delete(glowTimer);
          node.classList?.remove?.("is-search-target");
          cardEl?.classList?.remove?.("is-search-target");
        }, 2400);
        glowTimer?.unref?.();
        copyTimers.add(glowTimer);

        let userScrolled = false;
        const body = one(".qs-exp-dialog-body");
        const onUserScroll = () => { userScrolled = true; };
        for (const evName of ["wheel", "touchstart", "pointerdown"]) {
          body?.addEventListener?.(evName, onUserScroll, { passive: true, once: true });
        }
        const scrollBehavior = keepFilter && !prefersReducedMotionNow() ? "smooth" : "instant";
        const scrollTarget = () => {
          if (userScrolled || !dialog.open || node.isConnected === false) return;
          node.scrollIntoView?.({ block: "center", behavior: scrollBehavior });
        };
        scrollTarget();
        node.querySelector?.("input,button")?.focus?.({ preventScroll: true });
        const raf = typeof window !== "undefined" && typeof window.requestAnimationFrame === "function"
          ? window.requestAnimationFrame.bind(window)
          : null;
        if (raf) {
          raf(() => { raf(scrollTarget); });
        }
        const watchEl = details || cardEl?.querySelector?.(".exp-card-drawer") || null;
        if (watchEl && typeof setTimeout === "function") {
          let settled = false;
          const onTransitionEnd = event => {
            if (settled) return;
            if (event?.target && event.target !== watchEl) return;
            if (event?.propertyName && event.propertyName !== "height" && event.propertyName !== "grid-template-rows") return;
            settled = true;
            watchEl.removeEventListener?.("transitionend", onTransitionEnd);
            scrollTarget();
          };
          watchEl.addEventListener?.("transitionend", onTransitionEnd);
          const settleId = setTimeout(() => {
            copyTimers.delete(settleId);
            watchEl.removeEventListener?.("transitionend", onTransitionEnd);
            if (!settled) {
              settled = true;
              scrollTarget();
            }
          }, 260);
          settleId?.unref?.();
          copyTimers.add(settleId);
          dialog.addEventListener?.("close", () => {
            settled = true;
            watchEl.removeEventListener?.("transitionend", onTransitionEnd);
          }, { once: true });
        }
        return true;
      };

      const focusFieldInDialog = rawField => {
        const row = diff.allRows.find(item => matchExperienceRow(item, rawField));
        if (!row) return false;
        return focusRowInDialog(row.itemKey, { keepFilter: false });
      };

      activeWorkbenchController = { dialog, focusField: focusFieldInDialog };
      dialog.className = "qs-exp-dialog";
      dialog.setAttribute("aria-modal", "true");
      dialog.setAttribute("aria-labelledby", "qsExpDialogTitle");
      mountFresh();
      document.body.append(dialog);
      dialog.addEventListener("submit", event => event.preventDefault());
      dialog.addEventListener("cancel", event => {
        event.preventDefault();
        if (!busy) finish({ ok: false, cancelled: true });
      });
      dialog.addEventListener("input", event => {
        if (busy) return;
        if (event.target.matches?.("[data-exp-filter]")) {
          if (!retry) setStatus("");
          patchInPlace();
        }
      });
      dialog.addEventListener("change", event => {
        if (event.target?.closest?.("[data-cep-contrib-slot]")) return;
        if (busy) return;
        if (!retry) setStatus("");
        const box = event.target;
        const cardSwitchId = box.dataset?.expCardSwitch;
        if (cardSwitchId) {
          const card = CARD_BY_ID.get(cardSwitchId);
          const byPath = rowByPathMap();
          if (card) {
            const snap = evaluateCardSnapshot(card, byPath, selected, choices);
            if (snap.primaryEditable) {
              const wantsPreset = snap.primaryProposedEnabled !== snap.primaryEnabled
                ? (box.checked === snap.primaryProposedEnabled)
                : box.checked;
              if (wantsPreset) {
                selected.add(snap.primary.itemKey);
                if (card.riskTier === "manual") setStatus(`已手动勾选高敏项「${card.title}」，点击确认后才会写入。`);
              } else {
                for (const r of snap.all) selected.delete(r.itemKey);
              }
            } else if (!snap.primaryAvailable && snap.editableRows.length > 0) {
              if (box.checked) {
                selected.add(snap.editableRows[0].itemKey);
                if (card.riskTier === "manual") setStatus(`已手动勾选高敏项「${card.title}」，点击确认后才会写入。`);
              } else {
                for (const r of snap.all) selected.delete(r.itemKey);
              }
            }
          }
          patchInPlace();
          return;
        }
        const isShadow = box.dataset?.expClearShadow;
        const key = isShadow || box.dataset?.expItemCheck;
        if (!key) return;
        const target = isShadow ? shadowKeys : selected;
        if (box.checked) target.add(key);
        else target.delete(key);
        patchInPlace();
      });
      const freeze = flag => {
        busy = flag;
        dialog.setAttribute("aria-busy", String(flag));
        const body = one(".qs-exp-dialog-body");
        if (body) body.inert = flag;
        const toolbar = one(".qs-exp-dialog-toolbar");
        if (toolbar) toolbar.inert = flag;
        const outsideBar = one("[data-exp-outside-bar]");
        if (outsideBar) outsideBar.inert = flag;
        for (const button of all("[data-exp-close], [data-exp-restore-recommended], [data-exp-clear-query], [data-exp-clear-filters], [data-exp-view-selected], [data-exp-keep-visible-only]")) {
          button.disabled = flag;
        }
        const filterInput = one("[data-exp-filter]");
        if (filterInput) filterInput.disabled = flag;
        const confirmBtn = one("[data-exp-confirm]");
        if (confirmBtn) confirmBtn.disabled = flag || (!retry && activeRows().length === 0);
      };
      dialog.addEventListener("click", async event => {
        if (busy) return;
        const closest = selector => event.target?.closest?.(selector);
        if (event.target === dialog && typeof dialog.getBoundingClientRect === "function") {
          const box = dialog.getBoundingClientRect();
          if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) {
            finish({ ok: false, cancelled: true });
            return;
          }
        }
        if (closest("[data-exp-close]")) {
          finish({ ok: false, cancelled: true });
          return;
        }
        if (closest("[data-exp-clear-query]")) {
          const filterInput = one("[data-exp-filter]");
          if (filterInput) filterInput.value = "";
          collapsedCards.clear();
          if (!retry) setStatus("");
          patchInPlace();
          filterInput?.focus?.({ preventScroll: true });
          return;
        }
        if (closest("[data-exp-clear-filters]")) {
          clearAllFilters();
          return;
        }
        if (closest("[data-exp-view-selected]")) {
          openSelectedReview();
          return;
        }
        if (closest("[data-exp-keep-visible-only]")) {
          if (filteredKeys) {
            const removed = [...selected].filter(k => !filteredKeys.has(k)).length;
            selected = new Set([...selected].filter(k => filteredKeys.has(k)));
            for (const k of [...shadowKeys]) {
              if (!selected.has(k)) shadowKeys.delete(k);
            }
            patchInPlace();
            setStatus(selected.size > 0
              ? `已取消筛选外 ${removed} 项，当前仅保留可见已选 ${selected.size} 项。`
              : `已取消筛选外 ${removed} 项，现可在当前结果中按需勾选。`);
          }
          return;
        }
        const depLocate = closest("[data-exp-dep-locate]");
        if (depLocate) {
          const depKey = depLocate.dataset.expDepLocate;
          if (depKey) focusRowInDialog(depKey, { keepFilter: true });
          return;
        }
        const depEnable = closest("[data-exp-dep-enable]");
        if (depEnable) {
          const depKey = depEnable.dataset.expDepEnable;
          const depRow = diff.allRows.find(r => r.itemKey === depKey);
          if (canEnableDepRow(depRow, choices)) {
            selected.add(depRow.itemKey);
            patchInPlace();
            focusRowInDialog(depRow.itemKey, { keepFilter: true });
            setStatus(`已勾选前提总开关「${depRow.label}」，确认应用后一并保存。`);
          }
          return;
        }
        const scenePill = closest("[data-exp-scene-pill]");
        if (scenePill) {
          const nextId = scenePill.dataset.expScenePill;
          const nextPreset = EXPERIENCE_PRESETS.find(p => p.id === nextId);
          if (nextPreset && nextPreset.id !== activePreset.id) {
            activePreset = nextPreset;
            diff = computeExperienceDiff(activePreset, live);
            choices = {};
            shadowKeys.clear();
            selected = defaults();
            if (statusFilter === "dirty" && selected.size === 0) statusFilter = "all";
            retry = false;
            setStatus(`已切换预览方案至「${activePreset.shortTitle || activePreset.title}」（红档高敏项均未自动勾选）。`);
            patchInPlace();
          }
          return;
        }
        if (closest("[data-exp-restore-recommended]")) {
          const recPreset = EXPERIENCE_PRESETS.find(p => p.id === "natural_upgraded");
          if (recPreset) {
            activePreset = recPreset;
            diff = computeExperienceDiff(activePreset, live);
            choices = {};
            shadowKeys.clear();
            selected = defaults();
            statusFilter = "all";
            collapsedCards.clear();
            const filterInput = one("[data-exp-filter]");
            if (filterInput) filterInput.value = "";
            retry = false;
            setStatus("已选中「真人灵魂推荐」安全推荐差异，确认后生效（24 小时内可撤销）。");
            patchInPlace();
          }
          return;
        }
        const catTab = closest("[data-exp-cat-tab]");
        if (catTab) {
          activeCategory = catTab.dataset.expCatTab;
          patchInPlace();
          const queryNow = String(one("[data-exp-filter]")?.value || "").trim();
          if (queryNow || statusFilter === "dirty") {
            const targetPanel = one(`[data-exp-cat-panel="${activeCategory}"]:not([hidden])`);
            targetPanel?.scrollIntoView?.({ block: "start", behavior: prefersReducedMotionNow() ? "instant" : "smooth" });
          }
          return;
        }
        const statusBtn = closest("[data-exp-status-filter]");
        if (statusBtn) {
          statusFilter = statusBtn.dataset.expStatusFilter;
          if (activeCategory === "ecosystem_shield" && statusFilter !== "all") {
            activeCategory = MENTAL_CATEGORIES[0].id;
          }
          patchInPlace();
          if (statusFilter !== "all" && statusFilter !== "dirty" && !String(one("[data-exp-filter]")?.value || "").trim()) {
            const curPanel = one(`[data-exp-cat-panel="${activeCategory}"]`);
            const hasVisibleInCur = Boolean(curPanel?.querySelector?.("[data-exp-card-id]:not([hidden])"));
            if (!hasVisibleInCur) {
              const firstNonEmpty = MENTAL_CATEGORIES.find(c => !c.readonly
                && Boolean(one(`[data-exp-cat-panel="${c.id}"] [data-exp-card-id]:not([hidden])`)));
              if (firstNonEmpty) {
                activeCategory = firstNonEmpty.id;
                patchInPlace();
              }
            }
          }
          return;
        }
        const cardToggle = closest("[data-exp-card-toggle]");
        if (cardToggle) {
          const cid = cardToggle.dataset.expCardToggle;
          const cardEl = cardToggle.closest?.("[data-exp-card-id]");
          const isCurrentlyExpanded = cardEl?.dataset?.expanded === "true";
          if (isCurrentlyExpanded) {
            expandedCards.delete(cid);
            collapsedCards.add(cid);
          } else {
            collapsedCards.delete(cid);
            expandedCards.add(cid);
          }
          patchInPlace();
          return;
        }
        const ecoBtn = closest("[data-exp-eco-action]");
        if (ecoBtn) {
          const ecoAction = ecoBtn.dataset.expEcoAction;
          const ecoPlugin = ecoBtn.dataset.expEcoPlugin || "";
          const ecoPath = ecoBtn.dataset.expEcoPath || "";
          const ecoCopy = ecoBtn.dataset.expEcoCopy || ecoPath;
          const ecoCopyKind = ecoBtn.dataset.expEcoCopyKind || "path";
          const ecoLabel = ecoBtn.dataset.expEcoLabel || ecoPath;
          const ecoHint = ecoBtn.dataset.expEcoHint || "";
          if (ecoAction === "plugin_config" && ecoPlugin && window.CompanionSettings?.openPluginConfig) {
            finish({ ok: false, cancelled: true, navigatedTo: `${ecoPlugin}:${ecoPath}` });
            await window.CompanionSettings.openPluginConfig(ecoPlugin, ecoPath, { label: ecoLabel, hint: ecoHint });
            return;
          }
          if (!ecoBtn.dataset.expOrigLabel) ecoBtn.dataset.expOrigLabel = ecoBtn.textContent || "复制";
          if (ecoBtn._expCopyTimer) {
            clearTimeout(ecoBtn._expCopyTimer);
            copyTimers.delete(ecoBtn._expCopyTimer);
            ecoBtn._expCopyTimer = null;
          }
          const itemEl = ecoBtn.closest?.("[data-exp-eco-item]");
          const copied = await copyExperiencePath(ecoCopy, dialog);
          if (copied) {
            itemEl?.querySelector?.(".qs-exp-eco-manual-copy")?.remove?.();
            ecoBtn.textContent = "已复制 ✓";
            ecoBtn.classList?.add?.("is-copied");
            const resetId = setTimeout(() => {
              copyTimers.delete(resetId);
              ecoBtn._expCopyTimer = null;
              if (ecoBtn.isConnected !== false) {
                ecoBtn.textContent = ecoBtn.dataset.expOrigLabel || "复制";
                ecoBtn.classList?.remove?.("is-copied");
              }
            }, 1800);
            resetId?.unref?.();
            ecoBtn._expCopyTimer = resetId;
            copyTimers.add(resetId);
            setStatus(ecoCopyKind === "keyword"
              ? `已复制搜索关键词「${ecoCopy}」，请在陪伴空间 App 设置搜索框粘贴定位。`
              : `已复制配置路径「${ecoCopy}」，请在对应端设置中粘贴搜索。`);
          } else {
            ecoBtn.textContent = "请下方复制";
            ecoBtn.classList?.remove?.("is-copied");
            const resetId = setTimeout(() => {
              copyTimers.delete(resetId);
              ecoBtn._expCopyTimer = null;
              if (ecoBtn.isConnected !== false) {
                ecoBtn.textContent = ecoBtn.dataset.expOrigLabel || "复制";
              }
            }, 2200);
            resetId?.unref?.();
            ecoBtn._expCopyTimer = resetId;
            copyTimers.add(resetId);
            if (itemEl && typeof document?.createElement === "function") {
              let box = itemEl.querySelector?.(".qs-exp-eco-manual-copy");
              if (!box) {
                box = document.createElement("div");
                box.className = "qs-exp-eco-manual-copy";
                itemEl.appendChild?.(box);
              }
              box.innerHTML = `<code>${esc(ecoCopy)}</code><small>请选中按 Ctrl+C 复制</small>`;
              const codeEl = box.querySelector?.("code");
              if (codeEl && typeof window?.getSelection === "function" && typeof document?.createRange === "function") {
                try {
                  const range = document.createRange();
                  range.selectNodeContents(codeEl);
                  const sel = window.getSelection();
                  sel?.removeAllRanges?.();
                  sel?.addRange?.(range);
                } catch {}
              }
            }
            setStatus(`剪贴板受限，请复制下方内容「${ecoCopy}」后在对应端搜索。`);
          }
          return;
        }
        const navBtn = closest("[data-exp-nav]");
        const nav = navBtn?.dataset.expNav;
        const layaAnchor = navBtn?.dataset.expLayaAnchor || "";
        const path = closest("[data-exp-path]")?.dataset.expPath;
        if (nav || path) {
          if (!sameScope(live)) { setStatus("会话已变化，请重新打开。", true); return; }
          if (path && !window.CompanionSettings?.openPath) {
            setStatus("当前版本无法直接定位，请在全局搜索中查找此设置。", true);
            return;
          }
          finish({ ok: false, cancelled: true, navigatedTo: path || layaAnchor || nav });
          if (path) await window.CompanionSettings.openPath(path);
          else if (layaAnchor && window.CompanionSettings?.openPath) {
            const opened = await window.CompanionSettings.openPath(layaAnchor, { preferRoot: "#layaControlCenter" });
            if (!opened && nav) window.location.hash = nav;
          } else {
            window.location.hash = nav;
          }
          return;
        }
        const layer = closest("[data-exp-layer]")?.dataset.expLayer;
        if (layer && layer !== live.writeLayer) {
          freeze(true);
          setStatus("正在读取设置…");
          const fresh = await readExperienceLiveState({ writeLayer: layer }).catch(() => null);
          freeze(false);
          if (!sameScope(live) || !sameScope(fresh)) {
            setStatus("读取失败或会话已变化，请重新打开。", true);
            return;
          }
          live = fresh;
          diff = computeExperienceDiff(activePreset, live);
          shadowKeys.clear();
          retry = false;
          mountFresh();
          one(`[data-exp-layer="${layer}"]`)?.focus({ preventScroll: true });
          return;
        }
        const mode = closest("[data-exp-select]")?.dataset.expSelect;
        if (mode) {
          const narrowed = mode === "all" && filteredKeys;
          if (!narrowed) choices = {};
          shadowKeys.clear();
          selected = mode === "recommended" ? defaults()
            : new Set(mode === "all" ? diff.allRows.filter(row => visible(row) && row.available && !row.inapplicableInPreset
              && !row.manualOnly && row.riskTier !== "manual"
              && !isManualCardPath(row.canonicalPath)
              && row.currentValue !== proposedValue(row, choices)).map(row => row.itemKey) : []);
          if (mode === "recommended") {
            if (one("[data-exp-filter]")) one("[data-exp-filter]").value = "";
            statusFilter = "all";
            collapsedCards.clear();
          }
          patchInPlace();
          one(`[data-exp-select="${mode}"]`)?.focus({ preventScroll: true });
          if (mode === "all") {
            setStatus(narrowed ? "只保留了筛选结果中的安全可更改项（红档需手动开启）。" : "已选全部安全可更改项；带「需手动确认」的红档项需逐条亲自开启。");
          }
          return;
        }
        const only = closest("[data-exp-only]")?.dataset.expOnly;
        if (only) {
          selected = new Set([only]);
          shadowKeys.clear();
          patchInPlace();
          const row = diff.allRows.find(item => item.itemKey === only);
          const pending = row.dependencies.map(item => item.label).join("、");
          setStatus(pending ? `确认后保存，启用「${pending}」后生效。` : `仅选「${row.label}」，确认后保存。`);
          closest("[data-exp-row]")?.scrollIntoView({ block: "nearest" });
          return;
        }
        const toggle = closest("[data-exp-toggle-group]");
        if (toggle) {
          if (!retry) setStatus("");
          const rMap = new Map(diff.allRows.map(r => [r.itemKey, r]));
          const boxes = visibleSafeGroupBoxes(toggle.closest("section"), rMap);
          const deselect = boxes.length > 0 && boxes.every(box => box.checked);
          for (const box of boxes) {
            if (deselect) selected.delete(box.dataset.expItemCheck);
            else selected.add(box.dataset.expItemCheck);
          }
          patchInPlace();
          return;
        }
        const pill = closest("[data-exp-addon-choice]");
        if (pill) {
          const id = pill.dataset.expAddonChoice;
          const rawValue = pill.dataset.expChoiceValue;
          const item = diff.allRows.find(row => (row.id === id || row.field === id) && row.available);
          const matchedChoice = item?.choices?.find(choice => String(choice.value) === String(rawValue));
          if (!matchedChoice) return;
          const value = matchedChoice.value;
          choices[item.id || item.field] = { value };
          if (value === item.currentValue) selected.delete(item.itemKey);
          else selected.add(item.itemKey);
          patchInPlace();
          return;
        }
        const confirm = closest("[data-exp-confirm]");
        if (!confirm || confirm.disabled) return;
        if (currentOutsideCount > 0) {
          openSelectedReview();
          return;
        }
        freeze(true);
        confirm.disabled = true;
        confirm.textContent = "正在保存…";
        setStatus(retry ? "正在核对最新配置…" : "正在保存已选设置…");
        if (retry) {
          const fresh = await readExperienceLiveState({ writeLayer: live.writeLayer }).catch(() => null);
          if (!sameScope(fresh) || !sameScope(live)) {
            freeze(false);
            setStatus("范围已变化，请重新打开预览。", true);
            return;
          }
          const changed = activeRows().some(row => live.groups[row.group].token !== fresh.groups[row.group].token)
            || (shadowKeys.size && live.windowReply?.token !== fresh.windowReply?.token);
          retry = false;
          live = fresh;
          diff = computeExperienceDiff(activePreset, fresh);
          if (changed) {
            freeze(false);
            shadowKeys.clear();
            mountFresh();
            setStatus("已读取最新值。请核对剩余变更后再次确认。", true);
            return;
          }
        }
        const clear = activeRows().filter(row => shadowKeys.has(row.itemKey)).flatMap(row => row.shadowedFields);
        const result = await applyExperiencePreset(activePreset.id, {
          liveState: live, selectedKeys: selected, optionalSelections: choices, clearShadowedFields: clear, batchId,
        }).catch(() => ({ ok: false, message: "保存结果未确认，请刷新核对。" }));
        freeze(false);
        if (!sameScope(live)) {
          finish({ ok: false, message: "会话已切换。请回到原会话核对已保存的设置。" });
        } else if (result.ok) {
          refreshSurfacesAfterMutation(result);
          finish(result);
          onApplied?.(result);
        } else {
          retry = true;
          confirm.disabled = false;
          confirm.textContent = "重新拉取并重试";
          setStatus(result.message, true);
        }
      });
      dialog.tabIndex = -1;
      dialog.showModal();
      dialog.focus?.({ preventScroll: true });
      if (field) focusFieldInDialog(field);
    });
  }

  function focusExperienceField(rawField) {
    if (activeWorkbenchController?.dialog?.open) {
      return activeWorkbenchController.focusField(rawField);
    }
    return openExperiencePresetDialog("natural_upgraded", { field: rawField });
  }

  async function mountWorkbench(host, { presetId = "natural_upgraded", field = "", onApplied = null } = {}) {
    if (!host) return null;
    const preset = EXPERIENCE_PRESETS.find(item => item.id === presetId) || EXPERIENCE_PRESETS[1];
    const live = await readExperienceLiveState();
    const diff = computeExperienceDiff(preset, live);
    const expandedCards = new Set();
    let activeCategory = MENTAL_CATEGORIES[0].id;
    if (field) {
      const cardMeta = CARD_BY_PATH.get(String(field).trim());
      if (cardMeta) {
        activeCategory = cardMeta.categoryId;
        expandedCards.add(cardMeta.cardId);
      }
    }
    host.innerHTML = `<div class="exp-workbench-inline" data-exp-workbench-inline>${experienceDiffDialogMarkup(preset, diff, {
      routes: live.routes, writeLayer: live.writeLayer, expandedCards, activeCategory,
    })}</div>`;
    hydrateDynamicSlots(host);
    return {
      host,
      preset,
      diff,
      focusField: targetField => {
        const meta = CARD_BY_PATH.get(String(targetField || "").trim());
        if (!meta) return false;
        for (const t of host.querySelectorAll?.("[data-exp-cat-tab]") || []) {
          const on = t.dataset.expCatTab === meta.categoryId;
          t.classList?.toggle?.("is-active", on);
          t.setAttribute?.("aria-selected", String(on));
        }
        for (const p of host.querySelectorAll?.("[data-exp-cat-panel]") || []) {
          p.hidden = p.dataset.expCatPanel !== meta.categoryId;
        }
        const cardEl = host.querySelector?.(`[data-exp-card-id="${meta.cardId}"]`);
        if (cardEl) {
          cardEl.hidden = false;
          cardEl.dataset.expanded = "true";
          cardEl.classList?.add?.("is-search-target");
          cardEl.scrollIntoView?.({ block: "center", behavior: prefersReducedMotionNow() ? "instant" : "smooth" });
        }
        return Boolean(cardEl);
      },
      destroy: () => {
        window.CompanionCepSlotRenderer?.unmountSlot?.(host.querySelector?.('[data-cep-contrib-slot="smart_upgrade"]'));
        host.innerHTML = "";
      },
    };
  }
  /* 统一体验模式卡片渲染器：支持 hero（开始使用总览双卡）、compact（外观/决策顶部轻条）、
     strip（表达→文字紧凑单行条）、wizard（极速向导第 3 步）。 */
  function renderCard({ variant = "hero", status = null, undo, busy = false, surface = "" } = {}) {
    const activeStatus = status || getCachedStatus() || { id: "unknown", label: "点选预览纯中文差异" };
    const undoSnap = undo !== undefined ? undo : getLastExperienceUndo();
    const activeId = activeStatus.id || "unknown";
    const statusClass = statusToneClass(activeId);
    const badgeTitle = activeStatus.detail ? ` title="${esc(activeStatus.detail)}"` : "";

    if (variant === "hero") {
      const cards = EXPERIENCE_PRESETS.map(exp => {
        const isCurrent = activeId === exp.id;
        const isFeatured = exp.id === "natural_upgraded";
        const badgeText = isCurrent ? "当前生效" : exp.badge;
        const ctaText = isCurrent ? "已是当前模式 · 查看明细" : (isFeatured ? "预览升级差异 →" : "对比并切回经典 →");
        return `<button type="button" class="exp-hero-card${isFeatured ? " is-featured" : ""}${isCurrent ? " is-active" : ""}" data-experience-preset="${esc(exp.id)}" data-exp-preset-card="${esc(exp.id)}" ${busy ? "disabled" : ""}>
          <div class="exp-hero-card-top">
            <span class="exp-hero-icon" aria-hidden="true">${exp.icon}</span>
            <div class="exp-hero-card-title">
              <strong>${esc(exp.title)}</strong>
              <small>${esc(exp.subtitle)}</small>
            </div>
            <span class="exp-hero-badge${isCurrent ? " is-current" : (isFeatured ? " is-recommended" : "")}">${esc(badgeText)}</span>
          </div>
          <p class="exp-hero-tagline">${esc(exp.tagline)}</p>
          <div class="exp-hero-pills">${exp.highlights.map(h => `<span class="exp-hero-pill">${esc(h)}</span>`).join("")}</div>
          <span class="exp-hero-cta">${esc(ctaText)}</span>
        </button>`;
      }).join("");
      const undoBar = undoSnap
        ? `<div class="exp-undo-bar" role="status" data-exp-undo-bar data-exp-undo-batch="${esc(undoSnap.batchId || "")}">
            <span>已应用「<strong>${esc(undoSnap.presetLabel)}</strong>」中选定的设置。24 小时内可撤销，之后改过的设置会保留。</span>
            <button type="button" class="button small" data-experience-undo ${busy ? "disabled" : ""}>一键撤销还原</button>
          </div>`
        : "";
      return `<section class="exp-hero-panel" id="experiencePresetsHero" data-experience-presets-host="hero" data-exp-surface="${esc(surface)}" aria-label="体验模式一键切换">
        <header class="exp-hero-head">
          <div class="exp-hero-head-copy">
            <span class="exp-hero-kicker">体验模式 · 一键切换</span>
            <h3><span class="exp-nowrap">🌿 经典原味</span> ↔ <span class="exp-nowrap">✨ 灵动升级</span></h3>
            <p>跨群聊情景防抖、自然距离引用、去括号、真睡眠与体感表达的一键体验配方。已达更高档设置自动保留不降级，逐项自选确认后安全落盘，刷新后仍可一键撤销。</p>
          </div>
          <span class="exp-live-badge${statusClass}" data-exp-live-badge${badgeTitle}>${esc(activeStatus.label || "点击预览差异")}</span>
        </header>
        <div class="exp-hero-grid">${cards}</div>
        ${undoBar}
        <div class="cep-contrib-slot-host" data-cep-contrib-slot="smart_upgrade" data-cep-slot-variant="hero" hidden></div>
      </section>`;
    }

    if (variant === "compact") {
      const leadTitle = surface === "decision"
        ? "想要一键开启全套自然活人升级？"
        : "互动体验模式（经典原味 ↔ 灵动升级）";
      const leadNote = surface === "decision"
        ? "逐项勾选同步群聊情景防抖、硬节奏防话痨、自然距离引用、真睡眠与体感短语；更高档设置自动保留，支持撤销上次修改。"
        : "在熟悉的「经典原味」与「灵动升级（自然活人推荐）」之间逐项对比切换，更高档配置自动保留且支持撤销。";
      const badgeHtml = activeId !== "unknown"
        ? `<span class="exp-compact-status${statusClass}" data-exp-live-badge${badgeTitle}>${esc(activeStatus.label)}</span>`
        : "";
      return `<aside class="exp-compact-bar" data-experience-presets-host="compact" data-exp-surface="${esc(surface)}" role="region" aria-label="体验模式快捷切换">
        <div class="exp-compact-copy">
          <div class="exp-compact-title-row">
            <strong>${esc(leadTitle)}</strong>
            ${badgeHtml}
          </div>
          <small>${esc(leadNote)}</small>
        </div>
        <div class="exp-compact-actions">
          <button type="button" class="button small${activeId === "classic_original" ? " is-exp-current" : ""}" data-experience-preset="classic_original" ${busy ? "disabled" : ""}>🌿 经典原味</button>
          <button type="button" class="button small primary${activeId === "natural_upgraded" ? " is-exp-current" : ""}" data-experience-preset="natural_upgraded" ${busy ? "disabled" : ""}>✨ 灵动升级</button>
          <button type="button" class="button small${activeId === "geek_flagship" ? " is-exp-current" : ""}" data-experience-preset="geek_flagship" ${busy ? "disabled" : ""}>⚡ 极客高配</button>
          ${undoSnap ? `<button type="button" class="button small" data-experience-undo ${busy ? "disabled" : ""}>一键撤销</button>` : ""}
        </div>
      </aside>`;
    }

    if (variant === "strip") {
      const badgeHtml = activeId !== "unknown"
        ? `<span class="exp-compact-status${statusClass}" data-exp-live-badge${badgeTitle}>${esc(activeStatus.label)}</span>`
        : "";
      return `<div class="text-exp-strip" data-experience-preset-bar data-experience-presets-host="strip" data-exp-surface="${esc(surface)}" role="region" aria-label="体验模式一键切换">
        <div class="text-exp-copy">
          <div class="exp-compact-title-row">
            <strong>体验模式一键切换</strong>
            ${badgeHtml}
          </div>
          <small>逐项勾选纯中文前后差异再落盘，更高档设置自动保留，可撤销上次修改。</small>
        </div>
        <div class="text-exp-actions">
          <button type="button" class="button small${activeId === "classic_original" ? " is-exp-current" : ""}" data-experience-preset="classic_original" ${busy ? "disabled" : ""}>🌿 经典原味</button>
          <button type="button" class="button small primary${activeId === "natural_upgraded" ? " is-exp-current" : ""}" data-experience-preset="natural_upgraded" ${busy ? "disabled" : ""}>✨ 灵动升级（推荐）</button>
          <button type="button" class="button small${activeId === "geek_flagship" ? " is-exp-current" : ""}" data-experience-preset="geek_flagship" ${busy ? "disabled" : ""}>⚡ 极客高配</button>
          ${undoSnap ? `<button type="button" class="button small" data-experience-undo ${busy ? "disabled" : ""}>撤销「${esc(undoSnap.presetLabel)}」</button>` : ""}
        </div>
      </div>`;
    }

    /* variant === "wizard"（极速开箱向导第 3 步） */
    return `<section class="qs-exp-section" data-qs-experience-presets data-experience-presets-host="wizard" data-exp-surface="${esc(surface)}" aria-label="体验模式一键预设">
      <div class="qs-exp-head">
        <div class="exp-compact-title-row">
          <h4>体验模式 · <span class="exp-nowrap">🌿 经典原味</span> ↔ <span class="exp-nowrap">✨ 灵动升级</span>（可选）</h4>
          ${activeId !== "unknown" ? `<span class="exp-compact-status${statusClass}" data-exp-live-badge${badgeTitle}>${esc(activeStatus.label)}</span>` : ""}
        </div>
        <p>不增加任何复杂总开关：点选后逐项勾选纯中文前后变化，更高档设置自动保留不降级，确认后安全落盘并支持一键撤销。</p>
      </div>
      <div class="qs-exp-grid">${EXPERIENCE_PRESETS.map(exp => {
        const isCurrent = activeId === exp.id;
        const isFeatured = exp.id === "natural_upgraded";
        return `<button type="button" class="qs-exp-card${isFeatured ? " is-featured" : ""}${isCurrent ? " is-active" : ""}" data-qs-exp-preset="${esc(exp.id)}" data-experience-preset="${esc(exp.id)}" ${busy ? "disabled" : ""}>
          <div class="qs-preset-top">
            <span class="qs-preset-icon" aria-hidden="true">${exp.icon}</span>
            <strong>${esc(exp.title)}</strong>
            <span class="qs-preset-badge${isCurrent || isFeatured ? " is-live" : ""}">${esc(isCurrent ? "当前生效" : exp.badge)}</span>
          </div>
          <p class="qs-preset-tagline">${esc(exp.tagline)}</p>
          <ul class="qs-preset-points">${exp.highlights.map(h => `<li>${esc(h)}</li>`).join("")}</ul>
        </button>`;
      }).join("")}</div>
      ${undoSnap ? `<div class="qs-exp-undo" role="status">
        <span>已应用「<strong>${esc(undoSnap.presetLabel)}</strong>」体验预设</span>
        <button type="button" class="button small" data-qs-exp-undo data-experience-undo ${busy ? "disabled" : ""}>一键撤销还原</button>
      </div>` : ""}
    </section>`;
  }

  function hydrateDynamicSlots(container, options = {}) {
    if (!container?.querySelectorAll) return;
    if (typeof window === "undefined" || typeof window.CompanionCepSlotRenderer?.mountSlot !== "function") return;
    const { onHydrated = null, ...slotOptions } = options || {};
    const hosts = container.querySelectorAll('[data-cep-contrib-slot="smart_upgrade"]');
    for (const slotHost of hosts) {
      Promise.resolve(window.CompanionCepSlotRenderer.mountSlot(slotHost, "smart_upgrade", {
        onToast: showGlobalToast,
        ...slotOptions,
      })).then(() => {
        if (typeof onHydrated === "function") onHydrated(slotHost);
      }).catch(() => {});
    }
  }

  // A live status response can arrive between pointerdown and click, or while
  // Space is held. Replacing the button then discards the pending activation.
  const deferredHosts = new WeakSet();
  function refreshHost(host, { hydrate = true } = {}) {
    const variant = host.dataset?.experiencePresetsHost;
    if (!variant || host.isConnected === false || deferredHosts.has(host)) return false;
    const slotRenderer = typeof window !== "undefined" ? window.CompanionCepSlotRenderer : null;
    const slotBusy = Boolean(slotRenderer?.isSlotBusy?.(host));
    const activeControl = host.querySelector?.(
      'button:active, button[data-experience-preset]:focus, [data-cep-contrib-slot="smart_upgrade"] :focus'
    );
    if (slotBusy || activeControl) {
      deferredHosts.add(host);
      const resume = () => {
        deferredHosts.delete(host);
        refreshHost(host, { hydrate });
      };
      if (slotBusy && typeof slotRenderer?.whenSlotIdle === "function") {
        slotRenderer.whenSlotIdle(host, resume);
      } else if (activeControl && activeControl.matches('button[data-experience-preset]:focus, [data-cep-contrib-slot="smart_upgrade"] :focus')) {
        activeControl.addEventListener("blur", () => requestAnimationFrame(resume), {once: true});
      } else {
        requestAnimationFrame(resume);
      }
      return false;
    }
    // Patch hero hosts in-place so the nested [data-cep-contrib-slot="smart_upgrade"]
    // extension card DOM is NEVER unmounted, torn down, or re-animated on status updates.
    if (variant === "hero" && typeof host.querySelector === "function") {
      const badgeEl = host.querySelector("[data-exp-live-badge]");
      const gridEl = host.querySelector(".exp-hero-grid");
      if (badgeEl && gridEl) {
        const activeStatus = getCachedStatus() || { id: "unknown", label: "点选预览纯中文差异" };
        const undoSnap = getLastExperienceUndo();
        const activeId = activeStatus.id || "unknown";
        const nextBadgeClass = `exp-live-badge${statusToneClass(activeId)}`;
        const nextBadgeText = activeStatus.label || "点击预览差异";
        if (badgeEl.className !== nextBadgeClass) badgeEl.className = nextBadgeClass;
        if (badgeEl.textContent !== nextBadgeText) badgeEl.textContent = nextBadgeText;
        if (activeStatus.detail) {
          if (badgeEl.getAttribute?.("title") !== activeStatus.detail) badgeEl.setAttribute?.("title", activeStatus.detail);
        } else {
          badgeEl.removeAttribute?.("title");
        }
        for (const exp of EXPERIENCE_PRESETS) {
          const cardEl = host.querySelector(`[data-exp-preset-card="${exp.id}"]`);
          if (!cardEl) continue;
          const isCurrent = activeId === exp.id;
          const isFeatured = exp.id === "natural_upgraded";
          cardEl.classList?.toggle?.("is-active", isCurrent);
          const cardBadge = cardEl.querySelector?.(".exp-hero-badge");
          if (cardBadge) {
            const nextCardBadgeClass = `exp-hero-badge${isCurrent ? " is-current" : (isFeatured ? " is-recommended" : "")}`;
            const nextCardBadgeText = isCurrent ? "当前生效" : exp.badge;
            if (cardBadge.className !== nextCardBadgeClass) cardBadge.className = nextCardBadgeClass;
            if (cardBadge.textContent !== nextCardBadgeText) cardBadge.textContent = nextCardBadgeText;
          }
          const ctaEl = cardEl.querySelector?.(".exp-hero-cta");
          if (ctaEl) {
            const nextCta = isCurrent ? "已是当前模式 · 查看明细" : (isFeatured ? "预览升级差异 →" : "对比并切回经典 →");
            if (ctaEl.textContent !== nextCta) ctaEl.textContent = nextCta;
          }
        }
        const existingUndo = host.querySelector("[data-exp-undo-bar]");
        if (undoSnap) {
          const undoHtml = `<div class="exp-undo-bar" role="status" data-exp-undo-bar><span>已应用「<strong>${esc(undoSnap.presetLabel)}</strong>」中选定的设置。24 小时内可撤销，之后改过的设置会保留。</span><button type="button" class="button small" data-experience-undo>一键撤销还原</button></div>`;
          if (!existingUndo || existingUndo.dataset?.expUndoBatch !== String(undoSnap.batchId || "")) {
            if (existingUndo) existingUndo.remove?.();
            if (typeof document !== "undefined" && typeof document.createElement === "function") {
              const tpl = document.createElement("template");
              tpl.innerHTML = undoHtml;
              const node = tpl.content?.firstElementChild;
              if (node) {
                node.dataset.expUndoBatch = String(undoSnap.batchId || "");
                const cepSlot = host.querySelector('[data-cep-contrib-slot="smart_upgrade"]');
                if (cepSlot && typeof host.insertBefore === "function") host.insertBefore(node, cepSlot);
                else if (typeof host.appendChild === "function") host.appendChild(node);
              }
            }
          }
        } else if (existingUndo) {
          existingUndo.remove?.();
        }
        if (host.dataset) host.dataset.expSyncSeq = String((Number(host.dataset.expSyncSeq || 0)) + 1);
        return true;
      }
    }
    if (typeof window !== "undefined" && typeof window.CompanionCepSlotRenderer?.unmountSlot === "function") {
      for (const oldSlot of host.querySelectorAll?.('[data-cep-contrib-slot="smart_upgrade"]') || []) {
        window.CompanionCepSlotRenderer.unmountSlot(oldSlot);
      }
    }
    const html = renderCard({variant, surface: host.dataset.expSurface || ""});
    let newHost = null;
    if (typeof document !== "undefined" && typeof document.createElement === "function" && typeof host.replaceWith === "function") {
      const tpl = document.createElement("template");
      tpl.innerHTML = html.trim();
      const candidate = tpl.content?.firstElementChild || null;
      if (candidate) {
        host.replaceWith(candidate);
        newHost = candidate;
      }
    }
    if (!newHost) {
      const prevSibling = host.previousElementSibling;
      const parent = host.parentElement;
      host.outerHTML = html;
      newHost = prevSibling ? prevSibling.nextElementSibling : (parent?.firstElementChild || null);
    }
    if (hydrate && newHost) hydrateDynamicSlots(newHost);
    return true;
  }

  function syncHost(container) {
    if (!container?.querySelectorAll) return false;
    const hosts = Array.from(container.querySelectorAll("[data-experience-presets-host]"));
    if (!hosts.length) return false;
    let updated = false;
    for (const host of hosts) {
      if (refreshHost(host, { hydrate: true })) {
        updated = true;
      }
    }
    return updated;
  }

  function showGlobalToast(message) {
    if (!message || typeof document === "undefined") return;
    const showToast = typeof window !== "undefined" ? (window.CompanionToast || window.toast) : null;
    if (typeof showToast === "function") {
      showToast(message);
      return;
    }
    const toastEl = document.getElementById?.("toast");
    if (toastEl) {
      toastEl.textContent = String(message);
      toastEl.classList?.add?.("show");
    }
  }

  /* 委托点击处理：让开始使用、外观与设置、决策页的体验模式卡片统一具备完整对比切换 + 撤销闭环。 */
  function handleActionClick(event, { onRefresh = null } = {}) {
    const presetBtn = event?.target?.closest?.("[data-experience-preset], [data-qs-exp-preset]");
    if (presetBtn) {
      const presetId = presetBtn.dataset?.experiencePreset || presetBtn.dataset?.qsExpPreset;
      if (!presetId) return false;
      void openExperiencePresetDialog(presetId, {
        onApplied: res => {
          if (res?.message) showGlobalToast(res.message);
          if (typeof onRefresh === "function") onRefresh(res);
        },
      }).then(res => {
        if (!res.ok && !res.cancelled && res.message) showGlobalToast(res.message);
      });
      return true;
    }
    const undoBtn = event?.target?.closest?.("[data-experience-undo], [data-qs-exp-undo]");
    if (undoBtn) {
      void undoLastExperiencePreset().then(res => {
        if (res?.message) showGlobalToast(res.message);
        if (typeof onRefresh === "function") onRefresh(res);
      });
      return true;
    }
    return false;
  }

  /* 统一注册进全站全局搜索（Ctrl+K / 左侧搜索框）：确保搜索「灵动」「灵动升级」「经典原味」「体验模式」「ldsj」「jdyw」秒排首位。 */
  function searchEntries() {
    return [
      {
        group: "experience.presets",
        groupTitle: "体验模式",
        section: "mode",
        sectionTitle: "经典原味 ↔ 灵动升级",
        field: "experience_preset_natural_upgraded",
        label: "灵动升级（✨ 自然活人体验升级 · 推荐）",
        help: "按需勾选同步群聊情景防抖、硬节奏防话痨、自然距离引用、自动清理动作括号、真睡到醒补看、轻微话题联想与体感短语；已达更高档设置自动保留，刷新后仍可一键撤销。",
        aliases: [
          "灵动", "灵动升级", "体验模式", "体验预设", "升级模式", "自然活人", "活人感",
          "活人升级", "自然升级", "对标", "大升级", "一键升级", "互动质感",
          "ldsj", "ld", "tyms", "tyys", "natural_upgraded", "experience_preset",
        ],
        location: {
          next: "manage",
          tab: "setup",
          root: "#setupGuideHost",
          selector: '[data-exp-preset-card="natural_upgraded"], [data-experience-presets-host], #setupGuideHost',
          openExperiencePreset: "natural_upgraded",
        },
      },
      {
        group: "experience.presets",
        groupTitle: "体验模式",
        section: "mode",
        sectionTitle: "经典原味 ↔ 灵动升级",
        field: "experience_preset_classic_original",
        label: "经典原味（🌿 Classic · 传统稳健体验模式）",
        help: "逐项预览纯中文差异并切回熟悉稳健的经典互动节奏与表达方式：标准群聊防抖、温和提示护栏、经典固定引用、保留动作括号、睡眠延后 15 分钟与结构化状态，可撤销上次修改。",
        aliases: [
          "经典", "经典原味", "经典模式", "原味", "稳妥经典", "Classic", "体验模式", "体验预设",
          "传统模式", "恢复经典", "互动质感",
          "jdyw", "jdms", "tyms", "tyys", "classic_original", "experience_preset",
        ],
        location: {
          next: "manage",
          tab: "setup",
          root: "#setupGuideHost",
          selector: '[data-exp-preset-card="classic_original"], [data-experience-presets-host], #setupGuideHost',
          openExperiencePreset: "classic_original",
        },
      },
      {
        group: "experience.presets",
        groupTitle: "体验模式",
        section: "mode",
        sectionTitle: "经典原味 ↔ 灵动升级",
        field: "experience_preset_geek_flagship",
        label: "极客高配体验（⚡ 多模态预看图 · 后台协查 · 全链路加速）",
        help: "在真人灵魂推荐基础上额外启用群聊潜水历史、后台预看图、群聊热缓存压缩与异步后台协查；红档高敏设置仍默认关闭需手动确认。",
        aliases: [
          "极客高配", "极客高配体验", "高配模式", "灵动工作台", "灵动中心",
          "jkgp", "geek_flagship", "experience_preset",
        ],
        location: {
          next: "manage",
          tab: "setup",
          root: "#setupGuideHost",
          selector: '[data-exp-preset-card="geek_flagship"], [data-experience-presets-host], #setupGuideHost',
          openExperiencePreset: "geek_flagship",
        },
      },
    ];
  }

  const api = {
    EXPERIENCE_VERSION,
    EXPERIENCE_FIELDS,
    FIELD_BY_PATH,
    lookupFieldByPath,
    RELATED_SETTINGS,
    BUILTIN_SAFEGUARDS,
    ECOSYSTEM_UPGRADE_LINKS,
    settingAliases,
    EXPERIENCE_PRESETS,
    SCENE_PRESETS,
    MENTAL_CATEGORIES,
    CAPABILITY_CARDS,
    CARD_BY_PATH,
    CARD_BY_ID,
    STATUS_FILTERS,
    MONOTONIC_TIERS,
    GROUP_DEBOUNCE_CONCRETE_KEYS,
    OPTIONAL_ADDONS,
    AUTO_ACTIVE_CAPABILITIES,
    EXPERIENCE_GROUP_LABELS,
    EXPERIENCE_FIELD_LABELS,
    EXPERIENCE_VALUE_LABELS,
    EXPERIENCE_FIELD_TIERS,
    resolveExperienceFieldTier,
    registerExperienceFieldTiers,
    isMonotonicHigher,
    formatExperienceValue,
    readExperienceLiveState,
    detectActiveExperiencePreset,
    refreshLiveStatus,
    getCachedStatus,
    computeExperienceDiff,
    experienceDiffDialogMarkup,
    resetShadowedWindowFields,
    applyExperiencePreset,
    copyExperiencePath,
    openExperiencePresetDialog,
    mountWorkbench,
    focusExperienceField,
    undoLastExperiencePreset,
    getLastExperienceUndo,
    renderCard,
    syncHost,
    hydrateDynamicSlots,
    handleActionClick,
    subscribe,
    searchEntries,
  };

  if (typeof window !== "undefined") {
    window.CompanionSearchRegistry?.register?.("module.experiencePresets", searchEntries);
    registerExperienceFieldTiers(window.CompanionConfigTiers);
    if (typeof window.addEventListener === "function") {
      window.addEventListener("storage", event => {
        if (event.key?.startsWith(UNDO_STORAGE_PREFIX)) {
          undoByScope.delete(event.key.slice(UNDO_STORAGE_PREFIX.length));
          notifyListeners();
        }
      });
      window.addEventListener("companion:scope-changed", () => {
        const same = observedScope === activeScope();
        const needsRehydrate = !cachedLive.status || cachedLive.status.uncertain || cachedLive.status.id === "unknown";
        if (same && !(needsRehydrate && roleRoutesForExperience().concreteWindow)) return;
        if (!same) currentScope();
        cachedLive.updatedAt = 0;
        if (listeners.size && typeof document !== "undefined" && document.querySelector?.("[data-experience-presets-host]")) {
          void refreshLiveStatus({ force: true });
        }
      });
    }
    if (typeof document !== "undefined") {
      if (document.readyState === "loading" && typeof document.addEventListener === "function") {
        document.addEventListener("DOMContentLoaded", () => {
          registerExperienceFieldTiers(window.CompanionConfigTiers);
        }, { once: true });
      } else {
        registerExperienceFieldTiers(window.CompanionConfigTiers);
      }
    }
  }

  return api;
})();
