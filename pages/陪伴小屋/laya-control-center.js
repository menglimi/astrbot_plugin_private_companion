"use strict";
/* Laya 决策控制中心：将分散在各功能页的 Laya / JEV 决策开关统一到一屏管理。
 *
 * 三层结构：
 *   1. 全局状态、近 24h 健康脉搏、作用域指示、试测沙盒与一键预设（含分层变更确认）；
 *   2. 全部模块决策矩阵（4 组 11 项可调开关 + 6 项随 Laya 自动启用的内置门控）；
 *   3. 向后兼容全部已有配置键，按实时接口响应动态探测字段与后端就绪度，杜绝跨作用域无效写入。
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

  const PICKER_OPTIONS = Object.freeze([
    { value: "auto_jev", label: "优先 Laya 选", title: "Laya 启用时按消息语气动态挑选表情或跳过，不可用时回落固定表情" },
    { value: "static", label: "固定表情", title: "始终使用固定配置的 QQ 表情编号" },
  ]);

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
    dry_run_group_repeat: "试测沙盒（群复读跟风）",
    dry_run_compare_bundled: "试测沙盒（合并对比）",
    role_intervention: "角色维护路由",
    private_debounce: "私聊补话判断",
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
    state_background_gate: "后台状态与日记预筛",
    qzone_gate: "QQ 空间动态分流",
    poke: "戳一戳智能决策",
    poke_decision: "戳一戳智能决策",
    poke_action: "戳一戳动作选择",
    poke_context_gate: "戳一戳语境门控",
    turn_intent_bundle: "单次意图汇总加速",
    recall_gate: "记忆召回门控",
    "memory_companion.recall_gate": "记忆召回门控（外部记忆插件）",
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

  const PRESETS = Object.freeze([
    {
      id: "auto_laya",
      label: "全链路自动优先 Laya（推荐）",
      shortLabel: "自动优先 Laya",
      badge: "推荐",
      description: "所有支持模块优先走 Laya / JEV 毫秒判断，并开启单次意图汇总加速；离线时静默回退本地规则。",
      targets: Object.freeze({
        turn_intent_bundle_enabled: true,
        private_debounce_semantic_mode: "laya",
        group_wakeup_semantic_review_enabled: true,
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
        turn_intent_bundle_enabled: false,
        private_debounce_semantic_mode: "off",
        group_wakeup_semantic_review_enabled: false,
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
      description: "全部切为本地规则或固定行为，不发起任何 Laya / 轻量 LLM 辅助决策调用。",
      targets: Object.freeze({
        turn_intent_bundle_enabled: false,
        private_debounce_semantic_mode: "off",
        group_wakeup_semantic_review_enabled: false,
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
      subtitle: "控制单次意图汇总加速、私聊连续输入合并、群聊候选复核与防骚扰边界分诊",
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
          tooltip: "开启后，在回复准备阶段把同批次的语气、姿态、记忆召回、收尾等 4–8 项小判断打包成 1 次 Laya 推理返回，大幅减少往返延迟与请求次数；防抖、图审等不同阶段门控仍按各自时机独立执行。",
          description: "同阶段多头合并单次推理，并行输出语气、姿态、记忆与收尾意图，显著降低多次往返延迟。",
          jump: { next: "manage", tab: "models", subtab: "laya", label: "连接与调优" },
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
          title: "后台状态与日记预筛",
          description: "过滤寒暄与低价值对话，决定是否值得触发后台状态刷新或日记选材。",
          jump: { next: "life", tab: "state", subtab: "patrol", label: "状态与日程" },
        },
      ]),
    },
    {
      id: "interaction",
      icon: "zap",
      title: "互动与自动联动",
      subtitle: "收到戳一戳的智能决策，以及随全局 Laya 自动联动的 6 项内置门控",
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
      ]),
    },
  ]);

  const ALL_SWITCHES = Object.freeze(SWITCH_GROUPS.flatMap(group => group.switches));
  const SWITCH_BY_ID = Object.freeze(Object.fromEntries(ALL_SWITCHES.map(item => [item.id, item])));

  const AUTO_PIGGYBACK_GATES = Object.freeze([
    {
      id: "private_closing",
      label: "私聊收尾守卫",
      requirement: "Laya + 私聊收尾沉默",
      detail: "识别口语化道别与自然收尾，避免无休止来回道别。",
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
    },
    {
      id: "image_review_gate",
      label: "成图内容审核",
      requirement: "多模态 Laya + 群聊成图审核",
      detail: "配置 Gemini Decision 等多模态后端时先走毫秒零输出预审。",
    },
    {
      id: "proactive_judge_prescreen",
      label: "主动开场预筛",
      requirement: "Laya + 主动联系与自评",
      detail: "主动草稿进入完整自评 LLM 前先做快速放行或拦截预筛。",
    },
    {
      id: "role_intervention",
      label: "角色维护路由",
      requirement: "随 Laya 自动启用",
      detail: "在后台维护路由与对话判断链路间复用全局 Laya 能力。",
    },
  ]);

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
    return LAYA_SOURCE_LABELS[clean] || clean;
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

  function normalizeSwitchValue(spec, raw) {
    if (!spec) return raw;
    if (spec.kind === "bool") return raw === true;
    const text = String(raw ?? "").trim().toLowerCase();
    if (spec.id === "qq_pre_reply_reaction.picker_mode") {
      return text === "static" || text === "fixed" ? "static" : "auto_jev";
    }
    if (spec.kind === "three_mode") {
      return ["auto_jev", "llm", "rules_only"].includes(text) ? text : "auto_jev";
    }
    if (spec.id === "private_debounce_semantic_mode") {
      return ["off", "laya", "onnx"].includes(text) ? text : "off";
    }
    return text;
  }

  function formatSwitchValue(spec, value) {
    if (!spec) return String(value ?? "—");
    const opt = spec.options?.find(item => item.value === value);
    return opt ? opt.label : String(value ?? "—");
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
      return null;
    }
    if (spec.id === "group_wakeup_semantic_review_enabled") {
      if (replySnap?.settings?.group_wakeup_enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "群聊回应总闸未开启，语义复核当前不会触发", jump: spec.jump };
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
    if (spec.id === "proactive_cadence_engine") {
      if (snapshots.proactive?.settings?.enabled === false) {
        return { label: "父功能未开启 · 去开启", detail: "主动联系总开关未开启", jump: spec.jump };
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
        return { label: "父功能未开启 · 去开启", detail: "后台状态维护总开关未开启", jump: spec.jump };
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
      const savedValue = normalizeSwitchValue(spec, baseSettings[spec.field]);
      const hasDraft = Object.hasOwn(draft, spec.id);
      const value = hasDraft ? normalizeSwitchValue(spec, draft[spec.id]) : savedValue;
      const onnxUnavailable = spec.id === "private_debounce_semantic_mode"
        ? isOnnxExplicitlyUnavailable(snapshots, activeReplySnap)
        : false;
      const parentWarning = resolveParentWarning(spec, snapshots, activeReplySnap);
      result[spec.id] = {
        spec,
        layerInfo,
        parentWarning,
        onnxUnavailable,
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

    const matchesPreset = preset => available.every(entry => entry.value === preset.targets[entry.spec.id]);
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
      const target = preset.targets[spec.id];
      if (target === undefined) continue;
      if (entry.savedValue !== target) {
        changes.push({
          id: spec.id,
          spec,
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
        stateLabel: "正在读取连接状态…", modeLabel: "—", modelLabel: "—", tone: "neutral",
        warnBanner: "", supportsMultimodal: false, endpointConfigured: false,
        onnxAvailable: null, breaker: null, health24h: null,
      };
    }
    if (layaSnap.phase !== "ready" || !layaSnap.data) {
      return {
        loaded: false, enabled: false, ready: false, readinessKind: "error",
        stateLabel: "连接配置暂不可读", modeLabel: "—", modelLabel: "—", tone: "warn",
        warnBanner: "", supportsMultimodal: false, endpointConfigured: false,
        onnxAvailable: null, breaker: null, health24h: null,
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
    const enabled = d.enabled === true;
    const supportsMultimodal = typeof d.supports_multimodal === "boolean"
      ? d.supports_multimodal
      : mode === "gemini_decision";
    const onnxAvailable = typeof d.onnx_available === "boolean" ? d.onnx_available : null;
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
        loaded: true, enabled: false, ready: false, readinessKind: "disabled",
        stateLabel: "Laya 未启用", modeLabel, modelLabel: modelLabel || "默认模型", tone: "warn",
        warnBanner: "全局 Laya 尚未开启：此时所有设为「优先 Laya」的模块都会自动静默回退到本地 0ms 规则，不会影响正常对话。",
        supportsMultimodal, endpointConfigured, onnxAvailable, breaker, health24h,
      };
    }
    if (breakerState === "open") {
      const errDetail = breaker?.last_error_code ? `（最近错误：${translateReason(breaker.last_error_code)}）` : "";
      return {
        loaded: true, enabled: true, ready: false, readinessKind: "breaker_open",
        stateLabel: cooldownSec > 0 ? `熔断冷却中 · ${cooldownSec}s` : "熔断冷却中",
        modeLabel, modelLabel: modelLabel || "默认模型", tone: "warn",
        warnBanner: `Laya 连续异常已触发断路保护${errDetail}，冷却期间自动以 <1ms 快速回退本地规则，绝不阻塞对话。`,
        supportsMultimodal, endpointConfigured, onnxAvailable, breaker, health24h,
      };
    }
    if (gpuUnavailable) {
      return {
        loaded: true, enabled: true, ready: false, readinessKind: "not_ready",
        stateLabel: "本地 CUDA 不可用", modeLabel, modelLabel: modelLabel || "默认模型", tone: "warn",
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
        loaded: true, enabled: true, ready: false, readinessKind: "not_ready",
        stateLabel: "Laya 未就绪 · 待配置", modeLabel, modelLabel: modelLabel || "默认模型", tone: "warn",
        warnBanner: `${missingHint}：虽然总开关已打开，但调用会直接回退本地规则；请前往「模型与连接 → Laya」补齐配置并测试连接。`,
        supportsMultimodal, endpointConfigured: false, onnxAvailable, breaker, health24h,
      };
    }
    if (breakerState === "half_open") {
      return {
        loaded: true, enabled: true, ready: true, readinessKind: "breaker_half_open",
        stateLabel: "熔断恢复探测中", modeLabel, modelLabel: modelLabel || "默认模型", tone: "warn",
        warnBanner: "Laya 正在执行半开探测以验证服务恢复；探测成功将自动切回正常状态。",
        supportsMultimodal, endpointConfigured: true, onnxAvailable, breaker, health24h,
      };
    }
    return {
      loaded: true, enabled: true, ready: true, readinessKind: "ready",
      stateLabel: "Laya 已就绪", modeLabel, modelLabel: modelLabel || "默认模型", tone: "ok",
      warnBanner: "",
      supportsMultimodal, endpointConfigured: true, onnxAvailable, breaker, health24h,
    };
  }

  function buildAutoGatesState(snapshots) {
    const meta = layaSummaryMeta(snapshots.laya);
    const replySettings = (snapshots.replyRole?.phase === "ready" ? snapshots.replyRole.settings : null)
      || (snapshots.reply?.phase === "ready" ? snapshots.reply.settings : null);
    const groupSettings = snapshots.groupParticipation?.phase === "ready" ? snapshots.groupParticipation.settings : null;
    const imageReviewSettings = snapshots.imageReview?.phase === "ready" ? snapshots.imageReview.settings : null;
    const proactiveSettings = snapshots.proactive?.phase === "ready" ? snapshots.proactive.settings : null;

    return AUTO_PIGGYBACK_GATES.map(gate => {
      if (!meta.loaded) {
        return { ...gate, state: "unknown", pill: snapshots.laya?.phase === "loading" ? "读取中" : "待连接" };
      }
      if (!meta.enabled) {
        return { ...gate, state: "off", pill: "未启用 Laya" };
      }
      if (meta.readinessKind === "breaker_open") {
        return { ...gate, state: "parent_off", pill: "熔断冷却中" };
      }
      if (meta.readinessKind === "not_ready") {
        return { ...gate, state: "parent_off", pill: "连接未就绪" };
      }
      if (gate.id === "followup_guard" || gate.id === "role_intervention") {
        return { ...gate, state: "active", pill: "自动生效中" };
      }
      if (gate.id === "private_closing") {
        if (!replySettings) return { ...gate, state: "unknown", pill: "随主开关联动" };
        return replySettings.private_closing_guard_enabled === true
          ? { ...gate, state: "active", pill: "自动生效中" }
          : { ...gate, state: "parent_off", pill: "收尾沉默未开" };
      }
      if (gate.id === "group_repeat") {
        if (!groupSettings) return { ...gate, state: "unknown", pill: "随主开关联动" };
        return groupSettings.enable_group_repeat_follow === true
          ? { ...gate, state: "active", pill: "自动生效中" }
          : { ...gate, state: "parent_off", pill: "复读跟读未开" };
      }
      if (gate.id === "image_review_gate") {
        if (!meta.supportsMultimodal) {
          return { ...gate, state: "parent_off", pill: "需多模态后端" };
        }
        if (!imageReviewSettings) {
          return { ...gate, state: "unknown", pill: "随成图审核联动" };
        }
        if (imageReviewSettings.enable_group_nsfw_private_fallback !== true) {
          return { ...gate, state: "parent_off", pill: "成图审核未开" };
        }
        return { ...gate, state: "active", pill: "多模态预审生效" };
      }
      if (gate.id === "proactive_judge_prescreen") {
        if (!proactiveSettings) return { ...gate, state: "unknown", pill: "随主动自评联动" };
        if (proactiveSettings.enabled !== true) {
          return { ...gate, state: "parent_off", pill: "主动联系未开" };
        }
        return proactiveSettings.enable_llm_proactive_persona_judge === true
          ? { ...gate, state: "active", pill: "自动生效中" }
          : { ...gate, state: "parent_off", pill: "开口自评未开" };
      }
      return { ...gate, state: "unknown", pill: "自动联动" };
    });
  }

  function unwrapResponse(response) {
    const wrapped = response?.status === "error" ? response
      : ["ok", "error"].includes(response?.status) && response?.data !== undefined ? response
        : ["ok", "error"].includes(response?.data?.status) && response?.data?.data !== undefined ? response.data : null;
    if (wrapped?.status === "error") {
      const code = wrapped.data?.code || wrapped.message || "request_failed";
      throw Object.assign(new Error(wrapped.message || code), { code });
    }
    if (wrapped?.data?.status === "error") {
      const code = wrapped.data.data?.code || wrapped.data.message || "request_failed";
      throw Object.assign(new Error(wrapped.data.message || code), { code });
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

  function jumpBannerMarkup(options = {}) {
    const contextText = typeof options.text === "string" && options.text.trim()
      ? options.text.trim()
      : "所有 Laya / JEV 开关现已汇总至「决策 → Laya 控制中心」，可一键统调";
    const buttonText = typeof options.cta === "string" && options.cta.trim()
      ? options.cta.trim()
      : "前往控制中心 ›";
    const extraClass = options.compact ? " is-compact" : "";
    return `<aside class="laya-hub-jump-banner${extraClass}" role="note" aria-label="Laya 决策控制中心入口">
      <span class="laya-hub-jump-copy">${icon("cpu")}<span>${esc(contextText)}</span></span>
      <button type="button" class="laya-hub-jump-btn" data-laya-hub-jump data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">${esc(buttonText)}</button>
    </aside>`;
  }

  let root = null;
  let mountGeneration = 0;
  let loadTicket = 0;
  let guardUnregister = null;
  let modalReturnSelector = "";
  let sandboxReturnSelector = "";
  let state = createInitialState();

  function createInitialState(options = {}) {
    return {
      scopeKind: typeof options.scopeKind === "string" ? options.scopeKind : "",
      harassmentApi: typeof options.harassmentApi === "string" ? options.harassmentApi : "",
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
      pendingPreset: null,
      failedChanges: null,
      failedSummary: "",
      sandbox: {
        open: false,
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
        harassment: { phase: "loading", settings: null, route: "" },
        hostOptions: { phase: "loading", poke: null, qq_pre_reply_reaction: null, editTokens: {} },
        proactive: { phase: "loading", settings: null, editToken: "", route: "config" },
        qzone: { phase: "loading", settings: null, editToken: "", route: "" },
        groupParticipation: { phase: "loading", settings: null },
        imageReview: { phase: "loading", settings: null },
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
        }),
      ]);
      return unwrapResponse(raw);
    } finally {
      clearTimeout(timer);
    }
  }

  function dirtyIds() {
    const resolved = resolveSwitchStates(state.snapshots, state.draft, currentContext());
    return ALL_SWITCHES.filter(spec => resolved[spec.id]?.dirty).map(spec => spec.id);
  }

  function isDirty() {
    return Boolean(root) && dirtyIds().length > 0;
  }

  function discardDraft() {
    state.draft = {};
    state.failedChanges = null;
    state.failedSummary = "";
    state.pendingPreset = null;
    state.notice = "";
    state.bad = false;
    paint();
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

    const needWindowReply = Boolean(
      state.concreteWindowSelected && state.scopeWriteMode === "window" && endpoints.replyWindowRoute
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
            data => ({ phase: "ready", settings: data.settings || {}, route: endpoints.harassmentRoute }),
            error => ({
              phase: routeMissing(error) ? "scope_private_only" : "error",
              settings: null,
              route: endpoints.harassmentRoute,
              reason: routeMissing(error) ? "仅私聊窗口生效" : (error.message || "防骚扰设置暂不可读"),
            })
          )
        : Promise.resolve({
            phase: endpoints.scopeKind === "group" ? "scope_private_only" : "unavailable",
            settings: null,
            route: endpoints.harassmentRoute,
            reason: endpoints.scopeKind === "group" ? "仅私聊窗口生效" : "请切换到私聊窗口调整",
          }),

      hostOptions: apiRequest("GET", endpoints.hostOptionsRoute).then(
        data => ({
          phase: "ready",
          poke: data.poke || null,
          qq_pre_reply_reaction: data.qq_pre_reply_reaction || null,
          editTokens: data.edit_tokens || {},
        }),
        error => ({ phase: "error", poke: null, qq_pre_reply_reaction: null, editTokens: {}, reason: error.message || "宿主选项暂不可读" })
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

    const [laya, replyRole, replyWindow, harassment, hostOptions, proactive, roleConfigs, stateSnap] = await Promise.all([
      tasks.laya,
      tasks.replyRole,
      tasks.replyWindow,
      tasks.harassment,
      tasks.hostOptions,
      tasks.proactive,
      tasks.roleConfigs,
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

    state.snapshots = {
      laya,
      reply: replyRole,
      replyRole,
      replyWindow,
      harassment,
      hostOptions,
      proactive,
      qzone: qzoneSnapshot,
      groupParticipation: gpReady
        ? { phase: "ready", settings: gpSec.settings }
        : { phase: roleConfigs.phase === "ready" ? "unavailable" : roleConfigs.phase, settings: null },
      imageReview: imgReady
        ? { phase: "ready", settings: imgReviewSec.settings }
        : { phase: roleConfigs.phase === "ready" ? "unavailable" : roleConfigs.phase, settings: null },
      state: stateSnap,
    };
    state.loading = false;
    paint();
  }

  async function saveChangesMap(changeMap, summaryLabel) {
    const entries = Object.entries(changeMap || {});
    if (!entries.length || state.busy) return true;
    const currentGeneration = mountGeneration;
    const ctx = currentContext();
    state.busy = true;
    state.busyLabel = summaryLabel || "正在同步配置…";
    state.notice = "";
    state.bad = false;
    state.pendingPreset = null;
    paint();

    const grouped = new Map();
    const bucketItems = new Map();
    for (const [switchId, nextVal] of entries) {
      const spec = SWITCH_BY_ID[switchId];
      if (!spec) continue;
      let bucketKey = spec.source;
      if (spec.source === "reply") {
        const layerInfo = resolveSwitchLayer(spec, ctx);
        bucketKey = layerInfo.id === "window" ? "reply_window" : "reply_role";
      }
      const bucket = grouped.get(bucketKey) || {};
      bucket[spec.field] = nextVal;
      grouped.set(bucketKey, bucket);
      const list = bucketItems.get(bucketKey) || [];
      list.push([switchId, nextVal]);
      bucketItems.set(bucketKey, list);
    }

    const failures = [];
    const failedChanges = {};
    const succeededIds = [];
    let updatedCount = 0;

    const runBucket = async (bucketKey, fields) => {
      const count = Object.keys(fields).length;
      const items = bucketItems.get(bucketKey) || [];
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
          const snap = state.snapshots.replyWindow;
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
          await apiRequest("POST", snap.route + "/settings", {
            changes: { ...snap.settings, ...fields },
          });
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

    const hostKeys = ["qq_reaction", "poke"].filter(key => grouped.has(key));
    const replyKeys = ["reply_role", "reply_window"].filter(key => grouped.has(key));
    const parallelKeys = [...grouped.keys()].filter(key => !hostKeys.includes(key) && !replyKeys.includes(key));

    await Promise.all([
      ...parallelKeys.map(key => runBucket(key, grouped.get(key))),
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
        for (const key of hostKeys) {
          await runBucket(key, grouped.get(key));
          if (hostKeys.length > 1 && key === hostKeys[0]) {
            try {
              const refreshed = await apiRequest("GET", "host-options");
              if (currentGeneration === mountGeneration && root) {
                state.snapshots.hostOptions = {
                  phase: "ready",
                  poke: refreshed.poke || null,
                  qq_pre_reply_reaction: refreshed.qq_pre_reply_reaction || null,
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
      for (const opt of spec.options || []) {
        choices[String(opt.value)] = opt.label;
      }
      specs[spec.id] = { label: spec.title, choices };
    }
    return specs;
  }

  function resolveBucketKeyForSwitch(switchId, ctx) {
    const spec = SWITCH_BY_ID[switchId];
    if (!spec) return "";
    if (spec.source === "reply") {
      const layerInfo = resolveSwitchLayer(spec, ctx);
      return layerInfo.id === "window" ? "reply_window" : "reply_role";
    }
    return spec.source;
  }

  function captureBucketLockTokens() {
    const snaps = state.snapshots || {};
    return {
      laya: snaps.laya?.data?.revision ?? "",
      reply_role: (snaps.replyRole || snaps.reply)?.editToken || "",
      reply_window: snaps.replyWindow?.editToken || "",
      qq_reaction: snaps.hostOptions?.editTokens?.qq_pre_reply_reaction || "",
      poke: snaps.hostOptions?.editTokens?.poke || "",
      proactive: snaps.proactive?.editToken || "",
      qzone: snaps.qzone?.editToken || "",
      state: snaps.state?.roleEditToken || "",
    };
  }

  function requestPresetApply(presetId) {
    if (state.busy || state.loading) return;
    const preset = PRESETS.find(item => item.id === presetId);
    if (!preset) return;
    const resolved = resolveSwitchStates(state.snapshots, {}, currentContext());
    const availableCount = Object.values(resolved).filter(item => item.status === "available").length;
    if (!availableCount) {
      state.bad = true;
      state.notice = "当前会话暂无可写入的模块配置，请先确认已选择角色或刷新状态。";
      paint();
      return;
    }
    const diff = computePresetDiff(presetId, resolved);
    if (!diff.length) {
      state.draft = {};
      state.pendingPreset = null;
      state.bad = false;
      state.notice = `全部可用模块已处于「${preset.label}」状态。`;
      notifyToast(state.notice);
      paint();
      return;
    }
    modalReturnSelector = `[data-laya-hub-preset="${preset.id}"]`;
    state.pendingPreset = {
      preset,
      diff,
      summary: summarizeLayerChanges(diff),
    };
    state.notice = "";
    state.bad = false;
    paint();
    const primary = root?.querySelector?.("[data-laya-hub-preset-confirm]")
      || root?.querySelector?.("[data-laya-hub-preset-cancel]");
    primary?.focus?.({ preventScroll: true });
  }

  function closePresetModal({ restoreFocus = true } = {}) {
    if (!state.pendingPreset) return;
    const selector = modalReturnSelector;
    modalReturnSelector = "";
    state.pendingPreset = null;
    paint();
    if (restoreFocus && selector) {
      root?.querySelector?.(selector)?.focus?.({ preventScroll: true });
    }
  }

  async function confirmPendingPreset() {
    if (!state.pendingPreset || state.busy) return;
    const { preset, diff } = state.pendingPreset;
    const changeMap = Object.fromEntries(diff.map(item => [item.id, item.to]));
    modalReturnSelector = "";
    state.pendingPreset = null;
    const presetApi = window.CompanionPresetDiffUndo;
    if (presetApi?.applyPresetWithDiff) {
      const currentValues = Object.fromEntries(diff.map(item => [item.id, item.from]));
      const applyGeneration = mountGeneration;
      const applyCtx = currentContext();
      let postApplyLocks = null;
      await presetApi.applyPresetWithDiff({
        scope: "laya",
        presetId: preset.id,
        presetLabel: preset.label,
        presetDesc: preset.description,
        currentValues,
        targetValues: changeMap,
        fieldSpecs: layaFieldSpecs(),
        skipConfirm: true,
        notify: msg => {
          state.notice = msg;
          notifyToast(msg);
          paint();
        },
        onApply: async patch => {
          const ok = await saveChangesMap(patch, `已应用「${preset.label}」`);
          if (ok && applyGeneration === mountGeneration && root) {
            postApplyLocks = captureBucketLockTokens();
          }
          return ok;
        },
        onRestore: async restorePatch => {
          if (applyGeneration !== mountGeneration || !root || state.busy || state.loading) {
            return false;
          }
          const currentLocks = captureBucketLockTokens();
          const safePatch = {};
          const skippedBuckets = new Set();
          for (const [switchId, val] of Object.entries(restorePatch || {})) {
            if (Object.prototype.hasOwnProperty.call(state.draft || {}, switchId)) {
              skippedBuckets.add(resolveBucketKeyForSwitch(switchId, applyCtx) || switchId);
              continue;
            }
            const bucketKey = resolveBucketKeyForSwitch(switchId, applyCtx);
            if (postApplyLocks && bucketKey && Object.prototype.hasOwnProperty.call(postApplyLocks, bucketKey)) {
              const expected = postApplyLocks[bucketKey];
              const actual = currentLocks[bucketKey];
              if (expected && actual !== expected) {
                skippedBuckets.add(bucketKey);
                continue;
              }
            }
            safePatch[switchId] = val;
          }
          if (!Object.keys(safePatch).length) {
            state.bad = true;
            state.notice = "相关配置组在应用预设后已被单独修改（版本令牌已变化），为防止跨层覆盖已跳过自动撤销。";
            notifyToast(state.notice);
            paint();
            return false;
          }
          const label = skippedBuckets.size
            ? `已按组撤销「${preset.label}」预设（已跳过 ${skippedBuckets.size} 个后续修改过的配置组）`
            : `已撤销「${preset.label}」预设`;
          return saveChangesMap(safePatch, label);
        },
      });
      return;
    }
    await saveChangesMap(changeMap, `已应用「${preset.label}」`);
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

  async function saveDirtyDraft() {
    const resolved = resolveSwitchStates(state.snapshots, state.draft, currentContext());
    const changeMap = {};
    for (const spec of ALL_SWITCHES) {
      const entry = resolved[spec.id];
      if (entry && entry.status === "available" && entry.dirty) {
        changeMap[spec.id] = entry.value;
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
    if (!state.sandbox.scopeKind) {
      state.sandbox.scopeKind = state.scopeKind === "group" ? "group" : "private";
    }
    paint();
    const input = root?.querySelector?.("[data-laya-sandbox-input]");
    input?.focus?.({ preventScroll: true });
  }

  function closeSandbox({ restoreFocus = true } = {}) {
    if (!state.sandbox.open) return;
    const selector = sandboxReturnSelector || "[data-laya-hub-sandbox-open]";
    sandboxReturnSelector = "";
    state.sandbox.open = false;
    paint();
    if (restoreFocus && selector) {
      root?.querySelector?.(selector)?.focus?.({ preventScroll: true });
    }
  }

  async function runSandboxDryRun() {
    const text = String(state.sandbox.text || "").trim();
    if (!text || state.sandbox.running) return;
    const modelRoute = state.snapshots.laya?.route || resolveEndpoints().modelRoute;
    if (!modelRoute) {
      state.sandbox.error = "当前会话尚未绑定模型配置接口，无法发起试测。";
      state.sandbox.result = null;
      paint();
      return;
    }
    const currentGeneration = mountGeneration;
    state.sandbox.running = true;
    state.sandbox.error = "";
    state.sandbox.unsupported = false;
    paint();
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
        paint();
      }
    }
  }

  function renderJumpButton(jump, overrideLabel = "", extraClass = "") {
    if (!jump) return "";
    const attrs = [
      `data-go="${esc(jump.next)}"`,
      jump.next === "life" ? `data-life-target="${esc(jump.tab)}"` : `data-manage="${esc(jump.tab)}"`,
      jump.subtab ? `data-manage-subtab="${esc(jump.subtab)}"` : "",
      jump.contactView ? `data-contact-view="${esc(jump.contactView)}"` : "",
      jump.pageAnchor ? `data-page-anchor="${esc(jump.pageAnchor)}"` : "",
      jump.fallbackAnchor ? `data-page-anchor-fallback="${esc(jump.fallbackAnchor)}"` : "",
    ].filter(Boolean).join(" ");
    const label = overrideLabel || jump.label;
    return `<button type="button" class="${esc(extraClass || "laya-hub-origin-link")}" ${attrs} title="打开「${esc(jump.label)}」细调参数">${esc(label)} ${icon("arrow-up-right")}</button>`;
  }

  function renderSwitchControl(entry) {
    const { spec, status, value, reason, onnxUnavailable } = entry;
    if (status === "loading") {
      return '<span class="laya-hub-pill is-neutral" aria-busy="true">读取中…</span>';
    }
    if (status !== "available") {
      const tone = status === "scope_private_only" ? "is-muted" : "is-neutral";
      return `<span class="laya-hub-pill ${tone}" title="${esc(reason)}">${esc(reason)}</span>`;
    }
    const disabled = state.busy ? "disabled" : "";
    return `<div class="laya-hub-seg" role="radiogroup" aria-label="${esc(spec.title)}">${spec.options.map(opt => {
      const active = value === opt.value;
      const serialized = typeof opt.value === "boolean" ? String(opt.value) : opt.value;
      const optionUnready = spec.id === "private_debounce_semantic_mode" && opt.value === "onnx" && onnxUnavailable;
      const optTitle = optionUnready
        ? "本地 ONNX 模型未安装或未配置目录，当前不可用（点击查看原因）"
        : opt.title;
      return `<button type="button" role="radio" class="laya-hub-seg-btn${active ? " is-active" : ""}${optionUnready ? " is-unready" : ""}"
        aria-checked="${active}" data-laya-hub-switch="${esc(spec.id)}" data-laya-hub-value="${esc(serialized)}"
        ${optionUnready ? 'data-laya-hub-unready="onnx"' : ""}
        title="${esc(optTitle)}" ${disabled}>${esc(opt.label)}${optionUnready ? ' <em class="laya-hub-unready-mark">未就绪</em>' : ""}</button>`;
    }).join("")}</div>`;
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

    const totalCalls = Number.isFinite(Number(health?.total_calls)) ? Number(health.total_calls) : 0;
    if (!health || totalCalls <= 0) {
      return `<div class="laya-hub-pulse is-empty" data-laya-hub-pulse aria-label="近 24h 健康脉搏">
        <div class="laya-hub-pulse-head">
          <span class="laya-hub-pulse-title">${icon("heart-pulse")}<strong>近 24h 健康脉搏</strong></span>
          <span class="laya-hub-pulse-breaker ${breakerTone}"><i></i>${esc(breakerText)}</span>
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
        <span class="laya-hub-pulse-breaker ${breakerTone}"><i></i>熔断：${esc(breakerText)}</span>
      </div>
      ${barMarkup}
    </div>`;
  }

  function renderScopeBar() {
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

    return `<div class="laya-hub-scope-bar" data-laya-hub-scope-bar data-scope-write-mode="${isWindowMode ? "window" : "role"}">
      <div class="laya-hub-scope-copy">
        <span class="laya-hub-scope-label">${icon("layers")}<strong>写入范围</strong>${state.scopeTargetLabel ? `<em>${esc(state.scopeTargetLabel)}</em>` : ""}</span>
        <small>${esc(scopeHint)}</small>
      </div>
      ${toggleMarkup}
    </div>`;
  }

  function renderPresetModal() {
    if (!state.pendingPreset) return "";
    const { preset, diff, summary } = state.pendingPreset;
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
        <ul class="laya-hub-modal-diff">
          ${diff.map(item => `<li>
            <span class="laya-hub-modal-diff-name">
              <strong>${esc(item.spec.title)}</strong>
              <span class="laya-hub-layer-badge is-${esc(item.layerInfo.tone)}">${esc(item.layerInfo.label)}</span>
            </span>
            <span class="laya-hub-modal-diff-val"><s>${esc(formatSwitchValue(item.spec, item.from))}</s> → <b>${esc(formatSwitchValue(item.spec, item.to))}</b></span>
          </li>`).join("")}
        </ul>
        <footer class="laya-hub-modal-actions">
          <button type="button" class="button small" data-laya-hub-preset-cancel ${state.busy ? "disabled" : ""}>取消</button>
          <button type="button" class="button small primary" data-laya-hub-preset-confirm ${state.busy ? "disabled" : ""}>确认应用（${diff.length} 项）</button>
        </footer>
      </div>
    </div>`;
  }

  function renderSandboxDrawer() {
    if (!state.sandbox.open) return "";
    const sb = state.sandbox;
    const result = sb.result;
    const canRun = Boolean(String(sb.text || "").trim()) && !sb.running;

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

    return `<div class="laya-hub-drawer-backdrop" data-laya-sandbox-backdrop>
      <aside class="laya-hub-drawer" role="dialog" aria-modal="true" aria-labelledby="layaSandboxTitle" data-laya-sandbox-drawer>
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

  function paint() {
    if (!root) return;
    const prevDrawerBody = root.querySelector?.(".laya-hub-drawer-body");
    const prevDrawerScrollTop = prevDrawerBody && typeof prevDrawerBody.scrollTop === "number"
      ? prevDrawerBody.scrollTop
      : 0;
    const ctx = currentContext();
    const resolved = resolveSwitchStates(state.snapshots, state.draft, ctx);
    const activePreset = detectActivePreset(resolved);
    const meta = layaSummaryMeta(state.snapshots.laya);
    const autoGates = buildAutoGatesState(state.snapshots);
    const availableEntries = ALL_SWITCHES.map(spec => resolved[spec.id]).filter(item => item?.status === "available");
    const switchCount = Object.keys(resolved).length;
    const dirtyCount = availableEntries.filter(item => item.dirty).length;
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
          ? renderJumpButton(entry.parentWarning.jump, entry.parentWarning.label, "laya-hub-parent-warn")
          : "";
        const tooltipMarkup = spec.tooltip
          ? `<span class="laya-hub-help-tip" title="${esc(spec.tooltip)}" aria-label="${esc(spec.tooltip)}">${icon("info")}</span>`
          : "";
        return `<article class="laya-hub-row${entry.dirty ? " is-dirty" : ""}${entry.status !== "available" ? " is-passive" : ""}" data-laya-hub-row="${esc(spec.id)}" data-laya-hub-write-layer="${esc(entry.layerInfo.id)}">
          <div class="laya-hub-row-copy">
            <div class="laya-hub-row-title">
              <strong>${esc(spec.title)}</strong>
              ${tooltipMarkup}
              ${layerBadge}
              ${entry.dirty ? '<span class="laya-hub-dirty-dot">待保存</span>' : ""}
              ${parentBadge}
              ${renderJumpButton(spec.jump)}
            </div>
            <p>${esc(spec.description)}</p>
          </div>
          <div class="laya-hub-row-control">${renderSwitchControl(entry)}</div>
        </article>`;
      }).join("");

      const extraStrip = group.id === "interaction"
        ? `<div class="laya-hub-auto-strip" aria-label="自动随 Laya 启用的 6 项内置门控">
            <div class="laya-hub-auto-head">
              <strong>自动随 Laya 启用的 6 项内置门控</strong>
              <span>无需额外切换，开启全局 Laya 及对应主功能后自动生效</span>
            </div>
            <div class="laya-hub-auto-grid">${autoGates.map(gate => `
              <div class="laya-hub-auto-item is-${esc(gate.state)}" title="${esc(gate.detail)}">
                <div class="laya-hub-auto-top">
                  <b>${esc(gate.label)}</b>
                  <span class="laya-hub-auto-pill is-${esc(gate.state)}">${esc(gate.pill)}</span>
                </div>
                <small>${esc(gate.requirement)}</small>
              </div>`).join("")}
            </div>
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

    const noticeMarkup = !state.busy && state.notice
      ? `<div class="laya-hub-notice${state.bad ? " is-error" : ""}" role="status">
          <span>${esc(state.notice)}</span>
          ${failedCount > 0 ? `<button type="button" class="button small laya-hub-retry-btn" data-laya-hub-retry-failed>仅重试失败项（${failedCount}）</button>` : ""}
        </div>`
      : "";

    root.innerHTML = `<div class="laya-hub" data-laya-preset="${esc(activePreset)}" data-laya-readiness="${esc(meta.readinessKind)}">
      <section class="laya-hub-hero" aria-label="Laya 全局状态与一键预设">
        <div class="laya-hub-hero-head">
          <div class="laya-hub-hero-copy">
            <span class="laya-hub-eyebrow">统一语义决策调度</span>
            <h2>Laya 决策控制中心</h2>
            <p>集中管理全站 ${switchCount} 项模块决策开关与 6 项内置联动门控；分层写入更清晰，支持零副作用实时试测。</p>
          </div>
          <div class="laya-hub-hero-actions">
            ${meta.loaded ? `<label class="laya-hub-master" title="切换全局 Laya 决策总开关">
              <span><strong>全局 Laya</strong><small>${meta.enabled ? "已开启" : "已关闭"}</small></span>
              <input type="checkbox" role="switch" data-laya-hub-master ${meta.enabled ? "checked" : ""} ${state.busy ? "disabled" : ""}>
            </label>` : ""}
            <button type="button" class="button small laya-hub-sandbox-trigger" data-laya-hub-sandbox-open ${state.busy ? "disabled" : ""}>
              ${icon("flask-conical")}<span>试测一句话</span>
            </button>
            <button type="button" class="button small" data-go="manage" data-manage="models" data-manage-subtab="laya" data-laya-hub-open-conn>
              前往连接与测试 ›
            </button>
            <button type="button" class="button small" data-laya-hub-refresh ${disabled ? "disabled" : ""}>刷新</button>
          </div>
        </div>
        <div class="laya-hub-status-strip">
          <span class="laya-hub-status-chip is-${esc(meta.tone)}" data-laya-hub-status-chip>${icon("activity")}<b>${esc(meta.stateLabel)}</b></span>
          <span class="laya-hub-status-chip">接入方式：<b>${esc(meta.modeLabel)}</b></span>
          <span class="laya-hub-status-chip">当前模型：<b>${esc(meta.modelLabel)}</b></span>
          <span class="laya-hub-status-chip">本页可控：<b>${availableEntries.length} / ${switchCount} 项</b></span>
          <span class="laya-hub-status-chip ${presetBadgeTone}" data-laya-hub-preset-badge>${esc(presetBadgeText)}</span>
        </div>
        ${renderHealthPulse(meta)}
        ${meta.warnBanner ? `<div class="laya-hub-banner-warn" role="note" data-laya-hub-readiness-warn>
          <span>${esc(meta.warnBanner)}</span>
          <button type="button" class="button small" data-go="manage" data-manage="models" data-manage-subtab="laya">配置并测试连接 ›</button>
        </div>` : ""}
        ${renderScopeBar()}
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
        ${state.busy && state.busyLabel ? `<p class="laya-hub-notice" role="status" aria-busy="true">${esc(state.busyLabel)}</p>` : ""}
        ${noticeMarkup}
        ${!state.busy ? (window.CompanionPresetDiffUndo?.renderUndoBanner?.("laya") || "") : ""}
      </section>

      <div class="laya-hub-matrix" aria-label="全部模块决策矩阵">${groupsHtml}</div>

      <footer class="laya-hub-dirty-bar" data-laya-hub-dirty-bar ${dirtyCount ? "" : "hidden"}>
        <span>已调整 <strong>${dirtyCount}</strong> 项模块策略，保存后同步写回对应层级配置。</span>
        <div class="laya-hub-dirty-actions">
          <button type="button" class="button small" data-laya-hub-discard ${state.busy ? "disabled" : ""}>撤销更改</button>
          <button type="button" class="button small primary" data-laya-hub-save ${state.busy ? "disabled" : ""}>${state.busy ? "正在保存…" : "保存全部改动"}</button>
        </div>
      </footer>

      ${renderPresetModal()}
      ${renderSandboxDrawer()}
    </div>`;

    if (prevDrawerScrollTop > 0) {
      const nextDrawerBody = root.querySelector?.(".laya-hub-drawer-body");
      if (nextDrawerBody) nextDrawerBody.scrollTop = prevDrawerScrollTop;
    }
    window.lucide?.createIcons?.({ nodes: root.querySelectorAll?.("[data-lucide]") });
  }

  function onClick(event) {
    if (event.target?.closest?.('[data-preset-undo="laya"]')) {
      void window.CompanionPresetDiffUndo?.undoLast?.("laya");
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
      paint();
      root?.querySelector?.("[data-laya-sandbox-input]")?.focus?.({ preventScroll: true });
      return;
    }
    const sandboxScopeBtn = event.target?.closest?.("[data-laya-sandbox-scope]");
    if (sandboxScopeBtn) {
      state.sandbox.scopeKind = sandboxScopeBtn.dataset.layaSandboxScope === "group" ? "group" : "private";
      paint();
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
      paint();
      return;
    }
    const scopeModeBtn = event.target?.closest?.("[data-laya-hub-scope-mode]");
    if (scopeModeBtn) {
      void switchScopeWriteMode(scopeModeBtn.dataset.layaHubScopeMode);
      return;
    }
    const presetBtn = event.target?.closest?.("[data-laya-hub-preset]");
    if (presetBtn) {
      requestPresetApply(presetBtn.dataset.layaHubPreset);
      return;
    }
    const switchBtn = event.target?.closest?.("[data-laya-hub-switch]");
    if (switchBtn && !state.busy) {
      const id = switchBtn.dataset.layaHubSwitch;
      const spec = SWITCH_BY_ID[id];
      if (!spec) return;
      const raw = switchBtn.dataset.layaHubValue;
      const parsed = spec.kind === "bool" ? raw === "true" : raw;
      const resolved = resolveSwitchStates(state.snapshots, {}, currentContext());
      const entry = resolved[id];
      if (switchBtn.dataset.layaHubUnready === "onnx" && entry?.savedValue !== "onnx") {
        state.bad = true;
        state.notice = "本机尚未安装或未配置本地 ONNX 语义防抖模型，已拦截无效切换；建议选择「复用 Laya」或先就绪 ONNX 模型目录。";
        notifyToast(state.notice);
        paint();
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
      paint();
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
    if (event.target?.closest?.("[data-laya-hub-refresh]")) {
      state.notice = "";
      state.bad = false;
      state.pendingPreset = null;
      void loadAll({ preserveDraft: false });
    }
  }

  function onInput(event) {
    const sandboxInput = event.target?.closest?.("[data-laya-sandbox-input]");
    if (sandboxInput) {
      state.sandbox.text = sandboxInput.value ?? "";
      const runBtn = root?.querySelector?.("[data-laya-sandbox-run]");
      if (runBtn) runBtn.disabled = !state.sandbox.text.trim() || state.sandbox.running;
    }
  }

  function onChange(event) {
    const master = event.target?.closest?.("[data-laya-hub-master]");
    if (master) {
      void toggleMasterLaya(Boolean(master.checked));
      return;
    }
    const compare = event.target?.closest?.("[data-laya-sandbox-compare]");
    if (compare) {
      state.sandbox.compareBundle = Boolean(compare.checked);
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
    if (!event?.detail?.scope || event.detail.scope === "laya") paint();
  }

  function mount(node, options = {}) {
    if (!node) return;
    const sameNode = root === node;
    const nextScope = typeof options.scopeKind === "string" ? options.scopeKind : "";
    const nextHarassment = typeof options.harassmentApi === "string" ? options.harassmentApi : "";
    if (!sameNode) {
      unmount();
      root = node;
      state = createInitialState(options);
      root.addEventListener?.("click", onClick);
      root.addEventListener?.("input", onInput);
      root.addEventListener?.("change", onChange);
      if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
        document.addEventListener("keydown", onKeydown);
      } else {
        root.addEventListener?.("keydown", onKeydown);
      }
      window.addEventListener?.("companion:preset-undo-changed", onLayaUndoChanged);
      guardUnregister = window.CompanionPageGuards?.register?.(
        "laya-control-center",
        "Laya 决策控制中心",
        isDirty,
        {
          fields: dirtyIds,
          save: saveDirtyDraft,
          discard: discardDraft,
        }
      ) || null;
      paint();
      void loadAll();
      return;
    }
    const scopeChanged = state.scopeKind !== nextScope || state.harassmentApi !== nextHarassment;
    state.scopeKind = nextScope;
    state.harassmentApi = nextHarassment;
    if (typeof options.onSaved === "function") state.onSaved = options.onSaved;
    if (scopeChanged || (options.refreshOnReenter && !isDirty())) {
      void loadAll({ preserveDraft: false });
    } else {
      paint();
    }
  }

  function unmount() {
    mountGeneration += 1;
    loadTicket += 1;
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
      root.removeEventListener?.("click", onClick);
      root.removeEventListener?.("input", onInput);
      root.removeEventListener?.("change", onChange);
      root.removeEventListener?.("keydown", onKeydown);
    }
    window.removeEventListener?.("companion:preset-undo-changed", onLayaUndoChanged);
    window.CompanionPresetDiffUndo?.clearUndo?.("laya");
    root = null;
    state = createInitialState();
  }

  function searchEntries() {
    return [
      {
        group: "laya.control_center",
        groupTitle: "Laya 决策控制中心",
        section: "laya",
        sectionTitle: "Laya 决策控制中心",
        field: "laya_control_center_hub",
        label: "Laya 决策控制中心（统一管理全部 Laya / JEV 开关、健康脉搏与试测沙盒）",
        help: "在一屏内切换全链路自动优先 Laya / 轻量 LLM / 仅本地规则预设，查看近 24h 健康脉搏、无副作用试测一句话，并分层控制 11 项模块开关与 6 项自动联动门控。",
        aliases: [
          "Laya 控制中心", "Laya 决策控制中心", "控制中心", "决策中心", "统一配置",
          "Laya 统一配置", "JEV 控制中心", "Laya 一键预设", "单次意图汇总加速",
          "turn_intent_bundle_enabled", "试测一句话", "健康脉搏", "laya", "jev",
        ],
      },
    ];
  }

  return {
    mount,
    unmount,
    refresh: () => loadAll({ preserveDraft: false }),
    isDirty,
    sourceLabel,
    jumpBannerMarkup,
    searchEntries,
    _helpers: {
      PRESETS,
      SWITCH_GROUPS,
      ALL_SWITCHES,
      AUTO_PIGGYBACK_GATES,
      LAYA_SOURCE_LABELS,
      VERDICT_LABELS,
      STATUS_LABELS,
      SANDBOX_EXAMPLES,
      normalizeSwitchValue,
      resolveSwitchLayer,
      resolveSwitchStates,
      detectActivePreset,
      computePresetDiff,
      summarizeLayerChanges,
      buildAutoGatesState,
      layaSummaryMeta,
      sourceLabel,
      translateReason,
      translateStatus,
      translateVerdict,
      translateSandboxSummary,
      routeMissing,
    },
  };
})();
